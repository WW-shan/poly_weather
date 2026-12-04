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
BIN="$ROOT/rust/collector/target/release/polyweather-collector"
PROFILE="$ROOT/rust/profiles/weather.toml"
JOURNAL=${1:?journal path}
SESSION=${2:?session id}
OUT_DIR=${3:?output directory}
ORDER_A=${4:?first maker order}
ORDER_B=${5:?second maker order}
RESOLUTIONS=${6:-}
PROXY=${PM_PROXY:-}
REPLAY_TOKEN=${ORDER_A%%:*}

[[ -f "$JOURNAL" ]] || { echo "journal not found: $JOURNAL" >&2; exit 2; }
[[ -n "$ORDER_A" && -n "$ORDER_B" && "$ORDER_A" == *:*:*:* && "$ORDER_B" == *:*:*:* ]] || {
  echo "two <token>:<buy|sell>:<price>:<size> orders required" >&2; exit 2;
}
mkdir -p "$OUT_DIR"

echo "finalize start $(date -Iseconds)" >> "$OUT_DIR/finalize.log"
cd "$ROOT"
export PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:$PATH"
cargo build --release --manifest-path rust/collector/Cargo.toml >> "$OUT_DIR/finalize.log" 2>&1

SIZE=$(stat -f %z "$JOURNAL")
SHA=$(shasum -a 256 "$JOURNAL" | awk '{print $1}')
echo "journal bytes=$SIZE sha256=$SHA" >> "$OUT_DIR/finalize.log"

COVERAGE_ARGS=(coverage --events "$JOURNAL" --profile "$PROFILE")
if [[ -n "$RESOLUTIONS" ]]; then
  if [[ ! -f "$RESOLUTIONS" ]]; then
    SWEEP_ARGS=(resolution-sweep --events "$JOURNAL" --out "$RESOLUTIONS")
    if [[ -n "$PROXY" ]]; then
      SWEEP_ARGS+=(--proxy "$PROXY")
    fi
    /usr/bin/time -l "$BIN" "${SWEEP_ARGS[@]}" \
      > "$OUT_DIR/final-resolution-sweep.log" 2> "$OUT_DIR/final-resolution-sweep.time"
  fi
  COVERAGE_ARGS+=(--resolutions "$RESOLUTIONS")
fi
/usr/bin/time -l "$BIN" "${COVERAGE_ARGS[@]}" \
  > "$OUT_DIR/final-coverage.json" 2> "$OUT_DIR/final-coverage.time"
REPLAY_STATUS=0
/usr/bin/time -l "$BIN" replay --events "$JOURNAL" --token "$REPLAY_TOKEN" --clock receive \
  > "$OUT_DIR/final-replay.json" 2> "$OUT_DIR/final-replay.time" || REPLAY_STATUS=$?
echo "$REPLAY_STATUS" > "$OUT_DIR/final-replay.status"
PORTFOLIO_STATUS=0
/usr/bin/time -l "$BIN" simulate-portfolio --events "$JOURNAL" \
  --order "$ORDER_A" --order "$ORDER_B" \
  --participation 1 --latency-ms 0 \
  > "$OUT_DIR/final-portfolio.json" 2> "$OUT_DIR/final-portfolio.time" || PORTFOLIO_STATUS=$?
echo "$PORTFOLIO_STATUS" > "$OUT_DIR/final-portfolio.status"

python3 - "$OUT_DIR" "$SIZE" "$SHA" "$SESSION" "$RESOLUTIONS" <<'PY'
import json
import sys
from pathlib import Path

out = Path(sys.argv[1])
size = int(sys.argv[2])
sha = sys.argv[3]
session = sys.argv[4]
resolutions = sys.argv[5] or None

def timing(name):
    text = (out / name).read_text()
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

coverage = json.loads((out / "final-coverage.json").read_text())
replay_status = int((out / "final-replay.status").read_text().strip())
replay_path = out / "final-replay.json"
replay = (
    json.loads(replay_path.read_text())
    if replay_status == 0 and replay_path.stat().st_size > 0
    else {"status": "failed", "exit_code": replay_status,
          "error": (out / "final-replay.time").read_text()}
)
portfolio_status = int((out / "final-portfolio.status").read_text().strip())
portfolio_path = out / "final-portfolio.json"
portfolio = (
    json.loads(portfolio_path.read_text())
    if portfolio_status == 0 and portfolio_path.stat().st_size > 0
    else {"status": "failed", "exit_code": portfolio_status,
          "error": (out / "final-portfolio.time").read_text()}
)
doc = {
    "schema": "polyweather.full_window_scan.v1",
    "status": "FINAL_SCAN_AWAITING_REVIEW",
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
    "coverage_performance": timing("final-coverage.time"),
    "replay_performance": timing("final-replay.time"),
    "portfolio_performance": timing("final-portfolio.time"),
    "readiness": coverage.get("readiness"),
    "pnl_status": "PNL_PENDING",
    "private_lifecycle": "DATA_BLOCKED",
    "production": "NO-GO",
    "note": "Review the evaluator readiness field and the journal duration before making any MM readiness claim. Raw journals stay under data/rust/ and are never committed.",
}
(out / "final-report.json").write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
PY

echo "finalize done $(date -Iseconds)" >> "$OUT_DIR/finalize.log"
