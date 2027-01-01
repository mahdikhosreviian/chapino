"""PostgreSQL migration and trigger integrity tests for Sprint 6.

Verifies migration apply/rollback/reapply for Inventory, Machines and
Production, presence of all 22 integrity triggers and the database backstop
for ledger continuity, immutability, one-way transitions, machine exclusivity
and append-only history.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import IntegrityError, ProgrammingError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.inventory import services as inventory_services
from apps.inventory.constants import (
    MovementType,
    ReservationStatus,
    StockCountStatus,
)
from apps.inventory.models import (
    InventoryIdempotencyRecord,
    MaterialUsage,
    StockAdjustment,
    StockCount,
    StockMovement,
    StockReservation,
)
from apps.machines import services as machine_services
from apps.machines.constants import (
    DowntimeType,
    MachineStatus,
    MaintenanceStatus,
    MaintenanceType,
)
from apps.machines.models import (
    Machine,
    MachineDowntime,
    MachineIdempotencyRecord,
    MachineMaintenance,
    MachineOperatorAssignment,
    MachineProductionLog,
)
from apps.production import services as production_services
from apps.production.constants import (
    IssueStatus,
    JobStatus,
    OutsourcingStatus,
    QualityCheckStatus,
    StageStatus,
)
from apps.production.models import (
    OutsourcedProduction,
    ProductionAssignment,
    ProductionIdempotencyRecord,
    ProductionIssue,
    ProductionJob,
    ProductionMaterialUsage,
    ProductionQualityCheck,
    ProductionStage,
    ProductionWaste,
)
from tests.files_helpers import make_raw_order
from tests.sprint6_helpers import (
    all_inventory_staff,
    all_machine_staff,
    all_production_staff,
    assign_and_start_stage,
    future_window,
    grant_inventory_permissions,
    key,
    make_inventory_setup,
    make_machine,
    make_machine_staff,
    make_production_setup,
    make_ready_order,
    start_ready_job,
)

INVENTORY_LEAF = ("inventory", "0002_inventory_triggers")
MACHINES_LEAF = ("machines", "0002_machines_triggers")
PRODUCTION_LEAF = ("production", "0002_production_triggers")

INVENTORY_TRIGGERS = (
    "inventory_movement_guard_trg",
    "inventory_reservation_guard_trg",
    "inventory_stock_count_guard_trg",
    "inventory_adjustment_guard_trg",
    "inventory_usage_guard_trg",
    "inventory_idempotency_guard_trg",
)

MACHINES_TRIGGERS = (
    "machines_machine_guard_trg",
    "machines_maintenance_guard_trg",
    "machines_downtime_guard_trg",
    "machines_operator_assignment_guard_trg",
    "machines_production_log_guard_trg",
    "machines_idempotency_guard_trg",
)

PRODUCTION_TRIGGERS = (
    "production_job_guard_trg",
    "production_stage_guard_trg",
    "production_assignment_guard_trg",
    "production_operator_assignment_guard_trg",
    "production_material_usage_guard_trg",
    "production_waste_guard_trg",
    "production_issue_guard_trg",
    "production_quality_check_guard_trg",
    "production_outsourcing_guard_trg",
    "production_idempotency_guard_trg",
)

INVENTORY_TABLES = (
    "inventory_materialcategory",
    "inventory_material",
    "inventory_warehouse",
    "inventory_stocklocation",
    "inventory_materiallot",
    "inventory_stockmovement",
    "inventory_stockreservation",
    "inventory_stockcount",
    "inventory_stockadjustment",
    "inventory_materialusage",
    "inventory_inventoryidempotencyrecord",
)

MACHINES_TABLES = (
    "machines_machine",
    "machines_machinecapability",
    "machines_machinematerialcompatibility",
    "machines_machinemaintenance",
    "machines_machinedowntime",
    "machines_machineoperatorassignment",
    "machines_machineproductionlog",
    "machines_machineidempotencyrecord",
)

PRODUCTION_TABLES = (
    "production_productionstagetemplate",
    "production_productionjob",
    "production_productionstage",
    "production_productionassignment",
    "production_operatorassignment",
    "production_productionmaterialusage",
    "production_productionwaste",
    "production_productionissue",
    "production_productionqualitycheck",
    "production_outsourcedproduction",
    "production_productionidempotencyrecord",
)


@contextmanager
def _blocked():
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            yield


def _assert_triggers_present(triggers):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT tgname
              FROM pg_trigger
             WHERE NOT tgisinternal
            """
        )
        names = {row[0] for row in cursor.fetchall()}
    for trigger in triggers:
        assert trigger in names, trigger


@pytest.mark.django_db(transaction=True)
def test_sprint6_migrations_apply_rollback_and_reapply_on_postgres():
    executor = MigrationExecutor(connection)
    applied_before = set(executor.loader.applied_migrations)
    executor.migrate(
        [("production", None), ("machines", None), ("inventory", None)]
    )
    executor.loader.build_graph()

    tables = set(connection.introspection.table_names())
    for table in INVENTORY_TABLES + MACHINES_TABLES + PRODUCTION_TABLES:
        assert table not in tables, table

    executor = MigrationExecutor(connection)
    executor.migrate([PRODUCTION_LEAF])
    executor.loader.build_graph()
    # Rebuild graph explicitly so leaf ordering stays deterministic.
    executor = MigrationExecutor(connection)
    executor.migrate([INVENTORY_LEAF, MACHINES_LEAF, PRODUCTION_LEAF])
    executor.loader.build_graph()

    tables = set(connection.introspection.table_names())
    for table in INVENTORY_TABLES + MACHINES_TABLES + PRODUCTION_TABLES:
        assert table in tables, table
    _assert_triggers_present(INVENTORY_TRIGGERS)
    _assert_triggers_present(MACHINES_TRIGGERS)
    _assert_triggers_present(PRODUCTION_TRIGGERS)

    # Unapplying inventory cascades to later dependent apps (for example
    # purchasing, finance and delivery). Restore every previously applied leaf
    # so later transactional tests keep the full schema.
    executor = MigrationExecutor(connection)
    applied_after = set(executor.loader.applied_migrations)
    missing_leaves = [
        leaf
        for leaf in executor.loader.graph.leaf_nodes()
        if leaf in applied_before and leaf not in applied_after
    ]
    if missing_leaves:
        executor.migrate(missing_leaves)
        executor.loader.build_graph()


@pytest.mark.django_db
def test_inventory_triggers_backstop_ledger_reservations_counts_adjustments_usage_and_idempotency():
    actor = all_inventory_staff()
    setup = make_inventory_setup(actor, receipt="50.000")
    material = setup["material"]
    location = setup["location"]
    movement = setup["movement"]
    order = make_raw_order()

    # Ledger: append-only, continuous sequence/balance, lot consistency.
    with _blocked():
        StockMovement.objects.filter(pk=movement.pk).update(reason="Tampered")
    with _blocked():
        StockMovement.objects.filter(pk=movement.pk).delete()
    with _blocked():
        StockMovement.objects.create(
            material=material,
            location=location,
            movement_type=MovementType.ISSUE,
            quantity_delta=Decimal("-1.000"),
            balance_after=Decimal("49.000"),
            sequence_number=5,
            reason="Bad sequence",
            created_by=actor,
        )
    with _blocked():
        StockMovement.objects.create(
            material=material,
            location=location,
            movement_type=MovementType.ISSUE,
            quantity_delta=Decimal("-1.000"),
            balance_after=Decimal("48.000"),
            sequence_number=2,
            reason="Wrong balance",
            created_by=actor,
        )
    tracked_setup = make_inventory_setup(actor, lot_tracked=True, receipt=None)
    with _blocked():
        StockMovement.objects.create(
            material=tracked_setup["material"],
            location=tracked_setup["location"],
            movement_type=MovementType.RECEIPT,
            quantity_delta=Decimal("1.000"),
            balance_after=Decimal("1.000"),
            sequence_number=1,
            reason="Tracked material without lot",
            created_by=actor,
        )
    with _blocked():
        StockMovement.objects.create(
            material=material,
            location=location,
            lot=tracked_setup["lot"],
            movement_type=MovementType.RECEIPT,
            quantity_delta=Decimal("1.000"),
            balance_after=Decimal("51.000"),
            sequence_number=2,
            reason="Lot belongs to another material",
            created_by=actor,
        )

    # Reservations: availability bound, immutable core, status invariants.
    reservation = inventory_services.reserve_stock(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        order_id=order.id,
        quantity="10.000",
        idempotency_key=key("reserve"),
    )
    with _blocked():
        StockReservation.objects.filter(pk=reservation.pk).delete()
    with _blocked():
        StockReservation.objects.filter(pk=reservation.pk).update(
            quantity=Decimal("20.000")
        )
    with _blocked():
        StockReservation.objects.filter(pk=reservation.pk).update(
            status=ReservationStatus.RELEASED
        )
    with _blocked():
        StockReservation.objects.create(
            material=material,
            location=location,
            order=order,
            quantity=Decimal("100.000"),
            status=ReservationStatus.ACTIVE,
            reserved_by=actor,
        )
    with _blocked():
        StockReservation.objects.create(
            material=material,
            location=location,
            order=order,
            quantity=Decimal("1.000"),
            quantity_consumed=Decimal("1.000"),
            status=ReservationStatus.PARTIALLY_CONSUMED,
            reserved_by=actor,
        )
    second_reservation = inventory_services.reserve_stock(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        order_id=order.id,
        quantity="5.000",
        idempotency_key=key("reserve-2"),
    )
    with transaction.atomic():
        StockReservation.objects.filter(pk=second_reservation.pk).update(
            quantity_consumed=Decimal("2.000"),
            status=ReservationStatus.PARTIALLY_CONSUMED,
        )
    with _blocked():
        StockReservation.objects.filter(pk=second_reservation.pk).update(
            quantity_consumed=Decimal("1.000")
        )

    # Stock counts: draft start, immutable identity/quantities, one-way confirm.
    count = inventory_services.create_stock_count(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        counted_quantity="40.000",
        idempotency_key=key("count"),
    )
    with _blocked():
        StockCount.objects.filter(pk=count.pk).delete()
    with _blocked():
        StockCount.objects.filter(pk=count.pk).update(
            counted_quantity=Decimal("41.000")
        )
    with _blocked():
        StockCount.objects.filter(pk=count.pk).update(
            status=StockCountStatus.CONFIRMED
        )
    with _blocked():
        StockCount.objects.create(
            material=material,
            location=location,
            system_quantity=Decimal("50.000"),
            counted_quantity=Decimal("40.000"),
            difference_quantity=Decimal("5.000"),
            counted_by=actor,
        )
    inventory_services.confirm_stock_count(
        actor=actor,
        count_id=count.id,
        reason="Synthetic count difference",
        idempotency_key=key("confirm-count"),
    )
    with _blocked():
        StockCount.objects.filter(pk=count.pk).update(reason="Tampered")

    # Adjustments: append-only and linked consistently to movement/count.
    adjustment = StockAdjustment.objects.get(stock_count=count)
    with _blocked():
        StockAdjustment.objects.filter(pk=adjustment.pk).update(
            reason="Tampered"
        )
    with _blocked():
        StockAdjustment.objects.filter(pk=adjustment.pk).delete()
    receipt_movement = inventory_services.record_stock_receipt(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        quantity="5.000",
        reason="Synthetic receipt",
        idempotency_key=key("receipt-2"),
    )
    with _blocked():
        StockAdjustment.objects.create(
            material=material,
            location=location,
            quantity_delta=Decimal("5.000"),
            reason="Adjustment must reference an adjustment movement",
            stock_movement=receipt_movement,
            adjusted_by=actor,
        )

    # Material usages: append-only and consistent with issue movement/unit.
    usage = inventory_services.consume_stock(
        actor=actor,
        material_id=material.id,
        location_id=location.id,
        quantity="2.000",
        unit=material.unit,
        reason="Synthetic consumption",
        idempotency_key=key("consume"),
    )
    with _blocked():
        MaterialUsage.objects.filter(pk=usage.pk).update(request_id="tampered")
    with _blocked():
        MaterialUsage.objects.filter(pk=usage.pk).delete()
    with _blocked():
        MaterialUsage.objects.create(
            material=material,
            location=location,
            quantity=Decimal("5.000"),
            unit=material.unit,
            stock_movement=receipt_movement,
            recorded_by=actor,
        )

    # Idempotency records: append-only.
    record = InventoryIdempotencyRecord.objects.filter(actor=actor).first()
    assert record is not None
    with _blocked():
        InventoryIdempotencyRecord.objects.filter(pk=record.pk).update(
            request_hash="0" * 64
        )
    with _blocked():
        InventoryIdempotencyRecord.objects.filter(pk=record.pk).delete()


@pytest.mark.django_db
def test_machines_triggers_backstop_status_maintenance_downtime_assignments_logs_and_idempotency():
    actor = all_machine_staff()
    machine = make_machine(actor)

    # Machine status consistency.
    with _blocked():
        Machine.objects.filter(pk=machine.pk).update(status=MachineStatus.BROKEN)
    with _blocked():
        Machine.objects.filter(pk=machine.pk).update(status=MachineStatus.REPAIR)

    # Downtime lifecycle and core immutability.
    downtime = machine_services.start_downtime(
        actor=actor,
        machine_id=machine.id,
        downtime_type=DowntimeType.BREAKDOWN,
        reason="Synthetic breakdown",
        idempotency_key=key("downtime"),
    )
    with _blocked():
        Machine.objects.filter(pk=machine.pk).update(status=MachineStatus.READY)
    with _blocked():
        MachineDowntime.objects.filter(pk=downtime.pk).delete()
    with _blocked():
        MachineDowntime.objects.filter(pk=downtime.pk).update(reason="Tampered")
    with _blocked():
        MachineDowntime.objects.filter(pk=downtime.pk).update(
            ended_at=timezone.now()
        )
    with _blocked():
        MachineDowntime.objects.create(
            machine=machine,
            downtime_type=DowntimeType.OTHER,
            reason="Invalid insert with end metadata",
            started_at=timezone.now(),
            ended_at=timezone.now(),
            resolved_by=actor,
            created_by=actor,
        )
    machine_services.end_downtime(
        actor=actor, downtime_id=downtime.id, idempotency_key=key("end-downtime")
    )
    with _blocked():
        MachineDowntime.objects.filter(pk=downtime.pk).update(notes="Tampered")

    # Maintenance lifecycle and immutable fields.
    start_at, end_at = future_window()
    maintenance = machine_services.schedule_maintenance(
        actor=actor,
        machine_id=machine.id,
        title="Synthetic maintenance",
        maintenance_type=MaintenanceType.PREVENTIVE,
        scheduled_start_at=start_at,
        scheduled_end_at=end_at,
        idempotency_key=key("maintenance"),
    )
    with _blocked():
        MachineMaintenance.objects.filter(pk=maintenance.pk).delete()
    with _blocked():
        MachineMaintenance.objects.filter(pk=maintenance.pk).update(
            title="Tampered"
        )
    with _blocked():
        MachineMaintenance.objects.filter(pk=maintenance.pk).update(
            status=MaintenanceStatus.COMPLETED
        )
    with _blocked():
        MachineMaintenance.objects.create(
            machine=machine,
            title="Invalid maintenance insert",
            maintenance_type=MaintenanceType.PREVENTIVE,
            status=MaintenanceStatus.IN_PROGRESS,
            scheduled_start_at=start_at,
            scheduled_end_at=end_at,
            actual_start_at=timezone.now(),
            created_by=actor,
        )
    machine_services.start_maintenance(
        actor=actor,
        maintenance_id=maintenance.id,
        idempotency_key=key("start-maintenance"),
    )
    with _blocked():
        MachineMaintenance.objects.filter(pk=maintenance.pk).update(
            actual_start_at=timezone.now()
        )
    with _blocked():
        Machine.objects.filter(pk=machine.pk).update(status=MachineStatus.READY)
    machine_services.complete_maintenance(
        actor=actor,
        maintenance_id=maintenance.id,
        idempotency_key=key("complete-maintenance"),
    )
    with _blocked():
        MachineMaintenance.objects.filter(pk=maintenance.pk).update(
            notes="Tampered"
        )
    with _blocked():
        Machine.objects.filter(pk=machine.pk).update(status=MachineStatus.REPAIR)

    # Operator assignment invariants.
    assignment = machine_services.assign_machine_operator(
        actor=actor,
        machine_id=machine.id,
        operator_id=actor.id,
        idempotency_key=key("operator-assignment"),
    )
    with _blocked():
        MachineOperatorAssignment.objects.filter(pk=assignment.pk).delete()
    with _blocked():
        MachineOperatorAssignment.objects.filter(pk=assignment.pk).update(
            notes="Active assignment tampered"
        )
    with _blocked():
        MachineOperatorAssignment.objects.filter(pk=assignment.pk).update(
            operator=make_machine_staff()
        )
    with _blocked():
        MachineOperatorAssignment.objects.create(
            machine=machine,
            operator=make_machine_staff(),
            is_active=False,
            assigned_by=actor,
            assigned_at=timezone.now(),
            ended_at=timezone.now(),
        )
    machine_services.deactivate_machine_operator(
        actor=actor,
        assignment_id=assignment.id,
        idempotency_key=key("deactivate-operator"),
    )
    with _blocked():
        MachineOperatorAssignment.objects.filter(pk=assignment.pk).update(
            notes="Inactive assignment tampered"
        )

    # Production log invariants.
    log = machine_services.open_stage_log(
        actor=actor,
        machine=machine,
        production_job_id=uuid.uuid4(),
        production_stage_id=uuid.uuid4(),
        operator=actor,
    )
    with _blocked():
        MachineProductionLog.objects.filter(pk=log.pk).delete()
    with _blocked():
        MachineProductionLog.objects.filter(pk=log.pk).update(
            notes="Active log tampered"
        )
    with _blocked():
        MachineProductionLog.objects.filter(pk=log.pk).update(
            ended_at=log.started_at - timedelta(minutes=5)
        )
    with _blocked():
        MachineProductionLog.objects.create(
            machine=machine,
            production_job_id=uuid.uuid4(),
            production_stage_id=uuid.uuid4(),
            started_at=timezone.now(),
            ended_at=timezone.now(),
            created_by=actor,
        )
    machine_services.close_stage_log(
        actor=actor,
        production_stage_id=log.production_stage_id,
        good_quantity=3,
        defective_quantity=1,
    )
    with _blocked():
        MachineProductionLog.objects.filter(pk=log.pk).update(
            notes="Closed log tampered"
        )

    # Idempotency records: append-only.
    record = MachineIdempotencyRecord.objects.filter(actor=actor).first()
    assert record is not None
    with _blocked():
        MachineIdempotencyRecord.objects.filter(pk=record.pk).update(
            request_hash="0" * 64
        )
    with _blocked():
        MachineIdempotencyRecord.objects.filter(pk=record.pk).delete()


@pytest.mark.django_db
def test_production_job_and_stage_triggers_backstop_lifecycle_readiness_and_exclusivity():
    prod_actor = all_production_staff()
    machine_actor = all_machine_staff()
    setup = make_production_setup(
        production_actor=prod_actor,
        machine_actor=machine_actor,
        stage_count=2,
    )
    job = setup["job"]
    machine = setup["machine"]
    operator = setup["operator"]
    stage1, stage2 = list(job.stages.order_by("sequence"))

    # Job: no delete, immutable snapshot/identity, controlled lifecycle.
    with _blocked():
        ProductionJob.objects.filter(pk=job.pk).delete()
    with _blocked():
        ProductionJob.objects.filter(pk=job.pk).update(approved_versions=[])
    with _blocked():
        ProductionJob.objects.filter(pk=job.pk).update(
            readiness_snapshot_hash="0" * 64
        )
    with _blocked():
        ProductionJob.objects.filter(pk=job.pk).update(
            job_number="PRD-" + "0" * 32
        )
    with _blocked():
        ProductionJob.objects.filter(pk=job.pk).update(
            status=JobStatus.COMPLETED
        )
    fresh = make_ready_order()
    with _blocked():
        ProductionJob.objects.create(
            order=fresh["order"],
            job_number="PRD-" + uuid.uuid4().hex.upper(),
            status=JobStatus.IN_PROGRESS,
            approved_versions=[],
            readiness_snapshot_hash="b" * 64,
            actual_start_at=timezone.now(),
            created_by=prod_actor,
        )
    with _blocked():
        ProductionJob.objects.create(
            order=make_ready_order()["order"],
            job_number="PRD-" + uuid.uuid4().hex.upper(),
            status=JobStatus.PLANNED,
            approved_versions=[],
            readiness_snapshot_hash="c" * 64,
            actual_cost_toman=1000,
            cost_reason="Invalid on planned insert",
            created_by=prod_actor,
        )

    # Stage: no delete, immutable definition, pending-only insert.
    with _blocked():
        ProductionStage.objects.filter(pk=stage1.pk).delete()
    with _blocked():
        ProductionStage.objects.filter(pk=stage1.pk).update(name="Tampered")
    with _blocked():
        ProductionStage.objects.filter(pk=stage1.pk).update(sequence=99)
    with _blocked():
        ProductionStage.objects.create(
            job=job,
            code="direct_invalid",
            name="Invalid direct stage",
            sequence=3,
            status=StageStatus.IN_PROGRESS,
            actual_start_at=timezone.now(),
        )
    # Stage cannot run while job is planned.
    with _blocked():
        ProductionStage.objects.filter(pk=stage1.pk).update(
            status=StageStatus.IN_PROGRESS, actual_start_at=timezone.now()
        )

    start_ready_job(job, prod_actor)
    with _blocked():
        ProductionJob.objects.filter(pk=job.pk).update(
            actual_start_at=timezone.now() + timedelta(minutes=1)
        )
    with _blocked():
        ProductionJob.objects.filter(pk=job.pk).update(
            status=JobStatus.PLANNED
        )

    # Open blocking issue blocks stage start at the database layer.
    blocking = production_services.create_production_issue(
        actor=prod_actor,
        job_id=job.id,
        issue_type="quality",
        title="Blocking trigger issue",
        is_blocking=True,
        idempotency_key=key("blocking-issue"),
    )
    with _blocked():
        ProductionStage.objects.filter(pk=stage1.pk).update(
            status=StageStatus.IN_PROGRESS, actual_start_at=timezone.now()
        )
    production_services.resolve_production_issue(
        actor=prod_actor,
        issue_id=blocking.id,
        resolution_note="Resolved for trigger test",
        idempotency_key=key("resolve-blocking"),
    )
    # Missing active machine assignment blocks stage start.
    with _blocked():
        ProductionStage.objects.filter(pk=stage1.pk).update(
            status=StageStatus.IN_PROGRESS, actual_start_at=timezone.now()
        )

    production_services.assign_machine(
        actor=prod_actor,
        job_id=job.id,
        stage_id=stage1.id,
        machine_id=machine.id,
        idempotency_key=key("assign-machine"),
    )
    production_services.assign_operator(
        actor=prod_actor,
        job_id=job.id,
        stage_id=stage1.id,
        operator_id=operator.id,
        idempotency_key=key("assign-operator"),
    )
    # Active machine log is required for stage start.
    with _blocked():
        ProductionStage.objects.filter(pk=stage1.pk).update(
            status=StageStatus.IN_PROGRESS, actual_start_at=timezone.now()
        )
    production_services.start_stage(
        actor=prod_actor,
        stage_id=stage1.id,
        idempotency_key=key("start-stage"),
    )
    # Stage cannot complete/pause while its machine log is still active.
    with _blocked():
        ProductionStage.objects.filter(pk=stage1.pk).update(
            status=StageStatus.COMPLETED, actual_end_at=timezone.now()
        )
    with _blocked():
        ProductionStage.objects.filter(pk=stage1.pk).update(
            status=StageStatus.PAUSED, pause_reason="Still logging"
        )
    production_services.complete_stage(
        actor=prod_actor,
        stage_id=stage1.id,
        good_quantity=4,
        defective_quantity=0,
        idempotency_key=key("complete-stage"),
    )
    with _blocked():
        ProductionStage.objects.filter(pk=stage1.pk).update(
            notes="Completed stage tampered"
        )

    # Stage assignment triggers.
    machine_assignment = ProductionAssignment.objects.get(
        stage=stage1, is_active=True
    )
    with _blocked():
        ProductionAssignment.objects.filter(pk=machine_assignment.pk).delete()
    with _blocked():
        ProductionAssignment.objects.filter(pk=machine_assignment.pk).update(
            notes="Active assignment tampered"
        )
    with _blocked():
        ProductionAssignment.objects.create(
            stage=stage1,
            machine=machine,
            is_active=False,
            assigned_by=prod_actor,
            assigned_at=timezone.now(),
            ended_at=timezone.now(),
        )
    with _blocked():
        ProductionAssignment.objects.filter(pk=machine_assignment.pk).update(
            is_active=False
        )

    # Prepare stage2 for trigger readiness checks.
    production_services.assign_machine(
        actor=prod_actor,
        job_id=job.id,
        stage_id=stage2.id,
        machine_id=machine.id,
        idempotency_key=key("assign-machine-2"),
    )
    production_services.assign_operator(
        actor=prod_actor,
        job_id=job.id,
        stage_id=stage2.id,
        operator_id=operator.id,
        idempotency_key=key("assign-operator-2"),
    )
    log = machine_services.open_stage_log(
        actor=machine_actor,
        machine=machine,
        production_job_id=job.id,
        production_stage_id=stage2.id,
        operator=operator,
    )
    # Active downtime that leaves machine ready still blocks stage start.
    downtime = machine_services.start_downtime(
        actor=machine_actor,
        machine_id=machine.id,
        downtime_type=DowntimeType.OTHER,
        reason="Synthetic active downtime",
        idempotency_key=key("active-downtime"),
    )
    with _blocked():
        ProductionStage.objects.filter(pk=stage2.pk).update(
            status=StageStatus.IN_PROGRESS, actual_start_at=timezone.now()
        )
    machine_services.end_downtime(
        actor=machine_actor,
        downtime_id=downtime.id,
        idempotency_key=key("end-active-downtime"),
    )
    # Machine not ready (broken while downtime active) blocks stage start.
    breakdown = machine_services.start_downtime(
        actor=machine_actor,
        machine_id=machine.id,
        downtime_type=DowntimeType.BREAKDOWN,
        reason="Synthetic breakdown",
        idempotency_key=key("stage-breakdown"),
    )
    with _blocked():
        ProductionStage.objects.filter(pk=stage2.pk).update(
            status=StageStatus.IN_PROGRESS, actual_start_at=timezone.now()
        )
    machine_services.end_downtime(
        actor=machine_actor,
        downtime_id=breakdown.id,
        idempotency_key=key("end-stage-breakdown"),
    )
    machine_services.close_stage_log(
        actor=machine_actor,
        production_stage_id=stage2.id,
        notes="Trigger scenario closed",
    )
    assert MachineProductionLog.objects.get(pk=log.pk).ended_at is not None


@pytest.mark.django_db
def test_production_usage_waste_issue_quality_outsourcing_and_idempotency_triggers():
    prod_actor = all_production_staff()
    inv_actor = all_inventory_staff()
    grant_inventory_permissions(prod_actor, "consume_stock")
    material_setup = make_inventory_setup(
        inv_actor, receipt="100.000", lot_tracked=True
    )
    setup = make_production_setup(
        production_actor=prod_actor,
        material_setup=material_setup,
    )
    job = setup["job"]
    material = setup["material"]
    location = setup["location"]
    lot = setup["lot"]
    stage = job.stages.first()
    start_ready_job(job, prod_actor)
    stage = assign_and_start_stage(
        job, prod_actor, setup["machine"], setup["operator"]
    )

    # Production material usage: append-only, linked to the inventory usage.
    usage = production_services.record_material_usage(
        actor=prod_actor,
        stage_id=stage.id,
        material_id=material.id,
        location_id=location.id,
        quantity="2.000",
        reason="Synthetic production usage",
        lot_id=lot.id,
        idempotency_key=key("usage"),
    )
    with _blocked():
        ProductionMaterialUsage.objects.filter(pk=usage.pk).update(
            request_id="tampered"
        )
    with _blocked():
        ProductionMaterialUsage.objects.filter(pk=usage.pk).delete()
    mismatched_inv_usage = inventory_services.consume_stock(
        actor=inv_actor,
        material_id=material.id,
        location_id=location.id,
        quantity="1.000",
        unit=material.unit,
        reason="Synthetic inventory usage",
        lot_id=lot.id,
        reference_type="production_job",
        reference_id=job.id,
        idempotency_key=key("inv-usage"),
    )
    with _blocked():
        ProductionMaterialUsage.objects.create(
            job=job,
            stage=stage,
            material=material,
            location=location,
            lot=lot,
            quantity=Decimal("1.000"),
            unit="wrong-unit",
            inventory_usage=mismatched_inv_usage,
            recorded_by=prod_actor,
        )

    # Production waste: append-only, inventory linkage consistency.
    waste = production_services.record_production_waste(
        actor=prod_actor,
        stage_id=stage.id,
        quantity="1.250",
        reason="Synthetic material waste",
        material_id=material.id,
        location_id=location.id,
        lot_id=lot.id,
        idempotency_key=key("waste"),
    )
    non_material_waste = production_services.record_production_waste(
        actor=prod_actor,
        stage_id=stage.id,
        quantity="1.000",
        reason="Synthetic non-material waste",
        unit="sheet",
        idempotency_key=key("waste-free"),
    )
    for wasted in (waste, non_material_waste):
        with _blocked():
            ProductionWaste.objects.filter(pk=wasted.pk).delete()
        with _blocked():
            ProductionWaste.objects.filter(pk=wasted.pk).update(reason="tampered")
    with _blocked():
        ProductionWaste.objects.create(
            job=job,
            stage=stage,
            material=material,
            location=location,
            quantity=Decimal("1.000"),
            unit=material.unit,
            reason="Non-inventory waste with material link",
            recorded_by=prod_actor,
        )
    waste_inv_usage = inventory_services.consume_stock(
        actor=inv_actor,
        material_id=material.id,
        location_id=location.id,
        quantity="1.000",
        unit=material.unit,
        reason="Synthetic waste inventory usage",
        lot_id=lot.id,
        reference_type="production_waste",
        reference_id=waste.id,
        idempotency_key=key("waste-inv-usage"),
    )
    with _blocked():
        ProductionWaste.objects.create(
            job=job,
            stage=stage,
            material=material,
            location=location,
            lot=lot,
            inventory_usage=waste_inv_usage,
            quantity=Decimal("9.000"),
            unit=material.unit,
            reason="Waste mismatch",
            recorded_by=prod_actor,
        )

    # Production issues: immutable content, open-only resolution, no delete.
    issue = production_services.create_production_issue(
        actor=prod_actor,
        job_id=job.id,
        issue_type="quality",
        title="Synthetic trigger issue",
        idempotency_key=key("issue"),
    )
    with _blocked():
        ProductionIssue.objects.filter(pk=issue.pk).delete()
    with _blocked():
        ProductionIssue.objects.filter(pk=issue.pk).update(title="Tampered")
    with _blocked():
        ProductionIssue.objects.filter(pk=issue.pk).update(description="Tampered")
    with _blocked():
        ProductionIssue.objects.create(
            job=job,
            issue_type="quality",
            title="Resolved at insert",
            status=IssueStatus.RESOLVED,
            resolved_by=prod_actor,
            resolved_at=timezone.now(),
            resolution_note="Not allowed",
            created_by=prod_actor,
        )
    production_services.resolve_production_issue(
        actor=prod_actor,
        issue_id=issue.id,
        resolution_note="Resolved trigger issue",
        idempotency_key=key("resolve-issue"),
    )
    with _blocked():
        ProductionIssue.objects.filter(pk=issue.pk).update(
            resolution_note="Tampered"
        )

    # Quality checks: append-only checklist, pending-only decision, no delete.
    check = production_services.create_quality_check(
        actor=prod_actor,
        job_id=job.id,
        stage_id=stage.id,
        checklist=[{"code": "visual", "ok": True}],
        idempotency_key=key("qc"),
    )
    with _blocked():
        ProductionQualityCheck.objects.filter(pk=check.pk).delete()
    with _blocked():
        ProductionQualityCheck.objects.filter(pk=check.pk).update(
            checklist=[{"code": "changed"}]
        )
    with _blocked():
        ProductionQualityCheck.objects.filter(pk=check.pk).update(
            notes="Tampered pending check"
        )
    with _blocked():
        ProductionQualityCheck.objects.create(
            job=job,
            stage=stage,
            checklist={"not": "an array"},
            created_by=prod_actor,
        )
    with _blocked():
        ProductionQualityCheck.objects.create(
            job=job,
            stage=stage,
            status=QualityCheckStatus.PASSED,
            checklist=[],
            checked_by=prod_actor,
            checked_at=timezone.now(),
            created_by=prod_actor,
        )
    production_services.decide_quality_check(
        actor=prod_actor,
        check_id=check.id,
        status=QualityCheckStatus.PASSED,
        idempotency_key=key("decide-qc"),
    )
    with _blocked():
        ProductionQualityCheck.objects.filter(pk=check.pk).update(
            notes="Tampered decided check"
        )

    # Outsourcing: lifecycle, immutable identity/no delete.
    outsourcing = production_services.create_outsourced_production(
        actor=prod_actor,
        job_id=job.id,
        stage_id=stage.id,
        supplier_name="Synthetic Supplier",
        cost_toman=1000,
        idempotency_key=key("outsource"),
    )
    with _blocked():
        OutsourcedProduction.objects.filter(pk=outsourcing.pk).delete()
    with _blocked():
        OutsourcedProduction.objects.filter(pk=outsourcing.pk).update(
            supplier_name="Tampered"
        )
    with _blocked():
        OutsourcedProduction.objects.filter(pk=outsourcing.pk).update(
            status=OutsourcingStatus.COMPLETED
        )
    with _blocked():
        OutsourcedProduction.objects.create(
            job=job,
            supplier_name="Invalid direct outsourcing",
            status=OutsourcingStatus.IN_PROGRESS,
            actual_start_at=timezone.now(),
            created_by=prod_actor,
        )
    production_services.start_outsourced_production(
        actor=prod_actor,
        outsourcing_id=outsourcing.id,
        idempotency_key=key("start-outsource"),
    )
    with _blocked():
        OutsourcedProduction.objects.filter(pk=outsourcing.pk).update(
            actual_start_at=timezone.now() + timedelta(minutes=1)
        )
    production_services.complete_outsourced_production(
        actor=prod_actor,
        outsourcing_id=outsourcing.id,
        idempotency_key=key("complete-outsource"),
    )
    with _blocked():
        OutsourcedProduction.objects.filter(pk=outsourcing.pk).update(
            external_reference="Tampered"
        )

    # Idempotency record: append-only.
    record = ProductionIdempotencyRecord.objects.filter(actor=prod_actor).first()
    assert record is not None
    with _blocked():
        ProductionIdempotencyRecord.objects.filter(pk=record.pk).update(
            request_hash="0" * 64
        )
    with _blocked():
        ProductionIdempotencyRecord.objects.filter(pk=record.pk).delete()
