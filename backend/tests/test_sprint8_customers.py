"""Sprint 8 CRM, organization and credit tests (PostgreSQL)."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.customers import constants, errors
from apps.customers import services as crm_services
from apps.customers.models import (
    Customer,
    CustomerActivity,
    CustomerContact,
    CustomerGroup,
    CustomerTag,
    Organization,
    OrganizationMember,
    OrganizationRole,
)
from tests.sprint8_helpers import (
    all_customer_staff,
    api_client_for,
    assert_error,
    assert_list,
    make_customer,
    make_customer_staff,
    make_org_role,
    make_staff_user,
)

pytestmark = pytest.mark.django_db

CUSTOMERS = "/api/v1/customers"
GROUPS = "/api/v1/customer-groups"
ORGS = "/api/v1/organizations"


def _contact_payload(**overrides):
    payload = {
        "full_name": "Synthetic Contact",
        "role_title": "Buyer",
        "phone": "09120000000",
        "email": "contact@example.test",
        "notes": "Synthetic notes",
        "is_primary": False,
        "is_active": True,
    }
    payload.update(overrides)
    return payload


def _discount_payload(**overrides):
    now = timezone.now()
    payload = {
        "code": "SYNTH-10",
        "name": "Synthetic discount",
        "description": "Synthetic discount description",
        "discount_type": "percentage",
        "percentage": "10.5000",
        "valid_from": (now + timedelta(minutes=1)).isoformat(),
        "valid_until": (now + timedelta(days=2)).isoformat(),
        "is_active": True,
    }
    payload.update(overrides)
    return payload


def _org_payload(**overrides):
    payload = {
        "name": "Synthetic Org",
        "legal_name": "Synthetic Org LLC",
        "national_id": "1234567890",
        "economic_code": "EC-999",
        "phone": "02100000000",
        "email": "org@example.test",
        "address": "Synthetic address",
        "notes": "Synthetic org notes",
        "is_active": True,
    }
    payload.update(overrides)
    return payload


# --- Staff customer profile / CRM filters ----------------------------------


def test_staff_customer_detail_update_audits_only_real_changes():
    customer = make_customer()
    actor = all_customer_staff()
    client = api_client_for(actor)

    before = client.get(f"{CUSTOMERS}/{customer.id}/")
    assert before.status_code == 200, before.content
    assert before.json()["company_name"] == ""

    response = client.patch(
        f"{CUSTOMERS}/{customer.id}/",
        {
            "customer_type": "legal",
            "company_name": "Synthetic Legal Customer",
            "national_id": "1111111111",
            "economic_code": "EC-111",
            "request_id": "req-customer-update",
        },
        format="json",
    )
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["customer_type"] == "legal"
    assert body["company_name"] == "Synthetic Legal Customer"
    assert body["national_id"] == "1111111111"
    assert body["economic_code"] == "EC-111"

    customer.refresh_from_db()
    assert customer.customer_type == "legal"
    assert customer.company_name == "Synthetic Legal Customer"
    audits = AuditLog.objects.filter(
        action=constants.ACTION_CUSTOMER_UPDATE, entity_id=str(customer.id)
    )
    assert audits.count() == 1
    assert audits.first().request_id == "req-customer-update"
    assert CustomerActivity.objects.filter(
        customer=customer, activity_type="profile_updated"
    ).count() == 1

    # A no-op update must not add another audit or activity row.
    noop = client.patch(
        f"{CUSTOMERS}/{customer.id}/",
        {"company_name": "Synthetic Legal Customer"},
        format="json",
    )
    assert noop.status_code == 200
    assert audits.count() == 1
    assert CustomerActivity.objects.filter(
        customer=customer, activity_type="profile_updated"
    ).count() == 1


def test_staff_customer_update_validates_legal_name_and_group():
    customer = make_customer()
    actor = all_customer_staff()
    client = api_client_for(actor)

    missing_name = client.patch(
        f"{CUSTOMERS}/{customer.id}/",
        {"customer_type": "legal", "company_name": "  "},
        format="json",
    )
    error = assert_error(missing_name, 400, "invalid_customer_input")
    assert "company_name" in error["details"]

    bad_group = client.patch(
        f"{CUSTOMERS}/{customer.id}/",
        {"group": str(uuid4())},
        format="json",
    )
    error = assert_error(bad_group, 400, "invalid_customer_input")
    assert "group" in error["details"]

    group = CustomerGroup.objects.get(code="wholesale")
    changed = client.patch(
        f"{CUSTOMERS}/{customer.id}/",
        {"group": str(group.id)},
        format="json",
    )
    assert changed.status_code == 200, changed.content
    assert changed.json()["group"]["code"] == "wholesale"

    cleared = client.patch(
        f"{CUSTOMERS}/{customer.id}/",
        {"group": None},
        format="json",
    )
    assert cleared.status_code == 200
    assert cleared.json()["group"] is None
    customer.refresh_from_db()
    assert customer.group is None


def test_staff_customer_permissions_are_method_specific():
    customer = make_customer()
    viewer = make_customer_staff("view_customer")
    client = api_client_for(viewer)

    assert client.get(f"{CUSTOMERS}/{customer.id}/").status_code == 200
    denied = client.patch(
        f"{CUSTOMERS}/{customer.id}/",
        {"company_name": "Denied"},
        format="json",
    )
    assert denied.status_code == 403

    no_perms = api_client_for(make_staff_user())
    assert no_perms.get(f"{CUSTOMERS}/{customer.id}/").status_code == 403

    anonymous = api_client_for(make_customer().user)
    assert anonymous.get(f"{CUSTOMERS}/{customer.id}/").status_code == 403


def test_staff_customer_list_filters_by_tag_and_organization():
    customer = make_customer()
    other = make_customer()
    actor = all_customer_staff()
    crm_services.add_tag(
        actor=actor, customer_id=customer.id, label="VIP"
    )
    org = crm_services.create_organization(
        actor=actor, data={"name": "Filter Org"}
    )
    crm_services.add_organization_member(
        actor=actor,
        organization_id=org.id,
        data={
            "customer": customer.id,
            "role": OrganizationRole.objects.get(code="owner").id,
        },
    )
    client = api_client_for(actor)

    by_tag = assert_list(client.get(f"{CUSTOMERS}/?tag=vip"))
    assert [row["id"] for row in by_tag["results"]] == [str(customer.id)]

    by_org = assert_list(client.get(f"{CUSTOMERS}/?organization={org.id}"))
    assert [row["id"] for row in by_org["results"]] == [str(customer.id)]
    assert str(other.id) not in [row["id"] for row in by_org["results"]]

    by_group = assert_list(
        client.get(f"{CUSTOMERS}/?group__code=normal")
    )
    assert by_group["count"] == 2


# --- Customer self contacts and staff contacts ------------------------------


def test_customer_self_contacts_crud_and_primary_uniqueness():
    customer = make_customer()
    other_customer = make_customer()
    client = api_client_for(customer.user)

    created = client.post(
        f"{CUSTOMERS}/me/contacts/",
        _contact_payload(full_name="Primary Contact", is_primary=True),
        format="json",
    )
    assert created.status_code == 201, created.content
    first = created.json()
    assert first["full_name"] == "Primary Contact"
    assert first["is_primary"] is True

    second = client.post(
        f"{CUSTOMERS}/me/contacts/",
        _contact_payload(full_name="New Primary", is_primary=True),
        format="json",
    )
    assert second.status_code == 201, second.content
    old = CustomerContact.objects.get(pk=first["id"])
    assert old.is_primary is False
    assert old.is_active is True

    listing = assert_list(client.get(f"{CUSTOMERS}/me/contacts/"))
    assert listing["count"] == 2

    # Another customer cannot see or mutate these contacts.
    other_client = api_client_for(other_customer.user)
    assert (
        other_client.get(
            f"{CUSTOMERS}/me/contacts/{first['id']}/"
        ).status_code
        == 404
    )
    assert (
        other_client.patch(
            f"{CUSTOMERS}/me/contacts/{first['id']}/",
            {"full_name": "Stolen"},
            format="json",
        ).status_code
        == 404
    )
    assert (
        other_client.delete(
            f"{CUSTOMERS}/me/contacts/{first['id']}/"
        ).status_code
        == 404
    )

    # Inactive contact cannot be primary.
    invalid = client.post(
        f"{CUSTOMERS}/me/contacts/",
        _contact_payload(is_primary=True, is_active=False),
        format="json",
    )
    error = assert_error(invalid, 400, "invalid_customer_input")
    assert "is_primary" in error["details"]

    # Patch inactive contact clears primary and rejects primary+inactive.
    deactivated = client.patch(
        f"{CUSTOMERS}/me/contacts/{second.json()['id']}/",
        {"is_active": False},
        format="json",
    )
    assert deactivated.status_code == 200, deactivated.content
    assert deactivated.json()["is_active"] is False
    assert deactivated.json()["is_primary"] is False

    explicit_conflict = client.patch(
        f"{CUSTOMERS}/me/contacts/{second.json()['id']}/",
        {"is_active": False, "is_primary": True},
        format="json",
    )
    error = assert_error(explicit_conflict, 400, "invalid_customer_input")
    assert "is_primary" in error["details"]

    conflict = client.patch(
        f"{CUSTOMERS}/me/contacts/{second.json()['id']}/",
        {"is_primary": True},
        format="json",
    )
    error = assert_error(conflict, 400, "invalid_customer_input")
    assert "is_primary" in error["details"]

    promoted = client.patch(
        f"{CUSTOMERS}/me/contacts/{second.json()['id']}/",
        {"is_active": True, "is_primary": True},
        format="json",
    )
    assert promoted.status_code == 200, promoted.content
    assert promoted.json()["is_primary"] is True
    old.refresh_from_db()
    assert old.is_primary is False

    note = client.patch(
        f"{CUSTOMERS}/me/contacts/{second.json()['id']}/",
        {"request_id": "req-noop"},
        format="json",
    )
    assert note.status_code == 200
    assert note.json()["full_name"] == "New Primary"

    deleted = client.delete(f"{CUSTOMERS}/me/contacts/{first['id']}/")
    assert deleted.status_code == 204
    assert not CustomerContact.objects.filter(pk=first["id"]).exists()


def test_self_contact_endpoints_require_customer_profile():
    staff = make_staff_user()
    client = api_client_for(staff)
    assert client.get(f"{CUSTOMERS}/me/contacts/").status_code == 403
    assert (
        client.post(
            f"{CUSTOMERS}/me/contacts/",
            _contact_payload(),
            format="json",
        ).status_code
        == 403
    )


def test_staff_contacts_permissions_scoping_and_activity():
    customer = make_customer()
    other = make_customer()
    actor = all_customer_staff()
    client = api_client_for(actor)

    created = client.post(
        f"{CUSTOMERS}/{customer.id}/contacts/",
        _contact_payload(full_name="Staff Contact", email="staff@example.test"),
        format="json",
    )
    assert created.status_code == 201, created.content
    contact = created.json()

    assert_list(client.get(f"{CUSTOMERS}/{customer.id}/contacts/"))
    assert (
        client.get(f"{CUSTOMERS}/{other.id}/contacts/").json()["count"] == 0
    )
    assert_error(
        client.get(f"{CUSTOMERS}/{other.id}/contacts/{contact['id']}/"),
        404,
    )
    assert_error(
        client.patch(
            f"{CUSTOMERS}/{other.id}/contacts/{contact['id']}/",
            {"full_name": "Wrong customer"},
            format="json",
        ),
        404,
    )
    assert (
        client.post(
            f"{CUSTOMERS}/{uuid4()}/contacts/",
            _contact_payload(),
            format="json",
        ).status_code
        == 404
    )

    updated = client.patch(
        f"{CUSTOMERS}/{customer.id}/contacts/{contact['id']}/",
        {"role_title": "Manager", "is_primary": True},
        format="json",
    )
    assert updated.status_code == 200, updated.content
    assert updated.json()["role_title"] == "Manager"
    assert updated.json()["is_primary"] is True

    assert AuditLog.objects.filter(
        action=constants.ACTION_CONTACT_CREATE, entity_id=contact["id"]
    ).exists()
    assert AuditLog.objects.filter(
        action=constants.ACTION_CONTACT_UPDATE, entity_id=contact["id"]
    ).exists()
    assert CustomerActivity.objects.filter(
        customer=customer, activity_type="contact_created"
    ).exists()

    # Permission boundaries
    viewer = make_customer_staff("view_customercontact")
    viewer_client = api_client_for(viewer)
    assert_list(viewer_client.get(f"{CUSTOMERS}/{customer.id}/contacts/"))
    assert (
        viewer_client.post(
            f"{CUSTOMERS}/{customer.id}/contacts/",
            _contact_payload(),
            format="json",
        ).status_code
        == 403
    )
    assert (
        viewer_client.patch(
            f"{CUSTOMERS}/{customer.id}/contacts/{contact['id']}/",
            {"full_name": "Denied"},
            format="json",
        ).status_code
        == 403
    )
    assert (
        viewer_client.delete(
            f"{CUSTOMERS}/{customer.id}/contacts/{contact['id']}/"
        ).status_code
        == 403
    )
    assert (
        api_client_for(customer.user)
        .get(f"{CUSTOMERS}/{customer.id}/contacts/")
        .status_code
        == 403
    )

    remover = make_customer_staff("delete_customercontact")
    removed = api_client_for(remover).delete(
        f"{CUSTOMERS}/{customer.id}/contacts/{contact['id']}/"
    )
    assert removed.status_code == 204
    assert AuditLog.objects.filter(
        action=constants.ACTION_CONTACT_DELETE, entity_id=contact["id"]
    ).exists()


def test_contact_service_validation_and_errors():
    customer = make_customer()
    actor = all_customer_staff()

    with pytest.raises(errors.InvalidCustomerInput) as bad_email:
        crm_services.create_contact(
            actor=actor,
            customer_id=customer.id,
            data=_contact_payload(email="not-an-email"),
        )
    assert bad_email.value.field == "email"

    with pytest.raises(errors.CustomerPermissionDenied):
        crm_services.create_contact(
            actor=customer.user,
            customer_id=make_customer().id,
            data=_contact_payload(),
        )

    with pytest.raises(errors.CustomerNotFound):
        crm_services.update_contact(
            actor=actor,
            customer_id=customer.id,
            contact_id=uuid4(),
            data={"full_name": "Missing"},
        )

    with pytest.raises(errors.InvalidCustomerInput):
        crm_services.create_contact(
            actor=actor,
            customer_id=customer.id,
            data=_contact_payload(is_primary="yes"),
        )


# --- Staff notes ------------------------------------------------------------


def test_staff_notes_crud_permissions_and_audit():
    customer = make_customer()
    other = make_customer()
    actor = all_customer_staff()
    client = api_client_for(actor)

    created = client.post(
        f"{CUSTOMERS}/{customer.id}/notes/",
        {"body": "Synthetic internal note", "request_id": "note-req-1"},
        format="json",
    )
    assert created.status_code == 201, created.content
    note = created.json()
    assert note["body"] == "Synthetic internal note"
    assert note["request_id"] == "note-req-1"
    assert note["author_id"] == str(actor.id)
    assert note["author_username"] == actor.username

    listing = assert_list(client.get(f"{CUSTOMERS}/{customer.id}/notes/"))
    assert listing["count"] == 1
    assert_error(
        client.get(f"{CUSTOMERS}/{other.id}/notes/{note['id']}/"), 404
    )
    assert (
        client.post(
            f"{CUSTOMERS}/{uuid4()}/notes/",
            {"body": "Missing customer"},
            format="json",
        ).status_code
        == 404
    )

    patched = client.patch(
        f"{CUSTOMERS}/{customer.id}/notes/{note['id']}/",
        {"body": "Updated synthetic note"},
        format="json",
    )
    assert patched.status_code == 200, patched.content
    assert patched.json()["body"] == "Updated synthetic note"

    assert AuditLog.objects.filter(
        action=constants.ACTION_NOTE_CREATE, entity_id=note["id"]
    ).exists()
    assert AuditLog.objects.filter(
        action=constants.ACTION_NOTE_UPDATE, entity_id=note["id"]
    ).exists()

    # Customers and under-privileged staff cannot use staff notes endpoints.
    assert (
        api_client_for(customer.user)
        .get(f"{CUSTOMERS}/{customer.id}/notes/")
        .status_code
        == 403
    )
    viewer = api_client_for(make_customer_staff("view_customernote"))
    assert_list(viewer.get(f"{CUSTOMERS}/{customer.id}/notes/"))
    assert (
        viewer.post(
            f"{CUSTOMERS}/{customer.id}/notes/",
            {"body": "Denied"},
            format="json",
        ).status_code
        == 403
    )
    assert (
        viewer.patch(
            f"{CUSTOMERS}/{customer.id}/notes/{note['id']}/",
            {"body": "Denied"},
            format="json",
        ).status_code
        == 403
    )


def test_staff_note_validation_errors():
    customer = make_customer()
    actor = all_customer_staff()
    client = api_client_for(actor)

    missing_body = client.post(
        f"{CUSTOMERS}/{customer.id}/notes/", {}, format="json"
    )
    assert missing_body.status_code == 400

    unknown = client.post(
        f"{CUSTOMERS}/{customer.id}/notes/",
        {"body": "Valid", "is_public": True},
        format="json",
    )
    assert unknown.status_code == 400

    with pytest.raises(errors.InvalidCustomerInput):
        crm_services.create_note(
            actor=actor, customer_id=customer.id, body="   "
        )
    with pytest.raises(errors.CustomerNotFound):
        crm_services.update_note(
            actor=actor,
            customer_id=customer.id,
            note_id=uuid4(),
            body="Missing",
        )


# --- Tags -------------------------------------------------------------------


def test_tags_normalize_conflict_delete_and_permissions():
    customer = make_customer()
    other = make_customer()
    actor = all_customer_staff()
    client = api_client_for(actor)

    created = client.post(
        f"{CUSTOMERS}/{customer.id}/tags/",
        {"label": "  VIP   Customer  "},
        format="json",
    )
    assert created.status_code == 201, created.content
    tag = created.json()
    assert tag["label"] == "vip customer"

    duplicate = client.post(
        f"{CUSTOMERS}/{customer.id}/tags/",
        {"label": "vip customer"},
        format="json",
    )
    assert_error(duplicate, 409, "customer_conflict")

    listing = assert_list(client.get(f"{CUSTOMERS}/{customer.id}/tags/"))
    assert listing["count"] == 1
    assert_error(
        client.get(f"{CUSTOMERS}/{other.id}/tags/{tag['id']}/"), 404
    )
    assert (
        client.delete(f"{CUSTOMERS}/{other.id}/tags/{tag['id']}/").status_code
        == 404
    )

    assert AuditLog.objects.filter(
        action=constants.ACTION_TAG_CREATE, entity_id=tag["id"]
    ).exists()
    assert CustomerActivity.objects.filter(
        customer=customer, activity_type="tag_added"
    ).exists()

    viewer = api_client_for(make_customer_staff("view_customertag"))
    assert_list(viewer.get(f"{CUSTOMERS}/{customer.id}/tags/"))
    assert (
        viewer.post(
            f"{CUSTOMERS}/{customer.id}/tags/",
            {"label": "denied"},
            format="json",
        ).status_code
        == 403
    )
    assert (
        viewer.delete(f"{CUSTOMERS}/{customer.id}/tags/{tag['id']}/").status_code
        == 403
    )

    remover = api_client_for(make_customer_staff("delete_customertag"))
    assert (
        remover.delete(
            f"{CUSTOMERS}/{customer.id}/tags/{tag['id']}/"
        ).status_code
        == 204
    )
    assert not CustomerTag.objects.filter(pk=tag["id"]).exists()
    assert AuditLog.objects.filter(
        action=constants.ACTION_TAG_DELETE, entity_id=tag["id"]
    ).exists()

    with pytest.raises(errors.InvalidCustomerInput):
        crm_services.add_tag(
            actor=actor, customer_id=customer.id, label="   "
        )
    with pytest.raises(errors.CustomerNotFound):
        crm_services.delete_tag(
            actor=actor, customer_id=customer.id, tag_id=uuid4()
        )


# --- Discounts --------------------------------------------------------------


def test_discounts_percentage_and_fixed_crud_with_audit():
    customer = make_customer()
    actor = all_customer_staff()
    client = api_client_for(actor)

    percentage = client.post(
        f"{CUSTOMERS}/{customer.id}/discounts/",
        _discount_payload(code="PCT-10"),
        format="json",
    )
    assert percentage.status_code == 201, percentage.content
    pct = percentage.json()
    assert pct["discount_type"] == "percentage"
    assert pct["percentage"] == "10.5000"
    assert pct["amount_toman"] is None
    assert pct["customer_id"] == str(customer.id)

    fixed = client.post(
        f"{CUSTOMERS}/{customer.id}/discounts/",
        {
            **_discount_payload(code="FIX-1000", discount_type="fixed_amount"),
            "percentage": None,
            "amount_toman": 15000,
        },
        format="json",
    )
    assert fixed.status_code == 201, fixed.content
    fixed_body = fixed.json()
    assert fixed_body["amount_toman"] == 15000
    assert fixed_body["percentage"] is None

    # Float / bool money are rejected.
    float_amount = client.post(
        f"{CUSTOMERS}/{customer.id}/discounts/",
        {
            **_discount_payload(code="FLOAT-1", discount_type="fixed_amount"),
            "percentage": None,
            "amount_toman": 10.5,
        },
        format="json",
    )
    assert float_amount.status_code == 400
    bool_amount = client.post(
        f"{CUSTOMERS}/{customer.id}/discounts/",
        {
            **_discount_payload(code="BOOL-1", discount_type="fixed_amount"),
            "percentage": None,
            "amount_toman": True,
        },
        format="json",
    )
    assert bool_amount.status_code == 400
    float_pct = client.post(
        f"{CUSTOMERS}/{customer.id}/discounts/",
        {
            **_discount_payload(code="FLOAT-PCT"),
            "percentage": 10.5,
        },
        format="json",
    )
    assert float_pct.status_code == 400

    duplicate = client.post(
        f"{CUSTOMERS}/{customer.id}/discounts/",
        _discount_payload(code="PCT-10"),
        format="json",
    )
    assert_error(duplicate, 409, "customer_conflict")

    listing = assert_list(
        client.get(f"{CUSTOMERS}/{customer.id}/discounts/")
    )
    assert listing["count"] == 2

    patched = client.patch(
        f"{CUSTOMERS}/{customer.id}/discounts/{pct['id']}/",
        {"name": "Renamed synthetic discount", "is_active": False},
        format="json",
    )
    assert patched.status_code == 200, patched.content
    assert patched.json()["name"] == "Renamed synthetic discount"
    assert patched.json()["is_active"] is False

    # Empty patch returns current representation without extra audit rows.
    audit_count = AuditLog.objects.filter(
        action=constants.ACTION_DISCOUNT_UPDATE, entity_id=pct["id"]
    ).count()
    assert audit_count == 1
    noop = client.patch(
        f"{CUSTOMERS}/{customer.id}/discounts/{pct['id']}/",
        {"request_id": "req-only"},
        format="json",
    )
    assert noop.status_code == 200
    assert (
        AuditLog.objects.filter(
            action=constants.ACTION_DISCOUNT_UPDATE, entity_id=pct["id"]
        ).count()
        == audit_count
    )

    assert AuditLog.objects.filter(
        action=constants.ACTION_DISCOUNT_CREATE, entity_id=pct["id"]
    ).exists()
    assert CustomerActivity.objects.filter(
        customer=customer, activity_type="discount_created"
    ).count() == 2
    assert CustomerActivity.objects.filter(
        customer=customer, activity_type="discount_updated"
    ).count() == 1

    # Cross-customer isolation and permission checks.
    other = make_customer()
    assert_error(
        client.get(f"{CUSTOMERS}/{other.id}/discounts/{pct['id']}/"), 404
    )
    assert (
        client.patch(
            f"{CUSTOMERS}/{other.id}/discounts/{pct['id']}/",
            {"name": "Wrong customer"},
            format="json",
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{CUSTOMERS}/{uuid4()}/discounts/",
            _discount_payload(code="MISSING"),
            format="json",
        ).status_code
        == 404
    )

    viewer = api_client_for(make_customer_staff("view_customerdiscount"))
    assert_list(viewer.get(f"{CUSTOMERS}/{customer.id}/discounts/"))
    assert (
        viewer.post(
            f"{CUSTOMERS}/{customer.id}/discounts/",
            _discount_payload(code="DENIED"),
            format="json",
        ).status_code
        == 403
    )
    assert (
        viewer.patch(
            f"{CUSTOMERS}/{customer.id}/discounts/{pct['id']}/",
            {"name": "Denied"},
            format="json",
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"discount_type": "percentage", "percentage": "0"},
        {"discount_type": "percentage", "percentage": "100.0001"},
        {"discount_type": "percentage", "percentage": "10.12345"},
        {"discount_type": "fixed_amount", "percentage": None, "amount_toman": 0},
        {"discount_type": "fixed_amount", "percentage": None, "amount_toman": -1},
        {"code": "bad code!"},
        {"valid_until": "2020-01-01T00:00:00Z"},
        {"valid_from": "2026-01-01T00:00:00"},
    ],
)
def test_discount_validation_rejects_invalid_values(overrides):
    customer = make_customer()
    actor = all_customer_staff()
    client = api_client_for(actor)
    payload = _discount_payload(**overrides)
    response = client.post(
        f"{CUSTOMERS}/{customer.id}/discounts/",
        payload,
        format="json",
    )
    assert response.status_code == 400, response.content


def test_discount_service_branch_validation_and_update_conflict():
    customer = make_customer()
    actor = all_customer_staff()
    base = _discount_payload(code="SVC-1")
    base["valid_from"] = timezone.now() + timedelta(minutes=1)
    base["valid_until"] = timezone.now() + timedelta(days=2)
    created = crm_services.create_discount(
        actor=actor, customer_id=customer.id, data=base
    )
    second = crm_services.create_discount(
        actor=actor,
        customer_id=customer.id,
        data={**base, "code": "SVC-2"},
    )

    with pytest.raises(errors.CustomerConflict):
        crm_services.update_discount(
            actor=actor,
            customer_id=customer.id,
            discount_id=second.id,
            data={"code": created.code},
        )
    with pytest.raises(errors.InvalidCustomerInput) as exc:
        crm_services.create_discount(
            actor=actor,
            customer_id=customer.id,
            data={**base, "code": "SVC-3", "percentage": "NaN"},
        )
    assert exc.value.field == "percentage"
    with pytest.raises(errors.InvalidCustomerInput) as exc:
        crm_services.create_discount(
            actor=actor,
            customer_id=customer.id,
            data={**base, "code": "SVC-4", "valid_until": base["valid_from"]},
        )
    assert exc.value.field == "valid_until"
    with pytest.raises(errors.CustomerNotFound):
        crm_services.update_discount(
            actor=actor,
            customer_id=customer.id,
            discount_id=uuid4(),
            data={"name": "Missing"},
        )


# --- Activity ---------------------------------------------------------------


def test_activity_list_is_staff_permission_scoped_and_append_only():
    customer = make_customer()
    actor = all_customer_staff()
    crm_services.add_tag(actor=actor, customer_id=customer.id, label="activity")
    client = api_client_for(actor)

    listing = assert_list(client.get(f"{CUSTOMERS}/{customer.id}/activities/"))
    assert listing["count"] >= 1
    assert listing["results"][0]["activity_type"] == "tag_added"
    assert listing["results"][0]["actor_id"] == str(actor.id)

    assert_error(
        client.get(f"{CUSTOMERS}/{uuid4()}/activities/"), 404
    )
    viewer = api_client_for(make_customer_staff("view_customeractivity"))
    assert assert_list(
        viewer.get(f"{CUSTOMERS}/{customer.id}/activities/")
    )["count"] >= 1
    assert (
        api_client_for(make_staff_user())
        .get(f"{CUSTOMERS}/{customer.id}/activities/")
        .status_code
        == 403
    )
    assert (
        api_client_for(customer.user)
        .get(f"{CUSTOMERS}/{customer.id}/activities/")
        .status_code
        == 403
    )


def test_record_customer_activity_sanitization_and_validation():
    customer = make_customer()
    activity = crm_services.record_customer_activity(
        customer=customer,
        activity_type="system_check",
        summary="Synthetic system check",
        metadata={"count": 2, "flag": True},
    )
    assert activity.system_actor == "system"
    assert activity.actor is None
    assert activity.metadata == {"count": 2, "flag": True}

    with pytest.raises(errors.InvalidCustomerInput) as exc:
        crm_services.record_customer_activity(
            customer=customer,
            activity_type="bad",
            summary="Float not allowed",
            metadata={"amount": 1.5},
        )
    assert exc.value.field == "metadata"

    with pytest.raises(errors.InvalidCustomerInput):
        crm_services.record_customer_activity(
            customer=customer,
            activity_type="bad",
            summary="Sensitive key",
            metadata={"password": "secret"},
        )

    with pytest.raises(errors.InvalidCustomerInput):
        crm_services.record_customer_activity(
            customer=customer,
            activity_type="bad",
            summary="Non object",
            metadata=["list"],
        )

    with pytest.raises(errors.InvalidCustomerInput):
        crm_services.record_customer_activity(
            customer=customer,
            activity_type="  ",
            summary="Synthetic",
        )


# --- Customer groups --------------------------------------------------------


def test_customer_group_update_annotates_customer_count():
    group = CustomerGroup.objects.get(code="partner")
    customer = make_customer()
    customer.group = group
    customer.save(update_fields=["group", "updated_at"])
    actor = make_customer_staff(
        "view_customergroup", "change_customergroup", with_groups=False
    )
    client = api_client_for(actor)

    listing = assert_list(client.get(f"{GROUPS}/"))
    row = next(item for item in listing["results"] if item["code"] == "partner")
    assert row["customer_count"] == 1

    detail = client.get(f"{GROUPS}/{group.id}/")
    assert detail.status_code == 200
    assert detail.json()["customer_count"] == 1

    patched = client.patch(
        f"{GROUPS}/{group.id}/",
        {"name": "Synthetic Partners"},
        format="json",
    )
    assert patched.status_code == 200, patched.content
    assert patched.json()["name"] == "Synthetic Partners"
    group.refresh_from_db()
    assert group.code == "partner"


# --- Organizations and self-service -----------------------------------------


def test_organization_staff_crud_permissions_and_audit():
    actor = all_customer_staff()
    client = api_client_for(actor)

    created = client.post(
        f"{ORGS}/",
        {**_org_payload(), "request_id": "org-req-1"},
        format="json",
    )
    assert created.status_code == 201, created.content
    org = created.json()
    assert org["name"] == "Synthetic Org"
    assert org["national_id"] == "1234567890"
    assert org["economic_code"] == "EC-999"

    audit = AuditLog.objects.get(
        action=constants.ACTION_ORG_CREATE, entity_id=org["id"]
    )
    assert audit.request_id == "org-req-1"

    listing = assert_list(client.get(f"{ORGS}/"))
    assert listing["count"] == 1

    patched = client.patch(
        f"{ORGS}/{org['id']}/",
        {"name": "Renamed Org", "notes": "Updated org notes"},
        format="json",
    )
    assert patched.status_code == 200, patched.content
    assert patched.json()["name"] == "Renamed Org"
    assert AuditLog.objects.filter(
        action=constants.ACTION_ORG_UPDATE, entity_id=org["id"]
    ).exists()

    noop = client.patch(
        f"{ORGS}/{org['id']}/",
        {"request_id": "org-noop"},
        format="json",
    )
    assert noop.status_code == 200
    assert (
        AuditLog.objects.filter(
            action=constants.ACTION_ORG_UPDATE, entity_id=org["id"]
        ).count()
        == 1
    )

    # Under-privileged staff and customers are rejected.
    viewer = api_client_for(make_customer_staff("view_organization"))
    assert_list(viewer.get(f"{ORGS}/"))
    assert viewer.get(f"{ORGS}/{org['id']}/").status_code == 200
    assert (
        viewer.post(f"{ORGS}/", _org_payload(), format="json").status_code
        == 403
    )
    assert (
        viewer.patch(
            f"{ORGS}/{org['id']}/", {"name": "Denied"}, format="json"
        ).status_code
        == 403
    )
    assert (
        api_client_for(make_customer().user).get(f"{ORGS}/").status_code == 403
    )

    missing = client.get(f"{ORGS}/{uuid4()}/")
    assert missing.status_code == 404

    invalid = client.post(
        f"{ORGS}/", {"name": "   "}, format="json"
    )
    assert invalid.status_code == 400

    with pytest.raises(errors.CustomerNotFound):
        crm_services.update_organization(
            actor=actor, organization_id=uuid4(), data={"name": "Missing"}
        )
    with pytest.raises(errors.InvalidCustomerInput) as exc:
        crm_services.create_organization(actor=actor, data={"name": "   "})
    assert exc.value.field == "name"


def test_organization_roles_list_and_permissions():
    actor = make_customer_staff("view_organizationrole")
    client = api_client_for(actor)

    response = assert_list(client.get(f"{ORGS}/roles/"))
    codes = {row["code"] for row in response["results"]}
    assert {"owner", "orderer", "approver"} <= codes

    denied = api_client_for(make_customer_staff("view_organization"))
    assert denied.get(f"{ORGS}/roles/").status_code == 403


def test_organization_members_roles_conflicts_and_last_owner_guard():
    actor = all_customer_staff()
    client = api_client_for(actor)
    org = crm_services.create_organization(
        actor=actor, data=_org_payload(name="Member Org")
    )
    owner_role = OrganizationRole.objects.get(code="owner")
    orderer_role = OrganizationRole.objects.get(code="orderer")
    approver_role = OrganizationRole.objects.get(code="approver")
    customer_a = make_customer()
    customer_b = make_customer()

    first = client.post(
        f"{ORGS}/{org.id}/members/",
        {"customer": str(customer_a.id), "role": str(owner_role.id)},
        format="json",
    )
    assert first.status_code == 201, first.content
    member_a = first.json()
    assert member_a["customer_id"] == str(customer_a.id)
    assert member_a["role"]["code"] == "owner"
    assert member_a["is_active"] is True

    duplicate = client.post(
        f"{ORGS}/{org.id}/members/",
        {"customer": str(customer_a.id), "role": str(orderer_role.id)},
        format="json",
    )
    assert_error(duplicate, 409, "customer_conflict")

    bad_customer = client.post(
        f"{ORGS}/{org.id}/members/",
        {"customer": str(uuid4()), "role": str(orderer_role.id)},
        format="json",
    )
    error = assert_error(bad_customer, 400, "invalid_customer_input")
    assert "customer" in error["details"]

    bad_role = client.post(
        f"{ORGS}/{org.id}/members/",
        {"customer": str(customer_b.id), "role": str(uuid4())},
        format="json",
    )
    error = assert_error(bad_role, 400, "invalid_customer_input")
    assert "role" in error["details"]

    inactive_role = make_org_role()
    inactive_role.is_active = False
    inactive_role.save(update_fields=["is_active"])
    inactive = client.post(
        f"{ORGS}/{org.id}/members/",
        {"customer": str(customer_b.id), "role": str(inactive_role.id)},
        format="json",
    )
    error = assert_error(inactive, 400, "invalid_customer_input")
    assert "role" in error["details"]

    # Sole active owner cannot be deactivated or demoted.
    deactivate = client.patch(
        f"{ORGS}/{org.id}/members/{member_a['id']}/",
        {"is_active": False},
        format="json",
    )
    assert_error(deactivate, 409, "customer_conflict")
    demote = client.patch(
        f"{ORGS}/{org.id}/members/{member_a['id']}/",
        {"role": str(orderer_role.id)},
        format="json",
    )
    assert_error(demote, 409, "customer_conflict")
    member_a_row = OrganizationMember.objects.get(pk=member_a["id"])
    assert member_a_row.is_active is True
    assert member_a_row.role.code == "owner"

    # Add a second owner and orderer member.
    second = client.post(
        f"{ORGS}/{org.id}/members/",
        {"customer": str(customer_b.id), "role": str(owner_role.id)},
        format="json",
    )
    assert second.status_code == 201, second.content
    member_b = second.json()

    assert_list(client.get(f"{ORGS}/{org.id}/members/"))
    assert_error(
        client.get(f"{ORGS}/{uuid4()}/members/{member_a['id']}/"), 404
    )

    # With a second owner, the first can be demoted/deactivated.
    demoted = client.patch(
        f"{ORGS}/{org.id}/members/{member_a['id']}/",
        {"role": str(approver_role.id), "is_active": False},
        format="json",
    )
    assert demoted.status_code == 200, demoted.content
    assert demoted.json()["role"]["code"] == "approver"
    assert demoted.json()["is_active"] is False
    assert demoted.json()["deactivated_at"] is not None

    # Reactivating clears deactivated_at.
    reactivated = client.patch(
        f"{ORGS}/{org.id}/members/{member_a['id']}/",
        {"is_active": True},
        format="json",
    )
    assert reactivated.status_code == 200
    assert reactivated.json()["is_active"] is True
    assert reactivated.json()["deactivated_at"] is None

    # Last owner is now member B, so deactivating B is blocked.
    last = client.patch(
        f"{ORGS}/{org.id}/members/{member_b['id']}/",
        {"is_active": False},
        format="json",
    )
    assert_error(last, 409, "customer_conflict")

    noop = client.patch(
        f"{ORGS}/{org.id}/members/{member_a['id']}/",
        {"request_id": "member-noop"},
        format="json",
    )
    assert noop.status_code == 200

    assert AuditLog.objects.filter(
        action=constants.ACTION_MEMBER_CREATE, entity_id=member_a["id"]
    ).exists()
    assert AuditLog.objects.filter(
        action=constants.ACTION_MEMBER_UPDATE, entity_id=member_a["id"]
    ).exists()
    assert CustomerActivity.objects.filter(
        customer=customer_a,
        activity_type="organization_membership_added",
    ).exists()

    # Member permissions.
    viewer = api_client_for(make_customer_staff("view_organizationmember"))
    assert_list(viewer.get(f"{ORGS}/{org.id}/members/"))
    assert (
        viewer.post(
            f"{ORGS}/{org.id}/members/",
            {"customer": str(make_customer().id), "role": str(orderer_role.id)},
            format="json",
        ).status_code
        == 403
    )
    assert (
        viewer.patch(
            f"{ORGS}/{org.id}/members/{member_a['id']}/",
            {"role": str(orderer_role.id)},
            format="json",
        ).status_code
        == 403
    )

    with pytest.raises(errors.InvalidCustomerInput) as exc:
        crm_services.add_organization_member(
            actor=actor,
            organization_id=org.id,
            data={"customer": customer_a.id, "role": "not-a-uuid"},
        )
    assert exc.value.field == "role"
    with pytest.raises(errors.CustomerNotFound):
        crm_services.update_organization_member(
            actor=actor,
            organization_id=org.id,
            member_id=uuid4(),
            data={"is_active": False},
        )


def test_self_organization_views_are_membership_scoped_and_redacted():
    actor = all_customer_staff()
    member = make_customer()
    outsider = make_customer()
    org = crm_services.create_organization(
        actor=actor,
        data=_org_payload(
            name="Visible Org",
            legal_name="Visible Org Legal",
            national_id="2222222222",
            economic_code="EC-222",
            notes="Hidden internal note",
        ),
    )
    owner_role = OrganizationRole.objects.get(code="owner")
    orderer_role = OrganizationRole.objects.get(code="orderer")
    member_a = crm_services.add_organization_member(
        actor=actor,
        organization_id=org.id,
        data={"customer": member.id, "role": owner_role.id},
    )
    other_member = make_customer()
    crm_services.add_organization_member(
        actor=actor,
        organization_id=org.id,
        data={"customer": other_member.id, "role": orderer_role.id},
    )
    inactive_customer = make_customer()
    crm_services.add_organization_member(
        actor=actor,
        organization_id=org.id,
        data={
            "customer": inactive_customer.id,
            "role": orderer_role.id,
            "is_active": False,
        },
    )
    hidden_org = crm_services.create_organization(
        actor=actor, data=_org_payload(name="Inactive Org", is_active=False)
    )
    crm_services.add_organization_member(
        actor=actor,
        organization_id=hidden_org.id,
        data={"customer": member.id, "role": owner_role.id},
    )
    other_org = crm_services.create_organization(
        actor=actor, data=_org_payload(name="Outsider Org")
    )
    crm_services.add_organization_member(
        actor=actor,
        organization_id=other_org.id,
        data={"customer": outsider.id, "role": owner_role.id},
    )

    client = api_client_for(member.user)
    for path in (
        f"{CUSTOMERS}/me/organizations/",
        f"{ORGS}/me/",
    ):
        response = assert_list(client.get(path))
        assert [row["id"] for row in response["results"]] == [str(org.id)]

    payload = client.get(f"{ORGS}/me/").json()["results"][0]
    assert {"national_id", "economic_code", "notes"} & set(payload) == set()
    assert payload["name"] == "Visible Org"

    for path in (
        f"{CUSTOMERS}/me/organizations/{org.id}/members/",
        f"{ORGS}/me/{org.id}/members/",
    ):
        members = assert_list(client.get(path))
        ids = {row["customer_id"] for row in members["results"]}
        assert ids == {str(member.id), str(other_member.id)}
        assert str(inactive_customer.id) not in ids
        row = members["results"][0]
        assert {"role_code", "role_name"} <= set(row)
        assert "national_id" not in row

    # Outsider cannot access the org member list or inactive org.
    outsider_client = api_client_for(outsider.user)
    assert (
        outsider_client.get(
            f"{ORGS}/me/{org.id}/members/"
        ).status_code
        == 404
    )

    # Staff-only routes still enforce staff.
    assert (
        api_client_for(member.user).get(f"{ORGS}/").status_code == 403
    )
    assert (
        api_client_for(outsider.user)
        .get(f"{ORGS}/me/{org.id}/members/")
        .status_code
        == 404
    )


def test_organization_member_self_service_requires_active_role_and_membership():
    actor = all_customer_staff()
    member = make_customer()
    org = crm_services.create_organization(
        actor=actor, data=_org_payload(name="Role Org")
    )
    role = make_org_role()
    crm_services.add_organization_member(
        actor=actor,
        organization_id=org.id,
        data={"customer": member.id, "role": role.id},
    )

    client = api_client_for(member.user)
    assert_list(client.get(f"{ORGS}/me/{org.id}/members/"))

    role.is_active = False
    role.save(update_fields=["is_active"])
    response = assert_list(client.get(f"{ORGS}/me/{org.id}/members/"))
    assert response["count"] == 0

    OrganizationMember.objects.filter(organization=org, customer=member).update(
        is_active=False, deactivated_at=timezone.now()
    )
    assert client.get(f"{ORGS}/me/{org.id}/members/").status_code == 404
    assert client.get(f"{ORGS}/me/").json()["count"] == 0


# --- Customer credit --------------------------------------------------------


def test_credit_account_requires_enabled_flag_after_permission_check(settings):
    customer = make_customer()
    settings.CUSTOMER_CREDIT_ENABLED = False
    payload = {"credit_limit_toman": 100000, "notes": "Synthetic credit"}

    authorized = all_customer_staff()
    response = api_client_for(authorized).post(
        f"{CUSTOMERS}/{customer.id}/credit-account/",
        payload,
        format="json",
    )
    assert_error(response, 503, "credit_unavailable")

    viewer = make_customer_staff("view_customercreditaccount")
    denied = api_client_for(viewer).post(
        f"{CUSTOMERS}/{customer.id}/credit-account/",
        payload,
        format="json",
    )
    assert denied.status_code == 403

    missing_account = make_customer()
    assert (
        api_client_for(authorized)
        .get(f"{CUSTOMERS}/{missing_account.id}/credit-account/")
        .status_code
        == 404
    )
    assert (
        api_client_for(authorized)
        .get(f"{CUSTOMERS}/{uuid4()}/credit-account/")
        .status_code
        == 404
    )


def test_credit_account_creation_and_read_when_enabled(settings):
    settings.CUSTOMER_CREDIT_ENABLED = True
    customer = make_customer()
    actor = all_customer_staff()
    client = api_client_for(actor)
    payload = {"credit_limit_toman": 250000, "notes": "Synthetic credit limit"}

    created = client.post(
        f"{CUSTOMERS}/{customer.id}/credit-account/",
        payload,
        format="json",
    )
    assert created.status_code == 201, created.content
    account = created.json()
    assert account["customer_id"] == str(customer.id)
    assert account["currency"] == "TOM"
    assert account["credit_limit_toman"] == 250000
    assert account["outstanding_balance_toman"] == 0
    assert account["is_active"] is True
    assert account["approved_by"] == str(actor.id)

    fetched = client.get(f"{CUSTOMERS}/{customer.id}/credit-account/")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == account["id"]

    duplicate = client.post(
        f"{CUSTOMERS}/{customer.id}/credit-account/",
        payload,
        format="json",
    )
    assert_error(duplicate, 409, "customer_conflict")

    invalid_amount = client.post(
        f"{CUSTOMERS}/{make_customer().id}/credit-account/",
        {"credit_limit_toman": 0},
        format="json",
    )
    assert invalid_amount.status_code == 400

    viewer = api_client_for(
        make_customer_staff("view_customercreditaccount")
    )
    assert viewer.get(f"{CUSTOMERS}/{customer.id}/credit-account/").status_code == 200
    assert (
        viewer.post(
            f"{CUSTOMERS}/{make_customer().id}/credit-account/",
            payload,
            format="json",
        ).status_code
        == 403
    )

    assert AuditLog.objects.filter(
        action=constants.ACTION_CREDIT_CREATE, entity_id=account["id"]
    ).exists()
    assert CustomerActivity.objects.filter(
        customer=customer, activity_type="credit_account_created"
    ).exists()

    with pytest.raises(errors.CreditUnavailable):
        settings.CUSTOMER_CREDIT_ENABLED = False
        crm_services.create_credit_account(
            actor=actor,
            customer_id=make_customer().id,
            data={"credit_limit_toman": 1000},
        )
    with pytest.raises(errors.InvalidCustomerInput) as exc:
        settings.CUSTOMER_CREDIT_ENABLED = True
        crm_services.create_credit_account(
            actor=actor,
            customer_id=make_customer().id,
            data={"credit_limit_toman": True},
        )
    assert exc.value.field == "credit_limit_toman"


def test_staff_customer_and_groups_errors_avoid_internal_leaks():
    actor = all_customer_staff()
    client = api_client_for(actor)
    response = client.get(f"{CUSTOMERS}/{uuid4()}/")
    error = assert_error(response, 404)
    assert error["code"] == "not_found"

    # Unexpected fields are rejected by strict serializers.
    customer = make_customer()
    response = client.patch(
        f"{CUSTOMERS}/{customer.id}/",
        {"is_staff": True},
        format="json",
    )
    assert response.status_code == 400
    assert "is_staff" in response.json()["error"]["details"]
