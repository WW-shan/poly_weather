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

**Data correction:** the original four payloads used `--mid-hist-mode book`
while the main candidate baseline is cycle-boundary mid history.  The cycle
reruns are in `cycle/`; the tables below use those reruns and the cycle
baseline.  The old book-mode payloads are historical only.

## Results

### b22+b23, 2× FIFO

| variant | total | edge | merge P&L | merged | resid YES | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| **low85 at-cap 3c** | **+$381.33** | **8.463c** | +$6.67 | 154.07 | 12.95 | **$737.97** |
| yes24 + low85 at-cap 3c | +$382.89 | 8.243c | +$9.58 | 179.07 | 93.10 | $718.15 |

Yes24 adds only **+$1.56** total but lowers unit edge by **-0.220c**, raises
merge P&L by **+$2.91**, and leaves **93.10** residual YES shares vs 12.95.
The apparent total gain is paid for with residual-leg inventory; with two
windows it is not a proven upgrade.

### b22+b23, 4× FIFO

| variant | total | edge | merge P&L | merged | resid YES | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| **low85 at-cap 3c** | **+$303.68** | **10.536c** | +$3.56 | 69.26 | 0.00 | **$463.16** |
| yes24 + low85 at-cap 3c | +$292.56 | 9.758c | +$5.35 | 85.88 | 59.00 | $455.07 |

Under the pessimistic queue the total falls **-$11.12**, edge falls
**-0.778c**, merge rises, and residual YES rises from 0 to 59 shares.
This is the same failure mode as broad and YES 0.30–0.50: more merge is
offset by residual-leg dilution.

## Decision

**Do not promote yes24.**  Keep the YES sleeve disabled and keep **low85
at-cap 3c** as the main candidate.  The merge-heavy branch now has three
independent OOS rejections: broad 0.10–0.50, YES 0.30–0.50, and yes24
0.10–0.20.

## Audit

- Four cycle payloads pass `audit_replay.py`: **4/4, 0 errors**.
- b22 coverage 1.0; b23 coverage 0.9978 (2×) / 0.9970 (4×).
- Frozen tape/resolution inputs unchanged; no strategy code changed.

Cycle payloads and logs: `cycle/`; aggregate: `cycle_summary.json`; audit output:
`../cycle_audit_2026-10-28.log` / `.json`.  The
older book-mode payloads are historical only and must not be used for A/B.
