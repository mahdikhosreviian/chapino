"""Strict API serializers for the support domain."""

from __future__ import annotations

from rest_framework import serializers

from apps.common.api.serializers import (
    AwareDateTimeField,
    RequestIdMixin,
    StrictSerializer,
)
from apps.support import constants
from apps.support.models import (
    Conversation,
    ConversationMessage,
    ModerationEvent,
    SupportTicket,
    TicketAttachment,
    TicketMessage,
)


class TicketAttachmentSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)

    class Meta:
        model = TicketAttachment
        fields = [
            "id",
            "original_filename",
            "detected_format",
            "size_bytes",
            "created_at",
        ]
        read_only_fields = fields


class SupportAttachmentUploadSerializer(StrictSerializer):
    file = serializers.FileField(max_length=constants.MAX_FILENAME_LENGTH)
    request_id = serializers.CharField(
        max_length=constants.MAX_REQUEST_ID_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )


class CustomerTicketSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    updated_at = AwareDateTimeField(read_only=True)
    closed_at = AwareDateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = SupportTicket
        fields = [
            "id",
            "ticket_number",
            "order",
            "category",
            "priority",
            "status",
            "subject",
            "description",
            "resolution_summary",
            "closed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class StaffTicketSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    updated_at = AwareDateTimeField(read_only=True)
    closed_at = AwareDateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = SupportTicket
        fields = [
            "id",
            "ticket_number",
            "customer",
            "order",
            "created_by",
            "assigned_to",
            "category",
            "priority",
            "status",
            "subject",
            "description",
            "resolution_summary",
            "closed_at",
            "closed_by",
            "request_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CustomerTicketMessageSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    is_staff_reply = serializers.SerializerMethodField()
    attachments = TicketAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = TicketMessage
        fields = [
            "id",
            "ticket",
            "body",
            "is_staff_reply",
            "attachments",
            "created_at",
        ]
        read_only_fields = fields

    def get_is_staff_reply(self, obj) -> bool:
        return bool(getattr(obj.author, "is_staff", False))


class StaffTicketMessageSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    attachments = TicketAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = TicketMessage
        fields = [
            "id",
            "ticket",
            "author",
            "body",
            "is_internal_note",
            "moderation_status",
            "attachments",
            "request_id",
            "created_at",
        ]
        read_only_fields = fields


class CustomerConversationSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    updated_at = AwareDateTimeField(read_only=True)
    closed_at = AwareDateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = Conversation
        fields = [
            "id",
            "conversation_number",
            "order",
            "subject",
            "status",
            "closed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class StaffConversationSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    updated_at = AwareDateTimeField(read_only=True)
    closed_at = AwareDateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = Conversation
        fields = [
            "id",
            "conversation_number",
            "customer",
            "order",
            "created_by",
            "assigned_to",
            "subject",
            "status",
            "closed_at",
            "closed_by",
            "request_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CustomerConversationMessageSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)
    is_staff_reply = serializers.SerializerMethodField()

    class Meta:
        model = ConversationMessage
        fields = [
            "id",
            "conversation",
            "body",
            "is_staff_reply",
            "created_at",
        ]
        read_only_fields = fields

    def get_is_staff_reply(self, obj) -> bool:
        return bool(getattr(obj.sender, "is_staff", False))


class StaffConversationMessageSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)

    class Meta:
        model = ConversationMessage
        fields = [
            "id",
            "conversation",
            "sender",
            "body",
            "moderation_status",
            "request_id",
            "created_at",
        ]
        read_only_fields = fields


class ModerationEventSerializer(serializers.ModelSerializer):
    created_at = AwareDateTimeField(read_only=True)

    class Meta:
        model = ModerationEvent
        fields = [
            "id",
            "target_type",
            "target_id",
            "action",
            "reporter",
            "moderator",
            "reason",
            "metadata",
            "request_id",
            "created_at",
        ]
        read_only_fields = fields


class TicketCreateSerializer(RequestIdMixin):
    subject = serializers.CharField(max_length=constants.MAX_SUBJECT_LENGTH)
    description = serializers.CharField(max_length=constants.MAX_DESCRIPTION_LENGTH)
    category = serializers.ChoiceField(
        choices=constants.CATEGORY_CHOICES,
        required=False,
        default=constants.TicketCategory.GENERAL,
    )
    priority = serializers.ChoiceField(
        choices=constants.PRIORITY_CHOICES,
        required=False,
        default=constants.TicketPriority.NORMAL,
    )
    order_id = serializers.UUIDField(required=False, allow_null=True, default=None)


class TicketUpdateSerializer(RequestIdMixin):
    status = serializers.ChoiceField(
        choices=constants.STATUS_CHOICES, required=False
    )
    priority = serializers.ChoiceField(
        choices=constants.PRIORITY_CHOICES, required=False
    )
    category = serializers.ChoiceField(
        choices=constants.CATEGORY_CHOICES, required=False
    )
    assigned_to = serializers.UUIDField(required=False, allow_null=True)
    resolution_summary = serializers.CharField(
        max_length=constants.MAX_RESOLUTION_LENGTH,
        required=False,
        allow_blank=True,
    )


class TicketMessageCreateSerializer(RequestIdMixin):
    body = serializers.CharField(max_length=constants.MAX_BODY_LENGTH)
    is_internal_note = serializers.BooleanField(required=False, default=False)


class ConversationCreateSerializer(RequestIdMixin):
    subject = serializers.CharField(max_length=constants.MAX_SUBJECT_LENGTH)
    order_id = serializers.UUIDField(required=False, allow_null=True, default=None)


class ConversationUpdateSerializer(RequestIdMixin):
    status = serializers.ChoiceField(
        choices=constants.STATUS_CHOICES, required=False
    )
    assigned_to = serializers.UUIDField(required=False, allow_null=True)


class ConversationMessageCreateSerializer(RequestIdMixin):
    body = serializers.CharField(max_length=constants.MAX_BODY_LENGTH)


class ModerationReportCreateSerializer(RequestIdMixin):
    target_type = serializers.ChoiceField(choices=constants.TARGET_TYPE_CHOICES)
    target_id = serializers.UUIDField()
    reason = serializers.CharField(max_length=constants.MAX_REASON_LENGTH)


class ModerationActionCreateSerializer(RequestIdMixin):
    target_type = serializers.ChoiceField(choices=constants.TARGET_TYPE_CHOICES)
    target_id = serializers.UUIDField()
    action = serializers.ChoiceField(choices=constants.MODERATOR_ACTION_VALUES)
    reason = serializers.CharField(max_length=constants.MAX_REASON_LENGTH)
