# Low-sleeve at-cap completion edge: dose response (2026-10-28)

## Question

Does moving the low sleeve's pair-completion edge from **2c** to **3c/4c/5c**
make the strategy more robust, or does it merely trade merge volume for edge?

This is a single-parameter experiment.  Everything else is the frozen
`b250_atcap3c` configuration: q 200 shares / 0.80–0.95 / 3–12h, premium 67
@0.90, tail 5 @0.92; low 250 shares / 0.80–0.85 / 24–48h / initiation 3c;
$7,500 exposure, $500 event cap, 300 quotes, 30s cycle, 300s fresh book,
weather gate on, paper arrival filter on, sweep dedup on.  The only changed
field is `low.pair_complete_min_edge`.

Inputs are the frozen tape and resolution sidecar:

- `data/research/_frozen/tape_20261025T1850Z/`
- `data/research/_frozen/resolution_20261026T2042Z/`

## Clean-six, 2× FIFO

The 2c/3c rows reuse the already audited `merge_edge_atcap_2026-10-27`
payloads; 4c is new.  All windows use the same causal settlement cutoff
`2026-10-26T20:42:00Z`.

| low pair edge | total | edge | merge P&L | merged | resid YES | resid NO | maxDD | fills |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2c | +$1,342.41 | 6.939c | +$39.25 | 1,027.28 | 101.68 | 17,189.69 | $1,128.10 | 667 |
| **3c** | **+$1,359.66** | **7.063c** | **+$37.74** | **926.60** | **87.97** | **17,310.51** | **$1,128.10** | **662** |
| 4c | +$1,461.65 | 7.691c | +$34.27 | 797.92 | 92.97 | 17,315.81 | $1,026.93 | 658 |

4c versus 3c per window: `+10.52, +16.20, -7.53, +69.02, +10.94, +2.83`.
Mean **+$17.00**, paired t **1.554**, 95% CI **-$11.12..+$45.11**, 5/6
positive.  The headline gain is not statistically established and b19 alone
contributes +$69.02.  The 4c arm does improve clean-six maxDD, but the OOS
maxDD below moves the other way.

5c was tested on b15 only and is economically identical to 4c (same fills,
total, merge, residual inventory, maxDD).  There is no reason to expand a
plateau.

## Out-of-sample b22+b23

These windows were not used to choose the completion edge.

| variant | total | edge | merge P&L | merged | maxDD |
|---|---:|---:|---:|---:|---:|
| 2c, 2× | +$365.89 | 8.194c | +$6.97 | 204.13 | $709.69 |
| **3c, 2×** | **+$372.98** | **8.429c** | **+$6.78** | **163.54** | **$720.85** |
| 4c, 2× | +$380.38 | 8.599c | +$6.61 | 154.47 | $728.98 |
| **3c, 4×** | **+$292.79** | **10.365c** | **+$3.55** | **69.26** | **$449.76** |
| 4c, 4× | +$294.56 | 10.468c | +$3.29 | 58.19 | $453.58 |

4c versus 3c is only **+$7.40** at 2× and **+$1.77** at 4×; edge improves
0.17c / 0.10c, merge falls slightly, and maxDD is **$8.13 / $3.82 worse**.
With only two OOS windows this is not evidence of an upgrade.

## Interpretation

- 2c is the loosest executable point under the shared 2c fill-time pair cap.
  It produces slightly more merge but slightly less total than 3c.
- 4c/5c are tighter: fewer completion fills, less merge, higher unit edge.
  4c's clean-six total gain is not significant, and its OOS gain is tiny with
  slightly worse drawdown.
- The 2c→3c→4c curve therefore shows a **plateau/tradeoff**, not a monotonic
  “more merge is better” or “more edge is better” result.

**Decision: do not promote 2c, 4c, or 5c.**  Keep **3c** as the main low-sleeve
completion edge.  This is also consistent with the earlier b15 dose control:
3c and 2c are economically almost identical, while raising initiation edge to
2c is worse.

## Audit

- New payloads audited with `audit_replay.py`: **13/13, 0 errors**.
- All clean-six payloads have `settlement_coverage=1.0`, `unknown_cost=0`.
- OOS b22/b23 coverage is 1.0/0.9939 (same frozen resolution sidecar).
- Frozen tape and resolution inputs were not modified; no strategy code was
  changed for this experiment.

Raw payloads and logs: `raw/`; audit output: `audit.log`.
