from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import pmlib
import target_paper_copy_settlement as settlement


COND = '0x' + 'a' * 64
COND2 = '0x' + 'b' * 64
EVENT = 'highest-temperature-in-test-on-november-5-2026'


def _verified_row(cond: str, yes_wins: bool) -> dict:
    raw = {
        'condition_id': cond,
        'tokens': [
            {'outcome': 'Yes', 'winner': bool(yes_wins)},
            {'outcome': 'No', 'winner': not bool(yes_wins)},
        ],
    }
    return {
        'yes': bool(yes_wins),
        'no': not bool(yes_wins),
        'raw_market': raw,
        'raw_market_sha256': pmlib.canonical_json_sha256(raw),
        'provenance': 'clob_market_response',
    }


def _signal(
    *,
    fill: bool = True,
    cond: str = COND,
    leg: str = 'yes',
    reconciled: bool = True,
    tx: str = '0xtx',
    order_hash: str = '0xorder',
    price: float = 0.30,
    size: float = 5.0,
) -> dict:
    allocations = [{'price': price, 'size': size}] if fill else []
    notional = price * size if fill else 0.0
    fee = round(size * 0.05 * price * (1 - price), 5) if fill else 0.0
    return {
        'tx': tx,
        'order_hash': order_hash,
        'role': 'taker',
        'side': 'buy',
        'leg': leg,
        'condition': cond,
        'cond': cond,
        'target_price': price,
        'receipt_ok': reconciled,
        'target_fill_reconciled': reconciled,
        'paper_attempt': {
            'paper_status': 'filled' if fill else 'insufficient_visible_depth',
            'filled': bool(fill),
            'size': size,
            'level_allocations': allocations,
            'notional': notional,
            'fee': fee,
            'fee_schedule': {
                'rate': 0.05,
                'exponent': 1,
                'takerOnly': True,
                'rebateRate': 0.25,
            },
        },
    }


def _event_map(*conditions):
    return {cond: EVENT for cond in conditions}


def test_loaded_outcomes_use_only_verified_rows(tmp_path):
    path = tmp_path / 'settled.json'
    path.write_text(json.dumps({
        COND: _verified_row(COND, True),
        COND2: {'yes': True, 'no': False},
    }), encoding='utf-8')
    assert settlement.load_verified_outcomes(path) == {COND: True}


def test_resolved_winner_pnl_charges_exact_weather_fee():
    result = settlement.evaluate_paper_pnl(
        [_signal(price=0.30)], outcomes={COND: True},
        event_by_condition=_event_map(COND))
    fill = result['fills'][0]
    assert fill['outcome_yes'] is True
    assert fill['payout'] == pytest.approx(5.0)
    assert fill['all_in_cost'] == pytest.approx(1.5525)
    assert fill['net_worst'] == pytest.approx(3.4475)
    assert fill['net_best'] == pytest.approx(3.4475)
    assert result['net_resolved'] == pytest.approx(3.4475)
    assert result['net_worst'] == pytest.approx(3.4475)
    assert result['pnl_label'] == 'PNL_POSITIVE_EXPLORATORY'


def test_resolved_loser_pnl_is_negative_after_fee():
    result = settlement.evaluate_paper_pnl(
        [_signal(price=0.30)], outcomes={COND: False},
        event_by_condition=_event_map(COND))
    assert result['fills'][0]['payout'] == pytest.approx(0.0)
    assert result['net_worst'] == pytest.approx(-1.5525)
    assert result['pnl_label'] == 'PNL_NEGATIVE'


def test_unresolved_fill_remains_in_denominator_with_zero_and_full_payout_bounds():
    result = settlement.evaluate_paper_pnl(
        [_signal(price=0.30)], outcomes={},
        event_by_condition=_event_map(COND))
    fill = result['fills'][0]
    assert fill['outcome_yes'] is None
    assert fill['unresolved'] is True
    assert fill['net_worst'] == pytest.approx(-1.5525)
    assert fill['net_best'] == pytest.approx(3.4475)
    assert result['unresolved_fills'] == 1
    assert result['net_worst'] == pytest.approx(-1.5525)
    assert result['net_best'] == pytest.approx(3.4475)
    assert result['pnl_label'] == 'PNL_PENDING'


def test_event_level_aggregation_keeps_multiple_conditions_in_one_event():
    signals = [
        _signal(cond=COND, leg='yes', tx='0x1', order_hash='0x1'),
        _signal(cond=COND2, leg='no', tx='0x2', order_hash='0x2'),
    ]
    result = settlement.evaluate_paper_pnl(
        signals, outcomes={COND: True, COND2: False},
        event_by_condition=_event_map(COND, COND2))
    assert len(result['events']) == 1
    event = result['events'][0]
    assert event['event'] == EVENT
    assert event['fills'] == 2
    assert event['shares'] == pytest.approx(10.0)
    assert event['net_worst'] == pytest.approx(2 * (5.0 - 1.5525))
    assert result['resolved_conditions'] == 2


def test_unreconciled_paper_fill_is_reported_but_not_counted_as_target_pnl():
    result = settlement.evaluate_paper_pnl(
        [_signal(reconciled=False)], outcomes={COND: True},
        event_by_condition=_event_map(COND))
    assert result['paper_fills'] == 0
    assert result['excluded_unreconciled_fills'] == 1
    assert result['fills'] == []


def test_stored_fee_mismatch_fails_closed():
    signal = _signal()
    signal['paper_attempt']['fee'] = 0.0
    with pytest.raises(ValueError, match='fee'):
        settlement.evaluate_paper_pnl(
            [signal], outcomes={COND: True},
            event_by_condition=_event_map(COND))


def test_fee_uses_stored_point_in_time_rate_and_exponent():
    signal = _signal(price=0.30, size=5.0)
    signal['paper_attempt']['fee_schedule'] = {
        'rate': 0.01,
        'exponent': 1,
        'takerOnly': True,
        'rebateRate': 0.25,
    }
    signal['paper_attempt']['fee'] = 0.0105
    result = settlement.evaluate_paper_pnl(
        [signal], outcomes={COND: True},
        event_by_condition=_event_map(COND))
    assert result['fills'][0]['fee'] == pytest.approx(0.0105)


def test_missing_fee_schedule_fails_closed():
    signal = _signal()
    signal['paper_attempt'].pop('fee_schedule')
    with pytest.raises(ValueError, match='fee_schedule'):
        settlement.evaluate_paper_pnl(
            [signal], outcomes={COND: True},
            event_by_condition=_event_map(COND))


def test_settle_artifact_writes_pnl_and_effective_settlements(tmp_path):
    artifact = tmp_path / 'artifact'
    artifact.mkdir()
    signal = _signal()
    (artifact / 'SIGNALS.jsonl').write_text(
        json.dumps(signal, sort_keys=True) + '\n', encoding='utf-8')
    fill_row = {
        **signal['paper_attempt'], 'tx': signal['tx'],
        'order_hash': signal['order_hash'], 'role': signal['role'],
        'side': signal['side'], 'leg': signal['leg'],
        'condition': signal['condition'], 'target_price': signal['target_price'],
        'receipt_ok': True, 'target_fill_reconciled': True,
    }
    (artifact / 'PAPER_FILLS.jsonl').write_text(
        json.dumps(fill_row, sort_keys=True) + '\n', encoding='utf-8')
    (artifact / 'UNIVERSE.jsonl').write_text(json.dumps({
        'token': '111', 'condition_id': COND, 'event': EVENT,
        'leg': 'yes',
    }) + '\n', encoding='utf-8')
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({COND: _verified_row(COND, True)}), encoding='utf-8')

    result = settlement.settle_paper_copy(
        artifact, settled_cache=settled,
        generated_utc='2026-11-05T00:00:00Z')

    assert result['paper_fills'] == 1
    assert result['net_worst'] == pytest.approx(3.4475)
    pnl = json.loads((artifact / 'PAPER_PNL.json').read_text())
    effective = json.loads((artifact / 'EFFECTIVE_SETTLEMENTS.json').read_text())
    assert pnl['net_worst'] == pytest.approx(3.4475)
    assert pnl['entry_selection']['outcome_filtering'] is False
    assert effective['conditions'][COND]['status'] == 'verified'
    assert effective['conditions'][COND]['yes'] is True
    assert (artifact / 'SHA256SUMS').is_file()
    manifest_text = (artifact / 'SHA256SUMS').read_text()
    for name in ('PAPER_PNL.json', 'EFFECTIVE_SETTLEMENTS.json'):
        assert name in manifest_text
    for line in manifest_text.splitlines():
        digest, relative = line.split('  ', 1)
        path = artifact / relative.removeprefix('./')
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


def test_outcome_absence_is_recorded_as_unresolved_provenance(tmp_path):
    artifact = tmp_path / 'artifact'
    artifact.mkdir()
    signal = _signal()
    (artifact / 'SIGNALS.jsonl').write_text(
        json.dumps(signal, sort_keys=True) + '\n', encoding='utf-8')
    fill_row = {
        **signal['paper_attempt'], 'tx': signal['tx'],
        'order_hash': signal['order_hash'], 'role': signal['role'],
        'side': signal['side'], 'leg': signal['leg'],
        'condition': signal['condition'], 'target_price': signal['target_price'],
        'receipt_ok': True, 'target_fill_reconciled': True,
    }
    (artifact / 'PAPER_FILLS.jsonl').write_text(
        json.dumps(fill_row, sort_keys=True) + '\n', encoding='utf-8')
    (artifact / 'UNIVERSE.jsonl').write_text(json.dumps({
        'token': '111', 'condition_id': COND, 'event': EVENT,
        'leg': 'yes',
    }) + '\n', encoding='utf-8')
    settled = tmp_path / 'settled.json'
    settled.write_text(json.dumps({COND: {'yes': True, 'no': False}}), encoding='utf-8')
    result = settlement.settle_paper_copy(
        artifact, settled_cache=settled,
        generated_utc='2026-11-05T00:00:00Z')
    effective = json.loads((artifact / 'EFFECTIVE_SETTLEMENTS.json').read_text())
    assert result['paper_fills'] == 1
    assert result['unresolved_fills'] == 1
    assert effective['conditions'][COND]['status'] == 'legacy'
    assert effective['conditions'][COND]['yes'] is None
