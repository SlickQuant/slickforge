"""One instrument model for every asset class (docs/INSTRUMENTS_AND_DATA.md).

Asset-specific fields stay optional and are validated per class, so adding futures back
in v2 does not change the schema.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictInt, model_validator

from slickforge.core.schemas.types import (
    Artifact,
    Currency,
    InstrumentId,
    NonNegativeMoney,
    PositiveMoney,
)

AssetClass = Literal["EQUITY", "ETF", "FUTURE", "OPTION", "FX_SPOT", "CRYPTO_SPOT", "CRYPTO_PERP"]

# The tag in front of an instrument id is a stable shorthand, not the asset class name
# (docs/INSTRUMENTS_AND_DATA.md shows EQ:ARCA:SPY for an ETF). This map is the contract.
_ID_TAGS: dict[str, frozenset[str]] = {
    "EQUITY": frozenset({"EQ"}),
    "ETF": frozenset({"EQ", "ETF"}),
    "FUTURE": frozenset({"FUT"}),
    "OPTION": frozenset({"OPT"}),
    "FX_SPOT": frozenset({"FX"}),
    "CRYPTO_SPOT": frozenset({"CRP"}),
    "CRYPTO_PERP": frozenset({"PERP"}),
}

# The classes each optional field belongs to. A field not listed fits any class.
_FIELD_CLASSES: dict[str, frozenset[str]] = {
    "underlying": frozenset({"OPTION", "FUTURE", "CRYPTO_PERP"}),
    "expiry": frozenset({"OPTION", "FUTURE"}),
    "strike": frozenset({"OPTION"}),
    "right": frozenset({"OPTION"}),
    "first_notice": frozenset({"FUTURE"}),
    "last_trade": frozenset({"OPTION", "FUTURE"}),
    "fx_base": frozenset({"FX_SPOT"}),
    "fx_quote": frozenset({"FX_SPOT"}),
    "pip": frozenset({"FX_SPOT"}),
    "funding_model": frozenset({"CRYPTO_PERP"}),
}


class Instrument(Artifact):
    id: InstrumentId
    asset_class: AssetClass
    venue: str = Field(min_length=1, max_length=32)
    broker_id: str = Field(min_length=1, max_length=32)
    currency: Currency
    multiplier: PositiveMoney = Decimal(1)
    tick_size: PositiveMoney
    lot_size: PositiveMoney
    min_qty: NonNegativeMoney = Decimal(0)
    calendar: str = Field(min_length=1, max_length=32)
    underlying: str | None = Field(default=None, min_length=1, max_length=64)
    expiry: date | None = None
    strike: PositiveMoney | None = None
    right: Literal["C", "P"] | None = None
    settlement: Literal["cash", "physical"] | None = None
    first_notice: date | None = None
    last_trade: date | None = None
    fx_base: Currency | None = None
    fx_quote: Currency | None = None
    pip: PositiveMoney | None = None
    margin_model: str | None = None
    funding_model: str | None = None

    @model_validator(mode="after")
    def _per_asset_class(self) -> Instrument:
        tag = self.id.split(":", 1)[0]
        if tag not in _ID_TAGS[self.asset_class]:
            allowed = ", ".join(sorted(_ID_TAGS[self.asset_class]))
            raise ValueError(f"{self.asset_class} ids start with {allowed}, not {tag!r}")

        # first_notice and last_trade come in either order: CL and NG stop trading first.
        match self.asset_class:
            case "OPTION":
                self._require("underlying", "expiry", "strike", "right")
                self._require_multiplier()
            case "FUTURE":
                if self.expiry is None and self.last_trade is None:
                    raise ValueError("a future needs expiry or last_trade")
                self._require_multiplier()
            case "FX_SPOT":
                self._require("fx_base", "fx_quote", "pip")
            case "CRYPTO_PERP":
                self._require("underlying", "funding_model")

        self._forbid(*(name for name, classes in _FIELD_CLASSES.items() if self.asset_class not in classes))
        return self

    def _require_multiplier(self) -> None:
        # The default of 1 would understate a standard option's notional 100 times.
        if "multiplier" not in self.model_fields_set:
            raise ValueError(f"{self.asset_class} needs an explicit multiplier")

    def _require(self, *names: str) -> None:
        missing = [name for name in names if getattr(self, name) is None]
        if missing:
            raise ValueError(f"{self.asset_class} needs {', '.join(missing)}")

    def _forbid(self, *names: str) -> None:
        present = [name for name in names if getattr(self, name) is not None]
        if present:
            raise ValueError(f"{self.asset_class} must not set {', '.join(present)}")


class ContinuousFuture(Artifact):
    """A synthetic series for features and research only; orders name a real contract."""

    root: str = Field(min_length=1, max_length=16)
    venue: str = Field(min_length=1, max_length=32)
    roll_rule: Literal["open_interest", "days_before_first_notice", "days_before_last_trade"]
    roll_days: StrictInt = Field(default=0, ge=0, le=60)
    adjustment: Literal["back_ratio", "back_diff", "none"]
