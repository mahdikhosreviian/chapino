#!/usr/bin/env python3
"""PostgreSQL backup/restore verification drill for disposable databases.

This script intentionally refuses to operate on development/production-looking
databases. The source must be a test or ``chapino_drill_`` database and the
restore target must be a ``chapino_drill_`` database. The target is dropped and
recreated from the custom-format dump, compared with the source using row counts
and schema object counts, and removed again unless ``--keep-target`` is passed.

The dump is created inside a temporary directory and always removed afterwards.
Passwords are never accepted as CLI arguments; use libpq's normal environment
(``PGPASSWORD``) or a ``.pgpass`` file. No production or real user data should
be used in this drill.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Mapping, Sequence

TOOL_NAME = "chapino-backup-restore-drill"
PGBIN_ENV = "PG_BIN_DIR"
RESERVED_DATABASES = frozenset(
    {"postgres", "template0", "template1", "chapino", "chapino_dev"}
)
SOURCE_PREFIXES = ("test_", "chapino_drill_")
TARGET_PREFIX = "chapino_drill_"
DB_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,62}$")
DEFAULT_TOOL_TIMEOUT_SECONDS = 600

TABLE_INVENTORY_SQL = """
SELECT table_name || '|' ||
       (xpath('/row/cnt/text()',
              query_to_xml(
                format('SELECT count(*) AS cnt FROM %I.%I', table_schema, table_name),
                false, true, ''
              )))[1]::text
FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
ORDER BY table_name;
""".strip()

OBJECT_COUNTS_SQL = """
SELECT 'tables|' || count(*)
FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
UNION ALL
SELECT 'triggers|' || count(*)
FROM pg_trigger t
JOIN pg_class c ON c.oid = t.tgrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND NOT t.tgisinternal
UNION ALL
SELECT 'constraints|' || count(*)
FROM pg_constraint con
JOIN pg_namespace n ON n.oid = con.connamespace
WHERE n.nspname = 'public'
UNION ALL
SELECT 'sequences|' || count(*)
FROM information_schema.sequences
WHERE sequence_schema = 'public'
UNION ALL
SELECT 'functions|' || count(*)
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname = 'public'
ORDER BY 1;
""".strip()

MIGRATION_ROWS_SQL = """
SELECT app || '|' || name
FROM public.django_migrations
ORDER BY app, name;
""".strip()


class DrillError(RuntimeError):
    """Raised when a drill precondition, command or verification fails."""


class SafetyError(ValueError):
    """Raised when a requested database target violates drill safeguards."""


def validate_source_db(name: str) -> str:
    value = (name or "").strip()
    if not DB_NAME_RE.fullmatch(value):
        raise SafetyError(
            "Source database name must be lowercase letters, digits and "
            "underscores, 3-63 characters."
        )
    if value in RESERVED_DATABASES:
        raise SafetyError("Refusing to use a development/default database as source.")
    if not (
        value.startswith("test_") and len(value) > len("test_")
        or value.startswith("chapino_drill_")
        and len(value) > len("chapino_drill_")
    ):
        raise SafetyError(
            "Source database must start with test_ or chapino_drill_ and "
            "include a suffix."
        )
    return value


def validate_target_db(name: str) -> str:
    value = (name or "").strip()
    if not DB_NAME_RE.fullmatch(value):
        raise SafetyError(
            "Target database name must be lowercase letters, digits and "
            "underscores, 3-63 characters."
        )
    if value in RESERVED_DATABASES:
        raise SafetyError("Refusing to use a development/default database as target.")
    if not (
        value.startswith(TARGET_PREFIX) and len(value) > len(TARGET_PREFIX)
    ):
        raise SafetyError(
            "Target database must start with chapino_drill_ and be disposable "
            "with a suffix."
        )
    return value


def validate_db_pair(source_db: str, target_db: str) -> tuple[str, str]:
    source = validate_source_db(source_db)
    target = validate_target_db(target_db)
    if source == target:
        raise SafetyError("Source and restore target databases must differ.")
    return source, target


def validate_connection(host: str, port: int, username: str) -> tuple[str, int, str]:
    host_value = (host or "").strip()
    if not host_value or any(ch.isspace() for ch in host_value):
        raise SafetyError("--host must be a non-empty hostname or address.")
    if not 1 <= int(port) <= 65535:
        raise SafetyError("--port must be between 1 and 65535.")
    user_value = (username or "").strip()
    if not user_value or any(ord(ch) < 32 for ch in user_value):
        raise SafetyError("--username must be non-empty and must not contain control characters.")
    return host_value, int(port), user_value


def validate_tool_timeout(timeout: int) -> int:
    if not 1 <= int(timeout) <= 3600:
        raise SafetyError("--tool-timeout must be between 1 and 3600 seconds.")
    return int(timeout)


def find_pg_tool(name: str, bin_dir: str | None = None) -> str:
    directory = (bin_dir or os.environ.get(PGBIN_ENV) or "").strip()
    if directory:
        directory_path = Path(directory)
        for candidate_name in (name, f"{name}.exe"):
            candidate = directory_path / candidate_name
            if candidate.is_file():
                return str(candidate)
        raise DrillError(
            f"PostgreSQL tool {name!r} was not found in the configured bin directory."
        )
    found = shutil.which(name)
    if not found:
        raise DrillError(
            f"PostgreSQL tool {name!r} was not found on PATH. Set {PGBIN_ENV} "
            "or pass --bin-dir pointing to the PostgreSQL bin directory."
        )
    return found


def _sanitize_text(text: str, env: Mapping[str, str] | None = None) -> str:
    value = text or ""
    environment = os.environ if env is None else env
    password = environment.get("PGPASSWORD")
    if password:
        value = value.replace(password, "***")
    value = value.strip()
    if len(value) > 2000:
        value = value[-2000:]
    return value


def _run(
    command: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    timeout: int = DEFAULT_TOOL_TIMEOUT_SECONDS,
    label: str,
) -> subprocess.CompletedProcess:
    environment = dict(os.environ if env is None else env)
    environment.setdefault("PGCONNECT_TIMEOUT", "5")
    try:
        result = subprocess.run(
            list(command),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=environment,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise DrillError(f"{label} timed out after {timeout}s.") from exc
    if result.returncode != 0:
        detail = _sanitize_text(result.stderr, environment)
        if not detail:
            detail = _sanitize_text(result.stdout, environment)
        raise DrillError(
            f"{label} failed with exit code {result.returncode}: {detail}"
        )
    return result


def _psql_base(tools: Mapping[str, str], host: str, port: int, username: str) -> list[str]:
    return [
        tools["psql"],
        "-X",
        "-q",
        "-A",
        "-t",
        "-v",
        "ON_ERROR_STOP=1",
        "-h",
        host,
        "-p",
        str(port),
        "-U",
        username,
    ]


def _psql_query(
    tools: Mapping[str, str],
    host: str,
    port: int,
    username: str,
    database: str,
    sql: str,
    *,
    timeout: int,
    env: Mapping[str, str],
    label: str,
) -> list[str]:
    result = _run(
        _psql_base(tools, host, port, username)
        + ["-d", database, "-c", sql],
        env=env,
        timeout=timeout,
        label=label,
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def _parse_int(value: str, *, label: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise DrillError(f"Unexpected non-integer {label}: {value!r}") from exc


def _table_inventory(
    tools: Mapping[str, str],
    host: str,
    port: int,
    username: str,
    database: str,
    *,
    timeout: int,
    env: Mapping[str, str],
    label: str,
) -> dict[str, int]:
    rows = _psql_query(
        tools,
        host,
        port,
        username,
        database,
        TABLE_INVENTORY_SQL,
        timeout=timeout,
        env=env,
        label=label,
    )
    inventory: dict[str, int] = {}
    for row in rows:
        if "|" not in row:
            raise DrillError(f"Unexpected table inventory row while {label}.")
        table, raw_count = row.rsplit("|", 1)
        inventory[table] = _parse_int(raw_count, label="row count")
    return inventory


def _object_counts(
    tools: Mapping[str, str],
    host: str,
    port: int,
    username: str,
    database: str,
    *,
    timeout: int,
    env: Mapping[str, str],
    label: str,
) -> dict[str, int]:
    rows = _psql_query(
        tools,
        host,
        port,
        username,
        database,
        OBJECT_COUNTS_SQL,
        timeout=timeout,
        env=env,
        label=label,
    )
    counts: dict[str, int] = {}
    for row in rows:
        if "|" not in row:
            raise DrillError(f"Unexpected object-count row while {label}.")
        key, raw_value = row.split("|", 1)
        counts[key] = _parse_int(raw_value, label=f"{key} count")
    return counts


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _drop_target(
    tools: Mapping[str, str],
    host: str,
    port: int,
    username: str,
    target_db: str,
    *,
    timeout: int,
    env: Mapping[str, str],
) -> None:
    _run(
        _psql_base(tools, host, port, username)
        + [
            "-d",
            "postgres",
            "-c",
            f'DROP DATABASE IF EXISTS "{target_db}" WITH (FORCE);',
        ],
        env=env,
        timeout=timeout,
        label="drop drill target database",
    )


def run_drill(
    *,
    host: str,
    port: int,
    username: str,
    source_db: str,
    target_db: str,
    bin_dir: str | None = None,
    keep_target: bool = False,
    tool_timeout: int = DEFAULT_TOOL_TIMEOUT_SECONDS,
    env: Mapping[str, str] | None = None,
) -> dict:
    host_value, port_value, username_value = validate_connection(host, port, username)
    source, target = validate_db_pair(source_db, target_db)
    timeout = validate_tool_timeout(tool_timeout)
    environment = dict(os.environ if env is None else env)

    tools = {
        "psql": find_pg_tool("psql", bin_dir),
        "pg_dump": find_pg_tool("pg_dump", bin_dir),
        "pg_restore": find_pg_tool("pg_restore", bin_dir),
    }
    versions = {}
    for name, executable in tools.items():
        result = _run([executable, "--version"], env=environment, timeout=30, label=f"{name} --version")
        versions[name] = (result.stdout or result.stderr).strip().splitlines()[0] if (result.stdout or result.stderr).strip() else name

    # Confirm the source is reachable and that the connection landed where expected.
    source_identity = _psql_query(
        tools,
        host_value,
        port_value,
        username_value,
        source,
        "SELECT current_database();",
        timeout=timeout,
        env=environment,
        label="verify drill source connectivity",
    )
    if source_identity != [source]:
        raise DrillError("Connected source database does not match --source-db.")

    target_created = False
    dumped = None
    with tempfile.TemporaryDirectory(prefix="chapino_pg_drill_") as temp_dir:
        dump_path = Path(temp_dir) / "drill.dump"
        try:
            dump_started = time.perf_counter()
            _run(
                [
                    tools["pg_dump"],
                    "--format=custom",
                    "--compress=6",
                    "--no-owner",
                    "--no-privileges",
                    "--host",
                    host_value,
                    "--port",
                    str(port_value),
                    "--username",
                    username_value,
                    "--dbname",
                    source,
                    "--file",
                    str(dump_path),
                ],
                env=environment,
                timeout=timeout,
                label="pg_dump drill source",
            )
            dump_seconds = time.perf_counter() - dump_started
            if not dump_path.is_file() or dump_path.stat().st_size <= 0:
                raise DrillError("pg_dump did not produce a non-empty dump file.")
            dump_size = dump_path.stat().st_size
            dump_sha256 = _sha256(dump_path)
            toc_result = _run(
                [tools["pg_restore"], "--list", str(dump_path)],
                env=environment,
                timeout=timeout,
                label="validate dump archive with pg_restore --list",
            )
            toc_entries = sum(
                1
                for line in toc_result.stdout.splitlines()
                if line.strip() and not line.lstrip().startswith(";")
            )
            if toc_entries <= 0:
                raise DrillError("pg_restore --list returned no archive entries.")

            _drop_target(
                tools,
                host_value,
                port_value,
                username_value,
                target,
                timeout=timeout,
                env=environment,
            )
            _run(
                _psql_base(tools, host_value, port_value, username_value)
                + ["-d", "postgres", "-c", f'CREATE DATABASE "{target}";'],
                env=environment,
                timeout=timeout,
                label="create drill target database",
            )
            target_created = True

            restore_started = time.perf_counter()
            _run(
                [
                    tools["pg_restore"],
                    "--exit-on-error",
                    "--no-owner",
                    "--no-privileges",
                    "--host",
                    host_value,
                    "--port",
                    str(port_value),
                    "--username",
                    username_value,
                    "--dbname",
                    target,
                    str(dump_path),
                ],
                env=environment,
                timeout=timeout,
                label="pg_restore into drill target",
            )
            restore_seconds = time.perf_counter() - restore_started

            source_inventory = _table_inventory(
                tools,
                host_value,
                port_value,
                username_value,
                source,
                timeout=timeout,
                env=environment,
                label="read source table inventory",
            )
            target_inventory = _table_inventory(
                tools,
                host_value,
                port_value,
                username_value,
                target,
                timeout=timeout,
                env=environment,
                label="read target table inventory",
            )
            if not source_inventory:
                raise DrillError("Source database has no public tables to verify.")
            if source_inventory != target_inventory:
                missing = sorted(set(source_inventory) - set(target_inventory))
                extra = sorted(set(target_inventory) - set(source_inventory))
                mismatched = sorted(
                    table
                    for table in set(source_inventory) & set(target_inventory)
                    if source_inventory[table] != target_inventory[table]
                )
                raise DrillError(
                    "Restored table row counts differ from source "
                    f"(missing={missing[:5]}, extra={extra[:5]}, "
                    f"mismatched={mismatched[:5]})."
                )

            source_counts = _object_counts(
                tools,
                host_value,
                port_value,
                username_value,
                source,
                timeout=timeout,
                env=environment,
                label="read source schema object counts",
            )
            target_counts = _object_counts(
                tools,
                host_value,
                port_value,
                username_value,
                target,
                timeout=timeout,
                env=environment,
                label="read target schema object counts",
            )
            if source_counts != target_counts:
                raise DrillError(
                    "Restored schema object counts differ from source "
                    f"(source={source_counts}, target={target_counts})."
                )

            migration_rows_verified = 0
            if "django_migrations" in source_inventory:
                source_migrations = _psql_query(
                    tools,
                    host_value,
                    port_value,
                    username_value,
                    source,
                    MIGRATION_ROWS_SQL,
                    timeout=timeout,
                    env=environment,
                    label="read source migration rows",
                )
                target_migrations = _psql_query(
                    tools,
                    host_value,
                    port_value,
                    username_value,
                    target,
                    MIGRATION_ROWS_SQL,
                    timeout=timeout,
                    env=environment,
                    label="read target migration rows",
                )
                if source_migrations != target_migrations:
                    raise DrillError("Restored django_migrations rows differ from source.")
                migration_rows_verified = len(source_migrations)

            dumped = {
                "dump_seconds": round(dump_seconds, 4),
                "dump_size_bytes": dump_size,
                "dump_sha256": dump_sha256,
                "archive_toc_entries": toc_entries,
                "restore_seconds": round(restore_seconds, 4),
                "table_count": len(source_inventory),
                "row_count_total": sum(source_inventory.values()),
                "tables_with_rows": sum(
                    1 for count in source_inventory.values() if count > 0
                ),
                "object_counts": source_counts,
                "migration_rows_verified": migration_rows_verified,
            }

            if keep_target:
                target_kept = True
            else:
                _drop_target(
                    tools,
                    host_value,
                    port_value,
                    username_value,
                    target,
                    timeout=timeout,
                    env=environment,
                )
                target_created = False
                target_kept = False

            return {
                "tool": TOOL_NAME,
                "status": "passed",
                "source_db": source,
                "target_db": target,
                "host": host_value,
                "port": port_value,
                "postgres_tools": versions,
                "target_kept": target_kept,
                "dump_removed": True,
                **dumped,
            }
        except Exception:
            if target_created:
                try:
                    _drop_target(
                        tools,
                        host_value,
                        port_value,
                        username_value,
                        target,
                        timeout=timeout,
                        env=environment,
                    )
                except Exception:
                    pass
            raise
        finally:
            if dump_path.exists():
                dump_path.unlink(missing_ok=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "PostgreSQL backup/restore verification drill limited to "
            "disposable test/chapino_drill_ databases."
        )
    )
    parser.add_argument("--host", default="127.0.0.1", help="PostgreSQL host.")
    parser.add_argument("--port", type=int, default=5432, help="PostgreSQL port.")
    parser.add_argument("--username", required=True, help="PostgreSQL user.")
    parser.add_argument("--source-db", required=True, help="Test/drill source database.")
    parser.add_argument(
        "--target-db",
        required=True,
        help="Disposable chapino_drill_* restore target database.",
    )
    parser.add_argument(
        "--bin-dir",
        default=None,
        help=f"PostgreSQL bin directory (otherwise {PGBIN_ENV} env or PATH).",
    )
    parser.add_argument(
        "--keep-target",
        action="store_true",
        help="Keep the verified target database (default: drop it).",
    )
    parser.add_argument(
        "--tool-timeout",
        type=int,
        default=DEFAULT_TOOL_TIMEOUT_SECONDS,
        help=f"Per-tool timeout seconds (max 3600, default {DEFAULT_TOOL_TIMEOUT_SECONDS}).",
    )
    parser.add_argument(
        "--confirm-drill",
        action="store_true",
        help="Confirm that only disposable test/drill data is involved.",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if not args.confirm_drill:
            raise SafetyError(
                "--confirm-drill is required to acknowledge disposable "
                "test/drill database scope."
            )
        summary = run_drill(
            host=args.host,
            port=args.port,
            username=args.username,
            source_db=args.source_db,
            target_db=args.target_db,
            bin_dir=args.bin_dir,
            keep_target=args.keep_target,
            tool_timeout=args.tool_timeout,
            env=env,
        )
    except (SafetyError, DrillError) as exc:
        print(f"error: {_sanitize_text(str(exc), env)}", file=sys.stderr)
        return 2 if isinstance(exc, SafetyError) else 1
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
