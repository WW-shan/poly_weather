# low90 b23 settlement supplement (2026-10-28)

## Problem

The frozen `resolution_20261026T2042Z` cache has no winner for four b23
conditions that the low90 run held.  The replay therefore reported
`due_open_cost=646.802` and settlement coverage **0.78899** at 2x /
**0.74199** at 4x.  Those are not missing fills; they are missing final
winners.

## Evidence

The four conditions and their held NO shares/cost are:

| condition | NO shares | NO cost | Gamma closedTime | winner |
|---|---:|---:|---|---|
| `0x679aa3e9...a3ca1` | 155.168 | $138.10 | 2026-10-26 06:12:51Z | NO |
| `0x7d53623b...be23e2a` | 59.510 | $51.77 | 2026-10-26 05:11:52Z | NO |
| `0x802aa12e...c4fd4` | 266.249 | $239.43 | 2026-10-26 06:12:51Z | NO |
| `0xab9ab139...1e911` | 250.000 | $217.50 | 2026-10-26 05:12:52Z | NO |

All four resolution times are before the frozen cutoff
`2026-10-26T20:42:00Z`, so booking their winners is causal.  The current
`data/settled_cache.json` contains all four definite `{"yes": false,
"no": true}` outcomes; the frozen cache simply missed them.

## Supplement

`settled_cache.json` is the frozen cache plus exactly these four winners.
`resolution_times.json` is the frozen sidecar (it already contains the four
closedTime values).  `manifest.json` records the added keys and SHA-256
digests; no clean-six or q-sleeve input was changed.

## Replay result

| b23 | old total | corrected total | old coverage | corrected coverage | corrected edge |
|---|---:|---:|---:|---:|---:|
| 2x | +$221.06 | **+$305.19** | 0.78899 | **1.000** | 7.754c |
| 4x | +$128.56 | **+$202.96** | 0.74199 | **1.000** | 7.744c |

Both corrected payloads pass `audit_replay.py` **1/1, 0 errors** with the
supplemental cache and the frozen tape.

## Decision

This fixes a data error; it does not promote low90.  The corrected OOS
b22+b23 totals are **+$448.43 / 7.121c** at 2x and **+$396.36 / 8.974c** at
4x, versus the low85 at-cap 3c baseline **+$381.33 / 8.463c** and
**+$303.68 / 10.536c**.  Low90 now has more absolute P&L, but it still buys
more shares, has lower unit edge, and has worse worst-window maxDD
(**$1,096.94** vs **$737.96** at 2x; **$800.10** vs **$463.16** at 4x).
The clean-six b20 event remains negative in the low90 arm.  Keep
**low85 at-cap 3c** as the main candidate.  The original low90 README's
"b23 under-settled" statement is superseded by this directory.
