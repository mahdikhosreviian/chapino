"""Notifications models and database constraints (Sprint 8)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .constants import (
    CODE_REGEX,
    HASH_REGEX,
    IDEMPOTENCY_KEY_REGEX,
    MAX_BODY_LENGTH,
    MAX_CODE_LENGTH,
    MAX_ERROR_CODE_LENGTH,
    MAX_ERROR_MESSAGE_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_PROVIDER_MESSAGE_ID_LENGTH,
    MAX_SOURCE_ID_LENGTH,
    MAX_SOURCE_TYPE_LENGTH,
    MAX_SUBJECT_LENGTH,
    MAX_TASK_ID_LENGTH,
    MAX_TITLE_LENGTH,
    Channel,
    DeliveryStatus,
    EventType,
    ProviderKind,
)


def _choice_constraint(field_name: str, choices, name: str):
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__in": [value for value, _label in choices]}),
        name=name,
    )


class NotificationProvider(BaseModel):
    channel = models.CharField(max_length=16, choices=Channel.choices, db_index=True)
    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    provider_kind = models.CharField(
        max_length=24, choices=ProviderKind.choices
    )
    is_active = models.BooleanField(default=True, db_index=True)
    is_default = models.BooleanField(default=False)
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["channel", "code"]
        permissions = [
            (
                "manage_notificationprovider",
                "Can manage notification provider metadata",
            ),
        ]
        constraints = [
            _choice_constraint("channel", Channel.choices, "notif_provider_channel_valid"),
            _choice_constraint(
                "provider_kind",
                ProviderKind.choices,
                "notif_provider_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="notif_provider_code_format",
            ),
            models.CheckConstraint(
                condition=Q(name__regex=r"\S"),
                name="notif_provider_name_nonblank",
            ),
            models.CheckConstraint(
                condition=(
                    Q(provider_kind=ProviderKind.DISABLED)
                    | Q(
                        channel=Channel.IN_APP,
                        provider_kind=ProviderKind.IN_APP_INTERNAL,
                    )
                    | Q(
                        channel=Channel.EMAIL,
                        provider_kind=ProviderKind.DJANGO_EMAIL,
                    )
                    | Q(
                        channel=Channel.SMS,
                        provider_kind=ProviderKind.CONFIGURED_SMS,
                    )
                ),
                name="notif_provider_kind_matches_channel",
            ),
            models.UniqueConstraint(
                fields=["channel"],
                condition=Q(is_default=True),
                name="uniq_default_notification_provider_per_channel",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.channel}:{self.code}"


class NotificationTemplate(BaseModel):
    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    event_type = models.CharField(max_length=64, choices=EventType.choices, db_index=True)
    channel = models.CharField(max_length=16, choices=Channel.choices, db_index=True)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    subject_template = models.CharField(max_length=MAX_SUBJECT_LENGTH, blank=True, default="")
    body_template = models.TextField()
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ["event_type", "channel", "code"]
        constraints = [
            _choice_constraint(
                "event_type", EventType.choices, "notif_template_event_valid"
            ),
            _choice_constraint(
                "channel", Channel.choices, "notif_template_channel_valid"
            ),
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="notif_template_code_format",
            ),
            models.CheckConstraint(
                condition=Q(name__regex=r"\S"),
                name="notif_template_name_nonblank",
            ),
            models.CheckConstraint(
                condition=Q(body_template__regex=r"\S"),
                name="notif_template_body_nonblank",
            ),
            models.UniqueConstraint(
                fields=["event_type", "channel"],
                name="uniq_notification_template_event_channel",
            ),
        ]

    def __str__(self) -> str:
        return self.code


class NotificationPreference(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preferences",
    )
    channel = models.CharField(max_length=16, choices=Channel.choices)
    event_type = models.CharField(
        max_length=64, blank=True, default="", choices=EventType.choices
    )
    is_enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["channel", "event_type"]
        constraints = [
            _choice_constraint(
                "channel", Channel.choices, "notif_pref_channel_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(event_type="")
                    | Q(event_type__in=[value for value, _ in EventType.choices])
                ),
                name="notif_pref_event_valid",
            ),
            models.UniqueConstraint(
                fields=["user", "channel", "event_type"],
                name="uniq_notification_preference_user_channel_event",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "event_type"], name="notif_pref_user_event_idx"
            ),
        ]


class Notification(BaseModel):
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="notifications",
    )
    customer = models.ForeignKey(
        "customers.Customer",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="notifications",
    )
    event_type = models.CharField(max_length=64, choices=EventType.choices, db_index=True)
    title = models.CharField(max_length=MAX_TITLE_LENGTH)
    body = models.TextField(max_length=MAX_BODY_LENGTH)
    template = models.ForeignKey(
        NotificationTemplate,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="notifications",
    )
    payload = models.JSONField(default=dict, blank=True)
    source_type = models.CharField(
        max_length=MAX_SOURCE_TYPE_LENGTH, blank=True, default=""
    )
    source_id = models.CharField(
        max_length=MAX_SOURCE_ID_LENGTH, blank=True, default=""
    )
    idempotency_key = models.CharField(max_length=MAX_IDEMPOTENCY_KEY_LENGTH)
    request_hash = models.CharField(max_length=64)
    request_id = models.CharField(max_length=64, blank=True, default="")
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["recipient", "created_at"],
                name="notif_recipient_created_idx",
            ),
            models.Index(
                fields=["recipient", "read_at"], name="notif_recipient_read_idx"
            ),
            models.Index(
                fields=["event_type", "created_at"],
                name="notif_event_created_idx",
            ),
        ]
        constraints = [
            _choice_constraint(
                "event_type", EventType.choices, "notif_event_type_valid"
            ),
            models.CheckConstraint(
                condition=Q(idempotency_key__regex=IDEMPOTENCY_KEY_REGEX),
                name="notif_idempotency_key_format",
            ),
            models.CheckConstraint(
                condition=Q(request_hash__regex=HASH_REGEX),
                name="notif_request_hash_format",
            ),
            models.CheckConstraint(
                condition=Q(title__regex=r"\S"),
                name="notif_title_nonblank",
            ),
            models.CheckConstraint(
                condition=Q(body__regex=r"\S"),
                name="notif_body_nonblank",
            ),
            models.UniqueConstraint(
                fields=["recipient", "idempotency_key"],
                name="uniq_notification_recipient_idempotency",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.event_type}:{self.recipient_id}"


class NotificationDelivery(BaseModel):
    notification = models.ForeignKey(
        Notification,
        on_delete=models.PROTECT,
        related_name="deliveries",
    )
    channel = models.CharField(max_length=16, choices=Channel.choices)
    provider = models.ForeignKey(
        NotificationProvider,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="deliveries",
    )
    status = models.CharField(
        max_length=16, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING
    )
    attempt_count = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=3)
    next_retry_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_error_code = models.CharField(
        max_length=MAX_ERROR_CODE_LENGTH, blank=True, default=""
    )
    last_error_message = models.CharField(
        max_length=MAX_ERROR_MESSAGE_LENGTH, blank=True, default=""
    )
    rendered_subject = models.CharField(
        max_length=MAX_SUBJECT_LENGTH, blank=True, default=""
    )
    rendered_body = models.TextField(blank=True, default="")
    provider_message_id = models.CharField(
        max_length=MAX_PROVIDER_MESSAGE_ID_LENGTH, blank=True, default=""
    )
    task_id = models.CharField(max_length=MAX_TASK_ID_LENGTH, blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            (
                "retry_notificationdelivery",
                "Can manually retry a failed notification delivery",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "next_retry_at"],
                name="notif_delivery_retry_idx",
            ),
            models.Index(
                fields=["channel", "status"], name="notif_delivery_channel_idx"
            ),
        ]
        constraints = [
            _choice_constraint(
                "channel", Channel.choices, "notif_delivery_channel_valid"
            ),
            _choice_constraint(
                "status", DeliveryStatus.choices, "notif_delivery_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(max_attempts__gte=1),
                name="notif_delivery_max_attempts_positive",
            ),
            models.CheckConstraint(
                condition=Q(attempt_count__gte=0)
                & Q(attempt_count__lte=models.F("max_attempts")),
                name="notif_delivery_attempts_bounded",
            ),
            models.UniqueConstraint(
                fields=["notification", "channel"],
                name="uniq_notification_delivery_channel",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.notification_id}:{self.channel}:{self.status}"
