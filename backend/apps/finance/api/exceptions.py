"""Translate finance-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.finance import errors


class FinanceAPIException(APIException):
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


_PERMISSION_MESSAGE = "You do not have permission for this finance operation."
_NOT_FOUND_MESSAGE = "The requested finance resource does not exist."
_INTEGRITY_MESSAGE = "The finance record failed an integrity check."
_GENERIC_MESSAGE = "The finance operation could not be completed."


def _build(code, message, status_code, field=None, extra=None):
    return FinanceAPIException(
        code=code,
        message=message,
        status_code=status_code,
        field=field,
        extra=extra,
    )


def map_finance_exception(exc: Exception) -> FinanceAPIException | None:
    if not isinstance(exc, errors.FinanceError):
        return None
    if isinstance(exc, errors.FinancePermissionDenied):
        return _build(exc.code, _PERMISSION_MESSAGE, status.HTTP_403_FORBIDDEN)
    if isinstance(exc, errors.FinanceNotFound):
        return _build(
            "finance_not_found", _NOT_FOUND_MESSAGE, status.HTTP_404_NOT_FOUND
        )
    if isinstance(exc, errors.InvalidIdempotencyKey):
        return _build(exc.code, exc.message, status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, errors.InvalidFinanceInput):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.PaymentGatewayUnavailable):
        return _build(
            exc.code, exc.message, status.HTTP_503_SERVICE_UNAVAILABLE
        )
    if isinstance(exc, errors.PaymentGatewayError):
        return _build(
            exc.code, exc.message, status.HTTP_503_SERVICE_UNAVAILABLE
        )
    if isinstance(exc, errors.PaymentCallbackRejected):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.FinanceIntegrityError):
        return _build(exc.code, _INTEGRITY_MESSAGE, status.HTTP_409_CONFLICT)
    if isinstance(
        exc,
        (
            errors.IdempotencyConflict,
            errors.FinanceConflict,
            errors.InvalidFinanceState,
        ),
    ):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.FinanceError):
        return _build("finance_error", _GENERIC_MESSAGE, status.HTTP_409_CONFLICT)
    return None


def raise_finance_exception(exc: Exception):
    mapped = map_finance_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_finance_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.FinanceError as exc:
        raise_finance_exception(exc)
