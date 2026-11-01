# Probability-Side Event Pair Backtest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Test a causal event-level strategy that selects a market-implied contiguous range, takes the cheaper probability side as the first leg, and completes pairs only when the executable pair cost is below one.

**Architecture:** Reuse the existing event-range book/print/quote/settlement primitives. Add one optional first-side restriction to the simulator so the new policy can be expressed without duplicating inventory accounting. Add a standalone runner that freezes the protocol, loads 2026-10-26..30 events from causal universe snapshots, and writes a machine-readable result plus an audited markdown report.

**Tech Stack:** Python 3.11, existing `book_tape`, `fill_model`, and `event_range_pair_pilot` modules; pytest; JSON/Markdown archives.

**Spec:** `data/research/target_logic_2026-11-01/analysis/NEW_TARGET_STATE_MACHINE.md` (to be supplied by the parallel research line) and the frozen protocol produced in Task 2.

## Global Constraints

- Research only; production decision remains **NO-GO**.
- No conversion modeling; never infer index sets.
- No SELL, no leverage, no post-outcome feature.
- Decision time: exactly 30 hours before event end.
- Book age <= 3,600 seconds; ladder coverage >= 70%; contiguous 5-bucket window selected by sum of YES mids.
- First side: YES when decision-time YES mid <= 0.50, otherwise NO.
- Entry window: 24-48 hours before event end.
- First leg size: 5 shares; event open-cost cap $20; date open-cost cap $500.
- Opposite leg only if pair cost <= 0.99; merge immediately.
- Unresolved positions must be reported with all-win and all-loss bounds.
- Fee stress: 0.5c and 1c per share per leg. Fill stress: 50% of print size.

## Review Focus

- A future book or print must never enter the decision-time range selection.
- The first-side restriction must not accidentally permit the opposite side before the first leg.
- Unresolved inventory must never be silently treated as zero P&L.
- Date-cap scaling must depend only on exposure, not outcomes.
- Event bootstrap must resample city-date events, not fills or conditions.

---

### Task 1: Add optional first-side restriction to the event simulator

**Files:**
- Modify: `scripts/event_range_pair_pilot.py`
- Test: `scripts/test_event_range_pair_pilot.py`

**Interfaces:**
- Consumes: existing `simulate_event(...)` signature.
- Produces: optional keyword-only `allowed_first_sides: dict[str, str] | None = None`; when supplied, a condition's first fill must be on the mapped side, while the opposite side remains eligible only after the first fill.

- [x] **Step 1: Write the failing test** asserting that a YES print before a NO-only allowed first fill is ignored, then a NO print fills, then a YES print can complete the pair.
- [x] **Step 2: Run the test and verify it fails for the missing parameter.**
- [x] **Step 3: Add the optional parameter and the minimal first-side check.**
- [x] **Step 4: Run the targeted test and the full event-range test file.**
- [x] **Step 5: Commit.**

### Task 2: Freeze the probability-side protocol and runner

**Files:**
- Create: `data/research/probability_side_pair_2026-10-26_30/PREREG.json`
- Create: `scripts/probability_side_pair_backtest.py`
- Test: `scripts/test_probability_side_pair_backtest.py`

**Interfaces:**
- Consumes: `holdout_pair_validation.catalog_from_universe_hist`, `event_range_pair_pilot.select_range`, `event_range_pair_pilot.simulate_event`.
- Produces: a CLI that reads the frozen protocol, writes `result.json` and `RESULT.md`, and returns the primary aggregate plus controls.

- [x] **Step 1: Write tests for the 0.50 side threshold, the pair-cost gate, unresolved bounds, and event bootstrap.**
- [x] **Step 2: Run tests and verify they fail before the runner exists.**
- [x] **Step 3: Implement the runner with the frozen rule and no parameter sweep.**
- [x] **Step 4: Run the unit tests.**
- [x] **Step 5: Commit.**

### Task 3: Run and audit the new temporal sample

**Files:**
- Create: `data/research/probability_side_pair_2026-10-26_30/result.json`
- Create: `data/research/probability_side_pair_2026-10-26_30/RESULT.md`
- Create: `data/research/probability_side_pair_2026-10-26_30/SHA256SUMS.txt`

**Interfaces:**
- Consumes: the frozen protocol and `data/tape/{books,gt,trades}.jsonl`, `data/tape/universe_hist.jsonl`, `data/settled_cache.json`.
- Produces: base, fee-stress, fill-stress, unresolved-bound, date-split, concentration, and event-bootstrap results.

- [x] **Step 1: Record input hashes and run the frozen backtest.**
- [x] **Step 2: Verify the runner refuses to run if the protocol hash changes.**
- [x] **Step 3: Independently recompute unresolved bounds and top-event concentration from the result JSON.**
- [x] **Step 4: Write `RESULT.md` with the verdict and all failure conditions.**
- [x] **Step 5: Commit.**

### Task 4: Archive and integrate

**Files:**
- Modify: `data/research/target_logic_2026-11-01/FINAL_REPORT.md`
- Modify: `data/research/target_logic_2026-11-01/archive/HOLDOUT_ARCHIVE_ADDENDUM.md`
- Modify: `data/research/target_logic_2026-11-01/archive/HOLDOUT_ARCHIVE_MANIFEST.tsv`

**Interfaces:**
- Consumes: Task 3 result and hashes.
- Produces: one incremental archive entry; prior evidence untouched.

- [x] **Step 1: Add the result and its limitations to the final report.**
- [x] **Step 2: Rebuild and verify the manifest hashes.**
- [x] **Step 3: Run targeted tests, `python3 -m compileall`, and `git diff --check`.**
- [x] **Step 4: Commit without pushing.**


## Execution Note

The plan was executed through v3. v1 exposed a post-merge state-machine bug and
is preserved as invalid evidence. v2 corrected cycle reset and required a new
first leg after every full merge. v3 added a causal `pyes_ledger` fair-value
veto. All versions were INCONCLUSIVE; v2/v3 fail fee, unresolved-loss,
concentration, and/or date-stability gates. The 2026-10-31 confirmation sample
is data-blocked at 34.6% selected settlement coverage. No candidate is promoted.

Artifacts:

- `data/research/probability_side_pair_2026-10-26_30/README.md`
- `data/research/probability_side_pair_2026-10-26_30/SUMMARY.json`
- `data/research/probability_side_pair_2026-10-26_30/ARCHIVE_MANIFEST.tsv`
- `data/research/target_logic_2026-11-01/analysis/PROBABILITY_SIDE_PAIR_RESEARCH.md`


Markout/rebate/all-YES addendum:

- first-leg +10m markout is positive but only 0.13-0.16c/share;
- v2/v3 remain unresolved-loss-negative even after a 30bp maker rebate;
- the all-YES control is the strongest simple result (+$28.74) but fails 0.5c
  fees, the event-bootstrap interval, and the top-5 concentration gate;
- 2026-10-31 remains data-blocked at 34.6% selected settlement coverage.

The next phase is conversion-aware inventory research, not another tuning pass
on this sample.
