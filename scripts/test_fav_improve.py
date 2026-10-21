#!/usr/bin/env python3
"""C7: favourite-leg aggressiveness must move the >0.5 leg toward mid while
keeping the pair at or below $1 - min_edge."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from quote_engine import quote_bucket

CFG = dict(size=20, min_size=5, min_edge=0.01, tick=0.001, improve=1,
           min_p_side=0.02, min_vol24=25, max_spread=0.15, mid_tol=0.02,
           min_mid=0.03, max_mid=0.97)


def bucket(yb, ya, nb, na):
    return dict(conditionId='c', yes_bid=yb, yes_ask=ya, no_bid=nb, no_ask=na,
                yes_bid_sz=100, no_bid_sz=100, tick=0.001, vol24=1000,
                yes_token='Y', no_token='N')


def run(b, **kw):
    cfg = dict(CFG); cfg.update(kw)
    yo, no, edge = quote_bucket(b, cfg, None, p_yes=0.5, p_alt=(b['yes_bid'] + b['yes_ask']) / 2)
    return yo, no, edge


def main():
    b = bucket(0.05, 0.15, 0.85, 0.95)   # No is the favourite; nmid = 0.90
    yo0, no0, e0 = run(b)
    yo1, no1, e1 = run(b, fav_improve_frac=0.5)
    assert no0 and no1, (no0, no1)
    assert abs(no0['price'] - 0.851) < 1e-9, no0['price']
    # 0.85 + 0.5*(0.90-0.85) = 0.875
    assert abs(no1['price'] - 0.875) < 2e-3, no1['price']
    assert yo1['price'] <= yo0['price'] + 1e-9
    assert no1['price'] + yo1['price'] <= 1 - 0.01 + 1e-9
    print("favourite leg moves toward mid (0.851 -> %.3f), pair <= 0.99: OK" % no1['price'])

    # tight book: no room without breaking the 1c edge -> improvement is given back
    bt = bucket(0.05, 0.06, 0.94, 0.95)
    yt, nt, et = run(bt, fav_improve_frac=0.5)
    assert nt and nt['price'] <= 0.9401, nt['price']
    assert yt['price'] + nt['price'] <= 1 - 0.01 + 1e-9
    print("tight book: pair cap holds, favourite stays at %.3f: OK" % nt['price'])

    # cheap leg is NOT the favourite: yes@0.05 is cheap, so improvement applies to No
    b2 = bucket(0.90, 0.94, 0.06, 0.10)  # Yes is the favourite
    yo2, no2, _ = run(b2, fav_improve_frac=0.5)
    assert yo2 and yo2['price'] > 0.901, yo2['price']
    assert yo2['price'] + no2['price'] <= 1 - 0.01 + 1e-9
    print("yes-favourite case also improves Yes (%.3f): OK" % yo2['price'])

    # C10: the >=0.90 leg is sized up, the cheap leg stays at base size
    b3 = bucket(0.05, 0.10, 0.90, 0.95)   # No is the favourite (>=0.90)
    yo3, no3, _ = run(b3, size=5, fav_size=10)
    assert no3 and no3['size'] == 10, no3
    assert yo3 and yo3['size'] == 5, yo3
    print("fav_size: >=0.90 leg sized up to 10, cheap stays 5: OK")

    print("\nALL FAV-IMPROVE TESTS PASSED")


if __name__ == '__main__':
    main()
