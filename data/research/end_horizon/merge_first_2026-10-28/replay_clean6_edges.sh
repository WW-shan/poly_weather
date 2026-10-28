#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../../.."

OUT=data/research/end_horizon/merge_first_2026-10-28/clean6
TAPE=data/research/_frozen/tape_20261025T1850Z
SETTLE=data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028

run_one() {
  local name="$1" start="$2" end="$3" edge="$4" label="$5"
  local out="$OUT/${name}_${label}_2x.json"
  python3 scripts/combined_historical_replay.py \
    --start "$start" --end "$end" \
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
    --out "$out" > "${out%.json}.log" 2>&1
}

for edge_label in "0.02 e2c" "0.03 e3c"; do
  set -- $edge_label
  edge="$1"; label="$2"
  run_one b15 2026-10-15T12:00:00Z 2026-10-16T12:00:00Z "$edge" "$label"
  run_one b16 2026-10-16T12:00:00Z 2026-10-17T12:00:00Z "$edge" "$label"
  run_one b18 2026-10-18T12:00:00Z 2026-10-19T12:00:00Z "$edge" "$label"
  run_one b19 2026-10-19T12:00:00Z 2026-10-20T12:00:00Z "$edge" "$label"
  run_one b20 2026-10-20T12:00:00Z 2026-10-21T12:00:00Z "$edge" "$label"
  run_one b21 2026-10-21T12:00:00Z 2026-10-22T12:00:00Z "$edge" "$label"
done
