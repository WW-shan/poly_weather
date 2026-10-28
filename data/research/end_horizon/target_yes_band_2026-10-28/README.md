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

**Data correction:** the original 22 payloads used `--mid-hist-mode book`
while the main candidate baseline is cycle-boundary mid history.  They are
historical only.  All numbers below use the `cycle/` reruns and the cycle
baseline; the old clean-six `+$1,374.55` and OOS `+$303.81` are not valid A/B
evidence.

2× FIFO:

| window | total | merge | settle | merged | buy | resid YES | resid NO | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b15 | +$381.14 | +$12.37 | +$368.77 | 287.36 | 2,253.93 | 136.45 | 2,316.18 | $674.82 |
| b16 | +$260.90 | +$13.25 | +$247.65 | 332.31 | 3,790.31 | 124.88 | 4,085.45 | $819.61 |
| b18 | +$293.82 | +$5.06 | +$288.76 | 131.72 | 2,452.67 | 87.36 | 2,781.46 | $764.70 |
| b19 | +$64.63 | +$2.70 | +$61.93 | 82.92 | 2,554.29 | 155.91 | 2,834.41 | $1,078.03 |
| b20 | +$388.96 | +$15.97 | +$372.99 | 311.36 | 2,514.89 | 110.67 | 2,604.58 | $553.00 |
| b21 | -$88.19 | +$4.16 | -$92.34 | 92.15 | 2,483.99 | 74.67 | 2,860.26 | $467.82 |
| **total** | **+$1,301.26** | **+$53.51** | **+$1,247.75** | **1,237.81** | **16,050.09** | **689.96** | **17,482.34** | **$1,078.03** |

Unit edge **6.302c**, 2/6 positive windows.  Compare:

| variant | total | merge | edge | maxDD |
|---|---:|---:|---:|---:|
| low85 at-cap 3c | +$1,359.66 | +$37.74 | 7.063c | $1,128.10 |
| **yes 0.30–0.50 at-cap 2c** | **+$1,301.26** | **+$53.51** | **6.302c** | **$1,078.03** |

The new band raises merge P&L by **+$15.77** and lowers maxDD by **$50.07**,
but total falls **-$58.40** and unit edge falls **-0.761c**; only 2/6
windows are positive.  This is a clear negative control, not an upgrade.

4× FIFO:

| window | total | merge | settle | merged | buy | resid YES | resid NO | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b15 | +$317.80 | +$7.62 | +$310.19 | 194.72 | 1,790.95 | 85.40 | 1,887.95 | $564.44 |
| b16 | +$320.46 | +$7.37 | +$313.09 | 188.37 | 2,953.60 | 77.95 | 3,278.38 | $647.56 |
| b18 | +$177.80 | +$2.43 | +$175.38 | 61.38 | 1,556.75 | 42.88 | 1,797.97 | $544.57 |
| b19 | +$4.11 | +$1.99 | +$2.11 | 61.00 | 1,718.24 | 81.77 | 1,910.09 | $761.60 |
| b20 | +$175.84 | +$9.38 | +$166.46 | 165.38 | 1,102.09 | 84.95 | 1,097.44 | $188.70 |
| b21 | +$18.42 | +$1.65 | +$16.77 | 40.00 | 2,084.17 | 46.48 | 2,455.16 | $396.01 |
| **total** | **+$1,014.43** | **+$30.44** | **+$984.00** | **710.85** | **11,205.80** | **419.42** | **12,426.98** | **$761.60** |

4× unit edge **7.110c**, 1/6 positive; total is **-$37.91** below the
4× baseline **+$1,052.34**.  maxDD improves from $786.50 to $761.60, but
that is bought with residual YES inventory and lower total.

## Out-of-sample b22+b23

These windows were not used to choose the 0.30–0.50 band.  b22/b23 have
full/near-full settlement coverage.  The old b24 book-mode row is retained
only as historical provenance and is not used.

Primary OOS b22+b23:

| variant | total | buy | edge | merge | maxDD |
|---|---:|---:|---:|---:|---:|
| low85 at-cap 3c | **+$381.33** | $3,674.84 | **8.463c** | +$6.67 | $737.97 |
| yes 0.30–0.50 at-cap 2c | **+$333.48** | $3,582.34 | **7.189c** | **+$12.75** | $708.12 |

The new band raises merge P&L but loses **-$47.85** total and **-1.274c**
unit edge, while residual YES rises from 12.95 to 189.35 shares.  This is
the same failure mode as broad: more merge is not enough when it dilutes the
residual edge.

Main-candidate 4× OOS (b22+b23): low85 at-cap 3c is **+$303.68** on
$2,379.62 buy, **10.536c** unit edge, maxDD **$463.16**, 2/2 positive.
The 4× target-YES variant is **+$288.88**, **9.141c**, maxDD **$444.67**,
with 108.92 residual YES shares vs 0; it loses **-$14.80** total and
**-1.395c** edge.

## Dose controls

The old b15 dose controls are book-mode and are not used for the current
decision.  The cycle clean-six table above already compares the target band
against the cycle low85 baseline; no new gate is justified from the old
single-window controls.

## Audit

- Frozen tape + final resolution hashes/bytes: **12/12 OK**.
- New cycle payloads audited with `audit_replay.py`: **16/16, 0 errors**
  (6 clean-six 2×, 6 clean-six 4×, 2 OOS 2×, 2 OOS 4×).
- Central audit log: `../cycle_audit_2026-10-28.log` / `.json`.
- Cycle aggregate: `cycle_summary.json`.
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
