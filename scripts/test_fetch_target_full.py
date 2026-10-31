#!/usr/bin/env python3
"""Tests for target closed-position union and pagination-hole detection."""
import hashlib
import json
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_target_full as f
import target_snapshot as ts


def test_merge_keeps_old_only_and_counts_new_assets():
    old = [{'asset': 'a', 'v': 1}, {'asset': 'b', 'v': 2}]
    new = [{'asset': 'b', 'v': 3}, {'asset': 'c', 'v': 4}]
    merged, added = f.merge_rows(old, new)
    assert set(merged) == {'a', 'b', 'c'}
    assert merged['a']['v'] == 1
    assert merged['b']['v'] == 3
    assert added == 1


def test_merge_ignores_rows_without_asset():
    merged, added = f.merge_rows([], [{'asset': 'a'}, {'v': 1}, {}])
    assert set(merged) == {'a'}
    assert added == 1


def test_trailing_empty_pages_are_not_holes():
    holes, last = f.page_holes({0: [1], 50: [2], 100: [], 150: []})
    assert holes == []
    assert last == 50


def test_interior_empty_page_is_a_hole():
    holes, last = f.page_holes({0: [1], 50: [], 100: [2], 150: []})
    assert holes == [50]
    assert last == 100


def test_all_empty_pages_are_incomplete():
    holes, last = f.page_holes({0: [], 50: []})
    assert holes == []
    assert last is None


if __name__ == '__main__':
    raise SystemExit('run with pytest')


def test_pagination_completion_fails_near_configured_cap():
    verified = dict(
        terminal_verified=True,
        terminal_offsets=[1500, 1550],
        terminal_requests=6,
        terminal_confirmations=6,
    )
    assert f.pagination_complete(
        [], last=1000, max_offset=5000, limit=500, **verified)
    assert not f.pagination_complete([], last=4000, max_offset=5000, limit=500)
    assert not f.pagination_complete([1500], last=4000, max_offset=5000, limit=500)


def test_pagination_completion_defaults_to_unverified_terminal():
    kwargs = dict(
        last=1000,
        max_offset=5000,
        limit=500,
        terminal_offsets=[1500, 1550],
        terminal_requests=6,
        terminal_confirmations=6,
    )
    assert f.pagination_complete([], **kwargs) is False
    assert f.pagination_complete([], terminal_verified=True, **kwargs) is True
    assert f.pagination_complete(
        [], last=1000, max_offset=5000, limit=500,
        terminal_verified=True, terminal_requests=6,
        terminal_confirmations=6) is False


def test_pagination_completion_rejects_nonpositive_confirmations():
    with pytest.raises(ValueError, match='empty_confirmations'):
        f.pagination_complete(
            [], last=1000, max_offset=5000, limit=500,
            terminal_verified=True, empty_confirmations=0)


def test_confirm_empty_rejects_nonpositive_confirmations():
    with pytest.raises(ValueError, match='empty_confirmations'):
        f._confirm_empty(
            0, lambda _off: [], lambda _seconds: None, 0)


def test_scan_closed_rejects_unresolved_tail_failure():
    def fake_page(off):
        if off == 0:
            return [{'asset': 'a'}]
        if off == 150:
            return None
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)
    assert result['complete'] is False
    assert 150 in result['unresolved_failures']
    assert result['terminal_verified'] is True


def test_scan_closed_retries_empty_terminal_page_until_rows_appear():
    calls = {}

    def fake_page(off):
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [{'asset': f'a{i}'} for i in range(f.LIMIT)]
        if off == 50:
            return [] if calls[off] == 1 else [{'asset': 'b'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)
    assert 'a0' in {row['asset'] for row in result['rows']}
    assert 'b' in {row['asset'] for row in result['rows']}
    assert result['last_page'] == 50
    assert result['terminal_verified'] is True
    assert result['complete'] is True


def test_scan_closed_requires_two_verified_terminal_pages():
    def fake_page(off):
        if off == 0:
            return [{'asset': 'a'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)
    assert result['terminal_offsets'] == [1, 51]
    assert result['terminal_verified'] is True
    assert result['complete'] is True


def test_scan_closed_status_counts_cover_only_requested_offsets():
    def fake_page(off):
        if off == 0:
            return [{'asset': 'a'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)
    assert result['pages_requested'] == 20
    assert result['terminal_offsets'] == [1, 51]
    assert result['pages_nonempty'] == 1
    assert result['pages_empty'] == 19
    assert result['pages_nonempty'] + result['pages_empty'] == 20


def test_terminal_empty_confirmation_network_error_is_not_verified():
    calls = {}

    def fake_page(off):
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [{'asset': 'a'}]
        if off == 1 and calls[off] == 2:
            return None
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2,
        empty_confirmations=3)
    assert result['complete'] is False
    assert result['terminal_verified'] is False
    assert 1 in result['unresolved_failures']


def test_closed_http_500_json_list_is_not_a_page(monkeypatch):
    class Result:
        returncode = 0
        stdout = '[]\n500'
        stderr = ''

    monkeypatch.setattr(
        f.subprocess, 'run', lambda *args, **kwargs: Result())
    monkeypatch.setattr(f.time, 'sleep', lambda _: None)
    assert f.curl_json('https://example.invalid', retries=1) is None


def test_scan_closed_rejects_malformed_page_instead_of_dropping_row():
    def fake_page(off):
        if off == 0:
            return [{'asset': 'a'}, {'not_an_asset': True}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=1)
    assert result['complete'] is False
    assert 0 in result['unresolved_failures']


def test_retried_empty_tail_is_recorded_and_terminal_confirmed():
    calls = {}

    def fake_page(off):
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [{'asset': f'a{i}'} for i in range(f.LIMIT)]
        if off == 50 and calls[off] == 1:
            raise RuntimeError('rate limited')
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)
    assert result['complete'] is True
    assert result['recovered_empty_failures'] == []
    assert result['terminal_offsets'] == [50, 100]
    assert result['terminal_verified'] is True


def test_retried_empty_outside_verified_terminal_offsets_fails_closed():
    calls = {}

    def fake_page(off):
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [{'asset': f'a{i}'} for i in range(f.LIMIT)]
        if off == 150 and calls[off] == 1:
            raise RuntimeError('rate limited')
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)
    assert result['recovered_empty_failures'] == [150]
    assert 150 not in result['terminal_offsets']
    assert result['complete'] is False
    assert 150 in result['unresolved_failures']
    assert result['ignored_far_tail_recovered_empty_failures'] == [150]


def test_short_page_and_fixed_boundary_rows_are_reprobed():
    def fake_page(off):
        if off == 0:
            return [{'asset': 'a'}]
        if off == 50:
            return [{'asset': 'b'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)
    assert result['complete'] is True
    assert result['fixed_boundary_probe_offsets'] == [50, 100]
    assert result['nonterminal_short_page_offsets'] == []


def test_short_page_probes_actual_continuation_before_later_boundary_rows():
    calls = {}

    def fake_page(off):
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [{'asset': 'short-a'}]
        if off == 1:
            return [{'asset': 'continuation-b'}]
        if off == 50:
            return [{'asset': 'late-boundary-c'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)

    assert result['complete'] is True
    assert {row['asset'] for row in result['rows']} == {
        'short-a', 'continuation-b', 'late-boundary-c'}
    assert calls[1] >= 1
    assert result['continuation_page_offsets'] == [1]
    assert result['fixed_boundary_probe_offsets'] == [50, 100]


def test_every_short_page_continuation_is_probed_until_terminal():
    calls = {}

    def fake_page(off):
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [{'asset': 'a'}]
        if off == 1:
            return [{'asset': 'b'}, {'asset': 'c'}]
        if off == 3:
            return [{'asset': 'd'}]
        if off == 50:
            return [{'asset': 'boundary'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)

    assert result['complete'] is True
    assert result['continuation_page_offsets'] == [1, 3]
    assert result['continuation_probe_offsets'] == [1, 3, 4, 51]
    assert result['continuation_probe_requests'] == [1, 1, 3, 3]
    assert result['continuation_probe_confirmations'] == [0, 0, 3, 3]
    assert {row['asset'] for row in result['rows']} == {
        'a', 'b', 'c', 'd', 'boundary'}
    assert calls[4] == 3
    assert calls[51] == 6


def test_short_page_continuation_rows_after_transient_empty_are_included():
    calls = {}

    def fake_page(off):
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [{'asset': 'a'}]
        if off == 1:
            return [] if calls[off] == 1 else [{'asset': 'b'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)

    assert result['complete'] is True
    assert {row['asset'] for row in result['rows']} == {'a', 'b'}
    assert result['continuation_page_offsets'] == [1]
    assert result['continuation_probe_offsets'] == [1, 2]
    assert result['continuation_probe_requests'] == [2, 3]
    assert result['continuation_probe_confirmations'] == [1, 3]


def test_duplicate_asset_within_page_fails_closed():
    def fake_page(off):
        if off == 0:
            return [{'asset': 'a'}, {'asset': 'a'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=1)
    assert result['complete'] is False
    assert result['duplicate_assets'] == 1
    assert 0 in result['duplicate_asset_offsets']


def test_duplicate_asset_across_pages_fails_closed():
    def fake_page(off):
        if off == 0:
            return [{'asset': 'a'}]
        if off == 50:
            return [{'asset': 'a'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=1)
    assert result['complete'] is False
    assert result['duplicate_assets'] == 1
    assert result['cross_page_duplicate_assets'] == 1


def test_oversized_closed_page_fails_closed():
    def fake_page(off):
        if off == 0:
            return [{'asset': f'a{i}'} for i in range(f.LIMIT + 1)]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=1)
    assert result['complete'] is False
    assert 0 in result['unresolved_failures']
    assert any('oversized' in error or 'limit' in error for error in result['errors'])


def test_closed_receipt_accounts_for_all_request_classes():
    def fake_page(off):
        if off == 0:
            return [{'asset': 'a'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=2)
    assert result['complete'] is True
    assert result['page_offsets'] == list(range(0, 1000, 50))
    assert len(result['page_sizes']) == result['pages_requested']
    assert len(result['page_hashes']) == result['pages_requested']
    assert result['terminal_requests'] == (
        result['terminal_confirm_pages'] * result['empty_confirmations'])
    assert result['terminal_confirmations'] == result['terminal_requests']
    assert result['pages_fetched'] == (
        result['pages_requested'] + result['retry_requests'] +
        result['terminal_requests'])


def test_empty_closed_history_can_complete_with_terminal_confirmation():
    result = f.scan_closed(
        1000, fetch_page=lambda off: [], workers=1,
        sleep_fn=lambda _: None, max_retries=2)
    assert result['empty_history'] is True
    assert result['last_page'] is None
    assert result['terminal_offsets'] == [0, 50]
    assert result['terminal_verified'] is True
    assert result['complete'] is True


@pytest.mark.parametrize('kwargs', [
    {'empty_confirmations': 0},
    {'terminal_confirm_pages': 0},
    {'max_retries': 0},
])
def test_closed_scan_rejects_nonpositive_safety_knobs(kwargs):
    with pytest.raises(ValueError):
        f.scan_closed(
            1000, fetch_page=lambda off: [], workers=1,
            sleep_fn=lambda _: None, **kwargs)


def _complete_scan(rows):
    page_offsets = list(range(0, 80000, 50))
    page_sizes = [len(rows)] + [0] * (len(page_offsets) - 1)
    page_asset_ids = [sorted(row['asset'] for row in rows)] + [
        [] for _ in range(len(page_offsets) - 1)]
    page_hashes = [f._page_sha256(rows)] + [
        f._page_sha256([]) for _ in range(len(page_offsets) - 1)]
    terminal_confirmations = f.EMPTY_CONFIRMATIONS * f.TERMINAL_CONFIRM_PAGES
    terminal_start = len(rows) if rows else 0
    terminal_offsets = [
        terminal_start + 50 * step
        for step in range(f.TERMINAL_CONFIRM_PAGES)
    ]
    continuation_pages = []
    fixed_boundary_offsets = [50] if 0 < len(rows) < 50 else []
    fixed_boundary_requests = []
    fixed_boundary_confirmations = []
    continuation_probe_offsets = (
        [terminal_start] if 0 < len(rows) < 50 else [])
    continuation_probe_requests = [
        f.EMPTY_CONFIRMATIONS] * len(continuation_probe_offsets)
    continuation_probe_confirmations = [
        f.EMPTY_CONFIRMATIONS] * len(continuation_probe_offsets)
    evidence_by_offset = {
        off: dict(offset=off, initial_requests=1, retry_requests=0,
                  terminal_probe_requests=0, terminal_confirmations=0,
                  empty_responses=0, requests=1)
        for off in page_offsets
    }
    for off in fixed_boundary_offsets:
        evidence_by_offset[off]['retry_requests'] += f.EMPTY_CONFIRMATIONS
        evidence_by_offset[off]['empty_responses'] += f.EMPTY_CONFIRMATIONS
        evidence_by_offset[off]['requests'] += f.EMPTY_CONFIRMATIONS
        fixed_boundary_requests.append(f.EMPTY_CONFIRMATIONS)
        fixed_boundary_confirmations.append(f.EMPTY_CONFIRMATIONS)
    for off in continuation_probe_offsets:
        record = evidence_by_offset.setdefault(
            off, dict(offset=off, initial_requests=0, retry_requests=0,
                      terminal_probe_requests=0, terminal_confirmations=0,
                      empty_responses=0, requests=0))
        record['retry_requests'] += f.EMPTY_CONFIRMATIONS
        record['empty_responses'] += f.EMPTY_CONFIRMATIONS
        record['requests'] += f.EMPTY_CONFIRMATIONS
    for off in terminal_offsets:
        record = evidence_by_offset.setdefault(
            off, dict(offset=off, initial_requests=0, retry_requests=0,
                      terminal_probe_requests=0, terminal_confirmations=0,
                      empty_responses=0, requests=0))
        record['terminal_probe_requests'] += f.EMPTY_CONFIRMATIONS
        record['terminal_confirmations'] += f.EMPTY_CONFIRMATIONS
        record['empty_responses'] += f.EMPTY_CONFIRMATIONS
        record['requests'] += f.EMPTY_CONFIRMATIONS
    offset_evidence = [evidence_by_offset[off]
                       for off in sorted(evidence_by_offset)]
    return dict(
        rows=rows,
        pages_requested=1600,
        pages_fetched=(
            1600 + sum(fixed_boundary_requests) +
            sum(continuation_probe_requests) + terminal_confirmations),
        pages_nonempty=1,
        pages_empty=1599,
        pages_retried=(sum(fixed_boundary_requests) +
                       sum(continuation_probe_requests)),
        retry_requests=(sum(fixed_boundary_requests) +
                        sum(continuation_probe_requests)),
        page_offsets=page_offsets,
        page_sizes=page_sizes,
        page_asset_ids=page_asset_ids,
        page_hashes=page_hashes,
        page_hashes_sha256=hashlib.sha256(
            '\n'.join(page_hashes).encode('utf-8')).hexdigest(),
        continuation_page_offsets=[],
        continuation_page_sizes=[],
        continuation_page_asset_ids=[],
        continuation_page_hashes=[],
        continuation_pages=continuation_pages,
        continuation_pages_sha256=hashlib.sha256(b'[]').hexdigest(),
        offset_evidence=offset_evidence,
        fixed_boundary_probe_offsets=fixed_boundary_offsets,
        fixed_boundary_probe_requests=fixed_boundary_requests,
        fixed_boundary_probe_confirmations=fixed_boundary_confirmations,
        continuation_probe_offsets=continuation_probe_offsets,
        continuation_probe_requests=continuation_probe_requests,
        continuation_probe_confirmations=continuation_probe_confirmations,
        terminal_requests=terminal_confirmations,
        terminal_confirmations=terminal_confirmations,
        terminal_offset_requests=[f.EMPTY_CONFIRMATIONS] * f.TERMINAL_CONFIRM_PAGES,
        terminal_offset_confirmations=[f.EMPTY_CONFIRMATIONS] * f.TERMINAL_CONFIRM_PAGES,
        empty_confirmations=f.EMPTY_CONFIRMATIONS,
        terminal_confirm_pages=f.TERMINAL_CONFIRM_PAGES,
        max_retries=5,
        initial_failures=[],
        recovered_failures=[],
        recovered_empty_failures=[],
        ignored_far_tail_recovered_empty_failures=[],
        unresolved_failures=[],
        rows_fetched=len(rows),
        last_page=0 if rows else None,
        empty_history=not rows,
        short_page_offsets=[0] if 0 < len(rows) < 50 else [],
        continuation_short_page_offsets=[],
        nonterminal_short_page_offsets=[],
        duplicate_assets=0,
        duplicate_asset_offsets=[],
        cross_page_duplicate_assets=0,
        cross_page_duplicate_offsets=[],
        oversized_page_offsets=[],
        holes=[],
        hole_count=0,
        terminal_offsets=terminal_offsets,
        terminal_verified=True,
        errors=[],
        complete=True,
    )


def test_repeated_old_only_history_receipt_describes_published_output(
        tmp_path, monkeypatch):
    out = tmp_path / 'closed.jsonl'
    receipt_path = tmp_path / 'closed.receipt.json'
    existing = [{'asset': 'a', 'v': 1}, {'asset': 'b', 'v': 2}]
    fetched = [{'asset': 'b', 'v': 3}]
    f.merge_and_publish(
        str(out), str(receipt_path), existing, _complete_scan(existing),
        max_offset=80000)
    monkeypatch.setattr(f, 'scan_closed', lambda *args, **kwargs: _complete_scan(fetched))
    monkeypatch.setattr(sys, 'argv', [
        'fetch_target_full.py', '--out', str(out), '--receipt', str(receipt_path)])

    f.main()

    receipt = json.loads(receipt_path.read_text())
    published = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(published) == 2
    assert receipt['rows_fetched'] == 2
    assert receipt['unique_rows'] == 2
    assert receipt['published_rows'] == 2
    assert receipt['fresh_rows_fetched'] == 1
    assert receipt['existing_rows'] == 2
    assert receipt['new_assets'] == 0
    expected = ts.receipt_expectations('2026-10-30T12:00:00Z')['closed']
    ts._validate_closed_receipt(
        receipt, expected, published, str(out), hashlib.sha256(out.read_bytes()).hexdigest())


def test_closed_incomplete_publication_preserves_canonical_pair(tmp_path):
    out = tmp_path / 'closed.jsonl'
    receipt_path = tmp_path / 'closed.receipt.json'
    out.write_text('{"asset":"old"}\n')
    receipt_path.write_text('{"old":true}\n')
    f.publish_output(
        str(out), str(receipt_path), [{'asset': 'partial'}],
        {'kind': f.KIND, 'complete': False}, complete=False)
    assert out.read_text() == '{"asset":"old"}\n'
    assert receipt_path.read_text() == '{"old":true}\n'
    assert (tmp_path / 'closed.jsonl.partial').exists()
    assert (tmp_path / 'closed.receipt.json.partial').exists()


def test_closed_complete_without_receipt_is_not_canonical(tmp_path):
    out = tmp_path / 'closed.jsonl'
    data_path, receipt = f.publish_output(
        str(out), None, [{'asset': 'a'}],
        {'kind': f.KIND, 'complete': True}, complete=True)
    assert data_path == str(out) + '.partial'
    assert receipt['published'] is False
    assert not out.exists()


def test_closed_publication_is_one_locked_data_receipt_unit(tmp_path, monkeypatch):
    out = tmp_path / 'closed.jsonl'
    receipt_path = tmp_path / 'closed.receipt.json'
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


def test_closed_read_modify_write_prevents_lost_updates(tmp_path, monkeypatch):
    out = tmp_path / 'closed.jsonl'
    receipt_path = tmp_path / 'closed.receipt.json'
    real_read = f._read_existing_rows

    def slow_read(path):
        rows = real_read(path)
        time.sleep(0.1)
        return rows

    monkeypatch.setattr(f, '_read_existing_rows', slow_read)

    def write(asset):
        f.merge_and_publish(
            str(out), str(receipt_path), [{'asset': asset}],
            _complete_scan([{'asset': asset}]), max_offset=80000)

    threads = [threading.Thread(target=write, args=(asset,)) for asset in ('a', 'b')]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    published = {json.loads(line)['asset'] for line in out.read_text().splitlines()}
    assert published == {'a', 'b'}


def test_existing_closed_history_duplicate_assets_fail_closed(tmp_path):
    out = tmp_path / 'closed.jsonl'
    receipt_path = tmp_path / 'closed.receipt.json'
    seeded = [{'asset': 'a'}, {'asset': 'b'}]
    f.merge_and_publish(
        str(out), str(receipt_path), seeded, _complete_scan(seeded),
        max_offset=80000)
    out.write_text('{"asset":"a"}\n{"asset":"a"}\n')
    with pytest.raises(ValueError, match='duplicate'):
        f.merge_and_publish(
            str(out), str(receipt_path), [{'asset': 'b'}],
            _complete_scan([{'asset': 'b'}]), max_offset=80000)


def test_short_terminal_page_without_actual_next_offset_proof_is_incomplete():
    def fake_page(off):
        if off == 0:
            return [{'asset': 'a'}]
        if off in (1, 51):
            return None
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=1)
    assert result['complete'] is False
    assert result['continuation_probe_offsets'] == [1]
    assert result['unresolved_failures'] == [1]
    assert result['terminal_verified'] is False


def test_short_page_continuation_includes_rows_at_actual_next_offset():
    calls = {}

    def fake_page(off):
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [{'asset': 'a'}]
        if off == 1:
            return [{'asset': 'b'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=1)
    assert result['complete'] is True
    assert {row['asset'] for row in result['rows']} == {'a', 'b'}
    assert result['continuation_page_offsets'] == [1]
    assert result['terminal_offsets'] == [2, 52]
    assert calls[1] >= 1
    assert sum(record['requests'] for record in result['offset_evidence']) == (
        result['pages_fetched'])
    continuation_evidence = next(
        record for record in result['offset_evidence'] if record['offset'] == 1)
    assert continuation_evidence['retry_requests'] == 1


def test_short_page_reprobes_next_fixed_boundary_and_includes_late_rows():
    calls = {}

    def fake_page(off):
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [{'asset': 'a1'}]
        if off == 1:
            return [{'asset': f'a{i}'} for i in range(2, 12)]
        if off == 50:
            return [] if calls[off] == 1 else [{'asset': 'late'}]
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=1)
    assert calls[50] >= 2
    assert result['complete'] is True
    assert {'a1', 'late'} <= {row['asset'] for row in result['rows']}
    assert result['continuation_page_offsets'] == [1]
    assert result['fixed_boundary_probe_offsets'] == [50, 100]
    assert result['terminal_offsets'] == [51, 101]
    assert result['fixed_boundary_probe_requests'] == [1, 3]
    assert result['fixed_boundary_probe_confirmations'] == [0, 3]


def test_short_page_continuation_without_terminal_proof_fails_closed():
    def fake_page(off):
        if off == 0:
            return [{'asset': 'a'}]
        if off == 1:
            return [{'asset': 'b'}]
        if off == 2:
            return None
        return []

    result = f.scan_closed(
        1000, fetch_page=fake_page, workers=1,
        sleep_fn=lambda _: None, max_retries=1)
    assert result['complete'] is False
    assert {row['asset'] for row in result['rows']} == {'a', 'b'}
    assert result['continuation_page_offsets'] == [1]
    assert result['terminal_verified'] is False


def test_closed_merge_rejects_uncommitted_existing_rows(tmp_path):
    out = tmp_path / 'closed.jsonl'
    receipt_path = tmp_path / 'closed.receipt.json'
    out.write_text('{"asset":"old_uncommitted"}\n')
    with pytest.raises(ValueError, match='receipt|uncommitted|canonical'):
        f.merge_and_publish(
            str(out), str(receipt_path), [{'asset': 'new'}],
            _complete_scan([{'asset': 'new'}]), max_offset=80000)
    assert 'old_uncommitted' in out.read_text()
