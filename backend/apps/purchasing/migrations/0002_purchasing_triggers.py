"""PostgreSQL integrity triggers for the Sprint 7 Purchasing domain.

These triggers are the database backstop for immutable purchase orders,
items, goods receipts, supplier invoices and supplier payments, controlled
inquiry/PO lifecycles, receipt quantity bounds and supplier payable linkage.
Application services enforce permissions, locking, inventory integration and
audit.
"""

from django.db import migrations


FORWARD_SQL = [
    # Suppliers: no delete, immutable code and origin.
    """
    CREATE OR REPLACE FUNCTION purchasing_supplier_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Suppliers cannot be deleted';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.code IS DISTINCT FROM OLD.code
               OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'Supplier code and origin are immutable';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER purchasing_supplier_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON purchasing_supplier
    FOR EACH ROW EXECUTE FUNCTION purchasing_supplier_guard();
    """,
    # Supplier contacts: no delete, immutable supplier link.
    """
    CREATE OR REPLACE FUNCTION purchasing_contact_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Supplier contacts cannot be deleted';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.supplier_id IS DISTINCT FROM OLD.supplier_id
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'Supplier contact identity is immutable';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER purchasing_contact_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON purchasing_suppliercontact
    FOR EACH ROW EXECUTE FUNCTION purchasing_contact_guard();
    """,
    # Supplier products: no delete, immutable supplier link.
    """
    CREATE OR REPLACE FUNCTION purchasing_product_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Supplier products cannot be deleted';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.supplier_id IS DISTINCT FROM OLD.supplier_id
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'Supplier product identity is immutable';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER purchasing_product_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON purchasing_supplierproduct
    FOR EACH ROW EXECUTE FUNCTION purchasing_product_guard();
    """,
    # Price inquiries: immutable request, controlled open -> responded -> closed.
    """
    CREATE OR REPLACE FUNCTION purchasing_inquiry_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Supplier price inquiries cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'open'
               OR NEW.responded_at IS NOT NULL
               OR NEW.closed_at IS NOT NULL
               OR NEW.quoted_unit_price_toman IS NOT NULL
               OR NEW.quoted_lead_time_days IS NOT NULL
               OR NEW.valid_until IS NOT NULL
               OR NEW.response_notes <> ''
               OR NEW.close_reason <> '' THEN
                RAISE EXCEPTION 'New price inquiries must be open without response metadata';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.inquiry_number IS DISTINCT FROM OLD.inquiry_number
           OR NEW.supplier_id IS DISTINCT FROM OLD.supplier_id
           OR NEW.material_id IS DISTINCT FROM OLD.material_id
           OR NEW.product_id IS DISTINCT FROM OLD.product_id
           OR NEW.description IS DISTINCT FROM OLD.description
           OR NEW.quantity IS DISTINCT FROM OLD.quantity
           OR NEW.unit IS DISTINCT FROM OLD.unit
           OR NEW.requested_at IS DISTINCT FROM OLD.requested_at
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.request_id IS DISTINCT FROM OLD.request_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Price inquiry request identity is immutable';
        END IF;

        IF OLD.status = 'closed' THEN
            RAISE EXCEPTION 'Closed price inquiries are immutable';
        ELSIF OLD.status = 'open' AND NEW.status = 'responded' THEN
            IF NEW.responded_at IS NULL
               OR NEW.closed_at IS NOT NULL
               OR NEW.close_reason <> '' THEN
                RAISE EXCEPTION 'Responded price inquiries require response timestamp and no close metadata';
            END IF;
        ELSIF OLD.status = 'responded' AND NEW.status = 'closed' THEN
            IF NEW.closed_at IS NULL
               OR NEW.close_reason = ''
               OR NEW.responded_at IS DISTINCT FROM OLD.responded_at
               OR NEW.quoted_unit_price_toman IS DISTINCT FROM OLD.quoted_unit_price_toman
               OR NEW.quoted_lead_time_days IS DISTINCT FROM OLD.quoted_lead_time_days
               OR NEW.valid_until IS DISTINCT FROM OLD.valid_until
               OR NEW.response_notes IS DISTINCT FROM OLD.response_notes THEN
                RAISE EXCEPTION 'Closed price inquiries require a reason and immutable response';
            END IF;
        ELSE
            RAISE EXCEPTION 'Invalid price inquiry status transition';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER purchasing_inquiry_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON purchasing_supplierpriceinquiry
    FOR EACH ROW EXECUTE FUNCTION purchasing_inquiry_guard();
    """,
    # Purchase orders: immutable identity, controlled receipt/cancel lifecycle.
    """
    CREATE OR REPLACE FUNCTION purchasing_purchase_order_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Purchase orders cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'ordered'
               OR NEW.cancelled_at IS NOT NULL
               OR NEW.cancelled_by_id IS NOT NULL
               OR NEW.cancellation_reason <> '' THEN
                RAISE EXCEPTION 'New purchase orders must be ordered without cancellation metadata';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.po_number IS DISTINCT FROM OLD.po_number
           OR NEW.supplier_id IS DISTINCT FROM OLD.supplier_id
           OR NEW.order_id IS DISTINCT FROM OLD.order_id
           OR NEW.currency IS DISTINCT FROM OLD.currency
           OR NEW.ordered_at IS DISTINCT FROM OLD.ordered_at
           OR NEW.expected_delivery_date IS DISTINCT FROM OLD.expected_delivery_date
           OR NEW.notes IS DISTINCT FROM OLD.notes
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.request_id IS DISTINCT FROM OLD.request_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Purchase order identity is immutable';
        END IF;

        IF OLD.status = 'cancelled' THEN
            RAISE EXCEPTION 'Cancelled purchase orders are immutable';
        ELSIF OLD.status = 'received' THEN
            IF NEW.status <> 'received' THEN
                RAISE EXCEPTION 'Received purchase orders cannot change status';
            END IF;
        ELSIF OLD.status = 'ordered' THEN
            IF NEW.status NOT IN ('ordered', 'partially_received', 'received', 'cancelled') THEN
                RAISE EXCEPTION 'Invalid purchase order status transition';
            END IF;
        ELSIF OLD.status = 'partially_received' THEN
            IF NEW.status NOT IN ('partially_received', 'received', 'cancelled') THEN
                RAISE EXCEPTION 'Invalid purchase order status transition';
            END IF;
        ELSE
            RAISE EXCEPTION 'Invalid purchase order status transition';
        END IF;

        IF NEW.status = 'cancelled' THEN
            IF NEW.cancelled_at IS NULL
               OR NEW.cancelled_by_id IS NULL
               OR NEW.cancellation_reason = '' THEN
                RAISE EXCEPTION 'Cancelled purchase orders require actor, timestamp and reason';
            END IF;
            IF EXISTS (
                SELECT 1 FROM purchasing_goodsreceipt r
                 WHERE r.purchase_order_id = NEW.id
                   AND r.accepted_quantity > 0
            ) THEN
                RAISE EXCEPTION 'Purchase orders with accepted receipts cannot be cancelled';
            END IF;
        ELSE
            IF NEW.cancelled_at IS NOT NULL
               OR NEW.cancelled_by_id IS NOT NULL
               OR NEW.cancellation_reason <> '' THEN
                RAISE EXCEPTION 'Non-cancelled purchase orders cannot carry cancellation metadata';
            END IF;
        END IF;

        IF NEW.status = 'received' THEN
            IF NOT EXISTS (
                SELECT 1 FROM purchasing_purchaseorderitem i
                 WHERE i.purchase_order_id = NEW.id
            ) OR EXISTS (
                SELECT 1 FROM purchasing_purchaseorderitem i
                 WHERE i.purchase_order_id = NEW.id
                   AND (
                       SELECT COALESCE(SUM(r.accepted_quantity), 0.000)
                         FROM purchasing_goodsreceipt r
                        WHERE r.item_id = i.id
                   ) < i.quantity
            ) THEN
                RAISE EXCEPTION 'Received purchase orders require all items fully accepted';
            END IF;
        ELSIF NEW.status = 'partially_received' THEN
            IF NOT EXISTS (
                SELECT 1 FROM purchasing_purchaseorderitem i
                 WHERE i.purchase_order_id = NEW.id
                   AND (
                       SELECT COALESCE(SUM(r.accepted_quantity), 0.000)
                         FROM purchasing_goodsreceipt r
                        WHERE r.item_id = i.id
                   ) > 0
            ) THEN
                RAISE EXCEPTION 'Partially received purchase orders require accepted receipts';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER purchasing_purchase_order_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON purchasing_purchaseorder
    FOR EACH ROW EXECUTE FUNCTION purchasing_purchase_order_guard();
    """,
    # Purchase order items: append-only, exact whole-Toman line total.
    """
    CREATE OR REPLACE FUNCTION purchasing_purchase_order_item_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_po_status text;
        v_po_supplier uuid;
        v_sp_supplier uuid;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Purchase order items are append-only and immutable';
        END IF;

        SELECT status, supplier_id INTO v_po_status, v_po_supplier
          FROM purchasing_purchaseorder
         WHERE id = NEW.purchase_order_id
         FOR SHARE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Purchase order item requires an existing purchase order';
        END IF;
        IF v_po_status <> 'ordered' THEN
            RAISE EXCEPTION 'Purchase order items can only be added to ordered purchase orders';
        END IF;
        IF NEW.line_total_toman::numeric <> (NEW.quantity * NEW.unit_price_toman::numeric) THEN
            RAISE EXCEPTION 'Purchase order line total must equal quantity times unit price exactly';
        END IF;
        IF NEW.supplier_product_id IS NOT NULL THEN
            SELECT supplier_id INTO v_sp_supplier
              FROM purchasing_supplierproduct
             WHERE id = NEW.supplier_product_id;
            IF NOT FOUND OR v_sp_supplier IS DISTINCT FROM v_po_supplier THEN
                RAISE EXCEPTION 'Purchase order item supplier product must belong to the purchase order supplier';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER purchasing_purchase_order_item_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON purchasing_purchaseorderitem
    FOR EACH ROW EXECUTE FUNCTION purchasing_purchase_order_item_guard();
    """,
    # Goods receipts: append-only, bounded by remaining ordered quantity.
    """
    CREATE OR REPLACE FUNCTION purchasing_goods_receipt_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_item RECORD;
        v_po_status text;
        v_accepted_so_far numeric(18, 3);
        v_remaining numeric(18, 3);
        v_movement RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Goods receipts are append-only and immutable';
        END IF;
        IF NEW.accepted_quantity = 0
           AND (NEW.location_id IS NOT NULL OR NEW.lot_id IS NOT NULL) THEN
            RAISE EXCEPTION 'Rejected-only receipts cannot reference a location or lot';
        END IF;

        SELECT quantity, purchase_order_id, material_id
          INTO v_item
          FROM purchasing_purchaseorderitem
         WHERE id = NEW.item_id
         FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Goods receipt requires an existing purchase order item';
        END IF;
        IF v_item.purchase_order_id IS DISTINCT FROM NEW.purchase_order_id THEN
            RAISE EXCEPTION 'Goods receipt item must belong to the purchase order';
        END IF;

        SELECT status INTO v_po_status
          FROM purchasing_purchaseorder
         WHERE id = NEW.purchase_order_id
         FOR SHARE;
        IF v_po_status NOT IN ('ordered', 'partially_received') THEN
            RAISE EXCEPTION 'Goods cannot be received against this purchase order status';
        END IF;
        IF NEW.accepted_quantity > 0 AND v_item.material_id IS NULL THEN
            RAISE EXCEPTION 'Only material purchase order lines can accept inventory quantity';
        END IF;

        SELECT COALESCE(SUM(accepted_quantity), 0.000)
          INTO v_accepted_so_far
          FROM purchasing_goodsreceipt
         WHERE item_id = NEW.item_id;
        v_remaining := v_item.quantity - v_accepted_so_far;
        IF NEW.received_quantity > v_remaining THEN
            RAISE EXCEPTION 'Received quantity exceeds the remaining ordered quantity';
        END IF;

        IF NEW.stock_movement_id IS NOT NULL THEN
            SELECT reference_type, reference_id, quantity_delta,
                   material_id, location_id, lot_id
              INTO v_movement
              FROM inventory_stockmovement
             WHERE id = NEW.stock_movement_id;
            IF NOT FOUND
               OR v_movement.reference_type <> 'purchase_receipt'
               OR v_movement.reference_id IS DISTINCT FROM NEW.id
               OR v_movement.quantity_delta IS DISTINCT FROM NEW.accepted_quantity
               OR v_movement.material_id IS DISTINCT FROM v_item.material_id
               OR v_movement.location_id IS DISTINCT FROM NEW.location_id
               OR v_movement.lot_id IS DISTINCT FROM NEW.lot_id THEN
                RAISE EXCEPTION 'Goods receipt stock movement must match the receipt item, location, lot and accepted quantity';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER purchasing_goods_receipt_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON purchasing_goodsreceipt
    FOR EACH ROW EXECUTE FUNCTION purchasing_goods_receipt_guard();
    """,
    # Supplier invoices: append-only, supplier must match purchase order.
    """
    CREATE OR REPLACE FUNCTION purchasing_supplier_invoice_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_po_supplier uuid;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Supplier invoices are append-only and immutable';
        END IF;

        SELECT supplier_id INTO v_po_supplier
          FROM purchasing_purchaseorder
         WHERE id = NEW.purchase_order_id;
        IF NOT FOUND OR v_po_supplier IS DISTINCT FROM NEW.supplier_id THEN
            RAISE EXCEPTION 'Supplier invoice supplier must match its purchase order';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER purchasing_supplier_invoice_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON purchasing_supplierinvoice
    FOR EACH ROW EXECUTE FUNCTION purchasing_supplier_invoice_guard();
    """,
    # Supplier payments: append-only, immutable, bounded by payable outstanding.
    """
    CREATE OR REPLACE FUNCTION purchasing_supplier_payment_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_inv_supplier uuid;
        v_payable RECORD;
        v_paid bigint;
        v_account RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Supplier payments are append-only and immutable';
        END IF;

        SELECT supplier_id INTO v_inv_supplier
          FROM purchasing_supplierinvoice
         WHERE id = NEW.supplier_invoice_id;
        IF NOT FOUND OR v_inv_supplier IS DISTINCT FROM NEW.supplier_id THEN
            RAISE EXCEPTION 'Supplier payment supplier must match its supplier invoice';
        END IF;

        SELECT is_active, currency INTO v_account
          FROM finance_cashaccount
         WHERE id = NEW.cash_account_id;
        IF NOT FOUND OR NOT v_account.is_active OR v_account.currency <> 'TOM' THEN
            RAISE EXCEPTION 'Supplier payments require an active Toman cash account';
        END IF;

        SELECT outstanding_amount_toman, original_amount_toman
          INTO v_payable
          FROM finance_supplierpayable
         WHERE supplier_invoice_id = NEW.supplier_invoice_id
         FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Supplier payment requires a supplier payable record';
        END IF;
        SELECT COALESCE(SUM(amount_toman), 0)
          INTO v_paid
          FROM purchasing_supplierpayment
         WHERE supplier_invoice_id = NEW.supplier_invoice_id;
        IF NEW.amount_toman > v_payable.outstanding_amount_toman
           OR v_paid + NEW.amount_toman > v_payable.original_amount_toman THEN
            RAISE EXCEPTION 'Supplier payment exceeds the payable outstanding amount';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER purchasing_supplier_payment_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON purchasing_supplierpayment
    FOR EACH ROW EXECUTE FUNCTION purchasing_supplier_payment_guard();
    """,
    # Idempotency records: append-only.
    """
    CREATE OR REPLACE FUNCTION purchasing_idempotency_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Purchasing idempotency records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER purchasing_idempotency_guard_trg
    BEFORE UPDATE OR DELETE ON purchasing_purchasingidempotencyrecord
    FOR EACH ROW EXECUTE FUNCTION purchasing_idempotency_guard();
    """,
]


REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS purchasing_idempotency_guard_trg ON purchasing_purchasingidempotencyrecord;",
    "DROP FUNCTION IF EXISTS purchasing_idempotency_guard();",
    "DROP TRIGGER IF EXISTS purchasing_supplier_payment_guard_trg ON purchasing_supplierpayment;",
    "DROP FUNCTION IF EXISTS purchasing_supplier_payment_guard();",
    "DROP TRIGGER IF EXISTS purchasing_supplier_invoice_guard_trg ON purchasing_supplierinvoice;",
    "DROP FUNCTION IF EXISTS purchasing_supplier_invoice_guard();",
    "DROP TRIGGER IF EXISTS purchasing_goods_receipt_guard_trg ON purchasing_goodsreceipt;",
    "DROP FUNCTION IF EXISTS purchasing_goods_receipt_guard();",
    "DROP TRIGGER IF EXISTS purchasing_purchase_order_item_guard_trg ON purchasing_purchaseorderitem;",
    "DROP FUNCTION IF EXISTS purchasing_purchase_order_item_guard();",
    "DROP TRIGGER IF EXISTS purchasing_purchase_order_guard_trg ON purchasing_purchaseorder;",
    "DROP FUNCTION IF EXISTS purchasing_purchase_order_guard();",
    "DROP TRIGGER IF EXISTS purchasing_inquiry_guard_trg ON purchasing_supplierpriceinquiry;",
    "DROP FUNCTION IF EXISTS purchasing_inquiry_guard();",
    "DROP TRIGGER IF EXISTS purchasing_product_guard_trg ON purchasing_supplierproduct;",
    "DROP FUNCTION IF EXISTS purchasing_product_guard();",
    "DROP TRIGGER IF EXISTS purchasing_contact_guard_trg ON purchasing_suppliercontact;",
    "DROP FUNCTION IF EXISTS purchasing_contact_guard();",
    "DROP TRIGGER IF EXISTS purchasing_supplier_guard_trg ON purchasing_supplier;",
    "DROP FUNCTION IF EXISTS purchasing_supplier_guard();",
]


class Migration(migrations.Migration):

    dependencies = [
        ("purchasing", "0001_initial"),
        ("finance", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(FORWARD_SQL, REVERSE_SQL),
    ]
