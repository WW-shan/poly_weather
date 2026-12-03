#!/usr/bin/env python3
"""Descriptive analysis of the target's conversion index-set choices.

This is not a strategy backtest.  It joins decoded conversion bits to the
target's observed selected conditions and reports which selected buckets were
burned, without using settlement outcomes.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
from pathlib import Path
from typing import Any, Iterable


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def load_ledger_metadata(path: str | Path) -> dict[str, dict[int, dict[str, Any]]]:
    out: dict[str, dict[int, dict[str, Any]]] = {}
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            event = str(row.get('event') or '')
            if not event:
                continue
            markets: dict[int, dict[str, Any]] = {}
            for market in row.get('markets') or []:
                try:
                    idx = int(market.get('idx'))
                except (TypeError, ValueError, OverflowError):
                    continue
                markets[idx] = market
            out[event] = markets
    return out


def load_pair_rows(path: str | Path) -> list[dict[str, Any]]:
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    rows = doc.get('rows') if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        raise ValueError(f'pair rows file has no rows list: {path}')
    return [row for row in rows if isinstance(row, dict)]


def _rank(values: list[tuple[float, str]]) -> dict[str, int]:
    return {cond: i for i, (_value, cond) in enumerate(sorted(values))}


def analyze_bits(conversions: Iterable[dict[str, Any]],
                 metadata: dict[str, dict[int, dict[str, Any]]],
                 pair_rows: Iterable[dict[str, Any]], *,
                 start_ts: float, end_ts: float) -> dict[str, Any]:
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in pair_rows:
        event = str(row.get('event') or '')
        cond = str(row.get('cond') or '').lower()
        if event and cond:
            by_event[event].append(row)

    contexts = 0
    two_bit = 0
    side_composition = collections.Counter()
    position_pairs = collections.Counter()
    selected_position_pairs = collections.Counter()
    match_counts = collections.Counter()
    rank_distributions: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    events = set()
    features = ('first_price', 'yes_avg', 'no_avg', 'pair_cost',
                'first_size', 'delay_h', 'hours_to_end')
    for conversion in conversions:
        if not (conversion.get('labelsComplete') and conversion.get('metadataComplete')):
            continue
        try:
            ts = float(conversion.get('ts'))
        except (TypeError, ValueError, OverflowError):
            continue
        if not (float(start_ts) <= ts < float(end_ts)):
            continue
        event = str(conversion.get('event') or '')
        if event not in metadata or event not in by_event:
            continue
        bits = [int(bit) for bit in (conversion.get('bits') or [])]
        if len(bits) != 2:
            continue
        markets = {}
        for key, market in metadata[event].items():
            try:
                markets[int(key)] = market
            except (TypeError, ValueError, OverflowError):
                continue
        conds = []
        for bit in bits:
            market = markets.get(bit)
            if not market:
                break
            cond = str(market.get('conditionId') or '').lower()
            if not cond:
                break
            conds.append(cond)
        if len(conds) != 2:
            continue
        rows = by_event[event]
        row_by_cond = {str(row.get('cond') or '').lower(): row for row in rows}
        if any(cond not in row_by_cond for cond in conds):
            continue
        contexts += 1
        events.add(event)
        two_bit += 1
        sides = sorted(str(row_by_cond[cond].get('first_side') or '') for cond in conds)
        side_composition['_'.join(sides)] += 1
        positions = sorted(i + 1 for i, bit in enumerate(sorted(markets)) if bit in bits)
        position_pairs[','.join(str(pos) for pos in positions)] += 1
        selected_markets = [
            (idx, market) for idx, market in sorted(markets.items())
            if str(market.get('conditionId') or '').lower() in row_by_cond
        ]
        selected_pos = {
            str(market.get('conditionId') or '').lower(): i + 1
            for i, (_idx, market) in enumerate(selected_markets)
        }
        selected_positions = sorted(selected_pos[cond] for cond in conds)
        selected_position_pairs[','.join(str(pos) for pos in selected_positions)] += 1
        bit_set = set(conds)
        for feature in features:
            values = []
            for cond, row in row_by_cond.items():
                value = _finite(row.get(feature))
                if value is not None:
                    values.append((value, cond))
            if len(values) != len(rows):
                continue
            low = {cond for _value, cond in sorted(values)[:2]}
            high = {cond for _value, cond in sorted(values, reverse=True)[:2]}
            if bit_set == low:
                match_counts[f'{feature}_low'] += 1
            if bit_set == high:
                match_counts[f'{feature}_high'] += 1
            ranks = _rank(values)
            for cond in conds:
                rank_distributions[feature][ranks[cond]] += 1

    return {
        'conversion_contexts': contexts,
        'two_bit_contexts': two_bit,
        'events': len(events),
        'side_composition': dict(side_composition),
        'position_pairs': dict(position_pairs),
        'full_ladder_position_pairs': dict(position_pairs),
        'selected_position_pairs': dict(selected_position_pairs),
        'match_counts': dict(match_counts),
        'rank_distributions': {
            feature: {str(rank): count for rank, count in sorted(counter.items())}
            for feature, counter in rank_distributions.items()
        },
        'limitations': [
            'Descriptive only; no settlement or PnL is read.',
            'Only conversions with complete decoded labels and metadata are included.',
            'first_price, pair_cost, and averages are observed outcome fields, not decision-time state.',
            'Rank comparisons use the target selected rows only, not the full event ladder.',
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--conversions', required=True)
    parser.add_argument('--ledger', required=True)
    parser.add_argument('--pair-rows', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--from-ts', type=float, required=True)
    parser.add_argument('--to-ts', type=float, required=True)
    args = parser.parse_args()
    conversions = json.loads(Path(args.conversions).read_text(encoding='utf-8'))
    metadata = load_ledger_metadata(args.ledger)
    pairs = load_pair_rows(args.pair_rows)
    result = analyze_bits(
        conversions, metadata, pairs,
        start_ts=args.from_ts, end_ts=args.to_ts)
    result['sources'] = {
        'conversions': str(args.conversions),
        'ledger': str(args.ledger),
        'pair_rows': str(args.pair_rows),
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + '\n',
        encoding='utf-8')
    print(json.dumps({k: result[k] for k in (
        'conversion_contexts', 'two_bit_contexts', 'events',
        'side_composition', 'position_pairs')}, indent=2))
    print('wrote', output)


if __name__ == '__main__':
    main()
