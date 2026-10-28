# Target first-leg NO bands (2026-10-28)

## Question

Does the target's own first-leg NO 0.80-0.90 band earn through pair lock, or through residual/settlement like our low85 carry?  The first-leg price is observable before completion, so this is a cleaner comparison than looking only at the target's aggregate P&L.

Source: `data/research/end_horizon/target_pair_selection_8w_2026-10-27.json`; mode: `selection_json`.

## Bands

| band | n | paired | shares | total | edge | pair lock | residual | residual/sh | months+ | days+ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no_080_090 | 257 | 221 | 36,458 | +629.2 | +1.73c | +33.4 | +595.8 | +1.63c | 1/1 | 7/9 |
| no_080_085 | 101 | 89 | 16,004 | +177.9 | +1.11c | -24.1 | +201.9 | +1.26c | 1/1 | 7/9 |
| no_085_090 | 156 | 132 | 20,454 | +451.3 | +2.21c | +57.5 | +393.9 | +1.93c | 1/1 | 7/9 |
| no_090_100 | 486 | 207 | 38,300 | +712.6 | +1.86c | -226.0 | +938.6 | +2.45c | 1/1 | 8/9 |
| no_050_070 | 313 | 293 | 47,628 | -756.0 | -1.59c | +374.0 | -1,130.0 | -2.37c | 0/1 | 3/9 |
| no_080_090_paired | 221 | 221 | 35,240 | +610.2 | +1.73c | +33.4 | +576.7 | +1.64c | 1/1 | 7/9 |
| no_080_090_unpaired | 36 | 0 | 1,218 | +19.0 | +1.56c | +0.0 | +19.0 | +1.56c | 1/1 | 6/8 |

## All first-side rows

| conditions | events | shares | total | pair lock | residual | edge |
|---:|---:|---:|---:|---:|---:|---:|
| 2,447 | 466 | 304,881 | +1,296.5 | +1,409.4 | -112.9 | +0.43c |

## Event-cluster bootstrap

| band | metric | observed | 95% CI | negative paths |
|---|---|---:|---:|---:|
| no_080_090 | total | +629.2 | [+38.4, +1,193.8] | 1.7% |
| no_080_090 | residual | +595.8 | [+24.8, +1,150.9] | 2.0% |
| no_080_085 | total | +177.9 | [-218.0, +549.3] | 18.2% |
| no_080_085 | residual | +201.9 | [-187.5, +568.6] | 14.9% |
| no_085_090 | total | +451.3 | [+9.9, +862.4] | 2.2% |
| no_085_090 | residual | +393.9 | [-27.8, +791.7] | 3.3% |
| no_090_100 | total | +712.6 | [+340.0, +1,084.1] | 0.0% |
| no_090_100 | residual | +938.6 | [+422.0, +1,652.0] | 0.0% |
| no_050_070 | total | -756.0 | [-1,501.8, -7.3] | 97.6% |
| no_050_070 | residual | -1,130.0 | [-1,859.6, -388.0] | 99.9% |
| no_080_090_paired | total | +610.2 | [+49.3, +1,136.6] | 1.8% |
| no_080_090_paired | residual | +576.7 | [+31.0, +1,090.7] | 2.0% |
| no_080_090_unpaired | total | +19.0 | [-154.8, +148.3] | 37.3% |
| no_080_090_unpaired | residual | +19.0 | [-154.8, +148.3] | 37.3% |

## Read

- no_080_090: total +629.2, edge +1.73c, pair lock +33.4, residual +595.8, positive months 1/1.
- no_050_070: total -756.0, edge -1.59c, pair lock +374.0, residual -1,130.0, positive months 0/1.
- no_090_100: total +712.6, edge +1.86c, pair lock -226.0, residual +938.6, positive months 1/1.
- In this 8-window sample, NO 0.50-0.70 has positive pair lock but the residual is negative and the total is negative; see the all-24h follow-up before generalizing.
- The target's leg-level sleeve prior is higher than its condition-level total: YES completion/pair lock consumes part of the leg edge.  This supports keeping completion small and judging the strategy on total P&L, not merge ratio alone.

## All-24h follow-up

This table is the recent 8-window sample.  The same first-leg analysis over all 65 `*_24h.jsonl` windows is in `target_activity_band_2026-10-28/`; it changes the sign of the 0.50-0.70 band and is the primary merge-vs-edge comparison.

## Caveats

- Activity windows are selected 24h samples, not a continuous wallet ledger.
- Pair lock and residual are economic attributions using VWAPs; the target did not necessarily plan the residual as a separate bet.
- The eight windows overlap only through the shared 12:00Z boundary; conditions are deduplicated by conditionId upstream, and the boundary produces nine UTC first-trade dates.
