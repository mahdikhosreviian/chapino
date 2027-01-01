"""PostgreSQL integrity triggers for the Sprint 6 Inventory domain.

These triggers are the database backstop for the immutable stock ledger
(sequence/balance continuity, no update/delete), lot/material consistency,
reservation bounds and status invariants, stock count consistency, adjustment
and usage linkage and idempotency record immutability. Application services
enforce permissions, locking, idempotency and audit.
"""

from django.db import migrations


FORWARD_SQL = [
    # Stock movements: append-only, continuous sequence and balance, lot rules.
    """
    CREATE OR REPLACE FUNCTION inventory_movement_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        prev_seq integer;
        prev_balance numeric;
        lot_material uuid;
        tracked boolean;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Stock movements are append-only and cannot be modified or deleted';
        END IF;

        IF NEW.lot_id IS NOT NULL THEN
            SELECT material_id INTO lot_material
              FROM inventory_materiallot
             WHERE id = NEW.lot_id;
            IF lot_material IS NULL OR lot_material IS DISTINCT FROM NEW.material_id THEN
                RAISE EXCEPTION 'Stock movement lot must belong to the movement material';
            END IF;
        END IF;

        SELECT is_lot_tracked INTO tracked
          FROM inventory_material
         WHERE id = NEW.material_id;
        IF tracked IS NULL THEN
            RAISE EXCEPTION 'Stock movement material does not exist';
        END IF;
        IF tracked AND NEW.lot_id IS NULL THEN
            RAISE EXCEPTION 'Tracked materials require a lot on stock movements';
        END IF;

        SELECT sequence_number, balance_after INTO prev_seq, prev_balance
          FROM inventory_stockmovement
         WHERE material_id = NEW.material_id
           AND location_id = NEW.location_id
         ORDER BY sequence_number DESC
         LIMIT 1;
        IF prev_seq IS NULL THEN
            IF NEW.sequence_number <> 1 THEN
                RAISE EXCEPTION 'First stock movement must have sequence number 1';
            END IF;
            IF NEW.balance_after <> NEW.quantity_delta THEN
                RAISE EXCEPTION 'First stock movement balance must equal its delta';
            END IF;
        ELSE
            IF NEW.sequence_number <> prev_seq + 1 THEN
                RAISE EXCEPTION 'Stock movement sequence must be continuous';
            END IF;
            IF NEW.balance_after <> prev_balance + NEW.quantity_delta THEN
                RAISE EXCEPTION 'Stock movement balance must equal previous balance plus delta';
            END IF;
        END IF;

        IF NEW.balance_after < 0 THEN
            RAISE EXCEPTION 'Stock balance cannot be negative';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER inventory_movement_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON inventory_stockmovement
    FOR EACH ROW EXECUTE FUNCTION inventory_movement_guard();
    """,
    # Reservations: active start, availability bound, monotonic consumption /
    # release and status invariants, no delete.
    """
    CREATE OR REPLACE FUNCTION inventory_reservation_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        physical numeric;
        reserved numeric;
        lot_material uuid;
        tracked boolean;
        remaining numeric;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Stock reservations cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'active'
               OR NEW.quantity_consumed <> 0
               OR NEW.quantity_released <> 0
               OR NEW.released_by_id IS NOT NULL
               OR NEW.released_at IS NOT NULL
               OR NEW.release_reason <> '' THEN
                RAISE EXCEPTION 'New stock reservations must be active without consumption or release';
            END IF;

            IF NEW.lot_id IS NOT NULL THEN
                SELECT material_id INTO lot_material
                  FROM inventory_materiallot
                 WHERE id = NEW.lot_id;
                IF lot_material IS NULL OR lot_material IS DISTINCT FROM NEW.material_id THEN
                    RAISE EXCEPTION 'Reservation lot must belong to the reservation material';
                END IF;
            END IF;

            SELECT is_lot_tracked INTO tracked
              FROM inventory_material
             WHERE id = NEW.material_id;
            IF tracked IS NULL THEN
                RAISE EXCEPTION 'Reservation material does not exist';
            END IF;
            IF tracked AND NEW.lot_id IS NULL THEN
                RAISE EXCEPTION 'Tracked materials require a lot on reservations';
            END IF;

            SELECT balance_after INTO physical
              FROM inventory_stockmovement
             WHERE material_id = NEW.material_id
               AND location_id = NEW.location_id
             ORDER BY sequence_number DESC
             LIMIT 1;
            IF physical IS NULL THEN
                physical := 0;
            END IF;

            SELECT COALESCE(SUM(quantity - quantity_consumed - quantity_released), 0)
              INTO reserved
              FROM inventory_stockreservation
             WHERE material_id = NEW.material_id
               AND location_id = NEW.location_id
               AND status IN ('active', 'partially_consumed');

            IF NEW.quantity > physical - reserved THEN
                RAISE EXCEPTION 'Reservation exceeds available stock';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.material_id IS DISTINCT FROM OLD.material_id
           OR NEW.location_id IS DISTINCT FROM OLD.location_id
           OR NEW.order_id IS DISTINCT FROM OLD.order_id
           OR NEW.production_job_id IS DISTINCT FROM OLD.production_job_id
           OR NEW.lot_id IS DISTINCT FROM OLD.lot_id
           OR NEW.quantity IS DISTINCT FROM OLD.quantity
           OR NEW.reserved_by_id IS DISTINCT FROM OLD.reserved_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Stock reservation core fields are immutable';
        END IF;

        IF OLD.status IN ('consumed', 'released') THEN
            RAISE EXCEPTION 'Closed stock reservations are immutable';
        END IF;

        IF NEW.quantity_consumed < OLD.quantity_consumed
           OR NEW.quantity_released < OLD.quantity_released THEN
            RAISE EXCEPTION 'Reservation consumption and release quantities cannot decrease';
        END IF;
        IF NEW.quantity_consumed + NEW.quantity_released > NEW.quantity THEN
            RAISE EXCEPTION 'Reservation consumption plus release exceeds reserved quantity';
        END IF;

        remaining := NEW.quantity - NEW.quantity_consumed - NEW.quantity_released;
        IF NEW.quantity_consumed = 0 AND NEW.quantity_released = 0 THEN
            IF NEW.status <> 'active' THEN
                RAISE EXCEPTION 'Unconsumed reservations must remain active';
            END IF;
        ELSIF remaining = 0 THEN
            IF NEW.quantity_released > 0 THEN
                IF NEW.status <> 'released' THEN
                    RAISE EXCEPTION 'Reservations with released quantity must end released';
                END IF;
            ELSE
                IF NEW.status <> 'consumed' THEN
                    RAISE EXCEPTION 'Fully consumed reservations must end consumed';
                END IF;
            END IF;
        ELSE
            IF NEW.status <> 'partially_consumed' THEN
                RAISE EXCEPTION 'Partially consumed reservations must be partially_consumed';
            END IF;
        END IF;

        IF NEW.status = 'released' THEN
            IF NEW.released_by_id IS NULL OR NEW.released_at IS NULL THEN
                RAISE EXCEPTION 'Released reservations require release actor and timestamp';
            END IF;
        ELSE
            IF NEW.released_by_id IS NOT NULL
               OR NEW.released_at IS NOT NULL
               OR NEW.release_reason <> '' THEN
                RAISE EXCEPTION 'Only released reservations may have release metadata';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER inventory_reservation_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON inventory_stockreservation
    FOR EACH ROW EXECUTE FUNCTION inventory_reservation_guard();
    """,
    # Stock counts: draft start, difference consistency, one-way confirmation.
    """
    CREATE OR REPLACE FUNCTION inventory_stock_count_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        lot_material uuid;
        tracked boolean;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Stock counts cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'draft'
               OR NEW.confirmed_by_id IS NOT NULL
               OR NEW.confirmed_at IS NOT NULL THEN
                RAISE EXCEPTION 'New stock counts must be draft without confirmation metadata';
            END IF;
            IF NEW.difference_quantity <> NEW.counted_quantity - NEW.system_quantity THEN
                RAISE EXCEPTION 'Stock count difference must equal counted minus system quantity';
            END IF;
            IF NEW.lot_id IS NOT NULL THEN
                SELECT material_id INTO lot_material
                  FROM inventory_materiallot
                 WHERE id = NEW.lot_id;
                IF lot_material IS NULL OR lot_material IS DISTINCT FROM NEW.material_id THEN
                    RAISE EXCEPTION 'Stock count lot must belong to the count material';
                END IF;
            END IF;
            SELECT is_lot_tracked INTO tracked
              FROM inventory_material
             WHERE id = NEW.material_id;
            IF tracked IS NULL THEN
                RAISE EXCEPTION 'Stock count material does not exist';
            END IF;
            IF tracked AND NEW.lot_id IS NULL THEN
                RAISE EXCEPTION 'Tracked materials require a lot on stock counts';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.material_id IS DISTINCT FROM OLD.material_id
           OR NEW.location_id IS DISTINCT FROM OLD.location_id
           OR NEW.lot_id IS DISTINCT FROM OLD.lot_id
           OR NEW.system_quantity IS DISTINCT FROM OLD.system_quantity
           OR NEW.counted_quantity IS DISTINCT FROM OLD.counted_quantity
           OR NEW.difference_quantity IS DISTINCT FROM OLD.difference_quantity
           OR NEW.counted_by_id IS DISTINCT FROM OLD.counted_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Stock count quantities and identity are immutable';
        END IF;

        IF OLD.status <> 'draft' THEN
            RAISE EXCEPTION 'Confirmed or cancelled stock counts are immutable';
        END IF;

        IF NEW.status = 'confirmed' THEN
            IF NEW.confirmed_by_id IS NULL OR NEW.confirmed_at IS NULL THEN
                RAISE EXCEPTION 'Confirmed stock counts require confirmer and timestamp';
            END IF;
        ELSIF NEW.status = 'cancelled' THEN
            IF NEW.confirmed_by_id IS NOT NULL OR NEW.confirmed_at IS NOT NULL THEN
                RAISE EXCEPTION 'Cancelled stock counts cannot have confirmation metadata';
            END IF;
        ELSE
            RAISE EXCEPTION 'Stock counts can only transition from draft to confirmed or cancelled';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER inventory_stock_count_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON inventory_stockcount
    FOR EACH ROW EXECUTE FUNCTION inventory_stock_count_guard();
    """,
    # Adjustments: append-only and linked consistently to movement and count.
    """
    CREATE OR REPLACE FUNCTION inventory_adjustment_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        mov RECORD;
        cnt RECORD;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Stock adjustments are append-only and cannot be modified or deleted';
        END IF;

        SELECT material_id, location_id, lot_id, quantity_delta, reference_type, reference_id
          INTO mov
          FROM inventory_stockmovement
         WHERE id = NEW.stock_movement_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Stock adjustment must reference an existing stock movement';
        END IF;
        IF mov.material_id IS DISTINCT FROM NEW.material_id
           OR mov.location_id IS DISTINCT FROM NEW.location_id
           OR mov.lot_id IS DISTINCT FROM NEW.lot_id
           OR mov.quantity_delta IS DISTINCT FROM NEW.quantity_delta THEN
            RAISE EXCEPTION 'Stock adjustment must match its stock movement';
        END IF;

        IF NEW.stock_count_id IS NOT NULL THEN
            SELECT material_id, location_id, lot_id, difference_quantity, status
              INTO cnt
              FROM inventory_stockcount
             WHERE id = NEW.stock_count_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Stock adjustment count does not exist';
            END IF;
            IF cnt.material_id IS DISTINCT FROM NEW.material_id
               OR cnt.location_id IS DISTINCT FROM NEW.location_id
               OR cnt.lot_id IS DISTINCT FROM NEW.lot_id
               OR cnt.difference_quantity IS DISTINCT FROM NEW.quantity_delta THEN
                RAISE EXCEPTION 'Stock adjustment must match its stock count';
            END IF;
            IF cnt.status NOT IN ('draft', 'confirmed') THEN
                RAISE EXCEPTION 'Stock adjustment count must be draft or confirmed';
            END IF;
            IF mov.reference_type <> 'stock_count'
               OR mov.reference_id IS DISTINCT FROM NEW.stock_count_id THEN
                RAISE EXCEPTION 'Stock count adjustment movement must reference the count';
            END IF;
        ELSE
            IF mov.reference_type <> 'stock_adjustment' THEN
                RAISE EXCEPTION 'Direct stock adjustment movement must reference stock_adjustment';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER inventory_adjustment_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON inventory_stockadjustment
    FOR EACH ROW EXECUTE FUNCTION inventory_adjustment_guard();
    """,
    # Material usage: append-only, consistent with issue movement and reservation.
    """
    CREATE OR REPLACE FUNCTION inventory_usage_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        mov RECORD;
        res RECORD;
        mat_unit text;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Material usage records are append-only and cannot be modified or deleted';
        END IF;

        SELECT material_id, location_id, lot_id, movement_type, quantity_delta
          INTO mov
          FROM inventory_stockmovement
         WHERE id = NEW.stock_movement_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Material usage must reference an existing stock movement';
        END IF;
        IF mov.material_id IS DISTINCT FROM NEW.material_id
           OR mov.location_id IS DISTINCT FROM NEW.location_id
           OR mov.lot_id IS DISTINCT FROM NEW.lot_id
           OR mov.movement_type <> 'issue'
           OR mov.quantity_delta <> -NEW.quantity THEN
            RAISE EXCEPTION 'Material usage must match its issue movement';
        END IF;

        SELECT unit INTO mat_unit
          FROM inventory_material
         WHERE id = NEW.material_id;
        IF mat_unit IS NULL OR mat_unit IS DISTINCT FROM NEW.unit THEN
            RAISE EXCEPTION 'Material usage unit must match the material unit';
        END IF;

        IF NEW.reservation_id IS NOT NULL THEN
            SELECT material_id, location_id, lot_id INTO res
              FROM inventory_stockreservation
             WHERE id = NEW.reservation_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Material usage reservation does not exist';
            END IF;
            IF res.material_id IS DISTINCT FROM NEW.material_id
               OR res.location_id IS DISTINCT FROM NEW.location_id THEN
                RAISE EXCEPTION 'Material usage must match its reservation material and location';
            END IF;
            IF res.lot_id IS NOT NULL
               AND NEW.lot_id IS NOT NULL
               AND res.lot_id IS DISTINCT FROM NEW.lot_id THEN
                RAISE EXCEPTION 'Material usage lot must match the reservation lot';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER inventory_usage_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON inventory_materialusage
    FOR EACH ROW EXECUTE FUNCTION inventory_usage_guard();
    """,
    # Idempotency records: append-only.
    """
    CREATE OR REPLACE FUNCTION inventory_idempotency_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Inventory idempotency records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER inventory_idempotency_guard_trg
    BEFORE UPDATE OR DELETE ON inventory_inventoryidempotencyrecord
    FOR EACH ROW EXECUTE FUNCTION inventory_idempotency_guard();
    """,
]


REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS inventory_idempotency_guard_trg ON inventory_inventoryidempotencyrecord;",
    "DROP FUNCTION IF EXISTS inventory_idempotency_guard();",
    "DROP TRIGGER IF EXISTS inventory_usage_guard_trg ON inventory_materialusage;",
    "DROP FUNCTION IF EXISTS inventory_usage_guard();",
    "DROP TRIGGER IF EXISTS inventory_adjustment_guard_trg ON inventory_stockadjustment;",
    "DROP FUNCTION IF EXISTS inventory_adjustment_guard();",
    "DROP TRIGGER IF EXISTS inventory_stock_count_guard_trg ON inventory_stockcount;",
    "DROP FUNCTION IF EXISTS inventory_stock_count_guard();",
    "DROP TRIGGER IF EXISTS inventory_reservation_guard_trg ON inventory_stockreservation;",
    "DROP FUNCTION IF EXISTS inventory_reservation_guard();",
    "DROP TRIGGER IF EXISTS inventory_movement_guard_trg ON inventory_stockmovement;",
    "DROP FUNCTION IF EXISTS inventory_movement_guard();",
]


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(FORWARD_SQL, REVERSE_SQL),
    ]
