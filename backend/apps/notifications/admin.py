"""Read-only Django admin registrations for notifications."""

from __future__ import annotations

from django.contrib import admin

from .models import (
    Notification,
    NotificationDelivery,
    NotificationPreference,
    NotificationProvider,
    NotificationTemplate,
)


class ReadOnlyNotificationAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(NotificationTemplate)
class NotificationTemplateAdmin(ReadOnlyNotificationAdmin):
    list_display = ("code", "event_type", "channel", "name", "is_active")
    list_filter = ("channel", "event_type", "is_active")
    search_fields = ("code", "name")


@admin.register(NotificationProvider)
class NotificationProviderAdmin(ReadOnlyNotificationAdmin):
    list_display = ("channel", "code", "name", "provider_kind", "is_active", "is_default")
    list_filter = ("channel", "provider_kind", "is_active", "is_default")
    search_fields = ("code", "name")


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(ReadOnlyNotificationAdmin):
    list_display = ("user", "channel", "event_type", "is_enabled")
    list_filter = ("channel", "is_enabled")


@admin.register(Notification)
class NotificationAdmin(ReadOnlyNotificationAdmin):
    list_display = ("event_type", "recipient", "source_type", "read_at", "created_at")
    list_filter = ("event_type", "created_at")
    search_fields = ("title", "idempotency_key", "event_type")


@admin.register(NotificationDelivery)
class NotificationDeliveryAdmin(ReadOnlyNotificationAdmin):
    list_display = (
        "notification",
        "channel",
        "status",
        "attempt_count",
        "max_attempts",
        "next_retry_at",
    )
    list_filter = ("channel", "status")
    search_fields = ("notification__title", "last_error_code")
