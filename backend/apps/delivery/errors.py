"""Typed domain errors for the Delivery application."""

from __future__ import annotations


class DeliveryError(Exception):
    code = "delivery_error"
    default_message = "Delivery operation failed."

    def __init__(
        self,
        message: str | None = None,
        *,
        field: str | None = None,
        blockers=None,
    ):
        self.message = message or self.default_message
        self.field = field
        self.blockers = blockers or []
        super().__init__(self.message)


class DeliveryPermissionDenied(DeliveryError):
    code = "delivery_permission_denied"
    default_message = "You do not have permission for this delivery operation."


class DeliveryNotFound(DeliveryError):
    code = "delivery_not_found"
    default_message = "The requested delivery resource does not exist."


class InvalidDeliveryInput(DeliveryError):
    code = "invalid_delivery_input"
    default_message = "Delivery input is invalid."


class InvalidIdempotencyKey(DeliveryError):
    code = "invalid_idempotency_key"
    default_message = "An Idempotency-Key header is required."


class IdempotencyConflict(DeliveryError):
    code = "idempotency_conflict"
    default_message = "The idempotency key was reused with a different request."


class DeliveryIntegrityError(DeliveryError):
    code = "delivery_integrity_error"
    default_message = "The delivery record failed an integrity check."


class DeliveryConflict(DeliveryError):
    code = "delivery_conflict"
    default_message = "The delivery operation conflicts with the current state."


class InvalidDeliveryState(DeliveryConflict):
    code = "invalid_delivery_state"
    default_message = "The shipment is not in a valid state for this operation."


class DeliveryNotReady(DeliveryConflict):
    code = "delivery_not_ready"
    default_message = "The order is not ready for delivery."

    def __init__(self, message: str | None = None, *, blockers=None, field=None):
        super().__init__(message, field=field, blockers=blockers)
