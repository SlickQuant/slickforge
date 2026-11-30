"""pydantic artifact schemas.

Every artifact that reaches the ledger, the bridge or a customer is defined here once.
``docs/IMPLEMENTATION_PLAN.md`` WP0.2.
"""

from __future__ import annotations

from slickforge.core.schemas.artifacts import (
    Assumption,
    AssumptionStatus,
    Direction,
    EntryRule,
    EvidenceRef,
    Idea,
    InfoGrade,
    PredictedEvent,
    RedLine,
    RedLineStatus,
    Signal,
    SignalDirection,
)
from slickforge.core.schemas.execution import (
    ExecutionReport,
    Kill,
    KillScope,
    Position,
    PositionSnapshot,
    RiskState,
)
from slickforge.core.schemas.instrument import AssetClass, ContinuousFuture, Instrument
from slickforge.core.schemas.ledger import PAYLOAD_MODELS, DecisionRecord, RecordKind, RecordMeta
from slickforge.core.schemas.portfolio import ExecStyle, L2Clearance, TargetEntry, TargetPortfolio
from slickforge.core.schemas.public import PublicRecord, PublicSignal, RiskLabel
from slickforge.core.schemas.risk import HedgeProposal, RiskAdvice
from slickforge.core.schemas.types import FrozenDict

__all__ = [
    "PAYLOAD_MODELS",
    "AssetClass",
    "Assumption",
    "AssumptionStatus",
    "ContinuousFuture",
    "DecisionRecord",
    "Direction",
    "EntryRule",
    "EvidenceRef",
    "ExecStyle",
    "ExecutionReport",
    "FrozenDict",
    "HedgeProposal",
    "Idea",
    "InfoGrade",
    "Instrument",
    "Kill",
    "KillScope",
    "L2Clearance",
    "Position",
    "PositionSnapshot",
    "PredictedEvent",
    "PublicRecord",
    "PublicSignal",
    "RecordKind",
    "RecordMeta",
    "RedLine",
    "RedLineStatus",
    "RiskAdvice",
    "RiskLabel",
    "RiskState",
    "Signal",
    "SignalDirection",
    "TargetEntry",
    "TargetPortfolio",
]
