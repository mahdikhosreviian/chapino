"""Read-side query helpers for the Machines domain."""

from __future__ import annotations

from .models import (
    Machine,
    MachineCapability,
    MachineDowntime,
    MachineMaintenance,
    MachineMaterialCompatibility,
    MachineOperatorAssignment,
    MachineProductionLog,
)


def _parse_bool(value):
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return value
    lowered = str(value).strip().lower()
    if lowered in {"1", "true", "yes"}:
        return True
    if lowered in {"0", "false", "no"}:
        return False
    return None


def machine_queryset(params=None):
    qs = Machine.objects.all().order_by("code")
    if params:
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        is_active = _parse_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
        if params.get("production_method"):
            qs = qs.filter(
                capabilities__production_method_id=params["production_method"]
            ).distinct()
        if params.get("material"):
            qs = qs.filter(
                material_compatibilities__material_id=params["material"]
            ).distinct()
    return qs


def capability_queryset(params=None):
    qs = MachineCapability.objects.select_related(
        "machine", "production_method"
    ).order_by("machine__code", "production_method__code")
    if params:
        if params.get("machine"):
            qs = qs.filter(machine_id=params["machine"])
        if params.get("production_method"):
            qs = qs.filter(production_method_id=params["production_method"])
    return qs


def compatibility_queryset(params=None):
    qs = MachineMaterialCompatibility.objects.select_related(
        "machine", "material"
    ).order_by("machine__code", "material__code")
    if params:
        if params.get("machine"):
            qs = qs.filter(machine_id=params["machine"])
        if params.get("material"):
            qs = qs.filter(material_id=params["material"])
    return qs


def operator_assignment_queryset(params=None):
    qs = MachineOperatorAssignment.objects.select_related(
        "machine", "operator", "assigned_by"
    ).order_by("machine__code", "operator__username")
    if params:
        if params.get("machine"):
            qs = qs.filter(machine_id=params["machine"])
        if params.get("operator"):
            qs = qs.filter(operator_id=params["operator"])
        is_active = _parse_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
    return qs


def maintenance_queryset(params=None):
    qs = MachineMaintenance.objects.select_related(
        "machine", "created_by"
    ).order_by("-scheduled_start_at")
    if params:
        if params.get("machine"):
            qs = qs.filter(machine_id=params["machine"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("maintenance_type"):
            qs = qs.filter(maintenance_type=params["maintenance_type"])
    return qs


def downtime_queryset(params=None):
    qs = MachineDowntime.objects.select_related(
        "machine", "created_by", "resolved_by"
    ).order_by("-started_at")
    if params:
        if params.get("machine"):
            qs = qs.filter(machine_id=params["machine"])
        if params.get("downtime_type"):
            qs = qs.filter(downtime_type=params["downtime_type"])
        active = _parse_bool(params.get("active"))
        if active is True:
            qs = qs.filter(ended_at__isnull=True)
        elif active is False:
            qs = qs.filter(ended_at__isnull=False)
    return qs


def production_log_queryset(params=None):
    qs = MachineProductionLog.objects.select_related(
        "machine", "operator", "created_by"
    ).order_by("-started_at")
    if params:
        if params.get("machine"):
            qs = qs.filter(machine_id=params["machine"])
        if params.get("production_job_id"):
            qs = qs.filter(production_job_id=params["production_job_id"])
        if params.get("production_stage_id"):
            qs = qs.filter(production_stage_id=params["production_stage_id"])
        active = _parse_bool(params.get("active"))
        if active is True:
            qs = qs.filter(ended_at__isnull=True)
        elif active is False:
            qs = qs.filter(ended_at__isnull=False)
    return qs
