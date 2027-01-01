"""Sprint 5 Files/Prepress API rate-limit tests on PostgreSQL (locmem cache).

Uses the real ScopedRateThrottle / MethodScopedRateThrottle with lowered rates
to prove structured 429 responses, per-user buckets and scope isolation across
all six Sprint 5 scopes.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.core.cache import cache
from rest_framework.throttling import ScopedRateThrottle

from apps.files import services as file_services
from tests.catalog_helpers import unique_suffix
from tests.files_helpers import (
    make_api_client,
    make_customer,
    make_files_staff,
    make_prepress_staff,
    make_raw_order,
    png_bytes,
    upload_file,
)

pytestmark = pytest.mark.django_db

FILES = "/api/v1/files/"
ADMIN_FILES = "/api/v1/files/admin/"
PREPRESS = "/api/v1/prepress/orders/"
ADMIN_PREPRESS = "/api/v1/prepress/admin/"

SCOPES = (
    "files_read",
    "files_upload",
    "files_download",
    "prepress_read",
    "prepress_mutation",
    "prepress_approval",
)


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


def _rates(settings, **overrides):
    rates = dict(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"])
    rates.update(overrides)
    return rates


def _assert_throttled(response):
    assert response.status_code == 429, response.content
    body = response.json()
    assert body["error"]["code"] == "throttled"
    assert response.has_header("Retry-After")
    assert int(response["Retry-After"]) > 0
    text = response.content.decode()
    for forbidden in (
        "storage_key",
        "token_hash",
        "Traceback",
        "psycopg",
        "duplicate key",
    ):
        assert forbidden not in text, forbidden


def _key(prefix="throttle"):
    return f"{prefix}-{unique_suffix()}"


def test_files_prepress_throttle_scopes_are_configured(settings):
    rates = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    for scope in SCOPES:
        assert scope in rates, scope
        assert rates[scope].endswith("/min")


def test_files_read_and_upload_scopes_are_throttled_per_user_and_isolated(
    settings, monkeypatch
):
    customer = make_customer()
    other = make_customer()
    client = make_api_client(customer.user)
    other_client = make_api_client(other.user)
    order = make_raw_order(customer=customer)
    upload_file(order, process=False, inspect=False)

    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        _rates(
            settings,
            files_read="2/min",
            files_upload="1/min",
            files_download="5/min",
        ),
    )
    cache.clear()

    # files_read: list + detail share the same per-user bucket.
    assert client.get(FILES).status_code == 200
    assert client.get(FILES).status_code == 200
    _assert_throttled(client.get(FILES))
    assert other_client.get(FILES).status_code == 200

    # files_upload is a distinct scope shared by session create/chunk/complete.
    create_url = f"{FILES}upload-sessions/"
    first = client.post(
        create_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("create"),
    )
    assert first.status_code == 400, first.content
    assert first.json()["error"]["code"] == "invalid"
    _assert_throttled(
        client.post(
            create_url,
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key("create"),
        )
    )
    _assert_throttled(
        client.put(
            f"{FILES}upload-sessions/{uuid4()}/chunks/0/",
            png_bytes(),
            content_type="application/octet-stream",
        )
    )
    _assert_throttled(
        client.post(
            f"{FILES}upload-sessions/{uuid4()}/complete/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key("complete"),
        )
    )
    other_upload = other_client.post(
        create_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("create"),
    )
    assert other_upload.status_code == 400, other_upload.content

    # Staff routes use the same scopes with separate staff-user buckets.
    viewer = make_files_staff("view_designfile")
    viewer_client = make_api_client(viewer)
    uploader = make_files_staff("upload_designfile")
    uploader_client = make_api_client(uploader)
    assert viewer_client.get(f"{ADMIN_FILES}files/").status_code == 200
    assert viewer_client.get(f"{ADMIN_FILES}files/").status_code == 200
    _assert_throttled(viewer_client.get(f"{ADMIN_FILES}files/"))
    first_staff_upload = uploader_client.post(
        f"{ADMIN_FILES}upload-sessions/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("staff-create"),
    )
    assert first_staff_upload.status_code == 400, first_staff_upload.content
    _assert_throttled(
        uploader_client.post(
            f"{ADMIN_FILES}upload-sessions/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key("staff-create"),
        )
    )


def test_files_download_scope_create_and_consume_are_throttled(
    settings, monkeypatch
):
    customer = make_customer()
    other = make_customer()
    client = make_api_client(customer.user)
    other_client = make_api_client(other.user)
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=False, inspect=False)
    other_order = make_raw_order(customer=other)
    _other_session, other_version = upload_file(
        other_order, process=False, inspect=False
    )
    grant_url = f"{FILES}versions/{version.id}/download-grants/"
    other_grant_url = f"{FILES}versions/{other_version.id}/download-grants/"

    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        _rates(settings, files_download="1/min"),
    )
    cache.clear()

    created = client.post(
        grant_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("grant"),
    )
    assert created.status_code == 201, created.content
    _assert_throttled(
        client.post(
            grant_url,
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key("grant"),
        )
    )
    # Another user has an independent download bucket.
    other_created = other_client.post(
        other_grant_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("grant"),
    )
    assert other_created.status_code == 201, other_created.content

    # Capability consumption uses the same scope but an anonymous IP bucket.
    cache.clear()
    anonymous = make_api_client(None)
    fresh_grant = client.post(
        grant_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("grant"),
    )
    assert fresh_grant.status_code == 201, fresh_grant.content
    download_url = fresh_grant.json()["download_url"]
    consumed = anonymous.get(download_url)
    assert consumed.status_code == 200, consumed.content
    assert b"".join(consumed.streaming_content) == png_bytes()
    for closer in consumed._resource_closers:
        closer()
    consumed._resource_closers.clear()
    _assert_throttled(anonymous.get(download_url))

    # Staff download grants share the scope with separate staff-user buckets.
    cache.clear()
    downloader = make_files_staff("download_designfile")
    downloader_client = make_api_client(downloader)
    staff_url = f"{ADMIN_FILES}versions/{version.id}/download-grants/"
    first_staff = downloader_client.post(
        staff_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("staff-grant"),
    )
    assert first_staff.status_code == 201, first_staff.content
    _assert_throttled(
        downloader_client.post(
            staff_url,
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key("staff-grant"),
        )
    )


def test_prepress_read_and_mutation_scopes_are_throttled(settings, monkeypatch):
    customer = make_customer()
    other = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=True, inspect=True)
    other_order = make_raw_order(customer=other)
    customer_client = make_api_client(customer.user)
    other_client = make_api_client(other.user)

    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        _rates(
            settings,
            prepress_read="2/min",
            prepress_mutation="1/min",
            prepress_approval="5/min",
        ),
    )
    cache.clear()

    inspections_url = f"{PREPRESS}{order.id}/inspections/"
    approvals_url = f"{PREPRESS}{order.id}/file-approvals/"
    assert customer_client.get(inspections_url).status_code == 200
    assert customer_client.get(approvals_url).status_code == 200
    _assert_throttled(customer_client.get(inspections_url))
    assert other_client.get(f"{PREPRESS}{other_order.id}/inspections/").status_code == 200

    # Staff read scope is shared across inspection list/detail and readiness.
    viewer = make_prepress_staff("view_prepressinspection")
    viewer_client = make_api_client(viewer)
    admin_inspections = f"{ADMIN_PREPRESS}orders/{order.id}/inspections/"
    admin_readiness = f"{ADMIN_PREPRESS}orders/{order.id}/production-readiness/"
    assert viewer_client.get(admin_inspections).status_code == 200
    assert viewer_client.get(admin_readiness).status_code == 200
    _assert_throttled(viewer_client.get(admin_inspections))
    other_viewer = make_prepress_staff("view_prepressinspection")
    assert (
        make_api_client(other_viewer).get(admin_inspections).status_code == 200
    )

    # prepress_mutation is shared across inspection/issue/revision/profile writes.
    operator = make_prepress_staff(
        "view_prepressinspection",
        "inspect_file",
        "manage_prepressissue",
        "request_file_revision",
        "view_prepressprofile",
        "manage_prepressprofile",
    )
    operator_client = make_api_client(operator)
    first = operator_client.post(
        admin_inspections,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("inspect"),
    )
    assert first.status_code == 400, first.content
    _assert_throttled(
        operator_client.post(
            f"{ADMIN_PREPRESS}inspections/{uuid4()}/issues/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key("issue"),
        )
    )
    _assert_throttled(
        operator_client.post(
            f"{ADMIN_PREPRESS}orders/{order.id}/request-revision/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key("revision"),
        )
    )
    _assert_throttled(
        operator_client.post(
            f"{ADMIN_PREPRESS}profiles/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key("profile"),
        )
    )
    _assert_throttled(
        operator_client.patch(
            f"{ADMIN_PREPRESS}profiles/{uuid4()}/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key("profile-patch"),
        )
    )

    # Another operator has an independent mutation bucket; reads still work.
    other_operator = make_prepress_staff("inspect_file")
    other_operator_client = make_api_client(other_operator)
    other_first = other_operator_client.post(
        admin_inspections,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("other-inspect"),
    )
    assert other_first.status_code == 400, other_first.content
    assert operator_client.get(admin_inspections).status_code == 200


def test_prepress_approval_scope_is_throttled_separately_from_read(
    settings, monkeypatch
):
    customer = make_customer()
    other = make_customer()
    order = make_raw_order(customer=customer)
    _session, version = upload_file(order, process=True, inspect=True)
    client = make_api_client(customer.user)
    other_client = make_api_client(other.user)
    approvals_url = f"{PREPRESS}{order.id}/file-approvals/"

    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        _rates(
            settings,
            prepress_read="2/min",
            prepress_approval="1/min",
        ),
    )
    cache.clear()

    first = client.post(
        approvals_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("approval"),
    )
    assert first.status_code == 400, first.content
    _assert_throttled(
        client.post(
            approvals_url,
            {
                "file_version": str(version.id),
                "approval_text": "Throttled approval",
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY=_key("approval"),
        )
    )

    # GET on the same endpoint uses prepress_read, which is still available.
    assert client.get(approvals_url).status_code == 200
    assert client.get(approvals_url).status_code == 200
    _assert_throttled(client.get(approvals_url))

    # Another customer has an independent approval bucket.
    other_order = make_raw_order(customer=other)
    other_response = other_client.post(
        f"{PREPRESS}{other_order.id}/file-approvals/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=_key("other-approval"),
    )
    assert other_response.status_code == 400, other_response.content
