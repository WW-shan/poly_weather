#!/usr/bin/env python3
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repair_replay as rr


def test_replay_orders_fill_by_print_time_before_merge():
    events = [
        dict(ev='merge', ts=200, cond='c', size=10.0),
        dict(ev='fill', ts=201, print_ts=100, cond='c', leg='yes',
             price=0.4, size=10.0),
        dict(ev='fill', ts=202, print_ts=101, cond='c', leg='no',
             price=0.5, size=10.0),
    ]
    out = rr.replay(events, {(100, 'c'): 10.0, (101, 'c'): 10.0})
    assert abs(out['realized'] - 1.0) < 1e-9, out
    assert out['positions']['c']['yes'] == 0.0, out
    assert out['positions']['c']['no'] == 0.0, out


def test_replay_does_not_guess_winner_for_two_sided_zero_payout():
    events = [
        dict(ev='fill', ts=1, print_ts=1, cond='c', leg='yes',
             price=0.4, size=10.0),
        dict(ev='fill', ts=2, print_ts=2, cond='c', leg='no',
             price=0.5, size=10.0),
        dict(ev='settle', ts=3, cond='c', yes=10.0, no=10.0,
             payout=0.0, pnl=-9.0),
    ]
    out = rr.replay(events, {(1, 'c'): 10.0, (2, 'c'): 10.0})
    assert out['realized'] == 0.0, out
    assert out['positions']['c']['yes'] == 10.0, out
    assert out['positions']['c']['no'] == 10.0, out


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

    # complete/flatten are not print-capped maker fills, but they change
    # inventory, cash and realized P&L and must not be dropped.
    ev = [
        dict(ev='fill', ts=2, print_ts=1, cond='c', leg='yes', price=0.4, size=10.0),
        dict(ev='complete', ts=3, cond='c', leg='no', price=0.5, size=10.0),
        dict(ev='merge', ts=4, cond='c', size=10.0),
        dict(ev='fill', ts=5, print_ts=5, cond='d', leg='no', price=0.6, size=4.0),
        dict(ev='flatten', ts=6, cond='d', leg='no', price=0.55, size=4.0,
             avg=0.6, pnl=-0.2),
    ]
    out = rr.replay(ev, {(1, 'c'): 10.0, (5, 'd'): 4.0},
                    ends={'c': 'COH', 'd': 'COH2'})
    assert abs(out['cash'] - 0.8) < 1e-9, out
    assert abs(out['realized'] - 0.8) < 1e-9, out
    assert abs(out['cohort']['COH'] - 1.0) < 1e-9, out
    assert abs(out['cohort']['COH2'] + 0.2) < 1e-9, out
    print("replay applies complete/flatten            : OK")
    test_replay_orders_fill_by_print_time_before_merge()
    print("replay orders delayed fill by print time    : OK")
    test_replay_does_not_guess_winner_for_two_sided_zero_payout()
    print("replay rejects ambiguous zero payout        : OK")
    print("ALL REPAIR_REPLAY TESTS PASSED")


if __name__ == '__main__':
    main()
