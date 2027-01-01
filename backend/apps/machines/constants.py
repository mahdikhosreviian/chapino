"""Constants for the Sprint 6 Machines domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

MAX_CODE_LENGTH = 64
MAX_NAME_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 4000
MAX_NOTES_LENGTH = 4000
MAX_REASON_LENGTH = 4000
MAX_TITLE_LENGTH = 255
MAX_REQUEST_ID_LENGTH = 64
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8
MAX_IDEMPOTENCY_OPERATION_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_ID_LENGTH = 128

HASH_REGEX = r"^[0-9a-f]{64}$"
CODE_REGEX = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)

DIMENSION_MAX_DIGITS = 12
DIMENSION_DECIMAL_PLACES = 2
CAPACITY_MAX_DIGITS = 12
CAPACITY_DECIMAL_PLACES = 3

MACHINE_PERMISSIONS = {
    "view": "machines.view_machine",
    "manage": "machines.manage_machine",
    "log_downtime": "machines.log_downtime",
}

OPERATION_MACHINE_CREATE = "machines.machine.create"
OPERATION_MACHINE_UPDATE = "machines.machine.update"
OPERATION_CAPABILITY_CREATE = "machines.capability.create"
OPERATION_COMPATIBILITY_CREATE = "machines.compatibility.create"
OPERATION_OPERATOR_ASSIGN = "machines.operator.assign"
OPERATION_OPERATOR_DEACTIVATE = "machines.operator.deactivate"
OPERATION_MAINTENANCE_CREATE = "machines.maintenance.create"
OPERATION_MAINTENANCE_START = "machines.maintenance.start"
OPERATION_MAINTENANCE_COMPLETE = "machines.maintenance.complete"
OPERATION_DOWNTIME_START = "machines.downtime.start"
OPERATION_DOWNTIME_END = "machines.downtime.end"


class MachineStatus(models.TextChoices):
    READY = "ready", _("Ready")
    BROKEN = "broken", _("Broken")
    REPAIR = "repair", _("Repair")


class MaintenanceType(models.TextChoices):
    PREVENTIVE = "preventive", _("Preventive")
    CORRECTIVE = "corrective", _("Corrective")


class MaintenanceStatus(models.TextChoices):
    SCHEDULED = "scheduled", _("Scheduled")
    IN_PROGRESS = "in_progress", _("In progress")
    COMPLETED = "completed", _("Completed")
    CANCELLED = "cancelled", _("Cancelled")


class DowntimeType(models.TextChoices):
    BREAKDOWN = "breakdown", _("Breakdown")
    MAINTENANCE = "maintenance", _("Maintenance")
    OTHER = "other", _("Other")
