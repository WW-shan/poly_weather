#!/usr/bin/env python3
"""Attribute frozen forward copy fills to resolved and unresolved outcomes.

The tool re-evaluates one frozen Stage-T refresh artifact, then splits every
copied fill into:

* resolved: exact verified payout, realized copy PnL;
* unresolved: zero-payout cost in net-worst and maximum residual payout in
  net-best.

It does not change signals, filters, price, delay, size, or inventory rules.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable

import target_fill_copy_backtest as tfc
import target_taker_order_copy_oos as copy_audit

KIND = 'target_forward_resolution_attribution_v1'


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding='utf-8') as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append(row)
    return rows


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _markets_by_event(signals: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in signals:
        event = str(row.get('event') or '')
        markets = row.get('markets')
        if event and isinstance(markets, list) and markets:
            out.setdefault(event, markets)
    return out


def _concentration(event_pnl: dict[str, float]) -> dict[str, Any]:
    values = [float(value) for value in event_pnl.values()]
    positive = sorted((max(0.0, value) for value in values), reverse=True)
    positive_total = sum(positive)
    return {
        'event_count': len(values),
        'positive_events': sum(value > 0 for value in values),
        'negative_events': sum(value < 0 for value in values),
        'zero_events': sum(value == 0 for value in values),
        'top1_event_share': (
            positive[0] / positive_total if positive_total > 0 else None),
        'top5_event_share': (
            sum(positive[:5]) / positive_total if positive_total > 0 else None),
        'leave_top1_net': sum(values) - (positive[0] if positive else 0.0),
        'leave_top5_net': sum(values) - sum(positive[:5]),
    }


def attribute_event_results(
    event_results: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Recompute resolved/unresolved totals from evaluator fill details."""
    fills: list[dict[str, Any]] = []
    event_resolved_pnl: dict[str, float] = collections.defaultdict(float)
    for event in event_results:
        event_name = str(event.get('event') or '')
        for fill in event.get('fills_detail') or []:
            size = _finite(fill.get('size'))
            price = _finite(fill.get('price'))
            if size is None or size <= 0 or price is None or not 0 <= price <= 1:
                raise ValueError(f'{event_name}: invalid fill size or price')
            cost = size * price
            payout = fill.get('payout_unit')
            if payout is None:
                resolved = False
                pnl = None
                unresolved_cost = cost
                unresolved_max_payout = size
            else:
                payout_value = _finite(payout)
                if payout_value not in (0.0, 1.0):
                    raise ValueError(f'{event_name}: invalid payout_unit')
                resolved = True
                pnl = payout_value * size - cost
                unresolved_cost = 0.0
                unresolved_max_payout = 0.0
                event_resolved_pnl[event_name] += pnl
            fills.append({
                'event': event_name,
                'cond': str(fill.get('cond') or '').lower(),
                'request_index': fill.get('request_index'),
                'size': size,
                'price': price,
                'cost': cost,
                'resolved': resolved,
                'payout_unit': payout,
                'pnl': pnl,
                'unresolved_cost': unresolved_cost,
                'unresolved_max_payout': unresolved_max_payout,
                'net_worst': (pnl if resolved else -cost),
                'net_best': (pnl if resolved else size - cost),
            })

    resolved_fills = [row for row in fills if row['resolved']]
    unresolved_fills = [row for row in fills if not row['resolved']]
    buy_shares = sum(float(row['size']) for row in fills)
    buy_cost = sum(float(row['cost']) for row in fills)
    resolved_shares = sum(float(row['size']) for row in resolved_fills)
    resolved_cost = sum(float(row['cost']) for row in resolved_fills)
    resolved_pnl = sum(float(row['pnl']) for row in resolved_fills)
    unresolved_shares = sum(float(row['size']) for row in unresolved_fills)
    unresolved_cost = sum(float(row['unresolved_cost']) for row in unresolved_fills)
    unresolved_max = sum(
        float(row['unresolved_max_payout']) for row in unresolved_fills)
    event_pnl = dict(sorted(event_resolved_pnl.items()))
    concentration = _concentration(event_pnl)
    condition_payouts: dict[str, set[float]] = collections.defaultdict(set)
    for row in resolved_fills:
        cond = str(row.get('cond') or '')
        if cond:
            condition_payouts[cond].add(float(row['payout_unit']))
    overall = {
        'fills': len(fills),
        'buy_shares': buy_shares,
        'buy_cost': buy_cost,
        'resolved_fills': len(resolved_fills),
        'resolved_shares': resolved_shares,
        'resolved_cost': resolved_cost,
        'resolved_pnl': resolved_pnl,
        'resolved_only_unit': (
            resolved_pnl / resolved_shares if resolved_shares > 0 else None),
        'unresolved_fills': len(unresolved_fills),
        'unresolved_shares': unresolved_shares,
        'unresolved_cost': unresolved_cost,
        'unresolved_max_payout': unresolved_max,
        'unresolved_cost_fraction': (
            unresolved_cost / buy_cost if buy_cost > 0 else None),
        'net_worst': resolved_pnl - unresolved_cost,
        'net_best': resolved_pnl + unresolved_max - unresolved_cost,
        'resolved_conditions': len({
            row['cond'] for row in resolved_fills if row['cond']}),
        'winning_fills': sum(
            row['payout_unit'] == 1.0 for row in resolved_fills),
        'losing_fills': sum(
            row['payout_unit'] == 0.0 for row in resolved_fills),
        'winning_conditions': sum(
            outcomes == {1.0} for outcomes in condition_payouts.values()),
        'losing_conditions': sum(
            outcomes == {0.0} for outcomes in condition_payouts.values()),
        'mixed_outcome_conditions': sum(
            len(outcomes) > 1 for outcomes in condition_payouts.values()),
    }
    return {
        'overall': overall,
        'event_concentration': concentration,
        'event_resolved_pnl': event_pnl,
        'fills': fills,
    }


def _source_summary(result: dict[str, Any]) -> dict[str, Any]:
    primary = result.get('primary') or {}
    by_fee = primary.get('summary_by_fee') or {}
    summary = by_fee.get('0.0000') or by_fee.get('0.0')
    if isinstance(summary, dict):
        return summary
    if isinstance(primary.get('summary'), dict):
        return primary['summary']
    if isinstance(result.get('summary'), dict):
        return result['summary']
    raise ValueError('source result has no zero-fee primary summary')


def run(
    result_dir: str | Path,
    output_dir: str | Path,
    *,
    label: str | None = None,
) -> dict[str, Any]:
    result_dir = Path(result_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    source = json.loads((result_dir / 'result.json').read_text(encoding='utf-8'))
    signals = _load_jsonl(result_dir / 'selected_signals.jsonl')
    outcomes = tfc.load_outcomes(result_dir / 'VERIFIED_OUTCOMES.json')
    protocol = source.get('protocol') or {}
    summary, events = copy_audit.evaluate_requests(
        signals,
        markets_by_event=_markets_by_event(signals),
        outcomes=outcomes,
        select_only=True,
        fee_per_share=0.0,
        extra_ticks=float(protocol.get('extra_ticks', 1.0)),
        max_slippage=(
            None if protocol.get('max_slippage') is None
            else float(protocol['max_slippage'])),
    )
    expected = _source_summary(source)
    attribution = attribute_event_results(events)
    overall = attribution['overall']
    reproduction_fields = (
        'requests', 'fills', 'buy_shares', 'buy_cost', 'net_worst',
        'net_best', 'coverage', 'unit_edge')
    differences = {
        field: [summary.get(field), expected.get(field)]
        for field in reproduction_fields
        if _finite(summary.get(field)) is None
        or _finite(expected.get(field)) is None
        or abs(float(summary.get(field)) - float(expected.get(field))) > 1e-8
    }
    checks = {
        'source_summary_reproduced': not differences,
        'attribution_fill_count_matches': (
            overall['fills'] == int(summary.get('fills') or 0)),
        'attribution_shares_match': (
            abs(overall['buy_shares'] - float(summary.get('buy_shares') or 0))
            <= 1e-8),
        'attribution_net_worst_matches': (
            abs(overall['net_worst'] - float(summary.get('net_worst') or 0))
            <= 1e-8),
        'attribution_net_best_matches': (
            abs(overall['net_best'] - float(summary.get('net_best') or 0))
            <= 1e-8),
        'classification_closes_fills': (
            overall['resolved_fills'] + overall['unresolved_fills']
            == overall['fills']),
        'classification_closes_shares': (
            abs(overall['resolved_shares'] + overall['unresolved_shares']
                - overall['buy_shares']) <= 1e-8),
        'classification_closes_cost': (
            abs(overall['resolved_cost'] + overall['unresolved_cost']
                - overall['buy_cost']) <= 1e-8),
    }
    checks['all_checks_pass'] = all(checks.values())
    coverage = float(summary.get('coverage') or 0.0)
    fills = int(summary.get('fills') or 0)
    gates = {
        'settlement_coverage_ge_0_95': coverage >= 0.95,
        'fills_ge_100': fills >= 100,
    }
    status = 'DATA_BLOCKED' if not all(gates.values()) else 'EXPLORATORY'
    payload = {
        'kind': KIND,
        'label': label or result_dir.name,
        'status': status,
        'production': 'NO-GO',
        'sample': {
            'signals': len(signals),
            'events': len(events),
            'outcome_conditions': len(outcomes),
            'requests': int(summary.get('requests') or 0),
            'matched_requests': int(summary.get('matched_requests') or 0),
            'request_coverage': summary.get('request_coverage'),
            'settlement_coverage': coverage,
            'fills': fills,
        },
        'gates': gates,
        'checks': checks,
        'reproduction_differences': differences,
        'overall': overall,
        'event_concentration': attribution['event_concentration'],
        'source_audit': {
            'result_dir': str(result_dir),
            'result_sha256': _sha256(result_dir / 'result.json'),
            'signals_sha256': _sha256(result_dir / 'selected_signals.jsonl'),
            'outcomes_sha256': _sha256(result_dir / 'VERIFIED_OUTCOMES.json'),
            'result_events': len(events),
        },
        'limitations': [
            'Resolved-only PnL is a partial diagnostic, not a final strategy return.',
            'Unresolved fills are marked at zero payout in net-worst and maximum payout in net-best.',
            'No signal, filter, delay, price, size, or inventory rule is changed.',
            'The copy simulation remains select-only; no merge or conversion is assumed.',
            'Production remains NO-GO.',
        ],
    }
    _write_jsonl(output_dir / 'FILLS.jsonl', attribution['fills'])
    (output_dir / 'RESULT.json').write_text(
        json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    _write_readme(output_dir / 'README.md', payload)
    return payload


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with path.open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')


def _write_readme(path: Path, result: dict[str, Any]) -> None:
    sample = result['sample']
    overall = result['overall']
    concentration = result['event_concentration']
    lines = [
        '# Forward Resolution Attribution',
        '',
        f"- **Label:** `{result['label']}`",
        f"- **Status:** `{result['status']}`; production **NO-GO**.",
        f"- **Requests / fills:** {sample['requests']} / {sample['fills']}",
        f"- **Settlement coverage:** {sample['settlement_coverage']:.2%}",
        f"- **Net worst / best:** {overall['net_worst']:+.4f} / {overall['net_best']:+.4f}",
        '',
        '## Resolved vs unresolved',
        '',
        f"- resolved fills: **{overall['resolved_fills']} / {overall['fills']}**",
        f"- resolved PnL: **{overall['resolved_pnl']:+.4f}**",
        f"- resolved-only unit: **{overall['resolved_only_unit'] * 100:+.4f}c/share**",
        f"- unresolved fills: **{overall['unresolved_fills']}**",
        f"- unresolved cost: **${overall['unresolved_cost']:.4f}**",
        f"- unresolved cost fraction: **{overall['unresolved_cost_fraction']:.2%}**",
        f"- resolved positive / negative events: "
        f"**{concentration['positive_events']} / {concentration['negative_events']}**",
        f"- winning / losing conditions: "
        f"**{overall['winning_conditions']} / {overall['losing_conditions']}**",
        f"- leave-top1 / leave-top5: "
        f"**{concentration['leave_top1_net']:+.4f} / {concentration['leave_top5_net']:+.4f}**",
        '',
        'Resolved-only PnL is a partial diagnostic. It does not alter the frozen',
        'strategy or add a production gate. Production remains NO-GO.',
    ]
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result-dir', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--label')
    args = parser.parse_args()
    result = run(args.result_dir, args.output_dir, label=args.label)
    print(json.dumps({
        'status': result['status'],
        'checks': result['checks'],
        'overall': result['overall'],
        'event_concentration': result['event_concentration'],
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()


__all__ = ['attribute_event_results', 'run', 'main']
