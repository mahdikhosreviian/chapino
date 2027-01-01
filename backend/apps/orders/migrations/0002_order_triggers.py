"""PostgreSQL integrity triggers for the Orders domain.

These triggers are the database backstop for immutability, append-only history,
no hard deletion, quote reuse prevention, snapshot consistency and status
history traceability. Application services enforce permissions, state machine
rules and locking; residual direct-superuser bypass remains documented debt.
"""

from django.db import migrations


FORWARD_SQL = [
    # Order root: no deletion, immutable identity, status changes require history.
    """
    CREATE OR REPLACE FUNCTION orders_order_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Orders cannot be deleted';
        END IF;

        IF NEW.order_number IS DISTINCT FROM OLD.order_number
           OR NEW.customer_id IS DISTINCT FROM OLD.customer_id
           OR NEW.customer_group_id IS DISTINCT FROM OLD.customer_group_id
           OR NEW.currency IS DISTINCT FROM OLD.currency
           OR NEW.created_at IS DISTINCT FROM OLD.created_at
           OR NEW.confirmed_at IS DISTINCT FROM OLD.confirmed_at
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.request_id IS DISTINCT FROM OLD.request_id THEN
            RAISE EXCEPTION 'Order identity, customer, currency and creation metadata are immutable';
        END IF;

        IF NEW.status IS DISTINCT FROM OLD.status THEN
            IF NOT EXISTS (
                SELECT 1
                  FROM orders_orderstatushistory h
                 WHERE h.order_id = NEW.id
                   AND h.sequence = (
                       SELECT MAX(h2.sequence)
                         FROM orders_orderstatushistory h2
                        WHERE h2.order_id = NEW.id
                   )
                   AND h.from_status = OLD.status
                   AND h.to_status = NEW.status
            ) THEN
                RAISE EXCEPTION 'Order status change requires the latest status history row to match';
            END IF;
        END IF;

        IF NEW.current_revision_number IS DISTINCT FROM OLD.current_revision_number THEN
            IF NEW.current_revision_number <> OLD.current_revision_number + 1 THEN
                RAISE EXCEPTION 'Order current revision number can only advance by one';
            END IF;
            IF NOT EXISTS (
                SELECT 1
                  FROM orders_orderrevision r
                 WHERE r.order_id = NEW.id
                   AND r.revision_number = NEW.current_revision_number
            ) THEN
                RAISE EXCEPTION 'Order current revision must reference an existing revision row';
            END IF;
        END IF;

        IF NEW.subtotal_toman IS DISTINCT FROM OLD.subtotal_toman
           OR NEW.adjustments_total_toman IS DISTINCT FROM OLD.adjustments_total_toman
           OR NEW.grand_total_toman IS DISTINCT FROM OLD.grand_total_toman THEN
            IF NEW.current_revision_number IS NOT DISTINCT FROM OLD.current_revision_number THEN
                RAISE EXCEPTION 'Order totals can only change with a new revision';
            END IF;
            IF NOT EXISTS (
                SELECT 1
                  FROM orders_orderrevision r
                 WHERE r.order_id = NEW.id
                   AND r.revision_number = NEW.current_revision_number
                   AND r.source_quote_id IS NOT NULL
                   AND (r.snapshot->'totals'->>'subtotal_toman')::bigint = NEW.subtotal_toman
                   AND (r.snapshot->'totals'->>'adjustments_total_toman')::bigint = NEW.adjustments_total_toman
                   AND (r.snapshot->'totals'->>'grand_total_toman')::bigint = NEW.grand_total_toman
            ) THEN
                RAISE EXCEPTION 'Order total changes require a matching priced revision snapshot';
            END IF;
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER orders_order_guard_trg
    BEFORE UPDATE OR DELETE ON orders_order
    FOR EACH ROW EXECUTE FUNCTION orders_order_guard();
    """,
    """
    CREATE OR REPLACE FUNCTION orders_order_history_consistency()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        latest_status text;
    BEGIN
        SELECT h.to_status INTO latest_status
          FROM orders_orderstatushistory h
         WHERE h.order_id = NEW.id
         ORDER BY h.sequence DESC
         LIMIT 1;
        IF latest_status IS NULL THEN
            RAISE EXCEPTION 'Every order requires status history';
        END IF;
        IF latest_status IS DISTINCT FROM NEW.status THEN
            RAISE EXCEPTION 'Order status must match its latest status history at commit';
        END IF;
        RETURN NULL;
    END;
    $$;
    """,
    """
    CREATE CONSTRAINT TRIGGER orders_order_history_consistency_trg
    AFTER INSERT OR UPDATE ON orders_order
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION orders_order_history_consistency();
    """,
    # Order source: append-only and quote must be accepted.
    """
    CREATE OR REPLACE FUNCTION orders_source_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        quote_status text;
        quote_customer uuid;
        order_customer uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Order sources cannot be deleted';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'Order sources are immutable';
        END IF;

        SELECT status, customer_id INTO quote_status, quote_customer
          FROM pricing_pricequote
         WHERE id = NEW.quote_id;
        IF quote_status IS DISTINCT FROM 'accepted' THEN
            RAISE EXCEPTION 'An order source quote must be accepted';
        END IF;
        SELECT customer_id INTO order_customer
          FROM orders_order
         WHERE id = NEW.order_id;
        IF quote_customer IS DISTINCT FROM order_customer THEN
            RAISE EXCEPTION 'An order source quote must belong to the order customer';
        END IF;

        IF EXISTS (
            SELECT 1
              FROM orders_orderrevision r
             WHERE r.source_quote_id = NEW.quote_id
               AND NOT (
                   r.order_id = NEW.order_id
                   AND r.revision_number = 1
               )
        ) THEN
            RAISE EXCEPTION 'A quote cannot be reused across orders or revisions';
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER orders_source_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON orders_ordersource
    FOR EACH ROW EXECUTE FUNCTION orders_source_guard();
    """,
    # Revision: immutable, quote reuse prevention and previous revision consistency.
    """
    CREATE OR REPLACE FUNCTION orders_revision_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        quote_status text;
        quote_customer uuid;
        order_customer uuid;
        prev_order uuid;
        prev_number integer;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Order revisions cannot be deleted';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'Order revisions are immutable';
        END IF;

        IF NEW.previous_revision_id IS NOT NULL THEN
            SELECT order_id, revision_number
              INTO prev_order, prev_number
              FROM orders_orderrevision
             WHERE id = NEW.previous_revision_id;
            IF prev_order IS DISTINCT FROM NEW.order_id
               OR prev_number IS DISTINCT FROM (NEW.revision_number - 1) THEN
                RAISE EXCEPTION 'Previous revision must be the immediately prior revision of the same order';
            END IF;
        END IF;

        SELECT customer_id INTO order_customer
          FROM orders_order
         WHERE id = NEW.order_id;

        IF NEW.source_quote_id IS NOT NULL THEN
            SELECT status, customer_id INTO quote_status, quote_customer
              FROM pricing_pricequote
             WHERE id = NEW.source_quote_id;
            IF quote_status IS DISTINCT FROM 'accepted' THEN
                RAISE EXCEPTION 'An order revision source quote must be accepted';
            END IF;
            IF quote_customer IS DISTINCT FROM order_customer THEN
                RAISE EXCEPTION 'An order revision quote must belong to the order customer';
            END IF;

            IF NEW.revision_number = 1 THEN
                IF NOT EXISTS (
                    SELECT 1
                      FROM orders_ordersource s
                     WHERE s.order_id = NEW.order_id
                       AND s.quote_id = NEW.source_quote_id
                ) THEN
                    RAISE EXCEPTION 'Initial revision quote must match the order source quote';
                END IF;
            ELSE
                IF EXISTS (
                    SELECT 1
                      FROM orders_ordersource s
                     WHERE s.quote_id = NEW.source_quote_id
                ) THEN
                    RAISE EXCEPTION 'A quote used by an order source cannot be reused by a later revision';
                END IF;
                IF EXISTS (
                    SELECT 1
                      FROM orders_orderrevision r
                     WHERE r.source_quote_id = NEW.source_quote_id
                       AND r.id <> NEW.id
                ) THEN
                    RAISE EXCEPTION 'A quote cannot be reused across revisions';
                END IF;
            END IF;
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER orders_revision_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON orders_orderrevision
    FOR EACH ROW EXECUTE FUNCTION orders_revision_guard();
    """,
    # Items: immutable, order/revision consistency.
    """
    CREATE OR REPLACE FUNCTION orders_item_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        rev_order uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Order items cannot be deleted';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'Order items are immutable';
        END IF;

        SELECT order_id INTO rev_order
          FROM orders_orderrevision
         WHERE id = NEW.revision_id;
        IF rev_order IS DISTINCT FROM NEW.order_id THEN
            RAISE EXCEPTION 'An order item must belong to its revision order';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER orders_item_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON orders_orderitem
    FOR EACH ROW EXECUTE FUNCTION orders_item_guard();
    """,
    # Contact and address snapshots: immutable, consistent ownership.
    """
    CREATE OR REPLACE FUNCTION orders_snapshot_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        rev_order uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Order snapshots cannot be deleted';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'Order snapshots are immutable';
        END IF;

        SELECT order_id INTO rev_order
          FROM orders_orderrevision
         WHERE id = NEW.revision_id;
        IF rev_order IS DISTINCT FROM NEW.order_id THEN
            RAISE EXCEPTION 'An order snapshot must belong to its revision order';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER orders_contact_snapshot_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON orders_ordercontactsnapshot
    FOR EACH ROW EXECUTE FUNCTION orders_snapshot_guard();
    """,
    """
    CREATE TRIGGER orders_address_snapshot_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON orders_orderaddresssnapshot
    FOR EACH ROW EXECUTE FUNCTION orders_snapshot_guard();
    """,
    # Deferred revision completeness: contact always, address for delivery.
    """
    CREATE OR REPLACE FUNCTION orders_revision_snapshot_complete()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1
              FROM orders_ordercontactsnapshot c
             WHERE c.revision_id = NEW.id
        ) THEN
            RAISE EXCEPTION 'Every order revision requires a contact snapshot';
        END IF;
        IF NEW.fulfillment_mode = 'delivery'
           AND NOT EXISTS (
               SELECT 1
                 FROM orders_orderaddresssnapshot a
                WHERE a.revision_id = NEW.id
           ) THEN
            RAISE EXCEPTION 'Delivery order revisions require an address snapshot';
        END IF;
        RETURN NULL;
    END;
    $$;
    """,
    """
    CREATE CONSTRAINT TRIGGER orders_revision_snapshot_complete_trg
    AFTER INSERT ON orders_orderrevision
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION orders_revision_snapshot_complete();
    """,
    # Status history: append-only and sequence/from-status consistency.
    """
    CREATE OR REPLACE FUNCTION orders_status_history_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        current_status text;
        next_sequence integer;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Order status history is append-only';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'Order status history is append-only';
        END IF;

        SELECT status INTO current_status
          FROM orders_order
         WHERE id = NEW.order_id;
        SELECT COALESCE(MAX(sequence), 0) + 1 INTO next_sequence
          FROM orders_orderstatushistory
         WHERE order_id = NEW.order_id;

        IF NEW.sequence <> next_sequence THEN
            RAISE EXCEPTION 'Order status history sequence must be contiguous';
        END IF;

        IF NEW.sequence = 1 THEN
            IF NEW.from_status IS NOT NULL THEN
                RAISE EXCEPTION 'Initial status history must have null from_status';
            END IF;
            IF NEW.to_status IS DISTINCT FROM current_status THEN
                RAISE EXCEPTION 'Initial status history must match the order status';
            END IF;
        ELSE
            IF NEW.from_status IS DISTINCT FROM current_status THEN
                RAISE EXCEPTION 'Status history from_status must match the current order status';
            END IF;
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER orders_status_history_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON orders_orderstatushistory
    FOR EACH ROW EXECUTE FUNCTION orders_status_history_guard();
    """,
    # Events: append-only with contiguous sequence.
    """
    CREATE OR REPLACE FUNCTION orders_event_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        next_sequence integer;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Order events are append-only';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'Order events are append-only';
        END IF;
        SELECT COALESCE(MAX(sequence), 0) + 1 INTO next_sequence
          FROM orders_orderevent
         WHERE order_id = NEW.order_id;
        IF NEW.sequence <> next_sequence THEN
            RAISE EXCEPTION 'Order event sequence must be contiguous';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER orders_event_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON orders_orderevent
    FOR EACH ROW EXECUTE FUNCTION orders_event_guard();
    """,
    # Notes: append-only.
    """
    CREATE OR REPLACE FUNCTION orders_note_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'INSERT' THEN
            IF char_length(NEW.body) < 1 OR char_length(NEW.body) > 4000 THEN
                RAISE EXCEPTION 'Order note body must be between 1 and 4000 characters';
            END IF;
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'Order notes are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER orders_note_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON orders_ordernote
    FOR EACH ROW EXECUTE FUNCTION orders_note_guard();
    """,
    # Cancellation requests: insert consistency and terminal immutability.
    """
    CREATE OR REPLACE FUNCTION orders_cancellation_request_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        order_status text;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Order cancellation requests cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            SELECT status INTO order_status
              FROM orders_order
             WHERE id = NEW.order_id;
            IF order_status NOT IN ('awaiting_payment', 'on_hold') THEN
                RAISE EXCEPTION 'Cancellation can only be requested in an eligible pre-production status';
            END IF;
            IF NEW.previous_order_status IS DISTINCT FROM order_status THEN
                RAISE EXCEPTION 'Cancellation previous status must match the current order status';
            END IF;
            IF NEW.status <> 'pending' THEN
                RAISE EXCEPTION 'Cancellation requests must be created pending';
            END IF;
            RETURN NEW;
        END IF;

        IF OLD.status <> 'pending' THEN
            RAISE EXCEPTION 'Decided cancellation requests are immutable';
        END IF;
        IF NEW.status NOT IN ('approved', 'rejected', 'withdrawn') THEN
            RAISE EXCEPTION 'Invalid cancellation request transition';
        END IF;
        SELECT status INTO order_status
          FROM orders_order
         WHERE id = NEW.order_id;
        IF order_status IS DISTINCT FROM 'cancellation_requested' THEN
            RAISE EXCEPTION 'Cancellation decisions require the order to be awaiting cancellation review';
        END IF;
        IF NEW.order_id IS DISTINCT FROM OLD.order_id
           OR NEW.requester_id IS DISTINCT FROM OLD.requester_id
           OR NEW.initiated_by_staff IS DISTINCT FROM OLD.initiated_by_staff
           OR NEW.reason IS DISTINCT FROM OLD.reason
           OR NEW.previous_order_status IS DISTINCT FROM OLD.previous_order_status
           OR NEW.created_at IS DISTINCT FROM OLD.created_at
           OR NEW.request_id IS DISTINCT FROM OLD.request_id THEN
            RAISE EXCEPTION 'Cancellation request identity and reason are immutable';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER orders_cancellation_request_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON orders_ordercancellationrequest
    FOR EACH ROW EXECUTE FUNCTION orders_cancellation_request_guard();
    """,
    # Idempotency records: append-only.
    """
    CREATE OR REPLACE FUNCTION orders_idempotency_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Order idempotency records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER orders_idempotency_guard_trg
    BEFORE UPDATE OR DELETE ON orders_orderidempotencyrecord
    FOR EACH ROW EXECUTE FUNCTION orders_idempotency_guard();
    """,
]


REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS orders_order_guard_trg ON orders_order;",
    "DROP TRIGGER IF EXISTS orders_order_history_consistency_trg ON orders_order;",
    "DROP TRIGGER IF EXISTS orders_source_guard_trg ON orders_ordersource;",
    "DROP TRIGGER IF EXISTS orders_revision_guard_trg ON orders_orderrevision;",
    "DROP TRIGGER IF EXISTS orders_item_guard_trg ON orders_orderitem;",
    "DROP TRIGGER IF EXISTS orders_contact_snapshot_guard_trg ON orders_ordercontactsnapshot;",
    "DROP TRIGGER IF EXISTS orders_address_snapshot_guard_trg ON orders_orderaddresssnapshot;",
    "DROP TRIGGER IF EXISTS orders_revision_snapshot_complete_trg ON orders_orderrevision;",
    "DROP TRIGGER IF EXISTS orders_status_history_guard_trg ON orders_orderstatushistory;",
    "DROP TRIGGER IF EXISTS orders_event_guard_trg ON orders_orderevent;",
    "DROP TRIGGER IF EXISTS orders_note_guard_trg ON orders_ordernote;",
    "DROP TRIGGER IF EXISTS orders_cancellation_request_guard_trg ON orders_ordercancellationrequest;",
    "DROP TRIGGER IF EXISTS orders_idempotency_guard_trg ON orders_orderidempotencyrecord;",
    "DROP FUNCTION IF EXISTS orders_order_guard();",
    "DROP FUNCTION IF EXISTS orders_order_history_consistency();",
    "DROP FUNCTION IF EXISTS orders_source_guard();",
    "DROP FUNCTION IF EXISTS orders_revision_guard();",
    "DROP FUNCTION IF EXISTS orders_item_guard();",
    "DROP FUNCTION IF EXISTS orders_snapshot_guard();",
    "DROP FUNCTION IF EXISTS orders_revision_snapshot_complete();",
    "DROP FUNCTION IF EXISTS orders_status_history_guard();",
    "DROP FUNCTION IF EXISTS orders_event_guard();",
    "DROP FUNCTION IF EXISTS orders_note_guard();",
    "DROP FUNCTION IF EXISTS orders_cancellation_request_guard();",
    "DROP FUNCTION IF EXISTS orders_idempotency_guard();",
]


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0001_initial"),
        ("pricing", "0003_alter_pricequote_options_and_more"),
        ("customers", "0002_seed_customer_groups"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
