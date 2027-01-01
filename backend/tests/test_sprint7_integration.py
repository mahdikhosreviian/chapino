"""Cross-domain integration tests for Sprint 7 on PostgreSQL.

Exercises real API flows across Prepress, Production, Finance, Delivery and
Purchasing: a production-complete order is invoiced, paid and allocated,
shipped and confirmed, refunded and expensed; supplier purchase order receipt
posts inventory and supplier invoice/payment updates the payable and ledger.
Order status is never mutated by Finance, Delivery or Purchasing.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.delivery.constants import (
    DeliveryMethod,
    ShipmentStatus,
    ShippingProviderType,
)
from apps.delivery.models import (
    Delivery,
    DeliveryAddressSnapshot,
    DeliveryConfirmation,
    Shipment,
)
from apps.finance.models import (
    CashAccount,
    CustomerReceivable,
    Expense,
    FinancialTransaction,
    Invoice,
    Payment,
    PaymentAllocation,
    Refund,
    SupplierPayable,
)
from apps.inventory import services as inventory_services
from apps.inventory.models import StockMovement
from apps.orders.constants import OrderStatus
from apps.orders.models import OrderStatusHistory
from apps.purchasing.models import (
    GoodsReceipt,
    PurchaseOrder,
    SupplierInvoice,
    SupplierPayment,
)
from tests.catalog_helpers import unique_suffix
from tests.sprint6_helpers import all_inventory_staff, make_inventory_setup
from tests.sprint7_helpers import (
    all_delivery_staff,
    all_finance_staff,
    all_purchasing_staff,
    api_client_for,
    key,
    make_cash_account,
    make_customer_order,
    make_delivery_ready_order,
    make_delivery_staff,
    make_shipping_provider,
    make_shipping_rate,
)

pytestmark = pytest.mark.django_db

PURCHASING = "/api/v1/purchasing/admin"
FINANCE = "/api/v1/finance/admin"
DELIVERY = "/api/v1/delivery/admin"


def test_production_ready_order_invoice_payment_delivery_refund_and_expense_flow_via_api():
    ready = make_delivery_ready_order(discount_amount_toman=200)
    customer = ready["customer"]
    order = ready["order"]
    initial_status = order.status
    initial_history = OrderStatusHistory.objects.filter(order=order).count()
    assert initial_status == OrderStatus.AWAITING_PAYMENT

    finance_actor = all_finance_staff()
    finance_client = api_client_for(finance_actor)
    delivery_actor = all_delivery_staff()
    delivery_client = api_client_for(delivery_actor)
    executor = make_delivery_staff("execute_delivery", "confirm_delivery")
    executor_client = api_client_for(executor)

    cash_account = make_cash_account(finance_actor, code=f"CASH-{unique_suffix()[:10]}")

    # 1. Invoice snapshots the order revision and opens the receivable.
    invoice_response = finance_client.post(
        f"{FINANCE}/invoices/",
        {"order": str(order.id), "request_id": "req-int-invoice"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-invoice"),
    )
    assert invoice_response.status_code == 201, invoice_response.content
    invoice_id = invoice_response.json()["id"]
    invoice = Invoice.objects.get(pk=invoice_id)
    assert invoice.invoice_number.startswith("INV-")
    assert invoice.order_id == order.id
    assert invoice.customer_id == customer.id
    assert invoice.currency == "TOM"
    assert invoice.subtotal_toman == order.subtotal_toman
    assert invoice.adjustments_total_toman == order.adjustments_total_toman
    assert invoice.grand_total_toman == order.grand_total_toman
    assert invoice.grand_total_toman == invoice.subtotal_toman + invoice.adjustments_total_toman
    assert invoice.items.count() == 1
    assert sum(
        item.line_total_toman for item in invoice.items.all()
    ) == invoice.grand_total_toman
    receivable = CustomerReceivable.objects.get(invoice=invoice)
    assert receivable.order_id == order.id
    assert receivable.original_amount_toman == order.grand_total_toman
    assert receivable.paid_amount_toman == 0
    assert receivable.outstanding_amount_toman == order.grand_total_toman
    assert receivable.status == "open"
    assert AuditLog.objects.filter(
        action="finance.invoice.issued", entity_id=str(invoice.pk)
    ).exists()

    # 2. Staff-recorded payment posts inbound ledger and allocation settles the receivable.
    grand_total = order.grand_total_toman
    payment_response = finance_client.post(
        f"{FINANCE}/payments/",
        {
            "customer": str(customer.id),
            "amount_toman": grand_total,
            "method": "cash",
            "cash_account": str(cash_account.id),
            "reference_text": "Synthetic integration receipt",
            "request_id": "req-int-payment",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-payment"),
    )
    assert payment_response.status_code == 201, payment_response.content
    payment_body = payment_response.json()
    payment_id = payment_body["id"]
    assert payment_body["status"] == "confirmed"
    assert payment_body["payment_number"].startswith("PAY-")
    assert payment_body["amount_toman"] == grand_total
    payment = Payment.objects.get(pk=payment_id)
    inbound = FinancialTransaction.objects.get(
        reference_type="payment", reference_id=payment.pk
    )
    assert inbound.direction == "in"
    assert inbound.category == "customer_payment"
    assert inbound.amount_toman == grand_total

    allocation_response = finance_client.post(
        f"{FINANCE}/payments/{payment_id}/allocations/",
        {
            "order": str(order.id),
            "amount_toman": grand_total,
            "notes": "Synthetic integration allocation",
            "request_id": "req-int-allocation",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-allocation"),
    )
    assert allocation_response.status_code == 201, allocation_response.content
    allocation = PaymentAllocation.objects.get(pk=allocation_response.json()["id"])
    assert allocation.payment_id == payment.id
    assert allocation.order_id == order.id
    assert allocation.amount_toman == grand_total
    receivable.refresh_from_db()
    assert receivable.paid_amount_toman == grand_total
    assert receivable.outstanding_amount_toman == 0
    assert receivable.status == "settled"

    # 3. Courier shipment snapshots the order address and approved rate.
    provider = make_shipping_provider(
        delivery_actor, provider_type=ShippingProviderType.COURIER
    )
    rate = make_shipping_rate(delivery_actor, provider, price_toman=7000)
    shipment_response = delivery_client.post(
        f"{DELIVERY}/shipments/",
        {
            "order": str(order.id),
            "delivery_method": DeliveryMethod.COURIER,
            "provider": str(provider.id),
            "rate": str(rate.id),
            "tracking_code": "INT-TRACK-001",
            "notes": "Synthetic integration shipment",
            "request_id": "req-int-shipment",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-shipment"),
    )
    assert shipment_response.status_code == 201, shipment_response.content
    shipment_body = shipment_response.json()
    shipment_id = shipment_body["id"]
    assert shipment_body["status"] == ShipmentStatus.PLANNED
    assert shipment_body["shipping_cost_toman"] == 7000
    assert shipment_body["currency"] == "TOM"
    shipment = Shipment.objects.get(pk=shipment_id)
    snapshot = DeliveryAddressSnapshot.objects.get(shipment=shipment)
    assert snapshot.receiver_name
    assert snapshot.city
    assert snapshot.address_line
    assert shipment.items.count() == 1

    # 4. Dispatch requires completed production, then in-transit and confirmed delivery.
    dispatch_response = executor_client.post(
        f"{DELIVERY}/shipments/{shipment_id}/dispatch/",
        {
            "responsible_person_name": "Synthetic Courier Responsible Person",
            "tracking_code": "INT-TRACK-002",
            "notes": "Synthetic dispatch",
            "request_id": "req-int-dispatch",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-dispatch"),
    )
    assert dispatch_response.status_code == 200, dispatch_response.content
    assert dispatch_response.json()["status"] == ShipmentStatus.DISPATCHED
    assert dispatch_response.json()["dispatched_at"] is not None
    delivery_record = Delivery.objects.get(shipment=shipment)
    assert delivery_record.responsible_person_name == "Synthetic Courier Responsible Person"
    assert delivery_record.tracking_code == "INT-TRACK-002"
    assert delivery_record.dispatched_by_id == executor.id

    transit_response = executor_client.post(
        f"{DELIVERY}/shipments/{shipment_id}/in-transit/",
        {"tracking_code": "INT-TRACK-003", "request_id": "req-int-transit"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-transit"),
    )
    assert transit_response.status_code == 200, transit_response.content
    assert transit_response.json()["status"] == ShipmentStatus.IN_TRANSIT
    assert transit_response.json()["tracking_code"] == "INT-TRACK-003"
    delivery_record.refresh_from_db()
    assert delivery_record.tracking_code == "INT-TRACK-002"

    confirm_response = executor_client.post(
        f"{DELIVERY}/shipments/{shipment_id}/confirm/",
        {
            "recipient_name": "Synthetic Recipient",
            "signature_recorded": True,
            "proof_note": "Synthetic signed delivery proof",
            "has_discrepancy": False,
            "has_damage": False,
            "request_id": "req-int-confirm",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-confirm"),
    )
    assert confirm_response.status_code == 200, confirm_response.content
    confirm_body = confirm_response.json()
    assert confirm_body["status"] == ShipmentStatus.DELIVERED
    assert confirm_body["delivered_at"] is not None
    confirmation = DeliveryConfirmation.objects.get(delivery=delivery_record)
    assert confirmation.recipient_name == "Synthetic Recipient"
    assert confirmation.signature_recorded is True
    assert confirmation.confirmed_by_id == executor.id
    shipment.refresh_from_db()
    assert shipment.status == ShipmentStatus.DELIVERED
    assert shipment.tracking_code == "INT-TRACK-003"
    assert DeliveryConfirmation.objects.filter(delivery=delivery_record).count() == 1

    # 5. Partial refund and expense post outbound ledger entries without changing order status.
    refund_response = finance_client.post(
        f"{FINANCE}/refunds/",
        {
            "payment": str(payment.id),
            "amount_toman": 500,
            "method": "cash",
            "cash_account": str(cash_account.id),
            "reason": "Synthetic integration partial refund",
            "refunded_at": timezone.now().isoformat(),
            "request_id": "req-int-refund",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-refund"),
    )
    assert refund_response.status_code == 201, refund_response.content
    refund_body = refund_response.json()
    refund = Refund.objects.get(pk=refund_body["id"])
    assert refund.refund_number.startswith("RFN-")
    assert refund.amount_toman == 500
    assert refund.status == "recorded"
    refund_txn = FinancialTransaction.objects.get(
        reference_type="refund", reference_id=refund.pk
    )
    assert refund_txn.direction == "out"
    assert refund_txn.amount_toman == 500

    expense_response = finance_client.post(
        f"{FINANCE}/expenses/",
        {
            "cash_account": str(cash_account.id),
            "category": "rent",
            "description": "Synthetic integration expense",
            "amount_toman": 300,
            "incurred_at": timezone.now().isoformat(),
            "reference_text": "Synthetic expense ref",
            "request_id": "req-int-expense",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-expense"),
    )
    assert expense_response.status_code == 201, expense_response.content
    expense = Expense.objects.get(pk=expense_response.json()["id"])
    assert expense.expense_number.startswith("EXP-")
    expense_txn = FinancialTransaction.objects.get(
        reference_type="expense", reference_id=expense.pk
    )
    assert expense_txn.direction == "out"
    assert expense_txn.amount_toman == 300

    balance_response = finance_client.get(
        f"{FINANCE}/cash-accounts/{cash_account.id}/balance/"
    )
    assert balance_response.status_code == 200, balance_response.content
    balance = balance_response.json()
    assert balance["total_in_toman"] == grand_total
    assert balance["total_out_toman"] == 800
    assert balance["balance_toman"] == grand_total - 800
    assert FinancialTransaction.objects.filter(cash_account=cash_account).count() == 3

    # 6. Order status/history were never mutated by finance or delivery operations.
    order.refresh_from_db()
    assert order.status == initial_status
    assert OrderStatusHistory.objects.filter(order=order).count() == initial_history

    # 7. Audit trail covers the full chain.
    for action, entity_id in (
        ("finance.invoice.issued", invoice.pk),
        ("finance.payment.confirmed", payment.pk),
        ("finance.payment_allocated", allocation.pk),
        ("finance.refund.recorded", refund.pk),
        ("finance.expense.recorded", expense.pk),
        ("delivery.shipment.created", shipment.pk),
        ("delivery.shipment.dispatched", shipment.pk),
        ("delivery.shipment.in_transit", shipment.pk),
        ("delivery.shipment.delivered", shipment.pk),
        ("delivery.confirmation.created", confirmation.pk),
    ):
        assert AuditLog.objects.filter(
            action=action, entity_id=str(entity_id)
        ).exists(), (action, entity_id)


def test_supplier_purchase_receipt_inventory_invoice_payable_and_payment_flow_via_api():
    purchasing_actor = all_purchasing_staff()
    purchasing_client = api_client_for(purchasing_actor)
    finance_actor = all_finance_staff()
    inventory_actor = all_inventory_staff()
    setup = make_inventory_setup(inventory_actor, receipt=None)
    material = setup["material"]
    location = setup["location"]

    _customer, order = make_customer_order()
    order_status = order.status
    order_history = OrderStatusHistory.objects.filter(order=order).count()

    supplier_response = purchasing_client.post(
        f"{PURCHASING}/suppliers/",
        {
            "code": f"SUP-INT-{unique_suffix()[:10]}",
            "name": "Synthetic Integration Supplier",
            "phone": "02100000001",
            "email": "supplier@example.test",
            "request_id": "req-int-supplier",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-supplier"),
    )
    assert supplier_response.status_code == 201, supplier_response.content
    supplier_id = supplier_response.json()["id"]

    po_response = purchasing_client.post(
        f"{PURCHASING}/purchase-orders/",
        {
            "supplier": supplier_id,
            "order": str(order.id),
            "notes": "Synthetic integration PO",
            "items": [
                {
                    "material": str(material.id),
                    "description": "Synthetic integration material line",
                    "quantity": "10.000",
                    "unit": material.unit,
                    "unit_price_toman": 1000,
                }
            ],
            "request_id": "req-int-po",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-po"),
    )
    assert po_response.status_code == 201, po_response.content
    po_body = po_response.json()
    po_id = po_body["id"]
    assert po_body["po_number"].startswith("PO-")
    assert po_body["status"] == "ordered"
    assert po_body["currency"] == "TOM"
    po = PurchaseOrder.objects.get(pk=po_id)
    item = po.items.get()
    assert item.line_total_toman == 10000

    # Partial receipt with accepted < received requires a discrepancy reason.
    first_receipt_response = purchasing_client.post(
        f"{PURCHASING}/goods-receipts/",
        {
            "purchase_order": str(po.id),
            "item": str(item.id),
            "received_quantity": "4.000",
            "accepted_quantity": "3.000",
            "location": str(location.id),
            "discrepancy_reason": "Synthetic one-unit shortage",
            "quality_rating": 4,
            "quality_notes": "Synthetic quality note",
            "notes": "First synthetic receipt",
            "request_id": "req-int-grn-1",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-grn-1"),
    )
    assert first_receipt_response.status_code == 201, first_receipt_response.content
    first_receipt = GoodsReceipt.objects.get(pk=first_receipt_response.json()["id"])
    assert first_receipt.receipt_number.startswith("GRN-")
    assert first_receipt.received_quantity == Decimal("4.000")
    assert first_receipt.accepted_quantity == Decimal("3.000")
    assert first_receipt.stock_movement_id is not None
    po.refresh_from_db()
    assert po.status == "partially_received"
    first_movement = StockMovement.objects.get(pk=first_receipt.stock_movement_id)
    assert first_movement.reference_type == "purchase_receipt"
    assert str(first_movement.reference_id) == str(first_receipt.id)
    assert first_movement.quantity_delta == Decimal("3.000")
    assert inventory_services.get_physical_stock(
        actor=inventory_actor, material_id=material.id, location_id=location.id
    ) == Decimal("3.000")

    second_receipt_response = purchasing_client.post(
        f"{PURCHASING}/goods-receipts/",
        {
            "purchase_order": str(po.id),
            "item": str(item.id),
            "received_quantity": "7.000",
            "accepted_quantity": "7.000",
            "location": str(location.id),
            "quality_rating": 5,
            "notes": "Second synthetic receipt completes order",
            "request_id": "req-int-grn-2",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-grn-2"),
    )
    assert second_receipt_response.status_code == 201, second_receipt_response.content
    po.refresh_from_db()
    assert po.status == "received"
    assert GoodsReceipt.objects.filter(purchase_order=po).count() == 2
    assert inventory_services.get_physical_stock(
        actor=inventory_actor, material_id=material.id, location_id=location.id
    ) == Decimal("10.000")
    assert (
        StockMovement.objects.filter(
            material=material, location=location, reference_type="purchase_receipt"
        ).count()
        == 2
    )

    # Over-receipt is rejected without creating stock movement or receipt.
    over_response = purchasing_client.post(
        f"{PURCHASING}/goods-receipts/",
        {
            "purchase_order": str(po.id),
            "item": str(item.id),
            "received_quantity": "1.000",
            "accepted_quantity": "1.000",
            "location": str(location.id),
            "request_id": "req-int-grn-over",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-grn-over"),
    )
    assert over_response.status_code == 409, over_response.content
    assert over_response.json()["error"]["code"] in (
        "purchasing_conflict",
        "invalid_purchasing_state",
    )
    assert GoodsReceipt.objects.filter(purchase_order=po).count() == 2
    assert inventory_services.get_physical_stock(
        actor=inventory_actor, material_id=material.id, location_id=location.id
    ) == Decimal("10.000")

    # Supplier invoice creates a payable; supplier payment reduces it and posts outbound ledger.
    invoice_response = purchasing_client.post(
        f"{PURCHASING}/supplier-invoices/",
        {
            "supplier": supplier_id,
            "purchase_order": str(po.id),
            "supplier_invoice_number": f"SINV-{unique_suffix()[:10]}",
            "amount_toman": 10000,
            "issue_date": timezone.localdate().isoformat(),
            "notes": "Synthetic supplier invoice",
            "request_id": "req-int-sinv",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-sinv"),
    )
    assert invoice_response.status_code == 201, invoice_response.content
    supplier_invoice = SupplierInvoice.objects.get(
        pk=invoice_response.json()["id"]
    )
    assert supplier_invoice.amount_toman == 10000
    payable = SupplierPayable.objects.get(supplier_invoice_id=supplier_invoice.id)
    assert payable.original_amount_toman == 10000
    assert payable.paid_amount_toman == 0
    assert payable.outstanding_amount_toman == 10000
    assert payable.status == "open"

    cash_account = make_cash_account(finance_actor, code=f"BANK-{unique_suffix()[:10]}")
    payment_response = purchasing_client.post(
        f"{PURCHASING}/supplier-payments/",
        {
            "supplier_invoice": str(supplier_invoice.id),
            "amount_toman": 4000,
            "method": "bank_transfer",
            "cash_account": str(cash_account.id),
            "reference_text": "Synthetic bank reference",
            "notes": "Synthetic partial supplier payment",
            "request_id": "req-int-spay",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-spay"),
    )
    assert payment_response.status_code == 201, payment_response.content
    supplier_payment = SupplierPayment.objects.get(
        pk=payment_response.json()["id"]
    )
    assert supplier_payment.payment_number.startswith("SPAY-")
    assert supplier_payment.amount_toman == 4000
    payable.refresh_from_db()
    assert payable.paid_amount_toman == 4000
    assert payable.outstanding_amount_toman == 6000
    assert payable.status == "partial"
    outbound = FinancialTransaction.objects.get(
        reference_type="supplier_payment", reference_id=supplier_payment.pk
    )
    assert outbound.direction == "out"
    assert outbound.category == "supplier_payment"
    assert outbound.amount_toman == 4000

    # Overpaying the payable is rejected and no duplicate ledger entry is posted.
    overpay_response = purchasing_client.post(
        f"{PURCHASING}/supplier-payments/",
        {
            "supplier_invoice": str(supplier_invoice.id),
            "amount_toman": 7000,
            "method": "bank_transfer",
            "cash_account": str(cash_account.id),
            "request_id": "req-int-spay-over",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-spay-over"),
    )
    assert overpay_response.status_code == 409, overpay_response.content
    assert SupplierPayment.objects.filter(supplier_invoice=supplier_invoice).count() == 1
    assert FinancialTransaction.objects.filter(
        reference_type="supplier_payment"
    ).count() == 1

    performance_response = purchasing_client.get(
        f"{PURCHASING}/suppliers/{supplier_id}/performance/"
    )
    assert performance_response.status_code == 200, performance_response.content
    performance = performance_response.json()
    assert "availability" in performance

    # Customer order status remains untouched across the purchasing chain.
    order.refresh_from_db()
    assert order.status == order_status
    assert OrderStatusHistory.objects.filter(order=order).count() == order_history

    for action, entity_id in (
        ("purchasing.supplier.created", supplier_id),
        ("purchasing.purchase_order.created", po.pk),
        ("purchasing.goods_receipt.created", first_receipt.pk),
        ("purchasing.supplier_invoice.created", supplier_invoice.pk),
        ("purchasing.supplier_payment.recorded", supplier_payment.pk),
        ("finance.supplier_payable.updated", payable.pk),
    ):
        assert AuditLog.objects.filter(
            action=action, entity_id=str(entity_id)
        ).exists(), (action, entity_id)
