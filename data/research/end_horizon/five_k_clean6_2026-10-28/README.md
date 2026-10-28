# $5K at-cap clean-six replay (2026-10-28)

> **Tickfix correction (2026-10-28):** after fixing the universe-vs-book tick
> bug in `shadow.make_quotes`, the current candidate clean-six totals are
> **+$1,322.50 / 6.939c at 2x** and **+$1,021.12 / 7.742c at 4x**.  The
> original +$1,324.15 / +$1,021.47 differ only in the b15 window and are
> retained as pre-tickfix historical evidence.  OOS +$380.50 / +$300.83 is
> unchanged.  See `../tickfix_2026-10-28/` and
> `../merge_first_2026-10-28/README.md`.

## Question

The earlier `$5K` at-cap result covered only the b22/b23 out-of-sample
windows.  The clean-six result was still the `$7.5K` profile.  This run asks
whether the same at-cap candidate keeps its edge when the exposure cap is
`$5,000` on the six clean windows, including the pessimistic 4x FIFO stress.

This is a capacity/risk check, not a new strategy and not a live-money
authorization.

## Inputs and invariant configuration

- Frozen tape: `data/research/_frozen/tape_20261025T1850Z/`
- Supplemental settlement cache:
  `data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028/`
- Windows: `b15,b16,b18,b19,b20,b21`, half-open `[12:00Z, next 12:00Z)`
- `--exposure 5000 --max-event 500 --max-quotes 300`
- q sleeve: 3–12h, NO 0.80–0.95, sizes 200/67/5
- low sleeve: 24–48h, NO 0.80–0.85, size 250, initiation edge 3c
- low pair completion at cap, minimum locked edge 3c
- `--gate --settle-during --paper-arrival-filter --sweep-dedup`,
  `--mid-hist-mode cycle`, 30-second cycles, 2x/4x FIFO

All 12 payloads have the same strategy/config fingerprint except the
expected window and queue multiplier.  The supplemental settlement cache is
the same one used for the corrected low90 and low85 controls.

## Results

`maxDD` is the formal last-mid value; cost-basis maxDD is reported separately.
Edge is total P&L divided by bought shares, in cents per share.

| scope | total | buy cost | buy shares | edge | fills | merge | settle | merge share of P&L | positive windows | worst last-mid maxDD | worst cost maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2x clean-six | **+$1,324.15** | $15,301.80 | 19,042.47 | **6.954c** | 638 | +$36.16 | +$1,287.99 | 2.73% | 5/6 | **$427.42 (8.55%)** | $76.60 (1.53%) |
| 4x clean-six | **+$1,021.47** | $10,656.41 | 13,189.59 | **7.745c** | 367 | +$23.34 | +$998.14 | 2.28% | 6/6 | **$386.85 (7.74%)** | $0.00 |

Per-window details:

| window | 2x total | 2x edge | 2x fills | 2x last-mid DD | 4x total | 4x edge | 4x fills | 4x last-mid DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b15 | +$359.68 | 13.483c | 98 | $135.30 | +$301.17 | 13.958c | 58 | $117.41 |
| b16 | +$252.71 | 5.659c | 124 | $272.41 | +$302.61 | 8.765c | 81 | $281.53 |
| b18 | +$309.67 | 10.585c | 108 | $150.93 | +$195.93 | 10.832c | 63 | $145.20 |
| b19 | +$85.44 | 2.895c | 79 | $427.42 | +$17.53 | 0.877c | 51 | $386.85 |
| b20 | +$391.42 | 12.875c | 143 | $83.15 | +$176.35 | 13.609c | 62 | $64.17 |
| b21 | -$74.77 | -2.498c | 86 | $187.64 | +$27.89 | 1.126c | 52 | $187.64 |

The aggregate historical edge is above the formal 3.83c 120h threshold in
both queue stresses.  This is **not** a claim that every window passes:
b19 is only 2.895c at 2x and 0.877c at 4x, and b21 is negative at 2x.  The
positive aggregate is driven by b15/b18/b20; the b19 drawdown is the same
absolute exposure event seen in the `$7.5K` run, not a data artifact.

## Comparison with `$7.5K` at-cap

| profile | total | edge | fills | worst last-mid maxDD |
|---|---:|---:|---:|---:|
| `$5K` 2x | +$1,324.15 | 6.954c | 638 | $427.42 (8.55%) |
| `$7.5K` 2x | +$1,359.66 | 7.063c | 662 | $426.99 (5.69%) |
| `$5K` 4x | +$1,021.47 | 7.745c | 367 | $386.85 (7.74%) |
| `$7.5K` 4x | +$1,052.34 | 7.835c | 385 | $386.70 (5.16%) |

The `$5K` cap retains **97.4%** of the `$7.5K` total and **98.5%** of unit
edge at 2x; at 4x it retains **97.1%** and **98.8%**.  The absolute worst
last-mid drawdown is essentially unchanged (about $427 / $387), so reducing
the account to `$5K` does **not** reduce absolute inventory risk; it raises
the percentage drawdown from about 5.7% to 8.6% at 2x.

The prior `$5K` OOS b22+b23 result remains the separate out-of-sample check:
**+$380.50 / 8.692c** at 2x and **+$300.83 / 10.574c** at 4x.  Combining the
six clean windows and the two OOS windows only for descriptive context gives
**+$1,704.65 / 7.279c** at 2x and **+$1,322.30 / 8.247c** at 4x; this is not
an independent significance test because the windows are adjacent/overlapping
market dates.

## Audit

`scripts/audit_replay.py` independently rebuilt fills, buys, merges,
settlement, marks, quote/tick causality and event caps against the frozen
tape and supplemental settlement cache:

**12/12 payloads OK, 0 errors** (`audit.json`, `audit.log`).  All 12 report
settlement coverage 1.0, zero unresolved cost, and zero unknown settlement
cost.

## Decision

- `$5K` remains the minimum **formal** at-cap test size; the clean-six result
  confirms the prior OOS result rather than creating a new edge estimate.
- `$1K` remains a plumbing/fill/parity smoke test only; its clean-six edge is
  lower and its b23 4x result is negative.
- The `$5K` absolute drawdown is not smaller than `$7.5K`; the operator should
  size the test around the worst observed/30-day tail, not assume the cap
  reduces dollar risk.
- No live or paper parameter changed.  The main candidate stays
  `low85 at-cap 3c (b250_atcap3c)`, and the 72h/120h/30d forward gates still
  control any real-money decision.

## Reproduction

The full replay is in `replay.sh`; it reruns all six windows at both queue
multipliers and writes the same payload names.  The exact flags are also
recorded in each payload's `config`.  The independent audit can be rerun
with:

```bash
python3 scripts/audit_replay.py \
  --glob 'data/research/end_horizon/five_k_clean6_2026-10-28/*.json' \
  --json-out data/research/end_horizon/five_k_clean6_2026-10-28/audit.json \
  --prints data/research/_frozen/tape_20261025T1850Z/gt.jsonl \
  --prints data/research/_frozen/tape_20261025T1850Z/trades.jsonl \
  --books-file data/research/_frozen/tape_20261025T1850Z/books.jsonl \
  --universe-file data/research/_frozen/tape_20261025T1850Z/universe.json \
  --universe-hist-file data/research/_frozen/tape_20261025T1850Z/universe_hist.jsonl \
  --universe-old-file data/research/_frozen/tape_20261025T1850Z/universe_old.json \
  --resolution-times data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028/resolution_times.json \
  --settled-file data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028/settled_cache.json
```

Status: **historical replay evidence only; NO-GO for real money.**
