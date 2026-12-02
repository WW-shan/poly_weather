from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).with_name('autofinish_final_confirmation.py')
SPEC = importlib.util.spec_from_file_location('autofinish_under_test', SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def _stop(**overrides):
    value = {
        'received_ts': 100_000.0,
        'session_complete': True,
        'session_clean': True,
        'registered_tokens': 10,
        'ready_tokens': 10,
        'final_token_count': 10,
        'fee_schedule_status': 'complete',
        'missing_fee_schedule_tokens': 0,
        'cache_stats': {
            'stale_changes': 0,
            'server_time_regressions': 0,
            'large_server_time_regressions': 0,
            'buffer_drops': 0,
            'repair_required_tokens': 0,
        },
        'health': {'gaps': 0, 'reconnects': 0, 'errors': []},
    }
    value.update(overrides)
    return value


def test_stop_gate_requires_natural_clean_full_session():
    assert MODULE.validate_stop(_stop(), 13_600.0)['status'] == 'PASS'
    bad = MODULE.validate_stop(_stop(cache_stats={
        'stale_changes': 1,
        'server_time_regressions': 1,
        'large_server_time_regressions': 1,
        'buffer_drops': 0,
        'repair_required_tokens': 0,
    }), 13_600.0)
    assert bad['status'] == 'FAIL'
    assert 'zero_stale_changes' in bad['failed_checks']


def test_target_taker_gate_requires_every_frozen_threshold():
    gate = {
        'status': 'EXECUTION_GATE_PASSED',
        'primary_delay_seconds': 30.0,
        'minimum_request_coverage': 0.5,
        'minimum_fills': 100,
        'request_coverage': 0.50,
        'fills': 100,
        'fee_schedule_coverage': 1.0,
        'book_reconciliation_coverage': 1.0,
        'limit_and_shared_depth_audit': 1.0,
        'live_account_orders_signed': 0,
        'orders_submitted': 0,
        'settlement_used': False,
        'production': 'NO-GO',
    }
    status, checks = MODULE.gate_result(gate, {'status': 'PASS'})
    assert status == 'COMPLETED'
    assert all(checks.values())
    status, checks = MODULE.gate_result({**gate, 'fills': 99}, {'status': 'PASS'})
    assert status == 'DATA_INCOMPLETE_EXECUTION'
    assert checks['fills'] is False
    status, checks = MODULE.gate_result({**gate, 'orders_submitted': 1}, {'status': 'PASS'})
    assert status == 'DATA_INCOMPLETE_EXECUTION'
    assert checks['zero_orders_submitted'] is False
    status, checks = MODULE.gate_result({**gate, 'minimum_fills': 1}, {'status': 'PASS'})
    assert status == 'DATA_INCOMPLETE_EXECUTION'
    assert checks['frozen_minimum_fills'] is False
