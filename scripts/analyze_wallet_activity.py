#!/usr/bin/env python3
"""Summarize observed wallet economics and fill-level behavior from local data."""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import re
import statistics
from pathlib import Path
from typing import Any, Iterable

from replay_wallet_copy import load_markets

BANDS = [
    (0.0, 0.50, '<0.50'), (0.50, 0.80, '0.50-0.80'),
    (0.80, 0.90, '0.80-0.90'), (0.90, 0.95, '0.90-0.95'),
    (0.95, 0.97, '0.95-0.97'), (0.97, 0.98, '0.97-0.98'),
    (0.98, 0.99, '0.98-0.99'), (0.99, 1.0000001, '0.99-1.00'),
]


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _effective_price(row: dict[str, Any]) -> float:
    size = _finite(row.get('size')) or 0.0
    usdc = _finite(row.get('usdcSize'))
    if usdc is not None and size > 0 and 0 <= usdc / size <= 1:
        return usdc / size
    return float(row.get('price') or 0.0)


def _city(title: str) -> str:
    match = re.search(r'\bin (.+?) be\b', title or '')
    return match.group(1) if match else 'Other'


def _quantile(values: Iterable[float], fraction: float) -> float | None:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return None
    position = (len(ordered) - 1) * float(fraction)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def load_activity(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    rows = []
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
                rows.append(row)
    rows.sort(key=lambda row: int(row.get('timestamp') or 0))
    return rows


def summarize_wallet(activity: Iterable[dict[str, Any]],
                     markets: dict[str, dict[str, dict[str, Any]]], *,
                     resolution_times: dict[str, int] | None = None) -> dict[str, Any]:
    rows = list(activity)
    trades = [row for row in rows if row.get('type') == 'TRADE'
              and row.get('side') in {'BUY', 'SELL'}]
    by_condition: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for trade in trades:
        by_condition[str(trade.get('conditionId') or '').lower()].append(trade)

    condition_rows = []
    condition_payouts: dict[str, float] = {}
    daily: dict[str, float] = collections.defaultdict(float)
    city_rows: dict[str, dict[str, float]] = collections.defaultdict(
        lambda: {'conditions': 0, 'volume': 0.0, 'pnl': 0.0, 'buy_orders': 0})
    token_index = {
        token_id: token_row
        for token_map in markets.values()
        for token_id, token_row in token_map.items()
    }
    unresolved_shares_total = 0.0
    unresolved_cost_total = 0.0
    buy_notional_total = 0.0
    sell_notional_total = 0.0
    for condition, condition_trades in by_condition.items():
        trade_cash = 0.0
        volume = 0.0
        balances: dict[str, float] = collections.defaultdict(float)
        cost_by_asset: dict[str, float] = collections.defaultdict(float)
        buy_shares_by_asset: dict[str, float] = collections.defaultdict(float)
        buy_count = 0
        for trade in condition_trades:
            shares = float(trade['size'])
            usdc = float(trade.get('usdcSize') or 0.0)
            asset = str(trade.get('asset') or '')
            if trade['side'] == 'BUY':
                trade_cash -= usdc
                buy_notional_total += usdc
                balances[asset] += shares
                cost_by_asset[asset] += usdc
                buy_shares_by_asset[asset] += shares
                buy_count += 1
            else:
                trade_cash += usdc
                sell_notional_total += usdc
                balances[asset] -= shares
            volume += usdc

        payout = 0.0
        unresolved_shares = 0.0
        unresolved_cost = 0.0
        for asset, shares in balances.items():
            if shares <= 1e-8:
                continue
            token_row = token_index.get(asset) or {}
            settled = token_row.get('settled') is True
            if settled and token_row.get('winner') in (True, False):
                if token_row.get('winner') is True:
                    payout += shares
            else:
                unresolved_shares += shares
                bought = buy_shares_by_asset.get(asset, 0.0)
                unresolved_cost += (cost_by_asset.get(asset, 0.0) * shares / bought
                                    if bought > 0 else 0.0)
        pnl = trade_cash + payout
        condition_payouts[condition] = payout
        unresolved_shares_total += unresolved_shares
        unresolved_cost_total += unresolved_cost
        title = str(condition_trades[0].get('title') or '')
        city = _city(title)
        day = dt.datetime.fromtimestamp(
            max(int(trade['timestamp']) for trade in condition_trades),
            dt.timezone.utc).date().isoformat()
        daily[day] += pnl
        city_stat = city_rows[city]
        city_stat['conditions'] += 1
        city_stat['volume'] += volume
        city_stat['pnl'] += pnl
        city_stat['buy_orders'] += buy_count
        condition_rows.append({
            'condition': condition,
            'city': city,
            'title': title,
            'trades': len(condition_trades),
            'volume': volume,
            'pnl': pnl,
            'unresolved_shares': unresolved_shares,
        })

    # Buy-and-hold economics at the individual outcome-token level.
    buy_positions: dict[str, dict[str, Any]] = {}
    for trade in trades:
        if trade['side'] != 'BUY':
            continue
        asset = str(trade.get('asset') or '')
        shares = float(trade['size'])
        post = buy_positions.setdefault(asset, {
            'condition': str(trade.get('conditionId') or '').lower(),
            'shares': 0.0, 'cost': 0.0,
        })
        post['shares'] += shares
        post['cost'] += float(trade.get('usdcSize') or 0.0)
    band_hold_pnl = {label: 0.0 for _, _, label in BANDS}
    band_hold_cost = {label: 0.0 for _, _, label in BANDS}
    band_hold_wins = {label: 0 for _, _, label in BANDS}
    band_hold_tokens = {label: 0 for _, _, label in BANDS}
    for asset, position in buy_positions.items():
        if position['shares'] <= 0:
            continue
        token_row = token_index.get(asset) or {}
        if token_row.get('settled') is not True or token_row.get('winner') not in (True, False):
            continue
        vwap = position['cost'] / position['shares']
        label = next(label for low, high, label in BANDS if low <= vwap <= high)
        payout = position['shares'] if token_row.get('winner') is True else 0.0
        pnl = payout - position['cost']
        band_hold_pnl[label] += pnl
        band_hold_cost[label] += position['cost']
        band_hold_wins[label] += int(pnl > 0)
        band_hold_tokens[label] += 1

    # FIFO round trips provide holding-time and spread evidence.
    lots: dict[str, collections.deque] = collections.defaultdict(collections.deque)
    holds = []
    spreads = []
    for trade in trades:
        asset = str(trade.get('asset') or '')
        shares = float(trade['size'])
        price = _effective_price(trade)
        if trade['side'] == 'BUY':
            lots[asset].append([int(trade['timestamp']), shares, price])
            continue
        remaining = shares
        while remaining > 1e-12 and lots[asset]:
            lot = lots[asset][0]
            matched = min(remaining, lot[1])
            holds.append(int(trade['timestamp']) - lot[0])
            spreads.append(price - lot[2])
            lot[1] -= matched
            remaining -= matched
            if lot[1] <= 1e-12:
                lots[asset].popleft()

    cash_daily = None
    realized_green_days = None
    realized_red_days = None
    if resolution_times is not None:
        cash_by_day: dict[str, float] = collections.defaultdict(float)
        for trade in trades:
            day = dt.datetime.fromtimestamp(
                int(trade['timestamp']), dt.timezone.utc).date().isoformat()
            usdc = float(trade.get('usdcSize') or 0.0)
            cash_by_day[day] += usdc if trade['side'] == 'SELL' else -usdc
        for row in rows:
            if row.get('type') not in {'TAKER_REBATE', 'MAKER_REBATE'}:
                continue
            day = dt.datetime.fromtimestamp(
                int(row['timestamp']), dt.timezone.utc).date().isoformat()
            cash_by_day[day] += float(row.get('usdcSize') or 0.0)
        for condition, payout in condition_payouts.items():
            closed = resolution_times.get(condition)
            if closed is None or payout <= 0:
                continue
            day = dt.datetime.fromtimestamp(int(closed), dt.timezone.utc).date().isoformat()
            cash_by_day[day] += payout
        cash_daily = [{'date': day, 'pnl': pnl}
                      for day, pnl in sorted(cash_by_day.items())]
        realized_green_days = sum(row['pnl'] > 0 for row in cash_daily)
        realized_red_days = sum(row['pnl'] < 0 for row in cash_daily)

    pnls = [row['pnl'] for row in condition_rows]
    positives = [value for value in pnls if value > 0]
    negatives = [value for value in pnls if value < 0]
    return {
        'activity_rows': len(rows),
        'trade_count': len(trades),
        'condition_count': len(condition_rows),
        'condition_pnl': sum(pnls),
        'positive_conditions': len(positives),
        'negative_conditions': len(negatives),
        'positive_pnl_sum': sum(positives),
        'negative_pnl_sum': sum(negatives),
        'mean_condition_pnl': sum(pnls) / len(pnls) if pnls else None,
        'median_condition_pnl': statistics.median(pnls) if pnls else None,
        'mean_win': sum(positives) / len(positives) if positives else None,
        'mean_loss': sum(negatives) / len(negatives) if negatives else None,
        'largest_condition_share_of_positive': (max(positives) / sum(positives)
                                                 if positives else None),
        'buy_notional': buy_notional_total,
        'sell_notional': sell_notional_total,
        'turnover': buy_notional_total + sell_notional_total,
        'trade_cash': sell_notional_total - buy_notional_total,
        'rebate_cash': sum(float(row.get('usdcSize') or 0.0) for row in rows
                           if row.get('type') in {'TAKER_REBATE', 'MAKER_REBATE'}),
        'redeem_cash': sum(float(row.get('usdcSize') or 0.0) for row in rows
                           if row.get('type') == 'REDEEM'),
        'unresolved_shares': unresolved_shares_total,
        'unresolved_cost': unresolved_cost_total,
        'fifo_matches': len(holds),
        'median_hold_seconds': statistics.median(holds) if holds else None,
        'hold_seconds_p10': _quantile(holds, .10),
        'hold_seconds_p90': _quantile(holds, .90),
        'hold_seconds_p99': _quantile(holds, .99),
        'hold_within_10s': sum(value <= 10 for value in holds),
        'hold_within_60s': sum(value <= 60 for value in holds),
        'median_spread': statistics.median(spreads) if spreads else None,
        'spread_p10': _quantile(spreads, .10),
        'spread_p90': _quantile(spreads, .90),
        'band_hold_pnl': band_hold_pnl,
        'band_hold_cost': band_hold_cost,
        'band_hold_wins': band_hold_wins,
        'band_hold_tokens': band_hold_tokens,
        'daily': [{'date': day, 'pnl': pnl} for day, pnl in sorted(daily.items())],
        'green_days': sum(pnl > 0 for pnl in daily.values()),
        'red_days': sum(pnl < 0 for pnl in daily.values()),
        'cash_daily': cash_daily,
        'realized_green_days': realized_green_days,
        'realized_red_days': realized_red_days,
        'cities': dict(city_rows),
        'worst_conditions': sorted(condition_rows, key=lambda row: row['pnl'])[:10],
        'best_conditions': sorted(condition_rows, key=lambda row: row['pnl'], reverse=True)[:10],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activity', action='append', required=True)
    parser.add_argument('--markets', action='append', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--resolution-times', default=None)
    args = parser.parse_args()
    resolution_times = None
    if args.resolution_times:
        document = json.loads(Path(args.resolution_times).read_text(encoding='utf-8'))
        resolution_times = {str(key).lower(): int(value)
                            for key, value in (document.get('times') or {}).items()}
    result = summarize_wallet(
        load_activity(args.activity), load_markets(args.markets),
        resolution_times=resolution_times)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n',
                    encoding='utf-8')
    print(json.dumps({
        'output': str(path),
        'trade_count': result['trade_count'],
        'condition_count': result['condition_count'],
        'condition_pnl': result['condition_pnl'],
        'green_days': result['green_days'],
        'red_days': result['red_days'],
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
