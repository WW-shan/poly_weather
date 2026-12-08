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
BIN=${POLYWEATHER_COLLECTOR_BIN:?set POLYWEATHER_COLLECTOR_BIN to the immutable prebuilt collector binary}
case "$BIN" in
  */target/*)
    echo "refusing a mutable target/ binary; copy the reviewed release to an immutable path first: $BIN" >&2
    exit 2
    ;;
esac
PROFILE=${POLYWEATHER_PROFILE:-"$ROOT/rust/profiles/weather.toml"}
JOURNAL=${1:?journal path}
OUT=${2:?output json path}
LABEL=${3:?snapshot label}
SESSION=${4:?session id}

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

OUT_DIR=$(dirname "$OUT")
mkdir -p "$OUT_DIR"
SCAN_DIR="$OUT_DIR/.window-scan-$LABEL-$$"
CLONE="$SCAN_DIR/events.jsonl.gz"
RAW="$OUT_DIR/.raw-$LABEL-$$.json"
TIME="$OUT_DIR/.time-$LABEL-$$.txt"
SHA_FILE="$OUT_DIR/.sha-$LABEL-$$.txt"
cleanup() {
  python3 -c 'import os,sys,shutil
for p in sys.argv[2:]:
    try: os.unlink(p)
    except FileNotFoundError: pass
shutil.rmtree(sys.argv[1], ignore_errors=True)' "$SCAN_DIR" "$RAW" "$TIME" "$SHA_FILE"
}
trap cleanup EXIT INT TERM

CAPTURED=$(date '+%Y-%m-%dT%H:%M:%S%z')
mkdir -p "$SCAN_DIR"
SOURCE_DIR=$(cd "$(dirname "$JOURNAL")" && pwd)
for sibling in status.json manifest.json; do
  if [[ -f "$SOURCE_DIR/$sibling" ]]; then
    cp "$SOURCE_DIR/$sibling" "$SCAN_DIR/$sibling"
  fi
done
cp -c "$JOURNAL" "$CLONE"
chmod a-w "$CLONE"
SIZE=$(stat -f %z "$CLONE")
shasum -a 256 "$CLONE" > "$SHA_FILE"
SHA=$(awk '{print $1}' "$SHA_FILE")
# The clone is deliberately taken while the source journal is still being
# written, so it cannot end in SessionEnd. Read it as an explicitly unverified
# point-in-time scan; status remains IN_PROGRESS_NOT_COMPLETE below.
/usr/bin/time -l "$BIN" coverage --events "$CLONE" --profile "$PROFILE" \
  --allow-unverified-journal > "$RAW" 2> "$TIME"

POST_SIZE=$(stat -f %z "$CLONE")
POST_SHA=$(shasum -a 256 "$CLONE" | awk '{print $1}')
if [[ "$POST_SIZE" != "$SIZE" || "$POST_SHA" != "$SHA" ]]; then
  echo "journal sha256 changed during scan: before=$SHA after=$POST_SHA" >&2
  exit 3
fi

python3 - "$RAW" "$TIME" "$SIZE" "$SHA" "$SESSION" "$LABEL" "$CAPTURED" "$OUT" \
  "$BIN" "$BIN_SHA" "$BIN_GIT_SHA" "$PROFILE" "$PROFILE_SHA" <<'PY'
import json
import sys
from pathlib import Path

(raw, time_path, size, sha, session, label, captured, out,
 bin_path, bin_sha, bin_git_sha, profile_path, profile_sha) = sys.argv[1:14]
scan = json.loads(Path(raw).read_text())
if scan.get("schema") != "polyweather.coverage_report.v1":
    raise SystemExit(
        "coverage schema mismatch: expected polyweather.coverage_report.v1, got %r"
        % scan.get("schema")
    )
if scan.get("session_id") != session:
    raise SystemExit(
        "coverage session mismatch: expected %r, got %r"
        % (session, scan.get("session_id"))
    )
if scan.get("journal_verified") is not False:
    raise SystemExit("coverage live snapshot must be unverified")
provenance = scan.get("provenance")
if not isinstance(provenance, dict) or provenance.get("binary_sha256") != bin_sha:
    raise SystemExit("coverage provenance binary_sha256 does not match the immutable scanner")
if provenance.get("git_sha") != bin_git_sha:
    raise SystemExit("coverage provenance git_sha does not match the immutable scanner")
if provenance.get("journal_bytes") != int(size):
    raise SystemExit("coverage provenance journal_bytes does not match the immutable clone")
scan_profile = scan.get("profile")
if not isinstance(scan_profile, dict) or scan_profile.get("sha256") != profile_sha:
    raise SystemExit("coverage profile sha256 does not match the selected profile")
policy = scan.get("policy")
if not isinstance(policy, dict) or not isinstance(policy.get("continuity_policy"), str):
    raise SystemExit("coverage continuity policy is missing")
readiness = scan.get("readiness")
if (
    not isinstance(readiness, dict)
    or not isinstance(readiness.get("status"), str)
    or not isinstance(readiness.get("pilot_pass"), bool)
    or not isinstance(readiness.get("mm_pass"), bool)
    or not isinstance(readiness.get("reasons"), list)
):
    raise SystemExit("coverage readiness object is missing required fields")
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
        "note": "The source journal continued growing after this immutable clone; the clone stayed byte-identical before and after the scan.",
    },
    "journal_verified": False,
    "journal_verification_note": "Live point-in-time clone intentionally uses --allow-unverified-journal and is never completeness evidence.",
    "scan": scan,
    "profile": {"path": profile_path, "sha256": profile_sha},
    "scanner_binary": {"path": bin_path, "sha256": bin_sha, "git_sha": bin_git_sha},
    "performance": {"wall_seconds": wall, "peak_rss_bytes": rss},
    "pnl_status": "PNL_PENDING",
    "private_lifecycle": "DATA_BLOCKED",
    "production": "NO-GO",
}
Path(out).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY
