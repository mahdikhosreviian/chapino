"""Typed domain errors for Sprint 8 reports services."""

from __future__ import annotations


class ReportError(Exception):
    code = "report_error"
    default_message = "Report operation failed."

    def __init__(self, message: str | None = None, *, field: str | None = None):
        self.message = message or self.default_message
        self.field = field
        super().__init__(self.message)


class ReportPermissionDenied(ReportError):
    code = "report_permission_denied"
    default_message = "You do not have permission for this report operation."


class ReportNotFound(ReportError):
    code = "report_not_found"
    default_message = "The requested report resource does not exist."


class InvalidReportInput(ReportError):
    code = "invalid_report_input"
    default_message = "Report input is invalid."


class ReportFormatUnavailable(ReportError):
    code = "export_format_unavailable"
    default_message = "The requested export format is unavailable."


class ReportConflict(ReportError):
    code = "report_conflict"
    default_message = "The report operation conflicts with the current state."


class ReportIntegrityError(ReportError):
    code = "report_integrity_error"
    default_message = "The report record failed an integrity check."
