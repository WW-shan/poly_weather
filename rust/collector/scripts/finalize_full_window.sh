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
EXIT_DENOMINATOR=15
EXIT_POSTRUN=16
EXIT_MANIFEST=17
EXIT_UNVERIFIED=18

[[ -f "$JOURNAL" ]] || { echo "journal not found: $JOURNAL" >&2; exit 2; }
[[ -n "$ORDER_A" && -n "$ORDER_B" && "$ORDER_A" == *:*:*:* && "$ORDER_B" == *:*:*:* ]] || {
  echo "two <token>:<buy|sell>:<price>:<size> orders required" >&2; exit 2;
}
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
BIN_SHA=$(shasum -a 256 "$BIN" | awk '{print $1}')
echo "collector binary=$BIN sha256=$BIN_SHA" >> "$OUT_DIR/finalize.log"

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
REPLAY_ARGS=(replay --events "$JOURNAL" --token "$REPLAY_TOKEN" --clock receive "${UNVERIFIED_FLAG[@]}")
PORTFOLIO_ARGS=(simulate-portfolio --events "$JOURNAL" \
  --order "$ORDER_A" --order "$ORDER_B" \
  --participation 1 --latency-ms 0 "${UNVERIFIED_FLAG[@]}")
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

REPORT_STATUS=0
python3 - "$OUT_DIR" "$SIZE" "$SHA" "$SESSION" "$RESOLUTIONS" \
  "$COVERAGE_STATUS" "$REPLAY_STATUS" "$PORTFOLIO_STATUS" \
  "$EXIT_COVERAGE" "$EXIT_REPLAY" "$EXIT_PORTFOLIO" "$BIN" "$ALLOW_UNVERIFIED" \
  "$COVERAGE_PRE_STATUS" "$DENOMINATOR_ATTEMPTED" "$DENOMINATOR_STATUS" \
  "$RESOLUTION_STATUS" "$DENOMINATOR_EXPORT" "$ATTESTED_DENOMINATORS" \
  "$EXIT_DENOMINATOR" "$EXIT_POSTRUN" "$EXIT_MANIFEST" "$JOURNAL" "$EXIT_UNVERIFIED" \
  "$BIN_SHA" "$POST_SIZE" "$POST_SHA" "$JOURNAL_MUTATED" <<'PY' || REPORT_STATUS=$?
import json
import hashlib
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
    if not isinstance(coverage.get("readiness"), dict):
        failures.append({
            "stage": "coverage",
            "reason": "coverage-readiness-missing",
            "exit_code": stage_exit["coverage"],
            "bin_exit_code": 0,
            "artifact": str(out / "final-coverage.json"),
            "artifact_error": "coverage report has no readiness object",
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

if journal_mutated:
    failures.append({
        "stage": "journal-binding",
        "reason": "journal-mutated-during-finalization",
        "exit_code": EXIT_PREFLIGHT,
        "bin_exit_code": 0,
        "artifact": str(journal_path),
        "artifact_error": "journal size or SHA-256 changed between the pre-scan commitment and the final report",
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
    "scanner_binary": {"path": str(bin_path), "sha256": binary_sha},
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
