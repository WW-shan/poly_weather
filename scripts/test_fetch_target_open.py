#!/usr/bin/env python3
"""Tests for the multi-sort open-position union without network access."""
import hashlib
import json
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_target_open as f


def test_fetch_sort_unions_both_directions(monkeypatch):
    calls = []

    def fake_page(sort, direction, off):
        calls.append((sort, direction, off))
        if off == 0:
            return [{'asset': 'a'}, {'asset': 'b'}]
        return []

    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 2)
    monkeypatch.setattr(f, 'page', fake_page)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    got = f.fetch_sort('TOKENS', workers=2)
    assert set(got) == {'a', 'b'}
    assert any(direction == 'ASC' for _, direction, _ in calls)
    assert any(direction == 'DESC' for _, direction, _ in calls)


def test_fetch_sort_ignores_none_and_duplicates(monkeypatch):
    calls = {}

    def fake_page(sort, direction, off):
        key = (direction, off)
        calls[key] = calls.get(key, 0) + 1
        if off == 0 and calls[key] == 1:
            return None
        if off == 0:
            return [{'asset': 'a'}, {'asset': 'a'}]
        return []

    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 2)
    monkeypatch.setattr(f, 'page', fake_page)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    got = f.fetch_sort('TOKENS', workers=2)
    assert set(got) == {'a'}


if __name__ == '__main__':
    raise SystemExit('run with pytest')


def test_fetch_sort_result_counts_failed_pages(monkeypatch):
    def fake_page(sort, direction, off):
        if direction == 'ASC':
            return None
        if off == 0:
            return [{'asset': 'a'}]
        return []

    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 2)
    monkeypatch.setattr(f, 'page', fake_page)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    got, failed, stats = f.fetch_sort_result('TOKENS', workers=2)
    assert got
    assert failed >= 1
    assert stats['pages_requested'] == 4


def _small_cap_page(asc, desc, cap_rows=4, page_limit=2):
    def fake_page(sort, direction, off):
        order = asc if direction == 'ASC' else desc
        if off >= cap_rows:
            return []
        return [{'asset': asset} for asset in order[off:off + page_limit]]
    return fake_page


def test_two_sided_cap_overlap_cannot_certify_saturation(monkeypatch):
    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 2)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    monkeypatch.setattr(
        f, 'page', _small_cap_page(
            ['a', 'b', 'c', 'd', 'e'], ['e', 'd', 'c', 'b', 'a']))
    got, failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    assert set(got) == {'a', 'b', 'c', 'd', 'e'}
    assert failed == 0
    assert stats['directions']['ASC']['cap_hit'] is True
    assert stats['directions']['DESC']['cap_hit'] is True
    assert stats['proof']['complete'] is False
    assert stats['proof']['inferred_total'] is None
    assert 'cap' in stats['proof']['reason']


def test_equal_capped_directions_cannot_hide_terminal_tail(monkeypatch):
    cap_rows = 10
    assets = [f'a{i}' for i in range(cap_rows)]
    monkeypatch.setattr(f, 'PAGE_LIMIT', 5)
    monkeypatch.setattr(f, 'CAP_ROWS', cap_rows)
    monkeypatch.setattr(f, 'MAX_ROWS', 2 * cap_rows)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 2)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    monkeypatch.setattr(
        f, 'page', _small_cap_page(
            assets, list(reversed(assets)), cap_rows=cap_rows, page_limit=5))

    seen, failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    assert set(seen) == set(assets)
    assert failed == 0
    assert stats['directions']['ASC']['cap_hit'] is True
    assert stats['directions']['DESC']['cap_hit'] is True
    assert stats['proof']['complete'] is False
    assert stats['proof']['inferred_total'] is None

    results = {sort: _proof_result(assets) for sort in f.SORTS}
    results['TOKENS'] = dict(seen=seen, failed=failed, stats=stats)
    combined = f.combine_sort_results(results)
    assert combined['complete'] is False
    assert combined['proof']['complete'] is False


def test_sort_proof_rejects_contradictory_terminal_cap_hit_flags():
    assets = [f'a{i}' for i in range(10)]
    stats = dict(
        errors=[], duplicate_assets=0, max_rows_hit=False,
        terminal=True, cap_hit=True)
    proof = f._sort_proof(assets, stats, list(reversed(assets)), dict(stats),
                          cap_rows=10)
    assert proof['complete'] is False
    assert proof['inferred_total'] is None
    assert 'cap_hit' in proof['reason'] or 'terminal' in proof['reason']


def test_disjoint_capped_sides_cannot_prove_saturation(monkeypatch):
    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 2)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    monkeypatch.setattr(
        f, 'page', _small_cap_page(
            ['a', 'b', 'c', 'd'], ['e', 'f', 'g', 'h']))
    got, failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    assert len(got) == 8
    assert failed == 0
    assert stats['proof']['complete'] is False
    assert stats['proof']['reason']


def test_terminal_direction_can_certify_capped_direction(monkeypatch):
    pages = {
        'ASC': {0: ['a', 'b'], 2: ['c', 'd']},
        'DESC': {0: ['e', 'a'], 2: ['b', 'c'], 4: ['d']},
    }

    def fake_page(sort, direction, off):
        return [{'asset': asset} for asset in pages[direction].get(off, [])]

    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 2)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    monkeypatch.setattr(f, 'page', fake_page)

    seen, failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    assert set(seen) == {'a', 'b', 'c', 'd', 'e'}
    assert failed == 0
    assert stats['directions']['ASC']['cap_hit'] is True
    assert stats['directions']['DESC']['terminal'] is True
    assert stats['proof']['complete'] is True
    assert stats['proof']['inferred_total'] == 5


def test_transient_empty_page_is_retried_before_terminal(monkeypatch):
    calls = {}

    def fake_page(sort, direction, off):
        if direction == 'DESC':
            return []
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [{'asset': 'a'}] if calls[off] >= 2 else []
        return []

    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 3)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    monkeypatch.setattr(f, 'page', fake_page)
    got, failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    assert set(got) == {'a'}
    assert calls[0] >= 2
    assert stats['directions']['ASC']['empty_retries'] >= 1


def test_incomplete_open_output_is_not_published_canonically(tmp_path):
    out = tmp_path / 'open.jsonl'
    out.write_text('{"asset":"old"}\n')
    receipt = tmp_path / 'open.receipt.json'
    f.publish_output(
        str(out), str(receipt), [{'asset': 'partial'}],
        {'kind': 'target_open_union', 'complete': False}, complete=False)
    assert out.read_text() == '{"asset":"old"}\n'
    assert (tmp_path / 'open.jsonl.partial').exists()
    assert not receipt.exists()
    assert (tmp_path / 'open.receipt.json.partial').exists()


def _proof_result(assets, complete=True, inferred=None):
    seen = {asset: {'asset': asset} for asset in assets}
    proof = dict(complete=complete, reason='test',
                 inferred_total=len(assets) if inferred is None else inferred,
                 union=len(assets), intersection=len(assets))
    stats = dict(
        unique=len(seen), rows_fetched=len(seen), pages_requested=40,
        pages_fetched=1, pages_retried=0, empty_retries=0,
        failed_pages=0, failed_offsets=[], directions={}, proof=proof)
    return dict(seen=seen, failed=0, stats=stats)


def test_combine_sort_results_builds_strict_receipt_stats():
    results = {sort: _proof_result({'a', 'b'}) for sort in f.SORTS}
    combined = f.combine_sort_results(results)
    assert combined['complete'] is True
    assert combined['union'] == 2
    assert combined['per_sort']['TOKENS']['unique'] == 2


def test_combine_sort_results_rejects_assets_outside_proof(monkeypatch):
    results = {sort: _proof_result({'a', 'b'}) for sort in f.SORTS}
    results['CURRENT'] = _proof_result({'a', 'b', 'unexpected'})
    combined = f.combine_sort_results(results)
    assert combined['extra_assets_count'] == 1
    assert combined['complete'] is False


def test_open_http_500_json_list_is_not_a_page(monkeypatch):
    class Result:
        returncode = 0
        stdout = '[]\n500'
        stderr = ''

    monkeypatch.setattr(
        f.subprocess, 'run', lambda *args, **kwargs: Result())
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    assert f.curl_json('https://example.invalid', retries=1) is None


def test_combine_sort_results_requires_saturation_proof():
    results = {sort: _proof_result({'a', 'b'}, complete=False) for sort in f.SORTS}
    combined = f.combine_sort_results(results)
    assert combined['proof']['complete'] is False
    assert combined['complete'] is False


def test_open_empty_confirmation_rejects_malformed_rows(monkeypatch):
    calls = {}

    def fake_page(sort, direction, off):
        key = (direction, off)
        calls[key] = calls.get(key, 0) + 1
        if direction == 'DESC':
            return []
        if off == 0 and calls[key] == 1:
            return []
        if off == 0 and calls[key] == 2:
            return [{'not_asset': True}]
        return []

    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 3)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    monkeypatch.setattr(f, 'page', fake_page)
    got, failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    assert failed == 1
    assert got == {}
    assert stats['directions']['ASC']['errors']


def test_combine_sort_results_surfaces_direction_errors():
    results = {sort: _proof_result({'a', 'b'}) for sort in f.SORTS}
    results['CURRENT']['stats']['directions'] = {
        'ASC': {'errors': ['offset 0 unavailable']},
        'DESC': {'errors': []},
    }
    combined = f.combine_sort_results(results)
    assert combined['errors']
    assert combined['complete'] is False


def test_confirmed_empty_open_book_is_complete(monkeypatch):
    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 2)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    monkeypatch.setattr(f, 'page', lambda sort, direction, off: [])
    results = {}
    for sort in f.SORTS:
        seen, failed, stats = f.fetch_sort_result(sort, workers=1)
        results[sort] = dict(seen=seen, failed=failed, stats=stats)
    combined = f.combine_sort_results(results)
    assert combined['complete'] is True
    assert combined['union'] == 0
    assert combined['proof']['inferred_total'] == 0


def test_empty_open_book_with_one_unconfirmed_direction_is_incomplete(monkeypatch):
    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 2)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)

    def fake_page(sort, direction, off):
        if direction == 'DESC':
            return None
        return []

    monkeypatch.setattr(f, 'page', fake_page)
    seen, failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    assert seen == {}
    assert failed >= 1
    assert stats['proof']['complete'] is False


def test_open_complete_without_receipt_is_not_canonical(tmp_path):
    out = tmp_path / 'open.jsonl'
    data_path, receipt = f.publish_output(
        str(out), None, [{'asset': 'a'}],
        {'kind': f.KIND, 'complete': True}, complete=True)
    assert data_path == str(out) + '.partial'
    assert receipt['published'] is False
    assert not out.exists()


def test_open_publication_is_one_locked_data_receipt_unit(tmp_path, monkeypatch):
    out = tmp_path / 'open.jsonl'
    receipt_path = tmp_path / 'open.receipt.json'
    barrier = threading.Barrier(2)
    state_lock = threading.Lock()
    active = 0
    max_active = 0
    real_stage = f._stage_bytes

    def slow_stage(path, payload):
        nonlocal active, max_active
        with state_lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.05)
        try:
            return real_stage(path, payload)
        finally:
            with state_lock:
                active -= 1

    monkeypatch.setattr(f, '_stage_bytes', slow_stage)

    def write(asset):
        barrier.wait()
        f.publish_output(
            str(out), str(receipt_path), [{'asset': asset}],
            {'kind': f.KIND, 'complete': True}, complete=True)

    threads = [threading.Thread(target=write, args=(asset,)) for asset in ('a', 'b')]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert max_active == 1
    receipt = json.loads(receipt_path.read_text())
    assert receipt['data_sha256'] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert json.loads(out.read_text())['asset'] in {'a', 'b'}


def test_duplicate_assets_prevent_complete_open_book(monkeypatch):
    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 2)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)

    def fake_page(sort, direction, off):
        if off == 0:
            return [{'asset': 'a'}, {'asset': 'a'}]
        return []

    monkeypatch.setattr(f, 'page', fake_page)
    seen, failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    results = {sort: _proof_result({'a'}) for sort in f.SORTS}
    results['TOKENS'] = dict(seen=seen, failed=failed, stats=stats)
    combined = f.combine_sort_results(results)
    assert stats['directions']['ASC']['duplicate_assets'] == 1
    assert stats['directions']['DESC']['duplicate_assets'] == 1
    assert combined['complete'] is False


def test_open_direction_accounts_for_logical_reads_confirmations_and_retries(
        monkeypatch):
    calls = {}

    def fake_page(sort, direction, off):
        key = (direction, off)
        calls[key] = calls.get(key, 0) + 1
        if off == 0 and calls[key] == 1:
            return None
        if off == 0:
            return [{'asset': 'a'}]
        return []

    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 3)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    monkeypatch.setattr(f, 'page', fake_page)
    _seen, _failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    for direction in ('ASC', 'DESC'):
        dstats = stats['directions'][direction]
        assert dstats['logical_pages'] == len(dstats['page_sizes']) + 1
        assert dstats['pages_fetched'] == (
            dstats['logical_pages'] + dstats['retry_requests'])
        assert dstats['terminal_confirmations'] == 3
        assert dstats['retry_requests'] >= dstats['terminal_confirmations'] - 1
        assert sum(record['requests'] for record in dstats['offset_evidence']) == (
            dstats['pages_fetched'])
        assert sum(record['retries'] for record in dstats['offset_evidence']) == (
            dstats['retry_requests'])


def test_empty_open_view_records_actual_terminal_confirmations(monkeypatch):
    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 3)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    monkeypatch.setattr(f, 'page', lambda sort, direction, off: [])
    _seen, _failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    for direction in ('ASC', 'DESC'):
        dstats = stats['directions'][direction]
        assert dstats['terminal'] is True
        assert dstats['page_sizes'] == []
        assert dstats['logical_pages'] == 1
        assert dstats['terminal_confirmations'] == 3
        assert dstats['pages_fetched'] == 3


def test_open_rejects_nonpositive_empty_confirmations(monkeypatch):
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 0)
    monkeypatch.setattr(f, 'page', lambda sort, direction, off: [])
    with pytest.raises(ValueError):
        f.fetch_sort_result('TOKENS', workers=1)


def test_open_read_page_rejects_nonpositive_empty_confirmations():
    with pytest.raises(ValueError, match='empty_confirmations'):
        f._read_page(
            'TOKENS', 'ASC', 0, lambda *_args: [], 500, 0,
            lambda _seconds: None)


def test_open_rejects_nonpositive_page_retries(monkeypatch):
    monkeypatch.setattr(f, 'MAX_PAGE_RETRIES', 0)
    monkeypatch.setattr(f, 'page', lambda sort, direction, off: [])
    with pytest.raises(ValueError):
        f.fetch_sort_result('TOKENS', workers=1)


def test_open_direction_records_terminal_confirmation_offset(monkeypatch):
    monkeypatch.setattr(f, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(f, 'CAP_ROWS', 4)
    monkeypatch.setattr(f, 'MAX_ROWS', 8)
    monkeypatch.setattr(f, 'EMPTY_CONFIRMATIONS', 3)
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    monkeypatch.setattr(
        f, 'page',
        lambda sort, direction, off: [{'asset': 'a'}] if off == 0 else [])
    _seen, _failed, stats = f.fetch_sort_result('TOKENS', workers=1)
    for direction in ('ASC', 'DESC'):
        dstats = stats['directions'][direction]
        assert dstats['terminal_confirmation_offsets'] == [1]
        assert dstats['terminal_confirmation_offsets'][0] > dstats['page_offsets'][-1]
