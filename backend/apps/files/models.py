"""Files domain models and database constraints.

All models use UUID primary keys and UTC timestamps. Private storage keys are
server-generated; original filenames are display metadata only. PostgreSQL
triggers in migration 0002 enforce immutability, append-only history and
one-way status transitions.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .constants import (
    FORMAT_REGEX,
    HASH_REGEX,
    MAX_DISPLAY_NAME_LENGTH,
    MAX_ERROR_CODE_LENGTH,
    MAX_ERROR_MESSAGE_LENGTH,
    MAX_FILENAME_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_IDEMPOTENCY_OPERATION_LENGTH,
    MAX_IDEMPOTENCY_RESULT_ID_LENGTH,
    MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_STORAGE_KEY_LENGTH,
    MAX_TASK_ID_LENGTH,
    STORAGE_KEY_REGEX,
    ProcessingJobStatus,
    ProcessingJobType,
    UploadSessionStatus,
)


def _enum_constraint(field_name: str, choices, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__in": [value for value, _ in choices]}),
        name=name,
    )


def _nonblank_constraint(field_name: str, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__regex": r"\S"}),
        name=name,
    )


class DesignFile(BaseModel):
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        related_name="design_files",
    )
    order_item = models.ForeignKey(
        "orders.OrderItem",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="design_files",
    )
    owner = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        related_name="design_files",
    )
    display_name = models.CharField(max_length=MAX_DISPLAY_NAME_LENGTH)
    current_version_number = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="design_files_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            (
                "upload_designfile",
                "Can create upload sessions and upload files for any order",
            ),
            (
                "download_designfile",
                "Can create download grants for any customer file",
            ),
        ]
        indexes = [
            models.Index(
                fields=["order", "created_at"], name="files_designfile_order_idx"
            ),
            models.Index(
                fields=["owner", "created_at"], name="files_designfile_owner_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(current_version_number__gte=1),
                name="files_designfile_version_positive",
            ),
            _nonblank_constraint("display_name", "files_designfile_name_nonblank"),
        ]


class FileVersion(BaseModel):
    design_file = models.ForeignKey(
        DesignFile,
        on_delete=models.PROTECT,
        related_name="versions",
    )
    version_number = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="file_versions_uploaded",
    )
    original_filename = models.CharField(max_length=MAX_FILENAME_LENGTH)
    storage_key = models.CharField(
        max_length=MAX_STORAGE_KEY_LENGTH, unique=True
    )
    detected_format = models.CharField(max_length=16)
    size_bytes = models.BigIntegerField()
    checksum_sha256 = models.CharField(max_length=64)
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["design_file", "version_number"]
        indexes = [
            models.Index(
                fields=["checksum_sha256"], name="files_version_checksum_idx"
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["design_file", "version_number"],
                name="files_version_number_unique",
            ),
            models.CheckConstraint(
                condition=Q(version_number__gte=1),
                name="files_version_number_positive",
            ),
            models.CheckConstraint(
                condition=Q(size_bytes__gt=0),
                name="files_version_size_positive",
            ),
            models.CheckConstraint(
                condition=Q(checksum_sha256__regex=HASH_REGEX),
                name="files_version_checksum_format",
            ),
            models.CheckConstraint(
                condition=Q(detected_format__regex=FORMAT_REGEX),
                name="files_version_format_valid",
            ),
            models.CheckConstraint(
                condition=Q(storage_key__regex=STORAGE_KEY_REGEX),
                name="files_version_storage_key_format",
            ),
            _nonblank_constraint(
                "original_filename", "files_version_filename_nonblank"
            ),
        ]


class FileChecksum(BaseModel):
    file_version = models.OneToOneField(
        FileVersion,
        on_delete=models.PROTECT,
        related_name="checksum_record",
    )
    algorithm = models.CharField(max_length=16, default="sha256")
    value = models.CharField(max_length=64)
    size_bytes = models.BigIntegerField()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(algorithm="sha256"),
                name="files_checksum_algorithm_sha256",
            ),
            models.CheckConstraint(
                condition=Q(value__regex=HASH_REGEX),
                name="files_checksum_value_format",
            ),
            models.CheckConstraint(
                condition=Q(size_bytes__gt=0),
                name="files_checksum_size_positive",
            ),
        ]


class FileUploadSession(BaseModel):
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        related_name="file_upload_sessions",
    )
    order_item = models.ForeignKey(
        "orders.OrderItem",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="file_upload_sessions",
    )
    design_file = models.ForeignKey(
        DesignFile,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="upload_sessions",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="file_upload_sessions_created",
    )
    original_filename = models.CharField(max_length=MAX_FILENAME_LENGTH)
    total_size_bytes = models.BigIntegerField()
    chunk_size_bytes = models.PositiveIntegerField()
    total_chunks = models.PositiveIntegerField()
    expected_checksum_sha256 = models.CharField(
        max_length=64, blank=True, default=""
    )
    status = models.CharField(
        max_length=20,
        choices=UploadSessionStatus.choices,
        default=UploadSessionStatus.IN_PROGRESS,
        db_index=True,
    )
    expires_at = models.DateTimeField()
    completed_version = models.OneToOneField(
        FileVersion,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="upload_session",
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    failure_code = models.CharField(max_length=MAX_ERROR_CODE_LENGTH, blank=True, default="")
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["order", "status"], name="files_session_order_status_idx"
            ),
            models.Index(
                fields=["status", "expires_at"], name="files_session_expiry_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(total_size_bytes__gt=0),
                name="files_session_size_positive",
            ),
            models.CheckConstraint(
                condition=Q(chunk_size_bytes__gt=0),
                name="files_session_chunk_size_positive",
            ),
            models.CheckConstraint(
                condition=Q(total_chunks__gte=1),
                name="files_session_chunks_positive",
            ),
            _enum_constraint(
                "status", UploadSessionStatus.choices, "files_session_status_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(expected_checksum_sha256="")
                    | Q(expected_checksum_sha256__regex=HASH_REGEX)
                ),
                name="files_session_expected_checksum_format",
            ),
            _nonblank_constraint(
                "original_filename", "files_session_filename_nonblank"
            ),
        ]


class FileAccessGrant(BaseModel):
    file_version = models.ForeignKey(
        FileVersion,
        on_delete=models.PROTECT,
        related_name="access_grants",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="file_access_grants",
    )
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="file_access_grants_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["file_version", "expires_at"],
                name="files_grant_version_expiry_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(token_hash__regex=HASH_REGEX),
                name="files_grant_token_hash_format",
            ),
        ]


class FileProcessingJob(BaseModel):
    file_version = models.ForeignKey(
        FileVersion,
        on_delete=models.PROTECT,
        related_name="processing_jobs",
    )
    job_type = models.CharField(
        max_length=32,
        choices=ProcessingJobType.choices,
        default=ProcessingJobType.BASIC_PROCESSING,
    )
    status = models.CharField(
        max_length=20,
        choices=ProcessingJobStatus.choices,
        default=ProcessingJobStatus.PENDING,
        db_index=True,
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    result = models.JSONField(default=dict, blank=True)
    error_code = models.CharField(
        max_length=MAX_ERROR_CODE_LENGTH, blank=True, default=""
    )
    error_message = models.CharField(
        max_length=MAX_ERROR_MESSAGE_LENGTH, blank=True, default=""
    )
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    task_id = models.CharField(max_length=MAX_TASK_ID_LENGTH, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["file_version", "job_type"],
                name="files_processing_job_version_type_unique",
            ),
            _enum_constraint(
                "status", ProcessingJobStatus.choices, "files_job_status_valid"
            ),
            _enum_constraint(
                "job_type", ProcessingJobType.choices, "files_job_type_valid"
            ),
        ]


class FileIdempotencyRecord(BaseModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="file_idempotency_records",
    )
    actor_scope = models.CharField(max_length=100)
    operation = models.CharField(max_length=MAX_IDEMPOTENCY_OPERATION_LENGTH)
    idempotency_key = models.CharField(max_length=MAX_IDEMPOTENCY_KEY_LENGTH)
    request_hash = models.CharField(max_length=64)
    result_type = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH)
    result_id = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_ID_LENGTH)
    response_hash = models.CharField(max_length=64)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor_scope", "operation", "idempotency_key"],
                name="files_idempotency_unique",
            ),
            models.CheckConstraint(
                condition=Q(request_hash__regex=HASH_REGEX),
                name="files_idempotency_request_hash_format",
            ),
            models.CheckConstraint(
                condition=Q(response_hash__regex=HASH_REGEX),
                name="files_idempotency_response_hash_format",
            ),
        ]
