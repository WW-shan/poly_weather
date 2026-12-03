# Stage AG Cached CLOB Copyability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and run a read-only live Stage AG probe that evaluates the unchanged five-share/1c copy rule from a pre-subscribed CLOB book cache and measures the local/network execution budget.

**Architecture:** A pure order-book cache module consumes market-channel `book` and `price_change` events. A sharded WebSocket manager keeps the full active-weather universe warm, while the existing Stage AF pending/receipt path supplies target signals. A read-only orchestrator records signal-time snapshots, ephemeral signing latency, CLOB RTT, cache/REST validation, and an independently mined denominator.

**Tech Stack:** Python 3.11, `websockets` with HTTP CONNECT proxy, `httpx` with SOCKS proxy, existing `eth_account`/`exchange_v2` v2 order construction, existing Stage AF pending/receipt helpers, pytest.

**Spec:** `docs/superpowers/specs/2026-11-05-stage-ag-cached-clob-copyability-design.md`

## Global Constraints

- Production remains **NO-GO / no real money / no leverage**.
- `orders_submitted=0`; only ephemeral benchmark signatures are allowed.
- Do not read `PRIVATE_KEY`, `POLYMARKET_PRIVATE_KEY`, API credentials, or
  production state.
- Keep the Stage AE/AF five-share, best-level, one-tick, one-cent rule unchanged.
- Include every observed target event in denominators; cache misses are
  outcomes, not filters.
- Do not modify frozen Stage AF source files.
- Do not restart or stop recorder PID 22579, sweeper PID 21705, or watchdog PID
  94320.
- Every cache decision must be independently recomputable from its stored
  snapshot.
- No new strategy gate may be inferred from this latency diagnostic.

## Review Focus

- A `price_change` size is a replacement aggregate size, not an increment.
- Events arriving before a snapshot are buffered per token and generation.
- A shard disconnect invalidates all of its cached books; stale deltas must not
  re-enter after reconnect.
- A cache snapshot must use the same tick and one-cent rule as Stage AE/AF.
- Network RTT is evidence for an arrival bound, never evidence of a fill.

---

### Task 1: Pure order-book cache

**Files:**
- Create: `scripts/clob_book_cache.py`
- Test: `scripts/test_clob_book_cache.py`

**Interfaces:**
- `BookCache.apply_book(payload: dict) -> bool`
- `BookCache.apply_price_change(payload: dict) -> int`
- `BookCache.invalidate_shard(shard: int, reason: str) -> None`
- `BookCache.snapshot(token: str, *, top_levels: int = 5) -> dict | None`
- `BookCache.ready_tokens(shard: int | None = None) -> list[str]`

- [x] **Step 1: Write failing tests** for full snapshot replacement, aggregate size replacement/removal, pre-snapshot buffering, shard invalidation, stale-generation rejection, and top-level ordering.
- [x] **Step 2: Run the focused test** and confirm the expected import/interface failures.
- [x] **Step 3: Implement the minimal cache** with Decimal-safe level validation, generation counters, bounded buffers, and no unbounded message retention.
- [x] **Step 4: Run the focused test**; expected PASS.
- [x] **Step 5: Review data types** against CLOB `book` and `price_change` payloads and run `git diff --check`.

### Task 2: Active-weather token universe

**Files:**
- Create: `scripts/weather_token_universe.py`
- Test: `scripts/test_weather_token_universe.py`

**Interfaces:**
- `build_active_weather_universe(events: list[dict]) -> list[dict]`
- `assign_shards(rows: list[dict], max_assets: int = 2000) -> list[list[dict]]`
- `universe_digest(rows: list[dict]) -> str`

- [x] **Step 1: Write failing tests** proving active/accepting filtering, two-token parsing, deterministic token/condition/leg output, no min-volume gate, deterministic sharding <=2,000, and stable digest.
- [x] **Step 2: Run focused tests and confirm failure.**
- [x] **Step 3: Implement the pure builder** using the existing Gamma event shape; include event, condition, token, leg, tick, end, volume, and source timestamp.
- [x] **Step 4: Run focused tests; expected PASS.**
- [x] **Step 5: Run a read-only universe smoke** and record total tokens/shards without writing into the research package.

### Task 3: Sharded CLOB market stream and REST validator

**Files:**
- Create: `scripts/clob_market_cache_stream.py`
- Test: `scripts/test_clob_market_cache_stream.py`

**Interfaces:**
- `ClobMarketCacheStream(cache, shards, ws_url, proxy, ... )`
- `await stream.start() -> dict`
- `await stream.stop() -> dict`
- `stream.health() -> dict`
- `await stream.validate_tokens(tokens, http_client) -> dict`

- [x] **Step 1: Write failing tests** for explicit `initial_dump=true` frames, 2,000-asset cap, sequential shard startup, reconnect invalidation, bounded event buffers, duplicate assets, and REST/cache comparison excluding mutated snapshots.
- [x] **Step 2: Run focused tests and confirm failure.**
- [x] **Step 3: Implement the manager** with shard generations, bounded reconnect backoff, stream counters, and no unbounded raw message logs.
- [x] **Step 4: Implement read-only batch `/books` validation** using an injected async client; compare best bid/ask/sizes and return explicit mismatch/gap reasons.
- [x] **Step 5: Run focused tests and a 2,000-token smoke; expected no errors and complete initial books.**

### Task 4: Stage AG live orchestrator

**Files:**
- Create: `scripts/target_cached_book_copyability.py`
- Test: `scripts/test_target_cached_book_copyability.py`

**Interfaces:**
- `evaluate_cached_copy(snapshot, side, target_price, size=5, max_slippage=.01) -> dict`
- `measure_local_order(...) -> dict`
- `run_probe(minutes, output_dir, ...) -> dict`

- [x] **Step 1: Write failing tests** for unchanged copyability, ephemeral signing/production-key exclusion, receipt lead arithmetic, copyable/miss accounting, cache-miss rows, and zero submission/signing counters.
- [x] **Step 2: Run focused tests and confirm failure.**
- [x] **Step 3: Implement the pure evaluator and local signing benchmark** using `exchange_v2.build_order`, `order_to_api_json`, and a process-local ephemeral `eth_account.Account`.
- [x] **Step 4: Implement the async orchestrator** using Stage AF event/receipt functions plus Task 3 stream; record every output in the spec.
- [x] **Step 5: Implement RTT sampling and signal/ambient REST validation without blocking signal decisions.**
- [x] **Step 6: Run focused unit tests and a five-minute read-only smoke; expected zero orders, complete receipts where mined, and sane cache/RTT rows.**

### Task 5: Independent Stage AG audit

**Files:**
- Create: `scripts/audit_cached_book_copyability.py`
- Test: `scripts/test_audit_cached_book_copyability.py`

**Interfaces:**
- `audit_stage_ag(artifact_dir: Path) -> dict`

- [x] **Step 1: Write failing tests** for changed snapshot, wrong copyability, missing denominator order, bad receipt link, duplicate signal, and mutated validation row.
- [x] **Step 2: Run focused tests and confirm failure.**
- [x] **Step 3: Implement a new-process audit** that recomputes the denominator from Polygon, re-applies the five-share/1c rule, verifies latency arithmetic, and checks every SHA-256 file.
- [x] **Step 4: Run focused tests and a smoke audit; expected `ok: true` only when all checks pass.**

### Task 6: Frozen run, result, and archive

**Files:**
- Create: `data/research/target_behavior_replication_2026-11-04/STAGE_AG_RESULT.md`
- Create: Stage AG artifact directories under the target package
- Modify: package `README.md`, `ARCHIVE_SUMMARY.md`, top-level `README.md`, and global manifest only after the run is final
- Test: all Stage AG tests, independent audit, full regression, `compileall`, preflight

- [x] **Step 1: Freeze protocol, source hashes, plan hashes, collector PIDs, universe hash, and output paths before the run.**
- [x] **Step 2: Start the 60-minute read-only probe; monitor memory, process health, tape freshness, shard gaps, and cache readiness.**
- [x] **Step 2b: Re-fetch the active universe after the run, record new tokens
  absent from the frozen cache, and compute the stricter mined-block-time budget
  in addition to the local-receipt budget.**
- [x] **Step 3: Run the independent audit and produce the result with explicit cache coverage, agreement, copyability, local compute, RTT bounds, and reconciled denominator.**
- [x] **Step 4: Report only observed distributions and evidence; do not add a gate or promote a strategy.**
- [x] **Step 5: Run focused and full tests, `compileall`, `git diff --check`, verdict preflight, and global manifest verification.**
- [x] **Step 6: Clean only regenerable caches and record final resource state.**

## Self-review

- Spec coverage: universe, cache correctness, signal path, signing benchmark, RTT bounds, denominator, audit, safety, and no-gate rule each map to a task.
- No step authorizes real order submission or a production key.
- The cache rule is the existing Stage AE/AF rule, not a new threshold.
- The first executable experiment after this plan is a cold-cache smoke, then a live read-only run; PnL remains a later stage.
