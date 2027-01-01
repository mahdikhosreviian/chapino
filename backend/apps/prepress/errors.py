"""Typed domain errors for the Prepress application."""

from __future__ import annotations


class PrepressError(Exception):
    code = "prepress_error"
    default_message = "Prepress operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class PrepressPermissionDenied(PrepressError):
    code = "prepress_permission_denied"
    default_message = "You do not have permission for this prepress operation."


class PrepressNotFound(PrepressError):
    code = "prepress_not_found"
    default_message = "The requested prepress resource does not exist."


class InvalidPrepressInput(PrepressError):
    code = "invalid_prepress_input"
    default_message = "Prepress input is invalid."


class InvalidIdempotencyKey(PrepressError):
    code = "invalid_idempotency_key"
    default_message = "An Idempotency-Key header is required."


class IdempotencyConflict(PrepressError):
    code = "idempotency_conflict"
    default_message = "The idempotency key was reused with a different request."


class PrepressConflict(PrepressError):
    code = "prepress_conflict"
    default_message = "The prepress operation conflicts with the current state."


class PrepressIntegrityError(PrepressError):
    code = "prepress_integrity_error"
    default_message = "The prepress record failed an integrity check."


class ApprovalVersionNotCurrent(PrepressConflict):
    code = "approval_version_not_current"
    default_message = "Only the current file version can be approved."


class ApprovalAlreadyActive(PrepressConflict):
    code = "approval_already_active"
    default_message = "This file version already has an active approval."


class ApprovalBlockedByInspection(PrepressConflict):
    code = "approval_blocked_by_inspection"
    default_message = (
        "The file version cannot be approved while inspection issues or a "
        "revision request are open."
    )


class ProcessingNotReady(PrepressConflict):
    code = "processing_not_ready"
    default_message = "The file version has not completed processing."


class ProductionNotReady(PrepressConflict):
    code = "production_not_ready"
    default_message = "The order is not ready for production."

    def __init__(self, blockers=None, message: str | None = None):
        self.blockers = list(blockers or [])
        super().__init__(message or self.default_message)
