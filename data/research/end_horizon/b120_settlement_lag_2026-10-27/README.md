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
