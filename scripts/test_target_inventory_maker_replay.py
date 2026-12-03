import pytest

import target_inventory_maker_replay as tim


def _book(ts, *, yes_bid=.3, yes_ask=.4, no_bid=.6, no_ask=.7):
    return {
        'ts': ts, 'yes_bid': yes_bid, 'yes_ask': yes_ask,
        'no_bid': no_bid, 'no_ask': no_ask,
    }


def _request(*, start_ts=100, target_size=5):
    return {
        'event': 'e', 'cond': 'a', 'side': 'yes',
        'target_size': target_size, 'exec_ts': start_ts,
        'end_ts': start_ts + 200,
    }


def test_inventory_quotes_reduce_size_by_current_side_inventory():
    out = tim._inventory_quotes(
        _book(100), target_size=5, yes_inventory=3, no_inventory=0,
        quote_id=1)
    assert out['yes']['remaining'] == pytest.approx(2.0)
    assert out['no']['remaining'] == pytest.approx(5.0)


def test_inventory_event_recycles_after_merge_and_re_quotes_on_book_update():
    out = tim.simulate_inventory_event(
        'e', [_request()], [{'idx': 0, 'conditionId': 'a'}],
        {'a': [_book(100), _book(130)]},
        {'a': [
            {'ts': 110, 'leg': 'yes', 'side': 'SELL', 'price': .3, 'size': 5},
            {'ts': 120, 'leg': 'no', 'side': 'SELL', 'price': .6, 'size': 5},
            {'ts': 140, 'leg': 'yes', 'side': 'SELL', 'price': .3, 'size': 5},
        ]},
        {'a': True}, fill_fraction=1.0)
    assert out['fills'] == 3
    assert out['buy_shares'] == pytest.approx(15.0)
    assert out['merge_shares'] == pytest.approx(5.0)
    assert out['net_worst'] == pytest.approx(4.0)
    assert out['coverage'] == pytest.approx(1.0)


def test_inventory_event_does_not_requote_filled_side_without_book_update():
    out = tim.simulate_inventory_event(
        'e', [_request()], [{'idx': 0, 'conditionId': 'a'}],
        {'a': [_book(100)]},
        {'a': [
            {'ts': 110, 'leg': 'yes', 'side': 'SELL', 'price': .3, 'size': 5},
            {'ts': 120, 'leg': 'yes', 'side': 'SELL', 'price': .3, 'size': 5},
        ]},
        {'a': True}, fill_fraction=1.0)
    assert out['fills'] == 1
    assert out['buy_shares'] == pytest.approx(5.0)
