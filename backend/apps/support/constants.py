"""Constants for the Sprint 8 support domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

MAX_TICKET_NUMBER_LENGTH = 64
MAX_CONVERSATION_NUMBER_LENGTH = 64
MAX_SUBJECT_LENGTH = 255
MAX_DESCRIPTION_LENGTH = 10_000
MAX_BODY_LENGTH = 10_000
MAX_REASON_LENGTH = 2_000
MAX_RESOLUTION_LENGTH = 4_000
MAX_REQUEST_ID_LENGTH = 64
MAX_FILENAME_LENGTH = 255
MAX_STORAGE_KEY_LENGTH = 500
MAX_ERROR_MESSAGE_LENGTH = 500

TICKET_NUMBER_PREFIX = "TKT-"
CONVERSATION_NUMBER_PREFIX = "CNV-"
TICKET_NUMBER_REGEX = r"^TKT-[0-9A-F]{32}$"
CONVERSATION_NUMBER_REGEX = r"^CNV-[0-9A-F]{32}$"
HASH_REGEX = r"^[0-9a-f]{64}$"
STORAGE_KEY_REGEX = r"^[a-z0-9][a-z0-9/_.-]*$"
FORMAT_REGEX = r"^(pdf|png|jpeg|tiff)$"
NUMBER_MAX_ATTEMPTS = 3

SUPPORT_PERMISSIONS = {
    "view_ticket": "support.view_supportticket",
    "add_ticket": "support.add_supportticket",
    "change_ticket": "support.change_supportticket",
    "view_message": "support.view_ticketmessage",
    "add_message": "support.add_ticketmessage",
    "view_attachment": "support.view_ticketattachment",
    "add_attachment": "support.add_ticketattachment",
    "view_conversation": "support.view_conversation",
    "access_private_conversation": "support.access_private_conversation",
    "change_conversation": "support.change_conversation",
    "add_conversation_message": "support.add_conversationmessage",
    "moderate_content": "support.moderate_content",
}


class TicketCategory(models.TextChoices):
    GENERAL = "general", _("General")
    ORDER = "order", _("Order")
    PAYMENT = "payment", _("Payment")
    FILE = "file", _("Design file")
    DELIVERY = "delivery", _("Delivery")
    PRODUCT = "product", _("Product")
    TECHNICAL = "technical", _("Technical")
    OTHER = "other", _("Other")


CATEGORY_CHOICES = tuple(TicketCategory.choices)
CATEGORY_VALUES = tuple(value for value, _label in TicketCategory.choices)


class TicketPriority(models.TextChoices):
    LOW = "low", _("Low")
    NORMAL = "normal", _("Normal")
    HIGH = "high", _("High")
    URGENT = "urgent", _("Urgent")


PRIORITY_CHOICES = tuple(TicketPriority.choices)
PRIORITY_VALUES = tuple(value for value, _label in TicketPriority.choices)


class TicketStatus(models.TextChoices):
    OPEN = "open", _("Open")
    IN_PROGRESS = "in_progress", _("In progress")
    CLOSED = "closed", _("Closed")


STATUS_CHOICES = tuple(TicketStatus.choices)
STATUS_VALUES = tuple(value for value, _label in TicketStatus.choices)

TICKET_STATUS_TRANSITIONS = {
    TicketStatus.OPEN: frozenset({TicketStatus.OPEN, TicketStatus.IN_PROGRESS, TicketStatus.CLOSED}),
    TicketStatus.IN_PROGRESS: frozenset({TicketStatus.IN_PROGRESS, TicketStatus.CLOSED}),
    TicketStatus.CLOSED: frozenset({TicketStatus.CLOSED}),
}

CONVERSATION_STATUS_TRANSITIONS = {
    TicketStatus.OPEN: frozenset({TicketStatus.OPEN, TicketStatus.IN_PROGRESS, TicketStatus.CLOSED}),
    TicketStatus.IN_PROGRESS: frozenset({TicketStatus.IN_PROGRESS, TicketStatus.CLOSED}),
    TicketStatus.CLOSED: frozenset({TicketStatus.CLOSED}),
}


class ModerationStatus(models.TextChoices):
    VISIBLE = "visible", _("Visible")
    HIDDEN = "hidden", _("Hidden")
    REMOVED = "removed", _("Removed")


MODERATION_STATUS_CHOICES = tuple(ModerationStatus.choices)
MODERATION_STATUS_VALUES = tuple(value for value, _label in ModerationStatus.choices)


class ParticipantType(models.TextChoices):
    CUSTOMER = "customer", _("Customer")
    STAFF = "staff", _("Staff")


PARTICIPANT_TYPE_CHOICES = tuple(ParticipantType.choices)
PARTICIPANT_TYPE_VALUES = tuple(value for value, _label in ParticipantType.choices)


class ModerationTargetType(models.TextChoices):
    TICKET_MESSAGE = "ticket_message", _("Ticket message")
    CONVERSATION_MESSAGE = "conversation_message", _("Conversation message")


TARGET_TYPE_CHOICES = tuple(ModerationTargetType.choices)
TARGET_TYPE_VALUES = tuple(value for value, _label in ModerationTargetType.choices)


class ModerationAction(models.TextChoices):
    REPORTED = "reported", _("Reported")
    HIDDEN = "hidden", _("Hidden")
    REMOVED = "removed", _("Removed")
    DISMISSED = "dismissed", _("Dismissed")
    RESTORED = "restored", _("Restored")


ACTION_CHOICES = tuple(ModerationAction.choices)
ACTION_VALUES = tuple(value for value, _label in ModerationAction.choices)
MODERATOR_ACTION_VALUES = (
    ModerationAction.HIDDEN,
    ModerationAction.REMOVED,
    ModerationAction.DISMISSED,
    ModerationAction.RESTORED,
)

ACTION_TICKET_CREATE = "support.ticket.created"
ACTION_TICKET_UPDATE = "support.ticket.updated"
ACTION_TICKET_MESSAGE_CREATE = "support.ticket_message.created"
ACTION_ATTACHMENT_CREATE = "support.attachment.created"
ACTION_CONVERSATION_CREATE = "support.conversation.created"
ACTION_CONVERSATION_UPDATE = "support.conversation.updated"
ACTION_CONVERSATION_MESSAGE_CREATE = "support.conversation_message.created"
ACTION_MODERATION_REPORT = "support.moderation.reported"
ACTION_MODERATION_ACTION = "support.moderation.action"

DATA_ACCESS_TICKET = "support.ticket.view"
DATA_ACCESS_CONVERSATION = "support.conversation.view"
DATA_ACCESS_ATTACHMENT_DOWNLOAD = "support.attachment.download"
