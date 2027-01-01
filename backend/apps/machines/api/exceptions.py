"""Translate machine-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.machines import errors


class MachineAPIException(APIException):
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


_PERMISSION_MESSAGE = "You do not have permission for this machine operation."
_NOT_FOUND_MESSAGE = "The requested machine resource does not exist."
_INTEGRITY_MESSAGE = "The machine record failed an integrity check."
_GENERIC_MESSAGE = "The machine operation could not be completed."


def _build(code, message, status_code, field=None):
    return MachineAPIException(
        code=code, message=message, status_code=status_code, field=field
    )


def map_machine_exception(exc: Exception) -> MachineAPIException | None:
    if not isinstance(exc, errors.MachineError):
        return None
    if isinstance(exc, errors.MachinePermissionDenied):
        return _build(exc.code, _PERMISSION_MESSAGE, status.HTTP_403_FORBIDDEN)
    if isinstance(exc, errors.MachineNotFound):
        return _build(
            "machine_not_found", _NOT_FOUND_MESSAGE, status.HTTP_404_NOT_FOUND
        )
    if isinstance(exc, errors.InvalidIdempotencyKey):
        return _build(exc.code, exc.message, status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, errors.InvalidMachineInput):
        return _build(
            exc.code, exc.message, status.HTTP_400_BAD_REQUEST, field=exc.field
        )
    if isinstance(exc, errors.MachineIntegrityError):
        return _build(exc.code, _INTEGRITY_MESSAGE, status.HTTP_409_CONFLICT)
    if isinstance(
        exc,
        (
            errors.IdempotencyConflict,
            errors.MachineConflict,
            errors.MachineUnavailable,
            errors.MachineNotCompatible,
            errors.OperatorNotAuthorized,
            errors.MachineStateError,
        ),
    ):
        return _build(
            exc.code, exc.message, status.HTTP_409_CONFLICT, field=exc.field
        )
    if isinstance(exc, errors.MachineError):
        return _build("machine_error", _GENERIC_MESSAGE, status.HTTP_409_CONFLICT)
    return None


def raise_machine_exception(exc: Exception):
    mapped = map_machine_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_machine_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.MachineError as exc:
        raise_machine_exception(exc)
