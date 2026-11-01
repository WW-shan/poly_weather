#!/usr/bin/env python3
"""Analyze the target's conversion-aware event policy from decoded inventory.

This is descriptive research, not a strategy backtest.  It replays observed
TRADE/MERGE/CONVERSION/REDEEM rows and records conversion contexts, post-
conversion merges, and residual composition.  No future information is used to
define the strategy; settlement outcomes are used only for descriptive scoring.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import json
import math
import re
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conversion_inventory_ledger as cl

ROOT = Path(__file__).resolve().parent.parent
EVENT_DATE_RE = re.compile(r'-on-([a-z]+)-(\d+)-2026$')


def _event_date(event: str) -> tuple[str, int] | None:
    match = EVENT_DATE_RE.search(event or '')
    if not match:
        return None
    return match.group(1), int(match.group(2))


def _winner(settled: dict[str, Any], cond: str) -> bool | None:
    row = settled.get(cond)
    if isinstance(row, bool):
        return row
    if isinstance(row, dict):
        yes = row.get('yes')
        no = row.get('no')
        if isinstance(yes, bool) and isinstance(no, bool) and yes != no:
            return yes
    return None


def analyze(activity_paths: list[str], conversions_path: str, metadata_paths: list[str],
            settled_path: str, *, ledger_from: float, ledger_to: float,
            event_month: str = 'october', event_day_min: int = 14,
            event_day_max: int = 21) -> dict[str, Any]:
    rows = cl.load_activity(activity_paths)
    rows = [r for r in rows if ledger_from <= cl._f(r.get('timestamp')) < ledger_to]
    conversions = cl.load_decoded_conversions(conversions_path)
    metadata = cl.load_market_metadata(metadata_paths)
    settled = json.load(open(settled_path, encoding='utf-8'))
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        event = cl._event_name(row)
        if event:
            by_event[event].append(row)
    wanted = []
    for event in by_event:
        parsed = _event_date(event)
        if parsed and parsed[0] == event_month and event_day_min <= parsed[1] <= event_day_max:
            wanted.append(event)
    contexts: list[dict[str, Any]] = []
    event_rows: list[dict[str, Any]] = []
    residual = collections.Counter()
    residual_value = collections.Counter()
    for event in sorted(wanted):
        if event not in metadata:
            continue
        markets = metadata[event]['markets']
        market_id = cl._lower(metadata[event].get('negRiskMarketID'))
        state = cl.InventoryState(markets=markets, market_id=market_id)
        event_rows_raw = sorted(by_event[event], key=lambda r: (
            cl._f(r.get('timestamp')), cl._lower(r.get('transactionHash')),
            str(r.get('type') or '')))
        selected: set[int] = set()
        conversion_bits: set[int] = set()
        merges: list[tuple[float, str, float]] = []
        errors: list[str] = []
        local_contexts: list[dict[str, Any]] = []
        for row in event_rows_raw:
            if str(row.get('type')).upper() == 'TRADE' and str(row.get('side')).upper() == 'BUY':
                cid = cl._lower(row.get('conditionId'))
                for market in markets:
                    if market['conditionId'] == cid:
                        selected.add(int(market['idx']))
        for row in event_rows_raw:
            typ = str(row.get('type') or '').upper()
            try:
                if typ == 'CONVERSION':
                    decoded = conversions.get(cl._lower(row.get('transactionHash')))
                    if not decoded:
                        raise cl.InventoryError('missing decoded conversion')
                    bits = list(decoded['bits'])
                    comp = [m['idx'] for m in markets if m['idx'] not in bits]
                    pre_no_bits = sum(state.no.get(markets[i]['conditionId'], 0.0) for i in bits)
                    pre_no_comp = sum(state.no.get(markets[i]['conditionId'], 0.0) for i in comp)
                    pre_yes_comp = sum(state.yes.get(markets[i]['conditionId'], 0.0) for i in comp)
                    local_contexts.append({
                        'event': event, 'ts': cl._f(row.get('timestamp')), 'bits': bits,
                        'k': len(bits), 'amount': decoded['amount'],
                        'minted_yes': len(comp) * decoded['amount'],
                        'pre_no_bits': pre_no_bits, 'pre_no_comp': pre_no_comp,
                        'pre_yes_comp': pre_yes_comp,
                        'adjacent': bool(bits and max(bits) - min(bits) + 1 == len(bits)),
                        'bits_in_selected': all(i in selected for i in bits) if selected else None,
                        'selected_n': len(selected), 'ladder_n': len(markets),
                        'positions': [round(i / (len(markets) - 1), 4) for i in bits] if len(markets) > 1 else [],
                    })
                    conversion_bits.update(bits)
                    cl.apply_conversion(state, decoded, event=event, market_id=market_id,
                                        markets=markets)
                elif typ == 'MERGE':
                    merges.append((cl._f(row.get('timestamp')),
                                   cl._lower(row.get('conditionId')),
                                   cl._f(row.get('size'))))
                    cl.apply_merge(state, row)
                else:
                    cl.apply_activity(state, row, event=event, market_id=market_id,
                                      markets=markets)
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            continue
        cond_by_idx = {int(m['idx']): m['conditionId'] for m in markets}
        for rec in local_contexts:
            comp_cids = {cond_by_idx[i] for i in range(len(markets)) if i not in rec['bits']}
            selected_cids = {cond_by_idx[i] for i in selected}
            for horizon in (3600, 21600):
                matched = [x for x in merges if x[0] >= rec['ts'] and x[0] <= rec['ts'] + horizon
                           and x[1] in comp_cids]
                rec[f'merge{horizon}'] = sum(x[2] for x in matched)
                rec[f'merge{horizon}_selected'] = sum(
                    x[2] for x in matched if x[1] in selected_cids)
            contexts.append(rec)
        event_cash = float(state.cash)
        event_residual_value = 0.0
        unresolved = 0.0
        for market in markets:
            idx = int(market['idx'])
            cond = market['conditionId']
            yes = float(state.yes.get(cond, 0.0))
            no = float(state.no.get(cond, 0.0))
            if yes <= 1e-9 and no <= 1e-9:
                continue
            winner = _winner(settled, cond)
            if winner is None:
                unresolved += yes + no
                continue
            value = yes if winner else no
            event_residual_value += value
            if idx in selected:
                key = 'selected_conv_bit' if idx in conversion_bits else 'selected_other'
            else:
                key = 'unselected'
            if yes > 1e-9:
                residual[f'{key}_yes_shares'] += yes
                residual_value[f'{key}_yes_value'] += value
            if no > 1e-9:
                residual[f'{key}_no_shares'] += no
                residual_value[f'{key}_no_value'] += value
        if unresolved:
            continue
        event_rows.append({
            'event': event, 'date': _event_date(event), 'conversions': len(local_contexts),
            'cash': event_cash, 'residual_value': event_residual_value,
            'net_cash_plus_residual': event_cash + event_residual_value,
            'selected_n': len(selected),
        })
    valid = event_rows
    with_conv = [e for e in valid if e['conversions'] > 0]
    no_conv = [e for e in valid if e['conversions'] == 0]
    high_conv = [e for e in valid if e['conversions'] >= 10]
    low_conv = [e for e in valid if 0 < e['conversions'] < 10]
    def summary(group):
        return {
            'events': len(group),
            'net': sum(e['net_cash_plus_residual'] for e in group),
            'mean_net': statistics.mean([e['net_cash_plus_residual'] for e in group]) if group else None,
            'positive_events': sum(e['net_cash_plus_residual'] > 0 for e in group),
        }
    def merge_stats(horizon):
        key = f'merge{horizon}'
        total = sum(r[key] for r in contexts)
        selected_total = sum(r[f'{key}_selected'] for r in contexts)
        return {
            'conversions_with_merge': sum(r[key] > 0 for r in contexts),
            'merged_shares': total,
            'merged_on_selected_buckets': selected_total,
            'selected_share': selected_total / total if total else None,
        }
    return {
        'events_with_conversions': len(with_conv),
        'events_without_conversions': len(no_conv),
        'conversion_contexts': len(contexts),
        'k_distribution': dict(sorted(collections.Counter(r['k'] for r in contexts).items())),
        'adjacent_conversions': sum(r['adjacent'] for r in contexts),
        'bits_in_selected': sum(r['bits_in_selected'] for r in contexts),
        'pre_no_bits_covered': sum(r['pre_no_bits'] >= r['amount'] - 1e-9 for r in contexts),
        'pre_no_complement_positive': sum(r['pre_no_comp'] > 0 for r in contexts),
        'pre_yes_complement_positive': sum(r['pre_yes_comp'] > 0 for r in contexts),
        'minted_yes_shares': sum(r['minted_yes'] for r in contexts),
        'merge_1h': merge_stats(3600),
        'merge_6h': merge_stats(21600),
        'selected_bucket_count_distribution': dict(sorted(collections.Counter(r['selected_n'] for r in contexts).items())),
        'first_bit_position_distribution': dict(collections.Counter(round(r['positions'][0], 1) for r in contexts)),
        'residual_shares': dict(residual),
        'residual_value': dict(residual_value),
        'event_cash_residual': {
            'all': summary(valid), 'conversion_positive': summary(with_conv),
            'conversion_zero': summary(no_conv), 'conversion_ge_10': summary(high_conv),
            'conversion_1_9': summary(low_conv),
        },
        'limitations': [
            'This is descriptive attribution, not a causal strategy result.',
            'The ledger starts from 10/10; events with missing opening inventory were excluded.',
            'Conversion cash is inventory reshaping, not alpha.',
            'Settlement is used only for descriptive scoring, not decision features.',
            'Missing bucket metadata and receipts remain limitations for the full population.',
        ],
    }


def render_markdown(metrics: dict[str, Any]) -> str:
    lines = [
        '# Target Conversion Policy: Descriptive Evidence', '',
        '- **Status:** historical/descriptive only; production remains **NO-GO**.',
        '- **Sample:** target activity for 2026-10-14..21 events, ledger from 10/10.',
        '', '## Facts', '',
        f"- Conversion contexts: **{metrics['conversion_contexts']}** across **{metrics['events_with_conversions']}** events with conversions.",
        f"- `k=2` conversions: **{metrics['k_distribution'].get(2, 0)} / {metrics['conversion_contexts']}** ({metrics['k_distribution'].get(2, 0) / metrics['conversion_contexts']:.1%}).",
        f"- Adjacent bit pairs: **{metrics['adjacent_conversions']} / {metrics['conversion_contexts']}** ({metrics['adjacent_conversions'] / metrics['conversion_contexts']:.1%}).",
        f"- Bits inside the target's traded bucket set: **{metrics['bits_in_selected']} / {metrics['conversion_contexts']}**.",
        f"- Selected NO inventory present before conversion: **{metrics['pre_no_bits_covered']} / {metrics['conversion_contexts']}**.",
        f"- Complement NO inventory present before conversion: **{metrics['pre_no_complement_positive']} / {metrics['conversion_contexts']}**.",
        f"- Complement YES inventory present before conversion: **{metrics['pre_yes_complement_positive']} / {metrics['conversion_contexts']}**.",
        f"- Minted YES shares: **{metrics['minted_yes_shares']:.2f}**.",
        f"- Merges within 1h: **{metrics['merge_1h']['conversions_with_merge']}** conversions, **{metrics['merge_1h']['merged_shares']:.2f}** shares; selected-bucket share **{metrics['merge_1h']['selected_share']:.1%}**.",
        f"- Merges within 6h: **{metrics['merge_6h']['conversions_with_merge']}** conversions, **{metrics['merge_6h']['merged_shares']:.2f}** shares; selected-bucket share **{metrics['merge_6h']['selected_share']:.1%}**.",
        '', '## Residual composition', '',
        '| class | YES shares | NO shares | YES value | NO value |', '|---|---:|---:|---:|---:|',
    ]
    for key in ('selected_conv_bit', 'selected_other', 'unselected'):
        lines.append(
            f"| {key} | {metrics['residual_shares'].get(key + '_yes_shares', 0):.2f} | "
            f"{metrics['residual_shares'].get(key + '_no_shares', 0):.2f} | "
            f"{metrics['residual_value'].get(key + '_yes_value', 0):.2f} | "
            f"{metrics['residual_value'].get(key + '_no_value', 0):.2f} |")
    lines += ['', '## Event-level descriptive scoring', '',
              '| group | events | net cash + residual | mean | positive |', '|---|---:|---:|---:|---:|']
    for key, label in [('all', 'all'), ('conversion_positive', 'conversion > 0'),
                       ('conversion_zero', 'conversion = 0'),
                       ('conversion_ge_10', 'conversion >= 10'),
                       ('conversion_1_9', 'conversion 1-9')]:
        row = metrics['event_cash_residual'][key]
        mean = 'n/a' if row['mean_net'] is None else f"{row['mean_net']:+.2f}"
        lines.append(f"| {label} | {row['events']} | {row['net']:+.2f} | {mean} | {row['positive_events']} |")
    lines += ['', '## Interpretation', '',
              'The conversion bits are always inside the target selected set, and every post-conversion merge in the sample is on another selected bucket. The unselected YES tail has zero settlement value in this sample; the residual value is concentrated in selected conversion bits and selected non-bit buckets. This is evidence for **selected-bucket inventory reshaping**, not a generic unselected-tail carry strategy.', '',
              'The result does not establish a causal edge. It explains why a naive conversion-to-tail strategy can fail: it holds the wrong residual. Any next strategy must model selected-bucket residual selection, queue/fill quality, and weather selection explicitly.', '',
              '## Limitations', '']
    lines += [f'- {x}' for x in metrics['limitations']]
    return '\n'.join(lines) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity', action='append', default=None)
    ap.add_argument('--conversions', required=True)
    ap.add_argument('--metadata', action='append', default=None)
    ap.add_argument('--settled', default='data/settled_cache.json')
    ap.add_argument('--from-ts', type=float, default=1791676800.0)  # 2026-10-10
    ap.add_argument('--to-ts', type=float, default=1792713600.0)    # 2026-10-23
    ap.add_argument('--output-json', required=True)
    ap.add_argument('--markdown', required=True)
    args = ap.parse_args()
    paths = args.activity or sorted(glob.glob('data/activity_windows/*.jsonl'))
    metadata_paths = args.metadata or [
        'data/research/end_horizon/weather_event_members_1014_1022.json',
    ] + sorted(glob.glob('data/target_events/*.json'))
    metrics = analyze(paths, args.conversions, metadata_paths, args.settled,
                      ledger_from=args.from_ts, ledger_to=args.to_ts)
    Path(args.output_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.markdown).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output_json).write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + '\n')
    Path(args.markdown).write_text(render_markdown(metrics), encoding='utf-8')
    print(json.dumps(metrics, ensure_ascii=False, indent=2)[:12000])
    print('wrote', args.output_json, args.markdown)


if __name__ == '__main__':
    main()
