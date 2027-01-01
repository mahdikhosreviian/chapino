"""Constants for the Sprint 6 Production domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

MAX_CODE_LENGTH = 64
MAX_NAME_LENGTH = 200
MAX_TITLE_LENGTH = 255
MAX_DESCRIPTION_LENGTH = 4000
MAX_NOTES_LENGTH = 4000
MAX_REASON_LENGTH = 4000
MAX_SUPPLIER_NAME_LENGTH = 255
MAX_EXTERNAL_REFERENCE_LENGTH = 255
MAX_REQUEST_ID_LENGTH = 64
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8
MAX_IDEMPOTENCY_OPERATION_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_ID_LENGTH = 128
MAX_JOB_NUMBER_LENGTH = 64
MAX_JSON_BYTES = 32_768
MAX_CHECKLIST_ITEMS = 200

HASH_REGEX = r"^[0-9a-f]{64}$"
STAGE_CODE_REGEX = r"^[a-z0-9][a-z0-9_]{0,63}$"
JOB_NUMBER_PREFIX = "PRD-"
JOB_NUMBER_REGEX = r"^PRD-[0-9A-F]{32}$"
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)
ISSUE_TYPE_REGEX = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"

QUANTITY_MAX_DIGITS = 18
QUANTITY_DECIMAL_PLACES = 3

PRODUCTION_PERMISSIONS = {
    "view": "production.view_productionjob",
    "manage_job": "production.manage_productionjob",
    "execute": "production.execute_production",
    "record_usage": "production.record_materialusage",
    "manage_qc": "production.manage_qualitycheck",
    "manage_outsourcing": "production.manage_outsourcing",
    "manage_template": "production.manage_stagetemplate",
    "record_cost": "production.record_cost",
}

OPERATION_TEMPLATE_CREATE = "production.stage_template.create"
OPERATION_TEMPLATE_UPDATE = "production.stage_template.update"
OPERATION_JOB_CREATE = "production.job.create"
OPERATION_JOB_START = "production.job.start"
OPERATION_JOB_PAUSE = "production.job.pause"
OPERATION_JOB_RESUME = "production.job.resume"
OPERATION_JOB_COMPLETE = "production.job.complete"
OPERATION_JOB_COST = "production.job.record_cost"
OPERATION_ASSIGN_MACHINE = "production.stage.assign_machine"
OPERATION_ASSIGN_OPERATOR = "production.stage.assign_operator"
OPERATION_STAGE_START = "production.stage.start"
OPERATION_STAGE_PAUSE = "production.stage.pause"
OPERATION_STAGE_RESUME = "production.stage.resume"
OPERATION_STAGE_COMPLETE = "production.stage.complete"
OPERATION_USAGE_RECORD = "production.material_usage.record"
OPERATION_WASTE_RECORD = "production.waste.record"
OPERATION_ISSUE_CREATE = "production.issue.create"
OPERATION_ISSUE_RESOLVE = "production.issue.resolve"
OPERATION_QC_CREATE = "production.quality_check.create"
OPERATION_QC_DECIDE = "production.quality_check.decide"
OPERATION_OUTSOURCING_CREATE = "production.outsourcing.create"
OPERATION_OUTSOURCING_START = "production.outsourcing.start"
OPERATION_OUTSOURCING_COMPLETE = "production.outsourcing.complete"
OPERATION_OUTSOURCING_CANCEL = "production.outsourcing.cancel"


class JobStatus(models.TextChoices):
    PLANNED = "planned", _("Planned")
    IN_PROGRESS = "in_progress", _("In progress")
    PAUSED = "paused", _("Paused")
    COMPLETED = "completed", _("Completed")


class StageStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    IN_PROGRESS = "in_progress", _("In progress")
    PAUSED = "paused", _("Paused")
    COMPLETED = "completed", _("Completed")


class IssueStatus(models.TextChoices):
    OPEN = "open", _("Open")
    RESOLVED = "resolved", _("Resolved")


class QualityCheckStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    PASSED = "passed", _("Passed")
    FAILED = "failed", _("Failed")


class OutsourcingStatus(models.TextChoices):
    PLANNED = "planned", _("Planned")
    IN_PROGRESS = "in_progress", _("In progress")
    COMPLETED = "completed", _("Completed")
    CANCELLED = "cancelled", _("Cancelled")
