"""PostgreSQL migration apply/rollback verification for Sprint 4 Orders."""

from __future__ import annotations

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)

ORDERS_LEAF = ("orders", "0004_pickup_address_consistency")


def _assert_orders_tables_present():
    tables = set(connection.introspection.table_names())
    for table in (
        "orders_order",
        "orders_ordersource",
        "orders_orderrevision",
        "orders_orderitem",
        "orders_ordercontactsnapshot",
        "orders_orderaddresssnapshot",
        "orders_orderstatushistory",
        "orders_ordernote",
        "orders_ordercancellationrequest",
        "orders_orderevent",
        "orders_orderidempotencyrecord",
    ):
        assert table in tables, table


def _assert_orders_triggers_present():
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT tgname
              FROM pg_trigger
             WHERE NOT tgisinternal
               AND tgrelid IN (
                   'orders_order'::regclass,
                   'orders_orderrevision'::regclass,
                   'orders_orderstatushistory'::regclass,
                   'orders_ordercontactsnapshot'::regclass,
                   'orders_orderaddresssnapshot'::regclass,
                   'orders_ordercancellationrequest'::regclass
               )
            """
        )
        names = {row[0] for row in cursor.fetchall()}
    for trigger in (
        "orders_order_guard_trg",
        "orders_order_history_consistency_trg",
        "orders_contact_snapshot_guard_trg",
        "orders_address_snapshot_guard_trg",
        "orders_revision_snapshot_complete_trg",
        "orders_status_history_guard_trg",
    ):
        assert trigger in names, trigger


def test_orders_migrations_apply_rollback_and_reapply_on_postgres():
    executor = MigrationExecutor(connection)
    applied_before = set(executor.loader.applied_migrations)
    executor.migrate([("orders", None)])
    executor.loader.build_graph()

    tables = set(connection.introspection.table_names())
    assert "orders_order" not in tables
    assert "orders_ordercancellationrequest" not in tables

    executor = MigrationExecutor(connection)
    executor.migrate([ORDERS_LEAF])
    executor.loader.build_graph()

    _assert_orders_tables_present()
    _assert_orders_triggers_present()

    # Unapplying orders cascades to migrations that depend on it (files,
    # prepress, inventory, machines and production). Restore every leaf that
    # was applied before this test so later transactional tests keep the full
    # schema.
    executor = MigrationExecutor(connection)
    applied_after = set(executor.loader.applied_migrations)
    missing_leaves = [
        leaf
        for leaf in executor.loader.graph.leaf_nodes()
        if leaf in applied_before and leaf not in applied_after
    ]
    if missing_leaves:
        executor.migrate(missing_leaves)
        executor.loader.build_graph()
