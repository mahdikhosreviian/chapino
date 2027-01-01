"""Read-side query helpers for the Prepress domain."""

from __future__ import annotations

from django.db.models import Prefetch

from .models import (
    ApprovalEvent,
    FileApproval,
    PrepressChecklist,
    PrepressInspection,
    PrepressIssue,
    PrepressProfile,
)


def _inspection_queryset():
    issues = PrepressIssue.objects.select_related("resolved_by").order_by(
        "created_at"
    )
    return PrepressInspection.objects.select_related(
        "order",
        "file_version__design_file",
        "profile",
        "inspector",
    ).prefetch_related(Prefetch("issues", queryset=issues))


def customer_inspection_queryset(user):
    return _inspection_queryset().filter(order__customer__user=user)


def staff_inspection_queryset():
    return _inspection_queryset()


def customer_approval_queryset(user):
    events = ApprovalEvent.objects.select_related("actor").order_by(
        "occurred_at", "created_at"
    )
    return (
        FileApproval.objects.select_related(
            "order",
            "design_file",
            "file_version",
            "approving_user",
            "revoked_by",
        )
        .prefetch_related(Prefetch("events", queryset=events))
        .filter(order__customer__user=user)
    )


def staff_approval_queryset():
    events = ApprovalEvent.objects.select_related("actor").order_by(
        "occurred_at", "created_at"
    )
    return FileApproval.objects.select_related(
        "order",
        "design_file",
        "file_version",
        "approving_user",
        "revoked_by",
    ).prefetch_related(Prefetch("events", queryset=events))


def profile_queryset():
    return PrepressProfile.objects.prefetch_related(
        Prefetch(
            "checklist_items",
            queryset=PrepressChecklist.objects.order_by("sequence"),
        )
    ).order_by("name")


def issue_queryset():
    return PrepressIssue.objects.select_related(
        "inspection", "file_version", "resolved_by"
    )
