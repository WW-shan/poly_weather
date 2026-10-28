# low85 b22/b23 supplemental-resolution control (2026-10-28)

## Question

The low90 b23 resolution correction added four definite NO winners that the
frozen `resolution_20261026T2042Z` cache missed.  Before comparing low90 and
low85 again, rerun the low85 b22/b23 baseline with the same supplemental
settled cache and resolution sidecar to prove the comparison is on one
settlement basis.

## Inputs

- frozen tape:
  `data/research/_frozen/tape_20261025T1850Z/`
- supplemental settlement:
  `data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028/`
- frozen p_yes ledger:
  `data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl`
- replay: `scripts/combined_historical_replay.py`
- audit: `scripts/audit_replay.py`

The supplemental cache was checked before replay:

| check | result |
|---|---|
| frozen conditions | 19,395 |
| supplemental conditions | 19,399 |
| added | exactly four NO winners |
| removed | 0 |
| changed existing winner | 0 |
| supplement SHA-256 manifest | all files OK |
| added resolution epochs before cutoff `2026-10-26T20:42:00Z` | 4/4 |

The four added conditions are the ones listed in
`supplement_resolution_20261028/manifest.json`.

## Replay configuration

Both b22 and b23 use the canonical cycle baseline:

- low85 NO 0.80–0.85, size 250, 24–48h, at-cap 3c;
- q sleeve NO 0.80–0.95, base size 200, premium 67 at 0.90+, tail 5 at
  0.92+, 3–12h, no q at-cap;
- shared exposure `$7,500`, event `$500`, `max_quotes 300`;
- `--sweep-dedup --paper-arrival-filter --gate`;
- frozen p_yes, `--mid-hist-mode cycle`, cycle 30, book age 300s;
- 2× and 4× FIFO queue stress;
- settle cutoff and resolution sidecar from the supplemental directory.

b22 is `2026-10-22T12:00:00Z .. 2026-10-23T12:00:00Z`; b23 is
`2026-10-23T12:00:00Z .. 2026-10-24T12:00:00Z`.

## Results

| window | queue | total | buy shares | edge | merge P&L | fills | coverage | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b22 | 2× | +$139.7369 | 1,987.531 | 7.031c | +$0.1197 | 61 | 1.000 | $340.7304 |
| b23 | 2× | +$241.5947 | 2,518.101 | 9.594c | +$6.5459 | 126 | 1.000 | $737.9650 |
| **OOS b22+b23** | **2×** | **+$381.3316** | **4,505.632** | **8.463c** | **+$6.6656** | — | **1.000** | **$737.9650** |
| b22 | 4× | +$159.1537 | 1,374.201 | 11.582c | $0.0000 | 35 | 1.000 | $245.2405 |
| b23 | 4× | +$144.5271 | 1,507.994 | 9.584c | +$3.5575 | 69 | 1.000 | $463.1603 |
| **OOS b22+b23** | **4×** | **+$303.6808** | **2,882.195** | **10.536c** | **+$3.5575** | — | **1.000** | **$463.1603** |

These are exactly the existing canonical cycle baseline values.  The four
supplemental conditions do not appear in the low85 b22/b23 fills (0 hits in
both b22 payloads), so this result is a precise control rather than a new
low85 return.

## Control checks

- b22 2× fills: byte-for-byte JSON hash identical to
  `cap_fraction_2026-10-28/raw/b22_base_2x_cycle.json`;
- b22 4×: identical to `b22_base_4x_cycle.json`;
- b23 2×: identical to `b23_base_2x_cycle.json`;
- b23 4×: identical to `b23_base_4x_cycle.json`;
- all four summaries match the old baseline (total, shares, merge, fills,
  coverage, maxDD).

Independent audit:

```
[OK] b22_2x.json
[OK] b22_4x.json
[OK] b23_2x.json
[OK] b23_4x.json
audited=4 failed=0
```

Audit artifacts: `audit.json`, `audit.log`.

## Conclusion

The low90 supplemental correction is valid for low90, but it does not alter
the low85 baseline.  The apples-to-apples OOS comparison remains:

| arm | 2× total | 2× edge | 2× worst maxDD | 4× total | 4× edge | 4× worst maxDD |
|---|---:|---:|---:|---:|---:|---:|
| low85 at-cap 3c | **+$381.33** | **8.463c** | **$737.97** | **+$303.68** | **10.536c** | **$463.16** |
| low90 at-cap 3c | +$448.43 | 7.121c | $1,096.94 | +$396.36 | 8.974c | $800.10 |

low90 has higher absolute P&L, but it buys substantially more shares, has
lower unit edge, and has worse worst-window maxDD.  It remains **not
promoted**.  The main candidate stays **low85 at-cap 3c (`b250_atcap3c`)**;
no live/paper parameter changed.

Raw payloads: `raw/`; aggregate: `summary.json`; command provenance is
recorded in the payload `config` fields and the README above.
