"""Sprint 6 Machines service, API and database-backstop tests on PostgreSQL.

Covers machine setup, capabilities, material compatibility, operator
authorization, maintenance/downtime state transitions, production logs,
permissions, idempotency, API error mapping and trigger backstops.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.db import IntegrityError, ProgrammingError, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.machines import selectors, services
from apps.machines.constants import (
    DowntimeType,
    MachineStatus,
    MaintenanceStatus,
    MaintenanceType,
)
from apps.machines.errors import (
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidMachineInput,
    MachineConflict,
    MachineNotFound,
    MachineNotCompatible,
    MachinePermissionDenied,
    MachineStateError,
    MachineUnavailable,
    OperatorNotAuthorized,
)
from apps.machines.models import (
    Machine,
    MachineCapability,
    MachineDowntime,
    MachineIdempotencyRecord,
    MachineMaintenance,
    MachineMaterialCompatibility,
    MachineOperatorAssignment,
    MachineProductionLog,
)
from tests.catalog_helpers import make_method, unique_suffix
from tests.sprint6_helpers import (
    all_inventory_staff,
    all_machine_staff,
    api_client_for,
    future_window,
    grant_machine_permissions,
    iso,
    key,
    make_inventory_setup,
    make_machine,
    make_machine_staff,
)
from tests.utils import create_customer, create_staff

pytestmark = pytest.mark.django_db

BASE = "/api/v1/machines/admin"


def _new_staff():
    return all_machine_staff()


def test_machine_setup_create_update_validation_permissions_and_idempotency():
    manager = make_machine_staff("manage_machine")
    viewer = make_machine_staff("view_machine")
    customer = create_customer()

    with pytest.raises(MachinePermissionDenied):
        services.create_machine(
            actor=None,
            code=f"M-{unique_suffix()}",
            name="No actor",
            idempotency_key=key(),
        )
    with pytest.raises(MachinePermissionDenied):
        services.create_machine(
            actor=viewer,
            code=f"M-{unique_suffix()}",
            name="Viewer only",
            idempotency_key=key(),
        )
    with pytest.raises(MachinePermissionDenied):
        services.create_machine(
            actor=customer.user,
            code=f"M-{unique_suffix()}",
            name="Customer",
            idempotency_key=key(),
        )

    for bad_code in ("", "bad code", "x" * 65, "bad/code", "-bad"):
        with pytest.raises(InvalidMachineInput) as exc:
            services.create_machine(
                actor=manager,
                code=bad_code,
                name="Bad code",
                idempotency_key=key(),
            )
        assert exc.value.field == "code"
    for bad_dim in (0, "0", -1, 1.5, True, "abc", "10.123", "1e20"):
        with pytest.raises(InvalidMachineInput) as exc:
            services.create_machine(
                actor=manager,
                code=f"M-{unique_suffix()}",
                name="Bad dim",
                max_width_mm=bad_dim,
                idempotency_key=key(),
            )
        assert exc.value.field == "max_width_mm"
    with pytest.raises(InvalidMachineInput) as exc:
        services.create_machine(
            actor=manager,
            code=f"M-{unique_suffix()}",
            name="Bad bool",
            is_active="yes",
            idempotency_key=key(),
        )
    assert exc.value.field == "is_active"
    with pytest.raises(InvalidIdempotencyKey):
        services.create_machine(
            actor=manager,
            code=f"M-{unique_suffix()}",
            name="Bad key",
            idempotency_key="short",
        )
    with pytest.raises(InvalidMachineInput) as exc:
        services.create_machine(
            actor=manager,
            code=f"M-{unique_suffix()}",
            name="Long request",
            request_id="r" * 65,
            idempotency_key=key(),
        )
    assert exc.value.field == "request_id"

    code = f"M-{unique_suffix()}"
    create_key = key("machine")
    machine = services.create_machine(
        actor=manager,
        code=code,
        name="Offset Press",
        description="Synthetic machine",
        max_width_mm="1200.50",
        max_height_mm="900.25",
        max_units_per_hour="100.125",
        notes="Synthetic notes",
        idempotency_key=create_key,
        request_id="req-machine-1",
    )
    assert machine.status == MachineStatus.READY
    assert machine.is_active is True
    assert str(machine.max_units_per_hour) == "100.125"
    record = MachineIdempotencyRecord.objects.get(
        actor_scope=f"user:{manager.pk}",
        operation="machines.machine.create",
        idempotency_key=create_key,
    )
    assert record.result_id == str(machine.pk)

    replay = services.create_machine(
        actor=manager,
        code=code,
        name="Offset Press",
        description="Synthetic machine",
        max_width_mm="1200.50",
        max_height_mm="900.25",
        max_units_per_hour="100.125",
        notes="Synthetic notes",
        idempotency_key=create_key,
        request_id="req-machine-1",
    )
    assert replay.pk == machine.pk
    assert Machine.objects.filter(code=code).count() == 1
    with pytest.raises(IdempotencyConflict):
        services.create_machine(
            actor=manager,
            code=code,
            name="Different name",
            description="Synthetic machine",
            max_width_mm="1200.50",
            max_height_mm="900.25",
            max_units_per_hour="100.125",
            notes="Synthetic notes",
            idempotency_key=create_key,
            request_id="req-machine-1",
        )

    with pytest.raises(MachineConflict):
        services.create_machine(
            actor=manager,
            code=code,
            name="Duplicate",
            idempotency_key=key(),
        )

    with pytest.raises(InvalidMachineInput) as exc:
        services.update_machine(
            actor=manager,
            machine_id=machine.id,
            updates={},
            idempotency_key=key(),
        )
    assert exc.value.field is None
    with pytest.raises(InvalidMachineInput) as exc:
        services.update_machine(
            actor=manager,
            machine_id=machine.id,
            updates={"status": "broken"},
            idempotency_key=key(),
        )
    assert exc.value.field == "updates"
    with pytest.raises(InvalidMachineInput) as exc:
        services.update_machine(
            actor=manager,
            machine_id=machine.id,
            updates={"max_height_mm": "-5"},
            idempotency_key=key(),
        )
    assert exc.value.field == "max_height_mm"
    with pytest.raises(MachineNotFound):
        services.update_machine(
            actor=manager,
            machine_id=uuid.uuid4(),
            updates={"name": "Missing"},
            idempotency_key=key(),
        )

    updated = services.update_machine(
        actor=manager,
        machine_id=machine.id,
        updates={
            "name": "Updated Press",
            "description": "",
            "notes": "Updated",
            "max_width_mm": None,
            "max_height_mm": "800.00",
            "max_units_per_hour": None,
            "is_active": False,
        },
        idempotency_key=key("machine-update"),
        request_id="req-machine-2",
    )
    updated.refresh_from_db()
    assert updated.name == "Updated Press"
    assert updated.max_width_mm is None
    assert str(updated.max_height_mm) == "800.00"
    assert updated.max_units_per_hour is None
    assert updated.is_active is False


def test_machine_capability_compatibility_and_operator_authorization():
    manager = _new_staff()
    inventory_actor = all_inventory_staff()
    method = make_method()
    other_method = make_method()
    material_setup = make_inventory_setup(inventory_actor, receipt=None)
    machine = make_machine(manager)
    other_machine = make_machine(manager)

    with pytest.raises(InvalidMachineInput) as exc:
        services.create_machine_capability(
            actor=manager,
            machine_id=machine.id,
            production_method_id=method.id,
            min_width_mm="100",
            max_width_mm="90",
            idempotency_key=key(),
        )
    assert exc.value.field == "min_width_mm"
    with pytest.raises(InvalidMachineInput) as exc:
        services.create_machine_capability(
            actor=manager,
            machine_id=machine.id,
            production_method_id=method.id,
            min_height_mm="20",
            max_height_mm="10",
            idempotency_key=key(),
        )
    assert exc.value.field == "min_height_mm"
    with pytest.raises(InvalidMachineInput) as exc:
        services.create_machine_capability(
            actor=manager,
            machine_id=machine.id,
            production_method_id=method.id,
            max_width_mm="0",
            idempotency_key=key(),
        )
    assert exc.value.field == "max_width_mm"
    with pytest.raises(InvalidMachineInput) as exc:
        services.create_machine_capability(
            actor=manager,
            machine_id=machine.id,
            production_method_id=method.id,
            min_width_mm="-1",
            idempotency_key=key(),
        )
    assert exc.value.field == "min_width_mm"
    with pytest.raises(MachineNotFound):
        services.create_machine_capability(
            actor=manager,
            machine_id=uuid.uuid4(),
            production_method_id=method.id,
            idempotency_key=key(),
        )
    with pytest.raises(MachineNotFound):
        services.create_machine_capability(
            actor=manager,
            machine_id=machine.id,
            production_method_id=uuid.uuid4(),
            idempotency_key=key(),
        )

    capability = services.create_machine_capability(
        actor=manager,
        machine_id=machine.id,
        production_method_id=method.id,
        min_width_mm="0",
        max_width_mm="1200",
        min_height_mm="0",
        max_height_mm="900",
        notes="Supported",
        idempotency_key=key(),
    )
    assert capability.machine_id == machine.id
    with pytest.raises(MachineConflict):
        services.create_machine_capability(
            actor=manager,
            machine_id=machine.id,
            production_method_id=method.id,
            idempotency_key=key(),
        )
    services.ensure_machine_supports_methods(machine, [])
    services.ensure_machine_supports_methods(machine, [None])
    services.ensure_machine_supports_methods(machine, [method.id])
    services.ensure_machine_supports_methods(machine, [method.id, other_method.id])
    with pytest.raises(MachineNotCompatible):
        services.ensure_machine_supports_methods(machine, [other_method.id])

    with pytest.raises(MachineNotFound):
        services.create_machine_compatibility(
            actor=manager,
            machine_id=machine.id,
            material_id=uuid.uuid4(),
            idempotency_key=key(),
        )
    compatibility = services.create_machine_compatibility(
        actor=manager,
        machine_id=machine.id,
        material_id=material_setup["material"].id,
        notes="Compatible material",
        idempotency_key=key(),
    )
    assert compatibility.machine_id == machine.id
    with pytest.raises(MachineConflict):
        services.create_machine_compatibility(
            actor=manager,
            machine_id=machine.id,
            material_id=material_setup["material"].id,
            idempotency_key=key(),
        )
    services.ensure_machine_material_compatible(
        machine, material_setup["material"].id
    )
    with pytest.raises(MachineNotCompatible):
        services.ensure_machine_material_compatible(other_machine, material_setup["material"].id)

    customer = create_customer()
    inactive_staff = create_staff(
        username=f"machine-inactive-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
        is_active=False,
    )
    with pytest.raises(MachineNotFound):
        services.assign_machine_operator(
            actor=manager,
            machine_id=machine.id,
            operator_id=uuid.uuid4(),
            idempotency_key=key(),
        )
    with pytest.raises(InvalidMachineInput) as exc:
        services.assign_machine_operator(
            actor=manager,
            machine_id=machine.id,
            operator_id=customer.user.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "operator_id"
    with pytest.raises(InvalidMachineInput) as exc:
        services.assign_machine_operator(
            actor=manager,
            machine_id=machine.id,
            operator_id=inactive_staff.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "operator_id"

    operator = make_machine_staff("view_machine")
    assignment = services.assign_machine_operator(
        actor=manager,
        machine_id=machine.id,
        operator_id=operator.id,
        notes="Primary operator",
        idempotency_key=key(),
        request_id="req-op-1",
    )
    assert assignment.is_active is True
    assert assignment.ended_at is None
    assert services.is_operator_authorized(machine.id, operator.id) is True
    services.ensure_operator_authorized(machine.id, operator.id)
    with pytest.raises(MachineConflict):
        services.assign_machine_operator(
            actor=manager,
            machine_id=machine.id,
            operator_id=operator.id,
            idempotency_key=key(),
        )

    deactivated = services.deactivate_machine_operator(
        actor=manager,
        assignment_id=assignment.id,
        idempotency_key=key(),
    )
    assert deactivated.is_active is False
    assert deactivated.ended_at is not None
    assert services.is_operator_authorized(machine.id, operator.id) is False
    with pytest.raises(OperatorNotAuthorized):
        services.ensure_operator_authorized(machine.id, operator.id)
    with pytest.raises(MachineStateError):
        services.deactivate_machine_operator(
            actor=manager,
            assignment_id=assignment.id,
            idempotency_key=key(),
        )
    with pytest.raises(MachineNotFound):
        services.deactivate_machine_operator(
            actor=manager,
            assignment_id=uuid.uuid4(),
            idempotency_key=key(),
        )

    reactivated = services.assign_machine_operator(
        actor=manager,
        machine_id=machine.id,
        operator_id=operator.id,
        notes="Reactivated",
        idempotency_key=key(),
    )
    assert reactivated.pk == assignment.pk
    assert reactivated.is_active is True
    assert reactivated.ended_at is None
    assert reactivated.notes == "Reactivated"
    assert MachineOperatorAssignment.objects.filter(
        machine=machine, operator=operator
    ).count() == 1


def test_machine_maintenance_lifecycle_validation_and_conflicts():
    manager = _new_staff()
    machine = make_machine(manager)

    start, end = future_window()
    with pytest.raises(InvalidMachineInput) as exc:
        services.schedule_maintenance(
            actor=manager,
            machine_id=machine.id,
            title="Naive",
            maintenance_type=MaintenanceType.PREVENTIVE,
            scheduled_start_at=start.replace(tzinfo=None),
            scheduled_end_at=end,
            idempotency_key=key(),
        )
    assert exc.value.field == "scheduled_start_at"
    with pytest.raises(InvalidMachineInput) as exc:
        services.schedule_maintenance(
            actor=manager,
            machine_id=machine.id,
            title="Reversed",
            maintenance_type=MaintenanceType.PREVENTIVE,
            scheduled_start_at=end,
            scheduled_end_at=start,
            idempotency_key=key(),
        )
    assert exc.value.field == "scheduled_end_at"
    with pytest.raises(InvalidMachineInput) as exc:
        services.schedule_maintenance(
            actor=manager,
            machine_id=machine.id,
            title="Bad type",
            maintenance_type="nope",
            scheduled_start_at=start,
            scheduled_end_at=end,
            idempotency_key=key(),
        )
    assert exc.value.field == "maintenance_type"
    with pytest.raises(InvalidMachineInput) as exc:
        services.schedule_maintenance(
            actor=manager,
            machine_id=machine.id,
            title="   ",
            maintenance_type=MaintenanceType.PREVENTIVE,
            scheduled_start_at=start,
            scheduled_end_at=end,
            idempotency_key=key(),
        )
    assert exc.value.field == "title"
    with pytest.raises(MachineNotFound):
        services.schedule_maintenance(
            actor=manager,
            machine_id=uuid.uuid4(),
            title="Missing",
            maintenance_type=MaintenanceType.PREVENTIVE,
            scheduled_start_at=start,
            scheduled_end_at=end,
            idempotency_key=key(),
        )

    maintenance = services.schedule_maintenance(
        actor=manager,
        machine_id=machine.id,
        title="Preventive service",
        description="Synthetic maintenance",
        maintenance_type=MaintenanceType.PREVENTIVE,
        scheduled_start_at=start,
        scheduled_end_at=end,
        notes="Planned",
        idempotency_key=key(),
        request_id="req-maint-1",
    )
    assert maintenance.status == MaintenanceStatus.SCHEDULED
    with pytest.raises(MachineStateError):
        services.complete_maintenance(
            actor=manager,
            maintenance_id=maintenance.id,
            idempotency_key=key(),
        )

    second = services.schedule_maintenance(
        actor=manager,
        machine_id=machine.id,
        title="Second service",
        maintenance_type=MaintenanceType.CORRECTIVE,
        scheduled_start_at=start,
        scheduled_end_at=end,
        idempotency_key=key(),
    )

    started = services.start_maintenance(
        actor=manager,
        maintenance_id=maintenance.id,
        idempotency_key=key(),
    )
    assert started.status == MaintenanceStatus.IN_PROGRESS
    assert started.actual_start_at is not None
    machine.refresh_from_db()
    assert machine.status == MachineStatus.REPAIR
    with pytest.raises(MachineStateError):
        services.start_maintenance(
            actor=manager,
            maintenance_id=maintenance.id,
            idempotency_key=key(),
        )
    with pytest.raises(MachineConflict):
        services.start_maintenance(
            actor=manager,
            maintenance_id=second.id,
            idempotency_key=key(),
        )
    with pytest.raises(MachineUnavailable):
        services.ensure_machine_available(machine)
    with pytest.raises(MachineConflict):
        services.start_downtime(
            actor=manager,
            machine_id=machine.id,
            downtime_type=DowntimeType.BREAKDOWN,
            reason="Breakdown during maintenance",
            idempotency_key=key(),
        )

    completed = services.complete_maintenance(
        actor=manager,
        maintenance_id=maintenance.id,
        notes="Completed service",
        idempotency_key=key(),
    )
    assert completed.status == MaintenanceStatus.COMPLETED
    assert completed.actual_end_at is not None
    assert completed.notes == "Completed service"
    machine.refresh_from_db()
    assert machine.status == MachineStatus.READY
    services.ensure_machine_available(machine)
    with pytest.raises(MachineStateError):
        services.complete_maintenance(
            actor=manager,
            maintenance_id=maintenance.id,
            idempotency_key=key(),
        )
    with pytest.raises(MachineNotFound):
        services.start_maintenance(
            actor=manager,
            maintenance_id=uuid.uuid4(),
            idempotency_key=key(),
        )
    with pytest.raises(MachineNotFound):
        services.complete_maintenance(
            actor=manager,
            maintenance_id=uuid.uuid4(),
            idempotency_key=key(),
        )

    # Inactive machine cannot enter maintenance.
    services.update_machine(
        actor=manager,
        machine_id=machine.id,
        updates={"is_active": False},
        idempotency_key=key(),
    )
    with pytest.raises(MachineUnavailable):
        services.start_maintenance(
            actor=manager,
            maintenance_id=second.id,
            idempotency_key=key(),
        )


def test_machine_downtime_lifecycle_types_permissions_and_active_conflicts():
    manager = _new_staff()
    viewer_only = make_machine_staff("view_machine")
    downtime_operator = make_machine_staff("view_machine", "log_downtime")
    machine = make_machine(manager)
    other_machine = make_machine(manager)

    with pytest.raises(MachinePermissionDenied):
        services.start_downtime(
            actor=viewer_only,
            machine_id=machine.id,
            downtime_type=DowntimeType.BREAKDOWN,
            reason="Missing log_downtime permission",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidMachineInput) as exc:
        services.start_downtime(
            actor=downtime_operator,
            machine_id=machine.id,
            downtime_type="nope",
            reason="Bad type",
            idempotency_key=key(),
        )
    assert exc.value.field == "downtime_type"
    with pytest.raises(InvalidMachineInput) as exc:
        services.start_downtime(
            actor=downtime_operator,
            machine_id=machine.id,
            downtime_type=DowntimeType.BREAKDOWN,
            reason="   ",
            idempotency_key=key(),
        )
    assert exc.value.field == "reason"
    with pytest.raises(MachineNotFound):
        services.start_downtime(
            actor=downtime_operator,
            machine_id=uuid.uuid4(),
            downtime_type=DowntimeType.BREAKDOWN,
            reason="Missing machine",
            idempotency_key=key(),
        )

    breakdown = services.start_downtime(
        actor=downtime_operator,
        machine_id=machine.id,
        downtime_type=DowntimeType.BREAKDOWN,
        reason="Synthetic breakdown",
        notes="Investigating",
        idempotency_key=key(),
        request_id="req-downtime-1",
    )
    assert breakdown.ended_at is None
    machine.refresh_from_db()
    assert machine.status == MachineStatus.BROKEN
    with pytest.raises(MachineUnavailable):
        services.ensure_machine_available(machine)
    with pytest.raises(MachineConflict):
        services.start_downtime(
            actor=downtime_operator,
            machine_id=machine.id,
            downtime_type=DowntimeType.OTHER,
            reason="Second active",
            idempotency_key=key(),
        )
    start, end = future_window()
    maintenance = services.schedule_maintenance(
        actor=manager,
        machine_id=machine.id,
        title="Blocked maintenance",
        maintenance_type=MaintenanceType.CORRECTIVE,
        scheduled_start_at=start,
        scheduled_end_at=end,
        idempotency_key=key(),
    )
    with pytest.raises(MachineConflict):
        services.start_maintenance(
            actor=manager,
            maintenance_id=maintenance.id,
            idempotency_key=key(),
        )
    with pytest.raises(MachineNotFound):
        services.end_downtime(
            actor=downtime_operator,
            downtime_id=uuid.uuid4(),
            idempotency_key=key(),
        )

    ended = services.end_downtime(
        actor=downtime_operator,
        downtime_id=breakdown.id,
        notes="Resolved",
        idempotency_key=key(),
    )
    assert ended.ended_at is not None
    assert ended.resolved_by_id == downtime_operator.id
    assert ended.notes == "Resolved"
    machine.refresh_from_db()
    assert machine.status == MachineStatus.READY
    services.ensure_machine_available(machine)
    with pytest.raises(MachineStateError):
        services.end_downtime(
            actor=downtime_operator,
            downtime_id=breakdown.id,
            idempotency_key=key(),
        )

    # Maintenance-type downtime sets repair, other leaves ready.
    maintenance_downtime = services.start_downtime(
        actor=downtime_operator,
        machine_id=machine.id,
        downtime_type=DowntimeType.MAINTENANCE,
        reason="Planned maintenance window",
        idempotency_key=key(),
    )
    machine.refresh_from_db()
    assert machine.status == MachineStatus.REPAIR
    services.end_downtime(
        actor=downtime_operator,
        downtime_id=maintenance_downtime.id,
        idempotency_key=key(),
    )
    machine.refresh_from_db()
    assert machine.status == MachineStatus.READY
    other = services.start_downtime(
        actor=downtime_operator,
        machine_id=other_machine.id,
        downtime_type=DowntimeType.OTHER,
        reason="Operator break",
        idempotency_key=key(),
    )
    other_machine.refresh_from_db()
    assert other_machine.status == MachineStatus.READY
    with pytest.raises(MachineUnavailable):
        services.ensure_machine_available(other_machine)
    services.end_downtime(
        actor=downtime_operator,
        downtime_id=other.id,
        idempotency_key=key(),
    )

    services.update_machine(
        actor=manager,
        machine_id=machine.id,
        updates={"is_active": False},
        idempotency_key=key(),
    )
    with pytest.raises(MachineUnavailable):
        services.start_downtime(
            actor=downtime_operator,
            machine_id=machine.id,
            downtime_type=DowntimeType.BREAKDOWN,
            reason="Inactive",
            idempotency_key=key(),
        )


def test_machine_production_logs_helpers_and_trigger_backstops():
    staff = _new_staff()
    machine = make_machine(staff)
    customer = create_customer()
    job_id = uuid.uuid4()
    stage_id = uuid.uuid4()

    with pytest.raises(MachineNotFound):
        services.get_machine(uuid.uuid4())
    with pytest.raises(MachinePermissionDenied):
        services.open_stage_log(
            actor=customer.user,
            machine=machine,
            production_job_id=job_id,
            production_stage_id=stage_id,
        )

    log = services.open_stage_log(
        actor=staff,
        machine=machine,
        production_job_id=job_id,
        production_stage_id=stage_id,
        operator=staff,
        request_id="req-log-1",
    )
    assert log.ended_at is None
    assert services.active_log_for_stage(stage_id).pk == log.pk

    for good, defective, bad_field in (
        (-1, 0, "good_quantity"),
        (0, -1, "defective_quantity"),
        (True, 0, "good_quantity"),
        (1.5, 0, "good_quantity"),
    ):
        with pytest.raises(InvalidMachineInput) as exc:
            services.close_stage_log(
                actor=staff,
                production_stage_id=stage_id,
                good_quantity=good,
                defective_quantity=defective,
            )
        assert exc.value.field == bad_field

    closed = services.close_stage_log(
        actor=staff,
        production_stage_id=stage_id,
        good_quantity=10,
        defective_quantity=2,
        notes="Stage complete",
        request_id="req-log-2",
    )
    assert closed.ended_at is not None
    assert closed.good_quantity == 10
    assert closed.defective_quantity == 2
    assert services.active_log_for_stage(stage_id) is None
    with pytest.raises(MachineStateError):
        services.close_stage_log(
            actor=staff,
            production_stage_id=stage_id,
        )

    # Helpers for unavailable machine states.
    inactive = make_machine(staff)
    services.update_machine(
        actor=staff,
        machine_id=inactive.id,
        updates={"is_active": False},
        idempotency_key=key(),
    )
    inactive.refresh_from_db()
    with pytest.raises(MachineUnavailable):
        services.ensure_machine_available(inactive)

    # Selector filters.
    ready_ids = {row.id for row in selectors.machine_queryset({"status": "ready"})}
    assert machine.id in ready_ids
    assert inactive.id in ready_ids
    assert list(selectors.machine_queryset({"is_active": "false"})) == [inactive]
    assert list(selectors.machine_queryset({"is_active": "true"})) == [machine]
    assert (
        selectors.capability_queryset({"machine": str(machine.id)}).count() == 0
    )
    assert (
        selectors.compatibility_queryset({"machine": str(machine.id)}).count() == 0
    )
    assert (
        selectors.production_log_queryset({"active": "false"}).count() == 1
    )
    assert (
        selectors.production_log_queryset({"production_stage_id": str(stage_id)}).count()
        == 1
    )

    assignment = services.assign_machine_operator(
        actor=staff,
        machine_id=machine.id,
        operator_id=staff.id,
        idempotency_key=key(),
    )
    start, end = future_window()
    maintenance = services.schedule_maintenance(
        actor=staff,
        machine_id=machine.id,
        title="Audit maintenance",
        maintenance_type=MaintenanceType.PREVENTIVE,
        scheduled_start_at=start,
        scheduled_end_at=end,
        idempotency_key=key(),
    )
    target_machine = make_machine(staff)
    target_machine.status = MachineStatus.BROKEN
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            target_machine.save()

    # Direct ORM mutations blocked by triggers.
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            MachineProductionLog.objects.filter(pk=log.pk).update(notes="Changed")
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            MachineProductionLog.objects.filter(pk=log.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            MachineMaintenance.objects.filter(pk=maintenance.pk).update(
                title="Changed"
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            MachineMaintenance.objects.filter(pk=maintenance.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            MachineOperatorAssignment.objects.filter(pk=assignment.pk).update(
                notes="Changed active"
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            MachineOperatorAssignment.objects.filter(pk=assignment.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            Machine.objects.filter(pk=machine.id).update(
                status=MachineStatus.BROKEN
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            MachineCapability.objects.create(
                machine=machine,
                production_method=make_method(),
                min_width_mm="10",
                max_width_mm="5",
            )

    record = MachineIdempotencyRecord.objects.filter(actor=staff).first()
    assert record is not None
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            MachineIdempotencyRecord.objects.filter(pk=record.pk).update(
                request_hash="0" * 64
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            MachineIdempotencyRecord.objects.filter(pk=record.pk).delete()


def test_machine_api_setup_capability_operator_and_error_mapping():
    manager = make_machine_staff("manage_machine")
    viewer = make_machine_staff("view_machine")
    no_perms = make_machine_staff()
    customer = create_customer()
    manager_client = api_client_for(manager)
    viewer_client = api_client_for(viewer)
    no_perms_client = api_client_for(no_perms)
    customer_client = api_client_for(customer.user)
    anonymous = APIClient()

    assert anonymous.get(f"{BASE}/machines/").status_code == 401
    assert customer_client.get(f"{BASE}/machines/").status_code == 403
    denied = no_perms_client.get(f"{BASE}/machines/")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"

    code = f"API-M-{unique_suffix()}"
    missing_key = manager_client.post(
        f"{BASE}/machines/",
        {"code": code, "name": "No key"},
        format="json",
    )
    assert missing_key.status_code == 400
    assert missing_key.json()["error"]["code"] == "invalid_idempotency_key"
    invalid = manager_client.post(
        f"{BASE}/machines/",
        {"code": " bad code", "name": "Bad"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid"
    assert "code" in invalid.json()["error"]["details"]
    unknown = manager_client.post(
        f"{BASE}/machines/",
        {"code": code, "name": "Unknown field", "bogus": 1},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert unknown.status_code == 400
    assert "bogus" in unknown.json()["error"]["details"]
    readonly = manager_client.post(
        f"{BASE}/machines/",
        {"code": code, "name": "Readonly", "status": "ready"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert readonly.status_code == 400
    assert "status" in readonly.json()["error"]["details"]

    created = manager_client.post(
        f"{BASE}/machines/",
        {
            "code": code,
            "name": "API Press",
            "max_width_mm": "1200.00",
            "max_height_mm": "900.00",
            "max_units_per_hour": "50.500",
            "is_active": True,
            "request_id": "req-api-1",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-machine"),
    )
    assert created.status_code == 201, created.content
    body = created.json()
    assert body["code"] == code
    assert body["status"] == "ready"
    machine_id = body["id"]
    duplicate = manager_client.post(
        f"{BASE}/machines/",
        {"code": code, "name": "Duplicate"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "machine_conflict"

    listed = viewer_client.get(f"{BASE}/machines/")
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["results"][0]["id"] == machine_id
    detail = viewer_client.get(f"{BASE}/machines/{machine_id}/")
    assert detail.status_code == 200
    assert viewer_client.get(f"{BASE}/machines/{uuid.uuid4()}/").status_code == 404
    assert viewer_client.get(f"{BASE}/machines/not-a-uuid/").status_code == 404

    viewer_patch = viewer_client.patch(
        f"{BASE}/machines/{machine_id}/",
        {"name": "Forbidden"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert viewer_patch.status_code == 403
    empty_patch = manager_client.patch(
        f"{BASE}/machines/{machine_id}/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert empty_patch.status_code == 400
    assert empty_patch.json()["error"]["code"] == "invalid"
    patched = manager_client.patch(
        f"{BASE}/machines/{machine_id}/",
        {"name": "API Press Updated", "notes": "Updated"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert patched.status_code == 200, patched.content
    assert patched.json()["name"] == "API Press Updated"
    assert (
        manager_client.patch(
            f"{BASE}/machines/{uuid.uuid4()}/",
            {"name": "Missing"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key(),
        ).json()["error"]["code"]
        == "machine_not_found"
    )

    # Capability creation and cross-field validation error mapping.
    method = make_method()
    bad_range = manager_client.post(
        f"{BASE}/capabilities/",
        {
            "machine": machine_id,
            "production_method": str(method.id),
            "min_width_mm": "100.00",
            "max_width_mm": "50.00",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert bad_range.status_code == 400
    assert bad_range.json()["error"]["code"] == "invalid_machine_input"
    assert "min_width_mm" in bad_range.json()["error"]["details"]
    cap = manager_client.post(
        f"{BASE}/capabilities/",
        {
            "machine": machine_id,
            "production_method": str(method.id),
            "min_width_mm": "0.00",
            "max_width_mm": "1200.00",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert cap.status_code == 201, cap.content
    cap_id = cap.json()["id"]
    assert viewer_client.get(f"{BASE}/capabilities/{cap_id}/").status_code == 200
    assert (
        viewer_client.get(f"{BASE}/capabilities/").json()["count"] == 1
    )
    assert (
        viewer_client.get(
            f"{BASE}/capabilities/?production_method={method.id}"
        ).json()["count"]
        == 1
    )

    material_setup = make_inventory_setup(all_inventory_staff(), receipt=None)
    compat = manager_client.post(
        f"{BASE}/compatibilities/",
        {
            "machine": machine_id,
            "material": str(material_setup["material"].id),
            "notes": "Compatible",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert compat.status_code == 201, compat.content
    compat_id = compat.json()["id"]
    assert viewer_client.get(f"{BASE}/compatibilities/{compat_id}/").status_code == 200
    assert (
        viewer_client.get(
            f"{BASE}/machines/?material={material_setup['material'].id}"
        ).json()["count"]
        == 1
    )
    assert (
        viewer_client.get(f"{BASE}/machines/?production_method={method.id}").json()[
            "count"
        ]
        == 1
    )

    operator = make_machine_staff("view_machine")
    op_assign = manager_client.post(
        f"{BASE}/operator-assignments/",
        {
            "machine": machine_id,
            "operator": str(operator.id),
            "notes": "Assigned via API",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert op_assign.status_code == 201, op_assign.content
    assignment_id = op_assign.json()["id"]
    deactivate_no_perm = viewer_client.post(
        f"{BASE}/operator-assignments/{assignment_id}/deactivate/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert deactivate_no_perm.status_code == 403
    deactivated = manager_client.post(
        f"{BASE}/operator-assignments/{assignment_id}/deactivate/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert deactivated.status_code == 200, deactivated.content
    assert deactivated.json()["is_active"] is False
    again = manager_client.post(
        f"{BASE}/operator-assignments/{assignment_id}/deactivate/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "invalid_machine_state"
    assert (
        viewer_client.get(f"{BASE}/operator-assignments/{assignment_id}/").status_code
        == 200
    )
    assert (
        viewer_client.get(f"{BASE}/operator-assignments/").json()["count"] == 1
    )


def test_machine_api_maintenance_downtime_logs_and_permissions():
    manager = make_machine_staff("view_machine", "manage_machine")
    downtime_operator = make_machine_staff("view_machine", "log_downtime")
    viewer = make_machine_staff("view_machine")
    manager_client = api_client_for(manager)
    downtime_client = api_client_for(downtime_operator)
    viewer_client = api_client_for(viewer)

    created = manager_client.post(
        f"{BASE}/machines/",
        {"code": f"API-M2-{unique_suffix()}", "name": "Flow Machine"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert created.status_code == 201, created.content
    machine_id = created.json()["id"]

    start, end = future_window()
    naive = manager_client.post(
        f"{BASE}/maintenances/",
        {
            "machine": machine_id,
            "title": "Naive",
            "maintenance_type": MaintenanceType.PREVENTIVE,
            "scheduled_start_at": start.replace(tzinfo=None).isoformat(),
            "scheduled_end_at": end.isoformat(),
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert naive.status_code == 400
    assert naive.json()["error"]["code"] == "invalid"

    maintenance_response = manager_client.post(
        f"{BASE}/maintenances/",
        {
            "machine": machine_id,
            "title": "API Maintenance",
            "description": "Synthetic",
            "maintenance_type": MaintenanceType.PREVENTIVE,
            "scheduled_start_at": iso(start),
            "scheduled_end_at": iso(end),
            "notes": "Scheduled via API",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert maintenance_response.status_code == 201, maintenance_response.content
    maintenance_id = maintenance_response.json()["id"]
    assert maintenance_response.json()["status"] == "scheduled"

    denied_start = downtime_client.post(
        f"{BASE}/maintenances/{maintenance_id}/start/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert denied_start.status_code == 403
    start_response = manager_client.post(
        f"{BASE}/maintenances/{maintenance_id}/start/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert start_response.status_code == 200, start_response.content
    assert start_response.json()["status"] == "in_progress"
    detail = viewer_client.get(f"{BASE}/machines/{machine_id}/").json()
    assert detail["status"] == "repair"
    complete_response = manager_client.post(
        f"{BASE}/maintenances/{maintenance_id}/complete/",
        {"notes": "Done"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert complete_response.status_code == 200, complete_response.content
    assert complete_response.json()["status"] == "completed"
    assert complete_response.json()["notes"] == "Done"
    assert (
        viewer_client.get(f"{BASE}/machines/{machine_id}/").json()["status"]
        == "ready"
    )
    assert (
        viewer_client.get(f"{BASE}/maintenances/{maintenance_id}/").status_code
        == 200
    )
    assert viewer_client.get(f"{BASE}/maintenances/").json()["count"] == 1
    assert (
        viewer_client.get(
            f"{BASE}/maintenances/?status=completed"
        ).json()["count"]
        == 1
    )

    denied_downtime = viewer_client.post(
        f"{BASE}/downtimes/",
        {
            "machine": machine_id,
            "downtime_type": DowntimeType.BREAKDOWN,
            "reason": "Viewer cannot log",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert denied_downtime.status_code == 403
    downtime_response = downtime_client.post(
        f"{BASE}/downtimes/",
        {
            "machine": machine_id,
            "downtime_type": DowntimeType.BREAKDOWN,
            "reason": "Synthetic API breakdown",
            "notes": "Logged via API",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert downtime_response.status_code == 201, downtime_response.content
    downtime_id = downtime_response.json()["id"]
    assert (
        viewer_client.get(
            f"{BASE}/downtimes/?active=true&machine={machine_id}"
        ).json()["count"]
        == 1
    )
    assert (
        viewer_client.get(f"{BASE}/machines/{machine_id}/").json()["status"]
        == "broken"
    )
    end_response = downtime_client.post(
        f"{BASE}/downtimes/{downtime_id}/end/",
        {"notes": "Resolved via API"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert end_response.status_code == 200, end_response.content
    assert end_response.json()["ended_at"] is not None
    assert end_response.json()["resolved_by_id"] == str(downtime_operator.id)
    assert (
        viewer_client.get(f"{BASE}/machines/{machine_id}/").json()["status"]
        == "ready"
    )
    assert (
        viewer_client.get(f"{BASE}/downtimes/{downtime_id}/").status_code == 200
    )

    # Production log read endpoints (rows created through the service).
    job_id = uuid.uuid4()
    stage_id = uuid.uuid4()
    log = services.open_stage_log(
        actor=manager,
        machine=Machine.objects.get(pk=machine_id),
        production_job_id=job_id,
        production_stage_id=stage_id,
        operator=manager,
    )
    logs = viewer_client.get(f"{BASE}/production-logs/")
    assert logs.status_code == 200
    assert logs.json()["count"] == 1
    assert logs.json()["results"][0]["id"] == str(log.id)
    assert (
        viewer_client.get(f"{BASE}/production-logs/{log.id}/").status_code == 200
    )
    assert (
        viewer_client.get(
            f"{BASE}/production-logs/?machine={machine_id}&active=true"
        ).json()["count"]
        == 1
    )
    services.close_stage_log(
        actor=manager,
        production_stage_id=stage_id,
        good_quantity=4,
        defective_quantity=1,
    )
    assert (
        viewer_client.get(f"{BASE}/production-logs/?active=false").json()["count"]
        == 1
    )

    # Invalid idempotency key header on an action endpoint.
    bad_key = manager_client.post(
        f"{BASE}/maintenances/{maintenance_id}/complete/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="bad key",
    )
    assert bad_key.status_code == 400
    assert bad_key.json()["error"]["code"] == "invalid_idempotency_key"
