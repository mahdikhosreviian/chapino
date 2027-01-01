"""PostgreSQL transaction helpers for prepress."""

from __future__ import annotations

import hashlib

from django.db import connection


def advisory_lock_key(scope: str) -> int:
    if not isinstance(scope, str) or not scope:
        raise ValueError("Advisory lock scope must be a non-empty string.")
    digest = hashlib.sha256(scope.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def acquire_transaction_lock(scope: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(%s)", [advisory_lock_key(scope)]
        )


def database_now():
    with connection.cursor() as cursor:
        cursor.execute("SELECT transaction_timestamp()")
        return cursor.fetchone()[0]


def prepress_order_scope(order_id) -> str:
    return f"prepress:order:{order_id}"


def prepress_version_scope(version_id) -> str:
    return f"prepress:version:{version_id}"
