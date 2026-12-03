#!/usr/bin/env python3
"""Tests for the chain-observed target BUY paper-copy runner."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paper_copy_execution as pce
import target_chain_paper_copy as chain_copy
import target_chain_signal_latency as chain_latency
import target_paper_copy_settlement as settlement


def _signal(*, tx='0xtx1', token='t1', cond='c1', price=.03):
    return {
        'tx': tx,
        'order_hash': '0xorder1',
        'role': 'maker',
        'order_role': 'maker',
        'target_order': True,
        'token': token,
        'cond': cond,
        'leg': 'yes',
        'side': 'buy',
        'price': price,
        'size': 5.0,
        'block_number': 100,
        'log_index': 1,
        'block_ts': 1000,
        'observed_ts': 1002,
        'chain_age_seconds': 2.0,
        'fee_schedule': {
            'rate': 0.05,
            'exponent': 1,
            'takerOnly': True,
            'rebateRate': 0.25,
        },
    }


def _book(*, ask='.03', size='5'):
    return {
        'tick_size': '.01',
        'asks': [{'price': ask, 'size': size}],
        'bids': [{'price': '.01', 'size': '100'}],
    }


def test_simulate_signal_builds_settlement_compatible_attempt():
    row = chain_copy.simulate_signal(
        _signal(), _book(), ledger=pce.PaperShadowLedger())
    assert row['paper_attempt']['filled'] is True
    assert row['paper_attempt']['paper_attempted'] is True
    assert row['paper_attempt']['size'] == 5.0
    assert row['paper_attempt']['notional'] == pytest.approx(.15)
    assert row['paper_attempt']['fee'] == pytest.approx(0.00728)
    assert row['paper_attempt']['limit'] == pytest.approx(.04)


def test_shared_depth_blocks_second_paper_fill():
    ledger = pce.PaperShadowLedger()
    first = chain_copy.simulate_signal(
        _signal(tx='0xa', token='same', cond='c1'), _book(size='5'), ledger=ledger)
    second = chain_copy.simulate_signal(
        _signal(tx='0xb', token='same', cond='c1'), _book(size='5'), ledger=ledger)
    assert first['paper_attempt']['filled'] is True
    assert second['paper_attempt']['filled'] is False
    assert second['paper_attempt']['reason'] in {
        'no_best_level', 'insufficient_visible_depth'}


def test_slippage_rejects_signal_without_attempted_fill():
    row = chain_copy.simulate_signal(
        _signal(price=.01), _book(ask='.03'), ledger=pce.PaperShadowLedger())
    assert row['paper_attempt']['filled'] is False
    assert row['paper_attempt']['reason'] == 'slippage_exceeds_limit'


def test_build_artifact_is_settlement_compatible(tmp_path):
    rows = [
        chain_copy.simulate_signal(
            _signal(tx='0xa'), _book(size='10'),
            ledger=pce.PaperShadowLedger()),
        chain_copy.simulate_signal(
            _signal(tx='0xb', token='t2', cond='c2'), _book(size='2'),
            ledger=pce.PaperShadowLedger()),
    ]
    artifact = tmp_path / 'artifact'
    chain_copy.write_artifact(artifact, rows, started_ts=1000, ended_ts=1010)
    assert (artifact / 'SIGNALS.jsonl').is_file()
    assert (artifact / 'PAPER_FILLS.jsonl').is_file()
    assert (artifact / 'UNIVERSE.jsonl').is_file()
    assert (artifact / 'SHA256SUMS').is_file()

    empty_cache = tmp_path / 'empty_cache.json'
    empty_cache.write_text('{}\n', encoding='utf-8')
    result = settlement.settle_paper_copy(
        artifact, settled_cache=empty_cache,
        output=artifact / 'PAPER_PNL.json',
        generated_utc='2026-11-06T02:00:00Z',
    )
    assert result['paper_fills'] == 1
    assert result['unresolved_fills'] == 1
    assert result['pnl_label'] == 'PNL_PENDING'


def test_artifact_records_no_submission_boundary(tmp_path):
    artifact = tmp_path / 'artifact'
    chain_copy.write_artifact(
        artifact, [], started_ts=1000, ended_ts=1010)
    summary = json.loads((artifact / 'SUMMARY.json').read_text())
    assert summary['orders_submitted'] == 0
    assert summary['live_account_orders_signed'] == 0
    assert summary['read_only'] is True
    assert summary['paper_fills'] == 0


def test_fee_schedule_index_uses_observed_snapshot_and_both_tokens(tmp_path):
    history = tmp_path / 'universe_hist.jsonl'
    history.write_text(json.dumps({
        'ts': 1000,
        'rows': [{
            'yes': 't1', 'no': 't2', 'feesEnabled': True,
            'feeSchedule': {
                'rate': 0.01, 'exponent': 1,
                'takerOnly': True, 'rebateRate': 0.25,
            },
        }],
    }) + '\n', encoding='utf-8')

    schedules = chain_latency.load_fee_schedules(history)

    assert schedules['t1']['rate'] == pytest.approx(0.01)
    assert schedules['t2']['rate'] == pytest.approx(0.01)
    assert schedules['t1']['observed_ts'] == pytest.approx(1000)


def test_summary_counts_book_available_attempts_not_only_fills(tmp_path):
    ledger = pce.PaperShadowLedger()
    rows = [
        chain_copy.simulate_signal(_signal(tx='0xfill'), _book(), ledger=ledger),
        chain_copy.simulate_signal(
            _signal(tx='0xreject', price=.01), _book(ask='.03'), ledger=ledger),
        chain_copy.simulate_signal(
            _signal(tx='0xnobook', token='t3', cond='c3'), None, ledger=ledger),
    ]
    artifact = tmp_path / 'artifact'
    chain_copy.write_artifact(artifact, rows, started_ts=1000, ended_ts=1010)
    summary = json.loads((artifact / 'SUMMARY.json').read_text())
    assert summary['paper_attempts'] == 2
    assert summary['paper_fills'] == 1


def test_append_jsonl_persists_each_signal_for_long_runs(tmp_path):
    path = tmp_path / 'SIGNALS.partial.jsonl'
    chain_copy._append_jsonl(path, {'tx': '0xa', 'n': 1})
    chain_copy._append_jsonl(path, {'tx': '0xb', 'n': 2})
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert rows == [{'tx': '0xa', 'n': 1}, {'tx': '0xb', 'n': 2}]
