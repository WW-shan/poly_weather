from __future__ import annotations

import pytest

import weather_token_universe as uw


def _event(slug, markets):
    return {'slug': slug, 'markets': markets}


def _market(condition='0x' + 'ab' * 32, *, active=True, closed=False,
            accepting=True, tokens=('111', '222'), vol='0',
            tick='0.01', min_size='5', slug='bucket', fees=None):
    return {
        'conditionId': condition,
        'active': active,
        'closed': closed,
        'acceptingOrders': accepting,
        'clobTokenIds': list(tokens),
        'volume24hr': vol,
        'orderPriceMinTickSize': tick,
        'orderMinSize': min_size,
        'slug': slug,
        'groupItemTitle': '10C',
        'endDate': '2026-11-06T12:00:00Z',
        'feesEnabled': True,
        'makerBaseFee': 1000,
        'takerBaseFee': 1000,
        'feeSchedule': fees or {
            'rate': 0.05,
            'exponent': 1,
            'takerOnly': True,
            'rebateRate': 0.25,
        },
    }


def test_build_universe_filters_and_emits_both_legs_without_volume_floor():
    events = [
        _event('valid', [_market(vol='0')]),
        _event('inactive', [_market(active=False)]),
        _event('closed', [_market(closed=True)]),
        _event('not-accepting', [_market(accepting=False)]),
        _event('bad-token-count', [_market(tokens=('1', '2', '3'))]),
        _event('missing-condition', [_market(condition='')]),
    ]
    rows = uw.build_active_weather_universe(events)

    assert [row['token'] for row in rows] == ['111', '222']
    assert [row['leg'] for row in rows] == ['yes', 'no']
    assert rows[0]['condition_id'] == '0x' + 'ab' * 32
    assert rows[0]['event'] == 'valid'
    assert rows[0]['market_slug'] == 'bucket'
    assert rows[0]['volume24hr'] == 0.0
    assert rows[0]['tick_size'] == '0.01'
    assert rows[0]['min_order_size'] == '5'
    assert rows[0]['end'] == '2026-11-06T12:00:00Z'
    assert rows[0]['fee_schedule']['rate'] == pytest.approx(0.05)
    assert rows[0]['fee_schedule']['exponent'] == 1
    assert rows[0]['fee_schedule']['takerOnly'] is True


def test_token_ids_accept_json_string_and_are_deterministic():
    market = _market(tokens=('222', '111'))
    market['clobTokenIds'] = '["222", "111"]'
    rows = uw.build_active_weather_universe([
        _event('z-event', [market]),
        _event('a-event', [_market(tokens=('333', '444'))]),
    ])
    assert [row['token'] for row in rows] == ['111', '222', '333', '444']
    assert [row['leg'] for row in rows] == ['no', 'yes', 'yes', 'no']


def test_duplicate_identical_token_is_deduped_but_conflict_raises():
    first = _market(tokens=('111', '222'))
    duplicate = _market(tokens=('111', '222'), slug='other')
    rows = uw.build_active_weather_universe([
        _event('a', [first]), _event('b', [duplicate]),
    ])
    assert [row['token'] for row in rows] == ['111', '222']

    conflicting = _market(condition='0x' + 'cd' * 32, tokens=('111', '999'))
    with pytest.raises(ValueError, match='conflicting token'):
        uw.build_active_weather_universe([
            _event('a', [first]), _event('b', [conflicting]),
        ])


def test_assign_shards_is_deterministic_and_respects_cap():
    rows = [
        {'token': str(i).zfill(3), 'condition_id': f'c{i}', 'leg': 'yes'}
        for i in range(7)
    ]
    shards = uw.assign_shards(list(reversed(rows)), max_assets=3)
    assert [len(shard) for shard in shards] == [3, 3, 1]
    assert [row['token'] for shard in shards for row in shard] == [
        '000', '001', '002', '003', '004', '005', '006',
    ]
    with pytest.raises(ValueError, match='max_assets'):
        uw.assign_shards(rows, max_assets=0)


def test_universe_digest_is_order_independent_and_sensitive_to_identity():
    rows = uw.build_active_weather_universe([
        _event('a', [_market(tokens=('111', '222'))]),
    ])
    digest = uw.universe_digest(rows)
    assert digest == uw.universe_digest(list(reversed(rows)))
    assert len(digest) == 64
    changed = [dict(row) for row in rows]
    changed[0]['token'] = '999'
    assert uw.universe_digest(changed) != digest


def test_invalid_numeric_metadata_fails_closed():
    market = _market(tick='nan')
    with pytest.raises(ValueError, match='tick_size'):
        uw.build_active_weather_universe([_event('bad', [market])])


def test_missing_or_invalid_fee_schedule_fails_closed():
    market = _market()
    market.pop('feeSchedule')
    with pytest.raises(ValueError, match='fee schedule'):
        uw.build_active_weather_universe([_event('missing', [market])])

    market = _market(fees={'rate': 'bad', 'exponent': 1})
    with pytest.raises(ValueError, match='fee schedule'):
        uw.build_active_weather_universe([_event('invalid', [market])])


def test_missing_fee_rate_is_not_silently_treated_as_zero():
    market = _market(fees={'exponent': 1, 'takerOnly': True})
    with pytest.raises(ValueError, match='fee schedule rate'):
        uw.build_active_weather_universe([_event('missing-rate', [market])])


def test_fees_disabled_with_nonzero_rate_fails_closed_as_contradictory():
    market = _market(fees={
        'rate': 0.05,
        'exponent': 1,
        'takerOnly': True,
    })
    market['feesEnabled'] = False
    with pytest.raises(ValueError, match='feesEnabled'):
        uw.build_active_weather_universe([_event('contradictory', [market])])


def test_fees_disabled_without_schedule_is_explicit_zero():
    market = _market()
    market.pop('feeSchedule')
    market['feesEnabled'] = False
    rows = uw.build_active_weather_universe([_event('disabled', [market])])
    assert rows[0]['fee_schedule']['feesEnabled'] is False
    assert rows[0]['fee_schedule']['rate'] == 0.0
