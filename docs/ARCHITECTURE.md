# SlickForge Architecture (v2)

SlickForge is a team of AI research agents, risk managers and an RL portfolio agent that trades stocks, ETFs, FX and crypto, with futures and options to follow. The research agents also publish ideas and signals that customers can rent.

This doc is the map. The details live in the linked docs. [DESIGN_REVIEW.md](DESIGN_REVIEW.md) explains why v1 was replaced and what we took from other projects.

## Design rules

1. **LLMs propose, code disposes.** Agents emit typed artifacts (Idea, Signal, Thesis, StrategySpec, risk advice). They never send orders.
2. **One mandatory risk gate.** Every order passes a deterministic, fail-closed gate in C++. Agents can tighten limits. Only humans loosen them.
3. **Two clocks.** The Python brain thinks in minutes to days. The C++ body reacts in microseconds to seconds. Nothing in the order path waits on an LLM.
4. **Everything is in the ledger.** Agent outputs, targets, orders and fills are appended to a signed, hash-chained ledger. Each output is stamped before its outcome is known.
5. **Point in time, always.** Data, memory and features are read as of the decision time. LLM agents earn a track record forward only (see [AGENTS.md](AGENTS.md#scoring-and-calibration)).
6. **One cost model.** The backtester, the RL env and live TCA share a single cost model, recalibrated from real fills.

## Process map

```mermaid
flowchart LR
  subgraph Brain["forge-core (Python)"]
    DATA[Data gateway]
    DESKS[Research desks<br/>LLM agents]
    RL[RL portfolio agent]
    ALLOC[Allocator]
    L2[L2 portfolio risk]
    LEDGER[(Ledger)]
  end
  subgraph Body["slick-trader (C++)"]
    BRIDGE[forge_bridge plugin]
    GATE[L0 RiskGate]
    MON[L1 monitor]
    BRK[Broker connectors]
  end
  SIM[forge-sim<br/>backtest + RL env]
  SSIM[slick-sim<br/>shadow venue]
  HUB[forge-hub<br/>customer product]
  VENUES[(Brokers / exchanges)]

  DATA --> DESKS --> ALLOC
  DATA --> RL --> ALLOC
  ALLOC --> L2 -->|TargetPortfolio, shm SPSC| BRIDGE
  BRIDGE --> GATE --> BRK --> VENUES
  BRK -->|fills| BRIDGE -->|ExecutionReport, RiskState| L2
  MON --> GATE
  DESKS --> LEDGER
  ALLOC --> LEDGER
  BRIDGE --> LEDGER
  LEDGER -->|published signals only, one way| HUB
  SIM -.trains/validates.-> RL
  SIM -.validates.-> DESKS
  BRK -.paper mode.-> SSIM
```

## Components

**slick-trader (C++23, existing).** Market data, OMS, positions, P&L, broker sessions. We add three things there:

- the L0 RiskGate on every order path,
- the L1 monitor,
- the `forge_bridge` plugin, which turns a TargetPortfolio into child orders.

See [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md). v1 venues are Alpaca (equities, ETFs, options), OANDA (FX) and Coinbase (crypto). Futures come later.

**forge-core (Python).** It holds:

- the agent runtime and fixed graph templates (LangGraph),
- skills and tool contracts,
- the data gateway,
- the Allocator, L2 risk and RL inference,
- the ledger writer and the bridge client.

Everything is single process and asyncio-based, with process pools for heavy compute.

**forge-sim (Python, numba/polars).** A deterministic, bar-level, multi-asset portfolio simulator. The same engine is the strategy backtester and the Gymnasium env for RL. The engine owns all state (cash, positions, margin). The per-asset-class modules are stateless rule books for costs, lots, funding, swaps and rolls, like Vibe-Trading's composite engine. See [RL_AGENT.md](RL_AGENT.md).

**slick-sim (C++, existing).** A venue-protocol exchange sim for Coinbase, Hyperliquid, CME and ICE. It has no sim clock or fee model, so it is not a backtester. We use it as the paper/shadow venue for the real execution path.

**forge-hub (Python, FastAPI).** The customer product: feeds, rented agent instances, API, webhooks, MCP server and dashboard. It runs on a separate network and only receives published signals. It can't reach the trading core. See [SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md).

**LLM gateway.** Provider-agnostic, with tiers chosen per role:

| Tier | Default model | Used for |
|---|---|---|
| deep | claude-opus-5-5 | desk heads, risk committee judge, strategy codegen |
| standard | claude-sonnet-5-5 | analysts, debaters |
| fast | claude-haiku-5-5 | news triage, summarizing, tagging |
| local | optional (Ollama etc.) | bulk tagging where cost matters more than quality |

Prompt caching is on by default. Every run has a token and dollar budget. Customer instances are metered per tenant.

## Daily cycle

```mermaid
sequenceDiagram
  participant D as Data gateway
  participant R as Research desks
  participant RL as RL agent
  participant A as Allocator
  participant K as L2 risk + committee
  participant B as forge_bridge (C++)
  participant G as RiskGate (C++)
  D->>R: PIT snapshot (after close)
  D->>RL: features
  R->>A: Signals (+ Ideas to ledger)
  RL->>A: target weights
  A->>K: draft TargetPortfolio
  K->>A: approved / scaled down
  A->>B: TargetPortfolio (seq, idempotency key)
  B->>G: child orders in exec window
  G-->>B: accept / reject
  B-->>A: ExecutionReport, RiskState
```

Intraday triggers (k-sigma moves, news, thesis red lines, risk breaches) run the same graph for the affected sleeves only.

## Core artifacts

| Artifact | Written by | Read by | Spec |
|---|---|---|---|
| Idea | research desks | Allocator, thesis monitor, hub | [AGENTS.md](AGENTS.md#artifacts) |
| Signal | desks, quant generators | Allocator, scorekeeper, hub | [AGENTS.md](AGENTS.md#artifacts) |
| TargetPortfolio | Allocator only | L2 risk, forge_bridge | [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#messages) |
| ExecutionReport, RiskState | forge_bridge | Allocator, L2, monitors | [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#messages) |
| DecisionRecord | ledger writer | auditors, hub, scorekeeper | below |
| Instrument | data gateway | everyone | [INSTRUMENTS_AND_DATA.md](INSTRUMENTS_AND_DATA.md) |

**DecisionRecord** wraps every artifact:

- `seq`, `kind`, `as_of`, `written_at`
- `meta`: `model_ids`, `prompt_hash`, `skill_hashes`, `data_snapshot_id`, `signer_key_id`
- `body_hash`, `prev_hash`, `signature` (Ed25519), the derived fields

The hash covers the whole body. The internal chain makes tampering evident to us and to auditors, though on its own it proves nothing to customers: they get a separately signed public chain with independent timestamps (see [SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md#track-record)). The writer verifies the chain tail before every append and refuses to extend a broken chain. Signing uses the owner-key setup from slick-premium-license, with key ids and rotation.

## Package layout

```text
slickforge/
  core/        schemas (pydantic), ledger, config, clock
  data/        gateway, vendors, PIT store, universes, instruments
  sim/         forge-sim engine, cost models, gym env
  agents/      desk graphs, roles, memory, scorekeeper
  skills/      SKILL.md folders + tool contracts (JSON schema)
  rl/          training, ensembles, registry, inference
  portfolio/   allocator, projection, sleeves
  risk/        L2 checks, stress, limits-as-code, committee
  bridge/      slick-queue-py client, struct codecs
  hub/         FastAPI app, MCP server, webhooks, tenancy
```

## Stack

- **Python 3.12.** pydantic v2, LangGraph (current), numpy/polars/numba, Stable-Baselines3 + Gymnasium, FastAPI, slick-queue-py.
- **C++.** slick-trader (C++23), slick-queue, slick-stream-buffer, slick-logger, slick-perfmon. The venue SDKs are alpaca-cpp, coinbase-advanced-cpp and the new oanda-cpp, and the history downloaders build on them.
- **Storage.** Postgres with pgvector for the ledger, signals, tenants, theses and memory. Parquet + DuckDB for bars, features and PIT fundamentals. An object store for run artifacts.
- **Dropped for v1.** Kafka/RabbitMQ, InfluxDB, Feast and AutoGen. Add one only when a measured need shows up.

## Docs

- [AGENTS.md](AGENTS.md): desks, roles, graphs, skills, memory, scoring
- [RISK.md](RISK.md): risk layers, limits, kill switch, autonomy, promotion gates
- [RL_AGENT.md](RL_AGENT.md): the multi-asset daily RL agent
- [INSTRUMENTS_AND_DATA.md](INSTRUMENTS_AND_DATA.md): contract model, data gateway, PIT, storage
- [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md): bridge protocol and required C++ changes
- [SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md): renting agents and signals to customers
- [ROADMAP.md](ROADMAP.md): phases and exit criteria
- [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md): work packages, files, tests, estimates
- [DESIGN_REVIEW.md](DESIGN_REVIEW.md): v1 gaps and what we borrowed
