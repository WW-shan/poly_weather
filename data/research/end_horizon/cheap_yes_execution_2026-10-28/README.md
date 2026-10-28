# Cheap-YES execution gap, post completion-order fix (2026-10-28)

## Question

The target's cheap-YES 0.05–0.10 band completes **83–85%** of first-leg
conditions.  Our maker-only at-cap replay completed only **13%**.  Does taker
completion close that gap, and does it survive weather taker fees?

This is a research diagnostic.  No paper/live profile or running arm was
changed.

## Correction

The pre-fix payloads in this branch were produced when `complete_naked` ran
after the current cycle's prints and recorded `ts=t`.  That allowed
same-cycle inventory look-ahead.  They are quarantined at
`data/research/_quarantine_2026-10-28/cheap_yes_execution_pre_completion_order_fix/`
and are not evidence.

The replay now does: merge -> complete from the book at `t` -> merge the
completion batch -> process maker prints -> merge -> mark.  The independent
audit rebuilds the same order.

## Inputs and configuration

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Settlement sidecar:
  `data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028/`
- Continuous interval: `2026-10-18T12:00:00Z` .. `2026-10-24T12:00:00Z`
- Cheap YES mid 0.05–0.10, size 5, 24–48h, max init leg 0.85,
  `--allow-single-leg`, pair cap 0.98, min edge 1c
- `--queue --queue-mult 2/4 --sticky --cycle 30 --book-age 300`
- Taker completion: `--complete-naked --complete-max-cost 0.98` or `0.99`
- No maker at-cap flag; this isolates the taker-completion path.

## Results

| variant | queue | fills | buy$ | merged/buy | merge$ | settle$ | total$ | condition completion | taker fee | net after fee | net edge |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| taker c98 | 2x | 925 | 1,648.06 | 39.5% | +$45.79 | -$39.53 | **+$6.26** | **63.8%** | -$4.84 | **+$1.42** | **0.034c** |
| taker c99 | 2x | 1,054 | 1,965.17 | 41.6% | +$36.60 | -$35.01 | +$1.59 | **70.9%** | -$5.94 | **-$4.35** | **-0.093c** |
| taker c98 | 4x | 915 | 1,627.40 | 39.5% | +$44.52 | -$38.67 | +$5.86 | 63.7% | -$4.76 | +$1.10 | 0.027c |

Other metrics:

| variant | residual shares | maxDD last-mid | settlement coverage | positions |
|---|---:|---:|---:|---:|
| taker c98 2x | 324.3 | $7.52 | 96.02% | 409 |
| taker c99 2x | 292.6 | $7.19 | 95.68% | 409 |
| taker c98 4x | 322.7 | $7.78 | 95.96% | 405 |

Taker completion closes most of the completion-rate gap (13% -> 64–71%), but
the best variant earns only **+$1.42 over six days** after estimated weather
taker fees, or **0.034c/share**.  c99 is negative after fees.  The target's
cheap-YES result is not reproduced by a free merge button; it depends on
repeated accumulation and residual selection.

## Fee model

Weather markets use `feeSchedule = {rate: 0.05, takerOnly: true,
rebateRate: 0.25}`.  The replay payloads are no-fee.  For each completion
fill we subtract:

> `fee = size * price * 0.05 * price * (1 - price)`

Maker fills have zero fee.  The net is a derived diagnostic, not a field
independently rebuilt by `audit_replay.py`; the no-fee payload is audited.

## Audit and decision

`audit_replay.py` on all three post-fix payloads: **3/3 OK, 0 errors**.

**Do not add a cheap-YES taker-completion sleeve to paper/live.**  The best
fee-adjusted result is +$1.42 over six days (0.034c/share), c99 is negative,
and the completion rate still falls short of the target's 83–85%.  The main
candidate remains `b250_atcap3c`; the project remains NO-GO for real money.
