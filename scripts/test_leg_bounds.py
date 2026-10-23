#!/usr/bin/env python3
"""C33 regression: max_leg_price caps INITIATION but not below-floor logic."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from quote_engine import quote_bucket

CFG = dict(size=5, min_size=5, min_edge=0.01, tick=0.001, improve=1,
           min_p_side=0.02, min_vol24=25, max_spread=0.15, mid_tol=0.02,
           min_mid=0.03, max_mid=0.97)


def b(yb, ya, nb, na):
    return dict(conditionId='c', yes_bid=yb, yes_ask=ya, no_bid=nb, no_ask=na,
                yes_bid_sz=100, no_bid_sz=100, tick=0.001, vol24=1000,
                yes_token='Y', no_token='N')


def run(book, **kw):
    cfg = dict(CFG); cfg.update(kw)
    return quote_bucket(book, cfg, p_yes=0.05,
                        p_alt=(book['yes_bid'] + book['yes_ask']) / 2)


def main():
    # NO at 0.96 -> blocked by max 0.95, YES cheap also blocked by min 0.85
    yo, no, _ = run(b(0.02, 0.04, 0.96, 0.98), min_leg_price=0.85, max_leg_price=0.95)
    assert yo is None and no is None, (yo, no)
    print('NO 0.96 blocked by max_leg_price=0.95: OK')
    # NO at 0.90 -> allowed
    yo, no, _ = run(b(0.08, 0.10, 0.90, 0.92), min_leg_price=0.85, max_leg_price=0.95)
    assert no is not None, (yo, no)
    print('NO 0.90 allowed in [0.85,0.95]: OK')
    # no ceiling -> 0.96 allowed
    yo, no, _ = run(b(0.02, 0.04, 0.96, 0.98), min_leg_price=0.85)
    assert no is not None, (yo, no)
    print('NO 0.96 allowed without max_leg_price: OK')
    # A held NO normally re-enables a below-floor YES for pair completion.
    # The research switch must keep that opposite leg blocked.
    kw = dict(min_leg_price=0.30, max_leg_price=0.40, min_yes_mid=0.30,
              max_mid=0.40, inv=(0.0, 5.0, 0.0, 0.90))
    yo, no, _ = run(b(0.30, 0.32, 0.68, 0.70), **kw)
    assert yo is not None, (yo, no)
    yo, no, _ = run(b(0.30, 0.32, 0.68, 0.70), **kw,
                    no_pair_completion=True)
    assert yo is not None, (yo, no)
    assert no is None, (yo, no)
    print('no_pair_completion keeps opposite leg blocked: OK')
    # Time-tiered sizing: base 100, size 300 only inside the final 12h.
    bk = b(0.14, 0.16, 0.84, 0.86)
    bk['hours_to_end'] = 10
    yo, no, _ = run(bk, min_leg_price=0.80, max_leg_price=0.95,
                    min_yes_mid=1.0, late_size=300, late_hours=12)
    assert no is not None and no['size'] == 300, (yo, no)
    bk['hours_to_end'] = 20
    yo, no, _ = run(bk, min_leg_price=0.80, max_leg_price=0.95,
                    min_yes_mid=1.0, late_size=300, late_hours=12)
    assert no is not None and no['size'] == 5, (yo, no)
    print('late_size 300 inside 12h, base 5 outside: OK')


if __name__ == '__main__':
    main()
