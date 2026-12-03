#!/usr/bin/env python3
"""Target bucket-selection replication analysis.

This module is deliberately P&L-free.  It compares the bucket set the target
actually bought with causal, decision-time market-implied contiguous windows.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
from pathlib import Path
from typing import Any, Iterable


def _finite_mid(book: dict[str, Any] | None) -> float | None:
    if not isinstance(book, dict) or book.get('empty') is True:
        return None
    try:
        bid = float(book['yes_bid'])
        ask = float(book['yes_ask'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not (math.isfinite(bid) and math.isfinite(ask) and 0.0 <= bid <= ask <= 1.0):
        return None
    return (bid + ask) / 2.0


def best_contiguous_window(conds: list[str], mids: dict[str, float], size: int) -> list[str] | None:
    size = int(size)
    if size <= 0 or size > len(conds):
        return None
    best = None
    for start in range(0, len(conds) - size + 1):
        window = conds[start:start + size]
        values = [mids.get(cond) for cond in window]
        if any(value is None for value in values):
            continue
        score = sum(float(value) for value in values)
        key = (score, -start)
        if best is None or key > best[0]:
            best = (key, window)
    return list(best[1]) if best else None


def center_window(conds: list[str], mids: dict[str, float], size: int) -> list[str] | None:
    size = int(size)
    if size <= 0 or size > len(conds):
        return None
    available = [(mids.get(cond), i, cond) for i, cond in enumerate(conds)]
    available = [(float(v), i, c) for v, i, c in available if v is not None]
    if not available:
        return None
    _, peak, _ = max(available, key=lambda item: (item[0], -item[1]))
    start = max(0, min(len(conds) - size, peak - size // 2))
    window = conds[start:start + size]
    return window if all(mids.get(cond) is not None for cond in window) else None


def mass_window(conds: list[str], mids: dict[str, float], fraction: float) -> list[str] | None:
    fraction = float(fraction)
    if not 0.0 < fraction <= 1.0:
        raise ValueError('fraction must be in (0, 1]')
    values = [mids.get(cond) for cond in conds]
    if any(value is None for value in values):
        return None
    total = sum(float(value) for value in values)
    if total <= 0:
        return None
    target = fraction * total
    best = None
    for start in range(len(conds)):
        running = 0.0
        for end in range(start, len(conds)):
            running += float(values[end])
            if running + 1e-12 < target:
                continue
            length = end - start + 1
            key = (length, -running, start)
            if best is None or key < best[0]:
                best = (key, conds[start:end + 1])
            break
    return list(best[1]) if best else None


def mass_threshold_window(conds: list[str], mids: dict[str, float],
                          fraction: float, min_size: int, max_size: int
                          ) -> list[str] | None:
    """Smallest contiguous window in a size band covering ``fraction`` mass.

    Missing mids are treated as unavailable for the candidate window.  The
    total denominator uses only available mids, and the returned window must
    have complete mids.
    """
    fraction = float(fraction)
    min_size = int(min_size)
    max_size = int(max_size)
    if not 0.0 < fraction <= 1.0:
        raise ValueError('fraction must be in (0, 1]')
    if min_size <= 0 or max_size < min_size or max_size > len(conds):
        return None
    total = sum(float(value) for value in mids.values() if value is not None)
    if total <= 0:
        return None
    best_fallback = None
    for size in range(min_size, max_size + 1):
        window = best_contiguous_window(conds, mids, size)
        if window is None:
            continue
        best_fallback = window
        mass = sum(float(mids[cond]) for cond in window)
        if mass + 1e-12 >= fraction * total:
            return window
    return best_fallback


def snapshot_latest(books: Iterable[dict[str, Any]], *, cutoff: float,
                    max_age: float) -> dict[str, dict[str, Any] | None]:
    cutoff = float(cutoff)
    max_age = float(max_age)
    latest: dict[str, dict[str, Any] | None] = {}
    stamps: dict[str, float] = {}
    for book in sorted(books, key=lambda row: float(row.get('ts') or 0.0)):
        cond = str(book.get('cond') or '')
        try:
            ts = float(book.get('ts'))
        except (TypeError, ValueError, OverflowError):
            continue
        if not cond or not math.isfinite(ts) or ts > cutoff:
            continue
        if book.get('empty') is True:
            latest[cond] = None
            stamps[cond] = ts
            continue
        latest[cond] = book
        stamps[cond] = ts
    for cond, ts in stamps.items():
        if cutoff - ts > max_age + 1e-12:
            latest[cond] = None
    return latest


def window_metrics(target: set[str], candidate: set[str]) -> tuple[bool, float, float]:
    target = set(target)
    candidate = set(candidate)
    if not target and not candidate:
        return True, 1.0, 1.0
    union = target | candidate
    overlap = target & candidate
    iou = len(overlap) / len(union) if union else 1.0
    target_overlap = len(overlap) / len(target) if target else 1.0
    return target == candidate, iou, target_overlap


def event_condition_order(meta: dict[str, Any]) -> list[str]:
    markets = list(meta.get('markets') or [])
    def key(item: tuple[int, dict[str, Any]]) -> tuple[int, int]:
        index, market = item
        try:
            return int(market.get('idx')), index
        except (TypeError, ValueError, OverflowError):
            return index, index
    ordered = [market for _, market in sorted(enumerate(markets), key=key)]
    return [str(market.get('conditionId') or '').lower()
            for market in ordered if market.get('conditionId')]


def _snapshot_from_latest(latest: dict[str, dict[str, Any] | None],
                          stamps: dict[str, float], conds: list[str],
                          cutoff: float, max_age: float
                          ) -> dict[str, dict[str, Any] | None]:
    out: dict[str, dict[str, Any] | None] = {}
    for cond in conds:
        book = latest.get(cond)
        stamp = stamps.get(cond)
        if book is None or stamp is None or cutoff - stamp > max_age + 1e-12:
            out[cond] = None
        else:
            out[cond] = book
    return out


def stream_snapshots(books: Iterable[dict[str, Any]],
                     event_times: dict[str, float],
                     event_conds: dict[str, list[str]], *,
                     max_age: float,
                     assume_sorted: bool = False
                     ) -> dict[str, dict[str, dict[str, Any] | None]]:
    """Snapshot each event's latest causal books without loading the full tape."""
    pending = sorted((float(ts), str(event)) for event, ts in event_times.items())
    all_conds = {str(cond).lower() for conds in event_conds.values() for cond in conds}
    latest: dict[str, dict[str, Any] | None] = {}
    stamps: dict[str, float] = {}
    out: dict[str, dict[str, dict[str, Any] | None]] = {}
    index = 0
    rows = books if assume_sorted else sorted(
        books, key=lambda row: float(row.get('ts') or 0.0))
    for book in rows:
        try:
            ts = float(book.get('ts'))
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(ts):
            continue
        while index < len(pending) and pending[index][0] < ts - 1e-12:
            cutoff, event = pending[index]
            conds = event_conds.get(event) or []
            out[event] = _snapshot_from_latest(
                latest, stamps, conds, cutoff, float(max_age))
            index += 1
        cond = str(book.get('cond') or '').lower()
        if cond not in all_conds:
            continue
        if book.get('empty') is True:
            latest[cond] = None
        else:
            latest[cond] = book
        stamps[cond] = ts
    while index < len(pending):
        cutoff, event = pending[index]
        conds = event_conds.get(event) or []
        out[event] = _snapshot_from_latest(
            latest, stamps, conds, cutoff, float(max_age))
        index += 1
    return out


def _candidate_metrics(target: set[str], candidate: list[str] | None
                       ) -> dict[str, Any] | None:
    if candidate is None:
        return None
    exact, iou, overlap = window_metrics(target, set(candidate))
    return {'exact': exact, 'iou': iou, 'target_overlap': overlap,
            'candidate': list(candidate)}


def analyze_selection(meta: dict[str, dict[str, Any]],
                      snapshots: dict[str, dict[str, dict[str, Any] | None]],
                      target_rows: Iterable[dict[str, Any]], *,
                      min_coverage: float = 0.7) -> dict[str, Any]:
    by_event: dict[str, list[dict[str, Any]]] = {}
    for row in target_rows:
        event = str(row.get('event') or '')
        cond = str(row.get('cond') or '').lower()
        if event and cond:
            by_event.setdefault(event, []).append(row)

    results: list[dict[str, Any]] = []
    for event, rows in sorted(by_event.items()):
        meta_row = meta.get(event)
        if not meta_row:
            continue
        conds = event_condition_order(meta_row)
        if len(conds) < 2:
            continue
        snapshot = snapshots.get(event) or {}
        mids = {cond: _finite_mid(snapshot.get(cond)) for cond in conds}
        present = sum(value is not None for value in mids.values())
        coverage = present / len(conds)
        if coverage + 1e-12 < float(min_coverage):
            continue
        available_values = sorted(
            (float(value) for value in mids.values() if value is not None),
            reverse=True)
        total_yes_mass = sum(available_values)
        max_mid = available_values[0] if available_values else None
        mean_mid = total_yes_mass / len(available_values) if available_values else None
        top_mid_gap = (available_values[0] - available_values[1]
                       if len(available_values) >= 2 else None)
        mass_top3 = sum(available_values[:3]) if len(available_values) >= 3 else None
        mass_top4 = sum(available_values[:4]) if len(available_values) >= 4 else None
        mass_top5 = sum(available_values[:5]) if len(available_values) >= 5 else None
        mass_top6 = sum(available_values[:6]) if len(available_values) >= 6 else None
        entropy = 0.0
        if len(available_values) > 1 and total_yes_mass > 0:
            entropy = -sum(
                (value / total_yes_mass) * math.log(value / total_yes_mass)
                for value in available_values if value > 0
            ) / math.log(len(available_values))
        target = {str(row['cond']).lower() for row in rows}
        target &= set(conds)
        k = len(target)
        if k < 2:
            continue
        positions = [i for i, cond in enumerate(conds) if cond in target]
        contiguous = bool(positions and max(positions) - min(positions) + 1 == len(positions))
        target_complete = all(mids.get(cond) is not None for cond in target)
        target_yes_mass = (
            sum(float(mids[cond]) for cond in target)
            if target_complete else None)
        total_yes_mass = sum(
            float(value) for value in mids.values() if value is not None)
        target_mass_fraction = (
            target_yes_mass / total_yes_mass
            if target_yes_mass is not None and total_yes_mass > 0 else None)
        candidates = {
            'topk': best_contiguous_window(conds, mids, k),
            'center': center_window(conds, mids, k),
            'top5': best_contiguous_window(conds, mids, min(5, len(conds))),
            'mass50': mass_window(conds, mids, 0.5),
            'mass90': mass_window(conds, mids, 0.90),
            'mass95': mass_window(conds, mids, 0.95),
            'mass97': mass_window(conds, mids, 0.97),
            'mass99': mass_window(conds, mids, 0.99),
            'mass95_k4_6': mass_threshold_window(conds, mids, 0.95, 4, 6),
            'mass97_k4_6': mass_threshold_window(conds, mids, 0.97, 4, 6),
            'mass95_k3_7': mass_threshold_window(conds, mids, 0.95, 3, 7),
        }
        result = {
            'event': event,
            'target_size': k,
            'target': sorted(target),
            'target_positions': positions,
            'target_contiguous': contiguous,
            'coverage': coverage,
            'mids': dict(mids),
            'present_conditions': present,
            'total_conditions': len(conds),
            'target_yes_mass': target_yes_mass,
            'total_yes_mass': total_yes_mass,
            'target_mass_fraction': target_mass_fraction,
            'bucket_count': len(conds),
            'available_count': present,
            'max_mid': max_mid,
            'mean_mid': mean_mid,
            'top_mid_gap': top_mid_gap,
            'entropy': entropy,
            'mass_top3': mass_top3,
            'mass_top4': mass_top4,
            'mass_top5': mass_top5,
            'mass_top6': mass_top6,
            'mass_top4_fraction': (mass_top4 / total_yes_mass
                                   if mass_top4 is not None and total_yes_mass > 0 else None),
            'mass_top5_fraction': (mass_top5 / total_yes_mass
                                   if mass_top5 is not None and total_yes_mass > 0 else None),
            'n_mid_ge_0_05': sum(value >= 0.05 for value in available_values),
            'n_mid_ge_0_10': sum(value >= 0.10 for value in available_values),
            'n_mid_ge_0_20': sum(value >= 0.20 for value in available_values),
            'n_mid_ge_0_30': sum(value >= 0.30 for value in available_values),
            'candidates': {name: _candidate_metrics(target, candidate)
                           for name, candidate in candidates.items()},
        }
        results.append(result)

    def summarize(name: str) -> dict[str, Any]:
        values = [row['candidates'][name] for row in results
                  if row['candidates'].get(name) is not None]
        count = len(values)
        return {
            'events': count,
            'exact_rate': (sum(bool(v['exact']) for v in values) / count
                           if count else None),
            'mean_iou': (sum(float(v['iou']) for v in values) / count
                         if count else None),
            'mean_target_overlap': (
                sum(float(v['target_overlap']) for v in values) / count
                if count else None),
        }

    by_size: dict[str, dict[str, Any]] = {}
    for size in sorted({row['target_size'] for row in results}):
        subset = [row for row in results if row['target_size'] == size]
        values = [row['candidates']['topk'] for row in subset
                  if row['candidates'].get('topk') is not None]
        by_size[str(size)] = {
            'events': len(subset),
            'topk_events': len(values),
            'topk_exact_rate': (sum(bool(v['exact']) for v in values) / len(values)
                                if values else None),
            'topk_mean_iou': (sum(float(v['iou']) for v in values) / len(values)
                              if values else None),
        }

    summaries = {name: summarize(name) for name in (
        'topk', 'center', 'top5', 'mass50', 'mass90', 'mass95', 'mass97', 'mass99',
        'mass95_k4_6', 'mass97_k4_6', 'mass95_k3_7')}
    out = {
        'events': len(results),
        'mean_coverage': (sum(row['coverage'] for row in results) / len(results)
                          if results else None),
        'target_contiguous_rate': (
            sum(bool(row['target_contiguous']) for row in results) / len(results)
            if results else None),
        **summaries,
        'by_target_size': by_size,
        'rows': results,
    }
    for name, summary in summaries.items():
        for key, value in summary.items():
            if key != 'events':
                out[f'{name}_{key}'] = value
    return out



def load_event_metadata(paths: Iterable[str | os.PathLike[str]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for raw_path in paths:
        path = Path(raw_path)
        doc = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(doc, dict) and isinstance(doc.get('events'), dict):
            items = list(doc['events'].items())
        elif isinstance(doc, dict) and isinstance(doc.get('events'), list):
            items = []
            for event in doc['events']:
                key = str(event.get('slug') or event.get('event') or '')
                if key:
                    items.append((key, event))
        elif isinstance(doc, dict) and doc.get('markets'):
            key = str(doc.get('slug') or doc.get('event') or path.stem)
            items = [(key, doc)]
        elif isinstance(doc, list):
            items = []
            for event in doc:
                key = str(event.get('slug') or event.get('event') or '')
                if key:
                    items.append((key, event))
        else:
            raise ValueError(f'unsupported event metadata shape: {path}')
        for event, meta in items:
            event = str(event)
            if not event or not isinstance(meta, dict):
                continue
            if not isinstance(meta.get('markets'), list):
                continue
            normalized = dict(meta)
            normalized['event'] = event
            out[event] = normalized
    return out


def load_target_rows(path: str | os.PathLike[str]) -> list[dict[str, Any]]:
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    rows = doc.get('rows') if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        raise ValueError(f'target rows file has no rows list: {path}')
    return [row for row in rows if isinstance(row, dict)]


def _file_stat(path: str | os.PathLike[str]) -> dict[str, Any]:
    try:
        st = os.stat(path)
    except OSError:
        return {'path': str(path), 'exists': False, 'bytes': 0,
                'mtime_ns': None}
    return {'path': str(path), 'exists': True, 'bytes': st.st_size,
            'mtime_ns': st.st_mtime_ns}


def render_markdown(result: dict[str, Any]) -> str:
    def pct(value: Any) -> str:
        return '—' if value is None else f'{100.0 * float(value):.1f}%'

    def num(value: Any) -> str:
        return '—' if value is None else f'{float(value):.3f}'

    lines = [
        '# Target Bucket-Selection Match',
        '',
        '> Descriptive behavior analysis only. No settlement outcome, PnL, or '
        'trading rule is read.',
        '',
        f"- generated UTC: `{result['generated_utc']}`",
        f"- target events analyzed: **{result['events']:,}**",
        f"- mean decision-time book coverage: **{pct(result['mean_coverage'])}**",
        f"- target selected set contiguous: **{pct(result['target_contiguous_rate'])}**",
        '',
        '## Candidate-rule match',
        '',
        '| candidate | events | exact match | mean IoU | target overlap |',
        '|---|---:|---:|---:|---:|',
    ]
    for name, label in (
            ('topk', 'Top-k contiguous by YES mid'),
            ('center', 'Window centered on max YES mid'),
            ('top5', 'Top-5 contiguous by YES mid'),
            ('mass50', 'Smallest window covering 50% YES mass'),
            ('mass90', 'Smallest window covering 90% YES mass'),
            ('mass95', 'Smallest window covering 95% YES mass'),
            ('mass97', 'Smallest window covering 97% YES mass'),
            ('mass99', 'Smallest window covering 99% YES mass'),
            ('mass95_k4_6', 'Smallest k in 4-6 covering 95% YES mass'),
            ('mass97_k4_6', 'Smallest k in 4-6 covering 97% YES mass'),
            ('mass95_k3_7', 'Smallest k in 3-7 covering 95% YES mass')):
        row = result[name]
        lines.append(
            f"| {label} | {row['events']:,} | {pct(row['exact_rate'])} | "
            f"{num(row['mean_iou'])} | {pct(row['mean_target_overlap'])} |")
    lines += [
        '',
        '## By target range size',
        '',
        '| target buckets | events | top-k events | exact match | mean IoU |',
        '|---:|---:|---:|---:|---:|',
    ]
    for size, row in result['by_target_size'].items():
        lines.append(
            f"| {size} | {row['events']:,} | {row['topk_events']:,} | "
            f"{pct(row['topk_exact_rate'])} | {num(row['topk_mean_iou'])} |")
    lines += [
        '',
        '## Method',
        '',
        '- Decision time is the earliest observed target BUY timestamp for each event.',
        '- Only books with timestamp at or before that cutoff are used.',
        '- A book older than the frozen max age is treated as missing.',
        '- Candidate ranges are built from the event metadata index order.',
        '- The target set is the set of conditions with an observed target BUY.',
        '- No future book, settlement winner, or PnL is read.',
        '',
        '## Limitations',
        '',
        '- The earliest observed BUY is not necessarily the target order-decision time.',
        '- Target BUY fills do not reveal unfilled quotes or cancellations.',
        '- Book coverage is partial and event metadata may omit some markets.',
        '- A match to a market-implied range is behavioral evidence, not proof of intent.',
        '',
    ]
    return '\n'.join(lines)


def run(*, metadata_paths: Iterable[str | os.PathLike[str]],
        target_rows_path: str | os.PathLike[str],
        books_path: str | os.PathLike[str],
        empty_path: str | os.PathLike[str],
        output_json: str | os.PathLike[str],
        output_markdown: str | os.PathLike[str],
        max_age: float = 3600.0,
        min_coverage: float = 0.7) -> dict[str, Any]:
    import book_tape

    metadata = load_event_metadata(metadata_paths)
    target_rows = load_target_rows(target_rows_path)
    by_event: dict[str, list[dict[str, Any]]] = {}
    for row in target_rows:
        event = str(row.get('event') or '')
        cond = str(row.get('cond') or '').lower()
        if event in metadata and cond:
            by_event.setdefault(event, []).append(row)
    event_times = {}
    event_conds = {}
    for event, rows in by_event.items():
        times = []
        for row in rows:
            try:
                ts = float(row.get('first_ts'))
            except (TypeError, ValueError, OverflowError):
                continue
            if math.isfinite(ts) and ts > 0:
                times.append(ts)
        if times:
            event_times[event] = min(times)
            event_conds[event] = event_condition_order(metadata[event])
    wanted = {cond for conds in event_conds.values() for cond in conds}

    def filtered_books():
        for _source, _lineno, row in book_tape.iter_rows(
                str(books_path), empty_path=str(empty_path), strict=False):
            cond = str(row.get('cond') or '').lower()
            if cond in wanted:
                yield row

    snapshots = stream_snapshots(
        filtered_books(), event_times, event_conds,
        max_age=float(max_age), assume_sorted=True)
    result = analyze_selection(
        metadata, snapshots, target_rows, min_coverage=float(min_coverage))
    result.update({
        'generated_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'sources': {
            'metadata': [_file_stat(path) for path in metadata_paths],
            'target_rows': _file_stat(target_rows_path),
            'books': _file_stat(books_path),
            'empty_books': _file_stat(empty_path),
        },
        'parameters': {'max_age_seconds': float(max_age),
                       'min_coverage': float(min_coverage)},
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
    parser.add_argument('--metadata', action='append', required=True)
    parser.add_argument('--target-rows', required=True)
    parser.add_argument('--books', required=True)
    parser.add_argument('--empty-books', required=True)
    parser.add_argument('--output-json', required=True)
    parser.add_argument('--output-markdown', required=True)
    parser.add_argument('--max-age', type=float, default=3600.0)
    parser.add_argument('--min-coverage', type=float, default=0.7)
    args = parser.parse_args()
    result = run(
        metadata_paths=args.metadata,
        target_rows_path=args.target_rows,
        books_path=args.books,
        empty_path=args.empty_books,
        output_json=args.output_json,
        output_markdown=args.output_markdown,
        max_age=args.max_age,
        min_coverage=args.min_coverage,
    )
    print('events:', result['events'])
    print('top-k exact:', result['topk_exact_rate'])
    print('top-k IoU:', result['topk_mean_iou'])
    print('wrote:', args.output_json, args.output_markdown)


if __name__ == '__main__':
    main()
