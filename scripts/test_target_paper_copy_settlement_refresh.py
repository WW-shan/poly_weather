#!/usr/bin/env python3
"""Tests for the Stage AI visible-signal settlement refresh."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib
import target_paper_copy_settlement_refresh as refresh
import target_paper_copy_settlement as settlement

ROOT = Path(__file__).resolve().parents[1]
STAGE_AI = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ai_formal_20261105T202318Z')
pytestmark = pytest.mark.skipif(
    not (STAGE_AI / 'PAPER_FILLS.jsonl').is_file(),
    reason='purged Stage AI settlement artifact is unavailable')


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def _paper_conditions() -> list[str]:
    rows = _load_jsonl(STAGE_AI / 'PAPER_FILLS.jsonl')
    return sorted({str(row.get('condition') or row.get('cond')).lower()
                   for row in rows})


def _raw_market(cond: str, *, yes: bool = True) -> dict:
    return {
        'condition_id': cond,
        'closed': True,
        'tokens': [
            {'outcome': 'Yes', 'winner': yes},
            {'outcome': 'No', 'winner': not yes},
        ],
    }


def _fetch_all_closed(cond: str) -> dict:
    return _raw_market(cond, yes=True)


def _legacy_weather_fee(signal: dict) -> float:
    attempt = signal['paper_attempt']
    schedule = {
        'rate': 0.05, 'exponent': 1,
        'takerOnly': True, 'rebateRate': 0.25,
    }
    return float(settlement.pce.sweep_fee(
        attempt['level_allocations'], fee_schedule=schedule))


def test_refresh_settles_all_visible_paper_fills_with_provenance(tmp_path):
    result = refresh.run_refresh(
        STAGE_AI,
        tmp_path / 'settled',
        fetch_market=_fetch_all_closed,
        generated_utc='2026-11-07T12:00:00Z',
    )

    assert result['fetch_audit']['requested_conditions'] == 40
    assert result['fetch_audit']['verified_conditions'] == 40
    assert result['pnl']['paper_fills'] == 58
    assert result['pnl']['paper_fees'] == pytest.approx(sum(
        _legacy_weather_fee(row)
        for row in _load_jsonl(STAGE_AI / 'SIGNALS.jsonl')
        if row.get('paper_attempt', {}).get('filled') is True))
    assert result['pnl']['resolved_fills'] == 58
    assert result['pnl']['unresolved_fills'] == 0
    assert result['pnl']['status'] in {
        'PNL_POSITIVE_EXPLORATORY', 'PNL_NEGATIVE', 'PNL_FLAT'}
    assert result['pnl']['verified_outcome_count'] == 40

    cache = json.loads((tmp_path / 'settled' / 'SETTLED_CACHE.json').read_text())
    assert len(cache) == 40
    for cond in _paper_conditions():
        assert pmlib.resolution_provenance(cond, cache[cond])['status'] == 'verified'
        assert cache[cond]['provenance'] == 'clob_market_response'
        assert len(cache[cond]['raw_market_sha256']) == 64
    assert (tmp_path / 'settled' / 'PAPER_PNL.json').is_file()
    assert (tmp_path / 'settled' / 'EFFECTIVE_SETTLEMENTS.json').is_file()
    assert (tmp_path / 'settled' / 'SHA256SUMS').is_file()


def test_refresh_keeps_unresolved_market_out_of_verified_cache(tmp_path):
    first = _paper_conditions()[0]

    def fetch(cond):
        if cond == first:
            return {'condition_id': cond, 'closed': False, 'tokens': [
                {'outcome': 'Yes', 'winner': False},
                {'outcome': 'No', 'winner': False},
            ]}
        return _raw_market(cond, yes=False)

    result = refresh.run_refresh(
        STAGE_AI,
        tmp_path / 'settled',
        fetch_market=fetch,
        generated_utc='2026-11-07T12:00:00Z',
    )
    cache = json.loads((tmp_path / 'settled' / 'SETTLED_CACHE.json').read_text())
    assert first not in cache
    assert result['fetch_audit']['verified_conditions'] == 39
    assert result['fetch_audit']['unresolved_conditions'] == 1
    assert result['pnl']['unresolved_fills'] > 0
    assert result['pnl']['pnl_label'] == 'PNL_PENDING'


def test_refresh_records_fetch_error_and_fails_closed(tmp_path):
    first = _paper_conditions()[0]

    def fetch(cond):
        if cond == first:
            raise RuntimeError('rpc offline')
        return _raw_market(cond, yes=True)

    result = refresh.run_refresh(
        STAGE_AI,
        tmp_path / 'settled',
        fetch_market=fetch,
        generated_utc='2026-11-07T12:00:00Z',
    )
    assert result['fetch_audit']['error_conditions'] == 1
    assert result['fetch_audit']['statuses'][first]['status'] == 'error'
    cache = json.loads((tmp_path / 'settled' / 'SETTLED_CACHE.json').read_text())
    assert first not in cache


def test_sha_manifest_covers_output_files(tmp_path):
    refresh.run_refresh(
        STAGE_AI,
        tmp_path / 'settled',
        fetch_market=_fetch_all_closed,
        generated_utc='2026-11-07T12:00:00Z',
    )
    manifest = tmp_path / 'settled' / 'SHA256SUMS'
    lines = manifest.read_text().splitlines()
    assert lines
    for line in lines:
        digest, relative = line.split('  ', 1)
        path = tmp_path / 'settled' / relative.removeprefix('./')
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
