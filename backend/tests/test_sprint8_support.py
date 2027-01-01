"""Sprint 8 support tickets, conversations, attachments and moderation tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.audit.models import AuditLog, DataAccessLog
from apps.customers.models import CustomerActivity
from apps.files.storage import storage_key_exists
from apps.notifications.models import Notification
from apps.support import constants, errors
from apps.support import services as support_services
from apps.support.models import (
    Conversation,
    ConversationMessage,
    ConversationParticipant,
    ModerationEvent,
    SupportTicket,
    TicketAttachment,
    TicketMessage,
)
from tests.orders_helpers import (
    make_order_customer,
    make_order_for_customer,
)
from tests.sprint8_helpers import (
    all_support_staff,
    api_client_for,
    assert_error,
    assert_list,
    make_conversation,
    make_customer,
    make_staff_user,
    make_support_staff,
    make_template,
    make_ticket,
)

pytestmark = pytest.mark.django_db

SUPPORT = "/api/v1/support"
ADMIN = f"{SUPPORT}/admin"


def _ticket_payload(**overrides):
    payload = {
        "subject": "Synthetic ticket subject",
        "description": "Synthetic ticket description.",
        "category": "order",
        "priority": "high",
    }
    payload.update(overrides)
    return payload


def _pdf_upload(name: str = "synthetic.pdf", data: bytes = b"%PDF-1.4 synthetic"):
    return SimpleUploadedFile(name, data, content_type="application/pdf")


def _staff_with_both_conversation_perms(*extra: str):
    return make_support_staff(
        "view_conversation",
        "access_private_conversation",
        *extra,
    )


# --- Customer tickets -------------------------------------------------------


def test_customer_ticket_create_hook_list_messages_and_isolation():
    make_template(
        event_type="support_request",
        code="support_request_inapp",
        subject_template="Support {{ticket_number}}",
        body_template="Ticket {{ticket_number}} about {{subject}}",
    )
    customer = make_customer()
    other = make_customer()
    client = api_client_for(customer.user)

    created = client.post(
        f"{SUPPORT}/tickets/",
        {**_ticket_payload(), "request_id": "ticket-req-1"},
        format="json",
    )
    assert created.status_code == 201, created.content
    ticket = created.json()
    assert ticket["ticket_number"].startswith("TKT-")
    assert ticket["status"] == "open"
    assert ticket["category"] == "order"
    assert ticket["priority"] == "high"
    assert ticket["order"] is None
    assert ticket["closed_at"] is None
    assert "customer" not in ticket
    assert "assigned_to" not in ticket

    db_ticket = SupportTicket.objects.get(pk=ticket["id"])
    assert db_ticket.request_id == "ticket-req-1"
    assert db_ticket.created_by_id == customer.user_id
    audit = AuditLog.objects.get(
        action=constants.ACTION_TICKET_CREATE, entity_id=ticket["id"]
    )
    assert audit.request_id == "ticket-req-1"
    assert CustomerActivity.objects.filter(
        customer=db_ticket.customer, activity_type="support_ticket"
    ).exists()
    notification = Notification.objects.get(
        recipient=customer.user,
        source_type="SupportTicket",
        source_id=ticket["id"],
    )
    assert notification.event_type == "support_request"
    assert notification.title == f"Support {ticket['ticket_number']}"
    assert (
        notification.body
        == f"Ticket {ticket['ticket_number']} about Synthetic ticket subject"
    )
    assert notification.payload == {
        "ticket_number": ticket["ticket_number"],
        "subject": "Synthetic ticket subject",
    }

    listing = assert_list(client.get(f"{SUPPORT}/tickets/"))
    assert [row["id"] for row in listing["results"]] == [ticket["id"]]
    filtered = assert_list(
        client.get(
            f"{SUPPORT}/tickets/?status=open&category=order&priority=high"
        )
    )
    assert filtered["count"] == 1
    searched = assert_list(client.get(f"{SUPPORT}/tickets/?search=Synthetic"))
    assert searched["count"] == 1

    detail = client.get(f"{SUPPORT}/tickets/{ticket['id']}/")
    assert detail.status_code == 200
    assert detail.json()["ticket_number"] == ticket["ticket_number"]

    first_message = client.post(
        f"{SUPPORT}/tickets/{ticket['id']}/messages/",
        {"body": "Synthetic customer follow-up", "request_id": "msg-req-1"},
        format="json",
    )
    assert first_message.status_code == 201, first_message.content
    message = first_message.json()
    assert message["body"] == "Synthetic customer follow-up"
    assert message["is_staff_reply"] is False
    assert message["attachments"] == []

    internal_denied = client.post(
        f"{SUPPORT}/tickets/{ticket['id']}/messages/",
        {"body": "Internal attempt", "is_internal_note": True},
        format="json",
    )
    assert_error(internal_denied, 403, "support_permission_denied")

    messages = assert_list(
        client.get(f"{SUPPORT}/tickets/{ticket['id']}/messages/")
    )
    assert [row["id"] for row in messages["results"]] == [message["id"]]

    # Another customer cannot see or write to the ticket or its messages.
    other_client = api_client_for(other.user)
    assert other_client.get(f"{SUPPORT}/tickets/").json()["count"] == 0
    assert (
        other_client.get(f"{SUPPORT}/tickets/{ticket['id']}/").status_code
        == 404
    )
    assert (
        other_client.get(
            f"{SUPPORT}/tickets/{ticket['id']}/messages/"
        ).status_code
        == 404
    )
    assert (
        other_client.post(
            f"{SUPPORT}/tickets/{ticket['id']}/messages/",
            {"body": "Steal"},
            format="json",
        ).status_code
        == 404
    )

    # Staff users without a customer profile cannot use customer endpoints.
    staff_client = api_client_for(make_staff_user())
    assert (
        staff_client.post(
            f"{SUPPORT}/tickets/", _ticket_payload(), format="json"
        ).status_code
        == 403
    )
    assert staff_client.get(f"{SUPPORT}/tickets/").status_code == 403


def test_customer_ticket_order_binding_and_validation():
    customer = make_order_customer(with_address=True, is_default=True)
    other = make_order_customer(with_address=True, is_default=True)
    order, _quote = make_order_for_customer(customer)
    _foreign_order, _foreign_quote = make_order_for_customer(other)
    client = api_client_for(customer.user)

    own = client.post(
        f"{SUPPORT}/tickets/",
        {**_ticket_payload(), "order_id": str(order.id)},
        format="json",
    )
    assert own.status_code == 201, own.content
    assert own.json()["order"] == str(order.id)

    foreign = client.post(
        f"{SUPPORT}/tickets/",
        {**_ticket_payload(), "order_id": str(_foreign_order.id)},
        format="json",
    )
    error = assert_error(foreign, 400, "invalid_support_input")
    assert "order_id" in error["details"]

    missing_order = client.post(
        f"{SUPPORT}/tickets/",
        {**_ticket_payload(), "order_id": str(uuid4())},
        format="json",
    )
    error = assert_error(missing_order, 400, "invalid_support_input")
    assert "order_id" in error["details"]

    blank_subject = client.post(
        f"{SUPPORT}/tickets/",
        _ticket_payload(subject="   "),
        format="json",
    )
    assert blank_subject.status_code == 400
    assert "subject" in blank_subject.json()["error"]["details"]
    bad_category = client.post(
        f"{SUPPORT}/tickets/",
        _ticket_payload(category="unknown"),
        format="json",
    )
    assert bad_category.status_code == 400
    unknown_field = client.post(
        f"{SUPPORT}/tickets/",
        {**_ticket_payload(), "status": "closed"},
        format="json",
    )
    assert unknown_field.status_code == 400

    with pytest.raises(errors.InvalidSupportInput) as exc:
        support_services.create_ticket(
            actor=customer.user, data=["not", "object"]
        )
    assert exc.value.field is None
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.create_ticket(
            actor=make_staff_user(), data=_ticket_payload()
        )


def test_customer_ticket_closed_blocks_messages_and_hidden_messages_are_filtered():
    ticket = make_ticket()
    actor = all_support_staff()
    support_services.add_ticket_message(
        actor=ticket.created_by,
        ticket_id=ticket.id,
        body="Visible customer message",
    )
    support_services.add_ticket_message(
        actor=actor,
        ticket_id=ticket.id,
        body="Internal staff note",
        is_internal_note=True,
    )
    support_services.update_ticket(
        actor=actor,
        ticket_id=ticket.id,
        updates={"status": "closed", "resolution_summary": "Resolved synthetically"},
    )
    client = api_client_for(ticket.customer.user)

    listing = assert_list(
        client.get(f"{SUPPORT}/tickets/{ticket.id}/messages/")
    )
    assert {row["body"] for row in listing["results"]} == {
        "Visible customer message"
    }

    blocked = client.post(
        f"{SUPPORT}/tickets/{ticket.id}/messages/",
        {"body": "Too late"},
        format="json",
    )
    assert_error(blocked, 409, "support_conflict")

    detail = client.get(f"{SUPPORT}/tickets/{ticket.id}/")
    assert detail.status_code == 200
    assert detail.json()["status"] == "closed"
    assert detail.json()["closed_at"] is not None


# --- Staff tickets ----------------------------------------------------------


def test_staff_ticket_admin_permissions_update_activity_and_access_log():
    ticket = make_ticket(subject="Staff visible ticket", description="Initial")
    customer = ticket.customer
    actor = all_support_staff()
    client = api_client_for(actor)

    listing = assert_list(client.get(f"{ADMIN}/tickets/"))
    assert [row["id"] for row in listing["results"]] == [str(ticket.id)]
    filtered = assert_list(
        client.get(
            f"{ADMIN}/tickets/?status=open&category=general&priority=normal"
            f"&assigned_to=unassigned&customer={customer.id}"
        )
    )
    assert filtered["count"] == 1
    searched = assert_list(client.get(f"{ADMIN}/tickets/?search=Staff"))
    assert searched["count"] == 1
    ordered = assert_list(
        client.get(f"{ADMIN}/tickets/?ordering=-created_at")
    )
    assert ordered["count"] == 1

    detail = client.get(f"{ADMIN}/tickets/{ticket.id}/")
    assert detail.status_code == 200, detail.content
    assert detail.json()["customer"] == str(customer.id)
    access = DataAccessLog.objects.get(
        access_type=constants.DATA_ACCESS_TICKET,
        entity_type="SupportTicket",
        entity_id=str(ticket.id),
        reason="staff_support_ticket_access",
    )
    assert access.actor_id == actor.id
    assert access.metadata == {"view": "detail"}

    assignee = make_staff_user("assignee")
    patched = client.patch(
        f"{ADMIN}/tickets/{ticket.id}/",
        {
            "status": "in_progress",
            "priority": "urgent",
            "category": "payment",
            "assigned_to": str(assignee.id),
            "resolution_summary": "Synthetic resolution",
            "request_id": "ticket-update-req",
        },
        format="json",
    )
    assert patched.status_code == 200, patched.content
    body = patched.json()
    assert body["status"] == "in_progress"
    assert body["priority"] == "urgent"
    assert body["category"] == "payment"
    assert body["assigned_to"] == str(assignee.id)
    assert body["resolution_summary"] == "Synthetic resolution"
    assert AuditLog.objects.filter(
        action=constants.ACTION_TICKET_UPDATE, entity_id=str(ticket.id)
    ).count() == 1
    assert CustomerActivity.objects.filter(
        customer=customer, activity_type="support_ticket"
    ).count() == 2

    # No-op and empty updates do not add audit/activity rows.
    noop = client.patch(
        f"{ADMIN}/tickets/{ticket.id}/",
        {"request_id": "noop-req"},
        format="json",
    )
    assert noop.status_code == 200
    assert AuditLog.objects.filter(
        action=constants.ACTION_TICKET_UPDATE, entity_id=str(ticket.id)
    ).count() == 1
    assert CustomerActivity.objects.filter(
        customer=customer, activity_type="support_ticket"
    ).count() == 2

    # Invalid transitions and invalid assignees are rejected.
    backward = client.patch(
        f"{ADMIN}/tickets/{ticket.id}/",
        {"status": "open"},
        format="json",
    )
    assert_error(backward, 409, "support_conflict")
    bad_assignee = client.patch(
        f"{ADMIN}/tickets/{ticket.id}/",
        {"assigned_to": str(customer.user_id)},
        format="json",
    )
    error = assert_error(bad_assignee, 400, "invalid_support_input")
    assert "assigned_to" in error["details"]
    unassign = client.patch(
        f"{ADMIN}/tickets/{ticket.id}/",
        {"assigned_to": None, "priority": "low"},
        format="json",
    )
    assert unassign.status_code == 200
    assert unassign.json()["assigned_to"] is None

    # Closing sets closed metadata and prevents later updates.
    closed = client.patch(
        f"{ADMIN}/tickets/{ticket.id}/",
        {"status": "closed", "resolution_summary": "Closed synthetically"},
        format="json",
    )
    assert closed.status_code == 200, closed.content
    assert closed.json()["status"] == "closed"
    assert closed.json()["closed_at"] is not None
    assert closed.json()["closed_by"] == str(actor.id)
    ticket.refresh_from_db()
    assert ticket.closed_at is not None
    assert ticket.closed_by_id == actor.id

    frozen = client.patch(
        f"{ADMIN}/tickets/{ticket.id}/",
        {"priority": "high"},
        format="json",
    )
    assert_error(frozen, 409, "support_conflict")

    # Missing ticket and permission boundaries.
    assert (
        client.get(f"{ADMIN}/tickets/{uuid4()}/").status_code == 404
    )
    assert_error(
        client.patch(
            f"{ADMIN}/tickets/{uuid4()}/", {"priority": "low"}, format="json"
        ),
        404,
        "support_not_found",
    )
    viewer = api_client_for(make_support_staff("view_supportticket"))
    assert_list(viewer.get(f"{ADMIN}/tickets/"))
    assert viewer.get(f"{ADMIN}/tickets/{ticket.id}/").status_code == 200
    assert (
        viewer.patch(
            f"{ADMIN}/tickets/{ticket.id}/",
            {"priority": "low"},
            format="json",
        ).status_code
        == 403
    )
    assert (
        api_client_for(make_support_staff())
        .get(f"{ADMIN}/tickets/")
        .status_code
        == 403
    )
    assert (
        api_client_for(customer.user)
        .get(f"{ADMIN}/tickets/")
        .status_code
        == 403
    )

    with pytest.raises(errors.InvalidSupportInput) as exc:
        support_services.update_ticket(
            actor=actor, ticket_id=ticket.id, updates={"subject": "Nope"}
        )
    assert exc.value.field == "subject"
    with pytest.raises(errors.InvalidSupportInput):
        support_services.update_ticket(
            actor=actor, ticket_id=ticket.id, updates=["not", "dict"]
        )
    with pytest.raises(errors.SupportNotFound):
        support_services.update_ticket(
            actor=actor, ticket_id=uuid4(), updates={"priority": "low"}
        )
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.update_ticket(
            actor=customer.user, ticket_id=ticket.id, updates={"priority": "low"}
        )
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.record_staff_ticket_access(
            actor=customer.user, ticket_id=ticket.id
        )


def test_staff_ticket_messages_permissions_internal_notes_and_logs():
    ticket = make_ticket()
    customer = ticket.customer
    actor = all_support_staff()
    client = api_client_for(actor)

    # Customer creates a public message first.
    customer_client = api_client_for(customer.user)
    customer_message = customer_client.post(
        f"{SUPPORT}/tickets/{ticket.id}/messages/",
        {"body": "Customer message"},
        format="json",
    )
    assert customer_message.status_code == 201

    posted = client.post(
        f"{ADMIN}/tickets/{ticket.id}/messages/",
        {"body": "Internal staff note", "is_internal_note": True, "request_id": "staff-msg"},
        format="json",
    )
    assert posted.status_code == 201, posted.content
    staff_message = posted.json()
    assert staff_message["author"] == str(actor.id)
    assert staff_message["is_internal_note"] is True
    assert staff_message["moderation_status"] == "visible"
    assert AuditLog.objects.filter(
        action=constants.ACTION_TICKET_MESSAGE_CREATE,
        entity_id=staff_message["id"],
    ).exists()
    assert DataAccessLog.objects.filter(
        access_type=constants.DATA_ACCESS_TICKET,
        reason="staff_support_ticket_reply",
        actor=actor,
        entity_id=str(ticket.id),
    ).exists()

    # Staff see all messages, including internal notes.
    staff_listing = assert_list(
        client.get(f"{ADMIN}/tickets/{ticket.id}/messages/")
    )
    assert staff_listing["count"] == 2
    assert {row["is_internal_note"] for row in staff_listing["results"]} == {
        True,
        False,
    }
    access = DataAccessLog.objects.get(
        access_type=constants.DATA_ACCESS_TICKET,
        reason="staff_support_ticket_access",
        metadata__view="messages",
        entity_id=str(ticket.id),
    )
    assert access.actor_id == actor.id

    # Customers never see internal notes.
    customer_listing = assert_list(
        customer_client.get(f"{SUPPORT}/tickets/{ticket.id}/messages/")
    )
    assert [row["body"] for row in customer_listing["results"]] == [
        "Customer message"
    ]

    # Permission boundaries for staff message endpoints.
    viewer = api_client_for(make_support_staff("view_ticketmessage"))
    assert_list(viewer.get(f"{ADMIN}/tickets/{ticket.id}/messages/"))
    assert (
        viewer.post(
            f"{ADMIN}/tickets/{ticket.id}/messages/",
            {"body": "Denied"},
            format="json",
        ).status_code
        == 403
    )
    assert (
        api_client_for(make_support_staff("view_supportticket"))
        .get(f"{ADMIN}/tickets/{ticket.id}/messages/")
        .status_code
        == 403
    )
    assert (
        api_client_for(customer.user)
        .get(f"{ADMIN}/tickets/{ticket.id}/messages/")
        .status_code
        == 403
    )
    assert (
        client.get(f"{ADMIN}/tickets/{uuid4()}/messages/").status_code == 404
    )
    with pytest.raises(errors.InvalidSupportInput) as exc:
        support_services.add_ticket_message(
            actor=actor, ticket_id=ticket.id, body="   "
        )
    assert exc.value.field == "body"
    with pytest.raises(errors.InvalidSupportInput) as exc:
        support_services.add_ticket_message(
            actor=actor,
            ticket_id=ticket.id,
            body="Valid body",
            is_internal_note="yes",
        )
    assert exc.value.field == "is_internal_note"
    with pytest.raises(errors.SupportNotFound):
        support_services.add_ticket_message(
            actor=actor, ticket_id=uuid4(), body="Valid"
        )
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.add_ticket_message(
            actor=make_support_staff("view_supportticket"),
            ticket_id=ticket.id,
            body="No permission",
        )


# --- Conversations ----------------------------------------------------------


def test_customer_conversation_lifecycle_scoping_and_messages():
    customer = make_customer()
    other = make_customer()
    client = api_client_for(customer.user)

    created = client.post(
        f"{SUPPORT}/conversations/",
        {"subject": "Synthetic private conversation", "request_id": "conv-req-1"},
        format="json",
    )
    assert created.status_code == 201, created.content
    conversation = created.json()
    assert conversation["conversation_number"].startswith("CNV-")
    assert conversation["status"] == "open"
    assert "customer" not in conversation
    db_conversation = Conversation.objects.get(pk=conversation["id"])
    assert db_conversation.request_id == "conv-req-1"
    participant = ConversationParticipant.objects.get(
        conversation=db_conversation, user=customer.user
    )
    assert participant.participant_type == constants.ParticipantType.CUSTOMER
    assert participant.is_active is True
    assert AuditLog.objects.filter(
        action=constants.ACTION_CONVERSATION_CREATE,
        entity_id=conversation["id"],
    ).exists()
    assert CustomerActivity.objects.filter(
        customer=db_conversation.customer,
        activity_type="support_conversation",
    ).exists()

    listing = assert_list(client.get(f"{SUPPORT}/conversations/"))
    assert [row["id"] for row in listing["results"]] == [conversation["id"]]
    filtered = assert_list(
        client.get(f"{SUPPORT}/conversations/?status=open")
    )
    assert filtered["count"] == 1
    searched = assert_list(
        client.get(f"{SUPPORT}/conversations/?search=private%20conversation")
    )
    assert searched["count"] == 1
    assert (
        client.get(f"{SUPPORT}/conversations/{conversation['id']}/").status_code
        == 200
    )

    posted = client.post(
        f"{SUPPORT}/conversations/{conversation['id']}/messages/",
        {"body": "Synthetic customer message"},
        format="json",
    )
    assert posted.status_code == 201, posted.content
    message = posted.json()
    assert message["is_staff_reply"] is False
    assert message["body"] == "Synthetic customer message"
    messages = assert_list(
        client.get(f"{SUPPORT}/conversations/{conversation['id']}/messages/")
    )
    assert [row["id"] for row in messages["results"]] == [message["id"]]

    # Another customer has no visibility and cannot post.
    other_client = api_client_for(other.user)
    assert other_client.get(f"{SUPPORT}/conversations/").json()["count"] == 0
    assert (
        other_client.get(
            f"{SUPPORT}/conversations/{conversation['id']}/"
        ).status_code
        == 404
    )
    assert (
        other_client.get(
            f"{SUPPORT}/conversations/{conversation['id']}/messages/"
        ).status_code
        == 404
    )
    assert (
        other_client.post(
            f"{SUPPORT}/conversations/{conversation['id']}/messages/",
            {"body": "Intrude"},
            format="json",
        ).status_code
        == 404
    )

    # Validation for conversation creation and message posting.
    invalid_order = client.post(
        f"{SUPPORT}/conversations/",
        {"subject": "Bad order", "order_id": str(uuid4())},
        format="json",
    )
    error = assert_error(invalid_order, 400, "invalid_support_input")
    assert "order_id" in error["details"]
    blank_subject = client.post(
        f"{SUPPORT}/conversations/",
        {"subject": "   "},
        format="json",
    )
    assert blank_subject.status_code == 400
    assert "subject" in blank_subject.json()["error"]["details"]
    with pytest.raises(errors.InvalidSupportInput):
        support_services.add_conversation_message(
            actor=customer.user,
            conversation_id=conversation["id"],
            body="   ",
        )
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.create_conversation(
            actor=make_staff_user(), data={"subject": "No profile"}
        )
    with pytest.raises(errors.SupportNotFound):
        support_services.add_conversation_message(
            actor=customer.user,
            conversation_id=uuid4(),
            body="Valid",
        )
    # Another customer cannot add a message via service either.
    with pytest.raises(errors.SupportNotFound):
        support_services.add_conversation_message(
            actor=other.user,
            conversation_id=conversation["id"],
            body="Intrude via service",
        )

    # Closed conversations reject new messages.
    actor = all_support_staff()
    support_services.update_conversation(
        actor=actor,
        conversation_id=conversation["id"],
        updates={"status": "closed"},
    )
    closed_post = client.post(
        f"{SUPPORT}/conversations/{conversation['id']}/messages/",
        {"body": "Too late"},
        format="json",
    )
    assert_error(closed_post, 409, "support_conflict")


def test_staff_conversation_permissions_updates_messages_and_access_logs():
    customer = make_customer()
    conversation = make_conversation(customer=customer)
    actor = all_support_staff()
    client = api_client_for(actor)

    listing = assert_list(client.get(f"{ADMIN}/conversations/"))
    assert [row["id"] for row in listing["results"]] == [str(conversation.id)]
    filtered = assert_list(
        client.get(
            f"{ADMIN}/conversations/?status=open&customer={customer.id}&assigned_to=unassigned"
        )
    )
    assert filtered["count"] == 1

    detail = client.get(f"{ADMIN}/conversations/{conversation.id}/")
    assert detail.status_code == 200, detail.content
    assert detail.json()["customer"] == str(customer.id)
    access = DataAccessLog.objects.get(
        access_type=constants.DATA_ACCESS_CONVERSATION,
        entity_type="Conversation",
        entity_id=str(conversation.id),
        reason="staff_private_conversation_access",
    )
    assert access.actor_id == actor.id
    assert access.metadata == {"view": "detail"}

    assignee = make_staff_user("conv-assignee")
    patched = client.patch(
        f"{ADMIN}/conversations/{conversation.id}/",
        {
            "status": "in_progress",
            "assigned_to": str(assignee.id),
            "request_id": "conv-update-req",
        },
        format="json",
    )
    assert patched.status_code == 200, patched.content
    assert patched.json()["status"] == "in_progress"
    assert patched.json()["assigned_to"] == str(assignee.id)
    assert AuditLog.objects.filter(
        action=constants.ACTION_CONVERSATION_UPDATE,
        entity_id=str(conversation.id),
    ).count() == 1
    update_access = DataAccessLog.objects.get(
        access_type=constants.DATA_ACCESS_CONVERSATION,
        reason="staff_private_conversation_update",
        entity_id=str(conversation.id),
    )
    assert update_access.actor_id == actor.id

    # No-op update adds no audit or access rows.
    noop = client.patch(
        f"{ADMIN}/conversations/{conversation.id}/",
        {"request_id": "conv-noop"},
        format="json",
    )
    assert noop.status_code == 200
    assert AuditLog.objects.filter(
        action=constants.ACTION_CONVERSATION_UPDATE,
        entity_id=str(conversation.id),
    ).count() == 1
    assert DataAccessLog.objects.filter(
        access_type=constants.DATA_ACCESS_CONVERSATION,
        reason="staff_private_conversation_update",
        entity_id=str(conversation.id),
    ).count() == 1

    # Backward transition rejected, closing freezes conversation.
    backward = client.patch(
        f"{ADMIN}/conversations/{conversation.id}/",
        {"status": "open"},
        format="json",
    )
    assert_error(backward, 409, "support_conflict")
    bad_assignee = client.patch(
        f"{ADMIN}/conversations/{conversation.id}/",
        {"assigned_to": str(customer.user_id)},
        format="json",
    )
    error = assert_error(bad_assignee, 400, "invalid_support_input")
    assert "assigned_to" in error["details"]
    unknown = client.patch(
        f"{ADMIN}/conversations/{conversation.id}/",
        {"subject": "Not allowed"},
        format="json",
    )
    assert unknown.status_code == 400

    # Staff replies create a staff participant once.
    first_reply = client.post(
        f"{ADMIN}/conversations/{conversation.id}/messages/",
        {"body": "First staff reply", "request_id": "reply-1"},
        format="json",
    )
    assert first_reply.status_code == 201, first_reply.content
    reply = first_reply.json()
    assert reply["sender"] == str(actor.id)
    assert reply["moderation_status"] == "visible"
    assert AuditLog.objects.filter(
        action=constants.ACTION_CONVERSATION_MESSAGE_CREATE,
        entity_id=reply["id"],
    ).exists()
    assert DataAccessLog.objects.filter(
        access_type=constants.DATA_ACCESS_CONVERSATION,
        reason="staff_private_conversation_reply",
        actor=actor,
        entity_id=str(conversation.id),
    ).exists()
    second_reply = client.post(
        f"{ADMIN}/conversations/{conversation.id}/messages/",
        {"body": "Second staff reply"},
        format="json",
    )
    assert second_reply.status_code == 201
    assert ConversationParticipant.objects.filter(
        conversation=conversation, user=actor
    ).count() == 1
    assert (
        ConversationParticipant.objects.get(
            conversation=conversation, user=actor
        ).participant_type
        == constants.ParticipantType.STAFF
    )

    staff_messages = assert_list(
        client.get(f"{ADMIN}/conversations/{conversation.id}/messages/")
    )
    assert staff_messages["count"] == 2
    message_access = DataAccessLog.objects.get(
        access_type=constants.DATA_ACCESS_CONVERSATION,
        reason="staff_private_conversation_access",
        entity_id=str(conversation.id),
        metadata__view="messages",
    )
    assert message_access.actor_id == actor.id

    # Customer sees staff replies flagged as staff replies.
    customer_listing = assert_list(
        api_client_for(customer.user).get(
            f"{SUPPORT}/conversations/{conversation.id}/messages/"
        )
    )
    assert [row["is_staff_reply"] for row in customer_listing["results"]] == [
        True,
        True,
    ]

    closed = client.patch(
        f"{ADMIN}/conversations/{conversation.id}/",
        {"status": "closed"},
        format="json",
    )
    assert closed.status_code == 200
    assert closed.json()["closed_at"] is not None
    assert closed.json()["closed_by"] == str(actor.id)
    frozen_patch = client.patch(
        f"{ADMIN}/conversations/{conversation.id}/",
        {"assigned_to": None},
        format="json",
    )
    assert_error(frozen_patch, 409, "support_conflict")
    frozen_message = client.post(
        f"{ADMIN}/conversations/{conversation.id}/messages/",
        {"body": "Closed"},
        format="json",
    )
    assert_error(frozen_message, 409, "support_conflict")

    # Conversation staff permissions require BOTH view and private access.
    view_only = api_client_for(make_support_staff("view_conversation"))
    assert view_only.get(f"{ADMIN}/conversations/").status_code == 403
    assert (
        view_only.get(
            f"{ADMIN}/conversations/{conversation.id}/"
        ).status_code
        == 403
    )
    both_no_change = api_client_for(
        _staff_with_both_conversation_perms()
    )
    assert_list(both_no_change.get(f"{ADMIN}/conversations/"))
    assert (
        both_no_change.get(
            f"{ADMIN}/conversations/{conversation.id}/"
        ).status_code
        == 200
    )
    assert (
        both_no_change.patch(
            f"{ADMIN}/conversations/{conversation.id}/",
            {"assigned_to": None},
            format="json",
        ).status_code
        == 403
    )
    assert_list(
        both_no_change.get(
            f"{ADMIN}/conversations/{conversation.id}/messages/"
        )
    )
    assert (
        both_no_change.post(
            f"{ADMIN}/conversations/{conversation.id}/messages/",
            {"body": "Denied"},
            format="json",
        ).status_code
        == 403
    )
    with_add_only = api_client_for(
        make_support_staff(
            "view_conversation",
            "access_private_conversation",
            "add_conversationmessage",
        )
    )
    # Closed conversation rejected at service level (permission accepted).
    assert_error(
        with_add_only.post(
            f"{ADMIN}/conversations/{conversation.id}/messages/",
            {"body": "Too late"},
            format="json",
        ),
        409,
        "support_conflict",
    )
    full = api_client_for(
        _staff_with_both_conversation_perms(
            "change_conversation", "add_conversationmessage"
        )
    )
    assert_list(full.get(f"{ADMIN}/conversations/"))

    assert_error(
        client.patch(
            f"{ADMIN}/conversations/{uuid4()}/",
            {"assigned_to": None},
            format="json",
        ),
        404,
        "support_not_found",
    )
    assert client.get(f"{ADMIN}/conversations/{uuid4()}/").status_code == 404
    assert (
        client.get(
            f"{ADMIN}/conversations/{uuid4()}/messages/"
        ).status_code
        == 404
    )

    with pytest.raises(errors.SupportPermissionDenied):
        support_services.update_conversation(
            actor=make_support_staff("view_conversation"),
            conversation_id=conversation.id,
            updates={},
        )
    with pytest.raises(errors.InvalidSupportInput):
        support_services.update_conversation(
            actor=actor, conversation_id=conversation.id, updates=["bad"]
        )
    with pytest.raises(errors.SupportNotFound):
        support_services.update_conversation(
            actor=actor, conversation_id=uuid4(), updates={}
        )
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.add_conversation_message(
            actor=make_support_staff("view_conversation"),
            conversation_id=conversation.id,
            body="No private access",
        )
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.record_staff_conversation_access(
            actor=customer.user, conversation_id=conversation.id
        )


# --- Attachments ------------------------------------------------------------


def test_attachment_upload_download_formats_permissions_and_missing_file(
    settings, monkeypatch
):
    ticket = make_ticket()
    customer = ticket.customer
    customer_client = api_client_for(customer.user)
    message_response = customer_client.post(
        f"{SUPPORT}/tickets/{ticket.id}/messages/",
        {"body": "Message with attachment"},
        format="json",
    )
    assert message_response.status_code == 201
    message_id = message_response.json()["id"]

    upload = customer_client.post(
        f"{SUPPORT}/messages/{message_id}/attachments/",
        {"file": _pdf_upload(), "request_id": "att-req-1"},
        format="multipart",
    )
    assert upload.status_code == 201, upload.content
    attachment = upload.json()
    assert attachment["original_filename"] == "synthetic.pdf"
    assert attachment["detected_format"] == "pdf"
    assert attachment["size_bytes"] == len(b"%PDF-1.4 synthetic")
    assert "storage_key" not in attachment
    row = TicketAttachment.objects.get(pk=attachment["id"])
    assert row.request_id == "att-req-1"
    assert row.storage_key.startswith(f"support/attachments/{message_id}/")
    assert row.storage_key.endswith(".pdf")
    assert row.uploaded_by_id == customer.user_id
    assert storage_key_exists(row.storage_key)
    audit = AuditLog.objects.get(
        action=constants.ACTION_ATTACHMENT_CREATE, entity_id=attachment["id"]
    )
    assert audit.request_id == "att-req-1"
    # Customer uploads are not staff data-access events.
    assert not DataAccessLog.objects.filter(
        entity_type="TicketAttachment",
        entity_id=attachment["id"],
    ).exists()

    # Customer uploads sanitize leading dots in filenames.
    path_upload = customer_client.post(
        f"{SUPPORT}/messages/{message_id}/attachments/",
        {"file": _pdf_upload(name="..report.pdf")},
        format="multipart",
    )
    assert path_upload.status_code == 201, path_upload.content
    assert path_upload.json()["original_filename"] == "report.pdf"

    # Owner downloads with strict headers.
    download = customer_client.get(
        f"{SUPPORT}/attachments/{attachment['id']}/download/"
    )
    assert download.status_code == 200
    assert b"".join(download.streaming_content) == b"%PDF-1.4 synthetic"
    assert download["X-Content-Type-Options"] == "nosniff"
    assert download["Cache-Control"] == "no-store"
    assert "synthetic.pdf" in download["Content-Disposition"]
    for closer in download._resource_closers:
        closer()
    download._resource_closers.clear()

    # Another customer cannot download.
    other_client = api_client_for(make_customer().user)
    assert_error(
        other_client.get(f"{SUPPORT}/attachments/{attachment['id']}/download/"),
        404,
        "support_not_found",
    )

    # Staff download requires view_ticketattachment and logs data access.
    staff = all_support_staff()
    staff_client = api_client_for(staff)
    staff_download = staff_client.get(
        f"{SUPPORT}/attachments/{attachment['id']}/download/"
    )
    assert staff_download.status_code == 200
    assert b"".join(staff_download.streaming_content) == b"%PDF-1.4 synthetic"
    for closer in staff_download._resource_closers:
        closer()
    staff_download._resource_closers.clear()
    access = DataAccessLog.objects.get(
        access_type=constants.DATA_ACCESS_ATTACHMENT_DOWNLOAD,
        entity_type="TicketAttachment",
        entity_id=str(attachment["id"]),
    )
    assert access.actor_id == staff.id
    assert access.metadata["message_id"] == str(message_id)
    assert access.metadata["detected_format"] == "pdf"

    viewer_client = api_client_for(
        make_support_staff("view_ticketattachment")
    )
    viewer_download = viewer_client.get(
        f"{SUPPORT}/attachments/{attachment['id']}/download/"
    )
    assert viewer_download.status_code == 200
    for closer in viewer_download._resource_closers:
        closer()
    viewer_download._resource_closers.clear()
    assert (
        api_client_for(make_support_staff())
        .get(f"{SUPPORT}/attachments/{attachment['id']}/download/")
        .status_code
        == 403
    )

    # Invalid formats, empty files and size limits fail closed.
    def _upload(client, name, data):
        return client.post(
            f"{SUPPORT}/messages/{message_id}/attachments/",
            {"file": SimpleUploadedFile(name, data, content_type="application/octet-stream")},
            format="multipart",
        )

    bad_format = _upload(customer_client, "text.pdf", b"plain text content")
    assert_error(bad_format, 400, "invalid_support_attachment")
    empty = _upload(customer_client, "empty.pdf", b"")
    assert empty.status_code == 400
    assert "file" in empty.json()["error"]["details"]
    wrong_magic = _upload(customer_client, "fake.pdf", b"\xff\xd8\xff\xe0jpegdata")
    # JPEG magic is allowed if configured; ensure detected format matches content.
    if wrong_magic.status_code == 201:
        assert wrong_magic.json()["detected_format"] == "jpeg"
    else:
        assert_error(wrong_magic, 400, "invalid_support_attachment")

    settings.SUPPORT_ATTACHMENT_MAX_BYTES = 8
    oversized = _upload(customer_client, "big.pdf", b"%PDF-1.4 synthetic")
    assert_error(oversized, 400, "invalid_support_attachment")
    settings.SUPPORT_ATTACHMENT_MAX_BYTES = 1024 * 1024

    # PNG magic detection.
    png = _upload(
        customer_client,
        "image.png",
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 16,
    )
    assert png.status_code == 201, png.content
    assert png.json()["detected_format"] == "png"

    # Staff uploads require add_ticketattachment and are access-logged.
    staff_message = support_services.add_ticket_message(
        actor=staff, ticket_id=ticket.id, body="Staff reply"
    )
    staff_no_perm = api_client_for(make_support_staff("view_ticketattachment"))
    assert (
        staff_no_perm.post(
            f"{SUPPORT}/messages/{staff_message.id}/attachments/",
            {"file": _pdf_upload()},
            format="multipart",
        ).status_code
        == 403
    )
    staff_upload = staff_client.post(
        f"{SUPPORT}/messages/{staff_message.id}/attachments/",
        {"file": _pdf_upload()},
        format="multipart",
    )
    assert staff_upload.status_code == 201, staff_upload.content
    assert DataAccessLog.objects.filter(
        access_type=constants.DATA_ACCESS_TICKET,
        reason="staff_support_attachment_upload",
        entity_id=str(ticket.id),
    ).exists()

    # Customers may only attach to their own visible non-internal messages.
    customer_to_staff_message = customer_client.post(
        f"{SUPPORT}/messages/{staff_message.id}/attachments/",
        {"file": _pdf_upload()},
        format="multipart",
    )
    assert_error(
        customer_to_staff_message, 403, "support_permission_denied"
    )
    other_message = customer_client.post(
        f"{SUPPORT}/tickets/{ticket.id}/messages/",
        {"body": "Second customer message"},
        format="json",
    )
    assert other_message.status_code == 201
    other_customer = api_client_for(make_customer().user)
    assert_error(
        other_customer.post(
            f"{SUPPORT}/messages/{other_message.json()['id']}/attachments/",
            {"file": _pdf_upload()},
            format="multipart",
        ),
        404,
        "support_not_found",
    )
    internal_message = support_services.add_ticket_message(
        actor=staff,
        ticket_id=ticket.id,
        body="Internal note",
        is_internal_note=True,
    )
    assert_error(
        customer_client.post(
            f"{SUPPORT}/messages/{internal_message.id}/attachments/",
            {"file": _pdf_upload()},
            format="multipart",
        ),
        404,
        "support_not_found",
    )

    # Moderated messages reject new attachments.
    support_services.moderate_content(
        actor=staff,
        target_type="ticket_message",
        target_id=message_id,
        action="hidden",
        reason="Synthetic moderation",
    )
    assert_error(
        customer_client.post(
            f"{SUPPORT}/messages/{message_id}/attachments/",
            {"file": _pdf_upload()},
            format="multipart",
        ),
        404,
        "support_not_found",
    )
    assert_error(
        staff_client.post(
            f"{SUPPORT}/messages/{message_id}/attachments/",
            {"file": _pdf_upload()},
            format="multipart",
        ),
        409,
        "support_conflict",
    )

    # Missing file on disk produces an integrity failure on download.
    missing_row = TicketAttachment.objects.create(
        message=staff_message,
        uploaded_by=staff,
        original_filename="missing.pdf",
        storage_key=f"support/attachments/{staff_message.id}/{uuid4().hex}.pdf",
        detected_format="pdf",
        size_bytes=10,
        checksum_sha256="a" * 64,
    )
    error = assert_error(
        staff_client.get(f"{SUPPORT}/attachments/{missing_row.id}/download/"),
        409,
        "support_integrity_error",
    )
    assert "Traceback" not in str(error)
    assert (
        staff_client.get(f"{SUPPORT}/attachments/{uuid4()}/download/").status_code
        == 404
    )

    # Audit failure after storage write triggers stored-file cleanup.
    original_save = support_services.save_bytes
    saved_keys = []

    def _recording_save(key, data):
        saved_keys.append(key)
        return original_save(key, data)

    def _explode(**kwargs):
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(support_services, "save_bytes", _recording_save)
    monkeypatch.setattr(support_services, "record_audit", _explode)
    with pytest.raises(RuntimeError):
        support_services.add_ticket_attachment(
            actor=customer.user,
            message_id=other_message.json()["id"],
            uploaded_file=_pdf_upload(),
        )
    assert saved_keys
    assert not storage_key_exists(saved_keys[0])
    assert not TicketAttachment.objects.filter(
        original_filename="synthetic.pdf",
        message_id=other_message.json()["id"],
    ).exists()
    monkeypatch.setattr(support_services, "save_bytes", original_save)


def test_attachment_service_validation_and_missing_actor_errors(monkeypatch):
    ticket = make_ticket()
    staff = all_support_staff()
    message = support_services.add_ticket_message(
        actor=ticket.created_by, ticket_id=ticket.id, body="Message"
    )
    with pytest.raises(errors.InvalidSupportAttachment):
        support_services.add_ticket_attachment(
            actor=ticket.created_by,
            message_id=message.id,
            uploaded_file=None,
        )

    class _BrokenUpload:
        size = 4

        def read(self, *args, **kwargs):
            raise OSError("synthetic read error")

    with pytest.raises(errors.InvalidSupportAttachment):
        support_services.add_ticket_attachment(
            actor=ticket.created_by,
            message_id=message.id,
            uploaded_file=_BrokenUpload(),
        )

    class _NonBytesUpload:
        size = 4

        def read(self, *args, **kwargs):
            return "not-bytes"

    with pytest.raises(errors.InvalidSupportAttachment):
        support_services.add_ticket_attachment(
            actor=ticket.created_by,
            message_id=message.id,
            uploaded_file=_NonBytesUpload(),
        )

    with pytest.raises(errors.SupportNotFound):
        support_services.add_ticket_attachment(
            actor=staff,
            message_id=uuid4(),
            uploaded_file=_pdf_upload(),
        )
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.add_ticket_attachment(
            actor=make_support_staff("view_supportticket"),
            message_id=message.id,
            uploaded_file=_pdf_upload(),
        )
    with pytest.raises(errors.SupportNotFound):
        support_services.download_ticket_attachment(
            actor=staff, attachment_id=uuid4()
        )
    # A customer may not attach files to a staff reply on their own ticket.
    staff_message = support_services.add_ticket_message(
        actor=staff, ticket_id=ticket.id, body="Staff authored message"
    )
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.add_ticket_attachment(
            actor=ticket.customer.user,
            message_id=staff_message.id,
            uploaded_file=_pdf_upload(),
        )

    # Staff attaching to a closed ticket is rejected.
    support_services.update_ticket(
        actor=staff, ticket_id=ticket.id, updates={"status": "closed"}
    )
    with pytest.raises(errors.SupportConflict):
        support_services.add_ticket_attachment(
            actor=staff,
            message_id=message.id,
            uploaded_file=_pdf_upload(),
        )
    assert ticket.messages.count() == 2


# --- Moderation -------------------------------------------------------------


def test_moderation_report_scoping_and_permissions():
    customer = make_customer()
    other = make_customer()
    actor = all_support_staff()
    ticket = make_ticket(customer=customer)
    other_ticket = make_ticket(customer=other)
    message = support_services.add_ticket_message(
        actor=customer.user, ticket_id=ticket.id, body="Visible customer message"
    )
    other_message = support_services.add_ticket_message(
        actor=other.user, ticket_id=other_ticket.id, body="Other message"
    )
    internal_message = support_services.add_ticket_message(
        actor=actor,
        ticket_id=ticket.id,
        body="Internal note",
        is_internal_note=True,
    )
    conversation = make_conversation(customer=customer)
    conv_message = support_services.add_conversation_message(
        actor=customer.user,
        conversation_id=conversation.id,
        body="Visible conversation message",
    )
    other_conversation = make_conversation(customer=other)
    other_conv_message = support_services.add_conversation_message(
        actor=other.user,
        conversation_id=other_conversation.id,
        body="Other conversation message",
    )
    client = api_client_for(customer.user)

    reported = client.post(
        f"{SUPPORT}/moderation/reports/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "reason": "Synthetic report",
            "request_id": "report-req-1",
        },
        format="json",
    )
    assert reported.status_code == 201, reported.content
    event = reported.json()
    assert event["action"] == "reported"
    assert event["target_type"] == "ticket_message"
    assert event["target_id"] == str(message.id)
    assert event["reporter"] == str(customer.user_id)
    assert event["moderator"] is None
    assert event["metadata"] == {
        "ticket_id": str(ticket.id),
        "message_id": str(message.id),
    }
    audit = AuditLog.objects.get(
        action=constants.ACTION_MODERATION_REPORT, entity_id=event["id"]
    )
    assert audit.request_id == "report-req-1"
    assert audit.reason == "Synthetic report"

    conv_report = client.post(
        f"{SUPPORT}/moderation/reports/",
        {
            "target_type": "conversation_message",
            "target_id": str(conv_message.id),
            "reason": "Synthetic conversation report",
        },
        format="json",
    )
    assert conv_report.status_code == 201, conv_report.content
    assert conv_report.json()["metadata"] == {
        "conversation_id": str(conversation.id),
        "message_id": str(conv_message.id),
    }

    # Isolation and internal-note protections.
    for target_type, target_id in (
        ("ticket_message", other_message.id),
        ("ticket_message", internal_message.id),
        ("conversation_message", other_conv_message.id),
    ):
        response = client.post(
            f"{SUPPORT}/moderation/reports/",
            {
                "target_type": target_type,
                "target_id": str(target_id),
                "reason": "Not mine",
            },
            format="json",
        )
        assert_error(response, 404, "support_not_found")

    # Staff reporting uses staff permissions and can report visible content.
    staff_report = api_client_for(actor).post(
        f"{SUPPORT}/moderation/reports/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "reason": "Staff report",
        },
        format="json",
    )
    assert staff_report.status_code == 201, staff_report.content
    assert staff_report.json()["reporter"] == str(actor.id)
    no_perm_staff = api_client_for(make_support_staff())
    assert (
        no_perm_staff.post(
            f"{SUPPORT}/moderation/reports/",
            {
                "target_type": "ticket_message",
                "target_id": str(message.id),
                "reason": "Denied",
            },
            format="json",
        ).status_code
        == 403
    )
    view_only = api_client_for(make_support_staff("view_supportticket"))
    assert (
        view_only.post(
            f"{SUPPORT}/moderation/reports/",
            {
                "target_type": "conversation_message",
                "target_id": str(conv_message.id),
                "reason": "Needs private access",
            },
            format="json",
        ).status_code
        == 403
    )

    # Validation and missing target.
    assert (
        client.post(
            f"{SUPPORT}/moderation/reports/",
            {
                "target_type": "unknown",
                "target_id": str(message.id),
                "reason": "Bad type",
            },
            format="json",
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"{SUPPORT}/moderation/reports/",
            {
                "target_type": "ticket_message",
                "target_id": "not-a-uuid",
                "reason": "Bad id",
            },
            format="json",
        ).status_code
        == 400
    )
    blank_reason = client.post(
        f"{SUPPORT}/moderation/reports/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "reason": "   ",
        },
        format="json",
    )
    assert blank_reason.status_code == 400
    assert "reason" in blank_reason.json()["error"]["details"]
    missing_target = client.post(
        f"{SUPPORT}/moderation/reports/",
        {
            "target_type": "ticket_message",
            "target_id": str(uuid4()),
            "reason": "Missing",
        },
        format="json",
    )
    assert_error(missing_target, 404, "support_not_found")

    # Hidden targets cannot be reported again.
    support_services.moderate_content(
        actor=actor,
        target_type="ticket_message",
        target_id=message.id,
        action="hidden",
        reason="Hide for test",
    )
    hidden_report = client.post(
        f"{SUPPORT}/moderation/reports/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "reason": "Hidden already",
        },
        format="json",
    )
    assert_error(hidden_report, 404, "support_not_found")

    with pytest.raises(errors.InvalidSupportInput) as exc:
        support_services.report_content(
            actor=customer.user,
            target_type="ticket_message",
            target_id="not-a-uuid",
            reason="Synthetic",
        )
    assert exc.value.field == "target_id"
    with pytest.raises(errors.InvalidSupportInput) as exc:
        support_services.report_content(
            actor=customer.user,
            target_type="bad_type",
            target_id=message.id,
            reason="Synthetic",
        )
    assert exc.value.field == "target_type"
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.report_content(
            actor=make_staff_user(),
            target_type="ticket_message",
            target_id=other_message.id,
            reason="Staff no profile",
        )


def test_moderation_actions_state_machine_listing_and_visibility():
    actor = all_support_staff()
    customer = make_customer()
    ticket = make_ticket(customer=customer)
    message = support_services.add_ticket_message(
        actor=customer.user, ticket_id=ticket.id, body="Visible ticket message"
    )
    conversation = make_conversation(customer=customer)
    conv_message = support_services.add_conversation_message(
        actor=customer.user,
        conversation_id=conversation.id,
        body="Visible conversation message",
    )
    client = api_client_for(actor)

    hidden = client.post(
        f"{ADMIN}/moderation/actions/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "action": "hidden",
            "reason": "Synthetic hide",
            "request_id": "mod-req-1",
        },
        format="json",
    )
    assert hidden.status_code == 201, hidden.content
    hidden_event = hidden.json()
    assert hidden_event["action"] == "hidden"
    assert hidden_event["moderator"] == str(actor.id)
    assert hidden_event["reporter"] is None
    assert hidden_event["metadata"]["previous_status"] == "visible"
    assert hidden_event["metadata"]["new_status"] == "hidden"
    assert hidden_event["metadata"]["ticket_id"] == str(ticket.id)
    message.refresh_from_db()
    assert message.moderation_status == "hidden"
    assert AuditLog.objects.filter(
        action=constants.ACTION_MODERATION_ACTION, entity_id=hidden_event["id"]
    ).exists()

    # Hidden ticket messages disappear from customer views and downloads.
    customer_client = api_client_for(customer.user)
    customer_listing = assert_list(
        customer_client.get(f"{SUPPORT}/tickets/{ticket.id}/messages/")
    )
    assert customer_listing["count"] == 0
    staff_listing = assert_list(
        client.get(f"{ADMIN}/tickets/{ticket.id}/messages/")
    )
    assert staff_listing["count"] == 1

    # Hiding hidden content, restoring, removing, and dismissing transitions.
    duplicate_hide = client.post(
        f"{ADMIN}/moderation/actions/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "action": "hidden",
            "reason": "Already hidden",
        },
        format="json",
    )
    assert_error(duplicate_hide, 409, "support_conflict")
    dismissed_hidden = client.post(
        f"{ADMIN}/moderation/actions/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "action": "dismissed",
            "reason": "Not visible",
        },
        format="json",
    )
    assert_error(dismissed_hidden, 409, "support_conflict")
    restored = client.post(
        f"{ADMIN}/moderation/actions/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "action": "restored",
            "reason": "Restore it",
        },
        format="json",
    )
    assert restored.status_code == 201
    assert restored.json()["metadata"]["new_status"] == "visible"
    message.refresh_from_db()
    assert message.moderation_status == "visible"
    restored_again = client.post(
        f"{ADMIN}/moderation/actions/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "action": "restored",
            "reason": "Already visible",
        },
        format="json",
    )
    assert_error(restored_again, 409, "support_conflict")
    dismissed = client.post(
        f"{ADMIN}/moderation/actions/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "action": "dismissed",
            "reason": "No issue",
        },
        format="json",
    )
    assert dismissed.status_code == 201
    assert dismissed.json()["metadata"]["previous_status"] == "visible"
    assert dismissed.json()["metadata"]["new_status"] == "visible"
    removed = client.post(
        f"{ADMIN}/moderation/actions/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "action": "removed",
            "reason": "Remove permanently",
        },
        format="json",
    )
    assert removed.status_code == 201
    message.refresh_from_db()
    assert message.moderation_status == "removed"
    removed_again = client.post(
        f"{ADMIN}/moderation/actions/",
        {
            "target_type": "ticket_message",
            "target_id": str(message.id),
            "action": "removed",
            "reason": "Already removed",
        },
        format="json",
    )
    assert_error(removed_again, 409, "support_conflict")

    # Conversation message moderation hides it from customers.
    conv_hidden = client.post(
        f"{ADMIN}/moderation/actions/",
        {
            "target_type": "conversation_message",
            "target_id": str(conv_message.id),
            "action": "hidden",
            "reason": "Hide conversation message",
        },
        format="json",
    )
    assert conv_hidden.status_code == 201, conv_hidden.content
    assert conv_hidden.json()["metadata"]["conversation_id"] == str(conversation.id)
    conv_message.refresh_from_db()
    assert conv_message.moderation_status == "hidden"
    conv_customer_listing = assert_list(
        customer_client.get(
            f"{SUPPORT}/conversations/{conversation.id}/messages/"
        )
    )
    assert conv_customer_listing["count"] == 0
    conv_staff_listing = assert_list(
        client.get(f"{ADMIN}/conversations/{conversation.id}/messages/")
    )
    assert conv_staff_listing["count"] == 1

    # Moderation event listing filters and permissions.
    listing = assert_list(client.get(f"{ADMIN}/moderation/"))
    assert listing["count"] == 5
    by_action = assert_list(client.get(f"{ADMIN}/moderation/?action=hidden"))
    assert by_action["count"] == 2
    by_target_type = assert_list(
        client.get(f"{ADMIN}/moderation/?target_type=conversation_message")
    )
    assert by_target_type["count"] == 1
    by_target_id = assert_list(
        client.get(f"{ADMIN}/moderation/?target_id={message.id}")
    )
    assert by_target_id["count"] == 4

    moderator = make_support_staff("moderate_content")
    mod_client = api_client_for(moderator)
    assert_list(mod_client.get(f"{ADMIN}/moderation/"))
    assert (
        mod_client.post(
            f"{ADMIN}/moderation/actions/",
            {
                "target_type": "ticket_message",
                "target_id": str(message.id),
                "action": "restored",
                "reason": "Moderator restore",
            },
            format="json",
        ).status_code
        == 201
    )
    assert (
        api_client_for(make_support_staff("view_supportticket"))
        .get(f"{ADMIN}/moderation/")
        .status_code
        == 403
    )
    assert (
        api_client_for(make_support_staff())
        .post(
            f"{ADMIN}/moderation/actions/",
            {
                "target_type": "ticket_message",
                "target_id": str(message.id),
                "action": "hidden",
                "reason": "Denied",
            },
            format="json",
        ).status_code
        == 403
    )
    assert (
        api_client_for(customer.user)
        .get(f"{ADMIN}/moderation/")
        .status_code
        == 403
    )
    assert (
        client.post(
            f"{ADMIN}/moderation/actions/",
            {
                "target_type": "ticket_message",
                "target_id": str(uuid4()),
                "action": "hidden",
                "reason": "Missing target",
            },
            format="json",
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"{ADMIN}/moderation/actions/",
            {
                "target_type": "ticket_message",
                "target_id": str(message.id),
                "action": "reported",
                "reason": "Invalid action",
            },
            format="json",
        ).status_code
        == 400
    )

    with pytest.raises(errors.InvalidSupportInput) as exc:
        support_services.moderate_content(
            actor=actor,
            target_type="ticket_message",
            target_id="not-a-uuid",
            action="hidden",
            reason="Bad target",
        )
    assert exc.value.field == "target_id"
    with pytest.raises(errors.InvalidSupportInput) as exc:
        support_services.moderate_content(
            actor=actor,
            target_type="ticket_message",
            target_id=message.id,
            action="invalid",
            reason="Bad action",
        )
    assert exc.value.field == "action"
    with pytest.raises(errors.SupportNotFound):
        support_services.moderate_content(
            actor=actor,
            target_type="ticket_message",
            target_id=uuid4(),
            action="hidden",
            reason="Missing",
        )
    with pytest.raises(errors.SupportNotFound):
        support_services.moderate_content(
            actor=actor,
            target_type="conversation_message",
            target_id=uuid4(),
            action="hidden",
            reason="Missing",
        )
    with pytest.raises(errors.SupportPermissionDenied):
        support_services.moderate_content(
            actor=customer.user,
            target_type="ticket_message",
            target_id=message.id,
            action="hidden",
            reason="No permission",
        )
