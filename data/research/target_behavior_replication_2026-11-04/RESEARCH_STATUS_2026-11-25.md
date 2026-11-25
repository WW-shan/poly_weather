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

## Target action confirmation — Phase 1 behavior gate PASSED

- Population: **47/47** ee9d-eligible events are inventory-complete from before Gamma event creation through the ee9d stop.
- Activity: **4,587** scoped rows; **3,399** TRADEs, **935** MERGEs, **253** CONVERSIONs; **253/253** conversions decoded.
- Ordering: **4,125/4,125** activity transactions have public-chain positions; zero ambiguous same-transaction inventory groups.
- Ledger: zero errors, zero negative balances. Stop inventory is **16,521.050844 YES** and **1,145.928204 NO** shares; all 47 events are net YES.
- Frozen Stage C: MERGE exact **92.51%**, conversion bits **92.49%**, amount **89.72%**, endogenous type **99.92%**, post-conversion selected merge **100%**, inventory-path cosine **99.795%**.
- Independent audit: **PASS**, zero failed checks.
- Boundary: conditional inventory behavior only. Exact own-order placement, cancel/replace, queue priority and private fees remain **DATA_BLOCKED**; production remains **NO-GO**.
- Evidence: `continuous/target_action_confirmation_20261125T033602Z/runs/phase1_event_lifetime_20261125T040810Z/PHASE1_RESULT.json` and `PHASE1_INDEPENDENT_AUDIT.json`.

## Target action confirmation — Phase 2 selected taker gate

- Selected branch: **fresh cheap-YES target-owned taker**, 30-second primary delay.
- **47 signals / 16 conditions**; **34/47 causal full-depth books (72.34%)**; **11 fills**; **127.369153 shares**; **$6.085539** buy notional; **$0.057750** public Weather fee.
- Public fee-schedule coverage: **100%**. Corrected target-token replay: zero target gaps, zero deltas without a book, zero invalid events, zero crossed books, zero server-time regressions.
- Verdict: **DATA_INCOMPLETE_SAMPLE** because the inherited minimum is 100 fills; not a pass and not a rejection.
- Independent audit: **PASS**, zero failed checks. No settlement/PnL used. Exact maker/queue/private-fee evidence remains **DATA_BLOCKED**; production remains **NO-GO**.
- Evidence: `continuous/target_action_confirmation_20261125T033602Z/runs/phase2_taker_execution_20261125T042841Z/PHASE2_RESULT.json`.

## Target action confirmation — Phase 4 economics/holdout

- Population: **11 authoritative 30-second fills**, 127.369153 shares, **4 conditions / 3 events**.
- Official settlement: **0/4 conditions** at the 04:53:37Z audit; all four end at `2026-11-25T12:00:00Z`. Resolved-only PnL is unavailable.
- Public cash at risk: **$6.14328918**. Unresolved zero/full-payout bounds: **-$6.14328918 / $121.22586382**.
- Fee stress: zero fee **-$6.08553918 / $121.28361382**; 1c/share fee **-$7.35923071 / $120.00992229**; 1c/share adverse slippage **-$7.41698071 / $119.95217229**.
- Copied fills cost **$0.45513918** (0.357339c/share) more than the target reference VWAP; all 11 remained within the frozen 1c/share limit.
- Top condition and top event each account for **48.82%** of cash cost; leave-top-1 bounds are **-$3.14421918 / $62.16493382**.
- Verdicts: **EXECUTION_DATA_INCOMPLETE_SAMPLE**, **ECONOMICS_DATA_INCOMPLETE**, **PNL_PENDING**, **BEHAVIOR_HOLDOUT_PASSED_ONCE**. No untouched economic confirmation remains.
- Independent audit: **PASS**, zero failed checks. Exact own-order lifecycle, queue and private fees remain **DATA_BLOCKED**. Production remains **NO-GO**; zero orders signed or submitted.
- Evidence: `continuous/target_action_confirmation_20261125T033602Z/runs/phase4_economics_holdout_20261125T045337Z/PHASE4_RESULT.json`, `SUMMARY.json`, and `PHASE4_INDEPENDENT_AUDIT.json`.
- Verification: focused **11/11** tests and full suite **3,756 passed / 52 skipped / 0 failed**.

## Collector repair closure — 2026-11-25T17:41Z

- Natural session `1d8a54943d494af5b109c95860aa3a9c` is **session_complete=true**
  and **session_clean=true**: 372/372 ready, complete fees, zero
  gaps/reconnects/errors/server-time/stale/superseded counters.
- Replay is **PASS** on all 21 admission checks. Frozen trade coverage is
  **PASS** on 506/506 markets, 1,636/1,636 realtime and 626/626 taker rows.
- Final full suite is **PASS**: 3,766 passed, 52 skipped, 0 failed.
- Final live collector is **fresh** on parent `8078` and workers `8079`/`8080`/
  `8081`; current session `44808d34d6604de89e6ce7ee50efbe55` is 426/426 ready,
  fee-complete and has zero gaps/reconnects/errors. A 900-second, 91-sample
  health soak passed with zero degradation and zero trade-failure deltas.
- Commit `32e0eb6` distinguishes quiet trade data from feed failure using a
  successful-empty-poll liveness receipt. Commit `5a96434` retires permanently
  polluted L2 sessions automatically so the collector can recover into a new
  session instead of remaining degraded.
- Verdict: **PASS_READ_ONLY_BACKTEST_ADMITTED** for bounded public L2/trade
  replay. Own-order lifecycle, exact queue, partial maker fills and private fees
  remain **DATA_BLOCKED**; PnL is **PNL_PENDING**; production remains **NO-GO**.
- Evidence:
  `continuous/collector_data_integrity_20261120T203321Z/audits/collector_repair_20261125T061207Z/FINAL_REPAIR_RESULT.json`.
