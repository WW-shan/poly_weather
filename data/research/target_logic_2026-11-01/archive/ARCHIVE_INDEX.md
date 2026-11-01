# Target Logic Research Archive Index

**Snapshot boundary (UTC):** `2026-10-31T16:52:18Z`  
**Full inventory and hashes:** `ARCHIVE_MANIFEST.tsv`  
**Policy, evidence levels, and limitations:** `ARCHIVE_README.md`

This index is organized by the question an artifact helps answer. It lists representative artifacts, not every file. The manifest remains the authoritative complete inventory. A category label is navigational; the evidence level and status control how the artifact may be used.

## 1. Ledger and accounting

**Question:** What did the target actually earn, on which accounting basis, and is that result durable or only tail-dependent?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `data/research/target_truth_2026-10-30/A_TARGET_ECONOMIC_LEDGER.md` | Reconciles closed/open snapshots; supports approximately `+$31.7K` to `+$33.6K` economic P&L, not an audited cash balance. | `E2-historical` | `historical-only` |
| `data/research/target_truth_2026-10-30/SYNTHESIS.md` | Separates pair lock, clean NO carry, residual tail, cheap YES, pair cost >1, and rebates. | `E2-historical` | `historical-only` |
| `data/research/target_replication_2026-10-30/P1_SUMMARY.md` | Splits 65 deduplicated activity windows into pair-lock and NO-carry sleeves; total `+$18,814.9 / +0.99c` historical. | `E2-historical` | `historical-only` |
| `data/research/target_replication_2026-10-30/P0_CAPTURE_STATUS.md` | Shows the narrow capture audit passed but the full same-time ledger remains `PARTIAL / OPEN`. | `E2-historical` | `historical-only` |
| `data/research/target_replication_2026-10-30/P0_LEDGER_AUDIT.json` | Machine audit of the narrow fail-closed capture claim. | `E2-historical` | `historical-only` |
| `data/research/_frozen/resolution_20261026T2042Z/manifest.json` | Frozen resolution supplement used by historical replays. | `E1-raw` | `historical-only` |
| `scripts/target_longterm_structure.py` | Method for long-horizon target decomposition. | `CODE` | `valid` |
| `scripts/target_activity_econ.py` | Method for reconstructing activity P&L without residual-leg selection bias. | `CODE` | `valid` |

**Scope note:** The accounting is API/mark-to-market or sampled-activity based, not a reconciled cash ledger. The low-$30K result is credible as an economic estimate but is not durable-proven; top-1% concentration stress turns it negative.

## 2. Target mechanism

**Question:** Is the target a directional weather predictor, a price-band trader, a market maker, or an inventory-conversion desk?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `data/research/target_logic_2026-11-01/README.md` | Current event-level charter: state-dependent YES/NO pair assembly, merge, conversion, residual, and capital recycling. | `META` | `valid` |
| `data/research/target_logic_2026-11-01/analysis/EVENT_LOGIC_REPORT.md` | Descriptive event-level reconstruction of 2,719 conditions / 515 city-date events: 74.7% pair completion, pair lock `+$1,618.83`, residual `-$84.40`, total `+$1,534.44`; selected 9-window sample, not a gate. | `E2-historical` | `historical-only` |
| `data/research/target_logic_2026-11-01/analysis/EVENT_LOGIC_AGENT_REPORT.md` | Corrected lifecycle sample: 392 events / 2,195 conditions; conversion appears in 388/392 events and winner inclusion is 392/392 ex post, not causal proof. | `E2-historical` | `historical-only` |
| `data/research/target_logic_2026-11-01/analysis/TARGET_POLICY.md` | Descriptive policy synthesis: contiguous range portfolio, YES-first and NO-first state dependence, conversion-supported completion, and pair-cost discipline. | `E2-historical` | `historical-only` |
| `data/research/target_truth_2026-10-30/B_TARGET_MECHANISM.md` | Best-supported classification: multi-leg inventory-conversion desk with a small weather-favorite-carry core. | `E2-historical` | `historical-only` |
| `data/research/target_truth_2026-10-30/SYNTHESIS.md` | Integrated mechanism and durability conclusion. | `E2-historical` | `historical-only` |
| `data/research/target_replication_2026-10-30/P1_SUMMARY.md` | Historical split between cheap-pair completion and low-price NO carry. | `E2-historical` | `historical-only` |
| `TARGET_OPERATIONS.md` | Earlier operating model: buy-only, merge/conversion/redeem, small clips, selective buckets. | `E2-historical` | `historical-only` |
| `TARGET_LONGTERM_ANALYSIS.md` | Earlier long-horizon decomposition and persistence analysis. | `E2-historical` | `historical-only` |
| `data/research/target_logic_2026-11-01/literature/LITERATURE_REVIEW.md` | External constraints from market making, inventory, arbitrage, calibration, and microstructure. | `LIT` | `valid` |
| `scripts/target_event_logic.py`, `scripts/target_ops.py`, `scripts/target_first_leg.py`, `scripts/target_pair_selection.py` | Methods for operating rhythm, first-leg decomposition, and event-level pair selection. | `CODE` | `valid` |

**Scope note:** The mechanism is inferred from positions, activity, and prints. The target's objective weights, queue priority, and causal weather-selection skill are not identified. Historical mechanism attribution is not a forward acceptance result.

## 3. Execution and queue

**Question:** Could the observed prints have been seen and filled, and why do our forward executions differ from the target?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `data/research/target_truth_2026-10-30/C_EXECUTION_GAP.md` | Ranks the forward gap: no transferable edge first, adverse fill selection and late/unproven prints second, inventory/queue differences further back. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_DEEP_CAUSE_20261030.md` | Frozen forensic replay and terminal-arm failure analysis. | `E3-audited-replay` | `historical-only` |
| `data/research/end_horizon/live_pipeline_2026-10-29/README.md` | Paper/live planning parity evidence; not account-confirmed live fills. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/tickfix_2026-10-28/README.md` | Off-grid tick defect and post-fix replay comparison. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/merge_first_2026-10-28/README.md` | Merge-first and completion-order experiments; merge is an inventory exit, not standalone alpha. | `E2-historical` | `historical-only` |
| `scripts/target_execution.py` | Classifies target fills relative to the latest prior book. | `CODE` | `valid` |
| `scripts/target_execution_pnl.py` | Settlement P&L by book-relative execution category. | `CODE` | `valid` |
| `scripts/queue_replay.py`, `scripts/pair_shadow_replay.py`, `scripts/combined_historical_replay.py` | FIFO queue replay and shared-inventory historical replay methods. | `CODE` | `valid` |

**Scope note:** Trade prints do not prove queue position or fill priority. Arrival-proof replay drops most historical fills and edge. Paper/live parity is not live execution evidence.

## 4. Leakage and backtest audit

**Question:** Which historical results were inflated by look-ahead, stale state, unproven print arrival, duplicate fills, overlapping windows, or multiple testing?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `data/research/target_truth_2026-10-30/D_RESEARCH_LEAK_AUDIT.md` | Documents arrival-proof collapse, favorable outcome regime, candidate search, and old replay defects. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_DEEP_CAUSE_20261030.md` | Confirms the forward loss at paper-ledger and same-window replay levels; 27/27 terminal arms fail. | `E3-audited-replay` | `historical-only` |
| `FINDINGS.md` §§585–586 | Current cumulative account of the historical-positive/forward-negative reversal. | `E2-historical` | `valid` |
| `data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/README.md` | Frozen-tape final audit with settlement, arrival, provenance, and determinism checks. | `E3-audited-replay` | `historical-only` |
| `data/research/_quarantine_2026-10-25/README.md` | Explains why the 2026-10-25 replay family is excluded. | `E0-excluded` | `quarantined` |
| `data/research/_quarantine_2026-10-26/README.md` | Explains the pre-clean-tape, non-causal, stale-mark, and arrival-proof exclusions. | `E0-excluded` | `quarantined` |
| `data/research/_quarantine_2026-10-27/README.md` | Explains settlement, tick-cash, queue-multiplier, and stale-state exclusions. | `E0-excluded` | `quarantined` |
| `scripts/audit_replay.py`, `scripts/aggregate_replay_evidence.py`, `scripts/repair_replay.py` | Independent replay accounting, scope aggregation, and per-print repair methods. | `CODE` | `valid` |

**Scope note:** Quarantine directories are preserved failure evidence. They must not be cited as current P&L. Audited replay is still historical evidence and cannot establish live fillability.

## 5. Price-band research

**Question:** Which target price bands and residual/carry mechanisms survived retrospective checks, and which were rejected or only watchlisted?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `data/research/target_replication_2026-10-30/NO_FAVORITE_BANDS.md` | Compares target first-leg NO bands: 0.50–0.70 is pair-lock-heavy; 0.80–0.90 is residual/carry-heavy. | `E2-historical` | `historical-only` |
| `data/research/target_replication_2026-10-30/no_favorite_bands.json` | Machine-readable band table and event-cluster bootstrap. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/target_activity_band_2026-10-28/README.md` | Target activity-band diagnostic. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/target_activity_regime_2026-10-28/README.md` | Regime dependence of target activity bands. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/target_residual_robustness_2026-10-28/README.md` | Tests whether residual P&L is stable or tail-concentrated. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/target_yes_band_2026-10-28/README.md` | Target YES-band experiment and rejection context. | `E2-historical` | `historical-only` |
| `data/research/yes_mid_3040/README.md` | YES 0.30–0.40 fixed-bid optimism rejected under queue replay. | `E2-historical` | `historical-only` |
| `data/research/no_baseline_repro/README.md` | Full-horizon reproduction of live-arm baselines; old `--max-end` headline is not the full universe. | `E2-historical` | `historical-only` |
| `STRATEGY.md` | Earlier price-band and residual strategy hypotheses. | `E2-historical` | `historical-only` |
| `scripts/target_no_favorite_band.py`, `scripts/target_regime_analysis.py`, `scripts/target_residual_robustness.py`, `scripts/target_sleeve_prior.py`, `scripts/target_pair_selection.py` | Methods for band, regime, residual, sleeve-prior, and pair-selection analysis. | `CODE` | `valid` |

**Scope note:** These are retrospective band results. The historical q8590 headline is not executable after arrival proof; adjacent bands and overlapping windows are one search family. A positive historical band is not a forward promotion.

## 6. Forward tests

**Question:** What was preregistered, what is currently running, and has any forward gate passed?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `data/research/target_replication_2026-10-30/P2_PREREG_V4.md` | Frozen v4 target-like arm specification and 30-day window. | `META` | `forward-only` |
| `data/research/target_replication_2026-10-30/P2_PREREG.json` | Exact argv, hashes, thresholds, and gate command. | `META` | `forward-only` |
| `data/research/target_replication_2026-10-30/P2_START_V4.json` | Formal v4 start record from an empty state. | `E4-forward` | `forward-only` |
| `data/research/target_replication_2026-10-30/P2_RUNTIME_STATUS_V4.json` | Current v4 runtime snapshot. | `E4-forward` | `forward-only` |
| `data/research/target_replication_2026-10-30/P3_GATE_STATUS.md` | Current gate state: `WAIT (0.0/30d)`, no terminal marker. | `META` | `forward-only` |
| `data/research/target_replication_2026-10-30/P3_GATE_WAIT_V4.json` | Non-terminal first gate status. | `E4-forward` | `forward-only` |
| `data/research/target_replication_2026-10-30/P2_PILOT_V4_72H.md` | Independent 24h/72h early checkpoint policy. | `META` | `forward-only` |
| `data/research/target_replication_2026-10-30/STATUS.md` | Current P0–P4 status summary. | `META` | `valid` |
| `data/research/target_replication_2026-10-30/P2_V1_SUPERSEDED.md`, `P2_V2_SUPERSEDED.md`, `P2_V3_SUPERSEDED.md` | Version history and exclusion reasons for earlier arms. | `META` | `superseded` |
| `data/research/target_replication_2026-10-30/P2_EARLY_START_V4_20261031T145415Z/README.md` | Pre-start process with 0 fills / 0 positions, excluded from the formal study. | `E0-excluded` | `quarantined` |
| `GATE_RUNBOOK.md` | Historical forward-gate procedures and arm list. | `E2-historical` | `historical-only` |
| `scripts/target_replication_gate.py`, `scripts/target_v4_checkpoint.py`, `scripts/carry_gate.py`, `scripts/forward_h12_gate.py`, `scripts/gate_watch.py` | Current gate, checkpoint, carry-gate, h12-gate, and polling methods. | `CODE` | `valid` |
| `scripts/forward_gate.py` | Legacy pair/favourite gate; explicitly not the forward3/h12 verdict. | `CODE` | `superseded` |
| `scripts/forward3_gate.py` | Historical forward3 carry-gate method. | `CODE` | `historical-only` |

**Scope note:** The formal v4 arm is forward-only and currently `WAIT`. The 24h/72h pilot can produce `HARD_STOP`, `WATCH`, or `CONTINUE`, but cannot replace the 30-day gate or authorize live money. No terminal PASS exists in this snapshot.

## 7. Live evidence

**Question:** Is there account-confirmed live evidence of fills, partials, rejects, fees, rebates, cancel/replace, or queue position?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `data/research/target_replication_2026-10-30/P4_LIVE_EVIDENCE.md` | P4 audit: credentials absent, live state absent, account-confirmed fills absent, status `BLOCKED / NOT READY`. | `E4-forward` | `forward-only` |
| `data/research/target_replication_2026-10-30/P4_LIVE_EVIDENCE.json` | Machine-readable P4 evidence audit. | `E4-forward` | `forward-only` |
| `GO_LIVE.md` | Current live checklist and NO-GO state; historical sections retained. | `META` | `valid` |
| `data/research/end_horizon/live_pipeline_2026-10-29/README.md` | Paper/live planning parity and live hardening evidence. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/readiness_2026-10-29/README.md` | Pre-live readiness and parity snapshot. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/live_fill_calibration_2026-10-25.txt` | Paper-shadow fill calibration against historical prints; explicitly not live-money evidence. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/parity_active_2026-10-27/README.md` | Active paper/live parity snapshot. | `E2-historical` | `historical-only` |

**Scope note:** There are zero `E5-live-confirmed` artifacts. The P4 report documents absence and blocking conditions, not live success. Paper/live parity is a planning check, not an account-confirmed fill.

## 8. Data collection

**Question:** What raw tapes, snapshots, activity windows, and capture records exist, and what are their known integrity limits?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `data/research/_frozen/tape_20261025T1850Z/manifest.json` | Frozen tape manifest and provenance. | `E1-raw` | `historical-only` |
| `data/research/_frozen/tape_20261025T1850Z/KNOWN_LIMITATION.md` | Documents the Toronto 17°C single-market truncation and the pagination fix. | `E1-raw` | `historical-only` |
| `data/research/_frozen/resolution_20261026T2042Z/manifest.json` | Frozen resolution supplement manifest. | `E1-raw` | `historical-only` |
| `data/research/target_universe/2026-10-15_any.json` | Example target-universe snapshot; 24 files cover daily `any/both/nob/yes` views. | `E1-raw` | `historical-only` |
| `data/research/end_horizon/activity_expansion_2026-10-25/2026-07-07.log` | Example expanded target-activity input. | `E1-raw` | `historical-only` |
| `data/research/target_replication_2026-10-30/P0_CAPTURE_ATTEMPT_20261031.log` | Fail-closed capture attempt showing cap and terminal-proof failures. | `E1-raw` | `historical-only` |
| `scripts/target_snapshot.py` | Fail-closed concurrent target-snapshot capture method. | `CODE` | `valid` |
| `data/research/_quarantine_2026-10-26/error_payloads_2026-10-26/MOVED.txt` | Example quarantine manifest for invalid API payloads. | `E0-excluded` | `quarantined` |

**Scope note:** Raw existence is not fillability. The frozen tape is not an unconditional full-market print record. The full P0 same-time ledger is still open; incomplete snapshots were not promoted.

## 9. Other

**Question:** Where should a reader start, and which documents define scope, status, or version history rather than empirical results?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `README.md` | Current project status, including target-replication state and NO-GO decision. | `META` | `valid` |
| `PLAN.md` | Current plan and historical roadmap; §13 is the current target-replication plan. | `META` | `valid` |
| `FINDINGS.md` | Cumulative findings log; latest numbered sections control. | `E2-historical` | `valid` |
| `CONCLUSION.md` | Earlier working conclusion; retained for history. | `E2-historical` | `historical-only` |
| `ANALYSIS.md` | Earlier target operating analysis; superseded by later target-truth work. | `E2-historical` | `historical-only` |
| `data/research/end_horizon/README.md` | Historical end-horizon research index and context. | `E2-historical` | `historical-only` |
| `data/research/target_truth_2026-10-30/input_sha256.txt` | Input hash record for the target-truth audit. | `META` | `historical-only` |
| `data/research/target_replication_2026-10-30/.target_v4_checkpoint.lock` | Runtime lock marker; operational state, not evidence. | `META` | `forward-only` |

**Scope note:** `README.md`, `PLAN.md`, and `FINDINGS.md` are cumulative. The latest dated status banners and sections control; older sections remain historical-only. No file in this category should be used as a substitute for the underlying evidence.

## 10. Current decision snapshot

The indexed material supports the following bounded statements:

- The target's observed six-month economic P&L is positive but not durable-proven and is highly tail-dependent.
- Pair lock and clean NO carry are the repeatable historical candidates; residual is concentrated; cheap YES and pair cost >1 are losses; conversion is value-neutral; merge is capital recycling.
- Historical replay is not executable alpha after arrival proof, and the forward q8590 result was negative.
- The formal target-like v4 arm is forward-only, started from an empty state, and is currently `WAIT (0.0/30d)`.
- No account-confirmed live fill evidence exists.
- Production remains **NO-GO**.

These statements are limited to the files and statuses above. They are not a prediction of future performance.

## 11. Event-level logic study (2026-11-01)

**Question:** What is the target's state-dependent trading logic, and did a
new event-range pair-assembly pilot produce net edge?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `data/research/target_logic_2026-11-01/FINAL_REPORT.md` | Integrated final synthesis, pilot result, and decision. | `E2-historical` | `valid` |
| `data/research/target_logic_2026-11-01/analysis/TARGET_POLICY.md` | Corrected policy synthesis: range portfolio, pair assembly, conversion, residual. | `E2-historical` | `valid` |
| `data/research/target_logic_2026-11-01/analysis/EVENT_LOGIC_AGENT_REPORT.md` | 392-event lifecycle reconstruction, conversion and winner-centrality analysis. | `E2-historical` | `valid` |
| `data/research/target_logic_2026-11-01/literature/LITERATURE_REVIEW.md` | External constraints from market making, arbitrage, weather markets, and microstructure. | `LIT` | `valid` |
| `data/research/target_logic_2026-11-01/backtest/INFRASTRUCTURE_REVIEW.md` | Replay infrastructure, data gaps, and required implementation path. | `E2-historical` | `valid` |
| `data/research/target_logic_2026-11-01/backtest/PREREG.json` | Frozen pilot protocol. | `META` | `valid` |
| `data/research/target_logic_2026-11-01/backtest/RESULTS.md` | Pilot aggregate and event table. | `E2-historical` | `valid` |
| `data/research/target_logic_2026-11-01/backtest/PILOT_ANALYSIS.md` | Post-run residual, date, and continuation-rule diagnostics. | `E2-historical` | `valid` |

**Scope note:** The pilot found positive pair lock but negative residual P&L;
net was slightly negative and inconclusive. Conversion was not modeled. This
is not a production result.


## 12. Probability-side event pair study (2026-11-01)

**Question:** Can a causal event-level range, probability-side first leg, and
pair-cost completion survive fees, unresolved risk, concentration, and a
fair-value veto?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `data/research/probability_side_pair_2026-10-26_30/README.md` | Experiment charter, results, bug history, and decision. | `META` | `valid` |
| `data/research/probability_side_pair_2026-10-26_30/SUMMARY.json` | Compact v1/v2/v3 metrics, gates, controls, and stress. | `E2-historical` | `valid` |
| `data/research/probability_side_pair_2026-10-26_30/RESULT_V2.md` | Corrected cycle-reset backtest. | `E2-historical` | `historical-only` |
| `data/research/probability_side_pair_2026-10-26_30/RESULT_V3.md` | Fair-value-veto diagnostic. | `E2-historical` | `historical-only` |
| `data/research/probability_side_pair_2026-10-26_30/RESULT_v1_buggy.md` | Invalid v1 result retained to document the post-merge state-machine bug. | `E0-excluded` | `invalid` |
| `data/research/probability_side_pair_2026-10-26_30/ARCHIVE_MANIFEST.tsv` | Byte counts and SHA-256 for reports, code, and local-only frozen data. | `META` | `valid` |
| `data/research/target_logic_2026-11-01/analysis/PROBABILITY_SIDE_PAIR_RESEARCH.md` | Deep failure analysis and next-step constraints. | `E2-historical` | `valid` |
| `scripts/probability_side_pair_backtest.py` | Causal event-range runner with cycle reset and optional fair-value veto. | `CODE` | `valid` |
| `scripts/test_probability_side_pair_backtest.py` | Regression tests for causality, side selection, unresolved bounds, and gates. | `CODE` | `valid` |

**Scope note:** No version is viable. v2 is +$12.31 resolved net but turns
negative at 0.5c fee stress, has a negative all-unresolved-loss bound, and is
highly event-concentrated. v3 is worse and only one date is positive. The
2026-10-31 confirmation sample is data-blocked at 34.6% selected settlement
coverage. Production remains **NO-GO**.


## 13. Conversion-aware inventory research (2026-11-01)

**Question:** Can the target's conversion-heavy inventory logic be decoded and
used to define a strategy that survives causal, fee, queue, and unresolved-risk
gates?

| Artifact | What it answers | Evidence level | Status |
|---|---|---|---|
| `docs/superpowers/plans/2026-11-01-conversion-aware-inventory-research.md` | Frozen plan for conversion capture, inventory ledger, policy analysis, and one new backtest. | `META` | `valid` |
| `data/research/conversion_inventory_2026-11-01/README.md` | Conversion-aware study charter and results index. | `META` | `valid` |
| `data/research/conversion_inventory_2026-11-01/CAPTURE_AUDIT.json` | 10/14–22 transaction-capture coverage and missing-label audit. | `E1-raw` | `valid` |
| `data/research/conversion_inventory_2026-11-01/CAPTURE_AUDIT_FULL.json` | Full 19,474-transaction calldata coverage. | `E1-raw` | `valid` |
| `data/research/conversion_inventory_2026-11-01/CONVERSION_FEE_AUDIT.json` | 152/152 sampled event markets have `feeBips=0`. | `E1-raw` | `valid` |
| `data/research/conversion_inventory_2026-11-01/RECEIPT_AUDIT.json` | 893/893 receipts succeed and `amountOut == amount`. | `E3-audited-replay` | `valid` |
| `data/research/conversion_inventory_2026-11-01/VERIFY.json` | Independent capture, receipt, ledger, and backtest consistency checks. | `E3-audited-replay` | `valid` |
| `data/research/conversion_inventory_2026-11-01/DECISION.md` | Explicit rejection and NO-GO decision. | `META` | `valid` |
| `data/research/conversion_inventory_2026-11-01/analysis/CONVERSION_POLICY.md` | Target conversion policy evidence and hypotheses. | `E2-historical` | `historical-only` |
| `data/research/conversion_inventory_2026-11-01/backtest/RESULTS.md` | Frozen conversion-aware backtest outcome. | `E2-historical` | `historical-only` |

**Scope note:** This line of work is not a promotion. The full local
activity-window population has 19,474/19,474 decoded conversions; the 10/14–22
sample has 3,616/3,616. The frozen 10/22–25 strategy is **REJECTED** (-$16.11;
0.5c fee -$32.53; 50% fill -$19.61). Conversion is inventory reshaping under
the NegRisk identity, not free profit. Production remains **NO-GO**.
