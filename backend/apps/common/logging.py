import json
import logging
from datetime import datetime, timezone

from .context import get_request_id


class RequestIDFilter(logging.Filter):
    """Attach the current request ID to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        return True


class JsonFormatter(logging.Formatter):
    """Small dependency-free structured JSON formatter.

    Only explicitly allowed extra fields are emitted so that secrets or
    arbitrary request data cannot leak into logs accidentally.
    """

    EXTRA_FIELDS = (
        "event",
        "http_method",
        "path",
        "status_code",
        "duration_ms",
        "task_id",
        "task_name",
    )

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(
                record.created, tz=timezone.utc
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", get_request_id()),
        }

        for field in self.EXTRA_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False, default=str)
