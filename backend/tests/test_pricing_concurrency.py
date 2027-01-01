"""Real PostgreSQL concurrency tests using independent transactions.

Each worker opens its own database connection, waits on a barrier so the
operations genuinely overlap, then commits or rolls back independently. These
tests prove that the advisory locks plus trigger backstops prevent conflicting
pricing writes from both succeeding.
"""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connections
from django.utils import timezone

from apps.pricing.calculation import QuoteItemInput
from apps.pricing.errors import (
    PricingVersionNotPublishable,
    QuoteNotAcceptable,
    TierOverlapError,
)
from apps.pricing.models import (
    PriceQuote,
    PricingIdempotencyRecord,
    PricingRuleVersion,
    PricingTier,
    QuoteStatus,
    RuleVersionStatus,
)
from apps.pricing.services import (
    accept_quote,
    create_tier,
    issue_quote,
    override_quote,
    publish_version,
)
from tests.catalog_helpers import make_product
from tests.pricing_helpers import (
    grant_overrider,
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
    """Run one callable after a barrier, always closing its DB connection."""

    def runner():
        try:
            barrier.wait(timeout=BARRIER_TIMEOUT)
            return callable_()
        except Exception as exc:  # returned to the main thread for assertions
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


def test_concurrent_overlapping_publication_allows_exactly_one():
    product = make_product()
    rule = make_rule(product=product)
    window = timezone.now() - timedelta(days=1)
    first = make_version(rule, version_number=1, effective_from=window)
    second = make_version(rule, version_number=2, effective_from=window)
    actor_one = grant_publisher(make_actor())
    actor_two = grant_publisher(make_actor())

    results = _execute_pair(
        lambda: publish_version(first.id, actor=actor_one),
        lambda: publish_version(second.id, actor=actor_two),
    )

    successes = [
        result
        for result in results
        if isinstance(result, PricingRuleVersion)
        and result.status == RuleVersionStatus.PUBLISHED
    ]
    failures = [result for result in results if isinstance(result, Exception)]
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], PricingVersionNotPublishable)
    assert PricingRuleVersion.objects.filter(
        rule=rule, status=RuleVersionStatus.PUBLISHED
    ).count() == 1


def test_concurrent_overlapping_tiers_allow_exactly_one():
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule, effective_from=timezone.now() - timedelta(days=1)
    )
    component = make_component(
        version, "race-tiers", component_type="per_unit", pricing_basis="per_unit"
    )
    actor_one = make_actor()
    actor_two = make_actor()

    results = _execute_pair(
        lambda: create_tier(
            component=component,
            data={
                "code": "first",
                "min_quantity": 1,
                "max_quantity": 10,
                "unit_rate": Decimal("1"),
            },
            actor=actor_one,
        ),
        lambda: create_tier(
            component=component,
            data={
                "code": "second",
                "min_quantity": 5,
                "max_quantity": 20,
                "unit_rate": Decimal("2"),
            },
            actor=actor_two,
        ),
    )

    successes = [
        result for result in results if isinstance(result, PricingTier)
    ]
    failures = [result for result in results if isinstance(result, Exception)]
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], TierOverlapError)
    assert PricingTier.objects.filter(component=component).count() == 1


def test_concurrent_same_idempotency_key_issues_one_quote():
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

    def issue():
        return issue_quote(
            actor=actor,
            customer=customer,
            items=[QuoteItemInput(product=product, quantity=1)],
            idempotency_key="race-quote-key-01",
            request_id="req-race-quote",
        )

    results = _execute_pair(issue, issue)

    assert all(isinstance(result, PriceQuote) for result in results), results
    assert results[0].id == results[1].id
    assert PriceQuote.objects.count() == 1
    assert PricingIdempotencyRecord.objects.filter(
        operation="quote.create", idempotency_key="race-quote-key-01"
    ).count() == 1


def test_concurrent_accept_and_override_cannot_both_succeed():
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=1000,
    )
    make_component(
        version, "race-component", pricing_basis="fixed", rate_amount=Decimal("250")
    )
    publish_direct(version)
    customer = make_customer()
    issuer = make_actor()
    quote = issue_quote(
        actor=issuer,
        customer=customer,
        items=[QuoteItemInput(product=product, quantity=1)],
        idempotency_key="race-source-quote-01",
    )
    overrider = grant_overrider(make_actor())

    results = _execute_pair(
        lambda: accept_quote(
            quote.id,
            actor=customer.user,
            idempotency_key="race-accept-key-01",
        ),
        lambda: override_quote(
            quote.id,
            actor=overrider,
            new_grand_total_toman=1500,
            reason="synthetic concurrent override",
            expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="race-override-key-01",
            request_id="req-race-override",
        ),
    )

    successes = [
        result for result in results if isinstance(result, PriceQuote)
    ]
    failures = [result for result in results if isinstance(result, Exception)]
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], QuoteNotAcceptable)

    quote.refresh_from_db()
    assert quote.status in {QuoteStatus.ACCEPTED, QuoteStatus.SUPERSEDED}
    if quote.status == QuoteStatus.ACCEPTED:
        assert PriceQuote.objects.count() == 1
        assert not PriceQuote.objects.filter(supersedes=quote).exists()
    else:
        replacement = PriceQuote.objects.get(supersedes=quote)
        assert replacement.grand_total_toman == 1500
        assert PriceQuote.objects.count() == 2
