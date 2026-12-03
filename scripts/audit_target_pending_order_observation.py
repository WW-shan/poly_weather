#!/usr/bin/env python3
"""Independent audit of Stage AE pending target-order observability outputs."""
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
import ctf_match_calldata as ctf
import target_order_lifecycle_audit as life

KIND = 'audit_target_pending_order_observation_v1'
ROOT = Path(__file__).resolve().parent.parent
TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'
PAIRED = {'both', 'pre_only', 'post_only', 'neither'}


def _source_path(path: str | Path) -> Path:
    value = Path(path)
    return value if value.is_absolute() else ROOT / value


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _close(left: Any, right: Any) -> bool:
    a, b = _finite(left), _finite(right)
    if a is None or b is None:
        return left == right or (left is None and right is None)
    return math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-7)


def _equal(left: Any, right: Any) -> bool:
    if isinstance(left, dict) and isinstance(right, dict):
        return set(left) == set(right) and all(
            _equal(left[key], right[key]) for key in left)
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(
            _equal(a, b) for a, b in zip(left, right))
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if _finite(left) is not None and _finite(right) is not None:
        return _close(left, right)
    return left == right


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: str | Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'{path}: expected object')
    return value


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    with Path(path).open(encoding='utf-8') as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f'{path}:{lineno}: invalid JSON') from exc
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: row is not an object')
            out.append(row)
    return out


def _key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get('tx') or '').lower(),
        str(row.get('order_hash') or '').lower(),
        str(row.get('role') or '').lower(),
    )


def _target_order(
    decoded: dict[str, Any], order_hash: str, role: str,
) -> dict[str, Any] | None:
    taker = decoded.get('taker_order') or {}
    if role == 'taker' and str(taker.get('order_hash') or '').lower() == order_hash:
        return {
            'order': taker, 'role': 'taker',
            'fill_amount': int(decoded.get('taker_fill_amount') or 0),
            'fee_amount': int(decoded.get('taker_fee_amount') or 0),
        }
    fills = decoded.get('maker_fill_amounts') or []
    fees = decoded.get('maker_fee_amounts') or []
    for index, order in enumerate(decoded.get('maker_orders') or []):
        if (role == 'maker'
                and str(order.get('order_hash') or '').lower() == order_hash):
            return {
                'order': order, 'role': 'maker',
                'fill_amount': int(fills[index] if index < len(fills) else 0),
                'fee_amount': int(fees[index] if index < len(fees) else 0),
            }
    return None


def _price_and_shares(order: dict[str, Any], fill_amount: int) -> dict[str, Any]:
    side_code = int(order.get('side') or 0)
    maker_amount = int(order.get('maker_amount') or 0)
    taker_amount = int(order.get('taker_amount') or 0)
    side = 'buy' if side_code == 0 else 'sell' if side_code == 1 else None
    price = original = filled = None
    if side == 'buy' and maker_amount > 0 and taker_amount > 0:
        price = maker_amount / taker_amount
        original = taker_amount / 1e6
        filled = fill_amount * taker_amount / maker_amount / 1e6
    elif side == 'sell' and maker_amount > 0 and taker_amount > 0:
        price = taker_amount / maker_amount
        original = maker_amount / 1e6
        filled = fill_amount / 1e6
    return {
        'side': side, 'target_price': price,
        'original_shares': original, 'filled_shares': filled,
    }


def _best_level(book: Any, side: str) -> tuple[float, float] | None:
    if not isinstance(book, dict) or not isinstance(book.get(side), list):
        return None
    levels = []
    for row in book[side]:
        if not isinstance(row, dict):
            continue
        price, size = _finite(row.get('price')), _finite(row.get('size'))
        if price is not None and size is not None and price > 0 and size > 0:
            levels.append((price, size))
    if not levels:
        return None
    price = min(value for value, _size in levels) if side == 'asks' else max(
        value for value, _size in levels)
    size = sum(value for p, value in levels if abs(p - price) <= 1e-9)
    return price, size


def _book_execution(
    book: Any, *, side: str, target_price: float, detected_ts: float,
) -> dict[str, Any]:
    tick = _finite(book.get('tick_size') if isinstance(book, dict) else None)
    tick = .01 if tick is None or tick <= 0 else tick
    ask = _best_level(book, 'asks')
    bid = _best_level(book, 'bids')
    executable = None
    if side == 'buy' and ask is not None:
        executable = min(1.0, ask[0] + tick)
    elif side == 'sell' and bid is not None:
        executable = max(0.0, bid[0] - tick)
    slippage = (
        executable - target_price if side == 'buy' and executable is not None
        else target_price - executable if side == 'sell' and executable is not None
        else None)
    level = ask if side == 'buy' else bid
    depth = level[1] if level is not None else None
    return {
        'best_bid': bid[0] if bid else None,
        'best_bid_size': bid[1] if bid else None,
        'best_ask': ask[0] if ask else None,
        'best_ask_size': ask[1] if ask else None,
        'tick': tick,
        'executable_price': executable,
        'slippage_vs_target': slippage,
        'copyable': bool(
            executable is not None and depth is not None and depth + 1e-9 >= 5.0
            and slippage is not None and slippage <= .01 + 1e-9),
        'depth_at_best': depth,
        'book_timestamp': (
            _finite(book.get('timestamp')) / 1000.0
            if isinstance(book, dict)
            and (_finite(book.get('timestamp')) or 0) > 10_000_000_000
            else _finite(book.get('timestamp')) if isinstance(book, dict) else None),
        'book_age_at_detection_seconds': (
            detected_ts - (_finite(book.get('timestamp')) / 1000.0
                           if (_finite(book.get('timestamp')) or 0) > 10_000_000_000
                           else _finite(book.get('timestamp')))
            if isinstance(book, dict)
            and _finite(book.get('timestamp')) is not None else None),
    }


def _quantiles(values: Iterable[Any]) -> dict[str, Any]:
    clean = sorted(float(value) for value in values
                   if _finite(value) is not None)
    if not clean:
        return {'count': 0, 'p50': None, 'p90': None, 'max': None}
    def q(fraction: float) -> float:
        position = (len(clean) - 1) * fraction
        lower = int(math.floor(position))
        upper = int(math.ceil(position))
        if lower == upper:
            return clean[lower]
        weight = position - lower
        return clean[lower] * (1 - weight) + clean[upper] * weight
    return {'count': len(clean), 'p50': q(.5), 'p90': q(.9), 'max': clean[-1]}


def _book_index(
    books: Sequence[dict[str, Any]],
) -> dict[tuple[str, str, str, str], list[dict[str, Any]]]:
    out: dict[tuple[str, str, str, str], list[dict[str, Any]]] = collections.defaultdict(list)
    for row in books:
        k = (*_key(row), str(row.get('phase') or ''))
        out[k].append(row)
    return out


def _coverage(mined: Sequence[dict[str, Any]], events: Sequence[dict[str, Any]]) -> dict[str, Any]:
    mined_by_key: dict[tuple[str, str], str] = {}
    for row in mined:
        key = (str(row.get('tx') or '').lower(),
               str(row.get('order_hash') or '').lower())
        mined_by_key.setdefault(key, str(row.get('order_role') or 'unknown'))
    event_keys = {(str(row.get('tx') or '').lower(),
                   str(row.get('order_hash') or '').lower())
                  for row in events}
    observed = sum(key in event_keys for key in mined_by_key)
    by_role: dict[str, dict[str, int]] = {}
    for key, role in mined_by_key.items():
        bucket = by_role.setdefault(role, {'mined': 0, 'observed': 0, 'missed': 0})
        bucket['mined'] += 1
        bucket['observed' if key in event_keys else 'missed'] += 1
    return {
        'mined_target_orders': len(mined_by_key),
        'pending_observed': observed,
        'pending_missed': len(mined_by_key) - observed,
        'pending_coverage_rate': observed / len(mined_by_key) if mined_by_key else None,
        'by_role': dict(sorted(by_role.items())),
    }


def reconcile_output(
    result: dict[str, Any],
    events: Sequence[dict[str, Any]],
    raw_txs: Sequence[dict[str, Any]],
    receipts: Sequence[dict[str, Any]],
    books: Sequence[dict[str, Any]],
    mined_fills: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Recompute Stage AE event math, receipt validity, books, and coverage."""
    checks: dict[str, bool] = {}
    event_keys = [_key(row) for row in events]
    checks['event_keys_unique'] = len(event_keys) == len(set(event_keys))
    raw_by_tx = {str(row.get('hash') or '').lower(): row for row in raw_txs}
    receipt_by_tx = {str(row.get('tx') or '').lower(): row.get('receipt') or {}
                     for row in receipts}
    book_index = _book_index(books)
    checks['raw_transaction_hashes_unique'] = len(raw_by_tx) == len(raw_txs)
    checks['receipt_hashes_unique'] = len(receipt_by_tx) == len(receipts)

    recomputed_events: list[dict[str, Any]] = []
    for index, event in enumerate(events):
        key = _key(event)
        prefix = f'event_{index}'
        tx = raw_by_tx.get(key[0]) or {}
        checks[f'{prefix}_raw_tx_present'] = bool(tx)
        checks[f'{prefix}_tx_targets_exchange'] = (
            str(tx.get('to') or '').lower() == EXCHANGE)
        decoded = None
        match = None
        if tx:
            try:
                decoded = ctf.decode_match_orders_calldata(str(tx.get('input') or ''))
                match = _target_order(decoded, key[1], key[2])
            except (TypeError, ValueError):
                decoded, match = None, None
        checks[f'{prefix}_target_order_found'] = match is not None
        checks[f'{prefix}_target_wallet'] = (
            match is not None and TARGET in {
                str(match['order'].get('maker') or '').lower(),
                str(match['order'].get('signer') or '').lower()})
        if match is not None:
            order = match['order']
            values = _price_and_shares(order, int(match['fill_amount']))
            checks[f'{prefix}_condition'] = (
                str(decoded.get('condition_id') or '').lower()
                == str(event.get('condition') or '').lower())
            checks[f'{prefix}_token'] = (
                str(order.get('token_id') or '') == str(event.get('token') or ''))
            checks[f'{prefix}_role'] = match['role'] == str(event.get('role') or '')
            checks[f'{prefix}_maker'] = (
                str(order.get('maker') or '').lower()
                == str(event.get('maker') or '').lower())
            checks[f'{prefix}_signer'] = (
                str(order.get('signer') or '').lower()
                == str(event.get('signer') or '').lower())
            checks[f'{prefix}_signature_type'] = (
                int(order.get('signature_type') or 0)
                == int(event.get('signature_type') or 0))
            checks[f'{prefix}_fee_amount'] = (
                int(match['fee_amount']) == int(event.get('fee_amount') or 0))
            checks[f'{prefix}_side'] = (
                values['side'] == str(event.get('side') or ''))
            checks[f'{prefix}_tx_from'] = (
                str(tx.get('from') or '').lower()
                == str(event.get('tx_from') or '').lower())
            checks[f'{prefix}_pending_block_number'] = (
                int(str(tx.get('blockNumber') or '0'), 0)
                == int(event.get('pending_block_number') or 0))
            checks[f'{prefix}_target_price'] = _close(
                values['target_price'], event.get('target_price'))
            checks[f'{prefix}_original_shares'] = _close(
                values['original_shares'], event.get('original_shares'))
            checks[f'{prefix}_filled_shares'] = _close(
                values['filled_shares'], event.get('filled_shares'))
            checks[f'{prefix}_maker_amount'] = (
                int(order.get('maker_amount') or 0) == int(event.get('maker_amount') or 0))
            checks[f'{prefix}_taker_amount'] = (
                int(order.get('taker_amount') or 0) == int(event.get('taker_amount') or 0))
            checks[f'{prefix}_fill_amount'] = (
                int(match['fill_amount']) == int(event.get('fill_amount') or 0))
            checks[f'{prefix}_order_timestamp'] = (
                int(order.get('timestamp') or 0) == int(event.get('order_ts_ms') or 0))
            checks[f'{prefix}_calldata_hash'] = (
                hashlib.sha256(str(tx.get('input') or '').encode()).hexdigest()
                == event.get('calldata_sha256'))

        pre_rows = book_index.get((*key, 'pre'), [])
        post_rows = book_index.get((*key, 'post'), [])
        checks[f'{prefix}_pre_book_rows_at_most_one'] = len(pre_rows) <= 1
        checks[f'{prefix}_post_book_rows_at_most_one'] = len(post_rows) <= 1
        pre_row = pre_rows[0] if pre_rows else {}
        post_row = post_rows[0] if post_rows else {}
        pre_book = pre_row.get('book')
        post_book = post_row.get('book')
        checks[f'{prefix}_pre_book_availability'] = (
            bool(pre_book) == bool(event.get('pre_book_available')))
        checks[f'{prefix}_post_book_availability'] = (
            bool(post_book) == bool(event.get('post_book_available')))
        pre_fetched = _finite(event.get('pre_book_fetched_ts'))
        post_fetched = _finite(event.get('post_book_fetched_ts'))
        checks[f'{prefix}_pre_book_fetch_timestamp_matches'] = _close(
            pre_fetched, pre_row.get('fetched_ts'))
        checks[f'{prefix}_post_book_fetch_timestamp_matches'] = _close(
            post_fetched, post_row.get('fetched_ts'))
        if isinstance(pre_book, dict) and pre_fetched is not None:
            recomputed_pre = _book_execution(
                pre_book, side=str(event.get('side')), target_price=float(event['target_price']),
                detected_ts=pre_fetched)
            for field in ('copyable', 'executable_price', 'slippage_vs_target',
                          'depth_at_best'):
                checks[f'{prefix}_pre_execution_{field}'] = _equal(
                    recomputed_pre.get(field), (event.get('pre_execution') or {}).get(field))
            checks[f'{prefix}_copyable_pre'] = (
                bool(event.get('copyable_pre')) == bool(recomputed_pre['copyable']))
        if isinstance(post_book, dict) and post_fetched is not None:
            recomputed_post = _book_execution(
                post_book, side=str(event.get('side')), target_price=float(event['target_price']),
                detected_ts=post_fetched)
            for field in ('copyable', 'executable_price', 'slippage_vs_target',
                          'depth_at_best'):
                checks[f'{prefix}_post_execution_{field}'] = _equal(
                    recomputed_post.get(field), (event.get('post_execution') or {}).get(field))
            checks[f'{prefix}_copyable_post'] = (
                bool(event.get('copyable_post')) == bool(recomputed_post['copyable']))

        receipt = receipt_by_tx.get(key[0], {})
        receipt_ok = str((receipt or {}).get('status') or '').lower() == '0x1'
        checks[f'{prefix}_receipt_found_matches'] = (
            bool(event.get('receipt_found')) == bool(receipt))
        checks[f'{prefix}_receipt_ok_matches'] = (
            bool(event.get('receipt_ok')) == receipt_ok)
        block_ts = _finite(event.get('mined_block_ts'))
        receipt_observed = _finite(event.get('post_book_detected_ts'))
        pre_before_mined = bool(
            pre_book and pre_fetched is not None and block_ts is not None
            and pre_fetched < block_ts)
        pre_before_receipt = bool(
            pre_book and pre_fetched is not None and receipt_observed is not None
            and pre_fetched < receipt_observed)
        checks[f'{prefix}_pre_book_before_mined'] = (
            bool(event.get('pre_book_before_mined')) == pre_before_mined)
        checks[f'{prefix}_pre_book_before_receipt'] = (
            bool(event.get('pre_book_before_receipt')) == pre_before_receipt)
        fill_logs = []
        if receipt_ok:
            for log in receipt.get('logs') or []:
                fill = life.decode_order_filled(log)
                if (isinstance(fill, dict) and fill.get('target_order')
                        and str(fill.get('order_hash') or '').lower() == key[1]
                        and str(fill.get('order_role') or '').lower() == key[2]):
                    fill_logs.append(fill)
        target_fill = bool(receipt_ok and match is not None and fill_logs)
        checks[f'{prefix}_target_fill_matches_receipt'] = (
            bool(event.get('target_fill_reconciled')) == target_fill)
        if target_fill:
            transition = (
                'both' if event.get('copyable_pre') and event.get('copyable_post')
                else 'pre_only' if event.get('copyable_pre')
                else 'post_only' if event.get('copyable_post') else 'neither')
            if not pre_book:
                transition = 'pre_book_unavailable'
            elif not pre_before_receipt:
                transition = 'pre_book_after_inclusion'
        else:
            transition = 'unresolved'
        checks[f'{prefix}_paired_transition_matches'] = (
            event.get('paired_transition') == transition)
        recomputed_events.append({
            **event,
            'receipt_ok': receipt_ok,
            'target_fill_reconciled': target_fill,
            'pre_book_verified': pre_before_receipt,
            'pre_book_before_mined': pre_before_mined,
            'pre_book_before_receipt': pre_before_receipt,
            'paired_transition': transition,
        })

    summary_counts = {
        'events': len(recomputed_events),
        'unique_transactions': len({row.get('tx') for row in recomputed_events}),
        'receipt_ok': sum(bool(row.get('receipt_ok')) for row in recomputed_events),
        'target_fill_reconciled': sum(
            bool(row.get('target_fill_reconciled')) for row in recomputed_events),
        'pre_book_verified': sum(
            bool(row.get('pre_book_verified')) for row in recomputed_events),
        'pre_copyable': sum(
            bool(row.get('pre_book_verified')) and bool(row.get('copyable_pre'))
            for row in recomputed_events),
        'pre_copyable_detected': sum(
            bool(row.get('copyable_pre')) for row in recomputed_events),
        'post_copyable': sum(
            bool(row.get('target_fill_reconciled'))
            and bool(row.get('post_book_available')) and bool(row.get('copyable_post'))
            for row in recomputed_events),
        'paired_events': sum(row.get('paired_transition') in PAIRED
                             for row in recomputed_events),
        'paired_transitions': dict(collections.Counter(
            str(row.get('paired_transition') or 'unresolved')
            for row in recomputed_events)),
        'missing_pre_book': sum(not row.get('pre_book_available')
                                for row in recomputed_events),
        'missing_post_book': sum(
            bool(row.get('target_fill_reconciled'))
            and not row.get('post_book_available') for row in recomputed_events),
        'pending_to_block_seconds': _quantiles(
            row.get('pending_to_block_seconds') for row in recomputed_events),
        'pending_to_receipt_seconds': _quantiles(
            row.get('pending_to_receipt_seconds') for row in recomputed_events),
    }
    for field, expected in summary_counts.items():
        checks[f'summary_{field}_matches'] = _equal(result.get(field), expected)

    if result.get('completeness_scan_attempted'):
        coverage = _coverage(list(mined_fills), recomputed_events)
        result_fields = {
            'mined_target_orders': 'mined_target_orders',
            'pending_observed': 'pending_observed_target_orders',
            'pending_missed': 'pending_missed_target_orders',
            'pending_coverage_rate': 'pending_coverage_rate',
        }
        for key, result_key in result_fields.items():
            checks[f'coverage_{key}_matches'] = _equal(
                result.get(result_key), coverage[key])
        for key, expected in coverage['by_role'].items():
            checks[f'coverage_role_{key}'] = _equal(
                (result.get('pending_coverage_by_role') or {}).get(key), expected)
    checks['kind'] = result.get('kind') == 'target_pending_order_observation_v1'
    checks['production_no_go'] = result.get('production') == 'NO-GO'
    checks['read_only'] = result.get('read_only') is True
    checks['no_orders_submitted'] = int(result.get('orders_submitted') or 0) == 0
    checks['promotion_authority_false'] = result.get('promotion_authority') is False
    checks['errors_are_list'] = isinstance(result.get('errors'), list)
    return {
        'ok': all(checks.values()),
        'checks': checks,
        'recomputed': {
            'event_count': len(recomputed_events),
            'summary': summary_counts,
            'coverage': (
                _coverage(list(mined_fills), recomputed_events)
                if result.get('completeness_scan_attempted') else None),
        },
    }


def _source_checks(
    out_dir: Path,
    result: dict[str, Any],
    events: Sequence[dict[str, Any]],
    raw_txs: Sequence[dict[str, Any]],
    receipts: Sequence[dict[str, Any]],
    books: Sequence[dict[str, Any]],
    mined: Sequence[dict[str, Any]],
) -> dict[str, bool]:
    checks: dict[str, bool] = {}
    source = _load_json(out_dir / 'SOURCE_AUDIT.json')
    detected = _load_jsonl(out_dir / 'detected.jsonl')
    checks['source_kind'] = source.get('kind') == 'target_pending_order_observation_v1'
    checks['source_target'] = source.get('target') == TARGET
    checks['source_exchange'] = source.get('exchange') == EXCHANGE
    checks['source_read_only'] = source.get('read_only') is True
    checks['source_no_orders_submitted'] = int(source.get('orders_submitted') or 0) == 0
    counts = source.get('counts') or {}
    checks['source_event_count'] = int(counts.get('events') or 0) == len(events)
    checks['source_raw_tx_count'] = int(counts.get('raw_transactions') or 0) == len(raw_txs)
    checks['source_receipt_count'] = int(counts.get('receipts') or 0) == len(receipts)
    checks['detected_keys_match_signals'] = (
        {_key(row) for row in detected} == {_key(row) for row in events})
    checks['books_nonempty'] = bool(books) or not events
    event_txs = {str(row.get('tx') or '').lower() for row in events}
    checks['raw_tx_set_matches_events'] = (
        {str(row.get('hash') or '').lower() for row in raw_txs} == event_txs)
    receipt_txs = {str(row.get('tx') or '').lower() for row in receipts}
    checks['receipt_tx_set_matches_found_events'] = (
        receipt_txs == {str(row.get('tx') or '').lower()
                        for row in events if row.get('receipt_found')})
    checks['source_pending_available'] = (
        bool(source.get('pending_available')) == bool(result.get('pending_available')))
    checks['source_pending_tx_count'] = (
        int(counts.get('pending_transactions_seen') or 0)
        == int(result.get('pending_transactions_seen') or 0))
    checks['source_match_orders_count'] = (
        int(counts.get('match_orders_transactions_seen') or 0)
        == int(result.get('match_orders_transactions_seen') or 0))
    checks['source_errors_match'] = _equal(source.get('errors'), result.get('errors'))
    checks['mined_file_present_if_attempted'] = (
        not result.get('completeness_scan_attempted')
        or (out_dir / 'mined_target_fills.jsonl').is_file())
    sums = out_dir / 'SHA256SUMS'
    checks['sha256sums_present'] = sums.is_file()
    if sums.is_file():
        text = sums.read_text(encoding='utf-8')
        for line in text.splitlines():
            if not line.strip():
                continue
            expected, name = line.split(None, 1)
            relative = name.strip().removeprefix('./')
            path = out_dir / relative
            if relative in {'SHA256SUMS', 'AUDIT.json'}:
                continue
            checks[f'sha_{relative}'] = path.is_file() and _sha256(path) == expected
    checks['asset_index_hash_recorded'] = bool(source.get('asset_index_sha256'))
    token_map_path = out_dir / 'token_map_used.json'
    checks['token_map_used_present'] = token_map_path.is_file()
    if token_map_path.is_file():
        token_map = _load_json(token_map_path)
        checks['token_map_used_hash_matches'] = (
            _sha256(token_map_path) == source.get('token_map_used_sha256'))
        checks['token_map_entry_count'] = (
            int(source.get('token_map_entries') or 0) == len(token_map))
        for index, event in enumerate(events):
            mapping = token_map.get(str(event.get('token') or '')) or {}
            checks[f'event_{index}_token_mapping'] = _equal(
                mapping, {'cond': event.get('cond'), 'leg': event.get('leg')})
    return checks



def _enrichment_checks(
    out_dir: Path, events: Sequence[dict[str, Any]]
) -> dict[str, bool]:
    """Verify the optional, explicitly derived token-leg enrichment."""
    path = out_dir / 'signals_with_resolved_legs.jsonl'
    if not path.is_file():
        return {'enrichment_absent_or_valid': True}
    checks: dict[str, bool] = {'enrichment_present': True}
    rows = _load_jsonl(path)
    keys = [_key(row) for row in rows]
    checks['enrichment_event_keys_unique'] = len(keys) == len(set(keys))
    checks['enrichment_event_keys_match'] = set(keys) == {_key(row) for row in events}
    event_by_key = {_key(row): row for row in events}
    metadata_path = out_dir / 'market_metadata.jsonl'
    metadata = _load_jsonl(metadata_path) if metadata_path.is_file() else []
    market_by_condition: dict[str, dict[str, Any]] = {}
    metadata_checks = True
    for index, item in enumerate(metadata):
        response = item.get('response') or {}
        raw = json.dumps(
            response, sort_keys=True, separators=(',', ':')).encode()
        metadata_checks &= (
            hashlib.sha256(raw).hexdigest() == item.get('response_sha256'))
        condition = str(item.get('condition') or '').lower()
        metadata_checks &= (
            condition == str(response.get('condition_id') or '').lower())
        market_by_condition[condition] = response
    checks['enrichment_metadata_valid'] = metadata_checks
    for index, row in enumerate(rows):
        key = _key(row)
        event = event_by_key.get(key) or {}
        checks[f'enrichment_{index}_leg_unchanged'] = (
            row.get('leg') == event.get('leg'))
        live_leg = event.get('leg')
        if live_leg in {'yes', 'no'}:
            checks[f'enrichment_{index}_resolved_leg'] = (
                row.get('resolved_leg') == live_leg
                and row.get('leg_source') == 'asset_index')
        else:
            resolved = row.get('resolved_leg')
            condition = str(event.get('condition') or '').lower()
            market = market_by_condition.get(condition)
            if resolved in {'yes', 'no'}:
                try:
                    expected = resolve_market_leg(
                        str(event.get('token') or ''), condition, market or {})
                except (TypeError, ValueError):
                    expected = None
                checks[f'enrichment_{index}_resolved_leg'] = (
                    expected == resolved and row.get('leg_source') == 'clob_market')
            else:
                checks[f'enrichment_{index}_resolved_leg'] = (
                    resolved is None and row.get('leg_source') == 'unresolved')
    summary_path = out_dir / 'TOKEN_LEG_ENRICHMENT.json'
    checks['enrichment_summary_present'] = summary_path.is_file()
    if summary_path.is_file():
        summary = _load_json(summary_path)
        by_leg: dict[str, dict[str, int]] = {}
        for row in rows:
            label = row.get('resolved_leg') if row.get('resolved_leg') in {
                'yes', 'no'} else 'unknown'
            bucket = by_leg.setdefault(
                label, {'events': 0, 'pre_copyable': 0, 'post_copyable': 0})
            bucket['events'] += 1
            bucket['pre_copyable'] += bool(row.get('copyable_pre'))
            bucket['post_copyable'] += bool(row.get('copyable_post'))
        expected = {
            'events': len(rows),
            'missing_original': sum(
                row.get('leg') not in {'yes', 'no'} for row in rows),
            'resolved_missing': sum(
                row.get('leg') not in {'yes', 'no'}
                and row.get('resolved_leg') in {'yes', 'no'} for row in rows),
            'unresolved_missing': sum(
                row.get('leg') not in {'yes', 'no'}
                and row.get('resolved_leg') not in {'yes', 'no'} for row in rows),
            'by_leg': dict(sorted(by_leg.items())),
        }
        for field, value in expected.items():
            checks[f'enrichment_summary_{field}'] = _equal(
                summary.get(field), value)
    return checks


def resolve_market_leg(
    token_id: str, condition_id: str, market: dict[str, Any]
) -> str:
    if str(market.get('condition_id') or '').lower() != str(condition_id).lower():
        raise ValueError('condition mismatch')
    for token in market.get('tokens') or []:
        if str(token.get('token_id') or '') == str(token_id):
            outcome = str(token.get('outcome') or '').lower()
            if outcome in {'yes', 'no'}:
                return outcome
            raise ValueError('unsupported outcome')
    raise ValueError('token missing')


def audit(out_dir: str | Path, output: str | Path | None = None) -> dict[str, Any]:
    out_dir = _source_path(out_dir)
    result = _load_json(out_dir / 'SUMMARY.json')
    events = _load_jsonl(out_dir / 'signals.jsonl')
    raw_txs = _load_jsonl(out_dir / 'raw_transactions.jsonl')
    receipts = _load_jsonl(out_dir / 'receipts.jsonl')
    books = _load_jsonl(out_dir / 'books.jsonl')
    mined_path = out_dir / 'mined_target_fills.jsonl'
    mined = _load_jsonl(mined_path) if mined_path.is_file() else []
    reconciled = reconcile_output(
        result, events, raw_txs, receipts, books, mined)
    checks = {
        **reconciled['checks'],
        **_source_checks(out_dir, result, events, raw_txs, receipts, books, mined),
        **_enrichment_checks(out_dir, events),
    }
    checks['all_checks_pass'] = all(checks.values())
    doc = {
        'kind': KIND,
        'ok': checks['all_checks_pass'],
        'result_dir': str(out_dir),
        'summary_sha256': _sha256(out_dir / 'SUMMARY.json'),
        'signals_sha256': _sha256(out_dir / 'signals.jsonl'),
        'checks': checks,
        'recomputed': reconciled['recomputed'],
    }
    target = Path(output) if output else out_dir / 'AUDIT.json'
    target.write_text(json.dumps(doc, indent=2, sort_keys=True) + '\n',
                      encoding='utf-8')
    return doc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('result_dir')
    parser.add_argument('--output')
    args = parser.parse_args()
    doc = audit(args.result_dir, output=args.output)
    print(json.dumps({
        'kind': doc['kind'], 'ok': doc['ok'],
        'failed_checks': sorted(
            key for key, value in doc['checks'].items() if not value),
    }, indent=2, sort_keys=True))
    raise SystemExit(0 if doc['ok'] else 1)


if __name__ == '__main__':
    main()
