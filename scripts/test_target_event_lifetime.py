import pytest

import target_event_lifetime as tel


def test_normalize_gamma_event_uses_explicit_ladder_index_and_earliest_creation():
    raw = {
        'slug': 'event-a',
        'title': 'Event A',
        'negRiskMarketID': '0x' + 'AA' * 32,
        'createdAt': '2026-11-20T10:00:00Z',
        'creationDate': '2026-11-20T10:01:00Z',
        'startDate': '2026-11-20T10:00:30Z',
        'endDate': '2026-11-25T12:00:00Z',
        'markets': [
            {'groupItemThreshold': '2', 'groupItemTitle': 'high',
             'conditionId': '0x' + '22' * 32,
             'startDate': '2026-11-20T10:02:00Z'},
            {'groupItemThreshold': '0', 'groupItemTitle': 'low',
             'conditionId': '0x' + '11' * 32,
             'startDate': '2026-11-20T10:03:00Z'},
        ],
    }

    out = tel.normalize_gamma_event(raw)

    assert out['negRiskMarketID'] == '0x' + 'aa' * 32
    assert [row['idx'] for row in out['markets']] == [0, 2]
    assert [row['title'] for row in out['markets']] == ['low', 'high']
    assert out['created_ts'] == 1795168800


def test_lifetime_audit_rejects_activity_before_event_creation():
    event = 'event-a'
    condition = '0x' + '11' * 32
    metadata = {event: {
        'slug': event,
        'created_ts': 100,
        'negRiskMarketID': '0x' + '22' * 32,
        'markets': [{'idx': 0, 'conditionId': condition, 'title': 'a'}],
    }}
    rows = [{
        'timestamp': 99, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'Yes',
        'conditionId': condition, 'eventSlug': event, 'size': 1,
        'usdcSize': .5, 'transactionHash': '0x' + 'aa' * 32,
    }]
    positions = {'0x' + 'aa' * 32: {'block': 1, 'index': 0}}

    report = tel.audit_lifetime_scope(
        rows, metadata, [event], fetch_start_ts=50, stop_ts=200,
        tx_positions=positions,
    )

    assert report['activity_after_creation'] is False
    assert report['failed_checks'] == ['activity_after_creation']


def test_lifetime_audit_requires_every_transaction_position():
    event = 'event-a'
    condition = '0x' + '11' * 32
    metadata = {event: {
        'slug': event,
        'created_ts': 100,
        'negRiskMarketID': '0x' + '22' * 32,
        'markets': [{'idx': 0, 'conditionId': condition, 'title': 'a'}],
    }}
    rows = [{
        'timestamp': 100, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'Yes',
        'conditionId': condition, 'eventSlug': event, 'size': 1,
        'usdcSize': .5, 'transactionHash': '0x' + 'aa' * 32,
    }]

    report = tel.audit_lifetime_scope(
        rows, metadata, [event], fetch_start_ts=50, stop_ts=200,
        tx_positions={},
    )

    assert report['chain_order_complete'] is False
    assert report['missing_tx_positions'] == ['0x' + 'aa' * 32]


def test_conversion_audit_rejects_missing_decoded_row():
    rows = [{
        'timestamp': 100, 'type': 'CONVERSION', 'eventSlug': 'event-a',
        'transactionHash': '0x' + 'aa' * 32, 'conditionId': '',
    }]
    metadata = {'event-a': {
        'negRiskMarketID': '0x' + '22' * 32,
        'markets': [{'idx': 0, 'conditionId': '0x' + '11' * 32}],
    }}

    report = tel.audit_conversions(rows, {}, metadata)

    assert report['complete'] is False
    assert report['missing_tx'] == ['0x' + 'aa' * 32]


def test_build_lifetime_ledger_returns_complete_stop_snapshot():
    event = 'event-a'
    condition = '0x' + '11' * 32
    metadata = {event: {
        'slug': event,
        'negRiskMarketID': '0x' + '22' * 32,
        'markets': [{'idx': 0, 'conditionId': condition, 'title': 'only'}],
    }}
    common = {'timestamp': 100, 'eventSlug': event, 'conditionId': condition}
    rows = [
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'Yes',
         'size': 5, 'usdcSize': 2, 'transactionHash': '0x' + 'aa' * 32,
         '_chainBlockNumber': 1, '_chainTransactionIndex': 0},
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
         'size': 5, 'usdcSize': 3, 'transactionHash': '0x' + 'bb' * 32,
         '_chainBlockNumber': 2, '_chainTransactionIndex': 0},
        {**common, 'type': 'MERGE', 'size': 5, 'usdcSize': 5,
         'transactionHash': '0x' + 'cc' * 32,
         '_chainBlockNumber': 3, '_chainTransactionIndex': 0},
    ]
    scope = {'failed_checks': [], 'chain_order_complete': True}

    result = tel.build_lifetime_ledger(
        rows, {}, metadata, scope_report=scope,
        conversion_report={'complete': True},
    )

    assert result['summary']['completeInventoryEvents'] == 1
    assert result['events'][0]['inventoryComplete'] is True
    assert result['stop_inventory'][0]['balances'] == {'yes': {}, 'no': {}}


def test_same_transaction_mixed_inventory_actions_are_ambiguous():
    common = {
        'eventSlug': 'event-a', 'timestamp': 100,
        'transactionHash': '0x' + 'aa' * 32,
        'conditionId': '0x' + '11' * 32,
    }
    rows = [
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'Yes',
         'size': 5, 'usdcSize': 2},
        {**common, 'type': 'MERGE', 'size': 5, 'usdcSize': 5},
    ]

    report = tel.audit_same_tx_order(rows)

    assert report['complete'] is False
    assert len(report['ambiguous']) == 1


def test_lifetime_condition_audit_accepts_event_market_id_on_conversion_row():
    event = 'event-a'
    market_id = '0x' + '22' * 32
    metadata = {event: {
        'slug': event,
        'created_ts': 100,
        'negRiskMarketID': market_id,
        'markets': [{'idx': 0, 'conditionId': '0x' + '11' * 32}],
    }}
    rows = [{
        'timestamp': 110, 'type': 'CONVERSION', 'conditionId': market_id,
        'eventSlug': event, 'transactionHash': '0x' + 'aa' * 32,
    }]
    positions = {'0x' + 'aa' * 32: {'block': 1, 'index': 0}}

    report = tel.audit_lifetime_scope(
        rows, metadata, [event], fetch_start_ts=50, stop_ts=200,
        tx_positions=positions,
    )

    assert report['conditions_in_metadata'] is True
    assert report['failed_checks'] == []
