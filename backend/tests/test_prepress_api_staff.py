"""Staff Prepress API integration tests on PostgreSQL.

Covers exact permission codenames, strict validation, idempotency, profiles,
manual inspections, issues, revision requests, production readiness and
response redaction.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.db import transaction

from apps.orders.models import Order, OrderStatusHistory
from apps.prepress import services as prepress_services
from apps.prepress.models import PrepressInspection, PrepressIssue, PrepressProfile
from tests.catalog_helpers import unique_suffix
from tests.files_helpers import (
    make_api_client,
    make_customer,
    make_files_staff,
    make_prepress_staff,
    make_raw_order,
    upload_file,
    upload_new_version,
)

pytestmark = pytest.mark.django_db

ADMIN = "/api/v1/prepress/admin/"
PROFILES = f"{ADMIN}profiles/"

FORBIDDEN_RESPONSE_TOKENS = (
    "storage_key",
    "token_hash",
    "PRIVATE_MEDIA_ROOT",
    "Traceback",
    "psycopg",
    "duplicate key",
)

ALL_PREPRESS_PERMS = (
    "view_prepressinspection",
    "inspect_file",
    "manage_prepressissue",
    "request_file_revision",
    "view_prepressprofile",
    "manage_prepressprofile",
)


def _assert_safe(response):
    text = response.content.decode()
    for token in FORBIDDEN_RESPONSE_TOKENS:
        assert token not in text, token


def _key(prefix="staff"):
    return f"{prefix}-{unique_suffix()}"


def _inspections_url(order):
    return f"{ADMIN}orders/{getattr(order, 'id', order)}/inspections/"


def _readiness_url(order):
    return f"{ADMIN}orders/{getattr(order, 'id', order)}/production-readiness/"


def _revision_url(order):
    return f"{ADMIN}orders/{getattr(order, 'id', order)}/request-revision/"


def _staff(*perms):
    return make_prepress_staff(*(perms or ALL_PREPRESS_PERMS))


def _set_order_status(order, status):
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
            reason="Synthetic status change for prepress API test",
        )
        Order.objects.filter(pk=current.pk).update(status=status)
    order.refresh_from_db()
    return order


def _manual_inspection(
    actor, order, version, *, status="issues_found", summary="Manual summary",
    profile_id=None, checks=None, key=None,
):
    return prepress_services.create_manual_inspection(
        actor=actor,
        order_id=order.id,
        version_id=version.id,
        status=status,
        summary=summary,
        checks=checks if checks is not None else [],
        profile_id=profile_id,
        idempotency_key=key or _key("inspect"),
    )


def _create_issue(actor, inspection, *, code="issue_code", key=None):
    return prepress_services.create_prepress_issue(
        actor=actor,
        inspection_id=inspection.id,
        code=code,
        severity="warning",
        title="Synthetic issue",
        idempotency_key=key or _key("issue"),
    )


def _profile(actor, *, items=None, name=None):
    return prepress_services.create_prepress_profile(
        actor=actor,
        name=name or f"Profile {unique_suffix()}",
        checklist_items=items or [],
        idempotency_key=_key("profile"),
    )


def test_staff_prepress_exact_permission_matrix_and_no_auto_grants():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _s, version = upload_file(order, process=True, inspect=True)
    auto = PrepressInspection.objects.get(file_version=version, source="automatic")
    base_inspector = _staff("inspect_file")
    manual = _manual_inspection(base_inspector, order, version)
    open_issue = _create_issue(base_inspector, manual)
    base_manager = _staff("manage_prepressprofile")
    profile = _profile(base_manager)
    viewer = _staff("view_prepressinspection")
    profile_viewer = _staff("view_prepressprofile")

    routes = {
        "profiles_list": ("get", PROFILES, None),
        "profiles_create": (
            "post",
            PROFILES,
            {"name": f"P {unique_suffix()}", "checklist_items": []},
        ),
        "profile_detail": ("get", f"{PROFILES}{profile.id}/", None),
        "profile_patch": (
            "patch",
            f"{PROFILES}{profile.id}/",
            {"description": "updated"},
        ),
        "inspections_list": ("get", _inspections_url(order), None),
        "inspections_create": (
            "post",
            _inspections_url(order),
            {
                "file_version": str(version.id),
                "status": "issues_found",
                "summary": "Denied inspection",
            },
        ),
        "inspection_detail": ("get", f"{ADMIN}inspections/{auto.id}/", None),
        "issue_create": (
            "post",
            f"{ADMIN}inspections/{manual.id}/issues/",
            {
                "code": "denied_issue",
                "severity": "warning",
                "title": "Denied",
            },
        ),
        "issue_resolve": (
            "post",
            f"{ADMIN}issues/{open_issue.id}/resolve/",
            {"status": "resolved", "resolution_note": "Denied"},
        ),
        "request_revision": (
            "post",
            _revision_url(order),
            {"file_version": str(version.id), "reason": "Denied"},
        ),
        "readiness": ("get", _readiness_url(order), None),
    }

    def call(client, name, *, key=None):
        method, path, payload = routes[name]
        if method == "get":
            return getattr(client, method)(path)
        return getattr(client, method)(
            path,
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY=key or _key(),
        )

    # Customer sessions are rejected on every staff route.
    customer_client = make_api_client(customer.user)
    for name in routes:
        response = call(customer_client, name)
        assert response.status_code == 403, (name, response.content)
        assert "error" in response.json()

    # Staff without exact permissions are rejected everywhere.
    no_perm = make_api_client(make_prepress_staff())
    for name in routes:
        response = call(no_perm, name)
        assert response.status_code == 403, (name, response.content)

    # view_prepressinspection grants read-only inspection/readiness access.
    viewer_client = make_api_client(viewer)
    assert call(viewer_client, "inspections_list").status_code == 200
    detail = call(viewer_client, "inspection_detail")
    assert detail.status_code == 200
    assert detail.json()["id"] == str(auto.id)
    assert detail.json()["request_id"] == ""
    assert "profile_id" in detail.json()
    readiness = call(viewer_client, "readiness")
    assert readiness.status_code == 200
    assert readiness.json()["ready"] is False
    for denied in (
        "profiles_list",
        "profiles_create",
        "profile_detail",
        "profile_patch",
        "inspections_create",
        "issue_create",
        "issue_resolve",
        "request_revision",
    ):
        assert call(viewer_client, denied).status_code == 403, denied

    # view_prepressprofile grants read-only profile access only.
    profile_viewer_client = make_api_client(profile_viewer)
    profiles_response = call(profile_viewer_client, "profiles_list")
    assert profiles_response.status_code == 200
    assert [row["id"] for row in profiles_response.json()] == [str(profile.id)]
    profile_detail = call(profile_viewer_client, "profile_detail")
    assert profile_detail.status_code == 200
    assert profile_detail.json()["name"] == profile.name
    for denied in ("profiles_create", "profile_patch", "inspections_list"):
        assert call(profile_viewer_client, denied).status_code == 403, denied

    # manage_prepressprofile grants create/update without granting reads.
    manager_client = make_api_client(make_prepress_staff("manage_prepressprofile"))
    created = call(manager_client, "profiles_create")
    assert created.status_code == 201, created.content
    created_id = created.json()["id"]
    patched = manager_client.patch(
        f"{PROFILES}{created_id}/",
        {"description": "Manager update"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert patched.status_code == 200, patched.content
    assert patched.json()["description"] == "Manager update"
    assert call(manager_client, "profiles_list").status_code == 403
    assert (
        manager_client.get(f"{PROFILES}{created_id}/").status_code == 403
    )

    # inspect_file grants manual inspection and issue creation only.
    inspector_client = make_api_client(make_prepress_staff("inspect_file"))
    fresh_order = make_raw_order(customer=customer)
    _s2, fresh_version = upload_file(fresh_order, process=True, inspect=True)
    inspect_create = inspector_client.post(
        _inspections_url(fresh_order),
        {
            "file_version": str(fresh_version.id),
            "status": "issues_found",
            "summary": "Inspector-only inspection",
            "checks": [
                {
                    "code": "manual_review",
                    "label": "Manual review",
                    "status": "failed",
                }
            ],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert inspect_create.status_code == 201, inspect_create.content
    inspection_id = inspect_create.json()["id"]
    issue_create = inspector_client.post(
        f"{ADMIN}inspections/{inspection_id}/issues/",
        {
            "code": "inspector_issue",
            "severity": "blocking",
            "title": "Inspector issue",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert issue_create.status_code == 201, issue_create.content
    issue_id = issue_create.json()["id"]
    assert (
        inspector_client.get(_inspections_url(fresh_order)).status_code == 403
    )
    assert (
        inspector_client.get(f"{ADMIN}inspections/{inspection_id}/").status_code
        == 403
    )
    assert (
        inspector_client.post(
            f"{ADMIN}issues/{issue_id}/resolve/",
            {"status": "resolved", "resolution_note": "No"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 403
    )

    # manage_prepressissue grants resolution only.
    resolver_client = make_api_client(
        make_prepress_staff("manage_prepressissue")
    )
    resolved = resolver_client.post(
        f"{ADMIN}issues/{issue_id}/resolve/",
        {"status": "resolved", "resolution_note": "Resolved by specialist"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert resolved.status_code == 200, resolved.content
    assert resolved.json()["status"] == "resolved"
    assert (
        resolver_client.post(
            f"{ADMIN}inspections/{inspection_id}/issues/",
            {
                "code": "not_allowed",
                "severity": "warning",
                "title": "Not allowed",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 403
    )

    # request_file_revision grants revision requests only.
    revision_client = make_api_client(
        make_prepress_staff("request_file_revision")
    )
    revision_order = make_raw_order(customer=customer)
    _s3, revision_version = upload_file(
        revision_order, process=True, inspect=True
    )
    revision = revision_client.post(
        _revision_url(revision_order),
        {
            "file_version": str(revision_version.id),
            "reason": "Resolution too low",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert revision.status_code == 201, revision.content
    assert revision.json()["status"] == "requires_revision"
    assert (
        revision_client.post(
            _inspections_url(revision_order),
            {
                "file_version": str(revision_version.id),
                "status": "issues_found",
                "summary": "No",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 403
    )


def test_staff_profile_api_crud_validation_and_idempotency():
    actor = _staff("view_prepressprofile", "manage_prepressprofile")
    client = make_api_client(actor)
    name = f"Profile {unique_suffix()}"
    payload = {
        "name": name,
        "description": "API checklist",
        "checklist_items": [
            {
                "code": "second",
                "label": "Second",
                "check_type": "bleed",
                "severity_on_fail": "blocking",
                "is_required": False,
                "sequence": 2,
                "config": {"limit": 2},
            },
            {
                "code": "first",
                "label": "First",
                "check_type": "integrity",
                "sequence": 1,
            },
        ],
    }
    key = _key("profile")
    created = client.post(
        PROFILES,
        {**payload, "request_id": "req-profile-api"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert created.status_code == 201, created.content
    _assert_safe(created)
    body = created.json()
    assert body["name"] == name
    assert body["description"] == "API checklist"
    assert body["is_active"] is True
    assert body["created_by_id"] == str(actor.id)
    assert [item["code"] for item in body["checklist_items"]] == [
        "first",
        "second",
    ]
    assert body["checklist_items"][1]["severity_on_fail"] == "blocking"
    assert body["checklist_items"][1]["is_required"] is False
    assert body["checklist_items"][1]["config"] == {"limit": 2}
    profile_id = body["id"]

    replay = client.post(
        PROFILES,
        {**payload, "request_id": "req-profile-api"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == profile_id
    conflict = client.post(
        PROFILES,
        {**payload, "description": "Changed"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    duplicate = client.post(
        PROFILES,
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "prepress_conflict"

    # Strict validation and idempotency header enforcement.
    assert (
        client.post(
            PROFILES,
            {**payload, "storage_key": "x"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    assert (
        client.post(
            PROFILES,
            {"checklist_items": []},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    assert (
        client.post(
            PROFILES,
            {
                "name": f"Bad {unique_suffix()}",
                "checklist_items": [
                    {
                        "code": "bad",
                        "label": "Bad",
                        "check_type": "nope",
                        "sequence": 1,
                    }
                ],
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    missing_key = client.post(PROFILES, payload, format="json")
    assert missing_key.status_code == 400
    assert missing_key.json()["error"]["code"] == "invalid_idempotency_key"
    assert (
        client.post(
            PROFILES, payload, format="json", HTTP_IDEMPOTENCY_KEY="short"
        ).status_code
        == 400
    )

    listing = client.get(PROFILES)
    assert listing.status_code == 200
    _assert_safe(listing)
    assert profile_id in [row["id"] for row in listing.json()]
    detail = client.get(f"{PROFILES}{profile_id}/")
    assert detail.status_code == 200
    assert detail.json()["id"] == profile_id
    missing = client.get(f"{PROFILES}{uuid4()}/")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "prepress_not_found"

    patch_key = _key("patch")
    patched = client.patch(
        f"{PROFILES}{profile_id}/",
        {
            "description": "Updated description",
            "is_active": False,
            "request_id": "req-patch",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=patch_key,
    )
    assert patched.status_code == 200, patched.content
    assert patched.json()["is_active"] is False
    assert patched.json()["description"] == "Updated description"
    patch_replay = client.patch(
        f"{PROFILES}{profile_id}/",
        {
            "description": "Updated description",
            "is_active": False,
            "request_id": "req-patch",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=patch_key,
    )
    assert patch_replay.status_code == 200
    assert patch_replay.json()["id"] == profile_id
    patch_conflict = client.patch(
        f"{PROFILES}{profile_id}/",
        {"description": "Different"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=patch_key,
    )
    assert patch_conflict.status_code == 409
    assert patch_conflict.json()["error"]["code"] == "idempotency_conflict"
    assert (
        client.patch(
            f"{PROFILES}{profile_id}/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    assert (
        client.patch(
            f"{PROFILES}{profile_id}/",
            {"unknown": 1},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    assert (
        client.patch(
            f"{PROFILES}{profile_id}/",
            {"description": "x"},
            format="json",
        ).status_code
        == 400
    )
    assert (
        client.patch(
            f"{PROFILES}{uuid4()}/",
            {"description": "x"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 404
    )


def test_staff_inspection_and_issue_api_flow():
    customer = make_customer()
    order = make_raw_order(customer=customer)
    _s, version = upload_file(order, process=True, inspect=False)
    actor = _staff()
    client = make_api_client(actor)
    manager = _staff("manage_prepressprofile")
    profile = _profile(
        manager,
        items=[
            {
                "code": "fonts_check",
                "label": "Embedded fonts",
                "check_type": "embedded_fonts",
                "is_required": True,
                "sequence": 1,
            }
        ],
    )

    empty_list = client.get(_inspections_url(order))
    assert empty_list.status_code == 200
    assert empty_list.json() == {"count": 0, "next": None, "previous": None, "results": []}
    assert client.get(_inspections_url(uuid4())).status_code == 404

    # Create a manual passed inspection with idempotency.
    key = _key("manual")
    payload = {
        "file_version": str(version.id),
        "status": "passed",
        "summary": "Manual check passed",
        "checks": [
            {
                "code": "manual_review",
                "label": "Manual review",
                "status": "passed",
                "detail": "Looks good",
            }
        ],
        "request_id": "req-manual-api",
    }
    created = client.post(
        _inspections_url(order),
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert created.status_code == 201, created.content
    _assert_safe(created)
    body = created.json()
    assert body["status"] == "passed"
    assert body["source"] == "manual"
    assert body["order_id"] == str(order.id)
    assert body["file_version_id"] == str(version.id)
    assert body["design_file_id"] == str(version.design_file_id)
    assert body["inspector_id"] == str(actor.id)
    assert body["profile_id"] is None
    assert body["request_id"] == "req-manual-api"
    assert body["checks"][0]["code"] == "manual_review"
    assert "updated_at" in body
    passed_id = body["id"]

    replay = client.post(
        _inspections_url(order),
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == passed_id
    conflict = client.post(
        _inspections_url(order),
        {**payload, "summary": "Changed"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    # Validation failures and idempotency header requirement.
    failed_passed = client.post(
        _inspections_url(order),
        {
            "file_version": str(version.id),
            "status": "passed",
            "summary": "Should fail",
            "checks": [
                {
                    "code": "manual_review",
                    "status": "failed",
                }
            ],
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert failed_passed.status_code == 409
    assert failed_passed.json()["error"]["code"] == "prepress_conflict"
    assert (
        client.post(
            _inspections_url(order),
            {
                "file_version": str(version.id),
                "status": "requires_revision",
                "summary": "Invalid status",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    assert (
        client.post(
            _inspections_url(order),
            {**payload, "storage_key": "x"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    missing_key = client.post(_inspections_url(order), payload, format="json")
    assert missing_key.status_code == 400
    assert missing_key.json()["error"]["code"] == "invalid_idempotency_key"

    # Required unavailable profile check fails closed.
    profile_passed = client.post(
        _inspections_url(order),
        {
            "file_version": str(version.id),
            "status": "passed",
            "summary": "Profile passed attempt",
            "profile": str(profile.id),
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert profile_passed.status_code == 409
    assert profile_passed.json()["error"]["code"] == "prepress_conflict"
    profile_issues = client.post(
        _inspections_url(order),
        {
            "file_version": str(version.id),
            "status": "issues_found",
            "summary": "Profile issues",
            "profile": str(profile.id),
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert profile_issues.status_code == 201, profile_issues.content
    profile_inspection = profile_issues.json()
    assert profile_inspection["profile_id"] == str(profile.id)
    assert len(profile_inspection["issues"]) == 1
    generated_issue = profile_inspection["issues"][0]
    assert generated_issue["code"] == "fonts_check_unavailable"
    assert generated_issue["severity"] == "blocking"
    assert generated_issue["resolved_by_id"] is None
    assert "updated_at" in generated_issue
    profile_inspection_id = profile_inspection["id"]

    # Issue create with idempotency and strict validation.
    issue_payload = {
        "code": "color_shift",
        "severity": "blocking",
        "title": "Color shift",
        "description": "Synthetic issue",
        "request_id": "req-issue-api",
    }
    issue_key = _key("issue")
    issue_created = client.post(
        f"{ADMIN}inspections/{profile_inspection_id}/issues/",
        issue_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=issue_key,
    )
    assert issue_created.status_code == 201, issue_created.content
    issue_body = issue_created.json()
    assert issue_body["inspection_id"] == profile_inspection_id
    assert issue_body["file_version_id"] == str(version.id)
    assert issue_body["status"] == "open"
    assert issue_body["severity"] == "blocking"
    assert issue_body["resolved_by_id"] is None
    assert "updated_at" in issue_body
    issue_id = issue_body["id"]
    issue_replay = client.post(
        f"{ADMIN}inspections/{profile_inspection_id}/issues/",
        issue_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=issue_key,
    )
    assert issue_replay.status_code == 201
    assert issue_replay.json()["id"] == issue_id
    issue_conflict = client.post(
        f"{ADMIN}inspections/{profile_inspection_id}/issues/",
        {**issue_payload, "title": "Changed"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=issue_key,
    )
    assert issue_conflict.status_code == 409
    assert issue_conflict.json()["error"]["code"] == "idempotency_conflict"
    assert (
        client.post(
            f"{ADMIN}inspections/{profile_inspection_id}/issues/",
            {**issue_payload, "storage_key": "x"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"{ADMIN}inspections/{profile_inspection_id}/issues/",
            issue_payload,
            format="json",
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"{ADMIN}inspections/{passed_id}/issues/",
            issue_payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{ADMIN}inspections/{uuid4()}/issues/",
            issue_payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 404
    )

    # Resolve issue with idempotency and mandatory note.
    resolve_payload = {
        "status": "resolved",
        "resolution_note": "Adjusted plate",
        "request_id": "req-resolve-api",
    }
    resolve_key = _key("resolve")
    resolved = client.post(
        f"{ADMIN}issues/{issue_id}/resolve/",
        resolve_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=resolve_key,
    )
    assert resolved.status_code == 200, resolved.content
    resolved_body = resolved.json()
    assert resolved_body["status"] == "resolved"
    assert resolved_body["resolution_note"] == "Adjusted plate"
    assert resolved_body["resolved_by_id"] == str(actor.id)
    assert resolved_body["resolved_at"] is not None
    resolve_replay = client.post(
        f"{ADMIN}issues/{issue_id}/resolve/",
        resolve_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=resolve_key,
    )
    assert resolve_replay.status_code == 200
    assert resolve_replay.json()["status"] == "resolved"
    resolve_conflict = client.post(
        f"{ADMIN}issues/{issue_id}/resolve/",
        {**resolve_payload, "resolution_note": "Different"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=resolve_key,
    )
    assert resolve_conflict.status_code == 409
    assert resolve_conflict.json()["error"]["code"] == "idempotency_conflict"
    already = client.post(
        f"{ADMIN}issues/{issue_id}/resolve/",
        resolve_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert already.status_code == 409
    assert already.json()["error"]["code"] == "prepress_conflict"
    assert (
        client.post(
            f"{ADMIN}issues/{issue_id}/resolve/",
            {"status": "open", "resolution_note": "Bad"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"{ADMIN}issues/{issue_id}/resolve/",
            {"status": "resolved", "resolution_note": "   "},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"{ADMIN}issues/{issue_id}/resolve/",
            resolve_payload,
            format="json",
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"{ADMIN}issues/{uuid4()}/resolve/",
            resolve_payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 404
    )

    # Detail and ordering.
    detail = client.get(f"{ADMIN}inspections/{profile_inspection_id}/")
    assert detail.status_code == 200
    assert detail.json()["profile_id"] == str(profile.id)
    assert detail.json()["inspector_id"] == str(actor.id)
    assert client.get(f"{ADMIN}inspections/{uuid4()}/").status_code == 404
    ordered = client.get(f"{_inspections_url(order)}?ordering=created_at")
    assert ordered.status_code == 200
    assert [row["id"] for row in ordered.json()["results"]] == [
        passed_id,
        profile_inspection_id,
    ]

    # Non-current version and unknown version are rejected.
    _s2, v2 = upload_new_version(
        version.design_file, process=True, inspect=False
    )
    assert v2.version_number == 2
    stale = client.post(
        _inspections_url(order),
        {
            "file_version": str(version.id),
            "status": "issues_found",
            "summary": "Stale version",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "prepress_conflict"
    missing_version = client.post(
        _inspections_url(order),
        {
            "file_version": str(uuid4()),
            "status": "issues_found",
            "summary": "Missing version",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert missing_version.status_code == 404
    assert missing_version.json()["error"]["code"] == "prepress_not_found"


def test_staff_revision_and_production_readiness_api():
    customer = make_customer()
    actor = _staff()
    client = make_api_client(actor)
    order = make_raw_order(customer=customer)
    _s, version = upload_file(order, process=True, inspect=True)
    approval = prepress_services.approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=order.id,
        version_id=version.id,
        approval_text="Approved for print.",
        idempotency_key=_key("approval"),
    )

    ready = client.get(_readiness_url(order))
    assert ready.status_code == 200
    _assert_safe(ready)
    assert ready.json() == {
        "order_id": str(order.id),
        "ready": True,
        "blockers": [],
        "approved_version_ids": [str(version.id)],
    }
    assert client.get(_readiness_url(uuid4())).status_code == 404

    # Request revision with idempotency.
    revision_payload = {
        "file_version": str(version.id),
        "reason": "Resolution too low for print",
        "request_id": "req-revision-api",
    }
    revision_key = _key("revision")
    revision = client.post(
        _revision_url(order),
        revision_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=revision_key,
    )
    assert revision.status_code == 201, revision.content
    body = revision.json()
    assert body["status"] == "requires_revision"
    assert body["source"] == "manual"
    assert body["inspector_id"] == str(actor.id)
    assert body["summary"] == "Resolution too low for print"
    assert body["request_id"] == "req-revision-api"
    assert body["profile_id"] is None
    assert len(body["issues"]) == 1
    assert body["issues"][0]["code"] == "revision_requested"
    assert body["issues"][0]["severity"] == "blocking"
    assert body["issues"][0]["status"] == "open"

    replay = client.post(
        _revision_url(order),
        revision_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=revision_key,
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == body["id"]
    conflict = client.post(
        _revision_url(order),
        {**revision_payload, "reason": "Different reason"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=revision_key,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    duplicate = client.post(
        _revision_url(order),
        revision_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "prepress_conflict"

    # Readiness now fails closed with structured blockers.
    blocked = client.get(_readiness_url(order))
    assert blocked.status_code == 200
    blocked_body = blocked.json()
    assert blocked_body["order_id"] == str(order.id)
    assert blocked_body["ready"] is False
    codes = {blocker["code"] for blocker in blocked_body["blockers"]}
    assert {"revision_required", "blocking_issues_open"} <= codes
    for blocker in blocked_body["blockers"]:
        assert set(blocker) == {
            "code",
            "message",
            "design_file_id",
            "version_id",
        }
        assert blocker["design_file_id"] == str(version.design_file_id)
        assert blocker["version_id"] == str(version.id)

    # Revision request validation.
    assert (
        client.post(
            _revision_url(order),
            {"file_version": str(version.id), "reason": "   "},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 400
    )
    assert (
        client.post(
            _revision_url(order),
            revision_payload,
            format="json",
        ).status_code
        == 400
    )
    assert (
        client.post(
            _revision_url(order),
            {"file_version": str(uuid4()), "reason": "Missing version"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key(),
        ).status_code
        == 404
    )
    other_order = make_raw_order(customer=customer)
    mismatch = client.post(
        _revision_url(other_order),
        {"file_version": str(version.id), "reason": "Wrong order"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert mismatch.status_code == 404
    assert mismatch.json()["error"]["code"] == "prepress_not_found"

    # Forbidden order status rejects revision requests.
    closed_order = make_raw_order(customer=customer)
    _s2, closed_version = upload_file(
        closed_order, process=True, inspect=True
    )
    _set_order_status(closed_order, "completed")
    closed = client.post(
        _revision_url(closed_order),
        {"file_version": str(closed_version.id), "reason": "Closed order"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key(),
    )
    assert closed.status_code == 409
    assert closed.json()["error"]["code"] == "prepress_conflict"

    # Readiness for empty, pending and blocked-status orders.
    empty_order = make_raw_order(customer=customer)
    empty = client.get(_readiness_url(empty_order))
    assert empty.status_code == 200
    assert empty.json()["ready"] is False
    assert empty.json()["blockers"] == [
        {
            "code": "no_design_files",
            "message": "The order has no design files.",
            "design_file_id": None,
            "version_id": None,
        }
    ]
    pending_order = make_raw_order(customer=customer)
    _s3, pending_version = upload_file(
        pending_order, process=False, inspect=False
    )
    pending = client.get(_readiness_url(pending_order))
    assert pending.status_code == 200
    assert {
        blocker["code"] for blocker in pending.json()["blockers"]
    } == {
        "processing_incomplete",
        "inspection_missing",
        "approval_missing",
    }
    assert pending.json()["blockers"][0]["version_id"] == str(
        pending_version.id
    )
    on_hold_order = make_raw_order(customer=customer)
    _s4, hold_version = upload_file(
        on_hold_order, process=True, inspect=True
    )
    prepress_services.approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=on_hold_order.id,
        version_id=hold_version.id,
        approval_text="Approved.",
        idempotency_key=_key("approval"),
    )
    _set_order_status(on_hold_order, "on_hold")
    held = client.get(_readiness_url(on_hold_order))
    assert held.status_code == 200
    assert held.json()["ready"] is False
    assert {b["code"] for b in held.json()["blockers"]} == {
        "order_status_blocked"
    }
    assert approval.status == "active"
