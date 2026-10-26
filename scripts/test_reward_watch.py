#!/usr/bin/env python3
"""Smoke test for reward_watch: below rewardsMinSize -> $0; size>=min -> >0."""
import os, sys, json, copy, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rewards_yield as ry, reward_watch as rw

def main():
    # Use a deterministic fixture.  The old test read a live arm and assumed it
    # still held a reward-eligible market; as the universe rotated, active_iv
    # became 55 but reward-eligible markets became 0, so the assertion was
    # testing the calendar rather than reward_watch.
    cond = '0x' + 'a' * 64
    meta = {cond: dict(active=True, daily=10.0, rew_spread=3.0,
                       rew_min=20.0, slug='reward-test')}
    st = dict(
        intervals=[
            dict(cond=cond, leg='yes', price=0.50, size=5.0, remaining=5.0,
                 t0=0, t1=None),
            dict(cond=cond, leg='no', price=0.50, size=5.0, remaining=5.0,
                 t0=0, t1=None),
        ],
        _books_last={cond: dict(
            yes_bid=0.50, yes_ask=0.52, no_bid=0.48, no_ask=0.50,
            yes_bid_sz=100.0, no_bid_sz=100.0)},
    )
    # (a) as-is (sizes 5/10 < rewardsMinSize 20) -> 0
    d0 = tempfile.mkdtemp(); json.dump(st, open(d0 + '/state.json', 'w'))
    r0 = rw.arm_rewards(d0, meta)
    assert sum(x['est'] for x in r0) == 0.0, 'below-min size should be $0'
    # (b) bump sizes to 25 -> should find positive ceiling
    st2 = copy.deepcopy(st)
    for iv in st2.get('intervals', []):
        iv['size'] = 25; iv['remaining'] = 25
    d1 = tempfile.mkdtemp(); json.dump(st2, open(d1 + '/state.json', 'w'))
    r1 = rw.arm_rewards(d1, meta)
    tot = sum(x['est'] for x in r1)
    assert tot > 0, 'size>=min should yield positive ceiling'
    print(f'below-min $0 OK; size=25 ceiling ${tot:.2f}/day OK; ALL REWARD-WATCH TESTS PASSED')

if __name__ == '__main__':
    main()
