#!/usr/bin/env python3
"""Event-first target BUY replication research backtest.

The hypothesis is deliberately narrower than copy-on-every-fill: the first
public BUY by the target in a weather event is treated as the information
signal, while its many subsequent orders are inventory management.  The test
uses one fixed 5-share taker request and the existing select-only execution
engine.  It is research-only and keeps production at NO-GO.
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_fill_copy_backtest as tfc
import target_first_buy_copy_oos as fb
import target_taker_order_copy_oos as tco

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _utc_date(ts: float) -> str:
    return dt.datetime.fromtimestamp(float(ts), dt.timezone.utc).date().isoformat()


def collect_event_first_buys(
    activity_paths: Iterable[str | Path],
    *,
    history_start_ts: float,
    start_ts: float,
    end_ts: float,
    stats: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Select the earliest target BUY per event across frozen history.

    Filtering is by the exact signal timestamp, not by the event's resolution
    date.  A target entry before ``start_ts`` prevents a later add-on from
    being misclassified as a new event signal.  Duplicate public activity rows
    are removed by their complete trade tuple.
    """
    history_start_ts = float(history_start_ts)
    start_ts = float(start_ts)
    end_ts = float(end_ts)
    counts = collections.Counter()
    seen: set[tuple[Any, ...]] = set()
    first_by_event: dict[str, dict[str, Any]] = {}
    target = TARGET_WALLET.lower()
    for raw_path in activity_paths:
        path = Path(raw_path)
        if not path.is_file():
            continue
        with path.open(encoding='utf-8') as handle:
            for line in handle:
                if not line.strip():
                    continue
                counts['raw_rows'] += 1
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    counts['invalid_json'] += 1
                    continue
                if not isinstance(row, dict):
                    counts['non_object'] += 1
                    continue
                if str(row.get('proxyWallet') or '').lower() != target:
                    continue
                if str(row.get('type') or '').upper() != 'TRADE':
                    continue
                if str(row.get('side') or '').upper() != 'BUY':
                    continue
                event = str(row.get('eventSlug') or row.get('event') or '')
                cond = str(row.get('conditionId') or '').lower()
                side = str(row.get('outcome') or '').lower()
                ts = _finite(row.get('timestamp'))
                price = _finite(row.get('price'))
                size = _finite(row.get('size'))
                tx = str(row.get('transactionHash') or '')
                if (not event or not cond or side not in {'yes', 'no'}
                        or ts is None or price is None or size is None
                        or not (0.0 < price < 1.0) or size <= 0.0
                        or not tx):
                    counts['invalid_buy'] += 1
                    continue
                if ts < history_start_ts - EPS or ts > end_ts + EPS:
                    counts['outside_history'] += 1
                    continue
                key = (tx, cond, ts, side, price, size)
                if key in seen:
                    counts['duplicate'] += 1
                    continue
                seen.add(key)
                candidate = {
                    'event': event,
                    'cond': cond,
                    'asset': str(row.get('asset') or ''),
                    'side': side,
                    'signal_price': float(price),
                    'signal_ts': float(ts),
                    'target_size': float(size),
                    'tx': tx,
                    'signal_date': _utc_date(ts),
                }
                previous = first_by_event.get(event)
                if previous is None or (
                        candidate['signal_ts'], candidate['tx'],
                        candidate['cond'], candidate['side'],
                        candidate['signal_price'], candidate['target_size']) < (
                        previous['signal_ts'], previous['tx'],
                        previous['cond'], previous['side'],
                        previous['signal_price'], previous['target_size']):
                    first_by_event[event] = candidate
    selected = [
        row for row in first_by_event.values()
        if start_ts - EPS <= float(row['signal_ts']) <= end_ts + EPS
    ]
    selected.sort(key=lambda row: (
        float(row['signal_ts']), row['event'], row['cond'], row['tx']))
    counts['events_seen'] = len(first_by_event)
    counts['selected'] = len(selected)
    counts['before_window'] = sum(
        float(row['signal_ts']) < start_ts - EPS
        for row in first_by_event.values())
    if stats is not None:
        stats.clear()
        stats.update(dict(counts))
    return selected


def build_requests(
    signals: Iterable[dict[str, Any]],
    markets_by_event: dict[str, list[dict[str, Any]]],
    *,
    delay_seconds: float = 30.0,
    fixed_size: float = 5.0,
) -> list[dict[str, Any]]:
    """Build one fixed-size same-side taker request per event signal."""
    delay_seconds = float(delay_seconds)
    fixed_size = float(fixed_size)
    if delay_seconds < 0.0 or not math.isfinite(delay_seconds):
        raise ValueError('delay_seconds must be finite and non-negative')
    if fixed_size <= 0.0 or not math.isfinite(fixed_size):
        raise ValueError('fixed_size must be finite and positive')
    out: list[dict[str, Any]] = []
    for raw in signals:
        row = dict(raw)
        event = str(row.get('event') or '')
        cond = str(row.get('cond') or '').lower()
        side = str(row.get('side') or '').lower()
        price = _finite(row.get('signal_price'))
        ts = _finite(row.get('signal_ts'))
        source_size = _finite(row.get('target_size'))
        markets = markets_by_event.get(event)
        if (not event or not cond or side not in {'yes', 'no'}
                or price is None or not (0.0 < price < 1.0)
                or ts is None or source_size is None or source_size <= 0.0
                or not markets):
            continue
        out.append({
            'event': event,
            'cond': cond,
            'side': side,
            'target_size': fixed_size,
            'source_target_size': source_size,
            'signal_price': price,
            'signal_ts': ts,
            'exec_ts': ts + delay_seconds,
            'tx': str(row.get('tx') or ''),
            'source_order_hash': str(row.get('tx') or ''),
            'signal_date': str(row.get('signal_date') or _utc_date(ts)),
            'role': str(row.get('role') or 'missing'),
            'markets': markets,
        })
    out.sort(key=lambda row: (row['exec_ts'], row['event'], row['cond']))
    return out


def verdict(summary: dict[str, Any]) -> str:
    """Apply only the already-frozen data and economic gates."""
    coverage = summary.get('coverage')
    request_coverage = summary.get('request_coverage')
    fills = int(summary.get('fills') or 0)
    if (coverage is None or float(coverage) < 0.95
            or request_coverage is None or float(request_coverage) < 0.50
            or fills < 100):
        return 'DATA_BLOCKED'
    net = _finite(summary.get('net_worst'))
    if net is None or net <= 0.0:
        return 'REJECTED'
    ci = summary.get('bootstrap_95_net')
    if (not isinstance(ci, (list, tuple)) or len(ci) != 2
            or _finite(ci[0]) is None or float(ci[0]) <= 0.0):
        return 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'
    return 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'


def _sha256(path: str | Path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_transaction_roles(paths: Iterable[str | Path]) -> dict[str, str]:
    """Map transaction hash to its corrected target order role."""
    out: dict[str, str] = {}
    conflicts: set[str] = set()
    for raw_path in paths:
        path = Path(raw_path)
        if not path.is_file():
            continue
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
                role = str(row.get('role') or '').lower()
                if role not in {'maker', 'taker'}:
                    continue
                txs = row.get('txs') if isinstance(row.get('txs'), list) else []
                for tx in txs:
                    key = str(tx or '').lower()
                    if not key:
                        continue
                    previous = out.get(key)
                    if previous is not None and previous != role:
                        conflicts.add(key)
                    else:
                        out[key] = role
    for key in conflicts:
        out[key] = 'ambiguous'
    return out


def attach_roles(signals: Iterable[dict[str, Any]],
                 role_map: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for raw in signals:
        row = dict(raw)
        row['role'] = role_map.get(str(row.get('tx') or '').lower(), 'missing')
        out.append(row)
    return out


def evaluate_attached(
    attached: Iterable[dict[str, Any]],
    *,
    outcomes: dict[str, bool],
    extra_ticks: float = 1.0,
    max_slippage: float | None = 0.01,
    fee_per_share: float = 0.0,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Evaluate requests that already carry a verified causal book."""
    rows = [dict(row) for row in attached]
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    markets_by_event: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        event = str(row.get('event') or '')
        by_event[event].append(row)
        markets = row.get('markets')
        if event and isinstance(markets, list) and markets:
            markets_by_event.setdefault(event, markets)
    events: list[dict[str, Any]] = []
    for event in sorted(by_event):
        events.append(tfc.simulate_event(
            event,
            by_event[event],
            markets_by_event.get(event, []),
            outcomes,
            copy_fraction=1.0,
            extra_ticks=float(extra_ticks),
            fee_per_share=float(fee_per_share),
            min_conversion_amount=0.01,
            max_slippage=max_slippage,
            require_precomputed_fill=False,
            merge_threshold=float('inf'),
            max_inventory_loops=0,
        ))
    summary = tfc.aggregate(events)
    matched = sum(1 for row in rows if row.get('book') is not None)
    summary['requests'] = len(rows)
    summary['matched_requests'] = matched
    summary['request_coverage'] = matched / len(rows) if rows else None
    summary['filled_requests'] = int(summary.get('fills') or 0)
    summary['fill_request_coverage'] = (
        summary['filled_requests'] / len(rows) if rows else None)
    summary['select_only'] = True
    summary['fee_per_share'] = float(fee_per_share)
    summary['verdict'] = verdict(summary)
    return summary, events


def evaluate(
    requests: Iterable[dict[str, Any]],
    *,
    outcomes: dict[str, bool],
    books_path: str | Path,
    empty_books_path: str | Path,
    extra_ticks: float = 1.0,
    max_slippage: float | None = 0.01,
    max_book_wait: float = 300.0,
    max_book_age: float = 300.0,
    fee_per_share: float = 0.0,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Attach causal books and evaluate the select-only event-first policy."""
    attached = tfc.load_book_at_requests(
        requests, books_path, empty_books_path,
        max_age=float(max_book_age), selection='first_after',
        max_wait=float(max_book_wait))
    return evaluate_attached(
        attached, outcomes=outcomes, extra_ticks=extra_ticks,
        max_slippage=max_slippage, fee_per_share=fee_per_share)


def run_scenario(
    *,
    activity_paths: Iterable[str | Path],
    order_paths: Iterable[str | Path],
    universe_paths: Iterable[str | Path],
    universe_hist: str | Path | None,
    books_path: str | Path,
    empty_books_path: str | Path,
    settled_path: str | Path,
    history_start_ts: float,
    start_ts: float,
    end_ts: float,
    output_dir: str | Path,
    fixed_size: float = 5.0,
    delay_seconds: float = 30.0,
    max_book_wait: float = 300.0,
    max_book_age: float = 300.0,
    extra_ticks: float = 1.0,
    max_slippage: float | None = 0.01,
    fee_rates: Iterable[float] = (0.0, 0.005, 0.01),
) -> dict[str, Any]:
    """Run one frozen event-first scenario and persist its raw requests."""
    from target_taker_settlement_refresh import load_verified_outcomes

    activity_paths = [str(path) for path in activity_paths]
    order_paths = [str(path) for path in order_paths]
    universe_paths = [str(path) for path in universe_paths]
    collect_stats: dict[str, int] = {}
    signals = collect_event_first_buys(
        activity_paths, history_start_ts=history_start_ts,
        start_ts=start_ts, end_ts=end_ts, stats=collect_stats)
    role_map = load_transaction_roles(order_paths)
    signals = attach_roles(signals, role_map)
    markets = fb.load_markets(
        universe_paths, universe_hist,
        wanted_events={row['event'] for row in signals})
    requests = build_requests(
        signals, markets, delay_seconds=delay_seconds, fixed_size=fixed_size)
    outcomes = load_verified_outcomes(settled_path)
    attached = tfc.load_book_at_requests(
        requests, books_path, empty_books_path,
        max_age=float(max_book_age), selection='first_after',
        max_wait=float(max_book_wait))
    by_fee = {}
    events_by_fee = {}
    for fee in sorted({float(value) for value in fee_rates}):
        summary, events = evaluate_attached(
            attached, outcomes=outcomes, extra_ticks=extra_ticks,
            max_slippage=max_slippage, fee_per_share=fee)
        by_fee[f'{fee:.4f}'] = summary
        events_by_fee[f'{fee:.4f}'] = events
    control_requests = [
        {**dict(row), 'target_size': float(row['source_target_size'])}
        for row in attached
    ]
    control_summary, control_events = evaluate_attached(
        control_requests, outcomes=outcomes, extra_ticks=extra_ticks,
        max_slippage=max_slippage, fee_per_share=0.0)
    effective_hash = tco.effective_outcomes_sha256(
        outcomes, events_by_fee['0.0000'])
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    signal_path = out / 'selected_signals.jsonl'
    signal_path.write_text(
        ''.join(json.dumps(row, sort_keys=True) + '\n' for row in requests),
        encoding='utf-8')
    role_counts = collections.Counter(str(row.get('role') or 'missing') for row in signals)
    result = {
        'kind': 'target_event_first_buy_copy_oos_v1',
        'status': 'PREREGISTERED_EVENT_FIRST_COPY',
        'production': 'NO-GO',
        'target': TARGET_WALLET,
        'sample': {
            'activity_paths': activity_paths,
            'activity_sha256': {path: _sha256(path) for path in activity_paths},
            'orders_paths': order_paths,
            'orders_sha256': {path: _sha256(path) for path in order_paths},
            'universe_paths': universe_paths,
            'universe_hist': str(universe_hist) if universe_hist else None,
            'books_path': str(books_path),
            'books_sha256': _sha256(books_path),
            'empty_books_path': str(empty_books_path),
            'empty_books_sha256': _sha256(empty_books_path),
            'settled_path': str(settled_path),
            'settled_sha256': _sha256(settled_path),
            'selected_signals_path': str(signal_path),
            'selected_signals_sha256': _sha256(signal_path),
            'effective_outcomes_sha256': effective_hash,
            'start_ts': float(start_ts),
            'end_ts': float(end_ts),
            'history_start_ts': float(history_start_ts),
        },
        'protocol': {
            'trigger': 'earliest target BUY per event across history',
            'fixed_size': float(fixed_size),
            'delay_seconds': float(delay_seconds),
            'book_selection': 'first_after',
            'max_book_wait_seconds': float(max_book_wait),
            'max_book_age_seconds': float(max_book_age),
            'extra_ticks': float(extra_ticks),
            'max_slippage': max_slippage,
            'inventory': 'select-only; no MERGE or CONVERSION',
        },
        'signals': {
            'collection': collect_stats,
            'first_signals': len(signals),
            'selected': len(requests),
            'roles': dict(sorted(role_counts.items())),
        },
        'primary': {
            'summary_by_fee': by_fee,
            'events_by_fee': events_by_fee,
            'control_target_size': control_summary,
            'control_target_size_events': control_events,
        },
        'limitations': [
            'The target BUY fill is an exogenous live signal; this is a copy strategy.',
            'Public book snapshots do not reveal queue priority or hidden liquidity.',
            'Unresolved positions are marked at zero in net-worst.',
            'No MERGE or CONVERSION is used in the primary or control scenario.',
        ],
    }
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return result


def _parse_utc(text: str) -> float:
    return dt.datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activity', nargs='+', action='extend', required=True)
    parser.add_argument('--orders', nargs='+', action='extend', required=True)
    parser.add_argument('--universe', nargs='+', action='extend', required=True)
    parser.add_argument('--universe-hist')
    parser.add_argument('--books', required=True)
    parser.add_argument('--empty-books', required=True)
    parser.add_argument('--settled', required=True)
    parser.add_argument('--history-start', required=True)
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--fixed-size', type=float, default=5.0)
    parser.add_argument('--delay-seconds', type=float, default=30.0)
    parser.add_argument('--max-book-wait', type=float, default=300.0)
    parser.add_argument('--max-book-age', type=float, default=300.0)
    parser.add_argument('--extra-ticks', type=float, default=1.0)
    parser.add_argument('--max-slippage', type=float, default=0.01)
    parser.add_argument('--fee', nargs='*', type=float,
                        default=[0.0, 0.005, 0.01])
    args = parser.parse_args(argv)
    result = run_scenario(
        activity_paths=args.activity,
        order_paths=args.orders,
        universe_paths=args.universe,
        universe_hist=args.universe_hist,
        books_path=args.books,
        empty_books_path=args.empty_books,
        settled_path=args.settled,
        history_start_ts=_parse_utc(args.history_start),
        start_ts=_parse_utc(args.start),
        end_ts=_parse_utc(args.end),
        output_dir=args.output_dir,
        fixed_size=args.fixed_size,
        delay_seconds=args.delay_seconds,
        max_book_wait=args.max_book_wait,
        max_book_age=args.max_book_age,
        extra_ticks=args.extra_ticks,
        max_slippage=args.max_slippage,
        fee_rates=args.fee,
    )
    summary = result['primary']['summary_by_fee']['0.0000']
    print(json.dumps({
        'requests': summary.get('requests'),
        'request_coverage': summary.get('request_coverage'),
        'fills': summary.get('fills'),
        'coverage': summary.get('coverage'),
        'net_worst': summary.get('net_worst'),
        'unit_edge': summary.get('unit_edge'),
        'verdict': summary.get('verdict'),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
