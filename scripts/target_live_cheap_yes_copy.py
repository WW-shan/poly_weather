#!/usr/bin/env python3
"""Backtest a live-observable cheap-YES target-buy copy.

The signal uses only fields available in the public target activity feed:
target wallet, BUY side, YES outcome, observed fill price, observed size, and
timestamp. It deliberately does not require on-chain maker/taker role or prior
maker history, because those are not available at live decision time.

The behavioral size floor is above the target's fixed 5-share maker core. This
is a structural discriminator recovered by Stage R, not a price/outcome gate.
The copied request keeps the target's observed signal size and is filled only
when the current book remains within the frozen 1c adverse-slippage budget.
"""
from __future__ import annotations

import argparse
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

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
KIND = 'target_live_cheap_yes_copy_v1'
EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _utc_date(ts: float) -> str:
    return dt.datetime.fromtimestamp(float(ts), dt.timezone.utc).date().isoformat()


def collect_live_cheap_yes_buys(
    activity_paths: Iterable[str | Path],
    *,
    start_ts: float,
    end_ts: float,
    max_price: float = .30,
    min_size_exclusive: float = 5.0,
    wallet: str = TARGET_WALLET,
    stats: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Collect unique target BUY fills visible in the public activity feed."""
    start_ts = float(start_ts)
    end_ts = float(end_ts)
    max_price = float(max_price)
    min_size_exclusive = float(min_size_exclusive)
    if not (0 < max_price < 1):
        raise ValueError('max_price must be in (0, 1)')
    if not math.isfinite(min_size_exclusive) or min_size_exclusive < 0:
        raise ValueError('min_size_exclusive must be finite and non-negative')
    if end_ts < start_ts:
        raise ValueError('end_ts must be >= start_ts')
    wallet = str(wallet).lower()
    counts = collections.Counter()
    seen: set[tuple[Any, ...]] = set()
    out: list[dict[str, Any]] = []
    for raw_path in sorted({Path(p) for p in activity_paths}):
        if not raw_path.is_file():
            continue
        with raw_path.open(encoding='utf-8') as handle:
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
                if str(row.get('proxyWallet') or '').lower() != wallet:
                    continue
                if str(row.get('type') or '').upper() != 'TRADE':
                    continue
                if str(row.get('side') or '').upper() != 'BUY':
                    continue
                counts['target_buys'] += 1
                if str(row.get('outcome') or '').lower() != 'yes':
                    continue
                price = _finite(row.get('price'))
                size = _finite(row.get('size'))
                ts = _finite(row.get('timestamp'))
                if price is None or size is None or ts is None:
                    counts['invalid_numeric'] += 1
                    continue
                if not (0.0 < price < max_price):
                    continue
                counts['cheap_yes'] += 1
                if size <= min_size_exclusive + EPS:
                    continue
                counts['above_maker_core'] += 1
                if ts < start_ts - EPS or ts > end_ts + EPS:
                    continue
                counts['in_window'] += 1
                event = str(row.get('eventSlug') or row.get('event') or '')
                cond = str(row.get('conditionId') or '').lower()
                tx = str(row.get('transactionHash') or '')
                asset = str(row.get('asset') or '')
                if not event or not cond or not tx or not asset:
                    counts['missing_identity'] += 1
                    continue
                key = (tx, cond, int(ts), 'yes', price, size)
                if key in seen:
                    counts['duplicate'] += 1
                    continue
                seen.add(key)
                out.append({
                    'event': event,
                    'cond': cond,
                    'asset': asset,
                    'side': 'yes',
                    'signal_price': price,
                    'signal_ts': ts,
                    'target_size': size,
                    'tx': tx,
                    'signal_date': _utc_date(ts),
                })
    out.sort(key=lambda row: (
        row['signal_ts'], row['event'], row['cond'], row['tx'], row['target_size']))
    counts['selected'] = len(out)
    if stats is not None:
        stats.clear()
        stats.update(dict(counts))
    return out


def attach_markets(
    signals: Iterable[dict[str, Any]],
    markets_by_event: dict[str, list[dict[str, Any]]],
    *,
    delay_seconds: float = 30.0,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Attach the causal event ladder and execution timestamp to each signal."""
    delay_seconds = float(delay_seconds)
    if not math.isfinite(delay_seconds) or delay_seconds < 0:
        raise ValueError('delay_seconds must be finite and non-negative')
    out: list[dict[str, Any]] = []
    skipped = collections.Counter()
    for raw in signals:
        row = dict(raw)
        markets = markets_by_event.get(str(row.get('event') or ''))
        if not markets:
            skipped['no_event_markets'] += 1
            continue
        row['exec_ts'] = float(row['signal_ts']) + delay_seconds
        row['markets'] = markets
        out.append(row)
    out.sort(key=lambda row: (
        row['exec_ts'], row['event'], row['cond'], row['tx']))
    return out, dict(skipped)


def verdict(summary: dict[str, Any]) -> str:
    """Apply only the existing data-quality and economic gates."""
    coverage = _finite(summary.get('coverage'))
    request_coverage = _finite(summary.get('request_coverage'))
    fills = int(summary.get('fills') or 0)
    net = _finite(summary.get('net_worst'))
    if coverage is None or coverage < .95:
        return 'DATA_BLOCKED'
    if request_coverage is None or request_coverage < .50:
        return 'DATA_BLOCKED'
    if fills < 100:
        return 'DATA_BLOCKED'
    if net is None or net <= 0:
        return 'REJECTED'
    ci = summary.get('bootstrap_95_net')
    if (isinstance(ci, list) and len(ci) == 2
            and ci[0] is not None and float(ci[0]) > 0):
        return 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'
    return 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'


def evaluate(
    requests: Iterable[dict[str, Any]],
    *,
    markets_by_event: dict[str, list[dict[str, Any]]],
    outcomes: dict[str, bool],
    books_path: str | Path,
    empty_books_path: str | Path,
    extra_ticks: float = 1.0,
    max_slippage: float | None = .01,
    max_book_wait: float = 300.0,
    max_book_age: float = 300.0,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Attach the first causal book and replay select-only to settlement."""
    rows = tfc.load_book_at_requests(
        requests, books_path, empty_books_path, max_age=float(max_book_age),
        selection='first_after', max_wait=float(max_book_wait))
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        by_event[str(row['event'])].append(row)
    events: list[dict[str, Any]] = []
    for event in sorted(by_event):
        events.append(tfc.simulate_event(
            event, by_event[event], markets_by_event[event], outcomes,
            copy_fraction=1.0, extra_ticks=float(extra_ticks),
            fee_per_share=0.0, min_conversion_amount=.01,
            max_slippage=max_slippage, merge_threshold=float('inf'),
            max_inventory_loops=0))
    summary = tfc.aggregate(events)
    matched = sum(row.get('book') is not None for row in rows)
    summary['requests'] = len(rows)
    summary['matched_requests'] = matched
    summary['request_coverage'] = matched / len(rows) if rows else None
    summary['filled_requests'] = int(summary.get('fills') or 0)
    summary['fill_request_coverage'] = (
        summary['filled_requests'] / len(rows) if rows else None)
    summary['select_only'] = True
    summary['fee_per_share'] = 0.0
    summary['verdict'] = verdict(summary)
    return summary, events, rows


def run(
    *,
    activity_paths: Iterable[str | Path],
    universe_paths: Iterable[str | Path],
    universe_hist: str | Path | None,
    books_path: str | Path,
    empty_books_path: str | Path,
    outcomes_path: str | Path,
    start_ts: float,
    end_ts: float,
    output_dir: str | Path,
    max_price: float = .30,
    min_size_exclusive: float = 5.0,
    delay_seconds: float = 30.0,
    max_book_wait: float = 300.0,
    max_book_age: float = 300.0,
    extra_ticks: float = 1.0,
    max_slippage: float | None = .01,
) -> dict[str, Any]:
    activity_paths = list(map(str, activity_paths))
    universe_paths = list(map(str, universe_paths))
    signal_stats: dict[str, int] = {}
    signals = collect_live_cheap_yes_buys(
        activity_paths, start_ts=start_ts, end_ts=end_ts,
        max_price=max_price, min_size_exclusive=min_size_exclusive,
        stats=signal_stats)
    wanted_events = {row['event'] for row in signals}
    markets_by_event = fb.load_markets(
        universe_paths, universe_hist, wanted_events=wanted_events)
    requests, market_skips = attach_markets(
        signals, markets_by_event, delay_seconds=delay_seconds)
    outcomes = tfc.load_outcomes(outcomes_path)
    summary, events, attached = evaluate(
        requests, markets_by_event=markets_by_event, outcomes=outcomes,
        books_path=books_path, empty_books_path=empty_books_path,
        extra_ticks=extra_ticks, max_slippage=max_slippage,
        max_book_wait=max_book_wait, max_book_age=max_book_age)
    selected = len(signals)
    summary['signals_selected'] = selected
    summary['signals_with_markets'] = len(requests)
    summary['matched_requests'] = sum(row.get('book') is not None for row in attached)
    summary['request_coverage'] = (
        summary['matched_requests'] / selected if selected else None)
    summary['fill_request_coverage'] = (
        summary['filled_requests'] / selected if selected else None)
    summary['verdict'] = verdict(summary)
    result = {
        'kind': KIND,
        'status': 'EXPLORATORY_NOT_PREREGISTERED',
        'production': 'NO-GO',
        'target': TARGET_WALLET,
        'sample': {
            'start_ts': float(start_ts),
            'end_ts': float(end_ts),
            'start_utc': dt.datetime.fromtimestamp(
                float(start_ts), dt.timezone.utc).isoformat(),
            'end_utc': dt.datetime.fromtimestamp(
                float(end_ts), dt.timezone.utc).isoformat(),
            'activity_paths': activity_paths,
            'universe_paths': universe_paths,
            'universe_hist': None if universe_hist is None else str(universe_hist),
            'books_path': str(books_path),
            'empty_books_path': str(empty_books_path),
            'outcomes_path': str(outcomes_path),
        },
        'protocol': {
            'signal': 'public target BUY fill, YES, price below max, size above maker core',
            'max_price_exclusive': float(max_price),
            'min_size_exclusive': float(min_size_exclusive),
            'target_size': 'observed target signal size',
            'role_filter': None,
            'freshness_filter': None,
            'delay_seconds': float(delay_seconds),
            'book_selection': 'first_after',
            'max_book_wait_seconds': float(max_book_wait),
            'max_book_age_seconds': float(max_book_age),
            'execution': 'visible ask + extra ticks, capped by displayed depth',
            'extra_ticks': float(extra_ticks),
            'max_slippage': None if max_slippage is None else float(max_slippage),
            'inventory': 'select-only; no MERGE or CONVERSION',
        },
        'signals': signal_stats,
        'market_skips': market_skips,
        'summary': summary,
        'events': events,
        'limitations': [
            'Public activity detection is delayed and does not reveal queue position.',
            'The target size is an observed fill size, not proof of original order size.',
            'The rule uses a behavior-derived size floor above the fixed 5-share maker core.',
            'Unresolved positions are zero payout in net-worst and full payout in net-best.',
            'No MERGE or CONVERSION is applied in the copy scenario.',
        ],
    }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    with (out / 'selected_signals.jsonl').open('w', encoding='utf-8') as handle:
        for row in attached:
            compact = {key: value for key, value in row.items() if key != 'markets'}
            handle.write(json.dumps(compact, sort_keys=True) + '\n')
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    lines = [
        '# Live-Observable Cheap-YES Target-Buy Copy', '',
        f"- **Status:** `{result['status']}`", '- **Production:** **NO-GO**',
        f"- **Signals / requests / fills:** {selected:,} / {len(requests):,} / {summary['fills']:,}",
        f"- **BUY shares:** {summary['buy_shares']:,.4f}",
        f"- **Net worst:** ${summary['net_worst']:+,.4f}",
        f"- **Unit edge:** {summary['unit_edge'] * 100:+.4f}c",
        f"- **Settlement coverage:** {summary['coverage']}",
        f"- **Request coverage:** {summary['request_coverage']}",
        f"- **Event CI95:** {summary['bootstrap_95_net']}",
        f"- **Verdict:** **{summary['verdict']}**", '',
    ]
    (out / 'SUMMARY.md').write_text('\n'.join(lines), encoding='utf-8')
    return result


def _parse_utc(text: str) -> float:
    value = text.strip()
    if value.endswith('Z'):
        value = value[:-1] + '+00:00'
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc).timestamp()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activity', action='append', required=True)
    parser.add_argument('--universe', action='append', required=True)
    parser.add_argument('--universe-hist', default=None)
    parser.add_argument('--books', default='data/tape/books.jsonl')
    parser.add_argument('--empty-books', default='data/tape/books_empty.jsonl')
    parser.add_argument('--outcomes', required=True)
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--max-price', type=float, default=.30)
    parser.add_argument('--min-size-exclusive', type=float, default=5.0)
    parser.add_argument('--delay-seconds', type=float, default=30.0)
    parser.add_argument('--max-book-wait', type=float, default=300.0)
    parser.add_argument('--max-book-age', type=float, default=300.0)
    parser.add_argument('--extra-ticks', type=float, default=1.0)
    parser.add_argument('--max-slippage', type=float, default=.01)
    args = parser.parse_args(argv)
    run(
        activity_paths=args.activity,
        universe_paths=args.universe,
        universe_hist=args.universe_hist,
        books_path=args.books,
        empty_books_path=args.empty_books,
        outcomes_path=args.outcomes,
        start_ts=_parse_utc(args.start),
        end_ts=_parse_utc(args.end),
        output_dir=args.output_dir,
        max_price=args.max_price,
        min_size_exclusive=args.min_size_exclusive,
        delay_seconds=args.delay_seconds,
        max_book_wait=args.max_book_wait,
        max_book_age=args.max_book_age,
        extra_ticks=args.extra_ticks,
        max_slippage=args.max_slippage,
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
