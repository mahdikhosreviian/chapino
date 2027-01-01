import pytest

pytestmark = pytest.mark.django_db


def test_api_root(api_client):
    response = api_client.get("/api/v1/")
    assert response.status_code == 200
    assert response.json() == {
        "name": "Chapino API",
        "version": "v1",
        "status": "ok",
    }


def test_live_is_ok(api_client):
    response = api_client.get("/api/v1/health/live/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_is_ok_with_database(api_client):
    response = api_client.get("/api/v1/health/ready/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_is_503_when_database_is_unavailable(api_client, monkeypatch):
    from django.db import OperationalError

    class BrokenConnection:
        def cursor(self):
            raise OperationalError("database unavailable")

    monkeypatch.setattr(
        "apps.common.api.health.connection", BrokenConnection()
    )

    response = api_client.get("/api/v1/health/ready/")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}


def test_ready_is_503_when_cache_check_enabled_and_cache_fails(
    api_client, monkeypatch, settings
):
    settings.HEALTH_CHECK_CACHE = True

    def broken_get(key, default=None):
        raise RuntimeError("cache unavailable")

    monkeypatch.setattr("apps.common.api.health.cache.get", broken_get)

    response = api_client.get("/api/v1/health/ready/")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}


def test_health_response_does_not_leak_infrastructure_details(api_client):
    response = api_client.get("/api/v1/health/ready/")
    body = response.content.decode().lower()
    assert "postgres" not in body
    assert "redis" not in body
    assert "password" not in body


def test_request_id_header_is_generated(api_client):
    response = api_client.get("/api/v1/health/live/")
    request_id = response["X-Request-ID"]
    assert len(request_id) == 36
    assert request_id.count("-") == 4


def test_client_request_id_is_echoed(api_client):
    response = api_client.get(
        "/api/v1/health/live/",
        HTTP_X_REQUEST_ID="client-request-123",
    )
    assert response["X-Request-ID"] == "client-request-123"


def test_invalid_request_id_is_replaced(api_client):
    response = api_client.get(
        "/api/v1/health/live/",
        HTTP_X_REQUEST_ID="bad id <script>",
    )
    request_id = response["X-Request-ID"]
    assert request_id != "bad id <script>"
    assert len(request_id) == 36
