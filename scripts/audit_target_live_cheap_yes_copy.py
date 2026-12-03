#!/usr/bin/env python3
"""Independent audit of a live-observable cheap-YES target-buy copy result.

The audit does not trust the result's aggregate fields.  It independently
reapplies the activity-feed selection, reconstructs the causal book attachment,
replays the select-only settlement engine, and reconciles every copied fill
against its displayed snapshot and depth.
"""
from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib
import target_fill_copy_backtest as tfc
import target_first_buy_copy_oos as fb

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
KIND = 'audit_target_live_cheap_yes_copy_v1'
EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _close(left: Any, right: Any) -> bool:
    a, b = _finite(left), _finite(right)
    if a is None or b is None:
        return left == right
    return math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-7)


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _paths(patterns: Iterable[str | Path]) -> list[Path]:
    out: list[Path] = []
    seen: set[str] = set()
    for pattern in patterns:
        text = str(pattern)
        matches = sorted(glob.glob(text))
        if not matches and Path(text).is_file():
            matches = [text]
        for match in matches:
            path = Path(match)
            key = str(path.resolve())
            if path.is_file() and key not in seen:
                seen.add(key)
                out.append(path)
    return out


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


def _source_signals(
    activity_paths: Iterable[str | Path],
    *,
    start_ts: float,
    end_ts: float,
    max_price: float = .30,
    min_size_exclusive: float = 5.0,
    wallet: str = TARGET_WALLET,
) -> list[dict[str, Any]]:
    """Independently apply the frozen live-observable signal definition."""
    start_ts, end_ts = float(start_ts), float(end_ts)
    max_price = float(max_price)
    min_size_exclusive = float(min_size_exclusive)
    if end_ts < start_ts:
        raise ValueError('end_ts must be >= start_ts')
    wallet = str(wallet).lower()
    seen: set[tuple[Any, ...]] = set()
    out: list[dict[str, Any]] = []
    for path in _paths(activity_paths):
        with path.open(encoding='utf-8') as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                if str(row.get('proxyWallet') or '').lower() != wallet:
                    continue
                if str(row.get('type') or '').upper() != 'TRADE':
                    continue
                if str(row.get('side') or '').upper() != 'BUY':
                    continue
                if str(row.get('outcome') or '').lower() != 'yes':
                    continue
                price = _finite(row.get('price'))
                size = _finite(row.get('size'))
                ts = _finite(row.get('timestamp'))
                if price is None or size is None or ts is None:
                    continue
                if not (0.0 < price < max_price):
                    continue
                if size <= min_size_exclusive + EPS:
                    continue
                if ts < start_ts - EPS or ts > end_ts + EPS:
                    continue
                event = str(row.get('eventSlug') or row.get('event') or '')
                cond = str(row.get('conditionId') or '').lower()
                tx = str(row.get('transactionHash') or '')
                asset = str(row.get('asset') or '')
                if not event or not cond or not tx or not asset:
                    continue
                key = (tx, cond, int(ts), 'yes', price, size)
                if key in seen:
                    continue
                seen.add(key)
                out.append({
                    'event': event,
                    'cond': cond,
                    'asset': asset,
                    'side': 'yes',
                    'signal_price': price,
                    'signal_ts': ts,
                    'target_size': size,
                    'tx': tx,
                })
    out.sort(key=lambda row: (
        row['signal_ts'], row['event'], row['cond'], row['tx'],
        row['target_size']))
    return out


def _event_economics(
    event: dict[str, Any], outcomes: dict[str, bool],
) -> dict[str, Any]:
    """Recompute select-only cash economics directly from fill details."""
    shares_by_cond: dict[str, list[float]] = collections.defaultdict(
        lambda: [0.0, 0.0])
    buy_shares = 0.0
    buy_cost = 0.0
    for fill in event.get('fills_detail') or []:
        if not isinstance(fill, dict):
            continue
        cond = str(fill.get('cond') or '').lower()
        side = str(fill.get('side') or '').lower()
        size = _finite(fill.get('size'))
        price = _finite(fill.get('price'))
        if (not cond or side not in {'yes', 'no'} or size is None
                or size <= EPS or price is None or price <= 0):
            continue
        shares_by_cond[cond][0 if side == 'yes' else 1] += size
        buy_shares += size
        buy_cost += size * price
    payout = 0.0
    resolved = 0
    for cond, (yes, no) in shares_by_cond.items():
        outcome = outcomes.get(cond)
        if outcome is None:
            continue
        resolved += 1
        payout += yes if bool(outcome) else no
    return {
        'buy_shares': buy_shares,
        'buy_cost': buy_cost,
        'payout': payout,
        'net_worst': payout - buy_cost,
        'settlement_conditions': len(shares_by_cond),
        'resolved_conditions': resolved,
        'coverage': (resolved / len(shares_by_cond)
                     if shares_by_cond else None),
    }


def _expected_verdict(summary: dict[str, Any]) -> str:
    coverage = _finite(summary.get('coverage'))
    request_coverage = _finite(summary.get('request_coverage'))
    fills = int(summary.get('fills') or 0)
    net = _finite(summary.get('net_worst'))
    if coverage is None or coverage < .95:
        return 'DATA_BLOCKED'
    if request_coverage is None or request_coverage < .50:
        return 'DATA_BLOCKED'
    if fills < 100:
        return 'DATA_BLOCKED'
    if net is None or net <= 0:
        return 'REJECTED'
    ci = summary.get('bootstrap_95_net')
    if (isinstance(ci, list) and len(ci) == 2
            and ci[0] is not None and float(ci[0]) > 0):
        return 'EXPLORATORY_POSITIVE_CI_ABOVE_ZERO'
    return 'EXPLORATORY_POSITIVE_NOT_PROMOTABLE'


def _market_metadata_audit(
    rows: Iterable[dict[str, Any]],
    markets_by_event: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Report missing event-ladder mappings separately from asset conflicts."""
    mismatched = 0
    unmapped: list[tuple[str, str]] = []
    for row in rows:
        event = str(row.get('event') or '')
        cond = str(row.get('cond') or '').lower()
        match = next(
            (market for market in markets_by_event.get(event, [])
             if str(market.get('conditionId') or '').lower() == cond), None)
        if match is None:
            unmapped.append((event, cond))
            continue
        yes_token = str(match.get('yes') or '')
        if yes_token and str(row.get('asset') or '') != yes_token:
            mismatched += 1
    return {
        'mismatched_assets': mismatched,
        'unmapped_conditions': len(unmapped),
        'unmapped_condition_keys': unmapped,
    }


def _effective_outcomes_sha256(
    outcomes: dict[str, bool], events: Iterable[dict[str, Any]],
) -> str:
    """Hash only settlement outcomes for conditions that actually filled."""
    traded: set[str] = set()
    for event in events:
        for fill in event.get('fills_detail') or []:
            cond = str(fill.get('cond') or '').lower()
            if cond:
                traded.add(cond)
    effective = {
        cond: bool(outcomes[cond])
        for cond in sorted(traded)
        if cond in outcomes
    }
    return pmlib.canonical_json_sha256(effective)


def _identity(row: dict[str, Any]) -> dict[str, Any]:
    return {
        'event': str(row.get('event') or ''),
        'cond': str(row.get('cond') or '').lower(),
        'asset': str(row.get('asset') or ''),
        'side': str(row.get('side') or '').lower(),
        'signal_price': _finite(row.get('signal_price')),
        'signal_ts': _finite(row.get('signal_ts')),
        'target_size': _finite(row.get('target_size')),
        'tx': str(row.get('tx') or ''),
    }


def _same_identity(left: dict[str, Any], right: dict[str, Any]) -> bool:
    a, b = _identity(left), _identity(right)
    return all(
        _close(a[key], b[key]) if isinstance(a[key], float) else a[key] == b[key]
        for key in a)


def audit_scenario(
    result_dir: str | Path,
    *,
    output: str | Path | None = None,
) -> dict[str, Any]:
    result_dir = Path(result_dir)
    result_path = result_dir / 'result.json'
    signals_path = result_dir / 'selected_signals.jsonl'
    result = json.loads(result_path.read_text(encoding='utf-8'))
    sample = result['sample']
    protocol = result['protocol']
    stored = _load_jsonl(signals_path)
    expected = _source_signals(
        sample['activity_paths'],
        start_ts=float(sample['start_ts']),
        end_ts=float(sample['end_ts']),
        max_price=float(protocol['max_price_exclusive']),
        min_size_exclusive=float(protocol['min_size_exclusive']),
    )

    checks: dict[str, bool] = {}
    checks['result_kind'] = result.get('kind') == 'target_live_cheap_yes_copy_v1'
    checks['read_only'] = (
        result.get('production') == 'NO-GO'
        and protocol.get('inventory') == 'select-only; no MERGE or CONVERSION')
    checks['selected_signals_file_present'] = signals_path.is_file()
    checks['selected_count_matches_source'] = (
        len(stored) == len(expected)
        == int(result.get('signals', {}).get('selected') or 0))
    checks['selected_source_identity_exact'] = (
        len(stored) == len(expected)
        and all(_same_identity(a, b) for a, b in zip(stored, expected)))
    expected_keys = [
        (row['tx'], row['cond'], int(row['signal_ts']), row['signal_price'],
         row['target_size'])
        for row in expected
    ]
    stored_selected_keys = [
        (str(row.get('tx') or ''), str(row.get('cond') or '').lower(),
         int(float(row.get('signal_ts') or 0)),
         float(row.get('signal_price') or 0),
         float(row.get('target_size') or 0))
        for row in stored
    ]
    checks['selected_keys_unique'] = (
        len(set(stored_selected_keys)) == len(stored_selected_keys))
    checks['selected_keys_exact'] = stored_selected_keys == expected_keys
    checks['strict_signal_fields'] = all(
        row.get('side') == 'yes'
        and float(row.get('signal_price') or 0) < float(
            protocol['max_price_exclusive']) - EPS
        and float(row.get('target_size') or 0) > float(
            protocol['min_size_exclusive']) + EPS
        and float(sample['start_ts']) - EPS
        <= float(row.get('signal_ts') or -1e30)
        <= float(sample['end_ts']) + EPS
        for row in stored)
    checks['signal_window_valid'] = (
        float(sample['start_ts']) <= float(sample['end_ts']))

    wanted_events = {row['event'] for row in stored}
    markets_by_event = fb.load_markets(
        sample['universe_paths'], sample.get('universe_hist'),
        wanted_events=wanted_events)
    checks['all_selected_events_have_markets'] = all(
        event in markets_by_event for event in wanted_events)
    market_metadata = _market_metadata_audit(stored, markets_by_event)
    checks['selected_assets_match_market_metadata'] = (
        market_metadata['mismatched_assets'] == 0)

    max_wait = float(protocol['max_book_wait_seconds'])
    max_age = float(protocol['max_book_age_seconds'])
    extra_ticks = float(protocol['extra_ticks'])
    max_slippage = protocol.get('max_slippage')
    attached = tfc.load_book_at_requests(
        stored, sample['books_path'], sample['empty_books_path'],
        max_age=max_age, selection='first_after', max_wait=max_wait)
    checks['causal_book_rows_preserved'] = (
        len(attached) == len(stored)
        and all(
            (a.get('book') is None) == (b.get('book') is None)
            and _close(a.get('book_ts'), b.get('book_ts'))
            for a, b in zip(attached, stored)))

    by_event: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for row in attached:
        by_event[str(row.get('event') or '')].append(row)
    outcomes = tfc.load_outcomes(sample['outcomes_path'])
    events = []
    for event in sorted(by_event):
        events.append(tfc.simulate_event(
            event, by_event[event], markets_by_event.get(event, []), outcomes,
            copy_fraction=1.0, extra_ticks=extra_ticks, fee_per_share=0.0,
            min_conversion_amount=.01, max_slippage=max_slippage,
            merge_threshold=float('inf'), max_inventory_loops=0))
    recomputed = tfc.aggregate(events)
    selected_count = int(result.get('signals', {}).get('selected') or 0)
    matched = sum(row.get('book') is not None for row in attached)
    recomputed['signals_selected'] = selected_count
    recomputed['signals_with_markets'] = len(attached)
    recomputed['requests'] = len(attached)
    recomputed['matched_requests'] = matched
    recomputed['request_coverage'] = (
        matched / selected_count if selected_count else None)
    recomputed['filled_requests'] = int(recomputed.get('fills') or 0)
    recomputed['fill_request_coverage'] = (
        recomputed['filled_requests'] / selected_count if selected_count else None)
    recomputed['select_only'] = True
    recomputed['fee_per_share'] = 0.0
    recomputed['verdict'] = _expected_verdict(recomputed)

    filled_conditions = {
        (str(fill.get('event') or ''), str(fill.get('cond') or '').lower())
        for event in events
        for fill in (event.get('fills_detail') or [])
    }
    checks['unmapped_selected_conditions_have_no_fills'] = all(
        key not in filled_conditions
        for key in market_metadata['unmapped_condition_keys'])

    compare_keys = (
        'signals_selected', 'signals_with_markets', 'requests',
        'matched_requests', 'request_coverage', 'fills', 'fill_events',
        'filled_requests', 'fill_request_coverage', 'buy_shares', 'buy_cost',
        'net_worst', 'net_best', 'settlement_conditions',
        'resolved_conditions', 'coverage', 'unresolved_cost', 'merge_shares',
        'conversion_count', 'unit_edge', 'top1_event_share',
        'top5_event_share', 'bootstrap_95_net', 'verdict',
    )
    stored_summary = result['summary']
    for key in compare_keys:
        if key == 'bootstrap_95_net':
            left = recomputed.get(key)
            right = stored_summary.get(key)
            ok = (isinstance(left, list) and isinstance(right, list)
                  and len(left) == len(right)
                  and all(_close(a, b) for a, b in zip(left, right)))
        else:
            ok = _close(recomputed.get(key), stored_summary.get(key))
        checks[f'recomputed_{key}'] = bool(ok)
    checks['stored_verdict_matches_gates'] = (
        stored_summary.get('verdict') == recomputed.get('verdict'))

    fill_price_ok = True
    fill_time_ok = True
    fill_size_ok = True
    slippage_ok = True
    depth_used: dict[tuple[str, str, float], float] = collections.defaultdict(float)
    depth_available: dict[tuple[str, str, float], float] = {}
    for row in attached:
        book = row.get('book')
        exec_ts = _finite(row.get('exec_ts'))
        if exec_ts is None:
            fill_time_ok = False
            continue
        if not isinstance(book, dict):
            continue
        book_ts = _finite(row.get('book_ts'))
        if (book_ts is None or book_ts < exec_ts - EPS
                or book_ts > exec_ts + max_wait + EPS):
            fill_time_ok = False
        side = str(row.get('side') or '').lower()
        ask = _finite(book.get(f'{side}_ask'))
        depth = _finite(book.get(f'{side}_ask_sz'))
        tick = _finite(book.get('tick'))
        tick = .001 if tick is None or tick <= 0 else tick
        if ask is None or depth is None or ask <= 0 or depth <= 0:
            fill_price_ok = False
            continue
        key = (str(row.get('cond') or '').lower(), side, book_ts or 0.0)
        depth_available[key] = depth
    for event in events:
        event_rows = by_event.get(str(event.get('event') or ''), [])
        for fill in event.get('fills_detail') or []:
            try:
                request = event_rows[int(fill.get('request_index'))]
            except (IndexError, KeyError, TypeError, ValueError):
                fill_price_ok = False
                fill_time_ok = False
                fill_size_ok = False
                continue
            book = request.get('book')
            if not isinstance(book, dict):
                fill_price_ok = False
                continue
            side = str(request.get('side') or '').lower()
            ask = _finite(book.get(f'{side}_ask'))
            tick = _finite(book.get('tick'))
            tick = .001 if tick is None or tick <= 0 else tick
            expected_price = min(1.0, ask + extra_ticks * tick) if ask is not None else None
            actual_price = _finite(fill.get('price'))
            if expected_price is None or actual_price is None or not _close(
                    expected_price, actual_price):
                fill_price_ok = False
            signal_price = _finite(request.get('signal_price'))
            if (max_slippage is not None and signal_price is not None
                    and actual_price is not None
                    and actual_price - signal_price > float(max_slippage) + EPS):
                slippage_ok = False
            fill_ts = _finite(fill.get('ts'))
            exec_ts = _finite(request.get('exec_ts'))
            book_ts = _finite(request.get('book_ts'))
            if (fill_ts is None or exec_ts is None or book_ts is None
                    or fill_ts < exec_ts - EPS
                    or fill_ts > exec_ts + max_wait + EPS
                    or not _close(fill_ts, max(exec_ts, book_ts))):
                fill_time_ok = False
            fill_size = _finite(fill.get('size'))
            target_size = _finite(request.get('target_size'))
            if (fill_size is None or fill_size <= EPS
                    or target_size is None
                    or fill_size > target_size + EPS):
                fill_size_ok = False
            key = (str(request.get('cond') or '').lower(), side, book_ts or 0.0)
            depth_used[key] += fill_size or 0.0
    checks['fill_prices_equal_ask_plus_tick'] = fill_price_ok
    checks['fill_times_causal_and_within_window'] = fill_time_ok
    checks['fill_sizes_preserve_target_cap'] = fill_size_ok
    checks['fill_slippage_cap'] = slippage_ok
    checks['depth_not_reused'] = all(
        used <= depth_available.get(key, 0.0) + 1e-6
        for key, used in depth_used.items())
    checks['no_merge_or_conversion'] = (
        _close(recomputed.get('merge_shares'), 0.0)
        and int(recomputed.get('conversion_count') or 0) == 0)

    event_economics_ok = True
    total_fill_net = 0.0
    total_fill_shares = 0.0
    total_fill_cost = 0.0
    for event in events:
        economics = _event_economics(event, outcomes)
        total_fill_net += economics['net_worst']
        total_fill_shares += economics['buy_shares']
        total_fill_cost += economics['buy_cost']
        for key in (
                'buy_shares', 'buy_cost', 'net_worst',
                'settlement_conditions', 'resolved_conditions', 'coverage'):
            if not _close(event.get(key), economics.get(key)):
                event_economics_ok = False
    checks['event_economics_reconcile_from_fills'] = event_economics_ok
    checks['total_net_reconciles_from_fills'] = _close(
        total_fill_net, stored_summary.get('net_worst'))
    checks['total_shares_reconcile_from_fills'] = _close(
        total_fill_shares, stored_summary.get('buy_shares'))
    checks['total_cost_reconcile_from_fills'] = _close(
        total_fill_cost, stored_summary.get('buy_cost'))

    effective_hash = _effective_outcomes_sha256(outcomes, events)
    doc = {
        'kind': KIND,
        'ok': all(checks.values()),
        'result_dir': str(result_dir),
        'result_path': str(result_path),
        'result_sha256': _sha256(result_path),
        'selected_signals_path': str(signals_path),
        'selected_signals_sha256': _sha256(signals_path),
        'checks': checks,
        'source_signals': len(expected),
        'stored_signals': len(stored),
        'market_metadata': market_metadata,
        'effective_outcomes_sha256': effective_hash,
        'recomputed_summary': {
            key: recomputed.get(key) for key in (
                'signals_selected', 'signals_with_markets', 'requests',
                'matched_requests', 'request_coverage', 'fills',
                'buy_shares', 'buy_cost', 'net_worst', 'net_best', 'coverage',
                'settlement_conditions', 'resolved_conditions',
                'unresolved_cost', 'merge_shares', 'conversion_count',
                'unit_edge', 'bootstrap_95_net', 'verdict')
        },
    }
    target = Path(output) if output else result_dir / 'AUDIT.json'
    target.write_text(
        json.dumps(doc, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return doc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result-dir', required=True)
    parser.add_argument('--output')
    args = parser.parse_args(argv)
    doc = audit_scenario(args.result_dir, output=args.output)
    print(json.dumps(doc, indent=2, sort_keys=True))
    return 0 if doc['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
