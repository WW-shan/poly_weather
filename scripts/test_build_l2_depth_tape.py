from __future__ import annotations

import json

import build_l2_depth_tape as tape


def _universe(path):
    path.write_text(json.dumps([{
        'conditionId': 'c', 'yes': 'Y', 'no': 'N', 'tick': 0.01,
        'slug': 's',
    }]) + '\n')


def _book(token='Y', ts='99000', bid='0.40', ask='0.45',
          bid2='0.39', ask2='0.50'):
    return {
        'received_ts': 100.0, 'session_id': 's1', 'shard': 0,
        'generation': 1,
        'event': {
            'event_type': 'book', 'asset_id': token, 'market': 'c',
            'timestamp': ts, 'hash': 'a' * 40,
            'tick_size': '0.01',
            'bids': [{'price': bid, 'size': '10'},
                     {'price': bid2, 'size': '20'}],
            'asks': [{'price': ask, 'size': '7'},
                     {'price': ask2, 'size': '30'}],
        },
    }


def test_depth_tape_attaches_full_levels_to_matching_rest_row(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
        'yes_bid_sz': 10, 'yes_ask_sz': 7,
        'no_bid_sz': 10, 'no_ask_sz': 7,
    }) + '\n')
    l2 = tmp_path / 'events_20260101.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps(_book('Y')) + '\n' + json.dumps(_book(
        'N', bid='0.55', ask='0.60', bid2='0.50', ask2='0.65')) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)
    row = json.loads(out.read_text())
    assert row['depth_available'] is True
    assert row['yes_ask_levels'][0] == {'price': '0.45', 'size': '7'}
    assert row['no_ask_levels'][1] == {'price': '0.65', 'size': '30'}
    assert summary['rows'] == 1
    assert summary['depth_available'] == 1


def test_depth_tape_rebuilds_replay_summary_only_once(tmp_path, monkeypatch):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    l2 = tmp_path / 'events_20260101.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps(_book('Y')) + '\n' + json.dumps(_book(
        'N', bid='0.55', ask='0.60', bid2='0.50', ask2='0.65')) + '\n')
    calls = 0
    original = tape.L2Replay.summary

    def counted_summary(self):
        nonlocal calls
        calls += 1
        return original(self)

    monkeypatch.setattr(tape.L2Replay, 'summary', counted_summary)
    tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=tmp_path / 'books_depth.jsonl')

    assert calls == 1


def test_depth_tape_rejects_full_l2_without_server_book_hash(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
        'yes_bid_levels': [{'price': 0.40, 'size': 10},
                           {'price': 0.39, 'size': 20}],
        'yes_ask_levels': [{'price': 0.45, 'size': 7},
                           {'price': 0.50, 'size': 30}],
        'no_bid_levels': [{'price': 0.55, 'size': 10},
                          {'price': 0.50, 'size': 20}],
        'no_ask_levels': [{'price': 0.60, 'size': 7},
                          {'price': 0.65, 'size': 30}],
    }) + '\n')
    yes = _book('Y')
    no = _book('N', bid='0.55', ask='0.60', bid2='0.50', ask2='0.65')
    yes['event'].pop('hash')
    no['event'].pop('hash')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps(yes) + '\n' + json.dumps(no) + '\n')
    out = tmp_path / 'books_depth.jsonl'

    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)

    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert summary['depth_available'] == 0


def test_depth_tape_rejects_full_l2_without_receive_time(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    yes = _book('Y')
    no = _book('N', bid='0.55', ask='0.60', bid2='0.50', ask2='0.65')
    yes.pop('received_ts')
    no.pop('received_ts')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps(yes) + '\n' + json.dumps(no) + '\n')
    out = tmp_path / 'books_depth.jsonl'

    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)

    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert 'last_received_ts' in row['depth_missing_reason']
    assert summary['l2_unordered_events'] == 2
    assert summary['l2_unordered_tokens'] == 2
    assert summary['depth_available'] == 0


def test_depth_tape_counts_out_of_scope_empty_rows_separately(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'outside', 'ts': 100, 'empty': True,
        'empty_evidence': 'rest_returned_book_without_touch',
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)
    row = json.loads(out.read_text())
    assert row['depth_missing_reason'] == 'empty row'
    assert summary['empty_rows'] == 1
    assert summary['out_of_scope_empty_rows'] == 1
    assert summary['depth_missing'] == 0


def test_depth_tape_counts_out_of_scope_nonempty_rows_separately(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'outside', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('')
    out = tmp_path / 'books_depth.jsonl'

    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)

    assert summary['out_of_scope_nonempty_rows'] == 1
    assert summary['in_scope_nonempty_rows'] == 0
    assert summary['in_scope_depth_available'] == 0
    assert summary['in_scope_depth_missing'] == 0
    assert summary['in_scope_depth_coverage'] is None


def test_depth_tape_marks_missing_l2_without_fabricating_depth(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert summary['depth_available'] == 0


def test_depth_tape_preserves_causal_receive_and_applied_times(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'observed_ts_ms': 100000,
        'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
        'yes_bid_sz': 10, 'yes_ask_sz': 7,
        'no_bid_sz': 10, 'no_ask_sz': 7,
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps(_book('Y')) + '\n' + json.dumps(_book(
        'N', bid='0.55', ask='0.60', bid2='0.50', ask2='0.65')) + '\n')
    out = tmp_path / 'books_depth.jsonl'

    tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)

    row = json.loads(out.read_text())
    assert row['depth_last_received_ts'] == 100.0
    assert row['depth_last_applied_server_ts_ms'] == 99000
    assert row['yes_depth_last_received_ts'] == 100.0
    assert row['no_depth_last_received_ts'] == 100.0


def test_depth_tape_preserves_synthetic_rest_book_provenance(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
        'yes_bid_sz': 10, 'yes_ask_sz': 7,
        'no_bid_sz': 10, 'no_ask_sz': 7,
    }) + '\n')
    yes = _book('Y')
    no = _book('N', bid='0.55', ask='0.60', bid2='0.50', ask2='0.65')
    for row in (yes, no):
        row['event']['synthetic'] = True
        row['event']['proof'] = 'rest_initial_book'
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps(yes) + '\n' + json.dumps(no) + '\n')
    out = tmp_path / 'books_depth.jsonl'

    tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)

    row = json.loads(out.read_text())
    assert row['depth_synthetic'] is True
    assert row['depth_proofs'] == ['rest_initial_book', 'rest_initial_book']


def test_depth_tape_refuses_l2_levels_that_disagree_with_rest_touch(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps(_book('Y')) + '\n' + json.dumps(_book(
        'N', bid='0.55', ask='0.60', bid2='0.50', ask2='0.65')) + '\n')
    l2.write_text(l2.read_text().replace('"0.45"', '"0.46"'))
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert 'top' in row['depth_missing_reason']
    assert summary['depth_available'] == 0


def test_depth_tape_marks_every_l2_level_disagreement(tmp_path):
    """All levels must be complete, not just the touch, before a taker replay."""
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
        'yes_bid_levels': [{'price': 0.40, 'size': 10},
                           {'price': 0.39, 'size': 20}],
        'yes_ask_levels': [{'price': 0.45, 'size': 7},
                           {'price': 0.50, 'size': 30}],
        'no_bid_levels': [{'price': 0.55, 'size': 10},
                          {'price': 0.50, 'size': 20}],
        'no_ask_levels': [{'price': 0.60, 'size': 7},
                          {'price': 0.65, 'size': 30}],
    }) + '\n')
    yes = _book('Y')
    no = _book('N', bid='0.55', ask='0.60', bid2='0.50', ask2='0.65')
    # L2 says the second ask is 0.80, not 0.65: the depth list is complete but
    # contradictory.  A touch-only check would silently accept it.
    no['event']['asks'][1]['price'] = '0.80'
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps(yes) + '\n' + json.dumps(no) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert 'no_ask_levels' in row['depth_missing_reason']
    assert summary['depth_available'] == 0


def test_depth_tape_can_filter_one_l2_session(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(
        json.dumps({'boundary': 'start', 'session_id': 's1',
                    'received_ts': 90.0}) + '\n' +
        json.dumps(_book('Y')) + '\n' +
        json.dumps({**_book('N', bid='0.55', ask='0.60',
                            bid2='0.50', ask2='0.65'),
                    'session_id': 's2', 'received_ts': 95.0}) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, session='s1')
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert summary['session'] == 's1'


def test_depth_tape_filters_l2_receive_window(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    early = _book('Y'); early['received_ts'] = 80.0
    late = _book('N', bid='0.55', ask='0.60', bid2='0.50', ask2='0.65')
    late['received_ts'] = 95.0
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0},
        early, late,
    ]) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, min_received_ts=90.0)
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert summary['min_received_ts'] == 90.0


def test_depth_tape_keeps_session_boundaries_outside_receive_window(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 's1', 'received_ts': 10.0},
        _book('Y'),
        {'boundary': 'stop', 'session_id': 's1', 'received_ts': 200.0},
    ]) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, min_received_ts=90.0,
        max_received_ts=110.0)
    assert summary['replay']['boundaries'] == {'start': 1, 'stop': 1}


def test_session_selector_bounds_rest_rows_to_session_window(tmp_path):
    """--session must not sweep every old REST row into a short L2 session."""
    import hashlib

    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text('\n'.join(json.dumps({
        'cond': 'c', 'ts': ts, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) for ts in (50, 100, 150)) + '\n')
    session_dir = tmp_path / 'session_manifests'
    (session_dir / 'token_sets').mkdir(parents=True)
    (session_dir / 'universe_snapshots').mkdir()
    token_payload = (json.dumps({
        'schema': 'poly_weather.clob_l2_token_universe_v1',
        'tokens': ['N', 'Y'],
    }, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()
    token_sha = hashlib.sha256(token_payload).hexdigest()
    (session_dir / 'token_sets' / f'{token_sha}.json').write_bytes(token_payload)
    snapshot = b'[]'
    snapshot_sha = hashlib.sha256(snapshot).hexdigest()
    (session_dir / 'universe_snapshots' / f'{snapshot_sha}.json').write_bytes(snapshot)
    manifest = {
        'schema': 'poly_weather.clob_l2_session_manifest_v2',
        'session_id': 's1', 'created_at_epoch': 90.0,
        'token_count': 2, 'shard_count': 1, 'shard_ranges': [[0, 2]],
        'max_assets_per_shard': 100,
        'token_universe': {
            'path': f'session_manifests/token_sets/{token_sha}.json',
            'sha256': token_sha, 'size': len(token_payload), 'token_count': 2,
        },
        'universe_snapshot': {
            'path': f'session_manifests/universe_snapshots/{snapshot_sha}.json',
            'sha256': snapshot_sha, 'size': len(snapshot),
        },
        'universe_fresh': True, 'universe_max_age_seconds': 3600,
    }
    manifest_payload = (json.dumps(
        manifest, sort_keys=True, separators=(',', ':'), allow_nan=False
    ) + '\n').encode()
    (session_dir / 's1.json').write_bytes(manifest_payload)
    manifest_sha = hashlib.sha256(manifest_payload).hexdigest()
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
         'manifest_path': 'session_manifests/s1.json',
         'manifest_sha256': manifest_sha,
         'registered_tokens': 2, 'shard_count': 1},
        _book('Y'),
        _book('N', bid='0.55', ask='0.60'),
        {'boundary': 'stop', 'session_id': 's1', 'received_ts': 110.0},
    ]) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, session='s1')
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [row['ts'] for row in rows] == [100]
    assert summary['books_min_ts'] == 90.0
    assert summary['books_max_ts'] == 110.0


def test_session_window_cannot_be_widened_by_explicit_book_bounds(tmp_path):
    """A caller cannot bypass the session envelope with a wider REST bound."""
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text('\n'.join(json.dumps({
        'cond': 'c', 'ts': ts, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) for ts in (50, 100, 150)) + '\n')
    session_dir = tmp_path / 'session_manifests'
    (session_dir / 'token_sets').mkdir(parents=True)
    (session_dir / 'universe_snapshots').mkdir()
    token_payload = b'[]'
    token_sha = __import__('hashlib').sha256(token_payload).hexdigest()
    (session_dir / 'token_sets' / f'{token_sha}.json').write_bytes(token_payload)
    snapshot = b'[]'; snapshot_sha = __import__('hashlib').sha256(snapshot).hexdigest()
    (session_dir / 'universe_snapshots' / f'{snapshot_sha}.json').write_bytes(snapshot)
    manifest = {'schema':'poly_weather.clob_l2_session_manifest_v2','session_id':'s1',
        'created_at_epoch':90.0,'token_count':2,'shard_count':1,'shard_ranges':[[0,2]],
        'max_assets_per_shard':100,
        'token_universe':{'path':f'session_manifests/token_sets/{token_sha}.json','sha256':token_sha,'size':len(token_payload),'token_count':2},
        'universe_snapshot':{'path':f'session_manifests/universe_snapshots/{snapshot_sha}.json','sha256':snapshot_sha,'size':len(snapshot)},
        'universe_fresh':True,'universe_max_age_seconds':3600}
    mpayload=(json.dumps(manifest,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
    (session_dir/'s1.json').write_bytes(mpayload); msha=__import__('hashlib').sha256(mpayload).hexdigest()
    l2=tmp_path/'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary':'start','session_id':'s1','received_ts':90.0,'manifest_path':'session_manifests/s1.json','manifest_sha256':msha,'registered_tokens':2,'shard_count':1},
        _book('Y'),_book('N',bid='0.55',ask='0.60'),
        {'boundary':'stop','session_id':'s1','received_ts':110.0},
    ])+'\n')
    out=tmp_path/'books_depth.jsonl'
    summary=tape.build_depth_tape(books=books,empty_books=None,universe=universe,l2_events=[l2],
        out=out,session='s1',books_min_ts=0,books_max_ts=999)
    rows=[json.loads(line) for line in out.read_text().splitlines()]
    assert [row['ts'] for row in rows] == [100]
    assert summary['books_min_ts'] == 90.0
    assert summary['books_max_ts'] == 110.0


def test_depth_tape_can_bound_rest_touch_window(tmp_path, monkeypatch):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text('\n'.join(json.dumps({
        'cond': 'c', 'ts': ts, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) for ts in (50, 100, 150)) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps(_book('Y')) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, books_min_ts=90, books_max_ts=110)
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [row['ts'] for row in rows] == [100]
    assert summary['books_min_ts'] == 90
    assert summary['books_max_ts'] == 110


def test_depth_tape_replay_uses_l2_manifest_root(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0},
        _book('Y'), _book('N', bid='0.55', ask='0.60'),
        {'boundary': 'stop', 'session_id': 's1', 'received_ts': 110.0},
    ]) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)
    assert summary['replay']['manifest']['manifest_root'] == str(tmp_path.resolve())


def test_depth_tape_book_window_does_not_truncate_l2_replay(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    # Full books arrive before the selected touch window.  The build must
    # retain them while bounding only the output rows.
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 's1', 'received_ts': 10.0},
        {**_book('Y'), 'event': {**_book('Y')['event'],
         'bids': [{'price': '0.40', 'size': '10'}],
         'asks': [{'price': '0.45', 'size': '7'}]}},
        {**_book('N', bid='0.55', ask='0.60'), 'event': {
            **_book('N', bid='0.55', ask='0.60')['event'],
            'bids': [{'price': '0.55', 'size': '10'}],
            'asks': [{'price': '0.60', 'size': '7'}]}},
        {'boundary': 'stop', 'session_id': 's1', 'received_ts': 110.0},
    ]) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, books_min_ts=90, books_max_ts=110)
    row = json.loads(out.read_text())
    assert row['depth_available'] is True
    assert summary['depth_available'] == 1


def test_empty_book_row_still_advances_l2_replay_before_next_touch(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text('\n'.join(json.dumps(x) for x in [
        {'cond': 'c', 'ts': 95, 'empty': True},
        {'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
         'yes_bid': 0.40, 'yes_ask': 0.45,
         'no_bid': 0.55, 'no_ask': 0.60},
    ]) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0},
        {**_book('N', bid='0.55', ask='0.60', bid2='0.50',
                          ask2='0.65'), 'received_ts': 96.0},
        _book('Y'),
        {'boundary': 'stop', 'session_id': 's1', 'received_ts': 110.0},
    ]) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert rows[1]['depth_available'] is True
    assert summary['depth_available'] == 1


def test_depth_tape_fails_closed_after_large_server_regression(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100.5, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    yes = _book('Y', ts='1700000100000')
    yes['received_ts'] = 100.0
    no = _book('N', ts='1700000100000', bid='0.55', ask='0.60',
               bid2='0.50', ask2='0.65')
    no['received_ts'] = 100.0
    stale = _book('Y', ts='1699999900000', bid='0.30', ask='0.35')
    stale['received_ts'] = 100.1
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps(yes) + '\n' + json.dumps(no) + '\n' +
        json.dumps(stale) + '\n' + json.dumps({
            'boundary': 'stop', 'session_id': 's1', 'received_ts': 100.5,
        }) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert row['depth_missing_reason']
    assert summary['replay']['ready_tokens'] == 0


def test_depth_tape_fails_closed_after_pending_delta_drop(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100.5, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    rows = [{'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0}]
    for i in range(5001):
        rows.append({
            'received_ts': 99.0 + i / 100000.0,
            'shard': 0, 'generation': 1, 'session_id': 's1',
            'event': {
                'event_type': 'price_change', 'market': 'c',
                'timestamp': str(1_700_000_000_000 + i),
                'price_changes': [{
                    'asset_id': 'Y', 'price': '0.45', 'size': str(i + 1),
                    'side': 'SELL',
                }],
            },
        })
    rows.append({
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 100.5,
    })
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert row['depth_missing_reason']
    assert summary['replay']['pending_deltas_dropped_changes'] > 0



def test_depth_tape_parses_all_events_after_last_touch(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    yes = _book('Y')
    no = _book('N', bid='0.55', ask='0.60', bid2='0.50', ask2='0.65')
    late = {
        'received_ts': 101.0, 'session_id': 's1', 'shard': 0,
        'generation': 1,
        'event': {
            'event_type': 'price_change', 'market': 'c',
            'timestamp': '99001',
            'price_changes': [{
                'asset_id': 'Y', 'price': '0.45', 'size': '0',
                'side': 'SELL',
            }],
        },
    }
    stop = {'boundary': 'stop', 'session_id': 's1', 'received_ts': 102.0}
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0},
        yes, no, late, stop,
    ]) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)

    assert summary['replay']['event_counts']['event:price_change'] == 1
    assert summary['replay']['boundaries'] == {'start': 1, 'stop': 1}


def test_depth_tape_session_prefilter_keeps_matching_rows(tmp_path):
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 'keep', 'received_ts': 1.0},
        {'boundary': 'start', 'session_id': 'drop', 'received_ts': 2.0},
        _book('Y'),
    ]).replace('"s1"', '"keep"') + '\n')
    rows = list(tape.iter_l2([l2], session='keep'))
    assert len(rows) == 2
    assert all(row['envelope'].get('session_id') == 'keep'
               for row in rows)


def test_server_time_mode_uses_server_clock_not_late_receive_time(tmp_path):
    """A late-logged WS book is usable when its exchange clock is not future.

    ``received_ts`` is 200s because the event was logged late.  The REST row's
    observation clock is 1700000101000ms and both WS books are stamped
    1700000100000ms, so they were already exchange state at the observation.
    Requiring the event's receive time to be <= the REST observation time would
    incorrectly reject the exact server state that the REST snapshot exposes.
    Server-time mode must compare the event clock with ``observed_ts_ms``.
    """
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 1700000101, 'observed_ts_ms': 1700000101000,
        'slug': 's', 'tick': 0.01, 'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
        'yes_bid_sz': 10, 'yes_ask_sz': 7,
        'no_bid_sz': 10, 'no_ask_sz': 7,
    }) + '\n')
    yes = _book('Y', ts='1700000100000')
    no = _book('N', ts='1700000100000', bid='0.55', ask='0.60',
               bid2='0.50', ask2='0.65')
    yes['received_ts'] = 200.0
    no['received_ts'] = 200.0
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0},
        yes, no,
    ]) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, match_server_time=True)
    row = json.loads(out.read_text())
    assert row['depth_available'] is True, row
    assert row['depth_last_applied_server_ts_ms'] == 1700000100000
    assert row['depth_last_received_ts'] == 200.0
    assert summary['match_server_time'] is True


def test_server_time_mode_ignores_future_server_event(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 1700000100, 'observed_ts_ms': 1700000100000, 'slug': 's',
        'tick': 0.01, 'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    yes = _book('Y', ts='1700000102000')
    no = _book('N', ts='1700000102000', bid='0.55', ask='0.60',
               bid2='0.50', ask2='0.65')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0},
        yes, no,
    ]) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, match_server_time=True)
    row = json.loads(out.read_text())
    assert row['depth_available'] is False, row


def test_server_time_mode_still_applies_snapshot_without_server_clock(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 1700000100, 'observed_ts_ms': 1700000100000, 'slug': 's',
        'tick': 0.01, 'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('\n'.join(json.dumps(x) for x in [
        {'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0},
        _book('Y', ts='1700000099000'),
        _book('N', ts='1700000099000', bid='0.55', ask='0.60',
              bid2='0.50', ask2='0.65'),
    ]) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, match_server_time=True)
    row = json.loads(out.read_text())
    assert row['depth_available'] is True, row



def _rest_depth_row(*, observed_ms=100_000):
    return {
        'cond': 'c', 'ts': 100, 'observed_ts_ms': observed_ms,
        'request_ts_ms': 99_000, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
        'yes_bid_sz': 10, 'yes_ask_sz': 7,
        'no_bid_sz': 11, 'no_ask_sz': 8,
        'yes_book_ts_ms': 99_500, 'no_book_ts_ms': 99_600,
        'yes_book_hash': 'a' * 40, 'no_book_hash': 'b' * 40,
        'book_depth_source': 'rest_same_response',
        'yes_bid_levels': [{'price': '0.40', 'size': '10'},
                           {'price': '0.39', 'size': '20'}],
        'yes_ask_levels': [{'price': '0.45', 'size': '7'},
                           {'price': '0.50', 'size': '30'}],
        'no_bid_levels': [{'price': '0.55', 'size': '11'},
                          {'price': '0.50', 'size': '21'}],
        'no_ask_levels': [{'price': '0.60', 'size': '8'},
                          {'price': '0.65', 'size': '31'}],
    }


def _session_manifest(root, *, session='s1', tokens=('Y', 'N'),
                      created=99.0):
    import hashlib
    root.mkdir(parents=True, exist_ok=True)
    tokens = sorted(tokens)
    token_payload = (json.dumps({
        'schema': 'poly_weather.clob_l2_token_universe_v1',
        'tokens': list(tokens),
    }, sort_keys=True, separators=(',', ':')) + '\n').encode()
    token_sha = hashlib.sha256(token_payload).hexdigest()
    token_path = root / 'token_sets' / f'{token_sha}.json'
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_bytes(token_payload)
    snapshot = (json.dumps([{'yes': token} for token in tokens]) + '\n').encode()
    snapshot_path = root / f'{session}.universe.json'
    snapshot_path.write_bytes(snapshot)
    manifest = {
        'schema': 'poly_weather.clob_l2_session_manifest_v2',
        'session_id': session,
        'created_at_epoch': created,
        'token_count': len(tokens),
        'token_universe': {
            'path': ('session_manifests/' + token_path.relative_to(root).as_posix()),
            'sha256': token_sha,
            'size': len(token_payload),
            'token_count': len(tokens),
        },
        'shard_count': 1,
        'shard_ranges': [[0, len(tokens)]],
        'max_assets_per_shard': len(tokens),
        'universe_snapshot': {
            'path': ('session_manifests/' + snapshot_path.relative_to(root).as_posix()),
            'sha256': hashlib.sha256(snapshot).hexdigest(),
            'size': len(snapshot),
        },
        'universe': {'exists': True, 'mtime_epoch': created},
        'universe_age_seconds': 0.0,
        'universe_max_age_seconds': 3600.0,
        'universe_fresh': True,
    }
    path = root / f'{session}.json'
    payload = (json.dumps(manifest, sort_keys=True, separators=(',', ':')) + '\n').encode()
    path.write_bytes(payload)
    return path, __import__('hashlib').sha256(payload).hexdigest()


def test_rest_same_response_depth_is_available_without_ws(tmp_path):
    """A complete same-response REST book is decision-time data by itself."""
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'observed_ts_ms': 100_000,
        'request_ts_ms': 99_000, 'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
        'yes_bid_sz': 10, 'yes_ask_sz': 7,
        'no_bid_sz': 11, 'no_ask_sz': 8,
        'yes_book_ts_ms': 99_500, 'no_book_ts_ms': 99_600,
        'yes_book_hash': 'a' * 40, 'no_book_hash': 'b' * 40,
        'book_depth_source': 'rest_same_response',
        'yes_bid_levels': [{'price': '0.40', 'size': '10'},
                           {'price': '0.39', 'size': '20'}],
        'yes_ask_levels': [{'price': '0.45', 'size': '7'},
                           {'price': '0.50', 'size': '30'}],
        'no_bid_levels': [{'price': '0.55', 'size': '11'},
                          {'price': '0.50', 'size': '21'}],
        'no_ask_levels': [{'price': '0.60', 'size': '8'},
                          {'price': '0.65', 'size': '31'}],
    }) + '\n')
    _, manifest_sha = _session_manifest(tmp_path / 'session_manifests')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
        'manifest_path': 'session_manifests/s1.json',
        'manifest_sha256': manifest_sha,
        'registered_tokens': 2, 'shard_count': 1,
    }) + '\n' + json.dumps({
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 101.0,
        'session_complete': True, 'session_clean': True,
    }) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, session='s1')
    row = json.loads(out.read_text())
    assert row['depth_available'] is True, row
    assert row['depth_source'] == 'rest_same_response'
    assert row['depth_session_ids'] == ['s1', 's1']
    assert row['depth_session_manifest_sha256'] == manifest_sha
    assert row['yes_depth_synthetic'] is False
    assert row['no_depth_synthetic'] is False
    assert row['depth_causal_complete'] is True
    assert row['yes_ask_levels'][1] == {'price': '0.50', 'size': '30'}
    assert row['no_bid_levels'][1] == {'price': '0.50', 'size': '21'}
    assert row['depth_decision_ts_ms'] == 100_000
    assert summary['depth_available'] == 1


def test_depth_summary_reports_nonclean_boundary_as_rejected(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps(_rest_depth_row()) + '\n')
    _, manifest_sha = _session_manifest(tmp_path / 'session_manifests')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
        'manifest_path': 'session_manifests/s1.json',
        'manifest_sha256': manifest_sha,
        'registered_tokens': 2, 'shard_count': 1,
    }) + '\n' + json.dumps({
        # No token data was replayed in this fixture, so a stop claiming all
        # tokens are ready must fail closed.  This proves a caller cannot make
        # a nonclean boundary look clean by adding a flag alone.
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 101.0,
        'session_complete': True, 'session_clean': False,
        'registered_tokens': 2, 'ready_tokens': 2,
        'missing_token_count': 0, 'missing_tokens_sample': [],
        'universe_fresh': True,
        'health': {'gaps': 0, 'reconnects': 0, 'errors': [],
                   'parse_errors': 0, 'cache_rejections': 0,
                   'persistence_errors': 0, 'stale_cache_skips': 0},
        'cache_stats': {'buffer_drops': 0, 'stale_changes': 0,
                        'server_time_regressions': 0},
    }) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, session='s1')
    last = summary['replay']['manifest']['last_session']
    assert last['session_complete'] is False
    assert last['session_clean'] is False
    assert last['boundary_disagreement'] is True


def test_rest_same_response_depth_rejects_unauthenticated_manifest_file(tmp_path):
    """A file on disk is not evidence unless the start boundary commits it."""
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps(_rest_depth_row()) + '\n')
    _session_manifest(tmp_path / 'session_manifests')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps({
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 101.0,
        'session_complete': True, 'session_clean': True,
    }) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, session='s1')
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert 'start boundary' in row['depth_missing_reason']
    assert summary['depth_available'] == 0


def test_rest_same_response_depth_rejects_missing_start_boundary(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps(_rest_depth_row()) + '\n')
    _session_manifest(tmp_path / 'session_manifests')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 101.0,
        'session_complete': True, 'session_clean': True,
    }) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, session='s1')
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert 'start boundary' in row['depth_missing_reason']
    assert summary['depth_available'] == 0


def test_rest_same_response_requires_start_boundary_token_membership(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps(_rest_depth_row()) + '\n')
    _, manifest_sha = _session_manifest(
        tmp_path / 'session_manifests', tokens=('Y', 'N'), created=99.0)
    l2 = tmp_path / 'events.jsonl'
    # The manifest is valid, but this boundary only registered one token; that
    # is not proof that both REST legs belonged to the session universe.
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
        'manifest_path': 'session_manifests/s1.json',
        'manifest_sha256': manifest_sha,
        'registered_tokens': 1, 'shard_count': 1,
    }) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, session='s1')
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert 'not verified' in row['depth_missing_reason']
    assert summary['depth_available'] == 0


def test_rest_same_response_depth_fails_closed_on_malformed_boundary(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps(_rest_depth_row()) + '\n')
    l2 = tmp_path / 'events.jsonl'
    # A malformed boundary must not crash the whole builder before it can
    # emit an explicit rejected row.
    l2.write_text('{"boundary": "start", "session_id": "s1", "received_ts": ')
    out = tmp_path / 'books_depth.jsonl'
    with __import__('pytest').raises(ValueError, match='invalid L2 JSON'):
        tape.build_depth_tape(
            books=books, empty_books=None, universe=universe,
            l2_events=[l2], out=out, session='s1')
    assert not out.exists()


def test_rest_same_response_depth_fails_closed_without_manifest(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps(_rest_depth_row()) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps({
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 101.0,
        'session_complete': True, 'session_clean': True,
    }) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, session='s1')
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert 'session manifest' in row['depth_missing_reason']
    assert summary['depth_available'] == 0


def test_rest_same_response_depth_fails_closed_when_observation_precedes_manifest(
        tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps(_rest_depth_row(observed_ms=98_000)) + '\n')
    _session_manifest(tmp_path / 'session_manifests', created=99.0)
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps({
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 101.0,
        'session_complete': True, 'session_clean': True,
    }) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, session='s1')
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert 'manifest' in row['depth_missing_reason']
    assert summary['depth_available'] == 0


def test_rest_same_response_depth_fails_closed_when_manifest_omits_leg(
        tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps(_rest_depth_row()) + '\n')
    _session_manifest(tmp_path / 'session_manifests', tokens=('Y',))
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n' + json.dumps({
        'boundary': 'stop', 'session_id': 's1', 'received_ts': 101.0,
        'session_complete': True, 'session_clean': True,
    }) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out, session='s1')
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert 'manifest' in row['depth_missing_reason']
    assert summary['depth_available'] == 0


def test_rest_same_response_depth_rejects_contradictory_touch(tmp_path):
    universe = tmp_path / 'universe.jsonl'
    _universe(universe)
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({
        'cond': 'c', 'ts': 100, 'observed_ts_ms': 100_000,
        'slug': 's', 'tick': 0.01,
        'yes_bid': 0.40, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.60,
        'yes_bid_sz': 10, 'yes_ask_sz': 7,
        'no_bid_sz': 11, 'no_ask_sz': 8,
        'yes_book_ts_ms': 99_500, 'no_book_ts_ms': 99_600,
        'yes_book_hash': 'a' * 40, 'no_book_hash': 'b' * 40,
        'book_depth_source': 'rest_same_response',
        'yes_bid_levels': [{'price': '0.40', 'size': '10'}],
        'yes_ask_levels': [{'price': '0.46', 'size': '7'}],
        'no_bid_levels': [{'price': '0.55', 'size': '11'}],
        'no_ask_levels': [{'price': '0.60', 'size': '8'}],
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({
        'boundary': 'start', 'session_id': 's1', 'received_ts': 90.0,
    }) + '\n')
    out = tmp_path / 'books_depth.jsonl'
    summary = tape.build_depth_tape(
        books=books, empty_books=None, universe=universe,
        l2_events=[l2], out=out)
    row = json.loads(out.read_text())
    assert row['depth_available'] is False
    assert 'yes_ask_price' in row['depth_missing_reason']
    assert summary['depth_available'] == 0
