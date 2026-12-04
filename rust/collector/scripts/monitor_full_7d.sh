#!/bin/zsh
# Take one immutable coverage snapshot per 24h boundary of a running 7-day
# collection, stopping early if the collector process exits. The final 7-day
# scan is a separate reviewed step after the process ends.
#
# Usage: monitor_full_7d.sh <journal> <session-id> <out-dir> <pid> <start-epoch>
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
SNAPSHOT="$ROOT/rust/collector/scripts/window_snapshot.sh"
JOURNAL=${1:?journal path}
SESSION=${2:?session id}
OUT_DIR=${3:?output directory}
PID=${4:?collector pid}
START_EPOCH=${5:?collector start epoch seconds}

mkdir -p "$OUT_DIR"
echo "monitor start $(date -Iseconds) pid=$PID session=$SESSION" >> "$OUT_DIR/monitor.log"
for day in 1 2 3 4 5 6; do
  TARGET=$((START_EPOCH + day * 24 * 60 * 60))
  while [[ $(date +%s) -lt $TARGET ]]; do
    if ! ps -p "$PID" -o command= 2>/dev/null | grep -q 'polyweather-collector collect'; then
      echo "EARLY_EXIT day=$day $(date -Iseconds)" >> "$OUT_DIR/monitor.log"
      exit 2
    fi
    sleep 30
  done
  if ! ps -p "$PID" -o command= 2>/dev/null | grep -q 'polyweather-collector collect'; then
    echo "EARLY_EXIT day=$day $(date -Iseconds)" >> "$OUT_DIR/monitor.log"
    exit 2
  fi
  "$SNAPSHOT" "$JOURNAL" "$OUT_DIR/day-$day.json" "day-$day" "$SESSION" \
    >> "$OUT_DIR/monitor.log" 2>&1
  echo "snapshot day=$day done $(date -Iseconds)" >> "$OUT_DIR/monitor.log"
done
echo "monitor complete $(date -Iseconds)" >> "$OUT_DIR/monitor.log"
