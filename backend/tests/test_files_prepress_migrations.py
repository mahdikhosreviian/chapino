"""PostgreSQL migration and trigger integrity tests for Sprint 5 Files/Prepress.

Verifies migration apply/rollback/reapply, table/trigger presence and the
database backstops for immutability, append-only history, one-way transitions,
version-bound approvals and automatic revocation on file version changes.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.db import IntegrityError, ProgrammingError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.files import services as file_services
from apps.files.constants import ProcessingJobStatus, UploadSessionStatus
from apps.files.models import (
    DesignFile,
    FileAccessGrant,
    FileChecksum,
    FileIdempotencyRecord,
    FileProcessingJob,
    FileUploadSession,
    FileVersion,
)
from apps.prepress import services as prepress_services
from apps.prepress.constants import (
    ApprovalEventType,
    ApprovalStatus,
    InspectionStatus,
    IssueSeverity,
    IssueStatus,
)
from apps.prepress.models import (
    ApprovalEvent,
    FileApproval,
    PrepressChecklist,
    PrepressIdempotencyRecord,
    PrepressInspection,
    PrepressIssue,
    PrepressProfile,
)
from tests.catalog_helpers import unique_suffix
from tests.files_helpers import (
    create_session,
    make_customer,
    make_files_staff,
    make_prepress_staff,
    make_raw_order,
    png_bytes,
    upload_file,
    upload_new_version,
)

FILES_LEAF = ("files", "0002_file_triggers")
PREPRESS_LEAF = ("prepress", "0003_prepress_custom_permissions")

FILES_TRIGGERS = (
    "files_designfile_guard_trg",
    "files_version_guard_trg",
    "files_checksum_guard_trg",
    "files_upload_session_guard_trg",
    "files_access_grant_guard_trg",
    "files_processing_job_guard_trg",
    "files_idempotency_guard_trg",
)

PREPRESS_TRIGGERS = (
    "prepress_profile_guard_trg",
    "prepress_checklist_guard_trg",
    "prepress_inspection_guard_trg",
    "prepress_issue_guard_trg",
    "prepress_approval_guard_trg",
    "prepress_approval_event_guard_trg",
    "prepress_idempotency_guard_trg",
    "prepress_revoke_approvals_on_design_file_change_trg",
)

FILES_TABLES = (
    "files_designfile",
    "files_fileversion",
    "files_filechecksum",
    "files_fileuploadsession",
    "files_fileaccessgrant",
    "files_fileprocessingjob",
    "files_fileidempotencyrecord",
)

PREPRESS_TABLES = (
    "prepress_prepressprofile",
    "prepress_prepresschecklist",
    "prepress_prepressinspection",
    "prepress_prepressissue",
    "prepress_fileapproval",
    "prepress_approvalevent",
    "prepress_prepressidempotencyrecord",
)


def _assert_triggers_present(triggers, tables):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT tgname
              FROM pg_trigger
             WHERE NOT tgisinternal
            """
        )
        names = {row[0] for row in cursor.fetchall()}
    for trigger in triggers:
        assert trigger in names, trigger


@pytest.mark.django_db(transaction=True)
def test_files_and_prepress_migrations_apply_rollback_and_reapply_on_postgres():
    executor = MigrationExecutor(connection)
    applied_before = set(executor.loader.applied_migrations)
    executor.migrate([("prepress", None), ("files", None)])
    executor.loader.build_graph()

    tables = set(connection.introspection.table_names())
    for table in FILES_TABLES + PREPRESS_TABLES:
        assert table not in tables, table

    executor = MigrationExecutor(connection)
    executor.migrate([FILES_LEAF, PREPRESS_LEAF])
    executor.loader.build_graph()

    tables = set(connection.introspection.table_names())
    for table in FILES_TABLES + PREPRESS_TABLES:
        assert table in tables, table
    _assert_triggers_present(FILES_TRIGGERS, FILES_TABLES)
    _assert_triggers_present(PREPRESS_TRIGGERS, PREPRESS_TABLES)

    executor = MigrationExecutor(connection)
    applied_after = set(executor.loader.applied_migrations)
    missing_leaves = [
        leaf
        for leaf in executor.loader.graph.leaf_nodes()
        if leaf in applied_before and leaf not in applied_after
    ]
    if missing_leaves:
        executor.migrate(missing_leaves)
        executor.loader.build_graph()


def _make_prepress_staff():
    return make_prepress_staff(
        "view_prepressinspection",
        "inspect_file",
        "manage_prepressissue",
        "request_file_revision",
        "view_prepressprofile",
        "manage_prepressprofile",
    )


def _approve(customer, order, version):
    return prepress_services.approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=order.id,
        version_id=version.id,
        approval_text="Approved for print.",
        idempotency_key=f"approve-{unique_suffix()}",
    )


def _direct_version(order, design_file, version_number=2):
    version_id = uuid.uuid4()
    return FileVersion.objects.create(
        id=version_id,
        design_file=design_file,
        version_number=version_number,
        uploaded_by=design_file.created_by,
        original_filename="direct.png",
        storage_key=(
            f"files/{order.id}/{version_id.hex}.png"
        ),
        detected_format="png",
        size_bytes=len(png_bytes()),
        checksum_sha256="a" * 64,
    )


@pytest.mark.django_db
def test_files_design_file_and_version_triggers():
    customer = make_customer()
    other = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=False, inspect=False)
    design_file = version.design_file

    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            DesignFile.objects.filter(pk=design_file.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            DesignFile.objects.filter(pk=design_file.pk).update(
                display_name="renamed.png"
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            DesignFile.objects.filter(pk=design_file.pk).update(
                current_version_number=2
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            DesignFile.objects.filter(pk=design_file.pk).update(
                current_version_number=3
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            DesignFile.objects.create(
                order=order,
                owner=other,
                display_name="wrong-owner.png",
                created_by=order.created_by,
            )

    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileVersion.objects.filter(pk=version.pk).update(
                original_filename="changed.png"
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileVersion.objects.filter(pk=version.pk).delete()
    bad_key_id = uuid.uuid4()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileVersion.objects.create(
                id=bad_key_id,
                design_file=design_file,
                version_number=2,
                uploaded_by=order.created_by,
                original_filename="evil.png",
                storage_key=f"files/{uuid.uuid4()}/{bad_key_id.hex}.png",
                detected_format="png",
                size_bytes=10,
                checksum_sha256="b" * 64,
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            _direct_version(order, design_file, version_number=3)


@pytest.mark.django_db
def test_files_checksum_session_grant_processing_and_idempotency_triggers():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    session, version = upload_file(order, process=True, inspect=False)
    checksum = FileChecksum.objects.get(file_version=version)

    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileChecksum.objects.filter(pk=checksum.pk).update(value="c" * 64)
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileChecksum.objects.filter(pk=checksum.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileChecksum.objects.create(
                file_version=version,
                algorithm="sha256",
                value="d" * 64,
                size_bytes=checksum.size_bytes,
            )

    pending_session = create_session(
        order, data=png_bytes(), filename="pending.png", key=f"trg-{unique_suffix()}"
    )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileUploadSession.objects.filter(pk=pending_session.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileUploadSession.objects.filter(pk=pending_session.pk).update(
                original_filename="changed.png"
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileUploadSession.objects.filter(pk=pending_session.pk).update(
                status=UploadSessionStatus.FAILED, failure_code=""
            )
    with transaction.atomic():
        FileUploadSession.objects.filter(pk=pending_session.pk).update(
            status=UploadSessionStatus.CANCELLED
        )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileUploadSession.objects.filter(pk=pending_session.pk).update(
                status=UploadSessionStatus.IN_PROGRESS
            )
    _s_second, second_version = upload_file(
        order, filename="second.png", process=False, inspect=False
    )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileUploadSession.objects.filter(pk=session.pk).update(
                completed_version=second_version
            )

    grant, _token = file_services.create_download_grant(
        actor=customer.user,
        customer=customer,
        version_id=version.id,
        idempotency_key=f"grant-{unique_suffix()}",
    )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileAccessGrant.objects.filter(pk=grant.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileAccessGrant.objects.filter(pk=grant.pk).update(
                token_hash="e" * 64
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileAccessGrant.objects.filter(pk=grant.pk).update(
                used_at=grant.expires_at + timedelta(seconds=1)
            )
    file_services.resolve_download_grant(
        grant_id=grant.id, token=_token
    )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileAccessGrant.objects.filter(pk=grant.pk).update(
                used_at=timezone.now()
            )
    fresh_grant, _fresh_token = file_services.create_download_grant(
        actor=customer.user,
        customer=customer,
        version_id=version.id,
        idempotency_key=f"grant-{unique_suffix()}",
    )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileAccessGrant.objects.create(
                file_version=version,
                user=customer.user,
                token_hash="f" * 64,
                expires_at=timezone.now() + timedelta(minutes=5),
                used_at=timezone.now(),
                created_by=customer.user,
            )

    job = FileProcessingJob.objects.get(file_version=version)
    assert job.status == ProcessingJobStatus.SUCCEEDED
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileProcessingJob.objects.filter(pk=job.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileProcessingJob.objects.filter(pk=job.pk).update(error_code="x")

    order2 = make_raw_order(customer=customer)
    _s2, version2 = upload_file(order2, process=False, inspect=False)
    pending_job = FileProcessingJob.objects.get(file_version=version2)
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileProcessingJob.objects.filter(pk=pending_job.pk).update(
                status=ProcessingJobStatus.RUNNING, attempts=0
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileProcessingJob.objects.filter(pk=pending_job.pk).update(
                status=ProcessingJobStatus.SUCCEEDED,
                attempts=1,
                error_code="oops",
                finished_at=timezone.now(),
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileProcessingJob.objects.filter(pk=pending_job.pk).update(
                status=ProcessingJobStatus.RUNNING, attempts=4
            )
    direct_version = _direct_version(
        order2, version2.design_file, version_number=2
    )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileProcessingJob.objects.create(
                file_version=direct_version,
                job_type="basic_processing",
                status=ProcessingJobStatus.RUNNING,
            )

    record = FileIdempotencyRecord.objects.filter(actor=customer.user).first()
    assert record is not None
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileIdempotencyRecord.objects.filter(pk=record.pk).update(
                request_hash="1" * 64
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileIdempotencyRecord.objects.filter(pk=record.pk).delete()


@pytest.mark.django_db
def test_prepress_profile_checklist_inspection_and_issue_triggers():
    customer = make_customer()
    staff = _make_prepress_staff()
    order = make_raw_order(customer=customer)
    _s, version = upload_file(order, process=True, inspect=False)

    profile = prepress_services.create_prepress_profile(
        actor=staff,
        name=f"Trigger profile {unique_suffix()}",
        checklist_items=[
            {
                "code": "integrity_check",
                "label": "Integrity",
                "check_type": "integrity",
                "sequence": 1,
            }
        ],
        idempotency_key=f"profile-{unique_suffix()}",
    )
    checklist = PrepressChecklist.objects.get(profile=profile)
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressProfile.objects.filter(pk=profile.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressProfile.objects.filter(pk=profile.pk).update(
                created_by=make_prepress_staff()
            )
    with transaction.atomic():
        PrepressProfile.objects.filter(pk=profile.pk).update(description="ok")
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressProfile.objects.create(
                name="   ", created_by=staff
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressChecklist.objects.filter(pk=checklist.pk).update(
                label="changed"
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressChecklist.objects.filter(pk=checklist.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressChecklist.objects.create(
                profile=profile,
                code="integrity_check",
                label="Duplicate code",
                check_type="integrity",
                sequence=2,
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressChecklist.objects.create(
                profile=profile,
                code="other_check",
                label="Duplicate sequence",
                check_type="integrity",
                sequence=1,
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressChecklist.objects.create(
                profile=profile,
                code="bad_type",
                label="Bad type",
                check_type="nope",
                sequence=2,
            )

    inspection = prepress_services.create_manual_inspection(
        actor=staff,
        order_id=order.id,
        version_id=version.id,
        status=InspectionStatus.ISSUES_FOUND,
        summary="Trigger inspection",
        checks=[],
        idempotency_key=f"inspect-{unique_suffix()}",
    )
    issue = prepress_services.create_prepress_issue(
        actor=staff,
        inspection_id=inspection.id,
        code="color_shift",
        severity=IssueSeverity.WARNING,
        title="Color shift",
        idempotency_key=f"issue-{unique_suffix()}",
    )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressInspection.objects.filter(pk=inspection.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressInspection.objects.filter(pk=inspection.pk).update(
                summary="changed"
            )
    other_order = make_raw_order(customer=customer)
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressInspection.objects.create(
                order=other_order,
                file_version=version,
                source="manual",
                status=InspectionStatus.ISSUES_FOUND,
                inspector=staff,
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressInspection.objects.create(
                order=order,
                file_version=version,
                source="automatic",
                status=InspectionStatus.PASSED,
                inspector=staff,
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressInspection.objects.create(
                order=order,
                file_version=version,
                source="automatic",
                status=InspectionStatus.PASSED,
                profile=profile,
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressInspection.objects.create(
                order=order,
                file_version=version,
                source="manual",
                status=InspectionStatus.PASSED,
                inspector=None,
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressInspection.objects.create(
                order=order,
                file_version=version,
                source="manual",
                status=InspectionStatus.PASSED,
                inspector=staff,
                checks=[{"blob": "x" * 70000}],
            )

    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressIssue.objects.filter(pk=issue.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressIssue.objects.filter(pk=issue.pk).update(title="Changed")
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressIssue.objects.filter(pk=issue.pk).update(
                resolution_note="Note without status"
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressIssue.objects.filter(pk=issue.pk).update(
                status=IssueStatus.RESOLVED,
                resolved_by=staff,
                resolved_at=timezone.now(),
                resolution_note="",
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressIssue.objects.create(
                inspection=inspection,
                file_version=version,
                code="bad_new",
                severity=IssueSeverity.INFO,
                title="Bad new",
                status=IssueStatus.RESOLVED,
                resolved_by=staff,
                resolved_at=timezone.now(),
                resolution_note="Not allowed at insert",
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressIssue.objects.create(
                inspection=inspection,
                file_version_id=upload_new_version(
                    version.design_file, process=False, inspect=False
                )[1].id,
                code="wrong_version",
                severity=IssueSeverity.INFO,
                title="Wrong version",
            )
    resolved = prepress_services.resolve_prepress_issue(
        actor=staff,
        issue_id=issue.id,
        status=IssueStatus.RESOLVED,
        resolution_note="Fixed",
        idempotency_key=f"resolve-{unique_suffix()}",
    )
    assert resolved.status == IssueStatus.RESOLVED
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressIssue.objects.filter(pk=issue.pk).update(
                status=IssueStatus.WAIVED
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressIssue.objects.filter(pk=issue.pk).update(
                resolution_note="Changed note"
            )

    record = PrepressIdempotencyRecord.objects.filter(actor=staff).first()
    assert record is not None
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressIdempotencyRecord.objects.filter(pk=record.pk).update(
                request_hash="2" * 64
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            PrepressIdempotencyRecord.objects.filter(pk=record.pk).delete()


@pytest.mark.django_db
def test_prepress_approval_event_and_backstop_revocation_triggers():
    customer = make_customer()
    other = make_customer()
    order = make_raw_order(customer=customer)
    _s, version = upload_file(order, process=True, inspect=True)
    approval = _approve(customer, order, version)

    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileApproval.objects.filter(pk=approval.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileApproval.objects.filter(pk=approval.pk).update(
                approval_text="Changed text"
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileApproval.objects.filter(pk=approval.pk).update(
                status=ApprovalStatus.REVOKED
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileApproval.objects.create(
                order=order,
                design_file=version.design_file,
                file_version=version,
                approving_user=customer.user,
                approval_text="Duplicate active",
                approved_at=timezone.now(),
                status=ApprovalStatus.ACTIVE,
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileApproval.objects.create(
                order=order,
                design_file=version.design_file,
                file_version=version,
                approving_user=other.user,
                approval_text="Wrong user",
                approved_at=timezone.now(),
                status=ApprovalStatus.ACTIVE,
            )
    _s2, v2 = upload_new_version(
        version.design_file, process=True, inspect=True
    )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileApproval.objects.create(
                order=order,
                design_file=version.design_file,
                file_version=version,
                approving_user=customer.user,
                approval_text="Stale version",
                approved_at=timezone.now(),
                status=ApprovalStatus.ACTIVE,
            )
    other_order = make_raw_order(customer=customer)
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileApproval.objects.create(
                order=other_order,
                design_file=v2.design_file,
                file_version=v2,
                approving_user=customer.user,
                approval_text="Wrong order",
                approved_at=timezone.now(),
                status=ApprovalStatus.ACTIVE,
            )
    approval.refresh_from_db()
    event = ApprovalEvent.objects.get(
        file_approval=approval, event_type=ApprovalEventType.APPROVED
    )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            ApprovalEvent.objects.filter(pk=event.pk).delete()
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            ApprovalEvent.objects.filter(pk=event.pk).update(reason="changed")
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            ApprovalEvent.objects.create(
                order=other_order,
                file_approval=approval,
                design_file=approval.design_file,
                file_version=approval.file_version,
                event_type=ApprovalEventType.REVOKED,
                actor=customer.user,
                system_actor="",
                occurred_at=timezone.now(),
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            ApprovalEvent.objects.create(
                order=order,
                file_approval=approval,
                design_file=approval.design_file,
                file_version=approval.file_version,
                event_type=ApprovalEventType.APPROVED,
                actor=customer.user,
                system_actor="",
                occurred_at=timezone.now(),
            )
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            ApprovalEvent.objects.create(
                order=order,
                file_approval=approval,
                design_file=approval.design_file,
                file_version=approval.file_version,
                event_type=ApprovalEventType.REVOKED,
                actor=None,
                system_actor="",
                occurred_at=timezone.now(),
            )

    # Direct pointer advance triggers system revocation + append-only event.
    order_direct = make_raw_order(customer=customer)
    _s3, direct_v1 = upload_file(
        order_direct, process=True, inspect=True
    )
    direct_approval = _approve(customer, order_direct, direct_v1)
    _direct_version(order_direct, direct_v1.design_file, version_number=2)
    with transaction.atomic():
        DesignFile.objects.filter(pk=direct_v1.design_file_id).update(
            current_version_number=2
        )
    direct_approval.refresh_from_db()
    assert direct_approval.status == ApprovalStatus.REVOKED
    assert direct_approval.revoked_by_id is None
    assert "2" in direct_approval.revocation_reason
    system_event = ApprovalEvent.objects.get(
        file_approval=direct_approval,
        event_type=ApprovalEventType.REVOKED,
    )
    assert system_event.actor_id is None
    assert system_event.system_actor == "system:file_version_change"
    assert system_event.reason == direct_approval.revocation_reason
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            FileApproval.objects.filter(pk=direct_approval.pk).update(
                revocation_reason="Changed reason"
            )
