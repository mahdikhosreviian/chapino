"""Synthetic helpers for Sprint 8 CRM, notifications, support, reports and audit tests.

All names, identifiers, amounts and credentials are arbitrary engineering test
values. No real policies, tariffs, secrets or customer data are encoded.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.utils import timezone
from rest_framework.test import APIClient

from apps.customers import services as customer_services
from apps.customers.models import (
    CustomerActivity,
    CustomerContact,
    CustomerCreditAccount,
    CustomerDiscount,
    CustomerNote,
    CustomerTag,
    OrganizationRole,
)
from apps.notifications import services as notification_services
from apps.notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationProvider,
    NotificationTemplate,
)
from apps.reports import services as report_services
from apps.support import services as support_services
from apps.support.models import (
    Conversation,
    SupportTicket,
)
from tests.catalog_helpers import unique_suffix
from tests.orders_helpers import make_order_customer
from tests.sprint7_helpers import api_client_for, key
from tests.utils import authenticate, create_customer, create_staff

__all__ = [
    "api_client_for",
    "key",
    "register",
    "make_customer_staff",
    "all_customer_staff",
    "make_notification_staff",
    "all_notification_staff",
    "make_support_staff",
    "all_support_staff",
    "make_report_staff",
    "all_report_staff",
    "make_audit_staff",
    "all_audit_staff",
    "make_customer",
    "make_staff_user",
    "make_org_role",
    "make_ticket",
    "make_conversation",
    "make_template",
    "make_provider",
    "make_notification",
    "make_delivery",
    "make_export_job",
    "grant_permissions",
    "error_payload",
    "assert_error",
    "assert_list",
]

CUSTOMER_PERMS = (
    "view_customer",
    "change_customer",
    "view_customercontact",
    "add_customercontact",
    "change_customercontact",
    "delete_customercontact",
    "view_customernote",
    "add_customernote",
    "change_customernote",
    "view_customertag",
    "add_customertag",
    "delete_customertag",
    "view_customerdiscount",
    "add_customerdiscount",
    "change_customerdiscount",
    "view_customeractivity",
    "view_organization",
    "add_organization",
    "change_organization",
    "view_organizationrole",
    "view_organizationmember",
    "add_organizationmember",
    "change_organizationmember",
    "view_customercreditaccount",
    "add_customercreditaccount",
    "change_customercreditaccount",
)

GROUP_PERMS = (
    "view_customergroup",
    "add_customergroup",
    "change_customergroup",
    "delete_customergroup",
)

NOTIFICATION_PERMS = (
    "view_notificationtemplate",
    "add_notificationtemplate",
    "change_notificationtemplate",
    "delete_notificationtemplate",
    "view_notificationprovider",
    "manage_notificationprovider",
    "view_notificationdelivery",
    "retry_notificationdelivery",
)

SUPPORT_PERMS = (
    "view_supportticket",
    "add_supportticket",
    "change_supportticket",
    "view_ticketmessage",
    "add_ticketmessage",
    "view_ticketattachment",
    "add_ticketattachment",
    "view_conversation",
    "access_private_conversation",
    "change_conversation",
    "add_conversationmessage",
    "moderate_content",
)

REPORT_PERMS = (
    "view_report",
    "export_report",
)

REPORT_DOMAIN_PERMS = {
    "finance": ("view_finance",),
    "orders": ("view_order",),
    "customers": ("view_customer",),
    "production": ("view_productionjob",),
    "machines": ("view_machine",),
    "inventory": ("view_material",),
    "purchasing": ("view_supplier",),
    "delivery": ("view_shipment",),
}

AUDIT_PERMS = (
    "view_auditlog",
    "view_securityevent",
    "view_dataaccesslog",
)


def _clear_perm_cache(user) -> None:
    for attr in ("_perm_cache", "_user_perm_cache", "_group_perm_cache"):
        if hasattr(user, attr):
            delattr(user, attr)


def _grant(user, app_label: str, codenames) -> None:
    permissions = Permission.objects.filter(
        content_type__app_label=app_label,
        codename__in=list(codenames),
    )
    found = set(permissions.values_list("codename", flat=True))
    missing = sorted(set(codenames) - found)
    assert not missing, f"Missing {app_label} permissions: {missing}"
    user.user_permissions.add(*permissions)
    _clear_perm_cache(user)


def grant_permissions(user, *specs):
    """Grant permissions using ``("app_label", codename)`` pairs."""

    for app_label, codename in specs:
        _grant(user, app_label, (codename,))
    return user


def register(user, app_label: str, *codenames: str):
    if codenames:
        _grant(user, app_label, codenames)
    return user


def make_staff_user(prefix: str = "s8-staff", **overrides):
    overrides.setdefault("phone_number", None)
    return create_staff(
        username=f"{prefix}-{unique_suffix()}",
        password="StrongPass123!",
        **overrides,
    )


def make_customer_staff(*codenames: str, with_groups: bool = False, **overrides):
    staff = make_staff_user("cust-staff", **overrides)
    if codenames:
        _grant(staff, "customers", codenames)
    if with_groups:
        _grant(staff, "customers", GROUP_PERMS)
    return staff


def all_customer_staff(*, with_groups: bool = True, **overrides):
    return make_customer_staff(
        *CUSTOMER_PERMS, with_groups=with_groups, **overrides
    )


def make_notification_staff(*codenames: str, **overrides):
    staff = make_staff_user("notif-staff", **overrides)
    if codenames:
        _grant(staff, "notifications", codenames)
    return staff


def all_notification_staff(**overrides):
    return make_notification_staff(*NOTIFICATION_PERMS, **overrides)


def make_support_staff(*codenames: str, **overrides):
    staff = make_staff_user("support-staff", **overrides)
    if codenames:
        _grant(staff, "support", codenames)
    return staff


def all_support_staff(**overrides):
    return make_support_staff(*SUPPORT_PERMS, **overrides)


def make_report_staff(
    *codenames: str,
    domains: tuple[str, ...] = (),
    **overrides,
):
    staff = make_staff_user("report-staff", **overrides)
    if codenames:
        _grant(staff, "reports", codenames)
    for domain in domains:
        perms = REPORT_DOMAIN_PERMS[domain]
        _grant(staff, domain, perms)
    return staff


def all_report_staff(*, all_domains: bool = True, **overrides):
    domains = tuple(REPORT_DOMAIN_PERMS) if all_domains else ()
    return make_report_staff(
        *REPORT_PERMS, domains=domains, **overrides
    )


def make_audit_staff(*codenames: str, **overrides):
    staff = make_staff_user("audit-staff", **overrides)
    if codenames:
        _grant(staff, "audit", codenames)
    return staff


def all_audit_staff(**overrides):
    return make_audit_staff(*AUDIT_PERMS, **overrides)


def make_customer(phone: str | None = None, **kwargs):
    phone = phone or f"0915{uuid4().int % 10_000_000:07d}"
    return create_customer(phone, **kwargs)


def make_org_role(code: str | None = None) -> OrganizationRole:
    code = code or f"role_{unique_suffix()[:10]}"
    role, _ = OrganizationRole.objects.get_or_create(
        code=code,
        defaults={"name": code.replace("_", " ").title(), "is_active": True},
    )
    return role


def _actor_with_customer():
    customer = make_order_customer(with_address=True, is_default=True)
    return customer


def make_ticket(
    customer=None,
    *,
    actor=None,
    subject: str = "Synthetic support ticket",
    description: str = "Synthetic ticket description.",
    category: str = "general",
    priority: str = "normal",
    order_id=None,
    request_id: str = "",
):
    customer = customer or make_customer()
    actor = actor or customer.user
    return support_services.create_ticket(
        actor=actor,
        data={
            "subject": subject,
            "description": description,
            "category": category,
            "priority": priority,
            "order_id": order_id,
        },
        request_id=request_id,
    )


def make_conversation(
    customer=None,
    *,
    actor=None,
    subject: str = "Synthetic private conversation",
    order_id=None,
    request_id: str = "",
):
    customer = customer or make_customer()
    actor = actor or customer.user
    return support_services.create_conversation(
        actor=actor,
        data={"subject": subject, "order_id": order_id},
        request_id=request_id,
    )


def make_template(
    actor=None,
    *,
    code: str | None = None,
    event_type: str = "order_registered",
    channel: str = "in_app",
    name: str = "Synthetic template",
    subject_template: str = "Order {{order_number}}",
    body_template: str = "Order {{order_number}} for {{customer_name}}",
    is_active: bool = True,
):
    actor = actor or all_notification_staff()
    return notification_services.create_template(
        actor=actor,
        data={
            "code": code or f"tpl_{unique_suffix()[:12]}",
            "event_type": event_type,
            "channel": channel,
            "name": name,
            "subject_template": subject_template,
            "body_template": body_template,
            "is_active": is_active,
        },
        request_id=f"req-{unique_suffix()}",
    )


def make_provider(
    actor=None,
    *,
    channel: str = "in_app",
    code: str | None = None,
    name: str = "Synthetic provider",
    provider_kind: str = "in_app_internal",
    is_active: bool = True,
    is_default: bool = False,
    notes: str = "",
):
    actor = actor or all_notification_staff()
    return notification_services.create_provider(
        actor=actor,
        data={
            "channel": channel,
            "code": code or f"provider_{unique_suffix()[:12]}",
            "name": name,
            "provider_kind": provider_kind,
            "is_active": is_active,
            "is_default": is_default,
            "notes": notes,
        },
        request_id=f"req-{unique_suffix()}",
    )


def make_notification(
    recipient=None,
    *,
    event_type: str = "order_registered",
    title: str = "Synthetic notification",
    body: str = "Synthetic notification body",
    idempotency_key: str | None = None,
    read_at=None,
):
    recipient = recipient or make_customer().user
    return Notification.objects.create(
        recipient=recipient,
        event_type=event_type,
        title=title,
        body=body,
        payload={},
        idempotency_key=idempotency_key or key("notif"),
        request_hash="a" * 64,
        read_at=read_at,
    )


def make_delivery(
    notification=None,
    *,
    channel: str = "in_app",
    provider=None,
    status: str = "pending",
    attempt_count: int = 0,
    max_attempts: int = 3,
    next_retry_at=None,
    rendered_subject: str = "Synthetic subject",
    rendered_body: str = "Synthetic rendered body",
    last_error_code: str = "",
    last_error_message: str = "",
):
    notification = notification or make_notification()
    return NotificationDelivery.objects.create(
        notification=notification,
        channel=channel,
        provider=provider,
        status=status,
        attempt_count=attempt_count,
        max_attempts=max_attempts,
        next_retry_at=next_retry_at,
        rendered_subject=rendered_subject,
        rendered_body=rendered_body,
        last_error_code=last_error_code,
        last_error_message=last_error_message,
    )


def make_export_job(
    actor=None,
    *,
    report_code: str = "orders_overview",
    export_format: str = "csv",
    params=None,
    idempotency_key: str | None = None,
):
    actor = actor or all_report_staff()
    return report_services.create_export_job(
        actor=actor,
        report_code=report_code,
        export_format=export_format,
        params=params or {},
        idempotency_key=idempotency_key or key("export"),
        request_id=f"req-{unique_suffix()}",
    )


def error_payload(response):
    body = response.json()
    assert set(body) == {"error"}, body
    return body["error"]


def assert_error(response, status_code: int, code: str | None = None):
    assert response.status_code == status_code, response.content
    error = error_payload(response)
    assert {"code", "message", "details"} <= set(error), error
    if code is not None:
        assert error["code"] == code, error
    text = response.content.decode()
    for forbidden in (
        "Traceback",
        "psycopg",
        "duplicate key",
        "SECRET_KEY",
        "password",
        "card_number",
        "cvv",
    ):
        assert forbidden not in text, forbidden
    return error


def assert_list(response):
    assert response.status_code == 200, response.content
    body = response.json()
    assert set(body) >= {"count", "results"}
    return body
