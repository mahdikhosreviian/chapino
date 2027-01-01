"""PostgreSQL transaction locks and database-time helpers for pricing.

Service-level ordering is enforced with transaction-scoped advisory locks. The
Phase 2 overlap triggers remain final backstops for direct ORM/raw writes, but
they cannot see uncommitted rows from concurrent transactions. The locks here
close that gap for the authorized service paths.
"""

from __future__ import annotations

import hashlib

from django.db import connection


def advisory_lock_key(scope: str) -> int:
    """Return a deterministic signed 64-bit PostgreSQL advisory lock key."""

    if not isinstance(scope, str) or not scope:
        raise ValueError("Advisory lock scope must be a non-empty string.")
    digest = hashlib.sha256(scope.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def acquire_transaction_lock(scope: str) -> None:
    """Acquire a transaction-scoped PostgreSQL advisory lock.

    The caller must already be inside ``transaction.atomic``. PostgreSQL
    releases the lock automatically on commit or rollback.
    """

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [advisory_lock_key(scope)])


def publish_scope_for_rule(rule) -> str:
    """Stable scope for one product/service target and customer group."""

    if rule.product_id:
        target = f"product:{rule.product_id}"
    elif rule.service_code_id:
        target = f"service:{rule.service_code_id}"
    else:
        raise ValueError("A pricing rule must have exactly one target.")
    group = (
        f"group:{rule.customer_group_id}"
        if rule.customer_group_id
        else "group:general"
    )
    return f"pricing:publish:{target}:{group}"


def tier_scope_for_component(component_id) -> str:
    return f"pricing:tier:{component_id}"


def quote_scope_for_quote(quote_id) -> str:
    return f"pricing:quote:{quote_id}"


def database_now():
    """Return the current PostgreSQL transaction timestamp (timezone-aware)."""

    with connection.cursor() as cursor:
        cursor.execute("SELECT transaction_timestamp()")
        return cursor.fetchone()[0]
