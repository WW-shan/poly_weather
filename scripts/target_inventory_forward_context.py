#!/usr/bin/env python3
"""Forward-only inventory context for the frozen 2026-11-04 Stage-T signals.

This reuses the tested Stage-U inventory/attribution machinery.  It does not
change the frozen Stage-T signals, fills, outcomes, or gates.  The forward
settlement map is the verified-only refresh, so the result remains DATA_BLOCKED
until the existing coverage/fill gates are met.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_inventory_context as tic
import target_conversions as tc
import target_fill_copy_backtest as tfc

ROOT = Path('/Users/ww/Project/poly_weather')
FORWARD = ROOT / 'data/research/target_behavior_replication_2026-11-04/stage_t_forward_2026-11-04'
REFRESH = ROOT / 'data/research/target_behavior_replication_2026-11-04/stage_t_forward_settlement_refresh_frozen_signals_2026-11-05T2143Z'
OUT = ROOT / 'data/research/target_behavior_replication_2026-11-04/stage_u_forward_inventory_context_2026-11-04'
ACTIVITY_1104 = FORWARD / 'activity_2026-11-04.jsonl'
ACTIVITY_1104_RECEIPT = FORWARD / 'activity_2026-11-04.receipt.json'
TARGET = tic.TARGET


def _sha(path: str | Path) -> str:
    return tic._sha256(path)


def _activity_paths() -> list[Path]:
    return [*tic.activity_paths(), ACTIVITY_1104]


def _load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _forward_end_ts() -> int:
    receipt = _load_json(ACTIVITY_1104_RECEIPT)
    return int(receipt['end'])


def _write_source_audit(out: Path, paths: list[Path], signals: Path) -> dict[str, Any]:
    audit = {
        'forward_signals': str(signals),
        'forward_signals_sha256': _sha(signals),
        'verified_outcomes': str(REFRESH / 'VERIFIED_OUTCOMES.json'),
        'verified_outcomes_sha256': _sha(REFRESH / 'VERIFIED_OUTCOMES.json'),
        'target_open': str(tic.TARGET_OPEN),
        'target_open_sha256': _sha(tic.TARGET_OPEN),
        'activity_paths': [
            {'path': str(path), 'sha256': _sha(path),
             'rows': sum(1 for _ in path.open(encoding='utf-8'))}
            for path in paths
        ],
    }
    tic._write_json(out / 'SOURCE_AUDIT.json', audit)
    return audit


def prepare(*, workers: int = 8, retries: int = 3) -> dict[str, Any]:
    OUT.mkdir(parents=True, exist_ok=True)
    signals = tic.load_signals(FORWARD / 'selected_signals.jsonl')
    stage_meta = tic.metadata_from_signals(signals)
    events = set(stage_meta)
    print(f'forward events: {len(events)}; signals: {len(signals)}', flush=True)
    gamma, errors = tic.fetch_event_metadata(
        events, OUT / 'metadata_cache', workers=workers, retries=retries)
    if errors:
        retry_events = [row['event'] for row in errors]
        more, errors = tic.fetch_event_metadata(
            retry_events, OUT / 'metadata_cache', workers=min(4, workers),
            retries=max(2, retries))
        gamma.update(more)
    if errors:
        tic._write_json(OUT / 'METADATA_ERRORS.json', errors)
        raise RuntimeError(f'forward metadata incomplete: {len(errors)}')
    tic._write_json(OUT / 'EVENT_METADATA.json', gamma)

    opening_audit = tic.build_opening_audit(
        tic.TARGET_OPEN, gamma, [])
    start_ts = int(opening_audit['mtime_epoch'])
    end_ts = _forward_end_ts()
    paths = _activity_paths()
    activity = tic.load_activity_for_events(
        paths, events, start_ts=start_ts, end_ts=end_ts)
    opening, opening_rows = tic.load_opening_positions(
        tic.TARGET_OPEN,
        {tic._lower(m['conditionId']) for meta in gamma.values() for m in meta['markets']})
    opening_audit = tic.build_opening_audit(tic.TARGET_OPEN, gamma, opening_rows)
    metadata_audit = tic.build_metadata_audit(stage_meta, gamma, activity)
    conversion_rows = tic.load_conversion_rows_for_events(
        paths, events, start_ts=start_ts, end_ts=end_ts)
    conversion_hashes = sorted({tic._lower(row.get('transactionHash'))
                                for row in conversion_rows})
    print(f'activity rows: {len(activity)}; conversions: {len(conversion_rows)}', flush=True)
    tic._write_json(OUT / 'METADATA_AUDIT.json', metadata_audit)
    tic._write_json(OUT / 'ACTIVITY_AUDIT.json', {
        **metadata_audit,
        'activity_paths': [str(path) for path in paths],
        'opening_snapshot_epoch': start_ts,
        'opening_snapshot_utc': opening_audit['mtime_utc'],
        'forward_end_epoch': end_ts,
    })
    tic._write_json(OUT / 'OPENING_INVENTORY_AUDIT.json', opening_audit)

    txs: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for attempt in range(3):
        txs, missing = tc.capture_tx_inputs(
            conversion_hashes, raw_output=str(OUT / 'TX_INPUTS.jsonl'),
            chunk=40, retries=max(2, retries))
        print(f'tx attempt {attempt + 1}: {len(txs)}/{len(conversion_hashes)}; '
              f'missing={len(missing)}', flush=True)
        if not missing:
            break
        time.sleep(min(10, 2 ** attempt))
    decoded = tc.decode_conversion_rows(conversion_rows, txs, gamma)
    conversion_audit = tic.build_conversion_audit(
        conversion_rows, decoded, gamma, missing)
    tic._write_json(OUT / 'TX_CAPTURE.json', {
        'requested': len(conversion_hashes), 'available': len(txs),
        'missing': missing, 'raw_output': str(OUT / 'TX_INPUTS.jsonl')})
    tic._write_json(OUT / 'CONVERSION_AUDIT.json', conversion_audit)
    tic._write_jsonl(OUT / 'CONVERSIONS.jsonl', decoded)

    required_hashes = tic.required_chain_hashes(activity, signals)
    positions: dict[str, tuple[int, int]] = {}
    missing_positions: list[str] = []
    for attempt in range(3):
        positions, missing_positions = tic.capture_tx_positions(
            required_hashes, raw_output=OUT / 'TX_POSITIONS.jsonl',
            seed_paths=[OUT / 'TX_INPUTS.jsonl'], chunk=40,
            retries=max(2, retries))
        print(f'position attempt {attempt + 1}: {len(positions)}/{len(required_hashes)}; '
              f'missing={len(missing_positions)}', flush=True)
        if not missing_positions:
            break
        time.sleep(min(10, 2 ** attempt))
    tic._write_jsonl(OUT / 'TX_POSITIONS.jsonl', [
        {'hash': tx, 'blockNumber': block, 'transactionIndex': index}
        for tx, (block, index) in sorted(positions.items())
    ])
    tic._write_json(OUT / 'TX_POSITION_AUDIT.json', {
        'required_hashes': len(required_hashes),
        'available_positions': len(positions),
        'missing_count': len(missing_positions),
        'missing_sample': missing_positions[:20],
        'all_checks_pass': not missing_positions,
    })
    _write_source_audit(OUT, paths, FORWARD / 'selected_signals.jsonl')
    summary = {
        'kind': 'target_stage_u_forward_inventory_prepare',
        'status': 'DATA_BLOCKED',
        'production': 'NO-GO',
        'signals': len(signals),
        'events': len(events),
        'activity_rows': len(activity),
        'conversion_rows': len(conversion_rows),
        'decoded_rows': len(decoded),
        'missing_tx': len(missing),
        'required_chain_hashes': len(required_hashes),
        'missing_chain_positions': len(missing_positions),
        'metadata_all_checks_pass': metadata_audit['all_checks_pass'],
        'conversion_all_checks_pass': conversion_audit['all_checks_pass'],
        'opening_all_checks_pass': opening_audit['all_checks_pass'],
        'opening_snapshot_utc': opening_audit['mtime_utc'],
    }
    tic._write_json(OUT / 'PREPARE_SUMMARY.json', summary)
    if not (metadata_audit['all_checks_pass'] and conversion_audit['all_checks_pass']
            and opening_audit['all_checks_pass'] and not missing_positions):
        raise RuntimeError('forward inventory prepare audit failed')
    print(json.dumps(summary, indent=2, sort_keys=True))
    return summary


def analyze(out: Path = OUT) -> dict[str, Any]:
    signals = tic.load_signals(FORWARD / 'selected_signals.jsonl')
    metadata = _load_json(out / 'EVENT_METADATA.json')
    conversions = {tic._lower(row.get('tx')): row
                   for row in tic._load_jsonl(out / 'CONVERSIONS.jsonl')}
    opening_audit = _load_json(out / 'OPENING_INVENTORY_AUDIT.json')
    opening, _ = tic.load_opening_positions(
        tic.TARGET_OPEN,
        {tic._lower(m['conditionId']) for meta in metadata.values() for m in meta['markets']})
    activity = tic.load_activity_for_events(
        _activity_paths(), set(metadata),
        start_ts=int(opening_audit['mtime_epoch']),
        end_ts=_forward_end_ts())
    positions = {
        tic._lower(row.get('hash')): (int(row['blockNumber']), int(row['transactionIndex']))
        for row in tic._load_jsonl(out / 'TX_POSITIONS.jsonl')
    }
    required_hashes = {
        tic._lower(tx) for tx in tic.required_chain_hashes(activity, signals)
    }
    missing_positions = sorted(required_hashes - set(positions))
    if missing_positions:
        tic._write_json(out / 'AUDIT.json', {
            'all_checks_pass': False,
            'required_chain_hashes': len(required_hashes),
            'available_positions': len(positions),
            'missing_chain_positions': len(missing_positions),
            'missing_sample': missing_positions[:20],
            'production': 'NO-GO',
        })
        raise RuntimeError(
            f'forward inventory analysis missing {len(missing_positions)} '
            'required chain positions')
    annotated, ledger_events, ledger_errors = tic.build_context_signals(
        signals, activity, conversions, metadata, opening,
        opening_complete=bool(opening_audit.get('all_checks_pass')),
        tx_positions=positions,
    )
    tic._write_jsonl(out / 'SIGNALS_WITH_INVENTORY.jsonl', annotated)
    tic._write_jsonl(out / 'LEDGER_EVENTS.jsonl', ledger_events)
    tic._write_json(out / 'LEDGER_ERRORS.json', ledger_errors)

    outcomes = tfc.load_outcomes(REFRESH / 'VERIFIED_OUTCOMES.json')
    stored = _load_json(REFRESH / 'result.json')['primary']['summary']
    fee_results: dict[str, Any] = {}
    detailed_context = None
    detailed_prior = None
    full_reproduction = None
    for fee in (0.0, 0.005, 0.01):
        full, event_results, _ = tic.simulate_full_requests(
            annotated, outcomes, fee_per_share=fee)
        context_stats = tic.attribute_by_label(
            annotated, event_results, label_key='inventory_context',
            fee_per_share=fee)
        prior_stats = tic.attribute_by_label(
            annotated, event_results, label_key='prior_buy_context',
            fee_per_share=fee)
        key = f'{fee:.4f}'
        fee_results[key] = {
            'full': full,
            'inventory_context': tic._compact_stats(context_stats),
            'prior_buy_context': tic._compact_stats(prior_stats),
        }
        if fee == 0.0:
            detailed_context = context_stats
            detailed_prior = prior_stats
            full_reproduction = tic._compare_summary(full, stored)
    assert detailed_context is not None and detailed_prior is not None
    assert full_reproduction is not None

    ledger_summary = {
        'events': len(ledger_events),
        'inventoryCompleteEvents': sum(bool(row.get('inventoryComplete')) for row in ledger_events),
        'historyOrderAmbiguousEvents': sum(bool(row.get('historyOrderAmbiguous')) for row in ledger_events),
        'errors': len(ledger_errors),
        'rows': sum(int(row.get('rows') or 0) for row in ledger_events),
        'appliedRows': sum(int(row.get('appliedRows') or 0) for row in ledger_events),
        'unappliedRows': sum(int(row.get('unappliedRows') or 0) for row in ledger_events),
    }
    signal_audit = {
        'signals': len(signals),
        'annotated': len(annotated),
        'unique_keys': len({(row['event'], tic._lower(row.get('tx')), tic._lower(row['cond']))
                            for row in annotated}),
        'ledgerIncompleteSignals': sum(not bool(row.get('ledger_complete_at_signal'))
                                       for row in annotated),
        'historyAmbiguousSignals': sum(bool(row.get('history_order_ambiguous'))
                                       for row in annotated),
        'errorBeforeSignal': sum(bool(row.get('ledger_error_before_signal'))
                                 for row in annotated),
        'sameTsUnknownSignals': sum(int(row.get('same_ts_unknown_count') or 0) > 0
                                    for row in annotated),
        'contexts': dict(collections.Counter(row['inventory_context'] for row in annotated)),
        'priorBuyContexts': dict(collections.Counter(row['prior_buy_context'] for row in annotated)),
    }
    fee_checks = {}
    for fee, result in fee_results.items():
        stats = result['inventory_context']
        full = result['full']
        fee_checks[fee] = {
            'net_matches': abs(sum(float(row.get('net_worst') or 0.0)
                                   for row in stats.values())
                               - float(full.get('net_worst') or 0.0)) <= 1e-8,
            'fills_match': sum(int(row.get('fills') or 0) for row in stats.values()) == int(full.get('fills') or 0),
            'shares_match': abs(sum(float(row.get('buy_shares') or 0.0)
                                    for row in stats.values())
                                - float(full.get('buy_shares') or 0.0)) <= 1e-8,
        }
    checks = {
        'full_reproduction': full_reproduction,
        'fee_checks': fee_checks,
        'all_fee_checks_pass': all(all(value for key, value in row.items() if key.endswith('_match'))
                                   for row in fee_checks.values()),
        'ledger_complete': (
            ledger_summary['inventoryCompleteEvents'] == len(ledger_events)
            and ledger_summary['historyOrderAmbiguousEvents'] == 0
            and ledger_summary['errors'] == 0
            and ledger_summary['unappliedRows'] == 0),
        'all_signals_classified': (
            signal_audit['annotated'] == len(signals)
            and signal_audit['unique_keys'] == len(signals)
            and signal_audit['ledgerIncompleteSignals'] == 0
            and signal_audit['historyAmbiguousSignals'] == 0
            and signal_audit['errorBeforeSignal'] == 0
            and signal_audit['sameTsUnknownSignals'] == 0),
        'settlement_coverage': fee_results['0.0000']['full'].get('coverage'),
        'settlement_gate': (
            fee_results['0.0000']['full'].get('coverage') is not None
            and fee_results['0.0000']['full']['coverage'] >= 0.95),
        'fill_gate': int(fee_results['0.0000']['full'].get('fills') or 0) >= 100,
        'production': 'NO-GO',
    }
    checks['all_checks_pass'] = bool(
        checks['full_reproduction']['matches'] and checks['all_fee_checks_pass']
        and checks['ledger_complete'] and checks['all_signals_classified'])
    tic._write_json(out / 'AUDIT.json', checks)
    if not checks['all_checks_pass']:
        raise RuntimeError('forward inventory analysis failed closed')
    result = {
        'kind': 'target_stage_u_forward_inventory_context',
        'status': 'DATA_BLOCKED',
        'production': 'NO-GO',
        'sample': {
            'signals': len(signals),
            'events': len(metadata),
            'signal_date': '2026-11-04',
            'opening_snapshot_utc': opening_audit['mtime_utc'],
            'forward_end_epoch': _forward_end_ts(),
            'activity_rows': len(activity),
            'conversion_rows': len(conversions),
            'tx_positions': len(positions),
        },
        'ledger_summary': ledger_summary,
        'signal_audit': signal_audit,
        'full_reproduction': full_reproduction,
        'inventory_context': detailed_context,
        'prior_buy_context': detailed_prior,
        'fee_stress': fee_results,
        'checks': checks,
        'limitations': [
            'This is the frozen forward signal sample; no signal was filtered by outcome availability.',
            'Verified settlement coverage remains below 95%, so net worst is DATA_BLOCKED and unresolved conditions dominate.',
            'No production gate or strategy parameter was changed.',
            'Production remains NO-GO.',
        ],
    }
    tic._write_json(out / 'RESULT.json', result)
    tic._write_json(out / 'INVENTORY_CONTEXT.json', result)
    _write_readme(result, out=out)
    print(json.dumps({
        'signals': len(signals), 'events': len(metadata),
        'contexts': signal_audit['contexts'],
        'full_reproduction': full_reproduction,
        'checks': checks,
    }, indent=2, sort_keys=True))
    return result


def _write_readme(result: dict[str, Any], out: Path = OUT) -> None:
    lines = [
        '# Stage U Forward — 2026-11-04 inventory context',
        '',
        '- **Status:** DATA_BLOCKED; forward settlement coverage is below 95%.',
        '- **Production:** **NO-GO**.',
        '- **Signals:** 244 frozen Stage-T forward signals; **events:** 60.',
        '- **Copy simulation:** frozen forward select-only requests, all 244',
        '  simulated together; context PnL is attributed after fills.',
        '- **Outcomes:** verified-only refresh `VERIFIED_OUTCOMES.json`.',
        '',
        '## Full-sample reproduction',
        '',
        f"- full reproduction matches frozen refresh: **{result['full_reproduction']['matches']}**",
        f"- requests: **{result['fee_stress']['0.0000']['full']['requests']}**",
        f"- fills: **{result['fee_stress']['0.0000']['full']['fills']}**",
        f"- shares: **{result['fee_stress']['0.0000']['full']['buy_shares']:.6f}**",
        f"- net worst: **{tic._fmt_money(result['fee_stress']['0.0000']['full']['net_worst'])}**",
        f"- coverage: **{tic._fmt_pct(result['fee_stress']['0.0000']['full']['coverage'])}**",
        f"- CI95 net: **{tic._fmt_ci(result['fee_stress']['0.0000']['full']['bootstrap_95_net'])}**",
        '',
        '## Inventory context (fee=0)',
        '',
        *tic._context_table(result['inventory_context']),
        '',
        'The forward sample is still DATA_BLOCKED: settlement coverage is only',
        '25.64% and fills are 82. Context counts are informative, but net worst',
        'treats unresolved inventory at zero payout and is not a final loss estimate.',
        '',
        '## Prior observed BUY context',
        '',
        *tic._context_table(result['prior_buy_context']),
        '',
        '## Ledger and audit',
        '',
        f"- complete inventory events: **{result['ledger_summary']['inventoryCompleteEvents']} / {result['ledger_summary']['events']}**",
        f"- ledger errors: **{result['ledger_summary']['errors']}**",
        f"- unapplied rows: **{result['ledger_summary']['unappliedRows']}**",
        f"- signals with incomplete context: **{result['signal_audit']['ledgerIncompleteSignals']}**",
        f"- all checks: **{result['checks']['all_checks_pass']}**",
        '',
        'No gate was added. Production remains **NO-GO**.',
    ]
    (out / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--analyze', action='store_true')
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--retries', type=int, default=3)
    args = parser.parse_args()
    if args.prepare == args.analyze:
        parser.error('choose exactly one of --prepare or --analyze')
    if args.prepare:
        prepare(workers=args.workers, retries=args.retries)
    else:
        analyze()


if __name__ == '__main__':
    main()
