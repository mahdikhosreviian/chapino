"""Typed errors for the minimal audit trail."""


class AuditError(Exception):
    """Base class for controlled audit failures."""

    code = "audit_error"
    default_message = "Audit operation failed."

    def __init__(self, message: str | None = None):
        self.message = message or self.default_message
        super().__init__(self.message)


class InvalidAuditPayload(AuditError):
    code = "invalid_audit_payload"
    default_message = "Audit payload is invalid."
