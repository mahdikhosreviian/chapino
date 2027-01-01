"""Typed domain errors for the Finance application."""

from __future__ import annotations


class FinanceError(Exception):
    code = "finance_error"
    default_message = "Finance operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class FinancePermissionDenied(FinanceError):
    code = "finance_permission_denied"
    default_message = "You do not have permission for this finance operation."


class FinanceNotFound(FinanceError):
    code = "finance_not_found"
    default_message = "The requested finance resource does not exist."


class InvalidFinanceInput(FinanceError):
    code = "invalid_finance_input"
    default_message = "Finance input is invalid."


class InvalidIdempotencyKey(FinanceError):
    code = "invalid_idempotency_key"
    default_message = "An Idempotency-Key header is required."


class IdempotencyConflict(FinanceError):
    code = "idempotency_conflict"
    default_message = "The idempotency key was reused with a different request."


class FinanceIntegrityError(FinanceError):
    code = "finance_integrity_error"
    default_message = "The finance record failed an integrity check."


class FinanceConflict(FinanceError):
    code = "finance_conflict"
    default_message = "The finance operation conflicts with the current state."


class InvalidFinanceState(FinanceConflict):
    code = "invalid_finance_state"
    default_message = "The finance record is not in a valid state for this operation."


class PaymentGatewayError(FinanceError):
    code = "payment_gateway_error"
    default_message = "The payment gateway operation failed."


class PaymentGatewayUnavailable(PaymentGatewayError):
    code = "payment_gateway_unavailable"
    default_message = (
        "No verified payment gateway is configured; online payment operations "
        "are unavailable."
    )


class PaymentCallbackRejected(FinanceConflict):
    code = "invalid_payment_callback"
    default_message = "The payment callback could not be verified."


class PaymentAmountMismatch(PaymentCallbackRejected):
    code = "payment_amount_mismatch"
    default_message = (
        "The verified gateway amount or currency does not match the payment."
    )
