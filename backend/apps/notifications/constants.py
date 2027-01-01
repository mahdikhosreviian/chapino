"""Constants for the Sprint 8 notifications domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

CURRENCY_TOMAN = "TOM"
MAX_CODE_LENGTH = 64
MAX_NAME_LENGTH = 100
MAX_TITLE_LENGTH = 255
MAX_BODY_LENGTH = 10_000
MAX_SUBJECT_LENGTH = 255
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8
MAX_SOURCE_TYPE_LENGTH = 64
MAX_SOURCE_ID_LENGTH = 128
MAX_ERROR_CODE_LENGTH = 64
MAX_ERROR_MESSAGE_LENGTH = 500
MAX_PROVIDER_MESSAGE_ID_LENGTH = 128
MAX_TASK_ID_LENGTH = 128
MAX_REQUEST_ID_LENGTH = 64
MAX_NOTES_LENGTH = 4000

HASH_REGEX = r"^[0-9a-f]{64}$"
CODE_REGEX = r"^[a-z][a-z0-9_]{0,63}$"
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)

NOTIFICATION_PERMISSIONS = {
    "view_template": "notifications.view_notificationtemplate",
    "add_template": "notifications.add_notificationtemplate",
    "change_template": "notifications.change_notificationtemplate",
    "delete_template": "notifications.delete_notificationtemplate",
    "view_provider": "notifications.view_notificationprovider",
    "manage_provider": "notifications.manage_notificationprovider",
    "view_delivery": "notifications.view_notificationdelivery",
    "retry_delivery": "notifications.retry_notificationdelivery",
}

OPERATION_TEMPLATE_CREATE = "notifications.template.create"
OPERATION_TEMPLATE_UPDATE = "notifications.template.update"
OPERATION_TEMPLATE_DELETE = "notifications.template.delete"
OPERATION_PROVIDER_CREATE = "notifications.provider.create"
OPERATION_PROVIDER_UPDATE = "notifications.provider.update"
OPERATION_DELIVERY_RETRY = "notifications.delivery.retry"


class Channel(models.TextChoices):
    IN_APP = "in_app", _("In-app")
    EMAIL = "email", _("Email")
    SMS = "sms", _("SMS")


CHANNEL_CHOICES = tuple(Channel.choices)
CHANNEL_VALUES = tuple(value for value, _label in Channel.choices)


class EventType(models.TextChoices):
    ORDER_REGISTERED = "order_registered", _("Order registered")
    QUOTE_SENT = "quote_sent", _("Quote sent")
    PAYMENT_SUCCEEDED = "payment_succeeded", _("Payment succeeded")
    PAYMENT_FAILED = "payment_failed", _("Payment failed")
    FILE_REVISION_REQUESTED = (
        "file_revision_requested",
        _("File revision requested"),
    )
    FILE_APPROVED = "file_approved", _("File approved")
    PRODUCTION_STARTED = "production_started", _("Production started")
    READY_FOR_DELIVERY = "ready_for_delivery", _("Ready for delivery")
    SHIPMENT_DISPATCHED = "shipment_dispatched", _("Shipment dispatched")
    DELIVERY_CONFIRMED = "delivery_confirmed", _("Delivery confirmed")
    SUPPORT_REQUEST = "support_request", _("Support request")
    PAYMENT_REMINDER = "payment_reminder", _("Payment reminder")
    APPROVAL_REMINDER = "approval_reminder", _("Approval reminder")


EVENT_VALUES = tuple(value for value, _label in EventType.choices)

# Strictly allowed scalar placeholders per event. Placeholders are safe,
# non-sensitive identifiers; unknown or sensitive names are rejected when a
# template is saved and again when it is rendered.
ALLOWED_PLACEHOLDERS = {
    EventType.ORDER_REGISTERED: frozenset(
        {"order_number", "customer_name", "total_toman"}
    ),
    EventType.QUOTE_SENT: frozenset(
        {"quote_number", "customer_name", "total_toman", "valid_until"}
    ),
    EventType.PAYMENT_SUCCEEDED: frozenset(
        {"order_number", "amount_toman", "payment_method"}
    ),
    EventType.PAYMENT_FAILED: frozenset(
        {"order_number", "amount_toman", "payment_method"}
    ),
    EventType.FILE_REVISION_REQUESTED: frozenset(
        {"order_number", "file_name", "reason"}
    ),
    EventType.FILE_APPROVED: frozenset({"order_number", "file_name"}),
    EventType.PRODUCTION_STARTED: frozenset({"order_number"}),
    EventType.READY_FOR_DELIVERY: frozenset({"order_number"}),
    EventType.SHIPMENT_DISPATCHED: frozenset(
        {"order_number", "tracking_code", "delivery_method"}
    ),
    EventType.DELIVERY_CONFIRMED: frozenset({"order_number"}),
    EventType.SUPPORT_REQUEST: frozenset({"ticket_number", "subject"}),
    EventType.PAYMENT_REMINDER: frozenset({"order_number", "amount_toman"}),
    EventType.APPROVAL_REMINDER: frozenset({"quote_number", "order_number"}),
}

# Keys containing any of these parts are never accepted in template
# placeholders or runtime context.
SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "authorization",
    "api_key",
    "apikey",
    "card",
    "cvv",
    "otp",
    "national",
    "economic",
    "phone",
    "mobile",
    "address",
    "email",
)

PLACEHOLDER_PATTERN = r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}"
PLACEHOLDER_START = "{{"
PLACEHOLDER_END = "}}"


class ProviderKind(models.TextChoices):
    IN_APP_INTERNAL = "in_app_internal", _("Internal in-app")
    DJANGO_EMAIL = "django_email", _("Django email backend")
    CONFIGURED_SMS = "configured_sms", _("Configured SMS provider")
    DISABLED = "disabled", _("Disabled")


PROVIDER_KIND_VALUES = tuple(value for value, _label in ProviderKind.choices)


class DeliveryStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    PROCESSING = "processing", _("Processing")
    SENT = "sent", _("Sent")
    FAILED = "failed", _("Failed")
    SKIPPED = "skipped", _("Skipped")


DELIVERY_STATUS_VALUES = tuple(value for value, _label in DeliveryStatus.choices)

DEFAULT_CHANNEL_ENABLED = {
    Channel.IN_APP: True,
    Channel.EMAIL: False,
    Channel.SMS: False,
}
