"""Report parameter validation, JSON report access and CSV export services."""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import logging
import re
from datetime import date, datetime, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone

from apps.audit.services import record_audit, record_data_access
from apps.common.domain import clean_request_id
from apps.files.storage import (
    open_stored_file,
    remove_storage_key,
    save_bytes,
    storage_key_exists,
)
from apps.reports import constants, selectors
from apps.reports.errors import (
    InvalidReportInput,
    ReportConflict,
    ReportFormatUnavailable,
    ReportIntegrityError,
    ReportNotFound,
    ReportPermissionDenied,
)
from apps.reports.models import ReportExportJob

logger = logging.getLogger("chapino.reports")

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PERMS = constants.REPORT_PERMISSIONS


def _require_active(actor):
    if (
        actor is None
        or not getattr(actor, "pk", None)
        or not getattr(actor, "is_active", False)
    ):
        raise ReportPermissionDenied(
            "You do not have permission for this report operation."
        )
    return actor


def _require_staff_perms(actor, permissions):
    _require_active(actor)
    if not getattr(actor, "is_staff", False) or not all(
        actor.has_perm(permission) for permission in permissions
    ):
        raise ReportPermissionDenied(
            "You do not have permission for this report operation."
        )
    return actor


def report_required_permissions(report_code: str) -> tuple[str, ...]:
    definition = constants.REPORT_DEFINITIONS.get(report_code)
    if definition is None:
        raise ReportNotFound("The requested report does not exist.")
    permissions = [PERMS["view"]]
    permissions.extend(definition["additional_permissions"])
    return tuple(permissions)


def _parse_date(value, field: str) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value.strip()):
        raise InvalidReportInput(
            f"{field} must be a date in YYYY-MM-DD format.", field=field
        )
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise InvalidReportInput(
            f"{field} must be a valid date.", field=field
        ) from exc


def resolve_parameters(params=None) -> tuple[date, date]:
    params = params or {}
    raw_start = params.get("start_date")
    raw_end = params.get("end_date")
    today = timezone.localdate()
    if raw_start in (None, "") and raw_end in (None, ""):
        end_date = today
        start_date = end_date - timedelta(
            days=int(settings.REPORTS_DEFAULT_RANGE_DAYS) - 1
        )
    else:
        if raw_end in (None, ""):
            end_date = today
        else:
            end_date = _parse_date(raw_end, "end_date")
        if raw_start in (None, ""):
            start_date = end_date - timedelta(
                days=int(settings.REPORTS_DEFAULT_RANGE_DAYS) - 1
            )
        else:
            start_date = _parse_date(raw_start, "start_date")
    if start_date > end_date:
        raise InvalidReportInput(
            "start_date must not be after end_date.", field="start_date"
        )
    range_days = (end_date - start_date).days + 1
    if range_days > int(settings.REPORTS_MAX_RANGE_DAYS):
        raise InvalidReportInput(
            "The requested report date range exceeds the configured maximum.",
            field="end_date",
        )
    return start_date, end_date


def _report_envelope(report_code: str, start_date: date, end_date: date) -> dict:
    definition = constants.REPORT_DEFINITIONS.get(report_code)
    if definition is None:
        raise ReportNotFound("The requested report does not exist.")
    data = selectors.build_report_data(report_code, start_date, end_date)
    return {
        "report_code": report_code,
        "title": definition["title"],
        "description": definition["description"],
        "generated_at": timezone.now().isoformat(),
        "currency": constants.CURRENCY_TOMAN,
        "parameters": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
        "required_permissions": list(report_required_permissions(report_code)),
        "data": data,
    }


def build_report_payload(report_code: str, start_date: date, end_date: date) -> dict:
    return _report_envelope(report_code, start_date, end_date)


def catalog_for(actor) -> list[dict]:
    _require_staff_perms(actor, (PERMS["view"],))
    rows = []
    for code, definition in constants.REPORT_DEFINITIONS.items():
        rows.append(
            {
                "code": code,
                "title": definition["title"],
                "description": definition["description"],
                "required_permissions": list(report_required_permissions(code)),
                "default_range_days": int(settings.REPORTS_DEFAULT_RANGE_DAYS),
                "max_range_days": int(settings.REPORTS_MAX_RANGE_DAYS),
            }
        )
    return rows


def get_management_report(*, actor, report_code: str, params=None) -> dict:
    _require_active(actor)
    if report_code not in constants.REPORT_DEFINITIONS:
        raise ReportNotFound("The requested report does not exist.")
    _require_staff_perms(actor, (PERMS["view"],))
    _require_staff_perms(actor, report_required_permissions(report_code))
    start_date, end_date = resolve_parameters(params)
    return _report_envelope(report_code, start_date, end_date)


# --- Export jobs -------------------------------------------------------------


def _job_snapshot(job: ReportExportJob) -> dict:
    return {
        "report_code": job.report_code,
        "export_format": job.export_format,
        "parameters": job.parameters,
        "status": job.status,
        "result_filename": job.result_filename,
        "size_bytes": job.size_bytes,
        "checksum_sha256": job.checksum_sha256,
        "error_code": job.error_code,
    }


def _hash_request(payload: dict) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _lock_idempotency(requester_id, key: str) -> None:
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)",
            [f"report_export:{requester_id}:{key}"],
        )


def _validate_idempotency_key(key) -> str:
    if not isinstance(key, str) or not re.fullmatch(
        constants.IDEMPOTENCY_KEY_REGEX, key
    ):
        raise InvalidReportInput(
            "Idempotency-Key must be 8-128 characters of letters, digits, "
            "'.', '_', ':' or '-'.",
            field="idempotency_key",
        )
    return key


def create_export_job(
    *,
    actor,
    report_code: str,
    export_format: str,
    params=None,
    idempotency_key: str,
    request_id: str = "",
):
    _require_staff_perms(actor, (PERMS["export"],))
    if report_code not in constants.REPORT_DEFINITIONS:
        raise ReportNotFound("The requested report does not exist.")
    _require_staff_perms(actor, report_required_permissions(report_code))
    if export_format not in constants.EXPORT_FORMATS:
        raise InvalidReportInput("export_format is invalid.", field="export_format")
    if export_format not in constants.SUPPORTED_EXPORT_FORMATS:
        raise ReportFormatUnavailable(
            "The requested export format is unavailable."
        )
    start_date, end_date = resolve_parameters(params)
    idempotency_key = _validate_idempotency_key(idempotency_key)
    request_id = clean_request_id(request_id, InvalidReportInput)
    parameters = {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }
    request_hash = _hash_request(
        {
            "report_code": report_code,
            "export_format": export_format,
            "parameters": parameters,
        }
    )
    with transaction.atomic():
        _lock_idempotency(actor.pk, idempotency_key)
        existing = ReportExportJob.objects.filter(
            requested_by=actor, idempotency_key=idempotency_key
        ).first()
        if existing is not None:
            if not hmac.compare_digest(existing.request_hash, request_hash):
                raise ReportConflict(
                    "The idempotency key was reused with a different export request."
                )
            return existing, False
        job = ReportExportJob.objects.create(
            requested_by=actor,
            report_code=report_code,
            export_format=export_format,
            parameters=parameters,
            status=constants.ExportStatus.PENDING,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            request_id=request_id,
        )
        record_audit(
            action=constants.OPERATION_EXPORT_REQUESTED,
            entity_type="ReportExportJob",
            entity_id=str(job.id),
            actor=actor,
            request_id=request_id,
            before={},
            after=_job_snapshot(job),
        )
        transaction.on_commit(
            lambda job_id=job.id: _enqueue_export(job_id)
        )
        return job, True


def _enqueue_export(job_id) -> None:
    from .tasks import generate_report_export

    generate_report_export.delay(str(job_id))


def _flatten_csv(prefix: str, value, writer) -> None:
    if isinstance(value, dict):
        for key in sorted(value.keys()):
            child = f"{prefix}.{key}" if prefix else str(key)
            _flatten_csv(child, value[key], writer)
    elif isinstance(value, (list, tuple)):
        if not value:
            writer.writerow([prefix, "[]"])
            return
        for index, item in enumerate(value):
            _flatten_csv(f"{prefix}[{index}]", item, writer)
    elif value is None:
        writer.writerow([prefix, ""])
    elif isinstance(value, bool):
        writer.writerow([prefix, "true" if value else "false"])
    elif isinstance(value, float):
        raise ReportIntegrityError("Report output must not contain floats.")
    elif isinstance(value, (int, str)):
        writer.writerow([prefix, value])
    else:
        writer.writerow([prefix, str(value)])


def render_csv(payload: dict) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["path", "value"])
    _flatten_csv("", payload, writer)
    return buffer.getvalue().encode("utf-8")


def _claim_export(job_id):
    with transaction.atomic():
        try:
            job = ReportExportJob.objects.select_for_update().get(pk=job_id)
        except (ReportExportJob.DoesNotExist, ValidationError, ValueError, TypeError):
            return None
        if job.status != constants.ExportStatus.PENDING:
            return None
        job.status = constants.ExportStatus.PROCESSING
        job.started_at = timezone.now()
        job.save(update_fields=["status", "started_at", "updated_at"])
        return {
            "id": job.id,
            "report_code": job.report_code,
            "parameters": job.parameters or {},
            "request_id": job.request_id,
        }


def _mark_export_failed(job_id, request_id: str) -> None:
    now = timezone.now()
    try:
        with transaction.atomic():
            job = (
                ReportExportJob.objects.select_for_update()
                .select_related("requested_by")
                .filter(pk=job_id)
                .first()
            )
            if job is None or job.status != constants.ExportStatus.PROCESSING:
                return
            before = _job_snapshot(job)
            job.status = constants.ExportStatus.FAILED
            job.error_code = "export_generation_failed"
            job.error_message = "Report export generation failed."
            job.completed_at = now
            job.result_filename = ""
            job.storage_key = ""
            job.size_bytes = None
            job.checksum_sha256 = ""
            job.save()
            try:
                record_audit(
                    action=constants.OPERATION_EXPORT_FAILED,
                    entity_type="ReportExportJob",
                    entity_id=str(job.id),
                    actor=job.requested_by,
                    request_id=request_id,
                    before=before,
                    after=_job_snapshot(job),
                )
            except Exception:  # noqa: BLE001 - failure status is primary
                logger.warning(
                    "report.export.audit_failed",
                    extra={
                        "event": "report.export.audit_failed",
                        "job_id": str(job_id),
                    },
                )
    except Exception as exc:  # noqa: BLE001 - defensive logging boundary
        logger.warning(
            "report.export.failure_record_failed",
            extra={
                "event": "report.export.failure_record_failed",
                "job_id": str(job_id),
                "error_type": type(exc).__name__,
            },
        )


def process_report_export(job_id):
    claimed = _claim_export(job_id)
    if claimed is None:
        return None
    job_id = claimed["id"]
    request_id = claimed["request_id"]
    storage_key = ""
    try:
        parameters = claimed["parameters"]
        start_date, end_date = resolve_parameters(parameters)
        payload = build_report_payload(
            claimed["report_code"], start_date, end_date
        )
        data = render_csv(payload)
        if not data:
            raise ReportIntegrityError("Generated report export is empty.")
        checksum = hashlib.sha256(data).hexdigest()
        storage_key = f"reports/exports/{job_id.hex}.csv"
        filename = f"report_{claimed['report_code']}_{job_id.hex[:12]}.csv"
        save_bytes(storage_key, data)
        try:
            with transaction.atomic():
                job = (
                    ReportExportJob.objects.select_for_update()
                    .select_related("requested_by")
                    .get(pk=job_id)
                )
                if job.status != constants.ExportStatus.PROCESSING:
                    raise ReportConflict(
                        "The export job is no longer processing."
                    )
                before = _job_snapshot(job)
                now = timezone.now()
                job.status = constants.ExportStatus.COMPLETED
                job.result_filename = filename
                job.storage_key = storage_key
                job.size_bytes = len(data)
                job.checksum_sha256 = checksum
                job.error_code = ""
                job.error_message = ""
                job.completed_at = now
                job.save()
                record_audit(
                    action=constants.OPERATION_EXPORT_COMPLETED,
                    entity_type="ReportExportJob",
                    entity_id=str(job.id),
                    actor=job.requested_by,
                    request_id=request_id,
                    before=before,
                    after=_job_snapshot(job),
                )
                return job
        except Exception:
            remove_storage_key(storage_key)
            raise
    except Exception as exc:  # noqa: BLE001 - record failure without sensitive data
        if storage_key:
            remove_storage_key(storage_key)
        logger.warning(
            "report.export.failed",
            extra={
                "event": "report.export.failed",
                "job_id": str(job_id),
                "error_type": type(exc).__name__,
            },
        )
        _mark_export_failed(job_id, request_id)
        return None


def open_export_download(*, actor, job_id, request_id: str = "", ip_address=None):
    _require_staff_perms(actor, (PERMS["export"],))
    request_id = clean_request_id(request_id, InvalidReportInput)
    try:
        job = (
            ReportExportJob.objects.filter(pk=job_id, requested_by=actor)
            .select_related("requested_by")
            .first()
        )
    except (ValidationError, ValueError, TypeError):
        job = None
    if job is None:
        raise ReportNotFound("The requested report export does not exist.")
    if job.status != constants.ExportStatus.COMPLETED:
        raise ReportConflict("The report export is not available for download.")
    if not job.storage_key or not storage_key_exists(job.storage_key):
        raise ReportIntegrityError("The stored report export is missing.")
    try:
        handle = open_stored_file(job.storage_key)
    except Exception as exc:  # noqa: BLE001
        raise ReportIntegrityError("The stored report export is missing.") from exc
    try:
        record_data_access(
            access_type=constants.DATA_ACCESS_EXPORT_DOWNLOAD,
            entity_type="ReportExportJob",
            entity_id=str(job.id),
            actor=actor,
            reason="staff_report_export_download",
            ip_address=ip_address,
            request_id=request_id,
            metadata={
                "report_code": job.report_code,
                "export_format": job.export_format,
                "size_bytes": job.size_bytes,
            },
        )
    except Exception:
        handle.close()
        raise
    return job, handle
