"""PostgreSQL service tests for Sprint 5 private files."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.files import services as file_services
from apps.files.constants import (
    MALWARE_SCAN_STATUS,
    ProcessingJobStatus,
    UploadSessionStatus,
)
from apps.files.errors import (
    DownloadGrantInvalid,
    FileChecksumMismatch,
    FileCountLimitExceeded,
    FileIntegrityError,
    FileNotFound,
    FileOrderNotUploadable,
    FileOwnershipError,
    FilePermissionDenied,
    FileTooLarge,
    FileTypeNotAllowed,
    IdempotencyConflict,
    InvalidFileInput,
    UploadChunkInvalid,
    UploadIncomplete,
    UploadSessionExpired,
    UploadSessionNotActive,
    UploadSessionNotFound,
)
from apps.files.models import (
    DesignFile,
    FileAccessGrant,
    FileChecksum,
    FileProcessingJob,
    FileUploadSession,
    FileVersion,
)
from apps.files.selectors import compare_file_versions
from apps.files.storage import (
    delete_session_chunks,
    list_chunk_indexes,
    resolve_storage_path,
    save_bytes,
    storage_key_exists,
)
from apps.orders.constants import OrderStatus
from tests.catalog_helpers import unique_suffix
from tests.files_helpers import (
    create_session,
    jpeg_bytes,
    make_customer,
    make_files_staff,
    make_raw_order,
    pdf_bytes,
    png_bytes,
    sha256_hex,
    tiff_bytes,
    upload_all_chunks,
    upload_file,
    upload_new_version,
)

pytestmark = pytest.mark.django_db


def _session_data(order=None, data=None, filename="artwork.png", **kwargs):
    order = order or make_raw_order()
    data = data if data is not None else png_bytes()
    session = create_session(
        order, data=data, filename=filename, **kwargs
    )
    return order, data, session


def test_upload_session_chunk_and_complete_creates_private_version(
    django_capture_on_commit_callbacks, monkeypatch
):
    from apps.files import services as services_module

    order = make_raw_order()
    data = png_bytes(320, 200)
    session = create_session(
        order, data=data, filename="../unsafe/../../artwork.png"
    )
    upload_all_chunks(session, data)
    monkeypatch.setattr(
        services_module, "_enqueue_processing", lambda version_id: None
    )
    with django_capture_on_commit_callbacks(execute=True):
        session = file_services.complete_upload_session(
            actor=order.customer.user,
            session_id=session.id,
            customer=order.customer,
            idempotency_key=f"complete-{unique_suffix()}",
        )
    version = session.completed_version
    assert session.status == UploadSessionStatus.COMPLETED
    assert session.completed_version_id == version.id
    assert session.completed_at is not None
    assert session.failure_code == ""
    assert version.version_number == 1
    assert version.detected_format == "png"
    assert version.size_bytes == len(data)
    assert version.checksum_sha256 == sha256_hex(data)
    assert version.original_filename == "artwork.png"
    design_file = version.design_file
    assert design_file.current_version_number == 1
    assert design_file.owner_id == order.customer_id
    assert design_file.display_name == "artwork.png"
    assert FileChecksum.objects.get(file_version=version).value == sha256_hex(
        data
    )
    job = FileProcessingJob.objects.get(file_version=version)
    assert job.status == ProcessingJobStatus.PENDING
    assert job.attempts == 0
    assert storage_key_exists(version.storage_key)
    path = resolve_storage_path(version.storage_key)
    assert path.is_file()
    assert str(path).startswith(str(resolve_storage_path("files/x").parent.parent))
    assert "artwork" not in version.storage_key
    assert list_chunk_indexes(session.id) == []
    audit = AuditLog.objects.filter(action="files.version.created").latest(
        "created_at"
    )
    assert audit.entity_id == str(version.id)
    assert "storage_key" not in str(audit.after_state)


def test_upload_supports_resume_incomplete_validation_and_chunk_overwrite(settings):
    settings.FILES_MAX_CHUNK_BYTES = 1024
    order = make_raw_order()
    data = png_bytes() + b"x" * 4096
    session = create_session(order, data=data, filename="big.png")
    assert session.total_chunks >= 2
    first = data[: session.chunk_size_bytes]
    second = data[session.chunk_size_bytes : session.chunk_size_bytes * 2]
    file_services.upload_chunk(
        actor=order.customer.user,
        session_id=session.id,
        index=0,
        data=first,
        chunk_sha256=sha256_hex(first),
        customer=order.customer,
    )
    # Overwriting an existing chunk index is idempotent while in progress.
    file_services.upload_chunk(
        actor=order.customer.user,
        session_id=session.id,
        index=0,
        data=first,
        customer=order.customer,
    )
    with pytest.raises(UploadIncomplete):
        file_services.complete_upload_session(
            actor=order.customer.user,
            session_id=session.id,
            customer=order.customer,
            idempotency_key=f"incomplete-{unique_suffix()}",
        )
    assert FileUploadSession.objects.get(pk=session.id).status == (
        UploadSessionStatus.IN_PROGRESS
    )
    for index in range(1, session.total_chunks):
        start = index * session.chunk_size_bytes
        end = min(len(data), start + session.chunk_size_bytes)
        file_services.upload_chunk(
            actor=order.customer.user,
            session_id=session.id,
            index=index,
            data=data[start:end],
            customer=order.customer,
        )
    session = file_services.complete_upload_session(
        actor=order.customer.user,
        session_id=session.id,
        customer=order.customer,
        idempotency_key=f"resume-complete-{unique_suffix()}",
    )
    assert session.status == UploadSessionStatus.COMPLETED
    assert session.completed_version.size_bytes == len(data)
    # After completion the session rejects further chunks and status changes.
    with pytest.raises(UploadSessionNotActive):
        file_services.upload_chunk(
            actor=order.customer.user,
            session_id=session.id,
            index=0,
            data=first,
            customer=order.customer,
        )


def test_upload_validates_chunk_index_size_checksum_and_expiry(settings):
    order = make_raw_order()
    data = png_bytes() + b"y" * 64
    session = create_session(order, data=data, filename="chunk.png")
    actor = order.customer.user
    with pytest.raises(UploadChunkInvalid):
        file_services.upload_chunk(
            actor=actor,
            session_id=session.id,
            index=session.total_chunks,
            data=b"x",
            customer=order.customer,
        )
    with pytest.raises(UploadChunkInvalid):
        file_services.upload_chunk(
            actor=actor,
            session_id=session.id,
            index=0,
            data=b"short",
            customer=order.customer,
        )
    with pytest.raises(FileChecksumMismatch):
        file_services.upload_chunk(
            actor=actor,
            session_id=session.id,
            index=0,
            data=data,
            chunk_sha256="0" * 64,
            customer=order.customer,
        )
    with pytest.raises(UploadChunkInvalid):
        file_services.upload_chunk(
            actor=actor,
            session_id=session.id,
            index=0,
            data=data,
            chunk_sha256="not-a-hash",
            customer=order.customer,
        )
    # Create an already-expired session (expiry is immutable after insert)
    # and verify chunk/complete fail.
    settings.FILES_UPLOAD_SESSION_TTL_SECONDS = -1
    expired = create_session(order, data=data, filename="expired.png")
    settings.FILES_UPLOAD_SESSION_TTL_SECONDS = 3600
    with pytest.raises(UploadSessionExpired):
        file_services.upload_chunk(
            actor=actor,
            session_id=expired.id,
            index=0,
            data=data[: expired.chunk_size_bytes],
            customer=order.customer,
        )
    with pytest.raises(UploadSessionExpired):
        file_services.complete_upload_session(
            actor=actor,
            session_id=expired.id,
            customer=order.customer,
            idempotency_key=f"expired-{unique_suffix()}",
        )


def test_upload_checksum_format_size_and_count_limits(settings):
    order = make_raw_order()
    data = png_bytes()
    with pytest.raises(FileChecksumMismatch):
        upload_file(
            order,
            data=data,
            expected_checksum_sha256="f" * 64,
            process=False,
            inspect=False,
        )
    assert DesignFile.objects.filter(order=order).count() == 0
    with pytest.raises(FileTypeNotAllowed):
        upload_file(
            order,
            data=b"not an allowed file at all",
            filename="evil.png",
            process=False,
            inspect=False,
        )
    assert DesignFile.objects.filter(order=order).count() == 0
    settings.FILES_MAX_UPLOAD_BYTES = 16
    with pytest.raises(FileTooLarge):
        create_session(order, data=data, filename="too-large.png")
    settings.FILES_MAX_UPLOAD_BYTES = 100 * 1024 * 1024
    settings.FILES_MAX_ACTIVE_FILES_PER_ORDER = 1
    order2 = make_raw_order()
    upload_file(order2, data=data, filename="one.png", process=False, inspect=False)
    with pytest.raises(FileCountLimitExceeded):
        create_session(order2, data=data, filename="two.png")
    # Adding a new version to an existing design file is not blocked by the
    # active-file-count guard.
    design_file = DesignFile.objects.get(order=order2)
    upload_new_version(design_file, data=png_bytes(100, 100), process=False, inspect=False)
    assert FileVersion.objects.filter(design_file=design_file).count() == 2


def test_upload_allowed_formats_and_detected_metadata_processing():
    order = make_raw_order()
    for fmt, data, filename in (
        ("pdf", pdf_bytes(pages=2), "book.pdf"),
        ("jpeg", jpeg_bytes(800, 600), "photo.jpg"),
        ("tiff", tiff_bytes(), "scan.tif"),
        ("png", png_bytes(111, 222), "logo.png"),
    ):
        _session, version = upload_file(
            order,
            data=data,
            filename=filename,
            process=True,
            inspect=True,
        )
        assert version.detected_format == fmt
        job = FileProcessingJob.objects.get(file_version=version)
        assert job.status == ProcessingJobStatus.SUCCEEDED
        assert job.attempts == 1
        assert job.result["malware_scan"] == MALWARE_SCAN_STATUS
        assert job.result["detected_format"] == fmt
        assert job.result["checksum_sha256"] == sha256_hex(data)
        if fmt == "png":
            assert job.result["metadata"] == {
                "width_px": 111,
                "height_px": 222,
            }
        elif fmt == "jpeg":
            assert job.result["metadata"] == {
                "width_px": 800,
                "height_px": 600,
            }
        elif fmt == "pdf":
            assert job.result["metadata"] == {"page_count": 2}
        else:
            assert job.result["metadata"] == {}


def test_upload_new_version_increments_and_revokes_approval():
    order = make_raw_order()
    session, version_one = upload_file(
        order, data=png_bytes(100, 100), filename="v1.png"
    )
    design_file = version_one.design_file
    # Build an active approval via real services.
    from apps.prepress import services as prepress_services

    approval = prepress_services.approve_file_version(
        actor=order.customer.user,
        customer=order.customer,
        order_id=order.id,
        version_id=version_one.id,
        approval_text="I approve version one artwork.",
        idempotency_key=f"approve-v1-{unique_suffix()}",
    )
    assert approval.status == "active"
    _session2, version_two = upload_file(
        order,
        data=png_bytes(200, 200),
        filename="v2.png",
        design_file_id=design_file.id,
    )
    design_file.refresh_from_db()
    approval.refresh_from_db()
    assert design_file.current_version_number == 2
    assert version_two.version_number == 2
    assert approval.status == "revoked"
    assert approval.revoked_by_id == order.customer.user_id
    assert "new file version" in approval.revocation_reason.lower()
    assert approval.events.count() == 2
    assert approval.events.last().event_type == "revoked"


def test_upload_rejects_foreign_ownership_and_bad_order_states():
    customer = make_customer()
    other = make_customer()
    order = make_raw_order(customer=customer)
    with pytest.raises(FileOwnershipError):
        create_session(
            order,
            data=png_bytes(),
            filename="x.png",
            actor=other.user,
            customer=customer,
        )
    with pytest.raises(FileNotFound):
        create_session(
            order,
            data=png_bytes(),
            filename="x.png",
            actor=other.user,
            customer=other,
        )
    cancelled = make_raw_order(customer=customer, status=OrderStatus.CANCELLED)
    with pytest.raises(FileOrderNotUploadable):
        create_session(cancelled, data=png_bytes(), filename="x.png")
    # Staff without the exact permission is denied; with it can upload.
    staff = make_files_staff()
    with pytest.raises(FilePermissionDenied):
        create_session(
            order, data=png_bytes(), filename="x.png", actor=staff, staff=True
        )
    uploader = make_files_staff("upload_designfile")
    session, version = upload_file(
        order,
        data=png_bytes(),
        filename="staff.png",
        actor=uploader,
        staff=True,
        process=False,
        inspect=False,
    )
    assert version.uploaded_by_id == uploader.id
    assert session.created_by_id == uploader.id
    # Foreign user cannot upload chunks to another customer's session.
    open_session = create_session(order, data=png_bytes() + b"z" * 8, filename="y.png")
    with pytest.raises(FileOwnershipError):
        file_services.upload_chunk(
            actor=other.user,
            session_id=open_session.id,
            index=0,
            data=b"x",
            customer=other,
        )
    with pytest.raises(UploadSessionNotFound):
        file_services.complete_upload_session(
            actor=other.user,
            session_id=open_session.id,
            customer=other,
            idempotency_key=f"foreign-{unique_suffix()}",
        )


def test_upload_rejects_cross_order_item_and_design_file():
    order = make_raw_order()
    other_order = make_raw_order()
    other_design = upload_file(
        other_order, process=False, inspect=False
    )[1].design_file
    with pytest.raises(FileNotFound):
        create_session(
            order,
            data=png_bytes(),
            filename="x.png",
            design_file_id=other_design.id,
        )
    from apps.orders.models import OrderItem

    # An order item from another order must be rejected.
    other_item = OrderItem.objects.filter(order=other_order).first()
    if other_item is not None:
        with pytest.raises(FileNotFound):
            create_session(
                order,
                data=png_bytes(),
                filename="x.png",
                order_item_id=other_item.id,
            )
    # Nonexistent order is generic not found.
    with pytest.raises(FileNotFound):
        file_services.create_upload_session(
            actor=order.customer.user,
            order_id=uuid4(),
            filename="x.png",
            total_size_bytes=10,
            customer=order.customer,
            idempotency_key=f"missing-order-{unique_suffix()}",
        )


def test_upload_idempotency_replay_and_conflict():
    order = make_raw_order()
    data = png_bytes()
    key = f"idem-session-{unique_suffix()}"
    first = create_session(order, data=data, filename="a.png", key=key)
    replay = create_session(order, data=data, filename="a.png", key=key)
    assert replay.id == first.id
    assert FileUploadSession.objects.count() == 1
    with pytest.raises(IdempotencyConflict):
        create_session(order, data=data, filename="b.png", key=key)
    # Complete idempotency replay returns the same completed session/version.
    upload_all_chunks(first, data)
    complete_key = f"idem-complete-{unique_suffix()}"
    done = file_services.complete_upload_session(
        actor=order.customer.user,
        session_id=first.id,
        customer=order.customer,
        idempotency_key=complete_key,
    )
    replay_done = file_services.complete_upload_session(
        actor=order.customer.user,
        session_id=first.id,
        customer=order.customer,
        idempotency_key=complete_key,
    )
    assert replay_done.id == done.id
    assert replay_done.completed_version_id == done.completed_version_id
    assert FileVersion.objects.count() == 1
    with pytest.raises(IdempotencyConflict):
        file_services.complete_upload_session(
            actor=order.customer.user,
            session_id=first.id,
            customer=order.customer,
            idempotency_key=complete_key,
            request_id="different-request",
        )


def test_download_grants_are_hashed_single_use_expiring_and_audited(settings):
    order = make_raw_order()
    _session, version = upload_file(order, process=False, inspect=False)
    actor = order.customer.user
    grant, token = file_services.create_download_grant(
        actor=actor,
        version_id=version.id,
        customer=order.customer,
        idempotency_key=f"grant-{unique_suffix()}",
    )
    assert len(token) == 64
    assert grant.token_hash == sha256_hex(token.encode("ascii"))
    assert token not in grant.token_hash
    assert grant.used_at is None
    # Expired grant fails generic error and remains unusable (expiry is
    # immutable after insert, so create it with a negative TTL).
    original_ttl = settings.FILES_DOWNLOAD_GRANT_TTL_SECONDS
    settings.FILES_DOWNLOAD_GRANT_TTL_SECONDS = -1
    try:
        expired_grant, expired_token = file_services.create_download_grant(
            actor=actor,
            version_id=version.id,
            customer=order.customer,
            idempotency_key=f"grant-expire-{unique_suffix()}",
        )
    finally:
        settings.FILES_DOWNLOAD_GRANT_TTL_SECONDS = original_ttl
    with pytest.raises(DownloadGrantInvalid):
        file_services.resolve_download_grant(
            grant_id=expired_grant.id, token=expired_token
        )
    # Wrong token is generic invalid.
    with pytest.raises(DownloadGrantInvalid):
        file_services.resolve_download_grant(
            grant_id=grant.id, token="0" * 64
        )
    # Valid token consumes exactly once and returns a readable handle.
    consumed = file_services.resolve_download_grant(
        grant_id=grant.id, token=token
    )
    assert consumed.used_at is not None
    with file_services.open_granted_file(consumed) as handle:
        assert handle.read() == png_bytes()
    with pytest.raises(DownloadGrantInvalid):
        file_services.resolve_download_grant(grant_id=grant.id, token=token)
    # Other customer cannot create a grant for someone else's version.
    other = make_customer()
    with pytest.raises(FileNotFound):
        file_services.create_download_grant(
            actor=other.user,
            version_id=version.id,
            customer=other,
            idempotency_key=f"grant-foreign-{unique_suffix()}",
        )
    # Staff needs exact download permission.
    staff = make_files_staff()
    with pytest.raises(FilePermissionDenied):
        file_services.create_download_grant(
            actor=staff,
            version_id=version.id,
            idempotency_key=f"grant-staff-denied-{unique_suffix()}",
        )
    downloader = make_files_staff("download_designfile")
    staff_grant, staff_token = file_services.create_download_grant(
        actor=downloader,
        version_id=version.id,
        idempotency_key=f"grant-staff-{unique_suffix()}",
    )
    assert staff_grant.created_by_id == downloader.id
    assert file_services.resolve_download_grant(
        grant_id=staff_grant.id, token=staff_token
    ).used_at is not None


def test_download_grant_idempotency_replay_reconstructs_token():
    order = make_raw_order()
    _session, version = upload_file(order, process=False, inspect=False)
    key = f"grant-replay-{unique_suffix()}"
    grant, token = file_services.create_download_grant(
        actor=order.customer.user,
        version_id=version.id,
        customer=order.customer,
        idempotency_key=key,
    )
    replay, replay_token = file_services.create_download_grant(
        actor=order.customer.user,
        version_id=version.id,
        customer=order.customer,
        idempotency_key=key,
    )
    assert replay.id == grant.id
    assert replay_token == token
    with pytest.raises(IdempotencyConflict):
        file_services.create_download_grant(
            actor=order.customer.user,
            version_id=version.id,
            customer=order.customer,
            idempotency_key=key,
            request_id="different",
        )


def test_processing_detects_tampered_storage_and_bounded_retries():
    order = make_raw_order()
    _session, version = upload_file(
        order, process=False, inspect=False
    )
    path = resolve_storage_path(version.storage_key)
    path.write_bytes(b"tampered")
    job = file_services.run_file_processing(version.id)
    assert job.status == ProcessingJobStatus.FAILED
    assert job.error_code in {"size_mismatch", "checksum_mismatch", "format_mismatch"}
    assert job.result["malware_scan"] == MALWARE_SCAN_STATUS
    assert job.attempts == 1
    # Failed processing retries up to the bounded maximum, then stops.
    job2 = file_services.run_file_processing(version.id)
    assert job2.pk == job.pk
    assert job2.attempts == 2
    assert job2.status == ProcessingJobStatus.FAILED
    job3 = file_services.run_file_processing(version.id)
    assert job3.attempts == 3
    job4 = file_services.run_file_processing(version.id)
    assert job4.attempts == 3
    assert job4.status == ProcessingJobStatus.FAILED
    # A succeeded job is idempotent and never re-run.
    _s2, version2 = upload_file(order, process=False, inspect=False)
    succeeded = file_services.run_file_processing(version2.id)
    assert succeeded.status == ProcessingJobStatus.SUCCEEDED
    assert succeeded.attempts == 1
    again = file_services.run_file_processing(version2.id)
    assert again.pk == succeeded.pk
    assert again.attempts == 1
    # Processing a version whose file disappears produces file_missing.
    _s3, version3 = upload_file(order, process=False, inspect=False)
    resolve_storage_path(version3.storage_key).unlink()
    missing_job = file_services.run_file_processing(version3.id)
    assert missing_job.status == ProcessingJobStatus.FAILED
    assert missing_job.error_code == "file_missing"
    # Terminal failure recording is persisted for a pending job.
    _s4, version4 = upload_file(order, process=False, inspect=False)
    recorded = file_services.record_processing_failure(
        version4.id, "boom", "Synthetic failure"
    )
    assert recorded.status == ProcessingJobStatus.FAILED
    assert recorded.error_code == "boom"
    assert recorded.attempts == 1
    assert recorded.finished_at is not None


def test_processing_task_enqueues_after_commit_and_runs_automatic_inspection(
    django_capture_on_commit_callbacks,
):
    from apps.files.tasks import process_file_version_task
    from apps.prepress.models import PrepressInspection

    order = make_raw_order()
    data = png_bytes()
    session = create_session(order, data=data, filename="auto.png")
    upload_all_chunks(session, data)
    with django_capture_on_commit_callbacks(execute=True):
        file_services.complete_upload_session(
            actor=order.customer.user,
            session_id=session.id,
            customer=order.customer,
            idempotency_key=f"auto-complete-{unique_suffix()}",
        )
    version = FileVersion.objects.get(design_file__order=order)
    job = FileProcessingJob.objects.get(file_version=version)
    assert job.status == ProcessingJobStatus.SUCCEEDED
    inspection = PrepressInspection.objects.get(file_version=version)
    assert inspection.source == "automatic"
    assert inspection.status == "passed"
    # Task is idempotent on re-run.
    assert process_file_version_task.run(str(version.id)) == "succeeded"
    assert PrepressInspection.objects.filter(file_version=version).count() == 1


def test_cleanup_expired_upload_sessions_marks_failed_and_removes_chunks(
    settings, django_capture_on_commit_callbacks
):
    from apps.files.storage import write_chunk

    order = make_raw_order()
    data = png_bytes()
    settings.FILES_UPLOAD_SESSION_TTL_SECONDS = -1
    session = create_session(order, data=data, filename="cleanup.png")
    settings.FILES_UPLOAD_SESSION_TTL_SECONDS = 3600
    write_chunk(session.id, 0, data[: session.chunk_size_bytes])
    assert list_chunk_indexes(session.id) == [0]
    from apps.files import tasks

    with django_capture_on_commit_callbacks(execute=True):
        assert tasks.cleanup_expired_upload_sessions_task.run(limit=10) == 1
    session.refresh_from_db()
    assert session.status == UploadSessionStatus.FAILED
    assert session.failure_code == "upload_session_expired"
    assert list_chunk_indexes(session.id) == []


def test_compare_versions_reports_metadata_and_errors():
    order = make_raw_order()
    _s1, v1 = upload_file(order, data=png_bytes(100, 100), filename="a.png")
    _s2, v2 = upload_file(
        order,
        data=png_bytes(200, 150),
        filename="b.png",
        design_file_id=v1.design_file_id,
    )
    result = compare_file_versions(v1.design_file, 1, 2)
    assert result["found"] is True
    assert result["identical_checksum"] is False
    assert result["same_format"] is True
    assert result["size_delta_bytes"] == v2.size_bytes - v1.size_bytes
    assert "checksum_sha256" in result["changed_fields"]
    assert "metadata" in result["changed_fields"]
    assert result["from_metadata"] == {"width_px": 100, "height_px": 100}
    assert result["to_metadata"] == {"width_px": 200, "height_px": 150}
    assert compare_file_versions(v1.design_file, 1, 99) == {"found": False}


def test_validate_storage_path_blocks_traversal_and_missing_file():
    with pytest.raises(FileIntegrityError):
        resolve_storage_path("../escape")
    with pytest.raises(FileIntegrityError):
        resolve_storage_path("files/../escape")
    with pytest.raises(FileIntegrityError):
        resolve_storage_path("/absolute")
    assert save_bytes("files/test/allowed.bin", b"abc") == "files/test/allowed.bin"
    assert storage_key_exists("files/test/allowed.bin")
    assert not storage_key_exists("files/test/missing.bin")


def test_order_audit_contains_no_secret_or_storage_path():
    order = make_raw_order()
    upload_file(order, process=False, inspect=False)
    logs = AuditLog.objects.filter(
        entity_type__in=["FileVersion", "FileUploadSession"]
    )
    assert logs.exists()
    for log in logs:
        text = f"{log.before_state} {log.after_state} {log.action}".lower()
        assert "storage_key" not in text
        assert "token" not in text
        assert "secret" not in text
