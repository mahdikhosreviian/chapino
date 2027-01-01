"""Fix deferred order status/history consistency trigger.

The original deferred trigger compared the latest history row against
``NEW.status`` captured by each UPDATE. When a single transaction updated the
same order more than once (for example hold then resume), the deferred check
for the earlier UPDATE still saw the intermediate status and failed at commit.
The corrected function reads the current persisted order status at commit time.
"""

from django.db import migrations

FORWARD_SQL = [
    """
    CREATE OR REPLACE FUNCTION orders_order_history_consistency()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        latest_status text;
        current_status text;
    BEGIN
        SELECT status INTO current_status
          FROM orders_order
         WHERE id = NEW.id;
        IF current_status IS NULL THEN
            RETURN NULL;
        END IF;

        SELECT h.to_status INTO latest_status
          FROM orders_orderstatushistory h
         WHERE h.order_id = NEW.id
         ORDER BY h.sequence DESC
         LIMIT 1;
        IF latest_status IS NULL THEN
            RAISE EXCEPTION 'Every order requires status history';
        END IF;
        IF latest_status IS DISTINCT FROM current_status THEN
            RAISE EXCEPTION 'Order status must match its latest status history at commit';
        END IF;
        RETURN NULL;
    END;
    $$;
    """,
]

REVERSE_SQL = [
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
]


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0002_order_triggers"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
