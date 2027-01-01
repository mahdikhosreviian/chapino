"""PostgreSQL integrity triggers for the Sprint 6 Production domain.

These triggers are the database backstop for immutable job snapshots and
stage definitions, job/stage status transitions, machine exclusivity and
readiness on stage start, append-only usage/waste/quality history, issue and
outsourcing lifecycle constraints and idempotency record immutability.
Application services enforce permissions, locking, readiness guards and audit.
"""

from django.db import migrations


FORWARD_SQL = [
    # Production jobs: immutable snapshot/identity, controlled status lifecycle.
    """
    CREATE OR REPLACE FUNCTION production_job_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Production jobs cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'planned'
               OR NEW.pause_reason <> ''
               OR NEW.actual_start_at IS NOT NULL
               OR NEW.actual_end_at IS NOT NULL
               OR NEW.actual_cost_toman IS NOT NULL
               OR NEW.cost_reason <> '' THEN
                RAISE EXCEPTION 'New production jobs must be planned without execution metadata';
            END IF;
            IF jsonb_typeof(NEW.approved_versions) <> 'array' THEN
                RAISE EXCEPTION 'Production job approved versions must be a JSON array';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.order_id IS DISTINCT FROM OLD.order_id
           OR NEW.order_item_id IS DISTINCT FROM OLD.order_item_id
           OR NEW.job_number IS DISTINCT FROM OLD.job_number
           OR NEW.approved_versions IS DISTINCT FROM OLD.approved_versions
           OR NEW.readiness_snapshot_hash IS DISTINCT FROM OLD.readiness_snapshot_hash
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Production job identity and approved snapshot are immutable';
        END IF;

        IF OLD.actual_start_at IS NOT NULL
           AND NEW.actual_start_at IS DISTINCT FROM OLD.actual_start_at THEN
            RAISE EXCEPTION 'Production job actual start is immutable once set';
        END IF;
        IF OLD.actual_end_at IS NOT NULL
           AND NEW.actual_end_at IS DISTINCT FROM OLD.actual_end_at THEN
            RAISE EXCEPTION 'Production job actual end is immutable once set';
        END IF;

        IF OLD.status = 'planned' AND NEW.status NOT IN ('planned', 'in_progress') THEN
            RAISE EXCEPTION 'Invalid production job status transition';
        ELSIF OLD.status = 'in_progress'
              AND NEW.status NOT IN ('in_progress', 'paused', 'completed') THEN
            RAISE EXCEPTION 'Invalid production job status transition';
        ELSIF OLD.status = 'paused' AND NEW.status NOT IN ('paused', 'in_progress') THEN
            RAISE EXCEPTION 'Invalid production job status transition';
        ELSIF OLD.status = 'completed' AND NEW.status <> 'completed' THEN
            RAISE EXCEPTION 'Completed production jobs cannot change status';
        END IF;

        IF NEW.actual_cost_toman IS NULL AND NEW.cost_reason <> '' THEN
            RAISE EXCEPTION 'Production job cost reason requires an actual cost';
        END IF;
        IF NEW.actual_cost_toman IS NOT NULL AND NEW.cost_reason = '' THEN
            RAISE EXCEPTION 'Production job actual cost requires a reason';
        END IF;

        IF NEW.status = 'planned' THEN
            IF NEW.actual_start_at IS NOT NULL
               OR NEW.actual_end_at IS NOT NULL
               OR NEW.pause_reason <> ''
               OR NEW.actual_cost_toman IS NOT NULL
               OR NEW.cost_reason <> '' THEN
                RAISE EXCEPTION 'Planned production jobs cannot have execution or cost metadata';
            END IF;
        ELSIF NEW.status = 'in_progress' THEN
            IF NEW.actual_start_at IS NULL
               OR NEW.actual_end_at IS NOT NULL
               OR NEW.pause_reason <> '' THEN
                RAISE EXCEPTION 'In-progress production jobs require start and no end or pause reason';
            END IF;
        ELSIF NEW.status = 'paused' THEN
            IF NEW.actual_start_at IS NULL
               OR NEW.actual_end_at IS NOT NULL
               OR NEW.pause_reason = '' THEN
                RAISE EXCEPTION 'Paused production jobs require start, no end and a pause reason';
            END IF;
        ELSIF NEW.status = 'completed' THEN
            IF NEW.actual_start_at IS NULL
               OR NEW.actual_end_at IS NULL
               OR NEW.actual_end_at < NEW.actual_start_at
               OR NEW.pause_reason <> '' THEN
                RAISE EXCEPTION 'Completed production jobs require ordered actual timestamps';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER production_job_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON production_productionjob
    FOR EACH ROW EXECUTE FUNCTION production_job_guard();
    """,
    # Production stages: immutable definition, controlled status lifecycle,
    # machine exclusivity, readiness, authorized operator and machine log checks.
    """
    CREATE OR REPLACE FUNCTION production_stage_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_job_status text;
        v_machine_id uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Production stages cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'pending'
               OR NEW.pause_reason <> ''
               OR NEW.actual_start_at IS NOT NULL
               OR NEW.actual_end_at IS NOT NULL
               OR NEW.good_quantity <> 0
               OR NEW.defective_quantity <> 0 THEN
                RAISE EXCEPTION 'New production stages must be pending without execution metadata';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.job_id IS DISTINCT FROM OLD.job_id
           OR NEW.template_id IS DISTINCT FROM OLD.template_id
           OR NEW.code IS DISTINCT FROM OLD.code
           OR NEW.name IS DISTINCT FROM OLD.name
           OR NEW.sequence IS DISTINCT FROM OLD.sequence
           OR NEW.requires_quality_check IS DISTINCT FROM OLD.requires_quality_check
           OR NEW.planned_duration_minutes IS DISTINCT FROM OLD.planned_duration_minutes
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Production stage identity fields are immutable';
        END IF;

        IF OLD.status = 'completed' THEN
            RAISE EXCEPTION 'Completed production stages are immutable';
        END IF;

        IF OLD.actual_start_at IS NOT NULL
           AND NEW.actual_start_at IS DISTINCT FROM OLD.actual_start_at THEN
            RAISE EXCEPTION 'Production stage actual start is immutable once set';
        END IF;
        IF OLD.actual_end_at IS NOT NULL
           AND NEW.actual_end_at IS DISTINCT FROM OLD.actual_end_at THEN
            RAISE EXCEPTION 'Production stage actual end is immutable once set';
        END IF;

        IF OLD.status = 'pending' AND NEW.status = 'in_progress' THEN
            IF NEW.actual_start_at IS NULL
               OR NEW.actual_end_at IS NOT NULL
               OR NEW.pause_reason <> '' THEN
                RAISE EXCEPTION 'Started stages require actual start and no end or pause reason';
            END IF;
            IF NEW.good_quantity <> OLD.good_quantity
               OR NEW.defective_quantity <> OLD.defective_quantity THEN
                RAISE EXCEPTION 'Stage quantities cannot change when starting';
            END IF;
        ELSIF OLD.status = 'in_progress' AND NEW.status = 'paused' THEN
            IF NEW.actual_start_at IS NULL
               OR NEW.actual_end_at IS NOT NULL
               OR NEW.pause_reason = '' THEN
                RAISE EXCEPTION 'Paused stages require start, no end and a pause reason';
            END IF;
            IF NEW.good_quantity <> OLD.good_quantity
               OR NEW.defective_quantity <> OLD.defective_quantity THEN
                RAISE EXCEPTION 'Stage quantities cannot change when pausing';
            END IF;
        ELSIF OLD.status = 'paused' AND NEW.status = 'in_progress' THEN
            IF NEW.actual_start_at IS NULL
               OR NEW.actual_end_at IS NOT NULL
               OR NEW.pause_reason <> '' THEN
                RAISE EXCEPTION 'Resumed stages require start, no end and no pause reason';
            END IF;
            IF NEW.good_quantity <> OLD.good_quantity
               OR NEW.defective_quantity <> OLD.defective_quantity THEN
                RAISE EXCEPTION 'Stage quantities cannot change when resuming';
            END IF;
        ELSIF OLD.status = 'in_progress' AND NEW.status = 'completed' THEN
            IF NEW.actual_start_at IS NULL
               OR NEW.actual_end_at IS NULL
               OR NEW.actual_end_at < NEW.actual_start_at
               OR NEW.pause_reason <> '' THEN
                RAISE EXCEPTION 'Completed stages require ordered actual timestamps';
            END IF;
        ELSE
            RAISE EXCEPTION 'Invalid production stage status transition';
        END IF;

        IF NEW.status = 'in_progress' AND OLD.status <> 'in_progress' THEN
            SELECT status INTO v_job_status
              FROM production_productionjob
             WHERE id = NEW.job_id;
            IF v_job_status IS DISTINCT FROM 'in_progress' THEN
                RAISE EXCEPTION 'Production stage can only run while its job is in progress';
            END IF;

            IF EXISTS (
                SELECT 1 FROM production_productionissue i
                 WHERE i.job_id = NEW.job_id
                   AND i.status = 'open'
                   AND i.is_blocking = TRUE
            ) THEN
                RAISE EXCEPTION 'Cannot run a stage with an open blocking production issue';
            END IF;

            SELECT a.machine_id INTO v_machine_id
              FROM production_productionassignment a
             WHERE a.stage_id = NEW.id
               AND a.is_active = TRUE
             ORDER BY a.assigned_at DESC
             LIMIT 1;
            IF v_machine_id IS NULL THEN
                RAISE EXCEPTION 'Production stage requires an active machine assignment';
            END IF;

            IF NOT EXISTS (
                SELECT 1 FROM machines_machineproductionlog l
                 WHERE l.production_stage_id = NEW.id
                   AND l.machine_id = v_machine_id
                   AND l.ended_at IS NULL
            ) THEN
                RAISE EXCEPTION 'Production stage requires an active machine production log';
            END IF;

            IF EXISTS (
                SELECT 1
                  FROM production_productionstage s
                  JOIN production_productionassignment a
                    ON a.stage_id = s.id AND a.is_active = TRUE
                 WHERE s.id <> NEW.id
                   AND s.status = 'in_progress'
                   AND a.machine_id = v_machine_id
            ) THEN
                RAISE EXCEPTION 'Assigned machine is already running another production stage';
            END IF;

            IF NOT EXISTS (
                SELECT 1
                  FROM production_operatorassignment oa
                  JOIN machines_machineoperatorassignment moa
                    ON moa.operator_id = oa.operator_id
                   AND moa.machine_id = v_machine_id
                   AND moa.is_active = TRUE
                  JOIN accounts_user u ON u.id = oa.operator_id
                 WHERE oa.stage_id = NEW.id
                   AND oa.is_active = TRUE
                   AND (oa.machine_id IS NULL OR oa.machine_id = v_machine_id)
                   AND u.is_active = TRUE
                   AND u.is_staff = TRUE
            ) THEN
                RAISE EXCEPTION 'Production stage requires an authorized active operator';
            END IF;

            IF NOT EXISTS (
                SELECT 1 FROM machines_machine m
                 WHERE m.id = v_machine_id
                   AND m.is_active = TRUE
                   AND m.status = 'ready'
            ) THEN
                RAISE EXCEPTION 'Assigned machine is not ready';
            END IF;

            IF EXISTS (
                SELECT 1 FROM machines_machinedowntime d
                 WHERE d.machine_id = v_machine_id
                   AND d.ended_at IS NULL
            ) THEN
                RAISE EXCEPTION 'Assigned machine has active downtime';
            END IF;

            IF EXISTS (
                SELECT 1 FROM machines_machinemaintenance mt
                 WHERE mt.machine_id = v_machine_id
                   AND mt.status = 'in_progress'
            ) THEN
                RAISE EXCEPTION 'Assigned machine has maintenance in progress';
            END IF;
        END IF;

        IF OLD.status = 'in_progress' AND NEW.status IN ('paused', 'completed') THEN
            IF EXISTS (
                SELECT 1 FROM machines_machineproductionlog l
                 WHERE l.production_stage_id = NEW.id
                   AND l.ended_at IS NULL
            ) THEN
                RAISE EXCEPTION 'Stage cannot pause or complete with an active machine production log';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER production_stage_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON production_productionstage
    FOR EACH ROW EXECUTE FUNCTION production_stage_guard();
    """,
    # Production machine assignments: no delete, active insert, one-way close.
    """
    CREATE OR REPLACE FUNCTION production_assignment_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_stage_status text;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Production machine assignments cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NOT NEW.is_active OR NEW.ended_at IS NOT NULL THEN
                RAISE EXCEPTION 'New production machine assignments must be active';
            END IF;
            SELECT status INTO v_stage_status
              FROM production_productionstage
             WHERE id = NEW.stage_id;
            IF v_stage_status IS NULL THEN
                RAISE EXCEPTION 'Production assignment stage does not exist';
            END IF;
            IF v_stage_status NOT IN ('pending', 'paused') THEN
                RAISE EXCEPTION 'Cannot assign a machine to a running or completed stage';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.stage_id IS DISTINCT FROM OLD.stage_id
           OR NEW.machine_id IS DISTINCT FROM OLD.machine_id
           OR NEW.assigned_by_id IS DISTINCT FROM OLD.assigned_by_id
           OR NEW.assigned_at IS DISTINCT FROM OLD.assigned_at
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Production assignment identity is immutable';
        END IF;

        IF OLD.is_active AND NOT NEW.is_active THEN
            IF NEW.ended_at IS NULL OR NEW.ended_at < OLD.assigned_at THEN
                RAISE EXCEPTION 'Deactivated production assignments require a valid ended timestamp';
            END IF;
        ELSE
            RAISE EXCEPTION 'Production assignment can only transition from active to inactive';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER production_assignment_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON production_productionassignment
    FOR EACH ROW EXECUTE FUNCTION production_assignment_guard();
    """,
    # Production operator assignments: no delete, active insert, one-way close.
    """
    CREATE OR REPLACE FUNCTION production_operator_assignment_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_stage_status text;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Production operator assignments cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NOT NEW.is_active OR NEW.ended_at IS NOT NULL THEN
                RAISE EXCEPTION 'New production operator assignments must be active';
            END IF;
            SELECT status INTO v_stage_status
              FROM production_productionstage
             WHERE id = NEW.stage_id;
            IF v_stage_status IS NULL THEN
                RAISE EXCEPTION 'Production operator assignment stage does not exist';
            END IF;
            IF v_stage_status = 'completed' THEN
                RAISE EXCEPTION 'Cannot assign an operator to a completed stage';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.stage_id IS DISTINCT FROM OLD.stage_id
           OR NEW.operator_id IS DISTINCT FROM OLD.operator_id
           OR NEW.machine_id IS DISTINCT FROM OLD.machine_id
           OR NEW.assigned_by_id IS DISTINCT FROM OLD.assigned_by_id
           OR NEW.assigned_at IS DISTINCT FROM OLD.assigned_at
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Production operator assignment identity is immutable';
        END IF;

        IF OLD.is_active AND NOT NEW.is_active THEN
            IF NEW.ended_at IS NULL OR NEW.ended_at < OLD.assigned_at THEN
                RAISE EXCEPTION 'Deactivated operator assignments require a valid ended timestamp';
            END IF;
        ELSE
            RAISE EXCEPTION 'Production operator assignment can only transition from active to inactive';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER production_operator_assignment_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON production_operatorassignment
    FOR EACH ROW EXECUTE FUNCTION production_operator_assignment_guard();
    """,
    # Production material usage: append-only, consistent with inventory usage.
    """
    CREATE OR REPLACE FUNCTION production_material_usage_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        inv RECORD;
        v_stage_job uuid;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Production material usage records are append-only and cannot be modified or deleted';
        END IF;

        SELECT material_id, location_id, lot_id, reservation_id, quantity, unit,
               reference_type, reference_id
          INTO inv
          FROM inventory_materialusage
         WHERE id = NEW.inventory_usage_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Production material usage must reference an inventory usage';
        END IF;
        IF inv.material_id IS DISTINCT FROM NEW.material_id
           OR inv.location_id IS DISTINCT FROM NEW.location_id
           OR inv.lot_id IS DISTINCT FROM NEW.lot_id
           OR inv.reservation_id IS DISTINCT FROM NEW.reservation_id
           OR inv.quantity IS DISTINCT FROM NEW.quantity
           OR inv.unit IS DISTINCT FROM NEW.unit THEN
            RAISE EXCEPTION 'Production material usage must match its inventory usage';
        END IF;
        IF inv.reference_type <> 'production_job'
           OR inv.reference_id IS DISTINCT FROM NEW.job_id THEN
            RAISE EXCEPTION 'Production material usage inventory record must reference the production job';
        END IF;

        IF NEW.stage_id IS NOT NULL THEN
            SELECT job_id INTO v_stage_job
              FROM production_productionstage
             WHERE id = NEW.stage_id;
            IF v_stage_job IS NULL OR v_stage_job IS DISTINCT FROM NEW.job_id THEN
                RAISE EXCEPTION 'Production material usage stage must belong to the production job';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER production_material_usage_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON production_productionmaterialusage
    FOR EACH ROW EXECUTE FUNCTION production_material_usage_guard();
    """,
    # Production waste: append-only, consistent with inventory usage or free-form.
    """
    CREATE OR REPLACE FUNCTION production_waste_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        inv RECORD;
        v_stage_job uuid;
    BEGIN
        IF TG_OP = 'UPDATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Production waste records are append-only and cannot be modified or deleted';
        END IF;

        IF NEW.stage_id IS NOT NULL THEN
            SELECT job_id INTO v_stage_job
              FROM production_productionstage
             WHERE id = NEW.stage_id;
            IF v_stage_job IS NULL OR v_stage_job IS DISTINCT FROM NEW.job_id THEN
                RAISE EXCEPTION 'Production waste stage must belong to the production job';
            END IF;
        END IF;

        IF NEW.inventory_usage_id IS NOT NULL THEN
            SELECT material_id, location_id, lot_id, quantity, unit,
                   reference_type, reference_id
              INTO inv
              FROM inventory_materialusage
             WHERE id = NEW.inventory_usage_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Production waste must reference an inventory usage';
            END IF;
            IF inv.material_id IS DISTINCT FROM NEW.material_id
               OR inv.location_id IS DISTINCT FROM NEW.location_id
               OR inv.lot_id IS DISTINCT FROM NEW.lot_id
               OR inv.quantity IS DISTINCT FROM NEW.quantity
               OR inv.unit IS DISTINCT FROM NEW.unit THEN
                RAISE EXCEPTION 'Production waste must match its inventory usage';
            END IF;
            IF inv.reference_type <> 'production_waste'
               OR inv.reference_id IS DISTINCT FROM NEW.id THEN
                RAISE EXCEPTION 'Production waste inventory record must reference the waste id';
            END IF;
        ELSE
            IF NEW.material_id IS NOT NULL
               OR NEW.location_id IS NOT NULL
               OR NEW.lot_id IS NOT NULL THEN
                RAISE EXCEPTION 'Non-inventory production waste cannot reference material, location or lot';
            END IF;
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER production_waste_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON production_productionwaste
    FOR EACH ROW EXECUTE FUNCTION production_waste_guard();
    """,
    # Production issues: immutable content, open-only resolution, no delete.
    """
    CREATE OR REPLACE FUNCTION production_issue_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_stage_job uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Production issues cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'open'
               OR NEW.resolved_by_id IS NOT NULL
               OR NEW.resolved_at IS NOT NULL
               OR NEW.resolution_note <> '' THEN
                RAISE EXCEPTION 'New production issues must be open without resolution metadata';
            END IF;
            IF NEW.stage_id IS NOT NULL THEN
                SELECT job_id INTO v_stage_job
                  FROM production_productionstage
                 WHERE id = NEW.stage_id;
                IF v_stage_job IS NULL OR v_stage_job IS DISTINCT FROM NEW.job_id THEN
                    RAISE EXCEPTION 'Production issue stage must belong to the production job';
                END IF;
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.job_id IS DISTINCT FROM OLD.job_id
           OR NEW.stage_id IS DISTINCT FROM OLD.stage_id
           OR NEW.issue_type IS DISTINCT FROM OLD.issue_type
           OR NEW.title IS DISTINCT FROM OLD.title
           OR NEW.description IS DISTINCT FROM OLD.description
           OR NEW.is_blocking IS DISTINCT FROM OLD.is_blocking
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Production issue content is immutable';
        END IF;

        IF OLD.status <> 'open' THEN
            RAISE EXCEPTION 'Resolved production issues are immutable';
        END IF;
        IF NEW.status <> 'resolved' THEN
            RAISE EXCEPTION 'Only open production issues can transition to resolved';
        END IF;
        IF NEW.resolved_by_id IS NULL
           OR NEW.resolved_at IS NULL
           OR NEW.resolution_note = '' THEN
            RAISE EXCEPTION 'Resolved production issues require resolver, timestamp and note';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER production_issue_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON production_productionissue
    FOR EACH ROW EXECUTE FUNCTION production_issue_guard();
    """,
    # Quality checks: append-only checklist, pending-only decision, no delete.
    """
    CREATE OR REPLACE FUNCTION production_quality_check_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_stage_job uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Production quality checks cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'pending'
               OR NEW.checked_by_id IS NOT NULL
               OR NEW.checked_at IS NOT NULL THEN
                RAISE EXCEPTION 'New quality checks must be pending without decision metadata';
            END IF;
            IF jsonb_typeof(NEW.checklist) <> 'array' THEN
                RAISE EXCEPTION 'Quality check checklist must be a JSON array';
            END IF;
            IF NEW.stage_id IS NOT NULL THEN
                SELECT job_id INTO v_stage_job
                  FROM production_productionstage
                 WHERE id = NEW.stage_id;
                IF v_stage_job IS NULL OR v_stage_job IS DISTINCT FROM NEW.job_id THEN
                    RAISE EXCEPTION 'Quality check stage must belong to the production job';
                END IF;
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.job_id IS DISTINCT FROM OLD.job_id
           OR NEW.stage_id IS DISTINCT FROM OLD.stage_id
           OR NEW.checklist IS DISTINCT FROM OLD.checklist
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Production quality check identity and checklist are immutable';
        END IF;

        IF OLD.status <> 'pending' THEN
            RAISE EXCEPTION 'Decided quality checks are immutable';
        END IF;
        IF NEW.status NOT IN ('passed', 'failed') THEN
            RAISE EXCEPTION 'Pending quality checks can only transition to passed or failed';
        END IF;
        IF NEW.checked_by_id IS NULL OR NEW.checked_at IS NULL THEN
            RAISE EXCEPTION 'Decided quality checks require checker and timestamp';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER production_quality_check_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON production_productionqualitycheck
    FOR EACH ROW EXECUTE FUNCTION production_quality_check_guard();
    """,
    # Outsourced production: immutable identity, lifecycle, no delete.
    """
    CREATE OR REPLACE FUNCTION production_outsourcing_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    DECLARE
        v_stage_job uuid;
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Outsourced production records cannot be deleted';
        END IF;

        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'planned'
               OR NEW.actual_start_at IS NOT NULL
               OR NEW.actual_end_at IS NOT NULL THEN
                RAISE EXCEPTION 'New outsourced production must be planned without actual timestamps';
            END IF;
            IF NEW.stage_id IS NOT NULL THEN
                SELECT job_id INTO v_stage_job
                  FROM production_productionstage
                 WHERE id = NEW.stage_id;
                IF v_stage_job IS NULL OR v_stage_job IS DISTINCT FROM NEW.job_id THEN
                    RAISE EXCEPTION 'Outsourced production stage must belong to the production job';
                END IF;
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.job_id IS DISTINCT FROM OLD.job_id
           OR NEW.stage_id IS DISTINCT FROM OLD.stage_id
           OR NEW.supplier_name IS DISTINCT FROM OLD.supplier_name
           OR NEW.description IS DISTINCT FROM OLD.description
           OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Outsourced production identity is immutable';
        END IF;

        IF OLD.actual_start_at IS NOT NULL
           AND NEW.actual_start_at IS DISTINCT FROM OLD.actual_start_at THEN
            RAISE EXCEPTION 'Outsourced production actual start is immutable once set';
        END IF;
        IF OLD.actual_end_at IS NOT NULL
           AND NEW.actual_end_at IS DISTINCT FROM OLD.actual_end_at THEN
            RAISE EXCEPTION 'Outsourced production actual end is immutable once set';
        END IF;

        IF OLD.status = 'planned' AND NEW.status = 'in_progress' THEN
            IF NEW.actual_start_at IS NULL OR NEW.actual_end_at IS NOT NULL THEN
                RAISE EXCEPTION 'In-progress outsourcing requires actual start and no end';
            END IF;
            IF NEW.cost_toman IS DISTINCT FROM OLD.cost_toman
               OR NEW.external_reference IS DISTINCT FROM OLD.external_reference THEN
                RAISE EXCEPTION 'Starting outsourcing cannot change cost or reference';
            END IF;
        ELSIF OLD.status = 'in_progress' AND NEW.status = 'completed' THEN
            IF NEW.actual_start_at IS NULL
               OR NEW.actual_end_at IS NULL
               OR NEW.actual_end_at < NEW.actual_start_at THEN
                RAISE EXCEPTION 'Completed outsourcing requires ordered actual timestamps';
            END IF;
        ELSIF OLD.status = 'planned' AND NEW.status = 'cancelled' THEN
            IF NEW.actual_start_at IS NOT NULL OR NEW.actual_end_at IS NOT NULL THEN
                RAISE EXCEPTION 'Cancelled planned outsourcing cannot have actual timestamps';
            END IF;
        ELSIF OLD.status = 'in_progress' AND NEW.status = 'cancelled' THEN
            IF NEW.actual_start_at IS NULL THEN
                RAISE EXCEPTION 'Cancelled in-progress outsourcing requires actual start';
            END IF;
            IF NEW.actual_end_at IS NOT NULL
               AND NEW.actual_end_at < NEW.actual_start_at THEN
                RAISE EXCEPTION 'Outsourcing actual end cannot precede start';
            END IF;
        ELSE
            RAISE EXCEPTION 'Invalid outsourced production status transition';
        END IF;
        RETURN NEW;
    END;
    $$;
    """,
    """
    CREATE TRIGGER production_outsourcing_guard_trg
    BEFORE INSERT OR UPDATE OR DELETE ON production_outsourcedproduction
    FOR EACH ROW EXECUTE FUNCTION production_outsourcing_guard();
    """,
    # Idempotency records: append-only.
    """
    CREATE OR REPLACE FUNCTION production_idempotency_guard()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        RAISE EXCEPTION 'Production idempotency records are append-only';
    END;
    $$;
    """,
    """
    CREATE TRIGGER production_idempotency_guard_trg
    BEFORE UPDATE OR DELETE ON production_productionidempotencyrecord
    FOR EACH ROW EXECUTE FUNCTION production_idempotency_guard();
    """,
]


REVERSE_SQL = [
    "DROP TRIGGER IF EXISTS production_idempotency_guard_trg ON production_productionidempotencyrecord;",
    "DROP FUNCTION IF EXISTS production_idempotency_guard();",
    "DROP TRIGGER IF EXISTS production_outsourcing_guard_trg ON production_outsourcedproduction;",
    "DROP FUNCTION IF EXISTS production_outsourcing_guard();",
    "DROP TRIGGER IF EXISTS production_quality_check_guard_trg ON production_productionqualitycheck;",
    "DROP FUNCTION IF EXISTS production_quality_check_guard();",
    "DROP TRIGGER IF EXISTS production_issue_guard_trg ON production_productionissue;",
    "DROP FUNCTION IF EXISTS production_issue_guard();",
    "DROP TRIGGER IF EXISTS production_waste_guard_trg ON production_productionwaste;",
    "DROP FUNCTION IF EXISTS production_waste_guard();",
    "DROP TRIGGER IF EXISTS production_material_usage_guard_trg ON production_productionmaterialusage;",
    "DROP FUNCTION IF EXISTS production_material_usage_guard();",
    "DROP TRIGGER IF EXISTS production_operator_assignment_guard_trg ON production_operatorassignment;",
    "DROP FUNCTION IF EXISTS production_operator_assignment_guard();",
    "DROP TRIGGER IF EXISTS production_assignment_guard_trg ON production_productionassignment;",
    "DROP FUNCTION IF EXISTS production_assignment_guard();",
    "DROP TRIGGER IF EXISTS production_stage_guard_trg ON production_productionstage;",
    "DROP FUNCTION IF EXISTS production_stage_guard();",
    "DROP TRIGGER IF EXISTS production_job_guard_trg ON production_productionjob;",
    "DROP FUNCTION IF EXISTS production_job_guard();",
]


class Migration(migrations.Migration):

    dependencies = [
        ("production", "0001_initial"),
        ("machines", "0002_machines_triggers"),
        ("inventory", "0002_inventory_triggers"),
    ]

    operations = [
        migrations.RunSQL(FORWARD_SQL, REVERSE_SQL),
    ]
