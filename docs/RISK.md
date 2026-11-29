# Risk

Risk is code first. LLM risk agents give advice and can only make the book smaller. The hard limits live in C++, on the order path, and fail closed.

## Layers

| Layer | Where | Runs on | Can it be skipped? |
|---|---|---|---|
| L0 RiskGate | slick-trader (C++) | every order, every source | no |
| L1 monitor | slick-trader (C++) | continuous, 1s tick + on every fill | no |
| L2 portfolio check | forge-core (Python, deterministic) | every TargetPortfolio before send | no, and the bridge rejects unchecked targets |
| L3 risk committee | forge-core (LLM) | daily + on breaches | advisory, tighten-only |

## L0 RiskGate

Today `RiskManager::validate_order` only runs inside `StrategyBase::submit_order`. Anything that writes to `order_request_queue` directly skips it (see [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#required-slick-trader-changes)). In v2 the gate sits between the order queue and the connectors, so every source passes it: plugins, ManualStrategy, `close_all_positions`, the bridge and any external writer.

The gate checks each order, in this order:

1. Kill switch state at global, account and sleeve scope, and an active, unexpired [mandate](#mandates) bound to this account.
2. Instrument whitelist and trading session.
3. Reduce-only mode. When on, only orders that shrink a position pass.
4. Price band vs reference price (fat-finger guard, set per asset class).
5. Max order quantity and notional (quantity × price × multiplier, in base currency).
6. Post-trade position quantity and notional, per instrument and per underlying.
7. Order rate and open-order count.
8. RiskState freshness. If L1 state is stale, nothing passes except reduce-only orders.

The gate denies by default. An instrument or sleeve with no limits entry is rejected. That's a change from v0.7, which allows a strategy with no limits through.

## L1 monitor

- Realized + unrealized loss vs the high-water mark, at sleeve, account and global scope.
- Margin use vs broker-reported margin, and the projected margin after open orders.
- Data health: stale quotes, crossed books, sequence gaps.
- Broker health: disconnects, reject spikes.

What a breach does depends on the asset class:

| Asset class | Soft breach | Hard breach / disconnect |
|---|---|---|
| Equities, ETFs | reduce-only for the sleeve | cancel open orders, hold positions, alert |
| Futures | reduce-only | cancel, flatten in the next liquid window if the loss limit is hit |
| Options | reduce-only, no new short premium | cancel, delta-hedge with the underlying if a hedge is configured |
| FX | reduce-only | cancel, flatten if the loss limit is hit |
| Crypto (24/7) | reduce-only | cancel, flatten with IOC limits in slices, never a blind market order |

Flattening uses limit or IOC slices around the reference price. It never fires one market order into a thin book. (v0.7's `close_all_positions` sends IOC at ±10% and skips risk, so that path changes.)

## L2 portfolio check

The L2 check runs in Python, is deterministic, and runs on every draft TargetPortfolio:

- gross and net leverage, overall and per asset class,
- position concentration, plus correlation clusters (positions with |ρ| > 0.7 count as one bucket),
- VaR and ES at 95/99, historical and EWMA,
- stress scenarios (below),
- options Greeks per underlying (delta, gamma, vega) and the total vega budget,
- estimated futures margin and FX exposure by currency,
- liquidity: the target change as a share of ADV, and days to unwind,
- event blackouts (earnings, FOMC, CPI): no new risk in the blackout window unless the sleeve is an event sleeve.

If a target fails, the check doesn't reject it outright. It projects the target onto the limits, scaling the offending sleeves down, and logs the diff in the ledger. Only a hard failure rejects: stale data, unknown instrument, a broken schema.

**Stress scenarios.** Revalued with full repricing for options:

- equities -10% and -20% with vol ×1.5,
- rates +100bp in a day,
- USD +5% vs majors,
- crude ±15%,
- crypto -30% in a day with funding spiking,
- a correlation-one day, where everything moves against the book together,
- the 2020-03 and 2022 replays, plus a synthetic 2008-style shock, since vendor history may not reach back to 2008.

## L3 risk committee

Three LLM debaters (aggressive, neutral, conservative) read the draft book, the L2 report and the last 24h of news tags, and a judge (deep tier) rules. The output is a typed `RiskAdvice`:

```python
class RiskAdvice(BaseModel):
    scale: dict[str, float]          # sleeve -> factor in (0, 1]
    veto: list[str]                  # instruments
    hedges: list[HedgeProposal]      # go back through L2
    rationale: str
```

A factor above 1 is a schema error. Hedges are proposals only. The Allocator adds them, and they go through L2 again.

## Kill switch

- **Scopes:** sleeve, account, global.
- **Manual triggers:** the dashboard, the CLI, a phone shortcut (signed request to the hub's admin API, relayed one way to the core).
- **Automatic triggers:**
  - an L1 hard breach,
  - a reconciliation mismatch between ledger positions and broker positions,
  - repeated bridge heartbeat loss.
- **On trigger:** cancel open orders in scope and switch to reduce-only. Flattening follows the table above.
- **Re-arm needs a human, every time.**

## Limits as code

Limits are written in versioned YAML and compiled to canonical JSON signed with the owner key (`slickforge limits sign`). The gate loads the signed JSON on start and on a signed reload.

```yaml
version: 12
base_ccy: USD
global: { max_gross: 2.0, max_daily_loss_pct: 3.0, max_dd_from_hwm_pct: 12.0 }
asset_class:
  CRYPTO:  { max_gross: 0.4, price_band_pct: 2.0 }
  FUTURE:  { max_gross: 1.2, max_margin_use_pct: 40 }
  OPTION:  { max_vega_pct_nav: 0.5, no_naked_short: true }
sleeves:
  rl_multi_daily: { risk_budget_pct: 30, max_daily_loss_pct: 1.5, stage: pilot }
  crypto_desk:    { risk_budget_pct: 10, max_daily_loss_pct: 1.0, stage: paper }
```

Tightening applies right away and can come from the L3 committee or an auto-demotion. Loosening needs a human-signed version.

## Autonomy tiers

| Action | Who can do it |
|---|---|
| Research, backtests, paper trading | agents |
| Trade a promoted sleeve within its limits | agents (auto) |
| Tighten limits, demote a sleeve, trip the kill switch | agents or code (auto) |
| Promote paper → pilot, pilot → live | human approval (commits a [mandate](#mandates)) |
| Raise any limit or risk budget | human approval |
| Re-arm after a kill switch | human |
| Add a broker, account or asset class | human |

## Mandates

Human approval takes the form of a **mandate**: an owner-signed record, after Vibe-Trading's live mandates.

- **What it names:**
  - the sleeve and the broker account it may trade,
  - its limits: max order notional, max exposure, max leverage, max trades per day, allowed instruments,
  - an expiry.
- **Who issues it.** An agent or the promotion pipeline can *propose* one. Only a human commits it, with `slickforge approve`.
- **Expiry.** Pilot mandates last 30 days and live mandates 90. When a mandate expires, the sleeve goes reduce-only and drops back to paper until a human renews it.
- **Enforcement.** Mandates ship inside the signed limits file. The RiskGate checks the account binding, the instrument list and the trades-per-day count on every order. A missing or expired mandate means the order is denied.
- **Paper vs live.** Paper permission never implies live permission. A broker connection is read-only unless a mandate for that account is active.

## Promotion pipeline

```mermaid
flowchart LR
  R[research] --> B[backtest] --> X[robustness] --> P[paper] --> PI[pilot] --> L[live]
  P -.fail.-> R
  PI -.demote.-> P
  L -.demote.-> PI
  L --> RET[retired]
```

| Gate | Pass criteria (defaults, per sleeve type) |
|---|---|
| backtest | PIT data, next-bar fills, full cost model, frozen OOS holdout never touched during tuning |
| robustness | walk-forward stable, parameter sensitivity, deflated Sharpe > 0 at 95%, PBO < 0.3, bootstrap and 2× cost stress still positive, no single regime > 60% of P&L |
| paper | 20+ trading days (LLM sleeves) / 60+ (RL), sim-vs-paper tracking error inside its bound, no L0 rejects from logic bugs |
| pilot | human approval, capped at 5-10% of the target risk budget, 30+ trading days |
| live | human approval to scale, auto-demotion rules armed |

**Auto-demotion** runs without a human. A sleeve drops one stage when either of these happens:

- drawdown passes 1.5× its backtested 95th-percentile drawdown,
- its rolling 60-day forward score falls below zero with statistical significance.

LLM sleeves get a third trigger: their calibration error doubles.

Every gate decision is written to the ledger with the numbers behind it.
