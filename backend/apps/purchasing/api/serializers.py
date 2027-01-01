"""API serializers for the Purchasing domain."""

from __future__ import annotations

from decimal import Decimal

from django.utils import timezone as django_timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from apps.purchasing.constants import (
    MAX_ADDRESS_LENGTH,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_EMAIL_LENGTH,
    MAX_LEGAL_NAME_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_PHONE_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REFERENCE_TEXT_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_SUPPLIER_INVOICE_NUMBER_LENGTH,
    MAX_SUPPLIER_SKU_LENGTH,
    MAX_UNIT_LENGTH,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
    SupplierPaymentMethod,
)
from apps.purchasing.models import (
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

_TOMAN_MAX = 9_223_372_036_854_775_807
_QUANTITY_KWARGS = {
    "max_digits": QUANTITY_MAX_DIGITS,
    "decimal_places": QUANTITY_DECIMAL_PLACES,
}


class StrictSerializerMixin:
    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError(
                    {name: ["Unknown field."] for name in unknown}
                )
            read_only = sorted(
                name for name in data if self.fields[name].read_only
            )
            if read_only:
                raise serializers.ValidationError(
                    {name: ["This field is read-only."] for name in read_only}
                )
        return super().to_internal_value(data)


class StrictSerializer(StrictSerializerMixin, serializers.Serializer):
    pass


class RequestIdMixin(StrictSerializer):
    request_id = serializers.CharField(
        max_length=MAX_REQUEST_ID_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )


class AwareDateTimeField(serializers.DateTimeField):
    def to_internal_value(self, value):
        if isinstance(value, str):
            parsed = parse_datetime(value)
            if parsed is None or django_timezone.is_naive(parsed):
                raise serializers.ValidationError(
                    "Datetime must include a timezone offset."
                )
        elif hasattr(value, "tzinfo"):
            if django_timezone.is_naive(value):
                raise serializers.ValidationError(
                    "Datetime must include a timezone offset."
                )
        return super().to_internal_value(value)


class StrictDecimalField(serializers.DecimalField):
    """Decimal field that rejects floating-point input from clients."""

    def __init__(self, **kwargs):
        kwargs.setdefault("max_digits", QUANTITY_MAX_DIGITS)
        kwargs.setdefault("decimal_places", QUANTITY_DECIMAL_PLACES)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, (bool, float)):
            raise serializers.ValidationError("Must be a decimal value.")
        return super().to_internal_value(data)


class PositiveTomanField(serializers.IntegerField):
    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", 1)
        kwargs.setdefault("max_value", _TOMAN_MAX)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, (bool, float)):
            raise serializers.ValidationError("Must be an integer Toman amount.")
        return super().to_internal_value(data)


class NonNegativeTomanField(serializers.IntegerField):
    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", 0)
        kwargs.setdefault("max_value", _TOMAN_MAX)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, (bool, float)):
            raise serializers.ValidationError("Must be an integer Toman amount.")
        return super().to_internal_value(data)


# --- Read serializers --------------------------------------------------------


class SupplierSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Supplier
        fields = [
            "id",
            "code",
            "name",
            "legal_name",
            "phone",
            "email",
            "address",
            "notes",
            "is_active",
            "created_by_id",
            "created_at",
            "updated_at",
        ]


class SupplierContactSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    supplier_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = SupplierContact
        fields = [
            "id",
            "supplier_id",
            "name",
            "role",
            "phone",
            "email",
            "is_primary",
            "notes",
            "is_active",
            "created_at",
            "updated_at",
        ]


class SupplierProductSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    supplier_id = serializers.UUIDField(read_only=True)
    material_id = serializers.UUIDField(read_only=True, allow_null=True)
    product_id = serializers.UUIDField(read_only=True, allow_null=True)
    minimum_order_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        allow_null=True,
        read_only=True,
    )

    class Meta:
        model = SupplierProduct
        fields = [
            "id",
            "supplier_id",
            "material_id",
            "product_id",
            "supplier_sku",
            "description",
            "unit",
            "unit_price_toman",
            "lead_time_days",
            "minimum_order_quantity",
            "is_active",
            "notes",
            "created_at",
            "updated_at",
        ]


class SupplierPriceInquirySerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    supplier_id = serializers.UUIDField(read_only=True)
    material_id = serializers.UUIDField(read_only=True, allow_null=True)
    product_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)
    quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )

    class Meta:
        model = SupplierPriceInquiry
        fields = [
            "id",
            "inquiry_number",
            "supplier_id",
            "material_id",
            "product_id",
            "description",
            "quantity",
            "unit",
            "status",
            "requested_at",
            "responded_at",
            "closed_at",
            "quoted_unit_price_toman",
            "quoted_lead_time_days",
            "valid_until",
            "response_notes",
            "close_reason",
            "created_by_id",
            "request_id",
            "created_at",
            "updated_at",
        ]


class PurchaseOrderItemSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    purchase_order_id = serializers.UUIDField(read_only=True)
    material_id = serializers.UUIDField(read_only=True, allow_null=True)
    supplier_product_id = serializers.UUIDField(read_only=True, allow_null=True)
    quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )

    class Meta:
        model = PurchaseOrderItem
        fields = [
            "id",
            "purchase_order_id",
            "line_number",
            "material_id",
            "supplier_product_id",
            "description",
            "quantity",
            "unit",
            "unit_price_toman",
            "line_total_toman",
            "created_at",
            "updated_at",
        ]


class PurchaseOrderSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    supplier_id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True, allow_null=True)
    cancelled_by_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)
    items = PurchaseOrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = [
            "id",
            "po_number",
            "supplier_id",
            "order_id",
            "status",
            "currency",
            "ordered_at",
            "expected_delivery_date",
            "cancelled_at",
            "cancelled_by_id",
            "cancellation_reason",
            "notes",
            "created_by_id",
            "request_id",
            "created_at",
            "updated_at",
            "items",
        ]


class GoodsReceiptSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    purchase_order_id = serializers.UUIDField(read_only=True)
    item_id = serializers.UUIDField(read_only=True)
    location_id = serializers.UUIDField(read_only=True, allow_null=True)
    lot_id = serializers.UUIDField(read_only=True, allow_null=True)
    stock_movement_id = serializers.UUIDField(read_only=True, allow_null=True)
    received_by_id = serializers.UUIDField(read_only=True)
    received_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )
    accepted_quantity = serializers.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
        read_only=True,
    )

    class Meta:
        model = GoodsReceipt
        fields = [
            "id",
            "receipt_number",
            "purchase_order_id",
            "item_id",
            "received_quantity",
            "accepted_quantity",
            "discrepancy_reason",
            "location_id",
            "lot_id",
            "stock_movement_id",
            "quality_rating",
            "quality_notes",
            "received_by_id",
            "received_at",
            "notes",
            "request_id",
            "created_at",
            "updated_at",
        ]


class SupplierInvoiceSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    supplier_id = serializers.UUIDField(read_only=True)
    purchase_order_id = serializers.UUIDField(read_only=True)
    recorded_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = SupplierInvoice
        fields = [
            "id",
            "supplier_id",
            "purchase_order_id",
            "supplier_invoice_number",
            "amount_toman",
            "issue_date",
            "due_date",
            "notes",
            "recorded_by_id",
            "recorded_at",
            "request_id",
            "created_at",
            "updated_at",
        ]


class SupplierPaymentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    supplier_id = serializers.UUIDField(read_only=True)
    supplier_invoice_id = serializers.UUIDField(read_only=True)
    cash_account_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = SupplierPayment
        fields = [
            "id",
            "payment_number",
            "supplier_id",
            "supplier_invoice_id",
            "amount_toman",
            "method",
            "cash_account_id",
            "reference_text",
            "paid_at",
            "notes",
            "created_by_id",
            "request_id",
            "created_at",
            "updated_at",
        ]


class SupplierPerformanceAvailabilitySerializer(StrictSerializer):
    has_purchase_orders = serializers.BooleanField(read_only=True)
    has_receipts = serializers.BooleanField(read_only=True)
    has_quality_ratings = serializers.BooleanField(read_only=True)
    has_payments = serializers.BooleanField(read_only=True)
    has_on_time_data = serializers.BooleanField(read_only=True)


class SupplierPerformanceSerializer(StrictSerializer):
    supplier_id = serializers.UUIDField(read_only=True)
    supplier_code = serializers.CharField(read_only=True)
    supplier_name = serializers.CharField(read_only=True)
    purchase_order_count = serializers.IntegerField(read_only=True)
    goods_receipt_count = serializers.IntegerField(read_only=True)
    discrepancy_receipt_count = serializers.IntegerField(read_only=True)
    on_time_eligible_receipt_count = serializers.IntegerField(read_only=True)
    on_time_receipt_count = serializers.IntegerField(read_only=True)
    on_time_rate_available = serializers.BooleanField(read_only=True)
    average_quality_rating = serializers.CharField(
        read_only=True, allow_null=True
    )
    quality_rating_count = serializers.IntegerField(read_only=True)
    total_purchase_line_value_toman = serializers.IntegerField(read_only=True)
    total_supplier_payments_toman = serializers.IntegerField(read_only=True)
    availability = SupplierPerformanceAvailabilitySerializer(read_only=True)


class SourcingProductionJobSerializer(StrictSerializer):
    production_job_id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    actual_cost_toman = serializers.IntegerField(read_only=True, allow_null=True)


class SourcingProductionSerializer(StrictSerializer):
    available = serializers.BooleanField(read_only=True)
    jobs = SourcingProductionJobSerializer(many=True, read_only=True)
    recorded_total_toman = serializers.IntegerField(read_only=True, allow_null=True)


class SourcingOutsourcingRecordSerializer(StrictSerializer):
    outsourced_production_id = serializers.UUIDField(read_only=True)
    production_job_id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    cost_toman = serializers.IntegerField(read_only=True, allow_null=True)


class SourcingOutsourcingSerializer(StrictSerializer):
    available = serializers.BooleanField(read_only=True)
    records = SourcingOutsourcingRecordSerializer(many=True, read_only=True)
    recorded_total_toman = serializers.IntegerField(read_only=True, allow_null=True)


class SourcingPurchaseOrderSerializer(StrictSerializer):
    purchase_order_id = serializers.UUIDField(read_only=True)
    po_number = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    line_total_toman = serializers.IntegerField(read_only=True)


class SourcingPurchasingSerializer(StrictSerializer):
    available = serializers.BooleanField(read_only=True)
    purchase_orders = SourcingPurchaseOrderSerializer(many=True, read_only=True)
    recorded_total_toman = serializers.IntegerField(read_only=True, allow_null=True)


class SourcingComparisonSerializer(StrictSerializer):
    order_id = serializers.UUIDField(read_only=True)
    production = SourcingProductionSerializer(read_only=True)
    outsourcing = SourcingOutsourcingSerializer(read_only=True)
    purchasing = SourcingPurchasingSerializer(read_only=True)
    recommendation = serializers.CharField(read_only=True, allow_null=True)


# --- Write serializers -------------------------------------------------------


class SupplierCreateSerializer(RequestIdMixin):
    code = serializers.CharField(max_length=MAX_CODE_LENGTH)
    name = serializers.CharField(max_length=MAX_NAME_LENGTH)
    legal_name = serializers.CharField(
        max_length=MAX_LEGAL_NAME_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    phone = serializers.CharField(
        max_length=MAX_PHONE_LENGTH, required=False, allow_blank=True, default=""
    )
    email = serializers.EmailField(
        max_length=MAX_EMAIL_LENGTH, required=False, allow_blank=True, default=""
    )
    address = serializers.CharField(
        max_length=MAX_ADDRESS_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class SupplierUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(
        max_length=MAX_NAME_LENGTH, required=False, allow_blank=False
    )
    legal_name = serializers.CharField(
        max_length=MAX_LEGAL_NAME_LENGTH,
        required=False,
        allow_blank=True,
    )
    phone = serializers.CharField(
        max_length=MAX_PHONE_LENGTH, required=False, allow_blank=True
    )
    email = serializers.EmailField(
        max_length=MAX_EMAIL_LENGTH, required=False, allow_blank=True
    )
    address = serializers.CharField(
        max_length=MAX_ADDRESS_LENGTH, required=False, allow_blank=True
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(
            field in attrs
            for field in (
                "name",
                "legal_name",
                "phone",
                "email",
                "address",
                "notes",
                "is_active",
            )
        ):
            raise serializers.ValidationError("At least one field must be supplied.")
        return attrs


class SupplierContactCreateSerializer(RequestIdMixin):
    supplier = serializers.UUIDField()
    name = serializers.CharField(max_length=MAX_NAME_LENGTH)
    role = serializers.CharField(
        max_length=MAX_NAME_LENGTH, required=False, allow_blank=True, default=""
    )
    phone = serializers.CharField(
        max_length=MAX_PHONE_LENGTH, required=False, allow_blank=True, default=""
    )
    email = serializers.EmailField(
        max_length=MAX_EMAIL_LENGTH, required=False, allow_blank=True, default=""
    )
    is_primary = serializers.BooleanField(required=False, default=False)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )
    is_active = serializers.BooleanField(required=False, default=True)


class SupplierContactUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(
        max_length=MAX_NAME_LENGTH, required=False, allow_blank=False
    )
    role = serializers.CharField(
        max_length=MAX_NAME_LENGTH, required=False, allow_blank=True
    )
    phone = serializers.CharField(
        max_length=MAX_PHONE_LENGTH, required=False, allow_blank=True
    )
    email = serializers.EmailField(
        max_length=MAX_EMAIL_LENGTH, required=False, allow_blank=True
    )
    is_primary = serializers.BooleanField(required=False)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(
            field in attrs
            for field in (
                "name",
                "role",
                "phone",
                "email",
                "is_primary",
                "notes",
                "is_active",
            )
        ):
            raise serializers.ValidationError("At least one field must be supplied.")
        return attrs


class SupplierProductCreateSerializer(RequestIdMixin):
    supplier = serializers.UUIDField()
    material = serializers.UUIDField(required=False, allow_null=True, default=None)
    product = serializers.UUIDField(required=False, allow_null=True, default=None)
    supplier_sku = serializers.CharField(
        max_length=MAX_SUPPLIER_SKU_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    unit = serializers.CharField(
        max_length=MAX_UNIT_LENGTH, required=False, allow_blank=True, default=""
    )
    unit_price_toman = NonNegativeTomanField(
        required=False, allow_null=True, default=None
    )
    lead_time_days = serializers.IntegerField(
        min_value=0,
        max_value=2_147_483_647,
        required=False,
        allow_null=True,
        default=None,
    )
    minimum_order_quantity = StrictDecimalField(
        min_value=Decimal("0.001"),
        required=False,
        allow_null=True,
        default=None,
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )
    is_active = serializers.BooleanField(required=False, default=True)


class SupplierProductUpdateSerializer(RequestIdMixin):
    material = serializers.UUIDField(required=False, allow_null=True)
    product = serializers.UUIDField(required=False, allow_null=True)
    supplier_sku = serializers.CharField(
        max_length=MAX_SUPPLIER_SKU_LENGTH, required=False, allow_blank=True
    )
    description = serializers.CharField(
        max_length=MAX_DESCRIPTION_LENGTH, required=False, allow_blank=True
    )
    unit = serializers.CharField(
        max_length=MAX_UNIT_LENGTH, required=False, allow_blank=True
    )
    unit_price_toman = NonNegativeTomanField(required=False, allow_null=True)
    lead_time_days = serializers.IntegerField(
        min_value=0,
        max_value=2_147_483_647,
        required=False,
        allow_null=True,
    )
    minimum_order_quantity = StrictDecimalField(
        min_value=Decimal("0.001"), required=False, allow_null=True
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not any(
            field in attrs
            for field in (
                "material",
                "product",
                "supplier_sku",
                "description",
                "unit",
                "unit_price_toman",
                "lead_time_days",
                "minimum_order_quantity",
                "notes",
                "is_active",
            )
        ):
            raise serializers.ValidationError("At least one field must be supplied.")
        return attrs


class PriceInquiryCreateSerializer(RequestIdMixin):
    supplier = serializers.UUIDField()
    material = serializers.UUIDField(required=False, allow_null=True, default=None)
    product = serializers.UUIDField(required=False, allow_null=True, default=None)
    description = serializers.CharField(max_length=MAX_DESCRIPTION_LENGTH)
    quantity = StrictDecimalField(min_value=Decimal("0.001"))
    unit = serializers.CharField(max_length=MAX_UNIT_LENGTH)


class RespondPriceInquirySerializer(RequestIdMixin):
    quoted_unit_price_toman = NonNegativeTomanField()
    quoted_lead_time_days = serializers.IntegerField(
        min_value=0,
        max_value=2_147_483_647,
        required=False,
        allow_null=True,
        default=None,
    )
    valid_until = serializers.DateField(required=False, allow_null=True, default=None)
    response_notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class ClosePriceInquirySerializer(RequestIdMixin):
    close_reason = serializers.CharField(max_length=MAX_REASON_LENGTH)


class PurchaseOrderItemInputSerializer(StrictSerializer):
    material = serializers.UUIDField(required=False, allow_null=True, default=None)
    supplier_product = serializers.UUIDField(
        required=False, allow_null=True, default=None
    )
    description = serializers.CharField(max_length=MAX_DESCRIPTION_LENGTH)
    quantity = StrictDecimalField(min_value=Decimal("0.001"))
    unit = serializers.CharField(max_length=MAX_UNIT_LENGTH)
    unit_price_toman = NonNegativeTomanField()


class PurchaseOrderCreateSerializer(RequestIdMixin):
    supplier = serializers.UUIDField()
    order = serializers.UUIDField(required=False, allow_null=True, default=None)
    expected_delivery_date = serializers.DateField(
        required=False, allow_null=True, default=None
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )
    items = PurchaseOrderItemInputSerializer(many=True)

    def validate_items(self, value):
        if not value:
            raise serializers.ValidationError(
                "A purchase order requires at least one item."
            )
        return value


class CancelPurchaseOrderSerializer(RequestIdMixin):
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH)


class GoodsReceiptCreateSerializer(RequestIdMixin):
    purchase_order = serializers.UUIDField()
    item = serializers.UUIDField()
    received_quantity = StrictDecimalField(min_value=Decimal("0.001"))
    accepted_quantity = StrictDecimalField(min_value=Decimal("0"))
    location = serializers.UUIDField(required=False, allow_null=True, default=None)
    lot = serializers.UUIDField(required=False, allow_null=True, default=None)
    discrepancy_reason = serializers.CharField(
        max_length=MAX_REASON_LENGTH, required=False, allow_blank=True, default=""
    )
    quality_rating = serializers.IntegerField(
        min_value=1,
        max_value=5,
        required=False,
        allow_null=True,
        default=None,
    )
    quality_notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class SupplierInvoiceCreateSerializer(RequestIdMixin):
    supplier = serializers.UUIDField()
    purchase_order = serializers.UUIDField()
    supplier_invoice_number = serializers.CharField(
        max_length=MAX_SUPPLIER_INVOICE_NUMBER_LENGTH
    )
    amount_toman = PositiveTomanField()
    issue_date = serializers.DateField()
    due_date = serializers.DateField(required=False, allow_null=True, default=None)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class SupplierPaymentCreateSerializer(RequestIdMixin):
    supplier_invoice = serializers.UUIDField()
    amount_toman = PositiveTomanField()
    method = serializers.ChoiceField(choices=SupplierPaymentMethod.choices)
    cash_account = serializers.UUIDField()
    reference_text = serializers.CharField(
        max_length=MAX_REFERENCE_TEXT_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    paid_at = AwareDateTimeField(required=False, allow_null=True, default=None)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )
