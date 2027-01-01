import uuid

import pytest
from django.contrib.auth.models import Group, Permission

from tests.catalog_helpers import (
    full_catalog_staff,
    staff_with_catalog_perms,
)
from tests.utils import authenticate, create_customer, create_staff

pytestmark = pytest.mark.django_db

ADMIN_PREFIX = "/api/v1/catalog/admin/"
ENDPOINTS = [
    (f"{ADMIN_PREFIX}categories/", "productcategory"),
    (f"{ADMIN_PREFIX}production-methods/", "productionmethod"),
    (f"{ADMIN_PREFIX}products/", "product"),
    (f"{ADMIN_PREFIX}product-production-methods/", "productproductionmethod"),
    (f"{ADMIN_PREFIX}attributes/", "productattribute"),
    (f"{ADMIN_PREFIX}attribute-values/", "productattributevalue"),
    (f"{ADMIN_PREFIX}option-groups/", "productoptiongroup"),
    (f"{ADMIN_PREFIX}options/", "productoption"),
    (f"{ADMIN_PREFIX}option-values/", "productoptionvalue"),
    (f"{ADMIN_PREFIX}variants/", "productvariant"),
    (f"{ADMIN_PREFIX}images/", "productimage"),
    (f"{ADMIN_PREFIX}documents/", "productdocument"),
]


def test_staff_without_catalog_permissions_is_denied_every_staff_endpoint(
    api_client,
):
    staff = staff_with_catalog_perms()
    authenticate(api_client, staff)
    missing_id = uuid.uuid4()

    for list_path, model_name in ENDPOINTS:
        detail_path = f"{list_path}{missing_id}/"
        assert api_client.get(list_path).status_code == 403, model_name
        assert (
            api_client.post(list_path, {}, format="json").status_code == 403
        ), model_name
        assert api_client.get(detail_path).status_code == 403, model_name
        assert (
            api_client.patch(detail_path, {}, format="json").status_code == 403
        ), model_name
        assert api_client.delete(detail_path).status_code == 403, model_name


def test_view_permission_only_allows_reads_for_each_catalog_model(api_client):
    missing_id = uuid.uuid4()
    for list_path, model_name in ENDPOINTS:
        staff = staff_with_catalog_perms(f"view_{model_name}")
        authenticate(api_client, staff)
        detail_path = f"{list_path}{missing_id}/"

        assert api_client.get(list_path).status_code == 200, model_name
        assert api_client.get(detail_path).status_code == 404, model_name
        assert (
            api_client.post(list_path, {}, format="json").status_code == 403
        ), model_name
        assert (
            api_client.patch(detail_path, {}, format="json").status_code == 403
        ), model_name
        assert api_client.delete(detail_path).status_code == 403, model_name


def test_catalog_permissions_are_scoped_per_model_and_action(api_client):
    category_viewer = staff_with_catalog_perms("view_productcategory")
    authenticate(api_client, category_viewer)
    assert api_client.get(f"{ADMIN_PREFIX}categories/").status_code == 200
    assert api_client.get(f"{ADMIN_PREFIX}products/").status_code == 403
    assert (
        api_client.get(f"{ADMIN_PREFIX}production-methods/").status_code == 403
    )
    assert (
        api_client.post(
            f"{ADMIN_PREFIX}categories/",
            {"code": "no-add", "name": "No Add"},
            format="json",
        ).status_code
        == 403
    )

    category_creator = staff_with_catalog_perms("add_productcategory")
    authenticate(api_client, category_creator)
    assert api_client.get(f"{ADMIN_PREFIX}categories/").status_code == 403
    created = api_client.post(
        f"{ADMIN_PREFIX}categories/",
        {"code": "creator-cat", "name": "Creator Cat"},
        format="json",
    )
    assert created.status_code == 201


def test_other_app_view_permission_does_not_grant_catalog_access(api_client):
    staff = create_staff(
        username="customer-perm-staff", phone_number=None
    )
    group = Group.objects.create(name="customer-view-only")
    group.permissions.set(
        Permission.objects.filter(
            content_type__app_label="customers", codename="view_customer"
        )
    )
    staff.groups.add(group)
    authenticate(api_client, staff)

    assert api_client.get(f"{ADMIN_PREFIX}products/").status_code == 403
    assert api_client.get(f"{ADMIN_PREFIX}categories/").status_code == 403


def test_non_staff_customer_and_anonymous_cannot_use_staff_catalog(
    api_client,
):
    anonymous = api_client.get(f"{ADMIN_PREFIX}products/")
    assert anonymous.status_code == 401

    customer = create_customer("09120000999")
    group = Group.objects.create(name="customer-all-catalog")
    group.permissions.set(
        Permission.objects.filter(content_type__app_label="catalog")
    )
    customer.user.groups.add(group)
    authenticate(api_client, customer.user)

    assert api_client.get(f"{ADMIN_PREFIX}products/").status_code == 403
    assert api_client.get(f"{ADMIN_PREFIX}categories/").status_code == 403

    # Public catalog remains readable for any authenticated user.
    assert api_client.get("/api/v1/catalog/products/").status_code == 200


def test_full_catalog_staff_can_read_all_admin_lists(api_client):
    authenticate(api_client, full_catalog_staff())
    for list_path, model_name in ENDPOINTS:
        response = api_client.get(list_path)
        assert response.status_code == 200, model_name
