#!/usr/bin/env python3
"""Offline regression for arms_readout policy checks (experiment integrity).

Run: python3 scripts/test_arms_readout.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import arms_readout as ar


def main():
    assert ar.check_cap(900, 99, 1000)
    assert not ar.check_cap(950, 60, 1000)
    assert ar.check_cap(950, 51, 1000, slack=1.0)          # slack allows the tail
    ivs = [dict(cond='a'), dict(cond='b'), dict(cond='c')]
    pys = {'a': 0.5, 'b': 0.9, 'c': None}
    bad = ar.check_band(ivs, pys, 0.15, 0.85)
    assert [b['cond'] for b in bad] == ['b'], bad          # None never flags
    assert ar.check_edge([(0.39, 0.58)], 0.02) == []       # edge 0.03 ok
    assert ar.check_edge([(0.40, 0.59)], 0.02) != []       # edge 0.01 bad
    slugs = {'x': 'highest-temperature-in-nyc-on-october-17-2026-28c',
             'y': 'highest-temperature-in-atlanta-on-october-17-2026-28c',
             'z': 'bitcoin-above-82k-on-october-21-2026'}
    bad = ar.check_city([dict(cond='x'), dict(cond='y'), dict(cond='z')], slugs,
                        {'atlanta'})
    assert [b['cond'] for b in bad] == ['y'], bad
    print("cap/band/edge/city checks                  : OK")

    meta = {
        'active_bad': dict(active=True, daily=5, rew_min=20),
        'active_ok': dict(active=True, daily=5, rew_min=20),
        'inactive': dict(active=False, daily=0, rew_min=20),
        'too_large': dict(active=True, daily=5, rew_min=500),
    }
    ivs = [dict(cond='active_bad', size=5), dict(cond='active_ok', size=20),
           dict(cond='inactive', size=5), dict(cond='too_large', size=5)]
    miss, tot = ar.check_reward_size(ivs, meta, max_rew=200)
    assert (miss, tot) == (1, 2), (miss, tot)
    print("reward-size check: live pools only         : OK")

    import json, tempfile
    led = tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False).name
    with open(led, 'w') as fh:
        fh.write(json.dumps(dict(ts=1, state_dir='A', shift=None, fills=10, realized=1.0)) + '\n')
        fh.write(json.dumps(dict(ts=2, state_dir='A', shift=None, fills=12, realized=1.2)) + '\n')
        fh.write(json.dumps(dict(ts=2, state_dir='A', shift=[5, 0, 0], fills=15, realized=1.5)) + '\n')
        fh.write(json.dumps(dict(ts=1, state_dir='B', shift=None, fills=9, realized=0.9)) + '\n')
    ls = ar.ledger_summary(led)
    assert ls['A']['base']['fills'] == 12, ls          # latest base row wins
    assert ls['A']['shift']['fills'] == 15
    assert 'shift' not in ls['B']
    print("ledger_summary: latest per arm/kind       : OK")

    ends = {'a': '2026-10-18T12:00:00Z', 'b': '2026-10-19T12:00:00Z',
            'c': '2026-10-17T12:00:00Z'}
    ev = [dict(ev='merge', cond='a', gain=5.0, ts=20),
          dict(ev='settle', cond='b', pnl=-2.0, ts=30),
          dict(ev='flatten', cond='b', pnl=-1.0, ts=31),
          dict(ev='merge', cond='c', gain=100.0, ts=30),
          dict(ev='merge', cond='a', gain=9.0, ts=10)]
    assert ar.cohort_pnl(ev, ends, since=15, from_cohort='2026-10-18T12:00:00Z') == 2.0
    print("cohort_pnl: common-window attribution     : OK")
    print("ALL ARMS_READOUT TESTS PASSED")


if __name__ == '__main__':
    main()
