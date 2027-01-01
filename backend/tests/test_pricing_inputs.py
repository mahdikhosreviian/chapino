import json
from decimal import Decimal

import pytest

from apps.pricing.dsl import evaluate_formula, parse_formula
from apps.pricing.errors import (
    InvalidAttributeSchemaError,
    InvalidPricingInput,
    UnsupportedPricingAttributeError,
)
from apps.pricing.inputs import (
    FORBIDDEN_REQUEST_KEYS,
    InputDefinition,
    PricingInputRegistry,
    attribute_schema_fingerprint,
    normalize_attribute_schema,
    normalize_attribute_value,
)
from apps.pricing.money import PG_BIGINT_MAX


def make_registry() -> PricingInputRegistry:
    return PricingInputRegistry(
        [
            InputDefinition(
                "quantity",
                "decimal",
                unit="pcs",
                min_value=1,
                max_value=100000,
                max_digits=12,
                decimal_places=3,
            ),
            InputDefinition("color_count", "integer", min_value=1, max_value=8),
            InputDefinition("include_shipping", "boolean", required=False),
            InputDefinition("note", "text", required=False, max_length=100),
            InputDefinition(
                "finish",
                "single_choice",
                options=("gloss", "matte"),
                required=False,
            ),
            InputDefinition(
                "postpress",
                "multi_choice",
                options=("bind", "cut", "fold"),
                min_items=1,
                max_items=2,
                required=False,
            ),
        ]
    )


def test_registry_normalizes_inputs_and_builds_decimal_formula_scope():
    registry = make_registry()
    normalized = registry.normalize_submitted(
        {
            "quantity": "10.500",
            "color_count": 4,
            "include_shipping": False,
            "finish": "gloss",
            "postpress": ["bind", "fold"],
        }
    )
    assert normalized == {
        "quantity": "10.5",
        "color_count": 4,
        "include_shipping": False,
        "finish": "gloss",
        "postpress": ["bind", "fold"],
    }
    assert registry.allowed_variables == ("color_count", "quantity")
    scope = registry.build_formula_scope(normalized)
    assert scope == {"quantity": Decimal("10.5"), "color_count": Decimal("4")}
    formula = parse_formula(
        "quantity * color_count",
        allowed_variables=registry.allowed_variables,
    )
    assert evaluate_formula(formula, scope) == Decimal("42")


def test_registry_rejects_unknown_missing_and_invalid_values():
    registry = make_registry()
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"quantity": "10", "color_count": 2, "total": 1})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"quantity": "10"})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted([])
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"quantity": 10.5, "color_count": 2})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"quantity": "0.5", "color_count": 2})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"quantity": "1.2345", "color_count": 2})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"quantity": "10", "color_count": "2"})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"quantity": "10", "color_count": 2.0})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"quantity": "10", "color_count": True})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"quantity": "10", "color_count": 9})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted(
            {"quantity": "10", "color_count": 2, "note": "x" * 101}
        )
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted(
            {"quantity": "10", "color_count": 2, "finish": "satin"}
        )
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted(
            {"quantity": "10", "color_count": 2, "postpress": ["fold", "fold"]}
        )
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted(
            {"quantity": "10", "color_count": 2, "postpress": ["bind", "fold", "cut"]}
        )
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted(
            {"quantity": "10", "color_count": 2, "postpress": ["unknown"]}
        )


def test_registry_formula_scope_validation_and_immutability():
    registry = make_registry()
    normalized = registry.normalize_submitted(
        {"quantity": "10", "color_count": 2}
    )
    with pytest.raises(InvalidPricingInput):
        registry.build_formula_scope({"quantity": "10"})
    with pytest.raises(InvalidPricingInput):
        registry.build_formula_scope({**normalized, "unknown": 1})
    with pytest.raises(TypeError):
        registry.definitions["quantity"] = InputDefinition("quantity", "decimal")
    assert registry.allowed_variables == ("color_count", "quantity")


def test_registry_rejects_bad_definitions():
    invalid_definitions = [
        InputDefinition("1bad", "decimal"),
        InputDefinition("__private", "decimal"),
        InputDefinition("price", "decimal"),
        InputDefinition("Total", "decimal"),
        InputDefinition("x", "float"),
        InputDefinition("x", "decimal", unit="MM"),
        InputDefinition("x", "text", allow_negative=True),
        InputDefinition("x", "text", min_value=1),
        InputDefinition(
            "x", "decimal", min_value=Decimal("2"), max_value=Decimal("1")
        ),
        InputDefinition("x", "decimal", min_value=-1, allow_negative=False),
        InputDefinition("x", "decimal", min_value=1.5),
        InputDefinition("x", "integer", min_value=True),
        InputDefinition("x", "integer", min_value=PG_BIGINT_MAX + 1),
        InputDefinition("x", "single_choice", options=()),
        InputDefinition("x", "single_choice", options=("a", "a")),
        InputDefinition("x", "single_choice", options=("a", "")),
        InputDefinition("x", "single_choice", options=("a",), min_items=1),
        InputDefinition("x", "multi_choice", options=("a",), max_items=2),
        InputDefinition(
            "x", "multi_choice", options=("a", "b"), min_items=2, max_items=1
        ),
        InputDefinition("x", "text", max_length=0),
        InputDefinition("x", "text", options=("a",)),
        InputDefinition("x", "decimal", max_digits=0),
        InputDefinition("x", "decimal", max_digits=2, decimal_places=3),
    ]
    for definition in invalid_definitions:
        with pytest.raises(InvalidPricingInput):
            PricingInputRegistry([definition])
    with pytest.raises(InvalidPricingInput):
        PricingInputRegistry(
            [InputDefinition("x", "single_choice", options="ab")]
        )
    with pytest.raises(InvalidPricingInput):
        PricingInputRegistry(
            [InputDefinition("x", "single_choice", options=123)]
        )
    with pytest.raises(InvalidPricingInput):
        PricingInputRegistry(
            [
                InputDefinition("x", "decimal"),
                InputDefinition("x", "integer"),
            ]
        )
    assert "price" in FORBIDDEN_REQUEST_KEYS


def test_attribute_schema_normalization_and_fingerprints():
    first = attribute_schema_fingerprint(
        "single_choice", ["b", "a"], {}
    )
    second = attribute_schema_fingerprint(
        "single_choice", ["a", "b"], {}
    )
    changed = attribute_schema_fingerprint("single_choice", ["a", "c"], {})
    assert first == second
    assert first != changed
    assert len(first) == 64
    int(first, 16)

    decimal_first = attribute_schema_fingerprint(
        "decimal", [], {"min_value": 1, "max_value": 2.5}
    )
    decimal_second = attribute_schema_fingerprint(
        "decimal", [], {"max_value": 2.5, "min_value": 1}
    )
    assert decimal_first == decimal_second
    assert decimal_first != attribute_schema_fingerprint(
        "decimal", [], {"min_value": 0, "max_value": 2.5}
    )
    assert normalize_attribute_schema(
        "text", [], {"min_length": 1, "max_length": 5}
    ) == {
        "data_type": "text",
        "options": [],
        "validation_rules": {"min_length": 1, "max_length": 5},
    }


def test_attribute_schema_rejects_invalid_and_file_schemas():
    with pytest.raises(UnsupportedPricingAttributeError):
        normalize_attribute_schema("file", [], {})
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_schema("unknown", [], {})
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_schema("single_choice", [], {})
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_schema("single_choice", ["a", "a"], {})
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_schema("text", [], {"min_value": 1})
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_schema(
            "decimal", [], {"min_value": float("nan")}
        )
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_schema("decimal", [], {"min_value": "1"})


def test_normalize_text_integer_decimal_and_boolean_values():
    assert normalize_attribute_value(
        "text", [], {"min_length": 2, "max_length": 4}, "abcd"
    ) == "abcd"
    with pytest.raises(InvalidPricingInput):
        normalize_attribute_value("text", [], {"min_length": 2}, "a")
    with pytest.raises(InvalidPricingInput):
        normalize_attribute_value("text", [], {"max_length": 2}, "abc")
    with pytest.raises(InvalidPricingInput):
        normalize_attribute_value("text", [], {}, 1)

    assert normalize_attribute_value("integer", [], {"min_value": 1}, 2) == 2
    for bad in (True, "2", 2.0):
        with pytest.raises(InvalidPricingInput):
            normalize_attribute_value("integer", [], {}, bad)
    with pytest.raises(InvalidPricingInput):
        normalize_attribute_value("integer", [], {"max_value": 2}, 3)

    assert normalize_attribute_value("decimal", [], {}, "1.2300") == "1.23"
    assert normalize_attribute_value("decimal", [], {}, 5) == "5"
    assert (
        normalize_attribute_value(
            "decimal", [], {"min_value": 1, "max_value": 2}, "1.5"
        )
        == "1.5"
    )
    for bad in (1.5, True, "NaN", "1e3"):
        with pytest.raises(InvalidPricingInput):
            normalize_attribute_value("decimal", [], {}, bad)
    with pytest.raises(InvalidPricingInput):
        normalize_attribute_value("decimal", [], {"max_value": 2}, "2.1")

    assert normalize_attribute_value("boolean", [], {}, True) is True
    assert normalize_attribute_value("boolean", [], {}, False) is False
    for bad in (1, "true", None):
        with pytest.raises(InvalidPricingInput):
            normalize_attribute_value("boolean", [], {}, bad)


def test_normalize_choice_multi_choice_dimension_and_color_values():
    options = ["gloss", "matte"]
    assert normalize_attribute_value("single_choice", options, {}, "gloss") == "gloss"
    with pytest.raises(InvalidPricingInput):
        normalize_attribute_value("single_choice", options, {}, "satin")
    with pytest.raises(InvalidPricingInput):
        normalize_attribute_value("single_choice", options, {}, 1)

    multi_options = ["fold", "cut", "bind"]
    assert normalize_attribute_value(
        "multi_choice", multi_options, {}, ["fold", "bind"]
    ) == ["bind", "fold"]
    with pytest.raises(InvalidPricingInput):
        normalize_attribute_value(
            "multi_choice", multi_options, {}, ["fold", "fold"]
        )
    with pytest.raises(InvalidPricingInput):
        normalize_attribute_value("multi_choice", multi_options, {}, "fold")
    with pytest.raises(InvalidPricingInput):
        normalize_attribute_value(
            "multi_choice", multi_options, {"min_items": 2}, ["fold"]
        )

    assert normalize_attribute_value(
        "dimension",
        [],
        {},
        {"length": "100", "width": 200, "height": "2.500", "unit": "mm"},
    ) == {
        "length": "100",
        "width": "200",
        "height": "2.5",
        "unit": "mm",
    }
    assert normalize_attribute_value(
        "dimension", [], {}, {"length": "1.5", "width": "2", "unit": "cm"}
    ) == {"length": "1.5", "width": "2", "unit": "cm"}
    for bad in (
        {"length": "100", "width": "200"},
        {"length": "100", "width": "200", "unit": "inch"},
        {"length": "100", "unit": "mm"},
        {"length": "100", "width": "200", "unit": "mm", "extra": 1},
        {"length": "0", "width": "200", "unit": "mm"},
        {"length": "100", "width": -1, "unit": "mm"},
        {"length": 100.0, "width": "200", "unit": "mm"},
        "not-a-dimension",
    ):
        with pytest.raises(InvalidPricingInput):
            normalize_attribute_value("dimension", [], {}, bad)

    assert normalize_attribute_value("color", [], {}, "#AABBCC") == "#aabbcc"
    assert normalize_attribute_value("color", [], {}, "#abc") == "#abc"
    for bad in ("red", "#12", "#ggg", 1):
        with pytest.raises(InvalidPricingInput):
            normalize_attribute_value("color", [], {}, bad)


def test_normalized_values_are_json_safe_and_file_is_rejected():
    values = [
        normalize_attribute_value("decimal", [], {}, "1.50"),
        normalize_attribute_value(
            "dimension", [], {}, {"length": "10", "width": "20", "unit": "mm"}
        ),
        normalize_attribute_value("multi_choice", ["b", "a"], {}, ["b"]),
        normalize_attribute_value("color", [], {}, "#AABBCC"),
    ]
    json.dumps(values)
    with pytest.raises(UnsupportedPricingAttributeError):
        normalize_attribute_value("file", [], {}, {"name": "a.pdf"})
