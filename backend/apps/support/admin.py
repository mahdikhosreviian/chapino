"""Read-only Django admin registrations for support data."""

from __future__ import annotations

from django.contrib import admin

from .models import (
    Conversation,
    ConversationMessage,
    ConversationParticipant,
    ModerationEvent,
    SupportTicket,
    TicketAttachment,
    TicketMessage,
)


class ReadOnlySupportAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SupportTicket)
class SupportTicketAdmin(ReadOnlySupportAdmin):
    list_display = (
        "ticket_number",
        "customer",
        "category",
        "priority",
        "status",
        "assigned_to",
        "created_at",
    )
    list_filter = ("status", "priority", "category")
    search_fields = ("ticket_number", "subject")


@admin.register(TicketMessage)
class TicketMessageAdmin(ReadOnlySupportAdmin):
    list_display = (
        "ticket",
        "author",
        "is_internal_note",
        "moderation_status",
        "created_at",
    )
    list_filter = ("is_internal_note", "moderation_status")


@admin.register(TicketAttachment)
class TicketAttachmentAdmin(ReadOnlySupportAdmin):
    list_display = (
        "message",
        "original_filename",
        "detected_format",
        "size_bytes",
        "created_at",
    )
    list_filter = ("detected_format",)


@admin.register(Conversation)
class ConversationAdmin(ReadOnlySupportAdmin):
    list_display = (
        "conversation_number",
        "customer",
        "subject",
        "status",
        "assigned_to",
        "created_at",
    )
    list_filter = ("status",)
    search_fields = ("conversation_number", "subject")


@admin.register(ConversationParticipant)
class ConversationParticipantAdmin(ReadOnlySupportAdmin):
    list_display = (
        "conversation",
        "user",
        "participant_type",
        "is_active",
        "added_at",
    )
    list_filter = ("participant_type", "is_active")


@admin.register(ConversationMessage)
class ConversationMessageAdmin(ReadOnlySupportAdmin):
    list_display = (
        "conversation",
        "sender",
        "moderation_status",
        "created_at",
    )
    list_filter = ("moderation_status",)


@admin.register(ModerationEvent)
class ModerationEventAdmin(ReadOnlySupportAdmin):
    list_display = (
        "target_type",
        "target_id",
        "action",
        "reporter",
        "moderator",
        "created_at",
    )
    list_filter = ("target_type", "action")
