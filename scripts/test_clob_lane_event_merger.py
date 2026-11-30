from __future__ import annotations

import pytest


def _price_change(ts, asset='a', price='.4', size='5'):
    return {
        'event_type': 'price_change',
        'market': '0x' + 'ab' * 32,
        'timestamp': str(ts),
        'price_changes': [{
            'asset_id': asset,
            'side': 'BUY',
            'price': price,
            'size': size,
            'hash': f'h-{ts}-{asset}-{price}-{size}',
            'best_bid': '.39',
            'best_ask': '.45',
        }],
    }


def _book(ts, asset='a', *, bid='.4', ask='.5'):
    return {
        'event_type': 'book',
        'market': '0x' + 'ab' * 32,
        'asset_id': asset,
        'timestamp': str(ts),
        'hash': f'book-{ts}-{asset}-{bid}-{ask}',
        'tick_size': '0.01',
        'min_order_size': '5',
        'bids': [{'price': bid, 'size': '5'}],
        'asks': [{'price': ask, 'size': '7'}],
    }


def test_duplicate_server_frame_from_second_lane_is_persisted_once():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=5)
    item = _book(1_700_000_000_000)

    assert merger.submit(0, item, lane_id=0, received_ts=100.0) is True
    assert merger.submit(0, item, lane_id=1, received_ts=100.1) is False
    clock['now'] = 106.0
    rows = merger.drain(0)

    assert [row['item'] for row in rows] == [item]
    assert rows[0]['first_received_ts'] == 100.0
    assert rows[0]['lanes'] == [0]
    assert merger.duplicates == 1
    assert merger.pending_total() == 0


def test_cross_lane_frames_emit_in_server_time_order():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=5)
    later = _price_change(1_700_000_001_200, size='8')
    earlier = _price_change(1_700_000_001_000, size='6')

    merger.submit(0, later, lane_id=0, received_ts=100.0)
    merger.submit(0, earlier, lane_id=1, received_ts=100.1)
    clock['now'] = 106.0
    rows = merger.drain(0)

    assert [int(row['item']['timestamp']) for row in rows] == [
        1_700_000_001_000, 1_700_000_001_200]
    assert [row['lanes'] for row in rows] == [[1], [0]]


def test_book_precedes_delta_at_equal_server_timestamp():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=5)
    ts = 1_700_000_002_000
    delta = _price_change(ts, size='0')
    book = _book(ts)

    merger.submit(0, delta, lane_id=0, received_ts=100.0)
    merger.submit(0, book, lane_id=1, received_ts=100.1)
    clock['now'] = 106.0
    rows = merger.drain(0)

    assert [row['item']['event_type'] for row in rows] == [
        'book', 'price_change']


def test_frames_are_held_until_the_reorder_window_closes():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=5)
    merger.submit(0, _book(1_700_000_000_000), lane_id=0, received_ts=100.0)

    clock['now'] = 104.9
    assert merger.pending(0) == 1
    assert merger.drain(0) == []

    clock['now'] = 105.0
    assert len(merger.drain(0)) == 1
    assert merger.pending(0) == 0


def test_seen_ttl_suppresses_late_duplicate_then_allows_retransmission():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(
        clock=lambda: clock['now'], reorder_seconds=1,
        seen_ttl_seconds=10)
    item = _book(1_700_000_000_000)
    merger.submit(0, item, lane_id=0, received_ts=100.0)
    clock['now'] = 101.0
    merger.drain(0)

    clock['now'] = 110.9
    assert merger.submit(0, item, lane_id=1, received_ts=110.9) is False

    clock['now'] = 111.1
    assert merger.submit(0, item, lane_id=1, received_ts=111.1) is True
    assert merger.duplicates == 1


def test_pending_queue_overflow_fails_closed():
    from clob_lane_event_merger import LaneEventMerger

    merger = LaneEventMerger(
        clock=lambda: 100.0, reorder_seconds=5, max_pending=1)
    merger.submit(0, _book(1_700_000_000_000), lane_id=0,
                  received_ts=100.0)

    with pytest.raises(OverflowError, match='pending'):
        merger.submit(0, _book(1_700_000_001_000), lane_id=1,
                      received_ts=100.1)


def test_unique_frame_older_than_emitted_watermark_fails_closed():
    from clob_lane_event_merger import LaneEventMerger, LateLaneEventError

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=1)
    merger.submit(0, _price_change(1_700_000_002_000), lane_id=0,
                  received_ts=100.0)
    clock['now'] = 101.0
    merger.drain(0)

    merger.submit(0, _price_change(1_700_000_001_500, price='.41'),
                  lane_id=1, received_ts=101.0)
    clock['now'] = 102.0
    with pytest.raises(LateLaneEventError, match='older'):
        merger.drain(0)


def test_discard_drops_pending_frames_without_marking_them_seen():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=5)
    item = _book(1_700_000_000_000)
    merger.submit(0, item, lane_id=0, received_ts=100.0)
    assert merger.discard(0) == 1
    assert merger.pending(0) == 0
    assert merger.submit(0, item, lane_id=1, received_ts=100.1) is True
