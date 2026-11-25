#!/usr/bin/env python3
"""Fail-closed helpers for event-lifetime target inventory confirmation."""
from __future__ import annotations

import datetime as dt
import collections
import json
import os
import sys
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conversion_inventory_ledger as cl


def parse_iso_ts(value: Any) -> int | None:
    if value in (None, ''):
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return int(parsed.timestamp())


def _lower(value: Any) -> str:
    return str(value or '').lower()


def _market_index(market: dict[str, Any], fallback: int) -> int:
    raw = market.get('idx', market.get('index', market.get('groupItemThreshold')))
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(fallback)


def normalize_gamma_event(event: dict[str, Any]) -> dict[str, Any]:
    """Normalize Gamma metadata without replacing explicit ladder indices."""
    if not isinstance(event, dict):
        raise ValueError('Gamma event is not an object')
    markets = []
    for fallback, market in enumerate(event.get('markets') or []):
        if not isinstance(market, dict):
            continue
        markets.append({
            'idx': _market_index(market, fallback),
            'title': (market.get('title') or market.get('groupItemTitle') or
                      market.get('question') or ''),
            'conditionId': _lower(market.get('conditionId') or
                                  market.get('condition_id')),
            'startDate': market.get('startDate'),
            'endDate': market.get('endDate'),
        })
    markets.sort(key=lambda row: row['idx'])
    creation_candidates = [
        parse_iso_ts(event.get('createdAt')),
        parse_iso_ts(event.get('creationDate')),
        parse_iso_ts(event.get('startDate')),
    ]
    creation_candidates.extend(parse_iso_ts(m.get('startDate')) for m in markets)
    finite = [value for value in creation_candidates if value is not None]
    return {
        'slug': str(event.get('slug') or ''),
        'title': event.get('title'),
        'createdAt': event.get('createdAt'),
        'creationDate': event.get('creationDate'),
        'startDate': event.get('startDate'),
        'endDate': event.get('endDate'),
        'created_ts': min(finite) if finite else None,
        'negRiskMarketID': _lower(event.get('negRiskMarketID') or
                                  event.get('neg_risk_market_id')),
        'markets': markets,
    }


def activity_trade_key(row: dict[str, Any]) -> tuple | None:
    try:
        return (
            _lower(row.get('transactionHash')),
            _lower(row.get('conditionId')),
            str(row.get('side') or '').lower(),
            round(float(row.get('price')), 8),
            round(float(row.get('size')), 6),
            int(float(row.get('timestamp'))),
        )
    except (TypeError, ValueError, OverflowError):
        return None


def audit_lifetime_scope(activity_rows: Iterable[dict[str, Any]],
                         metadata: dict[str, dict[str, Any]],
                         expected_events: Iterable[str], *,
                         fetch_start_ts: float,
                         stop_ts: float,
                         tx_positions: dict[str, dict[str, Any]],
                         phase0_trade_keys: Iterable[tuple] = ()) -> dict[str, Any]:
    expected = set(expected_events)
    rows = list(activity_rows)
    event_rows: dict[str, list[dict[str, Any]]] = {event: [] for event in expected}
    unknown_events = set()
    unknown_conditions = set()
    missing_conditions = []
    for row in rows:
        event = str(row.get('eventSlug') or row.get('event') or '')
        if event not in expected:
            unknown_events.add(event)
            continue
        event_rows[event].append(row)
        meta = metadata.get(event) or {}
        conditions = {_lower(m.get('conditionId')) for m in meta.get('markets', [])}
        condition = _lower(row.get('conditionId'))
        conversion_market_id = (
            str(row.get('type') or '').upper() == 'CONVERSION' and
            condition == _lower(meta.get('negRiskMarketID'))
        )
        if not condition or (condition not in conditions and not conversion_market_id):
            unknown_conditions.add((event, condition))

    for event, event_meta in metadata.items():
        for market in event_meta.get('markets', []):
            if not _lower(market.get('conditionId')):
                missing_conditions.append((event, market.get('idx')))

    first_by_event = {}
    for event, group in event_rows.items():
        timestamps = []
        for row in group:
            try:
                timestamps.append(float(row.get('timestamp')))
            except (TypeError, ValueError, OverflowError):
                continue
        first_by_event[event] = min(timestamps) if timestamps else None

    creation = {
        event: (metadata.get(event) or {}).get('created_ts')
        for event in expected
    }
    activity_after_creation = all(
        creation[event] is not None and first_by_event[event] is not None and
        float(first_by_event[event]) >= float(creation[event])
        for event in expected
    )
    fetch_before_creation = all(
        creation[event] is not None and float(fetch_start_ts) < float(creation[event])
        for event in expected
    )
    within_stop = all(
        row.get('timestamp') is not None and float(row['timestamp']) <= float(stop_ts)
        for row in rows
    )
    population_complete = (
        set(metadata) == expected and set(event_rows) == expected and
        all(event_rows[event] for event in expected) and not unknown_events
    )
    metadata_complete = bool(expected) and all(
        (metadata.get(event) or {}).get('negRiskMarketID') and
        (metadata.get(event) or {}).get('markets') and
        all(m.get('conditionId') for m in metadata[event]['markets'])
        for event in expected
    )
    tx_hashes = {
        _lower(row.get('transactionHash')) for row in rows
        if row.get('transactionHash')
    }
    missing_tx_positions = sorted(tx for tx in tx_hashes if tx not in tx_positions)
    chain_order_complete = not missing_tx_positions and all(
        tx_positions[tx].get('block') is not None and
        tx_positions[tx].get('index') is not None
        for tx in tx_hashes
    )
    observed_trade_keys = {
        key for row in rows
        if str(row.get('type') or '').upper() == 'TRADE'
        for key in [activity_trade_key(row)]
        if key is not None
    }
    required_phase0 = set(phase0_trade_keys)
    phase0_trade_coverage = required_phase0 <= observed_trade_keys
    checks = {
        'population_complete': population_complete,
        'metadata_complete': metadata_complete,
        'conditions_in_metadata': not unknown_conditions and not missing_conditions,
        'fetch_before_creation': fetch_before_creation,
        'activity_after_creation': activity_after_creation,
        'activity_within_stop': within_stop,
        'chain_order_complete': chain_order_complete,
        'phase0_trade_coverage': phase0_trade_coverage,
    }
    failed = [name for name, passed in checks.items() if not passed]
    return {
        **checks,
        'failed_checks': failed,
        'events': len(expected),
        'rows': len(rows),
        'first_activity_by_event': first_by_event,
        'event_creation_ts': creation,
        'unknown_events': sorted(unknown_events),
        'unknown_conditions': sorted(unknown_conditions),
        'missing_conditions': sorted(missing_conditions),
        'missing_tx_positions': missing_tx_positions,
        'phase0_trade_keys_required': len(required_phase0),
        'phase0_trade_keys_found': len(required_phase0 & observed_trade_keys),
    }


def audit_conversions(activity_rows: Iterable[dict[str, Any]],
                      decoded_conversions: Any,
                      metadata: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if isinstance(decoded_conversions, dict):
        decoded_by_tx = {
            _lower(tx): row for tx, row in decoded_conversions.items()
        }
    else:
        decoded_by_tx = {
            _lower(row.get('tx')): row for row in decoded_conversions
            if isinstance(row, dict) and row.get('tx')
        }
    conversion_rows = [
        row for row in activity_rows
        if str(row.get('type') or '').upper() == 'CONVERSION'
    ]
    missing_tx = []
    invalid = []
    for row in conversion_rows:
        tx = _lower(row.get('transactionHash'))
        decoded = decoded_by_tx.get(tx)
        if decoded is None:
            missing_tx.append(tx)
            continue
        event = str(row.get('eventSlug') or row.get('event') or '')
        event_meta = metadata.get(event) or {}
        bits = decoded.get('bits')
        try:
            amount = float(decoded.get('amount'))
        except (TypeError, ValueError, OverflowError):
            amount = 0.0
        valid = (
            str(decoded.get('event') or '') == event and
            isinstance(bits, list) and len({int(bit) for bit in bits}) >= 2 and
            amount > 0 and decoded.get('metadataComplete') is True and
            decoded.get('labelsComplete') is True and
            _lower(decoded.get('marketId')) ==
            _lower(event_meta.get('negRiskMarketID'))
        )
        if not valid:
            invalid.append(tx)
    return {
        'rows': len(conversion_rows),
        'decoded': len(conversion_rows) - len(missing_tx) - len(invalid),
        'missing_tx': sorted(set(missing_tx)),
        'invalid_tx': sorted(set(invalid)),
        'complete': bool(not missing_tx and not invalid),
    }


def _pure_additive_group(rows: list[dict[str, Any]]) -> bool:
    types = [str(row.get('type') or '').upper() for row in rows]
    sides = [str(row.get('side') or '').upper() for row in rows]
    if all(typ == 'TRADE' and side == 'BUY' for typ, side in zip(types, sides)):
        return True
    return all(typ in {'MERGE', 'REDEEM'} for typ in types)


def audit_same_tx_order(activity_rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    groups = collections.defaultdict(list)
    for row in activity_rows:
        tx = _lower(row.get('transactionHash'))
        if not tx:
            continue
        groups[(_lower(row.get('eventSlug') or row.get('event')),
                row.get('timestamp'), tx)].append(row)
    ambiguous = []
    multi_row_groups = 0
    for (event, timestamp, tx), rows in sorted(
            groups.items(), key=lambda item: (item[0][0], float(item[0][1]), item[0][2])):
        if len(rows) <= 1:
            continue
        multi_row_groups += 1
        if not _pure_additive_group(rows):
            ambiguous.append({
                'event': event,
                'timestamp': timestamp,
                'tx': tx,
                'types': [row.get('type') for row in rows],
            })
    return {
        'complete': not ambiguous,
        'multi_row_groups': multi_row_groups,
        'ambiguous': ambiguous,
    }


def build_lifetime_ledger(activity_rows: Iterable[dict[str, Any]],
                          decoded_conversions: Any,
                          metadata: dict[str, dict[str, Any]], *,
                          scope_report: dict[str, Any],
                          conversion_report: dict[str, Any]) -> dict[str, Any]:
    rows = list(activity_rows)
    ledger = cl.build_event_ledger(rows, decoded_conversions, metadata)
    scope_complete = not scope_report.get('failed_checks')
    conversion_complete = bool(conversion_report.get('complete'))
    events = []
    for row in ledger['events']:
        item = dict(row)
        item['openingZeroProved'] = bool(scope_complete)
        item['lifetimeScopeComplete'] = bool(scope_complete)
        item['chainOrderComplete'] = bool(
            scope_report.get('chain_order_complete'))
        item['conversionComplete'] = bool(
            item.get('conversionComplete') and conversion_complete)
        item['inventoryComplete'] = bool(
            item.get('inventoryComplete') and item['openingZeroProved'] and
            item['lifetimeScopeComplete'] and item['chainOrderComplete'] and
            item['conversionComplete'])
        events.append(item)
    summary = dict(ledger['summary'])
    summary['events'] = len(events)
    summary['completeInventoryEvents'] = sum(
        event['inventoryComplete'] for event in events)
    summary['completeConversionEvents'] = sum(
        event['conversionComplete'] for event in events)
    summary['allInventoryComplete'] = bool(
        events and all(event['inventoryComplete'] for event in events))
    return {
        'events': events,
        'errors': ledger['errors'],
        'summary': summary,
        'stop_inventory': [
            {
                'event': event['event'],
                'marketId': event.get('marketId'),
                'balances': event.get('balances'),
                'inventoryComplete': event['inventoryComplete'],
            }
            for event in events
        ],
    }


def write_json(path, payload) -> None:
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write('\n')
