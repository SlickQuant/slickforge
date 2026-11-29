"""The pre-commit / CI guards: the ruff wall-clock ban and tools/check_generated.py."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# Every way a module can read the clock that the old AST script let through or crashed on.
WALL_CLOCK_READS = """\
﻿import datetime
import time
from datetime import date
from datetime import datetime as dt
from time import monotonic
from time import time as now

a = time.time()
b = dt.now()
c = date.today()
d = datetime.datetime.now()
e = time.localtime()
"""


def _run(*args: Path | str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *map(str, args)],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=REPO_ROOT,
        check=False,
    )


RUFF_BAN_ONLY = ("-m", "ruff", "check", "--no-cache", "--select", "TID251", "--output-format", "concise")


def _banned_lines(source: str, filename: str) -> set[int]:
    # stdin with a repo-relative name, so pyproject's per-file-ignores apply to it.
    result = _run(*RUFF_BAN_ONLY, "--stdin-filename", filename, "-", stdin=source)
    assert result.returncode in (0, 1), result.stderr
    return {int(line) for line in re.findall(r":(\d+):\d+: TID251", result.stdout)}


def test_wall_clock_ban_catches_aliased_and_module_reads() -> None:
    flagged = _banned_lines(WALL_CLOCK_READS, "slickforge/data/offender.py")

    assert flagged == {5, 6, 8, 9, 10, 11, 12}


def test_wall_clock_ban_applies_under_any_directory_name() -> None:
    assert _banned_lines(WALL_CLOCK_READS, "slickforge/rl/dist/var/build/offender.py")


def test_core_clock_is_the_one_exemption() -> None:
    assert _banned_lines(WALL_CLOCK_READS, "slickforge/core/clock.py") == set()


def _check_generated(root: Path) -> subprocess.CompletedProcess[str]:
    return _run(REPO_ROOT / "tools" / "check_generated.py", "--root", root)


def test_check_generated_is_a_no_op_until_the_spec_exists(tmp_path: Path) -> None:
    result = _check_generated(tmp_path)

    assert result.returncode == 0
    assert "WP1.1" in result.stdout


@pytest.mark.parametrize("present", ["bridge_spec/messages.yaml", "tools/gen_bridge.py"])
def test_check_generated_fails_when_half_set_up(tmp_path: Path, present: str) -> None:
    path = tmp_path / present
    path.parent.mkdir(parents=True)
    path.write_text("", encoding="utf-8")

    result = _check_generated(tmp_path)

    assert result.returncode == 1
    assert "half set up" in result.stdout


def test_check_generated_runs_the_generator_in_check_mode(tmp_path: Path) -> None:
    (tmp_path / "bridge_spec").mkdir()
    (tmp_path / "bridge_spec" / "messages.yaml").write_text("", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "gen_bridge.py").write_text(
        "import sys\nprint(sys.argv[1:])\nsys.exit(3)\n", encoding="utf-8"
    )

    result = _check_generated(tmp_path)

    assert result.returncode == 3, "the generator's exit code is passed through"
    assert "--check" in result.stdout
