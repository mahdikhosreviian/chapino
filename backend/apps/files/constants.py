"""Constants for the Sprint 5 Files domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

MAX_REQUEST_ID_LENGTH = 64
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8
MAX_FILENAME_LENGTH = 255
MAX_DISPLAY_NAME_LENGTH = 255
MAX_IDEMPOTENCY_OPERATION_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_ID_LENGTH = 128
MAX_STORAGE_KEY_LENGTH = 500
MAX_ERROR_CODE_LENGTH = 100
MAX_ERROR_MESSAGE_LENGTH = 500
MAX_TASK_ID_LENGTH = 255

HASH_REGEX = r"^[0-9a-f]{64}$"
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)
STORAGE_KEY_REGEX = r"^[a-z0-9][a-z0-9/_.-]*$"
FORMAT_REGEX = r"^(pdf|png|jpeg|tiff)$"

FORMAT_PDF = "pdf"
FORMAT_PNG = "png"
FORMAT_JPEG = "jpeg"
FORMAT_TIFF = "tiff"
SUPPORTED_FORMATS = (FORMAT_PDF, FORMAT_PNG, FORMAT_JPEG, FORMAT_TIFF)
FORMAT_EXTENSIONS = {
    FORMAT_PDF: "pdf",
    FORMAT_PNG: "png",
    FORMAT_JPEG: "jpg",
    FORMAT_TIFF: "tif",
}

# Orders in these states are terminal/closed or under cancellation and reject
# new file operations. Future pre-production/production states remain allowed.
FILE_UPLOAD_FORBIDDEN_ORDER_STATUSES = frozenset(
    {
        "cancelled",
        "rejected",
        "completed",
        "refunded",
        "cancellation_requested",
        "refund_pending",
    }
)
ORDER_STATUS_LABELS = {
    "cancelled": "cancelled",
    "rejected": "rejected",
    "completed": "completed",
    "refunded": "refunded",
    "cancellation_requested": "cancellation_requested",
    "refund_pending": "refund_pending",
}

FILE_PROCESSING_MAX_ATTEMPTS = 3
MALWARE_SCAN_STATUS = "not_performed"


class UploadSessionStatus(models.TextChoices):
    IN_PROGRESS = "in_progress", _("In progress")
    COMPLETED = "completed", _("Completed")
    FAILED = "failed", _("Failed")
    CANCELLED = "cancelled", _("Cancelled")


class ProcessingJobStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    RUNNING = "running", _("Running")
    SUCCEEDED = "succeeded", _("Succeeded")
    FAILED = "failed", _("Failed")


class ProcessingJobType(models.TextChoices):
    BASIC_PROCESSING = "basic_processing", _("Basic processing")


FILE_PERMISSIONS = {
    "view": "files.view_designfile",
    "upload": "files.upload_designfile",
    "download": "files.download_designfile",
}

OPERATION_UPLOAD_SESSION_CREATE = "file.upload_session.create"
OPERATION_UPLOAD_SESSION_COMPLETE = "file.upload_session.complete"
OPERATION_DOWNLOAD_GRANT_CREATE = "file.download_grant.create"

ALLOWED_CHUNK_CONTENT_TYPES = frozenset(
    {
        "application/octet-stream",
        "application/pdf",
        "image/png",
        "image/jpeg",
        "image/tiff",
    }
)
