"""Settings layering: base, environment and local files, then the environment variables."""

from __future__ import annotations

from pathlib import Path

import pytest

from slickforge.core.config import Environment, Settings, layer_paths


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def test_a_missing_config_directory_changes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path / "absent"))
    monkeypatch.delenv("SLICKFORGE_DATA_ROOT", raising=False)

    assert Settings().data_root == Path("var/data")


def test_base_yaml_supplies_a_value(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "base.yaml", "data_root: /data/forge\n")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("SLICKFORGE_DATA_ROOT", raising=False)

    assert Settings().data_root == Path("/data/forge")


def test_the_environment_beats_the_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "base.yaml", "data_root: /from/file\n")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("SLICKFORGE_DATA_ROOT", "/from/env")

    assert Settings().data_root == Path("/from/env")


def test_layers_win_in_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "base.yaml", "shm_cmd: base\nshm_evt: base\n")
    _write(tmp_path / "dev.yaml", "shm_cmd: dev\n")
    _write(tmp_path / "local.yaml", "shm_cmd: local\n")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("SLICKFORGE_ENVIRONMENT", "dev")

    settings = Settings()

    assert settings.shm_cmd == "local"
    assert settings.shm_evt == "base"


def test_the_caller_beats_every_layer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "base.yaml", "shm_cmd: base\n")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("SLICKFORGE_SHM_CMD", "from-env")

    assert Settings(shm_cmd="caller").shm_cmd == "caller"


def test_an_odd_environment_name_adds_no_file(tmp_path: Path) -> None:
    assert layer_paths(tmp_path, "../../etc") == [tmp_path / "base.yaml", tmp_path / "local.yaml"]


def test_broken_yaml_is_reported_with_its_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "base.yaml", "data_root: [unclosed\n")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))

    with pytest.raises(ValueError, match=r"base\.yaml"):
        Settings()


def test_the_callers_environment_selects_the_layer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "base.yaml", "shm_cmd: base\n")
    _write(tmp_path / "dev.yaml", "shm_cmd: dev\n")
    _write(tmp_path / "live.yaml", "shm_cmd: live\n")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("SLICKFORGE_ENVIRONMENT", raising=False)

    assert Settings(environment=Environment.LIVE).shm_cmd == "live"


def test_the_callers_environment_beats_the_variable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "dev.yaml", "shm_cmd: dev\n")
    _write(tmp_path / "live.yaml", "shm_cmd: live\n")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("SLICKFORGE_ENVIRONMENT", "dev")

    assert Settings(environment=Environment.LIVE).shm_cmd == "live"


def test_a_broken_file_names_itself_and_nothing_else(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "base.yaml", "databse_url: postgresql://user:hunter2@db/forge\n  broke:\n")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))

    with pytest.raises(ValueError) as caught:
        Settings()

    assert "base.yaml" in str(caught.value)
    assert "hunter2" not in str(caught.value)


def test_an_unreadable_file_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "base.yaml", "shm_cmd: base\n")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))

    def denied(*_args: object, **_kwargs: object) -> str:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "read_text", denied)

    with pytest.raises(ValueError, match="cannot be read"):
        Settings()


def test_a_yaml_file_that_is_not_a_mapping_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path / "base.yaml", "- one\n- two\n")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))

    with pytest.raises(ValueError, match="not a mapping"):
        Settings()


def test_an_empty_file_is_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "base.yaml", "")
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))

    assert Settings().environment == "dev"


def test_a_file_that_is_not_utf8_names_itself(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "base.yaml").write_bytes("shm_cmd: base\n".encode("utf-16"))
    monkeypatch.setenv("SLICKFORGE_CONFIG_DIR", str(tmp_path))

    with pytest.raises(ValueError, match=r"base\.yaml is not valid UTF-8"):
        Settings()
