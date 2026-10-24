#!/usr/bin/env python3
"""Record the first nonzero quote for the near-expiry forward arms.

The h12 arms intentionally show ``quotes 0`` between the daily 12Z expiry and
the next 00Z entry window.  A process-start timestamp is therefore not a valid
backtest start.  This watcher polls the heartbeat and records the first observed
nonzero quote for each arm.  ``common_start_utc`` is the earliest arm (the
original sample anchor); ``all_arms_live_utc`` is the latest arm.  It never
uses marks or invents fills.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUOTE_RE = re.compile(r'\bquotes\s+(\d+)\b')


def quote_count(heartbeat):
    """Last ``quotes N`` in a heartbeat line, or 0 when absent/unparseable."""
    found = QUOTE_RE.findall(heartbeat or '')
    return int(found[-1]) if found else 0


def utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def arm_quotes(state_dir):
    path = os.path.join(ROOT, state_dir, 'heartbeat.txt')
    try:
        with open(path, encoding='utf-8') as fh:
            return quote_count(fh.read())
    except OSError:
        return 0


def poll_once(state_dirs, first, now=None):
    """Update first-seen timestamps; return the current quote map."""
    now = now or utc_now()
    current = {}
    for name, state_dir in state_dirs.items():
        q = arm_quotes(state_dir)
        current[name] = q
        if q > 0 and name not in first:
            first[name] = {'first_nonzero_quotes_utc': now, 'quotes': q,
                           'state_dir': state_dir}
    return current


def write_start(out_path, first, current=None, expected=None):
    if not first:
        return None
    common = min(v['first_nonzero_quotes_utc'] for v in first.values())
    all_live = max(v['first_nonzero_quotes_utc'] for v in first.values())
    expected = list(expected or first)
    pending = sorted(set(expected) - set(first))
    payload = {
        'arms': first,
        'common_start_utc': common,
        'all_arms_live_utc': all_live,
        'observed_at_utc': utc_now(),
        'current_quotes': current or {},
        'pending': pending,
        'complete': not pending,
        'note': 'first nonzero heartbeat quote, not process start; gate each arm separately',
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp = out_path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, indent=2, sort_keys=True)
        fh.write('\n')
    os.replace(tmp, out_path)
    return payload


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--arm', action='append', required=True,
                    help='name=state_dir (repeat for each arm)')
    ap.add_argument('--out', default='data/forward_h12/start.json')
    ap.add_argument('--poll', type=float, default=30.0)
    ap.add_argument('--max-hours', type=float, default=48.0)
    ap.add_argument('--once', action='store_true')
    a = ap.parse_args(argv)
    state_dirs = {}
    for item in a.arm:
        if '=' not in item:
            ap.error(f'--arm must be name=dir, got {item!r}')
        name, path = item.split('=', 1)
        state_dirs[name] = path
    first = {}
    deadline = time.time() + max(0.0, a.max_hours) * 3600.0
    while True:
        before = set(first)
        current = poll_once(state_dirs, first)
        print(utc_now(), 'quotes', current, 'seen', sorted(first), flush=True)
        if first and set(first) != before:
            write_start(a.out, first, current, expected=state_dirs)
        if len(first) == len(state_dirs):
            payload = write_start(a.out, first, current, expected=state_dirs)
            print('recorded', json.dumps(payload, sort_keys=True), flush=True)
            return 0
        if a.once:
            return 2 if len(first) != len(state_dirs) else 0
        if time.time() >= deadline:
            print(f'timeout waiting for nonzero quotes: {sorted(set(state_dirs) - set(first))}',
                  flush=True)
            return 3
        time.sleep(max(1.0, a.poll))


if __name__ == '__main__':
    sys.exit(main())
