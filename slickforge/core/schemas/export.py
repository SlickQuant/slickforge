"""JSON Schema export for the hub and MCP contracts (``slickforge schemas export``).

The files are generated artifacts, so the render is deterministic (sorted keys, LF) and
``--check`` compares a fresh render against what is on disk for CI.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from slickforge.core.schemas.artifacts import Assumption, EvidenceRef, Idea, RedLine, Signal
from slickforge.core.schemas.execution import ExecutionReport, Kill, Position, PositionSnapshot, RiskState
from slickforge.core.schemas.instrument import ContinuousFuture, Instrument
from slickforge.core.schemas.ledger import DecisionRecord, RecordMeta
from slickforge.core.schemas.portfolio import L2Clearance, TargetEntry, TargetPortfolio
from slickforge.core.schemas.public import PublicRecord, PublicSignal
from slickforge.core.schemas.risk import HedgeProposal, RiskAdvice

SCHEMAS: dict[str, type[BaseModel]] = {
    "assumption": Assumption,
    "continuous_future": ContinuousFuture,
    "decision_record": DecisionRecord,
    "evidence_ref": EvidenceRef,
    "execution_report": ExecutionReport,
    "hedge_proposal": HedgeProposal,
    "idea": Idea,
    "instrument": Instrument,
    "kill": Kill,
    "l2_clearance": L2Clearance,
    "position": Position,
    "position_snapshot": PositionSnapshot,
    "public_record": PublicRecord,
    "public_signal": PublicSignal,
    "record_meta": RecordMeta,
    "red_line": RedLine,
    "risk_advice": RiskAdvice,
    "risk_state": RiskState,
    "signal": Signal,
    "target_entry": TargetEntry,
    "target_portfolio": TargetPortfolio,
}

INDEX_NAME = "index.json"


class SchemaDrift(Exception):
    """Raised by ``--check`` when the files on disk are not a fresh render."""

    def __init__(self, stale: list[Path], orphans: list[Path]) -> None:
        super().__init__(f"{len(stale)} stale and {len(orphans)} orphaned schema file(s)")
        self.stale = stale
        self.orphans = orphans


def export_schemas(out: Path, *, check: bool = False) -> list[Path]:
    """Write every schema under ``out``. With ``check``, write nothing and raise on drift."""
    rendered = _render(out)
    if check:
        # Bytes, so CRLF drift counts.
        stale = [path for path, data in rendered.items() if not path.is_file() or path.read_bytes() != data]
        orphans = [path for path in out.glob("*.schema.json") if path not in rendered]
        if stale or orphans:
            raise SchemaDrift(sorted(stale), sorted(orphans))
        return []

    out.mkdir(parents=True, exist_ok=True)
    for path, data in rendered.items():
        path.write_bytes(data)
    return sorted(rendered)


def _render(out: Path) -> dict[Path, bytes]:
    files: dict[Path, bytes] = {}
    models: dict[str, dict[str, str]] = {}
    for name in sorted(SCHEMAS):
        model = SCHEMAS[name]
        schema = model.model_json_schema(mode="serialization")
        path = out / f"{name}.schema.json"
        files[path] = _encode(schema)
        models[model.__name__] = {
            "file": path.name,
            "sha256": hashlib.sha256(files[path]).hexdigest(),
        }
    index = {"version": 1, "generated_by": "slickforge schemas export", "models": models}
    files[out / INDEX_NAME] = _encode(index)
    return files


def _encode(value: dict[str, Any]) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")
