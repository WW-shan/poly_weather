# Cheap-YES execution gap (2026-10-28)

## Question

The target's cheap-YES 0.05-0.10 band completes **83-85%** of first-leg
conditions.  Our maker-only at-cap replay completed only **13%**.  Does the
gap come from the target using taker completion, and does taker completion
make the sleeve profitable after weather taker fees?

This is a research diagnostic.  No paper/live profile or running arm was
changed.

## Inputs and configuration

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Settlement supplement:
  `data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028/`
- Continuous interval: `2026-10-18T12:00:00Z` .. `2026-10-24T12:00:00Z`
- Cheap YES mid 0.05-0.10, size 5, 24-48h, max init leg 0.85,
  `--allow-single-leg`, pair cap 0.98, min edge 1c
- `--queue --queue-mult 2/4 --sticky --cycle 30 --book-age 300`
- Taker completion: `--complete-naked --complete-max-cost 0.98` or `0.99`
- No maker at-cap flag in this diagnostic; this isolates the taker-completion
  path from the previously rejected at-cap maker branch.

The replay's `complete_naked` path buys the missing leg at the displayed
opposite ask.  It is a taker fill, not a tape print.  The audit therefore
checks the quote book/ask and book freshness, not print provenance, for these
fills.

## Results

All no-fee economics are independently audited.  The fee column is a
post-hoc weather taker-fee estimate; see the fee model below.

| variant | queue | fills | buy$ | merged/buy | merge$ | settle$ | total$ | condition completion | taker fee | net after fee | net edge |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| taker c98 | 2x | 843 | 1,509.09 | 40.0% | +41.77 | -32.93 | **+8.84** | **65.1%** | -4.45 | **+4.39** | **0.117c** |
| taker c99 | 2x | 961 | 1,800.64 | 42.1% | +33.53 | -29.13 | **+4.40** | **72.8%** | -5.48 | **-1.08** | **-0.025c** |
| taker c98 | 4x | 834 | 1,488.55 | 40.0% | +40.50 | -32.19 | **+8.31** | **64.8%** | -4.37 | **+3.94** | **0.107c** |

Other metrics:

| variant | residual shares | maxDD last-mid | settlement coverage | positions |
|---|---:|---:|---:|---:|
| taker c98 2x | 289.1 | $5.14 | 96.12% | 372 |
| taker c99 2x | 262.4 | $6.21 | 95.80% | 372 |
| taker c98 4x | 287.5 | $5.34 | 96.07% | 369 |

The target's cheap-YES conditions are not one-shot 5-share fills.  In the
committed 8-window sample the median condition has about **8 YES buys and 8
NO buys**, and median **47 YES shares / 44 NO shares**.  Our replay's median
is **5 YES / 5 NO shares per condition**.  Taker completion raises the
condition completion rate, but it does not reproduce the target's repeated
accumulation or its residual selection.

## Fee model

Weather markets use `feeSchedule = {rate: 0.05, takerOnly: true,
rebateRate: 0.25}`.  The replay payloads are no-fee.  For each completion fill
we subtract the weather taker fee:

> `fee = size * price * 0.05 * price * (1 - price)`

Maker fills have zero fee.  The resulting net is a derived diagnostic, not a
field independently rebuilt by `audit_replay.py`; the underlying no-fee
payload is audited.

## Audit

`audit_replay.py` on all three payloads: **3/3 OK, 0 errors**.  The completion
fill log now records `asset`, `side`, and `wallet`, and the audit no longer
requires a tape print for a taker completion.  Targeted regression:
`python3 -m pytest -q scripts/test_audit_replay.py scripts/test_pair_replay_queue.py`
-> **122 passed**.

Two separate five-level ladder diagnostics (two-sided and one-sided) were
discarded: independent audit found pair-cap and max-event reconciliation
failures, so their P&L is not used as evidence.

## Decision

**Do not add a cheap-YES taker-completion sleeve to paper/live.**  Taker
completion closes most of the completion-rate gap (13% -> 65-73%), but after
weather taker fees the best variant earns only **+$4.39 over six days** on
about **$1.5K buys (0.117c/share)**; c99 is negative after fees.  The target's
cheap-YES result is driven by repeated accumulation and residual selection,
not by a free merge button.  This is consistent with the earlier conclusion:

> **merge is an inventory exit, not a risk-free alpha.**

The main candidate remains `b250_atcap3c`; the project remains NO-GO for real
money.
