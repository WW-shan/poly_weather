#!/bin/zsh
set -euo pipefail

ROOT="/Users/ww/Project/poly_weather"
DEPLOY_DIR="${1:?usage: DEPLOY_CONFIRMATION_SESSION.sh <deploy-dir>}"
cd "$ROOT"
mkdir -p "$DEPLOY_DIR"

REC_PID=""
SWEEP_PID=""
L2_PID=""

stop_child() {
  local pid="${1:-}"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    kill -TERM "$pid" 2>/dev/null || true
    for _ in {1..20}; do
      kill -0 "$pid" 2>/dev/null || return 0
      sleep 0.25
    done
    kill -KILL "$pid" 2>/dev/null || true
  fi
}

start_recorder() {
  python3 scripts/recorder.py \
    --minutes 10000000 --book-every 60 --trade-every 4 \
    --refresh-every 1800 --no-extra \
    >>"$DEPLOY_DIR/SUPPORT_RECORDER.log" 2>&1 &
  REC_PID=$!
}

start_sweeper() {
  python3 scripts/sweeper.py \
    --minutes 10000000 --workers 2 --hours 6 \
    --refresh-every 1800 --reuse-universe \
    >>"$DEPLOY_DIR/SUPPORT_SWEEPER.log" 2>&1 &
  SWEEP_PID=$!
}

cleanup() {
  stop_child "$L2_PID"
  stop_child "$REC_PID"
  stop_child "$SWEEP_PID"
}
trap cleanup INT TERM EXIT

GIT_HEAD=$(git rev-parse HEAD)
DEPLOY_STARTED_UTC=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
DEPLOY_STARTED_EPOCH=$(date +%s)
cat > "$DEPLOY_DIR/DEPLOY_META.json" <<EOF
{
  "schema": "poly_weather.target_active_l2_deployment_runtime_v1",
  "git_head": "$GIT_HEAD",
  "deploy_started_utc": "$DEPLOY_STARTED_UTC",
  "deploy_started_epoch": $DEPLOY_STARTED_EPOCH,
  "max_periods": 1,
  "period_seconds": 86400,
  "replicas_per_shard": 2,
  "credentials_read": false,
  "orders_signed": false,
  "orders_submitted": false
}
EOF

start_recorder
start_sweeper
sleep 5
kill -0 "$REC_PID"
kill -0 "$SWEEP_PID"

python3 scripts/clob_l2_recorder.py \
  --output-dir data/tape/l2 \
  --status-path data/lake/l2_status.json \
  --universe-path data/tape/target_active_l2_universe.json \
  --catalog-baseline-path data/tape/target_active_catalog_baseline.json \
  --membership-supplement-path data/tape/target_active_l2_membership.json \
  --period-seconds 86400 --ready-timeout 180 \
  --max-assets-per-shard 320 --replicas-per-shard 2 \
  --replica-reorder-ms 5000 --catalog-interval 10 \
  --activity-interval 2 --max-periods 1 \
  >>"$DEPLOY_DIR/L2.log" 2>&1 &
L2_PID=$!

cat > "$DEPLOY_DIR/CHILD_PIDS.json" <<EOF
{"recorder_pid": $REC_PID, "sweeper_pid": $SWEEP_PID, "l2_pid": $L2_PID}
EOF

while kill -0 "$L2_PID" 2>/dev/null; do
  if ! kill -0 "$REC_PID" 2>/dev/null; then
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') restarting recorder" \
      >>"$DEPLOY_DIR/SUPERVISOR_EVENTS.log"
    start_recorder
  fi
  if ! kill -0 "$SWEEP_PID" 2>/dev/null; then
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') restarting sweeper" \
      >>"$DEPLOY_DIR/SUPERVISOR_EVENTS.log"
    start_sweeper
  fi
  sleep 30
done

set +e
wait "$L2_PID"
L2_RC=$?
set -e
cleanup
trap - INT TERM EXIT

DEPLOY_FINISHED_UTC=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
DEPLOY_FINISHED_EPOCH=$(date +%s)
python3 - "$DEPLOY_DIR" "$GIT_HEAD" "$DEPLOY_STARTED_UTC" "$DEPLOY_STARTED_EPOCH" "$DEPLOY_FINISHED_UTC" "$DEPLOY_FINISHED_EPOCH" "$L2_RC" <<'PY'
import json, sys
from pathlib import Path
out = Path(sys.argv[1])
payload = {
    'schema': 'poly_weather.target_active_l2_deployment_result_v1',
    'git_head': sys.argv[2],
    'deploy_started_utc': sys.argv[3],
    'deploy_started_epoch': int(sys.argv[4]),
    'deploy_finished_utc': sys.argv[5],
    'deploy_finished_epoch': int(sys.argv[6]),
    'l2_exit_code': int(sys.argv[7]),
    'credentials_read': False,
    'orders_signed': False,
    'orders_submitted': False,
    'boundaries': {
        'pnl': 'PNL_PENDING',
        'private_lifecycle_queue_fees': 'DATA_BLOCKED',
        'production': 'NO-GO',
    },
}
(out / 'DEPLOY_RESULT.json').write_text(
    json.dumps(payload, indent=2, sort_keys=True) + '\n')
PY
exit "$L2_RC"
