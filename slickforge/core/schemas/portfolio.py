"""TargetPortfolio, the only artifact that turns research into orders.

Sent as TargetBegin, N x TargetEntry, TargetCommit over the bridge
(docs/SLICK_TRADER_INTEGRATION.md). Targets are absolute positions, so a resend cannot
double a trade. ``generation`` strictly increases per sleeve and account; an old target
replayed after a restart fails that comparison. ``target_id`` identifies the message.

L2 evidence travels with the target. A bare ``l2_checked`` flag can be forged by anything
able to write the command ring, so the clearance carries the risk report hash and the
bridge demands a signature over it.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, model_validator

from slickforge.core.fixed import to_fixed
from slickforge.core.schemas.types import (
    Account,
    Artifact,
    HashHex,
    JsonId,
    Money,
    NonEmptyStr,
    Sleeve,
    Uint32,
    UtcDatetime,
    WireInstrumentId,
)

ExecStyle = Literal["TWAP", "LIMIT_CHASE", "POV", "CLOSE_AUCTION", "ROLL"]


class TargetEntry(Artifact):
    instrument: WireInstrumentId
    broker_id: str = Field(min_length=1, max_length=32)
    target_qty: Money
    exec_style: ExecStyle = "TWAP"
    window_start: UtcDatetime
    window_end: UtcDatetime
    max_participation_bp: StrictInt = Field(default=100, ge=1, le=10_000)
    limit_band_bp: StrictInt = Field(default=50, ge=1, le=5_000)
    # Legs that hedge each other share a nonzero group and are worked in lockstep.
    hedge_group: Uint32 = 0
    max_leg_imbalance_bp: StrictInt | None = Field(default=None, ge=1, le=10_000)  # 0 on the wire

    @model_validator(mode="after")
    def _wire_ready(self) -> TargetEntry:
        if self.window_end <= self.window_start:
            raise ValueError("window_end must be after window_start")
        if (self.hedge_group == 0) != (self.max_leg_imbalance_bp is None):
            raise ValueError("max_leg_imbalance_bp is set exactly when hedge_group is")
        try:
            to_fixed(self.target_qty, exact=True)
        except (OverflowError, ValueError) as exc:
            raise ValueError(f"target_qty is not wire-representable: {exc}") from exc
        return self


class L2Clearance(Artifact):
    """Evidence that deterministic L2 ran on this exact target."""

    checked: StrictBool
    report_hash: HashHex
    signed_by: NonEmptyStr | None = None
    signature: NonEmptyStr | None = None

    @property
    def is_attested(self) -> bool:
        return self.checked and self.signature is not None and self.signed_by is not None


class TargetPortfolio(Artifact):
    sleeve: Sleeve
    account: Account
    generation: JsonId
    target_id: JsonId
    as_of: UtcDatetime
    valid_until: UtcDatetime
    entries: tuple[TargetEntry, ...] = Field(min_length=1)
    data_snapshot_id: HashHex | None = None
    l2: L2Clearance | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> TargetPortfolio:
        if self.valid_until <= self.as_of:
            raise ValueError("valid_until must be after as_of")
        seen: set[str] = set()
        groups: dict[int, list[TargetEntry]] = {}
        for entry in self.entries:
            if entry.instrument in seen:
                raise ValueError(f"{entry.instrument} appears twice in one target")
            seen.add(entry.instrument)
            if entry.hedge_group:
                groups.setdefault(entry.hedge_group, []).append(entry)
        for group, legs in groups.items():
            if len(legs) < 2:
                raise ValueError(f"hedge_group {group} has one leg; a hedge needs at least two")
            if len({(leg.max_leg_imbalance_bp, leg.window_start, leg.window_end) for leg in legs}) > 1:
                raise ValueError(f"hedge_group {group} legs must share the imbalance bound and window")
        return self

    @property
    def gross_exposure(self) -> Decimal:
        """Sum of absolute target quantities in instrument units, not notional."""
        return sum((abs(entry.target_qty) for entry in self.entries), start=Decimal(0))
