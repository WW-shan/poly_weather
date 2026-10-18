#!/usr/bin/env python3
"""Offline regression for the decisive model-vs-market scorer (FINDINGS §64.3/§68).

edge_ledger.py is the tool that decides "is our weather model better than the
market price?" on RESOLVED markets.  It only ever fires after a settlement, so
its matching logic must be verified now, with stubs:

  * gamma filtering: only DEFINITE resolutions count (p>0.99 / p<0.01); a
    closed-but-unresolved market (~[0.5, 0.5]) must be skipped, not scored as
    "No won" (§68);
  * triple matching: (our p_yes near end-lead, market mid near the same ts,
    outcome) -> Brier for both, and the verdict wording.

Run: python3 scripts/test_edge_ledger.py
"""
import os, sys, io, contextlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import edge_ledger as el


def test_gamma_filter():
    fake_events = [dict(markets=[
        dict(conditionId='0xwin', closed=True, outcomePrices='["1", "0"]',
             endDate='2026-10-15T12:00:00Z'),
        dict(conditionId='0xunu', closed=True, outcomePrices='["0.5", "0.5"]',
             endDate='2026-10-15T12:00:00Z'),
        dict(conditionId='0xlos', closed=True, outcomePrices='["0.001", "0.999"]',
             endDate='2026-10-15T12:00:00Z'),
        dict(conditionId='0xopn', closed=False, outcomePrices='["0.9", "0.1"]',
             endDate='2026-10-15T12:00:00Z'),
    ])]
    real = el.closed_events
    el.closed_events = lambda pages=4: fake_events
    try:
        w = el.winners()
    finally:
        el.closed_events = real
    assert set(w) == {'0xwin', '0xlos'}, w          # 0.5/0.5 skipped, open skipped
    assert w['0xwin'][0] == 1 and w['0xlos'][0] == 0
    print("gamma definite-resolution filter     : OK")


def test_matching_and_brier():
    end_ts = 1791993600          # arbitrary fixed end
    t0 = end_ts - 6 * 3600       # exactly at the lead target
    real = (el.load_ledger, el.load_book_mids, el.winners)
    el.load_ledger = lambda: [(t0, '0xa', 0.9), (t0, '0xb', 0.2)]
    el.load_book_mids = lambda: {'0xa': [(t0, 0.6)], '0xb': [(t0, 0.7)]}
    el.winners = lambda: {'0xa': (1, end_ts), '0xb': (0, end_ts)}
    argv = sys.argv
    sys.argv = ['edge_ledger.py', '--lead', '6']
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            el.main()
    finally:
        (el.load_ledger, el.load_book_mids, el.winners) = real
        sys.argv = argv
    out = buf.getvalue()
    # our: (0.9-1)^2 + (0.2-0)^2 = 0.05 ; market: (0.6-1)^2 + (0.7-0)^2 = 0.65
    assert 'matched 2' in out, out
    assert 'Brier OUR model : 0.0250' in out, out
    assert 'Brier MARKET    : 0.3250' in out, out
    assert 'OUR model better' in out, out
    print("triple matching + Brier verdict      : OK")


def test_no_triples_is_explicit():
    end_ts = 1791993600
    real = (el.load_ledger, el.load_book_mids, el.winners)
    el.load_ledger = lambda: [(end_ts - 6 * 3600, '0xa', 0.9)]
    el.load_book_mids = lambda: {}                     # no books anywhere
    el.winners = lambda: {'0xa': (1, end_ts)}
    argv = sys.argv
    sys.argv = ['edge_ledger.py']
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            el.main()
    finally:
        (el.load_ledger, el.load_book_mids, el.winners) = real
        sys.argv = argv
    assert 'no matched' in buf.getvalue(), buf.getvalue()
    print("no-data path is explicit             : OK")


def main():
    test_gamma_filter()
    test_matching_and_brier()
    test_no_triples_is_explicit()
    print("\nALL EDGE-LEDGER TESTS PASSED")


if __name__ == '__main__':
    main()
