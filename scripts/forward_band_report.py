#!/usr/bin/env python3
"""Report forward carry P&L by NO price band.

The 120h gate must not hide a composition shift inside one total realized
number.  This tool reads a shadow state directory's events plus the exact
0/1 settlement cache and reports, per band:

  * fill count, bought shares and cost;
  * settlement-only P&L and cents/share for settled conditions, after
    removing shares consumed by MERGE;
  * unresolved cost/shares (never marked or filled with a fake 0/1);
  * merge gain separately, because a MERGE is not settlement edge;
  * event-level concentration of settlement + merge P&L.

Run: python3 scripts/forward_band_report.py \
       data/shadow_h12q200m3c500_8095 data/shadow_h12q200m3c500d100_8095
"""
import argparse
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import carry_gate as cg


NO_BANDS = ((0.80, 0.85, 'NO0.80-0.85'),
            (0.85, 0.90, 'NO0.85-0.90'),
            (0.90, 0.95, 'NO0.90-0.95'),
            (0.95, 1.0000001, 'NO0.95'))
YES_BANDS = ((0.0, 0.10, 'YES<0.10'),
             (0.10, 0.20, 'YES0.10-0.20'),
             (0.20, 1.0000001, 'YES0.20+'))


def price_band(leg, price):
    bands = NO_BANDS if leg == 'no' else YES_BANDS
    for lo, hi, name in bands:
        if lo <= price < hi:
            return name
    return f'{leg.upper()}?'


def blank():
    return dict(fills=0, shares=0.0, buy=0.0, settled_shares=0.0,
                settle_pnl=0.0, unresolved_shares=0.0, unresolved_cost=0.0)


def consume_lots(lots, size):
    """Reduce lots by ``size`` shares proportionally; return cost removed."""
    total = sum(x['shares'] for x in lots)
    if total <= 1e-12 or size <= 0:
        return 0.0
    take = min(size, total)
    removed = 0.0
    for lot in lots:
        frac = lot['shares'] / total
        sh = take * frac
        cost = (lot['cost'] / lot['shares'] * sh) if lot['shares'] > 1e-12 else 0.0
        lot['shares'] -= sh
        lot['cost'] -= cost
        removed += cost
        if lot['shares'] < 1e-9:
            lot['shares'] = 0.0
            lot['cost'] = 0.0
    return removed


def build_report(state_dir, settled, since=None):
    events = cg.load_events(state_dir)
    if since is not None:
        events = cg.events_since(events, since)
    state_path = os.path.join(state_dir, 'state.json')
    try:
        st = json.load(open(state_path, encoding='utf-8'))
    except (OSError, ValueError):
        st = {}
    meta = cg.condition_meta(st)

    bands = collections.defaultdict(blank)
    lots = collections.defaultdict(lambda: {'yes': [], 'no': []})
    events_pnl = collections.defaultdict(float)
    merge_gain = 0.0
    for e in events:
        typ = e.get('ev')
        cond = e.get('cond') or '?'
        event = (meta.get(cond) or {}).get('event') or '?'
        if typ == 'merge':
            gain = float(e.get('gain') or 0.0)
            merge_gain += gain
            events_pnl[event] += gain
            size = float(e.get('size') or 0.0)
            for leg in ('yes', 'no'):
                consume_lots(lots[cond][leg], size)
            continue
        if typ != 'fill':
            continue
        try:
            leg = e.get('leg')
            px = float(e.get('price') or 0.0)
            sz = float(e.get('size') or 0.0)
        except (TypeError, ValueError):
            continue
        band = price_band(leg, px)
        b = bands[band]
        b['fills'] += 1
        b['shares'] += sz
        b['buy'] += sz * px
        lots[cond][leg].append(dict(band=band, shares=sz, cost=sz * px))

    # Settle only the shares still outstanding after MERGE.  Counting all
    # fills would double-pay merged shares and overstate band edge.
    for cond, by_leg in lots.items():
        outcome = settled.get(cond)
        event = (meta.get(cond) or {}).get('event') or '?'
        for leg, leg_lots in by_leg.items():
            for lot in leg_lots:
                if lot['shares'] <= 1e-12:
                    continue
                b = bands[lot['band']]
                if outcome is None:
                    b['unresolved_shares'] += lot['shares']
                    b['unresolved_cost'] += lot['cost']
                    continue
                won = bool(outcome.get(leg))
                pnl = (lot['shares'] if won else 0.0) - lot['cost']
                b['settled_shares'] += lot['shares']
                b['settle_pnl'] += pnl
                events_pnl[event] += pnl

    for b in bands.values():
        b['settle_edge_c'] = ((b['settle_pnl'] / b['settled_shares'] * 100.0)
                              if b['settled_shares'] > 1e-9 else 0.0)
    total_settle = sum(b['settle_pnl'] for b in bands.values())
    total_unresolved = sum(b['unresolved_cost'] for b in bands.values())
    total_shares = sum(b['shares'] for b in bands.values())
    total_buy = sum(b['buy'] for b in bands.values())
    realized = total_settle + merge_gain
    ev_values = sorted(events_pnl.values(), reverse=True)
    top5 = sum(ev_values[:5])
    report = dict(
        state_dir=state_dir,
        since=since,
        fills=sum(b['fills'] for b in bands.values()),
        shares=total_shares,
        buy=total_buy,
        settle_pnl=total_settle,
        merge_gain=merge_gain,
        realized=realized,
        unresolved_cost=total_unresolved,
        bands={k: dict(v) for k, v in sorted(bands.items())},
        events=len(events_pnl),
        positive_events=sum(v > 0 for v in events_pnl.values()),
        negative_events=sum(v < 0 for v in events_pnl.values()),
        top5_event_pnl=top5,
        top5_share=(top5 / realized if realized > 1e-9 else None),
        event_pnl=dict(sorted(events_pnl.items(), key=lambda kv: kv[1],
                              reverse=True)),
    )
    try:
        report['state_realized'] = float(st.get('realized') or 0.0)
    except (TypeError, ValueError):
        report['state_realized'] = 0.0
    report['reconcile_gap'] = report['state_realized'] - report['realized']
    return report


def print_report(r):
    print(f"\n=== {r['state_dir']} ===")
    print(f"fills={r['fills']} shares={r['shares']:,.1f} buy=${r['buy']:,.2f} "
          f"settle=${r['settle_pnl']:+,.2f} merge=${r['merge_gain']:+,.2f} "
          f"fill_settle+merge=${r['realized']:+,.2f} unresolved=${r['unresolved_cost']:,.2f}")
    top5_share = ('n/a' if r['top5_share'] is None
                  else f"{r['top5_share']:.1%}")
    print(f"state realized=${r['state_realized']:+,.2f}  events={r['events']} "
          f"pos={r['positive_events']} neg={r['negative_events']} "
          f"top5=${r['top5_event_pnl']:+,.2f} ({top5_share}) "
          f"reconcile_gap=${r['reconcile_gap']:+,.2f}")
    print(f"{'band':<14}{'fills':>6}{'shares':>10}{'buy$':>11}"
          f"{'settled_sh':>11}{'settle$':>11}{'settle_c':>10}{'unres$':>11}")
    for name, b in r['bands'].items():
        print(f"{name:<14}{b['fills']:>6}{b['shares']:>10,.1f}{b['buy']:>11,.0f}"
              f"{b['settled_shares']:>11,.1f}{b['settle_pnl']:>+11,.2f}"
              f"{b['settle_edge_c']:>+10.2f}{b['unresolved_cost']:>11,.2f}")
    print('note: settle_c is on post-MERGE remaining shares and excludes MERGE gain; '
          'unresolved is cost only, not marked.')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('state_dirs', nargs='+')
    ap.add_argument('--since', default=None,
                    help='ISO UTC start; keep fills/merges at or after this time')
    ap.add_argument('--settled-cache', default='data/settled_cache.json')
    ap.add_argument('--json', default=None)
    a = ap.parse_args(argv)
    settled = json.load(open(a.settled_cache, encoding='utf-8'))
    since = cg.epoch_iso(a.since) if a.since else None
    if a.since and since is None:
        ap.error(f'bad --since: {a.since}')
    reports = [build_report(d, settled, since=since) for d in a.state_dirs]
    for r in reports:
        print_report(r)
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as fh:
            json.dump(reports, fh, indent=2)
            fh.write('\n')
        print(f'\nwrote {a.json}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
