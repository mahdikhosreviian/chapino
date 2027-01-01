"""Typed domain errors for the Orders application."""

from __future__ import annotations


class OrderError(Exception):
    code = "order_error"
    default_message = "Order operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class OrderPermissionDenied(OrderError):
    code = "order_permission_denied"
    default_message = "You do not have permission for this order operation."


class OrderOwnershipError(OrderError):
    code = "order_not_found"
    default_message = "The requested order does not exist."


class OrderNotFound(OrderOwnershipError):
    pass


class InvalidOrderInput(OrderError):
    code = "invalid_order_input"
    default_message = "Order input is invalid."


class InvalidIdempotencyKey(OrderError):
    code = "invalid_idempotency_key"
    default_message = "An Idempotency-Key header is required."


class IdempotencyConflict(OrderError):
    code = "idempotency_conflict"
    default_message = "The idempotency key was reused with a different request."


class QuoteNotConvertible(OrderError):
    code = "quote_not_convertible"
    default_message = "The quote is not eligible for order conversion."


class QuoteNotFound(OrderError):
    code = "quote_not_found"
    default_message = "The requested quote does not exist."


class QuoteApprovalRequired(OrderError):
    code = "quote_approval_required"
    default_message = (
        "Priced revisions require customer acceptance of the new quote."
    )


class QuoteExpired(OrderError):
    code = "quote_expired"
    default_message = "The quote validity window has ended."


class QuoteAlreadyConverted(OrderError):
    code = "quote_already_converted"
    default_message = "The quote has already been converted or used."


class QuoteIntegrityError(OrderError):
    code = "quote_integrity_error"
    default_message = "The quote failed an integrity check."


class InvalidOrderTransition(OrderError):
    code = "invalid_order_transition"
    default_message = "The order status transition is not allowed."


class TransitionNotEnabled(OrderError):
    code = "transition_not_enabled"
    default_message = "The order status transition is not enabled."


class OrderNotRevisable(OrderError):
    code = "order_not_revisable"
    default_message = "The order cannot be revised in its current status."


class RevisionConflict(OrderError):
    code = "revision_conflict"
    default_message = "The order revision conflict could not be resolved."


class CancellationNotAllowed(OrderError):
    code = "cancellation_not_allowed"
    default_message = "Cancellation is not allowed for this order."


class ProductionStartedCancellationForbidden(OrderError):
    code = "production_started_cancellation_forbidden"
    default_message = (
        "Production has started; ordinary cancellation is forbidden."
    )


class CancellationRequestExists(OrderError):
    code = "cancellation_request_exists"
    default_message = "A pending cancellation request already exists."


class OrderIntegrityError(OrderError):
    code = "order_integrity_error"
    default_message = "The order record failed an integrity check."


class OrderConflict(OrderError):
    code = "order_conflict"
    default_message = "The order operation conflicts with existing data."
