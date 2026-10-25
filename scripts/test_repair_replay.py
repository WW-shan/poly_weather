#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repair_replay as rr


def main():
    sizes = {(1, 'c'): 10.0}
    ev = [
        dict(ev='fill', ts=2, print_ts=1, cond='c', leg='yes', price=0.4, size=10.0),
        dict(ev='fill', ts=3, print_ts=1, cond='c', leg='yes', price=0.4, size=10.0),
    ]
    out = rr.replay(ev, sizes)
    assert out['dropped_shares'] == 10.0, out
    assert abs(out['positions']['c']['yes'] - 10.0) < 1e-9, out
    assert abs(out['cash'] + 4.0) < 1e-9, out
    print("replay caps duplicate print fills          : OK")

    # A condition can have YES and NO prints in the same second.  The cap must
    # be per asset: the condition-level total is 15, but the YES print is only
    # 5 shares, so a 10-share YES fill must be capped at 5.
    cond_sizes = {(1, 'c'): 15.0}
    asset_sizes = {(1, 'c', 'Y'): 5.0, (1, 'c', 'N'): 10.0}
    ev = [dict(ev='fill', ts=2, print_ts=1, cond='c', asset='Y',
               leg='yes', price=0.4, size=10.0)]
    out = rr.replay(ev, cond_sizes, asset_sizes=asset_sizes)
    assert abs(out['positions']['c']['yes'] - 5.0) < 1e-9, out
    assert abs(out['dropped_shares'] - 5.0) < 1e-9, out
    assert abs(out['cash'] + 2.0) < 1e-9, out
    print("replay caps per asset, not per condition    : OK")
    print("ALL REPAIR_REPLAY TESTS PASSED")


if __name__ == '__main__':
    main()
