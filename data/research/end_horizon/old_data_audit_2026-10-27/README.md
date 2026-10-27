# Old-data accuracy audit (2026-10-27)

This audit checks the frozen tape and target activity windows layer by layer
before using them for strategy conclusions.  The short verdict: **the files
are structurally clean, but the tape is not a continuous full-market census
and the target activity P&L is not a complete wallet equity curve.**

The earlier clean-six claim is corrected here.  Final settlement raises our
s250 six-window P&L from +$956.30 to **+$1,000.53**, while the target's
half-open six-window benchmark is **+$925.20**.  The absolute difference is
**+$75.33**, but it is not robust: dropping `b18` (88.8% book coverage) flips
it to **-$98.87**.  Do not claim absolute-P&L superiority.

## 0. Audit layers

1. frozen-file identity and source timestamps;
2. raw schema, duplicate keys, token/condition mapping;
3. activity-window boundaries and settlement timestamps;
4. replay input loading and lookahead checks;
5. quote/fill model and queue consumption;
6. merge/residual/settlement accounting;
7. target-address activity reconstruction;
8. window aggregation and coverage sensitivity;
9. live capture and paper/live parity.

Each layer below records the evidence and the remaining limitation.  A clean
file hash does not prove that a strategy comparison is clean.

Machine-readable layer counters are in `layer_checks.json`; the structural
audit is in `structural_audit.json`; the hash audit is in
`manifest_hashes.json`.

## 1. Manifest and file integrity

Every file listed in
`data/research/_frozen/tape_20261025T1850Z/manifest.json` matches its recorded
byte count and SHA-256.  This includes `books.jsonl` (1.73 GB), `gt.jsonl`
(238 MB), `trades.jsonl` (36 MB), `universe_hist.jsonl` (639 MB),
`pyes_ledger.jsonl` (816 MB), and the frozen settlement files.  See
`manifest_hashes.json`.

## 2. Structural checks

| file | rows | result |
|---|---:|---|
| books.jsonl | 5,237,648 | 0 duplicate condition/ts, 0 out-of-order, 0 crossed books, 0 invalid prices/sizes; 8,618 conditions |
| gt.jsonl | 662,480 | 0 duplicate full keys, 0 invalid fields; timestamps are append-ordered, not sorted |
| trades.jsonl | 115,393 | 0 duplicate full keys, 0 invalid fields; timestamps are append-ordered, not sorted |
| universe_hist.jsonl | 1,315,330 rows / 1,012 snapshots | 0 duplicate condition in snapshot, 0 invalid condition/end |
| pyes_ledger.jsonl | 5,278,051 | 0 invalid ts/condition/p |
| activity windows 15-22 | 79,801 | 0 bad rows, 0 within-file duplicates, 1 cross-file boundary duplicate, one target wallet |

`gt.jsonl` and `trades.jsonl` contain many out-of-order rows (387,992 and
43,003).  This is append/pagination order, not duplicated economic prints;
the replay sorts by timestamp.  `books.jsonl` is strictly ordered and has no
duplicate `(condition, ts)` rows.

Additional layer-2 checks:

- **Condition/token mapping:** 0 ambiguous token IDs across `universe.json`,
  `universe_hist.jsonl`, and `universe_old.json`.  `gt.jsonl` has 0 rows whose
  condition is absent from `universe_hist`; `trades.jsonl` has 134 such rows,
  all from the 10-13 legacy universe.  `books.jsonl` has 3,674 rows / 184
  conditions absent from `universe_hist`; all 184 are present in
  `universe_old.json` and end at 10-13 12:00Z, before b14 starts.  They are not
  part of the clean-six scope.
- **Book fields:** 0 missing slugs, 0 non-lowercase condition IDs, 0
  case-folded `(condition, ts)` duplicates, 0 zero sizes.
- **Print-source dedup:** `fill_model.load_prints` returns 663,089 unique rows
  from 777,873 raw gt/trades rows: 662,480 authoritative gt rows plus 609
  trades-only supplements.  Within gt, 3,809 rows share the same
  non-wallet key but have different wallets; these are preserved as distinct
  economic prints.  No ambiguous asset mapping.
- **p_yes ledger:** 5,278,051 raw rows reduce to **2,077,743 effective
  `(condition, ts)` rows** under the documented last-write-wins rule.  There
  are 3,200,308 duplicate rows, 19,169 groups with more than one distinct p,
  and 9,649 groups where the last value is not the maximum.  `pmlib` uses the
  last row in file order, not max p; `test_pyes_ledger.py` and
  `test_pair_replay_queue.py::test_load_pyes_last_write_wins` cover this.
- **Settlement:** all 19,395 settled-cache rows are definite two-sided 0/1
  winners.  The resolution sidecar has 8,962 timestamps; 554 have no settled
  winner, but none of those are fill conditions.  No resolution timestamp is
  more than one day before its endDate.
- **Activity:** 0 SELL rows in 15-22; the target was buy-only in this sample.
  The only boundary duplicate is a 5-share / $0.85 YES buy at 10-17T12:00Z,
  counted once by the 8-window dedup and assigned to b17 by the half-open
  convention.

## 3. Activity-window convention

The files are named by their **end date** and cover the previous day 12:00Z
to the named day 12:00Z.  Thus files `2026-10-15_24h` ... `2026-10-22_24h`
cover **2026-10-14T12:00Z through 2026-10-22T12:00Z**, exactly the same union
as our `b14` ... `b21` quote windows.  The earlier audit's "outside window"
count was an artifact of assuming midnight-to-midnight windows.

The windows are treated as half-open `[start, end)` for strategy comparison.
The 8-window target total is unchanged by this convention because the one
boundary row is still counted once.  For the six-window subset, however, the
row belongs to excluded `b17`; including it in `b16` would make the target
benchmark **$0.85 lower** (a losing 5-share YES buy).  The corrected target
clean-six total is therefore **+$925.20**, not +$924.35.

## 4. Correct target benchmark

The old `target_econ_8w` headline **+$1,571.83** was an all-market known total
with 19 unresolved conditions.  After the frozen settlement update, the same
activity data gives:

| scope | conditions | shares | P&L | unit edge |
|---|---:|---:|---:|---:|
| target all-market | 2,638 | 313,224.38 | **+$1,458.43** | 0.466c |
| target highest-only | 2,447 | 304,880.65 | **+$1,296.49** | 0.425c |

The old known total is within its old bounds ($1,423.23 lower / $1,812.71
upper), but it is not the right point estimate for a highest-only strategy.
Use **+$1,296.49** for highest-only comparisons.

Target-accounting limits that must travel with this number:

- The 15-22 activity files contain **3,396 CONVERSION rows / $23,660.79
  notional** across 451 events.  Conversion is value-neutral by the NegRisk
  identity, but it changes which residual buckets are held; the activity P&L
  formula does not reconstruct it condition by condition.
- **1,017 of 2,447 highest-only conditions** have `MERGE` shares above the
  same-window minimum inventory; the excess is **25,435.82 shares**.  The
  formula caps merges at same-window buys, so it excludes some prior-inventory
  merges rather than inventing negative residual inventory.  This is a
  boundary approximation, not a closed lifecycle cohort.
- `REDEEM` rows ($18,384.60) are not added as cash; residual payout is modeled
  from final 0/1 outcomes instead.  Rebates (13 rows, $391.57) are ignored.
- The target number is therefore an **activity-window accounting estimate**,
  not the wallet's full equity curve.  Absolute comparisons to our replay
  should be treated as approximate.

## 5. Book-tape gaps

The books tape has **25 gaps longer than 10 minutes**, with a maximum gap of
**35,060 seconds (9.7h)**.  The earlier per-window percentages came from a
different, undocumented calculation and could not be reproduced.  The table
below uses the audited time-based metric: within each full 24h window,
subtract every gap longer than 600s (including the start/end boundary) from
86,400s.  `max gap` is the largest gap between snapshots inside the window.

| quote window | snapshots | max gap | 600s coverage |
|---|---:|---:|---:|
| b14 (10-14 12Z) | 317 | 20,273s | **58.2%** |
| b15 | 479 | 407s | 98.4% |
| b16 | 496 | 1,073s | 96.2% |
| b17 (10-17 12Z) | 249 | 28,162s | **67.4%** |
| b18 | 509 | 3,505s | **88.8%** |
| b19 | 544 | 511s | 100.0% |
| b20 | 510 | 6,969s | **91.9%** |
| b21 | 551 | 747s | 99.1% |

This affects our replay's fills and marks in b14/b17; it does not affect the
target activity P&L, which comes from complete activity rows plus settlement.
`b18` is also below 90%.  The **loose six** set is b15,b16,b18,b19,b20,b21;
the **stricter five** set drops b18; the **four** set also drops b20.  Results
are reported under all three sets because the absolute ranking changes.

Target first-leg book coverage within 300s is also incomplete (43%-71% by
day), because each snapshot covers about 900 conditions, not every target
market.  Missingness is similar for pair cost <=1 (62.3%) and >1 (63.8%), so
the feature comparison is not obviously biased, but it remains provisional.

## 6. Known Toronto truncation

The frozen tape is missing 112 prints in the Toronto 17C condition due to the
old sweeper's 500-row page limit.  The condition has **0 fills** in the
audited s250 72h/120h/4x payloads and in the $1K four-window payloads, so it
does not change the P&L evidence tested here.  It still means the tape is not
a complete per-market print census.

## 7. Six-window comparison after final settlement

The earlier +$956.30 was a +72h cutoff with **$250.66 of unresolved
inventory**.  All six payloads were rerun to the final cutoff
`2026-10-26T20:42:00Z`; the prior +72h copies are preserved under
`raw_pre_final/`.  The final loose-six result is:

| strategy | fills | shares | P&L | edge |
|---|---:|---:|---:|---:|
| target highest-only, half-open | — | 227,612.63 | **+$925.20** | 0.406c |
| our s250 carry, final | 585 | 16,630.66 | **+$1,000.53** | **6.016c** |

The point difference is **+$75.33**, 3/6 windows positive, 95% t-CI
**[-$234.86, +$259.97]**.  It is not statistically established.  The
coverage-threshold sensitivity is more important:

| scope | target | ours | diff | positive |
|---|---:|---:|---:|---:|
| loose six (includes b18 88.8%) | +$925.20 | +$1,000.53 | **+$75.33** | 3/6 |
| five, excluding b18 | +$935.74 | +$836.87 | **-$98.87** | 2/5 |
| four, excluding b18/b20 | +$984.54 | +$532.60 | **-$451.94** | 1/4 |

The sign of the absolute comparison is **not robust**.  Only the unit-edge /
capital-efficiency advantage is stable: 14.8x in the loose six, 11.8x in the
five, and 6.9x in the four.  Our shares are 7.3% of the target's in the loose
six.  All eight windows give target **+$1,296.49** and our final s250
**+$1,349.87**, but b14/b17 have <70% coverage and are not a reliable primary
ranking.

The $1K proportional profile on the same loose six, with final settlement:
**+$336.86 / 512 fills / 5,496.45 shares / 6.129c / 5-of-6 positive**.  Its
worst last-mid drawdown is $66.76 (6.7% of $1K); cost drawdown is $30.53
(3.1%).  Five-window and four-window sensitivities remain positive
(+$270.30 and +$178.35).  All six payloads pass the independent replay audit.

## 8. What remains provisional

- Target pair-selection features use only the subset with a fresh book; they
  are descriptive, not a fitted trading gate.
- Our replay P&L in b14/b17 is conservative but distorted by missing books;
  do not use those two windows alone to rank strategies.
- The loose-six absolute comparison is not robust to dropping b18/b20; do not
  claim that our absolute P&L beats the target.
- The old tape is not a complete full-market print census because of the
  Toronto truncation and recorder gaps.
- Current live capture is **not** complete, and the measured rate is
  sample-sensitive.  The latest 20-minute `verify_capture.py` sample gives
  **38%** (87/227) for `trades.jsonl`; the union of `trades.jsonl` +
  `gt.jsonl` gives **71%** (172/241).  Missing rows include large
  0.999/0.002 prints.  Earlier 76.6%/90.0% samples are not stable estimates.
  These samples are enough to block fill-rate and paper/live parity claims.
- The latest paper/live quote-plan parity is exact for B/b200/b250/b300 and
  the $1K arm, but there are no live fills yet.  At the 21:46 CST snapshot
  B's fill audit has 124 fills, 0 violations, and 122 interval-pruned fills
  whose print provenance and event `t0` still match; within the retained 2h
  interval history the same-window audit is expected=3 / booked=2 (ratio
  0.67, no FLAG).  Counts move with new fills and interval pruning.  The old
  108 unverifiable count was a different snapshot.  Quote-plan parity is not
  fill-level parity.
- No real money.  The 72h forward decision remains **2026-10-30 20:06:47
  CST**; the 120h robustness point is **2026-11-01 20:06:47 CST**.

## 9. Current snapshot evidence

- `capture_trades_fresh.json` / `capture_union_fresh.json`: latest 20-minute
  capture samples (38% trades-only, 71% with gt union).
- `fill_audit_current.json`: B and $1K fill provenance and retained-interval
  coverage at the 21:46 CST snapshot.
- `../parity_active_2026-10-27/`: quote-plan parity snapshots for
  B/b200/b250/b300 and the $1K arm.
