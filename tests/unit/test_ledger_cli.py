"""The ledger CLI on a box with no database: say what is missing and stop."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import psycopg
import pytest
from typer.testing import CliRunner

from slickforge.core.cli import _merkle_payload, app
from slickforge.core.keys import SigningKey
from tests.unit.ledger_helpers import start_writer

runner = CliRunner()


def _env(tmp_path: Path, *, dsn: str = "", key_dir: str = "") -> dict[str, str]:
    return {
        "SLICKFORGE_DATABASE_URL": dsn,
        "SLICKFORGE_KEY_DIR": key_dir,
        "SLICKFORGE_DATA_ROOT": str(tmp_path),
    }


def test_verify_without_a_database_exits_two(tmp_path: Path) -> None:
    result = runner.invoke(app, ["ledger", "verify"], env=_env(tmp_path))

    assert result.exit_code == 2, result.output
    assert "SLICKFORGE_DATABASE_URL" in result.output


def test_verify_without_a_key_directory_exits_two(tmp_path: Path) -> None:
    result = runner.invoke(app, ["ledger", "verify"], env=_env(tmp_path, dsn="postgresql://db/ledger"))

    assert result.exit_code == 2, result.output
    assert "key directory" in result.output


def test_verify_with_an_empty_key_directory_exits_two(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    keys.mkdir()

    env = _env(tmp_path, dsn="postgresql://db/ledger", key_dir=str(keys))
    result = runner.invoke(app, ["ledger", "verify"], env=env)

    assert result.exit_code == 2, result.output
    assert "no *.pub" in result.output


def test_merkle_without_a_database_exits_two(tmp_path: Path) -> None:
    result = runner.invoke(app, ["ledger", "merkle", "--date", "2026-12-01"], env=_env(tmp_path))

    assert result.exit_code == 2, result.output
    assert "SLICKFORGE_DATABASE_URL" in result.output


def test_ledger_help_lists_both_commands() -> None:
    result = runner.invoke(app, ["ledger", "--help"])

    assert result.exit_code == 0, result.output
    assert "verify" in result.output
    assert "merkle" in result.output


def _key_dir(tmp_path: Path) -> Path:
    keys = tmp_path / "keys"
    keys.mkdir()
    (keys / "ledger-a.pub").write_text(SigningKey.generate("ledger-a").public_hex, encoding="utf-8")
    return keys


def test_a_malformed_key_file_exits_two_and_names_the_file(tmp_path: Path) -> None:
    keys = _key_dir(tmp_path)
    (keys / "broken.pub").write_text("not hex", encoding="utf-8")

    env = _env(tmp_path, dsn="postgresql://db/ledger", key_dir=str(keys))
    result = runner.invoke(app, ["ledger", "verify"], env=env)

    assert result.exit_code == 2, result.output
    assert "broken.pub" in result.output


def test_a_key_directory_under_home_is_expanded(tmp_path: Path) -> None:
    _key_dir(tmp_path)

    env = {
        **_env(tmp_path, dsn="postgres:/malformed", key_dir="~/keys"),
        "HOME": str(tmp_path),
        "USERPROFILE": str(tmp_path),
    }
    result = runner.invoke(app, ["ledger", "verify"], env=env)

    assert "no *.pub" not in result.output
    assert "malformed" in result.output, "the keys loaded, so it got as far as the database"


def test_a_database_error_exits_two_without_the_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuse(conninfo: str, **_kwargs: object) -> psycopg.AsyncConnection[object]:
        raise psycopg.OperationalError(f'connection to "{conninfo}" failed')

    monkeypatch.setattr(psycopg.AsyncConnection, "connect", refuse)
    env = _env(tmp_path, dsn="postgresql://u:s3cretpw@db/ledger", key_dir=str(_key_dir(tmp_path)))

    for command in (["verify"], ["merkle", "--date", "2026-12-01"]):
        result = runner.invoke(app, ["ledger", *command], env=env)

        assert result.exit_code == 2, result.output
        assert "OperationalError" in result.output
        assert "s3cretpw" not in result.output


def test_the_commands_run_on_an_event_loop_psycopg_accepts(tmp_path: Path) -> None:
    # A port nothing listens on: any answer but InterfaceError means the loop was accepted.
    dsn = "postgresql://u@127.0.0.1:1/ledger?connect_timeout=2"
    env = _env(tmp_path, dsn=dsn, key_dir=str(_key_dir(tmp_path)))

    result = runner.invoke(app, ["ledger", "verify"], env=env)

    assert result.exit_code == 2, result.output
    assert "InterfaceError" not in result.output


async def test_no_merkle_root_over_bytes_that_do_not_hash() -> None:
    writer, store, _ = await start_writer(records=3)
    records = await store.read()
    await writer.aclose()
    assert _merkle_payload(records, 2)["ok"]

    records[1] = replace(records[1], body=records[1].body + b" ")
    payload = _merkle_payload(records, None)

    assert not payload["ok"]
    assert "seq [2]" in payload["reason"]
