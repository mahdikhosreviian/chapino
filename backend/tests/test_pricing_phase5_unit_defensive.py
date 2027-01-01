"""Phase 5 unit-level defensive tests for pricing helpers and boundaries.

These tests target controlled-failure branches: API exception mapping,
permission predicates, strict serializer validation, service argument guards
and numeric/attribute normalization edge cases. They use only synthetic data.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import DatabaseError, IntegrityError
from django.db.models.deletion import ProtectedError
from django.test import RequestFactory
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError as DRFValidationError

from apps.audit.models import AuditLog
from apps.pricing import errors, services
from apps.pricing.api import exceptions as api_exceptions
from apps.pricing.api.common import validate_immutable_target
from apps.pricing.api.permissions import HasPricingPermission
from apps.pricing.api.serializers import (
    ManualOverrideSerializer,
    QuantityField,
    StaffDiscountRuleSerializer,
    StaffPricingTierSerializer,
    StaffQuoteIssueItemSerializer,
    StaffQuoteLineSerializer,
    StaffSurchargeRuleSerializer,
    StrictIntegerField,
    StrictSerializer,
    TomanField,
    _require_actor,
    _safe_visible_amount,
    reject_floats,
)
from apps.pricing.dsl import parse_formula
from apps.pricing.errors import (
    FormulaEvaluationError,
    InvalidAttributeSchemaError,
    InvalidDecimalError,
    InvalidPricingInput,
    InvalidPricingTarget,
    MinimumChargeNotMet,
    MinimumQuantityNotMet,
    OverrideBelowMinimum,
    OverridePermissionDenied,
    OverrideReasonRequired,
    OverrideSnapshotMismatch,
    PricingError,
    PricingInputMismatch,
    PricingPermissionDenied,
    PricingVersionNotDraft,
    PricingVersionNotPublished,
    PricingVersionNotPublishable,
    PricingWindowOverlap,
    QuoteExpired,
    QuoteIntegrityError,
    QuoteNotAcceptable,
    QuoteOwnershipError,
    TierOverlapError,
    TierValidationError,
    UnsupportedPricingAttributeError,
)
from apps.pricing.inputs import (
    InputDefinition,
    PricingInputRegistry,
    attribute_schema_fingerprint,
    normalize_attribute_schema,
    normalize_attribute_value,
)
from apps.pricing.models import (
    AdjustmentType,
    PriceQuoteRequest,
    PricingIdempotencyRecord,
    QuoteRequestStatus,
)
from apps.pricing.money import (
    bounded_decimal_result,
    ensure_decimal,
    parse_decimal,
    quantize_toman,
)
from apps.pricing.services import submit_quote_request, update_draft_version
from apps.pricing.snapshots import hash_payload
from apps.pricing.units import (
    apply_waste_allowance,
    convert_length_to_metres,
    percent_to_fraction,
)
from tests.pricing_helpers import (
    grant_pricing_permissions,
    make_actor,
    make_customer,
    make_product,
    make_published_version,
    make_rule,
    make_version,
)

pytestmark = pytest.mark.django_db


def test_map_pricing_exception_translates_every_error_family():
    cases = [
        (OverridePermissionDenied("secret internal detail"), 403, "override_permission_denied", None),
        (PricingPermissionDenied("secret internal detail"), 403, "pricing_permission_denied", None),
        (QuoteOwnershipError("secret internal detail"), 404, "quote_not_found", None),
        (QuoteIntegrityError("secret internal detail"), 409, "quote_integrity_error", None),
        (TierOverlapError("overlap", field="min_quantity"), 409, "pricing_tier_overlap", "min_quantity"),
        (TierValidationError("bad tier", field="code"), 400, "invalid_pricing_tier", "code"),
        (InvalidPricingTarget("inactive target"), 400, "invalid_pricing_target", None),
        (PricingInputMismatch("mismatch"), 400, "pricing_input_mismatch", None),
        (MinimumQuantityNotMet("min qty"), 400, "minimum_quantity_not_met", None),
        (MinimumChargeNotMet("min charge"), 400, "minimum_charge_not_met", None),
        (QuoteNotAcceptable("bad state"), 409, "quote_not_acceptable", None),
        (QuoteExpired("expired"), 409, "quote_expired", None),
        (OverrideSnapshotMismatch("hash"), 409, "override_snapshot_mismatch", None),
        (OverrideBelowMinimum("floor"), 409, "override_below_minimum", None),
        (errors.IdempotencyConflict("reused"), 409, "idempotency_conflict", None),
        (PricingWindowOverlap("window"), 409, "pricing_window_overlap", None),
        (PricingVersionNotDraft("not draft"), 409, "pricing_version_not_draft", None),
        (PricingVersionNotPublished("not published"), 409, "pricing_version_not_published", None),
        (PricingVersionNotPublishable("not publishable"), 409, "pricing_version_not_publishable", None),
        (errors.PricingRuleNotFound("no rule"), 409, "pricing_rule_not_found", None),
        (errors.AmbiguousPricingRule("ambiguous"), 409, "pricing_ambiguous_rule", None),
        (errors.PricingSchemaChanged("schema"), 409, "pricing_schema_changed", None),
        (errors.UnsupportedPricingCalculation("unsupported"), 409, "unsupported_pricing_calculation", None),
        (FormulaEvaluationError("eval"), 409, "formula_evaluation_failed", None),
        (InvalidPricingInput("bad input", field="quantity"), 400, "invalid_pricing_input", "quantity"),
        (errors.FormulaSyntaxError("syntax", field="source"), 400, "invalid_formula_syntax", "source"),
        (errors.FormulaValidationError("invalid", field="source"), 400, "invalid_formula", "source"),
        (PricingError("internal detail that must be hidden"), 409, "pricing_error", None),
    ]

    for error, status_code, code, field in cases:
        mapped = api_exceptions.map_pricing_exception(error)
        assert mapped is not None, error
        assert mapped.status_code == status_code, error
        assert mapped.default_code == code, error
        text = str(mapped.detail)
        assert "secret internal detail" not in text
        if field:
            assert field in mapped.detail
            assert str(mapped.detail[field][0])
        else:
            assert isinstance(mapped.detail, str) or not isinstance(mapped.detail, dict)

    assert api_exceptions.map_pricing_exception(ValueError("plain")) is None
    assert api_exceptions.map_pricing_exception(RuntimeError("plain")) is None


def test_raise_pricing_exception_and_call_service_wrapper():
    controlled = InvalidPricingInput("controlled", field="x")
    with pytest.raises(api_exceptions.PricingAPIException) as raised:
        api_exceptions.raise_pricing_exception(controlled)
    assert raised.value.status_code == 400

    original = ValueError("not controlled")
    with pytest.raises(ValueError) as reraised:
        api_exceptions.raise_pricing_exception(original)
    assert reraised.value is original

    assert api_exceptions.call_pricing_service(lambda value: value + 1, 4) == 5

    def failing(**kwargs):
        raise QuoteIntegrityError("broken")

    with pytest.raises(api_exceptions.PricingAPIException) as wrapped:
        api_exceptions.call_pricing_service(failing, flag=True)
    assert wrapped.value.status_code == 409
    assert wrapped.value.default_code == "quote_integrity_error"


def test_config_write_maps_database_failure_classes_and_returns_success():
    assert api_exceptions.config_write(lambda: "ok") == "ok"

    cases = [
        (ProtectedError("protected", set()), "pricing_item_in_use"),
        (IntegrityError("duplicate key value violates unique constraint"), "pricing_configuration_conflict"),
        (DatabaseError("SELECT * FROM secret_table failed"), "pricing_configuration_error"),
    ]
    for exception, expected_code in cases:
        with pytest.raises(api_exceptions.PricingAPIException) as raised:
            api_exceptions.config_write(lambda exc=exception: (_ for _ in ()).throw(exc))
        assert raised.value.status_code == 409
        assert raised.value.default_code == expected_code
        message = str(raised.value.detail)
        assert "secret_table" not in message
        assert "duplicate key" not in message


def test_has_pricing_permission_enforces_staff_and_exact_codenames():
    factory = RequestFactory()
    staff = grant_pricing_permissions(make_actor(), "publish_pricingruleversion")
    customer = make_customer().user

    def check(user, required):
        request = factory.get("/")
        request.user = user
        view = SimpleNamespace(required_pricing_permission=required)
        return HasPricingPermission().has_permission(request, view)

    assert check(customer, "pricing.publish_pricingruleversion") is False
    assert check(staff, None) is False
    assert check(staff, "") is False
    assert check(staff, "pricing.publish_pricingruleversion") is True
    assert check(staff, ("pricing.publish_pricingruleversion",)) is True
    assert check(staff, ["pricing.publish_pricingruleversion", "pricing.retire_pricingruleversion"]) is False


def test_validate_immutable_target_only_rejects_actual_changes():
    assert validate_immutable_target(None, "current", "field") is None
    assert validate_immutable_target("current", None, "field") is None
    assert validate_immutable_target("same", "same", "field") is None
    with pytest.raises(DRFValidationError) as raised:
        validate_immutable_target("new", "old", "product")
    assert "product" in raised.value.detail


def test_strict_serializer_rejects_unknown_read_only_and_float_values():
    class Sample(StrictSerializer):
        name = serializers.CharField()
        computed = serializers.CharField(read_only=True)

    serializer = Sample(data={"name": "ok", "extra": 1})
    assert not serializer.is_valid()
    assert set(serializer.errors) == {"extra"}

    read_only = Sample(data={"name": "ok", "computed": "x"})
    assert not read_only.is_valid()
    assert set(read_only.errors) == {"computed"}

    with pytest.raises(serializers.ValidationError):
        reject_floats({"nested": [Decimal("1"), {"x": 1.5}]})
    with pytest.raises(serializers.ValidationError):
        reject_floats(2.5, field="attributes")
    assert reject_floats({"a": [1, True, "1.5"], "b": Decimal("2")}) == {
        "a": [1, True, "1.5"],
        "b": Decimal("2"),
    }

    for field in (StrictIntegerField(), TomanField(), QuantityField()):
        for bad in (True, 1.5):
            with pytest.raises(serializers.ValidationError):
                field.run_validation(bad)
    assert TomanField().run_validation("12") == 12
    assert QuantityField().run_validation("1.5") == Decimal("1.5")

    item = StaffQuoteIssueItemSerializer(data={"attributes": ["not", "object"]})
    assert not item.is_valid()
    assert "attributes" in item.errors
    item = StaffQuoteIssueItemSerializer(data={"product": None, "service_code": None})
    assert not item.is_valid()

    override = ManualOverrideSerializer(
        data={
            "new_grand_total_toman": "100",
            "reason": "   ",
            "expected_snapshot_hash": "a" * 64,
            "request_id": "   ",
        }
    )
    assert not override.is_valid()
    assert set(override.errors) == {"reason", "request_id"}


def test_serializer_helper_guards_and_visible_breakdown_redaction():
    with pytest.raises(serializers.ValidationError):
        _require_actor(SimpleNamespace(context={}))
    with pytest.raises(serializers.ValidationError):
        _require_actor(
            SimpleNamespace(
                context={"request": SimpleNamespace(user=SimpleNamespace(pk=None))}
            )
        )
    actor = SimpleNamespace(pk=uuid4())
    assert (
        _require_actor(
            SimpleNamespace(
                context={"request": SimpleNamespace(user=actor)}
            )
        )
        is actor
    )

    assert _safe_visible_amount("not-a-dict") == 0
    assert _safe_visible_amount({"amount_toman": True}) == 0
    assert _safe_visible_amount({"amount_toman": "12"}) == 0
    assert _safe_visible_amount({"amount_toman": 0}) == 0
    assert _safe_visible_amount({"amount_toman": 1250}) == 1250

    line = SimpleNamespace(
        customer_visible_breakdown={
            "components": [
                {"label": "Visible", "amount_toman": 30},
                {"label": "Bad", "amount_toman": True},
                "not-a-dict",
            ],
            "adjustments": [
                {"label": "Discount", "amount_toman": 5},
                {"label": "Missing"},
            ],
        }
    )
    rendered = StaffQuoteLineSerializer().get_visible_breakdown(line)
    assert rendered == {
        "components": [
            {"label": "Visible", "amount_toman": 30},
            {"label": "Bad", "amount_toman": 0},
        ],
        "adjustments": [
            {"label": "Discount", "amount_toman": 5},
            {"label": "Missing", "amount_toman": 0},
        ],
    }

    version = SimpleNamespace(version_number=2, rule=SimpleNamespace(code="r-1"))
    link = SimpleNamespace(
        rule_version_id=uuid4(),
        rule_version=version,
    )
    links = SimpleNamespace(all=lambda: [link])
    quote_item = SimpleNamespace(applied_rule_version_links=links)
    applied = StaffQuoteLineSerializer().get_applied_rule_versions(quote_item)
    assert applied == [
        {
            "version_id": str(link.rule_version_id),
            "version_number": 2,
            "rule_code": "r-1",
        }
    ]


def test_tier_and_adjustment_serializers_reject_inconsistent_configuration():
    tier_serializer = StaffPricingTierSerializer()
    with pytest.raises(serializers.ValidationError) as missing:
        tier_serializer.validate({})
    assert "component" in missing.value.detail

    component = SimpleNamespace(version_id=uuid4())
    with pytest.raises(serializers.ValidationError) as order:
        tier_serializer.validate(
            {
                "component": component,
                "min_quantity": Decimal("5"),
                "max_quantity": Decimal("5"),
                "unit_rate": Decimal("1"),
            }
        )
    assert "max_quantity" in order.value.detail

    other_formula = SimpleNamespace(version_id=uuid4())
    with pytest.raises(serializers.ValidationError) as formula:
        tier_serializer.validate(
            {
                "component": component,
                "formula": other_formula,
                "unit_rate": Decimal("1"),
            }
        )
    assert "formula" in formula.value.detail

    with pytest.raises(serializers.ValidationError) as empty_rate:
        tier_serializer.validate({"component": component})
    assert "unit_rate" in str(empty_rate.value.detail)
    assert tier_serializer.validate(
        {"component": component, "unit_rate": Decimal("1")}
    )["component"] is component

    discount = StaffDiscountRuleSerializer()
    for attrs in (
        {"discount_type": AdjustmentType.PERCENTAGE, "percentage": "5", "amount_toman": 10},
        {"discount_type": AdjustmentType.PERCENTAGE},
        {"discount_type": AdjustmentType.PERCENTAGE, "amount_toman": 10},
        {"discount_type": AdjustmentType.FIXED_AMOUNT, "percentage": "5"},
        {
            "discount_type": AdjustmentType.PERCENTAGE,
            "percentage": "5",
            "min_quantity": "4",
            "max_quantity": "3",
        },
    ):
        with pytest.raises(serializers.ValidationError):
            discount.validate(attrs)
    assert discount.validate(
        {"discount_type": AdjustmentType.FIXED_AMOUNT, "amount_toman": 10}
    )["amount_toman"] == 10

    surcharge = StaffSurchargeRuleSerializer()
    with pytest.raises(serializers.ValidationError) as surcharge_error:
        surcharge.validate({"surcharge_type": AdjustmentType.FIXED_AMOUNT, "percentage": "5"})
    assert "surcharge_type" in surcharge_error.value.detail
    assert surcharge.validate(
        {"surcharge_type": AdjustmentType.PERCENTAGE, "percentage": "5"}
    )["percentage"] == "5"


def test_service_result_helpers_wrap_missing_or_mismatched_records():
    fake = SimpleNamespace
    with pytest.raises(QuoteIntegrityError):
        services._quote_request_result(fake(result_type="PriceQuote", result_id=str(uuid4())))
    with pytest.raises(QuoteIntegrityError):
        services._quote_request_result(
            fake(result_type="PriceQuoteRequest", result_id=str(uuid4()))
        )
    with pytest.raises(QuoteIntegrityError):
        services._quote_request_result(
            fake(result_type="PriceQuoteRequest", result_id="not-a-uuid")
        )
    with pytest.raises(QuoteIntegrityError):
        services._quote_result(
            fake(result_type="PriceQuote", result_id="not-a-uuid")
        )
    assert services._audit_value("effective_from", None) is None
    stamp = timezone.now()
    assert services._audit_value("effective_from", stamp) == stamp.isoformat()
    assert services._audit_value("base_price_toman", 10) == 10


def test_submit_quote_request_rejects_malformed_requested_attributes():
    product = make_product()
    customer = make_customer()
    for bad in (["pages"], "pages", 5, {"pages": 1}.keys()):
        with pytest.raises(InvalidPricingInput):
            submit_quote_request(
                actor=customer.user,
                customer=customer,
                product=product,
                requested_attributes=bad,
            )
    created = submit_quote_request(
        actor=customer.user,
        customer=customer,
        product=product,
        requested_attributes=None,
    )
    assert created.requested_attributes == {}
    assert PriceQuoteRequest.objects.filter(pk=created.pk).exists()


def test_update_draft_version_guards_and_database_error(monkeypatch):
    staff = make_actor()
    with pytest.raises(InvalidPricingInput):
        update_draft_version(None, actor=staff, data={"base_price_toman": 1})
    with pytest.raises(InvalidPricingInput):
        update_draft_version(
            SimpleNamespace(pk=None, rule_id=uuid4()),
            actor=staff,
            data={"base_price_toman": 1},
        )

    rule = make_rule()
    version = make_version(rule, effective_from=timezone.now() - timedelta(days=1))
    with pytest.raises(InvalidPricingInput):
        update_draft_version(
            version, actor=staff, data={"rule": rule, "bogus": 1}
        )

    updated = update_draft_version(
        version,
        actor=staff,
        data={
            "effective_from": timezone.now() - timedelta(days=2),
            "base_price_toman": 1234,
        },
        request_id="req-phase5-edit",
    )
    assert updated.base_price_toman == 1234

    def boom(self, *args, **kwargs):
        raise DatabaseError("synthetic update failure")

    monkeypatch.setattr(type(version), "save", boom)
    with pytest.raises(PricingVersionNotPublishable):
        update_draft_version(
            version, actor=staff, data={"base_price_toman": 999}
        )


def test_money_helpers_cover_bound_and_operation_guards():
    for bad_bound in (1.5, True, "10", object()):
        with pytest.raises(InvalidDecimalError):
            parse_decimal("1", min_value=bad_bound)
    with pytest.raises(InvalidDecimalError):
        parse_decimal("1", max_value=Decimal("NaN"))
    with pytest.raises(InvalidDecimalError):
        ensure_decimal(object())
    with pytest.raises(ValueError):
        parse_decimal("1", max_digits=0)
    with pytest.raises(ValueError):
        parse_decimal("1", max_value=10, min_value=20)
    with pytest.raises(ValueError):
        parse_decimal("1", decimal_places=-1)
    with pytest.raises(InvalidDecimalError):
        parse_decimal("1.2.3")
    with pytest.raises(InvalidDecimalError):
        ensure_decimal(Decimal("Infinity"))

    with pytest.raises(errors.NumericOperationError):
        bounded_decimal_result("1")
    with pytest.raises(errors.NumericOperationError):
        bounded_decimal_result(Decimal("NaN"))
    with pytest.raises(errors.NumericLimitError):
        bounded_decimal_result(Decimal("1e400"))
    with pytest.raises(errors.NumericOperationError):
        bounded_decimal_result(Decimal("-1"), allow_negative=False)
    assert bounded_decimal_result(Decimal("2.5")) == Decimal("2.5")
    assert quantize_toman(Decimal("12.5")) == 13


def test_unit_helpers_reject_zero_negative_and_invalid_inputs():
    with pytest.raises(InvalidPricingInput):
        percent_to_fraction("101")
    with pytest.raises(InvalidPricingInput):
        percent_to_fraction("-1")
    with pytest.raises(InvalidPricingInput):
        apply_waste_allowance("-1", "5")
    assert apply_waste_allowance("10", "10") == Decimal("11.0")
    with pytest.raises(InvalidPricingInput):
        convert_length_to_metres("0", "mm")
    with pytest.raises(InvalidPricingInput):
        convert_length_to_metres("1", "inch")


def test_input_definition_and_registry_validation_edges():
    with pytest.raises(InvalidPricingInput):
        PricingInputRegistry(InputDefinition(name="x", data_type="decimal"))

    bad_definitions = [
        {"name": "Bad Name", "data_type": "decimal"},
        {"name": "x", "data_type": "unknown"},
        {"name": "x", "data_type": "decimal", "required": "yes"},
        {"name": "x", "data_type": "decimal", "allow_negative": 1},
        {"name": "x", "data_type": "decimal", "max_digits": 0},
        {"name": "x", "data_type": "decimal", "max_digits": True},
        {"name": "x", "data_type": "decimal", "unit": "M"},
        {"name": "x", "data_type": "decimal", "unit": "a" * 33},
        {"name": "x", "data_type": "decimal", "unit": "UPPER"},
        {"name": "x", "data_type": "decimal", "max_length": 5},
        {"name": "x", "data_type": "single_choice", "options": "abc"},
        {"name": "x", "data_type": "single_choice", "options": ["a", "a"]},
        {"name": "x", "data_type": "single_choice", "options": ["a"], "min_items": 1},
        {"name": "x", "data_type": "multi_choice", "options": ["a"], "min_items": True},
        {"name": "x", "data_type": "multi_choice", "options": ["a"], "min_items": 2, "max_items": 1},
        {"name": "x", "data_type": "multi_choice", "options": ["a"], "max_items": 2},
        {"name": "x", "data_type": "decimal", "min_value": Decimal("2"), "max_value": Decimal("1")},
        {"name": "x", "data_type": "decimal", "min_value": Decimal("-1")},
        {"name": "x", "data_type": "decimal", "max_value": Decimal("-1")},
        {"name": "x", "data_type": "integer", "min_value": 2, "max_value": 1},
        {"name": "x", "data_type": "integer", "min_value": -1},
        {"name": "x", "data_type": "integer", "max_value": -1},
    ]
    for definition in bad_definitions:
        with pytest.raises(InvalidPricingInput):
            PricingInputRegistry([InputDefinition(**definition)])

    with pytest.raises(InvalidPricingInput):
        PricingInputRegistry(
            [
                InputDefinition(name="dup", data_type="decimal"),
                InputDefinition(name="dup", data_type="decimal"),
            ]
        )

    registry = PricingInputRegistry(
        [
            InputDefinition(name="qty", data_type="decimal", min_value=0),
            InputDefinition(name="pages", data_type="integer", min_value=1, max_value=10),
            InputDefinition(name="flag", data_type="boolean", required=False),
            InputDefinition(name="label", data_type="text", max_length=5, required=False),
            InputDefinition(name="single", data_type="single_choice", options=("a", "b"), required=False),
            InputDefinition(name="multi", data_type="multi_choice", options=("a", "b", "c"), min_items=1, max_items=2, required=False),
        ]
    )
    assert registry.allowed_variables == ("pages", "qty")
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted(["not", "mapping"])
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({1: "x"})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"unknown": "x"})
    with pytest.raises(InvalidPricingInput):
        registry.normalize_submitted({"qty": "1"})

    valid = registry.normalize_submitted(
        {
            "qty": "2.5",
            "pages": 3,
            "flag": False,
            "label": "short",
            "single": "a",
            "multi": ["c", "a"],
        }
    )
    assert valid["qty"] == "2.5"
    assert valid["multi"] == ["a", "c"]

    for field, bad_value in (
        ("qty", "abc"),
        ("pages", True),
        ("pages", 0),
        ("pages", 11),
        ("flag", 1),
        ("label", 5),
        ("label", "toolong"),
        ("single", "z"),
        ("multi", "not-a-list"),
        ("multi", [1]),
        ("multi", ["a", "a"]),
        ("multi", ["z"]),
        ("multi", []),
        ("multi", ["a", "b", "c"]),
    ):
        payload = {"qty": "1", "pages": 2, field: bad_value}
        with pytest.raises(InvalidPricingInput):
            registry.normalize_submitted(payload)

    with pytest.raises(InvalidPricingInput):
        registry.build_formula_scope(["not", "mapping"])
    with pytest.raises(InvalidPricingInput):
        registry.build_formula_scope({"unknown": 1})
    with pytest.raises(InvalidPricingInput):
        registry.build_formula_scope({"qty": Decimal("1")})
    with pytest.raises(InvalidPricingInput):
        registry.build_formula_scope({"qty": Decimal("1"), "pages": Decimal("2")})
    with pytest.raises(InvalidPricingInput):
        registry.build_formula_scope({"qty": Decimal("1"), "pages": True})
    with pytest.raises(InvalidPricingInput):
        registry.build_formula_scope({"qty": Decimal("1"), "pages": 0})
    with pytest.raises(InvalidPricingInput):
        registry.build_formula_scope({"qty": Decimal("1"), "pages": 11})
    scope = registry.build_formula_scope({"qty": Decimal("1"), "pages": 2})
    assert scope == {"qty": Decimal("1"), "pages": Decimal("2")}


def test_attribute_schema_and_value_normalization_edges():
    with pytest.raises(UnsupportedPricingAttributeError):
        normalize_attribute_schema("file", [], {})
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_schema("unknown", [], {})
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_schema("decimal", [], {"min_value": float("nan")})
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_schema("decimal", [], {"min_value": True})
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_schema("decimal", [], {"min_value": object()})
    with pytest.raises(InvalidPricingInput):
        attribute_schema_fingerprint("decimal", [], {"min_value": float("inf")})

    bad_values = [
        ("text", [], {}, 5),
        ("text", [], {"min_length": 3}, "ab"),
        ("text", [], {"max_length": 2}, "abc"),
        ("integer", [], {}, True),
        ("integer", [], {"min_value": 2}, 1),
        ("integer", [], {"max_value": 2}, 3),
        ("decimal", [], {}, 1.5),
        ("single_choice", ["a"], {}, "z"),
        ("multi_choice", ["a", "b"], {}, "a"),
        ("multi_choice", ["a", "b"], {}, [1]),
        ("multi_choice", ["a", "b"], {}, ["a", "a"]),
        ("multi_choice", ["a", "b"], {}, ["z"]),
        ("multi_choice", ["a", "b"], {"min_items": 1}, []),
        ("multi_choice", ["a", "b"], {"max_items": 1}, ["a", "b"]),
        ("boolean", [], {}, 1),
        ("dimension", [], {}, "100x200"),
        ("dimension", [], {}, {"length": "1", "width": "2", "unit": "mm", "extra": 1}),
        ("dimension", [], {}, {"length": "1", "unit": "mm"}),
        ("dimension", [], {}, {"length": "1", "width": "2", "unit": "inch"}),
        ("dimension", [], {}, {"length": "0", "width": "2", "unit": "mm"}),
        ("color", [], {}, "red"),
        ("color", [], {}, 123),
    ]
    for data_type, options, rules, value in bad_values:
        with pytest.raises(InvalidPricingInput):
            normalize_attribute_value(
                data_type, options, rules, value, field="attr"
            )

    assert normalize_attribute_value("text", [], {}, "ok") == "ok"
    assert normalize_attribute_value("integer", [], {}, 4) == 4
    assert normalize_attribute_value("decimal", [], {"min_value": 1}, "1.50") == "1.5"
    assert normalize_attribute_value("single_choice", ["a", "b"], {}, "b") == "b"
    assert normalize_attribute_value("multi_choice", ["a", "b", "c"], {}, ["c", "a"]) == ["a", "c"]
    assert normalize_attribute_value("boolean", [], {}, True) is True
    assert normalize_attribute_value(
        "dimension", [], {}, {"length": "2.50", "width": "3", "unit": "cm"}
    ) == {"length": "2.5", "width": "3", "unit": "cm"}
    assert normalize_attribute_value("color", [], {}, "#AbC") == "#abc"
    with pytest.raises(UnsupportedPricingAttributeError):
        normalize_attribute_value("file", [], {}, "x")
    with pytest.raises(InvalidAttributeSchemaError):
        normalize_attribute_value("unknown", [], {}, "x")


def test_dsl_parser_reports_controlled_errors_for_malformed_sources():
    for source in (
        "",
        "x +",
        "(x + 1",
        "x + 1)",
        "x ** 2",
        "abs(x)",
        "x.y",
        "'x'",
        "x = 1",
        "x; y",
        "__import__('os')",
        "1 / 0",
    ):
        with pytest.raises(errors.FormulaError):
            parse_formula(source, allowed_variables=["x"])
    parsed = parse_formula("-(-x) + +2", allowed_variables=["x"])
    assert parsed is not None
    with pytest.raises(FormulaEvaluationError):
        from apps.pricing.dsl import evaluate_formula

        evaluate_formula(
            parse_formula("x + 1", allowed_variables=["x"]),
            {"x": Decimal("1e999999")},
        )


def test_dsl_limits_reject_oversized_or_deep_sources():
    from apps.pricing.dsl import MAX_FORMULA_DEPTH, MAX_FORMULA_LENGTH, MAX_FORMULA_NODES

    with pytest.raises(errors.FormulaError):
        parse_formula("1" + "0" * (MAX_FORMULA_LENGTH + 1), allowed_variables=[])
    with pytest.raises(errors.FormulaError):
        parse_formula("x" + " + x" * (MAX_FORMULA_NODES // 2 + 2), allowed_variables=["x"])
    with pytest.raises(errors.FormulaError):
        parse_formula("(" * (MAX_FORMULA_DEPTH + 1) + "x" + ")" * (MAX_FORMULA_DEPTH + 1), allowed_variables=["x"])
    with pytest.raises(errors.FormulaError):
        parse_formula("x + 1", allowed_variables=["y"])
    with pytest.raises(errors.FormulaError):
        parse_formula("x + 1", allowed_variables="not-a-collection")


def test_snapshot_and_formula_helpers_reject_unsafe_values():
    from apps.pricing.snapshots import canonical_json, to_jsonable

    with pytest.raises(InvalidPricingInput):
        to_jsonable({"bad": float("nan")})
    with pytest.raises(InvalidPricingInput):
        canonical_json({1: "non-string key"})
    assert hash_payload({"a": Decimal("1.0")}) == hash_payload({"a": "1"})


def test_quote_request_review_services_require_exact_review_permission():
    product = make_product()
    customer = make_customer()
    request = submit_quote_request(
        actor=customer.user,
        customer=customer,
        product=product,
    )
    change_only = grant_pricing_permissions(make_actor(), "change_pricequote")

    for actor in (customer.user, change_only):
        with pytest.raises(PricingPermissionDenied):
            services.reject_quote_request(
                request.id,
                actor=actor,
                reason="not permitted",
                idempotency_key="phase5-review-denied-reject",
            )
        with pytest.raises(PricingPermissionDenied):
            services.issue_quote_from_request(
                request.id,
                actor=actor,
                idempotency_key="phase5-review-denied-issue",
            )

    request.refresh_from_db()
    assert request.status == QuoteRequestStatus.SUBMITTED
    assert not PricingIdempotencyRecord.objects.filter(
        operation__startswith="quote_request."
    ).exists()

    reviewer = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )
    rejected = services.reject_quote_request(
        request.id,
        actor=reviewer,
        reason="synthetic exact-permission rejection",
        idempotency_key="phase5-review-allowed-reject",
    )
    assert rejected.status == QuoteRequestStatus.REJECTED


def test_quote_request_reject_replay_rejects_malformed_stored_results():
    reviewer = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )
    scope = f"user:{reviewer.pk}"
    request_id = uuid4()
    reason = "synthetic malformed replay"
    request_id_text = "req-phase5-malformed-replay"
    request_hash = hash_payload(
        {
            "request_id": str(request_id),
            "actor_id": str(reviewer.pk),
            "reason": reason,
            "request_id_text": request_id_text,
        }
    )
    bad_records = [
        ("phase5-malformed-replay-01", "PriceQuote", str(uuid4())),
        ("phase5-malformed-replay-02", "PriceQuoteRequest", "not-a-uuid"),
        (
            "phase5-malformed-replay-03",
            "PriceQuoteRequest",
            str(uuid4()),
        ),
    ]
    for index, (key, result_type, result_id) in enumerate(bad_records):
        PricingIdempotencyRecord.objects.create(
            actor=reviewer,
            actor_scope=scope,
            operation="quote_request.reject",
            idempotency_key=key,
            request_hash=request_hash,
            result_type=result_type,
            result_id=result_id,
            response_hash=("a" if index % 2 == 0 else "b") * 64,
        )
        with pytest.raises(QuoteIntegrityError):
            services.reject_quote_request(
                request_id,
                actor=reviewer,
                reason=reason,
                idempotency_key=key,
                request_id_text=request_id_text,
            )


def test_review_audit_records_actual_previous_status_for_reject_and_issue():
    reviewer = grant_pricing_permissions(
        make_actor(), "change_pricequoterequest"
    )
    product = make_product()
    rule = make_rule(product=product)
    make_published_version(
        rule,
        effective_from=timezone.now() - timedelta(days=1),
        base_price_toman=1000,
    )
    customer = make_customer()

    rejected_request = submit_quote_request(
        actor=customer.user,
        customer=customer,
        product=product,
    )
    PriceQuoteRequest.objects.filter(pk=rejected_request.pk).update(
        status=QuoteRequestStatus.REVIEWING
    )
    services.reject_quote_request(
        rejected_request.id,
        actor=reviewer,
        reason="synthetic reviewing rejection",
        idempotency_key="phase5-audit-reject-key",
        request_id_text="req-phase5-audit-reject",
    )
    reject_row = AuditLog.objects.get(
        action="pricing.quote_request.rejected",
        entity_id=str(rejected_request.id),
    )
    assert reject_row.before_state == {"status": QuoteRequestStatus.REVIEWING}
    assert reject_row.after_state["status"] == QuoteRequestStatus.REJECTED

    issued_request = submit_quote_request(
        actor=customer.user,
        customer=customer,
        product=product,
    )
    PriceQuoteRequest.objects.filter(pk=issued_request.pk).update(
        status=QuoteRequestStatus.REVIEWING
    )
    quote = services.issue_quote_from_request(
        issued_request.id,
        actor=reviewer,
        quantity=1,
        idempotency_key="phase5-audit-issue-key",
        request_id_text="req-phase5-audit-issue",
        decision_reason="synthetic reviewing issue",
    )
    assert quote.grand_total_toman == 1000
    issued_request.refresh_from_db()
    assert issued_request.status == QuoteRequestStatus.ISSUED
    assert issued_request.resulting_quote_id == quote.id
    issue_row = AuditLog.objects.get(
        action="pricing.quote_request.issued",
        entity_id=str(issued_request.id),
    )
    assert issue_row.before_state == {"status": QuoteRequestStatus.REVIEWING}
    assert issue_row.after_state["status"] == QuoteRequestStatus.ISSUED
    assert issue_row.after_state["quote_id"] == str(quote.id)
