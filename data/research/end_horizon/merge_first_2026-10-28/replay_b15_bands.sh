#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../../.."

OUT=data/research/end_horizon/merge_first_2026-10-28/bands
TAPE=data/research/_frozen/tape_20261025T1850Z
SETTLE=data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028

run_band() {
  local lo="$1" hi="$2" label="$3"
  local out="$OUT/b15_${label}_e3c_2x.json"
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
    --q-min-hours 0 --q-max-hours 0 --q-min-edge 0 \
    --low-size 20 --low-min-edge 0.03 --low-min-leg "$lo" --low-max-leg "$hi" \
    --low-min-hours 3 --low-max-hours 48 \
    --low-pair-at-cap --low-pair-min-edge 0.03 --low-allow-single-leg \
    --sleeve-priority low-q --pair-cap 1.0 --fill-min-edge 0 \
    --out "$out" > "${out%.json}.log" 2>&1
}

run_band 0.85 0.90 b8590
run_band 0.85 0.95 b8595
run_band 0.80 0.90 b8090
