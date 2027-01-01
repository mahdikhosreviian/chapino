"""Enforce snapshot ownership consistency on order revisions.

The deferred revision-completeness trigger requires a contact snapshot on every
revision and an address snapshot for delivery revisions. Pickup revisions may
optionally carry an address snapshot (OD-07) but still require a contact
snapshot. Snapshot rows must belong to the order of their revision.
"""

from django.db import migrations

FORWARD_SQL = [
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
]

REVERSE_SQL = [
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
]


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0003_fix_order_history_consistency_trigger"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
