"""Regression tests for settlement-rate accounting."""
import json

import pytest

import settle_rates as sr


def _arm(tmp_path, payout, yes=1.0, no=1.0, fill_yes=True, fill_no=True):
    arm = tmp_path / 'arm'
    arm.mkdir()
    (arm / 'state.json').write_text(json.dumps(dict(started=0, positions={})))
    events = []
    if fill_yes:
        events.append(dict(ev='fill', ts=1, print_ts=1, cond='c', leg='yes',
                           price=0.4, size=yes))
    if fill_no:
        events.append(dict(ev='fill', ts=2, print_ts=2, cond='c', leg='no',
                           price=0.4, size=no))
    events.append(dict(ev='settle', ts=3, cond='c', yes=yes, no=no, payout=payout))
    (arm / 'events.jsonl').write_text(
        ''.join(json.dumps(e) + '\n' for e in events))
    return str(arm)


def test_ambiguous_settle_winner_is_not_guessed(tmp_path, monkeypatch):
    monkeypatch.setattr(sr, 'print_sizes', lambda _prints: {})
    arm = _arm(tmp_path, payout=1.0)
    with pytest.raises(ValueError, match='ambiguous'):
        sr.rate_table(arm, prints=[])


def test_no_leg_win_books_correct_leg(tmp_path, monkeypatch):
    monkeypatch.setattr(sr, 'print_sizes', lambda _prints: {})
    arm = _arm(tmp_path, payout=1.0, yes=0.0, no=1.0,
               fill_yes=False, fill_no=True)
    table = sr.rate_table(arm, prints=[])
    assert table == {0.4: (0.6, 1.0)}, table


def test_completion_leg_enters_settlement_cost_basis(tmp_path, monkeypatch):
    monkeypatch.setattr(sr, 'print_sizes', lambda _prints: {})
    arm = tmp_path / 'arm'
    arm.mkdir()
    (arm / 'state.json').write_text(json.dumps(dict(started=0, positions={})))
    events = [
        dict(ev='fill', ts=1, print_ts=1, cond='c', leg='yes', price=0.4, size=2.0),
        dict(ev='complete', ts=2, cond='c', leg='no', price=0.5, size=1.0),
        dict(ev='settle', ts=3, cond='c', yes=2.0, no=1.0, payout=2.0),
    ]
    (arm / 'events.jsonl').write_text(
        ''.join(json.dumps(e) + '\n' for e in events))
    table = sr.rate_table(str(arm), prints=[])
    assert table[0.4] == (0.6, 2.0), table
    assert table[0.5] == (-0.5, 1.0), table


def test_flatten_removes_inventory_before_settle(tmp_path, monkeypatch):
    monkeypatch.setattr(sr, 'print_sizes', lambda _prints: {})
    arm = tmp_path / 'arm'
    arm.mkdir()
    (arm / 'state.json').write_text(json.dumps(dict(started=0, positions={})))
    events = [
        dict(ev='fill', ts=1, print_ts=1, cond='c', leg='yes', price=0.4, size=2.0),
        dict(ev='flatten', ts=2, cond='c', leg='yes', price=0.6, size=1.0),
        dict(ev='settle', ts=3, cond='c', yes=1.0, no=0.0, payout=1.0),
    ]
    (arm / 'events.jsonl').write_text(
        ''.join(json.dumps(e) + '\n' for e in events))
    assert sr.rate_table(str(arm), prints=[]) == {0.4: (0.6, 1.0)}
