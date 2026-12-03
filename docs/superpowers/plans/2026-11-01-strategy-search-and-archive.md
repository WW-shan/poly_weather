# Strategy Search and Research Archive Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preserve the complete research trail, explain the target wallet's inventory objective rather than calendar-window P&L, and run one frozen, causal, executable strategy experiment without reusing the failed static-band search.

**Architecture:** First create an additive archive snapshot covering all current research files and the two recent failed research lines. Then finish the five-bucket conversion-window diagnostic as negative evidence. Synthesize the target's objective function and external literature into one new hypothesis: point-in-time weather-model dislocation against immediately executable ask/depth, with one entry per condition and settlement-only exits. Freeze the protocol before P&L, implement it with tests, run a disjoint holdout, and archive the result even when zero trades or negative P&L.

**Tech Stack:** Python 3.11, JSONL/JSON, existing `pmlib`, `book_tape`, `fill_model`, causal `pyes_ledger`, pytest, SHA-256 manifests, Markdown research reports.

**Spec:** `data/research/target_logic_2026-11-01/FINAL_REPORT.md`, `analysis/TARGET_POLICY.md`, `data/research/conversion_inventory_2026-11-01/DECISION.md`, and `data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_DEEP_CAUSE_20261030.md`.

## Global Constraints

- Research only. Production remains **NO-GO**; no real order, leverage, gate reduction, v4 parameter/state/PID change, or push.
- Do not define a strategy by calendar windows, static price bands, or ex-post winnings.
- Use only information available at the decision timestamp. No future book, print, settlement, conversion index set, or winner.
- Visible ask plus displayed depth is the first execution model; no print-through or synthetic maker fill in the new primary experiment.
- One condition may have at most one open entry in the primary run.
- Report fees, one-tick slippage, 50% depth, event-level bootstrap, all three concentration shares, unresolved/data-blocked counts, and date stability.
- Preserve old evidence and manifests. New archive material is additive.
- A zero-trade result means **no executable edge**, not permission to tune thresholds until trades appear.

## Review Focus

- A probability snapshot or book is joined after the decision timestamp.
- A taker fill exceeds displayed ask depth or ignores one-tick slippage.
- Settlement outcome is used before the position is opened.
- Unresolved positions are silently valued at zero.
- A positive result is driven by one city-date event, one date, or one side.
- A conversion-window or complete-basket edge is counted before fees and executable depth.

---

### Task 1: Build the additive full-research archive snapshot

**Files:**
- Create: `scripts/research_archive_manifest.py`
- Create: `scripts/test_research_archive_manifest.py`
- Create: `data/research/strategy_search_2026-11-01/README.md`
- Create: `data/research/strategy_search_2026-11-01/ARCHIVE_SNAPSHOT.md`
- Create: `data/research/strategy_search_2026-11-01/ARCHIVE_MANIFEST.tsv`

**Interfaces:**
- Produces: `build_manifest(root: Path, previous: Path | None = None) -> list[dict]` containing path, bytes, mtime, sha256, and whether the hash was reused.
- Produces CLI flags `--root`, `--previous`, `--output`, `--include-large`.

- [ ] Write a failing test proving unchanged prior hashes are reused, changed files are rehashed, duplicate paths are absent, and output paths are relative and sorted.
- [ ] Run the focused test and verify failure.
- [ ] Implement deterministic manifest generation with SHA-256 chunking and explicit large-file exclusion.
- [ ] Run focused tests.
- [ ] Generate the new manifest from the prior final manifest and write the snapshot summary with counts, exclusions, and evidence boundaries.
- [ ] Commit without pushing.

### Task 2: Close the conversion-window diagnostic

**Files:**
- Create: `scripts/conversion_window_scan.py`
- Modify: `scripts/test_conversion_window_scan.py`
- Create: `data/research/strategy_search_2026-11-01/conversion_window_scan.json`
- Create: `data/research/strategy_search_2026-11-01/CONVERSION_WINDOW_DECISION.md`

**Interfaces:**
- Produces: `window_edges(books, window, fee_per_leg) -> dict | None` with `taker_edge`, `maker_edge`, `taker_depth`, `maker_depth`.
- Produces: `dedupe_candidates(rows, max_size) -> list[dict]`, retaining the best executable edge per event/hour/window.
- CLI scans frozen event snapshot rows and writes counts at edge thresholds 0, 0.5c, and 1c, plus depth and event counts.

- [x] Run the existing failing tests and read the failure.
- [x] Implement the two minimal functions.
- [x] Run focused tests and verify pass.
- [x] Add a no-future/complete-window-depth regression test.
- [x] Implement the scanner against the frozen local tape, with fee and depth accounting.
- [x] Run the scan once; record zero-trade or negative/positive counts without changing thresholds.
- [x] Write the decision; reject if fee/depth-executable opportunities are zero or economically negligible.
- [ ] Commit without pushing.

### Task 3: Write the target objective and literature synthesis

**Files:**
- Create: `data/research/strategy_search_2026-11-01/TARGET_OBJECTIVE.md`
- Create: `data/research/strategy_search_2026-11-01/LITERATURE_SYNTHESIS.md`
- Create: `data/research/strategy_search_2026-11-01/FAILED_EXPERIMENTS.md`

**Interfaces:**
- Consumes: target lifecycle, pair/merge/conversion, execution-gap, forward-failure, and local literature artifacts.
- Produces: one explicit objective-function model separating pair lock, residual expectation, inventory penalty, capital velocity, and execution cost.

- [x] State observed facts, causal unknowns, and why the old positive backtests failed.
- [x] Express the target policy as `maximize expected pair lock + residual terminal value - fees - inventory_risk - capital_lock_cost`, with state constraints.
- [x] Summarize external source constraints and what they forbid claiming.
- [x] Enumerate every rejected strategy family and the exact rejection evidence.
- [ ] Commit without pushing.

### Task 4: Freeze the new model-dislocation strategy

**Files:**
- Create: `data/research/strategy_search_2026-11-01/MODEL_DISLOCATION_PREREG.json`
- Create: `data/research/strategy_search_2026-11-01/MODEL_DISLOCATION_DESIGN.md`

**Interfaces:**
- Signal: latest point-in-time `p_yes` no older than 900 seconds; current numeric book no older than 300 seconds.
- Entry rule: for each condition, choose at most one side with model edge after a 5c reservation and one-tick slippage; require at least 5 displayed shares at ask.
- Exit rule: hold to strict settlement; no SELL, conversion, merge, averaging down, or second entry.
- Sample: primary holdout 2026-10-22..25; secondary confirmation 2026-10-26..30, reported separately.
- Caps: 5 shares per condition, 20 shares per city-date event, 100 shares portfolio; no leverage.
- Stress: 0.5c/1c per share entry fee, one tick, 50% depth, 15-minute signal delay, and independent event bootstrap.
- Gates: at least 30 events and 100 fills, positive event-CI lower bound, 0.5c fee positive, 50% depth positive, all-unresolved-loss positive, top-5 share below 50%, at least 60% dates positive, and both sides not dependent on one event.

- [x] Write the protocol with exact thresholds and hash sidecar before running P&L.
- [x] Verify no target-window or future-settlement field is used.
- [x] Verify sample dates and input paths are fixed.
- [x] Commit the frozen protocol without running the backtest P&L.

### Task 5: Implement and test the causal taker replay

**Files:**
- Create: `scripts/model_dislocation_taker.py`
- Create: `scripts/test_model_dislocation_taker.py`
- Create: `data/research/strategy_search_2026-11-01/MODEL_DISLOCATION_RESULT.json`
- Create: `data/research/strategy_search_2026-11-01/MODEL_DISLOCATION_RESULTS.md`

**Interfaces:**
- Produces: `point_in_time_probability(snapshots, ts, max_age) -> float | None`.
- Produces: `executable_candidate(book, outcome, prob, cfg) -> dict | None`.
- Produces: `simulate(...) -> dict` with fills, buy cost, shares, realized settlement P&L, unresolved, event/date stats, fee/slippage/depth/delay stresses, event bootstrap, and concentration.
- The runner fails closed on prereg hash mismatch, incomplete settlement coverage, or any future-data join.

- [x] Write failing tests for point-in-time joining, ask/depth enforcement, one-entry rule, strict settlement, unresolved accounting, and no future leakage.
- [x] Run tests and verify failures.
- [x] Implement the minimum replay logic and deterministic aggregate.
- [x] Run focused tests.
- [x] Run the frozen primary holdout exactly once and write the machine result.
- [x] Independently recompute P&L, fees, unresolved count, bootstrap interval, and top-5 share from result JSON.
- [x] Run the secondary sample exactly once without changing the protocol.
- [x] Write RESULTS with the verdict even if there are zero opportunities.
- [ ] Commit without pushing.

### Task 6: Audit the four operational layers and recover post-settle

**Files:**
- Create: `data/research/strategy_search_2026-11-01/LAYER_AUDIT.md`
- Modify only where a demonstrated bug exists: `scripts/calibrate_weather.py`, `scripts/gate_scorecard.py`, `scripts/pmlib.py`, `scripts/post_settle.py`
- Test: corresponding `scripts/test_*.py`

**Interfaces:**
- Covers data collection, backtest/research, settlement/accounting, and live/paper chain in that order.
- Preserves tmp/log/lock evidence before stale-lock recovery; never fabricates a `.done` marker.

- [x] Re-run targeted fixes and tests from the interrupted session.
- [x] Verify actual process status outside the sandbox before touching any lock or process.
- [x] Archive the old incomplete post-settle tmp/log/lock evidence.
- [x] Remove only a proven stale lock and restart only post-settle if its owner is dead.
- [ ] Verify 10/29 and 10/30 complete through `verdict_check`; do not modify v4.
- [x] Audit collection freshness, backtest leakage, research reproducibility, and live fail-closed paths; record PASS/BLOCKED per layer.
- [ ] Commit without pushing.

### Task 7: Final verification and archive closeout

**Files:**
- Modify: `data/research/strategy_search_2026-11-01/README.md`
- Rebuild: `data/research/strategy_search_2026-11-01/ARCHIVE_MANIFEST.tsv`

- [ ] Run all targeted tests.
- [ ] Run `python3 -m pytest -q scripts`.
- [ ] Run `python3 -m compileall -q scripts`.
- [ ] Run `git diff --check`.
- [ ] Verify all archive hashes and record missing/oversize exclusions.
- [ ] Record final strategy status: 0 verified live strategies, v4 paper status, and production NO-GO.
- [ ] Commit without pushing.

---

## Post-Audit Addendum: 2026-11-01 evening

The first pass exposed additional operational and reproducibility defects. The
addendum below is frozen before the closeout reruns and preserves all prior
evidence.

### Task 8: Harden collection and accounting paths

**Files:**
- Modify: `scripts/recorder.py`
- Modify: `scripts/scan.py`
- Modify: `scripts/watchdog.py`
- Modify: `scripts/equity_curve.py`
- Modify: `scripts/adjudicate.py`
- Modify: `scripts/post_settle.py`
- Modify: `scripts/live_ledger.py`
- Modify: `scripts/pmlib.py`
- Test: `scripts/test_recorder_dedup.py`, `scripts/test_scan_integrity.py`,
  `scripts/test_equity_curve.py`, `scripts/test_post_settle.py`,
  `scripts/test_live_ledger.py`, `scripts/test_pmlib_resolution_provenance.py`

- [x] Reproduce the cross-instance ledger duplicate and fix it under the file lock.
- [x] Reproduce the 68-token empty-book timeout and parallelize single-token
  empty confirmation without weakening fail-closed semantics.
- [x] Add one bounded retry per CLOB book chunk and pin the live recorder to
  four workers.
- [x] Reproduce the system-Python post-settle child and switch all child steps
  to `sys.executable`.
- [x] Bound equity-curve memory and time to conditions the arms actually held.
- [x] Load one shared equity book index for all adjudicated arms.
- [x] Add explicit verified/legacy/invalid settlement provenance reporting.
- [x] Verify a fresh post-fix recorder receipt and six-node preflight.
- [ ] Complete 2026-10-29 and 2026-10-30 post-settle without fabricating `.done`.

### Task 9: Add the conservative target-like pair-lock test

**Files:**
- Create: `scripts/pair_lock_scan.py`
- Create: `scripts/test_pair_lock_scan.py`
- Create: `data/research/strategy_search_2026-11-01/PAIR_LOCK_PREREG.json`
- Create: `data/research/strategy_search_2026-11-01/PAIR_LOCK_RESULT.json`
- Create: `data/research/strategy_search_2026-11-01/PAIR_LOCK_RESULTS.md`

- [x] Freeze same-snapshot two-leg execution, 5-share depth, both-leg fees,
  one-tick slippage, and immediate merge.
- [x] Run the frozen 2026-10-26..30 scan with full input hashes.
- [x] Preserve the zero-pair result as negative evidence.
- [x] Reject the strategy without lowering thresholds.

### Task 10: Correct and verify the earlier probability/model research

**Files:**
- Create: `scripts/model_dislocation_verify.py`
- Create: `scripts/test_model_dislocation_verify.py`
- Create: `data/research/probability_side_pair_2026-10-26_30/correction_2026-11-01/`
- Rebuild: `data/research/strategy_search_2026-11-01/MODEL_DISLOCATION_VERIFY.json`

- [x] Rerun v2/v3 with strict frozen hash verification and expanded bootstrap.
- [x] Preserve the v2 post-hoc rebound caveat.
- [x] Rerun model-dislocation primary and secondary.
- [x] Independently verify input hashes, settlement P&L, fee/depth stress, and
  event bootstrap.
- [ ] Regenerate the final archive manifest and snapshot counts.

### Task 11: Full closeout

- [x] Run full `pytest -q scripts` (1981 passed in 468.07s).
- [x] Run `compileall` and `git diff --check` (both clean).
- [ ] Regenerate the small-file manifest by full rehash and rebuild the large
  exclusion inventory.
- [ ] Update all plan checkboxes and the final evidence summary.
- [ ] Commit without pushing.
