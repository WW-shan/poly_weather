# Historical strategy backtest

- run: `strategy_lab_20261122T012746Z`
- status: **partial**
- forward wait: **none**
- completed: 0 / 5

| window | scenario | status | fills | fresh YES | net PnL | ROI | mark DD | last-mid DD | settle coverage | stale cost |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| d45 | core_080_090_q1 | failed |  |  |  |  |  |  |  |  |  |
| d45 | core_080_090_q3 | failed |  |  |  |  |  |  |  |  |  |
| d45 | layered_080_095_q1 | failed |  |  |  |  |  |  |  |  |  |
| d45 | layered_080_095_q3 | failed |  |  |  |  |  |  |  |  |  |
| d45 | layered_no_pair_q3 | failed |  |  |  |  |  |  |  |  |  |

Mark drawdown uses recorded book marks. The `last-mid DD` and `stale cost` columns expose mark uncertainty; a low fresh-book coverage is not a zero-drawdown result.

## NO-leg settlement attribution

This is fill-level attribution; it excludes YES hedges, merges and cash recycling.

| window | scenario | band | settled PnL | ROI | unresolved cost |
|---|---|---|---:|---:|---:|

## Decision rule

- Reject a scenario if net PnL is negative or settlement coverage is below 99%.
- Reject a replay when fresh-book coverage is below 95%, or when stale/missing-book cost is nonzero.
- Reject a replay unless server timestamps, non-synthetic full L2, per-fill depth, fees, and exact L2 session coverage all pass.
- Prefer the simpler core band when a layered variant does not add robust net PnL at 3x queue stress.
- These are historical replays on local tape, not a forward sample.
