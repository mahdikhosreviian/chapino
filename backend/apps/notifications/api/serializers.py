"""Strict API serializers for notifications."""

from __future__ import annotations

from rest_framework import serializers

from apps.common.api.serializers import (
    AwareDateTimeField,
    RequestIdMixin,
    StrictSerializer,
)
from apps.notifications import constants
from apps.notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationPreference,
    NotificationProvider,
    NotificationTemplate,
)


class NotificationSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    read_at = AwareDateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = Notification
        fields = [
            "id",
            "event_type",
            "title",
            "body",
            "source_type",
            "source_id",
            "payload",
            "read_at",
            "created_at",
        ]
        read_only_fields = fields


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = ["id", "channel", "event_type", "is_enabled", "updated_at"]
        read_only_fields = fields


class NotificationPreferenceUpdateSerializer(RequestIdMixin):
    channel = serializers.ChoiceField(choices=constants.CHANNEL_CHOICES)
    event_type = serializers.ChoiceField(
        choices=constants.EventType.choices, required=False, allow_blank=True, default=""
    )
    is_enabled = serializers.BooleanField()


class NotificationTemplateSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    updated_at = AwareDateTimeField(read_only=True)

    class Meta:
        model = NotificationTemplate
        fields = [
            "id",
            "code",
            "event_type",
            "channel",
            "name",
            "subject_template",
            "body_template",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class NotificationTemplateCreateSerializer(RequestIdMixin):
    code = serializers.CharField(max_length=constants.MAX_CODE_LENGTH)
    event_type = serializers.ChoiceField(choices=constants.EventType.choices)
    channel = serializers.ChoiceField(choices=constants.CHANNEL_CHOICES)
    name = serializers.CharField(max_length=constants.MAX_NAME_LENGTH)
    subject_template = serializers.CharField(
        max_length=constants.MAX_SUBJECT_LENGTH, required=False, allow_blank=True, default=""
    )
    body_template = serializers.CharField(max_length=constants.MAX_BODY_LENGTH)
    is_active = serializers.BooleanField(required=False, default=True)


class NotificationTemplateUpdateSerializer(RequestIdMixin):
    code = serializers.CharField(
        max_length=constants.MAX_CODE_LENGTH, required=False
    )
    event_type = serializers.ChoiceField(
        choices=constants.EventType.choices, required=False
    )
    channel = serializers.ChoiceField(
        choices=constants.CHANNEL_CHOICES, required=False
    )
    name = serializers.CharField(
        max_length=constants.MAX_NAME_LENGTH, required=False
    )
    subject_template = serializers.CharField(
        max_length=constants.MAX_SUBJECT_LENGTH, required=False, allow_blank=True
    )
    body_template = serializers.CharField(
        max_length=constants.MAX_BODY_LENGTH, required=False
    )
    is_active = serializers.BooleanField(required=False)


class NotificationProviderSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    updated_at = AwareDateTimeField(read_only=True)

    class Meta:
        model = NotificationProvider
        fields = [
            "id",
            "channel",
            "code",
            "name",
            "provider_kind",
            "is_active",
            "is_default",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class NotificationProviderCreateSerializer(RequestIdMixin):
    channel = serializers.ChoiceField(choices=constants.CHANNEL_CHOICES)
    code = serializers.CharField(max_length=constants.MAX_CODE_LENGTH)
    name = serializers.CharField(max_length=constants.MAX_NAME_LENGTH)
    provider_kind = serializers.ChoiceField(choices=constants.ProviderKind.choices)
    is_active = serializers.BooleanField(required=False, default=True)
    is_default = serializers.BooleanField(required=False, default=False)
    notes = serializers.CharField(
        max_length=constants.MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class NotificationProviderUpdateSerializer(RequestIdMixin):
    channel = serializers.ChoiceField(
        choices=constants.CHANNEL_CHOICES, required=False
    )
    code = serializers.CharField(
        max_length=constants.MAX_CODE_LENGTH, required=False
    )
    name = serializers.CharField(
        max_length=constants.MAX_NAME_LENGTH, required=False
    )
    provider_kind = serializers.ChoiceField(
        choices=constants.ProviderKind.choices, required=False
    )
    is_active = serializers.BooleanField(required=False)
    is_default = serializers.BooleanField(required=False)
    notes = serializers.CharField(
        max_length=constants.MAX_NOTES_LENGTH, required=False, allow_blank=True
    )


class NotificationDeliverySerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    updated_at = AwareDateTimeField(read_only=True)
    next_retry_at = AwareDateTimeField(read_only=True, allow_null=True)
    sent_at = AwareDateTimeField(read_only=True, allow_null=True)
    provider_code = serializers.CharField(
        source="provider.code", read_only=True, default=None
    )

    class Meta:
        model = NotificationDelivery
        fields = [
            "id",
            "notification",
            "channel",
            "provider",
            "provider_code",
            "status",
            "attempt_count",
            "max_attempts",
            "next_retry_at",
            "last_error_code",
            "last_error_message",
            "rendered_subject",
            "rendered_body",
            "provider_message_id",
            "sent_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class NotificationRetrySerializer(RequestIdMixin):
    pass


class NotificationReadAllResponseSerializer(StrictSerializer):
    marked_read = serializers.IntegerField()


class NotificationUnreadCountSerializer(StrictSerializer):
    unread_count = serializers.IntegerField()
