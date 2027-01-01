"""Prepress domain service tests on PostgreSQL.

Covers permissions, profile/checklist validation, automatic and manual
inspections, issue lifecycle, revision requests, version-bound customer
approvals, approval revocation, production readiness and idempotency.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.db import transaction

from apps.audit.models import AuditLog
from apps.files.storage import remove_storage_key, save_bytes
from apps.orders.models import Order, OrderStatusHistory
from apps.prepress import services as prepress_services
from apps.prepress.constants import (
    ApprovalEventType,
    ApprovalStatus,
    CheckType,
    InspectionSource,
    InspectionStatus,
    IssueSeverity,
    IssueStatus,
)
from apps.prepress.errors import (
    ApprovalAlreadyActive,
    ApprovalBlockedByInspection,
    ApprovalVersionNotCurrent,
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidPrepressInput,
    PrepressConflict,
    PrepressNotFound,
    PrepressPermissionDenied,
    ProcessingNotReady,
    ProductionNotReady,
)
from apps.prepress.models import (
    ApprovalEvent,
    FileApproval,
    PrepressChecklist,
    PrepressInspection,
    PrepressIssue,
    PrepressProfile,
)
from tests.catalog_helpers import unique_suffix
from tests.files_helpers import (
    make_customer,
    make_files_staff,
    make_prepress_staff,
    make_raw_order,
    pdf_bytes,
    png_bytes,
    tiff_bytes,
    upload_file,
    upload_new_version,
)

pytestmark = pytest.mark.django_db

ALL_PREPRESS_PERMS = (
    "view_prepressinspection",
    "inspect_file",
    "manage_prepressissue",
    "request_file_revision",
    "view_prepressprofile",
    "manage_prepressprofile",
)


def _key(prefix: str = "prepress") -> str:
    return f"{prefix}-{unique_suffix()}"


def _staff(*perms: str):
    return make_prepress_staff(*(perms or ALL_PREPRESS_PERMS))


def _create_profile(actor, *, items=None, key=None, **kwargs):
    return prepress_services.create_prepress_profile(
        actor=actor,
        name=kwargs.pop("name", f"Profile {unique_suffix()}"),
        checklist_items=items or [],
        idempotency_key=key or _key("profile"),
        **kwargs,
    )


def _set_order_status(order, status: str):
    actor = make_files_staff()
    with transaction.atomic():
        current = Order.objects.select_for_update().get(pk=order.pk)
        latest_sequence = (
            OrderStatusHistory.objects.filter(order=current)
            .order_by("-sequence")
            .values_list("sequence", flat=True)
            .first()
        )
        OrderStatusHistory.objects.create(
            order=current,
            sequence=latest_sequence + 1,
            from_status=current.status,
            to_status=status,
            actor=actor,
            reason="Synthetic status change for prepress test",
        )
        Order.objects.filter(pk=current.pk).update(status=status)
    order.refresh_from_db()
    return order


def _manual_inspection(
    actor,
    order,
    version,
    *,
    status=InspectionStatus.ISSUES_FOUND,
    summary="Manual inspection summary",
    checks=None,
    profile_id=None,
    key=None,
    request_id="",
):
    return prepress_services.create_manual_inspection(
        actor=actor,
        order_id=order.id,
        version_id=getattr(version, "id", version),
        status=status,
        summary=summary,
        checks=checks if checks is not None else [],
        profile_id=profile_id,
        idempotency_key=key or _key("inspect"),
        request_id=request_id,
    )


def _approve(customer, order, version, *, key=None, text="Customer approval", actor=None):
    return prepress_services.approve_file_version(
        actor=actor or customer.user,
        customer=customer,
        order_id=order.id,
        version_id=version.id,
        approval_text=text,
        idempotency_key=key or _key("approve"),
    )


def test_prepress_service_permissions_and_actor_guards():
    customer = make_customer()
    no_perm = make_prepress_staff()
    inactive = make_prepress_staff(*ALL_PREPRESS_PERMS, is_active=False)
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=False, inspect=False)
    other_customer = make_customer()

    # Customers and staff without exact permissions are rejected everywhere.
    for actor in (customer.user, no_perm, inactive):
        with pytest.raises(PrepressPermissionDenied):
            prepress_services.create_prepress_profile(
                actor=actor,
                name="Denied profile",
                checklist_items=[],
                idempotency_key=_key("denied"),
            )
        with pytest.raises(PrepressPermissionDenied):
            prepress_services.update_prepress_profile(
                actor=actor,
                profile_id=uuid4(),
                updates={"name": "x"},
                idempotency_key=_key("denied"),
            )
        with pytest.raises(PrepressPermissionDenied):
            prepress_services.create_manual_inspection(
                actor=actor,
                order_id=order.id,
                version_id=version.id,
                status=InspectionStatus.ISSUES_FOUND,
                summary="Denied",
                idempotency_key=_key("denied"),
            )
        with pytest.raises(PrepressPermissionDenied):
            prepress_services.create_prepress_issue(
                actor=actor,
                inspection_id=uuid4(),
                code="denied_issue",
                severity=IssueSeverity.WARNING,
                title="Denied",
                idempotency_key=_key("denied"),
            )
        with pytest.raises(PrepressPermissionDenied):
            prepress_services.resolve_prepress_issue(
                actor=actor,
                issue_id=uuid4(),
                status=IssueStatus.RESOLVED,
                resolution_note="Denied",
                idempotency_key=_key("denied"),
            )
        with pytest.raises(PrepressPermissionDenied):
            prepress_services.request_file_revision(
                actor=actor,
                order_id=order.id,
                version_id=version.id,
                reason="Denied",
                idempotency_key=_key("denied"),
            )
        with pytest.raises(PrepressPermissionDenied):
            prepress_services.production_readiness_for_staff(
                actor=actor, order_id=order.id
            )

    # Approval requires the owning customer profile matched to the actor.
    with pytest.raises(PrepressPermissionDenied):
        prepress_services.approve_file_version(
            actor=customer.user,
            customer=None,
            order_id=order.id,
            version_id=version.id,
            approval_text="x",
            idempotency_key=_key("denied"),
        )
    with pytest.raises(PrepressPermissionDenied):
        prepress_services.approve_file_version(
            actor=customer.user,
            customer=other_customer,
            order_id=order.id,
            version_id=version.id,
            approval_text="x",
            idempotency_key=_key("denied"),
        )
    with pytest.raises(PrepressPermissionDenied):
        prepress_services.approve_file_version(
            actor=no_perm,
            customer=customer,
            order_id=order.id,
            version_id=version.id,
            approval_text="x",
            idempotency_key=_key("denied"),
        )
    with pytest.raises(PrepressPermissionDenied):
        prepress_services.create_prepress_profile(
            actor=None,
            name="No actor",
            checklist_items=[],
            idempotency_key=_key("denied"),
        )


def test_profile_create_update_validation_idempotency_and_audit():
    actor = _staff("manage_prepressprofile", "view_prepressprofile")
    items = [
        {
            "code": "second_check",
            "label": "Second",
            "check_type": CheckType.BLEED,
            "severity_on_fail": IssueSeverity.BLOCKING,
            "is_required": False,
            "sequence": 20,
            "config": {"limit": 3, "enabled": True, "note": "synthetic"},
        },
        {
            "code": "first_check",
            "label": "First",
            "check_type": CheckType.INTEGRITY,
            "sequence": 10,
        },
    ]
    name = f"Profile {unique_suffix()}"
    key = _key("profile-create")
    profile = prepress_services.create_prepress_profile(
        actor=actor,
        name=name,
        description="Synthetic checklist",
        checklist_items=items,
        idempotency_key=key,
        request_id="req-profile-1",
    )
    assert profile.name == name
    assert profile.is_active is True
    assert profile.created_by_id == actor.id
    checklist = list(profile.checklist_items.all())
    assert [item.code for item in checklist] == ["first_check", "second_check"]
    assert checklist[1].config == {
        "limit": 3,
        "enabled": True,
        "note": "synthetic",
    }
    assert checklist[1].severity_on_fail == IssueSeverity.BLOCKING
    assert checklist[1].is_required is False
    assert PrepressChecklist.objects.filter(profile=profile).count() == 2
    audit = AuditLog.objects.get(
        action="prepress.profile.created", entity_id=str(profile.id)
    )
    assert audit.actor_id == actor.id
    assert audit.request_id == "req-profile-1"
    assert audit.after_state["checklist_count"] == 2

    # Idempotent replay and payload conflict.
    replay = prepress_services.create_prepress_profile(
        actor=actor,
        name=name,
        description="Synthetic checklist",
        checklist_items=items,
        idempotency_key=key,
        request_id="req-profile-1",
    )
    assert replay.id == profile.id
    assert PrepressProfile.objects.filter(name=name).count() == 1
    with pytest.raises(IdempotencyConflict):
        prepress_services.create_prepress_profile(
            actor=actor,
            name=name,
            description="Different",
            checklist_items=items,
            idempotency_key=key,
        )

    # Duplicate name is a conflict.
    with pytest.raises(PrepressConflict):
        _create_profile(actor, name=name)

    # Input validation.
    with pytest.raises(InvalidIdempotencyKey):
        prepress_services.create_prepress_profile(
            actor=actor, name=f"P {unique_suffix()}", idempotency_key="short"
        )
    with pytest.raises(InvalidPrepressInput):
        prepress_services.create_prepress_profile(
            actor=actor,
            name=f"P {unique_suffix()}",
            idempotency_key=_key(),
            request_id="x" * 65,
        )
    with pytest.raises(InvalidPrepressInput):
        prepress_services.create_prepress_profile(
            actor=actor,
            name="   ",
            idempotency_key=_key(),
        )
    with pytest.raises(InvalidPrepressInput):
        prepress_services.create_prepress_profile(
            actor=actor,
            name=f"P {unique_suffix()}",
            description=123,
            idempotency_key=_key(),
        )

    base_item = {
        "code": "check_one",
        "label": "Check one",
        "check_type": CheckType.INTEGRITY,
        "sequence": 1,
    }
    invalid_item_sets = [
        "not-a-list",
        ["not-a-dict"],
        [{**base_item, "unknown": 1}],
        [{**base_item, "code": "Bad-Code"}],
        [{**base_item, "label": ""}],
        [{**base_item, "check_type": "nope"}],
        [{**base_item, "severity_on_fail": "nope"}],
        [{**base_item, "is_required": "yes"}],
        [{**base_item, "sequence": 0}],
        [{**base_item, "sequence": True}],
        [{**base_item, "config": {"ratio": 1.5}}],
        [{**base_item, "config": "not-a-dict"}],
        [base_item, {**base_item, "sequence": 2}],
        [base_item, {**base_item, "code": "check_two"}],
        [
            {
                "code": f"check_{index}",
                "label": "x",
                "check_type": CheckType.INTEGRITY,
                "sequence": index,
            }
            for index in range(1, 102)
        ],
    ]
    for bad_items in invalid_item_sets:
        with pytest.raises(InvalidPrepressInput):
            prepress_services.create_prepress_profile(
                actor=actor,
                name=f"Bad {unique_suffix()}",
                checklist_items=bad_items,
                idempotency_key=_key("bad"),
            )

    # Update profile, idempotency and validation.
    update_key = _key("profile-update")
    updated = prepress_services.update_prepress_profile(
        actor=actor,
        profile_id=profile.id,
        updates={
            "name": f"Renamed {unique_suffix()}",
            "description": "Updated",
            "is_active": False,
        },
        idempotency_key=update_key,
        request_id="req-profile-update",
    )
    assert updated.is_active is False
    assert updated.description == "Updated"
    audit_update = AuditLog.objects.get(
        action="prepress.profile.updated", entity_id=str(profile.id)
    )
    assert audit_update.before_state["is_active"] is True
    assert audit_update.after_state["is_active"] is False

    replay_update = prepress_services.update_prepress_profile(
        actor=actor,
        profile_id=profile.id,
        updates={
            "name": updated.name,
            "description": "Updated",
            "is_active": False,
        },
        idempotency_key=update_key,
        request_id="req-profile-update",
    )
    assert replay_update.id == profile.id
    with pytest.raises(IdempotencyConflict):
        prepress_services.update_prepress_profile(
            actor=actor,
            profile_id=profile.id,
            updates={"is_active": True},
            idempotency_key=update_key,
        )

    second = _create_profile(actor)
    with pytest.raises(PrepressConflict):
        prepress_services.update_prepress_profile(
            actor=actor,
            profile_id=profile.id,
            updates={"name": second.name},
            idempotency_key=_key(),
        )
    with pytest.raises(InvalidPrepressInput):
        prepress_services.update_prepress_profile(
            actor=actor,
            profile_id=profile.id,
            updates={},
            idempotency_key=_key(),
        )
    with pytest.raises(InvalidPrepressInput):
        prepress_services.update_prepress_profile(
            actor=actor,
            profile_id=profile.id,
            updates={"unknown": 1},
            idempotency_key=_key(),
        )
    with pytest.raises(InvalidPrepressInput):
        prepress_services.update_prepress_profile(
            actor=actor,
            profile_id=profile.id,
            updates={"is_active": "no"},
            idempotency_key=_key(),
        )
    with pytest.raises(PrepressNotFound):
        prepress_services.update_prepress_profile(
            actor=actor,
            profile_id=uuid4(),
            updates={"is_active": True},
            idempotency_key=_key(),
        )


def test_automatic_inspection_passed_missing_corrupt_format_and_metadata(
    settings,
):
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=True, inspect=False)
    inspection = prepress_services.run_automatic_inspection(
        version.id, request_id="req-auto-1"
    )
    assert inspection.status == InspectionStatus.PASSED
    assert inspection.source == InspectionSource.AUTOMATIC
    assert inspection.profile_id is None
    assert inspection.inspector_id is None
    assert inspection.file_version_id == version.id
    assert inspection.order_id == order.id
    assert inspection.summary == "Automatic baseline inspection passed."
    by_code = {check["code"]: check for check in inspection.checks}
    for code in ("integrity", "checksum", "size", "format", "metadata"):
        assert by_code[code]["status"] == "passed", code
    assert by_code["malware_scan"]["status"] == "not_available"
    for code in (
        "bleed",
        "safe_margin",
        "embedded_fonts",
        "color_profile",
        "out_of_bounds",
        "image_quality",
        "blank_pages",
        "order_match",
    ):
        assert by_code[code]["status"] == "not_available", code
    assert not PrepressIssue.objects.filter(inspection=inspection).exists()
    audit = AuditLog.objects.get(
        action="prepress.inspection.automatic_completed",
        entity_id=str(inspection.id),
    )
    assert audit.actor_id is None
    assert audit.system_actor == "system:prepress_auto"
    assert audit.request_id == "req-auto-1"
    assert audit.after_state["malware_scan"] == "not_performed"

    # Idempotent automatic inspection per file version.
    again = prepress_services.run_automatic_inspection(version.id)
    assert again.id == inspection.id
    assert (
        PrepressInspection.objects.filter(
            file_version=version, source=InspectionSource.AUTOMATIC
        ).count()
        == 1
    )
    with pytest.raises(PrepressNotFound):
        prepress_services.run_automatic_inspection(uuid4())

    # Missing stored bytes -> blocking file_missing issue.
    order_missing = make_raw_order(customer=customer)
    _s2, missing_version = upload_file(
        order_missing, process=True, inspect=False
    )
    remove_storage_key(missing_version.storage_key)
    missing_inspection = prepress_services.run_automatic_inspection(
        missing_version.id
    )
    assert missing_inspection.status == InspectionStatus.ISSUES_FOUND
    missing_issue = PrepressIssue.objects.get(inspection=missing_inspection)
    assert missing_issue.code == "file_missing"
    assert missing_issue.severity == IssueSeverity.BLOCKING
    assert missing_issue.status == IssueStatus.OPEN
    missing_checks = {
        check["code"]: check for check in missing_inspection.checks
    }
    assert missing_checks["integrity"]["status"] == "failed"
    assert "checksum" not in missing_checks
    assert missing_checks["malware_scan"]["status"] == "not_available"

    # Corrupted stored bytes with same length -> checksum_mismatch issue.
    order_corrupt = make_raw_order(customer=customer)
    data = png_bytes(640, 480)
    _s3, corrupt_version = upload_file(
        order_corrupt, data=data, process=True, inspect=False
    )
    save_bytes(corrupt_version.storage_key, data[:-1] + b"\x00")
    corrupt_inspection = prepress_services.run_automatic_inspection(
        corrupt_version.id
    )
    assert corrupt_inspection.status == InspectionStatus.ISSUES_FOUND
    corrupt_issue = PrepressIssue.objects.get(inspection=corrupt_inspection)
    assert corrupt_issue.code == "checksum_mismatch"
    assert corrupt_issue.severity == IssueSeverity.BLOCKING
    corrupt_checks = {
        check["code"]: check for check in corrupt_inspection.checks
    }
    assert corrupt_checks["integrity"]["status"] == "passed"
    assert corrupt_checks["checksum"]["status"] == "failed"
    assert corrupt_checks["size"]["status"] == "passed"
    assert corrupt_checks["format"]["status"] == "passed"

    # TIFF has no basic metadata parser -> honest not_available, still passes.
    order_tiff = make_raw_order(customer=customer)
    _s4, tiff_version = upload_file(
        order_tiff,
        data=tiff_bytes(),
        filename="scan.tiff",
        process=True,
        inspect=False,
    )
    tiff_inspection = prepress_services.run_automatic_inspection(tiff_version.id)
    assert tiff_inspection.status == InspectionStatus.PASSED
    tiff_checks = {check["code"]: check for check in tiff_inspection.checks}
    assert tiff_checks["metadata"]["status"] == "not_available"
    assert not PrepressIssue.objects.filter(inspection=tiff_inspection).exists()

    # PDF metadata parser extracts page count.
    order_pdf = make_raw_order(customer=customer)
    _s5, pdf_version = upload_file(
        order_pdf,
        data=pdf_bytes(pages=3),
        filename="book.pdf",
        process=True,
        inspect=False,
    )
    pdf_inspection = prepress_services.run_automatic_inspection(pdf_version.id)
    assert pdf_inspection.status == InspectionStatus.PASSED
    pdf_checks = {check["code"]: check for check in pdf_inspection.checks}
    assert pdf_checks["metadata"]["status"] == "passed"

    # Disallowed format in settings fails closed with a blocking issue.
    order_format = make_raw_order(customer=customer)
    _s6, format_version = upload_file(
        order_format, process=True, inspect=False
    )
    settings.FILES_ALLOWED_FORMATS = ["pdf"]
    try:
        format_inspection = prepress_services.run_automatic_inspection(
            format_version.id
        )
    finally:
        settings.FILES_ALLOWED_FORMATS = ["pdf", "png", "jpeg", "tiff"]
    assert format_inspection.status == InspectionStatus.ISSUES_FOUND
    format_issue = PrepressIssue.objects.get(inspection=format_inspection)
    assert format_issue.code == "format_mismatch"
    format_checks = {
        check["code"]: check for check in format_inspection.checks
    }
    assert format_checks["format"]["status"] == "failed"


def test_manual_inspection_rules_profiles_and_validation():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=True, inspect=False)
    inspector = _staff("inspect_file", "view_prepressinspection")
    manager = _staff("manage_prepressprofile", "view_prepressprofile")

    key = _key("manual")
    passed = prepress_services.create_manual_inspection(
        actor=inspector,
        order_id=order.id,
        version_id=version.id,
        status=InspectionStatus.PASSED,
        summary="Manual review passed",
        checks=[
            {
                "code": "manual_review",
                "label": "Manual review",
                "status": "passed",
                "detail": "Checked by hand",
            }
        ],
        idempotency_key=key,
        request_id="req-manual-1",
    )
    assert passed.status == InspectionStatus.PASSED
    assert passed.source == InspectionSource.MANUAL
    assert passed.inspector_id == inspector.id
    assert passed.profile_id is None
    assert passed.checks[0]["code"] == "manual_review"
    audit = AuditLog.objects.get(
        action="prepress.inspection.manual_created", entity_id=str(passed.id)
    )
    assert audit.actor_id == inspector.id
    assert audit.request_id == "req-manual-1"
    assert audit.after_state["check_count"] == 1

    replay = prepress_services.create_manual_inspection(
        actor=inspector,
        order_id=order.id,
        version_id=version.id,
        status=InspectionStatus.PASSED,
        summary="Manual review passed",
        checks=[
            {
                "code": "manual_review",
                "label": "Manual review",
                "status": "passed",
                "detail": "Checked by hand",
            }
        ],
        idempotency_key=key,
        request_id="req-manual-1",
    )
    assert replay.id == passed.id
    with pytest.raises(IdempotencyConflict):
        prepress_services.create_manual_inspection(
            actor=inspector,
            order_id=order.id,
            version_id=version.id,
            status=InspectionStatus.PASSED,
            summary="Different summary",
            checks=[],
            idempotency_key=key,
        )

    # Passed inspection cannot carry failed checks.
    with pytest.raises(PrepressConflict):
        _manual_inspection(
            inspector,
            order,
            version,
            status=InspectionStatus.PASSED,
            checks=[
                {
                    "code": "manual_review",
                    "label": "Manual review",
                    "status": "failed",
                }
            ],
        )

    # Only passed / issues_found are valid manual statuses.
    with pytest.raises(InvalidPrepressInput):
        _manual_inspection(
            inspector, order, version, status=InspectionStatus.REQUIRES_REVISION
        )

    # Invalid checks payloads.
    bad_checks = [
        "not-a-list",
        ["not-a-dict"],
        [{"code": "manual_review", "status": "passed", "extra": 1}],
        [{"code": "Bad-Code", "status": "passed"}],
        [{"code": "manual_review", "status": "nope"}],
        [{"code": "manual_review", "status": "passed", "label": "x" * 256}],
        [{"code": "manual_review", "status": "passed", "detail": "x" * 1001}],
        [
            {"code": f"check_{index}", "status": "passed"}
            for index in range(101)
        ],
    ]
    for checks in bad_checks:
        with pytest.raises(InvalidPrepressInput):
            _manual_inspection(inspector, order, version, checks=checks)

    issues_found = _manual_inspection(
        inspector,
        order,
        version,
        status=InspectionStatus.ISSUES_FOUND,
        summary="Manual issues found",
        checks=[
            {
                "code": "manual_review",
                "label": "Manual review",
                "status": "failed",
                "detail": "Needs work",
            }
        ],
    )
    assert issues_found.status == InspectionStatus.ISSUES_FOUND

    # Order/version mismatch and missing resources.
    other_order = make_raw_order(customer=customer)
    with pytest.raises(PrepressNotFound):
        prepress_services.create_manual_inspection(
            actor=inspector,
            order_id=other_order.id,
            version_id=version.id,
            status=InspectionStatus.ISSUES_FOUND,
            summary="Mismatch",
            idempotency_key=_key(),
        )
    with pytest.raises(PrepressNotFound):
        _manual_inspection(inspector, order, uuid4())

    # Non-current version cannot be inspected.
    v2_session, v2 = upload_new_version(
        version.design_file, process=True, inspect=False
    )
    assert v2.version_number == 2
    with pytest.raises(PrepressConflict):
        _manual_inspection(inspector, order, version)

    # Profile evaluation: available passes, optional unavailable ignored.
    profile_ok = _create_profile(
        manager,
        items=[
            {
                "code": "integrity_check",
                "label": "Integrity",
                "check_type": CheckType.INTEGRITY,
                "sequence": 1,
            },
            {
                "code": "bleed_check",
                "label": "Bleed",
                "check_type": CheckType.BLEED,
                "is_required": False,
                "sequence": 2,
            },
        ],
    )
    profile_passed = _manual_inspection(
        inspector,
        order,
        v2,
        status=InspectionStatus.PASSED,
        profile_id=profile_ok.id,
    )
    assert profile_passed.profile_id == profile_ok.id
    by_code = {check["code"]: check for check in profile_passed.checks}
    assert by_code["integrity_check"]["status"] == "passed"
    assert by_code["bleed_check"]["status"] == "not_available"
    assert by_code["bleed_check"]["is_required"] is False
    assert not PrepressIssue.objects.filter(inspection=profile_passed).exists()

    # Required unavailable check fails closed and blocks a passed status.
    profile_required = _create_profile(
        manager,
        items=[
            {
                "code": "fonts_check",
                "label": "Embedded fonts",
                "check_type": CheckType.EMBEDDED_FONTS,
                "is_required": True,
                "sequence": 1,
            }
        ],
    )
    with pytest.raises(PrepressConflict):
        _manual_inspection(
            inspector,
            order,
            v2,
            status=InspectionStatus.PASSED,
            profile_id=profile_required.id,
        )
    profile_issues = _manual_inspection(
        inspector,
        order,
        v2,
        status=InspectionStatus.ISSUES_FOUND,
        profile_id=profile_required.id,
    )
    required_issue = PrepressIssue.objects.get(inspection=profile_issues)
    assert required_issue.code == "fonts_check_unavailable"
    assert required_issue.severity == IssueSeverity.BLOCKING
    assert required_issue.title == "Required check unavailable: Embedded fonts"
    assert any(
        check["code"] == "fonts_check"
        and check["status"] == "not_available"
        for check in profile_issues.checks
    )

    # Failed profile check creates an issue using the item's severity.
    order_corrupt = make_raw_order(customer=customer)
    corrupt_data = png_bytes()
    _s3, corrupt_version = upload_file(
        order_corrupt, data=corrupt_data, process=True, inspect=False
    )
    save_bytes(corrupt_version.storage_key, corrupt_data[:-1] + b"\x00")
    profile_fail = _create_profile(
        manager,
        items=[
            {
                "code": "sum_check",
                "label": "Checksum",
                "check_type": CheckType.CHECKSUM,
                "severity_on_fail": IssueSeverity.WARNING,
                "sequence": 1,
            }
        ],
    )
    with pytest.raises(PrepressConflict):
        _manual_inspection(
            inspector,
            order_corrupt,
            corrupt_version,
            status=InspectionStatus.PASSED,
            profile_id=profile_fail.id,
        )
    fail_inspection = _manual_inspection(
        inspector,
        order_corrupt,
        corrupt_version,
        status=InspectionStatus.ISSUES_FOUND,
        profile_id=profile_fail.id,
    )
    fail_issue = PrepressIssue.objects.get(inspection=fail_inspection)
    assert fail_issue.code == "sum_check"
    assert fail_issue.severity == IssueSeverity.WARNING
    assert fail_issue.title == "Checksum failed"

    # Inactive or unknown profile is rejected.
    prepress_services.update_prepress_profile(
        actor=manager,
        profile_id=profile_ok.id,
        updates={"is_active": False},
        idempotency_key=_key(),
    )
    with pytest.raises(InvalidPrepressInput):
        _manual_inspection(
            inspector,
            order,
            v2,
            profile_id=profile_ok.id,
        )
    with pytest.raises(PrepressNotFound):
        _manual_inspection(inspector, order, v2, profile_id=uuid4())

    # Open blocking issue prevents a passed manual inspection.
    order_blocked = make_raw_order(customer=customer)
    valid_png = png_bytes()
    _s4, blocked_version = upload_file(
        order_blocked, data=valid_png, process=True, inspect=False
    )
    save_bytes(blocked_version.storage_key, valid_png[:-1] + b"\x00")
    prepress_services.run_automatic_inspection(blocked_version.id)
    with pytest.raises(PrepressConflict):
        _manual_inspection(
            inspector,
            order_blocked,
            blocked_version,
            status=InspectionStatus.PASSED,
        )


def test_issues_create_resolve_permissions_and_idempotency():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=True, inspect=True)
    auto_inspection = PrepressInspection.objects.get(
        file_version=version, source=InspectionSource.AUTOMATIC
    )
    inspector = _staff("inspect_file")
    resolver = _staff("manage_prepressissue")
    manual_issue_inspection = _manual_inspection(inspector, order, version)
    manual_passed = _manual_inspection(
        inspector, order, version, status=InspectionStatus.PASSED
    )

    key = _key("issue")
    issue = prepress_services.create_prepress_issue(
        actor=inspector,
        inspection_id=manual_issue_inspection.id,
        code="color_shift",
        severity=IssueSeverity.WARNING,
        title="Color shift detected",
        description="Shifted cyan plate",
        idempotency_key=key,
        request_id="req-issue-1",
    )
    assert issue.status == IssueStatus.OPEN
    assert issue.severity == IssueSeverity.WARNING
    assert issue.file_version_id == version.id
    assert issue.inspection_id == manual_issue_inspection.id
    audit = AuditLog.objects.get(
        action="prepress.issue.created", entity_id=str(issue.id)
    )
    assert audit.actor_id == inspector.id
    assert audit.after_state["code"] == "color_shift"

    replay = prepress_services.create_prepress_issue(
        actor=inspector,
        inspection_id=manual_issue_inspection.id,
        code="color_shift",
        severity=IssueSeverity.WARNING,
        title="Color shift detected",
        description="Shifted cyan plate",
        idempotency_key=key,
        request_id="req-issue-1",
    )
    assert replay.id == issue.id
    with pytest.raises(IdempotencyConflict):
        prepress_services.create_prepress_issue(
            actor=inspector,
            inspection_id=manual_issue_inspection.id,
            code="color_shift",
            severity=IssueSeverity.WARNING,
            title="Different title",
            idempotency_key=key,
        )

    # Issues only attach to manual non-passed inspections.
    with pytest.raises(PrepressConflict):
        prepress_services.create_prepress_issue(
            actor=inspector,
            inspection_id=auto_inspection.id,
            code="auto_issue",
            severity=IssueSeverity.INFO,
            title="Not allowed",
            idempotency_key=_key(),
        )
    with pytest.raises(PrepressConflict):
        prepress_services.create_prepress_issue(
            actor=inspector,
            inspection_id=manual_passed.id,
            code="passed_issue",
            severity=IssueSeverity.INFO,
            title="Not allowed",
            idempotency_key=_key(),
        )
    with pytest.raises(PrepressNotFound):
        prepress_services.create_prepress_issue(
            actor=inspector,
            inspection_id=uuid4(),
            code="missing",
            severity=IssueSeverity.INFO,
            title="Missing inspection",
            idempotency_key=_key(),
        )
    with pytest.raises(InvalidPrepressInput):
        prepress_services.create_prepress_issue(
            actor=inspector,
            inspection_id=manual_issue_inspection.id,
            code="Bad-Code",
            severity=IssueSeverity.INFO,
            title="Bad code",
            idempotency_key=_key(),
        )
    with pytest.raises(InvalidPrepressInput):
        prepress_services.create_prepress_issue(
            actor=inspector,
            inspection_id=manual_issue_inspection.id,
            code="bad_severity",
            severity="fatal",
            title="Bad severity",
            idempotency_key=_key(),
        )
    with pytest.raises(InvalidPrepressInput):
        prepress_services.create_prepress_issue(
            actor=inspector,
            inspection_id=manual_issue_inspection.id,
            code="blank_title",
            severity=IssueSeverity.INFO,
            title="   ",
            idempotency_key=_key(),
        )

    # Resolve issue with mandatory note and idempotency.
    resolve_key = _key("resolve")
    resolved = prepress_services.resolve_prepress_issue(
        actor=resolver,
        issue_id=issue.id,
        status=IssueStatus.RESOLVED,
        resolution_note="Adjusted plate",
        idempotency_key=resolve_key,
        request_id="req-resolve-1",
    )
    assert resolved.status == IssueStatus.RESOLVED
    assert resolved.resolution_note == "Adjusted plate"
    assert resolved.resolved_by_id == resolver.id
    assert resolved.resolved_at is not None
    audit_resolve = AuditLog.objects.get(
        action="prepress.issue.resolved", entity_id=str(issue.id)
    )
    assert audit_resolve.before_state == {"status": IssueStatus.OPEN}
    assert audit_resolve.after_state["status"] == IssueStatus.RESOLVED

    replay_resolve = prepress_services.resolve_prepress_issue(
        actor=resolver,
        issue_id=issue.id,
        status=IssueStatus.RESOLVED,
        resolution_note="Adjusted plate",
        idempotency_key=resolve_key,
        request_id="req-resolve-1",
    )
    assert replay_resolve.id == issue.id
    with pytest.raises(IdempotencyConflict):
        prepress_services.resolve_prepress_issue(
            actor=resolver,
            issue_id=issue.id,
            status=IssueStatus.RESOLVED,
            resolution_note="Different note",
            idempotency_key=resolve_key,
        )
    with pytest.raises(PrepressConflict):
        prepress_services.resolve_prepress_issue(
            actor=resolver,
            issue_id=issue.id,
            status=IssueStatus.RESOLVED,
            resolution_note="Again",
            idempotency_key=_key(),
        )

    # Waive a second issue.
    second_issue = prepress_services.create_prepress_issue(
        actor=inspector,
        inspection_id=manual_issue_inspection.id,
        code="minor_mark",
        severity=IssueSeverity.INFO,
        title="Minor mark",
        idempotency_key=_key("issue"),
    )
    waived = prepress_services.resolve_prepress_issue(
        actor=resolver,
        issue_id=second_issue.id,
        status=IssueStatus.WAIVED,
        resolution_note="Accepted by customer",
        idempotency_key=_key("resolve"),
    )
    assert waived.status == IssueStatus.WAIVED
    assert waived.resolved_by_id == resolver.id

    # Invalid resolution input and permission separation.
    with pytest.raises(InvalidPrepressInput):
        prepress_services.resolve_prepress_issue(
            actor=resolver,
            issue_id=second_issue.id,
            status=IssueStatus.OPEN,
            resolution_note="Open",
            idempotency_key=_key(),
        )
    with pytest.raises(InvalidPrepressInput):
        prepress_services.resolve_prepress_issue(
            actor=resolver,
            issue_id=second_issue.id,
            status=IssueStatus.RESOLVED,
            resolution_note="   ",
            idempotency_key=_key(),
        )
    with pytest.raises(PrepressNotFound):
        prepress_services.resolve_prepress_issue(
            actor=resolver,
            issue_id=uuid4(),
            status=IssueStatus.RESOLVED,
            resolution_note="Missing",
            idempotency_key=_key(),
        )
    with pytest.raises(PrepressPermissionDenied):
        prepress_services.resolve_prepress_issue(
            actor=inspector,
            issue_id=second_issue.id,
            status=IssueStatus.RESOLVED,
            resolution_note="No permission",
            idempotency_key=_key(),
        )


def test_revision_request_rules_and_blocking_effects():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=True, inspect=True)
    staff = _staff("request_file_revision")

    key = _key("revision")
    inspection = prepress_services.request_file_revision(
        actor=staff,
        order_id=order.id,
        version_id=version.id,
        reason="Resolution too low for print",
        idempotency_key=key,
        request_id="req-revision-1",
    )
    assert inspection.status == InspectionStatus.REQUIRES_REVISION
    assert inspection.source == InspectionSource.MANUAL
    assert inspection.inspector_id == staff.id
    assert inspection.summary == "Resolution too low for print"
    assert inspection.checks == []
    issue = PrepressIssue.objects.get(inspection=inspection)
    assert issue.code == "revision_requested"
    assert issue.severity == IssueSeverity.BLOCKING
    assert issue.status == IssueStatus.OPEN
    assert issue.description == "Resolution too low for print"
    audit = AuditLog.objects.get(
        action="prepress.revision.requested", entity_id=str(inspection.id)
    )
    assert audit.actor_id == staff.id
    assert audit.after_state["status"] == InspectionStatus.REQUIRES_REVISION

    replay = prepress_services.request_file_revision(
        actor=staff,
        order_id=order.id,
        version_id=version.id,
        reason="Resolution too low for print",
        idempotency_key=key,
        request_id="req-revision-1",
    )
    assert replay.id == inspection.id
    with pytest.raises(IdempotencyConflict):
        prepress_services.request_file_revision(
            actor=staff,
            order_id=order.id,
            version_id=version.id,
            reason="Different reason",
            idempotency_key=key,
        )
    with pytest.raises(PrepressConflict):
        prepress_services.request_file_revision(
            actor=staff,
            order_id=order.id,
            version_id=version.id,
            reason="Second request",
            idempotency_key=_key(),
        )

    # Validation and missing resources.
    with pytest.raises(InvalidPrepressInput):
        prepress_services.request_file_revision(
            actor=staff,
            order_id=order.id,
            version_id=version.id,
            reason="   ",
            idempotency_key=_key(),
        )
    with pytest.raises(PrepressNotFound):
        prepress_services.request_file_revision(
            actor=staff,
            order_id=order.id,
            version_id=uuid4(),
            reason="Missing version",
            idempotency_key=_key(),
        )
    other_order = make_raw_order(customer=customer)
    with pytest.raises(PrepressNotFound):
        prepress_services.request_file_revision(
            actor=staff,
            order_id=other_order.id,
            version_id=version.id,
            reason="Wrong order",
            idempotency_key=_key(),
        )

    # Only the current version can require a revision.
    order_v2 = make_raw_order(customer=customer)
    _s2, v1 = upload_file(order_v2, process=True, inspect=True)
    _s3, v2 = upload_new_version(v1.design_file, process=True, inspect=True)
    assert v2.version_number == 2
    with pytest.raises(PrepressConflict):
        prepress_services.request_file_revision(
            actor=staff,
            order_id=order_v2.id,
            version_id=v1.id,
            reason="Old version",
            idempotency_key=_key(),
        )

    # Forbidden order states reject revision requests.
    order_closed = make_raw_order(customer=customer)
    _s4, closed_version = upload_file(
        order_closed, process=True, inspect=True
    )
    _set_order_status(order_closed, "completed")
    with pytest.raises(PrepressConflict):
        prepress_services.request_file_revision(
            actor=staff,
            order_id=order_closed.id,
            version_id=closed_version.id,
            reason="Closed order",
            idempotency_key=_key(),
        )


def test_customer_approval_rules_events_revocation_and_idempotency():
    customer = make_customer()
    other_customer = make_customer()

    # Unprocessed version fails closed.
    order_unprocessed = make_raw_order(customer=customer)
    _s, unprocessed = upload_file(
        order_unprocessed, process=False, inspect=False
    )
    with pytest.raises(ProcessingNotReady):
        _approve(customer, order_unprocessed, unprocessed)

    # Processed but uninspected version fails closed.
    order_no_inspection = make_raw_order(customer=customer)
    _s, uninspected = upload_file(
        order_no_inspection, process=True, inspect=False
    )
    with pytest.raises(ApprovalBlockedByInspection):
        _approve(customer, order_no_inspection, uninspected)

    # Successful approval with event, audit, idempotency and duplicate guard.
    order = make_raw_order(customer=customer)
    _s, version = upload_file(order, process=True, inspect=True)
    key = _key("approve")
    approval = prepress_services.approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=order.id,
        version_id=version.id,
        approval_text="I approve this artwork for print.",
        idempotency_key=key,
        request_id="req-approve-1",
    )
    assert approval.status == ApprovalStatus.ACTIVE
    assert approval.order_id == order.id
    assert approval.design_file_id == version.design_file_id
    assert approval.file_version_id == version.id
    assert approval.approving_user_id == customer.user_id
    assert approval.approval_text == "I approve this artwork for print."
    assert approval.approved_at is not None
    assert approval.revoked_at is None
    events = list(approval.events.all())
    assert len(events) == 1
    assert events[0].event_type == ApprovalEventType.APPROVED
    assert events[0].actor_id == customer.user_id
    assert events[0].system_actor == ""
    audit = AuditLog.objects.get(
        action="prepress.file_approval.granted", entity_id=str(approval.id)
    )
    assert audit.actor_id == customer.user_id
    assert audit.request_id == "req-approve-1"
    assert audit.after_state["checksum_sha256"] == version.checksum_sha256

    replay = prepress_services.approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=order.id,
        version_id=version.id,
        approval_text="I approve this artwork for print.",
        idempotency_key=key,
        request_id="req-approve-1",
    )
    assert replay.id == approval.id
    assert FileApproval.objects.filter(file_version=version).count() == 1
    with pytest.raises(IdempotencyConflict):
        prepress_services.approve_file_version(
            actor=customer.user,
            customer=customer,
            order_id=order.id,
            version_id=version.id,
            approval_text="Changed text",
            idempotency_key=key,
        )
    with pytest.raises(ApprovalAlreadyActive):
        _approve(customer, order, version)

    # Approval blocked by an open revision request.
    order_revision = make_raw_order(customer=customer)
    _s, revision_version = upload_file(
        order_revision, process=True, inspect=True
    )
    prepress_services.request_file_revision(
        actor=_staff("request_file_revision"),
        order_id=order_revision.id,
        version_id=revision_version.id,
        reason="Please revise",
        idempotency_key=_key(),
    )
    with pytest.raises(ApprovalBlockedByInspection):
        _approve(customer, order_revision, revision_version)

    # Approval blocked by an open blocking issue.
    order_issue = make_raw_order(customer=customer)
    _s, issue_version = upload_file(order_issue, process=True, inspect=False)
    manual = _manual_inspection(
        _staff("inspect_file"), order_issue, issue_version
    )
    prepress_services.create_prepress_issue(
        actor=_staff("inspect_file"),
        inspection_id=manual.id,
        code="blocking_problem",
        severity=IssueSeverity.BLOCKING,
        title="Blocking problem",
        idempotency_key=_key(),
    )
    with pytest.raises(ApprovalBlockedByInspection):
        _approve(customer, order_issue, issue_version)

    # Non-current versions cannot be approved.
    order_old = make_raw_order(customer=customer)
    _s, old_v1 = upload_file(order_old, process=True, inspect=True)
    _s, old_v2 = upload_new_version(
        old_v1.design_file, process=True, inspect=True
    )
    with pytest.raises(ApprovalVersionNotCurrent):
        _approve(customer, order_old, old_v1)

    # Forbidden order status blocks approvals.
    order_closed = make_raw_order(customer=customer)
    _s, closed_version = upload_file(
        order_closed, process=True, inspect=True
    )
    _set_order_status(order_closed, "completed")
    with pytest.raises(PrepressConflict):
        _approve(customer, order_closed, closed_version)

    # Ownership/order/customer mismatches are rejected.
    with pytest.raises(PrepressNotFound):
        prepress_services.approve_file_version(
            actor=other_customer.user,
            customer=other_customer,
            order_id=order.id,
            version_id=version.id,
            approval_text="Not mine",
            idempotency_key=_key(),
        )
    with pytest.raises(PrepressNotFound):
        prepress_services.approve_file_version(
            actor=customer.user,
            customer=customer,
            order_id=order_old.id,
            version_id=version.id,
            approval_text="Wrong order",
            idempotency_key=_key(),
        )

    # A new version revokes the prior active approval with actor context.
    order_revoke = make_raw_order(customer=customer)
    _s, revoke_v1 = upload_file(order_revoke, process=True, inspect=True)
    active = _approve(customer, order_revoke, revoke_v1)
    _s, revoke_v2 = upload_new_version(
        revoke_v1.design_file, process=True, inspect=True
    )
    assert revoke_v2.version_number == 2
    active.refresh_from_db()
    assert active.status == ApprovalStatus.REVOKED
    assert active.revoked_at is not None
    assert active.revoked_by_id == customer.user_id
    assert "2" in active.revocation_reason
    revoke_events = list(active.events.order_by("occurred_at", "created_at"))
    assert [event.event_type for event in revoke_events] == [
        ApprovalEventType.APPROVED,
        ApprovalEventType.REVOKED,
    ]
    revoked_event = revoke_events[1]
    assert revoked_event.actor_id == customer.user_id
    assert revoked_event.system_actor == ""
    revoke_audit = AuditLog.objects.get(
        action="prepress.file_approval.revoked",
        entity_id=str(active.id),
    )
    assert revoke_audit.actor_id == customer.user_id
    assert revoke_audit.after_state["new_version_number"] == 2

    # System revocation path when no actor is supplied.
    order_system = make_raw_order(customer=customer)
    _s, system_v1 = upload_file(order_system, process=True, inspect=True)
    system_approval = _approve(customer, order_system, system_v1)
    assert (
        prepress_services.revoke_approvals_for_file_change(
            design_file=system_v1.design_file,
            actor=None,
            new_version_number=2,
            request_id="req-system-revoke",
        )
        == 1
    )
    assert (
        prepress_services.revoke_approvals_for_file_change(
            design_file=system_v1.design_file,
            actor=None,
            new_version_number=2,
        )
        == 0
    )
    system_approval.refresh_from_db()
    assert system_approval.status == ApprovalStatus.REVOKED
    assert system_approval.revoked_by_id is None
    system_event = ApprovalEvent.objects.get(
        file_approval=system_approval, event_type=ApprovalEventType.REVOKED
    )
    assert system_event.actor_id is None
    assert system_event.system_actor == "system:file_version_change"
    system_audit = AuditLog.objects.get(
        action="prepress.file_approval.revoked",
        entity_id=str(system_approval.id),
    )
    assert system_audit.actor_id is None
    assert system_audit.system_actor == "system:file_version_change"


def test_production_readiness_guard_and_staff_access():
    customer = make_customer()
    viewer = _staff("view_prepressinspection")

    # Order with no files is not ready.
    empty_order = make_raw_order(customer=customer)
    empty_result = prepress_services.evaluate_production_readiness(empty_order)
    assert empty_result["ready"] is False
    assert [b["code"] for b in empty_result["blockers"]] == [
        "no_design_files"
    ]
    assert empty_result["approved_version_ids"] == []
    with pytest.raises(ProductionNotReady) as exc_info:
        prepress_services.ensure_order_ready_for_production(
            order_id=empty_order.id
        )
    assert exc_info.value.blockers[0]["code"] == "no_design_files"

    # Pending file reports processing, inspection and approval blockers.
    pending_order = make_raw_order(customer=customer)
    _s, pending_version = upload_file(
        pending_order, process=False, inspect=False
    )
    pending_result = prepress_services.evaluate_production_readiness(
        pending_order
    )
    assert pending_result["ready"] is False
    pending_codes = {b["code"] for b in pending_result["blockers"]}
    assert pending_codes == {
        "processing_incomplete",
        "inspection_missing",
        "approval_missing",
    }
    assert all(
        b["version_id"] == str(pending_version.id)
        for b in pending_result["blockers"]
    )

    # Fully processed, inspected and approved order is ready.
    ready_order = make_raw_order(customer=customer)
    _s, ready_version = upload_file(ready_order, process=True, inspect=True)
    approval = _approve(customer, ready_order, ready_version)
    ready_result = prepress_services.evaluate_production_readiness(ready_order)
    assert ready_result == {
        "order_id": str(ready_order.id),
        "ready": True,
        "blockers": [],
        "approved_version_ids": [str(ready_version.id)],
    }
    ensured = prepress_services.ensure_order_ready_for_production(
        order_id=ready_order.id
    )
    assert ensured["ready"] is True
    staff_result = prepress_services.production_readiness_for_staff(
        actor=viewer, order_id=ready_order.id
    )
    assert staff_result == ready_result
    with pytest.raises(PrepressPermissionDenied):
        prepress_services.production_readiness_for_staff(
            actor=make_prepress_staff("inspect_file"),
            order_id=ready_order.id,
        )
    with pytest.raises(PrepressNotFound):
        prepress_services.production_readiness_for_staff(
            actor=viewer, order_id=uuid4()
        )
    with pytest.raises(PrepressNotFound):
        prepress_services.ensure_order_ready_for_production(order_id=uuid4())

    # Blocked order status fails closed even with active approval.
    _set_order_status(ready_order, "completed")
    blocked_result = prepress_services.evaluate_production_readiness(ready_order)
    assert blocked_result["ready"] is False
    assert {b["code"] for b in blocked_result["blockers"]} == {
        "order_status_blocked"
    }

    # Revision request blocks readiness even if an approval is active.
    revision_order = make_raw_order(customer=customer)
    _s, revision_version = upload_file(
        revision_order, process=True, inspect=True
    )
    _approve(customer, revision_order, revision_version)
    prepress_services.request_file_revision(
        actor=_staff("request_file_revision"),
        order_id=revision_order.id,
        version_id=revision_version.id,
        reason="Needs revision",
        idempotency_key=_key(),
    )
    revision_result = prepress_services.evaluate_production_readiness(
        revision_order
    )
    assert revision_result["ready"] is False
    revision_codes = {b["code"] for b in revision_result["blockers"]}
    assert {"revision_required", "blocking_issues_open"} <= revision_codes

    # Open blocking issue blocks readiness and approval remains missing.
    issue_order = make_raw_order(customer=customer)
    _s, issue_version = upload_file(
        issue_order, process=True, inspect=True
    )
    manual = _manual_inspection(
        _staff("inspect_file"), issue_order, issue_version
    )
    prepress_services.create_prepress_issue(
        actor=_staff("inspect_file"),
        inspection_id=manual.id,
        code="open_problem",
        severity=IssueSeverity.BLOCKING,
        title="Open problem",
        idempotency_key=_key(),
    )
    issue_result = prepress_services.evaluate_production_readiness(issue_order)
    assert issue_result["ready"] is False
    assert {b["code"] for b in issue_result["blockers"]} == {
        "blocking_issues_open",
        "approval_missing",
    }

    # Multiple design files: every current version must be approved.
    multi_order = make_raw_order(customer=customer)
    _s, first_version = upload_file(multi_order, process=True, inspect=True)
    _s, second_version = upload_file(
        multi_order, filename="second.png", process=True, inspect=True
    )
    assert first_version.design_file_id != second_version.design_file_id
    _approve(customer, multi_order, first_version)
    multi_result = prepress_services.evaluate_production_readiness(multi_order)
    assert multi_result["ready"] is False
    assert multi_result["approved_version_ids"] == [str(first_version.id)]
    assert {b["code"] for b in multi_result["blockers"]} == {
        "approval_missing"
    }
    assert multi_result["blockers"][0]["version_id"] == str(second_version.id)
    assert approval.status == ApprovalStatus.ACTIVE
