#!/usr/bin/env python3
"""Tests for resolved-vs-unresolved forward attribution."""
from __future__ import annotations

import os
import sys

import pytest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_forward_resolution_attribution as audit


ROOT = Path(__file__).resolve().parents[1]
POOLED = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_t_forward_pooled_settlement_refresh_2026-11-06T0100Z')


def _fill(*, size, price, payout, cond):
    return {
        'size': size,
        'price': price,
        'cond': cond,
        'payout_unit': payout,
    }


def test_attribute_event_results_separates_resolved_and_unresolved():
    events = [
        {'event': 'a', 'fills_detail': [
            _fill(size=10, price=.2, payout=1.0, cond='a1'),
            _fill(size=5, price=.8, payout=0.0, cond='a2'),
        ]},
        {'event': 'b', 'fills_detail': [
            _fill(size=7, price=.5, payout=None, cond='b1'),
        ]},
    ]
    result = audit.attribute_event_results(events)
    overall = result['overall']
    assert overall['fills'] == 3
    assert overall['buy_shares'] == 22.0
    assert overall['buy_cost'] == 9.5
    assert overall['resolved_fills'] == 2
    assert overall['resolved_shares'] == 15.0
    assert overall['resolved_cost'] == 6.0
    assert overall['resolved_pnl'] == 4.0
    assert overall['unresolved_fills'] == 1
    assert overall['unresolved_shares'] == 7.0
    assert overall['unresolved_cost'] == 3.5
    assert overall['unresolved_max_payout'] == 7.0
    assert overall['net_worst'] == 0.5
    assert overall['net_best'] == 7.5
    assert result['event_concentration']['positive_events'] == 1
    assert result['event_concentration']['negative_events'] == 0


def test_attribute_counts_fill_and_condition_wins_separately():
    events = [{'event': 'a', 'fills_detail': [
        _fill(size=2, price=.2, payout=1.0, cond='winner'),
        _fill(size=3, price=.3, payout=1.0, cond='winner'),
        _fill(size=4, price=.8, payout=0.0, cond='loser'),
    ]}]
    result = audit.attribute_event_results(events)
    overall = result['overall']
    assert overall['winning_fills'] == 2
    assert overall['losing_fills'] == 1
    assert overall['winning_conditions'] == 1
    assert overall['losing_conditions'] == 1


def test_pooled_forward_refresh_attribution_matches_source(tmp_path):
    if not POOLED.is_dir():
        pytest.skip('purged pooled forward refresh artifact is unavailable')
    result = audit.run(POOLED, tmp_path / 'attribution', label='pooled-test')
    assert result['checks']['all_checks_pass'] is True
    assert result['overall']['fills'] == 92
    assert result['overall']['resolved_fills'] == 68
    assert result['overall']['unresolved_fills'] == 24
    assert result['overall']['winning_conditions'] == 2
    assert result['overall']['losing_conditions'] == 31
    assert result['overall']['resolved_pnl'] == pytest.approx(-2.109913204)
    assert result['overall']['net_worst'] == pytest.approx(-30.130166564)
    assert result['overall']['net_best'] == pytest.approx(428.613167436)
    assert result['status'] == 'DATA_BLOCKED'
    assert (tmp_path / 'attribution' / 'FILLS.jsonl').is_file()
    assert (tmp_path / 'attribution' / 'RESULT.json').is_file()
