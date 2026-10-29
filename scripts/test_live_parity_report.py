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
                                 size=5, gain=0.5)) + '\n')
        fh.write(json.dumps(dict(ev='settle', ts=100, cond='0xc',
                                 payout=0.69,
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


def test_cash_balance_parity_compares_balance_delta_not_absolute():
    with tempfile.TemporaryDirectory() as td:
        ledger_path, state_dir = _write_fixture(td, 1.69)
        ledger = ll.LiveLedger(ledger_path, wallet='0xw', profile='p')
        ledger.record_position_snapshot([], cycle=1, phase='startup',
                                        collateral_usd=1000.0)
        ledger.record_position_snapshot([], cycle=2, phase='end',
                                        collateral_usd=1001.69)
        with open(os.path.join(state_dir, 'state.json')) as fh:
            state = json.load(fh)
        state['cash'] = 1.69
        with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
            json.dump(state, fh)

        result = lpr.compare(ledger_path, state_dir, since=0)
        assert abs(result['cash_balance_parity']['live_delta'] - 1.69) < 1e-9
        assert abs(result['cash_balance_parity']['diff']) < 1e-9
        assert result['cash_balance_parity']['ok'] is True


def test_cash_balance_parity_uses_paper_cash_delta_since_start():
    """Live may start mid-paper-run; prior paper buys must not poison parity."""
    with tempfile.TemporaryDirectory() as td:
        ledger_path = os.path.join(td, 'ledger.jsonl')
        state_dir = os.path.join(td, 'paper')
        os.makedirs(state_dir)
        ledger = ll.LiveLedger(ledger_path, wallet='0xw', profile='p')
        ledger.record_position_snapshot([], cycle=1, phase='startup',
                                        collateral_usd=1000.0)
        ledger.record_position_snapshot([], cycle=2, phase='end',
                                        collateral_usd=1002.8)
        with open(os.path.join(state_dir, 'events.jsonl'), 'w') as fh:
            # Old buy is before the live start and must be excluded.
            fh.write(json.dumps(dict(ev='fill', print_ts=50, cond='0xold',
                                     leg='no', price=0.5, size=10)) + '\n')
            fh.write(json.dumps(dict(ev='fill', print_ts=150, cond='0xnew',
                                     leg='no', price=0.5, size=4)) + '\n')
            fh.write(json.dumps(dict(ev='merge', ts=160, cond='0xnew',
                                     size=3, gain=0.5)) + '\n')
            fh.write(json.dumps(dict(ev='settle', ts=170, cond='0xnew',
                                     payout=1.0, pnl=0.2)) + '\n')
            fh.write(json.dumps(dict(ev='flatten', ts=180, cond='0xnew',
                                     size=2, price=0.4, pnl=0.1)) + '\n')
        with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
            json.dump(dict(positions={}, realized=-1.7, cash=-2.2,
                           eq_mkt=0), fh)

        result = lpr.compare(ledger_path, state_dir, since=100)
        parity = result['cash_balance_parity']
        assert abs(parity['paper_cash_delta'] - 2.8) < 1e-9, parity
        assert abs(parity['diff']) < 1e-9, parity
        assert parity['ok'] is True, parity


def test_paper_maker_fill_side_and_flatten_are_compared_to_live_orders():
    with tempfile.TemporaryDirectory() as td:
        ledger_path = os.path.join(td, 'ledger.jsonl')
        state_dir = os.path.join(td, 'paper')
        os.makedirs(state_dir)
        ledger = ll.LiveLedger(ledger_path, wallet='0xw', profile='p')
        ledger.record_fill(dict(
            id='buy1', asset_id='T1', condition_id='0xc', outcome='No',
            side='BUY', price='0.8', size='5', matched_at=100,
            status='CONFIRMED'), cycle=1)
        ledger.record_fill(dict(
            id='sell1', asset_id='T1', condition_id='0xc', outcome='No',
            side='SELL', price='0.7', size='2', matched_at=200,
            status='CONFIRMED'), cycle=2)
        with open(os.path.join(state_dir, 'events.jsonl'), 'w') as fh:
            fh.write(json.dumps(dict(
                ev='fill', ts=100, print_ts=100, cond='0xc', leg='no',
                asset='T1', price=0.8, size=5, side='SELL')) + '\n')
            fh.write(json.dumps(dict(
                ev='flatten', ts=200, cond='0xc', leg='no', price=0.7,
                size=2, pnl=0.1)) + '\n')
        with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
            json.dump(dict(positions={}, realized=0.1, cash=0, eq_mkt=0), fh)

        live_fills = lpr.load_live_fills(ledger_path, since=0)
        paper_fills = lpr.load_paper_fills(state_dir, since=0)
        assert [row['side'] for row in paper_fills] == ['BUY', 'SELL']
        matched = lpr.match_fills(live_fills, paper_fills)
        assert len(matched['matched']) == 2, matched
        assert matched['live_only'] == [] and matched['paper_only'] == []
        assert lpr.load_paper_realized(state_dir, since=0) == 0.1


def test_realized_summary_honors_since_boundary():
    with tempfile.TemporaryDirectory() as td:
        ledger_path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(ledger_path, wallet='0xw', profile='p')
        ledger.append('settlement', dict(
            condition_id='0xold', cost=5.0, payout=7.0, pnl=2.0),
            ts=50, cycle=1)
        ledger.append('settlement', dict(
            condition_id='0xnew', cost=5.0, payout=3.0, pnl=-2.0),
            ts=150, cycle=2)

        all_rows = lpr.realized_summary(ledger_path)
        since_rows = lpr.realized_summary(ledger_path, since=100)
        assert all_rows['settled_pnl'] == 0.0
        assert since_rows['settled_pnl'] == -2.0
        assert since_rows['settlement_count'] == 1


def test_strict_cash_requires_wallet_cash_balance_parity(monkeypatch):
    monkeypatch.setattr(lpr, 'compare', lambda *a, **k: dict(
        strict_ok=True,
        cash_parity=dict(ok=True),
        cash_balance_parity=dict(ok=False),
    ))

    assert lpr.main(['--ledger', 'unused', '--state-dir', 'unused',
                     '--strict-cash']) == 2


if __name__ == '__main__':
    raise SystemExit(__import__('pytest').main([__file__, '-q']))
