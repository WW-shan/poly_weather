# Historical strategy backtest

- run: `strategy_lab_20261119T173006Z`
- status: **complete**
- forward wait: **none**
- completed: 6 / 6

| window | scenario | status | fills | fresh YES | net PnL | ROI | mark DD | last-mid DD | settle coverage | stale cost |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| development | core_080_090_q3 | complete | 163 | 0 | 70.3985 | 5.0709% | 405.8382 | 55.4685 | 100.00% | 1024.8190 |
| development | dual_050_090_q3 | complete | 1129 | 0 | -191.2712 | -3.3132% | 643.1412 | 486.4013 | 100.00% | 3472.2001 |
| validation | core_080_090_q3 | complete | 159 | 0 | -126.0101 | -10.1622% | 418.1991 | 150.0648 | 100.00% | 1006.6713 |
| validation | dual_050_090_q3 | complete | 961 | 0 | -251.7533 | -4.5491% | 1036.5989 | 402.3166 | 100.00% | 3999.2400 |
| latest | core_080_090_q3 | complete | 195 | 0 | 96.4479 | 7.0947% | 298.9933 | 139.3423 | 100.00% | 793.0286 |
| latest | dual_050_090_q3 | complete | 847 | 0 | 78.6712 | 1.9065% | 407.0008 | 190.0657 | 93.81% | 1968.9322 |

Mark drawdown uses recorded book marks. The `last-mid DD` and `stale cost` columns expose mark uncertainty; a low fresh-book coverage is not a zero-drawdown result.

## NO-leg settlement attribution

This is fill-level attribution; it excludes YES hedges, merges and cash recycling.

| window | scenario | band | settled PnL | ROI | unresolved cost |
|---|---|---|---:|---:|---:|
| development | core_080_090_q3 | 0.80-0.90 | 66.4640 | 6.45% | 0.0000 |
| development | core_080_090_q3 | 0.90-0.95 | 35.6439 | 11.11% | 0.0000 |
| development | core_080_090_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| development | dual_050_090_q3 | 0.80-0.90 | 143.5233 | 7.98% | 0.0000 |
| development | dual_050_090_q3 | 0.90-0.95 | 35.6439 | 11.11% | 0.0000 |
| development | dual_050_090_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| validation | core_080_090_q3 | 0.80-0.90 | -21.1786 | -2.37% | 0.0000 |
| validation | core_080_090_q3 | 0.90-0.95 | -106.4018 | -33.30% | 0.0000 |
| validation | core_080_090_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| validation | dual_050_090_q3 | 0.80-0.90 | 62.8413 | 3.54% | 0.0000 |
| validation | dual_050_090_q3 | 0.90-0.95 | -115.9218 | -33.21% | 0.0000 |
| validation | dual_050_090_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| latest | core_080_090_q3 | 0.80-0.90 | 42.3061 | 5.42% | 0.0000 |
| latest | core_080_090_q3 | 0.90-0.95 | 34.3792 | 6.56% | 0.0000 |
| latest | core_080_090_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| latest | dual_050_090_q3 | 0.80-0.90 | 117.4001 | 10.63% | 54.3549 |
| latest | dual_050_090_q3 | 0.90-0.95 | 28.0792 | 5.30% | 0.0000 |
| latest | dual_050_090_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |

## Decision rule

- Reject a scenario if net PnL is negative or settlement coverage is incomplete.
- Prefer the simpler core band when a layered variant does not add robust net PnL at 3x queue stress.
- These are historical replays on local tape, not a forward sample.
