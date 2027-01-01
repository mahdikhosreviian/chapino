import logging
import math
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.notifications.sms.base import (
    SMSProviderError,
    SMSProviderNotConfigured,
)
from apps.notifications.sms.service import send_sms

from .models import User, VerificationChallenge, VerificationPurpose
from .phone import normalize_phone_number

logger = logging.getLogger("chapino.otp")

_HOUR = timedelta(hours=1)


class OTPError(Exception):
    """Base class for controlled OTP failures."""


class OTPCooldownError(OTPError):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__("OTP resend cooldown is active.")


class OTPRateLimitError(OTPError):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__("OTP request rate limit exceeded.")


class OTPInvalidError(OTPError):
    """Deliberately indistinguishable from expired/consumed/wrong codes."""


class OTPDeliveryError(OTPError):
    pass


class OTPUnavailableError(OTPError):
    pass


class StaffAccountError(OTPError):
    pass


class InactiveAccountError(OTPError):
    pass


def _generate_code() -> str:
    fixed_code = (getattr(settings, "SMS_OTP_FIXED_CODE", "") or "").strip()
    if fixed_code:
        return fixed_code
    length = int(settings.SMS_OTP_CODE_LENGTH)
    return str(secrets.randbelow(10**length)).zfill(length)


def _retry_after_seconds(deadline) -> int:
    remaining = (deadline - timezone.now()).total_seconds()
    return max(1, math.ceil(remaining))


def _lock_phone(phone_number: str) -> None:
    """Serialise concurrent OTP requests for one phone number.

    PostgreSQL advisory locks make cooldown/rate-limit checks effective under
    concurrency. The reference database is PostgreSQL; SQLite is not a
    supported acceptance database.
    """

    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)",
            [phone_number],
        )


def _phone_rate_limit(phone_number: str, now) -> None:
    window_start = now - _HOUR
    challenges = VerificationChallenge.objects.filter(
        phone_number=phone_number,
        created_at__gte=window_start,
    ).order_by("created_at")
    count = challenges.count()
    limit = int(settings.SMS_OTP_MAX_REQUESTS_PER_HOUR)
    if count >= limit:
        oldest = challenges.first()
        raise OTPRateLimitError(
            _retry_after_seconds(oldest.created_at + _HOUR)
        )


def _ip_rate_limit(request_ip: str | None, now) -> None:
    if not request_ip:
        return
    window_start = now - _HOUR
    challenges = VerificationChallenge.objects.filter(
        request_ip=request_ip,
        created_at__gte=window_start,
    ).order_by("created_at")
    count = challenges.count()
    limit = int(settings.SMS_OTP_MAX_REQUESTS_PER_IP_PER_HOUR)
    if count >= limit:
        oldest = challenges.first()
        raise OTPRateLimitError(
            _retry_after_seconds(oldest.created_at + _HOUR)
        )


def request_otp(
    phone_number: str,
    *,
    purpose: str,
    user: User | None = None,
    request_ip: str | None = None,
) -> VerificationChallenge:
    """Create and deliver a one-time code, failing closed on SMS errors."""

    phone = normalize_phone_number(phone_number)
    now = timezone.now()
    cooldown = int(settings.SMS_OTP_RESEND_COOLDOWN_SECONDS)
    ttl = int(settings.SMS_OTP_TTL_SECONDS)

    with transaction.atomic():
        _lock_phone(phone)

        last_sent = (
            VerificationChallenge.objects.filter(
                phone_number=phone,
                purpose=purpose,
                sent_at__isnull=False,
            )
            .order_by("-sent_at")
            .first()
        )
        if last_sent and cooldown:
            deadline = last_sent.sent_at + timedelta(seconds=cooldown)
            if deadline > now:
                raise OTPCooldownError(_retry_after_seconds(deadline))

        _phone_rate_limit(phone, now)
        _ip_rate_limit(request_ip, now)

        if purpose == VerificationPurpose.CUSTOMER_LOGIN and user is None:
            # Attaching an existing user is for audit/authorisation checks; it
            # never changes the response, so it cannot enumerate accounts.
            user = User.objects.filter(phone_number=phone).first()

        # One live code per phone number across all purposes. A new request
        # invalidates every previous unused challenge.
        VerificationChallenge.objects.filter(
            phone_number=phone,
            consumed_at__isnull=True,
            invalidated_at__isnull=True,
        ).update(invalidated_at=now)

        code = _generate_code()
        challenge = VerificationChallenge.objects.create(
            phone_number=phone,
            purpose=purpose,
            user=user,
            code_hash=make_password(code),
            expires_at=now + timedelta(seconds=ttl),
            max_attempts=int(settings.SMS_OTP_MAX_ATTEMPTS),
            request_ip=request_ip,
        )

        minutes = max(1, math.ceil(ttl / 60))
        body = _(
            "Chapino verification code: %(code)s. "
            "It expires in %(minutes)s minutes."
        ) % {"code": code, "minutes": minutes}

        try:
            send_sms(phone, body)
        except (SMSProviderError, SMSProviderNotConfigured) as exc:
            # Do not log the message body or code. The transaction rolls back,
            # leaving no usable challenge.
            logger.error(
                "otp.sms_delivery_failed",
                extra={
                    "event": "otp.sms_delivery_failed",
                    "challenge_id": str(challenge.id),
                    "error_type": type(exc).__name__,
                },
            )
            raise OTPDeliveryError("SMS delivery failed.") from exc

        sent_at = timezone.now()
        challenge.sent_at = sent_at
        challenge.expires_at = sent_at + timedelta(seconds=ttl)
        challenge.save(update_fields=["sent_at", "expires_at", "updated_at"])

    return challenge


def verify_otp(
    challenge_id,
    code: str,
    *,
    purpose: str,
) -> VerificationChallenge:
    """Consume a challenge exactly once, or raise OTPInvalidError.

    Failed-attempt counters must be committed even though the caller receives
    an error. Raising inside the atomic block would roll the increment back,
    so failures are recorded inside the transaction and raised afterwards.
    """

    now = timezone.now()

    with transaction.atomic():
        try:
            challenge = (
                VerificationChallenge.objects.select_for_update().get(
                    pk=challenge_id,
                    purpose=purpose,
                )
            )
        except VerificationChallenge.DoesNotExist:
            challenge = None

        if challenge is not None and (
            challenge.consumed_at is not None
            or challenge.invalidated_at is not None
            or challenge.expires_at <= now
        ):
            challenge = None

        if challenge is not None:
            if challenge.attempts >= challenge.max_attempts:
                if challenge.invalidated_at is None:
                    challenge.invalidated_at = now
                    challenge.save(
                        update_fields=["invalidated_at", "updated_at"]
                    )
                challenge = None
            elif not check_password(code, challenge.code_hash):
                challenge.attempts += 1
                update_fields = ["attempts", "updated_at"]
                if challenge.attempts >= challenge.max_attempts:
                    challenge.invalidated_at = now
                    update_fields.append("invalidated_at")
                challenge.save(update_fields=update_fields)
                challenge = None
            else:
                challenge.consumed_at = now
                challenge.save(
                    update_fields=["consumed_at", "updated_at"]
                )
                return challenge

    raise OTPInvalidError("Challenge is not usable.")


def start_staff_otp(
    user: User, *, request_ip: str | None = None
) -> VerificationChallenge:
    if not user.phone_number:
        raise OTPUnavailableError("Staff account has no phone number.")
    return request_otp(
        user.phone_number,
        purpose=VerificationPurpose.STAFF_LOGIN,
        user=user,
        request_ip=request_ip,
    )


def _unique_customer_username(phone_number: str) -> str:
    digits = "".join(character for character in phone_number if character.isdigit())
    base = f"customer_{digits}"
    candidate = base
    suffix = 1
    while User.objects.filter(username=candidate).exists():
        suffix += 1
        candidate = f"{base}_{suffix}"
    return candidate


def _create_customer_user(phone_number: str) -> User:
    for _attempt in range(3):
        username = _unique_customer_username(phone_number)
        try:
            with transaction.atomic():
                return User.objects.create_user(
                    username=username,
                    phone_number=phone_number,
                )
        except IntegrityError:
            existing = User.objects.filter(phone_number=phone_number).first()
            if existing is not None:
                return existing
            # A concurrent username collision is retried with a fresh suffix.
            continue
    raise IntegrityError("Could not allocate a unique customer username.")


def provision_customer(challenge: VerificationChallenge):
    """Return the customer for a verified challenge, registering if needed."""

    from apps.customers.models import Customer, CustomerGroup

    user = challenge.user or User.objects.filter(
        phone_number=challenge.phone_number
    ).first()

    if user is not None:
        if user.is_staff:
            raise StaffAccountError("Staff accounts must use staff login.")
        if not user.is_active:
            raise InactiveAccountError("Account is inactive.")
    else:
        user = _create_customer_user(challenge.phone_number)

    group = CustomerGroup.objects.filter(
        code=CustomerGroup.Code.NORMAL
    ).first()
    customer, _created = Customer.objects.get_or_create(
        user=user,
        defaults={"group": group},
    )
    return user, customer
