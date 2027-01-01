"""Constants for the Sprint 7 Finance domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

CURRENCY_TOMAN = "TOM"
MAX_CODE_LENGTH = 64
MAX_NAME_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 4000
MAX_NOTES_LENGTH = 4000
MAX_REASON_LENGTH = 4000
MAX_REFERENCE_LENGTH = 255
MAX_REFERENCE_TYPE_LENGTH = 64
MAX_PROVIDER_LENGTH = 64
MAX_PROVIDER_TRANSACTION_LENGTH = 128
MAX_RECONCILIATION_NOTE_LENGTH = 4000
MAX_REQUEST_ID_LENGTH = 64
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MAX_IDEMPOTENCY_OPERATION_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_ID_LENGTH = 128

NUMBER_REGEXES = {
    "TXN": r"^TXN-[0-9A-F]{32}$",
    "INV": r"^INV-[0-9A-F]{32}$",
    "PAY": r"^PAY-[0-9A-F]{32}$",
    "RFN": r"^RFN-[0-9A-F]{32}$",
    "EXP": r"^EXP-[0-9A-F]{32}$",
}

FINANCE_PERMISSIONS = {
    "view": "finance.view_finance",
    "manage_cash_account": "finance.manage_cashaccount",
    "record_payment": "finance.record_payment",
    "allocate_payment": "finance.allocate_payment",
    "reconcile_payment": "finance.reconcile_payment",
    "manage_invoice": "finance.manage_invoice",
    "record_refund": "finance.record_refund",
    "record_expense": "finance.record_expense",
    "manage_credit": "finance.manage_credit",
}

OPERATION_CASH_ACCOUNT_CREATE = "finance.cash_account.create"
OPERATION_CASH_ACCOUNT_UPDATE = "finance.cash_account.update"
OPERATION_PAYMENT_MANUAL = "finance.payment.manual"
OPERATION_PAYMENT_ONLINE_CREATE = "finance.payment.online.create"
OPERATION_PAYMENT_ALLOCATE = "finance.payment.allocate"
OPERATION_PAYMENT_RECONCILE = "finance.payment.reconcile"
OPERATION_REFUND_CREATE = "finance.refund.create"
OPERATION_INVOICE_CREATE = "finance.invoice.create"
OPERATION_EXPENSE_CREATE = "finance.expense.create"
OPERATION_CREDIT_CREATE = "finance.credit.create"


class CashAccountType(models.TextChoices):
    CASH = "cash", _("Cash")
    CARD_READER = "card_reader", _("Card reader")
    BANK = "bank", _("Bank")
    ONLINE_GATEWAY = "online_gateway", _("Online gateway")


class TransactionDirection(models.TextChoices):
    IN = "in", _("In")
    OUT = "out", _("Out")


class TransactionCategory(models.TextChoices):
    CUSTOMER_PAYMENT = "customer_payment", _("Customer payment")
    REFUND = "refund", _("Refund")
    EXPENSE = "expense", _("Expense")
    SUPPLIER_PAYMENT = "supplier_payment", _("Supplier payment")


class PaymentMethod(models.TextChoices):
    CASH = "cash", _("Cash")
    CARD_READER = "card_reader", _("Card reader")
    BANK_TRANSFER = "bank_transfer", _("Bank transfer")
    ONLINE_GATEWAY = "online_gateway", _("Online gateway")


class PaymentStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    CONFIRMED = "confirmed", _("Confirmed")
    FAILED = "failed", _("Failed")
    CANCELLED = "cancelled", _("Cancelled")


class ReceivableStatus(models.TextChoices):
    OPEN = "open", _("Open")
    PARTIAL = "partial", _("Partial")
    SETTLED = "settled", _("Settled")


class PayableStatus(models.TextChoices):
    OPEN = "open", _("Open")
    PARTIAL = "partial", _("Partial")
    PAID = "paid", _("Paid")


class RefundMethod(models.TextChoices):
    CASH = "cash", _("Cash")
    CARD_READER = "card_reader", _("Card reader")
    BANK_TRANSFER = "bank_transfer", _("Bank transfer")
    ONLINE_GATEWAY = "online_gateway", _("Online gateway")


class RefundStatus(models.TextChoices):
    RECORDED = "recorded", _("Recorded")


class CreditDirection(models.TextChoices):
    CREDIT = "credit", _("Credit")
    DEBIT = "debit", _("Debit")


MANUAL_PAYMENT_METHODS = frozenset(
    {
        PaymentMethod.CASH,
        PaymentMethod.CARD_READER,
        PaymentMethod.BANK_TRANSFER,
    }
)
MANUAL_REFUND_METHODS = frozenset(
    {
        RefundMethod.CASH,
        RefundMethod.CARD_READER,
        RefundMethod.BANK_TRANSFER,
    }
)
ALLOCATABLE_ORDER_STATUSES = frozenset({"awaiting_payment", "on_hold"})


def receivable_status_for(original: int, paid: int) -> str:
    if paid == 0:
        return ReceivableStatus.OPEN
    if paid >= original:
        return ReceivableStatus.SETTLED
    return ReceivableStatus.PARTIAL


def payable_status_for(original: int, paid: int) -> str:
    if paid == 0:
        return PayableStatus.OPEN
    if paid >= original:
        return PayableStatus.PAID
    return PayableStatus.PARTIAL
