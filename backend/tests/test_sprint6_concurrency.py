"""Real PostgreSQL concurrency tests for Sprint 6 Inventory, Machines and Production.

Each worker opens an independent connection, waits on a barrier so operations
genuinely overlap and commits independently. Advisory locks, row locks, unique
constraints and triggers arbitrate conflicts.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from django.db import connections

from apps.audit.models import AuditLog
from apps.inventory import services as inventory_services
from apps.inventory.errors import InsufficientStock
from apps.inventory.models import (
    InventoryIdempotencyRecord,
    MaterialUsage,
    StockMovement,
    StockReservation,
)
from apps.machines.models import MachineProductionLog
from apps.production import services as production_services
from apps.production.errors import ProductionConflict, ProductionStageBlocked
from apps.production.models import (
    ProductionIdempotencyRecord,
    ProductionJob,
    ProductionStage,
)
from tests.catalog_helpers import unique_suffix
from tests.files_helpers import make_raw_order
from tests.sprint6_helpers import (
    all_inventory_staff,
    all_machine_staff,
    all_production_staff,
    key,
    make_inventory_setup,
    make_production_setup,
    make_ready_order,
    start_ready_job,
)

pytestmark = pytest.mark.django_db(transaction=True)

BARRIER_TIMEOUT = 20


def _run_in_thread(barrier, callable_):
    def runner():
        try:
            barrier.wait(timeout=BARRIER_TIMEOUT)
            return callable_()
        except Exception as exc:  # returned to main thread for assertions
            return exc
        finally:
            connections.close_all()

    return runner


def _execute_pair(first, second):
    barrier = threading.Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_run_in_thread(barrier, first)),
            executor.submit(_run_in_thread(barrier, second)),
        ]
        return [future.result(timeout=90) for future in futures]


def _split_results(results):
    successes = [
        result for result in results if not isinstance(result, Exception)
    ]
    failures = [result for result in results if isinstance(result, Exception)]
    return successes, failures


def test_concurrent_reservations_cannot_exceed_physical_stock():
    actor_one = all_inventory_staff()
    actor_two = all_inventory_staff()
    setup = make_inventory_setup(actor_one, receipt="10.000")
    material = setup["material"]
    location = setup["location"]
    order_one = make_raw_order()
    order_two = make_raw_order()

    results = _execute_pair(
        lambda: inventory_services.reserve_stock(
            actor=actor_one,
            material_id=material.id,
            location_id=location.id,
            order_id=order_one.id,
            quantity="8.000",
            idempotency_key="race-reserve-key-01",
        ),
        lambda: inventory_services.reserve_stock(
            actor=actor_two,
            material_id=material.id,
            location_id=location.id,
            order_id=order_two.id,
            quantity="8.000",
            idempotency_key="race-reserve-key-02",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], InsufficientStock), failures
    reservation = StockReservation.objects.get()
    assert reservation.quantity == Decimal("8.000")
    assert reservation.status == "active"
    assert StockReservation.objects.count() == 1
    assert inventory_services.get_physical_stock(
        actor=actor_one,
        material_id=material.id,
        location_id=location.id,
    ) == Decimal("10.000")
    assert inventory_services.get_available_stock(
        actor=actor_one,
        material_id=material.id,
        location_id=location.id,
    ) == Decimal("2.000")
    assert (
        AuditLog.objects.filter(
            action="inventory.stock.reserved",
            entity_id=str(reservation.pk),
        ).count()
        == 1
    )
    assert (
        InventoryIdempotencyRecord.objects.filter(
            operation="inventory.reservation.create"
        ).count()
        == 1
    )


def test_concurrent_consumption_cannot_drive_stock_negative():
    actor_one = all_inventory_staff()
    actor_two = all_inventory_staff()
    setup = make_inventory_setup(actor_one, receipt="10.000")
    material = setup["material"]
    location = setup["location"]

    results = _execute_pair(
        lambda: inventory_services.consume_stock(
            actor=actor_one,
            material_id=material.id,
            location_id=location.id,
            quantity="7.000",
            unit=material.unit,
            reason="Race consumption one",
            idempotency_key="race-consume-key-01",
        ),
        lambda: inventory_services.consume_stock(
            actor=actor_two,
            material_id=material.id,
            location_id=location.id,
            quantity="7.000",
            unit=material.unit,
            reason="Race consumption two",
            idempotency_key="race-consume-key-02",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], InsufficientStock), failures
    movements = list(
        StockMovement.objects.filter(material=material, location=location)
        .order_by("sequence_number")
    )
    assert [movement.sequence_number for movement in movements] == [1, 2]
    assert movements[0].balance_after == Decimal("10.000")
    assert movements[1].balance_after == Decimal("3.000")
    assert movements[-1].balance_after >= 0
    assert MaterialUsage.objects.count() == 1
    assert inventory_services.get_physical_stock(
        actor=actor_one,
        material_id=material.id,
        location_id=location.id,
    ) == Decimal("3.000")


def test_concurrent_duplicate_idempotent_request_returns_one_result():
    actor = all_inventory_staff()
    setup = make_inventory_setup(actor, receipt=None)
    material = setup["material"]
    location = setup["location"]

    def receive():
        return inventory_services.record_stock_receipt(
            actor=actor,
            material_id=material.id,
            location_id=location.id,
            quantity="5.000",
            reason="Race idempotent receipt",
            idempotency_key="race-receipt-same-key-01",
            request_id="req-race-receipt",
        )

    results = _execute_pair(receive, receive)
    successes, failures = _split_results(results)
    assert not failures, results
    assert successes[0].pk == successes[1].pk
    assert StockMovement.objects.filter(
        material=material, location=location
    ).count() == 1
    movement = StockMovement.objects.get(
        material=material, location=location
    )
    assert movement.sequence_number == 1
    assert movement.balance_after == Decimal("5.000")
    assert (
        InventoryIdempotencyRecord.objects.filter(
            operation="inventory.movement.receipt",
            idempotency_key="race-receipt-same-key-01",
        ).count()
        == 1
    )
    assert (
        AuditLog.objects.filter(
            action="inventory.stock.received",
            entity_id=str(movement.pk),
        ).count()
        == 1
    )


def test_concurrent_start_of_two_stages_sharing_machine_allows_one_running():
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
    stage_one, stage_two = list(job.stages.order_by("sequence"))
    for stage in (stage_one, stage_two):
        production_services.assign_machine(
            actor=prod_actor,
            job_id=job.id,
            stage_id=stage.id,
            machine_id=machine.id,
            idempotency_key=key("assign-machine"),
        )
        production_services.assign_operator(
            actor=prod_actor,
            job_id=job.id,
            stage_id=stage.id,
            operator_id=operator.id,
            idempotency_key=key("assign-operator"),
        )
    start_ready_job(job, prod_actor)

    results = _execute_pair(
        lambda: production_services.start_stage(
            actor=prod_actor,
            stage_id=stage_one.id,
            idempotency_key="race-stage-start-01",
        ),
        lambda: production_services.start_stage(
            actor=prod_actor,
            stage_id=stage_two.id,
            idempotency_key="race-stage-start-02",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], ProductionStageBlocked), failures
    assert ProductionStage.objects.filter(
        job=job, status="in_progress"
    ).count() == 1
    assert ProductionStage.objects.filter(job=job, status="pending").count() == 1
    assert MachineProductionLog.objects.filter(
        machine=machine, ended_at__isnull=True
    ).count() == 1
    assert (
        AuditLog.objects.filter(
            action="production.stage.started", entity_id=str(successes[0].pk)
        ).count()
        == 1
    )
    assert (
        ProductionIdempotencyRecord.objects.filter(
            operation="production.stage.start"
        ).count()
        == 1
    )


def test_concurrent_duplicate_job_creation_for_same_order_allows_one_job():
    actor = all_production_staff()
    ready = make_ready_order()
    production_services.create_stage_template(
        actor=actor,
        code=f"race_stage_{unique_suffix()[:8]}",
        name="Race Stage",
        sequence=1,
        idempotency_key=key("race-template"),
    )

    def create_job(worker_key):
        return production_services.create_production_job(
            actor=actor,
            order_id=ready["order"].id,
            idempotency_key=worker_key,
            request_id="req-race-job",
        )

    results = _execute_pair(
        lambda: create_job("race-job-create-01"),
        lambda: create_job("race-job-create-02"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], ProductionConflict), failures
    assert ProductionJob.objects.filter(order=ready["order"]).count() == 1
    assert ProductionStage.objects.count() == 1
    assert (
        AuditLog.objects.filter(
            action="production.job.created",
            entity_id=str(successes[0].pk),
        ).count()
        == 1
    )
    assert (
        ProductionIdempotencyRecord.objects.filter(
            operation="production.job.create"
        ).count()
        == 1
    )
