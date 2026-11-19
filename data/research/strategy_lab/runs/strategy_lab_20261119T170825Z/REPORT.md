# Historical strategy backtest

- run: `strategy_lab_20261119T170825Z`
- status: **complete**
- forward wait: **none**
- completed: 6 / 6

| window | scenario | status | fills | fresh YES | net PnL | ROI | mark DD | last-mid DD | settle coverage | stale cost |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| development | strict_080_089_q3 | complete | 125 | 0 | 54.3629 | 5.6121% | 314.7519 | 53.7931 | 100.00% | 795.3517 |
| development | low_050_080_q3 | complete | 319 | 41 | -52.4681 | -2.7175% | 403.5730 | 131.4757 | 100.00% | 1691.6795 |
| validation | strict_080_089_q3 | complete | 127 | 0 | -39.0868 | -4.3238% | 333.1202 | 63.0683 | 100.00% | 775.0775 |
| validation | low_050_080_q3 | complete | 313 | 60 | 57.9419 | 2.7475% | 591.9908 | 216.1495 | 100.00% | 1934.7753 |
| latest | strict_080_089_q3 | complete | 116 | 0 | 94.0379 | 14.8695% | 217.2462 | 92.7958 | 100.00% | 462.2024 |
| latest | low_050_080_q3 | complete | 214 | 33 | 40.0325 | 3.3850% | 188.7483 | 139.0151 | 88.62% | 870.8029 |

Mark drawdown uses recorded book marks. The `last-mid DD` and `stale cost` columns expose mark uncertainty; a low fresh-book coverage is not a zero-drawdown result.

## NO-leg settlement attribution

This is fill-level attribution; it excludes YES hedges, merges and cash recycling.

| window | scenario | band | settled PnL | ROI | unresolved cost |
|---|---|---|---:|---:|---:|
| development | strict_080_089_q3 | 0.80-0.90 | 77.6245 | 8.21% | 0.0000 |
| development | strict_080_089_q3 | 0.90-0.95 | 0.0000 | 0.00% | 0.0000 |
| development | strict_080_089_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| development | low_050_080_q3 | 0.80-0.90 | 2.9400 | 2.70% | 0.0000 |
| development | low_050_080_q3 | 0.90-0.95 | 0.0000 | 0.00% | 0.0000 |
| development | low_050_080_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| validation | strict_080_089_q3 | 0.80-0.90 | -21.6847 | -2.45% | 0.0000 |
| validation | strict_080_089_q3 | 0.90-0.95 | 0.0000 | 0.00% | 0.0000 |
| validation | strict_080_089_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| validation | low_050_080_q3 | 0.80-0.90 | -27.3240 | -12.82% | 0.0000 |
| validation | low_050_080_q3 | 0.90-0.95 | 0.0000 | 0.00% | 0.0000 |
| validation | low_050_080_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| latest | strict_080_089_q3 | 0.80-0.90 | 60.7997 | 9.89% | 0.0000 |
| latest | strict_080_089_q3 | 0.90-0.95 | 0.0000 | 0.00% | 0.0000 |
| latest | strict_080_089_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| latest | low_050_080_q3 | 0.80-0.90 | 2.0000 | 25.00% | 0.0000 |
| latest | low_050_080_q3 | 0.90-0.95 | 0.0000 | 0.00% | 0.0000 |
| latest | low_050_080_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |

## Decision rule

- Reject a scenario if net PnL is negative or settlement coverage is incomplete.
- Prefer the simpler core band when a layered variant does not add robust net PnL at 3x queue stress.
- These are historical replays on local tape, not a forward sample.
