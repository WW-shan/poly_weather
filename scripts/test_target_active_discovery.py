from __future__ import annotations

import json


def _market(condition, *, slug, tokens):
    return {
        'conditionId': condition,
        'slug': slug,
        'active': True,
        'closed': False,
        'acceptingOrders': True,
        'volume24hr': 0,
        'clobTokenIds': json.dumps(tokens),
        'orderPriceMinTickSize': '0.01',
        'orderMinSize': 5,
        'endDate': '2026-11-30T12:00:00Z',
        'feesEnabled': True,
        'feeSchedule': {
            'rate': 0.01,
            'exponent': 1,
            'takerOnly': True,
            'rebateRate': 0.25,
        },
    }


def _event(slug, markets):
    return {'slug': slug, 'markets': markets}


def test_catalog_new_condition_is_detected_once():
    import target_active_discovery as discovery

    event = 'highest-temperature-in-x-on-november-30-2026'
    old = _market('c1', slug=event + '-20c', tokens=['y1', 'n1'])
    new = _market('c2', slug=event + '-21c', tokens=['y2', 'n2'])
    tracker = discovery.TargetActiveDiscovery(
        started_ts=100.0,
        catalog_baseline={old['conditionId']: old},
        membership_markets={},
    )

    candidates = tracker.poll_catalog(
        [_event(event, [old, new])], observed_ts=110.0)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate['reason'] == 'catalog_new'
    assert candidate['observed_ts'] == 110.0
    assert [row['conditionId'] for row in candidate['markets']] == ['c2']
    assert len(candidate['source_sha256']) == 64

    tracker.mark_added(candidate)
    assert tracker.poll_catalog(
        [_event(event, [old, new])], observed_ts=111.0) == []


def test_target_activity_adds_existing_low_volume_condition_but_not_future_rows():
    import target_active_discovery as discovery

    event = 'lowest-temperature-in-y-on-november-30-2026'
    market = _market('c1', slug=event + '-5c', tokens=['y1', 'n1'])
    tracker = discovery.TargetActiveDiscovery(
        started_ts=100.0,
        catalog_baseline={market['conditionId']: market},
        membership_markets={},
    )
    activity = [
        {'type': 'TRADE', 'timestamp': 105.0,
         'conditionId': 'c1', 'eventSlug': event},
        {'type': 'TRADE', 'timestamp': 120.0,
         'conditionId': 'future', 'eventSlug': event},
    ]

    candidates = tracker.poll_activity(
        activity, observed_ts=110.0, activity_start_ts=100.0)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate['reason'] == 'target_activity'
    assert candidate['source_ts'] == 105.0
    assert [row['conditionId'] for row in candidate['markets']] == ['c1']
    tracker.mark_added(candidate)
    assert tracker.poll_activity(
        activity, observed_ts=111.0, activity_start_ts=100.0) == []


def test_discovery_service_combines_catalog_and_activity_with_dedup():
    import asyncio
    import target_active_discovery as discovery

    event = 'highest-temperature-in-x-on-november-30-2026'
    old = _market('c1', slug=event + '-20c', tokens=['y1', 'n1'])
    new = _market('c2', slug=event + '-21c', tokens=['y2', 'n2'])
    tracker = discovery.TargetActiveDiscovery(
        started_ts=100.0,
        catalog_baseline={old['conditionId']: old},
        membership_markets={},
    )
    times = iter([101.0, 101.1, 101.2, 102.0, 102.1, 102.2])

    def catalog_fetcher():
        return [_event(event, [old, new])]

    def activity_fetcher(start, end):
        return [{'type': 'TRADE', 'timestamp': 100.5,
                 'conditionId': 'c1', 'eventSlug': event}]

    service = discovery.TargetActiveDiscoveryService(
        tracker,
        catalog_fetcher=catalog_fetcher,
        activity_fetcher=activity_fetcher,
        clock=lambda: next(times),
        catalog_interval=0.0,
        activity_interval=0.0,
    )

    first = asyncio.run(service.poll())
    assert {(row['reason'], row['markets'][0]['conditionId'])
            for row in first} == {
                ('catalog_new', 'c2'), ('target_activity', 'c1')}
    service.acknowledge(first)
    second = asyncio.run(service.poll())
    assert second == []


def test_discovery_candidate_remains_retryable_until_acknowledged():
    import asyncio
    import target_active_discovery as discovery

    event = 'highest-temperature-in-x-on-november-30-2026'
    old = _market('c1', slug=event + '-20c', tokens=['y1', 'n1'])
    new = _market('c2', slug=event + '-21c', tokens=['y2', 'n2'])
    tracker = discovery.TargetActiveDiscovery(
        started_ts=100.0,
        catalog_baseline={old['conditionId']: old},
        membership_markets={},
    )
    service = discovery.TargetActiveDiscoveryService(
        tracker,
        catalog_fetcher=lambda: [_event(event, [old, new])],
        activity_fetcher=lambda start, end: [],
        clock=lambda: 101.0,
        catalog_interval=0.0,
        activity_interval=0.0,
    )

    first = asyncio.run(service.poll())
    second = asyncio.run(service.poll())
    assert [row['markets'][0]['conditionId'] for row in first] == ['c2']
    assert [row['markets'][0]['conditionId'] for row in second] == ['c2']

    service.acknowledge(first)
    assert asyncio.run(service.poll()) == []


def test_discovery_timestamps_candidates_after_public_read_completes():
    import asyncio
    import target_active_discovery as discovery

    event = 'highest-temperature-in-x-on-november-30-2026'
    old = _market('c1', slug=event + '-20c', tokens=['y1', 'n1'])
    new = _market('c2', slug=event + '-21c', tokens=['y2', 'n2'])
    tracker = discovery.TargetActiveDiscovery(
        started_ts=100.0,
        catalog_baseline={old['conditionId']: old},
        membership_markets={},
    )
    times = iter([101.0, 105.0, 106.0])
    service = discovery.TargetActiveDiscoveryService(
        tracker,
        catalog_fetcher=lambda: [_event(event, [old, new])],
        activity_fetcher=lambda start, end: [],
        clock=lambda: next(times),
        catalog_interval=10.0,
        activity_interval=10.0,
    )

    candidates = asyncio.run(service.poll())

    assert len(candidates) == 1
    assert candidates[0]['observed_ts'] == 105.0
    assert candidates[0]['source_ts'] == 105.0


def test_discovery_service_fails_poll_on_public_read_error():
    import asyncio
    import target_active_discovery as discovery

    event = 'highest-temperature-in-x-on-november-30-2026'
    old = _market('c1', slug=event + '-20c', tokens=['y1', 'n1'])
    tracker = discovery.TargetActiveDiscovery(
        started_ts=100.0,
        catalog_baseline={old['conditionId']: old},
        membership_markets={},
    )

    def fail_catalog():
        raise TimeoutError('public catalog timeout')

    service = discovery.TargetActiveDiscoveryService(
        tracker,
        catalog_fetcher=fail_catalog,
        activity_fetcher=lambda start, end: [],
        clock=lambda: 101.0,
        catalog_interval=0.0,
        activity_interval=0.0,
    )

    try:
        asyncio.run(service.poll())
    except RuntimeError as exc:
        assert 'catalog:' in str(exc) and 'TimeoutError' in str(exc)
    else:
        raise AssertionError('discovery read failure must fail closed')
    assert any('public catalog timeout' in error for error in service.errors)
