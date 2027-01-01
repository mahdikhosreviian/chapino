"""Translate purchasing-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.purchasing import errors


class PurchasingAPIException(APIException):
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


_PERMISSION_MESSAGE = "You do not have permission for this purchasing operation."
_NOT_FOUND_MESSAGE = "The requested purchasing resource does not exist."
_INTEGRITY_MESSAGE = "The purchasing record failed an integrity check."
_GENERIC_MESSAGE = "The purchasing operation could not be completed."


def _build(code, message, status_code, field=None, extra=None):
    return PurchasingAPIException(
        code=code,
        message=message,
        status_code=status_code,
        field=field,
        extra=extra,
    )


def map_purchasing_exception(exc: Exception) -> PurchasingAPIException | None:
    if not isinstance(exc, errors.PurchasingError):
        return None
    if isinstance(exc, errors.PurchasingPermissionDenied):
        return _build(exc.code, _PERMISSION_MESSAGE, status.HTTP_403_FORBIDDEN)
    if isinstance(exc, errors.PurchasingNotFound):
        return _build(
            "purchasing_not_found", _NOT_FOUND_MESSAGE, status.HTTP_404_NOT_FOUND
        )
    if isinstance(exc, errors.InvalidIdempotencyKey):
        return _build(exc.code, exc.message, status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, errors.InvalidPurchasingInput):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.PurchasingIntegrityError):
        return _build(exc.code, _INTEGRITY_MESSAGE, status.HTTP_409_CONFLICT)
    if isinstance(
        exc,
        (
            errors.IdempotencyConflict,
            errors.PurchasingConflict,
            errors.InvalidPurchasingState,
        ),
    ):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.PurchasingError):
        return _build("purchasing_error", _GENERIC_MESSAGE, status.HTTP_409_CONFLICT)
    return None


def raise_purchasing_exception(exc: Exception):
    mapped = map_purchasing_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_purchasing_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.PurchasingError as exc:
        raise_purchasing_exception(exc)
