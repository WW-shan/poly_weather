#!/usr/bin/env python3
"""A/B the low-band NO carry with target-style passive pair completion.

The target's long-horizon pair lock is concentrated in YES 0.05-0.20 while
holding NO 0.80-0.85.  The combined desk already quotes the low band, but its
YES hedge normally rests at the touch and often never trades.  This replay
isolates three execution modes on the same tape and strict 0/1 settlements:

  none     NO-only initiation, no opposite-leg quote
  passive  hedge YES at the highest price that still locks min_edge
  at-cap   lift the hedge to the highest maker price below the YES ask that
           still locks min_edge (still post-only; no taker leg)

It is a research script: no arm, state, or live order is touched.
"""
import argparse
import json
import os
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import fill_model as fm
import pair_shadow_replay as psr
import shadow


VARIANTS = (
    ('none', dict(hedge_yes=False, pair_at_cap=False)),
    ('passive_85', dict(hedge_yes=True, hedge_yes_max_no=0.85,
                        pair_at_cap=False)),
    ('passive_85_3c', dict(hedge_yes=True, hedge_yes_max_no=0.85,
                           pair_at_cap=False,
                           pair_complete_min_edge=0.03)),
    ('passive_85_2c', dict(hedge_yes=True, hedge_yes_max_no=0.85,
                           pair_at_cap=False,
                           pair_complete_min_edge=0.02)),
    ('single_leg', dict(hedge_yes=False, pair_at_cap=False,
                        allow_single_leg_init=True)),
    ('single_leg_hedge', dict(hedge_yes=True, hedge_yes_max_no=0.85,
                              pair_at_cap=False,
                              allow_single_leg_init=True)),
    ('at_cap_85', dict(hedge_yes=True, hedge_yes_max_no=0.85,
                       pair_at_cap=True)),
    ('at_cap_85_3c', dict(hedge_yes=True, hedge_yes_max_no=0.85,
                          pair_at_cap=True, pair_complete_min_edge=0.03)),
    ('at_cap_85_2c', dict(hedge_yes=True, hedge_yes_max_no=0.85,
                          pair_at_cap=True, pair_complete_min_edge=0.02)),
    ('at_cap_85_1c', dict(hedge_yes=True, hedge_yes_max_no=0.85,
                          pair_at_cap=True, pair_complete_min_edge=0.01)),
    ('single_leg_atcap_3c', dict(
        hedge_yes=True, hedge_yes_max_no=0.85, pair_at_cap=True,
        pair_complete_min_edge=0.03, allow_single_leg_init=True)),
    ('at_cap_90', dict(hedge_yes=True, hedge_yes_max_no=0.90,
                       pair_at_cap=True)),
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', required=True)
    ap.add_argument('--end', required=True)
    ap.add_argument('--settle-cutoff', default='2026-10-27T12:00:00Z')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()

    start, end = psr.epoch(a.start), psr.epoch(a.end)
    cutoff = psr.epoch(a.settle_cutoff)
    tok, vol, tick, ends, keep = psr.load_meta('highest')
    books = psr.load_books(start, end, keep)
    amap = fm.asset_map()
    prints = psr.load_prints(start, end, keep, amap)
    pyes = psr.load_pyes(start, end, keep)
    print(f'window {a.start} .. {a.end}: {len(books):,} books, '
          f'{len(prints):,} prints, {len(keep):,} conds', flush=True)
    if not books or not prints:
        raise SystemExit('no tape coverage')

    common = dict(
        size=150.0, exposure=7500.0, pair_cap=0.98, min_edge=0.03,
        improve=0, pyes=pyes, gate=True, min_leg=0.80, max_leg=0.85,
        max_yes_mid=0.70, min_yes_mid=1.0,
        fav_size=150.0, fav_size_min=0.80,
        premium_size=None, premium_size_min=None,
        max_no_spread=0.04, stable_3h=None,
        max_touch_depth=100.0, nontoxic=False,
        exclude_threshold=False, ladder=3, ladder_budget=True,
        max_event=500.0, max_quotes=300,
        hedge_yes=False, no_pair_completion=False,
        complete_naked=False, queue=True, queue_mult=1.0, sticky=True,
        settle_cutoff=cutoff, min_hours_to_end=24.0,
        max_hours_to_end=48.0, cycle=30, book_age=300.0,
        print_dedup=True)

    results = {}
    for name, override in VARIANTS:
        kwargs = dict(common)
        kwargs.update(override)
        print(f'\n== {name} ==', flush=True)
        s = psr.simulate(tok, vol, tick, ends, prints, books, amap,
                         start, end, **kwargs)
        keep_keys = (
            'fills', 'buy_cost', 'buy_sh', 'no_usd', 'merged', 'merge_pnl',
            'settle_pnl', 'realized_total', 'realized_roi', 'closed_cost',
            'max_inv', 'max_event_inv', 'pc_med', 'event_pnl')
        results[name] = {k: s.get(k) for k in keep_keys if k in s}
        fl = s.get('fill_log') or []
        results[name].update(
            yes_fills=sum(1 for f in fl if f.get('leg') == 'yes'),
            no_fills=sum(1 for f in fl if f.get('leg') == 'no'),
            yes_shares=sum(float(f.get('size') or 0) for f in fl
                           if f.get('leg') == 'yes'),
            no_shares=sum(float(f.get('size') or 0) for f in fl
                          if f.get('leg') == 'no'))
        r = results[name]
        print(f'fills={r["fills"]:,} buy=${r["buy_cost"]:,.0f} '
              f'sh={r["buy_sh"]:,.1f} merged={r["merged"]:,.1f} '
              f'YES={r["yes_fills"]}/{r["yes_shares"]:.1f} '
              f'NO={r["no_fills"]}/{r["no_shares"]:.1f} '
              f'merge=${r["merge_pnl"]:,.2f} settle=${r["settle_pnl"]:,.2f} '
              f'total=${r["realized_total"]:,.2f} '
              f'edge={r["realized_total"]/r["buy_sh"]*100:+.2f}c '
              f'maxinv=${r["max_inv"]:,.0f}', flush=True)

    payload = dict(start=a.start, end=a.end, settle_cutoff=a.settle_cutoff,
                   variants=results)
    with open(a.out, 'w') as fh:
        json.dump(payload, fh, indent=1)
    print('wrote', a.out)


if __name__ == '__main__':
    main()
