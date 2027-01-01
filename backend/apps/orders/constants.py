"""Constants for the Sprint 4 Orders domain.

Binding owner decisions 1-10 are encoded here: no guest ordering, integer Toman
currency, no tax/VAT, no default shipping charges, no reorder/multi-destination
or custom-order workflow, and no refund execution inside Orders.
"""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

CURRENCY_TOMAN = "TOM"
MAX_ORDER_NUMBER_LENGTH = 64
MAX_REQUEST_ID_LENGTH = 64
MAX_REASON_LENGTH = 2000
MAX_NOTE_LENGTH = 4000
MAX_TEXT_LENGTH = 4000
MAX_NAME_LENGTH = 150
MAX_PHONE_LENGTH = 20
MAX_EMAIL_LENGTH = 254
MAX_PROVINCE_LENGTH = 100
MAX_CITY_LENGTH = 100
MAX_POSTAL_CODE_LENGTH = 10
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8
HASH_REGEX = r"^[0-9a-f]{64}$"
ORDER_NUMBER_REGEX = r"^ORD-[0-9A-F]{32}$"
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)

ORDER_NUMBER_PREFIX = "ORD-"
ORDER_NUMBER_MAX_ATTEMPTS = 3


class OrderStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    AWAITING_QUOTE = "awaiting_quote", _("Awaiting quote")
    QUOTE_SENT = "quote_sent", _("Quote sent")
    AWAITING_CUSTOMER_APPROVAL = "awaiting_customer_approval", _(
        "Awaiting customer approval"
    )
    AWAITING_PAYMENT = "awaiting_payment", _("Awaiting payment")
    PAID = "paid", _("Paid")
    AWAITING_FILE = "awaiting_file", _("Awaiting file")
    PREPRESS_REVIEW = "prepress_review", _("Prepress review")
    AWAITING_FILE_REVISION = "awaiting_file_revision", _("Awaiting file revision")
    AWAITING_PRODUCTION = "awaiting_production", _("Awaiting production")
    IN_PRODUCTION = "in_production", _("In production")
    QUALITY_CONTROL = "quality_control", _("Quality control")
    READY_FOR_DELIVERY = "ready_for_delivery", _("Ready for delivery")
    SHIPPED = "shipped", _("Shipped")
    DELIVERED = "delivered", _("Delivered")
    COMPLETED = "completed", _("Completed")
    CANCELLATION_REQUESTED = "cancellation_requested", _("Cancellation requested")
    CANCELLED = "cancelled", _("Cancelled")
    REFUND_PENDING = "refund_pending", _("Refund pending")
    REFUNDED = "refunded", _("Refunded")
    ON_HOLD = "on_hold", _("On hold")
    REJECTED = "rejected", _("Rejected")


class OrderChannel(models.TextChoices):
    ONLINE = "online", _("Online")
    IN_PERSON = "in_person", _("In person")
    ADMIN_CREATED = "admin_created", _("Admin created")


class FulfillmentMode(models.TextChoices):
    DELIVERY = "delivery", _("Delivery")
    PICKUP = "pickup", _("Pickup")


class OrderItemKind(models.TextChoices):
    PRODUCT = "product", _("Product")
    SERVICE = "service", _("Service")


class RevisionType(models.TextChoices):
    INITIAL = "initial", _("Initial")
    METADATA = "metadata", _("Metadata")
    PRICED = "priced", _("Priced")


class CancellationRequestStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    APPROVED = "approved", _("Approved")
    REJECTED = "rejected", _("Rejected")
    WITHDRAWN = "withdrawn", _("Withdrawn")


class NoteVisibility(models.TextChoices):
    INTERNAL = "internal", _("Internal")
    CUSTOMER_VISIBLE = "customer_visible", _("Customer visible")


# Active Sprint 4 status vocabulary and state machine constants.
ACTIVE_STATUSES = frozenset(
    {
        OrderStatus.AWAITING_PAYMENT,
        OrderStatus.ON_HOLD,
        OrderStatus.CANCELLATION_REQUESTED,
        OrderStatus.CANCELLED,
    }
)

INITIAL_STATUS_BY_CHANNEL = {
    OrderChannel.ONLINE: OrderStatus.AWAITING_PAYMENT,
    OrderChannel.IN_PERSON: OrderStatus.AWAITING_PAYMENT,
    OrderChannel.ADMIN_CREATED: OrderStatus.AWAITING_PAYMENT,
}

PRE_PRODUCTION_CANCELLABLE_STATUSES = frozenset(
    {OrderStatus.AWAITING_PAYMENT, OrderStatus.ON_HOLD}
)

REVISABLE_ACTIVE_STATUSES = frozenset(
    {OrderStatus.AWAITING_PAYMENT, OrderStatus.ON_HOLD}
)

PRODUCTION_STARTED_STATUSES = frozenset(
    {
        OrderStatus.IN_PRODUCTION,
        OrderStatus.QUALITY_CONTROL,
        OrderStatus.READY_FOR_DELIVERY,
        OrderStatus.SHIPPED,
        OrderStatus.DELIVERED,
        OrderStatus.COMPLETED,
    }
)

CANCELLATION_FORBIDDEN_AFTER_PRODUCTION = PRODUCTION_STARTED_STATUSES

ORDER_PERMISSIONS = {
    "view": "orders.view_order",
    "convert": "orders.convert_pricequote",
    "change_status": "orders.change_orderstatus",
    "revise": "orders.revise_order",
    "add_note": "orders.add_ordernote",
    "request_cancellation": "orders.request_order_cancellation",
    "review_cancellation": "orders.review_order_cancellation",
}

OPERATION_ORDER_CONVERT_CUSTOMER = "order.convert.customer"
OPERATION_ORDER_CONVERT_STAFF = "order.convert.staff"
OPERATION_ORDER_TRANSITION = "order.transition"
OPERATION_ORDER_REVISION = "order.revision"
OPERATION_ORDER_NOTE = "order.note"
OPERATION_ORDER_CANCEL_REQUEST = "order.cancellation.request"
OPERATION_ORDER_CANCEL_WITHDRAW = "order.cancellation.withdraw"
OPERATION_ORDER_CANCEL_APPROVE = "order.cancellation.approve"
OPERATION_ORDER_CANCEL_REJECT = "order.cancellation.reject"

DEFAULT_ONLINE_FULFILLMENT = FulfillmentMode.DELIVERY
