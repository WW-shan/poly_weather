# Continuous inventory vs daily reset (2026-10-28)

## Question

The daily replay resets inventory at each 12:00Z window boundary, while the
target address carries inventory continuously.  This run checks whether the
reset changes the at-cap result or makes a merge-heavy profile look better
than it is.

## Inputs

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Supplemental settlement:
  `target_low90_cycle_2026-10-28/supplement_resolution_20261028/`
- `--mid-hist-mode cycle`, 30-second cycles, causal marks, frozen p_yes,
  paper-arrival filter and sweep dedup
- Low85 at-cap 3c profile, `$5K` exposure; 2x/4x FIFO
- Continuous scopes: b15..b16 and b18..b23

## Results

| scope | queue | total | buy shares | edge | merge P&L | fills | worst last-mid maxDD | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b15..b16 | 2x | +$640.65 | 7,332.85 | 8.737c | +$18.98 | 234 | $179.57 | 1.0 |
| b15..b16 | 4x | +$615.48 | 5,695.67 | 10.806c | +$12.22 | 143 | $191.94 | 1.0 |
| b18..b23 | 2x | +$1,066.46 | 15,712.16 | 6.788c | +$26.22 | 550 | $494.77 | 1.0 |
| b18..b23 | 4x | +$706.13 | 10,406.69 | 6.785c | +$15.72 | 333 | $454.52 | 1.0 |

Daily-window sums versus continuous inventory:

| scope | queue | continuous total / edge | daily-sum total / edge |
|---|---:|---:|---:|
| b15..b16 | 2x | +$640.65 / 8.737c | +$633.12 / 8.669c |
| b15..b16 | 4x | +$615.48 / 10.806c | +$628.92 / 10.934c |
| b18..b23 | 2x | +$1,066.46 / 6.788c | +$1,107.87 / 6.733c / 617 fills |
| b18..b23 | 4x | +$706.13 / 6.785c | +$727.10 / 6.884c / 345 fills |

Continuous carry did **not** improve the merge-heavy profile.  The daily reset
slightly overstates absolute P&L in the longer b18..b23 scope (+$41.41 at 2x,
$20.97 at 4x), while unit edge is essentially unchanged.  The shorter scope
moves in the opposite direction by a small amount.

## Audit and decision

Independent `audit_replay.py`: **4/4 payloads OK, 0 errors** (`audit.json`,
`audit_b15_b16.json`, logs).  Settlement coverage is 1.0.

**Not promoted.**  Continuous inventory is not a hidden source of merge
alpha, and daily reset does not create a material upward bias in per-share
edge.  Keep the daily replay convention for cross-window A/B; do not add a
continuous-carry arm or change the live candidate from this evidence.
