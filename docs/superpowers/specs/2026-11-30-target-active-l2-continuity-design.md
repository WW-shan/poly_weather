# Target-Active L2 Continuity and Coverage Design

**Date:** 2026-11-30
**Status:** frozen before implementation
**Mission:** `target_active_l2_universe_20261129T231603Z`
**Goal:** `01a22988-e4b3-7502-8fde-a5c96fb68299`

## Why

The first expanded session, `e54e703a...`, covered 3,306 tokens before a
single market socket closed with WebSocket `code=1001 reason=server shutting
down` after 11,958.694 seconds. The same close code independently affected
ordinary 790-840 token, 8-9 shard sessions on 2026-11-29 at 07:02, 07:24 and
07:46 UTC. This rules out late two-token shards and large-universe shard count
as the sole cause: the upstream service sends a one-lane server shutdown
periodically.

The current collector treats one physical socket as one logical shard. Any
server shutdown therefore invalidates the whole shard, increments both gaps
and reconnects, and makes a 24-hour session non-clean. A one-lane design cannot
provide a 24-hour zero-logical-gap guarantee against observed upstream node
shutdowns.

The PIT artifact `PIT_AVAILABILITY_ANALYSIS.json` also shows that the legacy
static target-active scope missed target trades on already-listed highest- and
lowest-temperature conditions. Those conditions did not have a reliable
pre-signal legacy-history row even when the complete active catalog already
contained them at session start.

## Goals

1. Start with every point-in-time active highest/lowest-temperature condition,
   not only conditions selected by a trailing target-activity history.
2. Continue to append genuinely new listings discovered after T0 through the
   existing append-only membership journal.
3. Preserve a continuous logical L2 timeline through upstream single-lane
   `1001`/graceful server shutdowns without inventing depth.
4. Keep all existing admission, replay, fee, boundary, trade-coverage and
   target-taker gates unchanged.
5. Keep private lifecycle/queue/fees `DATA_BLOCKED`, PnL `PNL_PENDING`, and
   production `NO-GO`.

## Non-goals

- No private APIs, credentials, order signing, order submission, or queue
  claims.
- No synthetic book, synthetic depth, repaired d40/b272 tape, or post-signal
  backfill.
- No change to the frozen target-taker protocol, selector, replay or gate
  thresholds.
- No retry-based rewriting of an already failed session into a clean one.

## PIT Universe

At T0, fetch the complete active public Gamma highest/lowest-temperature
catalog and the trailing 24-hour public target TRADE activity. The startup
universe is the complete active target-family catalog. Target-activity
conditions remain recorded in snapshot metadata as the target-active subset,
but no currently listed target-family bucket is omitted merely because its
legacy 24-hour volume or target history was absent.

The snapshot records:

- target-active and catalog-reserve condition/token counts;
- catalog observation timestamp;
- exact universe and baseline hashes;
- all selected target event slugs.

After T0, the existing 10-second full-catalog and 2-second public target
activity polls append only newly observed conditions through membership
epochs. A condition first observed after a signal remains non-causal for that
signal.

## Redundant Logical Shards

Each logical shard is carried by two independently connected market WebSocket
lanes. Both lanes subscribe to the same ordered token set and receive the
server's initial full book followed by deltas.

Every lane frame is normalized to its server identity and merged per logical
shard:

- duplicate server frames are persisted once;
- unique frames are emitted in server-time order with deterministic
  tie-breaking;
- initial books precede deltas at equal timestamps;
- full-depth books and price changes continue through the existing
  `BookCache`;
- `last_trade_price` frames remain actual public trade evidence;
- no frame is fabricated or inferred.

A short bounded reorder window absorbs cross-lane delivery skew. Queue
overflow, parse failure, persistence failure, cache invalidation, or a frame
that cannot be normalized fails closed.

## Continuity Rule

A physical lane close is **not** a logical gap when all of the following hold:

1. the closing lane had completed its per-token initial-book readiness;
2. at least one other lane for the same logical shard remains connected and
   ready at the instant the closing lane is removed;
3. the logical shard generation is not advanced;
4. the surviving lane's stream continues into the canonical merge queue; and
5. the physical close, surviving lanes and continuity proof are retained as
   explicit session evidence.

A lane loss without another ready connected lane is a logical gap. It follows
the existing fail-closed path: invalidate the shard, increment the logical
generation, increment `gaps` and `reconnects`, and make the session non-clean.

The physical lane may reconnect while another ready lane carries the logical
shard. Its initial dump is used only to re-establish standby readiness; newer
canonical state is never rewound. `session_clean` therefore remains tied to
zero logical gaps, zero logical reconnects, zero unrecovered errors, zero
replay anomalies and the existing cache invariants. Recovered physical lane
losses are separately counted and audited; they are not hidden.

## Interfaces and Evidence

`ClobMarketCacheStream` gains a bounded `replicas_per_shard` setting, a
server-order lane merger, per-lane health, and explicit physical-versus-logical
transport counters. The default remains one replica for existing callers; the
target-active collector uses two.

The status and stop boundary must expose at least:

- `physical_connections`;
- `physical_disconnects`;
- `recovered_transport_losses`;
- `redundancy_degraded_events`;
- `replicas_per_shard`;
- `redundancy_ready`;
- `lane_reconnects`;
- `replica_duplicates`;
- `replica_reorder_pending`.

Admission reports these fields but does not relax any existing threshold. The
unchanged target-taker protocol runs only after natural completion and all
admission gates pass.

## Failure Handling

- If initial redundancy cannot be established for every startup or late
  shard, the affected shard is a startup failure and the session fails closed.
- If redundancy degrades at runtime while one ready lane remains, the logical
  timeline continues and a replacement lane reconnects; the degradation is
  explicit evidence.
- If all lanes for a shard are lost, the session is invalid and must not reach
  the target-taker protocol.
- If any merge queue overflows or an event identity cannot be derived, the
  session fails closed.
- A stale universe at start remains disqualifying.

## Verification

TDD must prove:

- the PIT startup universe contains both target-active and catalog-reserve
  listed buckets without future rows;
- duplicate lane frames persist once;
- cross-lane out-of-order frames emit in causal server order;
- one lane's `1001` close with a ready survivor keeps the logical generation,
  ready cache, zero gaps/reconnects and records recovered transport evidence;
- loss of the final ready lane still fails closed;
- two lanes are required for `redundancy_ready` at startup and late shards;
- queue overflow, malformed identity and persistence failure fail closed;
- existing single-replica callers retain legacy behavior;
- admission surfaces physical recovery evidence without relaxing clean gates.

## Deployment Boundary

No session is admitted merely because it starts with two lanes. It must still
run to its natural 24-hour stop, have fresh frozen-universe evidence, and pass
the existing replay 21/21, trade coverage 27/27, fee/boundary 11/11 and
unchanged target-taker gates. PnL remains `PNL_PENDING`; private lifecycle,
queue and fee receipts remain `DATA_BLOCKED`; production remains `NO-GO`.
