# Stage AD Pre-Trade Book Copyability Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans.

**Goal:** quantify which causal pre-signal book/target-order conditions distinguish
target requests that later become copyable from those that do not.

**Architecture:** Load the frozen Stage AA/AB signals, attach the latest observed
book at or before each target `signal_ts`, join the Stage AC copy-fill strata,
and produce window-level distribution/SMD/AUC/rank-correlation diagnostics. A
separate audit re-derives every aggregate and checks timestamp/missingness and
source hashes.

**Tech Stack:** Python 3.11, pytest, existing book tape reader, JSON/JSONL.

**Spec:** `data/research/target_behavior_replication_2026-11-04/STAGE_AD_PREBOOK_COPYABILITY_PROTOCOL.md`

## Global Constraints

- Diagnostic only; production stays **NO-GO**.
- Use exactly Stage AB early and Stage AA late signals.
- Pre-book means latest row at or before `signal_ts`, max age 300s.
- Never use a post-signal book as a pre-book feature.
- Missing pre-book remains missing; do not impute or drop silently.
- Copyability labels come from the frozen Stage AC 5s copy fills.
- No feature selection, threshold search, gate, ML model, or promotion.
- No MERGE/CONVERSION alpha.
- No commit/reset/clean/push and no collector restart.

## Review Focus

- A future book leaking into pre-book features invalidates the study.
- Empty-book tombstones must remain missing.
- Copy-filled request labels must join by global signal index.
- Feature arithmetic must use only the selected YES ask side.
- Missingness must be reported separately from numeric distributions.
- Early/late comparison must use identical feature definitions.

---

### Task 1: Freeze protocol

- [ ] Write `STAGE_AD_PREBOOK_COPYABILITY_PROTOCOL.md` with fixed features,
  metrics, labels, and interpretation-only status.

### Task 2: Implement loader/features with TDD

**Files:**
- Create: `scripts/target_prebook_copyability.py`
- Create: `scripts/test_target_prebook_copyability.py`

**Interfaces:**
- `load_prebook_signals(signals, books_path, empty_path, *, max_age=300.0)`
- `extract_prebook_features(signal, target_row) -> dict`
- `summarize_feature(rows, feature) -> dict`
- `auc_copy_filled(rows, feature) -> float | None`
- `spearman_copy_fill_ratio(rows, feature) -> float | None`

- [ ] Write failing tests for pre-book selection, future timestamp rejection,
  tombstone handling, feature arithmetic, AUC ties, and Spearman ranks.
- [ ] Run tests RED.
- [ ] Implement minimal loader/feature/metric code.
- [ ] Run tests GREEN.

### Task 3: Build Stage AD artifact with TDD

**Files:**
- Create: `scripts/audit_target_prebook_copyability.py`
- Create: `scripts/test_audit_target_prebook_copyability.py`
- Modify: `scripts/target_prebook_copyability.py`

**Interfaces:**
- `run(out_dir, early, late, stage_ac_dir) -> dict`
- `audit(out_dir) -> dict`

- [ ] Write failing audit test that corrupts one pre-book feature row.
- [ ] Implement two-window runner, output rows, feature summaries, window
  replication, README, and checksums.
- [ ] Implement independent audit.
- [ ] Run focused tests and independent audit.

### Task 4: Execute and document

- [ ] Run on canonical Stage AA/AB signals and Stage AC artifact.
- [ ] Require audit `ok: true`.
- [ ] Write `STAGE_AD_RESULT.md` with early/late replication and missingness.
- [ ] Update target research README and top-level README.
- [ ] Run compileall, git diff check, focused tests, full pytest, and hashes.
