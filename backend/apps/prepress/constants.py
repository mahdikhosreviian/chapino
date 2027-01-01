"""Constants for the Sprint 5 Prepress domain."""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

MAX_REQUEST_ID_LENGTH = 64
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MIN_IDEMPOTENCY_KEY_LENGTH = 8
MAX_IDEMPOTENCY_OPERATION_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH = 100
MAX_IDEMPOTENCY_RESULT_ID_LENGTH = 128
MAX_PROFILE_NAME_LENGTH = 150
MAX_DESCRIPTION_LENGTH = 4000
MAX_CODE_LENGTH = 64
MAX_LABEL_LENGTH = 255
MAX_TITLE_LENGTH = 255
MAX_SUMMARY_LENGTH = 2000
MAX_REASON_LENGTH = 2000
MAX_APPROVAL_TEXT_LENGTH = 4000
MAX_SYSTEM_ACTOR_LENGTH = 100
MAX_CHECKS_BYTES = 65_536
MAX_CHECK_ENTRIES = 100
MAX_CONFIG_BYTES = 8_192

HASH_REGEX = r"^[0-9a-f]{64}$"
IDEMPOTENCY_KEY_REGEX = (
    rf"^[A-Za-z0-9._:-]{{{MIN_IDEMPOTENCY_KEY_LENGTH},"
    rf"{MAX_IDEMPOTENCY_KEY_LENGTH}}}$"
)
CODE_REGEX = r"^[a-z0-9][a-z0-9_]{0,63}$"

# Orders in these states cannot receive new approvals or revisions.
APPROVAL_FORBIDDEN_ORDER_STATUSES = frozenset(
    {
        "cancelled",
        "rejected",
        "completed",
        "refunded",
        "cancellation_requested",
        "refund_pending",
    }
)

PREPRESS_PERMISSIONS = {
    "view_inspection": "prepress.view_prepressinspection",
    "inspect": "prepress.inspect_file",
    "manage_issue": "prepress.manage_prepressissue",
    "request_revision": "prepress.request_file_revision",
    "view_profile": "prepress.view_prepressprofile",
    "manage_profile": "prepress.manage_prepressprofile",
}

OPERATION_INSPECTION_CREATE = "prepress.inspection.create"
OPERATION_ISSUE_CREATE = "prepress.issue.create"
OPERATION_ISSUE_RESOLVE = "prepress.issue.resolve"
OPERATION_REVISION_REQUEST = "prepress.revision.request"
OPERATION_APPROVAL_CREATE = "prepress.approval.create"
OPERATION_PROFILE_CREATE = "prepress.profile.create"
OPERATION_PROFILE_UPDATE = "prepress.profile.update"


class IssueSeverity(models.TextChoices):
    INFO = "info", _("Info")
    WARNING = "warning", _("Warning")
    BLOCKING = "blocking", _("Blocking")


class InspectionSource(models.TextChoices):
    AUTOMATIC = "automatic", _("Automatic")
    MANUAL = "manual", _("Manual")


class InspectionStatus(models.TextChoices):
    PASSED = "passed", _("Passed")
    ISSUES_FOUND = "issues_found", _("Issues found")
    REQUIRES_REVISION = "requires_revision", _("Requires revision")


class IssueStatus(models.TextChoices):
    OPEN = "open", _("Open")
    RESOLVED = "resolved", _("Resolved")
    WAIVED = "waived", _("Waived")


class ApprovalStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    REVOKED = "revoked", _("Revoked")


class ApprovalEventType(models.TextChoices):
    APPROVED = "approved", _("Approved")
    REVOKED = "revoked", _("Revoked")


class CheckType(models.TextChoices):
    INTEGRITY = "integrity", _("Integrity")
    CHECKSUM = "checksum", _("Checksum")
    SIZE = "size", _("Size")
    FORMAT = "format", _("Format")
    METADATA = "metadata", _("Metadata")
    DIMENSIONS = "dimensions", _("Dimensions")
    RESOLUTION = "resolution", _("Resolution")
    ASPECT_RATIO = "aspect_ratio", _("Aspect ratio")
    BLEED = "bleed", _("Bleed")
    SAFE_MARGIN = "safe_margin", _("Safe margin")
    EMBEDDED_FONTS = "embedded_fonts", _("Embedded fonts")
    BLANK_PAGES = "blank_pages", _("Blank pages")
    COLOR_PROFILE = "color_profile", _("Color profile")
    OUT_OF_BOUNDS = "out_of_bounds", _("Out of bounds")
    IMAGE_QUALITY = "image_quality", _("Image quality")
    ORDER_MATCH = "order_match", _("Order match")
    MANUAL = "manual", _("Manual review")


CHECK_STATUS_PASSED = "passed"
CHECK_STATUS_FAILED = "failed"
CHECK_STATUS_NOT_AVAILABLE = "not_available"
