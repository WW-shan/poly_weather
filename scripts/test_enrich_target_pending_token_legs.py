#!/usr/bin/env python3
"""Tests for post-hoc Stage AE token-to-YES/NO enrichment."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/enrich_target_pending_token_legs.py'
COND = '0x' + '11' * 32
TOKEN_YES = '101'
TOKEN_NO = '102'


def _load_module():
    if not SCRIPT.exists():
        raise FileNotFoundError(SCRIPT)
    spec = importlib.util.spec_from_file_location('enrich_pending_legs_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _market(condition=COND):
    return {
        'condition_id': condition,
        'question': 'Will the test be YES?',
        'tokens': [
            {'token_id': TOKEN_YES, 'outcome': 'Yes'},
            {'token_id': TOKEN_NO, 'outcome': 'No'},
        ],
    }


def _signal(token=TOKEN_YES, condition=COND, leg=None):
    return {
        'tx': '0x' + 'aa' * 32, 'order_hash': '0x' + 'bb' * 32,
        'role': 'taker', 'token': token, 'condition': condition,
        'leg': leg, 'side': 'buy', 'target_price': .20,
        'copyable_pre': True, 'copyable_post': False,
    }


def test_enrich_signals_resolves_missing_leg_without_overwriting_live_leg():
    module = _load_module()
    rows, summary = module.enrich_signals(
        [_signal(), _signal(token=TOKEN_NO, leg='no')], [_market()])
    assert rows[0]['leg'] is None
    assert rows[0]['resolved_leg'] == 'yes'
    assert rows[0]['leg_source'] == 'clob_market'
    assert rows[1]['resolved_leg'] == 'no'
    assert rows[1]['leg_source'] == 'asset_index'
    assert summary['missing_original'] == 1
    assert summary['resolved_missing'] == 1
    assert summary['unresolved_missing'] == 0


def test_enrich_signals_leaves_unknown_token_unresolved():
    module = _load_module()
    rows, summary = module.enrich_signals(
        [_signal(token='999')], [_market()])
    assert rows[0]['resolved_leg'] is None
    assert rows[0]['leg_source'] == 'unresolved'
    assert summary['unresolved_missing'] == 1


def test_enrich_summary_groups_copyability_by_resolved_leg():
    module = _load_module()
    rows, summary = module.enrich_signals([
        _signal(token=TOKEN_YES),
        _signal(token=TOKEN_NO),
    ], [_market()])
    assert rows[0]['resolved_leg'] == 'yes'
    assert rows[1]['resolved_leg'] == 'no'
    assert summary['by_leg']['yes'] == {
        'events': 1, 'pre_copyable': 1, 'post_copyable': 0}
    assert summary['by_leg']['no'] == {
        'events': 1, 'pre_copyable': 1, 'post_copyable': 0}


def test_resolve_leg_rejects_market_condition_mismatch():
    module = _load_module()
    with pytest.raises(ValueError, match='condition'):
        module.resolve_leg(TOKEN_YES, '0x' + 'ff' * 32, _market())
