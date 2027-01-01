"""Read-only Django Admin registrations for prepress records."""

from django.contrib import admin

from .models import (
    ApprovalEvent,
    FileApproval,
    PrepressChecklist,
    PrepressIdempotencyRecord,
    PrepressInspection,
    PrepressIssue,
    PrepressProfile,
)


class ReadOnlyPrepressAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PrepressProfile)
class PrepressProfileAdmin(ReadOnlyPrepressAdmin):
    list_display = ("name", "is_active", "created_at")


@admin.register(PrepressChecklist)
class PrepressChecklistAdmin(ReadOnlyPrepressAdmin):
    list_display = ("profile", "sequence", "code", "check_type", "is_required")


@admin.register(PrepressInspection)
class PrepressInspectionAdmin(ReadOnlyPrepressAdmin):
    list_display = ("id", "order", "file_version", "source", "status", "created_at")
    list_filter = ("source", "status")


@admin.register(PrepressIssue)
class PrepressIssueAdmin(ReadOnlyPrepressAdmin):
    list_display = (
        "code",
        "severity",
        "status",
        "file_version",
        "inspection",
    )
    list_filter = ("severity", "status")


@admin.register(FileApproval)
class FileApprovalAdmin(ReadOnlyPrepressAdmin):
    list_display = (
        "id",
        "order",
        "file_version",
        "approving_user",
        "status",
        "approved_at",
    )
    list_filter = ("status",)


@admin.register(ApprovalEvent)
class ApprovalEventAdmin(ReadOnlyPrepressAdmin):
    list_display = ("file_approval", "event_type", "actor", "occurred_at")


@admin.register(PrepressIdempotencyRecord)
class PrepressIdempotencyRecordAdmin(ReadOnlyPrepressAdmin):
    list_display = (
        "actor",
        "operation",
        "idempotency_key",
        "result_type",
        "created_at",
    )
