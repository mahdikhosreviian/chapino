"""Service and integrity tests for Sprint 7 Purchasing on PostgreSQL."""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.finance import services as finance_services
from apps.finance.models import FinancialTransaction, SupplierPayable
from apps.inventory import services as inventory_services
from apps.purchasing import services
from apps.purchasing.constants import InquiryStatus, PurchaseOrderStatus
from apps.purchasing.errors import (
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidPurchasingInput,
    InvalidPurchasingState,
    PurchasingConflict,
    PurchasingNotFound,
    PurchasingPermissionDenied,
)
from apps.purchasing.models import (
    GoodsReceipt,
    PurchaseOrder,
    SupplierContact,
    SupplierInvoice,
    SupplierPayment,
    SupplierProduct,
)
from tests.catalog_helpers import unique_suffix
from tests.sprint6_helpers import make_inventory_setup
from tests.sprint7_helpers import (
    all_finance_staff,
    all_inventory_staff,
    all_purchasing_staff,
    future_date,
    key,
    make_cash_account,
    make_customer_order,
    make_po,
    make_supplier,
)

pytestmark = pytest.mark.django_db


def test_supplier_setup_permissions_idempotency_and_validation():
    actor = all_purchasing_staff()
    viewer = make_purchasing_staff_if_available()
    with pytest.raises(PurchasingPermissionDenied):
        services.create_supplier(
            actor=viewer,
            code="NOPE-1",
            name="Blocked Supplier",
            idempotency_key=key(),
        )

    create_key = key("supplier-create")
    supplier = services.create_supplier(
        actor=actor,
        code=f"SUP-{unique_suffix()[:12]}",
        name="Synthetic Supplier One",
        legal_name="Synthetic Legal Name",
        phone="02100000000",
        email="supplier@example.test",
        address="Synthetic address",
        notes="Synthetic notes",
        idempotency_key=create_key,
        request_id="req-s7-supplier",
    )
    assert supplier.created_by_id == actor.id
    replay = services.create_supplier(
        actor=actor,
        code=supplier.code,
        name="Synthetic Supplier One",
        legal_name="Synthetic Legal Name",
        phone="02100000000",
        email="supplier@example.test",
        address="Synthetic address",
        notes="Synthetic notes",
        idempotency_key=create_key,
        request_id="req-s7-supplier",
    )
    assert replay.pk == supplier.pk
    with pytest.raises(IdempotencyConflict):
        services.create_supplier(
            actor=actor,
            code=supplier.code,
            name="Different Name",
            idempotency_key=create_key,
        )
    with pytest.raises(PurchasingConflict):
        services.create_supplier(
            actor=actor,
            code=supplier.code,
            name="Duplicate Code Supplier",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidIdempotencyKey):
        services.create_supplier(
            actor=actor,
            code=f"SUP-{unique_suffix()[:12]}",
            name="Bad Key",
            idempotency_key="short",
        )
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_supplier(
            actor=actor,
            code="bad code with spaces",
            name="Bad Code",
            idempotency_key=key(),
        )
    assert exc.value.field == "code"
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.update_supplier(
            actor=actor,
            supplier_id=supplier.id,
            updates={"is_active": "not-a-bool"},
            idempotency_key=key(),
        )
    assert exc.value.field == "is_active"
    with pytest.raises(InvalidPurchasingInput):
        services.update_supplier(
            actor=actor,
            supplier_id=supplier.id,
            updates={"unknown": "value"},
            idempotency_key=key(),
        )

    updated = services.update_supplier(
        actor=actor,
        supplier_id=supplier.id,
        updates={"phone": "02111111111", "notes": "Updated notes"},
        idempotency_key=key(),
    )
    assert updated.phone == "02111111111"
    assert updated.notes == "Updated notes"
    assert AuditLog.objects.filter(
        action="purchasing.supplier.created", entity_id=supplier.pk
    ).exists()
    assert AuditLog.objects.filter(
        action="purchasing.supplier.updated", entity_id=supplier.pk
    ).exists()

    with pytest.raises(PurchasingNotFound):
        services.update_supplier(
            actor=actor,
            supplier_id="00000000-0000-0000-0000-000000000000",
            updates={"name": "Missing"},
            idempotency_key=key(),
        )


def make_purchasing_staff_if_available():
    from tests.sprint7_helpers import make_purchasing_staff

    return make_purchasing_staff("view_supplier")


def test_supplier_contact_and_product_setup():
    actor = all_purchasing_staff()
    supplier = make_supplier(actor)
    first = services.create_supplier_contact(
        actor=actor,
        supplier_id=supplier.id,
        name="Primary Contact",
        role="Sales",
        phone="02122222222",
        email="contact@example.test",
        is_primary=True,
        notes="Primary notes",
        idempotency_key=key(),
    )
    assert first.is_primary is True
    with pytest.raises(PurchasingConflict):
        services.create_supplier_contact(
            actor=actor,
            supplier_id=supplier.id,
            name="Second Primary",
            is_primary=True,
            idempotency_key=key(),
        )
    second = services.create_supplier_contact(
        actor=actor,
        supplier_id=supplier.id,
        name="Secondary Contact",
        is_primary=False,
        idempotency_key=key(),
    )
    with pytest.raises(PurchasingConflict):
        services.update_supplier_contact(
            actor=actor,
            contact_id=second.id,
            updates={"is_primary": True},
            idempotency_key=key(),
        )
    updated = services.update_supplier_contact(
        actor=actor,
        contact_id=first.id,
        updates={"is_primary": False, "is_active": False},
        idempotency_key=key(),
    )
    assert updated.is_primary is False and updated.is_active is False
    promoted = services.update_supplier_contact(
        actor=actor,
        contact_id=second.id,
        updates={"is_primary": True},
        idempotency_key=key(),
    )
    assert promoted.is_primary is True
    assert SupplierContact.objects.filter(
        supplier=supplier, is_primary=True, is_active=True
    ).count() == 1

    material_setup = make_inventory_setup(all_inventory_staff(), receipt=None)
    material = material_setup["material"]
    product = services.create_supplier_product(
        actor=actor,
        supplier_id=supplier.id,
        material_id=material.id,
        supplier_sku="SKU-1",
        description="Synthetic material supply",
        unit="sheet",
        unit_price_toman=0,
        lead_time_days=3,
        minimum_order_quantity="1.500",
        notes="Synthetic",
        idempotency_key=key(),
    )
    assert product.material_id == material.id
    assert product.unit_price_toman == 0
    assert product.minimum_order_quantity == Decimal("1.500")

    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_supplier_product(
            actor=actor,
            supplier_id=supplier.id,
            description="No material or product link",
            idempotency_key=key(),
        )
    assert exc.value.field == "material_id"
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_supplier_product(
            actor=actor,
            supplier_id=supplier.id,
            material_id=material.id,
            unit_price_toman=-1,
            idempotency_key=key(),
        )
    assert exc.value.field == "unit_price_toman"
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_supplier_product(
            actor=actor,
            supplier_id=supplier.id,
            material_id=material.id,
            minimum_order_quantity="0",
            idempotency_key=key(),
        )
    assert exc.value.field == "minimum_order_quantity"

    updated_product = services.update_supplier_product(
        actor=actor,
        product_id=product.id,
        updates={"unit_price_toman": 2500, "is_active": False},
        idempotency_key=key(),
    )
    assert updated_product.unit_price_toman == 2500
    assert updated_product.is_active is False
    with pytest.raises(InvalidIdempotencyKey):
        services.update_supplier_product(
            actor=actor,
            product_id=product.id,
            updates={"supplier_sku": ""},
            idempotency_key="bad",
        )
    assert SupplierProduct.objects.filter(pk=product.pk).exists()


def test_price_inquiry_lifecycle_and_state_guards():
    actor = all_purchasing_staff()
    supplier = make_supplier(actor)
    inquiry = services.create_price_inquiry(
        actor=actor,
        supplier_id=supplier.id,
        description="Synthetic price request",
        quantity="2.500",
        unit="sheet",
        idempotency_key=key(),
    )
    assert inquiry.inquiry_number.startswith("RFQ-")
    assert inquiry.status == InquiryStatus.OPEN
    with pytest.raises(InvalidPurchasingState):
        services.close_price_inquiry(
            actor=actor,
            inquiry_id=inquiry.id,
            close_reason="Too early",
            idempotency_key=key(),
        )
    responded = services.respond_price_inquiry(
        actor=actor,
        inquiry_id=inquiry.id,
        quoted_unit_price_toman=0,
        quoted_lead_time_days=2,
        valid_until=future_date(5),
        response_notes="Synthetic quote",
        idempotency_key=key(),
    )
    assert responded.status == InquiryStatus.RESPONDED
    assert responded.quoted_unit_price_toman == 0
    assert responded.responded_at is not None
    with pytest.raises(InvalidPurchasingState):
        services.respond_price_inquiry(
            actor=actor,
            inquiry_id=inquiry.id,
            quoted_unit_price_toman=100,
            idempotency_key=key(),
        )
    closed = services.close_price_inquiry(
        actor=actor,
        inquiry_id=inquiry.id,
        close_reason="Synthetic close reason",
        idempotency_key=key(),
    )
    assert closed.status == InquiryStatus.CLOSED
    assert closed.closed_at is not None
    assert closed.close_reason == "Synthetic close reason"
    with pytest.raises(InvalidPurchasingState):
        services.close_price_inquiry(
            actor=actor,
            inquiry_id=inquiry.id,
            close_reason="Again",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidPurchasingInput):
        services.create_price_inquiry(
            actor=actor,
            supplier_id=supplier.id,
            description="Zero quantity",
            quantity="0",
            unit="sheet",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidPurchasingInput):
        services.respond_price_inquiry(
            actor=actor,
            inquiry_id=inquiry.id,
            quoted_unit_price_toman=-5,
            idempotency_key=key(),
        )


def test_purchase_order_exact_totals_cancel_and_supplier_ownership():
    actor = all_purchasing_staff()
    supplier = make_supplier(actor)
    other_supplier = make_supplier(actor)
    material_setup = make_inventory_setup(all_inventory_staff(), receipt=None)
    material = material_setup["material"]
    other_product = services.create_supplier_product(
        actor=actor,
        supplier_id=other_supplier.id,
        material_id=material.id,
        idempotency_key=key(),
    )
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_purchase_order(
            actor=actor,
            supplier_id=supplier.id,
            items=[
                {
                    "material_id": material.id,
                    "supplier_product_id": other_product.id,
                    "description": "Wrong supplier product",
                    "quantity": "1.000",
                    "unit": "sheet",
                    "unit_price_toman": 1000,
                }
            ],
            idempotency_key=key(),
        )
    assert exc.value.field == "supplier_product_id"
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_purchase_order(
            actor=actor,
            supplier_id=supplier.id,
            items=[
                {
                    "material_id": material.id,
                    "description": "Fractional line total",
                    "quantity": "1.500",
                    "unit": "sheet",
                    "unit_price_toman": 1,
                }
            ],
            idempotency_key=key(),
        )
    assert exc.value.field == "items"
    with pytest.raises(InvalidPurchasingInput):
        services.create_purchase_order(
            actor=actor,
            supplier_id=supplier.id,
            items=[],
            idempotency_key=key(),
        )

    expected_date = future_date(3)
    po = services.create_purchase_order(
        actor=actor,
        supplier_id=supplier.id,
        items=[
            {
                "material_id": material.id,
                "description": "Synthetic material line",
                "quantity": "4.000",
                "unit": "sheet",
                "unit_price_toman": 1250,
            },
            {
                "description": "Synthetic service line",
                "quantity": "1.000",
                "unit": "job",
                "unit_price_toman": 0,
            },
        ],
        expected_delivery_date=expected_date,
        notes="Synthetic PO",
        idempotency_key=key(),
    )
    assert po.po_number.startswith("PO-")
    assert po.status == PurchaseOrderStatus.ORDERED
    assert po.currency == "TOM"
    items = list(po.items.order_by("line_number"))
    assert [item.line_number for item in items] == [1, 2]
    assert items[0].line_total_toman == 5000
    assert items[1].line_total_toman == 0

    cancelled = services.cancel_purchase_order(
        actor=actor,
        purchase_order_id=po.id,
        reason="Synthetic cancellation",
        idempotency_key=key(),
    )
    assert cancelled.status == PurchaseOrderStatus.CANCELLED
    assert cancelled.cancelled_by_id == actor.id
    assert cancelled.cancelled_at is not None
    with pytest.raises(InvalidPurchasingState):
        services.cancel_purchase_order(
            actor=actor,
            purchase_order_id=po.id,
            reason="Again",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidPurchasingState):
        # Cancelled PO rejects goods receipts.
        services.create_goods_receipt(
            actor=actor,
            purchase_order_id=po.id,
            item_id=items[0].id,
            received_quantity="1.000",
            accepted_quantity="0.000",
            discrepancy_reason="Synthetic discrepancy",
            idempotency_key=key(),
        )

    with pytest.raises(InvalidPurchasingInput):
        services.cancel_purchase_order(
            actor=actor,
            purchase_order_id=po.id,
            reason="   ",
            idempotency_key=key(),
        )


def test_goods_receipt_movement_discrepancy_and_no_over_receipt():
    actor = all_purchasing_staff()
    inventory_actor = all_inventory_staff()
    material_setup = make_inventory_setup(inventory_actor, receipt=None)
    material = material_setup["material"]
    location = material_setup["location"]
    supplier = make_supplier(actor)
    po = services.create_purchase_order(
        actor=actor,
        supplier_id=supplier.id,
        items=[
            {
                "material_id": material.id,
                "description": "Synthetic material line",
                "quantity": "5.000",
                "unit": "sheet",
                "unit_price_toman": 1000,
            }
        ],
        idempotency_key=key(),
    )
    item = po.items.get()

    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_goods_receipt(
            actor=actor,
            purchase_order_id=po.id,
            item_id=item.id,
            received_quantity="2.000",
            accepted_quantity="1.000",
            location_id=location.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "discrepancy_reason"
    with pytest.raises(InvalidPurchasingInput):
        services.create_goods_receipt(
            actor=actor,
            purchase_order_id=po.id,
            item_id=item.id,
            received_quantity="1.000",
            accepted_quantity="0.000",
            discrepancy_reason="Rejected",
            location_id=location.id,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_goods_receipt(
            actor=actor,
            purchase_order_id=po.id,
            item_id=item.id,
            received_quantity="1.000",
            accepted_quantity="1.000",
            location_id=location.id,
            discrepancy_reason="Not allowed when fully accepted",
            idempotency_key=key(),
        )
    assert exc.value.field == "discrepancy_reason"
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_goods_receipt(
            actor=actor,
            purchase_order_id=po.id,
            item_id=item.id,
            received_quantity="1.000",
            accepted_quantity="1.000",
            idempotency_key=key(),
        )
    assert exc.value.field == "location_id"

    first = services.create_goods_receipt(
        actor=actor,
        purchase_order_id=po.id,
        item_id=item.id,
        received_quantity="3.000",
        accepted_quantity="2.500",
        location_id=location.id,
        discrepancy_reason="Half unit rejected",
        quality_rating=4,
        quality_notes="Synthetic quality note",
        idempotency_key=key(),
    )
    assert first.receipt_number.startswith("GRN-")
    assert first.stock_movement_id is not None
    assert first.stock_movement.reference_type == "purchase_receipt"
    assert first.stock_movement.reference_id == first.id
    assert first.stock_movement.quantity_delta == Decimal("2.500")
    assert (
        inventory_services.get_physical_stock(
            actor=inventory_actor,
            material_id=material.id,
            location_id=location.id,
        )
        == Decimal("2.500")
    )
    po.refresh_from_db()
    assert po.status == PurchaseOrderStatus.PARTIALLY_RECEIVED
    assert GoodsReceipt.objects.filter(purchase_order=po).count() == 1

    # Cumulative remaining is 2.500; attempting to receive 3.000 is rejected.
    with pytest.raises(PurchasingConflict):
        services.create_goods_receipt(
            actor=actor,
            purchase_order_id=po.id,
            item_id=item.id,
            received_quantity="3.000",
            accepted_quantity="3.000",
            location_id=location.id,
            idempotency_key=key(),
        )
    # A fully rejected remainder still respects the remaining quantity bound.
    rejected = services.create_goods_receipt(
        actor=actor,
        purchase_order_id=po.id,
        item_id=item.id,
        received_quantity="2.000",
        accepted_quantity="0.000",
        discrepancy_reason="All rejected",
        idempotency_key=key(),
    )
    assert rejected.stock_movement_id is None
    po.refresh_from_db()
    assert po.status == PurchaseOrderStatus.PARTIALLY_RECEIVED
    with pytest.raises(PurchasingConflict):
        services.cancel_purchase_order(
            actor=actor,
            purchase_order_id=po.id,
            reason="Has accepted goods",
            idempotency_key=key(),
        )
    partial_acceptance = services.create_goods_receipt(
        actor=actor,
        purchase_order_id=po.id,
        item_id=item.id,
        received_quantity="0.500",
        accepted_quantity="0.500",
        location_id=location.id,
        idempotency_key=key(),
    )
    assert partial_acceptance.stock_movement_id is not None
    po.refresh_from_db()
    assert po.status == PurchaseOrderStatus.PARTIALLY_RECEIVED
    final = services.create_goods_receipt(
        actor=actor,
        purchase_order_id=po.id,
        item_id=item.id,
        received_quantity="2.000",
        accepted_quantity="2.000",
        location_id=location.id,
        idempotency_key=key(),
    )
    assert final.stock_movement_id is not None
    po.refresh_from_db()
    assert po.status == PurchaseOrderStatus.RECEIVED
    with pytest.raises(PurchasingConflict):
        services.create_goods_receipt(
            actor=actor,
            purchase_order_id=po.id,
            item_id=item.id,
            received_quantity="0.001",
            accepted_quantity="0.000",
            discrepancy_reason="Over receipt",
            idempotency_key=key(),
        )


def test_goods_receipt_item_must_belong_to_purchase_order_and_non_material_rejected():
    actor = all_purchasing_staff()
    supplier = make_supplier(actor)
    po_one = make_po(actor, supplier)
    po_two = make_po(actor, supplier)
    other_item = po_two.items.get()
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_goods_receipt(
            actor=actor,
            purchase_order_id=po_one.id,
            item_id=other_item.id,
            received_quantity="1.000",
            accepted_quantity="0.000",
            discrepancy_reason="Wrong PO",
            idempotency_key=key(),
        )
    assert exc.value.field == "item_id"

    line = po_one.items.get()
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_goods_receipt(
            actor=actor,
            purchase_order_id=po_one.id,
            item_id=line.id,
            received_quantity="1.000",
            accepted_quantity="1.000",
            idempotency_key=key(),
        )
    assert exc.value.field == "accepted_quantity"
    rejected = services.create_goods_receipt(
        actor=actor,
        purchase_order_id=po_one.id,
        item_id=line.id,
        received_quantity="1.000",
        accepted_quantity="0.000",
        discrepancy_reason="Synthetic non-material rejection",
        idempotency_key=key(),
    )
    assert rejected.accepted_quantity == Decimal("0.000")
    po_one.refresh_from_db()
    assert po_one.status == PurchaseOrderStatus.ORDERED


def test_supplier_invoice_payable_payment_and_performance():
    purchasing_actor = all_purchasing_staff()
    finance_actor = all_finance_staff()
    supplier = make_supplier(purchasing_actor)
    po = make_po(purchasing_actor, supplier, expected_delivery_date=future_date(2))
    invoice = services.create_supplier_invoice(
        actor=purchasing_actor,
        supplier_id=supplier.id,
        purchase_order_id=po.id,
        supplier_invoice_number="SINV-1",
        amount_toman=3000,
        issue_date=future_date(0),
        due_date=future_date(10),
        notes="Synthetic invoice",
        idempotency_key=key(),
    )
    payable = SupplierPayable.objects.get(supplier_invoice_id=invoice.id)
    assert payable.original_amount_toman == 3000
    assert payable.outstanding_amount_toman == 3000
    assert payable.status == "open"
    assert SupplierInvoice.objects.filter(pk=invoice.pk).exists()

    with pytest.raises(PurchasingConflict):
        services.create_supplier_invoice(
            actor=purchasing_actor,
            supplier_id=supplier.id,
            purchase_order_id=po.id,
            supplier_invoice_number="SINV-1",
            amount_toman=1000,
            issue_date=future_date(0),
            idempotency_key=key(),
        )
    other_supplier = make_supplier(purchasing_actor)
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_supplier_invoice(
            actor=purchasing_actor,
            supplier_id=other_supplier.id,
            purchase_order_id=po.id,
            supplier_invoice_number="SINV-2",
            amount_toman=1000,
            issue_date=future_date(0),
            idempotency_key=key(),
        )
    assert exc.value.field == "purchase_order_id"
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.create_supplier_invoice(
            actor=purchasing_actor,
            supplier_id=supplier.id,
            purchase_order_id=po.id,
            supplier_invoice_number="SINV-3",
            amount_toman=1000,
            issue_date=future_date(2),
            due_date=future_date(1),
            idempotency_key=key(),
        )
    assert exc.value.field == "due_date"

    account = make_cash_account(finance_actor)
    with pytest.raises(PurchasingConflict):
        services.record_supplier_payment(
            actor=purchasing_actor,
            supplier_invoice_id=invoice.id,
            amount_toman=3001,
            method="bank_transfer",
            cash_account_id=account.id,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidPurchasingInput) as exc:
        services.record_supplier_payment(
            actor=purchasing_actor,
            supplier_invoice_id=invoice.id,
            amount_toman=1000,
            method="online_gateway",
            cash_account_id=account.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "method"
    first_payment = services.record_supplier_payment(
        actor=purchasing_actor,
        supplier_invoice_id=invoice.id,
        amount_toman=1000,
        method="bank_transfer",
        cash_account_id=account.id,
        reference_text="Synthetic transfer ref",
        idempotency_key=key(),
    )
    assert first_payment.payment_number.startswith("SPAY-")
    payable.refresh_from_db()
    assert payable.paid_amount_toman == 1000
    assert payable.outstanding_amount_toman == 2000
    assert payable.status == "partial"
    txn = FinancialTransaction.objects.get(
        reference_type="supplier_payment", reference_id=first_payment.id
    )
    assert txn.direction == "out"
    assert txn.category == "supplier_payment"
    assert txn.amount_toman == 1000
    balance = finance_services.cash_account_balance(
        actor=finance_actor, cash_account_id=account.id
    )
    assert balance["total_out_toman"] == 1000
    assert balance["balance_toman"] == -1000

    final_payment = services.record_supplier_payment(
        actor=purchasing_actor,
        supplier_invoice_id=invoice.id,
        amount_toman=2000,
        method="cash",
        cash_account_id=account.id,
        idempotency_key=key(),
    )
    payable.refresh_from_db()
    assert payable.paid_amount_toman == 3000
    assert payable.outstanding_amount_toman == 0
    assert payable.status == "paid"
    assert SupplierPayment.objects.filter(supplier=supplier).count() == 2
    with pytest.raises(PurchasingConflict):
        services.record_supplier_payment(
            actor=purchasing_actor,
            supplier_invoice_id=invoice.id,
            amount_toman=1,
            method="cash",
            cash_account_id=account.id,
            idempotency_key=key(),
        )

    # Receipt to give performance data some content.
    receipt = services.create_goods_receipt(
        actor=purchasing_actor,
        purchase_order_id=po.id,
        item_id=po.items.get().id,
        received_quantity="1.000",
        accepted_quantity="0.000",
        discrepancy_reason="Synthetic discrepancy",
        quality_rating=5,
        idempotency_key=key(),
    )
    assert receipt.accepted_quantity == Decimal("0.000")
    performance = services.supplier_performance(
        actor=purchasing_actor, supplier_id=supplier.id
    )
    assert performance["supplier_id"] == str(supplier.id)
    assert performance["supplier_code"] == supplier.code
    assert performance["purchase_order_count"] == 1
    assert performance["goods_receipt_count"] == 1
    assert performance["discrepancy_receipt_count"] == 1
    assert performance["on_time_eligible_receipt_count"] == 1
    assert performance["on_time_receipt_count"] == 1
    assert performance["on_time_rate_available"] is True
    assert performance["average_quality_rating"] == "5.000"
    assert performance["quality_rating_count"] == 1
    assert performance["total_purchase_line_value_toman"] == 2000
    assert performance["total_supplier_payments_toman"] == 3000
    assert performance["availability"] == {
        "has_purchase_orders": True,
        "has_receipts": True,
        "has_quality_ratings": True,
        "has_payments": True,
        "has_on_time_data": True,
    }

    empty_supplier = make_supplier(purchasing_actor)
    empty = services.supplier_performance(
        actor=purchasing_actor, supplier_id=empty_supplier.id
    )
    assert empty["average_quality_rating"] is None
    assert empty["on_time_rate_available"] is False
    assert empty["total_purchase_line_value_toman"] == 0
    assert empty["total_supplier_payments_toman"] == 0
    assert empty["availability"] == {
        "has_purchase_orders": False,
        "has_receipts": False,
        "has_quality_ratings": False,
        "has_payments": False,
        "has_on_time_data": False,
    }
    from tests.sprint7_helpers import make_purchasing_staff

    unrelated = make_purchasing_staff("manage_supplier_setup")
    with pytest.raises(PurchasingPermissionDenied):
        services.supplier_performance(actor=unrelated, supplier_id=supplier.id)


def test_sourcing_comparison_reports_only_recorded_values():
    actor = all_purchasing_staff()
    _customer, order = make_customer_order()
    comparison_empty = services.sourcing_comparison(
        actor=actor, order_id=order.id
    )
    assert comparison_empty == {
        "order_id": str(order.id),
        "production": {
            "available": False,
            "jobs": [],
            "recorded_total_toman": None,
        },
        "outsourcing": {
            "available": False,
            "records": [],
            "recorded_total_toman": None,
        },
        "purchasing": {
            "available": False,
            "purchase_orders": [],
            "recorded_total_toman": None,
        },
        "recommendation": None,
    }
    supplier = make_supplier(actor)
    po = make_po(actor, supplier, order_id=order.id)
    comparison = services.sourcing_comparison(actor=actor, order_id=order.id)
    assert comparison["recommendation"] is None
    assert comparison["purchasing"]["available"] is True
    assert comparison["purchasing"]["recorded_total_toman"] == 2000
    row = comparison["purchasing"]["purchase_orders"][0]
    assert row["purchase_order_id"] == str(po.id)
    assert row["po_number"] == po.po_number
    assert row["line_total_toman"] == 2000
    assert comparison["production"]["available"] is False
    assert comparison["outsourcing"]["available"] is False
    with pytest.raises(PurchasingNotFound):
        services.sourcing_comparison(
            actor=actor,
            order_id="00000000-0000-0000-0000-000000000000",
        )
