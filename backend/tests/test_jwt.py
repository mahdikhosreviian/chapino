import pytest

from apps.accounts.models import User
from tests.utils import authenticate, create_customer, customer_otp_login

pytestmark = pytest.mark.django_db


def test_customer_login_returns_working_access_token(api_client):
    login = customer_otp_login(api_client, "09120000201")

    assert login.status_code == 200
    access = login.json()["access"]
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    me = api_client.get("/api/v1/users/me/")

    assert me.status_code == 200
    assert me.json()["phone_number"] == "09120000201"
    assert me.json()["is_staff"] is False


def test_refresh_token_rotation_blacklists_the_old_token(api_client):
    login = customer_otp_login(api_client, "09120000202")
    old_refresh = login.json()["refresh"]

    refreshed = api_client.post(
        "/api/v1/auth/token/refresh/",
        {"refresh": old_refresh},
        format="json",
    )

    assert refreshed.status_code == 200
    assert refreshed.json()["access"]
    assert refreshed.json()["refresh"] != old_refresh

    replay = api_client.post(
        "/api/v1/auth/token/refresh/",
        {"refresh": old_refresh},
        format="json",
    )
    assert replay.status_code == 401


def test_logout_blacklists_a_refresh_token(api_client):
    login = customer_otp_login(api_client, "09120000203")
    refresh = login.json()["refresh"]

    logout = api_client.post(
        "/api/v1/auth/logout/", {"refresh": refresh}, format="json"
    )
    assert logout.status_code == 200
    assert logout.json()["detail"]

    refreshed = api_client.post(
        "/api/v1/auth/token/refresh/",
        {"refresh": refresh},
        format="json",
    )
    assert refreshed.status_code == 401


def test_logout_all_revokes_every_refresh_token(api_client):
    first = customer_otp_login(api_client, "09120000204")
    second = api_client.post(
        "/api/v1/auth/token/refresh/",
        {"refresh": first.json()["refresh"]},
        format="json",
    )
    assert second.status_code == 200
    current_refresh = second.json()["refresh"]

    api_client.credentials(
        HTTP_AUTHORIZATION=f"Bearer {second.json()['access']}"
    )
    logout_all = api_client.post("/api/v1/auth/logout-all/")

    assert logout_all.status_code == 200
    for token in (first.json()["refresh"], current_refresh):
        response = api_client.post(
            "/api/v1/auth/token/refresh/",
            {"refresh": token},
            format="json",
        )
        assert response.status_code == 401


def test_missing_or_invalid_access_token_is_rejected(api_client):
    anonymous = api_client.get("/api/v1/users/me/")
    api_client.credentials(HTTP_AUTHORIZATION="Bearer not-a-token")
    invalid = api_client.get("/api/v1/users/me/")

    assert anonymous.status_code == 401
    assert invalid.status_code == 401


def test_access_token_for_inactive_user_is_rejected(api_client):
    customer = create_customer("09120000205")
    access = authenticate(api_client, customer.user)
    User.objects.filter(pk=customer.user.pk).update(is_active=False)

    response = api_client.get("/api/v1/users/me/")

    assert response.status_code == 401
    assert access


def test_staff_token_has_staff_claim_and_customer_id_is_null(api_client):
    from tests.utils import create_staff

    staff = create_staff(
        "staff-token", password="StrongPass123!", phone_number="09121000020"
    )
    authenticate(api_client, staff)

    me = api_client.get("/api/v1/users/me/")

    assert me.status_code == 200
    assert me.json()["is_staff"] is True
    assert me.json()["customer_id"] is None
    assert me.json()["permissions"] == []
