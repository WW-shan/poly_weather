import pytest

import target_action_sequence as tas


def _markets():
    return [
        {'idx': 0, 'conditionId': 'a', 'title': '0'},
        {'idx': 1, 'conditionId': 'b', 'title': '1'},
        {'idx': 2, 'conditionId': 'c', 'title': '2'},
        {'idx': 3, 'conditionId': 'd', 'title': '3'},
    ]


def _state():
    return {
        'yes': {'a': 0.0, 'b': 0.0, 'c': 4.0, 'd': 0.0},
        'no': {'a': 5.0, 'b': 6.0, 'c': 100.0, 'd': 0.0},
    }


def test_select_merge_uses_largest_matched_inventory_and_full_size():
    state = {
        'yes': {'a': 5.0, 'b': 8.0, 'c': 2.0},
        'no': {'a': 5.0, 'b': 4.0, 'c': 2.0},
    }
    out = tas.select_merge(state)
    assert out == {'action': 'MERGE', 'condition': 'a', 'size': pytest.approx(5.0)}


def test_select_conversion_maximizes_immediate_mergeable_inventory():
    out = tas.select_conversion(_state(), _markets())
    assert out['action'] == 'CONVERSION'
    # Threshold 6 converts bits (1, 2); threshold 5 would also convert bit
    # 0 but creates fewer mergeable shares.  The rule chooses the threshold
    # maximizing immediate mergeable inventory, not a fixed k=2.
    assert out['bits'] == (1, 2)
    assert out['amount'] == pytest.approx(6.0)
    assert out['mergeable_shares'] == pytest.approx(9.0)


def test_select_conversion_can_choose_three_eligible_bits():
    markets = [
        {'idx': 0, 'conditionId': 'a'},
        {'idx': 1, 'conditionId': 'b'},
        {'idx': 2, 'conditionId': 'c'},
        {'idx': 3, 'conditionId': 'd'},
    ]
    state = {
        'yes': {'a': 0.0, 'b': 0.0, 'c': 0.0, 'd': 5.0},
        'no': {'a': 5.0, 'b': 5.0, 'c': 5.0, 'd': 4.0},
    }
    out = tas.select_conversion(state, markets)
    assert out['bits'] == (0, 1, 2)
    assert out['amount'] == pytest.approx(5.0)
    assert out['mergeable_shares'] == pytest.approx(4.0)


def test_apply_conversion_burns_selected_no_and_mints_complement_yes():
    state = {'yes': {'a': 0.0, 'b': 0.0, 'c': 0.0},
             'no': {'a': 5.0, 'b': 10.0, 'c': 0.0}}
    markets = [
        {'idx': 0, 'conditionId': 'a'},
        {'idx': 1, 'conditionId': 'b'},
        {'idx': 2, 'conditionId': 'c'},
    ]
    tas.apply_action(state, {
        'action': 'CONVERSION', 'bits': (0, 1), 'amount': 5.0,
    }, markets)
    assert state['no']['a'] == pytest.approx(0.0)
    assert state['no']['b'] == pytest.approx(5.0)
    assert state['yes']['c'] == pytest.approx(5.0)


def test_dedupe_actions_keeps_one_copy_of_same_api_row():
    rows = [
        {'type': 'TRADE', 'timestamp': 10, 'transactionHash': '0x1',
         'conditionId': 'a', 'asset': 'y', 'side': 'BUY', 'size': 5,
         'usdcSize': 1, 'eventSlug': 'e', 'outcome': 'Yes',
         'outcomeIndex': 0},
        {'type': 'TRADE', 'timestamp': 10, 'transactionHash': '0x1',
         'conditionId': 'a', 'asset': 'y', 'side': 'BUY', 'size': 5,
         'usdcSize': 1, 'eventSlug': 'e', 'outcome': 'Yes',
         'outcomeIndex': 0},
    ]
    assert len(tas.dedupe_actions(rows)) == 1


def test_normalize_action_maps_buy_side_and_conversion_bits():
    buy = tas.normalize_action({
        'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
        'conditionId': 'a', 'size': 5, 'price': .8, 'timestamp': 10,
        'transactionHash': '0x1',
    })
    assert buy['action'] == 'BUY_NO'
    assert buy['condition'] == 'a'
    assert buy['size'] == pytest.approx(5.0)

    conv = tas.normalize_action({
        'type': 'CONVERSION', 'timestamp': 20,
        'transactionHash': '0x2',
    }, conversion={'bits': [1, 2], 'amount': 7.0})
    assert conv['action'] == 'CONVERSION'
    assert conv['bits'] == (1, 2)
    assert conv['amount'] == pytest.approx(7.0)


def test_analyze_event_replays_merge_and_tracks_inventory_path():
    markets = [
        {'idx': 0, 'conditionId': 'a'},
        {'idx': 1, 'conditionId': 'b'},
    ]
    actions = [
        tas.normalize_action({'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
                              'conditionId': 'a', 'size': 5, 'price': .8,
                              'timestamp': 10, 'transactionHash': '0x1'}),
        tas.normalize_action({'type': 'TRADE', 'side': 'BUY', 'outcome': 'Yes',
                              'conditionId': 'a', 'size': 5, 'price': .2,
                              'timestamp': 20, 'transactionHash': '0x2'}),
        tas.normalize_action({'type': 'MERGE', 'conditionId': 'a', 'size': 5,
                              'timestamp': 30, 'transactionHash': '0x3'}),
    ]
    result = tas.analyze_event(
        'event', actions, markets, ledger_event={
            'balances': {'yes': {}, 'no': {}},
        }, split='train')
    assert result['inventory_reconciled'] is True
    assert result['merge_actions'] == 1
    assert result['merge_exact'] == 1
    assert result['endogenous_action_accuracy'] == pytest.approx(1.0)
    assert result['inventory_path_cosine'] == pytest.approx(1.0)


def _write_jsonl(path, rows):
    path.write_text(''.join(__import__('json').dumps(row) + '\n' for row in rows),
                    encoding='utf-8')


def test_run_writes_conditional_action_replay_artifacts(tmp_path):
    event = 'highest-temperature-in-testcity-on-october-14-2026'
    ledger = tmp_path / 'ledger.jsonl'
    _write_jsonl(ledger, [{
        'event': event, 'inventoryComplete': True,
        'markets': [
            {'idx': 0, 'conditionId': 'a', 'title': '0'},
            {'idx': 1, 'conditionId': 'b', 'title': '1'},
            {'idx': 2, 'conditionId': 'c', 'title': '2'},
            {'idx': 3, 'conditionId': 'd', 'title': '3'},
        ],
        'balances': {'yes': {'d': 1.0}, 'no': {}},
    }])
    activity = tmp_path / 'activity.jsonl'
    common = {'proxyWallet': tas.TARGET_WALLET, 'eventSlug': event}
    _write_jsonl(activity, [
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
         'conditionId': 'a', 'size': 5, 'price': .8, 'timestamp': 10,
         'transactionHash': '0x1'},
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
         'conditionId': 'b', 'size': 5, 'price': .8, 'timestamp': 20,
         'transactionHash': '0x2'},
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
         'conditionId': 'c', 'size': 5, 'price': .8, 'timestamp': 25,
         'transactionHash': '0x3'},
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
         'conditionId': 'd', 'size': 4, 'price': .8, 'timestamp': 26,
         'transactionHash': '0x3d'},
        {**common, 'type': 'CONVERSION', 'timestamp': 30,
         'transactionHash': '0x4'},
        {**common, 'type': 'MERGE', 'conditionId': 'd', 'size': 4,
         'timestamp': 40, 'transactionHash': '0x5'},
    ])
    conversions = tmp_path / 'conversions.jsonl'
    _write_jsonl(conversions, [{
        'event': event, 'ts': 30, 'tx': '0x4', 'bits': [0, 1, 2],
        'amount': 5.0, 'labelsComplete': True, 'metadataComplete': True,
    }])
    out = tmp_path / 'out'
    result = tas.run(
        activity_paths=[activity],
        ledger_path=ledger,
        conversions_path=conversions,
        start_date='2026-10-14',
        end_date='2026-10-14',
        output_dir=out,
        train_end='2026-10-14',
    )
    assert result['kind'] == 'target_action_sequence_conditional_replay'
    assert result['status'] == 'EXPLORATORY_NOT_PREREGISTERED'
    assert result['events']['evaluable'] == 1
    assert result['events']['inventory_reconciled'] == 1
    assert result['conversion']['bits_accuracy'] == pytest.approx(1.0)
    assert result['merge']['exact_accuracy'] == pytest.approx(1.0)
    assert (out / 'result.json').exists()
    assert (out / 'README.md').exists()


def test_bootstrap_ci_is_deterministic_and_ordered():
    left = tas.bootstrap_ci([0, 1, 1, 1], n=200, seed=7)
    right = tas.bootstrap_ci([0, 1, 1, 1], n=200, seed=7)
    assert left == right
    assert left[0] <= left[1]


def test_load_actions_orders_same_second_rows_by_chain_position(tmp_path):
    event = 'highest-temperature-in-testcity-on-november-25-2026'
    common = {
        'proxyWallet': tas.TARGET_WALLET,
        'eventSlug': event,
        'timestamp': 100,
        'conditionId': 'a',
    }
    activity = tmp_path / 'activity.jsonl'
    _write_jsonl(activity, [
        {**common, 'type': 'MERGE', 'size': 5,
         'transactionHash': '0x' + '00' * 32,
         '_chainBlockNumber': 30, '_chainTransactionIndex': 2},
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'Yes',
         'size': 5, 'price': .4, 'transactionHash': '0x' + 'ff' * 32,
         '_chainBlockNumber': 10, '_chainTransactionIndex': 0},
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
         'size': 5, 'price': .6, 'transactionHash': '0x' + 'ee' * 32,
         '_chainBlockNumber': 20, '_chainTransactionIndex': 0},
    ])

    actions = tas.load_actions([activity], [event], {})[event]

    assert [row['action'] for row in actions] == ['BUY_YES', 'BUY_NO', 'MERGE']
