#!/bin/zsh
# Wait for a completed 24h pilot and its coverage scan, then start the 7-day
# public collector only when the evaluator reports pilot_pass=true.
#
# Usage:
#   start_full_7d_after_pilot.sh <pilot-pid> <pilot-start-epoch> <pilot-out-dir> <full-out-root>
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
PILOT_PID=${1:?pilot pid}
PILOT_START_EPOCH=${2:?pilot start epoch seconds}
PILOT_OUT=${3:?pilot snapshot directory}
FULL_OUT=${4:?full output root}
PROFILE="$ROOT/rust/profiles/weather.toml"
BIN="$ROOT/rust/collector/target/release/polyweather-collector"
PROXY=${PM_PROXY:-socks5://127.0.0.1:10808}
EXPECTED_END=$((PILOT_START_EPOCH + 24 * 60 * 60))
COVERAGE="$PILOT_OUT/final-coverage-24h.json"

mkdir -p "$FULL_OUT"
echo "transition start $(date -Iseconds) pid=$PILOT_PID expected_end=$EXPECTED_END" >> "$FULL_OUT/transition.log"

while kill -0 "$PILOT_PID" 2>/dev/null; do
  sleep 60
done
NOW=$(date +%s)
if [[ "$NOW" -lt $((EXPECTED_END - 300)) ]]; then
  echo "EARLY_EXIT $(date -Iseconds) pilot pid exited before deadline" >> "$FULL_OUT/transition.log"
  exit 2
fi

for _ in {1..180}; do
  [[ -f "$COVERAGE" ]] && break
  sleep 60
done
if [[ ! -f "$COVERAGE" ]]; then
  echo "TIMEOUT waiting for $COVERAGE" >> "$FULL_OUT/transition.log"
  exit 3
fi

python3 - "$COVERAGE" "$FULL_OUT/launch-decision.json" <<'PY'
import json
import sys
from pathlib import Path
coverage_path, output_path = sys.argv[1:3]
coverage = json.loads(Path(coverage_path).read_text())
readiness = coverage.get("readiness", {})
doc = {
    "schema": "polyweather.full_launch_decision.v1",
    "pilot_coverage": str(coverage_path),
    "pilot_pass": bool(readiness.get("pilot_pass", False)),
    "pilot_status": readiness.get("status"),
    "pilot_reasons": readiness.get("reasons", []),
    "decision": "START_7D" if readiness.get("pilot_pass") else "BLOCKED_PILOT_GATE",
    "pnl_status": "PNL_PENDING",
    "production": "NO-GO",
}
Path(output_path).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY

if ! python3 -c 'import json,sys; raise SystemExit(0 if json.load(open(sys.argv[1]))["pilot_pass"] else 1)' "$FULL_OUT/launch-decision.json"; then
  echo "pilot gate did not pass; 7-day launch blocked $(date -Iseconds)" >> "$FULL_OUT/transition.log"
  exit 2
fi

if [[ -f "$FULL_OUT/collector.pid" ]] && kill -0 "$(cat "$FULL_OUT/collector.pid")" 2>/dev/null; then
  echo "a collector already appears to be running; refusing duplicate launch" >> "$FULL_OUT/transition.log"
  exit 4
fi

cd "$ROOT"
export PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:$PATH"
cargo build --release --manifest-path rust/collector/Cargo.toml >> "$FULL_OUT/transition.log" 2>&1
START_EPOCH=$(date +%s)
mkdir -p "$FULL_OUT"
LOG="$FULL_OUT/collector.log"
PIDFILE="$FULL_OUT/collector.pid"

# Launch in its own tmux session. The pane's background process is caffeinate;
# its command line contains the collector invocation, so the monitor/finalizer
# can use the recorded pid as the collection handle.
tmux new-session -d -s polyweather-full-7d \
  "cd '$ROOT' && caffeinate -i '$BIN' collect --profile '$PROFILE' --out '$FULL_OUT' --duration 7d --min-free-gib 40 --proxy '$PROXY' > '$LOG' 2>&1 & echo \$! > '$PIDFILE'; wait"

for _ in {1..120}; do
  if [[ -f "$PIDFILE" ]] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    break
  fi
  sleep 1
done
if [[ ! -f "$PIDFILE" ]] || ! kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "7-day collector failed to start" >> "$FULL_OUT/transition.log"
  exit 5
fi
FULL_PID=$(cat "$PIDFILE")
echo "$START_EPOCH" > "$FULL_OUT/start.epoch"

SESSION_DIR=""
for _ in {1..120}; do
  SESSION_DIR=$(find "$FULL_OUT/weather" -maxdepth 1 -mindepth 1 -type d 2>/dev/null | sort | tail -1)
  if [[ -n "$SESSION_DIR" && -f "$SESSION_DIR/status.json" ]]; then
    break
  fi
  sleep 1
done
if [[ -z "$SESSION_DIR" || ! -f "$SESSION_DIR/status.json" ]]; then
  echo "7-day session directory did not appear" >> "$FULL_OUT/transition.log"
  exit 6
fi
SESSION=$(basename "$SESSION_DIR")
JOURNAL="$SESSION_DIR/events.jsonl.gz"
SNAP_DIR="$FULL_OUT-snapshots"
mkdir -p "$SNAP_DIR"
tmux new-session -d -s polyweather-monitor-7d \
  "cd '$ROOT' && rust/collector/scripts/monitor_full_7d.sh '$JOURNAL' '$SESSION' '$SNAP_DIR' '$FULL_PID' '$START_EPOCH' >> '$SNAP_DIR/monitor-run.log' 2>&1"

python3 - "$FULL_OUT/launch-summary.json" "$SESSION" "$FULL_PID" "$START_EPOCH" "$JOURNAL" <<'PY'
import json
import sys
from datetime import datetime, timedelta, timezone
out, session, pid, start, journal = sys.argv[1:6]
start = int(start)
doc = {
    "schema": "polyweather.full_launch_summary.v1",
    "status": "RUNNING",
    "session_id": session,
    "pid": int(pid),
    "start_epoch": start,
    "expected_end_epoch": start + 7 * 24 * 60 * 60,
    "journal": journal,
    "monitor_tmux": "polyweather-monitor-7d",
    "collector_tmux": "polyweather-full-7d",
    "pnl_status": "PNL_PENDING",
    "production": "NO-GO",
}
open(out, "w").write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY
echo "7-day launch complete $(date -Iseconds) session=$SESSION pid=$FULL_PID" >> "$FULL_OUT/transition.log"
