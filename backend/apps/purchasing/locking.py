"""PostgreSQL transaction helpers for purchasing."""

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


def supplier_scope(supplier_id) -> str:
    return f"purchasing:supplier:{supplier_id}"


def inquiry_scope(inquiry_id) -> str:
    return f"purchasing:inquiry:{inquiry_id}"


def purchase_order_scope(po_id) -> str:
    return f"purchasing:purchase_order:{po_id}"


def purchase_order_item_scope(item_id) -> str:
    return f"purchasing:purchase_order_item:{item_id}"


def supplier_invoice_scope(invoice_id) -> str:
    return f"purchasing:supplier_invoice:{invoice_id}"


def supplier_payment_scope(payment_id) -> str:
    return f"purchasing:supplier_payment:{payment_id}"


def idempotency_scope(actor_scope: str, operation: str, key: str) -> str:
    return f"purchasing:idempotency:{actor_scope}:{operation}:{key}"
