"""Customer Files API integration tests on PostgreSQL.

Covers ownership isolation, resumable upload over HTTP, strict validation,
idempotency, download capability behavior, redaction and version comparison.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.audit.models import AuditLog
from apps.files import services as file_services
from apps.files.models import (
    DesignFile,
    FileAccessGrant,
    FileProcessingJob,
    FileUploadSession,
    FileVersion,
)
from tests.catalog_helpers import unique_suffix
from tests.files_helpers import (
    make_api_client,
    make_customer,
    make_files_staff,
    make_raw_order,
    png_bytes,
    pdf_bytes,
    sha256_hex,
)

pytestmark = pytest.mark.django_db

FILES = "/api/v1/files/"

FORBIDDEN_RESPONSE_TOKENS = (
    "storage_key",
    "token_hash",
    "PRIVATE_MEDIA_ROOT",
    "Traceback",
    "psycopg",
    "duplicate key",
)


def _assert_safe(response, *, allow_token: bool = False):
    text = response.content.decode()
    if allow_token:
        # Only the capability download link may contain the raw token.
        import re

        text = re.sub(r"token=[0-9a-f]{64}", "token=<redacted>", text)
    for token in FORBIDDEN_RESPONSE_TOKENS:
        assert token not in text, token


def _create_session(
    client,
    order,
    data,
    *,
    filename="artwork.png",
    key=None,
    expected_checksum_sha256="",
    **extra,
):
    payload = {
        "order": str(order.id),
        "filename": filename,
        "total_size_bytes": len(data),
        **extra,
    }
    if expected_checksum_sha256:
        payload["expected_checksum_sha256"] = expected_checksum_sha256
    return client.post(
        f"{FILES}upload-sessions/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=key or f"api-session-{unique_suffix()}",
    )


def _put_chunk(client, session_id, index, data, *, sha=None, multipart=False):
    url = f"{FILES}upload-sessions/{session_id}/chunks/{index}/"
    headers = {"HTTP_X_CHUNK_SHA256": sha} if sha else {}
    if multipart:
        upload = SimpleUploadedFile("chunk.bin", data)
        return client.put(
            url, {"chunk": upload}, format="multipart", **headers
        )
    return client.put(
        url, data, content_type="application/octet-stream", **headers
    )


def _upload_all(client, session_id, data, *, chunk_size, sha=True, multipart=False):
    chunks = [
        data[start : start + chunk_size]
        for start in range(0, len(data), chunk_size)
    ]
    responses = []
    for index, chunk in enumerate(chunks):
        response = _put_chunk(
            client,
            session_id,
            index,
            chunk,
            sha=sha256_hex(chunk) if sha else None,
            multipart=multipart,
        )
        assert response.status_code == 200, response.content
        responses.append(response)
    return responses


def test_customer_file_api_requires_auth_and_customer_profile():
    anonymous = make_api_client(None)
    anonymous.credentials()
    assert anonymous.get(FILES).status_code in (401, 403)

    staff = make_files_staff("view_designfile", "upload_designfile")
    staff_client = make_api_client(staff)
    response = staff_client.get(FILES)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"

    customer = make_customer()
    client = make_api_client(customer.user)
    assert client.get(FILES).status_code == 200


def test_customer_file_list_detail_filters_and_ownership_isolation():
    owner = make_customer()
    other = make_customer()
    order_one = make_raw_order(customer=owner)
    order_two = make_raw_order(customer=owner)
    other_order = make_raw_order(customer=other)
    from tests.files_helpers import upload_file

    _s1, v1 = upload_file(order_one, filename="alpha.png", process=False, inspect=False)
    _s2, v2 = upload_file(order_two, filename="beta.png", process=False, inspect=False)
    _s3, v3 = upload_file(other_order, filename="secret.png", process=False, inspect=False)
    file_one = v1.design_file
    file_two = v2.design_file

    client = make_api_client(owner.user)
    other_client = make_api_client(other.user)

    listing = client.get(FILES)
    assert listing.status_code == 200
    _assert_safe(listing)
    body = listing.json()
    assert body["count"] == 2
    ids = {item["id"] for item in body["results"]}
    assert ids == {str(file_one.id), str(file_two.id)}
    assert str(v3.design_file_id) not in ids

    filtered = client.get(f"{FILES}?order={order_one.id}")
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()["results"]] == [str(file_one.id)]

    searched = client.get(f"{FILES}?search=beta")
    assert [item["id"] for item in searched.json()["results"]] == [str(file_two.id)]

    ordered = client.get(f"{FILES}?ordering=display_name")
    assert [item["display_name"] for item in ordered.json()["results"]] == [
        "alpha.png",
        "beta.png",
    ]

    detail = client.get(f"{FILES}{file_one.id}/")
    assert detail.status_code == 200
    _assert_safe(detail)
    data = detail.json()
    assert data["id"] == str(file_one.id)
    assert data["order_id"] == str(order_one.id)
    assert data["current_version_number"] == 1
    version = data["versions"][0]
    assert version["version_number"] == 1
    assert version["original_filename"] == "alpha.png"
    assert version["detected_format"] == "png"
    assert version["checksum"]["algorithm"] == "sha256"
    assert "uploaded_by_id" not in version
    assert "request_id" not in version
    assert "attempts" not in version["processing_jobs"][0]
    assert "result" not in version["processing_jobs"][0]

    # Cross-owner access is a generic 404 indistinguishable from missing.
    assert other_client.get(f"{FILES}{file_one.id}/").status_code == 404
    assert other_client.get(f"{FILES}{uuid4()}/").status_code == 404
    assert other_client.get(f"{FILES}{file_one.id}/").json()["error"]["code"] == "not_found"
    assert other_client.get(FILES).json()["count"] == 1

    # Staff-only routes reject customer sessions.
    assert client.get("/api/v1/files/admin/files/").status_code == 403


def test_customer_upload_flow_raw_and_multipart_chunks_and_idempotency(
    django_capture_on_commit_callbacks,
):
    customer = make_customer()
    order = make_raw_order(customer=customer)
    client = make_api_client(customer.user)
    data = png_bytes(222, 111)
    key = f"api-upload-{unique_suffix()}"

    created = _create_session(
        client,
        order,
        data,
        filename="../../evil/../logo.png",
        key=key,
        expected_checksum_sha256=sha256_hex(data),
        request_id="req-upload-1",
    )
    assert created.status_code == 201, created.content
    _assert_safe(created)
    session = created.json()
    assert session["original_filename"] == "logo.png"
    assert session["status"] == "in_progress"
    assert session["total_size_bytes"] == len(data)
    assert session["total_chunks"] == 1
    assert session["uploaded_chunks"] == []
    assert "storage_key" not in session

    replay = _create_session(
        client,
        order,
        data,
        filename="logo.png",
        key=key,
        expected_checksum_sha256=sha256_hex(data),
        request_id="req-upload-1",
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == session["id"]
    assert FileUploadSession.objects.filter(order=order).count() == 1

    conflict = _create_session(
        client, order, data, filename="other.png", key=key
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    detail = client.get(f"{FILES}upload-sessions/{session['id']}/")
    assert detail.status_code == 200
    assert detail.json()["id"] == session["id"]

    chunk = _put_chunk(
        client,
        session["id"],
        0,
        data,
        sha=sha256_hex(data),
    )
    assert chunk.status_code == 200, chunk.content
    assert chunk.json()["uploaded_chunks"] == [0]

    # Overwriting a chunk while in progress is allowed.
    overwrite = _put_chunk(client, session["id"], 0, data)
    assert overwrite.status_code == 200

    complete_key = f"api-complete-{unique_suffix()}"
    with django_capture_on_commit_callbacks(execute=True):
        completed = client.post(
            f"{FILES}upload-sessions/{session['id']}/complete/",
            {"request_id": "req-complete-1"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=complete_key,
        )
    assert completed.status_code == 200, completed.content
    _assert_safe(completed)
    done = completed.json()
    assert done["status"] == "completed"
    assert done["completed_version_id"] is not None
    assert done["uploaded_chunks"] == []

    replay_complete = client.post(
        f"{FILES}upload-sessions/{session['id']}/complete/",
        {"request_id": "req-complete-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=complete_key,
    )
    assert replay_complete.status_code == 200
    assert replay_complete.json()["completed_version_id"] == done["completed_version_id"]
    assert FileVersion.objects.filter(design_file__order=order).count() == 1

    version = FileVersion.objects.get(pk=done["completed_version_id"])
    job = FileProcessingJob.objects.get(file_version=version)
    assert job.status == "succeeded"
    assert job.attempts == 1
    assert job.result["malware_scan"] == "not_performed"
    assert job.result["metadata"] == {"width_px": 222, "height_px": 111}

    # Multipart chunk upload on a second file/version works too.
    second_data = pdf_bytes(pages=2)
    second = _create_session(
        client, order, second_data, filename="book.pdf"
    )
    assert second.status_code == 201, second.content
    second_id = second.json()["id"]
    _upload_all(
        client,
        second_id,
        second_data,
        chunk_size=second.json()["chunk_size_bytes"],
        multipart=True,
    )
    complete_second = client.post(
        f"{FILES}upload-sessions/{second_id}/complete/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-complete-{unique_suffix()}",
    )
    assert complete_second.status_code == 200, complete_second.content
    assert complete_second.json()["status"] == "completed"
    assert DesignFile.objects.filter(order=order).count() == 2


def test_customer_upload_multipart_chunk_missing_and_checksum_and_incomplete(
    settings,
):
    customer = make_customer()
    order = make_raw_order(customer=customer)
    client = make_api_client(customer.user)
    settings.FILES_MAX_CHUNK_BYTES = 1024
    data = png_bytes() + b"x" * 3000
    created = _create_session(client, order, data, filename="big.png")
    assert created.status_code == 201, created.content
    session = created.json()
    assert session["total_chunks"] >= 3
    chunk_size = session["chunk_size_bytes"]

    missing_part = client.put(
        f"{FILES}upload-sessions/{session['id']}/chunks/0/",
        {"other": SimpleUploadedFile("x.bin", b"abc")},
        format="multipart",
    )
    assert missing_part.status_code == 400
    assert missing_part.json()["error"]["code"] == "invalid_file_input"

    wrong_type = client.put(
        f"{FILES}upload-sessions/{session['id']}/chunks/0/",
        data[:chunk_size],
        content_type="text/plain",
    )
    assert wrong_type.status_code == 400
    assert wrong_type.json()["error"]["code"] == "invalid_file_input"

    too_large = client.put(
        f"{FILES}upload-sessions/{session['id']}/chunks/0/",
        b"z" * (chunk_size + 1),
        content_type="application/octet-stream",
    )
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "file_too_large"

    bad_index = _put_chunk(client, session["id"], session["total_chunks"], b"abc")
    assert bad_index.status_code == 400
    assert bad_index.json()["error"]["code"] == "upload_chunk_invalid"

    bad_size = _put_chunk(client, session["id"], 0, b"short")
    assert bad_size.status_code == 400
    assert bad_size.json()["error"]["code"] == "upload_chunk_invalid"

    bad_checksum = _put_chunk(
        client,
        session["id"],
        0,
        data[:chunk_size],
        sha="0" * 64,
    )
    assert bad_checksum.status_code == 400
    assert bad_checksum.json()["error"]["code"] == "file_checksum_mismatch"

    # First chunk only -> complete fails as incomplete and remains resumable.
    first = _put_chunk(
        client, session["id"], 0, data[:chunk_size], sha=sha256_hex(data[:chunk_size])
    )
    assert first.status_code == 200
    incomplete = client.post(
        f"{FILES}upload-sessions/{session['id']}/complete/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-incomplete-{unique_suffix()}",
    )
    assert incomplete.status_code == 409
    assert incomplete.json()["error"]["code"] == "upload_incomplete"
    assert (
        FileUploadSession.objects.get(pk=session["id"]).status == "in_progress"
    )

    # Resume remaining chunks and complete.
    for index in range(1, session["total_chunks"]):
        start = index * chunk_size
        end = min(len(data), start + chunk_size)
        chunk = data[start:end]
        response = _put_chunk(
            client, session["id"], index, chunk, sha=sha256_hex(chunk)
        )
        assert response.status_code == 200, response.content
    completed = client.post(
        f"{FILES}upload-sessions/{session['id']}/complete/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-resume-{unique_suffix()}",
    )
    assert completed.status_code == 200, completed.content
    assert completed.json()["status"] == "completed"
    version = FileVersion.objects.get(pk=completed.json()["completed_version_id"])
    assert version.size_bytes == len(data)


def test_customer_upload_strict_validation_limits_and_errors(settings):
    customer = make_customer()
    order = make_raw_order(customer=customer)
    client = make_api_client(customer.user)
    data = png_bytes()

    # Missing / malformed idempotency key.
    no_key = client.post(
        f"{FILES}upload-sessions/",
        {"order": str(order.id), "filename": "a.png", "total_size_bytes": len(data)},
        format="json",
    )
    assert no_key.status_code == 400
    assert no_key.json()["error"]["code"] == "invalid_idempotency_key"
    short_key = client.post(
        f"{FILES}upload-sessions/",
        {"order": str(order.id), "filename": "a.png", "total_size_bytes": len(data)},
        format="json",
        HTTP_IDEMPOTENCY_KEY="short",
    )
    assert short_key.status_code == 400
    assert short_key.json()["error"]["code"] == "invalid_idempotency_key"

    # Unknown / read-only / wrong-typed fields.
    unknown = client.post(
        f"{FILES}upload-sessions/",
        {
            "order": str(order.id),
            "filename": "a.png",
            "total_size_bytes": len(data),
            "storage_key": "files/evil.png",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-bad-{unique_suffix()}",
    )
    assert unknown.status_code == 400
    assert unknown.json()["error"]["code"] == "invalid"
    assert "storage_key" in unknown.json()["error"]["details"]

    float_size = client.post(
        f"{FILES}upload-sessions/",
        {"order": str(order.id), "filename": "a.png", "total_size_bytes": 10.5},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-bad-{unique_suffix()}",
    )
    assert float_size.status_code == 400
    bool_size = client.post(
        f"{FILES}upload-sessions/",
        {"order": str(order.id), "filename": "a.png", "total_size_bytes": True},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-bad-{unique_suffix()}",
    )
    assert bool_size.status_code == 400
    bad_hash = client.post(
        f"{FILES}upload-sessions/",
        {
            "order": str(order.id),
            "filename": "a.png",
            "total_size_bytes": len(data),
            "expected_checksum_sha256": "not-a-hash",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-bad-{unique_suffix()}",
    )
    assert bad_hash.status_code == 400

    # Size limit on session creation.
    settings.FILES_MAX_UPLOAD_BYTES = 10
    too_large = _create_session(client, order, data, filename="big.png")
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "file_too_large"
    settings.FILES_MAX_UPLOAD_BYTES = 100 * 1024 * 1024

    # Cancelled order rejects uploads.
    cancelled = make_raw_order(customer=customer, status="cancelled")
    blocked = _create_session(client, cancelled, data, filename="x.png")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "file_order_not_uploadable"

    # Foreign order is generic 404.
    foreign_order = make_raw_order()
    foreign = _create_session(client, foreign_order, data, filename="x.png")
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "file_not_found"

    # Unsupported content (magic bytes) is rejected at completion.
    session = _create_session(
        client, order, b"not an allowed file type at all", filename="evil.png"
    )
    assert session.status_code == 201
    sid = session.json()["id"]
    payload = b"not an allowed file type at all"
    _put_chunk(client, sid, 0, payload)
    unsupported = client.post(
        f"{FILES}upload-sessions/{sid}/complete/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-complete-{unique_suffix()}",
    )
    assert unsupported.status_code == 415
    assert unsupported.json()["error"]["code"] == "file_type_not_allowed"
    assert FileUploadSession.objects.get(pk=sid).status == "in_progress"

    # Expected checksum mismatch rejects completion.
    bad_session = _create_session(
        client,
        order,
        data,
        filename="mismatch.png",
        expected_checksum_sha256="f" * 64,
    )
    bad_sid = bad_session.json()["id"]
    _put_chunk(client, bad_sid, 0, data)
    mismatch = client.post(
        f"{FILES}upload-sessions/{bad_sid}/complete/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-complete-{unique_suffix()}",
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["code"] == "file_checksum_mismatch"

    # Expired sessions fail closed.
    settings.FILES_UPLOAD_SESSION_TTL_SECONDS = -1
    try:
        expired = _create_session(client, order, data, filename="expired.png")
    finally:
        settings.FILES_UPLOAD_SESSION_TTL_SECONDS = 3600
    assert expired.status_code == 201
    expired_id = expired.json()["id"]
    expired_chunk = _put_chunk(client, expired_id, 0, data)
    assert expired_chunk.status_code == 409
    assert expired_chunk.json()["error"]["code"] == "upload_session_expired"
    expired_complete = client.post(
        f"{FILES}upload-sessions/{expired_id}/complete/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-complete-{unique_suffix()}",
    )
    assert expired_complete.status_code == 409
    assert expired_complete.json()["error"]["code"] == "upload_session_expired"


def test_customer_download_grants_single_use_expiry_ownership_and_redaction(
    settings,
):
    customer = make_customer()
    other = make_customer()
    order = make_raw_order(customer=customer)
    from tests.files_helpers import upload_file

    _session, version = upload_file(order, process=False, inspect=False)
    client = make_api_client(customer.user)
    other_client = make_api_client(other.user)
    key = f"api-grant-{unique_suffix()}"

    created = client.post(
        f"{FILES}versions/{version.id}/download-grants/",
        {"request_id": "req-grant-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert created.status_code == 201, created.content
    _assert_safe(created, allow_token=True)
    grant_data = created.json()
    assert set(grant_data) == {"id", "file_version_id", "download_url", "expires_at"}
    assert grant_data["file_version_id"] == str(version.id)
    assert grant_data["download_url"].startswith(
        f"/api/v1/files/download-grants/{grant_data['id']}/?token="
    )
    grant = FileAccessGrant.objects.get(pk=grant_data["id"])
    raw_token = grant_data["download_url"].split("token=", 1)[1]
    assert grant.token_hash == sha256_hex(raw_token.encode("ascii"))
    assert raw_token not in grant.token_hash
    assert "token_hash" not in created.content.decode()
    assert "storage_key" not in created.content.decode()

    replay = client.post(
        f"{FILES}versions/{version.id}/download-grants/",
        {"request_id": "req-grant-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == grant_data["id"]
    assert replay.json()["download_url"] == grant_data["download_url"]
    assert FileAccessGrant.objects.filter(file_version=version).count() == 1

    conflict = client.post(
        f"{FILES}versions/{version.id}/download-grants/",
        {"request_id": "different"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    # Missing idempotency key rejected.
    no_key = client.post(
        f"{FILES}versions/{version.id}/download-grants/", {}, format="json"
    )
    assert no_key.status_code == 400
    assert no_key.json()["error"]["code"] == "invalid_idempotency_key"

    # Capability route needs no session auth and streams exact bytes once.
    anonymous = make_api_client(None)
    anonymous.credentials()
    consumed = anonymous.get(grant_data["download_url"])
    assert consumed.status_code == 200
    assert b"".join(consumed.streaming_content) == png_bytes()
    assert consumed["Content-Type"] == "application/octet-stream"
    assert consumed["X-Content-Type-Options"] == "nosniff"
    assert consumed["Cache-Control"] == "no-store"
    assert "attachment" in consumed["Content-Disposition"]
    grant.refresh_from_db()
    assert grant.used_at is not None

    reused = anonymous.get(grant_data["download_url"])
    assert reused.status_code == 404
    assert reused.json()["error"]["code"] == "download_grant_invalid"
    wrong_token = anonymous.get(
        f"/api/v1/files/download-grants/{grant_data['id']}/?token={'0' * 64}"
    )
    assert wrong_token.status_code == 404
    assert wrong_token.json()["error"]["code"] == "download_grant_invalid"
    missing = anonymous.get(
        f"/api/v1/files/download-grants/{uuid4()}/?token={'0' * 64}"
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "download_grant_invalid"
    assert "token" not in reused.json()["error"]["message"].lower()

    # Expired grant is unusable with the same generic 404.
    settings.FILES_DOWNLOAD_GRANT_TTL_SECONDS = -1
    try:
        expired = client.post(
            f"{FILES}versions/{version.id}/download-grants/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=f"api-grant-exp-{unique_suffix()}",
        )
    finally:
        settings.FILES_DOWNLOAD_GRANT_TTL_SECONDS = 300
    assert expired.status_code == 201
    expired_response = anonymous.get(expired.json()["download_url"])
    assert expired_response.status_code == 404
    assert expired_response.json()["error"]["code"] == "download_grant_invalid"

    # Cross-owner grant creation is generic 404.
    foreign = other_client.post(
        f"{FILES}versions/{version.id}/download-grants/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"api-grant-other-{unique_suffix()}",
    )
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "file_not_found"

    # Cross-owner session detail/chunks/complete are generic 404.
    other_order = make_raw_order(customer=other)
    other_session = _create_session(other_client, other_order, png_bytes())
    assert other_session.status_code == 201
    other_sid = other_session.json()["id"]
    assert client.get(f"{FILES}upload-sessions/{other_sid}/").status_code == 404
    assert _put_chunk(client, other_sid, 0, png_bytes()).status_code == 404
    assert (
        client.post(
            f"{FILES}upload-sessions/{other_sid}/complete/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=f"api-other-{unique_suffix()}",
        ).status_code
        == 404
    )

    # Audit records never store the raw token or storage key.
    grants_logs = AuditLog.objects.filter(entity_type="FileAccessGrant")
    assert grants_logs.exists()
    for log in grants_logs:
        text = f"{log.before_state} {log.after_state} {log.action}".lower()
        assert "storage_key" not in text
        assert raw_token not in text
        assert "token_hash" not in text


def test_customer_version_compare_endpoint_and_errors():
    customer = make_customer()
    other = make_customer()
    order = make_raw_order(customer=customer)
    from tests.files_helpers import upload_file

    _s1, v1 = upload_file(order, data=png_bytes(100, 100), filename="v1.png")
    _s2, v2 = upload_file(
        order,
        data=png_bytes(200, 150),
        filename="v2.png",
        design_file_id=v1.design_file_id,
    )
    design_file = v1.design_file
    client = make_api_client(customer.user)
    url = f"{FILES}{design_file.id}/versions/compare/"

    response = client.get(f"{url}?from_version=1&to_version=2")
    assert response.status_code == 200, response.content
    _assert_safe(response)
    body = response.json()
    assert body["design_file_id"] == str(design_file.id)
    assert body["from_version"]["version_number"] == 1
    assert body["to_version"]["version_number"] == 2
    assert body["identical_checksum"] is False
    assert body["same_format"] is True
    assert body["size_delta_bytes"] == v2.size_bytes - v1.size_bytes
    assert "checksum_sha256" in body["changed_fields"]
    assert "metadata" in body["changed_fields"]
    assert body["from_metadata"] == {"width_px": 100, "height_px": 100}
    assert body["to_metadata"] == {"width_px": 200, "height_px": 150}

    missing_params = client.get(url)
    assert missing_params.status_code == 400
    assert missing_params.json()["error"]["code"] == "invalid_file_input"
    non_int = client.get(f"{url}?from_version=a&to_version=2")
    assert non_int.status_code == 400
    non_positive = client.get(f"{url}?from_version=0&to_version=2")
    assert non_positive.status_code == 400
    missing_version = client.get(f"{url}?from_version=1&to_version=99")
    assert missing_version.status_code == 404
    assert missing_version.json()["error"]["code"] == "file_not_found"

    other_client = make_api_client(other.user)
    assert other_client.get(f"{url}?from_version=1&to_version=2").status_code == 404
