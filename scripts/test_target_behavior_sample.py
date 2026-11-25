import json

import pytest

import target_behavior_sample as tbs


def _activity(**overrides):
    row = {
        'proxyWallet': tbs.TARGET_WALLET,
        'timestamp': 100,
        'conditionId': '0xcond-a',
        'type': 'TRADE',
        'size': 5,
        'price': 0.4,
        'side': 'BUY',
        'outcome': 'Yes',
        'eventSlug': 'highest-temperature-in-testcity-on-october-24-2026',
        'title': 'Will the highest temperature in Test City be 10°C?',
        'transactionHash': '0xtx-a',
    }
    row.update(overrides)
    return row


def _write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')


def test_collect_target_buys_dedupes_overlapping_windows_and_keeps_earliest(tmp_path):
    first = tmp_path / 'first.jsonl'
    second = tmp_path / 'second.jsonl'
    _write_jsonl(first, [
        _activity(timestamp=100),
        _activity(timestamp=80, conditionId='0xcond-b', transactionHash='0xtx-b'),
    ])
    _write_jsonl(second, [
        _activity(timestamp=120),
        _activity(timestamp=90, conditionId='0xcond-b', transactionHash='0xtx-b'),
        _activity(timestamp=70, type='MERGE', side=''),
        _activity(timestamp=70, side='SELL'),
        _activity(timestamp=70, proxyWallet='0xother'),
    ])

    rows = tbs.collect_target_buys(
        [first, second],
        start_date='2026-10-24',
        end_date='2026-10-24',
    )

    assert [(row['event'], row['cond'], row['first_ts']) for row in rows] == [
        ('highest-temperature-in-testcity-on-october-24-2026', '0xcond-a', 100),
        ('highest-temperature-in-testcity-on-october-24-2026', '0xcond-b', 80),
    ]
    assert all(row['first_size'] == 5 for row in rows)


def test_collect_target_buys_filters_by_event_date(tmp_path):
    path = tmp_path / 'activity.jsonl'
    _write_jsonl(path, [
        _activity(),
        _activity(eventSlug='highest-temperature-in-testcity-on-october-25-2026',
                  conditionId='0xcond-c', transactionHash='0xtx-c'),
    ])
    rows = tbs.collect_target_buys(
        [path], start_date='2026-10-25', end_date='2026-10-25')
    assert [row['cond'] for row in rows] == ['0xcond-c']


def test_bucket_sort_key_orders_celsius_and_fahrenheit_ladders():
    celsius = [
        '17°C or higher',
        '7°C or below',
        '9°C',
        '8°C',
        '10°C',
    ]
    assert sorted(celsius, key=tbs.bucket_sort_key) == [
        '7°C or below', '8°C', '9°C', '10°C', '17°C or higher']
    fahrenheit = ['66°F or higher', '48-49°F', '47°F or below', '50-51°F']
    assert sorted(fahrenheit, key=tbs.bucket_sort_key) == [
        '47°F or below', '48-49°F', '50-51°F', '66°F or higher']


def test_metadata_from_snapshot_rows_assigns_numeric_index():
    meta = tbs.metadata_from_snapshot_rows(
        'event-1',
        [
            {'bucket': '10°C', 'conditionId': '0xcond-10', 'end': '2026-10-24T12:00:00Z'},
            {'bucket': '9°C or below', 'conditionId': '0xcond-9', 'end': '2026-10-24T12:00:00Z'},
            {'bucket': '11°C or higher', 'conditionId': '0xcond-11', 'end': '2026-10-24T12:00:00Z'},
        ],
        metadata_ts=123.0,
    )
    assert [market['conditionId'] for market in meta['markets']] == [
        '0xcond-9', '0xcond-10', '0xcond-11']
    assert [market['idx'] for market in meta['markets']] == [0, 1, 2]
    assert meta['metadata_ts'] == 123.0


def test_build_sample_uses_static_metadata_and_writes_causal_target_rows(tmp_path):
    activity = tmp_path / 'activity.jsonl'
    _write_jsonl(activity, [
        _activity(timestamp=100, conditionId='0xcond-a'),
        _activity(timestamp=110, conditionId='0xcond-b', transactionHash='0xtx-b'),
    ])
    static = tmp_path / 'static.json'
    static.write_text(json.dumps({
        'slug': 'highest-temperature-in-testcity-on-october-24-2026',
        'endDate': '2026-10-24T12:00:00Z',
        'markets': [
            {'conditionId': '0xcond-a', 'title': '9°C or below'},
            {'conditionId': '0xcond-b', 'title': '10°C'},
            {'conditionId': '0xcond-c', 'title': '11°C or higher'},
        ],
    }), encoding='utf-8')
    out = tmp_path / 'out'

    summary = tbs.build_sample(
        activity_paths=[activity],
        static_metadata_paths=[static],
        universe_hist_path=tmp_path / 'missing.jsonl',
        start_date='2026-10-24',
        end_date='2026-10-24',
        output_dir=out,
        min_buckets=3,
    )

    target_rows = json.loads((out / 'target_rows.json').read_text(encoding='utf-8'))
    metadata = json.loads((out / 'metadata.json').read_text(encoding='utf-8'))
    assert summary['kept_events'] == 1
    assert summary['target_conditions'] == 2
    assert target_rows['rows'][0]['first_ts'] == 100
    assert len(metadata['events'][summary['kept_event_names'][0]]['markets']) == 3


def test_build_sample_reconstructs_missing_ladder_and_flags_future_metadata(tmp_path):
    activity = tmp_path / 'activity.jsonl'
    _write_jsonl(activity, [
        _activity(timestamp=100, conditionId='0xcond-a'),
        _activity(timestamp=100, conditionId='0xcond-c', transactionHash='0xtx-c'),
    ])
    hist = tmp_path / 'universe_hist.jsonl'
    _write_jsonl(hist, [
        {'ts': 90, 'rows': [
            {'event': 'highest-temperature-in-testcity-on-october-24-2026',
             'bucket': '10°C', 'conditionId': '0xcond-a', 'end': '2026-10-24T12:00:00Z'},
        ]},
        {'ts': 200, 'rows': [
            {'event': 'highest-temperature-in-testcity-on-october-24-2026',
             'bucket': '9°C or below', 'conditionId': '0xcond-a', 'end': '2026-10-24T12:00:00Z'},
            {'event': 'highest-temperature-in-testcity-on-october-24-2026',
             'bucket': '10°C', 'conditionId': '0xcond-b', 'end': '2026-10-24T12:00:00Z'},
            {'event': 'highest-temperature-in-testcity-on-october-24-2026',
             'bucket': '11°C or higher', 'conditionId': '0xcond-c', 'end': '2026-10-24T12:00:00Z'},
        ]},
    ])
    out = tmp_path / 'out'
    summary = tbs.build_sample(
        activity_paths=[activity],
        static_metadata_paths=[],
        universe_hist_path=hist,
        start_date='2026-10-24',
        end_date='2026-10-24',
        output_dir=out,
        min_buckets=3,
    )
    event = summary['kept_event_names'][0]
    metadata = json.loads((out / 'metadata.json').read_text(encoding='utf-8'))
    assert summary['metadata_sources'][event] == 'universe_hist_full_ladder'
    assert [m['conditionId'] for m in metadata['events'][event]['markets']] == [
        '0xcond-a', '0xcond-b', '0xcond-c']


def test_build_sample_drops_event_when_target_condition_is_absent(tmp_path):
    activity = tmp_path / 'activity.jsonl'
    _write_jsonl(activity, [
        _activity(timestamp=100, conditionId='0xcond-missing'),
        _activity(timestamp=100, conditionId='0xcond-a', transactionHash='0xtx-a'),
    ])
    static = tmp_path / 'static.json'
    static.write_text(json.dumps({
        'slug': 'highest-temperature-in-testcity-on-october-24-2026',
        'markets': [
            {'conditionId': '0xcond-a', 'title': '10°C'},
            {'conditionId': '0xcond-b', 'title': '11°C'},
        ],
    }), encoding='utf-8')
    out = tmp_path / 'out'
    summary = tbs.build_sample(
        activity_paths=[activity],
        static_metadata_paths=[static],
        universe_hist_path=tmp_path / 'missing.jsonl',
        start_date='2026-10-24',
        end_date='2026-10-24',
        output_dir=out,
        min_buckets=2,
    )
    assert summary['kept_events'] == 0
    assert summary['dropped_events']['missing_target_conditions'] == 1
