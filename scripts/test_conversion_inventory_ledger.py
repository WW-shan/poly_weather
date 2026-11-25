import json

import pytest

import conversion_inventory_ledger as cl


MARKETS = [
    {'idx': 0, 'conditionId': '0x' + '01' * 32, 'title': 'a'},
    {'idx': 1, 'conditionId': '0x' + '02' * 32, 'title': 'b'},
    {'idx': 2, 'conditionId': '0x' + '03' * 32, 'title': 'c'},
]


def _state():
    return cl.InventoryState(markets=MARKETS)


def test_buy_merge_and_conversion_apply_exact_token_deltas():
    state = _state()
    for i in range(3):
        cl.apply_trade(state, {
            'timestamp': 1 + i,
            'conditionId': MARKETS[i]['conditionId'],
            'outcome': 'No',
            'side': 'BUY',
            'size': 5,
            'usdcSize': 4,
            'price': 0.8,
        })
    assert state.no[MARKETS[0]['conditionId']] == 5
    assert state.cash == -12

    cl.apply_conversion(state, {
        'timestamp': 10,
        'event': 'event-a',
        'tx': '0x' + 'aa' * 32,
        'marketId': '0x' + 'ff' * 32,
        'bits': [0, 1],
        'amount': 5,
    }, event='event-a', market_id='0x' + 'ff' * 32)
    assert state.no[MARKETS[0]['conditionId']] == 0
    assert state.no[MARKETS[1]['conditionId']] == 0
    assert state.yes[MARKETS[2]['conditionId']] == 5
    assert state.cash == -7

    cl.apply_merge(state, {
        'timestamp': 11,
        'conditionId': MARKETS[2]['conditionId'],
        'size': 5,
        'usdcSize': 5,
    })
    assert state.yes[MARKETS[2]['conditionId']] == 0
    assert state.no[MARKETS[2]['conditionId']] == 0
    assert state.cash == -2


def test_merge_without_both_sides_is_an_error_not_clamped():
    state = _state()
    cl.apply_trade(state, {
        'timestamp': 1,
        'conditionId': MARKETS[0]['conditionId'],
        'outcome': 'Yes',
        'side': 'BUY',
        'size': 5,
        'usdcSize': 2,
    })
    with pytest.raises(cl.InventoryError, match='merge requires'):
        cl.apply_merge(state, {
            'timestamp': 2,
            'conditionId': MARKETS[0]['conditionId'],
            'size': 5,
            'usdcSize': 5,
        })


def test_conversion_requires_metadata_and_enough_no_inventory():
    state = _state()
    with pytest.raises(cl.InventoryError, match='metadata'):
        cl.apply_conversion(state, {
            'timestamp': 1,
            'event': 'missing',
            'marketId': '0x' + 'ff' * 32,
            'bits': [0, 1],
            'amount': 5,
        }, event='missing', market_id='0x' + 'ff' * 32, markets=[])

    with pytest.raises(cl.InventoryError, match='NO inventory'):
        cl.apply_conversion(state, {
            'timestamp': 1,
            'event': 'event-a',
            'marketId': '0x' + 'ff' * 32,
            'bits': [0, 1],
            'amount': 5,
        }, event='event-a', market_id='0x' + 'ff' * 32)


def test_redeem_consumes_only_the_winning_side():
    state = _state()
    cid = MARKETS[0]['conditionId']
    state.yes[cid] = 3
    state.no[cid] = 7
    cl.apply_redeem(state, {
        'timestamp': 1,
        'conditionId': cid,
        'outcome': 'No',
        'size': 5,
        'usdcSize': 5,
    })
    assert state.yes[cid] == 3
    assert state.no[cid] == 2
    assert state.cash == 5


def test_deduplicate_activity_rows_keeps_one_identical_row(tmp_path):
    rows = [
        {'timestamp': 1, 'type': 'TRADE', 'transactionHash': '0xa', 'conditionId': 'c', 'asset': '1', 'side': 'BUY', 'size': 5, 'usdcSize': 2},
        {'timestamp': 1, 'type': 'TRADE', 'transactionHash': '0xa', 'conditionId': 'c', 'asset': '1', 'side': 'BUY', 'size': 5, 'usdcSize': 2},
        {'timestamp': 2, 'type': 'TRADE', 'transactionHash': '0xb', 'conditionId': 'c', 'asset': '2', 'side': 'BUY', 'size': 5, 'usdcSize': 3},
    ]
    p = tmp_path / 'activity.jsonl'
    p.write_text('\n'.join(json.dumps(r) for r in rows) + '\n')
    out = cl.load_activity([p])
    assert len(out) == 2
    assert [r['transactionHash'] for r in out] == ['0xa', '0xb']


def test_conversion_accepts_non_contiguous_explicit_market_indices():
    markets = [
        {'idx': 2, 'conditionId': '0x' + '22' * 32, 'title': 'high'},
        {'idx': 0, 'conditionId': '0x' + '00' * 32, 'title': 'low'},
    ]
    state = cl.InventoryState(markets=markets)
    state.no[markets[0]['conditionId']] = 5
    state.no[markets[1]['conditionId']] = 5
    cl.apply_conversion(state, {
        'timestamp': 10,
        'event': 'event-a',
        'tx': '0x' + 'aa' * 32,
        'marketId': '0x' + 'ff' * 32,
        'bits': [0, 2],
        'amount': 5,
    }, event='event-a', market_id='0x' + 'ff' * 32)
    assert state.no[markets[0]['conditionId']] == 0
    assert state.no[markets[1]['conditionId']] == 0


def test_event_ledger_orders_same_second_actions_by_chain_position():
    condition = '0x' + '11' * 32
    markets = [{'idx': 0, 'conditionId': condition, 'title': 'only'}]
    metadata = {
        'event-a': {
            'slug': 'event-a',
            'negRiskMarketID': '0x' + '22' * 32,
            'markets': markets,
        },
    }
    common = {
        'proxyWallet': '0x' + 'aa' * 20,
        'timestamp': 100,
        'conditionId': condition,
        'eventSlug': 'event-a',
    }
    rows = [
        {**common, 'type': 'MERGE', 'size': 5, 'usdcSize': 5,
         'transactionHash': '0x' + '00' * 32,
         '_chainBlockNumber': 30, '_chainTransactionIndex': 2},
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'Yes',
         'size': 5, 'usdcSize': 2, 'transactionHash': '0x' + 'ff' * 32,
         '_chainBlockNumber': 10, '_chainTransactionIndex': 0},
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
         'size': 5, 'usdcSize': 3, 'transactionHash': '0x' + 'ee' * 32,
         '_chainBlockNumber': 20, '_chainTransactionIndex': 0},
    ]

    result = cl.build_event_ledger(rows, {}, metadata)

    assert result['errors'] == []
    assert result['events'][0]['inventoryComplete'] is True
    assert result['events'][0]['mergeCash'] == 5
    assert result['events'][0]['balances'] == {'yes': {}, 'no': {}}
