#!/usr/bin/env python3
"""Reconcile target activity into a conservative YES/NO token ledger.

The ledger is intentionally fail-closed.  It applies only observed actions and
explicitly decoded conversions.  Missing calldata, missing event metadata, and
negative token balances are recorded as errors rather than inferred or clamped.

Research only: this is not a production accounting system.
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import target_conversions as tc


class InventoryError(ValueError):
    """An observed action cannot be applied to the current inventory."""


def _f(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _lower(value: Any) -> str:
    return str(value or '').lower()


def _chain_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 10**18


def _row_order_key(row: dict[str, Any]) -> tuple:
    """Order API rows by timestamp, then public-chain position when supplied."""
    return (
        _f(row.get('timestamp')),
        _chain_int(row.get('_chainBlockNumber')),
        _chain_int(row.get('_chainTransactionIndex')),
        _lower(row.get('transactionHash')),
        str(row.get('type') or '').upper(),
        _lower(row.get('conditionId')),
        str(row.get('asset') or ''),
        str(row.get('side') or ''),
    )


def _row_key(row: dict[str, Any]) -> tuple:
    return (
        row.get('timestamp'), row.get('type'), _lower(row.get('transactionHash')),
        _lower(row.get('conditionId')), str(row.get('asset') or ''),
        str(row.get('side') or ''), row.get('size'), row.get('usdcSize'),
        row.get('eventSlug'), row.get('outcome'), row.get('outcomeIndex'),
    )


def load_activity(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    """Load and de-duplicate activity JSON/JSONL, preserving first occurrence."""
    rows: dict[tuple, dict[str, Any]] = {}
    for path in paths:
        path = str(path)
        if not os.path.exists(path):
            continue
        if path.endswith('.jsonl'):
            handle = open(path, encoding='utf-8')
            docs = handle
        else:
            with open(path, encoding='utf-8') as handle:
                doc = json.load(handle)
            docs = doc if isinstance(doc, list) else [doc]
        for row in docs:
            if isinstance(row, str):
                try:
                    row = json.loads(row)
                except json.JSONDecodeError:
                    continue
            if not isinstance(row, dict):
                continue
            rows.setdefault(_row_key(row), row)
        if path.endswith('.jsonl'):
            handle.close()
    return sorted(rows.values(), key=_row_order_key)


def load_decoded_conversions(path: str | Path) -> dict[str, dict[str, Any]]:
    path = str(path)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    rows: list[dict[str, Any]] = []
    if path.endswith('.jsonl'):
        with open(path, encoding='utf-8') as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    else:
        doc = json.load(open(path, encoding='utf-8'))
        rows = doc if isinstance(doc, list) else [doc]
    return {_lower(row.get('tx')): row for row in rows if isinstance(row, dict) and row.get('tx')}


def load_market_metadata(paths: Iterable[str | Path]) -> dict[str, dict[str, Any]]:
    return tc.load_event_metadata(paths)


@dataclass
class InventoryState:
    markets: list[dict[str, Any]] | None = None
    market_id: str = ''
    yes: dict[str, float] = field(default_factory=lambda: collections.defaultdict(float))
    no: dict[str, float] = field(default_factory=lambda: collections.defaultdict(float))
    cash: float = 0.0
    actions: int = 0
    conversion_count: int = 0
    conversion_cash: float = 0.0
    merge_cash: float = 0.0
    redeem_cash: float = 0.0
    trade_cash: float = 0.0

    def _condition(self, row: dict[str, Any]) -> str:
        cid = _lower(row.get('conditionId'))
        if not cid:
            raise InventoryError('action lacks conditionId')
        return cid

    def _check_nonnegative(self, side: str, cid: str) -> None:
        balance = self.yes.get(cid, 0.0) if side == 'yes' else self.no.get(cid, 0.0)
        if balance < -1e-9:
            raise InventoryError(f'negative {side.upper()} inventory for {cid}: {balance:.9f}')


def apply_trade(state: InventoryState, row: dict[str, Any]) -> None:
    cid = state._condition(row)
    outcome = _lower(row.get('outcome'))
    if outcome not in ('yes', 'no'):
        raise InventoryError(f'trade lacks YES/NO outcome: {row.get("outcome")!r}')
    side = str(row.get('side') or '').upper()
    shares = _f(row.get('size'))
    usdc = _f(row.get('usdcSize'))
    if shares <= 0:
        raise InventoryError('trade size must be positive')
    if side == 'BUY':
        (state.yes if outcome == 'yes' else state.no)[cid] += shares
        state.cash -= usdc
        state.trade_cash -= usdc
    elif side == 'SELL':
        (state.yes if outcome == 'yes' else state.no)[cid] -= shares
        state._check_nonnegative(outcome, cid)
        state.cash += usdc
        state.trade_cash += usdc
    else:
        raise InventoryError(f'unsupported trade side: {side!r}')
    state.actions += 1


def apply_merge(state: InventoryState, row: dict[str, Any]) -> None:
    cid = state._condition(row)
    shares = _f(row.get('size'))
    if shares <= 0:
        raise InventoryError('merge size must be positive')
    if state.yes.get(cid, 0.0) + 1e-9 < shares or state.no.get(cid, 0.0) + 1e-9 < shares:
        raise InventoryError(
            f'merge requires {shares:g} YES and NO shares for {cid}; '
            f'have {state.yes.get(cid, 0.0):g}/{state.no.get(cid, 0.0):g}'
        )
    state.yes[cid] -= shares
    state.no[cid] -= shares
    cash = _f(row.get('usdcSize'), shares)
    state.cash += cash
    state.merge_cash += cash
    state.actions += 1


def apply_conversion(state: InventoryState, row: dict[str, Any], *,
                     event: str, market_id: str,
                     markets: list[dict[str, Any]] | None = None) -> None:
    markets = markets if markets is not None else state.markets
    if not markets:
        raise InventoryError(f'conversion metadata missing for event {event!r}')
    expected = _lower(market_id or state.market_id)
    observed = _lower(row.get('marketId'))
    if expected and observed and expected != observed:
        raise InventoryError(f'conversion market mismatch: expected {expected}, got {observed}')
    bits = row.get('bits')
    if not isinstance(bits, list) or len(bits) < 2:
        raise InventoryError('conversion requires at least two explicit index bits')
    try:
        bits = sorted({int(bit) for bit in bits})
    except (TypeError, ValueError):
        raise InventoryError('conversion bits are not integers')
    try:
        conditions = {int(m['idx']): _lower(m.get('conditionId')) for m in markets}
    except (KeyError, TypeError, ValueError):
        raise InventoryError('conversion market metadata lacks integer idx')
    if len(conditions) != len(markets):
        raise InventoryError('conversion market metadata has duplicate idx values')
    missing_bits = [bit for bit in bits if bit not in conditions]
    if missing_bits:
        raise InventoryError(
            f'conversion bit outside event ladder: {missing_bits} / '
            f'{sorted(conditions)}')
    amount = _f(row.get('amount'))
    if amount <= 0:
        raise InventoryError('conversion amount must be positive')
    if any(not conditions.get(bit) for bit in bits):
        raise InventoryError('conversion bit lacks a conditionId mapping')
    for bit in bits:
        cid = conditions[bit]
        if state.no.get(cid, 0.0) + 1e-9 < amount:
            raise InventoryError(
                f'conversion requires {amount:g} NO inventory for bit {bit} ({cid}); '
                f'have {state.no.get(cid, 0.0):g}'
            )
    for bit in bits:
        state.no[conditions[bit]] -= amount
    for idx, cid in conditions.items():
        if idx not in bits:
            state.yes[cid] += amount
    cash = (len(bits) - 1) * amount
    state.cash += cash
    state.conversion_cash += cash
    state.conversion_count += 1
    state.actions += 1


def apply_redeem(state: InventoryState, row: dict[str, Any]) -> None:
    cid = state._condition(row)
    outcome = _lower(row.get('outcome'))
    if outcome not in ('yes', 'no'):
        raise InventoryError(f'redeem lacks YES/NO outcome: {row.get("outcome")!r}')
    shares = _f(row.get('size'))
    if shares <= 0:
        raise InventoryError('redeem size must be positive')
    balance = state.yes.get(cid, 0.0) if outcome == 'yes' else state.no.get(cid, 0.0)
    if balance + 1e-9 < shares:
        raise InventoryError(
            f'redeem requires {shares:g} {outcome.upper()} shares for {cid}; have {balance:g}'
        )
    if outcome == 'yes':
        state.yes[cid] -= shares
    else:
        state.no[cid] -= shares
    cash = _f(row.get('usdcSize'), shares)
    state.cash += cash
    state.redeem_cash += cash
    state.actions += 1


def apply_cash_event(state: InventoryState, row: dict[str, Any]) -> None:
    cash = _f(row.get('usdcSize'))
    state.cash += cash
    state.actions += 1


def apply_activity(state: InventoryState, row: dict[str, Any], *,
                   event: str, market_id: str = '',
                   markets: list[dict[str, Any]] | None = None,
                   conversion: dict[str, Any] | None = None) -> None:
    typ = str(row.get('type') or '').upper()
    if typ == 'TRADE':
        apply_trade(state, row)
    elif typ == 'MERGE':
        apply_merge(state, row)
    elif typ == 'CONVERSION':
        if not conversion:
            raise InventoryError(f'conversion calldata missing for tx {row.get("transactionHash")}')
        apply_conversion(state, conversion, event=event, market_id=market_id,
                         markets=markets)
    elif typ == 'REDEEM':
        apply_redeem(state, row)
    elif typ in ('MAKER_REBATE', 'TAKER_REBATE', 'REWARD'):
        apply_cash_event(state, row)
    else:
        raise InventoryError(f'unsupported activity type: {typ!r}')


def _event_name(row: dict[str, Any]) -> str:
    return str(row.get('eventSlug') or row.get('event') or '')


def build_event_ledger(activity_rows: list[dict[str, Any]],
                       conversions: dict[str, dict[str, Any]],
                       metadata: dict[str, dict[str, Any]]) -> dict[str, Any]:
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in activity_rows:
        event = _event_name(row)
        if event:
            by_event[event].append(row)

    events: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for event, rows in sorted(by_event.items()):
        meta = metadata.get(event) or {}
        markets = list(meta.get('markets') or [])
        market_id = _lower(meta.get('negRiskMarketID'))
        state = InventoryState(markets=markets, market_id=market_id)
        event_errors: list[dict[str, Any]] = []
        for row in sorted(rows, key=_row_order_key):
            conversion = None
            if str(row.get('type') or '').upper() == 'CONVERSION':
                conversion = conversions.get(_lower(row.get('transactionHash')))
            try:
                apply_activity(
                    state, row, event=event, market_id=market_id, markets=markets,
                    conversion=conversion,
                )
            except InventoryError as exc:
                item = {
                    'event': event,
                    'timestamp': row.get('timestamp'),
                    'type': row.get('type'),
                    'tx': row.get('transactionHash'),
                    'conditionId': row.get('conditionId'),
                    'error': str(exc),
                }
                event_errors.append(item)
                errors.append(item)
        balances = {
            'yes': {cid: round(v, 9) for cid, v in state.yes.items() if abs(v) > 1e-9},
            'no': {cid: round(v, 9) for cid, v in state.no.items() if abs(v) > 1e-9},
        }
        conversion_rows = [r for r in rows if str(r.get('type') or '').upper() == 'CONVERSION']
        decoded_rows = [conversions.get(_lower(r.get('transactionHash'))) for r in conversion_rows]
        conversion_errors = [e for e in event_errors if str(e.get('type') or '').upper() == 'CONVERSION']
        metadata_complete = all(
            bool(decoded and decoded.get('metadataComplete') and decoded.get('labelsComplete'))
            for decoded in decoded_rows
        ) if conversion_rows else True
        events.append({
            'event': event,
            'marketId': market_id,
            'markets': markets,
            'actions': state.actions,
            'conversionRows': len(conversion_rows),
            'decodedConversions': sum(bool(x) for x in decoded_rows),
            'cash': round(state.cash, 9),
            'tradeCash': round(state.trade_cash, 9),
            'mergeCash': round(state.merge_cash, 9),
            'conversionCash': round(state.conversion_cash, 9),
            'redeemCash': round(state.redeem_cash, 9),
            'conversionCount': state.conversion_count,
            'balances': balances,
            'errors': len(event_errors),
            'inventoryComplete': not event_errors,
            'metadataComplete': metadata_complete,
            'conversionComplete': (len(conversion_rows) == sum(bool(x) for x in decoded_rows)
                                   and metadata_complete and not conversion_errors),
        })

    return {
        'events': events,
        'errors': errors,
        'summary': {
            'events': len(events),
            'completeInventoryEvents': sum(e['inventoryComplete'] for e in events),
            'completeConversionEvents': sum(e['conversionComplete'] for e in events),
            'conversionRows': sum(e['conversionRows'] for e in events),
            'decodedConversions': sum(e['decodedConversions'] for e in events),
            'errors': len(errors),
            'cash': round(sum(e['cash'] for e in events), 9),
            'conversionCash': round(sum(e['conversionCash'] for e in events), 9),
            'mergeCash': round(sum(e['mergeCash'] for e in events), 9),
            'redeemCash': round(sum(e['redeemCash'] for e in events), 9),
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity', action='append', default=None,
                    help='activity JSON/JSONL; repeatable (default: activity_windows/*.jsonl)')
    ap.add_argument('--from-ts', type=float, default=None)
    ap.add_argument('--to-ts', type=float, default=None)
    ap.add_argument('--conversions', required=True,
                    help='decoded conversion JSON/JSONL from target_conversions.py')
    ap.add_argument('--metadata', action='append', default=None,
                    help='event metadata JSON/JSONL; repeatable')
    ap.add_argument('--output-dir', required=True)
    args = ap.parse_args()

    paths = args.activity or sorted(glob.glob('data/activity_windows/*.jsonl'))
    rows = load_activity(paths)
    if args.from_ts is not None:
        rows = [r for r in rows if _f(r.get('timestamp')) >= args.from_ts]
    if args.to_ts is not None:
        rows = [r for r in rows if _f(r.get('timestamp')) < args.to_ts]
    conversions = load_decoded_conversions(args.conversions)
    metadata_paths = args.metadata
    if metadata_paths is None:
        metadata_paths = ['data/research/end_horizon/weather_event_members_1014_1022.json']
        metadata_paths += sorted(glob.glob('data/target_events/*.json'))
    metadata = load_market_metadata(metadata_paths)
    result = build_event_ledger(rows, conversions, metadata)

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / 'ledger_events.jsonl', 'w', encoding='utf-8') as handle:
        for event in result['events']:
            handle.write(json.dumps(event, ensure_ascii=False) + '\n')
    with open(out / 'ledger_errors.json', 'w', encoding='utf-8') as handle:
        json.dump(result['errors'], handle, ensure_ascii=False, indent=2)
    with open(out / 'ledger_summary.json', 'w', encoding='utf-8') as handle:
        json.dump(result['summary'], handle, ensure_ascii=False, indent=2)
    print(json.dumps(result['summary'], ensure_ascii=False, indent=2))
    print('wrote', out)


if __name__ == '__main__':
    main()
