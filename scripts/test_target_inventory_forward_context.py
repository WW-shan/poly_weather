#!/usr/bin/env python3
"""Tests for the frozen forward inventory-context replay."""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/target_inventory_forward_context.py'
PREPARED = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_u_forward_inventory_context_2026-11-04'
)
PREPARED_FILES = (
    'EVENT_METADATA.json',
    'CONVERSIONS.jsonl',
    'OPENING_INVENTORY_AUDIT.json',
    'TX_POSITIONS.jsonl',
)
pytestmark = pytest.mark.skipif(
    not all((PREPARED / name).is_file() for name in PREPARED_FILES),
    reason='purged forward inventory-context artifact is unavailable')


def _load_module():
    spec = importlib.util.spec_from_file_location(
        'target_inventory_forward_context_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _copy_prepared(tmp_path: Path) -> None:
    for name in PREPARED_FILES:
        source = PREPARED / name
        assert source.is_file(), source
        shutil.copy2(source, tmp_path / name)


def test_analyze_reproduces_frozen_forward_and_inventory_context(tmp_path):
    _copy_prepared(tmp_path)
    module = _load_module()

    result = module.analyze(out=tmp_path)

    assert result['status'] == 'DATA_BLOCKED'
    assert result['production'] == 'NO-GO'
    assert result['sample']['signals'] == 244
    assert result['sample']['events'] == 60
    assert result['sample']['conversion_rows'] == 386
    assert result['sample']['tx_positions'] == 887
    assert result['checks']['full_reproduction']['matches'] is True
    assert result['checks']['all_fee_checks_pass'] is True
    assert result['checks']['ledger_complete'] is True
    assert result['checks']['all_signals_classified'] is True
    assert result['checks']['all_checks_pass'] is True
    assert result['checks']['fill_gate'] is False
    assert result['checks']['settlement_gate'] is False
    assert result['checks']['settlement_coverage'] == pytest.approx(
        10 / 39, rel=0, abs=1e-12)

    contexts = result['signal_audit']['contexts']
    assert contexts == {
        'PRIOR_YES_ONLY': 158,
        'BOTH_SIDES': 62,
        'PRIOR_NO_ONLY': 16,
        'NO_OBSERVED_INVENTORY': 8,
    }
    assert sum(contexts.values()) == 244

    rows = result['inventory_context'].values()
    assert sum(int(row['fills']) for row in rows) == 82
    assert sum(float(row['buy_shares']) for row in rows) == pytest.approx(
        1043.704208, abs=1e-9)
    assert sum(float(row['net_worst']) for row in rows) == pytest.approx(
        -39.433826564, abs=1e-9)
    assert (tmp_path / 'RESULT.json').is_file()
    assert 'DATA_BLOCKED' in (tmp_path / 'README.md').read_text(encoding='utf-8')


def test_analyze_fails_closed_when_chain_positions_are_missing(tmp_path):
    _copy_prepared(tmp_path)
    (tmp_path / 'TX_POSITIONS.jsonl').write_text('', encoding='utf-8')
    module = _load_module()

    with pytest.raises(RuntimeError, match='missing .* chain positions'):
        module.analyze(out=tmp_path)

    assert not (tmp_path / 'RESULT.json').exists()
    audit = json.loads((tmp_path / 'AUDIT.json').read_text(encoding='utf-8'))
    assert audit['all_checks_pass'] is False
