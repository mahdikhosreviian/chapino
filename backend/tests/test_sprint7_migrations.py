"""PostgreSQL migration and trigger integrity tests for Sprint 7.

Verifies migration apply/rollback/reapply for Purchasing, Finance and Delivery,
presence of all 30 integrity triggers and the database backstop for immutable
snapshots, append-only records, controlled lifecycles, cross-domain linkage and
idempotency records.
"""

from __future__ import annotations

from contextlib import contextmanager
from decimal import Decimal

import pytest
from django.db import IntegrityError, ProgrammingError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.delivery import services as delivery_services
from apps.delivery.constants import DeliveryMethod, ShipmentStatus
from apps.delivery.models import (
    Delivery,
    DeliveryAddressSnapshot,
    DeliveryConfirmation,
    DeliveryIdempotencyRecord,
    Shipment,
    ShipmentItem,
    ShippingProvider,
    ShippingRate,
)
from apps.finance import services as finance_services
from apps.finance.errors import FinanceConflict
from apps.finance.models import (
    CashAccount,
    CreditLedger,
    CustomerReceivable,
    Expense,
    FinanceIdempotencyRecord,
    FinancialTransaction,
    Invoice,
    InvoiceItem,
    Payment,
    PaymentAllocation,
    Refund,
    SupplierPayable,
)
from apps.inventory import services as inventory_services
from apps.orders.models import OrderStatusHistory
from apps.purchasing import services as purchasing_services
from apps.purchasing.models import (
    GoodsReceipt,
    PurchasingIdempotencyRecord,
    PurchaseOrder,
    PurchaseOrderItem,
    Supplier,
    SupplierInvoice,
    SupplierPayment,
)
from tests.sprint6_helpers import all_inventory_staff, make_inventory_setup
from tests.sprint7_helpers import (
    all_delivery_staff,
    all_finance_staff,
    all_purchasing_staff,
    key,
    make_cash_account,
    make_customer_order,
    make_delivery_ready_order,
    make_delivery_staff,
    make_shipping_provider,
    make_shipping_rate,
    make_supplier,
    make_supplier_invoice_and_payable,
)

PURCHASING_LEAF = ("purchasing", "0002_purchasing_triggers")
FINANCE_LEAF = ("finance", "0002_finance_triggers")
DELIVERY_LEAF = ("delivery", "0002_delivery_triggers")

PURCHASING_TRIGGERS = (
    "purchasing_supplier_guard_trg",
    "purchasing_contact_guard_trg",
    "purchasing_product_guard_trg",
    "purchasing_inquiry_guard_trg",
    "purchasing_purchase_order_guard_trg",
    "purchasing_purchase_order_item_guard_trg",
    "purchasing_goods_receipt_guard_trg",
    "purchasing_supplier_invoice_guard_trg",
    "purchasing_supplier_payment_guard_trg",
    "purchasing_idempotency_guard_trg",
)

FINANCE_TRIGGERS = (
    "finance_cash_account_guard_trg",
    "finance_transaction_guard_trg",
    "finance_payment_guard_trg",
    "finance_payment_allocation_guard_trg",
    "finance_refund_guard_trg",
    "finance_invoice_guard_trg",
    "finance_invoice_item_guard_trg",
    "finance_receivable_guard_trg",
    "finance_expense_guard_trg",
    "finance_credit_ledger_guard_trg",
    "finance_supplier_payable_guard_trg",
    "finance_idempotency_guard_trg",
)

DELIVERY_TRIGGERS = (
    "delivery_provider_guard_trg",
    "delivery_rate_guard_trg",
    "delivery_shipment_guard_trg",
    "delivery_shipment_item_guard_trg",
    "delivery_address_snapshot_guard_trg",
    "delivery_record_guard_trg",
    "delivery_confirmation_guard_trg",
    "delivery_idempotency_guard_trg",
)

PURCHASING_TABLES = (
    "purchasing_supplier",
    "purchasing_suppliercontact",
    "purchasing_supplierproduct",
    "purchasing_supplierpriceinquiry",
    "purchasing_purchaseorder",
    "purchasing_purchaseorderitem",
    "purchasing_goodsreceipt",
    "purchasing_supplierinvoice",
    "purchasing_supplierpayment",
    "purchasing_purchasingidempotencyrecord",
)

FINANCE_TABLES = (
    "finance_cashaccount",
    "finance_financialtransaction",
    "finance_payment",
    "finance_paymentallocation",
    "finance_refund",
    "finance_invoice",
    "finance_invoiceitem",
    "finance_customerreceivable",
    "finance_expense",
    "finance_creditledger",
    "finance_supplierpayable",
    "finance_financeidempotencyrecord",
)

DELIVERY_TABLES = (
    "delivery_shippingprovider",
    "delivery_shippingrate",
    "delivery_shipment",
    "delivery_shipmentitem",
    "delivery_deliveryaddresssnapshot",
    "delivery_delivery",
    "delivery_deliveryconfirmation",
    "delivery_deliveryidempotencyrecord",
)


@contextmanager
def _blocked():
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            yield


def _assert_triggers_present(triggers):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT tgname
              FROM pg_trigger
             WHERE NOT tgisinternal
            """
        )
        names = {row[0] for row in cursor.fetchall()}
    for trigger in triggers:
        assert trigger in names, trigger


@pytest.mark.django_db(transaction=True)
def test_sprint7_migrations_apply_rollback_and_reapply_on_postgres():
    executor = MigrationExecutor(connection)
    applied_before = set(executor.loader.applied_migrations)
    executor.migrate(
        [("purchasing", None), ("finance", None), ("delivery", None)]
    )
    executor.loader.build_graph()

    tables = set(connection.introspection.table_names())
    for table in PURCHASING_TABLES + FINANCE_TABLES + DELIVERY_TABLES:
        assert table not in tables, table

    executor = MigrationExecutor(connection)
    executor.migrate(
        [FINANCE_LEAF, PURCHASING_LEAF, DELIVERY_LEAF]
    )
    executor.loader.build_graph()

    tables = set(connection.introspection.table_names())
    for table in PURCHASING_TABLES + FINANCE_TABLES + DELIVERY_TABLES:
        assert table in tables, table
    _assert_triggers_present(PURCHASING_TRIGGERS)
    _assert_triggers_present(FINANCE_TRIGGERS)
    _assert_triggers_present(DELIVERY_TRIGGERS)

    executor = MigrationExecutor(connection)
    applied_after = set(executor.loader.applied_migrations)
    missing_leaves = [
        leaf
        for leaf in executor.loader.graph.leaf_nodes()
        if leaf in applied_before and leaf not in applied_after
    ]
    if missing_leaves:
        executor.migrate(missing_leaves)
        executor.loader.build_graph()


@pytest.mark.django_db
def test_purchasing_triggers_backstop_immutability_receipt_bounds_and_idempotency():
    actor = all_purchasing_staff()
    inventory_actor = all_inventory_staff()
    setup = make_inventory_setup(inventory_actor, receipt=None)
    material = setup["material"]
    location = setup["location"]
    supplier = make_supplier(actor)

    with _blocked():
        Supplier.objects.filter(pk=supplier.pk).update(code="TAMPERED")
    with _blocked():
        Supplier.objects.filter(pk=supplier.pk).delete()

    po = purchasing_services.create_purchase_order(
        actor=actor,
        supplier_id=supplier.id,
        items=[
            {
                "material_id": material.id,
                "description": "Synthetic trigger PO line",
                "quantity": "5.000",
                "unit": material.unit,
                "unit_price_toman": 1000,
            }
        ],
        idempotency_key=key("mig-po"),
    )
    item = po.items.get()
    with _blocked():
        PurchaseOrder.objects.filter(pk=po.pk).update(po_number="PO-TAMPERED")
    with _blocked():
        PurchaseOrder.objects.filter(pk=po.pk).delete()
    with _blocked():
        PurchaseOrderItem.objects.filter(pk=item.pk).update(
            description="Tampered line"
        )
    with _blocked():
        PurchaseOrderItem.objects.filter(pk=item.pk).delete()

    receipt = purchasing_services.create_goods_receipt(
        actor=actor,
        purchase_order_id=po.id,
        item_id=item.id,
        received_quantity="5.000",
        accepted_quantity="5.000",
        location_id=location.id,
        idempotency_key=key("mig-grn"),
    )
    po.refresh_from_db()
    assert po.status == "received"
    with _blocked():
        GoodsReceipt.objects.filter(pk=receipt.pk).update(notes="Tampered")
    with _blocked():
        GoodsReceipt.objects.filter(pk=receipt.pk).delete()
    with _blocked():
        GoodsReceipt.objects.create(
            receipt_number="GRN-TAMPERED",
            purchase_order=po,
            item=item,
            received_quantity=Decimal("1.000"),
            accepted_quantity=Decimal("1.000"),
            location=location,
            received_by=actor,
            received_at=timezone.now(),
        )

    supplier_invoice = purchasing_services.create_supplier_invoice(
        actor=actor,
        supplier_id=supplier.id,
        purchase_order_id=po.id,
        supplier_invoice_number="SINV-MIG-TRIGGER",
        amount_toman=5000,
        issue_date=timezone.localdate(),
        idempotency_key=key("mig-sinv"),
    )
    with _blocked():
        SupplierInvoice.objects.filter(pk=supplier_invoice.pk).update(
            amount_toman=1
        )
    with _blocked():
        SupplierInvoice.objects.filter(pk=supplier_invoice.pk).delete()

    finance_actor = all_finance_staff()
    account = make_cash_account(finance_actor)
    supplier_payment = purchasing_services.record_supplier_payment(
        actor=actor,
        supplier_invoice_id=supplier_invoice.id,
        amount_toman=1000,
        method="cash",
        cash_account_id=account.id,
        idempotency_key=key("mig-spay"),
    )
    with _blocked():
        SupplierPayment.objects.filter(pk=supplier_payment.pk).update(
            amount_toman=1
        )
    with _blocked():
        SupplierPayment.objects.filter(pk=supplier_payment.pk).delete()

    record = PurchasingIdempotencyRecord.objects.filter(actor=actor).first()
    assert record is not None
    with _blocked():
        PurchasingIdempotencyRecord.objects.filter(pk=record.pk).update(
            request_hash="0" * 64
        )
    with _blocked():
        PurchasingIdempotencyRecord.objects.filter(pk=record.pk).delete()

    assert inventory_services.get_physical_stock(
        actor=inventory_actor, material_id=material.id, location_id=location.id
    ) == Decimal("5.000")


@pytest.mark.django_db
def test_finance_triggers_backstop_ledger_allocations_refunds_payables_and_idempotency():
    actor = all_finance_staff()
    customer, order = make_customer_order()
    account = make_cash_account(actor)

    with _blocked():
        CashAccount.objects.filter(pk=account.pk).update(code="TAMPERED")
    with _blocked():
        CashAccount.objects.filter(pk=account.pk).delete()

    grand_total = order.grand_total_toman
    payment = finance_services.record_manual_payment(
        actor=actor,
        customer_id=customer.id,
        amount_toman=grand_total,
        method="cash",
        cash_account_id=account.id,
        idempotency_key=key("mig-pay"),
    )
    txn = FinancialTransaction.objects.get(
        reference_type="payment", reference_id=payment.pk
    )
    with _blocked():
        FinancialTransaction.objects.filter(pk=txn.pk).update(amount_toman=1)
    with _blocked():
        FinancialTransaction.objects.filter(pk=txn.pk).delete()
    with _blocked():
        FinancialTransaction.objects.create(
            txn_number="TXN-TAMPERED",
            cash_account=account,
            direction="in",
            category="customer_payment",
            amount_toman=1,
            occurred_at=timezone.now(),
            reference_type="payment",
            reference_id=payment.pk,
            description="Tampered ledger row",
            created_by=actor,
        )
    with _blocked():
        Payment.objects.filter(pk=payment.pk).update(amount_toman=1)
    with _blocked():
        Payment.objects.filter(pk=payment.pk).update(status="failed")
    with _blocked():
        Payment.objects.filter(pk=payment.pk).delete()

    invoice = finance_services.create_invoice(
        actor=actor, order_id=order.id, idempotency_key=key("mig-invoice")
    )
    invoice_item = invoice.items.first()
    receivable = CustomerReceivable.objects.get(order=order)
    with _blocked():
        Invoice.objects.filter(pk=invoice.pk).update(grand_total_toman=1)
    with _blocked():
        Invoice.objects.filter(pk=invoice.pk).delete()
    with _blocked():
        InvoiceItem.objects.filter(pk=invoice_item.pk).update(
            line_total_toman=1
        )
    with _blocked():
        InvoiceItem.objects.filter(pk=invoice_item.pk).delete()
    with _blocked():
        CustomerReceivable.objects.filter(pk=receivable.pk).update(
            paid_amount_toman=1
        )
    with _blocked():
        CustomerReceivable.objects.filter(pk=receivable.pk).delete()

    allocation = finance_services.allocate_payment(
        actor=actor,
        payment_id=payment.id,
        order_id=order.id,
        amount_toman=grand_total,
        idempotency_key=key("mig-alloc"),
    )
    with _blocked():
        PaymentAllocation.objects.filter(pk=allocation.pk).update(
            amount_toman=1
        )
    with _blocked():
        PaymentAllocation.objects.filter(pk=allocation.pk).delete()
    with _blocked():
        CustomerReceivable.objects.filter(pk=receivable.pk).update(
            paid_amount_toman=0, outstanding_amount_toman=grand_total
        )

    refund_account = make_cash_account(actor)
    refund = finance_services.create_refund(
        actor=actor,
        payment_id=payment.id,
        amount_toman=100,
        method="cash",
        cash_account_id=refund_account.id,
        reason="Synthetic trigger refund",
        idempotency_key=key("mig-refund"),
    )
    with _blocked():
        Refund.objects.filter(pk=refund.pk).update(amount_toman=1)
    with _blocked():
        Refund.objects.filter(pk=refund.pk).delete()

    expense = finance_services.create_expense(
        actor=actor,
        cash_account_id=refund_account.id,
        category="rent",
        description="Synthetic trigger expense",
        amount_toman=50,
        idempotency_key=key("mig-expense"),
    )
    with _blocked():
        Expense.objects.filter(pk=expense.pk).update(amount_toman=1)
    with _blocked():
        Expense.objects.filter(pk=expense.pk).delete()

    credit = finance_services.create_credit_entry(
        actor=actor,
        customer_id=customer.id,
        direction="credit",
        amount_toman=100,
        reason="Synthetic trigger credit",
        idempotency_key=key("mig-credit"),
    )
    with _blocked():
        CreditLedger.objects.filter(pk=credit.pk).update(amount_toman=1)
    with _blocked():
        CreditLedger.objects.filter(pk=credit.pk).delete()

    _supplier_invoice, _supplier, _po = make_supplier_invoice_and_payable(
        amount_toman=900
    )
    payable = SupplierPayable.objects.get(
        supplier_invoice_id=_supplier_invoice.id
    )
    with _blocked():
        SupplierPayable.objects.filter(pk=payable.pk).update(paid_amount_toman=1)
    with _blocked():
        SupplierPayable.objects.filter(pk=payable.pk).delete()

    record = FinanceIdempotencyRecord.objects.filter(actor=actor).first()
    assert record is not None
    with _blocked():
        FinanceIdempotencyRecord.objects.filter(pk=record.pk).update(
            request_hash="0" * 64
        )
    with _blocked():
        FinanceIdempotencyRecord.objects.filter(pk=record.pk).delete()

    with pytest.raises(FinanceConflict):
        finance_services.allocate_payment(
            actor=actor,
            payment_id=payment.id,
            order_id=order.id,
            amount_toman=1,
            idempotency_key=key("mig-overalloc"),
        )


@pytest.mark.django_db
def test_delivery_triggers_backstop_snapshots_lifecycle_and_idempotency():
    actor = all_delivery_staff()
    executor = make_delivery_staff("execute_delivery", "confirm_delivery")
    provider = make_shipping_provider(actor)
    rate = make_shipping_rate(actor, provider, price_toman=6000)

    with _blocked():
        ShippingProvider.objects.filter(pk=provider.pk).update(code="TAMPERED")
    with _blocked():
        ShippingProvider.objects.filter(pk=provider.pk).delete()
    with _blocked():
        ShippingRate.objects.filter(pk=rate.pk).update(code="TAMPERED")
    with _blocked():
        ShippingRate.objects.filter(pk=rate.pk).delete()

    ready = make_delivery_ready_order()
    order = ready["order"]
    order_status = order.status
    order_history = OrderStatusHistory.objects.filter(order=order).count()
    shipment = delivery_services.create_shipment(
        actor=actor,
        order_id=order.id,
        delivery_method=DeliveryMethod.COURIER,
        provider_id=provider.id,
        rate_id=rate.id,
        tracking_code="TRIGGER-TRACK",
        idempotency_key=key("mig-shipment"),
    )
    with _blocked():
        Shipment.objects.filter(pk=shipment.pk).update(shipping_cost_toman=1)
    with _blocked():
        Shipment.objects.filter(pk=shipment.pk).update(notes="Tampered notes")
    with _blocked():
        Shipment.objects.filter(pk=shipment.pk).delete()
    shipment_item = shipment.items.first()
    with _blocked():
        ShipmentItem.objects.filter(pk=shipment_item.pk).update(
            description="Tampered item"
        )
    with _blocked():
        ShipmentItem.objects.filter(pk=shipment_item.pk).delete()
    address_snapshot = DeliveryAddressSnapshot.objects.get(shipment=shipment)
    with _blocked():
        DeliveryAddressSnapshot.objects.filter(pk=address_snapshot.pk).update(
            city="Tampered City"
        )
    with _blocked():
        DeliveryAddressSnapshot.objects.filter(pk=address_snapshot.pk).delete()
    with _blocked():
        Shipment.objects.filter(pk=shipment.pk).update(
            status=ShipmentStatus.DISPATCHED,
            dispatched_at=timezone.now(),
        )

    delivery_services.dispatch_shipment(
        actor=executor,
        shipment_id=shipment.id,
        responsible_person_name="Synthetic Trigger Courier",
        idempotency_key=key("mig-dispatch"),
    )
    delivery_record = Delivery.objects.get(shipment=shipment)
    with _blocked():
        Delivery.objects.filter(pk=delivery_record.pk).update(
            responsible_person_name="Tampered Person"
        )
    with _blocked():
        Delivery.objects.filter(pk=delivery_record.pk).delete()

    confirmed_shipment = delivery_services.confirm_shipment_delivery(
        actor=executor,
        shipment_id=shipment.id,
        recipient_name="Synthetic Trigger Recipient",
        signature_recorded=True,
        proof_note="Synthetic trigger proof",
        idempotency_key=key("mig-confirm"),
    )
    assert confirmed_shipment.status == ShipmentStatus.DELIVERED
    delivery_record.refresh_from_db()
    confirmation = DeliveryConfirmation.objects.get(delivery=delivery_record)
    with _blocked():
        DeliveryConfirmation.objects.filter(pk=confirmation.pk).update(
            recipient_name="Tampered Recipient"
        )
    with _blocked():
        DeliveryConfirmation.objects.filter(pk=confirmation.pk).delete()

    shipment.refresh_from_db()
    assert shipment.status == ShipmentStatus.DELIVERED
    with _blocked():
        Shipment.objects.filter(pk=shipment.pk).update(
            status=ShipmentStatus.PLANNED, delivered_at=None
        )

    record = DeliveryIdempotencyRecord.objects.filter(actor=actor).first()
    assert record is not None
    with _blocked():
        DeliveryIdempotencyRecord.objects.filter(pk=record.pk).update(
            request_hash="0" * 64
        )
    with _blocked():
        DeliveryIdempotencyRecord.objects.filter(pk=record.pk).delete()

    order.refresh_from_db()
    assert order.status == order_status
    assert OrderStatusHistory.objects.filter(order=order).count() == order_history
