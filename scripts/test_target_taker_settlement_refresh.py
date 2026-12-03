#!/usr/bin/env python3
"""Tests for settlement-only refresh of frozen Stage-T forward signals."""
from __future__ import annotations

import hashlib
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib
import target_taker_settlement_refresh as refresh


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _signal(cond='0x' + 'a' * 64):
    return {
        'event': 'highest-temperature-in-test-on-november-4-2026',
        'cond': cond,
        'side': 'yes',
        'target_size': 5.0,
        'signal_price': 0.4,
        'signal_ts': 100.0,
        'exec_ts': 130.0,
        'book': {
            'yes_bid': 0.3,
            'yes_ask': 0.4,
            'yes_bid_sz': 10.0,
            'yes_ask_sz': 10.0,
            'tick': 0.001,
            'ts': 130.0,
        },
        'markets': [{'idx': 0, 'conditionId': cond}],
        '_signal_date': '2026-11-04',
        '_event_date': '2026-11-04',
        '_fresh_any': True,
    }


def _source_result(cond):
    return {
        'kind': 'target_taker_order_copy_oos_v4_signal_date',
        'status': 'EXPLORATORY_POST_HOC_SIGNAL_DATE',
        'production': 'NO-GO',
        'sample': {
            'start_date': '2026-11-04',
            'end_date': '2026-11-04',
            'settled_path': 'old.json',
            'settled_sha256': 'old-sha',
        },
        'protocol': {
            'delay_seconds': 30.0,
            'book_selection': 'first_after',
            'extra_ticks': 1.0,
            'max_slippage': 0.01,
        },
        'primary': {
            'summary_by_fee': {
                '0.0000': {'coverage': 0.0, 'fills': 1, 'requests': 1,
                           'net_worst': -2.005},
            },
            'summary': {'coverage': 0.0, 'fills': 1, 'requests': 1,
                        'net_worst': -2.005},
            'events': [],
        },
        'limitations': ['source limitation'],
    }


def _verified_market(cond, yes_wins):
    return {
        'condition_id': cond,
        'tokens': [
            {'outcome': 'Yes', 'winner': bool(yes_wins)},
            {'outcome': 'No', 'winner': not bool(yes_wins)},
        ],
    }


def _verified_row(cond, yes_wins):
    raw = _verified_market(cond, yes_wins)
    return {
        'yes': bool(yes_wins),
        'no': not bool(yes_wins),
        'raw_market': raw,
        'raw_market_sha256': pmlib.canonical_json_sha256(raw),
        'provenance': 'clob_market_response',
    }


def test_load_verified_outcomes_rejects_legacy_winner_only_rows(tmp_path):
    legacy = '0x' + '1' * 64
    verified = '0x' + '2' * 64
    path = tmp_path / 'settled.json'
    path.write_text(json.dumps({
        legacy: {'yes': True, 'no': False},
        verified: _verified_row(verified, True),
    }), encoding='utf-8')
    assert refresh.load_verified_outcomes(path) == {verified: True}


def test_build_refresh_result_uses_frozen_signal_and_current_outcome(tmp_path):
    cond = '0x' + 'a' * 64
    signals = [_signal(cond)]
    result = refresh.build_refresh_result(
        source_result=_source_result(cond),
        source_result_sha256='source-sha',
        source_signals_sha256='signals-sha',
        signals=signals,
        outcomes={cond: True},
        settled_path='settled.json',
        settled_sha256='settled-sha',
        generated_utc='2026-11-05T00:00:00Z',
    )
    summary = result['primary']['summary_by_fee']['0.0000']
    assert summary['coverage'] == pytest.approx(1.0)
    assert summary['fills'] == 1
    assert summary['buy_shares'] == pytest.approx(5.0)
    assert summary['net_worst'] == pytest.approx(5.0 - 5.0 * 0.401)
    assert result['kind'].endswith('settlement_refresh')
    assert result['status'] == 'INTERIM_SETTLEMENT_REFRESH'
    assert result['settlement_refresh']['source_signals_sha256'] == 'signals-sha'
    assert result['settlement_refresh']['settled_sha256'] == 'settled-sha'
    assert result['sample']['settled_sha256'] == 'settled-sha'
    assert result['limitations'][0] == 'source limitation'


def test_run_refresh_preserves_selected_signals_byte_for_byte(tmp_path):
    cond = '0x' + 'a' * 64
    source = tmp_path / 'source'
    source.mkdir()
    source_result = _source_result(cond)
    (source / 'result.json').write_text(
        json.dumps(source_result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    signal_bytes = (json.dumps(_signal(cond), sort_keys=True) + '\n').encode()
    (source / 'selected_signals.jsonl').write_bytes(signal_bytes)
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({cond: _verified_row(cond, True)}), encoding='utf-8')
    out = tmp_path / 'out'
    result = refresh.run_refresh(
        source_dir=source, settled_path=settled, output_dir=out)
    assert (out / 'selected_signals.jsonl').read_bytes() == signal_bytes
    assert _sha(out / 'selected_signals.jsonl') == _sha(source / 'selected_signals.jsonl')
    assert result['settlement_refresh']['source_signals_sha256'] == _sha(source / 'selected_signals.jsonl')
    assert json.loads((out / 'VERIFIED_OUTCOMES.json').read_text()) == {
        cond: {'yes': True, 'no': False}}
    assert json.loads((out / 'result.json').read_text())['kind'].endswith('settlement_refresh')
    assert json.loads((source / 'result.json').read_text()) == source_result

def test_refresh_records_effective_outcomes_for_traded_conditions_only():
    cond = '0x' + 'a' * 64
    unrelated = '0x' + 'b' * 64
    signals = [_signal(cond)]
    result = refresh.build_refresh_result(
        source_result=_source_result(cond),
        source_result_sha256='source-sha',
        source_signals_sha256='signals-sha',
        signals=signals,
        outcomes={cond: True, unrelated: False},
        settled_path='settled.json',
        settled_sha256='settled-sha',
        generated_utc='2026-11-05T00:00:00Z',
    )
    refresh_doc = result['settlement_refresh']
    assert refresh_doc['traded_conditions'] == 1
    assert refresh_doc['effective_outcomes'] == {cond: True}
    assert refresh_doc['effective_outcomes_sha256'] == pmlib.canonical_json_sha256({cond: True})

