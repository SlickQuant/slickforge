# Agents

The agent org works like a small fund. Desks do research, a quant lab builds strategies, the RL desk runs the portfolio agent, and portfolio/risk turns all of it into one target book. Ops keeps score.

Agents talk through typed artifacts in the ledger, not through chat. Scheduled work always runs on a fixed graph. A free-form Supervisor exists only for ad-hoc chat with a human.

## Desks

| Desk | Members | Output | Cadence |
|---|---|---|---|
| Data | mostly code, plus a news triage agent (fast tier) | PIT snapshots, tagged news | continuous / after close |
| Equity Value Committee | business-model, financials/valuation, industry/inversion and risk/management analysts, plus a desk head | Idea, Signal | weekly + events |
| Macro / FX / Rates | rates, FX, commodities, regime analysts | Idea, Signal | daily |
| Crypto | flows/funding, on-chain, sentiment analysts | Idea, Signal | daily + events |
| Quant / Technical | deterministic signal generators + a narrator | Signal (+ plain-language note) | daily |
| Options / Vol | vol surface, skew, event-vol analysts | Idea (structures), Signal | daily |
| Event | earnings, guidance, macro releases, shocks | Idea, Signal | triggered |
| Quant lab | strategy developer, validator | StrategySpec, backtest reports | on demand |
| RL desk | code (no LLM) | target weights | daily, see [RL_AGENT.md](RL_AGENT.md) |
| Portfolio & risk | Allocator (code), risk committee (LLM) | TargetPortfolio, risk advice | daily + triggers |
| Ops | scorekeeper, reflector, thesis monitor, compliance officer | scores, lessons, alerts | continuous |

## Desk graph template

```mermaid
flowchart LR
  S[PIT snapshot + grade A/B/C] --> V{veto list}
  V -->|veto| X[Abstain record]
  V -->|pass| P1[Analyst 1] & P2[Analyst 2] & P3[Analyst 3] & P4[Analyst 4]
  P1 & P2 & P3 & P4 --> D[Bull vs bear<br/>max N rounds]
  D -->|converged or N reached| H[Desk head]
  H --> I[Idea + Signal]
  H -->|data too thin| X
```

- **Analysts run in parallel.** TradingAgents 0.x runs them in sequence, which is slow and makes later analysts anchor on earlier reports. TradingAgents 1.0 moved to parallel agents too.
- **The debate is bounded.** `max_rounds` comes from config. The debate stops early once both sides restate earlier points with no new evidence.
- **The head writes the final artifact directly** as structured output. No second LLM call parses a decision out of prose.
- **Unreadable output is a `review` record.** If the head's output still fails the schema after one repair attempt, the run writes a review record, following TradingAgents 0.7.1's REVIEW state. A review is never treated as a Hold or an abstain. It isn't scored as a call, but it counts against the agent's failure rate.
- **Abstain is a first-class result.** We don't use "avoid Hold" style prompts. If the evidence is thin, the head writes an abstain record with a reason, and that record is scored like any other.

### Information grade

Before a desk runs, the data desk grades how much reliable information exists (borrowed from ai-berkshire):

| Grade | Meaning | Desk behaviour |
|---|---|---|
| A | deep coverage, long history | focus on non-consensus and inversion, and avoid restating consensus |
| B | partial coverage | every derived number carries a confidence label |
| C | thin or new | first-principles note only, no Signal unless the head overrides it with a reason |

### Veto list (Equity Value Committee)

Any one of these blocks a long Idea before scoring starts:

- We can't say how the company makes money.
- FCF has been negative for three years with no path to positive.
- Management has an integrity record we can't explain away.
- The moat is visibly eroding.
- The thesis depends on someone paying more later, with no cash-flow support.
- A total loss would breach the sleeve's risk budget.
- The main reason is "it went up" or "others are buying".
- The thesis can't be said in two sentences.

Other desks keep their own veto lists in their SKILL.md (for example, crypto vetoes include an unaudited token unlock schedule and a single-venue liquidity profile).

## Quant lab

- **Strategy developer (deep tier).** It turns an idea into a `StrategySpec` plus code against the forge-sim strategy API.
- **The code runs in a sandboxed process.** It gets:
  - no network,
  - no credentials,
  - a read-only data mount,
  - CPU/memory/time limits.

  On Windows this is a restricted job object or a container; on Linux, a container.
- **Validators run before any backtest.** They check:
  - an import allowlist,
  - that the code reads no data past the bar it trades on (it is replayed with future bars masked, and the results must match),
  - that it doesn't call the clock,
  - that it uses no randomness without a seed.
- **Generated code never runs in slick-trader.** slick-trader can host Python strategies, but they run as trusted code inside the trading process. Quant lab code stays in the sandbox against the forge-sim API. To reach live it needs a human port or review ([SLICK_TRADER_INTEGRATION.md](SLICK_TRADER_INTEGRATION.md#python-strategies)).
- **The promotion pipeline is in [RISK.md](RISK.md#promotion-pipeline).**

## Portfolio and risk agents

- **Allocator (code, not LLM).** It merges sleeve outputs (desk signals, RL weights, systematic sleeves) into one TargetPortfolio. Each sleeve gets a risk budget, and sleeves without enough resolved signals get zero weight. The result is projected onto limits, and only the Allocator can write a TargetPortfolio.
- **Risk committee (LLM, advisory).** Aggressive, neutral and conservative debaters review the draft book plus recent news, and a judge (deep tier) rules. They can only tighten:
  - scale a sleeve down,
  - veto an instrument,
  - propose a hedge, which then goes back through L2.

  They can never add risk. See [RISK.md](RISK.md).

## Ops agents

- **Scorekeeper (code).** Resolves signals at their horizon and keeps per-agent scores and calibration.
- **Reflector (standard tier).** After a signal resolves, it writes a short lesson for the agent whose claim failed, not for everyone.
- **Thesis monitor.** Tracks each live Idea's assumptions (holds / weakening / damaged / broken) and red lines, following ai-berkshire's thesis-tracker. Red lines carry pre-committed actions such as "cut sleeve weight by half". The monitor sends those to the Allocator, never to orders. It also runs a drift check between two snapshots that compares evidence, not wording.
- **Compliance officer.** Checks anything leaving for customers. See [SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md#publish-pipeline).
- **Supervisor.** Chat only. It can start a desk graph or answer from the ledger. It has no write tools beyond that.

## Capabilities

Tools are scoped per role. Agents don't get tools to be "careful" with. They just don't get the dangerous ones.

| Role | Read PIT data | Web/news (untrusted) | Write Idea/Signal | Sandbox codegen | Write TargetPortfolio | Publish to hub | Orders |
|---|---|---|---|---|---|---|---|
| Analysts, debaters | yes | yes | no | no | no | no | no |
| Desk head | yes | no | yes | no | no | no | no |
| Strategy developer | yes | no | no | yes | no | no | no |
| Allocator (code) | yes | no | no | no | yes | no | no |
| Risk committee | yes | yes | advice only | no | no | no | no |
| Compliance officer | no | no | no | no | no | yes | no |
| forge_bridge (C++) | n/a | n/a | n/a | n/a | n/a | n/a | yes, via RiskGate |

Text from the web, news, social media and customer inputs is wrapped and labelled untrusted. Agents that read it can't write artifacts directly. Their output goes to a head, who can only cite it as evidence.

## Agent specs, evidence and run guards

**Agent specs.** Each role is a Markdown file with frontmatter, the same idea as TradingAgents 1.0's `specs/agents/*.md`:

```text
---
name: crypto-funding-analyst
tier: standard
tools: [price_history, funding_history, open_interest, load_skill]
max_steps: 12
timeout_s: 600
---
You analyze perp funding and basis for {universe} as of {as_of}. ...
```

A desk spec (YAML) lists its roles and a task DAG with `depends_on` and `input_from`, like Vibe-Trading's swarm presets. The [capability matrix](#capabilities) is enforced from the `tools` list, so a spec can't grant a tool that its role isn't allowed.

**Evidence store.**

- Every tool result in a run gets an evidence id (`e1`, `e2`, ...) and its provenance: tool, arguments, vendor, as_of.
- Claims cite ids in brackets, as in TradingAgents 1.0.
- Before an Idea is written, a claim audit runs:
  - every number in the text must match a cited evidence value, after rounding,
  - an LLM auditor checks the qualitative claims against the cited data (FareedKhan's factual-consistency audit).
- A figure with no citation fails the audit, and so does a figure that doesn't match its evidence.

**Context budget.** When a run nears the model's context limit, the oldest data results shrink to a pointer to their evidence id. Sub-agent reports and loaded skills are never cut.

**Run guards** (from Vibe-Trading):

- A run stops after 8 tool calls in a row with no new successful result. An identical failing call is refused from its second failure.
- If a run hits its token or dollar budget, or the provider doesn't report usage, it stops and writes a failure record. It's never retried silently.
- A run interrupted by a crash is quarantined for inspection. It doesn't count as an abstain.

**Attention conditions.**

- Watches such as "price below X", "a 2-sigma move" or "re-check at 15:00 UTC" are saved as machine-checkable conditions.
- Code evaluates them and wakes the desk only when one fires, the way lumibot's attention tools work.
- Thesis red lines use the same mechanism.
- No model is called on a timer just to check whether anything has happened.

## Skills and tool contracts

A skill is a folder (the same idea as Vibe-Trading and ai-berkshire):

```text
skills/crypto-funding/
  SKILL.md          when to use, method, veto list, output rules
  contract.json     JSON schema for inputs/outputs of its tools
  tools.py          deterministic helpers (no network unless declared)
```

Agents get `list_skills` and `load_skill` tools, so prompts stay short and skills load on demand. Tool contracts are versioned, and the ledger records which version each run used.

## Artifacts

```python
class Idea(BaseModel):
    id: str
    desk: str
    agent_version: str
    revision_of: str | None  # Ideas are immutable; new evidence = new revision
    as_of: datetime  # decision time, PIT
    summary: str  # one plain sentence for retail
    thesis: str  # <= 5 sentences
    instruments: list[str]
    direction: Literal["long", "short", "flat", "abstain"]
    horizon_days: int
    catalysts: list[str]
    assumptions: list[Assumption]  # testable, each with status
    red_lines: list[RedLine]  # condition + pre-committed action
    info_grade: Literal["A", "B", "C"]
    evidence: list[EvidenceRef]  # data artifact ids + provenance
    confidence_raw: float  # model's own number
    confidence: float  # after per-agent calibration
    invalidation: str
    model_ids: list[str]
    prompt_hash: str
    data_snapshot_id: str


class Signal(BaseModel):
    id: str
    idea_id: str | None
    source: str
    identity: str  # scoring identity: agent version, model ids, prompt and skill hashes
    as_of: datetime
    expires: datetime
    instrument: str
    score: float  # [-1, 1]; or target_weight
    direction: Literal["long", "short", "abstain"]
    horizon_sessions: int  # on the instrument's own calendar
    entry: Literal["next_close", "next_open"]
    benchmark: str | None  # instrument id; None means absolute return
    predicted_event: Literal["excess_return_positive"]  # what confidence is a probability of
    scoring_contract: str  # e.g. "settle-v1"; a change starts a new score series
    ref_price: Decimal  # internal only, never published
    stop: Decimal | None
    target: Decimal | None
    confidence: float | None  # calibrated P(predicted_event); None for abstain
```

## Memory and reflection

- **Lessons live in Postgres/pgvector** and survive restarts. FareedKhan's notebook still uses an in-memory Chroma that vanishes on exit, and TradingAgents 0.7 moved to an append-only log.
- **Each lesson stores the agent, situation embedding, text, the signal it came from, and `as_of`.**
- **Retrieval always filters `as_of < decision_time`.** Without that filter, a backtest or replay could recall lessons from the future.
- **Retrieval returns at most 3 lessons**, shown as "past lessons" with their outcome. Lessons whose advice made scores worse are decayed.

## Scoring and calibration

The scoring contract is fixed before any record is collected, because the calibration maps and the allocation weights both depend on it. Its version (`scoring_contract`, starting at `settle-v1`) is on every Signal. Changing the contract starts a new score series instead of rewriting the old one.

**Settlement (`settle-v1`).** This follows TradingAgents 1.0's rule:

- **Entry.** The first final price after the signal's anchored publication time (see [SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md#track-record)). That's the next close or the next open, as the Signal's `entry` field says. `ref_price` is never used, so a stale reference can't flatter the score.
- **Exit.** The close `horizon_sessions` sessions later, on the instrument's own calendar. Crypto uses daily bars that end at the platform snapshot time.
- **Return.** The instrument's direction-signed return minus the benchmark's return over the same entry and exit timestamps. With no benchmark, it's the absolute signed return.
- **States.** A signal stays `immature` until enough sessions have traded. A missing bar marks it `gap` until the data arrives. A signal that can never be priced (delisted, data gone) is `unsettleable`, which is reported, not dropped.

**What confidence means.** `confidence` is the probability of `predicted_event`. In `settle-v1` there's one event, `excess_return_positive`: the settled return above is greater than zero. Hitting a target or a stop isn't the event, so Brier scores and calibration maps stay comparable across agents.

**Abstains.** An abstain has no confidence and a score of 0. It's left out of Brier, log loss and calibration. It's counted in the abstain rate and coverage, and held flat in paper P&L.

**Identity.** Scores and calibration maps belong to a scoring identity: agent version, model ids, and prompt and skill hashes. A new identity starts its own series. It can borrow its parent's calibration map only through shrinkage, and the confidence cap below applies to it from the start.

**Metrics**, per identity and per desk:

- hit rate on the predicted event,
- mean settled return,
- Brier score and log loss,
- rank IC for score signals,
- net-of-cost paper P&L.

**Effective sample size.** Overlapping signals aren't independent observations. Signals whose settlement windows overlap are merged into one cluster when they're on the same underlying, or on instruments with 60-day |ρ| > 0.7. The number of clusters is the effective N. Confidence intervals use cluster-robust estimates (block bootstrap).

**Calibration.**

- Each identity gets an isotonic map from raw confidence to the observed rate of the predicted event, refit weekly.
- Customers and the Allocator only see calibrated confidence.
- Until an identity reaches an effective N of 50, its confidence is capped at 0.6.

**Allocator weights.** These come from forward scores, shrunk toward zero. A sleeve needs an effective N of at least 30 (clusters, not raw signals) before it gets any weight.

**The LLM look-ahead rule.**

- A model trained on data through date T has, in effect, seen the market before T.
- So LLM agent backtests only count for periods after the model's training cutoff.
- Everything earlier is labelled "in-sample for the model". It is never used for promotion or shown to customers.
- In practice the LLM track record is built forward, starting in P3 of the [roadmap](ROADMAP.md).

## Triggers

- **Schedule:** pre-open and post-close per market, plus a fixed UTC time for crypto.
- **Events:** earnings and macro releases, moves of k sigma or more, high-impact news tags.
- **Thesis red line or assumption status change.**
- **L1/L2 risk breach:** this runs only the risk committee and the Allocator.
- **Customer T2 run:** this goes to a tenant-isolated worker. See [SIGNAL_PRODUCT.md](SIGNAL_PRODUCT.md).
