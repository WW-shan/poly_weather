#!/usr/bin/env python3
"""Tests for the Stage-T forward settlement-readiness reporter."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_taker_forward_status as status


def _summary(*, coverage=.96, request_coverage=.8, fills=120):
    return {
        'coverage': coverage,
        'request_coverage': request_coverage,
        'fills': fills,
        'requests': 150,
        'events_with_fills': 50,
        'net_worst': 12.5,
    }


def _event(*, resolved=1, settlement=1, unresolved=None):
    return {
        'event': 'event-a',
        'resolved_conditions': resolved,
        'settlement_conditions': settlement,
        'unresolved_conditions': list(unresolved or []),
    }


def test_build_status_ready_uses_existing_protocol_gates():
    summary = _summary()
    events = [_event(resolved=96, settlement=100)]
    summary.update(coverage=96 / 100, settlement_conditions=100)
    out = status.build_status(
        result_dir='result-dir', settled_path='settled.json',
        settled_sha256='abc', summary=summary, events=events,
        stored_summary=dict(summary),
        effective_outcomes_sha256='abc',
        stored_effective_outcomes_sha256='abc')
    assert out['status'] == 'READY'
    assert out['ready_for_frozen_rerun'] is True
    assert out['resolved_conditions'] == 96
    assert out['traded_conditions'] == 100
    assert out['unresolved_condition_count'] == 0
    assert all(out['protocol_gates'].values())


def test_build_status_keeps_unresolved_conditions_and_blocks_below_95pct():
    unresolved = [{'cond': '0xabc', 'yes': 5.0, 'no': 0.0,
                   'spent': 1.0, 'max_payout': 5.0}]
    summary = _summary(coverage=.94)
    summary['settlement_conditions'] = 100
    events = [_event(resolved=94, settlement=100, unresolved=unresolved)]
    out = status.build_status(
        result_dir='result-dir', settled_path='settled.json',
        settled_sha256='abc', summary=summary, events=events,
        stored_summary=dict(summary),
        effective_outcomes_sha256='abc',
        stored_effective_outcomes_sha256='abc')
    assert out['status'] == 'DATA_BLOCKED'
    assert out['ready_for_frozen_rerun'] is False
    assert out['settlement_coverage_ready'] is False
    assert out['unresolved_condition_count'] == 1
    assert out['unresolved_conditions'][0]['condition'] == '0xabc'


def test_build_status_does_not_call_95pct_ready_when_fills_gate_is_short():
    summary = _summary(coverage=.96, fills=82)
    summary['settlement_conditions'] = 100
    events = [_event(resolved=96, settlement=100)]
    out = status.build_status(
        result_dir='result-dir', settled_path='settled.json',
        settled_sha256='abc', summary=summary, events=events,
        stored_summary=dict(summary),
        effective_outcomes_sha256='abc',
        stored_effective_outcomes_sha256='abc')
    assert out['status'] == 'DATA_BLOCKED'
    assert out['settlement_coverage_ready'] is True
    assert out['protocol_gates']['fills_ge_100'] is False
    assert out['ready_for_frozen_rerun'] is False


def test_build_status_fails_closed_on_stored_result_mismatch():
    summary = _summary(coverage=.96)
    summary['settlement_conditions'] = 100
    events = [_event(resolved=96, settlement=100)]
    stored = dict(summary, fills=999)
    out = status.build_status(
        result_dir='result-dir', settled_path='settled.json',
        settled_sha256='abc', summary=summary, events=events,
        stored_summary=stored,
        effective_outcomes_sha256='abc',
        stored_effective_outcomes_sha256='abc')
    assert out['status'] == 'INCONSISTENT'
    assert out['ready_for_frozen_rerun'] is False
    assert out['result_matches'] is False

def test_build_status_rejects_missing_stored_effective_outcome_hash():
    summary = _summary(coverage=.96)
    summary['settlement_conditions'] = 100
    events = [_event(resolved=96, settlement=100)]
    out = status.build_status(
        result_dir='result-dir', settled_path='settled.json',
        settled_sha256='abc', summary=summary, events=events,
        stored_summary=dict(summary),
        effective_outcomes_sha256='new-effective-hash',
        stored_effective_outcomes_sha256=None)
    assert out['status'] == 'INCONSISTENT'
    assert out['checks']['stored_effective_outcomes_sha256'] is False
    assert out['result_matches'] is False
    assert out['ready_for_frozen_rerun'] is False


def test_build_status_detects_effective_outcome_hash_mismatch():
    summary = _summary(coverage=.96)
    summary['settlement_conditions'] = 100
    events = [_event(resolved=96, settlement=100)]
    out = status.build_status(
        result_dir='result-dir', settled_path='settled.json',
        settled_sha256='abc', summary=summary, events=events,
        stored_summary=dict(summary),
        effective_outcomes_sha256='new-effective-hash',
        stored_effective_outcomes_sha256='old-effective-hash')
    assert out['status'] == 'INCONSISTENT'
    assert out['checks']['stored_effective_outcomes_sha256'] is False
    assert out['result_matches'] is False
    assert out['ready_for_frozen_rerun'] is False

