#!/usr/bin/env python3
"""Bounded, memory-safe inventory of an append-only CLOB L2 JSONL tape.

This is deliberately an audit tool, not a replay.  It decodes one line at a
time, retains only aggregate counters and bounded schema/sample metadata, and
never stores decoded books or deltas.
"""
from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if out != out or out in (float('inf'), float('-inf')):
        return None
    return out


def _bump(track: dict[str, Any], value: float | int) -> None:
    old = track.get('min')
    track['min'] = value if old is None else min(old, value)
    old = track.get('max')
    track['max'] = value if old is None else max(old, value)


def _event_type(envelope: dict[str, Any]) -> str:
    if isinstance(envelope.get('status_event'), dict):
        return 'status:' + str(envelope['status_event'].get('event') or 'unknown')
    if 'boundary' in envelope:
        return 'boundary:' + str(envelope.get('boundary') or 'unknown')
    event = envelope.get('event')
    if isinstance(event, dict):
        return 'event:' + str(event.get('event_type') or event.get('event') or 'unknown')
    return 'unknown'


def audit(path: Path, *, max_lines: int | None, sample_limit: int,
          progress_every: int) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    envelope_keys: Counter[str] = Counter()
    event_keys: Counter[str] = Counter()
    bad_json = 0
    bad_json_samples: list[dict[str, Any]] = []
    unknown_samples: list[dict[str, Any]] = []
    empty_lines = 0
    total_lines = 0
    total_bytes = 0
    max_line_bytes = 0
    book_rows = book_bids = book_asks = 0
    book_hash = book_ts = book_tick = 0
    price_change_rows = changes = 0
    changes_hash = changes_bid = changes_ask = 0
    sides: Counter[str] = Counter()
    currencies: Counter[str] = Counter()
    tokens: set[str] = set()
    received = {'count': 0, 'min': None, 'max': None, 'nonpositive': 0}
    written = {'count': 0, 'min': None, 'max': None, 'nonpositive': 0}
    server = {'count': 0, 'min': None, 'max': None, 'nonpositive': 0, 'invalid': 0}
    levels = {'count': 0, 'min': None, 'max': None, 'zero': 0}
    starts = stops = statuses = 0
    status_names: Counter[str] = Counter()
    boundary_complete_true = 0
    boundary_complete_false = 0
    boundary_universe_fresh_true = 0
    boundary_universe_fresh_false = 0
    manifest_refs = 0
    stopped = False
    started = time.monotonic()

    with path.open('r', encoding='utf-8', errors='strict') as fh:
        for raw in fh:
            total_lines += 1
            if total_lines % progress_every == 0:
                print(
                    f'{path.name}: lines={total_lines:,} bytes={total_bytes:,} '
                    f'types={dict(counts)} maxrss_kb=unknown',
                    file=sys.stderr, flush=True)
            line_bytes = len(raw.encode('utf-8'))
            total_bytes += line_bytes
            max_line_bytes = max(max_line_bytes, line_bytes)
            if not raw.strip():
                empty_lines += 1
                continue
            try:
                envelope = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                bad_json += 1
                if len(bad_json_samples) < sample_limit:
                    bad_json_samples.append({
                        'line': total_lines,
                        'line_bytes': line_bytes,
                        'error': type(exc).__name__,
                        'prefix': raw[:120],
                    })
                continue
            if not isinstance(envelope, dict):
                bad_json += 1
                if len(bad_json_samples) < sample_limit:
                    bad_json_samples.append({
                        'line': total_lines,
                        'line_bytes': line_bytes,
                        'error': 'non_object_json',
                        'prefix': raw[:120],
                    })
                continue
            typ = _event_type(envelope)
            counts[typ] += 1
            envelope_keys[','.join(sorted(envelope))] += 1
            received_ts = _num(envelope.get('received_ts'))
            if received_ts is not None:
                received['count'] += 1
                _bump(received, received_ts)
                if received_ts <= 0:
                    received['nonpositive'] += 1
            written_ts = _num(envelope.get('written_ts'))
            if written_ts is not None:
                written['count'] += 1
                _bump(written, written_ts)
                if written_ts <= 0:
                    written['nonpositive'] += 1
            status = envelope.get('status_event')
            if isinstance(status, dict):
                statuses += 1
                status_names[str(status.get('event') or 'unknown')] += 1
            if 'boundary' in envelope:
                if envelope.get('boundary') == 'start':
                    starts += 1
                elif envelope.get('boundary') == 'stop':
                    stops += 1
                if isinstance(envelope.get('session_complete'), bool):
                    if envelope['session_complete']:
                        boundary_complete_true += 1
                    else:
                        boundary_complete_false += 1
                if isinstance(envelope.get('universe_fresh'), bool):
                    if envelope['universe_fresh']:
                        boundary_universe_fresh_true += 1
                    else:
                        boundary_universe_fresh_false += 1
                if envelope.get('manifest_path') and envelope.get('manifest_sha256'):
                    manifest_refs += 1
            event = envelope.get('event')
            if not isinstance(event, dict):
                if typ == 'unknown' and len(unknown_samples) < sample_limit:
                    unknown_samples.append({
                        'line': total_lines, 'line_bytes': line_bytes,
                        'keys': sorted(envelope), 'prefix': raw[:120],
                    })
                continue
            event_keys[','.join(sorted(event))] += 1
            server_ts = _num(event.get('timestamp'))
            if server_ts is not None:
                server['count'] += 1
                _bump(server, server_ts)
                if server_ts <= 0:
                    server['nonpositive'] += 1
            elif event.get('timestamp') is not None:
                server['invalid'] += 1
            etype = str(event.get('event_type') or event.get('event') or 'unknown')
            if etype == 'book':
                book_rows += 1
                bids = event.get('bids')
                asks = event.get('asks')
                bids = bids if isinstance(bids, list) else []
                asks = asks if isinstance(asks, list) else []
                book_bids += len(bids)
                book_asks += len(asks)
                level_count = len(bids) + len(asks)
                levels['count'] += 1
                _bump(levels, level_count)
                if level_count == 0:
                    levels['zero'] += 1
                if event.get('hash'):
                    book_hash += 1
                if event.get('timestamp') not in (None, ''):
                    book_ts += 1
                if event.get('tick_size') not in (None, ''):
                    book_tick += 1
                if event.get('asset_id'):
                    tokens.add(str(event['asset_id']))
            elif etype == 'price_change':
                price_change_rows += 1
                changes_list = event.get('price_changes')
                if not isinstance(changes_list, list):
                    changes_list = []
                changes += len(changes_list)
                for change in changes_list:
                    if not isinstance(change, dict):
                        continue
                    if change.get('hash'):
                        changes_hash += 1
                    if change.get('best_bid') not in (None, ''):
                        changes_bid += 1
                    if change.get('best_ask') not in (None, ''):
                        changes_ask += 1
                    side = str(change.get('side') or '')
                    if side:
                        sides[side] += 1
                    token = change.get('asset_id') or change.get('token_id')
                    if token:
                        tokens.add(str(token))
                    currency = change.get('currency') or event.get('currency')
                    if currency:
                        currencies[str(currency)] += 1
            if max_lines is not None and total_lines >= max_lines:
                stopped = True
                break

    elapsed = time.monotonic() - started
    return {
        'path': str(path),
        'size_bytes': path.stat().st_size,
        'sampled_bytes': total_bytes,
        'sample_complete': not stopped and total_bytes == path.stat().st_size,
        'max_lines': max_lines,
        'lines': total_lines,
        'empty_lines': empty_lines,
        'bad_json': bad_json,
        'bad_json_samples': bad_json_samples,
        'unknown_samples': unknown_samples,
        'event_types': dict(sorted(counts.items())),
        'envelope_keys': dict(envelope_keys.most_common(20)),
        'event_keys': dict(event_keys.most_common(20)),
        'received_ts': received,
        'written_ts': written,
        'server_timestamp': server,
        'book': {
            'rows': book_rows, 'levels': levels,
            'bid_levels': book_bids, 'ask_levels': book_asks,
            'with_hash': book_hash, 'with_timestamp': book_ts,
            'with_tick_size': book_tick,
        },
        'price_change': {
            'rows': price_change_rows, 'changes': changes,
            'with_hash': changes_hash, 'with_best_bid': changes_bid,
            'with_best_ask': changes_ask, 'sides': dict(sides),
            'currencies': dict(currencies),
        },
        'status': {'rows': statuses, 'events': dict(status_names)},
        'boundaries': {
            'starts': starts, 'stops': stops,
            'session_complete_true': boundary_complete_true,
            'session_complete_false': boundary_complete_false,
            'universe_fresh_true': boundary_universe_fresh_true,
            'universe_fresh_false': boundary_universe_fresh_false,
            'manifest_refs': manifest_refs,
        },
        'unique_tokens_seen': len(tokens),
        'max_line_bytes': max_line_bytes,
        'elapsed_seconds': round(elapsed, 3),
        'maxrss_kib': int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', action='append', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--max-lines', type=int, default=None)
    ap.add_argument('--sample-limit', type=int, default=20)
    ap.add_argument('--progress-every', type=int, default=100_000)
    args = ap.parse_args(argv)
    if args.max_lines is not None and args.max_lines <= 0:
        raise SystemExit('--max-lines must be positive')
    rows = [audit(Path(p), max_lines=args.max_lines, sample_limit=args.sample_limit,
                  progress_every=args.progress_every) for p in args.input]
    payload = {
        'schema': 'clob_l2_stream_audit_v1',
        'generated_at_utc': __import__('datetime').datetime.now(
            __import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'inputs': rows,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    os.replace(tmp, out)
    print(out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
