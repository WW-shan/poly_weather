# $1K proportional live-smoke replay (2026-10-27)

This directory tests the smallest practical live-smoke size by scaling the
current B s150 configuration down by roughly 1/7.5, instead of only lowering
the exposure cap while leaving order sizes unchanged.

## Configuration

- shared cap: **$1,000**
- city-date event cap: **$67**
- quote cap: **75** conditions
- q sleeve: 3-12h, NO 0.80-0.95, base/fav **25**, premium **10** at 0.90-0.92,
  tail **5** at 0.92-0.95
- low sleeve: 24-48h, NO 0.80-0.85, size **20**, min edge **3c**
- 2x FIFO queue, low-first, post-only maker NO bids
- frozen tape `tape_20261025T1850Z`, frozen settlement
  `resolution_20261026T2042Z`, +72h settlement cutoff

The q premium/tail and low sizes are at or above the exchange minimum of 5
shares.  This is why $1K is the practical floor; $500 would put the low sleeve
at 10 shares and make fixed costs/rounding a larger share of the result.

## Results

| window | fills | shares | total | edge | last-mid maxDD | cost maxDD |
|---|---:|---:|---:|---:|---:|---:|
| w1 | 337 | 3,642.86 | +$248.58 | 6.824c | $80.41 (8.04%) | $74.79 (7.48%) |
| w2 | 333 | 3,752.77 | +$264.83 | 7.057c | $85.72 (8.57%) | $59.50 (5.95%) |
| w3 | 318 | 3,668.34 | +$229.68 | 6.261c | $81.54 (8.15%) | $59.50 (5.95%) |
| w4 | 248 | 2,791.02 | +$128.95 | 4.620c | $103.02 (10.30%) | $70.53 (7.05%) |
| **total** | **1,236** | **13,854.99** | **+$872.05** | **6.294c** | **$103.02 (10.30%)** | **$74.79 (7.48%)** |

All four windows are positive.  The worst window is **+$128.95**.  The
last-known-mid drawdown is **$80-$103 (8.0%-10.3% of capital)**; the
cost-basis drawdown is **$59.50-$74.79 (6.0%-7.5%)**.  The flat `eq_mkt`
fallback is not used for the risk verdict.

Relative to the audited $5K cap-only rerun (s250, low250; +$3,314.42, 6.807c,
last-mid maxDD $449.57), the $1K proportional profile retains **26.3% of profit**,
**92.5% of unit edge**, and **22.9% of absolute drawdown**.  The percentage
drawdown is slightly higher (10.3% vs 9.0%), which is expected from fixed
minimum sizes; absolute loss is about one quarter.

The $5K comparison is approximate rather than a pure size scaling: that rerun
kept the s250 low sleeve at 250 shares, while this $1K profile uses B s150's
low sleeve at 20 shares.  The q sleeve and the exposure-only cap change are
the common part; the low-size difference is small in dollars but is not an
exact one-variable comparison.

No 30-day bootstrap is reported for this profile.  The four 120h windows
overlap, so resampling unique city-date keys would double-count the same
event across windows and overstate the 30-day path.  The 30-day tail remains
an out-of-sample forward question, not a historical resampling claim.

## Audit

`scripts/audit_replay.py` independently checked all four payloads against the
frozen books, prints, universe, resolution sidecar, and settled cache:

```text
[OK] raw/w1.json
[OK] raw/w2.json
[OK] raw/w3.json
[OK] raw/w4.json
audited=4 failed=0
```

## Decision

This is historical replay evidence, not a live-money authorization.  It shows
that **$1K is a viable technical/strategy smoke size** with the current edge
and a worst observed drawdown near $100.  It does **not** replace a 72h/120h
forward gate or fill-level paper/live parity.

A separate $1K paper arm was started on 2026-10-27 20:04 CST:

`data/shadow_combined_q25_low_s20_c67_lowfirst_8095`

It recorded its first nonzero quotes at **20:06:47 CST**; the official 72h
and 120h clocks start there.  The existing B/s250/s300 arms were not restarted
or modified.
