#!/bin/zsh
# Run a public Gamma post-run resolution sweep and coverage scan against a
# completed journal. The output is deliberately separate from the event-time
# journal and from any finalizer's primary coverage report.
#
# Usage: coverage_with_postrun.sh <journal> <session-id> <out-dir> [profile]
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
BIN=${POLYWEATHER_COLLECTOR_BIN:?set POLYWEATHER_COLLECTOR_BIN to the immutable prebuilt collector binary}
case "$BIN" in
  */target/*)
    echo "refusing a mutable target/ binary; copy the reviewed release to an immutable path first: $BIN" >&2
    exit 2
    ;;
esac
JOURNAL=${1:?journal path}
SESSION=${2:?session id}
OUT_DIR=${3:?output directory}
PROFILE=${4:-$ROOT/rust/profiles/weather.toml}
PROXY=${PM_PROXY:-}

[[ -f "$JOURNAL" ]] || { echo "journal not found: $JOURNAL" >&2; exit 2; }
[[ -x "$BIN" ]] || { echo "collector binary not found: $BIN" >&2; exit 2; }
[[ -f "$PROFILE" ]] || { echo "profile not found: $PROFILE" >&2; exit 2; }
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
print(doc.get("git_sha", "unknown"))' "$BUILD_INFO" "$BIN_SHA") || {
  echo "collector build-info failed provenance verification: $BIN" >&2
  exit 2
}
if [[ "$BIN_GIT_SHA" == "unknown" ]]; then
  echo "collector binary has no clean git provenance (git_sha=unknown): $BIN" >&2
  exit 2
fi
mkdir -p "$OUT_DIR"

RESOLUTIONS="$OUT_DIR/postrun-resolutions.json"
SWEEP_ARGS=(resolution-sweep --events "$JOURNAL" --out "$RESOLUTIONS")
if [[ "${PM_ALLOW_UNVERIFIED:-0}" == "1" ]]; then
  SWEEP_ARGS+=(--allow-unverified-journal)
fi
if [[ -n "$PROXY" ]]; then
  SWEEP_ARGS+=(--proxy "$PROXY")
fi

if [[ ! -f "$RESOLUTIONS" ]]; then
  RUST_LOG=${RUST_LOG:-polyweather_collector=info} \
    /usr/bin/time -l nice -n 10 "$BIN" "${SWEEP_ARGS[@]}" \
    > "$OUT_DIR/postrun-resolution.log" 2> "$OUT_DIR/postrun-resolution.time"
fi

# A journal written before the SessionEnd marker existed cannot be proven
# complete. PM_ALLOW_UNVERIFIED=1 reads it anyway; the report then carries
# journal_verified=false and its figures are not completeness evidence.
PM_ALLOW_UNVERIFIED=${PM_ALLOW_UNVERIFIED:-0}
UNVERIFIED_FLAG=()
if [[ "$PM_ALLOW_UNVERIFIED" == "1" ]]; then
  UNVERIFIED_FLAG=(--allow-unverified-journal)
fi

/usr/bin/time -l nice -n 10 "$BIN" coverage \
  --events "$JOURNAL" --profile "$PROFILE" --resolutions "$RESOLUTIONS" \
  "${UNVERIFIED_FLAG[@]}" \
  > "$OUT_DIR/postrun-coverage.json" 2> "$OUT_DIR/postrun-coverage.time"

python3 - "$JOURNAL" "$SESSION" "$RESOLUTIONS" "$OUT_DIR/postrun-coverage.json" \
  "$OUT_DIR/postrun-report.json" "$BIN" "$BIN_SHA" "$BIN_GIT_SHA" "$PROFILE" "$PROFILE_SHA" <<'PY'
import json
import sys
from pathlib import Path

(journal, session, resolutions, coverage_path, report_path,
 bin_path, bin_sha, bin_git_sha, profile_path, profile_sha) = sys.argv[1:11]
coverage = json.loads(Path(coverage_path).read_text())
if coverage.get("session_id") != session:
    raise SystemExit(
        "coverage session mismatch: expected %r, got %r"
        % (session, coverage.get("session_id"))
    )
provenance = coverage.get("provenance")
if not isinstance(provenance, dict) or provenance.get("binary_sha256") != bin_sha:
    raise SystemExit(
        "coverage provenance binary_sha256 does not match the immutable scanner"
    )
doc = {
    "schema": "polyweather.postrun_coverage_report.v1",
    "status": "POSTRUN_SCAN",
    "session_id": session,
    "journal": journal,
    "resolution_evidence": resolutions,
    "profile": {"path": profile_path, "sha256": profile_sha},
    "scanner_binary": {"path": bin_path, "sha256": bin_sha, "git_sha": bin_git_sha},
    "readiness": coverage.get("readiness"),
    "coverage": coverage,
    "note": "Post-run evidence is separate from the event-time journal and is never backdated into replay.",
    "pnl_status": "PNL_PENDING",
    "private_lifecycle": "DATA_BLOCKED",
    "production": "NO-GO",
}
Path(report_path).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY
