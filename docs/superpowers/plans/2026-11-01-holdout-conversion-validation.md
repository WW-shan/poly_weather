# Holdout Validation and Conversion Blocker Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Test the fixed top-edge pair-assembly candidate on a disjoint local date holdout, while preserving the conversion blocker and refusing to promote an unvalidated strategy.

**Architecture:** Reuse the existing event-range pilot's book, print, quote, and settlement primitives. Add only a research-only holdout loader and deterministic variant runner. Freeze the candidate, variants, fees, fill stress, and pass/fail rules before looking at holdout P&L. Do not model conversion without decoded index sets.

**Tech Stack:** Python 3, existing `book_tape`, `fill_model`, `event_range_pair_pilot`, pytest, JSON/Markdown evidence artifacts.

**Spec:** `data/research/target_logic_2026-11-01/holdout/STRATEGY_DESIGN_V2.md`

**Protocol revision before P&L:** the original 10/16–10/22 sample was audited
and found to overlap the broader 392-event lifecycle and 515-event research
panel. It is now a replication-only sample. The primary post-study holdout is
2026-10-25, which has zero overlap with the pilot, lifecycle, and research
panel. The pre-audit v1 files are preserved for provenance.

## Global Constraints

- Research only; production decision remains **NO-GO**.
- Do not modify the running v4 process, its parameters, or its state.
- Do not use 2026-10-15, 2026-10-23, or 2026-10-24 in the primary holdout.
- Primary post-study holdout is 2026-10-25 only.
- Replication sample is 2026-10-16 through 2026-10-22; it is not confirmatory.
- Use highest-temperature events only, matching the prior pilot.
- Decision time is exactly 30 hours before event end.
- Select one contiguous 5-bucket window by the sum of YES mids; ties use lexicographically smaller start index.
- Require at least 70% of the event ladder to have fresh books and all 5 selected buckets to have valid books.
- Quote both sides at best bid + 1 tick; size 5 shares; pair cap 1.00; minimum pair edge 0.01; immediate merge; residual to settlement.
- No conversion model, no weather-model veto, no sell-after-entry, no leverage.
- Primary candidate is **top-edge-only pair assembly**. Full 5-bucket, edges {0,4}, middle3, bottom-edge, and top-edge NO carry are controls/diagnostics only.
- Do not tune thresholds, dates, cities, or bucket positions after seeing holdout P&L.
- All P&L must separate pair lock, residual, fees, and unresolved cost.
- All success claims require fresh test output and archived hashes.

## Review Focus

- A post-hoc edge rule is mistaken for a preregistered strategy.
- A holdout event accidentally overlaps the pilot dates or uses future book data.
- A candidate appears profitable because residual losses are excluded or fees are omitted.
- A positive result is driven by one or two events or one date.
- Conversion is silently approximated or fabricated from API `usdcSize`.

---

### Task 1: Freeze the holdout design and protocol

**Files:**
- Create: `data/research/target_logic_2026-11-01/holdout/STRATEGY_DESIGN_V2.md`
- Create: `data/research/target_logic_2026-11-01/holdout/PREREG_POST_STUDY_2026-10-25.json`
- Create: `data/research/target_logic_2026-11-01/holdout/PREREG_REPLICATION_2026-10-16_22.json`
- Create: `data/research/target_logic_2026-11-01/holdout/README.md`

**Interfaces:**
- Consumes: prior pilot design, `universe_hist.jsonl`, and `weather_event_members_1014_1022.json`.
- Produces: one frozen candidate definition, one control list, exact fees/stress values, and pass/fail rules.

- [ ] State that the top-edge candidate is post-hoc and this is a holdout validation, not a new preregistration of the original pilot.
- [ ] Freeze dates, event family, selection rule, quote rule, caps, fees, fill stress, and bootstrap seed.
- [ ] Freeze primary and secondary variants.
- [ ] Freeze minimum sample and success/failure criteria.
- [ ] Hash the design into the protocol JSON before any holdout P&L is computed.

### Task 2: Add fee and fill-fraction support to the research simulator

**Files:**
- Modify: `scripts/event_range_pair_pilot.py`
- Modify: `scripts/test_event_range_pair_pilot.py`

**Interfaces:**
- Consumes: existing `simulate_event(...)` signature.
- Produces: optional keyword arguments `fee_per_share: float = 0.0` and `fill_fraction: float = 1.0`, plus `fees` in the result.

- [ ] Write a failing test that a 1c fee reduces a completed pair's net by exactly 10c for 5 shares per leg.
- [ ] Write a failing test that `fill_fraction=0.5` halves accepted fill quantities.
- [ ] Run the new tests and confirm they fail for the missing parameters.
- [ ] Implement the minimal fee and fill-fraction changes without changing default behavior.
- [ ] Run the targeted tests and the full suite.

### Task 3: Implement the holdout loader and variant runner

**Files:**
- Create: `scripts/holdout_pair_validation.py`
- Create: `scripts/test_holdout_pair_validation.py`

**Interfaces:**
- `load_holdout_events(path, start_date, end_date) -> list[dict]`
- `select_holdout_variants(selected, variant: str) -> dict`
- `run_variant(events, series, times, prints, settled, asset_map, variant, *, fee_per_share, fill_fraction) -> dict`
- `main()` writes `result.json` and `RESULTS.md`.

- [ ] Write a failing test that the loader excludes 10/15 and 10/23–24 and keeps only highest-temperature events.
- [ ] Write a failing test that the loader sorts markets by `idx` and preserves condition IDs.
- [ ] Write a failing test that `top_edge` keeps only the final selected bucket.
- [ ] Write a failing test that `edges` keeps positions 0 and 4 and `middle3` keeps 1–3.
- [ ] Implement the loader and variant selector.
- [ ] Implement the deterministic runner with per-event simulation, aggregate decomposition, date split, bootstrap, and concentration.
- [ ] Run targeted tests and confirm they pass.

### Task 4: Run the frozen holdout and archive the result

**Files:**
- Create: `data/research/target_logic_2026-11-01/holdout/result_post_study_2026-10-25.json`
- Create: `data/research/target_logic_2026-11-01/holdout/RESULTS_POST_STUDY_2026-10-25.md`
- Create: `data/research/target_logic_2026-11-01/holdout/result_replication_2026-10-16_22.json`
- Create: `data/research/target_logic_2026-11-01/holdout/RESULTS_REPLICATION_2026-10-16_22.md`

**Interfaces:**
- Consumes: Task 1 protocol, Task 2 simulator, Task 3 runner.
- Produces: one complete result set with base, fee, fill-stress, date-split, bootstrap, and concentration evidence.

- [ ] Run only the frozen variants and stress values.
- [ ] Record eligible events, fills, pair completion, pair lock, residual P&L, fees, unresolved cost, net P&L, and unit edge.
- [ ] Record event bootstrap CI, top-1/top-5 share, date split, and leave-one-date-out range.
- [ ] Record fee 0.5c and 1c stress, and 50% print-fill stress.
- [ ] Apply the frozen pass/fail rule and write an explicit verdict.
- [ ] Hash all new artifacts.

### Task 5: Final review and incremental archive

**Files:**
- Modify: `data/research/target_logic_2026-11-01/FINAL_REPORT.md`
- Create: `data/research/target_logic_2026-11-01/archive/HOLDOUT_ARCHIVE_ADDENDUM.md`
- Create: `data/research/target_logic_2026-11-01/archive/HOLDOUT_ARCHIVE_MANIFEST.tsv`

**Interfaces:**
- Consumes: all prior evidence and Task 4 results.
- Produces: an updated decision with no deletion of prior evidence.

- [ ] Re-read the original charter and verify the first-leg/completion/residual/merge/conversion distinctions.
- [ ] Verify no holdout overlap and no future book use.
- [ ] Run full pytest, compileall, and `git diff --check`.
- [ ] Record whether the candidate is supported, rejected, or inconclusive.
- [ ] Preserve NO-GO unless forward and live evidence exist.
- [ ] Commit locally; do not push.
