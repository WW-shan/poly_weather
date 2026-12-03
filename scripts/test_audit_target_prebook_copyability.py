#!/usr/bin/env python3
"""Tests for the independent Stage AD pre-book copyability audit."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/audit_target_prebook_copyability.py'
CANONICAL = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ad_prebook_copyability_2026-10-14_11-03'
)


def _load_module():
    if not SCRIPT.exists():
        raise FileNotFoundError(SCRIPT)
    spec = importlib.util.spec_from_file_location(
        'audit_target_prebook_copyability_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


@pytest.mark.skipif(not CANONICAL.is_dir(), reason='Stage AD historical artifact was purged during cleanup')
def test_reconcile_output_rejects_corrupted_prebook_feature():
    module = _load_module()
    result = json.loads((CANONICAL / 'RESULT.json').read_text())
    rows = _load_jsonl(CANONICAL / 'PREBOOK_SIGNALS.jsonl')
    corrupt = [dict(row) for row in rows]
    target = next(row for row in corrupt if row['pre_book_available'])
    target['pre_yes_ask'] = float(target['pre_yes_ask']) + 0.05
    out = module.reconcile_output(result, corrupt)
    assert out['ok'] is False
    assert any(
        'feature' in name and value is False
        for name, value in out['checks'].items())


@pytest.mark.skipif(not CANONICAL.is_dir(), reason='Stage AD historical artifact was purged during cleanup')
def test_audit_canonical_stage_ad_passes():
    module = _load_module()
    out = module.audit(CANONICAL)
    assert out['ok'] is True
    assert out['kind'] == 'audit_target_prebook_copyability_v1'
