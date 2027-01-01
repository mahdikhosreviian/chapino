"""PostgreSQL transaction helpers for finance."""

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


def acquire_transaction_locks(scopes) -> None:
    for scope in sorted(set(scopes)):
        acquire_transaction_lock(scope)


def database_now():
    with connection.cursor() as cursor:
        cursor.execute("SELECT transaction_timestamp()")
        return cursor.fetchone()[0]


def cash_account_scope(account_id) -> str:
    return f"finance:cash_account:{account_id}"


def payment_scope(payment_id) -> str:
    return f"finance:payment:{payment_id}"


def order_scope(order_id) -> str:
    return f"finance:order:{order_id}"


def invoice_scope(order_id) -> str:
    return f"finance:invoice:order:{order_id}"


def payable_scope(payable_id) -> str:
    return f"finance:supplier_payable:{payable_id}"


def supplier_invoice_scope(invoice_id) -> str:
    return f"finance:supplier_invoice:{invoice_id}"


def idempotency_scope(actor_scope: str, operation: str, key: str) -> str:
    return f"finance:idempotency:{actor_scope}:{operation}:{key}"
