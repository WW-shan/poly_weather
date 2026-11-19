import pytest

import replay_wallet_public_tape as rpt


def _target(ts, side, price, size=10, *, asset='no', tx=None):
    return {
        'timestamp': ts, 'type': 'TRADE', 'conditionId': 'cond',
        'asset': asset, 'side': side, 'price': price, 'size': size,
        'usdcSize': price * size,
        'transactionHash': tx or f'target-{ts}-{side}',
    }


def _print(ts, side, price, size=5, *, asset='no', tx=None):
    return {
        'timestamp': ts, 'conditionId': 'cond', 'asset': asset,
        'side': side, 'price': price, 'size': size,
        'transactionHash': tx or f'print-{ts}-{side}',
    }


def test_public_tape_fills_from_later_opposite_side_print_only():
    targets = [
        _target(100, 'BUY', .90, tx='t1'),
        _target(200, 'SELL', .95, tx='t2'),
    ]
    prints = [
        _print(100, 'BUY', .90),
        _print(102, 'SELL', .905),
        _print(205, 'BUY', .955),
    ]

    result = rpt.replay_public_tape(
        targets, prints, {'cond': {'no': {'winner': True, 'settled': True}}},
        strategy='follow', entry_delay=0, exit_delay=0,
        max_wait=300, participation=.5, entry_slippage=.01,
        exit_slippage=.01, copy_fraction=1, fee_bps=0)

    assert result['entry_fills'] == 1
    assert result['entry_shares'] == pytest.approx(2.5)
    assert result['entry_notional'] == pytest.approx(2.5 * .91)
    assert result['exit_fills'] == 1
    assert result['exit_shares'] == pytest.approx(2.5)
    assert result['exit_notional'] == pytest.approx(2.5 * .94)
    assert result['net_pnl'] == pytest.approx(2.5 * .03)


def test_print_before_delayed_request_activation_is_not_used():
    targets = [_target(100, 'BUY', .90)]
    prints = [
        _print(101, 'SELL', .90),
        _print(106, 'SELL', .92),
    ]

    result = rpt.replay_public_tape(
        targets, prints, {'cond': {'no': {'winner': True, 'settled': True}}},
        strategy='hold', entry_delay=5, exit_delay=0,
        max_wait=300, participation=1, entry_slippage=.03,
        exit_slippage=0, copy_fraction=1, fee_bps=0)

    assert result['entry_fills'] == 1
    assert result['entry_notional'] == pytest.approx(5 * .93)


def test_requests_expire_after_max_wait():
    targets = [_target(100, 'BUY', .90)]
    prints = [_print(410, 'SELL', .90)]

    result = rpt.replay_public_tape(
        targets, prints, {'cond': {'no': {'winner': False, 'settled': True}}},
        strategy='hold', entry_delay=0, exit_delay=0,
        max_wait=300, participation=1, entry_slippage=.01,
        exit_slippage=0, copy_fraction=1, fee_bps=0)

    assert result['entry_fills'] == 0
    assert result['unfilled_entries'] == 1
    assert result['net_pnl'] == pytest.approx(0)


def test_shared_print_capacity_is_not_reused_across_requests():
    targets = [
        _target(100, 'BUY', .90, tx='t1'),
        _target(101, 'BUY', .90, tx='t2'),
    ]
    prints = [_print(102, 'SELL', .90, size=5)]

    result = rpt.replay_public_tape(
        targets, prints, {'cond': {'no': {'winner': True, 'settled': True}}},
        strategy='hold', entry_delay=0, exit_delay=0,
        max_wait=300, participation=.5, entry_slippage=0,
        exit_slippage=0, copy_fraction=1, fee_bps=0)

    assert result['entry_fills'] == 1
    assert result['entry_shares'] == pytest.approx(2.5)
    assert result['zero_fill_entries'] == 1


def test_sell_request_waits_for_inventory_from_delayed_buy():
    targets = [
        _target(100, 'BUY', .90, tx='t1'),
        _target(101, 'SELL', .95, tx='t2'),
    ]
    prints = [
        _print(103, 'BUY', .95),
        _print(106, 'SELL', .90),
        _print(108, 'BUY', .96),
    ]

    result = rpt.replay_public_tape(
        targets, prints, {'cond': {'no': {'winner': True, 'settled': True}}},
        strategy='follow', entry_delay=5, exit_delay=0,
        max_wait=30, participation=1, entry_slippage=0,
        exit_slippage=.01, copy_fraction=1, fee_bps=0)

    assert result['entry_fills'] == 1
    assert result['exit_fills'] == 1
    assert result['exit_shares'] == pytest.approx(5)
    assert result['net_pnl'] == pytest.approx(5 * .04)
