#!/usr/bin/env python3
"""Compare our replay windows with the target's activity windows by date.

Target activity files are named by their END date: ``2026-10-15_24h.jsonl``
covers 2026-10-14T12:00Z..2026-10-15T12:00Z, so it aligns with a replay window
starting 2026-10-14.  The only valid comparison is an exact start-date match;
this tool refuses to align mismatched dates.
"""
import argparse
import datetime as dt
import json
import math
import random
import statistics
import sys


def load_ours(path):
    data = json.load(open(path, encoding='utf-8'))
    rows = data.get('q1_windows') or data.get('windows')
    if not rows:
        raise ValueError(f'{path}: no q1_windows/windows rows')
    out = {}
    for row in rows:
        day = (row.get('date') or row.get('start') or '')[:10]
        if not day:
            raise ValueError(f'{path}: row without date/start: {row!r}')
        out[day] = {
            'realized': float(row['realized']),
            'shares': float(row.get('shares') or row.get('buy_sh') or 0.0),
        }
    return out


def load_target(path):
    data = json.load(open(path, encoding='utf-8'))
    out = {}
    for window in data.get('per_window') or []:
        day = target_start_date(window['path'])
        agg = window['agg']
        out[day] = {'realized': float(agg['total']),
                    'shares': float(agg['buy_sh'])}
    if not out:
        raise ValueError(f'{path}: no per_window rows')
    return out


def target_start_date(path):
    """Map a target activity file name to the replay start date.

    ``2026-10-15_24h.jsonl`` covers 2026-10-14T12:00Z..2026-10-15T12:00Z
    (verified from timestamps).  Its filename date is the window END, so it
    aligns with a replay window starting 2026-10-14, not 2026-10-15.
    """
    end_day = path.rsplit('/', 1)[-1][:10]
    return (dt.datetime.strptime(end_day, '%Y-%m-%d')
            - dt.timedelta(days=1)).strftime('%Y-%m-%d')


def compare(ours, target, days):
    """Return aligned rows; raise if any requested date is missing on a side."""
    days = sorted(days)
    missing_ours = [d for d in days if d not in ours]
    missing_target = [d for d in days if d not in target]
    if missing_ours or missing_target:
        raise ValueError(
            f'date-set mismatch: missing_ours={missing_ours} '
            f'missing_target={missing_target}; refusing to compare')
    rows = []
    for day in days:
        o, t = ours[day], target[day]
        rows.append({
            'date': day,
            'ours_realized': round(o['realized'], 2),
            'ours_shares': round(o['shares'], 1),
            'target_realized': round(t['realized'], 2),
            'target_shares': round(t['shares'], 1),
            'ours_edge_c': round(o['realized'] / o['shares'] * 100, 2) if o['shares'] else 0.0,
            'target_edge_c': round(t['realized'] / t['shares'] * 100, 2) if t['shares'] else 0.0,
        })
    op = sum(r['ours_realized'] for r in rows)
    tp = sum(r['target_realized'] for r in rows)
    os_ = sum(r['ours_shares'] for r in rows)
    ts = sum(r['target_shares'] for r in rows)
    diffs = [r['ours_realized'] - r['target_realized'] for r in rows]
    paired = paired_stats(diffs)
    return {
        'days': days,
        'rows': rows,
        'totals': {
            'ours_realized': round(op, 2),
            'ours_shares': round(os_, 1),
            'ours_edge_c': round(op / os_ * 100, 2) if os_ else 0.0,
            'target_realized': round(tp, 2),
            'target_shares': round(ts, 1),
            'target_edge_c': round(tp / ts * 100, 2) if ts else 0.0,
            'ours_absolute_ratio': round(op / tp, 4) if tp else None,
        },
        'paired_daily': paired,
    }


def paired_stats(diffs, sims=20000, seed=20261024):
    """Day-level paired difference (ours - target) and a bootstrap interval.

    Seven days are too few for a stable superiority claim.  Bootstrapping
    days (not fills) preserves the paired design and shows how much of the
    aggregate gap is one-day concentration.
    """
    vals = [float(x) for x in diffs]
    n = len(vals)
    if not n:
        return dict(n=0, mean=None, sd=None, t=None, ours_larger_days=0,
                    bootstrap_p05=None, bootstrap_p50=None,
                    bootstrap_p95=None, prob_positive=None)
    mean = statistics.mean(vals)
    sd = statistics.stdev(vals) if n > 1 else 0.0
    t = (mean / (sd / math.sqrt(n))) if sd > 0 else None
    rng = random.Random(seed)
    boot = sorted(sum(rng.choice(vals) for _ in range(n)) for _ in range(sims))

    def q(p):
        return boot[min(len(boot) - 1, int(p * (len(boot) - 1)))]

    return dict(
        n=n,
        mean=round(mean, 2),
        sd=round(sd, 2),
        t=round(t, 3) if t is not None else None,
        ours_larger_days=sum(x > 0 for x in vals),
        bootstrap_p05=round(q(.05), 2),
        bootstrap_p50=round(q(.50), 2),
        bootstrap_p95=round(q(.95), 2),
        prob_positive=round(sum(x > 0 for x in boot) / len(boot), 4),
    )


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--ours', required=True,
                    help='JSON with q1_windows/windows rows (date, realized, shares)')
    ap.add_argument('--target',
                    default='data/snapshots/target_activity_econ_all_2026-10-23.json')
    ap.add_argument('--days', default=None,
                    help='comma-separated YYYY-MM-DD; default is exact intersection')
    ap.add_argument('--json-out', default=None)
    a = ap.parse_args(argv)
    ours, target = load_ours(a.ours), load_target(a.target)
    days = a.days.split(',') if a.days else sorted(set(ours) & set(target))
    try:
        result = compare(ours, target, days)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    print('date        ours$     tgt$   ours_sh   tgt_sh   ours_c  tgt_c  ratio')
    for r in result['rows']:
        ratio = r['ours_realized'] / r['target_realized'] if r['target_realized'] else 0.0
        print(f"{r['date']} {r['ours_realized']:9,.2f} {r['target_realized']:8,.2f} "
              f"{r['ours_shares']:9,.1f} {r['target_shares']:8,.1f} "
              f"{r['ours_edge_c']:7.2f} {r['target_edge_c']:6.2f} {ratio:6.3f}")
    t = result['totals']
    print(f"TOTAL      {t['ours_realized']:9,.2f} {t['target_realized']:8,.2f} "
          f"{t['ours_shares']:9,.1f} {t['target_shares']:8,.1f} "
          f"{t['ours_edge_c']:7.2f} {t['target_edge_c']:6.2f} "
          f"{t['ours_absolute_ratio'] or 0:6.3f}")
    p = result['paired_daily']
    print(f"PAIRED daily diff: mean {p['mean']:+,.2f} sd {p['sd']:,.2f} "
          f"t {p['t']} ours_larger {p['ours_larger_days']}/{p['n']} "
          f"bootstrap95 [{p['bootstrap_p05']:+,.2f}, {p['bootstrap_p95']:+,.2f}] "
          f"P(>0) {p['prob_positive']:.1%}")
    if a.json_out:
        with open(a.json_out, 'w', encoding='utf-8') as fh:
            json.dump(result, fh, indent=2, ensure_ascii=False)
            fh.write('\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
