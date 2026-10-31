#!/usr/bin/env python3
"""Tests for the target-activity window fetcher."""
import hashlib
import json
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_activity_window as faw


def test_fetch_uses_socks_proxy_and_end_timestamp(monkeypatch):
    seen = {}

    class Result:
        returncode = 0
        stdout = '[]\n200'
        stderr = ''

    def fake_run(cmd, capture_output, text):
        seen['cmd'] = cmd
        return Result()

    monkeypatch.setattr(faw.subprocess, 'run', fake_run)
    assert faw.fetch(1792829808, 500) == []
    cmd = seen['cmd']
    assert '-x' in cmd
    assert cmd[cmd.index('-x') + 1] == faw.PROXY
    assert 'end=1792829808' in cmd[-1]
    assert 'offset=500' in cmd[-1]
    assert 'sortBy=TIMESTAMP' in cmd[-1]
    assert 'sortDirection=DESC' in cmd[-1]


def test_fetch_fails_loudly_after_retries(monkeypatch):
    class Result:
        returncode = 1
        stdout = ''
        stderr = 'network down'

    monkeypatch.setattr(faw.time, 'sleep', lambda _: None)
    monkeypatch.setattr(
        faw.subprocess, 'run', lambda *args, **kwargs: Result())
    try:
        faw.fetch(1, tries=2)
    except RuntimeError as exc:
        assert 'network down' in str(exc)
    else:
        raise AssertionError('expected RuntimeError')


def test_fetch_window_receipt_marks_floor_complete(tmp_path, monkeypatch):
    def fake_fetch(end, offset, tries=4):
        if offset == 0:
            return [dict(timestamp=1000 - i, transactionHash=str(i)) for i in range(10)]
        return []

    monkeypatch.setattr(faw, 'fetch', fake_fetch)
    out = tmp_path / 'activity.jsonl'
    receipt_path = tmp_path / 'receipt.json'
    receipt = faw.fetch_window(
        1000, 400, pages=4, out=str(out), receipt_path=str(receipt_path))
    assert receipt['complete'] is True
    assert receipt['reached_floor'] is True
    assert receipt_path.exists()


def test_fetch_window_receipt_marks_page_cap_incomplete(tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(
        faw, 'fetch',
        lambda end, offset, tries=4: [
            dict(timestamp=1000 - offset - i, transactionHash=f'{offset}-{i}')
            for i in range(2)])
    receipt = faw.fetch_window(
        1000, 0, pages=2, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'receipt.json'))
    assert receipt['complete'] is False
    assert receipt['cap_hit'] is True


def _activity_row(index, timestamp=1000):
    return dict(
        proxyWallet='0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d',
        asset='a1', conditionId='c1', timestamp=timestamp, type='TRADE',
        side='BUY', outcome='Yes', size=1, price=0.5, usdcSize=0.5,
        transactionHash=f'0x{index}')


def test_offset_pagination_preserves_more_than_one_page_at_same_timestamp(
        tmp_path, monkeypatch):
    pages = {
        0: [_activity_row(i, 1000) for i in range(500)],
        500: [_activity_row(i, 1000) for i in range(500, 750)],
        750: [_activity_row(9999, 50)],
    }

    def fake_fetch(end, offset, tries=4):
        return pages.get(offset, [])

    monkeypatch.setattr(faw, 'fetch', fake_fetch)
    receipt = faw.fetch_window(
        1000, 100, pages=4, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is True
    assert receipt['page_offsets'] == [0, 500, 750]
    assert receipt['row_count'] == 750
    assert receipt['oldest_ts'] == 1000
    assert receipt['newest_ts'] == 1000


def test_cross_page_duplicate_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    pages = {
        0: [_activity_row(1, 1000), _activity_row(2, 999)],
        2: [_activity_row(2, 999), _activity_row(3, 50)],
    }
    monkeypatch.setattr(faw, 'fetch', lambda end, offset, tries=4: pages.get(offset, []))
    receipt = faw.fetch_window(
        1000, 100, pages=3, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is False
    assert receipt['cross_page_duplicate_count'] == 1
    assert not (tmp_path / 'activity.jsonl').exists()
    assert (tmp_path / 'activity.jsonl.partial').exists()


def test_identical_rows_inside_one_page_are_preserved(tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    identical = _activity_row(1, 1000)
    pages = {0: [identical, dict(identical)], 2: [_activity_row(3, 50)]}
    monkeypatch.setattr(faw, 'fetch', lambda end, offset, tries=4: pages.get(offset, []))
    receipt = faw.fetch_window(
        1000, 50, pages=3, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is True
    assert receipt['row_count'] == 3


def test_transient_empty_page_is_retried_at_same_offset(tmp_path, monkeypatch):
    calls = {}

    def fake_fetch(end, offset, tries=4):
        calls[offset] = calls.get(offset, 0) + 1
        if offset == 0:
            return [] if calls[offset] == 1 else [_activity_row(1, 1000)]
        if offset == 1:
            return [_activity_row(2, 50)]
        return []

    monkeypatch.setattr(faw, 'fetch', fake_fetch)
    monkeypatch.setattr(faw.time, 'sleep', lambda _: None)
    receipt = faw.fetch_window(
        1000, 100, pages=3, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is True
    assert calls[0] >= 2


def test_incomplete_activity_does_not_overwrite_canonical_output(tmp_path, monkeypatch):
    out = tmp_path / 'activity.jsonl'
    receipt_path = tmp_path / 'activity.receipt.json'
    out.write_text('{"transactionHash":"old"}\n')
    receipt_path.write_text('{"old":true}\n')
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(
        faw, 'fetch',
        lambda end, offset, tries=4: [
            _activity_row(offset + i, 1000) for i in range(2)])
    receipt = faw.fetch_window(
        1000, 100, pages=1, out=str(out),
        receipt_path=str(receipt_path))
    assert receipt['complete'] is False
    assert out.read_text() == '{"transactionHash":"old"}\n'
    assert receipt_path.read_text() == '{"old":true}\n'
    assert (tmp_path / 'activity.jsonl.partial').exists()
    assert (tmp_path / 'activity.receipt.json.partial').exists()


def test_fetch_rejects_json_from_non_2xx_response(monkeypatch):
    class Result:
        returncode = 0
        stdout = '[]\n500'
        stderr = ''

    monkeypatch.setattr(faw.subprocess, 'run', lambda *args, **kwargs: Result())
    monkeypatch.setattr(faw.time, 'sleep', lambda _: None)
    try:
        faw.fetch(1, 0, tries=1)
    except RuntimeError:
        pass
    else:
        raise AssertionError('expected RuntimeError for HTTP 500')


def test_empty_confirmation_oversized_page_fails_closed(tmp_path, monkeypatch):
    calls = {}

    def fake_fetch(end, offset, tries=4):
        calls[offset] = calls.get(offset, 0) + 1
        if calls[offset] == 1:
            return []
        return [_activity_row(i, 50) for i in range(faw.PAGE_LIMIT + 1)]

    monkeypatch.setattr(faw, 'fetch', fake_fetch)
    monkeypatch.setattr(faw.time, 'sleep', lambda _: None)
    receipt = faw.fetch_window(
        1000, 100, pages=1, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is False
    assert receipt['errors']


def test_full_floor_tie_page_continues_until_short_page(tmp_path, monkeypatch):
    pages = {
        0: [_activity_row(i, 1000) for i in range(500)],
        500: [_activity_row(i, 1000) for i in range(500, 600)],
    }
    monkeypatch.setattr(
        faw, 'fetch', lambda end, offset, tries=4: pages.get(offset, []))
    receipt = faw.fetch_window(
        1100, 1000, pages=3, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is True
    assert receipt['row_count'] == 600
    assert receipt['floor_rows'] == 600
    assert receipt['floor_boundary_exhausted'] is True
    assert receipt['short_page_terminal'] is False
    assert receipt['short_page_continued_count'] == 1
    assert receipt['page_offsets'] == [0, 500]
    assert receipt['next_offset'] == 600
    assert receipt['next_offset_proof'] == 'empty_confirmed'
    assert receipt['next_offset_empty_confirmations'] == faw.EMPTY_CONFIRMATIONS


def test_every_short_floor_tie_page_is_continued_before_below_floor_probe(
        tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    floor = 1000
    pages = {
        0: [_activity_row(1, floor), _activity_row(2, floor)],
        2: [_activity_row(3, floor)],
        3: [_activity_row(4, floor)],
        4: [_activity_row(5, floor), _activity_row(6, floor - 1)],
        6: [_activity_row(7, floor - 2)],
    }
    monkeypatch.setattr(
        faw, 'fetch', lambda end, offset, tries=4: pages.get(offset, []))

    receipt = faw.fetch_window(
        floor + 1, floor, pages=8, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))

    assert receipt['complete'] is True
    assert receipt['page_offsets'] == [0, 2, 3, 4, 6]
    assert receipt['row_count'] == 5
    assert receipt['floor_rows'] == 5
    assert receipt['next_offset_proof'] == 'below_floor'
    assert receipt['next_offset'] == 6
    assert receipt['next_offset_size'] == 1
    assert min(receipt['page_timestamps'][-1]) < floor
    assert max(receipt['page_timestamps'][-1]) < floor


def test_empty_activity_view_requires_confirmed_terminal_empty(tmp_path, monkeypatch):
    calls = {}

    def fake_fetch(end, offset, tries=4):
        calls[offset] = calls.get(offset, 0) + 1
        return []

    monkeypatch.setattr(faw, 'fetch', fake_fetch)
    receipt = faw.fetch_window(
        1000, 100, pages=1, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is True
    assert receipt['empty_view'] is True
    assert receipt['terminal_empty_confirmed'] is True
    assert receipt['floor_boundary_exhausted'] is True
    assert receipt['row_count'] == 0
    assert (tmp_path / 'activity.jsonl').exists()


def test_empty_activity_view_without_confirmation_is_incomplete(tmp_path, monkeypatch):
    def fake_fetch(end, offset, tries=4):
        if offset == 0:
            raise RuntimeError('network unavailable')
        return []

    monkeypatch.setattr(faw, 'fetch', fake_fetch)
    monkeypatch.setattr(faw.time, 'sleep', lambda _: None)
    receipt = faw.fetch_window(
        1000, 100, pages=1, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is False
    assert receipt['empty_view'] is False


def test_empty_activity_view_is_complete_after_crossing_below_floor(
        tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    calls = {}

    def fake_fetch(end, offset, tries=4):
        calls[offset] = calls.get(offset, 0) + 1
        if offset == 0:
            return [_activity_row(1, 50)]
        return []

    monkeypatch.setattr(
        faw, 'fetch', fake_fetch)
    receipt = faw.fetch_window(
        1000, 100, pages=2, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is True
    assert receipt['empty_view'] is True
    assert receipt['floor_boundary_exhausted'] is True
    assert receipt['oldest_seen_ts'] == 50
    assert receipt['row_count'] == 0
    assert receipt['page_offsets'] == [0]
    assert calls[1] >= 1


def test_below_floor_boundary_probe_rejects_later_in_window_row(
        tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    calls = {}
    pages = {0: [_activity_row(1, 50)], 1: [_activity_row(2, 900)]}

    def fake_fetch(end, offset, tries=4):
        calls[offset] = calls.get(offset, 0) + 1
        return pages.get(offset, [])

    monkeypatch.setattr(faw, 'fetch', fake_fetch)
    receipt = faw.fetch_window(
        1000, 100, pages=4, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert calls[1] >= 1
    assert receipt['page_offsets'][:2] == [0, 1]
    assert receipt['complete'] is False
    assert receipt['global_timestamps_descending'] is False


def test_below_floor_probe_page_with_only_older_rows_can_terminate(
        tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    pages = {0: [_activity_row(1, 50)], 1: [_activity_row(2, 40)]}
    monkeypatch.setattr(
        faw, 'fetch', lambda end, offset, tries=4: pages.get(offset, []))
    receipt = faw.fetch_window(
        1000, 100, pages=3, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is True
    assert receipt['page_offsets'] == [0, 1]
    assert receipt['next_offset'] == 1
    assert receipt['next_offset_proof'] == 'below_floor'
    assert receipt['offset_evidence'][-1]['offset'] == receipt['next_offset']
    assert receipt['row_count'] == 0


def test_activity_complete_without_receipt_is_not_canonical(tmp_path):
    out = tmp_path / 'activity.jsonl'
    data_path, receipt = faw.publish_output(
        str(out), None, [], {'kind': faw.KIND, 'complete': True}, complete=True)
    assert data_path == str(out) + '.partial'
    assert receipt['published'] is False
    assert not out.exists()


def test_activity_publication_is_one_locked_data_receipt_unit(tmp_path, monkeypatch):
    out = tmp_path / 'activity.jsonl'
    receipt_path = tmp_path / 'activity.receipt.json'
    barrier = threading.Barrier(2)
    state_lock = threading.Lock()
    active = 0
    max_active = 0
    real_stage = faw._stage_bytes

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

    monkeypatch.setattr(faw, '_stage_bytes', slow_stage)

    def write(index):
        barrier.wait()
        faw.publish_output(
            str(out), str(receipt_path), [_activity_row(index, 1000)],
            {'kind': faw.KIND, 'complete': True}, complete=True)

    threads = [threading.Thread(target=write, args=(index,)) for index in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert max_active == 1
    receipt = json.loads(receipt_path.read_text())
    assert receipt['data_sha256'] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert json.loads(out.read_text())['transactionHash'] in {'0x1', '0x2'}


def test_short_page_above_floor_continues_to_confirmed_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    pages = {
        0: [_activity_row(1, 1000)],
        1: [_activity_row(2, 900)],
    }
    monkeypatch.setattr(faw, 'fetch', lambda end, offset, tries=4: pages.get(offset, []))
    receipt = faw.fetch_window(
        1000, 100, pages=5, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is True
    assert receipt['short_page_terminal'] is False
    assert receipt['short_page_continued_count'] == 2
    assert receipt['page_offsets'] == [0, 1]
    assert receipt['next_offset'] == 2
    assert receipt['next_offset_proof'] == 'empty_confirmed'


def test_short_page_above_floor_without_terminal_proof_is_incomplete(
        tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(
        faw, 'fetch',
        lambda end, offset, tries=4: [_activity_row(offset + 1, 1000)])
    receipt = faw.fetch_window(
        1000, 100, pages=1, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is False
    assert receipt['cap_hit'] is True
    assert receipt['short_page_continued_count'] == 1
    assert receipt['next_offset_proof'] is None


def test_activity_rejects_nonmonotonic_timestamps_within_page(
        tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 3)
    monkeypatch.setattr(
        faw, 'fetch',
        lambda end, offset, tries=4: [
            _activity_row(1, 900), _activity_row(2, 1000), _activity_row(3, 800)])
    receipt = faw.fetch_window(
        1000, 100, pages=2, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is False
    assert receipt['page_timestamps_descending'] is False
    assert any('monotonic' in error or 'descending' in error for error in receipt['errors'])


def test_activity_rejects_nonmonotonic_timestamps_across_pages(
        tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    pages = {0: [_activity_row(1, 900)], 1: [_activity_row(2, 950)]}
    monkeypatch.setattr(faw, 'fetch', lambda end, offset, tries=4: pages.get(offset, []))
    receipt = faw.fetch_window(
        1000, 100, pages=3, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'))
    assert receipt['complete'] is False
    assert receipt['global_timestamps_descending'] is False


def test_activity_receipt_accounts_for_confirmations_and_retries(
        tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(faw, 'EMPTY_CONFIRMATIONS', 3)
    pages = {0: [_activity_row(1, 1000), _activity_row(2, 900)]}
    monkeypatch.setattr(faw, 'fetch', lambda end, offset, tries=4: pages.get(offset, []))
    receipt = faw.fetch_window(
        1000, 100, pages=3, out=str(tmp_path / 'activity.jsonl'),
        receipt_path=str(tmp_path / 'activity.receipt.json'),
        empty_confirmations=3)
    assert receipt['complete'] is True
    assert receipt['logical_pages'] == 2
    assert receipt['pages_fetched'] == receipt['logical_pages'] + receipt['retry_requests']
    assert receipt['next_offset_empty_confirmations'] == 3
    assert receipt['terminal_confirmations'] == 3
    assert sum(record['requests'] for record in receipt['offset_evidence']) == (
        receipt['pages_fetched'])
    assert sum(record['retries'] for record in receipt['offset_evidence']) == (
        receipt['retry_requests'])
    assert sum(record['empty_responses'] for record in receipt['offset_evidence']) == (
        receipt['empty_responses'])
    assert [ts for page in receipt['page_timestamps'] for ts in page] == [1000, 900]


@pytest.mark.parametrize('kwargs', [
    {'pages': 0},
    {'empty_confirmations': 0},
])
def test_activity_rejects_nonpositive_safety_knobs(tmp_path, kwargs):
    with pytest.raises(ValueError):
        faw.fetch_window(
            1000, 100, kwargs.pop('pages', 1),
            out=str(tmp_path / 'activity.jsonl'),
            receipt_path=str(tmp_path / 'activity.receipt.json'),
            fetch_fn=lambda end, offset, tries=4: [],
            **kwargs)


def test_activity_read_page_rejects_nonpositive_empty_confirmations():
    with pytest.raises(ValueError, match='empty_confirmations'):
        faw._read_page(
            1000, 0, lambda *_args, **_kwargs: [], lambda _seconds: None,
            4, 0)


def test_activity_rejects_nonpositive_page_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(faw, 'PAGE_RETRIES', 0)
    with pytest.raises(ValueError):
        faw.fetch_window(
            1000, 100, 1, out=str(tmp_path / 'activity.jsonl'),
            receipt_path=str(tmp_path / 'activity.receipt.json'),
            fetch_fn=lambda end, offset, tries=4: [])
