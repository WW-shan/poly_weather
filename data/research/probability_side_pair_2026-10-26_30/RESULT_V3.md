# Probability-Side Event Pair Backtest

> Research-only. Conversion, queue position, and account-confirmed fills are not modeled.

## Frozen protocol

- prereg SHA-256: `9470e471f2d073e63f2b7007c83ab9ffddd4f7cbaa074998c7fc3fd88bcda0b7`
- sample: 2026-10-26 through 2026-10-30
- decision: 30.0h before event end
- range: contiguous 5 buckets by market-implied YES mid
- first leg: YES when YES mid <= 0.50, otherwise NO
- pair cap: 1.00 with 0.01 minimum edge
- fair-value veto: |model p_yes - market YES mid| >= 0.05, max age 3600s

## Verdict

**INCONCLUSIVE**

## Primary aggregate

| metric | value |
|---|---:|
| eligible events | 169 |
| selected conditions | 620 |
| selected settlement coverage | 81.1% |
| events with full selected settlement | 72 / 169 |
| fills | 1,484 |
| buy cost | $2,659.16 |
| buy shares | 5,964.49 |
| pair completion | 45.7% |
| merge / buy shares | 29.9% |
| completed pair cycles | 365 |
| pair cost median | 0.977 |
| merge lock | $48.38 |
| residual P&L | $-41.34 |
| unresolved cost | $34.34 |
| unresolved shares | 470.41 |
| unresolved YES / NO shares | 430.41 / 40.00 |
| **resolved net P&L** | **$7.04** |
| **all-unresolved-win total** | **$443.10** |
| all-unresolved-loss total | $-27.31 |
| unit edge | +0.118c/share |
| event-bootstrap 95% CI | [$-61.60, $81.34] |
| all-win event-bootstrap 95% CI | [$346.59, $541.65] |
| top-5 event share | 596.4% |
| peak aggregate open cost | $240.66 |

## Gates

| gate | pass |
|---|---:|
| min_eligible_events | PASS |
| min_events_with_fills | PASS |
| min_fills | PASS |
| min_selected_settlement_coverage | PASS |
| min_base_net_pnl | PASS |
| min_all_unresolved_win_net_pnl | PASS |
| min_event_bootstrap_ci95_low | FAIL |
| max_top5_event_share | FAIL |
| max_unresolved_cost_fraction | PASS |
| min_fee_0_5c_net_pnl | FAIL |
| min_fill_fraction_0_5_net_pnl | PASS |
| min_positive_dates | FAIL |
| max_single_positive_date_share | FAIL |
| min_all_unresolved_loss_net_pnl | FAIL |
| min_fee_1c_net_pnl | FAIL |

## Controls

| control | fills | net P&L | all-win total | unit edge |
|---|---:|---:|---:|---:|
| both_sides_first | 1,660 | $11.35 | $416.27 | +0.167c |
| no_pair_completion | 692 | $9.17 | $475.59 | +0.326c |
| all_yes_first | 1,575 | $28.74 | $482.94 | +0.456c |
| all_no_first | 1,253 | $-25.70 | $-7.82 | -0.507c |

## Stress

| stress | fills | net P&L | all-win total |
|---|---:|---:|---:|
| fee_0.005 | 1,203 | $-14.99 | $444.04 |
| fee_0.01 | 1,018 | $-20.64 | $438.54 |
| fill_fraction_0.5 | 1,826 | $2.81 | $429.06 |

## Date split

| date | eligible | fills | net P&L | unresolved cost | all-win total |
|---|---:|---:|---:|---:|---:|
| 2026-10-26 | 35 | 316 | $-23.08 | $1.39 | $69.92 |
| 2026-10-27 | 32 | 280 | $3.48 | $1.95 | $92.55 |
| 2026-10-28 | 29 | 258 | $-2.80 | $1.61 | $90.59 |
| 2026-10-29 | 41 | 357 | $31.11 | $18.18 | $127.93 |
| 2026-10-30 | 32 | 273 | $-1.67 | $11.22 | $62.11 |

## Worst events

| event | fills | net P&L | unresolved cost |
|---|---:|---:|---:|
| highest-temperature-in-denver-on-october-26-2026 | 22 | $-3.87 | $0.00 |
| highest-temperature-in-guangzhou-on-october-28-2026 | 6 | $-3.62 | $0.00 |
| highest-temperature-in-houston-on-october-26-2026 | 4 | $-3.45 | $0.00 |
| highest-temperature-in-tel-aviv-on-october-28-2026 | 10 | $-3.44 | $0.06 |
| highest-temperature-in-cape-town-on-october-28-2026 | 4 | $-3.36 | $0.21 |
| highest-temperature-in-austin-on-october-27-2026 | 2 | $-3.30 | $0.00 |
| highest-temperature-in-kuala-lumpur-on-october-29-2026 | 8 | $-3.26 | $0.00 |
| highest-temperature-in-karachi-on-october-29-2026 | 9 | $-3.20 | $0.29 |
| highest-temperature-in-chengdu-on-october-26-2026 | 4 | $-3.16 | $0.00 |
| highest-temperature-in-chengdu-on-october-27-2026 | 7 | $-3.13 | $0.09 |

## Limitations

- No conversion modeling; conversion index sets are unavailable for this sample.
- Print-through fills are not account-confirmed fills.
- Top-of-book queue position is unobserved.
- The sample is new for this hypothesis but not globally pristine.
- No weather-model fair-value veto; range selection is market-implied.
- No live or forward paper evidence in this run.
- The tape replay counts fills, not resting quote count; no quote-count cap is claimed.
- v1 exposed a state-machine bug: after a full merge, opposite-side fills could occur without a new first leg. v2 fixes that bug.
- v2 reuses the v1 sample and is therefore a corrected diagnostic, not a fresh holdout.
- The five-cycle cap is based on the target median of roughly four merges per condition, not tuned on v2 P&L.
- The fair-value model is the local pyes_ledger and may be miscalibrated; the target fair-edge audit found overconfidence above 10c.
- v3 reuses the v1/v2 sample and is a corrected diagnostic, not a fresh holdout.
- No conversion, queue-position, or account-confirmed fill model is available.
