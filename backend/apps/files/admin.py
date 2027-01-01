"""Read-only Django Admin registrations for file records.

All file writes go through apps.files.services so upload, checksum, permission,
idempotency, approval-invalidation and audit rules cannot be bypassed.
"""

from django.contrib import admin

from .models import (
    DesignFile,
    FileAccessGrant,
    FileChecksum,
    FileIdempotencyRecord,
    FileProcessingJob,
    FileUploadSession,
    FileVersion,
)


class ReadOnlyFileAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DesignFile)
class DesignFileAdmin(ReadOnlyFileAdmin):
    list_display = (
        "display_name",
        "order",
        "owner",
        "current_version_number",
        "created_at",
    )
    search_fields = ("display_name", "order__order_number")


@admin.register(FileVersion)
class FileVersionAdmin(ReadOnlyFileAdmin):
    list_display = (
        "design_file",
        "version_number",
        "detected_format",
        "size_bytes",
        "created_at",
    )
    exclude = ("storage_key",)


@admin.register(FileChecksum)
class FileChecksumAdmin(ReadOnlyFileAdmin):
    list_display = ("file_version", "algorithm", "value", "size_bytes")


@admin.register(FileUploadSession)
class FileUploadSessionAdmin(ReadOnlyFileAdmin):
    list_display = (
        "id",
        "order",
        "status",
        "total_chunks",
        "expires_at",
        "completed_version",
    )
    list_filter = ("status",)


@admin.register(FileAccessGrant)
class FileAccessGrantAdmin(ReadOnlyFileAdmin):
    list_display = ("id", "file_version", "user", "expires_at", "used_at")
    exclude = ("token_hash",)


@admin.register(FileProcessingJob)
class FileProcessingJobAdmin(ReadOnlyFileAdmin):
    list_display = (
        "file_version",
        "job_type",
        "status",
        "attempts",
        "finished_at",
    )
    list_filter = ("status", "job_type")


@admin.register(FileIdempotencyRecord)
class FileIdempotencyRecordAdmin(ReadOnlyFileAdmin):
    list_display = (
        "actor",
        "operation",
        "idempotency_key",
        "result_type",
        "created_at",
    )
