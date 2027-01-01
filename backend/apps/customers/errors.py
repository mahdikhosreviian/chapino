"""Typed domain errors for Sprint 8 CRM and organization services."""

from __future__ import annotations


class CustomerError(Exception):
    code = "customer_error"
    default_message = "Customer operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class CustomerPermissionDenied(CustomerError):
    code = "customer_permission_denied"
    default_message = "You do not have permission for this customer operation."


class CustomerNotFound(CustomerError):
    code = "customer_not_found"
    default_message = "The requested customer resource does not exist."


class InvalidCustomerInput(CustomerError):
    code = "invalid_customer_input"
    default_message = "Customer input is invalid."


class CustomerConflict(CustomerError):
    code = "customer_conflict"
    default_message = "The customer operation conflicts with the current state."


class CustomerIntegrityError(CustomerError):
    code = "customer_integrity_error"
    default_message = "The customer record failed an integrity check."


class CreditUnavailable(CustomerError):
    code = "credit_unavailable"
    default_message = "Customer credit is not enabled."
