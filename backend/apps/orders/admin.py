"""Read-only Django Admin registrations for order records.

All order writes must go through apps.orders.services so state-machine,
snapshot, permission, idempotency and audit rules cannot be bypassed from Admin.
"""

from django.contrib import admin

from .models import (
    Order,
    OrderAddressSnapshot,
    OrderCancellationRequest,
    OrderContactSnapshot,
    OrderEvent,
    OrderIdempotencyRecord,
    OrderItem,
    OrderNote,
    OrderRevision,
    OrderSource,
    OrderStatusHistory,
)


class ReadOnlyOrderAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(ReadOnlyOrderAdmin):
    list_display = (
        "order_number",
        "customer",
        "status",
        "currency",
        "grand_total_toman",
        "current_revision_number",
        "created_at",
    )
    list_filter = ("status", "currency")
    search_fields = ("order_number", "customer__user__phone_number")


@admin.register(OrderSource)
class OrderSourceAdmin(ReadOnlyOrderAdmin):
    list_display = ("order", "channel", "quote", "created_at")
    list_filter = ("channel",)
    search_fields = ("order__order_number", "quote__quote_number")


@admin.register(OrderRevision)
class OrderRevisionAdmin(ReadOnlyOrderAdmin):
    list_display = (
        "order",
        "revision_number",
        "revision_type",
        "fulfillment_mode",
        "source_quote",
        "created_at",
    )
    list_filter = ("revision_type", "fulfillment_mode")
    search_fields = ("order__order_number", "change_reason")


@admin.register(OrderItem)
class OrderItemAdmin(ReadOnlyOrderAdmin):
    list_display = (
        "order",
        "revision",
        "line_number",
        "item_kind",
        "product",
        "service_code",
        "quantity",
        "line_total_toman",
    )
    list_filter = ("item_kind",)
    search_fields = ("order__order_number", "product__sku", "service_code__code")


@admin.register(OrderContactSnapshot)
class OrderContactSnapshotAdmin(ReadOnlyOrderAdmin):
    list_display = ("order", "revision", "receiver_name", "phone", "email")
    search_fields = ("order__order_number", "receiver_name", "phone")


@admin.register(OrderAddressSnapshot)
class OrderAddressSnapshotAdmin(ReadOnlyOrderAdmin):
    list_display = (
        "order",
        "revision",
        "receiver_name",
        "province",
        "city",
        "postal_code",
    )
    search_fields = ("order__order_number", "receiver_name", "city")


@admin.register(OrderStatusHistory)
class OrderStatusHistoryAdmin(ReadOnlyOrderAdmin):
    list_display = (
        "order",
        "sequence",
        "from_status",
        "to_status",
        "actor",
        "system_actor",
        "created_at",
    )
    list_filter = ("to_status",)


@admin.register(OrderEvent)
class OrderEventAdmin(ReadOnlyOrderAdmin):
    list_display = (
        "order",
        "sequence",
        "event_type",
        "actor",
        "system_actor",
        "created_at",
    )
    list_filter = ("event_type",)


@admin.register(OrderNote)
class OrderNoteAdmin(ReadOnlyOrderAdmin):
    list_display = ("order", "visibility", "author", "created_at")
    list_filter = ("visibility",)


@admin.register(OrderCancellationRequest)
class OrderCancellationRequestAdmin(ReadOnlyOrderAdmin):
    list_display = (
        "order",
        "status",
        "requester",
        "initiated_by_staff",
        "reviewer",
        "reviewed_at",
        "created_at",
    )
    list_filter = ("status", "initiated_by_staff")


@admin.register(OrderIdempotencyRecord)
class OrderIdempotencyRecordAdmin(ReadOnlyOrderAdmin):
    list_display = (
        "actor_scope",
        "operation",
        "idempotency_key",
        "result_type",
        "created_at",
    )
    list_filter = ("operation", "result_type")
    search_fields = ("actor_scope", "idempotency_key", "result_id")
