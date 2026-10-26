#!/usr/bin/env python3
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


def main():
    test_parse_array_accepts_gamma_json_strings()
    test_compact_market_keeps_resolution_evidence()
    print('gamma market evidence tests: OK')


if __name__ == '__main__':
    main()
