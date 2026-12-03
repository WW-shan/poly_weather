#!/usr/bin/env python3
"""Split frozen Stage-U copy fills into resolved PnL and unresolved cost.

This is descriptive attribution, not a new strategy or gate.  The full
select-only simulation is run once; fills are then labelled by the signal's
pre-trade inventory context.  Resolved fills use the frozen outcome map, while
unresolved fills are reported at zero payout (worst case) and at maximum
residual payout (best case).

Run:
  python3 scripts/target_inventory_resolution_attribution.py \
    --signals <SIGNALS_WITH_INVENTORY.jsonl> \
    --outcomes <outcomes.json> \
    --expected-summary <result.json> \
    --out <output-dir> \
    --label <sample-label>
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_fill_copy_backtest as tfc
import target_inventory_context as tic


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _lower(value: Any) -> str:
    return str(value or '').strip().lower()


def _load_expected_summary(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if isinstance(data, dict):
        primary = data.get('primary')
        if isinstance(primary, dict) and isinstance(primary.get('summary'), dict):
            return primary['summary']
        summary = data.get('summary')
        if isinstance(summary, dict) and 'fills' in summary:
            return summary
        if 'fills' in data:
            return data
    raise ValueError(f'{path}: no summary object found')


def _new_group() -> dict[str, Any]:
    return {
        'requests': 0,
        'matched_requests': 0,
        'fills': 0,
        'buy_shares': 0.0,
        'buy_cost': 0.0,
        'resolved_fills': 0,
        'resolved_shares': 0.0,
        'resolved_cost': 0.0,
        'resolved_pnl': 0.0,
        'unresolved_fills': 0,
        'unresolved_shares': 0.0,
        'unresolved_cost': 0.0,
        'unresolved_max_payout': 0.0,
        'filled_conditions': set(),
        'resolved_conditions': set(),
        'events_with_fills': set(),
        'events_with_resolved_fills': set(),
        'event_net_worst': collections.defaultdict(float),
        'event_resolved_pnl': collections.defaultdict(float),
        'filled_requests': set(),
        'target_shares': 0.0,
        'price_delta_sum': 0.0,
        'price_delta_count': 0,
        'fill_ratio_sum': 0.0,
        'fill_ratio_count': 0,
        'extra_cost': 0.0,
        'resolved_extra_cost': 0.0,
        'unresolved_extra_cost': 0.0,
        'copy_delay_sum': 0.0,
        'copy_delay_count': 0,
        'book_wait_sum': 0.0,
        'book_wait_count': 0,
    }


def build_fill_rows(signals: list[dict[str, Any]],
                    event_results: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map every simulated fill back to its signal and resolution state."""
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for signal in signals:
        by_event[str(signal['event'])].append(signal)
    rows: list[dict[str, Any]] = []
    for result in event_results:
        event = str(result.get('event'))
        requests = by_event.get(event, [])
        for fill in result.get('fills_detail') or []:
            try:
                request_index = int(fill['request_index'])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    f'{event}: invalid fill request_index') from exc
            if request_index < 0 or request_index >= len(requests):
                raise ValueError(
                    f'{event}: fill request_index {request_index} cannot be mapped')
            signal = requests[request_index]
            cond = _lower(fill.get('cond') or signal.get('cond'))
            side = _lower(fill.get('side') or signal.get('side'))
            if side not in ('yes', 'no'):
                raise ValueError(f'{event}: fill has invalid side {side!r}')
            size = _finite(fill.get('size'))
            price = _finite(fill.get('price'))
            if size is None or size < 0 or price is None or not 0 <= price <= 1:
                raise ValueError(f'{event}: fill has invalid size/price')
            outcome_yes = fill.get('outcome_yes')
            payout_unit = fill.get('payout_unit')
            has_outcome = outcome_yes is not None
            has_payout = payout_unit is not None
            if has_outcome != has_payout:
                raise ValueError(f'{event}: fill resolution fields inconsistent')
            if has_payout:
                payout = _finite(payout_unit)
                if payout not in (0.0, 1.0):
                    raise ValueError(f'{event}: fill payout_unit must be 0 or 1')
                resolved = True
                pnl = payout * size - size * price
                unresolved_cost = 0.0
                unresolved_max_payout = 0.0
                net_worst = pnl
                net_best = pnl
            else:
                resolved = False
                pnl = None
                unresolved_cost = size * price
                unresolved_max_payout = size
                net_worst = -unresolved_cost
                net_best = size - unresolved_cost
            signal_price = _finite(signal.get('signal_price'))
            target_size = _finite(signal.get('target_size'))
            price_delta = (
                price - signal_price if signal_price is not None else None)
            fill_ratio = (
                size / target_size
                if target_size is not None and target_size > 0 else None)
            signal_ts = _finite(signal.get('signal_ts'))
            exec_ts = _finite(signal.get('exec_ts'))
            book_ts = _finite(signal.get('book_ts'))
            copy_delay = (
                exec_ts - signal_ts
                if exec_ts is not None and signal_ts is not None else None)
            book_wait = (
                book_ts - exec_ts
                if book_ts is not None and exec_ts is not None else None)
            rows.append({
                'event': event,
                'cond': cond,
                'request_index': request_index,
                'inventory_context': str(signal['inventory_context']),
                'prior_buy_context': str(signal['prior_buy_context']),
                'side': side,
                'size': size,
                'price': price,
                'cost': size * price,
                'target_size': target_size,
                'signal_price': signal_price,
                'price_delta': price_delta,
                'extra_cost': price_delta * size if price_delta is not None else None,
                'fill_ratio': fill_ratio,
                'copy_delay_seconds': copy_delay,
                'book_wait_seconds': book_wait,
                'resolved': resolved,
                'outcome_yes': outcome_yes,
                'payout_unit': payout_unit,
                'pnl': pnl,
                'unresolved_cost': unresolved_cost,
                'unresolved_max_payout': unresolved_max_payout,
                'net_worst': net_worst,
                'net_best': net_best,
            })
    return rows


def _concentration(event_net: dict[str, float]) -> dict[str, Any]:
    values = [float(value) for value in event_net.values()]
    positive = sorted((max(0.0, value) for value in values), reverse=True)
    positive_total = sum(positive)
    total = sum(values)
    return {
        'event_count': len(values),
        'positive_events': sum(1 for value in values if value > 0),
        'negative_events': sum(1 for value in values if value < 0),
        'zero_events': sum(1 for value in values if value == 0),
        'top1_event_share': positive[0] / positive_total if positive_total > 0 else None,
        'top5_event_share': sum(positive[:5]) / positive_total if positive_total > 0 else None,
        'leave_top1_net': total - (positive[0] if positive else 0.0),
        'leave_top5_net': total - sum(positive[:5]),
    }


def _compact_group(group: dict[str, Any]) -> dict[str, Any]:
    filled = len(group['filled_conditions'])
    resolved = len(group['resolved_conditions'])
    buy_shares = float(group['buy_shares'])
    buy_cost = float(group['buy_cost'])
    resolved_shares = float(group['resolved_shares'])
    unresolved_cost = float(group['unresolved_cost'])
    resolved_pnl = float(group['resolved_pnl'])
    net_worst = resolved_pnl - unresolved_cost
    net_best = resolved_pnl + float(group['unresolved_max_payout']) - unresolved_cost
    event_net_worst = dict(group['event_net_worst'])
    event_resolved_pnl = dict(group['event_resolved_pnl'])
    worst_concentration = _concentration(event_net_worst)
    resolved_concentration = _concentration(event_resolved_pnl)
    out = {
        'requests': group['requests'],
        'matched_requests': group['matched_requests'],
        'request_coverage': (
            group['matched_requests'] / group['requests'] if group['requests'] else None),
        'fills': group['fills'],
        'buy_shares': buy_shares,
        'buy_cost': buy_cost,
        'resolved_fills': group['resolved_fills'],
        'resolved_shares': resolved_shares,
        'resolved_cost': group['resolved_cost'],
        'resolved_pnl': resolved_pnl,
        'unresolved_fills': group['unresolved_fills'],
        'unresolved_shares': group['unresolved_shares'],
        'unresolved_cost': unresolved_cost,
        'unresolved_max_payout': group['unresolved_max_payout'],
        'net_worst': net_worst,
        'net_best': net_best,
        'unit_edge_worst': net_worst / buy_shares if buy_shares > 0 else None,
        'resolved_only_unit': resolved_pnl / resolved_shares if resolved_shares > 0 else None,
        'fill_resolution_rate': group['resolved_fills'] / group['fills'] if group['fills'] else None,
        'share_resolution_rate': resolved_shares / buy_shares if buy_shares > 0 else None,
        'filled_conditions': filled,
        'resolved_conditions': resolved,
        'coverage': resolved / filled if filled else None,
        'unresolved_cost_fraction': unresolved_cost / buy_cost if buy_cost > 0 else None,
        'target_shares': float(group['target_shares']),
        'copy_shares': buy_shares,
        'copy_to_target_share_ratio': (
            buy_shares / float(group['target_shares'])
            if group['target_shares'] > 0 else None),
        'mean_price_delta': (
            group['price_delta_sum'] / group['price_delta_count']
            if group['price_delta_count'] else None),
        'mean_fill_ratio': (
            group['fill_ratio_sum'] / group['fill_ratio_count']
            if group['fill_ratio_count'] else None),
        'extra_cost': group['extra_cost'],
        'resolved_extra_cost': group['resolved_extra_cost'],
        'unresolved_extra_cost': group['unresolved_extra_cost'],
        'mean_copy_delay_seconds': (
            group['copy_delay_sum'] / group['copy_delay_count']
            if group['copy_delay_count'] else None),
        'mean_book_wait_seconds': (
            group['book_wait_sum'] / group['book_wait_count']
            if group['book_wait_count'] else None),
        'bootstrap_95_net_worst': tfc._bootstrap_ci(event_net_worst.values()),
        'bootstrap_95_resolved_pnl': tfc._bootstrap_ci(event_resolved_pnl.values()),
        'events_with_fills': len(group['events_with_fills']),
        'events_with_resolved_fills': len(group['events_with_resolved_fills']),
        'event_net_worst': event_net_worst,
        'event_resolved_pnl': event_resolved_pnl,
        'worst_concentration': worst_concentration,
        'resolved_concentration': resolved_concentration,
    }
    out.update({
        'positive_events': worst_concentration['positive_events'],
        'negative_events': worst_concentration['negative_events'],
        'zero_events': worst_concentration['zero_events'],
        'top1_event_share': worst_concentration['top1_event_share'],
        'top5_event_share': worst_concentration['top5_event_share'],
        'leave_top1_net': worst_concentration['leave_top1_net'],
        'leave_top5_net': worst_concentration['leave_top5_net'],
        'resolved_positive_events': resolved_concentration['positive_events'],
        'resolved_negative_events': resolved_concentration['negative_events'],
        'resolved_zero_events': resolved_concentration['zero_events'],
        'resolved_top1_event_share': resolved_concentration['top1_event_share'],
        'resolved_top5_event_share': resolved_concentration['top5_event_share'],
        'resolved_leave_top1_net': resolved_concentration['leave_top1_net'],
        'resolved_leave_top5_net': resolved_concentration['leave_top5_net'],
    })
    return out


def _attribute_rows(signals: list[dict[str, Any]], rows: list[dict[str, Any]],
                    label_key: str | None) -> dict[str, dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for signal in signals:
        label = 'ALL' if label_key is None else str(signal[label_key])
        group = groups.setdefault(label, _new_group())
        group['requests'] += 1
        if signal.get('book') is not None:
            group['matched_requests'] += 1
        group['event_net_worst'].setdefault(str(signal['event']), 0.0)
    for row in rows:
        label = 'ALL' if label_key is None else str(row[label_key])
        group = groups.get(label)
        if group is None:
            raise ValueError(f'fill label {label!r} has no signal group')
        size = float(row['size'])
        cost = float(row['cost'])
        group['fills'] += 1
        group['buy_shares'] += size
        group['buy_cost'] += cost
        group['filled_conditions'].add(row['cond'])
        group['events_with_fills'].add(row['event'])
        group['event_net_worst'][row['event']] += float(row['net_worst'])
        request_key = (row['event'], row['request_index'])
        if request_key not in group['filled_requests']:
            group['filled_requests'].add(request_key)
            if row['target_size'] is not None:
                group['target_shares'] += float(row['target_size'])
        if row['price_delta'] is not None:
            delta = float(row['price_delta'])
            extra = float(row['extra_cost'])
            group['price_delta_sum'] += delta
            group['price_delta_count'] += 1
            group['extra_cost'] += extra
            if row['resolved']:
                group['resolved_extra_cost'] += extra
            else:
                group['unresolved_extra_cost'] += extra
        if row['fill_ratio'] is not None:
            group['fill_ratio_sum'] += float(row['fill_ratio'])
            group['fill_ratio_count'] += 1
        if row['copy_delay_seconds'] is not None:
            group['copy_delay_sum'] += float(row['copy_delay_seconds'])
            group['copy_delay_count'] += 1
        if row['book_wait_seconds'] is not None:
            group['book_wait_sum'] += float(row['book_wait_seconds'])
            group['book_wait_count'] += 1
        if row['resolved']:
            group['resolved_fills'] += 1
            group['resolved_shares'] += size
            group['resolved_cost'] += cost
            group['resolved_pnl'] += float(row['pnl'])
            group['resolved_conditions'].add(row['cond'])
            group['events_with_resolved_fills'].add(row['event'])
            group['event_resolved_pnl'][row['event']] += float(row['pnl'])
        else:
            group['unresolved_fills'] += 1
            group['unresolved_shares'] += size
            group['unresolved_cost'] += cost
            group['unresolved_max_payout'] += float(row['unresolved_max_payout'])
    return {label: _compact_group(group) for label, group in groups.items()}


def attribute_fills(signals: list[dict[str, Any]],
                    event_results: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = build_fill_rows(signals, event_results)
    by_context = _attribute_rows(signals, rows, 'inventory_context')
    by_prior = _attribute_rows(signals, rows, 'prior_buy_context')
    by_side = _attribute_rows(signals, rows, 'side')
    overall = _attribute_rows(signals, rows, None)['ALL']
    return {
        'overall': overall,
        'by_inventory_context': by_context,
        'by_prior_buy_context': by_prior,
        'by_side': by_side,
        'fill_rows': rows,
    }


def _fmt_money(value: Any) -> str:
    return 'n/a' if value is None else f'{float(value):+.2f}'


def _fmt_unit(value: Any) -> str:
    return 'n/a' if value is None else f'{100 * float(value):+.2f}c'


def _fmt_cost(value: Any) -> str:
    return 'n/a' if value is None else f'${float(value):.2f}'


def _fmt_pct(value: Any) -> str:
    return 'n/a' if value is None else f'{100 * float(value):.1f}%'


def _fmt_ci(value: Any) -> str:
    if not value:
        return 'n/a'
    return f'[{float(value[0]):+.2f}, {float(value[1]):+.2f}]'


def _write_readme(result: dict[str, Any], out_dir: Path) -> None:
    overall = result['overall']
    lines = [
        f"# Resolution Attribution — {result['label']}",
        '',
        f"- **Status:** `{result['status']}`; production **NO-GO**.",
        f"- **Signals:** {result['sample']['signals']}; "
        f"**events:** {result['sample']['events']}; **fills:** {overall['fills']}.",
        '- Resolved fills use the frozen outcome map. Unresolved fills are '
        'reported at zero payout in worst case and maximum residual payout in '
        'best case.',
        '',
        '## Full simulation reproduction',
        '',
        f"- matches frozen summary: **{result['checks']['full_reproduction']['matches']}**",
        f"- fills: **{overall['fills']}**",
        f"- shares: **{overall['buy_shares']:.6f}**",
        f"- net worst: **{_fmt_money(overall['net_worst'])}**",
        f"- net best: **{_fmt_money(overall['net_best'])}**",
        f"- coverage: **{_fmt_pct(overall['coverage'])}**",
        '',
        '## Resolved vs unresolved',
        '',
        '| metric | value |',
        '|---|---:|',
        f"| resolved fills | {overall['resolved_fills']} / {overall['fills']} |",
        f"| resolved shares | {overall['resolved_shares']:.2f} |",
        f"| resolved PnL | **{_fmt_money(overall['resolved_pnl'])}** |",
        f"| resolved-only unit | **{_fmt_unit(overall['resolved_only_unit'])}** |",
        f"| unresolved fills | {overall['unresolved_fills']} |",
        f"| unresolved cost | **{_fmt_cost(overall['unresolved_cost'])}** |",
        f"| unresolved cost fraction | **{_fmt_pct(overall['unresolved_cost_fraction'])}** |",
        f"| worst-case total | **{_fmt_money(overall['net_worst'])}** |",
        f"| best-case total | **{_fmt_money(overall['net_best'])}** |",
        f"| resolved-only event CI | {_fmt_ci(overall['bootstrap_95_resolved_pnl'])} |",
        '',
        '## Execution gap vs target signal',
        '',
        '| metric | value |',
        '|---|---:|',
        f"| target shares on filled requests | {overall['target_shares']:.2f} |",
        f"| copy shares | {overall['copy_shares']:.2f} |",
        f"| copy / target share ratio | {_fmt_pct(overall['copy_to_target_share_ratio'])} |",
        f"| mean copy - target price | {_fmt_unit(overall['mean_price_delta'])} |",
        f"| mean fill ratio | {_fmt_pct(overall['mean_fill_ratio'])} |",
        f"| extra cost vs target | {_fmt_cost(overall['extra_cost'])} |",
        f"| resolved extra cost | {_fmt_cost(overall['resolved_extra_cost'])} |",
        f"| unresolved extra cost | {_fmt_cost(overall['unresolved_extra_cost'])} |",
        f"| mean copy delay | {overall['mean_copy_delay_seconds']:.1f}s |",
        f"| mean book wait | {overall['mean_book_wait_seconds']:.1f}s |",
        '',
        '## Inventory context',
        '',
        '| context | fills | resolved | unresolved | resolved PnL | resolved unit | unresolved cost | coverage |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for name, row in sorted(result['by_inventory_context'].items()):
        unit = row['resolved_only_unit']
        lines.append(
            f"| `{name}` | {row['fills']} | {row['resolved_fills']} | "
            f"{row['unresolved_fills']} | {_fmt_money(row['resolved_pnl'])} | "
            f"{_fmt_unit(unit)} | "
            f"{_fmt_cost(row['unresolved_cost'])} | {_fmt_pct(row['coverage'])} |")
    lines.extend([
        '',
        '## Prior observed BUY context',
        '',
        '| context | fills | resolved | unresolved | resolved PnL | resolved unit | unresolved cost | coverage |',
        '|---|---:|---:|---:|---:|---:|---:|---:|',
    ])
    for name, row in sorted(result['by_prior_buy_context'].items()):
        unit = row['resolved_only_unit']
        lines.append(
            f"| `{name}` | {row['fills']} | {row['resolved_fills']} | "
            f"{row['unresolved_fills']} | {_fmt_money(row['resolved_pnl'])} | "
            f"{_fmt_unit(unit)} | "
            f"{_fmt_cost(row['unresolved_cost'])} | {_fmt_pct(row['coverage'])} |")
    lines.extend([
        '',
        '## Interpretation',
        '',
        '- Resolved-only PnL is a partial diagnostic, not a promotable return.',
        '- Unresolved fills are still marked at zero in net worst; this is not a '
        'final loss estimate.',
        '- No strategy parameter, gate, order, or production status was changed.',
        '- Production remains **NO-GO / no real money / no leverage**.',
    ])
    (out_dir / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def run(*, signals_path: str | Path, outcomes_path: str | Path,
        expected_summary_path: str | Path, out_dir: str | Path,
        label: str) -> dict[str, Any]:
    signals_path = Path(signals_path)
    outcomes_path = Path(outcomes_path)
    expected_summary_path = Path(expected_summary_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    signals = list(tic._load_jsonl(signals_path))
    outcomes = tfc.load_outcomes(outcomes_path)
    expected = _load_expected_summary(expected_summary_path)
    summary, event_results, _ = tic.simulate_full_requests(
        signals, outcomes, fee_per_share=0.0)
    attribution = attribute_fills(signals, event_results)
    overall = attribution['overall']
    reproduction = tic._compare_summary(summary, expected)
    checks = {
        'full_reproduction': reproduction,
        'fills_match': overall['fills'] == int(summary.get('fills') or 0),
        'shares_match': abs(overall['buy_shares'] - float(summary.get('buy_shares') or 0.0)) <= 1e-8,
        'net_worst_match': abs(overall['net_worst'] - float(summary.get('net_worst') or 0.0)) <= 1e-8,
        'net_best_match': abs(overall['net_best'] - float(summary.get('net_best') or 0.0)) <= 1e-8,
        'unresolved_cost_match': abs(
            overall['unresolved_cost'] - float(summary.get('unresolved_cost') or 0.0)) <= 1e-8,
        'coverage_match': abs(
            float(overall['coverage'] or 0.0) - float(summary.get('coverage') or 0.0)) <= 1e-12,
        'fill_classification_match': (
            overall['resolved_fills'] + overall['unresolved_fills'] == overall['fills']),
        'share_classification_match': abs(
            overall['resolved_shares'] + overall['unresolved_shares']
            - overall['buy_shares']) <= 1e-8,
        'cost_classification_match': abs(
            overall['resolved_cost'] + overall['unresolved_cost']
            - overall['buy_cost']) <= 1e-8,
    }
    checks['all_checks_pass'] = bool(
        checks['full_reproduction']['matches']
        and checks['fills_match']
        and checks['shares_match']
        and checks['net_worst_match']
        and checks['net_best_match']
        and checks['unresolved_cost_match']
        and checks['coverage_match']
        and checks['fill_classification_match']
        and checks['share_classification_match']
        and checks['cost_classification_match']
    )
    settlement_gate = bool(
        summary.get('coverage') is not None and float(summary['coverage']) >= 0.95)
    fill_gate = int(summary.get('fills') or 0) >= 100
    status = 'DATA_BLOCKED' if not (settlement_gate and fill_gate) else 'EXPLORATORY'
    source_audit = {
        'label': label,
        'signals': str(signals_path),
        'signals_sha256': tic._sha256(signals_path),
        'outcomes': str(outcomes_path),
        'outcomes_sha256': tic._sha256(outcomes_path),
        'expected_summary': str(expected_summary_path),
        'expected_summary_sha256': tic._sha256(expected_summary_path),
        'signals_rows': len(signals),
        'outcome_conditions': len(outcomes),
        'event_results': len(event_results),
    }
    result = {
        'kind': 'target_inventory_resolution_attribution',
        'label': label,
        'status': status,
        'production': 'NO-GO',
        'sample': {
            'signals': len(signals),
            'events': len(event_results),
            'outcome_conditions': len(outcomes),
            'fills': overall['fills'],
            'resolved_fills': overall['resolved_fills'],
            'unresolved_fills': overall['unresolved_fills'],
        },
        'settlement_gate': settlement_gate,
        'fill_gate': fill_gate,
        'checks': checks,
        'overall': overall,
        'by_inventory_context': attribution['by_inventory_context'],
        'by_prior_buy_context': attribution['by_prior_buy_context'],
        'by_side': attribution['by_side'],
        'source_audit': source_audit,
        'limitations': [
            'Resolved-only PnL is a partial diagnostic, not a final strategy return.',
            'Unresolved fills are marked at zero payout in net worst; the unresolved tail is not resolved.',
            'This does not add or change a production gate.',
            'The copy simulation remains select-only; no target MERGE/CONVERSION path is assumed.',
            'Production remains NO-GO.',
        ],
    }
    if not checks['all_checks_pass']:
        raise RuntimeError(f'{label}: attribution checks failed: {checks}')
    tic._write_jsonl(out_dir / 'FILLS.jsonl', attribution['fill_rows'])
    tic._write_json(out_dir / 'SOURCE_AUDIT.json', source_audit)
    tic._write_json(out_dir / 'RESULT.json', result)
    _write_readme(result, out_dir)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--signals', required=True)
    parser.add_argument('--outcomes', required=True)
    parser.add_argument('--expected-summary', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--label', required=True)
    args = parser.parse_args()
    result = run(
        signals_path=args.signals,
        outcomes_path=args.outcomes,
        expected_summary_path=args.expected_summary,
        out_dir=args.out,
        label=args.label,
    )
    print(json.dumps({
        'label': result['label'],
        'status': result['status'],
        'overall': {
            key: result['overall'].get(key)
            for key in ('fills', 'resolved_fills', 'unresolved_fills',
                        'resolved_pnl', 'unresolved_cost', 'net_worst',
                        'net_best', 'coverage', 'bootstrap_95_resolved_pnl')
        },
        'checks': result['checks'],
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
