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

**Data correction:** the first 4c clean-six and 2c/4c OOS payloads in
`raw/` used `--mid-hist-mode book`, while the archived 2c/3c baseline uses
cycle-boundary mid history.  Those payloads are historical only and must not
be compared with the current cycle baseline.  The cycle reruns are in
`cycle/`; the 2c/3c clean-six baselines are the already audited cycle
payloads under `merge_edge_atcap_2026-10-27/raw/`.

## Clean-six, 2× FIFO

The 2c/3c rows reuse the already audited `merge_edge_atcap_2026-10-27`
cycle payloads; the 4c row is the new `cycle/` rerun.  All windows use the
same causal settlement cutoff `2026-10-26T20:42:00Z`.

| low pair edge | total | edge | merge P&L | merged | resid YES | resid NO | maxDD | fills |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2c | +$1,342.41 | 6.939c | +$39.25 | 1,027.28 | 101.68 | 17,189.69 | $1,128.10 | 667 |
| **3c** | **+$1,359.66** | **7.063c** | **+$37.74** | **926.60** | **87.97** | **17,310.51** | **$1,128.10** | **662** |
| 4c | +$1,379.25 | 7.196c | +$34.81 | 819.29 | 86.68 | 17,440.86 | $1,128.10 | 661 |

4c versus 3c per window: `+17.29, -1.16, +0.18, 0, +2.33, +0.95`.
Mean **+$3.27**, paired t **1.148**, 95% CI **-$4.05..+$10.58**, 4/6
positive.  The headline gain is not statistically established and b15 alone
contributes +$17.29.  The 4c arm does not improve clean-six maxDD.

The old 5c b15 comparison was book-mode and is not used.  There is no valid
cycle evidence that 5c adds anything over 4c, and 4c itself is not an upgrade.

## Out-of-sample b22+b23

These windows were not used to choose the completion edge.

| variant | total | edge | merge P&L | merged | maxDD |
|---|---:|---:|---:|---:|---:|
| 2c, 2× | +$369.54 | 8.119c | +$6.86 | 194.66 | $729.00 |
| **3c, 2×** | **+$381.33** | **8.463c** | **+$6.67** | **154.07** | **$737.97** |
| 4c, 2× | +$378.40 | 8.410c | +$6.39 | 143.00 | $743.93 |
| **3c, 4×** | **+$303.68** | **10.536c** | **+$3.56** | **69.26** | **$463.16** |
| 4c, 4× | +$291.32 | 10.094c | +$3.29 | 58.19 | $473.61 |

4c versus 3c is **-$2.93** at 2× and **-$12.36** at 4×; 2c is **-$11.80**
at 2×.  The old book-mode +$7.40/+$1.77 increments are invalid.

## Interpretation

- 2c is the loosest executable point under the shared 2c fill-time pair cap.
  It produces slightly more merge but slightly less total than 3c.
- 4c is tighter: fewer completion fills, less merge, higher unit edge.
  4c's clean-six total gain is not significant, and its OOS total is negative
  with slightly worse drawdown.  2c also loses OOS.
- The 2c→3c→4c curve therefore shows a **plateau/tradeoff**, not a monotonic
  “more merge is better” or “more edge is better” result.

**Decision: do not promote 2c or 4c.**  Keep **3c** as the main low-sleeve
completion edge.  This is also consistent with the earlier b15 dose control:
3c and 2c are economically almost identical, while raising initiation edge to
2c is worse.

## Audit

- New cycle payloads audited with `audit_replay.py`: **12/12, 0 errors**
  (the central cycle audit also covers yes24 and target-YES payloads).
- All clean-six payloads have `settlement_coverage=1.0`, `unknown_cost=0`.
- OOS b22/b23 coverage is 1.0/0.9939 (same frozen resolution sidecar).
- Frozen tape and resolution inputs were not modified; no strategy code was
  changed for this experiment.

Cycle payloads and logs: `cycle/`; aggregate: `cycle_summary.json`; audit output:
`../cycle_audit_2026-10-28.log` / `.json`.
The older `raw/` payloads are book-mode historical artifacts and must not be
used for A/B.
