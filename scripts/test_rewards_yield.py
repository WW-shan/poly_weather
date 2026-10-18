#!/usr/bin/env python3
"""Offline regression for rewards_yield (C3 liquidity-reward scoring).

Pins the official methodology (docs.polymarket.com/programs/liquidity-rewards):
  * S(v,s) = ((v-s)/v)^2, s in cents; s>v -> ineligible; size < rewardsMinSize
    scores ZERO (not reduced);
  * Q_min = max(min(Q1,Q2), max(Q1,Q2)/c), c=3, when mid in [0.10,0.90];
    outside that band single-sided liquidity scores NOTHING (min only);
  * allocation picking honours the daily window: an active entry wins even if
    an inactive one exists; no active entry -> daily forced to 0.

Run: python3 scripts/test_rewards_yield.py
"""
import os, sys, json, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rewards_yield as ry


def main():
    score, good = ry.order_score(0.50, 0.50, 4.0, 100, 100)
    assert good and abs(score - 1.0) < 1e-12, (score, good)
    score, good = ry.order_score(0.51, 0.50, 4.0, 100, 100)      # s=1c
    assert good and abs(score - (3 / 4) ** 2) < 1e-12, score
    score, good = ry.order_score(0.48, 0.50, 4.0, 100, 100)      # s=2c -> 0.25
    assert good and abs(score - 0.25) < 1e-12, score
    score, good = ry.order_score(0.46, 0.50, 4.0, 100, 100)      # s=4c -> 0
    assert good and score < 1e-9, (score, good)                  # float-edge: ~0
    score, good = ry.order_score(0.45, 0.50, 4.0, 100, 100)      # s>v
    assert not good and score == 0.0, (score, good)
    score, good = ry.order_score(0.50, 0.50, 4.0, 99, 100)       # below min size
    assert not good and score == 0.0, (score, good)
    score, good = ry.order_score(0.50, 0.50, 0.0, 100, 100)      # v<=0
    assert not good, (score, good)
    print("order_score: quadratic, cutoff, size gate : OK")

    # two-sided (our YES-bid + NO-bid pattern): Q_min = min(Q1,Q2)
    assert ry.q_min(10.0, 4.0, 0.50) == 4.0
    # single-sided reduced by c=3 inside the band
    assert abs(ry.q_min(9.0, 0.0, 0.50) - 3.0) < 1e-12
    assert abs(ry.q_min(0.0, 9.0, 0.50) - 3.0) < 1e-12
    # outside the band only the two-sided min scores
    assert ry.q_min(9.0, 0.0, 0.05) == 0.0
    assert ry.q_min(0.0, 9.0, 0.95) == 0.0
    assert ry.q_min(9.0, 2.0, 0.05) == 2.0
    assert abs(ry.q_min(9.0, 2.0, 0.90) - 3.0) < 1e-12   # 0.90 inclusive
    print("q_min: two-sided min, /3 in band, 0 outside: OK")

    # allocation window handling
    d, s, e, act = ry.pick_allocation(
        [{'rewardsDailyRate': '5', 'startDate': '2020-01-01', 'endDate': '2020-12-31'},
         {'rewardsDailyRate': '215', 'startDate': '2020-06-01', 'endDate': None}],
        today='2026-10-17')
    assert act and d == 215.0, (d, act)
    d, s, e, act = ry.pick_allocation(
        [{'rewardsDailyRate': 5, 'startDate': '2099-01-01', 'endDate': None}],
        today='2026-10-17')
    assert not act and d == 5.0
    d, _s, _e, act = ry.pick_allocation([], today='2026-10-17')
    assert d == 0.0 and not act
    print("pick_allocation: window + fallback       : OK")

    # meta extraction from a synthetic gamma payload tree
    tmp = tempfile.mkdtemp(prefix='rewards_test_')
    payload = {'events': [{'markets': [
        {'conditionId': '0xact', 'slug': 'm1', 'rewardsMinSize': '100',
         'rewardsMaxSpread': 4.5,
         'clobRewards': [{'rewardsDailyRate': '215', 'startDate': '2020-01-01',
                          'endDate': None}]},
        {'conditionId': '0xfuture', 'slug': 'm2', 'rewardsMinSize': 20,
         'rewardsMaxSpread': 6.5,
         'clobRewards': [{'rewardsDailyRate': 50, 'startDate': '2099-01-01',
                          'endDate': None}]},
        {'conditionId': '0xnone', 'slug': 'm3', 'rewardsMinSize': None},
    ]}]}
    json.dump(payload, open(os.path.join(tmp, 'p.json'), 'w'))
    meta = ry.load_reward_meta(tmp)
    assert meta['0xact'] == dict(rew_min=100.0, rew_spread=4.5, daily=215.0,
                                 start='2020-01-01', active=True, slug='m1'), meta['0xact']
    assert meta['0xfuture']['daily'] == 0.0 and not meta['0xfuture']['active']
    assert '0xnone' not in meta
    print("load_reward_meta: shapes, strings, gaps   : OK")
    print("ALL REWARDS_YIELD TESTS PASSED")


if __name__ == '__main__':
    main()
