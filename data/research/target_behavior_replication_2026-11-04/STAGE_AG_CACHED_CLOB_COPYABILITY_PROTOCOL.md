# Stage AG — Pre-subscribed CLOB Book Copyability Protocol

- **Status:** frozen before the formal live run.
- **Production:** **NO-GO / no real money / no leverage**.
- **Target:** `0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D`.
- **Purpose:** test whether a pre-subscribed CLOB book cache removes the Stage AF
  REST-book bottleneck and leaves enough time to construct/sign/submit a
  five-share copy before the target order's local receipt.
- **Read only:** no order submission, cancellation, merge, redeem, leverage, or
  live-key use. Only in-memory ephemeral benchmark signatures are allowed.

## Fixed inputs and rule

- Polygon pending transaction source: full-transaction
  `eth_subscribe("newPendingTransactions", true)`.
- CLOB market stream: `wss://ws-subscriptions-clob.polymarket.com/ws/market`.
- Universe: every active, non-closed, accepting Gamma weather market with two
  CLOB token IDs. No volume or spread gate.
- Shards: deterministic sorted shards of at most 2,000 tokens; each shard uses
  `initial_dump=true`, `level=2`; shards are opened sequentially with a
  one-second stagger.
- The universe is fixed at probe start. It is not dynamically re-subscribed
  mid-run, because a fresh 2,000-token snapshot burst can create a cache gap.
  After the run, the active universe is fetched again and newly listed tokens
  are reported as uncovered; any target signal in one remains in the
  denominator as a cache miss.
- Copy rule, unchanged from Stage AE/AF: five shares, best visible level, one
  adverse tick, maximum adverse move one cent.
- Target and exchange decoding: existing Stage AF/Stage AE code.
- Receipt polling: 0.25 seconds; receipt timeout: 180 seconds.
- Ambient cache/REST validation: 25 deterministic ready tokens every 60 seconds.
- Signal cache/REST validation: each distinct observed target token, queued
  without delaying the signal path.
- Read-only CLOB RTT: `GET https://clob.polymarket.com/time` every two seconds.
- Benchmark order: v2 FOK, EOA signature type, ephemeral in-memory key, no
  API credentials, no submission.

## Formal run

- Duration: **60 minutes** after a complete cache prewarm.
- Maximum target events: 500.
- Output directory:
  `data/research/target_behavior_replication_2026-11-04/stage_ag_cached_clob_copyability_<UTCstamp>/`
- Before the run, record protocol/spec/plan/source SHA-256, collector PIDs,
  universe digest, shard sizes, and pre-state.
- During the run, record shard gaps, reconnects, parse errors, cache versions,
  cache ages, signal snapshots, local signing latency, read-only RTT, and
  cache/REST validation rows.
- After the run, independently re-fetch the mined target-order denominator and
  audit every signal using a separate script.

## Timing definitions

For a cache-ready, copyable, receipt-reconciled event:

- `remaining_after_local_ready = local_receipt_ts - local_ready_ts`;
- optimistic arrival budget = `remaining_after_local_ready - RTT/2`;
- conservative arrival budget = `remaining_after_local_ready - RTT`.

Positive budget means the request could plausibly reach CLOB before the local
target receipt under that network assumption. It never proves server acceptance
or a fill.

A secondary, stricter diagnostic replaces the local receipt with the mined
block timestamp (`mined_block_ts`). It reports
`mined_block_ts - local_ready_ts - RTT/2` and the full-RTT variant. Because
block timestamps have one-second granularity, this is a conservative
cross-check, not the primary timing definition.

## Decision labels

- `CACHE_PATH_FEASIBLE_DESCRIPTIVE`: at least one stable cache/REST validation
  exists, at least one copyable event is receipt-reconciled, and at least one
  such event has a non-negative one-way arrival budget.
- `CACHE_PATH_NOT_FEASIBLE`: reconciled copyable events exist but none has a
  non-negative one-way arrival budget, or no copyable reconciled event exists.
- `DATA_BLOCKED`: no reconciled target events, no stable cache/REST validation,
  or the cache/stream data cannot be audited.

These labels are descriptive only. They do not add a production gate. Any next
paper-fill/PnL experiment must use the same five-share/1c rule and the observed
timing distribution.

## Data-quality invariants

- All observed target events remain in the denominator, including cache misses.
- Cache/REST comparisons are only counted when the cache version did not change
  during the request.
- A shard disconnect invalidates every book in that shard and forces a fresh
  initial dump/version.
- Missing timestamps, malformed levels, reconnects, and stale generations fail
  closed.
- Every target signal must reconcile to the decoded pending order, successful
  receipt, and matching mined `OrderFilled` row before it counts as verified.
- The final denominator is independently re-fetched from Polygon.
- No PnL, queue, fill, or alpha claim is made by this protocol.

## Abort conditions

Abort without treating the run as valid if any occurs:

- any real account key or production credential is read;
- any order/cancel/merge/redeem action is attempted;
- protocol/source hashes change after the run starts;
- the pending channel is unavailable for the whole window;
- cache readiness or stream health cannot be established;
- collector PIDs change or tape freshness/readiness fails.
