import pytest
from django.contrib.auth.hashers import check_password
from django.test import override_settings

from apps.accounts.models import User, VerificationChallenge
from apps.notifications.sms.mock import MockSMSProvider
from tests.utils import create_staff, last_sms_code

pytestmark = pytest.mark.django_db


def _staff_login(api_client, username, password):
    return api_client.post(
        "/api/v1/auth/staff/login/",
        {"username": username, "password": password},
        format="json",
    )


def test_staff_login_requires_password_then_otp(api_client):
    staff = create_staff(
        "staff-login", password="StrongPass123!", phone_number="09121000010"
    )

    challenge_response = _staff_login(api_client, "staff-login", "StrongPass123!")

    assert challenge_response.status_code == 202
    challenge = VerificationChallenge.objects.get(
        pk=challenge_response.json()["challenge_id"]
    )
    assert challenge.purpose == "staff_login"
    assert challenge.user_id == staff.id
    assert challenge.phone_number == "09121000010"
    assert len(MockSMSProvider.outbox) == 1
    code = last_sms_code()
    assert code not in challenge_response.content.decode()

    verify = api_client.post(
        "/api/v1/auth/staff/otp/verify/",
        {"challenge_id": challenge.pk, "code": code},
        format="json",
    )

    assert verify.status_code == 200
    assert verify.json()["user"]["is_staff"] is True
    assert verify.json()["access"]
    assert verify.json()["refresh"]


def test_staff_login_rejects_bad_credentials_without_sending_sms(api_client):
    create_staff("staff-bad", password="StrongPass123!")

    wrong_password = _staff_login(api_client, "staff-bad", "wrong-password")
    unknown_user = _staff_login(api_client, "does-not-exist", "wrong-password")

    assert wrong_password.status_code == 401
    assert unknown_user.status_code == 401
    assert (
        wrong_password.json()["error"]["message"]
        == unknown_user.json()["error"]["message"]
    )
    assert wrong_password.json()["error"]["code"] == "authentication_failed"
    assert MockSMSProvider.outbox == []
    assert VerificationChallenge.objects.count() == 0


def test_staff_login_rejects_non_staff_and_inactive_accounts(api_client):
    create_staff(
        "not-staff",
        password="StrongPass123!",
        phone_number="09121000011",
        is_staff=False,
    )
    create_staff(
        "inactive-staff",
        password="StrongPass123!",
        phone_number="09121000012",
        is_active=False,
    )

    non_staff = _staff_login(api_client, "not-staff", "StrongPass123!")
    inactive = _staff_login(api_client, "inactive-staff", "StrongPass123!")

    assert non_staff.status_code == 401
    assert inactive.status_code == 401
    assert MockSMSProvider.outbox == []


def test_staff_without_phone_gets_controlled_error(api_client):
    create_staff(
        "staff-no-phone",
        password="StrongPass123!",
        phone_number=None,
    )

    response = _staff_login(api_client, "staff-no-phone", "StrongPass123!")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "otp_unavailable"
    assert MockSMSProvider.outbox == []


def test_staff_challenge_cannot_be_used_on_customer_endpoint(api_client):
    create_staff(
        "staff-cross-purpose",
        password="StrongPass123!",
        phone_number="09121000013",
    )
    challenge_response = _staff_login(
        api_client, "staff-cross-purpose", "StrongPass123!"
    )
    code = last_sms_code()

    verify = api_client.post(
        "/api/v1/auth/customer/otp/verify/",
        {"challenge_id": challenge_response.json()["challenge_id"], "code": code},
        format="json",
    )

    assert verify.status_code == 400
    assert verify.json()["error"]["code"] == "invalid_otp"


def test_staff_otp_is_single_use(api_client):
    create_staff(
        "staff-single-use",
        password="StrongPass123!",
        phone_number="09121000014",
    )
    challenge_response = _staff_login(
        api_client, "staff-single-use", "StrongPass123!"
    )
    payload = {
        "challenge_id": challenge_response.json()["challenge_id"],
        "code": last_sms_code(),
    }

    first = api_client.post(
        "/api/v1/auth/staff/otp/verify/", payload, format="json"
    )
    second = api_client.post(
        "/api/v1/auth/staff/otp/verify/", payload, format="json"
    )

    assert first.status_code == 200
    assert second.status_code == 400
    assert second.json()["error"]["code"] == "invalid_otp"


def test_staff_privilege_removed_between_steps_is_denied(api_client):
    staff = create_staff(
        "staff-revoked",
        password="StrongPass123!",
        phone_number="09121000015",
    )
    challenge_response = _staff_login(
        api_client, "staff-revoked", "StrongPass123!"
    )
    code = last_sms_code()
    User.objects.filter(pk=staff.pk).update(is_staff=False)

    verify = api_client.post(
        "/api/v1/auth/staff/otp/verify/",
        {"challenge_id": challenge_response.json()["challenge_id"], "code": code},
        format="json",
    )

    assert verify.status_code == 403
    assert verify.json()["error"]["code"] == "staff_login_required"
    assert "access" not in verify.json()


def test_staff_login_respects_resend_cooldown(api_client, settings):
    settings.SMS_OTP_RESEND_COOLDOWN_SECONDS = 60
    create_staff(
        "staff-cooldown",
        password="StrongPass123!",
        phone_number="09121000017",
    )

    first = _staff_login(api_client, "staff-cooldown", "StrongPass123!")
    second = _staff_login(api_client, "staff-cooldown", "StrongPass123!")

    assert first.status_code == 202
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "otp_cooldown"
    assert int(second["Retry-After"]) > 0


def test_staff_login_rate_limit_returns_429(api_client, settings):
    settings.SMS_OTP_MAX_REQUESTS_PER_HOUR = 2
    create_staff(
        "staff-rate",
        password="StrongPass123!",
        phone_number="09121000018",
    )

    _staff_login(api_client, "staff-rate", "StrongPass123!")
    _staff_login(api_client, "staff-rate", "StrongPass123!")
    blocked = _staff_login(api_client, "staff-rate", "StrongPass123!")

    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "otp_rate_limited"


@override_settings(SMS_PROVIDER="tests.support.FailingSMSProvider")
def test_staff_login_provider_failure_returns_503(api_client):
    create_staff(
        "staff-provider-down",
        password="StrongPass123!",
        phone_number="09121000019",
    )

    response = _staff_login(
        api_client, "staff-provider-down", "StrongPass123!"
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "sms_unavailable"
    assert VerificationChallenge.objects.count() == 0


def test_staff_challenge_for_deleted_user_is_rejected(api_client):
    staff = create_staff(
        "staff-deleted",
        password="StrongPass123!",
        phone_number="09121000021",
    )
    challenge_response = _staff_login(
        api_client, "staff-deleted", "StrongPass123!"
    )
    code = last_sms_code()
    staff.delete()

    verify = api_client.post(
        "/api/v1/auth/staff/otp/verify/",
        {"challenge_id": challenge_response.json()["challenge_id"], "code": code},
        format="json",
    )

    assert verify.status_code == 400
    assert verify.json()["error"]["code"] == "invalid_otp"


def test_staff_deactivated_after_challenge_is_rejected(api_client):
    staff = create_staff(
        "staff-inactive-after",
        password="StrongPass123!",
        phone_number="09121000022",
    )
    challenge_response = _staff_login(
        api_client, "staff-inactive-after", "StrongPass123!"
    )
    code = last_sms_code()
    User.objects.filter(pk=staff.pk).update(is_active=False)

    verify = api_client.post(
        "/api/v1/auth/staff/otp/verify/",
        {"challenge_id": challenge_response.json()["challenge_id"], "code": code},
        format="json",
    )

    assert verify.status_code == 403
    assert verify.json()["error"]["code"] == "account_inactive"


def test_customer_cannot_use_staff_password_login(api_client):
    from tests.utils import create_customer

    customer = create_customer("09121000016")

    response = _staff_login(
        api_client, customer.user.username, "not-the-password"
    )

    assert response.status_code == 401
    assert customer.user.check_password("not-the-password") is False
    assert check_password("anything", customer.user.password) is False
