# Design review: v1 to v2

v1 (now in [legacy/](legacy/)) read like a survey of popular projects. It didn't know about the slick-trader stack we already have, and it put an LLM in charge of things that need to be deterministic. v2 keeps the good intent (agent teams, debate, RL, risk) and changes who is allowed to do what.

## v1 gaps

| # | Gap | Where in v1 | v2 fix |
|---|---|---|---|
| 1 | Equity-only model: 10-K, P/E and DCF, with nothing for futures roll/margin, option chains, FX pips or perp funding | [legacy/ARCHITECTURE.md](legacy/ARCHITECTURE.md) §2.2 | [INSTRUMENTS_AND_DATA.md](INSTRUMENTS_AND_DATA.md) |
| 2 | LLM Supervisor called on every live loop iteration, then `time.sleep` | [legacy/ARCHITECTURE.md:920](legacy/ARCHITECTURE.md#L920), [:953](legacy/ARCHITECTURE.md#L953) | LLMs off the order path ([ARCHITECTURE.md](ARCHITECTURE.md#design-rules)) |
| 3 | Supervisor makes the final call after the risk manager | [legacy/ARCHITECTURE.md:412](legacy/ARCHITECTURE.md#L412) | risk is last and mandatory ([RISK.md](RISK.md)) |
| 4 | Risk checks hard-coded to pass, VaR on `np.random.normal`, yfinance calls inside a risk check | [legacy/IMPLEMENTATION_GUIDE.md:994](legacy/IMPLEMENTATION_GUIDE.md#L994), [:1018](legacy/IMPLEMENTATION_GUIDE.md#L1018), [:1030](legacy/IMPLEMENTATION_GUIDE.md#L1030) | deterministic L0 to L2 risk ([RISK.md](RISK.md)) |
| 5 | Backtest loop on `iterrows`, separate from live, with no PIT data or look-ahead guard | [legacy/ARCHITECTURE.md:876](legacy/ARCHITECTURE.md#L876) | forge-sim shared with RL and live cost model ([RL_AGENT.md](RL_AGENT.md)) |
| 6 | RL trader fed 6 features (close, volume, RSI, MACD, PE, ROE) it was never trained on | [legacy/IMPLEMENTATION_GUIDE.md:760](legacy/IMPLEMENTATION_GUIDE.md#L760) | one env for training and inference ([RL_AGENT.md](RL_AGENT.md)) |
| 7 | No ledger, no agent scoring or calibration, no promotion gates | n/a | [AGENTS.md](AGENTS.md#scoring-and-calibration), [RISK.md](RISK.md#promotion-pipeline) |
| 8 | Infra for day one: Kafka/RabbitMQ, Redis, Postgres, Timescale, Influx, Feast, MLflow | [legacy/slickforge_sprint_plan.md](legacy/slickforge_sprint_plan.md), [legacy/ARCHITECTURE.md](legacy/ARCHITECTURE.md) §7 | Postgres + Parquet/DuckDB ([ARCHITECTURE.md](ARCHITECTURE.md#stack)) |
| 9 | Stale stack: langchain 0.1.0, langgraph 0.0.20, AutoGen mixed in, gpt-4o-0125-preview and O1-preview | [legacy/IMPLEMENTATION_GUIDE.md:24](legacy/IMPLEMENTATION_GUIDE.md#L24), [legacy/ARCHITECTURE.md:1393](legacy/ARCHITECTURE.md#L1393) | current LangGraph, tiered provider-agnostic gateway |
| 10 | README links to `docs/*.md` that didn't exist, PROJECT_SUMMARY lists missing `slick_names*.md` | [legacy/README_v1.md:156](legacy/README_v1.md#L156), [legacy/PROJECT_SUMMARY.md:28](legacy/PROJECT_SUMMARY.md#L28) | new README index |
| 11 | 12-week sprint plan vs 12-month roadmap, return KPIs like Sharpe > 2 and win rate > 60% | [legacy/slickforge_sprint_plan.md:10](legacy/slickforge_sprint_plan.md#L10), [legacy/PROJECT_SUMMARY.md:313](legacy/PROJECT_SUMMARY.md#L313) | exit criteria and process KPIs ([ROADMAP.md](ROADMAP.md)) |
| 12 | No place for the existing C++ engine, simulator or shm libraries | n/a | [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md) |

## What we borrowed, and from where

| Idea | From | Used in |
|---|---|---|
| Analyst → bull/bear debate → manager → trader → risk debate → judge flow; typed debate sub-states; per-role memory; deep/quick model split | TradingAgents 0.x (last Python release 0.7.1), FareedKhan multi-agent-trading-system | desk graph template, risk committee ([AGENTS.md](AGENTS.md)) |
| Category-based vendor routing with fallback (`route_to_vendor`) | TradingAgents 0.x `dataflows/interface.py` | data gateway |
| Unreadable output becomes `REVIEW`, never a silent Hold; 5-tier rating scale | TradingAgents 0.7.1 `agents/rating.py` | review records, retail rating label |
| Settlement: enter at the first final close after the decision, exit N sessions later, score alpha vs a benchmark, with immature/gap/unsettleable states | TradingAgents 1.0 `src/engine/settlement.ts` | scorekeeper ([AGENTS.md](AGENTS.md#scoring-and-calibration)) |
| Agents as Markdown files (tier, tool allowlist, step cap); every tool result gets an evidence id that claims must cite; old data results shrink to pointers when context is tight | TradingAgents 1.0 `specs/agents/`, `src/contracts/citations.ts`, `src/agents/budget.ts` | agent specs, evidence store, context budget ([AGENTS.md](AGENTS.md#agent-specs-evidence-and-run-guards)) |
| Claim audit: an auditor checks a report's claims against the raw tool data | FareedKhan multi-agent-trading-system | claim audit before an Idea is written |
| Parallel persona committee with a fixed report template | ai-berkshire `skills/investment-team.md` | Equity Value Committee |
| A/B/C information grade, 8-item veto list, "leave it blank rather than fake certainty" | ai-berkshire `investment-team.md`, `investment-checklist.md` | every desk |
| Two sources per key number, 1% discrepancy warning, Decimal arithmetic | ai-berkshire `/financial-data`, `tools/financial_rigor.py` | data gateway |
| Thesis with testable assumptions, red lines with pre-committed actions, drift check on evidence | ai-berkshire `thesis-tracker.md`, `thesis-drift.md` | thesis monitor |
| SKILL.md skills loaded on demand, tool contracts, MCP server | Vibe-Trading (`agent/src/skills`, `schema/tool_contracts`, `vibe-trading-mcp`) | skills, hub MCP |
| Source auto-fallback with provenance, frozen replays, train/freeze/holdout | Vibe-Trading | PIT store, `data_snapshot_id`, promotion gates |
| Sandboxed codegen, market rules (funding, margin, limits) in the engine, broker profiles with read/sim/live capability | Vibe-Trading | quant lab sandbox, forge-sim, autonomy tiers |
| Live mandates: proposed by an agent, committed by a human, bound to an account, with limits and an expiry; paper permission never grants live; read-only by default | Vibe-Trading `src/api/live_routes.py`, `src/live/order_guard.py`, `src/trading/profiles.py` | mandates ([RISK.md](RISK.md#mandates)) |
| LLM spend limits that stop the runner when exhausted or when usage isn't reported; crash-interrupted decisions held for inspection; stop after 8 tool calls with no new result | Vibe-Trading live runner and research workflow guard | LLM gateway, run guards |
| Hash-chained ledger that refuses to extend a broken chain | Vibe-Trading `src/governance/ledger.py` | ledger writer |
| Cost scenarios that rerun the engine; a selection plan hashed before the test window opens; immutable research revisions | Vibe-Trading Research Lab and research artifacts | robustness gates, Idea revisions |
| Composite engine with shared capital and stateless per-market rule books; an AST check for an extra shift on strategy outputs | Vibe-Trading `backtest/engines/composite.py`, `backtest/signal_timing.py` | forge-sim, quant lab validators |
| Turbulence index, rolling retrain, log-return portfolio reward with commission models | FinRL `preprocessors.py`, `env_portfolio_optimization.py` | RL agent |
| PIT operator, exchange cost model, nested daily/intraday executor, Alpha158 factors | qlib | PIT store, cost model, bridge algos, quant generators |
| A written fill-timing contract (fill at the next price after the order; a bar is readable only after it ends), with an invariants test across sources, asset classes and bar sizes | lumibot `docsrc/backtesting.how_orders_fill.rst` | forge-sim |
| Tool-level as-of clamps that report `requested_end`, `effective_end` and `lookahead_clamped`; ALFRED vintages for macro series; a successor-registrant map for SEC filers | lumibot agent tools, `lumibot/fundamentals/company_records.py` | data gateway ([INSTRUMENTS_AND_DATA.md](INSTRUMENTS_AND_DATA.md#point-in-time)) |
| Agent eval cases with a machine contract, a judge rubric and required repetitions; saved attention conditions that code watches, so no model runs on a timer | lumibot `agent_eval_cases/`, agent attention tools | desk evals, thesis red lines |
| Ed25519 owner-signed records with key ids and rotation | slick-premium-license | ledger signing |

## What we didn't borrow

- **Extracting the decision with a second LLM call** (TradingAgents' original `SignalProcessor`, still in FareedKhan's notebook; 0.7 moved to structured output with a deterministic fallback parser). It can mangle the decision and adds cost. Heads write structured output.
- **"Avoid Hold" prompts** (earlier TradingAgents research manager and risk judge; 0.7.1 rewrote them to allow Hold when the evidence is balanced or thin). They push toward action. v2 makes abstain an honest, scored answer.
- **In-memory Chroma memory with no date filter** (TradingAgents before 0.7, still in FareedKhan's notebook). It's lost on exit and can recall the future in a backtest. v2 uses pgvector with `as_of`. TradingAgents 0.7 moved to an append-only log settled by decision date, which is close to what we do.
- **Reflecting every agent against one scalar return.** v2 gives credit or blame to the agent whose claim failed.
- **The lead's unweighted average of persona scores** (ai-berkshire). v2 weights agents by forward, calibrated performance.
- **FinRL's cost-free portfolio env, same-close fills, dollar reward, argmax-Sharpe model pick, all-or-nothing turbulence liquidation, and fixed-lag fundamentals.** See the table in [RL_AGENT.md](RL_AGENT.md#finrl-pitfalls-we-avoid).
- **Self-reported brokerage screenshots as a track record** (ai-berkshire README). v2 sells only a signed, forward ledger.
- **Agents that place orders themselves** (lumibot `allow_trading=True`). It's convenient, but it puts an LLM on the order path. v2 agents only write artifacts.
- **lumibot as a dependency.** It's GPL-3.0 and SlickForge is MIT, so we take ideas, not code. If we ever run lumibot, for example as a broker sidecar, it runs as a separate process after a license check.
- **TradingAgents 1.0's hosted data layer.** Its research leans on the Tauric API. We keep our own PIT store so every input has a snapshot id.
- **slick-sim as a backtester.** It has no sim clock or fee model and stamps with the wall clock. It's a good shadow venue, not a research engine.

## Notes on the sources

All reference projects were read from local clones in `Y:\repo` on 2026-11-28:

| Repo | Version read | License |
|---|---|---|
| TradingAgents | 1.0.1 (`121265d`); the 0.x design at 0.7.1 (`3e44faa`) | Apache-2.0 |
| TradingAgents-CN | `f0d3b8c` | mixed, check per component |
| Vibe-Trading | `d08b8a4d` | MIT |
| multi-agent-trading-system (FareedKhan) | `6ae0c4b` | MIT |
| ai-berkshire | `1a4a44727` | MIT |
| FinRL | `d08e638` | MIT |
| FinRL-Trading | `4409abe` | Apache-2.0 |
| qlib | `b9431451` | MIT |
| lumibot | 4.6.108 (`d11424709`) | GPL-3.0 |

- **TradingAgents 1.0 is a rewrite.** It's now a TypeScript research assistant: parallel Equity, Macro, Quant and Risk agents, Markdown skills, and cited sources. The bull/bear trading graph is gone, so the graph design we borrow comes from 0.x. By 0.7.1, the debate-round wiring and the risk judge's report fields were already fixed.
- **FinRL, rechecked at `d08e638`.** The cost-free portfolio env and the dead adaptive-turbulence code are still there. The Dow tutorial moved to point-in-time constituents in October 2026.
- **Vibe-Trading.** Its sandbox covers macOS (Seatbelt) and Linux (bwrap, Landlock) only, so there's nothing to borrow for Windows (decision D6 in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md#decisions)).

## Existing stack findings

Checked in `Y:\repo` on 2026-11-28:

- **slick-trader v0.7.0 (C++23)** is a real engine:
  - multiplexed lock-free event bus, single-writer strategy manager,
  - plugin strategies, FIFO positions, mmap position store, fill journal, REST/WS dashboard.
  - Brokers: Coinbase spot, Hyperliquid (market data only), and CME/ICE through private adapters (not yet certified).
  - Missing: equities, FX, IBKR, Alpaca, a backtest mode, a target-position API and auth.
- **The risk check only runs inside `StrategyBase::submit_order`.** Raw order-queue writes and `close_all_positions` skip it. That's the top fix in [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#required-slick-trader-changes).
- **slick-sim v0.9** is a venue-protocol exchange simulator (Coinbase, Hyperliquid, CME, ICE) with an L3 book and queue position, but no sim clock, latency or fee model.
- **slick-queue-py, slick-stream-buffer-py and the multiplexer bindings** are the only Python ↔ C++ shared-memory paths. `SpscQueue` is lossless, and the MPMC queue drops on lag.
- **Out-of-process broker registration is buggy.** `TradingEngine::wait_for_brokers_ready` has a null dereference on an empty read and an inverted loop condition, so in practice only the first IPC broker registers. The fix is item 9 in [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#required-slick-trader-changes).
- **`slick-trader-plan.md` and `slick-trader-strategies` are stale** against the current plugin API. `slick_quant` is an unrelated SaaS starter and isn't used.
- **Python strategies are planned for slick-trader 0.12.** Scripts run in-process on their own thread and count as trusted code. SlickForge doesn't use them for forge-core or the bridge ([SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#python-strategies)).

## Spec review (2026-11-28)

A spec review found eight gaps. All eight checked out against the docs. The first is also a live bug in slick-trader: `RiskManager::check_position_limit` ignores working orders and counts a flip through zero as reducing. Each gap now has a fix in the docs and an acceptance gate in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md#acceptance-gates).

| # | Gap | Fix |
|---|---|---|
| 1 | no reservations for working orders | worst-case exposure with reservations ([RISK.md](RISK.md#reservations)) |
| 2 | mandate expiry blocked exits | cancel, reduce and open request classes ([RISK.md](RISK.md#l0-riskgate)) |
| 3 | vol scaling and the deadband could undo caps | limits win over the vol target, with a fail-closed validator ([RL_AGENT.md](RL_AGENT.md#environment)) |
| 4 | shrinking gross didn't mean less risk | a full L2 recheck on enforced measures, and hedge groups ([RISK.md](RISK.md#l3-risk-committee)) |
| 5 | old targets could win after a restart | persisted generations, and recovery before trading ([SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#rules)) |
| 6 | the latest cost fit leaked into old folds | versioned, pinned cost models ([RL_AGENT.md](RL_AGENT.md#environment)) |
| 7 | an underspecified scoring contract | benchmark, predicted event, identity, effective N ([AGENTS.md](AGENTS.md#scoring-and-calibration)) |
| 8 | redacted records couldn't be verified | a separate public chain, commitments, RFC 3161 timestamps ([SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md#track-record)) |

## Open questions

Decisions D1-D7 were settled on 2026-11-28 and are recorded in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md#decisions). These are still open:

- Do the Alpaca, OANDA and Coinbase data agreements allow publishing derived signals commercially through the hub? This is partly answered: Alpaca's "Customer Output" clause looks workable without prices, and OANDA needs written permission. The details are in [SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md#data-licensing). Written confirmation is still pending.
- How far back does Alpaca's equity and options history go, and is it enough for the RL folds and stress replays?
- What embargo window satisfies the lawyer for thin instruments?
- Will the hub's T2 workers share the house LLM account, or use per-tenant keys for cost isolation?
