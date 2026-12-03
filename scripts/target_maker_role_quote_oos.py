#!/usr/bin/env python3
"""Maker-only target-price passive quote attribution.

The target has two distinct execution branches: passive maker orders (mostly
fixed 5 shares at/below bid) and aggressive taker orders (variable size,
at/above ask).  This audit applies one fixed passive quote protocol to each
corrected role group, without mixing taker signals into the maker branch.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fill_model as fm
import target_fill_copy_backtest as tfc
import target_first_buy_copy_oos as fb

TARGET = fb.TARGET_WALLET


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def true_first_buys(
    activity_paths: Iterable[str | Path],
    *,
    start_date: str,
    end_date: str,
    history_start_date: str,
) -> list[dict[str, Any]]:
    """Return the earliest observed BUY per condition, then window-filter it."""
    buys = fb.collect_target_buys(
        activity_paths, start_date=history_start_date, end_date=end_date)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = collections.defaultdict(list)
    for row in buys:
        grouped[(str(row.get('event') or ''), str(row.get('cond') or '').lower())].append(row)
    signal_start, signal_end = fb._signal_window(start_date, end_date)
    out = []
    for rows in grouped.values():
        rows.sort(key=lambda row: (
            int(row.get('signal_ts') or 0), str(row.get('tx') or '')))
        first = rows[0]
        if signal_start <= float(first['signal_ts']) < signal_end:
            out.append(first)
    out.sort(key=lambda row: (
        int(row.get('signal_ts') or 0), str(row.get('event') or ''),
        str(row.get('cond') or '')))
    return out


def role_groups(
    rows: Iterable[dict[str, Any]],
    role_map: dict[str, str],
) -> dict[str, list[dict[str, Any]]]:
    rows = [dict(row) for row in rows]
    out = {name: [] for name in ('all', 'maker', 'taker', 'both', 'missing')}
    for row in rows:
        role = role_map.get(str(row.get('tx') or '').lower(), 'missing')
        out['all'].append(row)
        if role in out:
            out[role].append(row)
        else:
            out['missing'].append(row)
    return out


def _summary_verdict(summary: dict[str, Any], requests: int) -> str:
    coverage = summary.get('coverage')
    request_coverage = summary.get('request_coverage')
    if (coverage is None or coverage < 0.95
            or request_coverage is None or request_coverage < 0.50):
        return 'DATA_BLOCKED'
    if summary.get('net_worst', 0.0) <= 0:
        return 'REJECTED'
    ci = summary.get('bootstrap_95_net')
    if ci is None or ci[0] <= 0:
        return 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'
    return 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'


def evaluate_group(
    rows: list[dict[str, Any]],
    *,
    markets_by_event: dict[str, list[dict[str, Any]]],
    books_path: str | Path,
    empty_books_path: str | Path,
    prints: list[dict[str, Any]],
    asset_map: dict[str, tuple[str, str]],
    outcomes: dict[str, bool],
    delay_seconds: float,
    fill_fraction: float,
    max_wait: float,
    max_book_age: float,
    select_only: bool = False,
) -> dict[str, Any]:
    requests = fb.attach_markets(
        rows, markets_by_event, delay_seconds=delay_seconds)
    requests = tfc.load_book_at_requests(
        requests, books_path, empty_books_path, max_age=max_book_age,
        selection='first_after', max_wait=max_wait)
    for request in requests:
        request['quote_price'] = request.get('signal_price')
    matched = tfc.match_maker_fills(
        requests, prints, asset_map, fill_fraction=fill_fraction,
        max_wait=max_wait, extra_ticks=0.0)
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for request in matched:
        by_event[str(request.get('event') or '')].append(request)
    results = []
    for event in sorted(by_event):
        results.append(tfc.simulate_event(
            event, by_event[event], markets_by_event.get(event, []), outcomes,
            copy_fraction=1.0, extra_ticks=0.0, fee_per_share=0.0,
            min_conversion_amount=0.01, max_slippage=None,
            require_precomputed_fill=True,
            merge_threshold=float('inf') if select_only else 1.0,
            max_inventory_loops=0 if select_only else 20))
    summary = tfc.aggregate(results)
    matched_requests = sum(row.get('book') is not None for row in requests)
    summary['requests'] = len(requests)
    summary['matched_requests'] = matched_requests
    summary['request_coverage'] = (
        matched_requests / len(requests) if requests else None)
    summary['filled_requests'] = summary.get('fills', 0)
    summary['fill_request_coverage'] = (
        summary.get('fills', 0) / len(requests) if requests else None)
    summary['verdict'] = _summary_verdict(summary, len(requests))
    return {'summary': summary, 'events': results}


def run(
    *,
    activity_paths: list[str | Path],
    role_audit_path: str | Path,
    books_path: str | Path,
    empty_books_path: str | Path,
    settled_path: str | Path,
    universe_paths: list[str | Path],
    universe_hist: str | Path,
    prints_paths: list[str | Path],
    start_date: str,
    end_date: str,
    history_start_date: str,
    output_dir: str | Path,
    delay_seconds: float = 30.0,
    fill_fraction: float = 0.25,
    max_wait: float = 300.0,
    max_book_age: float = 300.0,
) -> dict[str, Any]:
    signals = true_first_buys(
        activity_paths, start_date=start_date, end_date=end_date,
        history_start_date=history_start_date)
    role_map = fb.load_role_map(role_audit_path)
    groups = role_groups(signals, role_map)
    wanted = {str(row.get('event') or '') for row in signals}
    markets_by_event = fb.load_markets(
        universe_paths, universe_hist, wanted_events=wanted)
    asset_map = fm.asset_map([*universe_paths, universe_hist], strict=True)
    wanted_conditions = {
        str(row.get('cond') or '').lower() for row in signals
        if row.get('cond')
    }
    wanted_assets = {
        asset for asset, (cond, _leg) in asset_map.items()
        if str(cond).lower() in wanted_conditions
    }
    signal_ts = [float(row['signal_ts']) for row in signals]
    print_start = min(signal_ts) + float(delay_seconds) if signal_ts else None
    print_end = (max(signal_ts) + float(delay_seconds) + float(max_wait)
                 if signal_ts else None)
    prints = fm.load_prints(
        *prints_paths, amap=asset_map, strict=True, wanted_assets=wanted_assets,
        start_ts=print_start, end_ts=print_end)
    outcomes = tfc.load_outcomes(settled_path)
    scenarios = {}
    for name in ('all', 'maker', 'taker', 'both', 'missing'):
        if groups[name]:
            scenarios[name] = evaluate_group(
                groups[name],
                markets_by_event=markets_by_event,
                books_path=books_path,
                empty_books_path=empty_books_path,
                prints=prints,
                asset_map=asset_map,
                outcomes=outcomes,
                delay_seconds=delay_seconds,
                fill_fraction=fill_fraction,
                max_wait=max_wait,
                max_book_age=max_book_age,
            )
    select_only_scenarios = {}
    for name in ('all', 'maker', 'taker', 'both', 'missing'):
        if groups[name]:
            select_only_scenarios[name] = evaluate_group(
                groups[name],
                markets_by_event=markets_by_event,
                books_path=books_path,
                empty_books_path=empty_books_path,
                prints=prints,
                asset_map=asset_map,
                outcomes=outcomes,
                delay_seconds=delay_seconds,
                fill_fraction=fill_fraction,
                max_wait=max_wait,
                max_book_age=max_book_age,
                select_only=True,
            )
    result = {
        'kind': 'target_maker_role_quote_oos_v1',
        'status': 'POST_HOC_ROLE_ATTRIBUTION',
        'production': 'NO-GO',
        'sample': {
            'start_date': start_date,
            'end_date': end_date,
            'history_start_date': history_start_date,
            'activity_paths': [str(path) for path in activity_paths],
            'role_audit_path': str(role_audit_path),
            'role_audit_sha256': _sha256(role_audit_path),
            'books_path': str(books_path),
            'empty_books_path': str(empty_books_path),
            'settled_path': str(settled_path),
            'universe_paths': [str(path) for path in universe_paths],
            'universe_hist': str(universe_hist),
            'prints_paths': [str(path) for path in prints_paths],
        },
        'protocol': {
            'delay_seconds': float(delay_seconds),
            'fill_fraction': float(fill_fraction),
            'max_wait_seconds': float(max_wait),
            'max_book_age_seconds': float(max_book_age),
            'quote_price': 'target observed fill price',
            'quote_size': 'target observed fill size',
            'inventory_rules': 'Stage C MERGE/CONVERSION rules',
            'fees': 0.0,
            'role_filter': 'corrected per-transaction roles',
        },
        'signals': {
            'total': len(signals),
            'groups': {name: len(rows) for name, rows in groups.items()},
        },
        'scenarios': scenarios,
        'select_only_scenarios': select_only_scenarios,
        'limitations': [
            'This is a role-attribution counterfactual, not a live strategy.',
            'The quote is placed only after a target fill signal plus the frozen 30s delay.',
            'Public prints do not reveal queue position, cancellation, or hidden liquidity.',
            'MERGE/CONVERSION are inventory operations, not independent alpha.',
        ],
    }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    lines = [
        '# Target Maker Role Quote — Post-Hoc Attribution',
        '',
        f"- sample: {start_date}..{end_date}",
        f"- delay: {delay_seconds:.0f}s",
        f"- quote: target price, target size",
        f"- fill capture: {fill_fraction:.0%}, max wait {max_wait:.0f}s",
        f"- production: **NO-GO**",
        '',
        '| scenario | signals | requests | book coverage | fills | shares | net | unit | CI95 net | verdict |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---|---|',
    ]
    for label, blocks in (('inventory', scenarios), ('select-only', select_only_scenarios)):
        for name, block in blocks.items():
            s = block['summary']
            lines.append(
                f"| {name} ({label}) | {len(groups[name])} | {s['requests']} | "
                f"{(s.get('request_coverage') or 0):.1%} | {s.get('fills', 0)} | "
                f"{float(s.get('buy_shares') or 0):.2f} | "
                f"{float(s.get('net_worst') or 0):+.2f} | "
                f"{float(s.get('unit_edge') or 0) * 100:+.2f}c | "
                f"{s.get('bootstrap_95_net')} | {s.get('verdict')} |")
    lines += [
        '',
        'The maker-only scenario is the only one that matches the target\'s',
        'passive 5-share branch. Taker-only and all-signal scenarios are controls.',
        '',
        'This audit does not submit orders or change the NO-GO status.',
    ]
    (out / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity', action='append', required=True)
    ap.add_argument('--role-audit', required=True)
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--empty-books', default='data/tape/books_empty.jsonl')
    ap.add_argument('--settled', required=True)
    ap.add_argument('--universe', action='append', required=True)
    ap.add_argument('--universe-hist', default='data/tape/universe_hist.jsonl')
    ap.add_argument('--prints', action='append', required=True)
    ap.add_argument('--start-date', required=True)
    ap.add_argument('--end-date', required=True)
    ap.add_argument('--history-start-date', default='2026-05-01')
    ap.add_argument('--output-dir', required=True)
    ap.add_argument('--delay-seconds', type=float, default=30.0)
    ap.add_argument('--fill-fraction', type=float, default=0.25)
    ap.add_argument('--max-wait', type=float, default=300.0)
    ap.add_argument('--max-book-age', type=float, default=300.0)
    args = ap.parse_args()
    result = run(
        activity_paths=args.activity,
        role_audit_path=args.role_audit,
        books_path=args.books,
        empty_books_path=args.empty_books,
        settled_path=args.settled,
        universe_paths=args.universe,
        universe_hist=args.universe_hist,
        prints_paths=args.prints,
        start_date=args.start_date,
        end_date=args.end_date,
        history_start_date=args.history_start_date,
        output_dir=args.output_dir,
        delay_seconds=args.delay_seconds,
        fill_fraction=args.fill_fraction,
        max_wait=args.max_wait,
        max_book_age=args.max_book_age,
    )
    print(json.dumps(result['signals'], indent=2, sort_keys=True))
    for name, block in result['scenarios'].items():
        s = block['summary']
        print(name, json.dumps({k: s.get(k) for k in (
            'fills', 'buy_shares', 'net_worst', 'unit_edge',
            'request_coverage', 'bootstrap_95_net', 'verdict')},
            sort_keys=True))


if __name__ == '__main__':
    main()
