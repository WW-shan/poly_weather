#!/usr/bin/env python3
"""Stage I: FIFO queue-ahead dynamic two-sided quote replay.

Uses target first-entry conditions/times/sizes as oracle inputs, ignores the
observed side, and refreshes both quotes on every causal book update.  At each
refresh, our order is assumed to sit behind the displayed best-bid depth.  A
print first consumes that queue ahead; we fill only the excess.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
from pathlib import Path
from typing import Any, Iterable

import target_dynamic_maker_replay as tdm
import target_fill_copy_backtest as tfc

EPS = 1e-9
OTHER = {'yes': 'no', 'no': 'yes'}


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _queue_quotes(book: dict[str, Any] | None, quote_size: float,
                  quote_id: int) -> dict[str, dict[str, Any]]:
    if not isinstance(book, dict) or book.get('empty') is True:
        return {}
    quotes = {}
    for side in ('yes', 'no'):
        bid = _finite(book.get(f'{side}_bid'))
        ask = _finite(book.get(f'{side}_ask'))
        depth = _finite(book.get(f'{side}_bid_sz'))
        if (bid is None or ask is None or depth is None or bid <= 0 or ask <= 0
                or depth <= EPS or bid >= ask - EPS or bid > 1.0
                or quote_size <= EPS):
            continue
        quotes[side] = {
            'price': bid,
            'remaining': float(quote_size),
            'queue_ahead': float(depth),
            'quote_id': int(quote_id),
        }
    return quotes


def simulate_condition_quotes_fifo(
        *, cond: str, start_ts: float, end_ts: float,
        initial_book: dict[str, Any] | None,
        book_rows: Iterable[dict[str, Any]],
        prints: Iterable[dict[str, Any]],
        quote_size: float) -> dict[str, Any]:
    start_ts = float(start_ts)
    end_ts = float(end_ts)
    books = sorted(
        (dict(row) for row in book_rows
         if start_ts - EPS <= float(row.get('ts') or 0.0) <= end_ts + EPS),
        key=lambda row: (float(row['ts']),
                         1 if row.get('empty') is True else 0))
    trade_rows = sorted(
        (dict(row) for row in prints
         if start_ts - EPS <= float(row.get('ts') or 0.0) <= end_ts + EPS),
        key=lambda row: (float(row['ts']), str(row.get('asset') or '')))

    quotes = _queue_quotes(initial_book, float(quote_size), 0)
    quote_id = 1
    quote_updates = 0
    fills = []
    book_i = 0
    print_i = 0

    while book_i < len(books) or print_i < len(trade_rows):
        next_book = float(books[book_i]['ts']) if book_i < len(books) else math.inf
        next_print = (float(trade_rows[print_i]['ts'])
                      if print_i < len(trade_rows) else math.inf)
        ts = min(next_book, next_print)
        if not math.isfinite(ts):
            break
        while book_i < len(books) and float(books[book_i]['ts']) <= ts + EPS:
            quotes = _queue_quotes(books[book_i], float(quote_size), quote_id)
            quote_id += 1
            quote_updates += 1
            book_i += 1
        while print_i < len(trade_rows) and float(trade_rows[print_i]['ts']) <= ts + EPS:
            trade = trade_rows[print_i]
            print_i += 1
            leg = str(trade.get('leg') or '').lower()
            side_of_print = str(trade.get('side') or '').upper()
            price = _finite(trade.get('price'))
            size = _finite(trade.get('size'))
            if leg not in OTHER or price is None or size is None or size <= EPS:
                continue
            if side_of_print == 'SELL':
                quote_side = leg
            elif side_of_print == 'BUY':
                quote_side = OTHER[leg]
            else:
                continue
            quote = quotes.get(quote_side)
            if not quote or float(quote['remaining']) <= EPS:
                continue
            if side_of_print == 'SELL':
                eligible = price <= float(quote['price']) + EPS
            else:
                eligible = price >= 1.0 - float(quote['price']) - EPS
            if not eligible:
                continue
            queue_ahead = float(quote['queue_ahead'])
            excess = max(0.0, float(size) - queue_ahead)
            quote['queue_ahead'] = max(0.0, queue_ahead - float(size))
            fill_size = min(float(quote['remaining']), excess)
            if fill_size <= EPS:
                continue
            quote['remaining'] = float(quote['remaining']) - fill_size
            fills.append({
                'event': str(trade.get('event') or ''),
                'cond': str(cond).lower(),
                'side': quote_side,
                'ts': ts,
                'price': float(quote['price']),
                'size': fill_size,
                'print_price': price,
                'print_side': side_of_print,
                'print_leg': leg,
                'queue_ahead_before': queue_ahead,
                'channel': 'direct' if side_of_print == 'SELL' else 'complement',
                'quote_id': int(quote['quote_id']),
            })

    return {
        'fills': fills,
        'quote_updates': quote_updates,
        'initial_quote': bool(quotes),
        'book_rows': len(books),
        'print_rows': len(trade_rows),
    }


def _render_markdown(result: dict[str, Any]) -> str:
    s = result['summary']
    def pct(value: Any) -> str:
        return '—' if value is None else f'{100.0 * float(value):.2f}%'
    def money(value: Any) -> str:
        return '—' if value is None else f'{float(value):,.2f}'
    lines = [
        '# Stage I — FIFO Queue-Ahead Dynamic Quote Replay',
        '',
        '> Research-only conditional replay. Target first-entry conditions/times/sizes are oracle inputs; the observed side is ignored.',
        '',
        f"- status: `{result['status']}`",
        f"- verdict: `{s['verdict']}`",
        f"- sample: {result['sample']['start_date']}..{result['sample']['end_date']}",
        f"- source first-buy conditions: **{s['source_requests']:,}**",
        f"- conditions with any causal book: **{s['book_conditions_with_any']:,}** ({pct(s['book_coverage'])})",
        f"- quote updates: **{s['quote_updates']:,}**",
        f"- filled quote events: **{s['fills']:,}**",
        f"- filled source conditions: **{s['filled_source_conditions']:,}**",
        f"- events with fills: **{s['events_with_fills']:,} / {s['events']:,}**",
        f"- BUY cost: **${money(s['buy_cost'])}**",
        f"- BUY shares: **{s['buy_shares']:,.2f}**",
        f"- MERGE / BUY shares: **{pct(s['merge_buy_ratio'])}**",
        f"- net worst: **${money(s['net_worst'])}**",
        f"- net best: **${money(s['net_best'])}**",
        f"- unit edge: **{s['unit_edge'] * 100:.3f}c/share**",
        f"- settlement coverage: **{pct(s['coverage'])}**",
        f"- top-5 event share: **{pct(s['top5_event_share'])}**",
        f"- peak event capital: **${money(s['peak_capital'])}**",
        f"- event bootstrap 95% net: **{s['bootstrap_95_net']}**",
        '',
        '## Protocol',
        '',
        '```json',
        json.dumps(result['protocol'], indent=2),
        '```',
        '',
        '## Limitations',
        '',
    ]
    for limitation in result['limitations']:
        lines.append(f'- {limitation}')
    lines.append('')
    return '\n'.join(lines)


def run(*, activity_paths: Iterable[str | Path], ledger_path: str | Path,
        books_path: str | Path, empty_books_path: str | Path,
        prints_paths: Iterable[str | Path],
        universe_paths: Iterable[str | Path], settled_path: str | Path,
        start_date: str, end_date: str, output_dir: str | Path,
        delay_seconds: float = 30.0, max_wait: float = 28800.0,
        max_book_age: float = 300.0, fee_per_share: float = 0.0,
        min_conversion_amount: float = 0.01) -> dict[str, Any]:
    import fill_model as fm

    source = tfc.load_target_buy_requests(
        activity_paths, ledger_path, start_date=start_date, end_date=end_date,
        delay_seconds=delay_seconds)
    source = tfc._first_buy_only(source)
    windows = {}
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    markets_by_event: dict[str, list[dict[str, Any]]] = {}
    cond_to_event = {}
    for request in source:
        cond = str(request.get('cond') or '').lower()
        start_ts = float(request['exec_ts'])
        windows[cond] = (start_ts, start_ts + float(max_wait))
        request['cond'] = cond
        by_event[str(request['event'])].append(request)
        markets_by_event[str(request['event'])] = request['markets']
        cond_to_event[cond] = str(request['event'])

    asset_map = fm.asset_map(tuple(str(path) for path in universe_paths), strict=True)
    books_by_cond, book_rows_total = tdm.load_book_rows(
        books_path, empty_books_path, windows, max_age=max_book_age)
    prints_by_cond, print_rows_total = tdm.load_print_rows(
        prints_paths, asset_map, windows)

    fills_by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    filled_conditions: set[str] = set()
    initial_book_count = 0
    any_book_count = 0
    quote_updates = 0
    for request in source:
        cond = str(request['cond']).lower()
        start_ts, end_ts = windows[cond]
        rows = books_by_cond.get(cond, [])
        initial = tdm._latest_initial_book(rows, start_ts, max_book_age)
        if initial is not None:
            initial_book_count += 1
        if any(start_ts - EPS <= float(row['ts']) <= end_ts + EPS for row in rows):
            any_book_count += 1
        sim = simulate_condition_quotes_fifo(
            cond=cond, start_ts=start_ts, end_ts=end_ts,
            initial_book=initial, book_rows=rows,
            prints=prints_by_cond.get(cond, []),
            quote_size=float(request['target_size']))
        quote_updates += int(sim['quote_updates'])
        for fill in sim['fills']:
            event = cond_to_event.get(cond)
            if event is None:
                continue
            fill['event'] = event
            fills_by_event[event].append(fill)
            filled_conditions.add(cond)

    outcomes = tfc.load_outcomes(settled_path)
    results = []
    for event in sorted(by_event):
        requests = []
        for fill in sorted(fills_by_event.get(event, []),
                           key=lambda row: (float(row['ts']), str(row['cond']),
                                            str(row['side']))):
            size = float(fill['size'])
            requests.append({
                'event': event,
                'cond': fill['cond'],
                'side': fill['side'],
                'target_size': size,
                'signal_ts': float(fill['ts']),
                'exec_ts': float(fill['ts']),
                'fill_ts': float(fill['ts']),
                'fill_price': float(fill['price']),
                'fill_size': size,
                'book': None,
            })
        results.append(tfc.simulate_event(
            event, requests, markets_by_event.get(event, []), outcomes,
            copy_fraction=1.0, extra_ticks=0.0,
            fee_per_share=fee_per_share,
            min_conversion_amount=min_conversion_amount,
            require_precomputed_fill=True))

    summary = tfc.aggregate(results)
    source_conditions = len(source)
    summary.update({
        'source_requests': source_conditions,
        'source_events': len(by_event),
        'book_conditions_with_initial': initial_book_count,
        'book_conditions_with_any': any_book_count,
        'book_rows_loaded': book_rows_total,
        'print_rows_loaded': print_rows_total,
        'quote_updates': quote_updates,
        'filled_source_conditions': len(filled_conditions),
        'requests': source_conditions,
        'book_matched_requests': any_book_count,
        'maker_candidate_requests': len(filled_conditions),
        'filled_requests': len(filled_conditions),
        'book_coverage': (any_book_count / source_conditions
                          if source_conditions else None),
        'initial_book_coverage': (initial_book_count / source_conditions
                                  if source_conditions else None),
        'request_coverage': (len(filled_conditions) / source_conditions
                             if source_conditions else None),
        'fill_rate_given_book': (len(filled_conditions) / any_book_count
                                 if any_book_count else None),
        'maker_filled_requests': len(filled_conditions),
        'queue_model': 'fifo_depth_ahead',
    })
    summary['verdict'] = (
        'DATA_BLOCKED'
        if (summary.get('coverage') is None or summary['coverage'] < 0.95
            or summary.get('book_coverage') is None
            or summary['book_coverage'] < 0.50
            or summary['fills'] < 1000)
        else 'REJECTED'
        if (summary['net_worst'] <= 0
            or summary.get('bootstrap_95_net') is None
            or summary['bootstrap_95_net'][1] <= 0)
        else 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE')

    result = {
        'kind': 'target_fifo_queue_dynamic_quote_replay_v1',
        'status': 'EXPLORATORY_NOT_PREREGISTERED',
        'production': 'NO-GO',
        'sample': {
            'start_date': start_date,
            'end_date': end_date,
            'activity_paths': list(map(str, activity_paths)),
            'ledger_path': str(ledger_path),
            'books_path': str(books_path),
            'empty_books_path': str(empty_books_path),
            'prints_paths': list(map(str, prints_paths)),
            'universe_paths': list(map(str, universe_paths)),
            'settled_path': str(settled_path),
        },
        'protocol': {
            'mode': 'fifo_queue_dynamic_maker',
            'delay_seconds': float(delay_seconds),
            'max_wait_seconds': float(max_wait),
            'max_book_age_seconds': float(max_book_age),
            'quote_source': 'current_best_bid_two_sided',
            'quote_refresh': 'every_book_update',
            'quote_size': 'target_first_buy_size_per_side',
            'queue_model': 'displayed_best_bid_depth_ahead',
            'fill_rule': 'fill_only_print_excess_over_queue_ahead',
            'fee_per_share': float(fee_per_share),
            'min_conversion_amount': float(min_conversion_amount),
            'inventory_rules': 'Stage C MERGE/CONVERSION rules',
        },
        'summary': summary,
        'events': results,
        'limitations': [
            'Selected conditions, first-entry times, and first sizes are target-oracle inputs.',
            'The observed first side is ignored; first-side determination is treated as a fill outcome.',
            'Displayed best-bid depth is an upper bound on queue ahead, not the exact account queue.',
            'Hidden/iceberg liquidity and cancellations ahead are not observable.',
            'Complement-channel queue dynamics are approximated by quote-side bid depth.',
            'The sample overlaps prior target research and is not a pristine holdout.',
            'MERGE and CONVERSION are inventory operations, not independent alpha.',
        ],
    }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    (out / 'README.md').write_text(_render_markdown(result), encoding='utf-8')
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activity', action='append', required=True)
    parser.add_argument('--ledger', required=True)
    parser.add_argument('--books', default='data/tape/books.jsonl')
    parser.add_argument('--empty-books', default='data/tape/books_empty.jsonl')
    parser.add_argument('--prints', action='append', default=None)
    parser.add_argument('--universe', action='append', default=None)
    parser.add_argument('--settled', default='data/settled_cache.json')
    parser.add_argument('--start-date', required=True)
    parser.add_argument('--end-date', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--delay-seconds', type=float, default=30.0)
    parser.add_argument('--max-wait', type=float, default=28800.0)
    parser.add_argument('--max-book-age', type=float, default=300.0)
    parser.add_argument('--fee-per-share', type=float, default=0.0)
    parser.add_argument('--min-conversion-amount', type=float, default=0.01)
    args = parser.parse_args()
    result = run(
        activity_paths=args.activity, ledger_path=args.ledger,
        books_path=args.books, empty_books_path=args.empty_books,
        prints_paths=args.prints or ['data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
        universe_paths=args.universe or [
            'data/tape/universe.json', 'data/tape/universe_hist.jsonl',
            'data/tape/universe_old.json'],
        settled_path=args.settled, start_date=args.start_date,
        end_date=args.end_date, output_dir=args.output_dir,
        delay_seconds=args.delay_seconds, max_wait=args.max_wait,
        max_book_age=args.max_book_age, fee_per_share=args.fee_per_share,
        min_conversion_amount=args.min_conversion_amount)
    print(json.dumps(result['summary'], indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
