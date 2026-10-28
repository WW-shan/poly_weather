#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../../.."

OUT=data/research/end_horizon/no_continuation_2026-10-28
TAPE=data/research/_frozen/tape_20261025T1850Z
SETTLE=data/research/end_horizon/target_low90_cycle_2026-10-28/supplement_resolution_20261028

run_one() {
  local name="$1" start="$2" end="$3" queue_mult="$4" variant="$5"
  local out="$OUT/${name}_${queue_mult}x.json"
  local extra=()
  if [[ "$variant" == "cont150_nocomp" ]]; then
    extra+=(--low-no-continuation --low-continuation-max-no 0.85
            --low-continuation-size 150 --low-no-pair-completion)
  fi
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
    --mid-hist-mode cycle \
    --exposure 5000 --max-event 500 --max-quotes 300 \
    --q-size 200 --q-fav-size 200 --q-fav-size-min 0.80 \
    --q-premium-size 67 --q-premium-size-min 0.90 \
    --q-tail-size 5 --q-tail-size-min 0.92 \
    --q-min-leg 0.80 --q-max-leg 0.95 --q-min-hours 3 --q-max-hours 12 \
    --low-size 250 --low-min-edge 0.03 --low-min-leg 0.80 --low-max-leg 0.85 \
    --low-min-hours 24 --low-max-hours 48 \
    --sleeve-priority low-q --queue-mult "$queue_mult" \
    --low-pair-at-cap --low-pair-min-edge 0.03 \
    ${extra[@]+"${extra[@]}"} \
    --out "$out" > "$OUT/${name}_${queue_mult}x.log" 2>&1
}

for queue_mult in 2 4; do
  run_one b15_control 2026-10-15T12:00:00Z 2026-10-16T12:00:00Z "$queue_mult" control
  run_one b15 2026-10-15T12:00:00Z 2026-10-16T12:00:00Z "$queue_mult" cont150_nocomp
  run_one b16 2026-10-16T12:00:00Z 2026-10-17T12:00:00Z "$queue_mult" cont150_nocomp
  run_one b18 2026-10-18T12:00:00Z 2026-10-19T12:00:00Z "$queue_mult" cont150_nocomp
  run_one b19 2026-10-19T12:00:00Z 2026-10-20T12:00:00Z "$queue_mult" cont150_nocomp
  run_one b20 2026-10-20T12:00:00Z 2026-10-21T12:00:00Z "$queue_mult" cont150_nocomp
  run_one b21 2026-10-21T12:00:00Z 2026-10-22T12:00:00Z "$queue_mult" cont150_nocomp
  run_one b22 2026-10-22T12:00:00Z 2026-10-23T12:00:00Z "$queue_mult" cont150_nocomp
  run_one b23 2026-10-23T12:00:00Z 2026-10-24T12:00:00Z "$queue_mult" cont150_nocomp
done
