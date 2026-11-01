#!/usr/bin/env python3
"""Frozen event-level probability-side pair backtest.

The strategy is intentionally not a price-band rule:

1. at 30 hours before event end, select the contiguous 5-bucket window with
   the largest sum of decision-time YES mids;
2. for each selected condition, quote the cheaper side first: YES when the
   decision-time YES mid is <= 0.50, otherwise NO;
3. after a first fill, allow the opposite side only when the resulting pair
   cost is <= 1.00 - 0.01;
4. merge matched shares immediately and hold residual inventory to settlement.

This runner does not model conversion, queue position, or account-confirmed
fills. It is research-only and cannot promote a strategy to production.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import datetime as dt
import hashlib
import json
import math
import os
import statistics
import sys
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import book_tape  # noqa: E402
import event_range_pair_pilot as pilot  # noqa: E402
import fill_model as fm  # noqa: E402
import pmlib  # noqa: E402

EPS = 1e-9
DEFAULT_PREREG = ROOT / 'data/research/probability_side_pair_2026-10-26_30/PREREG.json'
DEFAULT_FROZEN = ROOT / 'data/research/probability_side_pair_2026-10-26_30/frozen'
DEFAULT_OUTPUT = ROOT / 'data/research/probability_side_pair_2026-10-26_30/result.json'
DEFAULT_MARKDOWN = ROOT / 'data/research/probability_side_pair_2026-10-26_30/RESULT.md'


def parse_epoch(value: str) -> float:
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_prereg(path: str | Path, expected_sha256: str | None = None) -> dict[str, Any]:
    path = Path(path)
    raw = path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    sidecar = Path(str(path) + '.sha256')
    if sidecar.exists():
        expected = sidecar.read_text(encoding='utf-8').split()[0].strip()
        if expected != actual:
            raise ValueError(f'prereg sidecar mismatch: {expected} != {actual}')
    if expected_sha256 is not None and expected_sha256 != actual:
        raise ValueError(f'prereg hash mismatch: {expected_sha256} != {actual}')
    doc = json.loads(raw)
    if doc.get('status') != 'FROZEN_BEFORE_RUN':
        raise ValueError('prereg status must be FROZEN_BEFORE_RUN')
    return doc


def build_causal_catalog(
    universe_hist: str | Path,
    start_date: str,
    end_date: str,
    decision_hours_before_end: float,
) -> list[dict[str, Any]]:
    """Build an event catalog using only rows visible at each decision time."""
    decision_seconds = float(decision_hours_before_end) * 3600.0
    events: dict[str, dict[str, Any]] = {}
    for _lineno, snapshot in pmlib.iter_jsonl(
        str(universe_hist), strict=False, require_object=True
    ):
        try:
            snapshot_ts = float(snapshot.get('ts'))
        except (TypeError, ValueError, OverflowError):
            continue
        rows = snapshot.get('rows')
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            slug = str(row.get('event') or '')
            if 'highest-temperature' not in slug:
                continue
            end = str(row.get('end') or '')
            day = end[:10]
            if not day or day < start_date or day > end_date:
                continue
            cond = str(row.get('conditionId') or '').lower()
            yes = str(row.get('yes') or '')
            no = str(row.get('no') or '')
            bucket = str(row.get('bucket') or '')
            if not cond or not yes or not no or not bucket:
                continue
            try:
                end_ts = parse_epoch(end)
            except (TypeError, ValueError, OverflowError):
                continue
            decision_ts = end_ts - decision_seconds
            if snapshot_ts > decision_ts + EPS:
                continue
            event = events.setdefault(slug, {
                'event': slug,
                'city': pilot.city_from_event(slug),
                'end': end,
                'end_ts': end_ts,
                'decision_ts': decision_ts,
                'rows': {},
            })
            if end_ts != event['end_ts']:
                raise ValueError(f'{slug}: inconsistent end timestamps')
            previous = event['rows'].get(cond)
            if previous is None or snapshot_ts >= previous[0]:
                event['rows'][cond] = (snapshot_ts, {
                    'cond': cond,
                    'bucket': bucket,
                    'yes': yes,
                    'no': no,
                    'end': end,
                })

    out: list[dict[str, Any]] = []
    for slug, event in events.items():
        parsed = []
        for _snapshot_ts, row in event['rows'].values():
            value = pilot.bucket_value(row['bucket'])
            if value is not None:
                parsed.append((value, row['bucket'], row['cond'], row))
        parsed.sort(key=lambda item: (item[0], item[1], item[2]))
        if len(parsed) < 5:
            continue
        markets = []
        for idx, (_value, _bucket, _cond, row) in enumerate(parsed):
            markets.append({
                'idx': idx,
                'title': row['bucket'],
                'bucket': row['bucket'],
                'conditionId': row['cond'],
                'cond': row['cond'],
                'yes': row['yes'],
                'no': row['no'],
            })
        out.append({
            'event': slug,
            'city': event['city'],
            'end': event['end'],
            'end_ts': event['end_ts'],
            'decision_ts': event['decision_ts'],
            'markets': markets,
        })
    out.sort(key=lambda event: (event['end_ts'], event['event']))
    return out


def asset_map_from_catalog(events: Iterable[dict[str, Any]]) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for event in events:
        for market in event.get('markets') or []:
            cond = str(market.get('conditionId') or '').lower()
            for leg in ('yes', 'no'):
                token = str(market.get(leg) or '')
                if not token or not cond:
                    continue
                mapping = (cond, leg)
                previous = out.get(token)
                if previous is not None and previous != mapping:
                    raise ValueError(f'ambiguous token mapping for {token}')
                out[token] = mapping
    return out


def _write_jsonl_row(handle, row: dict[str, Any]) -> None:
    handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n')


def freeze_sample(
    prereg: dict[str, Any],
    *,
    out_dir: str | Path = DEFAULT_FROZEN,
) -> dict[str, Any]:
    """Freeze the causal catalog and the tape slice used by the backtest."""
    data = prereg['data']
    sample = prereg['sample']
    rule = prereg['decision_rule']
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    events = build_causal_catalog(
        ROOT / data['catalog_source'],
        sample['start_date'],
        sample['end_date'],
        float(rule['decision_hours_before_end']),
    )
    if not events:
        raise ValueError('causal catalog is empty')
    conditions = {
        str(market['conditionId']).lower()
        for event in events for market in event['markets']
    }
    asset_map = asset_map_from_catalog(events)
    min_decision = min(float(event['decision_ts']) for event in events)
    max_end = max(float(event['end_ts']) for event in events)
    min_ts = min_decision - float(rule['max_book_age_seconds']) * 2.0
    max_ts = max_end

    def source_stat(path: str | Path) -> dict[str, Any]:
        p = ROOT / path
        st = p.stat()
        return {'path': str(path), 'size': st.st_size, 'mtime_ns': st.st_mtime_ns}

    watched = [
        data['catalog_source'], data['books_source'], data['empty_books_source'],
        data['gt_source'], data['trades_source'], data['settled_source'],
    ]
    pyes_source = data.get('pyes_source')
    if pyes_source:
        watched.append(pyes_source)
    before = {path: source_stat(path) for path in watched}

    catalog_path = out / 'catalog.json'
    catalog_path.write_text(json.dumps({
        'generated': dt.datetime.now(dt.timezone.utc).isoformat(),
        'source': data['catalog_source'],
        'sample': sample,
        'decision_hours_before_end': float(rule['decision_hours_before_end']),
        'events': events,
    }, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    numeric_path = out / 'books.jsonl'
    empty_path = out / 'books_empty.jsonl'
    book_counts = {'books': 0, 'empty': 0}
    with numeric_path.open('w', encoding='utf-8') as numeric, empty_path.open('w', encoding='utf-8') as empty:
        for _source, _lineno, book in book_tape.iter_rows(
            str(ROOT / data['books_source']),
            empty_path=str(ROOT / data['empty_books_source']),
            strict=False,
        ):
            cond = str(book.get('cond') or '').lower()
            if cond not in conditions:
                continue
            ts = _finite(book.get('ts'))
            if ts is None or ts < min_ts - EPS or ts > max_ts + EPS:
                continue
            if book.get('empty') is True:
                _write_jsonl_row(empty, book)
                book_counts['empty'] += 1
            else:
                _write_jsonl_row(numeric, book)
                book_counts['books'] += 1

    print_counts: dict[str, int] = {}
    for key, source_path in (('gt', data['gt_source']), ('trades', data['trades_source'])):
        target = out / f'{key}.jsonl'
        count = 0
        with target.open('w', encoding='utf-8') as handle:
            for _lineno, row in pmlib.iter_jsonl(
                str(ROOT / source_path), strict=False, require_object=True
            ):
                asset = str(row.get('asset') or '')
                if asset not in asset_map:
                    continue
                ts = _finite(row.get('ts'))
                if ts is None or ts < min_ts - EPS or ts > max_ts + EPS:
                    continue
                _write_jsonl_row(handle, row)
                count += 1
        print_counts[key] = count

    settled_raw = json.loads((ROOT / data['settled_source']).read_text(encoding='utf-8'))
    settled = {
        str(cond).lower(): row for cond, row in settled_raw.items()
        if str(cond).lower() in conditions
    }
    settled_path = out / 'settled.json'
    settled_path.write_text(json.dumps(settled, indent=2, sort_keys=True) + '\n', encoding='utf-8')

    pyes_count = None
    pyes_path = out / 'pyes_ledger.jsonl'
    if pyes_source:
        pyes_count = 0
        with pyes_path.open('w', encoding='utf-8') as handle:
            for _lineno, row in pmlib.iter_jsonl(
                str(ROOT / pyes_source), strict=False, require_object=True
            ):
                cond = str(row.get('cond') or '').lower()
                ts = _finite(row.get('ts'))
                if cond not in conditions or ts is None:
                    continue
                if ts < min_ts - EPS or ts > max_ts + EPS:
                    continue
                _write_jsonl_row(handle, row)
                pyes_count += 1

    after = {path: source_stat(path) for path in watched}
    manifest = {
        'kind': 'probability_side_pair_frozen_sample_v1',
        'prereg_sha256': hashlib.sha256(Path(prereg.get('_path', '')).read_bytes()).hexdigest()
        if prereg.get('_path') and Path(prereg['_path']).exists() else None,
        'sample': sample,
        'time_range': {'min_ts': min_ts, 'max_ts': max_ts},
        'events': len(events),
        'conditions': len(conditions),
        'books': book_counts,
        'prints': print_counts,
        'settled_conditions': len(settled),
        'pyes_rows': pyes_count,
        'source_before': before,
        'source_after': after,
        'source_changed_during_freeze': before != after,
        'frozen_sha256': {
            'catalog.json': sha256_file(catalog_path),
            'books.jsonl': sha256_file(numeric_path),
            'books_empty.jsonl': sha256_file(empty_path),
            'gt.jsonl': sha256_file(out / 'gt.jsonl'),
            'trades.jsonl': sha256_file(out / 'trades.jsonl'),
            'settled.json': sha256_file(settled_path),
            **({'pyes_ledger.jsonl': sha256_file(pyes_path)}
               if pyes_count is not None else {}),
        },
        'limitations': [
            'The source tape is live; the frozen slice is the evidence.',
            'Source files may have changed after the frozen time range was captured.',
        ],
    }
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return manifest


def load_frozen_sample(frozen_dir: str | Path = DEFAULT_FROZEN) -> dict[str, Any]:
    frozen = Path(frozen_dir)
    catalog = json.loads((frozen / 'catalog.json').read_text(encoding='utf-8'))
    events = catalog.get('events')
    if not isinstance(events, list) or not events:
        raise ValueError('frozen catalog has no events')
    for event in events:
        for market in event.get('markets') or []:
            market.setdefault('cond', str(market.get('conditionId') or '').lower())
    asset_map = asset_map_from_catalog(events)
    conditions = {
        str(market['conditionId']).lower()
        for event in events for market in event['markets']
    }
    series, times = pilot.load_book_series(
        conditions,
        books_path=str(frozen / 'books.jsonl'),
        empty_path=str(frozen / 'books_empty.jsonl'),
    )
    prints = fm.load_prints(
        str(frozen / 'gt.jsonl'),
        str(frozen / 'trades.jsonl'),
        amap=asset_map,
        strict=False,
    )
    settled = json.loads((frozen / 'settled.json').read_text(encoding='utf-8'))
    pyes_path = frozen / 'pyes_ledger.jsonl'
    pyes_rows = pmlib.load_pyes_ledger(str(pyes_path), conds=conditions, strict=True) if pyes_path.exists() else []
    manifest = json.loads((frozen / 'manifest.json').read_text(encoding='utf-8'))
    return {
        'events': events,
        'series': series,
        'times': times,
        'prints': prints,
        'settled': settled,
        'asset_map': asset_map,
        'pyes_rows': pyes_rows,
        'manifest': manifest,
    }


def side_for_mid(yes_mid: Any, threshold: float = 0.50) -> str:
    value = _finite(yes_mid)
    if value is None:
        raise ValueError('yes_mid must be finite')
    return 'yes' if value <= float(threshold) + EPS else 'no'


def index_pyes_rows(rows: Iterable[dict[str, Any]]) -> dict[str, list[tuple[float, float]]]:
    out: dict[str, list[tuple[float, float]]] = collections.defaultdict(list)
    for row in rows:
        cond = str(row.get('cond') or '').lower()
        ts = _finite(row.get('ts'))
        p = _finite(row.get('p'))
        if cond and ts is not None and p is not None and 0.0 <= p <= 1.0:
            out[cond].append((ts, p))
    for values in out.values():
        values.sort()
    return dict(out)


def latest_fair_yes(
    index: dict[str, list[tuple[float, float]]],
    cond: str,
    decision_ts: float,
    max_age: float,
) -> float | None:
    values = index.get(str(cond).lower())
    if not values:
        return None
    pos = bisect.bisect_right(values, (float(decision_ts), float('inf'))) - 1
    if pos < 0:
        return None
    ts, p = values[pos]
    if float(decision_ts) - ts > float(max_age) + EPS:
        return None
    return p


def fair_side_for_mid(
    market_yes_mid: Any,
    fair_yes: Any,
    min_abs_edge: float,
) -> tuple[str | None, float]:
    market = _finite(market_yes_mid)
    fair = _finite(fair_yes)
    threshold = float(min_abs_edge)
    if market is None or fair is None:
        raise ValueError('market_yes_mid and fair_yes must be finite')
    yes_edge = fair - market
    no_edge = market - fair
    if yes_edge >= threshold - EPS:
        return 'yes', yes_edge
    if no_edge >= threshold - EPS:
        return 'no', no_edge
    return None, yes_edge


def select_policy_events(
    events: list[dict[str, Any]],
    series: dict[str, list[tuple[float, dict | None]]],
    times: dict[str, list[float]],
    prereg: dict[str, Any],
    pyes_index: dict[str, list[tuple[float, float]]] | None = None,
) -> list[dict[str, Any]]:
    rule = prereg['decision_rule']
    threshold = float(prereg['first_leg_rule']['side_threshold_yes_mid'])
    fair_rule = prereg.get('fair_value_rule') or {}
    fair_enabled = bool(fair_rule.get('enabled'))
    fair_max_age = float(fair_rule.get('max_age_seconds', 3600.0))
    fair_min_edge = float(fair_rule.get('min_abs_edge', 0.0))
    selected_events = []
    for event in events:
        selected = pilot.select_range(
            event, series, times, float(event['decision_ts']),
            int(rule['range_size']), float(rule['min_book_coverage']),
            float(rule['max_book_age_seconds']),
        )
        if selected is None:
            continue
        allowed = {}
        filtered_rows = []
        for row in selected['selected']:
            cond = row['cond']
            if fair_enabled:
                if pyes_index is None:
                    raise ValueError('fair_value_rule requires pyes_index')
                fair = latest_fair_yes(pyes_index, cond, float(event['decision_ts']), fair_max_age)
                if fair is None:
                    continue
                side, edge = fair_side_for_mid(row['decision_yes_mid'], fair, fair_min_edge)
                if side is None:
                    continue
                row = dict(row, fair_yes=fair, fair_edge=edge, fair_side=side)
            else:
                side = side_for_mid(row['decision_yes_mid'], threshold)
            filtered_rows.append(row)
            allowed[cond] = side
        if not filtered_rows:
            continue
        filtered_selected = dict(selected)
        filtered_selected['selected'] = filtered_rows
        selected_events.append({
            'event': event,
            'selected': filtered_selected,
            'allowed_first_sides': allowed,
        })
    return selected_events


def _date_of(event: dict[str, Any]) -> str:
    return str(event['end'])[:10]


def _summarize_events(results: list[dict[str, Any]]) -> dict[str, Any]:
    with_fills = [row for row in results if int(row.get('fills') or 0) > 0]
    aggregate = pilot.aggregate(results)
    aggregate['unresolved_shares'] = sum(
        float(row.get('unresolved_shares') or 0.0) for row in with_fills
    )
    aggregate['unresolved_yes_shares'] = sum(
        float(row.get('unresolved_yes_shares') or 0.0) for row in with_fills
    )
    aggregate['unresolved_no_shares'] = sum(
        float(row.get('unresolved_no_shares') or 0.0) for row in with_fills
    )
    aggregate['all_unresolved_win_total'] = (
        aggregate['net_pnl'] + aggregate['unresolved_shares'] - aggregate['unresolved_cost']
    )
    aggregate['all_unresolved_loss_total'] = (
        aggregate['net_pnl'] - aggregate['unresolved_cost']
    )
    aggregate['all_unresolved_win_unit_c'] = (
        100.0 * aggregate['all_unresolved_win_total'] / aggregate['buy_shares']
        if aggregate['buy_shares'] else 0.0
    )
    aggregate['all_unresolved_loss_unit_c'] = (
        100.0 * aggregate['all_unresolved_loss_total'] / aggregate['buy_shares']
        if aggregate['buy_shares'] else 0.0
    )
    aggregate['completed_cycles'] = sum(
        int(row.get('completed_cycles') or 0) for row in with_fills
    )
    aggregate['unresolved_cost_fraction_of_buy_cost'] = (
        aggregate['unresolved_cost'] / aggregate['buy_cost']
        if aggregate['buy_cost'] else 0.0
    )
    event_values = [float(row['net_pnl']) for row in with_fills]
    win_values = [
        float(row['net_pnl']) + float(row.get('unresolved_shares') or 0.0)
        - float(row.get('unresolved_cost') or 0.0)
        for row in with_fills
    ]
    aggregate['net_pnl_event_ci95'] = list(pilot.bootstrap_ci(event_values))
    aggregate['all_unresolved_win_event_ci95'] = list(pilot.bootstrap_ci(win_values))
    return aggregate


def _date_summary(results: list[dict[str, Any]], expected_dates: list[str]) -> dict[str, Any]:
    by_date: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in results:
        by_date[_date_of(row)].append(row)
    out = {}
    for day in expected_dates:
        rows = by_date.get(day, [])
        agg = _summarize_events(rows)
        out[day] = {
            'eligible_events': len(rows),
            'events_with_fills': agg['events_with_fills'],
            'fills': agg['fills'],
            'buy_cost': agg['buy_cost'],
            'net_pnl': agg['net_pnl'],
            'unresolved_cost': agg['unresolved_cost'],
            'unresolved_shares': agg['unresolved_shares'],
            'unresolved_yes_shares': agg['unresolved_yes_shares'],
            'unresolved_no_shares': agg['unresolved_no_shares'],
            'all_unresolved_win_total': agg['all_unresolved_win_total'],
            'all_unresolved_loss_total': agg['all_unresolved_loss_total'],
            'peak_open_cost': agg['peak_aggregate_open_cost'],
        }
    return out


def _coverage(
    selected_events: list[dict[str, Any]],
    settled: dict[str, Any],
) -> dict[str, Any]:
    total = 0
    resolved = 0
    full_events = 0
    for item in selected_events:
        conds = [row['cond'] for row in item['selected']['selected']]
        total += len(conds)
        n = sum(cond in settled for cond in conds)
        resolved += n
        if n == len(conds):
            full_events += 1
    return {
        'selected_conditions': total,
        'resolved_selected_conditions': resolved,
        'selected_settlement_coverage': resolved / total if total else 0.0,
        'events_with_full_selected_settlement': full_events,
        'eligible_events': len(selected_events),
        'full_event_settlement_coverage': (
            full_events / len(selected_events) if selected_events else 0.0
        ),
    }


def _prints_by_condition(
    prints: list[dict[str, Any]],
    asset_map: dict[str, tuple[str, str]],
) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in prints:
        cond = str(row.get('cond') or '').lower()
        if not cond:
            mapped = asset_map.get(str(row.get('asset') or ''))
            if mapped:
                cond = str(mapped[0]).lower()
        if cond:
            out[cond].append(row)
    for rows in out.values():
        rows.sort(key=lambda row: (float(row['ts']), str(row.get('asset') or '')))
    return dict(out)


def _simulate_selected(
    selected_events: list[dict[str, Any]],
    series: dict[str, list[tuple[float, dict | None]]],
    times: dict[str, list[float]],
    prints: list[dict[str, Any]],
    settled: dict[str, Any],
    asset_map: dict[str, tuple[str, str]],
    prereg: dict[str, Any],
    *,
    allowed_override: str | None = None,
    pair_cap_override: float | None = None,
    fee_per_share: float = 0.0,
    fill_fraction: float = 1.0,
    size_shares: float | None = None,
    scales: dict[str, float] | None = None,
    prints_by_cond: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    quote_rule = prereg['first_leg_rule']
    pair_rule = prereg['pair_rule']
    caps = prereg['caps']
    base_size = float(quote_rule['size_shares']) if size_shares is None else float(size_shares)
    pair_cap = float(pair_rule['pair_cap']) if pair_cap_override is None else float(pair_cap_override)
    min_pair_edge = 0.0 if pair_cap_override == 0.0 else float(pair_rule['min_pair_edge'])
    cycle_reset = bool(pair_rule.get('cycle_reset', False))
    max_cycles = pair_rule.get('max_cycles')
    results = []
    for item in selected_events:
        event = item['event']
        selected = item['selected']
        day = _date_of(event)
        scale = float(scales[day]) if scales is not None else 1.0
        if allowed_override == 'yes':
            allowed = {row['cond']: 'yes' for row in selected['selected']}
        elif allowed_override == 'no':
            allowed = {row['cond']: 'no' for row in selected['selected']}
        elif allowed_override == 'both':
            allowed = None
        else:
            allowed = item['allowed_first_sides']
        if prints_by_cond is None:
            event_prints = prints
        else:
            event_prints = []
            for row in selected['selected']:
                event_prints.extend(prints_by_cond.get(row['cond'], []))
            event_prints.sort(key=lambda row: (float(row['ts']), str(row.get('asset') or '')))
        results.append(pilot.simulate_event(
            event, selected, series, times, event_prints, settled, asset_map,
            size_shares=base_size * scale,
            pair_cap=pair_cap,
            min_pair_edge=min_pair_edge,
            event_cap=float(caps['event_open_cost_usd']),
            max_book_age=float(prereg['decision_rule']['max_book_age_seconds']),
            fee_per_share=float(fee_per_share),
            fill_fraction=float(fill_fraction),
            entry_min_hours_before_end=float(quote_rule['entry_window_hours'][0]),
            entry_max_hours_before_end=float(quote_rule['entry_window_hours'][1]),
            allowed_first_sides=allowed,
            cycle_reset=cycle_reset,
            max_cycles=max_cycles,
        ))
    return results


def run_policy(
    events: list[dict[str, Any]],
    series: dict[str, list[tuple[float, dict | None]]],
    times: dict[str, list[float]],
    prints: list[dict[str, Any]],
    settled: dict[str, Any],
    asset_map: dict[str, tuple[str, str]],
    prereg: dict[str, Any],
    *,
    allowed_override: str | None = None,
    pair_cap_override: float | None = None,
    fee_per_share: float = 0.0,
    fill_fraction: float = 1.0,
    fixed_scales: dict[str, float] | None = None,
    prints_by_cond: dict[str, list[dict[str, Any]]] | None = None,
    pyes_index: dict[str, list[tuple[float, float]]] | None = None,
) -> dict[str, Any]:
    selected_events = select_policy_events(events, series, times, prereg, pyes_index=pyes_index)
    if not selected_events:
        raise ValueError('no events pass the frozen selection rule')
    expected_dates = sorted({_date_of(item['event']) for item in selected_events})
    if fixed_scales is None:
        unscaled_results = _simulate_selected(
            selected_events, series, times, prints, settled, asset_map, prereg,
            allowed_override=allowed_override,
            pair_cap_override=pair_cap_override,
            fee_per_share=fee_per_share,
            fill_fraction=fill_fraction,
            prints_by_cond=prints_by_cond,
        )
        unscaled_dates = _date_summary(unscaled_results, expected_dates)
        cap = float(prereg['caps']['total_open_cost_per_date_usd'])
        scales = {}
        for day, row in unscaled_dates.items():
            peak = float(row['peak_open_cost'] or 0.0)
            scales[day] = min(1.0, cap / peak) if peak > cap and peak > 0 else 1.0
    else:
        unscaled_results = None
        unscaled_dates = None
        scales = {day: float(fixed_scales.get(day, 1.0)) for day in expected_dates}
    results = _simulate_selected(
        selected_events, series, times, prints, settled, asset_map, prereg,
        allowed_override=allowed_override,
        pair_cap_override=pair_cap_override,
        fee_per_share=fee_per_share,
        fill_fraction=fill_fraction,
        scales=scales,
        prints_by_cond=prints_by_cond,
    )
    aggregate = _summarize_events(results)
    date_summary = _date_summary(results, expected_dates)
    coverage = _coverage(selected_events, settled)
    return {
        'eligible_events': len(selected_events),
        'selected_conditions': coverage['selected_conditions'],
        'coverage': coverage,
        'aggregate': aggregate,
        'date_summary': date_summary,
        'capacity': {
            'scales': scales,
            'scaled_peak_open_cost': max(
                (float(row['peak_open_cost']) * scales.get(day, 1.0)
                 for day, row in date_summary.items()),
                default=0.0,
            ),
            'unscaled_peak_open_cost': (
                max((float(row['peak_open_cost']) for row in unscaled_dates.values()), default=0.0)
                if unscaled_dates is not None else None
            ),
        },
        'unscaled_aggregate': _summarize_events(unscaled_results) if unscaled_results is not None else None,
        'unscaled_date_summary': unscaled_dates,
        'event_results': results,
    }


def evaluate_gates(
    prereg: dict[str, Any],
    primary: dict[str, Any],
    stress: dict[str, Any],
) -> tuple[dict[str, bool], str]:
    agg = primary['aggregate']
    coverage = primary['coverage']
    rule = prereg['pass_rule']
    dates = primary['date_summary']
    positive_dates = sum(float(row['net_pnl']) > 0 for row in dates.values())
    positive_date_pnls = [float(row['net_pnl']) for row in dates.values() if float(row['net_pnl']) > 0]
    max_positive_date_share = (
        max(positive_date_pnls) / agg['net_pnl']
        if agg['net_pnl'] > 0 and positive_date_pnls else None
    )
    fee = stress.get('fee_0.005', {}).get('aggregate', {}).get('net_pnl')
    fill = stress.get('fill_fraction_0.5', {}).get('aggregate', {}).get('net_pnl')
    gates = {
        'min_eligible_events': primary['eligible_events'] >= int(rule['min_eligible_events']),
        'min_events_with_fills': agg['events_with_fills'] >= int(rule['min_events_with_fills']),
        'min_fills': agg['fills'] >= int(rule['min_fills']),
        'min_selected_settlement_coverage': (
            coverage['selected_settlement_coverage'] >= float(rule['min_selected_settlement_coverage'])
        ),
        'min_base_net_pnl': agg['net_pnl'] > float(rule['min_base_net_pnl_usd_exclusive']),
        'min_all_unresolved_win_net_pnl': (
            agg['all_unresolved_win_total'] > float(rule['min_all_unresolved_win_net_pnl_usd_exclusive'])
        ),
        'min_event_bootstrap_ci95_low': (
            agg['net_pnl_event_ci95'][0] > float(rule['min_event_bootstrap_ci95_low_usd_exclusive'])
        ),
        'max_top5_event_share': (
            agg['top5_event_share'] is not None
            and agg['top5_event_share'] < float(rule['max_top5_event_share_exclusive'])
        ),
        'max_unresolved_cost_fraction': (
            agg['unresolved_cost_fraction_of_buy_cost']
            <= float(rule['max_unresolved_cost_fraction_of_buy_cost'])
        ),
        'min_fee_0_5c_net_pnl': fee is not None and fee > float(rule['min_fee_0_5c_net_pnl_usd_exclusive']),
        'min_fill_fraction_0_5_net_pnl': (
            fill is not None and fill > float(rule['min_fill_fraction_0_5_net_pnl_usd_exclusive'])
        ),
        'min_positive_dates': positive_dates >= int(rule['min_positive_dates']),
        'max_single_positive_date_share': (
            max_positive_date_share is not None
            and max_positive_date_share < float(rule['max_single_positive_date_share_exclusive'])
        ),
    }
    if 'min_all_unresolved_loss_net_pnl_usd_exclusive' in rule:
        gates['min_all_unresolved_loss_net_pnl'] = (
            agg['all_unresolved_loss_total']
            > float(rule['min_all_unresolved_loss_net_pnl_usd_exclusive'])
        )
    if 'min_fee_1c_net_pnl_usd_exclusive' in rule:
        fee1 = stress.get('fee_0.01', {}).get('aggregate', {}).get('net_pnl')
        gates['min_fee_1c_net_pnl'] = (
            fee1 is not None and fee1 > float(rule['min_fee_1c_net_pnl_usd_exclusive'])
        )
    data_ok = (
        gates['min_eligible_events']
        and gates['min_events_with_fills']
        and gates['min_fills']
        and gates['min_selected_settlement_coverage']
    )
    if not data_ok:
        verdict = 'DATA_BLOCKED'
    elif agg['net_pnl'] <= 0:
        verdict = 'REJECTED'
    elif all(gates.values()):
        verdict = 'SUPPORTED_FOR_FORWARD_PAPER_ONLY'
    else:
        verdict = 'INCONCLUSIVE'
    return gates, verdict


def _fmt_money(value: Any) -> str:
    number = _finite(value)
    return '—' if number is None else f'${number:,.2f}'


def _fmt_pct(value: Any) -> str:
    number = _finite(value)
    return '—' if number is None else f'{100.0 * number:.1f}%'


def render_markdown(result: dict[str, Any]) -> str:
    primary = result['primary']
    agg = primary['aggregate']
    coverage = primary['coverage']
    lines = [
        '# Probability-Side Event Pair Backtest',
        '',
        '> Research-only. Conversion, queue position, and account-confirmed fills are not modeled.',
        '',
        '## Frozen protocol',
        '',
        f"- prereg SHA-256: `{result['prereg_sha256']}`",
        f"- sample: {result['sample']['start_date']} through {result['sample']['end_date']}",
        f"- decision: {result['protocol']['decision_rule']['decision_hours_before_end']:.1f}h before event end",
        f"- range: contiguous {result['protocol']['decision_rule']['range_size']} buckets by market-implied YES mid",
        f"- first leg: YES when YES mid <= {result['protocol']['first_leg_rule']['side_threshold_yes_mid']:.2f}, otherwise NO",
        f"- pair cap: {result['protocol']['pair_rule']['pair_cap']:.2f} with {result['protocol']['pair_rule']['min_pair_edge']:.2f} minimum edge",
        *([f"- fair-value veto: |model p_yes - market YES mid| >= {result['protocol']['fair_value_rule']['min_abs_edge']:.2f}, max age {result['protocol']['fair_value_rule']['max_age_seconds']:.0f}s"]
          if (result['protocol'].get('fair_value_rule') or {}).get('enabled') else []),
        '',
        '## Verdict',
        '',
        f"**{result['verdict']}**",
        '',
        '## Primary aggregate',
        '',
        '| metric | value |',
        '|---|---:|',
        f"| eligible events | {primary['eligible_events']:,} |",
        f"| selected conditions | {coverage['selected_conditions']:,} |",
        f"| selected settlement coverage | {_fmt_pct(coverage['selected_settlement_coverage'])} |",
        f"| events with full selected settlement | {coverage['events_with_full_selected_settlement']:,} / {primary['eligible_events']:,} |",
        f"| fills | {agg['fills']:,} |",
        f"| buy cost | {_fmt_money(agg['buy_cost'])} |",
        f"| buy shares | {agg['buy_shares']:,.2f} |",
        f"| pair completion | {_fmt_pct(agg['pair_completion'])} |",
        f"| merge / buy shares | {_fmt_pct(agg['merge_buy'])} |",
        f"| completed pair cycles | {agg['completed_cycles']:,} |",
        f"| pair cost median | {agg['pair_cost_median'] if agg['pair_cost_median'] is not None else '—'} |",
        f"| merge lock | {_fmt_money(agg['merge_lock'])} |",
        f"| residual P&L | {_fmt_money(agg['residual_pnl'])} |",
        f"| unresolved cost | {_fmt_money(agg['unresolved_cost'])} |",
        f"| unresolved shares | {agg['unresolved_shares']:,.2f} |",
        f"| unresolved YES / NO shares | {agg['unresolved_yes_shares']:,.2f} / {agg['unresolved_no_shares']:,.2f} |",
        f"| **resolved net P&L** | **{_fmt_money(agg['net_pnl'])}** |",
        f"| **all-unresolved-win total** | **{_fmt_money(agg['all_unresolved_win_total'])}** |",
        f"| all-unresolved-loss total | {_fmt_money(agg['all_unresolved_loss_total'])} |",
        f"| unit edge | {agg['unit_edge_c']:+.3f}c/share |",
        f"| event-bootstrap 95% CI | [{_fmt_money(agg['net_pnl_event_ci95'][0])}, {_fmt_money(agg['net_pnl_event_ci95'][1])}] |",
        f"| all-win event-bootstrap 95% CI | [{_fmt_money(agg['all_unresolved_win_event_ci95'][0])}, {_fmt_money(agg['all_unresolved_win_event_ci95'][1])}] |",
        f"| top-5 event share | {_fmt_pct(agg['top5_event_share'])} |",
        f"| peak aggregate open cost | {_fmt_money(primary['capacity']['scaled_peak_open_cost'])} |",
        '',
        '## Gates',
        '',
        '| gate | pass |',
        '|---|---:|',
    ]
    for name, passed in result['gates'].items():
        lines.append(f"| {name} | {'PASS' if passed else 'FAIL'} |")
    lines += [
        '',
        '## Controls',
        '',
        '| control | fills | net P&L | all-win total | unit edge |',
        '|---|---:|---:|---:|---:|',
    ]
    for name, item in result['controls'].items():
        a = item['aggregate']
        lines.append(
            f"| {name} | {a['fills']:,} | {_fmt_money(a['net_pnl'])} | "
            f"{_fmt_money(a['all_unresolved_win_total'])} | {a['unit_edge_c']:+.3f}c |"
        )
    lines += [
        '',
        '## Stress',
        '',
        '| stress | fills | net P&L | all-win total |',
        '|---|---:|---:|---:|',
    ]
    for name, item in result['stress'].items():
        a = item['aggregate']
        lines.append(
            f"| {name} | {a['fills']:,} | {_fmt_money(a['net_pnl'])} | "
            f"{_fmt_money(a['all_unresolved_win_total'])} |"
        )
    lines += [
        '',
        '## Date split',
        '',
        '| date | eligible | fills | net P&L | unresolved cost | all-win total |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for day, row in result['primary']['date_summary'].items():
        lines.append(
            f"| {day} | {row['eligible_events']:,} | {row['fills']:,} | "
            f"{_fmt_money(row['net_pnl'])} | {_fmt_money(row['unresolved_cost'])} | "
            f"{_fmt_money(row['all_unresolved_win_total'])} |"
        )
    worst = sorted(
        [row for row in primary['event_results'] if row.get('fills', 0) > 0],
        key=lambda row: float(row['net_pnl']),
    )[:10]
    lines += [
        '',
        '## Worst events',
        '',
        '| event | fills | net P&L | unresolved cost |',
        '|---|---:|---:|---:|',
    ]
    for row in worst:
        lines.append(
            f"| {row['event']} | {row['fills']:,} | {_fmt_money(row['net_pnl'])} | "
            f"{_fmt_money(row.get('unresolved_cost'))} |"
        )
    lines += [
        '',
        '## Limitations',
        '',
    ]
    lines.extend(f'- {item}' for item in result['protocol']['limitations'])
    lines.append('')
    return '\n'.join(lines)


def run(prereg_path: str | Path = DEFAULT_PREREG, frozen_dir: str | Path = DEFAULT_FROZEN) -> dict[str, Any]:
    prereg = load_prereg(prereg_path)
    prereg['_path'] = str(prereg_path)
    prereg_sha = sha256_file(prereg_path)
    sample = load_frozen_sample(frozen_dir)
    prints_by_cond = _prints_by_condition(sample['prints'], sample['asset_map'])
    pyes_index = index_pyes_rows(sample.get('pyes_rows') or [])
    primary = run_policy(
        sample['events'], sample['series'], sample['times'], sample['prints'],
        sample['settled'], sample['asset_map'], prereg,
        prints_by_cond=prints_by_cond,
        pyes_index=pyes_index,
    )
    controls = {
        'both_sides_first': run_policy(
            sample['events'], sample['series'], sample['times'], sample['prints'],
            sample['settled'], sample['asset_map'], prereg,
            allowed_override='both',
            prints_by_cond=prints_by_cond,
            pyes_index=pyes_index,
        ),
        'no_pair_completion': run_policy(
            sample['events'], sample['series'], sample['times'], sample['prints'],
            sample['settled'], sample['asset_map'], prereg,
            pair_cap_override=0.0,
            prints_by_cond=prints_by_cond,
            pyes_index=pyes_index,
        ),
        'all_yes_first': run_policy(
            sample['events'], sample['series'], sample['times'], sample['prints'],
            sample['settled'], sample['asset_map'], prereg,
            allowed_override='yes',
            prints_by_cond=prints_by_cond,
            pyes_index=pyes_index,
        ),
        'all_no_first': run_policy(
            sample['events'], sample['series'], sample['times'], sample['prints'],
            sample['settled'], sample['asset_map'], prereg,
            allowed_override='no',
            prints_by_cond=prints_by_cond,
            pyes_index=pyes_index,
        ),
    }
    scales = primary['capacity']['scales']
    stress = {}
    for fee in prereg['stress']['fee_per_share_per_leg']:
        if float(fee) == 0.0:
            continue
        stress[f'fee_{fee}'] = run_policy(
            sample['events'], sample['series'], sample['times'], sample['prints'],
            sample['settled'], sample['asset_map'], prereg,
            fee_per_share=float(fee), fixed_scales=scales,
            prints_by_cond=prints_by_cond,
            pyes_index=pyes_index,
        )
    stress['fill_fraction_0.5'] = run_policy(
        sample['events'], sample['series'], sample['times'], sample['prints'],
        sample['settled'], sample['asset_map'], prereg,
        fill_fraction=0.5, fixed_scales=scales,
        prints_by_cond=prints_by_cond,
        pyes_index=pyes_index,
    )
    gates, verdict = evaluate_gates(prereg, primary, stress)
    return {
        'kind': 'probability_side_pair_backtest_v1',
        'research_only': True,
        'production_decision': 'NO-GO',
        'prereg_sha256': prereg_sha,
        'frozen_manifest': sample['manifest'],
        'sample': prereg['sample'],
        'protocol': {k: v for k, v in prereg.items() if not k.startswith('_')},
        'primary': primary,
        'controls': controls,
        'stress': stress,
        'gates': gates,
        'verdict': verdict,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prereg', default=str(DEFAULT_PREREG))
    parser.add_argument('--frozen-dir', default=str(DEFAULT_FROZEN))
    parser.add_argument('--freeze', action='store_true')
    parser.add_argument('--output', default=str(DEFAULT_OUTPUT))
    parser.add_argument('--markdown', default=str(DEFAULT_MARKDOWN))
    parser.add_argument('--expected-prereg-sha256', default=None)
    args = parser.parse_args()
    prereg = load_prereg(args.prereg, args.expected_prereg_sha256)
    if args.freeze:
        prereg['_path'] = args.prereg
        manifest = freeze_sample(prereg, out_dir=args.frozen_dir)
        print(json.dumps(manifest, indent=2))
        return
    result = run(args.prereg, args.frozen_dir)
    output = Path(args.output)
    markdown = Path(args.markdown)
    output.parent.mkdir(parents=True, exist_ok=True)
    markdown.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
    markdown.write_text(render_markdown(result), encoding='utf-8')
    print('verdict:', result['verdict'])
    print('primary net:', round(result['primary']['aggregate']['net_pnl'], 4))
    print('primary all-win:', round(result['primary']['aggregate']['all_unresolved_win_total'], 4))
    print('wrote:', output, markdown)


if __name__ == '__main__':
    main()
