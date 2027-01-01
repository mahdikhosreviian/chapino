"""Restricted pricing DSL parser, canonical AST and pure evaluator.

The DSL intentionally supports only decimal literals, approved variable names,
parentheses, unary +/- and binary + - * /. There are no function calls,
attribute access, strings, comparisons, loops or dynamic lookups. Source text
is parsed into a canonical AST and never executed as Python/JavaScript.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal, DecimalException

from apps.pricing.errors import (
    FormulaEvaluationError,
    FormulaSyntaxError,
    FormulaValidationError,
    PricingError,
)
from apps.pricing.money import (
    DEFAULT_DECIMAL_PLACES,
    DEFAULT_MAX_DIGITS,
    MAX_ABS_DECIMAL,
    canonical_decimal_string,
    decimal_context,
    parse_decimal,
)

FORMULA_PARSER_VERSION = "1"
ALLOWED_UNARY_OPERATORS = frozenset({"+", "-"})
ALLOWED_BINARY_OPERATORS = frozenset({"+", "-", "*", "/"})
MAX_FORMULA_LENGTH = 512
MAX_FORMULA_NODES = 64
MAX_FORMULA_DEPTH = 16
MAX_LITERAL_DIGITS = DEFAULT_MAX_DIGITS
MAX_LITERAL_DECIMAL_PLACES = DEFAULT_DECIMAL_PLACES
MAX_VARIABLE_NAME_LENGTH = 64

_VARIABLE_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_FORMULA_KEYS = frozenset({"ast", "variables", "checksum", "parser_version"})


@dataclass(frozen=True, slots=True)
class NumberNode:
    value: Decimal


@dataclass(frozen=True, slots=True)
class VariableNode:
    name: str


@dataclass(frozen=True, slots=True)
class UnaryNode:
    op: str
    operand: FormulaNode


@dataclass(frozen=True, slots=True)
class BinaryNode:
    op: str
    left: FormulaNode
    right: FormulaNode


FormulaNode = NumberNode | VariableNode | UnaryNode | BinaryNode


@dataclass(frozen=True, slots=True)
class ParsedFormula:
    root: FormulaNode
    variables: tuple[str, ...]
    checksum: str
    parser_version: str = FORMULA_PARSER_VERSION


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str
    value: str
    position: int


def _validate_variable_name(name) -> str:
    if not isinstance(name, str) or not name or len(name) > MAX_VARIABLE_NAME_LENGTH:
        raise FormulaValidationError("Formula variable name is invalid.")
    if "__" in name or not _VARIABLE_NAME_RE.fullmatch(name):
        raise FormulaValidationError("Formula variable name is invalid.")
    return name


def _validated_allowed_variables(allowed_variables: Iterable[str]) -> frozenset[str]:
    if isinstance(allowed_variables, (str, bytes)):
        raise FormulaValidationError("Allowed variables must be an iterable of names.")
    try:
        names = list(allowed_variables)
    except TypeError as exc:
        raise FormulaValidationError(
            "Allowed variables must be an iterable of names."
        ) from exc
    return frozenset(_validate_variable_name(name) for name in names)


def _tokenize(source: str) -> list[_Token]:
    tokens: list[_Token] = []
    index = 0
    length = len(source)
    while index < length:
        char = source[index]
        if char in " \t\r\n":
            index += 1
            continue
        if "0" <= char <= "9":
            start = index
            while index < length and "0" <= source[index] <= "9":
                index += 1
            if index < length and source[index] == ".":
                index += 1
                fraction_start = index
                while index < length and "0" <= source[index] <= "9":
                    index += 1
                if index == fraction_start:
                    raise FormulaSyntaxError(
                        "Formula number has an incomplete decimal part."
                    )
            tokens.append(_Token("NUMBER", source[start:index], start))
            continue
        if ("A" <= char <= "Z") or ("a" <= char <= "z"):
            start = index
            while index < length and (
                ("A" <= source[index] <= "Z")
                or ("a" <= source[index] <= "z")
                or ("0" <= source[index] <= "9")
                or source[index] == "_"
            ):
                index += 1
            tokens.append(_Token("IDENT", source[start:index], start))
            continue
        if char in "+-*/":
            tokens.append(_Token("OP", char, index))
            index += 1
            continue
        if char == "(":
            tokens.append(_Token("LPAREN", char, index))
            index += 1
            continue
        if char == ")":
            tokens.append(_Token("RPAREN", char, index))
            index += 1
            continue
        raise FormulaSyntaxError("Formula contains an unsupported character.")
    tokens.append(_Token("EOF", "", length))
    return tokens


def _node_depth(node: FormulaNode) -> int:
    if isinstance(node, (NumberNode, VariableNode)):
        return 1
    if isinstance(node, UnaryNode):
        return 1 + _node_depth(node.operand)
    return 1 + max(_node_depth(node.left), _node_depth(node.right))


def _is_constant_zero(node: FormulaNode) -> bool:
    if isinstance(node, NumberNode):
        return node.value == 0
    if isinstance(node, UnaryNode) and node.op in ALLOWED_UNARY_OPERATORS:
        return _is_constant_zero(node.operand)
    return False


def _node_to_dict(node: FormulaNode) -> dict:
    if isinstance(node, NumberNode):
        return {"type": "number", "value": canonical_decimal_string(node.value)}
    if isinstance(node, VariableNode):
        return {"type": "variable", "name": node.name}
    if isinstance(node, UnaryNode):
        return {
            "type": "unary",
            "op": node.op,
            "operand": _node_to_dict(node.operand),
        }
    return {
        "type": "binary",
        "op": node.op,
        "left": _node_to_dict(node.left),
        "right": _node_to_dict(node.right),
    }


def _checksum_payload(
    root: FormulaNode,
    variables: tuple[str, ...],
    parser_version: str,
) -> dict:
    return {
        "ast": _node_to_dict(root),
        "variables": list(variables),
        "parser_version": parser_version,
    }


def _canonical_json(payload: dict) -> str:
    return json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )


def _compute_checksum(
    root: FormulaNode,
    variables: tuple[str, ...],
    parser_version: str,
) -> str:
    canonical = _canonical_json(_checksum_payload(root, variables, parser_version))
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


class _Parser:
    def __init__(self, tokens: list[_Token], allowed_variables: frozenset[str]):
        self._tokens = tokens
        self._allowed_variables = allowed_variables
        self._position = 0
        self._node_count = 0
        self._parenthesis_depth = 0
        self._used_variables: set[str] = set()

    @property
    def current(self) -> _Token:
        return self._tokens[self._position]

    def _advance(self) -> _Token:
        token = self.current
        if token.kind != "EOF":
            self._position += 1
        return token

    def _make_node(self, node: FormulaNode) -> FormulaNode:
        self._node_count += 1
        if self._node_count > MAX_FORMULA_NODES:
            raise FormulaValidationError(
                f"Formula cannot contain more than {MAX_FORMULA_NODES} nodes."
            )
        if _node_depth(node) > MAX_FORMULA_DEPTH:
            raise FormulaValidationError(
                f"Formula cannot be deeper than {MAX_FORMULA_DEPTH} levels."
            )
        return node

    def parse(self) -> FormulaNode:
        root = self._parse_expression()
        if self.current.kind != "EOF":
            raise FormulaSyntaxError("Formula contains an unexpected token.")
        self._reject_constant_zero_divisions(root)
        return root

    def _parse_expression(self) -> FormulaNode:
        left = self._parse_term()
        while self.current.kind == "OP" and self.current.value in {"+", "-"}:
            operator = self._advance().value
            right = self._parse_term()
            left = self._make_node(BinaryNode(operator, left, right))
        return left

    def _parse_term(self) -> FormulaNode:
        left = self._parse_unary()
        while self.current.kind == "OP" and self.current.value in {"*", "/"}:
            operator = self._advance().value
            right = self._parse_unary()
            left = self._make_node(BinaryNode(operator, left, right))
        return left

    def _parse_unary(self) -> FormulaNode:
        if self.current.kind == "OP" and self.current.value in {"+", "-"}:
            operator = self._advance().value
            operand = self._parse_unary()
            return self._make_node(UnaryNode(operator, operand))
        return self._parse_primary()

    def _parse_primary(self) -> FormulaNode:
        token = self.current
        if token.kind == "NUMBER":
            self._advance()
            try:
                literal = parse_decimal(
                    token.value,
                    field="formula literal",
                    min_value=0,
                    allow_negative=False,
                    max_digits=MAX_LITERAL_DIGITS,
                    decimal_places=MAX_LITERAL_DECIMAL_PLACES,
                )
            except PricingError:
                raise FormulaValidationError(
                    "Formula numeric literal is outside allowed limits."
                ) from None
            return self._make_node(NumberNode(literal))

        if token.kind == "IDENT":
            self._advance()
            name = _validate_variable_name(token.value)
            if name not in self._allowed_variables:
                raise FormulaValidationError(f"Unknown formula variable: {name}")
            self._used_variables.add(name)
            return self._make_node(VariableNode(name))

        if token.kind == "LPAREN":
            self._advance()
            self._parenthesis_depth += 1
            if self._parenthesis_depth > MAX_FORMULA_DEPTH:
                raise FormulaValidationError(
                    f"Formula cannot be deeper than {MAX_FORMULA_DEPTH} levels."
                )
            expression = self._parse_expression()
            self._parenthesis_depth -= 1
            if self.current.kind != "RPAREN":
                raise FormulaSyntaxError("Formula has an unclosed parenthesis.")
            self._advance()
            return expression

        if token.kind == "RPAREN":
            raise FormulaSyntaxError("Formula contains an unexpected closing parenthesis.")
        raise FormulaSyntaxError("Formula is incomplete or invalid.")

    def _reject_constant_zero_divisions(self, node: FormulaNode) -> None:
        if isinstance(node, UnaryNode):
            self._reject_constant_zero_divisions(node.operand)
            return
        if isinstance(node, BinaryNode):
            if node.op == "/" and _is_constant_zero(node.right):
                raise FormulaValidationError(
                    "Formula cannot divide by a constant zero."
                )
            self._reject_constant_zero_divisions(node.left)
            self._reject_constant_zero_divisions(node.right)


def parse_formula(
    source: str,
    *,
    allowed_variables: Iterable[str],
) -> ParsedFormula:
    """Parse formula text into a canonical immutable AST."""

    if not isinstance(source, str):
        raise FormulaSyntaxError("Formula source must be a string.")
    if len(source) > MAX_FORMULA_LENGTH:
        raise FormulaValidationError(
            f"Formula cannot exceed {MAX_FORMULA_LENGTH} characters."
        )
    if not source.strip():
        raise FormulaSyntaxError("Formula cannot be empty.")
    allowed = _validated_allowed_variables(allowed_variables)
    tokens = _tokenize(source)
    parser = _Parser(tokens, allowed)
    root = parser.parse()
    variables = tuple(sorted(parser._used_variables))
    checksum = _compute_checksum(root, variables, FORMULA_PARSER_VERSION)
    return ParsedFormula(
        root=root,
        variables=variables,
        checksum=checksum,
        parser_version=FORMULA_PARSER_VERSION,
    )


def serialize_formula(formula: ParsedFormula) -> dict:
    """Return the JSON-safe canonical AST representation for persistence."""

    if not isinstance(formula, ParsedFormula):
        raise FormulaValidationError("Expected a ParsedFormula instance.")
    if formula.parser_version != FORMULA_PARSER_VERSION:
        raise FormulaValidationError("Unsupported formula parser version.")
    variables = tuple(_validate_variable_name(name) for name in formula.variables)
    if variables != tuple(sorted(set(variables))):
        raise FormulaValidationError("Formula variables must be sorted and unique.")
    expected_checksum = _compute_checksum(
        formula.root, variables, formula.parser_version
    )
    if not hmac.compare_digest(expected_checksum, formula.checksum):
        raise FormulaValidationError("Formula checksum does not match its AST.")
    return {
        "ast": _node_to_dict(formula.root),
        "variables": list(variables),
        "checksum": formula.checksum,
        "parser_version": formula.parser_version,
    }


def _load_node(
    data,
    *,
    depth: int,
    node_count: list[int],
    used_variables: set[str],
) -> FormulaNode:
    if depth > MAX_FORMULA_DEPTH:
        raise FormulaValidationError(
            f"Formula cannot be deeper than {MAX_FORMULA_DEPTH} levels."
        )
    if not isinstance(data, dict):
        raise FormulaValidationError("Formula AST node must be an object.")
    node_count[0] += 1
    if node_count[0] > MAX_FORMULA_NODES:
        raise FormulaValidationError(
            f"Formula cannot contain more than {MAX_FORMULA_NODES} nodes."
        )
    node_type = data.get("type")
    if node_type == "number":
        if set(data) != {"type", "value"} or not isinstance(data["value"], str):
            raise FormulaValidationError("Formula number node is invalid.")
        try:
            literal = parse_decimal(
                data["value"],
                field="formula literal",
                min_value=0,
                allow_negative=False,
                max_digits=MAX_LITERAL_DIGITS,
                decimal_places=MAX_LITERAL_DECIMAL_PLACES,
            )
        except PricingError:
            raise FormulaValidationError("Formula numeric literal is invalid.") from None
        if canonical_decimal_string(literal) != data["value"]:
            raise FormulaValidationError("Formula numeric literal is not canonical.")
        return NumberNode(literal)

    if node_type == "variable":
        if set(data) != {"type", "name"} or not isinstance(data["name"], str):
            raise FormulaValidationError("Formula variable node is invalid.")
        name = _validate_variable_name(data["name"])
        used_variables.add(name)
        return VariableNode(name)

    if node_type == "unary":
        if set(data) != {"type", "op", "operand"}:
            raise FormulaValidationError("Formula unary node is invalid.")
        operator = data["op"]
        if operator not in ALLOWED_UNARY_OPERATORS:
            raise FormulaValidationError("Formula unary operator is not allowed.")
        operand = _load_node(
            data["operand"],
            depth=depth + 1,
            node_count=node_count,
            used_variables=used_variables,
        )
        return UnaryNode(operator, operand)

    if node_type == "binary":
        if set(data) != {"type", "op", "left", "right"}:
            raise FormulaValidationError("Formula binary node is invalid.")
        operator = data["op"]
        if operator not in ALLOWED_BINARY_OPERATORS:
            raise FormulaValidationError("Formula binary operator is not allowed.")
        left = _load_node(
            data["left"],
            depth=depth + 1,
            node_count=node_count,
            used_variables=used_variables,
        )
        right = _load_node(
            data["right"],
            depth=depth + 1,
            node_count=node_count,
            used_variables=used_variables,
        )
        if operator == "/" and _is_constant_zero(right):
            raise FormulaValidationError("Formula cannot divide by a constant zero.")
        return BinaryNode(operator, left, right)

    raise FormulaValidationError("Formula AST node type is not allowed.")


def load_formula(
    data: dict,
    *,
    allowed_variables: Iterable[str] | None = None,
) -> ParsedFormula:
    """Validate and reload a serialized formula, checking its checksum."""

    if not isinstance(data, dict) or set(data) != _FORMULA_KEYS:
        raise FormulaValidationError("Serialized formula structure is invalid.")
    parser_version = data["parser_version"]
    if parser_version != FORMULA_PARSER_VERSION:
        raise FormulaValidationError("Unsupported formula parser version.")
    raw_variables = data["variables"]
    if not isinstance(raw_variables, list) or any(
        not isinstance(name, str) for name in raw_variables
    ):
        raise FormulaValidationError("Formula variables must be a list of names.")
    variables = tuple(_validate_variable_name(name) for name in raw_variables)
    if variables != tuple(sorted(set(variables))):
        raise FormulaValidationError("Formula variables must be sorted and unique.")

    used_variables: set[str] = set()
    root = _load_node(
        data["ast"],
        depth=1,
        node_count=[0],
        used_variables=used_variables,
    )
    if variables != tuple(sorted(used_variables)):
        raise FormulaValidationError(
            "Formula variables do not match its AST references."
        )

    if allowed_variables is not None:
        allowed = _validated_allowed_variables(allowed_variables)
        if not used_variables.issubset(allowed):
            raise FormulaValidationError("Formula references an unapproved variable.")

    checksum = data["checksum"]
    if not isinstance(checksum, str) or len(checksum) != 64:
        raise FormulaValidationError("Formula checksum is invalid.")
    expected_checksum = _compute_checksum(root, variables, parser_version)
    if not hmac.compare_digest(expected_checksum, checksum):
        raise FormulaValidationError("Formula checksum does not match its AST.")
    return ParsedFormula(
        root=root,
        variables=variables,
        checksum=checksum,
        parser_version=parser_version,
    )


def _checked_result(value: Decimal) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise FormulaEvaluationError("Formula evaluation produced a non-finite value.")
    if abs(value) > MAX_ABS_DECIMAL:
        raise FormulaEvaluationError("Formula result exceeds supported limits.")
    return value


def _evaluate_node(node: FormulaNode, scope: Mapping[str, Decimal]) -> Decimal:
    if isinstance(node, NumberNode):
        return node.value
    if isinstance(node, VariableNode):
        return scope[node.name]
    if isinstance(node, UnaryNode):
        operand = _evaluate_node(node.operand, scope)
        if node.op == "+":
            return _checked_result(+operand)
        return _checked_result(-operand)
    left = _evaluate_node(node.left, scope)
    right = _evaluate_node(node.right, scope)
    if node.op == "+":
        return _checked_result(left + right)
    if node.op == "-":
        return _checked_result(left - right)
    if node.op == "*":
        return _checked_result(left * right)
    if right == 0:
        raise FormulaEvaluationError("Formula division by zero is not allowed.")
    return _checked_result(left / right)


def evaluate_formula(
    formula: ParsedFormula,
    variables: Mapping[str, Decimal],
) -> Decimal:
    """Evaluate a parsed formula using Decimal-only variables."""

    if not isinstance(formula, ParsedFormula):
        raise FormulaEvaluationError("Expected a ParsedFormula instance.")
    if formula.parser_version != FORMULA_PARSER_VERSION:
        raise FormulaEvaluationError("Unsupported formula parser version.")
    if not isinstance(variables, Mapping):
        raise FormulaEvaluationError("Formula variables must be a mapping.")
    try:
        if _node_depth(formula.root) > MAX_FORMULA_DEPTH:
            raise FormulaEvaluationError("Formula AST exceeds supported depth.")
    except AttributeError as exc:
        raise FormulaEvaluationError("Formula AST is invalid.") from exc

    scope: dict[str, Decimal] = {}
    for name in formula.variables:
        if name not in variables:
            raise FormulaEvaluationError(f"Missing formula variable: {name}")
        value = variables[name]
        if not isinstance(value, Decimal):
            raise FormulaEvaluationError(
                f"Formula variable {name} must be a Decimal."
            )
        if not value.is_finite() or abs(value) > MAX_ABS_DECIMAL:
            raise FormulaEvaluationError(
                f"Formula variable {name} is outside allowed limits."
            )
        scope[name] = value

    try:
        with decimal_context():
            return _evaluate_node(formula.root, scope)
    except FormulaEvaluationError:
        raise
    except DecimalException as exc:
        raise FormulaEvaluationError(
            "Formula evaluation failed safely."
        ) from exc
