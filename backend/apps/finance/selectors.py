"""Read-side query helpers for the Finance domain."""

from __future__ import annotations

from .models import (
    CashAccount,
    CreditLedger,
    CustomerReceivable,
    Expense,
    FinancialTransaction,
    Invoice,
    Payment,
    PaymentAllocation,
    Refund,
    SupplierPayable,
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


def cash_account_queryset(params=None):
    qs = CashAccount.objects.all().order_by("code")
    if params:
        if params.get("account_type"):
            qs = qs.filter(account_type=params["account_type"])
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


def transaction_queryset(params=None):
    qs = FinancialTransaction.objects.select_related(
        "cash_account", "created_by"
    ).order_by("-occurred_at", "-created_at")
    if params:
        if params.get("cash_account"):
            qs = qs.filter(cash_account_id=params["cash_account"])
        if params.get("direction"):
            qs = qs.filter(direction=params["direction"])
        if params.get("category"):
            qs = qs.filter(category=params["category"])
    return qs


def payment_queryset(params=None):
    qs = Payment.objects.select_related(
        "customer", "cash_account", "created_by", "confirmed_by"
    ).order_by("-created_at")
    if params:
        if params.get("customer"):
            qs = qs.filter(customer_id=params["customer"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("method"):
            qs = qs.filter(method=params["method"])
        if params.get("cash_account"):
            qs = qs.filter(cash_account_id=params["cash_account"])
    return qs


def allocation_queryset(params=None):
    qs = PaymentAllocation.objects.select_related(
        "payment", "order", "allocated_by"
    ).order_by("-allocated_at", "-created_at")
    if params:
        if params.get("payment"):
            qs = qs.filter(payment_id=params["payment"])
        if params.get("order"):
            qs = qs.filter(order_id=params["order"])
    return qs


def refund_queryset(params=None):
    qs = Refund.objects.select_related(
        "payment", "customer", "cash_account", "created_by"
    ).order_by("-refunded_at", "-created_at")
    if params:
        if params.get("payment"):
            qs = qs.filter(payment_id=params["payment"])
        if params.get("customer"):
            qs = qs.filter(customer_id=params["customer"])
        if params.get("method"):
            qs = qs.filter(method=params["method"])
    return qs


def invoice_queryset(params=None):
    qs = Invoice.objects.select_related(
        "order", "customer", "issued_by"
    ).prefetch_related("items").order_by("-issued_at", "-created_at")
    if params:
        if params.get("order"):
            qs = qs.filter(order_id=params["order"])
        if params.get("customer"):
            qs = qs.filter(customer_id=params["customer"])
    return qs


def receivable_queryset(params=None):
    qs = CustomerReceivable.objects.select_related(
        "invoice", "order", "customer"
    ).order_by("-created_at")
    if params:
        if params.get("order"):
            qs = qs.filter(order_id=params["order"])
        if params.get("customer"):
            qs = qs.filter(customer_id=params["customer"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("invoice"):
            qs = qs.filter(invoice_id=params["invoice"])
    return qs


def payable_queryset(params=None):
    qs = SupplierPayable.objects.all().order_by("-created_at")
    if params:
        if params.get("supplier"):
            qs = qs.filter(supplier_id=params["supplier"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("supplier_invoice"):
            qs = qs.filter(supplier_invoice_id=params["supplier_invoice"])
    return qs


def expense_queryset(params=None):
    qs = Expense.objects.select_related(
        "cash_account", "created_by"
    ).order_by("-incurred_at", "-created_at")
    if params:
        if params.get("cash_account"):
            qs = qs.filter(cash_account_id=params["cash_account"])
        if params.get("category"):
            qs = qs.filter(category=params["category"])
    return qs


def credit_queryset(params=None):
    qs = CreditLedger.objects.select_related(
        "customer", "recorded_by"
    ).order_by("-recorded_at", "-created_at")
    if params:
        if params.get("customer"):
            qs = qs.filter(customer_id=params["customer"])
        if params.get("direction"):
            qs = qs.filter(direction=params["direction"])
    return qs
