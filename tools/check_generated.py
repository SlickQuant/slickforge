#!/usr/bin/env python3
"""Verify generated bridge code against ``bridge_spec/messages.yaml`` (WP1.1).

A no-op until both the spec and the generator exist, so it can live in pre-commit and
CI from day one. Once one of them exists the other must too, so a moved or renamed
file can't switch the check off.

    python tools/check_generated.py [--root DIR]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SPEC = Path("bridge_spec") / "messages.yaml"
GENERATOR = Path("tools") / "gen_bridge.py"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail if generated bridge code is stale.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    root: Path = parser.parse_args(argv).root
    spec, generator = root / SPEC, root / GENERATOR
    if not spec.exists() and not generator.exists():
        print("no generated bridge code yet (WP1.1)")
        return 0
    missing = [str(path) for path in (spec, generator) if not path.exists()]
    if missing:
        print(f"bridge codegen is half set up, missing: {', '.join(missing)}")
        return 1
    return subprocess.call([sys.executable, str(generator), "--check"], cwd=root)


if __name__ == "__main__":
    sys.exit(main())
