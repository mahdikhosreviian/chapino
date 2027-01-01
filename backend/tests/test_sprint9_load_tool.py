"""Sprint 9 safe read-only load-test tool tests."""

from __future__ import annotations

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest

from tests.sprint9_helpers import load_script

load_test = load_script("load_test")


class _StubServer:
    def __init__(self, responses=None):
        self.responses = dict(responses or {})
        self.requests = []
        self._lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                parsed = urlsplit(self.path)
                with outer._lock:
                    outer.requests.append(
                        {
                            "method": "GET",
                            "path": parsed.path,
                            "authorization": self.headers.get("Authorization"),
                        }
                    )
                status, headers, body = outer.responses.get(
                    parsed.path, (200, {}, b'{"status":"ok"}')
                )
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):  # noqa: D401
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True
        )

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address
        return f"http://{host}:{port}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def _closed_loopback_url() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}"


def test_base_url_guard_allows_loopback_and_explicit_https_hosts():
    assert load_test.validate_base_url("http://127.0.0.1:8000") == (
        "http://127.0.0.1:8000"
    )
    assert load_test.validate_base_url("http://[::1]:8000/") == (
        "http://[::1]:8000"
    )
    assert load_test.validate_base_url("http://localhost:8123") == (
        "http://localhost:8123"
    )
    assert load_test.validate_base_url(
        "https://staging.chapino.example", ["Staging.Chapino.Example"]
    ) == "https://staging.chapino.example"


@pytest.mark.parametrize(
    "url,allowed",
    [
        ("https://staging.chapino.example", []),
        ("http://staging.chapino.example", ["staging.chapino.example"]),
        ("http://0.0.0.0:8000", []),
        ("http://127.0.0.1.:8000", []),
        ("http://user:pass@127.0.0.1:8000", []),
        ("http://127.0.0.1:8000/path/prefix", []),
        ("http://127.0.0.1:8000/?x=1", []),
        ("http://127.0.0.1:8000/#frag", []),
        ("ftp://127.0.0.1:8000", []),
        ("http://127.0.0.1:99999", []),
    ],
)
def test_base_url_guard_rejects_unsafe_targets(url, allowed):
    with pytest.raises(load_test.SafetyError):
        load_test.validate_base_url(url, allowed)


@pytest.mark.parametrize(
    "host",
    [
        "*.chapino.example",
        ".chapino.example",
        "https://staging.chapino.example",
        "staging.chapino.example:443",
        "staging.chapino.example/path",
        "staging chapino.example",
    ],
)
def test_allow_host_guard_requires_exact_hostname(host):
    with pytest.raises(load_test.SafetyError):
        load_test.validate_base_url("https://staging.chapino.example", [host])


def test_path_allowlist_blocks_mutations_and_requires_token_for_protected():
    assert load_test.validate_paths(
        ["/api/v1/health/live/", "/api/v1/health/live/"]
    ) == ("/api/v1/health/live/",)
    with pytest.raises(load_test.SafetyError):
        load_test.validate_paths(["/api/v1/auth/logout/"])
    with pytest.raises(load_test.SafetyError):
        load_test.validate_paths(["/api/v1/nope/"])
    with pytest.raises(load_test.SafetyError):
        load_test.validate_paths(["/api/v1/customers/me/"])
    assert load_test.validate_paths(
        ["/api/v1/customers/me/"], "token-value"
    ) == ("/api/v1/customers/me/",)
    with pytest.raises(load_test.SafetyError):
        load_test.validate_paths([])
    with pytest.raises(load_test.SafetyError):
        load_test.validate_token("token\r\nX-Injected: yes")


def test_path_allowlist_has_hard_maximum():
    paths = sorted(load_test.ALLOWED_PATHS)[: load_test.MAX_PATHS + 1]
    assert len(paths) == load_test.MAX_PATHS + 1
    with pytest.raises(load_test.SafetyError):
        load_test.validate_paths(paths, "token-value")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"requests": 0, "concurrency": 1, "timeout": 1.0, "max_error_rate": 0.0},
        {"requests": 501, "concurrency": 1, "timeout": 1.0, "max_error_rate": 0.0},
        {"requests": 2, "concurrency": 0, "timeout": 1.0, "max_error_rate": 0.0},
        {"requests": 2, "concurrency": 21, "timeout": 1.0, "max_error_rate": 0.0},
        {"requests": 1, "concurrency": 2, "timeout": 1.0, "max_error_rate": 0.0},
        {"requests": 1, "concurrency": 1, "timeout": 0.0, "max_error_rate": 0.0},
        {"requests": 1, "concurrency": 1, "timeout": 31.0, "max_error_rate": 0.0},
        {"requests": 1, "concurrency": 1, "timeout": float("nan"), "max_error_rate": 0.0},
        {"requests": 1, "concurrency": 1, "timeout": 1.0, "max_error_rate": -0.1},
        {"requests": 1, "concurrency": 1, "timeout": 1.0, "max_error_rate": 1.1},
    ],
)
def test_limits_are_hard_bounded(kwargs):
    with pytest.raises(load_test.SafetyError):
        load_test.validate_limits(**kwargs)


def test_limits_accept_documented_boundaries():
    load_test.validate_limits(
        requests=1, concurrency=1, timeout=30.0, max_error_rate=1.0
    )
    load_test.validate_limits(
        requests=500, concurrency=20, timeout=1.0, max_error_rate=0.0
    )


def test_cli_rejects_unsafe_requests_without_network(capsys):
    assert load_test.main(["--paths", "/api/v1/auth/logout/"]) == 2
    assert "allow-list" in capsys.readouterr().err
    assert load_test.main(
        ["--paths", "/api/v1/customers/me/"]
    ) == 2
    assert "CHAPINO_LOAD_AUTH_TOKEN" in capsys.readouterr().err
    assert (
        load_test.main(["--base-url", "http://staging.chapino.example"]) == 2
    )
    assert "Non-loopback" in capsys.readouterr().err
    assert load_test.main(["--requests", "501"]) == 2
    assert "between" in capsys.readouterr().err
    assert capsys.readouterr().out == ""


def test_execute_load_runs_only_bounded_get_requests():
    with _StubServer() as server:
        summary = load_test.execute_load(
            base_url=server.base_url,
            paths=("/api/v1/health/live/", "/api/v1/health/ready/"),
            requests=7,
            concurrency=2,
            timeout=2.0,
        )

    assert summary["passed"] is True
    assert summary["requests"] == 7
    assert summary["status_counts"] == {"200": 7}
    assert summary["error_count"] == 0
    assert summary["error_rate"] == 0.0
    assert summary["authenticated"] is False
    assert summary["requests_per_second"] > 0
    assert set(summary["latency_ms"]) == {"min", "mean", "median", "p95", "max"}
    assert summary["latency_ms"]["min"] <= summary["latency_ms"]["median"]
    assert summary["latency_ms"]["median"] <= summary["latency_ms"]["max"]
    assert len(server.requests) == 7
    assert {row["method"] for row in server.requests} == {"GET"}
    assert {row["path"] for row in server.requests} == {
        "/api/v1/health/live/",
        "/api/v1/health/ready/",
    }
    assert all(row["authorization"] is None for row in server.requests)


def test_token_is_sent_from_env_and_never_printed(capsys):
    token = "synthetic-load-token-value-never-print"
    expected_auth = f"Bearer {token}"

    class _AuthHandler(BaseHTTPRequestHandler):
        requests = []

        def do_GET(self):  # noqa: N802
            type(self).requests.append(self.headers.get("Authorization"))
            status = 200 if self.headers.get("Authorization") == expected_auth else 401
            body = b'{"ok":true}'
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _AuthHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    try:
        exit_code = load_test.main(
            [
                "--base-url",
                f"http://{host}:{port}",
                "--paths",
                "/api/v1/customers/me/",
                "--requests",
                "3",
                "--concurrency",
                "1",
            ],
            env={load_test.AUTH_TOKEN_ENV: token},
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.err == ""
    assert token not in captured.out
    summary = json.loads(captured.out)
    assert summary["authenticated"] is True
    assert summary["status_counts"] == {"200": 3}
    assert _AuthHandler.requests == [expected_auth] * 3


def test_redirects_are_not_followed_and_non_2xx_fails_default():
    with _StubServer(
        {
            "/api/v1/": (
                302,
                {"Location": "/api/v1/health/live/"},
                b"",
            )
        }
    ) as server:
        summary = load_test.execute_load(
            base_url=server.base_url,
            paths=("/api/v1/",),
            requests=1,
            concurrency=1,
            timeout=2.0,
        )
        assert len(server.requests) == 1
        assert server.requests[0]["path"] == "/api/v1/"

    assert summary["passed"] is False
    assert summary["error_count"] == 1
    assert summary["status_counts"] == {"302": 1}
    assert summary["errors_by_type"] == {"HTTP302": 1}


def test_http_errors_and_allowed_error_rate():
    with _StubServer(
        {"/api/v1/health/live/": (503, {}, b'{"status":"unavailable"}')}
    ) as server:
        failed = load_test.execute_load(
            base_url=server.base_url,
            paths=("/api/v1/health/live/",),
            requests=2,
            concurrency=1,
            timeout=2.0,
        )
        tolerated = load_test.execute_load(
            base_url=server.base_url,
            paths=("/api/v1/health/live/",),
            requests=2,
            concurrency=1,
            timeout=2.0,
            max_error_rate=1.0,
        )

    assert failed["passed"] is False
    assert failed["status_counts"] == {"503": 2}
    assert failed["errors_by_type"] == {"HTTP503": 2}
    assert tolerated["passed"] is True
    assert tolerated["error_rate"] == 1.0


def test_connection_failure_is_reported_without_traceback(capsys):
    target = _closed_loopback_url()
    summary = load_test.execute_load(
        base_url=target,
        paths=("/api/v1/health/live/",),
        requests=1,
        concurrency=1,
        timeout=0.5,
    )
    assert summary["passed"] is False
    assert summary["error_count"] == 1
    assert summary["status_counts"] == {}
    assert summary["errors_by_type"]
    assert all("token" not in key.lower() for key in summary["errors_by_type"])

    exit_code = load_test.main(
        [
            "--base-url",
            target,
            "--requests",
            "1",
            "--concurrency",
            "1",
            "--timeout",
            "0.5",
        ]
    )
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "Traceback" not in captured.out + captured.err


def test_delayed_response_respects_timeout():
    class _SlowHandler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            time.sleep(0.35)
            body = b'{"ok":true}'
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                return

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _SlowHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    try:
        summary = load_test.execute_load(
            base_url=f"http://{host}:{port}",
            paths=("/api/v1/health/live/",),
            requests=1,
            concurrency=1,
            timeout=0.05,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert summary["passed"] is False
    assert summary["error_count"] == 1
    assert summary["errors_by_type"]
