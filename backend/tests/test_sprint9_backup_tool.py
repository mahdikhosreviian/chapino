"""Sprint 9 PostgreSQL backup/restore drill script safety tests."""

from __future__ import annotations

import os
import sys

import pytest

from tests.sprint9_helpers import load_script

backup_tool = load_script("backup_restore_drill")


@pytest.mark.parametrize(
    "source",
    ["test_chapino", "chapino_drill_source", "test_a", "chapino_drill_a1"],
)
def test_source_database_guard_accepts_test_and_drill_databases(source):
    assert backup_tool.validate_source_db(source) == source


@pytest.mark.parametrize(
    "source",
    [
        "",
        "chapino",
        "chapino_dev",
        "postgres",
        "template0",
        "template1",
        "chapino_staging",
        "production",
        "CHAPINO_DRILL_A",
        "test-a",
        "test_a;drop",
        "test_",
        "chapino_drill_",
        "x",
    ],
)
def test_source_database_guard_rejects_development_production_and_unsafe_names(
    source,
):
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.validate_source_db(source)


def test_target_database_guard_only_accepts_disposable_drill_names():
    assert (
        backup_tool.validate_target_db("chapino_drill_restore")
        == "chapino_drill_restore"
    )
    for target in (
        "test_chapino",
        "chapino_dev",
        "chapino",
        "postgres",
        "chapino_drill_",
        "chapino_drill_a-b",
        "CHAPINO_DRILL_RESTORE",
        'chapino_drill_x"; drop database chapino_dev; --',
    ):
        with pytest.raises(backup_tool.SafetyError):
            backup_tool.validate_target_db(target)


def test_database_pair_must_differ():
    assert backup_tool.validate_db_pair(
        "test_chapino", "chapino_drill_restore"
    ) == ("test_chapino", "chapino_drill_restore")
    assert backup_tool.validate_db_pair(
        "chapino_drill_src", "chapino_drill_other"
    ) == ("chapino_drill_src", "chapino_drill_other")
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.validate_db_pair(
            "chapino_drill_same", "chapino_drill_same"
        )


def test_connection_and_timeout_validation():
    assert backup_tool.validate_connection("127.0.0.1", 55432, "chapino") == (
        "127.0.0.1",
        55432,
        "chapino",
    )
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.validate_connection("", 5432, "chapino")
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.validate_connection("bad host", 5432, "chapino")
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.validate_connection("127.0.0.1", 0, "chapino")
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.validate_connection("127.0.0.1", 65536, "chapino")
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.validate_connection("127.0.0.1", 5432, "bad\nuser")
    assert backup_tool.validate_tool_timeout(1) == 1
    assert backup_tool.validate_tool_timeout(3600) == 3600
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.validate_tool_timeout(0)
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.validate_tool_timeout(3601)


def test_find_pg_tool_uses_bin_dir_and_reports_missing(tmp_path):
    tool = tmp_path / "pg_dump"
    tool.write_text("placeholder", encoding="utf-8")
    assert backup_tool.find_pg_tool("pg_dump", str(tmp_path)) == str(tool)
    with pytest.raises(backup_tool.DrillError):
        backup_tool.find_pg_tool("pg_restore", str(tmp_path))
    with pytest.raises(backup_tool.DrillError):
        backup_tool.find_pg_tool("psql", str(tmp_path / "missing"))


def test_error_text_redacts_pgpassword():
    env = {**os.environ, "PGPASSWORD": "secret-drill-password"}
    text = backup_tool._sanitize_text(
        "connection failed with password secret-drill-password", env
    )
    assert "secret-drill-password" not in text
    assert "***" in text

    with pytest.raises(backup_tool.DrillError) as excinfo:
        backup_tool._run(
            [
                sys.executable,
                "-c",
                "import sys; sys.stderr.write('failure secret-drill-password'); sys.exit(3)",
            ],
            env=env,
            timeout=10,
            label="synthetic tool",
        )
    assert "secret-drill-password" not in str(excinfo.value)
    assert "***" in str(excinfo.value)
    assert "exit code 3" in str(excinfo.value)


def test_cli_requires_confirm_and_rejects_unsafe_databases_before_tool_use(capsys):
    base_args = [
        "--username",
        "chapino",
        "--source-db",
        "chapino_drill_src",
        "--target-db",
        "chapino_drill_restore",
    ]
    assert backup_tool.main(base_args, env={}) == 2
    captured = capsys.readouterr()
    assert "--confirm-drill" in captured.err
    assert "chapino_drill_src" not in captured.err

    assert (
        backup_tool.main(
            [
                "--username",
                "chapino",
                "--source-db",
                "chapino_dev",
                "--target-db",
                "chapino_drill_restore",
                "--confirm-drill",
            ],
            env={},
        )
        == 2
    )
    captured = capsys.readouterr()
    assert "Refusing" in captured.err or "must start" in captured.err


def test_run_drill_rejects_unsafe_database_before_finding_tools():
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.run_drill(
            host="127.0.0.1",
            port=5432,
            username="chapino",
            source_db="chapino_dev",
            target_db="chapino_drill_restore",
            bin_dir="Z:\\definitely-missing-pg-bin",
        )
    with pytest.raises(backup_tool.SafetyError):
        backup_tool.run_drill(
            host="127.0.0.1",
            port=5432,
            username="chapino",
            source_db="test_chapino",
            target_db="test_chapino",
            bin_dir="Z:\\definitely-missing-pg-bin",
        )


def test_postgres_queries_target_only_public_schema_objects():
    assert "information_schema.tables" in backup_tool.TABLE_INVENTORY_SQL
    assert "table_schema = 'public'" in backup_tool.TABLE_INVENTORY_SQL
    assert "pg_trigger" in backup_tool.OBJECT_COUNTS_SQL
    assert "pg_constraint" in backup_tool.OBJECT_COUNTS_SQL
    assert "django_migrations" in backup_tool.MIGRATION_ROWS_SQL
