from datetime import timedelta

import pytest
from django.contrib.auth.hashers import check_password
from django.test import override_settings
from django.utils import timezone

from apps.accounts.models import User, VerificationChallenge
from apps.customers.models import Customer
from tests.utils import (
    create_customer,
    create_staff,
    last_sms_code,
    request_customer_otp,
)

pytestmark = pytest.mark.django_db


def _challenge(response) -> VerificationChallenge:
    return VerificationChallenge.objects.get(
        pk=response.json()["challenge_id"]
    )


def test_customer_otp_request_stores_only_a_hash(api_client):
    response = request_customer_otp(api_client, "09120000101")

    assert response.status_code == 202
    challenge = _challenge(response)
    code = last_sms_code()
    assert challenge.code_hash != code
    assert check_password(code, challenge.code_hash)
    assert challenge.sent_at is not None
    assert challenge.purpose == "customer_login"
    assert challenge.user is None
    assert User.objects.count() == 0
    assert code not in response.content.decode()


def test_otp_request_response_does_not_enumerate_accounts(api_client):
    create_customer("09120000102")

    unknown = request_customer_otp(api_client, "09120000103")
    known = request_customer_otp(api_client, "09120000102")

    assert unknown.status_code == known.status_code == 202
    assert set(unknown.json()) == set(known.json())
    assert unknown.json()["detail"] == known.json()["detail"]
    assert unknown.json()["expires_in"] == known.json()["expires_in"]
    assert unknown.json()["resend_after"] == known.json()["resend_after"]
    assert unknown.json()["challenge_id"] != known.json()["challenge_id"]
    assert "0912000010" not in unknown.content.decode()
    assert "exists" not in unknown.content.decode().lower()


def test_resend_cooldown_returns_429_and_retry_after(api_client, settings):
    settings.SMS_OTP_RESEND_COOLDOWN_SECONDS = 60
    first = request_customer_otp(api_client, "09120000104")
    code = last_sms_code()

    second = request_customer_otp(api_client, "09120000104")

    assert second.status_code == 429
    assert second.json()["error"]["code"] == "otp_cooldown"
    assert int(second["Retry-After"]) > 0
    assert VerificationChallenge.objects.count() == 1

    verify = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {
            "challenge_id": first.json()["challenge_id"],
            "code": code,
        },
        format="json",
    )
    assert verify.status_code == 200


def test_phone_rate_limit_blocks_sms_bombing(api_client, settings):
    settings.SMS_OTP_MAX_REQUESTS_PER_HOUR = 2
    request_customer_otp(api_client, "09120000105")
    request_customer_otp(api_client, "09120000105")

    blocked = request_customer_otp(api_client, "09120000105")

    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "otp_rate_limited"
    assert int(blocked["Retry-After"]) > 0
    assert (
        VerificationChallenge.objects.filter(
            phone_number="09120000105"
        ).count()
        == 2
    )


def test_ip_rate_limit_applies_across_phone_numbers(api_client, settings):
    settings.SMS_OTP_MAX_REQUESTS_PER_IP_PER_HOUR = 2
    request_customer_otp(api_client, "09120000106")
    request_customer_otp(api_client, "09120000107")

    blocked = request_customer_otp(api_client, "09120000108")

    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "otp_rate_limited"
    assert int(blocked["Retry-After"]) > 0


def test_development_fixed_otp_code_is_used_when_configured(api_client, settings):
    settings.SMS_OTP_FIXED_CODE = "1234"
    response = request_customer_otp(api_client, "09120000110")
    assert response.status_code == 202
    assert last_sms_code() == "1234"

    wrong = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": response.json()["challenge_id"], "code": "9999"},
        format="json",
    )
    assert wrong.status_code == 400
    six_digit = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": response.json()["challenge_id"], "code": "123456"},
        format="json",
    )
    assert six_digit.status_code == 400

    verify = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": response.json()["challenge_id"], "code": "1234"},
        format="json",
    )
    assert verify.status_code == 200


def test_successful_verification_provisions_customer_and_tokens(api_client):
    response = request_customer_otp(api_client, "+98 912 000 0109")
    code = last_sms_code()

    verify = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": response.json()["challenge_id"], "code": code},
        format="json",
    )

    assert verify.status_code == 200
    body = verify.json()
    assert body["token_type"] == "Bearer"
    assert body["access"]
    assert body["refresh"]
    assert body["user"]["phone_number"] == "09120000109"
    assert body["user"]["is_staff"] is False
    assert body["user"]["customer_id"]

    user = User.objects.get(phone_number="09120000109")
    assert user.has_usable_password() is False
    assert user.username.startswith("customer_")
    assert Customer.objects.filter(user=user).exists()
    assert user.customer_profile.group.code == "normal"

    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {body['access']}")
    me = api_client.get("/api/v1/users/me/")
    assert me.status_code == 200
    assert me.json()["customer_id"] == body["user"]["customer_id"]


def test_otp_is_consumed_once(api_client):
    response = request_customer_otp(api_client, "09120000110")
    code = last_sms_code()
    payload = {
        "challenge_id": response.json()["challenge_id"],
        "code": code,
    }

    first = api_client.post(
        "/api/v1/auth/customer/otp/verify/", payload, format="json"
    )
    second = api_client.post(
        "/api/v1/auth/customer/otp/verify/", payload, format="json"
    )

    assert first.status_code == 200
    assert second.status_code == 400
    assert second.json()["error"]["code"] == "invalid_otp"


def test_wrong_code_attempt_limit_and_generic_error(api_client, settings):
    settings.SMS_OTP_MAX_ATTEMPTS = 2
    response = request_customer_otp(api_client, "09120000111")
    code = last_sms_code()
    wrong = "000000" if code != "000000" else "111111"
    challenge_id = response.json()["challenge_id"]

    first = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": challenge_id, "code": wrong},
        format="json",
    )
    second = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": challenge_id, "code": wrong},
        format="json",
    )
    correct_after_lock = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": challenge_id, "code": code},
        format="json",
    )

    for response in (first, second, correct_after_lock):
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "invalid_otp"
    challenge = VerificationChallenge.objects.get(pk=challenge_id)
    assert challenge.attempts == 2
    assert challenge.invalidated_at is not None
    assert challenge.consumed_at is None


def test_expired_otp_is_rejected_generically(api_client):
    response = request_customer_otp(api_client, "09120000112")
    code = last_sms_code()
    challenge = _challenge(response)
    VerificationChallenge.objects.filter(pk=challenge.pk).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )

    verify = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": challenge.pk, "code": code},
        format="json",
    )

    assert verify.status_code == 400
    assert verify.json()["error"]["code"] == "invalid_otp"


def test_resend_invalidates_previous_challenge(api_client):
    first = request_customer_otp(api_client, "09120000113")
    first_code = last_sms_code()
    second = request_customer_otp(api_client, "09120000113")
    second_code = last_sms_code()

    old_verify = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": first.json()["challenge_id"], "code": first_code},
        format="json",
    )
    new_verify = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": second.json()["challenge_id"], "code": second_code},
        format="json",
    )

    assert old_verify.status_code == 400
    assert new_verify.status_code == 200
    assert _challenge(first).invalidated_at is not None


def test_otp_never_appears_in_application_logs(api_client, caplog):
    caplog.set_level("DEBUG")
    response = request_customer_otp(api_client, "09120000114")
    code = last_sms_code()

    assert code not in caplog.text
    assert code not in response.content.decode()
    challenge = _challenge(response)
    assert code not in challenge.code_hash


@override_settings(SMS_PROVIDER="tests.support.FailingSMSProvider")
def test_sms_provider_failure_returns_503_and_rolls_back(api_client):
    response = request_customer_otp(api_client, "09120000115")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "sms_unavailable"
    assert VerificationChallenge.objects.count() == 0


@override_settings(
    SMS_PROVIDER="apps.notifications.sms.disabled.DisabledSMSProvider"
)
def test_disabled_sms_provider_fails_closed(api_client):
    response = request_customer_otp(api_client, "09120000116")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "sms_unavailable"


@override_settings(SMS_PROVIDER="not.importable.Provider")
def test_invalid_sms_provider_fails_closed(api_client):
    response = request_customer_otp(api_client, "09120000117")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "sms_unavailable"


def test_invalid_phone_number_is_rejected(api_client):
    response = request_customer_otp(api_client, "not-a-phone")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid"


def test_customer_challenge_cannot_be_used_on_staff_endpoint(api_client):
    response = request_customer_otp(api_client, "09120000118")
    code = last_sms_code()

    verify = api_client.post(
        "/api/v1/auth/staff/otp/verify/",
        {"challenge_id": response.json()["challenge_id"], "code": code},
        format="json",
    )

    assert verify.status_code == 400
    assert verify.json()["error"]["code"] == "invalid_otp"


def test_inactive_customer_cannot_verify_otp(api_client):
    customer = create_customer("09120000120")
    User.objects.filter(pk=customer.user.pk).update(is_active=False)
    response = request_customer_otp(api_client, "09120000120")
    code = last_sms_code()

    verify = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": response.json()["challenge_id"], "code": code},
        format="json",
    )

    assert verify.status_code == 403
    assert verify.json()["error"]["code"] == "account_inactive"


def test_customer_otp_cannot_log_in_a_staff_account(api_client):
    create_staff(
        username="staff-via-customer",
        phone_number="09120000119",
    )
    response = request_customer_otp(api_client, "09120000119")
    code = last_sms_code()

    verify = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": response.json()["challenge_id"], "code": code},
        format="json",
    )

    assert verify.status_code == 403
    assert verify.json()["error"]["code"] == "staff_login_required"
    assert "access" not in verify.json()
    assert not Customer.objects.filter(
        user__phone_number="09120000119"
    ).exists()
