"""Prepress domain models and database constraints.

PostgreSQL triggers in migration 0002 enforce immutability, append-only history,
one-way status transitions, version-bound approvals and approval revocation on
file version changes.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .constants import (
    CODE_REGEX,
    HASH_REGEX,
    MAX_APPROVAL_TEXT_LENGTH,
    MAX_CODE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_IDEMPOTENCY_KEY_LENGTH,
    MAX_IDEMPOTENCY_OPERATION_LENGTH,
    MAX_IDEMPOTENCY_RESULT_ID_LENGTH,
    MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH,
    MAX_LABEL_LENGTH,
    MAX_PROFILE_NAME_LENGTH,
    MAX_REASON_LENGTH,
    MAX_REQUEST_ID_LENGTH,
    MAX_SUMMARY_LENGTH,
    MAX_SYSTEM_ACTOR_LENGTH,
    MAX_TITLE_LENGTH,
    ApprovalEventType,
    ApprovalStatus,
    CheckType,
    InspectionSource,
    InspectionStatus,
    IssueSeverity,
    IssueStatus,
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


class PrepressProfile(BaseModel):
    name = models.CharField(max_length=MAX_PROFILE_NAME_LENGTH, unique=True)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="prepress_profiles_created",
    )

    class Meta:
        ordering = ["name"]
        permissions = [
            ("manage_prepressprofile", "Can create and update prepress profiles"),
        ]
        constraints = [
            _nonblank_constraint("name", "prepress_profile_name_nonblank"),
        ]


class PrepressChecklist(BaseModel):
    profile = models.ForeignKey(
        PrepressProfile, on_delete=models.PROTECT, related_name="checklist_items"
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    label = models.CharField(max_length=MAX_LABEL_LENGTH)
    check_type = models.CharField(max_length=32, choices=CheckType.choices)
    severity_on_fail = models.CharField(
        max_length=16,
        choices=IssueSeverity.choices,
        default=IssueSeverity.WARNING,
    )
    is_required = models.BooleanField(default=True)
    sequence = models.PositiveIntegerField()
    config = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["profile", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["profile", "code"],
                name="prepress_checklist_profile_code_unique",
            ),
            models.UniqueConstraint(
                fields=["profile", "sequence"],
                name="prepress_checklist_profile_sequence_unique",
            ),
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="prepress_checklist_code_format",
            ),
            _nonblank_constraint("label", "prepress_checklist_label_nonblank"),
            models.CheckConstraint(
                condition=Q(sequence__gte=1),
                name="prepress_checklist_sequence_positive",
            ),
            _enum_constraint(
                "check_type", CheckType.choices, "prepress_checklist_type_valid"
            ),
            _enum_constraint(
                "severity_on_fail",
                IssueSeverity.choices,
                "prepress_checklist_severity_valid",
            ),
        ]


class PrepressInspection(BaseModel):
    order = models.ForeignKey(
        "orders.Order", on_delete=models.PROTECT, related_name="prepress_inspections"
    )
    file_version = models.ForeignKey(
        "files.FileVersion",
        on_delete=models.PROTECT,
        related_name="prepress_inspections",
    )
    profile = models.ForeignKey(
        PrepressProfile,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="inspections",
    )
    source = models.CharField(max_length=16, choices=InspectionSource.choices)
    status = models.CharField(max_length=32, choices=InspectionStatus.choices)
    inspector = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="prepress_inspections",
    )
    summary = models.TextField(blank=True, default="")
    checks = models.JSONField(default=list, blank=True)
    request_id = models.CharField(
        max_length=MAX_REQUEST_ID_LENGTH, blank=True, default=""
    )

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            (
                "inspect_file",
                "Can create manual prepress inspections and issues",
            ),
            (
                "request_file_revision",
                "Can request a revised file version",
            ),
        ]
        indexes = [
            models.Index(
                fields=["order", "created_at"],
                name="prepress_inspect_order_idx",
            ),
            models.Index(
                fields=["file_version", "created_at"],
                name="prepress_inspect_version_idx",
            ),
        ]
        constraints = [
            _enum_constraint(
                "source", InspectionSource.choices, "prepress_inspection_source_valid"
            ),
            _enum_constraint(
                "status", InspectionStatus.choices, "prepress_inspection_status_valid"
            ),
        ]


class PrepressIssue(BaseModel):
    inspection = models.ForeignKey(
        PrepressInspection, on_delete=models.PROTECT, related_name="issues"
    )
    file_version = models.ForeignKey(
        "files.FileVersion",
        on_delete=models.PROTECT,
        related_name="prepress_issues",
    )
    code = models.CharField(max_length=MAX_CODE_LENGTH)
    severity = models.CharField(max_length=16, choices=IssueSeverity.choices)
    title = models.CharField(max_length=MAX_TITLE_LENGTH)
    description = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=IssueStatus.choices,
        default=IssueStatus.OPEN,
        db_index=True,
    )
    resolution_note = models.TextField(blank=True, default="")
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="prepress_issues_resolved",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        permissions = [
            (
                "manage_prepressissue",
                "Can resolve or waive prepress issues",
            ),
        ]
        indexes = [
            models.Index(
                fields=["file_version", "status", "severity"],
                name="prepress_issue_version_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(code__regex=CODE_REGEX),
                name="prepress_issue_code_format",
            ),
            _nonblank_constraint("title", "prepress_issue_title_nonblank"),
            _enum_constraint(
                "severity", IssueSeverity.choices, "prepress_issue_severity_valid"
            ),
            _enum_constraint(
                "status", IssueStatus.choices, "prepress_issue_status_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=IssueStatus.OPEN,
                        resolved_by__isnull=True,
                        resolved_at__isnull=True,
                        resolution_note="",
                    )
                    | Q(
                        status__in=[
                            IssueStatus.RESOLVED,
                            IssueStatus.WAIVED,
                        ],
                        resolved_by__isnull=False,
                        resolved_at__isnull=False,
                    )
                    & ~Q(resolution_note="")
                ),
                name="prepress_issue_resolution_metadata",
            ),
        ]


class FileApproval(BaseModel):
    order = models.ForeignKey(
        "orders.Order", on_delete=models.PROTECT, related_name="file_approvals"
    )
    design_file = models.ForeignKey(
        "files.DesignFile",
        on_delete=models.PROTECT,
        related_name="approvals",
    )
    file_version = models.ForeignKey(
        "files.FileVersion",
        on_delete=models.PROTECT,
        related_name="approvals",
    )
    approving_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="file_approvals_given",
    )
    approval_text = models.TextField(max_length=MAX_APPROVAL_TEXT_LENGTH)
    approved_at = models.DateTimeField()
    status = models.CharField(
        max_length=16,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.ACTIVE,
        db_index=True,
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="file_approvals_revoked",
    )
    revocation_reason = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-approved_at"]
        indexes = [
            models.Index(
                fields=["order", "status"], name="prepress_approval_order_idx"
            ),
            models.Index(
                fields=["file_version", "status"],
                name="prepress_approval_version_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["file_version"],
                condition=Q(status=ApprovalStatus.ACTIVE),
                name="prepress_one_active_approval_per_version",
            ),
            _nonblank_constraint("approval_text", "prepress_approval_text_nonblank"),
            _enum_constraint(
                "status", ApprovalStatus.choices, "prepress_approval_status_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status=ApprovalStatus.ACTIVE,
                        revoked_at__isnull=True,
                        revoked_by__isnull=True,
                        revocation_reason="",
                    )
                    | Q(
                        status=ApprovalStatus.REVOKED,
                        revoked_at__isnull=False,
                    )
                    & ~Q(revocation_reason="")
                ),
                name="prepress_approval_revocation_metadata",
            ),
        ]


class ApprovalEvent(BaseModel):
    order = models.ForeignKey(
        "orders.Order", on_delete=models.PROTECT, related_name="approval_events"
    )
    file_approval = models.ForeignKey(
        FileApproval, on_delete=models.PROTECT, related_name="events"
    )
    design_file = models.ForeignKey(
        "files.DesignFile",
        on_delete=models.PROTECT,
        related_name="approval_events",
    )
    file_version = models.ForeignKey(
        "files.FileVersion",
        on_delete=models.PROTECT,
        related_name="approval_events",
    )
    event_type = models.CharField(max_length=16, choices=ApprovalEventType.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="approval_events",
    )
    system_actor = models.CharField(
        max_length=MAX_SYSTEM_ACTOR_LENGTH, blank=True, default=""
    )
    reason = models.TextField(blank=True, default="")
    occurred_at = models.DateTimeField()

    class Meta:
        ordering = ["occurred_at", "created_at"]
        indexes = [
            models.Index(
                fields=["file_approval", "occurred_at"],
                name="prepress_event_approval_idx",
            ),
            models.Index(
                fields=["order", "occurred_at"],
                name="prepress_event_order_idx",
            ),
        ]
        constraints = [
            _enum_constraint(
                "event_type",
                ApprovalEventType.choices,
                "prepress_event_type_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(actor__isnull=False, system_actor="")
                    | Q(actor__isnull=True, system_actor__regex=r"\S")
                ),
                name="prepress_event_actor_required",
            ),
        ]


class PrepressIdempotencyRecord(BaseModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="prepress_idempotency_records",
    )
    actor_scope = models.CharField(max_length=100)
    operation = models.CharField(max_length=MAX_IDEMPOTENCY_OPERATION_LENGTH)
    idempotency_key = models.CharField(max_length=MAX_IDEMPOTENCY_KEY_LENGTH)
    request_hash = models.CharField(max_length=64)
    result_type = models.CharField(
        max_length=MAX_IDEMPOTENCY_RESULT_TYPE_LENGTH
    )
    result_id = models.CharField(max_length=MAX_IDEMPOTENCY_RESULT_ID_LENGTH)
    response_hash = models.CharField(max_length=64)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor_scope", "operation", "idempotency_key"],
                name="prepress_idempotency_unique",
            ),
            models.CheckConstraint(
                condition=Q(request_hash__regex=HASH_REGEX),
                name="prepress_idempotency_request_hash_format",
            ),
            models.CheckConstraint(
                condition=Q(response_hash__regex=HASH_REGEX),
                name="prepress_idempotency_response_hash_format",
            ),
        ]
