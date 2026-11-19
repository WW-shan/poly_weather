import pytest

import analyze_wallet_activity as awa


def _trade(ts, side, size, usdc, *, asset='no', cond='cond', outcome='No'):
    return {
        'timestamp': ts, 'type': 'TRADE', 'conditionId': cond,
        'asset': asset, 'side': side, 'size': size, 'usdcSize': usdc,
        'price': usdc / size if size else 0, 'outcome': outcome,
        'eventSlug': 'highest-temperature-in-paris-may-1',
        'title': 'Will the highest temperature in Paris be 12°C?',
    }


def test_summarize_wallet_reconciles_condition_and_fill_level_pnl():
    activity = [
        _trade(100, 'BUY', 10, 9.7),
        _trade(110, 'SELL', 5, 4.95),
    ]
    markets = {'cond': {'no': {'winner': True, 'settled': True}}}

    result = awa.summarize_wallet(activity, markets)

    assert result['trade_count'] == 2
    assert result['condition_count'] == 1
    assert result['condition_pnl'] == pytest.approx(.25)
    assert result['positive_conditions'] == 1
    assert result['positive_pnl_sum'] == pytest.approx(.25)
    assert result['mean_condition_pnl'] == pytest.approx(.25)
    assert result['band_hold_pnl']['0.95-0.97'] == pytest.approx(.3)
    assert result['fifo_matches'] == 1
    assert result['median_hold_seconds'] == pytest.approx(10)
    assert result['hold_within_10s'] == 1
    assert result['daily'][0]['pnl'] == pytest.approx(.25)
    assert result['cities']['Paris']['pnl'] == pytest.approx(.25)


def test_summarize_wallet_excludes_open_markets_from_settlement():
    activity = [_trade(100, 'BUY', 10, 9.7)]
    markets = {'cond': {'no': {'winner': False, 'settled': False}}}

    result = awa.summarize_wallet(activity, markets)

    assert result['unresolved_shares'] == pytest.approx(10)
    assert result['condition_pnl'] == pytest.approx(-9.7)
    assert result['unresolved_cost'] == pytest.approx(9.7)


def test_summarize_wallet_books_settlement_on_gamma_close_date():
    activity = [
        _trade(100, 'BUY', 10, 9.7),
        _trade(110, 'SELL', 5, 4.95),
    ]
    markets = {'cond': {'no': {'winner': True, 'settled': True}}}

    result = awa.summarize_wallet(
        activity, markets, resolution_times={'cond': 100000})

    assert result['cash_daily'] == [
        {'date': '1970-01-01', 'pnl': pytest.approx(-4.75)},
        {'date': '1970-01-02', 'pnl': pytest.approx(5.0)},
    ]
    assert result['realized_green_days'] == 1
    assert result['realized_red_days'] == 1
