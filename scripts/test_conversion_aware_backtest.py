import math

import pytest

import conversion_aware_backtest as cab


def _event():
    return {
        'event': 'highest-temperature-in-test-on-october-22-2026',
        'city': 'test',
        'end': '2026-10-22T12:00:00Z',
        'end_ts': 1792670400.0,
        'markets': [
            {'cond': f'0x{i:064x}', 'bucket': f'{i}°C', 'idx': i, 'bucket_value': i}
            for i in range(6)
        ],
    }


def _selected():
    return {
        'event': _event()['event'],
        'city': 'test',
        'end': _event()['end'],
        'end_ts': _event()['end_ts'],
        'decision_ts': _event()['end_ts'] - 30 * 3600,
        'coverage': 1.0,
        'range_start': 0,
        'range_score': 1.0,
        'selected': [
            {'cond': f'0x{i:064x}', 'bucket': f'{i}°C', 'idx': i,
             'decision_yes_mid': mid}
            for i, mid in enumerate([0.05, 0.10, 0.30, 0.10, 0.05])
        ],
    }


def test_choose_conversion_bits_uses_highest_decision_mid_and_tiebreak():
    selected = _selected()
    bits = cab.choose_conversion_bits(selected)
    assert bits == [2, 1]


def test_completed_basket_accounting_inside_range_has_no_tail_payout():
    selected = _selected()
    settled = {row['cond']: {'yes': row['idx'] == 2, 'no': row['idx'] != 2}
               for row in selected['selected']}
    out = cab.account_completed_basket(
        selected, settled, no_cost=20.0, amount=5.0,
        conversion_bits=[2, 1], fee_per_share=0.0,
    )
    assert out['pair_floor'] == pytest.approx(0.0)
    assert out['tail_payout'] == pytest.approx(0.0)
    assert out['net_pnl'] == pytest.approx(0.0)
    assert out['completed'] is True


def test_completed_basket_accounting_outside_range_has_tail_payout():
    selected = _selected()
    settled = {row['cond']: {'yes': row['idx'] == 5, 'no': row['idx'] != 5}
               for row in selected['selected']}
    # The sixth bucket is not in selected; add it as the unselected winner.
    settled['0x' + '05' * 32] = {'yes': True, 'no': False}
    out = cab.account_completed_basket(
        selected, settled, no_cost=20.0, amount=5.0,
        conversion_bits=[2, 1], fee_per_share=0.0,
        unselected_conditions=['0x' + '05' * 32],
    )
    assert out['pair_floor'] == pytest.approx(0.0)
    assert out['tail_payout'] == pytest.approx(5.0)
    assert out['net_pnl'] == pytest.approx(5.0)


def test_completed_basket_unresolved_bounds_are_explicit():
    selected = _selected()
    settled = {}
    out = cab.account_completed_basket(
        selected, settled, no_cost=20.0, amount=5.0,
        conversion_bits=[2, 1], fee_per_share=0.0,
        unselected_conditions=['0x' + '05' * 32],
    )
    assert out['unresolved_tail_shares'] == pytest.approx(5.0)
    assert out['all_unresolved_win_pnl'] == pytest.approx(5.0)
    assert out['all_unresolved_loss_pnl'] == pytest.approx(0.0)


def test_fee_stress_reduces_net_by_expected_share_legs():
    selected = _selected()
    settled = {row['cond']: {'yes': row['idx'] == 2, 'no': row['idx'] != 2}
               for row in selected['selected']}
    out = cab.account_completed_basket(
        selected, settled, no_cost=20.0, amount=5.0,
        conversion_bits=[2, 1], fee_per_share=0.01,
    )
    # 5 buy legs + 1 conversion + 3 merge legs, 5 shares each.
    assert out['fees'] == pytest.approx(0.01 * 5 * 9)
    assert out['net_pnl'] == pytest.approx(-0.45)


def test_bootstrap_ci_is_deterministic_and_event_level():
    values = [1.0, -1.0, 2.0, 3.0]
    a = cab.bootstrap_ci(values, draws=1000, seed=42)
    b = cab.bootstrap_ci(values, draws=1000, seed=42)
    assert a == b
    assert a[0] <= a[1]


def test_simulate_no_basket_fills_only_after_decision():
    event = _event()
    selected = _selected()
    books = {}
    times = {}
    for row in selected['selected']:
        cond = row['cond']
        books[cond] = [(
            selected['decision_ts'] + 1,
            {'yes_bid': 0.10, 'yes_ask': 0.20, 'no_bid': 0.80, 'no_ask': 0.90},
        )]
        times[cond] = [selected['decision_ts'] + 1]
    settled = {row['cond']: {'yes': row['idx'] == 2, 'no': row['idx'] != 2}
               for row in selected['selected']}
    settled['0x' + '05' * 32] = {'yes': False, 'no': True}
    asset_map = {f'asset-{row["cond"]}-no': (row['cond'], 'no')
                 for row in selected['selected']}
    prints = []
    for row in selected['selected']:
        prints.append({
            'ts': selected['decision_ts'] + 2,
            'cond': row['cond'],
            'asset': f'asset-{row["cond"]}-no',
            'side': 'SELL', 'price': 0.80, 'size': 5.0,
        })
    out = cab.simulate_no_basket(
        event, selected, books, times, prints, settled, asset_map,
        size_shares=5.0, event_cap=25.0, fee_per_share=0.0, fill_fraction=1.0,
    )
    assert out['all_selected_filled'] is True
    assert out['fill_count'] == 5
    assert out['completed'] is True
    assert out['pair_floor'] == pytest.approx(-0.025)

    early = [dict(row, ts=selected['decision_ts'] - 1) for row in prints]
    out2 = cab.simulate_no_basket(
        event, selected, books, times, early, settled, asset_map,
        size_shares=5.0, event_cap=25.0, fee_per_share=0.0, fill_fraction=1.0,
    )
    assert out2['all_selected_filled'] is False
    assert out2['fill_count'] == 0
