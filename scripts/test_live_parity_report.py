#!/usr/bin/env python3
"""Tests for live/paper cash parity reporting."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import live_ledger as ll
import live_parity_report as lpr


def _write_fixture(td, paper_realized):
    ledger_path = os.path.join(td, 'ledger.jsonl')
    state_dir = os.path.join(td, 'paper')
    os.makedirs(state_dir)
    ledger = ll.LiveLedger(ledger_path, wallet='0xw', profile='p')
    ledger.record_fill(dict(id='t1', asset_id='T1', condition_id='0xc',
                            outcome='No', side='BUY', price='0.8', size='5',
                            matched_at=100, status='CONFIRMED'), cycle=1)
    ledger.record_settlement('0xc', 4.0, 5.0, [], cycle=2)
    ledger.record_transaction('merge_confirmed', condition_id='0xm',
                              tx_hash='0xmerge', amount=5, cycle=3,
                              extra=dict(actual_pnl=0.5))
    ledger.append('sell_realized', dict(condition_id='0xs', pnl=0.2,
                                        fee_estimate=0.01), cycle=4)
    ledger.record_position_snapshot([], cycle=4)
    with open(os.path.join(state_dir, 'events.jsonl'), 'w') as fh:
        fh.write(json.dumps(dict(ev='fill', print_ts=100, cond='0xc', leg='no',
                                 asset='T1', price=0.8, size=5,
                                 side='BUY')) + '\n')
        fh.write(json.dumps(dict(ev='merge', ts=100, cond='0xm',
                                 gain=0.5)) + '\n')
        fh.write(json.dumps(dict(ev='settle', ts=100, cond='0xc',
                                 pnl=paper_realized - 0.5 - 0.19)) + '\n')
        fh.write(json.dumps(dict(ev='sell', ts=100, cond='0xs',
                                 pnl=0.2, fee=0.01)) + '\n')
    with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
        json.dump(dict(positions={}, realized=paper_realized, cash=0,
                       eq_mkt=0), fh)
    return ledger_path, state_dir


def test_cash_parity_uses_latest_realized_events():
    with tempfile.TemporaryDirectory() as td:
        ledger_path, state_dir = _write_fixture(td, 1.69)
        result = lpr.compare(ledger_path, state_dir, since=0)
        assert result['strict_ok'], result
        assert result['cash_parity']['ok'], result['cash_parity']
        assert abs(result['cash_parity']['diff']) < 1e-12


def test_cash_parity_reports_mismatch():
    with tempfile.TemporaryDirectory() as td:
        ledger_path, state_dir = _write_fixture(td, 1.00)
        result = lpr.compare(ledger_path, state_dir, since=0)
        assert not result['cash_parity']['ok'], result['cash_parity']
        assert abs(result['cash_parity']['diff'] - 0.69) < 1e-12


if __name__ == '__main__':
    raise SystemExit(__import__('pytest').main([__file__, '-q']))
