# Stage U Selection-Shift Refresh — 2026-11-05T0830Z

- **Status:** `DIAGNOSTIC_ONLY`; forward remains `DATA_BLOCKED`.
- **Production:** **NO-GO**.
- **Reproducer:** `scripts/target_selection_shift_diagnostics.py`
- **Tests:** `scripts/test_target_selection_shift_diagnostics.py`
- **Refresh inputs:** `stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T0830Z/`
- **Diagnostic artifact:** `stage_u_selection_shift_diagnostics_2026-11-05T0830Z/`
- **Supersedes:** `STAGE_U_SELECTION_SHIFT_RESULT.md` (10/39 snapshot).

## What changed

Only the verified settlement map changed. The frozen 244 forward signals and
the Stage-T execution protocol are unchanged. Coverage improved from 10/39
(25.64%) to **13/39 (33.33%)**.

| sample | target orders | target net worst | target resolved PnL | copy fills | copy net worst | copy resolved PnL | copy coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| historical | 2,108 | **+$715.63** | **+$869.07** | 398 | **+$305.35** | **+$318.83** | 95.00% |
| forward refresh | 244 | **-$166.90** | **-$15.20** | 82 | **-$39.43** | **-$0.66** | 33.33% |

The three newly resolved conditions were losses: forward net worst is
unchanged at -$39.43, unresolved cost falls from $42.75 to **$38.77**, and
forward resolved PnL falls from +$3.31 to **-$0.66** for copy and from -$2.42
to **-$15.20** for the target-selected orders.

## Target versus copy coverage

| sample | target shares | copy shares | copy / target shares | request coverage | book-wait missing |
|---|---:|---:|---:|---:|---:|
| historical | 30,175.82 | 5,277.30 | 17.49% | 66.75% | 33.25% |
| forward refresh | 3,509.61 | 1,043.70 | 29.74% | 93.03% | 6.56% |

The copy branch remains a book-availability-selected subset. Forward copy
resolved PnL is **-$0.66** versus **-$15.20** for the full target order set;
this is a subset-selection difference, not evidence of copy alpha.

## Settlement maturity

| sample | days to event | target resolved / orders | target net worst | target resolved PnL | copy resolved / fills | copy net worst | copy resolved PnL |
|---|---:|---:|---:|---:|---:|---:|---:|
| historical | -1 | 2 / 2 | -1.26 | -1.26 | 0 / 0 | +0.00 | +0.00 |
| historical | 0 | 732 / 732 | +439.49 | +439.49 | 157 / 157 | +146.90 | +146.90 |
| forward | 0 | 56 / 106 | -43.02 | -15.20 | 28 / 43 | -5.66 | -0.66 |
| historical | 1 | 855 / 926 | +119.97 | +175.57 | 175 / 185 | +88.94 | +95.94 |
| forward | 1 | 0 / 96 | -78.73 | +0.00 | 0 / 20 | -11.15 | +0.00 |
| historical | 2 | 362 / 448 | +157.44 | +255.28 | 47 / 56 | +69.50 | +75.99 |
| forward | 2 | 0 / 42 | -45.15 | +0.00 | 0 / 19 | -22.63 | +0.00 |

All 56 resolved forward target orders and all 28 resolved copy fills are still
at `days_to_event=0`. The non-zero-day buckets contain 138 target orders and
39 copy fills combined, with zero resolved target or copy rows. The resolved
subset remains maturity-selected.

## Price bins and feature shift

Every forward signal-price bin is negative on a net-worst basis for both
target and copy; no bin flips the sign. The largest signal-feature shift is
still calendar-confounded `signal_hour` (SMD -0.283); the next largest are
`prior_no` (+0.239) and `prior_total` (+0.229). These are descriptive, not
gates.

## Data-accuracy checks

The diagnostic reports `all_checks_pass: true` and reconciles:

- frozen copy fills/shares/net to the independent audit;
- target source-order shares/cost/fee/payout/net to the independent audit;
- source-order taker role;
- 30s execution delay;
- causal book timestamps;
- absence of settlement fields in extracted features.

## Decision

Coverage is still below 95% and fills are still below 100. The forward sample
remains **DATA_BLOCKED**. The new resolutions are losses, so they do not
support promotion. No gate, parameter, order, or production status was
changed.

Production remains **NO-GO / no real money / no leverage**.
