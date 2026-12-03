# Historical strategy backtest

- run: `strategy_lab_20261119T173006Z`
- status: **partial**
- forward wait: **none**
- completed: 0 / 6

| window | scenario | status | fills | fresh YES | net PnL | ROI | mark DD | last-mid DD | settle coverage | stale cost |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| development | core_080_090_q3 | failed |  |  |  |  |  |  |  |  |  |
| development | dual_050_090_q3 | failed |  |  |  |  |  |  |  |  |  |
| validation | core_080_090_q3 | failed |  |  |  |  |  |  |  |  |  |
| validation | dual_050_090_q3 | failed |  |  |  |  |  |  |  |  |  |
| latest | core_080_090_q3 | failed |  |  |  |  |  |  |  |  |  |
| latest | dual_050_090_q3 | failed |  |  |  |  |  |  |  |  |  |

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
- Reject a replay when fresh-book coverage is below 95%, or when stale/missing-book cost is nonzero.
- Prefer the simpler core band when a layered variant does not add robust net PnL at 3x queue stress.
- These are historical replays on local tape, not a forward sample.
