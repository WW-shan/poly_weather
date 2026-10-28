#!/usr/bin/env python3
"""Tests for the live-ledger vs paper-state parity report."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import live_ledger as ll
import live_parity_report as pr


def _setup(td):
    ledger_path = os.path.join(td, 'ledger.jsonl')
    ledger = ll.LiveLedger(ledger_path, wallet='0xw', profile='p')
    ledger.record_fill(dict(
        id='t1', condition_id='0xc', outcome='No', asset_id='T1',
        side='BUY', price='0.80', size='5', matched_at=100,
        status='CONFIRMED'), cycle=1)
    ledger.record_position_snapshot([
        dict(condition_id='0xc', outcome='No', asset_id='T1',
             current_size=5, avg_price=0.8, current_value=4.0)], cycle=1)
    state_dir = os.path.join(td, 'paper')
    os.makedirs(state_dir)
    with open(os.path.join(state_dir, 'events.jsonl'), 'w') as fh:
        fh.write(json.dumps(dict(
            ev='fill', print_ts=100, cond='0xc', leg='no', asset='T1',
            price=0.80, size=5, side='BUY')) + '\n')
    with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
        json.dump(dict(positions={'0xc': dict(yes=0, no=5)}), fh)
    return ledger_path, state_dir


def test_matching_fill_and_position_are_strictly_ok():
    with tempfile.TemporaryDirectory() as td:
        ledger, state = _setup(td)
        result = pr.compare(ledger, state)
        assert result['counts']['matched'] == 1
        assert result['counts']['price_mismatch'] == 0
        assert result['strict_ok'], result


def test_price_and_position_differences_are_reported():
    with tempfile.TemporaryDirectory() as td:
        ledger, state = _setup(td)
        with open(os.path.join(state, 'events.jsonl'), 'w') as fh:
            fh.write(json.dumps(dict(
                ev='fill', print_ts=100, cond='0xc', leg='no', asset='T1',
                price=0.82, size=5, side='BUY')) + '\n')
        with open(os.path.join(state, 'state.json'), 'w') as fh:
            json.dump(dict(positions={'0xc': dict(yes=0, no=7)}), fh)
        result = pr.compare(ledger, state)
        assert result['counts']['price_mismatch'] == 1
        assert result['counts']['position_diff'] == 1
        assert not result['strict_ok']


def test_side_mismatch_is_not_matched_as_a_strategy_fill():
    with tempfile.TemporaryDirectory() as td:
        ledger, state = _setup(td)
        with open(os.path.join(state, 'events.jsonl'), 'w') as fh:
            fh.write(json.dumps(dict(
                ev='fill', print_ts=100, cond='0xc', leg='no', asset='T1',
                price=0.80, size=5, side='SELL')) + '\n')
        result = pr.compare(ledger, state)
        assert result['counts']['matched'] == 0
        assert result['counts']['live_only'] == 1
        assert result['counts']['paper_only'] == 1


def test_size_mismatch_is_strictly_bad():
    with tempfile.TemporaryDirectory() as td:
        ledger, state = _setup(td)
        with open(os.path.join(state, 'events.jsonl'), 'w') as fh:
            fh.write(json.dumps(dict(
                ev='fill', print_ts=100, cond='0xc', leg='no', asset='T1',
                price=0.80, size=4, side='BUY')) + '\n')
        result = pr.compare(ledger, state)
        assert result['counts']['size_mismatch'] == 1
        assert not result['strict_ok']


if __name__ == '__main__':
    raise SystemExit('run with pytest')
