"""Report export job model and integrity constraints (Sprint 8)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .constants import (
    HASH_REGEX,
    IDEMPOTENCY_KEY_REGEX,
    MAX_ERROR_CODE_LENGTH,
    MAX_ERROR_MESSAGE_LENGTH,
    MAX_FILENAME_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_REPORT_CODE_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_STORAGE_KEY_LENGTH,
    STORAGE_KEY_REGEX,
    EXPORT_FORMAT_CHOICES,
    EXPORT_STATUS_CHOICES,
    ExportStatus,
)


class ReportExportJob(BaseModel):
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    report_code = models.CharField(max_length=MAX_REPORT_CODE_LENGTH)
    export_format = models.CharField(max_length=8, choices=EXPORT_FORMAT_CHOICES)
    parameters = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=16,
        choices=EXPORT_STATUS_CHOICES,
        default=ExportStatus.PENDING,
        db_index=True,
    )
    idempotency_key = models.CharField(max_length=MAX_IDEMPOTENCY_KEY_LENGTH)
    request_hash = models.CharField(max_length=64)
    result_filename = models.CharField(
        max_length=MAX_FILENAME_LENGTH, blank=True, default=""
    )
    storage_key = models.CharField(
        max_length=MAX_STORAGE_KEY_LENGTH, blank=True, default=""
    )
    size_bytes = models.BigIntegerField(null=True, blank=True)
    checksum_sha256 = models.CharField(max_length=64, blank=True, default="")
    error_code = models.CharField(
        max_length=MAX_ERROR_CODE_LENGTH, blank=True, default=""
    )
    error_message = models.CharField(
        max_length=MAX_ERROR_MESSAGE_LENGTH, blank=True, default=""
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("view_report", "Can view management reports"),
            ("export_report", "Can export management reports"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["requested_by", "idempotency_key"],
                name="uniq_report_export_requester_idempotency",
            ),
            models.CheckConstraint(
                condition=Q(report_code__regex=r"^[a-z][a-z0-9_]{0,63}$"),
                name="reports_export_code_format",
            ),
            models.CheckConstraint(
                condition=Q(export_format__in=[v for v, _ in EXPORT_FORMAT_CHOICES]),
                name="reports_export_format_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=[v for v, _ in EXPORT_STATUS_CHOICES]),
                name="reports_export_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(idempotency_key__regex=IDEMPOTENCY_KEY_REGEX),
                name="reports_export_idempotency_format",
            ),
            models.CheckConstraint(
                condition=Q(request_hash__regex=HASH_REGEX),
                name="reports_export_request_hash_format",
            ),
            models.CheckConstraint(
                condition=Q(size_bytes__isnull=True) | Q(size_bytes__gt=0),
                name="reports_export_size_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status=ExportStatus.COMPLETED, completed_at__isnull=False)
                    | ~Q(status=ExportStatus.COMPLETED)
                ),
                name="reports_export_completed_consistency",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status=ExportStatus.COMPLETED)
                    | Q(checksum_sha256="")
                ),
                name="reports_export_checksum_only_completed",
            ),
            models.CheckConstraint(
                condition=(
                    Q(checksum_sha256="")
                    | Q(checksum_sha256__regex=HASH_REGEX)
                ),
                name="reports_export_checksum_format",
            ),
            models.CheckConstraint(
                condition=Q(storage_key="") | Q(storage_key__regex=STORAGE_KEY_REGEX),
                name="reports_export_storage_key_format",
            ),
            models.CheckConstraint(
                condition=Q(error_code="") | Q(error_code__regex=r"^[a-z0-9_]{1,64}$"),
                name="reports_export_error_code_format",
            ),
        ]
        indexes = [
            models.Index(
                fields=["requested_by", "status"], name="reports_export_requester_idx"
            ),
            models.Index(
                fields=["status", "created_at"], name="reports_export_status_idx"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.report_code}:{self.export_format}:{self.status}"
