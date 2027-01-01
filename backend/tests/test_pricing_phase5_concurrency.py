"""Phase 5 API/service concurrency and boundary tests on PostgreSQL.

Each threaded test uses independent connections, a barrier so operations truly
overlap, and PostgreSQL row/advisory locks plus constraints as the arbiter.
Fixtures are synthetic engineering values only.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connections
from django.utils import timezone

from apps.pricing import services
from apps.pricing.calculation import QuoteItemInput
from apps.pricing.errors import (
    IdempotencyConflict,
    PricingVersionNotDraft,
    QuoteExpired,
    QuoteNotAcceptable,
)
from apps.pricing.models import (
    PriceQuote,
    PriceQuoteRequest,
    PricingIdempotencyRecord,
    PricingRuleVersion,
    PricingTier,
    QuoteRequestStatus,
    QuoteStatus,
    RuleVersionStatus,
)
from apps.pricing.services import (
    accept_quote,
    issue_quote,
    issue_quote_from_request,
    override_quote,
    publish_version,
    reject_quote_request,
    submit_quote_request,
    update_draft_version,
)
from tests.catalog_helpers import make_product
from tests.pricing_helpers import (
    grant_overrider,
    grant_pricing_permissions,
    grant_publisher,
    make_actor,
    make_component,
    make_customer,
    make_rule,
    make_version,
)
from tests.pricing_helpers import publish_version as publish_direct

pytestmark = pytest.mark.django_db(transaction=True)

BARRIER_TIMEOUT = 20


def _run_in_thread(barrier, callable_):
    def runner():
        try:
            barrier.wait(timeout=BARRIER_TIMEOUT)
            return callable_()
        except Exception as exc:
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
        return [future.result(timeout=60) for future in futures]


def _split_results(results):
    successes = [
        result for result in results if not isinstance(result, Exception)
    ]
    failures = [result for result in results if isinstance(result, Exception)]
    return successes, failures


def _published_quote(
    *,
    base_price_toman: int = 1000,
    minimum_charge_toman: int | None = None,
    key: str = "phase5-source-quote-key",
):
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=base_price_toman,
        minimum_charge_toman=minimum_charge_toman,
    )
    publish_direct(version)
    customer = make_customer()
    actor = make_actor()
    quote = issue_quote(
        actor=actor,
        customer=customer,
        items=[QuoteItemInput(product=product, quantity=1)],
        idempotency_key=key,
        request_id="req-phase5-source",
    )
    return product, customer, actor, quote


def test_concurrent_same_idempotency_key_with_different_payload_conflicts():
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=1000,
    )
    publish_direct(version)
    customer = make_customer()
    actor = make_actor()
    key = "phase5-race-mismatch-key-01"

    def issue(customer_):
        return issue_quote(
            actor=actor,
            customer=customer_,
            items=[QuoteItemInput(product=product, quantity=1)],
            idempotency_key=key,
            request_id="req-phase5-mismatch",
        )

    results = _execute_pair(
        lambda: issue(customer), lambda: issue(make_customer())
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], IdempotencyConflict)
    assert PriceQuote.objects.count() == 1
    assert PricingIdempotencyRecord.objects.filter(
        operation="quote.create", idempotency_key=key
    ).count() == 1


def test_concurrent_accept_with_distinct_keys_allows_exactly_one():
    _product, customer, _actor, quote = _published_quote(
        key="phase5-accept-source-key"
    )

    results = _execute_pair(
        lambda: accept_quote(
            quote.id,
            actor=customer.user,
            idempotency_key="phase5-accept-key-01",
        ),
        lambda: accept_quote(
            quote.id,
            actor=customer.user,
            idempotency_key="phase5-accept-key-02",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], QuoteNotAcceptable)
    quote.refresh_from_db()
    assert quote.status == QuoteStatus.ACCEPTED
    assert PricingIdempotencyRecord.objects.filter(
        operation="quote.accept"
    ).count() == 1


def test_concurrent_override_with_distinct_keys_supersedes_once():
    _product, _customer, _actor, quote = _published_quote(
        key="phase5-override-source-key"
    )
    overrider = grant_overrider(make_actor())
    source_hash = quote.snapshot_hash

    def override(key, total):
        return override_quote(
            quote.id,
            actor=overrider,
            new_grand_total_toman=total,
            reason="synthetic concurrent override",
            expected_snapshot_hash=source_hash,
            idempotency_key=key,
            request_id="req-phase5-override",
        )

    results = _execute_pair(
        lambda: override("phase5-override-key-01", 1500),
        lambda: override("phase5-override-key-02", 1700),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], QuoteNotAcceptable)
    quote.refresh_from_db()
    assert quote.status == QuoteStatus.SUPERSEDED
    replacements = PriceQuote.objects.filter(supersedes=quote)
    assert replacements.count() == 1
    assert replacements.get().grand_total_toman == successes[0].grand_total_toman
    assert PriceQuote.objects.count() == 2


def test_concurrent_reject_with_distinct_keys_allows_exactly_one():
    product = make_product()
    customer = make_customer()
    request = submit_quote_request(
        actor=customer.user,
        customer=customer,
        product=product,
        idempotency_key="phase5-reject-submit-key",
        request_id="req-phase5-reject-submit",
    )
    reviewer_one = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )
    reviewer_two = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )

    def reject(reviewer, key):
        return reject_quote_request(
            request.id,
            actor=reviewer,
            reason="synthetic race rejection",
            idempotency_key=key,
            request_id_text="req-phase5-reject",
        )

    results = _execute_pair(
        lambda: reject(reviewer_one, "phase5-reject-key-01"),
        lambda: reject(reviewer_two, "phase5-reject-key-02"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], QuoteNotAcceptable)
    request.refresh_from_db()
    assert request.status == QuoteRequestStatus.REJECTED
    assert PricingIdempotencyRecord.objects.filter(
        operation="quote_request.reject"
    ).count() == 1


def test_concurrent_reject_and_issue_from_request_produce_single_outcome():
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=1000,
    )
    publish_direct(version)
    customer = make_customer()
    request = submit_quote_request(
        actor=customer.user,
        customer=customer,
        product=product,
        idempotency_key="phase5-mixed-submit-key",
        request_id="req-phase5-mixed-submit",
    )
    reviewer_one = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )
    reviewer_two = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )

    results = _execute_pair(
        lambda: reject_quote_request(
            request.id,
            actor=reviewer_one,
            reason="synthetic mixed race",
            idempotency_key="phase5-mixed-reject-key",
            request_id_text="req-phase5-mixed-reject",
        ),
        lambda: issue_quote_from_request(
            request.id,
            actor=reviewer_two,
            idempotency_key="phase5-mixed-issue-key",
            request_id_text="req-phase5-mixed-issue",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], QuoteNotAcceptable)
    request.refresh_from_db()
    if isinstance(successes[0], PriceQuote):
        assert request.status == QuoteRequestStatus.ISSUED
        assert PriceQuote.objects.count() == 1
    else:
        assert request.status == QuoteRequestStatus.REJECTED
        assert PriceQuote.objects.count() == 0


def test_concurrent_issue_from_request_with_distinct_keys_creates_one_quote():
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=1000,
    )
    publish_direct(version)
    customer = make_customer()
    request = submit_quote_request(
        actor=customer.user,
        customer=customer,
        product=product,
        idempotency_key="phase5-issue-submit-key",
        request_id="req-phase5-issue-submit",
    )
    reviewer_one = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )
    reviewer_two = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )

    def issue(reviewer, key):
        return issue_quote_from_request(
            request.id,
            actor=reviewer,
            idempotency_key=key,
            request_id_text="req-phase5-issue",
        )

    results = _execute_pair(
        lambda: issue(reviewer_one, "phase5-issue-key-01"),
        lambda: issue(reviewer_two, "phase5-issue-key-02"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], QuoteNotAcceptable)
    assert isinstance(successes[0], PriceQuote)
    assert PriceQuote.objects.count() == 1
    request.refresh_from_db()
    assert request.status == QuoteRequestStatus.ISSUED
    assert request.resulting_quote_id == successes[0].id


def test_concurrent_publish_and_draft_edit_serialize_without_deadlock():
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=1000,
    )
    publisher = grant_publisher(make_actor())
    editor = make_actor()

    results = _execute_pair(
        lambda: publish_version(version.id, actor=publisher),
        lambda: update_draft_version(
            version,
            actor=editor,
            data={"base_price_toman": 2222},
            request_id="req-phase5-edit-race",
        ),
    )
    successes, failures = _split_results(results)
    published = [
        result
        for result in successes
        if result.status == RuleVersionStatus.PUBLISHED
    ]
    assert len(published) == 1, results
    assert len(failures) <= 1, results
    if failures:
        assert isinstance(failures[0], PricingVersionNotDraft)
    version.refresh_from_db()
    assert version.status == RuleVersionStatus.PUBLISHED
    # Both valid serial orders are allowed: an edit committed before publish
    # acquired the row lock is kept; an edit arriving after publish is refused.
    assert version.base_price_toman in {1000, 2222}
    if version.base_price_toman == 2222:
        assert len(successes) == 2 and failures == []
    else:
        assert len(successes) == 1 and len(failures) == 1


def test_concurrent_tier_creates_on_distinct_components_do_not_deadlock():
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule, effective_from=timezone.now() - timedelta(days=1)
    )
    first_component = make_component(
        version,
        "race-unit-a",
        component_type="per_unit",
        pricing_basis="per_unit",
    )
    second_component = make_component(
        version,
        "race-unit-b",
        component_type="per_unit",
        pricing_basis="per_unit",
    )
    actor_one = make_actor()
    actor_two = make_actor()

    results = _execute_pair(
        lambda: services.create_tier(
            component=first_component,
            data={
                "code": "a",
                "min_quantity": 1,
                "max_quantity": 10,
                "unit_rate": Decimal("1"),
            },
            actor=actor_one,
        ),
        lambda: services.create_tier(
            component=second_component,
            data={
                "code": "b",
                "min_quantity": 1,
                "max_quantity": 10,
                "unit_rate": Decimal("2"),
            },
            actor=actor_two,
        ),
    )
    successes, failures = _split_results(results)
    assert failures == [], results
    assert len(successes) == 2
    assert all(isinstance(result, PricingTier) for result in successes)
    assert PricingTier.objects.filter(
        component__in=[first_component, second_component]
    ).count() == 2


def test_expiry_boundary_is_half_open_using_database_clock(monkeypatch):
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=1000,
    )
    publish_direct(version)
    customer = make_customer()
    actor = make_actor()
    valid_until = timezone.now() + timedelta(days=1)

    def make_quote(key):
        return issue_quote(
            actor=actor,
            customer=customer,
            items=[QuoteItemInput(product=product, quantity=1)],
            idempotency_key=key,
            valid_until=valid_until,
            request_id="req-phase5-expiry",
        )

    before_boundary = make_quote("phase5-expiry-before-key")
    exact_accept = make_quote("phase5-expiry-exact-accept-key")
    exact_override = make_quote("phase5-expiry-exact-override-key")
    before_override = make_quote("phase5-expiry-before-override-key")
    overrider = grant_overrider(make_actor())

    monkeypatch.setattr(
        services, "database_now", lambda: valid_until - timedelta(microseconds=1)
    )
    accepted = accept_quote(
        before_boundary.id,
        actor=customer.user,
        idempotency_key="phase5-expiry-accept-before-key",
    )
    assert accepted.status == QuoteStatus.ACCEPTED
    overridden = override_quote(
        before_override.id,
        actor=overrider,
        new_grand_total_toman=1500,
        reason="synthetic boundary override",
        expected_snapshot_hash=before_override.snapshot_hash,
        idempotency_key="phase5-expiry-override-before-key",
        request_id="req-phase5-expiry-override-before",
    )
    assert overridden.grand_total_toman == 1500

    monkeypatch.setattr(services, "database_now", lambda: valid_until)
    with pytest.raises(QuoteExpired):
        accept_quote(
            exact_accept.id,
            actor=customer.user,
            idempotency_key="phase5-expiry-accept-exact-key",
        )
    with pytest.raises(QuoteExpired):
        override_quote(
            exact_override.id,
            actor=overrider,
            new_grand_total_toman=1500,
            reason="synthetic boundary override",
            expected_snapshot_hash=exact_override.snapshot_hash,
            idempotency_key="phase5-expiry-override-exact-key",
            request_id="req-phase5-expiry-override",
        )
    exact_accept.refresh_from_db()
    exact_override.refresh_from_db()
    assert exact_accept.status == QuoteStatus.ISSUED
    assert exact_override.status == QuoteStatus.ISSUED
