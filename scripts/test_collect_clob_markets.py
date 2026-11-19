import json

import pytest

import collect_clob_markets as ccm


def test_load_condition_ids_uses_unique_trade_conditions(tmp_path):
    path = tmp_path / 'activity.jsonl'
    path.write_text(''.join(json.dumps(row) + '\n' for row in [
        {'type': 'TRADE', 'conditionId': '0xAA'},
        {'type': 'TRADE', 'conditionId': '0xaa'},
        {'type': 'REDEEM', 'conditionId': '0xbb'},
        {'type': 'TRADE', 'conditionId': '0xcc'},
    ]))

    assert ccm.load_condition_ids([path]) == ['0xaa', '0xcc']


def test_collect_markets_is_complete_only_when_every_market_matches():
    def fetch(condition):
        return {'condition_id': condition, 'closed': True,
                'tokens': [{'token_id': 'yes', 'winner': True}]}

    rows, receipt = ccm.collect_markets(
        ['0xaa', '0xbb'], fetch, workers=2, retries=1)

    assert [row['condition_id'] for row in rows] == ['0xaa', '0xbb']
    assert receipt['complete'] is True
    assert receipt['ok_count'] == 2
    assert receipt['failed_count'] == 0


def test_collect_markets_records_failure_and_is_incomplete():
    def fetch(condition):
        if condition == '0xbb':
            raise RuntimeError('boom')
        return {'condition_id': condition}

    rows, receipt = ccm.collect_markets(
        ['0xaa', '0xbb'], fetch, workers=1, retries=1, sleep_fn=lambda _: None)

    assert rows[0]['ok'] is True
    assert rows[1]['ok'] is False
    assert receipt['complete'] is False
    assert receipt['failed_count'] == 1


def test_publish_market_file_keeps_failed_run_partial(tmp_path):
    out = tmp_path / 'markets.jsonl'
    receipt_path = tmp_path / 'markets.receipt.json'
    rows = [{'condition_id': '0xaa', 'ok': False, 'error': 'boom'}]
    receipt = {'complete': False, 'row_count': 1, 'failed_count': 1}

    data_path, written = ccm.publish(out, receipt_path, rows, receipt)

    assert data_path.endswith('.partial')
    assert not out.exists()
    assert not receipt_path.exists()
    assert (tmp_path / 'markets.receipt.json.partial').exists()
    assert written['published'] is False


def test_collect_markets_rejects_empty_condition_list():
    with pytest.raises(ValueError, match='condition'):
        ccm.collect_markets([], lambda _: {}, workers=1, retries=1)
