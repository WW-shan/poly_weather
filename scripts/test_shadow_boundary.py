#!/usr/bin/env python3
"""Regression: adjacent quote intervals must not both fill one print."""
import io
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shadow
from shadow import process_prints

C = '0xcond'
YES, NO = 'T_yes', 'T_no'


def iv(price, t0, t1, size=25.0, leg='no'):
    return dict(cond=C, leg=leg, price=price, size=size, remaining=size,
                t0=t0, t1=t1)


def state(intervals):
    return dict(cash=0.0, positions={}, intervals=intervals, fills_count=0,
                recent_keys=[], _amap={YES: (C, 'yes'), NO: (C, 'no')})


def test_boundary_print_fills_only_new_interval():
    st = state([iv(0.929, 100, 200), iv(0.929, 200, None)])
    p = dict(side='BUY', asset=YES, price=0.071, size=100.0, ts=200)
    fills = process_prints([p], st, io.StringIO(), now=200)
    assert sum(f['size'] for f in fills) == 25.0, fills
    assert st['positions'][C]['no'] == 25.0, st['positions'][C]
    assert st['intervals'][0]['remaining'] == 25.0
    assert st['intervals'][1]['remaining'] == 0.0


def test_pre_boundary_print_fills_old_interval():
    st = state([iv(0.929, 100, 200), iv(0.929, 200, None)])
    p = dict(side='BUY', asset=YES, price=0.071, size=100.0, ts=199)
    fills = process_prints([p], st, io.StringIO(), now=200)
    assert sum(f['size'] for f in fills) == 25.0, fills
    assert st['intervals'][0]['remaining'] == 0.0
    assert st['intervals'][1]['remaining'] == 25.0


def test_make_quotes_does_not_gate_on_gamma_end_date():
    saved = dict(shadow.CFG)
    now = int(time.time())
    book = dict(cond=C, slug='highest-temperature-in-x-on-october-21-2026',
                yes_bid=0.10, yes_ask=0.12, no_bid=0.88, no_ask=0.90,
                yes_bid_sz=100, no_bid_sz=100, vol24=1000, tick=0.01)
    st = dict(positions={}, _end={C: '1970-01-01T00:00:00Z'})
    try:
        shadow.CFG['min_vol24'] = 0
        shadow.CFG['max_hours_to_end'] = None
        shadow.CFG['min_hours_to_end'] = None
        shadow.CFG['late_size'] = None
        out = shadow.make_quotes({C: book}, {C: (YES, NO)}, {C: 1000},
                                 {}, st, {C: 0.01}, gate=False)
        # gamma endDate is not the CLOB trading cutoff: Hong Kong markets have
        # stayed accepting_orders after this timestamp.  Only the explicit
        # horizon filters may use it.
        assert out, 'CLOB-open market must not be dropped by gamma endDate'
        st['_end'][C] = '2999-01-01T00:00:00Z'
        out = shadow.make_quotes({C: book}, {C: (YES, NO)}, {C: 1000},
                                 {}, st, {C: 0.01}, gate=False)
        assert out, 'control market should still quote'
    finally:
        shadow.CFG.clear()
        shadow.CFG.update(saved)


def test_sweep_ahead_is_not_reused_across_quote_levels():
    saved = dict(shadow.CFG)
    shadow.CFG['queue'] = True
    try:
        st = state([iv(0.90, 100, None, size=20.0, leg='yes'),
                    iv(0.85, 100, None, size=20.0, leg='yes')])
        st['intervals'][0]['ahead'] = 10.0
        st['intervals'][1]['ahead'] = 10.0
        # The 15-share sweep clears 10 ahead of the better quote and fills 5
        # there.  The remaining 5 is spent; the lower quote cannot fill again.
        p = dict(side='SELL', asset=YES, price=0.38, size=15.0, ts=150,
                 wallet='w1')
        fills = process_prints([p], st, io.StringIO(), now=150)
        assert len(fills) == 1, fills
        assert abs(fills[0]['price'] - 0.90) < 1e-9, fills
        assert abs(fills[0]['size'] - 5.0) < 1e-9, fills
        assert st['intervals'][1]['remaining'] == 20.0, st['intervals']
    finally:
        shadow.CFG.clear()
        shadow.CFG.update(saved)


def test_distinct_wallets_same_second_are_separate_sweeps():
    st = state([iv(0.929, 100, None, size=50.0)])
    p1 = dict(side='BUY', asset=YES, price=0.071, size=25.0, ts=150,
              wallet='w1')
    p2 = dict(side='BUY', asset=YES, price=0.071, size=25.0, ts=150,
              wallet='w2')
    fills = process_prints([p1, p2], st, io.StringIO(), now=150)
    assert abs(sum(f['size'] for f in fills) - 50.0) < 1e-9, fills


def test_same_wallet_same_second_is_one_sweep():
    st = state([iv(0.929, 100, None, size=50.0)])
    p1 = dict(side='BUY', asset=YES, price=0.071, size=25.0, ts=150,
              wallet='w1')
    p2 = dict(side='BUY', asset=YES, price=0.071, size=25.0, ts=150,
              wallet='w1')
    fills = process_prints([p1, p2], st, io.StringIO(), now=150)
    # The two rows are one 50-share sweep; its total size is preserved, but it
    # must not be counted as two independent sweeps.
    assert abs(sum(f['size'] for f in fills) - 50.0) < 1e-9, fills


def test_same_wallet_sweep_uses_levels_not_first_row():
    st = state([iv(0.80, 100, None, size=100.0, leg='yes'),
                iv(0.90, 100, None, size=100.0, leg='yes')])
    # Same taker order swept 0.95 then 0.80.  At our 0.90 bid only the volume
    # after the 0.95 print is reachable; the first tape row must not decide the
    # fill.  The old (ts, cond) guard took an arbitrary row.
    p1 = dict(side='SELL', asset=YES, price=0.80, size=10.0, ts=150,
              wallet='w1')
    p2 = dict(side='SELL', asset=YES, price=0.95, size=10.0, ts=150,
              wallet='w1')
    fills = process_prints([p1, p2], st, io.StringIO(), now=150)
    assert len(fills) == 1 and abs(fills[0]['price'] - 0.90) < 1e-9, fills
    assert abs(fills[0]['size'] - 10.0) < 1e-9, fills


def test_same_asset_under_two_conditions_is_one_sweep():
    p1 = dict(side='BUY', asset=YES, cond='cond-a', price=0.071,
              size=25.0, ts=150, wallet='w1')
    p2 = dict(side='BUY', asset=YES, cond='cond-b', price=0.071,
              size=25.0, ts=150, wallet='w1')
    sweeps = shadow.collapse_prints([p1, p2])
    assert len(sweeps) == 1, sweeps
    assert sweeps[0]['total'] == 25.0, sweeps


def test_sell_sweep_hits_highest_bid_first():
    st = state([iv(0.40, 100, None, size=10.0, leg='yes'),
                iv(0.45, 100, None, size=10.0, leg='yes')])
    p = dict(side='SELL', asset=YES, price=0.38, size=10.0, ts=150,
             wallet='w1')
    fills = process_prints([p], st, io.StringIO(), now=150)
    assert len(fills) == 1 and abs(fills[0]['price'] - 0.45) < 1e-9, fills


def test_collapse_prints_refuses_invalid_rows():
    p = dict(side='SELL', asset=YES, cond=C, price=0.5, size=5.0, ts=150,
             wallet='w1')
    for row in (
        dict(p, price=float('nan')),
        dict(p, price=1.2),
        dict(p, size=float('inf')),
        dict(p, size=0),
        dict(p, side='HOLD'),
        dict(p, asset=''),
    ):
        try:
            shadow.collapse_prints([row])
        except ValueError:
            pass
        else:
            raise AssertionError(f'invalid print accepted: {row!r}')
    missing = dict(p)
    missing.pop('ts')
    try:
        shadow.collapse_prints([missing])
    except ValueError:
        pass
    else:
        raise AssertionError('print without ts accepted')


if __name__ == '__main__':
    test_boundary_print_fills_only_new_interval()
    test_pre_boundary_print_fills_old_interval()
    test_make_quotes_does_not_gate_on_gamma_end_date()
    test_sweep_ahead_is_not_reused_across_quote_levels()
    test_distinct_wallets_same_second_are_separate_sweeps()
    test_same_wallet_same_second_is_one_sweep()
    test_same_wallet_sweep_uses_levels_not_first_row()
    test_same_asset_under_two_conditions_is_one_sweep()
    test_sell_sweep_hits_highest_bid_first()
    test_collapse_prints_refuses_invalid_rows()
    print('shadow interval-boundary fills            : OK')
