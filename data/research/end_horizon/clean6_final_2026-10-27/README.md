# Clean six-window final-settlement comparison (2026-10-27)

This directory corrects the earlier clean-six comparison.  The earlier
`+$956.30` figure was a 72h-cutoff replay with `$250.66` of unresolved
inventory still open.  The target benchmark is final settlement; its corrected
half-open value is **+$925.20** (the earlier +$924.35 double-counted/assigned
the 10-17T12:00Z boundary row incorrectly), so the two numbers were not
directly comparable.

## Scope

Excluded windows: `b14` and `b17` (fresh-book coverage below 70%).  Included:
`b15`, `b16`, `b18`, `b19`, `b20`, `b21`.

Target P&L is the target address's highest-temperature activity accounting:
BUY cost, MERGE proceeds, and final residual 0/1 settlement, deduplicated by
condition and restricted to half-open `[start, end)` activity windows.  Our
P&L is the B s250 combined replay.  All six payloads were rerun to the frozen
final cutoff `2026-10-26T20:42:00Z`; the prior +72h copies are preserved under
`raw_pre_final/`.

## Results

| window | target P&L | target shares | our P&L | our shares | diff | fills | our coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| b15 | +$511.97 | 40,498.19 | +$351.03 | 2,447.21 | -$160.94 | 94 | 100% |
| b16 | +$132.48 | 37,771.72 | +$222.65 | 4,259.23 | +$90.16 | 122 | 100% |
| b18 | -$10.54 | 35,340.29 | +$163.67 | 2,048.54 | +$174.20 | 91 | 100% |
| b19 | +$142.38 | 37,067.39 | +$44.47 | 2,718.20 | -$97.92 | 77 | 100% |
| b20 | -$48.80 | 34,983.91 | +$304.27 | 2,256.88 | +$353.07 | 116 | 100% |
| b21 | +$197.70 | 41,951.14 | -$85.54 | 2,900.60 | -$283.25 | 85 | 100% |
| **total** | **+$925.20** | **227,612.63** | **+$1,000.53** | **16,630.66** | **+$75.33** | **585** | **100%** |

Our unit edge is **6.016c/share** versus target **0.406c/share** (about 14.8x).
Our shares are only **7.3%** of the target's.  The absolute P&L difference is
positive but not statistically established: paired differences are 3/6
positive, 95% t-CI **[-$234.86, +$259.97]**.

The target decomposition is now explicit in `target_clean6.json`: pair lock
**+$986.90**, residual **-$61.70**, merged shares **55,466.08**, and
merged/buy shares **24.37%**.  The eight-window file gives pair lock
**+$1,304.99**, residual **-$8.50**, and the same **24.37%** merge share.
This confirms the target is pair/merge-dominant, but its residual can be
negative; pair lock is not risk-free arbitrage.  Our s250 baseline is still
edge/settlement-dominant (merge is only 1.86% of total P&L), which is why the
at-cap experiment is an execution hybrid rather than a target replication.

## Coverage sensitivity (important)

The six-window set includes `b18` at **88.8%** fresh-time coverage.  If the
primary set is restricted to windows with at least 90% coverage, `b18` drops:

| scope | target | ours | diff | positive |
|---|---:|---:|---:|---:|
| six (loose) | +$925.20 | +$1,000.53 | **+$75.33** | 3/6 |
| five, excluding b18 | +$935.74 | +$836.87 | **-$98.87** | 2/5 |
| four, excluding b18/b20 | +$984.54 | +$532.60 | **-$451.94** | 1/4 |

The absolute-P&L sign is therefore **not robust to the book-coverage
threshold**.  Only the unit-edge/capital-efficiency advantage is stable.
Do not claim that our absolute P&L beats the target.

## Reproduction

All six final-cutoff payloads are under `raw/`.  The prior +72h payloads are
kept under `raw_pre_final/` only for provenance; they are not used in the
headline totals.  The replay used the same B s250 config, frozen tape, frozen
settlement, and resolution sidecar:

```text
combined_historical_replay.py --start ... --end ...
  --pyes-file data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl
  --settle-cutoff 2026-10-26T20:42:00Z
  --resolution-times data/research/_frozen/resolution_20261026T2042Z/resolution_times.json
  --settled-file data/research/_frozen/resolution_20261026T2042Z/settled_cache.json
  --gate --settle-during --paper-arrival-filter --sweep-dedup \
  --mid-hist-mode cycle
```

All six payloads pass `scripts/audit_replay.py` with the frozen books, prints,
universe, resolution times, and settlement cache; see `audit.json` (6/6,
0 errors).  `summary.json` contains the exact per-window values and CI.
`target_clean6.json` is an independent target-address recomputation from the
activity files, using the END-date file mapping and half-open bounds.
`target_8w.json` is the same calculation for b14..b21; it reproduces the
highest-only **+$1,296.49 / 304,880.65 shares / 0.425c** benchmark.

## Caveats

- This is historical replay evidence, not live execution or a forward gate.
- The six windows overlap in market dates; the paired CI is descriptive.
- The target activity window is half-open.  The `10-17T12:00Z` boundary row
  is assigned to `b17` and is excluded here; including it in `b16` would add a
  losing 5-share YES buy and lower the target benchmark by $0.85.
- Target activity accounting excludes CONVERSION as a separate cash flow.
  Conversion is value-neutral by the NegRisk contract identity, but it can
  change which residual inventory is held to settlement.
- The frozen tape still has the known Toronto 17C print truncation and book
  gaps; `b14`/`b17` are excluded for that reason.
