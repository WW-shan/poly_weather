# Pair-completion hold delay (2026-10-28, corrected)

## Question

The target address's paired conditions have a median first-leg-to-second-leg
delay of several hours, and its `6-12h` bucket is profitable in the activity
sample.  Does requiring our low sleeve to hold a leg for 3h or 6h before
completing the opposite side improve the frozen `b250_atcap3c` strategy?

This is a single-parameter experiment.  Only
`low.pair_complete_min_hold_hours` changes; every other field is the frozen
at-cap configuration.  The delay is the age of the held leg, not the delay
from entering the market.

## Important data correction

The first run of this experiment used the script defaults
`data/weather/pyes_ledger.jsonl` and `--mid-hist-mode book`, while the
archived at-cap baseline uses the frozen
`data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl` and
`--mid-hist-mode cycle`.  Those payloads are **invalid for A/B comparison**
and are quarantined under `invalid_default_pyes_book/`.

The corrected run in `corrected/` uses one consistent configuration for all
eight windows: frozen pyes, cycle-boundary mid history, 2x/4x FIFO, sweep
dedup, paper-arrival filter, `--gate --settle-during`.  A `fraction=1.0`
control reproduces the archived at-cap b15 exactly (98 fills, $363.1844), so
the corrected comparison is apples-to-apples.

## Clean-six, 2x FIFO

| variant | total | edge | merged | merge/buy | merge P&L | maxDD | resid NO |
|---|---:|---:|---:|---:|---:|---:|---:|
| no delay (baseline) | +$1,359.66 | 7.063c | 926.60 | 4.81% | +$37.74 | $1,128.10 | 17,310.51 |
| hold 3h | +$1,315.13 | 6.949c | 865.51 | 4.57% | +$35.04 | $1,113.71 | 17,124.14 |
| hold 6h | +$1,223.15 | 6.752c | 690.67 | 3.81% | +$25.62 | $1,066.49 | 16,645.64 |

3h loses **-$44.53** in clean-six (only 1/6 windows positive, paired 95%
t-CI **[-$21.40, +$6.56]**); 6h loses **-$136.51**.  Delay reduces merge and
residual NO, but it also removes profitable fills; it does not improve total.

## Out-of-sample b22+b23

The OOS baseline here is the cycle-mode baseline, not the older book-mode
payload.  The cycle baseline is **+$381.33** (2x) and **+$303.68** (4x).

| variant | total | edge | merged | merge P&L | maxDD | resid NO |
|---|---:|---:|---:|---:|---:|---:|
| no delay (baseline) | +$381.33 | 8.463c | 154.07 | +$6.67 | $737.97 | 4,184.54 |
| hold 3h | +$338.20 | 8.024c | 143.00 | +$7.17 | $749.44 | 3,921.06 |
| hold 6h | +$338.96 | 8.070c | 130.95 | +$5.60 | $749.44 | 3,933.10 |

Both delay variants lose about **$42–43** out of sample.  The 3h clean-six
result does not survive OOS.

## 4x FIFO stress

| variant | clean-six total | clean-six edge | OOS total | OOS edge |
|---|---:|---:|---:|---:|
| no delay (baseline) | +$1,052.34 | 7.835c | +$303.68 | 10.536c |
| hold 3h | +$1,003.99 | 7.693c | +$251.49 | 9.593c |

The 3h delay is **-$48.35** in clean-six and **-$52.19** in OOS at 4x.  The
6h variant was rejected at 2x and was not expanded.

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

All 24 corrected payloads pass `audit_replay.py` with the frozen books,
prints, universe, resolution sidecar and settlement cache: **24/24 OK, 0
errors**.  The cycle OOS baseline is separately audited **4/4 OK**.

**Decision: do not add a completion hold delay.  Keep
`low.pair_complete_min_hold_hours = null` (no delay) for `b250_atcap3c`.**
The target's 6-12h profitability is not transferable as a timer; it is the
outcome of selection and completion quality.  Do not register a new paper
arm or change the running PID 73832 from this experiment.

Corrected payloads: `corrected/`; corrected aggregates:
`corrected/summary.json`; audit: `corrected/audit.log`.  Invalid first-run
payloads are retained only for provenance under
`invalid_default_pyes_book/` and must not be used.
