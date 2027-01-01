from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.pricing.errors import InvalidPricingInput, QuoteIntegrityError
from apps.pricing.locking import (
    acquire_transaction_lock,
    advisory_lock_key,
    database_now,
    publish_scope_for_rule,
    quote_scope_for_quote,
    tier_scope_for_component,
)
from apps.pricing.snapshots import (
    canonical_json,
    hash_payload,
    to_jsonable,
    verify_hash,
)

pytestmark = pytest.mark.django_db


def test_to_jsonable_converts_supported_types_deterministically():
    uuid_value = uuid4()
    naive = datetime(2026, 1, 2, 3, 4, 5)
    aware = timezone.make_aware(naive, dt_timezone.utc)

    assert to_jsonable(None) is None
    assert to_jsonable(True) is True
    assert to_jsonable(7) == 7
    assert to_jsonable("text") == "text"
    assert to_jsonable(Decimal("001.500")) == "1.5"
    assert to_jsonable(Decimal("0.000")) == "0"
    assert to_jsonable(uuid_value) == str(uuid_value)
    assert to_jsonable(naive) == aware.isoformat()
    assert to_jsonable(aware) == aware.isoformat()
    assert to_jsonable(date(2026, 1, 2)) == "2026-01-02"
    assert to_jsonable([Decimal("1.5"), uuid_value]) == [
        "1.5",
        str(uuid_value),
    ]
    assert to_jsonable((Decimal("2.5"),)) == ["2.5"]
    assert to_jsonable({"b": Decimal("2.0"), "a": [1, 2]}) == {
        "a": [1, 2],
        "b": "2",
    }


def test_to_jsonable_rejects_floats_non_string_keys_and_arbitrary_objects():
    with pytest.raises(InvalidPricingInput):
        to_jsonable(1.5)
    with pytest.raises(InvalidPricingInput):
        to_jsonable({1: "value"})
    with pytest.raises(InvalidPricingInput):
        to_jsonable(object())
    with pytest.raises(InvalidPricingInput):
        to_jsonable(Decimal("NaN"))


def test_canonical_json_and_hash_are_stable_and_ascii_safe():
    payload = {"z": Decimal("1.50"), "a": "caf\u00e9"}
    canonical = canonical_json(payload)
    assert canonical == '{"a":"caf\\u00e9","z":"1.5"}'
    assert canonical_json({"a": 1, "b": 2}) == '{"a":1,"b":2}'
    first = hash_payload(payload)
    second = hash_payload({"a": "caf\u00e9", "z": Decimal("1.5")})
    assert first == second
    assert len(first) == 64
    int(first, 16)


def test_verify_hash_accepts_matching_hashes_and_rejects_bad_values():
    payload = {"amount": Decimal("10")}
    verify_hash(payload, hash_payload(payload))
    with pytest.raises(QuoteIntegrityError):
        verify_hash(payload, "short")
    with pytest.raises(QuoteIntegrityError):
        verify_hash(payload, "0" * 64)
    with pytest.raises(QuoteIntegrityError):
        verify_hash(payload, None)


def test_advisory_lock_keys_and_scopes_are_stable_and_validated():
    assert advisory_lock_key("scope") == advisory_lock_key("scope")
    assert isinstance(advisory_lock_key("scope"), int)
    with pytest.raises(ValueError):
        advisory_lock_key("")
    with pytest.raises(ValueError):
        advisory_lock_key(None)

    assert tier_scope_for_component(1) == "pricing:tier:1"
    assert quote_scope_for_quote(2) == "pricing:quote:2"

    class Rule:
        product_id = 10
        service_code_id = None
        customer_group_id = None

    assert publish_scope_for_rule(Rule()) == (
        "pricing:publish:product:10:group:general"
    )

    class GroupRule:
        product_id = None
        service_code_id = 20
        customer_group_id = 30

    assert publish_scope_for_rule(GroupRule()) == (
        "pricing:publish:service:20:group:30"
    )

    class EmptyRule:
        product_id = None
        service_code_id = None
        customer_group_id = None

    with pytest.raises(ValueError):
        publish_scope_for_rule(EmptyRule())


def test_database_now_and_transaction_lock_work_inside_atomic():
    from django.db import transaction

    before = timezone.now() - timedelta(minutes=1)
    with transaction.atomic():
        acquire_transaction_lock("pricing:test:lock")
        now = database_now()
    assert before < now < timezone.now() + timedelta(minutes=1)
    assert now.tzinfo is not None
