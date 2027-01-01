"""Support tickets, private conversations and moderation models (Sprint 8)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .constants import (
    ACTION_CHOICES,
    CATEGORY_CHOICES,
    CONVERSATION_NUMBER_REGEX,
    FORMAT_REGEX,
    HASH_REGEX,
    MAX_BODY_LENGTH,
    MAX_CONVERSATION_NUMBER_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_FILENAME_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_RESOLUTION_LENGTH,
    MAX_STORAGE_KEY_LENGTH,
    MAX_SUBJECT_LENGTH,
    MAX_TICKET_NUMBER_LENGTH,
    MODERATION_STATUS_CHOICES,
    PARTICIPANT_TYPE_CHOICES,
    PRIORITY_CHOICES,
    STATUS_CHOICES,
    STORAGE_KEY_REGEX,
    TARGET_TYPE_CHOICES,
    TICKET_NUMBER_REGEX,
    ModerationStatus,
    ParticipantType,
    TicketCategory,
    TicketPriority,
    TicketStatus,
)


def _choice_constraint(field_name: str, choices, name: str):
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__in": [value for value, _label in choices]}),
        name=name,
    )


class SupportTicket(BaseModel):
    ticket_number = models.CharField(
        max_length=MAX_TICKET_NUMBER_LENGTH, unique=True
    )
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        related_name="support_tickets",
    )
    order = models.ForeignKey(
        "orders.Order",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="support_tickets",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    category = models.CharField(
        max_length=32,
        choices=CATEGORY_CHOICES,
        default=TicketCategory.GENERAL,
    )
    priority = models.CharField(
        max_length=16,
        choices=PRIORITY_CHOICES,
        default=TicketPriority.NORMAL,
    )
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=TicketStatus.OPEN,
        db_index=True,
    )
    subject = models.CharField(max_length=MAX_SUBJECT_LENGTH)
    description = models.TextField(max_length=MAX_DESCRIPTION_LENGTH)
    resolution_summary = models.TextField(
        max_length=MAX_RESOLUTION_LENGTH, blank=True, default=""
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            (
                "access_private_conversation",
                "Can access private support conversations",
            ),
            (
                "moderate_content",
                "Can moderate support content and reports",
            ),
        ]
        indexes = [
            models.Index(
                fields=["customer", "status"], name="support_ticket_customer_idx"
            ),
            models.Index(
                fields=["assigned_to", "status"], name="support_ticket_assignee_idx"
            ),
            models.Index(
                fields=["status", "created_at"], name="support_ticket_status_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(ticket_number__regex=TICKET_NUMBER_REGEX),
                name="support_ticket_number_format",
            ),
            _choice_constraint("category", CATEGORY_CHOICES, "support_ticket_category_valid"),
            _choice_constraint("priority", PRIORITY_CHOICES, "support_ticket_priority_valid"),
            _choice_constraint("status", STATUS_CHOICES, "support_ticket_status_valid"),
            models.CheckConstraint(
                condition=Q(subject__regex=r"\S"),
                name="support_ticket_subject_nonblank",
            ),
            models.CheckConstraint(
                condition=Q(description__regex=r"\S"),
                name="support_ticket_description_nonblank",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status=TicketStatus.CLOSED, closed_at__isnull=False)
                    | ~Q(status=TicketStatus.CLOSED) & Q(closed_at__isnull=True)
                ),
                name="support_ticket_closed_consistency",
            ),
        ]

    def __str__(self) -> str:
        return self.ticket_number


class TicketMessage(BaseModel):
    ticket = models.ForeignKey(
        SupportTicket,
        on_delete=models.PROTECT,
        related_name="messages",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    body = models.TextField(max_length=MAX_BODY_LENGTH)
    is_internal_note = models.BooleanField(default=False)
    moderation_status = models.CharField(
        max_length=16,
        choices=MODERATION_STATUS_CHOICES,
        default=ModerationStatus.VISIBLE,
        db_index=True,
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(
                fields=["ticket", "created_at"], name="support_tmsg_ticket_idx"
            ),
            models.Index(
                fields=["moderation_status"], name="support_tmsg_moderation_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(body__regex=r"\S"),
                name="support_ticket_message_body_nonblank",
            ),
            _choice_constraint(
                "moderation_status",
                MODERATION_STATUS_CHOICES,
                "support_ticket_message_moderation_valid",
            ),
        ]


class TicketAttachment(BaseModel):
    message = models.ForeignKey(
        TicketMessage,
        on_delete=models.PROTECT,
        related_name="attachments",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    original_filename = models.CharField(max_length=MAX_FILENAME_LENGTH)
    storage_key = models.CharField(max_length=MAX_STORAGE_KEY_LENGTH, unique=True)
    detected_format = models.CharField(max_length=16)
    size_bytes = models.BigIntegerField()
    checksum_sha256 = models.CharField(max_length=64)
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(
                fields=["message", "created_at"], name="support_att_message_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(original_filename__regex=r"\S"),
                name="support_attachment_filename_nonblank",
            ),
            models.CheckConstraint(
                condition=Q(storage_key__regex=STORAGE_KEY_REGEX),
                name="support_attachment_storage_key_format",
            ),
            models.CheckConstraint(
                condition=Q(detected_format__regex=FORMAT_REGEX),
                name="support_attachment_format_valid",
            ),
            models.CheckConstraint(
                condition=Q(size_bytes__gt=0),
                name="support_attachment_size_positive",
            ),
            models.CheckConstraint(
                condition=Q(checksum_sha256__regex=HASH_REGEX),
                name="support_attachment_checksum_format",
            ),
        ]


class Conversation(BaseModel):
    conversation_number = models.CharField(
        max_length=MAX_CONVERSATION_NUMBER_LENGTH, unique=True
    )
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        related_name="support_conversations",
    )
    order = models.ForeignKey(
        "orders.Order",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="support_conversations",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    subject = models.CharField(max_length=MAX_SUBJECT_LENGTH)
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=TicketStatus.OPEN,
        db_index=True,
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["customer", "status"], name="support_conv_customer_idx"
            ),
            models.Index(
                fields=["assigned_to", "status"], name="support_conv_assignee_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(conversation_number__regex=CONVERSATION_NUMBER_REGEX),
                name="support_conversation_number_format",
            ),
            models.CheckConstraint(
                condition=Q(subject__regex=r"\S"),
                name="support_conversation_subject_nonblank",
            ),
            _choice_constraint("status", STATUS_CHOICES, "support_conversation_status_valid"),
            models.CheckConstraint(
                condition=(
                    Q(status=TicketStatus.CLOSED, closed_at__isnull=False)
                    | ~Q(status=TicketStatus.CLOSED) & Q(closed_at__isnull=True)
                ),
                name="support_conversation_closed_consistency",
            ),
        ]

    def __str__(self) -> str:
        return self.conversation_number


class ConversationParticipant(BaseModel):
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.PROTECT,
        related_name="participants",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    participant_type = models.CharField(
        max_length=16, choices=PARTICIPANT_TYPE_CHOICES
    )
    is_active = models.BooleanField(default=True)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    added_at = models.DateTimeField(default=timezone.now)
    left_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["conversation", "added_at"]
        indexes = [
            models.Index(
                fields=["user", "is_active"], name="support_part_user_idx"
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "user"],
                name="uniq_support_conversation_participant",
            ),
            _choice_constraint(
                "participant_type",
                PARTICIPANT_TYPE_CHOICES,
                "support_participant_type_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(is_active=True, left_at__isnull=True)
                    | Q(is_active=False, left_at__isnull=False)
                ),
                name="support_participant_active_consistency",
            ),
        ]


class ConversationMessage(BaseModel):
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.PROTECT,
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    body = models.TextField(max_length=MAX_BODY_LENGTH)
    moderation_status = models.CharField(
        max_length=16,
        choices=MODERATION_STATUS_CHOICES,
        default=ModerationStatus.VISIBLE,
        db_index=True,
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(
                fields=["conversation", "created_at"],
                name="support_cmsg_conversation_idx",
            ),
            models.Index(
                fields=["moderation_status"], name="support_cmsg_moderation_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(body__regex=r"\S"),
                name="support_conversation_message_body_nonblank",
            ),
            _choice_constraint(
                "moderation_status",
                MODERATION_STATUS_CHOICES,
                "support_conversation_message_moderation_valid",
            ),
        ]


class ModerationEvent(BaseModel):
    target_type = models.CharField(max_length=32, choices=TARGET_TYPE_CHOICES)
    target_id = models.UUIDField()
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    moderator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    reason = models.TextField(max_length=MAX_REASON_LENGTH)
    metadata = models.JSONField(default=dict, blank=True)
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["target_type", "target_id"],
                name="support_modevent_target_idx",
            ),
            models.Index(
                fields=["action", "created_at"], name="support_modevent_action_idx"
            ),
        ]
        constraints = [
            _choice_constraint(
                "target_type", TARGET_TYPE_CHOICES, "support_moderation_target_valid"
            ),
            _choice_constraint("action", ACTION_CHOICES, "support_moderation_action_valid"),
            models.CheckConstraint(
                condition=Q(reason__regex=r"\S"),
                name="support_moderation_reason_nonblank",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.action}:{self.target_type}:{self.target_id}"
