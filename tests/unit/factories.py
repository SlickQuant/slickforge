"""Builders for valid artifacts, so each test only states the one thing it changes."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from slickforge.core.schemas import (
    Assumption,
    DecisionRecord,
    EvidenceRef,
    ExecutionReport,
    Idea,
    Instrument,
    Kill,
    L2Clearance,
    Position,
    PositionSnapshot,
    PublicRecord,
    PublicSignal,
    RecordMeta,
    RedLine,
    RiskAdvice,
    RiskState,
    Signal,
    TargetEntry,
    TargetPortfolio,
)

NOW = datetime(2026, 12, 1, 21, 15, tzinfo=UTC)
LATER = datetime(2026, 12, 1, 21, 45, tzinfo=UTC)
LATER2 = datetime(2026, 12, 1, 22, 15, tzinfo=UTC)
HASH = "a" * 64


def instrument(**over: Any) -> Instrument:
    base: dict[str, Any] = {
        "id": "EQ:ARCA:SPY",
        "asset_class": "ETF",
        "venue": "ARCA",
        "broker_id": "ALPACA",
        "currency": "USD",
        "tick_size": Decimal("0.01"),
        "lot_size": Decimal("1"),
        "calendar": "XNYS",
    }
    return Instrument(**{**base, **over})


def option_instrument(**over: Any) -> Instrument:
    base: dict[str, Any] = {
        "id": "OPT:OPRA:SPY261218C00580000",
        "asset_class": "OPTION",
        "venue": "OPRA",
        "broker_id": "ALPACA",
        "currency": "USD",
        "tick_size": Decimal("0.01"),
        "lot_size": Decimal("1"),
        "multiplier": Decimal("100"),
        "calendar": "XNYS",
        "underlying": "EQ:ARCA:SPY",
        "expiry": date(2026, 12, 18),
        "strike": Decimal("580"),
        "right": "C",
        "settlement": "physical",
    }
    return instrument(**{**base, **over})


def future_instrument(**over: Any) -> Instrument:
    base: dict[str, Any] = {
        "id": "FUT:NYMEX:CLF7",
        "asset_class": "FUTURE",
        "venue": "NYMEX",
        "broker_id": "IBKR",
        "multiplier": Decimal("1000"),
        "calendar": "CMES",
        "first_notice": date(2026, 12, 23),
        "last_trade": date(2026, 12, 21),
    }
    return instrument(**{**base, **over})


def perp_instrument(**over: Any) -> Instrument:
    base: dict[str, Any] = {
        "id": "PERP:HYPERLIQUID:BTC",
        "asset_class": "CRYPTO_PERP",
        "venue": "HYPERLIQUID",
        "broker_id": "HYPERLIQUID",
        "calendar": "24x7",
        "underlying": "BTC",
        "funding_model": "hourly",
    }
    return instrument(**{**base, **over})


def fx_instrument(**over: Any) -> Instrument:
    base: dict[str, Any] = {
        "id": "FX:OANDA:EUR_USD",
        "asset_class": "FX_SPOT",
        "venue": "OANDA",
        "broker_id": "OANDA",
        "currency": "USD",
        "tick_size": Decimal("0.00001"),
        "lot_size": Decimal("1"),
        "calendar": "24x5",
        "fx_base": "EUR",
        "fx_quote": "USD",
        "pip": Decimal("0.0001"),
    }
    return instrument(**{**base, **over})


def evidence(**over: Any) -> EvidenceRef:
    base: dict[str, Any] = {
        "id": "e1",
        "tool": "price_history",
        "vendor": "alpaca",
        "as_of": NOW,
        "arguments": {"symbol": "SPY", "window": "1y"},
    }
    return EvidenceRef(**{**base, **over})


def idea(**over: Any) -> Idea:
    base: dict[str, Any] = {
        "id": "idea_01",
        "desk": "equity_value",
        "agent_version": "evc@3",
        "as_of": NOW,
        "summary": "Cash generation covers the dividend twice over.",
        "thesis": "Free cash flow covers the dividend. The multiple is below its five-year median.",
        "instruments": ["EQ:ARCA:SPY"],
        "direction": "long",
        "horizon_days": 60,
        "catalysts": ["Q4 earnings"],
        "assumptions": [Assumption(statement="FCF stays above 2bn")],
        "red_lines": [RedLine(condition="close below 400", action="cut the sleeve weight by half")],
        "info_grade": "A",
        "evidence": [evidence()],
        "confidence_raw": 0.7,
        "confidence": 0.62,
        "invalidation": "Two quarters of negative free cash flow.",
        "model_ids": ["claude-sonnet-5-5"],
        "prompt_hash": HASH,
        "data_snapshot_id": "b" * 64,
    }
    return Idea(**{**base, **over})


def signal(**over: Any) -> Signal:
    base: dict[str, Any] = {
        "id": "sig_01",
        "idea_id": "idea_01",
        "source": "equity_value",
        "identity": "evc@3|claude-sonnet-5-5|prompt:abc|skills:def",
        "as_of": NOW,
        "expires": LATER,
        "instrument": "EQ:ARCA:SPY",
        "score": 0.42,
        "direction": "long",
        "horizon_sessions": 20,
        "entry": "next_open",
        "benchmark": None,
        "predicted_event": "excess_return_positive",
        "scoring_contract": "settle-v1",
        "ref_price": Decimal("580.15"),
        "stop": Decimal("540"),
        "target": Decimal("640"),
        "confidence": 0.58,
    }
    return Signal(**{**base, **over})


def abstain_signal(**over: Any) -> Signal:
    base: dict[str, Any] = {
        "direction": "abstain",
        "score": 0.0,
        "confidence": None,
        "stop": None,
        "target": None,
    }
    return signal(**{**base, **over})


def target_entry(**over: Any) -> TargetEntry:
    base: dict[str, Any] = {
        "instrument": "EQ:ARCA:SPY",
        "broker_id": "ALPACA",
        "target_qty": Decimal("100"),
        "exec_style": "TWAP",
        "window_start": NOW,
        "window_end": LATER,
    }
    return TargetEntry(**{**base, **over})


def hedge_leg(**over: Any) -> TargetEntry:
    base: dict[str, Any] = {"hedge_group": 1, "max_leg_imbalance_bp": 200}
    return target_entry(**{**base, **over})


def target(**over: Any) -> TargetPortfolio:
    base: dict[str, Any] = {
        "sleeve": "rl_multi_daily",
        "account": "alpaca-paper",
        "generation": 7,
        "target_id": 1001,
        "as_of": NOW,
        "valid_until": LATER,
        "entries": [target_entry()],
        "l2": L2Clearance(checked=True, report_hash="c" * 64),
    }
    return TargetPortfolio(**{**base, **over})


def execution_report(**over: Any) -> ExecutionReport:
    base: dict[str, Any] = {
        "target_id": 1001,
        "sleeve": "rl_multi_daily",
        "instrument": "EQ:ARCA:SPY",
        "client_order_id": "forge_rl_multi_daily_7_1",
        "broker_id": "ALPACA",
        "side": "buy",
        "fill_qty": Decimal("40"),
        "fill_price": Decimal("580.20"),
        "fee": Decimal("0.35"),
        "ts": LATER,
    }
    return ExecutionReport(**{**base, **over})


def position_snapshot(**over: Any) -> PositionSnapshot:
    base: dict[str, Any] = {
        "sleeve": "rl_multi_daily",
        "ts": LATER,
        "positions": [Position(instrument="EQ:ARCA:SPY", qty=Decimal("40"), avg_price=Decimal("580.20"))],
        "nav": Decimal("1000000"),
    }
    return PositionSnapshot(**{**base, **over})


def kill(**over: Any) -> Kill:
    base: dict[str, Any] = {
        "scope": "sleeve",
        "target": "rl_multi_daily",
        "reason": "ledger and broker positions disagree",
        "since": LATER,
    }
    return Kill(**{**base, **over})


def risk_state(**over: Any) -> RiskState:
    base: dict[str, Any] = {
        "ts": LATER,
        "kills": [],
        "reduce_only": {"rl_multi_daily": False},
        "loss_pct_vs_hwm": {"global": -0.4, "rl_multi_daily": -1.1},
        "margin_use_pct": 22.5,
    }
    return RiskState(**{**base, **over})


def risk_advice(**over: Any) -> RiskAdvice:
    base: dict[str, Any] = {
        "as_of": LATER,
        "scale": {"crypto_desk": 0.5},
        "veto": ["CRP:COINBASE:BTC-USD"],
        "rationale": "Funding is stretched into an event.",
        "model_ids": ["claude-opus-5-5"],
    }
    return RiskAdvice(**{**base, **over})


def public_signal(**over: Any) -> PublicSignal:
    base: dict[str, Any] = {
        "record_id": "sig_01",
        "product": "crypto_daily@3",
        "published_at": NOW,
        "instrument": "CRP:COINBASE:BTC-USD",
        "direction": "long",
        "score": 0.42,
        "horizon_sessions": 10,
        "entry": "next_close",
        "benchmark": None,
        "predicted_event": "excess_return_positive",
        "scoring_contract": "settle-v1",
        "confidence": 0.58,
        "invalidation": "a daily close more than 6% below the entry close",
        "risk_label": "high",
        "summary": "Funding has reset and spot demand is leading, so we lean long for two weeks.",
        "idea_url": "https://hub.slickforge.ai/ideas/idea_01",
        "disclaimer_id": "retail-v2",
    }
    return PublicSignal(**{**base, **over})


def public_record(**over: Any) -> PublicRecord:
    base: dict[str, Any] = {
        **public_signal().model_dump(),
        "public_seq": 2,
        "public_prev_hash": "d" * 64,
        "internal_commitment": "e" * 64,
        "signer_key_id": "pub-2026-11",
    }
    return PublicRecord(**{**base, **over})


def decision_record(**over: Any) -> DecisionRecord:
    base: dict[str, Any] = {
        "seq": 1,
        "kind": "idea",
        "as_of": NOW,
        "written_at": LATER,
        "payload": idea().model_dump(mode="json"),
        "meta": RecordMeta(
            model_ids=("claude-sonnet-5-5",),
            prompt_hash=HASH,
            data_snapshot_id="b" * 64,
            signer_key_id="ledger-2026-11",
        ),
    }
    return DecisionRecord(**{**base, **over})
