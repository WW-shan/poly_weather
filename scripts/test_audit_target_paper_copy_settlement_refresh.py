#!/usr/bin/env python3
"""Tests for the independent visible-subset settlement auditor."""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

import target_paper_copy_settlement_refresh as refresh

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/audit_target_paper_copy_settlement_refresh.py'
STAGE_AI = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ai_formal_20261105T202318Z')
READINESS = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ai_visible_settlement_readiness_20261106T0117Z')


def _load_module():
    if not SCRIPT.exists():
        raise FileNotFoundError(SCRIPT)
    spec = importlib.util.spec_from_file_location(
        'audit_target_paper_copy_settlement_refresh_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _raw_market(cond: str) -> dict:
    return {
        'condition_id': cond,
        'closed': True,
        'tokens': [
            {'outcome': 'Yes', 'winner': True},
            {'outcome': 'No', 'winner': False},
        ],
    }


def _settled_artifact(tmp_path: Path) -> Path:
    output = tmp_path / 'settled'
    refresh.run_refresh(
        STAGE_AI,
        output,
        fetch_market=lambda cond: _raw_market(cond),
        generated_utc='2026-11-07T12:00:00Z',
    )
    return output


def _copy_artifact(source: Path, tmp_path: Path) -> Path:
    destination = tmp_path / 'artifact'
    shutil.copytree(source, destination)
    return destination


@pytest.mark.skipif(
    not READINESS.is_dir(),
    reason='Stage AI readiness artifact was purged during cleanup')
def test_readiness_artifact_passes_independent_audit(tmp_path):
    module = _load_module()
    result = module.audit_artifact(READINESS, output=tmp_path / 'AUDIT.json')
    assert result['ok'] is True, result['failed_checks']
    assert result['kind'] == 'independent_target_paper_settlement_audit_v1'
    assert result['recomputed']['paper_fills'] == 58
    assert result['recomputed']['resolved_fills'] == 0
    assert result['recomputed']['unresolved_fills'] == 58
    assert result['recomputed']['net_worst'] == pytest.approx(-161.96728)
    assert result['recomputed']['net_best'] == pytest.approx(128.03272)
    assert result['recomputed']['verified_conditions'] == 0
    assert result['recomputed']['unresolved_conditions'] == 40


@pytest.mark.skipif(
    not STAGE_AI.is_dir(),
    reason='Stage AI source artifact was purged during cleanup')
def test_settled_artifact_passes_independent_audit(tmp_path):
    module = _load_module()
    artifact = _settled_artifact(tmp_path)
    result = module.audit_artifact(artifact, output=tmp_path / 'AUDIT.json')
    assert result['ok'] is True, result['failed_checks']
    assert result['recomputed']['paper_fills'] == 58
    assert result['recomputed']['resolved_fills'] == 58
    assert result['recomputed']['unresolved_fills'] == 0
    assert result['recomputed']['verified_conditions'] == 40
    assert result['recomputed']['unresolved_conditions'] == 0


@pytest.mark.skipif(
    not READINESS.is_dir(),
    reason='Stage AI readiness artifact was purged during cleanup')
def test_corrupted_pnl_is_rejected(tmp_path):
    module = _load_module()
    artifact = _copy_artifact(READINESS, tmp_path)
    pnl = json.loads((artifact / 'PAPER_PNL.json').read_text())
    pnl['net_worst'] += 1.0
    (artifact / 'PAPER_PNL.json').write_text(
        json.dumps(pnl, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    result = module.audit_artifact(artifact, output=tmp_path / 'AUDIT.json')
    assert result['ok'] is False
    assert result['checks']['pnl_net_worst_matches'] is False


@pytest.mark.skipif(
    not STAGE_AI.is_dir(),
    reason='Stage AI source artifact was purged during cleanup')
def test_invalid_cache_provenance_is_rejected(tmp_path):
    module = _load_module()
    artifact = _copy_artifact(_settled_artifact(tmp_path), tmp_path / 'copy')
    cache = json.loads((artifact / 'SETTLED_CACHE.json').read_text())
    first = sorted(cache)[0]
    cache[first]['raw_market_sha256'] = '0' * 64
    (artifact / 'SETTLED_CACHE.json').write_text(
        json.dumps(cache, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    result = module.audit_artifact(artifact, output=tmp_path / 'AUDIT.json')
    assert result['ok'] is False
    assert result['checks']['cache_provenance_valid'] is False


@pytest.mark.skipif(
    not STAGE_AI.is_dir(),
    reason='Stage AI source artifact was purged during cleanup')
def test_verified_cache_row_cannot_disappear(tmp_path):
    module = _load_module()
    artifact = _copy_artifact(_settled_artifact(tmp_path), tmp_path / 'copy')
    cache = json.loads((artifact / 'SETTLED_CACHE.json').read_text())
    first = sorted(cache)[0]
    del cache[first]
    (artifact / 'SETTLED_CACHE.json').write_text(
        json.dumps(cache, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    result = module.audit_artifact(artifact, output=tmp_path / 'AUDIT.json')
    assert result['ok'] is False
    assert result['checks']['fetch_status_matches_cache'] is False
