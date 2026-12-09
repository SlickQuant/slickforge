"""Environment checks behind ``slickforge doctor``.

A check reports ``skipped`` when what it inspects is not provisioned yet, so a fresh
clone is green. ``doctor --strict`` promotes skipped to a failure, which is the mode
for production monitoring where an unconfigured database is a bug, not a fresh start.

No check raises: an exception becomes a ``fail`` result, so ``--json`` always has a
payload. Details never carry the database password or a rejected config value.
"""

from __future__ import annotations

import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import partial

import psycopg
from psycopg.conninfo import conninfo_to_dict
from pydantic import ValidationError

from slickforge.core.config import Settings, repo_root

MIN_PYTHON = (3, 12)
MAX_DETAIL = 200
RESERVED_CHARS = frozenset('/\\:*?"<>|')
ENV_PREFIX = "SLICKFORGE_"
REDACTED = "***"


class Status(StrEnum):
    OK = "ok"
    SKIPPED = "skipped"
    FAIL = "fail"


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    status: Status
    detail: str

    @property
    def passed(self) -> bool:
        return self.status is not Status.FAIL


def run_doctor() -> list[Check]:
    """Load settings from the environment and run every check."""
    try:
        settings = Settings()
    except ValueError as exc:  # ValidationError, or a settings file that will not load
        detail = _config_problem(exc) if isinstance(exc, ValidationError) else _short(f"config: {exc}")
        return [_guarded("python", check_python), Check("config", Status.FAIL, detail)]
    return run_checks(settings)


def run_checks(settings: Settings) -> list[Check]:
    return [
        _guarded("python", check_python),
        _guarded("config", partial(check_config, settings)),
        _guarded("database", partial(check_database, settings)),
        _guarded("data-root", partial(check_data_root, settings)),
        _guarded("keys", partial(check_keys, settings)),
        _guarded("shm", partial(check_shm, settings)),
    ]


def all_passed(checks: list[Check], *, strict: bool) -> bool:
    if strict:
        return all(check.status is Status.OK for check in checks)
    return all(check.passed for check in checks)


def check_python() -> Check:
    version = ".".join(str(part) for part in sys.version_info[:3])
    if sys.version_info[:2] < MIN_PYTHON:
        return Check("python", Status.FAIL, f"{version} is older than {'.'.join(map(str, MIN_PYTHON))}")
    return Check("python", Status.OK, version)


def check_config(settings: Settings) -> Check:
    return Check("config", Status.OK, f"environment={settings.environment}")


def check_database(settings: Settings) -> Check:
    url = settings.database_url
    if not url:
        return Check("database", Status.SKIPPED, f"{ENV_PREFIX}DATABASE_URL not set")
    try:
        with psycopg.connect(url, connect_timeout=3) as conn:
            conn.execute("SELECT 1")
    except Exception as exc:  # the psycopg hierarchy is wide; the driver text is the useful part
        return Check("database", Status.FAIL, database_problem(exc, url))
    return Check("database", Status.OK, "connected, SELECT 1 ok")


def database_problem(exc: Exception, url: str) -> str:
    """The driver's text, with the connection string and its password cut out."""
    try:
        password = conninfo_to_dict(url).get("password")
    except psycopg.ProgrammingError:
        # libpq quotes the whole string back, password included, so none of its text is shown.
        return f"{ENV_PREFIX}DATABASE_URL is malformed"
    secret = None if password is None else str(password)
    return _short(_redact(f"{type(exc).__name__}: {exc}", url, secret))


def check_data_root(settings: Settings) -> Check:
    root = settings.data_root.expanduser()
    if not root.exists():
        return Check(
            "data-root",
            Status.SKIPPED,
            f"{root} does not exist yet; create it or set {ENV_PREFIX}DATA_ROOT",
        )
    if not root.is_dir():
        return Check("data-root", Status.FAIL, f"{root} is not a directory")
    try:
        # os.access ignores Windows ACLs, so writability is proven by writing.
        with tempfile.TemporaryFile(dir=root):
            pass
    except OSError as exc:
        return Check("data-root", Status.FAIL, _short(f"{root} is not writable: {exc.strerror or exc}"))
    return Check("data-root", Status.OK, str(root.resolve()))


def check_keys(settings: Settings) -> Check:
    if settings.key_dir is None:
        return Check("keys", Status.SKIPPED, f"{ENV_PREFIX}KEY_DIR not set")
    key_dir = settings.key_dir.expanduser()
    if not key_dir.is_dir():
        return Check("keys", Status.FAIL, f"{key_dir} is not a directory")
    root = repo_root()
    if root is not None and key_dir.resolve().is_relative_to(root):
        return Check("keys", Status.FAIL, f"{key_dir} is inside the checkout; keys live outside it")
    return Check("keys", Status.OK, str(key_dir.resolve()))


def check_shm(settings: Settings) -> Check:
    for name in (settings.shm_cmd, settings.shm_evt):
        problem = _shm_name_problem(name)
        if problem is not None:
            return Check("shm", Status.FAIL, f"{name!r}: {problem}")
    if settings.shm_cmd == settings.shm_evt:
        # The rings run in opposite directions; sharing one would echo commands back as events.
        return Check("shm", Status.FAIL, f"cmd and evt are both {settings.shm_cmd!r}")
    return Check(
        "shm",
        Status.OK,
        f"cmd={settings.shm_cmd} evt={settings.shm_evt} (segments not probed)",
    )


def _guarded(name: str, check: Callable[[], Check]) -> Check:
    try:
        return check()
    except Exception as exc:  # a broken check reports, it never aborts the run
        return Check(name, Status.FAIL, _short(f"{type(exc).__name__}: {exc}"))


def _config_problem(exc: ValidationError) -> str:
    # The rejected value is left out: it may be a secret.
    problems = (
        f"{ENV_PREFIX}{'_'.join(map(str, error['loc'])).upper()}: {error['msg']}"
        for error in exc.errors(include_url=False, include_input=False)
    )
    return _short("; ".join(problems))


def _redact(text: str, *secrets: str | None) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    return text


def _shm_name_problem(name: str) -> str | None:
    if not name:
        return "empty"
    if len(name) > 200:
        return "longer than 200 characters"
    if any(char in RESERVED_CHARS for char in name):
        return "contains a path or reserved character"
    if any(ord(char) < 32 for char in name):
        return "contains a control character"
    return None


def _short(text: str) -> str:
    flattened = " ".join(text.split())
    return flattened if len(flattened) <= MAX_DETAIL else flattened[: MAX_DETAIL - 3] + "..."
