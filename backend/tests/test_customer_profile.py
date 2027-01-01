import pytest

from apps.accounts.models import User
from apps.customers.models import CustomerGroup
from tests.utils import authenticate, create_customer, create_staff

pytestmark = pytest.mark.django_db


def test_customer_can_read_own_profile(api_client):
    customer = create_customer(
        "09120000301",
        customer_type="legal",
        company_name="Chapino Print Co.",
        national_id="1234567890",
        economic_code="EC-123",
    )
    authenticate(api_client, customer.user)

    response = api_client.get("/api/v1/customers/me/")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(customer.id)
    assert body["phone_number"] == "09120000301"
    assert body["customer_type"] == "legal"
    assert body["company_name"] == "Chapino Print Co."
    assert body["group"]["code"] == "normal"
    assert "password" not in response.content.decode()
    assert "code_hash" not in response.content.decode()


def test_customer_can_update_profile_but_not_phone_or_group(api_client):
    customer = create_customer("09120000302")
    original_group = customer.group
    authenticate(api_client, customer.user)

    response = api_client.patch(
        "/api/v1/customers/me/",
        {
            "first_name": "Sara",
            "last_name": "Ahmadi",
            "email": "sara@example.com",
            "phone_number": "09129999999",
            "group": str(
                CustomerGroup.objects.get(code="wholesale").id
            ),
            "is_staff": True,
        },
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["first_name"] == "Sara"
    assert response.json()["last_name"] == "Ahmadi"
    assert response.json()["email"] == "sara@example.com"
    assert response.json()["phone_number"] == "09120000302"
    assert response.json()["group"]["id"] == str(original_group.id)

    customer.refresh_from_db()
    customer.user.refresh_from_db()
    assert customer.user.phone_number == "09120000302"
    assert customer.group == original_group
    assert customer.user.is_staff is False


def test_legal_customer_requires_company_name(api_client):
    customer = create_customer("09120000303")
    authenticate(api_client, customer.user)

    response = api_client.patch(
        "/api/v1/customers/me/",
        {"customer_type": "legal"},
        format="json",
    )

    assert response.status_code == 400
    assert "company_name" in response.json()["error"]["details"]


def test_legal_customer_with_company_name_is_accepted(api_client):
    customer = create_customer("09120000304")
    authenticate(api_client, customer.user)

    response = api_client.patch(
        "/api/v1/customers/me/",
        {"customer_type": "legal", "company_name": "Legal Name"},
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["customer_type"] == "legal"


def test_invalid_email_is_rejected(api_client):
    customer = create_customer("09120000305")
    authenticate(api_client, customer.user)

    response = api_client.patch(
        "/api/v1/customers/me/",
        {"email": "not-an-email"},
        format="json",
    )

    assert response.status_code == 400
    assert "email" in response.json()["error"]["details"]


def test_customer_profile_requires_authentication_and_profile(api_client):
    anonymous = api_client.get("/api/v1/customers/me/")

    staff = create_staff(
        "staff-no-customer",
        password="StrongPass123!",
        phone_number="09121000301",
    )
    authenticate(api_client, staff)
    staff_response = api_client.get("/api/v1/customers/me/")

    assert anonymous.status_code == 401
    assert staff_response.status_code == 403
    assert (
        staff_response.json()["error"]["code"] == "permission_denied"
    )


def test_customer_cannot_be_promoted_to_staff_via_profile(api_client):
    customer = create_customer("09120000306")
    authenticate(api_client, customer.user)

    api_client.patch(
        "/api/v1/customers/me/",
        {"is_superuser": True, "is_staff": True},
        format="json",
    )

    user = User.objects.get(pk=customer.user.pk)
    assert user.is_staff is False
    assert user.is_superuser is False
