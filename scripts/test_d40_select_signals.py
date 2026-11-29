from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
import d40_select_signals as selector


def order(*, order_hash, role, condition, token, side='buy', ts=1000, vwap=0.2):
    return {
        'order_hash': order_hash,
        'role': role,
        'condition': condition,
        'token': token,
        'side': side,
        'first_ts': ts,
        'last_ts': ts,
        'total_shares': 10.0,
        'total_cost': 10.0 * vwap,
        'vwap': vwap,
        'fill_count': 1,
    }


def test_select_signals_applies_frozen_rule_and_prior_maker_window():
    token_leg = {'yes-a': 'yes', 'yes-b': 'yes', 'yes-c': 'yes', 'yes-d': 'yes',
                 'no-a': 'no'}
    orders = [
        order(order_hash='maker-c', role='maker', condition='c', token='yes-a', ts=1000),
        order(order_hash='taker-c', role='taker', condition='c', token='yes-a', ts=1500),
        order(order_hash='taker-c-late', role='taker', condition='c', token='yes-a', ts=5000),
        order(order_hash='taker-c2', role='taker', condition='c2', token='yes-b', ts=6000),
        order(order_hash='too-high', role='taker', condition='c3', token='yes-c', ts=7000, vwap=0.30),
        order(order_hash='no-side', role='taker', condition='c4', token='no-a', ts=8000),
        order(order_hash='wrong-side', role='taker', condition='c5', token='yes-d', side='sell', ts=8500),
        order(order_hash='outside', role='taker', condition='c6', token='yes-d', ts=9000),
    ]
    out = selector.select_signals(
        orders, token_leg, start_ts=4000, stop_ts=8800, vwap_max=0.30,
        maker_lookback_seconds=3600)
    assert [row['order_hash'] for row in out] == ['taker-c-late', 'taker-c2']


def test_prior_maker_uses_same_condition_and_half_open_window():
    makers = {'c': [1000.0, 2000.0], 'other': [1500.0]}
    assert selector.has_prior_maker({'condition': 'c', 'first_ts': 4600}, makers, 3600)
    assert not selector.has_prior_maker({'condition': 'c', 'first_ts': 5601}, makers, 3600)
    assert not selector.has_prior_maker({'condition': 'missing', 'first_ts': 4600}, makers, 3600)
