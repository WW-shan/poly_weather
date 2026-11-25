#!/usr/bin/env python3
"""Build a causal, P&L-free target-behavior sample from local activity.

The sample is intentionally conservative:

* only target BUY rows are used for the selected-condition set;
* overlapping activity windows are deduplicated;
* the event cutoff is the earliest observed target BUY;
* metadata is taken from static event metadata when available, otherwise
  reconstructed from the append-only universe history;
* reconstructed ladders are flagged when the only complete snapshot is later
  than the event cutoff.

No settlement outcome, winner, PnL, or order-book future is read here.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any, Iterable

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
MONTHS = {
    name: index + 1 for index, name in enumerate((
        'january', 'february', 'march', 'april', 'may', 'june', 'july',
        'august', 'september', 'october', 'november', 'december',
    ))
}
EVENT_DATE_RE = re.compile(r'-on-([a-z]+)-(\d+)-(\d{4})$')
_NUM = r'-?\d+(?:\.\d+)?'
_INTERVAL_RE = re.compile(rf'({_NUM})\s*-\s*({_NUM})\s*°?\s*[CF]', re.I)
_BELOW_RE = re.compile(rf'({_NUM})\s*°?\s*[CF]\s*or\s+below', re.I)
_ABOVE_RE = re.compile(rf'({_NUM})\s*°?\s*[CF]\s*or\s+higher', re.I)
_SINGLE_RE = re.compile(rf'({_NUM})\s*°?\s*[CF]', re.I)
_BARE_RE = re.compile(rf'({_NUM})')


def event_date(event: str) -> str | None:
    match = EVENT_DATE_RE.search(str(event or '').lower())
    if not match:
        return None
    month = MONTHS.get(match.group(1))
    if month is None:
        return None
    try:
        day = int(match.group(2))
        year = int(match.group(3))
    except ValueError:
        return None
    try:
        return dt.date(year, month, day).isoformat()
    except ValueError:
        return None


def _expand_paths(paths: Iterable[str | os.PathLike[str]]) -> list[Path]:
    out: list[Path] = []
    seen: set[str] = set()
    for raw in paths:
        text = str(raw)
        matches = sorted(glob.glob(text))
        if not matches and Path(text).exists():
            matches = [text]
        for match in matches:
            path = Path(match)
            key = str(path.resolve())
            if path.is_file() and key not in seen:
                seen.add(key)
                out.append(path)
    return out


def _finite_positive(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def collect_target_buys(
    paths: Iterable[str | os.PathLike[str]], *,
    start_date: str,
    end_date: str,
    wallet: str = TARGET_WALLET,
) -> list[dict[str, Any]]:
    """Collect one earliest observed BUY per target event/condition."""
    wallet = str(wallet).lower()
    start_date = str(start_date)
    end_date = str(end_date)
    seen: set[tuple[Any, ...]] = set()
    by_condition: dict[tuple[str, str], dict[str, Any]] = {}
    for path in _expand_paths(paths):
        with path.open(encoding='utf-8') as handle:
            for lineno, line in enumerate(handle, 1):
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
                day = event_date(event)
                if day is None or not (start_date <= day <= end_date):
                    continue
                cond = str(row.get('conditionId') or '').lower()
                timestamp = _finite_positive(row.get('timestamp'))
                if not cond or timestamp is None:
                    continue
                key = (
                    str(row.get('transactionHash') or ''),
                    cond,
                    str(row.get('price') or ''),
                    str(row.get('size') or ''),
                    timestamp,
                )
                if key in seen:
                    continue
                seen.add(key)
                record = {
                    'event': event,
                    'cond': cond,
                    'first_ts': int(timestamp),
                    'first_price': row.get('price'),
                    'first_size': row.get('size'),
                    'first_side': str(row.get('outcome') or '').lower() or None,
                    'title': row.get('title') or '',
                    'transaction_hash': row.get('transactionHash') or None,
                    'source_file': str(path),
                    'source_line': lineno,
                }
                group_key = (event, cond)
                old = by_condition.get(group_key)
                if old is None or record['first_ts'] < old['first_ts']:
                    by_condition[group_key] = record
    return sorted(by_condition.values(), key=lambda row: (row['event'], row['cond']))


def bucket_sort_key(label: str) -> tuple[float, int, float, str]:
    """Order weather ladder labels from cold/low to warm/high."""
    text = str(label or '').strip()
    match = _INTERVAL_RE.search(text)
    if match:
        lo, hi = float(match.group(1)), float(match.group(2))
        return (lo, 1, hi, text)
    match = _BELOW_RE.search(text)
    if match:
        value = float(match.group(1))
        return (value, 0, value, text)
    match = _ABOVE_RE.search(text)
    if match:
        value = float(match.group(1))
        return (value, 2, value, text)
    match = _SINGLE_RE.search(text)
    if match:
        value = float(match.group(1))
        return (value, 1, value, text)
    match = _BARE_RE.search(text)
    if match:
        value = float(match.group(1))
        return (value, 1, value, text)
    return (math.inf, 9, math.inf, text)


def metadata_from_snapshot_rows(
    event: str,
    rows: Iterable[dict[str, Any]], *,
    metadata_ts: float | None = None,
    source: str = 'universe_hist',
) -> dict[str, Any]:
    """Turn a universe-history snapshot into a stable event ladder."""
    unique: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        cond = str(row.get('conditionId') or '').lower()
        if cond and cond not in unique:
            unique[cond] = row
    ordered = sorted(unique.values(), key=lambda row: bucket_sort_key(row.get('bucket') or ''))
    markets = [
        {
            'idx': index,
            'conditionId': str(row.get('conditionId')).lower(),
            'title': str(row.get('bucket') or ''),
        }
        for index, row in enumerate(ordered)
    ]
    end = next((row.get('end') for row in ordered if row.get('end')), None)
    return {
        'slug': str(event),
        'endDate': end,
        'metadata_ts': float(metadata_ts) if metadata_ts is not None else None,
        'metadata_source': source,
        'markets': markets,
    }


def _load_static_metadata(paths: Iterable[str | os.PathLike[str]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for path in _expand_paths(paths):
        try:
            doc = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            continue
        items: list[tuple[str, dict[str, Any]]] = []
        if isinstance(doc, dict) and isinstance(doc.get('events'), dict):
            items = [(str(key), value) for key, value in doc['events'].items()
                     if isinstance(value, dict)]
        elif isinstance(doc, dict) and isinstance(doc.get('events'), list):
            items = [(str(value.get('slug') or value.get('event') or ''), value)
                     for value in doc['events'] if isinstance(value, dict)]
        elif isinstance(doc, dict) and isinstance(doc.get('markets'), list):
            items = [(str(doc.get('slug') or doc.get('event') or path.stem), doc)]
        elif isinstance(doc, list):
            items = [(str(value.get('slug') or value.get('event') or ''), value)
                     for value in doc if isinstance(value, dict)]
        for event, meta in items:
            if not event or not isinstance(meta.get('markets'), list):
                continue
            markets = []
            for index, market in enumerate(meta['markets']):
                if not isinstance(market, dict):
                    continue
                cond = str(market.get('conditionId') or '').lower()
                if not cond:
                    continue
                markets.append({
                    'idx': index,
                    'conditionId': cond,
                    'title': str(market.get('title') or market.get('bucket') or ''),
                })
            if markets:
                normalized = dict(meta)
                normalized['slug'] = event
                normalized['markets'] = markets
                normalized['metadata_source'] = 'static_metadata'
                out[event] = normalized
    return out


def _condition_set(meta: dict[str, Any]) -> set[str]:
    return {
        str(market.get('conditionId') or '').lower()
        for market in meta.get('markets') or []
        if market.get('conditionId')
    }


def _coverage_for(meta: dict[str, Any], target_conds: set[str], min_buckets: int) -> bool:
    return (
        len(meta.get('markets') or []) >= int(min_buckets)
        and target_conds <= _condition_set(meta)
    )


def _scan_universe_history(
    path: str | os.PathLike[str],
    *,
    target_conditions: dict[str, set[str]],
    cutoffs: dict[str, float],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Return best pre-cutoff and best full ladder per needed event."""
    needed = set(target_conditions)
    best_pre: dict[str, dict[str, Any]] = {}
    best_full: dict[str, dict[str, Any]] = {}
    path = Path(path)
    if not needed or not path.is_file():
        return best_pre, best_full
    with path.open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            ts = _finite_positive(payload.get('ts'))
            if ts is None:
                continue
            grouped: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
            for row in payload.get('rows') or []:
                if not isinstance(row, dict):
                    continue
                event = str(row.get('event') or '')
                if event in needed and row.get('conditionId'):
                    grouped[event].append(row)
            for event, rows in grouped.items():
                candidate = {'ts': ts, 'rows': rows}
                full = best_full.get(event)
                if full is None or len(rows) > len(full['rows']):
                    best_full[event] = candidate
                if ts <= cutoffs[event] + 1e-12:
                    pre = best_pre.get(event)
                    if pre is None or len(rows) > len(pre['rows']):
                        best_pre[event] = candidate
    return best_pre, best_full


def _render_readme(summary: dict[str, Any]) -> str:
    lines = [
        '# Target Behavior Sample',
        '',
        '> Research-only sample. No settlement outcome, winner, or PnL is read.',
        '',
        f"- date range: `{summary['start_date']}` to `{summary['end_date']}`",
        f"- target events kept: **{summary['kept_events']}**",
        f"- target conditions: **{summary['target_conditions']}**",
        f"- activity rows: **{summary['activity_rows']}**",
        f"- dropped events: **{sum(summary['dropped_events'].values())}**",
        '',
        '## Metadata sources',
        '',
    ]
    for source, count in sorted(summary['metadata_source_counts'].items()):
        lines.append(f'- `{source}`: {count}')
    lines += [
        '',
        '## Drop reasons',
        '',
    ]
    for reason, count in sorted(summary['dropped_events'].items()):
        lines.append(f'- `{reason}`: {count}')
    lines += [
        '',
        '## Boundary',
        '',
        '- The selected set is the set of conditions with an observed target BUY.',
        '- The event cutoff is the earliest observed target BUY.',
        '- Static metadata is preferred; otherwise the full ladder is reconstructed from `universe_hist`.',
        '- A reconstructed ladder may include markets first observed after the cutoff; it is flagged.',
        '- This file does not claim that the reconstructed metadata is a complete order-submission state.',
        '',
    ]
    return '\n'.join(lines)


def build_sample(
    *,
    activity_paths: Iterable[str | os.PathLike[str]],
    static_metadata_paths: Iterable[str | os.PathLike[str]],
    universe_hist_path: str | os.PathLike[str],
    start_date: str,
    end_date: str,
    output_dir: str | os.PathLike[str],
    min_buckets: int = 6,
    wallet: str = TARGET_WALLET,
) -> dict[str, Any]:
    """Build and write the target-row and event-metadata sample."""
    activity_rows = collect_target_buys(
        activity_paths, start_date=start_date, end_date=end_date, wallet=wallet)
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in activity_rows:
        by_event[row['event']].append(row)
    if not by_event:
        raise ValueError('no target BUY rows in the requested date range')

    target_conditions = {
        event: {row['cond'] for row in rows} for event, rows in by_event.items()
    }
    cutoffs = {
        event: min(row['first_ts'] for row in rows)
        for event, rows in by_event.items()
    }
    static = _load_static_metadata(static_metadata_paths)
    metadata: dict[str, dict[str, Any]] = {}
    metadata_sources: dict[str, str] = {}
    dropped: collections.Counter[str] = collections.Counter()

    need_history: set[str] = set()
    for event, conds in target_conditions.items():
        candidate = static.get(event)
        if candidate and _coverage_for(candidate, conds, min_buckets):
            metadata[event] = candidate
            metadata_sources[event] = 'static_metadata'
        else:
            need_history.add(event)

    best_pre, best_full = _scan_universe_history(
        universe_hist_path,
        target_conditions={event: target_conditions[event] for event in need_history},
        cutoffs=cutoffs,
    )
    for event in sorted(need_history):
        conds = target_conditions[event]
        pre = best_pre.get(event)
        full = best_full.get(event)
        chosen = None
        source = None
        if pre is not None:
            candidate = metadata_from_snapshot_rows(
                event, pre['rows'], metadata_ts=pre['ts'],
                source='universe_hist_pre_cutoff')
            if _coverage_for(candidate, conds, min_buckets):
                chosen, source = candidate, 'universe_hist_pre_cutoff'
        if chosen is None and full is not None:
            candidate = metadata_from_snapshot_rows(
                event, full['rows'], metadata_ts=full['ts'],
                source='universe_hist_full_ladder')
            if _coverage_for(candidate, conds, min_buckets):
                chosen, source = candidate, 'universe_hist_full_ladder'
        if chosen is None:
            static_candidate = static.get(event)
            candidates = [pre, full]
            available = next((item for item in candidates if item is not None), None)
            if available is None:
                probe = static_candidate
            else:
                probe = metadata_from_snapshot_rows(
                    event, available['rows'], metadata_ts=available['ts'],
                    source='universe_hist_probe')
            if probe is None:
                dropped['missing_metadata'] += 1
            elif not conds <= _condition_set(probe):
                dropped['missing_target_conditions'] += 1
            else:
                dropped['too_few_buckets'] += 1
            continue
        metadata[event] = chosen
        metadata_sources[event] = source

    kept_events = sorted(event for event in metadata if event in by_event)
    kept_rows = [row for event in kept_events for row in by_event[event]]
    kept_meta = {event: metadata[event] for event in kept_events}
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / 'target_rows.json').write_text(
        json.dumps({'rows': kept_rows}, indent=2, ensure_ascii=False, allow_nan=False) + '\n',
        encoding='utf-8')
    (output_dir / 'metadata.json').write_text(
        json.dumps({'events': kept_meta}, indent=2, ensure_ascii=False, allow_nan=False) + '\n',
        encoding='utf-8')
    source_counts = collections.Counter(metadata_sources.values())
    summary = {
        'kind': 'target_behavior_sample',
        'start_date': start_date,
        'end_date': end_date,
        'activity_paths': [str(path) for path in _expand_paths(activity_paths)],
        'static_metadata_paths': [str(path) for path in _expand_paths(static_metadata_paths)],
        'universe_hist_path': str(universe_hist_path),
        'min_buckets': int(min_buckets),
        'activity_rows': len(activity_rows),
        'kept_events': len(kept_events),
        'kept_event_names': kept_events,
        'target_conditions': sum(len(by_event[event]) for event in kept_events),
        'metadata_sources': {event: metadata_sources[event] for event in kept_events},
        'metadata_source_counts': dict(sorted(source_counts.items())),
        'dropped_events': dict(sorted(dropped.items())),
        'limitations': [
            'The selected set is observed BUY fills, not an intended order set.',
            'The earliest BUY is a proxy for decision time.',
            'Reconstructed ladders may use markets first observed after the cutoff.',
            'No settlement, winner, or PnL is read.',
        ],
    }
    (output_dir / 'sample_summary.json').write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False) + '\n',
        encoding='utf-8')
    (output_dir / 'README.md').write_text(_render_readme(summary), encoding='utf-8')
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activity', action='append', required=True,
                        help='activity JSONL path or glob; repeatable')
    parser.add_argument('--static-metadata', action='append', default=[],
                        help='static event metadata path or glob; repeatable')
    parser.add_argument('--universe-hist', required=True)
    parser.add_argument('--start-date', required=True)
    parser.add_argument('--end-date', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--min-buckets', type=int, default=6)
    args = parser.parse_args()
    summary = build_sample(
        activity_paths=args.activity,
        static_metadata_paths=args.static_metadata,
        universe_hist_path=args.universe_hist,
        start_date=args.start_date,
        end_date=args.end_date,
        output_dir=args.output_dir,
        min_buckets=args.min_buckets,
    )
    print(json.dumps({
        'kept_events': summary['kept_events'],
        'target_conditions': summary['target_conditions'],
        'metadata_source_counts': summary['metadata_source_counts'],
        'dropped_events': summary['dropped_events'],
    }, indent=2))


if __name__ == '__main__':
    main()
