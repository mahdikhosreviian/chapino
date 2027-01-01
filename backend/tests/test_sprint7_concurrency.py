"""Real PostgreSQL concurrency tests for Sprint 7 Purchasing, Finance and Delivery.

Each worker opens an independent connection, waits on a barrier so operations
genuinely overlap and commits independently. Advisory locks, row locks, unique
constraints and triggers arbitrate conflicts.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from django.db import connections
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.finance import services as finance_services
from apps.finance.errors import FinanceConflict
from apps.finance.models import (
    FinanceIdempotencyRecord,
    FinancialTransaction,
    Payment,
    PaymentAllocation,
    SupplierPayable,
)
from apps.inventory import services as inventory_services
from apps.inventory.models import StockMovement
from apps.orders.models import OrderStatusHistory
from apps.purchasing import services as purchasing_services
from apps.purchasing.errors import PurchasingConflict
from apps.purchasing.models import (
    GoodsReceipt,
    PurchasingIdempotencyRecord,
    SupplierPayment,
)
from tests.sprint6_helpers import make_inventory_setup
from tests.sprint7_gateway import SyntheticPaymentGateway
from tests.sprint7_helpers import (
    all_finance_staff,
    all_inventory_staff,
    all_purchasing_staff,
    key,
    make_cash_account,
    make_customer_order,
    make_order_customer,
    make_po,
    make_supplier,
)

pytestmark = pytest.mark.django_db(transaction=True)

BARRIER_TIMEOUT = 20
SYNTHETIC_GATEWAY_PATH = "tests.sprint7_gateway.SyntheticPaymentGateway"


@pytest.fixture(autouse=True)
def _reset_gateway_double():
    SyntheticPaymentGateway.reset()
    yield
    SyntheticPaymentGateway.reset()


def _run_in_thread(barrier, callable_):
    def runner():
        try:
            barrier.wait(timeout=BARRIER_TIMEOUT)
            return callable_()
        except Exception as exc:  # returned to main thread for assertions
            return exc
        finally:
            connections.close_all()

    return runner


def _execute_pair(first, second):
    barrier = threading.Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_run_in_thread(barrier, first)),
            executor.submit(_run_in_thread(barrier, second)),
        ]
        return [future.result(timeout=90) for future in futures]


def _split_results(results):
    successes = [
        result for result in results if not isinstance(result, Exception)
    ]
    failures = [result for result in results if isinstance(result, Exception)]
    return successes, failures


def _confirmed_callback(payment):
    return {
        "verified": True,
        "provider": payment.provider,
        "provider_transaction_id": payment.provider_transaction_id,
        "payment_number": payment.payment_number,
        "status": "confirmed",
        "amount_toman": payment.amount_toman,
        "currency": "TOM",
        "note": "Synthetic verified concurrent callback",
    }


def test_concurrent_goods_receipts_cannot_exceed_ordered_quantity():
    actor_one = all_purchasing_staff()
    actor_two = all_purchasing_staff()
    inventory_actor = all_inventory_staff()
    setup = make_inventory_setup(inventory_actor, receipt=None)
    material = setup["material"]
    location = setup["location"]
    supplier = make_supplier(actor_one)
    po = purchasing_services.create_purchase_order(
        actor=actor_one,
        supplier_id=supplier.id,
        items=[
            {
                "material_id": material.id,
                "description": "Synthetic race receipt line",
                "quantity": "5.000",
                "unit": material.unit,
                "unit_price_toman": 1000,
            }
        ],
        idempotency_key=key("race-po"),
    )
    item = po.items.get()

    results = _execute_pair(
        lambda: purchasing_services.create_goods_receipt(
            actor=actor_one,
            purchase_order_id=po.id,
            item_id=item.id,
            received_quantity="3.000",
            accepted_quantity="3.000",
            location_id=location.id,
            idempotency_key="race-goods-receipt-01",
            request_id="req-race-goods-receipt",
        ),
        lambda: purchasing_services.create_goods_receipt(
            actor=actor_two,
            purchase_order_id=po.id,
            item_id=item.id,
            received_quantity="3.000",
            accepted_quantity="3.000",
            location_id=location.id,
            idempotency_key="race-goods-receipt-02",
            request_id="req-race-goods-receipt",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], PurchasingConflict), failures
    receipt = GoodsReceipt.objects.get(purchase_order=po)
    assert receipt.accepted_quantity == Decimal("3.000")
    assert GoodsReceipt.objects.filter(purchase_order=po).count() == 1
    assert StockMovement.objects.filter(material=material, location=location).count() == 1
    movement = StockMovement.objects.get(material=material, location=location)
    assert movement.quantity_delta == Decimal("3.000")
    assert movement.balance_after == Decimal("3.000")
    assert movement.reference_type == "purchase_receipt"
    assert str(movement.reference_id) == str(receipt.id)
    assert inventory_services.get_physical_stock(
        actor=inventory_actor,
        material_id=material.id,
        location_id=location.id,
    ) == Decimal("3.000")
    po.refresh_from_db()
    assert po.status == "partially_received"
    assert (
        AuditLog.objects.filter(
            action="purchasing.goods_receipt.created",
            entity_id=str(receipt.pk),
        ).count()
        == 1
    )
    assert (
        PurchasingIdempotencyRecord.objects.filter(
            operation="purchasing.goods_receipt.create"
        ).count()
        == 1
    )


def test_concurrent_payment_allocations_cannot_over_allocate():
    actor_one = all_finance_staff()
    actor_two = all_finance_staff()
    customer, order = make_customer_order()
    account = make_cash_account(actor_one)
    initial_status = order.status
    initial_history = OrderStatusHistory.objects.filter(order=order).count()
    payment = finance_services.record_manual_payment(
        actor=actor_one,
        customer_id=customer.id,
        amount_toman=order.grand_total_toman,
        method="cash",
        cash_account_id=account.id,
        idempotency_key=key("race-payment"),
    )
    amount = order.grand_total_toman

    results = _execute_pair(
        lambda: finance_services.allocate_payment(
            actor=actor_one,
            payment_id=payment.id,
            order_id=order.id,
            amount_toman=amount,
            idempotency_key="race-allocation-01",
            request_id="req-race-allocation",
        ),
        lambda: finance_services.allocate_payment(
            actor=actor_two,
            payment_id=payment.id,
            order_id=order.id,
            amount_toman=amount,
            idempotency_key="race-allocation-02",
            request_id="req-race-allocation",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], FinanceConflict), failures
    assert PaymentAllocation.objects.filter(payment=payment).count() == 1
    allocation = PaymentAllocation.objects.get(payment=payment)
    assert allocation.amount_toman == amount
    assert PaymentAllocation.objects.filter(order=order).count() == 1
    order.refresh_from_db()
    assert order.status == initial_status
    assert OrderStatusHistory.objects.filter(order=order).count() == initial_history
    assert (
        AuditLog.objects.filter(
            action="finance.payment_allocated", entity_id=str(allocation.pk)
        ).count()
        == 1
    )
    assert (
        FinanceIdempotencyRecord.objects.filter(
            operation="finance.payment.allocate"
        ).count()
        == 1
    )


def test_concurrent_supplier_payments_cannot_overpay_payable():
    actor_one = all_purchasing_staff()
    actor_two = all_purchasing_staff()
    finance_actor = all_finance_staff()
    supplier = make_supplier(actor_one)
    po = make_po(actor_one, supplier)
    invoice = purchasing_services.create_supplier_invoice(
        actor=actor_one,
        supplier_id=supplier.id,
        purchase_order_id=po.id,
        supplier_invoice_number="SINV-RACE-1",
        amount_toman=1000,
        issue_date=timezone.localdate(),
        idempotency_key=key("race-sinv"),
    )
    payable = SupplierPayable.objects.get(supplier_invoice_id=invoice.id)
    account = make_cash_account(finance_actor)

    results = _execute_pair(
        lambda: purchasing_services.record_supplier_payment(
            actor=actor_one,
            supplier_invoice_id=invoice.id,
            amount_toman=700,
            method="bank_transfer",
            cash_account_id=account.id,
            idempotency_key="race-supplier-payment-01",
            request_id="req-race-spay",
        ),
        lambda: purchasing_services.record_supplier_payment(
            actor=actor_two,
            supplier_invoice_id=invoice.id,
            amount_toman=700,
            method="bank_transfer",
            cash_account_id=account.id,
            idempotency_key="race-supplier-payment-02",
            request_id="req-race-spay",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], PurchasingConflict), failures
    assert SupplierPayment.objects.filter(supplier=supplier).count() == 1
    payment = SupplierPayment.objects.get(supplier=supplier)
    assert payment.amount_toman == 700
    payable.refresh_from_db()
    assert payable.original_amount_toman == 1000
    assert payable.paid_amount_toman == 700
    assert payable.outstanding_amount_toman == 300
    assert payable.status == "partial"
    assert (
        FinancialTransaction.objects.filter(
            reference_type="supplier_payment", reference_id=payment.id
        ).count()
        == 1
    )
    txn = FinancialTransaction.objects.get(
        reference_type="supplier_payment", reference_id=payment.id
    )
    assert txn.direction == "out"
    assert txn.amount_toman == 700
    balance = finance_services.cash_account_balance(
        actor=finance_actor, cash_account_id=account.id
    )
    assert balance["total_out_toman"] == 700
    assert balance["balance_toman"] == -700
    assert (
        AuditLog.objects.filter(
            action="purchasing.supplier_payment.recorded",
            entity_id=str(payment.pk),
        ).count()
        == 1
    )
    assert (
        AuditLog.objects.filter(
            action="finance.supplier_payable.updated",
            entity_id=str(payable.pk),
        ).count()
        == 1
    )
    assert (
        PurchasingIdempotencyRecord.objects.filter(
            operation="purchasing.supplier_payment.create"
        ).count()
        == 1
    )


def test_concurrent_duplicate_callback_confirms_online_payment_once(settings):
    settings.FINANCE_PAYMENT_GATEWAY = SYNTHETIC_GATEWAY_PATH
    actor = all_finance_staff()
    customer = make_order_customer(with_address=False)
    account = make_cash_account(actor, account_type="online_gateway")
    payment = finance_services.create_online_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=2000,
        cash_account_id=account.id,
        idempotency_key=key("race-online"),
    )
    assert payment.status == "pending"
    SyntheticPaymentGateway.configure(
        verify_callback_result=_confirmed_callback(payment)
    )

    def callback():
        return finance_services.handle_online_payment_callback(
            payload={"payment_number": payment.payment_number},
            headers={"X-Synthetic-Signature": "valid"},
        )

    results = _execute_pair(callback, callback)
    successes, failures = _split_results(results)
    assert not failures, results
    assert len(successes) == 2
    assert successes[0].pk == successes[1].pk
    payment.refresh_from_db()
    assert payment.status == "confirmed"
    assert payment.paid_at is not None
    assert payment.confirmed_at is not None
    assert FinancialTransaction.objects.filter(
        reference_type="payment", reference_id=payment.pk
    ).count() == 1
    txn = FinancialTransaction.objects.get(
        reference_type="payment", reference_id=payment.pk
    )
    assert txn.direction == "in"
    assert txn.category == "customer_payment"
    assert txn.amount_toman == 2000
    assert (
        AuditLog.objects.filter(
            action="finance.payment.confirmed", entity_id=str(payment.pk)
        ).count()
        == 1
    )
    assert Payment.objects.filter(pk=payment.pk, status="confirmed").count() == 1


def test_concurrent_duplicate_idempotent_goods_receipt_returns_one_result():
    actor = all_purchasing_staff()
    inventory_actor = all_inventory_staff()
    setup = make_inventory_setup(inventory_actor, receipt=None)
    material = setup["material"]
    location = setup["location"]
    supplier = make_supplier(actor)
    po = purchasing_services.create_purchase_order(
        actor=actor,
        supplier_id=supplier.id,
        items=[
            {
                "material_id": material.id,
                "description": "Synthetic idempotent receipt line",
                "quantity": "10.000",
                "unit": material.unit,
                "unit_price_toman": 1000,
            }
        ],
        idempotency_key=key("race-idem-po"),
    )
    item = po.items.get()

    def receive():
        return purchasing_services.create_goods_receipt(
            actor=actor,
            purchase_order_id=po.id,
            item_id=item.id,
            received_quantity="2.000",
            accepted_quantity="2.000",
            location_id=location.id,
            idempotency_key="race-goods-receipt-same-key-01",
            request_id="req-race-idem-receipt",
        )

    results = _execute_pair(receive, receive)
    successes, failures = _split_results(results)
    assert not failures, results
    assert len(successes) == 2
    assert successes[0].pk == successes[1].pk
    assert GoodsReceipt.objects.filter(purchase_order=po).count() == 1
    receipt = GoodsReceipt.objects.get(purchase_order=po)
    assert receipt.received_quantity == Decimal("2.000")
    assert receipt.accepted_quantity == Decimal("2.000")
    assert StockMovement.objects.filter(material=material, location=location).count() == 1
    movement = StockMovement.objects.get(material=material, location=location)
    assert movement.quantity_delta == Decimal("2.000")
    assert movement.balance_after == Decimal("2.000")
    po.refresh_from_db()
    assert po.status == "partially_received"
    assert (
        PurchasingIdempotencyRecord.objects.filter(
            operation="purchasing.goods_receipt.create",
            idempotency_key="race-goods-receipt-same-key-01",
        ).count()
        == 1
    )
    assert (
        AuditLog.objects.filter(
            action="purchasing.goods_receipt.created",
            entity_id=str(receipt.pk),
        ).count()
        == 1
    )


def test_concurrent_duplicate_idempotent_manual_payment_returns_one_result():
    actor = all_finance_staff()
    customer = make_order_customer(with_address=False)
    account = make_cash_account(actor)

    def pay():
        return finance_services.record_manual_payment(
            actor=actor,
            customer_id=customer.id,
            amount_toman=500,
            method="cash",
            cash_account_id=account.id,
            idempotency_key="race-manual-payment-same-key-01",
            request_id="req-race-idem-payment",
        )

    results = _execute_pair(pay, pay)
    successes, failures = _split_results(results)
    assert not failures, results
    assert len(successes) == 2
    assert successes[0].pk == successes[1].pk
    assert Payment.objects.filter(customer=customer).count() == 1
    payment = Payment.objects.get(customer=customer)
    assert payment.amount_toman == 500
    assert payment.status == "confirmed"
    assert FinancialTransaction.objects.filter(
        reference_type="payment", reference_id=payment.pk
    ).count() == 1
    txn = FinancialTransaction.objects.get(
        reference_type="payment", reference_id=payment.pk
    )
    assert txn.amount_toman == 500
    assert (
        FinanceIdempotencyRecord.objects.filter(
            operation="finance.payment.manual",
            idempotency_key="race-manual-payment-same-key-01",
        ).count()
        == 1
    )
    assert (
        AuditLog.objects.filter(
            action="finance.payment.confirmed", entity_id=str(payment.pk)
        ).count()
        == 1
    )
    balance = finance_services.cash_account_balance(
        actor=actor, cash_account_id=account.id
    )
    assert balance["total_in_toman"] == 500
    assert balance["balance_toman"] == 500
