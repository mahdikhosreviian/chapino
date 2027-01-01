"""Finance domain models and database constraints.

All money values are integer Toman (``TOM``). Financial transactions are an
append-only ledger; payments, allocations, refunds, expenses, invoices, credit
entries and supplier payables are immutable or strictly controlled. PostgreSQL
triggers in migration 0002 provide a backstop for these invariants.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.common.domain import (
    CODE_REGEX,
    HASH_REGEX,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
)
from apps.common.models import BaseModel

from .constants import (
    CURRENCY_TOMAN,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_IDEMPOTENCY_OPERATION_LENGTH,
    MAX_IDEMPOTENCY_RESULT_ID_LENGTH,
    MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_PROVIDER_LENGTH,
    MAX_PROVIDER_TRANSACTION_LENGTH,
    MAX_REASON_LENGTH,
    MAX_RECONCILIATION_NOTE_LENGTH,
    MAX_REFERENCE_LENGTH,
    MAX_REFERENCE_TYPE_LENGTH,
    NUMBER_REGEXES,
    CashAccountType,
    CreditDirection,
    PayableStatus,
    PaymentMethod,
    PaymentStatus,
    ReceivableStatus,
    RefundMethod,
    RefundStatus,
    TransactionCategory,
    TransactionDirection,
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


def _hash_constraint(field_name: str, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__regex": HASH_REGEX}),
        name=name,
    )


def _balance_status_constraint(prefix: str, status_field: str, statuses) -> list:
    open_status, partial_status, settled_status = statuses
    return [
        models.CheckConstraint(
            condition=Q(original_amount_toman__gt=0),
            name=f"{prefix}_original_positive",
        ),
        models.CheckConstraint(
            condition=Q(paid_amount_toman__gte=0)
            & Q(outstanding_amount_toman__gte=0),
            name=f"{prefix}_amounts_nonnegative",
        ),
        models.CheckConstraint(
            condition=Q(paid_amount_toman__lte=F("original_amount_toman")),
            name=f"{prefix}_paid_bounded",
        ),
        models.CheckConstraint(
            condition=Q(
                outstanding_amount_toman=(
                    F("original_amount_toman") - F("paid_amount_toman")
                )
            ),
            name=f"{prefix}_outstanding_invariant",
        ),
        models.CheckConstraint(
            condition=(
                Q(**{status_field: open_status}, paid_amount_toman=0)
                | Q(
                    **{status_field: partial_status},
                    paid_amount_toman__gt=0,
                    outstanding_amount_toman__gt=0,
                )
                | Q(
                    **{status_field: settled_status},
                    paid_amount_toman=F("original_amount_toman"),
                    outstanding_amount_toman=0,
                )
            ),
            name=f"{prefix}_status_consistent",
        ),
    ]


class CashAccount(BaseModel):
    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    account_type = models.CharField(
        max_length=24, choices=CashAccountType.choices
    )
    currency = models.CharField(max_length=3, default=CURRENCY_TOMAN)
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.TextField(
        max_length=MAX_NOTES_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["code"]
        permissions = [
            ("view_finance", "Can view finance ledger and records"),
            ("manage_cashaccount", "Can manage cash accounts"),
            ("record_payment", "Can record customer payments"),
            ("allocate_payment", "Can allocate customer payments to orders"),
            ("reconcile_payment", "Can reconcile online payments"),
            ("manage_invoice", "Can issue customer invoices"),
            ("record_refund", "Can record refunds"),
            ("record_expense", "Can record expenses"),
            ("manage_credit", "Can record manual credit ledger entries"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="finance_cash_account_code_format",
            ),
            _nonblank_constraint("name", "finance_cash_account_name_nonblank"),
            _enum_constraint(
                "account_type",
                CashAccountType.choices,
                "finance_cash_account_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(currency=CURRENCY_TOMAN),
                name="finance_cash_account_currency_toman",
            ),
        ]


class FinancialTransaction(BaseModel):
    txn_number = models.CharField(max_length=64, unique=True)
    cash_account = models.ForeignKey(
        CashAccount, on_delete=models.PROTECT, related_name="transactions"
    )
    direction = models.CharField(
        max_length=8, choices=TransactionDirection.choices
    )
    category = models.CharField(
        max_length=32, choices=TransactionCategory.choices
    )
    amount_toman = models.BigIntegerField()
    occurred_at = models.DateTimeField()
    reference_type = models.CharField(
        max_length=MAX_REFERENCE_TYPE_LENGTH, blank=True, default=""
    )
    reference_id = models.UUIDField(null=True, blank=True)
    description = models.TextField(max_length=MAX_DESCRIPTION_LENGTH)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="finance_transactions_created",
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-occurred_at", "-created_at"]
        indexes = [
            models.Index(
                fields=["cash_account", "occurred_at"],
                name="fin_txn_account_occurred_idx",
            ),
            models.Index(
                fields=["category", "occurred_at"],
                name="fin_txn_category_occurred_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(txn_number__regex=NUMBER_REGEXES["TXN"]),
                name="finance_txn_number_format",
            ),
            _enum_constraint(
                "direction",
                TransactionDirection.choices,
                "finance_txn_direction_valid",
            ),
            _enum_constraint(
                "category",
                TransactionCategory.choices,
                "finance_txn_category_valid",
            ),
            models.CheckConstraint(
                condition=Q(amount_toman__gt=0),
                name="finance_txn_amount_positive",
            ),
            _nonblank_constraint("description", "finance_txn_description_nonblank"),
            models.UniqueConstraint(
                fields=["reference_type", "reference_id"],
                condition=Q(reference_type__gt="", reference_id__isnull=False),
                name="finance_txn_reference_unique",
            ),
        ]


class Invoice(BaseModel):
    invoice_number = models.CharField(max_length=64, unique=True)
    order = models.OneToOneField(
        "orders.Order", on_delete=models.PROTECT, related_name="invoice"
    )
    customer = models.ForeignKey(
        "customers.Customer", on_delete=models.PROTECT, related_name="invoices"
    )
    currency = models.CharField(max_length=3, default=CURRENCY_TOMAN)
    subtotal_toman = models.BigIntegerField()
    adjustments_total_toman = models.BigIntegerField(default=0)
    grand_total_toman = models.BigIntegerField()
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="invoices_issued",
    )
    issued_at = models.DateTimeField()
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-issued_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(invoice_number__regex=NUMBER_REGEXES["INV"]),
                name="finance_invoice_number_format",
            ),
            models.CheckConstraint(
                condition=Q(currency=CURRENCY_TOMAN),
                name="finance_invoice_currency_toman",
            ),
            models.CheckConstraint(
                condition=Q(subtotal_toman__gte=0),
                name="finance_invoice_subtotal_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(grand_total_toman__gt=0),
                name="finance_invoice_grand_total_positive",
            ),
            models.CheckConstraint(
                condition=Q(
                    grand_total_toman=(
                        F("subtotal_toman") + F("adjustments_total_toman")
                    )
                ),
                name="finance_invoice_total_invariant",
            ),
        ]


class InvoiceItem(BaseModel):
    invoice = models.ForeignKey(
        Invoice, on_delete=models.PROTECT, related_name="items"
    )
    line_number = models.PositiveIntegerField()
    order_item = models.ForeignKey(
        "orders.OrderItem",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoice_items",
    )
    description = models.TextField(max_length=MAX_DESCRIPTION_LENGTH)
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS,
        decimal_places=QUANTITY_DECIMAL_PLACES,
    )
    line_total_toman = models.BigIntegerField()

    class Meta:
        ordering = ["invoice", "line_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "line_number"],
                name="finance_invoice_item_line_unique",
            ),
            models.CheckConstraint(
                condition=Q(line_number__gte=1),
                name="finance_invoice_item_line_positive",
            ),
            _nonblank_constraint(
                "description", "finance_invoice_item_description_nonblank"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="finance_invoice_item_quantity_positive",
            ),
        ]


class CustomerReceivable(BaseModel):
    invoice = models.OneToOneField(
        Invoice, on_delete=models.PROTECT, related_name="receivable"
    )
    order = models.ForeignKey(
        "orders.Order", on_delete=models.PROTECT, related_name="receivables"
    )
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        related_name="receivables",
    )
    original_amount_toman = models.BigIntegerField()
    paid_amount_toman = models.BigIntegerField(default=0)
    outstanding_amount_toman = models.BigIntegerField()
    status = models.CharField(
        max_length=16,
        choices=ReceivableStatus.choices,
        default=ReceivableStatus.OPEN,
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = _balance_status_constraint(
            "finance_receivable",
            "status",
            (
                ReceivableStatus.OPEN,
                ReceivableStatus.PARTIAL,
                ReceivableStatus.SETTLED,
            ),
        ) + [
            _enum_constraint(
                "status",
                ReceivableStatus.choices,
                "finance_receivable_status_valid",
            ),
            models.UniqueConstraint(
                fields=["order"],
                name="finance_receivable_order_unique",
            ),
        ]


class Payment(BaseModel):
    payment_number = models.CharField(max_length=64, unique=True)
    customer = models.ForeignKey(
        "customers.Customer", on_delete=models.PROTECT, related_name="payments"
    )
    amount_toman = models.BigIntegerField()
    method = models.CharField(max_length=24, choices=PaymentMethod.choices)
    status = models.CharField(
        max_length=16,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
        db_index=True,
    )
    cash_account = models.ForeignKey(
        CashAccount,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    provider = models.CharField(
        max_length=MAX_PROVIDER_LENGTH, blank=True, default=""
    )
    provider_transaction_id = models.CharField(
        max_length=MAX_PROVIDER_TRANSACTION_LENGTH, blank=True, default=""
    )
    reference_text = models.CharField(
        max_length=MAX_REFERENCE_LENGTH, blank=True, default=""
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    failure_reason = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    last_reconciled_at = models.DateTimeField(null=True, blank=True)
    reconciliation_note = models.TextField(
        max_length=MAX_RECONCILIATION_NOTE_LENGTH, blank=True, default=""
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payments_created",
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["customer", "status"], name="fin_payment_customer_idx"
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(payment_number__regex=NUMBER_REGEXES["PAY"]),
                name="finance_payment_number_format",
            ),
            models.CheckConstraint(
                condition=Q(amount_toman__gt=0),
                name="finance_payment_amount_positive",
            ),
            _enum_constraint(
                "method", PaymentMethod.choices, "finance_payment_method_valid"
            ),
            _enum_constraint(
                "status", PaymentStatus.choices, "finance_payment_status_valid"
            ),
            models.UniqueConstraint(
                fields=["provider", "provider_transaction_id"],
                condition=Q(
                    provider__gt="", provider_transaction_id__gt=""
                ),
                name="finance_payment_provider_authority_unique",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        method__in=[
                            PaymentMethod.CASH,
                            PaymentMethod.CARD_READER,
                            PaymentMethod.BANK_TRANSFER,
                        ],
                        provider="",
                        provider_transaction_id="",
                    )
                    | Q(
                        method=PaymentMethod.ONLINE_GATEWAY,
                        provider__regex=r"\S",
                        provider_transaction_id__regex=r"\S",
                    )
                ),
                name="finance_payment_method_provider_consistency",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=PaymentStatus.CONFIRMED,
                        confirmed_at__isnull=False,
                        paid_at__isnull=False,
                        cash_account__isnull=False,
                        failure_reason="",
                    )
                    | Q(
                        status=PaymentStatus.PENDING,
                        confirmed_at__isnull=True,
                        paid_at__isnull=True,
                        failure_reason="",
                    )
                    | Q(
                        status__in=[
                            PaymentStatus.FAILED,
                            PaymentStatus.CANCELLED,
                        ],
                        confirmed_at__isnull=True,
                        paid_at__isnull=True,
                        failure_reason__regex=r"\S",
                    )
                ),
                name="finance_payment_status_metadata",
            ),
        ]


class PaymentAllocation(BaseModel):
    payment = models.ForeignKey(
        Payment, on_delete=models.PROTECT, related_name="allocations"
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        related_name="payment_allocations",
    )
    amount_toman = models.BigIntegerField()
    allocated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payment_allocations_made",
    )
    allocated_at = models.DateTimeField()
    notes = models.TextField(
        max_length=MAX_NOTES_LENGTH, blank=True, default=""
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-allocated_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_toman__gt=0),
                name="finance_allocation_amount_positive",
            ),
        ]


class Refund(BaseModel):
    refund_number = models.CharField(max_length=64, unique=True)
    payment = models.ForeignKey(
        Payment, on_delete=models.PROTECT, related_name="refunds"
    )
    customer = models.ForeignKey(
        "customers.Customer", on_delete=models.PROTECT, related_name="refunds"
    )
    amount_toman = models.BigIntegerField()
    method = models.CharField(max_length=24, choices=RefundMethod.choices)
    status = models.CharField(
        max_length=16,
        choices=RefundStatus.choices,
        default=RefundStatus.RECORDED,
    )
    cash_account = models.ForeignKey(
        CashAccount,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="refunds",
    )
    reason = models.TextField(max_length=MAX_REASON_LENGTH)
    provider_refund_reference = models.CharField(
        max_length=MAX_PROVIDER_TRANSACTION_LENGTH, blank=True, default=""
    )
    refunded_at = models.DateTimeField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="refunds_recorded",
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-refunded_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(refund_number__regex=NUMBER_REGEXES["RFN"]),
                name="finance_refund_number_format",
            ),
            models.CheckConstraint(
                condition=Q(amount_toman__gt=0),
                name="finance_refund_amount_positive",
            ),
            _enum_constraint(
                "method", RefundMethod.choices, "finance_refund_method_valid"
            ),
            models.CheckConstraint(
                condition=Q(status=RefundStatus.RECORDED),
                name="finance_refund_status_recorded",
            ),
            _nonblank_constraint("reason", "finance_refund_reason_nonblank"),
            models.CheckConstraint(
                condition=(
                    Q(
                        method__in=[
                            RefundMethod.CASH,
                            RefundMethod.CARD_READER,
                            RefundMethod.BANK_TRANSFER,
                        ],
                        cash_account__isnull=False,
                        provider_refund_reference="",
                    )
                    | Q(
                        method=RefundMethod.ONLINE_GATEWAY,
                        cash_account__isnull=False,
                        provider_refund_reference__regex=r"\S",
                    )
                ),
                name="finance_refund_method_metadata",
            ),
        ]


class Expense(BaseModel):
    expense_number = models.CharField(max_length=64, unique=True)
    cash_account = models.ForeignKey(
        CashAccount, on_delete=models.PROTECT, related_name="expenses"
    )
    category = models.CharField(max_length=MAX_CODE_LENGTH)
    description = models.TextField(max_length=MAX_DESCRIPTION_LENGTH)
    amount_toman = models.BigIntegerField()
    incurred_at = models.DateTimeField()
    reference_text = models.CharField(
        max_length=MAX_REFERENCE_LENGTH, blank=True, default=""
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="expenses_recorded",
    )
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-incurred_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(expense_number__regex=NUMBER_REGEXES["EXP"]),
                name="finance_expense_number_format",
            ),
            models.CheckConstraint(
                condition=Q(amount_toman__gt=0),
                name="finance_expense_amount_positive",
            ),
            _nonblank_constraint("category", "finance_expense_category_nonblank"),
            _nonblank_constraint(
                "description", "finance_expense_description_nonblank"
            ),
        ]


class CreditLedger(BaseModel):
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        related_name="credit_entries",
    )
    direction = models.CharField(
        max_length=8, choices=CreditDirection.choices
    )
    amount_toman = models.BigIntegerField()
    reason = models.TextField(max_length=MAX_REASON_LENGTH)
    reference_text = models.CharField(
        max_length=MAX_REFERENCE_LENGTH, blank=True, default=""
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="credit_entries_recorded",
    )
    recorded_at = models.DateTimeField()
    request_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-recorded_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_toman__gt=0),
                name="finance_credit_amount_positive",
            ),
            _enum_constraint(
                "direction",
                CreditDirection.choices,
                "finance_credit_direction_valid",
            ),
            _nonblank_constraint("reason", "finance_credit_reason_nonblank"),
        ]


class SupplierPayable(BaseModel):
    supplier_id = models.UUIDField()
    supplier_name = models.CharField(max_length=MAX_NAME_LENGTH)
    supplier_invoice_id = models.UUIDField(unique=True)
    supplier_invoice_number = models.CharField(max_length=128)
    original_amount_toman = models.BigIntegerField()
    paid_amount_toman = models.BigIntegerField(default=0)
    outstanding_amount_toman = models.BigIntegerField()
    status = models.CharField(
        max_length=16, choices=PayableStatus.choices, default=PayableStatus.OPEN
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["supplier_id"], name="fin_payable_supplier_idx")
        ]
        constraints = _balance_status_constraint(
            "finance_payable",
            "status",
            (
                PayableStatus.OPEN,
                PayableStatus.PARTIAL,
                PayableStatus.PAID,
            ),
        ) + [
            _enum_constraint(
                "status",
                PayableStatus.choices,
                "finance_payable_status_valid",
            ),
            _nonblank_constraint(
                "supplier_name", "finance_payable_supplier_name_nonblank"
            ),
            _nonblank_constraint(
                "supplier_invoice_number",
                "finance_payable_invoice_number_nonblank",
            ),
        ]


class FinanceIdempotencyRecord(BaseModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="finance_idempotency_records",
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
                name="finance_idempotency_scope_key_unique",
            ),
            _hash_constraint(
                "request_hash", "finance_idempotency_request_hash_format"
            ),
            _hash_constraint(
                "response_hash", "finance_idempotency_response_hash_format"
            ),
            _nonblank_constraint(
                "operation", "finance_idempotency_operation_nonblank"
            ),
            _nonblank_constraint(
                "result_type", "finance_idempotency_result_type_nonblank"
            ),
            _nonblank_constraint(
                "result_id", "finance_idempotency_result_id_nonblank"
            ),
        ]
