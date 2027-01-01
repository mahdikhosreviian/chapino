"""Read-only Django admin registration for report export jobs."""

from __future__ import annotations

from django.contrib import admin

from .models import ReportExportJob


@admin.register(ReportExportJob)
class ReportExportJobAdmin(admin.ModelAdmin):
    list_display = (
        "report_code",
        "export_format",
        "status",
        "requested_by",
        "size_bytes",
        "created_at",
        "completed_at",
    )
    list_filter = ("status", "export_format", "report_code")
    search_fields = ("report_code", "idempotency_key")
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
