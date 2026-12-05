#!/bin/zsh
# Capture a point-in-time APFS clone of a live collector journal and run the
# streaming coverage evaluator against the immutable clone.
#
# Usage:
#   window_snapshot.sh <journal> <out-json> <label> <session-id>
#
# The raw clone is deleted after the compact report is written. The source
# journal keeps growing while the clone is scanned.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
BIN=${POLYWEATHER_COLLECTOR_BIN:-"$ROOT/rust/collector/target/release/polyweather-collector"}
PROFILE="$ROOT/rust/profiles/weather.toml"
JOURNAL=${1:?journal path}
OUT=${2:?output json path}
LABEL=${3:?snapshot label}
SESSION=${4:?session id}

[[ -f "$JOURNAL" ]] || { echo "journal not found: $JOURNAL" >&2; exit 2; }
[[ -x "$BIN" ]] || { echo "release binary not found: $BIN" >&2; exit 2; }
[[ -f "$PROFILE" ]] || { echo "profile not found: $PROFILE" >&2; exit 2; }

OUT_DIR=$(dirname "$OUT")
mkdir -p "$OUT_DIR"
CLONE="$OUT_DIR/.clone-$LABEL-$$.jsonl.gz"
RAW="$OUT_DIR/.raw-$LABEL-$$.json"
TIME="$OUT_DIR/.time-$LABEL-$$.txt"
SHA_FILE="$OUT_DIR/.sha-$LABEL-$$.txt"
cleanup() {
  python3 -c 'import os,sys
for p in sys.argv[1:]:
    try: os.unlink(p)
    except FileNotFoundError: pass' "$CLONE" "$RAW" "$TIME" "$SHA_FILE"
}
trap cleanup EXIT INT TERM

CAPTURED=$(date '+%Y-%m-%dT%H:%M:%S%z')
cp -c "$JOURNAL" "$CLONE"
SIZE=$(stat -f %z "$CLONE")
shasum -a 256 "$CLONE" > "$SHA_FILE"
SHA=$(awk '{print $1}' "$SHA_FILE")
# The clone is deliberately taken while the source journal is still being
# written, so it cannot end in SessionEnd. Read it as an explicitly unverified
# point-in-time scan; status remains IN_PROGRESS_NOT_COMPLETE below.
/usr/bin/time -l "$BIN" coverage --events "$CLONE" --profile "$PROFILE" \
  --allow-unverified-journal > "$RAW" 2> "$TIME"

python3 - "$RAW" "$TIME" "$SIZE" "$SHA" "$SESSION" "$LABEL" "$CAPTURED" "$OUT" <<'PY'
import json
import sys
from pathlib import Path

raw, time_path, size, sha, session, label, captured, out = sys.argv[1:9]
scan = json.loads(Path(raw).read_text())
wall = None
rss = None
for line in Path(time_path).read_text().splitlines():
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
doc = {
    "schema": "polyweather.window_snapshot.v1",
    "status": "IN_PROGRESS_NOT_COMPLETE",
    "label": label,
    "captured_at_local": captured,
    "session_id": session,
    "source": {
        "kind": "point_in_time_apfs_clone_of_live_journal",
        "bytes": int(size),
        "sha256": sha,
        "note": "The source journal continued growing after this immutable clone.",
    },
    "scan": scan,
    "performance": {"wall_seconds": wall, "peak_rss_bytes": rss},
    "pnl_status": "PNL_PENDING",
    "private_lifecycle": "DATA_BLOCKED",
    "production": "NO-GO",
}
Path(out).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY
