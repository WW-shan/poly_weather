# Stage AH Live-Parity Cached Paper Copy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure whether the Stage AG target-order signal produces executable five-share FOK paper fills at plausible order-arrival time, then account for exact Weather fees and verified settlement PnL without adding entry filters.

**Architecture:** A pure Decimal-based paper engine computes multi-level FOK fills, Weather taker fees, timing plans, and deterministic shadow-depth consumption. A new read-only orchestrator reuses the Stage AG cache/WebSocket/receipt primitives but records arrival-time paper attempts instead of only detection-time copyability. A separate audit replays every stored fill and reconciles the mined target-order denominator.

**Tech Stack:** Python 3.11, asyncio, websockets, httpx, Decimal, pytest.

**Spec:** `docs/superpowers/specs/2026-11-05-stage-ah-live-parity-paper-copy-design.md`

## Global Constraints

- Production remains **NO-GO / no real money / no leverage**.
- `orders_submitted = 0`; `live_account_orders_signed = 0`.
- Only an in-memory ephemeral benchmark key may sign.
- No role, price, size, spread, city, event, or coverage entry filter.
- Fixed size: **5 shares**; FOK; **detection-time** best ask plus one tick, fixed before signing and never recomputed at arrival; maximum adverse move **$0.01**.
- Formal pending source: drpc hash subscription with same-WebSocket full-transaction resolution; 20-second client keepalive. Record hash-seen and resolution latency.
- Weather taker fee: `shares * 0.05 * price * (1 - price)`, five-decimal rounding.
- All observed target orders remain in the denominator.
- Do not modify the frozen Stage AG source/protocol/artifact hashes.
- Do not stop or restart the supervised recorder, sweeper, or watchdog. Record
  their PIDs and actual liveness at start and end; any death or replacement
  invalidates the formal run.
- No task commits: the worktree already contains extensive pre-existing changes; record evidence in the SDD ledger.

## Review Focus

- Multi-level sweep: five shares may fill across multiple ask levels below the limit.
- FOK completeness: any visible-depth shortfall yields zero fill, not a partial fill.
- Future leakage: arrival snapshots and RTT samples must be causal at decision time.
- Shared depth: multiple paper orders must not consume the same displayed shares.
- Fees: weather fee must use each fill price, not a flat cent-per-share approximation.

---

### Task 1: Pure FOK and fee engine

**Files:**
- Create: `scripts/paper_copy_execution.py`
- Create: `scripts/test_paper_copy_execution.py`

**Interfaces:**
- Consumes: Stage AG snapshot shape (`ready`, `asks`, `best_ask`, `tick_size`).
- Produces: `sweep_fok_buy(snapshot, *, target_price, size=5.0, max_slippage=.01, limit_price=None) -> dict`; Stage AH always passes the detection-fixed limit.
- Produces: `weather_taker_fee(price, shares) -> float`.
- Produces: `sweep_fee(levels) -> float`.

- [x] **Step 1: Write failing tests** covering:
  - best level has two shares and next level has three; full five-share fill succeeds;
  - limit excludes a deeper level and fails with zero fill;
  - a five-share result has exact level allocations and VWAP;
  - limit minus target price above one cent fails;
  - not-ready/malformed snapshots fail with explicit reasons;
  - 8 shares at 0.29 has fee 0.08236;
  - 5 shares at 0.50 has fee 0.0625;
  - multi-level fee sums per-level rounded fees.

- [x] **Step 2: Run focused tests and confirm RED**

Run: `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider scripts/test_paper_copy_execution.py`

Expected: collection/import failure because the module does not exist.

- [x] **Step 3: Implement the minimal Decimal-based engine.**

Return fields: `fill`, `reason`, `level_allocations`, `visible_shares`,
`notional`, `fee`, `vwap`, `limit`, `slippage_vs_target`, `tick`.

- [x] **Step 4: Run focused tests and confirm GREEN.**

- [x] **Step 5: Run Stage AG focused tests to ensure no regression.**

Run: `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q -p no:cacheprovider scripts/test_clob_book_cache.py scripts/test_target_cached_book_copyability.py scripts/test_paper_copy_execution.py`

### Task 2: Timing plan and shadow-depth ledger

**Files:**
- Modify: `scripts/paper_copy_execution.py`
- Modify: `scripts/test_paper_copy_execution.py`

**Interfaces:**
- Consumes: `local_ready_ts: float`, `rtt_seconds: float`, snapshots.
- Produces: `paper_arrival_ts(local_ready_ts, rtt_seconds) -> float`.
- Produces: `PaperShadowLedger` with `available_levels(token, snapshot) -> list[dict]` and `record_fill(token, allocations) -> None`.

- [x] **Step 1: Write failing tests** for:
  - arrival time equals local ready plus half RTT;
  - zero/negative/non-finite RTT fails closed;
  - two paper fills at the same token/price consume shared displayed depth;
  - a later snapshot cannot reuse already consumed shares;
  - different tokens have independent depth ledgers.

- [x] **Step 2: Run focused tests and confirm RED.**

- [x] **Step 3: Implement the minimal timing helper and deterministic ledger.**

The ledger stores cumulative filled shares by `(token, normalized price)`. It
subtracts those shares from every visible level at the same price and clamps at
zero. It never mutates the source snapshot.

- [x] **Step 4: Run focused tests and confirm GREEN.**

### Task 3: Signal-plan and attempt reducer

**Files:**
- Modify: `scripts/paper_copy_execution.py`
- Modify: `scripts/test_paper_copy_execution.py`

**Interfaces:**
- Consumes: target event with `token`, `side`, `target_price`, `detected_ts`, `order_hash`, `role`, `leg`.
- Produces: `build_paper_plan(event, *, local_ready_ts, rtt_sample, size=5.0) -> dict`.
- Produces: `evaluate_paper_attempt(plan, arrival_snapshot, shadow_ledger) -> dict`.

- [x] **Step 1: Write failing tests** for:
  - primary arrival equals `local_ready_ts + rtt/2`;
  - a SELL signal is recorded as `unsupported_sell_inventory` and not filled;
  - a fresh ready snapshot fills the planned five shares;
  - a cache generation change is recorded as `cache_generation_changed` and no fill;
  - an arrival snapshot with a missing `last_received_ts` is not accepted as evidenced;
  - scheduler lag is recorded and never reduces the delay below the deadline.

- [x] **Step 2: Run focused tests and confirm RED.**

- [x] **Step 3: Implement the plan/attempt reducer.**

The attempt stores detection cache identity, arrival cache identity, planned and
actual timestamps, scheduler lag, reason, fill allocations, fee, and VWAP.

- [x] **Step 4: Run focused tests and confirm GREEN.**

### Task 4: Read-only live paper probe

**Files:**
- Create: `scripts/target_cached_paper_copy.py`
- Create: `scripts/test_target_cached_paper_copy.py`
- Create: `data/research/target_behavior_replication_2026-11-04/STAGE_AH_LIVE_PARITY_PAPER_COPY_PROTOCOL.md`

**Interfaces:**
- Consumes: Stage AG universe/cache stream/pending WS/receipt helpers and Task 1–3.
- Produces: `run_paper_probe(...) -> dict`.
- Outputs from the spec.

- [x] **Step 1: Write failing reducer tests** for causal RTT selection, signal deduplication, reconciled-only summary, and zero-submission invariants.
- [x] **Step 2: Run focused tests and confirm RED.**
- [x] **Step 3: Implement the orchestrator and protocol.**
  - Prewarm the full active weather universe.
  - Subscribe to the full pending-transaction WebSocket.
  - At detection, snapshot the cache, measure the ephemeral FOK construction latency, and select the latest causal RTT sample.
  - Schedule the primary paper attempt with `asyncio.sleep`.
  - At arrival, read the cache, evaluate with the shadow ledger, and append the attempt.
  - Resolve every signal against its receipt and target `OrderFilled` log.
  - Re-fetch the mined target-order denominator at shutdown.
- [x] **Step 4: Run focused tests and confirm GREEN.**
- [x] **Step 5: Run `verdict_preflight.py` and confirm READY before smoke.**

### Task 5: Settlement/PnL join and independent audit

**Files:**
- Create: `scripts/target_paper_copy_settlement.py`
- Create: `scripts/test_target_paper_copy_settlement.py`
- Create: `scripts/audit_cached_paper_copy.py`
- Create: `scripts/test_audit_cached_paper_copy.py`

**Interfaces:**
- `evaluate_paper_pnl(fills, outcomes) -> dict`
- `settle_paper_copy(artifact_dir, settled_cache, output) -> dict`
- `audit_stage_ah(artifact_dir) -> dict`

- [x] **Step 1: Write failing PnL tests** for winning/losing/resolved/unresolved fills, exact fees, event-level aggregation, and outcome-free entry selection.
- [x] **Step 2: Run and confirm RED; implement; run and confirm GREEN.**
- [x] **Step 3: Write failing audit tests** for changed arrival snapshot, fake fill, wrong fee, shared-depth reuse, future timestamp, missing denominator, changed source hash, and nonzero submission.
- [x] **Step 4: Run and confirm RED; implement; run and confirm GREEN.**
- [x] **Step 5: Run the audit against the smoke artifact and require `ok: true`.**

### Task 6: Five-minute smoke

**Files:**
- Create: smoke artifact under `stage_ah_smoke_*`.

- [x] **Step 1: Run five minutes, max 50 signals, with the same rule.**
- [x] **Step 2: Verify cache readiness, arrival attempts, zero live signatures/submissions, receipt reconciliation, and mined denominator.**
- [x] **Step 3: Run independent audit.**
- [x] **Step 4: If audit fails, fix only the audited defect and repeat with a new artifact directory; never reinterpret a failed smoke.**

### Task 7: Formal run and closeout

**Files:**
- Create: formal Stage AH artifact.
- Create: `STAGE_AH_RESULT.md`.
- Modify: package `README.md`, `ARCHIVE_SUMMARY.md`, top-level `README.md` after final audit.
- Modify global/target manifests only after the run and docs are final.

- [ ] **Step 1: Run the formal read-only probe for at least 4 hours or 1,000 events, whichever comes first.**
- [ ] **Step 2: Stop only on the declared clock/event limit, safety failure, or irrevocable protocol violation; do not add discretionary filters mid-run.**
- [ ] **Step 3: Re-fetch the mined target denominator, run settlement refresh, and produce resolved/unresolved PnL separately.**
- [ ] **Step 4: Run the independent audit and require `ok: true`.**
- [ ] **Step 5: Run Stage AH focused tests and full regression; run `compileall`, `git diff --check`, and `verdict_preflight.py`.**
- [ ] **Step 6: Archive the result with explicit supported/not-supported claims and retain all unresolved fills.**
- [ ] **Step 7: Clean only regenerable caches and verify collector PIDs and tape freshness.**
