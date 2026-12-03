# Stage AG — Pre-subscribed CLOB Book Copyability Design

## Intent

Stage AF proved that full-transaction Polygon pending WebSocket delivery observes
89.35% of target-owned orders and that REST pre-book retrieval consumes about
0.9s, leaving only about 0.19s before the local receipt. Stage AG tests the next
executable question:

> If the order book for every active weather token is already cached before the
> target signal, can the unchanged five-share/one-cent copy rule be evaluated,
> an order constructed and signed, and the request reach CLOB before the target
> order's local receipt?

The experiment is read-only. It never submits, cancels, or signs a live order.

## Goals

1. Maintain a pre-subscribed local CLOB order-book cache for the active weather
   token universe before target orders are observed.
2. Evaluate the exact Stage AE/AF copyability rule from that cache at the
   pending-signal timestamp: five shares, best level, one adverse tick, one-cent
   maximum adverse move.
3. Measure local order construction + EIP-712 signing + API payload
   serialization with an ephemeral test key.
4. Measure read-only CLOB network RTT on the same host/proxy and report both
   one-way and full-RTT arrival bounds.
5. Reconcile every observed target order to the target receipt and mined
   `OrderFilled` denominator.
6. Measure cache coverage, cache/REST agreement, stream gaps, and whether any
   copyable event has a positive post-cache time budget.

## Non-goals

- no order submission, cancellation, relayer transaction, real key, or balance;
- no PnL claim from a cache hit;
- no MODE/price/role/size gate discovery;
- no MERGE/CONVERSION alpha claim;
- no production or paper promotion based on this diagnostic alone.

## Universe

At probe start, fetch all active weather events from Gamma with the existing
`scan.get_events(strict=True)` path and include every active, non-closed,
accepting market with two CLOB token IDs. Do not apply the recorder's
`min_vol >= 50` economic filter. Record token, condition, leg, event, and
generation.

The universe is split into deterministic sorted shards of at most 2,000 asset
IDs. Each shard is a separate CLOB market WebSocket with
`initial_dump=true`, `level=2`, and `custom_feature_enabled=false`. Shards are
opened sequentially with a bounded stagger to avoid the observed TLS/proxy
burst failures. A shard is not marked ready until it has produced an initial
book for every asset in that shard or the ready deadline expires.

The formal 60-minute probe uses a fixed universe captured at start. It does not
dynamically resubscribe mid-run: a fresh 2,000-token initial dump creates a
message burst and can invalidate timing evidence. After the run, fetch the
active universe again and report newly listed tokens that were not covered; any
target signal in such a token remains a cache-unavailable denominator row.

## Cache construction

The cache stores, per token:

- bids and asks as `price -> aggregate size`;
- tick size and min order size from the full book event;
- server book timestamp, local receive timestamp, stream generation, version;
- ready/error state and the last shard reconnect generation.

`book` replaces the full side state. `price_change` sets each affected level to
the new aggregate size and removes it when size is zero. Events received before
a token is ready are buffered and applied after the initial book. A shard
disconnect marks every token in that shard not-ready and discards stale buffered
events; the shard reconnects with a fresh initial dump.

## Signal-time path

For each unique target-owned order extracted from the pending full-transaction
WebSocket:

1. capture monotonically increasing `detected_ts`;
2. query the local cache; record full best bid/ask, sizes, tick, age/version,
   cache ready state, and the top five levels per side;
3. apply the unchanged Stage AE/AF five-share/1c rule;
4. for copyable events, build and EIP-712-sign a v2 order with an ephemeral
   in-memory key, then serialize the official `/order` API body;
5. start the existing receipt watcher concurrently;
6. record `local_ready_ts`, `receipt_ts`, `receipt - detected`, and
   `receipt - local_ready`.

No real account key, API credential, order nonce, or submission is used. The
signed benchmark order is retained only as a digest and timing row.

## Cache correctness

Two validation layers run in the background:

- **ambient validation:** every 60 seconds, choose a deterministic rotating
  sample of ready tokens, snapshot the cache, fetch the same tokens through the
  CLOB batch `/books` endpoint, and compare best bid/ask/sizes; discard a
  comparison if the cache version changed while the REST request was in flight;
- **signal validation:** for each distinct target token observed, enqueue one
  REST validation; record agreement or a mutation/gap reason without delaying
  the signal decision.

Initial shard books must eventually be validated on a deterministic sample.
The experiment reports raw agreement and coverage; it does not hide divergent
books inside an aggregate.

## Timing and network bounds

A read-only `GET https://clob.polymarket.com/time` loop samples persistent
connection RTT throughout the run. For every copyable signal record:

- local compute = cache query + order build + signature + JSON serialization;
- `local_ready = detected + compute`;
- one-way bound = `receipt - local_ready - rtt/2`;
- full-RTT bound = `receipt - local_ready - rtt`.

The one-way bound is the optimistic arrival estimate; the full-RTT bound is the
conservative estimate. A positive value means an order could plausibly reach
CLOB before the local receipt under that network assumption; it does not prove
server acceptance or a fill.

## Required outputs

- `UNIVERSE.jsonl` and shard assignment;
- `CACHE_STREAM_SUMMARY.json`;
- `SIGNAL_CACHE_SNAPSHOTS.jsonl`;
- `LOCAL_ORDER_LATENCY.jsonl`;
- `RECEIPT_LINKS.jsonl`;
- `BOOK_VALIDATIONS.jsonl`;
- `NETWORK_RTT.jsonl`;
- `mined_target_fills.jsonl`;
- `SUMMARY.json`, `SUMMARY.md`, `README.md`, `SOURCE_AUDIT.json`, and
  `SHA256SUMS`.

## Analysis invariants

- Every signal row has a unique target-order key.
- Every cache decision points to the cache snapshot used at detection.
- Every copyability row is independently recomputable from that snapshot.
- No target event is dropped solely because the cache is unavailable; it is
  marked unavailable and counted in coverage.
- No receipt/link row is counted unless the transaction succeeded and the
  target fill matches the decoded order.
- Empty cache, malformed levels, mixed tick sizes, and reconnects fail closed.
- All target events remain in the denominator, including non-copyable and
  cache-miss events.
- The denominator is independently re-fetched from Polygon after the run.

## Decision labels

The experiment reports one of:

- `CACHE_PATH_FEASIBLE_DESCRIPTIVE`: cache/readiness and latency evidence are
  sufficient to justify the next paper-fill experiment;
- `CACHE_PATH_NOT_FEASIBLE`: cache or local/network budget fails for the
  observed pre-inclusion signals;
- `DATA_BLOCKED`: too few reconciled/copyable observations or cache correctness
  cannot be established.

These labels do not add a trading gate or authorize production. The next
experiment, if warranted, must use the same rule and simulate queue/fill/PnL
with the recorded lead times.

## Safety and production boundary

- `orders_submitted=0`
- `orders_signed=0` for live accounts; only ephemeral benchmark signatures
- no private keys or credentials read from the environment
- no real money, leverage, merge, redeem, cancel, or relayer action
- production remains **NO-GO**
