# Lowest-temperature market check (2026-10-28)

## Question

The refreshed target closed-position history shows recent lowest-temperature
trades.  Does that open a useful market for our desk, or is it only target
liquidity?

## Target closed delta

Source: union of the old `data/target_closed.jsonl` and the fresh
`data/target_closed_2026-10-28.jsonl`.  This is a **delta of newly closed
positions**, not a lifetime wallet total; the fresh API scan hit the 65k tail
limit and the open-position refresh was incomplete (17,649 unique rows before
saturation), so neither is used for lifetime P&L.

- Newly closed lowest positions: **293 rows / 16,602 shares / +$1,211.17 /
  +7.295c**.
- Recent endDate >= 2026-10-20: **223 rows / 11,810 shares / +$1,403.09 /
  +11.88c**.
- By NO band (all 293 rows):

| NO band | rows | shares | P&L | edge |
|---|---:|---:|---:|---:|
| 0.80–0.85 | 36 | 2,418 | +$299.57 | +12.388c |
| 0.85–0.90 | 23 | 1,126 | +$184.28 | +16.370c |
| 0.90–0.95 | 75 | 3,445 | -$5.05 | -0.147c |
| 0.95–1.00 | 29 | 840 | +$7.92 | +0.942c |

The target's lowest 0.80–0.90 sample is positive, but it is only 59 rows /
3,544 shares and the realizedPnl field includes the target's merge/conversion
accounting, not a clean settlement-only measure.

## Our tape

Replay: `--family lowest`, low sleeve only, NO 0.80–0.90, 24–48h, size 20,
min edge 3c, pair-at-cap 3c, `$5K`, 2x FIFO, same frozen tape and gate.

| window | lowest prints | quoted conditions | quotes | fills | total |
|---|---:|---:|---:|---:|---:|
| b15 | 1,501 | 2,148 | 5,313 | **0** | $0.00 |
| b16 | 1,483 | 2,148 | 9,392 | **5** | -$13.75 |
| b18 | 2,184 | 2,148 | 1,566 | **0** | $0.00 |

The tape has 2,148 lowest conditions but only 1.5–2.2k prints/day and almost no
print reaches our bid inside the 0.80–0.90 / 24–48h band.  b16's five fills
merge 8 shares and leave 60.94 NO shares; the residual settles -$14.39, total
-$13.75.  This is capacity failure, not a bad price-band result.

## Read and decision

- The target's lowest 0.80–0.90 P&L is real in its own wallet but does not
  transfer to our tape: our fill model gets 0/5/0 fills across three windows.
- Do **not** add a lowest sleeve, do not change the highest-temperature
  candidate, and do not create a new gate.  Keep lowest on the post-gate
  watchlist only, as before.
- The refreshed target open file is incomplete; do not use it for totals.

## Audit

`audit_replay.py`: **3/3 payloads, 0 errors**.  Aggregate: `summary.json`;
audit: `audit.json`.

Status: **diagnostic only; NO-GO for real money.**
