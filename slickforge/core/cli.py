"""``slickforge`` command line entry point."""

from __future__ import annotations

import json
import platform
from typing import Annotated

import typer

from slickforge import __version__
from slickforge.core.doctor import Check, all_passed, run_doctor

app = typer.Typer(add_completion=False, no_args_is_help=True, help="SlickForge command line.")


@app.command()
def version() -> None:
    """Print the package version and interpreter."""
    typer.echo(f"slickforge {__version__} (python {platform.python_version()})")


@app.command()
def doctor(
    as_json: Annotated[bool, typer.Option("--json", help="Emit machine-readable JSON.")] = False,
    strict: Annotated[
        bool,
        typer.Option("--strict", help="Treat a skipped check (nothing provisioned yet) as a failure."),
    ] = False,
) -> None:
    """Check config, Postgres, the data root, the key directory and the shared-memory names."""
    checks = run_doctor()
    ok = all_passed(checks, strict=strict)
    if as_json:
        payload = {"ok": ok, "checks": [_as_dict(check) for check in checks]}
        typer.echo(json.dumps(payload, indent=2))
    else:
        _echo_table(checks)
    if not ok:
        raise typer.Exit(code=1)


def _echo_table(checks: list[Check]) -> None:
    width = max(len(check.name) for check in checks)
    for check in checks:
        typer.echo(f"{check.name:<{width}}  {check.status.value:<8}  {check.detail}")


def _as_dict(check: Check) -> dict[str, str]:
    return {"name": check.name, "status": check.status.value, "detail": check.detail}


def main() -> None:
    """Console-script entry point."""
    app(prog_name="slickforge")


if __name__ == "__main__":
    main()
