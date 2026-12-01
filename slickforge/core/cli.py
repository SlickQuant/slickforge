"""``slickforge`` command line entry point."""

from __future__ import annotations

import asyncio
import json
import platform
import sys
from collections.abc import Coroutine, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, NoReturn

import psycopg
import typer

from slickforge import __version__
from slickforge.core.config import Settings
from slickforge.core.doctor import Check, all_passed, database_problem, run_doctor
from slickforge.core.keys import KeyFormatError, VerifyKey, load_verify_keys
from slickforge.core.ledger import (
    PostgresLedgerStore,
    StoredRecord,
    VerifyReport,
    inclusion_proof,
    merkle_root,
    verify_range,
)
from slickforge.core.schemas.export import SCHEMAS, SchemaDrift, export_schemas

app = typer.Typer(add_completion=False, no_args_is_help=True, help="SlickForge command line.")
schemas_app = typer.Typer(add_completion=False, no_args_is_help=True, help="Artifact schemas.")
ledger_app = typer.Typer(add_completion=False, no_args_is_help=True, help="Ledger verification.")
app.add_typer(schemas_app, name="schemas")
app.add_typer(ledger_app, name="ledger")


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


@schemas_app.command("export")
def schemas_export(
    out: Annotated[Path, typer.Option("--out", help="Directory for the *.schema.json files.")] = Path(
        "schemas"
    ),
    check: Annotated[
        bool, typer.Option("--check", help="Fail if the files on disk are not a fresh render.")
    ] = False,
) -> None:
    """Write JSON Schema for every artifact, or verify the committed copies with --check."""
    try:
        written = export_schemas(out, check=check)
    except SchemaDrift as drift:
        for label, paths in (("stale", drift.stale), ("orphaned, delete", drift.orphans)):
            for path in paths:
                typer.echo(f"{label}: {path.as_posix()}", err=True)
        raise typer.Exit(code=1) from drift
    if check:
        typer.echo(f"{len(SCHEMAS)} artifacts are current")
        return
    for path in written:
        typer.echo(path.as_posix())


@ledger_app.command("verify")
def ledger_verify(
    from_seq: Annotated[
        int | None, typer.Option("--from", min=1, help="First seq to check. Default: 1.")
    ] = None,
    to_seq: Annotated[
        int | None, typer.Option("--to", min=1, help="Last seq to check. Default: the tail.")
    ] = None,
    key_dir: Annotated[
        Path | None, typer.Option("--key-dir", help="Directory holding the trusted *.pub keys.")
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Emit machine-readable JSON.")] = False,
) -> None:
    """Recompute the chain from the stored bytes and check every signature."""
    dsn = _require_database()
    trusted = _trusted_keys(key_dir)
    report = _run(_verify(dsn, trusted, from_seq, to_seq), dsn)
    if as_json:
        typer.echo(json.dumps(_report_dict(report), indent=2))
    else:
        for problem in report.problems:
            typer.echo(f"seq {problem.seq}: {problem.kind}: {problem.detail}")
        verdict = "ok" if report.ok else "FAILED"
        typer.echo(f"{verdict}: {report.checked} record(s), seq {report.first_seq}..{report.last_seq}")
    if not report.ok:
        raise typer.Exit(code=1)


@ledger_app.command("merkle")
def ledger_merkle(
    day: Annotated[
        datetime, typer.Option("--date", formats=["%Y-%m-%d"], help="UTC day of written_at, as YYYY-MM-DD.")
    ],
    prove: Annotated[
        int | None, typer.Option("--prove", help="Also emit an inclusion proof for this seq.")
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Emit machine-readable JSON.")] = False,
) -> None:
    """Daily Merkle root over the records written on one UTC day."""
    dsn = _require_database()
    start = day.replace(tzinfo=UTC)
    payload = _run(_merkle(dsn, start, start + timedelta(days=1), prove), dsn)
    if as_json:
        typer.echo(json.dumps(payload, indent=2))
    elif payload["ok"]:
        typer.echo(
            f"root {payload['root']} over {payload['records']} record(s), "
            f"seq {payload['first_seq']}..{payload['last_seq']}"
        )
        if "proof" in payload:
            typer.echo(json.dumps(payload["proof"], indent=2))
    else:
        typer.echo(str(payload["reason"]), err=True)
    if not payload["ok"]:
        raise typer.Exit(code=1)


def _unusable(message: str) -> NoReturn:
    """Exit 2: the check could not run. Exit 1 is kept for a chain that fails it."""
    typer.echo(message, err=True)
    raise typer.Exit(code=2)


def _run[T](task: Coroutine[Any, Any, T], dsn: str) -> T:
    # psycopg's async mode refuses the Proactor loop, the default on Windows.
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    try:
        return asyncio.run(task, loop_factory=factory)
    except psycopg.Error as exc:
        _unusable(f"database: {database_problem(exc, dsn)}")


def _require_database() -> str:
    dsn = Settings().database_url
    if not dsn:
        _unusable("SLICKFORGE_DATABASE_URL is not set")
    return dsn


def _trusted_keys(key_dir: Path | None) -> dict[str, VerifyKey]:
    directory = key_dir if key_dir is not None else Settings().key_dir
    if directory is None:
        _unusable("no key directory: set SLICKFORGE_KEY_DIR or pass --key-dir")
    directory = directory.expanduser()
    try:
        trusted = load_verify_keys(directory)
    except KeyFormatError as exc:
        _unusable(str(exc))
    if not trusted:
        _unusable(f"no *.pub keys in {directory}")
    return trusted


async def _verify(
    dsn: str, trusted: dict[str, VerifyKey], start: int | None, end: int | None
) -> VerifyReport:
    store = await PostgresLedgerStore.connect(dsn)
    try:
        return await verify_range(store, trusted=trusted, start=start, end=end)
    finally:
        await store.close()


async def _merkle(dsn: str, start: datetime, end: datetime, prove: int | None) -> dict[str, Any]:
    store = await PostgresLedgerStore.connect(dsn)
    try:
        records = await store.read_written_between(start, end)
    finally:
        await store.close()
    if not records:
        return {
            "ok": False,
            "reason": f"no records written between {start.isoformat()} and {end.isoformat()}",
        }
    return _merkle_payload(records, prove)


def _merkle_payload(records: Sequence[StoredRecord], prove: int | None) -> dict[str, Any]:
    altered = [record.seq for record in records if not record.hash_ok]
    if altered:  # a root over a body_hash column would vouch for bytes nobody signed
        return {"ok": False, "reason": f"stored bytes do not hash to body_hash at seq {altered}"}
    hashes = [record.body_hash for record in records]
    payload: dict[str, Any] = {
        "ok": True,
        "root": merkle_root(hashes),
        "records": len(records),
        "first_seq": records[0].seq,
        "last_seq": records[-1].seq,
    }
    if prove is not None:
        index = next((position for position, record in enumerate(records) if record.seq == prove), None)
        if index is None:
            return {"ok": False, "reason": f"seq {prove} was not written that day"}
        steps = [{"sibling": step.sibling, "side": step.side} for step in inclusion_proof(hashes, index)]
        payload["proof"] = {"seq": prove, "steps": steps}
    return payload


def _report_dict(report: VerifyReport) -> dict[str, Any]:
    return {
        "ok": report.ok,
        "checked": report.checked,
        "first_seq": report.first_seq,
        "last_seq": report.last_seq,
        "problems": [
            {"seq": problem.seq, "kind": problem.kind, "detail": problem.detail}
            for problem in report.problems
        ],
    }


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
