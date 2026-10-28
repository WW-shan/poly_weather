# Input-mode audit (2026-10-28)

## Canonical research inputs

All valid A/B replays in this project must use one of these together:

- frozen p_yes ledger:
  `data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl`
- frozen resolution sidecar:
  `data/research/_frozen/resolution_20261026T2042Z/`
- `--mid-hist-mode cycle` (the CLI default after this audit)
- explicit `--pyes-file` whenever `--gate` is used

`combined_historical_replay.py` now refuses `--gate` without an explicit
`--pyes-file`, and its default mid-history mode is `cycle`.  This prevents the
silent live-ledger/book-mode mix that invalidated the first delay and fraction
runs.

## Canonical cycle baseline

The current low85 at-cap 3c cycle baseline is:

| scope | total | edge | merge P&L | maxDD |
|---|---:|---:|---:|---:|
| clean-six 2x | +$1,359.66 | 7.063c | +$37.74 | $1,128.10 |
| OOS b22+b23 2x | +$381.33 | 8.463c | +$6.67 | $737.97 |
| clean-six 4x | +$1,052.34 | 7.835c | +$23.15 | $786.50 |
| OOS b22+b23 4x | +$303.68 | 10.536c | +$3.56 | $463.16 |

The older OOS **+$372.98 / 8.429c** (2x) and **+$292.79 / 10.365c** (4x)
are book-mode and are not interchangeable with the cycle baseline.

## Valid cycle reruns

The following directories contain cycle-mode reruns and a central independent
audit:

- `atcap_dose_2026-10-28/cycle/` and `cycle_summary.json`: 12 payloads.
- `yes24_oos_2026-10-28/cycle/` and `cycle_summary.json`: 4 payloads.
- `target_yes_band_2026-10-28/cycle/` and `cycle_summary.json`: 16 payloads.

Central audit: `cycle_audit_2026-10-28.json` / `.log`, **32/32 OK, 0 errors**.

Key cycle results:

- atcap 4c clean-six 2x: +$1,379.25 (+$19.59 vs 3c; mean +$3.27, 95% CI
  [-$4.05, +$10.58]); OOS 2x -$2.93, OOS 4x -$12.36.  Not promoted.
- atcap 2c OOS 2x: +$369.54 (-$11.80).  Not promoted.
- yes24 OOS 2x: +$382.89 (+$1.56) but edge -0.220c and residual YES
  93.10 vs 12.95; OOS 4x -$11.12.  Not promoted.
- target YES 0.30-0.50 clean-six 2x: +$1,301.26 (-$58.40); 4x +$1,014.43
  (-$37.91); OOS 2x -$47.85; OOS 4x -$14.80.  Not promoted.

## Historical / not valid for A/B

These directories contain book-mode payloads and must not be compared
directly with the cycle baseline:

- `atcap_dose_2026-10-28/raw/`
- `yes24_oos_2026-10-28/*.json` (top-level original payloads)
- `target_yes_band_2026-10-28/raw/` and `oos/`
- `merge_edge_atcap_2026-10-27/raw/low90_*`, `yes_broad_*`, `yes_narrow_*`
- `target_pair_engine_2026-10-28/` (uses the legacy replay default)

The first delay/fraction runs are separately quarantined under each
experiment's `invalid_default_pyes_book/` directory.  They are retained only
for provenance.
