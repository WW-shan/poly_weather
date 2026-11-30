from __future__ import annotations

import pytest

import clob_book_cache as cache_mod


TOKEN = '12345'
OTHER = '67890'
FEE_SCHEDULE = {
    'rate': 0.05,
    'exponent': 1,
    'takerOnly': True,
    'rebateRate': 0.25,
}


def _book(asset=TOKEN, *, ts=1_700_000_000_000, bids=None, asks=None,
          tick='0.01', min_size='5'):
    return {
        'event_type': 'book',
        'asset_id': asset,
        'market': '0x' + 'ab' * 32,
        'timestamp': str(ts),
        'tick_size': tick,
        'min_order_size': min_size,
        'bids': list(bids or [{'price': '.40', 'size': '5'}]),
        'asks': list(asks or [{'price': '.45', 'size': '7'}]),
    }


def _change(asset=TOKEN, *, ts=1_700_000_001_000, changes=None):
    return {
        'event_type': 'price_change',
        'market': '0x' + 'ab' * 32,
        'timestamp': str(ts),
        'price_changes': list(changes or [{
            'asset_id': asset, 'price': '.45', 'size': '8', 'side': 'SELL',
        }]),
    }


def _cache(*, buffer_size=100):
    cache = cache_mod.BookCache(max_buffered_events_per_token=buffer_size)
    cache.register_tokens([TOKEN, OTHER], shard=0, generation=1)
    return cache


def test_apply_book_replaces_levels_and_orders_best_levels():
    cache = _cache()
    assert cache.apply_book(_book(
        bids=[{'price': '.38', 'size': '4'}, {'price': '.40', 'size': '5'}],
        asks=[{'price': '.47', 'size': '2'}, {'price': '.45', 'size': '7'}],
    ), shard=0, generation=1, received_ts=10.0)

    snap = cache.snapshot(TOKEN, top_levels=2)
    assert snap['ready'] is True
    assert snap['tick_size'] == '0.01'
    assert snap['bids'] == [
        {'price': '0.4', 'size': '5'},
        {'price': '0.38', 'size': '4'},
    ]
    assert snap['asks'] == [
        {'price': '0.45', 'size': '7'},
        {'price': '0.47', 'size': '2'},
    ]
    assert snap['best_bid'] == '0.4'
    assert snap['best_ask'] == '0.45'
    assert snap['book_timestamp_ms'] == 1_700_000_000_000
    assert snap['received_ts'] == 10.0
    assert snap['version'] == 1
    assert snap['generation'] == 1


def test_price_change_large_regression_between_book_and_newer_delta_is_rejected():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_000_000), shard=0, generation=1,
                     received_ts=10.0)
    assert cache.apply_price_change(_change(ts=1_700_000_100_000), shard=0,
                                    generation=1, received_ts=10.1) == 1
    # This delta is newer than the snapshot but older than a delta already
    # applied, so it is a genuine out-of-order update rather than one covered
    # by the snapshot.  It must not replace the newer aggregate.
    applied = cache.apply_price_change(_change(ts=1_700_000_040_000, changes=[
        {'asset_id': TOKEN, 'price': '.45', 'size': '999', 'side': 'SELL'},
    ]), shard=0, generation=1, received_ts=10.2)
    snap = cache.snapshot(TOKEN)
    assert applied == 0
    assert snap['ready'] is True
    assert snap['asks'][0] == {'price': '0.45', 'size': '8'}
    assert snap['error_reason'] is None
    assert cache.stats()['server_time_regressions'] == 1
    assert cache.stats()['large_server_time_regressions'] == 1
    assert cache.stats()['rejected_large_server_updates'] == 1
    assert cache.stats()['stale_changes'] == 1
    assert cache.stats()['repair_required_tokens'] == 0


def test_changed_delta_superseded_by_newer_full_book_is_not_an_anomaly():
    """A full book covers every delta at or before its server timestamp.

    Such a delta arriving late in receive order cannot advance the visible
    book and is discarded as superseded evidence, not a stale mutation.
    """
    cache = _cache()
    assert cache.apply_book(_book(
        ts=1_700_000_100_000,
        asks=[{'price': '.45', 'size': '7'}],
    ), shard=0, generation=1, received_ts=10.0)

    applied = cache.apply_price_change(_change(
        ts=1_700_000_099_990,
        changes=[{
            'asset_id': TOKEN, 'price': '.45', 'size': '999', 'side': 'SELL',
        }],
    ), shard=0, generation=1, received_ts=11.0)

    snap = cache.snapshot(TOKEN)
    assert applied == 0
    assert snap['asks'] == [{'price': '0.45', 'size': '7'}]
    assert cache.stats()['server_time_regressions'] == 0
    assert cache.stats()['stale_changes'] == 0
    assert cache.stats()['superseded_deltas'] == 1


def test_price_change_replaces_aggregate_size_and_removes_zero():
    cache = _cache()
    cache.apply_book(_book(), shard=0, generation=1, received_ts=10.0)
    applied = cache.apply_price_change(_change(changes=[
        {'asset_id': TOKEN, 'price': '.45', 'size': '8', 'side': 'SELL'},
        {'asset_id': TOKEN, 'price': '.40', 'size': '0', 'side': 'BUY'},
    ]), shard=0, generation=1, received_ts=11.0)

    assert applied == 2
    snap = cache.snapshot(TOKEN)
    assert snap['asks'][0] == {'price': '0.45', 'size': '8'}
    assert snap['bids'] == []
    assert snap['best_bid'] is None
    assert snap['version'] == 2


def test_price_change_before_book_applies_only_when_newer_than_snapshot():
    cache = _cache()
    assert cache.apply_price_change(_change(ts=1_699_999_999_000, changes=[
        {'asset_id': TOKEN, 'price': '.45', 'size': '99', 'side': 'SELL'},
    ]), shard=0, generation=1, received_ts=9.0) == 0
    assert cache.apply_price_change(_change(ts=1_700_000_001_000, changes=[
        {'asset_id': TOKEN, 'price': '.45', 'size': '8', 'side': 'SELL'},
    ]), shard=0, generation=1, received_ts=9.5) == 0

    assert cache.apply_book(_book(ts=1_700_000_000_000),
                            shard=0, generation=1, received_ts=10.0)
    snap = cache.snapshot(TOKEN)
    assert snap['asks'][0] == {'price': '0.45', 'size': '8'}
    assert snap['buffered_applied'] == 1
    assert snap['buffered_skipped'] == 1


def test_invalidate_shard_marks_books_unready_and_rejects_stale_generation():
    cache = _cache()
    cache.apply_book(_book(), shard=0, generation=1, received_ts=10.0)
    cache.invalidate_shard(0, reason='socket closed')

    snap = cache.snapshot(TOKEN)
    assert snap['ready'] is False
    assert snap['bids'] == []
    assert snap['asks'] == []
    assert snap['error_reason'] == 'socket closed'
    assert snap['book_timestamp_ms'] is None
    assert snap['received_ts'] is None
    assert snap['last_received_ts'] is None
    assert cache.ready_tokens() == []

    stale = cache.apply_book(_book(), shard=0, generation=1, received_ts=11.0)
    assert stale is False
    assert cache.snapshot(TOKEN)['ready'] is False

    fresh = cache.apply_book(_book(ts=1_700_000_003_000), shard=0,
                             generation=2, received_ts=12.0)
    assert fresh is True
    assert cache.snapshot(TOKEN)['generation'] == 2
    assert cache.snapshot(TOKEN)['ready'] is True


def test_buffer_is_bounded_and_reports_drop_count():
    cache = _cache(buffer_size=2)
    for i, size in enumerate(('6', '7', '8'), start=1):
        cache.apply_price_change(_change(ts=1_700_000_000_000 + i, changes=[
            {'asset_id': TOKEN, 'price': '.45', 'size': size, 'side': 'SELL'},
        ]), shard=0, generation=1, received_ts=float(i))
    assert cache.buffered_count(TOKEN) == 2
    assert cache.stats()['buffer_drops'] == 1

    cache.apply_book(_book(ts=1_700_000_000_000), shard=0,
                     generation=1, received_ts=10.0)
    snap = cache.snapshot(TOKEN)
    assert snap['asks'][0] == {'price': '0.45', 'size': '8'}
    assert snap['buffer_drops'] == 1


def test_total_buffer_is_globally_bounded_across_tokens():
    cache = cache_mod.BookCache(
        max_buffered_events_per_token=10,
        max_buffered_events_total=2,
    )
    cache.register_tokens([TOKEN, OTHER], shard=0, generation=1)
    rows = ((TOKEN, 1), (OTHER, 2), (TOKEN, 3))
    for asset, offset in rows:
        cache.apply_price_change(_change(
            asset=asset,
            ts=1_700_000_000_000 + offset,
            changes=[{
                'asset_id': asset,
                'price': '.45',
                'size': str(offset + 5),
                'side': 'SELL',
            }],
        ), shard=0, generation=1, received_ts=float(offset))

    assert cache.buffered_count(TOKEN) == 1
    assert cache.buffered_count(OTHER) == 1
    stats = cache.stats()
    assert stats['buffer_pending_total'] == 2
    assert stats['buffer_total_cap_drops'] == 1

    cache.apply_book(_book(ts=1_700_000_000_000), shard=0,
                     generation=1, received_ts=10.0)
    assert cache.snapshot(TOKEN)['asks'][0]['size'] == '8'


def test_clearing_and_flushing_buffers_decrements_global_pending_count():
    cache = cache_mod.BookCache(
        max_buffered_events_per_token=10,
        max_buffered_events_total=4,
    )
    cache.register_tokens([TOKEN, OTHER], shard=0, generation=1)
    for offset in (1, 2):
        cache.apply_price_change(_change(
            ts=1_700_000_000_000 + offset,
        ), shard=0, generation=1, received_ts=float(offset))
    assert cache.stats()['buffer_pending_total'] == 2

    cache.apply_book(_book(ts=1_700_000_000_000), shard=0,
                     generation=1, received_ts=10.0)
    assert cache.stats()['buffer_pending_total'] == 0

    cache.apply_price_change(_change(
        asset=OTHER, ts=1_700_000_001_000,
    ), shard=0, generation=1, received_ts=11.0)
    assert cache.stats()['buffer_pending_total'] == 1
    cache.invalidate_shard(0, reason='socket closed')
    assert cache.stats()['buffer_pending_total'] == 0


def test_invalid_level_fails_closed_and_preserves_previous_book():
    cache = _cache()
    cache.apply_book(_book(), shard=0, generation=1, received_ts=10.0)
    with pytest.raises(ValueError, match='level'):
        cache.apply_book(_book(bids=[{'price': '1.2', 'size': '5'}]),
                         shard=0, generation=1, received_ts=11.0)
    snap = cache.snapshot(TOKEN)
    assert snap['ready'] is True
    assert snap['bids'] == [{'price': '0.4', 'size': '5'}]
    assert snap['version'] == 1


def test_duplicate_level_price_fails_closed_and_preserves_previous_book():
    cache = _cache()
    cache.apply_book(_book(), shard=0, generation=1, received_ts=10.0)
    with pytest.raises(ValueError, match='duplicate level price 0.45'):
        cache.apply_book(_book(asks=[
            {'price': '.45', 'size': '7'},
            {'price': '.45', 'size': '99'},
        ]), shard=0, generation=1, received_ts=11.0)
    snap = cache.snapshot(TOKEN)
    assert snap['ready'] is True
    assert snap['asks'] == [{'price': '0.45', 'size': '7'}]
    assert snap['version'] == 1


def test_tick_size_change_updates_cache_and_rejects_stale_update():
    cache = _cache()
    cache.apply_book(_book(tick='0.01'), shard=0, generation=1,
                     received_ts=10.0)
    applied = cache.apply_tick_size_change({
        'event_type': 'tick_size_change',
        'asset_id': TOKEN,
        'market': '0x' + 'ab' * 32,
        'timestamp': '1700000002000',
        'old_tick_size': '0.01',
        'new_tick_size': '0.001',
    }, shard=0, generation=1, received_ts=12.0)
    assert applied is True
    snap = cache.snapshot(TOKEN)
    assert snap['tick_size'] == '0.001'
    assert snap['last_update_ts_ms'] == 1_700_000_002_000
    assert snap['last_received_ts'] == 12.0
    assert snap['version'] == 2

    stale = cache.apply_tick_size_change({
        'event_type': 'tick_size_change',
        'asset_id': TOKEN,
        'timestamp': '1699999998000',
        'old_tick_size': '0.001',
        'new_tick_size': '0.01',
    }, shard=0, generation=1, received_ts=13.0)
    assert stale is False
    assert cache.snapshot(TOKEN)['tick_size'] == '0.001'


def test_price_change_updates_last_received_timestamp():
    cache = _cache()
    cache.apply_book(_book(), shard=0, generation=1, received_ts=10.0)
    cache.apply_price_change(_change(ts=1_700_000_001_000), shard=0,
                             generation=1, received_ts=12.5)
    snap = cache.snapshot(TOKEN)
    assert snap['last_update_ts_ms'] == 1_700_000_001_000
    assert snap['last_received_ts'] == 12.5


def test_ready_non_applied_price_change_is_counted_stale(monkeypatch):
    cache = _cache()
    cache.apply_book(_book(), shard=0, generation=1, received_ts=10.0)
    monkeypatch.setattr(cache, '_apply_changes_to_state',
                        lambda *args, **kwargs: 0)

    applied = cache.apply_price_change(
        _change(ts=1_700_000_001_000), shard=0, generation=1,
        received_ts=12.5)

    assert applied == 0
    assert cache.stats()['stale_changes'] == 1


def test_missing_timestamp_fails_closed_without_replacing_book():
    cache = _cache()
    cache.apply_book(_book(), shard=0, generation=1, received_ts=10.0)
    bad = _book(ts=1_700_000_002_000)
    bad['timestamp'] = ''
    with pytest.raises(ValueError, match='timestamp'):
        cache.apply_book(bad, shard=0, generation=1, received_ts=11.0)
    snap = cache.snapshot(TOKEN)
    assert snap['book_timestamp_ms'] == 1_700_000_000_000
    assert snap['bids'] == [{'price': '0.4', 'size': '5'}]


def test_snapshot_rejects_unknown_token_and_ready_tokens_filter_by_shard():
    cache = _cache()
    assert cache.snapshot('not-registered') is None
    cache.apply_book(_book(), shard=0, generation=1, received_ts=10.0)
    assert cache.ready_tokens(shard=0) == [TOKEN]
    assert cache.ready_tokens(shard=1) == []


def test_snapshot_preserves_exchange_book_hash_and_delta_hash():
    cache = _cache()
    full = _book()
    full['hash'] = 'a' * 40
    cache.apply_book(full, shard=0, generation=1, received_ts=10.0)
    assert cache.snapshot(TOKEN)['book_hash'] == 'a' * 40

    change = _change(changes=[{
        'asset_id': TOKEN, 'price': '.45', 'size': '8', 'side': 'SELL',
        'hash': 'b' * 40,
    }])
    cache.apply_price_change(change, shard=0, generation=1, received_ts=11.0)
    assert cache.snapshot(TOKEN)['book_hash'] == 'b' * 40


def test_price_change_older_than_book_is_stale_skip():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_000_000), shard=0, generation=1,
                     received_ts=10.0)
    change = _change(ts=1_699_999_999_998, changes=[{
        'asset_id': TOKEN, 'price': '.45', 'size': '8', 'side': 'SELL',
    }])
    assert cache.apply_price_change(change, shard=0, generation=1,
                                    received_ts=10.1) == 0
    assert cache.snapshot(TOKEN)['asks'][0]['size'] == '7'


def test_book_older_than_snapshot_is_stale_skip():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_000_000), shard=0, generation=1,
                     received_ts=10.0)
    assert cache.apply_book(
        _book(ts=1_699_999_999_998, bids=[{'price': '.39', 'size': '4'}],
              asks=[{'price': '.46', 'size': '6'}]),
        shard=0, generation=1, received_ts=10.1) is False
    snap = cache.snapshot(TOKEN)
    assert snap['bids'] == [{'price': '0.4', 'size': '5'}]
    assert snap['asks'] == [{'price': '0.45', 'size': '7'}]
    assert snap['last_update_ts_ms'] == 1_700_000_000_000
    assert snap['last_applied_server_ts_ms'] == 1_700_000_000_000


def test_server_regression_does_not_advance_book_watermark():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_000_000), shard=0, generation=1,
                     received_ts=10.0)
    assert cache.apply_price_change(_change(ts=1_700_000_000_100), shard=0,
                                    generation=1, received_ts=10.1) == 1
    change = _change(ts=1_700_000_000_098, changes=[{
        'asset_id': TOKEN, 'price': '.45', 'size': '9', 'side': 'SELL',
    }])
    assert cache.apply_price_change(
        change, shard=0, generation=1, received_ts=10.2) == 0
    snap = cache.snapshot(TOKEN)
    assert cache.stats()['server_time_regressions'] == 1
    assert snap['last_update_ts_ms'] == 1_700_000_000_100
    assert snap['last_applied_server_ts_ms'] == 1_700_000_000_100


def test_idempotent_stale_price_change_is_not_an_anomaly():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_000_000), shard=0, generation=1,
                     received_ts=10.0)
    cache.apply_price_change(_change(ts=1_700_000_000_100), shard=0,
                             generation=1, received_ts=11.0)
    cache.apply_price_change(_change(ts=1_699_999_999_998), shard=0,
                             generation=1, received_ts=12.0)
    assert cache.stats()['server_time_regressions'] == 0
    assert cache.stats()['stale_changes'] == 0
    assert cache.snapshot(TOKEN)['asks'][0]['size'] == '8'


def test_repeated_stale_changes_do_not_rewind_watermark():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_000_000), shard=0, generation=1,
                     received_ts=10.0)
    cache.apply_price_change(_change(ts=1_700_000_000_500), shard=0,
                             generation=1, received_ts=10.1)
    cache.apply_price_change(_change(ts=1_700_000_000_499, changes=[{
        'asset_id': TOKEN, 'price': '.45', 'size': '9', 'side': 'SELL',
    }]), shard=0,
                             generation=1, received_ts=10.2)
    cache.apply_price_change(_change(ts=1_700_000_000_498, changes=[{
        'asset_id': TOKEN, 'price': '.45', 'size': '10', 'side': 'SELL',
    }]), shard=0, generation=1, received_ts=10.3)

    assert cache.stats()['server_time_regressions'] == 2
    assert cache.snapshot(TOKEN)['asks'][0]['size'] == '8'


def test_registered_fee_schedule_is_attached_to_snapshot_and_retained():
    cache = _cache()
    cache.register_tokens(
        [TOKEN], shard=0, generation=1, fee_schedules={TOKEN: FEE_SCHEDULE})
    cache.apply_book(_book(), shard=0, generation=1, received_ts=10.0)
    cache.apply_price_change(_change(), shard=0, generation=1, received_ts=11.0)

    snapshot = cache.snapshot(TOKEN)
    assert snapshot['fee_schedule'] == FEE_SCHEDULE
    assert snapshot['fee_schedule_source'] == 'registered_point_in_time'


def test_invalid_registered_fee_schedule_fails_before_mutation():
    cache = _cache()
    with pytest.raises(ValueError, match='fee schedule'):
        cache.register_tokens(
            [TOKEN], shard=0, generation=1,
            fee_schedules={TOKEN: {'rate': 'bad', 'exponent': 1}})


def test_registered_fee_schedule_is_retained_in_snapshot():
    cache = cache_mod.BookCache()
    cache.register_tokens(
        ['t1'], shard=0, generation=1,
        fee_schedules={'t1': {
            'rate': 0.05, 'exponent': 1, 'takerOnly': True,
            'rebateRate': 0.25,
        }})
    cache.apply_book({
        'event_type': 'book', 'asset_id': 't1',
        'timestamp': 1000, 'hash': 'a' * 40,
        'bids': [{'price': '0.40', 'size': '10'}],
        'asks': [{'price': '0.44', 'size': '10'}],
        'tick_size': '0.01'}, shard=0, generation=1, received_ts=100.0)
    snap = cache.snapshot('t1')
    assert snap['fee_schedule']['rate'] == pytest.approx(0.05)


def test_full_depth_snapshot_keeps_all_levels_beyond_default_limit():
    cache = cache_mod.BookCache()
    cache.register_tokens([TOKEN], shard=0, generation=1)
    cache.apply_book(_book(
        bids=[{'price': str(round(0.40 - i * .01, 2)), 'size': '1'}
              for i in range(8)],
        asks=[{'price': str(round(0.45 + i * .01, 2)), 'size': '1'}
              for i in range(8)]), shard=0, generation=1, received_ts=100.0)
    default = cache.snapshot(TOKEN)
    assert len(default['asks']) == 5
    full = cache.snapshot_full_depth(TOKEN)
    assert full['top_levels'] == 'all'
    assert len(full['asks']) == 8
    assert len(full['bids']) == 8
    # The caller cannot go one level deeper if the cache only keeps 5:
    # full depth is the ten summed asks below the fifth level.
    assert sum(float(level['size']) for level in full['asks']) == 8.0


def test_stale_full_book_is_reported_as_skipped_not_cache_rejected():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_100_000), shard=0, generation=1,
                     received_ts=10.0)
    stale = _book(
        ts=1_699_999_900_000,
        bids=[{'price': '.30', 'size': '5'}],
        asks=[{'price': '.35', 'size': '7'}])
    result = cache.apply_book_with_reason(
        stale, shard=0, generation=1, received_ts=10.1)
    assert result.applied is False
    assert result.skipped_stale is True
    assert result.reason == 'stale_snapshot'
    assert cache.stats()['server_time_regressions'] == 1
    assert cache.stats()['stale_changes'] == 1


def test_unregistered_book_is_reported_as_cache_rejection():
    cache = _cache()
    result = cache.apply_book_with_reason(
        _book(asset='unknown'), shard=0, generation=1, received_ts=10.0)
    assert result.applied is False
    assert result.skipped_stale is False
    assert result.reason == 'unregistered_or_stale_generation'


def test_book_large_server_regression_does_not_overwrite_newer_book():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_100_000), shard=0, generation=1,
                     received_ts=10.0)
    stale = _book(ts=1_699_999_900_000, bids=[{'price': '.30', 'size': '99'}],
                  asks=[{'price': '.60', 'size': '99'}])
    assert cache.apply_book(stale, shard=0, generation=1,
                            received_ts=10.1) is False
    snap = cache.snapshot(TOKEN)
    assert snap['ready'] is True
    assert snap['best_bid'] == '0.4'
    assert snap['best_ask'] == '0.45'
    assert cache.stats()['server_time_regressions'] == 1
    assert cache.stats()['large_server_time_regressions'] == 1
    assert cache.stats()['rejected_large_server_updates'] == 1
    assert cache.stats()['repair_required_tokens'] == 0


def test_tick_large_server_regression_does_not_change_tick_grid():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_100_000), shard=0, generation=1,
                     received_ts=10.0)
    stale = {
        'event_type': 'tick_size_change', 'asset_id': TOKEN,
        'timestamp': '1699999900000', 'old_tick_size': '0.01',
        'new_tick_size': '0.001',
    }
    assert cache.apply_tick_size_change(
        stale, shard=0, generation=1, received_ts=10.1) is False
    assert cache.snapshot(TOKEN)['tick_size'] == '0.01'
    assert cache.stats()['server_time_regressions'] == 1
    assert cache.stats()['large_server_time_regressions'] == 1



def test_large_server_regression_keeps_latest_book_until_fresh_snapshot():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_100_000), shard=0, generation=1,
                     received_ts=10.0)
    stale = _book(ts=1_699_999_900_000,
                  bids=[{'price': '.30', 'size': '5'}],
                  asks=[{'price': '.60', 'size': '7'}])
    assert cache.apply_book(stale, shard=0, generation=1,
                            received_ts=10.1) is False
    snap = cache.snapshot(TOKEN)
    assert snap['ready'] is True
    assert snap['best_bid'] == '0.4'
    assert snap['best_ask'] == '0.45'
    assert cache.ready_tokens() == [TOKEN]
    assert cache.stats()['repair_required_tokens'] == 0
    fresh = _book(ts=1_700_000_100_500,
                  bids=[{'price': '.41', 'size': '5'}],
                  asks=[{'price': '.44', 'size': '7'}])
    assert cache.apply_book(fresh, shard=0, generation=1,
                            received_ts=10.2) is True
    snap = cache.snapshot(TOKEN)
    assert snap['ready'] is True
    assert snap['best_bid'] == '0.41'



def test_tick_large_server_regression_keeps_current_grid():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_100_000), shard=0, generation=1,
                     received_ts=10.0)
    stale = {
        'event_type': 'tick_size_change', 'asset_id': TOKEN,
        'timestamp': '1699999900000', 'old_tick_size': '0.01',
        'new_tick_size': '0.001',
    }
    assert cache.apply_tick_size_change(
        stale, shard=0, generation=1, received_ts=10.1) is False
    snap = cache.snapshot(TOKEN)
    assert snap['ready'] is True
    assert snap['tick_size'] == '0.01'
    assert cache.stats()['repair_required_tokens'] == 0


def test_tick_small_server_regression_is_stale_skip():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_002_000), shard=0, generation=1,
                     received_ts=10.0)
    tick = {
        'event_type': 'tick_size_change', 'asset_id': TOKEN,
        'timestamp': '1700000001500', 'old_tick_size': '0.01',
        'new_tick_size': '0.001',
    }
    assert cache.apply_tick_size_change(
        tick, shard=0, generation=1, received_ts=10.1) is False
    snap = cache.snapshot(TOKEN)
    assert snap['tick_size'] == '0.01'
    assert snap['last_update_ts_ms'] == 1_700_000_002_000
    assert snap['last_applied_server_ts_ms'] == 1_700_000_002_000
    assert cache.stats()['server_time_regressions'] == 1


def test_buffered_delta_older_than_new_book_does_not_apply():
    cache = _cache()
    assert cache.apply_price_change(_change(
        ts=1_699_999_900_000, changes=[{
            'asset_id': TOKEN, 'price': '.45', 'size': '999', 'side': 'SELL',
        }]), shard=0, generation=1, received_ts=10.0) == 0
    assert cache.apply_book(_book(ts=1_700_000_100_000),
                            shard=0, generation=1, received_ts=10.1)
    snap = cache.snapshot(TOKEN)
    assert snap['asks'][0] == {'price': '0.45', 'size': '7'}
    assert snap['buffered_applied'] == 0
    assert snap['buffered_skipped'] == 1


def test_buffered_delta_older_than_snapshot_is_skipped_without_repair():
    # A full book is authoritative for updates older than its timestamp.
    # Such a buffered delta is stale relative to the snapshot, not a
    # large-regression event: dropping it preserves the snapshot and does
    # not require another repair.
    cache = _cache()
    assert cache.apply_price_change(_change(
        ts=1_699_999_900_000, changes=[{
            'asset_id': TOKEN, 'price': '.45', 'size': '999', 'side': 'SELL',
        }]), shard=0, generation=1, received_ts=10.0) == 0
    assert cache.apply_book(_book(ts=1_700_000_100_000),
                            shard=0, generation=1, received_ts=10.1)
    snap = cache.snapshot(TOKEN)
    assert snap['ready'] is True
    assert snap['buffered_skipped'] == 1
    assert snap['buffered_applied'] == 0
    assert snap['asks'][0] == {'price': '0.45', 'size': '7'}
    assert cache.stats()['large_server_time_regressions'] == 0
    assert cache.stats()['repair_required_tokens'] == 0

def test_stale_delta_after_newer_book_is_skipped_without_invalidation():
    """REST snapshots and websocket deltas can overlap in time.

    A delta older than the authoritative snapshot must not be applied.  It is
    still a normal overlap, not an ambiguous gap: the snapshot remains usable
    and no repair is requested.
    """
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_100_000), shard=0, generation=1,
                     received_ts=10.0)
    applied = cache.apply_price_change(_change(ts=1_699_999_900_000, changes=[
        {'asset_id': TOKEN, 'price': '.45', 'size': '999', 'side': 'SELL'},
    ]), shard=0, generation=1, received_ts=10.1)
    snap = cache.snapshot(TOKEN)
    assert applied == 0
    assert snap['ready'] is True
    assert snap['asks'][0] == {'price': '0.45', 'size': '7'}
    assert cache.stats()['large_server_time_regressions'] == 0
    assert cache.stats()['rejected_large_server_updates'] == 0
    assert cache.stats()['repair_required_tokens'] == 0
    assert cache.stats()['stale_changes'] == 0
    assert cache.stats()['superseded_deltas'] == 1


def test_stale_full_book_after_newer_book_is_skipped_without_invalidation():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_100_000), shard=0, generation=1,
                     received_ts=10.0)
    stale = _book(ts=1_699_999_900_000,
                  bids=[{'price': '.30', 'size': '5'}],
                  asks=[{'price': '.60', 'size': '7'}])
    assert cache.apply_book(stale, shard=0, generation=1,
                            received_ts=10.1) is False
    snap = cache.snapshot(TOKEN)
    assert snap['ready'] is True
    assert snap['best_bid'] == '0.4'
    assert snap['best_ask'] == '0.45'
    assert cache.stats()['large_server_time_regressions'] == 1
    assert cache.stats()['repair_required_tokens'] == 0


def test_exact_duplicate_book_is_idempotent():
    cache = _cache()
    book = _book(ts=1_700_000_100_000)
    assert cache.apply_book(book, shard=0, generation=1,
                            received_ts=10.0) is True
    before = cache.snapshot(TOKEN)
    assert cache.apply_book(book, shard=0, generation=1,
                            received_ts=10.1) is True
    after = cache.snapshot(TOKEN)
    assert after['version'] == before['version']
    assert after['bids'] == before['bids']
    assert after['asks'] == before['asks']
    assert after['last_received_ts'] == 10.1


def test_older_exact_book_retransmission_is_idempotent():
    """A delayed identical snapshot must not poison the integrity counters.

    The exchange can retransmit a full book with an older exchange timestamp
    after the same aggregate has already been observed.  There is no state
    change to reject or repair; only the receive watermark should advance.
    """
    cache = _cache()
    assert cache.apply_book(_book(ts=1_700_000_100_000), shard=0,
                            generation=1, received_ts=10.0) is True
    assert cache.apply_book(_book(ts=1_700_000_090_000), shard=0,
                            generation=1, received_ts=10.1) is True
    snap = cache.snapshot(TOKEN)
    assert snap['book_timestamp_ms'] == 1_700_000_100_000
    assert snap['last_received_ts'] == 10.1
    assert cache.stats()['server_time_regressions'] == 0
    assert cache.stats()['stale_changes'] == 0


def test_out_of_order_book_matching_newer_delta_state_is_reconciled():
    """A late snapshot can precede already-applied deltas on server time.

    The market channel may deliver the snapshot for ``t`` after deltas for
    ``t + 9ms``.  The received deltas remain causally valid, and replaying them
    on top of that snapshot reproduces the current aggregate exactly.  The
    snapshot is therefore an auditable no-op rather than a stale change.
    """
    cache = _cache()
    assert cache.apply_book(_book(
        ts=1_700_000_100_000,
        asks=[{'price': '.45', 'size': '7'}],
    ), shard=0, generation=1, received_ts=10.0)
    assert cache.apply_price_change(_change(
        ts=1_700_000_100_010,
        changes=[{
            'asset_id': TOKEN, 'price': '.45', 'size': '8', 'side': 'SELL',
        }],
    ), shard=0, generation=1, received_ts=11.0) == 1

    result = cache.apply_book_with_reason(_book(
        ts=1_700_000_100_005,
        asks=[{'price': '.45', 'size': '7'}],
    ), shard=0, generation=1, received_ts=12.0)

    snap = cache.snapshot(TOKEN)
    assert result == cache_mod.BookApplyResult(
        applied=True, reason='reconciled_stale_snapshot')
    assert snap['asks'] == [{'price': '0.45', 'size': '8'}]
    assert cache.stats()['server_time_regressions'] == 0
    assert cache.stats()['stale_changes'] == 0
    assert cache.stats()['reconciled_stale_snapshots'] == 1


def test_out_of_order_book_that_disagrees_with_newer_deltas_stays_anomalous():
    cache = _cache()
    assert cache.apply_book(_book(
        ts=1_700_000_100_000,
        bids=[{'price': '.40', 'size': '5'}],
        asks=[{'price': '.45', 'size': '7'}],
    ), shard=0, generation=1, received_ts=10.0)
    assert cache.apply_price_change(_change(
        ts=1_700_000_100_010,
        changes=[{
            'asset_id': TOKEN, 'price': '.45', 'size': '8', 'side': 'SELL',
        }],
    ), shard=0, generation=1, received_ts=11.0) == 1

    result = cache.apply_book_with_reason(_book(
        ts=1_700_000_100_005,
        bids=[{'price': '.30', 'size': '5'}],
        asks=[{'price': '.45', 'size': '7'}],
    ), shard=0, generation=1, received_ts=12.0)

    snap = cache.snapshot(TOKEN)
    assert result == cache_mod.BookApplyResult(
        applied=False, reason='stale_snapshot', skipped_stale=True)
    assert snap['bids'] == [{'price': '0.4', 'size': '5'}]
    assert snap['asks'] == [{'price': '0.45', 'size': '8'}]
    assert cache.stats()['server_time_regressions'] == 1
    assert cache.stats()['stale_changes'] == 1
    assert cache.stats()['reconciled_stale_snapshots'] == 0


def test_stale_tick_after_newer_book_is_skipped_without_invalidation():
    cache = _cache()
    cache.apply_book(_book(ts=1_700_000_100_000), shard=0, generation=1,
                     received_ts=10.0)
    stale = {
        'event_type': 'tick_size_change', 'asset_id': TOKEN,
        'timestamp': '1699999900000', 'old_tick_size': '0.01',
        'new_tick_size': '0.001',
    }
    assert cache.apply_tick_size_change(
        stale, shard=0, generation=1, received_ts=10.1) is False
    snap = cache.snapshot(TOKEN)
    assert snap['ready'] is True
    assert snap['tick_size'] == '0.01'
    assert cache.stats()['large_server_time_regressions'] == 1
    assert cache.stats()['repair_required_tokens'] == 0


def _book_refresh_without_metadata(asset=TOKEN, *, ts, bids, asks):
    """Market-channel snapshots after the initial book omit tick/min metadata."""
    return {
        'event_type': 'book',
        'asset_id': asset,
        'market': '0x' + 'ab' * 32,
        'timestamp': str(ts),
        'hash': 'c' * 40,
        'bids': list(bids),
        'asks': list(asks),
    }


def test_book_refresh_without_tick_metadata_preserves_current_grid_and_min_size():
    """A later full snapshot must not reset the token's authoritative tick grid.

    Initial market-channel books carry ``tick_size``; routine full-book
    refreshes omit it.  The cache must inherit the registered/current grid
    rather than falling back to the global 0.01 default.
    """
    cache = _cache()
    assert cache.apply_book(_book(
        ts=1_700_000_100_000, tick='0.001', min_size='5',
    ), shard=0, generation=1, received_ts=10.0)
    refresh = _book_refresh_without_metadata(
        ts=1_700_000_100_500,
        bids=[{'price': '.024', 'size': '10.72'}],
        asks=[{'price': '.045', 'size': '12'}],
    )
    assert cache.apply_book(refresh, shard=0, generation=1,
                            received_ts=10.5) is True
    snap = cache.snapshot(TOKEN)
    assert snap['tick_size'] == '0.001'
    assert snap['min_order_size'] == '5'
    assert snap['book_timestamp_ms'] == 1_700_000_100_500
    assert cache.stats()['stale_changes'] == 0
    assert cache.stats()['server_time_regressions'] == 0


def test_out_of_order_refresh_without_tick_metadata_reconciles_against_delta():
    """The observed 8 ms refresh/delta race must be an auditable no-op.

    A refresh snapshot at ``t`` can arrive after a delta for ``t + 8 ms``.
    Replaying that delta on the snapshot reproduces the current aggregate
    exactly, so the snapshot is a no-op.  Missing refresh metadata must not
    turn the comparison into a tick-grid mismatch or poison the session.
    """
    cache = _cache()
    assert cache.apply_book(_book(
        ts=1_700_000_100_000, tick='0.001', min_size='5',
        bids=[
            {'price': '.024', 'size': '10.72'},
            {'price': '.04', 'size': '5'},
        ],
        asks=[{'price': '.045', 'size': '12'}],
    ), shard=0, generation=1, received_ts=10.0)
    assert cache.apply_price_change(_change(
        ts=1_700_000_100_008,
        changes=[{
            'asset_id': TOKEN, 'price': '.024', 'size': '0', 'side': 'BUY',
        }],
    ), shard=0, generation=1, received_ts=10.1) == 1
    refresh = _book_refresh_without_metadata(
        ts=1_700_000_100_002,
        bids=[
            {'price': '.024', 'size': '10.72'},
            {'price': '.04', 'size': '5'},
        ],
        asks=[{'price': '.045', 'size': '12'}],
    )
    result = cache.apply_book_with_reason(
        refresh, shard=0, generation=1, received_ts=10.2)
    snap = cache.snapshot(TOKEN)
    assert result == cache_mod.BookApplyResult(
        applied=True, reason='reconciled_stale_snapshot')
    assert snap['tick_size'] == '0.001'
    assert snap['min_order_size'] == '5'
    assert snap['bids'] == [{'price': '0.04', 'size': '5'}]
    assert cache.stats()['reconciled_stale_snapshots'] == 1
    assert cache.stats()['stale_changes'] == 0
    assert cache.stats()['server_time_regressions'] == 0


def test_newer_identical_book_advances_timestamp_without_state_version():
    cache = _cache()
    assert cache.apply_book(_book(ts=1_700_000_100_000), shard=0,
                            generation=1, received_ts=10.0) is True
    before = cache.snapshot(TOKEN)
    assert cache.apply_book(_book(ts=1_700_000_200_000), shard=0,
                            generation=1, received_ts=10.1) is True
    after = cache.snapshot(TOKEN)
    assert after['book_timestamp_ms'] == 1_700_000_200_000
    assert after['last_applied_server_ts_ms'] == 1_700_000_200_000
    assert after['version'] == before['version']
    assert after['bids'] == before['bids']
    assert after['asks'] == before['asks']
