import json

import target_conversions as tc


def test_load_conversion_rows_merges_sources_and_deduplicates(tmp_path):
    activity = tmp_path / 'activity.json'
    windows = tmp_path / 'window.jsonl'
    rows = [
        {'timestamp': 2, 'type': 'CONVERSION', 'transactionHash': '0xa', 'eventSlug': 'e1'},
        {'timestamp': 1, 'type': 'TRADE', 'transactionHash': '0xt', 'eventSlug': 'e1'},
        {'timestamp': 3, 'type': 'CONVERSION', 'transactionHash': '0xc', 'eventSlug': 'e2'},
    ]
    activity.write_text(json.dumps(rows))
    extra = [
        {'timestamp': 2, 'type': 'CONVERSION', 'transactionHash': '0xa', 'eventSlug': 'e1'},
        {'timestamp': 4, 'type': 'CONVERSION', 'transactionHash': '0xd', 'eventSlug': 'e3'},
    ]
    windows.write_text('\n'.join(json.dumps(row) for row in extra) + '\n')
    out = tc.load_conversion_rows([activity, windows])
    assert [row['transactionHash'] for row in out] == ['0xa', '0xc', '0xd']
    assert [row['timestamp'] for row in out] == [2, 3, 4]


from eth_abi import encode as abi_encode


def test_parse_conversion_input_decodes_convert_positions():
    market_id = bytes.fromhex('11' * 32)
    index_set = 0b101
    amount = 12_345_678
    payload = abi_encode(
        ['bytes32', 'uint256', 'uint256'],
        [market_id, index_set, amount],
    )
    tx = {
        'hash': '0x' + 'ab' * 32,
        'to': '0xadA2005600dec949baf300f4c6120000bdb6eaaB',
        'input': '0xc64748c4' + payload.hex(),
    }
    out = tc.parse_conversion_input(tx)
    assert out is not None
    assert out['marketId'] == '0x' + market_id.hex()
    assert out['indexSet'] == index_set
    assert out['amount'] == amount / 1e6
    assert out['popcount'] == 2
    assert out['cash'] == amount / 1e6


def test_parse_conversion_input_rejects_missing_selector():
    tx = {
        'hash': '0x' + 'cd' * 32,
        'to': '0xadA2005600dec949baf300f4c6120000bdb6eaaB',
        'input': '0xdeadbeef' + ('00' * 96),
    }
    assert tc.parse_conversion_input(tx) is None


def test_load_event_metadata_accepts_members_and_event_list(tmp_path):
    members = tmp_path / 'members.json'
    members.write_text(json.dumps({
        'events': {
            'event-a': {
                'title': 'Event A',
                'negRiskMarketID': '0x' + '22' * 32,
                'markets': [
                    {'idx': 0, 'title': 'low', 'conditionId': '0x' + '33' * 32},
                    {'idx': 1, 'title': 'high', 'conditionId': '0x' + '44' * 32},
                ],
            }
        }
    }))
    events = tmp_path / 'events.json'
    events.write_text(json.dumps([{
        'slug': 'event-b',
        'title': 'Event B',
        'markets': [{'groupItemTitle': 'mid', 'conditionId': '0x' + '55' * 32}],
    }]))
    meta = tc.load_event_metadata([members, events])
    assert meta['event-a']['negRiskMarketID'] == '0x' + '22' * 32
    assert meta['event-a']['markets'][1]['idx'] == 1
    assert meta['event-b']['markets'][0]['idx'] == 0
    assert meta['event-b']['markets'][0]['title'] == 'mid'


def test_capture_tx_inputs_reuses_persisted_rows(tmp_path, monkeypatch):
    raw = tmp_path / 'tx.jsonl'
    existing = {'hash': '0x' + 'aa' * 32, 'input': '0x01'}
    raw.write_text(json.dumps(existing) + '\n')
    fetched = {'hash': '0x' + 'bb' * 32, 'input': '0x02'}
    calls = []

    def fake_batch(hashes, **kwargs):
        calls.append(list(hashes))
        return {fetched['hash']: fetched}

    monkeypatch.setattr(tc, 'batch_tx_inputs', fake_batch)
    txs, missing = tc.capture_tx_inputs(
        [existing['hash'], fetched['hash']], raw_output=str(raw), chunk=10)
    assert calls == [[fetched['hash']]]
    assert missing == []
    assert set(txs) == {existing['hash'], fetched['hash']}
    rows = [json.loads(line) for line in raw.read_text().splitlines()]
    assert len(rows) == 2
    assert rows[1]['_rpc']
    assert rows[1]['_captured_at']


def test_parse_conversion_input_rejects_wrong_target():
    market_id = bytes.fromhex('11' * 32)
    payload = abi_encode(
        ['bytes32', 'uint256', 'uint256'],
        [market_id, 0b101, 1_000_000],
    )
    tx = {
        'hash': '0x' + 'ef' * 32,
        'to': '0x' + '99' * 20,
        'input': '0xc64748c4' + payload.hex(),
    }
    assert tc.parse_conversion_input(tx) is None


def test_filter_rows_by_ts_is_exclusive_at_end():
    rows = [{'timestamp': 1}, {'timestamp': 2}, {'timestamp': 3}]
    out = tc.filter_rows_by_ts(rows, from_ts=1, to_ts=3)
    assert [row['timestamp'] for row in out] == [1, 2]
