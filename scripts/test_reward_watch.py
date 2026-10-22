#!/usr/bin/env python3
"""Smoke test for reward_watch: below rewardsMinSize -> $0; size>=min -> >0."""
import os, sys, json, copy, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rewards_yield as ry, reward_watch as rw

def main():
    meta = ry.load_reward_meta()
    arm = 'data/shadow_h8fav6f'
    if not os.path.exists(arm + '/state.json'):
        print('SKIP (no arm state)'); return
    st = json.load(open(arm + '/state.json'))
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
