#!/bin/zsh
# Finalize a completed full-MM data window. This script does not start or stop
# a collector and never claims MM readiness on its own; it writes a reviewed
# scan whose readiness field comes from the Rust evaluator.
#
# Usage:
#   finalize_full_window.sh <journal> <session-id> <out-dir> <order-a> <order-b> [resolutions-json]
# Each order is <public-token-id>:<buy|sell>:<price>:<size>. Use maker prices;
# the simulator refuses marketable taker orders.
# When the optional resolutions-json path is supplied, a public Gamma
# resolution-sweep is created there (unless it already exists) and the coverage
# scan is run with that evidence. Set PM_PROXY when the public endpoints require
# the same proxy as collection. Post-run evidence is explicitly not backdated
# into event-time replay.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
# Tests may point at an incompatible binary without replacing the release
# artifact. The capability probe below always executes this path; existence is
# never accepted as proof that the binary supports the requested commands.
BIN=${POLYWEATHER_COLLECTOR_BIN:-"$ROOT/rust/collector/target/release/polyweather-collector"}
PROFILE="$ROOT/rust/profiles/weather.toml"
JOURNAL=${1:?journal path}
SESSION=${2:?session id}
OUT_DIR=${3:?output directory}
ORDER_A=${4:?first maker order}
ORDER_B=${5:?second maker order}
RESOLUTIONS=${6:-}
PROXY=${PM_PROXY:-}
ALLOW_UNVERIFIED=${PM_ALLOW_UNVERIFIED:-0}
REPLAY_TOKEN=${ORDER_A%%:*}

EXIT_PREFLIGHT=11
EXIT_COVERAGE=12
EXIT_REPLAY=13
EXIT_PORTFOLIO=14

[[ -f "$JOURNAL" ]] || { echo "journal not found: $JOURNAL" >&2; exit 2; }
[[ -n "$ORDER_A" && -n "$ORDER_B" && "$ORDER_A" == *:*:*:* && "$ORDER_B" == *:*:*:* ]] || {
  echo "two <token>:<buy|sell>:<price>:<size> orders required" >&2; exit 2;
}
mkdir -p "$OUT_DIR"

echo "finalize start $(date -Iseconds)" >> "$OUT_DIR/finalize.log"
cd "$ROOT"
export PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:$PATH"
cargo build --release --manifest-path rust/collector/Cargo.toml >> "$OUT_DIR/finalize.log" 2>&1

# A completed seven-day journal ends in SessionEnd and must be read with
# `journal_verified=true`. Do not force the unverified flag on the normal path:
# doing so would stamp a completed window as truncated. For an interrupted or
# pre-SessionEnd pilot, set PM_ALLOW_UNVERIFIED=1 explicitly; the flag is then
# passed to every read-side producer and the coverage report keeps its
# unverified label.
UNVERIFIED_FLAG=()
if [[ "$ALLOW_UNVERIFIED" == "1" ]]; then
  UNVERIFIED_FLAG=(--allow-unverified-journal)
fi
COVERAGE_ARGS=(coverage --events "$JOURNAL" --profile "$PROFILE" "${UNVERIFIED_FLAG[@]}")
REPLAY_ARGS=(replay --events "$JOURNAL" --token "$REPLAY_TOKEN" --clock receive "${UNVERIFIED_FLAG[@]}")
PORTFOLIO_ARGS=(simulate-portfolio --events "$JOURNAL" \
  --order "$ORDER_A" --order "$ORDER_B" \
  --participation 1 --latency-ms 0 "${UNVERIFIED_FLAG[@]}")
SWEEP_ARGS=()
if [[ -n "$RESOLUTIONS" ]]; then
  if [[ ! -f "$RESOLUTIONS" ]]; then
    SWEEP_ARGS=(resolution-sweep --events "$JOURNAL" --out "$RESOLUTIONS" "${UNVERIFIED_FLAG[@]}")
    if [[ -n "$PROXY" ]]; then
      SWEEP_ARGS+=(--proxy "$PROXY")
    fi
  fi
  COVERAGE_ARGS+=(--resolutions "$RESOLUTIONS")
fi

# Every refusal is logged with the same stable, greppable prefix as the launch
# gate. On 2026-12-04 a coverage run died and left a 0-byte coverage report
# after a full 21-minute scan of the journal. Run the built binary's subcommand
# help before any journal hash, sweep, or scan, so a binary that cannot serve
# the requested flags fails in seconds instead of after a full scan.
refuse() {
  local reason=$1 code=$2 detail=${3:-}
  local line="FINALIZE_GATE_REFUSED reason=$reason exit=$code"
  if [[ -n "$detail" ]]; then
    line="$line $detail"
  fi
  line="$line bin=$BIN at=$(date -Iseconds)"
  echo "$line" >> "$OUT_DIR/finalize.log"
  echo "$line" >&2
  exit "$code"
}

preflight_flags() {
  local -a args=("$@")
  local subcommand=${args[1]}
  local help probe_status=0
  local arg

  help=$("$BIN" "$subcommand" --help 2>&1) || probe_status=$?
  if (( probe_status != 0 )); then
    refuse preflight-probe-failed "$EXIT_PREFLIGHT" \
      "subcommand=$subcommand probe_exit=$probe_status"
  fi

  for arg in "${args[@]}"; do
    [[ "$arg" == --* ]] || continue
    if ! grep -Eq -- "^[[:space:]]+${arg}([[:space:]]|$)" <<< "$help"; then
      refuse missing-capability "$EXIT_PREFLIGHT" \
        "subcommand=$subcommand capability=$arg"
    fi
  done
}

log_stage_failure() {
  local stage=$1 code=$2 bin_exit=$3 artifact=$4
  local line="FINALIZE_GATE_REFUSED reason=${stage}-failed exit=$code stage=$stage bin_exit=$bin_exit artifact=$artifact bin=$BIN at=$(date -Iseconds)"
  echo "$line" >> "$OUT_DIR/finalize.log"
  echo "$line" >&2
}

if (( ${#SWEEP_ARGS[@]} > 0 )); then
  preflight_flags "${SWEEP_ARGS[@]}"
fi
preflight_flags "${COVERAGE_ARGS[@]}"
preflight_flags "${REPLAY_ARGS[@]}"
preflight_flags "${PORTFOLIO_ARGS[@]}"

SIZE=$(stat -f %z "$JOURNAL")
SHA=$(shasum -a 256 "$JOURNAL" | awk '{print $1}')
echo "journal bytes=$SIZE sha256=$SHA" >> "$OUT_DIR/finalize.log"

if (( ${#SWEEP_ARGS[@]} > 0 )); then
  /usr/bin/time -l "$BIN" "${SWEEP_ARGS[@]}" \
    > "$OUT_DIR/final-resolution-sweep.log" 2> "$OUT_DIR/final-resolution-sweep.time"
fi

COVERAGE_STATUS=0
/usr/bin/time -l "$BIN" "${COVERAGE_ARGS[@]}" \
  > "$OUT_DIR/final-coverage.json" 2> "$OUT_DIR/final-coverage.time" || COVERAGE_STATUS=$?
echo "$COVERAGE_STATUS" > "$OUT_DIR/final-coverage.status"
if (( COVERAGE_STATUS != 0 )); then
  log_stage_failure coverage "$EXIT_COVERAGE" "$COVERAGE_STATUS" "$OUT_DIR/final-coverage.json"
fi

REPLAY_STATUS=0
/usr/bin/time -l "$BIN" "${REPLAY_ARGS[@]}" \
  > "$OUT_DIR/final-replay.json" 2> "$OUT_DIR/final-replay.time" || REPLAY_STATUS=$?
echo "$REPLAY_STATUS" > "$OUT_DIR/final-replay.status"
if (( REPLAY_STATUS != 0 )); then
  log_stage_failure replay "$EXIT_REPLAY" "$REPLAY_STATUS" "$OUT_DIR/final-replay.json"
fi

PORTFOLIO_STATUS=0
/usr/bin/time -l "$BIN" "${PORTFOLIO_ARGS[@]}" \
  > "$OUT_DIR/final-portfolio.json" 2> "$OUT_DIR/final-portfolio.time" || PORTFOLIO_STATUS=$?
echo "$PORTFOLIO_STATUS" > "$OUT_DIR/final-portfolio.status"
if (( PORTFOLIO_STATUS != 0 )); then
  log_stage_failure portfolio "$EXIT_PORTFOLIO" "$PORTFOLIO_STATUS" "$OUT_DIR/final-portfolio.json"
fi

REPORT_STATUS=0
python3 - "$OUT_DIR" "$SIZE" "$SHA" "$SESSION" "$RESOLUTIONS" \
  "$COVERAGE_STATUS" "$REPLAY_STATUS" "$PORTFOLIO_STATUS" \
  "$EXIT_COVERAGE" "$EXIT_REPLAY" "$EXIT_PORTFOLIO" "$BIN" <<'PY' || REPORT_STATUS=$?
import json
import sys
from datetime import datetime
from pathlib import Path

out = Path(sys.argv[1])
size = int(sys.argv[2])
sha = sys.argv[3]
session = sys.argv[4]
resolutions = sys.argv[5] or None
coverage_status = int(sys.argv[6])
replay_status = int(sys.argv[7])
portfolio_status = int(sys.argv[8])
stage_exit = {
    "coverage": int(sys.argv[9]),
    "replay": int(sys.argv[10]),
    "portfolio": int(sys.argv[11]),
}
bin_path = sys.argv[12]

def read_text(name):
    try:
        return (out / name).read_text()
    except OSError as exc:
        return "unable to read %s: %s\n" % (name, exc)

def failed_result(status, time_text, artifact_error=None):
    result = {"status": "failed", "exit_code": status, "error": time_text}
    if artifact_error is not None:
        result["artifact_error"] = artifact_error
    return result

def load_stage_report(stage, status, artifact_name, time_name):
    time_text = read_text(time_name)
    artifact = out / artifact_name
    artifact_error = None

    if status != 0:
        result = failed_result(status, time_text)
        return result, {
            "stage": stage,
            "reason": "%s-failed" % stage,
            "exit_code": stage_exit[stage],
            "bin_exit_code": status,
            "artifact": str(artifact),
        }

    try:
        text = artifact.read_text()
    except OSError as exc:
        artifact_error = "unable to read report: %s" % exc
        result = failed_result(status, time_text, artifact_error)
    else:
        if not text.strip():
            artifact_error = "report is empty"
            result = failed_result(status, time_text, artifact_error)
        else:
            try:
                result = json.loads(text)
            except Exception as exc:  # malformed producer output also fails closed
                artifact_error = "report is not valid JSON: %s" % exc
                result = failed_result(status, time_text, artifact_error)
            else:
                if not isinstance(result, dict):
                    artifact_error = "report top-level value is not a JSON object"
                    result = failed_result(status, time_text, artifact_error)

    if artifact_error is None:
        return result, None
    return result, {
        "stage": stage,
        "reason": "%s-output-failed" % stage,
        "exit_code": stage_exit[stage],
        "bin_exit_code": status,
        "artifact": str(artifact),
        "artifact_error": artifact_error,
    }

def timing(name):
    text = read_text(name)
    wall = None
    rss = None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "real":
            try:
                wall = float(parts[0])
            except ValueError:
                pass
        if "maximum resident set size" in line:
            try:
                rss = int(parts[0])
            except (ValueError, IndexError):
                pass
    return {"wall_seconds": wall, "peak_rss_bytes": rss}

coverage, coverage_failure = load_stage_report(
    "coverage", coverage_status, "final-coverage.json", "final-coverage.time"
)
replay, replay_failure = load_stage_report(
    "replay", replay_status, "final-replay.json", "final-replay.time"
)
portfolio, portfolio_failure = load_stage_report(
    "portfolio", portfolio_status, "final-portfolio.json", "final-portfolio.time"
)
failures = [
    failure
    for failure in (coverage_failure, replay_failure, portfolio_failure)
    if failure is not None
]
failure_exit = failures[0]["exit_code"] if failures else 0
final_status = "FINAL_SCAN_FAILED" if failures else "FINAL_SCAN_AWAITING_REVIEW"
note = (
    "FINALIZATION FAILED: this is incomplete evidence. Inspect top-level "
    "failures and the per-stage .time files. "
    if failures
    else ""
) + (
    "Review the evaluator readiness field and the journal duration before "
    "making any MM readiness claim. Raw journals stay under data/rust/ and "
    "are never committed."
)
doc = {
    "schema": "polyweather.full_window_scan.v1",
    "status": final_status,
    "session_id": session,
    "journal": {"bytes": size, "sha256": sha},
    "coverage": coverage,
    "postrun_resolution_evidence": {
        "path": resolutions,
        "included": resolutions is not None,
        "backdated_into_event_time_replay": False,
    },
    "arbitrary_leg_replay": {
        "clock": "receive",
        "result": replay,
    },
    "portfolio_replay": portfolio,
    "failure_exit_code": failure_exit,
    "failures": failures,
    "coverage_performance": timing("final-coverage.time"),
    "replay_performance": timing("final-replay.time"),
    "portfolio_performance": timing("final-portfolio.time"),
    "readiness": coverage.get("readiness"),
    "pnl_status": "PNL_PENDING",
    "private_lifecycle": "DATA_BLOCKED",
    "production": "NO-GO",
    "note": note,
}
(out / "final-report.json").write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")

# The shell logs a non-zero producer exit as soon as it is observed. A producer
# that exits zero but leaves an empty or malformed artifact is also a stage
# failure, so log that case with the same stable prefix after the report exists.
for failure in failures:
    if failure["bin_exit_code"] != 0:
        continue
    line = (
        "FINALIZE_GATE_REFUSED reason=%s exit=%s stage=%s bin_exit=0 "
        "artifact=%s bin=%s detail=%s at=%s"
        % (
            failure["reason"],
            failure["exit_code"],
            failure["stage"],
            failure["artifact"],
            bin_path,
            failure.get("artifact_error", "unknown output failure"),
            datetime.now().astimezone().isoformat(timespec="seconds"),
        )
    )
    with (out / "finalize.log").open("a") as handle:
        handle.write(line + "\n")
    print(line, file=sys.stderr)

raise SystemExit(failure_exit)
PY

if (( REPORT_STATUS != 0 )); then
  echo "FINALIZE_FAILED exit=$REPORT_STATUS report=$OUT_DIR/final-report.json at=$(date -Iseconds)" >> "$OUT_DIR/finalize.log"
  echo "FINALIZE_FAILED exit=$REPORT_STATUS report=$OUT_DIR/final-report.json at=$(date -Iseconds)" >&2
  exit "$REPORT_STATUS"
fi

echo "finalize done $(date -Iseconds)" >> "$OUT_DIR/finalize.log"
