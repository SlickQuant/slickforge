"""CLI behaviour: `slickforge version` and `slickforge doctor`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from slickforge import __version__
from slickforge.core import doctor
from slickforge.core.cli import app
from slickforge.core.doctor import Check, Status
from slickforge.core.schemas.export import SCHEMAS

runner = CliRunner()


def _env(data_root: Path, *, database_url: str = "", key_dir: str = "") -> dict[str, str]:
    """Every SLICKFORGE_* value we care about, so ambient config cannot leak in."""
    return {
        "SLICKFORGE_DATA_ROOT": str(data_root),
        "SLICKFORGE_DATABASE_URL": database_url,
        "SLICKFORGE_KEY_DIR": key_dir,
        "SLICKFORGE_SHM_CMD": "forge.cmd",
        "SLICKFORGE_SHM_EVT": "forge.evt",
    }


def test_version_prints_package_and_python() -> None:
    result = runner.invoke(app, ["version"])

    assert result.exit_code == 0, result.output
    assert __version__ in result.output
    assert "python" in result.output


def test_doctor_json_reports_every_check(tmp_path: Path) -> None:
    result = runner.invoke(app, ["doctor", "--json"], env=_env(tmp_path))

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert {check["name"] for check in payload["checks"]} == {
        "python",
        "config",
        "database",
        "data-root",
        "keys",
        "shm",
    }


def test_doctor_is_green_on_a_fresh_checkout(tmp_path: Path) -> None:
    result = runner.invoke(app, ["doctor"], env=_env(tmp_path))

    assert result.exit_code == 0, result.output
    assert "skipped" in result.output


def test_doctor_strict_turns_skipped_into_failure(tmp_path: Path) -> None:
    result = runner.invoke(app, ["doctor", "--strict"], env=_env(tmp_path))

    assert result.exit_code == 1, result.output


def test_doctor_strict_stays_red_until_the_database_is_configured(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    keys.mkdir()

    result = runner.invoke(app, ["doctor", "--strict"], env=_env(tmp_path, key_dir=str(keys)))

    assert result.exit_code == 1, result.output
    assert "SLICKFORGE_DATABASE_URL not set" in result.output


def test_doctor_strict_passes_once_everything_is_provisioned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = tmp_path / "keys"
    keys.mkdir()
    monkeypatch.setattr(doctor, "check_database", lambda _settings: Check("database", Status.OK, "stub"))

    result = runner.invoke(app, ["doctor", "--strict"], env=_env(tmp_path, key_dir=str(keys)))

    assert result.exit_code == 0, result.output


def test_doctor_json_survives_invalid_config(tmp_path: Path) -> None:
    env = {**_env(tmp_path), "SLICKFORGE_ENVIRONMENT": "production"}

    result = runner.invoke(app, ["doctor", "--json"], env=env)

    assert result.exit_code == 1, result.output
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert {"name": "config", "status": "fail"}.items() <= payload["checks"][-1].items()


def test_doctor_json_survives_a_broken_config_file(tmp_path: Path) -> None:
    (tmp_path / "base.yaml").write_text("data_root: [unclosed\n", encoding="utf-8")
    env = {**_env(tmp_path), "SLICKFORGE_CONFIG_DIR": str(tmp_path)}

    result = runner.invoke(app, ["doctor", "--json"], env=env)

    assert result.exit_code == 1, result.output
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["checks"][-1]["name"] == "config"
    assert "base.yaml" in payload["checks"][-1]["detail"]


def test_doctor_json_survives_an_unreadable_config_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "base.yaml").write_text("data_root: /data/forge\n", encoding="utf-8")

    def denied(*_args: object, **_kwargs: object) -> str:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "read_text", denied)
    env = {**_env(tmp_path), "SLICKFORGE_CONFIG_DIR": str(tmp_path)}

    result = runner.invoke(app, ["doctor", "--json"], env=env)

    assert result.exit_code == 1, result.output
    payload = json.loads(result.stdout)
    assert payload["checks"][-1]["name"] == "config"
    assert "cannot be read" in payload["checks"][-1]["detail"]


def test_doctor_fails_when_data_root_is_a_file(tmp_path: Path) -> None:
    not_a_dir = tmp_path / "data"
    not_a_dir.write_text("nope", encoding="utf-8")

    result = runner.invoke(app, ["doctor"], env=_env(not_a_dir))

    assert result.exit_code == 1, result.output
    assert "not a directory" in result.output


def test_schemas_export_writes_every_artifact_and_an_index(tmp_path: Path) -> None:
    result = runner.invoke(app, ["schemas", "export", "--out", str(tmp_path)])

    assert result.exit_code == 0, result.output
    index = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert set(index["models"]) == {model.__name__ for model in SCHEMAS.values()}
    assert (tmp_path / "idea.schema.json").is_file()
    assert "index.json" in result.output


def test_schemas_export_is_deterministic(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"

    assert runner.invoke(app, ["schemas", "export", "--out", str(first)]).exit_code == 0
    assert runner.invoke(app, ["schemas", "export", "--out", str(second)]).exit_code == 0

    names = sorted(path.name for path in first.iterdir())
    assert names == sorted(path.name for path in second.iterdir())
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_schemas_check_passes_right_after_an_export(tmp_path: Path) -> None:
    runner.invoke(app, ["schemas", "export", "--out", str(tmp_path)])

    result = runner.invoke(app, ["schemas", "export", "--out", str(tmp_path), "--check"])

    assert result.exit_code == 0, result.output
    assert "current" in result.output


def test_schemas_check_flags_drift(tmp_path: Path) -> None:
    runner.invoke(app, ["schemas", "export", "--out", str(tmp_path)])
    (tmp_path / "idea.schema.json").write_text("{}\n", encoding="utf-8")

    result = runner.invoke(app, ["schemas", "export", "--out", str(tmp_path), "--check"])

    assert result.exit_code == 1
    assert "stale" in result.output


def test_schemas_check_flags_a_missing_directory(tmp_path: Path) -> None:
    result = runner.invoke(app, ["schemas", "export", "--out", str(tmp_path / "nope"), "--check"])

    assert result.exit_code == 1
    assert "stale" in result.output


def test_schemas_check_flags_an_orphan(tmp_path: Path) -> None:
    runner.invoke(app, ["schemas", "export", "--out", str(tmp_path)])
    (tmp_path / "renamed_away.schema.json").write_text("{}", encoding="utf-8")

    result = runner.invoke(app, ["schemas", "export", "--out", str(tmp_path), "--check"])

    assert result.exit_code == 1
    assert "orphaned" in result.output
    assert "renamed_away.schema.json" in result.output


def test_schemas_check_flags_crlf(tmp_path: Path) -> None:
    runner.invoke(app, ["schemas", "export", "--out", str(tmp_path)])
    path = tmp_path / "idea.schema.json"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))

    result = runner.invoke(app, ["schemas", "export", "--out", str(tmp_path), "--check"])

    assert result.exit_code == 1
    assert "stale" in result.output
