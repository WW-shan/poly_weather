#!/usr/bin/env python3
"""Regression tests for the independent replay accounting audit."""
import copy
import datetime as dt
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
             ts=ts, asset='Y', wallet='w', side='SELL', cause='maker',
             tick=0.001, quote_book_ts=ts, quote_bid=0.40,
             quote_ask=0.41, quote_age=0.0, print_price=0.40,
             print_side='SELL'),
        dict(cond='c', leg='no', price=0.50, size=10.0, print_ts=ts + 1,
             ts=ts + 1, asset='N', wallet='w', side='SELL', cause='maker',
             tick=0.001, quote_book_ts=ts + 1, quote_bid=0.50,
             quote_ask=0.51, quote_age=0.0, print_price=0.50,
             print_side='SELL'),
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


def _cycle_payload():
    payload = _payload()
    start_ts = psr.epoch(payload['start'])
    for fill in payload['fills']:
        fill['cycle_ts'] = start_ts
        fill['quote_book_ts'] = start_ts
        fill['quote_age'] = float(fill['print_ts'] - start_ts)
    payload['summary']['max_inv'] = 9.0
    payload['summary']['max_event_inv'] = 9.0
    payload['config'] = dict(cycle=30, book_age=300)
    return payload


def test_audit_requires_cycle_provenance(tmp_path):
    payload = _cycle_payload()
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert result['errors'] == [], result
    payload['fills'][0].pop('cycle_ts')
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('lacks cycle_ts' in e for e in result['errors']), result


def test_audit_rejects_stale_quote_at_cycle_start(tmp_path):
    payload = _cycle_payload()
    start_ts = psr.epoch(payload['start'])
    payload['fills'][0]['quote_book_ts'] = start_ts - 301
    payload['fills'][0]['quote_age'] = 302.0
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('stale at cycle start' in e for e in result['errors']), result


def test_audit_merges_completion_before_next_maker_fill(tmp_path):
    """A completed pair must be merged before the next maker fill is checked."""
    start = '2026-10-14T12:00:00Z'
    end = '2026-10-15T12:00:00Z'
    t0 = psr.epoch(start)
    t1 = t0 + 30
    fills = [
        dict(cond='c', leg='no', price=0.70, size=10.0, print_ts=t0 + 1,
             ts=t0 + 1, cycle_ts=t0, asset='N', wallet='w', side='SELL',
             cause='maker', tick=0.01, quote_book_ts=t0, quote_bid=0.70,
             quote_ask=0.72, quote_age=1.0, print_price=0.70,
             print_side='SELL'),
        dict(cond='c', leg='yes', price=0.24, size=10.0, ts=t1,
             cycle_ts=t1, asset='Y', wallet='completion', side='BUY',
             cause='completion', tick=0.01, quote_book_ts=t1,
             quote_bid=0.22, quote_ask=0.24, quote_age=0.0),
        dict(cond='c', leg='no', price=0.76, size=10.0, print_ts=t1 + 1,
             ts=t1 + 1, cycle_ts=t1, asset='N', wallet='w', side='SELL',
             cause='maker', tick=0.01, quote_book_ts=t1, quote_bid=0.76,
             quote_ask=0.78, quote_age=1.0, print_price=0.76,
             print_side='SELL'),
    ]
    summary = dict(
        fills=3, buy_sh=30.0, buy_cost=17.0, merged=10.0, merge_pnl=0.6,
        merge_cost=9.4, settle_pnl=0.0, realized_total=0.6,
        residual_sh=10.0, residual_cost=7.6, settled_cost=0.0,
        unresolved_cost=7.6, max_inv=9.4, max_event_inv=9.4,
        positions=1, settle_yes_pnl=0.0, settle_no_pnl=0.0,
        mark_pnl=0.0, total=0.6)
    payload = dict(name='completion', start=start, end=end,
                   config=dict(cycle=30, book_age=300, pair_cap=0.98,
                               exposure=7500.0, max_event=500.0),
                   summary=summary, fills=fills, settled={})
    p = tmp_path / 'completion.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert result['errors'] == [], result


def test_audit_rejects_cost_closure_break(tmp_path):
    payload = _payload()
    payload['summary']['residual_cost'] = 1.0
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('buy_cost != merge' in e for e in result['errors']), result


def test_audit_uses_config_caps(tmp_path):
    payload = _payload()
    payload['config'] = dict(exposure=10.0, max_event=5.0)
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert result['errors'] == [], result
    payload['summary']['max_inv'] = 11.0
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('config exposure' in e for e in result['errors']), result
    payload['summary']['max_inv'] = 4.0
    payload['summary']['max_event_inv'] = 6.0
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('config max_event' in e for e in result['errors']), result


def test_audit_checks_effective_shared_limits(tmp_path):
    payload = _payload()
    payload['config'] = dict(exposure=7500.0, max_event=500.0,
                             max_quotes=300, sleeve_priority='low-q')
    payload['effective_config'] = dict(
        q=dict(max_exposure=7500.0, max_event_exposure=500.0,
               max_quotes=300),
        low=dict(max_exposure=7500.0, max_event_exposure=500.0,
                 max_quotes=300),
        combined=dict(max_exposure=7500.0, max_event_exposure=500.0,
                      max_quotes=300),
        priority=['low', 'q'])
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert result['errors'] == [], result
    payload['effective_config']['combined']['max_quotes'] = 250
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('effective combined.max_quotes' in e
               for e in result['errors']), result


def test_audit_accepts_yes_sleeve_appended_priority(tmp_path):
    payload = _payload()
    payload['config'] = dict(exposure=7500.0, max_event=500.0,
                             max_quotes=300, sleeve_priority='low-q',
                             yes_sleeve=True)
    payload['effective_config'] = dict(
        q=dict(max_exposure=7500.0, max_event_exposure=500.0,
               max_quotes=300),
        low=dict(max_exposure=7500.0, max_event_exposure=500.0,
                 max_quotes=300),
        yes=dict(max_exposure=7500.0, max_event_exposure=500.0,
                 max_quotes=300),
        combined=dict(max_exposure=7500.0, max_event_exposure=500.0,
                      max_quotes=300),
        priority=['low', 'q', 'yes'])
    p = tmp_path / 'yes-replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert result['errors'] == [], result


def test_audit_ignores_yes_config_when_sleeve_disabled(tmp_path):
    payload = _payload()
    payload['config'] = dict(exposure=7500.0, max_event=500.0,
                             max_quotes=300, sleeve_priority='low-q')
    payload['effective_config'] = dict(
        q=dict(max_exposure=7500.0, max_event_exposure=500.0,
               max_quotes=300),
        low=dict(max_exposure=7500.0, max_event_exposure=500.0,
                 max_quotes=300),
        yes=dict(max_exposure=7500.0, max_event_exposure=500.0,
                 max_quotes=300, enabled=False),
        combined=dict(max_exposure=7500.0, max_event_exposure=500.0,
                      max_quotes=300),
        priority=['low', 'q'])
    p = tmp_path / 'yes-disabled.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert result['errors'] == [], result


def test_audit_validates_settled_winners():
    cache = {'c': {'yes': True, 'no': False}}
    assert ar.validate_settled_winners({'c': {'yes': True, 'no': False}}, cache) == []
    errs = ar.validate_settled_winners({'c': {'yes': False, 'no': True}}, cache)
    assert any('winner mismatch' in e for e in errs), errs
    errs = ar.validate_settled_winners(
        {'c': {'yes': False, 'no': False}},
        {'c': {'yes': False, 'no': False}})
    assert any('not definite' in e for e in errs), errs
    errs = ar.validate_settled_winners({'x': {'yes': True, 'no': False}}, cache)
    assert any('missing from settlement cache' in e for e in errs), errs


def test_audit_rejects_non_causal_fill_tick():
    hist = {'c': [(1000.0, 0.001), (1030.0, 0.01)]}
    fill = dict(cond='c', cause='maker', tick=0.001, print_ts=1029.0)
    assert ar.causal_tick_error(fill, hist) is None
    # A quote-book tick may differ from the universe tick during a migration;
    # the explicit universe_tick is the causal signal, while tick prices the
    # actual order.
    fill.update(tick=0.01, universe_tick=0.001, cycle_ts=1029.0)
    assert ar.causal_tick_error(fill, hist) is None
    fill['print_ts'] = 1030.0
    fill['tick'] = 0.001
    fill.pop('universe_tick', None)
    fill.pop('cycle_ts', None)
    err = ar.causal_tick_error(fill, hist)
    assert err and 'tick' in err, err
    # A completion is a taker fill, but its tick metadata must still be the
    # causal tick at its cycle (otherwise the fill log is internally stale).
    fill['cause'] = 'completion'
    err = ar.causal_tick_error(fill, hist)
    assert err and 'tick' in err, err
    fill['tick'] = 0.01
    assert ar.causal_tick_error(fill, hist) is None
    assert ar.causal_tick_error(dict(cond='x', cause='maker'), hist) is None


def test_audit_catches_a_summary_mismatch(tmp_path):
    payload = _payload()
    payload['summary']['buy_sh'] = 999
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('buy_sh' in err for err in result['errors']), result


def test_audit_reconciles_cash(tmp_path):
    payload = _payload()
    payload['config'] = dict(exposure=100.0)
    payload['summary']['cash'] = 101.0
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert result['errors'] == [], result
    assert result['rebuilt']['cash'] == 101.0, result
    payload['summary']['cash'] = 100.5
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('cash:' in err for err in result['errors']), result

    payload['summary']['cash'] = -1.0
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('cash is negative' in err for err in result['errors']), result


def test_replay_payload_filter_skips_aggregate_json(tmp_path):
    replay = tmp_path / 'replay.json'
    replay.write_text(json.dumps(_payload()))
    aggregate = tmp_path / 'summary.json'
    aggregate.write_text(json.dumps({'strict': {'total': 1.0}}))
    assert ar.is_replay_payload(str(replay))
    assert not ar.is_replay_payload(str(aggregate))


def test_audit_matches_maker_fill_to_tape_print(tmp_path):
    payload = _payload()
    ts = payload['fills'][0]['print_ts']
    ts2 = payload['fills'][1]['print_ts']
    idx = {
        (round(ts, 9), 'Y'): [dict(ts=ts, asset='Y', wallet='w',
                                   side='SELL', price=0.40, size=10.0)],
        (round(ts2, 9), 'N'): [dict(ts=ts2, asset='N', wallet='w',
                                    side='SELL', price=0.50, size=10.0)],
    }
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, print_index=idx)
    assert result['errors'] == [], result
    assert ar.audit_file(str(p), amap={}, event_of={}, print_index={})[
        'errors']


def test_audit_rejects_fill_above_tape_print_size(tmp_path):
    payload = _payload()
    fill = payload['fills'][0]
    fill['size'] = 11.0
    ts = fill['print_ts']
    idx = {(round(ts, 9), 'Y'): [dict(ts=ts, asset='Y', wallet='w',
                                      side='SELL', price=0.40, size=10.0)]}
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, print_index=idx)
    assert any('exceeds tape print size' in e for e in result['errors']), result


def test_audit_rejects_wrong_print_price(tmp_path):
    payload = _payload()
    fill = payload['fills'][0]
    ts = fill['print_ts']
    idx = {(round(ts, 9), 'Y'): [dict(ts=ts, asset='Y', wallet='w',
                                       side='SELL', price=0.39, size=10.0)]}
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, print_index=idx)
    assert any('print_price mismatch' in e for e in result['errors']), result
    fill['print_price'] = None
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, print_index=idx)
    assert any('lacks print_price' in e for e in result['errors']), result


def test_audit_scopes_print_price_to_fill_wallet(tmp_path):
    payload = _payload()
    fill = payload['fills'][0]
    ts = fill['print_ts']
    fill2 = payload['fills'][1]
    ts2 = fill2['print_ts']
    # Another wallet traded the same token at the same second at a better
    # price.  The fill belongs to wallet w and must be checked only against
    # w's sweep, matching shadow.py's sweep identity.
    idx = {(round(ts, 9), 'Y'): [
        dict(ts=ts, asset='Y', wallet='w', side='SELL', price=0.40, size=10.0),
        dict(ts=ts, asset='Y', wallet='other', side='SELL', price=0.39,
             size=6.0),
    ], (round(ts2, 9), 'N'): [
        dict(ts=ts2, asset='N', wallet='w', side='SELL', price=0.50,
             size=10.0),
    ]}
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, print_index=idx)
    assert result['errors'] == [], result


def test_audit_validates_sleeve_allocation(tmp_path):
    payload = _payload()
    fill = payload['fills'][0]
    fill['sleeves'] = ['q', 'low']
    fill['sleeve_alloc'] = {'q': 6.0, 'low': 4.0}
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert result['errors'] == [], result
    fill['sleeve_alloc'] = {'q': 6.0, 'low': 3.0}
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('sleeve_alloc sum mismatch' in e for e in result['errors']), result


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


def test_audit_rejects_stale_completion_quote(tmp_path):
    payload = _payload()
    ts = payload['fills'][0]['ts']
    payload['fills'] = [dict(
        cond='c', leg='no', price=0.55, size=10.0, ts=ts,
        cause='completion', quote_ask=0.55,
        quote_book_ts=ts - 1000.0, quote_age=1000.0)]
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('quote book too old' in e for e in result['errors']), result


def test_audit_requires_completion_quote_book(tmp_path):
    payload = _payload()
    ts = payload['fills'][0]['ts']
    payload['fills'] = [dict(
        cond='c', leg='no', price=0.55, size=10.0, ts=ts,
        cause='completion', quote_ask=0.55)]
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('lacks quote book ts' in e for e in result['errors']), result


def test_audit_completion_does_not_require_print_provenance(tmp_path):
    payload = _payload()
    ts = payload['fills'][0]['ts']
    payload['fills'] = [dict(
        cond='c', leg='no', price=0.55, size=10.0, ts=ts,
        cause='completion', asset='N', side='BUY', wallet='completion',
        quote_ask=0.55, quote_book_ts=ts, quote_age=0.0)]
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, print_index={})
    assert not any('print_ts' in e for e in result['errors']), result


def test_audit_completion_requires_asset_and_buy_side(tmp_path):
    payload = _payload()
    ts = payload['fills'][0]['ts']
    payload['fills'] = [dict(
        cond='c', leg='no', price=0.55, size=10.0, ts=ts,
        cause='completion', quote_ask=0.55, quote_book_ts=ts, quote_age=0.0)]
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('completion lacks asset' in e for e in result['errors']), result
    assert any('completion side must be BUY' in e for e in result['errors']), result


def test_audit_requires_maker_quote_book_and_bid(tmp_path):
    payload = _payload()
    fill = payload['fills'][0]
    fill.pop('quote_book_ts')
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('maker fill lacks quote_book_ts' in e
               for e in result['errors']), result

    payload = _payload()
    fill = payload['fills'][0]
    fill.pop('quote_bid')
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('maker fill lacks quote_bid' in e
               for e in result['errors']), result


def test_audit_rejects_fill_above_wallet_print_size(tmp_path):
    payload = _payload()
    fill = payload['fills'][0]
    ts = fill['print_ts']
    idx = {(round(ts, 9), 'Y'): [dict(ts=ts, asset='Y', wallet='w',
                                      side='SELL', price=0.40, size=5.0)]}
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, print_index=idx)
    assert any('exceeds wallet print size' in e for e in result['errors']), result


def test_audit_rejects_bad_quote_geometry_and_side(tmp_path):
    payload = _payload()
    fill = payload['fills'][0]
    fill['quote_bid'] = 0.42
    fill['quote_ask'] = 0.41
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('quote bid exceeds ask' in e for e in result['errors']), result

    payload = _payload()
    p.write_text(json.dumps(payload))
    result = ar.audit_file(
        str(p), amap={'Y': ('c', 'no')}, event_of={})
    assert any('print side/leg mismatch' in e for e in result['errors']), result


def _residual_payload(mark_pnl, stale_mark_pnl, mark_age, max_age=300):
    start = '2026-10-14T12:00:00Z'
    end = '2026-10-15T12:00:00Z'
    cutoff = psr.epoch(end)
    ts = psr.epoch(start) + 1
    fills = [
        dict(cond='c', leg='yes', price=0.40, size=10.0, print_ts=ts,
             ts=ts, asset='Y', wallet='w', side='SELL', cause='maker',
             tick=0.001, quote_book_ts=ts, quote_bid=0.40,
             quote_ask=0.41, quote_age=0.0, print_price=0.40,
             print_side='SELL'),
    ]
    mark_cost = 4.0
    stale_cost = mark_cost if stale_mark_pnl else 0.0
    fresh_cost = mark_cost if mark_pnl else 0.0
    summary = dict(
        fills=1, buy_sh=10.0, buy_cost=4.0, merged=0.0, merge_pnl=0.0,
        merge_cost=0.0, settle_pnl=0.0, realized_total=0.0,
        residual_sh=10.0, residual_cost=4.0, settled_cost=0.0,
        unresolved_cost=4.0, max_inv=4.0, max_event_inv=4.0,
        positions=1, settle_yes_pnl=0.0, settle_no_pnl=0.0,
        mark_pnl=mark_pnl, mark_cost=fresh_cost,
        mark_yes_pnl=mark_pnl, mark_no_pnl=0.0,
        stale_mark_pnl=stale_mark_pnl, stale_mark_cost=stale_cost,
        unknown_cost=0.0, total=mark_pnl,
        total_with_stale_marks=mark_pnl + stale_mark_pnl,
        mark_conditions=1 if mark_pnl else 0,
        stale_mark_conditions=1 if stale_mark_pnl else 0,
        unknown_conditions=0,
        mark_age_med=mark_age if mark_pnl else None,
        mark_age_max=mark_age if mark_pnl else None,
        stale_mark_age_med=mark_age if stale_mark_pnl else None,
        stale_mark_age_max=mark_age if stale_mark_pnl else None,
        mark_cutoff=cutoff, mark_max_age=max_age)
    book = dict(ts=cutoff - mark_age, cond='c',
                yes_bid=0.49, yes_ask=0.51, no_bid=0.49, no_ask=0.51)
    payload = dict(name='x', start=start, end=end,
                   config=dict(settle_cutoff=end, book_age=max_age,
                               mark_max_age=max_age),
                   summary=summary, fills=fills, settled={})
    return payload, book, {'c': cutoff + 3600}


def test_audit_rebuilds_fresh_mark(tmp_path):
    payload, book, end_of = _residual_payload(1.0, 0.0, 10)
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, end_of=end_of,
                           mark_books={'c': book})
    assert result['errors'] == [], result


def test_audit_keeps_stale_mark_out_of_headline(tmp_path):
    payload, book, end_of = _residual_payload(0.0, 1.0, 1000)
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, end_of=end_of,
                           mark_books={'c': book})
    assert result['errors'] == [], result


def test_load_mark_books_uses_latest_book_at_each_cutoff(tmp_path):
    p = tmp_path / 'books.jsonl'
    rows = [
        dict(ts=90, cond='c', yes_bid=0.10, yes_ask=0.12,
             no_bid=0.88, no_ask=0.90),
        dict(ts=100, cond='c', yes_bid=0.20, yes_ask=0.22,
             no_bid=0.78, no_ask=0.80),
        dict(ts=110, cond='c', yes_bid=0.30, yes_ask=0.32,
             no_bid=0.68, no_ask=0.70),
        dict(ts=200, cond='c', yes_bid=0.90, yes_ask=0.92,
             no_bid=0.08, no_ask=0.10),
    ]
    p.write_text('\n'.join(json.dumps(r) for r in rows) + '\n')
    out = ar.load_mark_books(str(p), {'c': {100, 150}})
    assert out[('c', 100.0)]['ts'] == 100
    assert out[('c', 150.0)]['ts'] == 110


def test_audit_rejects_residual_settlement_inside_grace(tmp_path):
    payload, _book, _end_of = _residual_payload(0.0, 0.0, 0)
    cutoff = psr.epoch(payload['end'])
    payload['config']['settle_grace'] = 3600
    payload['settled'] = {'c': {'yes': True, 'no': False}}
    payload['summary'].update(
        settle_pnl=0.0, realized_total=0.0, settled_cost=0.0,
        unresolved_cost=4.0, total=0.0, total_with_stale_marks=0.0)
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(
        str(p), amap={}, event_of={}, end_of={'c': cutoff})
    assert result['errors'] == [], result

    # A replay written under the old end<=cutoff rule realizes this residual
    # six points early even though paper/live would still be inside grace.
    payload['summary'].update(
        settle_pnl=6.0, realized_total=6.0, settled_cost=4.0,
        unresolved_cost=0.0, total=6.0, total_with_stale_marks=6.0)
    p.write_text(json.dumps(payload))
    result = ar.audit_file(
        str(p), amap={}, event_of={}, end_of={'c': cutoff})
    assert any('settled_cost: rebuilt=0' in e for e in result['errors']), result
    assert any('settle_pnl: rebuilt=0' in e for e in result['errors']), result


def test_audit_rejects_invalid_settle_grace(tmp_path):
    payload = _payload()
    payload['config'] = {'settle_grace': -1}
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('invalid settle_grace' in e for e in result['errors']), result


def test_audit_rejects_pair_cap_violation(tmp_path):
    payload = _payload()
    payload['config'] = {'pair_cap': 0.80}
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('pair cap violated' in e for e in result['errors']), result


def _intra_settle_payload():
    start = '2026-10-14T12:00:00Z'
    end = '2026-10-15T12:00:00Z'
    end_ts = psr.epoch(end)
    ts = psr.epoch(start) + 1
    fill = dict(cond='c', leg='yes', price=0.40, size=10.0,
                print_ts=ts, ts=ts, asset='Y', wallet='w', side='SELL',
                cause='maker', tick=0.001, quote_book_ts=ts,
                quote_bid=0.40, quote_ask=0.41, quote_age=0.0,
                print_price=0.40, print_side='SELL')
    event = dict(cond='c', ts=end_ts + 3630, end=end_ts,
                 resolution_ts=end_ts - 60, yes=10.0, no=0.0,
                 cost=4.0, payout=10.0, pnl=6.0,
                 winner={'yes': True, 'no': False})
    summary = dict(
        fills=1, buy_sh=10.0, buy_cost=4.0, merged=0.0, merge_pnl=0.0,
        merge_cost=0.0, settle_pnl=6.0, realized_total=6.0,
        residual_sh=0.0, residual_cost=0.0, settled_cost=4.0,
        unresolved_cost=0.0, max_inv=4.0, max_event_inv=4.0,
        positions=1, settle_yes_pnl=6.0, settle_no_pnl=0.0,
        mark_pnl=0.0, total=6.0, total_with_stale_marks=6.0,
        intra_settled_cost=4.0, intra_settle_pnl=6.0,
        intra_settle_events=1)
    payload = dict(name='x', start=start, end=end,
                   # The fill window ends at 12:00; the settlement cutoff is
                   # two hours later, so the intra-window event can satisfy
                   # end+grace and still be before the cutoff.
                   config=dict(settle_cutoff='2026-10-15T14:00:00Z',
                               settle_grace=3600),
                   summary=summary, fills=[fill],
                   settled={'c': {'yes': True, 'no': False}},
                   settle_log=[event])
    return payload, end_ts


def _audit_intra_payload(tmp_path, payload, end_ts):
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    return ar.audit_file(
        str(p), amap={}, event_of={},
        resolution_times={'c': end_ts - 60},
        end_of={'c': end_ts},
        settled_cache={'c': {'yes': True, 'no': False}})


def test_audit_rebuilds_intra_window_settlement(tmp_path):
    payload, end_ts = _intra_settle_payload()
    result = _audit_intra_payload(tmp_path, payload, end_ts)
    assert result['errors'] == [], result


def test_audit_rejects_early_intra_settlement(tmp_path):
    payload, end_ts = _intra_settle_payload()
    payload['settle_log'][0]['ts'] = end_ts + 1800
    result = _audit_intra_payload(tmp_path, payload, end_ts)
    assert any('before end+grace' in e for e in result['errors']), result


def test_audit_rejects_future_resolution_time(tmp_path):
    payload, end_ts = _intra_settle_payload()
    payload['settle_log'][0]['resolution_ts'] = end_ts + 3631
    result = _audit_intra_payload(tmp_path, payload, end_ts)
    assert any('future resolution' in e for e in result['errors']), result


def test_audit_rejects_intra_settlement_winner_mismatch(tmp_path):
    payload, end_ts = _intra_settle_payload()
    payload['settle_log'][0]['winner'] = {'yes': False, 'no': True}
    result = _audit_intra_payload(tmp_path, payload, end_ts)
    assert any('winner mismatch' in e for e in result['errors']), result


def test_audit_rejects_intra_settlement_share_mismatch(tmp_path):
    payload, end_ts = _intra_settle_payload()
    payload['settle_log'][0]['yes'] = 9.0
    result = _audit_intra_payload(tmp_path, payload, end_ts)
    assert any('share mismatch' in e for e in result['errors']), result


def test_audit_rejects_intra_settlement_cost_mismatch(tmp_path):
    payload, end_ts = _intra_settle_payload()
    payload['settle_log'][0]['cost'] = 3.0
    result = _audit_intra_payload(tmp_path, payload, end_ts)
    assert any('cost mismatch' in e for e in result['errors']), result


def test_audit_requires_resolution_sidecar_for_intra_settlement(tmp_path):
    payload, _end_ts = _intra_settle_payload()
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={})
    assert any('lacks resolution-time sidecar' in e
               for e in result['errors']), result


def test_load_book_evidence_returns_exact_quotes_and_series(tmp_path):
    book = tmp_path / 'books.jsonl'
    book.write_text(json.dumps(dict(
        ts=100.0, cond='c', yes_bid=0.40, yes_ask=0.41,
        no_bid=0.59, no_ask=0.60)) + '\n')
    marks, series, quotes, conflicts = ar.load_book_evidence(
        str(book), {'c': {100.0}}, quote_requests={('c', 100.0)},
        series_conds={'c'})
    assert marks[('c', 100.0)]['yes_bid'] == 0.40
    assert series['c'] == [(100.0, 0.40, 0.41, 0.59, 0.60)]
    assert quotes[('c', 100.0)] == (100.0, 0.40, 0.41, 0.59, 0.60)
    assert ar.book_quote_price(quotes[('c', 100.0)], 'yes', 'bid') == 0.40
    assert ar.book_quote_price(quotes[('c', 100.0)], 'no', 'ask') == 0.60
    assert conflicts == set()


def test_audit_rejects_due_winner_without_resolution_time(tmp_path):
    payload, _book, _end_of = _residual_payload(0.0, 0.0, 0)
    end_ts = psr.epoch(payload['end'])
    cutoff = end_ts + 7200
    payload['config']['settle_cutoff'] = (
        dt.datetime.fromtimestamp(cutoff, dt.timezone.utc)
        .strftime('%Y-%m-%dT%H:%M:%SZ'))
    payload['summary']['mark_cutoff'] = cutoff
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    args = dict(amap={}, event_of={}, end_of={'c': end_ts},
                settled_cache={'c': {'yes': True, 'no': False}})
    result = ar.audit_file(str(p), resolution_times={}, **args)
    assert any('due winner lacks resolution time' in e
               for e in result['errors']), result
    result = ar.audit_file(
        str(p), resolution_times={'c': cutoff - 60}, **args)
    assert any('due winner omitted from settled map' in e
               for e in result['errors']), result


def test_audit_checks_exact_fill_quote_book_rows(tmp_path):
    payload = _payload()
    books = {}
    for fill in payload['fills']:
        cond = fill['cond'].lower()
        leg = fill['leg']
        bid = fill['quote_bid']
        ask = fill['quote_ask']
        prices = ([bid, ask, 1.0 - ask, 1.0 - bid] if leg == 'yes'
                  else [1.0 - ask, 1.0 - bid, bid, ask])
        books[(cond, round(float(fill['quote_book_ts']), 9))] = (
            float(fill['quote_book_ts']), *prices)
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, quote_books=books)
    assert result['errors'] == [], result
    payload['fills'][0]['quote_bid'] = 0.39
    p.write_text(json.dumps(payload))
    result = ar.audit_file(str(p), amap={}, event_of={}, quote_books=books)
    assert any('quote bid mismatch' in e for e in result['errors']), result


def test_audit_rebuilds_intraday_fresh_book_equity(tmp_path):
    start = '2026-10-14T12:00:00Z'
    end = '2026-10-14T12:00:30Z'
    start_ts = psr.epoch(start)
    end_ts = psr.epoch(end)
    fill = dict(cond='c', leg='yes', price=0.40, size=10.0,
                print_ts=start_ts + 1, ts=start_ts + 1,
                cycle_ts=start_ts, asset='Y', wallet='w', side='SELL',
                cause='maker', tick=0.001, quote_book_ts=start_ts,
                quote_bid=0.40, quote_ask=0.41, quote_age=1.0,
                print_price=0.40, print_side='SELL')
    summary = dict(
        fills=1, buy_sh=10.0, buy_cost=4.0, merged=0.0, merge_pnl=0.0,
        merge_cost=0.0, settle_pnl=0.0, realized_total=0.0,
        residual_sh=10.0, residual_cost=4.0, settled_cost=0.0,
        unresolved_cost=4.0, max_inv=4.0, max_event_inv=4.0,
        positions=1, settle_yes_pnl=0.0, settle_no_pnl=0.0,
        mark_pnl=-1.0, mark_cost=4.0, mark_yes_pnl=-1.0,
        mark_no_pnl=0.0, stale_mark_pnl=0.0, stale_mark_cost=0.0,
        unknown_cost=0.0, total=-1.0, total_with_stale_marks=-1.0,
        mark_conditions=1, stale_mark_conditions=0,
        unknown_conditions=0, mark_age_med=30.0, mark_age_max=30.0,
        stale_mark_age_med=None, stale_mark_age_max=None,
        mark_cutoff=end_ts, mark_max_age=300.0,
        maxdd_mkt=1.0, min_eq_mkt=-1.0, eq_mkt_end=-1.0,
        maxdd_mkt_frac=0.01,
        maxdd_mkt_last_mid=1.0, min_eq_mkt_last_mid=-1.0,
        eq_mkt_end_last_mid=-1.0, maxdd_mkt_last_mid_frac=0.01,
        maxdd_mkt_cost=0.0, min_eq_mkt_cost=0.0, eq_mkt_end_cost=0.0,
        maxdd_mkt_cost_frac=0.0, fresh_book_coverage_min=1.0,
        fresh_book_coverage_avg=1.0, fresh_book_coverage_end=1.0,
        stale_book_cost_max=0.0, nobook_book_cost_max=0.0)
    payload = dict(name='x', start=start, end=end,
                   config=dict(exposure=100.0, cycle=30, book_age=300,
                               settle_cutoff=end, settle_grace=3600),
                   summary=summary, fills=[fill], settled={})
    book = dict(ts=start_ts, cond='c', yes_bid=0.29, yes_ask=0.31,
                no_bid=0.69, no_ask=0.71)
    series = {'c': [(start_ts, 0.29, 0.31, 0.69, 0.71)]}
    p = tmp_path / 'replay.json'
    p.write_text(json.dumps(payload))
    result = ar.audit_file(
        str(p), amap={}, event_of={}, end_of={'c': end_ts + 3600},
        mark_books={'c': book}, equity_books=series)
    assert result['errors'] == [], result
    assert abs(result['rebuilt']['equity']['maxdd'] - 1.0) < 1e-9
    assert abs(result['rebuilt']['equity']['maxdd_last_mid'] - 1.0) < 1e-9
    assert abs(result['rebuilt']['equity']['maxdd_cost']) < 1e-9
    payload['summary']['maxdd_mkt'] = 0.5
    p.write_text(json.dumps(payload))
    result = ar.audit_file(
        str(p), amap={}, event_of={}, end_of={'c': end_ts + 3600},
        mark_books={'c': book}, equity_books=series)
    assert any('maxdd_mkt' in e for e in result['errors']), result


if __name__ == '__main__':
    test_audit_rebuilds_a_clean_merge(__import__('pathlib').Path('/tmp'))
    print('audit replay merge                            : OK')
