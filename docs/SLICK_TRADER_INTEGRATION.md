# slick-trader integration

forge-core (Python) never sends orders. It sends a **TargetPortfolio** to `forge_bridge`, a C++ plugin inside slick-trader. The bridge works out the difference from current positions, slices it into child orders, and submits them through the RiskGate. Fills, positions and risk state flow back the same way.

References are to slick-trader v0.7.0 at `Y:\repo\slick-trader`.

## Channels

All channels are slick-queue `spsc_queue` rings in named shared memory. slick-trader creates them at start, and Python attaches with `slick_queue_py.SpscQueue`. SPSC is lossless, which commands need. The lossy MPMC `SlickQueue` is only fine for broadcast data, and none of these channels are broadcast.

| Channel | Direction | Records |
|---|---|---|
| `forge.cmd` | Python → C++ | TargetBegin, TargetEntry, TargetCommit, CancelSleeve, Kill, Heartbeat |
| `forge.evt` | C++ → Python | Ack, Nack, ExecReport, PositionSnapshot, RiskState, Heartbeat |

Records are fixed-size (256 bytes) packed structs, so both sides share one layout. Each record has a common header.

```cpp
#pragma pack(push, 1)
struct ForgeHeader {
    uint16_t type;          // ForgeMsg enum
    uint16_t version;       // layout version, bumped on any change
    uint32_t reserved;
    uint64_t seq;           // per channel, strictly increasing
    int64_t  sent_ns;       // sender wall clock
};
#pragma pack(pop)
```

Prices and quantities are int64 scaled by 1e8, the same as slick-trader's `price_t` / `qty_t`. Instruments are `char[32]`, the same as the `Event` base.

## Messages

**TargetPortfolio** is sent as `TargetBegin`, then N × `TargetEntry`, then `TargetCommit`. The bridge applies a target only after the commit arrives with a matching entry count and checksum. A half-sent target is dropped.

```cpp
struct TargetBegin  { ForgeHeader h; char sleeve[32]; char account[16];
                      uint64_t generation;          // strictly increasing per sleeve + account
                      uint64_t target_id; int64_t as_of_ns;
                      int64_t valid_until_ns; uint32_t n_entries; uint8_t l2_checked; };
struct TargetEntry  { ForgeHeader h; uint64_t target_id; char instrument[32]; uint8_t broker_id;
                      int64_t target_qty;            // signed, 1e8 scaled, absolute position
                      uint8_t exec_style;            // TWAP, LIMIT_CHASE, POV, CLOSE_AUCTION, ROLL
                      int64_t window_start_ns; int64_t window_end_ns;
                      uint32_t max_participation_bp; int64_t limit_band_bp;
                      uint32_t hedge_group;          // 0 = none; a group is worked in lockstep
                      uint32_t max_leg_imbalance_bp; };
struct TargetCommit { ForgeHeader h; uint64_t target_id; uint32_t n_entries; uint64_t checksum; };
```

- **`generation` orders targets.** It's strictly increasing per sleeve and account. The bridge fsyncs the last accepted generation to its journal before it Acks. A target at or below that generation is Nacked `STALE_GENERATION`, so a delayed or replayed old target can never move the book back toward an obsolete position, even after a restart.
- **`target_id` identifies the message.** A repeat of the last accepted generation with the same `target_id` is acked again, with no trading.
- Both ids stay within 2^53 - 1, so they're exact in the signed JSON as well as in the uint64.
- `l2_checked` must be 1, or the bridge Nacks the target.
- A target past `valid_until_ns` is Nacked and nothing trades.
- **Targets are absolute positions, not deltas.** A duplicate can't double a trade. Absolutes still let an old target win after a restart; `generation` closes that.

**Other commands:**

- `CancelSleeve{sleeve}` cancels all open child orders for that sleeve.
- `Kill{scope, target, reason}` trips the kill switch through the control queue. `target` names the sleeve or account; it is empty for a global kill. The kill path still works when the Python side is otherwise broken.

**Events back to Python:**

- **Ack / Nack** for each `target_id`, with a reason code.
- **ExecReport** per child fill. It carries `target_id`, instrument, fill price and quantity, fee, `journal_seq`, and the remaining qty to target.
- **PositionSnapshot** per sleeve, every 5s and on change. It comes from `PositionTracker`.
- **RiskState** every 1s. It carries kill-switch state, reduce-only flags, loss vs HWM per scope and margin use.
- **Heartbeat**, both ways, every 1s.

## Rules

- **Stale state fails closed.** If the bridge gets no Python heartbeat for 5s, it finishes the current child slice and starts no new parent orders. Positions are held, not flattened, since a dead brain isn't a market event. If Python gets no RiskState for 5s, it stops sending targets.
- **The ledger links every order to an artifact.** Each child `client_order_id` is `forge_<sleeve>_<generation>_<n>`, so the ledger can join every order and fill back to the target, and from there to the Ideas and Signals behind it. StrategyManager already routes order events by name prefix.
- **Positions are reconciled.** The ledger's position per sleeve is checked against `PositionSnapshot` every 5s, and against broker positions at each session close. A persistent mismatch trips the kill switch for that sleeve.
- **Recovery comes before trading.** After a bridge or engine restart, the bridge starts in `RECOVERING`:
  1. It replays its journal: the last generation, its parents and their child order ids.
  2. It queries the broker's open orders and positions.
  3. It adopts or cancels any child order it can't match.
  4. It rebuilds the gate's [reservations](RISK.md#reservations).

  Only then does it accept targets, and Python resends only its newest generation. Child ids are deterministic, so after a crash a resubmitted child can be matched to an order the broker already has.
- **Hedge groups.** Entries that share a `hedge_group` are sliced in lockstep, and the group's net risk stays inside `max_leg_imbalance_bp`. If one leg falls behind, the leading leg pauses. If the window ends with the legs at different fill ratios, the leading leg is brought back to the laggard's ratio and the remainder is reported.

## Execution algos in forge_bridge

The bridge is an IStrategy v3 plugin (`SLICK_TRADER_EXPORT_STRATEGY`). It submits through the `OrderGateway`, so the RiskGate checks every order.

| exec_style | Behaviour |
|---|---|
| TWAP | evenly sized slices across the window, each a limit at the touch, chased until it fills or the slice times out |
| LIMIT_CHASE | one limit at the touch, repriced every k seconds inside `limit_band_bp`, then left resting |
| POV | slices sized to `max_participation_bp` of observed volume |
| CLOSE_AUCTION | auction orders for equities (Alpaca `opg`/`cls`) |
| ROLL | calendar spread where the venue lists one, otherwise two legs in the same window (futures, later) |

Every algo respects the band and participation caps. If the window ends unfilled, the remainder is reported. It isn't forced, and the Allocator decides what to do next cycle.

## Required slick-trader changes

These are dependencies for SlickForge. They're done in the slick-trader repo, each with tests.

1. **Mandatory RiskGate.** `RiskManager::validate_order` is called from exactly one place, `include/slick-trader/strategy/strategy_base.hpp:323`. Anything writing `NewOrderEvent` to `order_request_queue_` (`core/trading_engine.hpp:60`) skips it, including `close_all_positions` (`strategy_base.hpp:486`, "skip risk manager for safety closure", IOC at ±10%). The fix:
   - Add a gate stage between the request queue and the connectors, so connectors only read post-gate orders.
   - Let flattening orders through in reduce-only mode with price bands, rather than skipping the gate.
   - Make the gate deny instruments and strategies that have no limits entry.
   - Track working orders. The gate's exposure checks count [reservations](RISK.md#reservations), which fixes two bugs in today's `check_position_limit`: it ignores working orders, and it counts a flip through zero as reducing.
   - If the request queue reports loss, treat it as a kill-switch event.

   The plan (WP0.7 in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md#wp07-slick-trader-riskgate-and-strategy-api-v3-45-ew)): split the queue into a pre-gate intent queue, drained on the StrategyManager thread, and a post-gate queue that only connectors read. Strategies get an `OrderGateway` instead of the raw queue (strategy API v3).
2. **forge_bridge plugin.** The channels, messages and algos above, plus the RiskState publisher. It needs the API v3 `poll(now_ns)` hook to drain its command ring, since IStrategy v2 only has market data and order callbacks.
3. **Alpaca and OANDA connectors** (decision D1).
   - Alpaca, on alpaca-cpp, covers equities, ETFs and options, including OPRA data and auction (`opg`/`cls`) orders.
   - OANDA, on the new oanda-cpp SDK, covers FX.
   - Coinbase is already in.
   - IBKR (`Y:\repo\TWS API`) and the CME/ICE futures path wait until futures come back.
   - Hyperliquid order entry comes later. Its wallet key path is currently disabled.
4. **Auth on REST and WebSocket.** Bearer tokens, localhost bind by default, and an audit log of every mutating call. Today nothing is authenticated.
5. **Instrument definition fields.** asset class, expiry, strike, right, underlying, FX base and quote, funding schedule id, and corporate action events. `InstrumentDefinitionEvent` today has tick size, multiplier, quantity limits and currency.
6. **Event-time replay harness.** It drives `StrategyManager::process_event()` (`src/core/strategy_manager.cpp:619`) from recorded events on a stepped clock, so the bridge algos can be tested deterministically without slick-sim's wall clock.
7. **Single-writer check.** `WebServer` calls `risk_manager_.set_limits` (`src/web/web_server.cpp:1108`) and `halt_strategy` (`:1311`) on the web thread, while `StrategyManager` is meant to be the only writer. Route these through `control_queue_` unless RiskManager is shown to be safe for that.
8. **Loss limits per scope.** `check_loss_limits()` (`strategy_manager.cpp:670`) works per strategy today. The L1 monitor needs account and global scope too, and per-asset-class breach policies (see [RISK.md](RISK.md#l1-monitor)).

9. **Fix out-of-process broker registration.** `TradingEngine::wait_for_brokers_ready` (`src/core/trading_engine.cpp:262`) has two bugs:
   - On an empty read it dereferences a null event (`slick::queue::read` returns `{nullptr, 0}`).
   - Its loop condition, `while (!(timed_out = now < end))`, is inverted. Within the timeout it exits after the first event, so only the first IPC broker registers. Once the timeout passes, it would never exit.

   Fix both, and add a regression test with two IPC producers and an empty-queue start. Out-of-process brokers, including any future sidecar, depend on it.

## Stopgap: Python broker sidecar

slick-trader already accepts out-of-process brokers. A process sends a `RegisterEvent` carrying its `shm_name` on the control queue, and the engine adds its producer ring to the event bus.

A Python sidecar could use that to reach a broker that has no C++ SDK. It isn't planned for v1, since every v1 venue (Alpaca, OANDA, Coinbase) has one. It stays an option for later venues such as Schwab or Tradier.

- It reads only post-gate orders, so the RiskGate still checks everything.
- It writes acks, fills and positions through slick-stream-buffer-py.
- At daily cadence its latency doesn't matter.

Rules:

- **Use a permissively licensed broker SDK.** lumibot's broker code is a good reference for broker quirks (IBKR contract resolution and pacing, futures rolls, multi-leg options), but it's GPL-3.0. It's a reference, not a dependency.
- **Mirror the event structs** with the same generator as the bridge messages (WP1.1), with layout tests.
- **Decide what happens when the C++ connector lands.** Either retire the sidecar, or keep it on purpose for venues where C++ isn't worth it.

## Python strategies

slick-trader 0.12 runs `.py` strategies inside the engine. Each one is a `ScriptStrategy` on the worker thread, the scripts run on their own Python thread, and lock-free rings connect the two. SlickForge doesn't build on them:

- **forge-core stays out of process.** Running it inside the engine would put torch, DuckDB and LLM calls in the trading process.
- **forge_bridge stays C++.** Python strategies conflate quotes and run off the worker thread. Replays would depend on thread timing, and RiskState reads gate and monitor state only because it shares the worker thread.
- **Scripts are trusted code.** Inside the engine process, `ctypes` can reach the post-gate queue and the broker keys, and no gate can stop it. Only reviewed scripts run there, and LLM-generated code never does ([AGENTS.md](AGENTS.md#quant-lab)). Write access to the plugins folder is guarded like the broker keys.

## Testing path

1. **Layout tests on both sides.** C++ `static_assert(sizeof(...) == 256)` and field offsets, mirrored in Python with `struct.calcsize`. This follows the slick-queue-py interop tests.
2. **Bridge algos on the replay harness** (change 6), on recorded Coinbase and CME sessions.
3. **The real path against slick-sim**, in shadowing mode, for Coinbase first. Then CME and ICE through slick-sim-cme and slick-sim-ice.
4. **A pilot with small capital**, following the promotion gates in [RISK.md](RISK.md#promotion-pipeline).
