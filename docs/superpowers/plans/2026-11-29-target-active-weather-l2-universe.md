# Target-Active Weather L2 Universe Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement, test, safely deploy, admit and evaluate a PIT target-active temperature L2 universe with append-only mid-session membership.

**Architecture:** A pure builder selects active highest/lowest-temperature buckets for target-active events and a separate append-only discovery path adds new conditions. `ClobMarketCacheStream` opens late-joining shards without touching existing shards; `clob_l2_recorder` journals membership, writes a final manifest, and the replay verifies the journal. The trade recorder and sweeper merge the same membership rows so admission covers the exact L2 scope.

**Tech Stack:** Python 3.11, asyncio, websockets, pytest, JSONL, Gamma/Data API public reads.

**Spec:** `docs/superpowers/specs/2026-11-29-target-active-weather-l2-universe-design.md`

## Global Constraints

- No credentials, private API, order signing, order submission, or production action.
- No change to target-taker signal/execution gates.
- No use of post-signal target activity to claim prior L2 availability.
- No reconnect/resubscribe of an existing shard.
- No `git add -A`; stage only explicit paths.
- Keep `DATA_BLOCKED`, `PNL_PENDING`, and production `NO-GO`.

## Review Focus

- A target event active at T0 but with a bucket missing from the builder must fail the startup test.
- A lowest-temperature target event must never be excluded by a highest-only predicate.
- A condition first observed after T0 must be journaled before its first shard event.
- A duplicate candidate must not create a second shard or duplicate fee entry.
- A final manifest or journal mismatch must make replay incomplete, never silently clean.

---

### Task 1: PIT target-active universe builder

**Files:**
- Create: `scripts/target_active_universe.py`
- Test: `scripts/test_target_active_universe.py`

**Interfaces:**
- Produces: `is_target_temperature_slug(value: object) -> bool`
- Produces: `build_target_active_markets(events, activity_rows, *, start_ts, lookback_seconds=86400, seen_ts=None) -> list[dict]`
- Produces: `build_catalog_baseline(events, *, seen_ts) -> dict[str, dict]`

- [ ] **Step 1: Write failing tests** for highest+lowest inclusion, no volume gate, adjacent-bucket inclusion, 24h lookback, non-temperature exclusion, malformed metadata, and deterministic token coverage.
- [ ] **Step 2: Run `pytest scripts/test_target_active_universe.py -q`; expected FAIL for missing module.**
- [ ] **Step 3: Implement the pure builder** with pair-preserving rows and explicit `policy='target-active-temperature-v1'`.
- [ ] **Step 4: Run the focused test; expected PASS.**

### Task 2: Append-only stream shards

**Files:**
- Modify: `scripts/clob_market_cache_stream.py`
- Test: `scripts/test_clob_market_cache_stream.py`

**Interfaces:**
- Produces: `async ClobMarketCacheStream.add_shard(tokens, *, fee_schedules=None) -> dict`
- Guarantees: existing shard indices, generations and sockets are unchanged.

- [ ] **Step 1: Write failing tests** proving a new shard receives generation 1, connects after existing shards, rejects duplicate tokens, and leaves old shard generation unchanged.
- [ ] **Step 2: Run the focused tests; expected FAIL for missing method.**
- [ ] **Step 3: Implement append-only shard registration and startup wait.**
- [ ] **Step 4: Run focused tests; expected PASS.**

### Task 3: Membership journal and final manifest

**Files:**
- Modify: `scripts/clob_l2_recorder.py`
- Test: `scripts/test_clob_l2_recorder.py`

**Interfaces:**
- Produces: `MembershipJournal` pure append/serialize class.
- Produces: membership events `poly_weather.clob_l2_membership_event_v1`.
- Produces: final manifest with `membership_journal` content-addressed reference.
- Stop boundary carries `final_manifest_path`, `final_manifest_sha256`, `membership_epochs`, and final counts.

- [ ] **Step 1: Write failing tests** for epoch ordering, duplicate rejection, journal digest stability, add-before-event ordering, and final manifest union.
- [ ] **Step 2: Run focused tests; expected FAIL.**
- [ ] **Step 3: Implement journal, dynamic add loop injection and final manifest.**
- [ ] **Step 4: Run focused tests; expected PASS.**

### Task 4: Dynamic candidate discovery

**Files:**
- Create: `scripts/target_active_discovery.py`
- Modify: `scripts/clob_l2_recorder.py`
- Test: `scripts/test_target_active_discovery.py`

**Interfaces:**
- Produces: `TargetActiveDiscovery.poll() -> list[dict]` using injected catalog and activity fetchers.
- Candidate row contains `reason`, `observed_ts`, `source_ts`, `source_sha256`, `markets`.
- Catalog refresh is 10 seconds; activity refresh is 2 seconds; no candidate is inferred from a later session.

- [ ] **Step 1: Write failing tests** for new-listing detection, target-trade detection, deduplication, source timestamps and no future rows.
- [ ] **Step 2: Run focused tests; expected FAIL.**
- [ ] **Step 3: Implement the discovery adapter and recorder integration.**
- [ ] **Step 4: Run focused tests; expected PASS.**

### Task 5: Replay final-membership verification

**Files:**
- Modify: `scripts/clob_l2_replay.py`
- Test: `scripts/test_clob_l2_replay.py`

**Interfaces:**
- Consumes: membership events and final manifest reference.
- Produces: `membership_epochs`, `membership_journal_verified`, final token/shard counts in replay output.
- Incomplete on any missing journal, event-order violation, token union mismatch, or final-manifest mismatch.

- [ ] **Step 1: Write failing tests** for valid dynamic membership, missing journal, post-event addition, and final union mismatch.
- [ ] **Step 2: Run focused tests; expected FAIL.**
- [ ] **Step 3: Implement final-manifest verification and dynamic expected-token union.**
- [ ] **Step 4: Run focused tests; expected PASS.**

### Task 6: Trade recorder and sweeper scope integration

**Files:**
- Modify: `scripts/recorder.py`
- Modify: `scripts/sweeper.py`
- Modify: `scripts/research_collector.py`
- Test: `scripts/test_recorder_dedup.py`
- Test: `scripts/test_sweeper_backoff.py`
- Test: `scripts/test_research_collector.py`

**Interfaces:**
- Produces: `load_target_active_supplement(path) -> list[dict]`.
- The effective trade universe is the union of the V4 universe and the L2 membership file.
- Supervisor launches L2 with the frozen period, target-active universe path and discovery intervals.

- [ ] **Step 1: Write failing tests** for supplement merge, deduplication, closure, and supervisor command arguments.
- [ ] **Step 2: Run focused tests; expected FAIL.**
- [ ] **Step 3: Implement supplement loading and supervisor wiring.**
- [ ] **Step 4: Run focused tests; expected PASS.**

### Task 7: Verification and safe deployment

**Files:**
- Create: `data/research/target_behavior_replication_2026-11-04/continuous/target_active_l2_universe_20261129T231603Z/*`

- [ ] **Step 1: Run focused tests and full regression.**
- [ ] **Step 2: Run `compileall` and a bounded 10-minute public L2 smoke.**
- [ ] **Step 3: Freeze PREREG, source hashes, universe hash and launch command.**
- [ ] **Step 4: Restart the collector only after the existing L2 child stops naturally.**
- [ ] **Step 5: Monitor natural completion, run replay/admission, then run unchanged target-taker execution.**
- [ ] **Step 6: Commit explicit files, push, and record the final evidence.**
