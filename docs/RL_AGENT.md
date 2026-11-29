# RL portfolio agent (v1: multi-asset, daily)

The RL agent is one sleeve among several. Once a day it picks long/short target weights across a fixed multi-asset universe. It trains and is validated in forge-sim, and it goes through the same Allocator, risk layers and promotion gates as everything else. It has no LLM inside.

## Universe

About 20-40 instruments. v1 trades through Alpaca, OANDA and Coinbase (decision D1 in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md#decisions)). Futures are deferred, so rates and commodities use ETFs for now.

| Exposure | v1 vehicle | Later |
|---|---|---|
| US equity beta | SPY, QQQ, IWM (Alpaca) | MES, MNQ micros (CME) |
| Equity sectors / intl | XLK, XLF, XLE, XLV, EFA, EEM (Alpaca) | n/a |
| Rates | IEF, TLT (Alpaca) | ZN, ZB (CME) |
| Commodities | GLD, USO (Alpaca) | MGC, MCL (CME) |
| FX | EUR_USD, USD_JPY, GBP_USD, AUD_USD spot (OANDA) | 6E, 6J micros (CME) |
| Crypto | BTC, ETH spot (Coinbase) | BTC, ETH perps (Hyperliquid) |

When futures return, they use a `ContinuousFuture` for features only, and orders go to the real front contract with the bridge handling rolls (see [INSTRUMENTS_AND_DATA.md](INSTRUMENTS_AND_DATA.md#futures-deferred)).

**Snapshot time.**

- There's one decision a day, at 16:15 New York.
- Each instrument's features come from its own last completed session bar at that time. Crypto uses the bar ending at the snapshot.
- Execution windows differ by asset class:
  - ETFs at the next open through Alpaca `opg` orders (or the closing auction through `cls`, as a sleeve setting),
  - FX in the next liquid window (OANDA trades 24/5),
  - crypto starting 15 minutes after the snapshot.

## Environment

The environment is a Gymnasium env on forge-sim. The same simulator runs strategy backtests, and the projection and cost code is the exact code used live (`portfolio/projection.py`, `sim/costs.py`).

**Observation.** Every feature is computed from past data only and z-scored with trailing statistics.

| Block | Features |
|---|---|
| per asset | returns over 1, 5, 20, 60, 120 and 250 days, realized vol over 20 and 60 days, vol of vol, price vs SMA50, SMA50 vs SMA200, 12-1 momentum, 60-day skew, drawdown from the 1-year high |
| carry | FX rate differential (from OANDA financing rates), ETF dividend and bond yields; perp funding and futures roll yield once those instruments are added |
| cross asset | 60-day correlation to the equity and USD proxies, turbulence index (Mahalanobis distance vs the 252-day covariance), dispersion |
| portfolio | current weights, gross, net, margin use, NAV drawdown, days since the last trade |
| mask | tradable flag per asset (the asset isn't listed yet, is halted, or has no data) |

LLM desk signals are not in v1. They only exist forward from P3, so there's no PIT history to train on. They come in v2 once a year or more of logged signals exists.

**Policy network.**

- A per-asset encoder with weights shared across assets.
- Cross-asset attention, so each asset's output can depend on the rest of the book.
- A per-asset action head.

Because the weights are shared, adding or removing an asset doesn't mean retraining from scratch, and the mask handles assets that aren't tradable.

**Action.**

- `a ∈ [-1, 1]^N`, mapped to raw weights `a_i * w_max_i`. Then a deterministic projection where **hard limits always win over the vol target**:
  1. **Vol scaling first.** Scale the whole vector by `k = min(k_max, target_vol / ex_ante_vol)`, with a 10% annual target and EWMA covariance. `k_max` caps how much leverage scaling can add.
  2. **Hard limits next.** Take the nearest point (weighted least squares) to the scaled vector that meets the per-asset caps, the per-class gross caps, and the global gross and net bounds. It's a small convex QP per day, solved deterministically. Ex-ante vol can end up below target, and that's accepted: vol is a target, limits are limits.
  3. **Deadband last, and only where it stays feasible.** Keep the old weight if `|w_new - w_old| < δ_i` and the old weight still meets every current limit. A limit that has just tightened always beats the deadband.
  4. **Final validation.** Every limit is checked on the output. A violation means a bug, so the projection fails closed: the target stays at the current book, an alert goes out, and the violating vector is never sent.
- The property tests include these counterexamples:
  - A single asset has 5% annual vol and a 20% cap. Scaling to a 10% portfolio vol would want 200%; the output must be 20%.
  - A cap tightens from 20% to 10% while the old weight is 18% and the new raw weight is 17%. The deadband must not keep 18%.
  - Global gross binds after the per-asset caps, with net bounds active on both sides.
- No softmax. Softmax forces long-only and fully invested, which is wrong for a long/short multi-asset book.

**Reward.** Per step (one day):

```text
r_t      = log(NAV_t / NAV_{t-1})            # net of all costs
reward_t = r_t / σ_target
         - λ * min(0, r_t)^2 / σ_target^2     # downside penalty
         - κ * turnover_t
         - μ * max(0, DD_t - DD_tol)          # drawdown beyond tolerance
```

It's a log return, not a dollar change. Dollar rewards drift with NAV, which is one of the FinRL pitfalls.

**Fills and costs.**

- Orders fill at the next open, or at a VWAP proxy over the execution window. Never at the close the agent just saw.
- Fill timing follows one written contract, like lumibot's. An order fills at the next price after the order time, and a bar is readable only after it ends. An invariants test checks this for every asset class and bar size.
- `cost = commission + half_spread + η * σ_daily * sqrt(|Δq| / ADV)`, with parameters per asset class.
- Plus:
  - perp funding (position × rate × time),
  - financing and borrow on shorts,
  - FX rollover,
  - futures roll cost (calendar spread plus two commissions at each roll), once futures return.
- Training randomizes cost parameters by ±50% so the agent doesn't overfit to one cost guess.
- **Cost models are versioned.** Each fit gets a `cost_model_id`, its calibration window and its fit date. Live TCA produces a new version monthly.
- **Experiments pin a version.** A walk-forward fold whose test window starts at t may only use a cost model calibrated on data that ends before t. Before any live fills exist, folds use a conservative prior: published fees, plus spread and impact estimated from the vendor's quote history.
- **Retrospective sensitivity is reported separately.** Re-running old folds under a later fit is a cost-sensitivity analysis. The promotion bar never uses it.
- **Run manifests pin everything:** `data_snapshot_id`, `cost_model_id`, the feature-pipeline version, normalization statistics, model weights, the code hash and seeds. A snapshot and a seed alone can't reproduce a run.

**Episodes.** Random start dates, 1-year length, with the starting book drawn from recent policy books. Missing history (for example, crypto before 2015) shows up as masked assets, not a shorter universe.

## Training protocol

- **History.** Folds start where every asset class has data. Alpaca's stock history is expected to start around 2016; WP0.10 confirms it. That still leaves several yearly test folds. Assets without history yet are masked, as above.
- **Walk-forward, expanding window, stepped yearly.** Each fold has three parts:
  - a train range,
  - a validation range (1 year) for early stopping and hyperparameters,
  - a test range (1 year) that's never touched until the final evaluation.
- **PPO and SAC** (Stable-Baselines3) with 5 seeds per config. Hyperparameter search runs only inside the train/validation ranges.
- **Ensemble.** The live action averages all seeds and both algorithms. We don't pick the single best model on validation Sharpe. FinRL's argmax pick over 63 days is a winner's-curse machine.
- **Baselines.** Each runs through the same env and costs:
  - equal risk contribution,
  - vol-targeted time-series momentum (12-1),
  - a 60/40 proxy,
  - equal-weight buy and hold.
- **Promotion bar.** Out of sample, after costs, the agent must:
  - beat ERC and TSMOM in aggregate and in at least two thirds of the test folds,
  - have a deflated Sharpe above zero at 95%,
  - keep max drawdown no worse than 1.2× the better baseline.

  Then the normal gates apply (see [RISK.md](RISK.md#promotion-pipeline)), including 60+ paper days.

## Inference and execution

1. At the snapshot the data gateway freezes a PIT snapshot and the feature pipeline runs.
2. The ensemble outputs weights, which go through the projection.
3. The risk-off overlay scales the whole sleeve: `scale = clip(1 - (turb - p90) / (p99 - p90), 0.25, 1.0)`, with percentiles from trailing turbulence. It's graded, never all-or-nothing liquidation.
4. The Allocator merges the sleeve into the book under its risk budget. L2 and the L3 committee review it.
5. A TargetPortfolio goes to forge_bridge with the execution window and max participation per instrument.

## Monitoring and retraining

- **Feature drift.** PSI per feature vs the training distribution. A sustained alert pauses retrain promotion and flags the sleeve.
- **Tracking error.** Live P&L is compared with forge-sim replaying the same targets on the same days. A breach of the bound demotes the sleeve.
- **Retrain.** Quarterly on the expanding window. The new ensemble shadows the live one for 20 days and is promoted only if it isn't worse.
- **Registry entry per model.** It holds:
  - the code hash and config,
  - the data snapshot ids,
  - the cost model version, feature-pipeline version and normalization statistics,
  - fold metrics and seeds,
  - the ensemble members.

  Live inference refuses to run a model without a registry entry.

## FinRL pitfalls we avoid

Rechecked at FinRL `d08e638` and FinRL-Trading `4409abe` (2026-11-28).

| FinRL behaviour | v2 choice |
|---|---|
| `StockPortfolioEnv` accepts `transaction_cost_pct` but never applies it | the cost model is shared with live and tested |
| fills at the observed close | next open or VWAP proxy |
| reward is the change in portfolio value in dollars | vol-normalized log return with penalties |
| argmax validation Sharpe picks one model per window | seed and algorithm ensemble average |
| today's index constituents used for history (FinRL's Dow tutorial moved to point-in-time lists in Oct 2026, but FinRL-Trading's ML selection still filters on today's S&P 500) | fixed instrument universe with listing masks, survivorship-free equity lists for equity sleeves |
| all-or-nothing liquidation above a turbulence threshold | graded overlay |
| adaptive turbulence threshold overwritten by a fixed quantile (dead code) | one documented overlay, unit tested |
| fundamentals aligned by a fixed lag (FinRL-Trading, even after adding filing dates) | no fundamentals in v1, PIT filing times when added |

## Later (v2+)

- LLM desk signals and thesis health as features, once there's enough forward history.
- An options overlay sleeve (collars or put spreads sized from the vega budget).
- RL for execution inside the bridge, following qlib's `rl/order_execution` design.
- Weekly or intraday variants for crypto and futures.
