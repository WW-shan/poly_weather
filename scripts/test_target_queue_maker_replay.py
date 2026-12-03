import pytest

import target_queue_maker_replay as tqm


def _book(ts, *, yes_bid_sz=10, no_bid_sz=10):
    return {
        'ts': ts, 'yes_bid': .3, 'yes_ask': .4,
        'yes_bid_sz': yes_bid_sz, 'yes_ask_sz': 10,
        'no_bid': .6, 'no_ask': .7,
        'no_bid_sz': no_bid_sz, 'no_ask_sz': 10,
    }


def test_queue_ahead_consumes_print_before_fill():
    out = tqm.simulate_condition_quotes_fifo(
        cond='a', start_ts=100, end_ts=300, initial_book=_book(100),
        book_rows=[], prints=[
            {'ts': 150, 'leg': 'yes', 'side': 'SELL', 'price': .3, 'size': 4},
            {'ts': 160, 'leg': 'yes', 'side': 'SELL', 'price': .3, 'size': 8},
        ], quote_size=5)
    assert len(out['fills']) == 1
    assert out['fills'][0]['size'] == pytest.approx(2.0)
    assert out['fills'][0]['queue_ahead_before'] == pytest.approx(6.0)


def test_queue_ahead_resets_on_book_update():
    out = tqm.simulate_condition_quotes_fifo(
        cond='a', start_ts=100, end_ts=300, initial_book=_book(100),
        book_rows=[_book(200, yes_bid_sz=3)], prints=[
            {'ts': 150, 'leg': 'yes', 'side': 'SELL', 'price': .3, 'size': 4},
            {'ts': 250, 'leg': 'yes', 'side': 'SELL', 'price': .3, 'size': 5},
        ], quote_size=5)
    assert len(out['fills']) == 1
    assert out['fills'][0]['size'] == pytest.approx(2.0)
    assert out['fills'][0]['queue_ahead_before'] == pytest.approx(3.0)


def test_queue_complement_uses_quote_side_depth():
    out = tqm.simulate_condition_quotes_fifo(
        cond='a', start_ts=100, end_ts=300,
        initial_book=_book(100, no_bid_sz=3), book_rows=[], prints=[
            {'ts': 150, 'leg': 'yes', 'side': 'BUY', 'price': .4, 'size': 5},
        ], quote_size=5)
    assert len(out['fills']) == 1
    assert out['fills'][0]['side'] == 'no'
    assert out['fills'][0]['price'] == pytest.approx(.6)
    assert out['fills'][0]['size'] == pytest.approx(2.0)


def test_queue_quotes_require_displayed_depth():
    quotes = tqm._queue_quotes(_book(100, yes_bid_sz=0, no_bid_sz=0), 5, 1)
    assert quotes == {}
