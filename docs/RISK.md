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

**Every request is classified first**, and each class has its own rules:

| Class | What it is | Allowed when |
|---|---|---|
| cancel | cancelling a working order | always, if the sleeve owns the order. A cancel is never blocked by the kill switch, an expired mandate or stale state |
| reduce | an order that can only shrink the position, counting every working order ([reservations](#reservations)) | also under the kill switch, reduce-only mode, an expired mandate and stale RiskState, subject to the price band and rate checks |
| open | anything else, including a flip through zero | only with an active [mandate](#mandates), no kill switch, reduce-only off and fresh RiskState |

A replace counts as a cancel of the old order plus a new request for the new size, and that request is classified on its own.

**Checks for reduce and open orders**, in order:

1. The class rules above.
2. Instrument whitelist and trading session.
3. Price band vs reference price (fat-finger guard, set per asset class).
4. Max order quantity and notional (quantity × price × multiplier, in base currency).
5. Worst-case exposure after the order, with reservations, per instrument, underlying, sleeve and account.
6. For open orders, the mandate's limits: account binding, instrument list, max exposure, trades per day.
7. Order rate and open-order count.

### Reservations

The gate checks exposure as if every working order fills, not just the filled position. Today's `RiskManager::check_position_limit` (`src/core/risk_manager.cpp:63`) compares only the filled position plus the new order, which leaves two bugs:

- Two sells of 75 against a long of 100 each look like they reduce, and together they leave a short of 50.
- A sell of 150 against a long of 100 counts as reducing because |-50| < |100|, so it skips the position limit.

For each instrument and sleeve, the gate keeps three numbers:

- `pos`, the filled position,
- `buy_open`, the unfilled quantity of working buy orders,
- `sell_open`, the same for sells.

The worst cases are `long_wc = pos + buy_open` and `short_wc = pos - sell_open`.

- **Open check.** After the new order is added to its side, `|long_wc|` and `|short_wc|` both stay inside the position and notional limits. The same sums run per underlying, sleeve and account.
- **Reduce check.** A sell reduces only if `pos > 0` and `sell_open + qty ≤ pos`. A buy reduces only if `pos < 0` and `buy_open + qty ≤ -pos`. Anything that could cross zero is an open order.
- **Lifecycle:**
  - Accepting an order reserves its quantity.
  - A partial fill moves quantity from reserved to filled.
  - A cancel ack, a reject or an expiry releases what's left.
  - A replace holds the larger of the old and new reservation until the broker acknowledges it.
- **Recovery.** After a restart, the gate rebuilds reservations from the broker's open orders and the fill journal before it accepts anything new. Until then it's `RECOVERING`, and only cancels pass.
- **Buying power.** Alpaca counts open orders against buying power, so the L1 margin projection uses the same reservations.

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
    scale: dict[str, float]  # sleeve -> factor in (0, 1]
    veto: list[str]  # instruments
    hedges: list[HedgeProposal]  # go back through L2
    rationale: str
```

A factor above 1 is a schema error. Hedges are proposals only. The Allocator adds them, and they go through L2 again.

**What "never adds risk" means.** Shrinking gross isn't enough. Vetoing the short leg of a long/short pair lowers gross but raises net exposure and stress loss. So after all advice is applied (scales, vetoes and hedges), the Allocator reruns the full L2 check and compares the result with the draft book. None of these measures may rise:

- net exposure per asset class and per underlying (absolute value),
- 99% ES and the worst stress-scenario loss,
- options delta, gamma and vega per underlying,
- gross exposure.

If an advice item would raise one, it's converted: a veto on one leg of a hedge group becomes a proportional scale-down of the whole group. If that still fails, the item is dropped and logged. The committee can make the book smaller, and never riskier on any enforced measure.

**Hedge groups in execution.** TargetPortfolio entries that hedge each other share a `hedge_group`. The bridge slices them in lockstep and keeps the group's net risk inside a leg-imbalance bound. If one leg falls behind, the leading leg pauses. If the window ends with the legs at different fill ratios, the leading leg is brought back to the laggard's ratio and the remainder is reported ([SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#rules)).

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
| Deploy a C++ plugin or Python script to slick-trader | human, reviewed code only |

Plugins and scripts run inside slick-trader with full access to its memory, so the gate can't contain them. LLM-generated code never goes there ([SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#python-strategies)).

## Mandates

Human approval takes the form of a **mandate**: an owner-signed record, after Vibe-Trading's live mandates.

- **What it names:**
  - the sleeve and the broker account it may trade,
  - its limits: max order notional, max exposure, max leverage, max trades per day, allowed instruments,
  - an expiry.
- **Who issues it.** An agent or the promotion pipeline can *propose* one. Only a human commits it, with `slickforge approve`.
- **Expiry.** Pilot mandates last 30 days and live mandates 90. When a mandate expires:
  - its working open orders are cancelled,
  - cancels and reduce orders keep working, so the sleeve can still exit,
  - new open orders are denied,
  - once the sleeve is flat it drops back to paper, until a human renews the mandate.
- **Enforcement.** Mandates ship inside the signed limits file. The RiskGate checks the account binding, the instrument list, max exposure and the trades-per-day count on every *open* order ([L0 classes](#l0-riskgate)). A missing or expired mandate denies open orders only. It never blocks a cancel or a reduce order.
- **Test.** A mandate expires while its sleeve holds positions and has working orders on both sides. The open orders are cancelled, reduce orders still pass, and a flip through zero is denied.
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
