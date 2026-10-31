#!/usr/bin/env python3
"""Research-only holdout validation for event-range pair assembly.

This runner deliberately does not model conversion.  It uses the existing
event-range pilot's book/print/quote/settlement primitives and adds a disjoint
date holdout, frozen variant selection, fee stress, fill stress, and a
per-date capital cap.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import event_range_pair_pilot as pilot  # noqa: E402
import fill_model as fm  # noqa: E402

VARIANT_POSITIONS = {
    'top_edge': [4],
    'full5': [0, 1, 2, 3, 4],
    'edges': [0, 4],
    'middle3': [1, 2, 3],
    'bottom_edge': [0],
    'top_edge_no_carry': [4],
}
BUCKET_RE = re.compile(r'\bbe\s+(.+?)\s+on\s+', re.IGNORECASE)


def bucket_label_from_question(text: str) -> str:
    """Extract the bucket label from a full Gamma market question."""
    match = BUCKET_RE.search(str(text or ''))
    return match.group(1).strip() if match else str(text or '').strip()


def _event_rows(doc: Any) -> list[dict[str, Any]]:
    if isinstance(doc, dict) and isinstance(doc.get('events'), dict):
        rows = []
        for slug, event in doc['events'].items():
            if isinstance(event, dict):
                row = dict(event)
                row.setdefault('slug', slug)
                rows.append(row)
        return rows
    if isinstance(doc, dict) and isinstance(doc.get('events'), list):
        return [row for row in doc['events'] if isinstance(row, dict)]
    if isinstance(doc, list):
        return [row for row in doc if isinstance(row, dict)]
    return []


def catalog_from_universe_hist(
    path: str | Path,
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    """Build an event catalog from causal universe snapshots."""
    events: dict[str, dict[str, Any]] = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        try:
            snapshot = json.loads(line)
        except json.JSONDecodeError:
            continue
        rows = snapshot.get('rows') if isinstance(snapshot, dict) else None
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            slug = str(row.get('event') or '')
            cond = str(row.get('conditionId') or '').lower()
            bucket = str(row.get('bucket') or '')
            end = str(row.get('end') or '')
            day = end[:10]
            if ('highest-temperature' not in slug or not cond or not bucket
                    or not day or day < start_date or day > end_date):
                continue
            event = events.setdefault(slug, {
                'title': slug,
                'endDate': end,
                'markets': {},
            })
            event['markets'][cond] = bucket
    out: dict[str, Any] = {}
    for slug, event in sorted(events.items()):
        rows = list(event['markets'].items())

        def sort_key(item: tuple[str, str]) -> tuple[Any, ...]:
            value = pilot.bucket_value(item[1])
            return (value is None, value if value is not None else 0.0, item[1], item[0])

        rows.sort(key=sort_key)
        out[slug] = {
            'title': event['title'],
            'endDate': event['endDate'],
            'markets': [
                {'idx': idx, 'title': bucket, 'conditionId': cond}
                for idx, (cond, bucket) in enumerate(rows)
            ],
        }
    return {'events': out}


def resolve_catalog_path(members: str | None, holdout: dict[str, Any]) -> str:
    """Resolve an explicit catalog before the protocol's frozen catalog."""
    if members:
        return members
    path = holdout.get('catalog_path')
    if not path:
        raise ValueError('holdout catalog_path is required when --members is omitted')
    return str(path)


def load_holdout_events(
    path: str | Path,
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    """Load highest-temperature events in a closed date interval."""
    raw = json.loads(Path(path).read_text(encoding='utf-8'))
    out = []
    for event in _event_rows(raw):
        slug = str(event.get('slug') or event.get('event') or '')
        if 'highest-temperature' not in slug:
            continue
        end = str(event.get('endDate') or event.get('end') or '')
        day = end[:10]
        if not day or day < start_date or day > end_date:
            continue
        markets = event.get('markets')
        if not isinstance(markets, list):
            continue
        parsed = []
        for position, market in enumerate(markets):
            if not isinstance(market, dict):
                continue
            cond = str(market.get('conditionId') or market.get('cond') or '').lower()
            if not cond:
                continue
            title = market.get('title') or market.get('question') or market.get('bucket') or ''
            label = bucket_label_from_question(title)
            idx = market.get('idx', position)
            if not isinstance(idx, int):
                idx = position
            parsed.append({
                'cond': cond,
                'bucket': label,
                'idx': idx,
                'bucket_value': pilot.bucket_value(label),
            })
        if len(parsed) < 5:
            continue
        parsed.sort(key=lambda row: row['idx'])
        try:
            end_ts = pilot.parse_epoch(end)
        except (TypeError, ValueError, OverflowError):
            continue
        out.append({
            'event': slug,
            'city': pilot.city_from_event(slug),
            'end': end,
            'end_ts': end_ts,
            'markets': parsed,
        })
    out.sort(key=lambda row: (row['end_ts'], row['event']))
    return out


def select_holdout_variants(selected: dict[str, Any], variant: str) -> dict[str, Any]:
    if variant not in VARIANT_POSITIONS:
        raise ValueError(f'unknown variant {variant!r}')
    rows = selected.get('selected')
    if not isinstance(rows, list):
        raise ValueError('selected rows must be a list')
    positions = VARIANT_POSITIONS[variant]
    if any(position < 0 or position >= len(rows) for position in positions):
        raise ValueError(f'variant {variant!r} does not fit selected rows')
    out = dict(selected)
    out['selected'] = [rows[position] for position in positions]
    out['variant'] = variant
    return out


def _winner(settled: dict[str, Any], cond: str) -> bool | None:
    return pilot._settled_winner(settled, cond)


def _empty_result(event: dict[str, Any], selected: dict[str, Any], cond: str) -> dict[str, Any]:
    return {
        'event': event['event'],
        'city': event['city'],
        'end': event['end'],
        'decision_ts': selected['decision_ts'],
        'coverage': selected.get('coverage', 0.0),
        'range_start': selected.get('range_start'),
        'range_score': selected.get('range_score'),
        'selected_conditions': len(selected.get('selected') or []),
        'selected_buckets': [
            {'cond': row['cond'], 'bucket': row['bucket'], 'yes_mid': row.get('decision_yes_mid')}
            for row in selected.get('selected') or []
        ],
        'winner_in_range': None,
        'rejected_pair_cost': 0,
        'rejected_cap': 0,
        'traded_conditions': 0,
        'completed_conditions': 0,
        'completion': 0.0,
        'fills': 0,
        'buy_shares': 0.0,
        'buy_cost': 0.0,
        'fees': 0.0,
        'merge_shares': 0.0,
        'merge_lock': 0.0,
        'residual_shares': 0.0,
        'residual_cost': 0.0,
        'residual_pnl': 0.0,
        'unresolved_cost': 0.0,
        'net_pnl': 0.0,
        'peak_open_cost': 0.0,
        'pair_cost_median': None,
        'pair_cost_le1': 0.0,
        'fills_detail': [],
        'merges': [],
    }


def simulate_no_carry(
    event: dict[str, Any],
    selected: dict[str, Any],
    series: dict[str, list[tuple[float, dict | None]]],
    times: dict[str, list[float]],
    settled: dict[str, Any],
    *,
    size_shares: float,
    max_book_age: float,
    fee_per_share: float = 0.0,
    fill_fraction: float = 1.0,
) -> dict[str, Any]:
    """Standalone NO carry diagnostic at the decision-time ask."""
    rows = selected.get('selected') or []
    if not rows:
        raise ValueError('selected must contain one row')
    row = rows[0]
    cond = row['cond']
    out = _empty_result(event, selected, cond)
    book = pilot.last_book(series, times, cond, selected['decision_ts'], max_book_age)
    if book is None:
        return out
    try:
        ask = float(book['no_ask'])
        ask_size = float(book.get('no_ask_sz') or 0.0)
    except (KeyError, TypeError, ValueError, OverflowError):
        return out
    if not (math.isfinite(ask) and 0.0 < ask <= 1.0 and math.isfinite(ask_size) and ask_size > 0):
        return out
    qty = min(float(size_shares), ask_size) * float(fill_fraction)
    if qty <= pilot.EPS:
        return out
    notional = qty * ask
    fee = qty * float(fee_per_share)
    total_cost = notional + fee
    winner = _winner(settled, cond)
    unresolved = 0.0
    if winner is None:
        residual_pnl = 0.0
        unresolved = total_cost
    else:
        payout = 0.0 if winner else qty
        residual_pnl = payout - total_cost
    out.update({
        'winner_in_range': winner,
        'traded_conditions': 1,
        'fills': 1,
        'buy_shares': qty,
        'buy_cost': notional,
        'fees': fee,
        'residual_shares': qty,
        'residual_cost': total_cost,
        'residual_pnl': residual_pnl,
        'unresolved_cost': unresolved,
        'net_pnl': residual_pnl,
        'peak_open_cost': total_cost,
        'fills_detail': [{
            'ts': selected['decision_ts'],
            'cond': cond,
            'leg': 'no',
            'price': ask,
            'size': qty,
            'fee': fee,
            'print_price': ask,
            'print_size': qty,
            'effective_print_size': qty,
        }],
    })
    return out


def _prints_by_condition(
    prints: list[dict[str, Any]],
    asset_map: dict[str, tuple[str, str]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in prints:
        cond = str(row.get('cond') or '').lower()
        if not cond and asset_map:
            mapped = asset_map.get(str(row.get('asset') or ''))
            if mapped:
                cond = str(mapped[0]).lower()
        if cond:
            out[cond].append(row)
    for rows in out.values():
        rows.sort(key=lambda row: (float(row['ts']), str(row.get('asset') or '')))
    return dict(out)


def _date_of(event: dict[str, Any]) -> str:
    return str(event.get('end') or '')[:10]


def _aggregate(results: list[dict[str, Any]], candidate_events: int) -> dict[str, Any]:
    agg = pilot.aggregate(results)
    agg['candidate_events'] = candidate_events
    agg['fees'] = sum(float(row.get('fees') or 0.0) for row in results)
    sorted_net = sorted((float(row['net_pnl']) for row in results if row.get('fills', 0) > 0), reverse=True)
    agg['top1_event_share'] = (sorted_net[0] / agg['net_pnl']) if agg['net_pnl'] > 0 and sorted_net else None
    return agg


def _date_summary(results: list[dict[str, Any]], expected_dates: list[str]) -> dict[str, Any]:
    by_date: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in results:
        by_date[str(row['end'])[:10]].append(row)
    out = {}
    for day in expected_dates:
        rows = by_date.get(day, [])
        agg = _aggregate(rows, len(rows))
        out[day] = {
            'eligible_events': len(rows),
            'events_with_fills': agg['events_with_fills'],
            'fills': agg['fills'],
            'buy_cost': agg['buy_cost'],
            'fees': agg['fees'],
            'merge_lock': agg['merge_lock'],
            'residual_pnl': agg['residual_pnl'],
            'unresolved_cost': agg['unresolved_cost'],
            'net_pnl': agg['net_pnl'],
            'peak_open_cost': agg['peak_aggregate_open_cost'],
        }
    return out


def run_variant(
    events: list[dict[str, Any]],
    series: dict[str, list[tuple[float, dict | None]]],
    times: dict[str, list[float]],
    prints: list[dict[str, Any]],
    settled: dict[str, Any],
    asset_map: dict[str, tuple[str, str]],
    variant: str,
    *,
    fee_per_share: float = 0.0,
    fill_fraction: float = 1.0,
    size_shares: float = 5.0,
    pair_cap: float = 1.0,
    min_pair_edge: float = 0.01,
    event_cap: float = 20.0,
    max_book_age: float = 300.0,
    decision_hours: float = 30.0,
    range_size: int = 5,
    min_coverage: float = 0.7,
    total_cap: float = 500.0,
    entry_min_hours_before_end: float | None = None,
    entry_max_hours_before_end: float | None = None,
) -> dict[str, Any]:
    """Run one frozen variant with a deterministic per-date capital cap."""
    if variant not in VARIANT_POSITIONS:
        raise ValueError(f'unknown variant {variant!r}')
    by_cond = _prints_by_condition(prints, asset_map)
    selected_events: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for event in events:
        decision_ts = float(event['end_ts']) - float(decision_hours) * 3600.0
        selected = pilot.select_range(
            event, series, times, decision_ts, range_size, min_coverage, max_book_age
        )
        if selected is not None:
            selected_events.append((event, selected))

    def simulate_one(event: dict[str, Any], selected: dict[str, Any], size: float) -> dict[str, Any]:
        chosen = select_holdout_variants(selected, variant)
        if variant == 'top_edge_no_carry':
            return simulate_no_carry(
                event, chosen, series, times, settled,
                size_shares=size,
                max_book_age=max_book_age,
                fee_per_share=fee_per_share,
                fill_fraction=fill_fraction,
            )
        conds = {row['cond'] for row in chosen['selected']}
        event_prints = []
        for cond in conds:
            event_prints.extend(by_cond.get(cond, []))
        event_prints.sort(key=lambda row: (float(row['ts']), str(row.get('asset') or '')))
        return pilot.simulate_event(
            event, chosen, series, times, event_prints, settled, asset_map,
            size_shares=size,
            pair_cap=pair_cap,
            min_pair_edge=min_pair_edge,
            event_cap=event_cap,
            max_book_age=max_book_age,
            fee_per_share=fee_per_share,
            fill_fraction=fill_fraction,
            entry_min_hours_before_end=entry_min_hours_before_end,
            entry_max_hours_before_end=entry_max_hours_before_end,
        )

    first_results = [simulate_one(event, selected, size_shares) for event, selected in selected_events]
    expected_dates = sorted({_date_of(event) for event in events})
    first_dates = _date_summary(first_results, expected_dates)
    scales = {}
    for day, row in first_dates.items():
        peak = float(row['peak_open_cost'] or 0.0)
        scales[day] = min(1.0, total_cap / peak) if peak > total_cap and peak > 0 else 1.0
    if any(scale < 1.0 for scale in scales.values()):
        adjusted = []
        for event, selected in selected_events:
            day = _date_of(event)
            adjusted.append(simulate_one(event, selected, size_shares * scales[day]))
        results = adjusted
    else:
        results = first_results
    final_dates = _date_summary(results, expected_dates)
    aggregate = _aggregate(results, len(events))
    positive_dates = sum(1 for row in final_dates.values() if row['net_pnl'] > 0)
    positive_total = sum(max(0.0, row['net_pnl']) for row in final_dates.values())
    max_positive = max((max(0.0, row['net_pnl']) for row in final_dates.values()), default=0.0)
    loo = {}
    for day in expected_dates:
        other = [row for row in results if _date_of({'end': row['end']}) != day]
        loo[day] = _aggregate(other, len(other))['net_pnl']
    return {
        'variant': variant,
        'fee_per_share': fee_per_share,
        'fill_fraction': fill_fraction,
        'candidate_events': len(events),
        'eligible_events': len(selected_events),
        'events_with_fills': aggregate['events_with_fills'],
        'aggregate': aggregate,
        'dates': final_dates,
        'positive_dates': positive_dates,
        'date_count': len(expected_dates),
        'max_positive_date_share': (max_positive / positive_total) if positive_total > 0 else None,
        'leave_one_date_out_net_pnl': loo,
        'capacity': {
            'total_cap': total_cap,
            'scales': scales,
            'unscaled_peak_open_cost': max((row['peak_open_cost'] for row in first_dates.values()), default=0.0),
            'adjusted_peak_open_cost': max((row['peak_open_cost'] for row in final_dates.values()), default=0.0),
        },
        'event_results': results,
    }


def evaluate_gates(
    primary: dict[str, Any],
    stress: dict[str, Any],
    rule: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return explicit pass/fail evidence for every frozen gate."""
    agg = primary['aggregate']
    gates: list[dict[str, Any]] = []

    def add(name: str, observed: Any, passed: bool, display: str | None = None) -> None:
        gates.append({
            'name': name,
            'observed': observed,
            'display': display if display is not None else str(observed),
            'passed': bool(passed),
        })

    add('eligible_events', primary['eligible_events'],
        primary['eligible_events'] >= rule['min_eligible_events'])
    add('fills', agg['fills'], agg['fills'] >= rule['min_fills'])
    add('unresolved_cost', agg['unresolved_cost'],
        agg['unresolved_cost'] <= rule['max_unresolved_cost_usd'],
        _fmt_money(agg['unresolved_cost']))
    add('base_net_pnl', agg['net_pnl'],
        agg['net_pnl'] > rule['min_base_net_pnl_usd_exclusive'],
        _fmt_money(agg['net_pnl']))
    ci_low = agg['net_pnl_event_ci95'][0]
    add('bootstrap_ci_low', ci_low,
        ci_low > rule['min_bootstrap_ci95_low_usd_exclusive'],
        _fmt_money(ci_low))
    top5 = agg['top5_event_share']
    add('top5_event_share', top5,
        top5 is not None and top5 < rule['max_top5_event_share_exclusive'],
        format_share(top5))
    if 'max_single_positive_date_share_exclusive' in rule:
        date_share = primary['max_positive_date_share']
        add('max_positive_date_share', date_share,
            date_share is not None
            and date_share < rule['max_single_positive_date_share_exclusive'],
            format_share(date_share))
    if 'min_positive_dates' in rule:
        add('positive_dates', primary['positive_dates'],
            primary['positive_dates'] >= rule['min_positive_dates'])
    fee_net = stress.get('fee_0.005', {}).get('aggregate', {}).get('net_pnl')
    add('fee_0.5c_net_pnl', fee_net,
        fee_net is not None and fee_net > rule['fee_0_5c_net_pnl_usd_exclusive'],
        _fmt_money(fee_net))
    fill_net = stress.get('fill_fraction_0.5', {}).get('aggregate', {}).get('net_pnl')
    add('fill_fraction_0.5_net_pnl', fill_net,
        fill_net is not None
        and fill_net > rule['fill_fraction_0_5_net_pnl_usd_exclusive'],
        _fmt_money(fill_net))
    peak = primary['capacity']['adjusted_peak_open_cost']
    add('capacity_adjusted_peak_open_cost', peak,
        peak <= rule['max_capacity_adjusted_peak_open_cost_usd'],
        _fmt_money(peak))
    return gates


def format_share(value: Any) -> str:
    return f'{float(value):.1%}' if value is not None else '—'


def _fmt_money(value: Any) -> str:
    return f'${float(value):,.2f}' if isinstance(value, (int, float)) else '—'


def render_markdown(result: dict[str, Any]) -> str:
    primary = result['primary']
    agg = primary['aggregate']
    title = (
        '# Top-Edge Pair-Assembly Replication'
        if result.get('dataset_role') == 'REPLICATION_ONLY'
        else '# Top-Edge Pair-Assembly Holdout'
    )
    lines = [
        title,
        '',
        '> Research-only holdout. Conversion is not modeled. Production remains NO-GO.',
        '',
        '## Frozen protocol',
        '',
        f"- design sha256: `{result['design_sha256']}`",
        f"- dataset role: `{result.get('dataset_role', 'PRIMARY_POST_STUDY_HOLDOUT')}`",
        f"- holdout: {result['holdout']['start_date']} through {result['holdout']['end_date']}",
        f"- primary variant: `{result['primary_variant']}`",
        '',
        '## Primary result',
        '',
        '| metric | value |',
        '|---|---:|',
        f"| eligible events | {primary['eligible_events']:,} |",
        f"| events with fills | {primary['events_with_fills']:,} |",
        f"| fills | {agg['fills']:,} |",
        f"| buy cost | {_fmt_money(agg['buy_cost'])} |",
        f"| fees | {_fmt_money(agg['fees'])} |",
        f"| pair completion | {agg['pair_completion']:.1%} |",
        f"| merge / buy shares | {agg['merge_buy']:.1%} |",
        f"| merge lock | {_fmt_money(agg['merge_lock'])} |",
        f"| residual P&L | {_fmt_money(agg['residual_pnl'])} |",
        f"| unresolved cost | {_fmt_money(agg['unresolved_cost'])} |",
        f"| net P&L | **{_fmt_money(agg['net_pnl'])}** |",
        f"| unit edge | **{agg['unit_edge_c']:+.3f}c/share** |",
        f"| event-bootstrap 95% CI | [{_fmt_money(agg['net_pnl_event_ci95'][0])}, {_fmt_money(agg['net_pnl_event_ci95'][1])}] |",
        f"| top-5 event share | {format_share(agg['top5_event_share'])} |",
        f"| positive dates | {primary['positive_dates']}/{primary['date_count']} |",
        f"| max positive date share | {format_share(primary['max_positive_date_share'])} |",
        f"| capacity-adjusted peak | {_fmt_money(primary['capacity']['adjusted_peak_open_cost'])} |",
        '',
        '## Gate check',
        '',
        '| gate | observed | result |',
        '|---|---:|---|',
    ]
    for gate in result.get('gates', []):
        lines.append(
            f"| {gate['name']} | {gate['display']} | "
            f"{'PASS' if gate['passed'] else 'FAIL'} |"
        )
    lines += [
        '',
        '> Top-5 event share can exceed 100% when a few winners are offset by '
        'losses; it is a concentration/tail metric, not a share of positive P&L.',
    ]
    if primary['date_count'] <= 1:
        lines.append('> This is a single-date sample; the multi-date stability gate is not applicable.')
    lines += [
        '',
        '## Verdict',
        '',
        result['verdict'],
        '',
        '## Variants',
        '',
        '| variant | eligible | fills | net | unit edge | top-5 share |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for name, row in result['variants'].items():
        a = row['aggregate']
        lines.append(
            f"| {name} | {row['eligible_events']} | {a['fills']} | "
            f"{_fmt_money(a['net_pnl'])} | {a['unit_edge_c']:+.3f}c | "
            f"{format_share(a['top5_event_share'])} |"
        )
    lines += [
        '',
        '## Stress',
        '',
        '| run | net | unit edge |',
        '|---|---:|---:|',
    ]
    for name, row in result['stress'].items():
        a = row['aggregate']
        lines.append(f"| {name} | {_fmt_money(a['net_pnl'])} | {a['unit_edge_c']:+.3f}c |")
    lines += [
        '',
        '## Limitations',
        '',
        '- Post-hoc candidate; this is a holdout validation, not a discovery preregistration.',
        '- Conversion is not modeled; decoded conversion index sets are unavailable locally.',
        '- Print-through fills, not queue-accurate.',
        '- No account-confirmed fills, no live evidence.',
        '- A pass only justifies forward paper research.',
        '',
    ]
    return '\n'.join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--members', default=None)
    parser.add_argument('--prereg', default=str(ROOT / 'data/research/target_logic_2026-11-01/holdout/PREREG_HOLDOUT.json'))
    parser.add_argument('--output', default=str(ROOT / 'data/research/target_logic_2026-11-01/holdout/result.json'))
    parser.add_argument('--markdown', default=str(ROOT / 'data/research/target_logic_2026-11-01/holdout/RESULTS.md'))
    parser.add_argument('--max-events', type=int, default=None)
    args = parser.parse_args()

    prereg_path = Path(args.prereg)
    prereg = json.loads(prereg_path.read_text(encoding='utf-8'))
    design_path = Path(prereg['design_path'])
    design_sha = hashlib.sha256(design_path.read_bytes()).hexdigest()
    if design_sha != prereg['design_sha256']:
        raise SystemExit('design hash mismatch; refusing to run')
    holdout = prereg['holdout']
    catalog_path = resolve_catalog_path(args.members, holdout)
    events = load_holdout_events(catalog_path, holdout['start_date'], holdout['end_date'])
    if args.max_events is not None:
        events = events[:args.max_events]
    conditions = {m['cond'] for event in events for m in event['markets']}
    series, times = pilot.load_book_series(conditions)
    since = min(event['end_ts'] for event in events) - 72 * 3600
    until = max(event['end_ts'] for event in events)
    prints = pilot.load_prints_for_conditions(conditions, since, until)
    settled = json.loads((ROOT / 'data/settled_cache.json').read_text(encoding='utf-8'))
    asset_map = fm.asset_map()
    kwargs = dict(
        size_shares=float(prereg['quote_rule']['size_shares']),
        pair_cap=float(prereg['quote_rule']['pair_cap']),
        min_pair_edge=float(prereg['quote_rule']['min_pair_edge']),
        event_cap=float(prereg['caps']['event_open_cost_usd']),
        max_book_age=float(prereg['decision_rule']['max_book_age_seconds']),
        decision_hours=float(prereg['decision_rule']['decision_hours_before_end']),
        range_size=int(prereg['decision_rule']['range_size']),
        min_coverage=float(prereg['decision_rule']['min_book_coverage']),
        total_cap=float(prereg['caps']['total_open_cost_per_date_usd']),
        entry_min_hours_before_end=float(prereg['quote_rule']['entry_window_hours'][0]),
        entry_max_hours_before_end=float(prereg['quote_rule']['entry_window_hours'][1]),
    )
    variants = {}
    for name in prereg['variants']:
        variants[name] = run_variant(
            events, series, times, prints, settled, asset_map, name,
            fee_per_share=0.0, fill_fraction=1.0, **kwargs
        )
    primary_name = prereg['primary_variant']
    primary = variants[primary_name]
    stress = {}
    for fee in prereg['stress']['fee_per_share_per_leg']:
        if fee == 0.0:
            continue
        stress[f'fee_{fee}'] = run_variant(
            events, series, times, prints, settled, asset_map, primary_name,
            fee_per_share=float(fee), fill_fraction=1.0, **kwargs
        )
    stress['fill_fraction_0.5'] = run_variant(
        events, series, times, prints, settled, asset_map, primary_name,
        fee_per_share=0.0, fill_fraction=0.5, **kwargs
    )
    rule = prereg['pass_rule']
    agg = primary['aggregate']
    base_ok = (
        primary['eligible_events'] >= rule['min_eligible_events']
        and agg['fills'] >= rule['min_fills']
        and agg['unresolved_cost'] <= rule['max_unresolved_cost_usd']
        and agg['net_pnl'] > rule['min_base_net_pnl_usd_exclusive']
        and agg['net_pnl_event_ci95'][0] > rule['min_bootstrap_ci95_low_usd_exclusive']
        and agg['top5_event_share'] is not None
        and agg['top5_event_share'] < rule['max_top5_event_share_exclusive']
        and primary['capacity']['adjusted_peak_open_cost'] <= rule['max_capacity_adjusted_peak_open_cost_usd']
    )
    if 'max_single_positive_date_share_exclusive' in rule:
        base_ok = (
            base_ok
            and primary['max_positive_date_share'] is not None
            and primary['max_positive_date_share'] < rule['max_single_positive_date_share_exclusive']
        )
    if 'min_positive_dates' in rule:
        base_ok = base_ok and primary['positive_dates'] >= rule['min_positive_dates']
    fee_ok = stress['fee_0.005']['aggregate']['net_pnl'] > rule['fee_0_5c_net_pnl_usd_exclusive']
    fill_ok = stress['fill_fraction_0.5']['aggregate']['net_pnl'] > rule['fill_fraction_0_5_net_pnl_usd_exclusive']
    role = prereg.get('dataset_role', 'PRIMARY_POST_STUDY_HOLDOUT')
    if primary['eligible_events'] < rule['min_eligible_events'] or agg['unresolved_cost'] > rule['max_unresolved_cost_usd']:
        verdict = 'INCONCLUSIVE_DATA_BLOCKED'
    elif role == 'REPLICATION_ONLY':
        if agg['net_pnl'] <= 0:
            verdict = 'REPLICATION_NEGATIVE'
        elif base_ok and fee_ok and fill_ok:
            verdict = 'REPLICATION_POSITIVE_NOT_CONFIRMATORY'
        else:
            verdict = 'REPLICATION_INCONCLUSIVE'
    elif agg['net_pnl'] <= 0:
        verdict = 'REJECTED'
    elif base_ok and fee_ok and fill_ok:
        verdict = 'SUPPORTED_FOR_FORWARD_PAPER_ONLY'
    else:
        verdict = 'INCONCLUSIVE'
    result = {
        'kind': 'top_edge_pair_assembly_holdout_v2',
        'research_only': True,
        'production_decision': 'NO-GO',
        'prereg_sha256': hashlib.sha256(prereg_path.read_bytes()).hexdigest(),
        'design_sha256': design_sha,
        'dataset_role': role,
        'holdout': holdout,
        'primary_variant': primary_name,
        'primary': primary,
        'variants': variants,
        'stress': stress,
        'gates': evaluate_gates(primary, stress, rule),
        'verdict': verdict,
        'pass_rule': rule,
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    Path(args.markdown).write_text(render_markdown(result), encoding='utf-8')
    print(f'wrote {args.output} and {args.markdown}')
    print('verdict:', verdict)
    print('primary net:', agg['net_pnl'], 'eligible:', primary['eligible_events'])


if __name__ == '__main__':
    main()
