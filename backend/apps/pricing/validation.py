"""Publication completeness and configuration validation for pricing.

These checks run before a draft version becomes published and also back the
service-level tier mutation guards. They are intentionally stricter than the
database checks: the database protects structural integrity, while this module
protects pricing semantics and fail-closed behavior.
"""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Q

from apps.catalog.models import ProductProductionMethod
from apps.pricing.constants import (
    FORMULA_EVALUATOR_VERSION,
    FORMULA_PARSER_VERSION,
    PRICING_POLICY_VERSION,
    ROUNDING_POLICY,
)
from apps.pricing.dsl import FORMULA_PARSER_VERSION as DSL_PARSER_VERSION
from apps.pricing.dsl import load_formula
from apps.pricing.errors import (
    InvalidPricingTarget,
    PricingSchemaChanged,
    PricingVersionNotPublishable,
    TierOverlapError,
    TierValidationError,
)
from apps.pricing.inputs import (
    attribute_schema_fingerprint,
    normalize_attribute_value,
    normalize_attribute_schema,
)
from apps.pricing.models import (
    AdjustmentType,
    ComponentType,
    ConditionOperator,
    ConditionType,
    FormulaOutputBasis,
    PricingBasis,
    RuleVersionStatus,
)
from apps.pricing.selectors import published_window_overlap_exists

STANDARD_FORMULA_VARIABLES = frozenset(
    {"quantity", "area_m2", "weight_kg", "hours", "color_count", "base_price"}
)
NUMERIC_ATTRIBUTE_TYPES = frozenset({"integer", "decimal"})
SUPPORTED_COMPONENT_BASES = frozenset(PricingBasis.values) - {
    PricingBasis.OTHER,
}
SUPPORTED_COMPONENT_TYPES = frozenset(ComponentType.values)
SUPPORTED_ADJUSTMENT_TYPES = frozenset(AdjustmentType.values)
_TIER_AMOUNT_TYPES = frozenset(
    {AdjustmentType.FIXED_AMOUNT, AdjustmentType.TIER_AMOUNT}
)

_NUMERIC_OPERATORS = frozenset(
    {
        ConditionOperator.EQUALS,
        ConditionOperator.NOT_EQUALS,
        ConditionOperator.LESS_THAN,
        ConditionOperator.LESS_THAN_OR_EQUAL,
        ConditionOperator.GREATER_THAN,
        ConditionOperator.GREATER_THAN_OR_EQUAL,
        ConditionOperator.IN,
        ConditionOperator.NOT_IN,
        ConditionOperator.BETWEEN,
    }
)
_RANGE_OPERATORS = frozenset(
    {
        ConditionOperator.LESS_THAN,
        ConditionOperator.LESS_THAN_OR_EQUAL,
        ConditionOperator.GREATER_THAN,
        ConditionOperator.GREATER_THAN_OR_EQUAL,
        ConditionOperator.BETWEEN,
    }
)


def _fail(message: str) -> None:
    raise PricingVersionNotPublishable(message)


def attribute_map_for_product(product) -> dict:
    if product is None:
        return {}
    return {attribute.code: attribute for attribute in product.attributes.all()}


def _active_attribute(attribute_map: dict, code: str, *, field: str = "condition"):
    attribute = attribute_map.get(code)
    if attribute is None or not attribute.is_active:
        raise PricingSchemaChanged(
            f"{field} references a missing or inactive product attribute."
        )
    return attribute


def _normalized_attribute_value(attribute, value, *, field: str):
    return normalize_attribute_value(
        attribute.data_type,
        attribute.options,
        attribute.validation_rules,
        value,
        field=field,
    )


def _validate_range(condition, *, field: str) -> None:
    if condition.operator not in _RANGE_OPERATORS:
        raise PricingVersionNotPublishable(f"{field} has an invalid range operator.")
    if condition.operator == ConditionOperator.BETWEEN:
        if condition.min_value is None or condition.max_value is None:
            raise PricingVersionNotPublishable(
                f"{field} BETWEEN requires min_value and max_value."
            )
    elif condition.min_value is None and condition.max_value is None:
        raise PricingVersionNotPublishable(
            f"{field} requires at least one numeric bound."
        )
    if (
        condition.min_value is not None
        and condition.max_value is not None
        and condition.min_value > condition.max_value
    ):
        raise PricingVersionNotPublishable(
            f"{field} min_value cannot exceed max_value."
        )
    if condition.value_json is not None:
        raise PricingVersionNotPublishable(
            f"{field} must not also define value_json."
        )


def _validate_membership_value(attribute, value, *, field: str):
    if not isinstance(value, list) or not value:
        raise PricingVersionNotPublishable(
            f"{field} requires a non-empty list value."
        )
    normalized = []
    for item in value:
        if attribute.data_type == "multi_choice":
            if not isinstance(item, str) or item not in (attribute.options or []):
                raise PricingVersionNotPublishable(
                    f"{field} contains an invalid multi-choice option."
                )
            normalized.append(item)
        elif attribute.data_type == "single_choice":
            if not isinstance(item, str) or item not in (attribute.options or []):
                raise PricingVersionNotPublishable(
                    f"{field} contains an invalid choice option."
                )
            normalized.append(item)
        else:
            normalized.append(
                _normalized_attribute_value(attribute, item, field=field)
            )
    return normalized


def validate_condition(condition, *, version, product, attribute_map: dict) -> None:
    if (
        condition.component_id is None
        and condition.discount_rule_id is None
        and condition.surcharge_rule_id is None
    ):
        raise PricingVersionNotPublishable(
            "A pricing condition must be bound to exactly one target."
        )
    if condition.version_id != version.id:
        raise PricingVersionNotPublishable(
            "A pricing condition must belong to its pricing version."
        )

    condition_type = condition.condition_type
    operator = condition.operator

    if condition_type in {
        ConditionType.ATTRIBUTE_COMPARISON,
        ConditionType.ATTRIBUTE_MEMBERSHIP,
        ConditionType.APPROVED_INPUT,
    }:
        if product is None:
            raise PricingVersionNotPublishable(
                "Service rules cannot bind product attribute conditions."
            )
        if not condition.attribute_code:
            raise PricingVersionNotPublishable(
                "Attribute conditions require an attribute_code."
            )
        attribute = _active_attribute(
            attribute_map, condition.attribute_code, field="condition"
        )
        if condition_type == ConditionType.ATTRIBUTE_MEMBERSHIP:
            if operator not in {ConditionOperator.IN, ConditionOperator.NOT_IN}:
                raise PricingVersionNotPublishable(
                    "ATTRIBUTE_MEMBERSHIP requires IN or NOT_IN."
                )
            _validate_membership_value(
                attribute, condition.value_json, field="condition"
            )
            if condition.min_value is not None or condition.max_value is not None:
                raise PricingVersionNotPublishable(
                    "Membership conditions cannot define numeric bounds."
                )
        elif condition_type == ConditionType.APPROVED_INPUT:
            if operator not in {
                ConditionOperator.EQUALS,
                ConditionOperator.NOT_EQUALS,
                ConditionOperator.IN,
                ConditionOperator.NOT_IN,
            }:
                raise PricingVersionNotPublishable(
                    "APPROVED_INPUT has an invalid operator."
                )
            if operator in {ConditionOperator.IN, ConditionOperator.NOT_IN}:
                _validate_membership_value(
                    attribute, condition.value_json, field="condition"
                )
            else:
                if condition.value_json is None:
                    raise PricingVersionNotPublishable(
                        "APPROVED_INPUT requires a value_json value."
                    )
                _normalized_attribute_value(
                    attribute, condition.value_json, field="condition"
                )
        else:
            if operator not in _NUMERIC_OPERATORS:
                raise PricingVersionNotPublishable(
                    "ATTRIBUTE_COMPARISON has an invalid operator."
                )
            if operator == ConditionOperator.BETWEEN:
                _validate_range(condition, field="condition")
            elif operator in {ConditionOperator.IN, ConditionOperator.NOT_IN}:
                _validate_membership_value(
                    attribute, condition.value_json, field="condition"
                )
                if condition.min_value is not None or condition.max_value is not None:
                    raise PricingVersionNotPublishable(
                        "IN/NOT_IN conditions cannot define numeric bounds."
                    )
            else:
                if condition.value_json is None:
                    raise PricingVersionNotPublishable(
                        "Attribute comparison requires a value_json value."
                    )
                _normalized_attribute_value(
                    attribute, condition.value_json, field="condition"
                )
                if (
                    operator
                    in {
                        ConditionOperator.LESS_THAN,
                        ConditionOperator.LESS_THAN_OR_EQUAL,
                        ConditionOperator.GREATER_THAN,
                        ConditionOperator.GREATER_THAN_OR_EQUAL,
                    }
                    and attribute.data_type not in NUMERIC_ATTRIBUTE_TYPES | {"text"}
                ):
                    raise PricingVersionNotPublishable(
                        "Ordered comparison is only supported for numeric/text attributes."
                    )
        return

    if condition_type in {
        ConditionType.QUANTITY_RANGE,
        ConditionType.COLOR_COUNT_RANGE,
    }:
        if condition.attribute_code:
            raise PricingVersionNotPublishable(
                "Quantity/color-count ranges must not reference an attribute_code."
            )
        _validate_range(condition, field="condition")
        return

    if condition_type == ConditionType.PRODUCTION_METHOD:
        if operator not in {ConditionOperator.EQUALS, ConditionOperator.IS_TRUE}:
            raise PricingVersionNotPublishable(
                "PRODUCTION_METHOD has an invalid operator."
            )
        if condition.production_method_id is None:
            raise PricingVersionNotPublishable(
                "PRODUCTION_METHOD requires a production_method."
            )
        method = condition.production_method
        if not method.is_active:
            raise PricingVersionNotPublishable(
                "PRODUCTION_METHOD references an inactive method."
            )
        if product is not None and not ProductProductionMethod.objects.filter(
            product=product,
            production_method_id=method.id,
            is_available=True,
        ).exists():
            raise PricingVersionNotPublishable(
                "PRODUCTION_METHOD is not available for this product."
            )
        if (
            condition.value_json is not None
            or condition.min_value is not None
            or condition.max_value is not None
        ):
            raise PricingVersionNotPublishable(
                "PRODUCTION_METHOD must not define value/bounds."
            )
        return

    if condition_type == ConditionType.BOOLEAN_FLAG:
        if product is None or not condition.attribute_code:
            raise PricingVersionNotPublishable(
                "BOOLEAN_FLAG requires a product boolean attribute."
            )
        attribute = _active_attribute(
            attribute_map, condition.attribute_code, field="condition"
        )
        if attribute.data_type != "boolean":
            raise PricingVersionNotPublishable(
                "BOOLEAN_FLAG must reference a boolean attribute."
            )
        if condition.expected_boolean is None:
            raise PricingVersionNotPublishable(
                "BOOLEAN_FLAG requires expected_boolean."
            )
        if operator == ConditionOperator.IS_TRUE and condition.expected_boolean is not True:
            raise PricingVersionNotPublishable(
                "IS_TRUE requires expected_boolean=True."
            )
        if operator == ConditionOperator.IS_FALSE and condition.expected_boolean is not False:
            raise PricingVersionNotPublishable(
                "IS_FALSE requires expected_boolean=False."
            )
        if operator not in {
            ConditionOperator.IS_TRUE,
            ConditionOperator.IS_FALSE,
            ConditionOperator.EQUALS,
            ConditionOperator.NOT_EQUALS,
        }:
            raise PricingVersionNotPublishable(
                "BOOLEAN_FLAG has an invalid operator."
            )
        return

    raise PricingVersionNotPublishable("Unsupported pricing condition type.")


def formula_allowed_variables(version, *, product, attribute_map: dict) -> frozenset[str]:
    allowed = set(STANDARD_FORMULA_VARIABLES)
    if product is not None:
        for code, attribute in attribute_map.items():
            if attribute.is_active and attribute.data_type in NUMERIC_ATTRIBUTE_TYPES:
                allowed.add(code)
    return frozenset(allowed)


def load_version_formula(formula, *, allowed_variables):
    if formula.parser_version != FORMULA_PARSER_VERSION:
        raise PricingVersionNotPublishable(
            "Formula parser version is not supported."
        )
    if formula.evaluator_version != FORMULA_EVALUATOR_VERSION:
        raise PricingVersionNotPublishable(
            "Formula evaluator version is not supported."
        )
    if formula.parser_version != DSL_PARSER_VERSION:
        raise PricingVersionNotPublishable("Formula parser version mismatch.")
    data = {
        "ast": formula.ast_json,
        "variables": list(formula.referenced_variables or []),
        "checksum": formula.ast_checksum,
        "parser_version": formula.parser_version,
    }
    return load_formula(data, allowed_variables=allowed_variables)


def _component_default_mechanism(component) -> bool:
    if component.pricing_basis == PricingBasis.FORMULA:
        return component.formula_id is not None
    if component.pricing_basis == PricingBasis.PERCENTAGE:
        return component.percentage_rate is not None
    return component.rate_amount is not None or component.formula_id is not None


def _validate_formula_mechanism(
    *,
    formula,
    output_basis,
    rate_amount,
    allowed_variables,
    field: str,
):
    load_version_formula(formula, allowed_variables=allowed_variables)
    if output_basis == FormulaOutputBasis.TOMAN:
        if rate_amount is not None:
            raise PricingVersionNotPublishable(
                f"{field} Toman formula must not also define a rate."
            )
    elif output_basis == FormulaOutputBasis.QUANTITY:
        if rate_amount is None:
            raise PricingVersionNotPublishable(
                f"{field} quantity formula requires a rate_amount."
            )
    else:
        raise PricingVersionNotPublishable(
            f"{field} formula output basis is not supported."
        )


def _validate_component_mechanism(
    component, *, allowed_variables: frozenset[str], has_tiers: bool
) -> None:
    if component.pricing_basis not in SUPPORTED_COMPONENT_BASES:
        raise PricingVersionNotPublishable("Unsupported component pricing basis.")
    if component.component_type not in SUPPORTED_COMPONENT_TYPES:
        raise PricingVersionNotPublishable("Unsupported component type.")

    if component.pricing_basis == PricingBasis.PERCENTAGE:
        if component.percentage_rate is None:
            raise PricingVersionNotPublishable(
                "Percentage components require a percentage_rate."
            )
        if component.rate_amount is not None or component.formula_id is not None:
            raise PricingVersionNotPublishable(
                "Percentage components cannot also define a rate or formula."
            )
        return

    if component.pricing_basis == PricingBasis.FORMULA:
        if component.formula_id is None:
            raise PricingVersionNotPublishable(
                "Formula components require a formula."
            )
        if component.percentage_rate is not None:
            raise PricingVersionNotPublishable(
                "Formula components cannot define a percentage_rate."
            )
        _validate_formula_mechanism(
            formula=component.formula,
            output_basis=component.formula.output_basis,
            rate_amount=component.rate_amount,
            allowed_variables=allowed_variables,
            field="Component",
        )
        return

    if component.percentage_rate is not None:
        raise PricingVersionNotPublishable(
            "Only percentage components may define percentage_rate."
        )
    mechanisms = int(component.rate_amount is not None) + int(
        component.formula_id is not None
    )
    if mechanisms > 1:
        raise PricingVersionNotPublishable(
            "A component must not define both a rate and a formula."
        )
    if mechanisms == 0 and not has_tiers:
        raise PricingVersionNotPublishable(
            "Each component must define a rate, formula or quantity tiers."
        )
    if component.formula_id is not None:
        _validate_formula_mechanism(
            formula=component.formula,
            output_basis=component.formula.output_basis,
            rate_amount=component.rate_amount,
            allowed_variables=allowed_variables,
            field="Component",
        )


def _validate_tier_mechanism(
    tier, *, component, allowed_variables: frozenset[str]
) -> None:
    if tier.formula_id is not None:
        if tier.percentage_rate is not None:
            raise TierValidationError(
                "A tier must not combine a formula with a percentage rate."
            )
        if component.pricing_basis == PricingBasis.PERCENTAGE:
            raise TierValidationError(
                "Percentage components cannot use formula tiers."
            )
        _validate_formula_mechanism(
            formula=tier.formula,
            output_basis=tier.formula.output_basis,
            rate_amount=tier.unit_rate,
            allowed_variables=allowed_variables,
            field="Tier",
        )
        return

    if tier.percentage_rate is not None:
        if component.pricing_basis != PricingBasis.PERCENTAGE:
            raise TierValidationError(
                "Percentage tiers are only allowed on percentage components."
            )
        if tier.unit_rate is not None:
            raise TierValidationError(
                "A tier must define exactly one of rate, percentage or formula."
            )
        return

    if tier.unit_rate is None:
        raise TierValidationError(
            "A tier must define a rate, percentage or formula."
        )
    if component.pricing_basis == PricingBasis.PERCENTAGE:
        raise TierValidationError(
            "Percentage components require percentage tiers."
        )
    if component.pricing_basis == PricingBasis.FORMULA:
        raise TierValidationError(
            "Formula components require formula tiers."
        )


def validate_tier_set(
    component,
    *,
    tiers=None,
    allowed_variables: frozenset[str],
    require_complete: bool = True,
) -> None:
    tier_list = list(
        tiers if tiers is not None else component.tiers.all()
    )
    if not tier_list:
        return

    default_available = _component_default_mechanism(component)
    ordered = sorted(tier_list, key=lambda item: (item.min_quantity, item.code))
    seen_ranges: list[tuple[int, int | None, str]] = []
    for tier in ordered:
        if tier.min_quantity < 1:
            raise TierValidationError("Tier minimum quantity must be at least 1.")
        if tier.max_quantity is not None and tier.max_quantity <= tier.min_quantity:
            raise TierValidationError(
                "Tier maximum quantity must be greater than its minimum."
            )
        _validate_tier_mechanism(
            tier, component=component, allowed_variables=allowed_variables
        )
        for other_min, other_max, other_code in seen_ranges:
            if tier.min_quantity < (
                other_max if other_max is not None else 2**31
            ) and (
                other_min < (tier.max_quantity if tier.max_quantity is not None else 2**31)
            ):
                raise TierOverlapError(
                    f"Tier {tier.code} overlaps tier {other_code}."
                )
        seen_ranges.append((tier.min_quantity, tier.max_quantity, tier.code))

    if not require_complete:
        return

    if ordered[0].min_quantity != 1 and not default_available:
        raise TierValidationError(
            "Tiers must start at quantity 1 unless the component has a default."
        )
    for previous, current in zip(ordered, ordered[1:]):
        if previous.max_quantity is None:
            raise TierValidationError(
                "An open-ended tier cannot be followed by another tier."
            )
        if previous.max_quantity != current.min_quantity and not default_available:
            raise TierValidationError(
                "Tier gaps are only allowed when the component has a default."
            )
    if ordered[-1].max_quantity is not None and not default_available:
        raise TierValidationError(
            "The final tier must be open-ended unless the component has a default."
        )


def _validate_component(component, *, version, product, allowed_variables) -> None:
    if component.version_id != version.id:
        raise PricingVersionNotPublishable(
            "A component must belong to its pricing version."
        )
    _validate_component_mechanism(
        component,
        allowed_variables=allowed_variables,
        has_tiers=component.tiers.exists(),
    )
    if component.production_method_id is not None:
        method = component.production_method
        if not method.is_active:
            raise PricingVersionNotPublishable(
                "A component references an inactive production method."
            )
        if product is not None and not ProductProductionMethod.objects.filter(
            product=product,
            production_method_id=method.id,
            is_available=True,
        ).exists():
            raise PricingVersionNotPublishable(
                "A component production method is not available for this product."
            )
    validate_tier_set(component, allowed_variables=allowed_variables)
    for condition in component.conditions.all():
        if condition.component_id != component.id:
            raise PricingVersionNotPublishable(
                "A component condition target is inconsistent."
            )
        validate_condition(
            condition,
            version=version,
            product=product,
            attribute_map=attribute_map_for_product(product),
        )


def _validate_adjustment_rule(rule, *, version, product, attribute_map, kind: str):
    if rule.version_id != version.id:
        raise PricingVersionNotPublishable(
            f"A {kind} rule must belong to its pricing version."
        )
    adjustment_type = (
        rule.discount_type if kind == "discount" else rule.surcharge_type
    )
    if adjustment_type not in SUPPORTED_ADJUSTMENT_TYPES:
        raise PricingVersionNotPublishable(f"Unsupported {kind} type.")
    if adjustment_type == AdjustmentType.PERCENTAGE:
        if rule.percentage is None or rule.amount_toman is not None:
            raise PricingVersionNotPublishable(
                f"{kind.title()} percentage rules require only a percentage."
            )
    elif adjustment_type in _TIER_AMOUNT_TYPES:
        if rule.amount_toman is None or rule.percentage is not None:
            raise PricingVersionNotPublishable(
                f"{kind.title()} amount rules require only an amount."
            )
    elif rule.percentage is None and rule.amount_toman is None:
        raise PricingVersionNotPublishable(
            f"{kind.title()} group adjustments require a percentage or amount."
        )
    if rule.percentage is not None and not (
        Decimal("0") <= rule.percentage <= Decimal("100")
    ):
        raise PricingVersionNotPublishable(
            f"{kind.title()} percentage is outside 0..100."
        )
    if rule.cap_toman is not None and rule.floor_toman is not None:
        if rule.floor_toman > rule.cap_toman:
            raise PricingVersionNotPublishable(
                f"{kind.title()} floor cannot exceed its cap."
            )
    if (
        rule.min_quantity is not None
        and rule.max_quantity is not None
        and rule.max_quantity <= rule.min_quantity
    ):
        raise PricingVersionNotPublishable(
            f"{kind.title()} quantity bounds are inverted."
        )

    for condition in rule.conditions.all():
        if kind == "discount" and condition.discount_rule_id != rule.id:
            raise PricingVersionNotPublishable(
                "A discount condition target is inconsistent."
            )
        if kind == "surcharge" and condition.surcharge_rule_id != rule.id:
            raise PricingVersionNotPublishable(
                "A surcharge condition target is inconsistent."
            )
        validate_condition(
            condition,
            version=version,
            product=product,
            attribute_map=attribute_map,
        )


def referenced_attribute_codes(version) -> set[str]:
    codes: set[str] = set()
    for condition in version.conditions.all():
        if condition.attribute_code:
            codes.add(condition.attribute_code)
    for formula in version.formulas.all():
        for variable in formula.referenced_variables or []:
            if variable not in STANDARD_FORMULA_VARIABLES:
                codes.add(variable)
    return codes


def _validate_schema_fingerprints(
    version, *, product, attribute_map: dict, referenced_codes: set[str]
) -> None:
    stored = version.attribute_schema_fingerprints or {}
    if not isinstance(stored, dict):
        raise PricingSchemaChanged("Schema fingerprints must be an object.")
    if product is None:
        if stored or referenced_codes:
            raise PricingSchemaChanged(
                "Service rules cannot carry product attribute fingerprints."
            )
        return

    for code, fingerprint in stored.items():
        if not isinstance(code, str) or not isinstance(fingerprint, str):
            raise PricingSchemaChanged("Schema fingerprints are malformed.")
        attribute = attribute_map.get(code)
        if attribute is None or not attribute.is_active:
            raise PricingSchemaChanged(
                "A stored schema fingerprint references a missing/inactive attribute."
            )
        expected = attribute_schema_fingerprint(
            attribute.data_type, attribute.options, attribute.validation_rules
        )
        if expected != fingerprint:
            raise PricingSchemaChanged(
                "A stored schema fingerprint does not match the current schema."
            )

    expected_additions: dict[str, str] = {}
    for code in referenced_codes:
        attribute = attribute_map.get(code)
        if attribute is None or not attribute.is_active:
            raise PricingSchemaChanged(
                "A pricing condition/formula references a missing/inactive attribute."
            )
        expected = attribute_schema_fingerprint(
            attribute.data_type, attribute.options, attribute.validation_rules
        )
        stored_fingerprint = stored.get(code)
        if stored_fingerprint is not None and stored_fingerprint != expected:
            raise PricingSchemaChanged(
                "A referenced attribute schema fingerprint has changed."
            )
        expected_additions[code] = expected

    if expected_additions:
        merged = dict(stored)
        merged.update(expected_additions)
        version.attribute_schema_fingerprints = merged
        version.save(
            update_fields=["attribute_schema_fingerprints", "updated_at"]
        )


def _validate_target(rule) -> None:
    if bool(rule.product_id) == bool(rule.service_code_id):
        raise InvalidPricingTarget(
            "A pricing rule must have exactly one product/service target."
        )
    if rule.customer_group_id and not rule.customer_group.is_active:
        raise InvalidPricingTarget("The customer group is inactive.")
    if rule.product_id:
        product = rule.product
        if not product.is_active or not product.category.is_active:
            raise InvalidPricingTarget(
                "The pricing product or its category is inactive."
            )
    else:
        if not rule.service_code.is_active:
            raise InvalidPricingTarget("The pricing service code is inactive.")


def validate_version_for_publication(version) -> None:
    """Validate the complete draft graph and persist derived fingerprints."""

    if version.status != RuleVersionStatus.DRAFT:
        raise PricingVersionNotPublishable("Only draft versions can be published.")
    _validate_target(version.rule)
    if version.currency != "TOM":
        raise PricingVersionNotPublishable("Pricing currency must be TOM.")
    if version.pricing_policy_version != PRICING_POLICY_VERSION:
        raise PricingVersionNotPublishable(
            "Pricing policy version is not supported."
        )
    if version.rounding_policy != ROUNDING_POLICY:
        raise PricingVersionNotPublishable(
            "Rounding policy version is not supported."
        )

    product = version.rule.product
    attribute_map = attribute_map_for_product(product)
    allowed_variables = formula_allowed_variables(
        version, product=product, attribute_map=attribute_map
    )

    for formula in version.formulas.all():
        load_version_formula(formula, allowed_variables=allowed_variables)

    for component in version.components.select_related(
        "formula", "production_method"
    ).all():
        _validate_component(
            component,
            version=version,
            product=product,
            allowed_variables=allowed_variables,
        )

    for discount in version.discount_rules.all():
        _validate_adjustment_rule(
            discount,
            version=version,
            product=product,
            attribute_map=attribute_map,
            kind="discount",
        )
    for surcharge in version.surcharge_rules.all():
        _validate_adjustment_rule(
            surcharge,
            version=version,
            product=product,
            attribute_map=attribute_map,
            kind="surcharge",
        )

    for condition in version.conditions.all():
        if (
            condition.component_id is None
            and condition.discount_rule_id is None
            and condition.surcharge_rule_id is None
        ):
            raise PricingVersionNotPublishable(
                "Unbound pricing conditions are not allowed."
            )
        validate_condition(
            condition,
            version=version,
            product=product,
            attribute_map=attribute_map,
        )

    _validate_schema_fingerprints(
        version,
        product=product,
        attribute_map=attribute_map,
        referenced_codes=referenced_attribute_codes(version),
    )

    if published_window_overlap_exists(version, exclude_pk=version.pk):
        raise PricingVersionNotPublishable(
            "Another published version overlaps this effective window."
        )


def normalized_schema_snapshot(product, codes: set[str]) -> dict:
    snapshot = {}
    if product is None:
        return snapshot
    for attribute in product.attributes.filter(code__in=sorted(codes)):
        schema = normalize_attribute_schema(
            attribute.data_type, attribute.options, attribute.validation_rules
        )
        snapshot[attribute.code] = {
            **schema,
            "unit": attribute.unit,
            "is_required": attribute.is_required,
            "is_active": attribute.is_active,
            "fingerprint": attribute_schema_fingerprint(
                attribute.data_type, attribute.options, attribute.validation_rules
            ),
        }
    return snapshot
