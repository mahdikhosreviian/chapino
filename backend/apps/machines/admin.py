"""Read-only Django Admin registrations for machine records."""

from django.contrib import admin

from .models import (
    Machine,
    MachineCapability,
    MachineDowntime,
    MachineIdempotencyRecord,
    MachineMaintenance,
    MachineMaterialCompatibility,
    MachineOperatorAssignment,
    MachineProductionLog,
)


class ReadOnlyMachineAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Machine)
class MachineAdmin(ReadOnlyMachineAdmin):
    list_display = ("code", "name", "status", "is_active")
    list_filter = ("status", "is_active")


@admin.register(MachineCapability)
class MachineCapabilityAdmin(ReadOnlyMachineAdmin):
    list_display = ("machine", "production_method")


@admin.register(MachineMaterialCompatibility)
class MachineMaterialCompatibilityAdmin(ReadOnlyMachineAdmin):
    list_display = ("machine", "material")


@admin.register(MachineMaintenance)
class MachineMaintenanceAdmin(ReadOnlyMachineAdmin):
    list_display = ("machine", "title", "maintenance_type", "status")
    list_filter = ("status", "maintenance_type")


@admin.register(MachineDowntime)
class MachineDowntimeAdmin(ReadOnlyMachineAdmin):
    list_display = ("machine", "downtime_type", "started_at", "ended_at")
    list_filter = ("downtime_type",)


@admin.register(MachineOperatorAssignment)
class MachineOperatorAssignmentAdmin(ReadOnlyMachineAdmin):
    list_display = ("machine", "operator", "is_active")


@admin.register(MachineProductionLog)
class MachineProductionLogAdmin(ReadOnlyMachineAdmin):
    list_display = ("machine", "production_stage_id", "started_at", "ended_at")


@admin.register(MachineIdempotencyRecord)
class MachineIdempotencyRecordAdmin(ReadOnlyMachineAdmin):
    list_display = ("actor", "operation", "idempotency_key", "created_at")
