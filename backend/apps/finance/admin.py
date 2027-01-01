"""Read-only Django Admin registrations for finance records."""

from django.contrib import admin

from .models import (
    CashAccount,
    CreditLedger,
    CustomerReceivable,
    Expense,
    FinancialTransaction,
    FinanceIdempotencyRecord,
    Invoice,
    InvoiceItem,
    Payment,
    PaymentAllocation,
    Refund,
    SupplierPayable,
)


class ReadOnlyFinanceAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CashAccount)
class CashAccountAdmin(ReadOnlyFinanceAdmin):
    list_display = ("code", "name", "account_type", "currency", "is_active")
    list_filter = ("account_type", "is_active")


@admin.register(FinancialTransaction)
class FinancialTransactionAdmin(ReadOnlyFinanceAdmin):
    list_display = (
        "txn_number",
        "cash_account",
        "direction",
        "category",
        "amount_toman",
        "occurred_at",
    )
    list_filter = ("direction", "category")


@admin.register(Invoice)
class InvoiceAdmin(ReadOnlyFinanceAdmin):
    list_display = (
        "invoice_number",
        "order",
        "customer",
        "grand_total_toman",
        "issued_at",
    )


@admin.register(InvoiceItem)
class InvoiceItemAdmin(ReadOnlyFinanceAdmin):
    list_display = ("invoice", "line_number", "description", "line_total_toman")


@admin.register(CustomerReceivable)
class CustomerReceivableAdmin(ReadOnlyFinanceAdmin):
    list_display = (
        "invoice",
        "customer",
        "original_amount_toman",
        "paid_amount_toman",
        "outstanding_amount_toman",
        "status",
    )
    list_filter = ("status",)


@admin.register(Payment)
class PaymentAdmin(ReadOnlyFinanceAdmin):
    list_display = (
        "payment_number",
        "customer",
        "amount_toman",
        "method",
        "status",
        "paid_at",
    )
    list_filter = ("method", "status")


@admin.register(PaymentAllocation)
class PaymentAllocationAdmin(ReadOnlyFinanceAdmin):
    list_display = ("payment", "order", "amount_toman", "allocated_at")


@admin.register(Refund)
class RefundAdmin(ReadOnlyFinanceAdmin):
    list_display = (
        "refund_number",
        "payment",
        "customer",
        "amount_toman",
        "method",
        "refunded_at",
    )
    list_filter = ("method",)


@admin.register(Expense)
class ExpenseAdmin(ReadOnlyFinanceAdmin):
    list_display = (
        "expense_number",
        "cash_account",
        "category",
        "amount_toman",
        "incurred_at",
    )
    list_filter = ("category",)


@admin.register(CreditLedger)
class CreditLedgerAdmin(ReadOnlyFinanceAdmin):
    list_display = (
        "customer",
        "direction",
        "amount_toman",
        "recorded_by",
        "recorded_at",
    )
    list_filter = ("direction",)


@admin.register(SupplierPayable)
class SupplierPayableAdmin(ReadOnlyFinanceAdmin):
    list_display = (
        "supplier_name",
        "supplier_invoice_number",
        "original_amount_toman",
        "outstanding_amount_toman",
        "status",
    )
    list_filter = ("status",)


@admin.register(FinanceIdempotencyRecord)
class FinanceIdempotencyRecordAdmin(ReadOnlyFinanceAdmin):
    list_display = ("actor", "operation", "idempotency_key", "created_at")
