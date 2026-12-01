"""The DDL: identifiers are validated, and the table is append-only by trigger."""

from __future__ import annotations

import io
from pathlib import Path
from typing import NoReturn

import psycopg
import pytest
from alembic import command
from alembic.config import Config

from slickforge.core.ledger import schema

REPO = Path(__file__).resolve().parents[2]


def _alembic(output: io.StringIO | None = None) -> Config:
    config = Config(str(REPO / "alembic.ini"), output_buffer=output)
    config.set_main_option("script_location", (REPO / "migrations").as_posix())
    return config


@pytest.mark.parametrize("name", ["public", "decision_records", "_x", "a" * 63])
def test_safe_identifiers_are_accepted(name: str) -> None:
    assert schema.identifier(name) == f'"{name}"'


@pytest.mark.parametrize(
    "name", ["Public", "two words", "a-b", "", "x" * 64, 'x"; DROP TABLE y; --', "1st", "x\n"]
)
def test_unsafe_identifiers_are_refused(name: str) -> None:
    with pytest.raises(ValueError, match="safe SQL identifier"):
        schema.identifier(name)


def test_the_table_rejects_changes_with_a_trigger() -> None:
    text = "\n".join(schema.statements("ledger", "decision_records"))

    assert "BEFORE UPDATE OR DELETE" in text
    assert '"ledger"."decision_records"' in text
    assert "RAISE EXCEPTION" in text


def test_the_table_rejects_truncate_with_a_trigger() -> None:
    text = "\n".join(schema.statements("ledger", "decision_records"))

    assert 'BEFORE TRUNCATE ON "ledger"."decision_records"' in text


def test_the_migration_renders_offline_without_a_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SLICKFORGE_DATABASE_URL", raising=False)
    output = io.StringIO()

    command.upgrade(_alembic(output), "head", sql=True)

    for statement in schema.statements():
        assert statement in output.getvalue()


def test_the_migration_hands_the_dsn_to_psycopg_untouched(monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = "host=db.example dbname=ledger"  # libpq accepts this, SQLAlchemy does not

    def refuse(conninfo: str) -> NoReturn:
        raise psycopg.OperationalError(f"tried {conninfo}")

    monkeypatch.setenv("SLICKFORGE_DATABASE_URL", dsn)
    monkeypatch.setattr(psycopg, "connect", refuse)

    with pytest.raises(Exception, match=f"tried {dsn}"):
        command.upgrade(_alembic(), "head")


def test_the_body_column_keeps_the_exact_bytes() -> None:
    text = "\n".join(schema.statements())

    assert "body bytea NOT NULL" in text
    assert "body_hash text NOT NULL CHECK" in text


def test_a_custom_table_name_flows_into_every_statement() -> None:
    text = "\n".join(schema.statements("ledger", "custom_records"))

    assert text.count('"ledger"."custom_records"') >= 3


def test_dropping_removes_the_table_and_the_function() -> None:
    text = "\n".join(schema.drop_statements("ledger", "decision_records"))

    assert "DROP TABLE IF EXISTS" in text
    assert "DROP FUNCTION IF EXISTS" in text
