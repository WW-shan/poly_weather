# Target first-leg NO bands (2026-10-28)

## Question

Does the target's own first-leg NO 0.80-0.90 band earn through pair lock, or through residual/settlement like our low85 carry?  The first-leg price is observable before completion, so this is a cleaner comparison than looking only at the target's aggregate P&L.

Source: `65 activity files`; mode: `activity`.

## Bands

| band | n | paired | shares | total | edge | pair lock | residual | residual/sh | months+ | days+ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no_080_090 | 2,772 | 1,432 | 265,967 | +4,537.3 | +1.71c | +144.1 | +4,393.2 | +1.65c | 6/6 | 69/90 |
| no_080_085 | 1,243 | 671 | 124,994 | +442.9 | +0.35c | +8.6 | +434.4 | +0.35c | 4/6 | 57/89 |
| no_085_090 | 1,529 | 761 | 140,973 | +4,094.4 | +2.90c | +135.5 | +3,958.8 | +2.81c | 6/6 | 64/82 |
| no_090_100 | 4,821 | 1,147 | 267,262 | +3,995.0 | +1.49c | -435.2 | +4,430.2 | +1.66c | 5/5 | 66/81 |
| no_050_070 | 3,066 | 2,101 | 328,579 | +2,381.4 | +0.72c | +2,273.0 | +108.4 | +0.03c | 5/6 | 45/84 |
| no_080_090_paired | 1,432 | 1,432 | 207,833 | +2,176.3 | +1.05c | +144.1 | +2,032.2 | +0.98c | 4/5 | 43/74 |
| no_080_090_unpaired | 1,340 | 0 | 58,134 | +2,360.9 | +4.06c | +0.0 | +2,360.9 | +4.06c | 6/6 | 70/89 |

## All first-side rows

| conditions | events | shares | total | pair lock | residual | edge |
|---:|---:|---:|---:|---:|---:|---:|
| 21,519 | 5,030 | 1,894,375 | +19,321.8 | +8,861.0 | +10,460.7 | +1.02c |

This reconciliation row matches the canonical `target_activity_econ.py` total/pair-lock/residual for the same 65 24h windows; the band tables above are subsets of it.

## Event-cluster bootstrap

| band | metric | observed | 95% CI | negative paths |
|---|---|---:|---:|---:|
| no_080_090 | total | +4,537.3 | [+2,314.6, +6,640.0] | 0.0% |
| no_080_090 | residual | +4,393.2 | [+2,205.1, +6,449.7] | 0.0% |
| no_080_085 | total | +442.9 | [-1,301.7, +2,112.1] | 30.6% |
| no_080_085 | residual | +434.4 | [-1,280.9, +2,072.0] | 30.5% |
| no_085_090 | total | +4,094.4 | [+2,825.8, +5,356.3] | 0.0% |
| no_085_090 | residual | +3,958.8 | [+2,731.9, +5,185.1] | 0.0% |
| no_090_100 | total | +3,995.0 | [+2,229.2, +5,649.8] | 0.0% |
| no_090_100 | residual | +4,430.2 | [+2,648.8, +6,134.6] | 0.0% |
| no_050_070 | total | +2,381.4 | [-302.1, +5,043.3] | 3.9% |
| no_050_070 | residual | +108.4 | [-2,579.6, +2,763.4] | 46.8% |
| no_080_090_paired | total | +2,176.3 | [+448.1, +3,884.0] | 0.6% |
| no_080_090_paired | residual | +2,032.2 | [+363.7, +3,697.7] | 0.8% |
| no_080_090_unpaired | total | +2,360.9 | [+1,066.3, +3,581.7] | 0.0% |
| no_080_090_unpaired | residual | +2,360.9 | [+1,066.3, +3,581.7] | 0.0% |

## Read

- no_080_090: total +4,537.3, edge +1.71c, pair lock +144.1, residual +4,393.2, positive months 6/6.
- no_050_070: total +2,381.4, edge +0.72c, pair lock +2,273.0, residual +108.4, positive months 5/6.
- no_090_100: total +3,995.0, edge +1.49c, pair lock -435.2, residual +4,430.2, positive months 5/5.
- Across all 24h windows, NO 0.50-0.70 can be positive, but its unit edge is lower and its monthly/CI stability is weaker than NO 0.80-0.90; pair lock is doing most of the work.
- The target's leg-level sleeve prior is higher than its condition-level total: YES completion/pair lock consumes part of the leg edge.  This supports keeping completion small and judging the strategy on total P&L, not merge ratio alone.

## Caveats

- All selected 24h activity windows are sampled, not a continuous wallet ledger.
- A position that starts before or continues after a sampled window can be truncated; the condition-level aggregation is the same as target_activity_econ, but it is still not a complete wallet tape.
- Pair lock and residual are economic attributions using VWAPs; the target did not necessarily plan the residual as a separate bet.
- Only exact 0/1 outcomes are used; unresolved conditions are excluded rather than marked.
