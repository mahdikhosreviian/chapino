"""Trusted input registry and catalog attribute normalization helpers.

These pure helpers sit between external pricing requests and the calculation
engine. They enforce Decimal-only numeric input, canonical snapshots, robust
schema fingerprints and a narrow allow-list of accepted request keys. Models,
services and APIs are intentionally deferred to later authorized phases.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from types import MappingProxyType

from django.core.exceptions import ValidationError as DjangoValidationError

from apps.catalog.validators import validate_attribute_schema
from apps.pricing.errors import (
    InvalidAttributeSchemaError,
    InvalidDecimalError,
    InvalidPricingInput,
    UnsupportedPricingAttributeError,
)
from apps.pricing.money import (
    DEFAULT_DECIMAL_PLACES,
    DEFAULT_MAX_DIGITS,
    PG_BIGINT_MAX,
    PG_BIGINT_MIN,
    canonical_decimal_string,
    ensure_decimal,
    parse_decimal,
)
from apps.pricing.units import SUPPORTED_DIMENSION_UNITS

SUPPORTED_INPUT_TYPES = frozenset(
    {"decimal", "integer", "boolean", "text", "single_choice", "multi_choice"}
)
SUPPORTED_ATTRIBUTE_TYPES = frozenset(
    {
        "text",
        "integer",
        "decimal",
        "single_choice",
        "multi_choice",
        "boolean",
        "dimension",
        "color",
    }
)
FORBIDDEN_REQUEST_KEYS = frozenset(
    {
        "price",
        "unit_price",
        "total",
        "subtotal",
        "total_toman",
        "subtotal_toman",
        "adjustment",
        "adjustments",
        "discount",
        "discounts",
        "discount_percent",
        "surcharge",
        "surcharges",
        "tax",
        "vat",
        "currency",
        "customer_group",
        "group",
        "rule_version",
        "pricing_rule_version",
        "override",
        "manual_override",
        "is_override",
        "cost",
        "internal_cost",
        "components",
        "breakdown",
    }
)

_IDENTIFIER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_UNIT_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_MAX_VARIABLE_NAME_LENGTH = 64
_MAX_OPTIONS = 200
_MAX_OPTION_LENGTH = 255
_MAX_TEXT_LENGTH_LIMIT = 100_000


@dataclass(frozen=True, slots=True)
class InputDefinition:
    """Trusted schema for one submitted pricing input."""

    name: str
    data_type: str
    required: bool = True
    unit: str = ""
    allow_negative: bool = False
    min_value: Decimal | int | None = None
    max_value: Decimal | int | None = None
    options: tuple[str, ...] = ()
    min_items: int | None = None
    max_items: int | None = None
    max_length: int | None = None
    max_digits: int = DEFAULT_MAX_DIGITS
    decimal_places: int = DEFAULT_DECIMAL_PLACES


def _validate_input_name(name, *, field: str = "name") -> str:
    if (
        not isinstance(name, str)
        or not name
        or len(name) > _MAX_VARIABLE_NAME_LENGTH
        or "__" in name
        or not _IDENTIFIER_RE.fullmatch(name)
    ):
        raise InvalidPricingInput(
            "Pricing input names must be safe identifiers.", field=field
        )
    if name.lower() in FORBIDDEN_REQUEST_KEYS:
        raise InvalidPricingInput(
            "Pricing input name is reserved for server-managed values.", field=field
        )
    return name


def _validate_unit(unit) -> str:
    if not isinstance(unit, str) or len(unit) > 32:
        raise InvalidPricingInput("Input unit must be a short string.", field="unit")
    if unit and not _UNIT_RE.fullmatch(unit):
        raise InvalidPricingInput(
            "Input unit must be a lowercase unit token.", field="unit"
        )
    return unit


def _validate_options(options) -> tuple[str, ...]:
    if not isinstance(options, (tuple, list)):
        raise InvalidPricingInput(
            "Choice options must be a sequence of strings.", field="options"
        )
    if not options or len(options) > _MAX_OPTIONS:
        raise InvalidPricingInput(
            "Choice options must contain between 1 and 200 items.", field="options"
        )
    seen: set[str] = set()
    normalized: list[str] = []
    for option in options:
        if (
            not isinstance(option, str)
            or not option.strip()
            or len(option) > _MAX_OPTION_LENGTH
        ):
            raise InvalidPricingInput(
                "Choice options must be non-empty strings up to 255 characters.",
                field="options",
            )
        if option in seen:
            raise InvalidPricingInput("Choice options must be unique.", field="options")
        seen.add(option)
        normalized.append(option)
    return tuple(normalized)


def _normalize_input_definition(definition: InputDefinition) -> InputDefinition:
    if not isinstance(definition, InputDefinition):
        raise InvalidPricingInput("Expected an InputDefinition instance.")
    name = _validate_input_name(definition.name)
    if definition.data_type not in SUPPORTED_INPUT_TYPES:
        raise InvalidPricingInput(
            f"Unsupported input data type for {name}.", field=name
        )
    if not isinstance(definition.required, bool):
        raise InvalidPricingInput("required must be a boolean.", field=name)
    if not isinstance(definition.allow_negative, bool):
        raise InvalidPricingInput("allow_negative must be a boolean.", field=name)
    unit = _validate_unit(definition.unit)

    if (
        isinstance(definition.max_digits, bool)
        or not isinstance(definition.max_digits, int)
        or definition.max_digits < 1
    ):
        raise InvalidPricingInput("max_digits must be a positive integer.", field=name)
    if (
        isinstance(definition.decimal_places, bool)
        or not isinstance(definition.decimal_places, int)
        or definition.decimal_places < 0
        or definition.decimal_places > definition.max_digits
    ):
        raise InvalidPricingInput(
            "decimal_places must be between 0 and max_digits.", field=name
        )

    raw_options = definition.options or ()
    if not isinstance(raw_options, (tuple, list)):
        raise InvalidPricingInput(
            "Choice options must be a sequence of strings.", field="options"
        )
    options = tuple(raw_options)
    if definition.data_type in {"single_choice", "multi_choice"}:
        options = _validate_options(options)
    elif options:
        raise InvalidPricingInput(
            "Options are only allowed for choice input types.", field=name
        )
    if definition.data_type != "multi_choice":
        if definition.min_items is not None or definition.max_items is not None:
            raise InvalidPricingInput(
                "min_items/max_items are only allowed for multi_choice inputs.",
                field=name,
            )
    else:
        for bound_name, bound in (
            ("min_items", definition.min_items),
            ("max_items", definition.max_items),
        ):
            if bound is not None and (
                isinstance(bound, bool) or not isinstance(bound, int) or bound < 0
            ):
                raise InvalidPricingInput(
                    f"{bound_name} must be a non-negative integer.", field=name
                )
        if (
            definition.min_items is not None
            and definition.max_items is not None
            and definition.min_items > definition.max_items
        ):
            raise InvalidPricingInput(
                "min_items cannot be greater than max_items.", field=name
            )
        if (
            definition.max_items is not None
            and definition.max_items > len(options)
        ):
            raise InvalidPricingInput(
                "max_items cannot exceed the number of options.", field=name
            )

    if definition.max_length is not None:
        if definition.data_type != "text":
            raise InvalidPricingInput(
                "max_length is only allowed for text inputs.", field=name
            )
        if (
            isinstance(definition.max_length, bool)
            or not isinstance(definition.max_length, int)
            or definition.max_length < 1
            or definition.max_length > _MAX_TEXT_LENGTH_LIMIT
        ):
            raise InvalidPricingInput(
                "max_length must be a positive bounded integer.", field=name
            )

    if definition.data_type not in {"decimal", "integer"} and (
        definition.min_value is not None
        or definition.max_value is not None
        or definition.allow_negative
    ):
        raise InvalidPricingInput(
            "Numeric bounds are only allowed for numeric input types.", field=name
        )

    min_value = definition.min_value
    max_value = definition.max_value
    if definition.data_type == "decimal":
        if min_value is not None:
            min_value = ensure_decimal(
                min_value, field=f"{name}.min_value", allow_negative=True
            )
        if max_value is not None:
            max_value = ensure_decimal(
                max_value, field=f"{name}.max_value", allow_negative=True
            )
        if min_value is not None and max_value is not None and min_value > max_value:
            raise InvalidPricingInput(
                "min_value cannot be greater than max_value.", field=name
            )
        if not definition.allow_negative:
            if (min_value is not None and min_value < 0) or (
                max_value is not None and max_value < 0
            ):
                raise InvalidPricingInput(
                    "Negative bounds are not allowed when negative inputs are disabled.",
                    field=name,
                )
    elif definition.data_type == "integer":
        for bound_name, bound in (("min_value", min_value), ("max_value", max_value)):
            if bound is not None and (
                isinstance(bound, bool)
                or not isinstance(bound, int)
                or bound < PG_BIGINT_MIN
                or bound > PG_BIGINT_MAX
            ):
                raise InvalidPricingInput(
                    f"{bound_name} must be an integer within PostgreSQL bigint range.",
                    field=name,
                )
        if min_value is not None and max_value is not None and min_value > max_value:
            raise InvalidPricingInput(
                "min_value cannot be greater than max_value.", field=name
            )
        if not definition.allow_negative:
            if (min_value is not None and min_value < 0) or (
                max_value is not None and max_value < 0
            ):
                raise InvalidPricingInput(
                    "Negative bounds are not allowed when negative inputs are disabled.",
                    field=name,
                )

    return replace(
        definition,
        name=name,
        unit=unit,
        options=options,
        min_value=min_value,
        max_value=max_value,
    )


def _normalize_definition_value(
    definition: InputDefinition, value
) -> int | str | bool | list[str]:
    name = definition.name
    data_type = definition.data_type

    if data_type == "decimal":
        parsed = parse_decimal(
            value,
            field=name,
            min_value=definition.min_value,
            max_value=definition.max_value,
            max_digits=definition.max_digits,
            decimal_places=definition.decimal_places,
            allow_negative=definition.allow_negative,
        )
        return canonical_decimal_string(parsed, field=name)

    if data_type == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidPricingInput(f"{name} must be an integer.", field=name)
        if not definition.allow_negative and value < 0:
            raise InvalidPricingInput(f"{name} cannot be negative.", field=name)
        if definition.min_value is not None and value < definition.min_value:
            raise InvalidPricingInput(
                f"{name} must be at least {definition.min_value}.", field=name
            )
        if definition.max_value is not None and value > definition.max_value:
            raise InvalidPricingInput(
                f"{name} must be at most {definition.max_value}.", field=name
            )
        return value

    if data_type == "boolean":
        if not isinstance(value, bool):
            raise InvalidPricingInput(f"{name} must be a boolean.", field=name)
        return value

    if data_type == "text":
        if not isinstance(value, str):
            raise InvalidPricingInput(f"{name} must be a string.", field=name)
        if definition.max_length is not None and len(value) > definition.max_length:
            raise InvalidPricingInput(
                f"{name} cannot exceed {definition.max_length} characters.", field=name
            )
        return value

    if data_type == "single_choice":
        if not isinstance(value, str) or value not in definition.options:
            raise InvalidPricingInput(
                f"{name} must be one of the allowed options.", field=name
            )
        return value

    if data_type == "multi_choice":
        if not isinstance(value, list):
            raise InvalidPricingInput(f"{name} must be a list.", field=name)
        if any(not isinstance(item, str) for item in value):
            raise InvalidPricingInput(
                f"{name} must contain string options only.", field=name
            )
        if len(value) != len(set(value)):
            raise InvalidPricingInput(
                f"{name} must not contain duplicates.", field=name
            )
        if any(item not in definition.options for item in value):
            raise InvalidPricingInput(
                f"{name} contains an option outside the allow-list.", field=name
            )
        if (
            definition.min_items is not None
            and len(value) < definition.min_items
        ):
            raise InvalidPricingInput(
                f"{name} must contain at least {definition.min_items} items.",
                field=name,
            )
        if (
            definition.max_items is not None
            and len(value) > definition.max_items
        ):
            raise InvalidPricingInput(
                f"{name} must contain at most {definition.max_items} items.",
                field=name,
            )
        return sorted(value)

    raise InvalidPricingInput(f"Unsupported input data type for {name}.", field=name)


class PricingInputRegistry:
    """Immutable registry of allowed external pricing inputs."""

    def __init__(self, definitions: Iterable[InputDefinition]):
        if isinstance(definitions, InputDefinition):
            raise InvalidPricingInput("Definitions must be an iterable.")
        normalized: dict[str, InputDefinition] = {}
        for item in definitions:
            definition = _normalize_input_definition(item)
            if definition.name in normalized:
                raise InvalidPricingInput(
                    f"Duplicate pricing input definition: {definition.name}",
                    field=definition.name,
                )
            normalized[definition.name] = definition
        self._definitions = MappingProxyType(normalized)

    @property
    def definitions(self) -> Mapping[str, InputDefinition]:
        return self._definitions

    @property
    def allowed_variables(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                name
                for name, definition in self._definitions.items()
                if definition.data_type in {"decimal", "integer"}
            )
        )

    def normalize_submitted(self, inputs: Mapping) -> dict[str, object]:
        if not isinstance(inputs, Mapping):
            raise InvalidPricingInput("Pricing inputs must be an object.")
        for key in inputs:
            if not isinstance(key, str):
                raise InvalidPricingInput("Pricing input keys must be strings.")
            if key not in self._definitions:
                raise InvalidPricingInput("Unknown pricing input.", field=key[:64])
        normalized: dict[str, object] = {}
        for name, definition in self._definitions.items():
            if name not in inputs:
                if definition.required:
                    raise InvalidPricingInput(
                        f"{name} is required.", field=name
                    )
                continue
            normalized[name] = _normalize_definition_value(
                definition, inputs[name]
            )
        return normalized

    def build_formula_scope(
        self, normalized_inputs: Mapping
    ) -> dict[str, Decimal]:
        if not isinstance(normalized_inputs, Mapping):
            raise InvalidPricingInput("Normalized pricing inputs must be an object.")
        for key in normalized_inputs:
            if not isinstance(key, str) or key not in self._definitions:
                raise InvalidPricingInput(
                    "Unknown pricing input.", field=str(key)[:64]
                )
        for name, definition in self._definitions.items():
            if definition.required and name not in normalized_inputs:
                raise InvalidPricingInput(f"{name} is required.", field=name)

        scope: dict[str, Decimal] = {}
        for name, value in normalized_inputs.items():
            definition = self._definitions[name]
            if definition.data_type == "decimal":
                scope[name] = parse_decimal(
                    value,
                    field=name,
                    min_value=definition.min_value,
                    max_value=definition.max_value,
                    max_digits=definition.max_digits,
                    decimal_places=definition.decimal_places,
                    allow_negative=definition.allow_negative,
                )
            elif definition.data_type == "integer":
                if isinstance(value, bool) or not isinstance(value, int):
                    raise InvalidPricingInput(
                        f"{name} must be an integer.", field=name
                    )
                if not definition.allow_negative and value < 0:
                    raise InvalidPricingInput(
                        f"{name} cannot be negative.", field=name
                    )
                if definition.min_value is not None and value < definition.min_value:
                    raise InvalidPricingInput(
                        f"{name} must be at least {definition.min_value}.", field=name
                    )
                if definition.max_value is not None and value > definition.max_value:
                    raise InvalidPricingInput(
                        f"{name} must be at most {definition.max_value}.", field=name
                    )
                scope[name] = Decimal(value)
        return scope


def _schema_decimal_bound(value, *, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise InvalidAttributeSchemaError("Decimal schema bound is invalid.")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise InvalidAttributeSchemaError("Decimal schema bound must be finite.")
        converted = Decimal(str(value))
    elif isinstance(value, (int, Decimal)):
        converted = Decimal(value)
    else:
        raise InvalidAttributeSchemaError("Decimal schema bound is invalid.")
    try:
        return ensure_decimal(converted, field=field, allow_negative=True)
    except InvalidDecimalError as exc:
        raise InvalidAttributeSchemaError("Decimal schema bound is invalid.") from exc


def normalize_attribute_schema(
    data_type: str, options, validation_rules
) -> dict:
    """Validate a Sprint 2 attribute schema and return canonical metadata."""

    if data_type == "file":
        raise UnsupportedPricingAttributeError(
            "File attributes cannot be normalized as pricing inputs."
        )
    if data_type not in SUPPORTED_ATTRIBUTE_TYPES:
        raise InvalidAttributeSchemaError("Unsupported attribute data type.")
    try:
        validate_attribute_schema(data_type, options, validation_rules)
    except DjangoValidationError as exc:
        raise InvalidAttributeSchemaError() from exc

    rules = validation_rules if isinstance(validation_rules, dict) else {}
    canonical_rules: dict = {}
    if data_type == "text":
        for key in ("min_length", "max_length"):
            if key in rules:
                canonical_rules[key] = rules[key]
    elif data_type == "integer":
        for key in ("min_value", "max_value"):
            if key in rules:
                canonical_rules[key] = rules[key]
    elif data_type == "decimal":
        for key in ("min_value", "max_value"):
            if key in rules:
                canonical_rules[key] = canonical_decimal_string(
                    _schema_decimal_bound(rules[key], field=f"decimal.{key}")
                )
    elif data_type == "multi_choice":
        for key in ("min_items", "max_items"):
            if key in rules:
                canonical_rules[key] = rules[key]

    canonical_options = (
        sorted(options)
        if data_type in {"single_choice", "multi_choice"}
        else []
    )
    snapshot = {
        "data_type": data_type,
        "options": canonical_options,
        "validation_rules": canonical_rules,
    }
    # Prove the snapshot is canonical JSON-serializable before returning it.
    _canonical_json(snapshot)
    return snapshot


def _canonical_json(payload: dict) -> str:
    return json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )


def attribute_schema_fingerprint(
    data_type: str, options, validation_rules
) -> str:
    """Return a deterministic SHA-256 fingerprint of a pricing-relevant schema."""

    snapshot = normalize_attribute_schema(data_type, options, validation_rules)
    return hashlib.sha256(_canonical_json(snapshot).encode("ascii")).hexdigest()


def _normalize_integer_value(value, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidPricingInput(f"{field} must be an integer.", field=field)
    return value


def normalize_attribute_value(
    data_type: str,
    options,
    validation_rules,
    value,
    *,
    field: str = "value",
) -> object:
    """Normalize a dynamic attribute value for pricing/snapshot use.

    Numeric attributes are parsed as strict Decimal and returned as canonical
    decimal strings so snapshots remain JSON-safe and float-free. File
    attributes are rejected for pricing.
    """

    schema = normalize_attribute_schema(data_type, options, validation_rules)
    rules = schema["validation_rules"]
    canonical_options = schema["options"]

    if data_type == "text":
        if not isinstance(value, str):
            raise InvalidPricingInput(f"{field} must be a string.", field=field)
        min_length = rules.get("min_length")
        max_length = rules.get("max_length")
        if min_length is not None and len(value) < min_length:
            raise InvalidPricingInput(
                f"{field} must be at least {min_length} characters.", field=field
            )
        if max_length is not None and len(value) > max_length:
            raise InvalidPricingInput(
                f"{field} must be at most {max_length} characters.", field=field
            )
        return value

    if data_type == "integer":
        integer = _normalize_integer_value(value, field=field)
        if rules.get("min_value") is not None and integer < rules["min_value"]:
            raise InvalidPricingInput(
                f"{field} must be at least {rules['min_value']}.", field=field
            )
        if rules.get("max_value") is not None and integer > rules["max_value"]:
            raise InvalidPricingInput(
                f"{field} must be at most {rules['max_value']}.", field=field
            )
        return integer

    if data_type == "decimal":
        min_value = (
            Decimal(rules["min_value"]) if "min_value" in rules else None
        )
        max_value = (
            Decimal(rules["max_value"]) if "max_value" in rules else None
        )
        parsed = parse_decimal(
            value,
            field=field,
            min_value=min_value,
            max_value=max_value,
            allow_negative=True,
        )
        return canonical_decimal_string(parsed, field=field)

    if data_type == "single_choice":
        if not isinstance(value, str) or value not in canonical_options:
            raise InvalidPricingInput(
                f"{field} must be one of the allowed options.", field=field
            )
        return value

    if data_type == "multi_choice":
        if not isinstance(value, list):
            raise InvalidPricingInput(f"{field} must be a list.", field=field)
        if any(not isinstance(item, str) for item in value):
            raise InvalidPricingInput(
                f"{field} must contain string options only.", field=field
            )
        if len(value) != len(set(value)):
            raise InvalidPricingInput(
                f"{field} must not contain duplicates.", field=field
            )
        if any(item not in canonical_options for item in value):
            raise InvalidPricingInput(
                f"{field} contains an option outside the allow-list.", field=field
            )
        if rules.get("min_items") is not None and len(value) < rules["min_items"]:
            raise InvalidPricingInput(
                f"{field} must contain at least {rules['min_items']} items.",
                field=field,
            )
        if rules.get("max_items") is not None and len(value) > rules["max_items"]:
            raise InvalidPricingInput(
                f"{field} must contain at most {rules['max_items']} items.",
                field=field,
            )
        return sorted(value)

    if data_type == "boolean":
        if not isinstance(value, bool):
            raise InvalidPricingInput(f"{field} must be a boolean.", field=field)
        return value

    if data_type == "dimension":
        if not isinstance(value, dict):
            raise InvalidPricingInput(
                f"{field} must be an object with dimension fields.", field=field
            )
        allowed_keys = {"length", "width", "height", "unit"}
        if set(value) - allowed_keys:
            raise InvalidPricingInput(
                f"{field} contains unsupported dimension fields.", field=field
            )
        if "length" not in value or "width" not in value:
            raise InvalidPricingInput(
                f"{field} requires length and width.", field=field
            )
        unit = value.get("unit")
        if not isinstance(unit, str) or unit not in SUPPORTED_DIMENSION_UNITS:
            raise InvalidPricingInput(
                f"{field} requires a supported dimension unit (mm, cm or m).",
                field=field,
            )
        normalized_dimension: dict[str, str] = {}
        for key in ("length", "width", "height"):
            if key not in value:
                continue
            parsed = parse_decimal(
                value[key],
                field=f"{field}.{key}",
                min_value=0,
                allow_negative=False,
            )
            if parsed <= 0:
                raise InvalidPricingInput(
                    f"{field}.{key} must be greater than zero.",
                    field=f"{field}.{key}",
                )
            normalized_dimension[key] = canonical_decimal_string(
                parsed, field=f"{field}.{key}"
            )
        normalized_dimension["unit"] = unit
        return normalized_dimension

    if data_type == "color":
        if not isinstance(value, str) or not _COLOR_RE.fullmatch(value):
            raise InvalidPricingInput(
                f"{field} must be a hex color such as #RRGGBB or #RGB.",
                field=field,
            )
        return value.lower()

    raise UnsupportedPricingAttributeError(
        f"{field} has an unsupported attribute type."
    )
