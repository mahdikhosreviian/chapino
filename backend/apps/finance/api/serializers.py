"""API serializers for the Finance domain."""

from __future__ import annotations

from django.utils import timezone as django_timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from apps.finance.constants import (
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_REASON_LENGTH,
    MAX_RECONCILIATION_NOTE_LENGTH,
    MAX_REFERENCE_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    CashAccountType,
    CreditDirection,
    PaymentMethod,
    RefundMethod,
)
from apps.finance.models import (
    CashAccount,
    CreditLedger,
    CustomerReceivable,
    Expense,
    FinancialTransaction,
    Invoice,
    InvoiceItem,
    Payment,
    PaymentAllocation,
    Refund,
    SupplierPayable,
)

_TOMAN_MAX = 9_223_372_036_854_775_807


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


class TomanAmountField(serializers.IntegerField):
    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", 1)
        kwargs.setdefault("max_value", _TOMAN_MAX)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, (bool, float)):
            raise serializers.ValidationError("Must be an integer Toman amount.")
        return super().to_internal_value(data)


# --- Read serializers --------------------------------------------------------


class CashAccountSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)

    class Meta:
        model = CashAccount
        fields = [
            "id",
            "code",
            "name",
            "account_type",
            "currency",
            "is_active",
            "notes",
            "created_at",
            "updated_at",
        ]


class CashAccountBalanceSerializer(StrictSerializer):
    cash_account_id = serializers.UUIDField(read_only=True)
    code = serializers.CharField(read_only=True)
    currency = serializers.CharField(read_only=True)
    total_in_toman = serializers.IntegerField(read_only=True)
    total_out_toman = serializers.IntegerField(read_only=True)
    balance_toman = serializers.IntegerField(read_only=True)
    transaction_count = serializers.IntegerField(read_only=True)


class FinancialTransactionSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    cash_account_id = serializers.UUIDField(read_only=True)
    reference_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = FinancialTransaction
        fields = [
            "id",
            "txn_number",
            "cash_account_id",
            "direction",
            "category",
            "amount_toman",
            "occurred_at",
            "reference_type",
            "reference_id",
            "description",
            "created_by_id",
            "request_id",
            "created_at",
        ]


class PaymentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    customer_id = serializers.UUIDField(read_only=True)
    cash_account_id = serializers.UUIDField(read_only=True, allow_null=True)
    confirmed_by_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "payment_number",
            "customer_id",
            "amount_toman",
            "method",
            "status",
            "cash_account_id",
            "provider",
            "provider_transaction_id",
            "reference_text",
            "paid_at",
            "confirmed_at",
            "confirmed_by_id",
            "failure_reason",
            "last_reconciled_at",
            "reconciliation_note",
            "request_id",
            "created_at",
            "updated_at",
        ]


class PaymentAllocationSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    payment_id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    allocated_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = PaymentAllocation
        fields = [
            "id",
            "payment_id",
            "order_id",
            "amount_toman",
            "allocated_by_id",
            "allocated_at",
            "notes",
            "request_id",
            "created_at",
        ]


class RefundSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    payment_id = serializers.UUIDField(read_only=True)
    customer_id = serializers.UUIDField(read_only=True)
    cash_account_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = Refund
        fields = [
            "id",
            "refund_number",
            "payment_id",
            "customer_id",
            "amount_toman",
            "method",
            "status",
            "cash_account_id",
            "reason",
            "provider_refund_reference",
            "refunded_at",
            "created_by_id",
            "request_id",
            "created_at",
        ]


class InvoiceItemSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    invoice_id = serializers.UUIDField(read_only=True)
    order_item_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = InvoiceItem
        fields = [
            "id",
            "invoice_id",
            "line_number",
            "order_item_id",
            "description",
            "quantity",
            "line_total_toman",
            "created_at",
        ]


class InvoiceSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    customer_id = serializers.UUIDField(read_only=True)
    issued_by_id = serializers.UUIDField(read_only=True)
    items = InvoiceItemSerializer(many=True, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            "id",
            "invoice_number",
            "order_id",
            "customer_id",
            "currency",
            "subtotal_toman",
            "adjustments_total_toman",
            "grand_total_toman",
            "issued_by_id",
            "issued_at",
            "request_id",
            "created_at",
            "items",
        ]


class CustomerReceivableSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    invoice_id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    customer_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = CustomerReceivable
        fields = [
            "id",
            "invoice_id",
            "order_id",
            "customer_id",
            "original_amount_toman",
            "paid_amount_toman",
            "outstanding_amount_toman",
            "status",
            "created_at",
            "updated_at",
        ]


class SupplierPayableSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)

    class Meta:
        model = SupplierPayable
        fields = [
            "id",
            "supplier_id",
            "supplier_name",
            "supplier_invoice_id",
            "supplier_invoice_number",
            "original_amount_toman",
            "paid_amount_toman",
            "outstanding_amount_toman",
            "status",
            "created_at",
            "updated_at",
        ]


class ExpenseSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    cash_account_id = serializers.UUIDField(read_only=True)
    created_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = Expense
        fields = [
            "id",
            "expense_number",
            "cash_account_id",
            "category",
            "description",
            "amount_toman",
            "incurred_at",
            "reference_text",
            "created_by_id",
            "request_id",
            "created_at",
        ]


class CreditLedgerSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(read_only=True)
    customer_id = serializers.UUIDField(read_only=True)
    recorded_by_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = CreditLedger
        fields = [
            "id",
            "customer_id",
            "direction",
            "amount_toman",
            "reason",
            "reference_text",
            "recorded_by_id",
            "recorded_at",
            "request_id",
            "created_at",
        ]


# --- Write serializers -------------------------------------------------------


class CashAccountCreateSerializer(RequestIdMixin):
    code = serializers.CharField(max_length=MAX_CODE_LENGTH)
    name = serializers.CharField(max_length=MAX_NAME_LENGTH)
    account_type = serializers.ChoiceField(choices=CashAccountType.choices)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class CashAccountUpdateSerializer(RequestIdMixin):
    name = serializers.CharField(max_length=MAX_NAME_LENGTH, required=False)
    account_type = serializers.ChoiceField(
        choices=CashAccountType.choices, required=False
    )
    is_active = serializers.BooleanField(required=False)
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True
    )


class PaymentAllocationInputSerializer(StrictSerializer):
    order = serializers.UUIDField()
    amount_toman = TomanAmountField()
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class PaymentCreateSerializer(RequestIdMixin):
    customer = serializers.UUIDField()
    amount_toman = TomanAmountField()
    method = serializers.ChoiceField(choices=PaymentMethod.choices)
    cash_account = serializers.UUIDField()
    reference_text = serializers.CharField(
        max_length=MAX_REFERENCE_LENGTH, required=False, allow_blank=True, default=""
    )
    callback_url = serializers.CharField(
        max_length=500, required=False, allow_blank=True, default=""
    )
    paid_at = AwareDateTimeField(required=False, allow_null=True)
    allocations = PaymentAllocationInputSerializer(
        many=True, required=False, default=list
    )

    def validate(self, attrs):
        if attrs.get("method") == PaymentMethod.ONLINE_GATEWAY:
            if attrs.get("allocations"):
                raise serializers.ValidationError(
                    {
                        "allocations": [
                            "Online gateway payments cannot be allocated before confirmation."
                        ]
                    }
                )
            if attrs.get("paid_at") is not None:
                raise serializers.ValidationError(
                    {
                        "paid_at": [
                            "Online gateway payments record their paid time on confirmation."
                        ]
                    }
                )
        elif attrs.get("callback_url"):
            raise serializers.ValidationError(
                {
                    "callback_url": [
                        "callback_url is only valid for online gateway payments."
                    ]
                }
            )
        return attrs


class AllocationCreateSerializer(RequestIdMixin):
    order = serializers.UUIDField()
    amount_toman = TomanAmountField()
    notes = serializers.CharField(
        max_length=MAX_NOTES_LENGTH, required=False, allow_blank=True, default=""
    )


class ReconcileCreateSerializer(RequestIdMixin):
    reconciliation_note = serializers.CharField(
        max_length=MAX_RECONCILIATION_NOTE_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )


class RefundCreateSerializer(RequestIdMixin):
    payment = serializers.UUIDField()
    amount_toman = TomanAmountField()
    method = serializers.ChoiceField(choices=RefundMethod.choices)
    cash_account = serializers.UUIDField()
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH)
    refunded_at = AwareDateTimeField(required=False, allow_null=True)


class InvoiceCreateSerializer(RequestIdMixin):
    order = serializers.UUIDField()


class ExpenseCreateSerializer(RequestIdMixin):
    cash_account = serializers.UUIDField()
    category = serializers.CharField(max_length=MAX_CODE_LENGTH)
    description = serializers.CharField(max_length=MAX_DESCRIPTION_LENGTH)
    amount_toman = TomanAmountField()
    incurred_at = AwareDateTimeField(required=False, allow_null=True)
    reference_text = serializers.CharField(
        max_length=MAX_REFERENCE_LENGTH, required=False, allow_blank=True, default=""
    )


class CreditLedgerCreateSerializer(RequestIdMixin):
    customer = serializers.UUIDField()
    direction = serializers.ChoiceField(choices=CreditDirection.choices)
    amount_toman = TomanAmountField()
    reason = serializers.CharField(max_length=MAX_REASON_LENGTH)
    reference_text = serializers.CharField(
        max_length=MAX_REFERENCE_LENGTH, required=False, allow_blank=True, default=""
    )
