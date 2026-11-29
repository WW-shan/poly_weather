#!/usr/bin/env python3
"""Read-only PIT discovery of target-active temperature L2 candidates."""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import time
from pathlib import Path
from urllib.parse import urlencode
from typing import Any

import target_active_universe as tau

TARGET_WALLET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'


def _canonical_sha(value: Any) -> str:
    payload = json.dumps(
        value, sort_keys=True, separators=(',', ':'), allow_nan=False
    ).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


class TargetActiveDiscovery:
    """Deduplicate catalog-new and target-traded temperature conditions."""

    def __init__(
            self,
            *,
            started_ts: float,
            catalog_baseline: dict[str, dict[str, Any]],
            membership_markets: dict[str, dict[str, Any]],
    ) -> None:
        self.started_ts = float(started_ts)
        self.catalog_baseline = {
            str(condition).lower(): dict(market)
            for condition, market in (catalog_baseline or {}).items()
        }
        self.membership_markets = {
            str(condition).lower(): dict(market)
            for condition, market in (membership_markets or {}).items()
        }

    def mark_added(self, candidate: dict[str, Any]) -> None:
        for market in candidate.get('markets') or []:
            condition = str(market.get('conditionId') or '').lower()
            if condition:
                self.membership_markets[condition] = dict(market)

    def poll_activity(
            self,
            activity_rows: list[dict[str, Any]],
            *,
            observed_ts: float,
            activity_start_ts: float,
    ) -> list[dict[str, Any]]:
        observed = float(observed_ts)
        lower = float(activity_start_ts)
        if not math.isfinite(observed) or observed < self.started_ts:
            raise ValueError('activity observation precedes session start')
        selected = []
        conditions: set[str] = set()
        for row in activity_rows or []:
            if not isinstance(row, dict):
                continue
            if str(row.get('type') or '').upper() != 'TRADE':
                continue
            try:
                ts = float(row.get('timestamp'))
            except (TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(ts) or ts < lower or ts > observed:
                continue
            if not tau.is_target_temperature_slug(row.get('eventSlug')):
                continue
            condition = str(row.get('conditionId') or '').lower()
            if (not condition or condition in self.membership_markets
                    or condition in conditions):
                continue
            market = self.catalog_baseline.get(condition)
            if market is None:
                continue
            selected.append(dict(row))
            conditions.add(condition)
        markets = [
            dict(self.catalog_baseline[condition])
            for condition in sorted(conditions)
        ]
        if not markets:
            return []
        source_ts = max(float(row['timestamp']) for row in selected)
        return [{
            'reason': 'target_activity',
            'observed_ts': observed,
            'source_ts': source_ts,
            'source_sha256': _canonical_sha(selected),
            'markets': markets,
        }]

    def poll_catalog(
            self, events: list[dict[str, Any]], *, observed_ts: float,
    ) -> list[dict[str, Any]]:
        observed = float(observed_ts)
        if not math.isfinite(observed) or observed < self.started_ts:
            raise ValueError('catalog observation precedes session start')
        current = tau.build_catalog_baseline(events, seen_ts=observed)
        markets = [
            row for condition, row in current.items()
            if condition not in self.catalog_baseline
            and condition not in self.membership_markets
        ]
        if not markets:
            return []
        return [{
            'reason': 'catalog_new',
            'observed_ts': observed,
            'source_ts': observed,
            'source_sha256': _canonical_sha(current),
            'markets': markets,
        }]


class TargetActiveDiscoveryService:
    """Schedule read-only catalog and target-activity candidate polls."""

    def __init__(
            self,
            discovery: TargetActiveDiscovery,
            *,
            catalog_fetcher: Any,
            activity_fetcher: Any,
            clock: Any = time.time,
            catalog_interval: float = 10.0,
            activity_interval: float = 2.0,
    ) -> None:
        if float(catalog_interval) < 0 or float(activity_interval) < 0:
            raise ValueError('discovery intervals must be non-negative')
        self.discovery = discovery
        self.catalog_fetcher = catalog_fetcher
        self.activity_fetcher = activity_fetcher
        self.clock = clock
        self.catalog_interval = float(catalog_interval)
        self.activity_interval = float(activity_interval)
        self.next_catalog = discovery.started_ts
        self.next_activity = discovery.started_ts
        self.errors: list[str] = []

    async def poll(self) -> list[dict[str, Any]]:
        now = float(self.clock())
        candidates: list[dict[str, Any]] = []
        poll_errors: list[str] = []
        if now >= self.next_catalog:
            try:
                events = await asyncio.to_thread(self.catalog_fetcher)
                observed = float(self.clock())
                candidates.extend(self.discovery.poll_catalog(
                    events, observed_ts=observed))
                self.next_catalog = observed + self.catalog_interval
            except Exception as exc:  # discovery failure is explicit, not silent
                error = f'catalog: {type(exc).__name__}: {exc}'
                self.errors.append(error)
                poll_errors.append(error)
                self.next_catalog = now + self.catalog_interval
        if now >= self.next_activity:
            lower = max(self.discovery.started_ts, now - 300.0)
            try:
                rows = await asyncio.to_thread(
                    self.activity_fetcher, lower, now)
                observed = float(self.clock())
                candidates.extend(self.discovery.poll_activity(
                    rows, observed_ts=observed, activity_start_ts=lower))
                self.next_activity = observed + self.activity_interval
            except Exception as exc:
                error = f'activity: {type(exc).__name__}: {exc}'
                self.errors.append(error)
                poll_errors.append(error)
                self.next_activity = now + self.activity_interval
        if poll_errors:
            raise RuntimeError('target-active discovery failed: ' +
                               '; '.join(poll_errors))
        by_condition: dict[str, dict[str, Any]] = {}
        for candidate in candidates:
            filtered = []
            for market in candidate.get('markets') or []:
                condition = str(market.get('conditionId') or '').lower()
                if (not condition
                        or condition in self.discovery.membership_markets
                        or condition in by_condition):
                    continue
                filtered.append(market)
            if not filtered:
                continue
            candidate = dict(candidate, markets=filtered)
            for market in filtered:
                by_condition[str(market['conditionId']).lower()] = candidate
        unique: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        for candidate in by_condition.values():
            marker = id(candidate)
            if marker not in seen_ids:
                seen_ids.add(marker)
                unique.append(candidate)
        return unique

    def acknowledge(self, candidates: list[dict[str, Any]]) -> None:
        """Mark candidates admitted only after durable membership application."""
        for candidate in candidates or []:
            if isinstance(candidate, dict):
                self.discovery.mark_added(candidate)


def load_catalog_baseline(path: str | Path) -> dict[str, dict[str, Any]]:
    """Load a frozen catalog baseline as condition -> market mapping."""
    payload = json.loads(Path(path).read_text(encoding='utf-8'))
    rows = payload.get('rows') if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError('catalog baseline must contain a row list')
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('catalog baseline row must be an object')
        condition = str(row.get('conditionId') or '').lower()
        if not condition:
            raise ValueError('catalog baseline row lacks conditionId')
        if condition in out:
            raise ValueError(f'duplicate catalog baseline condition: {condition}')
        out[condition] = dict(row)
    return out


def fetch_active_temperature_catalog() -> list[dict[str, Any]]:
    """Fetch every active Gamma weather event (public read-only)."""
    from scan import get_events
    return get_events(force=True, strict=True)


def fetch_target_activity(start_ts: float, end_ts: float) -> list[dict[str, Any]]:
    """Fetch public target activity in one bounded PIT window."""
    import collect_wallet_activity as cwa
    proxy = os.environ.get('PM_PROXY', cwa.DEFAULT_PROXY)
    start = int(start_ts)
    end = int(end_ts)
    if start >= end:
        return []

    def fetch_page(cursor: str | None) -> dict[str, Any]:
        params = {
            'user': TARGET_WALLET,
            'limit': cwa.PAGE_LIMIT,
            'sort_by': cwa.SORT_BY,
            'sort_direction': cwa.SORT_DIRECTION,
            'end': end,
            'start': start,
        }
        if cursor:
            params['cursor'] = cursor
        return cwa._curl_json(
            f'{cwa.BASE}?{urlencode(params)}', proxy=proxy,
            timeout=20.0, retries=2)

    rows, receipt = cwa.collect_activity(
        fetch_page, user=TARGET_WALLET, start=start, end=end,
        page_limit=cwa.PAGE_LIMIT, max_pages=20)
    if not receipt.get('complete'):
        raise RuntimeError('target activity poll was incomplete')
    return rows


__all__ = [
    'TARGET_WALLET', 'TargetActiveDiscovery', 'TargetActiveDiscoveryService',
    'load_catalog_baseline', 'fetch_active_temperature_catalog',
    'fetch_target_activity',
]
