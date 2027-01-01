"""Typed domain errors for Sprint 8 notifications services."""

from __future__ import annotations


class NotificationError(Exception):
    code = "notification_error"
    default_message = "Notification operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class NotificationPermissionDenied(NotificationError):
    code = "notification_permission_denied"
    default_message = "You do not have permission for this notification operation."


class NotificationNotFound(NotificationError):
    code = "notification_not_found"
    default_message = "The requested notification resource does not exist."


class InvalidNotificationInput(NotificationError):
    code = "invalid_notification_input"
    default_message = "Notification input is invalid."


class NotificationConflict(NotificationError):
    code = "notification_conflict"
    default_message = "The notification operation conflicts with the current state."


class NotificationRecipientUnavailable(NotificationError):
    code = "notification_recipient_unavailable"
    default_message = "The notification recipient is unavailable."


class InvalidNotificationTemplate(NotificationError):
    code = "invalid_notification_template"
    default_message = "Notification template is invalid."


class NotificationTemplateInUse(NotificationError):
    code = "notification_template_in_use"
    default_message = "This notification template is referenced by notifications."


class DeliveryRetryExhausted(NotificationError):
    code = "delivery_retry_exhausted"
    default_message = "The notification delivery has no attempts remaining."


class ChannelUnavailable(NotificationError):
    code = "channel_unavailable"
    default_message = "The requested notification channel is unavailable."
