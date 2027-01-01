"""PostgreSQL integrity triggers for the Sprint 7 Delivery domain.

These triggers are the database backstop for immutable shipment/address/item
snapshots, controlled shipment lifecycle transitions, dispatch/confirmation
linkage, one-way delivery completion and append-only idempotency records.
Application services enforce permissions, locking, production readiness and
audit.
"""

from django.db import migrations


FORWARD_SQL = [
    # Shipping providers: no delete, immutable identity.
    """
    CREATE OR REPLACE FUNCTION delivery_provider_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Shipping providers cannot be deleted';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.code IS DISTINCT FROM OLD.code
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'Shipping provider code is immutable';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER delivery_provider_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON delivery_shippingprovider
    FOR EACH ROW EXECUTE FUNCTION delivery_provider_guard();
    """,
    # Shipping rates: no delete, immutable provider/code.
    """
    CREATE OR REPLACE FUNCTION delivery_rate_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Shipping rates cannot be deleted';
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.provider_id IS DISTINCT FROM OLD.provider_id
               OR NEW.code IS DISTINCT FROM OLD.code
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'Shipping rate provider and code are immutable';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER delivery_rate_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON delivery_shippingrate
    FOR EACH ROW EXECUTE FUNCTION delivery_rate_guard();
    """,
    # Shipments: snapshot identity, controlled lifecycle, dispatch/confirm linkage.
    """
    CREATE OR REPLACE FUNCTION delivery_shipment_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_provider RECORD;
        v_rate RECORD;
        v_delivery RECORD;
        v_confirmed boolean;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Shipments cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'planned'
               OR NEW.dispatched_at IS NOT NULL
               OR NEW.delivered_at IS NOT NULL
               OR NEW.cancelled_at IS NOT NULL
               OR NEW.failure_reason <> ''
               OR NEW.cancellation_reason <> '' THEN
                RAISE EXCEPTION 'New shipments must be planned without lifecycle metadata';
            END IF;
            IF NEW.currency <> 'TOM' THEN
                RAISE EXCEPTION 'Shipments must use Toman currency';
            END IF;
            IF NEW.provider_id IS NOT NULL THEN
                SELECT is_active INTO v_provider
                  FROM delivery_shippingprovider
                 WHERE id = NEW.provider_id;
                IF NOT FOUND OR NOT v_provider.is_active THEN
                    RAISE EXCEPTION 'Shipments require an active shipping provider';
                END IF;
            END IF;
            IF NEW.rate_id IS NOT NULL THEN
                SELECT provider_id, is_active, price_toman INTO v_rate
                  FROM delivery_shippingrate
                 WHERE id = NEW.rate_id;
                IF NOT FOUND
                   OR NOT v_rate.is_active
                   OR v_rate.provider_id IS DISTINCT FROM NEW.provider_id
                   OR v_rate.price_toman IS DISTINCT FROM NEW.shipping_cost_toman THEN
                    RAISE EXCEPTION 'Shipment rate must be active, belong to the provider and match the cost';
                END IF;
            END IF;
            RETURN NEW;
        END IF;

        -- UPDATE
        IF NEW.shipment_number IS DISTINCT FROM OLD.shipment_number
           OR NEW.order_id IS DISTINCT FROM OLD.order_id
           OR NEW.delivery_method IS DISTINCT FROM OLD.delivery_method
           OR NEW.provider_id IS DISTINCT FROM OLD.provider_id
           OR NEW.rate_id IS DISTINCT FROM OLD.rate_id
           OR NEW.shipping_cost_toman IS DISTINCT FROM OLD.shipping_cost_toman
           OR NEW.currency IS DISTINCT FROM OLD.currency
           OR NEW.notes IS DISTINCT FROM OLD.notes
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.request_id IS DISTINCT FROM OLD.request_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Shipment identity and pricing snapshot are immutable';
        END IF;

        IF OLD.status IN ('delivered', 'failed', 'cancelled') THEN
            RAISE EXCEPTION 'Terminal shipments are immutable and cannot be reopened';
        END IF;

        IF OLD.status = 'planned' THEN
            IF NEW.status = 'dispatched' THEN
                IF NEW.dispatched_at IS NULL
                   OR NEW.delivered_at IS NOT NULL
                   OR NEW.cancelled_at IS NOT NULL
                   OR NEW.failure_reason <> ''
                   OR NEW.cancellation_reason <> '' THEN
                    RAISE EXCEPTION 'Dispatched shipments require dispatch metadata only';
                END IF;
                SELECT shipped.dispatched_at, shipped.tracking_code
                  INTO v_delivery
                  FROM delivery_delivery shipped
                 WHERE shipped.shipment_id = NEW.id;
                IF NOT FOUND
                   OR v_delivery.dispatched_at IS DISTINCT FROM NEW.dispatched_at
                   OR v_delivery.tracking_code IS DISTINCT FROM NEW.tracking_code THEN
                    RAISE EXCEPTION 'Shipment dispatch requires a matching delivery record';
                END IF;
            ELSIF NEW.status = 'cancelled' THEN
                IF NEW.cancelled_at IS NULL
                   OR NEW.cancellation_reason = ''
                   OR NEW.dispatched_at IS NOT NULL
                   OR NEW.delivered_at IS NOT NULL
                   OR NEW.failure_reason <> '' THEN
                    RAISE EXCEPTION 'Cancelled shipments require cancellation metadata and no dispatch';
                END IF;
                IF NEW.tracking_code IS DISTINCT FROM OLD.tracking_code THEN
                    RAISE EXCEPTION 'Cancelled shipments cannot change tracking code';
                END IF;
                IF EXISTS (
                    SELECT 1 FROM delivery_delivery d
                     WHERE d.shipment_id = NEW.id
                ) THEN
                    RAISE EXCEPTION 'Dispatched shipments cannot be cancelled';
                END IF;
            ELSE
                RAISE EXCEPTION 'Invalid shipment status transition from planned';
            END IF;
        ELSIF OLD.status = 'dispatched' THEN
            IF NEW.status = 'in_transit' THEN
                IF NEW.dispatched_at IS DISTINCT FROM OLD.dispatched_at
                   OR NEW.delivered_at IS NOT NULL
                   OR NEW.cancelled_at IS NOT NULL
                   OR NEW.failure_reason <> ''
                   OR NEW.cancellation_reason <> '' THEN
                    RAISE EXCEPTION 'In-transit shipments keep dispatch metadata only';
                END IF;
            ELSIF NEW.status = 'delivered' THEN
                IF NEW.delivered_at IS NULL
                   OR NEW.dispatched_at IS DISTINCT FROM OLD.dispatched_at
                   OR NEW.cancelled_at IS NOT NULL
                   OR NEW.failure_reason <> ''
                   OR NEW.cancellation_reason <> ''
                   OR NEW.tracking_code IS DISTINCT FROM OLD.tracking_code THEN
                    RAISE EXCEPTION 'Delivered shipments require delivery metadata only';
                END IF;
                SELECT shipped.delivered_at INTO v_delivery
                  FROM delivery_delivery shipped
                 WHERE shipped.shipment_id = NEW.id;
                IF NOT FOUND OR v_delivery.delivered_at IS DISTINCT FROM NEW.delivered_at THEN
                    RAISE EXCEPTION 'Delivered shipment requires a matching delivery completion';
                END IF;
                SELECT EXISTS (
                    SELECT 1
                      FROM delivery_deliveryconfirmation c
                      JOIN delivery_delivery d ON d.id = c.delivery_id
                     WHERE d.shipment_id = NEW.id
                       AND c.confirmed_at = NEW.delivered_at
                ) INTO v_confirmed;
                IF NOT v_confirmed THEN
                    RAISE EXCEPTION 'Delivered shipment requires a matching delivery confirmation';
                END IF;
            ELSIF NEW.status = 'failed' THEN
                IF NEW.failure_reason = ''
                   OR NEW.dispatched_at IS DISTINCT FROM OLD.dispatched_at
                   OR NEW.delivered_at IS NOT NULL
                   OR NEW.cancelled_at IS NOT NULL
                   OR NEW.cancellation_reason <> ''
                   OR NEW.tracking_code IS DISTINCT FROM OLD.tracking_code THEN
                    RAISE EXCEPTION 'Failed shipments require a failure reason only';
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM delivery_delivery d
                     WHERE d.shipment_id = NEW.id
                ) THEN
                    RAISE EXCEPTION 'Only dispatched shipments can fail';
                END IF;
            ELSE
                RAISE EXCEPTION 'Invalid shipment status transition from dispatched';
            END IF;
        ELSIF OLD.status = 'in_transit' THEN
            IF NEW.status = 'delivered' THEN
                IF NEW.delivered_at IS NULL
                   OR NEW.dispatched_at IS DISTINCT FROM OLD.dispatched_at
                   OR NEW.cancelled_at IS NOT NULL
                   OR NEW.failure_reason <> ''
                   OR NEW.cancellation_reason <> ''
                   OR NEW.tracking_code IS DISTINCT FROM OLD.tracking_code THEN
                    RAISE EXCEPTION 'Delivered shipments require delivery metadata only';
                END IF;
                SELECT shipped.delivered_at INTO v_delivery
                  FROM delivery_delivery shipped
                 WHERE shipped.shipment_id = NEW.id;
                IF NOT FOUND OR v_delivery.delivered_at IS DISTINCT FROM NEW.delivered_at THEN
                    RAISE EXCEPTION 'Delivered shipment requires a matching delivery completion';
                END IF;
                SELECT EXISTS (
                    SELECT 1
                      FROM delivery_deliveryconfirmation c
                      JOIN delivery_delivery d ON d.id = c.delivery_id
                     WHERE d.shipment_id = NEW.id
                       AND c.confirmed_at = NEW.delivered_at
                ) INTO v_confirmed;
                IF NOT v_confirmed THEN
                    RAISE EXCEPTION 'Delivered shipment requires a matching delivery confirmation';
                END IF;
            ELSIF NEW.status = 'failed' THEN
                IF NEW.failure_reason = ''
                   OR NEW.dispatched_at IS DISTINCT FROM OLD.dispatched_at
                   OR NEW.delivered_at IS NOT NULL
                   OR NEW.cancelled_at IS NOT NULL
                   OR NEW.cancellation_reason <> ''
                   OR NEW.tracking_code IS DISTINCT FROM OLD.tracking_code THEN
                    RAISE EXCEPTION 'Failed shipments require a failure reason only';
                END IF;
                IF NOT EXISTS (
                    SELECT 1 FROM delivery_delivery d
                     WHERE d.shipment_id = NEW.id
                ) THEN
                    RAISE EXCEPTION 'Only dispatched shipments can fail';
                END IF;
            ELSE
                RAISE EXCEPTION 'Invalid shipment status transition from in_transit';
            END IF;
        ELSE
            RAISE EXCEPTION 'Invalid shipment status transition';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER delivery_shipment_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON delivery_shipment
    FOR EACH ROW EXECUTE FUNCTION delivery_shipment_guard();
    """,
    # Shipment items: append-only snapshot of the order current revision.
    """
    CREATE OR REPLACE FUNCTION delivery_shipment_item_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_shipment RECORD;
        v_item RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Shipment items are append-only and immutable';
        END IF;

        SELECT status, order_id INTO v_shipment
          FROM delivery_shipment
         WHERE id = NEW.shipment_id;
        IF NOT FOUND OR v_shipment.status <> 'planned' THEN
            RAISE EXCEPTION 'Shipment items can only be added to planned shipments';
        END IF;

        SELECT order_id, line_number, quantity INTO v_item
          FROM orders_orderitem
         WHERE id = NEW.order_item_id;
        IF NOT FOUND
           OR v_item.order_id IS DISTINCT FROM v_shipment.order_id
           OR v_item.line_number IS DISTINCT FROM NEW.line_number
           OR v_item.quantity IS DISTINCT FROM NEW.quantity THEN
            RAISE EXCEPTION 'Shipment item must snapshot an order item of the shipment order';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER delivery_shipment_item_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON delivery_shipmentitem
    FOR EACH ROW EXECUTE FUNCTION delivery_shipment_item_guard();
    """,
    # Address snapshots: append-only and only for dispatched-capable shipments.
    """
    CREATE OR REPLACE FUNCTION delivery_address_snapshot_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_shipment RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Delivery address snapshots are append-only and immutable';
        END IF;
        SELECT status, delivery_method INTO v_shipment
          FROM delivery_shipment
         WHERE id = NEW.shipment_id;
        IF NOT FOUND
           OR v_shipment.status <> 'planned'
           OR v_shipment.delivery_method NOT IN ('courier', 'freight') THEN
            RAISE EXCEPTION 'Delivery address snapshots require a planned courier or freight shipment';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER delivery_address_snapshot_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON delivery_deliveryaddresssnapshot
    FOR EACH ROW EXECUTE FUNCTION delivery_address_snapshot_guard();
    """,
    # Delivery dispatch records: created for planned shipments, one-way completion.
    """
    CREATE OR REPLACE FUNCTION delivery_record_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_shipment RECORD;
        v_confirmed boolean;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Delivery records cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            SELECT status INTO v_shipment
              FROM delivery_shipment
             WHERE id = NEW.shipment_id;
            IF NOT FOUND OR v_shipment.status <> 'planned' THEN
                RAISE EXCEPTION 'Delivery records require a planned shipment';
            END IF;
            IF NEW.dispatched_at IS NULL OR NEW.delivered_at IS NOT NULL THEN
                RAISE EXCEPTION 'New delivery records must carry dispatch metadata only';
            END IF;
            IF EXISTS (
                SELECT 1 FROM delivery_delivery d
                 WHERE d.shipment_id = NEW.shipment_id
            ) THEN
                RAISE EXCEPTION 'A shipment can have only one delivery record';
            END IF;
            RETURN NEW;
        END IF;

        -- UPDATE: only delivered_at may be set once.
        IF NEW.shipment_id IS DISTINCT FROM OLD.shipment_id
           OR NEW.responsible_person_name IS DISTINCT FROM OLD.responsible_person_name
           OR NEW.tracking_code IS DISTINCT FROM OLD.tracking_code
           OR NEW.dispatched_at IS DISTINCT FROM OLD.dispatched_at
           OR NEW.notes IS DISTINCT FROM OLD.notes
           OR NEW.dispatched_by_id IS DISTINCT FROM OLD.dispatched_by_id
           OR NEW.request_id IS DISTINCT FROM OLD.request_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Delivery dispatch record identity is immutable';
        END IF;
        IF OLD.delivered_at IS NOT NULL OR NEW.delivered_at IS NULL THEN
            RAISE EXCEPTION 'Delivery completion can only be recorded once';
        END IF;
        IF NEW.delivered_at < NEW.dispatched_at THEN
            RAISE EXCEPTION 'Delivery completion cannot precede dispatch';
        END IF;
        SELECT EXISTS (
            SELECT 1
              FROM delivery_deliveryconfirmation c
              JOIN delivery_delivery d ON d.id = c.delivery_id
              JOIN delivery_shipment s ON s.id = d.shipment_id
             WHERE d.id = NEW.id
               AND c.confirmed_at = NEW.delivered_at
               AND s.status IN ('dispatched', 'in_transit')
        ) INTO v_confirmed;
        IF NOT v_confirmed THEN
            RAISE EXCEPTION 'Delivery completion requires a matching confirmation for an active shipment';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER delivery_record_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON delivery_delivery
    FOR EACH ROW EXECUTE FUNCTION delivery_record_guard();
    """,
    # Delivery confirmations: append-only, linked to an active delivery.
    """
    CREATE OR REPLACE FUNCTION delivery_confirmation_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_delivery RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Delivery confirmations are append-only and immutable';
        END IF;

        SELECT d.delivered_at, d.dispatched_at, s.status
          INTO v_delivery
          FROM delivery_delivery d
          JOIN delivery_shipment s ON s.id = d.shipment_id
         WHERE d.id = NEW.delivery_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Delivery confirmation requires an existing delivery record';
        END IF;
        IF v_delivery.delivered_at IS NOT NULL THEN
            RAISE EXCEPTION 'Delivery confirmation can only be recorded once';
        END IF;
        IF v_delivery.status NOT IN ('dispatched', 'in_transit') THEN
            RAISE EXCEPTION 'Delivery confirmation requires a dispatched or in-transit shipment';
        END IF;
        IF NEW.confirmed_at IS NULL OR NEW.confirmed_at < v_delivery.dispatched_at THEN
            RAISE EXCEPTION 'Delivery confirmation cannot precede dispatch';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER delivery_confirmation_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON delivery_deliveryconfirmation
    FOR EACH ROW EXECUTE FUNCTION delivery_confirmation_guard();
    """,
    # Idempotency records: append-only.
    """
    CREATE OR REPLACE FUNCTION delivery_idempotency_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Delivery idempotency records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER delivery_idempotency_guard_trg
    BEFORE UPDATE OR DELETE ON delivery_deliveryidempotencyrecord
    FOR EACH ROW EXECUTE FUNCTION delivery_idempotency_guard();
    """,
]


REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS delivery_idempotency_guard_trg ON delivery_deliveryidempotencyrecord;",
    "DROP FUNCTION IF EXISTS delivery_idempotency_guard();",
    "DROP TRIGGER IF EXISTS delivery_confirmation_guard_trg ON delivery_deliveryconfirmation;",
    "DROP FUNCTION IF EXISTS delivery_confirmation_guard();",
    "DROP TRIGGER IF EXISTS delivery_record_guard_trg ON delivery_delivery;",
    "DROP FUNCTION IF EXISTS delivery_record_guard();",
    "DROP TRIGGER IF EXISTS delivery_address_snapshot_guard_trg ON delivery_deliveryaddresssnapshot;",
    "DROP FUNCTION IF EXISTS delivery_address_snapshot_guard();",
    "DROP TRIGGER IF EXISTS delivery_shipment_item_guard_trg ON delivery_shipmentitem;",
    "DROP FUNCTION IF EXISTS delivery_shipment_item_guard();",
    "DROP TRIGGER IF EXISTS delivery_shipment_guard_trg ON delivery_shipment;",
    "DROP FUNCTION IF EXISTS delivery_shipment_guard();",
    "DROP TRIGGER IF EXISTS delivery_rate_guard_trg ON delivery_shippingrate;",
    "DROP FUNCTION IF EXISTS delivery_rate_guard();",
    "DROP TRIGGER IF EXISTS delivery_provider_guard_trg ON delivery_shippingprovider;",
    "DROP FUNCTION IF EXISTS delivery_provider_guard();",
]


class Migration(migrations.Migration):

    dependencies = [
        ("delivery", "0001_initial"),
        ("orders", "0004_pickup_address_consistency"),
    ]

    operations = [
        migrations.RunSQL(FORWARD_SQL, REVERSE_SQL),
    ]
