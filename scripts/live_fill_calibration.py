#!/usr/bin/env python3
"""Calibrate live FIFO fill rate against a matched historical replay.

The comparison is deliberately normalized by the number of authoritative
highest-temperature prints in the SAME allow-list universe.  Raw fills/hour is
not comparable across weeks because market activity changes.

    implied_queue_multiplier = historical_fills_per_print
                               / live_fills_per_print

This is an early live calibration, not a P&L or settlement verdict.  It uses
booked fill events up to the requested end time and excludes pre-start fills.

Run:
  python3 scripts/live_fill_calibration.py \
    --historical-json-glob 'data/research/_quarantine_2026-10-26/pre_clean_tape/remaining_2026-10-26/q200_cap100_ym0_8w_2026-10-25/*.json' \
    --historical-log-glob 'data/research/_quarantine_2026-10-26/pre_clean_tape/remaining_2026-10-26/q200_cap100_ym0_8w_2026-10-25/*.log' \
    --live 'q200|data/shadow_h12q200m3c500_8095|2026-10-24T02:09:43Z' \
    --live 'd100|data/shadow_h12q200m3c500d100_8095|2026-10-24T03:37:32Z' \
    --json data/research/end_horizon/live_fill_calibration_2026-10-25.json

The old historical glob defaults pointed at pre-clean-tape replay output.  They
are now quarantined, so both historical globs are required.
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import sys
import time


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import fill_model as fm
import pair_shadow_replay as psr


def per_100(fills, prints):
    return 100.0 * float(fills) / float(prints) if prints else 0.0


def implied_multiplier(hist_fills, hist_prints, live_fills, live_prints):
    live_rate = per_100(live_fills, live_prints)
    hist_rate = per_100(hist_fills, hist_prints)
    return (hist_rate / live_rate) if live_rate else None


def historical_stats(json_glob, log_glob, hours):
    json_paths = sorted(glob.glob(json_glob))
    log_paths = sorted(glob.glob(log_glob))
    fills = 0
    for path in json_paths:
        payload = json.load(open(path))
        fills += int((payload.get('summary') or {}).get('fills') or 0)
    prints = 0
    parsed = []
    for path in log_paths:
        found = None
        with open(path) as fh:
            for _ in range(3):
                line = fh.readline()
                m = re.search(
                    r'([\d,]+) books, ([\d,]+) prints, ([\d,]+) highest conds',
                    line)
                if m:
                    found = int(m.group(2).replace(',', ''))
                    break
        if found is None:
            raise SystemExit(f'cannot parse print count from {path}')
        prints += found
        parsed.append(dict(path=path, prints=found))
    return dict(fills=fills, prints=prints, hours=float(hours),
                fills_per_100_prints=per_100(fills, prints),
                fills_per_hour=(fills / float(hours) if hours else 0.0),
                windows=parsed)


def parse_live_spec(spec):
    parts = spec.split('|')
    if len(parts) != 3:
        raise argparse.ArgumentTypeError(
            'live spec must be name|state_dir|start_iso')
    return dict(name=parts[0], state_dir=parts[1], start=parts[2])


def booked_fills(state_dir, start, end):
    n = 0
    path = os.path.join(state_dir, 'events.jsonl')
    for line in open(path):
        try:
            row = json.loads(line)
        except Exception:
            continue
        if row.get('ev') != 'fill':
            continue
        ts = int(row.get('print_ts', row.get('ts', 0)) or 0)
        if start <= ts <= end:
            n += 1
    return n


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--historical-json-glob', default=None)
    ap.add_argument('--historical-log-glob', default=None)
    ap.add_argument('--historical-hours', type=float, default=192.0)
    ap.add_argument('--live', action='append', type=parse_live_spec,
                    required=True)
    ap.add_argument('--end', default=None,
                    help='ISO UTC end; default now')
    ap.add_argument('--allow-file',
                    default='data/research/end_horizon/'
                            'allow_5954_universe_hist_20261023T1630Z.json')
    ap.add_argument('--json', default=None)
    a = ap.parse_args(argv)

    if not a.historical_json_glob or not a.historical_log_glob:
        raise SystemExit('--historical-json-glob and --historical-log-glob are '
                         'required; the old pre-clean defaults were quarantined')

    end = psr.epoch(a.end) if a.end else int(time.time())
    starts = [psr.epoch(x['start']) for x in a.live]
    if min(starts) >= end:
        raise SystemExit('live start must be before end')
    allow = psr.load_allow_conditions(a.allow_file)
    tok, vol, tick, ends, keep = psr.load_meta('highest')
    keep &= allow
    amap = fm.asset_map()
    prints = psr.load_prints(min(starts), end, keep, amap)

    hist = historical_stats(a.historical_json_glob, a.historical_log_glob,
                            a.historical_hours)
    arms = {}
    for spec, start in zip(a.live, starts):
        span = (end - start) / 3600.0
        live_prints = sum(1 for p in prints if p['ts'] >= start)
        live_fills = booked_fills(spec['state_dir'], start, end)
        arms[spec['name']] = dict(
            state_dir=spec['state_dir'], start=dt.datetime.fromtimestamp(
                start, dt.timezone.utc).isoformat(),
            end=dt.datetime.fromtimestamp(end, dt.timezone.utc).isoformat(),
            span_hours=span, fills=live_fills, prints=live_prints,
            fills_per_100_prints=per_100(live_fills, live_prints),
            fills_per_hour=(live_fills / span if span else 0.0),
            implied_queue_multiplier=implied_multiplier(
                hist['fills'], hist['prints'], live_fills, live_prints))
    out = dict(
        generated_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
        method='matched highest-temperature allow-list prints from gt.jsonl; '
               'live fill events counted by print_ts between official start and end; '
               'implied_queue_multiplier = historical fills/print / live fills/print',
        historical=hist, live=arms,
        caveat='Early live calibration only. Fill events include YES/NO and '
               'have no settlement verdict. It calibrates the q200/d100 queue, '
               'not the low-band sleeve, and does not prove base5 120h/30d pass.')
    print(json.dumps(out, indent=1))
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(out, fh, indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
