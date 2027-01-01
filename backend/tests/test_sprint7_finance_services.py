"""Service and integrity tests for Sprint 7 Finance on PostgreSQL."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.finance import services
from apps.finance.constants import (
    CreditDirection,
    PaymentStatus,
    RefundMethod,
    TransactionCategory,
    TransactionDirection,
)
from apps.finance.errors import (
    FinanceConflict,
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
from apps.finance.models import (
    CashAccount,
    CreditLedger,
    CustomerReceivable,
    Expense,
    FinancialTransaction,
    Invoice,
    Payment,
    PaymentAllocation,
    Refund,
)
from apps.orders.constants import OrderStatus
from apps.orders.models import OrderStatusHistory
from tests.sprint7_gateway import SyntheticPaymentGateway
from tests.sprint7_helpers import (
    all_finance_staff,
    all_purchasing_staff,
    key,
    make_cash_account,
    make_customer_order,
    make_finance_staff,
    make_order_customer,
    make_po,
    make_purchasing_staff,
    make_refundable_payment,
    make_supplier,
)
from tests.sprint7_helpers import key as _key  # noqa: F401

pytestmark = pytest.mark.django_db

SYNTHETIC_GATEWAY_PATH = "tests.sprint7_gateway.SyntheticPaymentGateway"


@pytest.fixture(autouse=True)
def _reset_gateway_double():
    SyntheticPaymentGateway.reset()
    yield
    SyntheticPaymentGateway.reset()


def _confirmed_callback(payment: Payment, **overrides):
    payload = {
        "verified": True,
        "provider": payment.provider,
        "provider_transaction_id": payment.provider_transaction_id,
        "payment_number": payment.payment_number,
        "status": "confirmed",
        "amount_toman": payment.amount_toman,
        "currency": "TOM",
        "note": "Synthetic verified callback",
    }
    payload.update(overrides)
    return payload


def test_cash_account_setup_balance_permissions_idempotency_and_validation():
    actor = all_finance_staff()
    viewer = make_finance_staff("view_finance")
    with pytest.raises(FinancePermissionDenied):
        services.create_cash_account(
            actor=viewer,
            code="DENIED-1",
            name="Denied Account",
            account_type="cash",
            idempotency_key=key(),
        )

    create_key = key("cash-create")
    account = services.create_cash_account(
        actor=actor,
        code="CASH-ONE",
        name="Synthetic Cash Desk",
        account_type="cash",
        notes="Synthetic notes",
        idempotency_key=create_key,
        request_id="req-s7-cash",
    )
    assert account.currency == "TOM"
    assert account.is_active is True
    replay = services.create_cash_account(
        actor=actor,
        code="CASH-ONE",
        name="Synthetic Cash Desk",
        account_type="cash",
        notes="Synthetic notes",
        idempotency_key=create_key,
        request_id="req-s7-cash",
    )
    assert replay.pk == account.pk
    with pytest.raises(IdempotencyConflict):
        services.create_cash_account(
            actor=actor,
            code="CASH-ONE",
            name="Changed Name",
            account_type="cash",
            notes="Synthetic notes",
            idempotency_key=create_key,
            request_id="req-s7-cash",
        )
    with pytest.raises(FinanceConflict):
        services.create_cash_account(
            actor=actor,
            code="CASH-ONE",
            name="Duplicate Code",
            account_type="cash",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidIdempotencyKey):
        services.create_cash_account(
            actor=actor,
            code="CASH-SHORT-KEY",
            name="Bad Key",
            account_type="cash",
            idempotency_key="short",
        )
    with pytest.raises(InvalidFinanceInput) as exc:
        services.create_cash_account(
            actor=actor,
            code="bad code",
            name="Bad Code",
            account_type="cash",
            idempotency_key=key(),
        )
    assert exc.value.field == "code"
    with pytest.raises(InvalidFinanceInput) as exc:
        services.create_cash_account(
            actor=actor,
            code="CASH-BAD-TYPE",
            name="Bad Type",
            account_type="crypto",
            idempotency_key=key(),
        )
    assert exc.value.field == "account_type"
    with pytest.raises(InvalidFinanceInput):
        services.update_cash_account(
            actor=actor,
            cash_account_id=account.id,
            updates={},
            idempotency_key=key(),
        )
    with pytest.raises(InvalidFinanceInput):
        services.update_cash_account(
            actor=actor,
            cash_account_id=account.id,
            updates={"currency": "USD"},
            idempotency_key=key(),
        )

    updated = services.update_cash_account(
        actor=actor,
        cash_account_id=account.id,
        updates={"name": "Synthetic Cash Desk Updated", "notes": "Updated"},
        idempotency_key=key(),
    )
    assert updated.name == "Synthetic Cash Desk Updated"
    assert AuditLog.objects.filter(
        action="finance.cash_account.created", entity_id=account.pk
    ).exists()
    assert AuditLog.objects.filter(
        action="finance.cash_account.updated", entity_id=account.pk
    ).exists()
    assert not CashAccount.objects.filter(name="Changed Name").exists()

    empty_balance = services.cash_account_balance(
        actor=viewer, cash_account_id=account.id
    )
    assert empty_balance == {
        "cash_account_id": str(account.id),
        "code": "CASH-ONE",
        "currency": "TOM",
        "total_in_toman": 0,
        "total_out_toman": 0,
        "balance_toman": 0,
        "transaction_count": 0,
    }
    with pytest.raises(FinanceNotFound):
        services.cash_account_balance(
            actor=actor,
            cash_account_id="00000000-0000-0000-0000-000000000000",
        )
    with pytest.raises(FinancePermissionDenied):
        services.cash_account_balance(
            actor=make_finance_staff("manage_cashaccount"),
            cash_account_id=account.id,
        )


def test_manual_payment_allocations_receivable_and_order_status_immutability():
    actor = all_finance_staff()
    no_allocate = make_finance_staff("view_finance", "record_payment")
    customer, order = make_customer_order()
    account = make_cash_account(actor)
    initial_status = order.status
    initial_history = OrderStatusHistory.objects.filter(order=order).count()
    assert initial_status == OrderStatus.AWAITING_PAYMENT

    with pytest.raises(FinancePermissionDenied):
        services.record_manual_payment(
            actor=no_allocate,
            customer_id=customer.id,
            amount_toman=1000,
            method="cash",
            cash_account_id=account.id,
            allocations=[
                {"order": order.id, "amount_toman": 500, "notes": "Needs allocation"}
            ],
            idempotency_key=key(),
        )
    assert not Payment.objects.exists()
    assert not FinancialTransaction.objects.exists()

    with pytest.raises(InvalidFinanceInput) as exc:
        services.record_manual_payment(
            actor=actor,
            customer_id=customer.id,
            amount_toman=0,
            method="cash",
            cash_account_id=account.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "amount_toman"
    with pytest.raises(InvalidFinanceInput) as exc:
        services.record_manual_payment(
            actor=actor,
            customer_id=customer.id,
            amount_toman=True,
            method="cash",
            cash_account_id=account.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "amount_toman"
    with pytest.raises(InvalidFinanceInput) as exc:
        services.record_manual_payment(
            actor=actor,
            customer_id=customer.id,
            amount_toman=1000,
            method="online_gateway",
            cash_account_id=account.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "method"

    payment = services.record_manual_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=1500,
        method="cash",
        cash_account_id=account.id,
        reference_text="Synthetic cash receipt",
        allocations=[
            {"order": order.id, "amount_toman": order.grand_total_toman, "notes": "Full"}
        ],
        idempotency_key=key("pay"),
        request_id="req-s7-pay",
    )
    assert payment.payment_number.startswith("PAY-")
    assert payment.status == PaymentStatus.CONFIRMED
    assert payment.provider == "" and payment.provider_transaction_id == ""
    assert payment.confirmed_by_id == actor.id
    assert payment.paid_at is not None and payment.confirmed_at is not None
    allocation = PaymentAllocation.objects.get(payment=payment)
    assert allocation.order_id == order.id
    assert allocation.amount_toman == order.grand_total_toman
    txn = FinancialTransaction.objects.get(
        reference_type="payment", reference_id=payment.pk
    )
    assert txn.direction == TransactionDirection.IN
    assert txn.category == TransactionCategory.CUSTOMER_PAYMENT
    assert txn.amount_toman == 1500
    assert txn.created_by_id == actor.id
    balance = services.cash_account_balance(actor=actor, cash_account_id=account.id)
    assert balance["total_in_toman"] == 1500
    assert balance["balance_toman"] == 1500
    assert balance["transaction_count"] == 1

    order.refresh_from_db()
    assert order.status == initial_status
    assert OrderStatusHistory.objects.filter(order=order).count() == initial_history
    assert AuditLog.objects.filter(
        action="finance.payment.confirmed", entity_id=payment.pk
    ).exists()
    assert AuditLog.objects.filter(
        action="finance.payment_allocated", entity_id=allocation.pk
    ).exists()

    # Remaining unallocated payment amount cannot be pushed into the same order.
    with pytest.raises(FinanceConflict):
        services.allocate_payment(
            actor=actor,
            payment_id=payment.id,
            order_id=order.id,
            amount_toman=1,
            idempotency_key=key(),
        )
    other_account = make_cash_account(actor)
    # Order bounds also apply when an earlier partial allocation exists.
    customer2, order2 = make_customer_order()
    payment2 = services.record_manual_payment(
        actor=actor,
        customer_id=customer2.id,
        amount_toman=order2.grand_total_toman + 100,
        method="bank_transfer",
        cash_account_id=other_account.id,
        idempotency_key=key(),
    )
    services.allocate_payment(
        actor=actor,
        payment_id=payment2.id,
        order_id=order2.id,
        amount_toman=100,
        idempotency_key=key(),
    )
    with pytest.raises(FinanceConflict):
        services.allocate_payment(
            actor=actor,
            payment_id=payment2.id,
            order_id=order2.id,
            amount_toman=order2.grand_total_toman,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidFinanceInput) as exc:
        services.allocate_payment(
            actor=actor,
            payment_id=payment2.id,
            order_id=order.id,
            amount_toman=10,
            idempotency_key=key(),
        )
    assert exc.value.field == "order"
    # Inactive cash account rejects manual payment.
    services.update_cash_account(
        actor=actor,
        cash_account_id=other_account.id,
        updates={"is_active": False},
        idempotency_key=key(),
    )
    with pytest.raises(InvalidFinanceState):
        services.record_manual_payment(
            actor=actor,
            customer_id=customer2.id,
            amount_toman=100,
            method="cash",
            cash_account_id=other_account.id,
            idempotency_key=key(),
        )


def test_invoice_snapshot_exact_totals_adjustments_receivable_and_idempotency():
    finance_actor = all_finance_staff()
    customer, order = make_customer_order(
        quantity="2", base_price_toman=1000, component_rate=250, discount_amount_toman=200
    )
    account = make_cash_account(finance_actor)
    payment = services.record_manual_payment(
        actor=finance_actor,
        customer_id=customer.id,
        amount_toman=500,
        method="cash",
        cash_account_id=account.id,
        allocations=[{"order": order.id, "amount_toman": 500}],
        idempotency_key=key(),
    )
    assert payment.amount_toman == 500

    invoice_key = key("invoice")
    invoice = services.create_invoice(
        actor=finance_actor,
        order_id=order.id,
        idempotency_key=invoice_key,
        request_id="req-s7-invoice",
    )
    assert invoice.invoice_number.startswith("INV-")
    assert invoice.order_id == order.id
    assert invoice.customer_id == customer.id
    assert invoice.currency == "TOM"
    assert invoice.subtotal_toman == order.subtotal_toman
    assert invoice.adjustments_total_toman == order.adjustments_total_toman
    assert invoice.grand_total_toman == order.grand_total_toman
    assert invoice.grand_total_toman == (
        invoice.subtotal_toman + invoice.adjustments_total_toman
    )
    items = list(invoice.items.order_by("line_number"))
    assert sum(item.line_total_toman for item in items) == invoice.grand_total_toman
    # The synthetic discount is a line-level adjustment already reflected in
    # each order item line total, so no duplicate order-level adjustment line
    # is added.
    assert all(item.order_item_id is not None for item in items)
    assert len(items) == order.items.count()
    for item in items:
        assert item.line_total_toman == item.order_item.line_total_toman
        assert item.quantity == item.order_item.quantity
    receivable = CustomerReceivable.objects.get(invoice=invoice)
    assert receivable.original_amount_toman == invoice.grand_total_toman
    assert receivable.paid_amount_toman == 500
    assert receivable.outstanding_amount_toman == invoice.grand_total_toman - 500
    assert receivable.status == (
        "settled"
        if invoice.grand_total_toman == 500
        else "partial"
        if invoice.grand_total_toman > 500
        else "open"
    )
    assert AuditLog.objects.filter(
        action="finance.invoice.issued", entity_id=invoice.pk
    ).exists()

    replay = services.create_invoice(
        actor=finance_actor,
        order_id=order.id,
        idempotency_key=invoice_key,
        request_id="req-s7-invoice",
    )
    assert replay.pk == invoice.pk
    another_key = services.create_invoice(
        actor=finance_actor,
        order_id=order.id,
        idempotency_key=key(),
    )
    assert another_key.pk == invoice.pk
    assert Invoice.objects.filter(order=order).count() == 1


def test_refund_manual_bounds_immutability_ledger_and_online_fail_closed():
    actor = all_finance_staff()
    payment, customer, account = make_refundable_payment(amount_toman=1000)
    second_account = make_cash_account(actor)
    with pytest.raises(FinancePermissionDenied):
        services.create_refund(
            actor=make_finance_staff("view_finance"),
            payment_id=payment.id,
            amount_toman=100,
            method="cash",
            cash_account_id=second_account.id,
            reason="No permission",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidFinanceInput):
        services.create_refund(
            actor=actor,
            payment_id=payment.id,
            amount_toman=100,
            method="cash",
            cash_account_id=second_account.id,
            reason="   ",
            idempotency_key=key(),
        )
    refund = services.create_refund(
        actor=actor,
        payment_id=payment.id,
        amount_toman=400,
        method="cash",
        cash_account_id=second_account.id,
        reason="Synthetic partial refund",
        idempotency_key=key(),
        request_id="req-s7-refund",
    )
    assert refund.refund_number.startswith("RFN-")
    assert refund.status == "recorded"
    assert refund.customer_id == customer.id
    assert refund.provider_refund_reference == ""
    out_txn = FinancialTransaction.objects.get(
        reference_type="refund", reference_id=refund.pk
    )
    assert out_txn.direction == TransactionDirection.OUT
    assert out_txn.category == TransactionCategory.REFUND
    assert out_txn.amount_toman == 400
    balance = services.cash_account_balance(
        actor=actor, cash_account_id=second_account.id
    )
    assert balance["total_out_toman"] == 400
    assert balance["balance_toman"] == -400

    with pytest.raises(FinanceConflict):
        services.create_refund(
            actor=actor,
            payment_id=payment.id,
            amount_toman=601,
            method="cash",
            cash_account_id=second_account.id,
            reason="Too much",
            idempotency_key=key(),
        )
    final = services.create_refund(
        actor=actor,
        payment_id=payment.id,
        amount_toman=600,
        method="card_reader",
        cash_account_id=second_account.id,
        reason="Synthetic remainder",
        idempotency_key=key(),
    )
    assert final.amount_toman == 600
    assert Refund.objects.filter(payment=payment).count() == 2
    with pytest.raises(FinanceConflict):
        services.create_refund(
            actor=actor,
            payment_id=payment.id,
            amount_toman=1,
            method="cash",
            cash_account_id=second_account.id,
            reason="Exhausted",
            idempotency_key=key(),
        )

    # Online refunds fail closed with the default disabled gateway and persist nothing.
    online_payment, _online_customer, _online_account = make_refundable_payment(
        amount_toman=100
    )
    before_refunds = Refund.objects.count()
    before_txns = FinancialTransaction.objects.count()
    with pytest.raises(PaymentGatewayUnavailable):
        services.create_refund(
            actor=actor,
            payment_id=online_payment.id,
            amount_toman=50,
            method=RefundMethod.ONLINE_GATEWAY,
            cash_account_id=second_account.id,
            reason="Unavailable provider",
            idempotency_key=key(),
        )
    assert Refund.objects.count() == before_refunds
    assert FinancialTransaction.objects.count() == before_txns
    assert AuditLog.objects.filter(
        action="finance.refund.recorded", entity_id=refund.pk
    ).exists()


def test_online_payment_and_callback_default_disabled_fails_closed():
    actor = all_finance_staff()
    customer = make_order_customer(with_address=False)
    account = make_cash_account(actor, account_type="online_gateway")
    with pytest.raises(PaymentGatewayUnavailable):
        services.create_online_payment(
            actor=actor,
            customer_id=customer.id,
            amount_toman=1000,
            cash_account_id=account.id,
            callback_url="https://example.test/callback",
            reference_text="Synthetic online",
            idempotency_key=key(),
        )
    assert not Payment.objects.exists()
    assert not FinancialTransaction.objects.exists()
    with pytest.raises(PaymentGatewayUnavailable):
        services.handle_online_payment_callback(
            payload={"status": "confirmed", "amount_toman": 1000},
            headers={"X-Synthetic-Signature": "browser-success"},
        )
    assert not Payment.objects.exists()
    assert not FinancialTransaction.objects.exists()


def test_synthetic_gateway_online_creation_callback_and_reconciliation_protocol(settings):
    settings.FINANCE_PAYMENT_GATEWAY = SYNTHETIC_GATEWAY_PATH
    actor = all_finance_staff()
    customer = make_order_customer(with_address=False)
    account = make_cash_account(actor, account_type="online_gateway")

    create_key = key("online")
    payment = services.create_online_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=2000,
        cash_account_id=account.id,
        callback_url="https://example.test/callback",
        reference_text="Synthetic online payment",
        idempotency_key=create_key,
        request_id="req-s7-online",
    )
    assert payment.payment_number.startswith("PAY-")
    assert payment.method == "online_gateway"
    assert payment.status == PaymentStatus.PENDING
    assert payment.provider == "synthetic_gateway"
    assert payment.provider_transaction_id == f"SYN-{payment.payment_number}"
    assert payment.paid_at is None and payment.confirmed_at is None
    assert not FinancialTransaction.objects.filter(
        reference_type="payment", reference_id=payment.pk
    ).exists()
    replay = services.create_online_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=2000,
        cash_account_id=account.id,
        callback_url="https://example.test/callback",
        reference_text="Synthetic online payment",
        idempotency_key=create_key,
        request_id="req-s7-online",
    )
    assert replay.pk == payment.pk
    calls = SyntheticPaymentGateway.state()["calls"]
    assert sum(1 for name, _ in calls if name == "create_payment") == 1

    # Pending callbacks keep the payment pending and never post money.
    SyntheticPaymentGateway.configure(
        verify_callback_result={
            "verified": True,
            "provider": "synthetic_gateway",
            "provider_transaction_id": payment.provider_transaction_id,
            "payment_number": payment.payment_number,
            "status": "pending",
            "note": "Awaiting bank confirmation",
        }
    )
    pending = services.handle_online_payment_callback(
        payload={"payment_number": payment.payment_number},
        headers={"X-Synthetic-Signature": "valid"},
    )
    assert pending.status == PaymentStatus.PENDING
    assert pending.reconciliation_note == "Awaiting bank confirmation"
    assert pending.last_reconciled_at is not None
    assert not FinancialTransaction.objects.filter(
        reference_type="payment", reference_id=payment.pk
    ).exists()

    # Unknown statuses remain pending with a recorded note.
    SyntheticPaymentGateway.configure(
        verify_callback_result={
            "verified": True,
            "provider": "synthetic_gateway",
            "payment_number": payment.payment_number,
            "status": "mystery-state",
        }
    )
    unknown = services.handle_online_payment_callback(
        payload={"payment_number": payment.payment_number},
        headers={"X-Synthetic-Signature": "valid"},
    )
    assert unknown.status == PaymentStatus.PENDING
    assert "mystery-state" in unknown.reconciliation_note

    # Verified confirmation posts exactly one inbound transaction, even if replayed.
    SyntheticPaymentGateway.configure(
        verify_callback_result=_confirmed_callback(payment)
    )
    confirmed = services.handle_online_payment_callback(
        payload={"payment_number": payment.payment_number},
        headers={"X-Synthetic-Signature": "valid"},
    )
    assert confirmed.status == PaymentStatus.CONFIRMED
    assert confirmed.paid_at is not None and confirmed.confirmed_at is not None
    assert confirmed.confirmed_by_id is None
    assert confirmed.failure_reason == ""
    assert confirmed.reconciliation_note == "Synthetic verified callback"
    txn = FinancialTransaction.objects.get(
        reference_type="payment", reference_id=payment.pk
    )
    assert txn.direction == TransactionDirection.IN
    assert txn.category == TransactionCategory.CUSTOMER_PAYMENT
    assert txn.amount_toman == 2000
    assert txn.created_by_id == payment.created_by_id
    assert txn.created_by_id == actor.id
    duplicate = services.handle_online_payment_callback(
        payload={"payment_number": payment.payment_number},
        headers={"X-Synthetic-Signature": "valid"},
    )
    assert duplicate.pk == confirmed.pk
    assert duplicate.status == PaymentStatus.CONFIRMED
    assert FinancialTransaction.objects.filter(
        reference_type="payment", reference_id=payment.pk
    ).count() == 1
    assert AuditLog.objects.filter(
        action="finance.payment.confirmed", entity_id=payment.pk
    ).count() == 1

    # Terminal payments cannot transition to a different terminal state.
    SyntheticPaymentGateway.configure(
        verify_callback_result=_confirmed_callback(payment, status="failed")
    )
    with pytest.raises(InvalidFinanceState):
        services.handle_online_payment_callback(
            payload={"payment_number": payment.payment_number},
            headers={"X-Synthetic-Signature": "valid"},
        )

    # Reconciliation queries the provider and confirms a separate pending payment.
    second = services.create_online_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=3000,
        cash_account_id=account.id,
        reference_text="Second synthetic online payment",
        idempotency_key=key(),
    )
    SyntheticPaymentGateway.configure(
        query_payment_result={
            "provider": "synthetic_gateway",
            "provider_transaction_id": second.provider_transaction_id,
            "status": "paid",
            "amount_toman": 3000,
            "currency": "TOM",
            "note": "Provider query confirmed",
        }
    )
    reconcile_key = key("reconcile")
    reconciled = services.reconcile_payment(
        actor=actor,
        payment_id=second.id,
        reconciliation_note="Manual reconciliation note",
        idempotency_key=reconcile_key,
        request_id="req-s7-reconcile",
    )
    assert reconciled.status == PaymentStatus.CONFIRMED
    assert reconciled.reconciliation_note == "Manual reconciliation note"
    assert reconciled.last_reconciled_at is not None
    assert FinancialTransaction.objects.filter(
        reference_type="payment", reference_id=second.pk
    ).count() == 1
    replay_reconcile = services.reconcile_payment(
        actor=actor,
        payment_id=second.id,
        reconciliation_note="Manual reconciliation note",
        idempotency_key=reconcile_key,
        request_id="req-s7-reconcile",
    )
    assert replay_reconcile.pk == reconciled.pk

    # Query returning unknown stays pending without posting money.
    third = services.create_online_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=1500,
        cash_account_id=account.id,
        idempotency_key=key(),
    )
    SyntheticPaymentGateway.configure(query_payment_result={"status": "unknown"})
    still_pending = services.reconcile_payment(
        actor=actor,
        payment_id=third.id,
        idempotency_key=key(),
    )
    assert still_pending.status == PaymentStatus.PENDING
    assert still_pending.last_reconciled_at is not None
    assert "unknown" in still_pending.reconciliation_note.lower()
    assert not FinancialTransaction.objects.filter(
        reference_type="payment", reference_id=third.pk
    ).exists()


@pytest.mark.parametrize(
    "overrides,error_cls",
    [
        ({"verified": False}, PaymentCallbackRejected),
        ({"provider": "other_provider"}, PaymentCallbackRejected),
        ({"provider_transaction_id": "WRONG-TXN"}, PaymentCallbackRejected),
        ({"payment_number": "PAY-WRONG"}, PaymentCallbackRejected),
        ({"amount_toman": None}, PaymentAmountMismatch),
        ({"amount_toman": True}, PaymentAmountMismatch),
        ({"amount_toman": 2001}, PaymentAmountMismatch),
        ({"amount_toman": 2000.0}, PaymentAmountMismatch),
        ({"amount_toman": "2000"}, PaymentAmountMismatch),
        ({"currency": "USD"}, PaymentAmountMismatch),
    ],
)
def test_callback_rejects_unverified_mismatched_or_non_strict_amounts(
    settings, overrides, error_cls
):
    settings.FINANCE_PAYMENT_GATEWAY = SYNTHETIC_GATEWAY_PATH
    actor = all_finance_staff()
    customer = make_order_customer(with_address=False)
    account = make_cash_account(actor, account_type="online_gateway")
    payment = services.create_online_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=2000,
        cash_account_id=account.id,
        idempotency_key=key(),
    )
    SyntheticPaymentGateway.configure(
        verify_callback_result=_confirmed_callback(payment, **overrides)
    )
    with pytest.raises(error_cls):
        services.handle_online_payment_callback(
            payload={"payment_number": payment.payment_number},
            headers={"X-Synthetic-Signature": "invalid"},
        )
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PENDING
    assert not FinancialTransaction.objects.filter(
        reference_type="payment", reference_id=payment.pk
    ).exists()


def test_synthetic_gateway_disabled_is_fail_closed_for_create_callback_query_refund(
    settings,
):
    settings.FINANCE_PAYMENT_GATEWAY = SYNTHETIC_GATEWAY_PATH
    actor = all_finance_staff()
    customer = make_order_customer(with_address=False)
    account = make_cash_account(actor, account_type="online_gateway")
    payment = services.create_online_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=1000,
        cash_account_id=account.id,
        idempotency_key=key(),
    )

    # Toggle the double off while its methods still return dicts; every gate must
    # fail closed rather than trusting the returned data.
    SyntheticPaymentGateway.configure(
        enabled=False,
        create_payment_result={
            "provider_transaction_id": "SHOULD-NOT-PERSIST",
            "provider": "synthetic_gateway",
        },
        verify_callback_result=_confirmed_callback(payment),
        query_payment_result={
            "provider": "synthetic_gateway",
            "status": "confirmed",
            "amount_toman": 1000,
            "currency": "TOM",
        },
        create_refund_result={"provider_refund_reference": "SHOULD-NOT-REFUND"},
    )
    with pytest.raises((PaymentGatewayError, PaymentGatewayUnavailable)):
        services.create_online_payment(
            actor=actor,
            customer_id=customer.id,
            amount_toman=1000,
            cash_account_id=account.id,
            idempotency_key=key(),
        )
    with pytest.raises((PaymentGatewayError, PaymentGatewayUnavailable)):
        services.handle_online_payment_callback(
            payload={"payment_number": payment.payment_number}, headers={}
        )
    with pytest.raises((PaymentGatewayError, PaymentGatewayUnavailable)):
        services.reconcile_payment(
            actor=actor,
            payment_id=payment.id,
            idempotency_key=key(),
        )
    # The pending payment remains unchanged after all rejected operations.
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PENDING

    # Build a separate confirmed payment with default enabled double, then disable.
    SyntheticPaymentGateway.configure(enabled=True, verify_callback_result=None)
    confirmed_payment = services.create_online_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=1000,
        cash_account_id=account.id,
        idempotency_key=key(),
    )
    SyntheticPaymentGateway.configure(
        verify_callback_result=_confirmed_callback(confirmed_payment)
    )
    services.handle_online_payment_callback(
        payload={"payment_number": confirmed_payment.payment_number}, headers={}
    )
    SyntheticPaymentGateway.configure(
        enabled=False,
        create_refund_result={"provider_refund_reference": "SHOULD-NOT-REFUND"},
    )
    with pytest.raises((PaymentGatewayError, PaymentGatewayUnavailable)):
        services.create_refund(
            actor=actor,
            payment_id=confirmed_payment.id,
            amount_toman=100,
            method=RefundMethod.ONLINE_GATEWAY,
            cash_account_id=account.id,
            reason="Disabled gateway",
            idempotency_key=key(),
        )
    assert not Refund.objects.filter(payment=confirmed_payment).exists()


def test_synthetic_gateway_refund_posts_outbound_and_returns_provider_reference(settings):
    settings.FINANCE_PAYMENT_GATEWAY = SYNTHETIC_GATEWAY_PATH
    actor = all_finance_staff()
    payment, _customer, account = make_refundable_payment(amount_toman=1000)
    refund = services.create_refund(
        actor=actor,
        payment_id=payment.id,
        amount_toman=250,
        method=RefundMethod.ONLINE_GATEWAY,
        cash_account_id=account.id,
        reason="Synthetic online refund",
        idempotency_key=key(),
    )
    assert refund.method == RefundMethod.ONLINE_GATEWAY
    assert refund.provider_refund_reference == "SYN-REFUND-1"
    assert refund.cash_account_id == account.id
    txn = FinancialTransaction.objects.get(
        reference_type="refund", reference_id=refund.pk
    )
    assert txn.direction == TransactionDirection.OUT
    assert txn.category == TransactionCategory.REFUND
    assert txn.amount_toman == 250


def test_expense_credit_ledger_and_validation_and_permissions():
    actor = all_finance_staff()
    customer = make_order_customer(with_address=False)
    account = make_cash_account(actor)
    viewer = make_finance_staff("view_finance")
    with pytest.raises(FinancePermissionDenied):
        services.create_expense(
            actor=viewer,
            cash_account_id=account.id,
            category="rent",
            description="No permission",
            amount_toman=100,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidFinanceInput) as exc:
        services.create_expense(
            actor=actor,
            cash_account_id=account.id,
            category="rent",
            description="Invalid amount",
            amount_toman=-1,
            idempotency_key=key(),
        )
    assert exc.value.field == "amount_toman"
    expense = services.create_expense(
        actor=actor,
        cash_account_id=account.id,
        category="rent",
        description="Synthetic expense",
        amount_toman=700,
        reference_text="Synthetic expense ref",
        idempotency_key=key(),
    )
    assert expense.expense_number.startswith("EXP-")
    txn = FinancialTransaction.objects.get(
        reference_type="expense", reference_id=expense.pk
    )
    assert txn.direction == TransactionDirection.OUT
    assert txn.category == TransactionCategory.EXPENSE
    assert txn.amount_toman == 700
    assert AuditLog.objects.filter(
        action="finance.expense.recorded", entity_id=expense.pk
    ).exists()

    with pytest.raises(FinancePermissionDenied):
        services.create_credit_entry(
            actor=viewer,
            customer_id=customer.id,
            direction=CreditDirection.CREDIT,
            amount_toman=100,
            reason="No permission",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidFinanceInput) as exc:
        services.create_credit_entry(
            actor=actor,
            customer_id=customer.id,
            direction="wrong",
            amount_toman=100,
            reason="Invalid direction",
            idempotency_key=key(),
        )
    assert exc.value.field == "direction"
    credit = services.create_credit_entry(
        actor=actor,
        customer_id=customer.id,
        direction=CreditDirection.CREDIT,
        amount_toman=1000,
        reason="Synthetic manual credit",
        reference_text="Synthetic credit ref",
        idempotency_key=key(),
    )
    debit = services.create_credit_entry(
        actor=actor,
        customer_id=customer.id,
        direction=CreditDirection.DEBIT,
        amount_toman=400,
        reason="Synthetic manual debit",
        idempotency_key=key(),
    )
    assert credit.direction == CreditDirection.CREDIT
    assert debit.direction == CreditDirection.DEBIT
    assert CreditLedger.objects.filter(customer=customer).count() == 2
    assert Expense.objects.filter(cash_account=account).count() == 1
    assert AuditLog.objects.filter(
        action="finance.credit.recorded", entity_id=credit.pk
    ).exists()


def test_supplier_payable_internal_bounds_and_duplicate_protection():
    from apps.finance.models import SupplierPayable
    from apps.purchasing import services as purchasing_services
    from apps.purchasing.errors import (
        PurchasingConflict,
        PurchasingPermissionDenied,
    )
    from apps.purchasing.models import SupplierPayment

    purchasing_actor = all_purchasing_staff()
    finance_actor = all_finance_staff()
    supplier = make_supplier(purchasing_actor)
    po = make_po(purchasing_actor, supplier)
    account = make_cash_account(finance_actor)
    no_pay_actor = make_purchasing_staff("view_supplier")

    invoice = purchasing_services.create_supplier_invoice(
        actor=purchasing_actor,
        supplier_id=supplier.id,
        purchase_order_id=po.id,
        supplier_invoice_number="SINV-FIN-1",
        amount_toman=1000,
        issue_date=timezone.localdate(),
        idempotency_key=key(),
    )
    payable = SupplierPayable.objects.get(supplier_invoice_id=invoice.id)
    assert payable.original_amount_toman == 1000
    assert payable.paid_amount_toman == 0
    assert payable.outstanding_amount_toman == 1000
    assert payable.status == "open"
    with pytest.raises(FinanceConflict):
        services.create_supplier_payable(
            actor=finance_actor,
            supplier_id=supplier.id,
            supplier_name=supplier.name,
            supplier_invoice_id=invoice.id,
            supplier_invoice_number=invoice.supplier_invoice_number,
            amount_toman=1000,
        )
    with pytest.raises(PurchasingPermissionDenied):
        purchasing_services.record_supplier_payment(
            actor=no_pay_actor,
            supplier_invoice_id=invoice.id,
            amount_toman=100,
            method="bank_transfer",
            cash_account_id=account.id,
            idempotency_key=key(),
        )
    with pytest.raises(PurchasingConflict):
        purchasing_services.record_supplier_payment(
            actor=purchasing_actor,
            supplier_invoice_id=invoice.id,
            amount_toman=1001,
            method="bank_transfer",
            cash_account_id=account.id,
            idempotency_key=key(),
        )
    assert SupplierPayment.objects.filter(supplier=supplier).count() == 0
    assert (
        FinancialTransaction.objects.filter(
            reference_type="supplier_payment"
        ).count()
        == 0
    )

    payment = purchasing_services.record_supplier_payment(
        actor=purchasing_actor,
        supplier_invoice_id=invoice.id,
        amount_toman=400,
        method="bank_transfer",
        cash_account_id=account.id,
        reference_text="Synthetic supplier transfer",
        idempotency_key=key(),
    )
    assert payment.payment_number.startswith("SPAY-")
    assert payment.supplier_id == supplier.id
    assert payment.supplier_invoice_id == invoice.id
    assert payment.amount_toman == 400
    assert payment.method == "bank_transfer"
    assert payment.cash_account_id == account.id
    txn = FinancialTransaction.objects.get(
        reference_type="supplier_payment", reference_id=payment.pk
    )
    assert txn.direction == TransactionDirection.OUT
    assert txn.category == TransactionCategory.SUPPLIER_PAYMENT
    assert txn.amount_toman == 400
    assert txn.cash_account_id == account.id
    assert txn.description == f"Supplier payment {payment.payment_number}"
    payable.refresh_from_db()
    assert payable.paid_amount_toman == 400
    assert payable.outstanding_amount_toman == 600
    assert payable.status == "partial"
    assert AuditLog.objects.filter(
        action="purchasing.supplier_payment.recorded", entity_id=payment.pk
    ).exists()
    assert AuditLog.objects.filter(
        action="finance.supplier_payable.updated", entity_id=payable.pk
    ).exists()

    with pytest.raises(PurchasingConflict):
        purchasing_services.record_supplier_payment(
            actor=purchasing_actor,
            supplier_invoice_id=invoice.id,
            amount_toman=601,
            method="cash",
            cash_account_id=account.id,
            idempotency_key=key(),
        )
    final_payment = purchasing_services.record_supplier_payment(
        actor=purchasing_actor,
        supplier_invoice_id=invoice.id,
        amount_toman=600,
        method="cash",
        cash_account_id=account.id,
        idempotency_key=key(),
    )
    assert final_payment.amount_toman == 600
    payable.refresh_from_db()
    assert payable.paid_amount_toman == 1000
    assert payable.outstanding_amount_toman == 0
    assert payable.status == "paid"
    with pytest.raises(PurchasingConflict):
        purchasing_services.record_supplier_payment(
            actor=purchasing_actor,
            supplier_invoice_id=invoice.id,
            amount_toman=1,
            method="cash",
            cash_account_id=account.id,
            idempotency_key=key(),
        )
    assert SupplierPayment.objects.filter(supplier_invoice=invoice).count() == 2
    assert (
        FinancialTransaction.objects.filter(
            reference_type="supplier_payment"
        ).count()
        == 2
    )
    assert (
        services.cash_account_balance(
            actor=finance_actor, cash_account_id=account.id
        )["total_out_toman"]
        == 1000
    )
