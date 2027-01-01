"""Read-side query helpers for the Purchasing domain."""

from __future__ import annotations

from .models import (
    GoodsReceipt,
    PurchaseOrder,
    PurchaseOrderItem,
    Supplier,
    SupplierContact,
    SupplierInvoice,
    SupplierPayment,
    SupplierPriceInquiry,
    SupplierProduct,
)


def _parse_bool(value):
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return value
    lowered = str(value).strip().lower()
    if lowered in {"1", "true", "yes"}:
        return True
    if lowered in {"0", "false", "no"}:
        return False
    return None


def supplier_queryset(params=None):
    qs = Supplier.objects.all().order_by("code")
    if params:
        is_active = _parse_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
        if params.get("search"):
            search = str(params["search"]).strip()
            if search:
                qs = qs.filter(code__icontains=search) | qs.filter(
                    name__icontains=search
                )
    return qs


def contact_queryset(params=None):
    qs = SupplierContact.objects.select_related("supplier").order_by(
        "supplier_id", "-is_primary", "name"
    )
    if params:
        if params.get("supplier"):
            qs = qs.filter(supplier_id=params["supplier"])
        is_active = _parse_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
        is_primary = _parse_bool(params.get("is_primary"))
        if is_primary is not None:
            qs = qs.filter(is_primary=is_primary)
        if params.get("search"):
            search = str(params["search"]).strip()
            if search:
                qs = qs.filter(name__icontains=search)
    return qs


def product_queryset(params=None):
    qs = SupplierProduct.objects.select_related("supplier").order_by(
        "supplier_id", "supplier_sku", "id"
    )
    if params:
        if params.get("supplier"):
            qs = qs.filter(supplier_id=params["supplier"])
        if params.get("material"):
            qs = qs.filter(material_id=params["material"])
        if params.get("product"):
            qs = qs.filter(product_id=params["product"])
        is_active = _parse_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
        if params.get("search"):
            search = str(params["search"]).strip()
            if search:
                qs = qs.filter(
                    supplier_sku__icontains=search
                ) | qs.filter(description__icontains=search)
    return qs


def inquiry_queryset(params=None):
    qs = SupplierPriceInquiry.objects.select_related(
        "supplier", "material", "product", "created_by"
    ).order_by("-requested_at", "-created_at")
    if params:
        if params.get("supplier"):
            qs = qs.filter(supplier_id=params["supplier"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("material"):
            qs = qs.filter(material_id=params["material"])
        if params.get("product"):
            qs = qs.filter(product_id=params["product"])
    return qs


def purchase_order_queryset(params=None):
    qs = (
        PurchaseOrder.objects.select_related("supplier", "order", "created_by")
        .prefetch_related("items")
        .order_by("-ordered_at", "-created_at")
    )
    if params:
        if params.get("supplier"):
            qs = qs.filter(supplier_id=params["supplier"])
        if params.get("order"):
            qs = qs.filter(order_id=params["order"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("search"):
            search = str(params["search"]).strip()
            if search:
                qs = qs.filter(po_number__icontains=search)
    return qs


def purchase_order_item_queryset(params=None):
    qs = PurchaseOrderItem.objects.select_related(
        "purchase_order", "material", "supplier_product"
    ).order_by("purchase_order_id", "line_number")
    if params:
        if params.get("purchase_order"):
            qs = qs.filter(purchase_order_id=params["purchase_order"])
    return qs


def goods_receipt_queryset(params=None):
    qs = (
        GoodsReceipt.objects.select_related(
            "purchase_order",
            "item",
            "location",
            "lot",
            "stock_movement",
            "received_by",
        )
        .order_by("-received_at", "-created_at")
    )
    if params:
        if params.get("purchase_order"):
            qs = qs.filter(purchase_order_id=params["purchase_order"])
        if params.get("item"):
            qs = qs.filter(item_id=params["item"])
        if params.get("received_by"):
            qs = qs.filter(received_by_id=params["received_by"])
    return qs


def supplier_invoice_queryset(params=None):
    qs = SupplierInvoice.objects.select_related(
        "supplier", "purchase_order", "recorded_by"
    ).order_by("-recorded_at", "-created_at")
    if params:
        if params.get("supplier"):
            qs = qs.filter(supplier_id=params["supplier"])
        if params.get("purchase_order"):
            qs = qs.filter(purchase_order_id=params["purchase_order"])
        if params.get("search"):
            search = str(params["search"]).strip()
            if search:
                qs = qs.filter(supplier_invoice_number__icontains=search)
    return qs


def supplier_payment_queryset(params=None):
    qs = SupplierPayment.objects.select_related(
        "supplier",
        "supplier_invoice",
        "cash_account",
        "created_by",
    ).order_by("-paid_at", "-created_at")
    if params:
        if params.get("supplier"):
            qs = qs.filter(supplier_id=params["supplier"])
        if params.get("supplier_invoice"):
            qs = qs.filter(supplier_invoice_id=params["supplier_invoice"])
        if params.get("method"):
            qs = qs.filter(method=params["method"])
        if params.get("cash_account"):
            qs = qs.filter(cash_account_id=params["cash_account"])
    return qs
