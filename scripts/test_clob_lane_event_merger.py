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


def _last_trade(ts, asset='a', price='.4'):
    return {
        'event_type': 'last_trade_price',
        'market': '0x' + 'ab' * 32,
        'asset_id': asset,
        'timestamp': str(ts),
        'price': price,
        'size': '5',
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


def test_active_lane_server_barrier_holds_a_faster_lane_until_the_peer_catches_up():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(
        clock=lambda: clock['now'], reorder_seconds=5,
        enforce_server_order=True)
    merger.set_active_lanes(0, {0, 1})
    newer_on_lane_0 = _price_change(1_700_000_002_167, size='7')
    older_on_lane_1 = _price_change(1_700_000_002_161, size='6')

    merger.submit(0, newer_on_lane_0, lane_id=0, received_ts=100.0)
    merger.submit(0, older_on_lane_1, lane_id=1, received_ts=100.1)
    clock['now'] = 106.0

    # The independent lane is still at server time 2161.  Only that safe
    # prefix may be emitted; lane 0's 2167 frame must remain buffered until the
    # peer reaches it.  Otherwise the peer's slightly older frame arrives after
    # the watermark and must fail closed.
    rows = merger.drain(0)
    assert [int(row['item']['timestamp']) for row in rows] == [
        1_700_000_002_161]

    merger.submit(
        0, _price_change(1_700_000_002_170, size='9'), lane_id=1,
        received_ts=100.1)
    rows = merger.drain(0)
    assert [int(row['item']['timestamp']) for row in rows] == [
        1_700_000_002_167]

    merger.submit(
        0, _price_change(1_700_000_002_172, size='10'), lane_id=0,
        received_ts=100.2)
    rows = merger.drain(0)
    assert [int(row['item']['timestamp']) for row in rows] == [
        1_700_000_002_170]

    merger.submit(
        0, _price_change(1_700_000_002_175, size='11'), lane_id=1,
        received_ts=100.3)
    rows = merger.drain(0)
    assert [int(row['item']['timestamp']) for row in rows] == [
        1_700_000_002_172]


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
    with pytest.raises(LateLaneEventError, match='older') as captured:
        merger.drain(0)
    message = str(captured.value)
    assert 'server_ts=1700000001500' in message
    assert 'watermark=1700000002000' in message
    assert 'event_type=price_change' in message
    assert 'lanes=[1]' in message


def test_older_unique_frame_for_unrelated_token_is_not_a_global_watermark_violation():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=1)
    merger.submit(0, _price_change(1_700_000_002_000, asset='a'),
                  lane_id=0, received_ts=100.0)
    clock['now'] = 101.0
    assert [row['item']['price_changes'][0]['asset_id']
            for row in merger.drain(0)] == ['a']

    # Server timestamps are not a total order across unrelated token books.
    # Only a regression for the same token can threaten that token's causal
    # L2 state.
    merger.submit(0, _price_change(1_700_000_001_500, asset='b'),
                  lane_id=1, received_ts=101.0)
    clock['now'] = 102.0
    rows = merger.drain(0)
    assert [row['item']['price_changes'][0]['asset_id'] for row in rows] == [
        'b']


def test_last_trade_price_does_not_advance_book_token_watermark():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=1)
    merger.submit(0, _book(1_700_000_001_000), lane_id=0, received_ts=100.0)
    clock['now'] = 101.0
    assert len(merger.drain(0)) == 1

    merger.submit(0, _last_trade(1_700_000_002_000), lane_id=0,
                  received_ts=101.0)
    clock['now'] = 102.0
    assert [row['item']['event_type'] for row in merger.drain(0)] == [
        'last_trade_price']

    # Trade prints are execution observations, not depth mutations.  A later
    # trade timestamp must not make a still-causal book delta look late.
    merger.submit(0, _price_change(1_700_000_001_500), lane_id=0,
                  received_ts=102.0)
    clock['now'] = 103.0
    assert [row['item']['event_type'] for row in merger.drain(0)] == [
        'price_change']


def test_stale_book_snapshot_is_passed_to_cache_for_reconciliation():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=1)
    merger.submit(0, _price_change(1_700_000_002_000), lane_id=0,
                  received_ts=100.0)
    clock['now'] = 101.0
    assert [row['item']['event_type'] for row in merger.drain(0)] == [
        'price_change']

    # A full snapshot may be delivered after a newer delta.  BookCache owns the
    # non-mutating reconciliation check; the merger must not discard or reject
    # an otherwise valid snapshot before that check can run.
    merger.submit(0, _book(1_700_000_001_500), lane_id=0,
                  received_ts=101.0)
    clock['now'] = 102.0
    assert [row['item']['event_type'] for row in merger.drain(0)] == ['book']


def test_discard_drops_pending_frames_without_marking_them_seen():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=5)
    item = _book(1_700_000_000_000)
    merger.submit(0, item, lane_id=0, received_ts=100.0)
    assert merger.discard(0) == 1
    assert merger.pending(0) == 0
    assert merger.submit(0, item, lane_id=1, received_ts=100.1) is True


def test_late_lane_event_exposes_shard_lane_and_tokens_for_repair():
    from clob_lane_event_merger import LaneEventMerger, LateLaneEventError

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=1)
    merger.submit(0, _price_change(1_700_000_002_000, asset='a'),
                  lane_id=0, received_ts=100.0)
    clock['now'] = 101.0
    merger.drain(0)

    merger.submit(0, _price_change(1_700_000_001_500, asset='a'),
                  lane_id=1, received_ts=101.0)
    clock['now'] = 102.0
    with pytest.raises(LateLaneEventError) as captured:
        merger.drain(0)

    exc = captured.value
    assert exc.shard == 0
    assert exc.lane_id == 1
    assert exc.tokens == ('a',)
    assert exc.server_ts == 1_700_000_001_500
    assert exc.watermark == 1_700_000_002_000


def test_discard_lane_removes_only_the_lagging_lane_backlog():
    from clob_lane_event_merger import LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(clock=lambda: clock['now'], reorder_seconds=10)
    merger.submit(0, _price_change(1_700_000_002_000, asset='a'),
                  lane_id=0, received_ts=100.0)
    merger.submit(0, _price_change(1_700_000_001_900, asset='b'),
                  lane_id=1, received_ts=100.1)

    discarded = merger.discard_lane(0, 1)
    assert discarded == 1
    assert merger.pending(0) == 1

    clock['now'] = 111.0
    rows = merger.drain(0)
    assert [row['item']['price_changes'][0]['asset_id'] for row in rows] == [
        'a']


def test_stalled_active_lane_barrier_raises_recoverable_error_before_overflow():
    from clob_lane_event_merger import BarrierStalledError, LaneEventMerger

    clock = {'now': 100.0}
    merger = LaneEventMerger(
        clock=lambda: clock['now'], reorder_seconds=1,
        enforce_server_order=True, max_pending=3,
        barrier_stall_seconds=10.0)
    merger.set_active_lanes(0, {0, 1})
    merger.submit(0, _price_change(1_700_000_002_000, asset='a'),
                  lane_id=0, received_ts=100.0)
    merger.submit(0, _price_change(1_700_000_001_500, asset='b'),
                  lane_id=1, received_ts=100.1)

    clock['now'] = 101.2
    rows = merger.drain(0)
    assert [int(row['item']['timestamp']) for row in rows] == [
        1_700_000_001_500]

    # Lane 1 has stopped advancing while lane 0 still has a newer eligible
    # frame behind the cross-lane barrier.  The barrier must fail into the
    # bounded lane-recovery path rather than wait for max_pending overflow.
    clock['now'] = 110.2
    with pytest.raises(BarrierStalledError) as captured:
        merger.drain(0)
    exc = captured.value
    assert exc.shard == 0
    assert exc.lane_id == 1
    assert exc.server_ts == 1_700_000_001_500
    assert exc.blocked_server_ts == 1_700_000_002_000

    # Recovery discards only the stalled lane and preserves the fast lane's
    # blocked pending evidence.
    assert merger.discard_lane(0, 1) == 0
    merger.set_active_lanes(0, {0})
    clock['now'] = 111.0
    rows = merger.drain(0)
    assert [int(row['item']['timestamp']) for row in rows] == [
        1_700_000_002_000]
