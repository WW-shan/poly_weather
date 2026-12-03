# Stage AI — Robust Live-Parity Cached FOK Paper Copy Protocol

- **Status:** frozen before the Stage AI smoke/formal run.
- **Production:** **NO-GO / no real money / no leverage**.
- **Predecessor:** invalidated Stage AH formal2; Stage AH smoke results are
  engineering-only evidence.
- **Target:** `0x496f76BD5cf4c2819C710aE90Ed1C84B2dc6FA5D`.

## Purpose

Preserve the Stage AH target-action copy rule while repairing three measured
data-integrity defects:

1. an HTTP RTT client that did not recover after connection failure;
2. stale RTT samples being used for later paper arrivals;
3. pending-hash requests being dropped or left unaccounted across retry,
   reconnect, and shutdown.

This is not a new alpha thesis and adds no entry filter.

## Fixed copy rule

- Signal: any target-owned BUY decoded from a public pending feed.
- Reconciliation: successful receipt plus matching mined `OrderFilled` event.
- Paper size: exactly **5 shares**.
- Order type: **FOK**.
- Limit: detection-time best ask plus one tick, fixed before signing and never
  recomputed at arrival.
- Maximum adverse move versus the target fill: **$0.01**.
- Fill: all five shares must be visible at asks at or below the fixed limit;
  partial depth is zero fill.
- Fee: `shares * 0.05 * price * (1-price)` per level, rounded to five decimals.
- Inventory: hold to verified settlement; no MERGE or CONVERSION in primary
  PnL.
- No role, price, size, city, event, spread, or outcome entry filter.

Target SELLs remain in the denominator but are not paper-filled because the
research account starts without inventory.

## Arrival timing and RTT freshness

- `local_ready_ts` is measured after FOK build, EIP-712 signing, and API JSON
  serialization with an ephemeral in-memory key.
- Arrival is `local_ready_ts + measured_rtt / 2`.
- `/time` is sampled every two seconds.
- The latest successful causal sample is selected.
- The sample age is measured from `observed_ts` to `local_ready_ts`.
- A plan with sample age greater than **15 seconds** is `stale_rtt_sample` and
  is **not attempted**. This is a reachability/freshness prerequisite, not an
  alpha filter.
- The RTT HTTP client is discarded and recreated after any failed request.
- Sample failures, client rotations, recoveries, last-success age, and plan
  sample ages are persisted.

## Pending observation and hash resolution

- Subscribe concurrently to both:
  - `wss://polygon.drpc.org` for high-throughput hashes; and
  - `wss://polygon-bor-rpc.publicnode.com` for full transactions when
    available.
- Events are deduplicated by `(tx, order_hash, role)`.
- Every provider has an independent hash retry state and request-id space.
- `eth_getTransactionByHash` gets up to three attempts with backoff.
- Inflight requests are resubmitted after reconnect.
- Up to 128 hash requests may be inflight per provider.
- A well-formed hash or full-transaction notification is accepted even when it
  arrives before the subscription acknowledgement frame. An `ignore` frame is
  ignored without reconnecting.
- Duplicate hash frames are counted but not re-requested.
- Every unique hash ends as `resolved`, `failed`, or `unresolved`; aggregate
  and per-provider accounting must close exactly.

## Cache correctness

- Full active-weather universe at probe start; no volume or spread gate.
- Deterministic shards of at most 2,000 tokens.
- Ambient CLOB/REST validation every 60 seconds using 25 tokens.
- Reconnect invalidates the affected shard generation and fails closed until a
  fresh initial book dump arrives.
- Stable-version cache/REST mismatches and unavailable counts are reported, not
  silently filtered or reinterpreted.
- Paper depth is consumed deterministically per `(token, price)` across attempts.

## PnL and evidence

- Only provenance-verified exact CLOB YES/NO outcomes are resolved.
- Unresolved conditions remain in the denominator and worst/best bounds.
- No entry is filtered by outcome.
- Independent audit recomputes detection-fixed limits, arrival sweep, fees,
  shadow depth, hash/accounting statistics, source hashes, collector liveness,
  and PnL identities without importing the execution engine.
- Any audit failure invalidates the run; an internal arithmetic pass cannot
  rescue operationally degraded evidence.

## Safety

- No order submission, cancellation, merge, redeem, conversion, leverage, or
  live-account signing.
- Only an ephemeral in-memory benchmark key may sign the v2 FOK payload.
- No production credentials are read.
- Recorder, sweeper, and watchdog are not stopped or restarted by the probe.

## Decision labels

- `DATA_BLOCKED`: no reconciled target orders or no valid cache/RTT evidence.
- `PAPER_FILL_PATH_NOT_OBSERVED`: reconciled BUY attempts exist, none fill.
- `PAPER_FILL_PATH_OBSERVED`: at least one reconciled BUY receives a paper fill.
- PnL labels are separate and never authorize production.

## Formal run boundary

- duration: at least four hours or 1,000 reconciled target events, whichever
  comes first;
- source hash and collector PID/liveness equal at start and end;
- zero submissions and zero live-account signatures;
- no planned or filled paper order may use a stale RTT sample;
- aggregate and per-provider pending-hash accounting must close;
- final target denominator is mined over the same block range;
- independent audit `ok=true`;
- production remains **NO-GO** regardless of fill or PnL result.
