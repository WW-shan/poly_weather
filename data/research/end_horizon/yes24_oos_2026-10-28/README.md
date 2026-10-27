# YES 0.10–0.20 sleeve: OOS rejection (2026-10-28)

## Question

The target's 9-window activity sample has a positive YES 0.10–0.20 first-leg
band, and the earlier clean-six yes24 arm looked slightly better than low85.
This experiment asks whether that merge-heavy arm survives the unselected
b22/b23 windows under both 2× and 4× FIFO.

Configuration is the frozen `b250_atcap3c` base plus:

- YES sleeve enabled, 5 shares, 0.10–0.20, 24–48h, initiation edge 1c;
- low sleeve 250 shares, 0.80–0.85, 24–48h, at-cap 3c;
- q sleeve 200 shares, 0.80–0.95, 3–12h, premium 67 @0.90, tail 5 @0.92;
- $7,500 exposure, $500 event cap, 300 quotes, 30s cycle, 300s fresh book,
  weather gate on, paper arrival filter on, sweep dedup on.

Inputs are the same frozen tape and resolution sidecar as the main candidate.

## Results

### b22+b23, 2× FIFO

| variant | total | edge | merge P&L | merged | resid YES | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| **low85 at-cap 3c** | **+$372.98** | **8.429c** | +$6.78 | 163.54 | 14.95 | **$720.85** |
| yes24 + low85 at-cap 3c | +$384.16 | 8.335c | +$9.81 | 190.54 | 108.10 | $718.34 |

Yes24 adds **+$11.18** total but lowers unit edge by **-0.094c**, raises
merge P&L by **+$3.03**, and leaves **108.10** residual YES shares vs 14.95.
The apparent total gain is paid for with residual-leg inventory; with two
windows it is not a proven upgrade.

### b22+b23, 4× FIFO

| variant | total | edge | merge P&L | merged | resid YES | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| **low85 at-cap 3c** | **+$292.79** | **10.365c** | +$3.55 | 69.26 | 0.00 | **$449.76** |
| yes24 + low85 at-cap 3c | +$292.79 | 9.896c | +$5.35 | 85.88 | 69.00 | $447.00 |

Under the pessimistic queue the total is **exactly unchanged**, while edge
falls **-0.469c**, merge rises, and residual YES rises from 0 to 69 shares.
This is the same failure mode as broad and YES 0.30–0.50: more merge is
offset by residual-leg dilution.

## Decision

**Do not promote yes24.**  Keep the YES sleeve disabled and keep **low85
at-cap 3c** as the main candidate.  The merge-heavy branch now has three
independent OOS rejections: broad 0.10–0.50, YES 0.30–0.50, and yes24
0.10–0.20.

## Audit

- Four new payloads pass `audit_replay.py`: **4/4, 0 errors**.
- b22 coverage 1.0; b23 coverage 0.9978 (2×) / 0.9970 (4×).
- Frozen tape/resolution inputs unchanged; no strategy code changed.

Raw payloads and logs: `raw` files in this directory; audit output: `audit.log`.
