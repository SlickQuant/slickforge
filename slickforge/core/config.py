"""Settings, loaded from YAML layers under ``SLICKFORGE_*`` environment variables.

Precedence, highest first: what the caller passes to ``Settings(...)``, the environment, then
the files ``local.yaml``, ``<environment>.yaml`` and ``base.yaml``. They live in
``$SLICKFORGE_CONFIG_DIR`` or the checkout's ``config/``. ``local.yaml`` is gitignored, so a
machine's overrides never reach the repository. Secrets come from the environment and never
from a file in the repo.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationInfo, field_validator
from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

_ENVIRONMENT_FILE = re.compile(r"[a-z]+")


class Environment(StrEnum):
    """Which world the process thinks it is in. Risk limits differ per value."""

    DEV = "dev"
    TEST = "test"
    SIM = "sim"
    PAPER = "paper"
    LIVE = "live"


class ConfigFileError(ValueError):
    """A settings file that cannot be read. The message names the file, never its contents."""


class YamlSettingsSource(PydanticBaseSettingsSource):
    """base.yaml, then ``<environment>.yaml``, then local.yaml. A later layer wins a key."""

    def __init__(
        self,
        settings_cls: type[BaseSettings],
        config_dir: Path | None = None,
        environment: str | None = None,
    ) -> None:
        super().__init__(settings_cls)
        self._config_dir = config_dir
        self._environment = environment

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False  # __call__ does the work

    def __call__(self) -> dict[str, Any]:
        directory = self._config_dir if self._config_dir is not None else config_dir()
        if directory is None:
            return {}
        merged: dict[str, Any] = {}
        for path in layer_paths(directory, self._environment):
            merged = _deep_merge(merged, _read(path))
        return merged


def config_dir() -> Path | None:
    """``$SLICKFORGE_CONFIG_DIR``, or the checkout's ``config/`` when there is one."""
    explicit = os.environ.get("SLICKFORGE_CONFIG_DIR", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    root = repo_root()
    return None if root is None else root / "config"


def layer_paths(directory: Path, environment: str | None = None) -> list[Path]:
    """The files to read, lowest precedence first."""
    name = environment if environment is not None else os.environ.get("SLICKFORGE_ENVIRONMENT", "dev")
    layers = [directory / "base.yaml"]
    if _ENVIRONMENT_FILE.fullmatch(name or ""):
        layers.append(directory / f"{name}.yaml")
    layers.append(directory / "local.yaml")
    return layers


def _read(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:  # permission denied, or a directory where the file should be
        # strerror is the reason alone and never quotes the file's contents.
        raise ConfigFileError(f"{path} cannot be read: {exc.strerror or type(exc).__name__}") from None
    except UnicodeDecodeError:
        # UTF-16 from a Windows shell redirect, say. The decode error quotes raw bytes, so drop it.
        raise ConfigFileError(f"{path} is not valid UTF-8") from None
    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError:
        # The parser's message quotes the offending line, and a settings file can hold a secret.
        raise ConfigFileError(f"{path} is not valid YAML") from None
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ConfigFileError(f"{path} holds {type(loaded).__name__}, not a mapping")
    return loaded


def _deep_merge(low: Mapping[str, Any], high: Mapping[str, Any]) -> dict[str, Any]:
    merged = dict(low)
    for key, value in high.items():
        current = merged.get(key)
        if isinstance(current, Mapping) and isinstance(value, Mapping):
            merged[key] = _deep_merge(current, value)
        else:
            merged[key] = value
    return merged


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SLICKFORGE_", env_file=None, extra="ignore")

    environment: Environment = Environment.DEV
    database_url: str = ""
    data_root: Path = Path("var/data")
    key_dir: Path | None = None
    shm_cmd: str = "forge.cmd"
    shm_evt: str = "forge.evt"

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # The order is the precedence: what the caller passed, the environment, then the files.
        # The layer name follows the caller's environment too, or Settings(environment="live")
        # would load dev.yaml and report live.
        given = getattr(init_settings, "init_kwargs", {}).get("environment")
        layer = None if given is None else str(given)
        source = YamlSettingsSource(settings_cls, environment=layer)
        return (init_settings, env_settings, source, file_secret_settings)

    @field_validator("database_url", "data_root", "key_dir", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object, info: ValidationInfo) -> object:
        """A blank variable means "not configured": the default, never the current directory."""
        if isinstance(value, str):
            value = value.strip()
            # Not PydanticUseDefault: BaseSettings validates defaults, and "" is one.
            if not value and info.field_name is not None:
                return cls.model_fields[info.field_name].default
        return value


def repo_root() -> Path | None:
    """The checkout this package was imported from, or None when installed elsewhere."""
    candidate = Path(__file__).resolve().parents[2]
    return candidate if (candidate / "pyproject.toml").is_file() else None
