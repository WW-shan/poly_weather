#!/usr/bin/env python3
"""Read-only structural audit of a frozen tape snapshot.

This checks data integrity, not strategy profitability.  It is deliberately
separate from replay audits: a replay can be internally consistent while its
input tape is truncated, unsorted, duplicated, or missing settlements.

Run:
  python3 scripts/audit_frozen_tape.py \
    --tape data/research/_frozen/tape_20261025T1850Z \
    --activity-glob 'data/activity_windows/2026-10-1[5-9]_24h.jsonl' \
    --activity-glob 'data/activity_windows/2026-10-2[0-2]_24h.jsonl' \
    --json data/research/end_horizon/old_data_audit_2026-10-27/structural_audit.json
"""
import argparse
import collections
import datetime as dt
import glob
import json
import math
import os
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import pmlib


def _f(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _valid_cond(value):
    return (isinstance(value, str) and len(value) == 66
            and value.startswith('0x') and all(c in '0123456789abcdef'
                                               for c in value[2:]))


def window_coverage(snapshot_ts, start, end, max_gap=600.0):
    """Return fresh-time coverage for one half-open window.

    ``snapshot_ts`` must be an iterable of integer epochs.  A window is
    considered stale whenever the gap since the previous snapshot (including
    the window boundary) exceeds ``max_gap``.  This is intentionally a
    time-based measure, not a count of rows or conditions.
    """
    start = int(start)
    end = int(end)
    if end <= start:
        raise ValueError('window end must be after start')
    inside = sorted({int(ts) for ts in snapshot_ts if start <= ts < end})
    points = [start] + inside + [end]
    gaps = [b - a for a, b in zip(points, points[1:])]
    silence = sum(g for g in gaps if g > float(max_gap))
    internal = [b - a for a, b in zip(inside, inside[1:])]
    return dict(
        snapshots=len(inside),
        coverage=1.0 - silence / float(end - start),
        silence_s=silence,
        max_internal_gap_s=max(internal) if internal else 0,
        gaps_over_threshold=sum(g > float(max_gap) for g in gaps),
    )


def audit_books(path, window_starts=None):
    out = dict(rows=0, first_ts=None, last_ts=None, unique_conditions=0,
               duplicate_cond_ts=0, out_of_order_cond_ts=0,
               invalid_ts=0, invalid_cond=0, invalid_price=0,
               crossed=0, negative_size=0, missing_price=0,
               unique_snapshot_ts=0, max_snapshot_gap_s=0,
               snapshot_gaps_over_600s=0)
    last_cond_ts = {}
    snapshots = set()
    prev_ts = None
    with open(path, 'rb') as fh:
        for lineno, raw in enumerate(fh, 1):
            if not raw.strip():
                continue
            try:
                row = pmlib.loads_strict(raw.decode('utf-8'))
            except Exception as exc:
                raise ValueError(f'{path}:{lineno}: malformed row: {exc}') from exc
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: row is not an object')
            out['rows'] += 1
            ts = _f(row.get('ts'))
            if ts is None or ts <= 0 or not math.isfinite(ts):
                out['invalid_ts'] += 1
                continue
            ts = int(ts)
            out['first_ts'] = ts if out['first_ts'] is None else min(out['first_ts'], ts)
            out['last_ts'] = ts if out['last_ts'] is None else max(out['last_ts'], ts)
            if prev_ts is not None and ts < prev_ts:
                out['out_of_order_cond_ts'] += 1
            prev_ts = ts
            snapshots.add(ts)
            cond = row.get('cond')
            if not _valid_cond(cond):
                out['invalid_cond'] += 1
                continue
            cond = cond.lower()
            last = last_cond_ts.get(cond)
            if last is not None:
                if ts == last:
                    out['duplicate_cond_ts'] += 1
                elif ts < last:
                    out['out_of_order_cond_ts'] += 1
            last_cond_ts[cond] = max(ts, last or 0)
            vals = {}
            for key in ('yes_bid', 'yes_ask', 'no_bid', 'no_ask'):
                v = _f(row.get(key))
                if v is None:
                    out['missing_price'] += 1
                elif not (0.0 <= v <= 1.0 and math.isfinite(v)):
                    out['invalid_price'] += 1
                vals[key] = v
            if all(v is not None for v in vals.values()):
                if vals['yes_bid'] > vals['yes_ask'] or vals['no_bid'] > vals['no_ask']:
                    out['crossed'] += 1
            for key in ('yes_bid_sz', 'yes_ask_sz', 'no_bid_sz', 'no_ask_sz'):
                v = _f(row.get(key))
                if v is not None and (v < 0 or not math.isfinite(v)):
                    out['negative_size'] += 1
    out['unique_conditions'] = len(last_cond_ts)
    out['unique_snapshot_ts'] = len(snapshots)
    ordered = sorted(snapshots)
    gaps = [b - a for a, b in zip(ordered, ordered[1:])]
    out['max_snapshot_gap_s'] = max(gaps) if gaps else 0
    out['snapshot_gaps_over_600s'] = sum(g > 600 for g in gaps)
    if window_starts:
        out['window_coverage_600s'] = {}
        for start in window_starts:
            key = dt.datetime.fromtimestamp(
                int(start), dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            out['window_coverage_600s'][key] = window_coverage(
                ordered, int(start), int(start) + 86400)
    return out


def audit_prints(path):
    out = dict(rows=0, first_ts=None, last_ts=None, out_of_order=0,
               duplicate_full_key=0, invalid_ts=0, invalid_cond=0,
               invalid_side=0, invalid_price=0, invalid_size=0,
               missing_asset=0, missing_wallet=0, unique_conditions=0)
    seen = set()
    conds = set()
    prev_ts = None
    with open(path, 'rb') as fh:
        for lineno, raw in enumerate(fh, 1):
            if not raw.strip():
                continue
            try:
                row = pmlib.loads_strict(raw.decode('utf-8'))
            except Exception as exc:
                raise ValueError(f'{path}:{lineno}: malformed row: {exc}') from exc
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: row is not an object')
            out['rows'] += 1
            ts = _f(row.get('ts'))
            if ts is None or ts <= 0 or not math.isfinite(ts):
                out['invalid_ts'] += 1
                continue
            ts = int(ts)
            out['first_ts'] = ts if out['first_ts'] is None else min(out['first_ts'], ts)
            out['last_ts'] = ts if out['last_ts'] is None else max(out['last_ts'], ts)
            if prev_ts is not None and ts < prev_ts:
                out['out_of_order'] += 1
            prev_ts = ts
            cond = row.get('cond')
            if not _valid_cond(cond):
                out['invalid_cond'] += 1
            else:
                conds.add(cond.lower())
            side = row.get('side')
            if side not in ('BUY', 'SELL'):
                out['invalid_side'] += 1
            price = _f(row.get('price'))
            if price is None or not (0.0 <= price <= 1.0 and math.isfinite(price)):
                out['invalid_price'] += 1
            size = _f(row.get('size'))
            if size is None or size <= 0 or not math.isfinite(size):
                out['invalid_size'] += 1
            asset = row.get('asset')
            wallet = row.get('wallet')
            if not asset:
                out['missing_asset'] += 1
            if not wallet:
                out['missing_wallet'] += 1
            key = (ts, cond, asset, side, price, size, wallet)
            if key in seen:
                out['duplicate_full_key'] += 1
            else:
                seen.add(key)
    out['unique_conditions'] = len(conds)
    return out


def audit_universe_hist(path):
    out = dict(snapshots=0, rows=0, first_ts=None, last_ts=None,
               out_of_order_snapshots=0, duplicate_cond_in_snapshot=0,
               invalid_cond=0, missing_end=0, invalid_end=0,
               highest_temp_conditions=0)
    prev_ts = None
    conds = set()
    with open(path, 'rb') as fh:
        for lineno, raw in enumerate(fh, 1):
            if not raw.strip():
                continue
            try:
                doc = pmlib.loads_strict(raw.decode('utf-8'))
            except Exception as exc:
                raise ValueError(f'{path}:{lineno}: malformed snapshot: {exc}') from exc
            if not isinstance(doc, dict) or not isinstance(doc.get('rows'), list):
                raise ValueError(f'{path}:{lineno}: snapshot has no row list')
            out['snapshots'] += 1
            ts = _f(doc.get('ts'))
            if ts is not None:
                ts = int(ts)
                out['first_ts'] = ts if out['first_ts'] is None else min(out['first_ts'], ts)
                out['last_ts'] = ts if out['last_ts'] is None else max(out['last_ts'], ts)
                if prev_ts is not None and ts < prev_ts:
                    out['out_of_order_snapshots'] += 1
                prev_ts = ts
            local = set()
            for row in doc['rows']:
                out['rows'] += 1
                cond = str(row.get('conditionId') or '').lower()
                if not _valid_cond(cond):
                    out['invalid_cond'] += 1
                    continue
                if cond in local:
                    out['duplicate_cond_in_snapshot'] += 1
                local.add(cond)
                conds.add(cond)
                slug = str(row.get('slug') or '')
                if 'highest-temperature' in slug:
                    out['highest_temp_conditions'] += 1
                end = row.get('end')
                if not end:
                    out['missing_end'] += 1
                else:
                    try:
                        dt.datetime.fromisoformat(str(end).replace('Z', '+00:00'))
                    except ValueError:
                        out['invalid_end'] += 1
    out['unique_conditions'] = len(conds)
    return out


def audit_pyes(path):
    out = dict(rows=0, invalid_ts=0, invalid_cond=0, invalid_p=0,
               unique_conditions=0)
    conds = set()
    with open(path, 'rb') as fh:
        for lineno, raw in enumerate(fh, 1):
            if not raw.strip():
                continue
            try:
                row = pmlib.loads_strict(raw.decode('utf-8'))
            except Exception as exc:
                raise ValueError(f'{path}:{lineno}: malformed row: {exc}') from exc
            out['rows'] += 1
            ts = _f(row.get('ts'))
            if ts is None or ts <= 0:
                out['invalid_ts'] += 1
            cond = row.get('cond')
            if _valid_cond(cond):
                conds.add(cond.lower())
            else:
                out['invalid_cond'] += 1
            p = _f(row.get('p'))
            if p is None or not (0.0 <= p <= 1.0 and math.isfinite(p)):
                out['invalid_p'] += 1
    out['unique_conditions'] = len(conds)
    return out


def audit_activity(patterns):
    files = []
    for pattern in patterns:
        files.extend(glob.glob(pattern))
    files = sorted({p for p in files if os.path.getsize(p) > 0})
    out = dict(files=len(files), rows=0, duplicates=0,
               cross_file_duplicates=0, bad_rows=0,
               wallets=collections.Counter(), types=collections.Counter(),
               first_ts=None, last_ts=None, conditions=set(),
               highest_conditions=set(), per_file={})
    global_seen = set()
    for path in files:
        # Activity windows are named by their END date and cover
        # [D-1 12:00Z, D 12:00Z), not midnight-to-midnight.
        day = dt.datetime.strptime(os.path.basename(path)[:10],
                                   '%Y-%m-%d').replace(tzinfo=dt.timezone.utc)
        start = (day - dt.timedelta(hours=12)).timestamp()
        end = start + 86400
        seen = set()
        local = dict(rows=0, duplicates=0, bad=0, first_ts=None, last_ts=None,
                     outside=0, wallets=set(), conditions=set())
        for lineno, raw in enumerate(open(path, 'rb'), 1):
            if not raw.strip():
                continue
            try:
                row = pmlib.loads_strict(raw.decode('utf-8'))
            except Exception:
                out['bad_rows'] += 1
                local['bad'] += 1
                continue
            if not isinstance(row, dict):
                out['bad_rows'] += 1
                local['bad'] += 1
                continue
            out['rows'] += 1
            local['rows'] += 1
            ts = _f(row.get('timestamp'))
            if ts is not None:
                ts = int(ts)
                out['first_ts'] = ts if out['first_ts'] is None else min(out['first_ts'], ts)
                out['last_ts'] = ts if out['last_ts'] is None else max(out['last_ts'], ts)
                local['first_ts'] = ts if local['first_ts'] is None else min(local['first_ts'], ts)
                local['last_ts'] = ts if local['last_ts'] is None else max(local['last_ts'], ts)
                if not (start <= ts < end):
                    local['outside'] += 1
            wallet = str(row.get('proxyWallet') or '').lower()
            if wallet:
                out['wallets'][wallet] += 1
                local['wallets'].add(wallet)
            typ = row.get('type')
            if typ:
                out['types'][typ] += 1
            cond = str(row.get('conditionId') or '').lower()
            if _valid_cond(cond):
                out['conditions'].add(cond)
                local['conditions'].add(cond)
            title = row.get('title') or ''
            if 'highest temperature' in title.lower():
                out['highest_conditions'].add(cond)
            key = (row.get('type'), row.get('timestamp'), row.get('transactionHash'),
                   cond, row.get('asset'), row.get('outcome'), row.get('side'),
                   row.get('price'), row.get('size'))
            if key in seen:
                out['duplicates'] += 1
                local['duplicates'] += 1
            else:
                seen.add(key)
                if key in global_seen:
                    out['cross_file_duplicates'] += 1
                else:
                    global_seen.add(key)
        local['wallets'] = len(local['wallets'])
        local['conditions'] = len(local['conditions'])
        out['per_file'][os.path.basename(path)] = local
    out['wallets'] = dict(out['wallets'])
    out['types'] = dict(out['types'])
    out['conditions'] = len(out['conditions'])
    out['highest_conditions'] = len(out['highest_conditions'])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tape', default='data/research/_frozen/tape_20261025T1850Z')
    ap.add_argument('--activity-glob', action='append', default=None)
    ap.add_argument('--book-window', action='append', default=None,
                    help='24h book-coverage window start (ISO UTC); repeatable')
    ap.add_argument('--json', default=None)
    args = ap.parse_args()
    tape = args.tape
    out = {}
    if args.book_window:
        window_starts = []
        for raw in args.book_window:
            stamp = dt.datetime.fromisoformat(str(raw).replace('Z', '+00:00'))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=dt.timezone.utc)
            window_starts.append(int(stamp.timestamp()))
    else:
        window_starts = [
            int(dt.datetime(2026, 10, day, 12, tzinfo=dt.timezone.utc).timestamp())
            for day in range(14, 22)
        ]
    for name, fn in (
            ('books.jsonl', audit_books),
            ('gt.jsonl', audit_prints),
            ('trades.jsonl', audit_prints),
            ('universe_hist.jsonl', audit_universe_hist),
            ('pyes_ledger.jsonl', audit_pyes)):
        path = os.path.join(tape, name)
        if not os.path.exists(path):
            out[name] = {'missing': True}
            continue
        print(f'audit {name} ...', flush=True)
        if name == 'books.jsonl':
            out[name] = fn(path, window_starts=window_starts)
        else:
            out[name] = fn(path)
    patterns = args.activity_glob or [
        'data/activity_windows/2026-10-1[5-9]_24h.jsonl',
        'data/activity_windows/2026-10-2[0-2]_24h.jsonl',
    ]
    print('audit activity windows ...', flush=True)
    out['activity'] = audit_activity(patterns)
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, 'w') as fh:
            json.dump(out, fh, indent=1)
            fh.write('\n')
        print('wrote', args.json)
    print(json.dumps(out, indent=1)[:12000])


if __name__ == '__main__':
    main()
