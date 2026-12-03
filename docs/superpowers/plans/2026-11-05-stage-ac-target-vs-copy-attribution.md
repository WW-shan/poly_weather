# Stage AC Target-vs-Copy Attribution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a reproducible, independently audited post-hoc attribution that
separates target-selection loss from 5-second copy execution loss on the exact
Stage AA/AB unfiltered cheap-YES samples.

**Architecture:** One focused runner reconstructs target actual economics from
the selected target orders and source fills, re-runs the frozen 5-second
select-only copy simulation, maps each copy fill back to its target signal, and
reports target subsets plus an exact same-fill target-price counterfactual. A
separate audit re-derives aggregates from output rows and validates source
hashes, classifications, and frozen Stage AA/AB audits.

**Tech Stack:** Python 3.11, pytest, existing `target_fill_copy_backtest`,
`target_taker_order_copy_oos`, and `target_selection_shift_diagnostics`
helpers; JSON/JSONL artifacts.

**Spec:** `data/research/target_behavior_replication_2026-11-04/STAGE_AC_TARGET_VS_COPY_ATTRIBUTION_PROTOCOL.md`

## Global Constraints

- Production remains **NO-GO**; no order, signing, leverage, or live path.
- This is **post-hoc diagnostic** evidence, not a preregistered promotion test.
- Samples are exactly Stage AB early `2026-10-14..10-26` and Stage AA late
  `2026-10-27..11-03`.
- Signal is unchanged: target-owned taker BUY YES, target VWAP `< 0.30`, no
  freshness, size, event, price, outcome, or concentration gate.
- Copy is unchanged 5s primary delay, first causal book, ask + 1 tick, 1c
  adverse-slippage cap, displayed-depth sharing, select-only.
- No MERGE or CONVERSION. Exact-outcome union. Unresolved worst payout is zero.
- Target actual economics use source-order shares, cost, and on-chain fees.
- The exact-fill counterfactual uses copy fill sizes at the target signal VWAP
  plus the source order's actual fee per share.
- No parameter search and no subset promotion.
- Do not commit, reset, clean, push, or alter active collectors.

## Review Focus

- A copy fill mapped to the wrong request/event would corrupt the execution gap.
- Duplicate source order hashes across signals must fail closed.
- Target full, book-matched, no-book, copy-filled-request, and copy-filled-
  condition strata must reconcile without double counting.
- An unresolved condition must never be counted as a win.
- Copy depth must not be reused and the selected signal file must match the
  independently reconstructed Stage AA/AB signal set.

---

### Task 1: Freeze the post-hoc protocol

**Files:**
- Create: `data/research/target_behavior_replication_2026-11-04/STAGE_AC_TARGET_VS_COPY_ATTRIBUTION_PROTOCOL.md`

**Interfaces:**
- Produces: the exact sample paths, formulas, strata, and interpretation rules
  consumed by Tasks 2 and 3.

- [ ] **Step 1: Write the protocol with a post-hoc disclosure**

State that target-vs-copy economics were briefly inspected before this protocol
was frozen, so Stage AC is explanatory and cannot be cited as confirmatory.

- [ ] **Step 2: Freeze formulas and strata**

Document target actual, copy, exact-fill target-price counterfactual, and the
disjoint target strata (copy-filled requests, book-matched but unfilled, no
book). Document the copy-filled-condition view separately.

### Task 2: Implement the attribution runner with TDD

**Files:**
- Create: `scripts/target_vs_copy_attribution.py`
- Create: `scripts/test_target_vs_copy_attribution.py`

**Interfaces:**
- Consumes: frozen Stage AA/AB `selected_signals_unfiltered.jsonl`,
  `result.json`, `AUDIT_UNFILTERED.json`, raw orders/fills, outcome union, and
  causal tape fields named in each result's `sample`.
- Produces:
  - `run(out_dir: str | Path, early: dict, late: dict) -> dict`
  - `target_aggregate(rows: Sequence[dict]) -> dict`
  - `classify_target_rows(target_rows, copy_fills, signals) -> dict`
  - `copy_fill_counterfactual(copy_fills, signals, economics) -> dict`

- [ ] **Step 1: Write failing unit tests for target aggregation and strata**

Pin a toy unresolved row at worst payout zero, a resolved win/loss, and exact
partition counts for copy-filled requests, matched-unfilled requests, and
no-book requests.

- [ ] **Step 2: Run the test and verify RED**

Run: `cd scripts && python3 -m pytest -q test_target_vs_copy_attribution.py`
Expected: FAIL because the module/API does not exist.

- [ ] **Step 3: Implement aggregation and classification**

Use source-order shares/cost/fees and the frozen outcome map. Fail closed on
duplicate request keys or target rows missing from the signal mapping.

- [ ] **Step 4: Write failing tests for copy-fill mapping and counterfactual**

Pin a copy fill size/price mapped to a target signal price and fee rate; assert
price-gap cost, fee credit, copy net, target-price net, and execution gap.

- [ ] **Step 5: Implement the two-sample runner**

Reattach causal books from raw tape, re-run the frozen 5s copy simulation,
compare to each `result.json` and `AUDIT_UNFILTERED.json`, build target strata,
and write `RESULT.json`, per-row JSONL, README, and source hashes.

- [ ] **Step 6: Run focused tests**

Run: `cd scripts && python3 -m pytest -q test_target_vs_copy_attribution.py`
Expected: PASS.

### Task 3: Add an independent output audit with TDD

**Files:**
- Create: `scripts/audit_target_vs_copy_attribution.py`
- Create: `scripts/test_audit_target_vs_copy_attribution.py`

**Interfaces:**
- Consumes: Stage AC `RESULT.json`, `TARGET_SIGNALS.jsonl`, `COPY_FILLS.jsonl`,
  raw source files, and Stage AA/AB frozen audits.
- Produces: `audit(out_dir: str | Path, output: str | Path | None = None) -> dict`
  with `ok: true` only when all reconstructed totals and invariants match.

- [ ] **Step 1: Write a failing corrupt-fixture test**

Alter one copy fill's size or target-price net and assert the audit returns
`ok == false` with a named failed check.

- [ ] **Step 2: Run the test and verify RED**

Run: `cd scripts && python3 -m pytest -q test_audit_target_vs_copy_attribution.py`
Expected: FAIL because the audit module does not exist.

- [ ] **Step 3: Implement independent reconciliation**

Recompute target groups and the same-fill counterfactual from JSONL rows; check
full/source summaries, strata partition, copy summary reproduction, no
MERGE/CONVERSION, exact outcome hash, and Stage AA/AB audit `ok`.

- [ ] **Step 4: Run focused tests**

Run: `cd scripts && python3 -m pytest -q test_audit_target_vs_copy_attribution.py`
Expected: PASS.

### Task 4: Run canonical outputs and document evidence

**Files:**
- Create: `data/research/target_behavior_replication_2026-11-04/stage_ac_target_vs_copy_attribution_2026-10-14_11-03/`
- Create: `data/research/target_behavior_replication_2026-11-04/STAGE_AC_RESULT.md`
- Modify: `data/research/target_behavior_replication_2026-11-04/README.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: Task 2 and Task 3 commands.
- Produces: canonical early/late tables, audit, runbook, checksums, and the next
  research decision.

- [ ] **Step 1: Run the runner on the frozen samples**

Run the runner with the exact paths from the protocol. Expected: both Stage
AA/AB copy summaries reproduce and all checks pass.

- [ ] **Step 2: Run the independent audit**

Run the audit against the canonical directory. Expected: `ok: true`.

- [ ] **Step 3: Run focused and full regression**

Run focused Stage AC tests, then `cd scripts && python3 -m pytest -q`.
Expected: all pass.

- [ ] **Step 4: Write the result**

Report target full, copy-filled target subset, copy, and exact-fill execution
gap side by side for early and late. State whether the sign difference is
selection or execution. Do not promote any branch.

- [ ] **Step 5: Generate hashes and verify**

Run `compileall`, `git diff --check`, and package SHA-256 verification.
