"""Settings, loaded from ``SLICKFORGE_*`` environment variables.

WP0.4 layers YAML files (base, env, local) on top of this and adds secret loading
from the OS keyring. Until then the environment is the only source, which is all the
CLI and ``doctor`` need.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    """Which world the process thinks it is in. Risk limits differ per value."""

    DEV = "dev"
    TEST = "test"
    SIM = "sim"
    PAPER = "paper"
    LIVE = "live"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SLICKFORGE_", env_file=None, extra="ignore")

    environment: Environment = Environment.DEV
    database_url: str = ""
    data_root: Path = Path("var/data")
    key_dir: Path | None = None
    shm_cmd: str = "forge.cmd"
    shm_evt: str = "forge.evt"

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
