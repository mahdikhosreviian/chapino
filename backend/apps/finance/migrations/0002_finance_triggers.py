"""PostgreSQL integrity triggers for the Sprint 7 Finance domain.

These triggers are the database backstop for the append-only financial ledger,
immutable payments/refunds/allocation/expenses/credit entries, controlled
online payment reconciliation transitions, invoice snapshot consistency,
receivable/payable bounds and cross-domain reference consistency.
Application services enforce permissions, locking, idempotency and audit.
"""

from django.db import migrations, models


FORWARD_SQL = [
    # Cash accounts: no delete, immutable code/currency/origin.
    """
    CREATE OR REPLACE FUNCTION finance_cash_account_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Cash accounts cannot be deleted';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.code IS DISTINCT FROM OLD.code
               OR NEW.currency IS DISTINCT FROM OLD.currency
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'Cash account code and currency are immutable';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_cash_account_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON finance_cashaccount
    FOR EACH ROW EXECUTE FUNCTION finance_cash_account_guard();
    """,
    # Financial transactions: append-only, traceable to the source record.
    """
    CREATE OR REPLACE FUNCTION finance_transaction_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_account RECORD;
        v_payment RECORD;
        v_refund RECORD;
        v_expense RECORD;
        v_spayment RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Financial transactions are append-only ledger entries';
        END IF;

        SELECT is_active, currency INTO v_account
          FROM finance_cashaccount
         WHERE id = NEW.cash_account_id;
        IF NOT FOUND OR NOT v_account.is_active OR v_account.currency <> 'TOM' THEN
            RAISE EXCEPTION 'Financial transactions require an active Toman cash account';
        END IF;

        IF NEW.reference_id IS NULL
           OR NEW.reference_type NOT IN ('payment', 'refund', 'expense', 'supplier_payment') THEN
            RAISE EXCEPTION 'Financial transactions require a valid source reference';
        END IF;

        IF NEW.reference_type = 'payment' THEN
            SELECT status, amount_toman, cash_account_id INTO v_payment
              FROM finance_payment
             WHERE id = NEW.reference_id;
            IF NOT FOUND
               OR v_payment.status <> 'confirmed'
               OR v_payment.amount_toman IS DISTINCT FROM NEW.amount_toman
               OR v_payment.cash_account_id IS DISTINCT FROM NEW.cash_account_id
               OR NEW.direction <> 'in'
               OR NEW.category <> 'customer_payment' THEN
                RAISE EXCEPTION 'Customer payment transaction must match a confirmed inbound payment';
            END IF;
        ELSIF NEW.reference_type = 'refund' THEN
            SELECT amount_toman, cash_account_id INTO v_refund
              FROM finance_refund
             WHERE id = NEW.reference_id;
            IF NOT FOUND
               OR v_refund.amount_toman IS DISTINCT FROM NEW.amount_toman
               OR v_refund.cash_account_id IS DISTINCT FROM NEW.cash_account_id
               OR NEW.direction <> 'out'
               OR NEW.category <> 'refund' THEN
                RAISE EXCEPTION 'Refund transaction must match the recorded refund';
            END IF;
        ELSIF NEW.reference_type = 'expense' THEN
            SELECT amount_toman, cash_account_id INTO v_expense
              FROM finance_expense
             WHERE id = NEW.reference_id;
            IF NOT FOUND
               OR v_expense.amount_toman IS DISTINCT FROM NEW.amount_toman
               OR v_expense.cash_account_id IS DISTINCT FROM NEW.cash_account_id
               OR NEW.direction <> 'out'
               OR NEW.category <> 'expense' THEN
                RAISE EXCEPTION 'Expense transaction must match the recorded expense';
            END IF;
        ELSIF NEW.reference_type = 'supplier_payment' THEN
            SELECT amount_toman, cash_account_id INTO v_spayment
              FROM purchasing_supplierpayment
             WHERE id = NEW.reference_id;
            IF NOT FOUND
               OR v_spayment.amount_toman IS DISTINCT FROM NEW.amount_toman
               OR v_spayment.cash_account_id IS DISTINCT FROM NEW.cash_account_id
               OR NEW.direction <> 'out'
               OR NEW.category <> 'supplier_payment' THEN
                RAISE EXCEPTION 'Supplier payment transaction must match the recorded supplier payment';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_transaction_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON finance_financialtransaction
    FOR EACH ROW EXECUTE FUNCTION finance_transaction_guard();
    """,
    # Payments: immutable core, controlled pending reconciliation lifecycle.
    """
    CREATE OR REPLACE FUNCTION finance_payment_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_account RECORD;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Payments cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.cash_account_id IS NULL THEN
                RAISE EXCEPTION 'Payments require a cash account';
            END IF;
            SELECT is_active, currency INTO v_account
              FROM finance_cashaccount
             WHERE id = NEW.cash_account_id;
            IF NOT FOUND OR NOT v_account.is_active OR v_account.currency <> 'TOM' THEN
                RAISE EXCEPTION 'Payments require an active Toman cash account';
            END IF;

            IF NEW.method IN ('cash', 'card_reader', 'bank_transfer') THEN
                IF NEW.status <> 'confirmed'
                   OR NEW.confirmed_at IS NULL
                   OR NEW.paid_at IS NULL
                   OR NEW.confirmed_by_id IS NULL
                   OR NEW.provider <> ''
                   OR NEW.provider_transaction_id <> ''
                   OR NEW.failure_reason <> ''
                   OR NEW.last_reconciled_at IS NOT NULL
                   OR NEW.reconciliation_note <> '' THEN
                    RAISE EXCEPTION 'Manual payments must be inserted confirmed without online reconciliation fields';
                END IF;
            ELSIF NEW.method = 'online_gateway' THEN
                IF NEW.status <> 'pending'
                   OR NEW.confirmed_at IS NOT NULL
                   OR NEW.paid_at IS NOT NULL
                   OR NEW.confirmed_by_id IS NOT NULL
                   OR NEW.failure_reason <> ''
                   OR NEW.last_reconciled_at IS NOT NULL
                   OR NEW.reconciliation_note <> ''
                   OR NEW.provider = ''
                   OR NEW.provider_transaction_id = '' THEN
                    RAISE EXCEPTION 'Online payments must be inserted pending with provider authority';
                END IF;
            ELSE
                RAISE EXCEPTION 'Unsupported payment method';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.payment_number IS DISTINCT FROM OLD.payment_number
           OR NEW.customer_id IS DISTINCT FROM OLD.customer_id
           OR NEW.amount_toman IS DISTINCT FROM OLD.amount_toman
           OR NEW.method IS DISTINCT FROM OLD.method
           OR NEW.cash_account_id IS DISTINCT FROM OLD.cash_account_id
           OR NEW.provider IS DISTINCT FROM OLD.provider
           OR NEW.provider_transaction_id IS DISTINCT FROM OLD.provider_transaction_id
           OR NEW.reference_text IS DISTINCT FROM OLD.reference_text
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.request_id IS DISTINCT FROM OLD.request_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Payment identity and confirmed core fields are immutable';
        END IF;

        IF OLD.status <> 'pending' THEN
            RAISE EXCEPTION 'Only pending payments can change';
        END IF;

        IF NEW.status = 'pending' THEN
            IF NEW.paid_at IS DISTINCT FROM OLD.paid_at
               OR NEW.confirmed_at IS DISTINCT FROM OLD.confirmed_at
               OR NEW.confirmed_by_id IS DISTINCT FROM OLD.confirmed_by_id
               OR NEW.failure_reason IS DISTINCT FROM OLD.failure_reason THEN
                RAISE EXCEPTION 'Pending reconciliation can only update reconciliation metadata';
            END IF;
        ELSIF NEW.status = 'confirmed' THEN
            IF NEW.confirmed_at IS NULL
               OR NEW.paid_at IS NULL
               OR NEW.failure_reason <> '' THEN
                RAISE EXCEPTION 'Confirmed payments require confirmation and payment timestamps';
            END IF;
            SELECT is_active INTO v_account
              FROM finance_cashaccount
             WHERE id = NEW.cash_account_id;
            IF NOT FOUND OR NOT v_account.is_active THEN
                RAISE EXCEPTION 'Confirmed payments require an active cash account';
            END IF;
        ELSIF NEW.status IN ('failed', 'cancelled') THEN
            IF NEW.failure_reason = ''
               OR NEW.confirmed_at IS NOT NULL
               OR NEW.paid_at IS NOT NULL THEN
                RAISE EXCEPTION 'Failed or cancelled payments require a reason and no confirmation timestamps';
            END IF;
        ELSE
            RAISE EXCEPTION 'Invalid payment status transition';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_payment_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON finance_payment
    FOR EACH ROW EXECUTE FUNCTION finance_payment_guard();
    """,
    # Payment allocations: append-only and bounded by payment/order/receivable.
    """
    CREATE OR REPLACE FUNCTION finance_payment_allocation_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_payment RECORD;
        v_order RECORD;
        v_total bigint;
        v_receivable RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Payment allocations are append-only and immutable';
        END IF;

        SELECT status, customer_id, amount_toman INTO v_payment
          FROM finance_payment
         WHERE id = NEW.payment_id
         FOR UPDATE;
        IF NOT FOUND OR v_payment.status <> 'confirmed' THEN
            RAISE EXCEPTION 'Only confirmed payments can be allocated';
        END IF;

        SELECT customer_id, status, currency, grand_total_toman INTO v_order
          FROM orders_order
         WHERE id = NEW.order_id
         FOR UPDATE;
        IF NOT FOUND
           OR v_order.customer_id IS DISTINCT FROM v_payment.customer_id
           OR v_order.status NOT IN ('awaiting_payment', 'on_hold')
           OR v_order.currency <> 'TOM' THEN
            RAISE EXCEPTION 'Payment allocation requires an active Toman order for the payment customer';
        END IF;

        SELECT COALESCE(SUM(amount_toman), 0) INTO v_total
          FROM finance_paymentallocation
         WHERE payment_id = NEW.payment_id;
        IF v_total + NEW.amount_toman > v_payment.amount_toman THEN
            RAISE EXCEPTION 'Payment allocations cannot exceed the payment amount';
        END IF;

        SELECT COALESCE(SUM(amount_toman), 0) INTO v_total
          FROM finance_paymentallocation
         WHERE order_id = NEW.order_id;
        IF v_total + NEW.amount_toman > v_order.grand_total_toman THEN
            RAISE EXCEPTION 'Payment allocations cannot exceed the order grand total';
        END IF;

        SELECT original_amount_toman, paid_amount_toman INTO v_receivable
          FROM finance_customerreceivable
         WHERE order_id = NEW.order_id
         LIMIT 1;
        IF FOUND
           AND v_receivable.paid_amount_toman + NEW.amount_toman > v_receivable.original_amount_toman THEN
            RAISE EXCEPTION 'Payment allocation exceeds the receivable outstanding amount';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_payment_allocation_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON finance_paymentallocation
    FOR EACH ROW EXECUTE FUNCTION finance_payment_allocation_guard();
    """,
    # Refunds: append-only and bounded by the confirmed payment remainder.
    """
    CREATE OR REPLACE FUNCTION finance_refund_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_payment RECORD;
        v_account RECORD;
        v_total bigint;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Refunds are append-only and immutable';
        END IF;

        SELECT status, customer_id, amount_toman INTO v_payment
          FROM finance_payment
         WHERE id = NEW.payment_id
         FOR UPDATE;
        IF NOT FOUND
           OR v_payment.status <> 'confirmed'
           OR v_payment.customer_id IS DISTINCT FROM NEW.customer_id THEN
            RAISE EXCEPTION 'Refunds require a confirmed payment for the same customer';
        END IF;

        SELECT COALESCE(SUM(amount_toman), 0) INTO v_total
          FROM finance_refund
         WHERE payment_id = NEW.payment_id;
        IF v_total + NEW.amount_toman > v_payment.amount_toman THEN
            RAISE EXCEPTION 'Refund exceeds the refundable payment remainder';
        END IF;

        SELECT is_active, currency INTO v_account
          FROM finance_cashaccount
         WHERE id = NEW.cash_account_id;
        IF NOT FOUND OR NOT v_account.is_active OR v_account.currency <> 'TOM' THEN
            RAISE EXCEPTION 'Refunds require an active Toman cash account';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_refund_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON finance_refund
    FOR EACH ROW EXECUTE FUNCTION finance_refund_guard();
    """,
    # Customer invoices: append-only snapshot matching the order header.
    """
    CREATE OR REPLACE FUNCTION finance_invoice_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_order RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Customer invoices are append-only and immutable';
        END IF;

        SELECT customer_id, subtotal_toman, adjustments_total_toman,
               grand_total_toman, currency
          INTO v_order
          FROM orders_order
         WHERE id = NEW.order_id;
        IF NOT FOUND
           OR v_order.customer_id IS DISTINCT FROM NEW.customer_id
           OR v_order.subtotal_toman IS DISTINCT FROM NEW.subtotal_toman
           OR v_order.adjustments_total_toman IS DISTINCT FROM NEW.adjustments_total_toman
           OR v_order.grand_total_toman IS DISTINCT FROM NEW.grand_total_toman
           OR v_order.currency <> 'TOM'
           OR NEW.currency <> 'TOM' THEN
            RAISE EXCEPTION 'Customer invoice must snapshot the order customer and exact Toman totals';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_invoice_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON finance_invoice
    FOR EACH ROW EXECUTE FUNCTION finance_invoice_guard();
    """,
    # Invoice items: append-only snapshot linked to the invoice order.
    """
    CREATE OR REPLACE FUNCTION finance_invoice_item_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_invoice_order uuid;
        v_item RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Invoice items are append-only and immutable';
        END IF;

        SELECT order_id INTO v_invoice_order
          FROM finance_invoice
         WHERE id = NEW.invoice_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Invoice item requires an existing invoice';
        END IF;

        IF NEW.order_item_id IS NOT NULL THEN
            SELECT oi.order_id, oi.quantity, oi.line_total_toman
              INTO v_item
              FROM orders_orderitem oi
              JOIN orders_orderrevision r ON r.id = oi.revision_id
             WHERE oi.id = NEW.order_item_id
               AND oi.order_id = v_invoice_order
               AND r.order_id = v_invoice_order;
            IF NOT FOUND
               OR NEW.quantity IS DISTINCT FROM v_item.quantity
               OR NEW.line_total_toman IS DISTINCT FROM v_item.line_total_toman THEN
                RAISE EXCEPTION 'Invoice item must snapshot the order item quantity and line total';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_invoice_item_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON finance_invoiceitem
    FOR EACH ROW EXECUTE FUNCTION finance_invoice_item_guard();
    """,
    # Customer receivables: single per order, controlled payment updates.
    """
    CREATE OR REPLACE FUNCTION finance_receivable_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_invoice RECORD;
        v_allocated bigint;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Customer receivables cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            SELECT order_id, customer_id, grand_total_toman INTO v_invoice
              FROM finance_invoice
             WHERE id = NEW.invoice_id;
            IF NOT FOUND
               OR v_invoice.order_id IS DISTINCT FROM NEW.order_id
               OR v_invoice.customer_id IS DISTINCT FROM NEW.customer_id
               OR v_invoice.grand_total_toman IS DISTINCT FROM NEW.original_amount_toman THEN
                RAISE EXCEPTION 'Customer receivable must match its invoice order, customer and total';
            END IF;
            IF EXISTS (
                SELECT 1 FROM finance_customerreceivable r
                 WHERE r.order_id = NEW.order_id
            ) THEN
                RAISE EXCEPTION 'An order can have only one customer receivable';
            END IF;
            SELECT COALESCE(SUM(amount_toman), 0) INTO v_allocated
              FROM finance_paymentallocation
             WHERE order_id = NEW.order_id;
            IF NEW.paid_amount_toman IS DISTINCT FROM v_allocated THEN
                RAISE EXCEPTION 'Customer receivable paid amount must equal recorded order allocations';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.invoice_id IS DISTINCT FROM OLD.invoice_id
           OR NEW.order_id IS DISTINCT FROM OLD.order_id
           OR NEW.customer_id IS DISTINCT FROM OLD.customer_id
           OR NEW.original_amount_toman IS DISTINCT FROM OLD.original_amount_toman
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Customer receivable identity is immutable';
        END IF;
        IF NEW.paid_amount_toman < OLD.paid_amount_toman THEN
            RAISE EXCEPTION 'Customer receivable paid amount cannot decrease';
        END IF;
        SELECT COALESCE(SUM(amount_toman), 0) INTO v_allocated
          FROM finance_paymentallocation
         WHERE order_id = NEW.order_id;
        IF NEW.paid_amount_toman IS DISTINCT FROM v_allocated THEN
            RAISE EXCEPTION 'Customer receivable paid amount must equal recorded order allocations';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_receivable_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON finance_customerreceivable
    FOR EACH ROW EXECUTE FUNCTION finance_receivable_guard();
    """,
    # Expenses: append-only and require an active Toman cash account.
    """
    CREATE OR REPLACE FUNCTION finance_expense_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_account RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Expenses are append-only and immutable';
        END IF;
        SELECT is_active, currency INTO v_account
          FROM finance_cashaccount
         WHERE id = NEW.cash_account_id;
        IF NOT FOUND OR NOT v_account.is_active OR v_account.currency <> 'TOM' THEN
            RAISE EXCEPTION 'Expenses require an active Toman cash account';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_expense_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON finance_expense
    FOR EACH ROW EXECUTE FUNCTION finance_expense_guard();
    """,
    # Credit ledger: append-only manual entries.
    """
    CREATE OR REPLACE FUNCTION finance_credit_ledger_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Credit ledger entries are append-only and immutable';
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_credit_ledger_guard_trg
    BEFORE UPDATE OR DELETE ON finance_creditledger
    FOR EACH ROW EXECUTE FUNCTION finance_credit_ledger_guard();
    """,
    # Supplier payables: created from supplier invoices, controlled paid updates.
    """
    CREATE OR REPLACE FUNCTION finance_supplier_payable_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_invoice RECORD;
        v_paid bigint;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Supplier payables cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            SELECT si.supplier_id, si.supplier_invoice_number, si.amount_toman,
                   s.name AS supplier_name
              INTO v_invoice
              FROM purchasing_supplierinvoice si
              JOIN purchasing_supplier s ON s.id = si.supplier_id
             WHERE si.id = NEW.supplier_invoice_id;
            IF NOT FOUND
               OR v_invoice.supplier_id IS DISTINCT FROM NEW.supplier_id
               OR v_invoice.supplier_invoice_number IS DISTINCT FROM NEW.supplier_invoice_number
               OR v_invoice.amount_toman IS DISTINCT FROM NEW.original_amount_toman
               OR v_invoice.supplier_name IS DISTINCT FROM NEW.supplier_name
               OR NEW.paid_amount_toman <> 0
               OR NEW.outstanding_amount_toman <> NEW.original_amount_toman
               OR NEW.status <> 'open' THEN
                RAISE EXCEPTION 'Supplier payable must match its immutable supplier invoice';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.supplier_id IS DISTINCT FROM OLD.supplier_id
           OR NEW.supplier_name IS DISTINCT FROM OLD.supplier_name
           OR NEW.supplier_invoice_id IS DISTINCT FROM OLD.supplier_invoice_id
           OR NEW.supplier_invoice_number IS DISTINCT FROM OLD.supplier_invoice_number
           OR NEW.original_amount_toman IS DISTINCT FROM OLD.original_amount_toman
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Supplier payable identity is immutable';
        END IF;
        IF NEW.paid_amount_toman < OLD.paid_amount_toman THEN
            RAISE EXCEPTION 'Supplier payable paid amount cannot decrease';
        END IF;
        SELECT COALESCE(SUM(amount_toman), 0) INTO v_paid
          FROM purchasing_supplierpayment
         WHERE supplier_invoice_id = NEW.supplier_invoice_id;
        IF NEW.paid_amount_toman IS DISTINCT FROM v_paid THEN
            RAISE EXCEPTION 'Supplier payable paid amount must equal recorded supplier payments';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_supplier_payable_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON finance_supplierpayable
    FOR EACH ROW EXECUTE FUNCTION finance_supplier_payable_guard();
    """,
    # Idempotency records: append-only.
    """
    CREATE OR REPLACE FUNCTION finance_idempotency_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Finance idempotency records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER finance_idempotency_guard_trg
    BEFORE UPDATE OR DELETE ON finance_financeidempotencyrecord
    FOR EACH ROW EXECUTE FUNCTION finance_idempotency_guard();
    """,
]


REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS finance_idempotency_guard_trg ON finance_financeidempotencyrecord;",
    "DROP FUNCTION IF EXISTS finance_idempotency_guard();",
    "DROP TRIGGER IF EXISTS finance_supplier_payable_guard_trg ON finance_supplierpayable;",
    "DROP FUNCTION IF EXISTS finance_supplier_payable_guard();",
    "DROP TRIGGER IF EXISTS finance_credit_ledger_guard_trg ON finance_creditledger;",
    "DROP FUNCTION IF EXISTS finance_credit_ledger_guard();",
    "DROP TRIGGER IF EXISTS finance_expense_guard_trg ON finance_expense;",
    "DROP FUNCTION IF EXISTS finance_expense_guard();",
    "DROP TRIGGER IF EXISTS finance_receivable_guard_trg ON finance_customerreceivable;",
    "DROP FUNCTION IF EXISTS finance_receivable_guard();",
    "DROP TRIGGER IF EXISTS finance_invoice_item_guard_trg ON finance_invoiceitem;",
    "DROP FUNCTION IF EXISTS finance_invoice_item_guard();",
    "DROP TRIGGER IF EXISTS finance_invoice_guard_trg ON finance_invoice;",
    "DROP FUNCTION IF EXISTS finance_invoice_guard();",
    "DROP TRIGGER IF EXISTS finance_refund_guard_trg ON finance_refund;",
    "DROP FUNCTION IF EXISTS finance_refund_guard();",
    "DROP TRIGGER IF EXISTS finance_payment_allocation_guard_trg ON finance_paymentallocation;",
    "DROP FUNCTION IF EXISTS finance_payment_allocation_guard();",
    "DROP TRIGGER IF EXISTS finance_payment_guard_trg ON finance_payment;",
    "DROP FUNCTION IF EXISTS finance_payment_guard();",
    "DROP TRIGGER IF EXISTS finance_transaction_guard_trg ON finance_financialtransaction;",
    "DROP FUNCTION IF EXISTS finance_transaction_guard();",
    "DROP TRIGGER IF EXISTS finance_cash_account_guard_trg ON finance_cashaccount;",
    "DROP FUNCTION IF EXISTS finance_cash_account_guard();",
]


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0001_initial"),
        ("purchasing", "0001_initial"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="customerreceivable",
            constraint=models.UniqueConstraint(
                fields=("order",),
                name="finance_receivable_order_unique",
            ),
        ),
        migrations.RunSQL(FORWARD_SQL, REVERSE_SQL),
    ]
