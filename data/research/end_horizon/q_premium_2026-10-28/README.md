# Q high-band / tail cut audit (2026-10-28)

## Question

The current `b250_atcap3c` q sleeve quotes NO 0.80–0.95, with 67 shares at
0.90+ and a 5-share tail at 0.92+.  Is the 0.90–0.95 band still supported by
the refreshed target closed book, and should we remove or shrink it?

## Target closed-book check

`target_closed_band_check.py` uses the fresh closed snapshot, excludes any
condition that has a YES leg in the closed book or appears in the last
complete open snapshot, and requires `curPrice` to be exactly 0/1.  It uses
`shares * (curPrice - avgPrice)`, not `realizedPnl`: the API's realizedPnl
contains MERGE/CONVERSION cash and is not a clean settlement edge for a leg.

Recent `endDate >= 2026-10-20`, clean single-leg NO:

| NO band | rows | shares | settlement P&L | edge |
|---|---:|---:|---:|---:|
| 0.80–0.90 | 59 | 3,536.79 | +$509.65 | **+14.410c** |
| 0.90–0.92 | 24 | 1,480.62 | +$131.25 | +8.865c |
| 0.92–0.95 | 39 | 2,602.27 | +$162.65 | **+6.250c** |
| 0.90–0.95 | 63 | 4,082.89 | +$293.90 | **+7.198c** |
| 0.95–1.00 | 89 | 3,398.56 | +$113.76 | +3.347c |

New-only NO rows absent from the old snapshot tell the same story:
0.90–0.95 is **58 rows / 3,751.45 shares / +$272.82 / +7.273c**, and the
0.92–0.95 subset is **+6.240c**.  There is therefore **no target-side evidence
that the high band has turned negative**.  The refreshed open snapshot is
incomplete, so this is descriptive; the last complete open snapshot is used
to exclude paired conditions, and the result is not a lifetime total.

## Current-candidate replay, one variable only

Same frozen tape/settlement, current `b250_atcap3c` config, 2x queue.  The only
change is `q_max_leg` (the high-band quote ceiling).  `q_max_leg=0.92` removes
everything above 0.92; `q_max_leg=0.90` removes the whole 0.90–0.95 band.

### Clean-six, 2x

| variant | fills | buy$ | shares | total | edge/share | merge$ | settle$ | positive | worst maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline `q_max_leg=0.95` | 640 | $15,303.45 | 19,058.34 | **+$1,322.50** | 6.939c | +$37.04 | +$1,285.47 | 5/6 | $427.42 |
| `q_max_leg=0.92` | 496 | $14,853.31 | 18,428.00 | **+$1,322.55** | **7.177c** | +$35.27 | +$1,287.28 | 5/6 | $427.06 |
| `q_max_leg=0.90` | 401 | $13,305.70 | 16,531.07 | +$1,211.99 | **7.332c** | +$31.27 | +$1,180.72 | 5/6 | **$320.16** |

0.92 is essentially flat on total but saves **22.5% of fills** and **3.0% of
buy cost**, with a slightly higher unit edge.  0.90 gives up **8.4% of total**
for a **25.1% lower worst maxDD** (a risk trade, not a free upgrade).

### Clean-six, 4x

| variant | fills | buy$ | total | edge/share | merge$ | settle$ | positive | worst maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 365 | $10,656.76 | **+$1,021.12** | 7.742c | +$23.60 | +$997.51 | 6/6 | $386.85 |
| `q_max_leg=0.92` | 304 | $10,461.03 | +$1,016.74 | **7.867c** | +$22.04 | +$994.70 | 6/6 | $386.61 |
| `q_max_leg=0.90` | 247 | $9,379.40 | +$919.16 | **7.902c** | +$19.11 | +$900.05 | 5/6 | **$294.51** |

### OOS b22+b23, 2x/4x

| variant | queue | fills | total | edge/share | merge$ | settle$ | worst maxDD | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 2x | 169 | +$380.50 | 8.692c | +$6.56 | +$373.95 | $130.49 | 0.9994 |
| `q_max_leg=0.92` | 2x | 129 | **+$406.12** | **9.765c** | +$4.83 | +$401.30 | $130.90 | 1.0000 |
| `q_max_leg=0.90` | 2x | 91 | +$376.75 | 10.032c | +$3.89 | +$372.86 | **$117.67** | 1.0000 |
| baseline | 4x | 97 | +$300.83 | 10.574c | +$3.55 | +$297.28 | $117.87 | 0.9994 |
| `q_max_leg=0.92` | 4x | 78 | **+$315.02** | **11.467c** | +$3.28 | +$311.74 | $117.86 | 1.0000 |
| `q_max_leg=0.90` | 4x | 61 | +$293.41 | 11.787c | +$3.13 | +$290.27 | **$110.04** | 1.0000 |

### Rejected control: `q_tail_size=0`

Setting `q_tail_size=0` does **not** remove the tail exposure.  The tail is a
cap; with it disabled, the 67-share premium applies at 0.92–0.95.  Clean-six
2x became **+$1,289.76** with buy cost **$17,215.33** (higher than baseline),
so this is rejected and is not a tail-removal test.

## Read and decision

- The target's 0.92–0.95 clean single-leg NO is still **+6.25c**; cutting it
  would contradict the target prior, so this cannot be promoted as “target-like”.
- On our tape, `0.92` is a neutral-to-slightly-better capital-efficiency
  variant: same clean-six total, fewer fills, higher unit edge, slightly
  better OOS.  `0.90` is a lower-drawdown variant but gives up about 8–10% of
  total.  Neither is a material profit upgrade.
- Do **not** change the running `b250_atcap3c`, restart PID 73832, or add a
  live gate from this result.  Keep `q_max_leg=0.92` as a post-gate
  efficiency watchlist; keep 0.90 as a risk-first control only.
- The b24 10-24→25 rerun has only **26–33% settlement coverage**, so its
  negative totals are incomplete and are quarantined under `_partial_b24/`,
  not used as OOS evidence.

## Audit

`audit_replay.py` audited all **38** new payloads (clean-six 2x/4x and OOS;
tail0 control): **38/38, 0 errors**.  The b24 partial-coverage runs are not
part of that count.

Status: **diagnostic / watchlist only; NO-GO for real money.**
