#!/usr/bin/env python3
"""Replay copies against public opposite-side print windows.

A simulated BUY becomes eligible only when a later public SELL print is at or
below the target-derived limit; a simulated SELL needs a later public BUY print
at or above its limit.  Observed print size is shared across pending orders and
scaled by an explicit participation fraction.  This is stricter than filling at
the target's own print, but still is not an order-book/queue reconstruction.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable

from replay_wallet_copy import filter_trades, load_markets, load_trades

EPS = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def load_public_prints(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    seen = set()
    prints = []
    for path in paths:
        with open(path, encoding='utf-8') as fh:
            for line_number, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f'{path}:{line_number}: invalid JSON') from exc
                if not isinstance(row, dict):
                    raise ValueError(f'{path}:{line_number}: print is not an object')
                key = json.dumps(row, sort_keys=True, separators=(',', ':'),
                                 allow_nan=False)
                if key in seen:
                    continue
                seen.add(key)
                ts = _finite(row.get('timestamp'))
                size = _finite(row.get('size'))
                price = _finite(row.get('price'))
                side = str(row.get('side') or '').upper()
                if None in (ts, size, price) or size <= 0 or not (0 <= price <= 1):
                    raise ValueError(f'{path}:{line_number}: invalid print fields')
                if side not in {'BUY', 'SELL'}:
                    raise ValueError(f'{path}:{line_number}: invalid print side')
                prints.append({**row, 'timestamp': int(ts), 'size': size,
                               'price': price, 'side': side,
                               'conditionId': str(row.get('conditionId') or '').lower(),
                               'asset': str(row.get('asset') or '')})
    prints.sort(key=lambda row: int(row['timestamp']))
    return prints


def _make_requests(target_trades: Iterable[dict[str, Any]], *,
                   strategy: str, entry_delay: float, exit_delay: float,
                   entry_slippage: float, exit_slippage: float,
                   copy_fraction: float, max_stake: float | None) -> list[dict[str, Any]]:
    requests = []
    for index, trade in enumerate(sorted(target_trades,
                                         key=lambda row: int(row['timestamp']))):
        side = str(trade['side']).upper()
        if strategy == 'hold' and side == 'SELL':
            continue
        target_price = float(trade.get('effective_price', trade['price']))
        if side == 'BUY':
            limit = min(1.0, target_price + float(entry_slippage))
            exec_ts = float(trade['timestamp']) + float(entry_delay)
        else:
            limit = max(0.0, target_price - float(exit_slippage))
            exec_ts = float(trade['timestamp']) + float(exit_delay)
        desired = float(trade['size']) * float(copy_fraction)
        if max_stake is not None and limit > 0:
            desired = min(desired, float(max_stake) / limit)
        if desired <= EPS:
            continue
        requests.append({
            'request_index': index,
            'asset': str(trade['asset']),
            'condition': str(trade['conditionId']).lower(),
            'side': side,
            'exec_ts': exec_ts,
            'limit': limit,
            'desired': desired,
            'remaining': desired,
            'filled': 0.0,
            'fill_events': 0,
            'target_tx': trade.get('transactionHash'),
        })
    return requests


def replay_public_tape(target_trades: Iterable[dict[str, Any]],
                       public_prints: Iterable[dict[str, Any]],
                       markets: dict[str, dict[str, dict[str, Any]]], *,
                       strategy: str, entry_delay: float, exit_delay: float,
                       max_wait: float, participation: float,
                       entry_slippage: float, exit_slippage: float,
                       copy_fraction: float, fee_bps: float,
                       max_stake: float | None = None) -> dict[str, Any]:
    if strategy not in {'follow', 'hold'}:
        raise ValueError('strategy must be follow or hold')
    for name, value in (
        ('entry_delay', entry_delay), ('exit_delay', exit_delay),
        ('max_wait', max_wait), ('entry_slippage', entry_slippage),
        ('exit_slippage', exit_slippage), ('copy_fraction', copy_fraction),
        ('fee_bps', fee_bps),
    ):
        if not math.isfinite(float(value)) or float(value) < 0:
            raise ValueError(f'{name} must be nonnegative')
    if not math.isfinite(float(participation)) or not (0 < float(participation) <= 1):
        raise ValueError('participation must be in (0, 1]')
    if max_wait <= 0:
        raise ValueError('max_wait must be positive')
    if max_stake is not None and (not math.isfinite(float(max_stake)) or max_stake <= 0):
        raise ValueError('max_stake must be positive')

    requests = _make_requests(
        target_trades, strategy=strategy, entry_delay=entry_delay,
        exit_delay=exit_delay, entry_slippage=entry_slippage,
        exit_slippage=exit_slippage, copy_fraction=copy_fraction,
        max_stake=max_stake)
    requests_by_asset: dict[str, list[dict[str, Any]]] = {}
    for request in requests:
        requests_by_asset.setdefault(request['asset'], []).append(request)
    for values in requests_by_asset.values():
        values.sort(key=lambda row: (row['exec_ts'], row['request_index']))

    prints = sorted(public_prints, key=lambda row: int(row['timestamp']))
    activated: dict[str, int] = {asset: 0 for asset in requests_by_asset}
    pending: dict[str, list[dict[str, Any]]] = {asset: [] for asset in requests_by_asset}
    positions: dict[str, dict[str, float]] = {}
    cash = 0.0
    fees = 0.0
    realized_pnl = 0.0
    entry_fills = 0
    exit_fills = 0
    entry_shares = 0.0
    exit_shares = 0.0
    entry_notional = 0.0
    exit_notional = 0.0
    completed_exits = 0
    winning_exits = 0
    losing_exits = 0
    peak_inventory_cost = 0.0
    fill_samples = []

    for public_print in prints:
        asset = str(public_print['asset'])
        if asset not in requests_by_asset:
            continue
        ts = float(public_print['timestamp'])
        asset_requests = requests_by_asset[asset]
        cursor = activated[asset]
        while cursor < len(asset_requests) and asset_requests[cursor]['exec_ts'] <= ts + EPS:
            pending[asset].append(asset_requests[cursor])
            cursor += 1
        activated[asset] = cursor
        pending[asset] = [request for request in pending[asset]
                          if request['exec_ts'] + float(max_wait) >= ts - EPS]
        capacity = float(public_print['size']) * float(participation)
        if capacity <= EPS:
            continue
        for request in pending[asset]:
            if capacity <= EPS:
                break
            if request['remaining'] <= EPS:
                continue
            side = request['side']
            if side == 'BUY':
                if public_print['side'] != 'SELL':
                    continue
                if float(public_print['price']) > request['limit'] + EPS:
                    continue
                fill_price = request['limit']
            else:
                if public_print['side'] != 'BUY':
                    continue
                if float(public_print['price']) < request['limit'] - EPS:
                    continue
                fill_price = request['limit']
                position = positions.get(asset)
                if position is None or position['shares'] <= EPS:
                    continue
                capacity = min(capacity, position['shares'])
            shares = min(request['remaining'], capacity)
            if shares <= EPS:
                continue
            notional = shares * fill_price
            fee = notional * float(fee_bps) / 10_000.0
            if side == 'BUY':
                cash -= notional + fee
                fees += fee
                entry_shares += shares
                entry_notional += notional
                request['filled'] += shares
                request['fill_events'] += 1
                if request['filled'] == shares:
                    entry_fills += 1
                position = positions.setdefault(asset, {'shares': 0.0, 'cost': 0.0})
                position['shares'] += shares
                position['cost'] += notional + fee
            else:
                position = positions[asset]
                available = position['shares']
                shares = min(shares, available)
                notional = shares * fill_price
                fee = notional * float(fee_bps) / 10_000.0
                average_cost = position['cost'] / available
                cost_removed = average_cost * shares
                pnl = notional - fee - cost_removed
                cash += notional - fee
                fees += fee
                exit_shares += shares
                exit_notional += notional
                realized_pnl += pnl
                completed_exits += 1
                winning_exits += int(pnl > EPS)
                losing_exits += int(pnl < -EPS)
                request['filled'] += shares
                request['fill_events'] += 1
                if request['filled'] == shares:
                    exit_fills += 1
                position['shares'] -= shares
                position['cost'] -= cost_removed
                if position['shares'] <= EPS:
                    positions.pop(asset, None)
            request['remaining'] -= shares
            capacity -= shares
            peak_inventory_cost = max(
                peak_inventory_cost,
                sum(float(value['cost']) for value in positions.values()))
            if len(fill_samples) < 10:
                fill_samples.append({
                    'ts': int(ts), 'asset': asset, 'side': side,
                    'shares': shares, 'price': fill_price,
                    'print_price': float(public_print['price']),
                    'target_tx': request['target_tx'],
                })

    token_index = {
        token_id: token_row
        for token_map in markets.values()
        for token_id, token_row in token_map.items()
    }
    settlement_payout = 0.0
    unresolved_shares = 0.0
    unresolved_cost = 0.0
    for asset, position in sorted(positions.items()):
        if position['shares'] <= EPS:
            continue
        token_row = token_index.get(asset) or {}
        if token_row.get('settled') is True and token_row.get('winner') in (True, False):
            if token_row.get('winner') is True:
                settlement_payout += position['shares']
        else:
            unresolved_shares += position['shares']
            unresolved_cost += position['cost']

    net_lower = cash + settlement_payout
    return {
        'strategy': strategy,
        'entry_delay': float(entry_delay),
        'exit_delay': float(exit_delay),
        'max_wait': float(max_wait),
        'participation': float(participation),
        'entry_slippage': float(entry_slippage),
        'exit_slippage': float(exit_slippage),
        'copy_fraction': float(copy_fraction),
        'fee_bps': float(fee_bps),
        'max_stake': None if max_stake is None else float(max_stake),
        'entry_requests': sum(request['side'] == 'BUY' for request in requests),
        'exit_requests': sum(request['side'] == 'SELL' for request in requests),
        'entry_fills': entry_fills,
        'exit_fills': exit_fills,
        'entry_shares': entry_shares,
        'exit_shares': exit_shares,
        'entry_notional': entry_notional,
        'exit_notional': exit_notional,
        'fees': fees,
        'realized_pnl': realized_pnl,
        'completed_exits': completed_exits,
        'winning_exits': winning_exits,
        'losing_exits': losing_exits,
        'settlement_payout': settlement_payout,
        'unresolved_shares': unresolved_shares,
        'unresolved_cost': unresolved_cost,
        'peak_inventory_cost': peak_inventory_cost,
        'net_pnl': net_lower,
        'net_pnl_lower': net_lower,
        'net_pnl_upper': net_lower + unresolved_shares,
        'return_on_entry_notional': net_lower / entry_notional if entry_notional else None,
        'unfilled_entries': sum(request['side'] == 'BUY' and request['remaining'] > EPS
                               for request in requests),
        'zero_fill_entries': sum(request['side'] == 'BUY' and request['filled'] <= EPS
                                 for request in requests),
        'partial_entries': sum(request['side'] == 'BUY' and EPS < request['filled']
                               and request['remaining'] > EPS for request in requests),
        'unfilled_exits': sum(request['side'] == 'SELL' and request['remaining'] > EPS
                              for request in requests),
        'fill_samples': fill_samples,
    }


def run_grid(target_trades: list[dict[str, Any]],
             public_prints: list[dict[str, Any]],
             markets: dict[str, dict[str, dict[str, Any]]], *,
             strategies: Iterable[str], entry_delays: Iterable[float],
             exit_delays: Iterable[float], slippages: Iterable[float],
             participations: Iterable[float], max_wait: float,
             copy_fraction: float, fee_bps: float,
             max_stake: float | None) -> list[dict[str, Any]]:
    results = []
    for strategy in strategies:
        for entry_delay in entry_delays:
            for exit_delay in exit_delays:
                for slippage in slippages:
                    for participation in participations:
                        results.append(replay_public_tape(
                            target_trades, public_prints, markets,
                            strategy=strategy, entry_delay=float(entry_delay),
                            exit_delay=float(exit_delay), max_wait=max_wait,
                            participation=float(participation),
                            entry_slippage=float(slippage),
                            exit_slippage=float(slippage),
                            copy_fraction=copy_fraction, fee_bps=fee_bps,
                            max_stake=max_stake))
    return results


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        json.dump(value, fh, indent=2, sort_keys=True)
        fh.write('\n')
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activity', action='append', required=True)
    parser.add_argument('--prints', action='append', required=True)
    parser.add_argument('--markets', action='append', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--strategy', action='append', choices=['follow', 'hold'],
                        default=None)
    parser.add_argument('--entry-delays', type=float, nargs='+', default=[0, 5, 15, 30])
    parser.add_argument('--exit-delays', type=float, nargs='+', default=[0, 5, 15, 30])
    parser.add_argument('--slippages', type=float, nargs='+', default=[0, .005, .01])
    parser.add_argument('--participations', type=float, nargs='+', default=[.05, .1, .25])
    parser.add_argument('--max-wait', type=float, default=300.0)
    parser.add_argument('--copy-fraction', type=float, default=1.0)
    parser.add_argument('--fee-bps', type=float, default=0.0)
    parser.add_argument('--max-stake', type=float, default=None)
    parser.add_argument('--outcome', action='append', default=None)
    parser.add_argument('--min-entry-price', type=float, default=None)
    parser.add_argument('--max-entry-price', type=float, default=None)
    parser.add_argument('--weather-only', action='store_true')
    args = parser.parse_args()

    trades = filter_trades(
        load_trades(args.activity), outcomes=set(args.outcome) if args.outcome else None,
        min_entry_price=args.min_entry_price,
        max_entry_price=args.max_entry_price,
        weather_only=args.weather_only)
    prints = load_public_prints(args.prints)
    markets = load_markets(args.markets)
    results = run_grid(
        trades, prints, markets, strategies=args.strategy or ['follow', 'hold'],
        entry_delays=args.entry_delays, exit_delays=args.exit_delays,
        slippages=args.slippages, participations=args.participations,
        max_wait=args.max_wait, copy_fraction=args.copy_fraction,
        fee_bps=args.fee_bps, max_stake=args.max_stake)
    document = {
        'schema_version': 1,
        'kind': 'wallet_public_tape_replay',
        'trade_count': len(trades),
        'public_print_count': len(prints),
        'market_condition_count': len(markets),
        'filters': {
            'outcomes': args.outcome,
            'min_entry_price': args.min_entry_price,
            'max_entry_price': args.max_entry_price,
            'weather_only': args.weather_only,
        },
        'scenario_count': len(results),
        'results': results,
    }
    output = Path(args.output_dir) / 'RESULTS.json'
    _write_json(output, document)
    best = max(results, key=lambda row: row['net_pnl_lower']) if results else None
    print(json.dumps({
        'output': str(output), 'trade_count': len(trades),
        'public_print_count': len(prints), 'scenario_count': len(results),
        'best_scenario': best,
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
