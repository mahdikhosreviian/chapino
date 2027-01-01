import pytest
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command

from apps.customers.models import CustomerGroup
from tests.utils import authenticate, create_customer, create_staff

pytestmark = pytest.mark.django_db


def _permission(codename: str) -> Permission:
    return Permission.objects.get(
        codename=codename,
        content_type__app_label="customers",
    )


def _staff_with(*codepames: str):
    staff = create_staff(
        username=f"staff-{'-'.join(codepames) or 'none'}",
        password="StrongPass123!",
        phone_number=None,
    )
    group = Group.objects.create(name=f"group-{'-'.join(codepames) or 'none'}")
    group.permissions.set([_permission(codename) for codename in codepames])
    staff.groups.add(group)
    return staff


def test_staff_customer_list_requires_view_permission(api_client):
    customer = create_customer(
        "09120000501",
        customer_type="legal",
        company_name="Searchable Print Co.",
    )
    viewer = _staff_with("view_customer")
    without_permission = _staff_with()
    authenticate(api_client, viewer)

    response = api_client.get("/api/v1/customers/")
    filtered = api_client.get("/api/v1/customers/?customer_type=legal")
    searched = api_client.get("/api/v1/customers/?search=Searchable")

    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["results"][0]["id"] == str(customer.id)
    assert response.json()["results"][0]["user"]["phone_number"] == (
        "09120000501"
    )
    assert filtered.json()["count"] == 1
    assert searched.json()["count"] == 1

    api_client.credentials()
    authenticate(api_client, without_permission)
    forbidden = api_client.get("/api/v1/customers/")

    assert forbidden.status_code == 403


def test_customer_and_anonymous_cannot_use_staff_customer_api(api_client):
    customer = create_customer("09120000502")
    anonymous = api_client.get("/api/v1/customers/")
    authenticate(api_client, customer.user)
    customer_response = api_client.get("/api/v1/customers/")

    assert anonymous.status_code == 401
    assert customer_response.status_code == 403


def test_staff_customer_detail_includes_addresses(api_client):
    from apps.customers.models import CustomerAddress

    customer = create_customer("09120000503")
    CustomerAddress.objects.create(
        customer=customer,
        receiver_name="Receiver",
        receiver_phone="09121234567",
        province="Tehran",
        city="Tehran",
        postal_code="1234567890",
        address_line="Street 1",
        is_default=True,
    )
    authenticate(api_client, _staff_with("view_customer"))

    response = api_client.get(f"/api/v1/customers/{customer.id}/")

    assert response.status_code == 200
    assert response.json()["address_count"] == 1
    assert len(response.json()["addresses"]) == 1
    assert response.json()["addresses"][0]["receiver_name"] == "Receiver"


def test_customer_group_api_enforces_model_permissions(api_client):
    list_only = _staff_with("view_customergroup")
    authenticate(api_client, list_only)

    listing = api_client.get("/api/v1/customer-groups/")
    create_forbidden = api_client.post(
        "/api/v1/customer-groups/",
        {"code": "partner", "name": "Partners"},
        format="json",
    )

    assert listing.status_code == 200
    assert create_forbidden.status_code == 403

    # All five specification codes are seeded; free "partner" to exercise a
    # real create through the API.
    CustomerGroup.objects.filter(code="partner").delete()
    creator = _staff_with("view_customergroup", "add_customergroup")
    authenticate(api_client, creator)
    created = api_client.post(
        "/api/v1/customer-groups/",
        {"code": "partner", "name": "Partners"},
        format="json",
    )

    assert created.status_code == 201
    assert created.json()["code"] == "partner"
    assert created.json()["customer_count"] == 0


def test_group_code_is_immutable_and_seeded_groups_exist(api_client):
    assert CustomerGroup.objects.count() == 5
    group = CustomerGroup.objects.get(code="partner")
    authenticate(
        api_client,
        _staff_with("view_customergroup", "change_customergroup"),
    )

    response = api_client.patch(
        f"/api/v1/customer-groups/{group.id}/",
        {"code": "normal", "name": "Renamed"},
        format="json",
    )

    assert response.status_code == 400
    assert "code" in response.json()["error"]["details"]


def test_group_in_use_cannot_be_deleted(api_client):
    create_customer("09120000504")
    normal = CustomerGroup.objects.get(code="normal")
    authenticate(
        api_client,
        _staff_with(
            "view_customergroup",
            "delete_customergroup",
        ),
    )

    response = api_client.delete(f"/api/v1/customer-groups/{normal.id}/")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "group_in_use"
    assert CustomerGroup.objects.filter(pk=normal.pk).exists()


def test_unused_group_can_be_deleted(api_client):
    group = CustomerGroup.objects.get(code="partner")
    authenticate(
        api_client,
        _staff_with(
            "view_customergroup",
            "delete_customergroup",
        ),
    )

    response = api_client.delete(f"/api/v1/customer-groups/{group.id}/")

    assert response.status_code == 204
    assert not CustomerGroup.objects.filter(pk=group.pk).exists()


def test_seed_roles_command_is_idempotent():
    call_command("seed_roles")
    first_count = Group.objects.filter(
        name__in=[
            "owner",
            "order_manager",
            "prepress",
            "production_operator",
            "warehouse",
            "accountant",
            "support",
            "viewer",
        ]
    ).count()
    call_command("seed_roles")
    second_count = Group.objects.filter(
        name__in=[
            "owner",
            "order_manager",
            "prepress",
            "production_operator",
            "warehouse",
            "accountant",
            "support",
            "viewer",
        ]
    ).count()

    assert first_count == 8
    assert second_count == 8
