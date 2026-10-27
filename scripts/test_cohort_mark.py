#!/usr/bin/env python3
"""Regression tests for the pre-settlement cohort mark (FINDINGS §66).

The mark is the estimate of what a cohort will redeem for, taken from the LIVE
CLOB price (the recorded book goes stale the moment a market leaves the
universe).  Pinned here: the payout math, the dead/locked/contested split, and
that positions with no usable price are excluded from the mark but still counted
in cost (never silently valued at zero).

Run: python3 scripts/test_cohort_mark.py
"""
import os, sys, json, tempfile, shutil, io, contextlib
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cohort_mark as cm


def main():
    d = tempfile.mkdtemp(prefix='cohort_mark_test_')
    try:
        sp = os.path.join(d, 'state.json')
        json.dump({'positions': {
            '0xdead': dict(yes=0.0, no=100.0, yes_cost=0.0, no_cost=90.0,
                           end='2026-10-14T12:00:00Z'),
            '0xlive': dict(yes=50.0, no=50.0, yes_cost=20.0, no_cost=30.0,
                           end='2026-10-14T12:00:00Z'),
            '0xgone': dict(yes=10.0, no=0.0, yes_cost=3.0, no_cost=0.0,
                           end='2026-10-14T12:00:00Z'),
            '0xother': dict(yes=1.0, no=0.0, yes_cost=0.1, no_cost=0.0,
                            end='2026-10-15T12:00:00Z'),
        }}, open(sp, 'w'))

        # clob_yes_price internals against a stubbed CLOB: a closed market with
        # winner=false on BOTH tokens is UNRESOLVED and must not mark as 0
        # (FINDINGS §68); a resolved one must use the winner flag.
        import pmlib
        docs = {
            '0xu': dict(closed=True, tokens=[
                dict(outcome='Yes', winner=False), dict(outcome='No', winner=False)]),
            '0xr': dict(closed=True, tokens=[
                dict(outcome='Yes', winner=True), dict(outcome='No', winner=False)]),
        }
        real = pmlib.fetch
        cm.fetch = lambda url, **kw: docs.get(url.rsplit('/', 1)[-1])
        try:
            py, closed, src = cm.clob_yes_price('0xu')
            assert py is None and closed is True and src == 'unresolved', (py, closed, src)
            py, closed, src = cm.clob_yes_price('0xr')
            assert py == 1.0 and src == 'winner', (py, closed, src)
        finally:
            cm.fetch = real
        print("unresolved market never marks 0 : OK")
        cm.clob_yes_price = lambda cond: {
            '0xdead': (0.001, True, 'clob'),
            '0xlive': (0.60, False, 'clob'),
            '0xgone': (None, None, 'error:Timeout'),
        }.get(cond, (None, None, 'no-record'))
        rows, miss = cm.mark(sp, '2026-10-14T12:00:00Z', quiet=True)
        assert len(rows) == 3 and miss == 1, (len(rows), miss)     # 0xother excluded
        r = {x['cond']: x for x in rows}
        assert abs(r['0xdead']['mark'] - 99.9) < 1e-9, r['0xdead']   # 100 * 0.999
        assert abs(r['0xlive']['mark'] - 50.0) < 1e-9, r['0xlive']   # 50*.6 + 50*.4
        assert r['0xgone']['mark'] is None, r['0xgone']
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cost, marked = cm.summarize(rows, 'test')
        assert abs(cost - 143.0) < 1e-9, cost                     # includes the unpriced one
        assert abs(marked - 149.9) < 1e-9, marked
        out = buf.getvalue()
        assert 'dead<2c' in out and 'contested' in out, out
        print("cohort mark math + split        : OK")
    finally:
        shutil.rmtree(d)
    print("\nALL COHORT-MARK TESTS PASSED")


if __name__ == '__main__':
    main()


def test_mark_rejects_duplicate_state_keys(tmp_path):
    path = tmp_path / 'state.json'
    path.write_text('{"positions": {}, "positions": {}}')
    with pytest.raises(ValueError):
        cm.mark(str(path), '2026-10-14T12:00:00Z', quiet=True)
