#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../../.."

OUT=data/research/end_horizon/hybrid_merge_2026-10-28/dose
TAPE=data/research/_frozen/tape_20261025T1850Z
SETTLE=data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028

run_dose() {
  local size="$1" label="$2"
  local out="$OUT/b15_yes${label}_2x.json"
  python3 scripts/combined_historical_replay.py \
    --start 2026-10-15T12:00:00Z --end 2026-10-16T12:00:00Z \
    --books-file "$TAPE/books.jsonl" \
    --gt-file "$TAPE/gt.jsonl" \
    --trades-file "$TAPE/trades.jsonl" \
    --universe-file "$TAPE/universe.json" \
    --universe-hist-file "$TAPE/universe_hist.jsonl" \
    --universe-old-file "$TAPE/universe_old.json" \
    --pyes-file "$TAPE/pyes_ledger.jsonl" \
    --settle-cutoff 2026-10-26T20:42:00Z \
    --resolution-times "$SETTLE/resolution_times.json" \
    --settled-file "$SETTLE/settled_cache.json" \
    --gate --settle-during --paper-arrival-filter --sweep-dedup \
    --mid-hist-mode cycle --exposure 5000 --max-event 500 --max-quotes 300 \
    --queue-mult 2 --cycle 30 --book-age 300 \
    --q-size 200 --q-fav-size 200 --q-fav-size-min 0.80 \
    --q-premium-size 67 --q-premium-size-min 0.90 \
    --q-tail-size 5 --q-tail-size-min 0.92 \
    --q-min-leg 0.80 --q-max-leg 0.95 --q-min-hours 3 --q-max-hours 12 \
    --low-size 250 --low-min-edge 0.03 --low-min-leg 0.80 --low-max-leg 0.85 \
    --low-min-hours 24 --low-max-hours 48 --sleeve-priority low-q \
    --low-pair-at-cap --low-pair-min-edge 0.03 \
    --yes-sleeve --yes-size "$size" --yes-min-leg 0.80 --yes-max-leg 0.90 \
    --yes-min-edge 0.03 --yes-min-hours 3 --yes-max-hours 48 \
    --yes-pair-at-cap --yes-pair-min-edge 0.03 \
    --pair-cap 0.98 --fill-min-edge 0.02 \
    --out "$out" > "${out%.json}.log" 2>&1
}

run_dose 5 5
run_dose 10 10
run_dose 20 20
