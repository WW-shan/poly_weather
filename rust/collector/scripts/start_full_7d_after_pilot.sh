#!/bin/zsh
# Wait for a completed 24h pilot and its coverage scan, then start the 7-day
# public collector only when the evaluator reports pilot_pass=true, or when the
# explicitly allowed old-binary resolver-starvation exception applies.
#
# Usage:
#   start_full_7d_after_pilot.sh <pilot-pid> <pilot-start-epoch> <pilot-out-dir> <full-out-root> [allow-old-resolver-exception]
#
# Set DRY_RUN=1 to evaluate the pilot decision without launching the collector.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
PILOT_PID=${1:?pilot pid}
PILOT_START_EPOCH=${2:?pilot start epoch seconds}
PILOT_OUT=${3:?pilot snapshot directory}
FULL_OUT=${4:?full output root}
ALLOW_OLD_RESOLVER_EXCEPTION=${5:-0}
DRY_RUN=${DRY_RUN:-0}
PROFILE="$ROOT/rust/profiles/weather.toml"
BIN="$ROOT/rust/collector/target/release/polyweather-collector"
PROXY=${PM_PROXY:-socks5://127.0.0.1:10808}
EXPECTED_END=$((PILOT_START_EPOCH + 24 * 60 * 60))
COVERAGE="$PILOT_OUT/final-coverage-24h.json"

mkdir -p "$FULL_OUT"
echo "transition start $(date -Iseconds) pid=$PILOT_PID expected_end=$EXPECTED_END" >> "$FULL_OUT/transition.log"

# Every refusal is logged with a stable, greppable prefix and a distinct exit
# code, so an operator can tell from transition.log alone which check stopped
# the launch. Codes 3 and 7-10 are specific to the coverage-report gate.
#
#   3  coverage report never appeared
#   7  coverage report is empty (0 bytes)
#   8  coverage report is not parseable JSON
#   9  coverage report is missing a field launch-decision reads, or it has the
#      wrong JSON type
#   10 coverage report never stopped changing size (still being written)
refuse() {
  local reason=$1 code=$2 detail=${3:-}
  local line="LAUNCH_GATE_REFUSED reason=$reason exit=$code coverage=$COVERAGE"
  if [[ -n "$detail" ]]; then
    line="$line detail=$detail"
  fi
  line="$line at=$(date -Iseconds)"
  echo "$line" >> "$FULL_OUT/transition.log"
  echo "$line" >&2
  exit "$code"
}

while ps -p "$PILOT_PID" -o command= 2>/dev/null | grep -q 'polyweather-collector collect'; do
  sleep 60
done
NOW=$(date +%s)
if [[ "$NOW" -lt $((EXPECTED_END - 300)) ]]; then
  echo "EARLY_EXIT $(date -Iseconds) pilot pid exited before deadline" >> "$FULL_OUT/transition.log"
  exit 2
fi

# --- Wait for a COMPLETE coverage report, not merely a path ---------------
# `[[ -f ]]` is true for a 0-byte file, and the producer creates $COVERAGE
# with a shell redirect *before* the coverage scan finishes, so for the whole
# ~21 minute scan the path exists and is empty. On 2026-12-04 that handed a
# 0-byte report to launch-decision, which is how a failed pilot could
# authorize a seven-day window.
#
# Readiness is "non-empty AND size-stable". The producer has no
# temp-file/atomic-rename protocol to wait on, so the size is re-sampled across
# consecutive polls instead: a report that is still being written keeps changing
# and is never read. Wall-clock budget is at most 180 x (60s sleep + 15s
# stability check).
#
# A file that exists but stays 0 bytes for a sustained quiet period is *not*
# an in-progress report: the producer only creates the path once and the scan
# that fills it takes ~21 minutes, so an unchanged 0-byte file for several
# consecutive minutes means the producing command already died and left the
# truncated artifact behind. Refusing then, instead of after the full budget,
# is what keeps a failed pilot from stalling the transition for three hours.
EMPTY_QUIET_POLLS=0
EMPTY_QUIET_LIMIT=5
COVERAGE_READY=0
for _ in {1..180}; do
  if [[ -f "$COVERAGE" ]]; then
    SIZE_NOW=$(stat -f %z "$COVERAGE" 2>/dev/null || echo 0)
    if [[ "$SIZE_NOW" -gt 0 ]]; then
      EMPTY_QUIET_POLLS=0
      STABLE=1
      for _ in {1..3}; do
        sleep 5
        SIZE_NEXT=$(stat -f %z "$COVERAGE" 2>/dev/null || echo 0)
        if [[ "$SIZE_NEXT" != "$SIZE_NOW" ]]; then
          STABLE=0
          break
        fi
      done
      if [[ "$STABLE" == "1" ]]; then
        COVERAGE_READY=1
        break
      fi
    else
      EMPTY_QUIET_POLLS=$((EMPTY_QUIET_POLLS + 1))
      if [[ "$EMPTY_QUIET_POLLS" -ge "$EMPTY_QUIET_LIMIT" ]]; then
        refuse empty 7 \
          "coverage report has been 0 bytes for $EMPTY_QUIET_LIMIT consecutive minutes; the producing command failed"
      fi
    fi
  fi
  sleep 60
done

if [[ "$COVERAGE_READY" != "1" ]]; then
  if [[ ! -f "$COVERAGE" ]]; then
    refuse never-appeared 3 "no coverage report at this path after 180 minutes"
  fi
  SIZE_NOW=$(stat -f %z "$COVERAGE" 2>/dev/null || echo 0)
  if [[ "$SIZE_NOW" -eq 0 ]]; then
    refuse empty 7 "coverage report is 0 bytes; the producing command failed"
  fi
  refuse never-stabilized 10 "coverage report kept changing size; it never completed"
fi

# --- Validate the report before any decision is made ----------------------
# launch-decision does fail closed on malformed input, but a bare failure is
# not diagnosable from the log. This pre-check names the refusal reason and
# gives it its own exit code. The launch-decision call below is still the
# authority on the decision itself and is deliberately kept.
#
# The required fields are exactly the ones launch-decision reads
# (src/main.rs, Command::LaunchDecision):
#   readiness            (top level, or nested under scan for window_snapshot)
#   readiness.pilot_pass must be a bool     -> decide_launch's verdict
#   readiness.reasons    must be an array of strings
#   readiness.status     must be a string   -> copied into the decision doc
# A non-string element of `reasons` would be silently dropped by
# launch-decision's filter_map(as_str), which would weaken the exception
# check, so element types are validated too.
set +e
COVERAGE_VERDICT=$(python3 - "$COVERAGE" <<'PY'
import json
import os
import sys

path = sys.argv[1]

try:
    size = os.path.getsize(path)
except OSError as exc:
    print("MISSING unreadable: %s" % exc)
    raise SystemExit(0)

if size == 0:
    print("EMPTY 0 bytes")
    raise SystemExit(0)

try:
    with open(path, "rb") as handle:
        report = json.load(handle)
except Exception as exc:  # any decode failure is a refusal
    print("UNPARSEABLE %s" % exc)
    raise SystemExit(0)

if not isinstance(report, dict):
    print("UNPARSEABLE top-level value is %s, not a JSON object" % type(report).__name__)
    raise SystemExit(0)

readiness = report.get("readiness")
if readiness is None:
    scan = report.get("scan")
    if isinstance(scan, dict):
        readiness = scan.get("readiness")

if not isinstance(readiness, dict):
    print("MISSING no readiness object at 'readiness' or 'scan.readiness'")
    raise SystemExit(0)

problems = []

pilot_pass = readiness.get("pilot_pass")
if not isinstance(pilot_pass, bool):
    problems.append(
        "readiness.pilot_pass must be a boolean, got %s" % type(pilot_pass).__name__
    )

reasons = readiness.get("reasons")
if not isinstance(reasons, list):
    problems.append("readiness.reasons must be an array, got %s" % type(reasons).__name__)
else:
    for index, reason in enumerate(reasons):
        if not isinstance(reason, str):
            problems.append(
                "readiness.reasons[%d] must be a string, got %s"
                % (index, type(reason).__name__)
            )

status = readiness.get("status")
if not isinstance(status, str):
    problems.append("readiness.status must be a string, got %s" % type(status).__name__)

if problems:
    print("MISSING " + "; ".join(problems))
    raise SystemExit(0)

print("OK")
PY
)
set -e

case "$COVERAGE_VERDICT" in
  OK)
    echo "LAUNCH_GATE_ACCEPTED coverage=$COVERAGE verdict=OK $(date -Iseconds)" >> "$FULL_OUT/transition.log"
    ;;
  EMPTY*)
    refuse empty 7 "$COVERAGE_VERDICT"
    ;;
  UNPARSEABLE*)
    refuse unparseable 8 "$COVERAGE_VERDICT"
    ;;
  MISSING\ unreadable*)
    # The path was present when the wait loop ended and vanished before this
    # pre-check read it. That is "never appeared", not a field problem.
    refuse never-appeared 3 "$COVERAGE_VERDICT"
    ;;
  MISSING*)
    refuse missing-required-fields 9 "$COVERAGE_VERDICT"
    ;;
  *)
    refuse unknown-validator-verdict 9 "$COVERAGE_VERDICT"
    ;;
esac

# The decision logic lives in the tested Rust binary (launch::decide_launch).
# A shell re-implementation is how a pilot that exited early was previously
# allowed to authorize a seven-day window.
EXCEPTION_FLAG=()
if [[ "$ALLOW_OLD_RESOLVER_EXCEPTION" == "1" ]]; then
  EXCEPTION_FLAG=(--allow-exception)
fi
if ! "$BIN" launch-decision \
  --coverage "$COVERAGE" \
  --out "$FULL_OUT/launch-decision.json" \
  "${EXCEPTION_FLAG[@]}" >> "$FULL_OUT/transition.log" 2>&1; then
  echo "pilot gate did not pass; 7-day launch blocked $(date -Iseconds)" >> "$FULL_OUT/transition.log"
  exit 2
fi


if [[ "$DRY_RUN" == "1" ]]; then
  echo "dry run: launch decision accepted $(date -Iseconds)" >> "$FULL_OUT/transition.log"
  exit 0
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
