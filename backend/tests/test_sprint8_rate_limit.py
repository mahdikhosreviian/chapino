"""Sprint 8 CRM, Notification, Support, Report and Audit rate-limit tests.

Uses the real ScopedRateThrottle / MethodScopedRateThrottle with lowered rates
to prove structured 429 responses, independent user buckets and scope isolation
across all fifteen Sprint 8 scopes.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.core.cache import cache
from rest_framework.throttling import ScopedRateThrottle

from tests.sprint8_helpers import (
    all_audit_staff,
    all_customer_staff,
    all_notification_staff,
    all_report_staff,
    all_support_staff,
    api_client_for,
    key,
    make_customer,
)

pytestmark = pytest.mark.django_db

CUSTOMERS = "/api/v1/customers"
GROUPS = "/api/v1/customer-groups"
ORGANIZATIONS = "/api/v1/organizations"
NOTIFICATIONS = "/api/v1/notifications"
SUPPORT = "/api/v1/support"
REPORTS = "/api/v1/reports"
AUDIT = "/api/v1/admin"

SCOPES = (
    "customers_read",
    "customers_write",
    "organizations_read",
    "organizations_write",
    "notifications_read",
    "notifications_write",
    "notifications_retry",
    "support_read",
    "support_write",
    "support_upload",
    "support_moderation",
    "reports_read",
    "reports_export",
    "reports_download",
    "audit_read",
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


def _tight_rates(settings):
    return _rates(settings, **{scope: "1/min" for scope in SCOPES})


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


def _assert_allowed(response, expected=None):
    assert response.status_code != 429, response.content
    assert response.status_code in (200, 201, 400, 403, 404, 409, 503), (
        response.status_code,
        response.content,
    )
    if expected is not None:
        assert response.status_code == expected, response.content


def test_sprint8_throttle_scopes_are_configured(settings):
    rates = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    for scope in SCOPES:
        assert scope in rates, scope
        assert rates[scope].endswith("/min")
    assert len(set(SCOPES)) == 15


def test_customers_and_organizations_scopes(settings, monkeypatch):
    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings)
    )
    cache.clear()
    actor = all_customer_staff()
    other = all_customer_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)
    target = make_customer()

    # customers_read is shared across staff customer read endpoints.
    assert client.get(f"{CUSTOMERS}/").status_code == 200
    _assert_throttled(client.get(f"{CUSTOMERS}/{target.id}/"))
    # Another user keeps an independent read bucket.
    assert other_client.get(f"{CUSTOMERS}/").status_code == 200

    # Writer actor: write allowed while read bucket stays independent.
    writer = all_customer_staff()
    writer_client = api_client_for(writer)
    first_write = writer_client.post(
        f"{CUSTOMERS}/{target.id}/contacts/", {}, format="json"
    )
    _assert_allowed(first_write, 400)
    assert writer_client.get(f"{CUSTOMERS}/").status_code == 200
    _assert_throttled(writer_client.get(f"{CUSTOMERS}/{target.id}/"))
    # customers_write is shared across all CRM writes.
    _assert_throttled(
        writer_client.post(
            f"{CUSTOMERS}/{target.id}/notes/", {}, format="json"
        )
    )
    _assert_throttled(
        writer_client.patch(
            f"{CUSTOMERS}/{target.id}/", {}, format="json"
        )
    )
    _assert_throttled(
        writer_client.post(
            f"{CUSTOMERS}/{target.id}/tags/", {}, format="json"
        )
    )

    # Self-service reads and writes keep separate scopes per customer user.
    customer = make_customer()
    customer_client = api_client_for(customer.user)
    assert customer_client.get(f"{CUSTOMERS}/me/").status_code == 200
    _assert_throttled(customer_client.get(f"{CUSTOMERS}/me/addresses/"))
    first_self_write = customer_client.post(
        f"{CUSTOMERS}/me/contacts/", {}, format="json"
    )
    _assert_allowed(first_self_write, 400)
    _assert_throttled(
        customer_client.post(
            f"{CUSTOMERS}/me/contacts/", {}, format="json"
        )
    )
    another_customer = make_customer()
    assert (
        api_client_for(another_customer.user).get(f"{CUSTOMERS}/me/").status_code
        == 200
    )

    # organizations_read shared across staff organization reads.
    cache.clear()
    org_reader = all_customer_staff()
    org_other = all_customer_staff()
    org_client = api_client_for(org_reader)
    org_other_client = api_client_for(org_other)
    assert org_client.get(f"{ORGANIZATIONS}/").status_code == 200
    _assert_throttled(org_client.get(f"{ORGANIZATIONS}/roles/"))
    assert org_other_client.get(f"{ORGANIZATIONS}/").status_code == 200

    # organizations_write independent from organizations_read.
    org_writer = all_customer_staff()
    org_writer_client = api_client_for(org_writer)
    first_org = org_writer_client.post(
        f"{ORGANIZATIONS}/", {}, format="json"
    )
    _assert_allowed(first_org, 400)
    assert org_writer_client.get(f"{ORGANIZATIONS}/").status_code == 200
    _assert_throttled(
        org_writer_client.post(f"{ORGANIZATIONS}/", {}, format="json")
    )
    _assert_throttled(
        org_writer_client.patch(
            f"{ORGANIZATIONS}/{uuid4()}/", {}, format="json"
        )
    )
    _assert_throttled(
        org_writer_client.post(
            f"{ORGANIZATIONS}/{uuid4()}/members/", {}, format="json"
        )
    )
    # Another staff writer keeps an independent write bucket.
    other_org_writer = api_client_for(all_customer_staff())
    _assert_allowed(
        other_org_writer.post(f"{ORGANIZATIONS}/", {}, format="json"), 400
    )

    # Customer self organization endpoints share organizations_read per user.
    self_org_customer = make_customer()
    self_org_client = api_client_for(self_org_customer.user)
    assert (
        self_org_client.get(f"{CUSTOMERS}/me/organizations/").status_code
        == 200
    )
    _assert_throttled(
        self_org_client.get(
            f"{CUSTOMERS}/me/organizations/{uuid4()}/members/"
        )
    )
    assert (
        api_client_for(make_customer().user)
        .get(f"{CUSTOMERS}/me/organizations/")
        .status_code
        == 200
    )

    # customer-groups existing staff endpoints keep working under tight
    # Sprint 8 scopes (no Sprint 8 throttle scope applies to them).
    assert org_other_client.get(f"{GROUPS}/").status_code == 200


def test_notifications_scopes(settings, monkeypatch):
    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings)
    )
    cache.clear()
    actor = all_notification_staff()
    other = all_notification_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # notifications_read shared across admin read endpoints.
    assert client.get(f"{NOTIFICATIONS}/admin/templates/").status_code == 200
    _assert_throttled(client.get(f"{NOTIFICATIONS}/admin/deliveries/"))
    _assert_throttled(client.get(f"{NOTIFICATIONS}/admin/providers/"))
    assert other_client.get(f"{NOTIFICATIONS}/admin/templates/").status_code == 200

    # notifications_write shared across staff writes, independent of reads.
    writer = all_notification_staff()
    writer_client = api_client_for(writer)
    first_write = writer_client.post(
        f"{NOTIFICATIONS}/admin/templates/", {}, format="json"
    )
    _assert_allowed(first_write, 400)
    assert writer_client.get(f"{NOTIFICATIONS}/admin/templates/").status_code == 200
    _assert_throttled(
        writer_client.post(
            f"{NOTIFICATIONS}/admin/templates/", {}, format="json"
        )
    )
    _assert_throttled(
        writer_client.post(
            f"{NOTIFICATIONS}/admin/providers/", {}, format="json"
        )
    )
    _assert_throttled(
        writer_client.patch(
            f"{NOTIFICATIONS}/admin/providers/{uuid4()}/",
            {},
            format="json",
        )
    )
    _assert_throttled(
        writer_client.delete(
            f"{NOTIFICATIONS}/admin/templates/{uuid4()}/"
        )
    )
    other_writer = api_client_for(all_notification_staff())
    _assert_allowed(
        other_writer.post(
            f"{NOTIFICATIONS}/admin/templates/", {}, format="json"
        ),
        400,
    )

    # notifications_retry independent from notifications_read/write.
    retrier = all_notification_staff()
    retry_client = api_client_for(retrier)
    first_retry = retry_client.post(
        f"{NOTIFICATIONS}/admin/deliveries/{uuid4()}/retry/",
        {},
        format="json",
    )
    _assert_allowed(first_retry, 404)
    assert retry_client.get(f"{NOTIFICATIONS}/admin/templates/").status_code == 200
    _assert_throttled(
        retry_client.post(
            f"{NOTIFICATIONS}/admin/deliveries/{uuid4()}/retry/",
            {},
            format="json",
        )
    )
    _assert_allowed(
        retry_client.post(
            f"{NOTIFICATIONS}/admin/templates/", {}, format="json"
        ),
        400,
    )

    # Customer inbox: read/write scopes shared per user.
    customer = make_customer()
    customer_client = api_client_for(customer.user)
    assert customer_client.get(f"{NOTIFICATIONS}/").status_code == 200
    _assert_throttled(
        customer_client.get(f"{NOTIFICATIONS}/unread-count/")
    )
    assert customer_client.post(f"{NOTIFICATIONS}/read-all/").status_code == 200
    _assert_throttled(
        customer_client.put(
            f"{NOTIFICATIONS}/preferences/",
            {"channel": "in_app", "is_enabled": True},
            format="json",
        )
    )
    _assert_throttled(
        customer_client.post(
            f"{NOTIFICATIONS}/preferences/",
            {"channel": "sms", "is_enabled": True},
            format="json",
        )
    )
    _assert_throttled(
        customer_client.get(f"{NOTIFICATIONS}/preferences/")
    )
    other_customer_client = api_client_for(make_customer().user)
    assert other_customer_client.get(f"{NOTIFICATIONS}/").status_code == 200
    assert (
        other_customer_client.post(f"{NOTIFICATIONS}/read-all/").status_code
        == 200
    )

    # Customer read/write buckets are independent for the same customer.
    customer_two = make_customer()
    two_client = api_client_for(customer_two.user)
    assert (
        two_client.post(f"{NOTIFICATIONS}/read-all/").status_code == 200
    )
    _assert_throttled(two_client.post(f"{NOTIFICATIONS}/read-all/"))
    assert two_client.get(f"{NOTIFICATIONS}/").status_code == 200


def test_support_scopes(settings, monkeypatch):
    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings)
    )
    cache.clear()
    staff = all_support_staff()
    other_staff = all_support_staff()
    client = api_client_for(staff)
    other_client = api_client_for(other_staff)

    # support_read shared across staff support reads.
    assert client.get(f"{SUPPORT}/admin/tickets/").status_code == 200
    _assert_throttled(client.get(f"{SUPPORT}/admin/conversations/"))
    _assert_throttled(client.get(f"{SUPPORT}/admin/moderation/"))
    assert (
        other_client.get(f"{SUPPORT}/admin/tickets/").status_code == 200
    )

    # support_write shared across staff ticket/conversation writes.
    writer = all_support_staff()
    writer_client = api_client_for(writer)
    _assert_allowed(
        writer_client.patch(
            f"{SUPPORT}/admin/tickets/{uuid4()}/", {}, format="json"
        ),
        404,
    )
    assert (
        writer_client.get(f"{SUPPORT}/admin/tickets/").status_code == 200
    )
    _assert_throttled(
        writer_client.post(
            f"{SUPPORT}/admin/tickets/{uuid4()}/messages/",
            {},
            format="json",
        )
    )
    _assert_throttled(
        writer_client.patch(
            f"{SUPPORT}/admin/conversations/{uuid4()}/",
            {},
            format="json",
        )
    )
    _assert_throttled(
        writer_client.post(
            f"{SUPPORT}/admin/conversations/{uuid4()}/messages/",
            {},
            format="json",
        )
    )

    # support_moderation independent from support_read/write.
    moderator = all_support_staff()
    mod_client = api_client_for(moderator)
    assert (mod_client.get(f"{SUPPORT}/admin/tickets/").status_code == 200)
    first_action = mod_client.post(
        f"{SUPPORT}/admin/moderation/actions/", {}, format="json"
    )
    _assert_allowed(first_action, 400)
    _assert_throttled(
        mod_client.post(
            f"{SUPPORT}/admin/moderation/actions/", {}, format="json"
        )
    )
    _assert_allowed(
        mod_client.post(
            f"{SUPPORT}/admin/tickets/{uuid4()}/messages/",
            {},
            format="json",
        ),
        404,
    )

    # Customer tickets/conversations share support_read and support_write.
    customer = make_customer()
    customer_client = api_client_for(customer.user)
    assert customer_client.get(f"{SUPPORT}/tickets/").status_code == 200
    _assert_throttled(customer_client.get(f"{SUPPORT}/conversations/"))
    first_ticket = customer_client.post(
        f"{SUPPORT}/tickets/", {}, format="json"
    )
    _assert_allowed(first_ticket, 400)
    _assert_throttled(
        customer_client.post(f"{SUPPORT}/conversations/", {}, format="json")
    )
    _assert_throttled(
        customer_client.post(
            f"{SUPPORT}/tickets/{uuid4()}/messages/", {}, format="json"
        )
    )
    _assert_throttled(
        customer_client.post(f"{SUPPORT}/moderation/reports/", {}, format="json")
    )
    assert (
        api_client_for(make_customer().user)
        .get(f"{SUPPORT}/tickets/")
        .status_code
        == 200
    )

    # Attachment upload uses support_upload, independent of read/write.
    uploader = make_customer()
    upload_client = api_client_for(uploader.user)
    first_upload = upload_client.post(
        f"{SUPPORT}/messages/{uuid4()}/attachments/", {}, format="multipart"
    )
    _assert_allowed(first_upload, 400)
    assert upload_client.get(f"{SUPPORT}/tickets/").status_code == 200
    _assert_throttled(
        upload_client.post(
            f"{SUPPORT}/messages/{uuid4()}/attachments/",
            {},
            format="multipart",
        )
    )
    _assert_allowed(
        upload_client.post(f"{SUPPORT}/tickets/", {}, format="json"), 400
    )

    # Attachment download shares support_read with other read endpoints.
    downloader = make_customer()
    download_client = api_client_for(downloader.user)
    first_download = download_client.get(
        f"{SUPPORT}/attachments/{uuid4()}/download/"
    )
    _assert_allowed(first_download, 404)
    _assert_throttled(download_client.get(f"{SUPPORT}/tickets/"))
    _assert_allowed(
        download_client.post(
            f"{SUPPORT}/moderation/reports/", {}, format="json"
        ),
        400,
    )


def test_reports_scopes(settings, monkeypatch):
    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings)
    )
    cache.clear()
    staff = all_report_staff()
    other = all_report_staff()
    client = api_client_for(staff)
    other_client = api_client_for(other)

    # reports_read shared across catalog, report detail, exports list.
    assert client.get(f"{REPORTS}/admin/").status_code == 200
    _assert_throttled(client.get(f"{REPORTS}/admin/exports/"))
    _assert_throttled(client.get(f"{REPORTS}/admin/orders_overview/"))
    assert other_client.get(f"{REPORTS}/admin/").status_code == 200

    # reports_export independent of reports_read.
    exporter = all_report_staff()
    export_client = api_client_for(exporter)
    first_export = export_client.post(
        f"{REPORTS}/admin/exports/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-export"),
    )
    _assert_allowed(first_export, 400)
    assert export_client.get(f"{REPORTS}/admin/").status_code == 200
    _assert_throttled(
        export_client.post(
            f"{REPORTS}/admin/exports/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-export-2"),
        )
    )
    other_export_client = api_client_for(all_report_staff())
    _assert_allowed(
        other_export_client.post(
            f"{REPORTS}/admin/exports/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-export-other"),
        ),
        400,
    )

    # reports_download independent of reports_read/export.
    downloader = all_report_staff()
    download_client = api_client_for(downloader)
    first_download = download_client.get(
        f"{REPORTS}/admin/exports/{uuid4()}/download/"
    )
    _assert_allowed(first_download, 404)
    assert download_client.get(f"{REPORTS}/admin/").status_code == 200
    _assert_throttled(
        download_client.get(f"{REPORTS}/admin/exports/{uuid4()}/download/")
    )
    _assert_allowed(
        download_client.post(
            f"{REPORTS}/admin/exports/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-export-after-download"),
        ),
        400,
    )

    # Customer report endpoints share reports_read per user.
    customer = make_customer()
    customer_client = api_client_for(customer.user)
    assert (
        customer_client.get(f"{REPORTS}/customer/orders/").status_code == 200
    )
    _assert_throttled(
        customer_client.get(f"{REPORTS}/customer/payments/")
    )
    _assert_throttled(
        customer_client.get(f"{REPORTS}/customer/invoices/")
    )
    assert (
        api_client_for(make_customer().user)
        .get(f"{REPORTS}/customer/orders/")
        .status_code
        == 200
    )


def test_audit_read_scope(settings, monkeypatch):
    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings)
    )
    cache.clear()
    staff = all_audit_staff()
    other = all_audit_staff()
    client = api_client_for(staff)
    other_client = api_client_for(other)

    # audit_read shared across all three audit log query endpoints.
    assert client.get(f"{AUDIT}/audit-logs/").status_code == 200
    _assert_throttled(client.get(f"{AUDIT}/security-events/"))
    _assert_throttled(client.get(f"{AUDIT}/data-access-logs/"))
    assert other_client.get(f"{AUDIT}/data-access-logs/").status_code == 200

    # Detail views share audit_read too.
    detail_staff = all_audit_staff()
    detail_client = api_client_for(detail_staff)
    first_detail = detail_client.get(
        f"{AUDIT}/security-events/{uuid4()}/"
    )
    _assert_allowed(first_detail, 404)
    _assert_throttled(detail_client.get(f"{AUDIT}/audit-logs/"))
    assert (
        api_client_for(all_audit_staff())
        .get(f"{AUDIT}/audit-logs/")
        .status_code
        == 200
    )
