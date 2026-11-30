# Signal product: SlickForge Hub

Customers can rent the research agents. They either follow feeds that house agents publish, or run their own instance of an agent on their own watchlist. Retail investors come first, so everything a customer sees is in plain language, and every number shown comes from the ledger.

v1 doesn't trade in customer accounts. The schema is ready for a customer-side executor later.

## Tiers

| | T1 feeds | T2 instances |
|---|---|---|
| What it is | a house agent's published Ideas and Signals | a dedicated copy of an agent pointed at the customer's watchlist or universe |
| Who runs it | the house, on its schedule | a tenant-isolated worker, on the customer's schedule or on demand |
| Same for everyone? | yes, impersonal | no, per customer |
| Billing | subscription per product | subscription + metered LLM/data cost, with quotas |
| Track record | the product's forward ledger | the agent version's T1 record + the instance's own history |

```python
class AgentProduct(BaseModel):
    id: str
    name: str
    version: str
    desk_template: str  # e.g. "crypto_desk@3"
    universe: str  # universe id, or "customer" for T2
    cadence: str  # "daily 16:15 NY", "weekly", "on event"
    style: str
    risk_label: Literal["low", "medium", "high"]
    tier: Literal["T1", "T2"]
    status: Literal["beta", "live", "retired"]
```

Starting catalog (illustrative): Crypto Daily Desk, US Value Committee, Macro Weekly, Systematic Trend. Each one is just a desk template from [AGENTS.md](AGENTS.md) with its own published track record.

A product can't move from beta to live until it has at least 6 months of forward record in the ledger. The RL sleeve isn't sold as a product in v1. Publishing a model portfolio is closer to managing money than publishing research, so it waits for the legal review.

## Publish pipeline

```mermaid
flowchart LR
  A[Idea / Signal in ledger] --> C{Compliance checks}
  C -->|fail| Q[Hold for human review]
  C -->|pass| S[Public record: sign, chain, timestamp]
  S --> E[Embargo clock starts]
  S --> F[Fan out: API, WS, webhooks, MCP, dashboard, alerts]
  E --> H[House sleeves may trade after embargo]
```

**Automated compliance checks:**

- no guarantee or certainty language ("will", "can't lose", "guaranteed"), using a lexicon plus a classifier,
- required disclaimers and the risk label are present,
- T1 content doesn't address any individual's situation,
- any performance figure in the text comes from the ledger for that product, with its period and method, and nothing hypothetical or backtested,
- no price-bearing fields, and no vendor prices in the text, for a venue without a display license (see [Data licensing](#data-licensing)). The claim audit knows which evidence values are vendor prices, so a quoted price is caught too,
- the plain-language summary matches the structured direction (a "bullish" summary on a short signal fails).

New products, and a random sample of everything else, also go to human review.

## Conflict policy

The house trades too, so customers need to know they aren't being traded ahead of.

- **Publish first.** A house sleeve can't open or add to a position in an instrument named in a T1 signal until the signal has been published and the embargo window has passed. The default window is 30 minutes for liquid instruments and one session for thin ones.
- **The ledger enforces it.** The bridge's order timestamps are checked against publication timestamps. A violation blocks the order at L2 and is logged.
- **No trading against our own signals** in thin instruments during the embargo.
- **The policy is published** in plain language on the hub.

## Track record

- **Forward only.** Each signal counts from its anchored publication time (below), and it enters at the first final price after that (the settlement rule in [AGENTS.md](AGENTS.md#scoring-and-calibration)). That's a price a customer could actually have traded at. Backtests never appear on retail pages. For LLM agents, a backtest before the model's training cutoff isn't evidence anyway (see [AGENTS.md](AGENTS.md#scoring-and-calibration)).
- **Scorecard per product.** It shows:
  - hit rate,
  - a calibration chart (stated confidence vs what happened),
  - average return per signal vs a stated benchmark,
  - a paper equity curve net of estimated costs, built from returns rather than prices,
  - max drawdown,
  - signal count and abstain count.
- **Verifiable.** There are two separate claims, each with its own proof.
  - **The record is unchanged and complete (inclusion).**
    - Customers verify a public chain, not our internal ledger.
    - Every published signal is a **PublicRecord**. It holds:
      - the signal's public view,
      - a `public_seq` and the previous public record's hash,
      - a salted commitment to the internal ledger record, `H(internal_record_hash || salt)`.
    - It's signed with a separate **publication key**. A signature over the full internal record can't vouch for a redacted payload, which is why the public record is signed on its own.
    - The public chain is contiguous even though only some internal records are published. An auditor can be given a salt to check the link to the internal ledger.
  - **The record existed before its outcome (time bound).**
    - A daily Merkle root only proves a record existed by the time that root was published.
    - So each batch of public records (one batch per minute) also gets an RFC 3161 timestamp from an independent timestamp authority. The token's time is the record's **anchored publication time**.
    - Settlement enters at the first final price after that time, so every scored signal provably predates its entry price.
  - **Where to check.** The daily Merkle root still goes to the website and a public git repo. `/v1/proofs/{record_id}` serves the inclusion proof and the timestamp token.
  - **From day one of the record.** Public records are built and timestamped from the first day of the forward record (P3), though the hub launches in P4. The record customers see at launch was anchored when it was made, not rebuilt afterwards.

## Channels

**REST + WebSocket API**

- `GET /v1/products`, `GET /v1/products/{id}/scorecard`
- `GET /v1/signals?product=&since=`, `GET /v1/ideas/{id}`
- `POST /v1/instances` (T2), `POST /v1/instances/{id}/run`, `GET /v1/instances/{id}/runs`
- `GET /v1/proofs/{record_id}`
- WS `/v1/stream`, subscribed per product

Each tenant gets API keys (stored hashed) and its own rate limits.

**Webhooks**

- POST to customer URLs.
- Signed with HMAC-SHA256 over the body plus a timestamp.
- Retried with backoff, with a dead-letter view in the dashboard.

**MCP server**

So customers can plug agents into their own AI assistant. Tools:

- `list_products`
- `get_latest_signals`
- `get_idea`
- `get_scorecard`
- `run_instance` (T2, metered)

Customers can only read and run their own instances. MCP gives no access to house internals. Alpaca's agreement names MCP servers explicitly as a "Machine Context Interface", so the MCP server only serves license-cleared output, the same as every other channel.

**Dashboard**

- An idea card for every Idea:
  - a one-line conclusion,
  - direction and horizon,
  - "what would change our mind" (the invalidation),
  - the risk label,
  - a 5-tier rating label (Buy, Overweight, Hold, Underweight, Sell) mapped from the score band, the scale TradingAgents uses,
  - every figure cited to its source in the evidence store,
  - confidence as words plus a number,
  - the agent's track record next to it.
- Scorecards and instance management.

**Alerts**

Telegram, Discord and email, with a short summary and a link to the card.

**Signal payload** (API, WS and webhook):

```json
{
  "record_id": "sig_01J...", "product": "crypto_daily@3", "published_at": "2026-12-01T21:15:04Z",
  "instrument": "CRP:COINBASE:BTC-USD", "direction": "long", "score": 0.42,
  "horizon_sessions": 10, "entry": "next_close", "benchmark": null,
  "predicted_event": "excess_return_positive", "scoring_contract": "settle-v1",
  "invalidation": "a daily close more than 6% below the entry close",
  "confidence": 0.58, "risk_label": "high",
  "summary": "Funding has reset and spot demand is leading, so we lean long for about two weeks.",
  "idea_url": "https://hub.slickforge.ai/ideas/idea_01J...",
  "public_seq": 18342, "public_prev_hash": "<sha256 hex>", "internal_commitment": "<sha256 hex>",
  "signer_key_id": "pub-2026-11", "signature": "ed25519:...", "batch_proof": ["<sha256 hex>"],
  "timestamp_token": "rfc3161:...", "disclaimer_id": "retail-v2"
}
```

The settlement terms are in the payload, so a customer can settle any call from public prices. `signature`, `batch_proof` and `timestamp_token` are added after the body is signed; the publication key covers everything else (`core/schemas/public.py`).

The payload carries no prices. `ref_price`, `stop` and `target` are added only for a venue whose license covers display to customers (see [Data licensing](#data-licensing)). Invalidation and targets are stated as percentages from the entry.

## Data licensing

Our vendor agreements restrict what customers may see. They were read on 2026-11-28. None of this is legal advice: each point needs written confirmation from the vendor and a lawyer's review.

| Vendor | Document | What it says |
|---|---|---|
| Alpaca | [Master Market Data Services User Agreement](https://files.alpaca.markets/disclosures/library/Alpaca+-+Market+Data+-+Master+Services+Agreement.pdf) (Oct 19, 2026), from [alpaca.markets/disclosures/market-data](https://alpaca.markets/disclosures/market-data) | Signals and research that don't contain Market Data and can't be used to recalculate it are "Customer Output", usable for any lawful purpose (§6(c)). Redistribution includes derived forms via website, API or MCP (definitions, §9(a)). Analytics and AI-tool use are "Non-Display Use" and must be declared in the Order Form (§9(c)). Exchange and OPRA direct licenses are our job (§7(b)). An entity is a Professional subscriber (§8). |
| OANDA | [OANDA Corporation API License Agreement](https://legal.oanda.com/oc/api_license_agreement_oc/en) (Aug 2026; Canada, Europe and Australia have their own) | Internal Use only, which excludes access by "clients or customers" (§2.0, §3.0(g)). Rates may not be published or displayed to any third party (§3.0(i)). No retransmission "without written permission from OANDA" (§13.0(a)). It's silent on derived signals. A commercial FX data license goes through [OANDA's data business](https://www.oanda.com/corporate-fx-services/en/legal). |
| Coinbase | [Market Data Terms of Use](https://www.coinbase.com/legal/market_data) | Not read yet: the page refused automated fetches. Redistribution runs through authorized partners ([institutional market data](https://www.coinbase.com/institutional/market-data)). |

**Design rules that follow:**

- **Customer artifacts must qualify as Customer Output.** That means direction, score, horizon, confidence, rationale, and returns and percentages, but no vendor prices. Whether returns and percentages count as Customer Output is our working assumption, and it's question 1 for each vendor.
- **Price fields are gated per venue.** `licenses.display` in the hub config is a per-venue flag, false by default. While it's false, the public view drops `ref_price`, `stop`, `target` and absolute price levels, and the compliance check rejects any price in the text.
- **The internal Signal keeps its prices.** The ledger, scoring and house trading use internal data, which Alpaca allows as internal business use. Customers get a projection of the Signal, never the record itself.
- **Declare non-display use before the first Alpaca-fed desk or sleeve runs.** House algorithmic trading and our LLM desks both count, and exchange non-display fees may apply.

**Questions to put to each vendor in writing:**

1. We publish signals to paying customers: direction, score, horizon, confidence, rationale, and returns in percent, with no prices. Is that permitted, and is it Customer Output?
2. What license would let us show a reference price and stop/target levels?
3. Is an MCP server that delivers these signals treated any differently from an API or a website?
4. For Alpaca: what goes into the Order Form for automated trading and AI-agent use? Which exchange or OPRA direct licenses apply?

## Tenancy and billing

- **Records:** tenant, users, entitlements (which products and instances), API keys, quotas.
- **Billing:** Stripe subscriptions, with metered usage for T2. slick-premium-license stays for the C++ CME/ICE adapters. It's an offline license tool, not a SaaS billing system.
- **T2 workers** run in their own queue per tenant, with a token and dollar budget per run. A run stops when its budget does.
- **Customer inputs** (watchlists, notes) are untrusted:
  - They're schema-validated and size-limited.
  - They're passed to agents as labelled data, never as instructions.
  - A customer can't add tools or change an agent's prompt.
- **Privacy:**
  - Customer watchlists and instance results are private to the tenant.
  - They're never used to train or prompt house agents.
  - They never feed house trading.

## Security boundary

The hub runs on its own network. It gets published records through a one-way replication job, and it holds no broker keys and no route to slick-trader. The admin kill-switch shortcut is a signed request that the core polls for, so the hub can't push into the core. A full compromise of the hub exposes published signals and customer accounts, not trading.

## Later

**Customer-side executor.** An open-source client that consumes webhooks and places orders with the customer's own broker keys, on the customer's machine, under limits the customer sets. SlickForge still never holds customer broker keys.

## Regulatory flag

Selling trading ideas and signals to retail can fall under investment adviser rules (SEC or state level in the US) and commodity trading advisor rules for futures and forex (CFTC/NFA), with their own equivalents in other countries. Impersonal published research (T1) and per-customer agent instances (T2) may be treated differently, which is one reason the tiers are kept separate in code and in the ledger.

This doc isn't legal advice. Get a securities and derivatives lawyer to review the products, disclaimers, marketing and conflict policy before launch, and before adding auto-execution or model portfolios.
