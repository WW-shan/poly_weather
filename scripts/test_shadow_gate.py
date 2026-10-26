#!/usr/bin/env python3
"""Offline regression for shadow's gate switches (C1 step 2, §94).

Pins:
  * GATE (default): a market NOT in pys is never quoted — the weather desks
    must stay weather-only even though crypto books now sit in their tape files.
  * gate=False (--no-weather-gate): the same market IS quoted, symmetric
    (p_yes=None -> quote_engine allows both legs by default).
  * exclude_cities still filters by slug.
  * asset_map over the non-weather universe resolves its tokens (fill replay).

Run: python3 scripts/test_shadow_gate.py
"""
import io, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shadow as sh
from fill_model import asset_map

COND = '0xnonweather'


def mk_books(slug):
    return {COND: dict(slug=slug, tick=0.01, yes_bid=0.38, yes_ask=0.42,
                       no_bid=0.57, no_ask=0.61, yes_bid_sz=100, no_bid_sz=100)}


def main():
    books = mk_books('bitcoin-above-82k-on-october-21-2026')
    tok = {COND: ('ytok', 'ntok')}
    vol = {COND: 20000}
    st = dict(positions={})
    saved = dict(sh.CFG)

    out = sh.make_quotes(books, tok, vol, {}, st, gate=True)
    assert out == [], "gated desk must skip markets without p_yes"
    print("gate=True : non-weather market skipped      : OK")

    out = sh.make_quotes(books, tok, vol, {}, st, gate=False)
    assert len(out) == 1, out
    score, cond, yo, no = out[0]                    # score = edge * sqrt(vol+100)
    assert cond == COND and yo and no, out
    assert yo['price'] == 0.39 and no['price'] == 0.58, (yo['price'], no['price'])
    assert yo['size'] == 20 and no['size'] == 20, (yo['size'], no['size'])
    assert abs((1 - yo['price'] - no['price']) - 0.03) < 1e-9
    print("gate=False: symmetric quote at 1-tick     : OK")

    # even WITH a p_yes present, the weather desk logic still applies under gate
    out = sh.make_quotes(books, tok, vol, {COND: 0.5}, st, gate=True)
    assert len(out) == 1
    print("gate=True : weather market quoted normally : OK")

    sh.CFG['exclude_cities'] = {'nyc'}
    books2 = mk_books('highest-temperature-in-nyc-on-october-17-2026-28c')
    out = sh.make_quotes(books2, tok, vol, {COND: 0.5}, st, gate=True)
    assert out == [], "excluded city must not be quoted"
    print("exclude_cities filter                      : OK")
    # target-address size test: CFG['size'] caps both legs at 5 shares
    sh.CFG['size'] = 5
    out = sh.make_quotes(books, tok, vol, {COND: 0.5}, st, gate=True)
    assert len(out) == 1, out
    _s, _c, yo, no = out[0]
    assert yo['size'] == 5 and no['size'] == 5, (yo['size'], no['size'])
    sh.CFG['size'] = saved['size']
    print("size=5 caps both legs                      : OK")

    # A depth filter may only drop quotes that join the recorded touch.  It
    # must not silently disable the engine when the filter is off, and it must
    # keep an improve-above-touch quote whose queue is genuinely empty.
    sh.CFG['improve'] = 0
    sh.CFG['max_touch_depth'] = 50
    out = sh.make_quotes(books, tok, vol, {COND: 0.5}, st, gate=True)
    assert out == [], "depth 100 above cap 50 must not quote a touch join"
    sh.CFG['max_touch_depth'] = 150
    out = sh.make_quotes(books, tok, vol, {COND: 0.5}, st, gate=True)
    assert len(out) == 1, out
    sh.CFG['improve'] = saved['improve']
    sh.CFG.pop('max_touch_depth', None)
    print("max_touch_depth join filter               : OK")

    # size_map (reward-size): fixed size survives the inventory rebalance
    sh.CFG['size_map'] = {COND: 100}
    st2 = dict(positions={COND: dict(yes=500.0, no=0.0, yes_cost=150.0, no_cost=0.0,
                                     end='2026-10-18T12:00:00Z')})
    out = sh.make_quotes(mk_books('x'), tok, vol, {COND: 0.5}, st2, gate=True)
    assert len(out) == 1, out
    _s, _c, yo, no = out[0]
    assert yo is None or yo['size'] == 100, "fixed size must not halve on the long leg"
    assert no is None or no['size'] == 100, "fixed size must not halve on the rebalanced leg"
    # Pair-completion must not shrink a reward-size quote below rew_min.
    # p=0.01 blocks the Yes leg by the value gate; holding a small No leg
    # would otherwise trigger pair completion and size Yes to 5 shares.
    sh.CFG['value_gate'] = True
    st3 = dict(positions={COND: dict(yes=0.0, no=5.0, yes_cost=0.0, no_cost=2.5,
                                     end='2026-10-19T12:00:00Z')})
    out = sh.make_quotes(mk_books('x'), tok, vol, {COND: 0.01}, st3, gate=True)
    assert len(out) == 1, out
    _s, _c, yo, no = out[0]
    assert yo is None or yo['size'] == 100, "pair completion shrank fixed Yes size"
    assert no is None or no['size'] == 100, "pair completion shrank fixed No size"
    sh.CFG.pop('size_map', None)
    sh.CFG.pop('value_gate', None)
    print("size_map survives rebalance                : OK")

    # reward-size mode must not quote markets outside the active size_map:
    # a newly-listed reward pool can otherwise be quoted at the default size
    # until the hourly map refresh.
    sh.CFG['size_map'] = {COND: 100}
    sh.CFG['reward_size_only'] = True
    out = sh.make_quotes(mk_books('x'), tok, vol, {COND: 0.5}, st, gate=True)
    assert len(out) == 1, out
    sh.CFG['size_map'] = {'other': 100}
    out = sh.make_quotes(mk_books('x'), tok, vol, {COND: 0.5}, st, gate=True)
    assert out == [], out
    sh.CFG.pop('size_map', None)
    sh.CFG.pop('reward_size_only', None)
    print("reward-size only quotes active pools       : OK")

    # C6 knobs: contested band filters on p_yes; min_edge tightens the quote rule
    sh.CFG.clear(); sh.CFG.update(saved)
    sh.CFG['contested_band'] = (0.15, 0.85)
    out = sh.make_quotes(mk_books('x'), tok, vol, {COND: 0.5}, st, gate=True)
    assert len(out) == 1, "p=0.5 inside band must quote"
    out = sh.make_quotes(mk_books('x'), tok, vol, {COND: 0.95}, st, gate=True)
    assert out == [], "p=0.95 outside band must not quote"
    print("contested_band filter                      : OK")
    sh.CFG.clear(); sh.CFG.update(saved)
    out = sh.make_quotes(mk_books('x'), tok, vol, {COND: 0.5}, st, gate=True)
    assert len(out) == 1, "min_edge=0.02: edge 0.03 still quotes"
    sh.CFG['min_edge'] = 0.04          # engine gives up the 1-tick improvement to keep
    out = sh.make_quotes(mk_books('x'), tok, vol, {COND: 0.5}, st, gate=True)   # edge >= 4%
    assert len(out) == 1 and out[0][2]['price'] == 0.38, out  # quote AT the touch, no improve
    sh.CFG.clear(); sh.CFG.update(saved)
    print("min_edge override                          : OK")

    import rewards_yield as ry
    saved_meta = ry.load_reward_meta
    ry.load_reward_meta = lambda: {
        'a': dict(active=True, daily=5, rew_min=20),
        'b': dict(active=True, daily=5, rew_min=500),
        'c': dict(active=False, daily=5, rew_min=20)}
    m = sh.build_size_map(100)
    assert m == {'a': 20}, m
    ry.load_reward_meta = saved_meta
    print("build_size_map: range + active filter    : OK")

    # The reward arm's size_map must refresh on a short cadence: rewardsMinSize
    # changes intraday (2026-10-19: Milan 20C went 20 -> 100 and the 40-cycle /
    # ~60min refresh left size-20 quotes below the new cutoff).  Pin the
    # cadence at <= 10 cycles (~15min) so a drift window cannot reopen silently.
    import inspect as _inspect
    src = _inspect.getsource(sh.main)
    # The refresh must be unconditional (every cycle): a new gamma payload can
    # change rewardsMinSize at any time, and even a 10-cycle window left size-20
    # quotes below a raised cutoff (2026-10-20 00:51, Singapore/Wuhan).
    assert "if CFG.get('reward_size_max'):" in src, src
    assert "if CFG.get('reward_size_max') and st['cycle'] %" not in src, src
    print("reward size_map refreshed every cycle    : OK")

    saved_uni = sh.UNI_FILE
    sh.UNI_FILE = 'data/tape/nonweather_universe.json'
    assert sh.amap_paths()[0] == 'data/tape/nonweather_universe.json', sh.amap_paths()
    sh.UNI_FILE = saved_uni
    print("amap_paths includes the arm's universe     : OK")

    amap = asset_map(('data/tape/nonweather_universe.json',))
    uni = __import__('json').load(open('data/tape/nonweather_universe.json'))
    r = uni[0]
    assert amap.get(r['yes']) == (r['conditionId'], 'yes')
    assert amap.get(r['no']) == (r['conditionId'], 'no')
    print("asset_map over non-weather universe        : OK")

    saved_cfg = dict(sh.CFG)
    sh.CFG['max_exposure'] = 100.0
    st = dict(cash=0.0, fills_count=0, positions={},
              intervals=[dict(cond='c1', leg='yes', price=0.5,
                                            size=300.0, remaining=300.0, t0=0, t1=None)],
              _amap={'y1': ('c1', 'yes')})
    ev = io.StringIO()
    fills = sh.process_prints([dict(ts=1, side='SELL', asset='y1', price=0.5, size=300.0)],
                              st, ev, now=2)
    assert len(fills) == 1 and fills[0]['size'] == 200.0, fills
    assert abs(st['positions']['c1']['yes_cost'] - 100.0) < 1e-9
    assert st['intervals'][0]['remaining'] == 100.0
    st = dict(cash=0.0, fills_count=0,
              positions={'c2': dict(yes=180.0, no=0.0, yes_cost=90.0, no_cost=0.0)},
              intervals=[dict(cond='c2', leg='yes', price=0.5, size=100.0,
                              remaining=100.0, t0=0, t1=None)],
              _amap={'y2': ('c2', 'yes')})
    fills = sh.process_prints([dict(ts=1, side='SELL', asset='y2', price=0.5, size=100.0)],
                              st, io.StringIO(), now=2)
    assert len(fills) == 1 and fills[0]['size'] == 20.0, fills
    assert abs(st['positions']['c2']['yes_cost'] - 100.0) < 1e-9
    sh.CFG.clear(); sh.CFG.update(saved_cfg)
    print("max_exposure enforced on late fills        : OK")

    sh.CFG['max_exposure'] = 1e9
    st = dict(cash=0.0, fills_count=0, positions={},
              intervals=[dict(cond='c1', leg='yes', price=0.5, size=10.0,
                              remaining=10.0, t0=0, t1=None)],
              _amap={'y1': ('c1', 'yes')}, processed_prints=[])
    p = dict(ts=1, side='SELL', asset='y1', price=0.5, size=10.0)
    f1 = sh.process_prints([p], st, io.StringIO(), now=2)
    f2 = sh.process_prints([p], st, io.StringIO(), now=3)
    assert len(f1) == 1 and len(f2) == 0, (f1, f2)
    print("processed_prints: same print once only     : OK")
    old = dict(p, ts=1)
    f3 = sh.process_prints([old], st, io.StringIO(), now=10000)
    assert f3 == [], f3
    print("old-print age gate                         : OK")

    # A legacy (ts, cond) key is only a wildcard up to the migration cutoff.
    # A distinct wallet at a later second must still be processed; otherwise a
    # migrated state silently drops independent same-condition prints forever.
    st = dict(cash=0.0, fills_count=0, positions={},
              intervals=[dict(cond='c1', leg='yes', price=0.5, size=10.0,
                              remaining=10.0, t0=0, t1=None)],
              _amap={'y1': ('c1', 'yes')},
              processed_prints=[[2, 'c1']],
              legacy_processed_until=1)
    p2 = dict(ts=2, side='SELL', asset='y1', price=0.5, size=10.0,
              wallet='0xnewwallet')
    f4 = sh.process_prints([p2], st, io.StringIO(), now=3)
    assert len(f4) == 1 and f4[0]['size'] == 10.0, f4
    print("legacy key cutoff preserves new prints     : OK")

    # Trimming must keep the newest print identities, not an arbitrary set
    # subset.  Dropping a recent key would let a late duplicate book again.
    keys = [(i, 'c') for i in range(20005)]
    kept = sh._recent_print_keys(keys, 20000)
    assert len(kept) == 20000
    assert kept[-1] == (20004, 'c')
    assert (0, 'c') not in kept
    unsorted = [(5, 'c'), (1, 'c'), (9, 'c')]
    assert sh._recent_print_keys(unsorted, 2) == [(5, 'c'), (9, 'c')]
    print("processed_prints trims newest by ts        : OK")
    print("ALL SHADOW_GATE TESTS PASSED")


if __name__ == '__main__':
    main()
