# Target first-leg NO bands (2026-10-28)

## Question

Does the target's own first-leg NO 0.80-0.90 band earn through pair lock, or through residual/settlement like our low85 carry?  The first-leg price is observable before completion, so this is a cleaner comparison than looking only at the target's aggregate P&L.

## Bands

| band | n | paired | shares | total | edge | pair lock | residual | residual/sh | days+ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no_080_090 | 257 | 221 | 36,458 | +629.2 | +1.73c | +33.4 | +595.8 | +1.63c | 7/9 |
| no_080_085 | 101 | 89 | 16,004 | +177.9 | +1.11c | -24.1 | +201.9 | +1.26c | 7/9 |
| no_085_090 | 156 | 132 | 20,454 | +451.3 | +2.21c | +57.5 | +393.9 | +1.93c | 7/9 |
| no_090_100 | 486 | 207 | 38,300 | +712.6 | +1.86c | -226.0 | +938.6 | +2.45c | 8/9 |
| no_050_070 | 313 | 293 | 47,628 | -756.0 | -1.59c | +374.0 | -1,130.0 | -2.37c | 3/9 |
| no_080_090_paired | 221 | 221 | 35,240 | +610.2 | +1.73c | +33.4 | +576.7 | +1.64c | 7/9 |
| no_080_090_unpaired | 36 | 0 | 1,218 | +19.0 | +1.56c | +0.0 | +19.0 | +1.56c | 6/8 |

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

- The target's own NO 0.80-0.90 first-leg band is positive overall, and almost all of it is residual rather than pair lock.
- The target's NO 0.50-0.70 band has positive pair lock but negative residual, and is negative overall.  More merge in that band did not make it safe.
- This supports the current low85 carry direction.  It does not prove that our fill rate, queue position, or settlement coverage matches the target; those still need forward paper fills.

## Caveats

- Activity windows are selected 24h samples, not a continuous wallet ledger.
- Pair lock and residual are economic attributions using VWAPs; the target did not necessarily plan the residual as a separate bet.
- The eight windows overlap only through the shared 12:00Z boundary; conditions are deduplicated by conditionId upstream, and the boundary produces nine UTC first-trade dates.
