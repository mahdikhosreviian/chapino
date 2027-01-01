"""Sprint 6 Inventory, Machines and Production API rate-limit tests.

Uses the real ScopedRateThrottle / MethodScopedRateThrottle with lowered rates
to prove structured 429 responses, per-user buckets and scope isolation across
all twelve Sprint 6 scopes.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.core.cache import cache
from rest_framework.throttling import ScopedRateThrottle

from tests.sprint6_helpers import (
    all_inventory_staff,
    all_machine_staff,
    all_production_staff,
    api_client_for,
    key,
)

pytestmark = pytest.mark.django_db

INVENTORY = "/api/v1/inventory/admin/"
MACHINES = "/api/v1/machines/admin/"
PRODUCTION = "/api/v1/production/admin/"

SCOPES = (
    "inventory_read",
    "inventory_mutation",
    "inventory_adjustment",
    "inventory_reservation",
    "machines_read",
    "machines_mutation",
    "machines_downtime",
    "production_read",
    "production_mutation",
    "production_execution",
    "production_quality",
    "production_cost",
)


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


def _rates(settings, **overrides):
    rates = dict(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"])
    rates.update(overrides)
    return rates


def _tight_rates(settings):
    return _rates(settings, **{scope: "1/min" for scope in SCOPES})


def _assert_throttled(response):
    assert response.status_code == 429, response.content
    body = response.json()
    assert body["error"]["code"] == "throttled"
    assert response.has_header("Retry-After")
    assert int(response["Retry-After"]) > 0
    text = response.content.decode()
    for forbidden in (
        "storage_key",
        "token_hash",
        "Traceback",
        "psycopg",
        "duplicate key",
    ):
        assert forbidden not in text, forbidden


def _assert_allowed(response):
    assert response.status_code != 429, response.content
    assert response.status_code in (200, 201, 400, 404), response.content


def test_sprint6_throttle_scopes_are_configured(settings):
    rates = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    for scope in SCOPES:
        assert scope in rates, scope
        assert rates[scope].endswith("/min")


def test_inventory_read_and_mutation_scopes(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    actor = all_inventory_staff()
    other = all_inventory_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # inventory_read is shared across inventory read endpoints for one user.
    assert client.get(f"{INVENTORY}materials/").status_code == 200
    _assert_throttled(client.get(f"{INVENTORY}balances/"))
    # Another user keeps an independent read bucket.
    assert other_client.get(f"{INVENTORY}materials/").status_code == 200

    # inventory_read does not block inventory_mutation for the same user.
    first = client.post(
        f"{INVENTORY}material-categories/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-cat"),
    )
    _assert_allowed(first)
    assert first.status_code == 400

    # inventory_mutation is shared across setup, receipt and transfer writes.
    _assert_throttled(
        client.post(
            f"{INVENTORY}movements/receipt/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-receipt"),
        )
    )
    _assert_throttled(
        client.post(
            f"{INVENTORY}movements/transfer/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-transfer"),
        )
    )
    # Another user has an independent mutation bucket.
    other_first = other_client.post(
        f"{INVENTORY}material-categories/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-cat"),
    )
    assert other_first.status_code == 400


def test_inventory_adjustment_and_reservation_scopes(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    actor = all_inventory_staff()
    other = all_inventory_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # Adjustments and stock counts share inventory_adjustment.
    first_adjustment = client.post(
        f"{INVENTORY}adjustments/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-adj"),
    )
    assert first_adjustment.status_code == 400
    _assert_throttled(
        client.post(
            f"{INVENTORY}stock-counts/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-count"),
        )
    )
    _assert_throttled(
        client.post(
            f"{INVENTORY}stock-counts/{uuid4()}/confirm/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-confirm"),
        )
    )
    assert (
        other_client.post(
            f"{INVENTORY}adjustments/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-adj"),
        ).status_code
        == 400
    )
    # Read scope remains independently available.
    assert client.get(f"{INVENTORY}adjustments/").status_code == 200

    # Fresh user for inventory_reservation.
    cache.clear()
    reserver = all_inventory_staff()
    other_reserver = all_inventory_staff()
    reserver_client = api_client_for(reserver)
    other_reserver_client = api_client_for(other_reserver)
    first_reservation = reserver_client.post(
        f"{INVENTORY}reservations/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-res"),
    )
    assert first_reservation.status_code == 400
    _assert_throttled(
        reserver_client.post(
            f"{INVENTORY}reservations/{uuid4()}/release/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-release"),
        )
    )
    assert (
        other_reserver_client.post(
            f"{INVENTORY}reservations/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-res"),
        ).status_code
        == 400
    )
    assert reserver_client.get(f"{INVENTORY}reservations/").status_code == 200


def test_machines_read_mutation_and_downtime_scopes(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    actor = all_machine_staff()
    other = all_machine_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # machines_read is shared across read endpoints.
    assert client.get(f"{MACHINES}machines/").status_code == 200
    _assert_throttled(client.get(f"{MACHINES}downtimes/"))
    assert other_client.get(f"{MACHINES}machines/").status_code == 200

    # machines_mutation is independent from read.
    mutation = client.post(
        f"{MACHINES}machines/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-machine"),
    )
    assert mutation.status_code == 400
    _assert_throttled(
        client.patch(
            f"{MACHINES}machines/{uuid4()}/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-machine-patch"),
        )
    )
    _assert_throttled(
        client.post(
            f"{MACHINES}capabilities/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-capability"),
        )
    )
    assert (
        other_client.post(
            f"{MACHINES}machines/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-machine"),
        ).status_code
        == 400
    )

    # machines_downtime has its own bucket for the same user.
    first_downtime = client.post(
        f"{MACHINES}downtimes/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-downtime"),
    )
    assert first_downtime.status_code == 400
    _assert_throttled(
        client.post(
            f"{MACHINES}downtimes/{uuid4()}/end/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-downtime-end"),
        )
    )
    assert (
        other_client.post(
            f"{MACHINES}downtimes/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-downtime"),
        ).status_code
        == 400
    )


def test_production_read_and_mutation_scopes(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    actor = all_production_staff()
    other = all_production_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # production_read is shared across read endpoints.
    assert client.get(f"{PRODUCTION}jobs/").status_code == 200
    _assert_throttled(client.get(f"{PRODUCTION}stage-templates/"))
    assert other_client.get(f"{PRODUCTION}jobs/").status_code == 200

    # production_mutation is independent from read.
    first_template = client.post(
        f"{PRODUCTION}stage-templates/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-template"),
    )
    assert first_template.status_code == 400
    _assert_throttled(
        client.patch(
            f"{PRODUCTION}stage-templates/{uuid4()}/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-template-patch"),
        )
    )
    _assert_throttled(
        client.post(
            f"{PRODUCTION}jobs/{uuid4()}/issues/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-issue"),
        )
    )
    assert (
        other_client.post(
            f"{PRODUCTION}stage-templates/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-template"),
        ).status_code
        == 400
    )


def test_production_execution_quality_and_cost_scopes(settings, monkeypatch):
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", _tight_rates(settings))
    cache.clear()
    actor = all_production_staff()
    other = all_production_staff()
    client = api_client_for(actor)
    other_client = api_client_for(other)

    # production_execution is shared across job and stage transitions.
    first_start = client.post(
        f"{PRODUCTION}jobs/{uuid4()}/start/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-start"),
    )
    _assert_allowed(first_start)
    _assert_throttled(
        client.post(
            f"{PRODUCTION}stages/{uuid4()}/start/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-stage-start"),
        )
    )
    _assert_throttled(
        client.post(
            f"{PRODUCTION}jobs/{uuid4()}/complete/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-complete"),
        )
    )
    other_start = other_client.post(
        f"{PRODUCTION}jobs/{uuid4()}/start/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-start"),
    )
    _assert_allowed(other_start)
    # Read scope still works for the exhausted user.
    assert client.get(f"{PRODUCTION}jobs/").status_code == 200

    # production_quality has its own bucket and shares create/decide.
    first_quality = client.post(
        f"{PRODUCTION}jobs/{uuid4()}/quality-checks/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-quality"),
    )
    assert first_quality.status_code in (400, 404)
    _assert_throttled(
        client.post(
            f"{PRODUCTION}quality-checks/{uuid4()}/decide/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-decide"),
        )
    )
    other_quality = other_client.post(
        f"{PRODUCTION}jobs/{uuid4()}/quality-checks/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-quality"),
    )
    _assert_allowed(other_quality)

    # production_cost has its own bucket.
    first_cost = client.post(
        f"{PRODUCTION}jobs/{uuid4()}/actual-cost/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-cost"),
    )
    assert first_cost.status_code in (400, 404)
    _assert_throttled(
        client.post(
            f"{PRODUCTION}jobs/{uuid4()}/actual-cost/",
            {},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key("rl-cost"),
        )
    )
    other_cost = other_client.post(
        f"{PRODUCTION}jobs/{uuid4()}/actual-cost/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("rl-cost"),
    )
    _assert_allowed(other_cost)
