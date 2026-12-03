#!/usr/bin/env python3
"""Causal first-leg behavioral replay for the target wallet.

This is not a PnL backtest.  At each observed target first BUY timestamp it
takes the latest book at or before that timestamp, applies the cheap-side rule,
and compares the predicted side/size/timing with the target's observed action.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import statistics
from pathlib import Path
from typing import Any, Iterable

import target_selection_match as tsm


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _pct(values: Iterable[float], fraction: float) -> float | None:
    values = sorted(float(value) for value in values)
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    position = (len(values) - 1) * float(fraction)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return values[lower]
    weight = position - lower
    return values[lower] * (1.0 - weight) + values[upper] * weight


def _end_ts(metadata: dict[str, Any], event: str) -> float | None:
    raw = (metadata.get(event) or {}).get('endDate')
    if not raw:
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(raw).replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


def _price_band(price: float) -> str:
    for lo, hi in ((0.0, 0.1), (0.1, 0.2), (0.2, 0.3), (0.3, 0.4),
                   (0.4, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8),
                   (0.8, 0.9), (0.9, 1.01)):
        if lo <= price < hi:
            return f'{lo:.1f}-{hi:.1f}'
    return 'outside'


def analyze_first_leg(
    rows: Iterable[dict[str, Any]],
    snapshots: dict[str, dict[str, dict[str, Any] | None]],
    metadata: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    rows = [row for row in rows if isinstance(row, dict)]
    details = []
    for row in rows:
        event = str(row.get('event') or '')
        cond = str(row.get('cond') or '').lower()
        key = f'{event}|{cond}'
        book = (snapshots.get(key) or {}).get(cond)
        yes_mid = tsm._finite_mid(book)
        observed_side = str(row.get('first_side') or '').lower() or None
        price = _finite(row.get('first_price'))
        size = _finite(row.get('first_size'))
        predicted_side = None
        if yes_mid is not None:
            predicted_side = 'yes' if yes_mid <= 0.5 else 'no'
        price_side = None
        if price is not None:
            price_side = 'yes' if price <= 0.5 else 'no'
        end = _end_ts(metadata, event)
        hours = ((end - float(row['first_ts'])) / 3600.0
                 if end is not None and row.get('first_ts') is not None else None)
        details.append({
            'event': event,
            'cond': cond,
            'first_ts': row.get('first_ts'),
            'observed_side': observed_side,
            'observed_price': price,
            'size': size,
            'yes_mid': yes_mid,
            'predicted_side': predicted_side,
            'price_side': price_side,
            'hours_to_end': hours,
            'book_present': book is not None,
        })

    covered = [row for row in details if row['yes_mid'] is not None]
    side_rows = [row for row in covered
                 if row['observed_side'] in ('yes', 'no')
                 and row['predicted_side'] in ('yes', 'no')]
    price_rows = [row for row in details
                  if row['observed_side'] in ('yes', 'no')
                  and row['price_side'] in ('yes', 'no')]
    sized = [row for row in details if row['size'] is not None]
    timed = [row for row in details if row['hours_to_end'] is not None]
    by_band: dict[str, dict[str, Any]] = {}
    for band in sorted({_price_band(row['observed_price'])
                        for row in details if row['observed_price'] is not None}):
        band_rows = [row for row in details
                     if row['observed_price'] is not None
                     and _price_band(row['observed_price']) == band]
        band_side = [row for row in band_rows
                     if row['observed_side'] in ('yes', 'no')
                     and row['predicted_side'] in ('yes', 'no')]
        band_price = [row for row in band_rows
                      if row['observed_side'] in ('yes', 'no')
                      and row['price_side'] in ('yes', 'no')]
        by_band[band] = {
            'rows': len(band_rows),
            'pre_trade_side_accuracy': (
                sum(row['observed_side'] == row['predicted_side']
                    for row in band_side) / len(band_side)
                if band_side else None),
            'observed_price_side_accuracy': (
                sum(row['observed_side'] == row['price_side']
                    for row in band_price) / len(band_price)
                if band_price else None),
        }
    confusion = collections.Counter(
        f'{row["observed_side"]}->{row["predicted_side"]}' for row in side_rows)
    result = {
        'kind': 'target_first_leg_behavioral_replay',
        'status': 'EXPLORATORY_NOT_PREREGISTERED',
        'rows': len(details),
        'covered_rows': len(covered),
        'coverage': len(covered) / len(details) if details else None,
        'side_rows': len(side_rows),
        'pre_trade_side_accuracy': (
            sum(row['observed_side'] == row['predicted_side'] for row in side_rows)
            / len(side_rows) if side_rows else None),
        'observed_price_side_accuracy': (
            sum(row['observed_side'] == row['price_side'] for row in price_rows)
            / len(price_rows) if price_rows else None),
        'size_rows': len(sized),
        'median_size': statistics.median(row['size'] for row in sized) if sized else None,
        'p90_size': _pct((row['size'] for row in sized), 0.9),
        'size_mae_constant5': (
            sum(abs(row['size'] - 5.0) for row in sized) / len(sized)
            if sized else None),
        'timed_rows': len(timed),
        'median_hours_to_end': (
            statistics.median(row['hours_to_end'] for row in timed)
            if timed else None),
        'share_24_48h': (
            sum(24.0 <= row['hours_to_end'] <= 48.0 for row in timed) / len(timed)
            if timed else None),
        'side_confusion': dict(sorted(confusion.items())),
        'by_price_band': by_band,
        'details': details,
        'limitations': [
            'No PnL, settlement outcome, or fee is read.',
            'The first observed BUY is a proxy for decision time.',
            'Side is treated as an observed fill outcome, not a causal decision label.',
            'The replay does not reconstruct conversion-created inventory before the first BUY.',
            'The book snapshot is only as complete as the local tape.',
            'This is a first-leg behavioral check, not a full target replay.',
        ],
    }
    return result


def render_markdown(result: dict[str, Any]) -> str:
    def pct(value: Any) -> str:
        return '—' if value is None else f'{100.0 * float(value):.1f}%'

    def num(value: Any) -> str:
        return '—' if value is None else f'{float(value):.3f}'

    lines = [
        '# Target First-Leg Behavioral Replay',
        '',
        '> Research-only first-leg check. No settlement or PnL is read.',
        '',
        f"- status: `{result['status']}`",
        f"- target rows: **{result['rows']}**",
        f"- rows with a causal book: **{result['covered_rows']}** ({pct(result['coverage'])})",
        f"- pre-trade YES-mid side accuracy: **{pct(result['pre_trade_side_accuracy'])}**",
        f"- observed-price consistency (non-causal): **{pct(result['observed_price_side_accuracy'])}**",
        f"- median size: **{num(result['median_size'])} shares**",
        f"- p90 size: **{num(result['p90_size'])} shares**",
        f"- size MAE vs constant 5: **{num(result['size_mae_constant5'])} shares**",
        f"- median time to resolution: **{num(result['median_hours_to_end'])}h**",
        f"- 24–48h entry share: **{pct(result['share_24_48h'])}**",
        '',
        '## Side confusion',
        '',
        '| transition | rows |',
        '|---|---:|',
    ]
    for key, count in result['side_confusion'].items():
        lines.append(f'| {key} | {count} |')
    lines += [
        '',
        '## By observed first-price band',
        '',
        '| band | rows | pre-trade side accuracy | observed-price consistency (non-causal) |',
        '|---|---:|---:|---:|',
    ]
    for band, row in result['by_price_band'].items():
        lines.append(
            f"| {band} | {row['rows']} | "
            f"{pct(row['pre_trade_side_accuracy'])} | "
            f"{pct(row['observed_price_side_accuracy'])} |")
    lines += [
        '',
        '## Limitations',
        '',
    ]
    for limitation in result['limitations']:
        lines.append(f'- {limitation}')
    lines.append('')
    return '\n'.join(lines)


def run(
    *,
    target_rows_path: str | Path,
    metadata_path: str | Path,
    books_path: str | Path,
    empty_path: str | Path,
    output_json: str | Path,
    output_markdown: str | Path,
    max_age: float = 3600.0,
) -> dict[str, Any]:
    import book_tape

    rows = tsm.load_target_rows(target_rows_path)
    metadata = tsm.load_event_metadata([metadata_path])
    event_times: dict[str, float] = {}
    event_conds: dict[str, list[str]] = {}
    for row in rows:
        event = str(row.get('event') or '')
        cond = str(row.get('cond') or '').lower()
        ts = _finite(row.get('first_ts'))
        if not event or not cond or ts is None:
            continue
        key = f'{event}|{cond}'
        event_times[key] = ts
        event_conds[key] = [cond]
    wanted = {cond for conds in event_conds.values() for cond in conds}

    def filtered_books():
        for _source, _lineno, book in book_tape.iter_rows(
                str(books_path), empty_path=str(empty_path), strict=False):
            cond = str(book.get('cond') or '').lower()
            if cond in wanted:
                yield book

    snapshots = tsm.stream_snapshots(
        filtered_books(), event_times, event_conds,
        max_age=float(max_age), assume_sorted=True)
    result = analyze_first_leg(rows, snapshots, metadata)
    result.update({
        'generated_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'sources': {
            'target_rows': str(target_rows_path),
            'metadata': str(metadata_path),
            'books': str(books_path),
            'empty_books': str(empty_path),
        },
        'parameters': {'max_age_seconds': float(max_age)},
    })
    output_json = Path(output_json)
    output_markdown = Path(output_markdown)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_markdown.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(
        json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + '\n',
        encoding='utf-8')
    output_markdown.write_text(render_markdown(result), encoding='utf-8')
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target-rows', required=True)
    parser.add_argument('--metadata', required=True)
    parser.add_argument('--books', required=True)
    parser.add_argument('--empty-books', required=True)
    parser.add_argument('--output-json', required=True)
    parser.add_argument('--output-markdown', required=True)
    parser.add_argument('--max-age', type=float, default=3600.0)
    args = parser.parse_args()
    result = run(
        target_rows_path=args.target_rows,
        metadata_path=args.metadata,
        books_path=args.books,
        empty_path=args.empty_books,
        output_json=args.output_json,
        output_markdown=args.output_markdown,
        max_age=args.max_age,
    )
    print(json.dumps({
        'rows': result['rows'],
        'coverage': result['coverage'],
        'pre_trade_side_accuracy': result['pre_trade_side_accuracy'],
        'observed_price_side_accuracy': result['observed_price_side_accuracy'],
    }, indent=2))
    print('wrote', args.output_json, args.output_markdown)


if __name__ == '__main__':
    main()
