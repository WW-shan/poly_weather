# Cheap YES 0.05-0.10 diagnostic (2026-10-28)

## Question

The target has a visible cheap-YES 0.05–0.10 entry band.  In the committed
8-window pair sample (`target_pair_selection_8w_2026-10-27`) that band had
**+$429.59 / 4.341c** and **83.23%** completion (161 conditions, 134
completed).  This diagnostic asks whether a standalone copy of that first-leg
behavior works for us after queue, residual inventory and settlement.

## Inputs

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Supplemental settlement:
  `target_low90_cycle_2026-10-28/supplement_resolution_20261028/`
- `--mid-hist-mode cycle`, 30-second cycles, frozen p_yes,
  paper-arrival filter, sweep dedup
- Standalone cheap-YES pair-init sleeve; 2x/4x FIFO

## Results

| scope | queue | fills | buy cost | merge P&L | residual YES | total | edge | audit coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b18 | 2x | 27 | $27.10 | +$0.68 | 70 shares | **−$4.88** | −4.269c | 1.000 |
| b18..b23 | 2x | 201 | $199.09 | +$5.19 | 177 shares | **−$9.67** | −1.171c | 0.987 |
| b18..b23 | 4x | 126 | $134.73 | +$3.85 | 95 shares | **−$8.90** | −1.664c | 0.986 |

Our completion is only about **20%**, far below the target's 83.23%.  The
small pair lock is consumed by residual YES losses, so the sleeve is negative
in all three scopes.  The 0.987/0.986 coverage payloads leave only $0.44 of
unresolved cost; there is no missing large winner supporting a positive
result.

The generated `.log` files predate a display fix: their `settle_cov` line was
computed as `settled_cost / residual_cost` and can exceed 100%.  It was not
the gate coverage.  The authoritative field is `summary.settlement_coverage`
(0.987/0.986/1.000) and the independent `audit_replay.py` result; the logs are
retained as execution traces, not as settlement-coverage evidence.

## Audit and decision

Independent `audit_replay.py`: **3/3 payloads OK, 0 errors** (`audit.json`,
`audit.log`).

**Rejected.**  Do not add a cheap-YES sleeve to the live or paper profile.
The target's cheap-YES residual cannot be copied without its completion rate
and residual selection; adding the first leg alone loses money.

Follow-up: a six-day b18..b23 2x control that adds at-cap completion is in
`../cheap_yes_atcap_6d_2026-10-28/`.  It moves merge/buy only 12.11%→12.60%
and total −$5.57→−$9.52, so the at-cap variant is closed as well.
