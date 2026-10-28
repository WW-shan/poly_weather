#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../../.."

OUT=data/research/end_horizon/merge_first_2026-10-28/diag
TAPE=data/research/_frozen/tape_20261025T1850Z
SETTLE=data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028

run_edge() {
  local edge="$1" label="$2"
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
    --low-size 20 --low-min-edge "$edge" --low-min-leg 0.80 --low-max-leg 0.95 \
    --low-min-hours 3 --low-max-hours 48 \
    --low-pair-at-cap --low-pair-min-edge "$edge" --low-allow-single-leg \
    --sleeve-priority low-q --pair-cap 1.0 --fill-min-edge 0 \
    --out "$OUT/b15_merge_${label}_2x.json" \
    > "$OUT/b15_merge_${label}_2x.log" 2>&1
}

run_edge 0.005 e05c
run_edge 0.01 e1c
run_edge 0.02 e2c
run_edge 0.03 e3c
