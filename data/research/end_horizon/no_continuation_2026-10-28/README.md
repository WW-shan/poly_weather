# Low-sleeve NO continuation 150: clean-six 2x gain, not robust (2026-10-28)

## Question

The target address accumulates more NO inventory per condition than our
low85 sleeve.  An earlier, incompletely settled experiment suggested that
keeping a held-NO quote alive (`no_continuation`) might add value.  This
directory re-tests that hypothesis on the current frozen `$5K` low85 at-cap
3c candidate with complete settlement, clean-six and OOS, 2x and 4x FIFO.

Two pre-specified variants are compared with the same baseline:

- `cont150_nocomp`: continuation 150, **no** low YES completion;
- `cont150_comp`: continuation 150, **keep** low at-cap 3c completion.

Only the low-sleeve continuation/completion flags change.  The q sleeve,
low band 0.80-0.85, low size 250, 24-48h, initiation edge 3c, exposure/event
caps, queue stress, weather gate and settlement inputs stay fixed.

## Results

All values are USD except edge (cents per bought share) and maxDD (worst
last-mid window drawdown).

| scope | variant | total | edge | fills | merge P&L | maxDD |
|---|---|---:|---:|---:|---:|---:|
| clean-six 2x | baseline | +$1,324.15 | 6.954c | 638 | +$36.16 | $427.42 |
| clean-six 2x | cont150_nocomp | **+$1,430.28** | **7.711c** | 603 | +$17.71 | $427.42 |
| clean-six 2x | cont150_comp | +$1,395.66 | 7.342c | 636 | +$36.45 | $427.42 |
| clean-six 4x | baseline | +$1,021.47 | 7.745c | 367 | +$23.34 | $386.85 |
| clean-six 4x | cont150_nocomp | +$1,016.82 | **8.067c** | 335 | +$8.34 | $386.85 |
| clean-six 4x | cont150_comp | +$1,011.50 | 7.735c | 370 | +$22.83 | $386.85 |
| OOS 2x | baseline | +$380.50 | 8.692c | 169 | +$6.56 | $130.49 |
| OOS 2x | cont150_nocomp | +$373.41 | **8.939c** | 155 | +$2.66 | $127.94 |
| OOS 2x | cont150_comp | +$359.95 | 8.433c | 171 | +$6.66 | $127.94 |
| OOS 4x | baseline | +$300.83 | 10.574c | 97 | +$3.55 | $117.87 |
| OOS 4x | cont150_nocomp | +$302.14 | **11.020c** | 85 | +$0.42 | $113.77 |
| OOS 4x | cont150_comp | +$296.50 | 10.503c | 99 | +$3.56 | $113.77 |

`cont150_nocomp` is the stronger of the two: clean-six 2x **+$106.13**,
paired 95% CI **[-$5.04, +$40.41]**, t=2.00, 6/6 non-negative windows;
clean-six 4x **-$4.66**, CI **[-$19.40, +$17.85]**; OOS 2x **-$7.09**;
OOS 4x **+$1.31**.  It halves merge P&L and keeps the worst clean-six
drawdown unchanged.

`cont150_comp` keeps merge and fill count, but its clean-six 2x gain is only
**+$71.51**, CI **[-$10.22, +$34.06]**, and it is **-$9.97** at 4x,
**-$20.55** OOS 2x, **-$4.33** OOS 4x.  It is not a robust improvement
either.

The consistent signal is higher unit edge, not higher absolute P&L: both
variants earn more cents per bought share, but the gain is queue-sensitive
and does not survive the 4x/OOS scopes.  This is the same failure mode as
other target-like execution changes: more selective fills improve the
in-sample unit metric but do not produce a stable absolute-P&L upgrade.

## Audit

`audit_replay.py` rebuilt all fills, merges, settlements, marks and quote
evidence from the frozen tape and supplemental settlement cache:

- `cont150_nocomp` + controls: **18/18 OK, 0 errors** (`audit.json`);
- `cont150_comp`: **16/16 OK, 0 errors** (`comp_audit.json`).

All payloads have settlement coverage 1.0 and zero unresolved cost.  The b15
control reproduces the archived baseline exactly at 2x **+$359.684446101**
and 4x **+$301.166883165**.

## Decision

**Watchlist only; do not promote either continuation variant and do not
change PID 73832.**  The earlier NO-continuation line is now resolved: its
2x clean-six gain does not survive 4x and OOS.  The main candidate remains
**low85 at-cap 3c (`b250_atcap3c`)**; project remains **NO-GO for real money
and leverage**.

Artifacts: `summary.json`, `audit.json`, `comp_audit.json`, `replay.sh`,
`comp_replay.sh`, `comp_rest.sh`.
