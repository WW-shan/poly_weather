# Merge-primary replay, post completion-order fix (2026-10-28)

## Question

The previous merge-first branch was challenged on the right point: if the
goal is target-like pair making, the first test should **start with no edge
gate at all**, maximize pair completion, and only then add edge.  This run
does that with both-side quoting and taker completion.

This is a historical replay diagnostic.  No paper state, live profile,
watchdog command, or real order was changed.

## Important correction: completion order

The earlier `complete_naked` replay applied taker completions **after** it
processed prints from `[t, t+cycle)`, while recording the completion at
`ts=t`.  That let a completion consume inventory which only arrived later in
the same cycle, and made completion timestamps precede their own maker fills
in the audit.

The replay now follows the live order:

1. merge inventory carried into the cycle;
2. complete naked legs from the book visible at `t`;
3. merge the completion batch;
4. process the cycle's maker prints;
5. merge again and mark.

`audit_replay.py` was corrected to rebuild the same order and to treat a
completion batch as one transient inventory peak.  The pre-fix merge-first
and cheap-YES taker-completion payloads are quarantined under
`data/research/_quarantine_2026-10-28/` and are not evidence.

The final payloads also carry the causal cycle tick on every completion.
After moving completion to the cycle boundary, 299 completion `tick` metadata
values were corrected to the tick known at that cycle; prices, sizes, fill
counts and P&L did not change.  The audit now rejects a completion whose tick
metadata is not causal.

## Inputs and controls

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Settlement sidecar:
  `data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028/`
- Clean-six: b15, b16, b18, b19, b20, b21; OOS: b22, b23.
- Both sides, highest-temperature, 24–48h, size 20 unless stated.
- `--min-yes-mid 0.1`, `--allow-single-leg`, passive YES hedge and taker
  completion at the displayed opposite ask.
- `--queue --queue-mult 2` (4× stress separately), `--sticky`,
  `--sweep-dedup`, 30s cycle, 300s book age.
- `$7,500` exposure, `$500` event cap, 300 quote conditions.
- No weather-model gate.  This isolates the merge/execution structure.

`edge` below is applied to both initiation and completion: pair cap is
`1 - edge`, and `complete_max_cost` is the same value.  The 0c arm therefore
accepts any pair at or below `$1.00`.

## Result 1: pure merge-first recycles capital but does not earn

The 0c arm is the strongest possible version of “ignore edge first”:

| clean-six, 2x | total no-fee | taker fee | net after fee | net edge | merge P&L | residual P&L | merge/buy | maxDD | positive |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **0c, size20** | -$26.36 | -$167.31 | **-$193.67** | **-0.234c** | +$26.61 | -$52.98 | **48.6%** | $48.81 | 2/6 |

It completes **48.6%** of bought shares into merges and recovers **97.2%** of
buy notional through merges, but the average pair cost is essentially
`$1.00`.  Pair lock is too thin to cover the residual settlement loss.  This
is the mechanism: **merge is a capital-recycling exit, not an independent
profit source.**

## Result 2: the edge ladder is non-monotonic; 2c is the peak

| clean-six, 2x, size20 | total no-fee | taker fee | net after fee | net edge | merge P&L | residual P&L | merge/buy | maxDD | positive |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0c | -$26.36 | -$167.31 | -$193.67 | -0.234c | +$26.61 | -$52.98 | 48.6% | $48.81 | 2/6 |
| 1c | -$237.35 | -$37.44 | -$274.80 | -0.768c | +$227.64 | -$465.00 | 32.4% | $190.61 | 2/6 |
| **2c** | **+$124.34** | **-$30.28** | **+$94.06** | **0.316c** | **+$266.10** | **-$141.76** | **29.4%** | **$91.75** | **4/6** |
| 3c | -$73.46 | -$16.43 | -$89.88 | -0.439c | +$198.52 | -$271.98 | 24.8% | $96.40 | 3/6 |

The 1c point is worse than both 0c and 2c: the extra edge reduces fills but
does not select enough better pairs.  The 2c point is the only positive
aggregate after fees, but its no-fee 95% mean CI is **[-$55.07, +$96.52]**,
the fee-adjusted CI is **[-$59.82, +$91.17]**, and the paired difference
versus 0c is **[-$63.34, +$113.58]**; it is not statistically distinct from
zero.  The 3c point loses again.

### 2c per window

| window | total no-fee | taker fee | net after fee | merge P&L | settle P&L |
|---|---:|---:|---:|---:|---:|
| b15 | +$78.67 | -$5.56 | +$73.10 | +$44.70 | +$33.97 |
| b16 | +$108.69 | -$5.85 | +$102.83 | +$48.28 | +$60.40 |
| b18 | +$41.65 | -$3.97 | +$37.68 | +$42.13 | -$0.48 |
| b19 | +$23.74 | -$4.86 | +$18.88 | +$42.25 | -$18.51 |
| b20 | -$56.93 | -$6.54 | -$63.48 | +$58.03 | -$114.96 |
| b21 | -$71.47 | -$3.49 | -$74.96 | +$30.70 | -$102.17 |

## Result 3: 4× FIFO and size do not rescue it

| scope | total no-fee | taker fee | net after fee | net edge | merge/buy | maxDD | positive |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2c, 2x, size20 | +$124.34 | -$30.28 | **+$94.06** | **0.316c** | 29.4% | $91.75 | 4/6 |
| 2c, 4x, size20 | +$59.06 | -$18.72 | **+$40.34** | **0.219c** | 28.1% | $74.40 | 3/6 |

b15 size dose, 2c, 2x:

| size | total no-fee | taker fee | net after fee | net edge | merge/buy | maxDD |
|---:|---:|---:|---:|---:|---:|---:|
| 5 | +$33.72 | -$1.75 | +$31.96 | 1.850c | 32.3% | $18.34 |
| **20** | **+$78.67** | **-$5.56** | **+$73.10** | **1.493c** | **29.5%** | **$67.86** |
| 50 | +$34.88 | -$8.93 | +$25.95 | 0.356c | 30.0% | $119.35 |
| 100 | +$21.38 | -$10.31 | +$11.07 | 0.130c | 29.2% | $164.35 |
| 250 | -$57.76 | -$11.14 | -$68.90 | -0.817c | 30.6% | $145.45 |

Size 20 is the best point.  Scaling increases residual settlement risk faster
than pair lock.

## Result 4: OOS is not clean

| OOS window | total | edge/share | settlement coverage | unresolved cost | strict lower bound |
|---|---:|---:|---:|---:|---:|
| b22 | +$87.08 | 2.256c | 100.0% | $0 | +$87.08 |
| b23 | +$57.27 | 1.361c | 79.6% | $234.24 | -$176.96 |

b22 is a clean positive OOS day.  b23 is not fully settled at the frozen
cutoff and cannot be counted as a pass.  The combined OOS total is **not**
used as evidence.

## Taker-fee adjustment

The audited payloads are no-fee.  Every completion is a taker lift, so the
tables above also subtract the weather taker fee:

> `fee = size * price * 0.05 * price * (1 - price)`

Maker fills have zero fee.  This is a post-hoc diagnostic, not a field rebuilt
by `audit_replay.py`; the underlying no-fee payload is independently audited.
The fee adjustment matters: 0c moves from -$26.36 to **-$193.67**, and 2c
moves from +$124.34 to **+$94.06**.  The current candidate has no taker
completion, so its comparison remains no-fee.

## Comparison with the current candidate

| clean-six | total | edge/share | positive | maxDD | buy$ | ROI | max inventory |
|---|---:|---:|---:|---:|---:|---:|---:|
| current `b250_atcap3c` 2x | **+$1,322.50** | **6.939c** | **5/6** | $427.42 | $15,303 | **8.642%** | $3,332 |
| merge-primary 2c 2x, net fee | +$94.06 | 0.316c | 4/6 | **$91.75** | $15,869 | 0.593% | $1,493 |
| current `b250_atcap3c` 4x | **+$1,021.12** | **7.742c** | **6/6** | $386.85 | $10,657 | **9.582%** | $2,631 |
| merge-primary 2c 4x, net fee | +$40.34 | 0.219c | 3/6 | **$74.40** | $9,953 | 0.405% | $923 |

The merge-primary arm has lower drawdown and uses less inventory, but after
taker fees it gives up about **95% of unit edge**, **93% of clean-six total
P&L**, and **93% of return on buy dollars**.  The current candidate is better on every
return/robustness dimension except absolute drawdown.

The pair lock itself is not the problem: 2c earns **3.045c per merged share**
and 4x earns **3.097c**.  The problem is that only **29%** of shares complete
and the residual settlement loss consumes most of the lock.  The target's
long-run data has a similar structure: pair lock is positive, but naked legs
and open residuals consume most of it.

## Audit

`scripts/audit_replay.py` rebuilt all 41 post-fix payloads:

```
audited=41 failed=0
```

It checks fills against tape prints, quote-book causality, tick grids,
completion ask provenance, pair cap, merge/settlement/cost closure, event and
exposure caps, settlement timestamps and cutoff, and the intraday equity path.
Targeted replay/audit tests: **129 passed**.  Full suite: **681 passed**.

## Decision

**Reject merge-primary as a replacement for the current candidate.**

- Pure 0c merge-first is structurally correct but loses after taker fees.
- 2c is the best edge point, but only `0.316c/share` after fees, 4/6 positive,
  and its confidence interval crosses zero.
- 4× FIFO and larger size do not improve it.
- OOS has only one fully settled positive day; b23 is incomplete.
- Do not change `b250_atcap3c`, do not restart PID 73832, do not add a new
  paper/live sleeve, and do not use real money from this result.

The useful conclusion is narrower: a merge engine can recycle capital and
produce a low-drawdown book, but without better pair completion and residual
selection it cannot replace the NO-carry edge.  The next admissible test is a
forward paper sleeve, not more historical threshold tuning.

Status: **historical replay evidence only; NO-GO for real money.**
