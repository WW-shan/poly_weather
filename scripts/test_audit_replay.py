#!/usr/bin/env python3
"""Regression tests for the independent replay accounting audit."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_replay as ar
import pair_shadow_replay as psr


def _payload():
    start = '2026-10-14T12:00:00Z'
    end = '2026-10-15T12:00:00Z'
    ts = psr.epoch(start) + 1
    fills = [
        dict(cond='c', leg='yes', price=0.40, size=10.0, print_ts=ts,
             ts=ts, asset='Y', wallet='w', side='SELL'),
        dict(cond='c', leg='no', price=0.50, size=10.0, print_ts=ts + 1,
             ts=ts + 1, asset='N', wallet='w', side='SELL'),
    ]
    summary = dict(
        fills=2, buy_sh=20.0, buy_cost=9.0, merged=10.0, merge_pnl=1.0,
        merge_cost=9.0, settle_pnl=0.0, realized_total=1.0,
        residual_sh=0.0, residual_cost=0.0, settled_cost=0.0,
        unresolved_cost=0.0, max_inv=4.0, max_event_inv=4.0,
        positions=1, settle_yes_pnl=0.0, settle_no_pnl=0.0,
        mark_pnl=0.0, total=1.0)
    return dict(name='x', start=start, end=end, config={},
                summary=summary, fills=fills, settled={})


def test_audit_rebuilds_a_clean_merge(tmp_path):
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(_payload()))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert result['errors'] == [], result


def test_audit_catches_a_summary_mismatch(tmp_path):
    payload = _payload()
    payload['summary']['buy_sh'] = 999
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('buy_sh' in err for err in result['errors']), result


def test_audit_matches_maker_fill_to_tape_print(tmp_path):
    payload = _payload()
    ts = payload['fills'][0]['print_ts']
    ts2 = payload['fills'][1]['print_ts']
    idx = {
        (round(ts, 9), 'Y'): [dict(ts=ts, asset='Y', wallet='w',
                                   side='SELL', price=0.40)],
        (round(ts2, 9), 'N'): [dict(ts=ts2, asset='N', wallet='w',
                                    side='SELL', price=0.50)],
    }
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, print_index=idx)
    assert result['errors'] == [], result
    assert ar.audit_file(str(p), amap={}, event_of={}, print_index={})[
        'errors']


def test_audit_rejects_maker_cross_and_off_tick(tmp_path):
    payload = _payload()
    fill = payload['fills'][0]
    fill.update(cause='maker', tick=0.001, quote_ask=0.40,
                quote_book_ts=fill['print_ts'], print_price=0.40,
                print_side='SELL')
    ts = fill['print_ts']
    idx = {(round(ts, 9), 'Y'): [dict(ts=ts, asset='Y', wallet='w',
                                      side='SELL', price=0.40)]}
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, print_index=idx)
    assert any('crosses quote ask' in e for e in result['errors']), result
    fill['quote_ask'] = 0.41
    fill['price'] = 0.4005
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, print_index=idx)
    assert any('off-tick' in e for e in result['errors']), result


if __name__ == '__main__':
    test_audit_rebuilds_a_clean_merge(__import__('pathlib').Path('/tmp'))
    print('audit replay merge                            : OK')
