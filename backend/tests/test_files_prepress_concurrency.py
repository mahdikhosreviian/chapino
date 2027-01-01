"""Real PostgreSQL concurrency tests for Sprint 5 Files & Prepress.

Each worker opens an independent connection, waits on a barrier so operations
genuinely overlap and commits independently. Row locks, advisory locks, unique
constraints and triggers arbitrate conflicts.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connections

from apps.audit.models import AuditLog
from apps.files import services as file_services
from apps.files.errors import DownloadGrantInvalid, UploadSessionNotActive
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
    IssueStatus,
)
from apps.prepress.errors import (
    ApprovalAlreadyActive,
    ApprovalVersionNotCurrent,
    PrepressConflict,
)
from apps.prepress.models import (
    ApprovalEvent,
    FileApproval,
    PrepressIdempotencyRecord,
    PrepressIssue,
    PrepressProfile,
)
from tests.catalog_helpers import unique_suffix
from tests.files_helpers import (
    create_session,
    make_customer,
    make_prepress_staff,
    make_raw_order,
    png_bytes,
    sha256_hex,
    upload_all_chunks,
    upload_file,
    upload_new_version,
)

pytestmark = pytest.mark.django_db(transaction=True)

BARRIER_TIMEOUT = 20


def _run_in_thread(barrier, callable_):
    def runner():
        try:
            barrier.wait(timeout=BARRIER_TIMEOUT)
            return callable_()
        except Exception as exc:  # returned to main thread for assertions
            return exc
        finally:
            connections.close_all()

    return runner


def _execute_pair(first, second):
    barrier = threading.Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_run_in_thread(barrier, first)),
            executor.submit(_run_in_thread(barrier, second)),
        ]
        return [future.result(timeout=90) for future in futures]


def _split_results(results):
    successes = [
        result for result in results if not isinstance(result, Exception)
    ]
    failures = [result for result in results if isinstance(result, Exception)]
    return successes, failures


def _prepress_staff():
    return make_prepress_staff(
        "view_prepressinspection",
        "inspect_file",
        "manage_prepressissue",
        "request_file_revision",
        "view_prepressprofile",
        "manage_prepressprofile",
    )


def _ready_session(order, *, design_file_id=None):
    data = png_bytes()
    session = create_session(
        order,
        data=data,
        filename="race.png",
        design_file_id=design_file_id,
        key=f"race-{unique_suffix()}",
    )
    upload_all_chunks(session, data)
    return session, data


def _complete(session, customer, key, request_id="req-race-complete"):
    return file_services.complete_upload_session(
        actor=customer.user,
        session_id=session.id,
        customer=customer,
        idempotency_key=key,
        request_id=request_id,
    )


def test_concurrent_complete_same_session_same_key_returns_one_version():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    session, _data = _ready_session(order)

    results = _execute_pair(
        lambda: _complete(
            session,
            customer,
            "race-complete-same-key-01",
            request_id="req-race-complete-same",
        ),
        lambda: _complete(
            session,
            customer,
            "race-complete-same-key-01",
            request_id="req-race-complete-same",
        ),
    )
    successes, failures = _split_results(results)
    assert not failures, results
    assert all(
        isinstance(result, FileUploadSession) for result in successes
    )
    assert successes[0].pk == successes[1].pk
    assert FileUploadSession.objects.get(pk=session.pk).status == "completed"
    assert FileVersion.objects.filter(design_file__order=order).count() == 1
    assert DesignFile.objects.filter(order=order).count() == 1
    assert FileChecksum.objects.filter(file_version__design_file__order=order).count() == 1
    assert FileProcessingJob.objects.filter(file_version__design_file__order=order).count() == 1
    assert (
        FileIdempotencyRecord.objects.filter(
            operation="file.upload_session.complete",
            idempotency_key="race-complete-same-key-01",
        ).count()
        == 1
    )
    assert (
        AuditLog.objects.filter(
            action="files.version.created",
            entity_type="FileVersion",
        ).count()
        == 1
    )


def test_concurrent_complete_same_session_distinct_keys_allows_one_version():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    session, _data = _ready_session(order)

    results = _execute_pair(
        lambda: _complete(
            session, customer, "race-complete-key-01"
        ),
        lambda: _complete(
            session, customer, "race-complete-key-02"
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], UploadSessionNotActive), failures
    assert FileVersion.objects.filter(design_file__order=order).count() == 1
    assert DesignFile.objects.filter(order=order).count() == 1
    assert (
        FileIdempotencyRecord.objects.filter(
            operation="file.upload_session.complete"
        ).count()
        == 1
    )


def test_concurrent_single_use_download_grant_allows_exactly_one_use():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=False, inspect=False)
    grant, token = file_services.create_download_grant(
        actor=customer.user,
        customer=customer,
        version_id=version.id,
        idempotency_key="race-grant-create-01",
    )

    def consume():
        return file_services.resolve_download_grant(
            grant_id=grant.id, token=token
        )

    results = _execute_pair(consume, consume)
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], DownloadGrantInvalid), failures
    refreshed = FileAccessGrant.objects.get(pk=grant.pk)
    assert refreshed.used_at is not None
    assert (
        AuditLog.objects.filter(
            action="files.download_grant.used",
            entity_id=str(grant.id),
        ).count()
        == 1
    )


def test_concurrent_approval_same_key_returns_one_approval():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=True, inspect=True)

    def approve():
        return prepress_services.approve_file_version(
            actor=customer.user,
            customer=customer,
            order_id=order.id,
            version_id=version.id,
            approval_text="Concurrent approval.",
            idempotency_key="race-approve-same-key-01",
            request_id="req-race-approve-same",
        )

    results = _execute_pair(approve, approve)
    successes, failures = _split_results(results)
    assert not failures, results
    assert all(isinstance(result, FileApproval) for result in successes)
    assert successes[0].pk == successes[1].pk
    assert FileApproval.objects.filter(file_version=version).count() == 1
    approval = FileApproval.objects.get(file_version=version)
    assert approval.status == ApprovalStatus.ACTIVE
    assert (
        ApprovalEvent.objects.filter(
            file_approval=approval,
            event_type=ApprovalEventType.APPROVED,
        ).count()
        == 1
    )
    assert (
        AuditLog.objects.filter(
            action="prepress.file_approval.granted",
            entity_id=str(approval.id),
        ).count()
        == 1
    )
    assert (
        PrepressIdempotencyRecord.objects.filter(
            operation="prepress.approval.create",
            idempotency_key="race-approve-same-key-01",
        ).count()
        == 1
    )


def test_concurrent_approval_distinct_keys_allows_exactly_one_active():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=True, inspect=True)

    def approve(key):
        return prepress_services.approve_file_version(
            actor=customer.user,
            customer=customer,
            order_id=order.id,
            version_id=version.id,
            approval_text=f"Concurrent approval {key}.",
            idempotency_key=key,
        )

    results = _execute_pair(
        lambda: approve("race-approve-key-01"),
        lambda: approve("race-approve-key-02"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], ApprovalAlreadyActive), failures
    assert (
        FileApproval.objects.filter(
            file_version=version, status=ApprovalStatus.ACTIVE
        ).count()
        == 1
    )
    assert FileApproval.objects.filter(file_version=version).count() == 1
    assert (
        ApprovalEvent.objects.filter(
            file_version=version,
            event_type=ApprovalEventType.APPROVED,
        ).count()
        == 1
    )


def test_concurrent_issue_resolution_allows_exactly_one():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=True, inspect=False)
    inspector = _prepress_staff()
    inspection = prepress_services.create_manual_inspection(
        actor=inspector,
        order_id=order.id,
        version_id=version.id,
        status=InspectionStatus.ISSUES_FOUND,
        summary="Concurrent issue inspection",
        checks=[],
        idempotency_key="race-issue-inspect-01",
    )
    issue = prepress_services.create_prepress_issue(
        actor=inspector,
        inspection_id=inspection.id,
        code="color_shift",
        severity="warning",
        title="Color shift",
        idempotency_key="race-issue-create-01",
    )
    resolver_one = _prepress_staff()
    resolver_two = _prepress_staff()

    results = _execute_pair(
        lambda: prepress_services.resolve_prepress_issue(
            actor=resolver_one,
            issue_id=issue.id,
            status=IssueStatus.RESOLVED,
            resolution_note="Resolved concurrently",
            idempotency_key="race-issue-resolve-01",
        ),
        lambda: prepress_services.resolve_prepress_issue(
            actor=resolver_two,
            issue_id=issue.id,
            status=IssueStatus.WAIVED,
            resolution_note="Waived concurrently",
            idempotency_key="race-issue-resolve-02",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], PrepressConflict), failures
    refreshed = PrepressIssue.objects.get(pk=issue.pk)
    assert refreshed.status in {IssueStatus.RESOLVED, IssueStatus.WAIVED}
    assert refreshed.resolved_by_id in {resolver_one.id, resolver_two.id}
    assert (
        AuditLog.objects.filter(
            action="prepress.issue.resolved", entity_id=str(issue.id)
        ).count()
        == 1
    )
    assert (
        PrepressIdempotencyRecord.objects.filter(
            operation="prepress.issue.resolve"
        ).count()
        == 1
    )


def test_concurrent_profile_create_same_name_distinct_keys_allows_one():
    manager_one = _prepress_staff()
    manager_two = _prepress_staff()
    name = f"Race profile {unique_suffix()}"

    def create(actor, key):
        return prepress_services.create_prepress_profile(
            actor=actor,
            name=name,
            checklist_items=[],
            idempotency_key=key,
        )

    results = _execute_pair(
        lambda: create(manager_one, "race-profile-key-01"),
        lambda: create(manager_two, "race-profile-key-02"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], PrepressConflict), failures
    assert PrepressProfile.objects.filter(name=name).count() == 1


def test_concurrent_new_version_and_approval_never_leaves_stale_active_approval():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=True, inspect=True)
    session, _data = _ready_session(
        order, design_file_id=version.design_file_id
    )

    def approve():
        return prepress_services.approve_file_version(
            actor=customer.user,
            customer=customer,
            order_id=order.id,
            version_id=version.id,
            approval_text="Approval racing a new version.",
            idempotency_key="race-version-approve-01",
        )

    def complete_new_version():
        return _complete(
            session,
            customer,
            "race-version-complete-01",
            request_id="req-race-version",
        )

    results = _execute_pair(approve, complete_new_version)
    approval_result, complete_result = results
    assert not isinstance(
        complete_result, Exception
    ), complete_result
    assert isinstance(complete_result, FileUploadSession)
    if isinstance(approval_result, Exception):
        assert isinstance(
            approval_result, ApprovalVersionNotCurrent
        ), approval_result
    else:
        assert isinstance(approval_result, FileApproval)

    design_file = version.design_file
    design_file.refresh_from_db()
    assert design_file.current_version_number == 2
    assert FileVersion.objects.filter(design_file=design_file).count() == 2
    assert (
        FileApproval.objects.filter(
            file_version=version, status=ApprovalStatus.ACTIVE
        ).count()
        == 0
    )
    assert (
        FileApproval.objects.filter(
            design_file=design_file, status=ApprovalStatus.ACTIVE
        ).count()
        == 0
    )
    approvals = list(FileApproval.objects.filter(file_version=version))
    if approvals:
        approval = approvals[0]
        assert approval.status == ApprovalStatus.REVOKED
        assert approval.revoked_at is not None
        assert "2" in approval.revocation_reason
        assert (
            ApprovalEvent.objects.filter(
                file_approval=approval,
                event_type=ApprovalEventType.REVOKED,
            ).count()
            == 1
        )
    assert not isinstance(approval_result, Exception) or isinstance(
        approval_result, ApprovalVersionNotCurrent
    )
    # No approval row should be active on a stale version.
    assert (
        FileApproval.objects.filter(
            design_file=design_file, status=ApprovalStatus.ACTIVE
        ).exists()
        is False
    )
