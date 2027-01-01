"""Translate support-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.support import errors


class SupportAPIException(APIException):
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


def _build(code, message, status_code, field=None):
    return SupportAPIException(
        code=code,
        message=message,
        status_code=status_code,
        field=field,
    )


def map_support_exception(exc: Exception):
    if not isinstance(exc, errors.SupportError):
        return None
    if isinstance(exc, errors.SupportPermissionDenied):
        return _build(
            "support_permission_denied",
            "You do not have permission for this support operation.",
            status.HTTP_403_FORBIDDEN,
        )
    if isinstance(exc, errors.SupportNotFound):
        return _build(
            "support_not_found",
            "The requested support resource does not exist.",
            status.HTTP_404_NOT_FOUND,
        )
    if isinstance(exc, (errors.InvalidSupportInput, errors.InvalidSupportAttachment)):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, (errors.SupportConflict, errors.SupportIntegrityError)):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    return _build(
        "support_error",
        "The support operation could not be completed.",
        status.HTTP_409_CONFLICT,
    )


def raise_support_exception(exc: Exception):
    mapped = map_support_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_support_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.SupportError as exc:
        raise_support_exception(exc)
