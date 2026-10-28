# NO-first 30-42h transfer test (2026-10-28)

## Question

The target address's NO-first conditions look much better when the first leg
is entered 30-42h before expiry than at 24-30h or 42-48h.  Is that a
transferable timing signal, or is it target-specific residual selection?

This is a single-variable test on the frozen `$5K` low85 at-cap 3c candidate:
only the low sleeve's entry window changes from 24-48h to 30-42h.  The q
sleeve, low price band, sizes, edge, at-cap completion, exposure/event caps,
queue stress, weather gate and settlement inputs are unchanged.

## Target descriptive check

Using the committed target 8-window condition file
(`target_pair_selection_8w_2026-10-27.json`), NO-first conditions by
hours-to-end:

| band | n | paired | completion | total | pair lock | residual |
|---|---:|---:|---:|---:|---:|---:|
| 24-30h | 137 | 88 | 64.2% | -$41.93 | +$89.86 | -$131.78 |
| 30-36h | 184 | 148 | 80.4% | +$267.50 | +$117.21 | +$150.29 |
| 36-42h | 304 | 244 | 80.3% | +$240.10 | +$72.68 | +$167.41 |
| 42-48h | 283 | 235 | 83.0% | -$436.29 | +$114.76 | -$551.06 |
| **30-42h** | **488** | **392** | **80.3%** | **+$507.59** | **+$189.89** | **+$317.70** |

The positive 30-42h point estimate is driven by residual P&L, not pair lock.
For the all-NO sample, pair lock is positive in every band; the difference
between bands is almost entirely residual.  An event-cluster bootstrap of the
30-42h total still has a 95% interval crossing zero, and the result is
concentrated in a small number of city-days.  The sign is stable to
leave-one-day-out, but that is not statistical significance.

More importantly for our strategy, the target's **NO 0.80-0.85** subset
(the actual low-sleeve band, including the 0.85 endpoint) does not show the
same pattern:

| band | n | paired | total | pair lock | residual |
|---|---:|---:|---:|---:|---:|
| 24-30h | 12 | 8 | +$22.61 | -$4.36 | +$26.97 |
| 30-36h | 16 | 15 | +$3.13 | +$19.20 | -$16.07 |
| 36-42h | 28 | 28 | -$12.98 | -$23.76 | +$10.79 |
| 42-48h | 37 | 34 | -$18.01 | -$10.68 | -$7.34 |
| **30-42h** | **44** | **43** | **-$9.84** | **-$4.56** | **-$5.28** |

The 30-42h signal is therefore not a low85 signal.  It is a description of
the target's own condition selection and residual outcomes.

Machine-readable detail: `target_robustness.json`.

## Replay design and control

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Supplemental settlement:
  `data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028/`
- Clean-six: `b15,b16,b18,b19,b20,b21`; OOS: `b22,b23`
- `$5,000` exposure, `$500` event cap, 300 quotes, 30s cycles, 300s book age
- q sleeve 3-12h, NO 0.80-0.95, sizes 200/67/5
- low sleeve 24-48h baseline vs 30-42h variant, NO 0.80-0.85, size 250,
  initiation edge 3c, at-cap completion 3c
- `--gate --settle-during --paper-arrival-filter --sweep-dedup`,
  `--mid-hist-mode cycle`, 2x/4x FIFO

The `b15` control with the original 24-48h window reproduces the archived
baseline exactly: 2x **+$359.684446101**, 4x **+$301.166883165**, including
the same fills and buy shares.  This rules out an input/config mismatch.

## Results

All values are USD except edge (cents per bought share) and maxDD (worst
last-mid window drawdown).

| scope | total | edge | fills | merge P&L | merge/buy | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| clean-six 2x baseline | +$1,324.15 | 6.954c | 638 | +$36.16 | 4.61% | $427.42 |
| clean-six 2x 30-42h | **+$543.53** | **4.089c** | 526 | +$19.12 | 4.20% | $427.42 |
| clean-six 4x baseline | +$1,021.47 | 7.745c | 367 | +$23.34 | 4.22% | $386.85 |
| clean-six 4x 30-42h | **+$311.76** | **3.507c** | 279 | +$9.02 | 2.94% | $386.85 |
| OOS 2x baseline | +$380.50 | 8.692c | 169 | +$6.56 | 3.47% | $130.49 |
| OOS 2x 30-42h | +$282.21 | **11.612c** | 131 | +$3.06 | 3.95% | $109.37 |
| OOS 4x baseline | +$300.83 | 10.574c | 97 | +$3.55 | 2.43% | $117.87 |
| OOS 4x 30-42h | +$204.01 | **12.807c** | 66 | +$0.82 | 1.58% | $90.19 |

The clean-six result is not a marginal loss.  Every window is worse at 2x
and every window is worse at 4x:

| window | clean 2x delta | clean 4x delta | OOS 2x delta | OOS 4x delta |
|---|---:|---:|---:|---:|
| b15 | -$153.23 | -$142.52 | — | — |
| b16 | -$12.12 | -$153.38 | — | — |
| b18 | -$296.09 | -$220.89 | — | — |
| b19 | -$28.08 | -$14.37 | — | — |
| b20 | -$189.67 | -$82.69 | — | — |
| b21 | -$101.43 | -$95.86 | — | — |
| b22 | — | — | -$25.38 | -$82.92 |
| b23 | — | — | -$72.91 | -$13.91 |

Paired clean-six deltas: 2x mean **-$130.10**, t=**-2.99**, 95% CI
**[-$241.94, -$18.27]**; 4x mean **-$118.28**, t=**-4.10**, 95% CI
**[-$192.37, -$44.20]**.  The OOS sample has only two windows, so its
interval is wide; both OOS windows are still negative in both queue stresses.

The OOS unit edge rises because the filter removes a lot of volume, not
because it improves the strategy: OOS fills fall from 169 to 131 at 2x and
from 97 to 66 at 4x, while total and merge P&L fall.  Clean-six edge and
merge both fall.  The worst clean-six drawdown is unchanged because the
binding b19/b21 paths are unaffected.

## Audit

`scripts/audit_replay.py` independently rebuilt fills, buys, merges,
settlement, marks, quote/tick causality and event caps against the frozen
tape and supplemental settlement cache:

**18/18 payloads OK, 0 errors** (`audit.json`, `audit.log`).  All payloads
have settlement coverage 1.0, zero unresolved cost and zero unknown
settlement cost.

## Decision

**Reject the 30-42h low-sleeve filter.  Keep 24-48h.**  The target's
30-42h NO-first result is residual-driven, is absent in our actual
0.80-0.85 band, and loses money when implemented as a single-variable
filter.  Do not add another time-window arm and do not change the running
paper/live configuration.

Main candidate remains **low85 at-cap 3c (`b250_atcap3c`)**.  The project
remains **NO-GO for real money and leverage**; the 72h/120h paper gates are
still the controlling evidence.
