#!/usr/bin/env python3
"""Replay a wallet's observed public fills under causal copy assumptions.

Signals are the wallet's own BUY/SELL prints.  Our simulated orders execute
after configurable latency at the observed price plus an explicit adverse
slippage.  ``follow`` also copies observed SELLs; ``hold`` ignores them and
settles residual inventory from official winner flags.  This is a local
counterfactual, not proof of fillability, queue priority, or live profit.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _canonical(row: dict[str, Any]) -> str:
    return json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False)


def load_trades(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    trades: list[dict[str, Any]] = []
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
                    raise ValueError(f'{path}:{line_number}: row is not an object')
                if row.get('type') != 'TRADE':
                    continue
                key = _canonical(row)
                if key in seen:
                    continue
                seen.add(key)
                ts = _finite(row.get('timestamp'))
                size = _finite(row.get('size'))
                price = _finite(row.get('price'))
                usdc_size = _finite(row.get('usdcSize'))
                side = str(row.get('side') or '').upper()
                asset = str(row.get('asset') or '')
                cond = str(row.get('conditionId') or '').lower()
                if None in (ts, size, price) or size <= 0 or not asset or not cond:
                    raise ValueError(f'{path}:{line_number}: invalid trade fields')
                if side not in {'BUY', 'SELL'}:
                    raise ValueError(f'{path}:{line_number}: unsupported side {side!r}')
                if price < 0 or price > 1:
                    raise ValueError(f'{path}:{line_number}: price out of range')
                effective_price = (usdc_size / size
                                   if usdc_size is not None and size > 0
                                   and 0 <= usdc_size / size <= 1 else price)
                trades.append({**row, 'timestamp': int(ts), 'size': size,
                               'price': price, 'effective_price': effective_price,
                               'side': side, 'asset': asset,
                               'conditionId': cond})
    trades.sort(key=lambda row: int(row['timestamp']))
    return trades


def load_markets(paths: Iterable[str | Path]) -> dict[str, dict[str, dict[str, Any]]]:
    markets: dict[str, dict[str, dict[str, Any]]] = {}
    conflicts: set[tuple[str, str]] = set()
    for path in paths:
        with open(path, encoding='utf-8') as fh:
            for line_number, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    wrapper = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f'{path}:{line_number}: invalid JSON') from exc
                if not isinstance(wrapper, dict):
                    raise ValueError(f'{path}:{line_number}: row is not an object')
                if wrapper.get('ok') is False:
                    continue
                market = wrapper.get('market') if isinstance(wrapper.get('market'), dict) else wrapper
                cond = str(market.get('condition_id') or wrapper.get('condition_id') or '').lower()
                tokens = market.get('tokens')
                if not cond or not isinstance(tokens, list):
                    continue
                token_map = markets.setdefault(cond, {})
                winner_true_count = sum(token.get('winner') is True
                                        for token in tokens if isinstance(token, dict))
                market_settled = winner_true_count == 1
                for token in tokens:
                    if not isinstance(token, dict):
                        continue
                    token_id = str(token.get('token_id') or '')
                    if not token_id:
                        continue
                    winner = token.get('winner')
                    if winner not in (True, False, None):
                        winner = None
                    normalized = {
                        'outcome': token.get('outcome'),
                        'winner': winner,
                        'settled': market_settled,
                        'price': _finite(token.get('price')),
                    }
                    previous = token_map.get(token_id)
                    if previous is not None and previous != normalized:
                        conflicts.add((cond, token_id))
                    token_map[token_id] = normalized
    for cond, token_id in conflicts:
        markets[cond][token_id]['winner'] = None
    return markets


def _is_weather_trade(row: dict[str, Any]) -> bool:
    text = f"{row.get('eventSlug') or ''} {row.get('title') or ''} {row.get('slug') or ''}".lower()
    return any(token in text for token in ('temperature', 'highest-temp', 'lowest-temp'))


def filter_trades(trades: Iterable[dict[str, Any]], *, outcomes: set[str] | None = None,
                  min_entry_price: float | None = None,
                  max_entry_price: float | None = None,
                  weather_only: bool = False) -> list[dict[str, Any]]:
    """Filter entries while preserving all SELL signals for held positions."""
    normalized_outcomes = None if outcomes is None else {str(value).lower() for value in outcomes}
    out = []
    for row in sorted(trades, key=lambda item: int(item['timestamp'])):
        if row['side'] == 'BUY':
            if normalized_outcomes is not None and str(row.get('outcome') or '').lower() not in normalized_outcomes:
                continue
            price = float(row.get('effective_price', row['price']))
            if min_entry_price is not None and price < float(min_entry_price):
                continue
            if max_entry_price is not None and price > float(max_entry_price):
                continue
            if weather_only and not _is_weather_trade(row):
                continue
        out.append(row)
    return out


def replay_trades(trades: Iterable[dict[str, Any]],
                  markets: dict[str, dict[str, dict[str, Any]]], *,
                  strategy: str,
                  entry_delay: float,
                  exit_delay: float,
                  entry_slippage: float,
                  exit_slippage: float,
                  copy_fraction: float,
                  fee_bps: float,
                  max_stake: float | None = None) -> dict[str, Any]:
    if strategy not in {'follow', 'hold'}:
        raise ValueError('strategy must be follow or hold')
    for name, value in (
        ('entry_delay', entry_delay), ('exit_delay', exit_delay),
        ('entry_slippage', entry_slippage), ('exit_slippage', exit_slippage),
        ('copy_fraction', copy_fraction), ('fee_bps', fee_bps),
    ):
        if not math.isfinite(float(value)) or float(value) < 0:
            raise ValueError(f'{name} must be nonnegative')
    if max_stake is not None and (not math.isfinite(float(max_stake)) or float(max_stake) <= 0):
        raise ValueError('max_stake must be positive')

    ordered = sorted(trades, key=lambda row: int(row['timestamp']))
    orders = []
    signal_counts = {'BUY': 0, 'SELL': 0}
    for index, trade in enumerate(ordered):
        side = str(trade['side']).upper()
        signal_counts[side] += 1
        if strategy == 'hold' and side == 'SELL':
            continue
        delay = float(entry_delay if side == 'BUY' else exit_delay)
        orders.append((int(trade['timestamp']) + delay, index, trade))
    orders.sort(key=lambda item: (item[0], item[1]))

    cash = 0.0
    min_cash = 0.0
    fees = 0.0
    buy_notional = 0.0
    sell_notional = 0.0
    buy_fills = 0
    sell_fills = 0
    skipped_sells = 0
    positions: dict[str, dict[str, float]] = {}
    realized_pnl = 0.0
    completed_exits = 0
    winning_exits = 0
    losing_exits = 0
    exit_details: list[dict[str, Any]] = []
    peak_inventory_cost = 0.0

    for exec_ts, _index, trade in orders:
        side = trade['side']
        asset = trade['asset']
        cond = trade['conditionId']
        target_size = float(trade['size']) * float(copy_fraction)
        target_price = float(trade.get('effective_price', trade['price']))
        if target_size <= 0:
            continue
        if side == 'BUY':
            fill_price = min(1.0, target_price + float(entry_slippage))
            shares = target_size
            if max_stake is not None:
                shares = min(shares, float(max_stake) / fill_price) if fill_price > 0 else 0.0
            if shares <= 0:
                continue
            notional = shares * fill_price
            fee = notional * float(fee_bps) / 10_000.0
            cash -= notional + fee
            min_cash = min(min_cash, cash)
            buy_notional += notional
            fees += fee
            buy_fills += 1
            position = positions.setdefault(asset, {'shares': 0.0, 'cost': 0.0})
            position['shares'] += shares
            position['cost'] += notional + fee
            peak_inventory_cost = max(peak_inventory_cost,
                                      sum(float(p['cost']) for p in positions.values()))
            continue

        position = positions.get(asset)
        if position is None or position['shares'] <= 1e-12:
            skipped_sells += 1
            continue
        available = float(position['shares'])
        shares = min(target_size, available)
        fill_price = max(0.0, target_price - float(exit_slippage))
        notional = shares * fill_price
        fee = notional * float(fee_bps) / 10_000.0
        avg_cost = position['cost'] / available
        cost_removed = avg_cost * shares
        pnl = notional - fee - cost_removed
        cash += notional - fee
        min_cash = min(min_cash, cash)
        sell_notional += notional
        fees += fee
        sell_fills += 1
        realized_pnl += pnl
        completed_exits += 1
        winning_exits += int(pnl > 1e-12)
        losing_exits += int(pnl < -1e-12)
        position['shares'] = available - shares
        position['cost'] -= cost_removed
        if position['shares'] <= 1e-12:
            positions.pop(asset, None)
        peak_inventory_cost = max(peak_inventory_cost,
                                  sum(float(p['cost']) for p in positions.values()))
        exit_details.append({
            'ts': exec_ts, 'condition': cond, 'asset': asset,
            'shares': shares, 'price': fill_price, 'pnl': pnl,
            'target_tx': trade.get('transactionHash'),
        })

    token_index = {
        token_id: token_row
        for token_map in markets.values()
        for token_id, token_row in token_map.items()
    }
    settlement_payout = 0.0
    settled_shares = 0.0
    unresolved_shares = 0.0
    unresolved_cost = 0.0
    unresolved_positions = []
    for asset, position in sorted(positions.items()):
        shares = max(0.0, float(position['shares']))
        if shares <= 1e-12:
            continue
        token_row = token_index.get(asset)
        winner = None if token_row is None else token_row.get('winner')
        settled = bool(token_row and token_row.get('settled', True) is True)
        if settled and winner in (True, False):
            payout = shares if winner else 0.0
            settlement_payout += payout
            settled_shares += shares
        else:
            unresolved_shares += shares
            unresolved_cost += float(position['cost'])
            unresolved_positions.append({
                'asset': asset,
                'shares': shares,
                'cost': float(position['cost']),
            })

    net_lower = cash + settlement_payout
    net_upper = net_lower + unresolved_shares
    return {
        'strategy': strategy,
        'entry_delay': float(entry_delay),
        'exit_delay': float(exit_delay),
        'entry_slippage': float(entry_slippage),
        'exit_slippage': float(exit_slippage),
        'copy_fraction': float(copy_fraction),
        'fee_bps': float(fee_bps),
        'max_stake': None if max_stake is None else float(max_stake),
        'signal_buys': signal_counts['BUY'],
        'signal_sells': signal_counts['SELL'],
        'buy_fills': buy_fills,
        'sell_fills': sell_fills,
        'skipped_sells': skipped_sells,
        'buy_notional': buy_notional,
        'sell_notional': sell_notional,
        'fees': fees,
        'realized_pnl': realized_pnl,
        'completed_exits': completed_exits,
        'winning_exits': winning_exits,
        'losing_exits': losing_exits,
        'settlement_payout': settlement_payout,
        'peak_capital': max(0.0, -min_cash),
        'peak_inventory_cost': peak_inventory_cost,
        'settled_shares': settled_shares,
        'residual_shares': unresolved_shares,
        'open_shares_at_end': sum(max(0.0, float(p['shares'])) for p in positions.values()),
        'unresolved_shares': unresolved_shares,
        'unresolved_cost': unresolved_cost,
        'unresolved_positions': unresolved_positions,
        'net_pnl': net_lower,
        'net_pnl_lower': net_lower,
        'net_pnl_upper': net_upper,
        'return_on_buy_notional': (net_lower / buy_notional) if buy_notional else None,
        'exit_details_sample': exit_details[:5],
    }


def run_grid(trades: list[dict[str, Any]],
             markets: dict[str, dict[str, dict[str, Any]]], *,
             strategies: Iterable[str], delays: Iterable[float],
             slippages: Iterable[float], copy_fraction: float,
             fee_bps: float, max_stake: float | None,
             entry_delays: Iterable[float] | None = None,
             exit_delays: Iterable[float] | None = None) -> list[dict[str, Any]]:
    entry_values = list(entry_delays if entry_delays is not None else delays)
    exit_values = list(exit_delays if exit_delays is not None else delays)
    results = []
    for strategy in strategies:
        for entry_delay in entry_values:
            for exit_delay in exit_values:
                for slippage in slippages:
                    result = replay_trades(
                        trades, markets, strategy=strategy,
                        entry_delay=float(entry_delay), exit_delay=float(exit_delay),
                    entry_slippage=float(slippage),
                    exit_slippage=float(slippage),
                    copy_fraction=float(copy_fraction),
                        fee_bps=float(fee_bps), max_stake=max_stake)
                    results.append(result)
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
    parser.add_argument('--markets', action='append', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--strategy', action='append', choices=['follow', 'hold'],
                        default=None)
    parser.add_argument('--delays', type=float, nargs='+', default=[0, 1, 5, 15, 60])
    parser.add_argument('--entry-delays', type=float, nargs='+', default=None)
    parser.add_argument('--exit-delays', type=float, nargs='+', default=None)
    parser.add_argument('--slippages', type=float, nargs='+', default=[0, .005, .01])
    parser.add_argument('--copy-fraction', type=float, default=1.0)
    parser.add_argument('--fee-bps', type=float, default=0.0)
    parser.add_argument('--max-stake', type=float, default=None)
    parser.add_argument('--outcome', action='append', default=None)
    parser.add_argument('--min-entry-price', type=float, default=None)
    parser.add_argument('--max-entry-price', type=float, default=None)
    parser.add_argument('--weather-only', action='store_true')
    args = parser.parse_args()

    trades = load_trades(args.activity)
    trades = filter_trades(
        trades, outcomes=set(args.outcome) if args.outcome else None,
        min_entry_price=args.min_entry_price,
        max_entry_price=args.max_entry_price,
        weather_only=args.weather_only)
    markets = load_markets(args.markets)
    strategies = args.strategy or ['follow', 'hold']
    results = run_grid(
        trades, markets, strategies=strategies, delays=args.delays,
        slippages=args.slippages, copy_fraction=args.copy_fraction,
        fee_bps=args.fee_bps, max_stake=args.max_stake,
        entry_delays=args.entry_delays, exit_delays=args.exit_delays)
    output_dir = Path(args.output_dir)
    document = {
        'schema_version': 1,
        'kind': 'wallet_copy_replay',
        'trade_count': len(trades),
        'market_condition_count': len(markets),
        'scenario_count': len(results),
        'filters': {
            'outcomes': args.outcome,
            'min_entry_price': args.min_entry_price,
            'max_entry_price': args.max_entry_price,
            'weather_only': args.weather_only,
        },
        'results': results,
    }
    _write_json(output_dir / 'RESULTS.json', document)
    best = max(results, key=lambda row: float(row['net_pnl_lower'])) if results else None
    print(json.dumps({
        'output': str(output_dir / 'RESULTS.json'),
        'trade_count': len(trades),
        'market_condition_count': len(markets),
        'scenario_count': len(results),
        'best_scenario': best,
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
