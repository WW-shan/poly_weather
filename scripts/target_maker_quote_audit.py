#!/usr/bin/env python3
"""Audit where target BUY fills sit relative to observed order-book quotes.

The target address is overwhelmingly a maker when its first BUY in a condition
is filled.  A copied taker order therefore cannot reproduce that fill.  This
script measures the target's observed fill price against causal pre-fill and
post-fill book snapshots, stratified by side, price bucket, and on-chain role.

This is a descriptive execution audit.  It does not estimate PnL and does not
claim that the target's original order-placement time is observable.
"""
from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_fill_copy_backtest as bt
import target_first_buy_copy_oos as fb

DEFAULT_ACTIVITY = (
    'data/research/target_live_activity_2026-10-26_11-04/*.jsonl')
DEFAULT_BOOKS = 'data/tape/books.jsonl'
DEFAULT_EMPTY_BOOKS = 'data/tape/books_empty.jsonl'
DEFAULT_UNIVERSE = ('data/tape/universe.json', 'data/tape/universe_old.json')
DEFAULT_UNIVERSE_HIST = 'data/tape/universe_hist.jsonl'
DEFAULT_ROLE_AUDIT = (
    'data/research/target_behavior_replication_2026-11-04/'
    'order_role_audit_2026-11-05/first_buy_all_complete2.json')
EPS = 1e-9
QUOTE_TOL = 1e-6
CLASSIFICATIONS = (
    'below_bid',
    'at_bid',
    'inside_spread',
    'at_ask',
    'above_ask',
    'locked_book',
    'invalid_book',
    'missing_quote',
    'missing_book',
    'invalid_price',
    'invalid_side',
)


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
        for match in sorted(glob.glob(str(pattern))):
            path = Path(match)
            if path.is_file() and path.resolve() not in seen:
                seen.add(path.resolve())
                out.append(path)
    return out


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _quantiles(values: Iterable[float]) -> dict[str, float | None] | None:
    clean = sorted(float(v) for v in values if v is not None and math.isfinite(float(v)))
    if not clean:
        return None
    return {
        'count': len(clean),
        'p50': bt._pct(clean, .50),
        'p90': bt._pct(clean, .90),
        'p95': bt._pct(clean, .95),
        'max': clean[-1],
    }


def classify_quote(price: Any, book: Any, side: str) -> dict[str, Any]:
    """Classify a BUY fill price against the same-side best bid/ask."""
    raw_price = _finite(price)
    side = str(side or '').lower()
    side = side if side in {'yes', 'no'} else None
    if raw_price is None or raw_price <= 0 or raw_price >= 1:
        return {'classification': 'invalid_price', 'present': False}
    if side is None:
        return {'classification': 'invalid_side', 'present': False}
    if not isinstance(book, dict):
        return {'classification': 'missing_book', 'present': False}
    bid = _finite(book.get(f'{side}_bid'))
    ask = _finite(book.get(f'{side}_ask'))
    if bid is None or ask is None or bid <= 0 or ask <= 0:
        return {'classification': 'missing_quote', 'present': False}
    bid_size = _finite(book.get(f'{side}_bid_sz'))
    ask_size = _finite(book.get(f'{side}_ask_sz'))
    tick = _finite(book.get('tick'))
    tick_source = 'book'
    if tick is None or tick <= 0:
        tick = 0.001
        tick_source = 'default_0.001'
    base = {
        'bid': bid,
        'ask': ask,
        'bid_size': bid_size,
        'ask_size': ask_size,
        'tick': tick,
        'tick_source': tick_source,
        'price_minus_bid_ticks': (raw_price - bid) / tick,
        'ask_minus_price_ticks': (ask - raw_price) / tick,
        'at_or_below_bid': False,
        'inside_spread': False,
        'at_or_above_ask': False,
    }
    if bid > ask + QUOTE_TOL:
        return {**base, 'classification': 'invalid_book', 'present': False}
    if abs(ask - bid) <= QUOTE_TOL:
        return {**base, 'classification': 'locked_book', 'present': False}
    if raw_price < bid - QUOTE_TOL:
        classification = 'below_bid'
    elif abs(raw_price - bid) <= QUOTE_TOL:
        classification = 'at_bid'
    elif raw_price < ask - QUOTE_TOL:
        classification = 'inside_spread'
    elif abs(raw_price - ask) <= QUOTE_TOL:
        classification = 'at_ask'
    else:
        classification = 'above_ask'
    return {
        **base,
        'classification': classification,
        'present': True,
        'at_or_below_bid': classification in {'below_bid', 'at_bid'},
        'inside_spread': classification == 'inside_spread',
        'at_or_above_ask': classification in {'at_ask', 'above_ask'},
    }


def attach_books(requests: Iterable[dict[str, Any]],
                 books_path: str | Path,
                 empty_path: str | Path,
                 *, pre_max_age: float = 300.0,
                 post_max_wait: float = 300.0) -> list[dict[str, Any]]:
    """Attach the latest causal pre-fill and first causal post-fill books."""
    if float(pre_max_age) <= 0 or float(post_max_wait) <= 0:
        raise ValueError('book age/wait limits must be positive')
    rows = []
    for index, raw in enumerate(requests):
        signal_ts = _finite(raw.get('signal_ts'))
        if signal_ts is None:
            raise ValueError(f'request {index} has no signal_ts')
        row = dict(raw)
        row['_audit_index'] = index
        row['exec_ts'] = signal_ts
        rows.append(row)
    pre = bt.load_book_at_requests(
        rows, books_path, empty_path,
        max_age=float(pre_max_age), selection='latest_before')
    post = bt.load_book_at_requests(
        rows, books_path, empty_path,
        max_age=float(post_max_wait), selection='first_after',
        max_wait=float(post_max_wait))
    if len(pre) != len(rows) or len(post) != len(rows):
        raise RuntimeError('book attach result length mismatch')
    out = []
    for row, pre_row, post_row in zip(rows, pre, post):
        if row['_audit_index'] != pre_row['_audit_index'] or \
                row['_audit_index'] != post_row['_audit_index']:
            raise RuntimeError('book attach order mismatch')
        side = str(row.get('side') or '').lower()
        core = {
            key: row.get(key) for key in (
                'event', 'cond', 'asset', 'side', 'signal_price',
                'signal_ts', 'target_size', 'tx',
            )
        }
        core.update({
            'pre_book_ts': pre_row.get('book_ts'),
            'pre_book_age': pre_row.get('book_age'),
            'pre_quote': classify_quote(row.get('signal_price'), pre_row.get('book'), side),
            'post_book_ts': post_row.get('book_ts'),
            'post_book_wait': post_row.get('book_wait'),
            'post_quote': classify_quote(row.get('signal_price'), post_row.get('book'), side),
        })
        out.append(core)
    out.sort(key=lambda item: (
        float(item.get('signal_ts') or 0.0),
        str(item.get('event') or ''),
        str(item.get('cond') or ''),
        str(item.get('tx') or ''),
    ))
    return out


def load_role_map(path: str | Path | None) -> dict[str, str]:
    if not path:
        return {}
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(doc, dict):
        raise ValueError('role audit must be a JSON object')
    roles = doc.get('per_transaction_roles')
    if roles is None:
        roles = doc.get('roles')
    if not isinstance(roles, dict):
        raise ValueError('role audit has no per_transaction_roles mapping')
    return {
        str(tx).lower(): str(role).lower()
        for tx, role in roles.items()
    }


def join_roles(rows: Iterable[dict[str, Any]],
               role_map: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for raw in rows:
        row = dict(raw)
        row['role'] = role_map.get(str(row.get('tx') or '').lower(), 'missing')
        out.append(row)
    return out


def _age_bucket(value: Any) -> str:
    age = _finite(value)
    if age is None or age < 0:
        return 'missing'
    for upper, label in ((30, '00_30'), (60, '30_60'),
                         (120, '60_120'), (300, '120_300')):
        if age <= upper + EPS:
            return label
    return 'over_300'


def _price_bucket(price: Any) -> str:
    value = _finite(price)
    if value is None or value <= 0 or value >= 1:
        return 'invalid'
    edges = ((0.10, '00_10'), (0.30, '10_30'), (0.50, '30_50'),
             (0.70, '50_70'), (0.90, '70_90'), (1.01, '90_100'))
    for upper, label in edges:
        if value < upper - EPS:
            return label
    return '90_100'


def _snapshot_stats(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    quotes = [row.get(key) or {} for row in rows]
    present = [quote for quote in quotes if quote.get('present') is True]
    counts = collections.Counter(str(quote.get('classification') or 'missing_quote')
                                 for quote in quotes)
    denominator = len(present)
    classifications = {
        name: {
            'count': counts.get(name, 0),
            'share': (counts.get(name, 0) / denominator) if denominator else None,
        }
        for name in CLASSIFICATIONS
    }
    return {
        'signals': len(rows),
        'valid_quotes': denominator,
        'coverage': (denominator / len(rows)) if rows else None,
        'classifications': classifications,
        'at_or_below_bid_share': (
            sum(str(quote.get('classification') or '') in
                {'below_bid', 'at_bid'} for quote in present) / denominator
            if denominator else None),
        'inside_spread_share': (
            sum(str(quote.get('classification') or '') == 'inside_spread'
                for quote in present) / denominator
            if denominator else None),
        'at_or_above_ask_share': (
            sum(str(quote.get('classification') or '') in
                {'at_ask', 'above_ask'} for quote in present) / denominator
            if denominator else None),
        'price_minus_bid_ticks': _quantiles(
            quote.get('price_minus_bid_ticks') for quote in present),
        'ask_minus_price_ticks': _quantiles(
            quote.get('ask_minus_price_ticks') for quote in present),
    }


def _with_timing(block: dict[str, Any], timing: dict[str, Any] | None) -> dict[str, Any]:
    return {**block, 'timing_seconds': timing}


def summarize(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = [dict(row) for row in rows]
    pre_timing = _quantiles(
        row.get('pre_book_age') for row in rows
        if (row.get('pre_quote') or {}).get('present') is True)
    post_timing = _quantiles(
        row.get('post_book_wait') for row in rows
        if (row.get('post_quote') or {}).get('present') is True)
    by_role: dict[str, Any] = {}
    for role in sorted({str(row.get('role') or 'missing') for row in rows}):
        subset = [row for row in rows if str(row.get('role') or 'missing') == role]
        by_role[role] = {
            'signals': len(subset),
            'pre': _snapshot_stats(subset, 'pre_quote'),
            'post': _snapshot_stats(subset, 'post_quote'),
        }
    by_side: dict[str, Any] = {}
    for side in sorted({str(row.get('side') or 'missing') for row in rows}):
        subset = [row for row in rows if str(row.get('side') or 'missing') == side]
        by_side[side] = {
            'signals': len(subset),
            'pre': _snapshot_stats(subset, 'pre_quote'),
            'post': _snapshot_stats(subset, 'post_quote'),
        }
    by_bucket: dict[str, Any] = {}
    for bucket in ('00_10', '10_30', '30_50', '50_70', '70_90', '90_100', 'invalid'):
        subset = [row for row in rows if _price_bucket(row.get('signal_price')) == bucket]
        if not subset:
            continue
        by_bucket[bucket] = {
            'signals': len(subset),
            'pre': _snapshot_stats(subset, 'pre_quote'),
            'post': _snapshot_stats(subset, 'post_quote'),
        }
    by_pre_age: dict[str, Any] = {}
    for bucket in ('00_30', '30_60', '60_120', '120_300', 'over_300', 'missing'):
        subset = [row for row in rows if _age_bucket(row.get('pre_book_age')) == bucket]
        if not subset:
            continue
        by_pre_age[bucket] = {
            'signals': len(subset),
            'pre': _snapshot_stats(subset, 'pre_quote'),
        }
    by_post_wait: dict[str, Any] = {}
    for bucket in ('00_30', '30_60', '60_120', '120_300', 'over_300', 'missing'):
        subset = [row for row in rows if _age_bucket(row.get('post_book_wait')) == bucket]
        if not subset:
            continue
        by_post_wait[bucket] = {
            'signals': len(subset),
            'post': _snapshot_stats(subset, 'post_quote'),
        }
    by_role_pre_age: dict[str, Any] = {}
    for role in sorted({str(row.get('role') or 'missing') for row in rows}):
        role_rows = [row for row in rows if str(row.get('role') or 'missing') == role]
        by_role_pre_age[role] = {}
        for bucket in ('00_30', '30_60', '60_120', '120_300', 'over_300', 'missing'):
            subset = [row for row in role_rows
                      if _age_bucket(row.get('pre_book_age')) == bucket]
            if not subset:
                continue
            by_role_pre_age[role][bucket] = {
                'signals': len(subset),
                'pre': _snapshot_stats(subset, 'pre_quote'),
            }
    cross_tab = collections.Counter(
        (str((row.get('pre_quote') or {}).get('classification') or 'missing_quote'),
         str((row.get('post_quote') or {}).get('classification') or 'missing_quote'))
        for row in rows)
    return {
        'signals': len(rows),
        'pre': _with_timing(_snapshot_stats(rows, 'pre_quote'), pre_timing),
        'post': _with_timing(_snapshot_stats(rows, 'post_quote'), post_timing),
        'role_counts': dict(collections.Counter(
            str(row.get('role') or 'missing') for row in rows)),
        'side_counts': dict(collections.Counter(
            str(row.get('side') or 'missing') for row in rows)),
        'by_role': by_role,
        'by_side': by_side,
        'by_price_bucket': by_bucket,
        'by_pre_age': by_pre_age,
        'by_post_wait': by_post_wait,
        'by_role_pre_age': by_role_pre_age,
        'pre_post_cross_tab': [
            {'pre': pre, 'post': post, 'count': count}
            for (pre, post), count in sorted(cross_tab.items())
        ],
    }


def _render_markdown(result: dict[str, Any]) -> str:
    sample = result['sample']
    summary = result['summary']
    protocol = result['protocol']
    lines = [
        '# Target Maker Quote Topology — Descriptive Audit',
        '',
        f"- sample: {sample['start_date']}..{sample['end_date']}",
        f"- mapped first buys: {sample['mapped_first_buys']}",
        f"- pre-fill snapshot: latest before fill, max age {protocol['pre_max_age_seconds']}s",
        f"- post-fill snapshot: first at/after fill, max wait {protocol['post_max_wait_seconds']}s",
        '- production: **NO-GO**',
        '',
        '## Quote coverage and timing',
        '',
        '| snapshot | valid quotes | coverage | p50 age/wait | p90 age/wait | max age/wait |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for name, timing_key in (('pre', 'pre_book_age'), ('post', 'post_book_wait')):
        block = summary[name]
        timing = block.get('timing_seconds') or {}
        lines.append(
            f"| {name} | {block['valid_quotes']} | {block['coverage']:.1%} | "
            f"{float(timing.get('p50') or 0):.1f}s | "
            f"{float(timing.get('p90') or 0):.1f}s | "
            f"{float(timing.get('max') or 0):.1f}s |")
    lines += [
        '',
        '## Fill price vs same-side book',
        '',
        '| classification | pre count | pre share | post count | post share |',
        '|---|---:|---:|---:|---:|',
    ]
    for name in CLASSIFICATIONS:
        pre = summary['pre']['classifications'][name]
        post = summary['post']['classifications'][name]
        lines.append(
            f"| {name} | {pre['count']} | "
            f"{pre['share']:.1%} | {post['count']} | "
            f"{post['share']:.1%} |" if pre['share'] is not None
            and post['share'] is not None else
            f"| {name} | {pre['count']} | n/a | {post['count']} | n/a |")
    lines += [
        '',
        '## Passive-position summary',
        '',
        '| sample | signals | pre at/below bid | pre inside spread | pre at/above ask | post at/below bid | post inside spread | post at/above ask |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ]
    groups = [('all', summary)] + [
        (f'role={role}', block) for role, block in summary['by_role'].items()
    ] + [
        (f'side={side}', block) for side, block in summary['by_side'].items()
    ]
    for label, block in groups:
        pre = block['pre']
        post = block['post']
        def pct(value):
            return 'n/a' if value is None else f'{float(value):.1%}'
        lines.append(
            f"| {label} | {block['signals']} | "
            f"{pct(pre['at_or_below_bid_share'])} | "
            f"{pct(pre['inside_spread_share'])} | "
            f"{pct(pre['at_or_above_ask_share'])} | "
            f"{pct(post['at_or_below_bid_share'])} | "
            f"{pct(post['inside_spread_share'])} | "
            f"{pct(post['at_or_above_ask_share'])} |")
    lines += [
        '',
        '## Price buckets',
        '',
        '| bucket | signals | pre at/below bid | pre inside spread | pre at/above ask | post coverage |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for bucket, block in summary['by_price_bucket'].items():
        pre = block['pre']
        post = block['post']
        def pct(value):
            return 'n/a' if value is None else f'{float(value):.1%}'
        lines.append(
            f"| {bucket} | {block['signals']} | "
            f"{pct(pre['at_or_below_bid_share'])} | "
            f"{pct(pre['inside_spread_share'])} | "
            f"{pct(pre['at_or_above_ask_share'])} | "
            f"{pct(post['coverage'])} |")
    lines += [
        '',
        '## Quote-age sensitivity',
        '',
        '| pre book age | signals | valid pre quotes | pre at/below bid | pre inside spread | pre at/above ask |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for bucket, block in summary['by_pre_age'].items():
        pre = block['pre']
        def pct(value):
            return 'n/a' if value is None else f'{float(value):.1%}'
        lines.append(
            f"| {bucket} | {block['signals']} | {pre['valid_quotes']} | "
            f"{pct(pre['at_or_below_bid_share'])} | "
            f"{pct(pre['inside_spread_share'])} | "
            f"{pct(pre['at_or_above_ask_share'])} |")
    lines += [
        '',
        '### Role × pre-fill age',
        '',
        '| role | age bucket | signals | valid quotes | at/below bid | inside spread | at/above ask |',
        '|---|---|---:|---:|---:|---:|---:|',
    ]
    for role, buckets in summary['by_role_pre_age'].items():
        for bucket, block in buckets.items():
            pre = block['pre']
            def pct(value):
                return 'n/a' if value is None else f'{float(value):.1%}'
            lines.append(
                f"| {role} | {bucket} | {block['signals']} | {pre['valid_quotes']} | "
                f"{pct(pre['at_or_below_bid_share'])} | "
                f"{pct(pre['inside_spread_share'])} | "
                f"{pct(pre['at_or_above_ask_share'])} |")
    lines += [
        '',
        '| post book wait | signals | valid post quotes | post at/below bid | post inside spread | post at/above ask |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for bucket, block in summary['by_post_wait'].items():
        post = block['post']
        def pct(value):
            return 'n/a' if value is None else f'{float(value):.1%}'
        lines.append(
            f"| {bucket} | {block['signals']} | {post['valid_quotes']} | "
            f"{pct(post['at_or_below_bid_share'])} | "
            f"{pct(post['inside_spread_share'])} | "
            f"{pct(post['at_or_above_ask_share'])} |")
    lines += [
        '',
        '## Interpretation limits',
        '',
        '- Public book snapshots are sampled, not a complete order-by-order tape.',
        '- A pre-fill snapshot cannot recover the target order placement time or queue position.',
        '- Maker/taker labels come from on-chain OrderFilled events when a role audit is supplied.',
        '- This audit does not estimate profit and does not change production from NO-GO.',
    ]
    return '\n'.join(lines) + '\n'


def run(*, activity_paths: Iterable[str | Path],
        books_path: str | Path,
        empty_books_path: str | Path,
        universe_paths: Iterable[str | Path],
        universe_hist: str | Path | None,
        role_audit_path: str | Path | None,
        start_date: str, end_date: str,
        output_dir: str | Path,
        pre_max_age: float = 300.0,
        post_max_wait: float = 300.0) -> dict[str, Any]:
    paths = _paths(activity_paths)
    if not paths:
        raise ValueError('no activity files matched')
    first_buys = fb.collect_target_first_buys(
        paths, start_date=start_date, end_date=end_date)
    markets = fb.load_markets(
        universe_paths, universe_hist,
        start_date=start_date, end_date=end_date)
    mapped = fb.attach_markets(first_buys, markets, delay_seconds=0.0)
    audit_rows = attach_books(
        mapped, books_path, empty_books_path,
        pre_max_age=pre_max_age, post_max_wait=post_max_wait)
    role_map = load_role_map(role_audit_path)
    if role_map:
        audit_rows = join_roles(audit_rows, role_map)
    else:
        audit_rows = [{**row, 'role': 'unavailable'} for row in audit_rows]
    result = {
        'kind': 'target_maker_quote_topology_audit_v1',
        'status': 'DESCRIPTIVE_AUDIT',
        'production': 'NO-GO',
        'sample': {
            'start_date': start_date,
            'end_date': end_date,
            'activity_paths': [path.as_posix() for path in paths],
            'books_path': str(books_path),
            'empty_books_path': str(empty_books_path),
            'universe_paths': [str(path) for path in universe_paths],
            'universe_hist': str(universe_hist) if universe_hist else None,
            'role_audit_path': str(role_audit_path) if role_audit_path else None,
            'source_first_buys': len(first_buys),
            'events_with_ladder_metadata': len(markets),
            'mapped_first_buys': len(mapped),
            'unmapped_first_buys': len(first_buys) - len(mapped),
        },
        'protocol': {
            'request_mode': 'first_buy',
            'market_scope': 'all target events with ladder metadata',
            'pre_selection': 'latest_before',
            'post_selection': 'first_after',
            'pre_max_age_seconds': float(pre_max_age),
            'post_max_wait_seconds': float(post_max_wait),
            'quote_tolerance': QUOTE_TOL,
        },
        'summary': summarize(audit_rows),
        'limitations': [
            'Public book snapshots are sampled and do not reveal order placement time or queue position.',
            'A fill-price relation to a sampled quote is descriptive, not causal proof of the original limit order.',
            'On-chain roles are available only for transactions covered by the role audit.',
            'This stage does not estimate PnL and keeps production at NO-GO.',
        ],
    }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    with (out / 'signals.jsonl').open('w', encoding='utf-8') as handle:
        for row in audit_rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    (out / 'README.md').write_text(_render_markdown(result), encoding='utf-8')
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity', action='append', default=[])
    ap.add_argument('--books', default=DEFAULT_BOOKS)
    ap.add_argument('--empty-books', default=DEFAULT_EMPTY_BOOKS)
    ap.add_argument('--universe', action='append', default=None)
    ap.add_argument('--universe-hist', default=DEFAULT_UNIVERSE_HIST)
    ap.add_argument('--role-audit', default=DEFAULT_ROLE_AUDIT)
    ap.add_argument('--start-date', required=True)
    ap.add_argument('--end-date', required=True)
    ap.add_argument('--output-dir', required=True)
    ap.add_argument('--pre-max-age', type=float, default=300.0)
    ap.add_argument('--post-max-wait', type=float, default=300.0)
    args = ap.parse_args()
    result = run(
        activity_paths=args.activity or [DEFAULT_ACTIVITY],
        books_path=args.books,
        empty_books_path=args.empty_books,
        universe_paths=args.universe or list(DEFAULT_UNIVERSE),
        universe_hist=args.universe_hist,
        role_audit_path=args.role_audit,
        start_date=args.start_date,
        end_date=args.end_date,
        output_dir=args.output_dir,
        pre_max_age=args.pre_max_age,
        post_max_wait=args.post_max_wait)
    print(json.dumps({
        'signals': result['summary']['signals'],
        'role_counts': result['summary']['role_counts'],
        'pre_coverage': result['summary']['pre']['coverage'],
        'post_coverage': result['summary']['post']['coverage'],
        'pre_at_or_below_bid': result['summary']['pre']['at_or_below_bid_share'],
        'pre_inside_spread': result['summary']['pre']['inside_spread_share'],
        'pre_at_or_above_ask': result['summary']['pre']['at_or_above_ask_share'],
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
