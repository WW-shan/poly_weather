#!/usr/bin/env python3
"""Read-only integrity audit of the active live data tree.

This is the reproducible counterpart to the hand-maintained
``data/DATA_QUALITY.json`` snapshot.  It deliberately:

  * uses pmlib's strict JSON parser (duplicate keys / NaN / Infinity fail);
  * rejects HTTP-200 API-error bodies in the raw cache;
  * checks every JSONL row's types and ranges before counting it;
  * keys trade/trade-tape rows by the full economic print, including wallet;
  * checks asset -> condition consistency against the universe history;
  * checks books for crossed/invalid prices and duplicate (condition, ts);
  * verifies p_yes ledger last-write-wins uniqueness;
  * audits every shadow state ledger with ledger_audit's replay rule.

The active tape is append-only and can grow while this runs.  A torn final
JSONL line is ignored as an in-flight write; any other malformed line fails
the corresponding semantic counter.  The output is a point-in-time snapshot.

Run:
  python3 scripts/audit_active_data.py --out data/DATA_QUALITY.json
"""
import argparse
import collections
import datetime as dt
import glob
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import ledger_audit  # noqa: E402
import pmlib  # noqa: E402

RAW = 'data/raw'
WEATHER = 'data/weather'
TAPE = 'data/tape'
GT = os.path.join(TAPE, 'gt.jsonl')
TRADES = os.path.join(TAPE, 'trades.jsonl')
BOOKS = os.path.join(TAPE, 'books.jsonl')
EMPTY_BOOKS = os.path.join(TAPE, 'books_empty.jsonl')
EXTRA_BOOKS = os.path.join(TAPE, 'nonweather_books.jsonl')
EXTRA_EMPTY_BOOKS = os.path.join(TAPE, 'nonweather_books_empty.jsonl')
UNIVERSE = os.path.join(TAPE, 'universe.json')
UNIVERSE_HIST = os.path.join(TAPE, 'universe_hist.jsonl')
UNIVERSE_OLD = os.path.join(TAPE, 'universe_old.json')
NONWEATHER = os.path.join(TAPE, 'nonweather_universe.json')
PYES = 'data/weather/pyes_ledger.jsonl'
SETTLED = 'data/settled_cache.json'
FROZEN_PARITY = ('data/research/end_horizon/'
                 'final_audit_2026-10-27_frozen_settlementfix/'
                 'paper_live_parity.json')
CURRENT_PARITY_GLOB = ('data/research/end_horizon/'
                       'paper_live_parity_current_*.json')
_current_parities = sorted(glob.glob(CURRENT_PARITY_GLOB))
DEFAULT_PARITY = _current_parities[-1] if _current_parities else FROZEN_PARITY
DEFAULT_DECISION_STATE = ('data/shadow_combined_q200_tail5_low_m3_s150_'
                          'lowfirst_8095')
STATE_SCOPES = ('decision', 'research', 'archive', 'quarantine')


def _iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')


def _cst(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone(dt.timedelta(hours=8))).strftime(
        '%Y-%m-%d %H:%M:%S CST')


def _bad(store, name, value, limit=20):
    if len(store) < limit:
        store.append({'where': name, 'detail': value})


def _load_json(path):
    return pmlib.load_json_strict(path)


def scan_raw_cache(root=RAW):
    out = dict(files=0, bytes=0, types=collections.Counter(),
               bad_count=0, bad=[], api_error_payloads=0,
               vanished_during_scan=0)
    for path in sorted(glob.glob(os.path.join(root, '*.json'))):
        try:
            size = os.path.getsize(path)
        except OSError:
            out['vanished_during_scan'] += 1
            continue
        out['files'] += 1
        out['bytes'] += size
        try:
            value = _load_json(path)
        except Exception as exc:
            out['bad_count'] += 1
            _bad(out['bad'], path, f'{type(exc).__name__}: {exc}')
            continue
        out['types'][type(value).__name__] += 1
        if pmlib.is_error_payload(value):
            out['api_error_payloads'] += 1
    out['types'] = dict(sorted(out['types'].items()))
    return out


def scan_weather_cache(root=WEATHER):
    """Strictly parse weather forecast/METAR JSON caches (not the JSONL ledger)."""
    out = dict(files=0, bytes=0, types=collections.Counter(), bad_count=0,
               bad=[], api_error_payloads=0, vanished_during_scan=0)
    for path in sorted(glob.glob(os.path.join(root, '*.json'))):
        try:
            size = os.path.getsize(path)
        except OSError:
            out['vanished_during_scan'] += 1
            continue
        out['files'] += 1
        out['bytes'] += size
        try:
            value = _load_json(path)
        except Exception as exc:
            out['bad_count'] += 1
            _bad(out['bad'], path, f'{type(exc).__name__}: {exc}')
            continue
        out['types'][type(value).__name__] += 1
        if pmlib.is_error_payload(value):
            out['api_error_payloads'] += 1
    out['types'] = dict(sorted(out['types'].items()))
    return out


def _iter_jsonl(path, on_bad=None):
    if not os.path.exists(path):
        return
    with open(path, 'rb') as fh:
        lineno = 0
        while True:
            raw = fh.readline()
            if not raw:
                break
            lineno += 1
            if not raw.strip():
                continue
            try:
                value = pmlib._loads_strict(raw.decode('utf-8'))
            except Exception as exc:
                # A writer may append a torn final line between our read and
                # the next poll.  Tolerate only that exact in-flight case; an
                # old, static torn line is corruption and must be counted.
                torn = not raw.endswith(b'\n') and not fh.peek(1)
                if torn:
                    try:
                        age = time.time() - os.path.getmtime(path)
                    except OSError:
                        age = 0.0
                    if age <= 60.0:
                        continue
                if on_bad is not None:
                    on_bad(lineno, exc)
                    continue
                raise
            yield lineno, value


def _valid_price(value):
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(value) and 0.0 <= value <= 1.0


def _valid_size(value):
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(value) and value > 0.0


def scan_trade_tape(path, amap, label):
    out = dict(rows=0, snapshot_bytes=0, bad_json=0, duplicate_full_key=0,
               asset_condition_mismatch=0, invalid_fields=0,
               negative_ingest_lag=0, missing_ingest_ts=0, bad=[])
    if not os.path.exists(path):
        return out
    out['snapshot_bytes'] = os.path.getsize(path)
    seen = set()
    def bad_line(lineno, exc):
        out['bad_json'] += 1
        _bad(out['bad'], f'{path}:{lineno}', f'{type(exc).__name__}: {exc}')

    try:
        for lineno, t in _iter_jsonl(path, on_bad=bad_line):
            out['rows'] += 1
            if not isinstance(t, dict):
                out['invalid_fields'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'row is not an object')
                continue
            try:
                ts = int(t.get('ts') or t.get('timestamp') or 0)
                cond = str(t.get('cond') or t.get('conditionId') or '')
                asset = str(t.get('asset') or '')
                side = str(t.get('side') or '').upper()
                price = float(t.get('price'))
                size = float(t.get('size'))
            except (TypeError, ValueError, OverflowError):
                out['invalid_fields'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'missing/non-numeric field')
                continue
            if (ts <= 0 or not cond or not asset or side not in ('BUY', 'SELL')
                    or not _valid_price(price) or not _valid_size(size)):
                out['invalid_fields'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'out-of-range field')
                continue
            mapped = amap.get(asset)
            if mapped and mapped.lower() != cond.lower():
                out['asset_condition_mismatch'] += 1
                _bad(out['bad'], f'{path}:{lineno}',
                     f'asset {asset[:12]} maps to {mapped}, row says {cond}')
            wallet = str(t.get('wallet') or t.get('proxyWallet') or '').lower()
            key = (ts, cond, asset, price, size, side, wallet)
            if key in seen:
                out['duplicate_full_key'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'duplicate full key')
            seen.add(key)
            if 'ingest_ts' in t:
                try:
                    lag = int(t['ingest_ts']) - ts
                except (TypeError, ValueError, OverflowError):
                    out['invalid_fields'] += 1
                    continue
                if lag < 0:
                    out['negative_ingest_lag'] += 1
                    _bad(out['bad'], f'{path}:{lineno}', f'negative ingest lag {lag}')
            else:
                out['missing_ingest_ts'] += 1
    except Exception as exc:
        out['bad_json'] += 1
        _bad(out['bad'], path, f'{type(exc).__name__}: {exc}')
    return out


def scan_universe_hist(path=UNIVERSE_HIST):
    out = dict(snapshots=0, rows=0, bad_json=0, bad_ts=0, bad_end=0,
               duplicate_within_snapshot=0, missing_cond=0,
               asset_condition_conflict=0, unique_conditions=0,
               asset_map_size=0, snapshot_bytes=0, bad=[])
    if not os.path.exists(path):
        return out, {}
    out['snapshot_bytes'] = os.path.getsize(path)
    condition_ids, token_map = set(), {}
    def bad_line(lineno, exc):
        out['bad_json'] += 1
        _bad(out['bad'], f'{path}:{lineno}', f'{type(exc).__name__}: {exc}')

    try:
        for lineno, snap in _iter_jsonl(path, on_bad=bad_line):
            out['snapshots'] += 1
            if not isinstance(snap, dict):
                out['bad_ts'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'snapshot is not an object')
                continue
            try:
                ts = int(snap.get('ts'))
                rows = snap.get('rows')
            except (TypeError, ValueError):
                out['bad_ts'] += 1
                continue
            if ts <= 0 or not isinstance(rows, list):
                out['bad_ts'] += 1
                continue
            local = set()
            for row in rows:
                out['rows'] += 1
                if not isinstance(row, dict):
                    out['missing_cond'] += 1
                    continue
                cond = str(row.get('conditionId') or '')
                if not cond:
                    out['missing_cond'] += 1
                    continue
                if cond in local:
                    out['duplicate_within_snapshot'] += 1
                local.add(cond)
                condition_ids.add(cond)
                end = row.get('end')
                if end and pmlib.utc_epoch(str(end)) is None:
                    out['bad_end'] += 1
                for leg in ('yes', 'no'):
                    token = str(row.get(leg) or '')
                    if not token:
                        continue
                    previous = token_map.get(token)
                    if previous is not None and previous.lower() != cond.lower():
                        out['asset_condition_conflict'] += 1
                        _bad(out['bad'], f'{path}:{lineno}',
                             f'token {token[:12]} maps to both {previous} and {cond}')
                    token_map[token] = cond
    except Exception as exc:
        out['bad_json'] += 1
        _bad(out['bad'], path, f'{type(exc).__name__}: {exc}')
    out['unique_conditions'] = len(condition_ids)
    out['asset_map_size'] = len(token_map)
    return out, token_map


def load_extra_asset_map(paths=(UNIVERSE, UNIVERSE_OLD, NONWEATHER)):
    token_map = {}
    for path in paths:
        if not os.path.exists(path):
            continue
        try:
            value = _load_json(path)
        except Exception as exc:
            raise ValueError(f'{path}: unreadable universe cache: '
                             f'{type(exc).__name__}: {exc}') from exc
        rows = value.get('rows') if isinstance(value, dict) else value
        if not isinstance(rows, list):
            raise ValueError(f'{path}: universe cache has no row list')
        for row in rows or ():
            if not isinstance(row, dict):
                raise ValueError(f'{path}: universe row is not an object')
            cond = str(row.get('conditionId') or '')
            if not cond:
                continue
            for leg in ('yes', 'no'):
                token = str(row.get(leg) or '')
                if token and token not in token_map:
                    token_map[token] = cond
    return token_map


def scan_books(path=BOOKS):
    out = dict(rows=0, snapshot_bytes=0, bad_json=0, invalid_prices=0,
               empty_rows=0,
               crossed_book=0, duplicate_condition_ts=0, bad=[])
    if not os.path.exists(path):
        return out
    out['snapshot_bytes'] = os.path.getsize(path)
    seen = set()
    def bad_line(lineno, exc):
        out['bad_json'] += 1
        _bad(out['bad'], f'{path}:{lineno}', f'{type(exc).__name__}: {exc}')

    try:
        rows_iter = _iter_jsonl(path, on_bad=bad_line)
        for lineno, b in rows_iter:
            out['rows'] += 1
            if not isinstance(b, dict):
                out['invalid_prices'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'row is not an object')
                continue
            if b.get('empty') is True:
                out['empty_rows'] += 1
                out['invalid_prices'] += 1
                _bad(out['bad'], f'{path}:{lineno}',
                     'tombstone row in numeric main tape')
                continue
            try:
                cond = str(b.get('cond') or '')
                ts = int(b.get('ts'))
                prices = tuple(float(b[k]) for k in
                               ('yes_bid', 'yes_ask', 'no_bid', 'no_ask'))
            except (TypeError, ValueError, OverflowError, KeyError):
                out['invalid_prices'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'missing/non-numeric price')
                continue
            if (not cond or ts <= 0
                    or any(not math.isfinite(p) or not 0.0 <= p <= 1.0
                           for p in prices)):
                out['invalid_prices'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'out-of-range price')
                continue
            if prices[0] > prices[1] or prices[2] > prices[3]:
                out['crossed_book'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'crossed book')
            key = (cond, ts)
            if key in seen:
                out['duplicate_condition_ts'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'duplicate condition/ts')
            seen.add(key)
    except Exception as exc:
        out['bad_json'] += 1
        _bad(out['bad'], path, f'{type(exc).__name__}: {exc}')
    return out


def scan_empty_books(path=EMPTY_BOOKS):
    """Validate the tombstone sidecar without merging it into the main tape."""
    out = dict(rows=0, snapshot_bytes=0, bad_json=0, bad_fields=0,
               duplicate_condition_ts=0, bad=[])
    if not os.path.exists(path):
        return out
    out['snapshot_bytes'] = os.path.getsize(path)
    seen = set()

    def bad_line(lineno, exc):
        out['bad_json'] += 1
        _bad(out['bad'], f'{path}:{lineno}', f'{type(exc).__name__}: {exc}')

    try:
        for lineno, row in _iter_jsonl(path, on_bad=bad_line):
            out['rows'] += 1
            if not isinstance(row, dict):
                out['bad_json'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'row is not an object')
                continue
            try:
                cond = str(row.get('cond') or '')
                slug = str(row.get('slug') or '')
                ts = int(row.get('ts'))
                tick = float(row.get('tick'))
                tokens = row.get('empty_tokens')
            except (TypeError, ValueError, OverflowError):
                out['bad_fields'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'invalid field type')
                continue
            if (row.get('empty') is not True or not cond or not slug
                    or ts <= 0 or not math.isfinite(tick) or tick <= 0
                    or not isinstance(tokens, list) or not tokens
                    or any(not isinstance(token, str) or not token
                           for token in tokens)):
                out['bad_fields'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'invalid tombstone fields')
                continue
            key = (cond, ts)
            if key in seen:
                out['duplicate_condition_ts'] += 1
                _bad(out['bad'], f'{path}:{lineno}', 'duplicate condition/ts')
            seen.add(key)
    except Exception as exc:
        out['bad_json'] += 1
        _bad(out['bad'], path, f'{type(exc).__name__}: {exc}')
    return out


def scan_pyes(path=PYES):
    out = dict(rows=0, unique_keys=0, duplicate_keys=0, bad_json=0,
               bad_fields=0, nonfinite=0, p_invalid=0, missing_cond=0,
               snapshot_bytes=0, bad=[])
    if not os.path.exists(path):
        return out
    out['snapshot_bytes'] = os.path.getsize(path)
    latest = {}
    def bad_line(lineno, exc):
        out['bad_json'] += 1
        _bad(out['bad'], f'{path}:{lineno}', f'{type(exc).__name__}: {exc}')

    try:
        rows_iter = _iter_jsonl(path, on_bad=bad_line)
        for lineno, row in rows_iter:
            out['rows'] += 1
            if not isinstance(row, dict):
                out['bad_fields'] += 1
                continue
            cond, ts, p = row.get('cond'), row.get('ts'), row.get('p')
            if cond is None or ts is None or p is None:
                out['missing_cond' if cond is None else 'bad_fields'] += 1
                continue
            try:
                ts = int(ts)
                p = float(p)
            except (TypeError, ValueError, OverflowError):
                out['bad_fields'] += 1
                continue
            if not math.isfinite(p):
                out['nonfinite'] += 1
            elif not 0.0 <= p <= 1.0:
                out['p_invalid'] += 1
            key = (str(cond), ts)
            if key in latest:
                out['duplicate_keys'] += 1
            latest[key] = row
    except Exception as exc:
        out['bad_json'] += 1
        _bad(out['bad'], path, f'{type(exc).__name__}: {exc}')
    out['unique_keys'] = len(latest)
    return out


def scan_settled(path=SETTLED):
    out = dict(path=path, bytes=0, rows=0, definite=0, not_definite=0,
               duplicate_keys=0, duplicate_error=None)
    if not os.path.exists(path):
        return out
    out['bytes'] = os.path.getsize(path)
    try:
        value = _load_json(path)
    except Exception as exc:
        out['duplicate_error'] = f'{type(exc).__name__}: {exc}'
        return out
    if not isinstance(value, dict):
        out['duplicate_error'] = f'root is {type(value).__name__}, not dict'
        return out
    out['rows'] = len(value)
    for win in value.values():
        if (isinstance(win, dict)
                and isinstance(win.get('yes'), bool)
                and isinstance(win.get('no'), bool)
                and win['yes'] != win['no']):
            out['definite'] += 1
        else:
            out['not_definite'] += 1
    return out


def _state_scope(path, decision_dir):
    path = os.path.normpath(path)
    if decision_dir and path == os.path.normpath(decision_dir):
        return 'decision'
    if path.startswith('data/research/_quarantine_') or '/_quarantine_' in path:
        return 'quarantine'
    if path.startswith('data/archive_'):
        return 'archive'
    return 'research'


def scan_state_ledgers(decision_dir=DEFAULT_DECISION_STATE, root='data'):
    all_dirs = sorted({
        os.path.dirname(p)
        for p in glob.glob(os.path.join(root, '**/state.json'), recursive=True)
    })
    dirs = [d for d in all_dirs
            if os.path.exists(os.path.join(d, 'events.jsonl'))]
    missing = [d for d in all_dirs
               if not os.path.exists(os.path.join(d, 'events.jsonl'))]
    out = dict(state_json_dirs=len(all_dirs), state_dirs=len(dirs),
               state_dirs_without_events=len(missing),
               missing_event_dirs=missing, real_mismatches=0,
               stale_mismatches=0,
               bad_event_files=0, duplicate_groups=0, rounding_groups=0,
               failed=[], decision_state_dir=decision_dir,
               by_scope={scope: dict(
                   state_json_dirs=0, state_dirs=0,
                   state_dirs_without_events=0, real_mismatches=0,
                   stale_mismatches=0, bad_event_files=0,
                   duplicate_groups=0, rounding_groups=0,
                   failed=0) for scope in STATE_SCOPES},
               non_clean_dirs=[])
    for d in missing:
        scope = _state_scope(d, decision_dir)
        out['by_scope'][scope]['state_json_dirs'] += 1
        out['by_scope'][scope]['state_dirs_without_events'] += 1
        out['non_clean_dirs'].append(dict(
            dir=d, scope=scope, missing_events=True,
            real=0, stale=0, bad_events=0, duplicate_groups=0,
            rounding_groups=0))
    for d in dirs:
        scope = _state_scope(d, decision_dir)
        out['by_scope'][scope]['state_json_dirs'] += 1
        out['by_scope'][scope]['state_dirs'] += 1
        try:
            result = ledger_audit.audit_dir(d, verbose=False)
        except Exception as exc:
            out['failed'].append({'dir': d, 'error': f'{type(exc).__name__}: {exc}'})
            out['by_scope'][scope]['failed'] += 1
            continue
        counts = dict(real=len(result['real']),
                      stale=len(result['stale']),
                      bad_events=int(bool(result['bad_events'])),
                      duplicate_groups=len(result['dups']),
                      rounding_groups=len(result['rounding']))
        for key, value in counts.items():
            out_key = {'real': 'real_mismatches',
                       'stale': 'stale_mismatches',
                       'bad_events': 'bad_event_files'}.get(
                           key, key)
            out[out_key] += value
            out['by_scope'][scope][out_key] += value
        if (counts['real'] or counts['stale'] or counts['bad_events']
                or counts['duplicate_groups']):
            out['non_clean_dirs'].append(dict(
                dir=d, scope=scope, missing_events=False,
                real=counts['real'], stale=counts['stale'],
                bad_events=counts['bad_events'],
                duplicate_groups=counts['duplicate_groups'],
                rounding_groups=counts['rounding_groups']))
    decision = out['by_scope']['decision']
    out['decision_present'] = bool(decision['state_dirs'] == 1)
    out['decision_clean'] = bool(
        out['decision_present']
        and decision['real_mismatches'] == 0
        and decision['stale_mismatches'] == 0
        and decision['bad_event_files'] == 0
        and decision['duplicate_groups'] == 0
        and decision['failed'] == 0
        and decision['state_dirs_without_events'] == 0)
    out['notes'] = {
        'decision': ('Canonical paper ledger used for the live-parity and '
                     'forward decision. Float-only rounding is not an error.'),
        'research': ('Other live research arms. Historical duplicate fill '
                     'groups predate the events WAL fix and are retained '
                     'read-only; they are not decision evidence.'),
        'archive': 'Archived ledgers, retained for historical audit only.',
        'quarantine': ('Invalid or superseded state directories; never use '
                       'for replay or decisions.'),
    }
    return out


def scan_paper_parity(path=DEFAULT_PARITY):
    if not path or not os.path.exists(path):
        return None
    try:
        value = _load_json(path)
    except Exception as exc:
        raise ValueError(f'{path}: unreadable paper parity: '
                         f'{type(exc).__name__}: {exc}') from exc
    if not isinstance(value, dict):
        raise ValueError(f'{path}: paper parity is not an object')
    return value


def build_snapshot(skip_state=False, paper_parity=DEFAULT_PARITY):
    now = time.time()
    universe_hist, hist_map = scan_universe_hist()
    amap = dict(hist_map)
    for token, cond in load_extra_asset_map().items():
        amap.setdefault(token, cond)
    parity = scan_paper_parity(paper_parity)
    decision_dir = ((parity or {}).get('paper_state_dir')
                    or DEFAULT_DECISION_STATE)
    snapshot = {
        'scope': 'active live tree point-in-time integrity (read-only)',
        'scanned_utc': _iso(now),
        'scanned_cst': _cst(now),
        'raw_cache': scan_raw_cache(),
        'weather_cache': scan_weather_cache(),
        'asset_map_size': len(amap),
        'tape': {
            'gt': scan_trade_tape(GT, amap, 'gt'),
            'trades': scan_trade_tape(TRADES, amap, 'trades'),
            'books': scan_books(),
            'books_empty': scan_empty_books(),
            'nonweather_books': scan_books(EXTRA_BOOKS),
            'nonweather_books_empty': scan_empty_books(EXTRA_EMPTY_BOOKS),
            'universe_hist': universe_hist,
            'pyes_ledger': scan_pyes(),
        },
        'settled_cache': scan_settled(),
        'paper_live_parity': parity,
        'paper_parity_source': paper_parity,
    }
    if not skip_state:
        snapshot['state_ledger'] = scan_state_ledgers(decision_dir)
    return snapshot


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', default='data/DATA_QUALITY.json')
    ap.add_argument('--skip-state', action='store_true')
    ap.add_argument('--paper-parity', default=DEFAULT_PARITY)
    ap.add_argument('--fresh', action='store_true',
                    help='replace the output instead of preserving unscanned sections')
    args = ap.parse_args(argv)
    snapshot = build_snapshot(skip_state=args.skip_state,
                              paper_parity=args.paper_parity)
    if not args.fresh and os.path.exists(args.out):
        try:
            existing = _load_json(args.out)
        except Exception:
            existing = None
        if isinstance(existing, dict):
            existing.update(snapshot)
            snapshot = existing
    tmp = f'{args.out}.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(snapshot, fh, indent=1, sort_keys=True)
        fh.write('\n')
    os.replace(tmp, args.out)
    print(f'audit_active_data: wrote {args.out}')
    print(json.dumps({
        'raw_bad': snapshot['raw_cache']['bad_count'],
        'raw_api_errors': snapshot['raw_cache']['api_error_payloads'],
        'gt_rows': snapshot['tape']['gt']['rows'],
        'trades_rows': snapshot['tape']['trades']['rows'],
        'book_rows': snapshot['tape']['books']['rows'],
        'universe_snapshots': snapshot['tape']['universe_hist']['snapshots'],
        'pyes_rows': snapshot['tape']['pyes_ledger']['rows'],
        'state_real': snapshot.get('state_ledger', {}).get('real_mismatches'),
    }, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
