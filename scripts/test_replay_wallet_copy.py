import json

import pytest

import replay_wallet_copy as rwc


def _trade(ts, side, price, size=10, *, tx=None, asset='yes', cond='cond'):
    return {
        'timestamp': ts,
        'type': 'TRADE',
        'conditionId': cond,
        'asset': asset,
        'side': side,
        'price': price,
        'size': size,
        'usdcSize': price * size,
        'transactionHash': tx or f'0x{ts}{side}',
        'outcome': 'Yes' if asset == 'yes' else 'No',
    }


def test_follow_replay_applies_entry_exit_latency_and_slippage():
    trades = [
        _trade(100, 'BUY', .97, tx='0x1'),
        _trade(200, 'SELL', .99, tx='0x2'),
    ]

    result = rwc.replay_trades(
        trades,
        markets={'cond': {'yes': {'winner': True}}},
        strategy='follow',
        entry_delay=5,
        exit_delay=10,
        entry_slippage=.005,
        exit_slippage=.005,
        copy_fraction=1,
        fee_bps=0,
    )

    assert result['buy_fills'] == 1
    assert result['sell_fills'] == 1
    assert result['buy_notional'] == pytest.approx(9.75)
    assert result['sell_notional'] == pytest.approx(9.85)
    assert result['net_pnl'] == pytest.approx(.10)
    assert result['residual_shares'] == pytest.approx(0)
    assert result['completed_exits'] == 1


def test_hold_replay_settles_winning_and_losing_positions():
    trades = [
        _trade(100, 'BUY', .97, asset='yes', cond='win', tx='0x1'),
        _trade(101, 'BUY', .98, asset='no', cond='lose', tx='0x2'),
        _trade(200, 'SELL', .99, asset='yes', cond='win', tx='0x3'),
    ]
    markets = {
        'win': {'yes': {'winner': True}},
        'lose': {'no': {'winner': False}},
    }

    result = rwc.replay_trades(
        trades, markets=markets, strategy='hold', entry_delay=0,
        exit_delay=0, entry_slippage=0, exit_slippage=0,
        copy_fraction=1, fee_bps=0)

    assert result['sell_fills'] == 0
    assert result['settlement_payout'] == pytest.approx(10)
    assert result['net_pnl'] == pytest.approx(-9.5)
    assert result['residual_shares'] == pytest.approx(0)


def test_sell_that_executes_before_delayed_buy_is_skipped():
    trades = [
        _trade(100, 'BUY', .96, tx='0x1'),
        _trade(101, 'SELL', .99, tx='0x2'),
    ]

    result = rwc.replay_trades(
        trades, markets={'cond': {'yes': {'winner': False}}},
        strategy='follow', entry_delay=5, exit_delay=0,
        entry_slippage=0, exit_slippage=0,
        copy_fraction=1, fee_bps=0)

    assert result['buy_fills'] == 1
    assert result['sell_fills'] == 0
    assert result['skipped_sells'] == 1
    assert result['settlement_payout'] == pytest.approx(0)
    assert result['net_pnl'] == pytest.approx(-9.6)


def test_load_markets_accepts_wrapped_clob_records(tmp_path):
    path = tmp_path / 'markets.jsonl'
    path.write_text(json.dumps({
        'condition_id': 'cond',
        'ok': True,
        'market': {
            'condition_id': 'cond',
            'tokens': [
                {'token_id': 'yes', 'outcome': 'Yes', 'winner': True},
                {'token_id': 'no', 'outcome': 'No', 'winner': False},
            ],
        },
    }) + '\n')

    markets = rwc.load_markets([path])

    assert markets['cond']['yes']['winner'] is True
    assert markets['cond']['no']['winner'] is False


def test_replay_trades_marks_unknown_settlement_instead_of_inventing_it():
    trades = [_trade(100, 'BUY', .5, asset='missing', cond='missing')]

    result = rwc.replay_trades(
        trades, markets={}, strategy='hold', entry_delay=0, exit_delay=0,
        entry_slippage=0, exit_slippage=0, copy_fraction=1, fee_bps=0)

    assert result['residual_shares'] == pytest.approx(10)
    assert result['unresolved_shares'] == pytest.approx(10)
    assert result['settlement_payout'] == pytest.approx(0)
    assert result['net_pnl_lower'] == pytest.approx(-5)
    assert result['net_pnl_upper'] == pytest.approx(5)


def test_replay_rejects_negative_parameters():
    with pytest.raises(ValueError, match='copy_fraction'):
        rwc.replay_trades(
            [], markets={}, strategy='follow', entry_delay=0, exit_delay=0,
            entry_slippage=0, exit_slippage=0, copy_fraction=-1, fee_bps=0)


def test_load_trades_uses_observed_usdc_average_price(tmp_path):
    row = _trade(100, 'BUY', .97, size=10, tx='0x1')
    row['usdcSize'] = 9.8
    path = tmp_path / 'activity.jsonl'
    path.write_text(json.dumps(row) + '\n')

    trades = rwc.load_trades([path])

    assert trades[0]['price'] == pytest.approx(.97)
    assert trades[0]['effective_price'] == pytest.approx(.98)


def test_open_market_with_placeholder_winners_remains_unresolved(tmp_path):
    path = tmp_path / 'markets.jsonl'
    path.write_text(json.dumps({
        'condition_id': 'cond', 'ok': True,
        'market': {
            'condition_id': 'cond', 'closed': False,
            'accepting_orders': True,
            'tokens': [
                {'token_id': 'yes', 'outcome': 'Yes', 'winner': False},
                {'token_id': 'no', 'outcome': 'No', 'winner': False},
            ],
        },
    }) + '\n')
    markets = rwc.load_markets([path])
    trades = [_trade(100, 'BUY', .97, asset='no', cond='cond')]

    result = rwc.replay_trades(
        trades, markets=markets, strategy='hold', entry_delay=0,
        exit_delay=0, entry_slippage=0, exit_slippage=0,
        copy_fraction=1, fee_bps=0)

    assert result['unresolved_shares'] == pytest.approx(10)
    assert result['settlement_payout'] == pytest.approx(0)


def test_replay_tracks_peak_capital_for_buy_and_hold():
    trades = [
        _trade(100, 'BUY', .5, size=10, tx='0x1'),
        _trade(200, 'BUY', .5, size=10, tx='0x2'),
    ]

    result = rwc.replay_trades(
        trades, markets={'cond': {'yes': {'won': True, 'winner': True}}},
        strategy='hold', entry_delay=0, exit_delay=0,
        entry_slippage=0, exit_slippage=0,
        copy_fraction=1, fee_bps=0)

    assert result['peak_capital'] == pytest.approx(10)


def test_filter_trades_applies_entry_side_outcome_price_and_weather():
    trades = [
        _trade(100, 'BUY', .97, asset='no', cond='weather', tx='0x1'),
        _trade(101, 'BUY', .95, asset='no', cond='low', tx='0x2'),
        _trade(102, 'BUY', .97, asset='yes', cond='other', tx='0x3'),
        _trade(103, 'SELL', .99, asset='no', cond='weather', tx='0x4'),
    ]
    trades[0].update({'title': 'Will the highest temperature in Paris be 12°C?',
                      'eventSlug': 'highest-temperature-in-paris', 'outcome': 'No'})
    trades[1].update({'title': 'Will the highest temperature in Paris be 12°C?',
                      'eventSlug': 'highest-temperature-in-paris', 'outcome': 'No'})
    trades[2].update({'title': 'Will the highest temperature in Paris be 12°C?',
                      'eventSlug': 'highest-temperature-in-paris', 'outcome': 'Yes'})
    trades[3].update({'title': 'Will the highest temperature in Paris be 12°C?',
                      'eventSlug': 'highest-temperature-in-paris', 'outcome': 'No'})

    filtered = rwc.filter_trades(
        trades, outcomes={'no'}, min_entry_price=.96,
        max_entry_price=.98, weather_only=True)

    assert [row['transactionHash'] for row in filtered] == ['0x1', '0x4']


def test_peak_inventory_cost_tracks_open_cost_basis():
    trades = [
        _trade(100, 'BUY', .5, size=10, tx='0x1'),
        _trade(200, 'BUY', .5, size=10, tx='0x2'),
        _trade(300, 'SELL', .9, size=10, tx='0x3'),
    ]

    result = rwc.replay_trades(
        trades, markets={'cond': {'yes': {'winner': True}}},
        strategy='follow', entry_delay=0, exit_delay=0,
        entry_slippage=0, exit_slippage=0,
        copy_fraction=1, fee_bps=0)

    assert result['peak_inventory_cost'] == pytest.approx(10)


def test_load_trades_preserves_input_order_for_same_timestamp(tmp_path):
    path = tmp_path / 'activity.jsonl'
    path.write_text(''.join(json.dumps(row) + '\n' for row in [
        _trade(100, 'BUY', .9, tx='0xb'),
        _trade(100, 'BUY', .9, tx='0xa'),
    ]))

    trades = rwc.load_trades([path])

    assert [row['transactionHash'] for row in trades] == ['0xb', '0xa']


def test_run_grid_supports_independent_entry_and_exit_delays():
    trades = [
        _trade(100, 'BUY', .9, tx='0x1'),
        _trade(101, 'SELL', .95, tx='0x2'),
    ]

    results = rwc.run_grid(
        trades, markets={'cond': {'yes': {'winner': False}}},
        strategies=['follow'], delays=[0], slippages=[0],
        copy_fraction=1, fee_bps=0, max_stake=None,
        entry_delays=[5], exit_delays=[0])

    assert len(results) == 1
    assert results[0]['entry_delay'] == 5
    assert results[0]['exit_delay'] == 0
    assert results[0]['sell_fills'] == 0
    assert results[0]['skipped_sells'] == 1
