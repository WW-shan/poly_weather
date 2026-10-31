#!/usr/bin/env python3
"""Event-level analysis of the target's pair-assembly behavior.

This tool intentionally does not group by calendar window.  It treats each
condition as a state transition (first leg -> opposite leg -> merge/residual)
and each city-date event as the portfolio unit.

Input is a frozen ``target_pair_selection`` JSON document.  The tool is
descriptive: it does not fit a gate, place orders, or claim causal edge.

Run:
  python3 scripts/target_event_logic.py \
    --input data/research/end_horizon/target_pair_selection_9w_2026-10-27.json \
    --json /tmp/target_event_logic.json \
    --markdown /tmp/target_event_logic.md
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import re
import statistics
from pathlib import Path
from typing import Any, Iterable


EVENT_CITY_RE = re.compile(r'(?:highest|lowest)-temperature-in-(.+?)-on-')
PRICE_BANDS = (
    (0.00, 0.05, '0.00-0.05'),
    (0.05, 0.10, '0.05-0.10'),
    (0.10, 0.20, '0.10-0.20'),
    (0.20, 0.30, '0.20-0.30'),
    (0.30, 0.50, '0.30-0.50'),
    (0.50, 0.70, '0.50-0.70'),
    (0.70, 0.80, '0.70-0.80'),
    (0.80, 0.90, '0.80-0.90'),
    (0.90, 0.95, '0.90-0.95'),
    (0.95, 1.01, '0.95-1.00'),
)


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _median(values: Iterable[Any]) -> float | None:
    vals = [float(v) for v in values if _finite(v) is not None]
    return statistics.median(vals) if vals else None


def load_rows(path: str | Path) -> list[dict[str, Any]]:
    """Load and validate the condition-level rows from a frozen study."""
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    rows = doc.get('rows') if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        raise ValueError(f'{path}: expected an object with a rows list')
    out: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f'{path}: rows[{index}] is not an object')
        if not row.get('event') or not row.get('cond'):
            raise ValueError(f'{path}: rows[{index}] lacks event/cond')
        out.append(row)
    return out


def city_from_event(event: str) -> str:
    match = EVENT_CITY_RE.search(event or '')
    return match.group(1) if match else '?'


def first_price_band(price: Any) -> str:
    value = _finite(price)
    if value is None:
        return 'unknown'
    for lo, hi, label in PRICE_BANDS:
        if lo <= value < hi:
            return label
    return 'outside'


def parse_bucket_value(bucket: Any) -> float | None:
    """Return the midpoint of a simple temperature bucket label."""
    text = str(bucket or '').replace('°F', '').replace('°C', '')
    numbers = re.findall(r'-?\d+(?:\.\d+)?', text)
    if not numbers:
        return None
    values = [float(value) for value in numbers]
    return sum(values) / len(values)


def bucket_geometry(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Measure whether selected buckets form a contiguous event-level range."""
    groups: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        groups[str(row['event'])].append(row)
    numeric_events = 0
    contiguous = 0
    gapped = 0
    selected_counts: list[int] = []
    positions: dict[float, list[dict[str, Any]]] = collections.defaultdict(list)
    for group in groups.values():
        parsed = [
            (parse_bucket_value(row.get('bucket')), row)
            for row in group
        ]
        parsed = [(value, row) for value, row in parsed if value is not None]
        if len(parsed) < 2:
            continue
        parsed.sort(key=lambda item: item[0])
        values = [value for value, _ in parsed]
        if len(set(values)) < 2:
            continue
        numeric_events += 1
        selected_counts.append(len(parsed))
        gaps = [b - a for a, b in zip(values, values[1:])]
        positive = [gap for gap in gaps if gap > 1e-12]
        is_contiguous = (
            bool(positive)
            and max(positive) <= 1.5 * min(positive) + 1e-9
        )
        if is_contiguous:
            contiguous += 1
        else:
            gapped += 1
        if is_contiguous and len(parsed) >= 3:
            for index, (_, row) in enumerate(parsed):
                position = round((index / (len(parsed) - 1)) * 4) / 4
                positions[position].append(row)
    position_summary: dict[str, dict[str, Any]] = {}
    for position in sorted(positions):
        group = positions[position]
        summary = summarize(group)
        summary['yes_first_fraction'] = (
            sum(row.get('first_side') == 'yes' for row in group) / len(group)
            if group else 0.0
        )
        summary['avg_first_price'] = (
            sum(_finite(row.get('first_price')) or 0.0 for row in group) / len(group)
            if group else 0.0
        )
        position_summary[f'{position:.2f}'] = summary
    return {
        'numeric_events': numeric_events,
        'contiguous_events': contiguous,
        'gapped_events': gapped,
        'contiguous_fraction': (contiguous / numeric_events) if numeric_events else None,
        'median_selected_buckets': _median(selected_counts),
        'position_summary': position_summary,
    }


def summarize(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Summarize one group of condition-level rows."""
    rows = list(rows)
    paired = [r for r in rows if r.get('both_sides')]
    shares = sum(
        (_finite(r.get('yes_shares')) or 0.0)
        + (_finite(r.get('no_shares')) or 0.0)
        for r in rows
    )
    pair_lock = sum(_finite(r.get('pair_lock')) or 0.0 for r in rows)
    residual = sum(_finite(r.get('residual')) or 0.0 for r in rows)
    total = sum(_finite(r.get('total')) or 0.0 for r in rows)
    merged = sum(_finite(r.get('merged')) or 0.0 for r in rows)
    pair_costs = [
        _finite(r.get('pair_cost')) for r in paired
        if _finite(r.get('pair_cost')) is not None
    ]
    return {
        'conditions': len(rows),
        'paired': len(paired),
        'completion': (len(paired) / len(rows)) if rows else 0.0,
        'shares': shares,
        'pair_lock': pair_lock,
        'residual': residual,
        'total': total,
        'edge_c': (100.0 * total / shares) if shares else 0.0,
        'merged': merged,
        'merge_share': (merged / shares) if shares else 0.0,
        'pair_cost_median': _median(pair_costs),
        'pair_cost_le_1': (
            sum(1 for value in pair_costs if value <= 1.0 + 1e-12)
            / len(pair_costs) if pair_costs else 0.0
        ),
        'positive_total': sum((_finite(r.get('total')) or 0.0) > 0 for r in rows),
        'positive_pair_lock': sum(
            (_finite(r.get('pair_lock')) or 0.0) > 0 for r in rows
        ),
    }


def group_summaries(
    rows: Iterable[dict[str, Any]], key
) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        groups[str(key(row))].append(row)
    return {name: summarize(group) for name, group in sorted(groups.items())}


def event_summaries(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build one portfolio record per city-date event."""
    groups: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        groups[str(row['event'])].append(row)
    out: list[dict[str, Any]] = []
    for event, group in sorted(groups.items()):
        summary = summarize(group)
        first_yes = sum(1 for row in group if row.get('first_side') == 'yes')
        first_no = sum(1 for row in group if row.get('first_side') == 'no')
        out.append({
            'event': event,
            'city': city_from_event(event),
            'bucket_count': max(
                (_finite(row.get('event_bucket_count')) or 0.0 for row in group),
                default=0.0,
            ),
            'target_event_n': len(group),
            'first_yes': first_yes,
            'first_no': first_no,
            'first_yes_fraction': first_yes / len(group) if group else 0.0,
            'mixed_first_side': bool(first_yes and first_no),
            **summary,
        })
    return out


def event_concentration(events: list[dict[str, Any]]) -> dict[str, Any]:
    totals = sorted((float(e['total']) for e in events), reverse=True)
    locks = sorted((float(e['pair_lock']) for e in events), reverse=True)
    total = sum(totals)
    return {
        'events': len(events),
        'positive_total': sum(value > 0 for value in totals),
        'positive_pair_lock': sum(value > 0 for value in locks),
        'top1_total': totals[0] if totals else 0.0,
        'top5_total': sum(totals[:5]),
        'top10_total': sum(totals[:10]),
        'top1_share': (totals[0] / total) if total and totals else None,
        'top5_share': (sum(totals[:5]) / total) if total else None,
        'top10_share': (sum(totals[:10]) / total) if total else None,
        'pair_lock_total': sum(locks),
    }


def build_report(rows: list[dict[str, Any]]) -> dict[str, Any]:
    rows = list(rows)
    events = event_summaries(rows)
    first_side = group_summaries(rows, lambda row: row.get('first_side') or 'unknown')
    first_side_band = group_summaries(
        rows,
        lambda row: f"{row.get('first_side') or 'unknown'} {first_price_band(row.get('first_price'))}",
    )
    pair_cost = group_summaries(
        [row for row in rows if row.get('both_sides')],
        lambda row: (
            'pc<=1' if (_finite(row.get('pair_cost')) is not None
                        and float(row['pair_cost']) <= 1.0 + 1e-12)
            else 'pc>1'
        ),
    )
    pair_cost.setdefault('pc<=1', summarize([]))
    pair_cost.setdefault('pc>1', summarize([]))
    return {
        'scope': {
            'conditions': len(rows),
            'events': len(events),
            'cities': len({event['city'] for event in events}),
            'first_side_rows': len(rows),
        },
        'all': summarize(rows),
        'events': events,
        'event_concentration': event_concentration(events),
        'by_first_side': first_side,
        'by_first_side_price_band': first_side_band,
        'by_pair_cost': pair_cost,
        'bucket_geometry': bucket_geometry(rows),
        'event_structure': {
            'mixed_first_side_events': sum(e['mixed_first_side'] for e in events),
            'only_yes_first_events': sum(
                e['first_yes'] > 0 and e['first_no'] == 0 for e in events
            ),
            'only_no_first_events': sum(
                e['first_no'] > 0 and e['first_yes'] == 0 for e in events
            ),
            'median_target_event_n': _median(e['target_event_n'] for e in events),
            'median_bucket_count': _median(e['bucket_count'] for e in events),
            'median_event_completion': _median(e['completion'] for e in events),
        },
    }


def _fmt_money(value: Any) -> str:
    number = _finite(value)
    return '—' if number is None else f'{number:+,.2f}'


def _fmt_pct(value: Any) -> str:
    number = _finite(value)
    return '—' if number is None else f'{100.0 * number:.1f}%'


def _fmt_num(value: Any, digits: int = 2) -> str:
    number = _finite(value)
    return '—' if number is None else f'{number:.{digits}f}'


def render_markdown(report: dict[str, Any]) -> str:
    scope = report['scope']
    all_ = report['all']
    conc = report['event_concentration']
    structure = report['event_structure']
    geometry = report['bucket_geometry']
    lines = [
        '# Target Event-Level Logic Report',
        '',
        '> Descriptive event-level reconstruction. Not a gate or live recommendation.',
        '',
        '## Scope',
        '',
        f"- conditions: **{scope['conditions']:,}**",
        f"- city-date events: **{scope['events']:,}**",
        f"- cities: **{scope['cities']:,}**",
        f"- median buckets traded per event: **{_fmt_num(structure['median_target_event_n'], 1)}**",
        f"- median available buckets per event: **{_fmt_num(structure['median_bucket_count'], 1)}**",
        f"- events with both YES-first and NO-first legs: **{structure['mixed_first_side_events']:,}**",
        '',
        '## Event geometry',
        '',
        f"- numeric events: **{geometry['numeric_events']:,}**",
        f"- contiguous selected range: **{geometry['contiguous_events']:,} / {geometry['numeric_events']:,}** ({_fmt_pct(geometry['contiguous_fraction'])})",
        f"- gapped selected range: **{geometry['gapped_events']:,}**",
        f"- median selected buckets per numeric event: **{_fmt_num(geometry['median_selected_buckets'], 1)}**",
        '',
        '| normalized position | n | YES-first | avg first price | completion | pair lock | residual | total |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for position, item in geometry['position_summary'].items():
        lines.append(
            f"| {position} | {item['conditions']:,} | {_fmt_pct(item['yes_first_fraction'])} | "
            f"{_fmt_num(item['avg_first_price'], 3)} | {_fmt_pct(item['completion'])} | "
            f"{_fmt_money(item['pair_lock'])} | {_fmt_money(item['residual'])} | "
            f"{_fmt_money(item['total'])} |"
        )
    lines += [
        '',
        '## All conditions',
        '',
        '| metric | value |',
        '|---|---:|',
        f"| pair completion | {_fmt_pct(all_['completion'])} |",
        f"| pair lock | {_fmt_money(all_['pair_lock'])} |",
        f"| residual | {_fmt_money(all_['residual'])} |",
        f"| total | {_fmt_money(all_['total'])} |",
        f"| unit edge | {_fmt_num(all_['edge_c'], 3)}c/share |",
        f"| merge / buy shares | {_fmt_pct(all_['merge_share'])} |",
        f"| median pair cost | {_fmt_num(all_['pair_cost_median'], 4)} |",
        f"| pair cost <= 1 | {_fmt_pct(all_['pair_cost_le_1'])} |",
        '',
        '## First-leg direction',
        '',
        '| first side | n | completion | pair lock | residual | total | edge |',
        '|---|---:|---:|---:|---:|---:|---:|',
    ]
    for name, item in report['by_first_side'].items():
        lines.append(
            f"| {name} | {item['conditions']:,} | {_fmt_pct(item['completion'])} | "
            f"{_fmt_money(item['pair_lock'])} | {_fmt_money(item['residual'])} | "
            f"{_fmt_money(item['total'])} | {_fmt_num(item['edge_c'], 3)}c |"
        )
    lines += [
        '',
        '## First-leg price/state',
        '',
        '| state | n | completion | pair lock | residual | total | edge |',
        '|---|---:|---:|---:|---:|---:|---:|',
    ]
    for name, item in report['by_first_side_price_band'].items():
        lines.append(
            f"| {name} | {item['conditions']:,} | {_fmt_pct(item['completion'])} | "
            f"{_fmt_money(item['pair_lock'])} | {_fmt_money(item['residual'])} | "
            f"{_fmt_money(item['total'])} | {_fmt_num(item['edge_c'], 3)}c |"
        )
    lines += [
        '',
        '## Pair-cost state',
        '',
        '| state | n | pair lock | residual | total | edge |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for name, item in report['by_pair_cost'].items():
        lines.append(
            f"| {name} | {item['conditions']:,} | {_fmt_money(item['pair_lock'])} | "
            f"{_fmt_money(item['residual'])} | {_fmt_money(item['total'])} | "
            f"{_fmt_num(item['edge_c'], 3)}c |"
        )
    lines += [
        '',
        '## Event-level concentration',
        '',
        '| metric | value |',
        '|---|---:|',
        f"| positive-total events | {conc['positive_total']:,}/{conc['events']:,} |",
        f"| positive-pair-lock events | {conc['positive_pair_lock']:,}/{conc['events']:,} |",
        f"| top-1 event total | {_fmt_money(conc['top1_total'])} |",
        f"| top-5 event total | {_fmt_money(conc['top5_total'])} |",
        f"| top-10 event total | {_fmt_money(conc['top10_total'])} |",
        f"| top-1 share | {_fmt_pct(conc['top1_share'])} |",
        f"| top-5 share | {_fmt_pct(conc['top5_share'])} |",
        f"| top-10 share | {_fmt_pct(conc['top10_share'])} |",
        '',
        '## Interpretation constraints',
        '',
        '- Pair lock is synthetic attribution, not a cash ledger.',
        '- Residual is an outcome-dependent byproduct, not proof of weather skill.',
        '- The 9w sample is selected and not a forward test.',
        '- Book-feature coverage is partial; completion inference is conditional.',
        '- Do not convert any band in this report into a new static strategy without a separate prereg.',
        '',
    ]
    return '\n'.join(lines)

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--input',
        default='data/research/end_horizon/target_pair_selection_9w_2026-10-27.json',
    )
    parser.add_argument('--json', default=None)
    parser.add_argument('--markdown', default=None)
    args = parser.parse_args()

    rows = load_rows(args.input)
    report = build_report(rows)
    if args.json:
        Path(args.json).write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + '\n',
            encoding='utf-8',
        )
    markdown = render_markdown(report)
    if args.markdown:
        Path(args.markdown).write_text(markdown, encoding='utf-8')
    else:
        print(markdown)


if __name__ == '__main__':
    main()
