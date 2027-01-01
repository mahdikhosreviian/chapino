from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.pricing.calculation import (
    QuoteItemInput,
    calculate_quote,
    customer_visible_quote,
)
from apps.pricing.errors import (
    AmbiguousPricingRule,
    MinimumQuantityNotMet,
    PricingInputMismatch,
    PricingSchemaChanged,
)
from apps.pricing.models import (
    AdjustmentKind,
    DiscountRule,
    PricingCondition,
    SurchargeRule,
)
from apps.pricing.services import (
    issue_quote,
    publish_version as publish_version_service,
)
from tests.catalog_helpers import make_product
from tests.pricing_helpers import (
    grant_publisher,
    make_actor,
    make_attribute,
    make_component,
    make_customer,
    make_formula,
    make_published_version,
    make_rule,
    make_tier,
    make_version,
)
from tests.pricing_helpers import publish_version as publish_version_helper

pytestmark = pytest.mark.django_db


def _draft(rule, **overrides):
    overrides.setdefault("effective_from", timezone.now() - timedelta(days=1))
    return make_version(rule, **overrides)


def _calculate(product, quantity=Decimal("1"), **kwargs):
    return calculate_quote(
        customer=kwargs.pop("customer", None) or make_customer(),
        items=[QuoteItemInput(product=product, quantity=quantity, **kwargs)],
        valid_until=timezone.now() + timedelta(days=1),
    )


def test_calculation_order_rounds_each_line_and_applies_minimum_charge():
    product = make_product()
    rule = make_rule(product=product)
    version = _draft(
        rule,
        base_price_toman=1000,
        minimum_quantity=Decimal("2"),
        minimum_charge_toman=5000,
    )
    make_component(version, "fixed", pricing_basis="fixed", rate_amount=Decimal("300"))
    make_component(
        version,
        "per-unit",
        component_type="per_unit",
        pricing_basis="per_unit",
        rate_amount=Decimal("200"),
    )
    DiscountRule.objects.create(
        version=version,
        code="ten-percent",
        label="Ten percent",
        discount_type="percentage",
        percentage=Decimal("10"),
        stacking_behavior="exclusive",
    )
    SurchargeRule.objects.create(
        version=version,
        code="fixed-surcharge",
        label="Fixed surcharge",
        surcharge_type="fixed_amount",
        amount_toman=50,
    )
    publish_version_helper(version)

    result = _calculate(product, Decimal("3"))

    assert result.subtotal_toman == 1900
    assert result.adjustments_total_toman == 3100
    assert result.grand_total_toman == 5000
    assert [adjustment.kind for adjustment in result.adjustments] == [
        AdjustmentKind.DISCOUNT,
        AdjustmentKind.SURCHARGE,
        AdjustmentKind.MINIMUM_CHARGE,
    ]
    assert result.adjustments[0].amount_toman == -190
    assert result.adjustments[2].amount_toman == 3240
    assert result.minimum_floor_toman == 5000
    assert result.lines[0].line_total_toman == 5000


def test_round_half_up_is_applied_to_each_named_component():
    product = make_product()
    rule = make_rule(product=product)
    version = _draft(rule, base_price_toman=0)
    make_component(
        version, "half-up", pricing_basis="fixed", rate_amount=Decimal("1.5")
    )
    make_component(
        version, "half-up-two", pricing_basis="fixed", rate_amount=Decimal("2.5")
    )
    DiscountRule.objects.create(
        version=version,
        code="half-discount",
        label="Half discount",
        discount_type="percentage",
        percentage=Decimal("10"),
        stacking_behavior="exclusive",
    )
    SurchargeRule.objects.create(
        version=version,
        code="minimum-surcharge",
        label="Minimum surcharge",
        surcharge_type="fixed_amount",
        amount_toman=1,
        floor_toman=2,
    )
    publish_version_helper(version)

    result = _calculate(product)

    assert result.subtotal_toman == 5  # 1.5 -> 2, 2.5 -> 3
    assert result.adjustments[0].amount_toman == -1  # 10% of 5 = 0.5 -> 1
    assert result.adjustments[1].amount_toman == 2  # floor wins over amount 1
    assert result.grand_total_toman == 6


def test_tiers_are_half_open_and_default_fallback_is_deterministic():
    product = make_product()
    rule = make_rule(product=product)
    version = _draft(rule)
    component = make_component(
        version,
        "tiered",
        component_type="per_unit",
        pricing_basis="per_unit",
        rate_amount=Decimal("999"),
    )
    make_tier(component, "first", min_quantity=1, max_quantity=10, unit_rate=Decimal("100"))
    make_tier(component, "second", min_quantity=10, unit_rate=Decimal("80"))
    publish_version_helper(version)

    nine = _calculate(product, Decimal("9"))
    ten = _calculate(product, Decimal("10"))
    assert nine.lines[0].components[0].amount_toman == 900
    assert ten.lines[0].components[0].amount_toman == 800
    assert ten.lines[0].components[0].tier_code == "second"


def test_formula_toman_and_quantity_outputs_are_supported():
    product = make_product()
    rule = make_rule(product=product)
    version = _draft(rule, base_price_toman=100)
    toman_formula = make_formula(
        version, "toman", "base_price + quantity * 2", output_basis="toman"
    )
    make_component(
        version, "toman-component", pricing_basis="formula", formula=toman_formula
    )
    quantity_formula = make_formula(
        version, "quantity", "quantity * 2", output_basis="quantity"
    )
    make_component(
        version,
        "quantity-component",
        pricing_basis="formula",
        formula=quantity_formula,
        rate_amount=Decimal("0.5"),
    )
    publish_version_helper(version)

    result = _calculate(product, Decimal("3"))
    assert result.subtotal_toman == 209  # 100 + 106 + 3


def test_attribute_conditions_and_schema_fingerprints_fail_closed_on_drift():
    product = make_product()
    attribute = make_attribute(product, "pages", "integer")
    actor = grant_publisher(make_actor())
    rule = make_rule(product=product)
    version = make_version(
        rule,
        actor=actor,
        effective_from=timezone.now() - timedelta(days=1),
    )
    component = make_component(
        version,
        "pages-fee",
        pricing_basis="fixed",
        rate_amount=Decimal("100"),
    )
    PricingCondition.objects.create(
        version=version,
        component=component,
        condition_type="attribute_comparison",
        attribute_code="pages",
        operator="greater_than_or_equal",
        value_json=10,
    )
    publish_version_service(version.id, actor=actor)

    applies = _calculate(product, Decimal("1"), attributes={"pages": 12})
    skipped = _calculate(product, Decimal("1"), attributes={"pages": 8})
    assert applies.subtotal_toman == 100
    assert skipped.subtotal_toman == 0

    attribute.validation_rules = {"min_value": 0, "max_value": 100}
    attribute.save(update_fields=["validation_rules", "updated_at"])
    with pytest.raises(PricingSchemaChanged):
        _calculate(product, Decimal("1"), attributes={"pages": 12})


def test_minimum_quantity_and_unknown_attributes_fail_closed():
    product = make_product()
    rule = make_rule(product=product)
    make_published_version(
        rule,
        minimum_quantity=Decimal("5"),
        effective_from=timezone.now() - timedelta(days=1),
    )
    with pytest.raises(MinimumQuantityNotMet):
        _calculate(product, Decimal("4"))
    with pytest.raises(PricingInputMismatch):
        _calculate(product, Decimal("5"), attributes={"not-an-attribute": 1})


def test_ambiguous_legacy_published_rows_fail_closed():
    product = make_product()
    rule = make_rule(product=product)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL session_replication_role = replica")
        make_published_version(
            rule,
            version_number=1,
            effective_from=timezone.now() - timedelta(days=2),
            effective_to=None,
        )
        make_published_version(
            rule,
            version_number=2,
            effective_from=timezone.now() - timedelta(days=1),
            effective_to=None,
        )
    with pytest.raises(AmbiguousPricingRule):
        _calculate(product, Decimal("1"))


def test_internal_costs_never_appear_in_customer_visible_output():
    product = make_product()
    actor = make_actor()
    customer = make_customer()
    rule = make_rule(product=product)
    version = _draft(rule, base_price_toman=1000)
    make_component(
        version,
        "supplier-cost",
        component_type="outsourced_supplier",
        pricing_basis="fixed",
        rate_amount=Decimal("250"),
        is_customer_visible=False,
        internal_notes="private supplier cost",
    )
    make_component(
        version,
        "visible-design",
        component_type="design",
        pricing_basis="fixed",
        rate_amount=Decimal("50"),
        is_customer_visible=True,
    )
    publish_version_helper(version)
    quote = issue_quote(
        actor=actor,
        customer=customer,
        items=[QuoteItemInput(product=product, quantity=1)],
        idempotency_key="visible-output-0001",
    )
    visible = customer_visible_quote(quote)
    payload = repr(visible)
    assert "private supplier cost" not in payload
    assert "supplier-cost" not in payload
    assert "rate_amount" not in payload
    assert "internal_breakdown" not in payload
    assert visible["grand_total_toman"] == 1300
    assert visible["items"][0]["components"] == [
        {"label": "Component visible-design", "amount_toman": 50}
    ]
    internal = quote.items.get().internal_breakdown
    assert internal["components"][0]["code"] == "supplier-cost"
