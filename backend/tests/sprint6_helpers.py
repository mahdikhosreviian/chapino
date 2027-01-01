"""Synthetic helpers for Sprint 6 Inventory, Machines and Production tests.

All names, codes, quantities and costs are arbitrary engineering test values.
No real operational policies, tariffs or customer data are encoded.
"""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth.models import Permission
from django.utils import timezone
from rest_framework.test import APIClient

from apps.machines import services as machine_services
from apps.prepress import services as prepress_services
from apps.production import services as production_services
from apps.inventory import services as inventory_services
from tests.catalog_helpers import make_method, unique_suffix
from tests.files_helpers import make_customer, make_raw_order, upload_file
from tests.utils import authenticate, create_staff

INVENTORY_PERMISSIONS = (
    "view_inventory",
    "manage_inventory_setup",
    "move_stock",
    "adjust_stock",
    "reserve_stock",
    "consume_stock",
)

MACHINE_PERMISSIONS = (
    "view_machine",
    "manage_machine",
    "log_downtime",
)

PRODUCTION_PERMISSIONS = (
    "view_productionjob",
    "manage_productionjob",
    "execute_production",
    "record_materialusage",
    "manage_qualitycheck",
    "manage_outsourcing",
    "manage_stagetemplate",
    "record_cost",
)


def key(prefix: str = "s6") -> str:
    return f"{prefix}-{unique_suffix()}"


def _clear_perm_cache(user) -> None:
    for attr in ("_perm_cache", "_user_perm_cache", "_group_perm_cache"):
        if hasattr(user, attr):
            delattr(user, attr)


def _grant_permissions(user, app_label: str, codenames):
    permissions = Permission.objects.filter(
        content_type__app_label=app_label,
        codename__in=list(codenames),
    )
    found = set(permissions.values_list("codename", flat=True))
    missing = sorted(set(codenames) - found)
    assert not missing, f"Missing {app_label} permissions: {missing}"
    user.user_permissions.add(*permissions)
    _clear_perm_cache(user)
    return user


def grant_inventory_permissions(user, *codenames: str):
    return _grant_permissions(user, "inventory", codenames)


def grant_machine_permissions(user, *codenames: str):
    return _grant_permissions(user, "machines", codenames)


def grant_production_permissions(user, *codenames: str):
    return _grant_permissions(user, "production", codenames)


def _make_staff(prefix: str, app_label: str, codenames, **overrides):
    staff = create_staff(
        username=f"{prefix}-{unique_suffix()}",
        password="StrongPass123!",
        phone_number=None,
        **overrides,
    )
    if codenames:
        if app_label == "inventory":
            grant_inventory_permissions(staff, *codenames)
        elif app_label == "machines":
            grant_machine_permissions(staff, *codenames)
        elif app_label == "production":
            grant_production_permissions(staff, *codenames)
    return staff


def make_inventory_staff(*codenames: str, **overrides):
    return _make_staff("inv-staff", "inventory", codenames, **overrides)


def make_machine_staff(*codenames: str, **overrides):
    return _make_staff("machine-staff", "machines", codenames, **overrides)


def make_production_staff(*codenames: str, **overrides):
    return _make_staff("prod-staff", "production", codenames, **overrides)


def all_inventory_staff(**overrides):
    return make_inventory_staff(*INVENTORY_PERMISSIONS, **overrides)


def all_machine_staff(**overrides):
    return make_machine_staff(*MACHINE_PERMISSIONS, **overrides)


def all_production_staff(**overrides):
    return make_production_staff(*PRODUCTION_PERMISSIONS, **overrides)


def api_client_for(user) -> APIClient:
    client = APIClient()
    authenticate(client, user)
    return client


def make_inventory_setup(
    actor,
    *,
    unit: str = "sheet",
    lot_tracked: bool = False,
    minimum_stock_quantity=None,
    receipt: str | None = "100.000",
    with_second_location: bool = True,
):
    suffix = unique_suffix()
    category = inventory_services.create_material_category(
        actor=actor,
        code=f"cat-{suffix}",
        name="Synthetic Material Category",
        idempotency_key=key("inv-cat"),
    )
    warehouse = inventory_services.create_warehouse(
        actor=actor,
        code=f"wh-{suffix}",
        name="Synthetic Warehouse",
        idempotency_key=key("inv-wh"),
    )
    location = inventory_services.create_stock_location(
        actor=actor,
        warehouse_id=warehouse.id,
        code="main",
        name="Main Location",
        idempotency_key=key("inv-loc"),
    )
    second_location = None
    if with_second_location:
        second_location = inventory_services.create_stock_location(
            actor=actor,
            warehouse_id=warehouse.id,
            code="secondary",
            name="Secondary Location",
            idempotency_key=key("inv-loc2"),
        )
    material = inventory_services.create_material(
        actor=actor,
        category_id=category.id,
        code=f"mat-{suffix}",
        name="Synthetic Material",
        unit=unit,
        minimum_stock_quantity=minimum_stock_quantity,
        is_lot_tracked=lot_tracked,
        idempotency_key=key("inv-mat"),
    )
    lot = None
    if lot_tracked:
        lot = inventory_services.create_material_lot(
            actor=actor,
            material_id=material.id,
            code=f"LOT-{suffix}",
            idempotency_key=key("inv-lot"),
        )
    movement = None
    if receipt is not None:
        movement = inventory_services.record_stock_receipt(
            actor=actor,
            material_id=material.id,
            location_id=location.id,
            quantity=receipt,
            reason="Synthetic initial receipt",
            lot_id=lot.id if lot else None,
            idempotency_key=key("inv-receipt"),
        )
    return {
        "category": category,
        "warehouse": warehouse,
        "location": location,
        "second_location": second_location,
        "material": material,
        "lot": lot,
        "movement": movement,
    }


def make_machine(actor, *, code: str | None = None, name: str = "Synthetic Machine"):
    return machine_services.create_machine(
        actor=actor,
        code=code or f"M-{unique_suffix()}",
        name=name,
        max_width_mm="1200.00",
        max_height_mm="900.00",
        max_units_per_hour="100.000",
        idempotency_key=key("machine"),
    )


def make_ready_order(*, customer=None, actor=None, filename="artwork.png"):
    customer = customer or make_customer()
    order = make_raw_order(customer=customer, actor=actor)
    _session, version = upload_file(order, filename=filename)
    approval = prepress_services.approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=order.id,
        version_id=version.id,
        approval_text="Synthetic customer approval for production.",
        idempotency_key=key("approve"),
    )
    return {"customer": customer, "order": order, "version": version, "approval": approval}


def make_production_setup(
    *,
    production_actor=None,
    machine_actor=None,
    inventory_actor=None,
    stage_count: int = 1,
    requires_quality_check: bool = False,
    planned_duration_minutes: int | None = 30,
    method=None,
    material_setup=None,
    ready_order=None,
):
    """Build a ready-to-run production job with machine/operator/inventory stock."""

    production_actor = production_actor or all_production_staff()
    machine_actor = machine_actor or all_machine_staff()
    inventory_actor = inventory_actor or all_inventory_staff()
    method = method or make_method()
    ready_order = ready_order or make_ready_order()
    material_setup = material_setup or make_inventory_setup(inventory_actor)
    machine = make_machine(machine_actor)
    machine_services.create_machine_capability(
        actor=machine_actor,
        machine_id=machine.id,
        production_method_id=method.id,
        idempotency_key=key("cap"),
    )
    operator = all_machine_staff()
    assignment = machine_services.assign_machine_operator(
        actor=machine_actor,
        machine_id=machine.id,
        operator_id=operator.id,
        idempotency_key=key("machine-op"),
    )
    templates = []
    for sequence in range(1, stage_count + 1):
        templates.append(
            production_services.create_stage_template(
                actor=production_actor,
                code=f"stage_{sequence}_{unique_suffix()[:4]}",
                name=f"Synthetic Stage {sequence}",
                sequence=sequence,
                requires_quality_check=requires_quality_check and sequence == 1,
                planned_duration_minutes=planned_duration_minutes,
                idempotency_key=key("template"),
            )
        )
    job = production_services.create_production_job(
        actor=production_actor,
        order_id=ready_order["order"].id,
        idempotency_key=key("job"),
    )
    return {
        **ready_order,
        **material_setup,
        "method": method,
        "machine": machine,
        "operator": operator,
        "operator_assignment": assignment,
        "templates": templates,
        "job": job,
    }


def start_ready_job(job, actor):
    return production_services.start_production_job(
        actor=actor,
        job_id=job.id,
        idempotency_key=key("job-start"),
    )


def assign_and_start_stage(job, actor, machine, operator):
    stage = job.stages.order_by("sequence").first()
    production_services.assign_machine(
        actor=actor,
        job_id=job.id,
        stage_id=stage.id,
        machine_id=machine.id,
        idempotency_key=key("assign-machine"),
    )
    production_services.assign_operator(
        actor=actor,
        job_id=job.id,
        stage_id=stage.id,
        operator_id=operator.id,
        idempotency_key=key("assign-operator"),
    )
    production_services.start_stage(
        actor=actor,
        stage_id=stage.id,
        idempotency_key=key("start-stage"),
    )
    stage.refresh_from_db()
    return stage


def iso(dt) -> str:
    if dt is None:
        return ""
    return dt.isoformat()


def future_window(*, hours: int = 2):
    start = timezone.now() + timedelta(hours=1)
    return start, start + timedelta(hours=hours)
