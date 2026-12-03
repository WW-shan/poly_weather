# Stage AI Robust Live-Parity Paper Copy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce an auditable target-copy paper artifact whose RTT, pending-hash, cache, and settlement evidence are complete enough to support or reject the fixed five-share FOK copy rule.

**Architecture:** Keep Stage AH execution arithmetic. Add a recoverable RTT sampler, stale-sample fail-closed planning, a retryable pending-hash state machine, and concurrent drpc/publicnode observation with event deduplication. Extend the independent auditor to verify these new evidence boundaries.

**Tech Stack:** Python 3.11, asyncio, websockets, httpx, pytest, Polygon pending WebSockets, CLOB market cache, provenance-verified settlement cache.

**Spec:** `docs/superpowers/specs/2026-11-06-stage-ai-robust-live-parity-paper-copy-design.md`

## Global Constraints

- No real order, cancel, merge, redeem, conversion, leverage, or live-account signature.
- Exactly five shares, FOK, detection-fixed best ask plus one tick, maximum adverse move one cent.
- No role, price, size, city, event, spread, or outcome entry filter.
- Unresolved fills remain in PnL denominators and bounds.
- Production remains **NO-GO**.
- Source and collector boundaries must be stable across a formal run.

## Review Focus

- A stale RTT sample must never reach a planned or filled attempt.
- A reconnect must not silently discard or double-count pending hashes.
- Two providers must not create duplicate target events or duplicate paper fills.
- Provider acknowledgements may arrive after valid notifications.
- Provider statistics must sum exactly to aggregate statistics.

## Task 1: Recoverable RTT sampling

**Files:**
- Create: `scripts/rtt_sampler.py`
- Test: `scripts/test_rtt_sampler.py`
- Modify: `scripts/target_cached_paper_copy.py`

- [x] Write failing tests for client recreation after failure and elapsed RTT.
- [x] Implement `RttSampler` with client rotation and recovery counters.
- [x] Integrate the sampler and persist rotation/recovery evidence.
- [x] Run focused tests; expected PASS.

## Task 2: Stale RTT fail-closed planning

**Files:**
- Modify: `scripts/paper_copy_execution.py`
- Modify: `scripts/audit_cached_paper_copy.py`
- Test: `scripts/test_paper_copy_execution.py`
- Test: `scripts/test_audit_cached_paper_copy.py`

- [x] Write failing tests for a stale planned order and audit rejection.
- [x] Add `max_rtt_age_seconds=15` and `stale_rtt_sample` status.
- [x] Recompute sample age from `local_ready_ts` in the auditor.
- [x] Run focused tests; expected PASS.

## Task 3: Pending-hash retry and accounting

**Files:**
- Create: `scripts/pending_hash_state.py`
- Test: `scripts/test_pending_hash_state.py`
- Modify: `scripts/target_cached_paper_copy.py`
- Modify: `scripts/audit_cached_paper_copy.py`

- [x] Write failing tests for retry, disconnect requeue, exhaustion, duplicate frames, inflight limits, and finalization.
- [x] Implement bounded three-attempt state with reconnect resubmission.
- [x] Persist resolved, failed, unresolved, duplicate, and fully-accounted totals.
- [x] Audit aggregate accounting identities.
- [x] Run focused tests; expected PASS.

## Task 4: Concurrent provider union

**Files:**
- Modify: `scripts/target_cached_paper_copy.py`
- Modify: `scripts/audit_cached_paper_copy.py`
- Test: `scripts/test_target_cached_paper_copy.py`
- Test: `scripts/test_audit_cached_paper_copy.py`

- [x] Write failing tests for URL normalization and aggregate hash statistics.
- [x] Run drpc and publicnode loops concurrently with independent request IDs and retry state.
- [x] Deduplicate target events by `(tx, order_hash, role)`.
- [x] Accept hash/full-transaction notifications before subscription acknowledgement and ignore no-op frames.
- [x] Audit per-provider statistics against aggregate statistics.
- [x] Run focused tests; expected PASS.

## Task 5: Smoke and independent audit

- [x] Run a five-minute dual-provider smoke with the fixed rule.
- [x] Require zero stale-RTT fills, closed hash accounting, clean cache, and collector stability.
- [x] Run settlement and independent audit against the smoke.
- [ ] Re-run one final smoke after the Stage AI source/protocol hash update.

## Task 6: Formal run and archive

- [ ] Run at least four hours or 1,000 reconciled events.
- [ ] Re-mine the target denominator over the exact block range.
- [ ] Run settlement and independent audit; require `ok=true`.
- [ ] Run focused and full regression, compileall, diff check, and verdict preflight.
- [ ] Archive `STAGE_AI_RESULT.md` with supported and unsupported claims.
- [ ] Keep production **NO-GO** unless a separate promotion protocol is satisfied.
