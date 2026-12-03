import json

import target_inventory_context as tic


MARKETS = [
    {'idx': 0, 'title': 'low', 'conditionId': '0x' + '00' * 32},
    {'idx': 1, 'title': 'high', 'conditionId': '0x' + '11' * 32},
]
META = {
    'slug': 'event-a',
    'title': 'Event A',
    'negRiskMarketID': '0x' + 'ff' * 32,
    'markets': MARKETS,
}
COND = MARKETS[0]['conditionId']


def _signal(ts=10, tx='0xsig', cond=COND):
    return {
        'event': 'event-a',
        'cond': cond,
        'side': 'yes',
        'signal_ts': ts,
        'signal_price': 0.1,
        'target_size': 5,
        'tx': tx,
    }


def _trade(ts=5, tx='0xa', side='BUY', outcome='Yes', cond=COND, size=5):
    return {
        'timestamp': ts,
        'type': 'TRADE',
        'transactionHash': tx,
        'conditionId': cond,
        'side': side,
        'outcome': outcome,
        'size': size,
        'usdcSize': size * 0.1,
    }


def _replay(rows, signals, opening=None, tx_positions=None):
    return tic.replay_event_contexts(
        'event-a', rows, {}, META, signals,
        opening=opening or {}, opening_complete=True,
        tx_positions=tx_positions or {},
    )


def test_first_leg_is_no_observed_inventory():
    snaps, summary = _replay([], [_signal()])
    assert snaps[0]['inventory_context'] == 'NO_OBSERVED_INVENTORY'
    assert summary['inventoryComplete'] is True


def test_prior_yes_buy_is_add_on_context():
    snaps, _ = _replay([_trade(outcome='Yes')], [_signal()])
    assert snaps[0]['prior_yes'] == 5
    assert snaps[0]['inventory_context'] == 'PRIOR_YES_ONLY'


def test_prior_no_buy_is_completion_context():
    snaps, _ = _replay([_trade(outcome='No')], [_signal()])
    assert snaps[0]['prior_no'] == 5
    assert snaps[0]['inventory_context'] == 'PRIOR_NO_ONLY'


def test_both_sides_are_not_called_completion():
    rows = [_trade(outcome='Yes'), _trade(tx='0xb', outcome='No')]
    # Different tx at the same second is order-ambiguous, so use distinct seconds.
    rows[1]['timestamp'] = 6
    snaps, _ = _replay(rows, [_signal()])
    assert snaps[0]['inventory_context'] == 'BOTH_SIDES'


def test_opening_inventory_is_seeded():
    snaps, _ = _replay([], [_signal()], opening={COND: {'yes': 0, 'no': 7}})
    assert snaps[0]['opening_no'] == 7
    assert snaps[0]['inventory_context'] == 'PRIOR_NO_ONLY'


def test_same_second_other_transaction_is_ambiguous():
    row = _trade(ts=10, tx='0xother', outcome='No')
    snaps, _ = _replay([row], [_signal(ts=10)])
    assert snaps[0]['same_ts_other_count'] == 1
    assert snaps[0]['inventory_context'] == 'AMBIGUOUS_AT_SIGNAL'


def test_own_transaction_at_signal_time_is_not_prior_inventory():
    row = _trade(ts=10, tx='0xsig', outcome='Yes')
    snaps, _ = _replay([row], [_signal(ts=10, tx='0xsig')])
    assert snaps[0]['same_ts_other_count'] == 0
    assert snaps[0]['same_tx_other_count'] == 0
    assert snaps[0]['inventory_context'] == 'NO_OBSERVED_INVENTORY'


def test_multiple_buy_rows_in_own_tx_are_not_prior_or_ambiguous():
    rows = [
        _trade(ts=10, tx='0xsig', outcome='Yes'),
        _trade(ts=10, tx='0xsig', outcome='No', cond=MARKETS[1]['conditionId']),
    ]
    snaps, _ = _replay(rows, [_signal(ts=10, tx='0xsig')])
    assert snaps[0]['same_tx_other_count'] == 1
    assert snaps[0]['same_tx_inventory_changing'] is False
    assert snaps[0]['inventory_context'] == 'NO_OBSERVED_INVENTORY'


def test_mixed_same_tx_rows_are_ambiguous():
    rows = [
        _trade(ts=10, tx='0xsig', outcome='No'),
        {'timestamp': 10, 'type': 'REDEEM', 'transactionHash': '0xsig',
         'conditionId': COND, 'outcome': 'No', 'size': 1, 'usdcSize': 1},
    ]
    snaps, _ = _replay(rows, [_signal(ts=10, tx='0xsig')],
                       opening={COND: {'yes': 0, 'no': 5}})
    assert snaps[0]['same_tx_inventory_changing'] is True
    assert snaps[0]['inventory_context'] == 'AMBIGUOUS_AT_SIGNAL'


def test_pure_buy_group_is_additive_not_order_ambiguous():
    rows = [
        _trade(ts=5, tx='0xa', outcome='Yes'),
        _trade(ts=5, tx='0xb', outcome='No'),
    ]
    snaps, summary = _replay(rows, [_signal(ts=10)])
    assert snaps[0]['history_order_ambiguous'] is False
    assert snaps[0]['inventory_context'] == 'BOTH_SIDES'
    assert summary['inventoryComplete'] is True


def test_buy_and_merge_group_is_order_ambiguous():
    rows = [
        _trade(ts=5, tx='0xa', outcome='Yes'),
        {'timestamp': 5, 'type': 'MERGE', 'transactionHash': '0xb',
         'conditionId': COND, 'size': 1, 'usdcSize': 1},
    ]
    snaps, summary = _replay(rows, [_signal(ts=10)])
    assert snaps[0]['history_order_ambiguous'] is True
    assert snaps[0]['inventory_context'] == 'INCOMPLETE_LEDGER'
    assert summary['inventoryComplete'] is False


def test_attribution_uses_full_fill_request_indices():
    signals = [
        {'event': 'e', 'inventory_context': 'A', 'book': {}},
        {'event': 'e', 'inventory_context': 'B', 'book': {}},
    ]
    results = [{
        'event': 'e',
        'fills_detail': [
            {'request_index': 0, 'cond': 'c1', 'size': 5, 'price': 0.1,
             'payout_unit': 1.0, 'outcome_yes': True},
            {'request_index': 1, 'cond': 'c2', 'size': 2, 'price': 0.2,
             'payout_unit': 0.0, 'outcome_yes': False},
        ],
    }]
    stats = tic.attribute_by_label(
        signals, results, label_key='inventory_context', fee_per_share=0.0)
    assert stats['A']['fills'] == 1
    assert stats['A']['net_worst'] == 4.5
    assert stats['B']['fills'] == 1
    assert stats['B']['net_worst'] == -0.4
    assert stats['A']['net_worst'] + stats['B']['net_worst'] == 4.1
    assert stats['A']['verdict'] == 'DATA_BLOCKED'


def test_metadata_audit_records_idx_drift_but_requires_condition_coverage():
    stage = {
        'e': {
            'slug': 'e', 'title': 'e', 'negRiskMarketID': '',
            'markets': [
                {'idx': 0, 'title': 'low', 'conditionId': '0x' + '00' * 32},
                {'idx': 1, 'title': 'high', 'conditionId': '0x' + '11' * 32},
            ],
        }
    }
    gamma = {
        'e': {
            'slug': 'e', 'title': 'e', 'negRiskMarketID': '0x' + 'ff' * 32,
            'markets': [
                {'idx': 0, 'title': 'new', 'conditionId': '0x' + '22' * 32},
                {'idx': 1, 'title': 'low', 'conditionId': '0x' + '00' * 32},
                {'idx': 2, 'title': 'high', 'conditionId': '0x' + '11' * 32},
            ],
        }
    }
    activity = [{
        'eventSlug': 'e', 'type': 'TRADE',
        'conditionId': '0x' + '00' * 32,
        'proxyWallet': tic.TARGET,
    }]
    audit = tic.build_metadata_audit(stage, gamma, activity)
    assert audit['stage_idx_mismatch']
    assert audit['stage_condition_missing_from_gamma'] == []
    assert audit['all_checks_pass'] is True


def test_capture_tx_positions_reuses_seed_and_persists(tmp_path, monkeypatch):
    seed = tmp_path / 'seed.jsonl'
    seed.write_text(json.dumps({
        'hash': '0x' + 'aa' * 32,
        'blockNumber': '0x10',
        'transactionIndex': '0x1',
    }) + '\n')
    out = tmp_path / 'positions.jsonl'
    fetched = {
        '0x' + 'bb' * 32: {
            'hash': '0x' + 'bb' * 32,
            'blockNumber': '0x11',
            'transactionIndex': '0x2',
        }
    }
    calls = []

    def fake_batch(hashes, **kwargs):
        calls.append(list(hashes))
        return fetched

    monkeypatch.setattr(tic.tc, 'batch_tx_inputs', fake_batch)
    positions, missing = tic.capture_tx_positions(
        ['0x' + 'aa' * 32, '0x' + 'bb' * 32],
        raw_output=out,
        seed_paths=[seed],
        chunk=10,
    )
    assert positions == {
        '0x' + 'aa' * 32: (16, 1),
        '0x' + 'bb' * 32: (17, 2),
    }
    assert missing == []
    assert calls == [['0x' + 'bb' * 32]]
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert rows[0]['hash'] == '0x' + 'bb' * 32


def test_chain_order_applies_prior_same_second_trade_only():
    rows = [_trade(ts=10, tx='0xa', outcome='No')]
    snaps, _ = _replay(
        rows, [_signal(ts=10, tx='0xsig')],
        tx_positions={'0xa': (100, 1), '0xsig': (100, 2)},
    )
    assert snaps[0]['same_ts_prior_count'] == 1
    assert snaps[0]['same_ts_unknown_count'] == 0
    assert snaps[0]['inventory_context'] == 'PRIOR_NO_ONLY'


def test_chain_order_does_not_apply_future_same_second_trade():
    rows = [_trade(ts=10, tx='0xa', outcome='No')]
    snaps, _ = _replay(
        rows, [_signal(ts=10, tx='0xsig')],
        tx_positions={'0xa': (100, 3), '0xsig': (100, 2)},
    )
    assert snaps[0]['same_ts_future_count'] == 1
    assert snaps[0]['same_ts_unknown_count'] == 0
    assert snaps[0]['inventory_context'] == 'NO_OBSERVED_INVENTORY'


def test_chain_order_missing_position_marks_same_second_ambiguous():
    rows = [_trade(ts=10, tx='0xa', outcome='No')]
    snaps, _ = _replay(
        rows, [_signal(ts=10, tx='0xsig')],
        tx_positions={'0xsig': (100, 2)},
    )
    assert snaps[0]['same_ts_unknown_count'] == 1
    assert snaps[0]['inventory_context'] == 'AMBIGUOUS_AT_SIGNAL'


def test_required_chain_hashes_skips_pure_buy_but_includes_signal_time_group():
    rows = [
        _trade(ts=5, tx='0xa', outcome='Yes'),
        _trade(ts=5, tx='0xb', outcome='No'),
        _trade(ts=10, tx='0xc', outcome='Yes'),
    ]
    signals = [_signal(ts=10, tx='0xsig')]
    assert tic.required_chain_hashes(rows, signals) == ['0xc', '0xsig']


def test_required_chain_hashes_includes_mixed_group():
    rows = [
        _trade(ts=5, tx='0xa', outcome='Yes'),
        {'timestamp': 5, 'type': 'MERGE', 'transactionHash': '0xb',
         'conditionId': COND, 'size': 1, 'usdcSize': 1},
    ]
    assert tic.required_chain_hashes(rows, []) == ['0xa', '0xb']
