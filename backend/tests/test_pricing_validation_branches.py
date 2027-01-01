from decimal import Decimal
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.catalog.models import ProductProductionMethod, ProductionMethod
from apps.pricing.constants import (
    CURRENCY_TOMAN,
    FORMULA_EVALUATOR_VERSION,
    FORMULA_PARSER_VERSION,
    PRICING_POLICY_VERSION,
    ROUNDING_POLICY,
)
from apps.pricing.errors import (
    InvalidPricingInput,
    InvalidPricingTarget,
    PricingSchemaChanged,
    PricingVersionNotPublishable,
    TierOverlapError,
    TierValidationError,
)
from apps.pricing.inputs import attribute_schema_fingerprint
from apps.pricing.models import (
    AdjustmentType,
    ConditionOperator,
    ConditionType,
    FormulaOutputBasis,
    PricingCondition,
)
from apps.pricing.validation import (
    STANDARD_FORMULA_VARIABLES,
    _active_attribute,
    _component_default_mechanism,
    _fail,
    _normalized_attribute_value,
    _validate_adjustment_rule,
    _validate_component,
    _validate_component_mechanism,
    _validate_formula_mechanism,
    _validate_membership_value,
    _validate_range,
    _validate_schema_fingerprints,
    _validate_target,
    _validate_tier_mechanism,
    attribute_map_for_product,
    formula_allowed_variables,
    load_version_formula,
    normalized_schema_snapshot,
    referenced_attribute_codes,
    validate_condition,
    validate_tier_set,
    validate_version_for_publication,
)
import apps.pricing.validation as validation_module
from tests.catalog_helpers import make_product, unique_suffix
from tests.pricing_helpers import (
    make_attribute,
    make_component,
    make_formula,
    make_published_version,
    make_rule,
    make_tier,
    make_version,
)

pytestmark = pytest.mark.django_db


def _condition(**overrides):
    defaults = {
        "component_id": 1,
        "discount_rule_id": None,
        "surcharge_rule_id": None,
        "version_id": None,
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


def _tier(code="tier", minimum=1, maximum=None, unit_rate=Decimal("1")):
    return SimpleNamespace(
        code=code,
        min_quantity=minimum,
        max_quantity=maximum,
        unit_rate=unit_rate,
        percentage_rate=None,
        formula_id=None,
        formula=None,
    )


def _component(
    *,
    pricing_basis="per_unit",
    component_type="per_unit",
    rate_amount=Decimal("1"),
    percentage_rate=None,
    formula_id=None,
    formula=None,
    version_id=None,
    production_method_id=None,
    production_method=None,
    tiers=(),
    conditions=(),
):
    return SimpleNamespace(
        id=uuid4(),
        pricing_basis=pricing_basis,
        component_type=component_type,
        rate_amount=rate_amount,
        percentage_rate=percentage_rate,
        formula_id=formula_id,
        formula=formula,
        version_id=version_id,
        production_method_id=production_method_id,
        production_method=production_method,
        tiers=SimpleNamespace(
            exists=lambda: bool(tiers), all=lambda: list(tiers)
        ),
        conditions=SimpleNamespace(all=lambda: list(conditions)),
    )


def _rule(**overrides):
    defaults = {
        "id": uuid4(),
        "version_id": None,
        "discount_type": AdjustmentType.PERCENTAGE,
        "surcharge_type": AdjustmentType.PERCENTAGE,
        "percentage": Decimal("10"),
        "amount_toman": None,
        "cap_toman": None,
        "floor_toman": None,
        "min_quantity": None,
        "max_quantity": None,
        "conditions": SimpleNamespace(all=lambda: []),
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def test_attribute_lookup_and_range_validation_helpers():
    with pytest.raises(PricingVersionNotPublishable):
        _fail("synthetic failure")
    assert attribute_map_for_product(None) == {}

    product = make_product()
    active = make_attribute(product, "pages", "integer")
    inactive = make_attribute(product, "legacy", "text", is_active=False)
    mapping = attribute_map_for_product(product)
    assert set(mapping) == {"pages", "legacy"}
    assert _active_attribute(mapping, "pages").id == active.id
    with pytest.raises(PricingSchemaChanged):
        _active_attribute(mapping, "missing")
    with pytest.raises(PricingSchemaChanged):
        _active_attribute(mapping, "legacy")
    assert inactive.is_active is False

    with pytest.raises(PricingVersionNotPublishable):
        _validate_range(
            _condition(operator=ConditionOperator.EQUALS), field="range"
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_range(
            _condition(
                operator=ConditionOperator.BETWEEN,
                min_value=Decimal("1"),
                max_value=None,
            ),
            field="range",
        )
    _validate_range(
        _condition(
            operator=ConditionOperator.BETWEEN,
            min_value=Decimal("1"),
            max_value=Decimal("5"),
        ),
        field="range",
    )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_range(
            _condition(
                operator=ConditionOperator.LESS_THAN,
                min_value=None,
                max_value=None,
            ),
            field="range",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_range(
            _condition(
                operator=ConditionOperator.LESS_THAN,
                min_value=Decimal("5"),
                max_value=Decimal("1"),
            ),
            field="range",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_range(
            _condition(
                operator=ConditionOperator.LESS_THAN,
                min_value=Decimal("1"),
                max_value=None,
                value_json=1,
            ),
            field="range",
        )


def test_membership_value_validation_requires_known_options_and_lists():
    multi = SimpleNamespace(
        data_type="multi_choice", options=["red", "blue"], validation_rules={}
    )
    single = SimpleNamespace(
        data_type="single_choice", options=["matte", "gloss"], validation_rules={}
    )
    integer = SimpleNamespace(data_type="integer", options=[], validation_rules={})
    text = SimpleNamespace(data_type="text", options=[], validation_rules={})

    assert _validate_membership_value(multi, ["red"], field="value") == ["red"]
    assert _validate_membership_value(single, ["matte"], field="value") == ["matte"]
    assert _validate_membership_value(integer, [1, 2], field="value") == [1, 2]
    with pytest.raises(PricingVersionNotPublishable):
        _validate_membership_value(multi, [], field="value")
    with pytest.raises(PricingVersionNotPublishable):
        _validate_membership_value(multi, ["green"], field="value")
    with pytest.raises(PricingVersionNotPublishable):
        _validate_membership_value(single, [1], field="value")
    with pytest.raises(InvalidPricingInput):
        _validate_membership_value(integer, ["x"], field="value")
    with pytest.raises(InvalidPricingInput):
        _normalized_attribute_value(text, 1, field="value")


def test_condition_validation_attribute_branches():
    product = make_product()
    version = make_version(make_rule(product=product))
    make_attribute(product, "pages", "integer")
    make_attribute(product, "inactive", "integer", is_active=False)
    make_attribute(product, "rush", "boolean")
    make_attribute(product, "finish", "single_choice", options=["matte", "gloss"])
    make_attribute(product, "colors", "multi_choice", options=["red", "blue"])
    attribute_map = attribute_map_for_product(product)

    def condition(**overrides):
        overrides.setdefault("version_id", version.id)
        return _condition(**overrides)

    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(component_id=None),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(version_id=uuid4()),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(condition_type=ConditionType.ATTRIBUTE_COMPARISON),
            version=version,
            product=None,
            attribute_map={},
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.ATTRIBUTE_COMPARISON,
                attribute_code="",
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingSchemaChanged):
        validate_condition(
            condition(
                condition_type=ConditionType.ATTRIBUTE_COMPARISON,
                attribute_code="missing",
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingSchemaChanged):
        validate_condition(
            condition(
                condition_type=ConditionType.ATTRIBUTE_COMPARISON,
                attribute_code="inactive",
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )

    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.ATTRIBUTE_MEMBERSHIP,
                attribute_code="finish",
                operator=ConditionOperator.EQUALS,
                value_json=["matte"],
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    validate_condition(
        condition(
            condition_type=ConditionType.ATTRIBUTE_MEMBERSHIP,
            attribute_code="finish",
            operator=ConditionOperator.IN,
            value_json=["matte"],
            min_value=None,
        ),
        version=version,
        product=product,
        attribute_map=attribute_map,
    )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.ATTRIBUTE_MEMBERSHIP,
                attribute_code="finish",
                operator=ConditionOperator.IN,
                value_json=[],
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.ATTRIBUTE_MEMBERSHIP,
                attribute_code="finish",
                operator=ConditionOperator.IN,
                value_json=["matte"],
                min_value=Decimal("1"),
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )

    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.APPROVED_INPUT,
                attribute_code="pages",
                operator=ConditionOperator.LESS_THAN,
                value_json=1,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.APPROVED_INPUT,
                attribute_code="pages",
                operator=ConditionOperator.IN,
                value_json=[],
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.APPROVED_INPUT,
                attribute_code="pages",
                operator=ConditionOperator.EQUALS,
                value_json=None,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(InvalidPricingInput):
        validate_condition(
            condition(
                condition_type=ConditionType.APPROVED_INPUT,
                attribute_code="pages",
                operator=ConditionOperator.EQUALS,
                value_json="not-an-integer",
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    validate_condition(
        condition(
            condition_type=ConditionType.APPROVED_INPUT,
            attribute_code="pages",
            operator=ConditionOperator.EQUALS,
            value_json=3,
        ),
        version=version,
        product=product,
        attribute_map=attribute_map,
    )

    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.ATTRIBUTE_COMPARISON,
                attribute_code="pages",
                operator=ConditionOperator.IS_TRUE,
                value_json=1,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    validate_condition(
        condition(
            condition_type=ConditionType.ATTRIBUTE_COMPARISON,
            attribute_code="pages",
            operator=ConditionOperator.BETWEEN,
            min_value=Decimal("1"),
            max_value=Decimal("5"),
        ),
        version=version,
        product=product,
        attribute_map=attribute_map,
    )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.ATTRIBUTE_COMPARISON,
                attribute_code="pages",
                operator=ConditionOperator.IN,
                value_json=[1],
                min_value=Decimal("1"),
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.ATTRIBUTE_COMPARISON,
                attribute_code="pages",
                operator=ConditionOperator.EQUALS,
                value_json=None,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.ATTRIBUTE_COMPARISON,
                attribute_code="rush",
                operator=ConditionOperator.GREATER_THAN,
                value_json=True,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    validate_condition(
        condition(
            condition_type=ConditionType.ATTRIBUTE_COMPARISON,
            attribute_code="pages",
            operator=ConditionOperator.GREATER_THAN_OR_EQUAL,
            value_json=3,
        ),
        version=version,
        product=product,
        attribute_map=attribute_map,
    )

    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.QUANTITY_RANGE,
                attribute_code="pages",
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    validate_condition(
        condition(
            condition_type=ConditionType.COLOR_COUNT_RANGE,
            operator=ConditionOperator.BETWEEN,
            min_value=Decimal("1"),
            max_value=Decimal("3"),
        ),
        version=version,
        product=product,
        attribute_map=attribute_map,
    )

    method = ProductionMethod.objects.create(
        code=f"pm-{unique_suffix()}", name="Method"
    )
    inactive_method = ProductionMethod.objects.create(
        code=f"pm-{unique_suffix()}", name="Inactive", is_active=False
    )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.PRODUCTION_METHOD,
                operator=ConditionOperator.LESS_THAN,
                production_method=method,
                production_method_id=method.id,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.PRODUCTION_METHOD,
                operator=ConditionOperator.EQUALS,
                production_method=None,
                production_method_id=None,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.PRODUCTION_METHOD,
                operator=ConditionOperator.EQUALS,
                production_method=inactive_method,
                production_method_id=inactive_method.id,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.PRODUCTION_METHOD,
                operator=ConditionOperator.EQUALS,
                production_method=method,
                production_method_id=method.id,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    ProductProductionMethod.objects.create(
        product=product, production_method=method, is_available=True
    )
    validate_condition(
        condition(
            condition_type=ConditionType.PRODUCTION_METHOD,
            operator=ConditionOperator.EQUALS,
            production_method=method,
            production_method_id=method.id,
            min_value=None,
        ),
        version=version,
        product=product,
        attribute_map=attribute_map,
    )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.PRODUCTION_METHOD,
                operator=ConditionOperator.EQUALS,
                production_method=method,
                production_method_id=method.id,
                value_json=1,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )

    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.BOOLEAN_FLAG,
                operator=ConditionOperator.IS_TRUE,
            ),
            version=version,
            product=None,
            attribute_map={},
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.BOOLEAN_FLAG,
                operator=ConditionOperator.IS_TRUE,
                attribute_code="",
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingSchemaChanged):
        validate_condition(
            condition(
                condition_type=ConditionType.BOOLEAN_FLAG,
                operator=ConditionOperator.IS_TRUE,
                attribute_code="missing",
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.BOOLEAN_FLAG,
                operator=ConditionOperator.IS_TRUE,
                attribute_code="pages",
                expected_boolean=True,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.BOOLEAN_FLAG,
                operator=ConditionOperator.IS_TRUE,
                attribute_code="rush",
                expected_boolean=None,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.BOOLEAN_FLAG,
                operator=ConditionOperator.IS_TRUE,
                attribute_code="rush",
                expected_boolean=False,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.BOOLEAN_FLAG,
                operator=ConditionOperator.IS_FALSE,
                attribute_code="rush",
                expected_boolean=True,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(
                condition_type=ConditionType.BOOLEAN_FLAG,
                operator=ConditionOperator.GREATER_THAN,
                attribute_code="rush",
                expected_boolean=True,
            ),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )
    validate_condition(
        condition(
            condition_type=ConditionType.BOOLEAN_FLAG,
            operator=ConditionOperator.IS_TRUE,
            attribute_code="rush",
            expected_boolean=True,
        ),
        version=version,
        product=product,
        attribute_map=attribute_map,
    )

    with pytest.raises(PricingVersionNotPublishable):
        validate_condition(
            condition(condition_type="other"),
            version=version,
            product=product,
            attribute_map=attribute_map,
        )


def test_formula_variables_and_version_loading():
    product = make_product()
    make_attribute(product, "pages", "integer")
    make_attribute(product, "note", "text")
    make_attribute(product, "legacy", "integer", is_active=False)
    attribute_map = attribute_map_for_product(product)
    assert formula_allowed_variables(
        None, product=None, attribute_map={}
    ) == STANDARD_FORMULA_VARIABLES
    allowed = formula_allowed_variables(
        None, product=product, attribute_map=attribute_map
    )
    assert "pages" in allowed
    assert "note" not in allowed
    assert "legacy" not in allowed

    version = make_version(make_rule(product=product))
    formula = make_formula(version, "quantity-formula", "quantity * 2")
    load_version_formula(formula, allowed_variables=allowed)

    bad_parser = SimpleNamespace(
        parser_version="9",
        evaluator_version=FORMULA_EVALUATOR_VERSION,
        ast_json={},
        referenced_variables=[],
        ast_checksum="0" * 64,
    )
    with pytest.raises(PricingVersionNotPublishable):
        load_version_formula(bad_parser, allowed_variables=allowed)
    bad_evaluator = SimpleNamespace(
        parser_version=FORMULA_PARSER_VERSION,
        evaluator_version="9",
        ast_json={},
        referenced_variables=[],
        ast_checksum="0" * 64,
    )
    with pytest.raises(PricingVersionNotPublishable):
        load_version_formula(bad_evaluator, allowed_variables=allowed)


def test_component_default_mechanism_and_formula_mechanism(monkeypatch):
    assert _component_default_mechanism(
        SimpleNamespace(
            pricing_basis="formula", formula_id=1, rate_amount=None
        )
    )
    assert _component_default_mechanism(
        SimpleNamespace(
            pricing_basis="percentage",
            percentage_rate=Decimal("1"),
            formula_id=None,
            rate_amount=None,
        )
    )
    assert _component_default_mechanism(
        SimpleNamespace(
            pricing_basis="fixed",
            rate_amount=Decimal("1"),
            formula_id=None,
        )
    )
    assert _component_default_mechanism(
        SimpleNamespace(
            pricing_basis="fixed",
            rate_amount=None,
            formula_id=1,
        )
    )

    monkeypatch.setattr(validation_module, "load_version_formula", lambda *a, **k: None)
    from apps.pricing.validation import _validate_formula_mechanism

    with pytest.raises(PricingVersionNotPublishable):
        _validate_formula_mechanism(
            formula=None,
            output_basis=FormulaOutputBasis.TOMAN,
            rate_amount=Decimal("1"),
            allowed_variables=frozenset(),
            field="Component",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_formula_mechanism(
            formula=None,
            output_basis=FormulaOutputBasis.QUANTITY,
            rate_amount=None,
            allowed_variables=frozenset(),
            field="Component",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_formula_mechanism(
            formula=None,
            output_basis=FormulaOutputBasis.OTHER,
            rate_amount=None,
            allowed_variables=frozenset(),
            field="Component",
        )
    _validate_formula_mechanism(
        formula=None,
        output_basis=FormulaOutputBasis.TOMAN,
        rate_amount=None,
        allowed_variables=frozenset(),
        field="Component",
    )
    _validate_formula_mechanism(
        formula=None,
        output_basis=FormulaOutputBasis.QUANTITY,
        rate_amount=Decimal("1"),
        allowed_variables=frozenset(),
        field="Component",
    )


def test_component_mechanism_validation_branches(monkeypatch):
    def component(**overrides):
        return _component(**overrides)

    with pytest.raises(PricingVersionNotPublishable):
        _validate_component_mechanism(
            component(pricing_basis="other"),
            allowed_variables=frozenset(),
            has_tiers=False,
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_component_mechanism(
            component(component_type="not-a-type"),
            allowed_variables=frozenset(),
            has_tiers=False,
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_component_mechanism(
            component(pricing_basis="percentage", percentage_rate=None),
            allowed_variables=frozenset(),
            has_tiers=False,
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_component_mechanism(
            component(
                pricing_basis="percentage",
                percentage_rate=Decimal("10"),
                rate_amount=Decimal("1"),
            ),
            allowed_variables=frozenset(),
            has_tiers=False,
        )
    _validate_component_mechanism(
        component(
            pricing_basis="percentage",
            component_type="per_unit",
            percentage_rate=Decimal("10"),
            rate_amount=None,
        ),
        allowed_variables=frozenset(),
        has_tiers=False,
    )

    with pytest.raises(PricingVersionNotPublishable):
        _validate_component_mechanism(
            component(pricing_basis="formula", formula_id=None, rate_amount=None),
            allowed_variables=frozenset(),
            has_tiers=False,
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_component_mechanism(
            component(
                pricing_basis="formula",
                formula_id=1,
                formula=SimpleNamespace(output_basis=FormulaOutputBasis.TOMAN),
                percentage_rate=Decimal("10"),
            ),
            allowed_variables=frozenset(),
            has_tiers=False,
        )
    monkeypatch.setattr(
        validation_module, "_validate_formula_mechanism", lambda **kwargs: None
    )
    _validate_component_mechanism(
        component(
            pricing_basis="formula",
            formula_id=1,
            formula=SimpleNamespace(output_basis=FormulaOutputBasis.TOMAN),
            rate_amount=None,
        ),
        allowed_variables=frozenset(),
        has_tiers=False,
    )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_component_mechanism(
            component(pricing_basis="fixed", percentage_rate=Decimal("10")),
            allowed_variables=frozenset(),
            has_tiers=False,
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_component_mechanism(
            component(
                pricing_basis="fixed",
                rate_amount=Decimal("1"),
                formula_id=1,
                formula=SimpleNamespace(output_basis=FormulaOutputBasis.TOMAN),
            ),
            allowed_variables=frozenset(),
            has_tiers=False,
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_component_mechanism(
            component(pricing_basis="fixed", rate_amount=None),
            allowed_variables=frozenset(),
            has_tiers=False,
        )
    _validate_component_mechanism(
        component(pricing_basis="fixed", rate_amount=None),
        allowed_variables=frozenset(),
        has_tiers=True,
    )
    _validate_component_mechanism(
        component(pricing_basis="fixed", rate_amount=Decimal("1")),
        allowed_variables=frozenset(),
        has_tiers=False,
    )
    _validate_component_mechanism(
        component(
            pricing_basis="fixed",
            formula_id=1,
            rate_amount=None,
            formula=SimpleNamespace(output_basis=FormulaOutputBasis.TOMAN),
        ),
        allowed_variables=frozenset(),
        has_tiers=False,
    )


def test_tier_mechanism_validation_branches(monkeypatch):
    def tier(**overrides):
        defaults = {
            "percentage_rate": None,
            "unit_rate": Decimal("1"),
            "formula_id": None,
            "formula": None,
        }
        defaults.update(overrides)
        return SimpleNamespace(**defaults)

    with pytest.raises(TierValidationError):
        _validate_tier_mechanism(
            tier(
                formula_id=1,
                formula=SimpleNamespace(output_basis=FormulaOutputBasis.TOMAN),
                percentage_rate=Decimal("1"),
            ),
            component=SimpleNamespace(pricing_basis="per_unit"),
            allowed_variables=frozenset(),
        )
    with pytest.raises(TierValidationError):
        _validate_tier_mechanism(
            tier(
                formula_id=1,
                formula=SimpleNamespace(output_basis=FormulaOutputBasis.TOMAN),
            ),
            component=SimpleNamespace(pricing_basis="percentage"),
            allowed_variables=frozenset(),
        )
    monkeypatch.setattr(
        validation_module, "_validate_formula_mechanism", lambda **kwargs: None
    )
    _validate_tier_mechanism(
        tier(
            formula_id=1,
            formula=SimpleNamespace(output_basis=FormulaOutputBasis.TOMAN),
        ),
        component=SimpleNamespace(pricing_basis="per_unit"),
        allowed_variables=frozenset(),
    )
    with pytest.raises(TierValidationError):
        _validate_tier_mechanism(
            tier(unit_rate=None, percentage_rate=Decimal("10")),
            component=SimpleNamespace(pricing_basis="per_unit"),
            allowed_variables=frozenset(),
        )
    with pytest.raises(TierValidationError):
        _validate_tier_mechanism(
            tier(unit_rate=Decimal("1"), percentage_rate=Decimal("10")),
            component=SimpleNamespace(pricing_basis="percentage"),
            allowed_variables=frozenset(),
        )
    _validate_tier_mechanism(
        tier(unit_rate=None, percentage_rate=Decimal("10")),
        component=SimpleNamespace(pricing_basis="percentage"),
        allowed_variables=frozenset(),
    )
    with pytest.raises(TierValidationError):
        _validate_tier_mechanism(
            tier(unit_rate=None),
            component=SimpleNamespace(pricing_basis="per_unit"),
            allowed_variables=frozenset(),
        )
    with pytest.raises(TierValidationError):
        _validate_tier_mechanism(
            tier(unit_rate=Decimal("1")),
            component=SimpleNamespace(pricing_basis="percentage"),
            allowed_variables=frozenset(),
        )
    with pytest.raises(TierValidationError):
        _validate_tier_mechanism(
            tier(unit_rate=Decimal("1")),
            component=SimpleNamespace(pricing_basis="formula"),
            allowed_variables=frozenset(),
        )
    _validate_tier_mechanism(
        tier(unit_rate=Decimal("1")),
        component=SimpleNamespace(pricing_basis="per_unit"),
        allowed_variables=frozenset(),
    )


def test_validate_tier_set_completeness_overlap_and_defaults():
    default_component = _component(rate_amount=Decimal("1"))
    no_default_component = _component(rate_amount=None)

    validate_tier_set(
        no_default_component,
        tiers=[],
        allowed_variables=frozenset(),
    )
    with pytest.raises(TierValidationError):
        validate_tier_set(
            no_default_component,
            tiers=[_tier(minimum=0)],
            allowed_variables=frozenset(),
        )
    with pytest.raises(TierValidationError):
        validate_tier_set(
            no_default_component,
            tiers=[_tier(minimum=5, maximum=5)],
            allowed_variables=frozenset(),
        )
    with pytest.raises(TierOverlapError):
        validate_tier_set(
            no_default_component,
            tiers=[
                _tier("first", 1, 10),
                _tier("second", 5, None),
            ],
            allowed_variables=frozenset(),
        )
    with pytest.raises(TierValidationError):
        validate_tier_set(
            no_default_component,
            tiers=[_tier("first", 2, None)],
            allowed_variables=frozenset(),
        )
    with pytest.raises(TierValidationError):
        validate_tier_set(
            no_default_component,
            tiers=[
                _tier("first", 1, 5),
                _tier("second", 7, None),
            ],
            allowed_variables=frozenset(),
        )
    with pytest.raises(TierValidationError):
        validate_tier_set(
            no_default_component,
            tiers=[_tier("first", 1, 5)],
            allowed_variables=frozenset(),
        )
    validate_tier_set(
        no_default_component,
        tiers=[
            _tier("first", 1, 5),
            _tier("second", 5, None),
        ],
        allowed_variables=frozenset(),
    )
    validate_tier_set(
        no_default_component,
        tiers=[_tier("first", 2, 5)],
        allowed_variables=frozenset(),
        require_complete=False,
    )
    validate_tier_set(
        default_component,
        tiers=[
            _tier("first", 2, 5),
            _tier("second", 7, 9),
        ],
        allowed_variables=frozenset(),
    )


def test_component_validation_rejects_version_method_and_condition_mismatches():
    product = make_product()
    version = make_version(make_rule(product=product))
    method = ProductionMethod.objects.create(
        code=f"pm-{unique_suffix()}", name="Method"
    )

    with pytest.raises(PricingVersionNotPublishable):
        _validate_component(
            _component(version_id=uuid4()),
            version=version,
            product=product,
            allowed_variables=frozenset(),
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_component(
            _component(
                version_id=version.id,
                production_method_id=method.id,
                production_method=SimpleNamespace(is_active=False),
            ),
            version=version,
            product=product,
            allowed_variables=frozenset(),
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_component(
            _component(
                version_id=version.id,
                production_method_id=method.id,
                production_method=method,
            ),
            version=version,
            product=product,
            allowed_variables=frozenset(),
        )
    ProductProductionMethod.objects.create(
        product=product, production_method=method, is_available=True
    )
    _validate_component(
        _component(
            version_id=version.id,
            production_method_id=method.id,
            production_method=method,
        ),
        version=version,
        product=product,
        allowed_variables=frozenset(),
    )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_component(
            _component(
                version_id=version.id,
                conditions=[
                    _condition(component_id=uuid4(), version_id=version.id)
                ],
            ),
            version=version,
            product=product,
            allowed_variables=frozenset(),
        )


def test_adjustment_rule_validation_branches():
    version = make_version(make_rule())
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(version_id=uuid4()),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(version_id=version.id, discount_type="other"),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(version_id=version.id, surcharge_type="other"),
            version=version,
            product=None,
            attribute_map={},
            kind="surcharge",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(version_id=version.id, percentage=None),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(version_id=version.id, amount_toman=1),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(
                version_id=version.id,
                discount_type=AdjustmentType.FIXED_AMOUNT,
                percentage=Decimal("1"),
                amount_toman=None,
            ),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(
                version_id=version.id,
                discount_type=AdjustmentType.FIXED_AMOUNT,
                amount_toman=None,
                percentage=None,
            ),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(
                version_id=version.id,
                discount_type=AdjustmentType.GROUP_PRICE_ADJUSTMENT,
                amount_toman=None,
                percentage=None,
            ),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(version_id=version.id, percentage=Decimal("101")),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(
                version_id=version.id,
                cap_toman=10,
                floor_toman=20,
            ),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(
                version_id=version.id,
                min_quantity=Decimal("5"),
                max_quantity=Decimal("5"),
            ),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(
                version_id=version.id,
                conditions=SimpleNamespace(
                    all=lambda: [
                        SimpleNamespace(
                            discount_rule_id=uuid4(),
                            surcharge_rule_id=None,
                        )
                    ]
                ),
            ),
            version=version,
            product=None,
            attribute_map={},
            kind="discount",
        )
    with pytest.raises(PricingVersionNotPublishable):
        _validate_adjustment_rule(
            _rule(
                version_id=version.id,
                conditions=SimpleNamespace(
                    all=lambda: [
                        SimpleNamespace(
                            discount_rule_id=None,
                            surcharge_rule_id=uuid4(),
                        )
                    ]
                ),
            ),
            version=version,
            product=None,
            attribute_map={},
            kind="surcharge",
        )
    _validate_adjustment_rule(
        _rule(version_id=version.id),
        version=version,
        product=None,
        attribute_map={},
        kind="discount",
    )
    _validate_adjustment_rule(
        _rule(
            version_id=version.id,
            discount_type=AdjustmentType.FIXED_AMOUNT,
            amount_toman=10,
            percentage=None,
        ),
        version=version,
        product=None,
        attribute_map={},
        kind="discount",
    )
    _validate_adjustment_rule(
        _rule(
            version_id=version.id,
            discount_type=AdjustmentType.GROUP_PRICE_ADJUSTMENT,
            amount_toman=10,
        ),
        version=version,
        product=None,
        attribute_map={},
        kind="discount",
    )


def test_referenced_codes_and_schema_fingerprint_validation():
    product = make_product()
    attribute = make_attribute(product, "pages", "integer")
    version = make_version(make_rule(product=product))
    PricingCondition.objects.create(
        version=version,
        condition_type=ConditionType.QUANTITY_RANGE,
        operator=ConditionOperator.GREATER_THAN,
        min_value=Decimal("1"),
        attribute_code="pages",
    )
    assert referenced_attribute_codes(version) == {"pages"}

    with pytest.raises(PricingSchemaChanged):
        _validate_schema_fingerprints(
            SimpleNamespace(attribute_schema_fingerprints={}),
            product=None,
            attribute_map={},
            referenced_codes={"pages"},
        )
    _validate_schema_fingerprints(
        SimpleNamespace(attribute_schema_fingerprints={}),
        product=None,
        attribute_map={},
        referenced_codes=set(),
    )
    with pytest.raises(PricingSchemaChanged):
        _validate_schema_fingerprints(
            SimpleNamespace(attribute_schema_fingerprints=["bad"]),
            product=product,
            attribute_map={},
            referenced_codes=set(),
        )
    version.attribute_schema_fingerprints = {1: "value"}
    with pytest.raises(PricingSchemaChanged):
        _validate_schema_fingerprints(
            version,
            product=product,
            attribute_map=attribute_map_for_product(product),
            referenced_codes=set(),
        )
    version.attribute_schema_fingerprints = {"pages": "bad"}
    with pytest.raises(PricingSchemaChanged):
        _validate_schema_fingerprints(
            version,
            product=product,
            attribute_map=attribute_map_for_product(product),
            referenced_codes=set(),
        )
    inactive = make_attribute(product, "inactive-pages", "integer", is_active=False)
    version.attribute_schema_fingerprints = {"inactive-pages": "bad"}
    with pytest.raises(PricingSchemaChanged):
        _validate_schema_fingerprints(
            version,
            product=product,
            attribute_map=attribute_map_for_product(product),
            referenced_codes=set(),
        )
    assert inactive.is_active is False

    version.attribute_schema_fingerprints = {}
    with pytest.raises(PricingSchemaChanged):
        _validate_schema_fingerprints(
            version,
            product=product,
            attribute_map=attribute_map_for_product(product),
            referenced_codes={"missing"},
        )

    version.attribute_schema_fingerprints = {}
    _validate_schema_fingerprints(
        version,
        product=product,
        attribute_map=attribute_map_for_product(product),
        referenced_codes={"pages"},
    )
    assert version.attribute_schema_fingerprints["pages"] == (
        attribute_schema_fingerprint(
            attribute.data_type, attribute.options, attribute.validation_rules
        )
    )


def test_target_validation_branches():
    product = make_product()
    service_code = SimpleNamespace(id=uuid4(), is_active=True)
    group = SimpleNamespace(id=uuid4(), is_active=True)

    with pytest.raises(InvalidPricingTarget):
        _validate_target(
            SimpleNamespace(
                product_id=None, service_code_id=None, customer_group_id=None
            )
        )
    with pytest.raises(InvalidPricingTarget):
        _validate_target(
            SimpleNamespace(
                product_id=1, service_code_id=1, customer_group_id=None
            )
        )
    with pytest.raises(InvalidPricingTarget):
        _validate_target(
            SimpleNamespace(
                product_id=1,
                service_code_id=None,
                customer_group_id=group.id,
                customer_group=SimpleNamespace(is_active=False),
            )
        )
    inactive_product = make_product(is_active=False)
    with pytest.raises(InvalidPricingTarget):
        _validate_target(
            SimpleNamespace(
                product_id=inactive_product.id,
                service_code_id=None,
                customer_group_id=None,
                product=inactive_product,
            )
        )
    inactive_category_product = make_product()
    inactive_category_product.category.is_active = False
    with pytest.raises(InvalidPricingTarget):
        _validate_target(
            SimpleNamespace(
                product_id=inactive_category_product.id,
                service_code_id=None,
                customer_group_id=None,
                product=inactive_category_product,
            )
        )
    with pytest.raises(InvalidPricingTarget):
        _validate_target(
            SimpleNamespace(
                product_id=None,
                service_code_id=service_code.id,
                customer_group_id=None,
                service_code=SimpleNamespace(is_active=False),
            )
        )
    _validate_target(
        SimpleNamespace(
            product_id=product.id,
            service_code_id=None,
            customer_group_id=None,
            product=product,
        )
    )
    _validate_target(
        SimpleNamespace(
            product_id=None,
            service_code_id=service_code.id,
            customer_group_id=None,
            service_code=service_code,
        )
    )


def test_publication_validation_guards_status_currency_policy_rounding_and_overlap():
    product = make_product()
    rule = make_rule(product=product)
    with pytest.raises(PricingVersionNotPublishable):
        validate_version_for_publication(
            SimpleNamespace(status="published")
        )

    base = {
        "status": "draft",
        "rule": SimpleNamespace(
            product_id=product.id,
            service_code_id=None,
            customer_group_id=None,
            product=product,
        ),
        "currency": CURRENCY_TOMAN,
        "pricing_policy_version": PRICING_POLICY_VERSION,
        "rounding_policy": ROUNDING_POLICY,
        "formulas": SimpleNamespace(all=lambda: []),
        "components": SimpleNamespace(all=lambda: []),
        "discount_rules": SimpleNamespace(all=lambda: []),
        "surcharge_rules": SimpleNamespace(all=lambda: []),
        "conditions": SimpleNamespace(all=lambda: []),
        "attribute_schema_fingerprints": {},
        "pk": uuid4(),
    }
    with pytest.raises(PricingVersionNotPublishable):
        validate_version_for_publication(
            SimpleNamespace(**{**base, "currency": "USD"})
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_version_for_publication(
            SimpleNamespace(**{**base, "pricing_policy_version": "9"})
        )
    with pytest.raises(PricingVersionNotPublishable):
        validate_version_for_publication(
            SimpleNamespace(**{**base, "rounding_policy": "OTHER"})
        )

    unbound = make_version(rule)
    PricingCondition.objects.create(
        version=unbound,
        condition_type=ConditionType.QUANTITY_RANGE,
        operator=ConditionOperator.GREATER_THAN,
        min_value=Decimal("1"),
    )
    with pytest.raises(PricingVersionNotPublishable):
        validate_version_for_publication(unbound)

    existing = make_published_version(
        rule,
        effective_from=timezone.now() - timedelta(days=2),
        effective_to=None,
    )
    candidate = make_version(
        rule,
        version_number=3,
        effective_from=timezone.now() - timedelta(days=1),
        effective_to=None,
    )
    with pytest.raises(PricingVersionNotPublishable):
        validate_version_for_publication(candidate)
    assert existing.status == "published"


def test_normalized_schema_snapshot_includes_schema_metadata():
    assert normalized_schema_snapshot(None, {"pages"}) == {}
    product = make_product()
    attribute = make_attribute(
        product,
        "pages",
        "integer",
        unit="pages",
        required=True,
        validation_rules={"min_value": 1},
    )
    snapshot = normalized_schema_snapshot(product, {"pages"})
    assert snapshot["pages"]["unit"] == "pages"
    assert snapshot["pages"]["is_required"] is True
    assert snapshot["pages"]["is_active"] is True
    assert snapshot["pages"]["fingerprint"] == attribute_schema_fingerprint(
        attribute.data_type, attribute.options, attribute.validation_rules
    )
