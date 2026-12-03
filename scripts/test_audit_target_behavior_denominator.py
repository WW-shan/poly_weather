#!/usr/bin/env python3
"""Tests for the independent Stage AJ denominator auditor."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_target_behavior_denominator as audit


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = (
    ROOT / 'data/research/target_behavior_replication_2026-11-04/'
    'stage_aj_authoritative_denominator_2026-11-06')

if not ARTIFACT.is_dir():
    pytest.skip(
        'Stage AJ historical artifact was purged during cleanup',
        allow_module_level=True)


def test_stage_aj_artifact_passes_independent_audit(tmp_path):
    result = audit.audit_artifact(ARTIFACT, output=tmp_path / 'AUDIT.json')
    assert result['ok'] is True, result['failed_checks']
    assert result['recomputed']['source_fill_rows'] == 819
    assert result['recomputed']['action_rows'] == 819
    assert result['recomputed']['unique_orders'] == 788
    assert result['recomputed']['conditions'] == 241
    assert result['recomputed']['observed_fill_rows'] == 398
    assert result['recomputed']['full_two_leg_conditions'] == 57
    assert result['recomputed']['observed_two_leg_conditions'] == 32
    assert result['recomputed']['full_two_leg_observed_one'] == 16
    assert result['recomputed']['full_two_leg_observed_zero'] == 9
    assert (tmp_path / 'AUDIT.json').is_file()
