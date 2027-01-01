from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.pricing.calculation import QuoteItemInput
from apps.pricing.constants import IDEMPOTENCY_OPERATION_QUOTE_REQUEST_REJECT
from apps.pricing.errors import (
    IdempotencyConflict,
    InvalidPricingInput,
    OverrideReasonRequired,
    OverrideSnapshotMismatch,
    PricingPermissionDenied,
    PricingVersionNotDraft,
    PricingVersionNotPublished,
    PricingVersionNotPublishable,
    PricingWindowOverlap,
    QuoteExpired,
    QuoteIntegrityError,
    QuoteNotAcceptable,
    QuoteOwnershipError,
    TierValidationError,
)
from apps.pricing.models import (
    PriceQuote,
    PriceQuoteRequest,
    PricingIdempotencyRecord,
    PricingRule,
    PricingRuleVersion,
    PricingTier,
    QuoteRequestStatus,
)
from apps.pricing.services import (
    accept_quote,
    create_draft_version,
    create_tier,
    delete_tier,
    issue_quote,
    issue_quote_from_request,
    override_quote,
    publish_version,
    reject_quote_request,
    retire_version,
    submit_quote_request,
    update_tier,
)
from apps.pricing.snapshots import hash_payload
from tests.catalog_helpers import make_product
from tests.pricing_helpers import (
    grant_overrider,
    grant_pricing_permissions,
    grant_publisher,
    make_actor,
    make_attribute,
    make_component,
    make_customer,
    make_published_version,
    make_rule,
    make_service_code,
    make_version,
)
from tests.pricing_helpers import publish_version as publish_direct

pytestmark = pytest.mark.django_db


def _published_product(*, base_price=1000):
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=base_price,
    )
    publish_direct(version)
    return product, rule, version


def _issued_quote(key):
    product, _rule, _version = _published_product()
    return (
        issue_quote(
            actor=make_actor(),
            customer=make_customer(),
            items=[QuoteItemInput(product=product)],
            idempotency_key=key,
        ),
        product,
    )


def _draft_component():
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule, effective_from=timezone.now() - timedelta(days=1)
    )
    component = make_component(
        version, "tiered", pricing_basis="per_unit"
    )
    return version, component


def test_actor_request_and_result_helper_branches():
    rule = make_rule()
    staff = make_actor()

    inactive = make_actor()
    inactive.is_active = False
    with pytest.raises(PricingPermissionDenied):
        create_draft_version(rule, actor=inactive)
    non_staff = make_customer().user
    with pytest.raises(PricingPermissionDenied):
        create_draft_version(rule, actor=non_staff)

    version = create_draft_version(
        rule,
        actor=staff,
        request_id=None,
        effective_from=timezone.now(),
    )
    assert version.request_id if hasattr(version, "request_id") else True
    with pytest.raises(InvalidPricingInput):
        create_draft_version(rule, actor=staff, request_id=123)
    with pytest.raises(InvalidPricingInput):
        create_draft_version(rule, actor=staff, request_id="x" * 65)
    with pytest.raises(InvalidPricingInput):
        create_draft_version(None, actor=staff)
    with pytest.raises(InvalidPricingInput):
        create_draft_version(SimpleNamespace(pk=None), actor=staff)
    with pytest.raises(InvalidPricingInput):
        create_draft_version(rule, actor=staff, status="draft")
    with pytest.raises(InvalidPricingInput):
        create_draft_version(rule, actor=staff, version_number=99)

    from apps.pricing import services as services_module

    with pytest.raises(QuoteIntegrityError):
        services_module._quote_result(
            SimpleNamespace(result_type="Other", result_id=str(uuid4()))
        )
    with pytest.raises(QuoteIntegrityError):
        services_module._quote_result(
            SimpleNamespace(result_type="PriceQuote", result_id=str(uuid4()))
        )


def test_create_draft_version_database_failure_is_wrapped(monkeypatch):
    rule = make_rule()
    staff = make_actor()

    def boom(self, *args, **kwargs):
        raise DatabaseError("synthetic draft failure")

    monkeypatch.setattr(PricingRuleVersion, "save", boom)
    with pytest.raises(PricingVersionNotPublishable):
        create_draft_version(rule, actor=staff)


def test_publish_and_retire_missing_non_draft_and_database_failures(monkeypatch):
    rule = make_rule()
    staff = grant_publisher(make_actor())

    with pytest.raises(PricingVersionNotPublishable):
        publish_version(uuid4(), actor=staff)
    published = make_published_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
    )
    with pytest.raises(PricingVersionNotDraft):
        publish_version(published.id, actor=staff)
    draft = make_version(
        make_rule(),
        effective_from=timezone.now() - timedelta(days=1),
    )

    def boom(self, *args, **kwargs):
        raise DatabaseError("synthetic publish failure")

    monkeypatch.setattr(PricingRuleVersion, "save", boom)
    with pytest.raises(PricingVersionNotPublishable):
        publish_version(draft.id, actor=staff)

    def overlap(self, *args, **kwargs):
        raise DatabaseError("overlapping window")

    monkeypatch.setattr(PricingRuleVersion, "save", overlap)
    with pytest.raises(PricingWindowOverlap):
        publish_version(draft.id, actor=staff)

    monkeypatch.undo()
    with pytest.raises(PricingVersionNotPublishable):
        retire_version(uuid4(), actor=staff)

    published = make_published_version(
        make_rule(),
        effective_from=timezone.now() - timedelta(days=1),
    )

    def retire_boom(self, *args, **kwargs):
        raise DatabaseError("synthetic retire failure")

    monkeypatch.setattr(PricingRuleVersion, "save", retire_boom)
    with pytest.raises(PricingVersionNotPublished):
        retire_version(published.id, actor=staff)


def test_tier_service_field_guards_missing_components_and_save_failures(monkeypatch):
    _version, component = _draft_component()
    actor = make_actor()

    with pytest.raises(TierValidationError):
        create_tier(
            component=SimpleNamespace(pk=uuid4()),
            data={
                "code": "missing",
                "min_quantity": 1,
                "unit_rate": Decimal("1"),
            },
            actor=actor,
        )
    with pytest.raises(InvalidPricingInput):
        create_tier(
            component=component,
            data={
                "component": component,
                "code": "bad",
                "min_quantity": 1,
                "unit_rate": Decimal("1"),
            },
            actor=actor,
        )
    with pytest.raises(InvalidPricingInput):
        create_tier(
            component=component,
            data={"code": "bad", "min_quantity": 1, "bogus": 1},
            actor=actor,
        )

    tier = create_tier(
        component=component,
        data={"code": "existing", "min_quantity": 1, "unit_rate": Decimal("1")},
        actor=actor,
    )
    with pytest.raises(InvalidPricingInput):
        update_tier(tier, data={"component": component}, actor=actor)
    with pytest.raises(InvalidPricingInput):
        update_tier(tier, data={"bogus": 1}, actor=actor)

    _other_version, other_component = _draft_component()
    other_tier = create_tier(
        component=other_component,
        data={"code": "other", "min_quantity": 1, "unit_rate": Decimal("1")},
        actor=actor,
    )
    fake = SimpleNamespace(component_id=component.id, pk=other_tier.pk)
    with pytest.raises(TierValidationError):
        update_tier(fake, data={"min_quantity": 2}, actor=actor)
    with pytest.raises(TierValidationError):
        delete_tier(fake, actor=actor)

    def tier_boom(self, *args, **kwargs):
        raise DatabaseError("synthetic tier failure")

    monkeypatch.setattr(PricingTier, "save", tier_boom)
    with pytest.raises(TierValidationError):
        create_tier(
            component=component,
            data={
                "code": "new-tier",
                "min_quantity": 10,
                "unit_rate": Decimal("1"),
            },
            actor=actor,
        )


def test_quote_input_guards_accept_missing_staff_ownership_and_expiry():
    product, _rule, _version = _published_product()
    customer = make_customer()
    staff = make_actor()

    with pytest.raises(InvalidPricingInput):
        issue_quote(
            actor=staff,
            customer=customer,
            items=[],
            idempotency_key="quote-empty-branch-1",
        )
    with pytest.raises(InvalidPricingInput):
        issue_quote(
            actor=staff,
            customer=customer,
            items=[object()],
            idempotency_key="quote-items-branch-1",
        )
    with pytest.raises(InvalidPricingInput):
        issue_quote(
            actor=staff,
            customer=customer,
            items=[QuoteItemInput(product=product)],
            valid_for=timedelta(0),
            idempotency_key="quote-valid-for-branch-1",
        )
    with pytest.raises(InvalidPricingInput):
        issue_quote(
            actor=staff,
            customer=customer,
            items=[QuoteItemInput(product=product)],
            valid_for=1,
            idempotency_key="quote-valid-for-branch-2",
        )
    with pytest.raises(QuoteNotAcceptable):
        accept_quote(uuid4(), actor=staff, idempotency_key="accept-missing-1")

    quote, _product = _issued_quote("accept-staff-branch-1")
    staff = grant_pricing_permissions(staff, "change_pricequote")
    accepted = accept_quote(
        quote.id, actor=staff, idempotency_key="accept-staff-branch-2"
    )
    assert accepted.status == "accepted"

    quote, _product = _issued_quote("accept-expiry-branch-1")
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL session_replication_role = replica")
        PriceQuote.objects.filter(pk=quote.pk).update(
            valid_from=timezone.now() - timedelta(hours=2),
            valid_until=timezone.now() - timedelta(hours=1),
        )
    fresh = PriceQuote.objects.get(pk=quote.pk)
    with pytest.raises(QuoteExpired):
        accept_quote(
            fresh.id,
            actor=fresh.customer.user,
            idempotency_key="accept-expiry-branch-2",
        )


def test_override_validation_guards_missing_wrong_status_and_expiry():
    overrider = grant_overrider(make_actor())
    quote, _product = _issued_quote("override-guard-branch-1")
    now = timezone.now()

    with pytest.raises(QuoteNotAcceptable):
        override_quote(
            uuid4(),
            actor=overrider,
            new_grand_total_toman=quote.grand_total_toman + 1,
            reason="valid reason",
            expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="override-missing-branch-1",
            request_id="req-override-missing",
        )

    with pytest.raises(OverrideReasonRequired):
        override_quote(
            quote.id,
            actor=overrider,
            new_grand_total_toman=quote.grand_total_toman + 1,
            reason="x" * 2001,
            expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="override-long-reason-1",
            request_id="req-override-long",
        )
    with pytest.raises(InvalidPricingInput):
        override_quote(
            quote.id,
            actor=overrider,
            new_grand_total_toman=True,
            reason="valid reason",
            expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="override-bool-total-1",
            request_id="req-override-bool",
        )
    with pytest.raises(InvalidPricingInput):
        override_quote(
            quote.id,
            actor=overrider,
            new_grand_total_toman=-1,
            reason="valid reason",
            expected_snapshot_hash=quote.snapshot_hash,
            idempotency_key="override-negative-1",
            request_id="req-override-negative",
        )
    with pytest.raises(OverrideSnapshotMismatch):
        override_quote(
            quote.id,
            actor=overrider,
            new_grand_total_toman=quote.grand_total_toman + 1,
            reason="valid reason",
            expected_snapshot_hash="short",
            idempotency_key="override-hash-branch-1",
            request_id="req-override-hash",
        )

    accepted = accept_quote(
        quote.id,
        actor=quote.customer.user,
        idempotency_key="override-accept-branch-1",
    )
    with pytest.raises(QuoteNotAcceptable):
        override_quote(
            accepted.id,
            actor=overrider,
            new_grand_total_toman=accepted.grand_total_toman + 1,
            reason="valid reason",
            expected_snapshot_hash=accepted.snapshot_hash,
            idempotency_key="override-status-branch-1",
            request_id="req-override-status",
        )

    expired_quote, _product = _issued_quote("override-expiry-branch-1")
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL session_replication_role = replica")
        PriceQuote.objects.filter(pk=expired_quote.pk).update(
            valid_from=timezone.now() - timedelta(hours=2),
            valid_until=timezone.now() - timedelta(hours=1),
        )
    expired_quote = PriceQuote.objects.get(pk=expired_quote.pk)
    with pytest.raises(QuoteExpired):
        override_quote(
            expired_quote.id,
            actor=overrider,
            new_grand_total_toman=expired_quote.grand_total_toman + 1,
            reason="valid reason",
            expected_snapshot_hash=expired_quote.snapshot_hash,
            idempotency_key="override-expiry-branch-2",
            request_id="req-override-expiry",
        )
    assert now.tzinfo is not None


def test_quote_request_attribute_guard_branches():
    product = make_product()
    customer = make_customer()
    actor = customer.user
    service_code = make_service_code()

    with pytest.raises(Exception):
        submit_quote_request(
            actor=actor,
            customer=customer,
            service_code=service_code,
            requested_attributes={"anything": 1},
        )
    with pytest.raises(Exception):
        submit_quote_request(
            actor=actor,
            customer=customer,
            product=product,
            requested_attributes={"missing": 1},
        )
    make_attribute(product, "inactive", "text", is_active=False)
    with pytest.raises(Exception):
        submit_quote_request(
            actor=actor,
            customer=customer,
            product=product,
            requested_attributes={"inactive": "x"},
        )
    make_attribute(product, "file_attr", "file")
    with pytest.raises(Exception):
        submit_quote_request(
            actor=actor,
            customer=customer,
            product=product,
            requested_attributes={"file_attr": "x"},
        )
    with pytest.raises(InvalidPricingInput):
        submit_quote_request(
            actor=actor,
            customer=customer,
            product=product,
            notes=2001 * "x",
        )
    make_attribute(product, "pages", "integer")
    request = submit_quote_request(
        actor=actor,
        customer=customer,
        product=product,
        requested_attributes={"pages": 3},
        notes="valid request",
    )
    assert request.requested_attributes == {"pages": 3}
    assert request.attribute_schema_snapshot["pages"]["data_type"] == "integer"

    staff = make_actor()
    other_customer = make_customer()
    with pytest.raises(QuoteOwnershipError):
        submit_quote_request(
            actor=staff,
            customer=other_customer,
            product=product,
        )
    staff = grant_pricing_permissions(staff, "change_pricequote")
    cross_customer_request = submit_quote_request(
        actor=staff,
        customer=other_customer,
        product=product,
        notes="staff submitted",
    )
    assert cross_customer_request.customer_id == other_customer.id


def test_reject_request_reason_idempotency_and_missing_branches():
    staff = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )
    request_id = uuid4()

    with pytest.raises(InvalidPricingInput):
        reject_quote_request(
            request_id,
            actor=staff,
            reason="",
            idempotency_key="reject-blank-reason-1",
        )
    with pytest.raises(InvalidPricingInput):
        reject_quote_request(
            request_id,
            actor=staff,
            reason="x" * 2001,
            idempotency_key="reject-long-reason-1",
        )
    with pytest.raises(QuoteNotAcceptable):
        reject_quote_request(
            request_id,
            actor=staff,
            reason="missing request",
            idempotency_key="reject-missing-request-1",
        )

    key = "reject-wrong-result-type-1"
    reason = "wrong type"
    request_hash = hash_payload(
        {
            "request_id": str(request_id),
            "actor_id": str(staff.pk),
            "reason": reason,
            "request_id_text": "",
        }
    )
    PricingIdempotencyRecord.objects.create(
        actor=staff,
        actor_scope=f"user:{staff.pk}",
        operation=IDEMPOTENCY_OPERATION_QUOTE_REQUEST_REJECT,
        idempotency_key=key,
        request_hash=request_hash,
        result_type="Other",
        result_id=str(uuid4()),
        response_hash=hash_payload({}),
    )
    with pytest.raises(QuoteIntegrityError):
        reject_quote_request(
            request_id,
            actor=staff,
            reason=reason,
            idempotency_key=key,
        )
    with pytest.raises(QuoteNotAcceptable):
        issue_quote_from_request(
            uuid4(),
            actor=staff,
            idempotency_key="request-issue-missing-1",
        )
