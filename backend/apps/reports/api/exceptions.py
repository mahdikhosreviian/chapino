"""Translate report-domain failures into safe DRF API errors."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.reports import errors


class ReportAPIException(APIException):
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
    return ReportAPIException(
        code=code,
        message=message,
        status_code=status_code,
        field=field,
    )


def map_report_exception(exc: Exception):
    if not isinstance(exc, errors.ReportError):
        return None
    if isinstance(exc, errors.ReportPermissionDenied):
        return _build(
            "report_permission_denied",
            "You do not have permission for this report operation.",
            status.HTTP_403_FORBIDDEN,
        )
    if isinstance(exc, errors.ReportNotFound):
        return _build(
            "report_not_found",
            "The requested report resource does not exist.",
            status.HTTP_404_NOT_FOUND,
        )
    if isinstance(exc, errors.InvalidReportInput):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_400_BAD_REQUEST,
            field=exc.field,
        )
    if isinstance(exc, errors.ReportFormatUnavailable):
        return _build(
            "export_format_unavailable",
            "The requested export format is unavailable.",
            status.HTTP_400_BAD_REQUEST,
            field="export_format",
        )
    if isinstance(exc, errors.ReportConflict):
        return _build(
            exc.code,
            exc.message,
            status.HTTP_409_CONFLICT,
            field=exc.field,
        )
    if isinstance(exc, errors.ReportIntegrityError):
        return _build(
            "report_integrity_error",
            "The report record failed an integrity check.",
            status.HTTP_409_CONFLICT,
        )
    return _build(
        "report_error",
        "The report operation could not be completed.",
        status.HTTP_409_CONFLICT,
    )


def raise_report_exception(exc: Exception):
    mapped = map_report_exception(exc)
    if mapped is not None:
        raise mapped from exc
    raise exc


def call_report_service(func, /, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except errors.ReportError as exc:
        raise_report_exception(exc)
