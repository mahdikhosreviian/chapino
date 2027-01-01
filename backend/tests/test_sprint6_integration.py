"""Cross-domain integration tests for Sprint 6 on PostgreSQL.

Exercises the full operational chain across Prepress, Production, Machines and
Inventory: customer approval readiness -> production job snapshot/start ->
machine log + operator assignment -> stage execution -> inventory reservation
and consumption -> stage completion closing the machine log -> job completion.
Also verifies that approval revocation/new versions block production start
without mutating the immutable job snapshot or Order status.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.files.models import DesignFile
from apps.inventory import services as inventory_services
from apps.inventory.constants import MovementType, ReservationStatus
from apps.inventory.models import StockMovement
from apps.machines import services as machine_services
from apps.machines.models import MachineProductionLog
from apps.orders.constants import OrderStatus
from apps.orders.models import Order, OrderStatusHistory
from apps.prepress import services as prepress_services
from apps.prepress.constants import ApprovalStatus
from apps.production import services as production_services
from apps.production.constants import JobStatus, StageStatus
from apps.production.models import (
    ProductionJob,
    ProductionMaterialUsage,
    ProductionStage,
)
from tests.catalog_helpers import make_method, unique_suffix
from tests.files_helpers import (
    make_customer,
    make_raw_order,
    png_bytes,
    upload_file,
    upload_new_version,
)
from tests.sprint6_helpers import (
    all_inventory_staff,
    all_machine_staff,
    all_production_staff,
    api_client_for,
    grant_inventory_permissions,
    key,
    make_inventory_setup,
    make_machine,
    make_ready_order,
)

pytestmark = pytest.mark.django_db

PRODUCTION_BASE = "/api/v1/production/admin"
MACHINES_BASE = "/api/v1/machines/admin"


def test_prepress_ready_order_full_production_machine_and_inventory_workflow_via_api():
    production_actor = all_production_staff()
    grant_inventory_permissions(production_actor, "consume_stock")
    inventory_actor = all_inventory_staff()
    machine_actor = all_machine_staff()
    method = make_method()

    ready = make_ready_order()
    order = ready["order"]
    assert order.status == OrderStatus.AWAITING_PAYMENT
    initial_order_status = order.status
    initial_history_count = OrderStatusHistory.objects.filter(order=order).count()

    material_setup = make_inventory_setup(
        inventory_actor, receipt="100.000", lot_tracked=False
    )
    material = material_setup["material"]
    location = material_setup["location"]

    machine = make_machine(machine_actor)
    machine_services.create_machine_capability(
        actor=machine_actor,
        machine_id=machine.id,
        production_method_id=method.id,
        idempotency_key=key("int-cap"),
    )
    operator = all_machine_staff()
    machine_services.assign_machine_operator(
        actor=machine_actor,
        machine_id=machine.id,
        operator_id=operator.id,
        idempotency_key=key("int-machine-op"),
    )
    template = production_services.create_stage_template(
        actor=production_actor,
        code=f"int_stage_{unique_suffix()[:6]}",
        name="Integration Stage",
        sequence=1,
        requires_quality_check=False,
        planned_duration_minutes=30,
        idempotency_key=key("int-template"),
    )

    client = api_client_for(production_actor)
    machine_client = api_client_for(machine_actor)

    # 1. Production job creation snapshots the exact approved prepress version.
    created = client.post(
        f"{PRODUCTION_BASE}/jobs/",
        {"order": str(order.id), "request_id": "req-int-job"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-job"),
    )
    assert created.status_code == 201, created.content
    job_body = created.json()
    job_id = job_body["id"]
    assert job_body["status"] == JobStatus.PLANNED
    assert job_body["order_id"] == str(order.id)
    assert len(job_body["stages"]) == 1
    assert job_body["stages"][0]["code"] == template.code
    expected_snapshot = [
        {
            "design_file_id": str(ready["version"].design_file_id),
            "version_id": str(ready["version"].id),
            "version_number": ready["version"].version_number,
            "checksum_sha256": ready["version"].checksum_sha256,
            "size_bytes": ready["version"].size_bytes,
        }
    ]
    assert job_body["approved_versions"] == expected_snapshot
    snapshot_hash = job_body["readiness_snapshot_hash"]
    assert snapshot_hash
    order.refresh_from_db()
    assert order.status == initial_order_status
    assert OrderStatusHistory.objects.filter(order=order).count() == (
        initial_history_count
    )

    # 2. Job start re-verifies readiness and snapshots remain unchanged.
    started = client.post(
        f"{PRODUCTION_BASE}/jobs/{job_id}/start/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-job-start"),
    )
    assert started.status_code == 200, started.content
    assert started.json()["status"] == JobStatus.IN_PROGRESS
    assert started.json()["actual_start_at"] is not None
    assert started.json()["approved_versions"] == expected_snapshot
    order.refresh_from_db()
    assert order.status == initial_order_status

    stage_id = job_body["stages"][0]["id"]

    # 3. Assign the physical machine and authorized operator to the stage.
    assign_machine = client.post(
        f"{PRODUCTION_BASE}/jobs/{job_id}/stages/{stage_id}/assign-machine/",
        {"machine": str(machine.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-assign-machine"),
    )
    assert assign_machine.status_code == 201, assign_machine.content
    assert assign_machine.json()["machine_id"] == str(machine.id)
    assert assign_machine.json()["is_active"] is True

    assign_operator = client.post(
        f"{PRODUCTION_BASE}/jobs/{job_id}/stages/{stage_id}/assign-operator/",
        {"operator": str(operator.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-assign-operator"),
    )
    assert assign_operator.status_code == 201, assign_operator.content
    assert assign_operator.json()["operator_id"] == str(operator.id)
    assert assign_operator.json()["is_active"] is True

    # 4. Stage start opens the machine production log with operator/machine links.
    stage_started = client.post(
        f"{PRODUCTION_BASE}/stages/{stage_id}/start/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-stage-start"),
    )
    assert stage_started.status_code == 200, stage_started.content
    assert stage_started.json()["status"] == StageStatus.IN_PROGRESS
    assert stage_started.json()["actual_start_at"] is not None

    log = MachineProductionLog.objects.get(production_stage_id=stage_id)
    assert log.ended_at is None
    assert log.machine_id == machine.id
    assert str(log.production_job_id) == job_id
    assert log.operator_id == operator.id
    assert log.created_by_id == production_actor.id
    active_log = machine_services.active_log_for_stage(stage_id)
    assert active_log is not None and active_log.pk == log.pk

    log_detail = machine_client.get(
        f"{MACHINES_BASE}/production-logs/{log.id}/"
    )
    assert log_detail.status_code == 200
    assert log_detail.json()["production_stage_id"] == stage_id
    assert log_detail.json()["machine_id"] == str(machine.id)

    # 5. Inventory reservation is consumed by production material usage via API.
    reservation = inventory_services.reserve_stock(
        actor=inventory_actor,
        material_id=material.id,
        location_id=location.id,
        order_id=order.id,
        quantity="10.000",
        idempotency_key=key("int-reserve"),
        request_id="req-int-reserve",
    )
    assert reservation.status == ReservationStatus.ACTIVE
    assert inventory_services.get_physical_stock(
        actor=inventory_actor, material_id=material.id, location_id=location.id
    ) == Decimal("100.000")
    assert inventory_services.get_available_stock(
        actor=inventory_actor, material_id=material.id, location_id=location.id
    ) == Decimal("90.000")

    usage_response = client.post(
        f"{PRODUCTION_BASE}/stages/{stage_id}/material-usages/",
        {
            "material": str(material.id),
            "location": str(location.id),
            "quantity": "2.500",
            "reason": "Integration production consumption",
            "reservation": str(reservation.id),
            "request_id": "req-int-usage",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-usage"),
    )
    assert usage_response.status_code == 201, usage_response.content
    usage_body = usage_response.json()
    assert usage_body["job_id"] == job_id
    assert usage_body["stage_id"] == stage_id
    assert usage_body["material_id"] == str(material.id)
    assert usage_body["reservation_id"] == str(reservation.id)
    assert Decimal(usage_body["quantity"]) == Decimal("2.500")
    assert usage_body["unit"] == "sheet"

    usage = ProductionMaterialUsage.objects.select_related(
        "inventory_usage__stock_movement"
    ).get(pk=usage_body["id"])
    inventory_usage = usage.inventory_usage
    assert inventory_usage.reference_type == "production_job"
    assert str(inventory_usage.reference_id) == job_id
    movement = StockMovement.objects.get(pk=inventory_usage.stock_movement_id)
    assert movement.movement_type == MovementType.ISSUE
    assert movement.quantity_delta == Decimal("-2.500")
    assert movement.reference_type == "production_job"
    assert str(movement.reference_id) == job_id
    assert movement.material_id == material.id
    assert movement.location_id == location.id
    assert movement.balance_after == Decimal("97.500")

    reservation.refresh_from_db()
    assert reservation.status == ReservationStatus.PARTIALLY_CONSUMED
    assert reservation.quantity_consumed == Decimal("2.500")
    assert inventory_services.get_physical_stock(
        actor=inventory_actor, material_id=material.id, location_id=location.id
    ) == Decimal("97.500")
    assert inventory_services.get_available_stock(
        actor=inventory_actor, material_id=material.id, location_id=location.id
    ) == Decimal("90.000")

    # 6. Stage completion closes the machine log and records output quantities.
    stage_completed = client.post(
        f"{PRODUCTION_BASE}/stages/{stage_id}/complete/",
        {
            "good_quantity": 9,
            "defective_quantity": 1,
            "notes": "Integration stage finished",
            "request_id": "req-int-stage-complete",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-stage-complete"),
    )
    assert stage_completed.status_code == 200, stage_completed.content
    assert stage_completed.json()["status"] == StageStatus.COMPLETED
    assert stage_completed.json()["good_quantity"] == 9
    assert stage_completed.json()["defective_quantity"] == 1
    assert stage_completed.json()["actual_end_at"] is not None

    stage = ProductionStage.objects.get(pk=stage_id)
    assert stage.status == StageStatus.COMPLETED
    log.refresh_from_db()
    assert log.ended_at is not None
    assert log.good_quantity == 9
    assert log.defective_quantity == 1
    assert log.notes == "Integration stage finished"
    assert machine_services.active_log_for_stage(stage_id) is None

    # 7. Job completion; production never mutates the commercial Order status.
    job_completed = client.post(
        f"{PRODUCTION_BASE}/jobs/{job_id}/complete/",
        {"request_id": "req-int-job-complete"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-job-complete"),
    )
    assert job_completed.status_code == 200, job_completed.content
    final_job = job_completed.json()
    assert final_job["status"] == JobStatus.COMPLETED
    assert final_job["actual_end_at"] is not None
    assert final_job["approved_versions"] == expected_snapshot
    assert final_job["readiness_snapshot_hash"] == snapshot_hash

    order.refresh_from_db()
    assert order.status == initial_order_status
    assert OrderStatusHistory.objects.filter(order=order).count() == (
        initial_history_count
    )

    job = ProductionJob.objects.get(pk=job_id)
    assert job.status == JobStatus.COMPLETED
    for action in (
        "prepress.file_approval.granted",
        "production.job.created",
        "production.job.started",
        "production.stage.started",
        "machines.production_log.opened",
        "production.material_usage.recorded",
        "production.stage.completed",
        "machines.production_log.closed",
        "production.job.completed",
    ):
        assert AuditLog.objects.filter(
            action=action, entity_id=str(
                {
                    "prepress.file_approval.granted": ready["approval"].id,
                    "production.job.created": job_id,
                    "production.job.started": job_id,
                    "production.stage.started": stage_id,
                    "machines.production_log.opened": log.id,
                    "production.material_usage.recorded": usage.id,
                    "production.stage.completed": stage_id,
                    "machines.production_log.closed": log.id,
                    "production.job.completed": job_id,
                }[action]
            )
        ).exists(), action


def test_approval_invalidation_and_new_version_block_job_start_without_mutating_snapshot():
    actor = all_production_staff()
    client = api_client_for(actor)
    production_services.create_stage_template(
        actor=actor,
        code=f"int_ready_{unique_suffix()[:6]}",
        name="Integration Readiness Stage",
        sequence=1,
        idempotency_key=key("int-ready-template"),
    )

    customer = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order)
    assert order.status == OrderStatus.AWAITING_PAYMENT

    # Unapproved ready-inspection order is rejected at job creation.
    not_ready = client.post(
        f"{PRODUCTION_BASE}/jobs/",
        {"order": str(order.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-unapproved-job"),
    )
    assert not_ready.status_code == 409
    not_ready_error = not_ready.json()["error"]
    assert not_ready_error["code"] == "production_not_ready"
    blocker_codes = {
        blocker["code"] for blocker in not_ready_error["details"]["blockers"]
    }
    assert "approval_missing" in blocker_codes
    assert not ProductionJob.objects.filter(order=order).exists()

    # Customer approval allows job creation and snapshots the exact version.
    approval = prepress_services.approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=order.id,
        version_id=version.id,
        approval_text="Synthetic customer approval for production.",
        idempotency_key=key("int-approve"),
    )
    job_response = client.post(
        f"{PRODUCTION_BASE}/jobs/",
        {"order": str(order.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-approved-job"),
    )
    assert job_response.status_code == 201, job_response.content
    job_body = job_response.json()
    job_id = job_body["id"]
    original_snapshot = job_body["approved_versions"]
    original_hash = job_body["readiness_snapshot_hash"]
    assert original_snapshot[0]["version_id"] == str(version.id)

    # A new file version revokes the approval (service + trigger backstop).
    design_file = DesignFile.objects.get(pk=version.design_file_id)
    _session2, new_version = upload_new_version(
        design_file,
        data=png_bytes(width=800, height=600),
        actor=customer.user,
        customer=customer,
    )
    approval.refresh_from_db()
    assert approval.status == ApprovalStatus.REVOKED
    assert approval.revoked_at is not None

    # Start fails closed while the current version lacks an active approval.
    blocked_start = client.post(
        f"{PRODUCTION_BASE}/jobs/{job_id}/start/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-start-revoked"),
    )
    assert blocked_start.status_code == 409
    blocked_error = blocked_start.json()["error"]
    assert blocked_error["code"] == "production_not_ready", blocked_error
    blocker_codes = {
        blocker["code"] for blocker in blocked_error["details"]["blockers"]
    }
    assert "approval_missing" in blocker_codes
    job_after_block = ProductionJob.objects.get(pk=job_id)
    assert job_after_block.status == JobStatus.PLANNED
    assert job_after_block.actual_start_at is None
    assert job_after_block.approved_versions == original_snapshot
    assert job_after_block.readiness_snapshot_hash == original_hash

    # Approving the new version makes readiness true again, but the snapshot
    # changed relative to job creation and start must still fail closed.
    new_approval = prepress_services.approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=order.id,
        version_id=new_version.id,
        approval_text="Synthetic approval for revision.",
        idempotency_key=key("int-approve-v2"),
    )
    assert new_approval.status == ApprovalStatus.ACTIVE
    assert new_approval.file_version_id == new_version.id
    assert new_approval.pk != approval.pk

    changed_start = client.post(
        f"{PRODUCTION_BASE}/jobs/{job_id}/start/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("int-start-changed"),
    )
    assert changed_start.status_code == 409
    changed_error = changed_start.json()["error"]
    assert changed_error["code"] == "production_readiness_changed"
    job_final = ProductionJob.objects.get(pk=job_id)
    assert job_final.status == JobStatus.PLANNED
    assert job_final.actual_start_at is None
    assert job_final.approved_versions == original_snapshot
    assert job_final.readiness_snapshot_hash == original_hash
    order.refresh_from_db()
    assert order.status == OrderStatus.AWAITING_PAYMENT

    assert AuditLog.objects.filter(
        action="prepress.file_approval.revoked",
        entity_id=str(approval.id),
    ).exists()
    assert AuditLog.objects.filter(
        action="prepress.file_approval.granted",
        entity_id=str(new_approval.id),
    ).exists()
    assert not AuditLog.objects.filter(
        action="production.job.started", entity_id=str(job_id)
    ).exists()
