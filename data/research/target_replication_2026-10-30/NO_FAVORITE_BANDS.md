# Target first-leg NO bands (2026-10-28)

## Question

Does the target's own first-leg NO 0.80-0.90 band earn through pair lock, or through residual/settlement like our low85 carry?  The first-leg price is observable before completion, so this is a cleaner comparison than looking only at the target's aggregate P&L.

Source: `65 activity files`; mode: `activity`.

## Bands

| band | n | paired | shares | total | edge | pair lock | residual | residual/sh | months+ | days+ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no_080_090 | 2,727 | 1,440 | 265,698 | +4,458.5 | +1.68c | +148.7 | +4,309.7 | +1.62c | 5/5 | 67/88 |
| no_080_085 | 1,227 | 676 | 125,201 | +373.3 | +0.30c | +14.1 | +359.1 | +0.29c | 3/5 | 55/88 |
| no_085_090 | 1,500 | 764 | 140,497 | +4,085.2 | +2.91c | +134.6 | +3,950.6 | +2.81c | 5/5 | 64/81 |
| no_090_100 | 4,815 | 1,150 | 267,719 | +4,008.3 | +1.50c | -426.1 | +4,434.4 | +1.66c | 5/5 | 63/78 |
| no_050_070 | 3,058 | 2,100 | 328,565 | +2,384.6 | +0.73c | +2,271.7 | +113.0 | +0.03c | 5/6 | 44/83 |
| no_080_090_paired | 1,440 | 1,440 | 208,710 | +2,186.3 | +1.05c | +148.7 | +2,037.6 | +0.98c | 4/5 | 42/73 |
| no_080_090_unpaired | 1,287 | 0 | 56,988 | +2,272.1 | +3.99c | +0.0 | +2,272.1 | +3.99c | 5/5 | 68/87 |

## All first-side rows

| conditions | events | shares | total | pair lock | residual | edge |
|---:|---:|---:|---:|---:|---:|---:|
| 21,389 | 4,951 | 1,895,832 | +18,814.9 | +8,872.0 | +9,942.9 | +0.99c |

This reconciliation row matches the canonical `target_activity_econ.py` total/pair-lock/residual for the same 65 24h windows; the band tables above are subsets of it.

## Event-cluster bootstrap

| band | metric | observed | 95% CI | negative paths |
|---|---|---:|---:|---:|
| no_080_090 | total | +4,458.5 | [+2,299.3, +6,527.5] | 0.0% |
| no_080_090 | residual | +4,309.7 | [+2,176.2, +6,338.5] | 0.0% |
| no_080_085 | total | +373.3 | [-1,378.7, +2,028.7] | 33.4% |
| no_080_085 | residual | +359.1 | [-1,388.4, +1,983.5] | 33.5% |
| no_085_090 | total | +4,085.2 | [+2,794.1, +5,295.4] | 0.0% |
| no_085_090 | residual | +3,950.6 | [+2,691.9, +5,121.0] | 0.0% |
| no_090_100 | total | +4,008.3 | [+2,310.6, +5,615.3] | 0.0% |
| no_090_100 | residual | +4,434.4 | [+2,683.3, +6,069.5] | 0.0% |
| no_050_070 | total | +2,384.6 | [-231.7, +5,108.5] | 3.7% |
| no_050_070 | residual | +113.0 | [-2,483.0, +2,771.7] | 46.3% |
| no_080_090_paired | total | +2,186.3 | [+484.2, +3,870.8] | 0.8% |
| no_080_090_paired | residual | +2,037.6 | [+381.5, +3,626.9] | 1.0% |
| no_080_090_unpaired | total | +2,272.1 | [+989.6, +3,509.1] | 0.1% |
| no_080_090_unpaired | residual | +2,272.1 | [+989.6, +3,509.1] | 0.1% |

## Read

- no_080_090: total +4,458.5, edge +1.68c, pair lock +148.7, residual +4,309.7, positive months 5/5.
- no_050_070: total +2,384.6, edge +0.73c, pair lock +2,271.7, residual +113.0, positive months 5/6.
- no_090_100: total +4,008.3, edge +1.50c, pair lock -426.1, residual +4,434.4, positive months 5/5.
- Across all 24h windows, NO 0.50-0.70 can be positive, but its unit edge is lower and its monthly/CI stability is weaker than NO 0.80-0.90; pair lock is doing most of the work.
- The target's leg-level sleeve prior is higher than its condition-level total: YES completion/pair lock consumes part of the leg edge.  This supports keeping completion small and judging the strategy on total P&L, not merge ratio alone.

## Caveats

- All selected 24h activity windows are sampled, not a continuous wallet ledger.
- A position that starts before or continues after a sampled window can be truncated; the condition-level aggregation is the same as target_activity_econ, but it is still not a complete wallet tape.
- Pair lock and residual are economic attributions using VWAPs; the target did not necessarily plan the residual as a separate bet.
- Only exact 0/1 outcomes are used; unresolved conditions are excluded rather than marked.
