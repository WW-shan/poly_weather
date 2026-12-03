import pytest

import target_dynamic_maker_replay as tdm


def _book(ts, *, yes_bid=.3, yes_ask=.4, no_bid=.6, no_ask=.7):
    return {
        'ts': ts, 'yes_bid': yes_bid, 'yes_ask': yes_ask,
        'no_bid': no_bid, 'no_ask': no_ask,
    }


def test_dynamic_quotes_refresh_on_book_update():
    out = tdm.simulate_condition_quotes(
        cond='a', start_ts=100, end_ts=300,
        initial_book=_book(100),
        book_rows=[_book(200, yes_bid=.4, yes_ask=.5, no_bid=.5)],
        prints=[
            {'ts': 150, 'leg': 'yes', 'side': 'SELL', 'price': .3, 'size': 10},
            {'ts': 250, 'leg': 'yes', 'side': 'SELL', 'price': .4, 'size': 10},
        ],
        quote_size=5, fill_fraction=1.0)
    assert [fill['size'] for fill in out['fills']] == pytest.approx([5.0, 5.0])
    assert [fill['price'] for fill in out['fills']] == pytest.approx([.3, .4])
    assert [fill['ts'] for fill in out['fills']] == [150, 250]


def test_dynamic_quotes_use_complement_and_respect_remaining_size():
    out = tdm.simulate_condition_quotes(
        cond='a', start_ts=100, end_ts=300,
        initial_book=_book(100),
        book_rows=[],
        prints=[
            {'ts': 150, 'leg': 'yes', 'side': 'BUY', 'price': .4, 'size': 3},
            {'ts': 160, 'leg': 'yes', 'side': 'BUY', 'price': .4, 'size': 10},
        ],
        quote_size=5, fill_fraction=1.0)
    assert [fill['side'] for fill in out['fills']] == ['no', 'no']
    assert [fill['size'] for fill in out['fills']] == pytest.approx([3.0, 2.0])
    assert [fill['price'] for fill in out['fills']] == pytest.approx([.6, .6])


def test_dynamic_quotes_cancel_on_empty_book_update():
    out = tdm.simulate_condition_quotes(
        cond='a', start_ts=100, end_ts=300,
        initial_book=_book(100),
        book_rows=[{'ts': 150, 'empty': True}],
        prints=[{'ts': 200, 'leg': 'yes', 'side': 'SELL', 'price': .3, 'size': 5}],
        quote_size=5, fill_fraction=1.0)
    assert out['fills'] == []


def test_latest_initial_book_respects_age_and_empty():
    rows = [_book(100), {'ts': 250, 'empty': True}]
    assert tdm._latest_initial_book(rows, 120, 100)['ts'] == 100
    assert tdm._latest_initial_book(rows, 300, 100) is None
    assert tdm._latest_initial_book(rows, 500, 100) is None
