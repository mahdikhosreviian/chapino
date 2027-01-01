import copy
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.catalog.models import ProductProductionMethod, ProductionMethod
from apps.pricing.calculation import (
    CalculatedAdjustment,
    QuoteItemInput,
    _activate_target,
    _adjustment_raw_amount,
    _as_decimal,
    _build_scope,
    _calculate_adjustments,
    _calculate_component,
    _collect_used_formulas,
    _compare_ordered,
    _component_default_amount,
    _component_rate,
    _condition_matches,
    _divide,
    _ensure_schema_current,
    _matches_condition_value,
    _matches_membership,
    _matches_range,
    _matching_adjustment_rules,
    _multiply,
    _normalize_product_attributes,
    _quantity_within_bounds,
    _safe_decimal,
    _select_tier,
    _tier_amount,
    _validate_production_method,
    build_quote_snapshot,
    calculate_quote,
    verify_quote_integrity,
)
from apps.pricing.errors import (
    EmptyQuoteError,
    InvalidPricingInput,
    InvalidPricingTarget,
    PricingInputMismatch,
    PricingSchemaChanged,
    QuoteIntegrityError,
    UnsupportedPricingCalculation,
)
from apps.pricing.models import (
    AdjustmentKind,
    AdjustmentType,
    ConditionOperator,
    ConditionType,
    DiscountRule,
    FormulaOutputBasis,
    PriceAdjustment,
    PriceQuote,
    PriceQuoteItemRuleVersion,
    PricingCondition,
    PricingBasis,
    SurchargeRule,
)
from apps.pricing.money import sum_toman
from apps.pricing.snapshots import hash_payload
from apps.pricing.services import issue_quote
from apps.pricing.validation import attribute_schema_fingerprint
from tests.catalog_helpers import make_product, unique_suffix
from tests.pricing_helpers import (
    make_attribute,
    make_attribute_preset,
    make_component,
    make_customer,
    make_formula,
    make_published_version,
    make_rule,
    make_tier,
    make_version,
    make_actor,
)
from tests.pricing_helpers import publish_version as publish_direct

pytestmark = pytest.mark.django_db


def _condition(**overrides):
    defaults = {
        "component_id": 1,
        "discount_rule_id": None,
        "surcharge_rule_id": None,
        "version_id": 1,
        "condition_type": ConditionType.QUANTITY_RANGE,
        "operator": ConditionOperator.GREATER_THAN_OR_EQUAL,
        "attribute_code": "",
        "value_json": None,
        "min_value": Decimal("1"),
        "max_value": None,
        "production_method_id": None,
        "production_method": None,
        "expected_boolean": None,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _integer_attribute():
    return SimpleNamespace(data_type="integer", options=[], validation_rules={})


def _schema(*, data_type="integer"):
    return {"options": [], "validation_rules": {}, "data_type": data_type}


def _persisted_quote(key):
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=1000,
    )
    make_component(
        version, "base-component", pricing_basis="fixed", rate_amount=Decimal("250")
    )
    DiscountRule.objects.create(
        version=version,
        code="ten-percent",
        label="Ten percent",
        discount_type=AdjustmentType.PERCENTAGE,
        percentage=Decimal("10"),
        stacking_behavior="exclusive",
    )
    publish_direct(version)
    return issue_quote(
        actor=make_actor(),
        customer=make_customer(),
        items=[QuoteItemInput(product=product, quantity=2)],
        idempotency_key=key,
    )


def _mutated_snapshot(quote, mutate):
    fresh = PriceQuote.objects.get(pk=quote.pk)
    fresh.snapshot = copy.deepcopy(fresh.snapshot)
    mutate(fresh.snapshot)
    fresh.snapshot_hash = hash_payload(fresh.snapshot)
    return fresh


def _replica_update(callback):
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL session_replication_role = replica")
        return callback()


def test_input_contracts_and_decimal_helpers_fail_closed():
    with pytest.raises(InvalidPricingInput):
        QuoteItemInput(attributes=[])

    assert _as_decimal("1.50", field="value") == Decimal("1.5")
    assert _safe_decimal(Decimal("2"), field="value") == Decimal("2")
    assert _safe_decimal(3, field="value") == Decimal("3")
    assert _safe_decimal("4.5", field="value") == Decimal("4.5")
    for bad in (None, True, object()):
        with pytest.raises(PricingInputMismatch):
            _safe_decimal(bad, field="value")
    with pytest.raises(PricingInputMismatch):
        _safe_decimal(Decimal("NaN"), field="value")

    with pytest.raises(InvalidPricingInput):
        _divide(Decimal("1"), Decimal("0"), field="value")
    with pytest.raises(InvalidPricingInput):
        _multiply(Decimal("1e999999"), Decimal("10"), field="value")
    with pytest.raises(InvalidPricingInput):
        _divide(Decimal("1e999999"), Decimal("1e-999999"), field="value")


def test_target_and_production_method_validation():
    with pytest.raises(InvalidPricingTarget):
        _activate_target(QuoteItemInput())
    with pytest.raises(InvalidPricingTarget):
        _activate_target(
            QuoteItemInput(
                product=SimpleNamespace(pk=1),
                service_code=SimpleNamespace(pk=1),
            )
        )

    unsaved_product = SimpleNamespace(pk=None)
    with pytest.raises(InvalidPricingTarget):
        _activate_target(QuoteItemInput(product=unsaved_product))

    inactive_product = SimpleNamespace(
        pk=1,
        is_active=False,
        category=SimpleNamespace(is_active=True),
        availability_status="available",
    )
    with pytest.raises(InvalidPricingTarget):
        _activate_target(QuoteItemInput(product=inactive_product))

    discontinued_product = SimpleNamespace(
        pk=1,
        is_active=True,
        category=SimpleNamespace(is_active=True),
        availability_status="discontinued",
    )
    with pytest.raises(InvalidPricingTarget):
        _activate_target(QuoteItemInput(product=discontinued_product))

    active_product = SimpleNamespace(
        pk=1,
        is_active=True,
        category=SimpleNamespace(is_active=True),
        availability_status="available",
    )
    kind, product, service = _activate_target(QuoteItemInput(product=active_product))
    assert kind == "product" and product is active_product and service is None

    with pytest.raises(InvalidPricingTarget):
        _activate_target(QuoteItemInput(service_code=SimpleNamespace(pk=None)))
    inactive_service = SimpleNamespace(pk=1, is_active=False)
    with pytest.raises(InvalidPricingTarget):
        _activate_target(QuoteItemInput(service_code=inactive_service))
    active_service = SimpleNamespace(pk=1, is_active=True)
    kind, product, service = _activate_target(
        QuoteItemInput(service_code=active_service)
    )
    assert kind == "service" and product is None and service is active_service

    product = make_product()
    method = ProductionMethod.objects.create(
        code=f"pm-{unique_suffix()}", name="Production method"
    )
    _validate_production_method(None, None)
    with pytest.raises(PricingInputMismatch):
        _validate_production_method(None, SimpleNamespace(is_active=True))
    with pytest.raises(PricingInputMismatch):
        _validate_production_method(product, SimpleNamespace(is_active=False))
    with pytest.raises(PricingInputMismatch):
        _validate_production_method(product, method)
    ProductProductionMethod.objects.create(
        product=product, production_method=method, is_available=True
    )
    _validate_production_method(product, method)


def test_attribute_normalization_presets_required_files_and_reserved_names():
    product = make_product()
    make_attribute(product, "inactive", "text", is_active=False)
    make_attribute(product, "file_attr", "file")
    make_attribute(product, "required_attr", "text", required=True)
    with pytest.raises(PricingInputMismatch):
        _normalize_product_attributes(product, {"inactive": "text"})
    with pytest.raises(UnsupportedPricingCalculation):
        _normalize_product_attributes(product, {"file_attr": "upload.pdf"})
    with pytest.raises(PricingInputMismatch):
        _normalize_product_attributes(product, {})

    required_file_product = make_product()
    make_attribute(required_file_product, "file_required", "file", required=True)
    with pytest.raises(UnsupportedPricingCalculation):
        _normalize_product_attributes(required_file_product, {})

    preset_product = make_product()
    preset_attribute = make_attribute(preset_product, "pages", "integer")
    make_attribute_preset(preset_attribute, 12)
    values, schema = _normalize_product_attributes(preset_product, {})
    assert values == {"pages": 12}
    assert schema["pages"]["data_type"] == "integer"

    preset_file_product = make_product()
    preset_file = make_attribute(preset_file_product, "file_preset", "file")
    make_attribute_preset(preset_file, "preset.pdf")
    with pytest.raises(UnsupportedPricingCalculation):
        _normalize_product_attributes(preset_file_product, {})

    reserved_product = make_product()
    make_attribute(reserved_product, "quantity", "integer")
    with pytest.raises(PricingSchemaChanged):
        _normalize_product_attributes(reserved_product, {"quantity": 2})
    with pytest.raises(PricingInputMismatch):
        _normalize_product_attributes(reserved_product, {"quantity": 2}, quantity=Decimal(3))
    values, schema = _normalize_product_attributes(
        reserved_product, {"quantity": 2}, quantity=Decimal(2)
    )
    assert values == {"quantity": 2}
    assert _build_scope(Decimal(2), 100, values, schema)["quantity"] == Decimal(2)
    make_attribute(reserved_product, "base_price", "integer")
    with pytest.raises(PricingSchemaChanged):
        _normalize_product_attributes(reserved_product, {"base_price": 2}, quantity=Decimal(2))


def test_optional_attributes_fetch_presets_in_one_query(django_assert_num_queries):
    product = make_product()
    for code in ("pages", "copies", "extras"):
        make_attribute_preset(make_attribute(product, code, "integer"), 5)
    with django_assert_num_queries(1):
        values, _ = _normalize_product_attributes(product, {})
    assert values == {"pages": 5, "copies": 5, "extras": 5}


def test_build_scope_derives_area_weight_and_numeric_values():
    dimension = {"length": "10", "width": "20", "unit": "cm"}
    scope = _build_scope(
        Decimal("1"),
        100,
        {"size": dimension},
        {"size": {"data_type": "dimension"}},
    )
    assert scope["area_m2"] == Decimal("0.02")

    with pytest.raises(PricingInputMismatch):
        _build_scope(
            Decimal("1"),
            100,
            {
                "size": dimension,
                "other_size": dimension,
            },
            {
                "size": {"data_type": "dimension"},
                "other_size": {"data_type": "dimension"},
            },
        )

    scope = _build_scope(
        Decimal("2"),
        100,
        {"area_m2": "2", "weight_gsm": "50", "hours": "3", "color_count": 4},
        {
            "area_m2": {"data_type": "decimal"},
            "weight_gsm": {"data_type": "decimal"},
            "hours": {"data_type": "decimal"},
            "color_count": {"data_type": "integer"},
        },
    )
    assert scope["area_m2"] == Decimal("2")
    assert scope["weight_kg"] == Decimal("0.1")
    assert scope["hours"] == Decimal("3")
    assert scope["color_count"] == Decimal("4")

    scope = _build_scope(
        Decimal("1"),
        100,
        {"weight_kg": "1.5", "pages": 8, "note": "ignored"},
        {
            "weight_kg": {"data_type": "decimal"},
            "pages": {"data_type": "integer"},
            "note": {"data_type": "text"},
        },
    )
    assert scope["weight_kg"] == Decimal("1.5")
    assert scope["pages"] == Decimal("8")
    assert "note" not in scope


def test_condition_matching_covers_ranges_methods_booleans_and_attributes():
    simple = _condition(
        condition_type=ConditionType.QUANTITY_RANGE,
        operator=ConditionOperator.BETWEEN,
        min_value=Decimal("2"),
        max_value=Decimal("5"),
    )
    assert _condition_matches(
        simple,
        quantity=Decimal("3"),
        values={},
        schema_snapshot={},
        scope={},
        selected_production_method=None,
    )

    color_condition = _condition(
        condition_type=ConditionType.COLOR_COUNT_RANGE,
        operator=ConditionOperator.GREATER_THAN,
        min_value=Decimal("2"),
    )
    with pytest.raises(PricingInputMismatch):
        _condition_matches(
            color_condition,
            quantity=Decimal("1"),
            values={},
            schema_snapshot={},
            scope={},
            selected_production_method=None,
        )
    assert _condition_matches(
        color_condition,
        quantity=Decimal("1"),
        values={},
        schema_snapshot={},
        scope={"color_count": Decimal("3")},
        selected_production_method=None,
    )

    method_condition = _condition(
        condition_type=ConditionType.PRODUCTION_METHOD,
        operator=ConditionOperator.EQUALS,
        production_method_id=None,
    )
    with pytest.raises(UnsupportedPricingCalculation):
        _condition_matches(
            method_condition,
            quantity=Decimal("1"),
            values={},
            schema_snapshot={},
            scope={},
            selected_production_method=None,
        )
    method_condition.production_method_id = 5
    assert not _condition_matches(
        method_condition,
        quantity=Decimal("1"),
        values={},
        schema_snapshot={},
        scope={},
        selected_production_method=None,
    )
    assert not _condition_matches(
        method_condition,
        quantity=Decimal("1"),
        values={},
        schema_snapshot={},
        scope={},
        selected_production_method=SimpleNamespace(id=6),
    )
    assert _condition_matches(
        method_condition,
        quantity=Decimal("1"),
        values={},
        schema_snapshot={},
        scope={},
        selected_production_method=SimpleNamespace(id=5),
    )

    boolean_condition = _condition(
        condition_type=ConditionType.BOOLEAN_FLAG,
        operator=ConditionOperator.IS_TRUE,
        attribute_code="rush",
        expected_boolean=True,
    )
    assert not _condition_matches(
        boolean_condition,
        quantity=Decimal("1"),
        values={},
        schema_snapshot={},
        scope={},
        selected_production_method=None,
    )
    with pytest.raises(PricingSchemaChanged):
        _condition_matches(
            boolean_condition,
            quantity=Decimal("1"),
            values={"rush": "yes"},
            schema_snapshot={"rush": _schema(data_type="boolean")},
            scope={},
            selected_production_method=None,
        )
    assert _condition_matches(
        boolean_condition,
        quantity=Decimal("1"),
        values={"rush": True},
        schema_snapshot={"rush": _schema(data_type="boolean")},
        scope={},
        selected_production_method=None,
    )

    comparison = _condition(
        condition_type=ConditionType.ATTRIBUTE_COMPARISON,
        operator=ConditionOperator.EQUALS,
        attribute_code="pages",
        value_json=10,
    )
    assert not _condition_matches(
        comparison,
        quantity=Decimal("1"),
        values={},
        schema_snapshot={},
        scope={},
        selected_production_method=None,
    )
    assert _condition_matches(
        comparison,
        quantity=Decimal("1"),
        values={"pages": 10},
        schema_snapshot={"pages": _schema()},
        scope={},
        selected_production_method=None,
    )

    unsupported = _condition(condition_type="other")
    with pytest.raises(UnsupportedPricingCalculation):
        _condition_matches(
            unsupported,
            quantity=Decimal("1"),
            values={},
            schema_snapshot={},
            scope={},
            selected_production_method=None,
        )


def test_condition_value_membership_ranges_and_ordering():
    attribute = _integer_attribute()
    membership = SimpleNamespace(
        operator=ConditionOperator.IN, value_json=[2, 3], min_value=None, max_value=None
    )
    assert _matches_condition_value(membership, attribute, 2)
    assert not _matches_condition_value(membership, attribute, 4)
    membership.operator = ConditionOperator.NOT_IN
    assert _matches_condition_value(membership, attribute, 4)

    between = SimpleNamespace(
        operator=ConditionOperator.BETWEEN,
        value_json=None,
        min_value=2,
        max_value=5,
    )
    assert _matches_condition_value(between, attribute, 3)
    assert not _matches_condition_value(between, attribute, 6)

    equals = SimpleNamespace(
        operator=ConditionOperator.EQUALS,
        value_json=2,
        min_value=None,
        max_value=None,
    )
    assert _matches_condition_value(equals, attribute, 2)
    equals.operator = ConditionOperator.NOT_EQUALS
    assert _matches_condition_value(equals, attribute, 3)

    for operator in (
        ConditionOperator.LESS_THAN,
        ConditionOperator.LESS_THAN_OR_EQUAL,
        ConditionOperator.GREATER_THAN,
        ConditionOperator.GREATER_THAN_OR_EQUAL,
    ):
        condition = SimpleNamespace(
            operator=operator,
            value_json=2,
            min_value=None,
            max_value=None,
        )
        assert isinstance(_matches_condition_value(condition, attribute, 2), bool)

    unsupported = SimpleNamespace(
        operator=ConditionOperator.IS_TRUE,
        value_json="x",
        min_value=None,
        max_value=None,
    )
    with pytest.raises(UnsupportedPricingCalculation):
        _matches_condition_value(
            unsupported,
            SimpleNamespace(data_type="text", options=[], validation_rules={}),
            "x",
        )

    invalid_membership = SimpleNamespace(
        operator=ConditionOperator.IN, value_json=[], min_value=None, max_value=None
    )
    with pytest.raises(UnsupportedPricingCalculation):
        _matches_condition_value(invalid_membership, attribute, 1)

    multi_choice = SimpleNamespace(
        data_type="multi_choice", options=["a", "b", "c"], validation_rules={}
    )
    assert _matches_membership(multi_choice, ["a", "b"], ["a", "b", "c"])
    assert not _matches_membership(multi_choice, ["a", "z"], ["a", "b"])
    assert _matches_membership(
        SimpleNamespace(data_type="text", options=[], validation_rules={}),
        "a",
        ["a", "b"],
    )

    for operator, bound, expected in (
        (ConditionOperator.BETWEEN, (2, 5), True),
        (ConditionOperator.LESS_THAN, (5, None), True),
        (ConditionOperator.LESS_THAN_OR_EQUAL, (3, None), True),
        (ConditionOperator.GREATER_THAN, (None, 2), True),
        (ConditionOperator.GREATER_THAN_OR_EQUAL, (None, 3), True),
    ):
        condition = SimpleNamespace(
            operator=operator,
            min_value=Decimal(bound[0]) if bound[0] is not None else None,
            max_value=Decimal(bound[1]) if bound[1] is not None else None,
        )
        assert _matches_range(Decimal("3"), condition) is expected

    with pytest.raises(UnsupportedPricingCalculation):
        _matches_range(
            Decimal("3"),
            SimpleNamespace(
                operator=ConditionOperator.EQUALS, min_value=None, max_value=None
            ),
        )

    for operator in (
        ConditionOperator.LESS_THAN,
        ConditionOperator.LESS_THAN_OR_EQUAL,
        ConditionOperator.GREATER_THAN,
        ConditionOperator.GREATER_THAN_OR_EQUAL,
    ):
        assert isinstance(_compare_ordered(Decimal("2"), Decimal("3"), operator, field="x"), bool)
    with pytest.raises(UnsupportedPricingCalculation):
        _compare_ordered(
            Decimal("2"), Decimal("3"), ConditionOperator.EQUALS, field="x"
        )


def test_component_rate_defaults_formulas_and_basis_variants(monkeypatch):
    with pytest.raises(UnsupportedPricingCalculation):
        _component_rate(SimpleNamespace(rate_amount=None))

    percentage = SimpleNamespace(
        pricing_basis=PricingBasis.PERCENTAGE,
        percentage_rate=None,
    )
    with pytest.raises(UnsupportedPricingCalculation):
        _component_default_amount(percentage, {}, Decimal("1"), Decimal("100"))
    percentage.percentage_rate = Decimal("10")
    assert _component_default_amount(
        percentage, {}, Decimal("1"), Decimal("100")
    ) == Decimal("10")

    monkeypatch.setattr(
        "apps.pricing.calculation._evaluate_stored_formula",
        lambda formula, scope: Decimal("5"),
    )
    formula_component = SimpleNamespace(
        pricing_basis=PricingBasis.FORMULA,
        formula_id=None,
        formula=None,
        rate_amount=None,
    )
    with pytest.raises(UnsupportedPricingCalculation):
        _component_default_amount(
            formula_component, {}, Decimal("2"), Decimal("100")
        )
    formula_component.formula_id = 1
    formula_component.formula = SimpleNamespace(output_basis=FormulaOutputBasis.TOMAN)
    assert _component_default_amount(
        formula_component, {}, Decimal("2"), Decimal("100")
    ) == Decimal("5")
    formula_component.formula.output_basis = FormulaOutputBasis.QUANTITY
    with pytest.raises(UnsupportedPricingCalculation):
        _component_default_amount(
            formula_component, {}, Decimal("2"), Decimal("100")
        )
    formula_component.rate_amount = Decimal("3")
    assert _component_default_amount(
        formula_component, {}, Decimal("2"), Decimal("100")
    ) == Decimal("15")
    formula_component.formula.output_basis = FormulaOutputBasis.OTHER
    with pytest.raises(UnsupportedPricingCalculation):
        _component_default_amount(
            formula_component, {}, Decimal("2"), Decimal("100")
        )

    def component(basis, **overrides):
        values = {
            "pricing_basis": basis,
            "rate_amount": Decimal("10"),
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    assert _component_default_amount(
        component(PricingBasis.FIXED), {}, Decimal("2"), Decimal("100")
    ) == Decimal("10")
    assert _component_default_amount(
        component(PricingBasis.PER_UNIT), {}, Decimal("2"), Decimal("100")
    ) == Decimal("20")
    assert _component_default_amount(
        component(PricingBasis.PER_QUANTITY), {}, Decimal("2"), Decimal("100")
    ) == Decimal("20")
    assert _component_default_amount(
        component(PricingBasis.PER_AREA_M2), {"area_m2": Decimal("2")}, Decimal("1"), Decimal("100")
    ) == Decimal("20")
    with pytest.raises(PricingInputMismatch):
        _component_default_amount(
            component(PricingBasis.PER_AREA_M2), {}, Decimal("1"), Decimal("100")
        )
    assert _component_default_amount(
        component(PricingBasis.PER_THOUSAND), {}, Decimal("100"), Decimal("1")
    ) == Decimal("1")
    assert _component_default_amount(
        component(PricingBasis.PER_HOUR), {"hours": Decimal("2")}, Decimal("1"), Decimal("1")
    ) == Decimal("20")
    with pytest.raises(PricingInputMismatch):
        _component_default_amount(
            component(PricingBasis.PER_HOUR), {}, Decimal("1"), Decimal("1")
        )
    assert _component_default_amount(
        component(PricingBasis.PER_KILOGRAM),
        {"weight_kg": Decimal("2")},
        Decimal("1"),
        Decimal("1"),
    ) == Decimal("20")
    with pytest.raises(PricingInputMismatch):
        _component_default_amount(
            component(PricingBasis.PER_KILOGRAM), {}, Decimal("1"), Decimal("1")
        )
    with pytest.raises(UnsupportedPricingCalculation):
        _component_default_amount(
            component(PricingBasis.OTHER), {}, Decimal("1"), Decimal("1")
        )


def test_tier_amount_mechanisms_and_formula_branches(monkeypatch):
    monkeypatch.setattr(
        "apps.pricing.calculation._evaluate_stored_formula",
        lambda formula, scope: Decimal("5"),
    )
    component = SimpleNamespace(pricing_basis=PricingBasis.PER_UNIT)
    percentage_tier = SimpleNamespace(
        percentage_rate=Decimal("50"),
        formula_id=None,
        formula=None,
        unit_rate=None,
    )
    assert _tier_amount(
        percentage_tier, component, {}, Decimal("2"), Decimal("200")
    ) == Decimal("100")

    formula_tier = SimpleNamespace(
        percentage_rate=None,
        formula_id=1,
        formula=SimpleNamespace(output_basis=FormulaOutputBasis.TOMAN),
        unit_rate=None,
    )
    assert _tier_amount(
        formula_tier, component, {}, Decimal("2"), Decimal("200")
    ) == Decimal("5")
    formula_tier.formula.output_basis = FormulaOutputBasis.QUANTITY
    with pytest.raises(UnsupportedPricingCalculation):
        _tier_amount(formula_tier, component, {}, Decimal("2"), Decimal("200"))
    formula_tier.unit_rate = Decimal("3")
    assert _tier_amount(
        formula_tier, component, {}, Decimal("2"), Decimal("200")
    ) == Decimal("15")
    formula_tier.formula.output_basis = FormulaOutputBasis.OTHER
    with pytest.raises(UnsupportedPricingCalculation):
        _tier_amount(formula_tier, component, {}, Decimal("2"), Decimal("200"))

    rate_tier = SimpleNamespace(
        percentage_rate=None, formula_id=None, formula=None, unit_rate=Decimal("4")
    )
    assert _tier_amount(
        rate_tier, component, {}, Decimal("3"), Decimal("200")
    ) == Decimal("12")
    rate_tier.unit_rate = None
    with pytest.raises(UnsupportedPricingCalculation):
        _tier_amount(rate_tier, component, {}, Decimal("3"), Decimal("200"))


def test_component_calculation_applies_method_conditions_tiers_and_fallback():
    version = make_version(make_rule())
    component = make_component(
        version,
        "tiered",
        component_type="per_unit",
        pricing_basis="per_unit",
        rate_amount=Decimal("999"),
    )
    make_tier(
        component,
        "second",
        min_quantity=10,
        unit_rate=Decimal("5"),
    )
    nine = _calculate_component(
        component,
        scope={"quantity": Decimal("9")},
        quantity=Decimal("9"),
        base_price=Decimal("0"),
        selected_production_method=None,
        values={},
        schema_snapshot={},
    )
    assert nine.amount_toman == 8991
    assert nine.tier_code == ""
    ten = _calculate_component(
        component,
        scope={"quantity": Decimal("10")},
        quantity=Decimal("10"),
        base_price=Decimal("0"),
        selected_production_method=None,
        values={},
        schema_snapshot={},
    )
    assert ten.amount_toman == 50
    assert ten.tier_code == "second"
    assert _select_tier(component, Decimal("1")) is None

    method = ProductionMethod.objects.create(
        code=f"pm-{unique_suffix()}", name="Method"
    )
    filtered = make_component(
        version,
        "filtered",
        pricing_basis="fixed",
        rate_amount=Decimal("10"),
        production_method=method,
    )
    assert (
        _calculate_component(
            filtered,
            scope={},
            quantity=Decimal("1"),
            base_price=Decimal("0"),
            selected_production_method=None,
            values={},
            schema_snapshot={},
        )
        is None
    )
    assert (
        _calculate_component(
            filtered,
            scope={},
            quantity=Decimal("1"),
            base_price=Decimal("0"),
            selected_production_method=SimpleNamespace(id=uuid4()),
            values={},
            schema_snapshot={},
        )
        is None
    )
    assert (
        _calculate_component(
            filtered,
            scope={},
            quantity=Decimal("1"),
            base_price=Decimal("0"),
            selected_production_method=SimpleNamespace(id=method.id),
            values={},
            schema_snapshot={},
        ).amount_toman
        == 10
    )

    conditioned = make_component(
        version,
        "conditioned",
        pricing_basis="fixed",
        rate_amount=Decimal("20"),
    )
    PricingCondition.objects.create(
        version=version,
        component=conditioned,
        condition_type=ConditionType.QUANTITY_RANGE,
        operator=ConditionOperator.GREATER_THAN,
        min_value=Decimal("5"),
    )
    assert (
        _calculate_component(
            conditioned,
            scope={},
            quantity=Decimal("5"),
            base_price=Decimal("0"),
            selected_production_method=None,
            values={},
            schema_snapshot={},
        )
        is None
    )


def test_adjustment_matching_amounts_and_accumulation():
    version = make_version(make_rule())
    inactive = DiscountRule.objects.create(
        version=version,
        code="inactive",
        label="Inactive",
        discount_type=AdjustmentType.PERCENTAGE,
        percentage=Decimal("10"),
        is_active=False,
        priority=0,
    )
    out_of_bounds = DiscountRule.objects.create(
        version=version,
        code="bounds",
        label="Bounds",
        discount_type=AdjustmentType.PERCENTAGE,
        percentage=Decimal("10"),
        min_quantity=Decimal("5"),
        priority=1,
    )
    exclusive = DiscountRule.objects.create(
        version=version,
        code="exclusive",
        label="Exclusive",
        discount_type=AdjustmentType.PERCENTAGE,
        percentage=Decimal("10"),
        stacking_behavior="exclusive",
        priority=2,
    )
    stackable = DiscountRule.objects.create(
        version=version,
        code="stackable",
        label="Stackable",
        discount_type=AdjustmentType.PERCENTAGE,
        percentage=Decimal("10"),
        stacking_behavior="stackable",
        priority=3,
    )

    rules = version.discount_rules.all()
    matched = _matching_adjustment_rules(
        rules,
        quantity=Decimal("1"),
        values={},
        schema_snapshot={},
        scope={},
        method=None,
    )
    assert [rule.code for rule in matched] == ["exclusive"]
    assert inactive not in matched
    assert out_of_bounds not in matched
    assert stackable not in matched

    with pytest.raises(UnsupportedPricingCalculation):
        _adjustment_raw_amount(
            SimpleNamespace(percentage=None, amount_toman=1, cap_toman=None, floor_toman=None),
            subtotal=Decimal("10"),
            adjustment_type="other",
        )
    with pytest.raises(UnsupportedPricingCalculation):
        _adjustment_raw_amount(
            SimpleNamespace(percentage=None, amount_toman=None, cap_toman=None, floor_toman=None),
            subtotal=Decimal("10"),
            adjustment_type=AdjustmentType.FIXED_AMOUNT,
        )
    assert _adjustment_raw_amount(
        SimpleNamespace(percentage=None, amount_toman=50, cap_toman=20, floor_toman=None),
        subtotal=Decimal("10"),
        adjustment_type=AdjustmentType.FIXED_AMOUNT,
    ) == Decimal("20")
    assert _adjustment_raw_amount(
        SimpleNamespace(percentage=None, amount_toman=5, cap_toman=None, floor_toman=10),
        subtotal=Decimal("10"),
        adjustment_type=AdjustmentType.FIXED_AMOUNT,
    ) == Decimal("10")

    assert _quantity_within_bounds(
        SimpleNamespace(min_quantity=Decimal("2"), max_quantity=Decimal("4")),
        Decimal("2"),
    )
    assert not _quantity_within_bounds(
        SimpleNamespace(min_quantity=Decimal("2"), max_quantity=Decimal("4")),
        Decimal("1"),
    )
    assert not _quantity_within_bounds(
        SimpleNamespace(min_quantity=Decimal("2"), max_quantity=Decimal("4")),
        Decimal("4"),
    )

    adjustments, next_sequence = _calculate_adjustments(
        version=version,
        quantity=Decimal("1"),
        values={},
        schema_snapshot={},
        scope={},
        method=None,
        subtotal_toman=100,
        next_sequence=1,
    )
    assert [adjustment.kind for adjustment in adjustments] == ["discount"]
    assert adjustments[0].amount_toman == -10
    assert next_sequence == 2

    zero_version = make_version(make_rule())
    DiscountRule.objects.create(
        version=zero_version,
        code="zero-discount",
        label="Zero",
        discount_type=AdjustmentType.PERCENTAGE,
        percentage=Decimal("0"),
        stacking_behavior="exclusive",
    )
    SurchargeRule.objects.create(
        version=zero_version,
        code="zero-surcharge",
        label="Zero",
        surcharge_type=AdjustmentType.FIXED_AMOUNT,
        amount_toman=0,
    )
    zero_adjustments, _ = _calculate_adjustments(
        version=zero_version,
        quantity=Decimal("1"),
        values={},
        schema_snapshot={},
        scope={},
        method=None,
        subtotal_toman=10,
        next_sequence=1,
    )
    assert zero_adjustments == []

    capacity_version = make_version(make_rule())
    DiscountRule.objects.create(
        version=capacity_version,
        code="all",
        label="All",
        discount_type=AdjustmentType.PERCENTAGE,
        percentage=Decimal("100"),
        stacking_behavior="exclusive",
        priority=0,
    )
    DiscountRule.objects.create(
        version=capacity_version,
        code="extra",
        label="Extra",
        discount_type=AdjustmentType.PERCENTAGE,
        percentage=Decimal("10"),
        stacking_behavior="exclusive",
        priority=1,
    )
    capacity_adjustments, _ = _calculate_adjustments(
        version=capacity_version,
        quantity=Decimal("1"),
        values={},
        schema_snapshot={},
        scope={},
        method=None,
        subtotal_toman=10,
        next_sequence=1,
    )
    assert len(capacity_adjustments) == 1
    assert capacity_adjustments[0].amount_toman == -10


def test_collect_used_formulas_includes_component_and_tier_formulas():
    version = make_version(make_rule())
    component_formula = make_formula(version, "component-formula", "quantity * 2")
    make_component(
        version,
        "formula-component",
        pricing_basis="formula",
        formula=component_formula,
    )
    tier_formula = make_formula(version, "tier-formula", "quantity * 3")
    tier_component = make_component(
        version,
        "tier-component",
        component_type="per_unit",
        pricing_basis="per_unit",
    )
    tier = make_tier(
        tier_component, "tier", min_quantity=1, formula=tier_formula
    )
    formulas = _collect_used_formulas(
        list(version.components.all()), [tier]
    )
    assert list(formulas) == ["component-formula", "tier-formula"]
    assert formulas["tier-formula"]["output_basis"] == "toman"


def test_calculate_quote_minimum_charge_not_triggered_and_input_errors():
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=1000,
        minimum_charge_toman=100,
    )
    publish_direct(version)
    customer = make_customer()
    result = calculate_quote(
        customer=customer,
        items=[QuoteItemInput(product=product, quantity=1)],
        valid_until=timezone.now() + timedelta(days=1),
    )
    assert result.lines[0].line_total_toman == 1000
    assert result.lines[0].minimum_floor_toman == 100
    assert all(
        adjustment.kind != AdjustmentKind.MINIMUM_CHARGE
        for adjustment in result.lines[0].adjustments
    )

    with pytest.raises(InvalidPricingInput):
        calculate_quote(
            customer=None,
            items=[],
            valid_until=timezone.now() + timedelta(days=1),
        )
    with pytest.raises(EmptyQuoteError):
        calculate_quote(
            customer=customer,
            items=[],
            valid_until=timezone.now() + timedelta(days=1),
        )
    now = timezone.now()
    with pytest.raises(InvalidPricingInput):
        calculate_quote(
            customer=customer,
            items=[object()],
            valid_from=now,
            valid_until=now,
        )
    with pytest.raises(InvalidPricingInput):
        calculate_quote(
            customer=customer,
            items=[object()],
            valid_until=now + timedelta(days=1),
        )

    from apps.customers.models import CustomerGroup

    inactive_group = CustomerGroup.objects.create(
        code=f"inactive-{unique_suffix()}",
        name="Inactive group",
        is_active=False,
    )
    customer.group = inactive_group
    customer.save(update_fields=["group", "updated_at"])
    with pytest.raises(InvalidPricingTarget):
        calculate_quote(
            customer=customer,
            items=[object()],
            valid_until=now + timedelta(days=1),
        )


def test_build_quote_snapshot_accepts_extra_adjustments_and_floor_violations():
    product = make_product()
    rule = make_rule(product=product)
    version = make_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=100,
    )
    publish_direct(version)
    customer = make_customer()
    now = timezone.now()
    result = calculate_quote(
        customer=customer,
        items=[QuoteItemInput(product=product, quantity=1)],
        valid_until=now + timedelta(days=1),
    )
    extra = CalculatedAdjustment(
        kind=AdjustmentKind.MANUAL_OVERRIDE,
        source_reference="manual",
        label="Manual",
        amount_toman=25,
        sequence=99,
        snapshot={"kind": AdjustmentKind.MANUAL_OVERRIDE},
        rule_code="manual",
    )
    snapshot, adjustments, subtotal, adjustments_total, grand_total = (
        build_quote_snapshot(
            quote_number="Q-TEST",
            customer=customer,
            customer_group=customer.group,
            effective_at=now,
            valid_from=now,
            valid_until=now + timedelta(days=1),
            currency="TOM",
            pricing_policy_version=result.pricing_policy_version,
            rounding_policy=result.rounding_policy,
            lines=list(result.lines),
            extra_adjustments=[extra],
        )
    )
    assert subtotal == 100
    assert adjustments_total == 25
    assert grand_total == 125
    assert snapshot["adjustments"][-1]["line_number"] is None
    assert adjustments[-1] is extra

    fake_line = SimpleNamespace(
        line_number=1,
        adjustments=(),
        subtotal_toman=0,
        minimum_floor_toman=50,
        snapshot={},
    )
    with pytest.raises(UnsupportedPricingCalculation):
        build_quote_snapshot(
            quote_number="Q-FLOOR",
            customer=customer,
            customer_group=None,
            effective_at=now,
            valid_from=now,
            valid_until=now + timedelta(days=1),
            currency="TOM",
            pricing_policy_version="1",
            rounding_policy="ROUND_HALF_UP",
            lines=[fake_line],
        )


def test_verify_quote_integrity_detects_snapshot_header_and_item_tampering():
    quote = _persisted_quote("integrity-branches-0001")

    empty = PriceQuote.objects.get(pk=quote.pk)
    empty.snapshot = {}
    empty.snapshot_hash = hash_payload({})
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(empty)

    bad_hash = PriceQuote.objects.get(pk=quote.pk)
    bad_hash.snapshot_hash = "0" * 64
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(bad_hash)

    for mutate in (
        lambda snapshot: snapshot.__setitem__("quote", "bad"),
        lambda snapshot: snapshot["quote"].__setitem__(
            "grand_total_toman", snapshot["quote"]["grand_total_toman"] + 1
        ),
        lambda snapshot: snapshot["quote"].__setitem__(
            "subtotal_toman", snapshot["quote"]["subtotal_toman"] + 1
        ),
        lambda snapshot: snapshot["quote"].__setitem__(
            "adjustments_total_toman",
            snapshot["quote"]["adjustments_total_toman"] + 1,
        ),
        lambda snapshot: snapshot["quote"].__setitem__("currency", "USD"),
        lambda snapshot: snapshot.__setitem__("items", []),
        lambda snapshot: snapshot.__setitem__("items", "bad"),
        lambda snapshot: snapshot["items"].append(
            dict(snapshot["items"][0], line_number=2)
        ),
        lambda snapshot: snapshot["items"][0].__setitem__("line_number", 99),
        lambda snapshot: snapshot["items"][0].__setitem__(
            "line_total_toman", snapshot["items"][0]["line_total_toman"] + 1
        ),
    ):
        tampered = _mutated_snapshot(quote, mutate)
        with pytest.raises(QuoteIntegrityError):
            verify_quote_integrity(tampered)

    def change_breakdown_line_total():
        item = quote.items.get()
        item.internal_breakdown = copy.deepcopy(item.internal_breakdown)
        item.internal_breakdown["line_total_toman"] += 1
        item.save(update_fields=["internal_breakdown"])
        return PriceQuote.objects.get(pk=quote.pk)

    tampered = _replica_update(change_breakdown_line_total)
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(tampered)

    def change_breakdown_subtotal():
        item = quote.items.get()
        item.internal_breakdown = copy.deepcopy(item.internal_breakdown)
        item.internal_breakdown["subtotal_toman"] += 1
        item.save(update_fields=["internal_breakdown"])
        return PriceQuote.objects.get(pk=quote.pk)

    tampered = _replica_update(change_breakdown_subtotal)
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(tampered)


def test_verify_quote_integrity_detects_links_and_adjustment_tampering():
    quote = _persisted_quote("integrity-branches-0002")
    item = quote.items.get()

    def create_extra_link():
        version = make_version(
            make_rule(product=item.product),
            version_number=50,
            effective_from=timezone.now() - timedelta(days=1),
        )
        version.status = "published"
        version.published_by = make_actor()
        version.published_at = timezone.now()
        version.save()
        PriceQuoteItemRuleVersion.objects.create(
            quote_item=item, rule_version=version
        )
        return PriceQuote.objects.get(pk=quote.pk)

    tampered = _replica_update(create_extra_link)
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(tampered)

    for mutate in (
        lambda snapshot: snapshot.__setitem__("adjustments", None),
        lambda snapshot: snapshot.__setitem__("adjustments", []),
        lambda snapshot: snapshot["adjustments"][0].__setitem__("kind", "manual_override"),
        lambda snapshot: snapshot["adjustments"][0].__setitem__(
            "amount_toman", snapshot["adjustments"][0]["amount_toman"] + 1
        ),
        lambda snapshot: snapshot["adjustments"][0].__setitem__(
            "sequence", snapshot["adjustments"][0]["sequence"] + 1
        ),
        lambda snapshot: snapshot["adjustments"][0].__setitem__("line_number", 99),
    ):
        tampered = _mutated_snapshot(quote, mutate)
        with pytest.raises(QuoteIntegrityError):
            verify_quote_integrity(tampered)

    def add_quote_level_adjustment():
        adjustment = PriceAdjustment.objects.create(
            quote=quote,
            item=None,
            kind=AdjustmentKind.MANUAL_OVERRIDE,
            source_reference="manual",
            label="Manual override",
            amount_toman=100,
            sequence=quote.adjustments.count() + 1,
            actor=make_actor(),
            request_id="req-integrity-branch",
            reason="Synthetic branch test",
            before_total_toman=quote.grand_total_toman,
            after_total_toman=quote.grand_total_toman + 100,
            expected_snapshot_hash=quote.snapshot_hash,
        )
        return adjustment

    adjustment = add_quote_level_adjustment()

    def mislabel_quote_level(snapshot):
        snapshot["adjustments"].append(
            {
                "line_number": 1,
                "kind": adjustment.kind,
                "source_reference": adjustment.source_reference,
                "label": adjustment.label,
                "amount_toman": adjustment.amount_toman,
                "sequence": adjustment.sequence,
                "snapshot": {},
            }
        )

    tampered = _mutated_snapshot(quote, mislabel_quote_level)
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(tampered)


def test_verify_quote_integrity_detects_total_and_floor_tampering():
    quote = _persisted_quote("integrity-branches-0003")

    def change_line_total():
        item = quote.items.get()
        item.line_total_toman += 1
        item.internal_breakdown = copy.deepcopy(item.internal_breakdown)
        item.internal_breakdown["line_total_toman"] = item.line_total_toman
        item.save(update_fields=["line_total_toman", "internal_breakdown"])
        return PriceQuote.objects.get(pk=quote.pk)

    fresh_quote = _mutated_snapshot(
        quote,
        lambda snapshot: snapshot["items"][0].__setitem__(
            "line_total_toman", snapshot["items"][0]["line_total_toman"] + 1
        ),
    )
    tampered = _replica_update(change_line_total)
    tampered.snapshot = fresh_quote.snapshot
    tampered.snapshot_hash = fresh_quote.snapshot_hash
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(tampered)

    quote = _persisted_quote("integrity-branches-0004")

    def change_adjustment_amount():
        adjustment = quote.adjustments.get()
        adjustment.amount_toman -= 1000
        adjustment.save(update_fields=["amount_toman"])
        return PriceQuote.objects.get(pk=quote.pk)

    def bump_snapshot_adjustment(snapshot):
        snapshot["adjustments"][0]["amount_toman"] -= 1000

    tampered = _mutated_snapshot(quote, bump_snapshot_adjustment)
    db_quote = _replica_update(change_adjustment_amount)
    db_quote.snapshot = tampered.snapshot
    db_quote.snapshot_hash = tampered.snapshot_hash
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(db_quote)

    quote = _persisted_quote("integrity-branches-0005")

    def change_subtotal():
        item = quote.items.get()
        item.internal_breakdown = copy.deepcopy(item.internal_breakdown)
        item.internal_breakdown["subtotal_toman"] += 5
        item.save(update_fields=["internal_breakdown"])
        return PriceQuote.objects.get(pk=quote.pk)

    tampered = _mutated_snapshot(
        quote,
        lambda snapshot: snapshot["items"][0].__setitem__(
            "subtotal_toman", snapshot["items"][0]["subtotal_toman"] + 5
        ),
    )
    db_quote = _replica_update(change_subtotal)
    db_quote.snapshot = tampered.snapshot
    db_quote.snapshot_hash = tampered.snapshot_hash
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(db_quote)

    quote = _persisted_quote("integrity-branches-0006")
    tampered = _mutated_snapshot(
        quote,
        lambda snapshot: snapshot["quote"].__setitem__("minimum_floor_toman", "bad"),
    )
    with pytest.raises(QuoteIntegrityError):
        verify_quote_integrity(tampered)
