# Pair-completion hold delay (2026-10-28)

## Question

The target address's paired conditions have a median first-leg-to-second-leg
delay of several hours, and its `6-12h` bucket is profitable in the activity
sample.  Does requiring our low sleeve to hold a leg for 3h or 6h before
completing the opposite side improve the frozen `b250_atcap3c` strategy?

This is a single-parameter experiment.  Only
`low.pair_complete_min_hold_hours` changes; every other field is the frozen
at-cap configuration.  The delay is the age of the held leg, not the delay
from entering the market.

## Inputs

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Frozen resolution: `data/research/_frozen/resolution_20261026T2042Z/`
- Settlement cutoff: `2026-10-26T20:42:00Z`
- Clean-six: `b15,b16,b18,b19,b20,b21`
- OOS: `b22,b23`
- Baseline 2x: `merge_edge_atcap_2026-10-27/raw/atcap3c/`
- Baseline 4x: `merge_edge_atcap_2026-10-27/raw/q4_atcap3c/`

## Clean-six, 2x FIFO

| variant | total | edge | merged | merge/buy | merge P&L | maxDD | resid NO |
|---|---:|---:|---:|---:|---:|---:|---:|
| no delay (baseline) | +$1,359.66 | 7.063c | 926.60 | 4.81% | +$37.74 | $1,128.10 | 17,310.51 |
| hold 3h | +$1,402.96 | 7.450c | 856.46 | 4.55% | +$35.00 | $1,022.12 | 17,026.43 |
| hold 6h | +$1,295.62 | 7.204c | 702.14 | 3.90% | +$26.38 | $968.90 | 16,488.03 |

The 3h point adds **+$43.30** in clean-six, but only **3/6** windows are
positive and the paired 95% t-CI is **[-$27.38, +$41.81]**.  The 6h point is
**-$64.05** versus baseline.  More delay reduces merge volume and residual NO,
but it does not improve the total consistently.

## Out-of-sample b22+b23

| variant | total | edge | merged | merge P&L | maxDD | resid NO |
|---|---:|---:|---:|---:|---:|---:|
| no delay (baseline) | +$372.98 | 8.429c | 163.54 | +$6.78 | $720.85 | 4,082.71 |
| hold 3h | +$340.50 | 8.216c | 154.47 | +$7.39 | $736.68 | 3,827.22 |
| hold 6h | +$341.25 | 8.265c | 142.42 | +$5.83 | $736.68 | 3,839.27 |

Both delay variants lose **about $32** out of sample.  The 3h clean-six gain
does not survive the two unselected OOS windows.

## 4x FIFO stress

| variant | clean-six total | clean-six edge | OOS total | OOS edge |
|---|---:|---:|---:|---:|
| no delay (baseline) | +$1,052.34 | 7.835c | +$292.79 | 10.365c |
| hold 3h | +$1,041.27 | 8.084c | +$254.73 | 9.992c |

The 3h delay is **-$11.08** in clean-six and **-$38.06** in OOS at 4x.
It raises unit edge slightly but loses absolute P&L and capacity.  The 6h
variant was rejected at 2x and was not expanded.

## Target delay is not a control variable

`target_pair_selection_8w_2026-10-27.json` buckets paired conditions by the
time from first fill to second fill:

| target delay | total | pair lock | residual |
|---|---:|---:|---:|
| 0-15m | +$248.01 | +$35.24 | +$212.77 |
| 3-6h | +$399.00 | +$185.10 | +$213.90 |
| 6-12h | +$583.46 | +$472.18 | +$111.28 |
| 12h+ | -$121.80 | +$208.80 | -$330.59 |

Those buckets condition on the target's own completed pairs, book coverage,
selection and queue position.  They are not the result of mechanically
delaying a completion order.  The target's `pc<=1` bucket is
**+$3,445.63**, while `pc>1` is **-$2,123.53**; our at-cap rule already
requires pair cost <= `1 - 3c`, so "only do pc<=1" is not a new edge.

## Audit and decision

All 24 new payloads pass `audit_replay.py` with the frozen books, prints,
universe, resolution sidecar and settlement cache: **24/24 OK, 0 errors**.

**Decision: do not add a completion hold delay.  Keep
`low.pair_complete_min_hold_hours = null` (no delay) for `b250_atcap3c`.**
The target's 6-12h profitability is not transferable as a timer; it is the
outcome of selection and completion quality.  Do not register a new paper
arm or change the running PID 73832 from this experiment.

Raw payloads: `raw/`; machine-readable aggregates: `summary.json`; audit
logs: `audit_hold3.log`, `audit_hold6.log`, `audit_hold3_4x.log`.
