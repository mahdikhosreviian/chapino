import pytest

from apps.customers.models import CustomerAddress
from tests.utils import authenticate, create_customer, create_staff

pytestmark = pytest.mark.django_db

ADDRESS = {
    "label": "home",
    "receiver_name": "Sara Ahmadi",
    "receiver_phone": "09121234567",
    "province": "Tehran",
    "city": "Tehran",
    "postal_code": "12345-67890",
    "address_line": "Street 1, No. 2",
}


def _create(api_client, payload=None):
    return api_client.post(
        "/api/v1/customers/me/addresses/",
        payload or ADDRESS,
        format="json",
    )


def test_first_address_becomes_default(api_client):
    customer = create_customer("09120000401")
    authenticate(api_client, customer.user)

    response = _create(api_client, {**ADDRESS, "is_default": False})

    assert response.status_code == 201
    assert response.json()["is_default"] is True
    assert response.json()["postal_code"] == "1234567890"
    assert response.json()["receiver_phone"] == "09121234567"


def test_only_one_default_address_is_kept(api_client):
    customer = create_customer("09120000402")
    authenticate(api_client, customer.user)
    first = _create(api_client).json()
    second = _create(
        api_client,
        {
            **ADDRESS,
            "label": "work",
            "address_line": "Street 2",
            "is_default": True,
        },
    ).json()

    first_row = CustomerAddress.objects.get(pk=first["id"])
    second_row = CustomerAddress.objects.get(pk=second["id"])
    assert first_row.is_default is False
    assert second_row.is_default is True
    assert (
        CustomerAddress.objects.filter(
            customer=customer, is_default=True
        ).count()
        == 1
    )


def test_customer_can_switch_default_address(api_client):
    customer = create_customer("09120000403")
    authenticate(api_client, customer.user)
    first = _create(api_client).json()
    second = _create(
        api_client, {**ADDRESS, "label": "work"}
    ).json()

    response = api_client.patch(
        f"/api/v1/customers/me/addresses/{second['id']}/",
        {"is_default": True},
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["is_default"] is True
    assert CustomerAddress.objects.get(pk=first["id"]).is_default is False


def test_addresses_are_scoped_to_the_authenticated_customer(api_client):
    owner = create_customer("09120000404")
    other = create_customer("09120000405")
    owner_address = CustomerAddress.objects.create(
        customer=owner,
        is_default=True,
        **{**ADDRESS, "postal_code": "1234567890"},
    )
    other_address = CustomerAddress.objects.create(
        customer=other,
        is_default=True,
        **{
            **ADDRESS,
            "postal_code": "9876543210",
            "receiver_name": "Other",
        },
    )
    authenticate(api_client, owner.user)

    list_response = api_client.get("/api/v1/customers/me/addresses/")
    detail_response = api_client.get(
        f"/api/v1/customers/me/addresses/{other_address.id}/"
    )
    patch_response = api_client.patch(
        f"/api/v1/customers/me/addresses/{other_address.id}/",
        {"city": "Karaj"},
        format="json",
    )
    delete_response = api_client.delete(
        f"/api/v1/customers/me/addresses/{other_address.id}/"
    )

    assert list_response.status_code == 200
    assert [item["id"] for item in list_response.json()["results"]] == [
        str(owner_address.id)
    ]
    for response in (detail_response, patch_response, delete_response):
        assert response.status_code == 404
    assert CustomerAddress.objects.filter(pk=other_address.pk).exists()


def test_address_validation_rejects_bad_phone_and_postal_code(api_client):
    customer = create_customer("09120000406")
    authenticate(api_client, customer.user)

    bad_phone = _create(api_client, {**ADDRESS, "receiver_phone": "123"})
    bad_postal = _create(
        api_client, {**ADDRESS, "postal_code": "123"}
    )

    assert bad_phone.status_code == 400
    assert "receiver_phone" in bad_phone.json()["error"]["details"]
    assert bad_postal.status_code == 400
    assert "postal_code" in bad_postal.json()["error"]["details"]


def test_customer_can_update_and_delete_own_address(api_client):
    customer = create_customer("09120000407")
    authenticate(api_client, customer.user)
    address = _create(api_client).json()

    updated = api_client.patch(
        f"/api/v1/customers/me/addresses/{address['id']}/",
        {"city": "Isfahan", "label": "office"},
        format="json",
    )
    deleted = api_client.delete(
        f"/api/v1/customers/me/addresses/{address['id']}/"
    )
    listing = api_client.get("/api/v1/customers/me/addresses/")

    assert updated.status_code == 200
    assert updated.json()["city"] == "Isfahan"
    assert deleted.status_code == 204
    assert listing.json()["count"] == 0


def test_address_endpoints_require_a_customer_profile(api_client):
    anonymous = api_client.get("/api/v1/customers/me/addresses/")
    staff = create_staff(
        "staff-address",
        password="StrongPass123!",
        phone_number="09121000401",
    )
    authenticate(api_client, staff)
    staff_response = api_client.get("/api/v1/customers/me/addresses/")

    assert anonymous.status_code == 401
    assert staff_response.status_code == 403
