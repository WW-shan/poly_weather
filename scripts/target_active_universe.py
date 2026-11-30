#!/usr/bin/env python3
"""Point-in-time target-active highest/lowest temperature L2 universe."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any

from weather_token_universe import _fee_schedule, _token_ids

TARGET_TEMPERATURE_PREFIXES = (
    'highest-temperature-in-',
    'lowest-temperature-in-',
)
TARGET_ACTIVE_POLICY = 'target-active-temperature-v1'


def is_target_temperature_slug(value: object) -> bool:
    slug = str(value or '')
    return slug.startswith(TARGET_TEMPERATURE_PREFIXES)


def _finite_timestamp(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _end_epoch(value: Any) -> float | None:
    if value in (None, ''):
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.timestamp()


def _normalize_market(event_slug: str, market: dict[str, Any], *,
                      seen: int) -> dict[str, Any] | None:
    if market.get('active') is not True or market.get('closed') is True:
        return None
    if market.get('acceptingOrders') is False:
        return None
    slug = str(market.get('slug') or '')
    if not is_target_temperature_slug(slug):
        return None
    condition = str(market.get('conditionId') or '').strip().lower()
    if not condition:
        return None
    tokens = _token_ids(market.get('clobTokenIds'))
    if not tokens:
        return None
    try:
        tick = float(market.get('orderPriceMinTickSize') or 0.001)
        volume = float(market.get('volume24hr') or 0.0)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(tick) or tick <= 0 or tick > 1:
        return None
    if not math.isfinite(volume) or volume < 0:
        return None
    end_epoch = _end_epoch(market.get('endDate'))
    if end_epoch is not None and end_epoch <= float(seen):
        return None
    schedule = _fee_schedule(market)
    row = {
        'event': event_slug,
        'bucket': str(market.get('groupItemTitle') or slug),
        'slug': slug,
        'conditionId': condition,
        'yes': tokens[0],
        'no': tokens[1],
        'tick': tick,
        'vol24': volume,
        'end': market.get('endDate'),
        'accepting': True,
        'seen': int(seen),
        'policy': TARGET_ACTIVE_POLICY,
        'feeSchedule': schedule,
    }
    for key in ('feesEnabled', 'makerBaseFee', 'takerBaseFee', 'orderMinSize',
                'rewardsMinSize', 'rewardsMaxSpread'):
        if market.get(key) is not None:
            row[key] = market[key]
    return row


def canonical_sha(value: Any) -> str:
    payload = json.dumps(
        value, sort_keys=True, separators=(',', ':'), allow_nan=False
    ).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def _write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix='.' + path.name + '.', dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write((json.dumps(
                value, sort_keys=True, separators=(',', ':'),
                allow_nan=False) + '\n').encode('utf-8'))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def write_snapshot_files(
        snapshot: dict[str, Any], output_dir: str | Path,
) -> dict[str, Any]:
    """Atomically publish the L2 startup universe and catalog baseline."""
    out = Path(output_dir)
    universe = list(snapshot.get('universe') or [])
    baseline = list(snapshot.get('baseline') or [])
    _write_json_atomic(out / 'target_active_l2_universe.json', universe)
    _write_json_atomic(out / 'target_active_catalog_baseline.json', {
        'schema': 'poly_weather.target_active_catalog_baseline_v1',
        'seen_ts': snapshot.get('seen_ts'),
        'rows': baseline,
    })
    result = {
        'schema': 'poly_weather.target_active_l2_snapshot_written_v1',
        'seen_ts': snapshot.get('seen_ts'),
        'selected_events': snapshot.get('selected_events') or [],
        'universe_conditions': len(universe),
        'universe_tokens': sum(
            bool(row.get('yes')) + bool(row.get('no')) for row in universe),
        'target_active_conditions': int(
            snapshot.get('target_active_conditions') or 0),
        'catalog_reserve_conditions': int(
            snapshot.get('catalog_reserve_conditions') or 0),
        'baseline_conditions': len(baseline),
        'baseline_tokens': sum(
            bool(row.get('yes')) + bool(row.get('no')) for row in baseline),
        'universe_sha256': snapshot.get('universe_sha256'),
        'target_active_sha256': snapshot.get('target_active_sha256'),
        'baseline_sha256': snapshot.get('baseline_sha256'),
    }
    _write_json_atomic(out / 'target_active_l2_snapshot.json', result)
    return result


def build_snapshot(
        events: list[dict[str, Any]],
        activity_rows: list[dict[str, Any]],
        *,
        now: float,
        lookback_seconds: float = 86_400.0,
        observed_ts: float | None = None,
) -> dict[str, Any]:
    """Build the frozen startup universe and full catalog baseline."""
    activity_cutoff = float(now)
    observed = activity_cutoff if observed_ts is None else float(observed_ts)
    if not math.isfinite(activity_cutoff) or not math.isfinite(observed):
        raise ValueError('snapshot timestamps must be finite')
    if observed < activity_cutoff:
        raise ValueError('catalog observation precedes activity cutoff')
    target_active = build_target_active_markets(
        events, activity_rows, start_ts=activity_cutoff,
        lookback_seconds=lookback_seconds, seen_ts=observed)
    baseline_map = build_catalog_baseline(events, seen_ts=observed)
    baseline = [baseline_map[key] for key in sorted(baseline_map)]
    # A listed target-family condition can receive the target's first trade
    # after T0 before any prior target-history row exists.  Starting from the
    # complete point-in-time active catalog removes that avoidable scope miss;
    # the narrower target-active subset remains explicit evidence.
    universe = [dict(row) for row in baseline]
    active_conditions = {
        str(row.get('conditionId') or '').lower() for row in target_active}
    catalog_reserve = [
        dict(row) for row in baseline
        if str(row.get('conditionId') or '').lower() not in active_conditions
    ]
    selected = sorted({
        str(row.get('eventSlug') or '')
        for row in activity_rows or []
        if isinstance(row, dict)
        and str(row.get('type') or '').upper() == 'TRADE'
        and (lambda ts: ts is not None
             and activity_cutoff - float(lookback_seconds) <= ts <= activity_cutoff)(
                 _finite_timestamp(row.get('timestamp')))
        and is_target_temperature_slug(row.get('eventSlug'))
    })
    return {
        'schema': 'poly_weather.target_active_l2_snapshot_v1',
        'activity_cutoff_ts': int(activity_cutoff) if activity_cutoff.is_integer()
        else activity_cutoff,
        'seen_ts': int(observed) if observed.is_integer() else observed,
        'lookback_seconds': float(lookback_seconds),
        'selected_events': selected,
        'universe': universe,
        'target_active': target_active,
        'catalog_reserve': catalog_reserve,
        'baseline': baseline,
        'target_active_conditions': len(target_active),
        'catalog_reserve_conditions': len(catalog_reserve),
        'universe_conditions': len(universe),
        'universe_sha256': canonical_sha(universe),
        'target_active_sha256': canonical_sha(target_active),
        'baseline_sha256': canonical_sha(baseline),
    }


def build_catalog_baseline(
        events: list[dict[str, Any]], *, seen_ts: float) -> dict[str, dict[str, Any]]:
    """Return all active temperature conditions at one catalog observation."""
    seen = int(seen_ts)
    by_condition: dict[str, dict[str, Any]] = {}
    for event in events or []:
        if not isinstance(event, dict):
            continue
        event_slug = str(event.get('slug') or '')
        for market in event.get('markets') or []:
            if not isinstance(market, dict):
                continue
            row = _normalize_market(event_slug, market, seen=seen)
            if row is None:
                continue
            condition = row['conditionId']
            existing = by_condition.get(condition)
            if existing is not None and existing != row:
                raise ValueError(f'conflicting condition metadata: {condition}')
            by_condition[condition] = row
    return dict(sorted(by_condition.items()))


def build_target_active_markets(
        events: list[dict[str, Any]],
        activity_rows: list[dict[str, Any]],
        *,
        start_ts: float,
        lookback_seconds: float = 86_400.0,
        seen_ts: float | None = None,
) -> list[dict[str, Any]]:
    """Build active temperature buckets for target-traded events at T0."""
    start = float(start_ts)
    lower = start - float(lookback_seconds)
    selected_events: set[str] = set()
    for row in activity_rows or []:
        if not isinstance(row, dict):
            continue
        if str(row.get('type') or '').upper() != 'TRADE':
            continue
        ts = _finite_timestamp(row.get('timestamp'))
        event_slug = str(row.get('eventSlug') or '')
        if (ts is None or not event_slug or ts < lower or ts > start
                or not is_target_temperature_slug(event_slug)):
            continue
        selected_events.add(event_slug)
    seen = int(start if seen_ts is None else seen_ts)
    by_condition: dict[str, dict[str, Any]] = {}
    for event in events or []:
        if not isinstance(event, dict):
            continue
        event_slug = str(event.get('slug') or '')
        if event_slug not in selected_events:
            continue
        for market in event.get('markets') or []:
            if not isinstance(market, dict):
                continue
            row = _normalize_market(event_slug, market, seen=seen)
            if row is None:
                continue
            condition = row['conditionId']
            existing = by_condition.get(condition)
            if existing is not None and existing != row:
                raise ValueError(f'conflicting condition metadata: {condition}')
            by_condition[condition] = row
    return sorted(by_condition.values(),
                  key=lambda row: (row['conditionId'], row['yes'], row['no']))


__all__ = [
    'TARGET_ACTIVE_POLICY', 'TARGET_TEMPERATURE_PREFIXES',
    'is_target_temperature_slug', 'canonical_sha', 'build_snapshot',
    'write_snapshot_files',
    'build_catalog_baseline', 'build_target_active_markets',
]
