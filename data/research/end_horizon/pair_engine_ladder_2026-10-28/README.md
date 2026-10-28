# Both-side pair-engine edge ladder (2026-10-28)

## Question

The previous merge-first test used a NO-only low sleeve.  It answered
“what if we drop the edge gate on the current carry sleeve?”, but not the
stronger version of the user's hypothesis: quote **both YES and NO**, start
with **zero edge** and a pair cap of $1.00, then add edge only after the
merge engine works.

This directory closes that gap with the previously audited target-like
pair engine.  It is a research replay only; no paper state, live profile or
order path was changed.

## Exact engine / controls

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Frozen settlement sidecar:
  `data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028/`
- Both-side market quoting, size 20, 24–48h, pair-at-cap,
  `--allow-single-leg`, passive YES hedge, max 300 quotes, $7,500 exposure,
  $500 event cap, 30s cycle, 300s fresh book, 2x FIFO, sweep dedup.
- `edge` below means both initiation and completion edge.  Pair cap is
  `1.00 - edge`; the 0c arm accepts any pair cost at or below $1.00.
- Clean-six: b15,b16,b18,b19,b20,b21.  The old 2c numbers come from the
  already audited `target_pair_engine_2026-10-28/raw_ba300/` payloads.

### Reproduction check

The first 2c replay with the command above produced 413 fills and +$200.36,
not the old 420 fills and +$193.91.  The missing switch was `--hedge-yes`.
Adding it reproduced every audited field exactly:

| b15 2c | new replay | old audited |
|---|---:|---:|
| fills | 420 | 420 |
| buy cost | $1,862.5591 | $1,862.5591 |
| total | +$193.91199 | +$193.91199 |
| merge P&L | +$20.7530 | +$20.7530 |
| settlement P&L | +$173.1590 | +$173.1590 |

The non-hedge diagnostic is quarantined under `_diag_pre_hedge/` and is not
used as evidence.

## Clean-six edge ladder, size 20, 2x

| edge | fills | total | edge/share | merge P&L | residual P&L | positive | worst maxDD |
|---:|---:|---:|---:|---:|---:|---:|---:|
| **0c** | 3,089 | **+$51.29** | 0.199c | +$125.57 | -$74.28 | **4/6** | $118.95 |
| 1c | 2,922 | +$34.65 | 0.142c | +$143.02 | -$108.37 | 3/6 | $116.86 |
| 2c | 2,468 | +$31.94 | 0.153c | +$128.83 | -$96.88 | 3/6 | $83.84 |
| **3c** | 1,799 | **+$145.04** | **0.952c** | +$72.38 | +$72.66 | 3/6 | **$73.94** |

This is not the same as the NO-only merge-first arm.  The both-side 0c
engine is slightly positive rather than catastrophic, because it quotes and
hedges both legs.  But its unit edge is only 0.199c/share and two of six
windows are negative.  Adding edge is **not monotonic**: 1c/2c are worse
than 0c, while 3c is the best point.  The best pair-engine arm still earns
only **11% of the current candidate's clean-six total** and is positive in
3/6 windows instead of 5/6.

## Does size rescue the zero-edge arm?

### b15 size dose

| arm | size | fills | total | edge/share | merge P&L | residual P&L | merge/buy | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0c | 20 | 532 | +$66.30 | 1.469c | +$19.66 | +$46.65 | 21.1% | $86.49 |
| 0c | 50 | 551 | +$134.19 | 2.039c | +$27.17 | +$107.02 | 18.5% | $137.55 |
| 0c | 100 | 558 | +$170.44 | 2.184c | +$27.72 | +$142.72 | 15.9% | $170.24 |
| 0c | 250 | 432 | **+$280.04** | **4.370c** | +$26.01 | +$254.03 | **12.4%** | $157.89 |
| 3c | 20 | 321 | +$110.62 | 4.061c | +$14.47 | +$96.15 | 7.7% | $39.90 |
| 3c | 50 | 331 | +$129.53 | 3.278c | +$20.78 | +$108.75 | 8.3% | $73.10 |
| 3c | 100 | 342 | +$86.76 | 1.836c | +$20.89 | +$65.87 | 7.0% | $106.71 |
| 3c | 250 | 319 | +$39.58 | 0.821c | +$23.11 | +$16.47 | 7.7% | $90.82 |

The b15 0c curve looks encouraging, but the merge share falls as size rises:
the extra P&L is residual settlement, not more pair lock.  That is the
opposite of a merge-first strategy.

### Clean-six at the tempting 0c / size-250 point

| window | total | edge/share | merge P&L | residual P&L | maxDD |
|---|---:|---:|---:|---:|---:|
| b15 | +$280.04 | 4.370c | +$26.01 | +$254.03 | $157.89 |
| b16 | +$38.34 | 0.520c | +$32.91 | +$5.44 | $216.00 |
| b18 | -$225.50 | -4.068c | +$27.12 | -$252.62 | $225.90 |
| b19 | -$164.78 | -2.463c | +$22.39 | -$187.17 | $223.55 |
| b20 | -$654.11 | -8.259c | +$24.17 | -$678.28 | $655.11 |
| b21 | -$638.33 | -9.693c | +$23.63 | -$661.96 | $639.05 |
| **aggregate** | **-$1,364.33** | **-3.367c** | **+$156.22** | **-$1,520.56** | **$655.11** |

Aggregate merge/buy is **11.36%**; positive windows are **2/6**.  The large
loss is naked residual inventory in the last two windows.  Scaling the
zero-edge arm therefore makes the risk worse, not safer.

## Comparison with the current candidate

| clean-six, 2x | total | edge/share | positive | worst maxDD |
|---|---:|---:|---:|---:|
| current `b250_atcap3c` | **+$1,322.50** | **6.939c** | **5/6** | $427.42 |
| best both-side pair engine (3c, size20) | +$145.04 | 0.952c | 3/6 | **$73.94** |
| zero-edge both-side (0c, size20) | +$51.29 | 0.199c | 4/6 | $118.95 |
| zero-edge both-side (0c, size250) | **-$1,364.33** | -3.367c | 2/6 | $655.11 |

The 3c pair engine has much lower drawdown, but at $7.5K exposure it makes
only about $145 over six days and is positive in half the windows.  It is
not a deployable replacement for the current candidate.  The zero-edge
version is not a free risk reduction: once sized up, residual settlement
dominates the pair lock.

## Audit

`audit_replay.py` rebuilt fills, buy cost/shares, merges, settlement, marks,
quote-book causality, tick grid and event caps for all 30 new payloads:

```
audited=30 failed=0
```

Output: `audit.json` / `audit.log`.  The old 2c clean-six payloads remain
covered by the earlier 8/8 audit in `target_pair_engine_2026-10-28/`.

## Decision

- Close the “drop edge first, then add it back” branch: the both-side
  zero-edge engine is positive only when small and becomes a losing
  residual-carry book when sized up.
- Do not promote any pair-engine arm to paper/live.
- Do not change `b250_atcap3c`, do not restart PID 73832, and do not add a
  new gate from this experiment.
- Keep the 3c/size20 pair engine only as a low-drawdown diagnostic, not as
  a candidate.

Status: **historical replay evidence only; NO-GO for real money.**
