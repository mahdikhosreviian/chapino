"""Decimal-only pricing calculation and immutable quote snapshot builder.

The engine is side-effect-free apart from the database reads it performs. It
resolves one published rule version at the database transaction timestamp,
validates the product/service input contract, evaluates structured conditions,
components, tiers, discounts, surcharges and the minimum-charge floor, and
returns JSON-safe snapshot material. Persistence and locking live in
``apps.pricing.services``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, DecimalException

from apps.pricing.constants import (
    CURRENCY_TOMAN,
    FORMULA_EVALUATOR_VERSION,
    MAX_CODE_LENGTH,
    MAX_QUANTITY_DECIMAL_PLACES,
    MAX_QUANTITY_DIGITS,
    MAX_QUANTITY_INTEGER,
    PRICING_POLICY_VERSION,
    ROUNDING_POLICY,
)
from apps.pricing.dsl import evaluate_formula, load_formula
from apps.pricing.errors import (
    AmbiguousPricingRule,
    EmptyQuoteError,
    InvalidPricingInput,
    InvalidPricingTarget,
    MinimumQuantityNotMet,
    PricingInputMismatch,
    PricingRuleNotFound,
    PricingSchemaChanged,
    QuoteIntegrityError,
    UnsupportedPricingCalculation,
)
from apps.pricing.inputs import (
    attribute_schema_fingerprint,
    normalize_attribute_schema,
    normalize_attribute_value,
)
from apps.pricing.locking import database_now
from apps.pricing.models import (
    AdjustmentKind,
    AdjustmentType,
    ComponentType,
    ConditionOperator,
    ConditionType,
    FormulaOutputBasis,
    PricingBasis,
    QuoteItemKind,
    RuleVersionStatus,
    StackingBehavior,
)
from apps.pricing.money import (
    bounded_decimal_result,
    canonical_decimal_string,
    decimal_context,
    parse_decimal,
    quantize_toman,
    sum_toman,
)
from apps.pricing.selectors import resolve_published_version
from apps.pricing.units import area_square_metres, mass_kilograms_from_area_gsm
from apps.pricing.validation import (
    STANDARD_FORMULA_VARIABLES,
    referenced_attribute_codes,
)

ZERO = Decimal("0")
ONE_HUNDRED = Decimal("100")
THOUSAND = Decimal("1000")
SNAPSHOT_SCHEMA_VERSION = "1"

_NUMERIC_ATTRIBUTE_TYPES = frozenset({"integer", "decimal"})
_ORDERED_OPERATORS = frozenset(
    {
        ConditionOperator.LESS_THAN,
        ConditionOperator.LESS_THAN_OR_EQUAL,
        ConditionOperator.GREATER_THAN,
        ConditionOperator.GREATER_THAN_OR_EQUAL,
    }
)
_MEMBERSHIP_OPERATORS = frozenset(
    {ConditionOperator.IN, ConditionOperator.NOT_IN}
)


@dataclass(frozen=True)
class QuoteItemInput:
    """Narrow server-side item contract; no price fields are accepted."""

    product: object | None = None
    service_code: object | None = None
    quantity: object = 1
    attributes: Mapping[str, object] = field(default_factory=dict)
    selected_production_method: object | None = None

    def __post_init__(self):
        if not isinstance(self.attributes, Mapping):
            raise InvalidPricingInput("attributes must be a mapping.")


@dataclass(frozen=True)
class CalculatedComponent:
    code: str
    label: str
    component_type: str
    pricing_basis: str
    is_customer_visible: bool
    amount_toman: int
    tier_code: str = ""
    snapshot: dict = field(default_factory=dict)


@dataclass(frozen=True)
class CalculatedAdjustment:
    kind: str
    source_reference: str
    label: str
    amount_toman: int
    sequence: int
    snapshot: dict
    rule_code: str = ""


@dataclass(frozen=True)
class CalculatedLine:
    line_number: int
    item_kind: str
    product: object | None
    service_code: object | None
    quantity: Decimal
    selected_production_method: object | None
    attribute_values: dict
    attribute_schema_snapshot: dict
    scope: dict
    version: object
    components: tuple[CalculatedComponent, ...]
    adjustments: tuple[CalculatedAdjustment, ...]
    subtotal_toman: int
    minimum_floor_toman: int
    line_total_toman: int
    internal_breakdown: dict
    customer_visible_breakdown: dict
    rate_formula_snapshot: dict
    snapshot: dict


@dataclass(frozen=True)
class CalculatedQuote:
    customer: object
    customer_group: object | None
    effective_at: datetime
    valid_from: datetime
    valid_until: datetime
    currency: str
    lines: tuple[CalculatedLine, ...]
    adjustments: tuple[CalculatedAdjustment, ...]
    subtotal_toman: int
    adjustments_total_toman: int
    grand_total_toman: int
    minimum_floor_toman: int
    pricing_policy_version: str
    rounding_policy: str
    snapshot: dict


def _as_decimal(value, *, field: str) -> Decimal:
    return parse_decimal(
        value,
        field=field,
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
    )


def _safe_decimal(value, *, field: str) -> Decimal:
    if isinstance(value, Decimal):
        parsed = value
    elif isinstance(value, bool) or value is None:
        raise PricingInputMismatch(f"{field} is not a numeric value.")
    elif isinstance(value, int) or isinstance(value, str):
        parsed = parse_decimal(
            value,
            field=field,
            max_digits=MAX_QUANTITY_DIGITS,
            decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
        )
    else:
        raise PricingInputMismatch(f"{field} is not a numeric value.")
    if not parsed.is_finite():
        raise PricingInputMismatch(f"{field} is not finite.")
    return parsed


def _quantize_non_negative(value: Decimal, *, field: str) -> int:
    bounded = bounded_decimal_result(value, field=field, allow_negative=False)
    return quantize_toman(bounded, field=field, allow_negative=False)


def _multiply(left: Decimal, right: Decimal, *, field: str) -> Decimal:
    try:
        with decimal_context():
            return bounded_decimal_result(left * right, field=field)
    except DecimalException as exc:
        raise InvalidPricingInput(f"{field} calculation failed safely.") from exc


def _divide(left: Decimal, right: Decimal, *, field: str) -> Decimal:
    if right == 0:
        raise InvalidPricingInput(f"{field} division by zero is not allowed.")
    try:
        with decimal_context():
            return bounded_decimal_result(left / right, field=field)
    except DecimalException as exc:
        raise InvalidPricingInput(f"{field} calculation failed safely.") from exc


def _percentage_of(percentage: Decimal, base: Decimal, *, field: str) -> Decimal:
    return _divide(_multiply(percentage, base, field=field), ONE_HUNDRED, field=field)


def _activate_target(item: QuoteItemInput):
    if (item.product is None) == (item.service_code is None):
        raise InvalidPricingTarget(
            "A quote item must target exactly one product or service."
        )
    if item.product is not None:
        product = item.product
        if product.pk is None:
            raise InvalidPricingTarget("The product is not saved.")
        if not product.is_active or not product.category.is_active:
            raise InvalidPricingTarget(
                "The product or its category is inactive."
            )
        if getattr(product, "availability_status", "") == "discontinued":
            raise InvalidPricingTarget("The product is discontinued.")
        return QuoteItemKind.PRODUCT, product, None
    service_code = item.service_code
    if service_code.pk is None:
        raise InvalidPricingTarget("The service code is not saved.")
    if not service_code.is_active:
        raise InvalidPricingTarget("The service code is inactive.")
    return QuoteItemKind.SERVICE, None, service_code


def _validate_production_method(product, method) -> None:
    if method is None:
        return
    if product is None:
        raise PricingInputMismatch(
            "A production method can only be selected for a product item."
        )
    if not method.is_active:
        raise PricingInputMismatch("The selected production method is inactive.")
    from apps.catalog.models import ProductProductionMethod

    if not ProductProductionMethod.objects.filter(
        product=product,
        production_method=method,
        is_available=True,
    ).exists():
        raise PricingInputMismatch(
            "The selected production method is not available for this product."
        )


def _attribute_schema(attribute) -> dict:
    schema = normalize_attribute_schema(
        attribute.data_type, attribute.options, attribute.validation_rules
    )
    return {
        **schema,
        "unit": attribute.unit,
        "is_required": attribute.is_required,
        "fingerprint": attribute_schema_fingerprint(
            attribute.data_type, attribute.options, attribute.validation_rules
        ),
    }


def _normalize_product_attributes(
    product, provided: Mapping[str, object], *, quantity: Decimal | None = None
) -> tuple[dict, dict]:
    from apps.catalog.models import ProductAttribute

    attributes = {
        attribute.code: attribute
        for attribute in ProductAttribute.objects.filter(product=product).select_related("preset_value")
    }
    values: dict[str, object] = {}
    schema_snapshot: dict[str, dict] = {}

    unknown = sorted(set(provided) - set(attributes))
    if unknown:
        raise PricingInputMismatch(
            "Unknown pricing attributes: " + ", ".join(unknown[:5])
        )

    for code in provided:
        attribute = attributes[code]
        if not attribute.is_active:
            raise PricingInputMismatch(
                f"Attribute {code} is inactive and cannot be priced."
            )
        if attribute.data_type == "file":
            raise UnsupportedPricingCalculation(
                "File attributes require manual review and cannot be priced."
            )
        values[code] = normalize_attribute_value(
            attribute.data_type,
            attribute.options,
            attribute.validation_rules,
            provided[code],
            field=f"attribute.{code}",
        )
        schema_snapshot[code] = _attribute_schema(attribute)

    for code, attribute in attributes.items():
        if code in values or not attribute.is_active:
            continue
        preset = getattr(attribute, "preset_value", None)
        preset_value = None
        if preset is not None:
            preset_value = preset.value
        if preset_value is not None:
            if attribute.data_type == "file":
                raise UnsupportedPricingCalculation(
                    "File attributes require manual review and cannot be priced."
                )
            values[code] = normalize_attribute_value(
                attribute.data_type,
                attribute.options,
                attribute.validation_rules,
                preset_value,
                field=f"attribute.{code}",
            )
            schema_snapshot[code] = _attribute_schema(attribute)
        elif attribute.is_required:
            if attribute.data_type == "file":
                raise UnsupportedPricingCalculation(
                    "A required file attribute requires manual review."
                )
            raise PricingInputMismatch(
                f"Required pricing attribute {code} is missing."
            )

    reserved = set(values) & STANDARD_FORMULA_VARIABLES
    if ("quantity" in reserved and quantity is not None
            and schema_snapshot["quantity"]["data_type"] == "integer"):
        if values["quantity"] != quantity:
            raise PricingInputMismatch("Product quantity must match the quote line quantity.")
        reserved.remove("quantity")
    if reserved:
        raise PricingSchemaChanged(
            "Product attributes use reserved pricing variable names: "
            + ", ".join(sorted(reserved)[:5])
        )
    return values, schema_snapshot


def _ensure_schema_current(version, product) -> None:
    if version.pricing_policy_version != PRICING_POLICY_VERSION:
        raise UnsupportedPricingCalculation(
            "The published pricing policy version is not supported."
        )
    if version.rounding_policy != ROUNDING_POLICY:
        raise UnsupportedPricingCalculation(
            "The published rounding policy is not supported."
        )
    if version.currency != CURRENCY_TOMAN:
        raise UnsupportedPricingCalculation("The published currency is not Toman.")
    if product is None:
        if version.attribute_schema_fingerprints:
            raise PricingSchemaChanged(
                "A service rule carries product attribute fingerprints."
            )
        return

    from apps.catalog.models import ProductAttribute

    attributes = {
        attribute.code: attribute
        for attribute in ProductAttribute.objects.filter(product=product)
    }
    stored = version.attribute_schema_fingerprints or {}
    if not isinstance(stored, dict):
        raise PricingSchemaChanged("Published schema fingerprints are malformed.")
    referenced = referenced_attribute_codes(version)
    missing = sorted(code for code in referenced if code not in stored)
    if missing:
        raise PricingSchemaChanged(
            "Referenced pricing attributes have no schema fingerprints."
        )
    for code, fingerprint in stored.items():
        attribute = attributes.get(code)
        if attribute is None or not attribute.is_active:
            raise PricingSchemaChanged(
                "A published pricing schema fingerprint is missing or inactive."
            )
        expected = attribute_schema_fingerprint(
            attribute.data_type, attribute.options, attribute.validation_rules
        )
        if expected != fingerprint:
            raise PricingSchemaChanged(
                "A catalog attribute schema changed after publication."
            )


def _build_scope(
    quantity: Decimal,
    base_price_toman: int,
    values: Mapping[str, object],
    schema_snapshot: Mapping[str, dict],
) -> dict:
    scope = {
        "quantity": quantity,
        "base_price": Decimal(base_price_toman),
    }
    dimension_values = []
    for code, value in values.items():
        if code == "quantity":
            continue  # Keep the validated line quantity authoritative for formulas.
        schema = schema_snapshot[code]
        data_type = schema["data_type"]
        if data_type in _NUMERIC_ATTRIBUTE_TYPES:
            scope[code] = _safe_decimal(value, field=f"attribute.{code}")
        elif data_type == "dimension":
            dimension_values.append(value)

    if "area_m2" in values:
        scope["area_m2"] = _safe_decimal(values["area_m2"], field="area_m2")
    elif dimension_values:
        if len(dimension_values) > 1:
            raise PricingInputMismatch(
                "Multiple dimension attributes make area pricing ambiguous."
            )
        dimension = dimension_values[0]
        area = area_square_metres(
            dimension["length"],
            dimension["width"],
            unit=dimension["unit"],
        )
        scope["area_m2"] = bounded_decimal_result(
            area, field="area_m2", allow_negative=False
        )
    elif "area_m2" in scope:
        pass

    if "weight_kg" in values:
        scope["weight_kg"] = _safe_decimal(values["weight_kg"], field="weight_kg")
    elif "area_m2" in scope and "weight_gsm" in scope:
        mass = mass_kilograms_from_area_gsm(
            scope["area_m2"], scope["weight_gsm"]
        )
        scope["weight_kg"] = bounded_decimal_result(
            mass, field="weight_kg", allow_negative=False
        )

    if "hours" in values:
        scope["hours"] = _safe_decimal(values["hours"], field="hours")
    if "color_count" in values:
        scope["color_count"] = _safe_decimal(
            values["color_count"], field="color_count"
        )
    return scope


def _evaluate_stored_formula(formula, scope: Mapping[str, Decimal]) -> Decimal:
    if formula.evaluator_version != FORMULA_EVALUATOR_VERSION:
        raise UnsupportedPricingCalculation(
            "The stored formula evaluator version is not supported."
        )
    data = {
        "ast": formula.ast_json,
        "variables": list(formula.referenced_variables or []),
        "checksum": formula.ast_checksum,
        "parser_version": formula.parser_version,
    }
    parsed = load_formula(data)
    return evaluate_formula(parsed, scope)


def _normalize_expected(attribute, value, *, field: str):
    return normalize_attribute_value(
        attribute.data_type,
        attribute.options,
        attribute.validation_rules,
        value,
        field=field,
    )


def _comparison_scalar(value, attribute, *, field: str):
    if attribute.data_type in _NUMERIC_ATTRIBUTE_TYPES:
        return _safe_decimal(value, field=field)
    return value


def _compare_ordered(left, right, operator, *, field: str) -> bool:
    if operator == ConditionOperator.LESS_THAN:
        return left < right
    if operator == ConditionOperator.LESS_THAN_OR_EQUAL:
        return left <= right
    if operator == ConditionOperator.GREATER_THAN:
        return left > right
    if operator == ConditionOperator.GREATER_THAN_OR_EQUAL:
        return left >= right
    raise UnsupportedPricingCalculation(f"{field} has an unsupported operator.")


def _matches_membership(attribute, actual, expected_values) -> bool:
    if attribute.data_type == "multi_choice":
        actual_set = set(actual or [])
        expected_set = set(expected_values)
        return actual_set.issubset(expected_set)
    return actual in expected_values


def _matches_condition_value(condition, attribute, actual) -> bool:
    operator = condition.operator
    field = "pricing condition"

    if operator in _MEMBERSHIP_OPERATORS:
        if not isinstance(condition.value_json, list) or not condition.value_json:
            raise UnsupportedPricingCalculation("Condition membership list is invalid.")
        expected_values = [
            _normalize_expected(attribute, item, field=field)
            for item in condition.value_json
        ]
        if attribute.data_type == "multi_choice":
            actual_set = set(actual or [])
            expected_set = set(expected_values)
            return (
                actual_set.issubset(expected_set)
                if operator == ConditionOperator.IN
                else actual_set.isdisjoint(expected_set)
            )
        matched = actual in expected_values
        return matched if operator == ConditionOperator.IN else not matched

    if operator == ConditionOperator.BETWEEN:
        left = _comparison_scalar(actual, attribute, field=field)
        lower = _comparison_scalar(condition.min_value, attribute, field=field)
        upper = _comparison_scalar(condition.max_value, attribute, field=field)
        return lower <= left <= upper

    expected = _normalize_expected(attribute, condition.value_json, field=field)
    left = _comparison_scalar(actual, attribute, field=field)
    right = _comparison_scalar(expected, attribute, field=field)

    if operator == ConditionOperator.EQUALS:
        return left == right
    if operator == ConditionOperator.NOT_EQUALS:
        return left != right
    if operator in _ORDERED_OPERATORS:
        return _compare_ordered(left, right, operator, field=field)
    raise UnsupportedPricingCalculation("Unsupported pricing condition operator.")


def _matches_range(value: Decimal, condition) -> bool:
    operator = condition.operator
    if operator == ConditionOperator.BETWEEN:
        return condition.min_value <= value <= condition.max_value
    if operator in {
        ConditionOperator.LESS_THAN,
        ConditionOperator.LESS_THAN_OR_EQUAL,
    }:
        bound = (
            condition.min_value
            if condition.min_value is not None
            else condition.max_value
        )
        if operator == ConditionOperator.LESS_THAN:
            return value < bound
        return value <= bound
    if operator in {
        ConditionOperator.GREATER_THAN,
        ConditionOperator.GREATER_THAN_OR_EQUAL,
    }:
        bound = (
            condition.max_value
            if condition.max_value is not None
            else condition.min_value
        )
        if operator == ConditionOperator.GREATER_THAN:
            return value > bound
        return value >= bound
    raise UnsupportedPricingCalculation("Unsupported quantity range operator.")


def _condition_matches(
    condition,
    *,
    quantity: Decimal,
    values: Mapping[str, object],
    schema_snapshot: Mapping[str, dict],
    scope: Mapping[str, Decimal],
    selected_production_method,
) -> bool:
    condition_type = condition.condition_type
    if condition_type == ConditionType.QUANTITY_RANGE:
        return _matches_range(quantity, condition)
    if condition_type == ConditionType.COLOR_COUNT_RANGE:
        color_count = scope.get("color_count")
        if color_count is None:
            raise PricingInputMismatch(
                "A color-count condition requires a color_count input."
            )
        return _matches_range(color_count, condition)
    if condition_type == ConditionType.PRODUCTION_METHOD:
        if condition.production_method_id is None:
            raise UnsupportedPricingCalculation(
                "A production-method condition has no method."
            )
        if selected_production_method is None:
            return False
        return condition.production_method_id == selected_production_method.id
    if condition_type == ConditionType.BOOLEAN_FLAG:
        code = condition.attribute_code
        if code not in values:
            return False
        actual = values[code]
        if not isinstance(actual, bool):
            raise PricingSchemaChanged("A boolean condition target is not boolean.")
        return actual is condition.expected_boolean
    if condition_type in {
        ConditionType.ATTRIBUTE_COMPARISON,
        ConditionType.ATTRIBUTE_MEMBERSHIP,
        ConditionType.APPROVED_INPUT,
    }:
        code = condition.attribute_code
        if code not in values:
            return False
        schema = schema_snapshot[code]
        # Attribute schema is only metadata; the catalog object is needed for
        # canonical option/type validation. Rebuild a narrow adapter.
        attribute = _AttributeView(schema)
        return _matches_condition_value(condition, attribute, values[code])
    raise UnsupportedPricingCalculation("Unsupported pricing condition type.")


class _AttributeView:
    """Minimal attribute adapter for condition evaluation from snapshots."""

    def __init__(self, schema: dict):
        self.data_type = schema["data_type"]
        self.options = schema["options"]
        self.validation_rules = schema["validation_rules"]


def _all_conditions_match(
    conditions,
    *,
    quantity,
    values,
    schema_snapshot,
    scope,
    selected_production_method,
) -> bool:
    return all(
        _condition_matches(
            condition,
            quantity=quantity,
            values=values,
            schema_snapshot=schema_snapshot,
            scope=scope,
            selected_production_method=selected_production_method,
        )
        for condition in conditions
    )


def _component_rate(component) -> Decimal:
    if component.rate_amount is None:
        raise UnsupportedPricingCalculation(
            "A pricing component has no rate for its basis."
        )
    return Decimal(component.rate_amount)


def _tier_amount(tier, component, scope, quantity, base_price) -> Decimal:
    if tier.percentage_rate is not None:
        return _percentage_of(
            Decimal(tier.percentage_rate), base_price, field="tier percentage"
        )
    if tier.formula_id is not None:
        result = _evaluate_stored_formula(tier.formula, scope)
        if tier.formula.output_basis == FormulaOutputBasis.TOMAN:
            return result
        if tier.formula.output_basis == FormulaOutputBasis.QUANTITY:
            if tier.unit_rate is None:
                raise UnsupportedPricingCalculation(
                    "A quantity formula tier requires a unit rate."
                )
            return _multiply(
                result, Decimal(tier.unit_rate), field="tier formula amount"
            )
        raise UnsupportedPricingCalculation(
            "The tier formula output basis is not supported."
        )
    if tier.unit_rate is not None:
        return _multiply(Decimal(tier.unit_rate), quantity, field="tier amount")
    raise UnsupportedPricingCalculation("The tier has no pricing mechanism.")


def _component_default_amount(component, scope, quantity, base_price) -> Decimal:
    basis = component.pricing_basis
    if basis == PricingBasis.PERCENTAGE:
        if component.percentage_rate is None:
            raise UnsupportedPricingCalculation(
                "A percentage component has no percentage."
            )
        return _percentage_of(
            Decimal(component.percentage_rate),
            base_price,
            field="component percentage",
        )
    if basis == PricingBasis.FORMULA:
        if component.formula_id is None:
            raise UnsupportedPricingCalculation(
                "A formula component has no formula."
            )
        result = _evaluate_stored_formula(component.formula, scope)
        if component.formula.output_basis == FormulaOutputBasis.TOMAN:
            return result
        if component.formula.output_basis == FormulaOutputBasis.QUANTITY:
            if component.rate_amount is None:
                raise UnsupportedPricingCalculation(
                    "A quantity formula component requires a rate."
                )
            return _multiply(
                result, Decimal(component.rate_amount), field="formula amount"
            )
        raise UnsupportedPricingCalculation(
            "The component formula output basis is not supported."
        )

    rate = _component_rate(component)
    if basis == PricingBasis.FIXED:
        return rate
    if basis in {PricingBasis.PER_UNIT, PricingBasis.PER_QUANTITY}:
        return _multiply(rate, quantity, field="component amount")
    if basis == PricingBasis.PER_AREA_M2:
        area = scope.get("area_m2")
        if area is None:
            raise PricingInputMismatch(
                "Per-square-metre pricing requires an area input."
            )
        return _multiply(rate, area, field="component amount")
    if basis == PricingBasis.PER_THOUSAND:
        return _divide(
            _multiply(rate, quantity, field="component amount"),
            THOUSAND,
            field="component amount",
        )
    if basis == PricingBasis.PER_HOUR:
        hours = scope.get("hours")
        if hours is None:
            raise PricingInputMismatch("Hourly pricing requires an hours input.")
        return _multiply(rate, hours, field="component amount")
    if basis == PricingBasis.PER_KILOGRAM:
        weight = scope.get("weight_kg")
        if weight is None:
            raise PricingInputMismatch(
                "Kilogram pricing requires a weight_kg input."
            )
        return _multiply(rate, weight, field="component amount")
    raise UnsupportedPricingCalculation("Unsupported component pricing basis.")


def _select_tier(component, quantity: Decimal):
    tiers = sorted(component.tiers.all(), key=lambda item: (item.min_quantity, item.code))
    for tier in tiers:
        if quantity < tier.min_quantity:
            continue
        if tier.max_quantity is not None and quantity >= tier.max_quantity:
            continue
        return tier
    return None


def _calculate_component(
    component,
    *,
    scope,
    quantity,
    base_price,
    selected_production_method,
    values,
    schema_snapshot,
) -> CalculatedComponent | None:
    if component.production_method_id is not None:
        if (
            selected_production_method is None
            or selected_production_method.id != component.production_method_id
        ):
            return None
    conditions = list(component.conditions.all())
    if not _all_conditions_match(
        conditions,
        quantity=quantity,
        values=values,
        schema_snapshot=schema_snapshot,
        scope=scope,
        selected_production_method=selected_production_method,
    ):
        return None

    tier = _select_tier(component, quantity)
    if tier is not None:
        amount = _tier_amount(tier, component, scope, quantity, base_price)
        tier_code = tier.code
    else:
        if list(component.tiers.all()):
            amount = _component_default_amount(
                component, scope, quantity, base_price
            )
            tier_code = ""
        else:
            amount = _component_default_amount(
                component, scope, quantity, base_price
            )
            tier_code = ""
    amount_toman = _quantize_non_negative(amount, field="component amount")
    snapshot = {
        "code": component.code,
        "label": component.label,
        "component_type": component.component_type,
        "pricing_basis": component.pricing_basis,
        "unit": component.unit,
        "rate_amount": (
            canonical_decimal_string(component.rate_amount)
            if component.rate_amount is not None
            else None
        ),
        "percentage_rate": (
            canonical_decimal_string(component.percentage_rate)
            if component.percentage_rate is not None
            else None
        ),
        "formula_code": component.formula.code if component.formula_id else None,
        "production_method_id": (
            str(component.production_method_id)
            if component.production_method_id
            else None
        ),
        "tier_code": tier_code or None,
        "is_customer_visible": component.is_customer_visible,
        "amount_toman": amount_toman,
    }
    return CalculatedComponent(
        code=component.code,
        label=component.label,
        component_type=component.component_type,
        pricing_basis=component.pricing_basis,
        is_customer_visible=component.is_customer_visible,
        amount_toman=amount_toman,
        tier_code=tier_code,
        snapshot=snapshot,
    )


def _quantity_within_bounds(rule, quantity: Decimal) -> bool:
    if rule.min_quantity is not None and quantity < rule.min_quantity:
        return False
    if rule.max_quantity is not None and quantity >= rule.max_quantity:
        return False
    return True


def _matching_adjustment_rules(rules, *, quantity, values, schema_snapshot, scope, method):
    matched = []
    for rule in sorted(rules, key=lambda item: (item.priority, item.code)):
        if not rule.is_active:
            continue
        if not _quantity_within_bounds(rule, quantity):
            continue
        if not _all_conditions_match(
            list(rule.conditions.all()),
            quantity=quantity,
            values=values,
            schema_snapshot=schema_snapshot,
            scope=scope,
            selected_production_method=method,
        ):
            continue
        matched.append(rule)
    if not matched:
        return []
    exclusive = [
        rule
        for rule in matched
        if rule.stacking_behavior == StackingBehavior.EXCLUSIVE
    ]
    return [exclusive[0]] if exclusive else matched


def _adjustment_raw_amount(rule, *, subtotal: Decimal, adjustment_type: str) -> Decimal:
    if adjustment_type not in {
        AdjustmentType.PERCENTAGE,
        AdjustmentType.FIXED_AMOUNT,
        AdjustmentType.GROUP_PRICE_ADJUSTMENT,
        AdjustmentType.TIER_AMOUNT,
    }:
        raise UnsupportedPricingCalculation("Unsupported adjustment type.")
    if rule.percentage is not None:
        amount = _percentage_of(
            Decimal(rule.percentage), subtotal, field="adjustment percentage"
        )
    elif rule.amount_toman is not None:
        amount = Decimal(rule.amount_toman)
    else:
        raise UnsupportedPricingCalculation(
            "An adjustment rule has no percentage or amount."
        )
    if rule.cap_toman is not None:
        amount = min(amount, Decimal(rule.cap_toman))
    if rule.floor_toman is not None:
        amount = max(amount, Decimal(rule.floor_toman))
    return bounded_decimal_result(amount, field="adjustment amount", allow_negative=False)


def _adjustment_snapshot(rule, *, kind: str, adjustment_type: str) -> dict:
    return {
        "rule_code": rule.code,
        "rule_label": rule.label,
        "kind": kind,
        "adjustment_type": adjustment_type,
        "percentage": (
            canonical_decimal_string(rule.percentage)
            if rule.percentage is not None
            else None
        ),
        "amount_toman": rule.amount_toman,
        "cap_toman": rule.cap_toman,
        "floor_toman": rule.floor_toman,
        "priority": rule.priority,
        "stacking_behavior": rule.stacking_behavior,
        "min_quantity": (
            canonical_decimal_string(rule.min_quantity)
            if rule.min_quantity is not None
            else None
        ),
        "max_quantity": (
            canonical_decimal_string(rule.max_quantity)
            if rule.max_quantity is not None
            else None
        ),
    }


def _calculate_adjustments(
    *,
    version,
    quantity,
    values,
    schema_snapshot,
    scope,
    method,
    subtotal_toman: int,
    next_sequence: int,
) -> tuple[list[CalculatedAdjustment], int]:
    subtotal = Decimal(subtotal_toman)
    adjustments: list[CalculatedAdjustment] = []
    remaining_discount_capacity = subtotal

    discounts = _matching_adjustment_rules(
        version.discount_rules.all(),
        quantity=quantity,
        values=values,
        schema_snapshot=schema_snapshot,
        scope=scope,
        method=method,
    )
    for rule in discounts:
        raw = _adjustment_raw_amount(
            rule, subtotal=subtotal, adjustment_type=rule.discount_type
        )
        if remaining_discount_capacity <= 0:
            break
        raw = min(raw, remaining_discount_capacity)
        amount = -_quantize_non_negative(raw, field="discount amount")
        if amount == 0:
            continue
        remaining_discount_capacity += Decimal(amount)
        adjustments.append(
            CalculatedAdjustment(
                kind=AdjustmentKind.DISCOUNT,
                source_reference=rule.code,
                label=rule.label,
                amount_toman=amount,
                sequence=next_sequence,
                snapshot=_adjustment_snapshot(
                    rule, kind=AdjustmentKind.DISCOUNT, adjustment_type=rule.discount_type
                ),
                rule_code=rule.code,
            )
        )
        next_sequence += 1

    surcharges = _matching_adjustment_rules(
        version.surcharge_rules.all(),
        quantity=quantity,
        values=values,
        schema_snapshot=schema_snapshot,
        scope=scope,
        method=method,
    )
    for rule in surcharges:
        raw = _adjustment_raw_amount(
            rule, subtotal=subtotal, adjustment_type=rule.surcharge_type
        )
        amount = _quantize_non_negative(raw, field="surcharge amount")
        if amount == 0:
            continue
        adjustments.append(
            CalculatedAdjustment(
                kind=AdjustmentKind.SURCHARGE,
                source_reference=rule.code,
                label=rule.label,
                amount_toman=amount,
                sequence=next_sequence,
                snapshot=_adjustment_snapshot(
                    rule, kind=AdjustmentKind.SURCHARGE, adjustment_type=rule.surcharge_type
                ),
                rule_code=rule.code,
            )
        )
        next_sequence += 1

    return adjustments, next_sequence


def _formula_snapshot(formula) -> dict:
    return {
        "code": formula.code,
        "label": formula.label,
        "output_basis": formula.output_basis,
        "output_unit": formula.output_unit,
        "ast": formula.ast_json,
        "checksum": formula.ast_checksum,
        "parser_version": formula.parser_version,
        "evaluator_version": formula.evaluator_version,
        "referenced_variables": list(formula.referenced_variables or []),
    }


def _collect_used_formulas(components, tiers) -> dict:
    result = {}
    for component in components:
        if component.formula_id:
            result[component.formula.code] = _formula_snapshot(component.formula)
    for tier in tiers:
        if tier.formula_id:
            result[tier.formula.code] = _formula_snapshot(tier.formula)
    return {key: result[key] for key in sorted(result)}


def _calculate_line(
    *,
    item: QuoteItemInput,
    line_number: int,
    customer_group,
    at: datetime,
    next_sequence: int,
) -> tuple[CalculatedLine, int]:
    item_kind, product, service_code = _activate_target(item)
    quantity = parse_decimal(
        item.quantity,
        field="quantity",
        min_value=1,
        max_value=Decimal(MAX_QUANTITY_INTEGER + 1) - Decimal(1).scaleb(-MAX_QUANTITY_DECIMAL_PLACES),
        allow_negative=False,
        max_digits=MAX_QUANTITY_DIGITS,
        decimal_places=MAX_QUANTITY_DECIMAL_PLACES,
    )
    if product is not None:
        values, schema_snapshot = _normalize_product_attributes(
            product, item.attributes, quantity=quantity
        )
    else:
        if item.attributes:
            raise PricingInputMismatch(
                "Service items cannot carry product attributes."
            )
        values, schema_snapshot = {}, {}

    method = item.selected_production_method
    _validate_production_method(product, method)

    version = resolve_published_version(
        product=product,
        service_code=service_code,
        customer_group=customer_group,
        at=at,
    )
    _ensure_schema_current(version, product)
    minimum_quantity = Decimal(version.minimum_quantity)
    if quantity < minimum_quantity:
        raise MinimumQuantityNotMet(
            f"Quantity must be at least {canonical_decimal_string(minimum_quantity)}."
        )

    scope = _build_scope(
        quantity,
        version.base_price_toman,
        values,
        schema_snapshot,
    )
    base_price = Decimal(version.base_price_toman)
    components: list[CalculatedComponent] = []
    all_tiers = []
    used_components = []
    for component in version.components.select_related(
        "formula", "production_method"
    ).all():
        used_components.append(component)
        all_tiers.extend(component.tiers.select_related("formula").all())
        calculated = _calculate_component(
            component,
            scope=scope,
            quantity=quantity,
            base_price=base_price,
            selected_production_method=method,
            values=values,
            schema_snapshot=schema_snapshot,
        )
        if calculated is not None:
            components.append(calculated)

    subtotal_toman = sum_toman(
        [version.base_price_toman] + [item.amount_toman for item in components],
        field="line subtotal",
    )
    adjustments, next_sequence = _calculate_adjustments(
        version=version,
        quantity=quantity,
        values=values,
        schema_snapshot=schema_snapshot,
        scope=scope,
        method=method,
        subtotal_toman=subtotal_toman,
        next_sequence=next_sequence,
    )

    running_total = sum_toman(
        [subtotal_toman] + [adjustment.amount_toman for adjustment in adjustments],
        field="line total",
        allow_negative=True,
    )
    minimum_floor_toman = 0
    if version.minimum_charge_toman is not None:
        minimum_floor_toman = version.minimum_charge_toman
        if running_total < minimum_floor_toman:
            shortfall = minimum_floor_toman - running_total
            adjustments.append(
                CalculatedAdjustment(
                    kind=AdjustmentKind.MINIMUM_CHARGE,
                    source_reference=f"minimum_charge:{version.id}",
                    label="Minimum charge",
                    amount_toman=shortfall,
                    sequence=next_sequence,
                    snapshot={
                        "kind": AdjustmentKind.MINIMUM_CHARGE,
                        "minimum_charge_toman": minimum_floor_toman,
                        "before_minimum_toman": running_total,
                        "amount_toman": shortfall,
                        "rule_version_id": str(version.id),
                    },
                    rule_code="minimum_charge",
                )
            )
            next_sequence += 1
            running_total += shortfall

    if running_total < 0:
        raise UnsupportedPricingCalculation("A calculated line total cannot be negative.")
    if running_total < minimum_floor_toman:
        raise UnsupportedPricingCalculation(
            "A calculated line total is below its minimum floor."
        )

    formulas = _collect_used_formulas(used_components, all_tiers)
    internal_breakdown = {
        "base_price_toman": version.base_price_toman,
        "components": [component.snapshot for component in components],
        "adjustments": [
            {
                "kind": adjustment.kind,
                "source_reference": adjustment.source_reference,
                "label": adjustment.label,
                "amount_toman": adjustment.amount_toman,
                "sequence": adjustment.sequence,
                "snapshot": adjustment.snapshot,
            }
            for adjustment in adjustments
        ],
        "subtotal_toman": subtotal_toman,
        "minimum_floor_toman": minimum_floor_toman,
        "line_total_toman": running_total,
        "rule_version_id": str(version.id),
        "rule_version_number": version.version_number,
        "rule_code": version.rule.code,
    }
    customer_visible_breakdown = {
        "components": [
            {"label": component.label, "amount_toman": component.amount_toman}
            for component in components
            if component.is_customer_visible
        ],
        "adjustments": [
            {"label": adjustment.label, "amount_toman": adjustment.amount_toman}
            for adjustment in adjustments
        ],
        "line_total_toman": running_total,
    }

    target_snapshot = (
        {
            "kind": QuoteItemKind.PRODUCT,
            "product_id": str(product.id),
            "sku": product.sku,
            "name": product.name,
        }
        if product is not None
        else {
            "kind": QuoteItemKind.SERVICE,
            "service_code_id": str(service_code.id),
            "code": service_code.code,
            "label": service_code.label,
        }
    )
    line_snapshot = {
        "line_number": line_number,
        "target": target_snapshot,
        "quantity": canonical_decimal_string(quantity),
        "selected_production_method_id": (
            str(method.id) if method is not None else None
        ),
        "attributes": dict(values),
        "attribute_schema": {
            code: dict(schema) for code, schema in sorted(schema_snapshot.items())
        },
        "rule": {
            "rule_id": str(version.rule_id),
            "rule_code": version.rule.code,
            "version_id": str(version.id),
            "version_number": version.version_number,
            "effective_from": version.effective_from.isoformat(),
            "effective_to": (
                version.effective_to.isoformat()
                if version.effective_to is not None
                else None
            ),
            "currency": version.currency,
            "pricing_policy_version": version.pricing_policy_version,
            "rounding_policy": version.rounding_policy,
            "base_price_toman": version.base_price_toman,
            "minimum_quantity": canonical_decimal_string(minimum_quantity),
            "minimum_charge_toman": version.minimum_charge_toman,
        },
        "components": [component.snapshot for component in components],
        "adjustments": [
            {
                "kind": adjustment.kind,
                "source_reference": adjustment.source_reference,
                "label": adjustment.label,
                "amount_toman": adjustment.amount_toman,
                "sequence": adjustment.sequence,
                "snapshot": adjustment.snapshot,
            }
            for adjustment in adjustments
        ],
        "subtotal_toman": subtotal_toman,
        "minimum_floor_toman": minimum_floor_toman,
        "line_total_toman": running_total,
        "formulas": formulas,
    }
    return (
        CalculatedLine(
            line_number=line_number,
            item_kind=item_kind,
            product=product,
            service_code=service_code,
            quantity=quantity,
            selected_production_method=method,
            attribute_values=values,
            attribute_schema_snapshot=schema_snapshot,
            scope=scope,
            version=version,
            components=tuple(components),
            adjustments=tuple(adjustments),
            subtotal_toman=subtotal_toman,
            minimum_floor_toman=minimum_floor_toman,
            line_total_toman=running_total,
            internal_breakdown=internal_breakdown,
            customer_visible_breakdown=customer_visible_breakdown,
            rate_formula_snapshot=formulas,
            snapshot=line_snapshot,
        ),
        next_sequence,
    )


def build_quote_snapshot(
    *,
    quote_number: str,
    customer,
    customer_group,
    effective_at: datetime,
    valid_from: datetime,
    valid_until: datetime,
    currency: str,
    pricing_policy_version: str,
    rounding_policy: str,
    lines,
    extra_adjustments=(),
    extra_metadata: Mapping | None = None,
) -> tuple[dict, tuple[CalculatedAdjustment, ...], int, int, int]:
    """Build a canonical quote snapshot and validate its total invariants."""

    all_adjustments = []
    adjustment_entries = []
    for line in lines:
        for adjustment in line.adjustments:
            all_adjustments.append(adjustment)
            adjustment_entries.append((line.line_number, adjustment))
    for adjustment in extra_adjustments:
        all_adjustments.append(adjustment)
        adjustment_entries.append((None, adjustment))

    subtotal = sum_toman(
        [line.subtotal_toman for line in lines], field="quote subtotal"
    )
    adjustments_total = sum_toman(
        [adjustment.amount_toman for adjustment in all_adjustments],
        field="quote adjustments total",
        allow_negative=True,
    )
    grand_total = sum_toman(
        [subtotal, adjustments_total],
        field="quote grand total",
        allow_negative=True,
    )
    minimum_floor = sum_toman(
        [line.minimum_floor_toman for line in lines],
        field="quote minimum floor",
    )
    if grand_total < minimum_floor:
        raise UnsupportedPricingCalculation(
            "A quote total cannot fall below its minimum floor."
        )

    snapshot = {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "quote": {
            "quote_number": quote_number,
            "customer_id": str(customer.id),
            "customer_group_id": (
                str(customer_group.id) if customer_group is not None else None
            ),
            "effective_at": effective_at.isoformat(),
            "valid_from": valid_from.isoformat(),
            "valid_until": valid_until.isoformat(),
            "currency": currency,
            "pricing_policy_version": pricing_policy_version,
            "rounding_policy": rounding_policy,
            "subtotal_toman": subtotal,
            "adjustments_total_toman": adjustments_total,
            "grand_total_toman": grand_total,
            "minimum_floor_toman": minimum_floor,
        },
        "items": [line.snapshot for line in lines],
        "adjustments": [
            {
                "line_number": line_number,
                "kind": adjustment.kind,
                "source_reference": adjustment.source_reference,
                "label": adjustment.label,
                "amount_toman": adjustment.amount_toman,
                "sequence": adjustment.sequence,
                "snapshot": adjustment.snapshot,
            }
            for line_number, adjustment in adjustment_entries
        ],
        "line_minimum_floors_toman": {
            str(line.line_number): line.minimum_floor_toman for line in lines
        },
        "override": dict(extra_metadata or {}),
    }
    return snapshot, tuple(all_adjustments), subtotal, adjustments_total, grand_total


def calculate_quote(
    *,
    customer,
    items,
    at: datetime | None = None,
    valid_from: datetime | None = None,
    valid_until: datetime,
    request_id: str = "",
    quote_number: str = "PENDING",
) -> CalculatedQuote:
    if customer is None or customer.pk is None:
        raise InvalidPricingInput("A saved customer is required for a quote.")
    item_list = list(items or [])
    if not item_list:
        raise EmptyQuoteError("A quote must contain at least one item.")
    at = at or database_now()
    valid_from = valid_from or at
    if valid_until <= valid_from:
        raise InvalidPricingInput("Quote validity must end after it starts.")

    customer_group = customer.group
    if customer_group is not None and not customer_group.is_active:
        raise InvalidPricingTarget("The customer group is inactive.")

    lines = []
    next_sequence = 1
    for index, item in enumerate(item_list, start=1):
        if not isinstance(item, QuoteItemInput):
            raise InvalidPricingInput("Quote items must be QuoteItemInput values.")
        line, next_sequence = _calculate_line(
            item=item,
            line_number=index,
            customer_group=customer_group,
            at=at,
            next_sequence=next_sequence,
        )
        lines.append(line)

    snapshot, adjustments, subtotal, adjustments_total, grand_total = (
        build_quote_snapshot(
            quote_number=quote_number,
            customer=customer,
            customer_group=customer_group,
            effective_at=at,
            valid_from=valid_from,
            valid_until=valid_until,
            currency=CURRENCY_TOMAN,
            pricing_policy_version=PRICING_POLICY_VERSION,
            rounding_policy=ROUNDING_POLICY,
            lines=lines,
            extra_metadata={"request_id": request_id or ""},
        )
    )
    minimum_floor = snapshot["quote"]["minimum_floor_toman"]
    return CalculatedQuote(
        customer=customer,
        customer_group=customer_group,
        effective_at=at,
        valid_from=valid_from,
        valid_until=valid_until,
        currency=CURRENCY_TOMAN,
        lines=tuple(lines),
        adjustments=adjustments,
        subtotal_toman=subtotal,
        adjustments_total_toman=adjustments_total,
        grand_total_toman=grand_total,
        minimum_floor_toman=minimum_floor,
        pricing_policy_version=PRICING_POLICY_VERSION,
        rounding_policy=ROUNDING_POLICY,
        snapshot=snapshot,
    )


def customer_visible_quote(quote) -> dict:
    """Return only customer-safe quote data; internal costs never leak."""

    items = []
    for item in quote.items.all().order_by("line_number"):
        breakdown = item.customer_visible_breakdown or {}
        components = [
            {
                "label": entry.get("label", ""),
                "amount_toman": int(entry.get("amount_toman", 0)),
            }
            for entry in breakdown.get("components", [])
            if isinstance(entry, dict)
        ]
        adjustments = [
            {
                "label": entry.get("label", ""),
                "amount_toman": int(entry.get("amount_toman", 0)),
            }
            for entry in breakdown.get("adjustments", [])
            if isinstance(entry, dict)
        ]
        items.append(
            {
                "line_number": item.line_number,
                "kind": item.item_kind,
                "quantity": canonical_decimal_string(item.quantity),
                "components": components,
                "adjustments": adjustments,
                "line_total_toman": item.line_total_toman,
            }
        )
    return {
        "quote_number": quote.quote_number,
        "status": quote.status,
        "currency": quote.currency,
        "valid_from": quote.valid_from.isoformat(),
        "valid_until": quote.valid_until.isoformat(),
        "subtotal_toman": quote.subtotal_toman,
        "adjustments_total_toman": quote.adjustments_total_toman,
        "grand_total_toman": quote.grand_total_toman,
        "items": items,
    }


def verify_quote_integrity(quote) -> None:
    """Verify immutable snapshot hashes and every persisted total."""

    from apps.pricing.models import PriceQuoteItemRuleVersion
    from apps.pricing.snapshots import hash_payload

    if not isinstance(quote.snapshot, dict) or not quote.snapshot:
        raise QuoteIntegrityError("The quote snapshot is missing.")
    if hash_payload(quote.snapshot) != quote.snapshot_hash:
        raise QuoteIntegrityError("The quote snapshot hash does not match.")
    header = quote.snapshot.get("quote")
    if not isinstance(header, dict):
        raise QuoteIntegrityError("The quote snapshot header is missing.")
    if header.get("grand_total_toman") != quote.grand_total_toman:
        raise QuoteIntegrityError("The snapshot grand total does not match.")
    if header.get("subtotal_toman") != quote.subtotal_toman:
        raise QuoteIntegrityError("The snapshot subtotal does not match.")
    if header.get("adjustments_total_toman") != quote.adjustments_total_toman:
        raise QuoteIntegrityError("The snapshot adjustments total does not match.")
    if header.get("currency") != quote.currency:
        raise QuoteIntegrityError("The snapshot currency does not match.")

    snapshot_items = quote.snapshot.get("items")
    if not isinstance(snapshot_items, list) or not snapshot_items:
        raise QuoteIntegrityError("The snapshot items are missing.")
    db_items = list(quote.items.all().order_by("line_number"))
    if len(db_items) != len(snapshot_items):
        raise QuoteIntegrityError("The quote item count does not match the snapshot.")

    item_total = 0
    subtotal = 0
    for db_item, snapshot_item in zip(db_items, snapshot_items):
        if snapshot_item.get("line_number") != db_item.line_number:
            raise QuoteIntegrityError("Quote line numbers do not match the snapshot.")
        if snapshot_item.get("line_total_toman") != db_item.line_total_toman:
            raise QuoteIntegrityError("A quote line total does not match the snapshot.")
        breakdown = db_item.internal_breakdown or {}
        if breakdown.get("line_total_toman") != db_item.line_total_toman:
            raise QuoteIntegrityError("A line breakdown total does not match.")
        if breakdown.get("subtotal_toman") != snapshot_item.get("subtotal_toman"):
            raise QuoteIntegrityError("A line subtotal does not match the snapshot.")
        item_total += db_item.line_total_toman
        subtotal += snapshot_item.get("subtotal_toman", 0)

        expected_version_id = snapshot_item.get("rule", {}).get("version_id")
        links = list(
            PriceQuoteItemRuleVersion.objects.filter(quote_item=db_item).values_list(
                "rule_version_id", flat=True
            )
        )
        if len(links) != 1 or str(links[0]) != expected_version_id:
            raise QuoteIntegrityError(
                "Applied rule-version links do not match the snapshot."
            )

    adjustment_total = 0
    quote_level_total = 0
    db_adjustments = list(quote.adjustments.all().order_by("sequence"))
    snapshot_adjustments = quote.snapshot.get("adjustments")
    if not isinstance(snapshot_adjustments, list):
        raise QuoteIntegrityError("The snapshot adjustments are missing.")
    if len(db_adjustments) != len(snapshot_adjustments):
        raise QuoteIntegrityError("The quote adjustment count does not match.")
    for db_adjustment, snapshot_adjustment in zip(
        db_adjustments, snapshot_adjustments
    ):
        if db_adjustment.kind != snapshot_adjustment.get("kind"):
            raise QuoteIntegrityError("An adjustment kind does not match.")
        if db_adjustment.amount_toman != snapshot_adjustment.get("amount_toman"):
            raise QuoteIntegrityError("An adjustment amount does not match.")
        if db_adjustment.sequence != snapshot_adjustment.get("sequence"):
            raise QuoteIntegrityError("An adjustment sequence does not match.")
        expected_line = snapshot_adjustment.get("line_number")
        if db_adjustment.item_id is None:
            if expected_line is not None:
                raise QuoteIntegrityError("A quote-level adjustment is mislabeled.")
            quote_level_total += db_adjustment.amount_toman
        else:
            if db_adjustment.item.line_number != expected_line:
                raise QuoteIntegrityError("An adjustment line number does not match.")
        adjustment_total += db_adjustment.amount_toman

    if subtotal != quote.subtotal_toman:
        raise QuoteIntegrityError("The quote subtotal does not match its lines.")
    if adjustment_total != quote.adjustments_total_toman:
        raise QuoteIntegrityError("The quote adjustments total does not match.")
    if item_total + quote_level_total != quote.grand_total_toman:
        raise QuoteIntegrityError("The quote line totals do not match the grand total.")
    if quote.subtotal_toman + quote.adjustments_total_toman != quote.grand_total_toman:
        raise QuoteIntegrityError("The quote total invariant is broken.")
    minimum_floor = header.get("minimum_floor_toman")
    if not isinstance(minimum_floor, int) or quote.grand_total_toman < minimum_floor:
        raise QuoteIntegrityError("The quote violates its minimum floor.")
