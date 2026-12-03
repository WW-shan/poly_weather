# Stage AH — Live-Parity Cached FOK Paper Copy Protocol

- **Status:** frozen before the Stage AH smoke/formal run.
- **Production:** **NO-GO / no real money / no leverage**.
- **Predecessor:** Stage AG `CACHE_PATH_FEASIBLE_DESCRIPTIVE`.
- **Target:** `0x496f76BD5cf4c2819C710aE90Ed1C84B2dc6FA5D`.

## Purpose

Test whether an observed target-owned BUY remains executable as a five-share
FOK after the measured local construction latency and one-way network delay,
using the live CLOB cache at actual paper arrival. This measures execution and
fee-aware PnL, not a new predictive strategy.

## Fixed rule

- Signal: any target-owned BUY decoded from the public full-transaction pending
  WebSocket; no role, price, size, spread, city, or event filter.
- Target order must reconcile to a successful receipt and matching mined
  `OrderFilled` event.
- Paper size: exactly **5 shares**.
- Order type: **FOK**.
- Limit fixed at detection from the detection-time best ask plus one tick.
- Arrival: `local_ready_ts + measured_rtt / 2`, where `local_ready_ts` is after
  local v2 order build, EIP-712 signing, and API JSON serialization of that
  fixed-limit order. The limit is never recomputed from the arrival book.
- Limit: detection-time current best ask plus one tick, fixed before signing and never recomputed at arrival.
- Maximum adverse move versus the target's fill price: **$0.01**.
- Fill: only if all five shares are visible at asks at or below the limit.
  Multiple levels may be swept; partial prints are zero fill.
- Fee: Weather taker formula `shares * 0.05 * price * (1 - price)` per filled
  price level, rounded to five decimals.
- Inventory: hold the paper position to verified settlement; no MERGE or
  CONVERSION in the primary Stage AH result.

Target SELL orders are retained in the denominator but not paper-filled because
the research account has no inventory to sell. Stage AG observed BUY only.

## Timing and causality

- Establish an initial CLOB `/time` RTT sample before collecting signals.
- Sample RTT every two seconds.
- At signal detection, select the latest successful RTT sample observed at or
  before detection.
- Schedule arrival with `asyncio.sleep`; if the loop wakes late, record actual
  arrival and scheduler lag. Never use a timestamp before the planned deadline.
- At arrival, read the cache snapshot. Its `last_received_ts` must be at or
  before the actual evaluation time.
- A cache generation change since detection is a fail-closed non-fill.
- No future cache snapshot may support a paper fill.

## Cache correctness

- Full active-weather universe at probe start; no volume/spread gate.
- Deterministic shards of at most 2,000 tokens.
- Ambient cache/REST validation every 60 seconds with 25 tokens.
- A reconnect invalidates the shard generation and fails closed until a fresh
  initial book dump.
- Stable-version cache/REST comparisons count only when the cache version does
  not change during the request.
- Paper fills must not reuse displayed depth across attempts. Previously filled
  shares are subtracted from future visible depth for the same token and price.

## PnL

- Entry selection uses no settlement field.
- Settlement joins use strictly verified exact YES/NO outcomes.
- Unresolved conditions remain in the denominator and in both worst/best
  bounds; they are never dropped.
- `net_worst` marks unresolved payout at zero.
- `net_best` marks unresolved payout at five shares.
- Fees are always charged on paper fills, including losing ones.

## Safety

- No order submission, cancellation, merge, redeem, conversion, leverage, or
  live-account signing.
- Only an ephemeral in-memory benchmark key may sign the v2 FOK payload.
- No production credentials are read.
- Recorder, sweeper, and watchdog are not stopped or restarted.
- Any audit failure invalidates the run instead of being reinterpreted.

## Decision labels

- `DATA_BLOCKED`: no receipt-reconciled target orders or no valid cache/RTT.
- `PAPER_FILL_PATH_NOT_OBSERVED`: reconciled BUY attempts exist, none fill.
- `PAPER_FILL_PATH_OBSERVED`: at least one reconciled BUY receives a paper fill.
- PnL labels are separate and do not authorize production.

## Abort conditions

- any real account key or production credential read;
- any real order/cancel/merge/redeem attempted;
- collector PID change or tape freshness failure;
- pending WebSocket unavailable for the full window;
- frozen source/protocol hash changes;
- cache/stream health cannot be established.
