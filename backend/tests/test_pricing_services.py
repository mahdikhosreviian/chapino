import copy
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.pricing.calculation import (
    QuoteItemInput,
    verify_quote_integrity,
)
from apps.pricing.errors import (
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidPricingInput,
    OverrideBelowMinimum,
    OverrideReasonRequired,
    OverrideSnapshotMismatch,
    PricingInputMismatch,
    PricingPermissionDenied,
    PricingRuleNotFound,
    PricingVersionNotDraft,
    QuoteExpired,
    QuoteIntegrityError,
    QuoteNotAcceptable,
    QuoteOwnershipError,
    TierOverlapError,
)
from apps.pricing.models import (
    AdjustmentKind,
    PriceAdjustment,
    PriceQuote,
    PriceQuoteItemRuleVersion,
    PricingIdempotencyRecord,
    QuoteRequestStatus,
    QuoteStatus,
)
from apps.pricing.services import (
    accept_quote,
    create_tier,
    delete_tier,
    issue_quote,
    issue_quote_from_request,
    override_quote,
    reject_quote_request,
    submit_quote_request,
    update_tier,
)
from apps.pricing.snapshots import hash_payload
from tests.catalog_helpers import make_product
from tests.pricing_helpers import (
    HASH_B,
    grant_overrider,
    grant_pricing_permissions,
    make_actor,
    make_attribute,
    make_component,
    make_customer,
    make_quote,
    make_rule,
    make_service_code,
    make_version,
)
from tests.pricing_helpers import publish_version as publish_direct
from tests.utils import create_customer

pytestmark = pytest.mark.django_db


def _published_product(*, base_price_toman=1000, minimum_charge_toman=None, **overrides):
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=base_price_toman,
        minimum_charge_toman=minimum_charge_toman,
        **overrides,
    )
    return product, rule, version


def _issue_quote(
    *, key="quote-create-0001", customer=None, quantity=1, version_overrides=None
):
    product, rule, version = _published_product(**(version_overrides or {}))
    make_component(
        version, "base-component", pricing_basis="fixed", rate_amount=Decimal("250")
    )
    publish_direct(version)
    customer = customer or make_customer()
    actor = make_actor()
    quote = issue_quote(
        actor=actor,
        customer=customer,
        items=[QuoteItemInput(product=product, quantity=quantity)],
        idempotency_key=key,
        request_id="req-issue-1",
    )
    return quote, product, customer, actor


def test_issue_quote_persists_snapshot_idempotency_replay_and_audit():
    quote, product, customer, actor = _issue_quote()

    assert quote.status == QuoteStatus.ISSUED
    assert quote.grand_total_toman == 1250
    assert quote.snapshot_hash == hash_payload(quote.snapshot)
    assert verify_quote_integrity(quote) is None
    item = quote.items.get()
    assert item.line_total_toman == 1250
    assert item.customer_visible_breakdown["line_total_toman"] == 1250
    assert PricingIdempotencyRecord.objects.filter(
        actor_scope=f"user:{actor.pk}",
        operation="quote.create",
        idempotency_key="quote-create-0001",
        result_id=str(quote.id),
    ).exists()
    assert PriceQuoteItemRuleVersion.objects.filter(quote_item=item).count() == 1
    assert AuditLog.objects.filter(
        action="pricing.quote.issued", entity_id=str(quote.id)
    ).exists()
    assert PriceQuote.objects.count() == 1

    replay = issue_quote(
        actor=actor,
        customer=customer,
        items=[QuoteItemInput(product=product, quantity=1)],
        idempotency_key="quote-create-0001",
        request_id="req-issue-1",
    )
    assert replay.id == quote.id
    assert PriceQuote.objects.count() == 1
    assert PricingIdempotencyRecord.objects.count() == 1

    with pytest.raises(IdempotencyConflict):
        issue_quote(
            actor=actor,
            customer=customer,
            items=[QuoteItemInput(product=product, quantity=2)],
            idempotency_key="quote-create-0001",
            request_id="req-issue-1",
        )


def test_issue_quote_rejects_bad_keys_anonymous_actors_and_rolls_back_failures():
    product = make_product()
    actor = make_actor()
    customer = make_customer()

    with pytest.raises(InvalidIdempotencyKey):
        issue_quote(
            actor=actor,
            customer=customer,
            items=[QuoteItemInput(product=product, quantity=1)],
            idempotency_key="short",
        )
    with pytest.raises(PricingPermissionDenied):
        issue_quote(
            actor=None,
            customer=customer,
            items=[QuoteItemInput(product=product, quantity=1)],
            idempotency_key="anonymous-quote-01",
        )
    with pytest.raises(InvalidPricingInput):
        issue_quote(
            actor=actor,
            customer=None,
            items=[QuoteItemInput(product=product, quantity=1)],
            idempotency_key="missing-customer-01",
        )

    # Calculation failure must roll back the idempotency record entirely.
    with pytest.raises(PricingRuleNotFound):
        issue_quote(
            actor=actor,
            customer=customer,
            items=[QuoteItemInput(product=product, quantity=1)],
            idempotency_key="rollback-quote-01",
        )
    assert not PricingIdempotencyRecord.objects.filter(
        idempotency_key="rollback-quote-01"
    ).exists()
    assert PriceQuote.objects.count() == 0


def test_accept_quote_ownership_expiry_and_idempotent_replay():
    quote, product, customer, staff = _issue_quote(key="quote-accept-0001")
    owner = customer.user

    accepted = accept_quote(
        quote.id, actor=owner, idempotency_key="accept-key-0001"
    )
    assert accepted.status == QuoteStatus.ACCEPTED
    assert accepted.accepted_by_id == owner.id
    assert accepted.accepted_at is not None
    assert AuditLog.objects.filter(
        action="pricing.quote.accepted", entity_id=str(quote.id)
    ).exists()

    replay = accept_quote(
        quote.id, actor=owner, idempotency_key="accept-key-0001"
    )
    assert replay.id == quote.id
    assert PricingIdempotencyRecord.objects.filter(
        operation="quote.accept"
    ).count() == 1

    with pytest.raises(QuoteNotAcceptable):
        accept_quote(
            quote.id, actor=owner, idempotency_key="accept-key-0002"
        )

    other = create_customer("09129990002")
    second, _product, _customer, _staff = _issue_quote(
        key="quote-accept-0002", customer=other
    )
    with pytest.raises(QuoteOwnershipError):
        accept_quote(
            second.id, actor=owner, idempotency_key="accept-key-0003"
        )

    expired_actor = create_customer("09129990003")
    expired = make_quote(
        expired_actor,
        valid_from=timezone.now() - timedelta(days=2),
        valid_until=timezone.now() - timedelta(days=1),
    )
    with pytest.raises(QuoteExpired):
        accept_quote(
            expired.id,
            actor=expired_actor.user,
            idempotency_key="accept-key-0004",
        )


def test_override_requires_permissions_reason_hash_floor_and_request_id():
    quote, product, customer, actor = _issue_quote(
        key="quote-override-0001",
        version_overrides={"minimum_charge_toman": 5000},
    )
    # The quote floor is 5000 through the explicit minimum charge adjustment.
    assert quote.grand_total_toman == 5000
    staff = make_actor()

    with pytest.raises(PricingPermissionDenied):
        override_quote(
            quote.id,
            actor=staff,
            new_grand_total_toman=6000,
            reason="synthetic discount",
            expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="override-key-0001",
            request_id="req-override-1",
        )

    grant_overrider(staff)
    with pytest.raises(OverrideReasonRequired):
        override_quote(
            quote.id,
            actor=staff,
            new_grand_total_toman=6000,
            reason="   ",
            expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="override-key-0002",
            request_id="req-override-1",
        )
    with pytest.raises(OverrideSnapshotMismatch):
        override_quote(
            quote.id,
            actor=staff,
            new_grand_total_toman=6000,
            reason="synthetic discount",
            expected_snapshot_hash=HASH_B,
            idempotency_key="override-key-0003",
            request_id="req-override-1",
        )
    with pytest.raises(OverrideBelowMinimum):
        override_quote(
            quote.id,
            actor=staff,
            new_grand_total_toman=4999,
            reason="synthetic discount",
            expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="override-key-0004",
            request_id="req-override-1",
        )
    with pytest.raises(InvalidPricingInput):
        override_quote(
            quote.id,
            actor=staff,
            new_grand_total_toman=6000,
            reason="synthetic discount",
            expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="override-key-0005",
            request_id="",
        )
    with pytest.raises(InvalidPricingInput):
        override_quote(
            quote.id,
            actor=staff,
            new_grand_total_toman=5000,
            reason="synthetic discount",
            expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="override-key-0006",
            request_id="req-override-1",
        )
    assert PriceQuote.objects.count() == 1
    assert not PriceAdjustment.objects.filter(
        kind=AdjustmentKind.MANUAL_OVERRIDE
    ).exists()


def test_override_creates_superseding_revision_with_audit_and_replay():
    quote, product, customer, actor = _issue_quote(
        key="quote-override-0101",
        version_overrides={"minimum_charge_toman": 5000},
    )
    staff = grant_overrider(make_actor())
    override_args = dict(
        quote_id=quote.id,
        actor=staff,
        new_grand_total_toman=6000,
        reason="owner-approved synthetic adjustment",
        expected_snapshot_hash=quote.snapshot_hash,
        idempotency_key="override-key-0101",
        request_id="req-override-2",
    )

    new_quote = override_quote(**override_args)

    quote.refresh_from_db()
    assert quote.status == QuoteStatus.SUPERSEDED
    assert new_quote.status == QuoteStatus.ISSUED
    assert new_quote.supersedes_id == quote.id
    assert new_quote.grand_total_toman == 6000
    assert new_quote.adjustments_total_toman == 4750
    assert new_quote.snapshot_hash == hash_payload(new_quote.snapshot)
    assert new_quote.snapshot["override"]["source_snapshot_hash"] == quote.snapshot_hash
    assert new_quote.snapshot["override"]["reason"] == (
        "owner-approved synthetic adjustment"
    )
    assert verify_quote_integrity(new_quote) is None
    assert new_quote.items.count() == quote.items.count()
    new_item = new_quote.items.get()
    assert PriceQuoteItemRuleVersion.objects.filter(quote_item=new_item).count() == 1
    adjustment = PriceAdjustment.objects.get(
        quote=new_quote, kind=AdjustmentKind.MANUAL_OVERRIDE
    )
    assert adjustment.amount_toman == 1000
    assert adjustment.item_id is None
    assert adjustment.actor_id == staff.id
    assert adjustment.reason == "owner-approved synthetic adjustment"
    assert adjustment.before_total_toman == 5000
    assert adjustment.after_total_toman == 6000
    assert adjustment.expected_snapshot_hash == quote.snapshot_hash
    assert adjustment.request_id == "req-override-2"
    assert AuditLog.objects.filter(
        action="pricing.quote.overridden", entity_id=str(new_quote.id)
    ).exists()
    assert PricingIdempotencyRecord.objects.filter(
        operation="quote.override",
        idempotency_key="override-key-0101",
        result_id=str(new_quote.id),
    ).exists()
    assert PriceQuote.objects.count() == 2

    replay = override_quote(**override_args)
    assert replay.id == new_quote.id
    assert PriceQuote.objects.count() == 2

    with pytest.raises(IdempotencyConflict):
        override_quote(
            **{**override_args, "new_grand_total_toman": 6500}
        )

    with pytest.raises(QuoteNotAcceptable):
        accept_quote(
            quote.id,
            actor=customer.user,
            idempotency_key="accept-superseded-01",
        )


def test_snapshot_integrity_detects_in_memory_tampering_and_links_are_immutable():
    quote, _product, _customer, _actor = _issue_quote(key="quote-integrity-0001")

    tampered = PriceQuote.objects.get(pk=quote.pk)
    tampered.snapshot = copy.deepcopy(quote.snapshot)
    tampered.snapshot["quote"]["grand_total_toman"] += 1
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(tampered)

    tampered = PriceQuote.objects.get(pk=quote.pk)
    tampered.snapshot_hash = HASH_B
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(tampered)

    item = quote.items.get()
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PriceQuoteItemRuleVersion.objects.filter(quote_item=item).delete()


def test_tier_services_reject_overlap_and_published_edits_and_audit_changes():
    product, rule, version = _published_product()
    component = make_component(
        version, "tiered", component_type="per_unit", pricing_basis="per_unit"
    )
    actor = make_actor()

    first = create_tier(
        component=component,
        data={"code": "first", "min_quantity": 1, "max_quantity": 10, "unit_rate": Decimal("1")},
        actor=actor,
        request_id="req-tier-1",
    )
    assert first.code == "first"
    with pytest.raises(TierOverlapError):
        create_tier(
            component=component,
            data={"code": "overlap", "min_quantity": 5, "max_quantity": 20, "unit_rate": Decimal("1")},
            actor=actor,
        )
    second = create_tier(
        component=component,
        data={"code": "second", "min_quantity": 11, "unit_rate": Decimal("1")},
        actor=actor,
    )
    with pytest.raises(TierOverlapError):
        update_tier(
            second,
            data={"min_quantity": 5},
            actor=actor,
            request_id="req-tier-2",
        )
    update_tier(second, data={"min_quantity": 10}, actor=actor)
    delete_tier(second, actor=actor, request_id="req-tier-3")
    assert not component.tiers.filter(pk=second.pk).exists()
    assert AuditLog.objects.filter(action="pricing.tier.created").count() == 2
    assert AuditLog.objects.filter(action="pricing.tier.updated").count() == 1
    assert AuditLog.objects.filter(action="pricing.tier.deleted").count() == 1

    publish_direct(version)
    with pytest.raises(PricingVersionNotDraft):
        create_tier(
            component=component,
            data={"code": "late", "min_quantity": 30, "unit_rate": Decimal("1")},
            actor=actor,
        )
    with pytest.raises(PricingVersionNotDraft):
        update_tier(first, data={"unit_rate": Decimal("2")}, actor=actor)


def test_quote_requests_submit_reject_and_issue_are_idempotent():
    product, rule, version = _published_product()
    publish_direct(version)
    customer = make_customer()
    staff = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )

    request = submit_quote_request(
        actor=customer.user,
        customer=customer,
        product=product,
        requested_attributes={},
        notes="synthetic request",
    )
    assert request.status == QuoteRequestStatus.SUBMITTED
    assert AuditLog.objects.filter(
        action="pricing.quote_request.submitted", entity_id=str(request.id)
    ).exists()

    other = create_customer("09129990004")
    with pytest.raises(QuoteOwnershipError):
        submit_quote_request(
            actor=other.user,
            customer=customer,
            product=product,
        )

    rejected = reject_quote_request(
        request.id,
        actor=staff,
        reason="synthetic rejection",
        idempotency_key="request-reject-0001",
        request_id_text="req-reject-1",
    )
    assert rejected.status == QuoteRequestStatus.REJECTED
    replay = reject_quote_request(
        request.id,
        actor=staff,
        reason="synthetic rejection",
        idempotency_key="request-reject-0001",
        request_id_text="req-reject-1",
    )
    assert replay.id == request.id
    with pytest.raises(QuoteNotAcceptable):
        reject_quote_request(
            request.id,
            actor=staff,
            reason="another reason",
            idempotency_key="request-reject-0002",
            request_id_text="req-reject-1",
        )

    issue_request = submit_quote_request(
        actor=customer.user,
        customer=customer,
        product=product,
    )
    quote = issue_quote_from_request(
        issue_request.id,
        actor=staff,
        quantity=1,
        idempotency_key="request-issue-0001",
        request_id_text="req-issue-2",
        decision_reason="synthetic approval",
    )
    issue_request.refresh_from_db()
    assert issue_request.status == QuoteRequestStatus.ISSUED
    assert issue_request.resulting_quote_id == quote.id
    assert quote.grand_total_toman == 1000
    replay_quote = issue_quote_from_request(
        issue_request.id,
        actor=staff,
        quantity=1,
        idempotency_key="request-issue-0001",
        request_id_text="req-issue-2",
        decision_reason="synthetic approval",
    )
    assert replay_quote.id == quote.id
    assert AuditLog.objects.filter(
        action="pricing.quote_request.issued",
        entity_id=str(issue_request.id),
    ).exists()
    with pytest.raises(QuoteNotAcceptable):
        issue_quote_from_request(
            issue_request.id,
            actor=staff,
            quantity=2,
            idempotency_key="request-issue-0002",
        )


def test_direct_quote_rejects_quantity_too_large_for_database():
    with pytest.raises(InvalidPricingInput):
        _issue_quote(quantity=10**12)
    assert not PriceQuote.objects.exists()


def test_request_quantity_and_decision_are_stable_across_retries():
    product, _, version = _published_product()
    make_attribute(product, "quantity", "integer", required=True)
    publish_direct(version)
    customer = make_customer()
    staff = grant_pricing_permissions(make_actor(), "change_pricequoterequest")
    for invalid in (0, -1, 10**12):
        with pytest.raises(InvalidPricingInput):
            submit_quote_request(
                actor=customer.user, customer=customer, product=product,
                requested_attributes={"quantity": invalid},
            )
    request = submit_quote_request(
        actor=customer.user, customer=customer, product=product,
        requested_attributes={"quantity": 500},
    )
    kwargs = dict(actor=staff, idempotency_key="request-quantity-review")
    with pytest.raises(PricingInputMismatch):
        issue_quote_from_request(request.pk, quantity=1, **kwargs)
    quote = issue_quote_from_request(request.pk, decision_reason="approved", **kwargs)
    assert quote.items.get().quantity == 500
    replay = issue_quote_from_request(request.pk, quantity=500, decision_reason="approved", **kwargs)
    assert replay.pk == quote.pk
    with pytest.raises(IdempotencyConflict):
        issue_quote_from_request(request.pk, decision_reason="changed", **kwargs)
    assert PriceQuote.objects.count() == 1


def test_service_items_are_priced_without_product_attributes():
    service_code = make_service_code()
    rule = make_rule(service_code=service_code)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=400,
    )
    make_component(
        version, "service-fee", pricing_basis="fixed", rate_amount=Decimal("100")
    )
    publish_direct(version)
    customer = make_customer()
    actor = make_actor()

    quote = issue_quote(
        actor=actor,
        customer=customer,
        items=[QuoteItemInput(service_code=service_code, quantity=1)],
        idempotency_key="service-quote-0001",
    )
    assert quote.grand_total_toman == 500
    assert quote.items.get().item_kind == "service"
    with pytest.raises(PricingInputMismatch):
        issue_quote(
            actor=actor,
            customer=customer,
            items=[
                QuoteItemInput(
                    service_code=service_code,
                    quantity=1,
                    attributes={"anything": 1},
                )
            ],
            idempotency_key="service-quote-0002",
        )
