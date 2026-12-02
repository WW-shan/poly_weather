# Target-Active L2 Continuity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the target-active weather L2 universe cover every PIT active listed target-family market and survive observed single-lane upstream server shutdowns without a logical gap or synthetic depth.

**Architecture:** Expand the T0 startup universe to the full active target-family catalog, retain append-only new-listing discovery, and run two hot market-stream lanes per logical shard. A bounded per-shard merger de-duplicates identical server frames and emits unique frames in server-time order; a physical close is nonfatal only while another ready lane continuously carries the same logical shard.

**Tech Stack:** Python 3.11, asyncio, websockets, pytest, existing BookCache/CLOB replay and target-taker evidence tooling.

**Spec:** `docs/superpowers/specs/2026-11-30-target-active-l2-continuity-design.md`

## Global Constraints

- Keep private lifecycle/queue/fees `DATA_BLOCKED`.
- Keep PnL `PNL_PENDING`.
- Keep production `NO-GO`.
- Never read credentials, sign orders or submit orders.
- Never change the frozen target-taker protocol, selector, replay, primary 30-second delay or gates.
- Never rewrite, relabel or repair d40/b272.
- Never use synthetic depth or post-signal backfill.
- Use explicit paths for every git add; never `git add -A`.
- Admission requires a naturally completed, clean session of at least 86,400 seconds.

## Review Focus

- A duplicate frame from the second lane must not poison receive-order or server-time counters.
- A cross-lane frame delivered late must not rewind a newer book or emit after a newer causal event.
- A `1001` close must become nonfatal only while another lane is demonstrably ready and connected at that exact transition.
- Merge backlog overflow or an unidentifiable frame must fail closed, not silently drop data.
- A stale snapshot or a fresh universe failure must remain disqualifying.

---

### Task 1: Expand the startup universe to the PIT active catalog

**Files:**
- Modify: `scripts/target_active_universe.py`
- Modify: `scripts/test_target_active_universe.py`

**Interfaces:**
- Consumes: `build_catalog_baseline(events, seen_ts)` and `build_target_active_markets(...)`.
- Produces: `build_snapshot(...)` where `.universe` equals the full target-family active baseline and `.target_active` retains the narrower event-selected subset.

- [ ] **Step 1: Write failing contract tests**

Add a test asserting that an unrelated active highest-temperature condition appears in `snapshot['universe']`, that target activity only populates `snapshot['target_active']`, and that all universe rows use `seen_ts`. Keep the existing ended-market exclusion assertion.

- [ ] **Step 2: Run the red test**

Run: `pytest scripts/test_target_active_universe.py -q`
Expected: FAIL because `snapshot['universe']` currently excludes catalog-reserve conditions.

- [ ] **Step 3: Implement the PIT catalog superset**

In `build_snapshot`, compute the catalog baseline first, set `universe` to that sorted baseline, retain the narrower rows under `target_active`, and return counts for both. Preserve hashes and selected event slugs.

- [ ] **Step 4: Run green tests**

Run: `pytest scripts/test_target_active_universe.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/target_active_universe.py scripts/test_target_active_universe.py docs/superpowers/specs/2026-11-30-target-active-l2-continuity-design.md docs/superpowers/plans/2026-11-30-target-active-l2-continuity.md
git commit -m "research: expand PIT target-active L2 startup universe"
```

### Task 2: Add the bounded lane event merger

**Files:**
- Create: `scripts/clob_lane_event_merger.py`
- Create: `scripts/test_clob_lane_event_merger.py`

**Interfaces:**
- Produces: `LaneEventMerger(clock, reorder_seconds, seen_ttl_seconds, max_pending, max_seen)`.
- Produces: `submit(shard, item, lane_id, received_ts)` and `drain(shard, force=False) -> list[dict]`, where each returned row has `item` and `first_received_ts`.
- Produces: `pending(shard)`, `pending_total()`, `duplicates`, and `seen_size`.

- [ ] **Step 1: Write failing tests**

Cover duplicate identity across lanes, 1,200-ms versus 1,000-ms server order, book-before-delta tie order, expiry after the reorder window, seen-TTL duplicate suppression, and queue overflow raising `OverflowError`.

- [ ] **Step 2: Run red**

Run: `pytest scripts/test_clob_lane_event_merger.py -q`
Expected: FAIL because the module does not exist.

- [ ] **Step 3: Implement the merger**

Use a per-shard list and a bounded `OrderedDict` seen cache. Normalize price-change entries by server fields that affect book state; ignore volatile best-touch display fields. Parse millisecond timestamps. Emit unique frames sorted by `(timestamp, type_priority, fingerprint)`.

- [ ] **Step 4: Run green**

Run: `pytest scripts/test_clob_lane_event_merger.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/clob_lane_event_merger.py scripts/test_clob_lane_event_merger.py
git commit -m "collector: merge redundant L2 lanes deterministically"
```

### Task 3: Run two lanes per logical shard

**Files:**
- Modify: `scripts/clob_market_cache_stream.py`
- Modify: `scripts/test_clob_market_cache_stream.py`

**Interfaces:**
- Consumes: `LaneEventMerger`.
- Produces: `ClobMarketCacheStream(..., replicas_per_shard=2, replica_reorder_ms=5000)`.
- Produces health fields `physical_connections`, `physical_disconnects`, `recovered_transport_losses`, `redundancy_degraded_events`, `replicas_per_shard`, `redundancy_ready`, `lane_reconnects`, `replica_duplicates`, `replica_reorder_pending`, and `continuity_events`.

- [ ] **Step 1: Write failing lifecycle tests**

Add tests for: one ready lane closing with a ready survivor keeps generation/readiness and zero logical gaps/reconnects; final-lane loss increments gap/reconnect; two lanes are required for redundancy readiness; late shards open two lanes; duplicate frames persist once; malformed or overflowed merge input fails closed; default one-replica behavior remains unchanged.

- [ ] **Step 2: Run red**

Run: `pytest scripts/test_clob_market_cache_stream.py -q`
Expected: FAIL because `replicas_per_shard` is unsupported.

- [ ] **Step 3: Implement lane state and continuity**

Replace one `_shard_loop` task with one task per lane. Track lane health separately, feed parsed items through the merger, flush canonically, and invalidate/count a gap only when the last ready lane for a shard disappears. Record physical recoveries and replacement readiness without advancing logical generation.

- [ ] **Step 4: Run green**

Run: `pytest scripts/test_clob_market_cache_stream.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/clob_market_cache_stream.py scripts/test_clob_market_cache_stream.py
git commit -m "collector: add hot-standby market stream lanes"
```

### Task 4: Wire continuity evidence into the recorder and admission

**Files:**
- Modify: `scripts/clob_l2_recorder.py`
- Modify: `scripts/clob_l2_replay.py`
- Modify: `scripts/test_clob_l2_recorder.py`
- Modify: `scripts/test_clob_l2_replay.py`

**Interfaces:**
- Consumes: stream health fields from Task 3.
- Produces: status/stop-boundary continuity fields and admission result fields without changing pass thresholds.

- [ ] **Step 1: Write failing tests**

Assert the collector requests two replicas, writes continuity counters into status and stop health, and that replay/admission copies those counters while still failing on logical gaps/reconnects, errors, stale mutations or server-time regressions.

- [ ] **Step 2: Run red**

Run: `pytest scripts/test_clob_l2_recorder.py scripts/test_clob_l2_replay.py -q`
Expected: FAIL because recorder does not request or publish two-lane health.

- [ ] **Step 3: Implement recorder/admission evidence**

Configure `replicas_per_shard=2`, publish all lane counters, and surface them in replay session summaries and `finalize_target_active_session.py` admission output. Do not change any success predicate.

- [ ] **Step 4: Run green**

Run: `pytest scripts/test_clob_l2_recorder.py scripts/test_clob_l2_replay.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/clob_l2_recorder.py scripts/clob_l2_replay.py scripts/test_clob_l2_recorder.py scripts/test_clob_l2_replay.py
git commit -m "research: admit evidence from redundant L2 lanes"
```

### Task 5: Rebuild the frozen snapshot and verify the implementation

**Files:**
- Modify: `data/tape/target_active_l2_universe.json`
- Modify: `data/tape/target_active_l2_snapshot.json`
- Modify: `data/tape/target_active_catalog_baseline.json`
- Modify: mission evidence under `continuous/target_active_l2_universe_20261129T231603Z/`

**Interfaces:**
- Consumes: Task 1 builder and public read-only data.
- Produces: a fresh frozen snapshot with target-active and catalog-reserve counts.

- [ ] **Step 1: Build a UTC-stamped public snapshot**

Run the existing builder with a new evidence directory and a fresh `--now`; record command, stdout, hashes and source inputs.

- [ ] **Step 2: Run focused verification**

Run target-active, merger, stream, recorder and replay tests. Expected: zero failures.

- [ ] **Step 3: Run full verification**

Run: `pytest -q`
Expected: zero failures.

- [ ] **Step 4: Run a bounded live two-lane preflight**

Collect a short public session in a separate output directory. It must show two ready physical lanes per logical shard and zero logical gaps/reconnects. This preflight is not the admission session.

- [ ] **Step 5: Commit and push explicit paths**

Stage only the named code, tests, snapshot, docs and mission evidence. Commit and push.

### Task 6: Retire invalid sessions and deploy the admission session

**Files:**
- Modify: mission `STATE.json`, `LEDGER.jsonl`, `FINDINGS.md`, `NEXT_ACTION.md`, `HANDOFF.md`
- Create: supersession evidence for `e54e703a...` and `500f540a...`

- [ ] **Step 1: Preserve and mark both invalid sessions**

Copy stop/final evidence without rewriting raw tapes. Record `e54e703a...` as `SUPERSEDED_EXCHANGE_CLOSE` and `500f540a...` as `SUPERSEDED_STALE_UNIVERSE`.

- [ ] **Step 2: Stop the supervisor safely**

Stop the collector supervisor, confirm no stale child owns the status path, and verify launchd will not restart an unsafe command.

- [ ] **Step 3: Deploy committed code and fresh universe**

Start the supervisor with the untouched command and record the new start boundary, manifest and universe hash.

- [ ] **Step 4: Establish start gates**

Verify fresh universe, two ready lanes per shard, complete fees, 100% ready tokens, zero logical gaps/reconnects/errors and a clean startup replay.

- [ ] **Step 5: Keep the turn alive to the natural stop**

Poll through at least 86,400 seconds. Do not select a rerun after inspecting outcomes.

### Task 7: Run admission and the unchanged target-taker protocol once

**Files:**
- Create: final admission, target-taker run and independent audit evidence under the mission.

- [ ] **Step 1: Finalize the naturally stopped session**

Run `finalize_target_active_session.py`; require boundary/fee 11/11, replay 21/21, trade coverage 27/27, clean and complete evidence.

- [ ] **Step 2: Run the frozen protocol only if admission passes**

Use the unchanged protocol, selector and replay hashes; primary delay 30 seconds; 5/15/60 seconds remain diagnostics.

- [ ] **Step 3: Audit the result**

Require request coverage >=50%, fills >=100, fee coverage 100%, causal depth reconciliation 100%, and limit/shared-depth audit 100%.

- [ ] **Step 4: Record terminal boundaries**

Update mission ledger and state. Keep private lifecycle/queue/fees `DATA_BLOCKED`, PnL `PNL_PENDING`, production `NO-GO`.

- [ ] **Step 5: Commit and push evidence with explicit paths**

### Task 8: Scope server-order causality to each token

**Files:**
- Modify: `scripts/clob_lane_event_merger.py`
- Modify: `scripts/clob_market_cache_stream.py`
- Modify: `scripts/test_clob_lane_event_merger.py`
- Modify: `scripts/test_clob_market_cache_stream.py`
- Create: mission `artifacts/SERVER_TIME_REGRESSION_ANALYSIS_20261130T081100Z.json`

**Evidence:** Six independent preflights failed after complete startup while
both global and 1,000 ms-lagged shard watermarks rejected `price_change` frames
only 1-10 ms behind the watermark. The server timestamp is not a total causal
order across unrelated token books in a shard.

- [ ] **Step 1: Write the failing cross-token ordering test**

Emit a newer frame for token A, then a unique older frame for unrelated token B.
Require token B to emit because no token-B state has advanced.

- [ ] **Step 2: Keep the same-token fail-closed test**

An older unique frame for the same token must still raise
`LateLaneEventError`; it must never be dropped, relabelled or accepted.

- [ ] **Step 3: Run red**

Run both merger tests and observe the unrelated-token case fail because the
current code applies a shard-wide watermark.

- [ ] **Step 4: Implement the frontier**

Record affected token identifiers for every frame. Replace the shard watermark
check with per-token emitted watermarks while retaining deterministic sorting,
the cross-lane barrier, force-drain and same-token late-event checks.

- [ ] **Step 4a: Exclude observation-only events from depth watermarks**

Add a failing test proving that a newer `last_trade_price` cannot block a later
causal `price_change`. Only `book`, `price_change` and `tick_size_change` may
advance per-token depth watermarks; trade prints remain immutable observation
evidence.

- [ ] **Step 5: Run green and focused suites**

Run the merger, stream, recorder, replay and target-active tests. Require zero
failures and zero emitted server-order regressions.

- [ ] **Step 6: Commit and push explicit paths**

Commit code, tests, design amendment and measured regression evidence before a
new bounded preflight or deployment.

### Task 9: Reconcile late full books and harden one-period startup

**Files:**
- Modify: `scripts/clob_lane_event_merger.py`
- Modify: `scripts/clob_l2_recorder.py`
- Modify: `scripts/test_clob_lane_event_merger.py`
- Modify: `scripts/test_clob_l2_recorder.py`
- Create: `artifacts/INVALID_SESSIONS_20261130T103900Z.json`

**Evidence:** `f41743491abd4409bdc8776310764aa0` failed after 2,111.56s on a
late full book rejected before cache reconciliation; `4b939c1e131b4b06b8dd8fd8514d6eb8`
was an inadmissible auto-successor with `universe_fresh=false` at its immutable
start boundary.

- [ ] **Step 1: Write failing tests**

Require a late full book to reach `BookCache`; require a stale declared universe
to fail before any start/stop boundary; require `--max-periods 1` to make exactly
one attempt even when it fails.

- [ ] **Step 2: Run red**

Observe the three tests fail against the prior implementation.

- [ ] **Step 3: Implement the narrow fix**

Exclude full books from the merger watermark check, reject stale declared starts
before publishing, count attempts not successes, and use the startup manifest for
stop freshness/completeness.

- [ ] **Step 4: Run green and full verification**

Run focused L2 suites and then `pytest -q`; require zero failures.

- [ ] **Step 5: Commit and push explicit paths**

Stage only the four code/test files and mission evidence explicitly.

### Task 10: Re-freeze snapshot and preregistration

**Files:**
- Create: fresh snapshot evidence under `artifacts/snapshot_*_latestpit/`
- Create: `SOURCE_HASHES_<UTC>.json`, `PREREG_<UTC>.json`, `PREREG_<UTC>.sha256`
- Modify: mission runbook and state documents

- [ ] **Step 1: Build the PIT snapshot**

Use the complete active catalog and 24h target activity at a new UTC timestamp;
record counts, hashes, command and build logs.

- [ ] **Step 2: Run a bounded preflight**

Require 100% ready/seen, two physical lanes per shard, complete fees, zero
gaps/reconnects/errors/stale/server-time regressions, and a zero-anomaly replay.

- [ ] **Step 3: Freeze source hashes and preregistration**

Bind the new snapshot, fixed code commit, preflight evidence, unchanged protocol
hashes and all existing gates.

- [ ] **Step 4: Commit and push explicitly**

Commit only the named snapshot, evidence, prereg and mission documents.

### Task 11: Recover stale redundant-lane backlog without weakening causality

**Files:**
- Modify: `scripts/clob_lane_event_merger.py`
- Modify: `scripts/clob_market_cache_stream.py`
- Modify: `scripts/test_clob_lane_event_merger.py`
- Modify: `scripts/test_clob_market_cache_stream.py`
- Create: `artifacts/INVALID_SESSION_848E_20261201T000000Z.json`

**Evidence:** Session `848e85cc477c41b6864eb7e493b7e90a` failed after
`9,176.374606s` when a unique `price_change` arrived `5,811 ms` behind the
per-token watermark; the source lane had about five minutes of receive lag.

- [ ] **Step 1: Write failing tests**

Require the late-lane exception to expose shard/lane/token coordinates; require
per-lane backlog discard; require affected-token invalidation and covered lane
recycle without poisoning fatal state.

- [ ] **Step 2: Run red**

Observe missing coordinates, discard and recovery behavior fail.

- [ ] **Step 3: Implement minimal recovery**

Recycle only the lagging lane, invalidate only the affected tokens for
authoritative REST repair, and keep the survivor live.

- [ ] **Step 4: Run full verification**

Run the L2 suites and `pytest -q`; require zero failures.

- [ ] **Step 5: Commit and push explicit paths**
