"""Append-only PostgreSQL trigger for support moderation events."""

from django.db import migrations

FORWARD_SQL = [
    """
    CREATE OR REPLACE FUNCTION support_moderation_append_only()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Support moderation events are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER support_moderationevent_append_only_trg
    BEFORE UPDATE OR DELETE ON support_moderationevent
    FOR EACH ROW EXECUTE FUNCTION support_moderation_append_only();
    """,
]

REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS support_moderationevent_append_only_trg "
    "ON support_moderationevent;",
    "DROP FUNCTION IF EXISTS support_moderation_append_only();",
]


class Migration(migrations.Migration):
    dependencies = [
        ("support", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
