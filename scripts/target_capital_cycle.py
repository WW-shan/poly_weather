#!/usr/bin/env python3
"""Estimate the target desk's intraday cash float from full activity windows.

The target buys about $20K/day, but MERGE/CONVERSION/REDEEM recycle most of
that cash.  This tool replays each contiguous window's cash flow and reports
the peak cumulative net outflow, which is the cash float a window needs before
its own structural exits arrive.  It is a cash-flow measure, not a P&L or a
capital-return calculation.

Run:
  python3 scripts/target_capital_cycle.py
  python3 scripts/target_capital_cycle.py --json out.json
"""
import argparse
import glob
import json
import os
import statistics


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def fnum(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def window_stats(path):
    rows = []
    for line in open(path):
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    rows = [r for r in rows if r.get('timestamp') is not None]
    if not rows:
        return None
    rows.sort(key=lambda r: int(r['timestamp']))
    span_h = (int(rows[-1]['timestamp']) - int(rows[0]['timestamp'])) / 3600.0
    flow = 0.0
    min_flow = 0.0
    buys = sells = merge = conversion = redeem = inflow = 0.0
    for row in rows:
        typ, usd = row.get('type'), fnum(row.get('usdcSize'))
        if typ == 'TRADE' and row.get('side') == 'BUY':
            flow -= usd
            buys += usd
        elif typ == 'TRADE' and row.get('side') == 'SELL':
            flow += usd
            sells += usd
            inflow += usd
        elif typ == 'MERGE':
            flow += usd
            merge += usd
            inflow += usd
        elif typ == 'CONVERSION':
            flow += usd
            conversion += usd
            inflow += usd
        elif typ == 'REDEEM':
            flow += usd
            redeem += usd
            inflow += usd
        min_flow = min(min_flow, flow)
    return dict(window=os.path.basename(path), span_h=span_h,
                buys=buys, sells=sells, merge=merge, conversion=conversion,
                redeem=redeem, inflow=inflow, peak_net_out=-min_flow,
                end_net=flow)


def q(values, p):
    values = sorted(values)
    if not values:
        return 0.0
    return values[min(len(values) - 1, int(p * len(values)))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', default='data/activity_windows/*_24h.jsonl')
    ap.add_argument('--min-hours', type=float, default=20.0)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    rows = []
    for path in sorted(glob.glob(a.glob)):
        stats = window_stats(path)
        if stats and stats['span_h'] >= a.min_hours:
            rows.append(stats)
    if not rows:
        raise SystemExit('no full windows found')
    print(f'target cash cycle: {len(rows)} windows >= {a.min_hours:g}h')
    print(f'{"window":26} {"buy$":>9} {"inflow$":>9} {"peak_out$":>10} {"end_net$":>9}')
    for r in rows:
        print(f'{r["window"]:26} {r["buys"]:9,.0f} {r["inflow"]:9,.0f} '
              f'{r["peak_net_out"]:10,.0f} {r["end_net"]:+9,.0f}')
    peak = [r['peak_net_out'] for r in rows]
    buys = [r['buys'] for r in rows]
    inflow = [r['inflow'] for r in rows]
    print('\nsummary')
    print(f'  buys/day median ${statistics.median(buys):,.0f}  '
          f'p90 ${q(buys, .9):,.0f}')
    print(f'  structural inflow/day median ${statistics.median(inflow):,.0f}  '
          f'p90 ${q(inflow, .9):,.0f}')
    print(f'  peak net outflow median ${statistics.median(peak):,.0f}  '
          f'p90 ${q(peak, .9):,.0f}  max ${max(peak):,.0f}')
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(dict(windows=rows,
                           buys_median=statistics.median(buys),
                           buys_p90=q(buys, .9),
                           inflow_median=statistics.median(inflow),
                           inflow_p90=q(inflow, .9),
                           peak_median=statistics.median(peak),
                           peak_p90=q(peak, .9),
                           peak_max=max(peak)), fh, indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
