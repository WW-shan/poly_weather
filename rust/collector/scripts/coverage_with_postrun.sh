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

PM_ALLOW_UNVERIFIED=${PM_ALLOW_UNVERIFIED:-0}
UNVERIFIED_FLAG=()
if [[ "$PM_ALLOW_UNVERIFIED" == "1" ]]; then
  UNVERIFIED_FLAG=(--allow-unverified-journal)
fi

RESOLUTIONS="$OUT_DIR/postrun-resolutions.json"
SWEEP_ARGS=(resolution-sweep --events "$JOURNAL" --out "$RESOLUTIONS")
SWEEP_ARGS+=("${UNVERIFIED_FLAG[@]}")
if [[ -n "$PROXY" ]]; then
  SWEEP_ARGS+=(--proxy "$PROXY")
fi

if [[ ! -f "$RESOLUTIONS" ]]; then
  RUST_LOG=${RUST_LOG:-polyweather_collector=info} \
    /usr/bin/time -l nice -n 10 "$BIN" "${SWEEP_ARGS[@]}" \
    > "$OUT_DIR/postrun-resolution.log" 2> "$OUT_DIR/postrun-resolution.time"
fi

# Scan a copy-on-write snapshot rather than a mutable path. The canonical
# post-run resolution evidence still names the completed source journal; a
# temporary source-path alias lets coverage verify the same bytes under the
# snapshot path without weakening the persisted evidence.
SCAN_DIR="$OUT_DIR/.postrun-scan-$SESSION-$$"
CLONE="$SCAN_DIR/events.jsonl.gz"
CLONE_RESOLUTIONS="$SCAN_DIR/postrun-resolutions.json"
cleanup() {
  python3 -c 'import shutil,sys; shutil.rmtree(sys.argv[1], ignore_errors=True)' "$SCAN_DIR"
}
trap cleanup EXIT INT TERM

mkdir -p "$SCAN_DIR"
SOURCE_DIR=$(cd "$(dirname "$JOURNAL")" && pwd)
for sibling in status.json manifest.json; do
  if [[ -f "$SOURCE_DIR/$sibling" ]]; then
    cp "$SOURCE_DIR/$sibling" "$SCAN_DIR/$sibling"
  fi
done
cp -c "$JOURNAL" "$CLONE"
chmod a-w "$CLONE"
JOURNAL_BYTES=$(stat -f %z "$CLONE")
JOURNAL_SHA=$(shasum -a 256 "$CLONE" | awk '{print $1}')

python3 - "$JOURNAL" "$CLONE" "$RESOLUTIONS" "$CLONE_RESOLUTIONS" \
  "$SESSION" "$JOURNAL_BYTES" "$JOURNAL_SHA" <<'PY'
import json
import sys
from pathlib import Path

journal, clone, resolutions, clone_resolutions, session, clone_bytes, clone_sha = sys.argv[1:8]
source = Path(journal).resolve()
evidence = json.loads(Path(resolutions).read_text())
if evidence.get("schema") != "polyweather.postrun_resolution_evidence.v1":
    raise SystemExit("post-run resolution evidence schema mismatch")
if evidence.get("postrun") is not True:
    raise SystemExit("post-run resolution evidence is not marked postrun=true")
if evidence.get("session_id") != session:
    raise SystemExit("post-run resolution evidence session mismatch")
recorded = evidence.get("source_journal")
if not isinstance(recorded, str) or Path(recorded).resolve() != source:
    raise SystemExit("post-run resolutions do not name the selected source journal")
if evidence.get("source_journal_bytes") != int(clone_bytes):
    raise SystemExit("post-run resolutions source journal bytes do not match the immutable clone")
recorded_sha = evidence.get("source_journal_sha256")
if not isinstance(recorded_sha, str) or recorded_sha.lower() != clone_sha:
    raise SystemExit("post-run resolutions source journal sha256 does not match the immutable clone")
evidence["source_journal"] = str(Path(clone).resolve())
Path(clone_resolutions).write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
PY

/usr/bin/time -l nice -n 10 "$BIN" coverage \
  --events "$CLONE" --profile "$PROFILE" --resolutions "$CLONE_RESOLUTIONS" \
  "${UNVERIFIED_FLAG[@]}" \
  > "$OUT_DIR/postrun-coverage.json" 2> "$OUT_DIR/postrun-coverage.time"

POST_JOURNAL_BYTES=$(stat -f %z "$CLONE")
POST_JOURNAL_SHA=$(shasum -a 256 "$CLONE" | awk '{print $1}')
if [[ "$POST_JOURNAL_BYTES" != "$JOURNAL_BYTES" || "$POST_JOURNAL_SHA" != "$JOURNAL_SHA" ]]; then
  echo "journal sha256 changed during scan: before=$JOURNAL_SHA after=$POST_JOURNAL_SHA" >&2
  exit 3
fi

python3 - "$JOURNAL" "$CLONE" "$SESSION" "$RESOLUTIONS" "$OUT_DIR/postrun-coverage.json" \
  "$OUT_DIR/postrun-report.json" "$BIN" "$BIN_SHA" "$BIN_GIT_SHA" "$PROFILE" "$PROFILE_SHA" \
  "$JOURNAL_BYTES" "$JOURNAL_SHA" "$PM_ALLOW_UNVERIFIED" <<'PY'
import json
import sys
from pathlib import Path

(journal, scan_journal, session, resolutions, coverage_path, report_path,
 bin_path, bin_sha, bin_git_sha, profile_path, profile_sha,
 journal_bytes, journal_sha, allow_unverified) = sys.argv[1:15]
coverage = json.loads(Path(coverage_path).read_text())
if coverage.get("schema") != "polyweather.coverage_report.v1":
    raise SystemExit(
        "coverage schema mismatch: expected polyweather.coverage_report.v1, got %r"
        % coverage.get("schema")
    )
if coverage.get("session_id") != session:
    raise SystemExit(
        "coverage session mismatch: expected %r, got %r"
        % (session, coverage.get("session_id"))
    )
journal_verified = coverage.get("journal_verified")
if not isinstance(journal_verified, bool):
    raise SystemExit("coverage journal_verified must be an explicit boolean")
if not journal_verified and allow_unverified != "1":
    raise SystemExit(
        "coverage journal is not verified; use PM_ALLOW_UNVERIFIED=1 only for diagnostic evidence"
    )
provenance = coverage.get("provenance")
if not isinstance(provenance, dict) or provenance.get("binary_sha256") != bin_sha:
    raise SystemExit(
        "coverage provenance binary_sha256 does not match the immutable scanner"
    )
if provenance.get("git_sha") != bin_git_sha:
    raise SystemExit(
        "coverage provenance git_sha does not match the immutable scanner"
    )
if provenance.get("journal_bytes") != int(journal_bytes):
    raise SystemExit(
        "coverage provenance journal_bytes does not match the scanned journal"
    )
coverage_profile = coverage.get("profile")
if not isinstance(coverage_profile, dict) or coverage_profile.get("sha256") != profile_sha:
    raise SystemExit("coverage profile sha256 does not match the selected profile")
policy = coverage.get("policy")
if not isinstance(policy, dict) or not isinstance(policy.get("continuity_policy"), str):
    raise SystemExit("coverage continuity policy is missing")
readiness = coverage.get("readiness")
if (
    not isinstance(readiness, dict)
    or not isinstance(readiness.get("status"), str)
    or not isinstance(readiness.get("pilot_pass"), bool)
    or not isinstance(readiness.get("mm_pass"), bool)
    or not isinstance(readiness.get("reasons"), list)
):
    raise SystemExit("coverage readiness object is missing required fields")
status = "POSTRUN_SCAN" if journal_verified else "POSTRUN_SCAN_UNVERIFIED"
doc = {
    "schema": "polyweather.postrun_coverage_report.v1",
    "status": status,
    "session_id": session,
    "journal": journal,
    "scanned_journal": {
        "kind": "apfs_clone_of_source_journal",
        "bytes": int(journal_bytes),
        "sha256": journal_sha,
        "note": "The clone stayed byte-identical before and after the coverage scan.",
    },
    "resolution_evidence": resolutions,
    "profile": {"path": profile_path, "sha256": profile_sha},
    "scanner_binary": {"path": bin_path, "sha256": bin_sha, "git_sha": bin_git_sha},
    "journal_verified": journal_verified,
    "journal_verification_note": (
        "journal terminated with SessionEnd and passed verification"
        if journal_verified
        else "PM_ALLOW_UNVERIFIED=1 diagnostic scan; not completeness evidence"
    ),
    "readiness": readiness,
    "coverage": coverage,
    "note": "Post-run evidence is separate from the event-time journal and is never backdated into replay.",
    "pnl_status": "PNL_PENDING",
    "private_lifecycle": "DATA_BLOCKED",
    "production": "NO-GO",
}
Path(report_path).write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY
