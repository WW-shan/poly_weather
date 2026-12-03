#!/usr/bin/env python3
"""Causal target-inventory context for the frozen Stage-T signals.

The copy P&L remains the frozen Stage-T simulation.  This module only adds a
descriptive inventory label to each signal using observed target activity:

* opening inventory comes from the complete 2026-10-24 open-position snapshot;
* activity is replayed from 2026-10-25T00:00Z;
* a signal sees only activity with timestamp strictly before ``signal_ts``;
* same-second, same-transaction, and non-orderable timestamp groups are marked
  ambiguous instead of guessed.

No production gate or copy-strategy parameter is changed here.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conversion_inventory_ledger as cl
import target_conversions as tc
import target_fill_copy_backtest as tfc
import target_taker_order_copy_oos as tto

ROOT = Path('/Users/ww/Project/poly_weather')
STAGE_T = ROOT / 'data/research/target_behavior_replication_2026-11-04/stage_t_signal_date_outcome_union_2026-10-27_11-03'
OUT = ROOT / 'data/research/target_behavior_replication_2026-11-04/stage_u_inventory_ledger_2026-10-27_11-03'
ACTIVITY_GLOB = 'data/research/target_live_activity_2026-10-26_11-04/*.jsonl'
TARGET_OPEN = ROOT / 'data/target_open.jsonl'
TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
START_TS = 1792886400  # 2026-10-25T00:00:00Z
END_TS = 1793750400    # 2026-11-04T00:00:00Z
EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _lower(value: Any) -> str:
    return str(value or '').lower()


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _write_json(path: str | Path, value: Any) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')


def load_signals(path: str | Path) -> list[dict[str, Any]]:
    rows = _load_jsonl(path)
    if not rows:
        raise ValueError('signal file is empty')
    seen = set()
    for row in rows:
        key = (
            str(row.get('tx') or ''), _lower(row.get('cond')),
            str(row.get('event') or ''), _finite(row.get('signal_ts')),
        )
        if key in seen:
            raise ValueError(f'duplicate signal key: {key}')
        seen.add(key)
    return rows


def metadata_from_signals(signals: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Build full event metadata from the frozen Stage-T market snapshots.

    The returned market list is sorted by explicit ``idx``.  This metadata is
    used only as a cross-check; Gamma metadata is fetched separately because a
    Stage-T snapshot can omit an event bucket that was added later.
    """
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in signals:
        event = str(row.get('event') or '')
        markets = row.get('markets')
        if not event or not isinstance(markets, list) or not markets:
            raise ValueError('signal lacks event markets')
        by_event[event].append(markets)
    out: dict[str, dict[str, Any]] = {}
    for event, versions in by_event.items():
        first = versions[0]
        if any(version != first for version in versions[1:]):
            raise ValueError(f'inconsistent Stage-T markets for event {event}')
        markets = []
        for market in first:
            try:
                idx = int(market['idx'])
                cid = _lower(market['conditionId'])
            except (KeyError, TypeError, ValueError):
                raise ValueError(f'invalid Stage-T market metadata for {event}')
            title = str(market.get('bucket') or market.get('title') or '')
            if not cid or idx < 0 or not title:
                raise ValueError(f'incomplete Stage-T market metadata for {event}')
            markets.append({'idx': idx, 'title': title, 'conditionId': cid})
        markets.sort(key=lambda row: row['idx'])
        if len({row['idx'] for row in markets}) != len(markets):
            raise ValueError(f'duplicate market idx for {event}')
        if len({row['conditionId'] for row in markets}) != len(markets):
            raise ValueError(f'duplicate conditionId for {event}')
        out[event] = {
            'slug': event,
            'title': event,
            'negRiskMarketID': '',
            'markets': markets,
        }
    return out


def validate_metadata(event: str, meta: dict[str, Any]) -> None:
    if not isinstance(meta, dict):
        raise ValueError(f'metadata missing for {event}')
    markets = meta.get('markets')
    if not isinstance(markets, list) or not markets:
        raise ValueError(f'metadata has no markets for {event}')
    if not _lower(meta.get('negRiskMarketID')):
        raise ValueError(f'metadata has no negRiskMarketID for {event}')
    ids = []
    for market in markets:
        try:
            idx = int(market['idx'])
            cid = _lower(market['conditionId'])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f'metadata market invalid for {event}')
        if idx < 0 or not cid:
            raise ValueError(f'metadata market incomplete for {event}')
        ids.append((idx, cid))
    if len({idx for idx, _ in ids}) != len(ids):
        raise ValueError(f'metadata has duplicate idx for {event}')
    if len({cid for _, cid in ids}) != len(ids):
        raise ValueError(f'metadata has duplicate conditionId for {event}')


def fetch_event_metadata(
    slugs: Iterable[str],
    cache_dir: str | Path,
    *,
    workers: int = 8,
    retries: int = 3,
    timeout: int = 30,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Fetch Gamma event metadata, resumably caching normalized results."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    wanted = sorted({str(slug) for slug in slugs if slug})

    def one(slug: str) -> tuple[str, dict[str, Any] | None, str | None]:
        path = cache / f'{slug}.json'
        if path.exists():
            try:
                cached = json.loads(path.read_text(encoding='utf-8'))
                validate_metadata(slug, cached)
                return slug, cached, None
            except Exception:
                pass
        last_error = None
        for attempt in range(max(1, int(retries))):
            try:
                payload = tc.curl_json(
                    'https://gamma-api.polymarket.com/events?slug=' + slug,
                    timeout=timeout,
                )
                if not isinstance(payload, list) or not payload:
                    raise ValueError('Gamma returned no event')
                normalized = tc._normalise_event_metadata(slug, payload[0])
                validate_metadata(slug, normalized)
                path.write_text(
                    json.dumps(normalized, ensure_ascii=False, sort_keys=True) + '\n',
                    encoding='utf-8')
                return slug, normalized, None
            except Exception as exc:
                last_error = f'{type(exc).__name__}: {exc}'
        return slug, None, last_error

    out: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, int(workers))) as pool:
        futures = {pool.submit(one, slug): slug for slug in wanted}
        for future in as_completed(futures):
            slug, meta, error = future.result()
            if meta is None:
                errors.append({'event': slug, 'error': error})
            else:
                out[slug] = meta
    return out, errors


def _parse_chain_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        if isinstance(value, str) and value.startswith(('0x', '0X')):
            return int(value, 16)
        return int(value)
    except (TypeError, ValueError):
        return None


def capture_tx_positions(
    hashes: Iterable[str],
    *,
    raw_output: str | Path,
    seed_paths: Iterable[str | Path] = (),
    chunk: int = 40,
    retries: int = 3,
    timeout: int = 40,
) -> tuple[dict[str, tuple[int, int]], list[str]]:
    """Capture only block number and transaction index for ordering."""
    import time
    wanted = sorted({_lower(h) for h in hashes if h})
    positions: dict[str, tuple[int, int]] = {}
    for path in seed_paths:
        path = Path(path)
        if not path.exists():
            continue
        for row in _load_jsonl(path):
            tx = _lower(row.get('hash') or row.get('tx') or row.get('transactionHash'))
            block = _parse_chain_int(row.get('blockNumber', row.get('block_number')))
            index = _parse_chain_int(row.get('transactionIndex', row.get('transaction_index')))
            if tx and block is not None and index is not None:
                positions[tx] = (block, index)
    output = Path(raw_output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        for row in _load_jsonl(output):
            tx = _lower(row.get('hash'))
            block = _parse_chain_int(row.get('blockNumber'))
            index = _parse_chain_int(row.get('transactionIndex'))
            if tx and block is not None and index is not None:
                positions[tx] = (block, index)
    pending = [tx for tx in wanted if tx not in positions]
    with output.open('a', encoding='utf-8') as handle:
        for offset in range(0, len(pending), max(1, int(chunk))):
            part = pending[offset:offset + max(1, int(chunk))]
            fetched = {}
            for attempt in range(max(1, int(retries))):
                fetched = tc.batch_tx_inputs(
                    part, chunk=max(1, int(chunk)), retries=max(1, int(retries)),
                    timeout=timeout)
                if fetched:
                    break
                time.sleep(min(8, 2 ** attempt))
            for tx in sorted(fetched):
                row = fetched[tx]
                block = _parse_chain_int(row.get('blockNumber'))
                index = _parse_chain_int(row.get('transactionIndex'))
                if block is None or index is None:
                    continue
                positions[_lower(tx)] = (block, index)
                handle.write(json.dumps({
                    'hash': _lower(tx),
                    'blockNumber': block,
                    'transactionIndex': index,
                    '_captured_at': tc._utc_now(),
                }, sort_keys=True) + '\n')
            handle.flush()
    return positions, [tx for tx in wanted if tx not in positions]


def load_activity_for_events(
    paths: Iterable[str | Path],
    events: set[str],
    *,
    start_ts: float = START_TS,
    end_ts: float = END_TS,
) -> list[dict[str, Any]]:
    rows = cl.load_activity(paths)
    out = []
    for row in rows:
        event = str(row.get('eventSlug') or row.get('event') or '')
        ts = _finite(row.get('timestamp'))
        if event not in events or ts is None or not (start_ts <= ts < end_ts):
            continue
        out.append(row)
    return out


def load_conversion_rows_for_events(
    paths: Iterable[str | Path],
    events: set[str],
    *,
    start_ts: float = START_TS,
    end_ts: float = END_TS,
) -> list[dict[str, Any]]:
    rows = tc.load_conversion_rows(paths)
    return [
        row for row in rows
        if str(row.get('eventSlug') or '') in events
        and _finite(row.get('timestamp')) is not None
        and start_ts <= float(row['timestamp']) < end_ts
    ]


def load_opening_positions(
    path: str | Path,
    condition_ids: set[str],
) -> tuple[dict[str, dict[str, float]], list[dict[str, Any]]]:
    """Load the 2026-10-24 open snapshot for the requested conditions."""
    opening: dict[str, dict[str, float]] = {}
    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            cid = _lower(row.get('conditionId'))
            outcome = _lower(row.get('outcome'))
            size = _finite(row.get('size'))
            if cid not in condition_ids or outcome not in ('yes', 'no') or size is None:
                continue
            if size < 0:
                raise ValueError(f'negative opening size for {cid}/{outcome}')
            if size <= EPS:
                continue
            side = opening.setdefault(cid, {'yes': 0.0, 'no': 0.0})
            side[outcome] += size
            rows.append({
                'conditionId': cid,
                'outcome': outcome,
                'size': size,
                'eventSlug': row.get('eventSlug'),
            })
    return opening, rows


def _group_rows(rows: Iterable[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    groups: list[list[dict[str, Any]]] = []
    for row in sorted(rows, key=lambda r: (
            float(r.get('timestamp') or 0.0),
            _lower(r.get('transactionHash')),
            str(r.get('type') or ''))):
        if not groups or float(groups[-1][0].get('timestamp') or 0.0) != float(row.get('timestamp') or 0.0):
            groups.append([row])
        else:
            groups[-1].append(row)
    return groups


def _counter_key(row: dict[str, Any]) -> str:
    return _lower(row.get('conditionId'))


def _group_is_pure_additive(group: list[dict[str, Any]]) -> bool:
    if not group:
        return True
    types = [str(row.get('type') or '').upper() for row in group]
    sides = [str(row.get('side') or '').upper() for row in group]
    if all(typ == 'TRADE' and side == 'BUY' for typ, side in zip(types, sides)):
        return True
    return all(typ in {'REDEEM', 'MERGE'} for typ in types)


def _group_same_tx_mixed(group: list[dict[str, Any]]) -> bool:
    by_tx: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in group:
        by_tx[_lower(row.get('transactionHash'))].append(row)
    return any(len(rows) > 1 and not _group_is_pure_additive(rows)
               for rows in by_tx.values())


def _group_order_resolved(
    group: list[dict[str, Any]],
    tx_positions: dict[str, tuple[int, int]],
) -> bool:
    if _group_is_pure_additive(group):
        return True
    if _group_same_tx_mixed(group):
        return False
    positions = [tx_positions.get(_lower(row.get('transactionHash')))
                 for row in group]
    return all(position is not None for position in positions)


def _ordered_group_indices(
    group: list[dict[str, Any]],
    tx_positions: dict[str, tuple[int, int]],
) -> list[int]:
    def key(index: int) -> tuple:
        row = group[index]
        position = tx_positions.get(_lower(row.get('transactionHash')))
        return (
            position if position is not None else (10**30, 10**30),
            _lower(row.get('transactionHash')),
            str(row.get('type') or ''),
        )
    return sorted(range(len(group)), key=key)


def replay_event_contexts(
    event: str,
    activity_rows: list[dict[str, Any]],
    conversions: dict[str, dict[str, Any]],
    metadata: dict[str, Any],
    signals: list[dict[str, Any]],
    *,
    opening: dict[str, dict[str, float]] | None = None,
    opening_complete: bool = True,
    tx_positions: dict[str, tuple[int, int]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Replay one event and snapshot inventory strictly before each signal.

    ``tx_positions`` maps transaction hashes to ``(block_number,
    transaction_index)``.  Different transactions in the same second are
    ordered by that position.  Multiple BUY trades and multiple REDEEM/MERGE
    rows are additive; a mixed same-transaction group without log ordering is
    rejected instead of guessed.
    """
    markets = list(metadata.get('markets') or [])
    market_id = _lower(metadata.get('negRiskMarketID'))
    if not markets or not market_id:
        raise ValueError(f'complete metadata required for {event}')
    opening = opening or {}
    tx_positions = tx_positions or {}
    state = cl.InventoryState(markets=markets, market_id=market_id)
    for cid, sides in opening.items():
        state.yes[cid] = float(sides.get('yes') or 0.0)
        state.no[cid] = float(sides.get('no') or 0.0)

    groups = _group_rows(activity_rows)
    ordered_signals = sorted(signals, key=lambda row: (
        float(row.get('signal_ts') or 0.0),
        tx_positions.get(_lower(row.get('tx')), (10**30, 10**30)),
        _lower(row.get('tx')),
        _lower(row.get('cond')),
    ))

    yes_buys: collections.Counter[str] = collections.Counter()
    no_buys: collections.Counter[str] = collections.Counter()
    sells: collections.Counter[str] = collections.Counter()
    conversion_count = 0
    merge_count = 0
    redeem_count = 0
    error: dict[str, Any] | None = None
    history_order_ambiguous = False
    group_index = 0
    applied: dict[int, set[int]] = collections.defaultdict(set)
    snapshots: list[dict[str, Any]] = []

    def apply_row(row: dict[str, Any]) -> None:
        nonlocal conversion_count, merge_count, redeem_count
        typ = str(row.get('type') or '').upper()
        conversion = None
        if typ == 'CONVERSION':
            conversion = conversions.get(_lower(row.get('transactionHash')))
        cl.apply_activity(
            state, row, event=event, market_id=market_id,
            markets=markets, conversion=conversion,
        )
        cid = _counter_key(row)
        if typ == 'TRADE':
            outcome = _lower(row.get('outcome'))
            side = str(row.get('side') or '').upper()
            if side == 'BUY' and outcome == 'yes':
                yes_buys[cid] += 1
            elif side == 'BUY' and outcome == 'no':
                no_buys[cid] += 1
            elif side == 'SELL':
                sells[cid] += 1
        elif typ == 'CONVERSION':
            conversion_count += 1
        elif typ == 'MERGE':
            merge_count += 1
        elif typ == 'REDEEM':
            redeem_count += 1

    def apply_indices(group_no: int, group: list[dict[str, Any]],
                      indices: Iterable[int]) -> bool:
        nonlocal error
        if error is not None:
            return False
        for index in indices:
            if index in applied[group_no]:
                continue
            row = group[index]
            try:
                apply_row(row)
            except cl.InventoryError as exc:
                error = {
                    'event': event,
                    'timestamp': row.get('timestamp'),
                    'type': row.get('type'),
                    'tx': row.get('transactionHash'),
                    'conditionId': row.get('conditionId'),
                    'error': str(exc),
                }
                return False
            applied[group_no].add(index)
        return True

    for signal in ordered_signals:
        signal_ts = float(signal.get('signal_ts') or 0.0)
        cid = _lower(signal.get('cond'))
        signal_tx = _lower(signal.get('tx'))
        signal_pos = tx_positions.get(signal_tx)

        while group_index < len(groups) and float(groups[group_index][0].get('timestamp') or 0.0) < signal_ts:
            group = groups[group_index]
            if error is None and not _group_order_resolved(group, tx_positions):
                history_order_ambiguous = True
                error = {
                    'event': event,
                    'timestamp': group[0].get('timestamp'),
                    'type': 'ORDER_AMBIGUOUS',
                    'tx': '',
                    'conditionId': '',
                    'error': 'mixed timestamp group lacks transaction order',
                }
            if error is None:
                apply_indices(group_index, group,
                              _ordered_group_indices(group, tx_positions))
            group_index += 1

        same_ts_prior = 0
        same_ts_future = 0
        same_ts_unknown = 0
        same_tx_other = 0
        same_tx_inventory_changing = False
        same_ts_other = 0
        if (error is None and group_index < len(groups)
                and float(groups[group_index][0].get('timestamp') or 0.0) == signal_ts):
            group = groups[group_index]
            group_resolved = _group_order_resolved(group, tx_positions)
            same_ts_rows = [row for row in group
                            if _lower(row.get('transactionHash')) != signal_tx]
            same_ts_other = len(same_ts_rows)
            same_tx_rows = [row for row in group
                            if _lower(row.get('transactionHash')) == signal_tx]
            same_tx_other = max(0, len(same_tx_rows) - 1)
            same_tx_inventory_changing = any(
                not (str(row.get('type') or '').upper() == 'TRADE'
                     and str(row.get('side') or '').upper() == 'BUY')
                for row in same_tx_rows)
            if group_resolved and signal_pos is not None:
                prior_indices = []
                for index, row in enumerate(group):
                    row_tx = _lower(row.get('transactionHash'))
                    row_pos = tx_positions.get(row_tx)
                    if row_tx == signal_tx:
                        continue
                    if row_pos is None:
                        same_ts_unknown += 1
                    elif row_pos < signal_pos:
                        same_ts_prior += 1
                        prior_indices.append(index)
                    else:
                        same_ts_future += 1
                prior_set = set(prior_indices)
                apply_indices(group_index, group,
                              [index for index in _ordered_group_indices(group, tx_positions)
                               if index in prior_set])
            else:
                same_ts_unknown = len(same_ts_rows)

        prior_yes = float(state.yes.get(cid, 0.0))
        prior_no = float(state.no.get(cid, 0.0))
        ambiguous_at_signal = bool(same_ts_unknown or same_tx_inventory_changing)
        complete_at_signal = bool(
            opening_complete and error is None and not history_order_ambiguous
            and not ambiguous_at_signal)
        if not complete_at_signal:
            if error is not None or history_order_ambiguous or not opening_complete:
                context = 'INCOMPLETE_LEDGER'
            else:
                context = 'AMBIGUOUS_AT_SIGNAL'
        elif prior_no > EPS and prior_yes > EPS:
            context = 'BOTH_SIDES'
        elif prior_no > EPS:
            context = 'PRIOR_NO_ONLY'
        elif prior_yes > EPS:
            context = 'PRIOR_YES_ONLY'
        else:
            context = 'NO_OBSERVED_INVENTORY'
        snapshots.append({
            'event': event,
            'cond': cid,
            'signal_ts': signal_ts,
            'signal_tx': signal_tx,
            'side': _lower(signal.get('side')),
            'signal_price': _finite(signal.get('signal_price')),
            'target_size': _finite(signal.get('target_size')),
            'prior_yes': prior_yes,
            'prior_no': prior_no,
            'opening_yes': float((opening.get(cid) or {}).get('yes') or 0.0),
            'opening_no': float((opening.get(cid) or {}).get('no') or 0.0),
            'prior_yes_buy_count': int(yes_buys.get(cid, 0)),
            'prior_no_buy_count': int(no_buys.get(cid, 0)),
            'prior_sell_count': int(sells.get(cid, 0)),
            'prior_conversion_count': int(conversion_count),
            'prior_merge_count': int(merge_count),
            'prior_redeem_count': int(redeem_count),
            'same_ts_other_count': same_ts_other,
            'same_ts_prior_count': same_ts_prior,
            'same_ts_future_count': same_ts_future,
            'same_ts_unknown_count': same_ts_unknown,
            'same_tx_other_count': same_tx_other,
            'same_tx_inventory_changing': bool(same_tx_inventory_changing),
            'history_order_ambiguous': bool(history_order_ambiguous),
            'ledger_error_before_signal': error is not None,
            'ledger_complete_at_signal': complete_at_signal,
            'inventory_context': context,
        })

    while group_index < len(groups) and error is None:
        group = groups[group_index]
        if not _group_order_resolved(group, tx_positions):
            history_order_ambiguous = True
            error = {
                'event': event,
                'timestamp': group[0].get('timestamp'),
                'type': 'ORDER_AMBIGUOUS',
                'tx': '',
                'conditionId': '',
                'error': 'mixed timestamp group lacks transaction order',
            }
            break
        apply_indices(group_index, group,
                      _ordered_group_indices(group, tx_positions))
        group_index += 1

    applied_count = sum(len(indices) for indices in applied.values())
    summary = {
        'event': event,
        'actions': state.actions,
        'conversionCount': state.conversion_count,
        'mergeCount': merge_count,
        'redeemCount': redeem_count,
        'error': error,
        'inventoryComplete': bool(
            opening_complete and error is None and not history_order_ambiguous),
        'historyOrderAmbiguous': bool(history_order_ambiguous),
        'rows': len(activity_rows),
        'appliedRows': applied_count,
        'unappliedRows': len(activity_rows) - applied_count,
        'balances': {
            'yes': {cid: value for cid, value in state.yes.items() if abs(value) > EPS},
            'no': {cid: value for cid, value in state.no.items() if abs(value) > EPS},
        },
    }
    return snapshots, summary


def required_chain_hashes(
    activity_rows: Iterable[dict[str, Any]],
    signals: Iterable[dict[str, Any]],
) -> list[str]:
    """Return only tx hashes whose relative order can affect inventory."""
    groups: dict[float, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in activity_rows:
        groups[float(row.get('timestamp') or 0.0)].append(row)
    signal_ts = {float(row.get('signal_ts') or 0.0) for row in signals}
    needed: set[str] = {
        _lower(row.get('tx')) for row in signals if row.get('tx')
    }
    for ts, group in groups.items():
        if ts in signal_ts or not _group_is_pure_additive(group):
            needed.update(
                _lower(row.get('transactionHash')) for row in group
                if row.get('transactionHash'))
    return sorted(needed)


def simulate_full_requests(
    signals: list[dict[str, Any]],
    outcomes: dict[str, bool],
    *,
    fee_per_share: float = 0.0,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Run the frozen Stage-T select-only simulation without subsetting depth."""
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in signals:
        by_event[str(row['event'])].append(row)
    event_results: list[dict[str, Any]] = []
    for event in sorted(by_event):
        event_results.append(tfc.simulate_event(
            event,
            by_event[event],
            [],
            outcomes,
            copy_fraction=1.0,
            extra_ticks=1.0,
            fee_per_share=float(fee_per_share),
            min_conversion_amount=0.01,
            max_slippage=0.01,
            require_precomputed_fill=False,
            merge_threshold=float('inf'),
            max_inventory_loops=0,
        ))
    summary = tfc.aggregate(event_results)
    matched = sum(row.get('book') is not None for row in signals)
    summary['requests'] = len(signals)
    summary['matched_requests'] = matched
    summary['request_coverage'] = matched / len(signals) if signals else None
    summary['select_only'] = True
    return summary, event_results, dict(by_event)


def _context_verdict(summary: dict[str, Any]) -> str:
    ci = summary.get('bootstrap_95_net')
    if (summary.get('coverage') is None or summary['coverage'] < 0.95
            or summary.get('request_coverage') is None
            or summary['request_coverage'] < 0.50
            or summary.get('fills', 0) < 100):
        return 'DATA_BLOCKED'
    if summary.get('net_worst', 0.0) <= 0:
        return 'REJECTED'
    if ci is None or ci[0] <= 0:
        return 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'
    return 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'


def attribute_by_label(
    signals: list[dict[str, Any]],
    event_results: list[dict[str, Any]],
    *,
    label_key: str,
    fee_per_share: float = 0.0,
) -> dict[str, dict[str, Any]]:
    """Attribute the full-simulation fills to descriptive labels.

    Depth is consumed by the full request list before attribution.  A context
    subset is therefore never re-simulated with depth freed by excluded rows.
    """
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in signals:
        if label_key not in row:
            raise ValueError(f'signal lacks label {label_key!r}')
        by_event[str(row['event'])].append(row)
    stats: dict[str, dict[str, Any]] = {}
    for row in signals:
        label = str(row[label_key])
        item = stats.setdefault(label, {
            'label': label,
            'requests': 0,
            'matched_requests': 0,
            'fills': 0,
            'buy_shares': 0.0,
            'buy_cost': 0.0,
            'fees': 0.0,
            'net_worst': 0.0,
            'payout': 0.0,
            'events_with_fills': set(),
            'filled_conditions': set(),
            'resolved_conditions': set(),
            'event_net': collections.defaultdict(float),
            'signal_date_net': collections.defaultdict(float),
        })
        item['requests'] += 1
        if row.get('book') is not None:
            item['matched_requests'] += 1
        item['event_net'].setdefault(str(row['event']), 0.0)
        item['signal_date_net'].setdefault(str(row.get('_signal_date') or '?'), 0.0)
    for result in event_results:
        event = str(result['event'])
        requests = by_event.get(event, [])
        for fill in result.get('fills_detail') or []:
            try:
                request_index = int(fill['request_index'])
                signal = requests[request_index]
            except (KeyError, IndexError, TypeError, ValueError):
                raise ValueError(f'fill request_index cannot be mapped for {event}')
            label = str(signal[label_key])
            item = stats[label]
            size = float(fill.get('size') or 0.0)
            price = float(fill.get('price') or 0.0)
            fee = size * float(fee_per_share)
            payout_unit = fill.get('payout_unit')
            worst_pnl = (0.0 if payout_unit is None else float(payout_unit)) * size
            worst_pnl -= size * price + fee
            item['fills'] += 1
            item['buy_shares'] += size
            item['buy_cost'] += size * price
            item['fees'] += fee
            item['net_worst'] += worst_pnl
            item['payout'] += (0.0 if payout_unit is None else float(payout_unit)) * size
            item['events_with_fills'].add(event)
            cond = _lower(fill.get('cond'))
            item['filled_conditions'].add(cond)
            if fill.get('outcome_yes') is not None:
                item['resolved_conditions'].add(cond)
            item['event_net'][event] += worst_pnl
            item['signal_date_net'][str(signal.get('_signal_date') or '?')] += worst_pnl
    out: dict[str, dict[str, Any]] = {}
    for label, item in stats.items():
        filled = len(item['filled_conditions'])
        resolved = len(item['resolved_conditions'])
        item['events'] = len(item['event_net'])
        item['events_with_fills'] = len(item['events_with_fills'])
        item['filled_conditions'] = filled
        item['resolved_conditions'] = resolved
        item['coverage'] = resolved / filled if filled else None
        item['request_coverage'] = (
            item['matched_requests'] / item['requests'] if item['requests'] else None)
        item['unit_edge'] = (
            item['net_worst'] / item['buy_shares'] if item['buy_shares'] > 0 else None)
        item['event_net'] = dict(item['event_net'])
        item['signal_date_net'] = dict(sorted(item['signal_date_net'].items()))
        positive = sorted((max(0.0, float(value))
                           for value in item['event_net'].values()), reverse=True)
        positive_total = sum(positive)
        item['top1_event_share'] = (
            positive[0] / positive_total if positive and positive_total > 0 else None)
        item['top5_event_share'] = (
            sum(positive[:5]) / positive_total if positive and positive_total > 0 else None)
        item['leave_top1_net'] = item['net_worst'] - (positive[0] if positive else 0.0)
        item['leave_top5_net'] = item['net_worst'] - sum(positive[:5])
        item['positive_events'] = sum(1 for value in item['event_net'].values() if value > 0)
        item['negative_events'] = sum(1 for value in item['event_net'].values() if value < 0)
        item['zero_events'] = sum(1 for value in item['event_net'].values() if value == 0)
        item['bootstrap_95_net'] = tfc._bootstrap_ci(item['event_net'].values())
        item['verdict'] = _context_verdict(item)
        out[label] = item
    return out


def activity_paths() -> list[Path]:
    paths = [
        OUT / 'activity_supplement_pre1730.jsonl',
        ROOT / 'data/activity_windows/2026-10-24_2130_4h.jsonl',
        OUT / 'activity_supplement_pre2200.jsonl',
        ROOT / 'data/activity_windows/2026-10-25_1000_4h.jsonl',
        ROOT / 'data/activity_windows/2026-10-25_1400_4h.jsonl',
        ROOT / 'data/activity_windows/2026-10-25_1800_4h.jsonl',
        *sorted(Path(ROOT).glob(ACTIVITY_GLOB)),
    ]
    return [path for path in paths if path.is_file()]


def _date_counts(rows: Iterable[dict[str, Any]]) -> dict[str, int]:
    import datetime as dt
    counts: collections.Counter[str] = collections.Counter()
    for row in rows:
        ts = _finite(row.get('timestamp'))
        if ts is not None:
            counts[dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat()] += 1
    return dict(sorted(counts.items()))


def build_metadata_audit(
    signal_metadata: dict[str, dict[str, Any]],
    gamma_metadata: dict[str, dict[str, Any]],
    activity_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    missing = sorted(set(signal_metadata) - set(gamma_metadata))
    invalid = []
    for event in sorted(set(signal_metadata) & set(gamma_metadata)):
        try:
            validate_metadata(event, gamma_metadata[event])
        except Exception as exc:
            invalid.append({'event': event, 'error': str(exc)})
    stage_condition_missing = []
    stage_idx_mismatch = []
    gamma_extra = 0
    for event in sorted(set(signal_metadata) & set(gamma_metadata)):
        stage = {int(m['idx']): _lower(m['conditionId'])
                 for m in signal_metadata[event]['markets']}
        gamma = {int(m['idx']): _lower(m['conditionId'])
                 for m in gamma_metadata[event]['markets']}
        for idx, cid in stage.items():
            if cid not in set(gamma.values()):
                stage_condition_missing.append({
                    'event': event, 'idx': idx, 'conditionId': cid})
            elif gamma.get(idx) != cid:
                stage_idx_mismatch.append({
                    'event': event, 'idx': idx,
                    'stage_conditionId': cid,
                    'gamma_conditionId': gamma.get(idx),
                })
        gamma_extra += len(set(gamma.values()) - set(stage.values()))
    nonconversion_missing = []
    conversion_mismatch = []
    wallet_mismatch = []
    for row in activity_rows:
        event = str(row.get('eventSlug') or row.get('event') or '')
        typ = str(row.get('type') or '').upper()
        cid = _lower(row.get('conditionId'))
        if _lower(row.get('proxyWallet')) != TARGET:
            wallet_mismatch.append({
                'event': event, 'timestamp': row.get('timestamp'),
                'type': typ, 'proxyWallet': row.get('proxyWallet')})
        meta = gamma_metadata.get(event)
        if not meta:
            continue
        if typ == 'CONVERSION':
            expected = _lower(meta.get('negRiskMarketID'))
            if cid != expected:
                conversion_mismatch.append({
                    'event': event, 'timestamp': row.get('timestamp'),
                    'conditionId': cid, 'expectedMarketId': expected,
                    'tx': row.get('transactionHash')})
        elif cid:
            gamma_conditions = {_lower(m['conditionId']) for m in meta['markets']}
            if cid not in gamma_conditions:
                nonconversion_missing.append({
                    'event': event, 'timestamp': row.get('timestamp'),
                    'type': typ, 'conditionId': cid,
                    'tx': row.get('transactionHash')})
    return {
        'signal_events': len(signal_metadata),
        'gamma_events': len(gamma_metadata),
        'missing_gamma_events': missing,
        'invalid_gamma_events': invalid,
        'stage_condition_missing_from_gamma': stage_condition_missing,
        'stage_idx_mismatch': stage_idx_mismatch,
        'stage_idx_drift_count': len(stage_idx_mismatch),
        'stage_idx_drift_sample': stage_idx_mismatch[:20],
        'gamma_extra_condition_count': gamma_extra,
        'activity_rows': len(activity_rows),
        'activity_type_counts': dict(collections.Counter(
            str(row.get('type') or '').upper() for row in activity_rows)),
        'activity_date_counts': _date_counts(activity_rows),
        'wallet_mismatch_count': len(wallet_mismatch),
        'wallet_mismatch_sample': wallet_mismatch[:20],
        'nonconversion_condition_missing_count': len(nonconversion_missing),
        'nonconversion_condition_missing_sample': nonconversion_missing[:20],
        'conversion_marketid_mismatch_count': len(conversion_mismatch),
        'conversion_marketid_mismatch_sample': conversion_mismatch[:20],
        'all_checks_pass': not (
            missing or invalid or stage_condition_missing
            or wallet_mismatch or nonconversion_missing or conversion_mismatch),
    }


def build_opening_audit(
    target_open_path: str | Path,
    signal_metadata: dict[str, dict[str, Any]],
    opening_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    import datetime as dt
    path = Path(target_open_path)
    stat = path.stat()
    rows = _load_jsonl(path)
    assets = [str(row.get('asset') or '') for row in rows]
    sizes = [_finite(row.get('size')) for row in rows]
    wallets = {_lower(row.get('proxyWallet')) for row in rows}
    conditions = {_lower(m['conditionId']) for meta in signal_metadata.values()
                  for m in meta['markets']}
    events = set(signal_metadata)
    signal_condition_rows = [row for row in rows
                             if _lower(row.get('conditionId')) in conditions]
    signal_event_rows = [row for row in rows
                         if str(row.get('eventSlug') or '') in events]
    return {
        'path': str(path),
        'mtime_epoch': int(stat.st_mtime),
        'mtime_utc': dt.datetime.fromtimestamp(stat.st_mtime, dt.timezone.utc).isoformat(),
        'rows': len(rows),
        'unique_assets': len(set(assets)),
        'duplicate_asset_rows': len(assets) - len(set(assets)),
        'wallets': sorted(wallets),
        'negative_size_rows': sum(1 for size in sizes if size is not None and size < 0),
        'bad_size_rows': sum(1 for size in sizes if size is None),
        'signal_conditions': len(conditions),
        'signal_opening_rows': len(signal_condition_rows),
        'signal_event_opening_rows': len(signal_event_rows),
        'opening_rows_used_for_signal_conditions': len(opening_rows),
        'sha256': _sha256(path),
        'all_checks_pass': (
            len(rows) == 21998
            and len(set(assets)) == len(rows)
            and wallets == {TARGET}
            and all(size is not None and size >= 0 for size in sizes)
        ),
    }


def build_conversion_audit(
    conversion_rows: list[dict[str, Any]],
    decoded: list[dict[str, Any]],
    gamma_metadata: dict[str, dict[str, Any]],
    missing_tx: list[str],
) -> dict[str, Any]:
    bad_market = []
    bad_bits = []
    bad_metadata = []
    bad_cash = []
    for row in decoded:
        event = str(row.get('event') or '')
        meta = gamma_metadata.get(event) or {}
        expected = _lower(meta.get('negRiskMarketID'))
        observed = _lower(row.get('marketId'))
        if expected != observed:
            bad_market.append({'event': event, 'tx': row.get('tx'),
                               'expected': expected, 'observed': observed})
        idx = {int(m['idx']) for m in meta.get('markets', [])}
        if not set(int(bit) for bit in row.get('bits') or []) <= idx:
            bad_bits.append({'event': event, 'tx': row.get('tx'),
                             'bits': row.get('bits'), 'indices': sorted(idx)})
        if not (row.get('metadataComplete') and row.get('labelsComplete')):
            bad_metadata.append({'event': event, 'tx': row.get('tx')})
        expected_cash = (int(row.get('popcount') or 0) - 1) * float(row.get('amount') or 0.0)
        if abs(float(row.get('cash') or 0.0) - expected_cash) > 1e-9:
            bad_cash.append({'event': event, 'tx': row.get('tx'),
                             'cash': row.get('cash'), 'expected': expected_cash})
    return {
        'conversion_rows': len(conversion_rows),
        'unique_conversion_tx': len({_lower(row.get('transactionHash')) for row in conversion_rows}),
        'decoded_rows': len(decoded),
        'unique_decoded_tx': len({_lower(row.get('tx')) for row in decoded}),
        'missing_tx_count': len(missing_tx),
        'missing_tx_sample': missing_tx[:20],
        'popcount_counts': dict(collections.Counter(
            int(row.get('popcount') or 0) for row in decoded)),
        'true_cash': sum(float(row.get('cash') or 0.0) for row in decoded),
        'api_usdc': sum(float(row.get('api_usdc') or 0.0) for row in decoded),
        'bad_market_count': len(bad_market),
        'bad_market_sample': bad_market[:20],
        'bad_bits_count': len(bad_bits),
        'bad_bits_sample': bad_bits[:20],
        'bad_metadata_count': len(bad_metadata),
        'bad_metadata_sample': bad_metadata[:20],
        'bad_cash_count': len(bad_cash),
        'bad_cash_sample': bad_cash[:20],
        'all_checks_pass': (
            len(decoded) == len(conversion_rows)
            and len({_lower(row.get('tx')) for row in decoded}) == len(decoded)
            and not missing_tx and not bad_market and not bad_bits
            and not bad_metadata and not bad_cash
        ),
    }


def prepare(*, workers: int = 8, retries: int = 3) -> dict[str, Any]:
    import time
    OUT.mkdir(parents=True, exist_ok=True)
    signals = load_signals(STAGE_T / 'selected_signals.jsonl')
    stage_meta = metadata_from_signals(signals)
    events = set(stage_meta)
    print(f'signal events: {len(events)}', flush=True)
    gamma, errors = fetch_event_metadata(
        events, OUT / 'metadata_cache', workers=workers, retries=retries)
    if errors:
        print(f'metadata retry for {len(errors)} events', flush=True)
        retry_events = [row['event'] for row in errors]
        more, errors = fetch_event_metadata(
            retry_events, OUT / 'metadata_cache', workers=max(1, min(4, workers)),
            retries=max(2, retries))
        gamma.update(more)
    if errors:
        _write_json(OUT / 'METADATA_ERRORS.json', errors)
        raise RuntimeError(f'metadata fetch incomplete: {len(errors)} events')
    _write_json(OUT / 'EVENT_METADATA.json', gamma)

    paths = activity_paths()
    if not paths:
        raise RuntimeError('no activity paths found')
    activity = load_activity_for_events(paths, events)
    opening, opening_rows = load_opening_positions(
        TARGET_OPEN,
        {_lower(m['conditionId']) for meta in gamma.values() for m in meta['markets']},
    )
    opening_audit = build_opening_audit(TARGET_OPEN, gamma, opening_rows)
    metadata_audit = build_metadata_audit(stage_meta, gamma, activity)
    conversion_rows = load_conversion_rows_for_events(
        paths, events, start_ts=int(opening_audit['mtime_epoch']), end_ts=END_TS)
    conversion_hashes = sorted({_lower(row.get('transactionHash')) for row in conversion_rows})
    print(f'activity rows: {len(activity)}; conversion rows: {len(conversion_rows)}', flush=True)
    _write_json(OUT / 'METADATA_AUDIT.json', metadata_audit)
    _write_json(OUT / 'ACTIVITY_AUDIT.json', {
        **metadata_audit,
        'activity_paths': [str(path) for path in paths],
        'opening_snapshot_epoch': int(opening_audit['mtime_epoch']),
        'opening_snapshot_utc': opening_audit['mtime_utc'],
    })
    _write_json(OUT / 'OPENING_INVENTORY_AUDIT.json', opening_audit)

    txs: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for attempt in range(3):
        txs, missing = tc.capture_tx_inputs(
            conversion_hashes,
            raw_output=str(OUT / 'TX_INPUTS.jsonl'),
            chunk=40,
            retries=max(2, retries),
        )
        print(f'tx attempt {attempt + 1}: {len(txs)}/{len(conversion_hashes)}; '
              f'missing={len(missing)}', flush=True)
        if not missing:
            break
        time.sleep(min(10, 2 ** attempt))
    decoded = tc.decode_conversion_rows(conversion_rows, txs, gamma)
    conversion_audit = build_conversion_audit(
        conversion_rows, decoded, gamma, missing)
    _write_json(OUT / 'TX_CAPTURE.json', {
        'requested': len(conversion_hashes),
        'available': len(txs),
        'missing': missing,
        'raw_output': str(OUT / 'TX_INPUTS.jsonl'),
    })

    required_hashes = required_chain_hashes(activity, signals)
    positions: dict[str, tuple[int, int]] = {}
    missing_positions: list[str] = []
    for attempt in range(3):
        positions, missing_positions = capture_tx_positions(
            required_hashes,
            raw_output=OUT / 'TX_POSITIONS.jsonl',
            seed_paths=[OUT / 'TX_INPUTS.jsonl'],
            chunk=40,
            retries=max(2, retries),
        )
        print(f'tx-position attempt {attempt + 1}: {len(positions)}/{len(required_hashes)}; '
              f'missing={len(missing_positions)}', flush=True)
        if not missing_positions:
            break
        time.sleep(min(10, 2 ** attempt))
    _write_jsonl(OUT / 'TX_POSITIONS.jsonl', [
        {'hash': tx, 'blockNumber': block, 'transactionIndex': index}
        for tx, (block, index) in sorted(positions.items())
    ])
    _write_json(OUT / 'TX_POSITION_AUDIT.json', {
        'required_hashes': len(required_hashes),
        'available_positions': len(positions),
        'missing_count': len(missing_positions),
        'missing_sample': missing_positions[:20],
        'raw_output': str(OUT / 'TX_POSITIONS.jsonl'),
        'all_checks_pass': not missing_positions,
    })
    _write_json(OUT / 'CONVERSION_AUDIT.json', conversion_audit)
    _write_jsonl(OUT / 'CONVERSIONS.jsonl', decoded)
    source_audit = {
        'selected_signals': str(STAGE_T / 'selected_signals.jsonl'),
        'selected_signals_sha256': _sha256(STAGE_T / 'selected_signals.jsonl'),
        'outcomes_union': str(STAGE_T / 'outcomes_union.json'),
        'outcomes_union_sha256': _sha256(STAGE_T / 'outcomes_union.json'),
        'target_open': str(TARGET_OPEN),
        'target_open_sha256': _sha256(TARGET_OPEN),
        'activity_paths': [
            {'path': str(path), 'sha256': _sha256(path),
             'rows': sum(1 for _ in path.open(encoding='utf-8'))}
            for path in paths
        ],
        'conversion_rows': len(conversion_rows),
        'decoded_rows': len(decoded),
    }
    _write_json(OUT / 'SOURCE_AUDIT.json', source_audit)
    summary = {
        'kind': 'target_stage_u_inventory_prepare',
        'status': 'RESEARCH_ONLY',
        'production': 'NO-GO',
        'signal_events': len(events),
        'activity_rows': len(activity),
        'conversion_rows': len(conversion_rows),
        'decoded_rows': len(decoded),
        'missing_tx': len(missing),
        'required_chain_hashes': len(required_hashes),
        'missing_chain_positions': len(missing_positions),
        'opening_snapshot_utc': opening_audit['mtime_utc'],
        'metadata_all_checks_pass': metadata_audit['all_checks_pass'],
        'conversion_all_checks_pass': conversion_audit['all_checks_pass'],
        'opening_all_checks_pass': opening_audit['all_checks_pass'],
    }
    _write_json(OUT / 'PREPARE_SUMMARY.json', summary)
    if not (metadata_audit['all_checks_pass'] and conversion_audit['all_checks_pass']
            and opening_audit['all_checks_pass']):
        raise RuntimeError('Stage U prepare audit failed')
    if missing_positions:
        raise RuntimeError('Stage U transaction-position capture incomplete')
    print(json.dumps(summary, indent=2, sort_keys=True))
    return summary


def _compact_stats(stats: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    keys = (
        'requests', 'matched_requests', 'request_coverage', 'fills',
        'events', 'events_with_fills', 'buy_shares', 'buy_cost', 'fees',
        'payout', 'net_worst', 'unit_edge', 'coverage', 'bootstrap_95_net',
        'verdict', 'top1_event_share', 'top5_event_share',
        'leave_top1_net', 'leave_top5_net', 'positive_events',
        'negative_events', 'zero_events', 'signal_date_net',
    )
    return {label: {key: row.get(key) for key in keys} for label, row in stats.items()}


def _compare_summary(actual: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
    keys = (
        'requests', 'matched_requests', 'request_coverage', 'fills',
        'events', 'events_with_fills', 'fill_events', 'buy_cost',
        'buy_shares', 'net_worst', 'net_best', 'unit_edge', 'coverage',
        'bootstrap_95_net',
    )
    differences = []
    for key in keys:
        left = actual.get(key)
        right = expected.get(key)
        if isinstance(left, list) and isinstance(right, list):
            equal = len(left) == len(right) and all(
                abs(float(a) - float(b)) <= 1e-9 for a, b in zip(left, right))
        elif isinstance(left, (int, float)) and isinstance(right, (int, float)):
            equal = abs(float(left) - float(right)) <= 1e-9
        else:
            equal = left == right
        if not equal:
            differences.append({'field': key, 'actual': left, 'expected': right})
    return {'matches': not differences, 'differences': differences, 'fields': list(keys)}


def build_context_signals(
    signals: list[dict[str, Any]],
    activity_rows: list[dict[str, Any]],
    conversions: dict[str, dict[str, Any]],
    metadata: dict[str, dict[str, Any]],
    opening: dict[str, dict[str, float]],
    *,
    opening_complete: bool,
    tx_positions: dict[str, tuple[int, int]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    sig_by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in activity_rows:
        event = str(row.get('eventSlug') or row.get('event') or '')
        if event in metadata:
            by_event[event].append(row)
    for row in signals:
        sig_by_event[str(row['event'])].append(row)

    snapshots: dict[tuple[str, str, str], dict[str, Any]] = {}
    ledger_events: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for event in sorted(metadata):
        event_snapshots, summary = replay_event_contexts(
            event,
            by_event.get(event, []),
            conversions,
            metadata[event],
            sig_by_event.get(event, []),
            opening=opening,
            opening_complete=opening_complete,
            tx_positions=tx_positions,
        )
        ledger_events.append(summary)
        if summary.get('error'):
            errors.append(summary['error'])
        for snapshot in event_snapshots:
            key = (event, _lower(snapshot['signal_tx']), _lower(snapshot['cond']))
            if key in snapshots:
                raise ValueError(f'duplicate inventory snapshot: {key}')
            snapshots[key] = snapshot

    annotated: list[dict[str, Any]] = []
    for signal in signals:
        key = (str(signal['event']), _lower(signal.get('tx')),
               _lower(signal.get('cond')))
        snapshot = snapshots.get(key)
        if snapshot is None:
            raise ValueError(f'missing inventory snapshot: {key}')
        row = dict(signal)
        for field, value in snapshot.items():
            if field not in {'event', 'cond', 'signal_tx', 'signal_ts',
                             'side', 'signal_price', 'target_size'}:
                row[field] = value
        row['prior_buy_context'] = (
            'BOTH_PRIOR_BUYS'
            if row['prior_no_buy_count'] > 0 and row['prior_yes_buy_count'] > 0
            else 'PRIOR_NO_BUY'
            if row['prior_no_buy_count'] > 0
            else 'PRIOR_YES_BUY'
            if row['prior_yes_buy_count'] > 0
            else 'NO_PRIOR_BUY'
        )
        row['prior_conversion_context'] = (
            'PRIOR_CONVERSION'
            if row['prior_conversion_count'] > 0 else 'NO_PRIOR_CONVERSION')
        row['prior_merge_context'] = (
            'PRIOR_MERGE' if row['prior_merge_count'] > 0 else 'NO_PRIOR_MERGE')
        annotated.append(row)
    return annotated, ledger_events, errors


def analyze() -> dict[str, Any]:
    OUT.mkdir(parents=True, exist_ok=True)
    signals = load_signals(STAGE_T / 'selected_signals.jsonl')
    metadata = json.loads((OUT / 'EVENT_METADATA.json').read_text(encoding='utf-8'))
    conversions = {
        _lower(row.get('tx')): row
        for row in _load_jsonl(OUT / 'CONVERSIONS.jsonl')
    }
    opening_audit = json.loads((OUT / 'OPENING_INVENTORY_AUDIT.json').read_text(encoding='utf-8'))
    opening, _ = load_opening_positions(
        TARGET_OPEN,
        {_lower(m['conditionId']) for meta in metadata.values() for m in meta['markets']},
    )
    opening_complete = bool(opening_audit.get('all_checks_pass'))
    activity = load_activity_for_events(
        activity_paths(), set(metadata),
        start_ts=int(opening_audit['mtime_epoch']), end_ts=END_TS)
    tx_positions = {
        _lower(row.get('hash')): (
            int(row['blockNumber']), int(row['transactionIndex']))
        for row in _load_jsonl(OUT / 'TX_POSITIONS.jsonl')
    }
    annotated, ledger_events, ledger_errors = build_context_signals(
        signals, activity, conversions, metadata, opening,
        opening_complete=opening_complete, tx_positions=tx_positions,
    )
    _write_jsonl(OUT / 'SIGNALS_WITH_INVENTORY.jsonl', annotated)
    _write_jsonl(OUT / 'LEDGER_EVENTS.jsonl', ledger_events)
    _write_json(OUT / 'LEDGER_ERRORS.json', ledger_errors)

    outcomes = tfc.load_outcomes(STAGE_T / 'outcomes_union.json')
    stage_t = json.loads((STAGE_T / 'result.json').read_text(encoding='utf-8'))
    expected_primary = stage_t['primary']['summary']
    fee_values = (0.0, 0.005, 0.01)
    fee_results: dict[str, dict[str, Any]] = {}
    detailed_context = None
    detailed_prior = None
    detailed_conversion = None
    full_reproduction = None
    for fee in fee_values:
        full, event_results, by_event = simulate_full_requests(
            annotated, outcomes, fee_per_share=fee)
        context_stats = attribute_by_label(
            annotated, event_results, label_key='inventory_context',
            fee_per_share=fee)
        prior_stats = attribute_by_label(
            annotated, event_results, label_key='prior_buy_context',
            fee_per_share=fee)
        conversion_stats = attribute_by_label(
            annotated, event_results, label_key='prior_conversion_context',
            fee_per_share=fee)
        label = f'{fee:.4f}'
        fee_results[label] = {
            'full': full,
            'inventory_context': _compact_stats(context_stats),
            'prior_buy_context': _compact_stats(prior_stats),
            'prior_conversion_context': _compact_stats(conversion_stats),
        }
        if fee == 0.0:
            detailed_context = context_stats
            detailed_prior = prior_stats
            detailed_conversion = conversion_stats
            full_reproduction = _compare_summary(full, expected_primary)
    assert detailed_context is not None and detailed_prior is not None
    assert detailed_conversion is not None and full_reproduction is not None

    context_counts = dict(collections.Counter(
        row['inventory_context'] for row in annotated))
    prior_buy_counts = dict(collections.Counter(
        row['prior_buy_context'] for row in annotated))
    conversion_counts = dict(collections.Counter(
        row['prior_conversion_context'] for row in annotated))
    ledger_summary = {
        'events': len(ledger_events),
        'inventoryCompleteEvents': sum(bool(row.get('inventoryComplete')) for row in ledger_events),
        'historyOrderAmbiguousEvents': sum(bool(row.get('historyOrderAmbiguous')) for row in ledger_events),
        'errors': len(ledger_errors),
        'actions': sum(int(row.get('actions') or 0) for row in ledger_events),
        'conversionCount': sum(int(row.get('conversionCount') or 0) for row in ledger_events),
        'mergeCount': sum(int(row.get('mergeCount') or 0) for row in ledger_events),
        'redeemCount': sum(int(row.get('redeemCount') or 0) for row in ledger_events),
        'rows': sum(int(row.get('rows') or 0) for row in ledger_events),
        'appliedRows': sum(int(row.get('appliedRows') or 0) for row in ledger_events),
        'unappliedRows': sum(int(row.get('unappliedRows') or 0) for row in ledger_events),
    }
    signal_audit = {
        'signals': len(signals),
        'annotated': len(annotated),
        'unique_keys': len({(row['event'], _lower(row.get('tx')), _lower(row['cond']))
                            for row in annotated}),
        'ledgerIncompleteSignals': sum(not bool(row.get('ledger_complete_at_signal'))
                                       for row in annotated),
        'historyAmbiguousSignals': sum(bool(row.get('history_order_ambiguous'))
                                       for row in annotated),
        'errorBeforeSignal': sum(bool(row.get('ledger_error_before_signal'))
                                 for row in annotated),
        'sameTsUnknownSignals': sum(int(row.get('same_ts_unknown_count') or 0) > 0
                                    for row in annotated),
        'contexts': context_counts,
        'priorBuyContexts': prior_buy_counts,
        'priorConversionContexts': conversion_counts,
    }

    def sum_checks(stats: dict[str, dict[str, Any]], full: dict[str, Any]) -> dict[str, Any]:
        return {
            'net': sum(float(row.get('net_worst') or 0.0) for row in stats.values()),
            'full_net': float(full.get('net_worst') or 0.0),
            'net_matches': abs(sum(float(row.get('net_worst') or 0.0)
                                   for row in stats.values())
                               - float(full.get('net_worst') or 0.0)) <= 1e-8,
            'fills': sum(int(row.get('fills') or 0) for row in stats.values()),
            'full_fills': int(full.get('fills') or 0),
            'fills_match': sum(int(row.get('fills') or 0) for row in stats.values()) == int(full.get('fills') or 0),
            'shares': sum(float(row.get('buy_shares') or 0.0) for row in stats.values()),
            'full_shares': float(full.get('buy_shares') or 0.0),
            'shares_match': abs(sum(float(row.get('buy_shares') or 0.0)
                                    for row in stats.values())
                                - float(full.get('buy_shares') or 0.0)) <= 1e-8,
        }

    fee_checks = {}
    for fee, result in fee_results.items():
        fee_checks[fee] = {
            'inventory_context': sum_checks(
                detailed_context if fee == '0.0000' else
                {k: {**v, 'net_worst': v.get('net_worst'), 'buy_shares': v.get('buy_shares')}
                 for k, v in result['inventory_context'].items()},
                result['full']),
        }
    # Recompute exact fee-0 checks from detailed stats; fee-stress checks use
    # the compact stats, which retain net/fills/shares.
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

    metadata_audit = json.loads((OUT / 'METADATA_AUDIT.json').read_text(encoding='utf-8'))
    conversion_audit = json.loads((OUT / 'CONVERSION_AUDIT.json').read_text(encoding='utf-8'))
    position_audit = json.loads((OUT / 'TX_POSITION_AUDIT.json').read_text(encoding='utf-8'))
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
        'metadata_audit': metadata_audit.get('all_checks_pass') is True,
        'conversion_audit': conversion_audit.get('all_checks_pass') is True,
        'tx_position_audit': position_audit.get('all_checks_pass') is True,
        'opening_snapshot': opening_audit.get('all_checks_pass') is True,
        'opening_zero_for_signal_conditions': (
            int(opening_audit.get('signal_opening_rows') or 0) == 0),
        'select_only_copy': (
            float(fee_results['0.0000']['full'].get('conversion_count') or 0) == 0
            and float(fee_results['0.0000']['full'].get('merge_shares') or 0) == 0),
        'no_new_gate': True,
        'production': 'NO-GO',
    }
    checks['all_checks_pass'] = bool(
        checks['full_reproduction']['matches']
        and checks['all_fee_checks_pass']
        and checks['ledger_complete']
        and checks['all_signals_classified']
        and checks['metadata_audit']
        and checks['conversion_audit']
        and checks['tx_position_audit']
        and checks['opening_snapshot']
        and checks['opening_zero_for_signal_conditions']
        and checks['select_only_copy']
        and checks['no_new_gate']
    )
    _write_json(OUT / 'AUDIT.json', checks)

    result = {
        'kind': 'target_stage_u_inventory_context',
        'status': 'EXPLORATORY_DESCRIPTIVE_CONTEXT',
        'production': 'NO-GO',
        'sample': {
            'signal_start': '2026-10-27',
            'signal_end': '2026-11-03',
            'signals': len(signals),
            'events': len(metadata),
            'activity_start_utc': opening_audit['mtime_utc'],
            'activity_end_utc': '2026-11-04T00:00:00Z',
            'opening_snapshot': opening_audit,
            'activity_rows': len(activity),
            'conversion_rows': len(conversions),
            'tx_positions': len(tx_positions),
        },
        'ledger_summary': ledger_summary,
        'signal_audit': signal_audit,
        'full_reproduction': full_reproduction,
        'inventory_context': detailed_context,
        'prior_buy_context': detailed_prior,
        'prior_conversion_context': detailed_conversion,
        'fee_stress': fee_results,
        'checks': checks,
        'limitations': [
            'Inventory context is descriptive; no production gate was added.',
            'The open snapshot is the last complete 21,998-row snapshot at 2026-10-24T15:59:04Z; the two activity gaps after that snapshot were captured separately.',
            'Gamma metadata is authoritative for conversion bits; Stage-T market idx values show 258 drift rows and are not used for conversion decoding.',
            'BOTH_SIDES has 72 fills and its event-bootstrap CI crosses zero; it is not promotable.',
            'PRIOR_YES_ONLY is the largest positive contributor but its CI crosses zero.',
            'Production remains NO-GO.',
        ],
    }
    _write_json(OUT / 'RESULT.json', result)
    _write_json(OUT / 'INVENTORY_CONTEXT.json', {
        'kind': result['kind'],
        'status': result['status'],
        'production': result['production'],
        'ledger_summary': ledger_summary,
        'signal_audit': signal_audit,
        'full_reproduction': full_reproduction,
        'inventory_context': detailed_context,
        'prior_buy_context': detailed_prior,
        'prior_conversion_context': detailed_conversion,
        'fee_stress': fee_results,
        'checks': checks,
        'limitations': result['limitations'],
    })
    _write_protocol(OUT, opening_audit, metadata_audit, conversion_audit, position_audit)
    _write_readme(OUT, result)
    print(json.dumps({
        'signals': len(signals),
        'events': len(metadata),
        'contexts': context_counts,
        'prior_buy_contexts': prior_buy_counts,
        'full_reproduction': full_reproduction,
        'checks': checks,
    }, indent=2, sort_keys=True))
    return result


def _fmt_money(value: Any) -> str:
    try:
        return f'{float(value):+.2f}'
    except (TypeError, ValueError):
        return 'n/a'


def _fmt_unit(value: Any) -> str:
    try:
        return f'{float(value) * 100:+.2f}c'
    except (TypeError, ValueError):
        return 'n/a'


def _fmt_pct(value: Any) -> str:
    try:
        return f'{float(value):.1%}'
    except (TypeError, ValueError):
        return 'n/a'


def _fmt_ci(value: Any) -> str:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return 'n/a'
    return f'[{float(value[0]):+.2f}, {float(value[1]):+.2f}]'


def _context_table(stats: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        '| context | requests | fills | shares | net | unit | coverage | CI95 net | top5 share | leave-top5 | verdict |',
        '|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|',
    ]
    for label, row in sorted(stats.items(), key=lambda item: -float(item[1].get('net_worst') or 0)):
        lines.append(
            f"| {label} | {row.get('requests', 0)} | {row.get('fills', 0)} | "
            f"{float(row.get('buy_shares') or 0):.2f} | "
            f"{_fmt_money(row.get('net_worst'))} | "
            f"{_fmt_unit(row.get('unit_edge'))} | "
            f"{_fmt_pct(row.get('coverage'))} | "
            f"{_fmt_ci(row.get('bootstrap_95_net'))} | "
            f"{_fmt_pct(row.get('top5_event_share'))} | "
            f"{_fmt_money(row.get('leave_top5_net'))} | "
            f"{row.get('verdict', 'n/a')} |")
    return lines


def _write_protocol(
    out: Path,
    opening_audit: dict[str, Any],
    metadata_audit: dict[str, Any],
    conversion_audit: dict[str, Any],
    position_audit: dict[str, Any],
) -> None:
    lines = [
        '# Stage U — causal target inventory context',
        '',
        '## Question',
        '',
        'Given the frozen Stage-T cheap-YES copy signals, was the target buying a',
        'first leg, adding to an existing YES position, or completing against NO',
        'inventory at the signal timestamp?',
        '',
        '## Frozen inputs',
        '',
        f'- Stage-T signals: `{STAGE_T / "selected_signals.jsonl"}`',
        f'- SHA-256: `{_sha256(STAGE_T / "selected_signals.jsonl")}`',
        f'- Outcomes: `{STAGE_T / "outcomes_union.json"}`',
        f'- SHA-256: `{_sha256(STAGE_T / "outcomes_union.json")}`',
        f'- Opening snapshot: `{TARGET_OPEN}`',
        f'- Opening snapshot SHA-256: `{opening_audit["sha256"]}`',
        f'- Opening snapshot UTC: `{opening_audit["mtime_utc"]}`',
        f'- Activity rows used: **{metadata_audit["activity_rows"]}**',
        f'- Gamma events: **{metadata_audit["gamma_events"]}**',
        f'- Decoded conversions: **{conversion_audit["decoded_rows"]}**',
        f'- Transaction positions: **{position_audit["available_positions"]}**',
        '',
        '## Context definition',
        '',
        'A signal is evaluated with target activity strictly before its',
        '`signal_ts`. Same-second transactions are ordered by',
        '`(blockNumber, transactionIndex)` when the order can affect inventory.',
        'Pure BUY groups and pure REDEEM/MERGE groups are additive. Mixed groups',
        'without chain ordering are marked incomplete, never guessed from hash.',
        '',
        '- `NO_OBSERVED_INVENTORY`: complete ledger, zero YES and zero NO shares',
        '  in the signal condition before the signal.',
        '- `PRIOR_YES_ONLY`: only YES inventory existed.',
        '- `PRIOR_NO_ONLY`: only NO inventory existed; this is the completion-leg',
        '  candidate.',
        '- `BOTH_SIDES`: both YES and NO inventory existed.',
        '- `AMBIGUOUS_AT_SIGNAL`: the signal-second inventory cannot be ordered.',
        '- `INCOMPLETE_LEDGER`: a prior action could not be applied or ordered.',
        '',
        'Opening inventory comes from the last complete 21,998-row open snapshot.',
        'It contains zero rows for all 4,202 conditions in the 382 signal events.',
        'The 15:59:04Z snapshot boundary and the two missing 10/24 activity gaps',
        'were explicitly captured and checked.',
        '',
        '## Copy PnL attribution',
        '',
        'The copy simulation is exactly the frozen Stage-T select-only simulation:',
        'all 2,108 requests are simulated together, so displayed depth is shared',
        'before any context label is applied. Context subsets are never re-simulated',
        'with depth freed by excluded requests. Per-fill PnL is then attributed by',
        'the fill’s original `request_index`.',
        '',
        'No strategy parameter, threshold, fee, fill model, or gate was changed.',
        'Production remains **NO-GO**.',
    ]
    (out / 'PROTOCOL.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _write_readme(out: Path, result: dict[str, Any]) -> None:
    context = result['inventory_context']
    prior = result['prior_buy_context']
    conversion = result['prior_conversion_context']
    fee_stress = result['fee_stress']
    lines = [
        '# Target Stage U — causal inventory context',
        '',
        '- **Status:** exploratory descriptive context; no new production gate.',
        '- **Production:** **NO-GO**.',
        '- **Signals:** 2,108; **events:** 382; **signal window:** 2026-10-27..11-03.',
        '- **Opening snapshot:** last complete 21,998-row snapshot at',
        f"  `{result['sample']['activity_start_utc']}`.",
        '- **Copy simulation:** frozen Stage-T select-only requests, all 2,108',
        '  simulated together; context PnL is attributed after fills.',
        '',
        '## Why this study',
        '',
        'The earlier lower-bound check only asked whether a prior same/opposite',
        'BUY existed. This study reconstructs token balances from the complete',
        'open snapshot plus activity, decodes every conversion calldata, and orders',
        'same-second transactions by chain position.',
        '',
        '## Full-sample reproduction',
        '',
        f"- full reproduction matches Stage-T: **{result['full_reproduction']['matches']}**",
        f"- requests: **{result['fee_stress']['0.0000']['full']['requests']}**",
        f"- fills: **{result['fee_stress']['0.0000']['full']['fills']}**",
        f"- shares: **{result['fee_stress']['0.0000']['full']['buy_shares']:.6f}**",
        f"- net: **{_fmt_money(result['fee_stress']['0.0000']['full']['net_worst'])}**",
        f"- unit: **{_fmt_unit(result['fee_stress']['0.0000']['full']['unit_edge'])}**",
        f"- coverage: **{_fmt_pct(result['fee_stress']['0.0000']['full']['coverage'])}**",
        f"- CI95 net: **{_fmt_ci(result['fee_stress']['0.0000']['full']['bootstrap_95_net'])}**",
        '',
        '## Inventory context (fee=0)',
        '',
        *_context_table(context),
        '',
        'The largest positive contributor is **PRIOR_YES_ONLY** (adding to an',
        'existing YES position), not the completion leg. **BOTH_SIDES** has the',
        'highest unit edge and 100% coverage but only 72 fills and a CI crossing',
        'zero. **PRIOR_NO_ONLY** is small and its coverage is below 95%.',
        '',
        'Concentration by event:',
        '',
        '- `PRIOR_YES_ONLY`: 12 positive / 112 negative events; top1 20.2%,',
        '  leave-top1 +$121.30, leave-top5 -$77.81.',
        '- `BOTH_SIDES`: 4 positive / 28 negative events; top1 60.3%,',
        '  leave-top1 +$14.85, leave-top5 -$40.23.',
        '- `PRIOR_NO_ONLY`: 3 positive / 15 negative events; top1 61.7%,',
        '  leave-top1 -$5.81.',
        '- `NO_OBSERVED_INVENTORY`: 3 positive / 18 negative events; top1 33.9%,',
        '  leave-top1 -$0.83.',
        '',
        '## Prior observed BUY context (lower-bound cross-check)',
        '',
        *_context_table(prior),
        '',
        'The prior-buy view confirms the direction: the result is not purely a',
        'completion-leg artifact. It does not replace the token-balance ledger.',
        '',
        '## Conversion context',
        '',
        *_context_table(conversion),
        '',
        '`PRIOR_CONVERSION` is broad (1,673 / 2,108 signals) and its CI is above',
        'zero, but it has 16 positive / 127 negative events, top1 18.5%,',
        'leave-top1 +$192.26 and leave-top5 -$29.46. It is not a new gate.',
        '',
        '## Fee stress (net worst, event-bootstrap CI)',
        '',
        '| context | fee 0 | fee 0.5c | fee 1c |',
        '|---|---:|---:|---:|',
    ]
    for label in sorted(context, key=lambda key: -float(context[key].get('net_worst') or 0)):
        cells = []
        for fee in ('0.0000', '0.0050', '0.0100'):
            row = fee_stress[fee]['inventory_context'].get(label, {})
            cells.append(f"{_fmt_money(row.get('net_worst'))} {_fmt_ci(row.get('bootstrap_95_net'))}")
        lines.append(f"| {label} | {' | '.join(cells)} |")
    lines += [
        '',
        '## Ledger and audit',
        '',
        f"- complete inventory events: **{result['ledger_summary']['inventoryCompleteEvents']} / {result['ledger_summary']['events']}**",
        f"- ledger errors: **{result['ledger_summary']['errors']}**",
        f"- unapplied rows: **{result['ledger_summary']['unappliedRows']}**",
        f"- history-order ambiguous events: **{result['ledger_summary']['historyOrderAmbiguousEvents']}**",
        f"- signals with incomplete context: **{result['signal_audit']['ledgerIncompleteSignals']}**",
        f"- all checks: **{result['checks']['all_checks_pass']}**",
        '- full regression evidence: `tests_full.txt`',
        '',
        '## Data audit',
        '',
        '- Gamma metadata is authoritative for conversion bits. Stage-T `markets.idx`',
        '  has 258 drift rows because Gamma later added buckets; all Stage-T',
        '  conditionIds are still present in Gamma. The drift is recorded, not',
        '  silently used.',
        '- Conversion calldata: 2,544/2,544 decoded; 0 missing transactions;',
        '  0 market-id, bit-range, metadata, or cash-formula mismatches.',
        '- API `usdcSize` equals the decoded true conversion cash for all 2,544',
        '  rows in this sample; the historical undercount warning does not apply',
        '  to this capture.',
        '- Opening snapshot: 21,998 rows, 0 duplicate assets, 0 negative sizes,',
        '  target wallet only, and zero opening rows for all signal conditions.',
        '- Same-second ordering: 7,214 required tx positions captured; 0 missing.',
        '',
        '## What this does not prove',
        '',
        '- It does not prove that **BOTH_SIDES** or **PRIOR_YES_ONLY** is a durable',
        '  executable strategy. Their CIs still cross zero and concentration is',
        '  high.',
        '- It does not add a gate. The context is descriptive and can be used to',
        '  design a forward-only test, not to promote the frozen Stage-T branch.',
        '- It does not establish queue priority, account-confirmed fills, or live',
        '  parity.',
        '',
        'Production remains **NO-GO**.',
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
