#!/usr/bin/env python3
"""Attribute actual target-order PnL by role, leg, price, and event.

This is a historical, descriptive audit.  It does not add a trading gate or
change the frozen Stage-T protocol.  Orders are reconstructed from public
on-chain target order hashes; outcomes come from the strict verified union.
Unresolved orders are marked at zero payout in net-worst and full payout in
net-best.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fill_model as fm
import target_fill_copy_backtest as tfc
import target_taker_order_copy_oos as tto

FEE_UNITS_PER_CASH = 1_000_000.0
PRICE_EDGES = (0.0, 0.03, 0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9, 1.0000001)


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _lower(value: Any) -> str:
    return str(value or '').strip().lower()


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def order_economics(
    row: dict[str, Any], outcomes: dict[str, bool], fee: float
) -> dict[str, Any]:
    """Attach exact target-order economics to one admitted order."""
    cond = _lower(row.get('condition'))
    leg = _lower(row.get('_leg') or row.get('leg'))
    if leg not in {'yes', 'no'}:
        raise ValueError(f'order {row.get("order_hash")}: invalid leg {leg!r}')
    if _lower(row.get('side')) != 'buy':
        raise ValueError(f'order {row.get("order_hash")}: not a buy')
    shares = _finite(row.get('total_shares'))
    cost = _finite(row.get('total_cost'))
    fee_value = _finite(fee)
    if shares is None or shares <= 0:
        raise ValueError(f'order {row.get("order_hash")}: invalid shares')
    if cost is None or cost < 0:
        raise ValueError(f'order {row.get("order_hash")}: invalid cost')
    if fee_value is None or fee_value < 0:
        raise ValueError(f'order {row.get("order_hash")}: invalid fee')

    resolved = cond in outcomes and outcomes.get(cond) is not None
    outcome_yes = outcomes.get(cond)
    payout_unit = None
    if resolved:
        payout_unit = 1.0 if (
            (leg == 'yes' and outcome_yes is True)
            or (leg == 'no' and outcome_yes is False)
        ) else 0.0
        payout = shares * float(payout_unit)
        net_worst = payout - cost - fee_value
        net_best = net_worst
    else:
        payout = 0.0
        net_worst = -cost - fee_value
        net_best = shares - cost - fee_value

    return {
        'order_hash': str(row.get('order_hash') or '').lower(),
        'condition': cond,
        'role': _lower(row.get('role')),
        'side': _lower(row.get('side')),
        'leg': leg,
        'role_leg': f'{_lower(row.get("role"))}/{leg}',
        'event': str(row.get('_event') or ''),
        'signal_date': row.get('_signal_date'),
        'event_date': row.get('_event_date'),
        'first_ts': _finite(row.get('first_ts')),
        'shares': shares,
        'cost': cost,
        'fee': fee_value,
        'vwap': _finite(row.get('vwap')),
        'resolved': resolved,
        'outcome_yes': outcome_yes,
        'payout_unit': payout_unit,
        'payout': payout,
        'net_worst': net_worst,
        'net_best': net_best,
    }


def _concentration(values: Iterable[float]) -> dict[str, Any]:
    vals = [float(value) for value in values]
    positive = sorted((max(0.0, value) for value in vals), reverse=True)
    total = sum(vals)
    positive_total = sum(positive)
    return {
        'events': len(vals),
        'positive_events': sum(1 for value in vals if value > 0),
        'negative_events': sum(1 for value in vals if value < 0),
        'zero_events': sum(1 for value in vals if value == 0),
        'top1_event_share': positive[0] / positive_total if positive_total > 0 else None,
        'top5_event_share': sum(positive[:5]) / positive_total if positive_total > 0 else None,
        'leave_top1_net': total - (positive[0] if positive else 0.0),
        'leave_top5_net': total - sum(positive[:5]),
    }


def aggregate_order_economics(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate order economics while keeping event-level concentration."""
    shares = sum(float(row['shares']) for row in rows)
    cost = sum(float(row['cost']) for row in rows)
    fee = sum(float(row['fee']) for row in rows)
    payout = sum(float(row['payout']) for row in rows)
    net_worst = sum(float(row['net_worst']) for row in rows)
    net_best = sum(float(row['net_best']) for row in rows)
    resolved = [row for row in rows if row.get('resolved')]
    conditions = {str(row['condition']) for row in rows}
    resolved_conditions = {str(row['condition']) for row in resolved}
    event_net_worst = collections.defaultdict(float)
    event_net_best = collections.defaultdict(float)
    for row in rows:
        event = str(row.get('event') or '')
        event_net_worst[event] += float(row['net_worst'])
        event_net_best[event] += float(row['net_best'])
    concentration = _concentration(event_net_worst.values())
    return {
        'orders': len(rows),
        'shares': shares,
        'cost': cost,
        'fee': fee,
        'payout': payout,
        'net_worst': net_worst,
        'net_best': net_best,
        'unit_edge_worst': net_worst / shares if shares > 0 else None,
        'unit_edge_best': net_best / shares if shares > 0 else None,
        'resolved_orders': len(resolved),
        'unresolved_orders': len(rows) - len(resolved),
        'conditions': len(conditions),
        'resolved_conditions': len(resolved_conditions),
        'coverage': (
            len(resolved_conditions) / len(conditions) if conditions else None),
        'order_coverage': len(resolved) / len(rows) if rows else None,
        'events': concentration['events'],
        'positive_events': concentration['positive_events'],
        'negative_events': concentration['negative_events'],
        'zero_events': concentration['zero_events'],
        'top1_event_share': concentration['top1_event_share'],
        'top5_event_share': concentration['top5_event_share'],
        'leave_top1_net': concentration['leave_top1_net'],
        'leave_top5_net': concentration['leave_top5_net'],
        'bootstrap_95_net_worst': tfc._bootstrap_ci(event_net_worst.values()),
        'bootstrap_95_net_best': tfc._bootstrap_ci(event_net_best.values()),
        'event_net_worst': dict(event_net_worst),
        'event_net_best': dict(event_net_best),
    }


def aggregate_by_label(
    rows: Sequence[dict[str, Any]], label_key: str
) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        groups[str(row.get(label_key) or 'unknown')].append(row)
    return {label: aggregate_order_economics(items)
            for label, items in sorted(groups.items())}


def _bin_label(left: float, right: float, last: bool) -> str:
    return f'[{float(left)}, {float(right)}{"]" if last else ")"}'


def aggregate_price_bins(
    rows: Sequence[dict[str, Any]], edges: Sequence[float] = PRICE_EDGES
) -> dict[str, Any]:
    edge_values = tuple(float(edge) for edge in edges)
    if len(edge_values) < 2 or any(
            edge_values[i] >= edge_values[i + 1]
            for i in range(len(edge_values) - 1)):
        raise ValueError('price edges must be strictly increasing')
    bins = []
    missing = []
    for index in range(len(edge_values) - 1):
        lo, hi = edge_values[index], edge_values[index + 1]
        selected = [
            row for row in rows
            if row.get('vwap') is not None
            and lo <= float(row['vwap']) < hi
        ]
        summary = aggregate_order_economics(selected)
        summary['label'] = _bin_label(lo, hi, index == len(edge_values) - 2)
        summary['low'] = lo
        summary['high'] = hi
        bins.append(summary)
    for row in rows:
        if row.get('vwap') is None:
            missing.append(row)
    return {
        'edges': list(edge_values),
        'bins': bins,
        'missing': aggregate_order_economics(missing),
    }


def load_order_economics(
    *, result_path: str | Path, outcomes_path: str | Path
) -> tuple[list[dict[str, Any]], dict[str, int], dict[str, Any]]:
    result = json.loads(Path(result_path).read_text(encoding='utf-8'))
    sample = result.get('sample') or {}
    required = ('orders_path', 'fills_path', 'activity_paths',
                'universe_paths', 'universe_hist', 'start_date', 'end_date')
    missing = [key for key in required if not sample.get(key)]
    if missing:
        raise ValueError(f'result sample lacks fields: {missing}')
    condition_events = tto.load_condition_events(sample['activity_paths'])
    asset_map = fm.asset_map(
        [*sample['universe_paths'], sample['universe_hist']], strict=True)
    stats: dict[str, int] = {}
    orders = tto.load_target_orders(
        sample['orders_path'],
        condition_events=condition_events,
        asset_map=asset_map,
        start_date=sample['start_date'],
        end_date=sample['end_date'],
        stats=stats,
    )
    outcomes = tfc.load_outcomes(outcomes_path)
    fees: dict[str, float] = collections.defaultdict(float)
    with Path(sample['fills_path']).open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get('target_order'):
                order_hash = str(row.get('order_hash') or '').lower()
                fee = _finite(row.get('fee'))
                if order_hash and fee is not None:
                    fees[order_hash] += fee / FEE_UNITS_PER_CASH
    rows = [
        order_economics(row, outcomes, fees.get(
            str(row.get('order_hash') or '').lower(), 0.0))
        for row in orders
    ]
    source = {
        'result': str(result_path),
        'result_sha256': _sha256(result_path),
        'outcomes': str(outcomes_path),
        'outcomes_sha256': _sha256(outcomes_path),
        'orders': str(sample['orders_path']),
        'orders_sha256': _sha256(sample['orders_path']),
        'fills': str(sample['fills_path']),
        'fills_sha256': _sha256(sample['fills_path']),
        'activity_paths': list(sample['activity_paths']),
        'universe_paths': list(sample['universe_paths']),
        'universe_hist': str(sample['universe_hist']),
    }
    return rows, stats, source


def _write_json(path: str | Path, value: Any) -> None:
    Path(path).write_text(
        json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    with Path(path).open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')


def _write_readme(result: dict[str, Any], out_dir: Path) -> None:
    lines = [
        '# Target Action Economics — 2026-11-05',
        '',
        '- **Status:** `DIAGNOSTIC_ONLY`; production **NO-GO**.',
        '- Historical target-owned orders, exact verified outcomes, actual fees.',
        '- Unresolved orders are zero payout in net-worst and full payout in net-best.',
        '',
        '## Broad action branches',
        '',
        '| branch | orders | shares | net worst | unit worst | net best | order coverage | event CI worst | leave-top5 worst |',
        '|---|---:|---:|---:|---:|---:|---:|---|---:|',
    ]
    for label, row in result['by_role_leg'].items():
        ci = row['bootstrap_95_net_worst']
        ci_text = 'n/a' if ci is None else f'[{ci[0]:+.2f}, {ci[1]:+.2f}]'
        lines.append(
            f"| `{label}` | {row['orders']} | {row['shares']:.2f} | "
            f"{row['net_worst']:+.2f} | {row['unit_edge_worst']:+.4f} | "
            f"{row['net_best']:+.2f} | {row['order_coverage']:.2%} | "
            f"{ci_text} | {row['leave_top5_net']:+.2f} |")
    lines.extend([
        '',
        '## Data audit',
        '',
        f"- raw target order rows: **{result['audit']['raw_order_rows']}**",
        f"- admitted target orders: **{result['audit']['admitted_order_rows']}**",
        f"- dropped no-asset-leg rows: **{result['audit']['no_asset_leg']}**",
        f"- conditions: **{result['overall']['conditions']}**",
        f"- resolved conditions: **{result['overall']['resolved_conditions']}**",
        f"- order coverage: **{result['overall']['order_coverage']:.2%}**",
        '',
        '## Interpretation',
        '',
        '- Broad maker and taker target behavior is negative on net-worst.',
        '- The only historically positive branch is the already-studied narrow',
        '  fresh cheap-YES taker subset, not broad target market making.',
        '- Price-bin positives are small, tail-concentrated, and have CIs crossing',
        '  zero; they are not promoted as gates.',
        '- Forward full-order economics is not claimed because the verified',
        '  forward outcome map covers only the frozen selected subset.',
        '- No order, gate, parameter, or production status was changed.',
        '',
        'Production remains **NO-GO / no real money / no leverage**.',
    ])
    (out_dir / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def run(
    *, out_dir: str | Path, result_path: str | Path, outcomes_path: str | Path
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows, stats, source = load_order_economics(
        result_path=result_path, outcomes_path=outcomes_path)
    overall = aggregate_order_economics(rows)
    by_role = aggregate_by_label(rows, 'role')
    by_leg = aggregate_by_label(rows, 'leg')
    by_role_leg = aggregate_by_label(rows, 'role_leg')
    price_bins = {
        label: aggregate_price_bins(
            [row for row in rows if row['role_leg'] == label])
        for label in by_role_leg
    }
    checks = {
        'raw_rows_accounted': int(stats['raw_rows']) == sum(
            int(stats[key]) for key in (
                'admitted', 'invalid_json', 'non_object', 'no_event',
                'no_signal_date', 'no_asset_leg', 'outside_signal_window')),
        'orders_present': bool(rows),
        'all_orders_are_buys': all(row['side'] == 'buy' for row in rows),
        'all_roles_valid': all(row['role'] in {'maker', 'taker'} for row in rows),
        'all_legs_valid': all(row['leg'] in {'yes', 'no'} for row in rows),
        'all_economics_valid': all(
            row['shares'] > 0 and row['cost'] >= 0 and row['fee'] >= 0
            for row in rows),
        'role_net_reconciles': abs(
            sum(row['net_worst'] for row in by_role.values()) - overall['net_worst']) <= 1e-6,
        'role_leg_net_reconciles': abs(
            sum(row['net_worst'] for row in by_role_leg.values()) - overall['net_worst']) <= 1e-6,
        'price_bins_reconcile': abs(
            sum(
                row['net_worst']
                for branch in price_bins.values()
                for row in branch['bins']
            ) + sum(branch['missing']['net_worst'] for branch in price_bins.values())
            - overall['net_worst']) <= 1e-6,
    }
    checks['all_checks_pass'] = all(checks.values())
    if not checks['all_checks_pass']:
        raise RuntimeError(f'action economics checks failed: {checks}')
    result = {
        'kind': 'target_action_economics',
        'status': 'DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'overall': overall,
        'by_role': by_role,
        'by_leg': by_leg,
        'by_role_leg': by_role_leg,
        'audit': {
            'raw_order_rows': int(stats['raw_rows']),
            'admitted_order_rows': int(stats['admitted']),
            'no_asset_leg': int(stats['no_asset_leg']),
            'order_filter_counts': dict(stats),
        },
        'checks': checks,
        'source': source,
        'limitations': [
            'Historical descriptive audit only; not a new strategy or gate.',
            'Unresolved orders are zero payout in net-worst.',
            'Forward full-order economics is not claimed without a complete verified outcome map.',
            'MERGE/CONVERSION are not treated as alpha.',
            'Production remains NO-GO.',
        ],
    }
    _write_json(out_dir / 'RESULT.json', result)
    _write_json(out_dir / 'ROLE_LEG.json', {
        'kind': 'target_action_economics_role_leg',
        'status': 'DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'by_role': by_role,
        'by_leg': by_leg,
        'by_role_leg': by_role_leg,
    })
    _write_json(out_dir / 'PRICE_BINS.json', {
        'kind': 'target_action_economics_price_bins',
        'status': 'DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'edges': list(PRICE_EDGES),
        'by_role_leg': price_bins,
    })
    _write_json(out_dir / 'SOURCE_AUDIT.json', {
        'kind': 'target_action_economics_source_audit',
        'status': 'DIAGNOSTIC_ONLY',
        'production': 'NO-GO',
        'source': source,
        'audit': result['audit'],
        'checks': checks,
    })
    _write_jsonl(out_dir / 'ORDERS_WITH_ECONOMICS.jsonl', rows)
    _write_readme(result, out_dir)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    parser.add_argument('--result', required=True)
    parser.add_argument('--outcomes', required=True)
    args = parser.parse_args()
    result = run(out_dir=args.out, result_path=args.result,
                 outcomes_path=args.outcomes)
    print(json.dumps({
        'status': result['status'],
        'production': result['production'],
        'overall': {
            key: result['overall'].get(key)
            for key in ('orders', 'shares', 'net_worst', 'net_best',
                        'unit_edge_worst', 'coverage', 'order_coverage')
        },
        'checks': result['checks'],
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
