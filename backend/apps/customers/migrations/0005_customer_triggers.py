"""Append-only PostgreSQL trigger for customer activity history."""

from django.db import migrations


FORWARD_SQL = [
    """
    CREATE OR REPLACE FUNCTION customers_activity_append_only()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Customer activity history is append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER customers_customeractivity_append_only_trg
    BEFORE UPDATE OR DELETE ON customers_customeractivity
    FOR EACH ROW EXECUTE FUNCTION customers_activity_append_only();
    """,
]

REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS customers_customeractivity_append_only_trg "
    "ON customers_customeractivity;",
    "DROP FUNCTION IF EXISTS customers_activity_append_only();",
]


class Migration(migrations.Migration):
    dependencies = [
        ("customers", "0004_seed_organization_roles"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
