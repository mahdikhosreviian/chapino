"""Translate delivery-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.delivery import errors


class DeliveryAPIException(APIException):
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


_PERMISSION_MESSAGE = "You do not have permission for this delivery operation."
_NOT_FOUND_MESSAGE = "The requested delivery resource does not exist."
_INTEGRITY_MESSAGE = "The delivery record failed an integrity check."
_GENERIC_MESSAGE = "The delivery operation could not be completed."


def _build(code, message, status_code, field=None, extra=None):
    return DeliveryAPIException(
        code=code,
        message=message,
        status_code=status_code,
        field=field,
        extra=extra,
    )


def map_delivery_exception(exc: Exception) -> DeliveryAPIException | None:
    if not isinstance(exc, errors.DeliveryError):
        return None
    if isinstance(exc, errors.DeliveryPermissionDenied):
        return _build(exc.code, _PERMISSION_MESSAGE, status.HTTP_403_FORBIDDEN)
    if isinstance(exc, errors.DeliveryNotFound):
        return _build(
            "delivery_not_found", _NOT_FOUND_MESSAGE, status.HTTP_404_NOT_FOUND
        )
    if isinstance(exc, errors.InvalidIdempotencyKey):
        return _build(exc.code, exc.message, status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, errors.InvalidDeliveryInput):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.DeliveryNotReady):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
            extra={"blockers": exc.blockers},
        )
    if isinstance(exc, errors.DeliveryIntegrityError):
        return _build(exc.code, _INTEGRITY_MESSAGE, status.HTTP_409_CONFLICT)
    if isinstance(
        exc,
        (
            errors.IdempotencyConflict,
            errors.DeliveryConflict,
            errors.InvalidDeliveryState,
        ),
    ):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.DeliveryError):
        return _build("delivery_error", _GENERIC_MESSAGE, status.HTTP_409_CONFLICT)
    return None


def raise_delivery_exception(exc: Exception):
    mapped = map_delivery_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_delivery_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.DeliveryError as exc:
        raise_delivery_exception(exc)
