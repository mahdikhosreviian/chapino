"""Typed domain errors for the Purchasing application."""

from __future__ import annotations


class PurchasingError(Exception):
    code = "purchasing_error"
    default_message = "Purchasing operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class PurchasingPermissionDenied(PurchasingError):
    code = "purchasing_permission_denied"
    default_message = "You do not have permission for this purchasing operation."


class PurchasingNotFound(PurchasingError):
    code = "purchasing_not_found"
    default_message = "The requested purchasing resource does not exist."


class InvalidPurchasingInput(PurchasingError):
    code = "invalid_purchasing_input"
    default_message = "Purchasing input is invalid."


class InvalidIdempotencyKey(PurchasingError):
    code = "invalid_idempotency_key"
    default_message = "An Idempotency-Key header is required."


class IdempotencyConflict(PurchasingError):
    code = "idempotency_conflict"
    default_message = "The idempotency key was reused with a different request."


class PurchasingIntegrityError(PurchasingError):
    code = "purchasing_integrity_error"
    default_message = "The purchasing record failed an integrity check."


class PurchasingConflict(PurchasingError):
    code = "purchasing_conflict"
    default_message = "The purchasing operation conflicts with the current state."


class InvalidPurchasingState(PurchasingConflict):
    code = "invalid_purchasing_state"
    default_message = "The purchasing record is not in a valid state for this operation."
