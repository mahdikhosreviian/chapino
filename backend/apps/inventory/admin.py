"""Read-only Django Admin registrations for inventory records."""

from django.contrib import admin

from .models import (
    InventoryIdempotencyRecord,
    Material,
    MaterialCategory,
    MaterialLot,
    MaterialUsage,
    StockAdjustment,
    StockCount,
    StockLocation,
    StockMovement,
    StockReservation,
    Warehouse,
)


class ReadOnlyInventoryAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MaterialCategory)
class MaterialCategoryAdmin(ReadOnlyInventoryAdmin):
    list_display = ("code", "name", "is_active")


@admin.register(Material)
class MaterialAdmin(ReadOnlyInventoryAdmin):
    list_display = ("code", "name", "unit", "is_lot_tracked", "is_active")
    list_filter = ("is_active", "is_lot_tracked")


@admin.register(Warehouse)
class WarehouseAdmin(ReadOnlyInventoryAdmin):
    list_display = ("code", "name", "is_active")


@admin.register(StockLocation)
class StockLocationAdmin(ReadOnlyInventoryAdmin):
    list_display = ("warehouse", "code", "name", "is_active")
    list_filter = ("warehouse", "is_active")


@admin.register(MaterialLot)
class MaterialLotAdmin(ReadOnlyInventoryAdmin):
    list_display = ("material", "code", "expires_on", "is_active")


@admin.register(StockMovement)
class StockMovementAdmin(ReadOnlyInventoryAdmin):
    list_display = (
        "material",
        "location",
        "movement_type",
        "quantity_delta",
        "balance_after",
        "sequence_number",
    )
    list_filter = ("movement_type",)


@admin.register(StockReservation)
class StockReservationAdmin(ReadOnlyInventoryAdmin):
    list_display = ("material", "location", "order", "quantity", "status")
    list_filter = ("status",)


@admin.register(StockCount)
class StockCountAdmin(ReadOnlyInventoryAdmin):
    list_display = ("material", "location", "counted_quantity", "status")
    list_filter = ("status",)


@admin.register(StockAdjustment)
class StockAdjustmentAdmin(ReadOnlyInventoryAdmin):
    list_display = ("material", "location", "quantity_delta")


@admin.register(MaterialUsage)
class MaterialUsageAdmin(ReadOnlyInventoryAdmin):
    list_display = ("material", "location", "quantity", "unit")


@admin.register(InventoryIdempotencyRecord)
class InventoryIdempotencyRecordAdmin(ReadOnlyInventoryAdmin):
    list_display = ("actor", "operation", "idempotency_key", "created_at")
