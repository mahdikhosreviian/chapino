import json
import logging

import pytest
from django.test import RequestFactory

from apps.common.context import reset_request_id, set_request_id
from apps.common.logging import JsonFormatter, RequestIDFilter
from apps.common.middleware import RequestLoggingMiddleware


def test_json_formatter_includes_request_id_and_extra_fields():
    record = logging.LogRecord(
        name="chapino.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="hello",
        args=(),
        exc_info=None,
    )
    record.event = "test.event"
    record.status_code = 200

    token = set_request_id("request-abc")
    try:
        RequestIDFilter().filter(record)
        payload = json.loads(JsonFormatter().format(record))
    finally:
        reset_request_id(token)

    assert payload["level"] == "INFO"
    assert payload["logger"] == "chapino.test"
    assert payload["message"] == "hello"
    assert payload["request_id"] == "request-abc"
    assert payload["event"] == "test.event"
    assert payload["status_code"] == 200
    assert "timestamp" in payload


def test_formatter_does_not_emit_arbitrary_extra_attributes():
    record = logging.LogRecord(
        name="chapino.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=20,
        msg="hello",
        args=(),
        exc_info=None,
    )
    record.secret_token = "must-not-leak"

    payload = json.loads(JsonFormatter().format(record))

    assert "secret_token" not in payload


def test_request_logging_middleware_reraises_view_exceptions():
    def failing_view(request):
        raise RuntimeError("boom")

    middleware = RequestLoggingMiddleware(failing_view)
    request = RequestFactory().get("/api/v1/boom/")

    with pytest.raises(RuntimeError, match="boom"):
        middleware(request)
