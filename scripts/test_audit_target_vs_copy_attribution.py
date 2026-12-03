#!/usr/bin/env python3
"""Tests for the independent Stage AC output audit."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/audit_target_vs_copy_attribution.py'
CANONICAL = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_ac_target_vs_copy_attribution_2026-10-14_11-03'
)
pytestmark = pytest.mark.skipif(
    not (CANONICAL / 'RESULT.json').is_file(),
    reason='purged Stage AC canonical attribution is unavailable')


def _load_module():
    if not SCRIPT.exists():
        raise FileNotFoundError(SCRIPT)
    spec = importlib.util.spec_from_file_location(
        'audit_target_vs_copy_attribution_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def test_reconcile_output_rejects_corrupted_copy_fill():
    module = _load_module()
    result = json.loads((CANONICAL / 'RESULT.json').read_text())
    targets = _load_jsonl(CANONICAL / 'TARGET_SIGNALS.jsonl')
    fills = _load_jsonl(CANONICAL / 'COPY_FILLS.jsonl')
    corrupt = [dict(row) for row in fills]
    sample = corrupt[0]['sample']
    reference = result['samples'][sample]['copy_fill_counterfactual']['copy_net_worst']
    corrupt[0]['copy_net_worst'] += 1.0
    out = module.reconcile_output(result, targets, corrupt)
    assert out['ok'] is False
    assert any(
        'copy' in name and value is False
        for name, value in out['checks'].items())
    assert out['recomputed']['samples'][sample][
        'copy_fill_counterfactual']['copy_net_worst'] != reference


def test_audit_canonical_output_passes():
    module = _load_module()
    out = module.audit(CANONICAL)
    assert out['ok'] is True
    assert out['kind'] == 'audit_target_vs_copy_attribution_v1'
    assert out['checks']['all_checks_pass'] is True
