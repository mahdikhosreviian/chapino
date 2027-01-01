"""Machines domain models and database constraints.

PostgreSQL triggers in migration 0002 enforce append-only records, one-way
status transitions, active downtime uniqueness and idempotency immutability.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .constants import (
    CAPACITY_DECIMAL_PLACES,
    CAPACITY_MAX_DIGITS,
    CODE_REGEX,
    DIMENSION_DECIMAL_PLACES,
    DIMENSION_MAX_DIGITS,
    HASH_REGEX,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_IDEMPOTENCY_OPERATION_LENGTH,
    MAX_IDEMPOTENCY_RESULT_ID_LENGTH,
    MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH,
    MAX_NAME_LENGTH,
    MAX_NOTES_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_TITLE_LENGTH,
    DowntimeType,
    MachineStatus,
    MaintenanceStatus,
    MaintenanceType,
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


class Machine(BaseModel):
    code = models.CharField(max_length=MAX_CODE_LENGTH, unique=True)
    name = models.CharField(max_length=MAX_NAME_LENGTH)
    description = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH, blank=True, default=""
    )
    status = models.CharField(
        max_length=16,
        choices=MachineStatus.choices,
        default=MachineStatus.READY,
        db_index=True,
    )
    is_active = models.BooleanField(default=True, db_index=True)
    max_width_mm = models.DecimalField(
        max_digits=DIMENSION_MAX_DIGITS,
        decimal_places=DIMENSION_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    max_height_mm = models.DecimalField(
        max_digits=DIMENSION_MAX_DIGITS,
        decimal_places=DIMENSION_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    max_units_per_hour = models.DecimalField(
        max_digits=CAPACITY_MAX_DIGITS,
        decimal_places=CAPACITY_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")

    class Meta:
        ordering = ["code"]
        permissions = [
            ("manage_machine", "Can create and update machines and setup"),
            ("log_downtime", "Can start and end machine downtime"),
        ]
        indexes = [
            models.Index(fields=["status", "is_active"], name="mach_status_active_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="machines_machine_code_format",
            ),
            _nonblank_constraint("name", "machines_machine_name_nonblank"),
            _enum_constraint(
                "status", MachineStatus.choices, "machines_machine_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(max_width_mm__isnull=True) | Q(max_width_mm__gt=0),
                name="machines_machine_width_positive",
            ),
            models.CheckConstraint(
                condition=Q(max_height_mm__isnull=True) | Q(max_height_mm__gt=0),
                name="machines_machine_height_positive",
            ),
            models.CheckConstraint(
                condition=Q(max_units_per_hour__isnull=True)
                | Q(max_units_per_hour__gt=0),
                name="machines_machine_capacity_positive",
            ),
        ]


class MachineCapability(BaseModel):
    machine = models.ForeignKey(
        Machine, on_delete=models.PROTECT, related_name="capabilities"
    )
    production_method = models.ForeignKey(
        "catalog.ProductionMethod",
        on_delete=models.PROTECT,
        related_name="machine_capabilities",
    )
    min_width_mm = models.DecimalField(
        max_digits=DIMENSION_MAX_DIGITS,
        decimal_places=DIMENSION_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    max_width_mm = models.DecimalField(
        max_digits=DIMENSION_MAX_DIGITS,
        decimal_places=DIMENSION_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    min_height_mm = models.DecimalField(
        max_digits=DIMENSION_MAX_DIGITS,
        decimal_places=DIMENSION_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    max_height_mm = models.DecimalField(
        max_digits=DIMENSION_MAX_DIGITS,
        decimal_places=DIMENSION_DECIMAL_PLACES,
        null=True,
        blank=True,
    )
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")

    class Meta:
        ordering = ["machine__code", "production_method__code"]
        constraints = [
            models.UniqueConstraint(
                fields=["machine", "production_method"],
                name="machines_capability_machine_method_unique",
            ),
            models.CheckConstraint(
                condition=Q(min_width_mm__isnull=True) | Q(min_width_mm__gte=0),
                name="machines_capability_min_width_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(max_width_mm__isnull=True) | Q(max_width_mm__gt=0),
                name="machines_capability_max_width_positive",
            ),
            models.CheckConstraint(
                condition=Q(min_height_mm__isnull=True) | Q(min_height_mm__gte=0),
                name="machines_capability_min_height_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(max_height_mm__isnull=True) | Q(max_height_mm__gt=0),
                name="machines_capability_max_height_positive",
            ),
            models.CheckConstraint(
                condition=Q(min_width_mm__isnull=True)
                | Q(max_width_mm__isnull=True)
                | Q(min_width_mm__lte=F("max_width_mm")),
                name="machines_capability_width_range_valid",
            ),
            models.CheckConstraint(
                condition=Q(min_height_mm__isnull=True)
                | Q(max_height_mm__isnull=True)
                | Q(min_height_mm__lte=F("max_height_mm")),
                name="machines_capability_height_range_valid",
            ),
        ]


class MachineMaterialCompatibility(BaseModel):
    machine = models.ForeignKey(
        Machine, on_delete=models.PROTECT, related_name="material_compatibilities"
    )
    material = models.ForeignKey(
        "inventory.Material",
        on_delete=models.PROTECT,
        related_name="machine_compatibilities",
    )
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")

    class Meta:
        ordering = ["machine__code", "material__code"]
        constraints = [
            models.UniqueConstraint(
                fields=["machine", "material"],
                name="machines_compatibility_machine_material_unique",
            ),
        ]


class MachineMaintenance(BaseModel):
    machine = models.ForeignKey(
        Machine, on_delete=models.PROTECT, related_name="maintenances"
    )
    title = models.CharField(max_length=MAX_TITLE_LENGTH)
    description = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH, blank=True, default=""
    )
    maintenance_type = models.CharField(
        max_length=16, choices=MaintenanceType.choices
    )
    status = models.CharField(
        max_length=16,
        choices=MaintenanceStatus.choices,
        default=MaintenanceStatus.SCHEDULED,
        db_index=True,
    )
    scheduled_start_at = models.DateTimeField()
    scheduled_end_at = models.DateTimeField()
    actual_start_at = models.DateTimeField(null=True, blank=True)
    actual_end_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="machine_maintenances_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-scheduled_start_at"]
        indexes = [
            models.Index(
                fields=["machine", "status"], name="mach_maint_machine_status_idx"
            ),
        ]
        constraints = [
            _nonblank_constraint("title", "machines_maintenance_title_nonblank"),
            _enum_constraint(
                "maintenance_type",
                MaintenanceType.choices,
                "machines_maintenance_type_valid",
            ),
            _enum_constraint(
                "status",
                MaintenanceStatus.choices,
                "machines_maintenance_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(scheduled_end_at__gt=F("scheduled_start_at")),
                name="machines_maintenance_schedule_order",
            ),
            models.CheckConstraint(
                condition=Q(actual_start_at__isnull=True)
                | Q(actual_end_at__isnull=True)
                | Q(actual_end_at__gte=F("actual_start_at")),
                name="machines_maintenance_actual_order",
            ),
        ]


class MachineDowntime(BaseModel):
    machine = models.ForeignKey(
        Machine, on_delete=models.PROTECT, related_name="downtimes"
    )
    downtime_type = models.CharField(max_length=16, choices=DowntimeType.choices)
    reason = models.TextField(max_length=MAX_REASON_LENGTH)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="machine_downtimes_resolved",
    )
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="machine_downtimes_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["machine"],
                condition=Q(ended_at__isnull=True),
                name="machines_one_active_downtime_per_machine",
            ),
            _nonblank_constraint("reason", "machines_downtime_reason_nonblank"),
            _enum_constraint(
                "downtime_type",
                DowntimeType.choices,
                "machines_downtime_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True) | Q(ended_at__gte=F("started_at")),
                name="machines_downtime_end_after_start",
            ),
        ]


class MachineOperatorAssignment(BaseModel):
    machine = models.ForeignKey(
        Machine, on_delete=models.PROTECT, related_name="operator_assignments"
    )
    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="machine_operator_assignments",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="machine_operator_assignments_made",
    )
    assigned_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["machine__code", "operator__username"]
        constraints = [
            models.UniqueConstraint(
                fields=["machine", "operator"],
                name="machines_operator_assignment_unique",
            ),
            models.CheckConstraint(
                condition=Q(is_active=True, ended_at__isnull=True)
                | Q(is_active=False, ended_at__isnull=False),
                name="machines_operator_assignment_active_consistency",
            ),
        ]


class MachineProductionLog(BaseModel):
    machine = models.ForeignKey(
        Machine, on_delete=models.PROTECT, related_name="production_logs"
    )
    production_job_id = models.UUIDField(db_index=True)
    production_stage_id = models.UUIDField(db_index=True)
    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="machine_production_logs",
    )
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    good_quantity = models.PositiveIntegerField(default=0)
    defective_quantity = models.PositiveIntegerField(default=0)
    notes = models.TextField(max_length=MAX_NOTES_LENGTH, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="machine_production_logs_created",
    )
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["machine"],
                condition=Q(ended_at__isnull=True),
                name="machines_one_active_log_per_machine",
            ),
            models.UniqueConstraint(
                fields=["production_stage_id"],
                condition=Q(ended_at__isnull=True),
                name="machines_one_active_log_per_stage",
            ),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True) | Q(ended_at__gte=F("started_at")),
                name="machines_log_end_after_start",
            ),
        ]


class MachineIdempotencyRecord(BaseModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="machine_idempotency_records",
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
                name="machines_idempotency_scope_key_unique",
            ),
            models.CheckConstraint(
                condition=Q(request_hash__regex=HASH_REGEX),
                name="machines_idempotency_request_hash_format",
            ),
            models.CheckConstraint(
                condition=Q(response_hash__regex=HASH_REGEX),
                name="machines_idempotency_response_hash_format",
            ),
            _nonblank_constraint(
                "operation", "machines_idempotency_operation_nonblank"
            ),
            _nonblank_constraint(
                "result_type", "machines_idempotency_result_type_nonblank"
            ),
            _nonblank_constraint(
                "result_id", "machines_idempotency_result_id_nonblank"
            ),
        ]
