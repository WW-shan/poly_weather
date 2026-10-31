# Target Event-Level Logic Research and Backtest Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace window/price-band attribution with an event-level model of the target's state-dependent pair-assembly logic, archive all prior research, synthesize external evidence, and run one preregistered new backtest attempt.

**Architecture:** Build an event-level reconstruction from existing target activity and frozen tape. Infer the target's objective and policy from inventory-state transitions. Design a new strategy only after the policy analysis and literature synthesis. Implement the backtest as a research-only simulator with decision-time state, pair-completion probability, residual caps, and capital-cycle accounting.

**Tech Stack:** Python 3, existing `scripts/` replay and tape infrastructure, pytest, JSONL/Markdown evidence artifacts.

**Spec:** `data/research/target_logic_2026-11-01/README.md`

## Global Constraints

- Research only; production decision remains NO-GO.
- No real money, no leverage, no reduction of 120h/30d/3.83c gates.
- Do not delete or rewrite prior evidence.
- Do not use calendar-window P&L as the primary strategy-selection criterion.
- Keep first-leg, completion-leg, pair lock, residual, merge, and conversion separate.
- Use decision-time information only; no outcome look-ahead.
- Preserve active v4 state; do not change its parameters or PID.
- Archive every new result with hashes and explicit limitations.

## Review Focus

- A first-leg trade is misinterpreted as a standalone directional bet without conditioning on inventory state.
- Pair completion is optimized without accounting for residual selection and event-level tail risk.
- Historical prints are treated as fillable without arrival proof.
- A new price band is introduced as a post-hoc parameter sweep rather than a policy conclusion.
- Backtest results are promoted without forward evidence or account-confirmed fills.

---

### Task 1: Archive and classify prior research

**Files:**
- Create: `data/research/target_logic_2026-11-01/archive/ARCHIVE_INDEX.md`
- Create: `data/research/target_logic_2026-11-01/archive/ARCHIVE_MANIFEST.tsv`
- Create: `data/research/target_logic_2026-11-01/archive/ARCHIVE_README.md`

**Interfaces:**
- Consumes: existing `FINDINGS.md`, `PLAN.md`, `README.md`, `TARGET_*.md`, `data/research/**`, `scripts/target_*.py`.
- Produces: a categorized index and SHA-256 manifest; no files moved or deleted.

- [ ] Inventory all top-level research documents and target-related scripts.
- [ ] Classify artifacts by question: ledger, mechanism, execution, leakage, price band, forward test, other.
- [ ] Record file path, size, mtime, SHA-256, classification, and evidence level.
- [ ] Write archive policy and known limitations.
- [ ] Verify manifest hashes.

### Task 2: Reconstruct event-level target action paths

**Files:**
- Create: `scripts/target_event_logic.py`
- Create: `scripts/test_target_event_logic.py`
- Create: `data/research/target_logic_2026-11-01/analysis/EVENT_LOGIC_REPORT.md`
- Create: `data/research/target_logic_2026-11-01/analysis/event_paths.jsonl` (if needed)

**Interfaces:**
- Consumes: `data/activity_*.json`, `data/activity_windows/*.jsonl`, `data/research/end_horizon/target_pair_selection_9w_2026-10-27.json`.
- Produces: per-event path records with bucket selection, first side, inventory state, completion, merge, conversion, residual, and outcome; aggregate tables.

- [ ] Write failing tests for event grouping, first-leg side, pair-cost state, and residual accounting.
- [ ] Implement event grouping and inventory-state transitions.
- [ ] Compute first-leg side, completion rate, pair cost, delay, merge, residual, and outcome.
- [ ] Split metrics by inventory state and first-side, not only price band.
- [ ] Write report with limitations and exact sample definitions.

### Task 3: Infer the target's objective and policy

**Files:**
- Create: `data/research/target_logic_2026-11-01/analysis/TARGET_POLICY.md`
- Create: `data/research/target_logic_2026-11-01/analysis/COMPLETION_MODEL.md`
- Create: `scripts/target_completion_model.py`
- Create: `scripts/test_target_completion_model.py`

**Interfaces:**
- Consumes: event path records from Task 2 and frozen book/tape features where available.
- Produces: candidate objective comparisons, completion-probability model, calibration and holdout metrics.

- [ ] Define candidate objectives: pair-lock maximization, residual carry, capital velocity, market making, weather selection.
- [ ] Build decision-time features: spread, depth, price vs mid, time to end, bucket count, first side, event/city, inventory state.
- [ ] Fit a completion model with event-level holdout.
- [ ] Compare action prediction and economic plausibility across candidate objectives.
- [ ] Document which conclusions are facts, hypotheses, or unidentified.

### Task 4: External research synthesis

**Files:**
- Create: `data/research/target_logic_2026-11-01/literature/LITERATURE_REVIEW.md`
- Create: `data/research/target_logic_2026-11-01/literature/SOURCE_NOTES.md`

**Interfaces:**
- Consumes: local project citations and external search results if network is available.
- Produces: a source-backed review of market making, inventory control, adverse selection, complete-set/pair arbitrage, prediction-market calibration, and weather-market specifics.

- [ ] Search external sources for the six topics.
- [ ] Record exact citations, URLs, and what each source does/does not imply.
- [ ] Separate general theory from transferable evidence.
- [ ] Write a synthesis that changes or constrains the new strategy design.

### Task 5: Design the new strategy and preregister the backtest

**Files:**
- Create: `data/research/target_logic_2026-11-01/backtest/STRATEGY_DESIGN.md`
- Create: `data/research/target_logic_2026-11-01/backtest/PREREG.json`
- Create: `data/research/target_logic_2026-11-01/backtest/BACKTEST_PROTOCOL.md`

**Interfaces:**
- Consumes: Tasks 2-4.
- Produces: one frozen strategy specification and one frozen backtest protocol.

- [ ] Define state machine: first leg, completion, merge, residual, cancel/exit.
- [ ] Define objective and constraints with exact numeric values.
- [ ] Define one primary hypothesis and a maximum variant count.
- [ ] Define causal data, arrival proof, coverage, and event-level bootstrap.
- [ ] Freeze the protocol before running the backtest.

### Task 6: Implement and run the new backtest

**Files:**
- Create: `scripts/target_pair_assembly_backtest.py`
- Create: `scripts/test_target_pair_assembly_backtest.py`
- Create: `data/research/target_logic_2026-11-01/backtest/RESULTS.md`
- Create: `data/research/target_logic_2026-11-01/backtest/result.json`

**Interfaces:**
- Consumes: frozen prereg and existing tape/replay infrastructure.
- Produces: one backtest result with P&L, pair completion, pair cost, merge share, residual risk, markout, coverage, and tail concentration.

- [ ] Write failing tests for state transitions, pair-cost cap, residual cap, and accounting.
- [ ] Implement the simulator without changing existing production code.
- [ ] Run one frozen configuration; no post-hoc tuning.
- [ ] Report all outcomes, including failure.
- [ ] Verify tests, manifests, and reproducibility.

### Task 7: Final archive and decision

**Files:**
- Create: `data/research/target_logic_2026-11-01/FINAL_REPORT.md`
- Update: `data/research/target_logic_2026-11-01/archive/ARCHIVE_MANIFEST.tsv`

**Interfaces:**
- Consumes: Tasks 1-6.
- Produces: final synthesis, decision, and next-step recommendation.

- [ ] Re-read the charter and check every required distinction.
- [ ] Verify all tests and hashes.
- [ ] State whether the new hypothesis is supported, rejected, or inconclusive.
- [ ] Preserve NO-GO unless forward and live evidence exist.
