"""Customer Prepress API integration tests on PostgreSQL.

Covers authentication/profile guards, ownership isolation, redaction, strict
input validation, idempotent approval creation and approval history.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from apps.prepress import services as prepress_services
from apps.prepress.models import FileApproval, PrepressInspection
from tests.catalog_helpers import unique_suffix
from tests.files_helpers import (
    make_api_client,
    make_customer,
    make_prepress_staff,
    make_raw_order,
    upload_file,
    upload_new_version,
)

pytestmark = pytest.mark.django_db

PREPRESS = "/api/v1/prepress/orders/"

FORBIDDEN_RESPONSE_TOKENS = (
    "storage_key",
    "token_hash",
    "PRIVATE_MEDIA_ROOT",
    "Traceback",
    "psycopg",
    "duplicate key",
)


def _assert_safe(response):
    text = response.content.decode()
    for token in FORBIDDEN_RESPONSE_TOKENS:
        assert token not in text, token


def _inspections_url(order):
    return f"{PREPRESS}{getattr(order, 'id', order)}/inspections/"


def _approvals_url(order):
    return f"{PREPRESS}{getattr(order, 'id', order)}/file-approvals/"


def _key(prefix="approval"):
    return f"{prefix}-{unique_suffix()}"


def test_customer_prepress_api_auth_profile_and_ownership_isolation():
    anonymous = make_api_client(None)
    owner = make_customer()
    other = make_customer()
    order = make_raw_order(customer=owner)
    second_order = make_raw_order(customer=owner)
    other_order = make_raw_order(customer=other)
    assert anonymous.get(_inspections_url(order)).status_code in (401, 403)
    assert anonymous.get(_approvals_url(order)).status_code in (401, 403)

    staff = make_prepress_staff(
        "view_prepressinspection",
        "inspect_file",
        "manage_prepressissue",
        "request_file_revision",
        "view_prepressprofile",
        "manage_prepressprofile",
    )
    staff_client = make_api_client(staff)
    denied = staff_client.get(_inspections_url(order))
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"
    assert staff_client.get(_approvals_url(order)).status_code == 403

    # Owner has automatic passed inspection plus a manual issues_found one.
    _s1, v1 = upload_file(order, process=True, inspect=True)
    auto = PrepressInspection.objects.get(
        file_version=v1, source="automatic"
    )
    manual = prepress_services.create_manual_inspection(
        actor=staff,
        order_id=order.id,
        version_id=v1.id,
        status="issues_found",
        summary="Manual inspection found an issue",
        checks=[
            {
                "code": "manual_review",
                "label": "Manual review",
                "status": "failed",
                "detail": "Needs adjustment",
            }
        ],
        idempotency_key=_key("inspect"),
        request_id="req-manual-api",
    )
    issue = prepress_services.create_prepress_issue(
        actor=staff,
        inspection_id=manual.id,
        code="color_shift",
        severity="warning",
        title="Color shift",
        description="Synthetic issue",
        idempotency_key=_key("issue"),
    )
    prepress_services.resolve_prepress_issue(
        actor=staff,
        issue_id=issue.id,
        status="resolved",
        resolution_note="Fixed",
        idempotency_key=_key("resolve"),
    )
    upload_file(second_order, process=True, inspect=True)
    upload_file(other_order, process=True, inspect=True)

    client = make_api_client(owner.user)
    other_client = make_api_client(other.user)

    listing = client.get(_inspections_url(order))
    assert listing.status_code == 200, listing.content
    _assert_safe(listing)
    assert listing.json()["count"] == 2
    rows = listing.json()["results"]
    assert {row["id"] for row in rows} == {str(auto.id), str(manual.id)}
    for row in rows:
        assert row["order_id"] == str(order.id)
        assert set(row) == {
            "id",
            "order_id",
            "file_version_id",
            "design_file_id",
            "source",
            "status",
            "summary",
            "checks",
            "issues",
            "created_at",
        }
        for hidden in (
            "profile_id",
            "inspector_id",
            "request_id",
            "updated_at",
        ):
            assert hidden not in row

    manual_row = next(row for row in rows if row["id"] == str(manual.id))
    assert manual_row["source"] == "manual"
    assert manual_row["status"] == "issues_found"
    assert manual_row["checks"][0]["code"] == "manual_review"
    assert len(manual_row["issues"]) == 1
    issue_row = manual_row["issues"][0]
    assert issue_row["code"] == "color_shift"
    assert issue_row["status"] == "resolved"
    assert issue_row["resolution_note"] == "Fixed"
    assert "resolved_by_id" not in issue_row
    assert "updated_at" not in issue_row

    detail = client.get(f"{_inspections_url(order)}{manual.id}/")
    assert detail.status_code == 200
    assert detail.json()["id"] == str(manual.id)
    _assert_safe(detail)

    ordered = client.get(f"{_inspections_url(order)}?ordering=created_at")
    assert ordered.status_code == 200
    assert [row["id"] for row in ordered.json()["results"]] == [
        str(auto.id),
        str(manual.id),
    ]

    # Cross-order, cross-owner and unknown resources are generic 404s.
    assert (
        client.get(
            f"{_inspections_url(order)}{uuid4()}/"
        ).status_code
        == 404
    )
    cross_order = client.get(
        f"{_inspections_url(order)}{PrepressInspection.objects.get(order=second_order).id}/"
    )
    assert cross_order.status_code == 404
    assert cross_order.json()["error"]["code"] == "not_found"
    foreign_list = client.get(_inspections_url(other_order))
    assert foreign_list.status_code == 404
    assert foreign_list.json()["error"]["code"] == "not_found"
    foreign_detail = client.get(
        f"{_inspections_url(other_order)}{PrepressInspection.objects.get(order=other_order).id}/"
    )
    assert foreign_detail.status_code == 404
    assert other_client.get(_inspections_url(order)).status_code == 404
    assert (
        other_client.get(f"{_inspections_url(order)}{manual.id}/").status_code
        == 404
    )
    assert client.get(_inspections_url(uuid4())).status_code == 404


def test_customer_file_approval_api_create_list_replay_and_validation():
    owner = make_customer()
    other = make_customer()
    order = make_raw_order(customer=owner)
    _session, version = upload_file(order, process=True, inspect=True)
    client = make_api_client(owner.user)
    other_client = make_api_client(other.user)
    url = _approvals_url(order)

    # Missing or malformed idempotency key.
    payload = {
        "file_version": str(version.id),
        "approval_text": "Approved for print.",
    }
    missing_key = client.post(url, payload, format="json")
    assert missing_key.status_code == 400
    assert missing_key.json()["error"]["code"] == "invalid_idempotency_key"
    bad_key = client.post(
        url, payload, format="json", HTTP_IDEMPOTENCY_KEY="short"
    )
    assert bad_key.status_code == 400
    assert bad_key.json()["error"]["code"] == "invalid_idempotency_key"

    # Strict validation rejects unknown/read-only fields and blank text.
    unknown = client.post(
        url,
        {**payload, "storage_key": "files/evil.png"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert unknown.status_code == 400
    assert "storage_key" in unknown.json()["error"]["details"]
    missing_text = client.post(
        url,
        {"file_version": str(version.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert missing_text.status_code == 400
    blank_text = client.post(
        url,
        {"file_version": str(version.id), "approval_text": "   "},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert blank_text.status_code == 400

    key = _key("approval")
    created = client.post(
        url,
        {**payload, "request_id": "req-approval-api"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert created.status_code == 201, created.content
    _assert_safe(created)
    body = created.json()
    assert body["order_id"] == str(order.id)
    assert body["design_file_id"] == str(version.design_file_id)
    assert body["file_version_id"] == str(version.id)
    assert body["file_version_number"] == 1
    assert body["file_checksum_sha256"] == version.checksum_sha256
    assert body["approval_text"] == "Approved for print."
    assert body["status"] == "active"
    assert body["revoked_at"] is None
    assert body["revocation_reason"] == ""
    assert len(body["events"]) == 1
    event = body["events"][0]
    assert set(event) == {
        "id",
        "event_type",
        "reason",
        "occurred_at",
        "created_at",
    }
    assert event["event_type"] == "approved"
    assert "actor_id" not in event
    assert "system_actor" not in event

    replay = client.post(
        url,
        {**payload, "request_id": "req-approval-api"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == body["id"]
    assert FileApproval.objects.filter(file_version=version).count() == 1

    conflict = client.post(
        url,
        {**payload, "approval_text": "Different text"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    duplicate = client.post(
        url, payload, format="json", HTTP_IDEMPOTENCY_KEY=_key()
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "approval_already_active"

    listing = client.get(url)
    assert listing.status_code == 200
    _assert_safe(listing)
    rows = listing.json()
    assert len(rows) == 1
    assert rows[0]["id"] == body["id"]
    assert rows[0]["events"][0]["event_type"] == "approved"

    # Cross-owner and cross-order requests are generic 404s.
    assert other_client.get(url).status_code == 404
    other_order = make_raw_order(customer=other)
    foreign_post = other_client.post(
        _approvals_url(other_order),
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert foreign_post.status_code == 404
    assert foreign_post.json()["error"]["code"] == "prepress_not_found"
    cross_order_post = client.post(
        _approvals_url(other_order),
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert cross_order_post.status_code == 404
    assert cross_order_post.json()["error"]["code"] == "prepress_not_found"
    missing_version = client.post(
        url,
        {"file_version": str(uuid4()), "approval_text": "Approved"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert missing_version.status_code == 404
    assert missing_version.json()["error"]["code"] == "prepress_not_found"

    # A new file version revokes the prior approval and appends history.
    _s2, v2 = upload_new_version(
        version.design_file, process=True, inspect=True
    )
    history = client.get(url).json()
    assert len(history) == 1
    revoked = history[0]
    assert revoked["status"] == "revoked"
    assert revoked["revoked_at"] is not None
    assert "2" in revoked["revocation_reason"]
    assert [event["event_type"] for event in revoked["events"]] == [
        "approved",
        "revoked",
    ]
    assert all("actor_id" not in event for event in revoked["events"])

    second = client.post(
        url,
        {"file_version": str(v2.id), "approval_text": "Approved version 2."},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert second.status_code == 201, second.content
    assert second.json()["file_version_id"] == str(v2.id)
    assert len(client.get(url).json()) == 2


def test_customer_approval_api_failure_states():
    owner = make_customer()
    client = make_api_client(owner.user)

    # Unprocessed version -> processing_not_ready.
    order_pending = make_raw_order(customer=owner)
    _s1, pending = upload_file(
        order_pending, process=False, inspect=False
    )
    pending_response = client.post(
        _approvals_url(order_pending),
        {"file_version": str(pending.id), "approval_text": "Approve"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert pending_response.status_code == 409
    assert (
        pending_response.json()["error"]["code"] == "processing_not_ready"
    )
    _assert_safe(pending_response)

    # Processed but uninspected -> approval_blocked_by_inspection.
    order_uninspected = make_raw_order(customer=owner)
    _s2, uninspected = upload_file(
        order_uninspected, process=True, inspect=False
    )
    uninspected_response = client.post(
        _approvals_url(order_uninspected),
        {"file_version": str(uninspected.id), "approval_text": "Approve"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert uninspected_response.status_code == 409
    assert (
        uninspected_response.json()["error"]["code"]
        == "approval_blocked_by_inspection"
    )

    # Revision requested -> blocked.
    order_revision = make_raw_order(customer=owner)
    _s3, revision_version = upload_file(
        order_revision, process=True, inspect=True
    )
    prepress_services.request_file_revision(
        actor=make_prepress_staff("request_file_revision"),
        order_id=order_revision.id,
        version_id=revision_version.id,
        reason="Please revise",
        idempotency_key=_key("revision"),
    )
    revision_response = client.post(
        _approvals_url(order_revision),
        {
            "file_version": str(revision_version.id),
            "approval_text": "Approve",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert revision_response.status_code == 409
    assert (
        revision_response.json()["error"]["code"]
        == "approval_blocked_by_inspection"
    )

    # Old version after a new version exists -> approval_version_not_current.
    order_old = make_raw_order(customer=owner)
    _s4, v1 = upload_file(order_old, process=True, inspect=True)
    _s5, v2 = upload_new_version(v1.design_file, process=True, inspect=True)
    assert v2.version_number == 2
    old_response = client.post(
        _approvals_url(order_old),
        {"file_version": str(v1.id), "approval_text": "Approve old"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert old_response.status_code == 409
    assert (
        old_response.json()["error"]["code"] == "approval_version_not_current"
    )
