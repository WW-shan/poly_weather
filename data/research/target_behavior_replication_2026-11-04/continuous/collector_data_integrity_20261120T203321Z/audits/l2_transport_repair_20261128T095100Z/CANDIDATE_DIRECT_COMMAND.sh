#!/bin/zsh
set -euo pipefail
cd /Users/ww/Project/poly_weather
AUDIT=data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/l2_transport_repair_20261128T095100Z
RUNNER=data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/l2_shard_scale_repair_20261128T002100Z/CANDIDATE_6_RUNNER.py
rm -rf "$AUDIT/CANDIDATE_DIRECT_15M"
mkdir -p "$AUDIT/CANDIDATE_DIRECT_15M"
env -u PM_PROXY python3 "$RUNNER" \
  --output-dir "$AUDIT/CANDIDATE_DIRECT_15M/l2" \
  --status-path "$AUDIT/CANDIDATE_DIRECT_15M/l2_status.json" \
  --duration 900 \
  --max-assets-per-shard 100 \
  --ready-timeout 45 \
  > "$AUDIT/CANDIDATE_DIRECT_15M/candidate.stdout" 2>&1
