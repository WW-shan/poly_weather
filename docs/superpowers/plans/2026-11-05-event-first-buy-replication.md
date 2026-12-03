# Event-First Target BUY Replication Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:executing-plans. Execute inline. No commit steps because the user's active constraints forbid committing.

**Goal:** Test whether the target's first BUY in a weather event is the actionable information signal, while later orders are inventory-management noise.

**Architecture:** Add one focused research module that collects the earliest target BUY per event from frozen activity, builds a fixed 5-share same-side taker request, evaluates it through the existing `target_fill_copy_backtest.simulate_event` select-only engine, and reports historical/forward scenarios plus fee stress. Add an independent audit that recomputes fills, sums, VWAP, timestamps, request coverage, settlement coverage, and effective outcomes from raw inputs.

**Tech Stack:** Python 3.11, JSONL, existing `target_fill_copy_backtest`, `target_taker_order_copy_oos`, `target_taker_settlement_refresh`, `pytest`.

**Spec:** `data/research/target_behavior_replication_2026-11-04/stage_w_event_first_buy_2026-10-27_11-05/PREREG.md`

## Global Constraints

- Production remains `NO-GO`; no orders, private keys, leverage, paper/live launch, daemon restart, kill, purge, commit, push, reset, or revert.
- Primary trigger: earliest target BUY per weather event across frozen history, then filter by exact signal timestamp window.
- Primary size: fixed `5.0` shares. Actual target size is a descriptive control only.
- Execution: 30-second delay, first causal book at/after exec, max wait 300s, max book age 300s, ask + one tick, 1c maximum adverse slippage, displayed depth shared, select-only.
- No role, price, concentration, freshness, or outcome-availability filter.
- Existing gates only: settlement coverage >=95%, request coverage >=50%, fills >=100.
- Fees: primary 0; stress 0.005 and 0.010 per share.
- Every code change is TDD: write the failing test, run it, implement minimally, rerun focused then full suite.

## Review Focus

- Duplicate activity rows must not create duplicate event signals or change the first timestamp.
- The first event BUY must be selected from all history, not merely the first row inside the report window.
- Same-side execution must use the correct YES/NO ask and depth, never the complement quote.
- Multiple event requests sharing one book snapshot may not reuse displayed depth twice.
- Verified outcomes only; unresolved conditions count against settlement coverage and are never silently dropped.

---

### Task 1: Event-first signal collection and request construction

**Files:**
- Create: `scripts/target_event_first_buy_copy_oos.py`
- Test: `scripts/test_target_event_first_buy_copy_oos.py`

**Interfaces:**
- Consumes: `target_first_buy_copy_oos.collect_target_buys`, `load_markets`, and `tfc.simulate_event`.
- Produces:
  - `collect_event_first_buys(activity_paths, *, start_ts, end_ts, history_start_date) -> list[dict]`
  - `build_requests(signals, markets_by_event, *, delay_seconds=30.0, fixed_size=5.0) -> list[dict]`

- [ ] Write tests proving one earliest signal per event, exact timestamp filtering, history-before-window selection, dedupe, same-side request fields, and fixed size.
- [ ] Run `pytest scripts/test_target_event_first_buy_copy_oos.py -q`; expected RED because the module does not exist.
- [ ] Implement the two interfaces using existing activity collection and metadata helpers.
- [ ] Re-run the focused test; expected GREEN.

### Task 2: Select-only evaluation and frozen gates

**Files:**
- Modify: `scripts/target_event_first_buy_copy_oos.py`
- Test: `scripts/test_target_event_first_buy_copy_oos.py`

**Interfaces:**
- Produces:
  - `evaluate(signals, *, markets_by_event, outcomes, fixed_size, delay_seconds, extra_ticks, max_slippage, max_book_wait, max_book_age, fee_per_share) -> tuple[summary, events]`
  - `verdict(summary) -> str`

- [ ] Add a failing test proving same-side fill price, displayed depth sharing, 1c slippage rejection, zero MERGE/CONVERSION, correct event aggregation, and existing gate decisions.
- [ ] Run the focused test; expected RED because evaluation is absent.
- [ ] Implement with `target_fill_copy_backtest.simulate_event` and its existing aggregate semantics.
- [ ] Re-run focused tests; expected GREEN.

### Task 3: Scenario runner and independent audit

**Files:**
- Modify: `scripts/target_event_first_buy_copy_oos.py`
- Create: `scripts/audit_target_event_first_buy.py`
- Tests: `scripts/test_target_event_first_buy_copy_oos.py`, `scripts/test_audit_target_event_first_buy.py`

**Interfaces:**
- Runner writes `result.json` and `selected_signals.jsonl`.
- Audit consumes raw signals/lifecycle/outcomes and returns `ok=true` only when recomputed fills, shares, cost, net, request coverage, settlement coverage, gate results, and effective outcome hashes match.

- [ ] Add failing tests for historical and forward scenario construction, fee stress, effective outcome hash, and audit mismatch detection.
- [ ] Run focused tests; expected RED.
- [ ] Implement the runner and audit minimally.
- [ ] Re-run focused tests; expected GREEN.

### Task 4: Pre-register, run, and inspect

**Files:**
- Create: `data/research/target_behavior_replication_2026-11-04/stage_w_event_first_buy_2026-10-27_11-05/PREREG.json`
- Create: `.../PREREG.md`
- Create: `.../historical/result.json`
- Create: `.../forward/result.json`

- [ ] Freeze input hashes, windows, primary rule, control rule, gates, and decision rule before any PnL output exists.
- [ ] Run historical `2026-10-27..2026-11-03` and forward through fixed end `2026-11-05T02:20:00Z`.
- [ ] Require independent audit `ok=true` before interpreting either sample.
- [ ] If historical fails a data gate, publish `DATA_BLOCKED`; if settled and non-positive, publish `REJECTED`; never tune the primary after reading results.

### Task 5: Package and regression

**Files:**
- Create package `README.md`, `SUMMARY.json`, `SHA256SUMS`.
- Update the relevant Stage result markdown and research manifest after the package is complete.

- [ ] Run focused tests and full suite with `PYTHONDONTWRITEBYTECODE=1`.
- [ ] Verify all raw-input hashes, selected-signal hashes, audit hashes, fill sums, and effective-outcome hashes.
- [ ] Check the three expected processes (`watchdog`, `recorder`, `sweeper`) remain alive and production remains `NO-GO`.
- [ ] Rebuild and verify the research manifests.
