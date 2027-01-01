import copy
from decimal import Decimal, ROUND_DOWN, getcontext, setcontext

import pytest

from apps.pricing.dsl import (
    FORMULA_PARSER_VERSION,
    evaluate_formula,
    load_formula,
    parse_formula,
    serialize_formula,
)
from apps.pricing.errors import (
    FormulaError,
    FormulaEvaluationError,
    FormulaSyntaxError,
    FormulaValidationError,
)


def test_arithmetic_precedence_associativity_and_unary_operators():
    x = Decimal("3")
    cases = {
        "1 + 2 * 3": Decimal("7"),
        "(1 + 2) * 3": Decimal("9"),
        "10 / 4": Decimal("2.5"),
        "10 - 3 - 2": Decimal("5"),
        "20 / 5 / 2": Decimal("2"),
        "-x + +2": Decimal("-1"),
        "-2 * 3": Decimal("-6"),
        "-(2 + 3)": Decimal("-5"),
        "1.25 * 2.0": Decimal("2.5"),
        "+x": Decimal("3"),
    }
    for source, expected in cases.items():
        formula = parse_formula(source, allowed_variables=["x"])
        assert evaluate_formula(formula, {"x": x}) == expected


def test_variables_and_multiline_whitespace():
    formula = parse_formula(
        "area_m2 *\n rate_toman + 10",
        allowed_variables=["rate_toman", "area_m2", "unused"],
    )
    assert formula.variables == ("area_m2", "rate_toman")
    result = evaluate_formula(
        formula,
        {
            "area_m2": Decimal("2.5"),
            "rate_toman": Decimal("1000"),
            "unused": Decimal("99"),
        },
    )
    assert result == Decimal("2510")


def test_same_formula_canonicalizes_and_hashes_deterministically():
    first = parse_formula("x + 1.50", allowed_variables=["x"])
    second = parse_formula(" x+1.5 ", allowed_variables=["x"])
    different_order = parse_formula("1.5 + x", allowed_variables=["x"])
    assert first.checksum == second.checksum
    assert first.variables == ("x",)
    assert first.parser_version == FORMULA_PARSER_VERSION
    assert len(first.checksum) == 64
    assert first.checksum != different_order.checksum


def test_serialize_load_roundtrip_and_json_safe_shape():
    import json

    formula = parse_formula("(x + 2) * y / 4", allowed_variables=["x", "y"])
    data = serialize_formula(formula)
    assert set(data) == {"ast", "variables", "checksum", "parser_version"}
    assert data["variables"] == ["x", "y"]
    json.dumps(data)
    reloaded = load_formula(data, allowed_variables=["x", "y"])
    assert reloaded == formula
    assert evaluate_formula(reloaded, {"x": Decimal("2"), "y": Decimal("3")}) == (
        Decimal("3")
    )


def test_serialize_rejects_tampered_formula_object():
    formula = parse_formula("x + 1", allowed_variables=["x"])
    bad = type(formula)(
        root=formula.root,
        variables=formula.variables,
        checksum="0" * 64,
        parser_version=formula.parser_version,
    )
    with pytest.raises(FormulaValidationError):
        serialize_formula(bad)


def test_load_rejects_tampered_or_malformed_ast():
    formula = parse_formula("x + 1.5", allowed_variables=["x"])
    data = serialize_formula(formula)

    bad_checksum = copy.deepcopy(data)
    bad_checksum["checksum"] = "f" * 64
    with pytest.raises(FormulaValidationError):
        load_formula(bad_checksum)

    extra_key = copy.deepcopy(data)
    extra_key["source"] = "x + 1.5"
    with pytest.raises(FormulaValidationError):
        load_formula(extra_key)

    noncanonical = copy.deepcopy(data)
    noncanonical["ast"]["right"]["value"] = "1.50"
    with pytest.raises(FormulaValidationError):
        load_formula(noncanonical)

    bad_node = copy.deepcopy(data)
    bad_node["ast"]["type"] = "call"
    with pytest.raises(FormulaValidationError):
        load_formula(bad_node)

    bad_op = copy.deepcopy(data)
    bad_op["ast"]["op"] = "**"
    with pytest.raises(FormulaValidationError):
        load_formula(bad_op)

    wrong_variables = copy.deepcopy(data)
    wrong_variables["variables"] = ["x", "y"]
    with pytest.raises(FormulaValidationError):
        load_formula(wrong_variables)

    wrong_version = copy.deepcopy(data)
    wrong_version["parser_version"] = "999"
    with pytest.raises(FormulaValidationError):
        load_formula(wrong_version)

    with pytest.raises(FormulaValidationError):
        load_formula({})
    with pytest.raises(FormulaValidationError):
        load_formula({"ast": [], "variables": [], "checksum": "0" * 64,
                       "parser_version": "1"})


def test_load_rejects_unapproved_and_extra_ast_keys():
    formula = parse_formula("x + 1", allowed_variables=["x"])
    data = serialize_formula(formula)
    with pytest.raises(FormulaValidationError):
        load_formula(data, allowed_variables=["other"])
    extra = copy.deepcopy(data)
    extra["ast"]["unexpected"] = True
    with pytest.raises(FormulaValidationError):
        load_formula(extra)
    extra_number = copy.deepcopy(data)
    extra_number["ast"]["right"]["extra"] = 1
    with pytest.raises(FormulaValidationError):
        load_formula(extra_number)


@pytest.mark.parametrize(
    "source",
    [
        "",
        "   ",
        "1 +",
        "* 2",
        "(1 + 2",
        "1 + 2)",
        "1 2",
        "x.__class__",
        "__import__('os').system('id')",
        "open('x')",
        "x if y else z",
        "x and y",
        "lambda: 1",
        "1 == 1",
        "[1]",
        '"abc"',
        "`x`",
        "x; y",
        "1e3",
        "1_000",
        "0x10",
        ".5",
        "1.",
        "1..2",
        "2**3",
        "1 & 2",
        "١٢",
        "x\u00a0+\u00a01",
    ],
)
def test_parser_rejects_python_like_and_non_dsl_syntax(source):
    with pytest.raises(FormulaError):
        parse_formula(source, allowed_variables=["x", "y", "e3"])


def test_parser_rejects_unknown_invalid_and_dunder_variables():
    with pytest.raises(FormulaValidationError):
        parse_formula("unknown + 1", allowed_variables=["x"])
    with pytest.raises(FormulaValidationError):
        parse_formula("x", allowed_variables=["__private"])
    with pytest.raises(FormulaValidationError):
        parse_formula("x", allowed_variables=["1bad"])
    with pytest.raises(FormulaValidationError):
        parse_formula("x", allowed_variables="x")


def test_parser_enforces_resource_limits():
    with pytest.raises(FormulaValidationError):
        parse_formula("1" + "+0" * 300, allowed_variables=[])
    with pytest.raises(FormulaValidationError):
        parse_formula("+".join(["x"] * 33), allowed_variables=["x"])
    with pytest.raises(FormulaValidationError):
        parse_formula("(" * 17 + "x" + ")" * 17, allowed_variables=["x"])
    with pytest.raises(FormulaValidationError):
        parse_formula("-" * 17 + "x", allowed_variables=["x"])
    with pytest.raises(FormulaValidationError):
        parse_formula("1234567890123456789", allowed_variables=[])
    with pytest.raises(FormulaValidationError):
        parse_formula("1.1234567", allowed_variables=[])


@pytest.mark.parametrize("source", ["1 / 0", "1 / (0)", "1 / -0", "x / 0.0"])
def test_parser_rejects_constant_zero_division(source):
    with pytest.raises(FormulaValidationError):
        parse_formula(source, allowed_variables=["x"])


def test_evaluator_rejects_runtime_zero_division_missing_and_wrong_types():
    division = parse_formula("x / y", allowed_variables=["x", "y"])
    with pytest.raises(FormulaEvaluationError):
        evaluate_formula(division, {"x": Decimal("1"), "y": Decimal("0")})
    computed_zero = parse_formula("1 / (x - x)", allowed_variables=["x"])
    with pytest.raises(FormulaEvaluationError):
        evaluate_formula(computed_zero, {"x": Decimal("2")})
    with pytest.raises(FormulaEvaluationError):
        evaluate_formula(division, {"x": Decimal("1")})
    for bad_value in (1, 1.0, True, "1", None):
        with pytest.raises(FormulaEvaluationError):
            evaluate_formula(division, {"x": bad_value, "y": Decimal("2")})
    with pytest.raises(FormulaEvaluationError):
        evaluate_formula(division, {"x": Decimal("NaN"), "y": Decimal("2")})
    with pytest.raises(FormulaEvaluationError):
        evaluate_formula(
            division,
            {"x": Decimal("1000000000000000001"), "y": Decimal("2")},
        )


def test_evaluator_rejects_overflow_and_non_formula_objects():
    overflow = parse_formula("x * y", allowed_variables=["x", "y"])
    with pytest.raises(FormulaEvaluationError):
        evaluate_formula(
            overflow,
            {
                "x": Decimal("999999999999999999"),
                "y": Decimal("999999999999999999"),
            },
        )
    with pytest.raises(FormulaEvaluationError):
        evaluate_formula("1 + 1", {})
    with pytest.raises(FormulaEvaluationError):
        evaluate_formula(overflow, [("x", Decimal("1"))])


def test_evaluator_uses_local_decimal_context_without_mutating_caller():
    original = getcontext().copy()
    try:
        getcontext().prec = 7
        getcontext().rounding = ROUND_DOWN
        formula = parse_formula("1 / 3", allowed_variables=[])
        assert evaluate_formula(formula, {}) == Decimal(
            "0.3333333333333333333333333333"
        )
        assert getcontext().prec == 7
        assert getcontext().rounding == ROUND_DOWN
    finally:
        setcontext(original)


def test_serialize_load_unary_formula_and_reject_more_malformed_inputs():
    formula = parse_formula("--x + +2", allowed_variables=["x"])
    data = serialize_formula(formula)
    reloaded = load_formula(data)
    assert evaluate_formula(reloaded, {"x": Decimal("3")}) == Decimal("5")
    with pytest.raises(FormulaValidationError):
        parse_formula("x", allowed_variables=["a" * 65])
    with pytest.raises(FormulaValidationError):
        parse_formula("x", allowed_variables=123)
    with pytest.raises(FormulaSyntaxError):
        parse_formula(None, allowed_variables=["x"])
    with pytest.raises(FormulaEvaluationError):
        evaluate_formula("not a formula", {})
    with pytest.raises(FormulaValidationError):
        load_formula({**data, "variables": [1]})
    with pytest.raises(FormulaValidationError):
        load_formula({**data, "checksum": "short"})
    malformed_node = copy.deepcopy(data)
    malformed_node["ast"] = {"type": "binary", "op": "/", "left": {"type": "number", "value": "1"}, "right": {"type": "unary", "op": "-", "operand": {"type": "number", "value": "0"}}}
    with pytest.raises(FormulaValidationError):
        load_formula(malformed_node)


def test_formula_syntax_error_is_distinct_from_validation_error():
    with pytest.raises(FormulaSyntaxError) as syntax:
        parse_formula("1 +", allowed_variables=[])
    assert syntax.value.code == "invalid_formula_syntax"
    with pytest.raises(FormulaValidationError) as validation:
        parse_formula("y + 1", allowed_variables=["x"])
    assert validation.value.code == "invalid_formula"
