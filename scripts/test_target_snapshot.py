#!/usr/bin/env python3
"""Tests for atomic same-time target snapshots."""
import concurrent.futures
import hashlib
import json
import os
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_snapshot as ts


TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'


def row(**overrides):
    out = dict(
        proxyWallet=TARGET, asset='a1', conditionId='c1', outcome='Yes',
        avgPrice=0.4, totalBought=10, realizedPnl=1.0, cashPnl=0.0,
        initialValue=4.0, currentValue=5.0, curPrice=1.0, size=10.0,
        endDate='2026-10-30',
        timestamp=100,
    )
    out.update(overrides)
    return out


def activity(row_type='TRADE', **overrides):
    out = dict(
        proxyWallet=TARGET, transactionHash='0xtx', asset='a1', conditionId='c1',
        timestamp=1793361600, type=row_type, side='BUY', outcome='Yes', size=5,
        price=0.2, usdcSize=1.0,
    )
    out.update(overrides)
    return out


def write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(r, separators=(',', ':')) + '\n' for r in rows))


def make_fake_runner(payloads, fail_on=None, receipts=None,
                     end='2026-10-30T12:00:00Z', window_hours=24.0):
    overrides = receipts or {}
    fixture_lock = threading.Lock()

    def runner(cmd, **kwargs):
        path = str(cmd[cmd.index('--out') + 1])
        name = os.path.basename(path)
        if fail_on == name:
            return type('P', (), {'returncode': 1, 'stdout': '', 'stderr': 'boom'})()
        out_dir = Path(path).parent
        out_dir.mkdir(parents=True, exist_ok=True)
        paths = {
            'closed': out_dir / 'closed.jsonl',
            'open': out_dir / 'open.jsonl',
            'activity': out_dir / 'activity.jsonl',
        }
        for key, filename in ts.OUTPUT_NAMES.items():
            write_jsonl(paths[key], payloads[filename])
        if '--receipt' in cmd:
            receipt_path = str(cmd[cmd.index('--receipt') + 1])
            key = name.replace('.jsonl', '')
            receipt = dict(strict_receipts(paths, end=end, window_hours=window_hours)[key])
            if name in overrides:
                receipt.update(overrides[name])
            Path(receipt_path).write_text(json.dumps(receipt))
        return type('P', (), {'returncode': 0, 'stdout': '', 'stderr': ''})()
    return runner


def test_manifest_counts_overlap_types_and_hashes(tmp_path):
    closed = tmp_path / 'closed.jsonl'
    opened = tmp_path / 'open.jsonl'
    acts = tmp_path / 'activity.jsonl'
    write_jsonl(closed, [row(asset='shared', conditionId='c1', realizedPnl=2.0)])
    write_jsonl(opened, [
        row(asset='shared', conditionId='c1', realizedPnl=0.5, cashPnl=-0.25),
        row(asset='open2', conditionId='c2', outcome='No', avgPrice=0.6,
            realizedPnl=0.0, cashPnl=0.1),
    ])
    write_jsonl(acts, [
        activity(transactionHash='0x1', type='TRADE'),
        activity(transactionHash='0x2', type='MERGE', side='', size=5, price=0,
                 usdcSize=5.0),
        activity(transactionHash='0x3', type='REDEEM', side='', size=5, price=0,
                 usdcSize=5.0),
    ])
    manifest = ts.build_manifest(
        str(closed), str(opened), str(acts),
        capture_started_utc='2026-10-30T12:00:00Z',
        capture_finished_utc='2026-10-30T12:01:00Z',
        capture_end_utc='2026-10-30T12:00:00Z',
    )
    assert manifest['closed']['rows'] == 1
    assert manifest['open']['rows'] == 2
    assert manifest['overlap']['assets'] == 1
    assert manifest['overlap']['conditions'] == 1
    assert manifest['open']['realized'] == 0.5
    assert manifest['open']['cash_pnl'] == -0.15
    assert manifest['activity']['types']['TRADE'] == 1
    assert manifest['activity']['types']['MERGE'] == 1
    assert manifest['activity']['buy_usdc'] == 1.0
    assert manifest['activity']['merge_usdc'] == 5.0
    assert manifest['activity']['redeem_usdc'] == 5.0
    assert len(manifest['files']['closed']['sha256']) == 64


def test_manifest_rejects_wrong_wallet(tmp_path):
    closed = tmp_path / 'closed.jsonl'
    opened = tmp_path / 'open.jsonl'
    acts = tmp_path / 'activity.jsonl'
    write_jsonl(closed, [row(proxyWallet='0xother')])
    write_jsonl(opened, [row(asset='a2')])
    write_jsonl(acts, [activity()])
    with pytest.raises(ValueError, match='wallet'):
        ts.build_manifest(str(closed), str(opened), str(acts),
                          '2026-10-30T12:00:00Z',
                          '2026-10-30T12:01:00Z',
                          '2026-10-30T12:00:00Z')


def test_manifest_rejects_duplicate_assets(tmp_path):
    closed = tmp_path / 'closed.jsonl'
    opened = tmp_path / 'open.jsonl'
    acts = tmp_path / 'activity.jsonl'
    write_jsonl(closed, [row(), row()])
    write_jsonl(opened, [row(asset='a2')])
    write_jsonl(acts, [activity()])
    with pytest.raises(ValueError, match='duplicate'):
        ts.build_manifest(str(closed), str(opened), str(acts),
                          '2026-10-30T12:00:00Z',
                          '2026-10-30T12:01:00Z',
                          '2026-10-30T12:00:00Z')


def test_default_runner_accepts_subprocess_call_contract(monkeypatch, tmp_path):
    seen = {}

    def fake_run(cmd, **kwargs):
        seen['cmd'] = cmd
        seen.update(kwargs)
        return type('P', (), {'returncode': 0, 'stdout': '', 'stderr': ''})()

    monkeypatch.setattr(ts.subprocess, 'run', fake_run)
    result = ts._run_command(
        ['python3', '-V'], cwd=str(tmp_path), env={'X': '1'}, timeout=5,
        check=False, capture_output=True, text=True)
    assert result.returncode == 0
    assert seen['cwd'] == str(tmp_path)
    assert seen['timeout'] == 5
    assert seen['capture_output'] is True
    assert seen['text'] is True


def test_manifest_rejects_missing_required_numeric_fields(tmp_path):
    closed = tmp_path / 'closed.jsonl'
    opened = tmp_path / 'open.jsonl'
    acts = tmp_path / 'activity.jsonl'
    bad = row()
    bad.pop('realizedPnl')
    write_jsonl(closed, [bad])
    write_jsonl(opened, [row(asset='a2')])
    write_jsonl(acts, [activity()])
    with pytest.raises(ValueError, match='realizedPnl'):
        ts.build_manifest(str(closed), str(opened), str(acts),
                          '2026-10-30T12:00:00Z',
                          '2026-10-30T12:01:00Z',
                          '2026-10-30T12:00:00Z')


@pytest.mark.parametrize('value', [True, False])
def test_manifest_rejects_boolean_pnl(tmp_path, value):
    closed = tmp_path / 'closed.jsonl'
    opened = tmp_path / 'open.jsonl'
    acts = tmp_path / 'activity.jsonl'
    write_jsonl(closed, [row(realizedPnl=value)])
    write_jsonl(opened, [row(asset='a2', conditionId='c2')])
    write_jsonl(acts, [activity()])
    with pytest.raises(ValueError, match='realizedPnl|numeric'):
        ts.build_manifest(
            str(closed), str(opened), str(acts),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z')


def test_capture_snapshot_rejects_incomplete_receipt(tmp_path):
    out_root = tmp_path / 'snapshots'
    payloads = {
        'closed.jsonl': [row(asset='a1')],
        'open.jsonl': [row(asset='a2', conditionId='c2')],
        'activity.jsonl': [activity()],
    }
    with pytest.raises(RuntimeError, match='receipt'):
        ts.capture_snapshot(
            root=tmp_path, out_root=str(out_root),
            end_iso='2026-10-30T12:00:00Z',
            runner=make_fake_runner(
                payloads,
                receipts={'open.jsonl': {'complete': False,
                                          'errors': ['truncated']}}),
            now_fn=lambda: '2026-10-30T12:00:05Z',
        )
    assert not out_root.exists() or not any(
        name.endswith('.tmp') for name in os.listdir(out_root))


def test_capture_snapshot_is_atomic_and_creates_manifest(tmp_path):
    out_root = tmp_path / 'snapshots'
    payloads = {
        'closed.jsonl': [row(asset='a1')],
        'open.jsonl': [row(asset='a2', conditionId='c2')],
        'activity.jsonl': [activity()],
    }
    final = ts.capture_snapshot(
        root=tmp_path,
        out_root=str(out_root),
        end_iso='2026-10-30T12:00:00Z',
        runner=make_fake_runner(payloads),
        now_fn=lambda: '2026-10-30T12:00:05Z',
    )
    assert os.path.isdir(final)
    assert os.path.exists(os.path.join(final, 'manifest.json'))
    assert os.path.exists(os.path.join(final, 'closed.jsonl'))
    assert not any(name.endswith('.tmp') for name in os.listdir(out_root))
    manifest = json.load(open(os.path.join(final, 'manifest.json')))
    assert manifest['capture']['started_utc'] == '2026-10-30T12:00:05Z'
    assert manifest['capture']['end_utc'] == '2026-10-30T12:00:00Z'
    assert set(manifest['capture']['sources']) == {'closed', 'open', 'activity'}
    assert all(v['returncode'] == 0 for v in manifest['capture']['sources'].values())


def test_capture_snapshot_cleans_temp_on_failure(tmp_path):
    out_root = tmp_path / 'snapshots'
    payloads = {
        'closed.jsonl': [row()],
        'open.jsonl': [row(asset='a2')],
        'activity.jsonl': [activity()],
    }
    with pytest.raises(RuntimeError, match='open.jsonl'):
        ts.capture_snapshot(
            root=tmp_path,
            out_root=str(out_root),
            end_iso='2026-10-30T12:00:00Z',
            runner=make_fake_runner(payloads, fail_on='open.jsonl'),
            now_fn=lambda: '2026-10-30T12:00:05Z',
        )
    assert not out_root.exists() or not any(
        name.endswith('.tmp') for name in os.listdir(out_root))


def test_capture_rejects_existing_destination(tmp_path):
    out_root = tmp_path / 'snapshots'
    final = out_root / '20261030T120005Z'
    final.mkdir(parents=True)
    with pytest.raises(FileExistsError):
        ts.capture_snapshot(
            root=tmp_path,
            out_root=str(out_root),
            end_iso='2026-10-30T12:00:00Z',
            runner=make_fake_runner({}),
            now_fn=lambda: '2026-10-30T12:00:05Z',
        )


if __name__ == '__main__':
    raise SystemExit('run with pytest')


def _file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _direction_stats(rows):
    asset_ids = sorted(r['asset'] for r in rows)
    confirmations = ts.open_contract.EMPTY_CONFIRMATIONS
    if rows:
        return dict(
            unique_rows=len(rows), asset_ids=asset_ids,
            asset_sha256=ts._asset_sha256(r['asset'] for r in rows),
            rows_fetched=len(rows), pages_fetched=1 + confirmations,
            logical_pages=2, retry_requests=confirmations - 1,
            terminal_confirmations=confirmations,
            terminal_confirmation_offsets=[len(rows)],
            empty_responses=confirmations,
            page_offsets=[0], page_sizes=[len(rows)],
            offset_evidence=[
                dict(offset=0, size=len(rows), requests=1, retries=0,
                     empty_responses=0, terminal_confirmation=False),
                dict(offset=len(rows), size=0, requests=confirmations,
                     retries=confirmations - 1, empty_responses=confirmations,
                     terminal_confirmation=True),
            ],
            empty_retries=confirmations - 1,
            duplicate_assets=0, terminal=True, cap_hit=False,
            max_rows_hit=False, failed_offsets=[], errors=[])
    return dict(
        unique_rows=0, asset_ids=[], asset_sha256=ts._asset_sha256([]),
        rows_fetched=0, pages_fetched=confirmations,
        logical_pages=1, retry_requests=confirmations - 1,
        terminal_confirmations=confirmations,
        terminal_confirmation_offsets=[0],
        empty_responses=confirmations,
        page_offsets=[], page_sizes=[],
        offset_evidence=[
            dict(offset=0, size=0, requests=confirmations,
                 retries=confirmations - 1, empty_responses=confirmations,
                 terminal_confirmation=True),
        ],
        empty_retries=confirmations - 1,
        duplicate_assets=0, terminal=True, cap_hit=False,
        max_rows_hit=False, failed_offsets=[], errors=[])


def strict_sources():
    return {
        name: dict(started_utc='2026-10-30T12:00:00Z',
                    finished_utc='2026-10-30T12:00:30Z',
                    elapsed_seconds=30.0, returncode=0)
        for name in ('closed', 'open', 'activity')
    }


def strict_receipts(paths, end='2026-10-30T12:00:00Z', window_hours=24.0):
    expectations = ts.receipt_expectations(end, window_hours)
    closed_rows = [json.loads(line) for line in paths['closed'].read_text().splitlines() if line]
    open_rows = [json.loads(line) for line in paths['open'].read_text().splitlines() if line]
    activity_rows = [json.loads(line) for line in paths['activity'].read_text().splitlines() if line]

    closed_n = ts.closed_contract.EMPTY_CONFIRMATIONS
    closed_pages = ts.closed_contract.TERMINAL_CONFIRM_PAGES
    max_offset = expectations['closed']['max_offset']
    limit = expectations['closed']['limit']
    page_offsets = list(range(0, max_offset, limit))
    page_sizes = [len(closed_rows)] + [0] * (len(page_offsets) - 1)
    page_hashes = [
        ts.closed_contract._page_sha256(
            closed_rows if index == 0 else [])
        for index in range(len(page_offsets))
    ]
    page_asset_ids = [
        sorted(row['asset'] for row in (closed_rows if index == 0 else []))
        for index in range(len(page_offsets))
    ]
    page_hashes_sha256 = hashlib.sha256(
        '\n'.join(page_hashes).encode('utf-8')).hexdigest()
    last_page = 0 if closed_rows else None
    terminal_start = (last_page + page_sizes[0]) if closed_rows else 0
    terminal_offsets = [
        terminal_start + limit * step for step in range(closed_pages)
    ]
    terminal_confirmations = closed_n * closed_pages
    terminal_requests = terminal_confirmations
    fixed_boundary_offsets = (
        [50] if 0 < len(closed_rows) < limit else [])
    fixed_boundary_requests = []
    fixed_boundary_confirmations = []
    continuation_probe_offsets = (
        [terminal_start] if 0 < len(closed_rows) < limit else [])
    continuation_probe_requests = [closed_n] * len(continuation_probe_offsets)
    continuation_probe_confirmations = [closed_n] * len(
        continuation_probe_offsets)
    evidence_by_offset = {
        off: dict(offset=off, initial_requests=1, retry_requests=0,
                  terminal_probe_requests=0, terminal_confirmations=0,
                  empty_responses=0, requests=1)
        for off in page_offsets
    }
    for off in fixed_boundary_offsets:
        record = evidence_by_offset[off]
        record['retry_requests'] += closed_n
        record['empty_responses'] += closed_n
        record['requests'] += closed_n
        fixed_boundary_requests.append(closed_n)
        fixed_boundary_confirmations.append(closed_n)
    for off in continuation_probe_offsets:
        record = evidence_by_offset.setdefault(
            off, dict(offset=off, initial_requests=0, retry_requests=0,
                      terminal_probe_requests=0, terminal_confirmations=0,
                      empty_responses=0, requests=0))
        record['retry_requests'] += closed_n
        record['empty_responses'] += closed_n
        record['requests'] += closed_n
    for off in terminal_offsets:
        record = evidence_by_offset.setdefault(
            off, dict(offset=off, initial_requests=0, retry_requests=0,
                      terminal_probe_requests=0, terminal_confirmations=0,
                      empty_responses=0, requests=0))
        record['terminal_probe_requests'] += closed_n
        record['terminal_confirmations'] += closed_n
        record['empty_responses'] += closed_n
        record['requests'] += closed_n
    offset_evidence = [evidence_by_offset[off]
                       for off in sorted(evidence_by_offset)]
    closed = dict(
        schema_version=ts.RECEIPT_SCHEMA_VERSION,
        kind='target_closed_pagination',
        max_offset=max_offset,
        limit=limit,
        pages_requested=(max_offset + limit - 1) // limit,
        pages_fetched=(
            (max_offset + limit - 1) // limit +
            sum(fixed_boundary_requests) +
            sum(continuation_probe_requests) + terminal_requests),
        pages_nonempty=1 if closed_rows else 0,
        pages_empty=((max_offset + limit - 1) // limit) - (1 if closed_rows else 0),
        pages_retried=(sum(fixed_boundary_requests) +
                       sum(continuation_probe_requests)),
        retry_requests=(sum(fixed_boundary_requests) +
                        sum(continuation_probe_requests)),
        page_offsets=page_offsets,
        page_sizes=page_sizes,
        page_asset_ids=page_asset_ids,
        page_hashes=page_hashes,
        page_hashes_sha256=page_hashes_sha256,
        continuation_page_offsets=[],
        continuation_page_sizes=[],
        continuation_page_asset_ids=[],
        continuation_page_hashes=[],
        continuation_pages=[],
        continuation_pages_sha256=hashlib.sha256(b'[]').hexdigest(),
        offset_evidence=offset_evidence,
        fixed_boundary_probe_offsets=fixed_boundary_offsets,
        fixed_boundary_probe_requests=fixed_boundary_requests,
        fixed_boundary_probe_confirmations=fixed_boundary_confirmations,
        continuation_probe_offsets=continuation_probe_offsets,
        continuation_probe_requests=continuation_probe_requests,
        continuation_probe_confirmations=continuation_probe_confirmations,
        terminal_requests=terminal_requests,
        terminal_confirmations=terminal_confirmations,
        terminal_offset_requests=[closed_n] * closed_pages,
        terminal_offset_confirmations=[closed_n] * closed_pages,
        empty_confirmations=closed_n,
        terminal_confirm_pages=closed_pages,
        max_retries=5,
        initial_failures=[],
        recovered_failures=[],
        recovered_empty_failures=[],
        ignored_far_tail_recovered_empty_failures=[],
        unresolved_failures=[],
        rows_fetched=len(closed_rows),
        unique_rows=len(closed_rows),
        published_rows=len(closed_rows),
        fresh_rows_fetched=len(closed_rows),
        existing_rows=0,
        new_assets=len(closed_rows),
        last_page=last_page,
        empty_history=not closed_rows,
        short_page_offsets=([0] if 0 < len(closed_rows) < limit else []),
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
        data_path=paths['closed'].name,
        data_sha256=_file_sha(paths['closed']),
        published=True,
    )

    open_confirmations = ts.open_contract.EMPTY_CONFIRMATIONS
    per_sort = {}
    for index, sort in enumerate(expectations['open']['sorts']):
        directions = {'ASC': _direction_stats(open_rows),
                      'DESC': _direction_stats(open_rows)}
        empty_retries = sum(d['empty_retries'] for d in directions.values())
        per_sort[sort] = dict(
            unique=len(open_rows),
            asset_sha256=ts._asset_sha256(r['asset'] for r in open_rows),
            added=len(open_rows) if index == 0 else 0,
            rows_fetched=2 * len(open_rows),
            pages_requested=40,
            pages_fetched=sum(d['pages_fetched'] for d in directions.values()),
            logical_pages=sum(d['logical_pages'] for d in directions.values()),
            pages_retried=empty_retries,
            retry_requests=empty_retries,
            terminal_confirmations=sum(
                d['terminal_confirmations'] for d in directions.values()),
            empty_retries=empty_retries,
            failed_pages=0, failed_offsets=[],
            directions=directions,
            proof=dict(complete=True, reason='test proof',
                       inferred_total=len(open_rows),
                       union=len(open_rows), intersection=len(open_rows)),
        )
    opened = dict(
        schema_version=ts.RECEIPT_SCHEMA_VERSION,
        kind='target_open_union',
        sorts=expectations['open']['sorts'],
        proof_sort='TOKENS',
        page_limit=expectations['open']['page_limit'],
        cap_rows=expectations['open']['cap_rows'],
        empty_confirmations=open_confirmations,
        page_retries=ts.open_contract.MAX_PAGE_RETRIES,
        per_sort=per_sort,
        union=len(open_rows),
        failed_pages=0,
        errors=[],
        proof=dict(complete=True, reason='test proof',
                   inferred_total=len(open_rows),
                   union=len(open_rows), intersection=len(open_rows)),
        proof_complete=True,
        proof_inferred_total=len(open_rows),
        proof_union=len(open_rows),
        extra_assets_count=0,
        duplicate_assets=0,
        complete=True,
        data_path=paths['open'].name,
        data_sha256=_file_sha(paths['open']),
        published=True,
    )

    floor = expectations['activity']['floor']
    activity_confirmations = ts.activity_contract.EMPTY_CONFIRMATIONS
    page_sizes = [len(activity_rows)] if activity_rows else []
    page_offsets = [0] if activity_rows else []
    page_timestamps = [[int(r['timestamp']) for r in activity_rows]] if activity_rows else []
    page_row_keys = (
        [[list(ts.activity_contract._key(row)) for row in activity_rows]]
        if activity_rows else [])
    page_first_ts = [page_timestamps[0][0]] if page_timestamps else []
    page_last_ts = [page_timestamps[0][-1]] if page_timestamps else []
    next_offset = len(activity_rows)
    activity_receipt = dict(
        schema_version=ts.RECEIPT_SCHEMA_VERSION,
        kind='activity_window',
        end=expectations['activity']['end'],
        floor=floor,
        sort_by=ts.activity_contract.SORT_BY,
        sort_direction=ts.activity_contract.SORT_DIRECTION,
        page_limit=expectations['activity']['page_limit'],
        page_retries=ts.activity_contract.PAGE_RETRIES,
        empty_confirmations=activity_confirmations,
        pages_requested=expectations['activity']['pages_requested'],
        pages_fetched=(len(page_sizes) + activity_confirmations),
        logical_pages=len(page_sizes) + 1,
        retry_requests=activity_confirmations - 1,
        terminal_confirmations=activity_confirmations,
        empty_responses=activity_confirmations,
        page_offsets=page_offsets,
        page_sizes=page_sizes,
        page_timestamps=page_timestamps,
        page_row_keys=page_row_keys,
        offset_evidence=(
            [dict(offset=0, size=len(activity_rows), requests=1, retries=0,
                  empty_responses=0, terminal_confirmation=False),
             dict(offset=next_offset, size=0,
                  requests=activity_confirmations,
                  retries=activity_confirmations - 1,
                  empty_responses=activity_confirmations,
                  terminal_confirmation=True)]
            if activity_rows else
            [dict(offset=0, size=0, requests=activity_confirmations,
                  retries=activity_confirmations - 1,
                  empty_responses=activity_confirmations,
                  terminal_confirmation=True)]),
        page_first_ts=page_first_ts,
        page_last_ts=page_last_ts,
        rows_fetched=len(activity_rows),
        row_count=len(activity_rows),
        oldest_seen_ts=(min(int(r['timestamp']) for r in activity_rows)
                        if activity_rows else None),
        oldest_ts=(min(int(r['timestamp']) for r in activity_rows)
                   if activity_rows else None),
        newest_ts=(max(int(r['timestamp']) for r in activity_rows)
                   if activity_rows else None),
        reached_floor=True,
        floor_rows=sum(1 for r in activity_rows
                       if int(r['timestamp']) == floor),
        floor_boundary_exhausted=True,
        short_page_terminal=False,
        short_page_continued_count=(1 if 0 < len(activity_rows) < 500 else 0),
        terminal_empty_confirmed=True,
        next_offset=next_offset,
        next_offset_size=0,
        next_offset_empty_confirmations=activity_confirmations,
        next_offset_first_ts=None,
        next_offset_last_ts=None,
        next_offset_proof='empty_confirmed',
        page_timestamps_descending=True,
        global_timestamps_descending=True,
        empty_view=not activity_rows,
        cap_hit=False,
        cross_page_duplicate_count=0,
        errors=[],
        complete=True,
        data_path=paths['activity'].name,
        data_sha256=_file_sha(paths['activity']),
        published=True,
    )
    return {'closed': closed, 'open': opened, 'activity': activity_receipt}

def make_snapshot_files(tmp_path):
    paths = {
        'closed': tmp_path / 'closed.jsonl',
        'open': tmp_path / 'open.jsonl',
        'activity': tmp_path / 'activity.jsonl',
    }
    write_jsonl(paths['closed'], [row(asset='a1')])
    write_jsonl(paths['open'], [row(asset='a2', conditionId='c2')])
    write_jsonl(paths['activity'], [activity()])
    return paths


def build_strict(tmp_path, mutate=None):
    paths = make_snapshot_files(tmp_path)
    receipts = strict_receipts(paths)
    if mutate:
        mutate(receipts)
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    manifest = ts.build_manifest(
        str(paths['closed']), str(paths['open']), str(paths['activity']),
        '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
        '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
        sources=strict_sources())
    return manifest, paths, receipts


def build_continuation_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(ts.closed_contract, 'DEFAULT_MAX_OFFSET', 200)
    paths = make_snapshot_files(tmp_path)
    closed_path = tmp_path / 'closed_continuation.jsonl'
    closed_receipt_path = tmp_path / 'closed_continuation.receipt.json'
    first = row(asset='continuation-a')
    second = row(asset='continuation-b', conditionId='continuation-c')

    def fake_page(off):
        if off == 0:
            return [first]
        if off == 1:
            return [second]
        return []

    scan = ts.closed_contract.scan_closed(
        200, fetch_page=fake_page, workers=1, sleep_fn=lambda _: None,
        max_retries=5)
    assert scan['complete'] is True
    ts.closed_contract.merge_and_publish(
        str(closed_path), str(closed_receipt_path), scan['rows'], scan,
        max_offset=200)

    receipts = strict_receipts(paths)
    receipt_paths = {'closed': str(closed_receipt_path)}
    for key in ('open', 'activity'):
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(receipts[key]))
        receipt_paths[key] = str(receipt_path)
    return paths, closed_path, closed_receipt_path, receipt_paths


def build_late_boundary_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(ts.closed_contract, 'DEFAULT_MAX_OFFSET', 1000)
    paths = make_snapshot_files(tmp_path)
    closed_path = tmp_path / 'closed_late_boundary.jsonl'
    closed_receipt_path = tmp_path / 'closed_late_boundary.receipt.json'
    calls = {}

    def fake_page(off):
        calls[off] = calls.get(off, 0) + 1
        if off == 0:
            return [row(asset='late-boundary-a1')]
        if off == 1:
            return [row(asset=f'late-boundary-a{i}')
                    for i in range(2, 12)]
        if off == 50:
            return [] if calls[off] == 1 else [row(asset='late-boundary-late')]
        return []

    scan = ts.closed_contract.scan_closed(
        1000, fetch_page=fake_page, workers=1, sleep_fn=lambda _: None,
        max_retries=5)
    assert scan['complete'] is True
    assert scan['terminal_offsets'] == [51, 101]
    assert scan['fixed_boundary_probe_offsets'] == [50, 100]
    ts.closed_contract.merge_and_publish(
        str(closed_path), str(closed_receipt_path), scan['rows'], scan,
        max_offset=1000)

    receipts = strict_receipts(paths)
    receipt_paths = {'closed': str(closed_receipt_path)}
    for key in ('open', 'activity'):
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(receipts[key]))
        receipt_paths[key] = str(receipt_path)
    return paths, closed_path, closed_receipt_path, receipt_paths


def apply_below_floor_activity_proof(paths, receipts):
    floor = ts.receipt_expectations('2026-10-30T12:00:00Z')['activity']['floor']
    floor_row = activity(timestamp=floor)
    below_floor = activity(transactionHash='0xbelow', timestamp=floor - 1)
    older_probe = activity(transactionHash='0xolder', timestamp=floor - 2)
    write_jsonl(paths['activity'], [floor_row])
    activity_receipt = receipts['activity']
    activity_receipt.update(
        pages_fetched=2,
        logical_pages=2,
        retry_requests=0,
        terminal_confirmations=0,
        empty_responses=0,
        page_offsets=[0, 2],
        page_sizes=[2, 1],
        offset_evidence=[
            dict(offset=0, size=2, requests=1, retries=0,
                 empty_responses=0, terminal_confirmation=False),
            dict(offset=2, size=1, requests=1, retries=0,
                 empty_responses=0, terminal_confirmation=False),
        ],
        page_timestamps=[[floor, floor - 1], [floor - 2]],
        page_row_keys=[[
            list(ts.activity_contract._key(floor_row)),
            list(ts.activity_contract._key(below_floor)),
        ], [
            list(ts.activity_contract._key(older_probe)),
        ]],
        page_first_ts=[floor, floor - 2],
        page_last_ts=[floor - 1, floor - 2],
        rows_fetched=3,
        row_count=1,
        oldest_seen_ts=floor - 2,
        oldest_ts=floor,
        newest_ts=floor,
        floor_rows=1,
        short_page_continued_count=1,
        terminal_empty_confirmed=False,
        next_offset=2,
        next_offset_size=1,
        next_offset_empty_confirmations=0,
        next_offset_first_ts=floor - 2,
        next_offset_last_ts=floor - 2,
        next_offset_proof='below_floor',
        data_sha256=_file_sha(paths['activity']),
    )
    return activity_receipt


def test_manifest_has_schema_version_and_explicit_non_atomicity(tmp_path):
    manifest, _, _ = build_strict(tmp_path)
    assert manifest['schema_version'] == ts.SNAPSHOT_SCHEMA_VERSION
    assert manifest['capture']['exchange_atomic'] is False
    assert manifest['capture']['common_cutoff_utc'] is None
    assert 'not exchange-atomic' in manifest['capture']['temporal_consistency']


def test_manifest_rejects_wrong_receipt_kind(tmp_path):
    def mutate(receipts):
        receipts['closed']['kind'] = 'wrong'
    with pytest.raises(ValueError, match='kind'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_receipt_query_mismatch(tmp_path):
    def mutate(receipts):
        receipts['closed']['max_offset'] = 123
    with pytest.raises(ValueError, match='max_offset'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_receipt_count_mismatch(tmp_path):
    def mutate(receipts):
        receipts['activity']['row_count'] += 1
    with pytest.raises(ValueError, match='row_count'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_receipt_errors_even_when_complete(tmp_path):
    def mutate(receipts):
        receipts['activity']['errors'] = ['truncated']
    with pytest.raises(ValueError, match='errors'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_activity_floor_mismatch(tmp_path):
    def mutate(receipts):
        receipts['activity']['floor'] += 1
    with pytest.raises(ValueError, match='floor'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_open_incomplete_proof(tmp_path):
    def mutate(receipts):
        receipts['open']['proof_complete'] = False
        receipts['open']['complete'] = False
    with pytest.raises(ValueError, match='complete'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_receipt_data_hash_mismatch(tmp_path):
    def mutate(receipts):
        receipts['closed']['data_sha256'] = '0' * 64
    with pytest.raises(ValueError, match='data_sha256'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_unpublished_receipt(tmp_path):
    def mutate(receipts):
        receipts['activity']['published'] = False
    with pytest.raises(ValueError, match='published'):
        build_strict(tmp_path, mutate)


def test_manifest_accepts_cross_check_sort_without_its_own_full_proof(tmp_path):
    def mutate(receipts):
        receipts['open']['per_sort']['CURRENT']['proof']['complete'] = False
        receipts['open']['per_sort']['CURRENT']['proof']['inferred_total'] = None
    manifest, _, _ = build_strict(tmp_path, mutate)
    assert manifest['capture']['exchange_atomic'] is False


def test_manifest_allows_identical_activity_fills(tmp_path):
    paths = make_snapshot_files(tmp_path)
    write_jsonl(paths['activity'], [activity(), dict(activity())])
    receipts = strict_receipts(paths)
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    manifest = ts.build_manifest(
        str(paths['closed']), str(paths['open']), str(paths['activity']),
        '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
        '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
        sources=strict_sources())
    assert manifest['activity']['rows'] == 2


def test_capture_snapshot_serializes_concurrent_writers(tmp_path):
    out_root = tmp_path / 'snapshots'
    payloads = {
        'closed.jsonl': [row(asset='a1')],
        'open.jsonl': [row(asset='a2', conditionId='c2')],
        'activity.jsonl': [activity()],
    }
    runner = make_fake_runner(payloads)
    barrier = threading.Barrier(2)

    def call():
        barrier.wait()
        return ts.capture_snapshot(
            root=tmp_path, out_root=str(out_root),
            end_iso='2026-10-30T12:00:00Z', runner=runner,
            now_fn=lambda: '2026-10-30T12:00:05Z')

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(call) for _ in range(2)]
        results = []
        for future in concurrent.futures.as_completed(futures):
            try:
                results.append(('ok', future.result()))
            except Exception as exc:
                results.append(('error', exc))

    assert sum(1 for status, _ in results if status == 'ok') == 1
    errors = [value for status, value in results if status == 'error']
    assert len(errors) == 1 and isinstance(errors[0], FileExistsError)
    published = [name for name in os.listdir(out_root)
                 if not name.startswith('.')]
    assert published == ['20261030T120005Z']
    assert not any(name.startswith('.20261030T120005Z') for name in os.listdir(out_root))


def test_manifest_rejects_atomicity_overclaim(tmp_path):
    paths = make_snapshot_files(tmp_path)
    with pytest.raises(ValueError, match='temporal_consistency|exchange-atomic'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z',
            temporal_consistency='exchange atomic final snapshot')


def test_manifest_rejects_missing_per_source_provenance(tmp_path):
    paths = make_snapshot_files(tmp_path)
    receipts = strict_receipts(paths)
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='sources'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths)


def test_manifest_rejects_activity_receipt_without_floor_boundary(tmp_path):
    paths = make_snapshot_files(tmp_path)
    receipts = strict_receipts(paths)
    receipts['activity']['floor_boundary_exhausted'] = False
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='floor_boundary_exhausted|floor boundary'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_rejects_open_proof_mismatch(tmp_path):
    def mutate(receipts):
        receipts['open']['proof']['reason'] = 'different proof'
    with pytest.raises(ValueError, match='proof'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_closed_receipt_with_too_few_page_reads(tmp_path):
    def mutate(receipts):
        receipts['closed']['pages_fetched'] = 1
    with pytest.raises(ValueError, match='pages_fetched'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_open_direction_count_mismatch(tmp_path):
    def mutate(receipts):
        receipts['open']['per_sort']['TOKENS']['directions']['ASC']['rows_fetched'] += 1
    with pytest.raises(ValueError, match='rows_fetched'):
        build_strict(tmp_path, mutate)


def test_manifest_accepts_confirmed_empty_activity_view(tmp_path):
    paths = make_snapshot_files(tmp_path)
    write_jsonl(paths['activity'], [])
    receipts = strict_receipts(paths)
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    manifest = ts.build_manifest(
        str(paths['closed']), str(paths['open']), str(paths['activity']),
        '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
        '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
        sources=strict_sources())
    assert manifest['activity']['rows'] == 0


def test_manifest_rejects_unconfirmed_empty_activity_view(tmp_path):
    paths = make_snapshot_files(tmp_path)
    write_jsonl(paths['activity'], [])
    receipts = strict_receipts(paths)
    receipts['activity']['terminal_empty_confirmed'] = False
    receipts['activity']['empty_view'] = False
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='empty|terminal'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_accepts_confirmed_empty_open_view(tmp_path):
    paths = make_snapshot_files(tmp_path)
    write_jsonl(paths['open'], [])
    receipts = strict_receipts(paths)
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    manifest = ts.build_manifest(
        str(paths['closed']), str(paths['open']), str(paths['activity']),
        '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
        '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
        sources=strict_sources())
    assert manifest['open']['rows'] == 0


def test_manifest_rejects_unconfirmed_empty_open_view(tmp_path):
    paths = make_snapshot_files(tmp_path)
    write_jsonl(paths['open'], [])
    receipts = strict_receipts(paths)
    receipts['open']['proof_complete'] = False
    receipts['open']['complete'] = False
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='complete|proof'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_rejects_closed_page_count_inconsistency(tmp_path):
    def mutate(receipts):
        receipts['closed']['pages_retried'] = 1
    with pytest.raises(ValueError, match='pages_fetched|pages_retried'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_closed_unaligned_last_page(tmp_path):
    def mutate(receipts):
        receipts['closed']['last_page'] = 1
        receipts['closed']['terminal_offsets'] = [51, 101]
    with pytest.raises(ValueError, match='last_page|terminal_offsets'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_unconfirmed_retried_empty_tail(tmp_path):
    def mutate(receipts):
        receipts['closed']['initial_failures'] = [0]
        receipts['closed']['retry_requests'] += 1
        receipts['closed']['pages_retried'] += 1
        receipts['closed']['pages_fetched'] += 1
        receipts['closed']['recovered_failures'] = [0]
        receipts['closed']['recovered_empty_failures'] = [0]
        evidence = next(
            record for record in receipts['closed']['offset_evidence']
            if record['offset'] == 0)
        evidence['retry_requests'] += 1
        evidence['requests'] += 1
    with pytest.raises(ValueError, match='recovered.?empty'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_closed_interior_empty_page_with_later_rows(tmp_path):
    def mutate(receipts):
        r = receipts['closed']
        asset = r['page_asset_ids'][0][0]
        r['page_sizes'] = [0, 1] + [0] * (len(r['page_sizes']) - 2)
        r['page_asset_ids'] = [[] for _ in r['page_sizes']]
        r['page_asset_ids'][1] = [asset]
        r['page_hashes'] = [
            ts.closed_contract._page_sha256([]) for _ in r['page_sizes']]
        r['page_hashes'][1] = ts.closed_contract._page_sha256(
            [row(asset=asset)])
        r['page_hashes_sha256'] = hashlib.sha256(
            '\n'.join(r['page_hashes']).encode('utf-8')).hexdigest()
        r['last_page'] = 50
        r['short_page_offsets'] = [50]
        r['fixed_boundary_probe_offsets'] = [100]
        r['fixed_boundary_probe_requests'] = [3]
        r['fixed_boundary_probe_confirmations'] = [3]
        r['terminal_offsets'] = [51, 101]
        r['terminal_offset_requests'] = [3, 3]
        r['terminal_offset_confirmations'] = [3, 3]
        r['terminal_requests'] = 6
        r['terminal_confirmations'] = 6
        r['continuation_probe_offsets'] = []
        r['continuation_probe_requests'] = []
        r['continuation_probe_confirmations'] = []
        r['retry_requests'] = 3
        r['pages_retried'] = 3
        r['pages_fetched'] = (
            r['pages_requested'] + r['retry_requests'] + r['terminal_requests'])
        for evidence in r['offset_evidence']:
            evidence.update(
                initial_requests=1, retry_requests=0,
                terminal_probe_requests=0, terminal_confirmations=0,
                empty_responses=0, requests=1)
        by_offset = {item['offset']: item for item in r['offset_evidence']}
        by_offset.pop(1)
        by_offset[100].update(
            retry_requests=3, empty_responses=3, requests=4)
        for off in (51, 101):
            by_offset[off] = dict(
                offset=off, initial_requests=0, retry_requests=0,
                terminal_probe_requests=3, terminal_confirmations=3,
                empty_responses=3, requests=3)
        r['offset_evidence'] = [
            by_offset[off] for off in sorted(by_offset)]

    with pytest.raises(ValueError, match='hole|interior|page'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_closed_short_page_without_continuation_probe(tmp_path):
    def mutate(receipts):
        r = receipts['closed']
        assert r['continuation_probe_offsets'] == [1]
        r['continuation_probe_offsets'] = []
        r['continuation_probe_requests'] = []
        r['continuation_probe_confirmations'] = []
        evidence = next(
            item for item in r['offset_evidence'] if item['offset'] == 1)
        evidence['retry_requests'] -= 3
        evidence['empty_responses'] -= 3
        evidence['requests'] -= 3
        r['retry_requests'] -= 3
        r['pages_retried'] -= 3
        r['pages_fetched'] -= 3

    with pytest.raises(ValueError, match='continuation|short|probe'):
        build_strict(tmp_path, mutate)


def _set_open_capped_direction(direction_stats, cap_rows, unique_rows=1,
                               page_limit=500, asset_ids=None):
    asset_ids = (sorted(asset_ids) if asset_ids is not None else
                 [f'cap{i:05d}' for i in range(unique_rows)])
    if len(asset_ids) != unique_rows or len(set(asset_ids)) != unique_rows:
        raise AssertionError('capped test assets must be unique')
    page_sizes = [page_limit] * (unique_rows // page_limit)
    if unique_rows % page_limit:
        page_sizes.append(unique_rows % page_limit)
    direction_stats.update(
        unique_rows=unique_rows,
        asset_ids=asset_ids,
        asset_sha256=ts._asset_sha256(asset_ids),
        rows_fetched=sum(page_sizes),
        pages_fetched=len(page_sizes) + ts.open_contract.EMPTY_CONFIRMATIONS,
        logical_pages=len(page_sizes) + 1,
        retry_requests=ts.open_contract.EMPTY_CONFIRMATIONS - 1,
        terminal_confirmations=ts.open_contract.EMPTY_CONFIRMATIONS,
        terminal_confirmation_offsets=[sum(page_sizes)],
        empty_responses=ts.open_contract.EMPTY_CONFIRMATIONS,
        page_offsets=[sum(page_sizes[:i]) for i in range(len(page_sizes))],
        page_sizes=page_sizes,
        offset_evidence=[
            dict(offset=sum(page_sizes[:i]), size=size, requests=1, retries=0,
                 empty_responses=0, terminal_confirmation=False)
            for i, size in enumerate(page_sizes)
        ] + [dict(
            offset=sum(page_sizes), size=0,
            requests=ts.open_contract.EMPTY_CONFIRMATIONS,
            retries=ts.open_contract.EMPTY_CONFIRMATIONS - 1,
            empty_responses=ts.open_contract.EMPTY_CONFIRMATIONS,
            terminal_confirmation=True)],
        empty_retries=ts.open_contract.EMPTY_CONFIRMATIONS - 1,
        duplicate_assets=0,
        terminal=False,
        cap_hit=True,
        max_rows_hit=False,
        failed_offsets=[],
        errors=[],
    )


def test_manifest_rejects_capped_open_direction_below_cap(tmp_path):
    def mutate(receipts):
        stats = receipts['open']['per_sort']['TOKENS']
        for direction in ('ASC', 'DESC'):
            _set_open_capped_direction(stats['directions'][direction], 10000,
                                       unique_rows=1, asset_ids=['a2'])
        stats['unique'] = 1
        stats['added'] = 1
        stats['rows_fetched'] = 2
        stats['pages_fetched'] = 8
        stats['logical_pages'] = 4
        stats['pages_retried'] = 4
        stats['retry_requests'] = 4
        stats['terminal_confirmations'] = 6
        stats['empty_retries'] = 4
        stats['proof'] = dict(
            complete=True, reason='forged cap proof', inferred_total=1,
            union=1, intersection=1)
        receipts['open']['proof'] = dict(stats['proof'])
        receipts['open']['proof_inferred_total'] = 1
        receipts['open']['proof_union'] = 1
    with pytest.raises(ValueError, match='cap|unique|proof'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_impossible_open_cap_union(tmp_path):
    def mutate(receipts):
        stats = receipts['open']['per_sort']['TOKENS']
        for direction in ('ASC', 'DESC'):
            _set_open_capped_direction(stats['directions'][direction], 10000,
                                       unique_rows=10000)
        stats['unique'] = 10000
        stats['added'] = 1
        stats['rows_fetched'] = 20000
        stats['pages_fetched'] = 40
        stats['pages_retried'] = 0
        stats['empty_retries'] = 0
        stats['proof'] = dict(
            complete=True, reason='forged cap proof', inferred_total=1,
            union=1, intersection=1)
        receipts['open']['proof'] = dict(stats['proof'])
        receipts['open']['proof_inferred_total'] = 1
        receipts['open']['proof_union'] = 1
    with pytest.raises(ValueError, match='cap|proof|union|unique'):
        build_strict(tmp_path, mutate)


def test_open_proof_rejects_equal_capped_sets_without_terminal_evidence():
    assets = [f'a{i}' for i in range(10)]
    capped = dict(asset_ids=assets, terminal=False, cap_hit=True)
    forged = dict(
        complete=True,
        reason='equal capped sets supposedly prove the universe',
        inferred_total=10,
        union=10,
        intersection=10,
    )
    with pytest.raises(ValueError, match='cap|terminal|exact total'):
        ts._validate_open_proof(
            forged, capped, dict(capped), 10, 'open proof', require_complete=True)


def test_open_proof_rejects_contradictory_terminal_cap_hit_flags():
    assets = [f'a{i}' for i in range(10)]
    contradictory = dict(
        asset_ids=assets, terminal=True, cap_hit=True)
    forged = dict(
        complete=True,
        reason='terminal and cap-hit flags were both claimed',
        inferred_total=10,
        union=10,
        intersection=10,
    )
    with pytest.raises(ValueError, match='cap_hit|terminal'):
        ts._validate_open_proof(
            forged, contradictory, dict(contradictory), 10, 'open proof',
            require_complete=True)


def test_manifest_rejects_open_added_count_inflation(tmp_path):
    def mutate(receipts):
        receipts['open']['per_sort']['TOKENS']['added'] = 999
    with pytest.raises(ValueError, match='added|union|unique'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_negative_open_page_count(tmp_path):
    def mutate(receipts):
        receipts['open']['per_sort']['TOKENS']['directions']['ASC']['pages_fetched'] = -1
    with pytest.raises(ValueError, match='pages_fetched|non-negative'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_nonmonotonic_open_page_offsets(tmp_path):
    def mutate(receipts):
        receipts['open']['per_sort']['TOKENS']['directions']['ASC']['page_offsets'] = [1]
    with pytest.raises(ValueError, match='offset|monotonic'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_open_proof_asset_hash_mismatch(tmp_path):
    def mutate(receipts):
        receipts['open']['per_sort']['TOKENS']['asset_sha256'] = '0' * 64
    with pytest.raises(ValueError, match='asset hash'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_open_direction_asset_membership_tampering(tmp_path):
    def mutate(receipts):
        stats = receipts['open']['per_sort']['TOKENS']['directions']['ASC']
        stats['asset_ids'] = ['forged']
    with pytest.raises(ValueError, match='asset'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_negative_activity_page_count(tmp_path):
    def mutate(receipts):
        receipts['activity']['pages_fetched'] = -1
    with pytest.raises(ValueError, match='pages_fetched|non-negative'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_nonmonotonic_activity_offsets(tmp_path):
    def mutate(receipts):
        receipts['activity']['page_offsets'] = [1]
    with pytest.raises(ValueError, match='offset|sequence'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_recovered_empty_not_in_recovered_failures(tmp_path):
    def mutate(receipts):
        receipts['closed']['recovered_empty_failures'] = [50]
    with pytest.raises(ValueError, match='recovered_empty|recovered_failures'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_floor_ties_without_terminal_evidence(tmp_path):
    paths = make_snapshot_files(tmp_path)
    floor = ts.receipt_expectations('2026-10-30T12:00:00Z')['activity']['floor']
    write_jsonl(paths['activity'], [activity(timestamp=floor)])
    receipts = strict_receipts(paths)
    receipts['activity']['short_page_terminal'] = False
    receipts['activity']['terminal_empty_confirmed'] = False
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='floor ties|boundary|terminal'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_rejects_empty_open_without_terminal_direction_proof(tmp_path):
    paths = make_snapshot_files(tmp_path)
    write_jsonl(paths['open'], [])
    receipts = strict_receipts(paths)
    for direction in ('ASC', 'DESC'):
        receipts['open']['per_sort']['TOKENS']['directions'][direction]['terminal'] = False
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='terminal|cap_hit'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_rejects_closed_page_hash_mismatch(tmp_path):
    def mutate(receipts):
        receipts['closed']['page_hashes'][0] = '0' * 64
    with pytest.raises(ValueError, match='page hash'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_closed_request_accounting_mismatch(tmp_path):
    def mutate(receipts):
        receipts['closed']['retry_requests'] = 1
    with pytest.raises(ValueError, match='retry|pages_fetched|account'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_short_page_without_fixed_boundary_coverage(tmp_path):
    def mutate(receipts):
        closed = receipts['closed']
        closed['fixed_boundary_probe_offsets'] = []
        closed['fixed_boundary_probe_requests'] = []
        closed['fixed_boundary_probe_confirmations'] = []
    with pytest.raises(ValueError, match='fixed-boundary'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_closed_initial_failure_accounting_mismatch(tmp_path):
    def mutate(receipts):
        receipts['closed']['initial_failures'] = [0]
    with pytest.raises(ValueError, match='initial_failures|retry'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_initial_failure_without_offset_retry(tmp_path):
    def mutate(receipts):
        closed = receipts['closed']
        closed['initial_failures'] = [0]
        closed['recovered_failures'] = [0]
        closed['retry_requests'] += 1
        closed['pages_retried'] += 1
        closed['pages_fetched'] += 1
        unrelated = next(
            record for record in closed['offset_evidence']
            if record['offset'] == 100)
        unrelated['retry_requests'] += 1
        unrelated['requests'] += 1
    with pytest.raises(ValueError, match='failure.*retry|retry.*failure'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_retry_evidence_on_unrelated_offset(tmp_path):
    def mutate(receipts):
        closed = receipts['closed']
        closed['retry_requests'] += 1
        closed['pages_retried'] += 1
        closed['pages_fetched'] += 1
        unrelated = next(
            record for record in closed['offset_evidence']
            if record['offset'] == 100)
        unrelated['retry_requests'] += 1
        unrelated['requests'] += 1
    with pytest.raises(ValueError, match='retry.*unrelated|unrelated.*retry'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_offset_empty_responses_above_requests(tmp_path):
    def mutate(receipts):
        record = next(
            record for record in receipts['closed']['offset_evidence']
            if record['offset'] == 100)
        record['empty_responses'] = record['requests'] + 1
    with pytest.raises(ValueError, match='empty.*request'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_closed_nonempty_page_with_all_empty_responses(
        tmp_path):
    def mutate(receipts):
        record = next(
            record for record in receipts['closed']['offset_evidence']
            if record['offset'] == 0)
        record['empty_responses'] = record['requests']
    with pytest.raises(ValueError, match='non-empty.*empty|empty.*non-empty'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_open_nonempty_page_with_all_empty_responses(
        tmp_path):
    def mutate(receipts):
        direction = receipts['open']['per_sort']['TOKENS']['directions']['ASC']
        record = next(
            record for record in direction['offset_evidence']
            if record['size'] > 0)
        record['empty_responses'] = record['requests']
        direction['empty_responses'] += 1
    with pytest.raises(ValueError, match='non-empty.*empty|empty.*non-empty'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_activity_nonempty_page_with_all_empty_responses(
        tmp_path):
    def mutate(receipts):
        activity = receipts['activity']
        record = next(
            record for record in activity['offset_evidence']
            if record['size'] > 0)
        record['empty_responses'] = record['requests']
        activity['empty_responses'] += 1
    with pytest.raises(ValueError, match='non-empty.*empty|empty.*non-empty'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_open_duplicate_assets_on_complete_receipt(tmp_path):
    def mutate(receipts):
        receipts['open']['duplicate_assets'] = 1
        receipts['open']['per_sort']['TOKENS']['directions']['ASC']['duplicate_assets'] = 1
    with pytest.raises(ValueError, match='duplicate'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_open_request_accounting_mismatch(tmp_path):
    def mutate(receipts):
        receipts['open']['per_sort']['TOKENS']['directions']['ASC']['retry_requests'] += 1
    with pytest.raises(ValueError, match='retry|pages_fetched|account'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_empty_open_without_terminal_confirmations(tmp_path):
    paths = make_snapshot_files(tmp_path)
    write_jsonl(paths['open'], [])
    receipts = strict_receipts(paths)
    for direction in ('ASC', 'DESC'):
        dstats = receipts['open']['per_sort']['TOKENS']['directions'][direction]
        dstats['terminal_confirmations'] = 0
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='confirmation|terminal'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_rejects_activity_without_next_offset_proof(tmp_path):
    def mutate(receipts):
        receipts['activity']['next_offset_proof'] = None
    with pytest.raises(ValueError, match='next_offset|terminal|proof'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_activity_nonmonotonic_page_timestamps(tmp_path):
    def mutate(receipts):
        receipts['activity']['page_timestamps'] = [[900, 1000]]
        receipts['activity']['page_first_ts'] = [900]
        receipts['activity']['page_last_ts'] = [1000]
        receipts['activity']['page_timestamps_descending'] = False
    with pytest.raises(ValueError, match='timestamp|descending|monotonic'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_activity_request_accounting_mismatch(tmp_path):
    def mutate(receipts):
        receipts['activity']['retry_requests'] += 1
    with pytest.raises(ValueError, match='retry|pages_fetched|account'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_activity_terminal_evidence_offset_mismatch(tmp_path):
    def mutate(receipts):
        terminal = receipts['activity']['offset_evidence'][-1]
        assert terminal['terminal_confirmation'] is True
        terminal['offset'] = 100

    with pytest.raises(ValueError, match='terminal.*offset|next_offset'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_activity_missing_confirmation_evidence(tmp_path):
    def mutate(receipts):
        receipts['activity']['next_offset_empty_confirmations'] = 0
        receipts['activity']['terminal_confirmations'] = 0
    with pytest.raises(ValueError, match='confirmation|terminal'):
        build_strict(tmp_path, mutate)


def test_receipt_expectations_rejects_nonpositive_window(tmp_path):
    with pytest.raises(ValueError, match='window_hours'):
        ts.receipt_expectations('2026-10-30T12:00:00Z', window_hours=0)
    paths = make_snapshot_files(tmp_path)
    with pytest.raises(ValueError, match='window_hours'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', window_hours=0)


def test_manifest_rejects_capture_end_after_capture_start(tmp_path):
    paths = make_snapshot_files(tmp_path)
    with pytest.raises(ValueError, match='capture_end|started'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:01Z')


def test_manifest_rejects_source_time_outside_capture(tmp_path):
    paths = make_snapshot_files(tmp_path)
    receipts = strict_receipts(paths)
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    sources = strict_sources()
    sources['open']['started_utc'] = '2026-10-30T11:59:59Z'
    with pytest.raises(ValueError, match='sources.open|contain|started'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=sources)


def test_build_manifest_has_no_expectation_override_bypass(tmp_path):
    paths = make_snapshot_files(tmp_path)
    with pytest.raises(TypeError):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_expectations_override={})


def test_standalone_activity_page_default_matches_capture():
    assert ts.activity_contract.DEFAULT_PAGES == ts.CAPTURE_ACTIVITY_PAGES


def test_manifest_accepts_confirmed_empty_closed_history(tmp_path):
    paths = make_snapshot_files(tmp_path)
    write_jsonl(paths['closed'], [])
    receipts = strict_receipts(paths)
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    manifest = ts.build_manifest(
        str(paths['closed']), str(paths['open']), str(paths['activity']),
        '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
        '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
        sources=strict_sources())
    assert manifest['closed']['rows'] == 0
    assert receipts['closed']['empty_history'] is True


def test_manifest_rejects_far_tail_recovered_empty_without_confirmation(tmp_path):
    def mutate(receipts):
        receipts['closed']['initial_failures'] = [150]
        receipts['closed']['retry_requests'] += 1
        receipts['closed']['pages_retried'] += 1
        receipts['closed']['pages_fetched'] += 1
        receipts['closed']['recovered_failures'] = [150]
        receipts['closed']['recovered_empty_failures'] = [150]
        receipts['closed']['ignored_far_tail_recovered_empty_failures'] = [150]
        evidence = next(
            record for record in receipts['closed']['offset_evidence']
            if record['offset'] == 150)
        evidence['retry_requests'] += 1
        evidence['requests'] += 1
    with pytest.raises(ValueError, match='recovered.?empty|unresolved'):
        build_strict(tmp_path, mutate)


def test_manifest_accepts_activity_below_floor_ordered_proof(tmp_path):
    paths = make_snapshot_files(tmp_path)
    receipts = strict_receipts(paths)
    apply_below_floor_activity_proof(paths, receipts)
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    manifest = ts.build_manifest(
        str(paths['closed']), str(paths['open']), str(paths['activity']),
        '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
        '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
        sources=strict_sources())
    assert manifest['activity']['rows'] == 1


def test_manifest_rejects_below_floor_terminal_offset_mismatch(tmp_path):
    paths = make_snapshot_files(tmp_path)
    receipts = strict_receipts(paths)
    activity_receipt = apply_below_floor_activity_proof(paths, receipts)
    activity_receipt['next_offset'] = 1
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='below-floor.*offset|next_offset'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_accepts_activity_empty_confirmed_after_below_floor_page(
        tmp_path):
    paths = make_snapshot_files(tmp_path)
    floor = ts.receipt_expectations('2026-10-30T12:00:00Z')['activity']['floor']
    below_floor = activity(transactionHash='0xbelowempty', timestamp=floor - 1)
    write_jsonl(paths['activity'], [])
    receipts = strict_receipts(paths)
    r = receipts['activity']
    confirmations = r['empty_confirmations']
    r.update(
        pages_fetched=4,
        logical_pages=2,
        retry_requests=2,
        terminal_confirmations=confirmations,
        empty_responses=confirmations,
        page_offsets=[0],
        page_sizes=[1],
        offset_evidence=[
            dict(offset=0, size=1, requests=1, retries=0,
                 empty_responses=0, terminal_confirmation=False),
            dict(offset=1, size=0, requests=confirmations,
                 retries=confirmations - 1, empty_responses=confirmations,
                 terminal_confirmation=True),
        ],
        page_timestamps=[[floor - 1]],
        page_row_keys=[[list(ts.activity_contract._key(below_floor))]],
        page_first_ts=[floor - 1],
        page_last_ts=[floor - 1],
        rows_fetched=1,
        row_count=0,
        oldest_seen_ts=floor - 1,
        oldest_ts=None,
        newest_ts=None,
        floor_rows=0,
        short_page_continued_count=1,
        terminal_empty_confirmed=True,
        next_offset=1,
        next_offset_size=0,
        next_offset_empty_confirmations=confirmations,
        next_offset_first_ts=None,
        next_offset_last_ts=None,
        next_offset_proof='empty_confirmed',
        empty_view=True,
    )
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    manifest = ts.build_manifest(
        str(paths['closed']), str(paths['open']), str(paths['activity']),
        '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
        '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
        sources=strict_sources())
    assert manifest['activity']['rows'] == 0


def test_manifest_rejects_below_floor_probe_without_crossing_page(tmp_path):
    paths = make_snapshot_files(tmp_path)
    floor = ts.receipt_expectations('2026-10-30T12:00:00Z')['activity']['floor']
    floor_row = activity(timestamp=floor)
    below_probe = activity(transactionHash='0xprobe', timestamp=floor - 1)
    write_jsonl(paths['activity'], [floor_row])
    receipts = strict_receipts(paths)
    r = receipts['activity']
    r.update(
        pages_fetched=2,
        logical_pages=2,
        retry_requests=0,
        terminal_confirmations=0,
        empty_responses=0,
        page_offsets=[0, 1],
        page_sizes=[1, 1],
        offset_evidence=[
            dict(offset=0, size=1, requests=1, retries=0,
                 empty_responses=0, terminal_confirmation=False),
            dict(offset=1, size=1, requests=1, retries=0,
                 empty_responses=0, terminal_confirmation=False),
        ],
        page_timestamps=[[floor], [floor - 1]],
        page_row_keys=[
            [list(ts.activity_contract._key(floor_row))],
            [list(ts.activity_contract._key(below_probe))],
        ],
        page_first_ts=[floor, floor - 1],
        page_last_ts=[floor, floor - 1],
        rows_fetched=2,
        row_count=1,
        oldest_seen_ts=floor - 1,
        oldest_ts=floor,
        newest_ts=floor,
        floor_rows=1,
        short_page_continued_count=1,
        terminal_empty_confirmed=False,
        next_offset=1,
        next_offset_size=1,
        next_offset_empty_confirmations=0,
        next_offset_first_ts=floor - 1,
        next_offset_last_ts=floor - 1,
        next_offset_proof='below_floor',
    )
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='boundary|crossing|below-floor'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_capture_snapshot_rejects_nonpositive_window_before_running(tmp_path):
    with pytest.raises(ValueError, match='window_hours'):
        ts.capture_snapshot(
            root=tmp_path, out_root=str(tmp_path / 'snapshots'),
            end_iso='2026-10-30T12:00:00Z', window_hours=0,
            runner=make_fake_runner({}), now_fn=lambda: '2026-10-30T12:00:05Z')


def test_capture_snapshot_rejects_future_capture_end(tmp_path):
    with pytest.raises(ValueError, match='end_iso|after capture start'):
        ts.capture_snapshot(
            root=tmp_path, out_root=str(tmp_path / 'snapshots'),
            end_iso='2026-10-30T12:00:06Z', window_hours=24,
            runner=make_fake_runner({}), now_fn=lambda: '2026-10-30T12:00:05Z')


def test_manifest_rejects_rehashed_forged_closed_page(tmp_path):
    def mutate(receipts):
        forged = [{'asset': 'forged'}]
        receipts['closed']['page_hashes'][0] = ts.closed_contract._page_sha256(forged)
        receipts['closed']['page_hashes_sha256'] = hashlib.sha256(
            '\n'.join(receipts['closed']['page_hashes']).encode('utf-8')).hexdigest()
    with pytest.raises(ValueError, match='page hash|data rows'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_fresh_closed_uncovered_rows(tmp_path):
    paths = make_snapshot_files(tmp_path)
    receipts = strict_receipts(paths)
    extra = row(asset='extra-uncovered', conditionId='extra-condition')
    write_jsonl(paths['closed'], [row(asset='a1'), extra])
    receipts['closed'].update(
        rows_fetched=2,
        unique_rows=2,
        published_rows=2,
        existing_rows=1,
        new_assets=1,
        data_sha256=_file_sha(paths['closed']),
    )
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='existing_rows|uncovered|page hash'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_accepts_closed_true_continuation_pages(tmp_path, monkeypatch):
    paths, closed_path, _, receipt_paths = build_continuation_inputs(
        tmp_path, monkeypatch)
    manifest = ts.build_manifest(
        str(closed_path), str(paths['open']), str(paths['activity']),
        '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
        '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
        sources=strict_sources())
    assert manifest['closed']['rows'] == 2


def test_manifest_accepts_late_rows_at_reprobed_fixed_boundary(
        tmp_path, monkeypatch):
    paths, closed_path, _, receipt_paths = build_late_boundary_inputs(
        tmp_path, monkeypatch)
    manifest = ts.build_manifest(
        str(closed_path), str(paths['open']), str(paths['activity']),
        '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
        '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
        sources=strict_sources())
    assert manifest['closed']['rows'] == 12


def test_manifest_rejects_late_boundary_receipt_without_probe_evidence(
        tmp_path, monkeypatch):
    paths, closed_path, receipt_path, receipt_paths = build_late_boundary_inputs(
        tmp_path, monkeypatch)
    receipt = json.loads(receipt_path.read_text())
    receipt['fixed_boundary_probe_offsets'] = []
    receipt['fixed_boundary_probe_requests'] = []
    receipt['fixed_boundary_probe_confirmations'] = []
    receipt_path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match='fixed-boundary'):
        ts.build_manifest(
            str(closed_path), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_rejects_nonempty_continuation_without_requests(
        tmp_path, monkeypatch):
    paths, closed_path, receipt_path, receipt_paths = build_continuation_inputs(
        tmp_path, monkeypatch)
    receipt = json.loads(receipt_path.read_text())
    evidence = next(
        record for record in receipt['offset_evidence'] if record['offset'] == 1)
    assert evidence['retry_requests'] == 1
    evidence['retry_requests'] = 0
    evidence['requests'] = 0
    receipt['retry_requests'] -= 1
    receipt['pages_retried'] -= 1
    receipt['pages_fetched'] -= 1
    receipt_path.write_text(json.dumps(receipt))
    with pytest.raises(
            ValueError, match='non-empty.*request|continuation-probe'):
        ts.build_manifest(
            str(closed_path), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_rejects_activity_split_page_duplicate(tmp_path):
    paths = make_snapshot_files(tmp_path)
    duplicate = activity(transactionHash='0xdup', timestamp=1793361600)
    write_jsonl(paths['activity'], [duplicate, dict(duplicate)])
    receipts = strict_receipts(paths)
    r = receipts['activity']
    r.update(
        pages_fetched=5,
        logical_pages=3,
        retry_requests=2,
        terminal_confirmations=3,
        empty_responses=3,
        page_sizes=[1, 1],
        offset_evidence=[
            dict(offset=0, size=1, requests=1, retries=0,
                 empty_responses=0, terminal_confirmation=False),
            dict(offset=1, size=1, requests=1, retries=0,
                 empty_responses=0, terminal_confirmation=False),
            dict(offset=2, size=0, requests=3, retries=2,
                 empty_responses=3, terminal_confirmation=True),
        ],
        page_offsets=[0, 1],
        page_timestamps=[[1793361600], [1793361600]],
        page_row_keys=[
            [list(ts.activity_contract._key(duplicate))],
            [list(ts.activity_contract._key(duplicate))],
        ],
        page_first_ts=[1793361600, 1793361600],
        page_last_ts=[1793361600, 1793361600],
        rows_fetched=2,
        row_count=2,
        oldest_seen_ts=1793361600,
        oldest_ts=1793361600,
        newest_ts=1793361600,
        short_page_continued_count=2,
        next_offset=2,
        cross_page_duplicate_count=0,
    )
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='duplicate|page.*membership'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_rejects_activity_page_timestamp_after_end(tmp_path):
    def mutate(receipts):
        end = receipts['activity']['end']
        receipts['activity']['page_timestamps'] = [[end + 1]]
        receipts['activity']['page_first_ts'] = [end + 1]
        receipts['activity']['page_last_ts'] = [end + 1]
    with pytest.raises(ValueError, match='timestamp|window|end'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_activity_more_pages_than_requested(tmp_path):
    paths = make_snapshot_files(tmp_path)
    end = ts.receipt_expectations('2026-10-30T12:00:00Z')['activity']['end']
    activity_rows = [
        activity(transactionHash=f'0x{i}', timestamp=end) for i in range(101)]
    write_jsonl(paths['activity'], activity_rows)
    receipts = strict_receipts(paths)
    r = receipts['activity']
    r.update(
        pages_fetched=104,
        logical_pages=102,
        retry_requests=2,
        terminal_confirmations=3,
        empty_responses=3,
        page_sizes=[1] * 101,
        page_offsets=list(range(101)),
        page_timestamps=[[end] for _ in range(101)],
        page_row_keys=[
            [list(ts.activity_contract._key(row))] for row in activity_rows
        ],
        page_first_ts=[end] * 101,
        page_last_ts=[end] * 101,
        rows_fetched=101,
        row_count=101,
        oldest_seen_ts=end,
        oldest_ts=end,
        newest_ts=end,
        short_page_continued_count=101,
        next_offset=101,
    )
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    with pytest.raises(ValueError, match='pages_requested|logical_pages|page count'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=strict_sources())


def test_manifest_rejects_impossible_activity_confirmation_counts(tmp_path):
    def mutate(receipts):
        receipts['activity']['terminal_confirmations'] = 999
        receipts['activity']['empty_responses'] = 999
        receipts['activity']['retry_requests'] = 998
        receipts['activity']['pages_fetched'] = 1000
    with pytest.raises(ValueError, match='confirmation|pages_fetched|empty'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_source_elapsed_interval_mismatch(tmp_path):
    paths = make_snapshot_files(tmp_path)
    receipts = strict_receipts(paths)
    receipt_paths = {}
    for key, payload in receipts.items():
        receipt_path = paths[key].with_suffix('.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    sources = strict_sources()
    sources['closed']['elapsed_seconds'] = 99.0
    with pytest.raises(ValueError, match='elapsed|interval'):
        ts.build_manifest(
            str(paths['closed']), str(paths['open']), str(paths['activity']),
            '2026-10-30T12:00:00Z', '2026-10-30T12:01:00Z',
            '2026-10-30T12:00:00Z', receipt_paths=receipt_paths,
            sources=sources)


def test_manifest_rejects_closed_inflated_counts_without_offset_evidence(
        tmp_path):
    def mutate(receipts):
        receipts['closed']['retry_requests'] += 2
        receipts['closed']['pages_retried'] += 2
        receipts['closed']['pages_fetched'] += 2

    with pytest.raises(ValueError, match='offset evidence|retry|pages_fetched'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_open_inflated_counts_without_offset_evidence(
        tmp_path):
    def mutate(receipts):
        stats = receipts['open']['per_sort']['TOKENS']
        for direction in ('ASC', 'DESC'):
            dstats = stats['directions'][direction]
            dstats['retry_requests'] += 1
            dstats['empty_retries'] += 1
            dstats['pages_fetched'] += 1
        stats['retry_requests'] += 2
        stats['pages_retried'] += 2
        stats['empty_retries'] += 2
        stats['pages_fetched'] += 2

    with pytest.raises(ValueError, match='offset evidence|retry|pages_fetched'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_activity_inflated_counts_without_offset_evidence(
        tmp_path):
    def mutate(receipts):
        receipts['activity']['retry_requests'] += 1
        receipts['activity']['pages_fetched'] += 1

    with pytest.raises(ValueError, match='offset evidence|retry|pages_fetched'):
        build_strict(tmp_path, mutate)


def test_manifest_rejects_open_terminal_confirmation_before_last_page(tmp_path):
    def mutate(receipts):
        direction = receipts['open']['per_sort']['TOKENS']['directions']['ASC']
        direction['terminal_confirmation_offsets'] = [0]

    with pytest.raises(ValueError, match='terminal confirmation offset'):
        build_strict(tmp_path, mutate)


@pytest.mark.parametrize('mutate, match', [
    (lambda r: r['closed'].__setitem__(
        'page_sizes', [-1] + r['closed']['page_sizes'][1:]),
     'non-negative|page size'),
    (lambda r: r['closed'].__setitem__('terminal_offsets', [1, 1]),
     'terminal_offsets'),
    (lambda r: r['closed'].__setitem__('terminal_offsets', [51, 1]),
     'terminal_offsets'),
    (lambda r: r['open']['per_sort']['TOKENS']['directions']['ASC'].__setitem__(
        'terminal_confirmation_offsets', [1, 1]),
     'terminal confirmation offset'),
    (lambda r: r['open'].__setitem__('union', 2),
     'union'),
    (lambda r: r['open']['per_sort']['TOKENS'].__setitem__('unique', 2),
     'unique'),
    (lambda r: r['open']['per_sort']['INITIAL'].__setitem__('added', 1),
     'added|union'),
    (lambda r: r['activity'].__setitem__('page_offsets', [1]),
     'offset'),
])
def test_manifest_rejects_semantically_impossible_receipt_metadata(
        tmp_path, mutate, match):
    def run_mutation(receipts):
        mutate(receipts)

    with pytest.raises(ValueError, match=match):
        build_strict(tmp_path, run_mutation)
