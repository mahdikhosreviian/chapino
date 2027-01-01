"""Transactional services for the Sprint 7 Finance domain.

All money is integer Toman (``TOM``). Every staff write is synchronous,
permission-checked, idempotent (append-only idempotency records) and audited in
the same transaction. The financial ledger is append-only; payments, invoices,
allocations, refunds, expenses and credit entries are never mutated after
creation except controlled payment status/reconciliation transitions and
receivable updates driven only by allocations.

The payment gateway defaults to ``DisabledPaymentGateway`` which fails closed
with ``payment_gateway_unavailable`` and persists nothing. No card data fields
exist anywhere in this module.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone as django_timezone

from apps.common.domain import (
    BIGINT_MAX,
    actor_scope,
    audit,
    clean_bool,
    clean_code,
    clean_datetime,
    clean_int,
    clean_money,
    clean_quantity,
    clean_request_id,
    clean_text,
    get_or_not_found,
    hash_payload,
    iso,
    require_permission,
    require_staff,
    run_idempotent,
    validate_idempotency_key,
)

from .constants import (
    ALLOCATABLE_ORDER_STATUSES,
    CURRENCY_TOMAN,
    FINANCE_PERMISSIONS,
    MANUAL_PAYMENT_METHODS,
    MANUAL_REFUND_METHODS,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_PROVIDER_LENGTH,
    MAX_PROVIDER_TRANSACTION_LENGTH,
    MAX_REASON_LENGTH,
    MAX_RECONCILIATION_NOTE_LENGTH,
    MAX_REFERENCE_LENGTH,
    OPERATION_CASH_ACCOUNT_CREATE,
    OPERATION_CASH_ACCOUNT_UPDATE,
    OPERATION_CREDIT_CREATE,
    OPERATION_EXPENSE_CREATE,
    OPERATION_INVOICE_CREATE,
    OPERATION_PAYMENT_ALLOCATE,
    OPERATION_PAYMENT_MANUAL,
    OPERATION_PAYMENT_ONLINE_CREATE,
    OPERATION_PAYMENT_RECONCILE,
    OPERATION_REFUND_CREATE,
    CashAccountType,
    CreditDirection,
    PaymentMethod,
    PaymentStatus,
    RefundMethod,
    TransactionCategory,
    TransactionDirection,
    payable_status_for,
    receivable_status_for,
)
from .errors import (
    FinanceConflict,
    FinanceError,
    FinanceIntegrityError,
    FinanceNotFound,
    FinancePermissionDenied,
    IdempotencyConflict,
    InvalidFinanceInput,
    InvalidFinanceState,
    InvalidIdempotencyKey,
    PaymentAmountMismatch,
    PaymentCallbackRejected,
    PaymentGatewayError,
    PaymentGatewayUnavailable,
)
from .gateway import get_payment_gateway
from .locking import (
    acquire_transaction_lock,
    acquire_transaction_locks,
    cash_account_scope,
    database_now,
    idempotency_scope,
    invoice_scope,
    order_scope,
    payable_scope,
    payment_scope,
    supplier_invoice_scope,
)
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

_ALLOWED_CASH_ACCOUNT_UPDATES = frozenset(
    {"name", "account_type", "is_active", "notes"}
)
_GATEWAY_STATUS_MAP = {
    "confirmed": PaymentStatus.CONFIRMED,
    "paid": PaymentStatus.CONFIRMED,
    "success": PaymentStatus.CONFIRMED,
    "failed": PaymentStatus.FAILED,
    "cancelled": PaymentStatus.CANCELLED,
    "canceled": PaymentStatus.CANCELLED,
    "pending": PaymentStatus.PENDING,
    "unknown": PaymentStatus.PENDING,
}


def _new_number(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex.upper()}"


# --- Common helpers ----------------------------------------------------------


def _clean_request_id(value) -> str:
    return clean_request_id(value, InvalidFinanceInput)


def _check_permission(actor, permission: str):
    return require_permission(actor, permission, FinancePermissionDenied)


def _validate_key(key) -> str:
    try:
        return validate_idempotency_key(key, InvalidFinanceInput)
    except InvalidFinanceInput as exc:
        raise InvalidIdempotencyKey(str(exc)) from exc


def _clean_text_value(value, field, *, max_length, required=True) -> str:
    return clean_text(
        value,
        field,
        max_length=max_length,
        required=required,
        error_cls=InvalidFinanceInput,
    )


def _clean_code_value(value, field="code") -> str:
    return clean_code(
        value,
        field,
        error_cls=InvalidFinanceInput,
        max_length=MAX_CODE_LENGTH,
    )


def _clean_bool_value(value, field) -> bool:
    return clean_bool(value, field, error_cls=InvalidFinanceInput)


def _clean_int_value(value, field, *, minimum=0, maximum=BIGINT_MAX, allow_none=False):
    return clean_int(
        value,
        field,
        minimum=minimum,
        maximum=maximum,
        allow_none=allow_none,
        error_cls=InvalidFinanceInput,
    )


def _clean_money_value(value, field, *, allow_none=False, allow_zero=False):
    return clean_money(
        value,
        field,
        allow_none=allow_none,
        allow_zero=allow_zero,
        error_cls=InvalidFinanceInput,
    )


def _clean_qty_value(value, field, *, allow_zero=False):
    return clean_quantity(
        value, field, allow_zero=allow_zero, error_cls=InvalidFinanceInput
    )


def _clean_dt_value(value, field, *, allow_none=False):
    return clean_datetime(
        value, field, allow_none=allow_none, error_cls=InvalidFinanceInput
    )


def _run_idempotent(
    *,
    actor,
    operation,
    key,
    request_hash,
    result_type,
    model,
    handler,
    response_builder,
    request_id="",
):
    scope = actor_scope(actor)
    return run_idempotent(
        record_model=FinanceIdempotencyRecord,
        lock_scope=idempotency_scope(scope, operation, key),
        acquire_lock=acquire_transaction_lock,
        actor=actor,
        actor_scope_value=scope,
        operation=operation,
        key=key,
        request_hash=request_hash,
        result_type=result_type,
        result_model=model,
        handler=handler,
        response_builder=response_builder,
        request_id=request_id,
        conflict_cls=IdempotencyConflict,
        integrity_cls=FinanceIntegrityError,
    )


def _audit(
    *,
    action,
    entity_type,
    entity_id,
    actor,
    request_id,
    before=None,
    after=None,
    reason="",
    system_actor="",
):
    if actor is None and not system_actor:
        raise FinanceIntegrityError("An actor or explicit system actor is required.")
    return audit(
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor=actor,
        system_actor=system_actor,
        request_id=request_id,
        reason=reason,
        before=before,
        after=after,
    )


def _clean_date_or_none(value, field):
    if value is None:
        return None
    if hasattr(value, "year") and not isinstance(value, str):
        return value
    raise InvalidFinanceInput(f"{field} must be a date.", field=field)


def _payment_snapshot(obj: Payment) -> dict:
    return {
        "id": str(obj.pk),
        "payment_number": obj.payment_number,
        "customer_id": str(obj.customer_id),
        "amount_toman": obj.amount_toman,
        "method": obj.method,
        "status": obj.status,
        "cash_account_id": str(obj.cash_account_id) if obj.cash_account_id else None,
        "provider": obj.provider,
        "provider_transaction_id": obj.provider_transaction_id,
        "reference_text": obj.reference_text,
        "paid_at": iso(obj.paid_at),
        "confirmed_at": iso(obj.confirmed_at),
        "confirmed_by_id": str(obj.confirmed_by_id) if obj.confirmed_by_id else None,
        "failure_reason": obj.failure_reason,
        "last_reconciled_at": iso(obj.last_reconciled_at),
        "reconciliation_note": obj.reconciliation_note,
    }


def _dispatch_payment_notification(
    payment: Payment, *, event_type: str, actor, request_id: str
) -> None:
    """Best-effort customer notification for confirmed/failed payments."""

    from apps.notifications.services import safe_dispatch_event

    allocation = (
        PaymentAllocation.objects.filter(payment=payment)
        .select_related("order")
        .order_by("allocated_at", "id")
        .first()
    )
    customer = payment.customer
    safe_dispatch_event(
        recipient=customer.user,
        event_type=event_type,
        context={
            "order_number": allocation.order.order_number if allocation else "",
            "amount_toman": int(payment.amount_toman),
            "payment_method": payment.method,
        },
        idempotency_key=(
            f"payment-succeeded:{payment.id}"
            if event_type == "payment_succeeded"
            else f"payment-failed:{payment.id}"
        ),
        customer=customer,
        source_type="Payment",
        source_id=str(payment.id),
        request_id=request_id,
        actor=actor,
    )


def _allocation_snapshot(obj: PaymentAllocation) -> dict:
    return {
        "id": str(obj.pk),
        "payment_id": str(obj.payment_id),
        "order_id": str(obj.order_id),
        "amount_toman": obj.amount_toman,
        "allocated_by_id": str(obj.allocated_by_id),
        "allocated_at": iso(obj.allocated_at),
        "notes": obj.notes,
    }


def _refund_snapshot(obj: Refund) -> dict:
    return {
        "id": str(obj.pk),
        "refund_number": obj.refund_number,
        "payment_id": str(obj.payment_id),
        "customer_id": str(obj.customer_id),
        "amount_toman": obj.amount_toman,
        "method": obj.method,
        "status": obj.status,
        "cash_account_id": str(obj.cash_account_id) if obj.cash_account_id else None,
        "reason": obj.reason,
        "provider_refund_reference": obj.provider_refund_reference,
        "refunded_at": iso(obj.refunded_at),
    }


def _invoice_snapshot(obj: Invoice) -> dict:
    return {
        "id": str(obj.pk),
        "invoice_number": obj.invoice_number,
        "order_id": str(obj.order_id),
        "customer_id": str(obj.customer_id),
        "currency": obj.currency,
        "subtotal_toman": obj.subtotal_toman,
        "adjustments_total_toman": obj.adjustments_total_toman,
        "grand_total_toman": obj.grand_total_toman,
        "issued_by_id": str(obj.issued_by_id),
        "issued_at": iso(obj.issued_at),
    }


def _expense_snapshot(obj: Expense) -> dict:
    return {
        "id": str(obj.pk),
        "expense_number": obj.expense_number,
        "cash_account_id": str(obj.cash_account_id),
        "category": obj.category,
        "description": obj.description,
        "amount_toman": obj.amount_toman,
        "incurred_at": iso(obj.incurred_at),
        "reference_text": obj.reference_text,
    }


def _credit_snapshot(obj: CreditLedger) -> dict:
    return {
        "id": str(obj.pk),
        "customer_id": str(obj.customer_id),
        "direction": obj.direction,
        "amount_toman": obj.amount_toman,
        "reason": obj.reason,
        "reference_text": obj.reference_text,
        "recorded_by_id": str(obj.recorded_by_id),
        "recorded_at": iso(obj.recorded_at),
    }


def _cash_account_snapshot(obj: CashAccount) -> dict:
    return {
        "id": str(obj.pk),
        "code": obj.code,
        "name": obj.name,
        "account_type": obj.account_type,
        "currency": obj.currency,
        "is_active": obj.is_active,
        "notes": obj.notes,
    }


def _transaction_snapshot(obj: FinancialTransaction) -> dict:
    return {
        "id": str(obj.pk),
        "txn_number": obj.txn_number,
        "cash_account_id": str(obj.cash_account_id),
        "direction": obj.direction,
        "category": obj.category,
        "amount_toman": obj.amount_toman,
        "occurred_at": iso(obj.occurred_at),
        "reference_type": obj.reference_type,
        "reference_id": str(obj.reference_id) if obj.reference_id else None,
        "description": obj.description,
        "created_by_id": str(obj.created_by_id),
    }


def _get_active_cash_account(cash_account_id) -> CashAccount:
    account = get_or_not_found(
        CashAccount, cash_account_id, "cash account", FinanceNotFound
    )
    if not account.is_active:
        raise InvalidFinanceState("The cash account is not active.")
    return account


def _post_transaction_locked(
    *,
    actor,
    cash_account: CashAccount,
    direction: str,
    category: str,
    amount_toman: int,
    occurred_at,
    reference_type: str,
    reference_id,
    description: str,
    request_id: str,
    created_by=None,
    system_actor="",
) -> FinancialTransaction:
    if not cash_account.is_active:
        raise InvalidFinanceState("The cash account is not active.")
    if amount_toman <= 0:
        raise FinanceIntegrityError("Financial transaction amount must be positive.")
    creator = created_by or actor
    if creator is None:
        raise FinanceIntegrityError(
            "A recorded user is required for the financial transaction."
        )
    txn = FinancialTransaction.objects.create(
        txn_number=_new_number("TXN-"),
        cash_account=cash_account,
        direction=direction,
        category=category,
        amount_toman=amount_toman,
        occurred_at=occurred_at,
        reference_type=reference_type,
        reference_id=reference_id,
        description=description,
        created_by=creator,
        request_id=request_id,
    )
    _audit(
        action="finance.transaction.posted",
        entity_type="FinancialTransaction",
        entity_id=txn.pk,
        actor=actor,
        system_actor=system_actor,
        request_id=request_id,
        after=_transaction_snapshot(txn),
    )
    return txn


def _order_snapshot_items(order, revision) -> dict[int, str]:
    snapshot = revision.snapshot if isinstance(revision.snapshot, dict) else {}
    result: dict[int, str] = {}
    items = snapshot.get("items")
    if not isinstance(items, list):
        return result
    for entry in items:
        if not isinstance(entry, dict):
            continue
        try:
            line_number = int(entry.get("line_number"))
        except (TypeError, ValueError):
            continue
        target = entry.get("target")
        description = ""
        if isinstance(target, dict):
            description = str(
                target.get("name")
                or target.get("label")
                or target.get("sku")
                or target.get("code")
                or ""
            ).strip()
        if description:
            result[line_number] = description
    return result


def _order_item_description(order_item, snapshot_descriptions) -> str:
    text = snapshot_descriptions.get(order_item.line_number, "")
    if not text:
        if order_item.product_id and getattr(order_item.product, "name", None):
            text = str(order_item.product.name)
        elif order_item.service_code_id and getattr(
            order_item.service_code, "label", None
        ):
            text = str(order_item.service_code.label)
    if not text:
        text = f"Order {order_item.order.order_number} line {order_item.line_number}"
    return text[:MAX_DESCRIPTION_LENGTH]


# --- Cash accounts -----------------------------------------------------------


def create_cash_account(
    *,
    actor,
    code,
    name,
    account_type,
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, FINANCE_PERMISSIONS["manage_cash_account"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_code_value = _clean_code_value(code, "code")
    clean_name = _clean_text_value(name, "name", max_length=MAX_NAME_LENGTH)
    if not isinstance(account_type, str) or account_type not in {
        value for value, _ in CashAccountType.choices
    }:
        raise InvalidFinanceInput(
            "Unsupported cash account type.", field="account_type"
        )
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "code": clean_code_value,
            "name": clean_name,
            "account_type": account_type,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(cash_account_scope(f"code:{clean_code_value}"))
        if CashAccount.objects.filter(code=clean_code_value).exists():
            raise FinanceConflict("A cash account with this code already exists.")
        account = CashAccount.objects.create(
            code=clean_code_value,
            name=clean_name,
            account_type=account_type,
            notes=clean_notes,
        )
        _audit(
            action="finance.cash_account.created",
            entity_type="CashAccount",
            entity_id=account.pk,
            actor=actor,
            request_id=request_id,
            after=_cash_account_snapshot(account),
        )
        return account

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_CASH_ACCOUNT_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="CashAccount",
        model=CashAccount,
        handler=handler,
        response_builder=_cash_account_snapshot,
        request_id=request_id,
    )


def update_cash_account(
    *, actor, cash_account_id, updates, idempotency_key, request_id=""
):
    _check_permission(actor, FINANCE_PERMISSIONS["manage_cash_account"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(updates, dict) or not updates:
        raise InvalidFinanceInput("No updates were supplied.", field="updates")
    unknown = set(updates) - _ALLOWED_CASH_ACCOUNT_UPDATES
    if unknown:
        raise InvalidFinanceInput(
            f"Unsupported cash account fields: {', '.join(sorted(unknown))}.",
            field="updates",
        )
    clean = {}
    if "name" in updates:
        clean["name"] = _clean_text_value(
            updates["name"], "name", max_length=MAX_NAME_LENGTH
        )
    if "account_type" in updates:
        if not isinstance(updates["account_type"], str) or updates[
            "account_type"
        ] not in {value for value, _ in CashAccountType.choices}:
            raise InvalidFinanceInput(
                "Unsupported cash account type.", field="account_type"
            )
        clean["account_type"] = updates["account_type"]
    if "is_active" in updates:
        clean["is_active"] = _clean_bool_value(updates["is_active"], "is_active")
    if "notes" in updates:
        clean["notes"] = _clean_text_value(
            updates["notes"], "notes", max_length=MAX_NOTES_LENGTH, required=False
        )
    request_hash = hash_payload(
        {
            "cash_account_id": str(cash_account_id),
            "updates": clean,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(cash_account_scope(cash_account_id))
        account = get_or_not_found(
            CashAccount, cash_account_id, "cash account", FinanceNotFound
        )
        before = _cash_account_snapshot(account)
        for field_name, value in clean.items():
            setattr(account, field_name, value)
        account.save()
        _audit(
            action="finance.cash_account.updated",
            entity_type="CashAccount",
            entity_id=account.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after=_cash_account_snapshot(account),
        )
        return account

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_CASH_ACCOUNT_UPDATE,
        key=key,
        request_hash=request_hash,
        result_type="CashAccount",
        model=CashAccount,
        handler=handler,
        response_builder=_cash_account_snapshot,
        request_id=request_id,
    )


def cash_account_balance(*, actor, cash_account_id) -> dict:
    _check_permission(actor, FINANCE_PERMISSIONS["view"])
    account = get_or_not_found(
        CashAccount, cash_account_id, "cash account", FinanceNotFound
    )
    rows = (
        FinancialTransaction.objects.filter(cash_account=account)
        .values("direction")
        .annotate(total=Sum("amount_toman"))
    )
    totals = {row["direction"]: row["total"] or 0 for row in rows}
    total_in = totals.get(TransactionDirection.IN, 0)
    total_out = totals.get(TransactionDirection.OUT, 0)
    count = FinancialTransaction.objects.filter(cash_account=account).count()
    return {
        "cash_account_id": str(account.pk),
        "code": account.code,
        "currency": account.currency,
        "total_in_toman": total_in,
        "total_out_toman": total_out,
        "balance_toman": total_in - total_out,
        "transaction_count": count,
    }


# --- Payments ----------------------------------------------------------------


def _validate_allocations_input(allocations):
    if allocations is None:
        return []
    if not isinstance(allocations, list):
        raise InvalidFinanceInput(
            "Allocations must be a list of objects.", field="allocations"
        )
    clean = []
    for index, entry in enumerate(allocations, start=1):
        if not isinstance(entry, dict):
            raise InvalidFinanceInput(
                f"Allocation {index} must be an object.", field="allocations"
            )
        unknown = set(entry) - {"order", "order_id", "amount_toman", "notes"}
        if unknown:
            raise InvalidFinanceInput(
                f"Unsupported allocation fields: {', '.join(sorted(unknown))}.",
                field="allocations",
            )
        order_id = entry.get("order", entry.get("order_id"))
        if not order_id:
            raise InvalidFinanceInput(
                f"Allocation {index}: order is required.", field="allocations"
            )
        amount = _clean_money_value(
            entry.get("amount_toman"), "amount_toman", allow_zero=False
        )
        notes = _clean_text_value(
            entry.get("notes", ""),
            "notes",
            max_length=MAX_NOTES_LENGTH,
            required=False,
        )
        clean.append(
            {"order_id": str(order_id), "amount_toman": amount, "notes": notes}
        )
    return clean


def _allocate_locked(
    *,
    payment: Payment,
    order,
    amount_toman: int,
    notes: str,
    actor,
    request_id: str,
    allocated_at,
) -> PaymentAllocation:
    from apps.orders.constants import OrderStatus

    if payment.status != PaymentStatus.CONFIRMED:
        raise InvalidFinanceState("Only confirmed payments can be allocated.")
    if order.customer_id != payment.customer_id:
        raise InvalidFinanceInput(
            "The order does not belong to the payment customer.", field="order"
        )
    if order.status not in ALLOCATABLE_ORDER_STATUSES:
        raise InvalidFinanceState(
            "Only orders awaiting payment or on hold can receive allocations."
        )
    if order.currency != CURRENCY_TOMAN:
        raise InvalidFinanceInput("Only Toman orders can receive allocations.")
    payment_allocated = (
        PaymentAllocation.objects.filter(payment=payment).aggregate(
            total=Sum("amount_toman")
        )["total"]
        or 0
    )
    if payment_allocated + amount_toman > payment.amount_toman:
        raise FinanceConflict(
            "The allocation exceeds the unallocated payment amount."
        )
    order_allocated = (
        PaymentAllocation.objects.filter(order=order).aggregate(
            total=Sum("amount_toman")
        )["total"]
        or 0
    )
    if order_allocated + amount_toman > order.grand_total_toman:
        raise FinanceConflict("The allocation exceeds the order grand total.")
    receivable = CustomerReceivable.objects.filter(order=order).first()
    if receivable is not None:
        if receivable.paid_amount_toman + amount_toman > receivable.original_amount_toman:
            raise FinanceConflict(
                "The allocation exceeds the receivable outstanding amount."
            )
    allocation = PaymentAllocation.objects.create(
        payment=payment,
        order=order,
        amount_toman=amount_toman,
        allocated_by=actor,
        allocated_at=allocated_at,
        notes=notes,
        request_id=request_id,
    )
    if receivable is not None:
        before = {
            "id": str(receivable.pk),
            "paid_amount_toman": receivable.paid_amount_toman,
            "outstanding_amount_toman": receivable.outstanding_amount_toman,
            "status": receivable.status,
        }
        new_paid = receivable.paid_amount_toman + amount_toman
        if new_paid > receivable.original_amount_toman:
            raise FinanceIntegrityError("Receivable paid amount would exceed original.")
        receivable.paid_amount_toman = new_paid
        receivable.outstanding_amount_toman = (
            receivable.original_amount_toman - new_paid
        )
        receivable.status = receivable_status_for(
            receivable.original_amount_toman, new_paid
        )
        receivable.save()
        _audit(
            action="finance.receivable.updated",
            entity_type="CustomerReceivable",
            entity_id=receivable.pk,
            actor=actor,
            request_id=request_id,
            before=before,
            after={
                "id": str(receivable.pk),
                "paid_amount_toman": receivable.paid_amount_toman,
                "outstanding_amount_toman": receivable.outstanding_amount_toman,
                "status": receivable.status,
            },
        )
    _audit(
        action="finance.payment_allocated",
        entity_type="PaymentAllocation",
        entity_id=allocation.pk,
        actor=actor,
        request_id=request_id,
        after=_allocation_snapshot(allocation),
    )
    return allocation


def record_manual_payment(
    *,
    actor,
    customer_id,
    amount_toman,
    method,
    cash_account_id,
    reference_text="",
    paid_at=None,
    allocations=None,
    idempotency_key,
    request_id="",
):
    _check_permission(actor, FINANCE_PERMISSIONS["record_payment"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(method, str) or method not in MANUAL_PAYMENT_METHODS:
        raise InvalidFinanceInput(
            "Manual payments require a manual method.", field="method"
        )
    clean_amount = _clean_money_value(amount_toman, "amount_toman")
    clean_reference = _clean_text_value(
        reference_text,
        "reference_text",
        max_length=MAX_REFERENCE_LENGTH,
        required=False,
    )
    clean_paid_at = _clean_dt_value(paid_at, "paid_at", allow_none=True)
    clean_allocations = _validate_allocations_input(allocations)
    if clean_allocations:
        _check_permission(actor, FINANCE_PERMISSIONS["allocate_payment"])
    request_hash = hash_payload(
        {
            "customer_id": str(customer_id),
            "amount_toman": clean_amount,
            "method": method,
            "cash_account_id": str(cash_account_id),
            "reference_text": clean_reference,
            "paid_at": iso(clean_paid_at),
            "allocations": clean_allocations,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.customers.models import Customer
        from apps.orders.models import Order

        customer = get_or_not_found(Customer, customer_id, "customer", FinanceNotFound)
        now = database_now()
        occurred_at = clean_paid_at or now
        acquire_transaction_locks([cash_account_scope(cash_account_id)])
        account = _get_active_cash_account(cash_account_id)
        payment = Payment.objects.create(
            payment_number=_new_number("PAY-"),
            customer=customer,
            amount_toman=clean_amount,
            method=method,
            status=PaymentStatus.CONFIRMED,
            cash_account=account,
            provider="",
            provider_transaction_id="",
            reference_text=clean_reference,
            paid_at=occurred_at,
            confirmed_at=now,
            confirmed_by=actor,
            created_by=actor,
            request_id=request_id,
        )
        _audit(
            action="finance.payment.confirmed",
            entity_type="Payment",
            entity_id=payment.pk,
            actor=actor,
            request_id=request_id,
            after=_payment_snapshot(payment),
        )
        _post_transaction_locked(
            actor=actor,
            cash_account=account,
            direction=TransactionDirection.IN,
            category=TransactionCategory.CUSTOMER_PAYMENT,
            amount_toman=payment.amount_toman,
            occurred_at=occurred_at,
            reference_type="payment",
            reference_id=payment.pk,
            description=f"Customer payment {payment.payment_number}",
            request_id=request_id,
        )
        if clean_allocations:
            order_ids = [entry["order_id"] for entry in clean_allocations]
            acquire_transaction_locks(
                [payment_scope(payment.pk)]
                + [order_scope(order_id) for order_id in order_ids]
            )
            for entry in clean_allocations:
                order = get_or_not_found(
                    Order, entry["order_id"], "order", FinanceNotFound
                )
                _allocate_locked(
                    payment=payment,
                    order=order,
                    amount_toman=entry["amount_toman"],
                    notes=entry["notes"],
                    actor=actor,
                    request_id=request_id,
                    allocated_at=now,
                )
        _dispatch_payment_notification(
            payment,
            event_type="payment_succeeded",
            actor=actor,
            request_id=request_id,
        )
        return payment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_PAYMENT_MANUAL,
        key=key,
        request_hash=request_hash,
        result_type="Payment",
        model=Payment,
        handler=handler,
        response_builder=_payment_snapshot,
        request_id=request_id,
    )


def _require_enabled_gateway(gateway):
    if not getattr(gateway, "enabled", False):
        raise PaymentGatewayUnavailable("The payment gateway is not enabled.")
    return gateway


def _extract_gateway_payment(result, gateway) -> dict:
    if not isinstance(result, dict):
        raise PaymentGatewayError("The payment gateway returned an invalid response.")
    provider_transaction_id = result.get("provider_transaction_id")
    if not isinstance(provider_transaction_id, str) or not provider_transaction_id.strip():
        raise PaymentGatewayError(
            "The payment gateway did not return a provider transaction id."
        )
    provider = result.get("provider") or getattr(gateway, "provider_name", "") or ""
    if not isinstance(provider, str) or not provider.strip():
        raise PaymentGatewayError("The payment gateway provider name is invalid.")
    return {
        "provider": provider.strip()[:MAX_PROVIDER_LENGTH],
        "provider_transaction_id": provider_transaction_id.strip()[
            :MAX_PROVIDER_TRANSACTION_LENGTH
        ],
    }


def create_online_payment(
    *,
    actor,
    customer_id,
    amount_toman,
    cash_account_id,
    callback_url="",
    reference_text="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, FINANCE_PERMISSIONS["record_payment"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_amount = _clean_money_value(amount_toman, "amount_toman")
    clean_reference = _clean_text_value(
        reference_text,
        "reference_text",
        max_length=MAX_REFERENCE_LENGTH,
        required=False,
    )
    clean_callback = _clean_text_value(
        callback_url, "callback_url", max_length=500, required=False
    )
    request_hash = hash_payload(
        {
            "customer_id": str(customer_id),
            "amount_toman": clean_amount,
            "cash_account_id": str(cash_account_id),
            "callback_url": clean_callback,
            "reference_text": clean_reference,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.customers.models import Customer

        customer = get_or_not_found(Customer, customer_id, "customer", FinanceNotFound)
        acquire_transaction_locks([cash_account_scope(cash_account_id)])
        account = _get_active_cash_account(cash_account_id)
        gateway = _require_enabled_gateway(get_payment_gateway())
        payment_number = _new_number("PAY-")
        try:
            result = gateway.create_payment(
                payment_number=payment_number,
                amount_toman=clean_amount,
                currency=CURRENCY_TOMAN,
                callback_url=clean_callback,
                description=clean_reference or f"Customer payment {payment_number}",
            )
        except FinanceError:
            raise
        except PaymentGatewayError:
            raise
        except Exception as exc:  # pragma: no cover - defensive fail closed
            raise PaymentGatewayError(
                "The payment gateway operation failed."
            ) from exc
        authority = _extract_gateway_payment(result, gateway)
        if not getattr(gateway, "enabled", False):
            raise PaymentGatewayError("The payment gateway is not enabled.")
        if Payment.objects.filter(
            provider=authority["provider"],
            provider_transaction_id=authority["provider_transaction_id"],
        ).exists():
            raise FinanceConflict(
                "The provider transaction id is already recorded."
            )
        payment = Payment.objects.create(
            payment_number=payment_number,
            customer=customer,
            amount_toman=clean_amount,
            method=PaymentMethod.ONLINE_GATEWAY,
            status=PaymentStatus.PENDING,
            cash_account=account,
            provider=authority["provider"],
            provider_transaction_id=authority["provider_transaction_id"],
            reference_text=clean_reference,
            created_by=actor,
            request_id=request_id,
        )
        _audit(
            action="finance.payment.created_pending",
            entity_type="Payment",
            entity_id=payment.pk,
            actor=actor,
            request_id=request_id,
            after=_payment_snapshot(payment),
        )
        return payment

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_PAYMENT_ONLINE_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="Payment",
        model=Payment,
        handler=handler,
        response_builder=_payment_snapshot,
        request_id=request_id,
    )


def _normalize_gateway_status(value) -> str | None:
    if not isinstance(value, str):
        return None
    return _GATEWAY_STATUS_MAP.get(value.strip().lower())


def _verify_gateway_result(
    result, payment: Payment, *, gateway, require_verified=False
) -> tuple[str | None, str]:
    if not isinstance(result, dict):
        raise PaymentCallbackRejected(
            "The payment gateway returned an invalid verification result."
        )
    if require_verified and result.get("verified") is not True:
        raise PaymentCallbackRejected(
            "The payment callback could not be verified."
        )
    if result.get("provider"):
        if str(result["provider"]) != payment.provider:
            raise PaymentCallbackRejected(
                "The payment provider does not match the recorded payment."
            )
    if getattr(gateway, "provider_name", "") and getattr(gateway, "enabled", False):
        if gateway.provider_name != payment.provider:
            raise PaymentCallbackRejected(
                "The configured gateway provider does not match the payment."
            )
    result_txn = result.get("provider_transaction_id")
    if result_txn is not None and str(result_txn) != payment.provider_transaction_id:
        raise PaymentCallbackRejected(
            "The provider transaction reference does not match the payment."
        )
    status_raw = result.get("status")
    status = _normalize_gateway_status(status_raw)
    note = str(result.get("reconciliation_note") or result.get("note") or "").strip()
    if len(note) > MAX_RECONCILIATION_NOTE_LENGTH:
        raise PaymentCallbackRejected(
            "The reconciliation note is too long."
        )
    if status in (PaymentStatus.CONFIRMED, PaymentStatus.FAILED, PaymentStatus.CANCELLED):
        verified_amount = result.get("amount_toman")
        if isinstance(verified_amount, bool) or not isinstance(
            verified_amount, int
        ):
            raise PaymentAmountMismatch()
        if verified_amount != payment.amount_toman:
            raise PaymentAmountMismatch()
        currency = result.get("currency")
        if not isinstance(currency, str) or currency != CURRENCY_TOMAN:
            raise PaymentAmountMismatch()
        return status, note
    if status_raw is None or not isinstance(status_raw, str):
        return None, note or "Gateway returned an unknown status."
    return None, note or f"Gateway returned unverified status: {status_raw[:200]}"


def _apply_gateway_update_locked(
    *,
    payment: Payment,
    target_status: str | None,
    note: str,
    actor,
    request_id: str,
    failure_reason: str = "",
) -> Payment:
    now = database_now()
    if target_status is None:
        before = _payment_snapshot(payment)
        payment.last_reconciled_at = now
        payment.reconciliation_note = note[:MAX_RECONCILIATION_NOTE_LENGTH]
        payment.save(
            update_fields=["last_reconciled_at", "reconciliation_note", "updated_at"]
        )
        _audit(
            action="finance.payment.reconciled_pending",
            entity_type="Payment",
            entity_id=payment.pk,
            actor=actor,
            system_actor="payment_gateway" if actor is None else "",
            request_id=request_id,
            before=before,
            after=_payment_snapshot(payment),
        )
        return payment
    if payment.status == target_status:
        if payment.status == PaymentStatus.PENDING:
            payment.last_reconciled_at = now
            payment.reconciliation_note = note[:MAX_RECONCILIATION_NOTE_LENGTH]
            payment.save(
                update_fields=[
                    "last_reconciled_at",
                    "reconciliation_note",
                    "updated_at",
                ]
            )
        return payment
    if payment.status != PaymentStatus.PENDING:
        raise InvalidFinanceState(
            "The payment is already in a terminal state and cannot change."
        )
    before = _payment_snapshot(payment)
    if target_status == PaymentStatus.CONFIRMED:
        if payment.cash_account_id is None:
            raise InvalidFinanceState(
                "A confirmed payment requires a cash account."
            )
        account = _get_active_cash_account(payment.cash_account_id)
        payment.status = PaymentStatus.CONFIRMED
        payment.paid_at = now
        payment.confirmed_at = now
        payment.confirmed_by = None
        payment.failure_reason = ""
        payment.last_reconciled_at = now
        payment.reconciliation_note = note[:MAX_RECONCILIATION_NOTE_LENGTH]
        payment.save()
        system_actor = "payment_gateway" if actor is None else ""
        _audit(
            action="finance.payment.confirmed",
            entity_type="Payment",
            entity_id=payment.pk,
            actor=actor,
            system_actor=system_actor,
            request_id=request_id,
            before=before,
            after=_payment_snapshot(payment),
        )
        _post_transaction_locked(
            actor=actor,
            created_by=payment.created_by,
            system_actor=system_actor,
            cash_account=account,
            direction=TransactionDirection.IN,
            category=TransactionCategory.CUSTOMER_PAYMENT,
            amount_toman=payment.amount_toman,
            occurred_at=now,
            reference_type="payment",
            reference_id=payment.pk,
            description=f"Customer online payment {payment.payment_number}",
            request_id=request_id,
        )
        _dispatch_payment_notification(
            payment,
            event_type="payment_succeeded",
            actor=actor,
            request_id=request_id,
        )
        return payment
    if target_status in (PaymentStatus.FAILED, PaymentStatus.CANCELLED):
        reason = _clean_text_value(
            failure_reason or "The payment gateway reported a failed payment.",
            "failure_reason",
            max_length=MAX_REASON_LENGTH,
        )
        payment.status = target_status
        payment.failure_reason = reason
        payment.last_reconciled_at = now
        payment.reconciliation_note = note[:MAX_RECONCILIATION_NOTE_LENGTH]
        payment.save()
        _audit(
            action="finance.payment.failed",
            entity_type="Payment",
            entity_id=payment.pk,
            actor=actor,
            system_actor="payment_gateway" if actor is None else "",
            request_id=request_id,
            reason=reason,
            before=before,
            after=_payment_snapshot(payment),
        )
        _dispatch_payment_notification(
            payment,
            event_type="payment_failed",
            actor=actor,
            request_id=request_id,
        )
        return payment
    raise FinanceIntegrityError("Unsupported payment target status.")


def handle_online_payment_callback(*, payload, headers):
    """Verify and apply a provider callback. Never trusts browser-only data."""
    gateway = _require_enabled_gateway(get_payment_gateway())
    try:
        verified = gateway.verify_callback(payload=payload, headers=headers)
    except FinanceError:
        raise
    except Exception as exc:  # pragma: no cover - defensive fail closed
        raise PaymentGatewayError(
            "The payment callback verification failed."
        ) from exc
    if not isinstance(verified, dict):
        raise PaymentCallbackRejected(
            "The payment callback could not be verified."
        )
    if verified.get("verified") is not True:
        raise PaymentCallbackRejected(
            "The payment callback could not be verified."
        )
    provider_transaction_id = str(
        verified.get("provider_transaction_id") or ""
    ).strip()
    payment_number = str(verified.get("payment_number") or "").strip()
    with transaction.atomic():
        if provider_transaction_id:
            acquire_transaction_lock(f"finance:provider_txn:{provider_transaction_id}")
        payment = None
        if provider_transaction_id:
            payment = Payment.objects.filter(
                provider_transaction_id=provider_transaction_id
            ).first()
        if payment is None and payment_number:
            payment = Payment.objects.filter(payment_number=payment_number).first()
        if payment is None:
            raise PaymentCallbackRejected(
                "The payment referenced by the callback was not found."
            )
        acquire_transaction_lock(payment_scope(payment.pk))
        payment = Payment.objects.get(pk=payment.pk)
        if payment.method != PaymentMethod.ONLINE_GATEWAY:
            raise PaymentCallbackRejected(
                "Only online gateway payments accept gateway callbacks."
            )
        if payment_number and payment_number != payment.payment_number:
            raise PaymentCallbackRejected(
                "The callback payment number does not match the payment."
            )
        target_status, note = _verify_gateway_result(
            verified, payment, gateway=gateway, require_verified=True
        )
        failure_reason = str(verified.get("failure_reason") or "").strip()
        return _apply_gateway_update_locked(
            payment=payment,
            target_status=target_status,
            note=note,
            actor=None,
            request_id="",
            failure_reason=failure_reason,
        )


def reconcile_payment(
    *, actor, payment_id, reconciliation_note="", idempotency_key, request_id=""
):
    _check_permission(actor, FINANCE_PERMISSIONS["reconcile_payment"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_note = _clean_text_value(
        reconciliation_note,
        "reconciliation_note",
        max_length=MAX_RECONCILIATION_NOTE_LENGTH,
        required=False,
    )
    request_hash = hash_payload(
        {
            "payment_id": str(payment_id),
            "reconciliation_note": clean_note,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_lock(payment_scope(payment_id))
        payment = get_or_not_found(
            Payment, payment_id, "payment", FinanceNotFound
        )
        if payment.method != PaymentMethod.ONLINE_GATEWAY:
            raise InvalidFinanceState(
                "Only online gateway payments can be reconciled."
            )
        gateway = _require_enabled_gateway(get_payment_gateway())
        try:
            result = gateway.query_payment(
                provider_transaction_id=payment.provider_transaction_id
            )
        except FinanceError:
            raise
        except Exception as exc:  # pragma: no cover - defensive fail closed
            raise PaymentGatewayError(
                "The payment gateway query failed."
            ) from exc
        target_status, gateway_note = _verify_gateway_result(
            result, payment, gateway=gateway, require_verified=False
        )
        note = clean_note or gateway_note
        failure_reason = ""
        if isinstance(result, dict):
            failure_reason = str(result.get("failure_reason") or "").strip()
        return _apply_gateway_update_locked(
            payment=payment,
            target_status=target_status,
            note=note,
            actor=actor,
            request_id=request_id,
            failure_reason=failure_reason,
        )

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_PAYMENT_RECONCILE,
        key=key,
        request_hash=request_hash,
        result_type="Payment",
        model=Payment,
        handler=handler,
        response_builder=_payment_snapshot,
        request_id=request_id,
    )


def allocate_payment(
    *,
    actor,
    payment_id,
    order_id,
    amount_toman,
    notes="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, FINANCE_PERMISSIONS["allocate_payment"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_amount = _clean_money_value(amount_toman, "amount_toman")
    clean_notes = _clean_text_value(
        notes, "notes", max_length=MAX_NOTES_LENGTH, required=False
    )
    request_hash = hash_payload(
        {
            "payment_id": str(payment_id),
            "order_id": str(order_id),
            "amount_toman": clean_amount,
            "notes": clean_notes,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.orders.models import Order

        acquire_transaction_locks(
            [payment_scope(payment_id), order_scope(order_id)]
        )
        payment = (
            Payment.objects.select_for_update().filter(pk=payment_id).first()
            if _safe_uuid(payment_id)
            else None
        )
        if payment is None:
            raise FinanceNotFound("The requested payment does not exist.")
        order = (
            Order.objects.select_for_update().filter(pk=order_id).first()
            if _safe_uuid(order_id)
            else None
        )
        if order is None:
            raise FinanceNotFound("The requested order does not exist.")
        allocation = _allocate_locked(
            payment=payment,
            order=order,
            amount_toman=clean_amount,
            notes=clean_notes,
            actor=actor,
            request_id=request_id,
            allocated_at=database_now(),
        )
        return allocation

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_PAYMENT_ALLOCATE,
        key=key,
        request_hash=request_hash,
        result_type="PaymentAllocation",
        model=PaymentAllocation,
        handler=handler,
        response_builder=_allocation_snapshot,
        request_id=request_id,
    )


def _safe_uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


# --- Refunds -----------------------------------------------------------------


def create_refund(
    *,
    actor,
    payment_id,
    amount_toman,
    method,
    cash_account_id,
    reason,
    refunded_at=None,
    idempotency_key,
    request_id="",
):
    _check_permission(actor, FINANCE_PERMISSIONS["record_refund"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(method, str) or method not in {
        value for value, _ in RefundMethod.choices
    }:
        raise InvalidFinanceInput("Unsupported refund method.", field="method")
    clean_amount = _clean_money_value(amount_toman, "amount_toman")
    clean_reason = _clean_text_value(
        reason, "reason", max_length=MAX_REASON_LENGTH
    )
    clean_refunded_at = _clean_dt_value(
        refunded_at, "refunded_at", allow_none=True
    )
    request_hash = hash_payload(
        {
            "payment_id": str(payment_id),
            "amount_toman": clean_amount,
            "method": method,
            "cash_account_id": str(cash_account_id),
            "reason": clean_reason,
            "refunded_at": iso(clean_refunded_at),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_locks(
            [payment_scope(payment_id), cash_account_scope(cash_account_id)]
        )
        payment = get_or_not_found(
            Payment, payment_id, "payment", FinanceNotFound
        )
        if payment.status != PaymentStatus.CONFIRMED:
            raise InvalidFinanceState("Only confirmed payments can be refunded.")
        already_refunded = (
            Refund.objects.filter(payment=payment).aggregate(
                total=Sum("amount_toman")
            )["total"]
            or 0
        )
        if already_refunded + clean_amount > payment.amount_toman:
            raise FinanceConflict(
                "The refund amount exceeds the refundable payment remainder."
            )
        account = _get_active_cash_account(cash_account_id)
        now = database_now()
        occurred_at = clean_refunded_at or now
        provider_refund_reference = ""
        if method == RefundMethod.ONLINE_GATEWAY:
            gateway = _require_enabled_gateway(get_payment_gateway())
            try:
                result = gateway.create_refund(
                    provider_transaction_id=payment.provider_transaction_id,
                    amount_toman=clean_amount,
                    currency=CURRENCY_TOMAN,
                    reason=clean_reason,
                )
            except FinanceError:
                raise
            except Exception as exc:  # pragma: no cover - defensive fail closed
                raise PaymentGatewayError(
                    "The payment gateway refund operation failed."
                ) from exc
            if not getattr(gateway, "enabled", False):
                raise PaymentGatewayError("The payment gateway is not enabled.")
            if not isinstance(result, dict) or not str(
                result.get("provider_refund_reference") or ""
            ).strip():
                raise PaymentGatewayError(
                    "The payment gateway did not return a refund reference."
                )
            provider_refund_reference = str(
                result["provider_refund_reference"]
            ).strip()[:MAX_PROVIDER_TRANSACTION_LENGTH]
        refund = Refund.objects.create(
            refund_number=_new_number("RFN-"),
            payment=payment,
            customer=payment.customer,
            amount_toman=clean_amount,
            method=method,
            status="recorded",
            cash_account=account,
            reason=clean_reason,
            provider_refund_reference=provider_refund_reference,
            refunded_at=occurred_at,
            created_by=actor,
            request_id=request_id,
        )
        _audit(
            action="finance.refund.recorded",
            entity_type="Refund",
            entity_id=refund.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            after=_refund_snapshot(refund),
        )
        _post_transaction_locked(
            actor=actor,
            cash_account=account,
            direction=TransactionDirection.OUT,
            category=TransactionCategory.REFUND,
            amount_toman=refund.amount_toman,
            occurred_at=occurred_at,
            reference_type="refund",
            reference_id=refund.pk,
            description=f"Customer refund {refund.refund_number} for {payment.payment_number}",
            request_id=request_id,
        )
        return refund

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_REFUND_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="Refund",
        model=Refund,
        handler=handler,
        response_builder=_refund_snapshot,
        request_id=request_id,
    )


# --- Invoices and receivables ------------------------------------------------


def _snapshot_int(snapshot: dict, key: str) -> int:
    totals = snapshot.get("totals")
    if not isinstance(totals, dict):
        raise FinanceIntegrityError("The order snapshot is missing totals.")
    value = totals.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise FinanceIntegrityError(
            f"The order snapshot total {key} is invalid."
        )
    return value


def create_invoice(*, actor, order_id, idempotency_key, request_id=""):
    _check_permission(actor, FINANCE_PERMISSIONS["manage_invoice"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    request_hash = hash_payload(
        {
            "order_id": str(order_id),
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.orders.models import Order, OrderItem

        acquire_transaction_locks([invoice_scope(order_id), order_scope(order_id)])
        order = get_or_not_found(Order, order_id, "order", FinanceNotFound)
        revision = (
            order.revisions.filter(
                revision_number=order.current_revision_number
            )
            .select_related("order")
            .first()
        )
        if revision is None:
            raise FinanceIntegrityError(
                "The order current revision could not be loaded."
            )
        snapshot = revision.snapshot if isinstance(revision.snapshot, dict) else {}
        subtotal = _snapshot_int(snapshot, "subtotal_toman")
        adjustments = _snapshot_int(snapshot, "adjustments_total_toman")
        grand_total = _snapshot_int(snapshot, "grand_total_toman")
        if (
            subtotal != order.subtotal_toman
            or adjustments != order.adjustments_total_toman
            or grand_total != order.grand_total_toman
            or grand_total != subtotal + adjustments
        ):
            raise FinanceIntegrityError(
                "The order totals do not match the current revision snapshot."
            )
        order_items = list(
            OrderItem.objects.filter(revision=revision)
            .select_related("product", "service_code", "order")
            .order_by("line_number", "id")
        )
        if not order_items:
            raise FinanceIntegrityError(
                "The order current revision has no items to invoice."
            )
        snapshot_items = snapshot.get("items")
        if not isinstance(snapshot_items, list) or len(snapshot_items) != len(
            order_items
        ):
            raise FinanceIntegrityError(
                "The order items do not match the current revision snapshot."
            )
        snapshot_line_totals: dict[int, int] = {}
        for entry in snapshot_items:
            if not isinstance(entry, dict):
                raise FinanceIntegrityError(
                    "The order snapshot contains a malformed item."
                )
            line_number = entry.get("line_number")
            line_total = entry.get("line_total_toman")
            if (
                isinstance(line_number, bool)
                or not isinstance(line_number, int)
                or line_number in snapshot_line_totals
                or isinstance(line_total, bool)
                or not isinstance(line_total, int)
            ):
                raise FinanceIntegrityError(
                    "The order snapshot contains an invalid item total."
                )
            snapshot_line_totals[line_number] = line_total
        for item in order_items:
            if snapshot_line_totals.get(item.line_number) != item.line_total_toman:
                raise FinanceIntegrityError(
                    "An order item total does not match the snapshot item."
                )
        if sum(snapshot_line_totals.values()) != sum(
            item.line_total_toman for item in order_items
        ):
            raise FinanceIntegrityError(
                "The order item totals do not match the snapshot items."
            )
        snapshot_adjustments = snapshot.get("adjustments")
        if not isinstance(snapshot_adjustments, list):
            raise FinanceIntegrityError(
                "The order snapshot is missing recorded adjustments."
            )
        line_adjustments_total = 0
        order_adjustments_total = 0
        for entry in snapshot_adjustments:
            if not isinstance(entry, dict) or "line_number" not in entry:
                raise FinanceIntegrityError(
                    "The order snapshot contains a malformed adjustment."
                )
            amount = entry.get("amount_toman")
            if isinstance(amount, bool) or not isinstance(amount, int):
                raise FinanceIntegrityError(
                    "The order snapshot contains an invalid adjustment amount."
                )
            line_number = entry.get("line_number")
            if line_number is None:
                order_adjustments_total += amount
            elif isinstance(line_number, bool) or not isinstance(line_number, int):
                raise FinanceIntegrityError(
                    "The order snapshot contains an invalid adjustment line."
                )
            else:
                line_adjustments_total += amount
        if line_adjustments_total + order_adjustments_total != adjustments:
            raise FinanceIntegrityError(
                "The order adjustments do not match the snapshot adjustments."
            )
        if (
            sum(item.line_total_toman for item in order_items)
            != subtotal + line_adjustments_total
        ):
            raise FinanceIntegrityError(
                "The order item totals do not match the snapshot subtotal."
            )
        if grand_total <= 0:
            raise InvalidFinanceState(
                "Only orders with a positive grand total can be invoiced."
            )
        existing = Invoice.objects.filter(order=order).first()
        if existing is not None:
            if (
                existing.subtotal_toman != subtotal
                or existing.adjustments_total_toman != adjustments
                or existing.grand_total_toman != grand_total
                or existing.customer_id != order.customer_id
            ):
                raise FinanceConflict(
                    "An invoice already exists for this order with different totals."
                )
            return existing
        descriptions = _order_snapshot_items(order, revision)
        invoice = Invoice.objects.create(
            invoice_number=_new_number("INV-"),
            order=order,
            customer=order.customer,
            currency=CURRENCY_TOMAN,
            subtotal_toman=subtotal,
            adjustments_total_toman=adjustments,
            grand_total_toman=grand_total,
            issued_by=actor,
            issued_at=database_now(),
            request_id=request_id,
        )
        max_line = 0
        for item in order_items:
            InvoiceItem.objects.create(
                invoice=invoice,
                line_number=item.line_number,
                order_item=item,
                description=_order_item_description(item, descriptions),
                quantity=item.quantity,
                line_total_toman=item.line_total_toman,
            )
            max_line = max(max_line, item.line_number)
        if order_adjustments_total != 0:
            InvoiceItem.objects.create(
                invoice=invoice,
                line_number=max_line + 1,
                order_item=None,
                description="Order-level adjustments recorded on order snapshot",
                quantity=Decimal("1.000"),
                line_total_toman=order_adjustments_total,
            )
        allocated_total = (
            PaymentAllocation.objects.filter(order=order).aggregate(
                total=Sum("amount_toman")
            )["total"]
            or 0
        )
        if allocated_total > grand_total:
            raise FinanceIntegrityError(
                "Recorded payment allocations exceed the invoice grand total."
            )
        receivable = CustomerReceivable.objects.create(
            invoice=invoice,
            order=order,
            customer=order.customer,
            original_amount_toman=grand_total,
            paid_amount_toman=allocated_total,
            outstanding_amount_toman=grand_total - allocated_total,
            status=receivable_status_for(grand_total, allocated_total),
        )
        _audit(
            action="finance.invoice.issued",
            entity_type="Invoice",
            entity_id=invoice.pk,
            actor=actor,
            request_id=request_id,
            after=_invoice_snapshot(invoice),
        )
        _audit(
            action="finance.receivable.created",
            entity_type="CustomerReceivable",
            entity_id=receivable.pk,
            actor=actor,
            request_id=request_id,
            after={
                "id": str(receivable.pk),
                "invoice_id": str(invoice.pk),
                "original_amount_toman": receivable.original_amount_toman,
                "paid_amount_toman": receivable.paid_amount_toman,
                "outstanding_amount_toman": receivable.outstanding_amount_toman,
                "status": receivable.status,
            },
        )
        return invoice

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_INVOICE_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="Invoice",
        model=Invoice,
        handler=handler,
        response_builder=_invoice_snapshot,
        request_id=request_id,
    )


# --- Expenses ----------------------------------------------------------------


def create_expense(
    *,
    actor,
    cash_account_id,
    category,
    description,
    amount_toman,
    incurred_at=None,
    reference_text="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, FINANCE_PERMISSIONS["record_expense"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    clean_category = _clean_text_value(
        category, "category", max_length=MAX_CODE_LENGTH
    )
    clean_description = _clean_text_value(
        description, "description", max_length=MAX_DESCRIPTION_LENGTH
    )
    clean_amount = _clean_money_value(amount_toman, "amount_toman")
    clean_incurred_at = _clean_dt_value(
        incurred_at, "incurred_at", allow_none=True
    )
    clean_reference = _clean_text_value(
        reference_text,
        "reference_text",
        max_length=MAX_REFERENCE_LENGTH,
        required=False,
    )
    request_hash = hash_payload(
        {
            "cash_account_id": str(cash_account_id),
            "category": clean_category,
            "description": clean_description,
            "amount_toman": clean_amount,
            "incurred_at": iso(clean_incurred_at),
            "reference_text": clean_reference,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        acquire_transaction_locks([cash_account_scope(cash_account_id)])
        account = _get_active_cash_account(cash_account_id)
        now = database_now()
        occurred_at = clean_incurred_at or now
        expense = Expense.objects.create(
            expense_number=_new_number("EXP-"),
            cash_account=account,
            category=clean_category,
            description=clean_description,
            amount_toman=clean_amount,
            incurred_at=occurred_at,
            reference_text=clean_reference,
            created_by=actor,
            request_id=request_id,
        )
        _audit(
            action="finance.expense.recorded",
            entity_type="Expense",
            entity_id=expense.pk,
            actor=actor,
            request_id=request_id,
            after=_expense_snapshot(expense),
        )
        _post_transaction_locked(
            actor=actor,
            cash_account=account,
            direction=TransactionDirection.OUT,
            category=TransactionCategory.EXPENSE,
            amount_toman=expense.amount_toman,
            occurred_at=occurred_at,
            reference_type="expense",
            reference_id=expense.pk,
            description=expense.description,
            request_id=request_id,
        )
        return expense

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_EXPENSE_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="Expense",
        model=Expense,
        handler=handler,
        response_builder=_expense_snapshot,
        request_id=request_id,
    )


# --- Credit ledger -----------------------------------------------------------


def create_credit_entry(
    *,
    actor,
    customer_id,
    direction,
    amount_toman,
    reason,
    reference_text="",
    idempotency_key,
    request_id="",
):
    _check_permission(actor, FINANCE_PERMISSIONS["manage_credit"])
    request_id = _clean_request_id(request_id)
    key = _validate_key(idempotency_key)
    if not isinstance(direction, str) or direction not in {
        value for value, _ in CreditDirection.choices
    }:
        raise InvalidFinanceInput(
            "Unsupported credit ledger direction.", field="direction"
        )
    clean_amount = _clean_money_value(amount_toman, "amount_toman")
    clean_reason = _clean_text_value(
        reason, "reason", max_length=MAX_REASON_LENGTH
    )
    clean_reference = _clean_text_value(
        reference_text,
        "reference_text",
        max_length=MAX_REFERENCE_LENGTH,
        required=False,
    )
    request_hash = hash_payload(
        {
            "customer_id": str(customer_id),
            "direction": direction,
            "amount_toman": clean_amount,
            "reason": clean_reason,
            "reference_text": clean_reference,
            "actor_id": str(actor.pk),
            "request_id": request_id,
        }
    )

    def handler():
        from apps.customers.models import Customer

        customer = get_or_not_found(Customer, customer_id, "customer", FinanceNotFound)
        entry = CreditLedger.objects.create(
            customer=customer,
            direction=direction,
            amount_toman=clean_amount,
            reason=clean_reason,
            reference_text=clean_reference,
            recorded_by=actor,
            recorded_at=database_now(),
            request_id=request_id,
        )
        _audit(
            action="finance.credit.recorded",
            entity_type="CreditLedger",
            entity_id=entry.pk,
            actor=actor,
            request_id=request_id,
            reason=clean_reason,
            after=_credit_snapshot(entry),
        )
        return entry

    return _run_idempotent(
        actor=actor,
        operation=OPERATION_CREDIT_CREATE,
        key=key,
        request_hash=request_hash,
        result_type="CreditLedger",
        model=CreditLedger,
        handler=handler,
        response_builder=_credit_snapshot,
        request_id=request_id,
    )


# --- Supplier payables (internal integration entry points) -------------------


def _payable_snapshot(obj: SupplierPayable) -> dict:
    return {
        "id": str(obj.pk),
        "supplier_id": str(obj.supplier_id),
        "supplier_name": obj.supplier_name,
        "supplier_invoice_id": str(obj.supplier_invoice_id),
        "supplier_invoice_number": obj.supplier_invoice_number,
        "original_amount_toman": obj.original_amount_toman,
        "paid_amount_toman": obj.paid_amount_toman,
        "outstanding_amount_toman": obj.outstanding_amount_toman,
        "status": obj.status,
    }


def create_supplier_payable(
    *,
    actor,
    supplier_id,
    supplier_name,
    supplier_invoice_id,
    supplier_invoice_number,
    amount_toman,
    request_id="",
):
    """Create a supplier payable from an immutable supplier invoice.

    Called atomically by the purchasing service inside its idempotent
    transaction; permission checks occur at the purchasing boundary.
    """
    clean_supplier_name = clean_text(
        supplier_name,
        "supplier_name",
        max_length=MAX_NAME_LENGTH,
        error_cls=InvalidFinanceInput,
    )
    clean_invoice_number = clean_text(
        supplier_invoice_number,
        "supplier_invoice_number",
        max_length=128,
        error_cls=InvalidFinanceInput,
    )
    clean_amount = clean_money(
        amount_toman,
        "amount_toman",
        error_cls=InvalidFinanceInput,
    )
    acquire_transaction_lock(supplier_invoice_scope(supplier_invoice_id))
    if SupplierPayable.objects.filter(supplier_invoice_id=supplier_invoice_id).exists():
        raise FinanceConflict(
            "A supplier payable already exists for this supplier invoice."
        )
    payable = SupplierPayable.objects.create(
        supplier_id=supplier_id,
        supplier_name=clean_supplier_name,
        supplier_invoice_id=supplier_invoice_id,
        supplier_invoice_number=clean_invoice_number,
        original_amount_toman=clean_amount,
        paid_amount_toman=0,
        outstanding_amount_toman=clean_amount,
        status="open",
    )
    _audit(
        action="finance.supplier_payable.created",
        entity_type="SupplierPayable",
        entity_id=payable.pk,
        actor=actor,
        request_id=request_id,
        after=_payable_snapshot(payable),
    )
    return payable


def apply_supplier_payment_ledger(
    *,
    actor,
    payment_id,
    payment_number,
    supplier_invoice_id,
    amount_toman,
    cash_account_id,
    occurred_at,
    request_id="",
):
    """Post a supplier payment outbound transaction and reduce the payable.

    Called atomically by the purchasing supplier payment service inside its
    idempotent transaction; permission and payable bounds are enforced there
    and again here under locks and database triggers.
    """
    clean_amount = clean_money(
        amount_toman, "amount_toman", error_cls=InvalidFinanceInput
    )
    acquire_transaction_locks(
        [
            supplier_invoice_scope(supplier_invoice_id),
            cash_account_scope(cash_account_id),
        ]
    )
    payable = SupplierPayable.objects.select_for_update().filter(
        supplier_invoice_id=supplier_invoice_id
    ).first()
    if payable is None:
        raise FinanceIntegrityError(
            "The supplier invoice has no payable record."
        )
    acquire_transaction_lock(payable_scope(payable.pk))
    payable = SupplierPayable.objects.select_for_update().get(pk=payable.pk)
    if clean_amount > payable.outstanding_amount_toman:
        raise FinanceConflict(
            "The supplier payment exceeds the payable outstanding amount."
        )
    account = _get_active_cash_account(cash_account_id)
    _post_transaction_locked(
        actor=actor,
        cash_account=account,
        direction=TransactionDirection.OUT,
        category=TransactionCategory.SUPPLIER_PAYMENT,
        amount_toman=clean_amount,
        occurred_at=occurred_at,
        reference_type="supplier_payment",
        reference_id=payment_id,
        description=f"Supplier payment {payment_number}",
        request_id=request_id,
    )
    before = _payable_snapshot(payable)
    new_paid = payable.paid_amount_toman + clean_amount
    if new_paid > payable.original_amount_toman:
        raise FinanceIntegrityError(
            "Supplier payable paid amount would exceed original."
        )
    payable.paid_amount_toman = new_paid
    payable.outstanding_amount_toman = payable.original_amount_toman - new_paid
    payable.status = payable_status_for(payable.original_amount_toman, new_paid)
    payable.save()
    _audit(
        action="finance.supplier_payable.updated",
        entity_type="SupplierPayable",
        entity_id=payable.pk,
        actor=actor,
        request_id=request_id,
        before=before,
        after=_payable_snapshot(payable),
    )
    return payable
