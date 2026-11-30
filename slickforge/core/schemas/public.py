"""What leaves the core for customers: PublicSignal and PublicRecord (docs/SIGNAL_PRODUCT.md).

PublicSignal is the price-free projection of a Signal. ``ref_price``, ``stop`` and ``target``
appear only for a venue whose license covers display, which ``public_view`` (WP4.2) decides.
PublicRecord adds the public chain: the publication key signs it, a salted commitment is the
only link to the internal ledger, and each minute batch carries an RFC 3161 token. A customer
can then verify a call without seeing internal records.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, FiniteFloat, StrictInt, model_validator

from slickforge.core.schemas.artifacts import (
    EntryRule,
    PredictedEvent,
    SignalDirection,
    check_call_fields,
)
from slickforge.core.schemas.types import (
    Artifact,
    HashHex,
    InstrumentId,
    JsonId,
    NonEmptyStr,
    PositiveMoney,
    ScoringContract,
    Summary,
    Text,
    UtcDatetime,
)

RiskLabel = Literal["low", "medium", "high"]
# Everything else is signed: a field added later is covered unless it is listed here.
PUBLIC_DERIVED_FIELDS = frozenset({"signature", "batch_proof", "timestamp_token"})


class PublicSignal(Artifact):
    """Everything a customer needs to read a call and settle it, and no vendor prices."""

    record_id: str = Field(min_length=1, max_length=64)
    product: str = Field(min_length=1, max_length=64)
    published_at: UtcDatetime
    instrument: InstrumentId
    direction: SignalDirection
    score: FiniteFloat = Field(ge=-1.0, le=1.0)
    horizon_sessions: StrictInt = Field(ge=1, le=5000)
    entry: EntryRule
    benchmark: InstrumentId | None
    predicted_event: PredictedEvent
    scoring_contract: ScoringContract
    confidence: FiniteFloat | None = Field(default=None, ge=0.0, le=1.0)
    invalidation: Text  # stated as a percentage from the entry, never a price level
    risk_label: RiskLabel
    summary: Summary
    idea_url: str | None = Field(default=None, max_length=512, pattern=r"^https://")
    disclaimer_id: str = Field(min_length=1, max_length=32)
    # Only for a venue with a display license (licenses.display); absent by default.
    ref_price: PositiveMoney | None = None
    stop: PositiveMoney | None = None
    target: PositiveMoney | None = None

    @model_validator(mode="after")
    def _settleable(self) -> PublicSignal:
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


class PublicRecord(PublicSignal):
    """A PublicSignal on the public chain. Flat, so the served JSON is this record."""

    public_seq: JsonId
    public_prev_hash: HashHex | None
    internal_commitment: HashHex  # H(internal_record_hash || salt); the salt stays in the core
    signer_key_id: NonEmptyStr
    # Derived after the body is fixed, so outside it: the publication-key signature, then
    # the minute batch's Merkle path and its RFC 3161 token.
    signature: NonEmptyStr | None = None
    batch_proof: tuple[HashHex, ...] = ()
    timestamp_token: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _chained(self) -> PublicRecord:
        if (self.public_seq == 1) != (self.public_prev_hash is None):
            raise ValueError("only public_seq 1 has no public_prev_hash")
        return self

    def unsigned_body(self) -> dict[str, Any]:
        """Exactly the structure the publication key signs."""
        return self.model_dump(mode="json", exclude=set(PUBLIC_DERIVED_FIELDS))
