# Strict book-coverage recomputation (2026-10-29)

> **Drawdown note:** the `maxDD` columns in this file use the replay's
> conservative missing-book mark, not settlement-realized cash.  For the
> primary realized metric use `../realized_drawdown_2026-10-29/README.md`.

## Why this file exists

The sleeve-isolation result mixed windows whose frozen book coverage was good
with windows where a large part of the book tape was missing.  This directory
recomputes the comparison after enforcing a strict coverage rule.  It does not
run a new strategy or relax any fill/settlement gate.

Strict rule: include only windows with at least 90% fresh-book coverage.
Coverage is the reproducible 600s fresh-time metric (b15/b16/b21 are
98.4%/96.2%/99.1%, not 100%).

| window | fresh-book coverage | strict 5 | strict 4 |
|---|---:|---|---|
| b14 | 58.2% | excluded | excluded |
| b15 | 98.4% | included | included |
| b16 | 96.2% | included | included |
| b17 | 67.4% | excluded | excluded |
| b18 | 88.8% | excluded | excluded |
| b19 | 100% | included | included |
| b20 | 91.9% | included | excluded |
| b21 | 99.1% | included | included |

`strict 5` = b15,b16,b19,b20,b21.  `strict 4` removes the borderline b20 window.
All figures are recomputed from already-audited **5K** replay payloads:
low-only from `sleeve_isolation_2026-10-28`, combined from
`tickfix_2026-10-28/current` (16/16 audit, 0 errors).  The old combined
7.5K numbers are not used in this table.

## Strict 5 windows, 2x FIFO

| arm | fills | buy$ | shares | total | edge/share | positive | worst window maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| low-only s250 at-cap 3c | 145 | $5,945.04 | 7,516.37 | **+$773.07** | **10.285c** | **5/5** | **$379.72** |
| combined b250_atcap3c | 532 | $12,952.07 | 16,132.92 | +$1,012.84 | 6.278c | 4/5 | $1,114.38 |

Combined has higher absolute P&L but is negative in b21.  Low-only is positive
in every strict window and has roughly one third of the worst drawdown.

## Strict 4 windows, 2x FIFO

| arm | fills | buy$ | shares | total | edge/share | positive | worst window maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| low-only s250 at-cap 3c | 89 | $4,641.80 | 5,767.18 | **+$512.47** | **8.886c** | **4/4** | **$379.72** |
| combined b250_atcap3c | 389 | $10,584.43 | 13,092.76 | +$621.42 | 4.746c | 3/4 | $1,114.38 |

The same ordering holds after removing b20.  Combined's b21 loss is not a
coverage artefact.

## Queue stress, 4x FIFO

| arm | strict 5 total / edge | strict 4 total / edge | positive |
|---|---:|---:|---:|
| low-only s250 at-cap 3c | +$741.17 / 13.585c | +$625.32 / 13.517c | 5/5, 4/4 |
| combined b250_atcap3c | +$825.19 / 7.251c | +$648.84 / 6.434c | 5/5, 4/4 |

At 4x queue stress low-only keeps about 96% of combined's strict-4 absolute
P&L with about twice the unit edge and materially lower mark-to-market drawdown.

## Already-settled OOS b24

| queue assumption | low-only s250 | combined b250_atcap3c |
|---|---:|---:|
| 2x | +$161.17 | -$105.96 |
| 4x | +$153.71 | -$71.26 |

The b24 OOS loss is specific to the combined high-band sleeve.  This is the
strongest evidence for treating low-only as the risk-first candidate and
combined as the absolute-P&L candidate, not as interchangeable strategies.

## Decision

- **Low-only s250 at-cap 3c is the risk-first candidate.**  It is positive in
  all strict windows at both queue assumptions and in b24 OOS.
- **Combined b250_atcap3c remains the absolute-P&L candidate.**  It earns more
  dollars on the good windows but carries a negative strict window and a much
  larger drawdown.
- **Neither is approved for real money.**  Historical evidence is still only
  nine settled windows (plus strict subsets), and the independent forward gate
  has not passed.

## Current paper/live checks (2026-10-29 Asia/Shanghai)

- Low-only profile is frozen and its paper v2 config matches exactly.
- At 00:13 CST the live quote preview matched the paper active rows exactly
  (7/7, no missing/extra rows, no off-grid or undersized orders).
- Low-only fill audit: 2 fills, 0 violations, 0 pair-cap violations; ledger
  audit: 0 real mismatches.
- Official forward clock for the low-only arm:
  `2026-10-28T16:09:56Z` (2026-10-29 00:09:56 CST).  The 120h gate is due
  `2026-11-02T16:09:56Z`; the 30-day gate is due `2026-11-27T16:09:56Z`.
- There are no live fills, so fill-level paper/live parity is **not yet
  proven**.  Quote-plan parity is proven for the checked snapshots.

The forward clock was started at first official observation.  The arm had
quoted before it was registered, but those earlier cycles are intentionally not
counted; backdating would fabricate forward evidence.
