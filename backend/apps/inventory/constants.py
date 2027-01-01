"""Constants for the Sprint 6 Inventory domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

MAX_CODE_LENGTH = 64
MAX_NAME_LENGTH = 200
MAX_UNIT_LENGTH = 32
MAX_REASON_LENGTH = 4000
MAX_REQUEST_ID_LENGTH = 64
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8
MAX_IDEMPOTENCY_OPERATION_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_ID_LENGTH = 128
MAX_REFERENCE_TYPE_LENGTH = 64
MAX_LOT_CODE_LENGTH = 100
MAX_DESCRIPTION_LENGTH = 4000

HASH_REGEX = r"^[0-9a-f]{64}$"
CODE_REGEX = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)

QUANTITY_MAX_DIGITS = 18
QUANTITY_DECIMAL_PLACES = 3

INVENTORY_PERMISSIONS = {
    "view": "inventory.view_inventory",
    "manage_setup": "inventory.manage_inventory_setup",
    "move_stock": "inventory.move_stock",
    "adjust_stock": "inventory.adjust_stock",
    "reserve_stock": "inventory.reserve_stock",
    "consume_stock": "inventory.consume_stock",
}

OPERATION_CATEGORY_CREATE = "inventory.category.create"
OPERATION_CATEGORY_UPDATE = "inventory.category.update"
OPERATION_WAREHOUSE_CREATE = "inventory.warehouse.create"
OPERATION_WAREHOUSE_UPDATE = "inventory.warehouse.update"
OPERATION_LOCATION_CREATE = "inventory.location.create"
OPERATION_LOCATION_UPDATE = "inventory.location.update"
OPERATION_MATERIAL_CREATE = "inventory.material.create"
OPERATION_MATERIAL_UPDATE = "inventory.material.update"
OPERATION_LOT_CREATE = "inventory.lot.create"
OPERATION_LOT_UPDATE = "inventory.lot.update"
OPERATION_TRANSFER = "inventory.movement.transfer"
OPERATION_ADJUSTMENT_CREATE = "inventory.adjustment.create"
OPERATION_COUNT_CREATE = "inventory.stock_count.create"
OPERATION_COUNT_CONFIRM = "inventory.stock_count.confirm"
OPERATION_RESERVATION_CREATE = "inventory.reservation.create"
OPERATION_RESERVATION_RELEASE = "inventory.reservation.release"
OPERATION_CONSUME = "inventory.material.consume"


class MovementType(models.TextChoices):
    RECEIPT = "receipt", _("Receipt")
    ISSUE = "issue", _("Issue")
    TRANSFER_IN = "transfer_in", _("Transfer in")
    TRANSFER_OUT = "transfer_out", _("Transfer out")
    ADJUSTMENT_IN = "adjustment_in", _("Adjustment in")
    ADJUSTMENT_OUT = "adjustment_out", _("Adjustment out")
    REVERSAL = "reversal", _("Reversal")


POSITIVE_MOVEMENT_TYPES = frozenset(
    {
        MovementType.RECEIPT,
        MovementType.TRANSFER_IN,
        MovementType.ADJUSTMENT_IN,
    }
)
NEGATIVE_MOVEMENT_TYPES = frozenset(
    {
        MovementType.ISSUE,
        MovementType.TRANSFER_OUT,
        MovementType.ADJUSTMENT_OUT,
    }
)


class ReservationStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    PARTIALLY_CONSUMED = "partially_consumed", _("Partially consumed")
    CONSUMED = "consumed", _("Consumed")
    RELEASED = "released", _("Released")


class StockCountStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    CONFIRMED = "confirmed", _("Confirmed")
    CANCELLED = "cancelled", _("Cancelled")
