#!/usr/bin/env python3
"""Report quote-cycle gaps from the forward heartbeat archive.

The heartbeat archive stores epoch timestamps and survives log rotation.  This
tool is read-only and is intended to accompany the 120h/30-day gates: it shows
how much of each arm's wall-clock sample had a live quote loop.

The heartbeat archive began at 2026-10-24 10:57 CST, so an earlier official
start is reported as ``coverage_from`` rather than silently pretending the
pre-archive period was observed.

Run:
  python3 scripts/forward_gap_report.py
  python3 scripts/forward_gap_report.py --since 2026-10-24T04:30:47Z
"""
import argparse
import datetime as dt
import glob
import json
import os


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def parse_utc(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def load_times(path):
    out = []
    for line in open(path, errors='ignore'):
        try:
            row = json.loads(line)
        except Exception:
            continue
        try:
            ts = float(row.get('ts'))
        except (TypeError, ValueError):
            continue
        if ts > 0:
            out.append(ts)
    return sorted(set(out))


def summarize(times, since=None, threshold=90.0):
    z = [t for t in times if since is None or t >= since]
    if len(z) < 2:
        return dict(points=len(z), span_s=0.0, max_step_s=0.0,
                    gaps_ge_threshold=0, gap_s=0.0, gap_pct=0.0,
                    first=None, last=None, gaps=[])
    gaps = []
    steps = []
    for a, b in zip(z, z[1:]):
        step = b - a
        steps.append(step)
        if step >= threshold:
            gaps.append(dict(seconds=round(step, 1),
                             after=dt.datetime.fromtimestamp(
                                 a, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                             before=dt.datetime.fromtimestamp(
                                 b, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')))
    span = z[-1] - z[0]
    gap_s = sum(x['seconds'] for x in gaps)
    return dict(
        points=len(z), span_s=round(span, 1),
        max_step_s=round(max(steps), 1),
        gaps_ge_threshold=len(gaps), gap_s=round(gap_s, 1),
        gap_pct=round((gap_s / span * 100.0) if span else 0.0, 2),
        first=dt.datetime.fromtimestamp(z[0], dt.timezone.utc).strftime(
            '%Y-%m-%dT%H:%M:%SZ'),
        last=dt.datetime.fromtimestamp(z[-1], dt.timezone.utc).strftime(
            '%Y-%m-%dT%H:%M:%SZ'),
        gaps=gaps,
    )


def normalize_arms(start):
    arms = start.get('arms') or {}
    if isinstance(arms, list):
        first = start.get('since_utc') or start.get('common_start_utc')
        return {name: {'first_nonzero_quotes_utc': first} for name in arms}
    return arms


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--start-file', default='data/forward_h12/start.json')
    ap.add_argument('--heartbeat-dir', default='data/forward_h12/heartbeats')
    ap.add_argument('--since', default=None,
                    help='ISO UTC override; default is each official first quote')
    ap.add_argument('--threshold', type=float, default=90.0)
    ap.add_argument('--json', default=None)
    args = ap.parse_args(argv)

    start = json.load(open(args.start_file))
    arms = normalize_arms(start)
    payload = dict(threshold_s=args.threshold,
                   since_override=args.since,
                   note=('Heartbeat coverage starts when the archive begins; '
                         'coverage_from is the first observed heartbeat.'),
                   arms={})
    print(f'{"arm":34}{"points":>8}{"span_h":>8}{"max_s":>8}'
          f'{"gaps":>6}{"gap_s":>8}{"gap%":>7}')
    for name in sorted(arms):
        path = os.path.join(args.heartbeat_dir, name + '.jsonl')
        if not os.path.exists(path):
            continue
        times = load_times(path)
        first = arms[name].get('first_nonzero_quotes_utc')
        since = parse_utc(args.since) if args.since else (
            parse_utc(first) if first else None)
        rec = summarize(times, since=since, threshold=args.threshold)
        rec['coverage_from'] = rec['first']
        rec['official_first'] = first
        payload['arms'][name] = rec
        print(f'{name:34}{rec["points"]:8d}{rec["span_s"]/3600:8.2f}'
              f'{rec["max_step_s"]:8.0f}{rec["gaps_ge_threshold"]:6d}'
              f'{rec["gap_s"]:8.0f}{rec["gap_pct"]:7.2f}')
    total_gap = sum(x['gap_s'] for x in payload['arms'].values())
    total_span = sum(x['span_s'] for x in payload['arms'].values())
    payload['total_gap_s'] = round(total_gap, 1)
    payload['total_span_s'] = round(total_span, 1)
    print(f'total gap seconds={total_gap:.0f}  '
          f'weighted_gap_pct={(total_gap/total_span*100 if total_span else 0):.2f}%')
    if args.json:
        json.dump(payload, open(args.json, 'w'), indent=1)
        print('wrote', args.json)


if __name__ == '__main__':
    main()
