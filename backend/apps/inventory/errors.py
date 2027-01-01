"""Typed domain errors for the Inventory application."""

from __future__ import annotations


class InventoryError(Exception):
    code = "inventory_error"
    default_message = "Inventory operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class InventoryPermissionDenied(InventoryError):
    code = "inventory_permission_denied"
    default_message = "You do not have permission for this inventory operation."


class InventoryNotFound(InventoryError):
    code = "inventory_not_found"
    default_message = "The requested inventory resource does not exist."


class InvalidInventoryInput(InventoryError):
    code = "invalid_inventory_input"
    default_message = "Inventory input is invalid."


class InvalidIdempotencyKey(InventoryError):
    code = "invalid_idempotency_key"
    default_message = "An Idempotency-Key header is required."


class IdempotencyConflict(InventoryError):
    code = "idempotency_conflict"
    default_message = "The idempotency key was reused with a different request."


class InventoryIntegrityError(InventoryError):
    code = "inventory_integrity_error"
    default_message = "The inventory record failed an integrity check."


class InventoryConflict(InventoryError):
    code = "inventory_conflict"
    default_message = "The inventory operation conflicts with the current state."


class InsufficientStock(InventoryConflict):
    code = "insufficient_stock"
    default_message = "Insufficient available stock for this operation."


class InvalidStockState(InventoryConflict):
    code = "invalid_stock_state"
    default_message = "The stock record is not in a valid state for this operation."


class InventoryItemInUse(InventoryConflict):
    code = "inventory_item_in_use"
    default_message = "The inventory item is in use and cannot be changed this way."


class LotRequired(InvalidInventoryInput):
    code = "lot_required"
    default_message = "A lot is required for this material."


class LotNotAllowed(InvalidInventoryInput):
    code = "lot_not_allowed"
    default_message = "A lot is not valid for this material."
