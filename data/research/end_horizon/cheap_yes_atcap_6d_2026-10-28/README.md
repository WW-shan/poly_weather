# Cheap YES + at-cap completion, 6-day control (2026-10-28)

## Question

The target's cheap-YES 0.05-0.10 first-leg band had 83.23% completion in the
committed 8-window sample.  The previous standalone replay completed only
about 20%.  Does lifting the held-YES completion bid to the highest maker
price that still locks 3c recover the difference?

## Configuration

- Continuous b18..b23 interval: `2026-10-18T12:00:00Z` .. `2026-10-24T12:00:00Z`
- Cheap YES mid 0.05-0.10, size 5, 24-48h, max init leg 0.85,
  `--allow-single-leg`, pair cap 0.98, min edge 1c
- `--queue --queue-mult 2 --sticky --cycle 30 --book-age 300`
- Frozen tape `tape_20261025T1850Z` and supplemental resolution sidecar
- 2x FIFO; `atcap` adds only `--pair-at-cap --pair-complete-min-edge 0.03`

This is a research-only variant.  No paper/live profile was changed.

## Results

| variant | fills | buy shares | merged/buy | merge P&L | settle P&L | total | residual YES | coverage | worst last-mid maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| base | 214 | 875.39 | 12.11% | +$3.10 | -$8.67 | **-$5.57** | 204.29 sh | 0.9785 | $18.51 |
| at-cap 3c | 212 | 881.12 | 12.60% | +$4.11 | -$13.63 | **-$9.52** | 210.98 sh | 0.9785 | $18.90 |

At-cap raises merge/buy by only **0.49 percentage points** and makes total
P&L worse by **-$3.95**.  It does not reproduce the target's completion rate;
the residual YES inventory is still about 204-211 shares.  Because the 2x
control is already negative, we do not expand to 4x or treat this as a
candidate.

The 0.9785 settlement coverage leaves only **$1** unresolved cost in each
payload; it is not a missing-winner artifact.  The old `.log` line named
`settle_cov` was a display bug; the authoritative field is
`summary.settlement_coverage`.

## Audit and decision

`audit_replay.py`: **2/2 payloads OK, 0 errors** (`audit.json`, `audit.log`).

**Rejected; close the cheap-YES at-cap branch.**  Do not add a cheap-YES
sleeve, and do not alter `b250_atcap3c` from this evidence.  The target's
completion advantage is not reproduced by a simple completion-price lift.
