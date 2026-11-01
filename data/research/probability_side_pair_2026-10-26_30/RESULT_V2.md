# Probability-Side Event Pair Backtest

> Research-only. Conversion, queue position, and account-confirmed fills are not modeled.

## Frozen protocol

- prereg SHA-256: `1f8a9dde20c6dbee4778e6982d4796df0257ab5fa93bdd1fadacba1c1e0bb783`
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
| fills | 2,057 |
| buy cost | $3,027.20 |
| buy shares | 8,217.79 |
| pair completion | 45.1% |
| merge / buy shares | 29.4% |
| completed pair cycles | 484 |
| pair cost median | 0.9800000000000001 |
| merge lock | $63.08 |
| residual P&L | $-50.77 |
| unresolved cost | $34.93 |
| unresolved shares | 862.43 |
| unresolved YES / NO shares | 862.43 / 0.00 |
| **resolved net P&L** | **$12.31** |
| **all-unresolved-win total** | **$839.80** |
| all-unresolved-loss total | $-22.62 |
| unit edge | +0.150c/share |
| event-bootstrap 95% CI | [$-61.75, $88.64] |
| all-win event-bootstrap 95% CI | [$720.65, $960.40] |
| top-5 event share | 276.2% |
| peak aggregate open cost | $175.47 |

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
| min_positive_dates | PASS |
| max_single_positive_date_share | FAIL |
| min_all_unresolved_loss_net_pnl | FAIL |
| min_fee_1c_net_pnl | FAIL |

## Controls

| control | fills | net P&L | all-win total | unit edge |
|---|---:|---:|---:|---:|
| both_sides_first | 2,191 | $18.65 | $771.59 | +0.206c |
| no_pair_completion | 965 | $-4.74 | $857.99 | -0.122c |
| all_yes_first | 2,063 | $26.77 | $854.26 | +0.324c |
| all_no_first | 1,580 | $-7.07 | $13.65 | -0.113c |

## Stress

| stress | fills | net P&L | all-win total |
|---|---:|---:|---:|
| fee_0.005 | 1,651 | $-27.65 | $825.86 |
| fee_0.01 | 1,410 | $-57.43 | $795.46 |
| fill_fraction_0.5 | 2,518 | $4.49 | $819.88 |

## Date split

| date | eligible | fills | net P&L | unresolved cost | all-win total |
|---|---:|---:|---:|---:|---:|
| 2026-10-26 | 35 | 429 | $-13.77 | $5.98 | $179.64 |
| 2026-10-27 | 32 | 420 | $3.20 | $6.11 | $171.12 |
| 2026-10-28 | 29 | 356 | $14.75 | $2.29 | $192.46 |
| 2026-10-29 | 42 | 493 | $15.12 | $12.55 | $191.57 |
| 2026-10-30 | 32 | 359 | $-6.99 | $8.00 | $105.01 |

## Worst events

| event | fills | net P&L | unresolved cost |
|---|---:|---:|---:|
| highest-temperature-in-amsterdam-on-october-29-2026 | 13 | $-5.18 | $0.23 |
| highest-temperature-in-denver-on-october-27-2026 | 9 | $-4.89 | $0.00 |
| highest-temperature-in-atlanta-on-october-27-2026 | 12 | $-4.83 | $0.01 |
| highest-temperature-in-houston-on-october-28-2026 | 6 | $-4.78 | $0.03 |
| highest-temperature-in-munich-on-october-30-2026 | 15 | $-4.45 | $0.10 |
| highest-temperature-in-cape-town-on-october-26-2026 | 18 | $-4.43 | $0.12 |
| highest-temperature-in-atlanta-on-october-26-2026 | 13 | $-4.37 | $0.03 |
| highest-temperature-in-karachi-on-october-26-2026 | 6 | $-4.34 | $0.42 |
| highest-temperature-in-istanbul-on-october-28-2026 | 18 | $-4.30 | $0.14 |
| highest-temperature-in-madrid-on-october-29-2026 | 18 | $-4.20 | $0.05 |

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
