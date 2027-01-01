"""Purchasing domain models and database constraints.

Money values are integer Toman (``TOM``); quantities use Decimal(18, 3).
Supplier invoices, payments and purchase orders are immutable once created;
PostgreSQL triggers in migration 0002 provide the database backstop.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone as django_timezone
from django.utils.translation import gettext_lazy as _

from apps.common.domain import CODE_REGEX, HASH_REGEX
from apps.common.models import BaseModel

from .constants import (
    CURRENCY_TOMAN,
    GOODS_RECEIPT_NUMBER_REGEX,
    INQUIRY_NUMBER_REGEX,
    MAX_ADDRESS_LENGTH,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_EMAIL_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_IDEMPOTENCY_OPERATION_LENGTH,
    MAX_IDEMPOTENCY_RESULT_ID_LENGTH,
    MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH,
    MAX_LEGAL_NAME_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_PHONE_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REFERENCE_TEXT_LENGTH,
    MAX_SUPPLIER_INVOICE_NUMBER_LENGTH,
    MAX_SUPPLIER_SKU_LENGTH,
    MAX_UNIT_LENGTH,
    PURCHASE_ORDER_NUMBER_REGEX,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
    SUPPLIER_PAYMENT_NUMBER_REGEX,
    InquiryStatus,
    PurchaseOrderStatus,
    SupplierPaymentMethod,
)


def _enum_constraint(field_name: str, choices, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__in": [value for value, _ in choices]}),
        name=name,
    )


def _nonblank_constraint(field_name: str, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__regex": r"\S"}),
        name=name,
    )


class Supplier(BaseModel):
    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    legal_name = models.CharField(
        max_length=MAX_LEGAL_NAME_LENGTH, blank=True, default=""
    )
    phone = models.CharField(max_length=MAX_PHONE_LENGTH, blank=True, default="")
    email = models.EmailField(max_length=MAX_EMAIL_LENGTH, blank=True, default="")
    address = models.TextField(max_length=MAX_ADDRESS_LENGTH, blank=True, default="")
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="purchasing_suppliers_created",
    )

    class Meta:
        ordering = ["code"]
        permissions = [
            ("manage_supplier_setup", "Can manage suppliers, contacts and products"),
            ("manage_priceinquiry", "Can manage supplier price inquiries"),
            ("manage_purchaseorder", "Can manage purchase orders"),
            ("receive_goods", "Can record goods receipts"),
            ("manage_supplierinvoice", "Can record supplier invoices"),
            ("record_supplierpayment", "Can record supplier payments"),
        ]
        indexes = [models.Index(fields=["is_active"], name="pur_supplier_active_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="purchasing_supplier_code_format",
            ),
            _nonblank_constraint("name", "purchasing_supplier_name_nonblank"),
        ]


class SupplierContact(BaseModel):
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="contacts"
    )
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    role = models.CharField(max_length=MAX_NAME_LENGTH, blank=True, default="")
    phone = models.CharField(max_length=MAX_PHONE_LENGTH, blank=True, default="")
    email = models.EmailField(max_length=MAX_EMAIL_LENGTH, blank=True, default="")
    is_primary = models.BooleanField(default=False)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["supplier_id", "-is_primary", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["supplier"],
                condition=Q(is_primary=True, is_active=True),
                name="purchasing_contact_single_active_primary",
            ),
            _nonblank_constraint("name", "purchasing_contact_name_nonblank"),
        ]


class SupplierProduct(BaseModel):
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="products"
    )
    material = models.ForeignKey(
        "inventory.Material",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="supplier_products",
    )
    product = models.ForeignKey(
        "catalog.Product",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="supplier_products",
    )
    supplier_sku = models.CharField(
        max_length=MAX_SUPPLIER_SKU_LENGTH, blank=True, default=""
    )
    description = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH, blank=True, default=""
    )
    unit = models.CharField(max_length=MAX_UNIT_LENGTH, blank=True, default="")
    unit_price_toman = models.BigIntegerField(null=True, blank=True)
    lead_time_days = models.PositiveIntegerField(null=True, blank=True)
    minimum_order_quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")

    class Meta:
        ordering = ["supplier_id", "supplier_sku", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(material__isnull=False) | Q(product__isnull=False),
                name="purchasing_product_requires_material_or_product",
            ),
            models.CheckConstraint(
                condition=Q(unit_price_toman__isnull=True)
                | Q(unit_price_toman__gte=0),
                name="purchasing_product_unit_price_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(minimum_order_quantity__isnull=True)
                | Q(minimum_order_quantity__gt=0),
                name="purchasing_product_moq_positive",
            ),
        ]


class SupplierPriceInquiry(BaseModel):
    inquiry_number = models.CharField(max_length=64, unique=True)
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="price_inquiries"
    )
    material = models.ForeignKey(
        "inventory.Material",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="supplier_price_inquiries",
    )
    product = models.ForeignKey(
        "catalog.Product",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="supplier_price_inquiries",
    )
    description = models.TextField(max_length=MAX_DESCRIPTION_LENGTH)
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    unit = models.CharField(max_length=MAX_UNIT_LENGTH)
    status = models.CharField(
        max_length=16,
        choices=InquiryStatus.choices,
        default=InquiryStatus.OPEN,
        db_index=True,
    )
    requested_at = models.DateTimeField(default=django_timezone.now)
    responded_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    quoted_unit_price_toman = models.BigIntegerField(null=True, blank=True)
    quoted_lead_time_days = models.PositiveIntegerField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    response_notes = models.TextField(
        max_length=MAX_NOTES_LENGTH, blank=True, default=""
    )
    close_reason = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="purchasing_price_inquiries_created",
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-requested_at", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(inquiry_number__regex=INQUIRY_NUMBER_REGEX),
                name="purchasing_inquiry_number_format",
            ),
            _enum_constraint(
                "status", InquiryStatus.choices, "purchasing_inquiry_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="purchasing_inquiry_quantity_positive",
            ),
            _nonblank_constraint(
                "description", "purchasing_inquiry_description_nonblank"
            ),
            _nonblank_constraint("unit", "purchasing_inquiry_unit_nonblank"),
            models.CheckConstraint(
                condition=Q(quoted_unit_price_toman__isnull=True)
                | Q(quoted_unit_price_toman__gte=0),
                name="purchasing_inquiry_quoted_price_nonnegative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status=InquiryStatus.OPEN)
                    & Q(responded_at__isnull=True, closed_at__isnull=True)
                    | Q(status=InquiryStatus.RESPONDED)
                    & Q(responded_at__isnull=False, closed_at__isnull=True)
                    | Q(status=InquiryStatus.CLOSED, responded_at__isnull=False)
                    & Q(closed_at__isnull=False)
                ),
                name="purchasing_inquiry_status_metadata",
            ),
        ]


class PurchaseOrder(BaseModel):
    po_number = models.CharField(max_length=64, unique=True)
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="purchase_orders"
    )
    order = models.ForeignKey(
        "orders.Order",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="purchase_orders",
    )
    status = models.CharField(
        max_length=32,
        choices=PurchaseOrderStatus.choices,
        default=PurchaseOrderStatus.ORDERED,
        db_index=True,
    )
    currency = models.CharField(max_length=3, default=CURRENCY_TOMAN)
    ordered_at = models.DateTimeField(default=django_timezone.now)
    expected_delivery_date = models.DateField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    cancellation_reason = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="purchase_orders_created",
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-ordered_at", "-created_at"]
        indexes = [
            models.Index(
                fields=["supplier", "status"], name="pur_po_supplier_status_idx"
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(po_number__regex=PURCHASE_ORDER_NUMBER_REGEX),
                name="purchasing_po_number_format",
            ),
            _enum_constraint(
                "status",
                PurchaseOrderStatus.choices,
                "purchasing_po_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(currency=CURRENCY_TOMAN),
                name="purchasing_po_currency_toman",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=PurchaseOrderStatus.CANCELLED,
                        cancelled_at__isnull=False,
                        cancelled_by__isnull=False,
                        cancellation_reason__regex=r"\S",
                    )
                    | ~Q(status=PurchaseOrderStatus.CANCELLED)
                    & Q(
                        cancelled_at__isnull=True,
                        cancelled_by__isnull=True,
                        cancellation_reason="",
                    )
                ),
                name="purchasing_po_cancellation_metadata",
            ),
        ]


class PurchaseOrderItem(BaseModel):
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.PROTECT, related_name="items"
    )
    line_number = models.PositiveIntegerField()
    material = models.ForeignKey(
        "inventory.Material",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="purchase_order_items",
    )
    supplier_product = models.ForeignKey(
        SupplierProduct,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="purchase_order_items",
    )
    description = models.TextField(max_length=MAX_DESCRIPTION_LENGTH)
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    unit = models.CharField(max_length=MAX_UNIT_LENGTH)
    unit_price_toman = models.BigIntegerField()
    line_total_toman = models.BigIntegerField()

    class Meta:
        ordering = ["purchase_order", "line_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["purchase_order", "line_number"],
                name="purchasing_po_item_line_unique",
            ),
            models.CheckConstraint(
                condition=Q(line_number__gte=1),
                name="purchasing_po_item_line_positive",
            ),
            _nonblank_constraint(
                "description", "purchasing_po_item_description_nonblank"
            ),
            _nonblank_constraint("unit", "purchasing_po_item_unit_nonblank"),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="purchasing_po_item_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(unit_price_toman__gte=0),
                name="purchasing_po_item_unit_price_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(line_total_toman__gte=0),
                name="purchasing_po_item_line_total_nonnegative",
            ),
        ]


class GoodsReceipt(BaseModel):
    receipt_number = models.CharField(max_length=64, unique=True)
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.PROTECT, related_name="receipts"
    )
    item = models.ForeignKey(
        PurchaseOrderItem, on_delete=models.PROTECT, related_name="receipts"
    )
    received_quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    accepted_quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    discrepancy_reason = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    location = models.ForeignKey(
        "inventory.StockLocation",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="purchase_goods_receipts",
    )
    lot = models.ForeignKey(
        "inventory.MaterialLot",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="purchase_goods_receipts",
    )
    stock_movement = models.OneToOneField(
        "inventory.StockMovement",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="purchase_goods_receipt",
    )
    quality_rating = models.PositiveSmallIntegerField(null=True, blank=True)
    quality_notes = models.TextField(
        max_length=MAX_NOTES_LENGTH, blank=True, default=""
    )
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="goods_receipts_received",
    )
    received_at = models.DateTimeField(default=django_timezone.now)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-received_at", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(receipt_number__regex=GOODS_RECEIPT_NUMBER_REGEX),
                name="purchasing_receipt_number_format",
            ),
            models.CheckConstraint(
                condition=Q(received_quantity__gt=0),
                name="purchasing_receipt_received_positive",
            ),
            models.CheckConstraint(
                condition=Q(accepted_quantity__gte=0),
                name="purchasing_receipt_accepted_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(accepted_quantity__lte=F("received_quantity")),
                name="purchasing_receipt_accepted_bounded",
            ),
            models.CheckConstraint(
                condition=(
                    Q(accepted_quantity__lt=F("received_quantity"))
                    & Q(discrepancy_reason__regex=r"\S")
                    | Q(accepted_quantity=F("received_quantity"))
                    & Q(discrepancy_reason="")
                ),
                name="purchasing_receipt_discrepancy_consistency",
            ),
            models.CheckConstraint(
                condition=(
                    Q(quality_rating__isnull=True)
                    | Q(quality_rating__gte=1, quality_rating__lte=5)
                ),
                name="purchasing_receipt_quality_rating_range",
            ),
            models.CheckConstraint(
                condition=(
                    Q(accepted_quantity=0, stock_movement__isnull=True)
                    | Q(accepted_quantity__gt=0, stock_movement__isnull=False)
                ),
                name="purchasing_receipt_movement_consistency",
            ),
            models.CheckConstraint(
                condition=Q(stock_movement__isnull=True)
                | Q(location__isnull=False),
                name="purchasing_receipt_movement_location",
            ),
        ]


class SupplierInvoice(BaseModel):
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="supplier_invoices"
    )
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.PROTECT, related_name="supplier_invoices"
    )
    supplier_invoice_number = models.CharField(
        max_length=MAX_SUPPLIER_INVOICE_NUMBER_LENGTH
    )
    amount_toman = models.BigIntegerField()
    issue_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="supplier_invoices_recorded",
    )
    recorded_at = models.DateTimeField(default=django_timezone.now)
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-recorded_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["supplier", "supplier_invoice_number"],
                name="purchasing_supplier_invoice_number_unique",
            ),
            _nonblank_constraint(
                "supplier_invoice_number",
                "purchasing_supplier_invoice_number_nonblank",
            ),
            models.CheckConstraint(
                condition=Q(amount_toman__gt=0),
                name="purchasing_supplier_invoice_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(due_date__isnull=True) | Q(due_date__gte=F("issue_date")),
                name="purchasing_supplier_invoice_due_date_valid",
            ),
        ]


class SupplierPayment(BaseModel):
    payment_number = models.CharField(max_length=64, unique=True)
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="supplier_payments"
    )
    supplier_invoice = models.ForeignKey(
        SupplierInvoice, on_delete=models.PROTECT, related_name="payments"
    )
    amount_toman = models.BigIntegerField()
    method = models.CharField(
        max_length=24, choices=SupplierPaymentMethod.choices
    )
    cash_account = models.ForeignKey(
        "finance.CashAccount",
        on_delete=models.PROTECT,
        related_name="supplier_payments",
    )
    reference_text = models.CharField(
        max_length=MAX_REFERENCE_TEXT_LENGTH, blank=True, default=""
    )
    paid_at = models.DateTimeField(default=django_timezone.now)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="supplier_payments_recorded",
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-paid_at", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(payment_number__regex=SUPPLIER_PAYMENT_NUMBER_REGEX),
                name="purchasing_supplier_payment_number_format",
            ),
            models.CheckConstraint(
                condition=Q(amount_toman__gt=0),
                name="purchasing_supplier_payment_amount_positive",
            ),
            _enum_constraint(
                "method",
                SupplierPaymentMethod.choices,
                "purchasing_supplier_payment_method_valid",
            ),
        ]


class PurchasingIdempotencyRecord(BaseModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="purchasing_idempotency_records",
    )
    actor_scope = models.CharField(max_length=128)
    operation = models.CharField(max_length=MAX_IDEMPOTENCY_OPERATION_LENGTH)
    idempotency_key = models.CharField(max_length=MAX_IDEMPOTENCY_KEY_LENGTH)
    request_hash = models.CharField(max_length=64)
    result_type = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH)
    result_id = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_ID_LENGTH)
    response_hash = models.CharField(max_length=64)
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor_scope", "operation", "idempotency_key"],
                name="purchasing_idempotency_scope_key_unique",
            ),
            models.CheckConstraint(
                condition=Q(request_hash__regex=HASH_REGEX),
                name="purchasing_idempotency_request_hash_format",
            ),
            models.CheckConstraint(
                condition=Q(response_hash__regex=HASH_REGEX),
                name="purchasing_idempotency_response_hash_format",
            ),
            _nonblank_constraint(
                "operation", "purchasing_idempotency_operation_nonblank"
            ),
            _nonblank_constraint(
                "result_type", "purchasing_idempotency_result_type_nonblank"
            ),
            _nonblank_constraint(
                "result_id", "purchasing_idempotency_result_id_nonblank"
            ),
        ]
