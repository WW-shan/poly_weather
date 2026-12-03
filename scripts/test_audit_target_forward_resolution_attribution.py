#!/usr/bin/env python3
"""Tests for the independent forward-resolution attribution auditor."""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/audit_target_forward_resolution_attribution.py'
POOLED = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_t_forward_pooled_resolution_attribution_2026-11-06T0100Z')

if not POOLED.is_dir():
    pytest.skip(
        'Stage T historical artifact was purged during cleanup',
        allow_module_level=True)


def _load_module():
    if not SCRIPT.exists():
        raise FileNotFoundError(SCRIPT)
    spec = importlib.util.spec_from_file_location(
        'audit_target_forward_resolution_attribution_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def _copy_artifact(tmp_path: Path) -> Path:
    artifact = tmp_path / 'attribution'
    artifact.mkdir()
    for name in ('RESULT.json', 'FILLS.jsonl'):
        shutil.copy2(POOLED / name, artifact / name)
    return artifact


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        ''.join(json.dumps(row, sort_keys=True) + '\n' for row in rows),
        encoding='utf-8',
    )


def test_pooled_attribution_passes_independent_audit(tmp_path):
    module = _load_module()
    result = module.audit_artifact(POOLED, output=tmp_path / 'AUDIT.json')
    assert result['ok'] is True, result['failed_checks']
    assert result['kind'] == 'independent_target_forward_resolution_attribution_audit_v1'
    assert result['recomputed']['fills'] == 92
    assert result['recomputed']['resolved_fills'] == 68
    assert result['recomputed']['unresolved_fills'] == 24
    assert result['recomputed']['resolved_pnl'] == pytest.approx(-2.109913204)
    assert result['recomputed']['net_worst'] == pytest.approx(-30.130166564)
    assert result['recomputed']['net_best'] == pytest.approx(428.613167436)
    assert result['recomputed']['settlement_coverage'] == pytest.approx(33 / 41)
    assert result['recomputed']['traded_conditions'] == 41
    assert result['checks']['conditions_total_matches_source'] is True
    assert (tmp_path / 'AUDIT.json').is_file()


def test_audit_rejects_corrupted_fill_cost(tmp_path):
    module = _load_module()
    artifact = _copy_artifact(tmp_path)
    rows = _load_jsonl(artifact / 'FILLS.jsonl')
    rows[0]['cost'] += 1.0
    _write_jsonl(artifact / 'FILLS.jsonl', rows)

    result = module.audit_artifact(artifact, output=tmp_path / 'AUDIT.json')
    assert result['ok'] is False
    assert result['checks']['fill_cost_identity'] is False
    assert result['checks']['overall_buy_cost_matches'] is False


def test_audit_rejects_mixed_outcomes_within_condition(tmp_path):
    module = _load_module()
    artifact = _copy_artifact(tmp_path)
    rows = _load_jsonl(artifact / 'FILLS.jsonl')

    target_cond = next(
        cond for cond, count in _condition_counts(rows).items()
        if count > 1
    )
    row = next(
        row for row in rows
        if row['cond'] == target_cond and row['resolved']
    )
    row['payout_unit'] = 1.0
    row['pnl'] = row['size'] - row['cost']
    row['net_worst'] = row['pnl']
    row['net_best'] = row['pnl']
    _write_jsonl(artifact / 'FILLS.jsonl', rows)

    result = module.audit_artifact(artifact, output=tmp_path / 'AUDIT.json')
    assert result['ok'] is False
    assert result['checks']['condition_outcomes_consistent'] is False


def _condition_counts(rows: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        cond = str(row['cond'])
        counts[cond] = counts.get(cond, 0) + 1
    return counts


def test_audit_fails_closed_when_source_audit_is_missing(tmp_path):
    module = _load_module()
    artifact = _copy_artifact(tmp_path)
    result_doc = json.loads((artifact / 'RESULT.json').read_text())
    result_doc.pop('source_audit', None)
    (artifact / 'RESULT.json').write_text(
        json.dumps(result_doc, indent=2, sort_keys=True) + '\n',
        encoding='utf-8',
    )

    result = module.audit_artifact(artifact, output=tmp_path / 'AUDIT.json')
    assert result['ok'] is False
    assert result['checks']['source_summary_reproduced'] is False
    assert result['checks']['source_hashes_valid'] is False
    assert result['source_result_error']
