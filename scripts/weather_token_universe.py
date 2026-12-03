#!/usr/bin/env python3
"""Build the full active-weather CLOB token universe and deterministic shards."""
from __future__ import annotations

import hashlib
import json
import math
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

# Frozen V4 collection policy.  This is deliberately narrower than the
# Polymarket 'weather' tag: replay loads `--family highest` and never uses
# lower-temperature/precipitation/snow markets in the current strategy.
BACKTEST_FAMILY_TOKEN = 'highest-temperature'
BACKTEST_MIN_VOL24 = 500.0


def is_backtest_market(row: dict[str, Any]) -> bool:
    """Return whether a persisted market belongs to the active V4 collection set."""
    if not isinstance(row, dict):
        return False
    if BACKTEST_FAMILY_TOKEN not in str(row.get('slug') or ''):
        return False
    try:
        volume = float(row.get('vol24') or 0)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(volume) and volume >= BACKTEST_MIN_VOL24


def _decimal_str(value: Any, *, field: str) -> str:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f'invalid {field}') from exc
    if not number.is_finite():
        raise ValueError(f'invalid {field}')
    return format(number.normalize(), 'f') if number != 0 else '0'


def _finite_float(value: Any, *, field: str, default: Any = 0) -> float:
    if value is None:
        value = default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'invalid {field}') from exc
    if not math.isfinite(number) or number < 0:
        raise ValueError(f'invalid {field}')
    return number


def _fee_schedule(market: dict[str, Any]) -> dict[str, Any]:
    """Validate and copy the market's point-in-time fee schedule.

    A missing schedule is unknown, not zero.  Only an explicit
    ``feesEnabled=false`` market is allowed to synthesize a zero schedule.
    """
    raw = market.get('feeSchedule')
    enabled = market.get('feesEnabled')
    if raw is None:
        if enabled is False:
            return {
                'rate': 0.0,
                'exponent': 0,
                'takerOnly': True,
                'rebateRate': 0.0,
                'feesEnabled': False,
                'source': 'feesEnabled=false',
            }
        raise ValueError('missing fee schedule')
    if not isinstance(raw, dict):
        raise ValueError('fee schedule must be an object')
    schedule = dict(raw)
    if enabled is not None and not isinstance(enabled, bool):
        raise ValueError('invalid feesEnabled')
    if enabled is not None:
        schedule['feesEnabled'] = enabled
    if 'rate' not in schedule or schedule.get('rate') is None:
        raise ValueError('fee schedule rate is required')
    rate = _finite_float(schedule.get('rate'), field='fee schedule rate')
    if enabled is False and rate != 0:
        raise ValueError('feesEnabled=false contradicts nonzero fee schedule rate')
    if rate > 1:
        raise ValueError('fee schedule rate must be within [0, 1]')
    try:
        exponent = float(schedule.get('exponent'))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('invalid fee schedule exponent') from exc
    if (not math.isfinite(exponent) or exponent < 0 or exponent > 16
            or exponent != int(exponent)):
        raise ValueError('invalid fee schedule exponent')
    taker_only = schedule.get('takerOnly', schedule.get('taker_only'))
    if not isinstance(taker_only, bool):
        raise ValueError('invalid fee schedule takerOnly')
    rebate = schedule.get('rebateRate', schedule.get('rebate_rate'))
    if rebate is not None:
        rebate = _finite_float(rebate, field='fee schedule rebateRate')
        if rebate > 1:
            raise ValueError('fee schedule rebateRate must be within [0, 1]')
    schedule.update({
        'rate': rate,
        'exponent': int(exponent),
        'takerOnly': taker_only,
    })
    if rebate is not None:
        schedule['rebateRate'] = rebate
    return schedule


def _token_ids(value: Any) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError('clobTokenIds is not valid JSON') from exc
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return []
    tokens = [str(item).strip() if item is not None else '' for item in value]
    return tokens if all(tokens) else []


def build_active_weather_universe(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return both legs of every active, accepting weather market.

    No volume or spread gate is applied. Malformed numeric metadata fails closed;
    structurally absent/inactive market rows are skipped.
    """
    if not isinstance(events, list):
        raise ValueError('events must be a list')
    rows_by_token: dict[str, dict[str, Any]] = {}
    for event in sorted(events, key=lambda item: str(item.get('slug') or '')):
        if not isinstance(event, dict):
            raise ValueError('event must be an object')
        event_slug = str(event.get('slug') or '')
        for market in event.get('markets') or []:
            if not isinstance(market, dict):
                raise ValueError('market must be an object')
            if market.get('active') is not True or market.get('closed') is True:
                continue
            if market.get('acceptingOrders') is False:
                continue
            condition = str(market.get('conditionId') or '').strip().lower()
            if not condition:
                continue
            tokens = _token_ids(market.get('clobTokenIds'))
            if not tokens:
                continue
            tick = _decimal_str(
                market.get('orderPriceMinTickSize') or market.get('tick') or '0.01',
                field='tick_size')
            if Decimal(tick) <= 0 or Decimal(tick) > 1:
                raise ValueError('invalid tick_size')
            min_size = _decimal_str(
                market.get('orderMinSize') or market.get('minOrderSize') or '0',
                field='min_order_size')
            if Decimal(min_size) < 0:
                raise ValueError('invalid min_order_size')
            schedule = _fee_schedule(market)
            volume = _finite_float(market.get('volume24hr'), field='volume24hr')
            for leg, token in zip(('yes', 'no'), tokens):
                row = {
                    'event': event_slug,
                    'condition_id': condition,
                    'token': token,
                    'leg': leg,
                    'market_slug': str(market.get('slug') or ''),
                    'bucket': str(market.get('groupItemTitle') or ''),
                    'tick_size': tick,
                    'min_order_size': min_size,
                    'volume24hr': volume,
                    'end': str(market.get('endDate') or ''),
                    'fee_schedule': schedule,
                    'fees_enabled': market.get('feesEnabled'),
                    'maker_base_fee': market.get('makerBaseFee'),
                    'taker_base_fee': market.get('takerBaseFee'),
                    'source': 'gamma_active_weather',
                }
                existing = rows_by_token.get(token)
                if existing is not None:
                    identity = (existing['condition_id'], existing['leg'])
                    if identity != (condition, leg):
                        raise ValueError(f'conflicting token metadata for {token}')
                    continue
                rows_by_token[token] = row
    return sorted(rows_by_token.values(), key=lambda row: row['token'])


def assign_shards(rows: Iterable[dict[str, Any]], *,
                  max_assets: int = 2_000) -> list[list[dict[str, Any]]]:
    """Deterministically split unique tokens into contiguous capped shards."""
    max_assets = int(max_assets)
    if max_assets <= 0:
        raise ValueError('max_assets must be positive')
    by_token: dict[str, dict[str, Any]] = {}
    for row in rows:
        token = str(row.get('token') or '')
        if not token:
            raise ValueError('row lacks token')
        existing = by_token.get(token)
        if existing is not None and existing != row:
            raise ValueError(f'conflicting row for token {token}')
        by_token[token] = dict(row)
    ordered = [by_token[token] for token in sorted(by_token)]
    return [ordered[index:index + max_assets]
            for index in range(0, len(ordered), max_assets)]


def universe_digest(rows: Iterable[dict[str, Any]]) -> str:
    """SHA-256 over canonical token rows, independent of input row order."""
    ordered = sorted((dict(row) for row in rows), key=lambda row: str(row.get('token') or ''))
    payload = json.dumps(ordered, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


__all__ = ['BACKTEST_FAMILY_TOKEN', 'BACKTEST_MIN_VOL24',
           'is_backtest_market', 'build_active_weather_universe',
           'assign_shards', 'universe_digest']
