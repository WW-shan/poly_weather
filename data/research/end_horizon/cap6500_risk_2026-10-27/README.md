# $6.5K s250 risk-metric rerun (2026-10-27)

This directory re-runs the four frozen 120h s250 windows at a **$6,500**
exposure cap with the current replay code.  It exists because the earlier
$6.5K payloads were generated before the intra-window settlement sidecar was
added; `audit_replay.py` correctly rejects those old payloads as non-auditable.

The new payloads keep the same strategy parameters as the s250 arm:

- q sleeve: 3-12h, NO 0.80-0.95, size 200/67/5 at 0.80/0.90/0.92
- low sleeve: 24-48h, NO 0.80-0.85, size 250, min edge 3c
- shared $500 city-date event cap, 300 conditions, low-first, 2x FIFO
- frozen tape `tape_20261025T1850Z`, frozen settlement
  `resolution_20261026T2042Z`, +72h settlement cutoff

## Verification

All four payloads passed `scripts/audit_replay.py` with the frozen universe,
books, prints, resolution sidecar, and settled cache:

```
audited=4 failed=0
```

The new fills, buy cost, and realized totals match the old payloads exactly;
the rerun adds `resolution_ts` to every intra-window settlement and the new
`maxdd_mkt_last_mid` / `maxdd_mkt_cost` / coverage fields.

## Results

| window | fills | shares | total | edge | flat maxDD | last-mid maxDD | cost maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| w1 | 420 | 13,324.87 | +$1,086.57 | 8.154c | $1,601.43 | $355.24 | $284.09 |
| w2 | 438 | 14,005.93 | +$954.32 | 6.814c | $1,633.66 | $477.79 | $284.09 |
| w3 | 447 | 13,755.30 | +$917.99 | 6.674c | $1,639.64 | $467.07 | $284.09 |
| w4 | 402 | 12,144.76 | +$552.95 | 4.553c | $1,644.07 | $400.28 | $252.63 |
| **total** | **1,707** | **53,230.86** | **+$3,511.83** | **6.597c** | **$1,644.07** | **$477.79** | **$284.09** |

At $6.5K, the last-mid drawdown is **6.16%-7.35%** and the cost-basis
drawdown is **3.89%-4.37%**.  This retains **97.7%** of the $7.5K total
($3,592.90) with a small reduction in exposure.

The old flat `eq_mkt` maxDD is retained for comparison only.  It marks stale
books at 0.50 and is not the formal risk basis.

## Decision

This is historical replay evidence, not a forward gate and not a live-money
authorization.  The $5K arm remains the minimum recommended live-test size;
$6.5K is an intermediate capacity control.  The formal gate still requires
fresh 120h/30d forward results and paper/live parity.

## Files

- `raw/w1.json` ... `raw/w4.json`: replay payloads with fill and settlement logs
- `logs/`: replay stdout
- `audit/audit_all.json`, `audit/audit_all.txt`: independent audit results
- `summary.json`: machine-readable per-window and aggregate metrics
