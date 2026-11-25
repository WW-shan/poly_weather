import json
from pathlib import Path

import pytest

import target_action_phase4_economics as phase4


def _fill(**overrides):
    row = {
        'filled': True,
        'condition': '0xc1',
        'event': 'event-a',
        'bucket': '10C',
        'order_hash': '0x1',
        'decision_ts': 1_800_000_000,
        'target_shares': 10.0,
        'target_price': 0.2,
        'target_vwap': 0.2,
        'filled_shares': 10.0,
        'notional': 2.0,
        'fee': 0.02,
        'vwap': 0.2,
        'slippage_vs_target': 0.0,
    }
    row.update(overrides)
    return row


def test_unresolved_fill_reports_zero_and_full_payout_bounds():
    row = phase4.fill_economics(_fill(), outcome_yes=None)

    assert row['resolved'] is False
    assert row['payout'] is None
    assert row['net_worst'] == pytest.approx(-2.02)
    assert row['net_best'] == pytest.approx(7.98)
    assert row['zero_fee_net_worst'] == pytest.approx(-2.0)
    assert row['zero_fee_net_best'] == pytest.approx(8.0)
    assert row['one_cent_fee_net_worst'] == pytest.approx(-2.1)
    assert row['one_cent_fee_net_best'] == pytest.approx(7.9)


def test_official_outcome_requires_exact_boolean_yes_no_pair():
    assert phase4.official_outcome_yes({'yes': True, 'no': False}) is True
    assert phase4.official_outcome_yes({'yes': False, 'no': True}) is False
    assert phase4.official_outcome_yes(None) is None

    for invalid in (
        {},
        {'yes': True},
        {'yes': 1, 'no': 0},
        {'yes': True, 'no': True},
        {'yes': None, 'no': None},
    ):
        with pytest.raises(ValueError):
            phase4.official_outcome_yes(invalid)


def test_settled_yes_fill_uses_exact_payout_and_cost_stresses():
    row = phase4.fill_economics(_fill(), outcome_yes=True)

    assert row['resolved'] is True
    assert row['payout'] == pytest.approx(10.0)
    assert row['net'] == pytest.approx(7.98)
    assert row['net_worst'] == pytest.approx(7.98)
    assert row['net_best'] == pytest.approx(7.98)
    assert row['zero_fee_net'] == pytest.approx(8.0)
    assert row['one_cent_fee_net'] == pytest.approx(7.9)
    assert row['one_cent_slippage_net'] == pytest.approx(7.88)


def test_aggregate_and_concentration_leave_top_cost_group():
    rows = [
        phase4.fill_economics(_fill(), None),
        phase4.fill_economics(_fill(
            condition='0xc2', event='event-b', order_hash='0x2',
            filled_shares=5.0, notional=3.0, fee=0.0), None),
        phase4.fill_economics(_fill(
            condition='0xc3', event='event-b', order_hash='0x3',
            filled_shares=4.0, notional=4.0, fee=0.0), None),
    ]
    aggregate = phase4.aggregate_economics(rows)
    assert aggregate['fills'] == 3
    assert aggregate['conditions'] == 3
    assert aggregate['events'] == 2
    assert aggregate['filled_shares'] == pytest.approx(19.0)
    assert aggregate['buy_notional'] == pytest.approx(9.0)
    assert aggregate['public_fee'] == pytest.approx(0.02)
    assert aggregate['net_worst'] == pytest.approx(-9.02)
    assert aggregate['net_best'] == pytest.approx(9.98)

    by_condition = phase4.concentration(rows, 'condition')
    assert by_condition['groups'] == 3
    assert by_condition['top1_group'] == '0xc3'
    assert by_condition['top1_cost_share'] == pytest.approx(4.0 / 9.02)
    assert by_condition['top5_cost_share'] == pytest.approx(1.0)
    assert by_condition['leave_top1_worst'] == pytest.approx(-5.02)
    assert by_condition['leave_top1_best'] == pytest.approx(9.98)

    by_event = phase4.concentration(rows, 'event')
    assert by_event['groups'] == 2
    assert by_event['top1_group'] == 'event-b'
    assert by_event['top1_cost_share'] == pytest.approx(7.0 / 9.02)
    assert by_event['leave_top1_worst'] == pytest.approx(-2.02)
    assert by_event['leave_top1_best'] == pytest.approx(7.98)


def test_economics_cannot_promote_with_incomplete_sample_or_settlement():
    blockers = phase4.promotion_blockers(
        fills=11, minimum_fills=100,
        settled_conditions=3, total_conditions=4,
        settlement_coverage=0.75, minimum_reporting_settlement_coverage=0.95)
    assert blockers == [
        'minimum_fills_not_met',
        'settlement_coverage_below_reporting_gate',
        'not_all_conditions_officially_settled',
    ]
    assert phase4.promotion_blockers(
        fills=100, minimum_fills=100,
        settled_conditions=4, total_conditions=4,
        settlement_coverage=1.0, minimum_reporting_settlement_coverage=0.95,
    ) == []


def test_run_writes_auditable_pnl_pending_artifacts(tmp_path):
    phase2 = tmp_path / 'phase2'
    phase2.mkdir()
    rows = [
        _fill(),
        _fill(condition='0xc2', event='event-b', order_hash='0x2',
              filled_shares=5.0, notional=3.0, fee=0.0),
        {'filled': False, 'condition': '0xc3', 'reason': 'no_book'},
    ]
    (phase2 / 'EXECUTION_RESULTS_DELAY_30.jsonl').write_text(
        ''.join(json.dumps(row) + '\n' for row in rows))
    (phase2 / 'PHASE2_RESULT.json').write_text(json.dumps({
        'execution_summary': {'30': {
            'fills': 2, 'filled_shares': 15.0, 'buy_notional': 5.0,
            'public_fee': 0.02}},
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

    result = phase4.run(
        phase2_dir=phase2,
        settled_path=settled,
        universe_path=universe,
        phase1_result_path=phase1,
        output_dir=out,
        now_utc='2026-11-25T04:50:00Z',
        command='unit-test',
    )

    assert result['status'] == 'PHASE4_COMPLETE_ECONOMICS_PNL_PENDING'
    assert result['verdicts']['economics'] == 'ECONOMICS_DATA_INCOMPLETE'
    assert result['verdicts']['pnl'] == 'PNL_PENDING'
    assert result['verdicts']['production'] == 'NO-GO'
    assert result['safety']['orders_submitted'] == 0
    assert result['safety']['live_account_orders_signed'] == 0
    for name in (
        'PROTOCOL.md', 'PREREG.json', 'LAUNCH.json', 'RUN_STATUS.json',
        'SETTLEMENT_AUDIT.json', 'SOURCE_AUDIT.json',
        'FILL_ECONOMICS.jsonl', 'CONDITION_ECONOMICS.json',
        'EVENT_ECONOMICS.json', 'SUMMARY.json', 'PHASE4_RESULT.json',
        'README.md', 'SHA256SUMS',
    ):
        assert (out / name).is_file()
