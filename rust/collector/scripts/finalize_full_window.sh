#!/bin/zsh
# Finalize a completed full-MM data window. This script does not start or stop
# a collector and never claims MM readiness on its own; it writes a reviewed
# scan whose readiness field comes from the Rust evaluator.
#
# Usage:
#   finalize_full_window.sh <journal> <session-id> <out-dir> <order-a> <order-b> [resolutions-json]
# Each order is <public-token-id>:<buy|sell>:<price>:<size>. Use maker prices;
# the simulator refuses marketable taker orders.
# The resolutions-json path is required for an MM-readiness finalization: it
# supplies the independent lifecycle denominator and lets the finalizer run the
# public trade denominator re-sweep. If omitted, the script still writes a
# diagnostic pre-denominator scan but refuses a final MM-readiness result. Set
# PM_PROXY when the public endpoints require the same proxy as collection.
# Post-run evidence is explicitly not backdated into event-time replay.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
# Evidence production requires an explicit immutable binary. Never fall back
# to target/release: that path can be replaced between the collector launch,
# the scans, and the final attestation.
BIN=${POLYWEATHER_COLLECTOR_BIN:?set POLYWEATHER_COLLECTOR_BIN to the immutable prebuilt collector binary}
case "$BIN" in
  */target/*)
    echo "refusing a mutable target/ binary; copy the reviewed release to an immutable path first: $BIN" >&2
    exit 2
    ;;
esac
PROFILE=${POLYWEATHER_PROFILE:-"$ROOT/rust/profiles/weather.toml"}
JOURNAL=${1:?journal path}
SESSION=${2:?session id}
OUT_DIR=${3:?output directory}
ORDER_A=${4:?first maker order}
ORDER_B=${5:?second maker order}
RESOLUTIONS=${6:-}
PROXY=${PM_PROXY:-}
ALLOW_UNVERIFIED=${PM_ALLOW_UNVERIFIED:-0}
PORTFOLIO_PARTICIPATION=${PM_PORTFOLIO_PARTICIPATION:-1}
PORTFOLIO_LATENCY_MS=${PM_PORTFOLIO_LATENCY_MS:-0}
REPLAY_TOKEN=${ORDER_A%%:*}

EXIT_PREFLIGHT=11
EXIT_COVERAGE=12
EXIT_REPLAY=13
EXIT_PORTFOLIO=14
EXIT_DENOMINATOR=15
EXIT_POSTRUN=16
EXIT_MANIFEST=17
EXIT_UNVERIFIED=18

[[ -f "$JOURNAL" ]] || { echo "journal not found: $JOURNAL" >&2; exit 2; }
[[ -n "$ORDER_A" && -n "$ORDER_B" && "$ORDER_A" == *:*:*:* && "$ORDER_B" == *:*:*:* ]] || {
  echo "two <token>:<buy|sell>:<price>:<size> orders required" >&2; exit 2;
}
[[ -n "${ORDER_A%%:*}" && -n "${ORDER_B%%:*}" ]] || {
  echo "portfolio order token ids must be non-empty" >&2; exit 2;
}
case "$PORTFOLIO_LATENCY_MS" in
  ''|*[!0-9]*) echo "PM_PORTFOLIO_LATENCY_MS must be a non-negative integer" >&2; exit 2 ;;
esac
[[ "${ORDER_A%%:*}" != "${ORDER_B%%:*}" ]] || {
  echo "the two portfolio orders must target different outcome legs" >&2; exit 2;
}
mkdir -p "$OUT_DIR"
if [[ -e "$OUT_DIR/final-report.json" && "${POLYWEATHER_ALLOW_OVERWRITE:-0}" != "1" ]]; then
  echo "refusing to overwrite existing $OUT_DIR/final-report.json; set POLYWEATHER_ALLOW_OVERWRITE=1 for a deliberate re-run" >&2
  exit 2
fi
if [[ -n "$RESOLUTIONS" && -f "$RESOLUTIONS" ]]; then
  python3 - "$RESOLUTIONS" "$SESSION" <<'PYDOC'
import json, sys
path, expected = sys.argv[1], sys.argv[2]
doc = json.load(open(path))
if doc.get("schema") != "polyweather.postrun_resolution_evidence.v1":
    raise SystemExit("existing post-run evidence has the wrong schema")
if doc.get("postrun") is not True:
    raise SystemExit("existing post-run evidence is not marked postrun=true")
if doc.get("session_id") != expected:
    raise SystemExit("existing post-run evidence belongs to a different session")
PYDOC
fi


echo "finalize start $(date -Iseconds)" >> "$OUT_DIR/finalize.log"
cd "$ROOT"
export PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:$PATH"
# Finalization must use an immutable prebuilt binary, not a fresh build from a
# mutable worktree. The caller prepares and records the collector release.
[[ -x "$BIN" ]] || { echo "collector binary is not executable: $BIN" >&2; exit 2; }
[[ -f "$PROFILE" ]] || { echo "collector profile not found: $PROFILE" >&2; exit 2; }
BIN_SHA=$(shasum -a 256 "$BIN" | awk '{print $1}')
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
print(doc.get("git_sha", "unknown"))' "$BUILD_INFO" "$BIN_SHA") || {
  echo "collector build-info failed provenance verification: $BIN" >&2
  exit 2
}
if [[ "$BIN_GIT_SHA" == "unknown" ]]; then
  echo "collector binary has no clean git provenance (git_sha=unknown): $BIN" >&2
  exit 2
fi
PROFILE_SHA=$(shasum -a 256 "$PROFILE" | awk '{print $1}')
echo "collector binary=$BIN sha256=$BIN_SHA git_sha=$BIN_GIT_SHA" >> "$OUT_DIR/finalize.log"
echo "collector profile=$PROFILE sha256=$PROFILE_SHA" >> "$OUT_DIR/finalize.log"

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
COVERAGE_PRE_ARGS=(coverage --events "$JOURNAL" --profile "$PROFILE" "${UNVERIFIED_FLAG[@]}")
REPLAY_ARGS=(replay --events "$JOURNAL" --profile "$PROFILE" --token "$REPLAY_TOKEN" --clock receive "${UNVERIFIED_FLAG[@]}")
PORTFOLIO_ARGS=(simulate-portfolio --events "$JOURNAL" --profile "$PROFILE" \
  --order "$ORDER_A" --order "$ORDER_B" \
  --participation "$PORTFOLIO_PARTICIPATION" --latency-ms "$PORTFOLIO_LATENCY_MS" "${UNVERIFIED_FLAG[@]}")
SWEEP_ARGS=()
DENOMINATOR_ARGS=()
COVERAGE_PRE="$OUT_DIR/final-coverage-pre-denominator.json"
DENOMINATOR_EXPORT="$OUT_DIR/denominator-trade-export.json"
ATTESTED_DENOMINATORS="$OUT_DIR/attested-denominators.json"
if [[ -n "$RESOLUTIONS" ]]; then
  if [[ ! -f "$RESOLUTIONS" ]]; then
    SWEEP_ARGS=(resolution-sweep --events "$JOURNAL" --out "$RESOLUTIONS" "${UNVERIFIED_FLAG[@]}")
    if [[ -n "$PROXY" ]]; then
      SWEEP_ARGS+=(--proxy "$PROXY")
    fi
  fi
  COVERAGE_PRE_ARGS+=(--resolutions "$RESOLUTIONS")
  COVERAGE_ARGS+=(--resolutions "$RESOLUTIONS")
  DENOMINATOR_ARGS=(denominator-sweep --events "$JOURNAL" \
    --coverage "$COVERAGE_PRE" --postrun "$RESOLUTIONS" \
    --out-export "$DENOMINATOR_EXPORT" --out-attested "$ATTESTED_DENOMINATORS" \
    "${UNVERIFIED_FLAG[@]}")
  if [[ -n "$PROXY" ]]; then
    DENOMINATOR_ARGS+=(--proxy "$PROXY")
  fi
  COVERAGE_ARGS+=(--denominators "$ATTESTED_DENOMINATORS")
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
if (( ${#DENOMINATOR_ARGS[@]} > 0 )); then
  preflight_flags "${DENOMINATOR_ARGS[@]}"
fi
preflight_flags "${COVERAGE_PRE_ARGS[@]}"
if [[ -n "$RESOLUTIONS" ]]; then
  preflight_flags "${COVERAGE_ARGS[@]}"
fi
preflight_flags "${REPLAY_ARGS[@]}"
preflight_flags "${PORTFOLIO_ARGS[@]}"

SIZE=$(stat -f %z "$JOURNAL")
SHA=$(shasum -a 256 "$JOURNAL" | awk '{print $1}')
echo "journal bytes=$SIZE sha256=$SHA" >> "$OUT_DIR/finalize.log"

RESOLUTION_STATUS=0
if (( ${#SWEEP_ARGS[@]} > 0 )); then
  /usr/bin/time -l "$BIN" "${SWEEP_ARGS[@]}" \
    > "$OUT_DIR/final-resolution-sweep.log" 2> "$OUT_DIR/final-resolution-sweep.time" || RESOLUTION_STATUS=$?
  echo "$RESOLUTION_STATUS" > "$OUT_DIR/final-resolution-sweep.status"
  if (( RESOLUTION_STATUS != 0 )); then
    log_stage_failure resolution-sweep "$EXIT_POSTRUN" "$RESOLUTION_STATUS" "$RESOLUTIONS"
  fi
fi

COVERAGE_PRE_STATUS=0
/usr/bin/time -l "$BIN" "${COVERAGE_PRE_ARGS[@]}" \
  > "$COVERAGE_PRE" 2> "$OUT_DIR/final-coverage-pre-denominator.time" || COVERAGE_PRE_STATUS=$?
echo "$COVERAGE_PRE_STATUS" > "$OUT_DIR/final-coverage-pre-denominator.status"
if (( COVERAGE_PRE_STATUS != 0 )); then
  log_stage_failure coverage-pre-denominator "$EXIT_COVERAGE" "$COVERAGE_PRE_STATUS" "$COVERAGE_PRE"
fi

DENOMINATOR_STATUS=0
DENOMINATOR_ATTEMPTED=0
if [[ -n "$RESOLUTIONS" ]]; then
  if (( RESOLUTION_STATUS == 0 && COVERAGE_PRE_STATUS == 0 )); then
    DENOMINATOR_ATTEMPTED=1
    /usr/bin/time -l "$BIN" "${DENOMINATOR_ARGS[@]}" \
      > "$OUT_DIR/final-denominator-sweep.log" 2> "$OUT_DIR/final-denominator-sweep.time" || DENOMINATOR_STATUS=$?
    echo "$DENOMINATOR_STATUS" > "$OUT_DIR/final-denominator-sweep.status"
    if (( DENOMINATOR_STATUS != 0 )); then
      log_stage_failure denominator-sweep "$EXIT_DENOMINATOR" "$DENOMINATOR_STATUS" "$ATTESTED_DENOMINATORS"
    fi
  fi
fi

COVERAGE_STATUS=0
if (( DENOMINATOR_ATTEMPTED == 1 && DENOMINATOR_STATUS == 0 )); then
  /usr/bin/time -l "$BIN" "${COVERAGE_ARGS[@]}" \
    > "$OUT_DIR/final-coverage.json" 2> "$OUT_DIR/final-coverage.time" || COVERAGE_STATUS=$?
  echo "$COVERAGE_STATUS" > "$OUT_DIR/final-coverage.status"
  if (( COVERAGE_STATUS != 0 )); then
    log_stage_failure coverage "$EXIT_COVERAGE" "$COVERAGE_STATUS" "$OUT_DIR/final-coverage.json"
  fi
elif (( COVERAGE_PRE_STATUS == 0 )); then
  # Preserve the scan that was actually produced, but never label it as the
  # attested final report. The report's denominator failure remains explicit.
  cp "$COVERAGE_PRE" "$OUT_DIR/final-coverage.json"
  echo "$COVERAGE_PRE_STATUS" > "$OUT_DIR/final-coverage.status"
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

# The journal is read repeatedly by long stages. Prove the bytes did not
# change (and the size did not grow) between the pre-scan commitment and the
# report.
POST_SIZE=$(stat -f %z "$JOURNAL")
POST_SHA=$(shasum -a 256 "$JOURNAL" | awk '{print $1}')
JOURNAL_MUTATED=0
if [[ "$POST_SIZE" != "$SIZE" || "$POST_SHA" != "$SHA" ]]; then
  JOURNAL_MUTATED=1
  echo "FINALIZE_GATE_REFUSED reason=journal-mutated-during-finalization pre_size=$SIZE post_size=$POST_SIZE pre_sha=$SHA post_sha=$POST_SHA" >> "$OUT_DIR/finalize.log"
fi
POST_PROFILE_SHA=$(shasum -a 256 "$PROFILE" 2>/dev/null | awk '{print $1}' || true)
PROFILE_MUTATED=0
if [[ "$POST_PROFILE_SHA" != "$PROFILE_SHA" ]]; then
  PROFILE_MUTATED=1
  echo "FINALIZE_GATE_REFUSED reason=profile-mutated-during-finalization pre_sha=$PROFILE_SHA post_sha=${POST_PROFILE_SHA:-missing}" >> "$OUT_DIR/finalize.log"
fi

REPORT_STATUS=0
python3 - "$OUT_DIR" "$SIZE" "$SHA" "$SESSION" "$RESOLUTIONS" \
  "$COVERAGE_STATUS" "$REPLAY_STATUS" "$PORTFOLIO_STATUS" \
  "$EXIT_COVERAGE" "$EXIT_REPLAY" "$EXIT_PORTFOLIO" "$BIN" "$ALLOW_UNVERIFIED" \
  "$COVERAGE_PRE_STATUS" "$DENOMINATOR_ATTEMPTED" "$DENOMINATOR_STATUS" \
  "$RESOLUTION_STATUS" "$DENOMINATOR_EXPORT" "$ATTESTED_DENOMINATORS" \
  "$EXIT_DENOMINATOR" "$EXIT_POSTRUN" "$EXIT_MANIFEST" "$JOURNAL" "$EXIT_UNVERIFIED" \
  "$BIN_SHA" "$POST_SIZE" "$POST_SHA" "$JOURNAL_MUTATED" \
  "$PROFILE" "$PROFILE_SHA" "$POST_PROFILE_SHA" "$PROFILE_MUTATED" "$REPLAY_TOKEN" \
  "$BIN_GIT_SHA" "$PORTFOLIO_LATENCY_MS" <<'PY' || REPORT_STATUS=$?
import json
import hashlib
import sys
from datetime import datetime
from decimal import Decimal as PyDecimal, InvalidOperation
from pathlib import Path

out = Path(sys.argv[1])
EXIT_PREFLIGHT_CODE = 11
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
    "coverage-pre-denominator": int(sys.argv[9]),
    "denominator-sweep": int(sys.argv[20]),
    "resolution-sweep": int(sys.argv[21]),
    "collector-manifest": int(sys.argv[22]),
    "finalization": int(sys.argv[24]),
}
bin_path = sys.argv[12]
allow_unverified = sys.argv[13] == "1"
coverage_pre_status = int(sys.argv[14])
denominator_attempted = sys.argv[15] == "1"
denominator_status = int(sys.argv[16])
resolution_status = int(sys.argv[17])
denominator_export = Path(sys.argv[18])
attested_denominators = Path(sys.argv[19])
journal_path = Path(sys.argv[23])
unverified_exit = int(sys.argv[24])
binary_sha = sys.argv[25]
post_scan_size = int(sys.argv[26])
post_scan_sha = sys.argv[27]
journal_mutated = sys.argv[28] == "1"
profile_path = Path(sys.argv[29])
profile_sha = sys.argv[30]
post_profile_sha = sys.argv[31]
profile_mutated = sys.argv[32] == "1"
replay_token = sys.argv[33]
bin_git_sha = sys.argv[34]
portfolio_latency_ms = int(sys.argv[35])

def sha256_file(path):
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None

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

def provenance_failure(stage, report, artifact_name):
    artifact = out / artifact_name
    if not isinstance(report, dict):
        return {
            "stage": stage,
            "reason": "%s-provenance-missing" % stage,
            "exit_code": stage_exit[stage],
            "bin_exit_code": 0,
            "artifact": str(artifact),
            "artifact_error": "report is not an object, so its producing binary is unknown",
        }
    provenance = report.get("provenance")
    if not isinstance(provenance, dict):
        return {
            "stage": stage,
            "reason": "%s-provenance-missing" % stage,
            "exit_code": stage_exit[stage],
            "bin_exit_code": 0,
            "artifact": str(artifact),
            "artifact_error": "report does not identify its producing binary",
        }
    if provenance.get("binary_sha256") != binary_sha:
        return {
            "stage": stage,
            "reason": "%s-binary-sha256-mismatch" % stage,
            "exit_code": stage_exit[stage],
            "bin_exit_code": 0,
            "artifact": str(artifact),
            "artifact_error": "report binary_sha256 %r does not match finalizer binary %s"
            % (provenance.get("binary_sha256"), binary_sha),
        }
    if provenance.get("git_sha") != bin_git_sha:
        return {
            "stage": stage,
            "reason": "%s-git-sha-mismatch" % stage,
            "exit_code": stage_exit[stage],
            "bin_exit_code": 0,
            "artifact": str(artifact),
            "artifact_error": "report git_sha %r does not match finalizer binary git_sha %s"
            % (provenance.get("git_sha"), bin_git_sha),
        }
    if provenance.get("journal_bytes") != size:
        return {
            "stage": stage,
            "reason": "%s-journal-size-mismatch" % stage,
            "exit_code": stage_exit[stage],
            "bin_exit_code": 0,
            "artifact": str(artifact),
            "artifact_error": "report journal_bytes %r does not match completed journal size %d"
            % (provenance.get("journal_bytes"), size),
        }
    return None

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

stage_artifact_names = (
    "final-coverage-pre-denominator.json",
    "final-coverage-pre-denominator.time",
    "final-coverage.json",
    "final-coverage.time",
    "final-replay.json",
    "final-replay.time",
    "final-portfolio.json",
    "final-portfolio.time",
)
stage_artifacts = {
    name: {
        "path": str(out / name),
        "sha256": sha256_file(out / name),
    }
    for name in stage_artifact_names
}

coverage, coverage_failure = load_stage_report(
    "coverage", coverage_status, "final-coverage.json", "final-coverage.time"
)
coverage_pre, coverage_pre_failure = load_stage_report(
    "coverage-pre-denominator",
    coverage_pre_status,
    "final-coverage-pre-denominator.json",
    "final-coverage-pre-denominator.time",
)
replay, replay_failure = load_stage_report(
    "replay", replay_status, "final-replay.json", "final-replay.time"
)
portfolio, portfolio_failure = load_stage_report(
    "portfolio", portfolio_status, "final-portfolio.json", "final-portfolio.time"
)
failures = [
    failure
    for failure in (
        coverage_pre_failure,
        coverage_failure,
        replay_failure,
        portfolio_failure,
    )
    if failure is not None
]

for stage, report, artifact_name in (
    ("coverage-pre-denominator", coverage_pre, "final-coverage-pre-denominator.json"),
    ("coverage", coverage, "final-coverage.json"),
    ("replay", replay, "final-replay.json"),
    ("portfolio", portfolio, "final-portfolio.json"),
):
    failure = provenance_failure(stage, report, artifact_name)
    if failure is not None:
        failures.append(failure)

if allow_unverified:
    failures.append({
        "stage": "finalization",
        "reason": "unverified-journal",
        "exit_code": unverified_exit,
        "bin_exit_code": 0,
        "artifact": str(out / "final-coverage.json"),
        "artifact_error": "PM_ALLOW_UNVERIFIED is diagnostic-only; a final MM-readiness report requires a terminal SessionEnd",
    })

if resolution_status != 0:
    failures.append({
        "stage": "resolution-sweep",
        "reason": "resolution-sweep-failed",
        "exit_code": stage_exit["resolution-sweep"],
        "bin_exit_code": resolution_status,
        "artifact": resolutions or "",
    })

if not denominator_attempted:
    failures.append({
        "stage": "denominator-sweep",
        "reason": "denominator-prerequisite-missing",
        "exit_code": stage_exit["denominator-sweep"],
        "bin_exit_code": 0,
        "artifact": str(attested_denominators),
        "artifact_error": "a complete post-run resolution sweep and pre-denominator coverage scan are required",
    })
elif denominator_status != 0:
    failures.append({
        "stage": "denominator-sweep",
        "reason": "denominator-sweep-failed",
        "exit_code": stage_exit["denominator-sweep"],
        "bin_exit_code": denominator_status,
        "artifact": str(attested_denominators),
    })
else:
    for artifact in (denominator_export, attested_denominators):
        try:
            artifact_size = artifact.stat().st_size
        except OSError as exc:
            failures.append({
                "stage": "denominator-sweep",
                "reason": "denominator-output-missing",
                "exit_code": stage_exit["denominator-sweep"],
                "bin_exit_code": 0,
                "artifact": str(artifact),
                "artifact_error": str(exc),
            })
        else:
            if artifact_size == 0:
                failures.append({
                    "stage": "denominator-sweep",
                    "reason": "denominator-output-empty",
                    "exit_code": stage_exit["denominator-sweep"],
                    "bin_exit_code": 0,
                    "artifact": str(artifact),
                    "artifact_error": "denominator artifact is empty",
                })
    if (
        denominator_status == 0
        and denominator_export.is_file()
        and attested_denominators.is_file()
        and resolutions
        and Path(resolutions).is_file()
    ):
        try:
            attested_doc = json.loads(attested_denominators.read_text())
            export_doc = json.loads(denominator_export.read_text())
            postrun_doc = json.loads(Path(resolutions).read_text())
        except Exception as exc:
            failures.append({
                "stage": "denominator-sweep",
                "reason": "denominator-artifact-unparseable",
                "exit_code": stage_exit["denominator-sweep"],
                "bin_exit_code": 0,
                "artifact": str(attested_denominators),
                "artifact_error": str(exc),
            })
        else:
            expected_export_sha = attested_doc.get("trade_export_sha256")
            actual_export_sha = sha256_file(denominator_export)
            if expected_export_sha != actual_export_sha:
                failures.append({
                    "stage": "denominator-sweep",
                    "reason": "denominator-export-binding-mismatch",
                    "exit_code": stage_exit["denominator-sweep"],
                    "bin_exit_code": 0,
                    "artifact": str(denominator_export),
                    "artifact_error": "attested trade_export_sha256 %r does not match current export %r" % (expected_export_sha, actual_export_sha),
                })
            expected_postrun_sha = attested_doc.get("postrun_evidence_sha256")
            actual_postrun_sha = sha256_file(Path(resolutions))
            if expected_postrun_sha != actual_postrun_sha:
                failures.append({
                    "stage": "denominator-sweep",
                    "reason": "denominator-postrun-binding-mismatch",
                    "exit_code": stage_exit["denominator-sweep"],
                    "bin_exit_code": 0,
                    "artifact": str(resolutions),
                    "artifact_error": "attested postrun_evidence_sha256 %r does not match current post-run evidence %r" % (expected_postrun_sha, actual_postrun_sha),
                })
            if export_doc.get("sweep_complete") is not True or export_doc.get("incomplete_conditions") != 0:
                failures.append({
                    "stage": "denominator-sweep",
                    "reason": "denominator-export-incomplete",
                    "exit_code": stage_exit["denominator-sweep"],
                    "bin_exit_code": 0,
                    "artifact": str(denominator_export),
                    "artifact_error": "trade export must be complete with zero incomplete conditions",
                })
            if export_doc.get("unique_trades") != attested_doc.get("expected_public_trades"):
                failures.append({
                    "stage": "denominator-sweep",
                    "reason": "denominator-count-mismatch",
                    "exit_code": stage_exit["denominator-sweep"],
                    "bin_exit_code": 0,
                    "artifact": str(attested_denominators),
                    "artifact_error": "attested expected_public_trades %r does not match export unique_trades %r" % (attested_doc.get("expected_public_trades"), export_doc.get("unique_trades")),
                })
            window = export_doc.get("window") if isinstance(export_doc.get("window"), dict) else {}
            started_at_ms = window.get("started_at_ms")
            ended_at_ms = window.get("ended_at_ms")
            closed_within = 0
            conditions = postrun_doc.get("conditions")
            if isinstance(conditions, list) and isinstance(started_at_ms, int) and isinstance(ended_at_ms, int):
                for condition in conditions:
                    if (
                        isinstance(condition, dict)
                        and condition.get("closed") is True
                        and isinstance(condition.get("closed_time_ms"), int)
                        and started_at_ms <= condition["closed_time_ms"] <= ended_at_ms
                    ):
                        closed_within += 1
            if closed_within != attested_doc.get("lifecycle_closes"):
                failures.append({
                    "stage": "denominator-sweep",
                    "reason": "denominator-lifecycle-count-mismatch",
                    "exit_code": stage_exit["denominator-sweep"],
                    "bin_exit_code": 0,
                    "artifact": str(attested_denominators),
                    "artifact_error": "attested lifecycle_closes %r does not match post-run closes within the window %d" % (attested_doc.get("lifecycle_closes"), closed_within),
                })

manifest_path = journal_path.parent / "manifest.json"
manifest = None
manifest_error = None
try:
    manifest = json.loads(manifest_path.read_text())
except OSError as exc:
    manifest_error = "collector manifest is missing or unreadable: %s" % exc
except Exception as exc:
    manifest_error = "collector manifest is not valid JSON: %s" % exc

if manifest_error is not None:
    if not allow_unverified:
        failures.append({
            "stage": "collector-manifest",
            "reason": "manifest-missing",
            "exit_code": stage_exit["collector-manifest"],
            "bin_exit_code": 0,
            "artifact": str(manifest_path),
            "artifact_error": manifest_error,
        })
elif not isinstance(manifest, dict):
    failures.append({
        "stage": "collector-manifest",
        "reason": "manifest-shape-invalid",
        "exit_code": stage_exit["collector-manifest"],
        "bin_exit_code": 0,
        "artifact": str(manifest_path),
        "artifact_error": "manifest top-level value is not an object",
    })
else:
    expected_manifest = {
        "session_id": session,
        "status": "stopped",
        "stop_reason": "duration_complete",
        "append_errors": 0,
        "parse_errors": 0,
    }
    for key, expected in expected_manifest.items():
        actual = manifest.get(key)
        if actual != expected:
            failures.append({
                "stage": "collector-manifest",
                "reason": "manifest-%s-mismatch" % key.replace("_", "-"),
                "exit_code": stage_exit["collector-manifest"],
                "bin_exit_code": 0,
                "artifact": str(manifest_path),
                "artifact_error": "expected %s=%r, got %r" % (key, expected, actual),
            })
    manifest_profile_sha = manifest.get("profile_sha256")
    if manifest_profile_sha != profile_sha:
        failures.append({
            "stage": "collector-manifest",
            "reason": "manifest-profile-sha256-mismatch",
            "exit_code": stage_exit["collector-manifest"],
            "bin_exit_code": 0,
            "artifact": str(manifest_path),
            "artifact_error": "expected profile_sha256=%s, got %r" % (profile_sha, manifest_profile_sha),
        })
    manifest_binary = manifest.get("collector_binary")
    if not isinstance(manifest_binary, dict):
        failures.append({
            "stage": "collector-manifest",
            "reason": "manifest-binary-provenance-missing",
            "exit_code": stage_exit["collector-manifest"],
            "bin_exit_code": 0,
            "artifact": str(manifest_path),
            "artifact_error": "collector manifest does not identify the collector binary",
        })
    else:
        if manifest_binary.get("binary_sha256") != binary_sha:
            failures.append({
                "stage": "collector-manifest",
                "reason": "manifest-binary-sha256-mismatch",
                "exit_code": stage_exit["collector-manifest"],
                "bin_exit_code": 0,
                "artifact": str(manifest_path),
                "artifact_error": "manifest collector binary_sha256 %r does not match %s"
                % (manifest_binary.get("binary_sha256"), binary_sha),
            })
        if manifest_binary.get("git_sha") != bin_git_sha:
            failures.append({
                "stage": "collector-manifest",
                "reason": "manifest-git-sha-mismatch",
                "exit_code": stage_exit["collector-manifest"],
                "bin_exit_code": 0,
                "artifact": str(manifest_path),
                "artifact_error": "manifest collector git_sha %r does not match %s"
                % (manifest_binary.get("git_sha"), bin_git_sha),
            })

def session_failure(stage, result, artifact_name):
    if not isinstance(result, dict) or result.get("status") == "failed":
        return None
    actual = result.get("session_id")
    if actual == session:
        return None
    return {
        "stage": stage,
        "reason": "session-mismatch",
        "exit_code": stage_exit[stage],
        "bin_exit_code": 0,
        "artifact": str(out / artifact_name),
        "artifact_error": "expected session %r, got %r" % (session, actual),
    }

for stage, result, artifact_name in (
    ("coverage-pre-denominator", coverage_pre, "final-coverage-pre-denominator.json"),
    ("coverage", coverage, "final-coverage.json"),
    ("replay", replay, "final-replay.json"),
    ("portfolio", portfolio, "final-portfolio.json"),
):
    mismatch = session_failure(stage, result, artifact_name)
    if mismatch is not None:
        failures.append(mismatch)

policy_doc = coverage.get("policy") if isinstance(coverage, dict) else None
expected_policy = policy_doc.get("continuity_policy") if isinstance(policy_doc, dict) else None
if expected_policy not in ("exchange_sequence_required", "public_hash_bbo_resync_v1"):
    failures.append({
        "stage": "coverage",
        "reason": "coverage-policy-missing",
        "exit_code": stage_exit["coverage"],
        "bin_exit_code": 0,
        "artifact": str(out / "final-coverage.json"),
        "artifact_error": "coverage report does not expose the readiness policy continuity_policy",
    })

def replay_evidence_failure(result, artifact_name, token, expected_policy):
    if not isinstance(result, dict):
        return {
            "stage": "replay",
            "reason": "replay-evidence-incomplete",
            "exit_code": stage_exit["replay"],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "replay report is not an object",
        }
    if result.get("pit_safe") is not True:
        return {
            "stage": "replay",
            "reason": "replay-evidence-incomplete",
            "exit_code": stage_exit["replay"],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "receive-clock replay must be PIT-safe",
        }
    if result.get("journal_verified") is not True:
        return {
            "stage": "replay",
            "reason": "replay-evidence-incomplete",
            "exit_code": stage_exit["replay"],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "replay journal must be verified with a terminal SessionEnd",
        }
    replay_profile = result.get("profile")
    if not isinstance(replay_profile, dict) or replay_profile.get("sha256") != profile_sha:
        return {
            "stage": "replay",
            "reason": "replay-profile-sha256-mismatch",
            "exit_code": stage_exit["replay"],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "replay report is not bound to profile sha256 %s" % profile_sha,
        }
    if result.get("continuity_policy") != expected_policy:
        return {
            "stage": "replay",
            "reason": "replay-continuity-policy-mismatch",
            "exit_code": stage_exit["replay"],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "replay continuity_policy %r does not match coverage policy %r"
            % (result.get("continuity_policy"), expected_policy),
        }
    expected_hash = expected_policy == "public_hash_bbo_resync_v1"
    if result.get("hash_verification_required") is not expected_hash:
        return {
            "stage": "replay",
            "reason": "replay-hash-policy-mismatch",
            "exit_code": stage_exit["replay"],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "replay hash_verification_required does not match continuity policy",
        }
    summary = result.get("summary")
    try:
        records = int(summary["records"]) if isinstance(summary, dict) else 0
    except (KeyError, TypeError, ValueError):
        records = 0
    if records <= 0:
        return {
            "stage": "replay",
            "reason": "replay-evidence-incomplete",
            "exit_code": stage_exit["replay"],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "replay report processed no records",
        }
    if expected_hash:
        for key in (
            "hash_unverified_snapshots",
            "hash_unverified_deltas",
            "hash_mismatches",
            "hash_context_pending_tokens",
        ):
            try:
                value = int(summary.get(key, -1))
            except (TypeError, ValueError):
                value = -1
            if value != 0:
                return {
                    "stage": "replay",
                    "reason": "replay-hash-continuity-mismatch",
                    "exit_code": stage_exit["replay"],
                    "bin_exit_code": 0,
                    "artifact": str(out / artifact_name),
                    "artifact_error": "replay summary %s=%r must be zero under public hash policy" % (key, summary.get(key)),
                }
    snapshots = result.get("snapshots")
    snapshot = snapshots.get(token) if isinstance(snapshots, dict) else None
    if not isinstance(snapshot, dict) or (
        snapshot.get("ready") is not True
        or snapshot.get("execution_ready") is not True
        or snapshot.get("repair_required") is not False
    ):
        return {
            "stage": "replay",
            "reason": "replay-evidence-incomplete",
            "exit_code": stage_exit["replay"],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "replay target has no execution-ready snapshot",
        }
    return None

replay_evidence = replay_evidence_failure(replay, "final-replay.json", replay_token, expected_policy)
if replay_evidence is not None:
    failures.append(replay_evidence)

if isinstance(portfolio, dict):
    if portfolio.get("continuity_policy") != expected_policy:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-continuity-policy-mismatch",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "portfolio continuity_policy %r does not match coverage policy %r"
            % (portfolio.get("continuity_policy"), expected_policy),
        })
    expected_hash = expected_policy == "public_hash_bbo_resync_v1"
    if portfolio.get("hash_verification_required") is not expected_hash:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-hash-policy-mismatch",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "portfolio hash_verification_required does not match continuity policy",
        })

def sequence_continuity_failure(stage, result, artifact_name):
    continuity = result.get("sequence_continuity") if isinstance(result, dict) else None
    readiness = result.get("readiness") if isinstance(result, dict) else None
    basis = readiness.get("continuity_basis") if isinstance(readiness, dict) else None
    if not isinstance(continuity, dict) or basis not in ("exchange_sequence", "public_hash_bbo_resync_v1"):
        return {
            "stage": stage,
            "reason": "coverage-sequence-continuity-missing",
            "exit_code": stage_exit[stage],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "coverage report has no recognized continuity_basis/sequence_continuity evidence",
        }
    try:
        snapshots = int(continuity["applied_snapshots"])
        deltas = int(continuity["applied_deltas"])
        gaps = int(continuity["sequence_gaps"])
        if basis == "exchange_sequence":
            sequenced_snapshots = int(continuity["sequenced_snapshots"])
            sequenced_deltas = int(continuity["sequenced_deltas"])
        else:
            hash_snapshots = int(continuity["hash_verified_snapshots"])
            unverified_snapshots = int(continuity["hash_unverified_snapshots"])
            hash_deltas = int(continuity["hash_verified_deltas"])
            unverified_deltas = int(continuity["hash_unverified_deltas"])
            hash_mismatches = int(continuity["hash_mismatches"])
            bbo_deltas = int(continuity["bbo_verified_deltas"])
            rest_repairs = int(result.get("rest_repair_events", 0))
            rest_failures = int(result.get("rest_repair_failed_events", 0))
            rest_returned = int(result.get("rest_repair_returned_token_events", 0))
            rest_applied = int(result.get("rest_repair_applied_token_events", 0))
            rest_periodic = int(result["rest_repair_periodic_applied_token_events"])
            rest_unbacked = int(result["rest_repair_unbacked_applied_token_events"])
            context_pending = int(result["hash_context_pending_tokens"])
    except (KeyError, TypeError, ValueError):
        return {
            "stage": stage,
            "reason": "coverage-sequence-continuity-invalid",
            "exit_code": stage_exit[stage],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "continuity fields are missing or non-integer",
        }
    if snapshots <= 0 or deltas <= 0:
        return {
            "stage": stage,
            "reason": "coverage-sequence-continuity-unproven",
            "exit_code": stage_exit[stage],
            "bin_exit_code": 0,
            "artifact": str(out / artifact_name),
            "artifact_error": "continuity evidence has no applied snapshot/delta samples",
        }
    if basis == "exchange_sequence":
        if sequenced_snapshots != snapshots or sequenced_deltas != deltas or gaps != 0:
            return {
                "stage": stage,
                "reason": "coverage-sequence-continuity-unproven",
                "exit_code": stage_exit[stage],
                "bin_exit_code": 0,
                "artifact": str(out / artifact_name),
                "artifact_error": "exchange_sequence basis must prove every applied snapshot/delta sequenced with zero gaps",
            }
    else:
        if (
            hash_snapshots != snapshots
            or unverified_snapshots != 0
            or hash_deltas != deltas
            or unverified_deltas != 0
            or bbo_deltas != deltas
            or hash_mismatches != 0
            or gaps != 0
        ):
            return {
                "stage": stage,
                "reason": "coverage-hash-bbo-continuity-unproven",
                "exit_code": stage_exit[stage],
                "bin_exit_code": 0,
                "artifact": str(out / artifact_name),
                "artifact_error": "public_hash_bbo_resync_v1 basis requires every applied snapshot/delta to have a verified reconstructed hash, verified BBO, zero hash mismatches, and zero continuity gaps",
            }
        if rest_repairs <= 0 or rest_failures != 0:
            return {
                "stage": stage,
                "reason": "coverage-rest-resync-unproven",
                "exit_code": stage_exit[stage],
                "bin_exit_code": 0,
                "artifact": str(out / artifact_name),
                "artifact_error": "public_hash_bbo_resync_v1 basis requires successful REST repair history with zero failures",
            }
        if rest_returned <= 0 or rest_applied <= 0:
            return {
                "stage": stage,
                "reason": "coverage-rest-resync-empty",
                "exit_code": stage_exit[stage],
                "bin_exit_code": 0,
                "artifact": str(out / artifact_name),
                "artifact_error": "public_hash_bbo_resync_v1 basis requires a successful REST repair that returned and applied at least one full-depth book",
            }
        if rest_periodic <= 0:
            return {
                "stage": stage,
                "reason": "coverage-rest-resync-periodic-missing",
                "exit_code": stage_exit[stage],
                "bin_exit_code": 0,
                "artifact": str(out / artifact_name),
                "artifact_error": "public_hash_bbo_resync_v1 basis requires an applied non-initial REST repair; an initial anchor alone is not ongoing reconciliation",
            }
        if rest_unbacked != 0:
            return {
                "stage": stage,
                "reason": "coverage-rest-resync-unbacked",
                "exit_code": stage_exit[stage],
                "bin_exit_code": 0,
                "artifact": str(out / artifact_name),
                "artifact_error": "a REST repair claimed applied token IDs without matching full-depth snapshot records",
            }
        if context_pending != 0:
            return {
                "stage": stage,
                "reason": "coverage-tick-continuity-unproven",
                "exit_code": stage_exit[stage],
                "bin_exit_code": 0,
                "artifact": str(out / artifact_name),
                "artifact_error": "public_hash_bbo_resync_v1 basis requires every tick-size/minimum-size/neg-risk change to be followed by a verified snapshot/delta",
            }
    return None

def capacity_arithmetic_failure(capacity):
    try:
        registered = int(capacity["registered_tokens"])
        membership = int(capacity["membership_tokens"])
        subscribed = int(capacity["subscribed_tokens"])
        peak = int(capacity["peak_subscribed_tokens"])
        max_shards = int(capacity["max_websocket_shards"])
        shard_size = int(capacity["shard_size"])
        capacity_tokens = int(capacity["capacity_tokens"])
        effective = int(capacity["effective_max_tokens_per_shard"])
    except (KeyError, TypeError, ValueError):
        return "shard_capacity arithmetic fields are missing or non-integer"
    if max_shards <= 0 or shard_size <= 0:
        return "shard_capacity max_websocket_shards and shard_size must be positive"
    if membership != registered or membership < subscribed or peak < subscribed or membership < peak:
        return "shard_capacity populations are inconsistent (registered/membership/subscribed/peak)"
    if capacity_tokens != max_shards * shard_size:
        return "shard_capacity.capacity_tokens does not equal max_websocket_shards * shard_size"
    if peak > capacity_tokens:
        return "shard_capacity peak exceeds the measured token budget"
    expected_effective = max(shard_size, (peak + max_shards - 1) // max_shards)
    if effective != expected_effective:
        return "shard_capacity.effective_max_tokens_per_shard is inconsistent with the peak population"
    return None

if coverage_pre_failure is None:
    if coverage_pre.get("schema") != "polyweather.coverage_report.v1":
        failures.append({
            "stage": "coverage-pre-denominator",
            "reason": "coverage-pre-schema-mismatch",
            "exit_code": stage_exit["coverage-pre-denominator"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage-pre-denominator.json"),
            "artifact_error": "expected schema polyweather.coverage_report.v1, got %r" % coverage_pre.get("schema"),
        })
    pre_profile = coverage_pre.get("profile")
    if not isinstance(pre_profile, dict) or pre_profile.get("sha256") != profile_sha:
        failures.append({
            "stage": "coverage-pre-denominator",
            "reason": "coverage-pre-profile-sha256-mismatch",
            "exit_code": stage_exit["coverage-pre-denominator"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage-pre-denominator.json"),
            "artifact_error": "pre-denominator coverage was not evaluated against profile sha256 %s" % profile_sha,
        })
    pre_continuity_failure = sequence_continuity_failure(
        "coverage-pre-denominator",
        coverage_pre,
        "final-coverage-pre-denominator.json",
    )
    if pre_continuity_failure is not None:
        failures.append(pre_continuity_failure)

if coverage_failure is None:
    if coverage.get("schema") != "polyweather.coverage_report.v1":
        failures.append({
            "stage": "coverage",
            "reason": "coverage-schema-mismatch",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "expected schema polyweather.coverage_report.v1, got %r" % coverage.get("schema"),
        })
    coverage_profile = coverage.get("profile")
    if not isinstance(coverage_profile, dict) or coverage_profile.get("sha256") != profile_sha:
        failures.append({
            "stage": "coverage",
            "reason": "coverage-profile-sha256-mismatch",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "final coverage was not evaluated against profile sha256 %s" % profile_sha,
        })
    if coverage.get("shard_capacity_ok") is not True:
        failures.append({
            "stage": "coverage",
            "reason": "coverage-capacity-evidence-missing",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "final coverage must carry collector shard-capacity evidence with evidence_complete=true and readiness_ok",
        })
    capacity = coverage.get("shard_capacity")
    if not isinstance(capacity, dict):
        failures.append({
            "stage": "coverage",
            "reason": "coverage-capacity-object-missing",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "final coverage has no shard_capacity object",
        })
    elif capacity.get("evidence_complete") is not True:
        failures.append({
            "stage": "coverage",
            "reason": "coverage-capacity-evidence-incomplete",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "shard_capacity.evidence_complete must be true",
        })
    elif capacity.get("retirement_failed") is not False:
        failures.append({
            "stage": "coverage",
            "reason": "coverage-retirement-failed",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "shard_capacity.retirement_failed must be explicitly false",
        })
    elif capacity.get("infeasible") is not False:
        failures.append({
            "stage": "coverage",
            "reason": "coverage-capacity-infeasible",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "shard_capacity.infeasible must be explicitly false",
        })
    elif capacity.get("activity_infeasible") is not False:
        failures.append({
            "stage": "coverage",
            "reason": "coverage-activity-infeasible",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "shard_capacity.activity_infeasible must be explicitly false",
        })
    else:
        arithmetic_error = capacity_arithmetic_failure(capacity)
        if arithmetic_error is not None:
            failures.append({
                "stage": "coverage",
                "reason": "coverage-capacity-arithmetic-invalid",
                "exit_code": stage_exit["coverage"],
                "bin_exit_code": 0,
                "artifact": str(out / "final-coverage.json"),
                "artifact_error": arithmetic_error,
            })
    continuity_failure = sequence_continuity_failure(
        "coverage", coverage, "final-coverage.json"
    )
    if continuity_failure is not None:
        failures.append(continuity_failure)
    if not isinstance(coverage.get("readiness"), dict):
        failures.append({
            "stage": "coverage",
            "reason": "coverage-readiness-missing",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "coverage report has no readiness object",
        })
    else:
        readiness = coverage["readiness"]
        if readiness.get("status") != "MM_BACKTEST_READY" or readiness.get("mm_pass") is not True:
            failures.append({
                "stage": "coverage",
                "reason": "readiness-not-mm-backtest-ready",
                "exit_code": stage_exit["coverage"],
                "bin_exit_code": 0,
                "artifact": str(out / "final-coverage.json"),
                "artifact_error": "final coverage readiness=%r, mm_pass=%r; a full-window finalization requires MM_BACKTEST_READY with mm_pass=true" % (
                    readiness.get("status"), readiness.get("mm_pass")
                ),
            })
    if not allow_unverified and coverage.get("journal_verified") is not True:
        failures.append({
            "stage": "coverage",
            "reason": "journal-not-verified",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "completed-window coverage must have journal_verified=true unless PM_ALLOW_UNVERIFIED=1",
        })

if portfolio_failure is None:
    if portfolio.get("execution_complete") is not True:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-execution-incomplete",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "portfolio report execution_complete must be true",
        })
    if portfolio.get("portfolio_complete") is not True:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-not-complete",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "portfolio_complete must be true; order completion alone does not prove that inventory was cleared by exact settlement",
        })
    settled_positions = portfolio.get("settled_positions")
    if type(settled_positions) is not int or settled_positions < 2:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-settlement-positions-missing",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "at least two non-zero outcome-leg positions must be cleared by exact settlement, got %r" % (settled_positions,),
        })
    settlement_events = portfolio.get("settlement_events")
    if not isinstance(settlement_events, list) or not settlement_events:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-settlement-events-missing",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "portfolio report must contain at least one exact public settlement event",
        })
    elif any(
        not isinstance(event, dict)
        or event.get("source") != "gamma_closedTime_uma_resolved"
        or not isinstance(event.get("winning_token_id"), str)
        or not event.get("winning_token_id")
        for event in settlement_events
    ):
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-settlement-source-invalid",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "every portfolio settlement event must carry the exact public Gamma source and winning outcome token",
        })
    open_orders = portfolio.get("open_orders")
    if not isinstance(open_orders, list):
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-open-orders-missing",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "portfolio report must carry an explicit open_orders list",
        })
    elif open_orders:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-open-orders",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "portfolio report still has open orders: %r" % (open_orders,),
        })
    inventory = portfolio.get("inventory")
    if not isinstance(inventory, dict):
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-inventory-missing",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "portfolio report has no inventory object",
        })
    else:
        def inventory_value_is_zero(value):
            try:
                return PyDecimal(str(value)) == 0
            except (InvalidOperation, ValueError):
                return False
        if any(not inventory_value_is_zero(value) for value in inventory.values()):
            failures.append({
                "stage": "portfolio",
                "reason": "portfolio-inventory-not-flat",
                "exit_code": stage_exit["portfolio"],
                "bin_exit_code": 0,
                "artifact": str(out / "final-portfolio.json"),
                "artifact_error": "portfolio inventory must be flat after exact settlement",
            })
    if portfolio.get("unresolved_positions") != 0:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-unresolved-inventory",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "portfolio report unresolved_positions=%r; a completed hedge or settlement is required" % (portfolio.get("unresolved_positions"),),
        })
    fills = portfolio.get("fills")
    if not isinstance(fills, list) or not fills:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-no-fills",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "portfolio report must contain at least one simulated fill",
        })
    elif any(fill.get("own_fill_exact") is not False for fill in fills if isinstance(fill, dict)):
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-own-fill-claim",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "public-L2 portfolio fills must never claim own_fill_exact=true",
        })
    else:
        fill_tokens = {
            fill.get("token_id")
            for fill in fills
            if isinstance(fill, dict) and fill.get("token_id")
        }
        if len(fill_tokens) < 2:
            failures.append({
                "stage": "portfolio",
                "reason": "portfolio-not-multi-leg",
                "exit_code": stage_exit["portfolio"],
                "bin_exit_code": 0,
                "artifact": str(out / "final-portfolio.json"),
                "artifact_error": "portfolio evidence must fill at least two distinct outcome legs, got %r" % sorted(fill_tokens),
            })

    action_problems = []
    if portfolio.get("queue_model") != "public_l2_touch_conservative_v1":
        action_problems.append(
            "queue_model must be public_l2_touch_conservative_v1, got %r"
            % (portfolio.get("queue_model"),)
        )
    for field, minimum in (
        ("submitted_orders", 2),
        ("partial_fill_orders", 1),
        ("cancelled_orders", 1),
        ("replaced_orders", 1),
        ("fee_schedule_orders", 1),
    ):
        value = portfolio.get(field)
        if type(value) is not int or value < minimum:
            action_problems.append("%s must be an integer >= %d, got %r" % (field, minimum, value))
    latencies = portfolio.get("order_latencies_ms")
    if not isinstance(latencies, list) or any(type(value) is not int or value < 0 for value in latencies):
        action_problems.append("order_latencies_ms must be a list of non-negative integers")
    elif portfolio_latency_ms <= 0:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-latency-not-exercised",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "PM_PORTFOLIO_LATENCY_MS must be greater than zero for MM evidence",
        })
    elif portfolio_latency_ms not in latencies:
        action_problems.append(
            "order_latencies_ms %r does not include the configured PM_PORTFOLIO_LATENCY_MS=%d"
            % (latencies, portfolio_latency_ms)
        )
    try:
        fees = PyDecimal(str(portfolio.get("fees")))
    except (InvalidOperation, ValueError):
        action_problems.append("fees must be a decimal value")
    else:
        if fees < 0:
            action_problems.append("fees must be non-negative")
    if action_problems:
        failures.append({
            "stage": "portfolio",
            "reason": "portfolio-action-evidence-missing",
            "exit_code": stage_exit["portfolio"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-portfolio.json"),
            "artifact_error": "; ".join(action_problems),
        })

if journal_mutated:
    failures.append({
        "stage": "journal-binding",
        "reason": "journal-mutated-during-finalization",
        "exit_code": EXIT_PREFLIGHT_CODE,
        "bin_exit_code": 0,
        "artifact": str(journal_path),
        "artifact_error": "journal size or SHA-256 changed between the pre-scan commitment and the final report",
    })

if profile_mutated:
    failures.append({
        "stage": "profile-binding",
        "reason": "profile-mutated-during-finalization",
        "exit_code": EXIT_PREFLIGHT_CODE,
        "bin_exit_code": 0,
        "artifact": str(profile_path),
        "artifact_error": "profile SHA-256 changed between the pre-scan commitment and the final report",
    })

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
    "journal": {
        "path": str(journal_path),
        "bytes": size,
        "sha256": sha,
        "post_scan_bytes": post_scan_size,
        "post_scan_sha256": post_scan_sha,
        "stable_during_scan": not journal_mutated,
    },
    "scanner_binary": {"path": str(bin_path), "sha256": binary_sha, "git_sha": bin_git_sha},
    "collector_profile": {
        "path": str(profile_path),
        "sha256": profile_sha,
        "post_scan_sha256": post_profile_sha,
        "stable_during_scan": not profile_mutated,
    },
    "stage_artifacts": stage_artifacts,
    "coverage": coverage,
    "postrun_resolution_evidence": {
        "path": resolutions,
        "included": resolutions is not None,
        "sha256": sha256_file(Path(resolutions)) if resolutions else None,
        "backdated_into_event_time_replay": False,
    },
    "independent_denominators": {
        "trade_export": str(denominator_export),
        "attested": str(attested_denominators),
        "sweep_attempted": denominator_attempted,
        "trade_export_sha256": sha256_file(denominator_export),
        "attested_sha256": sha256_file(attested_denominators),
    },
    "collector_manifest": {
        "path": str(manifest_path),
        "sha256": sha256_file(manifest_path),
        "profile_sha256": manifest.get("profile_sha256") if isinstance(manifest, dict) else None,
        "status": manifest.get("status") if isinstance(manifest, dict) else None,
        "append_errors": manifest.get("append_errors") if isinstance(manifest, dict) else None,
        "parse_errors": manifest.get("parse_errors") if isinstance(manifest, dict) else None,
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
