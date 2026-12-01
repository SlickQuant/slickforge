# SlickForge ⚒️

### Slick Intelligence. Forged Returns.

**A product of Slick Quant LLC**

SlickForge is a team of AI quant agents that research, size and trade a multi-asset book: stocks, ETFs, FX and crypto, with futures and options later. LLM research desks write ideas and signals, an RL agent runs a daily multi-asset sleeve, and deterministic risk layers have the last word on every order. Customers can rent the research agents as signal feeds or as their own dedicated instances.

**Status:** design phase. This repo holds the v2 design. Code comes next, following the [roadmap](docs/ROADMAP.md).

## How it works

- **Research desks** (equity value committee, macro, crypto, options, events) debate in fixed graphs and publish typed Ideas and Signals. They never place orders.
- **An RL agent** sets daily long/short weights across ETFs, FX and crypto, with futures coming later. It's trained and validated in a deterministic simulator that shares its cost model with live trading.
- **The Allocator** turns all sleeves into one target book. Python risk checks it, an LLM risk committee can shrink it, and a mandatory C++ risk gate in slick-trader checks every order.
- **Everything lands in a signed, hash-chained ledger.** Agents are scored and calibrated on forward results only.
- **SlickForge Hub** publishes signals to customers over API, WebSocket, webhooks, MCP and a dashboard, with a verifiable forward track record.

```text
research desks ─┐
RL agent ───────┼─> Allocator ─> L2 risk ─> forge_bridge ─> RiskGate ─> brokers
systematic ─────┘        │                (slick-trader, C++)
                         └─> ledger ─> Hub (customers)
```

## Docs

| Doc | What's in it |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | design rules, process map, components, stack |
| [Agents](docs/AGENTS.md) | desks, graphs, skills, memory, scoring |
| [Risk](docs/RISK.md) | risk layers, kill switch, autonomy tiers, promotion gates |
| [RL agent](docs/RL_AGENT.md) | multi-asset daily RL design |
| [Instruments and data](docs/INSTRUMENTS_AND_DATA.md) | contract model, data gateway, point-in-time storage |
| [slick-trader integration](docs/SLICK_TRADER_INTEGRATION.md) | bridge protocol, required C++ changes |
| [Signal product](docs/SIGNAL_PRODUCT.md) | renting agents and signals to customers |
| [Roadmap](docs/ROADMAP.md) | phases and exit criteria |
| [Implementation plan](docs/IMPLEMENTATION_PLAN.md) | work packages, files, tests, estimates |
| [Design review](docs/DESIGN_REVIEW.md) | v1 gaps and what we borrowed from other projects |

The v1 docs are kept in [docs/legacy/](docs/legacy/). The brand docs are [BRAND_IDENTITY.md](BRAND_IDENTITY.md) and [LOGO_CONCEPTS.md](LOGO_CONCEPTS.md).

## Built on

- slick-trader: C++ trading engine (brokers, OMS, positions, risk gate)
- slick-sim: exchange simulator, used as the paper/shadow venue
- slick-queue-py: shared-memory queues between Python and C++

## Development

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/). `uv` fetches the interpreter.

```bash
uv sync                        # base + dev tools
uv run slickforge version
uv run slickforge doctor       # config, Postgres, data root, keys, shm names
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest
```

Heavy extras stay opt-in so a hub deploy never pulls torch: `uv sync --extra sim`, `--extra rl`,
`--extra agents`, `--extra hub`. `doctor` reports `skipped` for anything not provisioned yet; add
`--strict` in production so an unconfigured database is a failure rather than a fresh start.

### Postgres tests

They skip unless `SLICKFORGE_DATABASE_URL` is set. With Docker running, in Git Bash:

```bash
docker start slickforge-pg-test 2>/dev/null || MSYS_NO_PATHCONV=1 docker run -d --name slickforge-pg-test \
  -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=slickforge \
  -p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql/data postgres:16
until docker exec slickforge-pg-test pg_isready -qh 127.0.0.1; do sleep 1; done
SLICKFORGE_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55432/slickforge uv run pytest
docker stop slickforge-pg-test
```

The container is reused and starts with an empty database each time. Keep `127.0.0.1` in the URL:
`localhost` can try `::1` first and stall every connection for up to 130 s.

## License

MIT, see [LICENSE](LICENSE).

## Disclaimer

SlickForge is research software. Trading involves substantial risk of loss. Nothing here or in any signal it produces is investment advice. Test thoroughly in simulation and paper trading before using real capital.
