#!/usr/bin/env python3
"""Regression tests for the capital-efficiency reconstruction (FINDINGS §65).

The A/B verdict uses realized-per-capital, so the inventory time series has to be
right: fills add cost, merges remove the cost basis of the merged sets, settles
remove the position, and a sub-window must start from the level in force at t0
(inventory carried in counts, flow is counted from t0 only).

Run: python3 scripts/test_capital_efficiency.py
"""
import os, sys, json, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import capital_efficiency as ce

EVENTS = [
    dict(ev='fill', ts=0,   cond='0xC', leg='yes', price=0.40, size=10),
    dict(ev='fill', ts=100, cond='0xC', leg='no',  price=0.50, size=10),
    dict(ev='merge', ts=200, cond='0xC', size=10, yes_avg=0.40, no_avg=0.50, gain=1.0),
    dict(ev='fill', ts=300, cond='0xD', leg='yes', price=0.20, size=5),
]


def approx(x, y):
    return abs(x - y) < 1e-6


def main():
    d = tempfile.mkdtemp(prefix='capeff_test_')
    try:
        with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
            for e in EVENTS:
                fh.write(json.dumps(e) + '\n')
        samples, notional, shares = ce.series(d)
        assert [s[:3] for s in samples] == [(0, 4.0, 10.0), (100, 9.0, 20.0),
                                            (200, 0.0, 0.0), (300, 1.0, 5.0)], samples
        assert approx(notional, 10.0) and approx(shares, 25.0), (notional, shares)
        (cost, sh, _r), span, realized = ce.twa(samples, 0)
        assert approx(span, 300) and approx(realized, 1.0), (span, realized)
        assert approx(cost, 13.0 / 3) and approx(sh, 10.0), (cost, sh)
        # sub-window from t=100: the level there is (9, 20) and realized starts at 0
        (c2, s2, _), span2, r2 = ce.twa(samples, 100)
        assert approx(span2, 200) and approx(r2, 1.0), (span2, r2)
        assert approx(c2, 4.5) and approx(s2, 10.0), (c2, s2)
        # sub-window from t=50 (between events): carried level is the one from t=0
        (c3, s3, _), span3, r3 = ce.twa(samples, 50)
        assert approx(span3, 250) and approx(c3, (4.0 * 50 + 9.0 * 100 + 0.0 * 100) / 250), (c3, span3)
        assert approx(s3, (10 * 50 + 20 * 100 + 0 * 100) / 250), s3
        print("inventory series + sub-windows   : OK")

        ev2 = [
            dict(ev='fill', ts=0, cond='0xE', leg='yes', price=0.40, size=10),
            dict(ev='complete', ts=100, cond='0xE', leg='no', price=0.50, size=10),
            dict(ev='merge', ts=200, cond='0xE', size=10,
                 yes_avg=0.40, no_avg=0.50, gain=1.0),
            dict(ev='fill', ts=300, cond='0xF', leg='no', price=0.60, size=4),
            dict(ev='flatten', ts=400, cond='0xF', leg='no', price=0.55,
                 size=4, avg=0.60, pnl=-0.2),
        ]
        with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
            for e in ev2:
                fh.write(json.dumps(e) + '\n')
        samples, notional, shares = ce.series(d)
        assert [s[:3] for s in samples] == [(0, 4.0, 10.0), (100, 9.0, 20.0),
                                            (200, 0.0, 0.0), (300, 2.4, 4.0),
                                            (400, 0.0, 0.0)], samples
        assert approx(notional, 11.4) and approx(shares, 24.0), (notional, shares)
        _lvl, span, realized = ce.twa(samples, 0)
        assert approx(span, 400) and approx(realized, 0.8), (span, realized)
        print("complete/flatten capital series  : OK")
    finally:
        shutil.rmtree(d)
    print("\nALL CAPITAL-EFFICIENCY TESTS PASSED")


if __name__ == '__main__':
    main()
