from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import DatabaseError, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.customers.models import CustomerGroup
from apps.pricing.models import (
    DiscountRule,
    PriceAdjustment,
    PriceQuote,
    PriceQuoteItem,
    PriceQuoteItemRuleVersion,
    PriceQuoteRequest,
    PricingComponent,
    PricingCondition,
    PricingFormula,
    PricingIdempotencyRecord,
    PricingRule,
    PricingRuleVersion,
    PricingServiceCode,
    PricingTier,
    SurchargeRule,
)
from tests.catalog_helpers import make_product
from tests.pricing_helpers import (
    HASH_A,
    HASH_B,
    HASH_C,
    make_actor,
    make_customer,
    make_quote,
    make_quote_item,
    make_published_version,
    make_rule,
    make_service_code,
    make_version,
    publish_version,
)

pytestmark = pytest.mark.django_db


def assert_db_rejects(function):
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            function()


def test_no_pricing_or_audit_seed_data():
    assert PricingServiceCode.objects.count() == 0
    assert PricingRule.objects.count() == 0
    assert PricingRuleVersion.objects.count() == 0
    assert PricingFormula.objects.count() == 0
    assert PricingComponent.objects.count() == 0
    assert PricingTier.objects.count() == 0
    assert PricingCondition.objects.count() == 0
    assert DiscountRule.objects.count() == 0
    assert SurchargeRule.objects.count() == 0
    assert PriceQuote.objects.count() == 0
    assert PriceQuoteItem.objects.count() == 0
    assert PriceAdjustment.objects.count() == 0
    assert PriceQuoteRequest.objects.count() == 0
    assert PricingIdempotencyRecord.objects.count() == 0
    assert AuditLog.objects.count() == 0


def test_service_code_allow_list_is_not_seeded_and_code_is_immutable():
    assert PricingServiceCode.objects.count() == 0
    first = make_service_code()
    assert PricingServiceCode.objects.count() == 1

    assert_db_rejects(
        lambda: PricingServiceCode.objects.create(
            code=first.code, label="Duplicate"
        )
    )

    first.label = "Updated label"
    first.save()
    assert PricingServiceCode.objects.get(pk=first.pk).label == "Updated label"

    assert_db_rejects(
        lambda: PricingServiceCode.objects.filter(pk=first.pk).update(code="new")
    )


def test_rule_requires_exactly_one_target_and_identity_is_immutable():
    product = make_product()
    service_code = make_service_code()
    group = CustomerGroup.objects.get(code="normal")

    assert_db_rejects(
        lambda: PricingRule.objects.create(
            code="rule-both-targets",
            name="Both",
            product=product,
            service_code=service_code,
        )
    )
    assert_db_rejects(
        lambda: PricingRule.objects.create(
            code="rule-no-target",
            name="None",
        )
    )

    rule = make_rule(product=product, customer_group=group)
    service_rule = make_rule(service_code=service_code)

    assert_db_rejects(
        lambda: PricingRule.objects.create(
            code=rule.code, name="Duplicate", product=make_product()
        )
    )

    rule.description = "Editable description"
    rule.save()
    assert PricingRule.objects.get(pk=rule.pk).description == (
        "Editable description"
    )

    for update_value in (
        {"code": "changed-code"},
        {"name": "Changed name"},
        {"product": make_product()},
        {"product": None, "service_code": service_code},
        {"customer_group": None},
    ):
        assert_db_rejects(
            lambda values=update_value: PricingRule.objects.filter(
                pk=rule.pk
            ).update(**values)
        )

    assert service_rule.service_code_id == service_code.pk


def test_version_field_constraints_and_unique_version_number():
    rule = make_rule()
    now = timezone.now()

    assert_db_rejects(
        lambda: make_version(
            rule, effective_from=now, effective_to=now - timedelta(seconds=1)
        )
    )
    assert_db_rejects(lambda: make_version(rule, minimum_quantity=Decimal("0.5")))
    assert_db_rejects(lambda: make_version(rule, base_price_toman=-1))
    assert_db_rejects(
        lambda: make_version(rule, minimum_charge_toman=-1)
    )
    assert_db_rejects(
        lambda: PricingRuleVersion.objects.create(
            rule=rule,
            version_number=1,
            effective_from=now,
            status="published",
        )
    )
    assert_db_rejects(
        lambda: PricingRuleVersion.objects.create(
            rule=rule,
            version_number=1,
            effective_from=now,
            published_at=now,
        )
    )

    version = make_version(rule, version_number=1)
    assert version.status == "draft"
    assert_db_rejects(
        lambda: make_version(rule, version_number=1)
    )

    assert_db_rejects(
        lambda: PricingRuleVersion.objects.filter(pk=version.pk).update(
            status="invalid"
        )
    )


def test_published_windows_overlap_fail_closed_across_rules():
    now = timezone.now()
    t0 = now - timedelta(days=3)
    t1 = now - timedelta(days=2)
    t2 = now - timedelta(days=1)
    group = CustomerGroup.objects.get(code="normal")
    product = make_product()
    actor = make_actor()

    first_rule = make_rule(product=product, customer_group=group)
    first = make_version(
        first_rule,
        effective_from=t0,
        effective_to=t1,
        actor=actor,
    )
    publish_version(first, actor=actor)

    second_rule = make_rule(product=product, customer_group=group)
    second = make_version(
        second_rule,
        effective_from=t1,
        effective_to=t2,
        actor=actor,
    )
    publish_version(second, actor=actor)

    overlapping_rule = make_rule(product=product, customer_group=group)
    overlapping = make_version(
        overlapping_rule,
        effective_from=t0 + timedelta(hours=12),
        effective_to=t1 + timedelta(hours=12),
        actor=actor,
    )
    assert_db_rejects(lambda: publish_version(overlapping, actor=actor))

    general_rule = make_rule(product=product)
    general = make_version(
        general_rule,
        effective_from=t1,
        effective_to=t2,
        actor=actor,
    )
    publish_version(general, actor=actor)
    assert general.status == "published"


def test_published_version_content_is_frozen_and_retirement_is_lifecycle_only():
    actor = make_actor()
    rule = make_rule()
    version = make_version(rule, actor=actor)
    publish_version(version, actor=actor)

    assert_db_rejects(
        lambda: PricingRuleVersion.objects.filter(pk=version.pk).update(
            base_price_toman=1
        )
    )
    assert_db_rejects(
        lambda: PricingRuleVersion.objects.filter(pk=version.pk).update(
            effective_to=timezone.now() + timedelta(days=10)
        )
    )
    assert_db_rejects(lambda: version.delete())

    version.status = "retired"
    version.retired_by = actor
    version.retired_at = timezone.now()
    version.save()
    assert PricingRuleVersion.objects.get(pk=version.pk).status == "retired"

    assert_db_rejects(
        lambda: PricingRuleVersion.objects.filter(pk=version.pk).update(
            change_summary="changed"
        )
    )
    assert_db_rejects(lambda: version.delete())

    draft = make_version(rule, version_number=2, actor=actor)
    draft.delete()
    assert not PricingRuleVersion.objects.filter(pk=draft.pk).exists()


def test_draft_children_are_editable_but_published_children_freeze():
    actor = make_actor()
    rule = make_rule()
    version = make_version(rule, actor=actor)
    formula = PricingFormula.objects.create(
        version=version,
        code="formula-1",
        label="Formula",
        output_basis="quantity",
        output_unit="pcs",
        ast_json={"type": "number", "value": "1"},
        ast_checksum=HASH_A,
    )
    component = PricingComponent.objects.create(
        version=version,
        code="component-1",
        label="Component",
        component_type="base",
        pricing_basis="formula",
        formula=formula,
    )
    tier = PricingTier.objects.create(
        component=component,
        code="tier-1",
        min_quantity=1,
        max_quantity=100,
        unit_rate=Decimal("1"),
    )
    condition = PricingCondition.objects.create(
        version=version,
        component=component,
        condition_type="quantity_range",
        operator="between",
        min_value=Decimal("1"),
        max_value=Decimal("10"),
    )
    discount = DiscountRule.objects.create(
        version=version,
        code="discount-1",
        label="Discount",
        discount_type="percentage",
        percentage=Decimal("10"),
    )
    surcharge = SurchargeRule.objects.create(
        version=version,
        code="surcharge-1",
        label="Surcharge",
        surcharge_type="fixed_amount",
        amount_toman=100,
    )

    formula.label = "Draft formula"
    formula.save()
    component.internal_notes = "Draft notes"
    component.save()
    tier.unit_rate = Decimal("2")
    tier.save()
    condition.sort_order = 1
    condition.save()
    discount.percentage = Decimal("5")
    discount.save()
    surcharge.amount_toman = 200
    surcharge.save()

    publish_version(version, actor=actor)

    assert_db_rejects(
        lambda: PricingFormula.objects.filter(pk=formula.pk).update(
            label="Changed"
        )
    )
    assert_db_rejects(
        lambda: PricingComponent.objects.filter(pk=component.pk).update(
            label="Changed"
        )
    )
    assert_db_rejects(lambda: tier.delete())
    assert_db_rejects(
        lambda: PricingCondition.objects.filter(pk=condition.pk).update(
            sort_order=2
        )
    )
    assert_db_rejects(
        lambda: DiscountRule.objects.filter(pk=discount.pk).update(
            percentage=Decimal("1")
        )
    )
    assert_db_rejects(
        lambda: SurchargeRule.objects.filter(pk=surcharge.pk).update(
            amount_toman=300
        )
    )
    assert_db_rejects(
        lambda: PricingFormula.objects.create(
            version=version,
            code="new-formula",
            label="New",
            output_basis="toman",
            ast_json={},
            ast_checksum=HASH_B,
        )
    )
    assert_db_rejects(
        lambda: PricingTier.objects.create(
            component=component,
            code="new-tier",
            min_quantity=101,
            unit_rate=Decimal("1"),
        )
    )
    assert_db_rejects(
        lambda: PricingCondition.objects.create(
            version=version,
            condition_type="quantity_range",
        )
    )


def test_draft_children_cannot_reference_another_version():
    actor = make_actor()
    rule = make_rule()
    first = make_version(rule, version_number=1, actor=actor)
    second = make_version(rule, version_number=2, actor=actor)
    formula = PricingFormula.objects.create(
        version=first,
        code="formula-1",
        label="Formula",
        output_basis="toman",
        ast_json={"type": "number", "value": "1"},
        ast_checksum=HASH_A,
    )

    assert_db_rejects(
        lambda: PricingComponent.objects.create(
            version=second,
            code="component-1",
            label="Component",
            component_type="base",
            pricing_basis="formula",
            formula=formula,
        )
    )

    component = PricingComponent.objects.create(
        version=first,
        code="component-1",
        label="Component",
        component_type="base",
        pricing_basis="fixed",
        rate_amount=Decimal("1"),
    )
    assert_db_rejects(
        lambda: PricingCondition.objects.create(
            version=second,
            component=component,
            condition_type="quantity_range",
        )
    )


def test_tier_ranges_do_not_overlap_and_formula_must_match_version():
    actor = make_actor()
    rule = make_rule()
    version = make_version(rule, actor=actor)
    other_version = make_version(rule, version_number=2, actor=actor)
    other_formula = PricingFormula.objects.create(
        version=other_version,
        code="formula-other",
        label="Other",
        output_basis="toman",
        ast_json={"type": "number", "value": "1"},
        ast_checksum=HASH_B,
    )
    component = PricingComponent.objects.create(
        version=version,
        code="component-1",
        label="Component",
        component_type="per_unit",
        pricing_basis="per_unit",
        rate_amount=Decimal("1"),
        unit="pcs",
    )

    PricingTier.objects.create(
        component=component,
        code="tier-1",
        min_quantity=1,
        max_quantity=100,
        unit_rate=Decimal("1"),
    )
    assert_db_rejects(
        lambda: PricingTier.objects.create(
            component=component,
            code="tier-overlap",
            min_quantity=50,
            max_quantity=200,
            unit_rate=Decimal("1"),
        )
    )
    assert_db_rejects(
        lambda: PricingTier.objects.create(
            component=component,
            code="tier-open-overlap",
            min_quantity=99,
            unit_rate=Decimal("1"),
        )
    )
    PricingTier.objects.create(
        component=component,
        code="tier-adjacent",
        min_quantity=100,
        unit_rate=Decimal("1"),
    )
    assert_db_rejects(
        lambda: PricingTier.objects.create(
            component=component,
            code="tier-no-rate",
            min_quantity=300,
        )
    )
    assert_db_rejects(
        lambda: PricingTier.objects.create(
            component=component,
            code="tier-other-formula",
            min_quantity=400,
            formula=other_formula,
        )
    )


def test_quote_header_constraints_and_frozen_content():
    customer = make_customer()
    actor = make_actor()
    now = timezone.now()

    assert_db_rejects(
        lambda: make_quote(
            customer,
            actor=actor,
            valid_from=now,
            valid_until=now,
        )
    )
    assert_db_rejects(
        lambda: make_quote(customer, actor=actor, subtotal_toman=-1)
    )
    assert_db_rejects(
        lambda: make_quote(
            customer,
            actor=actor,
            subtotal_toman=100,
            adjustments_total_toman=0,
            grand_total_toman=99,
        )
    )
    assert_db_rejects(
        lambda: make_quote(customer, actor=actor, snapshot_hash="bad")
    )
    assert_db_rejects(
        lambda: make_quote(customer, actor=actor, currency="IRR")
    )

    quote = make_quote(customer, actor=actor)
    assert_db_rejects(
        lambda: PriceQuote.objects.filter(pk=quote.pk).update(
            snapshot={"tampered": True}
        )
    )
    assert_db_rejects(
        lambda: PriceQuote.objects.filter(pk=quote.pk).update(
            grand_total_toman=1
        )
    )
    assert_db_rejects(lambda: quote.delete())

    quote.status = "accepted"
    quote.accepted_by = actor
    quote.accepted_at = now
    quote.save()
    assert PriceQuote.objects.get(pk=quote.pk).status == "accepted"

    assert_db_rejects(
        lambda: PriceQuote.objects.filter(pk=quote.pk).update(
            accepted_by=make_actor()
        )
    )
    assert_db_rejects(
        lambda: PriceQuote.objects.filter(pk=quote.pk).update(
            status="cancelled",
            cancelled_by=actor,
            cancelled_at=now,
        )
    )


def test_quote_items_and_applied_rule_links_are_immutable():
    actor = make_actor()
    quote = make_quote(actor=actor)
    product = make_product()
    item = make_quote_item(quote, product=product)
    rule = make_rule(product=product)
    version = make_published_version(rule, actor=actor)

    item.applied_rule_versions.add(version)
    assert item.applied_rule_versions.count() == 1

    assert_db_rejects(
        lambda: PriceQuoteItem.objects.filter(pk=item.pk).update(
            quantity=Decimal("2")
        )
    )
    assert_db_rejects(lambda: item.delete())

    link = PriceQuoteItemRuleVersion.objects.get(quote_item=item)
    assert_db_rejects(
        lambda: PriceQuoteItemRuleVersion.objects.filter(pk=link.pk).update(
            rule_version=version
        )
    )
    assert_db_rejects(lambda: link.delete())

    draft_rule = make_rule(product=product)
    draft_version = make_version(draft_rule, actor=actor)
    other_item = make_quote_item(quote, product=product)
    assert_db_rejects(
        lambda: other_item.applied_rule_versions.add(draft_version)
    )


def test_quote_item_constraints():
    quote = make_quote()
    product = make_product()
    service_code = make_service_code()

    assert_db_rejects(
        lambda: PriceQuoteItem.objects.create(
            quote=quote,
            line_number=1,
            item_kind="product",
            product=product,
            service_code=service_code,
            quantity=Decimal("1"),
        )
    )
    assert_db_rejects(
        lambda: PriceQuoteItem.objects.create(
            quote=quote,
            line_number=99,
            item_kind="product",
            quantity=Decimal("1"),
        )
    )
    assert_db_rejects(
        lambda: make_quote_item(quote, product=product, quantity=Decimal("0.5"))
    )

    item = make_quote_item(quote, product=product)
    assert_db_rejects(
        lambda: make_quote_item(quote, product=product, line_number=item.line_number)
    )
    service_item = make_quote_item(quote, service_code=service_code)
    assert service_item.item_kind == "service"


def test_adjustments_are_append_only_and_override_rules_enforced():
    actor = make_actor()
    quote = make_quote(actor=actor)
    product = make_product()
    item = make_quote_item(quote, product=product)
    now = timezone.now()

    discount = PriceAdjustment.objects.create(
        quote=quote,
        item=item,
        kind="discount",
        label="Discount",
        amount_toman=-50,
        sequence=1,
    )
    assert discount.amount_toman == -50

    assert_db_rejects(
        lambda: PriceAdjustment.objects.create(
            quote=quote,
            kind="discount",
            label="Bad discount",
            amount_toman=50,
            sequence=2,
        )
    )
    assert_db_rejects(
        lambda: PriceAdjustment.objects.create(
            quote=quote,
            kind="surcharge",
            label="Bad surcharge",
            amount_toman=-1,
            sequence=2,
        )
    )
    assert_db_rejects(
        lambda: PriceAdjustment.objects.create(
            quote=quote,
            kind="manual_override",
            label="Missing metadata",
            amount_toman=10,
            sequence=2,
        )
    )

    override = PriceAdjustment.objects.create(
        quote=quote,
        kind="manual_override",
        label="Manual override",
        amount_toman=25,
        sequence=3,
        actor=actor,
        request_id="req-override",
        reason="Owner approved synthetic test adjustment",
        before_total_toman=0,
        after_total_toman=25,
        expected_snapshot_hash=HASH_C,
    )
    assert override.kind == "manual_override"

    assert_db_rejects(
        lambda: PriceAdjustment.objects.create(
            quote=quote,
            kind="discount",
            label="Overflow",
            amount_toman=-1,
            sequence=4,
            before_total_toman=0,
        )
    )
    assert_db_rejects(
        lambda: PriceAdjustment.objects.create(
            quote=quote,
            kind="manual_override",
            label="Whitespace reason",
            amount_toman=1,
            sequence=5,
            actor=actor,
            request_id="req",
            reason="   ",
            before_total_toman=0,
            after_total_toman=1,
            expected_snapshot_hash=HASH_C,
        )
    )

    other_quote = make_quote(actor=actor)
    other_item = make_quote_item(other_quote, product=product)
    assert_db_rejects(
        lambda: PriceAdjustment.objects.create(
            quote=quote,
            item=other_item,
            kind="discount",
            label="Wrong quote item",
            amount_toman=-1,
            sequence=6,
        )
    )

    assert_db_rejects(
        lambda: PriceAdjustment.objects.filter(pk=discount.pk).update(
            amount_toman=-60
        )
    )
    assert_db_rejects(lambda: discount.delete())


def test_idempotency_records_are_unique_and_append_only():
    actor = make_actor()
    record = PricingIdempotencyRecord.objects.create(
        actor=actor,
        actor_scope=f"user:{actor.pk}",
        operation="quote.create",
        idempotency_key="key-1",
        request_hash=HASH_A,
        result_type="PriceQuote",
        result_id="quote-id",
        response_hash=HASH_B,
    )

    assert_db_rejects(
        lambda: PricingIdempotencyRecord.objects.create(
            actor=actor,
            actor_scope=record.actor_scope,
            operation=record.operation,
            idempotency_key=record.idempotency_key,
            request_hash=HASH_C,
            result_type="PriceQuote",
            result_id="other",
            response_hash=HASH_C,
        )
    )
    assert_db_rejects(
        lambda: PricingIdempotencyRecord.objects.create(
            actor=actor,
            actor_scope="user:other",
            operation="quote.create",
            idempotency_key="key-bad-hash",
            request_hash="bad",
            result_type="PriceQuote",
            result_id="other",
            response_hash=HASH_C,
        )
    )
    assert_db_rejects(
        lambda: PricingIdempotencyRecord.objects.filter(pk=record.pk).update(
            operation="changed"
        )
    )
    assert_db_rejects(lambda: record.delete())


def test_quote_request_constraints():
    customer = make_customer()
    product = make_product()
    service_code = make_service_code()

    assert_db_rejects(
        lambda: PriceQuoteRequest.objects.create(
            customer=customer,
            product=product,
            service_code=service_code,
        )
    )
    assert_db_rejects(
        lambda: PriceQuoteRequest.objects.create(
            customer=customer,
            status="issued",
        )
    )

    request = PriceQuoteRequest.objects.create(
        customer=customer,
        product=product,
        status="submitted",
    )
    quote = make_quote(customer)
    request.status = "issued"
    request.resulting_quote = quote
    request.save()
    assert PriceQuoteRequest.objects.get(pk=request.pk).status == "issued"

    assert_db_rejects(
        lambda: PriceQuoteRequest.objects.create(
            customer=customer,
            service_code=service_code,
            status="submitted",
            resulting_quote=make_quote(customer),
        )
    )


def test_protected_deletes_are_enforced():
    customer = make_customer()
    actor = make_actor()
    product = make_product()
    service_code = make_service_code()
    rule = make_rule(product=product)
    make_version(rule, actor=actor)
    quote = make_quote(customer, actor=actor)
    make_quote_item(quote, product=product)

    with pytest.raises(ProtectedError):
        product.delete()
    with pytest.raises(ProtectedError):
        customer.delete()
    with pytest.raises(ProtectedError):
        CustomerGroup.objects.get(code="normal").delete()
    with pytest.raises(ProtectedError):
        rule.delete()

    service_rule = make_rule(service_code=service_code)
    with pytest.raises(ProtectedError):
        service_code.delete()
    assert service_rule.service_code_id == service_code.pk
