"""Typed domain errors for Sprint 8 support services."""

from __future__ import annotations


class SupportError(Exception):
    code = "support_error"
    default_message = "Support operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class SupportPermissionDenied(SupportError):
    code = "support_permission_denied"
    default_message = "You do not have permission for this support operation."


class SupportNotFound(SupportError):
    code = "support_not_found"
    default_message = "The requested support resource does not exist."


class InvalidSupportInput(SupportError):
    code = "invalid_support_input"
    default_message = "Support input is invalid."


class SupportConflict(SupportError):
    code = "support_conflict"
    default_message = "The support operation conflicts with the current state."


class SupportIntegrityError(SupportError):
    code = "support_integrity_error"
    default_message = "The support record failed an integrity check."


class InvalidSupportAttachment(SupportError):
    code = "invalid_support_attachment"
    default_message = "The attachment is invalid or not allowed."
