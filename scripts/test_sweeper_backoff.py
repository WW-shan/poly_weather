#!/usr/bin/env python3
"""Regression: the sweeper must not spin while pmlib's breaker is open."""
import io
import json
import os
import signal
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sweeper


def _stub_cycle_universe(monkeypatch, conditions=1):
    identity = {
        'universe_sha256': 'f' * 64,
        'universe_snapshot_path': 'test-universe-snapshot.json',
        'universe_conditions': conditions,
        'universe_tokens': conditions * 2,
    }
    monkeypatch.setattr(
        sweeper, '_write_cycle_universe_snapshot', lambda *_a, **_k: identity)
    return identity


def test_cycle_delay_has_minimum():
    assert sweeper.cycle_delay(5.0, cooldown=0.0) == 5.0
    assert sweeper.cycle_delay(5.0, cooldown=-1.0) == 5.0
    print('sweeper minimum cycle delay          : OK')


def test_cycle_delay_waits_for_breaker():
    assert sweeper.cycle_delay(5.0, cooldown=120.0) == 120.0
    print('sweeper waits out fetch breaker      : OK')


def test_sweep_market_temp_paths_are_unique(monkeypatch):
    seen = []

    def fake_fetch(url, out=None, **kw):
        seen.append(out)
        with open(out, 'w') as fh:
            fh.write('{}')
        return _v2_page([])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e')
    sweeper.sweep_market(row, 0, 0)
    sweeper.sweep_market(row, 0, 0)
    assert len(seen) == 4 and len(set(seen)) == 4, seen
    assert all(not os.path.exists(p) for p in seen), seen
    print('sweeper temp path unique + cleaned    : OK')


def test_sweep_market_rejects_foreign_asset(monkeypatch):
    def fake_fetch(url, out=None, **kw):
        return _v2_page([
            _v2_row(200, 'w1'),
            dict(_v2_row(200, 'w2'), token_id='foreign'),
        ])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert [t['asset'] for t in trades] == ['ours'], trades
    print('sweeper rejects foreign asset         : OK')


def test_sweep_market_skips_malformed_rows(monkeypatch):
    def fake_fetch(url, out=None, **kw):
        return _v2_page([
            _v2_row(200, 'w1'),
            dict(_v2_row(200, 'w2'), price='bad'),
            dict(_v2_row(200, 'w3'), size=0),
            dict(_v2_row(200, 'w4'), side='NOPE'),
            'not-a-row',
        ])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert len(trades) == 1 and trades[0]['wallet'] == 'w1', trades
    print('sweeper skips malformed rows          : OK')


def _v2_row(ts, wallet):
    return dict(timestamp=ts, token_id='ours', price=0.5, size=5, side='BUY',
                proxy_wallet=wallet, condition_id='0xabc')


def _v2_page(rows, next_cursor=None):
    return {
        'data': rows,
        'pagination': {
            'limit': len(rows),
            'offset': 0,
            'has_more': next_cursor is not None,
            'next_cursor': next_cursor,
        },
    }


def test_sweep_market_uses_v2_condition_cursor_envelope(monkeypatch):
    """Both API views use the same condition/cursor envelope."""
    urls = []
    full = _v2_row(200, 'w1')
    taker = _v2_row(200, 'w1')
    pages = {
        'false': [_v2_page([full], next_cursor='cursor-full'),
                  _v2_page([_v2_row(100, 'w2')])],
        'true': [_v2_page([taker], next_cursor='cursor-taker'),
                 _v2_page([])],
    }

    def fake_fetch(url, out=None, **kw):
        urls.append(url)
        mode = 'false' if 'takerOnly=false' in url else 'true'
        return pages[mode].pop(0)

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert [t['wallet'] for t in trades] == ['w1', 'w2'], trades
    assert trades[0]['marketRole'] == 'taker'
    assert trades[1]['marketRole'] == 'maker'
    assert len(urls) == 4, urls
    assert all('/v2/trades?' in url for url in urls), urls
    assert all('condition=0xabc' in url for url in urls), urls
    assert all('market=' not in url and 'offset=' not in url for url in urls), urls
    assert sum('takerOnly=false' in url for url in urls) == 2, urls
    assert sum('takerOnly=true' in url for url in urls) == 2, urls
    assert any('cursor=cursor-full' in url for url in urls), urls
    assert any('cursor=cursor-taker' in url for url in urls), urls
    print('sweeper uses both v2 role views       : OK')


def test_sweep_market_labels_both_counterparties_of_one_transaction(monkeypatch):
    def fake_fetch(url, out=None, **kw):
        if 'takerOnly=false' in url:
            return _v2_page([
                dict(_v2_row(200, 'buyer'), side='BUY', token_id='ours',
                     transaction_hash='0xTX'),
                dict(_v2_row(200, 'seller'), side='SELL', token_id='ours',
                     transaction_hash='0xTX'),
            ])
        return _v2_page([
            dict(_v2_row(200, 'buyer'), side='BUY', token_id='ours',
                 transaction_hash='0xTX'),
        ])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    roles = {(t['wallet'], t['side'], t['marketRole']) for t in trades}
    assert roles == {
        ('buyer', 'BUY', 'taker'),
        ('seller', 'SELL', 'maker'),
    }, trades


def test_sweep_market_unions_persistent_taker_view_drift(monkeypatch):
    calls = {'false': 0, 'true': 0}

    def fake_fetch(url, out=None, **kw):
        mode = 'false' if 'takerOnly=false' in url else 'true'
        calls[mode] += 1
        if 'takerOnly=false' in url:
            return _v2_page([
                dict(_v2_row(200, 'seller'), side='SELL', token_id='ours',
                     transaction_hash='0xTX'),
            ])
        return _v2_page([
            dict(_v2_row(200, 'buyer'), side='BUY', token_id='ours',
                 transaction_hash='0xTX'),
        ])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    by_wallet = {trade['wallet']: trade for trade in trades}
    assert set(by_wallet) == {'seller', 'buyer'}
    assert by_wallet['seller']['marketRole'] == 'maker'
    assert by_wallet['seller']['marketRoleView'] == 'full_only'
    assert by_wallet['buyer']['marketRole'] == 'taker'
    assert by_wallet['buyer']['marketRoleView'] == 'taker_only_after_retry'
    assert by_wallet['buyer']['apiFullViewMissing'] is True
    assert calls == {'false': 2, 'true': 2}, calls


def test_sweep_market_paginates_past_500(monkeypatch):
    urls = []

    def fake_fetch(url, out=None, **kw):
        urls.append(url)
        if len(urls) == 1:
            return _v2_page(
                [_v2_row(1000 + i, f'w{i}') for i in range(500)],
                next_cursor='cursor-2')
        return _v2_page(
            [_v2_row(500 + i, f'w{500 + i}') for i in range(18)])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert len(trades) == 518, len(trades)
    assert 'cursor=' not in urls[0], urls[0]
    assert 'cursor=cursor-2' in urls[1], urls[1]
    print('sweeper paginates past 500 trades     : OK')


def test_sweep_market_stops_after_cutoff_page(monkeypatch):
    urls = []
    rows = [_v2_row(1499 - i, f'w{i}') for i in range(500)]

    def fake_fetch(url, out=None, **kw):
        urls.append(url)
        # Each role view is newest-first and crosses the cutoff on this page.
        # A second request would only return even older rows.
        return _v2_page(rows, next_cursor='older')

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 1200)
    assert len(trades) == 300, len(trades)
    assert len(urls) == 2, urls
    assert sum('takerOnly=false' in url for url in urls) == 1, urls
    assert sum('takerOnly=true' in url for url in urls) == 1, urls
    print('sweeper stops after cutoff page       : OK')


def test_sweep_market_does_not_stop_on_unsorted_page(monkeypatch):
    urls = []

    def fake_fetch(url, out=None, **kw):
        urls.append(url)
        if 'takerOnly=true' in url:
            return _v2_page([_v2_row(1300, 'last')])
        if 'cursor=older' not in url:
            # Deliberately unsorted: the cutoff is crossed, but this order
            # cannot prove that a later page has no fresh prints.
            ts = [1499, 1000] + [1200] * 498
            return _v2_page(
                [_v2_row(t, f'w{i}') for i, t in enumerate(ts)],
                next_cursor='older')
        return _v2_page([_v2_row(1300, 'last')])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 1200)
    assert len(urls) == 3, urls
    assert len(trades) == 500, len(trades)
    print('sweeper does not stop on unsorted page: OK')


def test_sweep_market_deduplicates_page_overlap(monkeypatch):
    shared = _v2_row(1000, 'same')
    calls = 0

    def fake_fetch(url, out=None, **kw):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _v2_page([shared] * 500, next_cursor='cursor-2')
        return _v2_page([shared])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert len(trades) == 1, len(trades)
    print('sweeper deduplicates page overlap     : OK')


def test_sweep_market_fails_closed_on_truncation(monkeypatch):
    monkeypatch.setattr(sweeper, 'MAX_PAGES', 2)

    def fake_fetch(url, out=None, **kw):
        return _v2_page(
            [_v2_row(1000 + i, f'w{i}') for i in range(500)],
            next_cursor='more')

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    try:
        sweeper.sweep_market(row, 0, 0)
    except RuntimeError as exc:
        assert 'truncated sweep' in str(exc)
    else:
        raise AssertionError('truncated sweep must fail closed')
    print('sweeper fails closed at page limit    : OK')


def test_sweep_market_fails_closed_on_fetch_error(monkeypatch):
    monkeypatch.setattr(sweeper, 'fetch', lambda *a, **k: None)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    try:
        sweeper.sweep_market(row, 0, 0)
    except RuntimeError as exc:
        assert 'trade fetch failed' in str(exc)
    else:
        raise AssertionError('failed fetch must not look like zero trades')
    print('sweeper fails closed on fetch error   : OK')


def test_run_cycle_stamps_ingest_ts(monkeypatch):
    _stub_cycle_universe(monkeypatch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    trade = dict(ts=200, cond='0xabc', asset='ours', price=0.5, size=5,
                 side='BUY', wallet='w1', bucket='b', event='e',
                 marketRole='taker',
                 marketRoleSource='api_taker_only_comparison')
    monkeypatch.setattr(sweeper, 'sweep_market',
                        lambda *args, **kwargs: (row, [dict(trade)]))
    a = type('Args', (), dict(hours=6.0, workers=1))()
    fh = io.StringIO()
    with ThreadPoolExecutor(max_workers=1) as ex:
        added, _done, errs, _dt = sweeper.run_cycle(
            ex, [row], fh, set(), a)
    assert (added, errs) == (1, 0)
    out = json.loads(fh.getvalue())
    assert out['ingest_ts'] > 0


def test_run_cycle_writes_market_and_cycle_coverage_receipts(monkeypatch):
    _stub_cycle_universe(monkeypatch, conditions=2)
    good = dict(conditionId='0xgood', bucket='g', event='e',
                yes='ours', no='other')
    bad = dict(conditionId='0xbad', bucket='b', event='e',
                yes='ours2', no='other2')
    trade = dict(ts=200, cond='0xgood', asset='ours', price=0.5, size=5,
                 side='BUY', wallet='w1', bucket='g', event='e',
                 marketRole='taker', marketRoleSource='api_taker_only_comparison')
    maker = dict(trade, wallet='w2', side='SELL', marketRole='maker')

    def fake_sweep(row, _wid, _cutoff, **_kwargs):
        if row['conditionId'] == '0xbad':
            raise RuntimeError('fetch failed')
        return row, [dict(trade), dict(maker)]

    monkeypatch.setattr(sweeper, 'sweep_market', fake_sweep)
    a = type('Args', (), dict(hours=6.0, workers=1))()
    fh = io.StringIO()
    participants = io.StringIO()
    coverage = io.StringIO()
    with ThreadPoolExecutor(max_workers=1) as ex:
        added, done, errs, _dt = sweeper.run_cycle(
            ex, [good, bad], fh, set(), a, coverage_fh=coverage,
            participants_fh=participants, seen_participants=set(),
            cycle_number=7)

    rows = [json.loads(line) for line in coverage.getvalue().splitlines()]
    by_condition = {
        row.get('condition_id'): row for row in rows
        if row.get('schema') == 'poly_weather.gt_market_coverage_v1'
    }
    cycle = next(
        row for row in rows
        if row.get('schema') == 'poly_weather.gt_cycle_coverage_v1')
    assert (added, done, errs) == (1, 1, 1)
    canonical = [json.loads(line) for line in fh.getvalue().splitlines()]
    assert len(canonical) == 1
    assert canonical[0]['marketRole'] == 'taker'
    participant_rows = [
        json.loads(line) for line in participants.getvalue().splitlines()]
    assert {(row['wallet'], row['marketRole']) for row in participant_rows} == {
        ('w1', 'taker'), ('w2', 'maker')}
    assert by_condition['0xgood']['status'] == 'complete'
    assert by_condition['0xgood']['cycle'] == 7
    assert by_condition['0xgood']['taker_prints'] == 1
    assert by_condition['0xgood']['maker_prints'] == 1
    assert by_condition['0xgood']['unclassified_prints'] == 0
    assert by_condition['0xgood']['role_complete'] is True
    assert by_condition['0xgood']['new_participant_prints'] == 2
    assert by_condition['0xgood']['new_taker_prints'] == 1
    assert by_condition['0xgood']['new_maker_prints'] == 1
    assert by_condition['0xbad']['status'] == 'error'
    assert by_condition['0xbad']['error_type'] == 'RuntimeError'
    assert cycle['cycle'] == 7
    assert cycle['markets_planned'] == 2
    assert cycle['markets_complete'] == 1
    assert cycle['errors'] == 1
    assert cycle['complete'] is False
    assert cycle['taker_prints'] == 1
    assert cycle['maker_prints'] == 1
    assert cycle['unclassified_prints'] == 0
    assert cycle['role_complete'] is True


def test_run_cycle_receipts_record_role_view_drift(monkeypatch):
    _stub_cycle_universe(monkeypatch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    maker = dict(ts=200, cond='0xabc', asset='ours', price=0.5, size=5,
                 side='SELL', wallet='w-maker', bucket='b', event='e',
                 marketRole='maker',
                 marketRoleSource='api_taker_only_comparison',
                 marketRoleView='full_only')
    taker = dict(ts=200, cond='0xabc', asset='ours', price=0.5, size=5,
                 side='BUY', wallet='w-taker', bucket='b', event='e',
                 marketRole='taker',
                 marketRoleSource='api_taker_only_comparison',
                 marketRoleView='taker_only_after_retry',
                 apiFullViewMissing=True)
    monkeypatch.setattr(
        sweeper, 'sweep_market',
        lambda *args, **kwargs: (row, [dict(taker), dict(maker)]))
    a = type('Args', (), dict(hours=6.0, workers=1))()
    canonical = io.StringIO()
    participants = io.StringIO()
    coverage = io.StringIO()
    with ThreadPoolExecutor(max_workers=1) as ex:
        added, done, errs, _dt = sweeper.run_cycle(
            ex, [row], canonical, set(), a, coverage_fh=coverage,
            participants_fh=participants, seen_participants=set(),
            cycle_number=1, run_id='r1')

    assert (added, done, errs) == (1, 1, 0)
    receipts = [json.loads(line) for line in coverage.getvalue().splitlines()]
    market = next(r for r in receipts
                  if r.get('schema') == 'poly_weather.gt_market_coverage_v1')
    cycle = next(r for r in receipts
                 if r.get('schema') == 'poly_weather.gt_cycle_coverage_v1')
    assert market['role_view_full_missing_taker'] == 1
    assert market['role_view_full_only_makers'] == 1
    assert cycle['role_view_full_missing_taker'] == 1
    assert cycle['role_view_full_only_makers'] == 1
    assert json.loads(canonical.getvalue())['wallet'] == 'w-taker'
    assert len(participants.getvalue().splitlines()) == 2


def test_run_cycle_uses_settled_role_view_window(monkeypatch):
    _stub_cycle_universe(monkeypatch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    observed = {}

    def fake_sweep(_row, _wid, cutoff, *, window_end=None):
        observed['cutoff'] = cutoff
        observed['window_end'] = window_end
        return _row, []

    monkeypatch.setattr(sweeper, 'time', type(
        'Clock', (), {'time': staticmethod(lambda: 10_000)}))
    monkeypatch.setattr(sweeper, 'sweep_market', fake_sweep)
    a = type('Args', (), dict(hours=6.0, workers=1))()
    with ThreadPoolExecutor(max_workers=1) as ex:
        sweeper.run_cycle(ex, [row], io.StringIO(), set(), a)
    assert observed == {'cutoff': 10_000 - 6 * 3600,
                        'window_end': 10_000 - 300}


def test_cycle_universe_snapshot_has_stable_identity(tmp_path, monkeypatch):
    monkeypatch.setattr(sweeper, 'UNIVERSE_SNAPSHOT_DIR', str(tmp_path))
    rows = [
        dict(conditionId='0xabc', yes='yes-a', no='no-a', bucket='a'),
        dict(conditionId='0xdef', yes='yes-d', no='no-d', bucket='d'),
    ]
    first = sweeper._write_cycle_universe_snapshot(rows)
    second = sweeper._write_cycle_universe_snapshot(rows)

    assert first == second
    assert first['universe_conditions'] == 2
    assert first['universe_tokens'] == 4
    path = tmp_path / f"{first['universe_sha256']}.json"
    snapshot = json.loads(path.read_text())
    assert snapshot['schema'] == 'poly_weather.gt_universe_snapshot_v1'
    assert snapshot['sha256'] == first['universe_sha256']
    assert snapshot['rows'] == rows


def test_run_cycle_receipts_bind_every_market_to_frozen_universe(monkeypatch):
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    identity = {
        'universe_sha256': 'a' * 64,
        'universe_snapshot_path': 'data/tape/gt_universe_snapshots/' + 'a' * 64 + '.json',
        'universe_conditions': 1,
        'universe_tokens': 2,
    }
    monkeypatch.setattr(
        sweeper, '_write_cycle_universe_snapshot', lambda *_a, **_k: identity)
    monkeypatch.setattr(
        sweeper, 'sweep_market', lambda *args, **kwargs: (row, []))
    a = type('Args', (), dict(hours=6.0, workers=1))()
    coverage = io.StringIO()
    with ThreadPoolExecutor(max_workers=1) as ex:
        sweeper.run_cycle(
            ex, [row], io.StringIO(), set(), a,
            coverage_fh=coverage, cycle_number=1, run_id='r1')
    receipts = [json.loads(line) for line in coverage.getvalue().splitlines()]
    assert len(receipts) == 2
    for receipt in receipts:
        for key, value in identity.items():
            assert receipt[key] == value


def test_run_cycle_coverage_is_complete_only_when_all_markets_complete(monkeypatch):
    _stub_cycle_universe(monkeypatch, conditions=2)
    rows = [
        dict(conditionId='0xa', bucket='a', event='e', yes='a-y', no='a-n'),
        dict(conditionId='0xb', bucket='b', event='e', yes='b-y', no='b-n'),
    ]
    monkeypatch.setattr(
        sweeper, 'sweep_market', lambda row, _wid, _cutoff, **_kw: (row, []))
    a = type('Args', (), dict(hours=6.0, workers=1))()
    coverage = io.StringIO()
    with ThreadPoolExecutor(max_workers=1) as ex:
        added, done, errs, _dt = sweeper.run_cycle(
            ex, rows, io.StringIO(), set(), a, coverage_fh=coverage,
            cycle_number=8)

    cycle = next(
        json.loads(line) for line in coverage.getvalue().splitlines()
        if json.loads(line).get('schema') == 'poly_weather.gt_cycle_coverage_v1')
    assert (added, done, errs) == (0, 2, 0)
    assert cycle['markets_planned'] == 2
    assert cycle['markets_complete'] == 2
    assert cycle['errors'] == 0
    assert cycle['complete'] is True


if __name__ == '__main__':
    test_cycle_delay_has_minimum()
    test_cycle_delay_waits_for_breaker()


def test_reused_universe_reload_is_authoritative_without_rescan(monkeypatch):
    now = sweeper.time.time()
    monkeypatch.setattr(sweeper, 'load_target_active_supplement',
                        lambda **kwargs: [])
    current = [
        {'conditionId': '0xremoved', 'end': '2026-12-01T00:00:00Z',
         'accepting': True, 'seen': int(now)},
        {'conditionId': '0xkeep', 'end': '2026-12-01T00:00:00Z',
         'accepting': True, 'seen': int(now)},
    ]
    disk = [
        {'conditionId': '0xkeep', 'end': '2026-12-01T00:00:00Z',
         'accepting': True, 'seen': int(now)},
        # Fresh Gamma can still be accepting after a past endDate while a
        # resolution is pending. The recorder owns that decision; the sweeper
        # must not silently shrink the shared token/trade universe on reuse.
        {'conditionId': '0xadded', 'end': '2026-11-01T00:00:00Z',
         'accepting': True, 'seen': int(now)},
    ]
    monkeypatch.setattr(sweeper, 'load_disk_universe',
                        lambda path='data/tape/universe.json': disk)
    monkeypatch.setattr(
        sweeper, 'universe',
        lambda *a, **k: (_ for _ in ()).throw(AssertionError('must not scan')))

    rows, changed = sweeper.reload_reused_universe(current, now=now)

    assert changed is True
    assert [row['conditionId'] for row in rows] == ['0xkeep', '0xadded']


def test_startup_universe_reuse_does_not_scan_or_shrink(monkeypatch):
    now = sweeper.time.time()
    monkeypatch.setattr(sweeper, 'load_target_active_supplement',
                        lambda **kwargs: [])
    rows = [
        {'conditionId': '0xkeep', 'event': 'highest-temperature-in-x-on-2026-12-01',
         'bucket': '10°C', 'yes': 'y', 'no': 'n', 'tick': 0.01,
         'vol24': 100.0, 'end': '2026-11-01T00:00:00Z',
         'policy': 'highest-temperature>=500',
         'accepting': True, 'seen': int(now)},
    ]
    monkeypatch.setattr(sweeper, 'load_disk_universe', lambda: rows)
    monkeypatch.setattr(
        sweeper, 'universe',
        lambda *a, **k: (_ for _ in ()).throw(AssertionError('must not scan')))

    uni, fresh, _closed, reused = sweeper.startup_universe(reuse=True)

    assert reused is True
    assert fresh == []
    assert [row['conditionId'] for row in uni] == ['0xkeep']


def test_sweeper_installs_both_stop_signals(monkeypatch):
    calls = []
    monkeypatch.setattr(
        sweeper.signal, 'signal',
        lambda signum, handler: calls.append((signum, handler)))

    sweeper._install_stop_handlers()

    assert calls == [
        (signal.SIGINT, sweeper._handle_stop),
        (signal.SIGTERM, sweeper._handle_stop),
    ]


def test_sweeper_stop_handler_handles_sigterm(monkeypatch):
    monkeypatch.setattr(sweeper, 'STOP', False)

    sweeper._handle_stop(signal.SIGTERM, None)

    assert sweeper.STOP is True


def test_sweep_market_keeps_identical_economic_rows_from_distinct_transactions(monkeypatch):
    first = dict(_v2_row(200, 'same-wallet'), transaction_hash='0xTX1')
    second = dict(_v2_row(200, 'same-wallet'), transaction_hash='0xTX2')

    def fake_fetch(url, out=None, **kw):
        return _v2_page([first, second])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert [t['transactionHash'] for t in trades] == ['0xTX1', '0xTX2'], trades


def test_run_cycle_cancels_queued_work_on_stop(monkeypatch):
    _stub_cycle_universe(monkeypatch, conditions=2)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    monkeypatch.setattr(sweeper, 'sweep_market', lambda *a, **k: (row, []))
    monkeypatch.setattr(sweeper, 'STOP', True)
    cancelled = []

    def fake_cancel(futs):
        cancelled.append(len(futs))
        return len(futs)

    monkeypatch.setattr(sweeper, 'cancel_pending_futures', fake_cancel)
    monkeypatch.setattr(
        sweeper, 'as_completed',
        lambda futs: iter([next(iter(futs))]))

    a = type('Args', (), dict(hours=6.0, workers=1))()
    with ThreadPoolExecutor(max_workers=1) as ex:
        sweeper.run_cycle(
            ex, [row, dict(row, conditionId='0xdef')], io.StringIO(), set(), a)
    assert cancelled == [2], cancelled


def test_sweep_market_retries_transient_taker_view_drift(monkeypatch):
    calls = {'false': 0, 'true': 0}
    seller = dict(_v2_row(200, 'seller'), side='SELL', token_id='ours',
                  transaction_hash='0xTX')
    buyer = dict(_v2_row(200, 'buyer'), side='BUY', token_id='ours',
                 transaction_hash='0xTX')

    def fake_fetch(url, out=None, **kw):
        mode = 'false' if 'takerOnly=false' in url else 'true'
        calls[mode] += 1
        if mode == 'false' and calls[mode] == 1:
            return _v2_page([seller])
        if mode == 'true':
            return _v2_page([buyer])
        return _v2_page([seller, buyer])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 0)
    assert calls == {'false': 2, 'true': 2}, calls
    assert {(t['wallet'], t['marketRole']) for t in trades} == {
        ('seller', 'maker'), ('buyer', 'taker')}


def test_sweep_market_applies_one_frozen_window_to_both_role_views(monkeypatch):
    old = dict(_v2_row(150, 'buyer'), transaction_hash='0xOLD')
    new = dict(_v2_row(250, 'buyer'), transaction_hash='0xNEW')

    def fake_fetch(url, out=None, **kw):
        return _v2_page([new, old])

    monkeypatch.setattr(sweeper, 'fetch', fake_fetch)
    row = dict(conditionId='0xabc', bucket='b', event='e',
               yes='ours', no='other')
    _row, trades = sweeper.sweep_market(row, 0, 100, window_end=200)
    assert [t['transactionHash'] for t in trades] == ['0xOLD'], trades
    assert all(t['marketRole'] == 'taker' for t in trades)


def test_reused_universe_reload_merges_target_active_supplement(monkeypatch):
    now = sweeper.time.time()
    disk = [{'conditionId': '0xbase', 'yes': 'by', 'no': 'bn',
             'slug': 'highest-temperature-in-x', 'accepting': True,
             'seen': int(now), 'end': '2099-01-01T00:00:00Z',
             'policy': 'highest-temperature>=500'}]
    supplement = [{'conditionId': '0xlow', 'yes': 'ly', 'no': 'ln',
                   'slug': 'lowest-temperature-in-y', 'accepting': True,
                   'seen': int(now), 'end': '2099-01-01T00:00:00Z',
                   'vol24': 0, 'policy': 'target-active-temperature-v1'}]
    monkeypatch.setattr(sweeper, 'load_disk_universe', lambda *a, **k: disk)
    monkeypatch.setattr(
        sweeper, 'load_target_active_supplement', lambda *a, **k: supplement)

    rows, changed = sweeper.reload_reused_universe([], now=now)

    assert changed is True
    assert [row['conditionId'] for row in rows] == ['0xbase', '0xlow']
