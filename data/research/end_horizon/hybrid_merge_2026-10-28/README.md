# Hybrid edge + small merge tranche (2026-10-28)

## Question

The pure merge-first arm is inferior to the current candidate, but its OOS
drawdown is lower.  Can a **small merge-first tranche** be added to the
current edge-heavy portfolio to keep total/unit edge while reducing drawdown?

## Setup

- Current candidate unchanged: q 200/67/5, 0.80–0.95, 3–12h; low 250,
  0.80–0.85, 24–48h, initiation/completion 3c; `$5K`, 500 event, 300 quotes.
- Add the existing yes sleeve as a merge tranche: NO 0.80–0.90, 3–48h,
  size **5/10/20**, min edge 3c, pair-at-cap, 3c completion.
- Frozen tape, cycle mid-history, gate, settle-during, paper-arrival-filter,
  sweep-dedup, 2x FIFO.  Clean-six b15,b16,b18,b19,b20,b21.
- This is a dose test of the merge tranche, not a new gate or parameter sweep
  of the main candidate.

## Results

### b15 dose

| yes size | total | edge | merge | settle | maxDD |
|---:|---:|---:|---:|---:|---:|
| 0 (base) | +$358.04 | 13.342c | +$8.80 | +$349.24 | $135.30 |
| 5 | +$377.94 | 13.028c | +$10.91 | +$367.03 | $137.58 |
| 10 | +$391.55 | 12.681c | +$13.06 | +$378.49 | $140.69 |
| 20 | +$411.94 | 12.104c | +$17.06 | +$394.88 | $146.31 |

b15 looked promising, so the dose was expanded to clean-six.

### clean-six 2x

| yes size | total | edge | fills | merge | settle | positive | worst maxDD |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 (base) | **+$1,322.50** | **6.939c** | 640 | +$37.04 | +$1,285.47 | 5/6 | $427.42 |
| 5 | +$1,085.95 | 5.265c | 949 | +$60.56 | +$1,025.39 | 5/6 | $434.53 |
| 10 | +$1,050.28 | 4.803c | 975 | +$74.64 | +$975.64 | 5/6 | $440.29 |
| 20 | +$1,034.07 | 4.380c | 992 | +$90.13 | +$943.94 | 5/6 | $461.34 |

## Read

- The b15 gain does **not** survive clean-six.  Every dose lowers total and
  unit edge, and the worst maxDD rises rather than falls.
- More merge tranche increases merge P&L monotonically (+$37 → +$60 → +$75 →
  +$90), but the residual/settlement loss and dilution are larger.  This is
  the same trade-off as the pure merge-first arm, just smaller.
- b16, b19 and b21 are the main losers.  b19's drawdown rises from $427 to
  $435/$440/$461 as the tranche grows.
- Because clean-six fails at the lowest dose, no OOS/4x expansion was run and
  no paper/live profile was created.

## Decision

**Reject the hybrid merge tranche.**  Do not add a yes/merge sleeve to the
main candidate; keep `b250_atcap3c` unchanged.  The result reinforces that
merge is an inventory exit, not a free risk reducer, and that adding merge
volume can dilute the edge that pays for the residual.

## Audit

`audit_replay.py`: **21/21 payloads, 0 errors**; all settlement coverage 1.0.
Aggregate: `summary.json`; audit: `audit.json`.

Status: **historical replay evidence only; NO-GO for real money.**
