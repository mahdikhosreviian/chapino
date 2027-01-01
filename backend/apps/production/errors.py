"""Typed domain errors for the Production application."""

from __future__ import annotations


class ProductionError(Exception):
    code = "production_error"
    default_message = "Production operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class ProductionPermissionDenied(ProductionError):
    code = "production_permission_denied"
    default_message = "You do not have permission for this production operation."


class ProductionNotFound(ProductionError):
    code = "production_not_found"
    default_message = "The requested production resource does not exist."


class InvalidProductionInput(ProductionError):
    code = "invalid_production_input"
    default_message = "Production input is invalid."


class InvalidIdempotencyKey(ProductionError):
    code = "invalid_idempotency_key"
    default_message = "An Idempotency-Key header is required."


class IdempotencyConflict(ProductionError):
    code = "idempotency_conflict"
    default_message = "The idempotency key was reused with a different request."


class ProductionIntegrityError(ProductionError):
    code = "production_integrity_error"
    default_message = "The production record failed an integrity check."


class ProductionConflict(ProductionError):
    code = "production_conflict"
    default_message = "The production operation conflicts with the current state."


class InvalidProductionState(ProductionConflict):
    code = "invalid_production_state"
    default_message = "The production record is not in a valid state for this operation."


class ProductionReadinessChanged(ProductionConflict):
    code = "production_readiness_changed"
    default_message = (
        "The approved file versions changed after the production job was created."
    )


class ProductionNotReady(ProductionConflict):
    code = "production_not_ready"
    default_message = "The order is not ready for production."

    def __init__(self, blockers=None, message: str | None = None, field: str | None = None):
        self.blockers = list(blockers or [])
        super().__init__(message or self.default_message, field=field)


class ProductionStageBlocked(ProductionConflict):
    code = "production_stage_blocked"
    default_message = "The production stage cannot proceed while blocked."


class QualityCheckRequired(ProductionConflict):
    code = "quality_check_required"
    default_message = "A required quality check has not passed for this stage."
