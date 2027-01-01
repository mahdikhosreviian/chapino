import json

import pytest
from django.test import RequestFactory
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.test import APIRequestFactory

from apps.common.api.exceptions import api_exception_handler
from config.views import (
    api_bad_request,
    api_forbidden,
    api_not_found,
    api_server_error,
)


def _request():
    request = APIRequestFactory().get("/api/v1/example/")
    request.request_id = "request-xyz"
    return request


def test_not_found_error_is_structured():
    response = api_exception_handler(NotFound("missing"), {"request": _request()})

    assert response.status_code == 404
    assert response.data["error"]["code"] == "not_found"
    assert response.data["error"]["message"] == "missing"
    assert response.data["error"]["request_id"] == "request-xyz"


def test_validation_error_is_structured():
    response = api_exception_handler(
        ValidationError({"field": ["invalid"]}), {"request": _request()}
    )

    assert response.status_code == 400
    assert response.data["error"]["code"] == "invalid"
    assert response.data["error"]["message"] == "invalid"
    assert response.data["error"]["details"] == {"field": ["invalid"]}


@pytest.mark.parametrize(
    ("handler", "status", "code", "message"),
    [
        (api_bad_request, 400, "bad_request", "Bad request."),
        (api_forbidden, 403, "permission_denied", "Permission denied."),
        (api_not_found, 404, "not_found", "Not found."),
        (api_server_error, 500, "server_error", "Internal server error."),
    ],
)
def test_django_error_handlers_return_api_envelope(
    handler, status, code, message
):
    request = RequestFactory().get("/api/v1/example/")
    request.request_id = "request-django"

    response = handler(request)
    translated_message = gettext(message)

    assert response.status_code == status
    assert response["X-Request-ID"] == "request-django"
    assert response["Content-Type"].startswith("application/json")
    assert json.loads(response.content) == {
        "error": {
            "code": code,
            "message": translated_message,
            "details": {"detail": translated_message},
            "request_id": "request-django",
        }
    }


def test_validation_error_without_text_uses_generic_message():
    response = api_exception_handler(ValidationError({}), {"request": _request()})

    assert response.data["error"]["message"] == str(gettext("Request failed."))


def test_error_without_request_omits_request_id():
    response = api_exception_handler(NotFound("missing"), {})

    assert "request_id" not in response.data["error"]


def test_django_error_handlers_keep_non_api_responses_html():
    request = RequestFactory().get("/admin/missing/")

    response = api_not_found(request, Exception("missing"))

    assert response.status_code == 404
    assert not response["Content-Type"].startswith("application/json")


def test_non_api_bad_request_keeps_html():
    response = api_bad_request(RequestFactory().get("/admin/missing/"), Exception())

    assert response.status_code == 400
    assert not response["Content-Type"].startswith("application/json")


def test_non_api_forbidden_keeps_html():
    response = api_forbidden(RequestFactory().get("/admin/missing/"), Exception())

    assert response.status_code == 403
    assert not response["Content-Type"].startswith("application/json")


def test_non_api_server_error_keeps_html():
    response = api_server_error(RequestFactory().get("/admin/missing/"))

    assert response.status_code == 500
    assert not response["Content-Type"].startswith("application/json")


def test_unknown_api_path_returns_structured_json_404(api_client):
    response = api_client.get("/api/v1/unknown-endpoint/")

    assert response.status_code == 404
    body = response.json()["error"]
    assert body["code"] == "not_found"
    assert body["message"] == gettext("Not found.")
    assert body["request_id"] == response["X-Request-ID"]


def test_api_error_message_uses_request_language(api_client):
    response = api_client.get(
        "/api/v1/unknown-endpoint/", HTTP_ACCEPT_LANGUAGE="en"
    )

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Not found."


def test_disallowed_host_returns_structured_json_400(api_client):
    response = api_client.get(
        "/api/v1/health/live/", HTTP_HOST="evil.example"
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"
    assert response["X-Request-ID"] == response.json()["error"]["request_id"]
