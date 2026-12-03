#!/usr/bin/env python3
"""Refresh a frozen Stage-T forward result with newer verified settlements.

The strategy inputs stay frozen: this tool copies `selected_signals.jsonl`
byte-for-byte and re-evaluates exactly those requests against a newer
settlement cache.  It does not regenerate signals from a newer universe, does
not filter on outcomes, and does not change strategy parameters.

Only cache rows classified as `verified` by `pmlib.resolution_provenance()` are
used.  Legacy winner-only rows are excluded from the refresh.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib
import target_taker_order_copy_oos as audit
import target_fill_copy_backtest as tfc

KIND = 'target_taker_order_copy_oos_v4_signal_date_settlement_refresh'
STATUS = 'INTERIM_SETTLEMENT_REFRESH'
PRESERVE_FILES = ('PREREG.json', 'PREREG.md', 'PREREG.json.sha256')


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding='utf-8') as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append(row)
    return rows


def load_verified_outcomes(path: str | Path) -> dict[str, bool]:
    """Load only CLOB-committed, provenance-verified outcomes."""
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(doc, dict):
        raise ValueError('settlement cache is not an object')
    out: dict[str, bool] = {}
    for cond, row in doc.items():
        if not isinstance(row, dict):
            continue
        provenance = pmlib.resolution_provenance(str(cond).lower(), row)
        if provenance['status'] != 'verified':
            continue
        if isinstance(row.get('yes'), bool):
            out[str(cond).lower()] = bool(row['yes'])
    return out


def _markets_by_event(signals: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in signals:
        event = str(row.get('event') or '')
        markets = row.get('markets')
        if event and isinstance(markets, list) and markets:
            out.setdefault(event, markets)
    return out


def _compact_events(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = (
        'event', 'fills', 'fill_events', 'buy_cost', 'buy_shares',
        'merge_shares', 'merge_cash', 'conversion_count', 'conversion_cash',
        'net_worst', 'net_best', 'traded_conditions', 'settlement_conditions',
        'resolved_conditions', 'coverage', 'peak_capital',
    )
    return [{key: row.get(key) for key in keys} for row in rows]


def _evaluate(signals: list[dict[str, Any]], *, outcomes: dict[str, bool],
              fee: float, protocol: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    return audit.evaluate_requests(
        signals,
        markets_by_event=_markets_by_event(signals),
        outcomes=outcomes,
        select_only=True,
        fee_per_share=float(fee),
        extra_ticks=float(protocol.get('extra_ticks', 1.0)),
        max_slippage=(
            None if protocol.get('max_slippage') is None
            else float(protocol['max_slippage'])),
    )


def _fees(source_result: dict[str, Any]) -> list[float]:
    summaries = ((source_result.get('primary') or {}).get('summary_by_fee') or {})
    fees = []
    for key in summaries:
        try:
            fees.append(float(key))
        except (TypeError, ValueError):
            continue
    return sorted(set(fees)) or [0.0, 0.005, 0.01]


def _date_and_half_summaries(
    signals: list[dict[str, Any]], *, outcomes: dict[str, bool],
    protocol: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    by_date: dict[str, list[dict[str, Any]]] = {}
    for row in signals:
        date = str(row.get('_signal_date') or '')
        if date:
            by_date.setdefault(date, []).append(row)
    date_summaries = {}
    for date, rows in sorted(by_date.items()):
        summary, _ = _evaluate(rows, outcomes=outcomes, fee=0.0, protocol=protocol)
        summary['scenario'] = f'date_{date}'
        date_summaries[date] = summary
    halves = {}
    for label, lo, hi in (
            ('development', '2026-10-27', '2026-10-30'),
            ('post_hoc_oos', '2026-10-31', '2026-11-03')):
        rows = [
            row for date, items in by_date.items()
            if lo <= date <= hi for row in items
        ]
        summary, _ = _evaluate(rows, outcomes=outcomes, fee=0.0, protocol=protocol)
        summary['scenario'] = label
        halves[label] = summary
    return date_summaries, halves


def _traded_conditions(events: Iterable[dict[str, Any]]) -> list[str]:
    out = set()
    for event in events:
        for fill in event.get('fills_detail') or []:
            if isinstance(fill, dict) and fill.get('cond'):
                out.add(str(fill['cond']).lower())
    return sorted(out)


def _unresolved_rows(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for event in events:
        name = str(event.get('event') or '')
        for row in event.get('unresolved_conditions') or []:
            if isinstance(row, dict):
                out.append({
                    'event': name,
                    'condition': str(row.get('cond') or ''),
                    'yes_shares': row.get('yes'),
                    'no_shares': row.get('no'),
                    'spent': row.get('spent'),
                    'max_payout': row.get('max_payout'),
                })
    return sorted(out, key=lambda row: (row['event'], row['condition']))


def build_refresh_result(
    *,
    source_result: dict[str, Any],
    source_result_sha256: str,
    source_signals_sha256: str,
    signals: list[dict[str, Any]],
    outcomes: dict[str, bool],
    settled_path: str | Path,
    settled_sha256: str,
    generated_utc: str | None = None,
) -> dict[str, Any]:
    if not signals:
        raise ValueError('source selected_signals is empty')
    protocol = source_result.get('protocol') or {}
    fees = _fees(source_result)
    summaries: dict[str, Any] = {}
    primary_events: list[dict[str, Any]] = []
    for fee in fees:
        summary, events = _evaluate(
            signals, outcomes=outcomes, fee=fee, protocol=protocol)
        summary['scenario'] = 'fresh_cheap_0.30'
        summaries[f'{fee:.4f}'] = summary
        if abs(fee) <= 1e-12:
            primary_events = events
    primary_summary = summaries.get('0.0000') or summaries[f'{fees[0]:.4f}']
    date_summaries, halves = _date_and_half_summaries(
        signals, outcomes=outcomes, protocol=protocol)
    generated_utc = generated_utc or dt.datetime.now(dt.timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')

    result = copy.deepcopy(source_result)
    result['kind'] = KIND
    result['status'] = STATUS
    result['production'] = 'NO-GO'
    result['generated_utc'] = generated_utc
    result['source_result_sha256'] = source_result_sha256
    sample = dict(result.get('sample') or {})
    sample['settled_path'] = str(settled_path)
    sample['settled_sha256'] = str(settled_sha256)
    sample['selected_signals_sha256'] = str(source_signals_sha256)
    result['sample'] = sample
    primary = dict(result.get('primary') or {})
    primary['summary_by_fee'] = summaries
    primary['summary'] = primary_summary
    primary['events'] = _compact_events(primary_events)
    primary['date_summaries'] = date_summaries
    primary['temporal_halves'] = halves
    result['primary'] = primary

    # These were not recomputed from the frozen primary subset and must not be
    # presented as refreshed evidence.
    if 'controls' in result:
        result['controls_historical'] = result.pop('controls')
        result['controls_historical_note'] = (
            'Not settlement-refreshed; original control populations were not '
            'part of the frozen selected-signals artifact.')
    if 'threshold_sensitivity' in result:
        result['threshold_sensitivity_historical'] = result.pop('threshold_sensitivity')
        result['threshold_sensitivity_historical_note'] = (
            'Not settlement-refreshed; only the frozen primary subset is stored '
            'in selected_signals.jsonl.')

    unresolved = _unresolved_rows(primary_events)
    traded = _traded_conditions(primary_events)
    effective_outcomes = audit.effective_outcomes(outcomes, primary_events)
    effective_outcomes_sha256 = audit.effective_outcomes_sha256(
        outcomes, primary_events)
    result['sample']['effective_outcomes_sha256'] = effective_outcomes_sha256
    result['settlement_refresh'] = {
        'generated_utc': generated_utc,
        'source_result_sha256': source_result_sha256,
        'source_signals_sha256': source_signals_sha256,
        'settled_path': str(settled_path),
        'settled_sha256': str(settled_sha256),
        'outcome_provenance': 'verified_only',
        'signal_filtering': 'none',
        'strategy_parameters_changed': False,
        'coverage': primary_summary.get('coverage'),
        'resolved_conditions': sum(
            int(event.get('resolved_conditions') or 0) for event in primary_events),
        'traded_conditions': len(traded),
        'traded_condition_list': traded,
        'effective_outcomes': effective_outcomes,
        'effective_outcomes_sha256': effective_outcomes_sha256,
        'unresolved_condition_count': len(unresolved),
        'unresolved_conditions': unresolved,
        'fees': fees,
    }
    limitations = list(result.get('limitations') or [])
    limitations.extend([
        'Settlement refresh reuses the frozen selected_signals.jsonl byte-for-byte.',
        'Only provenance-verified CLOB outcomes are used; legacy winner-only rows are excluded.',
        'Controls and threshold-sensitivity tables are historical, not refreshed.',
    ])
    result['limitations'] = limitations
    return result


def _write_readme(path: Path, result: dict[str, Any]) -> None:
    summary = result['primary']['summary_by_fee'].get('0.0000', {})
    refresh = result['settlement_refresh']
    lines = [
        '# Stage-T Forward Settlement Refresh',
        '',
        f"- generated: {result.get('generated_utc')}",
        f"- status: **{result.get('status')}**",
        f"- production: **{result.get('production')}**",
        f"- source signals SHA-256: `{refresh['source_signals_sha256']}`",
        f"- settlement cache SHA-256: `{refresh['settled_sha256']}`",
        f"- settlement coverage: **{float(refresh.get('coverage') or 0):.2%}** "
        f"({refresh['resolved_conditions']}/{refresh['traded_conditions']})",
        f"- requests / fills: **{summary.get('requests', 0)} / {summary.get('fills', 0)}**",
        f"- net worst / best: **{float(summary.get('net_worst') or 0):+.4f} / "
        f"{float(summary.get('net_best') or 0):+.4f}**",
        f"- unit edge: **{float(summary.get('unit_edge') or 0) * 100:+.4f}c/share**",
        f"- verdict: **{summary.get('verdict')}**",
        '',
        'This refresh copies the frozen `selected_signals.jsonl` byte-for-byte and',
        're-evaluates only the settlement map. It does not add signal filters or',
        'change strategy parameters. Controls and threshold tables in the source',
        'result remain historical and are not refreshed.',
    ]
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def run_refresh(
    *,
    source_dir: str | Path,
    settled_path: str | Path,
    output_dir: str | Path,
    generated_utc: str | None = None,
) -> dict[str, Any]:
    source_dir = Path(source_dir)
    settled_path = Path(settled_path)
    output_dir = Path(output_dir)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f'output directory is not empty: {output_dir}')
    source_result_path = source_dir / 'result.json'
    source_signals_path = source_dir / 'selected_signals.jsonl'
    source_result = json.loads(source_result_path.read_text(encoding='utf-8'))
    signals = _load_jsonl(source_signals_path)
    outcomes = load_verified_outcomes(settled_path)
    result = build_refresh_result(
        source_result=source_result,
        source_result_sha256=_sha256(source_result_path),
        source_signals_sha256=_sha256(source_signals_path),
        signals=signals,
        outcomes=outcomes,
        settled_path=settled_path,
        settled_sha256=_sha256(settled_path),
        generated_utc=generated_utc,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / 'result.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    (output_dir / 'selected_signals.jsonl').write_bytes(
        source_signals_path.read_bytes())
    (output_dir / 'SETTLEMENT_REFRESH.json').write_text(
        json.dumps(result['settlement_refresh'], indent=2, sort_keys=True) + '\n',
        encoding='utf-8')
    verified_rows = {
        cond: {'yes': bool(outcomes[cond]), 'no': not bool(outcomes[cond])}
        for cond in result['settlement_refresh']['traded_condition_list']
        if cond in outcomes
    }
    (output_dir / 'VERIFIED_OUTCOMES.json').write_text(
        json.dumps(verified_rows, indent=2, sort_keys=True) + '\n',
        encoding='utf-8')
    _write_readme(output_dir / 'README.md', result)
    for name in PRESERVE_FILES:
        source = source_dir / name
        if source.is_file():
            (output_dir / name).write_bytes(source.read_bytes())
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', required=True)
    parser.add_argument('--settled', required=True)
    parser.add_argument('--output-dir', required=True)
    args = parser.parse_args()
    result = run_refresh(
        source_dir=args.source_dir,
        settled_path=args.settled,
        output_dir=args.output_dir,
    )
    print(json.dumps({
        'output_dir': args.output_dir,
        'status': result['status'],
        'coverage': result['settlement_refresh']['coverage'],
        'resolved_conditions': result['settlement_refresh']['resolved_conditions'],
        'traded_conditions': result['settlement_refresh']['traded_conditions'],
        'summary': {
            key: result['primary']['summary_by_fee']['0.0000'].get(key)
            for key in ('requests', 'fills', 'net_worst', 'unit_edge', 'verdict')
        },
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
