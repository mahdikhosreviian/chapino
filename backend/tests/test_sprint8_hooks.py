"""Sprint 8 integration hooks: auth/OTP, admin, security events and notifications."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from django.contrib import admin
from django.contrib.auth.models import AnonymousUser, Group, Permission
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import SecurityEvent
from apps.delivery import services as delivery_services
from apps.delivery.constants import DeliveryMethod
from apps.finance import services as finance_services
from apps.notifications import services as notification_services
from apps.notifications.models import Notification, NotificationDelivery
from apps.prepress import services as prepress_services
from apps.support import services as support_services
from tests.files_helpers import (
    make_prepress_staff,
    make_raw_order,
    upload_file,
)
from tests.sprint7_gateway import SyntheticPaymentGateway
from tests.sprint7_helpers import (
    all_delivery_staff,
    all_finance_staff,
    key,
    make_cash_account,
    make_customer_order,
    make_delivery_ready_order,
    make_delivery_staff,
)
from tests.sprint8_helpers import (
    all_notification_staff,
    make_customer,
    make_template,
    make_ticket,
)
from tests.utils import create_staff, last_sms_code, request_customer_otp

pytestmark = pytest.mark.django_db

AUTH = "/api/v1/auth"

TEMPLATE_SPECS = {
    "order_registered": (
        "Order {{order_number}}",
        "Order {{order_number}} for {{customer_name}} total {{total_toman}}",
    ),
    "quote_sent": (
        "Quote {{quote_number}}",
        "Quote {{quote_number}} for {{customer_name}} total {{total_toman}} until {{valid_until}}",
    ),
    "payment_succeeded": (
        "Paid {{order_number}}",
        "Paid {{order_number}} {{amount_toman}} {{payment_method}}",
    ),
    "payment_failed": (
        "Failed {{order_number}}",
        "Failed {{order_number}} {{amount_toman}} {{payment_method}}",
    ),
    "file_revision_requested": (
        "Revision {{order_number}}",
        "Revision {{order_number}} {{file_name}} {{reason}}",
    ),
    "file_approved": (
        "Approved {{order_number}}",
        "Approved {{order_number}} {{file_name}}",
    ),
    "production_started": (
        "Started {{order_number}}",
        "Started {{order_number}}",
    ),
    "ready_for_delivery": (
        "Ready {{order_number}}",
        "Ready {{order_number}}",
    ),
    "shipment_dispatched": (
        "Shipped {{order_number}}",
        "Shipped {{order_number}} {{tracking_code}} {{delivery_method}}",
    ),
    "delivery_confirmed": (
        "Delivered {{order_number}}",
        "Delivered {{order_number}}",
    ),
    "support_request": (
        "Support {{ticket_number}}",
        "Support {{ticket_number}} {{subject}}",
    ),
}


@pytest.fixture(autouse=True)
def _reset_synthetic_gateway():
    SyntheticPaymentGateway.reset()
    yield
    SyntheticPaymentGateway.reset()


@pytest.fixture
def active_templates():
    actor = all_notification_staff()
    templates = {}
    for event_type, (subject, body) in TEMPLATE_SPECS.items():
        templates[event_type] = make_template(
            actor=actor,
            code=f"hook_{event_type}",
            event_type=event_type,
            channel="in_app",
            subject_template=subject,
            body_template=body,
        )
    return templates


def _auth_client() -> APIClient:
    return APIClient()


def _otp_request(client, phone):
    return client.post(
        f"{AUTH}/customer/otp/request/",
        {"phone_number": phone},
        format="json",
    )


def _otp_verify(client, challenge_id, code):
    return client.post(
        f"{AUTH}/customer/otp/verify/",
        {"challenge_id": challenge_id, "code": code},
        format="json",
    )


def test_customer_otp_security_event_hooks_success_failure_and_rate_limits(
    settings,
):
    client = _auth_client()
    phone = "09123000101"

    requested = _otp_request(client, phone)
    assert requested.status_code == 202, requested.content
    challenge_id = requested.json()["challenge_id"]
    success = SecurityEvent.objects.get(
        event_type="auth.otp_request",
        outcome="success",
        identifier=phone,
    )
    assert success.actor_id is None
    assert success.metadata == {"purpose": "customer_login"}
    assert success.path == f"{AUTH}/customer/otp/request/"
    assert success.request_id
    assert str(success.ip_address) == "127.0.0.1"

    code = last_sms_code()
    wrong = "000000" if code != "000000" else "111111"
    failed = _otp_verify(client, challenge_id, wrong)
    assert failed.status_code == 400
    failure = SecurityEvent.objects.get(
        event_type="auth.otp_verify",
        outcome="failure",
        identifier=str(challenge_id),
    )
    assert failure.metadata == {
        "purpose": "customer_login",
        "reason": "invalid_or_expired",
    }

    retry_challenge = _otp_request(client, phone)
    assert retry_challenge.status_code == 202
    code = last_sms_code()
    verified = _otp_verify(
        client, retry_challenge.json()["challenge_id"], code
    )
    assert verified.status_code == 200, verified.content
    user = User.objects.get(phone_number=phone)
    verify_success = SecurityEvent.objects.get(
        event_type="auth.otp_verify",
        outcome="success",
        identifier=user.get_username(),
    )
    assert verify_success.metadata == {"purpose": "customer_login"}
    assert verify_success.path == f"{AUTH}/customer/otp/verify/"
    assert verify_success.request_id

    # Cooldown and phone rate-limit outcomes are recorded without leaking codes.
    settings.SMS_OTP_RESEND_COOLDOWN_SECONDS = 60
    first = _otp_request(client, "09123000102")
    assert first.status_code == 202
    cooldown = _otp_request(client, "09123000102")
    assert cooldown.status_code == 429
    cooldown_event = SecurityEvent.objects.get(
        event_type="auth.otp_request",
        outcome="rate_limited",
        identifier="09123000102",
    )
    assert cooldown_event.metadata == {
        "purpose": "customer_login",
        "reason": "cooldown",
    }

    settings.SMS_OTP_RESEND_COOLDOWN_SECONDS = 0
    settings.SMS_OTP_MAX_REQUESTS_PER_HOUR = 1
    _otp_request(client, "09123000103")
    limited = _otp_request(client, "09123000103")
    assert limited.status_code == 429
    limited_event = SecurityEvent.objects.get(
        event_type="auth.otp_request",
        outcome="rate_limited",
        identifier="09123000103",
    )
    assert limited_event.metadata == {
        "purpose": "customer_login",
        "reason": "rate_limit",
    }
    assert not SecurityEvent.objects.filter(
        event_type__startswith="auth.", metadata__icontains=last_sms_code()
    ).exists()


def test_staff_login_and_otp_security_event_hooks(settings):
    client = _auth_client()
    staff = create_staff(
        "hook-staff-login",
        password="StrongPass123!",
        phone_number="09123000201",
    )

    def staff_login(username, password):
        return client.post(
            f"{AUTH}/staff/login/",
            {"username": username, "password": password},
            format="json",
        )

    bad = staff_login("hook-staff-login", "WrongPass123!")
    assert bad.status_code == 401
    bad_event = SecurityEvent.objects.get(
        event_type="auth.staff_login",
        outcome="failure",
        identifier="hook-staff-login",
    )
    assert bad_event.metadata == {"reason": "invalid_credentials"}

    # An active account without staff status authenticates by password but is
    # denied staff login as ineligible.
    ineligible = create_staff(
        "hook-inactive-staff",
        password="StrongPass123!",
        phone_number="09123000202",
    )
    ineligible.is_staff = False
    ineligible.save(update_fields=["is_staff"])
    denied_login = staff_login("hook-inactive-staff", "StrongPass123!")
    assert denied_login.status_code == 401
    denied_event = SecurityEvent.objects.get(
        event_type="auth.staff_login",
        outcome="failure",
        identifier="hook-inactive-staff",
    )
    assert denied_event.metadata == {"reason": "account_ineligible"}

    # A deactivated staff account fails authentication as invalid credentials.
    inactive_staff = create_staff(
        "hook-deactivated-staff",
        password="StrongPass123!",
        phone_number="09123000205",
        is_active=False,
    )
    assert inactive_staff.is_active is False
    inactive_login = staff_login("hook-deactivated-staff", "StrongPass123!")
    assert inactive_login.status_code == 401
    inactive_event = SecurityEvent.objects.get(
        event_type="auth.staff_login",
        outcome="failure",
        identifier="hook-deactivated-staff",
    )
    assert inactive_event.metadata == {"reason": "invalid_credentials"}

    challenge = staff_login("hook-staff-login", "StrongPass123!")
    assert challenge.status_code == 202, challenge.content
    login_success = SecurityEvent.objects.get(
        event_type="auth.staff_login",
        outcome="success",
        identifier="hook-staff-login",
    )
    assert login_success.metadata == {}
    otp_request = SecurityEvent.objects.get(
        event_type="auth.otp_request",
        outcome="success",
        identifier="hook-staff-login",
    )
    assert otp_request.metadata == {"purpose": "staff_login"}

    challenge_id = challenge.json()["challenge_id"]
    code = last_sms_code()
    wrong = "000000" if code != "000000" else "111111"
    bad_verify = client.post(
        f"{AUTH}/staff/otp/verify/",
        {"challenge_id": challenge_id, "code": wrong},
        format="json",
    )
    assert bad_verify.status_code == 400
    verify_failure = SecurityEvent.objects.get(
        event_type="auth.otp_verify",
        outcome="failure",
        identifier=str(challenge_id),
    )
    assert verify_failure.metadata == {
        "purpose": "staff_login",
        "reason": "invalid_or_expired",
    }

    fresh = staff_login("hook-staff-login", "StrongPass123!")
    assert fresh.status_code == 202
    fresh_code = last_sms_code()
    verified = client.post(
        f"{AUTH}/staff/otp/verify/",
        {
            "challenge_id": fresh.json()["challenge_id"],
            "code": fresh_code,
        },
        format="json",
    )
    assert verified.status_code == 200, verified.content
    assert SecurityEvent.objects.filter(
        event_type="auth.otp_verify",
        outcome="success",
        identifier="hook-staff-login",
        metadata={"purpose": "staff_login"},
    ).exists()

    # Deactivated staff after a challenge is denied and recorded.
    deactivated = staff_login("hook-staff-login", "StrongPass123!")
    assert deactivated.status_code == 202
    deactivated_code = last_sms_code()
    User.objects.filter(pk=staff.pk).update(is_active=False)
    denied_verify = client.post(
        f"{AUTH}/staff/otp/verify/",
        {
            "challenge_id": deactivated.json()["challenge_id"],
            "code": deactivated_code,
        },
        format="json",
    )
    assert denied_verify.status_code == 403
    denied_inactive = SecurityEvent.objects.get(
        event_type="auth.otp_verify",
        outcome="denied",
        identifier="hook-staff-login",
        metadata__reason="inactive",
    )
    assert denied_inactive.metadata == {
        "purpose": "staff_login",
        "reason": "inactive",
    }

    # Could not use the active test client after the inactive account check;
    # a non-staff account promoted through a customer challenge is denied.
    customer = make_customer()
    customer.user.is_staff = True
    customer.user.save(update_fields=["is_staff"])
    # A non-staff account with a staff challenge is uncommon; the hook branch
    # for non-staff is covered by removing the staff flag after challenge.
    staff2 = create_staff(
        "hook-nonstaff-login",
        password="StrongPass123!",
        phone_number="09123000203",
    )
    challenge2 = staff_login("hook-nonstaff-login", "StrongPass123!")
    assert challenge2.status_code == 202
    code2 = last_sms_code()
    User.objects.filter(pk=staff2.pk).update(is_staff=False)
    nonstaff_verify = client.post(
        f"{AUTH}/staff/otp/verify/",
        {
            "challenge_id": challenge2.json()["challenge_id"],
            "code": code2,
        },
        format="json",
    )
    assert nonstaff_verify.status_code == 403
    nonstaff_event = SecurityEvent.objects.get(
        event_type="auth.otp_verify",
        outcome="denied",
        identifier="hook-nonstaff-login",
    )
    assert nonstaff_event.metadata == {
        "purpose": "staff_login",
        "reason": "not_staff",
    }

    # Customer OTP verification against a staff account is denied.
    customer_phone = "09123000204"
    staff_phone_user = create_staff(
        "hook-staff-customer-flow",
        password="StrongPass123!",
        phone_number=customer_phone,
    )
    request = _otp_request(client, customer_phone)
    assert request.status_code == 202
    customer_flow_code = last_sms_code()
    denied_customer_flow = _otp_verify(
        client, request.json()["challenge_id"], customer_flow_code
    )
    assert denied_customer_flow.status_code == 403
    staff_account_event = SecurityEvent.objects.get(
        event_type="auth.otp_verify",
        outcome="denied",
        identifier=customer_phone,
    )
    assert staff_account_event.metadata == {
        "purpose": "customer_login",
        "reason": "staff_account",
    }
    assert staff_account_event.actor_id is None
    assert staff_phone_user.is_staff is True


def test_security_event_write_failure_never_changes_auth_response(
    monkeypatch, caplog
):
    caplog.set_level("WARNING", logger="chapino.audit")

    def fail(**_kwargs):
        raise RuntimeError("synthetic audit outage")

    monkeypatch.setattr(
        "apps.audit.services.record_security_event", fail
    )
    client = _auth_client()
    response = _otp_request(client, "09123000301")
    assert response.status_code == 202, response.content
    assert response.json()["challenge_id"]
    assert not SecurityEvent.objects.filter(
        identifier="09123000301"
    ).exists()
    messages = [record.getMessage() for record in caplog.records]
    assert "security_event.write_failed" in messages


class _Form:
    def __init__(self, instance, save_m2m=None):
        self.instance = instance
        self._save_m2m = save_m2m or (lambda: None)

    def save_m2m(self):
        self._save_m2m()


def _admin_request(actor, *, path="/admin/", ip="10.20.30.40", request_id="admin-req-1"):
    request = RequestFactory().post(path)
    request.user = actor
    request.request_id = request_id
    if ip is not None:
        request.META["REMOTE_ADDR"] = ip
    return request


def _permission(codename: str, app_label: str = "accounts"):
    return Permission.objects.get(
        content_type__app_label=app_label, codename=codename
    )


def test_user_admin_hooks_record_security_relevant_changes_and_deletions():
    admin_actor = create_staff(
        "admin-actor",
        password="StrongPass123!",
        phone_number=None,
    )
    admin_actor.is_superuser = True
    admin_actor.save(update_fields=["is_superuser"])
    user_model_admin = admin.site._registry[User]
    request = _admin_request(admin_actor)

    # Creation with security-relevant flags.
    new_user = User(
        username="admin-created-user",
        phone_number="09123000401",
        is_staff=True,
        is_active=True,
    )
    user_model_admin.save_model(
        request, new_user, _Form(new_user), change=False
    )
    user_model_admin.save_related(
        request, _Form(new_user), [], change=False
    )
    created_event = SecurityEvent.objects.get(
        event_type="admin.user_security_changed",
        identifier="admin-created-user",
    )
    assert created_event.outcome == "success"
    assert created_event.actor_id == admin_actor.id
    assert created_event.metadata["created"] is True
    assert set(created_event.metadata["changed_fields"]) == {
        "is_staff",
        "is_active",
    }
    assert created_event.metadata["groups_added"] == []
    assert created_event.metadata["permissions_added"] == []
    assert created_event.path == "/admin/"
    assert created_event.request_id == "admin-req-1"

    # Unchanged save does not create another security event.
    before_count = SecurityEvent.objects.filter(
        event_type="admin.user_security_changed"
    ).count()
    user_model_admin.save_model(
        request, new_user, _Form(new_user), change=True
    )
    user_model_admin.save_related(
        request, _Form(new_user), [], change=True
    )
    assert (
        SecurityEvent.objects.filter(
            event_type="admin.user_security_changed"
        ).count()
        == before_count
    )

    # Change flags plus group/permission membership.
    group = Group.objects.create(name="admin-hook-group")
    permission = Permission.objects.get(codename="view_auditlog")
    new_user.is_staff = False
    new_user.is_active = False

    def apply_related():
        new_user.groups.add(group)
        new_user.user_permissions.add(permission)

    user_model_admin.save_model(
        request, new_user, _Form(new_user), change=True
    )
    user_model_admin.save_related(
        request, _Form(new_user, apply_related), [], change=True
    )
    changed_event = SecurityEvent.objects.filter(
        event_type="admin.user_security_changed",
        identifier="admin-created-user",
    ).order_by("-created_at").first()
    assert changed_event.metadata["created"] is False
    assert set(changed_event.metadata["changed_fields"]) == {
        "is_staff",
        "is_active",
    }
    assert changed_event.metadata["is_staff"] is False
    assert changed_event.metadata["is_active"] is False
    assert changed_event.metadata["groups_added"] == [group.id]
    assert changed_event.metadata["permissions_added"] == [permission.id]
    assert changed_event.metadata["groups_removed"] == []
    assert changed_event.metadata["permissions_removed"] == []

    # Remove group/permission; metadata records removals.
    def remove_related():
        new_user.groups.remove(group)
        new_user.user_permissions.remove(permission)

    user_model_admin.save_model(
        request, new_user, _Form(new_user), change=True
    )
    user_model_admin.save_related(
        request, _Form(new_user, remove_related), [], change=True
    )
    removed_event = SecurityEvent.objects.filter(
        event_type="admin.user_security_changed",
        identifier="admin-created-user",
    ).order_by("-created_at").first()
    assert removed_event.metadata["groups_removed"] == [group.id]
    assert removed_event.metadata["permissions_removed"] == [permission.id]
    assert removed_event.metadata["changed_fields"] == []

    # Single deletion records the pre-delete security snapshot.
    doomed = create_staff(
        "admin-delete-user",
        password="StrongPass123!",
        phone_number=None,
    )
    doomed.is_staff = True
    doomed.user_permissions.add(permission)
    doomed.save(update_fields=["is_staff"])
    user_model_admin.delete_model(request, doomed)
    assert not User.objects.filter(pk=doomed.pk).exists()
    deleted_event = SecurityEvent.objects.get(
        event_type="admin.user_security_deleted",
        identifier="admin-delete-user",
    )
    assert deleted_event.outcome == "success"
    assert deleted_event.metadata["is_staff"] is True
    assert deleted_event.metadata["permission_ids"] == [permission.id]
    assert deleted_event.metadata["group_ids"] == []

    # Bulk deletion records count and bounded usernames.
    bulk_one = create_staff(
        "admin-bulk-one", password="StrongPass123!", phone_number=None
    )
    bulk_two = create_staff(
        "admin-bulk-two", password="StrongPass123!", phone_number=None
    )
    queryset = User.objects.filter(pk__in=[bulk_one.pk, bulk_two.pk])
    user_model_admin.delete_queryset(request, queryset)
    bulk_event = SecurityEvent.objects.get(
        event_type="admin.users_security_deleted",
        identifier="admin_bulk_users",
    )
    assert bulk_event.metadata["count"] == 2
    assert set(bulk_event.metadata["usernames"]) == {
        "admin-bulk-one",
        "admin-bulk-two",
    }
    assert not User.objects.filter(
        pk__in=[bulk_one.pk, bulk_two.pk]
    ).exists()

    # Invalid client IP is never persisted.
    invalid_ip_request = _admin_request(admin_actor, ip="not-an-ip")
    other = create_staff(
        "admin-invalid-ip", password="StrongPass123!", phone_number=None
    )
    other.is_staff = False
    user_model_admin.save_model(
        invalid_ip_request, other, _Form(other), change=True
    )
    user_model_admin.save_related(
        invalid_ip_request, _Form(other), [], change=True
    )
    ip_event = SecurityEvent.objects.filter(
        event_type="admin.user_security_changed",
        identifier="admin-invalid-ip",
    ).order_by("-created_at").first()
    assert ip_event.ip_address is None


def test_group_admin_hooks_record_changes_deletions_and_invalid_ip():
    admin_actor = create_staff(
        "group-admin-actor",
        password="StrongPass123!",
        phone_number=None,
    )
    group_admin = admin.site._registry[Group]
    request = _admin_request(admin_actor, ip="10.20.30.41")
    first_permission = Permission.objects.get(codename="view_auditlog")
    second_permission = Permission.objects.get(codename="view_securityevent")

    group = Group(name="hook-group")
    group_admin.save_model(
        request,
        group,
        _Form(group, lambda: group.permissions.set([first_permission])),
        change=False,
    )
    group_admin.save_related(
        request,
        _Form(group, lambda: group.permissions.set([first_permission])),
        [],
        change=False,
    )
    created = SecurityEvent.objects.get(
        event_type="admin.group_security_changed",
        identifier="hook-group",
    )
    assert created.metadata == {
        "created": True,
        "name_changed": False,
        "permissions_added": [first_permission.id],
        "permissions_removed": [],
    }

    # Unchanged save creates no event.
    count_before = SecurityEvent.objects.filter(
        event_type="admin.group_security_changed"
    ).count()
    group_admin.save_model(request, group, _Form(group), change=True)
    group_admin.save_related(
        request,
        _Form(group, lambda: group.permissions.set([first_permission])),
        [],
        change=True,
    )
    assert (
        SecurityEvent.objects.filter(
            event_type="admin.group_security_changed"
        ).count()
        == count_before
    )

    # Rename and swap permissions.
    group.name = "hook-group-renamed"
    group_admin.save_model(
        request,
        group,
        _Form(group, lambda: group.permissions.set([second_permission])),
        change=True,
    )
    group_admin.save_related(
        request,
        _Form(group, lambda: group.permissions.set([second_permission])),
        [],
        change=True,
    )
    changed = SecurityEvent.objects.filter(
        event_type="admin.group_security_changed",
        identifier="hook-group-renamed",
    ).order_by("-created_at").first()
    assert changed.metadata == {
        "created": False,
        "name_changed": True,
        "permissions_added": [second_permission.id],
        "permissions_removed": [first_permission.id],
    }

    # Single deletion records the permission snapshot; invalid IP is dropped.
    invalid_ip_request = _admin_request(admin_actor, ip="bad-ip")
    group_admin.delete_model(invalid_ip_request, group)
    deleted = SecurityEvent.objects.get(
        event_type="admin.group_security_deleted",
        identifier="hook-group-renamed",
    )
    assert deleted.metadata == {"permission_ids": [second_permission.id]}
    assert deleted.ip_address is None

    # Bulk deletion records count and names.
    group_one = Group.objects.create(name="hook-bulk-group-1")
    group_two = Group.objects.create(name="hook-bulk-group-2")
    group_admin.delete_queryset(
        request, Group.objects.filter(pk__in=[group_one.pk, group_two.pk])
    )
    bulk = SecurityEvent.objects.get(
        event_type="admin.groups_security_deleted",
        identifier="admin_bulk_groups",
    )
    assert bulk.metadata["count"] == 2
    assert set(bulk.metadata["names"]) == {
        "hook-bulk-group-1",
        "hook-bulk-group-2",
    }
    assert not Group.objects.filter(
        pk__in=[group_one.pk, group_two.pk]
    ).exists()


def test_admin_security_event_write_failure_does_not_roll_back_admin_action(
    monkeypatch, caplog
):
    caplog.set_level("WARNING", logger="chapino.audit")
    admin_actor = create_staff(
        "admin-isolated-actor",
        password="StrongPass123!",
        phone_number=None,
    )
    target = create_staff(
        "admin-isolated-target",
        password="StrongPass123!",
        phone_number=None,
    )
    request = _admin_request(admin_actor)
    user_model_admin = admin.site._registry[User]

    def fail(**_kwargs):
        raise RuntimeError("synthetic audit outage")

    monkeypatch.setattr(
        "apps.audit.services.record_security_event", fail
    )
    target.is_staff = False
    user_model_admin.save_model(request, target, _Form(target), change=True)
    user_model_admin.save_related(request, _Form(target), [], change=True)
    # The admin save succeeded even though the security event could not write.
    target.refresh_from_db()
    assert target.is_staff is False
    assert not SecurityEvent.objects.filter(
        event_type="admin.user_security_changed",
        identifier="admin-isolated-target",
    ).exists()
    messages = [record.getMessage() for record in caplog.records]
    assert "security_event.write_failed" in messages


def test_domain_events_dispatch_customer_notifications(
    active_templates, settings
):
    # Order lifecycle emits quote_sent, order_registered, file_approved,
    # production_started and ready_for_delivery.
    ready = make_delivery_ready_order()
    customer = ready["customer"]
    order = ready["order"]
    notifications = {
        row.event_type: row
        for row in Notification.objects.filter(
            recipient=customer.user
        ).order_by("created_at")
    }
    expected_events = {
        "quote_sent",
        "order_registered",
        "file_approved",
        "production_started",
        "ready_for_delivery",
    }
    assert expected_events <= set(notifications)
    assert notifications["order_registered"].source_type == "Order"
    assert notifications["order_registered"].source_id == str(order.id)
    assert notifications["order_registered"].payload["order_number"] == order.order_number
    assert notifications["order_registered"].payload["total_toman"] == int(
        order.grand_total_toman
    )
    assert notifications["quote_sent"].source_type == "PriceQuote"
    assert notifications["quote_sent"].payload["quote_number"].startswith("Q-")
    assert notifications["file_approved"].source_type == "FileApproval"
    assert notifications["file_approved"].payload["order_number"] == order.order_number
    assert notifications["production_started"].source_type == "ProductionJob"
    assert notifications["ready_for_delivery"].payload["order_number"] == order.order_number
    for event_type in expected_events:
        notification = notifications[event_type]
        assert notification.body.strip()
        assert NotificationDelivery.objects.filter(
            notification=notification, channel="in_app"
        ).exists()

    # Payment succeeded hook with allocation.
    finance_actor = all_finance_staff()
    account = make_cash_account(finance_actor)
    payment = finance_services.record_manual_payment(
        actor=finance_actor,
        customer_id=customer.id,
        amount_toman=order.grand_total_toman,
        method="cash",
        cash_account_id=account.id,
        allocations=[
            {
                "order": order.id,
                "amount_toman": order.grand_total_toman,
            }
        ],
        idempotency_key=key("hook-pay"),
    )
    paid = Notification.objects.get(
        recipient=customer.user, event_type="payment_succeeded"
    )
    assert paid.source_type == "Payment"
    assert paid.source_id == str(payment.id)
    assert paid.payload["order_number"] == order.order_number
    assert paid.payload["amount_toman"] == payment.amount_toman
    assert paid.payload["payment_method"] == "cash"

    # Payment failed hook through the synthetic callback protocol.
    settings.FINANCE_PAYMENT_GATEWAY = (
        "tests.sprint7_gateway.SyntheticPaymentGateway"
    )
    online_account = make_cash_account(
        finance_actor, account_type="online_gateway"
    )
    online_payment = finance_services.create_online_payment(
        actor=finance_actor,
        customer_id=customer.id,
        amount_toman=1200,
        cash_account_id=online_account.id,
        callback_url="https://example.test/callback",
        reference_text="Synthetic hook online payment",
        idempotency_key=key("hook-online"),
    )
    SyntheticPaymentGateway.configure(
        verify_callback_result={
            "verified": True,
            "provider": "synthetic_gateway",
            "provider_transaction_id": online_payment.provider_transaction_id,
            "payment_number": online_payment.payment_number,
            "status": "failed",
            "amount_toman": online_payment.amount_toman,
            "currency": "TOM",
            "note": "Synthetic hook failure",
        }
    )
    failed_payment = finance_services.handle_online_payment_callback(
        payload={"payment_number": online_payment.payment_number},
        headers={"X-Synthetic-Signature": "valid"},
    )
    assert failed_payment.status == "failed"
    failed = Notification.objects.get(
        recipient=customer.user, event_type="payment_failed"
    )
    assert failed.source_type == "Payment"
    assert failed.source_id == str(online_payment.id)
    assert failed.payload["amount_toman"] == 1200
    assert failed.payload["payment_method"] == "online_gateway"

    # Prepress revision request hook.
    revision_customer = make_customer()
    revision_order = make_raw_order(customer=revision_customer)
    _session, version = upload_file(
        revision_order, process=True, inspect=True
    )
    prepress_actor = make_prepress_staff("request_file_revision")
    prepress_services.request_file_revision(
        actor=prepress_actor,
        order_id=revision_order.id,
        version_id=version.id,
        reason="Synthetic hook revision reason",
        idempotency_key=key("hook-revision"),
    )
    revision = Notification.objects.get(
        recipient=revision_customer.user,
        event_type="file_revision_requested",
    )
    assert revision.source_type == "PrepressInspection"
    assert revision.payload == {
        "order_number": revision_order.order_number,
        "file_name": version.original_filename,
        "reason": "Synthetic hook revision reason",
    }

    # Support ticket creation hook.
    support_customer = make_customer()
    ticket = make_ticket(
        support_customer,
        subject="Synthetic hook support subject",
    )
    support_notification = Notification.objects.get(
        recipient=support_customer.user,
        event_type="support_request",
    )
    assert support_notification.source_type == "SupportTicket"
    assert support_notification.source_id == str(ticket.id)
    assert support_notification.payload == {
        "ticket_number": ticket.ticket_number,
        "subject": "Synthetic hook support subject",
    }

    # Delivery dispatch and confirmation hooks.
    delivery_actor = all_delivery_staff()
    dispatcher = make_delivery_staff("execute_delivery")
    confirmer = make_delivery_staff("confirm_delivery")
    shipment = delivery_services.create_shipment(
        actor=delivery_actor,
        order_id=order.id,
        delivery_method=DeliveryMethod.PICKUP,
        tracking_code="HOOK-TRACK-1",
        idempotency_key=key("hook-shipment"),
    )
    delivery_services.dispatch_shipment(
        actor=dispatcher,
        shipment_id=shipment.id,
        responsible_person_name="Synthetic Hook Dispatcher",
        idempotency_key=key("hook-dispatch"),
    )
    dispatched = Notification.objects.get(
        recipient=customer.user, event_type="shipment_dispatched"
    )
    assert dispatched.source_type == "Shipment"
    assert dispatched.source_id == str(shipment.id)
    assert dispatched.payload["order_number"] == order.order_number
    assert dispatched.payload["tracking_code"] == "HOOK-TRACK-1"
    assert dispatched.payload["delivery_method"] == "pickup"

    delivery_services.confirm_shipment_delivery(
        actor=confirmer,
        shipment_id=shipment.id,
        recipient_name="Synthetic Hook Recipient",
        idempotency_key=key("hook-confirm"),
    )
    confirmed = Notification.objects.get(
        recipient=customer.user, event_type="delivery_confirmed"
    )
    assert confirmed.payload == {"order_number": order.order_number}

    # Idempotency keys remain stable per source entity.
    assert Notification.objects.filter(
        recipient=customer.user, event_type="delivery_confirmed"
    ).count() == 1


def test_notification_hook_failure_is_isolated_from_domain_action(
    active_templates, monkeypatch, caplog
):
    caplog.set_level("WARNING", logger="chapino.notifications")

    def fail(**_kwargs):
        raise RuntimeError("synthetic dispatch outage")

    monkeypatch.setattr(
        "apps.notifications.services.dispatch_event", fail
    )
    customer, order = make_customer_order()
    # The order and quote were still created despite notification failure.
    assert order.pk
    assert order.customer_id == customer.id
    assert not Notification.objects.filter(recipient=customer.user).exists()
    messages = [record.getMessage() for record in caplog.records]
    assert "notification.dispatch_failed" in messages
