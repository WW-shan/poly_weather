# Target-like YES 0.30–0.50 sleeve: merge/edge control (2026-10-28)

## Question

The target's 9-window activity sample shows that its best first-leg bands are
not the broad cheap-YES band alone:

- YES 0.05–0.10: +$420.3 / 2.04c
- YES 0.10–0.20: +$178.8 / 0.76c
- YES 0.30–0.50: +$430.7 / 1.30c
- YES 0.50–0.70: -$240.2 / -3.83c

The previous broad sleeve (0.10–0.50) increased merge but also increased
unpaired YES and residual losses.  This experiment isolates the target's
positive mid-cheap band: **YES 0.30–0.50 only**, 5 shares, 24–48h,
pair-completion at cap 2c.  The low85 NO sleeve and q sleeve are unchanged
from `b250_atcap3c`.

## Configuration

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Frozen final resolution: `data/research/_frozen/resolution_20261026T2042Z/`
- 30s cycle, 2× and 4× FIFO, fresh book age 300s, weather gate on,
  paper arrival filter on, sweep dedup on.
- q: 200 shares, 0.80–0.95, 3–12h, premium 67 @0.90, tail 5 @0.92.
- low: 250 shares, 0.80–0.85, 24–48h, min edge 3c, at-cap 3c.
- yes: 5 shares, 0.30–0.50, 24–48h, min edge 1c, at-cap 2c.
- Exposure $7,500, event cap $500, max quotes 300.

## Clean-six result

2× FIFO:

| window | total | merge | settle | merged | buy | resid YES | resid NO | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b15 | +$376.97 | +$11.53 | +$365.44 | 275.31 | 2,930.61 | 143.50 | 2,236.48 | $647.44 |
| b16 | +$269.02 | +$14.50 | +$254.53 | 371.23 | 5,063.78 | 145.04 | 4,176.28 | $833.55 |
| b18 | +$284.29 | +$5.06 | +$279.23 | 131.72 | 3,137.26 | 97.36 | 2,776.47 | $761.73 |
| b19 | +$133.14 | +$4.21 | +$128.94 | 107.92 | 2,959.78 | 170.91 | 2,573.03 | $971.73 |
| b20 | +$398.81 | +$15.59 | +$383.22 | 293.91 | 3,368.36 | 115.67 | 2,664.87 | $570.07 |
| b21 | -$87.68 | +$3.86 | -$91.55 | 87.15 | 3,120.27 | 79.67 | 2,866.30 | $466.39 |
| **total** | **+$1,374.55** | **+$54.74** | **+$1,319.81** | **1,267.23** | **20,580.06** | **752.17** | **17,293.43** | **$971.73** |

Unit edge **6.679c**, 5/6 positive windows.  Compare:

| variant | total | merge | edge | maxDD |
|---|---:|---:|---:|---:|
| low85 at-cap 3c | +$1,359.66 | +$37.74 | 7.063c | $1,128.10 |
| yes24 at-cap 3c | +$1,414.87 | +$41.18 | 7.250c | $1,003.36 |
| broad 0.10–0.50 at-cap 2c | +$1,386.61 | +$62.77 | 6.438c | $945.41 |
| **yes 0.30–0.50 at-cap 2c** | **+$1,374.55** | **+$54.74** | **6.679c** | **$971.73** |

The new band is a middle point: more merge than low85/yes24, less residual
YES than broad, and lower maxDD than low85/yes24.  But the total gain over
low85 is only **+$14.89**; paired-window t is 0.21 and the 95% CI crosses
zero.  It is not a proven upgrade.

4× FIFO:

| window | total | merge | settle | merged | buy | resid YES | resid NO | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b15 | +$312.25 | +$7.93 | +$304.32 | 207.67 | 2,349.67 | 92.45 | 1,841.87 | $548.89 |
| b16 | +$328.69 | +$7.37 | +$321.32 | 188.37 | 3,808.55 | 77.95 | 3,353.87 | $648.82 |
| b18 | +$179.25 | +$2.62 | +$176.63 | 66.38 | 1,968.62 | 47.88 | 1,787.98 | $540.62 |
| b19 | +$40.72 | +$2.92 | +$37.80 | 76.00 | 1,926.03 | 91.77 | 1,682.26 | $671.58 |
| b20 | +$178.92 | +$9.38 | +$169.54 | 165.38 | 1,570.92 | 94.95 | 1,145.21 | $203.81 |
| b21 | +$14.02 | +$1.65 | +$12.37 | 40.00 | 2,581.64 | 51.48 | 2,450.16 | $396.01 |
| **total** | **+$1,053.85** | **+$31.87** | **+$1,021.98** | **743.80** | **14,205.42** | **456.47** | **12,261.35** | **$671.58** |

4× unit edge **7.419c**, 6/6 positive.  It is essentially tied with yes24
4× (+$1,061.17) and broad 4× (+$1,055.39), while maxDD is between them.
Again: no dominance, only a different merge/residual mix.

## Out-of-sample b22–b24

These windows were not used to choose the 0.30–0.50 band.  b22/b23 have
full/near-full settlement coverage; b24 is only 27.1% covered and is shown
for completeness, not as a decisive sample.

| window | low85 total | new total | low85 merge | new merge | low85 maxDD | new maxDD | new coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| b22 | +$125.15 | +$69.07 | +$0.26 | +$2.50 | $314.17 | $308.25 | 1.0000 |
| b23 | +$247.83 | +$234.74 | +$6.52 | +$10.47 | $720.85 | $699.50 | 0.9939 |
| b24 (partial) | -$212.37 | -$209.48 | +$2.55 | +$5.01 | $708.25 | $700.66 | 0.2712 |

Primary OOS b22+b23:

| variant | total | buy | edge | merge | maxDD |
|---|---:|---:|---:|---:|---:|
| low85 at-cap 3c | **+$372.98** | $4,424.74 | **8.429c** | +$6.78 | $720.85 |
| yes 0.30–0.50 at-cap 2c | **+$303.81** | $4,602.98 | **6.600c** | **+$12.97** | $699.50 |

The new band more than doubles merge P&L but loses **-$69.17** total and
**-1.83c** unit edge.  This is the same failure mode as broad: more merge is
not enough when it dilutes the residual edge.  b24 is not decisive because
only 27.1% of its due cost had a definite winner at the frozen cutoff.

Main-candidate 4× OOS (b22+b23): low85 at-cap 3c is **+$292.79** on
$2,824.90 buy, **10.365c** unit edge, maxDD **$449.76**, 2/2 positive.
The 4× queue reduces absolute P&L versus 2× (+$372.98) but raises unit edge;
the main candidate does not flip negative under the pessimistic queue.

## Dose controls

b15 single-window controls:

| variant | total | merge | merged | resid YES | maxDD |
|---|---:|---:|---:|---:|---:|
| at-cap 2c, init edge 1c | +$376.97 | +$11.53 | 275.31 | 143.50 | $647.44 |
| at-cap 3c, init edge 1c | +$379.02 | +$11.57 | 272.36 | 146.45 | $647.39 |
| at-cap 2c, init edge 2c | +$367.93 | +$10.57 | 257.36 | 121.45 | $651.51 |

The 3c completion price is economically identical to 2c; raising the
initiation edge to 2c reduces total and merge.  Do not add either as a new
gate.  The 2c/1c version is the simplest and closest to the target's observed
pair-cost median (~0.98).

## Audit

- Frozen tape + final resolution hashes/bytes: **12/12 OK**.
- New payloads audited with `audit_replay.py`: **22/22, 0 errors**
  (6 clean-six 2×, 6 clean-six 4×, 2 b15 dose controls, 6 OOS 2×, 2 OOS 4×).
- `settlement_coverage=1.0` and `unknown_cost=0` for all clean-six payloads;
  b22/b23 OOS coverage 1.0/0.9939; b24 0.2712 is explicitly marked partial.
- Full test suite was not changed by this experiment; no strategy code was
  modified.

## Decision

**Not promoted.**  Keep `low85 at-cap 3c` as the main candidate.  The
0.30–0.50 YES sleeve is a useful negative control: it produces the desired
merge increase and a lower maxDD, but it does not improve total or unit edge
out of sample.  Do not register it as a live profile or a new paper arm.

The remaining research direction is still completion quality and naked-leg
control, not a higher merged/buy ratio.
