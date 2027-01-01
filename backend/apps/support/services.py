"""Transactional support ticket, conversation, attachment and moderation services."""

from __future__ import annotations

import hashlib
import logging
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record_audit, record_data_access
from apps.common.domain import clean_request_id, clean_text, require_active_actor
from apps.customers.services import record_customer_activity
from apps.files.storage import (
    detect_format,
    format_extension,
    open_stored_file,
    remove_storage_key,
    sanitize_original_filename,
    save_bytes,
    storage_key_exists,
)
from apps.orders.models import Order
from apps.support import constants
from apps.support.errors import (
    InvalidSupportAttachment,
    InvalidSupportInput,
    SupportConflict,
    SupportIntegrityError,
    SupportNotFound,
    SupportPermissionDenied,
)
from apps.support.models import (
    Conversation,
    ConversationMessage,
    ConversationParticipant,
    ModerationEvent,
    SupportTicket,
    TicketAttachment,
    TicketMessage,
)

logger = logging.getLogger("chapino.support")

PERMS = constants.SUPPORT_PERMISSIONS


def _require_actor(actor):
    return require_active_actor(actor, SupportPermissionDenied)


def _is_staff(actor) -> bool:
    return bool(getattr(actor, "is_staff", False))


def _require_staff(actor, permission: str):
    _require_actor(actor)
    if not getattr(actor, "is_staff", False) or not actor.has_perm(permission):
        raise SupportPermissionDenied(
            "You do not have permission for this support operation."
        )
    return actor


def _require_staff_any(actor, permissions):
    _require_actor(actor)
    if not getattr(actor, "is_staff", False) or not all(
        actor.has_perm(permission) for permission in permissions
    ):
        raise SupportPermissionDenied(
            "You do not have permission for this support operation."
        )
    return actor


def _customer_for(actor):
    customer = getattr(actor, "customer_profile", None)
    if customer is None:
        raise SupportPermissionDenied(
            "A customer profile is required for this support operation."
        )
    return customer


def _validate_choice(value, allowed, field: str) -> str:
    if value not in allowed:
        raise InvalidSupportInput(f"{field} is invalid.", field=field)
    return value


def _validate_order(customer, order_id):
    if order_id in (None, ""):
        return None
    try:
        order = Order.objects.filter(pk=order_id).first()
    except (ValueError, TypeError):
        order = None
    if order is None or order.customer_id != customer.id:
        raise InvalidSupportInput(
            "order_id does not reference one of your orders.", field="order_id"
        )
    return order


def _active_staff_user(user_id):
    if user_id in (None, ""):
        return None
    User = get_user_model()
    try:
        user = User.objects.filter(
            pk=user_id, is_staff=True, is_active=True
        ).first()
    except (ValueError, TypeError):
        user = None
    if user is None:
        raise InvalidSupportInput(
            "assigned_to must reference an active staff user.",
            field="assigned_to",
        )
    return user


def _next_number(model, field: str, prefix: str) -> str:
    for _attempt in range(constants.NUMBER_MAX_ATTEMPTS):
        value = f"{prefix}{uuid.uuid4().hex.upper()}"
        if not model.objects.filter(**{field: value}).exists():
            return value
    raise SupportIntegrityError("Could not allocate a unique reference number.")


def _ticket_snapshot(ticket: SupportTicket) -> dict:
    return {
        "ticket_number": ticket.ticket_number,
        "customer_id": str(ticket.customer_id),
        "order_id": str(ticket.order_id) if ticket.order_id else None,
        "category": ticket.category,
        "priority": ticket.priority,
        "status": ticket.status,
        "subject": ticket.subject,
        "assigned_to_id": (
            str(ticket.assigned_to_id) if ticket.assigned_to_id else None
        ),
        "resolution_summary": ticket.resolution_summary,
        "closed_at": ticket.closed_at.isoformat() if ticket.closed_at else None,
        "closed_by_id": str(ticket.closed_by_id) if ticket.closed_by_id else None,
    }


def _conversation_snapshot(conversation: Conversation) -> dict:
    return {
        "conversation_number": conversation.conversation_number,
        "customer_id": str(conversation.customer_id),
        "order_id": (
            str(conversation.order_id) if conversation.order_id else None
        ),
        "subject": conversation.subject,
        "status": conversation.status,
        "assigned_to_id": (
            str(conversation.assigned_to_id)
            if conversation.assigned_to_id
            else None
        ),
        "closed_at": (
            conversation.closed_at.isoformat()
            if conversation.closed_at
            else None
        ),
    }


def _record_ticket_activity(ticket, *, actor, summary, request_id):
    try:
        record_customer_activity(
            customer=ticket.customer,
            activity_type="support_ticket",
            summary=summary,
            actor=actor,
            metadata={
                "ticket_id": str(ticket.id),
                "ticket_number": ticket.ticket_number,
                "status": ticket.status,
            },
            request_id=request_id,
        )
    except Exception:  # noqa: BLE001 - CRM history is best-effort
        logger.warning(
            "support.activity_record_failed",
            extra={
                "event": "support.activity_record_failed",
                "ticket_id": str(ticket.id),
            },
        )


def _record_conversation_activity(conversation, *, actor, request_id):
    try:
        record_customer_activity(
            customer=conversation.customer,
            activity_type="support_conversation",
            summary=f"Support conversation {conversation.conversation_number} created",
            actor=actor,
            metadata={
                "conversation_id": str(conversation.id),
                "conversation_number": conversation.conversation_number,
            },
            request_id=request_id,
        )
    except Exception:  # noqa: BLE001 - CRM history is best-effort
        logger.warning(
            "support.activity_record_failed",
            extra={
                "event": "support.activity_record_failed",
                "conversation_id": str(conversation.id),
            },
        )


# --- Tickets -----------------------------------------------------------------


def create_ticket(*, actor, data: dict, request_id: str = ""):
    actor = _require_actor(actor)
    customer = _customer_for(actor)
    request_id = clean_request_id(request_id, InvalidSupportInput)
    if not isinstance(data, dict):
        raise InvalidSupportInput("Support ticket payload must be an object.")
    subject = clean_text(
        data.get("subject"),
        "subject",
        max_length=constants.MAX_SUBJECT_LENGTH,
        error_cls=InvalidSupportInput,
    )
    description = clean_text(
        data.get("description"),
        "description",
        max_length=constants.MAX_DESCRIPTION_LENGTH,
        error_cls=InvalidSupportInput,
    )
    category = _validate_choice(
        data.get("category") or constants.TicketCategory.GENERAL,
        constants.CATEGORY_VALUES,
        "category",
    )
    priority = _validate_choice(
        data.get("priority") or constants.TicketPriority.NORMAL,
        constants.PRIORITY_VALUES,
        "priority",
    )
    order = _validate_order(customer, data.get("order_id"))

    with transaction.atomic():
        ticket = SupportTicket.objects.create(
            ticket_number=_next_number(
                SupportTicket, "ticket_number", constants.TICKET_NUMBER_PREFIX
            ),
            customer=customer,
            order=order,
            created_by=actor,
            category=category,
            priority=priority,
            status=constants.TicketStatus.OPEN,
            subject=subject,
            description=description,
            request_id=request_id,
        )
        record_audit(
            action=constants.ACTION_TICKET_CREATE,
            entity_type="SupportTicket",
            entity_id=str(ticket.id),
            actor=actor,
            request_id=request_id,
            before={},
            after=_ticket_snapshot(ticket),
        )
        _record_ticket_activity(
            ticket,
            actor=actor,
            summary=f"Support ticket {ticket.ticket_number} created",
            request_id=request_id,
        )
        from apps.notifications.services import safe_dispatch_event

        safe_dispatch_event(
            recipient=actor,
            event_type="support_request",
            context={
                "ticket_number": ticket.ticket_number,
                "subject": ticket.subject,
            },
            idempotency_key=f"support-ticket-created:{ticket.id}",
            customer=customer,
            source_type="SupportTicket",
            source_id=str(ticket.id),
            request_id=request_id,
            actor=actor,
        )
        return ticket


def update_ticket(*, actor, ticket_id, updates: dict, request_id: str = ""):
    _require_staff(actor, PERMS["change_ticket"])
    request_id = clean_request_id(request_id, InvalidSupportInput)
    if not isinstance(updates, dict):
        raise InvalidSupportInput("Ticket update payload must be an object.")
    allowed = {
        "status",
        "priority",
        "category",
        "assigned_to",
        "resolution_summary",
    }
    unknown = sorted(set(updates) - allowed)
    if unknown:
        raise InvalidSupportInput(
            f"Unsupported ticket fields: {', '.join(unknown)}.",
            field=unknown[0],
        )

    with transaction.atomic():
        try:
            ticket = (
                SupportTicket.objects.select_for_update()
                .select_related("customer")
                .get(pk=ticket_id)
            )
        except (SupportTicket.DoesNotExist, ValueError, TypeError) as exc:
            raise SupportNotFound("The requested ticket does not exist.") from exc
        if not updates:
            return ticket
        if ticket.status == constants.TicketStatus.CLOSED:
            raise SupportConflict("Closed tickets cannot be modified.")
        before = _ticket_snapshot(ticket)
        old_status = ticket.status
        new_status = ticket.status
        if "status" in updates:
            new_status = _validate_choice(
                updates["status"], constants.STATUS_VALUES, "status"
            )
            allowed_next = constants.TICKET_STATUS_TRANSITIONS.get(
                ticket.status, frozenset()
            )
            if new_status not in allowed_next:
                raise SupportConflict(
                    f"Cannot change ticket status from {ticket.status} to {new_status}."
                )
        if "priority" in updates:
            ticket.priority = _validate_choice(
                updates["priority"], constants.PRIORITY_VALUES, "priority"
            )
        if "category" in updates:
            ticket.category = _validate_choice(
                updates["category"], constants.CATEGORY_VALUES, "category"
            )
        if "assigned_to" in updates:
            ticket.assigned_to = _active_staff_user(updates["assigned_to"])
        if "resolution_summary" in updates:
            ticket.resolution_summary = clean_text(
                updates["resolution_summary"] or "",
                "resolution_summary",
                max_length=constants.MAX_RESOLUTION_LENGTH,
                required=False,
                error_cls=InvalidSupportInput,
            )
        if new_status != ticket.status:
            ticket.status = new_status
            if new_status == constants.TicketStatus.CLOSED:
                ticket.closed_at = timezone.now()
                ticket.closed_by = actor
        ticket.save()
        after = _ticket_snapshot(ticket)
        if before != after:
            record_audit(
                action=constants.ACTION_TICKET_UPDATE,
                entity_type="SupportTicket",
                entity_id=str(ticket.id),
                actor=actor,
                request_id=request_id,
                before=before,
                after=after,
            )
        if ticket.status != old_status:
            _record_ticket_activity(
                ticket,
                actor=actor,
                summary=(
                    f"Support ticket {ticket.ticket_number} status changed to "
                    f"{ticket.status}"
                ),
                request_id=request_id,
            )
        return ticket


def add_ticket_message(
    *,
    actor,
    ticket_id,
    body,
    is_internal_note: bool = False,
    request_id: str = "",
    ip_address=None,
):
    actor = _require_actor(actor)
    if not isinstance(is_internal_note, bool):
        raise InvalidSupportInput(
            "is_internal_note must be a boolean.", field="is_internal_note"
        )
    if _is_staff(actor):
        _require_staff(actor, PERMS["add_message"])
        customer = None
    else:
        customer = _customer_for(actor)
        if is_internal_note:
            raise SupportPermissionDenied(
                "Customers cannot create internal support notes."
            )
    request_id = clean_request_id(request_id, InvalidSupportInput)
    body = clean_text(
        body,
        "body",
        max_length=constants.MAX_BODY_LENGTH,
        error_cls=InvalidSupportInput,
    )
    with transaction.atomic():
        try:
            ticket = SupportTicket.objects.select_for_update().get(pk=ticket_id)
        except (SupportTicket.DoesNotExist, ValueError, TypeError) as exc:
            raise SupportNotFound("The requested ticket does not exist.") from exc
        if customer is not None and ticket.customer_id != customer.id:
            raise SupportNotFound("The requested ticket does not exist.")
        if ticket.status == constants.TicketStatus.CLOSED:
            raise SupportConflict("Closed tickets do not accept new messages.")
        message = TicketMessage.objects.create(
            ticket=ticket,
            author=actor,
            body=body,
            is_internal_note=is_internal_note,
            moderation_status=constants.ModerationStatus.VISIBLE,
            request_id=request_id,
        )
        record_audit(
            action=constants.ACTION_TICKET_MESSAGE_CREATE,
            entity_type="TicketMessage",
            entity_id=str(message.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "ticket_id": str(ticket.id),
                "author_id": str(actor.id),
                "is_internal_note": message.is_internal_note,
                "moderation_status": message.moderation_status,
            },
        )
        if customer is None:
            record_data_access(
                access_type=constants.DATA_ACCESS_TICKET,
                entity_type="SupportTicket",
                entity_id=str(ticket.id),
                actor=actor,
                reason="staff_support_ticket_reply",
                ip_address=ip_address,
                request_id=request_id,
                metadata={
                    "message_id": str(message.id),
                    "is_internal_note": message.is_internal_note,
                },
            )
        return message


# --- Attachments -------------------------------------------------------------


def _read_attachment(uploaded_file):
    if uploaded_file is None:
        raise InvalidSupportAttachment("An attachment file is required.")
    max_bytes = int(settings.SUPPORT_ATTACHMENT_MAX_BYTES)
    try:
        declared_size = getattr(uploaded_file, "size", None)
    except Exception:  # noqa: BLE001
        declared_size = None
    if isinstance(declared_size, int) and declared_size > max_bytes:
        raise InvalidSupportAttachment(
            f"Attachment exceeds the maximum size of {max_bytes} bytes."
        )
    try:
        data = uploaded_file.read(max_bytes + 1)
    except Exception as exc:  # noqa: BLE001
        raise InvalidSupportAttachment("The attachment could not be read.") from exc
    if not isinstance(data, bytes):
        raise InvalidSupportAttachment("The attachment could not be read.")
    if not data:
        raise InvalidSupportAttachment("The attachment file is empty.")
    if len(data) > max_bytes:
        raise InvalidSupportAttachment(
            f"Attachment exceeds the maximum size of {max_bytes} bytes."
        )
    detected = detect_format(data[:32])
    allowed_formats = set(settings.SUPPORT_ATTACHMENT_FORMATS)
    if detected is None or detected not in allowed_formats:
        raise InvalidSupportAttachment(
            "The attachment format is not allowed."
        )
    original_name = sanitize_original_filename(
        getattr(uploaded_file, "name", "file")
    )
    checksum = hashlib.sha256(data).hexdigest()
    return data, detected, original_name, checksum


def add_ticket_attachment(
    *,
    actor,
    message_id,
    uploaded_file,
    request_id: str = "",
    ip_address=None,
):
    actor = _require_actor(actor)
    if _is_staff(actor):
        _require_staff(actor, PERMS["add_attachment"])
        customer = None
    else:
        customer = _customer_for(actor)
    request_id = clean_request_id(request_id, InvalidSupportInput)
    data, detected, original_name, checksum = _read_attachment(uploaded_file)
    extension = format_extension(detected)
    storage_key = f"support/attachments/{message_id}/{uuid.uuid4().hex}.{extension}"
    saved = False
    try:
        with transaction.atomic():
            try:
                message = (
                    TicketMessage.objects.select_for_update()
                    .select_related("ticket")
                    .get(pk=message_id)
                )
            except (TicketMessage.DoesNotExist, ValueError, TypeError) as exc:
                raise SupportNotFound(
                    "The requested support message does not exist."
                ) from exc
            if customer is not None:
                if message.ticket.customer_id != customer.id:
                    raise SupportNotFound(
                        "The requested support message does not exist."
                    )
                if (
                    message.is_internal_note
                    or message.moderation_status
                    != constants.ModerationStatus.VISIBLE
                ):
                    raise SupportNotFound(
                        "The requested support message does not exist."
                    )
                if message.author_id != actor.id:
                    raise SupportPermissionDenied(
                        "Attachments may only be added to your own messages."
                    )
            else:
                if message.moderation_status != constants.ModerationStatus.VISIBLE:
                    raise SupportConflict(
                        "Attachments cannot be added to a moderated message."
                    )
            if message.ticket.status == constants.TicketStatus.CLOSED:
                raise SupportConflict(
                    "Closed tickets do not accept new attachments."
                )
            save_bytes(storage_key, data)
            saved = True
            attachment = TicketAttachment.objects.create(
                message=message,
                uploaded_by=actor,
                original_filename=original_name,
                storage_key=storage_key,
                detected_format=detected,
                size_bytes=len(data),
                checksum_sha256=checksum,
                request_id=request_id,
            )
            record_audit(
                action=constants.ACTION_ATTACHMENT_CREATE,
                entity_type="TicketAttachment",
                entity_id=str(attachment.id),
                actor=actor,
                request_id=request_id,
                before={},
                after={
                    "message_id": str(message.id),
                    "ticket_id": str(message.ticket_id),
                    "original_filename": original_name,
                    "detected_format": detected,
                    "size_bytes": len(data),
                    "checksum_sha256": checksum,
                },
            )
            if customer is None:
                record_data_access(
                    access_type=constants.DATA_ACCESS_TICKET,
                    entity_type="SupportTicket",
                    entity_id=str(message.ticket_id),
                    actor=actor,
                    reason="staff_support_attachment_upload",
                    ip_address=ip_address,
                    request_id=request_id,
                    metadata={"attachment_id": str(attachment.id)},
                )
            return attachment
    except Exception:
        if saved:
            remove_storage_key(storage_key)
        raise


def download_ticket_attachment(
    *,
    actor,
    attachment_id,
    request_id: str = "",
    ip_address=None,
):
    actor = _require_actor(actor)
    request_id = clean_request_id(request_id, InvalidSupportInput)
    if _is_staff(actor):
        _require_staff(actor, PERMS["view_attachment"])
        customer = None
        is_staff = True
    else:
        customer = _customer_for(actor)
        is_staff = False
    attachment = (
        TicketAttachment.objects.select_related(
            "message__ticket__customer__user"
        )
        .filter(pk=attachment_id)
        .first()
    )
    if attachment is None:
        raise SupportNotFound("The requested attachment does not exist.")
    if customer is not None:
        if (
            attachment.message.ticket.customer_id != customer.id
            or attachment.message.is_internal_note
            or attachment.message.moderation_status
            != constants.ModerationStatus.VISIBLE
        ):
            raise SupportNotFound("The requested attachment does not exist.")
    if not storage_key_exists(attachment.storage_key):
        raise SupportIntegrityError("The stored attachment is missing.")
    try:
        handle = open_stored_file(attachment.storage_key)
    except Exception as exc:  # noqa: BLE001
        raise SupportIntegrityError("The stored attachment is missing.") from exc
    if is_staff:
        record_data_access(
            access_type=constants.DATA_ACCESS_ATTACHMENT_DOWNLOAD,
            entity_type="TicketAttachment",
            entity_id=str(attachment.id),
            actor=actor,
            reason="staff_support_attachment_download",
            ip_address=ip_address,
            request_id=request_id,
            metadata={
                "message_id": str(attachment.message_id),
                "ticket_id": str(attachment.message.ticket_id),
                "detected_format": attachment.detected_format,
            },
        )
    return attachment, handle


# --- Conversations -----------------------------------------------------------


def create_conversation(*, actor, data: dict, request_id: str = ""):
    actor = _require_actor(actor)
    customer = _customer_for(actor)
    request_id = clean_request_id(request_id, InvalidSupportInput)
    if not isinstance(data, dict):
        raise InvalidSupportInput("Conversation payload must be an object.")
    subject = clean_text(
        data.get("subject"),
        "subject",
        max_length=constants.MAX_SUBJECT_LENGTH,
        error_cls=InvalidSupportInput,
    )
    order = _validate_order(customer, data.get("order_id"))
    with transaction.atomic():
        conversation = Conversation.objects.create(
            conversation_number=_next_number(
                Conversation,
                "conversation_number",
                constants.CONVERSATION_NUMBER_PREFIX,
            ),
            customer=customer,
            order=order,
            created_by=actor,
            subject=subject,
            status=constants.TicketStatus.OPEN,
            request_id=request_id,
        )
        ConversationParticipant.objects.create(
            conversation=conversation,
            user=actor,
            participant_type=constants.ParticipantType.CUSTOMER,
            is_active=True,
            added_by=actor,
        )
        record_audit(
            action=constants.ACTION_CONVERSATION_CREATE,
            entity_type="Conversation",
            entity_id=str(conversation.id),
            actor=actor,
            request_id=request_id,
            before={},
            after=_conversation_snapshot(conversation),
        )
        _record_conversation_activity(
            conversation, actor=actor, request_id=request_id
        )
        return conversation


def _ensure_participant(conversation, user, participant_type: str, added_by):
    participant = ConversationParticipant.objects.filter(
        conversation=conversation, user=user
    ).first()
    if participant is None:
        return ConversationParticipant.objects.create(
            conversation=conversation,
            user=user,
            participant_type=participant_type,
            is_active=True,
            added_by=added_by,
        )
    if not participant.is_active:
        participant.is_active = True
        participant.left_at = None
        participant.added_by = added_by
        participant.save(
            update_fields=["is_active", "left_at", "added_by", "updated_at"]
        )
    return participant


def add_conversation_message(
    *,
    actor,
    conversation_id,
    body,
    request_id: str = "",
    ip_address=None,
):
    actor = _require_actor(actor)
    if _is_staff(actor):
        _require_staff_any(
            actor,
            (
                PERMS["view_conversation"],
                PERMS["access_private_conversation"],
                PERMS["add_conversation_message"],
            ),
        )
        customer = None
    else:
        customer = _customer_for(actor)
    request_id = clean_request_id(request_id, InvalidSupportInput)
    body = clean_text(
        body,
        "body",
        max_length=constants.MAX_BODY_LENGTH,
        error_cls=InvalidSupportInput,
    )
    with transaction.atomic():
        try:
            conversation = Conversation.objects.select_for_update().get(
                pk=conversation_id
            )
        except (Conversation.DoesNotExist, ValueError, TypeError) as exc:
            raise SupportNotFound(
                "The requested conversation does not exist."
            ) from exc
        if customer is not None and conversation.customer_id != customer.id:
            raise SupportNotFound("The requested conversation does not exist.")
        if conversation.status == constants.TicketStatus.CLOSED:
            raise SupportConflict(
                "Closed conversations do not accept new messages."
            )
        message = ConversationMessage.objects.create(
            conversation=conversation,
            sender=actor,
            body=body,
            moderation_status=constants.ModerationStatus.VISIBLE,
            request_id=request_id,
        )
        if customer is None:
            _ensure_participant(
                conversation,
                actor,
                constants.ParticipantType.STAFF,
                actor,
            )
        else:
            _ensure_participant(
                conversation,
                actor,
                constants.ParticipantType.CUSTOMER,
                actor,
            )
        record_audit(
            action=constants.ACTION_CONVERSATION_MESSAGE_CREATE,
            entity_type="ConversationMessage",
            entity_id=str(message.id),
            actor=actor,
            request_id=request_id,
            before={},
            after={
                "conversation_id": str(conversation.id),
                "sender_id": str(actor.id),
                "moderation_status": message.moderation_status,
            },
        )
        if customer is None:
            record_data_access(
                access_type=constants.DATA_ACCESS_CONVERSATION,
                entity_type="Conversation",
                entity_id=str(conversation.id),
                actor=actor,
                reason="staff_private_conversation_reply",
                ip_address=ip_address,
                request_id=request_id,
                metadata={"message_id": str(message.id), "action": "reply"},
            )
        return message


def update_conversation(
    *, actor, conversation_id, updates: dict, request_id: str = "", ip_address=None
):
    _require_staff_any(
        actor,
        (
            PERMS["view_conversation"],
            PERMS["access_private_conversation"],
            PERMS["change_conversation"],
        ),
    )
    request_id = clean_request_id(request_id, InvalidSupportInput)
    if not isinstance(updates, dict):
        raise InvalidSupportInput(
            "Conversation update payload must be an object."
        )
    allowed = {"status", "assigned_to"}
    unknown = sorted(set(updates) - allowed)
    if unknown:
        raise InvalidSupportInput(
            f"Unsupported conversation fields: {', '.join(unknown)}.",
            field=unknown[0],
        )
    with transaction.atomic():
        try:
            conversation = Conversation.objects.select_for_update().get(
                pk=conversation_id
            )
        except (Conversation.DoesNotExist, ValueError, TypeError) as exc:
            raise SupportNotFound(
                "The requested conversation does not exist."
            ) from exc
        if not updates:
            return conversation
        if conversation.status == constants.TicketStatus.CLOSED:
            raise SupportConflict("Closed conversations cannot be modified.")
        before = _conversation_snapshot(conversation)
        old_status = conversation.status
        new_status = conversation.status
        if "status" in updates:
            new_status = _validate_choice(
                updates["status"], constants.STATUS_VALUES, "status"
            )
            allowed_next = constants.CONVERSATION_STATUS_TRANSITIONS.get(
                conversation.status, frozenset()
            )
            if new_status not in allowed_next:
                raise SupportConflict(
                    "Cannot change conversation status from "
                    f"{conversation.status} to {new_status}."
                )
        if "assigned_to" in updates:
            conversation.assigned_to = _active_staff_user(
                updates["assigned_to"]
            )
        if new_status != conversation.status:
            conversation.status = new_status
            if new_status == constants.TicketStatus.CLOSED:
                conversation.closed_at = timezone.now()
                conversation.closed_by = actor
        conversation.save()
        after = _conversation_snapshot(conversation)
        if before != after:
            record_audit(
                action=constants.ACTION_CONVERSATION_UPDATE,
                entity_type="Conversation",
                entity_id=str(conversation.id),
                actor=actor,
                request_id=request_id,
                before=before,
                after=after,
            )
        if before != after or old_status != conversation.status:
            record_data_access(
                access_type=constants.DATA_ACCESS_CONVERSATION,
                entity_type="Conversation",
                entity_id=str(conversation.id),
                actor=actor,
                reason="staff_private_conversation_update",
                ip_address=ip_address,
                request_id=request_id,
                metadata={"action": "update"},
            )
        return conversation


# --- Staff access logging ----------------------------------------------------


def record_staff_ticket_access(
    *,
    actor,
    ticket_id,
    request_id: str = "",
    ip_address=None,
    metadata=None,
):
    _require_actor(actor)
    if not _is_staff(actor):
        raise SupportPermissionDenied(
            "Staff access is required to log support ticket access."
        )
    request_id = clean_request_id(request_id, InvalidSupportInput)
    return record_data_access(
        access_type=constants.DATA_ACCESS_TICKET,
        entity_type="SupportTicket",
        entity_id=str(ticket_id),
        actor=actor,
        reason="staff_support_ticket_access",
        ip_address=ip_address,
        request_id=request_id,
        metadata=metadata or {},
    )


def record_staff_conversation_access(
    *,
    actor,
    conversation_id,
    request_id: str = "",
    ip_address=None,
    metadata=None,
):
    _require_actor(actor)
    if not _is_staff(actor):
        raise SupportPermissionDenied(
            "Staff access is required to log support conversation access."
        )
    request_id = clean_request_id(request_id, InvalidSupportInput)
    return record_data_access(
        access_type=constants.DATA_ACCESS_CONVERSATION,
        entity_type="Conversation",
        entity_id=str(conversation_id),
        actor=actor,
        reason="staff_private_conversation_access",
        ip_address=ip_address,
        request_id=request_id,
        metadata=metadata or {},
    )


# --- Moderation --------------------------------------------------------------


def _resolve_moderation_target(target_type: str, target_id):
    if target_type == constants.ModerationTargetType.TICKET_MESSAGE:
        try:
            return TicketMessage.objects.get(pk=target_id)
        except (TicketMessage.DoesNotExist, ValueError, TypeError) as exc:
            raise SupportNotFound("The reported content does not exist.") from exc
    if target_type == constants.ModerationTargetType.CONVERSATION_MESSAGE:
        try:
            return ConversationMessage.objects.get(pk=target_id)
        except (ConversationMessage.DoesNotExist, ValueError, TypeError) as exc:
            raise SupportNotFound("The reported content does not exist.") from exc
    raise InvalidSupportInput("target_type is invalid.", field="target_type")


def report_content(
    *, actor, target_type, target_id, reason, request_id: str = ""
):
    actor = _require_actor(actor)
    request_id = clean_request_id(request_id, InvalidSupportInput)
    _validate_choice(target_type, constants.TARGET_TYPE_VALUES, "target_type")
    reason = clean_text(
        reason,
        "reason",
        max_length=constants.MAX_REASON_LENGTH,
        error_cls=InvalidSupportInput,
    )
    is_staff = _is_staff(actor)
    if is_staff:
        if target_type == constants.ModerationTargetType.TICKET_MESSAGE:
            _require_staff(actor, PERMS["view_ticket"])
        else:
            _require_staff_any(
                actor,
                (
                    PERMS["view_conversation"],
                    PERMS["access_private_conversation"],
                ),
            )
        customer = None
    else:
        customer = _customer_for(actor)

    with transaction.atomic():
        try:
            target_uuid = uuid.UUID(str(target_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidSupportInput("target_id is invalid.", field="target_id") from exc
        target = _resolve_moderation_target(target_type, target_uuid)
        if customer is not None:
            if target_type == constants.ModerationTargetType.TICKET_MESSAGE:
                if (
                    target.ticket.customer_id != customer.id
                    or target.is_internal_note
                ):
                    raise SupportNotFound("The reported content does not exist.")
                metadata = {
                    "ticket_id": str(target.ticket_id),
                    "message_id": str(target.id),
                }
            else:
                if target.conversation.customer_id != customer.id:
                    raise SupportNotFound("The reported content does not exist.")
                metadata = {
                    "conversation_id": str(target.conversation_id),
                    "message_id": str(target.id),
                }
        else:
            if target_type == constants.ModerationTargetType.TICKET_MESSAGE:
                metadata = {
                    "ticket_id": str(target.ticket_id),
                    "message_id": str(target.id),
                }
            else:
                metadata = {
                    "conversation_id": str(target.conversation_id),
                    "message_id": str(target.id),
                }
        if target.moderation_status != constants.ModerationStatus.VISIBLE:
            raise SupportNotFound("The reported content does not exist.")
        event = ModerationEvent.objects.create(
            target_type=target_type,
            target_id=target.id,
            action=constants.ModerationAction.REPORTED,
            reporter=actor,
            moderator=None,
            reason=reason,
            metadata=metadata,
            request_id=request_id,
        )
        record_audit(
            action=constants.ACTION_MODERATION_REPORT,
            entity_type="ModerationEvent",
            entity_id=str(event.id),
            actor=actor,
            reason=reason,
            request_id=request_id,
            before={},
            after={
                "target_type": target_type,
                "target_id": str(target.id),
                "action": event.action,
                **metadata,
            },
        )
        return event


def moderate_content(
    *,
    actor,
    target_type,
    target_id,
    action,
    reason,
    request_id: str = "",
    ip_address=None,
):
    _require_staff(actor, PERMS["moderate_content"])
    request_id = clean_request_id(request_id, InvalidSupportInput)
    _validate_choice(target_type, constants.TARGET_TYPE_VALUES, "target_type")
    if action not in constants.MODERATOR_ACTION_VALUES:
        raise InvalidSupportInput(
            "action must be one of hidden, removed, dismissed or restored.",
            field="action",
        )
    reason = clean_text(
        reason,
        "reason",
        max_length=constants.MAX_REASON_LENGTH,
        error_cls=InvalidSupportInput,
    )
    try:
        target_uuid = uuid.UUID(str(target_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidSupportInput("target_id is invalid.", field="target_id") from exc

    with transaction.atomic():
        if target_type == constants.ModerationTargetType.TICKET_MESSAGE:
            try:
                target = TicketMessage.objects.select_for_update().get(
                    pk=target_uuid
                )
            except TicketMessage.DoesNotExist as exc:
                raise SupportNotFound("The moderation target does not exist.") from exc
            metadata = {
                "ticket_id": str(target.ticket_id),
                "message_id": str(target.id),
            }
        else:
            try:
                target = ConversationMessage.objects.select_for_update().get(
                    pk=target_uuid
                )
            except ConversationMessage.DoesNotExist as exc:
                raise SupportNotFound("The moderation target does not exist.") from exc
            metadata = {
                "conversation_id": str(target.conversation_id),
                "message_id": str(target.id),
            }
        current = target.moderation_status
        new_status = current
        if action == constants.ModerationAction.HIDDEN:
            if current != constants.ModerationStatus.VISIBLE:
                raise SupportConflict(
                    "Only visible content can be hidden."
                )
            new_status = constants.ModerationStatus.HIDDEN
        elif action == constants.ModerationAction.REMOVED:
            if current == constants.ModerationStatus.REMOVED:
                raise SupportConflict("Content is already removed.")
            new_status = constants.ModerationStatus.REMOVED
        elif action == constants.ModerationAction.RESTORED:
            if current not in (
                constants.ModerationStatus.HIDDEN,
                constants.ModerationStatus.REMOVED,
            ):
                raise SupportConflict("Only hidden or removed content can be restored.")
            new_status = constants.ModerationStatus.VISIBLE
        elif action == constants.ModerationAction.DISMISSED:
            if current != constants.ModerationStatus.VISIBLE:
                raise SupportConflict(
                    "Only reports about visible content can be dismissed."
                )
            new_status = current
        if new_status != current:
            target.moderation_status = new_status
            target.save(update_fields=["moderation_status", "updated_at"])
        event = ModerationEvent.objects.create(
            target_type=target_type,
            target_id=target.id,
            action=action,
            reporter=None,
            moderator=actor,
            reason=reason,
            metadata={
                **metadata,
                "previous_status": current,
                "new_status": new_status,
            },
            request_id=request_id,
        )
        record_audit(
            action=constants.ACTION_MODERATION_ACTION,
            entity_type="ModerationEvent",
            entity_id=str(event.id),
            actor=actor,
            reason=reason,
            request_id=request_id,
            before={"moderation_status": current},
            after={
                "moderation_status": new_status,
                "action": action,
                "target_type": target_type,
                "target_id": str(target.id),
                **metadata,
            },
        )
        return event
