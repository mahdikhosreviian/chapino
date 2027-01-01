#!/usr/bin/env python3
"""Bounded, read-only HTTP load smoke for Chapino.

Safety properties:
- GET only against a fixed allow-list of read-only API paths.
- Loopback targets only by default. Non-loopback targets must be named
  explicitly with ``--allow-host`` and must use HTTPS.
- No redirects are followed. No request body is sent. Response bodies are not
  printed or stored.
- Optional bearer token is read only from ``CHAPINO_LOAD_AUTH_TOKEN`` and is
  never included in arguments, logs, or the JSON summary.
- Hard limits on request count, concurrency, path count and timeout.

This is a bounded integration/load smoke, not a capacity benchmark. Production
load testing requires an explicit owner decision and a production-like staging
environment.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import ipaddress
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from typing import Mapping, Sequence

TOOL_NAME = "chapino-load-test"
AUTH_TOKEN_ENV = "CHAPINO_LOAD_AUTH_TOKEN"

DEFAULT_REQUESTS = 20
MIN_REQUESTS = 1
MAX_REQUESTS = 500
DEFAULT_CONCURRENCY = 2
MIN_CONCURRENCY = 1
MAX_CONCURRENCY = 20
DEFAULT_TIMEOUT_SECONDS = 5.0
MAX_TIMEOUT_SECONDS = 30.0
MAX_PATHS = 8

LOOPBACK_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1"})

PUBLIC_PATHS = frozenset(
    {
        "/api/v1/",
        "/api/v1/health/live/",
        "/api/v1/health/ready/",
    }
)
AUTHENTICATED_PATHS = frozenset(
    {
        "/api/v1/users/me/",
        "/api/v1/customers/me/",
        "/api/v1/notifications/",
        "/api/v1/notifications/unread-count/",
        "/api/v1/support/tickets/",
        "/api/v1/reports/customer/orders/",
        "/api/v1/reports/admin/",
        "/api/v1/admin/audit-logs/",
    }
)
ALLOWED_PATHS = PUBLIC_PATHS | AUTHENTICATED_PATHS
DEFAULT_PATHS = (
    "/api/v1/health/live/",
    "/api/v1/health/ready/",
)


class SafetyError(ValueError):
    """Raised when a requested load run would violate script safeguards."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _is_loopback_host(host: str) -> bool:
    if host in LOOPBACK_HOSTNAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def normalize_allow_hosts(allow_hosts: Sequence[str]) -> tuple[str, ...]:
    normalized: list[str] = []
    for raw in allow_hosts:
        host = raw.strip().lower()
        if (
            not host
            or "*" in host
            or "/" in host
            or ":" in host
            or "://" in host
            or any(ch.isspace() for ch in host)
        ):
            raise SafetyError(
                "--allow-host must be an explicit exact hostname without a "
                "scheme, port, wildcard or path."
            )
        if host not in normalized:
            normalized.append(host)
    return tuple(normalized)


def validate_base_url(base_url: str, allow_hosts: Sequence[str] = ()) -> str:
    raw = (base_url or "").strip()
    if not raw:
        raise SafetyError("--base-url is required.")
    try:
        parts = urllib.parse.urlsplit(raw)
        port = parts.port
    except ValueError as exc:
        raise SafetyError("--base-url is not a valid URL.") from exc
    if parts.scheme not in {"http", "https"}:
        raise SafetyError("--base-url must use http (loopback only) or https.")
    if parts.username is not None or parts.password is not None:
        raise SafetyError("--base-url must not contain credentials.")
    if parts.query or parts.fragment:
        raise SafetyError("--base-url must not contain a query string or fragment.")
    if parts.path not in {"", "/"}:
        raise SafetyError("--base-url must not include a path prefix.")
    if not parts.hostname:
        raise SafetyError("--base-url must include a hostname.")
    if parts.hostname.endswith("."):
        raise SafetyError("--base-url hostname must not end with a dot.")
    if port is not None and not 1 <= port <= 65535:
        raise SafetyError("--base-url port is out of range.")
    host = parts.hostname.lower()
    if _is_loopback_host(host):
        return raw.rstrip("/") if parts.path != "/" else raw.rstrip("/")
    allowed = normalize_allow_hosts(allow_hosts)
    if parts.scheme != "https":
        raise SafetyError(
            "Non-loopback load targets must use HTTPS and be explicitly "
            "allowlisted with --allow-host."
        )
    if host not in allowed:
        raise SafetyError(
            "Target host is not loopback and is not explicitly allowlisted "
            "with --allow-host."
        )
    return raw.rstrip("/")


def validate_paths(
    paths: Sequence[str], token: str = ""
) -> tuple[str, ...]:
    cleaned: list[str] = []
    for raw in paths:
        path = (raw or "").strip()
        if not path:
            continue
        if path not in ALLOWED_PATHS:
            raise SafetyError(
                "Path is not in the fixed read-only load-test allow-list."
            )
        if path not in cleaned:
            cleaned.append(path)
    if not cleaned:
        raise SafetyError("At least one allowlisted read-only path is required.")
    if len(cleaned) > MAX_PATHS:
        raise SafetyError(f"At most {MAX_PATHS} paths may be load-tested per run.")
    if any(path in AUTHENTICATED_PATHS for path in cleaned) and not token:
        raise SafetyError(
            f"Authenticated paths require {AUTH_TOKEN_ENV} in the environment."
        )
    return tuple(cleaned)


def validate_token(token: str) -> str:
    value = (token or "").strip()
    if not value:
        return ""
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise SafetyError(
            f"{AUTH_TOKEN_ENV} contains invalid control characters."
        )
    return value


def validate_limits(
    *,
    requests: int,
    concurrency: int,
    timeout: float,
    max_error_rate: float,
) -> None:
    if not MIN_REQUESTS <= requests <= MAX_REQUESTS:
        raise SafetyError(
            f"--requests must be between {MIN_REQUESTS} and {MAX_REQUESTS}."
        )
    if not MIN_CONCURRENCY <= concurrency <= MAX_CONCURRENCY:
        raise SafetyError(
            f"--concurrency must be between {MIN_CONCURRENCY} and "
            f"{MAX_CONCURRENCY}."
        )
    if concurrency > requests:
        raise SafetyError("--concurrency cannot exceed --requests.")
    if not math.isfinite(timeout) or not 0 < timeout <= MAX_TIMEOUT_SECONDS:
        raise SafetyError(
            f"--timeout must be greater than 0 and at most "
            f"{MAX_TIMEOUT_SECONDS:g} seconds."
        )
    if not math.isfinite(max_error_rate) or not 0 <= max_error_rate <= 1:
        raise SafetyError("--max-error-rate must be between 0 and 1.")


def _percentile(sorted_values: Sequence[float], fraction: float) -> float:
    if not sorted_values:
        return 0.0
    index = min(
        len(sorted_values) - 1,
        max(0, int(math.ceil(fraction * len(sorted_values))) - 1),
    )
    return sorted_values[index]


def _build_opener() -> urllib.request.OpenerDirector:
    # ProxyHandler({}) prevents environment proxies from receiving traffic or
    # bearer tokens; the target was explicitly validated above.
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirectHandler(),
    )


def execute_load(
    *,
    base_url: str,
    paths: Sequence[str],
    allow_hosts: Sequence[str] = (),
    token: str = "",
    requests: int = DEFAULT_REQUESTS,
    concurrency: int = DEFAULT_CONCURRENCY,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_error_rate: float = 0.0,
) -> dict:
    normalized_base = validate_base_url(base_url, allow_hosts)
    normalized_token = validate_token(token)
    normalized_paths = validate_paths(paths, normalized_token)
    validate_limits(
        requests=requests,
        concurrency=concurrency,
        timeout=timeout,
        max_error_rate=max_error_rate,
    )

    headers = {
        "Accept": "application/json",
        "User-Agent": f"chapino-load-smoke/1.0",
    }
    if normalized_token:
        headers["Authorization"] = f"Bearer {normalized_token}"

    def one_request(path: str) -> tuple[int | None, float, str | None]:
        url = f"{normalized_base}{path}"
        request = urllib.request.Request(url, method="GET", headers=headers)
        started = time.perf_counter()
        status_code: int | None = None
        error_type: str | None = None
        opener = _build_opener()
        try:
            with opener.open(request, timeout=timeout) as response:
                status_code = int(response.status)
                # Consume a small bounded amount so the connection can close
                # cleanly without printing or storing response content.
                response.read(1024)
        except urllib.error.HTTPError as exc:
            status_code = int(exc.code)
            error_type = f"HTTP{status_code}"
            exc.close()
        except Exception as exc:  # noqa: BLE001 - sanitized error class only
            error_type = type(exc).__name__
        elapsed = time.perf_counter() - started
        return status_code, elapsed, error_type

    started_at = time.perf_counter()
    results: list[tuple[int | None, float, str | None]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [
            pool.submit(one_request, normalized_paths[index % len(normalized_paths)])
            for index in range(requests)
        ]
        for future in futures:
            results.append(future.result())
    duration = max(time.perf_counter() - started_at, 1e-9)

    status_counts: Counter[str] = Counter()
    errors_by_type: Counter[str] = Counter()
    latencies_ms: list[float] = []
    error_count = 0
    for status_code, elapsed, error_type in results:
        latencies_ms.append(elapsed * 1000.0)
        if status_code is not None:
            status_counts[str(status_code)] += 1
        is_success = status_code is not None and 200 <= status_code < 300
        if not is_success:
            error_count += 1
            key = error_type or (f"HTTP{status_code}" if status_code else "error")
            errors_by_type[key] += 1
        elif error_type:
            errors_by_type[error_type] += 1

    latencies_ms.sort()
    error_rate = error_count / requests
    passed = error_rate <= max_error_rate
    return {
        "tool": TOOL_NAME,
        "base_url": normalized_base,
        "paths": list(normalized_paths),
        "authenticated": bool(normalized_token),
        "requests": requests,
        "concurrency": concurrency,
        "timeout_seconds": timeout,
        "max_error_rate": max_error_rate,
        "duration_seconds": round(duration, 4),
        "requests_per_second": round(requests / duration, 2),
        "status_counts": dict(sorted(status_counts.items())),
        "error_count": error_count,
        "error_rate": round(error_rate, 4),
        "errors_by_type": dict(sorted(errors_by_type.items())),
        "latency_ms": {
            "min": round(latencies_ms[0], 3),
            "mean": round(statistics.fmean(latencies_ms), 3),
            "median": round(statistics.median(latencies_ms), 3),
            "p95": round(_percentile(latencies_ms, 0.95), 3),
            "max": round(latencies_ms[-1], 3),
        },
        "passed": passed,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Bounded read-only GET load smoke for Chapino. Loopback by default; "
            "non-loopback HTTPS hosts require explicit --allow-host."
        )
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Target base URL (default: http://127.0.0.1:8000).",
    )
    parser.add_argument(
        "--paths",
        default=",".join(DEFAULT_PATHS),
        help=(
            "Comma-separated paths from the fixed read-only allow-list "
            "(default: health live and ready)."
        ),
    )
    parser.add_argument(
        "--allow-host",
        action="append",
        default=[],
        help="Explicit non-loopback staging hostname (repeatable; HTTPS only).",
    )
    parser.add_argument(
        "--requests",
        type=int,
        default=DEFAULT_REQUESTS,
        help=f"Total requests ({MIN_REQUESTS}-{MAX_REQUESTS}).",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=DEFAULT_CONCURRENCY,
        help=f"Concurrent workers ({MIN_CONCURRENCY}-{MAX_CONCURRENCY}).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"Per-request timeout seconds (max {MAX_TIMEOUT_SECONDS:g}).",
    )
    parser.add_argument(
        "--max-error-rate",
        type=float,
        default=0.0,
        help="Allowed non-2xx/error fraction before exit status 1 (default 0).",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    environment = os.environ if env is None else env
    token = environment.get(AUTH_TOKEN_ENV, "")
    paths = tuple(part for part in args.paths.split(",") if part.strip())
    try:
        summary = execute_load(
            base_url=args.base_url,
            paths=paths,
            allow_hosts=args.allow_host,
            token=token,
            requests=args.requests,
            concurrency=args.concurrency,
            timeout=args.timeout,
            max_error_rate=args.max_error_rate,
        )
    except SafetyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, sort_keys=True))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
