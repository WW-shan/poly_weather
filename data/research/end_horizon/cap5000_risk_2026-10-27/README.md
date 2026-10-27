# $5K s250 risk-metric rerun (2026-10-27)

This directory re-runs the four frozen 120h s250 windows at a **$5,000**
exposure cap with the current replay code and the frozen resolution sidecar.
It is the audited basis for the minimum recommended live-test size.

Strategy parameters are unchanged from s250:

- q sleeve: 3-12h, NO 0.80-0.95, size 200/67/5 at 0.80/0.90/0.92
- low sleeve: 24-48h, NO 0.80-0.85, size 250, min edge 3c
- shared $500 city-date event cap, 300 conditions, low-first, 2x FIFO
- frozen tape `tape_20261025T1850Z`, frozen settlement
  `resolution_20261026T2042Z`, +72h settlement cutoff

## Verification

All four payloads passed `scripts/audit_replay.py` with the frozen universe,
books, prints, resolution sidecar, and settled cache.  The rerun fills, buy
cost, and realized totals match the old $5K payloads exactly.

## Results

| window | fills | shares | total | edge | flat maxDD | last-mid maxDD | cost maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| w1 | 384 | 12,037.58 | +$1,055.52 | 8.769c | $1,383.22 | $355.24 | $219.82 |
| w2 | 407 | 12,824.45 | +$929.01 | 7.244c | $1,446.23 | $414.71 | $219.82 |
| w3 | 401 | 12,883.66 | +$826.88 | 6.418c | $1,429.70 | $449.57 | $282.40 |
| w4 | 334 | 10,944.90 | +$503.01 | 4.596c | $1,512.31 | $399.09 | $252.63 |
| **total** | **1,526** | **48,690.60** | **+$3,314.42** | **6.807c** | **$1,512.31** | **$449.57** | **$282.40** |

At $5K, the last-mid drawdown is **7.10%-8.99%** and the cost-basis
drawdown is **4.40%-5.65%**.  This retains **92.2%** of the $7.5K total
($3,592.90).  The 30-day event bootstrap maxDD p05 is -$657.30, or
**13.1%** of $5K; the bootstrap has no negative profit paths.

The old flat `eq_mkt` maxDD is retained for comparison only.  It marks stale
books at 0.50 and is not the formal risk basis.

## Decision

$5K is the minimum recommended strategy-test size, not a live-money
authorization.  $3K is too tight: its 30-day maxDD p05 is about 21.9% of
capital, and a single $500 event loss is 16.7%.  The formal gate still
requires fresh 120h/30d forward results and paper/live parity.

## Files

- `raw/w1.json` ... `raw/w4.json`: replay payloads with fill and settlement logs
- `logs/`: replay stdout
- `audit/audit_all.json`, `audit/audit_all.txt`: independent audit results
- `summary.json`: machine-readable per-window and aggregate metrics
