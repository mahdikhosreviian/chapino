"""Typed domain errors for the Machines application."""

from __future__ import annotations


class MachineError(Exception):
    code = "machine_error"
    default_message = "Machine operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class MachinePermissionDenied(MachineError):
    code = "machine_permission_denied"
    default_message = "You do not have permission for this machine operation."


class MachineNotFound(MachineError):
    code = "machine_not_found"
    default_message = "The requested machine resource does not exist."


class InvalidMachineInput(MachineError):
    code = "invalid_machine_input"
    default_message = "Machine input is invalid."


class InvalidIdempotencyKey(MachineError):
    code = "invalid_idempotency_key"
    default_message = "An Idempotency-Key header is required."


class IdempotencyConflict(MachineError):
    code = "idempotency_conflict"
    default_message = "The idempotency key was reused with a different request."


class MachineIntegrityError(MachineError):
    code = "machine_integrity_error"
    default_message = "The machine record failed an integrity check."


class MachineConflict(MachineError):
    code = "machine_conflict"
    default_message = "The machine operation conflicts with the current state."


class MachineUnavailable(MachineConflict):
    code = "machine_unavailable"
    default_message = "The machine is not available for this operation."


class MachineNotCompatible(MachineConflict):
    code = "machine_not_compatible"
    default_message = "The machine is not compatible with the requested material or method."


class OperatorNotAuthorized(MachineConflict):
    code = "operator_not_authorized"
    default_message = "The operator is not authorized for this machine."


class MachineStateError(MachineConflict):
    code = "invalid_machine_state"
    default_message = "The machine record is not in a valid state for this operation."
