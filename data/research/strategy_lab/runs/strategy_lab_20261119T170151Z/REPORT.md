# Historical strategy backtest

- run: `strategy_lab_20261119T170151Z`
- status: **complete**
- forward wait: **none**
- completed: 2 / 2

| window | scenario | status | fills | fresh YES | net PnL | ROI | mark DD | last-mid DD | settle coverage | stale cost |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| development | core_080_090_q3 | complete | 163 | 0 | 70.3985 | 5.0709% | 405.8382 | 55.4685 | 100.00% | 1024.8190 |
| validation | core_080_090_q3 | complete | 159 | 0 | -126.0101 | -10.1622% | 418.1991 | 150.0648 | 100.00% | 1006.6713 |

Mark drawdown uses recorded book marks. The `last-mid DD` and `stale cost` columns expose mark uncertainty; a low fresh-book coverage is not a zero-drawdown result.

## NO-leg settlement attribution

This is fill-level attribution; it excludes YES hedges, merges and cash recycling.

| window | scenario | band | settled PnL | ROI | unresolved cost |
|---|---|---|---:|---:|---:|
| development | core_080_090_q3 | 0.80-0.90 | 66.4640 | 6.45% | 0.0000 |
| development | core_080_090_q3 | 0.90-0.95 | 35.6439 | 11.11% | 0.0000 |
| development | core_080_090_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| validation | core_080_090_q3 | 0.80-0.90 | -21.1786 | -2.37% | 0.0000 |
| validation | core_080_090_q3 | 0.90-0.95 | -106.4018 | -33.30% | 0.0000 |
| validation | core_080_090_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |

## Decision rule

- Reject a scenario if net PnL is negative or settlement coverage is incomplete.
- Prefer the simpler core band when a layered variant does not add robust net PnL at 3x queue stress.
- These are historical replays on local tape, not a forward sample.
