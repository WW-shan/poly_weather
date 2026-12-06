#!/bin/zsh
# Run a public Gamma post-run resolution sweep and coverage scan against a
# completed journal. The output is deliberately separate from the event-time
# journal and from any finalizer's primary coverage report.
#
# Usage: coverage_with_postrun.sh <journal> <session-id> <out-dir> [profile]
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
BIN="$ROOT/rust/collector/target/release/polyweather-collector"
JOURNAL=${1:?journal path}
SESSION=${2:?session id}
OUT_DIR=${3:?output directory}
PROFILE=${4:-$ROOT/rust/profiles/weather.toml}
PROXY=${PM_PROXY:-}

[[ -f "$JOURNAL" ]] || { echo "journal not found: $JOURNAL" >&2; exit 2; }
[[ -x "$BIN" ]] || { echo "release binary not found: $BIN" >&2; exit 2; }
[[ -f "$PROFILE" ]] || { echo "profile not found: $PROFILE" >&2; exit 2; }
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
  "$OUT_DIR/postrun-report.json" <<'PY'
import json
import sys
from pathlib import Path

journal, session, resolutions, coverage_path, report_path = sys.argv[1:6]
coverage = json.loads(Path(coverage_path).read_text())
if coverage.get("session_id") != session:
    raise SystemExit(
        "coverage session mismatch: expected %r, got %r"
        % (session, coverage.get("session_id"))
    )
doc = {
    "schema": "polyweather.postrun_coverage_report.v1",
    "status": "POSTRUN_SCAN",
    "session_id": session,
    "journal": journal,
    "resolution_evidence": resolutions,
    "readiness": coverage.get("readiness"),
    "coverage": coverage,
    "note": "Post-run evidence is separate from the event-time journal and is never backdated into replay.",
    "pnl_status": "PNL_PENDING",
    "private_lifecycle": "DATA_BLOCKED",
    "production": "NO-GO",
}
Path(report_path).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY
