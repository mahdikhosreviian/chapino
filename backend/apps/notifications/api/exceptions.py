"""Translate notification-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.notifications import errors


class NotificationAPIException(APIException):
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
    return NotificationAPIException(
        code=code,
        message=message,
        status_code=status_code,
        field=field,
    )


def map_notification_exception(exc: Exception):
    if not isinstance(exc, errors.NotificationError):
        return None
    if isinstance(exc, errors.NotificationPermissionDenied):
        return _build(
            "notification_permission_denied",
            "You do not have permission for this notification operation.",
            status.HTTP_403_FORBIDDEN,
        )
    if isinstance(exc, errors.NotificationNotFound):
        return _build(
            "notification_not_found",
            "The requested notification resource does not exist.",
            status.HTTP_404_NOT_FOUND,
        )
    if isinstance(exc, (errors.InvalidNotificationInput, errors.InvalidNotificationTemplate)):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(
        exc,
        (
            errors.NotificationConflict,
            errors.NotificationTemplateInUse,
            errors.DeliveryRetryExhausted,
            errors.NotificationRecipientUnavailable,
        ),
    ):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.ChannelUnavailable):
        return _build(
            "channel_unavailable",
            "The notification channel is unavailable.",
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return _build(
        "notification_error",
        "The notification operation could not be completed.",
        status.HTTP_409_CONFLICT,
    )


def raise_notification_exception(exc: Exception):
    mapped = map_notification_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_notification_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.NotificationError as exc:
        raise_notification_exception(exc)
