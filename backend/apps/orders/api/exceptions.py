"""Translate order-domain failures into safe DRF API errors.

Stable codes and non-sensitive messages are used. Internal state, stack traces,
audit data and other customers' data are never placed in API responses.
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.orders import errors


class OrderAPIException(APIException):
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


_PERMISSION_MESSAGE = "You do not have permission for this order operation."
_NOT_FOUND_MESSAGE = "The requested order does not exist."
_INTEGRITY_MESSAGE = "The order record failed an integrity check."
_GENERIC_MESSAGE = "The order operation could not be completed."


def _build(
    code: str,
    message: str,
    status_code: int,
    field: str | None = None,
) -> OrderAPIException:
    return OrderAPIException(
        code=code,
        message=message,
        status_code=status_code,
        field=field,
    )


def map_order_exception(exc: Exception) -> OrderAPIException | None:
    if not isinstance(exc, errors.OrderError):
        return None

    if isinstance(exc, errors.OrderPermissionDenied):
        return _build(
            exc.code,
            _PERMISSION_MESSAGE,
            status.HTTP_403_FORBIDDEN,
        )
    if isinstance(exc, errors.OrderOwnershipError):
        return _build(
            "order_not_found",
            _NOT_FOUND_MESSAGE,
            status.HTTP_404_NOT_FOUND,
        )
    if isinstance(exc, errors.QuoteNotFound):
        return _build(
            "quote_not_found",
            "The requested quote does not exist.",
            status.HTTP_404_NOT_FOUND,
        )
    if isinstance(exc, errors.InvalidIdempotencyKey):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
        )
    if isinstance(exc, errors.InvalidOrderInput):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.OrderIntegrityError):
        return _build(
            exc.code,
            _INTEGRITY_MESSAGE,
            status.HTTP_409_CONFLICT,
        )
    if isinstance(
        exc,
        (
            errors.IdempotencyConflict,
            errors.QuoteNotConvertible,
            errors.QuoteApprovalRequired,
            errors.QuoteExpired,
            errors.QuoteAlreadyConverted,
            errors.QuoteIntegrityError,
            errors.InvalidOrderTransition,
            errors.TransitionNotEnabled,
            errors.OrderNotRevisable,
            errors.RevisionConflict,
            errors.CancellationNotAllowed,
            errors.ProductionStartedCancellationForbidden,
            errors.CancellationRequestExists,
            errors.OrderConflict,
        ),
    ):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.OrderError):
        return _build(
            "order_error",
            _GENERIC_MESSAGE,
            status.HTTP_409_CONFLICT,
        )
    return None


def raise_order_exception(exc: Exception):
    mapped = map_order_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_order_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.OrderError as exc:
        raise_order_exception(exc)
