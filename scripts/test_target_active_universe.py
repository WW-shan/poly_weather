from __future__ import annotations

import json

import pytest


def _market(*, condition='0x' + 'ab' * 32, slug, active=True, closed=False,
            accepting=True, volume=0.0, tokens=('Y', 'N'), fees=None,
            tick='0.01'):
    return {
        'conditionId': condition,
        'slug': slug,
        'active': active,
        'closed': closed,
        'acceptingOrders': accepting,
        'volume24hr': volume,
        'clobTokenIds': json.dumps(list(tokens)),
        'orderPriceMinTickSize': tick,
        'orderMinSize': 5,
        'endDate': '2027-12-31T12:00:00Z',
        'feesEnabled': True,
        'makerBaseFee': 1000,
        'takerBaseFee': 1000,
        'feeSchedule': fees or {
            'rate': 0.01,
            'exponent': 1,
            'takerOnly': True,
            'rebateRate': 0.25,
        },
    }


def _event(slug, markets):
    return {'slug': slug, 'markets': markets}


def test_builder_includes_highest_and_lowest_temperature_without_volume_floor():
    import target_active_universe as tau

    now = 1_800_000_000
    events = [
        _event('highest-temperature-in-x-on-november-30-2026', [
            _market(condition='0x' + '11' * 32,
                    slug='highest-temperature-in-x-on-november-30-2026-20c',
                    volume=0.0, tokens=('HY', 'HN')),
        ]),
        _event('lowest-temperature-in-y-on-november-30-2026', [
            _market(condition='0x' + '22' * 32,
                    slug='lowest-temperature-in-y-on-november-30-2026-5c',
                    volume=0.0, tokens=('LY', 'LN')),
        ]),
        _event('precipitation-in-z-on-november-30-2026', [
            _market(condition='0x' + '33' * 32,
                    slug='precipitation-in-z-on-november-30-2026-rain',
                    volume=0.0, tokens=('PY', 'PN')),
        ]),
    ]
    activity = [
        {'type': 'TRADE', 'timestamp': now - 10,
         'eventSlug': events[0]['slug']},
        {'type': 'TRADE', 'timestamp': now - 20,
         'eventSlug': events[1]['slug']},
    ]

    rows = tau.build_target_active_markets(
        events, activity, start_ts=now, lookback_seconds=86_400,
        seen_ts=now)

    assert [row['conditionId'] for row in rows] == [
        '0x' + '11' * 32, '0x' + '22' * 32]
    assert [row['policy'] for row in rows] == [
        'target-active-temperature-v1',
        'target-active-temperature-v1',
    ]
    assert [(row['yes'], row['no']) for row in rows] == [
        ('HY', 'HN'), ('LY', 'LN')]
    assert all(row['seen'] == now for row in rows)


def test_builder_selects_whole_event_and_enforces_half_open_lookback():
    import target_active_universe as tau

    now = 1_800_000_000
    event_slug = 'highest-temperature-in-x-on-november-30-2026'
    events = [_event(event_slug, [
        _market(condition='0x' + '11' * 32,
                slug=event_slug + '-20c', tokens=('Y1', 'N1')),
        _market(condition='0x' + '22' * 32,
                slug=event_slug + '-21c', tokens=('Y2', 'N2')),
    ])]
    activity = [
        {'type': 'TRADE', 'timestamp': now - 86_400,
         'eventSlug': event_slug},
        {'type': 'TRADE', 'timestamp': now - 86_401,
         'eventSlug': event_slug},
        {'type': 'TRADE', 'timestamp': now + 1,
         'eventSlug': event_slug},
    ]

    rows = tau.build_target_active_markets(
        events, activity, start_ts=now, lookback_seconds=86_400)

    assert [row['conditionId'] for row in rows] == [
        '0x' + '11' * 32, '0x' + '22' * 32]

    too_old = [dict(activity[1])]
    assert tau.build_target_active_markets(
        events, too_old, start_ts=now, lookback_seconds=86_400) == []


def test_builder_excludes_markets_ended_at_observation_time():
    import target_active_universe as tau

    observed = 1_800_000_000
    event_slug = 'highest-temperature-in-x-on-november-29-2026'
    ended = _market(
        condition='0x' + '11' * 32, slug=event_slug + '-20c',
        tokens=('OLD-Y', 'OLD-N'))
    ended['endDate'] = '2026-11-29T12:00:00Z'
    live = _market(
        condition='0x' + '22' * 32, slug=event_slug + '-21c',
        tokens=('LIVE-Y', 'LIVE-N'))
    live['endDate'] = '2027-12-31T12:00:00Z'
    activity = [{'type': 'TRADE', 'timestamp': observed - 1,
                 'eventSlug': event_slug}]

    rows = tau.build_target_active_markets(
        [_event(event_slug, [ended, live])], activity,
        start_ts=observed, seen_ts=observed)
    baseline = tau.build_catalog_baseline(
        [_event(event_slug, [ended, live])], seen_ts=observed)

    assert [row['conditionId'] for row in rows] == ['0x' + '22' * 32]
    assert sorted(baseline) == ['0x' + '22' * 32]


def test_catalog_baseline_captures_every_active_temperature_condition():
    import target_active_universe as tau

    now = 1_800_000_000
    events = [
        _event('highest-temperature-in-x-on-november-30-2026', [
            _market(condition='0x' + '11' * 32,
                    slug='highest-temperature-in-x-on-november-30-2026-20c',
                    tokens=('Y1', 'N1')),
        ]),
        _event('lowest-temperature-in-y-on-november-30-2026', [
            _market(condition='0x' + '22' * 32,
                    slug='lowest-temperature-in-y-on-november-30-2026-5c',
                    tokens=('Y2', 'N2')),
        ]),
        _event('precipitation-in-z-on-november-30-2026', [
            _market(condition='0x' + '33' * 32,
                    slug='precipitation-in-z-on-november-30-2026-rain',
                    tokens=('Y3', 'N3')),
        ]),
    ]

    baseline = tau.build_catalog_baseline(events, seen_ts=now)

    assert sorted(baseline) == ['0x' + '11' * 32, '0x' + '22' * 32]
    assert all(row['seen'] == now for row in baseline.values())
    assert all(row['policy'] == 'target-active-temperature-v1'
               for row in baseline.values())


def test_builder_fails_closed_on_invalid_selected_fee_schedule():
    import target_active_universe as tau

    now = 1_800_000_000
    event_slug = 'highest-temperature-in-x-on-november-30-2026'
    market = _market(
        condition='0x' + '11' * 32, slug=event_slug + '-20c',
        fees={'rate': 'bad', 'exponent': 1, 'takerOnly': True})
    with pytest.raises(ValueError, match='fee schedule'):
        tau.build_target_active_markets(
            [_event(event_slug, [market])],
            [{'type': 'TRADE', 'timestamp': now - 1,
              'eventSlug': event_slug}],
            start_ts=now)


def test_snapshot_builder_covers_full_pit_catalog_and_retains_target_subset():
    import target_active_universe as tau

    now = 1_800_000_000
    event = 'highest-temperature-in-x-on-november-30-2026'
    chosen = _market(condition='0x' + '11' * 32, slug=event + '-20c',
                     tokens=('Y1', 'N1'))
    adjacent = _market(condition='0x' + '22' * 32, slug=event + '-21c',
                       tokens=('Y2', 'N2'))
    unrelated = _market(
        condition='0x' + '33' * 32,
        slug='highest-temperature-in-z-on-november-30-2026-10c',
        tokens=('Y3', 'N3'))
    snapshot = tau.build_snapshot(
        [_event(event, [chosen, adjacent]),
         _event('highest-temperature-in-z-on-november-30-2026',
                [unrelated])],
        [{'type': 'TRADE', 'timestamp': now - 1, 'eventSlug': event}],
        now=now, lookback_seconds=86_400)

    assert [row['conditionId'] for row in snapshot['universe']] == [
        '0x' + '11' * 32, '0x' + '22' * 32, '0x' + '33' * 32]
    assert [row['conditionId'] for row in snapshot['target_active']] == [
        '0x' + '11' * 32, '0x' + '22' * 32]
    assert [row['conditionId'] for row in snapshot['catalog_reserve']] == [
        '0x' + '33' * 32]
    assert snapshot['target_active_conditions'] == 2
    assert snapshot['catalog_reserve_conditions'] == 1
    assert snapshot['universe_conditions'] == 3
    assert snapshot['selected_events'] == [event]
    assert snapshot['universe_sha256'] == tau.canonical_sha(snapshot['universe'])
    assert snapshot['target_active_sha256'] == tau.canonical_sha(
        snapshot['target_active'])
    assert snapshot['baseline_sha256'] == tau.canonical_sha(snapshot['baseline'])


def test_snapshot_stamps_catalog_observed_after_activity_cutoff():
    import target_active_universe as tau

    activity_cutoff = 1_800_000_000
    catalog_observed = activity_cutoff + 20
    event = 'highest-temperature-in-x-on-november-30-2026'
    market = _market(condition='0x' + '11' * 32, slug=event + '-20c',
                     tokens=('Y1', 'N1'))

    snapshot = tau.build_snapshot(
        [_event(event, [market])],
        [
            {'type': 'TRADE', 'timestamp': activity_cutoff - 1,
             'eventSlug': event},
            {'type': 'TRADE', 'timestamp': activity_cutoff + 10,
             'eventSlug': event},
        ],
        now=activity_cutoff, observed_ts=catalog_observed,
    )

    assert snapshot['seen_ts'] == catalog_observed
    assert [row['seen'] for row in snapshot['universe']] == [catalog_observed]
    assert [row['seen'] for row in snapshot['baseline']] == [catalog_observed]


def test_snapshot_writer_materializes_l2_universe_and_baseline(tmp_path):
    import target_active_universe as tau

    now = 1_800_000_000
    snapshot = {
        'schema': 'poly_weather.target_active_l2_snapshot_v1',
        'seen_ts': now,
        'lookback_seconds': 86_400.0,
        'selected_events': ['e1'],
        'universe': [{'conditionId': 'c1', 'yes': 'y1', 'no': 'n1'}],
        'baseline': [{'conditionId': 'c1', 'yes': 'y1', 'no': 'n1'}],
        'universe_sha256': 'a' * 64,
        'baseline_sha256': 'b' * 64,
    }
    result = tau.write_snapshot_files(snapshot, tmp_path)

    assert json.loads((tmp_path / 'target_active_l2_universe.json').read_text()) == snapshot['universe']
    baseline = json.loads((tmp_path / 'target_active_catalog_baseline.json').read_text())
    assert baseline['rows'] == snapshot['baseline']
    assert result['universe_conditions'] == 1
    assert result['baseline_conditions'] == 1
