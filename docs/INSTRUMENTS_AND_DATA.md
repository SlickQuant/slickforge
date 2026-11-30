# Instruments and data

## Instrument model

One model covers every asset class. Asset-specific fields are optional and validated per class.

```python
class Instrument(BaseModel):
    id: str  # "FUT:CME:ZNH7", "EQ:ARCA:SPY", "FX:OANDA:EUR_USD", "CRP:COINBASE:BTC-USD"
    asset_class: Literal["EQUITY", "ETF", "FUTURE", "OPTION", "FX_SPOT", "CRYPTO_SPOT", "CRYPTO_PERP"]
    venue: str
    broker_id: str
    currency: str
    multiplier: Decimal = 1  # options and futures must state it
    tick_size: Decimal
    lot_size: Decimal
    min_qty: Decimal
    calendar: str  # session calendar id; "24x7" for crypto
    underlying: str | None  # options, futures on index, perps
    expiry: date | None
    strike: Decimal | None
    right: Literal["C", "P"] | None
    settlement: Literal["cash", "physical"] | None
    first_notice: date | None
    last_trade: date | None
    fx_base: str | None
    fx_quote: str | None
    pip: Decimal | None
    margin_model: str | None  # "broker", "span_est", "pct:10"
    funding_model: str | None  # perps: venue funding schedule id
```

It maps onto slick-trader's `InstrumentDefinitionEvent`, which carries `tick_size`, `contract_multiplier`, quantity min/max/increment and `currency`. Fields slick-trader doesn't have yet are listed in [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#required-slick-trader-changes). At the C++ boundary, prices and quantities are int64 fixed point scaled by 1e8, the same as slick-trader's `price_t` / `qty_t`. Python uses `Decimal` in the ledger and anything shown to customers, and float64 inside forge-sim.

## Per asset class

### Equities and ETFs

- Corporate actions (splits, dividends, symbol changes) are stored as events. Prices are adjusted at read time, never overwritten.
- Shorts need a borrow-availability flag and a borrow rate, and the sim charges borrow.
- Halts and auctions come from the session calendar. Closing-auction execution is a sleeve option.

### Futures (deferred)

Futures aren't traded in v1. The model stays, so they can come back without a schema change.


- **ContinuousFuture**: a root, a roll rule and an adjustment method.
  - Roll rule: open-interest crossover, or N days before first notice or last trade, whichever comes first.
  - Adjustment: back-adjusted (ratio for features).
  - It's for features and research only. Orders always name a real contract.
- **Rolls** are their own TargetPortfolio change. The bridge can roll with a calendar spread where the venue supports it.
- **Margin** is broker-reported live. For planning, forge-sim uses a SPAN-style estimate per root.

### Options

- **Chain snapshots** at the snapshot time: bid/ask, IV, OI and volume per strike and expiry.
- **IV surface** fit per underlying per day. Our own Greeks are cross-checked against broker Greeks, and a large mismatch flags the chain.
- **Exposure** is delta-adjusted notional, plus gamma, vega and theta per underlying (limits in [RISK.md](RISK.md#l2-portfolio-check)).
- **Expiry handling**: auto-close or roll N days before expiry unless the sleeve says otherwise. Assignment risk is flagged for short ITM options near ex-dividend.

### FX

- **Base and quote currency, and pip size.** Quantities are in base currency units.
- **Rollover / swap** is charged daily in the sim. It's the carry the RL agent sees.
- **Every exposure converts to the base currency** at the snapshot rate.

### Crypto

- 24/7 calendar. The daily "bar" ends at the platform snapshot time.
- **Perps** carry a funding rate on the venue schedule, charged in the sim and tracked live. The liquidation price is computed and kept well outside the stop.
- **Venue risk** is a real risk factor here. Exposure per venue is capped, and assets are never left on an exchange beyond what open positions need.

### Exposure normalization

Every position is converted to:

- base-currency notional (`qty × price × multiplier × fx`),
- delta-adjusted notional for options,
- risk units: notional × daily vol, so a 1% move in BTC and a 1% move in ZN aren't treated as the same risk.

## Data gateway

The gateway is one interface for agents, the sim and the RL pipeline. Vendors sit behind categories with fallback, following TradingAgents' `route_to_vendor` (category-level vendor lists, tool-level overrides, fall back on rate limits and errors) and Vibe-Trading's auto source.

Every value carries provenance: `vendor`, `retrieved_at`, `as_of`, `currency`, `adjustment`, `license`.

| Category | Source (decided 2026-11-28) |
|---|---|
| equities, ETFs, bars | Alpaca (alpaca-cpp), with the feed (IEX or SIP) recorded in provenance |
| options | Alpaca (OPRA through alpaca-cpp) |
| FX | OANDA (the new oanda-cpp SDK) |
| crypto | Coinbase (coinbase-advanced-cpp) |
| fundamentals | SEC EDGAR XBRL (acceptance timestamps) |
| macro | FRED through ALFRED vintages, release calendars |
| news, social | not picked yet; Alpaca's news feed is the first candidate (always tagged untrusted) |
| futures | deferred |

**How history gets in.**

- C++ downloaders built on each venue's SDK write compressed NDJSON, and Python loads it into the PIT store. Details are in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md#wp010-c-history-downloaders-15-ew).
- A price bar's `knowledge_time` is its end time, not the download time.
- A later download that changes a bar is stored as a correction.

**Dual-source checks** (from ai-berkshire): key numbers such as market cap, EPS and shares outstanding come from two independent sources where two exist. Prices have one vendor per asset class, so they're reconciled against bars we build from our own live streams, and FX quotes get triangular checks (EUR_USD × USD_JPY against EUR_JPY).

- A gap over 1% raises a warning.
- A gap over 5% blocks any artifact that depends on the number.

Arithmetic on money uses `Decimal` end to end, including parsing. ai-berkshire's `financial_rigor.py` parses to float first, and we don't copy that.

**Licensing.** Most vendor licenses forbid redistributing raw data. The hub publishes derived signals and our own text, not vendor data, and prices are gated per venue (see [SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md#data-licensing)). Every row's `license` provenance field records which agreement covers it, so the public view knows what it may show.

## Point in time

- **Storage is bitemporal.** Every row has `event_time` (what the value is about) and `knowledge_time` (when we could have known it).
- **Queries are as-of.** `get(field, instrument, as_of=t)` only returns rows with `knowledge_time <= t`. This is qlib's PIT idea, applied to every table rather than just fundamentals.
- **Fundamentals use the real filing or acceptance timestamp.** We don't use a fixed lag. FinRL-Trading now stores filing and acceptance dates, but its fetcher still aligns quarters by quarter-end + 2 months, which leaks data from late filers.
- **Macro series use vintages.** FRED values are read through ALFRED real-time periods, so a backtest sees the number as first published, not the later revision. lumibot's FRED tools do the same.
- **Company identity follows filer changes.** A successor registrant (an 8-K12B, or a new holding company) maps to the old filer, so a fundamentals history doesn't break or double count. lumibot keeps such a map in `fundamentals/company_records.py`.
- **Clamps are visible.** If a request asks for data past `as_of`, the gateway trims it and the provenance records `requested_end`, `effective_end` and `clamped`. An agent can't quietly see the future, and an audit can see that it asked.
- **Universes are stored per date**, with historical constituents and delisted names. That keeps today's index list out of past backtests.
- **Every desk run, backtest and RL training job records a `data_snapshot_id`**: a hash of the exact partitions and rows read. Re-running with the same id gives the same inputs, like Vibe-Trading's frozen replays.

## Storage

- **Parquet + DuckDB** for bars, chains, features and PIT fundamentals. Partitioned as `asset_class/venue/field/yyyy/mm`. It runs on one box and is fast enough for daily multi-asset work.
- **Postgres** holds:
  - the ledger (DecisionRecord), signals and ideas,
  - theses and thesis status, limits versions,
  - the model registry,
  - tenants and entitlements,
  - pgvector memory.
- **Object store** (a local folder first, then S3-compatible) for run artifacts: backtest reports, equity curves, model weights.

## Data quality

The quality checks run on ingest and again before any snapshot is frozen:

- missing bars against the calendar, duplicates, out-of-order rows,
- price spikes over k sigma with no matching move in related instruments,
- crossed or zero spreads, negative volumes,
- stale series (no update past the expected cadence),
- corporate action sanity (an adjusted price jump that doesn't match the action ratio).

A failing check marks the instrument untradable for that snapshot. Downstream it shows up as a masked asset, not a silent gap.
