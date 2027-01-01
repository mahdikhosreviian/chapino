"""Sprint 9 end-to-end API contract journeys over the full Django stack.

These tests connect the customer panel and staff management panel through
real URL routing, DRF views, authentication (OTP via the test-only mock SMS
provider), permissions, services, storage, export tasks and audit logging.
All names, phones, amounts and files are synthetic engineering fixtures.
"""

from __future__ import annotations

import re
from datetime import timedelta
from uuid import uuid4

import pytest
import yaml
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import DataAccessLog
from apps.customers import constants as customer_constants
from apps.customers.models import CustomerGroup
from apps.reports import constants as report_constants
from apps.notifications.sms.mock import MockSMSProvider
from tests.sprint7_helpers import make_delivery_ready_order
from tests.sprint8_helpers import (
    AUDIT_PERMS,
    CUSTOMER_PERMS,
    GROUP_PERMS,
    NOTIFICATION_PERMS,
    REPORT_DOMAIN_PERMS,
    REPORT_PERMS,
    SUPPORT_PERMS,
    all_customer_staff,
    all_notification_staff,
    all_report_staff,
    all_support_staff,
    api_client_for,
    assert_error,
    assert_list,
    make_customer,
    make_customer_staff,
    make_delivery,
    make_notification_staff,
    make_report_staff,
    make_staff_user,
    make_support_staff,
    make_template,
    register,
)
from tests.utils import last_sms_code

pytestmark = pytest.mark.django_db

AUTH = "/api/v1/auth"
CUSTOMERS = "/api/v1/customers"
ORGS = "/api/v1/organizations"
NOTIFICATIONS = "/api/v1/notifications"
SUPPORT = "/api/v1/support"
SUPPORT_ADMIN = f"{SUPPORT}/admin"
REPORTS = "/api/v1/reports"
REPORTS_CUSTOMER = f"{REPORTS}/customer"
REPORTS_ADMIN = f"{REPORTS}/admin"
AUDIT_ADMIN = "/api/v1/admin"

ADDRESS_PAYLOAD = {
    "label": "e2e-shipping",
    "receiver_name": "Synthetic Receiver",
    "receiver_phone": "09121234567",
    "province": "Tehran",
    "city": "Tehran",
    "postal_code": "12345-67890",
    "address_line": "Synthetic Street 1, Unit 2",
}

CONTACT_PAYLOAD = {
    "full_name": "Synthetic Contact",
    "role_title": "Buyer",
    "phone": "09120000000",
    "email": "contact@example.test",
    "notes": "Synthetic contact notes",
    "is_primary": True,
    "is_active": True,
}

ORG_PAYLOAD = {
    "name": "Synthetic E2E Organization",
    "legal_name": "Synthetic E2E Organization LLC",
    "national_id": "1234567890",
    "economic_code": "EC-E2E-1",
    "phone": "02100000000",
    "email": "org@example.test",
    "address": "Synthetic Org Address",
    "notes": "Synthetic org notes",
    "is_active": True,
}


def _pdf_upload(name: str = "synthetic-e2e.pdf"):
    return SimpleUploadedFile(
        name, b"%PDF-1.4 synthetic", content_type="application/pdf"
    )


def _login_customer(client: APIClient, phone_number: str) -> dict:
    requested = client.post(
        f"{AUTH}/customer/otp/request/",
        {"phone_number": phone_number},
        format="json",
    )
    assert requested.status_code == 202, requested.content
    challenge_id = requested.json()["challenge_id"]
    code = last_sms_code()
    assert code not in requested.content.decode()

    verified = client.post(
        f"{AUTH}/customer/otp/verify/",
        {"challenge_id": challenge_id, "code": code},
        format="json",
    )
    assert verified.status_code == 200, verified.content
    body = verified.json()
    assert body["access"]
    assert body["refresh"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {body['access']}")
    return body


def _login_staff(client: APIClient, username: str, password: str) -> dict:
    challenge = client.post(
        f"{AUTH}/staff/login/",
        {"username": username, "password": password},
        format="json",
    )
    assert challenge.status_code == 202, challenge.content
    body = challenge.json()
    assert body["challenge_id"]
    code = last_sms_code()
    assert code not in challenge.content.decode()

    verified = client.post(
        f"{AUTH}/staff/otp/verify/",
        {"challenge_id": body["challenge_id"], "code": code},
        format="json",
    )
    assert verified.status_code == 200, verified.content
    payload = verified.json()
    assert payload["user"]["is_staff"] is True
    assert payload["access"]
    assert payload["refresh"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {payload['access']}")
    return payload


def _grant_panel_permissions(staff):
    register(staff, "customers", *CUSTOMER_PERMS, *GROUP_PERMS)
    register(staff, "notifications", *NOTIFICATION_PERMS)
    register(staff, "support", *SUPPORT_PERMS)
    register(staff, "reports", *REPORT_PERMS)
    register(staff, "audit", *AUDIT_PERMS)
    for app_label, codenames in REPORT_DOMAIN_PERMS.items():
        register(staff, app_label, *codenames)
    return staff


def _close_streaming(response):
    for closer in response._resource_closers:
        closer()
    response._resource_closers.clear()


# --- Customer panel journey --------------------------------------------------


def test_e2e_customer_panel_otp_journey_to_inbox_support_and_reports(
    django_capture_on_commit_callbacks,
):
    ready = make_delivery_ready_order()
    customer = ready["customer"]
    order = ready["order"]
    other = make_customer()
    make_template(
        event_type="support_request",
        subject_template="Support {{ticket_number}}",
        body_template="Ticket {{ticket_number}} about {{subject}}",
    )

    client = APIClient()
    tokens = _login_customer(client, customer.user.phone_number)
    refreshed = client.post(
        f"{AUTH}/token/refresh/",
        {"refresh": tokens["refresh"]},
        format="json",
    )
    assert refreshed.status_code == 200, refreshed.content
    assert refreshed.json()["access"]

    # Profile self-service.
    me = client.get(f"{CUSTOMERS}/me/")
    assert me.status_code == 200, me.content
    assert me.json()["id"] == str(customer.id)
    assert me.json()["phone_number"] == customer.user.phone_number
    profile = client.patch(
        f"{CUSTOMERS}/me/",
        {
            "first_name": "Synthetic",
            "last_name": "Customer",
            "email": "e2e.customer@example.test",
        },
        format="json",
    )
    assert profile.status_code == 200, profile.content
    assert profile.json()["first_name"] == "Synthetic"
    assert profile.json()["last_name"] == "Customer"
    assert profile.json()["email"] == "e2e.customer@example.test"

    # Addresses and contacts through the customer panel.
    address = client.post(
        f"{CUSTOMERS}/me/addresses/",
        {**ADDRESS_PAYLOAD, "is_default": True},
        format="json",
    )
    assert address.status_code == 201, address.content
    assert address.json()["is_default"] is True
    assert address.json()["city"] == "Tehran"
    addresses = assert_list(client.get(f"{CUSTOMERS}/me/addresses/"))
    assert addresses["count"] >= 2

    contact = client.post(
        f"{CUSTOMERS}/me/contacts/", CONTACT_PAYLOAD, format="json"
    )
    assert contact.status_code == 201, contact.content
    contact_id = contact.json()["id"]
    contact_patch = client.patch(
        f"{CUSTOMERS}/me/contacts/{contact_id}/",
        {"role_title": "Purchasing Manager", "is_primary": True},
        format="json",
    )
    assert contact_patch.status_code == 200, contact_patch.content
    assert contact_patch.json()["role_title"] == "Purchasing Manager"
    contacts = assert_list(client.get(f"{CUSTOMERS}/me/contacts/"))
    assert contacts["count"] == 1

    empty_orgs = assert_list(client.get(f"{ORGS}/me/"))
    assert empty_orgs["count"] == 0

    # Support ticket creates an in-app notification and supports attachments.
    ticket_response = client.post(
        f"{SUPPORT}/tickets/",
        {
            "subject": "Synthetic E2E ticket subject",
            "description": "Synthetic E2E ticket description.",
            "category": "order",
            "priority": "high",
            "request_id": "e2e-ticket-create",
        },
        format="json",
    )
    assert ticket_response.status_code == 201, ticket_response.content
    ticket = ticket_response.json()
    assert ticket["ticket_number"].startswith("TKT-")
    assert ticket["status"] == "open"
    assert ticket["category"] == "order"
    assert ticket["priority"] == "high"

    message_response = client.post(
        f"{SUPPORT}/tickets/{ticket['id']}/messages/",
        {"body": "Synthetic E2E message", "request_id": "e2e-ticket-message"},
        format="json",
    )
    assert message_response.status_code == 201, message_response.content
    message = message_response.json()
    assert message["is_staff_reply"] is False

    upload = client.post(
        f"{SUPPORT}/messages/{message['id']}/attachments/",
        {"file": _pdf_upload(), "request_id": "e2e-attachment"},
        format="multipart",
    )
    assert upload.status_code == 201, upload.content
    attachment = upload.json()
    assert attachment["original_filename"] == "synthetic-e2e.pdf"
    assert attachment["detected_format"] == "pdf"
    assert "storage_key" not in attachment

    download = client.get(
        f"{SUPPORT}/attachments/{attachment['id']}/download/"
    )
    assert download.status_code == 200
    assert b"".join(download.streaming_content) == b"%PDF-1.4 synthetic"
    assert download["X-Content-Type-Options"] == "nosniff"
    assert download["Cache-Control"] == "no-store"
    _close_streaming(download)

    # Private conversation lifecycle.
    conversation_response = client.post(
        f"{SUPPORT}/conversations/",
        {
            "subject": "Synthetic E2E private conversation",
            "request_id": "e2e-conversation-create",
        },
        format="json",
    )
    assert conversation_response.status_code == 201, conversation_response.content
    conversation = conversation_response.json()
    assert conversation["conversation_number"].startswith("CNV-")
    assert "customer" not in conversation
    conversation_message = client.post(
        f"{SUPPORT}/conversations/{conversation['id']}/messages/",
        {"body": "Synthetic conversation opening", "request_id": "e2e-conv-msg"},
        format="json",
    )
    assert conversation_message.status_code == 201, conversation_message.content
    conversation_messages = assert_list(
        client.get(f"{SUPPORT}/conversations/{conversation['id']}/messages/")
    )
    assert conversation_messages["count"] == 1

    # Own inbox and preferences.
    inbox = assert_list(client.get(f"{NOTIFICATIONS}/"))
    assert inbox["count"] == 1
    notification = inbox["results"][0]
    assert notification["event_type"] == "support_request"
    assert notification["source_type"] == "SupportTicket"
    assert notification["source_id"] == ticket["id"]
    assert notification["title"] == f"Support {ticket['ticket_number']}"
    assert notification["read_at"] is None
    assert client.get(f"{NOTIFICATIONS}/unread-count/").json() == {
        "unread_count": 1
    }
    marked = client.post(f"{NOTIFICATIONS}/{notification['id']}/read/")
    assert marked.status_code == 200, marked.content
    assert marked.json()["read_at"] is not None
    assert client.get(f"{NOTIFICATIONS}/unread-count/").json() == {
        "unread_count": 0
    }
    preference = client.post(
        f"{NOTIFICATIONS}/preferences/",
        {
            "channel": "in_app",
            "event_type": "support_request",
            "is_enabled": True,
            "request_id": "e2e-pref",
        },
        format="json",
    )
    assert preference.status_code == 200, preference.content
    assert preference.json()["event_type"] == "support_request"
    assert len(client.get(f"{NOTIFICATIONS}/preferences/").json()) == 1

    # Customer report endpoints are scoped to the owner's records.
    for suffix in ("orders", "payments", "invoices", "quotes", "files", "deliveries"):
        report = assert_list(client.get(f"{REPORTS_CUSTOMER}/{suffix}/"))
        assert isinstance(report["results"], list)
    own_orders = assert_list(client.get(f"{REPORTS_CUSTOMER}/orders/"))
    assert [row["id"] for row in own_orders["results"]] == [str(order.id)]
    assert own_orders["results"][0]["currency"] == "TOM"

    # Another authenticated customer cannot see any of these objects.
    other_client = APIClient()
    _login_customer(other_client, other.user.phone_number)
    other_me = other_client.get(f"{CUSTOMERS}/me/")
    assert other_me.status_code == 200
    assert other_me.json()["id"] == str(other.id)
    assert other_me.json()["id"] != str(customer.id)

    assert_error(
        other_client.get(f"{SUPPORT}/tickets/{ticket['id']}/"), 404
    )
    assert_error(
        other_client.get(f"{SUPPORT}/tickets/{ticket['id']}/messages/"), 404
    )
    assert_error(
        other_client.get(
            f"{SUPPORT}/attachments/{attachment['id']}/download/"
        ),
        404,
        "support_not_found",
    )
    assert_error(
        other_client.get(f"{SUPPORT}/conversations/{conversation['id']}/"),
        404,
    )
    assert_error(
        other_client.get(f"{NOTIFICATIONS}/{notification['id']}/"),
        404,
        "not_found",
    )
    assert_error(
        other_client.post(f"{NOTIFICATIONS}/{notification['id']}/read/"),
        404,
        "notification_not_found",
    )
    assert assert_list(other_client.get(f"{SUPPORT}/tickets/"))["count"] == 0
    assert assert_list(other_client.get(f"{NOTIFICATIONS}/"))["count"] == 0
    other_orders = assert_list(other_client.get(f"{REPORTS_CUSTOMER}/orders/"))
    assert other_orders["count"] == 0

    # Schema generation stays healthy after the full journey.
    schema_response = APIClient().get("/api/v1/schema/")
    assert schema_response.status_code == 200
    assert yaml.safe_load(schema_response.content)["openapi"].startswith("3.0")


# --- Staff management panel journey -----------------------------------------


def test_e2e_staff_panel_otp_journey_crm_support_notifications_reports_audit(
    django_capture_on_commit_callbacks,
):
    staff = _grant_panel_permissions(
        make_staff_user("e2e-panel", phone_number="09121000091")
    )
    ready = make_delivery_ready_order()
    customer = ready["customer"]
    order = ready["order"]
    customer_client = api_client_for(customer.user)

    client = APIClient()
    failed_login = client.post(
        f"{AUTH}/staff/login/",
        {"username": staff.username, "password": "wrong-password"},
        format="json",
    )
    assert failed_login.status_code == 401
    assert failed_login.json()["error"]["code"] == "authentication_failed"
    assert "Traceback" not in failed_login.content.decode()

    tokens = _login_staff(client, staff.username, "StrongPass123!")
    assert tokens["user"]["id"] == str(staff.id)
    assert MockSMSProvider.outbox
    rotated = client.post(
        f"{AUTH}/token/refresh/",
        {"refresh": tokens["refresh"]},
        format="json",
    )
    assert rotated.status_code == 200, rotated.content
    assert rotated.json()["access"]
    client.credentials(
        HTTP_AUTHORIZATION=f"Bearer {rotated.json()['access']}"
    )

    # Notification template and provider management through the panel.
    template = client.post(
        f"{NOTIFICATIONS}/admin/templates/",
        {
            "code": "e2e_support_request_inapp",
            "event_type": "support_request",
            "channel": "in_app",
            "name": "E2E support template",
            "subject_template": "Support {{ticket_number}}",
            "body_template": "Ticket {{ticket_number}} about {{subject}}",
            "is_active": True,
            "request_id": "e2e-template-create",
        },
        format="json",
    )
    assert template.status_code == 201, template.content
    template_row = template.json()
    assert template_row["code"] == "e2e_support_request_inapp"
    assert template_row["event_type"] == "support_request"
    template_patch = client.patch(
        f"{NOTIFICATIONS}/admin/templates/{template_row['id']}/",
        {"name": "E2E support template updated", "request_id": "e2e-template-patch"},
        format="json",
    )
    assert template_patch.status_code == 200, template_patch.content
    assert template_patch.json()["name"] == "E2E support template updated"
    assert (
        assert_list(client.get(f"{NOTIFICATIONS}/admin/templates/"))["count"] == 1
    )

    seeded_providers = assert_list(
        client.get(f"{NOTIFICATIONS}/admin/providers/")
    )
    assert {"internal", "email_default", "sms_default"} <= {
        row["code"] for row in seeded_providers["results"]
    }
    provider = client.post(
        f"{NOTIFICATIONS}/admin/providers/",
        {
            "channel": "in_app",
            "code": "e2e_inapp_provider",
            "name": "Synthetic E2E provider",
            "provider_kind": "in_app_internal",
            "is_active": True,
            "is_default": False,
            "notes": "Synthetic E2E provider notes",
            "request_id": "e2e-provider-create",
        },
        format="json",
    )
    assert provider.status_code == 201, provider.content
    provider_row = provider.json()
    assert provider_row["provider_kind"] == "in_app_internal"

    # CRM panel: customers, contacts, notes, tags, discounts and organizations.
    customers = assert_list(client.get(f"{CUSTOMERS}/"))
    assert str(customer.id) in [row["id"] for row in customers["results"]]
    detail = client.get(f"{CUSTOMERS}/{customer.id}/")
    assert detail.status_code == 200, detail.content
    updated_customer = client.patch(
        f"{CUSTOMERS}/{customer.id}/",
        {
            "customer_type": "legal",
            "company_name": "Synthetic E2E Company",
            "national_id": "1234567890",
            "economic_code": "EC-CUST-1",
            "request_id": "e2e-customer-update",
        },
        format="json",
    )
    assert updated_customer.status_code == 200, updated_customer.content
    assert updated_customer.json()["customer_type"] == "legal"
    assert updated_customer.json()["company_name"] == "Synthetic E2E Company"

    staff_contact = client.post(
        f"{CUSTOMERS}/{customer.id}/contacts/",
        {**CONTACT_PAYLOAD, "request_id": "e2e-staff-contact"},
        format="json",
    )
    assert staff_contact.status_code == 201, staff_contact.content
    note = client.post(
        f"{CUSTOMERS}/{customer.id}/notes/",
        {"body": "Synthetic staff note", "request_id": "e2e-note-create"},
        format="json",
    )
    assert note.status_code == 201, note.content
    note_patch = client.patch(
        f"{CUSTOMERS}/{customer.id}/notes/{note.json()['id']}/",
        {"body": "Synthetic staff note updated"},
        format="json",
    )
    assert note_patch.status_code == 200, note_patch.content
    assert note_patch.json()["body"] == "Synthetic staff note updated"

    tag = client.post(
        f"{CUSTOMERS}/{customer.id}/tags/",
        {"label": "  E2EVIP  "},
        format="json",
    )
    assert tag.status_code == 201, tag.content
    assert tag.json()["label"] == "e2evip"
    tagged = assert_list(client.get(f"{CUSTOMERS}/", {"tag": "e2evip"}))
    assert [row["id"] for row in tagged["results"]] == [str(customer.id)]

    now = timezone.now()
    discount = client.post(
        f"{CUSTOMERS}/{customer.id}/discounts/",
        {
            "code": "E2E-10",
            "name": "Synthetic E2E discount",
            "description": "Synthetic discount description",
            "discount_type": "percentage",
            "percentage": "10.0000",
            "valid_from": (now + timedelta(minutes=1)).isoformat(),
            "valid_until": (now + timedelta(days=2)).isoformat(),
            "is_active": True,
            "request_id": "e2e-discount-create",
        },
        format="json",
    )
    assert discount.status_code == 201, discount.content
    assert discount.json()["code"] == "E2E-10"

    group = CustomerGroup.objects.get(code="wholesale")
    grouped = client.patch(
        f"{CUSTOMERS}/{customer.id}/",
        {"group": str(group.id)},
        format="json",
    )
    assert grouped.status_code == 200, grouped.content
    assert grouped.json()["group"]["code"] == "wholesale"

    roles = assert_list(client.get(f"{ORGS}/roles/"))
    role_ids = {row["code"]: row["id"] for row in roles["results"]}
    assert {"owner", "orderer", "approver"} <= set(role_ids)
    org = client.post(
        f"{ORGS}/",
        {**ORG_PAYLOAD, "request_id": "e2e-org-create"},
        format="json",
    )
    assert org.status_code == 201, org.content
    org_row = org.json()
    member = client.post(
        f"{ORGS}/{org_row['id']}/members/",
        {"customer": str(customer.id), "role": role_ids["owner"]},
        format="json",
    )
    assert member.status_code == 201, member.content
    assert member.json()["role"]["code"] == "owner"
    assert assert_list(
        client.get(f"{ORGS}/{org_row['id']}/members/")
    )["count"] == 1

    # Credit creation remains fail-closed until the owner enables it.
    credit_blocked = client.post(
        f"{CUSTOMERS}/{customer.id}/credit-account/",
        {"credit_limit_toman": 1000, "notes": "Synthetic blocked credit"},
        format="json",
    )
    assert_error(credit_blocked, 503, "credit_unavailable")

    # Customer -> support -> staff panel -> moderation -> delivery/inbox.
    ticket_response = customer_client.post(
        f"{SUPPORT}/tickets/",
        {
            "subject": "Synthetic E2E staff ticket",
            "description": "Synthetic ticket for the staff panel journey.",
            "category": "general",
            "priority": "normal",
            "request_id": "e2e-staff-ticket",
        },
        format="json",
    )
    assert ticket_response.status_code == 201, ticket_response.content
    ticket = ticket_response.json()
    customer_message = customer_client.post(
        f"{SUPPORT}/tickets/{ticket['id']}/messages/",
        {"body": "Customer ticket message", "request_id": "e2e-customer-msg"},
        format="json",
    )
    assert customer_message.status_code == 201, customer_message.content
    customer_message_id = customer_message.json()["id"]

    with django_capture_on_commit_callbacks(execute=True):
        reject_marker = customer_client.post(
            f"{SUPPORT}/tickets/{ticket['id']}/messages/",
            {"body": "Second customer message", "request_id": "e2e-customer-msg-2"},
            format="json",
        )
    assert reject_marker.status_code == 201, reject_marker.content

    staff_tickets = assert_list(client.get(f"{SUPPORT_ADMIN}/tickets/"))
    assert [row["id"] for row in staff_tickets["results"]] == [ticket["id"]]
    assert client.get(f"{SUPPORT_ADMIN}/tickets/{ticket['id']}/").status_code == 200
    staff_reply = client.post(
        f"{SUPPORT_ADMIN}/tickets/{ticket['id']}/messages/",
        {
            "body": "Internal staff note",
            "is_internal_note": True,
            "request_id": "e2e-staff-reply",
        },
        format="json",
    )
    assert staff_reply.status_code == 201, staff_reply.content
    assert staff_reply.json()["is_internal_note"] is True
    staff_messages = assert_list(
        client.get(f"{SUPPORT_ADMIN}/tickets/{ticket['id']}/messages/")
    )
    assert staff_messages["count"] == 3

    hidden = client.post(
        f"{SUPPORT_ADMIN}/moderation/actions/",
        {
            "target_type": "ticket_message",
            "target_id": customer_message_id,
            "action": "hidden",
            "reason": "Synthetic moderation hide",
            "request_id": "e2e-moderation-hide",
        },
        format="json",
    )
    assert hidden.status_code == 201, hidden.content
    assert hidden.json()["action"] == "hidden"
    assert (
        assert_list(
            customer_client.get(f"{SUPPORT}/tickets/{ticket['id']}/messages/")
        )["count"]
        == 1
    )
    restored = client.post(
        f"{SUPPORT_ADMIN}/moderation/actions/",
        {
            "target_type": "ticket_message",
            "target_id": customer_message_id,
            "action": "restored",
            "reason": "Synthetic moderation restore",
        },
        format="json",
    )
    assert restored.status_code == 201, restored.content
    assert (
        assert_list(
            customer_client.get(f"{SUPPORT}/tickets/{ticket['id']}/messages/")
        )["count"]
        == 2
    )

    # Private conversation staff access is permission-gated and access logged.
    conversation_response = customer_client.post(
        f"{SUPPORT}/conversations/",
        {"subject": "Synthetic E2E staff conversation", "request_id": "e2e-conv"},
        format="json",
    )
    assert conversation_response.status_code == 201, conversation_response.content
    conversation = conversation_response.json()
    conversation_message = customer_client.post(
        f"{SUPPORT}/conversations/{conversation['id']}/messages/",
        {"body": "Private customer message"},
        format="json",
    )
    assert conversation_message.status_code == 201, conversation_message.content
    assert_list(client.get(f"{SUPPORT_ADMIN}/conversations/"))
    conv_detail = client.get(
        f"{SUPPORT_ADMIN}/conversations/{conversation['id']}/"
    )
    assert conv_detail.status_code == 200, conv_detail.content
    conv_messages = assert_list(
        client.get(
            f"{SUPPORT_ADMIN}/conversations/{conversation['id']}/messages/"
        )
    )
    assert conv_messages["count"] == 1
    conv_reply = client.post(
        f"{SUPPORT_ADMIN}/conversations/{conversation['id']}/messages/",
        {"body": "Staff private reply", "request_id": "e2e-conv-reply"},
        format="json",
    )
    assert conv_reply.status_code == 201, conv_reply.content
    assert DataAccessLog.objects.filter(
        entity_type="Conversation",
        entity_id=str(conversation["id"]),
        actor=staff,
        reason="staff_private_conversation_access",
    ).exists()

    # Delivery list/detail and explicit failed-delivery retry.
    deliveries = assert_list(client.get(f"{NOTIFICATIONS}/admin/deliveries/"))
    assert deliveries["count"] >= 1
    in_app_delivery = next(
        row for row in deliveries["results"] if row["channel"] == "in_app"
    )
    assert (
        client.get(
            f"{NOTIFICATIONS}/admin/deliveries/{in_app_delivery['id']}/"
        ).status_code
        == 200
    )
    failed_delivery = make_delivery(
        status="failed",
        attempt_count=1,
        max_attempts=3,
        last_error_code="provider_error",
        last_error_message="Synthetic delivery failure",
    )
    retry = client.post(
        f"{NOTIFICATIONS}/admin/deliveries/{failed_delivery.id}/retry/",
        {"request_id": "e2e-delivery-retry"},
        format="json",
    )
    assert retry.status_code == 200, retry.content
    assert retry.json()["status"] == "pending"
    assert retry.json()["attempt_count"] == 0
    assert_error(
        client.post(
            f"{NOTIFICATIONS}/admin/deliveries/{failed_delivery.id}/retry/",
            {"unknown_field": True},
            format="json",
        ),
        400,
    )

    # Management reports and CSV export with idempotency and download audit.
    catalog = client.get(f"{REPORTS_ADMIN}/")
    assert catalog.status_code == 200, catalog.content
    assert isinstance(catalog.json(), list)
    assert len(catalog.json()) == len(report_constants.REPORT_DEFINITIONS)
    today = timezone.localdate()
    overview = client.get(
        f"{REPORTS_ADMIN}/orders_overview/",
        {"start_date": today.isoformat(), "end_date": today.isoformat()},
    )
    assert overview.status_code == 200, overview.content
    envelope = overview.json()
    assert envelope["report_code"] == "orders_overview"
    assert envelope["currency"] == "TOM"
    assert envelope["parameters"] == {
        "start_date": today.isoformat(),
        "end_date": today.isoformat(),
    }
    assert envelope["data"]["overdue"]["available"] is False
    assert envelope["data"]["order_count"] >= 1

    export_payload = {
        "report_code": "orders_overview",
        "export_format": "csv",
        "start_date": today.isoformat(),
        "end_date": today.isoformat(),
        "request_id": "e2e-export-create",
    }
    with django_capture_on_commit_callbacks(execute=True):
        created_export = client.post(
            f"{REPORTS_ADMIN}/exports/",
            export_payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="e2e-export-key-0001",
        )
    assert created_export.status_code == 201, created_export.content
    job = created_export.json()
    assert job["status"] == "pending"
    assert job["export_format"] == "csv"

    with django_capture_on_commit_callbacks(execute=True):
        replay = client.post(
            f"{REPORTS_ADMIN}/exports/",
            export_payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="e2e-export-key-0001",
        )
    assert replay.status_code == 200, replay.content
    assert replay.json()["id"] == job["id"]
    assert replay.json()["status"] == "completed"
    assert_error(
        client.post(
            f"{REPORTS_ADMIN}/exports/",
            {
                **export_payload,
                "start_date": (today - timedelta(days=1)).isoformat(),
                "end_date": (today - timedelta(days=1)).isoformat(),
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="e2e-export-key-0001",
        ),
        409,
        "report_conflict",
    )
    assert client.get(f"{REPORTS_ADMIN}/exports/{job['id']}/").status_code == 200
    assert [
        row["id"]
        for row in assert_list(
            client.get(f"{REPORTS_ADMIN}/exports/")
        )["results"]
    ] == [job["id"]]
    export_download = client.get(
        f"{REPORTS_ADMIN}/exports/{job['id']}/download/"
    )
    assert export_download.status_code == 200
    export_content = b"".join(export_download.streaming_content)
    assert export_download["Content-Type"].startswith("text/csv")
    assert export_download["X-Content-Type-Options"] == "nosniff"
    assert export_download["Cache-Control"] == "no-store"
    assert b"orders_overview" in export_content
    _close_streaming(export_download)

    # Audit, security and data-access queries reflect the real journey.
    audit_logs = assert_list(
        client.get(
            f"{AUDIT_ADMIN}/audit-logs/",
            {
                "action": customer_constants.ACTION_CUSTOMER_UPDATE,
                "entity_id": str(customer.id),
                "request_id": "e2e-customer-update",
            },
        )
    )
    assert audit_logs["count"] == 1
    audit_row = audit_logs["results"][0]
    assert audit_row["request_id"] == "e2e-customer-update"
    assert audit_row["actor_id"] == str(staff.id)

    security_events = assert_list(
        client.get(
            f"{AUDIT_ADMIN}/security-events/",
            {"event_type": "auth.staff_login"},
        )
    )
    staff_login_outcomes = {
        row["outcome"]
        for row in security_events["results"]
        if row["identifier"] == staff.username
    }
    assert staff_login_outcomes == {"failure", "success"}
    otp_events = assert_list(
        client.get(
            f"{AUDIT_ADMIN}/security-events/",
            {"event_type": "auth.otp_verify", "outcome": "success"},
        )
    )
    assert otp_events["count"] >= 1

    access_logs = assert_list(
        client.get(
            f"{AUDIT_ADMIN}/data-access-logs/",
            {"entity_type": "ReportExportJob", "entity_id": job["id"]},
        )
    )
    assert access_logs["count"] == 1
    assert (
        access_logs["results"][0]["access_type"]
        == report_constants.DATA_ACCESS_EXPORT_DOWNLOAD
    )
    assert access_logs["results"][0]["actor_id"] == str(staff.id)
    support_access = assert_list(
        client.get(
            f"{AUDIT_ADMIN}/data-access-logs/",
            {"entity_type": "SupportTicket", "entity_id": ticket["id"]},
        )
    )
    assert support_access["count"] >= 1


# --- Permission boundaries, validation and fail-closed behavior -------------


def test_e2e_permission_boundaries_validation_and_fail_closed_paths():
    customer = make_customer()
    customer_client = api_client_for(customer.user)
    anonymous = APIClient()

    customer_endpoints = [
        f"{NOTIFICATIONS}/",
        f"{SUPPORT}/tickets/",
        f"{REPORTS_CUSTOMER}/orders/",
    ]
    staff_only = [
        f"{CUSTOMERS}/",
        f"{ORGS}/",
        f"{NOTIFICATIONS}/admin/templates/",
        f"{SUPPORT_ADMIN}/tickets/",
        f"{REPORTS_ADMIN}/",
        f"{REPORTS_ADMIN}/exports/",
        f"{AUDIT_ADMIN}/audit-logs/",
        f"{AUDIT_ADMIN}/security-events/",
        f"{AUDIT_ADMIN}/data-access-logs/",
    ]
    for url in customer_endpoints:
        assert_error(anonymous.get(url), 401)
        assert customer_client.get(url).status_code == 200
    for url in staff_only:
        assert_error(anonymous.get(url), 401)
        assert_error(customer_client.get(url), 403)

    # A staff user without explicit permissions is denied everywhere.
    no_perms = api_client_for(make_staff_user("e2e-no-perms"))
    for url in staff_only:
        assert_error(no_perms.get(url), 403)

    # Method-specific CRM permissions.
    viewer = make_customer_staff("view_customer")
    viewer_client = api_client_for(viewer)
    assert viewer_client.get(f"{CUSTOMERS}/{customer.id}/").status_code == 200
    assert_error(
        viewer_client.patch(
            f"{CUSTOMERS}/{customer.id}/",
            {"company_name": "Denied"},
            format="json",
        ),
        403,
    )

    # Support private conversations require both view and access permissions.
    view_only = api_client_for(
        make_support_staff("view_conversation")
    )
    assert_error(view_only.get(f"{SUPPORT_ADMIN}/conversations/"), 403)

    # Report domain permissions are enforced fail-closed on read and export.
    finance_client = api_client_for(
        make_report_staff("view_report", "export_report", domains=("finance",))
    )
    assert finance_client.get(f"{REPORTS_ADMIN}/sales_daily/").status_code == 200
    assert_error(
        finance_client.get(f"{REPORTS_ADMIN}/frequent_customers/"),
        403,
        "report_permission_denied",
    )
    today = timezone.localdate().isoformat()
    assert_error(
        finance_client.post(
            f"{REPORTS_ADMIN}/exports/",
            {
                "report_code": "frequent_customers",
                "export_format": "csv",
                "start_date": today,
                "end_date": today,
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="e2e-denied-export-key",
        ),
        403,
        "report_permission_denied",
    )

    # Notification viewers can read but cannot mutate or retry.
    notification_viewer = api_client_for(
        make_notification_staff("view_notificationprovider")
    )
    assert_list(notification_viewer.get(f"{NOTIFICATIONS}/admin/providers/"))
    assert_error(
        notification_viewer.post(
            f"{NOTIFICATIONS}/admin/providers/",
            {
                "channel": "in_app",
                "code": "denied_provider",
                "name": "Denied",
                "provider_kind": "in_app_internal",
            },
            format="json",
        ),
        403,
    )

    # Structured validation errors never leak internals.
    bad_ticket = customer_client.post(
        f"{SUPPORT}/tickets/",
        {"subject": "", "description": "x", "category": "not-a-category"},
        format="json",
    )
    error = assert_error(bad_ticket, 400, "invalid")
    assert "category" in error["details"]
    assert "subject" in error["details"]

    missing_key_export = api_client_for(all_report_staff()).post(
        f"{REPORTS_ADMIN}/exports/",
        {
            "report_code": "orders_overview",
            "export_format": "csv",
            "start_date": today,
            "end_date": today,
        },
        format="json",
    )
    error = assert_error(missing_key_export, 400, "invalid_report_input")
    assert "idempotency_key" in error["details"]

    xlsx_export = api_client_for(all_report_staff()).post(
        f"{REPORTS_ADMIN}/exports/",
        {
            "report_code": "orders_overview",
            "export_format": "xlsx",
            "start_date": today,
            "end_date": today,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="e2e-xlsx-export-key",
    )
    assert_error(xlsx_export, 400, "export_format_unavailable")

    malformed = customer_client.get(f"{SUPPORT}/tickets/not-a-uuid/")
    assert_error(malformed, 404)
    unknown = customer_client.get(f"{SUPPORT}/tickets/{uuid4()}/")
    assert_error(unknown, 404)

    # Customer self endpoints require a customer profile (staff denied).
    support_staff_client = api_client_for(all_support_staff())
    assert_error(support_staff_client.get(f"{CUSTOMERS}/me/"), 403)
    # Notification inboxes are per-user; staff have an empty inbox of their own.
    assert (
        assert_list(
            api_client_for(all_notification_staff()).get(f"{NOTIFICATIONS}/")
        )["count"]
        == 0
    )
    assert_error(
        api_client_for(all_customer_staff()).get(f"{REPORTS_CUSTOMER}/orders/"),
        403,
    )

    # Data-access logs are staff-only; customer replies are not logged as
    # staff data access.
    assert DataAccessLog.objects.count() == 0


# --- OpenAPI contract for the connected panels ------------------------------


def test_e2e_openapi_contract_covers_connected_panel_routes():
    response = APIClient().get("/api/v1/schema/")
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    assert schema["openapi"].startswith("3.0")
    paths = schema["paths"]

    expected_operations = {
        f"{AUTH}/customer/otp/request/": {"post"},
        f"{AUTH}/customer/otp/verify/": {"post"},
        f"{AUTH}/staff/login/": {"post"},
        f"{AUTH}/staff/otp/verify/": {"post"},
        f"{AUTH}/token/refresh/": {"post"},
        f"{CUSTOMERS}/me/": {"get", "patch"},
        f"{CUSTOMERS}/me/addresses/": {"get", "post"},
        f"{CUSTOMERS}/me/addresses/{{id}}/": {"get", "patch", "delete"},
        f"{CUSTOMERS}/me/contacts/": {"get", "post"},
        f"{CUSTOMERS}/me/contacts/{{id}}/": {"get", "patch", "delete"},
        f"{CUSTOMERS}/": {"get"},
        f"{CUSTOMERS}/{{id}}/": {"get", "patch"},
        f"{ORGS}/": {"get", "post"},
        f"{ORGS}/{{id}}/": {"get", "patch"},
        f"{ORGS}/roles/": {"get"},
        f"{ORGS}/{{organization_pk}}/members/": {"get", "post"},
        f"{NOTIFICATIONS}/": {"get"},
        f"{NOTIFICATIONS}/unread-count/": {"get"},
        f"{NOTIFICATIONS}/preferences/": {"get", "post", "put"},
        f"{NOTIFICATIONS}/{{id}}/read/": {"post"},
        f"{NOTIFICATIONS}/admin/templates/": {"get", "post"},
        f"{NOTIFICATIONS}/admin/providers/": {"get", "post"},
        f"{NOTIFICATIONS}/admin/deliveries/": {"get"},
        f"{NOTIFICATIONS}/admin/deliveries/{{id}}/retry/": {"post"},
        f"{SUPPORT}/tickets/": {"get", "post"},
        f"{SUPPORT}/tickets/{{id}}/": {"get"},
        f"{SUPPORT}/tickets/{{ticket_pk}}/messages/": {"get", "post"},
        f"{SUPPORT}/conversations/": {"get", "post"},
        f"{SUPPORT}/conversations/{{id}}/": {"get"},
        f"{SUPPORT}/conversations/{{conversation_pk}}/messages/": {
            "get",
            "post",
        },
        f"{SUPPORT}/messages/{{id}}/attachments/": {"post"},
        f"{SUPPORT}/attachments/{{id}}/download/": {"get"},
        f"{SUPPORT}/moderation/reports/": {"post"},
        f"{SUPPORT_ADMIN}/tickets/": {"get"},
        f"{SUPPORT_ADMIN}/tickets/{{id}}/": {"get", "patch"},
        f"{SUPPORT_ADMIN}/tickets/{{ticket_pk}}/messages/": {"get", "post"},
        f"{SUPPORT_ADMIN}/conversations/": {"get"},
        f"{SUPPORT_ADMIN}/conversations/{{id}}/": {"get", "patch"},
        f"{SUPPORT_ADMIN}/conversations/{{conversation_pk}}/messages/": {
            "get",
            "post",
        },
        f"{SUPPORT_ADMIN}/moderation/": {"get"},
        f"{SUPPORT_ADMIN}/moderation/actions/": {"post"},
        f"{REPORTS_CUSTOMER}/orders/": {"get"},
        f"{REPORTS_CUSTOMER}/payments/": {"get"},
        f"{REPORTS_CUSTOMER}/invoices/": {"get"},
        f"{REPORTS_CUSTOMER}/quotes/": {"get"},
        f"{REPORTS_CUSTOMER}/files/": {"get"},
        f"{REPORTS_CUSTOMER}/deliveries/": {"get"},
        f"{REPORTS_ADMIN}/": {"get"},
        f"{REPORTS_ADMIN}/exports/": {"get", "post"},
        f"{REPORTS_ADMIN}/exports/{{id}}/": {"get"},
        f"{REPORTS_ADMIN}/exports/{{id}}/download/": {"get"},
        f"{AUDIT_ADMIN}/audit-logs/": {"get"},
        f"{AUDIT_ADMIN}/security-events/": {"get"},
        f"{AUDIT_ADMIN}/data-access-logs/": {"get"},
    }
    for path, methods in expected_operations.items():
        assert path in paths, path
        operations = paths[path]
        actual = {
            method.lower()
            for method in operations
            if method.lower()
            in {"get", "post", "put", "patch", "delete", "head", "options"}
        }
        assert methods <= actual, (path, methods, actual)
        template_params = set(re.findall(r"{([^}]+)}", path))
        for method in methods:
            operation = operations[method]
            assert operation.get("operationId"), (path, method)
            assert operation.get("responses"), (path, method)
            parameters = operation.get("parameters", [])
            path_params = {
                param["name"]
                for param in parameters
                if param.get("in") == "path"
            }
            assert template_params <= path_params, (path, method)
            if not path.startswith(AUTH):
                assert operation.get("security") == [
                    {"jwtAuth": []},
                    {"cookieAuth": []},
                ], (path, method)

    # Sensitive/public tokens never appear in customer/staff panel paths.
    for path in paths:
        if path.startswith(
            (
                CUSTOMERS,
                ORGS,
                NOTIFICATIONS,
                SUPPORT,
                REPORTS,
                AUDIT_ADMIN,
            )
        ):
            for token in (
                "public",
                "guest",
                "signed-url",
                "storage-key",
                "password",
                "token",
            ):
                assert token not in path, path
