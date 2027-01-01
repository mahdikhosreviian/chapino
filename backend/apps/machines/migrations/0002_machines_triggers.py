"""PostgreSQL integrity triggers for the Sprint 6 Machines domain.

These triggers are the database backstop for immutable/no-delete maintenance,
downtime and production logs, machine status consistency, assignment
invariants and idempotency record immutability. Application services enforce
permissions, locking, availability checks and audit.
"""

from django.db import migrations


FORWARD_SQL = [
    # Machine status consistency when status changes.
    """
    CREATE OR REPLACE FUNCTION machines_machine_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RETURN OLD;
        END IF;

        IF TG_OP = 'UPDATE' AND NEW.status IS DISTINCT FROM OLD.status THEN
            IF NEW.status = 'broken' THEN
                IF NOT EXISTS (
                    SELECT 1 FROM machines_machinedowntime d
                     WHERE d.machine_id = NEW.id
                       AND d.ended_at IS NULL
                       AND d.downtime_type = 'breakdown'
                ) THEN
                    RAISE EXCEPTION 'A broken machine requires an active breakdown downtime';
                END IF;
            ELSIF NEW.status = 'repair' THEN
                IF NOT EXISTS (
                    SELECT 1 FROM machines_machinedowntime d
                     WHERE d.machine_id = NEW.id
                       AND d.ended_at IS NULL
                ) AND NOT EXISTS (
                    SELECT 1 FROM machines_machinemaintenance m
                     WHERE m.machine_id = NEW.id
                       AND m.status = 'in_progress'
                ) THEN
                    RAISE EXCEPTION 'A machine under repair requires active downtime or maintenance';
                END IF;
            ELSIF NEW.status = 'ready' THEN
                IF EXISTS (
                    SELECT 1 FROM machines_machinedowntime d
                     WHERE d.machine_id = NEW.id
                       AND d.ended_at IS NULL
                ) THEN
                    RAISE EXCEPTION 'A machine with active downtime cannot be ready';
                END IF;
                IF EXISTS (
                    SELECT 1 FROM machines_machinemaintenance m
                     WHERE m.machine_id = NEW.id
                       AND m.status = 'in_progress'
                ) THEN
                    RAISE EXCEPTION 'A machine with maintenance in progress cannot be ready';
                END IF;
            ELSE
                RAISE EXCEPTION 'Invalid machine status';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER machines_machine_guard_trg
    BEFORE UPDATE OR DELETE ON machines_machine
    FOR EACH ROW EXECUTE FUNCTION machines_machine_guard();
    """,
    # Maintenance: immutable core fields, no delete, one-way status lifecycle.
    """
    CREATE OR REPLACE FUNCTION machines_maintenance_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Machine maintenance records cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'scheduled'
               OR NEW.actual_start_at IS NOT NULL
               OR NEW.actual_end_at IS NOT NULL THEN
                RAISE EXCEPTION 'New maintenance records must be scheduled without actual timestamps';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.machine_id IS DISTINCT FROM OLD.machine_id
           OR NEW.title IS DISTINCT FROM OLD.title
           OR NEW.description IS DISTINCT FROM OLD.description
           OR NEW.maintenance_type IS DISTINCT FROM OLD.maintenance_type
           OR NEW.scheduled_start_at IS DISTINCT FROM OLD.scheduled_start_at
           OR NEW.scheduled_end_at IS DISTINCT FROM OLD.scheduled_end_at
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Machine maintenance core fields are immutable';
        END IF;

        IF OLD.status IN ('completed', 'cancelled') THEN
            RAISE EXCEPTION 'Completed or cancelled maintenance is immutable';
        END IF;

        IF OLD.actual_start_at IS NOT NULL
           AND NEW.actual_start_at IS DISTINCT FROM OLD.actual_start_at THEN
            RAISE EXCEPTION 'Maintenance actual start is immutable once set';
        END IF;

        IF OLD.status = 'scheduled' AND NEW.status = 'in_progress' THEN
            IF NEW.actual_start_at IS NULL OR NEW.actual_end_at IS NOT NULL THEN
                RAISE EXCEPTION 'In-progress maintenance requires actual start and no end';
            END IF;
        ELSIF OLD.status = 'scheduled' AND NEW.status = 'cancelled' THEN
            IF NEW.actual_start_at IS NOT NULL OR NEW.actual_end_at IS NOT NULL THEN
                RAISE EXCEPTION 'Cancelled maintenance cannot have actual timestamps';
            END IF;
        ELSIF OLD.status = 'in_progress' AND NEW.status = 'completed' THEN
            IF NEW.actual_start_at IS NULL
               OR NEW.actual_end_at IS NULL
               OR NEW.actual_end_at < NEW.actual_start_at THEN
                RAISE EXCEPTION 'Completed maintenance requires ordered actual timestamps';
            END IF;
        ELSIF OLD.status = 'in_progress' AND NEW.status = 'cancelled' THEN
            IF NEW.actual_start_at IS NULL THEN
                RAISE EXCEPTION 'Cancelled in-progress maintenance requires actual start';
            END IF;
            IF NEW.actual_end_at IS NOT NULL
               AND NEW.actual_end_at < NEW.actual_start_at THEN
                RAISE EXCEPTION 'Maintenance actual end cannot precede start';
            END IF;
        ELSE
            RAISE EXCEPTION 'Invalid machine maintenance status transition';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER machines_maintenance_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON machines_machinemaintenance
    FOR EACH ROW EXECUTE FUNCTION machines_maintenance_guard();
    """,
    # Downtime: immutable core, active insert, single close with resolver.
    """
    CREATE OR REPLACE FUNCTION machines_downtime_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Machine downtime records cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.ended_at IS NOT NULL OR NEW.resolved_by_id IS NOT NULL THEN
                RAISE EXCEPTION 'New downtime records must be active without resolution metadata';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.machine_id IS DISTINCT FROM OLD.machine_id
           OR NEW.downtime_type IS DISTINCT FROM OLD.downtime_type
           OR NEW.reason IS DISTINCT FROM OLD.reason
           OR NEW.started_at IS DISTINCT FROM OLD.started_at
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Machine downtime core fields are immutable';
        END IF;

        IF OLD.ended_at IS NOT NULL THEN
            RAISE EXCEPTION 'Ended machine downtime is immutable';
        END IF;
        IF NEW.ended_at IS NULL OR NEW.resolved_by_id IS NULL THEN
            RAISE EXCEPTION 'Ending downtime requires ended timestamp and resolver';
        END IF;
        IF NEW.ended_at < NEW.started_at THEN
            RAISE EXCEPTION 'Downtime end cannot precede start';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER machines_downtime_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON machines_machinedowntime
    FOR EACH ROW EXECUTE FUNCTION machines_downtime_guard();
    """,
    # Operator authorization: no delete, controlled activate/deactivate.
    """
    CREATE OR REPLACE FUNCTION machines_operator_assignment_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Machine operator assignments cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NOT NEW.is_active OR NEW.ended_at IS NOT NULL THEN
                RAISE EXCEPTION 'New machine operator assignments must be active';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.machine_id IS DISTINCT FROM OLD.machine_id
           OR NEW.operator_id IS DISTINCT FROM OLD.operator_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Machine operator assignment identity is immutable';
        END IF;

        IF OLD.is_active AND NEW.is_active THEN
            RAISE EXCEPTION 'Active machine operator assignments cannot be updated';
        ELSIF OLD.is_active AND NOT NEW.is_active THEN
            IF NEW.ended_at IS NULL OR NEW.ended_at < OLD.assigned_at THEN
                RAISE EXCEPTION 'Deactivated operator assignments require a valid ended timestamp';
            END IF;
            IF NEW.assigned_by_id IS DISTINCT FROM OLD.assigned_by_id
               OR NEW.assigned_at IS DISTINCT FROM OLD.assigned_at THEN
                RAISE EXCEPTION 'Deactivated operator assignment must preserve assignment metadata';
            END IF;
        ELSIF NOT OLD.is_active AND NEW.is_active THEN
            IF NEW.ended_at IS NOT NULL THEN
                RAISE EXCEPTION 'Reactivated operator assignments must not have ended timestamp';
            END IF;
        ELSE
            RAISE EXCEPTION 'Inactive machine operator assignments cannot be updated';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER machines_operator_assignment_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON machines_machineoperatorassignment
    FOR EACH ROW EXECUTE FUNCTION machines_operator_assignment_guard();
    """,
    # Production logs: immutable/no-delete, active insert, single close.
    """
    CREATE OR REPLACE FUNCTION machines_production_log_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Machine production logs cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.ended_at IS NOT NULL
               OR NEW.good_quantity <> 0
               OR NEW.defective_quantity <> 0 THEN
                RAISE EXCEPTION 'New machine production logs must be active with zero quantities';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.machine_id IS DISTINCT FROM OLD.machine_id
           OR NEW.production_job_id IS DISTINCT FROM OLD.production_job_id
           OR NEW.production_stage_id IS DISTINCT FROM OLD.production_stage_id
           OR NEW.operator_id IS DISTINCT FROM OLD.operator_id
           OR NEW.started_at IS DISTINCT FROM OLD.started_at
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Machine production log core fields are immutable';
        END IF;

        IF OLD.ended_at IS NOT NULL THEN
            RAISE EXCEPTION 'Closed machine production logs are immutable';
        END IF;
        IF NEW.ended_at IS NULL OR NEW.ended_at < NEW.started_at THEN
            RAISE EXCEPTION 'Closing a machine production log requires a valid ended timestamp';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER machines_production_log_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON machines_machineproductionlog
    FOR EACH ROW EXECUTE FUNCTION machines_production_log_guard();
    """,
    # Idempotency records: append-only.
    """
    CREATE OR REPLACE FUNCTION machines_idempotency_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Machine idempotency records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER machines_idempotency_guard_trg
    BEFORE UPDATE OR DELETE ON machines_machineidempotencyrecord
    FOR EACH ROW EXECUTE FUNCTION machines_idempotency_guard();
    """,
]


REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS machines_idempotency_guard_trg ON machines_machineidempotencyrecord;",
    "DROP FUNCTION IF EXISTS machines_idempotency_guard();",
    "DROP TRIGGER IF EXISTS machines_production_log_guard_trg ON machines_machineproductionlog;",
    "DROP FUNCTION IF EXISTS machines_production_log_guard();",
    "DROP TRIGGER IF EXISTS machines_operator_assignment_guard_trg ON machines_machineoperatorassignment;",
    "DROP FUNCTION IF EXISTS machines_operator_assignment_guard();",
    "DROP TRIGGER IF EXISTS machines_downtime_guard_trg ON machines_machinedowntime;",
    "DROP FUNCTION IF EXISTS machines_downtime_guard();",
    "DROP TRIGGER IF EXISTS machines_maintenance_guard_trg ON machines_machinemaintenance;",
    "DROP FUNCTION IF EXISTS machines_maintenance_guard();",
    "DROP TRIGGER IF EXISTS machines_machine_guard_trg ON machines_machine;",
    "DROP FUNCTION IF EXISTS machines_machine_guard();",
]


class Migration(migrations.Migration):

    dependencies = [
        ("machines", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(FORWARD_SQL, REVERSE_SQL),
    ]
