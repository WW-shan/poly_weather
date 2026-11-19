# Historical strategy backtest

- run: `strategy_lab_20261119T165039Z`
- status: **complete**
- forward wait: **none**
- completed: 5 / 5

| window | scenario | status | fills | fresh YES | net PnL | ROI | mark DD | last-mid DD | settle coverage | stale cost |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| latest | core_080_090_q1 | complete | 389 | 0 | 76.3046 | 2.2579% | 807.6160 | 324.8275 | 99.17% | 2122.7426 |
| latest | core_080_090_q3 | complete | 195 | 0 | 96.4479 | 7.0947% | 298.9933 | 139.3423 | 100.00% | 793.0286 |
| latest | layered_080_095_q1 | complete | 939 | 0 | -26.2693 | -0.2426% | 2799.7072 | 1150.1849 | 99.53% | 5646.2181 |
| latest | layered_080_095_q3 | complete | 577 | 0 | -29.3050 | -0.4193% | 1966.4078 | 1052.3904 | 100.00% | 3653.7892 |
| latest | layered_no_pair_q3 | complete | 377 | 0 | -50.2254 | -0.7975% | 2604.3752 | 1208.4334 | 100.00% | 4389.8807 |

Mark drawdown uses recorded book marks. The `last-mid DD` and `stale cost` columns expose mark uncertainty; a low fresh-book coverage is not a zero-drawdown result.

## NO-leg settlement attribution

This is fill-level attribution; it excludes YES hedges, merges and cash recycling.

| window | scenario | band | settled PnL | ROI | unresolved cost |
|---|---|---|---:|---:|---:|
| latest | core_080_090_q1 | 0.80-0.90 | 15.2278 | 0.66% | 15.8576 |
| latest | core_080_090_q1 | 0.90-0.95 | 1.0287 | 0.11% | 4.5000 |
| latest | core_080_090_q1 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| latest | core_080_090_q3 | 0.80-0.90 | 42.3061 | 5.42% | 0.0000 |
| latest | core_080_090_q3 | 0.90-0.95 | 34.3792 | 6.56% | 0.0000 |
| latest | core_080_090_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| latest | layered_080_095_q1 | 0.80-0.90 | -109.1048 | -6.90% | 15.8576 |
| latest | layered_080_095_q1 | 0.90-0.95 | 22.2796 | 0.25% | 18.2000 |
| latest | layered_080_095_q1 | >0.95 | -12.3630 | -100.00% | 0.0000 |
| latest | layered_080_095_q3 | 0.80-0.90 | 25.3091 | 3.89% | 0.0000 |
| latest | layered_080_095_q3 | 0.90-0.95 | -32.8388 | -0.53% | 0.0000 |
| latest | layered_080_095_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |
| latest | layered_no_pair_q3 | 0.80-0.90 | 23.3542 | 3.66% | 0.0000 |
| latest | layered_no_pair_q3 | 0.90-0.95 | -74.0525 | -1.31% | 0.0000 |
| latest | layered_no_pair_q3 | >0.95 | 0.0000 | 0.00% | 0.0000 |

## Decision rule

- Reject a scenario if net PnL is negative or settlement coverage is incomplete.
- Prefer the simpler core band when a layered variant does not add robust net PnL at 3x queue stress.
- These are historical replays on local tape, not a forward sample.
