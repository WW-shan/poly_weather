# Phase 4 — Economics And Holdout Audit

- **Status:** `PHASE4_COMPLETE_ECONOMICS_PNL_PENDING`
- **Production:** **NO-GO**
- **Orders submitted / signed:** 0 / 0
- **Execution sample:** 11 fills / 4 conditions / 3 events

## Settlement boundary

- Official settled conditions: **0/4 (0.00%)**
- Settled fills: **0/11 (0.00%)**
- Resolved-only net PnL: **unavailable**
- Unresolved zero-payout / full-payout bounds:
  **$-6.143289 / $121.225864**

## Public costs and stress

| scenario | net worst | net best |
|---|---:|---:|
| exact public Weather fee | $-6.143289 | $121.225864 |
| zero fee | $-6.085539 | $121.283614 |
| 1c/share fee | $-7.359231 | $120.009922 |
| 1c/share adverse slippage | $-7.416981 | $119.952172 |

## Gate and holdout

The frozen minimum is 100 fills; the observed sample is 11.
Settlement is 0.00%. Blockers: minimum_fills_not_met, settlement_coverage_below_reporting_gate, not_all_conditions_officially_settled.
No economic promotion is possible from this run. Behavior was confirmed once in
Phase 1, but no untouched economic confirmation remains; PnL is **PNL_PENDING**.

Exact own-order lifecycle, cancel/replace, queue priority, partial maker
priority and private fee receipts remain **DATA_BLOCKED**. Production remains
**NO-GO**.

## Independent audit

- Recomputed from raw Phase 2 fills and the strict settlement source.
- **PASS**, zero failed checks.
- Evidence: `PHASE4_INDEPENDENT_AUDIT.json`, `AUDIT_PHASE4.stdout`.

## Target/copy cost separation

- Target-reference notional: **$5.63040000**
- Copied-fill notional: **$6.08553918**
- Copy-minus-target cost: **$0.45513918** (**0.357339c/share**)
- Maximum recorded fill slippage: **1c/share**; all fills stayed within the frozen limit.
- Evidence: `COST_SEPARATION.json`.

## Verification

- Focused tests: **11 passed**.
- Full suite: **3,756 passed, 52 skipped, 0 failed** in 471.34s.
- Evidence: `TEST_FOCUSED.txt`, `TEST_FULL.stdout`, `TEST_FULL.exit_code`.
