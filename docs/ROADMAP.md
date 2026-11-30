# Roadmap

Phases end on exit criteria, not dates. The longest pole isn't code, it's the forward track record. LLM desks need months of logged signals before anything is sold, so P3 should start as early as the plumbing allows. Work packages, files and estimates are in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

```mermaid
flowchart LR
  P0[P0 foundations] --> P1[P1 execution path]
  P1 --> P2[P2 RL v1 + Alpaca/OANDA]
  P0 --> P3[P3 LLM desks]
  P3 -->|6+ months forward record| P4[P4 Hub v1]
  P2 --> P4
  P4 --> P5[P5 T2, options, RL v2]
```

## P0: foundations

- `core`: pydantic schemas (Instrument, Idea, Signal, TargetPortfolio, DecisionRecord) and the ledger with Ed25519 signing, hash chain and a verify tool.
- `data`: the gateway, the bitemporal PIT store, quality checks, and daily history for the RL universe from Alpaca, OANDA and Coinbase, loaded by C++ downloaders.
- `sim`: forge-sim daily engine, the cost model, projection, and the ERC and TSMOM baselines.
- slick-trader: the mandatory RiskGate with reservations, the single-writer fix, REST/WS auth and the out-of-process registration fix (changes 1, 4, 7 and 9 in [SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#required-slick-trader-changes)).
- New C++: the oanda-cpp SDK and the history downloaders.

**Exit when:**

- A TSMOM backtest reproduces exactly from its `data_snapshot_id`.
- Tests show raw queue writes and `close_all_positions` both pass the gate.
- The G1-G3 tests in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md#acceptance-gates) pass: reservations, mandate classes and the projection counterexamples.
- The ledger verify tool passes on a full day of records.

## P1: execution path

- slick-trader:
  - forge_bridge with its algos and the RiskState publisher,
  - the replay harness,
  - L1 loss limits at account and global scope (changes 2, 6 and 8).
- Python bridge client with layout tests on both sides.
- First sleeve: vol-targeted TSMOM on crypto spot via Coinbase, run through slick-sim shadow, then paper, then a small pilot.

**Exit when:**

- 20 paper days with sim-vs-paper tracking error inside its bound.
- Position reconciliation is clean.
- G5 passes (restart and crash tests), and so do the P1 parts of G4 (the L2 recheck and hedge-group execution).
- A kill-switch drill passes (trip, cancel, reduce-only, human re-arm).

## P2: RL v1 and asset breadth

- Alpaca connector on alpaca-cpp (equities, ETFs, options) and OANDA connector on oanda-cpp (FX), which is change 3, plus the instrument definition fields (change 5).
- RL env, training protocol, ensembles, registry and drift/tracking monitors ([RL_AGENT.md](RL_AGENT.md)).
- Rates and commodities trade through ETFs until futures return.

**Exit when:**

- RL beats ERC and TSMOM out of sample after costs, per the promotion bar.
- 60 paper days on the full universe, under run manifests that pin their cost model version (G6).
- A human approves the pilot.

## P3: LLM desks (can start right after P0)

- LLM gateway with tiers, budgets and caching.
- Skills and tool contracts, and the desk graph template.
- Crypto desk, Equity Value Committee and Macro desk.
- Scorekeeper, calibration, reflection memory and thesis monitor.
- L3 risk committee in advisory mode.
- Quant lab: sandboxed strategy codegen with look-ahead validators.

Signals go to the ledger and paper books only. This is where the forward record starts, so G7 (the scoring contract) and G8 (timestamped public records) must be live on day one.

**Exit when:**

- Three desks have run daily for 3 months.
- Cost per desk run stays inside its budget.
- Calibration maps have been fitted.
- No unhandled schema failures in the last 30 days.

## P4: Hub v1

- The hub service:
  - tenancy, entitlements and Stripe,
  - the compliance checks and publish pipeline,
  - the embargo enforcement,
  - verification of the public chain built since P3 (daily Merkle roots, timestamp tokens, inclusion proofs).
- Channels: REST and WS, webhooks, MCP server, dashboard, Telegram/Discord/email.
- Legal review of products, disclaimers and the conflict policy.
- An invite-only beta can open earlier, with clearly labelled beta products.

**Exit when:**

- Legal sign-off.
- Every live product has 6+ months of forward record.
- An incident drill passes (bad signal retracted, customers notified, ledger shows the correction).

## P5: next

- T2 rented instances with metering and tenant-isolated workers.
- Options desk and options instrument support end to end.
- RL v2 with LLM features, and RL for execution inside the bridge.
- Customer-side executor (open source, customer's own keys).
- Futures: CME through slick-trader-cme once it's certified, or IBKR (decision D4), plus the ROLL algo.
- More venues: Hyperliquid order entry.

## KPIs

We track the process, not targets like "Sharpe > 2", because a return target doesn't tell you whether the system is sound.

| Area | KPI |
|---|---|
| Signals | calibration error per agent, Brier score, hit rate with confidence intervals, abstain rate |
| Execution | sim-vs-live tracking error, implementation shortfall vs arrival price, reject rate by reason |
| Risk | L0 rejects from logic bugs (target zero), breaches per month, time to flat in drills |
| Pipeline | gate pass/fail counts, auto-demotions, time from idea to paper |
| Cost | LLM $ per desk run, $ per published signal, T2 margin per tenant |
| Hub | delivery latency p99, webhook failure rate, verification requests served |

## Not in v1

HFT strategies, auto-execution in customer accounts, model portfolios sold to retail, Kafka or other message brokers, Kubernetes, a marketplace for third-party agents (the old "Smithy" idea waits until the hub has real customers).
