# Stage AJ Authoritative Target Behavior Denominator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reconstruct the complete target-order denominator for the Stage AI block range, quantify pending-subset selection bias, and archive independently audited target-action evidence.

**Architecture:** Reuse the verified `matchOrders` decoder and target-log scan. Fetch only missing public transactions, decode every target-owned order, join stored fills, reconstruct causal condition inventory, and audit the exports with a separate implementation.

**Tech Stack:** Python 3.11, pytest, Polygon public JSON-RPC, existing CTF Exchange v2 calldata decoder and target order-log decoder.

**Spec:** `docs/superpowers/specs/2026-11-06-stage-aj-authoritative-target-behavior-denominator-design.md`

## Global Constraints

- No order, cancel, merge, conversion, redeem, leverage, or live-account signing.
- No entry filter or strategy promotion.
- Keep fill-row and unique-order coverage separate.
- Exclude unmined target attempts from the filled-order denominator.
- Keep Stage AI invalid for strategy/PnL.
- Production remains **NO-GO**.

## Review Focus

- A missing transaction must never be silently skipped.
- A decoded amount mismatch must fail closed.
- Pending observation must not redefine the authoritative denominator.
- Pair lock must remain clearly labeled gross realized-fill accounting.
- The independent auditor must reproduce the condition and pair counts.

## Task 1: Fix the Stage AI audit precheck boundary

**Files:**
- Modify: `scripts/audit_cached_paper_copy.py`
- Modify: `scripts/test_audit_cached_paper_copy.py`

- [x] Add a failing test for `cache_not_ready_at_detection` with no snapshot.
- [x] Accept a missing snapshot only for a non-attempt cache-not-ready precheck.
- [x] Re-run the original artifact audit without rewriting its evidence.
- [x] Keep the Stage AI artifact invalid because coverage remains 48.60%.

## Task 2: Authoritative order decoding

**Files:**
- Create: `scripts/target_behavior_denominator.py`
- Create: `scripts/test_target_behavior_denominator.py`

- [x] Test target-only order extraction from decoded `matchOrders` calls.
- [x] Reconcile partial fill amounts and order age.
- [x] Fail closed on amount mismatch.
- [x] Aggregate unique orders while preserving mixed observation state.

## Task 3: Condition behavior and selection bias

**Files:**
- Modify: `scripts/target_behavior_denominator.py`
- Modify: `scripts/test_target_behavior_denominator.py`

- [x] Test pair accounting where a missed leg hides full pair completion.
- [x] Test role/leg coverage tables.
- [x] Export categorical and numeric selection-bias diagnostics.
- [x] Preserve causal `(block, tx_index, log_index)` ordering.

## Task 4: Fetch and audit the fixed source

**Files:**
- Modify: `scripts/target_behavior_denominator.py`
- Create: `scripts/audit_target_behavior_denominator.py`
- Create: `scripts/test_audit_target_behavior_denominator.py`

- [x] Fetch 374 missing target transactions with bounded public RPC batches.
- [x] Resolve 612 block timestamps.
- [x] Decode 819 fill rows and 11 extra unmined attempts.
- [x] Run 17 producer checks and 28 independent auditor checks.
- [x] Archive `STAGE_AJ_RESULT.md` and the full artifact.

## Task 5: Verification

- [x] Focused Stage AJ tests pass.
- [x] Stage AI audit regression passes.
- [x] Run full repository regression: **3066 passed, 5 skipped**.
- [x] Run `compileall` and `git diff --check`.
- [x] Generate and verify the 16-file artifact `SHA256SUMS`.
- [ ] Keep production **NO-GO**.
