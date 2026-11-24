#!/usr/bin/env python3
"""Deterministic live-parity FOK paper execution and Weather fee arithmetic."""
from __future__ import annotations

import math
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterable

EPS = Decimal('0.0000000001')
FEE_QUANTUM = Decimal('0.00001')


def _decimal(value: Any, *, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f'invalid {field}') from exc
    if not number.is_finite():
        raise ValueError(f'invalid {field}')
    return number


def _rounded_fee(value: Decimal) -> Decimal:
    return value.quantize(FEE_QUANTUM, rounding=ROUND_HALF_UP)


def _fee_schedule(
    value: Any,
    *,
    allow_missing: bool = False,
) -> dict[str, Any] | None:
    """Validate the point-in-time exchange fee schedule.

    A missing schedule is not evidence of zero fees.  Only an explicit
    ``feesEnabled=false`` fact may establish that no platform fee applies.
    """
    if value is None:
        if allow_missing:
            return None
        raise ValueError('fee schedule is required')
    if not isinstance(value, dict):
        raise ValueError('fee schedule must be an object')
    schedule = dict(value)
    enabled = schedule.get('feesEnabled', schedule.get('fees_enabled'))
    if enabled is False:
        # feesEnabled is an authoritative exchange fact.  A stale/mismatched
        # nonzero schedule is not evidence of a fee; retain the original facts
        # for audit, force the effective rate to zero, and mark the override.
        for key in ('rate', 'exponent'):
            if schedule.get(key) not in (None, 0, 0.0):
                schedule['original_' + key] = schedule[key]
        schedule['rate'] = 0.0
        schedule['exponent'] = 0
        schedule.setdefault('takerOnly', True)
        schedule.setdefault('source', 'feesEnabled=false')
        schedule['fee_charge'] = 0.0
        return schedule
    if enabled is not None and enabled is not True:
        raise ValueError('fee schedule feesEnabled must be boolean')
    if 'rate' not in schedule:
        raise ValueError('fee schedule rate is required')
    rate = _decimal(schedule.get('rate'), field='fee schedule rate')
    exponent = _decimal(
        schedule.get('exponent'), field='fee schedule exponent')
    if rate < 0 or rate > 1:
        raise ValueError('fee schedule rate must be within [0, 1]')
    if exponent < 0 or exponent > 16:
        raise ValueError('fee schedule exponent must be within [0, 16]')
    taker_only = schedule.get('takerOnly', schedule.get('taker_only'))
    if taker_only is not True:
        raise ValueError('fee schedule takerOnly must be true for taker fees')
    rebate = schedule.get('rebateRate', schedule.get('rebate_rate'))
    if rebate is not None:
        rebate = _decimal(rebate, field='fee schedule rebateRate')
        if rebate < 0 or rebate > 1:
            raise ValueError('fee schedule rebateRate must be within [0, 1]')
        schedule['rebateRate'] = float(rebate)
    schedule['rate'] = float(rate)
    schedule['exponent'] = int(exponent) if exponent == int(exponent) else float(exponent)
    schedule['takerOnly'] = bool(taker_only)
    return schedule


def _fee_evidence(schedule: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(schedule, dict):
        return {
            'fee_schedule': None,
            'fee_rate': None,
            'fee_exponent': None,
            'fee_taker_only': None,
            'fee_rebate_rate': None,
        }
    return {
        'fee_schedule': dict(schedule),
        'fee_rate': schedule.get('rate'),
        'fee_exponent': schedule.get('exponent'),
        'fee_taker_only': schedule.get('takerOnly'),
        'fee_rebate_rate': schedule.get('rebateRate'),
    }


def _fee_schedule_identity(schedule: dict[str, Any] | None) -> tuple[Any, ...]:
    if not isinstance(schedule, dict):
        return (None, None, None, None)
    return (
        schedule.get('rate'),
        schedule.get('exponent'),
        schedule.get('takerOnly'),
        schedule.get('rebateRate'),
    )


def weather_taker_fee(
    price: Any,
    shares: Any,
    *,
    fee_schedule: Any,
) -> float:
    """Return one Weather taker fill's fee from its point-in-time schedule."""
    p = _decimal(price, field='price')
    size = _decimal(shares, field='shares')
    if p < 0 or p > 1 or size < 0:
        raise ValueError('invalid fee inputs')
    schedule = _fee_schedule(fee_schedule)
    rate = Decimal(str(schedule['rate']))
    exponent = Decimal(str(schedule['exponent']))
    curve = p * (Decimal('1') - p)
    fee = size * rate * (curve ** exponent)
    return float(_rounded_fee(fee))


def sweep_fee(
    levels: Iterable[dict[str, Any]],
    *,
    fee_schedule: Any,
) -> float:
    total = Decimal('0')
    schedule = _fee_schedule(fee_schedule)
    for level in levels:
        p = _decimal(level.get('price'), field='price')
        size = _decimal(level.get('size'), field='size')
        if p < 0 or p > 1 or size < 0:
            raise ValueError('invalid fee level')
        rate = Decimal(str(schedule['rate']))
        exponent = Decimal(str(schedule['exponent']))
        curve = p * (Decimal('1') - p)
        total += _rounded_fee(size * rate * (curve ** exponent))
    return float(total)


def _base_result(*, target: Decimal, size: Decimal, max_slip: Decimal) -> dict[str, Any]:
    return {
        'filled': False,
        'reason': None,
        'target_price': float(target),
        'size': float(size),
        'max_slippage': float(max_slip),
        'tick': None,
        'best_ask': None,
        'limit': None,
        'slippage_vs_target': None,
        'visible_shares': 0.0,
        'level_allocations': [],
        'notional': 0.0,
        'fee': 0.0,
        'vwap': None,
        **_fee_evidence(None),
    }


def _parse_asks(snapshot: dict[str, Any] | None) -> tuple[Decimal, dict[Decimal, Decimal]]:
    if not isinstance(snapshot, dict) or snapshot.get('ready') is not True:
        raise ValueError('cache_not_ready')
    tick = _decimal(snapshot.get('tick_size', '0.01'), field='tick_size')
    if tick <= 0 or tick > 1:
        raise ValueError('invalid tick_size')
    raw_asks = snapshot.get('asks')
    if not isinstance(raw_asks, list):
        raise ValueError('asks must be a list')
    parsed: dict[Decimal, Decimal] = {}
    for raw in raw_asks:
        if not isinstance(raw, dict):
            raise ValueError('ask level must be an object')
        price = _decimal(raw.get('price'), field='price')
        size = _decimal(raw.get('size'), field='size')
        if price < 0 or price > 1 or size < 0:
            raise ValueError('invalid ask level')
        if size > 0:
            parsed[price] = parsed.get(price, Decimal('0')) + size
    return tick, parsed


def fixed_fok_limit(
    snapshot: dict[str, Any] | None,
    *,
    target_price: Any,
    max_slippage: Any = .01,
) -> dict[str, Any]:
    """Compute the limit that must be signed before the order travels."""
    target = _decimal(target_price, field='target_price')
    max_slip = _decimal(max_slippage, field='max_slippage')
    if not (Decimal('0') <= target <= Decimal('1')):
        raise ValueError('target_price must be within [0, 1]')
    if max_slip < 0:
        raise ValueError('max_slippage must be non-negative')
    out = {
        'submittable': False,
        'reason': None,
        'target_price': float(target),
        'max_slippage': float(max_slip),
        'tick': None,
        'best_ask': None,
        'limit': None,
        'slippage_vs_target': None,
    }
    try:
        tick, parsed = _parse_asks(snapshot)
    except ValueError as exc:
        out['reason'] = ('cache_not_ready_at_detection'
                         if str(exc) == 'cache_not_ready'
                         else 'invalid_book_at_detection')
        return out
    if not parsed:
        out.update({'tick': float(tick), 'reason': 'no_best_ask_at_detection'})
        return out
    best_ask = min(parsed)
    limit = min(Decimal('1'), best_ask + tick)
    slippage = limit - target
    out.update({
        'tick': float(tick),
        'best_ask': float(best_ask),
        'limit': float(limit),
        'slippage_vs_target': float(slippage),
    })
    if slippage > max_slip + EPS:
        out['reason'] = 'slippage_exceeds_limit_at_detection'
        return out
    out.update({'submittable': True, 'reason': None})
    return out


def sweep_fok_buy(
    snapshot: dict[str, Any] | None,
    *,
    target_price: Any,
    size: Any = 5.0,
    max_slippage: Any = .01,
    limit_price: Any | None = None,
) -> dict[str, Any]:
    """Fill a BUY FOK across visible asks using a detection-fixed limit."""
    target = _decimal(target_price, field='target_price')
    size_value = _decimal(size, field='size')
    max_slip = _decimal(max_slippage, field='max_slippage')
    if not (Decimal('0') <= target <= Decimal('1')):
        raise ValueError('target_price must be within [0, 1]')
    if size_value <= 0 or max_slip < 0:
        raise ValueError('invalid size or max_slippage')
    out = _base_result(target=target, size=size_value, max_slip=max_slip)
    try:
        tick, parsed = _parse_asks(snapshot)
    except ValueError as exc:
        out['reason'] = 'cache_not_ready' if str(exc) == 'cache_not_ready' else 'invalid_book'
        return out
    raw_schedule = snapshot.get('fee_schedule') if isinstance(snapshot, dict) else None
    try:
        schedule = _fee_schedule(raw_schedule)
    except ValueError:
        out['reason'] = ('missing_fee_schedule' if raw_schedule is None
                         else 'invalid_fee_schedule')
        return out
    out.update(_fee_evidence(schedule))
    if not parsed:
        out.update({'tick': float(tick), 'reason': 'no_best_level'})
        return out
    best_ask = min(parsed)
    limit = (
        _decimal(limit_price, field='limit_price')
        if limit_price is not None else min(Decimal('1'), best_ask + tick)
    )
    if limit <= 0 or limit > 1:
        raise ValueError('limit_price must be within (0, 1]')
    slippage = limit - target
    out.update({
        'tick': float(tick),
        'best_ask': float(best_ask),
        'limit': float(limit),
        'slippage_vs_target': float(slippage),
    })
    if slippage > max_slip + EPS:
        out['reason'] = 'slippage_exceeds_limit'
        return out
    eligible = [(p, q) for p, q in sorted(parsed.items()) if p <= limit + EPS]
    visible = sum((q for _, q in eligible), Decimal('0'))
    out['visible_shares'] = float(visible)
    if visible < size_value:
        out['reason'] = 'insufficient_visible_depth'
        return out
    remaining = size_value
    allocations: list[dict[str, Any]] = []
    notional = Decimal('0')
    for price, available in eligible:
        take = min(remaining, available)
        if take <= 0:
            continue
        allocations.append({'price': float(price), 'size': float(take)})
        notional += price * take
        remaining -= take
        if remaining <= EPS:
            break
    if remaining > 0:
        out['reason'] = 'insufficient_visible_depth'
        return out
    out.update({
        'filled': True,
        'reason': None,
        'level_allocations': allocations,
        'notional': float(notional),
        'fee': sweep_fee(allocations, fee_schedule=schedule),
        'vwap': float(notional / size_value),
    })
    return out


def paper_arrival_ts(local_ready_ts: Any, rtt_seconds: Any) -> float:
    """Return the primary order-arrival time: local ready plus half RTT."""
    ready = _decimal(local_ready_ts, field='local_ready_ts')
    rtt = _decimal(rtt_seconds, field='rtt_seconds')
    if rtt <= 0:
        raise ValueError('rtt_seconds must be positive')
    return float(ready + rtt / Decimal('2'))


class PaperShadowLedger:
    """Subtract deterministic paper fills from later visible cache depth."""

    def __init__(self) -> None:
        self._consumed: dict[str, dict[Decimal, Decimal]] = {}

    def record_fill(self, token: str, allocations: Iterable[dict[str, Any]]) -> None:
        token = str(token)
        if not token:
            raise ValueError('token must be non-empty')
        for allocation in allocations:
            try:
                price = _decimal(allocation.get('price'), field='price')
                size = _decimal(allocation.get('size'), field='size')
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError('invalid allocation') from exc
            if price < 0 or price > 1 or size <= 0:
                raise ValueError('invalid allocation')
            by_price = self._consumed.setdefault(token, {})
            by_price[price] = by_price.get(price, Decimal('0')) + size

    def available_levels(
        self, token: str, snapshot: dict[str, Any] | None
    ) -> list[dict[str, float]]:
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get('asks'), list):
            raise ValueError('snapshot asks must be a list')
        consumed = self._consumed.get(str(token), {})
        aggregated: dict[Decimal, Decimal] = {}
        for raw in snapshot['asks']:
            if not isinstance(raw, dict):
                raise ValueError('ask level must be an object')
            price = _decimal(raw.get('price'), field='price')
            size = _decimal(raw.get('size'), field='size')
            if price < 0 or price > 1 or size < 0:
                raise ValueError('invalid ask level')
            aggregated[price] = aggregated.get(price, Decimal('0')) + size
        out = []
        for price, size in sorted(aggregated.items()):
            available = max(Decimal('0'), size - consumed.get(price, Decimal('0')))
            if available > 0:
                out.append({'price': float(price), 'size': float(available)})
        return out

    def available_snapshot(
        self, token: str, snapshot: dict[str, Any] | None
    ) -> dict[str, Any]:
        if not isinstance(snapshot, dict):
            raise ValueError('snapshot must be an object')
        levels = self.available_levels(token, snapshot)
        out = dict(snapshot)
        out['asks'] = [
            {'price': format(level['price'], '.10g'),
             'size': format(level['size'], '.10g')}
            for level in levels
        ]
        out['best_ask'] = out['asks'][0]['price'] if out['asks'] else None
        out['best_ask_size'] = out['asks'][0]['size'] if out['asks'] else None
        return out


def latest_causal_rtt(
    samples: Iterable[dict[str, Any]], at_ts: Any
) -> dict[str, Any] | None:
    """Return the latest successful RTT sample observed at or before at_ts."""
    cutoff = _decimal(at_ts, field='at_ts')
    best: tuple[Decimal, dict[str, Any]] | None = None
    for raw in samples:
        if not isinstance(raw, dict) or raw.get('http_ok') is not True:
            continue
        try:
            observed = _decimal(raw.get('observed_ts'), field='observed_ts')
            rtt = _decimal(raw.get('rtt_seconds'), field='rtt_seconds')
        except ValueError:
            continue
        if observed > cutoff or rtt <= 0:
            continue
        candidate = (observed, dict(raw))
        if best is None or candidate[0] > best[0]:
            best = candidate
    return None if best is None else best[1]


def build_paper_plan(
    event: dict[str, Any],
    *,
    detection_snapshot: dict[str, Any] | None,
    local_ready_ts: Any,
    rtt_sample: dict[str, Any] | None,
    size: Any = 5.0,
    limit_info: dict[str, Any] | None = None,
    max_rtt_age_seconds: Any = 15.0,
) -> dict[str, Any]:
    """Create a causal paper plan with a limit fixed before arrival."""
    if not isinstance(event, dict):
        raise ValueError('event must be an object')
    detected = _decimal(
        event.get('detected_ts') or event.get('first_seen_ts'),
        field='detected_ts')
    ready = _decimal(local_ready_ts, field='local_ready_ts')
    if ready < detected:
        raise ValueError('local_ready_ts must be at or after detection')
    shares = _decimal(size, field='size')
    if shares <= 0:
        raise ValueError('size must be positive')
    max_rtt_age = _decimal(
        max_rtt_age_seconds, field='max_rtt_age_seconds')
    if max_rtt_age < 0:
        raise ValueError('max_rtt_age_seconds must be non-negative')
    target = _decimal(event.get('target_price'), field='target_price')
    if target < 0 or target > 1:
        raise ValueError('target_price must be within [0, 1]')
    snapshot = detection_snapshot if isinstance(detection_snapshot, dict) else {}
    side = str(event.get('side') or '').lower()
    info = limit_info or fixed_fok_limit(
        detection_snapshot, target_price=target, max_slippage=.01)
    base = {
        'detection_ts': float(detected),
        'detected_ts': float(detected),
        'local_ready_ts': float(ready),
        'arrival_ts': None,
        'scheduler_lag_seconds': None,
        'rtt_sample': None,
        'rtt_seconds': None,
        'rtt_sample_age_seconds': None,
        'max_rtt_age_seconds': float(max_rtt_age),
        'size': float(shares),
        'target_price': float(target),
        'submittable': info.get('submittable') is True,
        'limit': info.get('limit'),
        'tick': info.get('tick'),
        'best_ask_at_detection': info.get('best_ask'),
        'slippage_vs_target': info.get('slippage_vs_target'),
        'tx': str(event.get('tx') or ''),
        'order_hash': str(event.get('order_hash') or ''),
        'condition': str(event.get('condition') or event.get('cond') or ''),
        'cond': str(event.get('cond') or event.get('condition') or ''),
        'token': str(event.get('token') or ''),
        'leg': str(event.get('leg') or '').lower() or None,
        'role': str(event.get('role') or '').lower() or None,
        'side': side,
        'detection_cache_ready': snapshot.get('ready') is True,
        'detection_cache_version': snapshot.get('version'),
        'detection_cache_generation': snapshot.get('generation'),
        'detection_snapshot_received_ts': snapshot.get('last_received_ts'),
        'detection_snapshot_received_ts_ms': snapshot.get('last_update_ts_ms'),
        'detection_snapshot': detection_snapshot,
        **_fee_evidence(None),
        'paper_attempted': False,
        'filled': False,
    }
    if side != 'buy':
        return {**base, 'paper_status': 'unsupported_sell_inventory'}
    token = str(event.get('token') or '')
    snapshot_asset = str(snapshot.get('asset_id') or '')
    if token and snapshot_asset and token != snapshot_asset:
        return {**base, 'paper_status': 'detection_token_mismatch'}
    if snapshot.get('last_received_ts') is not None:
        try:
            snapshot_received = _decimal(
                snapshot.get('last_received_ts'),
                field='last_received_ts')
        except ValueError:
            return {**base, 'paper_status': 'invalid_detection_snapshot'}
        if snapshot_received > ready + EPS:
            return {**base, 'paper_status': 'future_detection_snapshot'}
    if info.get('submittable') is not True:
        return {
            **base,
            'paper_status': str(info.get('reason') or 'not_submittable_at_detection'),
        }
    raw_schedule = snapshot.get('fee_schedule')
    try:
        schedule = _fee_schedule(raw_schedule)
    except ValueError:
        return {
            **base,
            'paper_status': ('missing_fee_schedule' if raw_schedule is None
                             else 'invalid_fee_schedule'),
        }
    base.update(_fee_evidence(schedule))
    if not isinstance(rtt_sample, dict):
        return {**base, 'paper_status': 'missing_rtt_sample'}
    observed = _decimal(
        rtt_sample.get('observed_ts'), field='rtt_sample.observed_ts')
    rtt = _decimal(rtt_sample.get('rtt_seconds'), field='rtt_seconds')
    if observed > detected:
        raise ValueError('rtt_sample must be causal')
    if rtt <= 0:
        raise ValueError('rtt_seconds must be positive')
    sample_age = ready - observed
    rtt_fields = {
        'rtt_sample': dict(rtt_sample),
        'rtt_seconds': float(rtt),
        'rtt_sample_age_seconds': float(sample_age),
    }
    if sample_age > max_rtt_age + EPS:
        return {
            **base,
            **rtt_fields,
            'paper_status': 'stale_rtt_sample',
        }
    arrival = float(ready + rtt / Decimal('2'))
    return {
        **base,
        **rtt_fields,
        'arrival_ts': arrival,
        'paper_attempted': True,
        'paper_status': 'planned',
    }


def evaluate_paper_attempt(
    plan: dict[str, Any],
    arrival_snapshot: dict[str, Any] | None,
    shadow_ledger: PaperShadowLedger,
    *,
    evaluated_ts: Any,
) -> dict[str, Any]:
    """Evaluate a detection-fixed FOK against the arrival cache state."""
    if not isinstance(plan, dict):
        raise ValueError('plan must be an object')
    status = str(plan.get('paper_status') or '')
    if status != 'planned':
        return {**plan, 'evaluated_ts': float(evaluated_ts), 'filled': False}
    arrival = _decimal(plan.get('arrival_ts'), field='arrival_ts')
    evaluated = _decimal(evaluated_ts, field='evaluated_ts')
    if evaluated < arrival:
        raise ValueError('evaluated_ts must not precede arrival_ts')
    out = {
        **plan,
        'evaluated_ts': float(evaluated),
        'scheduler_lag_seconds': float(evaluated - arrival),
        'arrival_snapshot': arrival_snapshot,
        'arrival_cache_ready': bool(
            isinstance(arrival_snapshot, dict)
            and arrival_snapshot.get('ready') is True),
        'arrival_cache_version': (
            arrival_snapshot.get('version')
            if isinstance(arrival_snapshot, dict) else None),
        'arrival_cache_generation': (
            arrival_snapshot.get('generation')
            if isinstance(arrival_snapshot, dict) else None),
        'arrival_snapshot_received_ts': (
            arrival_snapshot.get('last_received_ts')
            if isinstance(arrival_snapshot, dict) else None),
        'arrival_snapshot_received_ts_ms': (
            arrival_snapshot.get('last_update_ts_ms')
            if isinstance(arrival_snapshot, dict) else None),
    }
    if not isinstance(arrival_snapshot, dict) or arrival_snapshot.get('ready') is not True:
        out['paper_status'] = 'cache_not_ready'
        out['filled'] = False
        return out
    token = str(plan.get('token') or '')
    snapshot_asset = str(arrival_snapshot.get('asset_id') or '')
    if token and snapshot_asset and token != snapshot_asset:
        out['paper_status'] = 'token_mismatch'
        out['filled'] = False
        return out
    baseline_generation = plan.get('detection_cache_generation')
    if (baseline_generation is not None
            and arrival_snapshot.get('generation') != baseline_generation):
        out['paper_status'] = 'cache_generation_changed'
        out['filled'] = False
        return out
    arrival_schedule_raw = arrival_snapshot.get('fee_schedule')
    try:
        arrival_schedule = _fee_schedule(arrival_schedule_raw)
    except ValueError:
        out['paper_status'] = ('missing_fee_schedule'
                               if arrival_schedule_raw is None
                               else 'invalid_fee_schedule')
        out['filled'] = False
        return out
    if _fee_schedule_identity(arrival_schedule) != _fee_schedule_identity(
            plan.get('fee_schedule')):
        out['paper_status'] = 'fee_schedule_changed'
        out['filled'] = False
        out.update(_fee_evidence(arrival_schedule))
        return out
    received = arrival_snapshot.get('last_received_ts')
    if received is None:
        out['paper_status'] = 'missing_snapshot_timestamp'
        out['filled'] = False
        return out
    received_value = _decimal(received, field='last_received_ts')
    if received_value > evaluated + Decimal('0.000000001'):
        out['paper_status'] = 'future_snapshot'
        out['filled'] = False
        return out
    try:
        available = shadow_ledger.available_snapshot(
            str(plan.get('token') or ''), arrival_snapshot)
        result = sweep_fok_buy(
            available,
            target_price=plan.get('target_price'),
            size=plan.get('size'),
            max_slippage=.01,
            limit_price=plan.get('limit'),
        )
    except ValueError:
        out['paper_status'] = 'invalid_book'
        out['filled'] = False
        return out
    out.update(result)
    if result.get('filled') is True:
        shadow_ledger.record_fill(
            str(plan.get('token') or ''), result['level_allocations'])
        out['paper_status'] = 'filled'
    else:
        out['paper_status'] = result.get('reason') or 'unfilled'
    return out

__all__ = [
    'weather_taker_fee', 'sweep_fee', 'sweep_fok_buy', 'paper_arrival_ts',
    'PaperShadowLedger', 'latest_causal_rtt', 'fixed_fok_limit',
    'build_paper_plan', 'evaluate_paper_attempt',
]
