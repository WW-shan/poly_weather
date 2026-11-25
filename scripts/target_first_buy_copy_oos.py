#!/usr/bin/env python3
"""OOS copy test for the target's first BUY per condition.

The policy is frozen from Stage D: observe a target BUY, wait 30 seconds, take
the same side at the visible ask plus one tick, cap by displayed depth, and
apply the target's conditional MERGE/CONVERSION inventory rules.  This module
adds a second attribution run with those inventory rules disabled.

This is a copy-execution research test, not a live strategy.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import json
import math
from pathlib import Path
from typing import Any, Iterable

import target_behavior_sample as tbs
import target_fill_copy_backtest as tfc

TARGET_WALLET = tbs.TARGET_WALLET
EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _paths(patterns: Iterable[str | Path]) -> list[Path]:
    out = []
    seen = set()
    for pattern in patterns:
        text = str(pattern)
        matches = sorted(glob.glob(text))
        if not matches and Path(text).is_file():
            matches = [text]
        for match in matches:
            path = Path(match)
            key = str(path.resolve())
            if path.is_file() and key not in seen:
                seen.add(key)
                out.append(path)
    return out


def load_role_map(path: str | Path | None) -> dict[str, str]:
    """Load a corrected role-audit ``per_transaction_roles`` mapping."""
    if not path:
        return {}
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    mapping = doc.get('per_transaction_roles') if isinstance(doc, dict) else None
    if not isinstance(mapping, dict):
        raise ValueError('role audit has no per_transaction_roles mapping')
    out = {}
    for tx, role in mapping.items():
        tx = str(tx or '').lower()
        role = str(role or '').lower()
        if tx and role:
            out[tx] = role
    return out


def filter_requests_by_role(
    requests: Iterable[dict[str, Any]],
    role_map: dict[str, str],
    role_filter: str = 'all',
) -> list[dict[str, Any]]:
    """Filter signals by the role of the target's transaction.

    This is an attribution view over the frozen copy protocol, not a new
    execution gate.  ``missing`` selects transactions absent from the role
    audit; ``all`` leaves the request set unchanged.
    """
    rows = list(requests)
    role_filter = str(role_filter or 'all').lower()
    if role_filter == 'all':
        return rows
    if role_filter not in {'maker', 'taker', 'both', 'missing'}:
        raise ValueError(f'unknown role filter: {role_filter!r}')
    out = []
    for row in rows:
        tx = str(row.get('tx') or '').lower()
        actual = role_map.get(tx, 'missing')
        if actual == role_filter:
            out.append(row)
    return out


def _event_rows(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    events: dict[str, dict[str, dict[str, Any]]] = collections.defaultdict(dict)
    for row in rows:
        if not isinstance(row, dict):
            continue
        event = str(row.get('event') or row.get('eventSlug') or '')
        cond = str(row.get('conditionId') or '').lower()
        bucket = str(row.get('bucket') or '')
        if not event or not cond:
            continue
        previous = events[event].get(bucket)
        if previous and previous.get('conditionId') != cond:
            raise ValueError(
                f'event/bucket maps to multiple conditions: {event!r} {bucket!r}')
        events[event].setdefault(bucket, {})
        events[event][bucket].update({
            'conditionId': cond,
            'bucket': bucket,
            'yes': str(row.get('yes') or ''),
            'no': str(row.get('no') or ''),
        })
    return events


def build_markets(rows: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Build deterministic ladder metadata from universe rows."""
    events = _event_rows(rows)
    out = {}
    for event, buckets in sorted(events.items()):
        ordered = sorted(
            buckets.items(), key=lambda item: tbs.bucket_sort_key(item[0]))
        seen_conditions = set()
        for _bucket, item in ordered:
            cond = str(item.get('conditionId') or '').lower()
            if cond in seen_conditions:
                raise ValueError(
                    f'event reuses one condition across buckets: {event!r} {cond}')
            seen_conditions.add(cond)
        out[event] = [
            {
                'idx': index,
                'conditionId': item['conditionId'],
                'bucket': item['bucket'],
                'yes': item['yes'],
                'no': item['no'],
            }
            for index, (_bucket, item) in enumerate(ordered)
        ]
    return out


def load_markets(universe_paths: Iterable[str | Path],
                 universe_hist: str | Path | None,
                 *, wanted_events: set[str] | None = None,
                 start_date: str | None = None,
                 end_date: str | None = None) -> dict[str, list[dict[str, Any]]]:
    """Collect deduplicated ladder metadata for the events needed by the sample."""
    collected: dict[tuple[str, str], dict[str, Any]] = {}

    def accept(row: dict[str, Any]) -> bool:
        event = str(row.get('event') or row.get('eventSlug') or '')
        slug = str(row.get('slug') or '')
        if not event or not slug:
            return False
        if wanted_events is not None:
            return event in wanted_events
        haystack = (slug + ' ' + event).lower()
        if not any(term in haystack for term in (
                'highest-temperature', 'highest temperature',
                'lowest-temperature', 'lowest temperature')):
            return False
        day = tbs.event_date(event)
        if day is None:
            return False
        return ((start_date is None or day >= start_date) and
                (end_date is None or day <= end_date))

    def add(row: dict[str, Any]) -> None:
        event = str(row.get('event') or row.get('eventSlug') or '')
        bucket = str(row.get('bucket') or '')
        cond = str(row.get('conditionId') or '').lower()
        key = (event, bucket)
        previous = collected.get(key)
        if previous is not None and previous.get('conditionId') != cond:
            raise ValueError(
                f'event/bucket maps to multiple conditions: {event!r} {bucket!r}')
        collected[key] = {
            'event': event,
            'bucket': bucket,
            'conditionId': cond,
            'yes': str(row.get('yes') or ''),
            'no': str(row.get('no') or ''),
        }

    for path in _paths(universe_paths):
        try:
            doc = json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            continue
        rows = doc.get('rows') if isinstance(doc, dict) else doc
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and accept(row):
                    add(row)
    if universe_hist and Path(universe_hist).is_file():
        with Path(universe_hist).open(encoding='utf-8') as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    doc = json.loads(line)
                except json.JSONDecodeError:
                    continue
                rows = doc.get('rows') if isinstance(doc, dict) else None
                if isinstance(rows, list):
                    for row in rows:
                        if isinstance(row, dict) and accept(row):
                            add(row)
    return build_markets(collected.values())

def collect_target_buys(
        activity_paths: Iterable[str | Path], *,
        start_date: str, end_date: str,
        wallet: str = TARGET_WALLET) -> list[dict[str, Any]]:
    """Return every unique target BUY in the event-date window."""
    wallet = str(wallet).lower()
    buys = []
    seen: set[tuple[Any, ...]] = set()
    for path in _paths(activity_paths):
        with path.open(encoding='utf-8') as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                if str(row.get('proxyWallet') or '').lower() != wallet:
                    continue
                if str(row.get('type') or '').upper() != 'TRADE':
                    continue
                if str(row.get('side') or '').upper() != 'BUY':
                    continue
                event = str(row.get('eventSlug') or row.get('event') or '')
                day = tbs.event_date(event)
                if day is None or not (start_date <= day <= end_date):
                    continue
                cond = str(row.get('conditionId') or '').lower()
                ts = _finite(row.get('timestamp'))
                price = _finite(row.get('price'))
                size = _finite(row.get('size'))
                side = str(row.get('outcome') or '').lower()
                if not cond or ts is None or price is None or size is None:
                    continue
                if side not in {'yes', 'no'} or price <= 0 or price >= 1 or size <= 0:
                    continue
                tx = str(row.get('transactionHash') or '')
                key = (tx, cond, int(ts), side, price, size)
                if key in seen:
                    continue
                seen.add(key)
                buys.append({
                    'event': event,
                    'cond': cond,
                    'asset': str(row.get('asset') or ''),
                    'side': side,
                    'signal_price': price,
                    'signal_ts': int(ts),
                    'target_size': size,
                    'tx': tx,
                })
    return sorted(
        buys,
        key=lambda row: (
            row['signal_ts'], row['event'], row['cond'], row['tx'],
            row['side'], row['signal_price'], row['target_size']))


def collect_target_first_buys(
        activity_paths: Iterable[str | Path], *,
        start_date: str, end_date: str,
        wallet: str = TARGET_WALLET) -> list[dict[str, Any]]:
    """Return the earliest observed target BUY per event/condition."""
    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for candidate in collect_target_buys(
            activity_paths, start_date=start_date, end_date=end_date,
            wallet=wallet):
        pair = (candidate['event'], candidate['cond'])
        old = by_key.get(pair)
        if old is None or (
                candidate['signal_ts'], candidate['tx']) < (
                old['signal_ts'], old['tx']):
            by_key[pair] = candidate
    return sorted(
        by_key.values(),
        key=lambda row: (row['signal_ts'], row['event'], row['cond']))

def attach_markets(requests: Iterable[dict[str, Any]],
                   markets_by_event: dict[str, list[dict[str, Any]]],
                   *, delay_seconds: float) -> list[dict[str, Any]]:
    out = []
    for raw in requests:
        event = str(raw.get('event') or '')
        markets = markets_by_event.get(event)
        if not markets:
            continue
        row = dict(raw)
        row['markets'] = markets
        row['exec_ts'] = float(row['signal_ts']) + float(delay_seconds)
        out.append(row)
    return out


def collect_first_buy_requests(activity_paths: Iterable[str | Path],
                               markets_by_event: dict[str, list[dict[str, Any]]],
                               *, start_date: str, end_date: str,
                               delay_seconds: float) -> list[dict[str, Any]]:
    return attach_markets(
        collect_target_first_buys(
            activity_paths, start_date=start_date, end_date=end_date),
        markets_by_event, delay_seconds=delay_seconds)


def evaluate(requests: list[dict[str, Any]], *,
             outcomes: dict[str, bool], extra_ticks: float,
             fee_per_share: float, max_slippage: float | None,
             select_only: bool) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    markets_by_event: dict[str, list[dict[str, Any]]] = {}
    for request in requests:
        grouped[request['event']].append(request)
        markets_by_event[request['event']] = request['markets']
    results = []
    for event in sorted(grouped):
        results.append(tfc.simulate_event(
            event, grouped[event],
            [] if select_only else markets_by_event[event],
            outcomes,
            copy_fraction=1.0,
            extra_ticks=float(extra_ticks),
            fee_per_share=float(fee_per_share),
            max_slippage=max_slippage,
            require_precomputed_fill=False,
            merge_threshold=float('inf') if select_only else 1.0,
            max_inventory_loops=0 if select_only else 20,
        ))
    summary = tfc.aggregate(results)
    matched = sum(1 for row in requests if row.get('book') is not None)
    fills = int(summary.get('fills') or 0)
    summary['requests'] = len(requests)
    summary['matched_requests'] = matched
    summary['request_coverage'] = matched / len(requests) if requests else None
    summary['filled_request_coverage'] = fills / len(requests) if requests else None
    summary['select_only'] = bool(select_only)
    summary['verdict'] = (
        'DATA_BLOCKED'
        if (summary.get('coverage') is None or summary['coverage'] < 0.95
            or summary.get('request_coverage') is None
            or summary['request_coverage'] < 0.50
            or fills < 100 or summary.get('events', 0) < 50)
        else 'REJECTED'
        if summary.get('net_worst', 0.0) <= 0
        else 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'
        if (summary.get('bootstrap_95_net') is None
            or summary['bootstrap_95_net'][0] <= 0)
        else 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO')
    return {'summary': summary, 'events': results}


def _signal_window(start_date: str, end_date: str) -> tuple[float, float]:
    start = dt.datetime.combine(
        dt.date.fromisoformat(start_date), dt.time.min, tzinfo=dt.timezone.utc)
    end = dt.datetime.combine(
        dt.date.fromisoformat(end_date) + dt.timedelta(days=1),
        dt.time.min, tzinfo=dt.timezone.utc)
    return start.timestamp(), end.timestamp()


def run(*, activity_paths: Iterable[str | Path], books_path: str | Path,
        empty_books_path: str | Path, settled_path: str | Path,
        universe_paths: Iterable[str | Path],
        universe_hist: str | Path | None,
        start_date: str, end_date: str, output_dir: str | Path,
        delay_seconds: float = 30.0, extra_ticks: float = 1.0,
        fee_per_share: float = 0.0, max_book_age: float = 300.0,
        book_selection: str = 'latest_before',
        max_book_wait: float | None = None,
        max_slippage: float | None = 0.01,
        request_mode: str = 'first_buy',
        history_start_date: str | None = None,
        require_signal_in_window: bool = False,
        role_audit_path: str | Path | None = None,
        role_filter: str = 'all',
        status: str = 'FROZEN_OOS_EVALUATION') -> dict[str, Any]:
    if request_mode not in {'first_buy', 'all_buys'}:
        raise ValueError(f'unknown request_mode: {request_mode!r}')
    history_start = str(history_start_date or start_date)
    history_audit = None
    if request_mode == 'all_buys':
        source = collect_target_buys(
            activity_paths, start_date=start_date, end_date=end_date)
        if require_signal_in_window:
            signal_start, signal_end = _signal_window(start_date, end_date)
            source = [
                row for row in source
                if signal_start <= float(row['signal_ts']) < signal_end
            ]
    else:
        all_buys = collect_target_buys(
            activity_paths, start_date=start_date, end_date=end_date)
        by_key: dict[tuple[str, str], list[dict[str, Any]]] = collections.defaultdict(list)
        for row in all_buys:
            by_key[(row['event'], row['cond'])].append(row)
        signal_start, signal_end = _signal_window(start_date, end_date)
        all_first = []
        history_first = []
        window_first = []
        prior_count = 0
        for rows in by_key.values():
            rows.sort(key=lambda row: (
                int(row['signal_ts']), str(row.get('tx') or '')))
            first = rows[0]
            all_first.append(first)
            in_window = [
                row for row in rows
                if signal_start <= float(row['signal_ts']) < signal_end
            ]
            if not in_window:
                continue
            window_first.append(in_window[0])
            history_first.append(first)
            if int(first['signal_ts']) < int(in_window[0]['signal_ts']):
                prior_count += 1
        all_first.sort(key=lambda row: (
            int(row['signal_ts']), row['event'], row['cond']))
        history_first.sort(key=lambda row: (
            int(row['signal_ts']), row['event'], row['cond']))
        window_first.sort(key=lambda row: (
            int(row['signal_ts']), row['event'], row['cond']))
        true_in_window = [
            row for row in history_first
            if signal_start <= float(row['signal_ts']) < signal_end
        ]
        source = true_in_window if require_signal_in_window else all_first
        history_audit = {
            'history_start_date': history_start,
            'history_end_date': end_date,
            'window_first_buys': len(window_first),
            'history_first_buys': len(history_first),
            'window_first_buys_with_prior_history': prior_count,
            'true_first_signals_in_window': len(true_in_window),
            'true_first_signals_outside_window': len(history_first) - len(true_in_window),
            'require_signal_in_window': bool(require_signal_in_window),
        }
    role_map = load_role_map(role_audit_path)
    role_counts_before = collections.Counter(
        role_map.get(str(row.get('tx') or '').lower(), 'missing')
        for row in source)
    source = filter_requests_by_role(source, role_map, role_filter)
    role_counts_after = collections.Counter(
        role_map.get(str(row.get('tx') or '').lower(), 'missing')
        for row in source)
    wanted = {row['event'] for row in source}
    requests = source
    markets_by_event = load_markets(
        universe_paths, universe_hist, wanted_events=wanted)
    requests = attach_markets(
        requests, markets_by_event, delay_seconds=delay_seconds)
    requests = tfc.load_book_at_requests(
        requests, books_path, empty_books_path, max_age=max_book_age,
        selection=book_selection, max_wait=max_book_wait)
    outcomes = tfc.load_outcomes(settled_path)
    with_inventory = evaluate(
        requests, outcomes=outcomes, extra_ticks=extra_ticks,
        fee_per_share=fee_per_share, max_slippage=max_slippage,
        select_only=False)
    select_only = evaluate(
        requests, outcomes=outcomes, extra_ticks=extra_ticks,
        fee_per_share=fee_per_share, max_slippage=max_slippage,
        select_only=True)
    result = {
        'kind': ('target_all_buy_copy_oos_v1' if request_mode == 'all_buys'
                 else 'target_first_buy_copy_oos_v1'),
        'status': str(status),
        'production': 'NO-GO',
        'sample': {
            'start_date': start_date,
            'end_date': end_date,
            'history_start_date': history_start,
            'activity_paths': [str(p) for p in _paths(activity_paths)],
            'books_path': str(books_path),
            'empty_books_path': str(empty_books_path),
            'settled_path': str(settled_path),
            'universe_paths': [str(p) for p in universe_paths],
            'universe_hist': str(universe_hist) if universe_hist else None,
            'role_audit_path': str(role_audit_path) if role_audit_path else None,
            'role_filter': role_filter,
        },
        'protocol': {
            'delay_seconds': float(delay_seconds),
            'extra_ticks': float(extra_ticks),
            'fee_per_share': float(fee_per_share),
            'max_slippage': None if max_slippage is None else float(max_slippage),
            'book_selection': book_selection,
            'market_scope': 'all target events with ladder metadata',
            'request_mode': request_mode,
            'history_start_date': history_start,
            'require_signal_in_window': bool(require_signal_in_window),
            'source_buy_signals': len(source),
            'source_buy_signals_before_role_filter': sum(role_counts_before.values()),
            'role_counts_before_filter': dict(role_counts_before),
            'role_counts_after_filter': dict(role_counts_after),
            'first_buy_conditions': (len(source) if request_mode == 'first_buy'
                                     else None),
            'events_with_ladder_metadata': len(markets_by_event),
            'unmapped_buy_signals': len(source) - len(requests),
            'max_book_age_seconds': float(max_book_age),
            'max_book_wait_seconds': (None if max_book_wait is None
                                      else float(max_book_wait)),
            'first_buy_per_condition': request_mode == 'first_buy',
            'with_inventory_rules': True,
            'select_only_control': True,
        },
        'history_audit': history_audit,
        'with_inventory': with_inventory,
        'select_only': select_only,
        'limitations': [
            'Target BUY fills are an exogenous signal, not a causal side model.',
            'Taker execution uses visible ask depth plus one tick and does not model hidden liquidity.',
            'No order submissions, cancels, queue position, or account-confirmed fills are observable.',
            ('Book selection is first_after: fills occur only when a new causal book arrives; '
             'max wait is enforced.' if book_selection == 'first_after' else
             'Book selection is latest_before: retained quotes may be stale up to max_book_age.'),
            'The sample is evaluated once after the Stage D rule was frozen; no threshold tuning is performed.',
            'Select-only disables MERGE and CONVERSION to expose whether PnL is merge-dependent.',
            ('First-buy history is only as complete as the supplied activity captures; '
             'gaps can still leave the earliest observed buy right-truncated.' if
             history_audit is not None else
             'All-buy mode does not require first-buy history completeness.'),
        ],
    }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    lines = [
        '# Target Buy Copy — Frozen OOS',
        '',
        f"- sample: {start_date}..{end_date}",
        f"- history start: {history_start}",
        f"- require signal in sample window: {bool(require_signal_in_window)}",
        f"- delay: {delay_seconds:.0f}s",
        f"- max slippage: {max_slippage}",
        f"- fee/share: {fee_per_share}",
        f"- book selection: {book_selection}",
        (f"- max book wait: {max_book_wait}s" if book_selection == 'first_after'
         else f"- max book age: {max_book_age}s"),
    ]
    if history_audit is not None:
        lines += [
            '',
            '## First-buy history audit',
            '',
            f"- window-first buys: {history_audit['window_first_buys']}",
            f"- history-first buys: {history_audit['history_first_buys']}",
            f"- window-first buys with an earlier observed buy: "
            f"{history_audit['window_first_buys_with_prior_history']}",
            f"- true first buys with signal inside the sample window: "
            f"{history_audit['true_first_signals_in_window']}",
            f"- true first buys with signal outside the sample window: "
            f"{history_audit['true_first_signals_outside_window']}",
        ]
    lines += [
        '',
        '## Execution result',
        '',
        '| scenario | fills | events | shares | net | unit edge | coverage | request coverage | bootstrap 95% net | verdict |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---|---|',
    ]
    for name, block in (('with inventory rules', with_inventory),
                        ('select-only control', select_only)):
        s = block['summary']
        lines.append(
            f"| {name} | {s.get('fills')} | {s.get('events')} | "
            f"{float(s.get('buy_shares') or 0):.2f} | "
            f"{float(s.get('net_worst') or 0):+.2f} | "
            f"{float(s.get('unit_edge') or 0) * 100:+.2f}c | "
            f"{float(s.get('coverage') or 0):.1%} | "
            f"{float(s.get('request_coverage') or 0):.1%} | "
            f"{s.get('bootstrap_95_net')} | {s.get('verdict')} |")
    (out / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity', action='append', required=True)
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--empty-books', default='data/tape/books_empty.jsonl')
    ap.add_argument('--settled', default='data/settled_cache.json')
    ap.add_argument('--universe', action='append', default=None)
    ap.add_argument('--universe-hist', default='data/tape/universe_hist.jsonl')
    ap.add_argument('--start-date', required=True)
    ap.add_argument('--end-date', required=True)
    ap.add_argument('--output-dir', required=True)
    ap.add_argument('--delay-seconds', type=float, default=30.0)
    ap.add_argument('--extra-ticks', type=float, default=1.0)
    ap.add_argument('--fee-per-share', type=float, default=0.0)
    ap.add_argument('--max-book-age', type=float, default=300.0)
    ap.add_argument('--book-selection', choices=('latest_before', 'first_after'),
                    default='latest_before')
    ap.add_argument('--max-book-wait', type=float, default=300.0)
    ap.add_argument('--max-slippage', type=float, default=0.01)
    ap.add_argument('--request-mode', choices=('first_buy', 'all_buys'),
                    default='first_buy')
    ap.add_argument('--history-start-date', default=None)
    ap.add_argument('--require-signal-in-window', action='store_true')
    ap.add_argument('--role-audit', default=None)
    ap.add_argument('--role-filter', choices=('all', 'maker', 'taker', 'both', 'missing'),
                    default='all')
    ap.add_argument('--status', default='FROZEN_OOS_EVALUATION')
    args = ap.parse_args()
    result = run(
        activity_paths=args.activity,
        books_path=args.books,
        empty_books_path=args.empty_books,
        settled_path=args.settled,
        universe_paths=args.universe or [
            'data/tape/universe.json', 'data/tape/universe_old.json'],
        universe_hist=args.universe_hist,
        start_date=args.start_date,
        end_date=args.end_date,
        output_dir=args.output_dir,
        delay_seconds=args.delay_seconds,
        extra_ticks=args.extra_ticks,
        fee_per_share=args.fee_per_share,
        max_book_age=args.max_book_age,
        book_selection=args.book_selection,
        max_book_wait=args.max_book_wait,
        max_slippage=args.max_slippage,
        request_mode=args.request_mode,
        history_start_date=args.history_start_date,
        require_signal_in_window=args.require_signal_in_window,
        role_audit_path=args.role_audit,
        role_filter=args.role_filter,
        status=args.status,
    )
    for key in ('with_inventory', 'select_only'):
        s = result[key]['summary']
        print(key, json.dumps({
            k: s.get(k) for k in (
                'fills', 'events', 'buy_shares', 'net_worst', 'unit_edge',
                'coverage', 'request_coverage', 'bootstrap_95_net', 'verdict')
        }, ensure_ascii=False))


if __name__ == '__main__':
    main()
