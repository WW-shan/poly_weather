from __future__ import annotations

import hashlib
import json

import clob_l2_replay as replay


def _manifest(tmp_path, *, session='s1', tokens=('tok', 'other'),
              universe_age_seconds=0.0):
    tokens = sorted(tokens)
    path = tmp_path / 'session_manifests' / f'{session}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path = tmp_path / 'session_manifests' / f'{session}.universe.json'
    snapshot = json.dumps([
        {'yes': token, 'accepting': True} for token in tokens
    ], sort_keys=True).encode()
    snapshot_path.write_bytes(snapshot)
    token_payload = json.dumps({
        'schema': 'poly_weather.clob_l2_token_universe_v1',
        'tokens': list(tokens),
    }, sort_keys=True, separators=(',', ':')).encode() + b'\n'
    token_sha = hashlib.sha256(token_payload).hexdigest()
    token_path = path.parent / 'token_sets' / f'{token_sha}.json'
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_bytes(token_payload)
    value = {
        'schema': 'poly_weather.clob_l2_session_manifest_v2',
        'session_id': session,
        'created_at_epoch': 1_000.0,
        'token_count': len(tokens),
        'shard_count': 1,
        'shard_ranges': [[0, len(tokens)]],
        'max_assets_per_shard': len(tokens),
        'token_universe': {
            'path': str(token_path.relative_to(tmp_path)),
            'sha256': token_sha,
            'size': len(token_payload),
            'token_count': len(tokens),
        },
        'universe_snapshot': {
            'path': str(snapshot_path.relative_to(tmp_path)),
            'sha256': hashlib.sha256(snapshot).hexdigest(),
            'size': len(snapshot),
        },
        'universe': {
            'exists': True,
            'mtime_epoch': 1_000.0 - universe_age_seconds,
        },
        'universe_age_seconds': universe_age_seconds,
        'universe_max_age_seconds': 3_600.0,
        'universe_fresh': universe_age_seconds <= 3_600.0,
    }
    payload = (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()
    path.write_bytes(payload)
    return path, hashlib.sha256(payload).hexdigest(), value


def _pair_manifest(tmp_path, *, session='pairs', shards=None):
    shards = shards or [['a-no', 'b-no'], ['a-yes', 'b-yes']]
    tokens = sorted(token for shard in shards for token in shard)
    path = tmp_path / 'session_manifests' / f'{session}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    snapshot = json.dumps([
        {'yes': token, 'accepting': True} for token in tokens
    ], sort_keys=True).encode()
    snapshot_path = path.parent / 'universe_snapshots' / (
        hashlib.sha256(snapshot).hexdigest() + '.json')
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_bytes(snapshot)
    token_payload = json.dumps({
        'schema': 'poly_weather.clob_l2_token_universe_v1',
        'tokens': tokens,
    }, sort_keys=True, separators=(',', ':')).encode() + b'\n'
    token_sha = hashlib.sha256(token_payload).hexdigest()
    token_path = path.parent / 'token_sets' / f'{token_sha}.json'
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_bytes(token_payload)
    membership = json.dumps({
        'schema': 'poly_weather.clob_l2_shard_membership_v1',
        'shards': shards,
    }, sort_keys=True, separators=(',', ':')).encode() + b'\n'
    membership_sha = hashlib.sha256(membership).hexdigest()
    membership_path = path.parent / 'shard_memberships' / f'{membership_sha}.json'
    membership_path.parent.mkdir(parents=True, exist_ok=True)
    membership_path.write_bytes(membership)
    ranges = []
    offset = 0
    for shard in shards:
        ranges.append([offset, offset + len(shard)])
        offset += len(shard)
    value = {
        'schema': 'poly_weather.clob_l2_session_manifest_v3',
        'session_id': session,
        'created_at_epoch': 1_000.0,
        'token_count': len(tokens),
        'shard_count': len(shards),
        'shard_ranges': ranges,
        'max_assets_per_shard': max(map(len, shards)),
        'shard_membership': {
            'path': str(membership_path.relative_to(tmp_path)),
            'sha256': membership_sha,
            'size': len(membership),
        },
        'token_universe': {
            'path': str(token_path.relative_to(tmp_path)),
            'sha256': token_sha,
            'size': len(token_payload),
            'token_count': len(tokens),
        },
        'universe_snapshot': {
            'path': str(snapshot_path.relative_to(tmp_path)),
            'sha256': hashlib.sha256(snapshot).hexdigest(),
            'size': len(snapshot),
        },
        'universe': {'exists': True, 'mtime_epoch': 1_000.0},
        'universe_age_seconds': 0.0,
        'universe_max_age_seconds': 3_600.0,
        'universe_fresh': True,
    }
    payload = (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()
    path.write_bytes(payload)
    return path, hashlib.sha256(payload).hexdigest(), value


def _book(token='tok', ts='1700000000000', bid='0.40', ask='0.45',
          bid_size='10', ask_size='12', hash_value='a' * 40):
    return {
        'schema': 'poly_weather.clob_market_event_v1',
        'received_ts': 1000.0, 'shard': 0, 'generation': 1,
        'session_id': 's1',
        'event': {
            'event_type': 'book', 'asset_id': token, 'market': 'cond',
            'timestamp': ts, 'hash': hash_value,
            'tick_size': '0.01',
            'bids': [{'price': bid, 'size': bid_size}],
            'asks': [{'price': ask, 'size': ask_size}],
        },
    }


def _delta(token='tok', ts='1700000001000', price='0.45', size='8',
           side='SELL', hash_value='b' * 40, received_ts=1001.0):
    return {
        'schema': 'poly_weather.clob_market_event_v1',
        'received_ts': received_ts, 'shard': 0, 'generation': 1,
        'session_id': 's1',
        'event': {
            'event_type': 'price_change', 'market': 'cond',
            'timestamp': ts,
            'price_changes': [{
                'asset_id': token, 'price': price, 'size': size,
                'side': side, 'hash': hash_value,
            }],
        },
    }


def test_replay_builds_depth_and_preserves_book_hash():
    r = replay.L2Replay()
    r.process(_book())
    r.process(_delta())
    snap = r.snapshot('tok', top_levels=2)
    assert snap['ready'] is True
    assert snap['asks'] == [{'price': '0.45', 'size': '8'}]
    assert snap['book_hash'] == 'b' * 40
    assert snap['last_update_ts_ms'] == 1_700_000_001_000


def test_replay_accepts_confirmed_empty_book_as_ready_zero_depth():
    row = _book()
    row['event']['event_type'] = 'book_empty'
    row['event']['synthetic'] = True
    row['event']['proof'] = 'rest_omitted_empty_confirmation'
    row['event']['bids'] = []
    row['event']['asks'] = []
    r = replay.L2Replay()
    assert r.process(row) is True
    snap = r.snapshot('tok')
    assert snap['ready'] is True
    assert snap['bids'] == []
    assert snap['asks'] == []
    assert snap['proof'] == 'rest_omitted_empty_confirmation'


def test_replay_preserves_synthetic_rest_book_provenance():
    row = _book()
    row['event']['synthetic'] = True
    row['event']['proof'] = 'rest_initial_book'
    r = replay.L2Replay()
    r.process(row)
    snap = r.snapshot('tok')
    assert snap['synthetic'] is True
    assert snap['proof'] == 'rest_initial_book'


def test_replay_clears_synthetic_provenance_on_disconnect():
    row = _book()
    row['event']['synthetic'] = True
    row['event']['proof'] = 'rest_initial_book'
    r = replay.L2Replay()
    r.process(row)
    r.process({
        'schema': 'poly_weather.clob_stream_status_event_v1',
        'received_ts': 1002.0, 'session_id': 's1',
        'status_event': {'event': 'disconnected', 'shard': 0,
                         'generation': 1, 'reason': 'socket closed'},
    })

    snap = r.snapshot('tok')
    assert snap['ready'] is False
    assert snap['synthetic'] is False
    assert snap['proof'] is None


def test_replay_marks_a_delta_before_a_full_book_as_a_gap():
    r = replay.L2Replay()
    r.process(_delta())
    assert r.snapshot('tok')['ready'] is False
    assert r.summary()['deltas_without_book'] == 1


def test_replay_bounds_deltas_waiting_for_an_initial_book():
    r = replay.L2Replay(max_pending_per_token=2)
    for i in range(3):
        row = _delta(ts=str(1_700_000_000_000 + i), size=str(8 + i),
                     received_ts=1000.0 + i)
        r.process(row)
    summary = r.summary()
    assert summary['pending_deltas_dropped'] == 1
    assert summary['pending_deltas'] == 2


def test_replay_applies_a_global_pending_cap_across_tokens():
    r = replay.L2Replay(max_pending_per_token=10, max_total_pending=1)
    r.process(_delta(token='a'))
    r.process(_delta(token='b', received_ts=1001.0))
    summary = r.summary()
    assert summary['pending_deltas'] == 1
    assert summary['pending_deltas_dropped'] == 1


def test_replay_invalidates_books_on_disconnect_and_requires_new_snapshot():
    r = replay.L2Replay()
    r.process(_book())
    r.process({
        'schema': 'poly_weather.clob_stream_status_event_v1',
        'received_ts': 1002.0, 'session_id': 's1',
        'status_event': {'event': 'disconnected', 'shard': 0,
                         'generation': 1, 'reason': 'socket closed'},
    })
    snap = r.snapshot('tok')
    assert snap['ready'] is False
    assert snap['book_timestamp_ms'] is None
    assert snap['received_ts'] is None
    assert snap['last_received_ts'] is None
    assert r.summary()['disconnects'] == 1


def test_replay_reports_implicit_session_change_without_boundary():
    r = replay.L2Replay()
    r.process(_book())
    changed = _delta()
    changed['session_id'] = 's2'
    changed['received_ts'] = 1002.0
    r.process(changed)
    assert r.summary()['implicit_session_boundaries'] == 1


def test_replay_rejects_malformed_json_and_nonfinite_levels():
    r = replay.L2Replay()
    r.process_line('{not-json')
    bad = _book()
    bad['event']['bids'][0]['size'] = 'nan'
    r.process(bad)
    summary = r.summary()
    assert summary['bad_json'] == 1
    assert summary['invalid_events'] == 1
    assert summary['ready_tokens'] == 0


def test_new_session_book_replaces_prior_session_provenance():
    r = replay.L2Replay()
    r.process({'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0})
    r.process(_book())
    r.process({'boundary': 'stop', 'session_id': 's1', 'received_ts': 1000.0})
    r.process({'boundary': 'start', 'session_id': 's2', 'received_ts': 1001.0})
    row = _book(ts='1700000002000', hash_value='c' * 40)
    row['session_id'] = 's2'
    row['received_ts'] = 1002.0
    r.process(row)
    snap = r.snapshot('tok')
    assert snap['ready'] is True
    assert snap['session_id'] == 's2'
    assert snap['book_hash'] == 'c' * 40


def test_reconnect_accepts_generation_reset_after_disconnect():
    r = replay.L2Replay()
    r.process(_book())
    r.process({
        'status_event': {'event': 'disconnected', 'shard': 0,
                         'generation': 2, 'received_ts': 1002.0},
        'received_ts': 1002.0,
    })
    r.process({
        'status_event': {'event': 'connected', 'shard': 0,
                         'generation': 1, 'received_ts': 1003.0},
        'received_ts': 1003.0,
    })
    row = _book(ts='1700000003000', hash_value='d' * 40)
    row['generation'] = 1
    row['received_ts'] = 1004.0
    r.process(row)
    assert r.snapshot('tok')['ready'] is True
    assert r.summary()['stale_generation_events'] == 0


def test_session_boundary_resets_generation_for_next_period():
    r = replay.L2Replay()
    r.process({'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0})
    r.process(_book())
    r.process(_delta())
    r.process({'boundary': 'stop', 'session_id': 's1', 'received_ts': 1000.0})
    r.process({'boundary': 'start', 'session_id': 's2', 'received_ts': 1001.0})
    row = _book(ts='1700000002000', hash_value='e' * 40)
    row['session_id'] = 's2'
    row['generation'] = 1
    row['received_ts'] = 1002.0
    r.process(row)
    assert r.snapshot('tok')['ready'] is True
    assert r.summary()['stale_generation_events'] == 0


def test_generation_advance_invalidates_only_the_affected_shard():
    """A shard reconnect must not erase a healthy peer shard's book."""
    r = replay.L2Replay()
    row = _book('tok', ts='1700000001000')
    row['shard'] = 0
    row['generation'] = 1
    r.process(row)
    row = _book('other', ts='1700000001000')
    row['shard'] = 1
    row['generation'] = 1
    r.process(row)

    changed = _book('tok', ts='1700000002000', bid='0.41', ask='0.44')
    changed['shard'] = 0
    changed['generation'] = 2
    changed['received_ts'] = 1002.0
    r.process(changed)

    assert r.snapshot('tok')['ready'] is True
    assert r.snapshot('other')['ready'] is True
    assert r.snapshot('other')['best_bid'] == '0.4'
    assert r.summary()['ready_tokens'] == 2


def test_replay_counts_only_adjacent_timestamp_regressions_not_watermark_distance():
    """A causal stream with one out-of-order batch must not count every later row."""
    r = replay.L2Replay()
    r.process(_book(ts='1700000000000'))
    r.process(_delta(ts='1700000001000', size='3', received_ts=1001.0))
    r.process(_delta(ts='1700000000900', size='4', received_ts=1002.0))
    # A newer row resumes the stream; the prior low server timestamp must not
    # make this new row a regression relative to the historical maximum.
    r.process(_delta(ts='1700000001500', size='5', received_ts=1003.0))
    assert r.summary()['server_time_regressions'] == 1


def test_replay_delta_older_than_snapshot_is_superseded():
    """A delta covered by the full-book timestamp cannot advance that book."""
    r = replay.L2Replay()
    r.process(_book())
    change = _delta(ts='1699999999998', size='9', received_ts=1001.0)
    assert r.process(change) is True
    assert r.snapshot('tok')['asks'][0]['size'] == '12'
    assert r.summary()['server_time_regressions'] == 0
    assert r.summary()['superseded_deltas'] == 1


def test_replay_superseded_delta_advances_receive_not_server_watermark():
    r = replay.L2Replay()
    r.process(_book(ts='1700000000000'))
    r.process(_delta(ts='1699999999998', size='9', received_ts=1001.0))

    snap = r.snapshot('tok')
    assert snap['last_update_ts_ms'] == 1_700_000_000_000
    assert snap['last_applied_server_ts_ms'] == 1_700_000_000_000
    assert snap['last_received_ts'] == 1001.0
    assert snap['asks'][0]['size'] == '12'
    assert r.summary()['superseded_deltas'] == 1


def test_replay_verifies_manifest_and_reports_missing_expected_tokens(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1002.0,
    })

    block = r.summary()['manifest']
    assert block['sessions_with_manifest'] == 1
    assert block['sessions_without_manifest'] == 0
    assert block['verified_sessions'] == 1
    assert block['invalid_sessions'] == 0
    assert block['incomplete_sessions'] == 1
    assert block['coverage_complete'] is False
    last = block['last_session']
    assert last['registered_tokens'] == 2
    assert last['ready_tokens'] == 1
    assert last['missing_ready_tokens'] == 1
    assert last['missing_ready_sample'] == ['other']


def test_replay_falls_back_to_content_addressed_manifest_copy(tmp_path):
    manifest_path, digest, manifest = _pair_manifest(tmp_path, session='s1')
    payload = manifest_path.read_bytes()
    stored = (tmp_path / 'session_manifests' / 'manifests' /
              f'{digest}.json')
    stored.parent.mkdir(parents=True, exist_ok=True)
    stored.write_bytes(payload)
    manifest_path.unlink()

    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })

    block = r.summary()['manifest']
    assert block['verified_sessions'] == 1
    assert block['invalid_sessions'] == 0


def test_replay_reports_stale_universe_manifest_incomplete(tmp_path):
    manifest_path, digest, manifest = _manifest(
        tmp_path, universe_age_seconds=3_700.0)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })

    block = r.summary()['manifest']
    assert block['verified_sessions'] == 1
    assert block['stale_universe_sessions'] == 1
    assert block['coverage_complete'] is False
    assert block['last_session']['universe_fresh'] is False


def test_replay_rejects_start_boundary_universe_freshness_disagreement(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': False,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })

    block = r.summary()['manifest']
    assert block['invalid_sessions'] == 1
    assert any('freshness' in error for error in block['errors'])


def test_replay_rejects_bounded_stop_missing_token_disagreement(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1002.0,
        'session_complete': False,
        'missing_token_count': 0,
        'missing_tokens_sample': [],
    })

    last = r.summary()['manifest']['last_session']
    assert last['missing_ready_tokens'] == 1
    assert last['boundary_disagreement'] is True
    assert last['session_complete'] is False




def test_replay_preserves_stale_skip_and_cache_rejection_reason(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path, tokens=('tok',))
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': 1, 'shard_count': 1,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1002.0,
        'session_complete': True, 'registered_tokens': 1,
        'ready_tokens': 1, 'missing_token_count': 0,
        'missing_tokens_sample': [], 'universe_fresh': True,
        'health': {'gaps': 0, 'reconnects': 0, 'errors': [],
                   'parse_errors': 0, 'cache_rejections': 0,
                   'cache_rejection_reasons': {},
                   'stale_cache_skips': 1,
                   'stale_cache_skip_reasons': {'stale_snapshot': 1},
                   'persistence_errors': 0},
        'cache_stats': {'buffer_drops': 0, 'stale_changes': 1,
                        'server_time_regressions': 1},
    })
    last = r.summary()['manifest']['last_session']
    assert last['session_complete'] is True
    assert last['boundary_stale_cache_skips'] == 1
    assert last['boundary_stale_cache_skip_reasons'] == {'stale_snapshot': 1}
    assert last['boundary_cache_rejection_reasons'] == {}


def test_replay_rejects_stop_boundary_without_matching_start(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    # This is the shape produced by the incomplete refactor: a stop boundary
    # exists, but no start boundary ever admitted the session.  Stop itself
    # does not normally repeat manifest refs, so attach only verifiable ones.
    assert r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 'orphan', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    }) is True
    # Simulate an orphan stop for a different session after the valid start.
    assert r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 'orphan-2', 'received_ts': 1002.0,
        'session_complete': True,
    }) is True
    block = r.summary()['manifest']
    assert block['coverage_complete'] is False
    assert any('without matching start' in error for error in block['errors'])


def test_replay_keeps_session_complete_after_stale_snapshot_overlap(tmp_path):
    """Timestamp overlap is audited, but the ready book remains usable."""
    manifest_path, digest, manifest = _manifest(tmp_path, tokens=('tok',))
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok', ts='1700000000000'))
    r.process(_delta('tok', ts='1700000100000', size='8', received_ts=1001.0))
    r.process(_delta('tok', ts='1700000000500', size='9', received_ts=1002.0))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1002.0,
        'session_complete': True,
        'registered_tokens': 1,
        'ready_tokens': 1,
        'missing_token_count': 0,
        'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {'gaps': 0, 'reconnects': 0, 'errors': [],
                   'parse_errors': 0, 'cache_rejections': 0,
                   'persistence_errors': 0, 'stale_cache_skips': 0},
        'cache_stats': {'buffer_drops': 0, 'stale_changes': 1,
                        'server_time_regressions': 1},
    })

    last = r.summary()['manifest']['last_session']
    assert r.summary()['server_time_regressions'] == 1
    assert last['session_complete'] is True
    assert last['boundary_disagreement'] is False
    assert last['server_time_regression_count'] == 1
    assert last['boundary_stale_changes'] == 1
    assert r.summary()['large_server_time_regressions'] == 1
    assert r.summary()['manifest']['coverage_complete'] is True


def test_regressed_book_is_stale_skip_and_preserves_newer_book():
    """A full snapshot older than the current watermark cannot rewind depth."""
    r = replay.L2Replay()
    r.process(_book(ts='1700000000000', bid='0.40', ask='0.45'))
    assert r.process(_book(ts='1699999999000', bid='0.30', ask='0.35')) is False

    snap = r.snapshot('tok')
    assert snap['best_bid'] == '0.4'
    assert snap['best_ask'] == '0.45'
    assert snap['last_update_ts_ms'] == 1_700_000_000_000
    assert snap['last_applied_server_ts_ms'] == 1_700_000_000_000
    assert r.summary()['server_time_regressions'] == 1


def test_replay_reconciles_late_book_against_newer_delta_chain():
    r = replay.L2Replay()
    assert r.process(_book(ts='1700000000000', ask_size='7')) is True
    assert r.process(_delta(
        ts='1700000000010', size='8', received_ts=1001.0)) is True

    late = _book(
        ts='1700000000005', ask_size='7', hash_value='c' * 40)
    late['received_ts'] = 1002.0

    assert r.process(late) is True
    snap = r.snapshot('tok')
    assert snap['asks'] == [{'price': '0.45', 'size': '8'}]
    assert r.summary()['server_time_regressions'] == 0
    assert r.summary()['reconciled_stale_snapshots'] == 1


def test_replay_ignores_delta_superseded_by_newer_full_book():
    r = replay.L2Replay()
    assert r.process(_book(
        ts='1700000000010', ask_size='7', hash_value='c' * 40)) is True

    late = _delta(
        ts='1700000000000', size='999', received_ts=1001.0)
    assert r.process(late) is True

    snap = r.snapshot('tok')
    assert snap['asks'] == [{'price': '0.45', 'size': '7'}]
    assert r.summary()['server_time_regressions'] == 0
    assert r.summary()['superseded_deltas'] == 1


def test_replay_keeps_unproven_late_book_as_server_regression():
    r = replay.L2Replay()
    assert r.process(_book(ts='1700000000000', ask_size='7')) is True
    assert r.process(_delta(
        ts='1700000000010', size='8', received_ts=1001.0)) is True

    late = _book(
        ts='1700000000005', bid='0.30', ask_size='7',
        hash_value='c' * 40)
    late['received_ts'] = 1002.0

    assert r.process(late) is False
    snap = r.snapshot('tok')
    assert snap['bids'] == [{'price': '0.4', 'size': '10'}]
    assert snap['asks'] == [{'price': '0.45', 'size': '8'}]
    assert r.summary()['server_time_regressions'] == 1
    assert r.summary()['reconciled_stale_snapshots'] == 0


def test_small_regressed_delta_is_stale_skip():
    """A delta older than the current snapshot cannot rewind depth."""
    r = replay.L2Replay()
    r.process(_book(ts='1700000000000'))
    r.process(_delta(
        ts='1700000001000', size='8', received_ts=1000.5))
    assert r.process(_delta(
        ts='1700000000900', size='3', received_ts=1001.0)) is False

    snap = r.snapshot('tok')
    assert snap['asks'] == [{'price': '0.45', 'size': '8'}]
    assert snap['last_update_ts_ms'] == 1_700_000_001_000
    assert snap['last_applied_server_ts_ms'] == 1_700_000_001_000
    assert r.summary()['server_time_regressions'] == 1
    assert r.summary()['large_server_time_regressions'] == 0


def test_replay_session_state_is_not_contaminated_by_prior_snapshot(tmp_path):
    """A stopped session's final state cannot count toward a later session."""
    manifest_path, digest, manifest = _manifest(tmp_path, tokens=('tok', 'other'))
    r = replay.L2Replay()
    r.manifest_root = tmp_path

    def start(session, received):
        return {
            'schema': 'poly_weather.clob_l2_session_boundary_v1',
            'boundary': 'start', 'session_id': session,
            'received_ts': received,
            'registered_tokens': manifest['token_count'],
            'shard_count': manifest['shard_count'],
            'universe_fresh': True,
            'manifest_path': str(manifest_path.relative_to(tmp_path)),
            'manifest_sha256': digest,
        }

    stop = {
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1004.0,
        'session_complete': True, 'registered_tokens': 2, 'ready_tokens': 2,
        'missing_token_count': 0, 'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {'gaps': 0, 'reconnects': 0, 'errors': [],
                   'parse_errors': 0, 'cache_rejections': 0,
                   'persistence_errors': 0, 'stale_cache_skips': 0},
        'cache_stats': {'buffer_drops': 0, 'stale_changes': 0,
                        'server_time_regressions': 0},
    }

    r.process(start('s1', 900.0))
    r.process(_book('tok'))
    r.process(_book('other'))
    r.process(stop)
    r.process(start('s2', 1100.0))
    first = r.snapshot('tok')
    second = r.snapshot('other')
    assert first['ready'] is False
    assert second['ready'] is False
    assert first['session_id'] == 's2'
    assert second['session_id'] == 's2'


def test_replay_rejects_complete_claim_after_recovered_generation_gap(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))
    r.process(_book('other'))
    r.process({
        'schema': 'poly_weather.clob_stream_status_event_v1',
        'received_ts': 1001.0, 'session_id': 's1',
        'status_event': {'event': 'disconnected', 'shard': 0,
                         'generation': 1},
    })
    r.process({
        'schema': 'poly_weather.clob_stream_status_event_v1',
        'received_ts': 1002.0, 'session_id': 's1',
        'status_event': {'event': 'connected', 'shard': 0,
                         'generation': 2},
    })
    for token in ('tok', 'other'):
        row = _book(token, ts='1700000003000')
        row['generation'] = 2
        row['received_ts'] = 1003.0
        r.process(row)
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1004.0,
        'session_complete': True,
        'registered_tokens': 2,
        'ready_tokens': 2,
        'missing_token_count': 0,
        'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {'gaps': 1, 'reconnects': 1, 'errors': []},
        'cache_stats': {'buffer_drops': 0},
    })

    block = r.summary()['manifest']
    last = block['last_session']
    assert last['session_complete'] is False
    assert last['boundary_disagreement'] is True
    assert last['replay_gap_count'] > 0
    assert block['coverage_complete'] is False


def test_replay_rejects_complete_claim_with_boundary_health_errors(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))
    r.process(_book('other'))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1004.0,
        'session_complete': True,
        'registered_tokens': 2,
        'ready_tokens': 2,
        'missing_token_count': 0,
        'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {'gaps': 0, 'reconnects': 0,
                   'errors': [{'kind': 'connection', 'error': 'lost'}]},
        'cache_stats': {'buffer_drops': 0},
    })

    block = r.summary()['manifest']
    last = block['last_session']
    assert last['session_complete'] is False
    assert last['boundary_health_error_count'] == 1
    assert block['coverage_complete'] is False


def test_replay_accepts_clean_closed_session(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))
    r.process(_book('other'))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1004.0,
        'session_complete': True,
        'registered_tokens': 2,
        'ready_tokens': 2,
        'missing_token_count': 0,
        'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {
            'gaps': 0, 'reconnects': 0, 'errors': [],
            'parse_errors': 0, 'cache_rejections': 0,
            'persistence_errors': 0, 'stale_cache_skips': 0,
            'physical_connections': 5,
            'physical_disconnects': 1,
            'recovered_transport_losses': 1,
            'uncovered_transport_losses': 0,
            'redundancy_degraded_events': 1,
            'replicas_per_shard': 2,
            'redundancy_ready': True,
            'lane_reconnects': 1,
            'replica_duplicates': 9,
            'replica_bootstrap_superseded': 2,
            'replica_reorder_pending': 0,
            'continuity_events': [{'covered': True, 'lane': 0}],
        },
        'cache_stats': {'buffer_drops': 0, 'stale_changes': 0,
                        'server_time_regressions': 0},
        'session_clean': True,
    })

    block = r.summary()['manifest']
    last = block['last_session']
    assert last['session_complete'] is True
    assert last['boundary_gap_evidence'] is False
    assert last['session_clean'] is True
    assert last['boundary_continuity']['replicas_per_shard'] == 2
    assert last['boundary_continuity']['recovered_transport_losses'] == 1
    assert last['boundary_continuity']['uncovered_transport_losses'] == 0
    assert last['boundary_continuity']['redundancy_ready'] is True
    assert last['boundary_continuity']['continuity_event_count'] == 1
    assert block['complete_sessions'] == 1
    assert block['clean_sessions'] == 1
    assert block['coverage_complete'] is True


def test_replay_rejects_market_event_after_stop_from_clean_gate(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))
    r.process(_book('other'))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1004.0,
        'session_complete': True,
        'session_clean': True,
        'registered_tokens': 2,
        'ready_tokens': 2,
        'missing_token_count': 0,
        'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {'gaps': 0, 'reconnects': 0, 'errors': [],
                   'parse_errors': 0, 'cache_rejections': 0,
                   'persistence_errors': 0, 'stale_cache_skips': 0},
        'cache_stats': {'buffer_drops': 0, 'stale_changes': 0,
                        'server_time_regressions': 0},
    })
    assert r.process(_delta(received_ts=1005.0)) is False

    block = r.summary()['manifest']
    last = block['last_session']
    assert last['events_after_session_stop'] == 1
    assert last['session_complete'] is False
    assert last['session_clean'] is False
    assert block['clean_sessions'] == 0
    assert block['coverage_complete'] is False



def test_replay_native_nonclean_boundary_is_not_strict_clean(tmp_path):
    """A complete token-coverage session must not become clean by inference."""
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))
    r.process(_book('other'))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1004.0,
        'session_complete': True,
        'session_clean': False,
        'registered_tokens': 2,
        'ready_tokens': 2,
        'missing_token_count': 0,
        'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {'gaps': 0, 'reconnects': 0, 'errors': [],
                   'parse_errors': 0, 'cache_rejections': 0,
                   'persistence_errors': 0, 'stale_cache_skips': 0},
        'cache_stats': {'buffer_drops': 0, 'stale_changes': 1,
                        'server_time_regressions': 0},
    })

    block = r.summary()['manifest']
    assert block['coverage_complete'] is True
    assert block['complete_sessions'] == 1
    assert block['clean_sessions'] == 0
    assert block['last_session']['session_clean'] is False


def test_replay_small_regression_is_not_completeness_failure(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path, tokens=('tok',))
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok', ts='1700000000000'))
    r.process(_delta('tok', ts='1700000001100', size='8', received_ts=1000.5))
    r.process(_delta('tok', ts='1700000000900', size='9', received_ts=1001.0))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1002.0,
        'session_complete': True,
        'registered_tokens': 1,
        'ready_tokens': 1,
        'missing_token_count': 0,
        'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {'gaps': 0, 'reconnects': 0, 'errors': [],
                   'parse_errors': 0, 'cache_rejections': 0,
                   'persistence_errors': 0, 'stale_cache_skips': 0},
        'cache_stats': {'buffer_drops': 0, 'stale_changes': 0,
                        'server_time_regressions': 1},
    })
    last = r.summary()['manifest']['last_session']
    assert last['server_time_regression_count'] == 1
    assert last['large_server_time_regression_count'] == 0
    assert last['boundary_disagreement'] is False
    assert last['session_complete'] is True


def test_replay_treats_boundary_server_regressions_as_audit_only(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))
    r.process(_book('other'))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1004.0,
        'session_complete': True,
        'registered_tokens': 2,
        'ready_tokens': 2,
        'missing_token_count': 0,
        'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {'gaps': 0, 'reconnects': 0, 'errors': [],
                   'parse_errors': 0, 'cache_rejections': 0,
                   'persistence_errors': 0, 'stale_cache_skips': 0},
        'cache_stats': {'buffer_drops': 0, 'stale_changes': 0,
                        'server_time_regressions': 26},
    })

    last = r.summary()['manifest']['last_session']
    assert last['boundary_server_time_regressions'] == 26
    assert last['boundary_gap_evidence'] is False
    assert last['session_complete'] is True


def test_replay_rejects_complete_claim_with_boundary_cache_drops(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))
    r.process(_book('other'))
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1004.0,
        'session_complete': True,
        'registered_tokens': 2,
        'ready_tokens': 2,
        'missing_token_count': 0,
        'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {'gaps': 0, 'reconnects': 0, 'errors': []},
        'cache_stats': {'buffer_drops': 1},
    })

    last = r.summary()['manifest']['last_session']
    assert last['session_complete'] is False
    assert last['boundary_cache_buffer_drops'] == 1
    assert last['boundary_gap_evidence'] is True


def test_replay_rejects_tampered_session_manifest(tmp_path):
    manifest_path, _digest, manifest = _manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': '0' * 64,
    })
    r.process(_book('tok'))

    block = r.summary()['manifest']
    assert block['verified_sessions'] == 0
    assert block['invalid_sessions'] == 1
    assert block['coverage_complete'] is False
    assert 'sha256 mismatch' in block['errors'][0]


def test_replay_rejects_tampered_universe_snapshot(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    snapshot_path = tmp_path / manifest['universe_snapshot']['path']
    snapshot_payload = bytearray(snapshot_path.read_bytes())
    snapshot_payload[0] ^= 1
    snapshot_path.write_bytes(snapshot_payload)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))

    block = r.summary()['manifest']
    assert block['verified_sessions'] == 0
    assert block['invalid_sessions'] == 1
    assert block['coverage_complete'] is False
    assert any('snapshot sha256 mismatch' in error for error in block['errors'])


def test_replay_rejects_tampered_content_addressed_token_universe(tmp_path):
    manifest_path, digest, manifest = _manifest(tmp_path)
    token_path = tmp_path / manifest['token_universe']['path']
    token_payload = bytearray(token_path.read_bytes())
    token_payload[0] ^= 1
    token_path.write_bytes(token_payload)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    r.process(_book('tok'))

    block = r.summary()['manifest']
    assert block['verified_sessions'] == 0
    assert block['invalid_sessions'] == 1
    assert block['coverage_complete'] is False
    assert any('token universe sha256 mismatch' in error
               for error in block['errors'])


def test_replay_supports_historical_v1_manifest_with_snapshot(tmp_path):
    tokens = sorted(['tok', 'other'])
    snapshot_path = tmp_path / 'session_manifests' / 'v1.universe.json'
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot = json.dumps([
        {'yes': token, 'accepting': True} for token in tokens
    ], sort_keys=True).encode()
    snapshot_path.write_bytes(snapshot)
    manifest = {
        'schema': 'poly_weather.clob_l2_session_manifest_v1',
        'session_id': 'v1',
        'tokens': tokens,
        'token_count': len(tokens),
        'shards': [tokens],
        'shard_count': 1,
        'universe_snapshot': {
            'path': str(snapshot_path.relative_to(tmp_path)),
            'sha256': hashlib.sha256(snapshot).hexdigest(),
            'size': len(snapshot),
        },
    }
    manifest_path = tmp_path / 'session_manifests' / 'v1.json'
    payload = (json.dumps(manifest, sort_keys=True) + '\n').encode()
    manifest_path.write_bytes(payload)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 'v1', 'received_ts': 900.0,
        'registered_tokens': len(tokens),
        'shard_count': 1,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': hashlib.sha256(payload).hexdigest(),
    })
    book = _book('tok')
    book['session_id'] = 'v1'
    r.process(book)

    last = r.summary()['manifest']['last_session']
    assert last['manifest_verified'] is True
    assert last['missing_ready_sample'] == ['other']


def test_replay_marks_legacy_boundary_without_manifest_incomplete(tmp_path):
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 'legacy', 'received_ts': 900.0,
    })
    r.process(_book('tok'))
    block = r.summary()['manifest']
    assert block['sessions_without_manifest'] == 1
    assert block['verified_sessions'] == 0
    assert block['coverage_complete'] is False


def test_replay_files_can_select_one_session_from_shared_tape(tmp_path):
    path = tmp_path / 'events.jsonl'
    rows = []
    for session, bid, ask, received in (
            ('s1', '0.40', '0.45', 1000.0),
            ('s2', '0.30', '0.35', 2000.0)):
        book = _book(ts=str(int(received * 1000)), bid=bid, ask=ask)
        book['session_id'] = session
        book['received_ts'] = received
        rows.extend([
            {'schema': 'poly_weather.clob_l2_session_boundary_v1',
             'boundary': 'start', 'session_id': session,
             'received_ts': received - 1.0},
            book,
            {'schema': 'poly_weather.clob_l2_session_boundary_v1',
             'boundary': 'stop', 'session_id': session,
             'received_ts': received + 1.0},
        ])
    path.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')

    replayed, snapshots = replay.replay_files(
        [path], session='s2', tokens=['tok'])

    summary = replayed.summary()
    assert summary['sessions'] == 1
    assert summary['boundaries'] == {'start': 1, 'stop': 1}
    assert summary['event_counts'] == {'event:book': 1}
    assert summary['manifest']['manifest_root'] == str(tmp_path)
    # The selected session ended cleanly, so its final book is intentionally
    # invalidated rather than leaking into a post-session snapshot.
    assert snapshots['tok']['ready'] is False
    assert snapshots['tok']['error_reason'] == 'stream session stopped'
    session_result = summary['manifest']['last_session']
    assert session_result['session_id'] == 's2'
    assert session_result['closed'] is True


def test_tick_after_newer_snapshot_is_stale_skip():
    """An older tick event cannot rewind the current grid."""
    r = replay.L2Replay()
    r.process(_book(ts='1700000002000'))
    tick = {
        'event': {'event_type': 'tick_size_change', 'asset_id': 'tok',
                  'timestamp': '1700000001500', 'old_tick_size': '0.01',
                  'new_tick_size': '0.001'},
        'shard': 0, 'generation': 1, 'received_ts': 1001.0,
    }
    assert r.process(tick) is False
    snap = r.snapshot('tok')
    assert snap['tick_size'] == '0.01'
    assert snap['last_update_ts_ms'] == 1_700_000_002_000
    assert r.summary()['out_of_order_ticks'] == 0
    assert r.summary()['server_time_regressions'] == 1


def test_replay_and_live_cache_agree_on_adjacent_regression_count():
    import clob_book_cache as cache_mod

    cache = cache_mod.BookCache()
    cache.register_tokens(['tok'], shard=0, generation=1)
    r = replay.L2Replay()
    events = [
        _book(ts='1700000000000'),
        _delta(ts='1699999999000', size='3', received_ts=1001.0),
        _delta(ts='1700000000500', size='4', received_ts=1002.0),
        _delta(ts='1699999998000', size='5', received_ts=1003.0),
    ]
    for row in events:
        r.process(row)
        event = row['event']
        if event['event_type'] == 'book':
            cache.apply_book(event, shard=0, generation=1,
                             received_ts=row['received_ts'])
        else:
            cache.apply_price_change(event, shard=0, generation=1,
                                     received_ts=row['received_ts'])
    assert r.summary()['server_time_regressions'] == \
        cache.stats()['server_time_regressions']


def test_replay_counts_each_token_adjacent_regression_once():
    r = replay.L2Replay()
    r.process(_book('tok', ts='1700000000000'))
    r.process(_delta('tok', ts='1700000000500', size='3', received_ts=1001.0))
    r.process(_delta('tok', ts='1700000000499', size='4', received_ts=1002.0))
    r.process(_delta('tok', ts='1700000000498', size='5', received_ts=1003.0))
    assert r.summary()['server_time_regressions'] == 2


def test_token_local_adjacent_regression_count_is_stable_across_interleaving():
    r = replay.L2Replay()
    for token in ('tok', 'other'):
        r.process(_book(token, ts='1700000000000'))
    # Interleave two tokens with distinct local timestamps.  Global ordering
    # must not turn either token's local sequence into repeated regressions.
    r.process(_delta('tok', ts='1700000000500', received_ts=1001.0))
    r.process(_delta('other', ts='1700000000400', received_ts=1002.0))
    r.process(_delta('tok', ts='1700000000600', received_ts=1003.0))
    # The stale event must propose a different aggregate size; an exact
    # retransmission is an idempotent no-op and is tested separately.
    r.process(_delta('other', ts='1700000000300', size='9', received_ts=1004.0))
    assert r.summary()['server_time_regressions'] == 1


def test_replay_idempotent_stale_delta_is_not_an_anomaly():
    r = replay.L2Replay()
    r.process(_book('tok', ts='1700000000000', ask='0.45', ask_size='12'))
    r.process(_delta('tok', ts='1700000000200', price='0.45', size='8',
                     received_ts=1001.0))
    # The delayed retransmission repeats the already-current aggregate.
    r.process(_delta('tok', ts='1700000000100', price='0.45', size='8',
                     received_ts=1002.0))
    assert r.summary()['server_time_regressions'] == 0
    assert r.snapshot('tok')['asks'] == [{'price': '0.45', 'size': '8'}]



def test_multi_token_price_change_does_not_multiply_regression_count():
    r = replay.L2Replay()
    r.process(_book('tok', ts='1700000000000'))
    r.process(_book('other', ts='1700000000000'))
    r.process(_delta('tok', ts='1700000000500', size='8', received_ts=1000.5))
    r.process(_delta('other', ts='1700000000500', size='8', received_ts=1000.6))
    # Both tokens regress once in one event; the count is per token update,
    # not per price-change row inside the token update.
    event = {
        'event': {
            'event_type': 'price_change',
            'timestamp': '1700000000300',
            'price_changes': [
                {'asset_id': 'tok', 'price': '0.45', 'size': '10', 'side': 'SELL'},
                {'asset_id': 'tok', 'price': '0.46', 'size': '11', 'side': 'SELL'},
                {'asset_id': 'other', 'price': '0.45', 'size': '12', 'side': 'SELL'},
            ],
        },
        'shard': 0, 'generation': 1, 'received_ts': 1001.0,
    }
    r.process(event)
    assert r.summary()['server_time_regressions'] == 2


def test_replay_ignores_deltas_from_non_owning_shard():
    r = replay.L2Replay()
    row = _book('tok', ts='1700000000000')
    row['shard'] = 0
    r.process(row)
    foreign = _delta('tok', ts='1700000001000', received_ts=1001.0)
    foreign['shard'] = 1
    r.process(foreign)
    assert r.snapshot('tok')['asks'][0]['size'] == '12'
    # Foreign-shard duplication must not mutate or count as a local regression.
    assert r.summary()['server_time_regressions'] == 0
    assert r.summary()['stale_generation_events'] >= 0


def test_replay_rejects_delta_from_duplicate_shard_after_book():
    r = replay.L2Replay()
    book = _book('tok', ts='1700000000000')
    book['shard'] = 0
    r.process(book)
    duplicate = _delta('tok', ts='1700000000500', size='99', received_ts=1001.0)
    duplicate['shard'] = 1
    r.process(duplicate)
    assert r.snapshot('tok')['asks'][0]['size'] == '12'
    assert r.snapshot('tok')['shard'] == 0
    assert r.summary()['server_time_regressions'] == 0


def test_prebook_delta_does_not_assign_token_to_wrong_shard():
    """A delta arriving before a full book must not lock the token's shard."""
    r = replay.L2Replay()
    delta = _delta('tok', ts='1700000000500', size='9', received_ts=1001.0)
    delta['shard'] = 0
    r.process(delta)
    book = _book('tok', ts='1700000000000')
    book['shard'] = 1
    book['received_ts'] = 1002.0
    assert r.process(book) is True
    snap = r.snapshot('tok')
    assert snap['ready'] is True
    assert snap['shard'] == 1
    assert snap['asks'][0]['size'] == '12'


def test_pending_deltas_from_foreign_shard_do_not_apply_to_book():
    r = replay.L2Replay()
    foreign = _delta('tok', ts='1700000000500', size='9', received_ts=1001.0)
    foreign['shard'] = 0
    r.process(foreign)
    book = _book('tok', ts='1700000000000')
    book['shard'] = 1
    book['received_ts'] = 1002.0
    r.process(book)
    snap = r.snapshot('tok')
    assert snap['ready'] is True
    assert snap['asks'][0]['size'] == '12'


def test_replay_rejects_large_regressed_book_without_overwriting_depth():
    r = replay.L2Replay()
    r.process(_book(ts='1700000100000', bid='0.40', ask='0.45'))
    stale = _book(ts='1699999900000', bid='0.30', ask='0.35')
    stale['received_ts'] = 1001.0
    assert r.process(stale) is False
    snap = r.snapshot('tok')
    assert snap['ready'] is True
    assert snap['best_bid'] == '0.4'
    assert snap['best_ask'] == '0.45'
    summary = r.summary()
    assert summary['server_time_regressions'] == 1
    assert summary['large_server_time_regressions'] == 1
    assert summary['rejected_large_server_updates'] == 1
    assert summary['repair_required_tokens'] == 0
    assert summary['out_of_order_books'] == 0


def test_replay_rejects_large_regressed_delta_without_overwriting_depth():
    r = replay.L2Replay()
    r.process(_book(ts='1700000000000'))
    r.process(_delta(ts='1700000100000', size='5', received_ts=1000.5))
    assert r.process(_delta(
        ts='1700000000500', size='999', received_ts=1001.0)) is False
    snap = r.snapshot('tok')
    assert snap['ready'] is True
    assert snap['asks'] == [{'price': '0.45', 'size': '5'}]
    summary = r.summary()
    assert summary['server_time_regressions'] == 1
    assert summary['large_server_time_regressions'] == 1
    assert summary['rejected_large_server_updates'] == 1
    assert summary['repair_required_tokens'] == 0
    assert summary['out_of_order_deltas'] == 0


def test_replay_rejects_large_regressed_tick_without_changing_grid():
    r = replay.L2Replay()
    r.process(_book(ts='1700000100000'))
    tick = {
        'event': {'event_type': 'tick_size_change', 'asset_id': 'tok',
                  'timestamp': '1699999900000', 'old_tick_size': '0.01',
                  'new_tick_size': '0.001'},
        'shard': 0, 'generation': 1, 'received_ts': 1001.0,
    }
    assert r.process(tick) is False
    assert r.snapshot('tok')['tick_size'] == '0.01'
    summary = r.summary()
    assert summary['server_time_regressions'] == 1
    assert summary['large_server_time_regressions'] == 1
    assert summary['rejected_large_server_updates'] == 1
    assert summary['repair_required_tokens'] == 0
    assert summary['out_of_order_ticks'] == 0


def test_replay_and_live_cache_agree_on_large_regression_rejection():
    import clob_book_cache as cache_mod

    cache = cache_mod.BookCache()
    cache.register_tokens(['tok'], shard=0, generation=1)
    r = replay.L2Replay()
    rows = [
        _book(ts='1700000000000'),
        _delta(ts='1700000100000', size='5', received_ts=1000.5),
        _delta(ts='1700000000500', size='999', received_ts=1001.0),
    ]
    for row in rows:
        r.process(row)
        event = row['event']
        if event['event_type'] == 'book':
            cache.apply_book(event, shard=0, generation=1,
                             received_ts=row['received_ts'])
        else:
            cache.apply_price_change(event, shard=0, generation=1,
                                     received_ts=row['received_ts'])
    assert r.snapshot('tok')['asks'] == cache.snapshot('tok')['asks']
    assert r.summary()['large_server_time_regressions'] == \
        cache.stats()['large_server_time_regressions']
    assert r.summary()['rejected_large_server_updates'] == \
        cache.stats()['rejected_large_server_updates']


def test_replay_keeps_latest_book_after_stale_snapshot_and_applies_fresh_one():
    r = replay.L2Replay()
    r.process(_book(ts='1700000100000', bid='0.40', ask='0.45'))
    stale = _book(ts='1699999900000', bid='0.20', ask='0.30')
    stale['received_ts'] = 1001.0
    assert r.process(stale) is False
    assert r.summary()['repair_required_tokens'] == 0
    assert r.snapshot('tok')['best_bid'] == '0.4'
    fresh = _book(ts='1700000100500', bid='0.41', ask='0.44')
    fresh['received_ts'] = 1002.0
    assert r.process(fresh) is True
    snap = r.snapshot('tok')
    assert snap['ready'] is True
    assert snap['best_bid'] == '0.41'


def test_replay_small_regression_does_not_require_repair():
    r = replay.L2Replay()
    r.process(_book(ts='1700000000000'))
    r.process(_delta(ts='1700000001000', size='8', received_ts=1000.5))
    r.process(_delta(ts='1700000000900', size='3', received_ts=1001.0))
    summary = r.summary()
    assert summary['server_time_regressions'] == 1
    assert summary['large_server_time_regressions'] == 0
    assert summary['repair_required_tokens'] == 0
    assert r.snapshot('tok')['ready'] is True


def test_pending_cap_reports_dropped_change_rows():
    r = replay.L2Replay(max_pending_per_token=1, max_total_pending=1)
    r.process(_delta('tok', ts='1700000000500', size='3', received_ts=1001.0))
    r.process(_delta('tok', ts='1700000000600', size='4', received_ts=1002.0))
    summary = r.summary()
    assert summary['pending_deltas_dropped'] == 1
    assert summary['pending_deltas_dropped_changes'] == 1


def test_replay_counts_large_regression_per_session():
    r = replay.L2Replay()
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 900.0,
    })
    r.process(_book('tok', ts='1700000100000'))
    stale = _book('tok', ts='1699999900000', bid='0.20', ask='0.30')
    stale['received_ts'] = 1001.0
    r.process(stale)
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1002.0,
    })
    summary = r.summary()
    assert summary['large_server_time_regressions'] == 1
    assert summary['manifest']['last_session']['large_server_time_regression_count'] == 1


def test_buffered_delta_older_than_new_book_does_not_apply():
    r = replay.L2Replay()
    # A delta is received before the initial book, but its exchange timestamp
    # is far older than the book that arrives later.
    r.process(_delta(ts='1699999900000', size='999', received_ts=1000.0))
    r.process(_book(ts='1700000100000'))
    assert r.snapshot('tok')['asks'][0]['size'] == '12'
    summary = r.summary()
    assert summary['buffered_deltas_applied'] == 0
    assert summary['server_time_regressions'] == 0


def test_compact_token_level_replay_fails_closed_without_snapshot():
    r = replay.L2Replay(max_pending_per_token=2, max_total_pending=4)
    for i in range(4):
        r.process(_delta('tok', ts=str(1_700_000_000_000 + i),
                         size=str(3 + i), received_ts=1001.0 + i))
    summary = r.summary()
    assert summary['deltas_without_book'] == 4
    assert summary['pending_deltas_dropped'] == 2
    assert summary['pending_deltas_dropped_changes'] == 2
    assert summary['ready_tokens'] == 0


def test_replay_stale_delta_after_newer_book_does_not_invalidate():
    r = replay.L2Replay()
    r.process(_book(ts='1700000100000'))
    assert r.process(_delta(
        ts='1699999900000', size='999', received_ts=1001.0)) is True
    snap = r.snapshot('tok')
    assert snap['ready'] is True
    assert snap['asks'][0]['size'] == '12'
    summary = r.summary()
    assert summary['large_server_time_regressions'] == 0
    assert summary['rejected_large_server_updates'] == 0
    assert summary['repair_required_tokens'] == 0
    assert summary['superseded_deltas'] == 1


def test_replay_stale_book_after_newer_book_does_not_invalidate():
    r = replay.L2Replay()
    r.process(_book(ts='1700000100000', bid='0.40', ask='0.45'))
    stale = _book(ts='1699999900000', bid='0.20', ask='0.30')
    stale['received_ts'] = 1001.0
    assert r.process(stale) is False
    snap = r.snapshot('tok')
    assert snap['ready'] is True
    assert snap['best_bid'] == '0.4'
    assert snap['best_ask'] == '0.45'
    assert r.summary()['repair_required_tokens'] == 0


def test_replay_exact_duplicate_book_is_idempotent():
    r = replay.L2Replay()
    book = _book(ts='1700000100000')
    assert r.process(book) is True
    before = r.snapshot('tok')
    duplicate = json.loads(json.dumps(book))
    duplicate['received_ts'] = 1001.0
    assert r.process(duplicate) is True
    after = r.snapshot('tok')
    assert after['bids'] == before['bids']
    assert after['asks'] == before['asks']
    assert after['book_hash'] == before['book_hash']
    assert after['last_received_ts'] == 1001.0


def test_replay_and_live_cache_agree_on_stale_snapshot_overlap():
    import clob_book_cache as cache_mod

    cache = cache_mod.BookCache()
    cache.register_tokens(['tok'], shard=0, generation=1)
    r = replay.L2Replay()
    rows = [
        _book(ts='1700000100000', bid='0.40', ask='0.45'),
        _delta(ts='1699999900000', size='999', received_ts=1001.0),
        _book(ts='1700000100000', bid='0.40', ask='0.45'),
    ]
    for row in rows:
        r.process(row)
        event = row['event']
        if event['event_type'] == 'book':
            cache.apply_book(event, shard=0, generation=1,
                             received_ts=row['received_ts'])
        else:
            cache.apply_price_change(event, shard=0, generation=1,
                                     received_ts=row['received_ts'])
    rs = r.snapshot('tok')
    cs = cache.snapshot('tok')
    assert rs['ready'] is True and cs['ready'] is True
    assert rs['bids'] == cs['bids']
    assert rs['asks'] == cs['asks']
    assert rs['book_hash'] == cs['book_hash']
    assert r.summary()['large_server_time_regressions'] ==         cache.stats()['large_server_time_regressions']
    assert r.summary()['rejected_large_server_updates'] ==         cache.stats()['rejected_large_server_updates']
    assert r.summary()['repair_required_tokens'] == 0
    assert cache.stats()['repair_required_tokens'] == 0


def test_replay_verifies_v3_pair_shard_membership(tmp_path):
    manifest_path, digest, manifest = _pair_manifest(tmp_path)
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    assert r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 'pairs', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    }) is True
    result = r.summary()['manifest']['last_session']
    assert result['manifest_verified'] is True
    assert result['snapshot_verified'] is True


def test_replay_rejects_v3_shard_membership_digest_mismatch(tmp_path):
    manifest_path, digest, manifest = _pair_manifest(tmp_path)
    membership_path = tmp_path / manifest['shard_membership']['path']
    membership_path.write_bytes(b'{"tampered":true}\n')
    r = replay.L2Replay()
    r.manifest_root = tmp_path
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 'pairs', 'received_ts': 900.0,
        'registered_tokens': manifest['token_count'],
        'shard_count': manifest['shard_count'],
        'universe_fresh': True,
        'manifest_path': str(manifest_path.relative_to(tmp_path)),
        'manifest_sha256': digest,
    })
    block = r.summary()['manifest']
    assert block['coverage_complete'] is False
    assert any('shard membership' in error for error in block['errors'])


def test_replay_verifies_dynamic_membership_and_final_manifest(tmp_path):
    import clob_l2_recorder as l2

    def market(condition, yes, no):
        return {
            'conditionId': condition, 'yes': yes, 'no': no,
            'event': 'highest-temperature-in-x',
            'slug': 'highest-temperature-in-x-' + condition + 'c',
            'accepting': True,
            'feeSchedule': {'rate': 0.01, 'exponent': 1,
                            'takerOnly': True, 'rebateRate': 0.25},
        }

    initial_shards = [['a-no', 'a-yes']]
    start_path, start_digest, start_manifest = _pair_manifest(
        tmp_path, session='s1', shards=initial_shards)
    start_payload = start_path.read_bytes()
    stored = (tmp_path / 'session_manifests' / 'manifests' /
              f'{start_digest}.json')
    stored.parent.mkdir(parents=True, exist_ok=True)
    stored.write_bytes(start_payload)

    journal = l2.MembershipJournal(
        session_id='s1', started_ts=900.0,
        initial_markets=[market('ca', 'a-yes', 'a-no')],
        initial_shards=initial_shards)
    journal.add(
        reason='catalog_new', observed_ts=1100.0, source_ts=1099.0,
        source_sha256='a' * 64,
        markets=[market('cb', 'b-yes', 'b-no')],
        shards=[['b-no', 'b-yes']])
    journal_ref = l2.write_membership_journal(tmp_path, journal)
    final_manifest = l2.write_session_manifest(
        tmp_path, session_id='s1', tokens=journal.tokens(),
        shards=journal.shards(), max_assets_per_shard=10,
        universe_raw=json.dumps(journal.markets(), sort_keys=True).encode(),
        universe_metadata={'exists': True, 'mtime_epoch': 1200.0},
        created_at=1200.0, membership_journal=journal_ref)

    r = replay.L2Replay(manifest_root=tmp_path)
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 1000.0,
        'registered_tokens': start_manifest['token_count'],
        'shard_count': start_manifest['shard_count'],
        'universe_age_seconds': 0.0, 'universe_fresh': True,
        'manifest_path': str(start_path.relative_to(tmp_path)),
        'manifest_sha256': start_digest,
    })
    for token in ('a-no', 'a-yes'):
        row = _book(token=token, hash_value=token[0] * 40)
        row['session_id'] = 's1'
        assert r.process(row) is True
    epoch = journal.serialize()
    epoch_row = json.loads(epoch)['epochs'][1]
    assert r.process({
        'schema': 'poly_weather.clob_l2_membership_event_v1',
        'session_id': 's1', 'received_ts': 1101.0,
        'membership': epoch_row,
    }) is True
    for token in ('b-no', 'b-yes'):
        row = _book(token=token, hash_value=token[0] * 40)
        row.update({'session_id': 's1', 'shard': 1, 'generation': 1})
        assert r.process(row) is True
    r.process({
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1201.0,
        'registered_tokens': final_manifest['token_count'],
        'ready_tokens': final_manifest['token_count'],
        'shard_count': final_manifest['shard_count'],
        'missing_token_count': 0, 'missing_tokens_sample': [],
        'session_complete': True, 'session_clean': True,
        'fee_schedule_status': 'complete', 'missing_fee_schedule_tokens': 0,
        'universe_age_seconds': 0.0, 'universe_fresh': True,
        'manifest_path': str(start_path.relative_to(tmp_path)),
        'manifest_sha256': start_digest,
        'final_manifest_path': final_manifest['path'],
        'final_manifest_sha256': final_manifest['sha256'],
        'membership_journal': journal_ref,
        'membership_epochs': 2,
        'final_token_count': final_manifest['token_count'],
        'final_shard_count': final_manifest['shard_count'],
        'health': {
            'errors': [], 'gaps': 0, 'reconnects': 0,
            'parse_errors': 0, 'cache_rejections': 0,
            'persistence_errors': 0, 'stale_cache_skips': 0,
        },
        'cache_stats': {
            'buffer_drops': 0, 'server_time_regressions': 0,
            'large_server_time_regressions': 0, 'stale_changes': 0,
        },
    })

    result = r.summary()['manifest']['last_session']
    assert result['manifest_verified'] is True
    assert result['final_manifest_verified'] is True
    assert result['membership_journal_verified'] is True
    assert result['membership_epochs'] == 2
    assert result['registered_tokens'] == 4
    assert result['seen_tokens'] == 4
    assert result['ready_tokens'] == 4
    assert result['session_complete'] is True
    assert result['session_clean'] is True


def _dynamic_membership_case(tmp_path, *, final_tokens=None):
    import clob_l2_recorder as l2

    def market(condition, yes, no):
        return {
            'conditionId': condition, 'yes': yes, 'no': no,
            'event': 'highest-temperature-in-x',
            'slug': 'highest-temperature-in-x-' + condition + 'c',
            'accepting': True,
            'feeSchedule': {'rate': 0.01, 'exponent': 1,
                            'takerOnly': True, 'rebateRate': 0.25},
        }

    initial_shards = [['a-no', 'a-yes']]
    start_path, start_digest, start_manifest = _pair_manifest(
        tmp_path, session='s1', shards=initial_shards)
    stored = (tmp_path / 'session_manifests' / 'manifests' /
              f'{start_digest}.json')
    stored.parent.mkdir(parents=True, exist_ok=True)
    stored.write_bytes(start_path.read_bytes())
    journal = l2.MembershipJournal(
        session_id='s1', started_ts=900.0,
        initial_markets=[market('ca', 'a-yes', 'a-no')],
        initial_shards=initial_shards)
    journal.add(
        reason='catalog_new', observed_ts=1100.0, source_ts=1099.0,
        source_sha256='a' * 64,
        markets=[market('cb', 'b-yes', 'b-no')],
        shards=[['b-no', 'b-yes']])
    journal_ref = l2.write_membership_journal(tmp_path, journal)
    final_tokens = final_tokens or journal.tokens()
    final_shards = [
        [token for token in shard if token in set(final_tokens)]
        for shard in journal.shards()]
    final_shards = [shard for shard in final_shards if shard]
    final_manifest = l2.write_session_manifest(
        tmp_path, session_id='s1', tokens=final_tokens,
        shards=final_shards, max_assets_per_shard=10,
        universe_raw=json.dumps(journal.markets(), sort_keys=True).encode(),
        universe_metadata={'exists': True, 'mtime_epoch': 1200.0},
        created_at=1200.0, membership_journal=journal_ref)
    start_row = {
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'start', 'session_id': 's1', 'received_ts': 1000.0,
        'registered_tokens': start_manifest['token_count'],
        'shard_count': start_manifest['shard_count'],
        'universe_age_seconds': 0.0, 'universe_fresh': True,
        'manifest_path': str(start_path.relative_to(tmp_path)),
        'manifest_sha256': start_digest,
    }
    epoch_row = json.loads(journal.serialize())['epochs'][1]
    stop_row = {
        'schema': 'poly_weather.clob_l2_session_boundary_v1',
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 1201.0,
        'registered_tokens': final_manifest['token_count'],
        'ready_tokens': final_manifest['token_count'],
        'shard_count': final_manifest['shard_count'],
        'missing_token_count': 0, 'missing_tokens_sample': [],
        'session_complete': True, 'session_clean': True,
        'fee_schedule_status': 'complete', 'missing_fee_schedule_tokens': 0,
        'universe_age_seconds': 0.0, 'universe_fresh': True,
        'manifest_path': str(start_path.relative_to(tmp_path)),
        'manifest_sha256': start_digest,
        'final_manifest_path': final_manifest['path'],
        'final_manifest_sha256': final_manifest['sha256'],
        'membership_journal': journal_ref,
        'membership_epochs': 2,
        'final_token_count': final_manifest['token_count'],
        'final_shard_count': final_manifest['shard_count'],
        'health': {
            'errors': [], 'gaps': 0, 'reconnects': 0,
            'parse_errors': 0, 'cache_rejections': 0,
            'persistence_errors': 0, 'stale_cache_skips': 0,
        },
        'cache_stats': {
            'buffer_drops': 0, 'server_time_regressions': 0,
            'large_server_time_regressions': 0, 'stale_changes': 0,
        },
    }
    return journal, epoch_row, start_row, stop_row


def _prime_dynamic_books(r):
    for token in ('a-no', 'a-yes'):
        row = _book(token=token, hash_value=token[0] * 40)
        row['session_id'] = 's1'
        assert r.process(row) is True


def test_replay_fails_closed_when_dynamic_membership_journal_is_missing(tmp_path):
    _journal, epoch_row, start_row, stop_row = _dynamic_membership_case(tmp_path)
    r = replay.L2Replay(manifest_root=tmp_path)
    r.process(start_row)
    _prime_dynamic_books(r)
    assert r.process({
        'schema': 'poly_weather.clob_l2_membership_event_v1',
        'session_id': 's1', 'received_ts': 1101.0,
        'membership': epoch_row,
    }) is True
    for token in ('b-no', 'b-yes'):
        row = _book(token=token, hash_value=token[0] * 40)
        row.update({'session_id': 's1', 'shard': 1, 'generation': 1})
        assert r.process(row) is True
    stop_row['membership_journal'] = None
    r.process(stop_row)

    result = r.summary()['manifest']['last_session']
    assert result['membership_journal_verified'] is False
    assert result['session_complete'] is False


def test_replay_fails_closed_when_final_token_union_disagrees_with_journal(tmp_path):
    _journal, epoch_row, start_row, stop_row = _dynamic_membership_case(
        tmp_path, final_tokens=['a-no', 'a-yes', 'b-no'])
    r = replay.L2Replay(manifest_root=tmp_path)
    r.process(start_row)
    _prime_dynamic_books(r)
    assert r.process({
        'schema': 'poly_weather.clob_l2_membership_event_v1',
        'session_id': 's1', 'received_ts': 1101.0,
        'membership': epoch_row,
    }) is True
    for token in ('b-no', 'b-yes'):
        row = _book(token=token, hash_value=token[0] * 40)
        row.update({'session_id': 's1', 'shard': 1, 'generation': 1})
        assert r.process(row) is True
    r.process(stop_row)

    result = r.summary()['manifest']['last_session']
    assert result['final_manifest_verified'] is False
    assert result['session_complete'] is False


def test_replay_rejects_membership_epoch_after_late_shard_event(tmp_path):
    _journal, epoch_row, start_row, _stop_row = _dynamic_membership_case(tmp_path)
    r = replay.L2Replay(manifest_root=tmp_path)
    r.process(start_row)
    _prime_dynamic_books(r)
    early = _book(token='b-no', hash_value='b' * 40)
    early.update({'session_id': 's1', 'shard': 1, 'generation': 1})
    assert r.process(early) is False
    assert r.process({
        'schema': 'poly_weather.clob_l2_membership_event_v1',
        'session_id': 's1', 'received_ts': 1101.0,
        'membership': epoch_row,
    }) is False
    assert r.summary()['manifest']['coverage_complete'] is False


def test_replay_and_live_cache_agree_on_refresh_book_without_tick_metadata():
    """Both engines must treat a metadata-free refresh as tick-stable.

    The observed failure was a live-cache-only divergence: replay inherited
    the current tick grid while the live cache reset it to 0.01, so an 8 ms
    refresh/delta race failed reconciliation only in the recorder.
    """
    import clob_book_cache as cache_mod

    cache = cache_mod.BookCache()
    cache.register_tokens(['tok'], shard=0, generation=1)
    r = replay.L2Replay()

    initial = _book(ts='1700000100000')
    initial['event']['tick_size'] = '0.001'
    initial['event']['bids'] = [
        {'price': '0.024', 'size': '10.72'},
        {'price': '0.40', 'size': '10'},
    ]
    stale_refresh = _book(
        ts='1700000100002', bid='0.024', bid_size='10.72', hash_value='c' * 40)
    stale_refresh['event'].pop('tick_size')
    stale_refresh['event']['bids'] = [
        {'price': '0.024', 'size': '10.72'},
        {'price': '0.40', 'size': '10'},
    ]
    stale_refresh['received_ts'] = 1002.0
    delta = _delta(ts='1700000100008', price='0.024', size='0',
                   side='BUY', received_ts=1001.0)

    for row in (initial, delta, stale_refresh):
        r.process(row)
        event = row['event']
        if event['event_type'] == 'book':
            cache.apply_book_with_reason(
                event, shard=row['shard'], generation=row['generation'],
                received_ts=row['received_ts'])
        else:
            cache.apply_price_change(
                event, shard=row['shard'], generation=row['generation'],
                received_ts=row['received_ts'])

    rs = r.summary()
    cs = cache.stats()
    assert rs['server_time_regressions'] == cs['server_time_regressions'] == 0
    assert rs['reconciled_stale_snapshots'] == cs['reconciled_stale_snapshots'] == 1
    assert rs['out_of_order_books'] == cs['stale_changes'] == 0
    assert r.snapshot('tok')['tick_size'] == cache.snapshot('tok')['tick_size'] == '0.001'
    assert r.snapshot('tok')['bids'] == cache.snapshot('tok')['bids']


def test_replay_newer_identical_book_advances_timestamp_only():
    r = replay.L2Replay()
    first = _book(ts='1700000100000')
    second = _book(ts='1700000200000', hash_value='b' * 40)
    r.process(first)
    before = r.snapshot('tok')
    r.process(second)
    after = r.snapshot('tok')
    assert after['book_timestamp_ms'] == 1_700_000_200_000
    assert after['last_applied_server_ts_ms'] == 1_700_000_200_000
    assert after['bids'] == before['bids']
    assert after['asks'] == before['asks']
