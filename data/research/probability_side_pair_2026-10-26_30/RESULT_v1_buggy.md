# Probability-Side Event Pair Backtest

> Research-only. Conversion, queue position, and account-confirmed fills are not modeled.

## Frozen protocol

- prereg SHA-256: `d82cdc3259b839bac60e6b7738b422fcfa74db3aa384e3783adfa148e0f81f3c`
- sample: 2026-10-26 through 2026-10-30
- decision: 30.0h before event end
- range: contiguous 5 buckets by market-implied YES mid
- first leg: YES when YES mid <= 0.50, otherwise NO
- pair cap: 1.00 with 0.01 minimum edge

## Verdict

**INCONCLUSIVE**

## Primary aggregate

| metric | value |
|---|---:|
| eligible events | 170 |
| selected conditions | 850 |
| selected settlement coverage | 76.1% |
| events with full selected settlement | 35 / 170 |
| fills | 2,161 |
| buy cost | $3,542.80 |
| buy shares | 8,755.98 |
| pair completion | 45.1% |
| merge / buy shares | 29.4% |
| pair cost median | 0.981 |
| merge lock | $66.27 |
| residual P&L | $-44.13 |
| unresolved cost | $57.20 |
| unresolved shares | 863.04 |
| unresolved YES / NO shares | 828.04 / 35.00 |
| **resolved net P&L** | **$22.14** |
| **all-unresolved-win total** | **$827.99** |
| all-unresolved-loss total | $-35.05 |
| unit edge | +0.253c/share |
| event-bootstrap 95% CI | [$-64.96, $109.81] |
| all-win event-bootstrap 95% CI | [$698.94, $957.96] |
| top-5 event share | 164.0% |
| peak aggregate open cost | $269.98 |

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
| min_fee_0_5c_net_pnl | PASS |
| min_fill_fraction_0_5_net_pnl | PASS |
| min_positive_dates | PASS |
| max_single_positive_date_share | FAIL |

## Controls

| control | fills | net P&L | all-win total | unit edge |
|---|---:|---:|---:|---:|
| both_sides_first | 2,193 | $13.74 | $766.68 | +0.152c |
| no_pair_completion | 965 | $-4.74 | $857.99 | -0.122c |
| all_yes_first | 2,176 | $15.66 | $821.50 | +0.178c |
| all_no_first | 1,714 | $1.44 | $76.40 | +0.020c |

## Stress

| stress | fills | net P&L | all-win total |
|---|---:|---:|---:|
| fee_0.005 | 1,732 | $7.88 | $851.08 |
| fee_0.01 | 1,448 | $-54.95 | $791.31 |
| fill_fraction_0.5 | 2,623 | $21.26 | $826.48 |

## Date split

| date | eligible | fills | net P&L | unresolved cost | all-win total |
|---|---:|---:|---:|---:|---:|
| 2026-10-26 | 35 | 442 | $-20.86 | $15.65 | $163.50 |
| 2026-10-27 | 32 | 426 | $2.61 | $5.97 | $170.67 |
| 2026-10-28 | 29 | 369 | $38.29 | $2.29 | $216.00 |
| 2026-10-29 | 42 | 539 | $7.56 | $15.70 | $175.88 |
| 2026-10-30 | 32 | 385 | $-5.46 | $17.60 | $101.94 |

## Worst events

| event | fills | net P&L | unresolved cost |
|---|---:|---:|---:|
| highest-temperature-in-denver-on-october-26-2026 | 19 | $-7.09 | $0.45 |
| highest-temperature-in-lucknow-on-october-30-2026 | 12 | $-6.72 | $0.00 |
| highest-temperature-in-warsaw-on-october-29-2026 | 12 | $-6.61 | $0.15 |
| highest-temperature-in-toronto-on-october-27-2026 | 9 | $-5.58 | $0.27 |
| highest-temperature-in-houston-on-october-30-2026 | 12 | $-5.58 | $0.00 |
| highest-temperature-in-mexico-city-on-october-26-2026 | 7 | $-5.53 | $0.07 |
| highest-temperature-in-qingdao-on-october-27-2026 | 14 | $-5.24 | $0.04 |
| highest-temperature-in-chicago-on-october-29-2026 | 7 | $-5.16 | $0.00 |
| highest-temperature-in-munich-on-october-29-2026 | 13 | $-5.15 | $0.00 |
| highest-temperature-in-amsterdam-on-october-30-2026 | 27 | $-5.12 | $0.00 |

## Limitations

- No conversion modeling; conversion index sets are unavailable for this sample.
- Print-through fills are not account-confirmed fills.
- Top-of-book queue position is unobserved.
- The sample is new for this hypothesis but not globally pristine.
- No weather-model fair-value veto; range selection is market-implied.
- No live or forward paper evidence in this run.
- The tape replay counts fills, not resting quote count; no quote-count cap is claimed.
