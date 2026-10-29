#!/usr/bin/env python3
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_gamma_markets as fgm


def test_parse_array_accepts_gamma_json_strings():
    assert fgm.parse_array('["Yes", "No"]', 'outcomes') == ['Yes', 'No']
    assert fgm.parse_array(['0', '1'], 'outcomePrices') == ['0', '1']
    try:
        fgm.parse_array('not-json', 'outcomes')
    except ValueError:
        pass
    else:
        raise AssertionError('invalid outcomes were accepted')


def test_compact_market_keeps_resolution_evidence():
    row = dict(
        conditionId='0xABC', slug='x', closed=True,
        closedTime='2026-10-26 06:12:51.825762+00',
        endDate='2026-10-25T12:00:00Z',
        outcomes='["Yes", "No"]', outcomePrices='["0", "1"]',
        umaResolutionStatus='resolved')
    got = fgm.compact_market(row)
    assert got['condition_id'] == '0xabc'
    assert got['outcomes'] == ['Yes', 'No']
    assert got['outcome_prices'] == ['0', '1']
    assert got['closed'] is True


def test_fetch_batch_isolates_malformed_market_rows(monkeypatch):
    payload = [
        {
            'conditionId': 'valid', 'slug': 'v', 'closed': True,
            'closedTime': '2026-10-01T00:00:00Z', 'endDate': '2026-10-01T00:00:00Z',
            'outcomes': json.dumps(['Yes', 'No']),
            'outcomePrices': json.dumps(['1', '0']),
        },
        {'conditionId': 'bad', 'outcomes': 'not-json', 'outcomePrices': 'not-json'},
    ]

    class Resp:
        stdout = json.dumps(payload)
        returncode = 0

    monkeypatch.setattr(fgm.subprocess, 'run', lambda *a, **k: Resp())
    got, missing, error = fgm.fetch_batch(['valid', 'bad'])
    assert 'valid' in got
    assert missing == ['bad']
    assert error == 'invalid_market'


def main():
    test_parse_array_accepts_gamma_json_strings()
    test_compact_market_keeps_resolution_evidence()
    print('gamma market evidence tests: OK')


if __name__ == '__main__':
    main()
