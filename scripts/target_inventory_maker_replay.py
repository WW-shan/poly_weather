#!/usr/bin/env python3
"""Stage H: inventory-aware dynamic two-sided quote replay.

Target first-entry conditions/times/sizes are oracle inputs.  Each condition
quotes both sides at the current best bid, refreshes on every causal book
snapshot, and caps each side at one target-size lot of current open inventory.
Stage C MERGE/CONVERSION is applied immediately after every fill.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
from pathlib import Path
from typing import Any, Iterable

import target_action_sequence as tas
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


def _inventory_quotes(book: dict[str, Any] | None, *, target_size: float,
                      yes_inventory: float, no_inventory: float,
                      quote_id: int) -> dict[str, dict[str, Any]]:
    if not isinstance(book, dict) or book.get('empty') is True:
        return {}
    quotes = {}
    inventory = {'yes': float(yes_inventory), 'no': float(no_inventory)}
    for side in ('yes', 'no'):
        size = min(float(target_size),
                   max(0.0, float(target_size) - inventory[side]))
        bid = _finite(book.get(f'{side}_bid'))
        ask = _finite(book.get(f'{side}_ask'))
        if (size <= EPS or bid is None or ask is None or bid <= 0 or ask <= 0
                or bid >= ask - EPS or bid > 1.0):
            continue
        quotes[side] = {
            'price': bid,
            'remaining': size,
            'quote_id': int(quote_id),
        }
    return quotes


def simulate_inventory_event(
        event: str,
        requests: Iterable[dict[str, Any]],
        markets: Iterable[dict[str, Any]],
        books_by_cond: dict[str, list[dict[str, Any]]],
        prints_by_cond: dict[str, list[dict[str, Any]]],
        outcomes: dict[str, bool] | None,
        *, fill_fraction: float = 0.25,
        max_book_age: float = 300.0,
        fee_per_share: float = 0.0,
        min_conversion_amount: float = 0.01,
        max_inventory_loops: int = 20) -> dict[str, Any]:
    configs = {}
    timeline = []
    sequence = 0
    for request in requests:
        cond = str(request.get('cond') or '').lower()
        start_ts = float(request.get('exec_ts') or 0.0)
        target_size = _finite(request.get('target_size'))
        if not cond or target_size is None or target_size <= EPS:
            continue
        end_ts = float(request.get('end_ts') or start_ts + 28800.0)
        configs[cond] = {
            'start_ts': start_ts,
            'end_ts': end_ts,
            'target_size': float(target_size),
        }
        rows = books_by_cond.get(cond, [])
        initial = tdm._latest_initial_book(rows, start_ts, max_book_age)
        if initial is not None:
            timeline.append((start_ts, 0, sequence, cond, 'book', initial))
            sequence += 1
        for row in rows:
            ts = float(row.get('ts') or 0.0)
            if start_ts - EPS <= ts <= end_ts + EPS:
                timeline.append((ts, 0, sequence, cond, 'book', row))
                sequence += 1
        for row in prints_by_cond.get(cond, []):
            ts = float(row.get('ts') or 0.0)
            if start_ts - EPS <= ts <= end_ts + EPS:
                timeline.append((ts, 1, sequence, cond, 'print', row))
                sequence += 1
    timeline.sort(key=lambda item: (item[0], item[1], item[2]))

    markets = list(markets)
    yes: collections.defaultdict[str, float] = collections.defaultdict(float)
    no: collections.defaultdict[str, float] = collections.defaultdict(float)
    spent_by_cond: collections.defaultdict[str, float] = collections.defaultdict(float)
    quotes: dict[str, dict[str, dict[str, Any]]] = {}
    cash = 0.0
    buy_cost = 0.0
    fees = 0.0
    buy_shares = 0.0
    fills = 0
    merge_shares = 0.0
    merge_cash = 0.0
    conversion_count = 0
    conversion_cash = 0.0
    traded_conditions: set[str] = set()
    fill_details = []
    merge_details = []
    conversion_details = []
    quote_updates = 0
    initial_quote = 0
    peak_capital = 0.0
    quote_id = 1

    for ts, kind_order, _seq, cond, kind, row in timeline:
        if kind == 'book':
            cfg = configs.get(cond)
            if cfg is None:
                continue
            quotes[cond] = _inventory_quotes(
                row, target_size=cfg['target_size'],
                yes_inventory=float(yes.get(cond, 0.0)),
                no_inventory=float(no.get(cond, 0.0)),
                quote_id=quote_id)
            quote_id += 1
            quote_updates += 1
            if quotes[cond]:
                initial_quote += 1
            continue

        trade = row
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
        quote = quotes.get(cond, {}).get(quote_side)
        if not quote or float(quote['remaining']) <= EPS:
            continue
        if side_of_print == 'SELL':
            eligible = price <= float(quote['price']) + EPS
        else:
            eligible = price >= 1.0 - float(quote['price']) - EPS
        if not eligible:
            continue
        fill_size = min(float(quote['remaining']),
                        float(size) * float(fill_fraction))
        if fill_size <= EPS:
            continue
        fill_price = float(quote['price'])
        cost = fill_size * fill_price
        fee = fill_size * float(fee_per_share)
        cash -= cost + fee
        buy_cost += cost
        fees += fee
        buy_shares += fill_size
        fills += 1
        traded_conditions.add(cond)
        spent_by_cond[cond] += cost + fee
        (yes if quote_side == 'yes' else no)[cond] += fill_size
        quote['remaining'] = float(quote['remaining']) - fill_size
        fill_details.append({
            'event': event, 'cond': cond, 'side': quote_side,
            'ts': ts, 'price': fill_price, 'size': fill_size,
            'print_price': price, 'print_side': side_of_print,
            'print_leg': leg,
            'channel': 'direct' if side_of_print == 'SELL' else 'complement',
            'quote_id': int(quote['quote_id']),
        })

        state = {'yes': yes, 'no': no}
        for _ in range(int(max_inventory_loops)):
            merge = tas.select_merge(state, min_size=1.0)
            if merge is not None:
                merged = float(merge['size'])
                merge_cond = str(merge['condition'])
                yes[merge_cond] -= merged
                no[merge_cond] -= merged
                cash += merged
                merge_cash += merged
                merge_shares += merged
                merge_details.append({
                    'event': event, 'cond': merge_cond, 'ts': ts,
                    'size': merged,
                })
                peak_capital = max(peak_capital, max(0.0, -cash))
                continue
            conversion = tas.select_conversion(state, markets)
            if (conversion is not None
                    and float(conversion.get('mergeable_shares') or 0.0) > EPS
                    and float(conversion.get('amount') or 0.0) >= float(min_conversion_amount)):
                bits = tuple(conversion['bits'])
                amount = float(conversion['amount'])
                tas.apply_action(state, conversion, markets)
                proceeds = (len(bits) - 1) * amount
                cash += proceeds
                conversion_cash += proceeds
                conversion_count += 1
                conversion_details.append({
                    'event': event, 'bits': bits, 'amount': amount,
                    'ts': ts, 'proceeds': proceeds,
                })
                peak_capital = max(peak_capital, max(0.0, -cash))
                continue
            break
        peak_capital = max(peak_capital, max(0.0, -cash))

    payout = 0.0
    unresolved_shares = 0.0
    unresolved_max_payout = 0.0
    unresolved_cost = 0.0
    resolved_conditions = 0
    settlement_conditions = 0
    for cond in sorted(set(yes) | set(no)):
        y = max(0.0, float(yes.get(cond, 0.0)))
        n = max(0.0, float(no.get(cond, 0.0)))
        if y <= EPS and n <= EPS:
            continue
        settlement_conditions += 1
        outcome = None if outcomes is None else outcomes.get(cond)
        if outcome is None:
            unresolved_shares += y + n
            unresolved_max_payout += max(y, n)
            unresolved_cost += float(spent_by_cond.get(cond, 0.0))
        else:
            resolved_conditions += 1
            payout += y if outcome else n
    net_worst = cash + payout
    net_best = net_worst + unresolved_max_payout
    return {
        'event': event,
        'fills': fills,
        'fill_events': fills,
        'buy_shares': buy_shares,
        'buy_cost': buy_cost,
        'fees': fees,
        'merge_shares': merge_shares,
        'merge_cash': merge_cash,
        'conversion_count': conversion_count,
        'conversion_cash': conversion_cash,
        'traded_conditions': len(traded_conditions),
        'settlement_conditions': settlement_conditions,
        'resolved_conditions': resolved_conditions,
        'coverage': (resolved_conditions / settlement_conditions
                     if settlement_conditions else None),
        'residual_yes_shares': sum(max(0.0, float(v)) for v in yes.values()),
        'residual_no_shares': sum(max(0.0, float(v)) for v in no.values()),
        'unresolved_shares': unresolved_shares,
        'unresolved_cost': unresolved_cost,
        'net_worst': net_worst,
        'net_best': net_best,
        'peak_capital': peak_capital,
        'quote_updates': quote_updates,
        'initial_quote_events': initial_quote,
        'fills_detail': fill_details,
        'merges': merge_details,
        'conversions': conversion_details,
    }


def _render_markdown(result: dict[str, Any]) -> str:
    s = result['summary']
    def pct(value: Any) -> str:
        return '—' if value is None else f'{100.0 * float(value):.2f}%'
    def money(value: Any) -> str:
        return '—' if value is None else f'{float(value):,.2f}'
    lines = [
        '# Stage H — Inventory-Aware Dynamic Quote Replay',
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
        delay_seconds: float = 30.0, fill_fraction: float = 0.25,
        max_wait: float = 28800.0, max_book_age: float = 300.0,
        fee_per_share: float = 0.0,
        min_conversion_amount: float = 0.01) -> dict[str, Any]:
    import fill_model as fm

    source = tfc.load_target_buy_requests(
        activity_paths, ledger_path, start_date=start_date, end_date=end_date,
        delay_seconds=delay_seconds)
    source = tfc._first_buy_only(source)
    windows = {}
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    markets_by_event: dict[str, list[dict[str, Any]]] = {}
    for request in source:
        cond = str(request.get('cond') or '').lower()
        start_ts = float(request['exec_ts'])
        end_ts = start_ts + float(max_wait)
        windows[cond] = (start_ts, end_ts)
        request['cond'] = cond
        request['end_ts'] = end_ts
        by_event[str(request['event'])].append(request)
        markets_by_event[str(request['event'])] = request['markets']

    asset_map = fm.asset_map(tuple(str(path) for path in universe_paths), strict=True)
    books_by_cond, book_rows_total = tdm.load_book_rows(
        books_path, empty_books_path, windows, max_age=max_book_age)
    prints_by_cond, print_rows_total = tdm.load_print_rows(
        prints_paths, asset_map, windows)
    outcomes = tfc.load_outcomes(settled_path)

    any_book_count = 0
    initial_book_count = 0
    for request in source:
        cond = str(request['cond']).lower()
        start_ts, end_ts = windows[cond]
        rows = books_by_cond.get(cond, [])
        if tdm._latest_initial_book(rows, start_ts, max_book_age) is not None:
            initial_book_count += 1
        if any(start_ts - EPS <= float(row['ts']) <= end_ts + EPS
               for row in rows):
            any_book_count += 1

    results = []
    for event in sorted(by_event):
        results.append(simulate_inventory_event(
            event, by_event[event], markets_by_event[event],
            books_by_cond, prints_by_cond, outcomes,
            fill_fraction=fill_fraction, max_book_age=max_book_age,
            fee_per_share=fee_per_share,
            min_conversion_amount=min_conversion_amount))

    summary = tfc.aggregate(results)
    filled_conditions = {
        str(fill['cond']) for result in results for fill in result['fills_detail']}
    source_conditions = len(source)
    quote_updates = sum(int(result.get('quote_updates') or 0) for result in results)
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
        'inventory_aware': True,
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
        'kind': 'target_inventory_aware_dynamic_quote_replay_v1',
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
            'mode': 'inventory_aware_dynamic_maker',
            'delay_seconds': float(delay_seconds),
            'fill_fraction': float(fill_fraction),
            'max_wait_seconds': float(max_wait),
            'max_book_age_seconds': float(max_book_age),
            'quote_source': 'current_best_bid_two_sided',
            'quote_refresh': 'every_book_update',
            'quote_size': 'one_target_first_size_lot_per_side',
            'inventory_feedback': True,
            'fee_per_share': float(fee_per_share),
            'min_conversion_amount': float(min_conversion_amount),
            'inventory_rules': 'Stage C MERGE/CONVERSION rules',
        },
        'summary': summary,
        'events': results,
        'limitations': [
            'Selected conditions, first-entry times, and first sizes are target-oracle inputs.',
            'The observed first side is ignored; first-side determination is treated as a fill outcome.',
            'The one-lot-per-side cap is a research risk rule, not proven target behavior.',
            'Quotes refresh on public book snapshots, not account-level cancel/replace events.',
            'Public prints do not identify queue position or account-confirmed fills.',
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
    parser.add_argument('--fill-fraction', type=float, default=0.25)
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
        delay_seconds=args.delay_seconds, fill_fraction=args.fill_fraction,
        max_wait=args.max_wait, max_book_age=args.max_book_age,
        fee_per_share=args.fee_per_share,
        min_conversion_amount=args.min_conversion_amount)
    print(json.dumps(result['summary'], indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
