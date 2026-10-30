#!/usr/bin/env python3
"""Tests for target_fair_edge attribution helpers."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_fair_edge as tfe


TARGET = tfe.TARGET_WALLET


def buy_row(**overrides):
    row = dict(
        proxyWallet=TARGET, transactionHash='0xtx', timestamp=100,
        type='TRADE', side='BUY', conditionId='c1', asset='a1',
        outcome='Yes', size=5, price=0.2,
    )
    row.update(overrides)
    return row


def test_point_in_time_uses_latest_snapshot_within_max_age():
    ledger = {'c1': [(100.0, 0.20), (200.0, 0.25), (400.0, 0.40)]}
    assert tfe.point_in_time(ledger, 'c1', 250.0, max_age=60.0) == 0.25
    assert tfe.point_in_time(ledger, 'c1', 250.0, max_age=40.0) is None
    assert tfe.point_in_time(ledger, 'c1', 99.0, max_age=60.0) is None
    assert tfe.point_in_time(ledger, 'missing', 250.0, max_age=60.0) is None


def test_point_in_time_rejects_snapshot_after_fill():
    ledger = {'c1': [(100.0, 0.20), (101.0, 0.90)]}
    assert tfe.point_in_time(ledger, 'c1', 100.0, max_age=60.0) == 0.20


def test_model_edge_is_side_aware():
    assert abs(tfe.model_edge('yes', price=0.20, p_yes=0.25) - 0.05) < 1e-12
    assert abs(tfe.model_edge('no', price=0.80, p_yes=0.25) + 0.05) < 1e-12


def test_match_fill_uses_outcome_and_hold_to_settlement_pnl():
    fill = dict(cond='c1', ts=100, side='no', size=10.0, price=0.80)
    won = tfe.match_fill(fill, {'c1': [(100.0, 0.25)]},
                         {'c1': {'yes': False, 'no': True}}, max_age=60.0)
    assert won['won'] is True
    assert abs(won['pnl'] - 2.0) < 1e-12
    assert abs(won['model_pnl'] - (-0.5)) < 1e-12

    lost_fill = dict(fill, side='yes', price=0.20)
    lost = tfe.match_fill(lost_fill, {'c1': [(100.0, 0.25)]},
                          {'c1': {'yes': False, 'no': True}}, max_age=60.0)
    assert lost['won'] is False
    assert abs(lost['pnl'] + 2.0) < 1e-12
    assert abs(lost['model_pnl'] - 0.5) < 1e-12


def test_load_target_fills_deduplicates_shared_window_boundary(tmp_path):
    row = buy_row()
    p1 = tmp_path / 'one.jsonl'
    p2 = tmp_path / 'two.jsonl'
    p1.write_text(json.dumps(row) + '\n')
    p2.write_text(json.dumps(row) + '\n')
    rows = tfe.load_target_fills([str(p1), str(p2)])
    assert len(rows) == 1
    assert rows[0]['side'] == 'yes'


def test_load_target_fills_rejects_missing_inputs(tmp_path):
    with pytest.raises(FileNotFoundError):
        tfe.load_target_fills([str(tmp_path / 'missing*.jsonl')])


def test_load_target_fills_skips_sells_and_unknown_sides(tmp_path):
    rows = [
        buy_row(transactionHash='0x1', asset='a1'),
        buy_row(transactionHash='0x2', asset='a1', side='SELL'),
        buy_row(transactionHash='0x3', asset='a2', outcome='Maybe'),
    ]
    p = tmp_path / 'activity.jsonl'
    p.write_text('\n'.join(json.dumps(r) for r in rows) + '\n')
    loaded = tfe.load_target_fills([str(p)])
    assert [r['side'] for r in loaded] == ['yes']


def test_load_target_fills_rejects_wrong_wallet(tmp_path):
    p = tmp_path / 'activity.jsonl'
    p.write_text(json.dumps(buy_row(proxyWallet='0xother')) + '\n')
    with pytest.raises(ValueError, match='wallet'):
        tfe.load_target_fills([str(p)])


def test_load_target_fills_rejects_nonfinite_and_malformed_rows(tmp_path):
    bad_number = tmp_path / 'bad-number.jsonl'
    bad_number.write_text(json.dumps(buy_row(size=float('nan'))) + '\n')
    with pytest.raises(ValueError, match='size'):
        tfe.load_target_fills([str(bad_number)])

    malformed = tmp_path / 'malformed.jsonl'
    malformed.write_text('{not-json}\n')
    with pytest.raises(ValueError, match='bad JSON'):
        tfe.load_target_fills([str(malformed)])


def test_load_ledger_uses_last_write_for_same_second(tmp_path):
    p = tmp_path / 'ledger.jsonl'
    p.write_text('\n'.join([
        json.dumps(dict(ts=200, cond='c1', p=0.25)),
        json.dumps(dict(ts=100, cond='c2', p=0.75)),
        json.dumps(dict(ts=100, cond='c1', p=0.20)),
        json.dumps(dict(ts=100, cond='c1', p=0.80)),
    ]) + '\n')
    ledger = tfe.load_ledger(p, {'c1'})
    assert ledger == {'c1': [(100.0, 0.80), (200.0, 0.25)]}


def test_load_ledger_rejects_out_of_range_probability(tmp_path):
    p = tmp_path / 'ledger.jsonl'
    p.write_text(json.dumps(dict(ts=100, cond='c1', p=1.2)) + '\n')
    with pytest.raises(ValueError, match='out of range'):
        tfe.load_ledger(p, {'c1'})


def test_match_fills_reports_coverage_and_unmatched_reasons():
    fills = [
        dict(cond='c1', ts=100, side='yes', size=5.0, price=0.2),
        dict(cond='c2', ts=101, side='yes', size=5.0, price=0.2),
        dict(cond='c3', ts=102, side='yes', size=5.0, price=0.2),
        dict(cond='c4', ts=103, side='yes', size=5.0, price=0.2),
    ]
    ledger = {
        'c1': [(100.0, 0.25)],
        'c2': [(0.0, 0.25)],
        'c4': [(103.0, 0.25)],
    }
    outcomes = {
        'c1': {'yes': True, 'no': False},
        'c2': {'yes': True, 'no': False},
        'c3': {'yes': True, 'no': False},
    }
    matched, coverage = tfe.match_fills(fills, ledger, outcomes, max_age=60.0)
    assert len(matched) == 1
    assert coverage['loaded'] == 4
    assert coverage['matched'] == 1
    assert coverage['match_rate'] == 0.25
    assert coverage['unmatched_reasons'] == {
        'stale_ledger_snapshot': 1,
        'no_final_outcome': 1,
        'no_ledger_snapshot': 1,
    }
    assert coverage['matched_date_range'] == ['1970-01-01', '1970-01-01']


def test_summary_reports_actual_and_model_edge_per_share():
    rows = [
        dict(side='no', price=0.80, size=10.0, pnl=2.0, model_pnl=-0.5, won=True),
        dict(side='no', price=0.90, size=5.0, pnl=-4.5, model_pnl=1.0, won=False),
    ]
    total = tfe.summarize(rows)
    assert total['fills'] == 2
    assert total['shares'] == 15.0
    assert abs(total['actual'] - (-2.5)) < 1e-12
    assert abs(total['actual_c'] - (-16.666666666666668)) < 1e-9
    assert abs(total['model'] - 0.5) < 1e-12
    assert abs(total['model_c'] - 3.3333333333333335) < 1e-9


def test_model_edge_band_includes_exact_one():
    rows = [dict(side='yes', price=0.0, size=1.0, pnl=1.0,
                 model_pnl=1.0, won=True, model_edge=1.0)]
    groups = tfe.grouped_summary(rows, 'model_edge', tfe.MODEL_EDGE_BANDS)
    assert groups['>10c']['fills'] == 1


if __name__ == '__main__':
    raise SystemExit('run with pytest')
