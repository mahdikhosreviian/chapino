"""Translate CRM domain failures into safe DRF API errors."""

from __future__ import annotations

from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.customers import errors


class GroupInUse(APIException):
    status_code = 409
    default_code = "group_in_use"
    default_detail = _(
        "This customer group is assigned to customers and cannot be deleted."
    )


class CustomerAPIException(APIException):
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
    return CustomerAPIException(
        code=code, message=message, status_code=status_code, field=field
    )


def map_customer_exception(exc: Exception):
    if not isinstance(exc, errors.CustomerError):
        return None
    if isinstance(exc, errors.CreditUnavailable):
        return _build(
            "credit_unavailable",
            "Customer credit is not enabled.",
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if isinstance(exc, errors.CustomerPermissionDenied):
        return _build(
            "customer_permission_denied",
            "You do not have permission for this customer operation.",
            status.HTTP_403_FORBIDDEN,
        )
    if isinstance(exc, errors.CustomerNotFound):
        return _build(
            "customer_not_found",
            exc.message,
            status.HTTP_404_NOT_FOUND,
        )
    if isinstance(exc, errors.InvalidCustomerInput):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.CustomerConflict):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.CustomerIntegrityError):
        return _build(
            exc.code,
            "The customer record failed an integrity check.",
            status.HTTP_409_CONFLICT,
        )
    return _build(
        "customer_error",
        "The customer operation could not be completed.",
        status.HTTP_409_CONFLICT,
    )


def raise_customer_exception(exc: Exception):
    mapped = map_customer_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_customer_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.CustomerError as exc:
        raise_customer_exception(exc)
