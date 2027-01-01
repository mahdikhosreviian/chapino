import ipaddress

from django.conf import settings
from django.contrib.auth import authenticate
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.views import TokenBlacklistView, TokenRefreshView

from apps.accounts.models import VerificationPurpose
from apps.accounts.services import (
    InactiveAccountError,
    OTPCooldownError,
    OTPDeliveryError,
    OTPInvalidError,
    OTPRateLimitError,
    OTPUnavailableError,
    StaffAccountError,
    provision_customer,
    request_otp,
    start_staff_otp,
    verify_otp,
)

from .exceptions import (
    AccountInactive,
    InvalidOTP,
    OTPCooldown,
    OTPDeliveryUnavailable,
    OTPRateLimited,
    OTPUnavailable,
    StaffLoginRequired,
)
from .serializers import (
    AuthTokensSerializer,
    CustomerOTPRequestSerializer,
    DetailSerializer,
    OTPChallengeResponseSerializer,
    OTPVerifySerializer,
    RefreshTokenRequestSerializer,
    RefreshTokenResponseSerializer,
    StaffLoginSerializer,
    UserMeSerializer,
    build_auth_payload,
)


def _client_ip(request) -> str | None:
    value = request.META.get("REMOTE_ADDR")
    if not value:
        return None
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return None
    return value


def _record_security_event(
    request,
    *,
    event_type: str,
    outcome: str,
    actor=None,
    identifier: str = "",
    metadata: dict | None = None,
) -> None:
    from apps.audit.services import safe_record_security_event

    safe_record_security_event(
        event_type=event_type,
        outcome=outcome,
        actor=actor,
        identifier=(identifier or "")[:128],
        ip_address=_client_ip(request),
        request_id=getattr(request, "request_id", ""),
        path=getattr(request, "path", ""),
        metadata=metadata or {},
    )


def _challenge_response(challenge) -> Response:
    return Response(
        {
            "detail": _(
                "If the phone number can receive messages, "
                "a verification code has been sent."
            ),
            "challenge_id": challenge.id,
            "expires_in": int(settings.SMS_OTP_TTL_SECONDS),
            "resend_after": int(settings.SMS_OTP_RESEND_COOLDOWN_SECONDS),
        },
        status=status.HTTP_202_ACCEPTED,
    )


class CustomerOTPRequestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_request"

    @extend_schema(
        tags=["auth"],
        request=CustomerOTPRequestSerializer,
        responses={
            202: OTPChallengeResponseSerializer,
            400: None,
            429: None,
        },
        description=(
            "Request a customer login/registration code. The response is the "
            "same for known and unknown phone numbers."
        ),
    )
    def post(self, request):
        serializer = CustomerOTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone_number = serializer.validated_data["phone_number"]
        purpose = VerificationPurpose.CUSTOMER_LOGIN
        try:
            challenge = request_otp(
                phone_number,
                purpose=purpose,
                request_ip=_client_ip(request),
            )
        except OTPCooldownError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_request",
                outcome="rate_limited",
                identifier=phone_number,
                metadata={"purpose": purpose, "reason": "cooldown"},
            )
            raise OTPCooldown(exc.retry_after) from exc
        except OTPRateLimitError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_request",
                outcome="rate_limited",
                identifier=phone_number,
                metadata={"purpose": purpose, "reason": "rate_limit"},
            )
            raise OTPRateLimited(exc.retry_after) from exc
        except OTPDeliveryError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_request",
                outcome="failure",
                identifier=phone_number,
                metadata={"purpose": purpose, "reason": "delivery_error"},
            )
            raise OTPDeliveryUnavailable() from exc
        _record_security_event(
            request,
            event_type="auth.otp_request",
            outcome="success",
            identifier=phone_number,
            metadata={"purpose": purpose},
        )
        return _challenge_response(challenge)


class CustomerOTPVerifyView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_verify"

    @extend_schema(
        tags=["auth"],
        request=OTPVerifySerializer,
        responses={200: AuthTokensSerializer, 400: None, 403: None},
        description=(
            "Consume a customer code exactly once. An unknown phone number is "
            "registered after successful verification."
        ),
    )
    def post(self, request):
        serializer = OTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        challenge_id = serializer.validated_data["challenge_id"]
        try:
            challenge = verify_otp(
                challenge_id,
                serializer.validated_data["code"],
                purpose=VerificationPurpose.CUSTOMER_LOGIN,
            )
            user, _customer = provision_customer(challenge)
        except OTPInvalidError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_verify",
                outcome="failure",
                identifier=str(challenge_id),
                metadata={
                    "purpose": VerificationPurpose.CUSTOMER_LOGIN,
                    "reason": "invalid_or_expired",
                },
            )
            raise InvalidOTP() from exc
        except StaffAccountError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_verify",
                outcome="denied",
                identifier=challenge.phone_number,
                metadata={
                    "purpose": VerificationPurpose.CUSTOMER_LOGIN,
                    "reason": "staff_account",
                },
            )
            raise StaffLoginRequired() from exc
        except InactiveAccountError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_verify",
                outcome="denied",
                identifier=challenge.phone_number,
                metadata={
                    "purpose": VerificationPurpose.CUSTOMER_LOGIN,
                    "reason": "inactive",
                },
            )
            raise AccountInactive() from exc
        _record_security_event(
            request,
            event_type="auth.otp_verify",
            outcome="success",
            identifier=user.get_username(),
            metadata={"purpose": VerificationPurpose.CUSTOMER_LOGIN},
        )
        return Response(build_auth_payload(user))


class StaffLoginView(APIView):
    # Keep a Bearer challenge so credential failures return 401, not 403.
    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "staff_login"

    @extend_schema(
        tags=["auth"],
        request=StaffLoginSerializer,
        responses={
            202: OTPChallengeResponseSerializer,
            400: None,
            401: None,
            429: None,
        },
        description=(
            "Validate staff username/password, then send an OTP to the staff "
            "phone. Staff tokens are issued only after the OTP step."
        ),
    )
    def post(self, request):
        serializer = StaffLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data["username"]
        purpose = VerificationPurpose.STAFF_LOGIN
        user = authenticate(
            request,
            username=username,
            password=serializer.validated_data["password"],
        )
        if user is None or not user.is_active or not user.is_staff:
            _record_security_event(
                request,
                event_type="auth.staff_login",
                outcome="failure",
                identifier=username,
                metadata={
                    "reason": (
                        "invalid_credentials"
                        if user is None
                        else "account_ineligible"
                    )
                },
            )
            raise AuthenticationFailed(_("Invalid username or password."))
        _record_security_event(
            request,
            event_type="auth.staff_login",
            outcome="success",
            identifier=username,
        )
        try:
            challenge = start_staff_otp(
                user, request_ip=_client_ip(request)
            )
        except OTPUnavailableError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_request",
                outcome="failure",
                identifier=username,
                metadata={"purpose": purpose, "reason": "unavailable"},
            )
            raise OTPUnavailable() from exc
        except OTPCooldownError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_request",
                outcome="rate_limited",
                identifier=username,
                metadata={"purpose": purpose, "reason": "cooldown"},
            )
            raise OTPCooldown(exc.retry_after) from exc
        except OTPRateLimitError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_request",
                outcome="rate_limited",
                identifier=username,
                metadata={"purpose": purpose, "reason": "rate_limit"},
            )
            raise OTPRateLimited(exc.retry_after) from exc
        except OTPDeliveryError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_request",
                outcome="failure",
                identifier=username,
                metadata={"purpose": purpose, "reason": "delivery_error"},
            )
            raise OTPDeliveryUnavailable() from exc
        _record_security_event(
            request,
            event_type="auth.otp_request",
            outcome="success",
            identifier=username,
            metadata={"purpose": purpose},
        )
        return _challenge_response(challenge)


class StaffOTPVerifyView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_verify"

    @extend_schema(
        tags=["auth"],
        request=OTPVerifySerializer,
        responses={200: AuthTokensSerializer, 400: None, 403: None},
        description="Consume a staff OTP and issue JWT tokens.",
    )
    def post(self, request):
        serializer = OTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        challenge_id = serializer.validated_data["challenge_id"]
        try:
            challenge = verify_otp(
                challenge_id,
                serializer.validated_data["code"],
                purpose=VerificationPurpose.STAFF_LOGIN,
            )
        except OTPInvalidError as exc:
            _record_security_event(
                request,
                event_type="auth.otp_verify",
                outcome="failure",
                identifier=str(challenge_id),
                metadata={
                    "purpose": VerificationPurpose.STAFF_LOGIN,
                    "reason": "invalid_or_expired",
                },
            )
            raise InvalidOTP() from exc

        user = challenge.user
        if user is None:
            _record_security_event(
                request,
                event_type="auth.otp_verify",
                outcome="failure",
                identifier=challenge.phone_number,
                metadata={
                    "purpose": VerificationPurpose.STAFF_LOGIN,
                    "reason": "unknown_staff_account",
                },
            )
            raise InvalidOTP()
        if not user.is_active:
            _record_security_event(
                request,
                event_type="auth.otp_verify",
                outcome="denied",
                identifier=user.get_username(),
                metadata={
                    "purpose": VerificationPurpose.STAFF_LOGIN,
                    "reason": "inactive",
                },
            )
            raise AccountInactive()
        if not user.is_staff:
            _record_security_event(
                request,
                event_type="auth.otp_verify",
                outcome="denied",
                identifier=user.get_username(),
                metadata={
                    "purpose": VerificationPurpose.STAFF_LOGIN,
                    "reason": "not_staff",
                },
            )
            raise StaffLoginRequired()
        _record_security_event(
            request,
            event_type="auth.otp_verify",
            outcome="success",
            identifier=user.get_username(),
            metadata={"purpose": VerificationPurpose.STAFF_LOGIN},
        )
        return Response(build_auth_payload(user))


class RefreshTokenView(TokenRefreshView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token"

    @extend_schema(
        tags=["auth"],
        request=RefreshTokenRequestSerializer,
        responses={200: RefreshTokenResponseSerializer, 401: None},
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class LogoutView(TokenBlacklistView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token"

    @extend_schema(
        tags=["auth"],
        request=RefreshTokenRequestSerializer,
        responses={200: DetailSerializer, 401: None},
        description="Blacklist one refresh token.",
    )
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        response.data = {"detail": _("Logged out.")}
        return response


class LogoutAllView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["auth"],
        request=None,
        responses={200: DetailSerializer},
        description=(
            "Blacklist every outstanding refresh token for the current user. "
            "Already-issued access tokens remain valid until they expire."
        ),
    )
    def post(self, request):
        tokens = OutstandingToken.objects.filter(user=request.user)
        for token in tokens:
            BlacklistedToken.objects.get_or_create(token=token)
        return Response({"detail": _("All sessions revoked.")})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["accounts"],
        responses={200: UserMeSerializer},
    )
    def get(self, request):
        return Response(UserMeSerializer(request.user).data)
