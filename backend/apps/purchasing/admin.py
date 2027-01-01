"""Read-only Django Admin registrations for purchasing records."""

from django.contrib import admin

from .models import (
    GoodsReceipt,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchasingIdempotencyRecord,
    Supplier,
    SupplierContact,
    SupplierInvoice,
    SupplierPayment,
    SupplierPriceInquiry,
    SupplierProduct,
)


class ReadOnlyPurchasingAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Supplier)
class SupplierAdmin(ReadOnlyPurchasingAdmin):
    list_display = ("code", "name", "phone", "email", "is_active")
    list_filter = ("is_active",)


@admin.register(SupplierContact)
class SupplierContactAdmin(ReadOnlyPurchasingAdmin):
    list_display = (
        "supplier",
        "name",
        "role",
        "phone",
        "email",
        "is_primary",
        "is_active",
    )
    list_filter = ("is_active", "is_primary")


@admin.register(SupplierProduct)
class SupplierProductAdmin(ReadOnlyPurchasingAdmin):
    list_display = (
        "supplier",
        "supplier_sku",
        "material",
        "product",
        "unit",
        "unit_price_toman",
        "is_active",
    )
    list_filter = ("is_active",)


@admin.register(SupplierPriceInquiry)
class SupplierPriceInquiryAdmin(ReadOnlyPurchasingAdmin):
    list_display = (
        "inquiry_number",
        "supplier",
        "status",
        "quantity",
        "unit",
        "requested_at",
    )
    list_filter = ("status",)


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(ReadOnlyPurchasingAdmin):
    list_display = (
        "po_number",
        "supplier",
        "status",
        "currency",
        "ordered_at",
    )
    list_filter = ("status",)


@admin.register(PurchaseOrderItem)
class PurchaseOrderItemAdmin(ReadOnlyPurchasingAdmin):
    list_display = (
        "purchase_order",
        "line_number",
        "description",
        "quantity",
        "unit_price_toman",
        "line_total_toman",
    )


@admin.register(GoodsReceipt)
class GoodsReceiptAdmin(ReadOnlyPurchasingAdmin):
    list_display = (
        "receipt_number",
        "purchase_order",
        "item",
        "received_quantity",
        "accepted_quantity",
        "received_at",
    )


@admin.register(SupplierInvoice)
class SupplierInvoiceAdmin(ReadOnlyPurchasingAdmin):
    list_display = (
        "supplier",
        "supplier_invoice_number",
        "purchase_order",
        "amount_toman",
        "issue_date",
        "due_date",
    )


@admin.register(SupplierPayment)
class SupplierPaymentAdmin(ReadOnlyPurchasingAdmin):
    list_display = (
        "payment_number",
        "supplier",
        "supplier_invoice",
        "amount_toman",
        "method",
        "cash_account",
        "paid_at",
    )
    list_filter = ("method",)


@admin.register(PurchasingIdempotencyRecord)
class PurchasingIdempotencyRecordAdmin(ReadOnlyPurchasingAdmin):
    list_display = ("actor", "operation", "idempotency_key", "created_at")
