"""Append-only PostgreSQL triggers for Sprint 8 security/data-access logs."""

from django.db import migrations


FORWARD_SQL = [
    """
    CREATE OR REPLACE FUNCTION audit_append_only_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Audit, security and data access records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER audit_securityevent_append_only_trg
    BEFORE UPDATE OR DELETE ON audit_securityevent
    FOR EACH ROW EXECUTE FUNCTION audit_append_only_guard();
    """,
    """
    CREATE TRIGGER audit_dataaccesslog_append_only_trg
    BEFORE UPDATE OR DELETE ON audit_dataaccesslog
    FOR EACH ROW EXECUTE FUNCTION audit_append_only_guard();
    """,
]

REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS audit_securityevent_append_only_trg ON audit_securityevent;",
    "DROP TRIGGER IF EXISTS audit_dataaccesslog_append_only_trg ON audit_dataaccesslog;",
    "DROP FUNCTION IF EXISTS audit_append_only_guard();",
]


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0003_securityevent_dataaccesslog"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
