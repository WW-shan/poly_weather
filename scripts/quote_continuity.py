#!/usr/bin/env python3
"""Report quote-cycle gaps in shadow logs.

The forward gates judge P&L, fills and settlement, but a stalled quote loop can
silently remove part of the sample.  This tool measures every gap between
``[HH:MM:SS] cycle N:`` lines so a restart or machine stall is visible and can
be recorded without treating it as strategy performance.

Run:
  python3 scripts/quote_continuity.py --glob 'logs_shadow_h12*.txt'
  python3 scripts/quote_continuity.py --glob 'logs_shadow_h12q*.txt' --threshold 90
"""
import argparse
import glob
import json
import re


CYCLE_RE = re.compile(r'^\[(\d\d):(\d\d):(\d\d)\] cycle\s+(\d+):')


def parse_cycles(lines):
    """Return [(unwrapped_seconds, cycle_no, 'HH:MM:SS')], sorted in log order."""
    raw = []
    for line in lines:
        m = CYCLE_RE.match(line)
        if not m:
            continue
        h, mi, s = (int(x) for x in m.groups()[:3])
        raw.append((h * 3600 + mi * 60 + s, int(m.group(4)),
                    f'{h:02d}:{mi:02d}:{s:02d}'))
    out, offset = [], 0
    prev = None
    for sec, cycle, label in raw:
        if prev is not None and sec + offset < prev - 12 * 3600:
            offset += 86400
        t = sec + offset
        out.append((t, cycle, label, offset // 86400))
        prev = t
    return out


def gaps(rows, threshold=90.0):
    out = []
    for a, b in zip(rows, rows[1:]):
        delta = b[0] - a[0]
        if delta >= threshold:
            out.append(dict(seconds=round(delta, 1),
                            after=a[2], before=b[2],
                            after_day=a[3], before_day=b[3],
                            cycle_after=a[1], cycle_before=b[1]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', default=None,
                    help='log glob; repeat to scan several arm families')
    ap.add_argument('--threshold', type=float, default=90.0)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    payload = {}
    total = 0.0
    patterns = a.glob or ['logs_shadow_h12*.txt']
    paths = sorted({p for pattern in patterns for p in glob.glob(pattern)})
    for path in paths:
        rows = parse_cycles(open(path, errors='ignore'))
        if not rows:
            continue
        gs = gaps(rows, a.threshold)
        span = rows[-1][0] - rows[0][0]
        total += sum(x['seconds'] for x in gs)
        payload[path] = dict(cycles=len(rows), span_h=round(span / 3600, 2),
                             gap_count=len(gs),
                             gap_seconds=round(sum(x['seconds'] for x in gs), 1),
                             gaps=gs)
        print(f'{path:44s} cycles={len(rows):5d} span={span/3600:5.2f}h '
              f'gaps>={a.threshold:g}s={len(gs):2d} '
              f'total={sum(x["seconds"] for x in gs):.0f}s')
        for x in gs:
            day = f'd+{x["before_day"]}' if x['before_day'] else ''
            print(f'  {x["seconds"]:6.0f}s  {x["after"]}{day} -> '
                  f'{x["before"]}{day}')
    print(f'all logs: gap seconds={total:.0f}s ({total/3600:.2f}h)')
    if a.json:
        json.dump(payload, open(a.json, 'w'), indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
