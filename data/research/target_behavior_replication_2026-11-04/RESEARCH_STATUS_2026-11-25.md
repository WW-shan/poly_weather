# Research Status — 2026-11-25

## Current mission

The collector-integrity mission reached **PUBLIC_DATA_ADMITTED** for the frozen
bounded replay. This is an execution-data verdict, not a profitability or
production verdict.

| Layer | Status |
|---|---|
| Manifest-bound public L2 replay | PASS |
| Exact trade coverage | PASS |
| Corrected full-depth row gate | PASS |
| Per-fill depth and fee evidence | PASS |
| Post-fix full test suite | PASS |
| Strategy economics | NEGATIVE_AND_UNRESOLVED |
| Authenticated own-order lifecycle | DATA_BLOCKED |
| PnL | PNL_PENDING |
| Production | NO-GO |

## Admitted evidence

- Session `ee9dd64dfeaa4d1ebbfafad8cf64bdf2`, 476 conditions / 952 tokens.
- Replay: one verified/complete/clean session; 952/952 seen and ready; zero
  gaps, reconnects, bad JSON, invalid events, crossed books, pending/dropped
  deltas, cap hits, server-time regressions, superseded deltas or post-stop
  events; exactly five reconciled snapshots.
- Trade coverage: exact cycle 22; 2,851/2,851 realtime and 1,467/1,467 canonical
  taker rows; zero missing/pending/duplicate/invalid/unclassified.
- Corrected depth: 30,899 rows; 17,603/17,603 in-scope nonempty rows available;
  zero missing/top mismatches; every in-scope available row passed an
  independent provenance scan. 1,342 out-of-universe rows were explicit
  non-usable exclusions.
- Per-fill: 32/32 fills have full-L2 depth and valid point-in-time fee schedules;
  zero depth/fee violations or fallback reasons.
- Full suite: 3,736 passed, 52 skipped, 0 failed; 281,985,024-byte max RSS;
  zero swaps.

## Economics

- Buy cost $405.73; 32 fills; 523.95 shares; fee paid $0.
- Realized +$1.74; mark -$10.47; total -$8.72.
- Unresolved cost $340.27; stale-book cost maximum $333.50.

The public tape supports a bounded replay with explicit queue assumptions, but
cannot prove private placements, exact own queue priority, partial maker fills,
cancel/replace or private fee receipts. Those remain **DATA_BLOCKED**. The
negative and unresolved economics keep PnL **PNL_PENDING** and production
**NO-GO**.

## Final evidence

- `data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z/FINAL_ADMISSION.json`
- `data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z/DEPTH_GATE.json`
- `data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z/PAIR_FILL_FINAL_GATE.json`
- `data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/full_suite_post_fee_fix_20261125T022014Z/pytest.stdout`

## Target overlap Phase 0 — PASS_OVERLAP

- Target `0x496f...` was active throughout the admitted ee9d window.
- Activity: **1,062 rows**, **741 trades**, cursor complete.
- In-scope chain evidence: **528 fills**, **498 target-owned order fills**, **488 target orders**, **30 counterparty-taker fills**.
- Coverage: **116 conditions / 150 tokens**, all mapped to the 952-token L2 universe.
- Events: **54** in scope; **47 trade-reconciled** events eligible for Phase 1.
- Point-in-time: every in-scope fill has a Polygon block timestamp inside the session; activity timestamps are reconciliation-only.
- Independent audit: **PASS**, 0 failed checks.
- Inventory completeness: **NOT_EVALUATED — Phase 1 required**.
- Production: **NO-GO**; no order was signed or submitted.

Evidence: `data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase0_overlap_20261125T033602Z/PHASE0_RESULT.json` and `data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase0_overlap_20261125T033602Z/PHASE0_INDEPENDENT_AUDIT.json`.
