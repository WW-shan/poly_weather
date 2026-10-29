#!/usr/bin/env python3
"""Regression tests for the mark-to-market equity curve (FINDINGS §67).

The curve is state-anchored: the sample series must unwind the live state
through the event log, value each cond at the last recorded book, and expose
(rather than hide) positions whose mark rests on a stale snapshot.  The
synthetic case below is built so every number can be recomputed by hand.

Run: python3 scripts/test_equity_curve.py
"""
import os, sys, json, tempfile, shutil, csv as csvmod
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import equity_curve as ec

T0 = 1000
# state is the RIGHT EDGE (now); events unwind it backwards.
STATE = dict(
    started=T0, cash=100.2, realized=5.1,
    positions={'0xA': dict(yes=11.0, no=3.0, yes_cost=4.4, no_cost=1.8),
               '0xB': dict(yes=0.0, no=4.0, no_cost=2.4),
               '0xC': dict(yes=2.0, no=0.0, yes_cost=1.0)},
    eq_mkt=0.0, eq_wx=0.0)
EVENTS = [
    dict(ev='fill', ts=1100, cond='0xA', leg='yes', price=0.40, size=2.0),
    dict(ev='fill', ts=1150, cond='0xB', leg='no',  price=0.60, size=2.0),
    dict(ev='merge', ts=1200, cond='0xA', size=1.0, yes_avg=0.40, no_avg=0.60, gain=0.05),
]
# 0xA: book at 900, mid .4/.6  0xB: first book only at 1150 (mid .3/.7)  0xC: no book
BOOKS = [
    dict(ts=900,  cond='0xA', yes_bid=0.3, yes_ask=0.5, no_bid=0.5, no_ask=0.7),
    dict(ts=1150, cond='0xB', yes_bid=0.2, yes_ask=0.4, no_bid=0.6, no_ask=0.8),
]


def approx(x, y, tol=1e-6):
    return abs(x - y) < tol


def test_complete_flatten():
    """complete buys the missing leg; flatten sells a residual and books P&L."""
    d = tempfile.mkdtemp(prefix='equity_complete_')
    try:
        arm = os.path.join(d, 'arm')
        os.makedirs(arm)
        state = dict(started=1000, cash=100.3, realized=1.3, positions={})
        events = [
            dict(ev='fill', ts=1100, cond='0xD', leg='yes', price=0.40, size=5.0),
            dict(ev='complete', ts=1150, cond='0xD', leg='no', price=0.50, size=5.0),
            dict(ev='merge', ts=1160, cond='0xD', size=5.0, gain=0.5),
            dict(ev='fill', ts=1200, cond='0xE', leg='no', price=0.60, size=4.0),
            dict(ev='flatten', ts=1250, cond='0xE', leg='no', price=0.55,
                 size=4.0, avg=0.60, pnl=-0.2),
        ]
        json.dump(state, open(os.path.join(arm, 'state.json'), 'w'))
        with open(os.path.join(arm, 'events.jsonl'), 'w') as fh:
            for e in events:
                fh.write(json.dumps(e) + '\n')
        ev = ec.load_events(arm)
        assert [e['ev'] for e in ev] == ['fill', 'complete', 'merge', 'fill', 'flatten']
        s = ec.build_series(state, ev, {}, t_from=1000, t_to=1300, grid=50,
                            max_stale=300)
        by = {x['ts']: x for x in s}
        assert approx(by[1000]['cash'], 100.0) and approx(by[1000]['realized'], 1.0)
        assert approx(by[1150]['cash'], 95.5), by[1150]['cash']
        assert approx(by[1160]['cash'], 100.5) and approx(by[1160]['realized'], 1.5)
        assert approx(by[1300]['cash'], 100.3) and approx(by[1300]['realized'], 1.3)
        print("complete/flatten state anchoring   : OK")
    finally:
        shutil.rmtree(d)


def test_load_state_rejects_duplicate_keys(tmp_path):
    (tmp_path / 'state.json').write_text(
        '{"cash": 0, "positions": {}, "positions": {}}')
    with pytest.raises(ValueError):
        ec.load_state(str(tmp_path))


def test_load_events_rejects_bad_jsonl(tmp_path):
    (tmp_path / 'events.jsonl').write_text('{"ev": "fill"}\nnot-json\n')
    with pytest.raises(ValueError):
        ec.load_events(str(tmp_path))


def test_book_index_rejects_duplicate_condition_ts(tmp_path):
    path = tmp_path / 'books.jsonl'
    row = dict(cond='c1', ts=1, yes_bid=0.4, yes_ask=0.5,
               no_bid=0.5, no_ask=0.6)
    path.write_text(json.dumps(row) + '\n' + json.dumps(row) + '\n')
    with pytest.raises(ValueError):
        ec.load_book_index(str(path))


def test_book_index_applies_tombstone_and_never_reuses_old_quote(tmp_path):
    path = tmp_path / 'books.jsonl'
    side = tmp_path / 'books_empty.jsonl'
    rows = [
        dict(cond='c1', ts=100, yes_bid=0.4, yes_ask=0.5,
             no_bid=0.5, no_ask=0.6),
        dict(cond='c1', ts=300, yes_bid=0.6, yes_ask=0.8,
             no_bid=0.2, no_ask=0.4),
    ]
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    side.write_text(json.dumps(dict(cond='c1', ts=200, empty=True)) + '\n')

    idx = ec.load_book_index(str(path))
    assert ec.mark_at(idx, 'c1', 150, 300)[-1] is False
    tomb = ec.mark_at(idx, 'c1', 250, 300)
    assert approx(tomb[0], 0.5) and approx(tomb[1], 0.5)
    assert tomb[4] == 50 and tomb[5] is True and tomb[6] is True
    fresh = ec.mark_at(idx, 'c1', 350, 300)
    assert approx(fresh[0], 0.7) and approx(fresh[1], 0.3)
    assert fresh[5] is False and fresh[6] is False


def main():
    d = tempfile.mkdtemp(prefix='equity_curve_test_')
    try:
        arm = os.path.join(d, 'arm')
        os.makedirs(arm)
        json.dump(STATE, open(os.path.join(arm, 'state.json'), 'w'))
        with open(os.path.join(arm, 'events.jsonl'), 'w') as fh:
            for e in EVENTS:
                fh.write(json.dumps(e) + '\n')
        tape = os.path.join(d, 'books.jsonl')
        with open(tape, 'w') as fh:
            for b in BOOKS:
                fh.write(json.dumps(b) + '\n')

        idx = ec.load_book_index(tape)
        state = ec.load_state(arm)
        events = ec.load_events(arm)
        s = ec.build_series(state, events, idx, t_from=T0, t_to=1300, grid=100,
                            max_stale=300)
        by = {x['ts']: x for x in s}
        assert sorted(by) == [1000, 1100, 1150, 1200, 1300], sorted(by)

        # base unwind: A (10 yes, 4 no), B (0, 2), C (2, 0); cash 101.2, realized 5.0
        x = by[1000]
        assert approx(x['cash'], 101.2), x['cash']
        assert approx(x['realized'], 5.05), x['realized']   # merge gain (0.05) not yet booked
        # inv_mid = 10*.4 + 4*.6 + 2*.7 + 2*.5(nobook) = 8.8 ; bid = 3+2+1.2+1
        assert approx(x['inv_mid'], 8.8), x['inv_mid']
        assert approx(x['inv_bid'], 7.2), x['inv_bid']
        assert approx(x['equity_mid'], 110.0) and approx(x['equity_bid'], 108.4)
        # 0xB's only book is in the FUTURE at 1000 -> stale; 0xC has no book -> stale
        assert approx(x['stale_val'], 1.0 + 1.4), x['stale_val']
        assert approx(x['stale_frac'], 2.4 / 8.8), x['stale_frac']
        assert approx(x['assumed_val'], 1.0), x['assumed_val']
        print("state-anchored reconstruction      : OK")

        # buying at the mid must leave equity FLAT (0xA fill 2 @ .4 = mid)
        assert approx(by[1100]['equity_mid'], 110.0), by[1100]['equity_mid']
        assert approx(by[1100]['cash'], 100.4)
        # 0xB fill at .6 < mid .7 -> +0.2 equity; and now a fresh (age 0) mark
        assert approx(by[1150]['cash'], 99.2), by[1150]['cash']
        assert approx(by[1150]['realized'], 5.05), by[1150]['realized']
        assert approx(by[1150]['equity_mid'], 110.2), by[1150]['equity_mid']
        assert approx(by[1150]['stale_val'], 1.0), by[1150]['stale_val']   # only 0xC
        assert by[1150]['n_stale'] == 1 and by[1150]['n_open'] == 3
        print("fills/merges move cash+inventory   : OK")

        # merge 1 set at 1200: cash +1, both legs -1 (marks .4/.6) -> equity flat
        x = by[1200]
        assert approx(x['cash'], 100.2) and approx(x['realized'], 5.1), (x['cash'], x['realized'])
        assert approx(x['equity_mid'], 110.2), x['equity_mid']
        # at 1300 0xA's mark is 400s old -> stale (mid value 6.2), 0xC nobook (1.0)
        x = by[1300]
        assert approx(x['stale_val'], 6.2 + 1.0), x['stale_val']
        assert approx(x['stale_frac'], 7.2 / 10.0), x['stale_frac']
        assert x['n_stale'] == 2 and x['n_open'] == 3, (x['n_stale'], x['n_open'])
        assert x['max_age'] == 400, x['max_age']
        # arm convention: stale parts at 0.50 -> 100.2 + 2.8 + 0.5*(11+3+2)
        assert approx(x['equity_flat'], 111.0), x['equity_flat']
        print("staleness accounting + flat line   : OK")

        # sub-window from 1150: the 1100 fill must already be in force
        s2 = ec.build_series(state, events, idx, t_from=1150, t_to=1150, grid=100,
                             max_stale=300)
        assert s2[0]['ts'] == 1150 and approx(s2[0]['cash'], 99.2), s2[0]
        # events exactly at t_from are applied
        assert approx(s2[0]['equity_mid'], 110.2), s2[0]['equity_mid']
        print("window start carries applied events: OK")

        # mark_at: fresh / future-book / no-book
        ym, nm, yb, nb, age, stale, nobook = ec.mark_at(idx, '0xA', 1200, 300)
        assert approx(ym, 0.4) and approx(nm, 0.6) and age == 300 and not stale and not nobook
        ym, nm, _, _, age, stale, nobook = ec.mark_at(idx, '0xB', 1000, 300)
        assert age == -150 and stale and not nobook          # future snapshot, flagged
        ym, nm, _, _, age, stale, nobook = ec.mark_at(idx, '0xC', 1000, 300)
        assert approx(ym, 0.5) and nobook and stale and age is None
        print("mark_at fresh/future/no-book       : OK")

        # analytics: craft a dip and check drawdown + underwater fraction
        fake = [
            dict(ts=0, equity_mid=100.0), dict(ts=100, equity_mid=80.0),
            dict(ts=200, equity_mid=90.0), dict(ts=300, equity_mid=110.0)]
        an = ec.analyze(fake)
        assert approx(an['dd_max'], 20.0), an['dd_max']
        # below-peak segments: [100,200) and [200,300) -> 2/3 of the span
        assert approx(an['underwater_frac'], 2.0 / 3), an['underwater_frac']
        assert approx(an['eq_end'], 110.0) and approx(an['eq_min'], 80.0)
        twa, span = ec.twa_equity(fake, 100)
        assert approx(twa, 85.0) and span == 200, (twa, span)
        print("drawdown / underwater / TWA        : OK")

        # zero rows dropped from open_positions
        pos, cash = ec.open_positions(dict(positions={
            '0xZ': dict(yes=0.0, no=0.0), '0xA': dict(yes=1.0, no=0.0)}, cash=7.0))
        assert list(pos) == ['0xA'] and cash == 7.0
        print("open_positions drops zero rows     : OK")

        # CSV export through main()
        csvp = os.path.join(d, 'curve.csv')
        argv = sys.argv
        sys.argv = ['equity_curve.py', '--dirs', arm, '--tape', tape, '--grid', '100',
                    '--from', str(T0), '--to', '1300', '--csv', csvp]
        try:
            ec.main()
        finally:
            sys.argv = argv
        rows = list(csvmod.DictReader(open(csvp)))
        assert len(rows) == len(s), (len(rows), len(s))
        assert rows[0]['arm'] == arm and float(rows[0]['equity_mid']) == 110.0
        assert 'equity_flat' in rows[0] and 'stale_frac' in rows[0]
        print("CSV export                         : OK")
    finally:
        shutil.rmtree(d)
    test_complete_flatten()
    print("\nALL EQUITY-CURVE TESTS PASSED")


if __name__ == '__main__':
    main()
