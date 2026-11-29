#!/usr/bin/env python3
"""Freeze the point-in-time target-active temperature L2 universe."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_active_discovery as discovery
import target_active_universe as tau


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', default='data/tape')
    parser.add_argument('--evidence-dir')
    parser.add_argument('--now', type=float)
    parser.add_argument('--lookback-hours', type=float, default=24.0)
    args = parser.parse_args()
    if args.lookback_hours <= 0:
        raise SystemExit('--lookback-hours must be positive')
    now = time.time() if args.now is None else float(args.now)
    lookback = float(args.lookback_hours) * 3600.0
    activity = discovery.fetch_target_activity(now - lookback, now)
    events = discovery.fetch_active_temperature_catalog()
    catalog_observed_ts = max(now, time.time())
    snapshot = tau.build_snapshot(
        events, activity, now=now, lookback_seconds=lookback,
        observed_ts=catalog_observed_ts)
    result = tau.write_snapshot_files(snapshot, args.output_dir)
    if args.evidence_dir:
        evidence = Path(args.evidence_dir)
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / 'TARGET_ACTIVITY_24H.jsonl').write_text(
            ''.join(json.dumps(row, sort_keys=True) + '\n' for row in activity),
            encoding='utf-8')
        (evidence / 'ACTIVE_TEMPERATURE_CATALOG.json').write_text(
            json.dumps(events, sort_keys=True, separators=(',', ':')) + '\n',
            encoding='utf-8')
        (evidence / 'TARGET_ACTIVE_SNAPSHOT.json').write_text(
            json.dumps(result, indent=2, sort_keys=True) + '\n',
            encoding='utf-8')
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
