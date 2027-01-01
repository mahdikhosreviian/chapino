"""Production domain models and database constraints.

PostgreSQL triggers in migration 0002 enforce immutable snapshots, append-only
material usage/waste/quality history, stage/job status transitions, machine
exclusivity and idempotency immutability.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .constants import (
    HASH_REGEX,
    ISSUE_TYPE_REGEX,
    JOB_NUMBER_REGEX,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_EXTERNAL_REFERENCE_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_IDEMPOTENCY_OPERATION_LENGTH,
    MAX_IDEMPOTENCY_RESULT_ID_LENGTH,
    MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH,
    MAX_JOB_NUMBER_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_SUPPLIER_NAME_LENGTH,
    MAX_TITLE_LENGTH,
    QUANTITY_DECIMAL_PLACES,
    QUANTITY_MAX_DIGITS,
    STAGE_CODE_REGEX,
    IssueStatus,
    JobStatus,
    OutsourcingStatus,
    QualityCheckStatus,
    StageStatus,
)


def _enum_constraint(field_name: str, choices, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__in": [value for value, _ in choices]}),
        name=name,
    )


def _nonblank_constraint(field_name: str, name: str) -> models.CheckConstraint:
    return models.CheckConstraint(
        condition=Q(**{f"{field_name}__regex": r"\S"}),
        name=name,
    )


class ProductionStageTemplate(BaseModel):
    product = models.ForeignKey(
        "catalog.Product",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_stage_templates",
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    description = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH, blank=True, default=""
    )
    sequence = models.PositiveIntegerField()
    requires_quality_check = models.BooleanField(default=False)
    planned_duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_stage_templates_created",
    )

    class Meta:
        ordering = ["product", "sequence", "code"]
        permissions = [
            ("manage_stagetemplate", "Can manage production stage templates"),
        ]
        indexes = [
            models.Index(
                fields=["product", "is_active", "sequence"],
                name="prod_tmpl_product_active_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "code"],
                condition=Q(product__isnull=False),
                name="production_template_product_code_unique",
            ),
            models.UniqueConstraint(
                fields=["code"],
                condition=Q(product__isnull=True),
                name="production_template_global_code_unique",
            ),
            models.UniqueConstraint(
                fields=["product", "sequence"],
                condition=Q(product__isnull=False),
                name="production_template_product_sequence_unique",
            ),
            models.UniqueConstraint(
                fields=["sequence"],
                condition=Q(product__isnull=True),
                name="production_template_global_sequence_unique",
            ),
            models.CheckConstraint(
                condition=Q(code__regex=STAGE_CODE_REGEX),
                name="production_template_code_format",
            ),
            _nonblank_constraint("name", "production_template_name_nonblank"),
            models.CheckConstraint(
                condition=Q(sequence__gte=1),
                name="production_template_sequence_positive",
            ),
            models.CheckConstraint(
                condition=Q(planned_duration_minutes__isnull=True)
                | Q(planned_duration_minutes__gte=1),
                name="production_template_duration_positive",
            ),
        ]


class ProductionJob(BaseModel):
    order = models.ForeignKey(
        "orders.Order", on_delete=models.PROTECT, related_name="production_jobs"
    )
    order_item = models.ForeignKey(
        "orders.OrderItem",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_jobs",
    )
    job_number = models.CharField(
        max_length=MAX_JOB_NUMBER_LENGTH, unique=True
    )
    status = models.CharField(
        max_length=16,
        choices=JobStatus.choices,
        default=JobStatus.PLANNED,
        db_index=True,
    )
    approved_versions = models.JSONField(default=list, blank=True)
    readiness_snapshot_hash = models.CharField(max_length=64)
    pause_reason = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    planned_start_at = models.DateTimeField(null=True, blank=True)
    actual_start_at = models.DateTimeField(null=True, blank=True)
    actual_end_at = models.DateTimeField(null=True, blank=True)
    actual_cost_toman = models.BigIntegerField(null=True, blank=True)
    cost_reason = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_jobs_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("manage_productionjob", "Can create and plan production jobs"),
            ("execute_production", "Can start, pause, resume and complete production"),
            ("record_materialusage", "Can record production material usage and waste"),
            ("manage_qualitycheck", "Can create and decide quality checks"),
            ("manage_outsourcing", "Can manage outsourced production"),
            ("record_cost", "Can record actual production cost"),
        ]
        indexes = [
            models.Index(
                fields=["status", "created_at"], name="prod_job_status_created_idx"
            ),
            models.Index(
                fields=["order", "status"], name="prod_job_order_status_idx"
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(job_number__regex=JOB_NUMBER_REGEX),
                name="production_job_number_format",
            ),
            _enum_constraint("status", JobStatus.choices, "production_job_status_valid"),
            models.CheckConstraint(
                condition=Q(readiness_snapshot_hash__regex=HASH_REGEX),
                name="production_job_snapshot_hash_format",
            ),
            models.CheckConstraint(
                condition=Q(actual_cost_toman__isnull=True)
                | Q(actual_cost_toman__gte=0),
                name="production_job_cost_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(actual_start_at__isnull=True)
                | Q(actual_end_at__isnull=True)
                | Q(actual_end_at__gte=F("actual_start_at")),
                name="production_job_actual_order",
            ),
            models.CheckConstraint(
                condition=~Q(status=JobStatus.PAUSED)
                | Q(pause_reason__regex=r"\S"),
                name="production_job_paused_reason_required",
            ),
            models.UniqueConstraint(
                fields=["order"],
                condition=Q(order_item__isnull=True),
                name="production_job_order_level_unique",
            ),
            models.UniqueConstraint(
                fields=["order_item"],
                condition=Q(order_item__isnull=False),
                name="production_job_order_item_unique",
            ),
        ]


class ProductionStage(BaseModel):
    job = models.ForeignKey(
        ProductionJob, on_delete=models.PROTECT, related_name="stages"
    )
    template = models.ForeignKey(
        ProductionStageTemplate,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="stages",
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    sequence = models.PositiveIntegerField()
    status = models.CharField(
        max_length=16,
        choices=StageStatus.choices,
        default=StageStatus.PENDING,
        db_index=True,
    )
    requires_quality_check = models.BooleanField(default=False)
    planned_duration_minutes = models.PositiveIntegerField(null=True, blank=True)
    pause_reason = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    actual_start_at = models.DateTimeField(null=True, blank=True)
    actual_end_at = models.DateTimeField(null=True, blank=True)
    good_quantity = models.PositiveIntegerField(default=0)
    defective_quantity = models.PositiveIntegerField(default=0)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["job", "sequence"]
        indexes = [
            models.Index(
                fields=["status", "job"], name="prod_stage_status_job_idx"
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["job", "code"],
                name="production_stage_job_code_unique",
            ),
            models.UniqueConstraint(
                fields=["job", "sequence"],
                name="production_stage_job_sequence_unique",
            ),
            models.CheckConstraint(
                condition=Q(code__regex=STAGE_CODE_REGEX),
                name="production_stage_code_format",
            ),
            _nonblank_constraint("name", "production_stage_name_nonblank"),
            models.CheckConstraint(
                condition=Q(sequence__gte=1),
                name="production_stage_sequence_positive",
            ),
            _enum_constraint("status", StageStatus.choices, "production_stage_status_valid"),
            models.CheckConstraint(
                condition=Q(planned_duration_minutes__isnull=True)
                | Q(planned_duration_minutes__gte=1),
                name="production_stage_duration_positive",
            ),
            models.CheckConstraint(
                condition=Q(actual_start_at__isnull=True)
                | Q(actual_end_at__isnull=True)
                | Q(actual_end_at__gte=F("actual_start_at")),
                name="production_stage_actual_order",
            ),
            models.CheckConstraint(
                condition=~Q(status=StageStatus.PAUSED)
                | Q(pause_reason__regex=r"\S"),
                name="production_stage_paused_reason_required",
            ),
        ]


class ProductionAssignment(BaseModel):
    stage = models.ForeignKey(
        ProductionStage,
        on_delete=models.PROTECT,
        related_name="machine_assignments",
    )
    machine = models.ForeignKey(
        "machines.Machine",
        on_delete=models.PROTECT,
        related_name="production_assignments",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_assignments_made",
    )
    assigned_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-assigned_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["stage"],
                condition=Q(is_active=True),
                name="production_one_active_machine_assignment",
            ),
            models.CheckConstraint(
                condition=Q(is_active=True, ended_at__isnull=True)
                | Q(is_active=False, ended_at__isnull=False),
                name="production_machine_assignment_active_consistency",
            ),
        ]


class OperatorAssignment(BaseModel):
    stage = models.ForeignKey(
        ProductionStage,
        on_delete=models.PROTECT,
        related_name="operator_assignments",
    )
    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_operator_assignments",
    )
    machine = models.ForeignKey(
        "machines.Machine",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_operator_assignments",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_operator_assignments_made",
    )
    assigned_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-assigned_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["stage", "operator"],
                condition=Q(is_active=True),
                name="production_one_active_operator_assignment",
            ),
            models.CheckConstraint(
                condition=Q(is_active=True, ended_at__isnull=True)
                | Q(is_active=False, ended_at__isnull=False),
                name="production_operator_assignment_active_consistency",
            ),
        ]


class ProductionMaterialUsage(BaseModel):
    job = models.ForeignKey(
        ProductionJob, on_delete=models.PROTECT, related_name="material_usages"
    )
    stage = models.ForeignKey(
        ProductionStage,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="material_usages",
    )
    material = models.ForeignKey(
        "inventory.Material",
        on_delete=models.PROTECT,
        related_name="production_usages",
    )
    location = models.ForeignKey(
        "inventory.StockLocation",
        on_delete=models.PROTECT,
        related_name="production_usages",
    )
    lot = models.ForeignKey(
        "inventory.MaterialLot",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_usages",
    )
    reservation = models.ForeignKey(
        "inventory.StockReservation",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_usages",
    )
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS, decimal_places=QUANTITY_DECIMAL_PLACES
    )
    unit = models.CharField(max_length=32)
    inventory_usage = models.OneToOneField(
        "inventory.MaterialUsage",
        on_delete=models.PROTECT,
        related_name="production_usage",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_material_usages_recorded",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="production_usage_quantity_positive",
            ),
            _nonblank_constraint("unit", "production_usage_unit_nonblank"),
        ]


class ProductionWaste(BaseModel):
    job = models.ForeignKey(
        ProductionJob, on_delete=models.PROTECT, related_name="wastes"
    )
    stage = models.ForeignKey(
        ProductionStage,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="wastes",
    )
    material = models.ForeignKey(
        "inventory.Material",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_wastes",
    )
    location = models.ForeignKey(
        "inventory.StockLocation",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_wastes",
    )
    lot = models.ForeignKey(
        "inventory.MaterialLot",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_wastes",
    )
    inventory_usage = models.OneToOneField(
        "inventory.MaterialUsage",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_waste_usage",
    )
    quantity = models.DecimalField(
        max_digits=QUANTITY_MAX_DIGITS, decimal_places=QUANTITY_DECIMAL_PLACES
    )
    unit = models.CharField(max_length=32)
    reason = models.TextField(max_length=MAX_REASON_LENGTH)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_wastes_recorded",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="production_waste_quantity_positive",
            ),
            _nonblank_constraint("unit", "production_waste_unit_nonblank"),
            _nonblank_constraint("reason", "production_waste_reason_nonblank"),
            models.CheckConstraint(
                condition=(
                    Q(material__isnull=True, location__isnull=True, lot__isnull=True)
                    & Q(inventory_usage__isnull=True)
                )
                | (
                    Q(material__isnull=False, location__isnull=False)
                    & Q(inventory_usage__isnull=False)
                ),
                name="production_waste_inventory_link_consistency",
            ),
        ]


class ProductionIssue(BaseModel):
    job = models.ForeignKey(
        ProductionJob, on_delete=models.PROTECT, related_name="issues"
    )
    stage = models.ForeignKey(
        ProductionStage,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="issues",
    )
    issue_type = models.CharField(max_length=64)
    title = models.CharField(max_length=MAX_TITLE_LENGTH)
    description = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH, blank=True, default=""
    )
    is_blocking = models.BooleanField(default=False)
    status = models.CharField(
        max_length=16, choices=IssueStatus.choices, default=IssueStatus.OPEN
    )
    resolution_note = models.TextField(
        max_length=MAX_REASON_LENGTH, blank=True, default=""
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_issues_resolved",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_issues_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["job", "status", "is_blocking"],
                name="prod_issue_blocking_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(issue_type__regex=ISSUE_TYPE_REGEX),
                name="production_issue_type_format",
            ),
            _nonblank_constraint("title", "production_issue_title_nonblank"),
            _enum_constraint("status", IssueStatus.choices, "production_issue_status_valid"),
            models.CheckConstraint(
                condition=Q(status=IssueStatus.OPEN)
                | (
                    Q(status=IssueStatus.RESOLVED)
                    & Q(resolved_by__isnull=False)
                    & Q(resolved_at__isnull=False)
                    & Q(resolution_note__regex=r"\S")
                ),
                name="production_issue_resolution_required",
            ),
        ]


class ProductionQualityCheck(BaseModel):
    job = models.ForeignKey(
        ProductionJob, on_delete=models.PROTECT, related_name="quality_checks"
    )
    stage = models.ForeignKey(
        ProductionStage,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="quality_checks",
    )
    status = models.CharField(
        max_length=16,
        choices=QualityCheckStatus.choices,
        default=QualityCheckStatus.PENDING,
    )
    checklist = models.JSONField(default=list, blank=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="production_quality_checks",
    )
    checked_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_quality_checks_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            _enum_constraint(
                "status",
                QualityCheckStatus.choices,
                "production_qc_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(status=QualityCheckStatus.PENDING)
                | (
                    Q(status__in=[QualityCheckStatus.PASSED, QualityCheckStatus.FAILED])
                    & Q(checked_by__isnull=False)
                    & Q(checked_at__isnull=False)
                ),
                name="production_qc_decision_required",
            ),
        ]


class OutsourcedProduction(BaseModel):
    job = models.ForeignKey(
        ProductionJob,
        on_delete=models.PROTECT,
        related_name="outsourcing_records",
    )
    stage = models.ForeignKey(
        ProductionStage,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="outsourcing_records",
    )
    supplier_name = models.CharField(max_length=MAX_SUPPLIER_NAME_LENGTH)
    description = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH, blank=True, default=""
    )
    status = models.CharField(
        max_length=16,
        choices=OutsourcingStatus.choices,
        default=OutsourcingStatus.PLANNED,
    )
    cost_toman = models.BigIntegerField(null=True, blank=True)
    actual_start_at = models.DateTimeField(null=True, blank=True)
    actual_end_at = models.DateTimeField(null=True, blank=True)
    external_reference = models.CharField(
        max_length=MAX_EXTERNAL_REFERENCE_LENGTH, blank=True, default=""
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="outsourced_production_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            _nonblank_constraint("supplier_name", "production_outsourcing_supplier_nonblank"),
            _enum_constraint(
                "status",
                OutsourcingStatus.choices,
                "production_outsourcing_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(cost_toman__isnull=True) | Q(cost_toman__gte=0),
                name="production_outsourcing_cost_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(actual_start_at__isnull=True)
                | Q(actual_end_at__isnull=True)
                | Q(actual_end_at__gte=F("actual_start_at")),
                name="production_outsourcing_actual_order",
            ),
        ]


class ProductionIdempotencyRecord(BaseModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_idempotency_records",
    )
    actor_scope = models.CharField(max_length=128)
    operation = models.CharField(max_length=MAX_IDEMPOTENCY_OPERATION_LENGTH)
    idempotency_key = models.CharField(max_length=MAX_IDEMPOTENCY_KEY_LENGTH)
    request_hash = models.CharField(max_length=64)
    result_type = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH)
    result_id = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_ID_LENGTH)
    response_hash = models.CharField(max_length=64)
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor_scope", "operation", "idempotency_key"],
                name="production_idempotency_scope_key_unique",
            ),
            models.CheckConstraint(
                condition=Q(request_hash__regex=HASH_REGEX),
                name="production_idempotency_request_hash_format",
            ),
            models.CheckConstraint(
                condition=Q(response_hash__regex=HASH_REGEX),
                name="production_idempotency_response_hash_format",
            ),
            _nonblank_constraint(
                "operation", "production_idempotency_operation_nonblank"
            ),
            _nonblank_constraint(
                "result_type", "production_idempotency_result_type_nonblank"
            ),
            _nonblank_constraint(
                "result_id", "production_idempotency_result_id_nonblank"
            ),
        ]
