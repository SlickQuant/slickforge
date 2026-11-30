"""Typed research artifacts: EvidenceRef, Assumption, RedLine, Idea, Signal.

Matches docs/AGENTS.md. Ideas are immutable and revised by writing a new record with
``revision_of`` set. A Signal carries its scoring identity and scoring contract, so a
model or prompt change starts a new score series and leaves the old one intact.
"""

from __future__ import annotations

import re
from decimal import Decimal
from itertools import pairwise
from typing import Literal

from pydantic import Field, FiniteFloat, StrictInt, model_validator

from slickforge.core.schemas.types import (
    Artifact,
    FrozenDict,
    FrozenJsonObject,
    HashHex,
    InstrumentId,
    NonEmptyStr,
    PositiveMoney,
    ScoringContract,
    Summary,
    Text,
    UtcDatetime,
)

Direction = Literal["long", "short", "flat", "abstain"]
SignalDirection = Literal["long", "short", "abstain"]
EntryRule = Literal["next_close", "next_open"]
PredictedEvent = Literal["excess_return_positive"]
InfoGrade = Literal["A", "B", "C"]
AssumptionStatus = Literal["holds", "weakening", "damaged", "broken"]
RedLineStatus = Literal["armed", "triggered", "cleared"]

_SENTENCE_START = re.compile(r"[A-Z0-9\"'(\[]")
# "U.S.", "e.g." and these end in a period without ending a sentence.
_ABBREVIATION = re.compile(
    r"[\"'(\[]*(?:(?:[A-Za-z]\.)+|(?:Inc|Corp|Co|Ltd|vs|No|St|Mr|Mrs|Ms|Dr|approx|est)\.)"
)


def _sentence_count(text: str) -> int:
    return 1 + sum(
        word[-1] in ".!?" and bool(_SENTENCE_START.match(following)) and not _ABBREVIATION.fullmatch(word)
        for word, following in pairwise(text.split())
    )


def check_call_fields(
    *,
    direction: SignalDirection,
    score: float,
    confidence: float | None,
    stop: Decimal | None,
    target: Decimal | None,
    instrument: str,
    benchmark: str | None,
) -> None:
    """Rules shared by Signal and its public view."""
    if benchmark == instrument:
        raise ValueError("a signal benchmarked against itself always settles at zero")
    if direction == "abstain":
        if confidence is not None:
            raise ValueError("an abstain has no confidence; it is left out of calibration")
        if stop is not None or target is not None:
            raise ValueError("an abstain has no stop or target")
        if score != 0:
            raise ValueError("an abstain has a score of 0")
        return
    if confidence is None:
        raise ValueError("a scored signal needs a calibrated confidence")
    if score < 0 if direction == "long" else score > 0:
        raise ValueError(f"score {score} points against a {direction} signal")


class EvidenceRef(Artifact):
    """Provenance for one tool result. Claims in an Idea cite these ids."""

    id: str = Field(min_length=1, max_length=32)
    tool: NonEmptyStr
    vendor: str | None = None
    as_of: UtcDatetime
    arguments: FrozenJsonObject = Field(default_factory=FrozenDict)
    data_snapshot_id: HashHex | None = None


class Assumption(Artifact):
    statement: Text
    status: AssumptionStatus = "holds"
    evidence: tuple[str, ...] = ()
    last_checked: UtcDatetime | None = None


class RedLine(Artifact):
    """A condition with an action committed before the condition exists."""

    condition: Text
    action: Text
    status: RedLineStatus = "armed"
    triggered_at: UtcDatetime | None = None

    @model_validator(mode="after")
    def _triggered_needs_a_time(self) -> RedLine:
        if self.status == "triggered" and self.triggered_at is None:
            raise ValueError("a triggered red line needs triggered_at")
        return self


class Idea(Artifact):
    id: str = Field(min_length=1, max_length=64)
    desk: str = Field(min_length=1, max_length=64)
    agent_version: str = Field(min_length=1, max_length=64)
    revision_of: str | None = None
    as_of: UtcDatetime
    summary: Summary
    thesis: Text
    instruments: tuple[InstrumentId, ...] = Field(min_length=1)
    direction: Direction
    horizon_days: StrictInt = Field(ge=1, le=3650)
    catalysts: tuple[str, ...] = ()
    assumptions: tuple[Assumption, ...] = ()
    red_lines: tuple[RedLine, ...] = ()
    info_grade: InfoGrade
    evidence: tuple[EvidenceRef, ...] = ()
    # The isotonic map can move confidence either way: up for an underconfident model.
    confidence_raw: FiniteFloat = Field(ge=0.0, le=1.0)
    confidence: FiniteFloat = Field(ge=0.0, le=1.0)
    invalidation: Text
    model_ids: tuple[str, ...] = Field(min_length=1)
    prompt_hash: HashHex
    data_snapshot_id: HashHex

    @model_validator(mode="after")
    def _thesis_is_short(self) -> Idea:
        sentences = _sentence_count(self.thesis)
        if sentences > 5:
            raise ValueError(f"thesis is {sentences} sentences; the limit is 5")
        return self


class Signal(Artifact):
    """A scored, dated claim about one instrument, settled under ``scoring_contract``.

    ``entry``, ``benchmark``, ``predicted_event`` and ``scoring_contract`` have no defaults:
    settlement depends on each, so a producer states them, and ``benchmark=None``
    (absolute return) has to be written out.
    """

    id: str = Field(min_length=1, max_length=64)
    idea_id: str | None = None
    source: str = Field(min_length=1, max_length=64)
    identity: str = Field(min_length=1, max_length=256)
    as_of: UtcDatetime
    expires: UtcDatetime
    instrument: InstrumentId
    score: FiniteFloat = Field(ge=-1.0, le=1.0)
    direction: SignalDirection
    horizon_sessions: StrictInt = Field(ge=1, le=5000)
    entry: EntryRule
    benchmark: InstrumentId | None
    predicted_event: PredictedEvent
    scoring_contract: ScoringContract
    ref_price: PositiveMoney  # internal only, never published
    stop: PositiveMoney | None = None
    target: PositiveMoney | None = None
    confidence: FiniteFloat | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _settleable(self) -> Signal:
        if self.expires <= self.as_of:
            raise ValueError("signal expires before it is published")
        check_call_fields(
            direction=self.direction,
            score=self.score,
            confidence=self.confidence,
            stop=self.stop,
            target=self.target,
            instrument=self.instrument,
            benchmark=self.benchmark,
        )
        return self
