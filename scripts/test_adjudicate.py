#!/usr/bin/env python3
"""Regression for the final adjudication math (no network).

The A/B verdict must use REALIZED (merges + settlements), never eq_wx (which is
circular for the value-gate arm).  This locks the accounting for the two states a
shadow book can be in when adjudicate runs:
  (A) markets still OPEN  -> adjudicate settles them itself from the winner
  (B) markets already settled by shadow.settle -> positions zeroed, pnl in realized
Run: python3 scripts/test_adjudicate.py
"""
import sys, os, json, tempfile
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import adjudicate


def _mk(tmp, state, events):
    os.makedirs(tmp, exist_ok=True)
    json.dump(state, open(os.path.join(tmp, 'state.json'), 'w'))
    with open(os.path.join(tmp, 'events.jsonl'), 'w') as f:
        for e in events:
            f.write(json.dumps(e) + '\n')


def test_settled_by_shadow():
    """(B) shadow already settled: pnl lives in realized, not in positions."""
    tmp = tempfile.mkdtemp()
    _mk(tmp, dict(started=100, cycle=5, realized=10.0, eq_wx=99.0, merged_sets=50.0,
                  positions={}), [
        dict(ev='merge', ts=150, cond='0xc', size=50.0, gain=8.0),
        dict(ev='settle', ts=160, cond='0xc', payout=2.0, pnl=2.0)])
    adjudicate.winner_of = lambda cond, cache: None      # no open positions anyway
    r = adjudicate.arm_report(tmp, {})
    assert abs(r['realized'] - 10.0) < 1e-9, r        # 8 merge + 2 settled
    assert abs(r['merge_gain'] - 8.0) < 1e-9, r
    assert r['n_settled'] == 0 and abs(r['settled_new']) < 1e-9, r
    assert r['n_settle_events'] == 1, r
    print("adjudicate: shadow-settled book -> realized $+10.00  : OK")


def test_open_positions_use_winner():
    """(A) markets open at adjudicate time: settle them from the winner."""
    tmp = tempfile.mkdtemp()
    _mk(tmp, dict(started=100, cycle=5, realized=5.0, eq_wx=0.0, merged_sets=10.0,
                  positions={'0xwin': dict(yes=10.0, no=4.0, yes_cost=4.0, no_cost=2.0),
                             '0xopen': dict(yes=3.0, no=0.0, yes_cost=1.5, no_cost=0.0)}), [
        dict(ev='merge', ts=120, cond='0xc', size=10.0, gain=5.0)])
    winners = {'0xwin': {'yes': True, 'no': False}}       # 0xopen has no winner yet
    adjudicate.winner_of = lambda cond, cache: winners.get(cond)
    r = adjudicate.arm_report(tmp, {})
    # 0xwin: cost 6.0 -> pay 10.0 -> +4.0 ; 0xopen stays open
    assert r['n_settled'] == 1, r
    assert abs(r['settled_new'] - 4.0) < 1e-9, r
    assert abs(r['realized'] - 9.0) < 1e-9, r          # 5.0 + 4.0
    assert abs(r['open_cost'] - 1.5) < 1e-9, r
    print("adjudicate: open book -> winner settles, open stays open: OK")


def test_complete_flatten_breakdown():
    """complete is a purchase, flatten is realized; neither may be mislabeled."""
    tmp = tempfile.mkdtemp()
    _mk(tmp, dict(started=100, cycle=5, realized=0.3, eq_wx=0.0,
                  positions={}), [
        dict(ev='complete', ts=110, cond='0xc', leg='no', price=0.5, size=5.0),
        dict(ev='merge', ts=120, cond='0xc', size=5.0, gain=0.5),
        dict(ev='flatten', ts=130, cond='0xd', leg='no', price=0.55,
             size=4.0, avg=0.60, pnl=-0.2)])
    adjudicate.winner_of = lambda cond, cache: None
    r = adjudicate.arm_report(tmp, {})
    assert abs(r['realized'] - 0.3) < 1e-9, r
    assert abs(r['merge_gain'] - 0.5) < 1e-9, r
    assert abs(r['flatten_gain'] + 0.2) < 1e-9, r
    assert abs(r['complete_cost'] - 2.5) < 1e-9, r
    assert r['n_complete'] == 1 and r['n_flatten'] == 1, r
    print("adjudicate: complete/flatten breakdown     : OK")


def test_no_settlement_notice():
    """The 'no settled positions yet' notice must be truthful.

    In a FINAL 100% re-run nothing is *newly* settled (all positions were
    zeroed by earlier runs), but hundreds of settle events exist in realized.
    The old check keyed only on n_settled==0 and printed a misleading
    'no settled positions yet -- markets close at 12:00Z; re-run after'.
    """
    assert adjudicate._no_settlement_notice(
        dict(n_settled=0, n_settle_events=0), dict(n_settled=0, n_settle_events=0)) is True
    assert adjudicate._no_settlement_notice(
        dict(n_settled=0, n_settle_events=858), dict(n_settled=0, n_settle_events=944)) is False
    assert adjudicate._no_settlement_notice(
        dict(n_settled=2, n_settle_events=0), dict(n_settled=0, n_settle_events=0)) is False
    print("adjudicate: settlement notice truthful      : OK")


def test_queue_replay_none_guard():
    """A None side of the replay pair must yield None, not a TypeError."""
    assert adjudicate._qre_realized(None, 1) is None
    assert adjudicate._qre_realized(({'realized': 1.5}, None), 1) is None
    assert adjudicate._qre_realized((None, {'realized': 0.5}), 0) is None
    assert adjudicate._qre_realized(({'realized': 1.5}, {'realized': 0.5}), 1) == 0.5
    print("adjudicate: queue-replay None side guarded: OK")


def test_arm_report_rejects_bad_event_line(tmp_path):
    _mk(str(tmp_path), dict(started=100, cycle=1, realized=0.0, positions={}), [])
    (tmp_path / 'events.jsonl').write_text('{"ev": "merge", "ev": "settle"}\n')
    adjudicate.winner_of = lambda cond, cache: None
    with pytest.raises(ValueError):
        adjudicate.arm_report(str(tmp_path), {})


def test_arm_report_rejects_duplicate_state_keys(tmp_path):
    _mk(str(tmp_path), dict(started=100, cycle=1, realized=0.0, positions={}), [])
    (tmp_path / 'state.json').write_text(
        '{"started": 100, "positions": {}, "positions": {}}')
    adjudicate.winner_of = lambda cond, cache: None
    with pytest.raises(ValueError):
        adjudicate.arm_report(str(tmp_path), {})


def main():
    test_no_settlement_notice()
    test_queue_replay_none_guard()
    test_settled_by_shadow()
    test_open_positions_use_winner()
    test_complete_flatten_breakdown()
    print("\nALL ADJUDICATE TESTS PASSED")


if __name__ == '__main__':
    main()
