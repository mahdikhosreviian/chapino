"""Staff Files API permission, upload and redaction tests on PostgreSQL."""

from __future__ import annotations

from uuid import uuid4

import pytest

from apps.files.models import FileAccessGrant, FileUploadSession, FileVersion
from tests.files_helpers import (
    make_api_client,
    make_customer,
    make_files_staff,
    make_raw_order,
    png_bytes,
    sha256_hex,
)

pytestmark = pytest.mark.django_db

ADMIN_FILES = "/api/v1/files/admin/"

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
        import re

        text = re.sub(r"token=[0-9a-f]{64}", "token=<redacted>", text)
    for token in FORBIDDEN_RESPONSE_TOKENS:
        assert token not in text, token


def _staff_session(client, order, data, *, key=None, **extra):
    return client.post(
        f"{ADMIN_FILES}upload-sessions/",
        {
            "order": str(order.id),
            "filename": "staff-artwork.png",
            "total_size_bytes": len(data),
            **extra,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key or f"staff-session-key-{uuid4().hex[:12]}",
    )


def test_staff_files_exact_permissions_and_no_automatic_grants():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    from tests.files_helpers import upload_file

    _session, version = upload_file(order, process=False, inspect=False)
    design_file = version.design_file

    # Customer cannot reach staff routes.
    customer_client = make_api_client(customer.user)
    assert customer_client.get(f"{ADMIN_FILES}files/").status_code == 403

    # Staff with no files permissions is denied everywhere.
    no_perm = make_files_staff()
    no_perm_client = make_api_client(no_perm)
    assert no_perm_client.get(f"{ADMIN_FILES}files/").status_code == 403
    assert no_perm_client.get(f"{ADMIN_FILES}files/{design_file.id}/").status_code == 403
    assert (
        _staff_session(no_perm_client, order, png_bytes()).status_code == 403
    )
    assert (
        no_perm_client.post(
            f"{ADMIN_FILES}versions/{version.id}/download-grants/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=f"staff-denied-{uuid4().hex[:12]}",
        ).status_code
        == 403
    )

    # View permission only allows list/detail, not upload/download.
    viewer = make_files_staff("view_designfile")
    viewer_client = make_api_client(viewer)
    listing = viewer_client.get(f"{ADMIN_FILES}files/")
    assert listing.status_code == 200
    _assert_safe(listing)
    assert listing.json()["count"] == 1
    detail = viewer_client.get(f"{ADMIN_FILES}files/{design_file.id}/")
    assert detail.status_code == 200
    _assert_safe(detail)
    body = detail.json()
    assert body["owner_id"] == str(customer.id)
    assert body["order_number"] == order.order_number
    assert body["versions"][0]["uploaded_by_id"] == str(customer.user_id)
    assert "request_id" in body["versions"][0]
    assert "attempts" in body["versions"][0]["processing_jobs"][0]
    assert "result" in body["versions"][0]["processing_jobs"][0]
    assert _staff_session(viewer_client, order, png_bytes()).status_code == 403
    assert (
        viewer_client.post(
            f"{ADMIN_FILES}versions/{version.id}/download-grants/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=f"staff-denied-{uuid4().hex[:12]}",
        ).status_code
        == 403
    )
    assert viewer_client.get(f"{ADMIN_FILES}files/{uuid4()}/").status_code == 404
    assert viewer_client.get(f"{ADMIN_FILES}files/").json()["count"] == 1


def test_staff_upload_flow_exact_permission_and_redaction():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    uploader = make_files_staff("upload_designfile")
    client = make_api_client(uploader)
    data = png_bytes(333, 222)
    key = f"staff-upload-key-{uuid4().hex[:12]}"

    created = _staff_session(
        client,
        order,
        data,
        key=key,
        expected_checksum_sha256=sha256_hex(data),
        request_id="staff-req-1",
    )
    assert created.status_code == 201, created.content
    _assert_safe(created)
    session = created.json()
    assert session["created_by_id"] == str(uploader.id)
    assert session["request_id"] == "staff-req-1"
    assert session["status"] == "in_progress"
    assert session["uploaded_chunks"] == []

    replay = _staff_session(
        client,
        order,
        data,
        key=key,
        expected_checksum_sha256=sha256_hex(data),
        request_id="staff-req-1",
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == session["id"]
    assert FileUploadSession.objects.filter(order=order).count() == 1

    detail = client.get(f"{ADMIN_FILES}upload-sessions/{session['id']}/")
    assert detail.status_code == 200
    assert detail.json()["created_by_id"] == str(uploader.id)

    chunk = client.put(
        f"{ADMIN_FILES}upload-sessions/{session['id']}/chunks/0/",
        data,
        content_type="application/octet-stream",
        HTTP_X_CHUNK_SHA256=sha256_hex(data),
    )
    assert chunk.status_code == 200, chunk.content
    assert chunk.json()["uploaded_chunks"] == [0]

    complete = client.post(
        f"{ADMIN_FILES}upload-sessions/{session['id']}/complete/",
        {"request_id": "staff-complete-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"staff-complete-key-{uuid4().hex[:12]}",
    )
    assert complete.status_code == 200, complete.content
    _assert_safe(complete)
    done = complete.json()
    assert done["status"] == "completed"
    version = FileVersion.objects.get(pk=done["completed_version_id"])
    assert version.uploaded_by_id == uploader.id
    assert version.design_file.owner_id == customer.id
    assert version.design_file.created_by_id == uploader.id
    assert version.request_id == "staff-complete-1"

    # A staff member without view permission cannot read the resulting file.
    assert client.get(f"{ADMIN_FILES}files/{version.design_file_id}/").status_code == 403
    viewer = make_files_staff("view_designfile")
    viewer_detail = make_api_client(viewer).get(
        f"{ADMIN_FILES}files/{version.design_file_id}/"
    )
    assert viewer_detail.status_code == 200
    _assert_safe(viewer_detail)
    assert viewer_detail.json()["created_by_id"] == str(uploader.id)

    # Missing / bad idempotency key.
    no_key = client.post(
        f"{ADMIN_FILES}upload-sessions/",
        {
            "order": str(order.id),
            "filename": "x.png",
            "total_size_bytes": len(data),
        },
        format="json",
    )
    assert no_key.status_code == 400
    assert no_key.json()["error"]["code"] == "invalid_idempotency_key"
    assert (
        client.post(
            f"{ADMIN_FILES}upload-sessions/{session['id']}/complete/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="bad key with spaces!",
        ).status_code
        == 400
    )


def test_staff_download_grant_and_consume_and_redaction():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    from tests.files_helpers import upload_file

    _session, version = upload_file(order, process=False, inspect=False)
    downloader = make_files_staff("download_designfile")
    client = make_api_client(downloader)
    key = f"staff-grant-key-{uuid4().hex[:12]}"

    created = client.post(
        f"{ADMIN_FILES}versions/{version.id}/download-grants/",
        {"request_id": "staff-grant-req"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert created.status_code == 201, created.content
    _assert_safe(created, allow_token=True)
    body = created.json()
    assert set(body) == {"id", "file_version_id", "download_url", "expires_at"}
    grant = FileAccessGrant.objects.get(pk=body["id"])
    assert grant.created_by_id == downloader.id
    assert grant.user_id == downloader.id

    replay = client.post(
        f"{ADMIN_FILES}versions/{version.id}/download-grants/",
        {"request_id": "staff-grant-req"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert replay.status_code == 201
    assert replay.json()["download_url"] == body["download_url"]
    assert FileAccessGrant.objects.filter(file_version=version).count() == 1

    anonymous = make_api_client(None)
    anonymous.credentials()
    consumed = anonymous.get(body["download_url"])
    assert consumed.status_code == 200
    assert b"".join(consumed.streaming_content) == png_bytes()
    assert anonymous.get(body["download_url"]).status_code == 404

    # Staff cannot create a grant for a nonexistent version.
    missing = client.post(
        f"{ADMIN_FILES}versions/{uuid4()}/download-grants/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"staff-grant-missing-{uuid4().hex[:12]}",
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "file_not_found"
