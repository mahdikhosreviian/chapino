"""Append-only PostgreSQL trigger for the minimal Sprint 3 audit trail."""

from django.db import migrations


FORWARD_SQL = [
    """
    CREATE OR REPLACE FUNCTION audit_auditlog_append_only()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Audit log entries are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER audit_auditlog_append_only_trg
    BEFORE UPDATE OR DELETE ON audit_auditlog
    FOR EACH ROW EXECUTE FUNCTION audit_auditlog_append_only();
    """,
]

REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS audit_auditlog_append_only_trg ON audit_auditlog;",
    "DROP FUNCTION IF EXISTS audit_auditlog_append_only();",
]


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
