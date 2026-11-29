"""The individual doctor checks, exercised without going through the CLI."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import NoReturn

import psycopg
import pytest

from slickforge.core import doctor
from slickforge.core.config import Settings, repo_root
from slickforge.core.doctor import (
    Check,
    Status,
    all_passed,
    check_data_root,
    check_database,
    check_keys,
    check_shm,
    run_checks,
    run_doctor,
)

SECRET = "s3cretpw"


def _settings(**overrides: object) -> Settings:
    # Init arguments win over the environment, so tests never read ambient config.
    base: dict[str, object] = {
        "database_url": "",
        "key_dir": None,
        "shm_cmd": "forge.cmd",
        "shm_evt": "forge.evt",
    }
    return Settings(**{**base, **overrides})  # type: ignore[arg-type]


def test_run_checks_covers_the_documented_set() -> None:
    names = [check.name for check in run_checks(_settings())]

    assert names == ["python", "config", "database", "data-root", "keys", "shm"]


def test_all_passed_only_promotes_skipped_in_strict_mode() -> None:
    ok = Check("python", Status.OK, "3.12.12")
    skipped = Check("database", Status.SKIPPED, "SLICKFORGE_DATABASE_URL not set")
    failed = Check("database", Status.FAIL, "OperationalError: refused")

    assert all_passed([ok, skipped], strict=False) is True
    assert all_passed([ok, skipped], strict=True) is False
    assert all_passed([ok, failed], strict=False) is False
    assert all_passed([ok, ok], strict=True) is True


def test_a_check_that_raises_becomes_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(_settings: Settings) -> NoReturn:
        raise PermissionError("[Errno 13] Permission denied: '/root/keys'")

    monkeypatch.setattr(doctor, "check_keys", denied)

    checks = {check.name: check for check in run_checks(_settings())}

    assert checks["keys"].status is Status.FAIL
    assert "PermissionError" in checks["keys"].detail
    assert checks["shm"].status is Status.OK, "later checks still run"


def test_invalid_config_is_a_failed_check_without_the_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SLICKFORGE_ENVIRONMENT", "production")

    checks = run_doctor()

    assert [check.name for check in checks] == ["python", "config"]
    assert checks[1].status is Status.FAIL
    assert "SLICKFORGE_ENVIRONMENT" in checks[1].detail
    assert "production" not in checks[1].detail


def test_malformed_database_url_never_echoes_the_password() -> None:
    check = check_database(_settings(database_url=f"postgres:/admin:{SECRET}@db.example/prod"))

    assert check.status is Status.FAIL
    assert "malformed" in check.detail
    assert SECRET not in check.detail


def test_connection_errors_are_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    url = f"postgresql://admin:{SECRET}@db.example:5432/prod"

    def refuse(conninfo: str, **_kwargs: object) -> NoReturn:
        raise psycopg.OperationalError(f'connection to "{conninfo}" failed; password "{SECRET}" rejected')

    monkeypatch.setattr(psycopg, "connect", refuse)

    check = check_database(_settings(database_url=url))

    assert check.status is Status.FAIL
    assert "OperationalError" in check.detail
    assert SECRET not in check.detail


@pytest.mark.integration
@pytest.mark.skipif(not os.environ.get("SLICKFORGE_DATABASE_URL"), reason="needs SLICKFORGE_DATABASE_URL")
def test_database_connects() -> None:
    check = check_database(_settings(database_url=os.environ["SLICKFORGE_DATABASE_URL"]))

    assert check.status is Status.OK, check.detail


def test_blank_values_count_as_unset() -> None:
    settings = Settings(database_url="   ", data_root="", key_dir=" ")  # type: ignore[arg-type]

    assert settings.database_url == ""
    assert settings.data_root == Path("var/data"), "blank must not mean the current directory"
    assert settings.key_dir is None


def test_blank_data_root_from_the_environment_uses_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SLICKFORGE_DATA_ROOT", "")

    assert Settings().data_root == Path("var/data")


def test_data_root_ok(tmp_path: Path) -> None:
    check = check_data_root(_settings(data_root=tmp_path))

    assert check.status is Status.OK


def test_data_root_not_created_yet_is_skipped_not_failed(tmp_path: Path) -> None:
    check = check_data_root(_settings(data_root=tmp_path / "missing"))

    assert check.status is Status.SKIPPED


def test_data_root_that_is_a_file_fails(tmp_path: Path) -> None:
    not_a_dir = tmp_path / "data"
    not_a_dir.write_text("nope", encoding="utf-8")

    check = check_data_root(_settings(data_root=not_a_dir))

    assert check.status is Status.FAIL


def test_data_root_writability_is_proven_by_writing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Stands in for a Windows ACL that os.access cannot see.
    def denied(**_kwargs: object) -> NoReturn:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(tempfile, "TemporaryFile", denied)

    check = check_data_root(_settings(data_root=tmp_path))

    assert check.status is Status.FAIL
    assert "not writable" in check.detail


def test_keys_unset_is_skipped() -> None:
    assert check_keys(_settings()).status is Status.SKIPPED


def test_keys_must_live_outside_the_checkout(tmp_path: Path) -> None:
    root = repo_root()
    assert root is not None, "these tests run from the checkout"

    check = check_keys(_settings(key_dir=root))

    assert check.status is Status.FAIL
    assert "inside the checkout" in check.detail


def test_keys_ok(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    keys.mkdir()

    assert check_keys(_settings(key_dir=keys)).status is Status.OK


def test_shm_names_ok_by_default() -> None:
    assert check_shm(_settings()).status is Status.OK


def test_shm_rejects_path_separators() -> None:
    check = check_shm(_settings(shm_cmd="forge/cmd"))

    assert check.status is Status.FAIL


def test_shm_rejects_empty_names() -> None:
    check = check_shm(_settings(shm_evt=""))

    assert check.status is Status.FAIL


def test_shm_rejects_one_segment_for_both_directions() -> None:
    check = check_shm(_settings(shm_cmd="forge.q", shm_evt="forge.q"))

    assert check.status is Status.FAIL
    assert "both" in check.detail
