"""Translate inventory-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.inventory import errors


class InventoryAPIException(APIException):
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


_PERMISSION_MESSAGE = "You do not have permission for this inventory operation."
_NOT_FOUND_MESSAGE = "The requested inventory resource does not exist."
_INTEGRITY_MESSAGE = "The inventory record failed an integrity check."
_GENERIC_MESSAGE = "The inventory operation could not be completed."


def _build(code, message, status_code, field=None):
    return InventoryAPIException(
        code=code, message=message, status_code=status_code, field=field
    )


def map_inventory_exception(exc: Exception) -> InventoryAPIException | None:
    if not isinstance(exc, errors.InventoryError):
        return None
    if isinstance(exc, errors.InventoryPermissionDenied):
        return _build(exc.code, _PERMISSION_MESSAGE, status.HTTP_403_FORBIDDEN)
    if isinstance(exc, errors.InventoryNotFound):
        return _build(
            "inventory_not_found", _NOT_FOUND_MESSAGE, status.HTTP_404_NOT_FOUND
        )
    if isinstance(exc, errors.InvalidIdempotencyKey):
        return _build(exc.code, exc.message, status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, (errors.InvalidInventoryInput, errors.LotRequired, errors.LotNotAllowed)):
        return _build(
            exc.code, exc.message, status.HTTP_400_BAD_REQUEST, field=exc.field
        )
    if isinstance(exc, errors.InventoryIntegrityError):
        return _build(exc.code, _INTEGRITY_MESSAGE, status.HTTP_409_CONFLICT)
    if isinstance(
        exc,
        (
            errors.IdempotencyConflict,
            errors.InventoryConflict,
            errors.InsufficientStock,
            errors.InvalidStockState,
            errors.InventoryItemInUse,
        ),
    ):
        return _build(
            exc.code, exc.message, status.HTTP_409_CONFLICT, field=exc.field
        )
    if isinstance(exc, errors.InventoryError):
        return _build("inventory_error", _GENERIC_MESSAGE, status.HTTP_409_CONFLICT)
    return None


def raise_inventory_exception(exc: Exception):
    mapped = map_inventory_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_inventory_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.InventoryError as exc:
        raise_inventory_exception(exc)
