"""PostgreSQL integrity triggers for the Prepress domain.

These triggers are the database backstop for immutable inspections/checklists,
append-only issues/events, version-bound customer approvals, approval revocation
on file version changes, cross-table order/version/issue membership and
idempotency record immutability. Application services enforce permissions,
locking, inspection rules and audit.
"""

from django.db import migrations


FORWARD_SQL = [
    # Profiles: no delete, immutable creation metadata.
    """
    CREATE OR REPLACE FUNCTION prepress_profile_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Prepress profiles cannot be deleted';
        END IF;
        IF NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Prepress profile creation metadata is immutable';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER prepress_profile_guard_trg
    BEFORE UPDATE OR DELETE ON prepress_prepressprofile
    FOR EACH ROW EXECUTE FUNCTION prepress_profile_guard();
    """,
    # Checklist items: immutable once created; no delete.
    """
    CREATE OR REPLACE FUNCTION prepress_checklist_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Prepress checklist items are immutable and cannot be deleted';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER prepress_checklist_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON prepress_prepresschecklist
    FOR EACH ROW EXECUTE FUNCTION prepress_checklist_guard();
    """,
    # Inspections: immutable/no delete, order must match file version order,
    # automatic/manual inspector/profile rules.
    """
    CREATE OR REPLACE FUNCTION prepress_inspection_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        version_order uuid;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Prepress inspections are immutable and cannot be deleted';
        END IF;

        SELECT df.order_id INTO version_order
          FROM files_fileversion fv
          JOIN files_designfile df ON df.id = fv.design_file_id
         WHERE fv.id = NEW.file_version_id;
        IF version_order IS NULL THEN
            RAISE EXCEPTION 'Inspection file version does not exist';
        END IF;
        IF version_order IS DISTINCT FROM NEW.order_id THEN
            RAISE EXCEPTION 'Inspection order must match the file version order';
        END IF;
        IF NEW.source = 'automatic' THEN
            IF NEW.inspector_id IS NOT NULL THEN
                RAISE EXCEPTION 'Automatic inspections cannot have a manual inspector';
            END IF;
            IF NEW.profile_id IS NOT NULL THEN
                RAISE EXCEPTION 'Automatic inspections cannot reference a profile';
            END IF;
        ELSIF NEW.source = 'manual' THEN
            IF NEW.inspector_id IS NULL THEN
                RAISE EXCEPTION 'Manual inspections require an inspector';
            END IF;
        END IF;
        IF octet_length(NEW.checks::text) > 65536 THEN
            RAISE EXCEPTION 'Inspection checks payload exceeds the safe size limit';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER prepress_inspection_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON prepress_prepressinspection
    FOR EACH ROW EXECUTE FUNCTION prepress_inspection_guard();
    """,
    # Issues: content immutable, file version matches inspection, open-only
    # resolution transition with mandatory resolution metadata, no delete.
    """
    CREATE OR REPLACE FUNCTION prepress_issue_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        inspection_version uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Prepress issues cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            SELECT file_version_id INTO inspection_version
              FROM prepress_prepressinspection
             WHERE id = NEW.inspection_id;
            IF inspection_version IS NULL THEN
                RAISE EXCEPTION 'Prepress issue must reference an inspection';
            END IF;
            IF inspection_version IS DISTINCT FROM NEW.file_version_id THEN
                RAISE EXCEPTION 'Prepress issue file version must match the inspection file version';
            END IF;
            IF NEW.status <> 'open'
               OR NEW.resolved_by_id IS NOT NULL
               OR NEW.resolved_at IS NOT NULL
               OR NEW.resolution_note <> '' THEN
                RAISE EXCEPTION 'New prepress issues must be open without resolution metadata';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.inspection_id IS DISTINCT FROM OLD.inspection_id
           OR NEW.file_version_id IS DISTINCT FROM OLD.file_version_id
           OR NEW.code IS DISTINCT FROM OLD.code
           OR NEW.severity IS DISTINCT FROM OLD.severity
           OR NEW.title IS DISTINCT FROM OLD.title
           OR NEW.description IS DISTINCT FROM OLD.description
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Prepress issue content is immutable';
        END IF;
        IF OLD.status <> 'open' THEN
            RAISE EXCEPTION 'Resolved or waived prepress issues are immutable';
        END IF;
        IF NEW.status = 'open' THEN
            IF NEW.resolved_by_id IS NOT NULL
               OR NEW.resolved_at IS NOT NULL
               OR NEW.resolution_note <> '' THEN
                RAISE EXCEPTION 'Open prepress issues cannot have resolution metadata';
            END IF;
        ELSIF NEW.status IN ('resolved', 'waived') THEN
            IF NEW.resolved_by_id IS NULL
               OR NEW.resolved_at IS NULL
               OR NEW.resolution_note = '' THEN
                RAISE EXCEPTION 'Resolved or waived issues require resolver, timestamp and note';
            END IF;
        ELSE
            RAISE EXCEPTION 'Invalid prepress issue status';
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER prepress_issue_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON prepress_prepressissue
    FOR EACH ROW EXECUTE FUNCTION prepress_issue_guard();
    """,
    # Approvals: immutable content, no delete, only active -> revoked, and on
    # insert the approval must be bound to the exact current version of the
    # order's design file and given by the owning customer user.
    """
    CREATE OR REPLACE FUNCTION prepress_approval_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_version_design uuid;
        v_version_number integer;
        v_design_order uuid;
        v_design_current integer;
        v_customer_user uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'File approvals cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            SELECT fv.design_file_id, fv.version_number
              INTO v_version_design, v_version_number
              FROM files_fileversion fv
             WHERE fv.id = NEW.file_version_id;
            IF v_version_design IS NULL THEN
                RAISE EXCEPTION 'File approval must reference a file version';
            END IF;
            IF v_version_design IS DISTINCT FROM NEW.design_file_id THEN
                RAISE EXCEPTION 'File approval design file must match the file version';
            END IF;
            SELECT df.order_id, df.current_version_number
              INTO v_design_order, v_design_current
              FROM files_designfile df
             WHERE df.id = NEW.design_file_id;
            IF v_design_order IS NULL OR v_design_order IS DISTINCT FROM NEW.order_id THEN
                RAISE EXCEPTION 'File approval order must match the design file order';
            END IF;
            IF v_version_number IS DISTINCT FROM v_design_current THEN
                RAISE EXCEPTION 'Only the current file version can be approved';
            END IF;
            SELECT c.user_id
              INTO v_customer_user
              FROM orders_order o
              JOIN customers_customer c ON c.id = o.customer_id
             WHERE o.id = NEW.order_id;
            IF v_customer_user IS NULL OR v_customer_user IS DISTINCT FROM NEW.approving_user_id THEN
                RAISE EXCEPTION 'Only the order customer can approve a file';
            END IF;
            IF NEW.status <> 'active'
               OR NEW.revoked_at IS NOT NULL
               OR NEW.revoked_by_id IS NOT NULL
               OR NEW.revocation_reason <> '' THEN
                RAISE EXCEPTION 'New file approvals must be active without revocation metadata';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.order_id IS DISTINCT FROM OLD.order_id
           OR NEW.design_file_id IS DISTINCT FROM OLD.design_file_id
           OR NEW.file_version_id IS DISTINCT FROM OLD.file_version_id
           OR NEW.approving_user_id IS DISTINCT FROM OLD.approving_user_id
           OR NEW.approval_text IS DISTINCT FROM OLD.approval_text
           OR NEW.approved_at IS DISTINCT FROM OLD.approved_at
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'File approval content is immutable';
        END IF;
        IF OLD.status <> 'active' THEN
            RAISE EXCEPTION 'Revoked file approvals are immutable';
        END IF;
        IF NEW.status <> 'revoked' THEN
            RAISE EXCEPTION 'Only active approvals can transition to revoked';
        END IF;
        IF NEW.revoked_at IS NULL OR NEW.revocation_reason = '' THEN
            RAISE EXCEPTION 'Revocation requires a timestamp and reason';
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER prepress_approval_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON prepress_fileapproval
    FOR EACH ROW EXECUTE FUNCTION prepress_approval_guard();
    """,
    # Approval events: append-only and consistent with the approval row.
    """
    CREATE OR REPLACE FUNCTION prepress_approval_event_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        approval_order uuid;
        approval_design uuid;
        approval_version uuid;
        approval_status text;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Approval events are append-only and cannot be deleted';
        END IF;

        SELECT order_id, design_file_id, file_version_id, status
          INTO approval_order, approval_design, approval_version, approval_status
          FROM prepress_fileapproval
         WHERE id = NEW.file_approval_id;
        IF approval_order IS NULL THEN
            RAISE EXCEPTION 'Approval event must reference an approval';
        END IF;
        IF NEW.order_id IS DISTINCT FROM approval_order
           OR NEW.design_file_id IS DISTINCT FROM approval_design
           OR NEW.file_version_id IS DISTINCT FROM approval_version THEN
            RAISE EXCEPTION 'Approval event must match its approval order, design file and version';
        END IF;
        IF NEW.event_type = 'approved' AND approval_status <> 'active' THEN
            RAISE EXCEPTION 'Approved event requires an active approval';
        END IF;
        IF NEW.event_type = 'revoked' AND approval_status <> 'revoked' THEN
            RAISE EXCEPTION 'Revoked event requires a revoked approval';
        END IF;

        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER prepress_approval_event_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON prepress_approvalevent
    FOR EACH ROW EXECUTE FUNCTION prepress_approval_event_guard();
    """,
    # Idempotency records: append-only.
    """
    CREATE OR REPLACE FUNCTION prepress_idempotency_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Prepress idempotency records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER prepress_idempotency_guard_trg
    BEFORE UPDATE OR DELETE ON prepress_prepressidempotencyrecord
    FOR EACH ROW EXECUTE FUNCTION prepress_idempotency_guard();
    """,
    # Backstop: advancing a design file current version revokes any still-active
    # approvals for that file and appends system revocation events. Services
    # normally revoke first with actor context; this catches direct DB writes.
    """
    CREATE OR REPLACE FUNCTION prepress_revoke_approvals_on_design_file_change()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        rec RECORD;
        now_ts timestamptz := clock_timestamp();
        v_reason text;
    BEGIN
        IF NEW.current_version_number IS DISTINCT FROM OLD.current_version_number THEN
            v_reason := 'A new file version (' || NEW.current_version_number
                || ') invalidated this approval.';
            FOR rec IN
                SELECT a.id, a.order_id, a.design_file_id, a.file_version_id
                  FROM prepress_fileapproval a
                 WHERE a.design_file_id = NEW.id
                   AND a.status = 'active'
                 FOR UPDATE
            LOOP
                UPDATE prepress_fileapproval
                   SET status = 'revoked',
                       revoked_at = now_ts,
                       revoked_by_id = NULL,
                       revocation_reason = v_reason,
                       updated_at = now_ts
                 WHERE id = rec.id;
                INSERT INTO prepress_approvalevent (
                    id, created_at, updated_at, order_id, file_approval_id,
                    design_file_id, file_version_id, event_type, actor_id,
                    system_actor, reason, occurred_at
                ) VALUES (
                    gen_random_uuid(), now_ts, now_ts, rec.order_id, rec.id,
                    rec.design_file_id, rec.file_version_id, 'revoked', NULL,
                    'system:file_version_change', v_reason, now_ts
                );
            END LOOP;
        END IF;
        RETURN NULL;
    END;
    $$;
    """,
    """
    CREATE TRIGGER prepress_revoke_approvals_on_design_file_change_trg
    AFTER UPDATE OF current_version_number ON files_designfile
    FOR EACH ROW
    WHEN (OLD.current_version_number IS DISTINCT FROM NEW.current_version_number)
    EXECUTE FUNCTION prepress_revoke_approvals_on_design_file_change();
    """,
]


REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS prepress_revoke_approvals_on_design_file_change_trg ON files_designfile;",
    "DROP FUNCTION IF EXISTS prepress_revoke_approvals_on_design_file_change();",
    "DROP TRIGGER IF EXISTS prepress_idempotency_guard_trg ON prepress_prepressidempotencyrecord;",
    "DROP FUNCTION IF EXISTS prepress_idempotency_guard();",
    "DROP TRIGGER IF EXISTS prepress_approval_event_guard_trg ON prepress_approvalevent;",
    "DROP FUNCTION IF EXISTS prepress_approval_event_guard();",
    "DROP TRIGGER IF EXISTS prepress_approval_guard_trg ON prepress_fileapproval;",
    "DROP FUNCTION IF EXISTS prepress_approval_guard();",
    "DROP TRIGGER IF EXISTS prepress_issue_guard_trg ON prepress_prepressissue;",
    "DROP FUNCTION IF EXISTS prepress_issue_guard();",
    "DROP TRIGGER IF EXISTS prepress_inspection_guard_trg ON prepress_prepressinspection;",
    "DROP FUNCTION IF EXISTS prepress_inspection_guard();",
    "DROP TRIGGER IF EXISTS prepress_checklist_guard_trg ON prepress_prepresschecklist;",
    "DROP FUNCTION IF EXISTS prepress_checklist_guard();",
    "DROP TRIGGER IF EXISTS prepress_profile_guard_trg ON prepress_prepressprofile;",
    "DROP FUNCTION IF EXISTS prepress_profile_guard();",
]


class Migration(migrations.Migration):

    dependencies = [
        ("prepress", "0001_initial"),
        ("files", "0002_file_triggers"),
    ]

    operations = [
        migrations.RunSQL(FORWARD_SQL, REVERSE_SQL),
    ]
