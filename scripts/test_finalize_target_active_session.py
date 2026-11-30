from __future__ import annotations

import importlib.util
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parent.parent
    / 'data' / 'research' / 'target_behavior_replication_2026-11-04'
    / 'continuous' / 'target_active_l2_universe_20261129T231603Z'
    / 'artifacts' / 'finalize_target_active_session.py'
)


def _module():
    spec = importlib.util.spec_from_file_location(
        'finalize_target_active_session_under_test', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _last(**overrides):
    continuity = {
        'physical_connections': 5,
        'physical_disconnects': 1,
        'recovered_transport_losses': 1,
        'uncovered_transport_losses': 0,
        'redundancy_degraded_events': 1,
        'replicas_per_shard': 2,
        'redundancy_ready': True,
        'lane_reconnects': 1,
        'replica_duplicates': 9,
        'replica_bootstrap_superseded': 2,
        'replica_reorder_pending': 0,
        'continuity_events_valid': True,
        'continuity_event_count': 1,
        'covered_continuity_event_count': 1,
        'uncovered_continuity_event_count': 0,
    }
    continuity.update(overrides)
    return {
        'boundary_gap_count': 0,
        'boundary_reconnect_count': 0,
        'boundary_health_error_count': 0,
        'boundary_continuity': continuity,
    }


def test_continuity_gate_accepts_fully_covered_physical_shutdown():
    gate = _module().continuity_gate(_last())

    assert gate['status'] == 'PASS'
    assert gate['checks']['replicas_per_shard_2'] is True
    assert gate['checks']['physical_disconnect_accounting_complete'] is True
    assert gate['evidence']['recovered_transport_losses'] == 1


def test_continuity_gate_rejects_uncovered_or_missing_lane_evidence():
    module = _module()
    uncovered = module.continuity_gate(_last(
        uncovered_transport_losses=1,
        uncovered_continuity_event_count=1,
        recovered_transport_losses=0,
        covered_continuity_event_count=0,
    ))
    assert uncovered['status'] == 'FAIL'
    assert uncovered['checks']['zero_uncovered_transport_losses'] is False
    assert uncovered['checks']['zero_uncovered_continuity_events'] is False

    missing = module.continuity_gate({'boundary_gap_count': 0})
    assert missing['status'] == 'FAIL'
    assert missing['checks']['continuity_fields_complete'] is False
