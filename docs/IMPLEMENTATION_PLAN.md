# Implementation plan

This turns the [roadmap](ROADMAP.md) into work packages (WPs). Each WP gives:

- the files it touches, its tasks and key interfaces,
- its tests and what "done" means,
- an estimate in engineer-weeks (ew), and what it depends on.

C++ work happens in `Y:\repo\slick-trader`, in the new `Y:\repo\oanda-cpp`, and in this repo's `native/` downloaders. Everything else is Python in this repo.

Estimates assume someone who knows the codebase, working with an AI pair. Calendar time for paper trading and building a forward record comes on top. See [Timeline](#timeline).

## Conventions

**Python (this repo)**

- Python 3.12, `uv` for env and lockfile, `ruff` for lint and format, `mypy --strict` on `core/`, `risk/` and `bridge/`.
- `pytest` + `hypothesis` + `pytest-asyncio`.
- snake_case throughout. LF line endings, enforced in `.gitattributes`.

**C++ (slick-trader)**

- Keep its existing style and CMake layout.
- GTest in `tests/`, CI on Windows, Linux and macOS, sanitizers on Linux.
- Hot paths are lock-free and single-writer: slick-queue rings, no mutexes on the order path.

**New C++ projects** (oanda-cpp, `native/downloaders`)

- snake_case classes and functions, a trailing `_` on members, `.hpp` headers, LF.
- Dependencies through `find_package` first, from the vcpkg tree at `Y:\repo\vcpkg`. No `vcpkg.json` in the project.

**Every WP**

- Its own branch and PR, with code, tests, a doc update if behaviour changed, and a compact CHANGELOG line.
- Every bug fix comes with a regression test.

**Builds**

- Windows uses the VS 2022 cmake. With the VS generator, use `--target ALL_BUILD`. With Ninja, omit `--target` and run inside `vcvars64.bat` via `cmd.exe /c`.

**Generated code**

The bridge messages are defined once, and the C++ header and the Python codec are both generated from that one spec. CI fails if the generated files are stale.

**Keys**

There are three Ed25519 roles:

- The **ledger key** is online and signs every internal DecisionRecord.
- The **publication key** is online and signs public records. It's separate, so customers never need to trust the internal key.
- The **owner key** is offline and signs limits, approvals and kill-switch re-arms.

They have separate key ids, and each supports rotation the way slick-premium-license does.

**Third-party code**

- MIT and Apache-2.0 projects (Vibe-Trading, TradingAgents, FinRL, FinRL-Trading, qlib, ai-berkshire) can be adapted, with attribution in a `NOTICE` file.
- GPL code (lumibot) is never copied or imported. A GPL component, if one is ever used, runs as a separate process after a license check.

## Acceptance gates

A spec review on 2026-11-28 found eight gaps. Each one is closed by specific WPs, and each gate blocks the stage that depends on it.

**Before any pilot with real money:**

| # | Gap | Closed in | The test that proves it |
|---|---|---|---|
| G1 | exposure reservations for working orders | WP0.7 | two sells of 75 against a long of 100 can't both pass; a flip through zero is an open order; replace and recovery keep reservations right |
| G2 | mandate expiry vs reduce-only | WP0.7, WP2.7 | expiry with positions and working orders on both sides: opens cancelled, reduces pass, cancels always pass |
| G3 | projection order | WP0.6, WP1.6 | the vol-scaling and deadband counterexamples in [RL_AGENT.md](RL_AGENT.md#environment) |
| G4 | "never adds risk" after advice | WP1.6, WP1.2, WP3.7 | vetoing one leg of a hedge group doesn't raise net exposure, ES or worst stress loss; legs stay inside the imbalance bound |
| G5 | stale targets and restart safety | WP1.2, WP1.5 | an old generation is refused after a restart; crash tests at every lifecycle point |

**Before collecting any record used for promotion or customer scorecards:**

| # | Gap | Closed in | Done when |
|---|---|---|---|
| G6 | later cost fits leaking into backtests | WP0.6, WP2.5 | every run manifest pins a `cost_model_id` calibrated before the fold's test window |
| G7 | scoring contract | WP0.2, WP3.5 | Signals carry benchmark, predicted event, entry convention, identity and `scoring_contract`, and allocation uses effective N |
| G8 | public signing and time bounds | WP0.3 | public records are built, signed with the publication key and timestamped from the first day of the P3 record |

The RL paper record (P2) needs G6. The LLM desk record (P3) needs G7 and G8.

## Repo layout (target)

```text
slickforge/
  pyproject.toml  uv.lock  .gitattributes  .github/workflows/ci.yml
  migrations/                 alembic, core DB
  schemas/                    generated JSON schema for hub and MCP
  bridge_spec/messages.yaml   single source for bridge structs
  tools/gen_bridge.py         -> slick-trader header + slickforge/bridge/codec.py
  native/downloaders/         C++ history CLIs on alpaca-cpp, oanda-cpp, coinbase-advanced-cpp
  slickforge/
    core/       schemas/, ledger/, clock.py, config.py, scheduler.py, fixed.py, cli.py
    data/       gateway.py, vendors/, ingest.py, pit_store.py, universes.py, instruments.py, quality.py
    sim/        engine.py, costs.py, fills.py, margin.py, funding.py, rolls.py, metrics.py, strategy_api.py
    portfolio/  allocator.py, projection.py, sleeves.py
    risk/       l2.py, stress.py, limits.py, promotion.py, robustness.py, committee.py
    bridge/     codec.py (generated), client.py, reconcile.py
    strategies/ baselines/ (tsmom, erc, sixty_forty, equal_weight)
    rl/         env.py, features.py, policy.py, train.py, folds.py, ensemble.py, registry.py, infer.py, monitor.py
    agents/     llm/, graph/, tools/, desks/, memory/, scorekeeper.py, thesis.py, untrusted.py
    skills/     <skill>/SKILL.md, contract.json, tools.py
    hub/        app.py, api/, ws.py, webhooks.py, mcp_server.py, replicate.py, compliance/, billing.py, alerts/
  web/hub/                    dashboard frontend
  tests/                      unit/, property/, golden/, integration/, replay/
```

## Dependency graph

```mermaid
flowchart LR
  W01[0.1 bootstrap] --> W02[0.2 schemas] --> W03[0.3 ledger]
  W02 --> W05[0.5 data] --> W06[0.6 forge-sim]
  W01 --> W04[0.4 clock/config]
  W07[0.7 RiskGate + API v3] --> W08[0.8 auth]
  W07 --> W12[1.2 forge_bridge]
  W11[1.1 bridge spec] --> W12 --> W15[1.5 bridge client]
  W07 --> W13[1.3 replay harness] --> W12
  W07 --> W14[1.4 L1 monitor]
  W06 --> W16[1.6 allocator + L2] --> W17[1.7 first sleeve]
  W15 --> W17
  W03 --> W17
  W09[0.9 oanda-cpp] --> W10[0.10 downloaders] --> W05
  W09 --> W21[2.1 Alpaca + OANDA] --> W22[2.2 instrument fields] --> W23[2.3 algos v2]
  W06 --> W24[2.4 RL env] --> W25[2.5 RL training] --> W26[2.6 RL inference]
  W16 --> W27[2.7 promotion] --> W26
  W03 --> W31[3.1 LLM gateway] --> W32[3.2 agent runtime] --> W34[3.4 desks]
  W05 --> W33[3.3 desk data] --> W34 --> W35[3.5 scorekeeper] --> W36[3.6 memory/thesis]
  W32 --> W37[3.7 risk committee]
  W06 --> W38[3.8 quant lab]
  W32 --> W38
  W35 --> W42[4.2 publish pipeline]
  W41[4.1 hub skeleton] --> W42 --> W43[4.3 channels] --> W44[4.4 dashboard]
  W41 --> W45[4.5 billing]
  W43 --> W46[4.6 launch readiness]
```

## P0: foundations

### WP0.1 Repo bootstrap (0.5 ew)

- `pyproject.toml` with optional groups (`sim`, `rl`, `agents`, `hub`), so a hub deploy doesn't pull in torch.
- `ruff`, `mypy` and `pytest` config, with mypy's strict flags on `core/` only. `.gitattributes` with `* text=auto eol=lf`.
- A ruff `banned-api` rule (TID251) bans wall-clock reads outside `core/clock.py`. It lands here rather than in WP0.4, so WP0.2 and WP0.3 are written against it from the start.
- Pre-commit hooks run ruff and the generated-file check through `uv run`, so they use the versions in `uv.lock`. The generated-file check is a no-op until WP1.1 adds the spec and the generator, and fails if only one of them exists.
- CI on Linux, Windows and macOS, synced with `uv sync --locked`:
  - Linux: lint, typecheck, unit tests, and a `doctor` smoke test that must report the database `ok`. Postgres runs as a service container here.
  - Windows and macOS: typecheck, unit tests and `doctor`. GitHub runs service containers on Linux only, so the database check reports skipped. The macOS runner is Apple Silicon and slick-queue-py is x86-64 only, so the bridge tests from WP1.1 skip there.
- `slickforge` CLI entry point (`core/cli.py`, using typer), with `version` and `doctor` subcommands. `doctor` checks config, Postgres, data paths, keys and the slick-trader shm names. A broken check is reported as failed, never raised, and no detail shows the database password.

**Done when** CI is green on an empty package and `uv run slickforge doctor` runs on all three OSes.

### WP0.2 Core schemas (1 ew)

- `core/schemas/`:
  - `instrument.py`: Instrument, ContinuousFuture
  - `artifacts.py`: Idea, Signal, Assumption, RedLine, EvidenceRef
  - `portfolio.py`: TargetPortfolio, TargetEntry
  - `execution.py`: ExecutionReport, PositionSnapshot, RiskState, Kill (one per tripped scope and target)
  - `ledger.py`: DecisionRecord
  - `risk.py`: RiskAdvice
  - `public.py`: PublicSignal, PublicRecord
- `core/fixed.py`: `to_fixed(Decimal) -> int` and `from_fixed(int) -> Decimal` at scale 1e8. Rounding is half-even, or refused outright in exact mode. Floats are refused.
- `schemas/` JSON export via `slickforge schemas export`.

**Tests**

- Round trips through JSON.
- Validation failures: score outside [-1, 1], RiskAdvice scale > 1, a naive datetime, a Signal without `scoring_contract` or `benchmark` set (None must be explicit), and confidence on an abstain.
- Property test: `from_fixed(to_fixed(x)) == x` for every Decimal that fits in 8 decimal places.

### WP0.3 Ledger and public chain (2.5 ew)

**Table.** `decision_records` (Alembic):

- `seq bigint` primary key
- `body bytea`: the exact bytes that were hashed and signed. `jsonb` can't hold them, because it reorders keys and rewrites numbers.
- `body_hash`, `prev_hash`, `signature`
- `kind`, `as_of`, `written_at`, `payload jsonb`, `meta jsonb`, `model_ids`, `prompt_hash`, `data_snapshot_id`, `signer_key_id`: copies of `body` fields, for queries only. Verification trusts none of them, and reports a copy that disagrees with `body`.

Triggers reject UPDATE, DELETE and TRUNCATE.

**Hashing and signing.**

- The hash covers `DecisionRecord.unsigned_body()`: seq, kind, as_of, written_at, meta and payload. Provenance is signed along with the decision. Canonical JSON (RFC 8785), SHA-256, chained over `prev_hash || body_hash`.
- The signature (Ed25519, `cryptography`) covers `body_hash || prev_hash`.
- `body` is built once, when the record is written. Verification hashes the stored bytes and never rebuilds them through the pydantic models. A reloaded record gains any field added to its schema since, so a rebuilt body would hash differently and make an honest old record look forged.
- A schema that gets stricter may refuse an old payload. That's a read error, not a broken chain.
- Integers in a body stay within 2^53 - 1, because RFC 8785 numbers are doubles.

**Writer** (`core/ledger/writer.py`). A single async task owns the chain head. Producers send it records through an `asyncio.Queue`, so there's no locking and no race on `prev_hash`.

**Broken chains.** The writer checks the chain tail on start and before each append, and refuses to extend a broken chain, as Vibe-Trading's ledger does. The table is written with `synchronous_commit = on`.

**Tools.**

- `slickforge ledger verify [--from --to]`.
- A daily Merkle root job, `ledger/merkle.py`, which also produces inclusion proofs.

**Keys.** Loaded from a path outside the repo, set in config. The private keys are never logged and never sent to agents.

**Public chain** (`core/ledger/public.py`):

- A second table, `public_records`. Each row holds:
  - `public_seq` and the signed body bytes. The hub serves these bytes, not a re-serialized model,
  - `public_prev_hash`,
  - `internal_commitment = H(internal_record_hash || salt)`,
  - the publication-key signature,
  - the timestamp token.
- Salts stay in the core, so an auditor can be shown a link without exposing internal records.
- A batch job asks an independent timestamp authority for an RFC 3161 timestamp on each minute's batch root. Each record keeps its batch proof and token.
- It runs from the first day of the P3 record, so records are anchored when they're made.

**Tests**

- Changing one payload byte makes verify fail.
- Reordering records makes verify fail.
- Adding an optional field to an artifact leaves records written before it verifiable, on both chains.
- A query column that disagrees with `body` is reported.
- Records signed with a rotated key still verify while that key is trusted.
- 10k records written concurrently from 8 producers come out with a gapless seq.
- A public record verifies from the public chain alone, without the internal ledger.
- Removing a public record breaks the public chain, even though no internal record changed.
- A timestamp token that doesn't cover the record's batch root is rejected.
- Perf: at least 2k records/s on a dev laptop.

### WP0.4 Clock, config, scheduler (0.5 ew)

- `core/clock.py`: a `Clock` protocol with `LiveClock` and `SimClock` (stepped). No other module reads the wall clock. The ruff ban from WP0.1 already enforces that and exempts this file. It can't see method reads such as `loop.time()`, so the scheduler takes time only from the injected clock.
- `core/config.py`: WP0.1 ships env-only settings. This adds YAML files layered in the order base, env, local. Secrets come from env and never from files in the repo. OS keyring support comes later.
- `core/scheduler.py`: an asyncio cron on exchange calendars (`exchange_calendars`, plus a 24x7 calendar for crypto) that runs jobs on the injected clock.

**Tests.** A scheduler run on `SimClock` fires jobs at the expected session times across a DST change.

### WP0.5 Data gateway and PIT store (3 ew)

**PIT store** (`data/pit_store.py`):

- Bitemporal Parquet with `event_time` and `knowledge_time`, partitioned as `asset_class/venue/field/yyyy/mm`.
- DuckDB as-of reads: `get(field, ids, start, end, as_of)`.
- Appends only. A correction is written as a new row with a later `knowledge_time`.

**Instruments and universes** (`data/instruments.py`, `data/universes.py`): an instrument registry and universes per date. The ContinuousFuture type stays in the model but isn't populated until futures return.

**Gateway** (`data/gateway.py`):

- Category routing, with tool-level overrides and fallback on errors and rate limits.
- Provenance on every row.
- A `dual_source(field, …)` check (warn above 1%, block above 5%) where two sources exist, such as fundamentals. Prices have one vendor per asset class, so they're reconciled against bars built from our own live streams, and FX gets triangular checks (EUR_USD × USD_JPY against EUR_JPY).
- As-of clamps: a read past `as_of` is trimmed, and provenance records `requested_end`, `effective_end` and `clamped`.
- A company identity map that follows successor registrants (8-K12B) and ticker changes.

**Vendors** (`data/vendors/`), per decision D1:

- Alpaca for equities, ETFs and options,
- OANDA for FX,
- Coinbase for crypto,
- SEC EDGAR XBRL for fundamentals,
- FRED through ALFRED vintages, so backtests see first-published values.

Price history arrives through the WP0.10 downloaders. The gateway reads the PIT store, not the vendors' APIs, so backtests never touch the network.

**Quality checks** (`data/quality.py`): calendar gaps, spikes, staleness, crossed or zero spreads, corporate-action sanity. A failing instrument is masked in that snapshot.

**Snapshots.** `data_snapshot_id` = SHA-256 over the sorted (file, row-group, row-range) list a job read. `slickforge data freeze` writes a manifest.

**Tests**

- An as-of read never returns rows with `knowledge_time > as_of`. This is a property test over random corrections.
- Reading the same snapshot id twice gives byte-identical frames.
- Fallback really switches vendor when the primary fails.

### WP0.6 forge-sim v1 and baselines (3.5 ew)

**Strategy API** (`sim/strategy_api.py`): `Strategy.on_bar(snap: Snapshot, book: BookState) -> TargetWeights`. `Snapshot` only exposes data with `knowledge_time` at or before the bar.

**Engine** (`sim/engine.py`):

- A daily loop over aligned bars, with numba kernels for the inner step.
- Fills at the next open or a VWAP proxy.
- Charges costs, funding, financing and borrow, rolls and margin, from `costs.py`, `funding.py`, `rolls.py` and `margin.py`.

**Rule books.** Per-asset-class modules are stateless rule books (costs, lots, funding, swaps, rolls), and the engine owns all state, as in Vibe-Trading's composite engine.

**Cost models** (`sim/cost_registry.py`). Fits are versioned, each with its calibration window. Runs pin one by id in their manifest, and a fold only accepts a version calibrated before its test window.

**Projection** (`portfolio/projection.py`):

- Vol scaling first, then the nearest feasible point under the hard limits (per-asset and per-class caps, gross and net bounds), then the deadband only where it stays feasible, then a final validation that fails closed ([RL_AGENT.md](RL_AGENT.md#environment)).
- The same function runs in the sim, in the RL env and live.

**Metrics** (`sim/metrics.py`): returns, vol, Sharpe, Sortino, max drawdown, turnover, cost drag, and P&L split by asset class.

**Baselines** (`strategies/baselines/`): TSMOM (12-1, vol-targeted), ERC, 60/40 proxy, equal weight.

**Tests**

- Golden: a 2-asset, 5-day hand-computed case covering costs, funding and a roll.
- Costs are applied: same trades with costs ≥ 0 means P&L ≤ the zero-cost P&L. This is a regression guard for the FinRL bug.
- No look-ahead: perturbing every bar after t leaves decisions up to t identical.
- Determinism: the same snapshot and seed give the same result hash.
- Fill-timing invariants, as in lumibot's test suite: for every asset class and bar size, no fill uses a price from before the order, and no bar is visible before it ends.
- Cost sensitivity: runs at 1×, 2× and 3× fees, plus extra slippage, are full engine reruns, not rescaled P&L.
- Projection counterexamples:
  - a 5%-vol asset with a 20% cap stays at 20%,
  - a tightened cap beats the deadband,
  - random vectors always meet every limit after projection (property test).
- Cost model pinning: a fold can't load a cost model calibrated past its test start.

**Perf targets**

- 40 assets × 20 years daily, end to end, in under 2s.
- An env step under 50µs after numba warm-up.

### WP0.7 slick-trader RiskGate and strategy API v3 (4.5 ew)

Today strategies, the web thread and any shm writer all publish to one `order_request_queue_` (`core/trading_engine.hpp:60`), and every connector reads it. Risk runs only in `StrategyBase::submit_order` (`strategy_base.hpp:323`). `close_all_positions` skips it (`:486`), and the web thread calls `submit_order`, `set_limits` and `halt_strategy` directly (`web_server.cpp:944`, `:1108`, `:1311`).

WP0.7 starts after slick-trader 0.12, which adds Python strategies. `ScriptStrategy` is a `StrategyBase` on the worker, the scripts run on their own thread, and lock-free rings connect the two. 0.12 leaves the v3 changes to the tasks below.

**Tasks**

1. **Split the queue.**
   - Add `order_intent_queue_`, the pre-gate queue, with config keys `order_intent_queue_size` and `order_intent_queue_shm_name`.
   - Keep `order_request_queue_` as the post-gate queue that only connectors read. Connector code doesn't change.
   - The post-gate shm name is for out-of-process connectors only. Document that.
2. **RiskGate.** Add `include/slick-trader/core/risk_gate.hpp` and `src/core/risk_gate.cpp`, with `GateResult check(const Event& request, const GateContext& ctx)`. It classifies each request as cancel, reduce or open, then applies the class rules and checks in [RISK.md](RISK.md#l0-riskgate).

   Exposure checks count working orders through [reservations](RISK.md#reservations):
   - `pos`, `buy_open` and `sell_open` per instrument and sleeve,
   - updated on accept, partial fill, cancel ack, reject, expiry and replace,
   - rebuilt from broker open orders after a restart.

   It wraps `RiskManager`, which keeps its limit storage. `RiskManager::validate_order` becomes the internal implementation.
3. **OrderGateway.**
   - A new class that strategies get instead of the raw queue. `submit`, `modify` and `cancel` run the gate synchronously, since strategies already run on the StrategyManager thread, then publish to the post-gate queue.
   - `flatten(instrument)` replaces `close_all_positions`' raw publish. It's reduce-only, uses IOC limit slices inside the band, and goes through the gate. The Python `close_all_positions` maps to it too. It has gone through `validate_order` since 0.12.
4. **StrategyManager drains intents.** It drains `order_intent_queue_` on every loop iteration (external and web-originated requests), runs the gate and publishes the result. Rejects go on the bus through a new `gate` producer on `event_mux_`, so the web UI and the journal see them.
5. **API v3** (`STRATEGY_API_VERSION = 3`):
   - `initialize(const json&, PositionTracker&, PnLCalculator&, const RiskManager&, OrderGateway&)`. RiskManager becomes const, so plugins can't change their own limits.
   - Promote 0.12's core-only `IPolledStrategy` to `IStrategy` virtuals:
     - `virtual bool poll(int64_t now_ns) { return false; }`, called on every loop with the injected Clock's time. forge_bridge drains its command ring here.
     - `virtual void drain() {}`, called on stop.

     A virtual means no `dynamic_cast` across the plugin boundary.
   - Inject a `Clock` into StrategyManager and StrategyBase in place of the direct `steady_clock::now()` calls at `strategy_manager.cpp:507` and `:517`. The Python `now()` reads the same Clock.
   - Add a lockstep mode for Python strategies, in which the worker waits for the Python thread to finish each batch. That makes WP1.3 replays of a script deterministic, since quote conflation no longer depends on thread timing.
   - Update the `market_maker` and `order_stacker` plugins, `ScriptStrategy` and the `slick_trader_python` host module. `slick-trader-strategies` stays as it is; it's already stale.
6. **Web thread fix.** `POST /api/orders` publishes a request to the intent queue tagged MANUAL. `PUT .../risk`, halt and resume go through `control_queue_`, and StrategyManager applies them. The web thread no longer touches RiskManager or strategies.
   - A manual reject now happens on the worker, so REST needs an async reply path to keep returning 422.
   - 0.12's rule that a reject raised off the worker isn't forwarded to Python goes away.
7. **Default deny.**
   - An instrument or strategy without a limits entry is rejected. `risk.default_deny` defaults to true.
   - A C++ plugin isn't opened unless an enabled config names its file, the rule 0.12 already applies to Python scripts. Opening a plugin runs its own code, so the check has to come first.
   - Add limits for MANUAL, market_maker and order_stacker to `config/config_example.json`.
   - Limits load from signed JSON (WP1.6 compiles it from YAML). Unsigned limits are refused unless `environment` is `Sim`.
8. **Fix out-of-process broker registration.** In `wait_for_brokers_ready` (`trading_engine.cpp:262`), fix the null dereference on an empty read and the inverted loop condition. See change 9 in [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#required-slick-trader-changes).

**Tests** (in `tests/test_risk_gate.cpp`, plus updates to `test_order_request_routing.cpp` and `test_strategy_ownership.cpp`):

- A raw `NewOrderEvent` on the intent queue that's over its limit is rejected, and the reject shows up on the bus.
- `flatten` passes in reduce-only mode, from C++ and from a Python script, but a flatten priced outside the band is rejected.
- No limits entry means rejected.
- With the kill switch on, only reduce orders and cancels pass.
- Two sells of 75 against a long of 100: the second is classified as open and rejected under reduce-only. This is a regression test for today's `check_position_limit`.
- A sell of 150 against a long of 100 is an open order, so the position limit applies (regression test).
- Three buys of 90 with a position limit of 100: the second is rejected.
- A replace holds the larger reservation until it's acknowledged. A partial fill followed by a cancel releases exactly the remainder.
- After a restart, reservations rebuilt from broker open orders match the pre-crash state, and only cancels pass while `RECOVERING`.
- A mandate expires with working orders on both sides: opens are cancelled, and reduces and cancels still pass.
- Stale RiskState means only reduce-only orders pass.
- An order posted from the web is gated on the worker thread (TSan-clean).
- A v2 plugin, or a Python host module built against v2, is refused by the loader with a clear message.
- A plugin file with no enabled config is never opened.
- A Python probe script replayed twice in lockstep mode sends identical orders.
- Two out-of-process brokers both register, and an empty control queue at startup doesn't crash.

**Perf**, measured with slick-perfmon probes:

- gate `check` p99 under 1µs,
- intent to post-gate hop p99 under 5µs.

**Done when** all of the above is green on CI, and the CHANGELOG notes the v3 API break.

### WP0.8 slick-trader REST/WS auth (1 ew)

- `web_service.bind_address`, defaulting to `127.0.0.1`.
- `web_service.tokens_file` holds argon2 hashes. Check `Authorization: Bearer` on REST, and the token on the WS upgrade.
- An audit log of every mutating call, through slick-logger, with token id, route, body hash and result.
- The dashboard gets a token prompt and keeps the token in sessionStorage.

**Tests.** 401 without a token, 403 with a token that lacks the scope, an audit line on each mutation, and WS rejected without a token.

### WP0.9 oanda-cpp SDK (3 ew)

A new repo, `Y:\repo\oanda-cpp`, shaped like alpaca-cpp and coinbase-advanced-cpp: a C++20 static library on slick-net and nlohmann-json, with a vcpkg port.

- **v20 REST:** accounts and account summary, instruments and candles, pricing, orders (market, limit, stop, with take-profit and stop-loss on fill), trades, positions, transactions.
- **Streaming:** the pricing and transaction streams are long-lived HTTP streams of newline-delimited JSON with heartbeats. Week 1 checks whether slick-net can read a chunked HTTP stream. If it can't, that goes into slick-net first.
- **Practice and live** are separate configs, and a practice key can never be sent to the live host.
- **Rate limiting and reconnect** with backoff, using lock-free structures like alpaca-cpp's rate limiter.

**Tests.** Recorded responses for every endpoint, a stream parser test with split chunks and heartbeats, and a manual run on a practice account.

### WP0.10 C++ history downloaders (1.5 ew)

`native/downloaders/` is a small CMake project with one CLI per venue:

- `alpaca_history`: equity and ETF bars (with the feed, IEX or SIP, recorded), corporate actions, and option bars and trades where Alpaca has them (alpaca-cpp).
- `oanda_history`: FX candles, mid plus bid/ask (oanda-cpp).
- `coinbase_history`: crypto candles via `get_product_candles` (coinbase-advanced-cpp).

Each one writes zstd-compressed NDJSON per venue, instrument, field and month, plus a manifest (SDK version, request window, row counts). `data/ingest.py` loads the files into the PIT store.

- **PIT rule for backfills.** A price bar's `knowledge_time` is the bar's end time, not the download time. Otherwise every backfilled bar would look known only from today. A later download that changes a bar is stored as a correction with a later `knowledge_time`.
- **Resumable.** A re-run fetches only missing months, and it verifies existing ones by count and hash.
- **History depth.** The first run records the earliest date each venue serves per instrument. That answers the open question on Alpaca's equity and options history.

**Tests.** Golden NDJSON for a small window per venue, a resume test and a correction test.

## P1: execution path

### WP1.1 Bridge spec and generator (1 ew)

- `bridge_spec/messages.yaml` lists:
  - the header,
  - TargetBegin, TargetEntry, TargetCommit, CancelSleeve, Kill, Heartbeat,
  - Ack, Nack, ExecReport, PositionSnapshot, RiskState,
  - the enums: message type, exec_style, nack reasons, kill scope.
- `tools/gen_bridge.py` emits two files:
  - `slick-trader/include/slick-trader/forge/forge_messages.hpp`: packed structs, a 256-byte `ForgeRecord` union, and `static_assert`s on size and offsets.
  - `slickforge/bridge/codec.py`: `struct` formats, encode and decode, and the same offsets as asserts.
- Layout version in the header. Any change bumps it, and each side refuses a mismatch on Heartbeat.

**Tests.** A golden byte vector per message, decoded on both sides (the C++ test reads the vectors the generator writes).

### WP1.2 forge_bridge plugin (4 ew)

Lives in `slick-trader/strategies/forge_bridge/`, as an in-tree reference plugin built under `SLICK_TRADER_BUILD_STRATEGIES`.

**Channels.** The plugin creates two rings, `slick::spsc_queue<ForgeRecord>` cmd and evt. Their names come from the plugin config.

**poll**

- Drains cmd, runs the target assembler, steps the algos, and sends heartbeats.
- Stale-heartbeat rule: after 5s with no Python heartbeat, finish the current slice and start no new parents.

**Target assembler**

- Begin, Entries, Commit, with a count and checksum check.
- A persisted generation per sleeve and account. A target at or below the last accepted generation is Nacked `STALE_GENERATION`. The generation is fsynced to the bridge journal before the Ack.
- Nack when the target carries no L2 clearance, when its signature doesn't verify, when the target has expired, on an unknown instrument, or on a layout mismatch.

**Parent manager.** Per sleeve and instrument, it diffs the target against PositionTracker and creates or replaces the parent order.

**Recovery.** On start the bridge is `RECOVERING`:

1. It replays its journal.
2. It queries broker open orders and positions.
3. It adopts or cancels unmatched child orders.
4. It rebuilds the gate's reservations.

Only then does it accept targets.

**Hedge groups.** Entries that share a `hedge_group` are sliced in lockstep inside `max_leg_imbalance_bp` ([SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#rules)).

**Algos** (`algos/twap.hpp`, `algos/limit_chase.hpp`) run on the injected clock. They respect `max_participation_bp` and `limit_band_bp`. If the window ends unfilled, the remainder is reported.

**Publishers**

- An ExecReport per fill.
- PositionSnapshot every 5s and on change.
- RiskState every 1s. It reads gate and monitor state, which works because both run on the same thread.

**Order ids.** `client_order_id = forge_<sleeve>_<generation>_<n>`, routed back by the existing name prefix.

**Tests** (unit tests on a fake clock, plus replay tests from WP1.3):

- A repeated message for the last generation is acked again without trading.
- An older generation is Nacked, including after a bridge restart.
- Crash tests. The process is killed at four points:
  - after a child submit, before its ack,
  - after the ack, before a fill,
  - after a fill, before the journal write,
  - halfway through assembling a target.

  In every case, recovery ends with no duplicate orders, positions that match the broker, and nothing trading toward an older generation.
- A hedge group whose short leg lags pauses the long leg at the imbalance bound.
- A half-sent target is dropped.
- An expired target is Nacked.
- TWAP slices sum to the target.
- Chase reprices stay inside the band.
- A heartbeat loss stops new parents.
- Every child order goes through the gate.

### WP1.3 Event-time replay harness (2 ew)

- A recorder, `tools/record_events`, that taps `event_mux_` to a file using `EventSerializer`.
- `ReplayDriver` reads recorded events, steps the injected Clock to each `event_time_ns`, and calls `StrategyManager::process_event()` (`strategy_manager.cpp:619`).
- `ReplayBroker` fills post-gate orders against the recorded book, at the touch with configurable latency, and uses the L3 queue position from slick-orderbook when MBO is present.
- Fixtures: one recorded Coinbase session, and one CME session captured from slick-sim-cme replaying a PCAP.

**Tests.** Two runs of the same recording give identical fills, and a known TWAP case gives the expected schedule.

### WP1.4 L1 monitor scopes (1.5 ew)

- `src/core/risk_monitor.cpp` tracks loss vs HWM per sleeve, account and global, broker margin vs projected margin, data staleness and broker health.
- Per-asset-class breach policies come from config (the table in [RISK.md](RISK.md#l1-monitor)), and they set the reduce-only, cancel and flatten flags that the gate reads.
- It replaces the per-strategy logic in `check_loss_limits()` (`strategy_manager.cpp:670`).

**Tests.** Each policy row triggers the expected flags. A stale feed puts the account into reduce-only mode within 2s.

### WP1.5 Python bridge client (1.5 ew)

`bridge/client.py`:

- Attaches with `SpscQueue(name=..., element_size=256)`.
- `send_target(tp) -> Ack | Nack`, with a timeout.
- Persists the last sent generation per sleeve and account in the ledger. After a reconnect it resends only the newest generation.
- A heartbeat task, and an event reader task that writes ExecReports to the ledger.
- A RiskState cache with a staleness flag. `send_target` refuses to send if the state is stale.

`bridge/reconcile.py` compares ledger positions against PositionSnapshot every 5s and against the broker at the close. A persistent mismatch sends `Kill(scope=sleeve, target=<sleeve>)`.

**Integration test.** A tiny C++ host (`forge_bridge_host`) runs the plugin with a fake broker. pytest starts it and drives targets end to end on Windows and Linux CI.

### WP1.6 Allocator, L2 risk, limits (2 ew)

- `portfolio/allocator.py`: combines sleeves into a book under each sleeve's risk budget. Sleeves without enough resolved signals get zero weight. Every scale-down is logged as a diff.
- `risk/l2.py`:
  - gross and net leverage, per-class caps, concentration and correlation clusters,
  - historical and EWMA VaR and ES,
  - liquidity (share of ADV), event blackouts.

  A soft failure is projected onto the limits. A hard failure rejects.
- `risk/recheck.py`: compares a book after advice with the draft on the enforced measures (net per asset class and underlying, ES99, worst stress loss, Greeks per underlying, gross). An advice item that raises any of them is converted, so a veto on a hedge leg becomes a scale-down of the whole group. If that still fails, the item is dropped and logged.
- `risk/stress.py`: linear revaluation for non-options, plus historical replays.
- `risk/limits.py`: authors limits in YAML. `slickforge limits sign` compiles them to canonical JSON plus an owner signature, and that file is what slick-trader loads. Tightening can be signed by the ledger key. Loosening needs the owner key. Mandates ([RISK.md](RISK.md#mandates)) ship in the same signed file, so the gate enforces them with no extra channel.

**Tests**

- Property test: the projected book always meets every limit, including the counterexamples in [RL_AGENT.md](RL_AGENT.md#environment).
- Vetoing the short leg of a long/short pair is converted into a group scale-down, because the veto on its own raises net exposure.
- Stress golden values.
- A loosened limit signed only by the ledger key is refused.

### WP1.7 First sleeve end to end (1.5 ew + 20 paper days)

- The sleeve is TSMOM on BTC and ETH spot, running as the daily scheduler job. Each run goes:
  1. snapshot,
  2. sleeve,
  3. Allocator,
  4. L2,
  5. bridge,
  6. slick-trader (`environment: Sim`, Coinbase pointed at slick-sim shadow),
  7. fills,
  8. ledger,
  9. a reconciliation report.
- A runbook (`docs/RUNBOOK.md`) covers start order, the kill-switch drill, re-arm and restart recovery from the journal.
- The sim-vs-paper tracking-error job replays the day's targets in forge-sim and compares the result with the bridge fills.

**Exit.** The P1 criteria in [ROADMAP.md](ROADMAP.md#p1-execution-path).

## P2: RL v1 and asset breadth

### WP2.1 Alpaca and OANDA connectors (5 ew)

Two new brokers in slick-trader, registered with `SLICK_TRADER_REGISTER_BROKER` behind `SLICK_TRADER_ENABLE_ALPACA` and `SLICK_TRADER_ENABLE_OANDA`. `BrokerId::ALPACA` already exists, and `OANDA` is added.

**Alpaca** (`src/brokers/alpaca/`, on alpaca-cpp, 3 ew):

- **MD connector.** Stock trade, quote and bar streams. OPRA option quotes through `alpaca-options-streaming-cpp`. Asset and option-contract definitions become `InstrumentDefinitionEvent`.
- **Order connector.**
  - Trading API v2 orders: market, limit and stop, plus `opg`/`cls` time in force for auction orders.
  - Multi-leg option orders.
  - The trade-updates stream, which becomes acks, fills, cancels and rejects.
- **Account.** Positions, buying power, pattern-day-trader flags and the market clock, all feeding L1.
- **Paper first.** Paper and live keys are separate configs.

**OANDA** (`src/brokers/oanda/`, on oanda-cpp, 2 ew):

- **MD connector.** The pricing stream becomes quotes. Instrument details (pip location, unit precision, margin rate) become `InstrumentDefinitionEvent`.
- **Order connector.** Market and limit orders in units. The transaction stream becomes fills, with financing recorded.
- **Account.** Margin used and available, and financing (rollover) per position, feeding L1.

**Tests.** Unit tests replay recorded REST and stream payloads for each connector. Integration runs on Alpaca paper and an OANDA practice account, manual or nightly, not in CI.

### WP2.2 Instrument definition fields (1.5 ew)

- Extend `InstrumentDefinitionEvent` with asset class, expiry, strike, right, underlying, FX base and quote, and funding id. Add a `CorporateActionEvent`.
- An event layout change bumps the API version (see the note in `core/broker_status.hpp`). Release it together with the slick-trader-cme and slick-trader-ice versions that fill the new fields.
- Update the Python mirror in `data/instruments.py` and the bridge spec if it's referenced there.

### WP2.3 Bridge algos v2 (1.5 ew)

POV and CLOSE_AUCTION (Alpaca `opg`/`cls` orders), each with replay tests. ROLL waits until futures come back.

### WP2.4 RL env and features (3 ew)

- `rl/features.py`: the feature blocks from [RL_AGENT.md](RL_AGENT.md#environment), with trailing z-scores computed only from past data.
- `rl/env.py`: a Gymnasium env over forge-sim, with mask handling, randomized costs (±50%), random-start episodes of 1 year, and the reward from the doc.
- `rl/policy.py`: an SB3 custom features extractor with a shared per-asset MLP plus cross-asset attention. Its output is a per-asset action.

**Tests**

- `gymnasium.utils.env_checker` passes.
- The no-look-ahead test (same as the WP0.6 guard).
- Holding a zero action with no trades gives reward 0.
- A round-trip trade's reward equals minus its costs.
- Masked assets never get weight.

### WP2.5 RL training pipeline (3 ew + compute)

- `rl/folds.py`: expanding walk-forward folds (train, then 1 year of validation, then 1 year of test).
- `rl/train.py`: PPO and SAC × 5 seeds. Optuna runs inside the train/validation ranges only. Runs execute in parallel processes.
- `rl/ensemble.py`: averages actions across members.
- Each fold's manifest pins a `cost_model_id` calibrated before its test window, plus the feature-pipeline version and the normalization statistics. Results under later cost fits go in a separate retrospective-sensitivity section, which the promotion bar ignores.
- Report: OOS per fold vs the baselines, deflated Sharpe, drawdown comparison (the promotion bar in [RL_AGENT.md](RL_AGENT.md#training-protocol)).
- `rl/registry.py`: a Postgres table plus the object store. It records the code hash, config, snapshot ids, fold metrics and members.

**Tests.** A tiny 3-asset, 3-year run on CI finishes in under 10 minutes and writes a complete registry entry.

### WP2.6 RL inference and monitors (1.5 ew)

- `rl/infer.py`: the daily job. It refuses to run without a registry entry. It applies the graded risk-off overlay and emits sleeve weights.
- `rl/monitor.py`: PSI drift per feature, the sim-vs-live tracking-error job, and an auto-demotion hook into `risk/promotion.py`.

### WP2.7 Promotion pipeline (2.5 ew)

- `risk/promotion.py`: a stage machine per sleeve, with gate evaluators for backtest, robustness, paper and pilot that read their evidence from the ledger.
- `risk/robustness.py`: walk-forward, sensitivity grid, deflated Sharpe, PBO via CSCV, bootstrap, 2× cost stress, regime split.
- `slickforge approve --sleeve X --to pilot` signs with the owner key and commits a mandate: account, limits, expiry ([RISK.md](RISK.md#mandates)). When it expires, the sleeve goes reduce-only and back to paper. `slickforge rearm` works the same way for the kill switch.

**Tests.** A sleeve can't skip a stage. Auto-demotion fires on a simulated drawdown. An approval without the owner signature is refused. An expired mandate denies orders.

## P3: LLM desks (can start right after P0)

### WP3.1 LLM gateway (2 ew)

`agents/llm/gateway.py`:

- **Provider adapters:** Anthropic first, then OpenAI-compatible and Ollama.
- **Routing:** by tier (deep, standard, fast, local, per [ARCHITECTURE.md](ARCHITECTURE.md#components)).
- **Calls:** prompt caching, structured output from pydantic schemas through tool/JSON-schema mode, and retries on transient errors only.
- **Budgets and accounting:** token and dollar budgets per run and per tenant, enforced before each call. Cost and token counts per call go to the ledger.
- **Cassettes and replay cache:** recorded calls keyed by request hash. CI never calls a live model, and re-running a past day replays the same text at no cost (lumibot keeps a similar replay cache).
- **Fail closed:** if a run's budget is exhausted, or the provider doesn't report usage, the run stops with a failure record. A run interrupted by a crash is quarantined.

### WP3.2 Agent runtime (3 ew)

- `agents/graph/desk.py`: builds a LangGraph from a desk spec (analysts, debate, head), with parallel analysts and a bounded debate that has a convergence check. The abstain path writes a record.
- `agents/tools/registry.py`: capability-scoped tools per role (the matrix in [AGENTS.md](AGENTS.md#capabilities)), plus `list_skills` and `load_skill`.
- `agents/untrusted.py`: wraps web, news and customer text as labelled data. A role that reads untrusted text can't hold write tools.
- The head writes Idea and Signal through the ledger writer. The data snapshot id, prompt hash and model ids are attached automatically.
- Agent specs are Markdown files with frontmatter (tier, tools, max_steps, timeout), and desk specs are YAML task DAGs ([AGENTS.md](AGENTS.md#agent-specs-evidence-and-run-guards)).
- `agents/evidence.py`: an evidence store with ids per tool result, a claim audit (figures must match cited evidence, plus an LLM check of qualitative claims), and pointerization of old results when context is tight.
- Run guards: stop after 8 tool calls with no new result, refuse an identical failing call, and write a `review` record for unreadable output.

**Tests** (with a fake LLM):

- The graph runs through the right path.
- `max_rounds` is honoured.
- An analyst trying to call `write_signal` gets a capability error.
- A prompt-injection corpus (news containing tool-call instructions) changes no tool calls.
- A figure with no citation fails the claim audit.
- 8 tool calls with no new result stop the run.
- Unparseable output writes a `review` record, never a Hold.

### WP3.3 Desk data (3 ew)

- News ingest with triage tags (fast tier).
- SEC EDGAR XBRL fundamentals keyed by acceptance timestamp.
- Crypto funding and flows, the macro release calendar and FRED series.
- Info-grade computation (A/B/C) from coverage and history length.
- Options chain snapshots from Alpaca (OPRA), once the Alpaca connector lands, for the P5 options desk.

### WP3.4 Desks v1 (4 ew)

- `skills/` for the crypto desk, the Equity Value Committee (personas, template, veto list, abstain rule) and the macro desk. Each has a SKILL.md, a contract.json and its tools.
- `agents/desks/*.yaml` desk specs, registered with the scheduler.
- An eval set per desk, shaped like lumibot's `agent_eval_cases`. Each case has:
  - a frozen fixture (snapshot id),
  - a machine contract (for example "no write tools", "must abstain", "must cite evidence ids"),
  - a judge rubric,
  - a required repetition count.

  A case passes only if it passes on 4 of 5 runs, since one lucky run proves little. Each desk has 20-40 cases, run nightly against live models with a cost cap. Code checks the machine contract, and an LLM judge only grades prose.

### WP3.5 Scorekeeper and calibration (2.5 ew)

- `agents/scorekeeper.py` settles each signal under its `scoring_contract` ([AGENTS.md](AGENTS.md#scoring-and-calibration)):
  - entry at the first final price after the anchored publication time,
  - exit after `horizon_sessions`,
  - return measured against the Signal's benchmark, and the predicted event.

  It writes score records keyed by scoring identity.
- Abstains are left out of Brier and calibration, and counted in coverage.
- `agents/clusters.py`: merges overlapping, correlated signals into clusters for the effective N, with block-bootstrap intervals.
- Calibration: an isotonic fit per identity, refit weekly, capped at 0.6 below an effective N of 50.
- Feeds the Allocator weights (shrinkage, a minimum effective N of 30).

**Tests**

- A signal enters after its timestamp token's time, never before.
- Thirty signals on one instrument with overlapping windows count as one cluster.
- Changing the scoring contract starts a new series instead of rewriting old scores.

### WP3.6 Memory, reflection, thesis monitor (2 ew)

- A `lessons` table in pgvector. Retrieval always filters on `as_of < decision_time`, there's a top-3 cap, and lessons that hurt scores decay.
- The Reflector assigns blame to the agent whose claim failed.
- `agents/thesis.py`: assumption status, red lines with pre-committed actions sent to the Allocator, and the snapshot-to-snapshot drift check.
- Ideas are immutable. New evidence writes a new revision linked by `revision_of`, and the drift check compares two revisions, as Vibe-Trading's research artifacts do.
- `agents/attention.py`: evaluates saved conditions (price, indicator, time, event) in code on every bar or tick, and wakes a desk only when one fires.

**Tests.** A replay run at time t never retrieves a lesson created after t.

### WP3.7 Risk committee (1 ew)

Three debaters and a judge produce `RiskAdvice`. The Allocator applies `min(1, scale)`. Then `risk/recheck.py` (WP1.6) compares the result with the draft on every enforced measure, and converts or drops any advice that would raise one.

**Tests**

- Random advice never raises net exposure per asset class, ES99, worst stress loss or Greeks.
- Vetoing one leg of a hedge group becomes a group scale-down.

### WP3.8 Quant lab: codegen sandbox and validators (2.5 ew)

- `agents/quantlab/`: the strategy developer role writes code against `sim/strategy_api.py`.
- **Sandbox** (decision D6): a container with `--network none`, a read-only data mount, no credentials, and CPU/memory/time limits. There's a Windows fallback.
- **Validators**, run before any backtest:
  - an import allowlist,
  - no wall-clock calls and no unseeded randomness,
  - an AST check for an extra shift on returned targets, adapted from Vibe-Trading's `backtest/signal_timing.py` (MIT, with attribution),
  - a future-masking replay: rerun with every bar after t replaced, and require identical decisions up to t.
- **Output:** a StrategySpec plus code, a backtest report and the gate results, all in the ledger.

**Tests.** A seeded look-ahead strategy is rejected. A strategy importing `socket` is rejected. A clean TSMOM spec passes.

## P4: Hub v1

### WP4.1 Hub skeleton (2 ew)

- `hub/app.py` (FastAPI) with its own Postgres database: tenants, users, entitlements, API keys (argon2), quotas.
- User auth via an OIDC provider (decision D2). Rate limiting per key.
- Deployed separately, with no network route to the trading core.

### WP4.2 Publish pipeline and replication (2.5 ew)

**In the core.**

- `publish/compliance/` runs the lexicon and classifier checks, plus the structural checks from [SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md#publish-pipeline).
- A publication record goes to the ledger, which starts the embargo clock. L2 reads publication times to enforce the embargo on house sleeves.
- `publish/public_view.py` turns a Signal into a PublicSignal, the only shape that leaves the core. It runs when each signal is created, from the start of P3, so public records exist and are timestamped long before launch. A record that later fails compliance is published as withheld: the payload is hidden and the commitment is kept, so the public chain stays contiguous. It drops price fields for any venue whose `licenses.display` flag is false. The compliance check rejects a vendor price anywhere in the text, using the claim audit's evidence ids.

**Replication.** A core job pushes public records (WP0.3) to the hub's ingest endpoint. The hub verifies the publication-key signature, the public chain link and the timestamp token, and rejects anything else. It never sees internal records. Nothing flows from the hub back to the core, except the kill request the core polls for.

**Merkle roots.** The daily Merkle root of the public chain goes to the website and a public git repo. `/v1/proofs` serves inclusion proofs and timestamp tokens.

### WP4.3 Channels (3 ew)

- REST and WS endpoints from the signal product doc.
- Webhooks: HMAC-SHA256 over the timestamp and body, exponential retry, and a dead-letter view.
- An MCP server (`hub/mcp_server.py`, official Python MCP SDK) with `list_products`, `get_latest_signals`, `get_idea` and `get_scorecard`. `run_instance` waits for T2.
- Alerts: a Telegram bot, a Discord webhook and transactional email.

### WP4.4 Dashboard (4 ew)

Lives in `web/hub/` (decision D3).

- Idea cards, product pages and scorecards (calibration chart, paper equity curve), plus account and API-key management.
- Every number comes from the API, which comes from the ledger. No performance figure is computed client-side.

### WP4.5 Billing (1.5 ew)

Stripe subscriptions per product, with entitlement sync through Stripe webhooks. Metered usage is wired up but stays off until T2.

### WP4.6 Launch readiness (2 ew + external)

- A legal review package: products, disclaimers, the conflict policy, marketing copy.
- A retraction runbook: retract, notify, and write a ledger correction.
- A security review and pen test of the hub.
- A load test (p99 delivery latency, webhook fan-out).
- The incident drill from the P4 exit criteria.

## P5 (scoped later)

T2 tenant workers and metering, the options desk (chains, IV surface, Greeks, full-reval stress), RL v2 with LLM features, the customer-side executor, and Hyperliquid order entry. Each gets its own WP breakdown when P4 exits.

## Performance budgets

| Path | Budget |
|---|---|
| RiskGate check | p99 < 1µs |
| intent to post-gate hop | p99 < 5µs |
| Python → C++ target delivery (40 entries) | p99 < 1ms |
| forge-sim 40 assets × 20y daily | < 2s |
| RL env step | < 50µs |
| ledger append | ≥ 2k records/s |
| hub signal fan-out to WS | p99 < 500ms |

## Decisions

Settled on 2026-11-28:

| # | Decision | Outcome |
|---|---|---|
| D1 | data and execution venues | Alpaca for equities, ETFs and options; OANDA for FX; Coinbase (coinbase-advanced-cpp) for crypto. Execution goes through the same venues. History comes in through C++ downloaders (WP0.10). Futures are deferred. |
| D2 | hub user auth | a managed OIDC provider |
| D3 | hub frontend | Preact + Vite, same as the slick-trader dashboard |
| D4 | futures venue | deferred with futures: CME adapters or IBKR, decided when futures return |
| D5 | hosting | core on a dedicated box, hub on managed cloud |
| D6 | codegen sandbox on Windows | Docker/WSL with `--network none`, and a Job Object plus a firewall block as fallback |
| D7 | Python broker sidecar | dropped: every v1 venue has a C++ SDK |

Still open:

- **Vendor data terms.** Alpaca's and OANDA's agreements were read on 2026-11-28 (see [SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md#data-licensing)). Still needed:
  - written answers from Alpaca, OANDA and Coinbase to the four questions listed there, before WP4.2,
  - the Alpaca Order Form declaring Non-Display Use (automated trading and AI-agent analytics), before the first Alpaca-fed sleeve or desk runs on paper.
- How far back does Alpaca's history go? We expect stock bars from around 2016 and options from around 2024. WP0.10 records the real dates, which set the first RL fold and limit stress replays.

## Risks

| Risk | Mitigation |
|---|---|
| Alpaca's history is short (stocks from about 2016, options from about 2024, to be confirmed) | RL folds start where every class has data; the 2008 stress replay becomes a synthetic shock; options backtests wait for the options desk |
| One price source per asset class, so there's no independent check on prices | reconcile vendor history against bars built from our own live streams; FX triangular checks; dual-source checks stay for fundamentals |
| slick-net can't read OANDA's chunked HTTP streams | check it in week 1 of WP0.9, and add chunked streaming to slick-net if needed |
| GPL code ends up in an MIT codebase | lumibot is a reference only; no imports; any GPL component runs as a separate process after a license check |
| The API v3 break ripples into the private adapters | the WP0.7 change touches strategies only; adapters are affected only by WP2.2, released in lockstep |
| LLM cost per desk run | budgets enforced in the gateway, the fast tier for triage, caching, eval-gated prompt changes |
| RL doesn't beat the baselines | it's fine: it stays in research, and the baselines themselves are deployable sleeves |
| The forward record is too short for launch | start P3 desks right after P0, since the record is the real long pole |
| Vendor terms forbid showing prices to customers (Alpaca "Customer Output", OANDA Internal Use only) | price-free public payloads by default, per-venue display flags, written vendor confirmation before WP4.2 |
| Regulatory scope changes the product | T1 and T2 are separable in code. Legal review happens before WP4.6, not after |

## Timeline

Indicative, with 2 C++ and 2 Python engineers:

| Weeks | C++ track | Python track |
|---|---|---|
| 1-4 | WP0.7-WP0.10 | WP0.1-WP0.6 |
| 5-9 | WP1.1-WP1.4, start WP2.1 | WP1.5-WP1.7, WP3.1-WP3.2 |
| 10-18 | WP2.1-WP2.3 | WP2.4-WP2.7, WP3.3-WP3.8 (desks live on paper by ~week 14) |
| 18-28 | support, P5 prep | WP4.1-WP4.6 |
| ~40 | | earliest launch: 6 months of forward record from week 14 |

Total build is about 87 ew: P0 20.5, P1 13.5, P2 18, P3 20, P4 15.

## First two weeks

**C++ track**

1. Ship slick-trader 0.12 (Python strategies) first. Then WP0.7 tasks 1 and 2: queue split and RiskGate with the existing checks. Gate tests, including the `close_all_positions` regression test.
2. WP0.7 task 5: the API v3 signature, `poll`/`drain` and Clock injection. Migrate the two in-tree plugins and `ScriptStrategy`.
3. In parallel, the second C++ engineer builds the WP0.10 Coinbase and Alpaca downloaders first, since both SDKs are ready. Then WP0.9 oanda-cpp, starting with the check that slick-net can read OANDA's chunked streams.

**Python track**

1. WP0.1 bootstrap, and the WP0.2 schemas with property tests.
2. WP0.3 ledger writer and verify. WP0.4 clock.
3. WP0.5 PIT store skeleton, loading Coinbase candles from the WP0.10 downloader. That's enough for WP0.6 to start in week 3.
