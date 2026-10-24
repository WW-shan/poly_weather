#!/usr/bin/env python3
"""Read-only one-screen status for the official h12 forward arms.

Shows each arm's own first nonzero quote (the gate clock), age, fills, buy,
realized, open inventory, heartbeat age, and the 120h/30d due times.  It does
not replay, place orders, or treat a short sample as a verdict.

Run:
  python3 scripts/forward_h12_status.py
  python3 scripts/forward_h12_status.py --json out.json
"""
import argparse
import datetime as dt
import json
import os
import sys
import time


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import watchdog


def parse_utc(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def fmt_due(epoch):
    return dt.datetime.fromtimestamp(epoch, dt.timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')


def read_state(state_dir):
    path = os.path.join(state_dir, 'state.json')
    try:
        st = json.load(open(path))
    except Exception:
        return None
    positions = st.get('positions') or {}
    open_cost = sum(float(p.get('yes_cost') or 0) + float(p.get('no_cost') or 0)
                    for p in positions.values())
    return dict(cycle=st.get('cycle'), fills=st.get('fills_count'),
                realized=float(st.get('realized') or 0),
                eq_mkt=float(st.get('eq_mkt') or 0),
                open_cost=open_cost, positions=len(positions))


def heartbeat_age(state_dir):
    path = os.path.join(state_dir, 'heartbeat.txt')
    if not os.path.exists(path):
        return None
    return max(0.0, time.time() - os.path.getmtime(path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start-file', default='data/forward_h12/start.json')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    start = json.load(open(a.start_file))
    arms = start.get('arms') or {}
    now = time.time()
    rows = []
    print(f'official h12 forward status  now={fmt_due(now)}  '
          f'pending={start.get("pending") or []}')
    print(f'{"arm":34} {"age_h":>6} {"fills":>6} {"realized":>9} '
          f'{"eq_mkt":>8} {"open$":>8} {"hb_s":>6} {"120h_due":>20}')
    for name in sorted(watchdog.FORWARD_H12):
        info = arms.get(name) or {}
        first = info.get('first_nonzero_quotes_utc')
        state_dir = watchdog.FORWARD_H12[name]
        st = read_state(state_dir) or {}
        age = (now - parse_utc(first)) / 3600.0 if first else None
        hb = heartbeat_age(state_dir)
        due120 = fmt_due(parse_utc(first) + 120 * 3600) if first else '-'
        due30 = fmt_due(parse_utc(first) + 30 * 86400) if first else '-'
        row = dict(name=name, first=first, age_h=age, due120=due120,
                   due30=due30, heartbeat_age_s=hb, **st)
        rows.append(row)
        print(f'{name:34} '
              f'{(f"{age:6.2f}" if age is not None else "   -  "):>6} '
              f'{st.get("fills") or 0:6d} {st.get("realized", 0):+9.2f} '
              f'{st.get("eq_mkt", 0):+8.2f} {st.get("open_cost", 0):8.0f} '
              f'{(f"{hb:6.0f}" if hb is not None else "     -"):>6} {due120:>20}')
    if a.json:
        json.dump(dict(now=fmt_due(now), arms=rows, pending=start.get('pending')),
                  open(a.json, 'w'), indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
