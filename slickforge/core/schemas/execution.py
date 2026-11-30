"""Execution artifacts returned by forge_bridge (docs/SLICK_TRADER_INTEGRATION.md)."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, FiniteFloat, StrictBool, model_validator

from slickforge.core.schemas.types import (
    ACCOUNT_MAX,
    Artifact,
    FrozenDict,
    FrozenMap,
    JsonId,
    JsonUint,
    Money,
    NonNegativeMoney,
    PositiveMoney,
    Sleeve,
    Text,
    UtcDatetime,
    WireInstrumentId,
)

KillScope = Literal["global", "account", "sleeve"]


class ExecutionReport(Artifact):
    target_id: JsonId
    sleeve: Sleeve
    instrument: WireInstrumentId
    client_order_id: str = Field(min_length=1, max_length=64)
    broker_id: str = Field(min_length=1, max_length=32)
    side: Literal["buy", "sell"]
    fill_qty: PositiveMoney
    fill_price: PositiveMoney
    fee: Money = Decimal(0)  # negative for a maker rebate
    journal_seq: JsonUint | None = None
    remaining_qty: NonNegativeMoney | None = None
    ts: UtcDatetime


class Position(Artifact):
    instrument: WireInstrumentId
    qty: Money
    avg_price: NonNegativeMoney
    realized_pnl: Money = Decimal(0)


class PositionSnapshot(Artifact):
    """Per sleeve, every 5s and on change; the input to reconciliation."""

    sleeve: Sleeve
    ts: UtcDatetime
    positions: tuple[Position, ...] = ()
    nav: Money | None = None
    cash: Money | None = None

    @model_validator(mode="after")
    def _one_row_per_instrument(self) -> PositionSnapshot:
        instruments = [position.instrument for position in self.positions]
        if len(set(instruments)) != len(instruments):
            raise ValueError("a position snapshot has one row per instrument")
        return self


class Kill(Artifact):
    """One tripped kill switch. Re-arming it takes a human (docs/RISK.md#kill-switch)."""

    scope: KillScope
    target: Sleeve | None = None  # sleeve or account
    reason: Text
    since: UtcDatetime

    @model_validator(mode="after")
    def _names_what_it_stops(self) -> Kill:
        if (self.scope == "global") != (self.target is None):
            raise ValueError("a sleeve or account kill names its target; a global kill names none")
        # is_killed compares names exactly, so a name no account can have would stop nothing.
        if self.scope == "account" and self.target is not None and len(self.target) > ACCOUNT_MAX:
            raise ValueError(f"account names have at most {ACCOUNT_MAX} characters")
        return self


class RiskState(Artifact):
    """Published every second. The gate's final check is that this state is fresh."""

    ts: UtcDatetime
    kills: tuple[Kill, ...] = ()
    reduce_only: FrozenMap[StrictBool] = Field(default_factory=FrozenDict)
    loss_pct_vs_hwm: FrozenMap[FiniteFloat] = Field(default_factory=FrozenDict)
    margin_use_pct: FiniteFloat | None = Field(default=None, ge=0.0)
    stale: StrictBool = False

    @model_validator(mode="after")
    def _one_kill_per_target(self) -> RiskState:
        keys = [(kill.scope, kill.target) for kill in self.kills]
        if len(set(keys)) != len(keys):
            raise ValueError("one kill per scope and target")
        return self

    @property
    def kill_switch(self) -> bool:
        """True while any kill is active, at any scope."""
        return bool(self.kills)

    def is_killed(self, *, sleeve: str, account: str) -> bool:
        """Whether a sleeve trading on an account is stopped by any active kill."""
        return any(
            kill.scope == "global"
            or (kill.scope == "sleeve" and kill.target == sleeve)
            or (kill.scope == "account" and kill.target == account)
            for kill in self.kills
        )
