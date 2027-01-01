"""Phase 5 regression tests for snapshot immutability and tariff resolution.

Covers the binding contract that issued quotes never recalculate after later
tariff or catalog changes, that effective windows are half-open and selected at
the quoting instant, and that published schema drift fails closed for new
calculations while old snapshots stay readable and acceptable.
"""

from __future__ import annotations

import copy
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.catalog.models import ProductProductionMethod
from apps.pricing.calculation import (
    QuoteItemInput,
    calculate_quote,
    verify_quote_integrity,
)
from apps.pricing.errors import (
    InvalidPricingTarget,
    PricingInputMismatch,
    PricingRuleNotFound,
    PricingSchemaChanged,
)
from apps.pricing.models import (
    PriceQuoteRequest,
    PricingCondition,
    QuoteStatus,
)
from apps.pricing.selectors import resolve_published_version
from apps.pricing.services import (
    issue_quote,
    publish_version,
    retire_version,
    submit_quote_request,
)
from tests.catalog_helpers import make_method, make_product
from tests.pricing_api_helpers import (
    INTERNAL_LABEL,
    SECRET_MARKER,
    api_client_for,
    make_pricing_staff,
    make_published_catalog,
    post_quote_issue,
)
from tests.pricing_helpers import (
    grant_publisher,
    make_actor,
    make_attribute,
    make_component,
    make_customer,
    make_rule,
    make_version,
)

pytestmark = pytest.mark.django_db

CUSTOMER_QUOTES = "/api/v1/pricing/quotes/"


def _issue(product, customer, issuer, key):
    return issue_quote(
        actor=issuer,
        customer=customer,
        items=[QuoteItemInput(product=product, quantity=1)],
        idempotency_key=key,
        request_id=f"req-{key}",
    )


def test_tariff_replacement_preserves_issued_quote_and_uses_new_version():
    product = make_product()
    customer = make_customer()
    issuer = make_actor()
    publisher = grant_publisher(make_actor())
    rule = make_rule(product=product)

    version_a = make_version(
        rule,
        version_number=1,
        effective_from=timezone.now() - timedelta(days=2),
        base_price_toman=1000,
        minimum_charge_toman=800,
    )
    make_component(
        version_a,
        "supplier-cost",
        component_type="outsourced_supplier",
        pricing_basis="fixed",
        rate_amount=Decimal("250"),
        is_customer_visible=False,
        internal_notes=SECRET_MARKER,
    )
    make_component(
        version_a,
        "design-fee",
        component_type="design",
        pricing_basis="fixed",
        rate_amount=Decimal("50"),
        is_customer_visible=True,
    )
    publish_version(version_a.id, actor=publisher, request_id="req-reg-pub-a")

    quote_a = _issue(product, customer, issuer, "reg-tariff-a-key-01")
    assert quote_a.grand_total_toman == 1300
    snapshot_before = copy.deepcopy(quote_a.snapshot)
    hash_before = quote_a.snapshot_hash
    totals_before = (
        quote_a.subtotal_toman,
        quote_a.adjustments_total_toman,
        quote_a.grand_total_toman,
    )
    timing_before = (quote_a.valid_from, quote_a.valid_until)
    quote_number_before = quote_a.quote_number
    source_line = quote_a.items.get()
    internal_before = copy.deepcopy(source_line.internal_breakdown)
    link_before = source_line.applied_rule_version_links.get().rule_version_id
    assert link_before == version_a.id

    retired = retire_version(
        version_a.id,
        actor=publisher,
        reason="synthetic tariff replacement",
        request_id="req-reg-retire-a",
    )
    assert retired.pk == version_a.id

    version_b = make_version(
        rule,
        version_number=2,
        effective_from=timezone.now() - timedelta(hours=1),
        base_price_toman=2000,
        minimum_charge_toman=1000,
    )
    make_component(
        version_b,
        "supplier-cost-b",
        component_type="outsourced_supplier",
        pricing_basis="fixed",
        rate_amount=Decimal("400"),
        is_customer_visible=False,
        internal_notes=SECRET_MARKER,
    )
    make_component(
        version_b,
        "design-fee-b",
        component_type="design",
        pricing_basis="fixed",
        rate_amount=Decimal("100"),
        is_customer_visible=True,
    )
    publish_version(version_b.id, actor=publisher, request_id="req-reg-pub-b")

    quote_a.refresh_from_db()
    assert quote_a.snapshot == snapshot_before
    assert quote_a.snapshot_hash == hash_before
    assert (
        quote_a.subtotal_toman,
        quote_a.adjustments_total_toman,
        quote_a.grand_total_toman,
    ) == totals_before
    assert (quote_a.valid_from, quote_a.valid_until) == timing_before
    assert quote_a.quote_number == quote_number_before
    assert quote_a.status == QuoteStatus.ISSUED
    source_line.refresh_from_db()
    assert source_line.internal_breakdown == internal_before
    assert (
        source_line.applied_rule_version_links.get().rule_version_id
        == version_a.id
    )
    verify_quote_integrity(quote_a)

    quote_b = _issue(product, customer, issuer, "reg-tariff-b-key-01")
    assert quote_b.grand_total_toman == 2500
    assert quote_b.snapshot_hash != quote_a.snapshot_hash
    assert (
        quote_b.items.get().applied_rule_version_links.get().rule_version_id
        == version_b.id
    )
    assert quote_b.snapshot["items"][0]["line_total_toman"] == 2500

    replayed = _issue(product, customer, issuer, "reg-tariff-a-key-01")
    assert replayed.pk == quote_a.pk
    assert replayed.snapshot == snapshot_before
    assert replayed.snapshot_hash == hash_before

    from apps.pricing.services import accept_quote

    accepted = accept_quote(
        quote_a.id,
        actor=customer.user,
        idempotency_key="reg-tariff-a-accept-key",
        request_id="req-reg-a-accept",
    )
    assert accepted.pk == quote_a.id
    assert accepted.status == QuoteStatus.ACCEPTED
    assert accepted.grand_total_toman == 1300
    assert accepted.snapshot == snapshot_before
    assert accepted.snapshot_hash == hash_before


def test_effective_windows_are_half_open_and_select_version_at_instant():
    product = make_product()
    customer = make_customer()
    publisher = grant_publisher(make_actor())
    issuer = make_actor()
    rule = make_rule(product=product)
    now = timezone.now()

    past = make_version(
        rule,
        version_number=1,
        effective_from=now - timedelta(days=10),
        effective_to=now - timedelta(days=5),
        base_price_toman=700,
    )
    current = make_version(
        rule,
        version_number=2,
        effective_from=now - timedelta(days=1),
        effective_to=now + timedelta(days=2),
        base_price_toman=1000,
    )
    future = make_version(
        rule,
        version_number=3,
        effective_from=now + timedelta(days=2),
        effective_to=now + timedelta(days=4),
        base_price_toman=1400,
    )
    for index, version in enumerate((past, current, future), start=1):
        publish_version(
            version.id,
            actor=publisher,
            request_id=f"req-reg-window-pub-{index}",
        )

    quote = _issue(product, customer, issuer, "reg-window-current-key")
    assert quote.grand_total_toman == 1000
    assert (
        quote.items.get().applied_rule_version_links.get().rule_version_id
        == current.id
    )

    group = customer.group
    assert (
        resolve_published_version(
            product=product,
            customer_group=group,
            at=past.effective_from,
        ).id
        == past.id
    )
    assert (
        resolve_published_version(
            product=product,
            customer_group=group,
            at=current.effective_from,
        ).id
        == current.id
    )
    assert (
        resolve_published_version(
            product=product,
            customer_group=group,
            at=current.effective_to - timedelta(microseconds=1),
        ).id
        == current.id
    )
    assert (
        resolve_published_version(
            product=product,
            customer_group=group,
            at=current.effective_to,
        ).id
        == future.id
    )
    assert (
        resolve_published_version(
            product=product,
            customer_group=group,
            at=future.effective_from + timedelta(hours=1),
        ).id
        == future.id
    )
    with pytest.raises(PricingRuleNotFound):
        resolve_published_version(
            product=product,
            customer_group=group,
            at=future.effective_to,
        )

    later_calc = calculate_quote(
        customer=customer,
        items=[QuoteItemInput(product=product, quantity=1)],
        at=future.effective_from + timedelta(hours=1),
        valid_from=future.effective_from + timedelta(hours=1),
        valid_until=future.effective_from + timedelta(hours=2),
        request_id="req-reg-window-future",
    )
    assert later_calc.grand_total_toman == 1400


def test_catalog_schema_drift_fails_closed_for_new_quotes_not_old_snapshots():
    product = make_product()
    customer = make_customer()
    issuer = make_actor()
    publisher = grant_publisher(make_actor())
    method = make_method()
    ProductProductionMethod.objects.create(product=product, production_method=method)
    attribute = make_attribute(product, "pages", "integer")
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=1000,
    )
    component = make_component(
        version,
        "pages-fee",
        pricing_basis="fixed",
        rate_amount=Decimal("100"),
        is_customer_visible=True,
    )
    PricingCondition.objects.create(
        version=version,
        component=component,
        condition_type="attribute_comparison",
        attribute_code="pages",
        operator="greater_than_or_equal",
        value_json=10,
    )
    publish_version(version.id, actor=publisher, request_id="req-reg-drift-pub")

    quote = issue_quote(
        actor=issuer,
        customer=customer,
        items=[
            QuoteItemInput(
                product=product,
                quantity=1,
                attributes={"pages": 12},
                selected_production_method=method,
            )
        ],
        idempotency_key="reg-drift-quote-key-01",
        request_id="req-reg-drift-quote",
    )
    assert quote.grand_total_toman == 1100
    snapshot_before = copy.deepcopy(quote.snapshot)
    hash_before = quote.snapshot_hash

    request = submit_quote_request(
        actor=customer.user,
        customer=customer,
        product=product,
        requested_attributes={"pages": 12},
        idempotency_key="reg-drift-submit-key",
        request_id="req-reg-drift-submit",
    )
    schema_snapshot_before = copy.deepcopy(request.attribute_schema_snapshot)
    assert schema_snapshot_before

    customer_client = api_client_for(customer.user)
    detail_url = f"{CUSTOMER_QUOTES}{quote.id}/"
    detail_before = customer_client.get(detail_url)
    assert detail_before.status_code == 200
    detail_payload_before = copy.deepcopy(detail_before.json())

    def assert_old_quote_unchanged():
        quote.refresh_from_db()
        assert quote.snapshot == snapshot_before
        assert quote.snapshot_hash == hash_before
        assert quote.grand_total_toman == 1100
        verify_quote_integrity(quote)
        request.refresh_from_db()
        assert request.attribute_schema_snapshot == schema_snapshot_before
        detail = customer_client.get(detail_url)
        assert detail.status_code == 200
        assert detail.json() == detail_payload_before

    # Rule changes alter the schema fingerprint stored at publication.
    attribute.validation_rules = {"min_value": 0, "max_value": 100}
    attribute.save(update_fields=["validation_rules", "updated_at"])
    with pytest.raises(PricingSchemaChanged):
        issue_quote(
            actor=issuer,
            customer=customer,
            items=[
                QuoteItemInput(product=product, quantity=1, attributes={"pages": 12})
            ],
            idempotency_key="reg-drift-rules-key",
            request_id="req-reg-drift-rules",
        )
    assert_old_quote_unchanged()

    # Deactivating the attribute also invalidates new calculations.
    attribute.validation_rules = {}
    attribute.is_active = False
    attribute.save(update_fields=["validation_rules", "is_active", "updated_at"])
    with pytest.raises(PricingSchemaChanged):
        _issue(product, customer, issuer, "reg-drift-inactive-attr-key")
    assert_old_quote_unchanged()

    # Issued snapshots remain acceptable even while the catalog schema drifted.
    from apps.pricing.services import accept_quote

    accepted = accept_quote(
        quote.id,
        actor=customer.user,
        idempotency_key="reg-drift-accept-key",
        request_id="req-reg-drift-accept",
    )
    assert accepted.status == QuoteStatus.ACCEPTED
    assert accepted.grand_total_toman == 1100
    assert accepted.snapshot == snapshot_before
    assert accepted.snapshot_hash == hash_before

    attribute.is_active = True
    attribute.save(update_fields=["is_active", "updated_at"])

    product.is_active = False
    product.save(update_fields=["is_active", "updated_at"])
    with pytest.raises(InvalidPricingTarget):
        _issue(product, customer, issuer, "reg-drift-archived-key")
    quote.refresh_from_db()
    assert quote.snapshot == snapshot_before
    product.is_active = True
    product.save(update_fields=["is_active", "updated_at"])

    method.is_active = False
    method.save(update_fields=["is_active", "updated_at"])
    with pytest.raises(PricingInputMismatch):
        issue_quote(
            actor=issuer,
            customer=customer,
            items=[
                QuoteItemInput(
                    product=product,
                    quantity=1,
                    attributes={"pages": 12},
                    selected_production_method=method,
                )
            ],
            idempotency_key="reg-drift-method-key",
            request_id="req-reg-drift-method",
        )
    quote.refresh_from_db()
    assert quote.snapshot == snapshot_before
    method.is_active = True
    method.save(update_fields=["is_active", "updated_at"])

    fresh = issue_quote(
        actor=issuer,
        customer=customer,
        items=[
            QuoteItemInput(
                product=product,
                quantity=1,
                attributes={"pages": 12},
                selected_production_method=method,
            )
        ],
        idempotency_key="reg-drift-restored-key",
        request_id="req-reg-drift-restored",
    )
    assert fresh.grand_total_toman == 1100


def test_customer_quote_api_response_is_stable_after_later_tariff_and_catalog_updates():
    product, rule, original_version = make_published_catalog()
    customer = make_customer()
    issuer = make_pricing_staff("add_pricequote")
    issuer_client = api_client_for(issuer)
    issued = post_quote_issue(
        issuer_client,
        product,
        customer,
        key="reg-api-issue-key-01",
        request_id="req-reg-api-issue",
    )
    assert issued.status_code == 201, issued.content
    issued_body = issued.json()
    quote_id = issued_body["id"]
    assert issued_body["grand_total_toman"] == 1300
    assert SECRET_MARKER not in issued.content.decode()
    assert INTERNAL_LABEL not in issued.content.decode()

    customer_client = api_client_for(customer.user)
    detail_url = f"{CUSTOMER_QUOTES}{quote_id}/"
    before = customer_client.get(detail_url)
    assert before.status_code == 200
    before_payload = copy.deepcopy(before.json())
    assert before_payload["status"] == QuoteStatus.ISSUED
    assert before_payload["grand_total_toman"] == 1300
    text = before.content.decode()
    for token in (
        SECRET_MARKER,
        INTERNAL_LABEL,
        "internal_breakdown",
        "internal_notes",
        '"snapshot"',
        "attribute_schema_snapshot",
    ):
        assert token not in text, token

    from apps.pricing.models import PriceQuote

    stored_before = PriceQuote.objects.get(pk=quote_id)
    snapshot_before = copy.deepcopy(stored_before.snapshot)
    hash_before = stored_before.snapshot_hash
    validity_before = (stored_before.valid_from, stored_before.valid_until)

    # Later catalog edits (display data plus a new optional attribute) and a
    # replacement tariff must not alter the issued quote or its response.
    product.name = "Renamed after quote issuance"
    product.short_description = "Catalog copy changed after issuance"
    product.save(update_fields=["name", "short_description", "updated_at"])
    make_attribute(product, "finish", "text", required=False)

    publisher = grant_publisher(make_actor())
    retire_version(
        original_version.id,
        actor=publisher,
        reason="synthetic API regression replacement",
        request_id="req-reg-api-retire",
    )
    replacement = make_version(
        rule,
        version_number=2,
        effective_from=timezone.now() - timedelta(hours=1),
        base_price_toman=2000,
        minimum_charge_toman=800,
    )
    make_component(
        replacement,
        "replacement-cost",
        component_type="outsourced_supplier",
        pricing_basis="fixed",
        rate_amount=Decimal("500"),
        is_customer_visible=False,
        internal_notes=SECRET_MARKER,
    )
    make_component(
        replacement,
        "replacement-visible",
        component_type="design",
        pricing_basis="fixed",
        rate_amount=Decimal("100"),
        is_customer_visible=True,
    )
    publish_version(replacement.id, actor=publisher, request_id="req-reg-api-pub-b")

    stored_after = PriceQuote.objects.get(pk=quote_id)
    assert stored_after.snapshot == snapshot_before
    assert stored_after.snapshot_hash == hash_before
    assert (stored_after.valid_from, stored_after.valid_until) == validity_before
    assert stored_after.grand_total_toman == 1300
    verify_quote_integrity(stored_after)

    after = customer_client.get(detail_url)
    assert after.status_code == 200
    assert after.json() == before_payload
    assert after.content == before.content

    new_issued = post_quote_issue(
        issuer_client,
        product,
        customer,
        key="reg-api-issue-key-02",
        request_id="req-reg-api-issue-b",
    )
    assert new_issued.status_code == 201, new_issued.content
    assert new_issued.json()["grand_total_toman"] == 2600
    assert new_issued.json()["snapshot_hash"] != hash_before

    accepted = customer_client.post(
        f"{CUSTOMER_QUOTES}{quote_id}/accept/",
        {"request_id": "req-reg-api-accept"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="reg-api-accept-key",
    )
    assert accepted.status_code == 200, accepted.content
    accepted_body = accepted.json()
    assert accepted_body["status"] == QuoteStatus.ACCEPTED
    assert accepted_body["grand_total_toman"] == 1300
    assert accepted_body["items"] == before_payload["items"]
    assert accepted_body["valid_until"] == before_payload["valid_until"]
    stored_after.refresh_from_db()
    assert stored_after.snapshot == snapshot_before
    assert stored_after.snapshot_hash == hash_before
