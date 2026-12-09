#!/bin/zsh
# Wait for a completed 24h pilot and its coverage scan, then start the 7-day
# public collector only when the evaluator reports pilot_pass=true. There is no
# old-binary exception path: current-source evidence must bind the pilot scan,
# the launch decision, and the new collector to one immutable binary digest.
#
# Usage:
#   start_full_7d_after_pilot.sh <pilot-pid> <pilot-start-epoch> <pilot-out-dir> <full-out-root>
#
# Set DRY_RUN=1 to evaluate the pilot decision without launching the collector.
set -euo pipefail

if [[ $# -ne 4 ]]; then
  echo "usage: $0 <pilot-pid> <pilot-start-epoch> <pilot-out-dir> <full-out-root>" >&2
  exit 2
fi

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
PILOT_PID=$1
PILOT_START_EPOCH=$2
PILOT_OUT=$3
FULL_OUT=$4
DRY_RUN=${DRY_RUN:-0}
PROFILE=${POLYWEATHER_PROFILE:-"$ROOT/rust/profiles/weather.toml"}
BIN=${POLYWEATHER_COLLECTOR_BIN:?set POLYWEATHER_COLLECTOR_BIN to the immutable collector binary that produced the pilot scan}
case "$BIN" in
  */target/*)
    echo "refusing a mutable target/ binary; copy the reviewed release to an immutable path first: $BIN" >&2
    exit 2
    ;;
esac
PROXY=${PM_PROXY:-socks5://127.0.0.1:10808}
EXPECTED_END=$((PILOT_START_EPOCH + 24 * 60 * 60))
COVERAGE="$PILOT_OUT/final-coverage-24h.json"
PILOT_SESSION=${POLYWEATHER_PILOT_SESSION:-}

file_mtime() {
  stat -f %m "$1" 2>/dev/null || stat -c %Y "$1" 2>/dev/null
}

[[ -f "$PROFILE" ]] || { echo "profile not found: $PROFILE" >&2; exit 2; }
[[ -x "$BIN" ]] || { echo "collector binary not executable: $BIN" >&2; exit 2; }
PROFILE_NAME=$(python3 -c 'import sys,tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["name"])' "$PROFILE") || {
  echo "profile does not declare a valid name: $PROFILE" >&2
  exit 2
}
if [[ -n "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ]]; then
  echo "refusing launch from a dirty tracked worktree; commit the reviewed source first" >&2
  exit 2
fi
HEAD_SHA=$(git -C "$ROOT" rev-parse HEAD)
BIN_SHA=$(shasum -a 256 "$BIN" | awk '{print $1}')
PROFILE_SHA=$(shasum -a 256 "$PROFILE" | awk '{print $1}')
BUILD_INFO=$("$BIN" build-info 2>/dev/null) || {
  echo "collector binary does not support the required build-info command: $BIN" >&2
  exit 2
}
BIN_GIT_SHA=$(python3 -c 'import json,sys
try:
    doc = json.loads(sys.argv[1])
except Exception as exc:
    raise SystemExit("build-info is not valid JSON: %s" % exc)
if doc.get("schema") != "polyweather.build_info.v1":
    raise SystemExit("build-info schema mismatch")
if doc.get("binary_sha256") != sys.argv[2]:
    raise SystemExit("build-info binary_sha256 does not match the executable")
git_sha = doc.get("git_sha", "unknown")
if git_sha != sys.argv[3]:
    raise SystemExit("build-info git_sha %r does not match clean HEAD %s" % (git_sha, sys.argv[3]))
print(git_sha)' "$BUILD_INFO" "$BIN_SHA" "$HEAD_SHA") || {
  echo "collector build-info failed provenance verification: $BIN" >&2
  exit 2
}

mkdir -p "$FULL_OUT"
echo "transition start $(date -Iseconds) pid=$PILOT_PID expected_end=$EXPECTED_END bin=$BIN binary_sha256=$BIN_SHA git_sha=$BIN_GIT_SHA profile_sha256=$PROFILE_SHA" >> "$FULL_OUT/transition.log"

if [[ -z "$PILOT_SESSION" && -f "$PILOT_OUT/pilot-session.txt" ]]; then
  PILOT_SESSION=$(tr -d '[:space:]' < "$PILOT_OUT/pilot-session.txt")
fi
if [[ -z "$PILOT_SESSION" ]]; then
  echo "LAUNCH_GATE_REFUSED reason=pilot-session-binding-missing exit=9 detail=set POLYWEATHER_PILOT_SESSION or write $PILOT_OUT/pilot-session.txt at=$(date -Iseconds)" >> "$FULL_OUT/transition.log"
  exit 9
fi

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

COVERAGE_MTIME=$(file_mtime "$COVERAGE" || true)
if [[ -z "$COVERAGE_MTIME" || "$COVERAGE_MTIME" -lt $((PILOT_START_EPOCH - 300)) ]]; then
  refuse stale-coverage 9 "coverage mtime=${COVERAGE_MTIME:-missing} predates pilot start $PILOT_START_EPOCH"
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
COVERAGE_VERDICT=$(python3 - "$COVERAGE" "$BIN_SHA" "$BIN_GIT_SHA" "$PROFILE_SHA" "$PILOT_SESSION" <<'PY'
import json
import os
import sys

path = sys.argv[1]
expected_bin_sha = sys.argv[2]
expected_git_sha = sys.argv[3]
expected_profile_sha = sys.argv[4]
expected_session = sys.argv[5]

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

problems = []

if report.get("schema") != "polyweather.coverage_report.v1":
    problems.append(
        "schema must be polyweather.coverage_report.v1, got %r" % (report.get("schema"),)
    )

if report.get("session_id") != expected_session:
    problems.append(
        "session_id %r does not match pilot session %r"
        % (report.get("session_id"), expected_session)
    )

if report.get("journal_verified") is not True:
    problems.append("journal_verified must be true for a pilot launch decision")

readiness = report.get("readiness")
if readiness is None:
    scan = report.get("scan")
    if isinstance(scan, dict):
        readiness = scan.get("readiness")

if not isinstance(readiness, dict):
    print("MISSING no readiness object at 'readiness' or 'scan.readiness'")
    raise SystemExit(0)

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

scan = report.get("scan") if isinstance(report.get("scan"), dict) else None
profile = report.get("profile")
if not isinstance(profile, dict) and scan is not None:
    profile = scan.get("profile")
if not isinstance(profile, dict):
    problems.append("profile object is missing")
elif profile.get("sha256") != expected_profile_sha:
    problems.append(
        "profile.sha256 %r does not match %s"
        % (profile.get("sha256"), expected_profile_sha)
    )

provenance = report.get("provenance")
if not isinstance(provenance, dict) and scan is not None:
    provenance = scan.get("provenance")
if not isinstance(provenance, dict):
    problems.append("provenance object is missing")
else:
    if provenance.get("binary_sha256") != expected_bin_sha:
        problems.append(
            "provenance.binary_sha256 %r does not match immutable binary %s"
            % (provenance.get("binary_sha256"), expected_bin_sha)
        )
    if provenance.get("git_sha") != expected_git_sha:
        problems.append(
            "provenance.git_sha %r does not match clean HEAD %s"
            % (provenance.get("git_sha"), expected_git_sha)
        )
    journal_bytes = provenance.get("journal_bytes")
    if not isinstance(journal_bytes, int) or journal_bytes <= 0:
        problems.append("provenance.journal_bytes must be a positive integer")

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
# allowed to authorize a seven-day window. Current-source launches never pass
# the historical resolver exception flag.
if ! "$BIN" launch-decision \
  --coverage "$COVERAGE" \
  --out "$FULL_OUT/launch-decision.json" >> "$FULL_OUT/transition.log" 2>&1; then
  echo "pilot gate did not pass; 7-day launch blocked $(date -Iseconds)" >> "$FULL_OUT/transition.log"
  exit 2
fi


COVERAGE_SHA=$(shasum -a 256 "$COVERAGE" | awk '{print $1}')
python3 - "$FULL_OUT/launch-provenance.json" "$BIN" "$BIN_SHA" "$BIN_GIT_SHA" \
  "$HEAD_SHA" "$PROFILE" "$PROFILE_SHA" "$COVERAGE" "$COVERAGE_SHA" <<'PY'
import json
import sys
from pathlib import Path

out, bin_path, bin_sha, git_sha, head_sha, profile_path, profile_sha, coverage_path, coverage_sha = sys.argv[1:10]
doc = {
    "schema": "polyweather.launch_provenance.v1",
    "status": "PILOT_GATE_PASSED",
    "collector_binary": {"path": bin_path, "sha256": bin_sha},
    "git_sha": git_sha,
    "clean_head_sha": head_sha,
    "profile": {"path": profile_path, "sha256": profile_sha},
    "pilot_coverage": {"path": coverage_path, "sha256": coverage_sha},
    "pnl_status": "PNL_PENDING",
    "private_lifecycle": "DATA_BLOCKED",
    "production": "NO-GO",
}
Path(out).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY

if [[ "$DRY_RUN" == "1" ]]; then
  echo "dry run: launch decision accepted $(date -Iseconds)" >> "$FULL_OUT/transition.log"
  exit 0
fi

if [[ -f "$FULL_OUT/collector.pid" ]] && kill -0 "$(cat "$FULL_OUT/collector.pid")" 2>/dev/null; then
  echo "a collector already appears to be running; refusing duplicate launch" >> "$FULL_OUT/transition.log"
  exit 4
fi

cd "$ROOT"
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
  SESSION_DIR=$(find "$FULL_OUT/$PROFILE_NAME" -maxdepth 1 -mindepth 1 -type d 2>/dev/null | sort | tail -1)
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
  "cd '$ROOT' && POLYWEATHER_COLLECTOR_BIN='$BIN' POLYWEATHER_PROFILE='$PROFILE' rust/collector/scripts/monitor_full_7d.sh '$JOURNAL' '$SESSION' '$SNAP_DIR' '$FULL_PID' '$START_EPOCH' >> '$SNAP_DIR/monitor-run.log' 2>&1"

python3 - "$FULL_OUT/launch-summary.json" "$SESSION" "$FULL_PID" "$START_EPOCH" "$JOURNAL" \
  "$BIN" "$BIN_SHA" "$BIN_GIT_SHA" "$PROFILE" "$PROFILE_SHA" "$FULL_OUT/launch-provenance.json" <<'PY'
import json
import sys

out, session, pid, start, journal, bin_path, bin_sha, bin_git_sha, profile_path, profile_sha, provenance_path = sys.argv[1:12]
start = int(start)
doc = {
    "schema": "polyweather.full_launch_summary.v1",
    "status": "RUNNING",
    "session_id": session,
    "pid": int(pid),
    "start_epoch": start,
    "expected_end_epoch": start + 7 * 24 * 60 * 60,
    "journal": journal,
    "collector_binary": {"path": bin_path, "sha256": bin_sha, "git_sha": bin_git_sha},
    "profile": {"path": profile_path, "sha256": profile_sha},
    "launch_provenance": provenance_path,
    "monitor_tmux": "polyweather-monitor-7d",
    "collector_tmux": "polyweather-full-7d",
    "pnl_status": "PNL_PENDING",
    "production": "NO-GO",
}
open(out, "w").write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY
echo "7-day launch complete $(date -Iseconds) session=$SESSION pid=$FULL_PID" >> "$FULL_OUT/transition.log"
