"""RiskAdvice: what the L3 committee is allowed to say (docs/RISK.md).

The committee can only shrink the book. A scale factor above 1 is a schema error, not a
clamp, so a prompt injection or a model slip fails to parse instead of adding risk.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, FiniteFloat

from slickforge.core.schemas.types import (
    Artifact,
    FrozenDict,
    FrozenMap,
    InstrumentId,
    PositiveMoney,
    Text,
    UtcDatetime,
)

# The committee cannot add risk: a factor above 1 does not parse.
ScaleFactor = Annotated[FiniteFloat, Field(gt=0, le=1)]


class HedgeProposal(Artifact):
    instrument: InstrumentId
    side: Literal["buy", "sell"]
    notional: PositiveMoney
    rationale: Text
    kind: Literal["option", "future", "etf", "cash", "fx"] | None = None


class RiskAdvice(Artifact):
    as_of: UtcDatetime
    scale: FrozenMap[ScaleFactor] = Field(default_factory=FrozenDict)
    veto: tuple[InstrumentId, ...] = ()
    hedges: tuple[HedgeProposal, ...] = ()
    rationale: Text
    model_ids: tuple[str, ...] = ()
