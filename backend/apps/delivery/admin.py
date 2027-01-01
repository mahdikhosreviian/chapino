"""Read-only Django Admin registrations for delivery records."""

from django.contrib import admin

from .models import (
    Delivery,
    DeliveryAddressSnapshot,
    DeliveryConfirmation,
    DeliveryIdempotencyRecord,
    Shipment,
    ShipmentItem,
    ShippingProvider,
    ShippingRate,
)


class ReadOnlyDeliveryAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ShippingProvider)
class ShippingProviderAdmin(ReadOnlyDeliveryAdmin):
    list_display = ("code", "name", "provider_type", "is_active")
    list_filter = ("provider_type", "is_active")


@admin.register(ShippingRate)
class ShippingRateAdmin(ReadOnlyDeliveryAdmin):
    list_display = ("provider", "code", "name", "price_toman", "is_active")
    list_filter = ("is_active",)


@admin.register(Shipment)
class ShipmentAdmin(ReadOnlyDeliveryAdmin):
    list_display = (
        "shipment_number",
        "order",
        "delivery_method",
        "status",
        "shipping_cost_toman",
    )
    list_filter = ("delivery_method", "status")


@admin.register(ShipmentItem)
class ShipmentItemAdmin(ReadOnlyDeliveryAdmin):
    list_display = ("shipment", "line_number", "description", "quantity")


@admin.register(DeliveryAddressSnapshot)
class DeliveryAddressSnapshotAdmin(ReadOnlyDeliveryAdmin):
    list_display = ("shipment", "receiver_name", "province", "city")


@admin.register(Delivery)
class DeliveryAdmin(ReadOnlyDeliveryAdmin):
    list_display = (
        "shipment",
        "responsible_person_name",
        "tracking_code",
        "dispatched_at",
        "delivered_at",
    )


@admin.register(DeliveryConfirmation)
class DeliveryConfirmationAdmin(ReadOnlyDeliveryAdmin):
    list_display = (
        "delivery",
        "recipient_name",
        "signature_recorded",
        "confirmed_at",
    )


@admin.register(DeliveryIdempotencyRecord)
class DeliveryIdempotencyRecordAdmin(ReadOnlyDeliveryAdmin):
    list_display = ("actor", "operation", "idempotency_key", "created_at")
