"""Read-only Django Admin registrations for production records."""

from django.contrib import admin

from .models import (
    OperatorAssignment,
    OutsourcedProduction,
    ProductionAssignment,
    ProductionIdempotencyRecord,
    ProductionIssue,
    ProductionJob,
    ProductionMaterialUsage,
    ProductionQualityCheck,
    ProductionStage,
    ProductionStageTemplate,
    ProductionWaste,
)


class ReadOnlyProductionAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ProductionStageTemplate)
class ProductionStageTemplateAdmin(ReadOnlyProductionAdmin):
    list_display = ("product", "code", "name", "sequence", "is_active")
    list_filter = ("is_active", "requires_quality_check")


@admin.register(ProductionJob)
class ProductionJobAdmin(ReadOnlyProductionAdmin):
    list_display = ("job_number", "order", "status", "created_at")
    list_filter = ("status",)


@admin.register(ProductionStage)
class ProductionStageAdmin(ReadOnlyProductionAdmin):
    list_display = ("job", "code", "name", "sequence", "status")
    list_filter = ("status", "requires_quality_check")


@admin.register(ProductionAssignment)
class ProductionAssignmentAdmin(ReadOnlyProductionAdmin):
    list_display = ("stage", "machine", "is_active", "assigned_at")


@admin.register(OperatorAssignment)
class OperatorAssignmentAdmin(ReadOnlyProductionAdmin):
    list_display = ("stage", "operator", "machine", "is_active", "assigned_at")


@admin.register(ProductionMaterialUsage)
class ProductionMaterialUsageAdmin(ReadOnlyProductionAdmin):
    list_display = ("job", "stage", "material", "quantity", "unit")


@admin.register(ProductionWaste)
class ProductionWasteAdmin(ReadOnlyProductionAdmin):
    list_display = ("job", "stage", "material", "quantity", "unit")


@admin.register(ProductionIssue)
class ProductionIssueAdmin(ReadOnlyProductionAdmin):
    list_display = ("job", "stage", "issue_type", "title", "is_blocking", "status")
    list_filter = ("status", "is_blocking")


@admin.register(ProductionQualityCheck)
class ProductionQualityCheckAdmin(ReadOnlyProductionAdmin):
    list_display = ("job", "stage", "status", "checked_at")
    list_filter = ("status",)


@admin.register(OutsourcedProduction)
class OutsourcedProductionAdmin(ReadOnlyProductionAdmin):
    list_display = ("job", "stage", "supplier_name", "status", "cost_toman")
    list_filter = ("status",)


@admin.register(ProductionIdempotencyRecord)
class ProductionIdempotencyRecordAdmin(ReadOnlyProductionAdmin):
    list_display = ("actor", "operation", "idempotency_key", "created_at")
