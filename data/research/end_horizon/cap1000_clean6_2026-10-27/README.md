# $1K proportional clean-six final-settlement replay (2026-10-27)

This is the $1K smoke-size arm replayed on the six higher-coverage daily
windows (`b15`, `b16`, `b18`, `b19`, `b20`, `b21`).  All six windows were
rerun to the frozen final cutoff `2026-10-26T20:42:00Z`; the prior +72h
payloads are preserved under `raw_pre_final/` for provenance.

## Configuration

- exposure **$1,000**, city-date event cap **$67**, quote cap **75**
- q sleeve: 3-12h, NO 0.80-0.95, base/fav **25**, premium **10**, tail **5**
- low sleeve: 24-48h, NO 0.80-0.85, size **20**, min edge **3c**
- 2x FIFO queue, low-first, post-only maker NO bids, weather gate on
- frozen tape and frozen settlement; final cutoff above

## Results

| window | fills | shares | total | edge | coverage | last-mid maxDD | cost maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| w15 | 81 | 861.74 | +$106.10 | 12.312c | 100% | $21.03 | $0.00 |
| w16 | 106 | 1,223.47 | +$76.35 | 6.240c | 100% | $30.64 | $0.00 |
| w18 | 88 | 833.97 | +$66.55 | 7.980c | 100% | $20.99 | $0.00 |
| w19 | 70 | 920.54 | +$24.43 | 2.654c | 100% | $66.76 | $0.00 |
| w20 | 86 | 910.42 | +$91.96 | 10.101c | 100% | $18.88 | $0.00 |
| w21 | 81 | 746.32 | -$28.53 | -3.823c | 100% | $37.75 | $30.53 |
| **total** | **512** | **5,496.45** | **+$336.86** | **6.129c** | **100%** | **$66.76 (6.7%)** | **$30.53 (3.1%)** |

Five of six windows are positive.  Excluding `b18` (88.8% book coverage),
the five-window result is **+$270.30 / 4-of-5**; excluding `b18` and `b20`,
the four-window result is **+$178.35 / 3-of-4**.  The sign is stable in these
coverage sensitivities, unlike the s250 absolute-vs-target ranking.

This is **not** the same scope as the earlier four overlapping 120h windows
(`+$872.05`).  Daily windows have much less compounding and inventory time;
do not compare the absolute totals directly.  The $1K figure is a technical
smoke-size estimate, not a target-address outperformance claim.

## Audit

All six payloads pass `scripts/audit_replay.py` against the frozen books,
prints, universe, resolution times, and settlement cache:

```text
audited=6 failed=0
```

See `audit.json` for the independent rebuilt fills, settlement, quote/book
provenance, and drawdown checks.

## Decision

The $1K clean-six evidence is positive and its observed drawdown is small
enough for a smoke test, but it does **not** authorize real money.  The
registered forward gate remains the 72h point **2026-10-30 20:06:47 CST**
and the 120h robustness point **2026-11-01 20:06:47 CST**.  Live/paper parity
and settlement coverage must pass before any real order.
