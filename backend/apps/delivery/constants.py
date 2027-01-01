"""Constants for the Sprint 7 Delivery domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

CURRENCY_TOMAN = "TOM"
MAX_CODE_LENGTH = 64
MAX_NAME_LENGTH = 200
MAX_PHONE_LENGTH = 32
MAX_EMAIL_LENGTH = 254
MAX_URL_TEMPLATE_LENGTH = 500
MAX_DESCRIPTION_LENGTH = 4000
MAX_NOTES_LENGTH = 4000
MAX_REASON_LENGTH = 4000
MAX_TRACKING_CODE_LENGTH = 128
MAX_REQUEST_ID_LENGTH = 64
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MAX_IDEMPOTENCY_OPERATION_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_ID_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8
MAX_PROVINCE_LENGTH = 100
MAX_CITY_LENGTH = 100
MAX_POSTAL_CODE_LENGTH = 10
MAX_ADDRESS_LINE_LENGTH = 1000

HASH_REGEX = r"^[0-9a-f]{64}$"
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)
SHIPMENT_NUMBER_REGEX = r"^SHP-[0-9A-F]{32}$"
QUANTITY_MAX_DIGITS = 18
QUANTITY_DECIMAL_PLACES = 3

DELIVERY_PERMISSIONS = {
    "view": "delivery.view_shipment",
    "manage_setup": "delivery.manage_shipping_setup",
    "manage_shipment": "delivery.manage_shipment",
    "execute": "delivery.execute_delivery",
    "confirm": "delivery.confirm_delivery",
}

OPERATION_PROVIDER_CREATE = "delivery.shipping_provider.create"
OPERATION_PROVIDER_UPDATE = "delivery.shipping_provider.update"
OPERATION_RATE_CREATE = "delivery.shipping_rate.create"
OPERATION_RATE_UPDATE = "delivery.shipping_rate.update"
OPERATION_SHIPMENT_CREATE = "delivery.shipment.create"
OPERATION_SHIPMENT_CANCEL = "delivery.shipment.cancel"
OPERATION_SHIPMENT_DISPATCH = "delivery.shipment.dispatch"
OPERATION_SHIPMENT_IN_TRANSIT = "delivery.shipment.in_transit"
OPERATION_SHIPMENT_FAIL = "delivery.shipment.fail"
OPERATION_SHIPMENT_CONFIRM = "delivery.shipment.confirm"

TERMINAL_SHIPMENT_STATUSES = frozenset({"delivered", "failed", "cancelled"})
REJECTED_ORDER_STATUSES = frozenset({"cancelled", "rejected", "refunded"})


class ShippingProviderType(models.TextChoices):
    COURIER = "courier", _("Courier")
    FREIGHT = "freight", _("Freight")
    POSTAL = "postal", _("Postal")
    OTHER = "other", _("Other")


class DeliveryMethod(models.TextChoices):
    PICKUP = "pickup", _("Pickup")
    COURIER = "courier", _("Courier")
    FREIGHT = "freight", _("Freight")


class ShipmentStatus(models.TextChoices):
    PLANNED = "planned", _("Planned")
    DISPATCHED = "dispatched", _("Dispatched")
    IN_TRANSIT = "in_transit", _("In transit")
    DELIVERED = "delivered", _("Delivered")
    FAILED = "failed", _("Failed")
    CANCELLED = "cancelled", _("Cancelled")
