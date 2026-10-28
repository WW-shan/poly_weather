#!/usr/bin/env python3
"""Regression tests for settlement-realized drawdown accounting."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import realized_drawdown as rd


def _payload():
    fills = [
        dict(cond='a', leg='no', price=0.80, size=10.0, ts=10.0, cause='maker'),
        dict(cond='b', leg='no', price=0.80, size=10.0, ts=20.0, cause='maker'),
        dict(cond='c', leg='no', price=0.50, size=5.0, ts=30.0, cause='maker'),
        dict(cond='c', leg='yes', price=0.40, size=5.0, ts=40.0, cause='maker'),
        dict(cond='d', leg='no', price=0.90, size=10.0, ts=50.0, cause='maker'),
    ]
    summary = dict(
        fills=len(fills), buy_cost=29.5, buy_sh=40.0,
        merged=5.0, merge_pnl=0.5, merge_cost=4.5,
        settle_pnl=-6.0, realized_total=-5.5,
        residual_sh=10.0, residual_cost=9.0, settled_cost=16.0,
        unresolved_cost=9.0, settlement_coverage=16.0 / 25.0,
        total=-5.5, positions=4,
    )
    return dict(
        name='synthetic', start='2026-10-14T12:00:00Z',
        end='2026-10-15T12:00:00Z', config={}, summary=summary,
        fills=fills,
        settled={
            'a': {'yes': True, 'no': False},
            'b': {'yes': False, 'no': True},
        },
    )


def test_realized_drawdown_books_losers_and_ignores_unresolved_cost():
    payload = _payload()
    times = {'a': 200.0, 'b': 100.0}
    result = rd.summarize_payload(payload, times, cutoff=300.0)

    assert result['realized_total'] == pytest.approx(-5.5)
    assert result['merge_pnl'] == pytest.approx(0.5)
    assert result['settle_pnl'] == pytest.approx(-6.0)
    assert result['settlement_wins'] == 1
    assert result['settlement_losses'] == 1
    assert result['gross_settlement_wins'] == pytest.approx(2.0)
    assert result['gross_settlement_losses'] == pytest.approx(-8.0)
    assert result['unresolved_cost'] == pytest.approx(9.0)
    assert result['realized_maxdd'] == pytest.approx(8.0)
    assert result['realized_min'] == pytest.approx(-5.5)
    assert result['realized_loss_from_start'] == pytest.approx(5.5)
    assert result['settlement_min'] == pytest.approx(-6.0)
    assert result['settlement_maxdd'] == pytest.approx(8.0)
    assert result['settlement_loss_from_start'] == pytest.approx(6.0)
    assert result['summary_match'] is True


def test_final_settlement_losses_are_booked_on_either_leg():
    """A definite winner does not mean our position won.

    Both a held YES that resolves NO and a held NO that resolves YES must be
    booked at zero payout, with the full position cost charged to cash P&L.
    """
    payload = _payload()
    payload['fills'] = [
        dict(cond='held_yes', leg='yes', price=0.40, size=10.0, ts=10.0),
        dict(cond='held_no', leg='no', price=0.40, size=10.0, ts=20.0),
    ]
    payload['settled'] = {
        'held_yes': {'yes': False, 'no': True},
        'held_no': {'yes': True, 'no': False},
    }
    payload['summary'] = {}

    result = rd.summarize_payload(
        payload, {'held_yes': 100.0, 'held_no': 110.0}, cutoff=300.0)

    assert result['settlement_wins'] == 0
    assert result['settlement_losses'] == 2
    assert result['settle_pnl'] == pytest.approx(-8.0)
    assert result['gross_settlement_losses'] == pytest.approx(-8.0)
    assert result['realized_total'] == pytest.approx(-8.0)
    assert result['realized_maxdd'] == pytest.approx(8.0)
    assert result['unresolved_cost'] == 0.0


def test_mark_to_market_loss_never_enters_realized_drawdown():
    """Open-position marks are not cash and must not affect the risk curve."""
    payload = _payload()
    payload['summary'].update(
        maxdd_mkt=999.0, total=-999.0, eq_mkt_end=-999.0,
        mark_pnl=-999.0, maxdd_mkt_frac=0.999)

    result = rd.summarize_payload(
        payload, {'a': 200.0, 'b': 100.0}, cutoff=300.0)

    assert result['realized_total'] == pytest.approx(-5.5)
    assert result['realized_maxdd'] == pytest.approx(8.0)
    assert result['settlement_maxdd'] == pytest.approx(8.0)
    assert result['unresolved_cost'] == pytest.approx(9.0)


def test_missing_resolution_time_is_unresolved_not_a_zero_win():
    payload = _payload()
    result = rd.summarize_payload(payload, {}, cutoff=300.0)

    assert result['settlement_wins'] == 0
    assert result['settlement_losses'] == 0
    assert result['unresolved_cost'] == pytest.approx(25.0)
    assert any('a' == row['cond'] and row['reason'] == 'missing_resolution_time'
               for row in result['unresolved'])
    assert any('b' == row['cond'] and row['reason'] == 'missing_resolution_time'
               for row in result['unresolved'])


def test_payload_summary_cannot_create_a_win_without_final_settlement():
    payload = _payload()
    payload['settled'] = {}
    payload['summary'] = dict(settle_pnl=999.0, realized_total=999.0)

    result = rd.summarize_payload(
        payload, {'a': 200.0, 'b': 100.0}, cutoff=300.0)

    assert result['settlement_wins'] == 0
    assert result['settlement_losses'] == 0
    assert result['settle_pnl'] == 0.0
    assert result['unresolved_cost'] == pytest.approx(25.0)
    assert result['summary_match'] is False


def test_fill_after_final_resolution_fails_closed():
    payload = _payload()
    payload['fills'] = [
        dict(cond='late', leg='no', price=0.80, size=10.0, ts=250.0),
    ]
    payload['settled'] = {'late': {'yes': False, 'no': True}}
    payload['summary'] = {}

    with pytest.raises(ValueError, match='after final resolution'):
        rd.summarize_payload(payload, {'late': 200.0}, cutoff=300.0)


def test_fill_after_settlement_cutoff_fails_closed():
    payload = _payload()
    payload['fills'] = [
        dict(cond='late', leg='no', price=0.80, size=10.0, ts=301.0),
    ]
    payload['settled'] = {'late': {'yes': False, 'no': True}}
    payload['summary'] = {}

    with pytest.raises(ValueError, match='after settlement cutoff'):
        rd.summarize_payload(payload, {'late': 250.0}, cutoff=300.0)


def test_same_timestamp_cashflows_are_netted_before_drawdown():
    events = [
        dict(ts=100.0, kind='settle', cond='win', pnl=10.0),
        dict(ts=100.0, kind='settle', cond='loss', pnl=-5.0),
        dict(ts=200.0, kind='settle', cond='later', pnl=-3.0),
    ]
    curve = rd._curve_stats(events)

    assert curve['peak'] == pytest.approx(5.0)
    assert curve['min'] == pytest.approx(0.0)
    assert curve['maxdd'] == pytest.approx(3.0)


def test_one_sided_or_future_winner_is_never_booked():
    payload = _payload()
    payload['settled'] = {
        'a': {'yes': True},
        'b': {'yes': False, 'no': True},
    }
    result = rd.summarize_payload(payload, {'a': 200.0, 'b': 100.0}, cutoff=150.0)

    assert result['settlement_wins'] == 1
    assert result['settlement_losses'] == 0
    reasons = {row['cond']: row['reason'] for row in result['unresolved']}
    assert reasons['a'] == 'missing_winner'


def test_resolution_after_cutoff_is_unresolved():
    payload = _payload()
    result = rd.summarize_payload(
        payload, {'a': 400.0, 'b': 100.0}, cutoff=300.0)

    assert result['settlement_wins'] == 1
    reasons = {row['cond']: row['reason'] for row in result['unresolved']}
    assert reasons['a'] == 'resolution_after_cutoff'
    assert 'b' not in reasons


def test_aggregate_exposes_worst_independent_window_drawdown():
    def window(name, fills, settled, times):
        return dict(
            name=name, start='2026-10-14T00:00:00Z',
            end='2026-10-15T00:00:00Z',
            config={'settle_cutoff': 300.0, 'exposure': 100.0},
            summary={}, fills=fills, settled=settled)

    win = window(
        'win', [dict(cond='w', leg='no', price=0.5, size=10.0, ts=10.0)],
        {'w': {'yes': False, 'no': True}}, {'w': 100.0})
    loss = window(
        'loss', [dict(cond='l', leg='no', price=0.5, size=10.0, ts=20.0)],
        {'l': {'yes': True, 'no': False}}, {'l': 110.0})
    other = window(
        'other', [dict(cond='o', leg='no', price=0.8, size=10.0, ts=30.0)],
        {'o': {'yes': True, 'no': False}}, {'o': 200.0})
    results = []
    for payload, times in ((win, {'w': 100.0}), (loss, {'l': 110.0}),
                           (other, {'o': 200.0})):
        result = rd.summarize_payload(payload, times, cutoff=300.0)
        result['path'] = payload['name'] + '.json'
        results.append(result)

    aggregate = rd.aggregate_results(results)
    assert aggregate['realized_maxdd'] == pytest.approx(13.0)
    assert aggregate['worst_realized_maxdd'] == pytest.approx(8.0)
    assert aggregate['worst_realized_maxdd_window'] == dict(
        start='2026-10-14T00:00:00Z', end='2026-10-15T00:00:00Z',
        path='other.json')
    assert aggregate['negative_windows'] == 2


def test_non_buy_fill_fails_closed_instead_of_being_booked_as_buy():
    payload = _payload()
    payload['fills'] = [dict(cond='a', leg='no', price=0.8, size=10.0,
                             ts=10.0, side='SELL')]

    with pytest.raises(ValueError, match='unsupported fill side'):
        rd.summarize_payload(payload, {'a': 200.0}, cutoff=300.0)


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-q']))
