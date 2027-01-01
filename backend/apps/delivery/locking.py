"""PostgreSQL transaction helpers for delivery."""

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
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [advisory_lock_key(scope)])


def acquire_transaction_locks(scopes) -> None:
    for scope in sorted(set(scopes)):
        acquire_transaction_lock(scope)


def database_now():
    with connection.cursor() as cursor:
        cursor.execute("SELECT transaction_timestamp()")
        return cursor.fetchone()[0]


def order_scope(order_id) -> str:
    return f"delivery:order:{order_id}"


def shipment_scope(shipment_id) -> str:
    return f"delivery:shipment:{shipment_id}"


def provider_scope(provider_id) -> str:
    return f"delivery:provider:{provider_id}"


def rate_scope(rate_id) -> str:
    return f"delivery:rate:{rate_id}"


def idempotency_scope(actor_scope: str, operation: str, key: str) -> str:
    return f"delivery:idempotency:{actor_scope}:{operation}:{key}"
