#!/usr/bin/env python3
"""Independent arithmetic/source audit for the H-079 selector artifact."""
from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path('/Users/ww/Project/poly_weather')
SEED = 20261116
N_BOOT = 2000
FEE_RATE = 0.05
FEE_DIGITS = 5


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.open() if line.strip()]


def q(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * fraction
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return ordered[lo]
    return ordered[lo] * (hi - pos) + ordered[hi] * (pos - lo)


def bootstrap(values: Sequence[float]) -> list[float] | None:
    if not values:
        return None
    rng = random.Random(SEED)
    n = len(values)
    totals = []
    for _ in range(N_BOOT):
        totals.append(sum(values[rng.randrange(n)] for _ in range(n)))
    return [q(totals, 0.025), q(totals, 0.975)]


def fee(size: float, price: float) -> float:
    return round(size * FEE_RATE * price * (1.0 - price), FEE_DIGITS)


def summarize(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    ev = {}
    for row in rows:
        ev[row['event']] = ev.get(row['event'], 0.0) + float(row['copy_net_worst'])
    fills = [row for row in rows if row['copy_filled']]
    shares = sum(float(row['copy_shares']) for row in rows)
    net = sum(float(row['copy_net_worst']) for row in rows)
    return {
        'requests': len(rows),
        'fills': len(fills),
        'buy_shares': shares,
        'net_worst': net,
        'fee_total': sum(float(row['copy_fee']) for row in rows),
        'unit_edge': net / shares if shares else None,
        'event_bootstrap': bootstrap(list(ev.values())),
        'events': len(ev),
        'resolved_fills': sum(bool(row['copy_resolved']) for row in fills),
        'fill_resolution_coverage': (
            sum(bool(row['copy_resolved']) for row in fills) / len(fills)
            if fills else None),
    }


def close(a: Any, b: Any, tol: float = 1e-7) -> bool:
    try:
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=tol)
    except (TypeError, ValueError):
        return False


def main() -> None:
    art = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
        'data/research/target_behavior_replication_2026-11-04/continuous/'
        'target_behavior_replication_20261108T1224Z/artifacts/'
        'stage_dp_h079_copyability_selector_attempt3_20261115T210945Z')
    result = json.loads((art / 'RESULT.json').read_text())
    prereg = json.loads((art / 'PREREG.json').read_text())
    requests = load_jsonl(art / 'REQUESTS_WITH_LABELS.jsonl')
    copy_fills = load_jsonl(ROOT / prereg['inputs']['stage_ac_copy_fills']['path'])
    target_signals = load_jsonl(ROOT / prereg['inputs']['stage_ac_target_signals']['path'])
    checks: dict[str, bool] = {}

    for name, item in prereg['inputs'].items():
        checks[f'source_{name}_sha256'] = sha256(ROOT / item['path']) == item['sha256']
    checks['source_implementation_sha256'] = (
        sha256(ROOT / prereg['implementation']['path'])
        == prereg['implementation']['sha256'])
    checks['no_orders'] = (
        result.get('no_orders', {}).get('orders_submitted') == 0
        and result.get('no_orders', {}).get('signatures') == 0)
    checks['request_count_8197'] = len(requests) == 8197
    checks['early_count_4649'] = sum(r['sample'] == 'early' for r in requests) == 4649
    checks['late_count_3548'] = sum(r['sample'] == 'late' for r in requests) == 3548
    checks['fill_count_1502'] = sum(bool(r['copy_filled']) for r in requests) == 1502
    checks['fill_rows_1502'] = len(copy_fills) == 1502
    checks['no_h073_sample'] = all(r['sample'] in {'early', 'late'} for r in requests)
    checks['no_model_outcome_fields'] = not (
        set(prereg['model_features']) & set(prereg['decision_time']['prohibited_model_fields']))

    fill_by_key = {(r['sample'], int(r['signal_index'])): r for r in copy_fills}
    req_by_key = {(r['sample'], int(r['signal_index'])): r for r in requests}
    checks['fill_keys_subset'] = set(fill_by_key) <= set(req_by_key)
    checks['all_fill_fees_formula'] = True
    checks['all_copy_arithmetic'] = True
    checks['all_target_arithmetic'] = True
    for key, fill in fill_by_key.items():
        req = req_by_key[key]
        expected_fee = fee(float(req['copy_shares']), float(req['copy_price']))
        if not close(req['copy_fee'], expected_fee):
            checks['all_fill_fees_formula'] = False
        if not close(
            req['copy_net_worst'],
            float(req['copy_payout_worst']) - float(req['copy_cost']) - float(req['copy_fee']),
        ):
            checks['all_copy_arithmetic'] = False
    for req in requests:
        if not close(
            req['target_net_worst'],
            float(req['target_payout']) - float(req['target_cost']) - float(req['target_fee']),
        ):
            checks['all_target_arithmetic'] = False

    early = [r for r in requests if r['sample'] == 'early']
    late = [r for r in requests if r['sample'] == 'late']
    early_median = sorted(float(r['target_size']) for r in early)[len(early)//2]
    # Match the implementation's statistics.median for an even count.
    if len(early) % 2 == 0:
        early_median = (sorted(float(r['target_size']) for r in early)[len(early)//2 - 1]
                        + sorted(float(r['target_size']) for r in early)[len(early)//2]) / 2.0
    late_copy = summarize(late)
    late_prebook = summarize([r for r in late if r['pre_book_available']])
    late_size = summarize([r for r in late if float(r['target_size']) >= early_median])
    reported_late = result['samples']['late']
    checks['reported_copy_all'] = (
        reported_late['copy_all']['fills'] == late_copy['fills']
        and close(reported_late['copy_all']['net_worst'], late_copy['net_worst'])
        and close(reported_late['copy_all']['buy_shares'], late_copy['buy_shares'])
        and close(reported_late['copy_all']['fee_total'], late_copy['fee_total']))
    checks['reported_prebook'] = (
        reported_late['prebook_available_only']['fills'] == late_prebook['fills']
        and close(reported_late['prebook_available_only']['net_worst'], late_prebook['net_worst']))
    checks['reported_size'] = (
        reported_late['target_size_ge_early_median']['fills'] == late_size['fills']
        and close(reported_late['target_size_ge_early_median']['net_worst'], late_size['net_worst']))
    checks['reported_bootstrap'] = (
        reported_late['target_size_ge_early_median']['bootstrap_95_total_net'] is not None
        and late_size['event_bootstrap'] is not None
        and close(reported_late['target_size_ge_early_median']['bootstrap_95_total_net'][0],
                  late_size['event_bootstrap'][0]))
    checks['early_median_10'] = close(early_median, 10.0)
    checks['baseline_gate_failed'] = result['baseline_gate']['all_checks_pass'] is False
    checks['model_not_run'] = result['model']['status'] == 'NOT_RUN'
    checks['model_selection_absent'] = not (art / 'MODEL_SELECTION.jsonl').exists()
    checks['verdict_rejected'] = result['verdict'] == 'REJECTED_NO_DECISION_TIME_SELECTION_LIFT'
    checks['no_h073_path'] = '20261115T1941Z' not in (art / 'RESULT.json').read_text()

    audit = {
        'schema': 'poly_weather.h079_copyability_selector.audit.v1',
        'ok': all(checks.values()),
        'checks': checks,
        'recomputed': {
            'early_median_target_size': early_median,
            'late_copy_all': late_copy,
            'late_prebook_available_only': late_prebook,
            'late_target_size_ge_early_median': late_size,
            'copy_fill_rows': len(copy_fills),
            'requests': len(requests),
        },
        'boundary': [
            'This independently checks arithmetic, source identities, selection gates, and H-073 exclusion.',
            'It does not independently rerun the Stage AC 5-second fill simulation.',
            'It does not prove live queue position or execution parity.',
        ],
    }
    (art / 'AUDIT.json').write_text(json.dumps(audit, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'ok': audit['ok'], 'checks': checks}, indent=2, sort_keys=True))
    if not audit['ok']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
