# Conversion-Aware Inventory Research and Backtest Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the failed static-window/price-band research with a conversion-aware, event-level inventory study, then test one frozen strategy hypothesis on a disjoint sample without using future information.

**Architecture:** Persist Polygon transaction calldata for the target wallet's CONVERSION transactions, decode `NegRiskCtfCollateralAdapter.convertPositions`, and reconcile token/share inventory through TRADE, MERGE, CONVERSION, and REDEEM rows. Use the resulting ledger to identify the target's state-dependent action policy. Freeze one executable strategy from that policy evidence, then replay it with the existing frozen book/print infrastructure, fees, queue stress, and event-level bootstrap.

**Tech Stack:** Python 3.11, Polygon JSON-RPC, `eth_abi`, existing activity-window JSONL, `data/tape/{books,gt,trades,universe_hist}.jsonl`, existing event-range primitives, pytest, JSON/Markdown archive manifests.

**Spec:** `data/research/target_logic_2026-11-01/FINAL_REPORT.md`, `data/research/target_logic_2026-11-01/analysis/TARGET_POLICY.md`, and `data/research/target_logic_2026-11-01/analysis/CONVERSION_FEASIBILITY.md`.

## Global Constraints

- Research only. Production decision remains **NO-GO**; do not change v4 parameters, state, PIDs, or live gates.
- Do not use calendar-window P&L, static price bands, or ex-post winner membership as the strategy definition.
- No future book/print may enter a decision-time feature.
- Never infer a conversion `indexSet`, bucket mapping, or cash amount from prices or `usdcSize`.
- Persist raw transaction evidence (`hash`, `blockNumber`, `from`, `to`, `input`) before claiming a decoded conversion.
- Treat CONVERSION as value-neutral inventory reshaping under the NegRisk identity, never as free P&L.
- Separate first leg, completion leg, pair lock, residual, fees, and unresolved inventory in every result.
- Use event-level bootstrap and report top-1/top-5/top-10 event concentration.
- Require a new independent sample; do not tune on 2026-10-26..30 or any prior P&L panel.
- Preserve all prior evidence and append new archive entries rather than overwriting old results.
- No push unless explicitly requested.

## Review Focus

- A conversion is decoded with the wrong event, wrong bucket order, or an inferred index set.
- A ledger silently allows negative YES/NO inventory or double-counts a MERGE/CONVERSION.
- A strategy uses conversion-created inventory that was not actually held at decision time.
- A backtest treats an unpaired residual as settled at zero or uses the eventual winner.
- A positive result is driven by one event/date, a stale book, or an impossible queue assumption.
- The new sample overlaps a prior tuning or holdout panel.

---

### Task 1: Finish the prior evidence archive

**Files:**
- Modify: `data/research/target_logic_2026-11-01/FINAL_REPORT.md`
- Modify: `data/research/target_logic_2026-11-01/archive/ARCHIVE_INDEX.md`
- Modify: `data/research/target_logic_2026-11-01/archive/HOLDOUT_ARCHIVE_ADDENDUM.md`
- Modify: `docs/superpowers/plans/2026-11-01-probability-side-pair-backtest.md`
- Rebuild: `data/research/target_logic_2026-11-01/archive/HOLDOUT_ARCHIVE_MANIFEST.tsv`

**Interfaces:**
- Consumes: `MARKOUT.json`, `ECONOMICS.json`, `ALL_YES_STRESS.json`, `SUMMARY.json`, `VERIFY.json`.
- Produces: one coherent final report that includes markout, rebate, all-YES control, and the explicit data-blocked confirmation status.

- [ ] Add the markout/rebate/all-YES section to the final report.
- [ ] Add the same incremental evidence to the archive index and holdout addendum.
- [ ] Update the executed plan's execution note with v2/v3/all-YES conclusions.
- [ ] Rebuild and verify the manifest hashes; preserve old rows.
- [ ] Run `git diff --check` and commit without pushing.

### Task 2: Freeze and capture conversion transaction evidence

**Files:**
- Modify: `scripts/target_conversions.py`
- Modify: `scripts/test_target_conversions.py`
- Create: `data/research/conversion_inventory_2026-11-01/PREREG_CAPTURE.json`
- Create: `data/research/conversion_inventory_2026-11-01/tx_inputs.jsonl` (local-only if large)
- Create: `data/research/conversion_inventory_2026-11-01/CAPTURE_AUDIT.json`

**Interfaces:**
- Consumes: `data/activity_windows/*.jsonl`, local event metadata, Polygon RPC `eth_getTransactionByHash`.
- Produces: one persisted transaction object per unique conversion hash, a hash manifest, and a fail-closed missing list.

- [ ] Write a test that a synthetic `convertPositions` calldata decodes to the exact market ID, index set, and amount.
- [ ] Write a test that the decoder rejects a missing/wrong selector and does not fabricate a row.
- [ ] Add explicit `--rpc`, `--no-proxy`, `--from-ts`, `--to-ts`, `--raw-output`, and `--cache-output` options without changing the old default behavior.
- [ ] Freeze the 2026-10-14..22 sample and the exact unique transaction list before fetching.
- [ ] Fetch and persist all required transaction objects with retries; record source, capture time, response hash, and missing hashes.
- [ ] Run the decoder offline against the persisted inputs and require one decoded record per activity transaction or an explicit missing list.
- [ ] Commit code, protocol, audit, and small manifests; leave large raw inputs local-only with hashes.

### Task 3: Build the conversion-aware inventory ledger

**Files:**
- Create: `scripts/conversion_inventory_ledger.py`
- Create: `scripts/test_conversion_inventory_ledger.py`
- Create: `data/research/conversion_inventory_2026-11-01/ledger/` (JSONL/JSON outputs)
- Create: `data/research/conversion_inventory_2026-11-01/VERIFY.json`

**Interfaces:**
- Consumes: deduplicated activity rows and decoded conversion records from Task 2.
- Produces: per-event/per-condition token balances, action transitions, conversion identity checks, merge/redeem reconciliation, and explicit unresolved states.

- [ ] Write failing tests for BUY/SELL, MERGE, REDEEM, and conversion token deltas.
- [ ] Write a conservation test that conversion satisfies `NO_S = (|S|-1) + YES_complement` in value terms.
- [ ] Write a test that negative inventory is an error, not silently clamped.
- [ ] Implement deterministic ordering by timestamp and transaction hash.
- [ ] Reconcile target actions and report unexplained balances/events.
- [ ] Produce a compact ledger summary and an independent verifier with zero unexplained conversion rows.

### Task 4: Analyze the target's conversion-aware policy

**Files:**
- Create: `data/research/conversion_inventory_2026-11-01/analysis/CONVERSION_POLICY.md`
- Create: `data/research/conversion_inventory_2026-11-01/analysis/ledger_metrics.json`
- Create: `data/research/conversion_inventory_2026-11-01/README.md`

**Interfaces:**
- Consumes: Task 3 ledger and the existing target event/pair reports.
- Produces: evidence-separated facts, hypotheses, and one frozen strategy candidate specification.

- [ ] Measure conversion index-set shapes, selected bucket positions, timing, inventory before/after, and merge timing.
- [ ] Test whether conversions are used to complete pairs, reshape residual, or recycle capital.
- [ ] Compare conversion-heavy and direct-BUY-only paths on the same events.
- [ ] Report outcome dependence separately from decision-time policy.
- [ ] Freeze exactly one strategy candidate and one control; record why other candidates are excluded before seeing P&L.

### Task 5: Run the new conversion-aware backtest

**Files:**
- Create: `scripts/conversion_aware_backtest.py`
- Create: `scripts/test_conversion_aware_backtest.py`
- Create: `data/research/conversion_inventory_2026-11-01/backtest/PREREG.json`
- Create: `data/research/conversion_inventory_2026-11-01/backtest/result.json`
- Create: `data/research/conversion_inventory_2026-11-01/backtest/RESULTS.md`

**Interfaces:**
- Consumes: frozen candidate, Task 2 conversion records, Task 3 ledger primitives, and the existing book/print/fill infrastructure.
- Produces: one primary result plus controls, fee/queue/fill stress, event bootstrap, unresolved bounds, and a pass/fail verdict.

- [ ] Freeze the decision time, event universe, first-leg rule, conversion condition, merge condition, residual rule, caps, fees, and queue model.
- [ ] Write failing tests for no-future-data, conversion-only-with-held-NO, pair-cost cap, and unresolved accounting.
- [ ] Implement one frozen configuration; no threshold sweep.
- [ ] Run on a disjoint settlement-complete sample; if coverage is insufficient, emit `DATA_BLOCKED` and do not interpret P&L.
- [ ] Independently recompute net, conversion cash, unresolved bounds, and top-event concentration.
- [ ] Report the result even if it is negative or has zero qualifying opportunities.

### Task 6: Archive and decision

**Files:**
- Modify: `data/research/target_logic_2026-11-01/FINAL_REPORT.md`
- Create: `data/research/conversion_inventory_2026-11-01/ARCHIVE_MANIFEST.tsv`
- Create: `data/research/conversion_inventory_2026-11-01/DECISION.md`

**Interfaces:**
- Consumes: Tasks 1-5.
- Produces: final evidence index, hashes, limitations, and a production decision.

- [ ] Verify all tests, compileall, hashes, and manifests.
- [ ] Record whether the candidate passed, failed, or is data-blocked.
- [ ] Keep **NO-GO** unless the candidate clears every frozen gate and has independent evidence.
- [ ] Commit all small evidence and code; do not push.


## Execution Note

This plan was executed through the frozen backtest. The full local activity-
window population was decoded at the calldata level: **19,474 / 19,474** unique
conversions across 3,249 events. The frozen 10/14–22 sample was **3,616 /
3,616**. A 10/22–25 receipt audit covered **893 / 893** successful conversions
with one `PositionsConverted` log each and `amountOut == amount`; all 152
sampled event markets had `feeBips=0`.

The 10/14–21 policy panel showed that conversion bits are always inside the
target's traded bucket set and that post-conversion merges are entirely on the
other selected buckets. The unselected YES tail had zero settlement value. The
frozen 10/22–25 conversion-completed NO basket was **REJECTED**: net **-$16.11**,
unit edge **-0.712c/share**, event CI **[-$32.59, +$1.85]**, 0.5c fee
**-$32.53**, and 50% fill **-$19.61**. The direct-pair control was +$56.50 but
its CI crossed zero and its top-5 share was 62.2%; it is not promotable.

Artifacts: `data/research/conversion_inventory_2026-11-01/`.
