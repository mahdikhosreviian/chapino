"""Translate production-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.production import errors


class ProductionAPIException(APIException):
    def __init__(
        self,
        *,
        code: str,
        message: str,
        status_code: int,
        field: str | None = None,
        extra: dict | None = None,
    ):
        self.status_code = status_code
        self.default_code = code
        if extra:
            detail = {"message": message, **extra}
        elif field:
            detail = {field: [message]}
        else:
            detail = message
        super().__init__(detail=detail)


_PERMISSION_MESSAGE = "You do not have permission for this production operation."
_NOT_FOUND_MESSAGE = "The requested production resource does not exist."
_INTEGRITY_MESSAGE = "The production record failed an integrity check."
_GENERIC_MESSAGE = "The production operation could not be completed."


def _build(code, message, status_code, field=None, extra=None):
    return ProductionAPIException(
        code=code,
        message=message,
        status_code=status_code,
        field=field,
        extra=extra,
    )


def map_production_exception(exc: Exception) -> ProductionAPIException | None:
    if not isinstance(exc, errors.ProductionError):
        return None
    if isinstance(exc, errors.ProductionPermissionDenied):
        return _build(
            exc.code, _PERMISSION_MESSAGE, status.HTTP_403_FORBIDDEN
        )
    if isinstance(exc, errors.ProductionNotFound):
        return _build(
            "production_not_found", _NOT_FOUND_MESSAGE, status.HTTP_404_NOT_FOUND
        )
    if isinstance(exc, errors.InvalidIdempotencyKey):
        return _build(exc.code, exc.message, status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, errors.InvalidProductionInput):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.ProductionIntegrityError):
        return _build(exc.code, _INTEGRITY_MESSAGE, status.HTTP_409_CONFLICT)
    if isinstance(exc, errors.ProductionNotReady):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
            extra={"blockers": exc.blockers},
        )
    if isinstance(
        exc,
        (
            errors.IdempotencyConflict,
            errors.ProductionConflict,
            errors.InvalidProductionState,
            errors.ProductionReadinessChanged,
            errors.ProductionStageBlocked,
            errors.QualityCheckRequired,
        ),
    ):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.ProductionError):
        return _build("production_error", _GENERIC_MESSAGE, status.HTTP_409_CONFLICT)
    return None


def raise_production_exception(exc: Exception):
    mapped = map_production_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_production_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.ProductionError as exc:
        raise_production_exception(exc)
