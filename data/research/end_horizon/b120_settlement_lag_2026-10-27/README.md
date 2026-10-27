# B 120h settlement-lag audit (2026-10-27)

This directory records a controlled correction to the B 120h gate coverage
test.  It does **not** change any strategy parameter, fill, position, or
settlement winner.

## Question

The frozen 120h B windows had 1,794 fills and +4.299c realized edge, but the
headline total was +3.485c because positions near the window end were marked
unsettled.  The gate counted every position whose `endDate + 1h` had passed as
due, even when the normal UMA/CLOB resolution delay was still in progress.

## Method

The four frozen 5-day windows were replayed with the exact same start, end,
tape, config, fills and settlement inputs.  Only the final `--settle-cutoff`
was shifted:

- baseline: cutoff = window end
- +48h: cutoff = window end + 48h
- +72h: cutoff = window end + 72h

The first attempted +48h orchestration accidentally changed `--end` as well;
that run is not used.  The corrected run keeps `--end` unchanged and is the
source of `plus48` below.

## Result

| scope | fills | shares | realized | mark | total | realized edge | total edge | min coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 1,794 | 50,858.19 | +$2,186.31 | -$413.91 | +$1,772.39 | 4.299c | 3.485c | 77.75% |
| cutoff +48h | 1,794 | 50,858.19 | +$3,056.05 | $0.00 | +$3,056.05 | 6.009c | 6.009c | 92.77% |
| cutoff +72h | 1,794 | 50,858.19 | +$3,104.88 | $0.00 | +$3,104.88 | 6.105c | 6.105c | 99.34% |

All four windows are positive in every scope.  maxDD ($1,619.20), max
inventory ($5,388.97) and max event inventory ($499.996) are unchanged.

The observed `closedTime - endDate` lag for the 349 filled conditions is:

- p50 17.3h
- p95 44.6h
- p99 46.1h
- max 63.0h
- 98.85% within 48h

## Decision

The B 120h gate now uses a **72h settlement lag** for coverage only:

- edge floor stays 4.0c realized
- fills stay >=200
- buy stays >=$2,000
- equity >0 and maxDD <25% cap stay unchanged
- 30d gate and its 4.0c floor stay unchanged

`carry_gate.py --settle-lag-hours 72` excludes positions whose `endDate + 1h`
is newer than `now - 72h` from the coverage denominator; they are reported as
`future_open`.  The default is 0 for all historical callers.

This is a settlement-timing correction, not a strategy threshold change.  The
forward gate is still due on 2026-10-31T19:17:25Z and has not passed.

## 30-day event risk (diagnostic)

Using the eight frozen 24h windows with 72h settlement (`72h__b__14..21`),
20,000 event-bootstrap paths at $7,500 capital and a 25% drawdown cap:

| metric | event bootstrap | day-block bootstrap |
|---|---:|---:|
| profit median | +$4,670 | +$4,164 |
| profit p05 | **+$2,976** | **+$3,189** |
| profit p01 | +$2,282 | +$2,790 |
| worst path | +$484 | +$1,823 |
| negative paths | **0%** | **0%** |
| maxDD p05 | -$616 | -$253 |
| maxDD breach | **0%** | **0%** |

The observed event set has 223 events, mean +$5.24, median +$3.45, p05
-$29.02, worst -$168.00.  Unresolved cost is $216.36 and is subtracted on day
one.  This is a realized-event lower bound; it excludes intraday marks and is
not the 30d forward gate.

Base5 has a higher event-bootstrap p05 (+$8,788) but only 3/4 120h windows at
the 200-fill capacity line; B has 4/4 and lower absolute p05.  This is the
capacity/edge tradeoff already recorded in the research notes.

## Queue stress (120h w1, +72h settlement)

The same frozen 5-day window, configuration and settlement cutoff, changing
only the FIFO queue multiplier:

| queue | fills | shares | realized | edge | coverage | maxDD | maxinv |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 2x | 433 | 12,297.98 | +$893.15 | 7.263c | 100% | $1,475.28 | $4,164.79 |
| 3x | 329 | 10,213.85 | +$823.17 | 8.059c | 100% | $1,304.85 | $3,664.16 |
| 4x | **249** | 8,728.84 | **+$793.09** | **9.086c** | 100% | $1,196.97 | $3,302.32 |

Even at 4x queue depth, the 120h window still has **249 fills > 200** and a
positive 9.086c edge.  Fewer optimistic fills improve unit edge and reduce
inventory/drawdown, so the capacity line is not dependent on the 2x
assumption.  This is still a print-fill model, not real execution.

Across all four 120h windows (+72h settlement):

| queue | fills | shares | realized | edge | maxDD | maxinv |
|---:|---:|---:|---:|---:|---:|---:|
| 2x | 1,794 | 50,858.19 | +$3,104.88 | 6.105c | $1,619.20 | $5,388.97 |
| 3x | 1,358 | 41,857.91 | +$2,754.57 | 6.581c | $1,353.95 | $4,350.38 |
| 4x | **1,040** | 35,567.36 | **+$2,515.95** | **7.074c** | $1,231.86 | $3,700.39 |

Every 4x window still has **249–273 fills**, positive realized P&L, and
coverage >=99.2%.  The queue stress therefore supports the 200-fill capacity
line across all four windows, not just w1.

## Event-cap control

Same four 120h windows and +72h settlement, only `max_event` changed:

| event cap | fills | shares | realized | edge | maxDD | max event |
|---:|---:|---:|---:|---:|---:|---:|
| $500 | 1,794 | 50,858.19 | +$3,104.88 | 6.105c | $1,619.20 | $500.00 |
| $750 | 1,822 | 52,295.71 | +$3,102.70 | 5.933c | $1,696.88 | $718.60 |

The larger cap adds only 28 fills / 1,437 shares and slightly reduces realized
profit; edge falls 0.172c and maxDD rises.  The current $500 event cap is
retained.

## Low-band expansion control

The updated target sample (97 files) shows 24-48h target 0.80-0.90 at
**+9.90c**, but that is the target's own fill selection.  Our current B,
expanded from low 0.80-0.85 to 0.80-0.90 on the same frozen tape:

| scope | baseline | expanded |
|---|---:|---:|
| 8w realized | 5.13c | 4.02c |
| OOS realized | 7.18c | 3.10c |
| 8w+OOS realized | 5.49c | 3.83c |

The marginal expansion is only about +0.95c/share and consumes shared
inventory/cap.  The expansion is rejected; the target prior is not
transferable through our maker fill model.

Evidence: `summary.json`; raw replay outputs were kept under `/tmp` for this
audit and are reproducible from the frozen manifest with only the settlement
cutoff changed.
