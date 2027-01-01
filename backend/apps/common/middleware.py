import logging
import re
import time
import uuid

from .context import reset_request_id, set_request_id

request_logger = logging.getLogger("chapino.requests")

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestIDMiddleware:
    """Accept or generate a safe request ID and expose it to logs/responses."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        if _REQUEST_ID_PATTERN.fullmatch(incoming):
            request_id = incoming
        else:
            request_id = str(uuid.uuid4())

        request.request_id = request_id
        token = set_request_id(request_id)

        try:
            response = self.get_response(request)
            response[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            reset_request_id(token)


class RequestLoggingMiddleware:
    """Log request completion/failure without logging bodies or query strings."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.perf_counter()
        try:
            response = self.get_response(request)
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            request_logger.exception(
                "request.failed",
                extra={
                    "event": "request.failed",
                    "http_method": request.method,
                    "path": request.path,
                    "duration_ms": duration_ms,
                },
            )
            raise

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        log = (
            request_logger.error
            if response.status_code >= 500
            else request_logger.info
        )
        log(
            "request.completed",
            extra={
                "event": "request.completed",
                "http_method": request.method,
                "path": request.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response
