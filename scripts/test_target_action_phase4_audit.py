import json
from pathlib import Path

import pytest

import target_action_phase4_audit as audit
import target_action_phase4_economics as phase4


def _fixture(tmp_path):
    phase2 = tmp_path / 'phase2'
    phase2.mkdir()
    rows = [
        {
            'filled': True, 'condition': '0xc1', 'order_hash': '0x1',
            'decision_ts': 1_800_000_000, 'target_shares': 10.0,
            'target_price': 0.2, 'target_vwap': 0.2,
            'filled_shares': 10.0, 'notional': 2.0, 'fee': 0.02,
            'vwap': 0.2, 'slippage_vs_target': 0.0,
        },
        {
            'filled': True, 'condition': '0xc2', 'order_hash': '0x2',
            'decision_ts': 1_800_000_001, 'target_shares': 5.0,
            'target_price': 0.6, 'target_vwap': 0.6,
            'filled_shares': 5.0, 'notional': 3.0, 'fee': 0.0,
            'vwap': 0.6, 'slippage_vs_target': 0.0,
        },
        {'filled': False, 'condition': '0xc3', 'reason': 'no_book'},
    ]
    (phase2 / 'EXECUTION_RESULTS_DELAY_30.jsonl').write_text(
        ''.join(json.dumps(row) + '\n' for row in rows))
    (phase2 / 'PHASE2_RESULT.json').write_text(json.dumps({
        'execution_summary': {'30': {
            'fills': 2, 'filled_shares': 15.0,
            'buy_notional': 5.0, 'public_fee': 0.02}},
        'gate': {'minimum_fills': 100},
        'boundaries': {
            'exact_own_order_lifecycle': 'DATA_BLOCKED',
            'exact_own_queue_position': 'DATA_BLOCKED',
            'private_fee_receipts': 'DATA_BLOCKED',
        },
    }))
    settled = tmp_path / 'settled.json'
    universe = tmp_path / 'universe.json'
    phase1 = tmp_path / 'phase1.json'
    settled.write_text(json.dumps({'settled': {'0xc1': {
        'yes': True, 'no': False}}}))
    universe.write_text(json.dumps([
        {'conditionId': '0xc1', 'event': 'event-a', 'bucket': '10C',
         'end': '2026-11-25T12:00:00Z'},
        {'conditionId': '0xc2', 'event': 'event-b', 'bucket': '11C',
         'end': '2026-11-25T12:00:00Z'},
    ]))
    phase1.write_text(json.dumps({
        'status': 'PHASE1_COMPLETE_BEHAVIOR_GATE_PASSED',
        'behavior_gate': {'status': 'BEHAVIOR_GATE_PASSED'},
        'independent_audit': {'status': 'PASS'},
    }))
    out = tmp_path / 'out'
    phase4.run(
        phase2_dir=phase2,
        settled_path=settled,
        universe_path=universe,
        phase1_result_path=phase1,
        output_dir=out,
        now_utc='2026-11-25T04:50:00Z',
        command='unit-test',
    )
    return out, phase2, settled, universe


def test_independent_audit_recomputes_raw_fill_economics(tmp_path):
    out, phase2, settled, universe = _fixture(tmp_path)

    result = audit.audit_run(
        run_dir=out,
        phase2_dir=phase2,
        settled_path=settled,
        universe_path=universe,
        now_utc='2026-11-25T04:51:00Z',
    )

    assert result['status'] == 'PASS'
    assert result['failed_checks'] == []
    assert result['metrics']['fills'] == 2
    assert result['metrics']['settled_conditions'] == 1
    assert result['metrics']['settlement_coverage'] == pytest.approx(0.5)
    assert result['metrics']['net_worst'] == pytest.approx(4.98)
    assert result['metrics']['net_best'] == pytest.approx(9.98)


def test_independent_audit_detects_tampered_summary(tmp_path):
    out, phase2, settled, universe = _fixture(tmp_path)
    summary_path = out / 'SUMMARY.json'
    summary = json.loads(summary_path.read_text())
    summary['unresolved_bounds']['zero_payout_net'] = -1.0
    summary_path.write_text(json.dumps(summary))

    result = audit.audit_run(
        run_dir=out,
        phase2_dir=phase2,
        settled_path=settled,
        universe_path=universe,
        now_utc='2026-11-25T04:51:00Z',
    )

    assert result['status'] == 'FAIL'
    assert 'summary_zero_payout_bound_matches_raw' in result['failed_checks']
