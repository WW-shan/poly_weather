#!/usr/bin/env python3
"""Causal multi-snapshot taker fill-window replay.

This is a research-only execution counterfactual for the frozen Stage-T
fresh-cheap taker branch.  The signal, side, size, and execution delay are
unchanged.  The only change is that a taker request may consume eligible ask
depth across causal book snapshots inside a fixed window instead of being
limited to the first snapshot.

It is deliberately not a maker strategy, does not use target future actions,
does not add a price/concentration gate, and keeps the existing data-quality
gates unchanged.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import book_tape
import target_fill_copy_backtest as tfc
import target_taker_order_copy_oos as audit

EPS = 1e-9
DEFAULT_MAX_WAIT = 300.0
DEFAULT_MAX_SLIPPAGE = 0.01


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open('rb') as fh:
        for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def load_signals(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding='utf-8') as fh:
        for line in fh:
            if line.strip():
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append(row)
    return rows


def collect_book_rows(
    signals: Iterable[dict[str, Any]],
    books_path: str | Path,
    empty_books_path: str | Path,
    *,
    max_wait: float = DEFAULT_MAX_WAIT,
) -> dict[str, list[dict[str, Any]]]:
    """Stream the live tape once, retaining only relevant condition windows."""
    wanted: dict[str, tuple[float, float]] = {}
    for signal in signals:
        cond = str(signal.get('cond') or '').lower()
        ts = _finite(signal.get('exec_ts'))
        if not cond or ts is None:
            continue
        lo, hi = wanted.get(cond, (ts, ts + float(max_wait)))
        wanted[cond] = (min(lo, ts), max(hi, ts + float(max_wait)))
    out: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for _source, _line, row in book_tape.iter_rows(
            str(books_path), str(empty_books_path), strict=True):
        cond = str(row.get('cond') or '').lower()
        bounds = wanted.get(cond)
        ts = _finite(row.get('ts'))
        if bounds is None or ts is None:
            continue
        if bounds[0] - 1e-9 <= ts <= bounds[1] + 1e-9:
            out[cond].append(dict(row))
    return dict(out)


def simulate_fill_window(
    signals: Iterable[dict[str, Any]],
    book_rows: dict[str, Iterable[dict[str, Any]]],
    *,
    max_wait: float = DEFAULT_MAX_WAIT,
    max_slippage: float = DEFAULT_MAX_SLIPPAGE,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Simulate a taker request over causal book snapshots in its window.

    Displayed depth is shared by all requests that see the same
    ``(condition, side, book timestamp)`` snapshot.  An empty-book tombstone
    expires an unfilled request; it never falls through to a later book.
    """
    requests = [dict(row) for row in signals]
    by_cond: dict[str, list[tuple[int, float, float, str, float, float]]] = (
        collections.defaultdict(list))
    for index, signal in enumerate(requests):
        cond = str(signal.get('cond') or '').lower()
        side = str(signal.get('side') or '').lower()
        exec_ts = _finite(signal.get('exec_ts'))
        signal_price = _finite(signal.get('signal_price'))
        target_size = _finite(signal.get('target_size'))
        if (not cond or side not in {'yes', 'no'} or exec_ts is None
                or signal_price is None or target_size is None
                or target_size <= EPS):
            continue
        by_cond[cond].append((
            index, exec_ts, exec_ts + float(max_wait), side,
            signal_price, target_size,
        ))

    fills_by_request: dict[int, list[tuple[float, float, float]]] = {}
    expired: set[int] = set()
    slippage_seen: set[int] = set()
    shared_depth_seen: set[int] = set()
    book_matched: set[int] = set()

    for cond, reqs in by_cond.items():
        rows = sorted(
            (dict(row) for row in book_rows.get(cond, ())),
            key=lambda row: (_finite(row.get('ts')) or 0.0,
                             1 if row.get('empty') is True else 0),
        )
        for row in rows:
            ts = _finite(row.get('ts'))
            if ts is None:
                continue
            if row.get('empty') is True:
                for index, lo, hi, _side, _price, target_size in reqs:
                    already = sum(event[2] for event in fills_by_request.get(index, ()))
                    if (already + EPS < target_size
                            and index not in expired
                            and lo - 1e-9 <= ts <= hi + 1e-9):
                        expired.add(index)
                continue
            for index, lo, hi, _side, _price, _size in reqs:
                if index not in expired and lo - 1e-9 <= ts <= hi + 1e-9:
                    book_matched.add(index)
            active = [
                item for item in reqs
                if item[0] not in expired
                and item[1] - 1e-9 <= ts <= item[2] + 1e-9
                and sum(event[2] for event in fills_by_request.get(item[0], ()))
                + EPS < item[5]
            ]
            if not active:
                continue
            remaining: dict[tuple[str, str, float], float] = {}
            for index, _lo, _hi, side, signal_price, target_size in sorted(
                    active, key=lambda item: (item[1], item[0])):
                ask = _finite(row.get(f'{side}_ask'))
                depth = _finite(row.get(f'{side}_ask_sz'))
                tick = _finite(row.get('tick'))
                if ask is None or depth is None or depth <= EPS:
                    continue
                tick = 0.01 if tick is None or tick <= 0 else tick
                price = min(1.0, ask + tick)
                if price <= 0 or price > 1.0 + EPS:
                    continue
                if price - signal_price > float(max_slippage) + EPS:
                    slippage_seen.add(index)
                    continue
                key = (cond, side, ts)
                available = depth - remaining.get(key, 0.0)
                if available <= EPS:
                    shared_depth_seen.add(index)
                    continue
                already = sum(event[2] for event in fills_by_request.get(index, ()))
                size = min(target_size - already, available)
                if size <= EPS:
                    continue
                fills_by_request.setdefault(index, []).append((ts, price, size))
                remaining[key] = remaining.get(key, 0.0) + size

    out: list[dict[str, Any]] = []
    fill_events = 0
    for index in sorted(fills_by_request):
        fills = fills_by_request[index]
        total = sum(event[2] for event in fills)
        cost = sum(event[1] * event[2] for event in fills)
        signal = requests[index]
        request = dict(signal)
        request.update({
            'signal_index': index,
            'target_size': total,
            'fill_price': cost / total,
            'fill_size': total,
            'fill_events': [
                {'ts': ts, 'size': size, 'channel': 'fill_window'}
                for ts, _price, size in fills
            ],
            'fill_ts': fills[-1][0],
        })
        out.append(request)
        fill_events += len(fills)

    audit = {
        'requests': len(requests),
        'requests_with_fills': len(fills_by_request),
        'book_matched_requests': len(book_matched),
        'book_matched_indices': sorted(book_matched),
        'fill_request_indices': sorted(fills_by_request),
        'fills_by_request': len(fills_by_request),
        'fill_events': fill_events,
        'expired_requests': len(expired),
        'slippage_rejections': len(slippage_seen - set(fills_by_request)),
        'shared_depth_rejections': len(
            shared_depth_seen - set(fills_by_request)),
        'max_wait_seconds': float(max_wait),
        'max_slippage': float(max_slippage),
    }
    return out, audit


def evaluate_precomputed(
    requests: Iterable[dict[str, Any]],
    *,
    outcomes: dict[str, bool],
    fee_per_share: float = 0.0,
    request_count: int | None = None,
    matched_request_count: int | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows = [dict(row) for row in requests]
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        event = str(row.get('event') or '')
        if event:
            by_event[event].append(row)
    events = []
    for event in sorted(by_event):
        events.append(tfc.simulate_event(
            event,
            by_event[event],
            [],
            outcomes,
            copy_fraction=1.0,
            extra_ticks=0.0,
            fee_per_share=float(fee_per_share),
            min_conversion_amount=0.01,
            max_slippage=None,
            require_precomputed_fill=True,
            merge_threshold=float('inf'),
            max_inventory_loops=0,
        ))
    summary = tfc.aggregate(events)
    total_requests = len(rows) if request_count is None else int(request_count)
    matched_requests = (
        len(rows) if matched_request_count is None
        else int(matched_request_count))
    summary['requests'] = total_requests
    summary['matched_requests'] = matched_requests
    summary['request_coverage'] = (
        matched_requests / total_requests if total_requests else None)
    summary['requests_with_fills'] = len(rows)
    summary['select_only'] = True
    ci = summary.get('bootstrap_95_net')
    if (summary.get('coverage') is None or summary['coverage'] < 0.95
            or summary.get('fills', 0) < 100):
        verdict = 'DATA_BLOCKED'
    elif summary.get('net_worst', 0.0) <= 0:
        verdict = 'REJECTED'
    elif ci is None or ci[0] <= 0:
        verdict = 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'
    else:
        verdict = 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'
    summary['verdict'] = verdict
    return summary, events


def _render_readme(result: dict[str, Any]) -> str:
    s = result['summary_by_fee']['0.0000']
    a = result['fill_window_audit']
    return '\n'.join([
        '# Stage V — Causal Taker Fill Window',
        '',
        '- **Status:** `POST_HOC_EXPLORATORY`; production **NO-GO**.',
        f"- **Signals:** `{result['sample']['signals_path']}`",
        f"- **Window:** {result['sample']['start_date']}..{result['sample']['end_date']}",
        f"- **Requests:** {s.get('requests', 0)}; **fills:** {s.get('fills', 0)}",
        f"- **Request coverage:** {(s.get('request_coverage') or 0):.2%}",
        f"; fill rate {((s.get('requests_with_fills') or 0) / max(1, s.get('requests') or 0)):.2%}",
        f"- **Settlement coverage:** {(s.get('coverage') or 0):.2%}",
        f"- **Net fee=0:** {float(s.get('net_worst') or 0):+.6f}; "
        f"unit {float(s.get('unit_edge') or 0) * 100:+.4f}c",
        f"- **Fill events:** {a.get('fill_events', 0)}; "
        f"expired: {a.get('expired_requests', 0)}",
        '',
        'This is the frozen Stage-T taker branch with only the execution model',
        'changed: ask + one tick, 1c adverse-slippage cap, displayed depth shared',
        'across requests at each causal snapshot, and a fixed 300-second window.',
        'It does not use target future actions, MERGE/CONVERSION, or a new gate.',
        'It is post-hoc because the fill-window hypothesis was screened before',
        'this reproducible package was written.',
    ]) + '\n'


def run(
    *,
    signals_path: str | Path,
    books_path: str | Path,
    empty_books_path: str | Path,
    settled_path: str | Path,
    output_dir: str | Path,
    max_wait: float = DEFAULT_MAX_WAIT,
    max_slippage: float = DEFAULT_MAX_SLIPPAGE,
    fees: Iterable[float] = (0.0, 0.005, 0.01),
) -> dict[str, Any]:
    signals = load_signals(signals_path)
    outcomes = tfc.load_outcomes(settled_path)
    books = collect_book_rows(
        signals, books_path, empty_books_path, max_wait=max_wait)
    requests, fill_audit = simulate_fill_window(
        signals, books, max_wait=max_wait, max_slippage=max_slippage)
    by_fee: dict[str, Any] = {}
    primary_events: list[dict[str, Any]] = []
    for fee in fees:
        summary, events = evaluate_precomputed(
            requests, outcomes=outcomes, fee_per_share=float(fee),
            request_count=len(signals),
            matched_request_count=fill_audit['book_matched_requests'])
        by_fee[f'{float(fee):.4f}'] = summary
        if abs(float(fee)) <= EPS:
            primary_events = events
    summary = by_fee.get('0.0000') or next(iter(by_fee.values()))
    summary['verdict'] = (
        'DATA_BLOCKED'
        if (summary.get('coverage') is None or summary['coverage'] < 0.95
            or summary.get('request_coverage') is None
            or summary['request_coverage'] < 0.50
            or summary.get('fills', 0) < 100)
        else 'REJECTED' if summary.get('net_worst', 0.0) <= 0
        else 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'
    )
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    requests_path = out / 'fill_window_requests.jsonl'
    with requests_path.open('w', encoding='utf-8') as fh:
        for request in requests:
            fh.write(json.dumps(request, sort_keys=True) + '\n')
    dates = sorted(str(row.get('_signal_date') or '') for row in signals)
    compact_events = [{
        'event': event.get('event'),
        'fills': event.get('fills'),
        'buy_shares': event.get('buy_shares'),
        'buy_cost': event.get('buy_cost'),
        'net_worst': event.get('net_worst'),
        'coverage': event.get('coverage'),
        'resolved_conditions': event.get('resolved_conditions'),
        'settlement_conditions': event.get('settlement_conditions'),
    } for event in primary_events]
    result = {
        'kind': 'target_taker_fill_window_oos_v1',
        'status': 'POST_HOC_EXPLORATORY',
        'production': 'NO-GO',
        'sample': {
            'signals_path': str(signals_path),
            'signals_sha256': _sha256(signals_path),
            'books_path': str(books_path),
            'empty_books_path': str(empty_books_path),
            'settled_path': str(settled_path),
            'settled_sha256': _sha256(settled_path),
            'fill_window_requests_path': str(requests_path),
            'fill_window_requests_sha256': _sha256(requests_path),
            'start_date': next((d for d in dates if d), None),
            'end_date': next((d for d in reversed(dates) if d), None),
            'signals': len(signals),
            'book_matched_requests': fill_audit['book_matched_requests'],
            'requests_with_fills': len(requests),
            'effective_outcomes_sha256': audit.effective_outcomes_sha256(
                outcomes, primary_events),
        },
        'protocol': {
            'signal': 'frozen Stage-T selected_signals.jsonl',
            'delay_seconds': 30.0,
            'fill_window_seconds': float(max_wait),
            'quote_rule': 'ask + one tick',
            'max_slippage': float(max_slippage),
            'depth_policy': 'displayed depth shared per causal snapshot',
            'empty_book_policy': 'tombstone expires unfilled request',
            'inventory': 'select-only; MERGE/CONVERSION disabled',
            'new_gates': [],
        },
        'fill_window_audit': fill_audit,
        'summary_by_fee': by_fee,
        'summary': summary,
        'primary': {
            'summary': summary,
            'summary_by_fee': by_fee,
            'events': compact_events,
        },
        'events': compact_events,
        'limitations': [
            'Post-hoc exploratory execution test; not a pristine preregistration.',
            'Target taker orders are mostly single-fill; this tests our own fill window, not target order lifecycle.',
            'Public books do not reveal queue priority or account-confirmed fills.',
            'No new price, concentration, or outcome-availability gate was added.',
            'MERGE and CONVERSION are disabled in this select-only diagnostic.',
        ],
    }
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    (out / 'README.md').write_text(_render_readme(result), encoding='utf-8')
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--signals', required=True)
    parser.add_argument('--books', default='data/tape/books.jsonl')
    parser.add_argument('--empty-books', default='data/tape/books_empty.jsonl')
    parser.add_argument('--settled', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--max-wait', type=float, default=DEFAULT_MAX_WAIT)
    parser.add_argument('--max-slippage', type=float, default=DEFAULT_MAX_SLIPPAGE)
    parser.add_argument('--fee-per-share', action='append', type=float, default=None)
    args = parser.parse_args()
    result = run(
        signals_path=args.signals,
        books_path=args.books,
        empty_books_path=args.empty_books,
        settled_path=args.settled,
        output_dir=args.output_dir,
        max_wait=args.max_wait,
        max_slippage=args.max_slippage,
        fees=args.fee_per_share or (0.0, 0.005, 0.01),
    )
    print(json.dumps(result['summary'], indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
