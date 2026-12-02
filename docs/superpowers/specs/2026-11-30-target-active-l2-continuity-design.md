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

## Design Amendment 1 — Bounded Same-Lane Server Regression (Superseded)

**Status:** rejected by preflight `preflight_regressionfix_20261130T082400Z`.
The hypothesis treated the shard watermark as causally meaningful across all
tokens. A second bounded preflight still failed in three consecutive sessions
at `4,906/4,906` ready tokens and `32/32` physical connections, with zero gaps
or reconnects, when a `price_change` was only 1-3 ms behind a shard watermark
despite a 1,000 ms publication lag. The global watermark cannot distinguish an
unrelated-token frame from a genuine same-token regression and is therefore not
a valid merge invariant. The original analysis remains preserved as negative
evidence.

**Evidence:** `SERVER_TIME_REGRESSION_ANALYSIS_20261130T081100Z.json`

Three independent bounded preflights reached `4,906/4,906` ready tokens and
`32/32` physical connections with zero gaps, reconnects or lane reconnects,
then failed closed in shard 0. Each failure was a unique `price_change` frame
whose server timestamp was only 7-10 ms older than the emitted shard
watermark. In each case the older frame had first arrived after a newer-server-
timestamp frame on the same physical lane.

Across the 72,021 retained unique events from those preflights, adjacent
same-lane receive-order server regressions were common: 2,336 events, all
`price_change`, with regression range `1..65 ms` (p50 `4 ms`, p99 `29 ms`) and
receive lag versus the immediately newer server timestamp of at most `56.296
ms`. The recorder emitted zero out-of-order server timestamps in the retained
tapes. The failure is therefore caused by per-row reorder ageing admitting a
newer timestamp before a still-pending older timestamp, not by transport loss,
token readiness, fees or receive-order reversal.

The public replay and live cache already define the existing causal
server-regression bound as `MAX_CAUSAL_SERVER_REGRESSION_MS = 1000`. The lane
merger will use that unchanged bound as a publication-lag floor rather than
silently accepting or discarding regressions:

1. For a redundant shard, compute the redacted server frontier as each active
   lane's maximum observed server timestamp, minus 1000 ms.
2. Emit only unique frames whose server timestamp is at or below that frontier
   once the configured reorder window has also elapsed.
3. Keep the existing sort, duplicate suppression and fail-closed late-event
   check. If a frame arrives after its lane has already advanced more than
   1000 ms beyond it, the merge still fails closed.
4. The emitted tape remains server-time monotonic; the cache/replay
   `server_time_regressions` gates remain zero and are not relaxed.

## Design Amendment 2 — Per-Token Causal Server Watermarks

The canonical L2 state is per token. A server timestamp does not impose a
total causal order over different token books, even when those tokens share a
logical shard. The redundant-lane merger therefore keeps duplicate suppression
and the bounded receive/reorder window, but changes its late-event invariant:

1. Every frame records the token books it can mutate. A `book` or
   `tick_size_change` names one asset; a `price_change` names every asset in its
   batch.
2. The merger maintains an emitted server timestamp watermark per shard and
   token, not one shard-wide watermark.
3. A unique eligible frame fails closed only if its timestamp is older than the
   emitted watermark for one of the token books it can mutate.
4. A frame whose timestamp is older than a different token's watermark is not a
   causal regression and must not be rejected.
5. Within a drain, eligible frames still sort by server timestamp with full-book
   priority and deterministic identity tie-breaking. The cross-lane server
   barrier still prevents a faster lane from running an unbounded distance
   ahead of its peer.

No cache, replay, admission or target-taker threshold is changed. The emitted
tape must still produce zero cache/replay server-time regressions; if the feed
contains a real same-token regression that cannot be emitted monotonically, the
session fails closed rather than dropping or relabelling the update.

The first per-token implementation still incorrectly let a
`last_trade_price` observation advance the token's depth watermark and failed
after 113 seconds on a 42 ms gap behind that trade print. Trade prints and
server errors are observations, not depth mutations, and therefore do not
participate in book watermarks. Only `book`, `price_change` and
`tick_size_change` mutate depth order.

After that correction, preflight `5d95e71e...` stopped naturally with
`4,906/4,906` ready tokens, `32/32` physical connections, complete fees, zero
gaps/reconnects, zero server-time regressions and a replay result of one
complete, clean session. This bounded preflight is supporting evidence only;
the admission decision still requires the frozen 86,400-second confirmation
session.

## Design Amendment 3 — Reconcile Late Full Books Before Failing

Session `f41743491abd4409bdc8776310764aa0` reached
`4,906/4,906` ready tokens and `32/32` physical lanes, then failed after
`2,111.556937` seconds when a unique full `book` snapshot arrived after a newer
delta for the same token. The lane merger rejected the snapshot at its emitted
depth watermark before `BookCache` could apply the existing stale-snapshot
reconciliation rule. A full snapshot is not itself a depth mutation until the
cache decides whether it advances or is stale; routing it through the emitted
watermark check therefore loses valid evidence and creates a false fatal.

The corrected invariant is:

1. `price_change` and `tick_size_change` remain subject to the emitted
   per-token depth watermark.
2. A full `book` snapshot is always passed to `BookCache`; the cache accepts it
   when it is newer, reconciles it within the existing bounded tolerance, or
   records it as stale without mutating the book.
3. No synthetic level is created, no replay threshold is relaxed, and a real
   same-token delta regression still fails closed.

## Design Amendment 4 — Session Startup and One-Period Bounds

The superseded successor `4b939c1e131b4b06b8dd8fd8514d6eb8` started at
`2026-11-30T09:48:50Z` with `universe_fresh=false` and
`universe_age_seconds=4,342.909`. It was auto-created by the old implementation
because `--max-periods 1` counted only successful periods. Its stop manifest
was rebuilt later with a fresh mtime and incorrectly appeared fresh; the
immutable start boundary remains the authority and the session is inadmissible.

The corrected rules are:

1. Before the start boundary is published, a declared universe must be fresh;
   a stale startup snapshot fails without a session boundary.
2. `--max-periods N` bounds period attempts, including failed attempts; a
   one-period deployment never starts an in-process successor.
3. Session completeness and stop-boundary freshness use the startup manifest,
   never a reconstructed final manifest, so a later file mtime cannot launder a
   stale start.

The bounded preflight `b1cb2a02753149abb2b703d086ccd083` on the new
`2,607`-condition / `5,214`-token snapshot stopped naturally after
`302.447879` seconds with `5,214/5,214` ready and seen tokens, `34/34`
physical lanes, complete fees, zero gaps/reconnects/errors/stale/server-time
regressions, and a replay result of one complete and one clean session. This is
supporting evidence only; admission still requires the frozen 86,400-second
confirmation session.


## Design Amendment 5 — Recover a Stale Redundant-Lane Backlog

Session `848e85cc477c41b6864eb7e493b7e90a` stopped cleanly at the transport
level after `9,176.374606` seconds with `5,214/5,214` tokens still ready, zero
logical gaps and zero reconnects, but failed because a unique `price_change`
from one redundant lane arrived `5,811 ms` behind the emitted per-token
watermark. Adjacent buffered frames from that lane showed roughly five minutes
of receive lag. Applying the frame would rewind causal state; simply dropping
it could lose a real level mutation.

The accepted recovery is:

1. Treat a unique same-token depth frame older than the emitted watermark as a
   lagging-lane condition, not a whole-session failure.
2. Discard only that lane's pending frames, close and reconnect that physical
   lane, and keep the surviving ready lane as the live source.
3. Invalidate every token named by the rejected frame and require the existing
   bounded public `/books` repair loop to install an authoritative full book
   before the token becomes ready again.
4. Record a covered `stale_lane_backlog_recovered` continuity event. No
   synthetic level is created, no stale delta is applied, and no admission,
   replay, fee, coverage or target-taker threshold changes.
5. If no ready survivor exists, the session still fails closed.


## Deployment Boundary

No session is admitted merely because it starts with two lanes. It must still
run to its natural 24-hour stop, have fresh frozen-universe evidence, and pass
the existing replay 21/21, trade coverage 27/27, fee/boundary 11/11 and
unchanged target-taker gates. PnL remains `PNL_PENDING`; private lifecycle,
queue and fee receipts remain `DATA_BLOCKED`; production remains `NO-GO`.

## Design Amendment 6 — Bound a Stalled Active-Lane Barrier

Session `1770b2dfcafa412388ae7381f89a6425` was invalidated after
`2,196.553996` seconds. Two shards recorded permanent
`lane merge pending queue overflow` errors even though a ready survivor lane
remained connected. The shard-wide server barrier was computed from the minimum
latest timestamp across active replica lanes. One peer stopped advancing while
the fast lane kept receiving; the fast lane's rows above the barrier never
became eligible, pending reached its hard cap, and `submit` raised
`OverflowError`. The existing stale-backlog recovery did not run because it
requires a late frame to reach `drain`.

The accepted invariant is:

1. The cross-lane server barrier remains bounded, but an active lane whose
   observed server watermark does not advance for 30 seconds, or whose
   watermark lags the fastest active lane by 30 seconds, is treated as a
   stalled peer rather than blocking the survivor indefinitely.
2. `drain` raises a typed `BarrierStalledError` with exact shard and lane
   coordinates before `max_pending` can overflow.
3. The flush loop discards only the stalled lane's pending backlog, removes it
   from the active set, preserves the survivor's pending fast-lane frames, and
   closes only the stalled socket. The normal lane loop reconnects it; until it
   is ready again `redundancy_ready` is false.
4. The recovery is recorded as a covered
   `barrier_stalled_lane_recovered` continuity event. No book is rewound, no
   synthetic depth is created, and no replay, fee, coverage, fill or admission
   threshold changes.
5. Exact regression evidence is retained in
   `artifacts/ROOT_CAUSE_LANE_BARRIER_STALL_20261202T163500Z.json` and the
   invalidated session's immutable stop boundary.
