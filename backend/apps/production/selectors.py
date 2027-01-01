"""Read-side query helpers for the Production domain."""

from __future__ import annotations

from .models import (
    OperatorAssignment,
    OutsourcedProduction,
    ProductionAssignment,
    ProductionIssue,
    ProductionJob,
    ProductionMaterialUsage,
    ProductionQualityCheck,
    ProductionStage,
    ProductionStageTemplate,
    ProductionWaste,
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


def template_queryset(params=None):
    qs = ProductionStageTemplate.objects.select_related("product").order_by(
        "product_id", "sequence", "code"
    )
    if params:
        if params.get("product"):
            qs = qs.filter(product_id=params["product"])
        if params.get("global") is not None:
            is_global = _parse_bool(params.get("global"))
            if is_global is True:
                qs = qs.filter(product__isnull=True)
            elif is_global is False:
                qs = qs.filter(product__isnull=False)
        is_active = _parse_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
    return qs


def job_queryset(params=None):
    qs = ProductionJob.objects.select_related(
        "order", "order_item", "created_by", "updated_by"
    ).order_by("-created_at")
    if params:
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("order"):
            qs = qs.filter(order_id=params["order"])
        if params.get("order_item"):
            qs = qs.filter(order_item_id=params["order_item"])
    return qs


def job_detail_queryset():
    return job_queryset().prefetch_related(
        "stages__machine_assignments__machine",
        "stages__operator_assignments__operator",
    )


def stage_queryset(params=None):
    qs = ProductionStage.objects.select_related("job", "template").order_by(
        "job_id", "sequence"
    )
    if params:
        if params.get("job"):
            qs = qs.filter(job_id=params["job"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
    return qs


def machine_assignment_queryset(params=None):
    qs = ProductionAssignment.objects.select_related(
        "stage__job", "machine", "assigned_by"
    ).order_by("-assigned_at")
    if params:
        if params.get("stage"):
            qs = qs.filter(stage_id=params["stage"])
        if params.get("job"):
            qs = qs.filter(stage__job_id=params["job"])
        if params.get("machine"):
            qs = qs.filter(machine_id=params["machine"])
        is_active = _parse_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
    return qs


def operator_assignment_queryset(params=None):
    qs = OperatorAssignment.objects.select_related(
        "stage__job", "operator", "machine", "assigned_by"
    ).order_by("-assigned_at")
    if params:
        if params.get("stage"):
            qs = qs.filter(stage_id=params["stage"])
        if params.get("job"):
            qs = qs.filter(stage__job_id=params["job"])
        if params.get("operator"):
            qs = qs.filter(operator_id=params["operator"])
        is_active = _parse_bool(params.get("is_active"))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)
    return qs


def material_usage_queryset(params=None):
    qs = ProductionMaterialUsage.objects.select_related(
        "job",
        "stage",
        "material",
        "location__warehouse",
        "lot",
        "reservation",
        "inventory_usage",
        "recorded_by",
    ).order_by("-created_at")
    if params:
        if params.get("job"):
            qs = qs.filter(job_id=params["job"])
        if params.get("stage"):
            qs = qs.filter(stage_id=params["stage"])
        if params.get("material"):
            qs = qs.filter(material_id=params["material"])
    return qs


def waste_queryset(params=None):
    qs = ProductionWaste.objects.select_related(
        "job",
        "stage",
        "material",
        "location__warehouse",
        "lot",
        "inventory_usage",
        "recorded_by",
    ).order_by("-created_at")
    if params:
        if params.get("job"):
            qs = qs.filter(job_id=params["job"])
        if params.get("stage"):
            qs = qs.filter(stage_id=params["stage"])
        if params.get("material"):
            qs = qs.filter(material_id=params["material"])
    return qs


def issue_queryset(params=None):
    qs = ProductionIssue.objects.select_related(
        "job", "stage", "created_by", "resolved_by"
    ).order_by("-created_at")
    if params:
        if params.get("job"):
            qs = qs.filter(job_id=params["job"])
        if params.get("stage"):
            qs = qs.filter(stage_id=params["stage"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        is_blocking = _parse_bool(params.get("is_blocking"))
        if is_blocking is not None:
            qs = qs.filter(is_blocking=is_blocking)
    return qs


def quality_check_queryset(params=None):
    qs = ProductionQualityCheck.objects.select_related(
        "job", "stage", "checked_by", "created_by"
    ).order_by("-created_at")
    if params:
        if params.get("job"):
            qs = qs.filter(job_id=params["job"])
        if params.get("stage"):
            qs = qs.filter(stage_id=params["stage"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
    return qs


def outsourcing_queryset(params=None):
    qs = OutsourcedProduction.objects.select_related(
        "job", "stage", "created_by"
    ).order_by("-created_at")
    if params:
        if params.get("job"):
            qs = qs.filter(job_id=params["job"])
        if params.get("stage"):
            qs = qs.filter(stage_id=params["stage"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
    return qs
