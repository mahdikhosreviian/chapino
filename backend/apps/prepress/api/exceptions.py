"""Translate prepress-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.prepress import errors


class PrepressAPIException(APIException):
    def __init__(
        self,
        *,
        code: str,
        message: str,
        status_code: int,
        field: str | None = None,
    ):
        self.status_code = status_code
        self.default_code = code
        detail = {field: [message]} if field else message
        super().__init__(detail=detail)


_PERMISSION_MESSAGE = "You do not have permission for this prepress operation."
_NOT_FOUND_MESSAGE = "The requested prepress resource does not exist."
_INTEGRITY_MESSAGE = "The prepress record failed an integrity check."
_GENERIC_MESSAGE = "The prepress operation could not be completed."


def _build(code, message, status_code, field=None):
    return PrepressAPIException(
        code=code, message=message, status_code=status_code, field=field
    )


def map_prepress_exception(exc: Exception) -> PrepressAPIException | None:
    if not isinstance(exc, errors.PrepressError):
        return None
    if isinstance(exc, errors.PrepressPermissionDenied):
        return _build(
            exc.code, _PERMISSION_MESSAGE, status.HTTP_403_FORBIDDEN
        )
    if isinstance(exc, errors.PrepressNotFound):
        return _build(
            "prepress_not_found", _NOT_FOUND_MESSAGE, status.HTTP_404_NOT_FOUND
        )
    if isinstance(exc, errors.InvalidIdempotencyKey):
        return _build(exc.code, exc.message, status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, errors.InvalidPrepressInput):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.PrepressIntegrityError):
        return _build(
            exc.code, _INTEGRITY_MESSAGE, status.HTTP_409_CONFLICT
        )
    if isinstance(
        exc,
        (
            errors.IdempotencyConflict,
            errors.PrepressConflict,
            errors.ApprovalVersionNotCurrent,
            errors.ApprovalAlreadyActive,
            errors.ApprovalBlockedByInspection,
            errors.ProcessingNotReady,
            errors.ProductionNotReady,
        ),
    ):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.PrepressError):
        return _build(
            "prepress_error", _GENERIC_MESSAGE, status.HTTP_409_CONFLICT
        )
    return None


def raise_prepress_exception(exc: Exception):
    mapped = map_prepress_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_prepress_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.PrepressError as exc:
        raise_prepress_exception(exc)
