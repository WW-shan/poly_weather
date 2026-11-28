#!/usr/bin/env python3
"""Run one read-only 6-shard L2 candidate without touching the live collector."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[7]
sys.path.insert(0, str(ROOT / 'scripts'))
import clob_l2_recorder as l2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--status-path', required=True)
    parser.add_argument('--duration', type=float, default=900.0)
    parser.add_argument('--max-assets-per-shard', type=int, default=111)
    parser.add_argument('--ready-timeout', type=float, default=45.0)
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    status_path = Path(args.status_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    status_path.parent.mkdir(parents=True, exist_ok=True)

    active_markets, universe_raw, universe_metadata = l2.load_universe_snapshot()
    active_markets = l2._live_markets_from_active(
        active_markets, now=time.time())
    tokens = sorted({
        str(row.get(leg) or '')
        for row in active_markets
        for leg in ('yes', 'no')
        if row.get(leg)
    })
    tick_by_token = {
        str(row.get(leg)): float(row.get('tick') or 0.001)
        for row in active_markets
        for leg in ('yes', 'no')
        if row.get(leg)
    }
    fee_schedules = l2._fee_schedules_for_markets(active_markets)
    sink = l2.JsonlEventSink(output_dir)
    l2.STOP = False
    try:
        status = asyncio.run(l2.run_period(
            tokens,
            sink=sink,
            status_path=status_path,
            period_seconds=args.duration,
            max_assets_per_shard=args.max_assets_per_shard,
            ready_timeout=args.ready_timeout,
            proxy=os.environ.get('PM_PROXY'),
            tick_by_token=tick_by_token,
            fee_schedules=fee_schedules,
            universe_raw=universe_raw,
            universe_metadata=universe_metadata,
            markets=active_markets,
        ))
        print(json.dumps(status, indent=2, sort_keys=True))
        return 0 if status.get('session_clean') is not False else 1
    finally:
        sink.close()


if __name__ == '__main__':
    import json
    raise SystemExit(main())
