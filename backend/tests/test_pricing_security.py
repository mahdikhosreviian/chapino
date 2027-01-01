"""Phase 5 security and hardening tests at the pricing API boundary.

Focuses on cross-cutting guarantees that complement the Phase 4 endpoint
matrices: request-ID sanitization, malicious JSON payloads, configuration
database error masking, exact permission separation, response redaction and
append-only audit safety. All fixtures are synthetic.
"""

from __future__ import annotations

import json
import uuid

import pytest
from django.db import DatabaseError, IntegrityError
from django.db.models.deletion import ProtectedError

from apps.audit.models import AuditLog
from apps.pricing.models import (
    PriceQuote,
    PriceQuoteRequest,
    PricingServiceCode,
    QuoteRequestStatus,
    QuoteStatus,
)
from tests.catalog_helpers import make_product
from tests.pricing_api_helpers import (
    INTERNAL_LABEL,
    SECRET_MARKER,
    api_client_for,
    grant_all_pricing_permissions,
    make_pricing_staff,
    make_published_catalog,
    post_quote_issue,
    quote_issue_body,
)
from tests.pricing_helpers import make_customer, make_service_code
from tests.utils import authenticate

pytestmark = pytest.mark.django_db

ADMIN = "/api/v1/pricing/admin/"
STAFF_QUOTES = f"{ADMIN}quotes/"
STAFF_REQUESTS = f"{ADMIN}quote-requests/"
SERVICE_CODES = f"{ADMIN}service-codes/"
CUSTOMER_QUOTES = "/api/v1/pricing/quotes/"
CUSTOMER_REQUESTS = "/api/v1/pricing/quote-requests/"

FORBIDDEN_RESPONSE_TOKENS = (
    SECRET_MARKER,
    INTERNAL_LABEL,
    "internal_breakdown",
    "internal_notes",
    '"snapshot"',
    "Traceback",
    "psycopg",
    "duplicate key",
    "SELECT ",
)


def _assert_no_leak(response, *, extra=()):
    text = response.content.decode()
    for token in (*FORBIDDEN_RESPONSE_TOKENS, *extra):
        assert token not in text, token


def _request_id_audit_count():
    return AuditLog.objects.count()


def test_request_id_header_is_sanitized_and_correlated_in_errors(api_client):
    staff = make_pricing_staff("view_pricequote")
    client = api_client_for(staff)
    missing_url = f"{STAFF_QUOTES}{uuid.uuid4()}/"

    valid = client.get(missing_url, HTTP_X_REQUEST_ID="trace.ABC_123-xyz")
    assert valid.status_code == 404
    assert valid["X-Request-ID"] == "trace.ABC_123-xyz"
    assert valid.json()["error"]["request_id"] == "trace.ABC_123-xyz"
    assert valid.json()["error"]["code"] == "not_found"

    for hostile in (
        "bad value with spaces",
        "x" * 65,
        "<script>alert(1)</script>",
        "../../etc/passwd",
        "id;drop table",
        "",
    ):
        response = client.get(missing_url, HTTP_X_REQUEST_ID=hostile)
        generated = response["X-Request-ID"]
        assert response.status_code == 404
        assert generated != hostile
        assert len(generated) <= 64
        node = uuid.UUID(generated)
        assert str(node) == generated
        assert response.json()["error"]["request_id"] == generated
        assert hostile not in response.content.decode() if hostile else True
        _assert_no_leak(response)


def test_malformed_and_non_finite_json_values_are_rejected_safely(api_client):
    product, _rule, _version = make_published_catalog()
    customer = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    client = api_client_for(issuer)

    def raw_post(body: str):
        return client.post(
            STAFF_QUOTES,
            data=body,
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="security-raw-json-key",
        )

    malformed = [
        "not-json",
        '{"customer":',
        json.dumps(quote_issue_body(product, customer)).replace('"1"', "NaN"),
        json.dumps(quote_issue_body(product, customer)).replace('"1"', "Infinity"),
        json.dumps(quote_issue_body(product, customer)).replace('"1"', "-Infinity"),
        json.dumps(quote_issue_body(product, customer)).replace('"1"', "1e999"),
        json.dumps(quote_issue_body(product, customer)).replace('"1"', "0.5"),
        json.dumps(quote_issue_body(product, customer)).replace('"1"', "true"),
        json.dumps(quote_issue_body(product, customer)).replace('"1"', "1" + "0" * 40),
    ]
    for body in malformed:
        response = raw_post(body)
        assert response.status_code == 400, (body[:80], response.content)
        assert response.json()["error"]["code"] in {"parse_error", "invalid"}
        _assert_no_leak(response)
    assert PriceQuote.objects.count() == 0

    tampered = quote_issue_body(product, customer)
    tampered["grand_total_toman"] = 1
    tampered["internal_notes"] = "leak"
    tampered["items"][0]["unit_price_toman"] = 1
    tampered["items"][0]["attributes"] = {"breakdown": 1}
    response = client.post(
        STAFF_QUOTES,
        tampered,
        format="json",
        HTTP_IDEMPOTENCY_KEY="security-tampered-key",
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid"
    assert {"grand_total_toman", "internal_notes"} <= set(
        response.json()["error"]["details"]
    )
    tampered_text = response.content.decode()
    for token in (SECRET_MARKER, INTERNAL_LABEL, "Traceback", "psycopg"):
        assert token not in tampered_text
    assert "unit_price_toman" not in response.json()["error"]["message"]
    assert PriceQuote.objects.count() == 0

    # The same amount cannot be smuggled through customer quote requests.
    authenticate(api_client, customer.user)
    smuggled = api_client.post(
        CUSTOMER_REQUESTS,
        {
            "product": str(product.id),
            "requested_attributes": {"total": "1", "unit_price": "1"},
            "notes": "tamper",
            "request_id": "req-security-smuggle",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="security-request-key",
    )
    assert smuggled.status_code == 400
    _assert_no_leak(smuggled)
    assert PriceQuoteRequest.objects.count() == 0


def test_configuration_database_failures_are_masked_at_api_boundary(api_client, monkeypatch):
    writer = make_pricing_staff("add_pricingservicecode")
    client = api_client_for(writer)
    payload = {"code": "phase5-masked-code", "label": "Masked code"}
    before = _request_id_audit_count()

    def integrity_boom(self, *args, **kwargs):
        raise IntegrityError(
            "duplicate key value violates unique constraint SECRET-SQL-DETAIL"
        )

    monkeypatch.setattr(PricingServiceCode, "save", integrity_boom)
    integrity = client.post(
        SERVICE_CODES,
        payload,
        format="json",
        HTTP_X_REQUEST_ID="trace-config-integrity",
    )
    assert integrity.status_code == 409
    assert integrity.json()["error"]["code"] == "pricing_configuration_conflict"
    assert integrity.json()["error"]["request_id"] == "trace-config-integrity"
    _assert_no_leak(integrity, extra=("SECRET-SQL-DETAIL",))
    assert _request_id_audit_count() == before
    assert not PricingServiceCode.objects.filter(code="phase5-masked-code").exists()
    monkeypatch.undo()

    def database_boom(self, *args, **kwargs):
        raise DatabaseError("SELECT * FROM pricing_private_table WHERE password='x'")

    monkeypatch.setattr(PricingServiceCode, "save", database_boom)
    database = client.post(
        SERVICE_CODES,
        payload,
        format="json",
    )
    assert database.status_code == 409
    assert database.json()["error"]["code"] == "pricing_configuration_error"
    _assert_no_leak(database, extra=("pricing_private_table", "password"))
    assert _request_id_audit_count() == before
    assert not PricingServiceCode.objects.filter(code="phase5-masked-code").exists()
    monkeypatch.undo()

    existing = make_service_code(code="phase5-protected-code")
    deleter = make_pricing_staff("delete_pricingservicecode")
    deleter_client = api_client_for(deleter)

    def protected_boom(self, *args, **kwargs):
        raise ProtectedError("cannot delete referenced SECRET-FK-NAME", set())

    monkeypatch.setattr(PricingServiceCode, "delete", protected_boom)
    protected = deleter_client.delete(f"{SERVICE_CODES}{existing.id}/")
    assert protected.status_code == 409
    assert protected.json()["error"]["code"] == "pricing_item_in_use"
    _assert_no_leak(protected, extra=("SECRET-FK-NAME", "cannot delete"))
    assert PricingServiceCode.objects.filter(pk=existing.pk).exists()
    assert _request_id_audit_count() == before


def test_exact_permissions_separate_accept_override_and_request_review(api_client):
    product, _rule, _version = make_published_catalog()
    customer = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    issuer_client = api_client_for(issuer)

    def issue(key):
        response = post_quote_issue(
            issuer_client,
            product,
            customer,
            key=key,
            request_id=f"req-{key}",
        )
        assert response.status_code == 201, response.content
        return response.json()

    quote_accept = issue("security-accept-issue-key")
    override_only = api_client_for(make_pricing_staff("manual_override_pricequote"))
    denied_accept = override_only.post(
        f"{STAFF_QUOTES}{quote_accept['id']}/accept/",
        {"request_id": "req-denied-accept"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="security-denied-accept-key",
    )
    assert denied_accept.status_code == 403
    assert denied_accept.json()["error"]["code"] == "permission_denied"
    _assert_no_leak(denied_accept)

    change_only = api_client_for(make_pricing_staff("change_pricequote"))
    quote_override = issue("security-override-issue-key")
    denied_override = change_only.post(
        f"{STAFF_QUOTES}{quote_override['id']}/override/",
        {
            "new_grand_total_toman": 1500,
            "reason": "permission separation probe",
            "expected_snapshot_hash": quote_override["snapshot_hash"],
            "request_id": "req-denied-override",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="security-denied-override-key",
    )
    assert denied_override.status_code == 403
    assert denied_override.json()["error"]["code"] == "permission_denied"
    assert PriceQuote.objects.filter(pk=quote_override["id"], status=QuoteStatus.ISSUED).exists()

    pending = PriceQuoteRequest.objects.create(customer=customer, product=product)
    for action, payload in (
        ("reject", {"reason": "not allowed"}),
        ("issue", {"quantity": "1"}),
    ):
        denied = change_only.post(
            f"{STAFF_REQUESTS}{pending.id}/{action}/",
            payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY=f"security-request-{action}-denied",
        )
        assert denied.status_code == 403, (action, denied.content)
        assert denied.json()["error"]["code"] == "permission_denied"
        _assert_no_leak(denied)
    pending.refresh_from_db()
    assert pending.status == QuoteRequestStatus.SUBMITTED

    reviewer = api_client_for(make_pricing_staff("change_pricequoterequest"))
    rejected = reviewer.post(
        f"{STAFF_REQUESTS}{pending.id}/reject/",
        {"reason": "synthetic rejection by exact reviewer permission"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="security-reviewer-reject-key",
    )
    assert rejected.status_code == 200, rejected.content
    assert rejected.json()["status"] == QuoteRequestStatus.REJECTED

    # Customers and non-customer staff are kept out of the opposite surface.
    customer_client = api_client_for(customer.user)
    assert customer_client.get(STAFF_QUOTES).status_code == 403
    assert customer_client.get(SERVICE_CODES).status_code == 403
    assert (
        customer_client.post(
            f"{STAFF_QUOTES}{quote_override['id']}/accept/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY="security-customer-staff-deny",
        ).status_code
        == 403
    )
    staff_without_customer_profile = api_client_for(make_pricing_staff("view_pricequote"))
    assert staff_without_customer_profile.get(CUSTOMER_QUOTES).status_code == 403
    assert staff_without_customer_profile.get(CUSTOMER_REQUESTS).status_code == 403

    customer_with_all_perms = make_customer()
    grant_all_pricing_permissions(customer_with_all_perms.user)
    over_privileged_customer = api_client_for(customer_with_all_perms.user)
    assert over_privileged_customer.get(STAFF_QUOTES).status_code == 403
    assert (
        over_privileged_customer.post(
            STAFF_QUOTES,
            quote_issue_body(product, customer, request_id="req-customer-staff-deny"),
            format="json",
            HTTP_IDEMPOTENCY_KEY="security-overpriv-issue-key",
        ).status_code
        == 403
    )


def test_audit_and_internal_fields_remain_safe_through_quote_lifecycle(api_client):
    product, _rule, _version = make_published_catalog()
    customer = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    issuer_client = api_client_for(issuer)
    issued = post_quote_issue(
        issuer_client,
        product,
        customer,
        key="security-audit-issue-key",
        request_id="req-security-audit-issue",
    )
    assert issued.status_code == 201, issued.content
    quote_id = issued.json()["id"]
    assert SECRET_MARKER not in issued.content.decode()
    assert INTERNAL_LABEL not in issued.content.decode()

    overrider = make_pricing_staff("manual_override_pricequote")
    overridden = api_client_for(overrider).post(
        f"{STAFF_QUOTES}{quote_id}/override/",
        {
            "new_grand_total_toman": 1500,
            "reason": "synthetic security audit trail",
            "expected_snapshot_hash": issued.json()["snapshot_hash"],
            "request_id": "req-security-audit-override",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="security-audit-override-key",
    )
    assert overridden.status_code == 200, overridden.content
    assert SECRET_MARKER not in overridden.content.decode()

    audit_rows = list(AuditLog.objects.all())
    assert {row.action for row in audit_rows} >= {
        "pricing.quote.issued",
        "pricing.quote.overridden",
    }
    blob = json.dumps(
        [
            {
                "action": row.action,
                "reason": row.reason,
                "before": row.before_state,
                "after": row.after_state,
                "request_id": row.request_id,
            }
            for row in audit_rows
        ],
        ensure_ascii=True,
        sort_keys=True,
    )
    for forbidden in (
        SECRET_MARKER,
        INTERNAL_LABEL,
        "internal_notes",
        "password",
        "StrongPass123!",
        "authorization",
        "token",
    ):
        assert forbidden not in blob, forbidden
    for row in audit_rows:
        assert SECRET_MARKER not in row.reason

    customer_quote = api_client_for(customer.user).get(f"{CUSTOMER_QUOTES}{quote_id}/")
    assert customer_quote.status_code == 200
    _assert_no_leak(customer_quote)
    assert customer_quote.json()["status"] == QuoteStatus.SUPERSEDED
    assert customer_quote.json()["grand_total_toman"] == 1300
    assert customer_quote.json()["adjustments_total_toman"] == 0
