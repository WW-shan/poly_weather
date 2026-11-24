#!/usr/bin/env python3
"""Run frozen historical strategy scenarios locally, without forward waits.

This is the fast research loop around ``combined_historical_replay.py``:

1. validate requested quote windows against the available local tape;
2. run a small, explicit scenario matrix one process at a time;
3. retain compact auditable summaries and raw replay output;
4. aggregate net PnL, ROI, drawdown, fills and settlement coverage.

The default matrix is intentionally fixed: core NO 0.80-0.90 carry, the layered
0.90-0.95 sleeve, pair completion on/off, and 1x/3x FIFO queue stress.  It is not
a parameter grid and it never reserves a three-day forward sample.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import paper_copy_execution as pce
from decimal import Decimal, InvalidOperation

ROOT = SCRIPTS.parent
DEFAULT_OUT_ROOT = ROOT / 'data' / 'research' / 'strategy_lab' / 'runs'
DEFAULT_BOOKS = ROOT / 'data' / 'tape' / 'books.jsonl'
DEFAULT_DEPTH_BOOKS = ROOT / 'data' / 'tape' / 'books_depth.jsonl'
DEFAULT_GT = ROOT / 'data' / 'tape' / 'gt.jsonl'
DEFAULT_TRADES = ROOT / 'data' / 'tape' / 'trades.jsonl'
DEFAULT_UNIVERSE = ROOT / 'data' / 'tape' / 'universe_hist.jsonl'
DEFAULT_CURRENT_UNIVERSE = ROOT / 'data' / 'tape' / 'universe.json'
DEFAULT_UNIVERSE_OLD = ROOT / 'data' / 'tape' / 'universe_old.json'
DEFAULT_FAMILY = 'highest'
DEFAULT_SETTLED = ROOT / 'data' / 'settled_cache.json'
DEFAULT_RESOLUTION_TIMES = ROOT / 'data' / 'lake' / 'resolution_times.json'
DEFAULT_REPLAY = ROOT / 'scripts' / 'combined_historical_replay.py'
DEFAULT_MIN_FRESH_BOOK_COVERAGE_AVG = 0.95
DEFAULT_MIN_FRESH_BOOK_COVERAGE_MIN = 0.95
DEFAULT_MIN_SERVER_BOOK_COVERAGE = 0.95
DEFAULT_MIN_DEPTH_BOOK_COVERAGE = 0.95
DEFAULT_MIN_SETTLEMENT_COVERAGE = 0.99
DEFAULT_MAX_STALE_BOOK_COST = 0.0
DEFAULT_MAX_NOBOOK_BOOK_COST = 0.0


DEFAULT_SCENARIOS = (
    {
        'name': 'core_080_090_q1',
        'description': 'passive NO carry 0.80-0.90, pair completion, queue x1',
        'min_leg': 0.80, 'max_leg': 0.90, 'base_size': 300,
        'premium_size': None, 'premium_min': 0.90,
        'min_hours': 3, 'max_hours': 12, 'min_edge': 0.02,
        'pair_at_cap': True, 'no_yes_init': True, 'queue_mult': 1.0,
    },
    {
        'name': 'core_080_090_q3',
        'description': 'passive NO carry 0.80-0.90, pair completion, queue x3',
        'min_leg': 0.80, 'max_leg': 0.90, 'base_size': 300,
        'premium_size': None, 'premium_min': 0.90,
        'min_hours': 3, 'max_hours': 12, 'min_edge': 0.02,
        'pair_at_cap': True, 'no_yes_init': True, 'queue_mult': 3.0,
    },
    {
        'name': 'layered_080_095_q1',
        'description': 'NO 0.80-0.90 size 300 + 0.90-0.95 size 100, queue x1',
        'min_leg': 0.80, 'max_leg': 0.95, 'base_size': 300,
        'premium_size': 100, 'premium_min': 0.90,
        'min_hours': 3, 'max_hours': 12, 'min_edge': 0.02,
        'pair_at_cap': True, 'no_yes_init': True, 'queue_mult': 1.0,
    },
    {
        'name': 'layered_080_095_q3',
        'description': 'NO 0.80-0.90 size 300 + 0.90-0.95 size 100, queue x3',
        'min_leg': 0.80, 'max_leg': 0.95, 'base_size': 300,
        'premium_size': 100, 'premium_min': 0.90,
        'min_hours': 3, 'max_hours': 12, 'min_edge': 0.02,
        'pair_at_cap': True, 'no_yes_init': True, 'queue_mult': 3.0,
    },
    {
        'name': 'layered_no_pair_q3',
        'description': 'layered bands without pair completion, queue x3 ablation',
        'min_leg': 0.80, 'max_leg': 0.95, 'base_size': 300,
        'premium_size': 100, 'premium_min': 0.90,
        'min_hours': 3, 'max_hours': 12, 'min_edge': 0.02,
        'pair_at_cap': False, 'no_yes_init': True, 'queue_mult': 3.0,
    },
)


EXPLORATORY_SCENARIOS = (
    {
        'name': 'strict_080_089_q3',
        'description': 'strict NO 0.80-0.89 carry; excludes the 0.90 boundary',
        'min_leg': 0.80, 'max_leg': 0.89, 'base_size': 300,
        'premium_size': None, 'premium_min': 0.90,
        'min_hours': 3, 'max_hours': 12, 'min_edge': 0.02,
        'pair_at_cap': True, 'no_yes_init': True, 'queue_mult': 3.0,
    },
    {
        'name': 'low_050_080_q3',
        'description': 'lower-band NO 0.50-0.80 carry, size 100, queue x3',
        'min_leg': 0.50, 'max_leg': 0.80, 'base_size': 100,
        'premium_size': None, 'premium_min': 0.90,
        'min_hours': 3, 'max_hours': 12, 'min_edge': 0.02,
        'pair_at_cap': True, 'no_yes_init': True, 'queue_mult': 3.0,
    },
)


DUAL_SCENARIOS = (
    {
        'name': 'dual_050_090_q3',
        'description': ('shared portfolio: NO 0.80-0.90 size 300 plus '
                        'NO 0.50-0.80 size 100, pair completion, queue x3'),
        'min_leg': 0.80, 'max_leg': 0.90, 'base_size': 300,
        'premium_size': None, 'premium_min': 0.90,
        'min_hours': 3, 'max_hours': 12, 'min_edge': 0.02,
        'pair_at_cap': True, 'no_yes_init': True, 'queue_mult': 3.0,
        'low_sleeve': True, 'low_min_leg': 0.50, 'low_max_leg': 0.80,
        'low_size': 100, 'low_min_hours': 3, 'low_max_hours': 12,
        'low_min_edge': 0.02, 'low_pair_at_cap': True,
        'low_pair_min_edge': 0.02,
    },
)


DEFAULT_WINDOWS = (
    {
        'name': 'development',
        'quote_start': '2026-10-14T00:00:00Z',
        'quote_end': '2026-10-21T00:00:00Z',
        'settle_end': '2026-10-24T00:00:00Z',
    },
    {
        'name': 'validation',
        'quote_start': '2026-10-21T00:00:00Z',
        'quote_end': '2026-10-28T00:00:00Z',
        'settle_end': '2026-10-31T00:00:00Z',
    },
    {
        'name': 'latest',
        'quote_start': '2026-10-28T00:00:00Z',
        'quote_end': '2026-11-03T00:00:00Z',
        'settle_end': '2026-11-06T00:00:00Z',
    },
)


@dataclass(frozen=True)
class Window:
    name: str
    quote_start: str
    quote_end: str
    settle_end: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def _epoch(value: str) -> int:
    text = str(value).strip()
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'
    parsed = dt.datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return int(parsed.timestamp())


def _utc(ts: float | None = None) -> str:
    value = time.time() if ts is None else ts
    return dt.datetime.fromtimestamp(value, dt.timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_scenarios(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, (str, os.PathLike)):
        value = json.loads(Path(value).read_text())
    if isinstance(value, dict):
        value = value.get('scenarios')
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError('scenario config must contain a non-empty list')
    out = []
    seen = set()
    for raw in value:
        row = dict(raw)
        name = str(row.get('name') or '').strip()
        if not name or name in seen:
            raise ValueError('scenario names must be non-empty and unique')
        seen.add(name)
        min_leg = float(row['min_leg'])
        max_leg = float(row['max_leg'])
        if not (0.0 < min_leg < max_leg <= 1.0):
            raise ValueError(f'{name}: invalid leg band')
        base_size = float(row['base_size'])
        if base_size <= 0:
            raise ValueError(f'{name}: base_size must be positive')
        premium_size = row.get('premium_size')
        if premium_size is not None and float(premium_size) <= 0:
            raise ValueError(f'{name}: premium_size must be positive')
        if float(row.get('queue_mult', 1.0)) <= 0:
            raise ValueError(f'{name}: queue_mult must be positive')
        out.append(dict(row, name=name, min_leg=min_leg, max_leg=max_leg,
                        base_size=base_size,
                        queue_mult=float(row.get('queue_mult', 1.0))))
    return out


def load_windows(value: Any = DEFAULT_WINDOWS) -> list[Window]:
    if isinstance(value, (str, os.PathLike)):
        value = json.loads(Path(value).read_text())
    if isinstance(value, dict):
        value = value.get('windows')
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError('window config must contain a non-empty list')
    out = []
    seen = set()
    for raw in value:
        window = Window(
            name=str(raw['name']),
            quote_start=str(raw['quote_start']),
            quote_end=str(raw['quote_end']),
            settle_end=str(raw['settle_end']),
        )
        if window.name in seen:
            raise ValueError('window names must be unique')
        seen.add(window.name)
        if not (_epoch(window.quote_start) < _epoch(window.quote_end)
                <= _epoch(window.settle_end)):
            raise ValueError(f'{window.name}: invalid chronological bounds')
        out.append(window)
    return out


def read_jsonl_bounds(path: str | Path) -> tuple[int | None, int | None]:
    target = Path(path)
    first_ts = None
    try:
        with open(target, encoding='utf-8') as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict) and isinstance(row.get('ts'), int):
                    first_ts = int(row['ts'])
                    break
    except FileNotFoundError:
        return None, None
    last_ts = None
    try:
        with open(target, 'rb') as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            take = min(1024 * 1024, size)
            fh.seek(size - take)
            for line in reversed(fh.read().splitlines()):
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict) and isinstance(row.get('ts'), int):
                    last_ts = int(row['ts'])
                    break
    except FileNotFoundError:
        pass
    return first_ts, last_ts


def validate_window(window: Window, *, tape_start: int | None,
                    tape_end: int | None) -> None:
    if tape_start is None or tape_end is None:
        raise ValueError('tape coverage is unavailable')
    if _epoch(window.quote_start) < tape_start or _epoch(window.settle_end) > tape_end:
        raise ValueError(
            f'{window.name}: requested window is outside available tape coverage '
            f'[{_utc(tape_start)}, {_utc(tape_end)}]')


def build_replay_command(*, python: str, root: Path, scenario: dict[str, Any],
                         window: Window, out: str | Path,
                         books: Path, gt: Path, trades: Path,
                         universe: Path, current_universe: Path,
                         universe_old: Path | None = None, settled: Path | None = None,
                         family: str = DEFAULT_FAMILY,
                         replay: Path | None = None,
                         resolution_times: Path | None = None,
                         exposure: float = 7500.0,
                         max_event: float = 500.0,
                         max_quotes: int = 300) -> list[str]:
    if family not in {'highest', 'lowest', 'temperature', 'precip',
                      'snow', 'weather', 'all'}:
        raise ValueError(f'unsupported replay family: {family!r}')
    if current_universe is None:
        current_universe = DEFAULT_CURRENT_UNIVERSE
    if universe_old is None:
        universe_old = DEFAULT_UNIVERSE_OLD
    if settled is None:
        raise ValueError('settled path is required')
    if replay is None:
        replay = Path(root) / 'scripts' / 'combined_historical_replay.py'
    base_size = scenario['base_size']
    premium_size = scenario.get('premium_size')
    fav_size = premium_size if premium_size is not None else base_size
    cmd = [
        python, str(replay),
        '--start', window.quote_start,
        '--end', window.settle_end,
        '--max-end', window.quote_end,
        '--settle-cutoff', window.settle_end,
        '--settle-during',
        '--q-min-leg', f"{float(scenario['min_leg']):.2f}",
        '--q-max-leg', f"{float(scenario['max_leg']):.2f}",
        '--q-base-size', str(base_size),
        '--q-fav-size', str(fav_size),
        '--q-fav-size-min', str(scenario.get('premium_min', 0.90)),
        '--q-min-edge', str(scenario['min_edge']),
        '--q-min-hours', str(scenario['min_hours']),
        '--q-max-hours', str(scenario['max_hours']),
        '--sleeve-priority', 'q-low',
        '--pair-cap', '0.98',
        '--fill-min-edge', str(scenario['min_edge']),
        '--max-quotes', str(max_quotes),
        '--max-event', str(max_event),
        '--exposure', str(exposure),
        '--queue-mult', str(scenario['queue_mult']),
        '--sweep-dedup',
        '--family', family,
        '--books-file', str(books),
        '--gt-file', str(gt),
        '--trades-file', str(trades),
        '--universe-hist-file', str(universe),
        '--universe-file', str(current_universe),
        '--universe-old-file', str(universe_old),
        '--settled-file', str(settled),
        '--out', str(out),
    ]
    if scenario.get('pair_at_cap'):
        cmd.extend(['--q-pair-at-cap', '--q-pair-min-edge',
                    str(scenario['min_edge'])])
    if scenario.get('no_yes_init'):
        cmd.append('--q-no-only')
    if scenario.get('low_sleeve'):
        cmd.extend([
            '--low-min-leg', f"{float(scenario['low_min_leg']):.2f}",
            '--low-max-leg', f"{float(scenario['low_max_leg']):.2f}",
            '--low-size', str(scenario['low_size']),
            '--low-min-edge', str(scenario['low_min_edge']),
            '--low-min-hours', str(scenario['low_min_hours']),
            '--low-max-hours', str(scenario['low_max_hours']),
        ])
        if scenario.get('no_yes_init'):
            cmd.append('--low-no-only')
        if scenario.get('low_pair_at_cap'):
            cmd.extend([
                '--low-pair-at-cap', '--low-pair-min-edge',
                str(scenario.get('low_pair_min_edge', scenario['low_min_edge'])),
            ])
    else:
        cmd.extend(['--low-min-edge', '0.99'])
    if resolution_times:
        cmd.extend(['--resolution-times', str(resolution_times)])
    return cmd


def settlement_band_attribution(payload: dict[str, Any]) -> dict[str, Any]:
    """Attribute held NO legs to three price bands at official settlement.

    This is a fill-level diagnostic, not a substitute for the portfolio PnL.
    It deliberately excludes YES hedges, merges and cash recycling, so the sum
    of band PnL need not equal the replay's total.
    """
    bands = {
        '0.50-0.80': {'fills': 0, 'shares': 0.0, 'settled_cost': 0.0,
                       'settled_payout': 0.0, 'settled_pnl': 0.0,
                       'unresolved_cost': 0.0},
        '0.80-0.90': {'fills': 0, 'shares': 0.0, 'settled_cost': 0.0,
                       'settled_payout': 0.0, 'settled_pnl': 0.0,
                       'unresolved_cost': 0.0},
        '0.90-0.95': {'fills': 0, 'shares': 0.0, 'settled_cost': 0.0,
                       'settled_payout': 0.0, 'settled_pnl': 0.0,
                       'unresolved_cost': 0.0},
        '>0.95': {'fills': 0, 'shares': 0.0, 'settled_cost': 0.0,
                  'settled_payout': 0.0, 'settled_pnl': 0.0,
                  'unresolved_cost': 0.0},
    }
    settled = payload.get('settled') if isinstance(payload.get('settled'), dict) else {}
    for fill in payload.get('fills') or []:
        if not isinstance(fill, dict) or str(fill.get('leg')).lower() != 'no':
            continue
        try:
            price = float(fill['price'])
            size = float(fill['size'])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if price < 0.50:
            continue
        if price < 0.80:
            name = '0.50-0.80'
        elif price < 0.90:
            name = '0.80-0.90'
        elif price <= 0.95:
            name = '0.90-0.95'
        else:
            name = '>0.95'
        band = bands[name]
        cost = price * size
        band['fills'] += 1
        band['shares'] += size
        winner = settled.get(str(fill.get('cond') or '').lower())
        if (isinstance(winner, dict) and isinstance(winner.get('yes'), bool)
                and isinstance(winner.get('no'), bool)
                and winner['yes'] != winner['no']):
            band['settled_cost'] += cost
            band['settled_payout'] += size if winner['no'] else 0.0
        else:
            band['unresolved_cost'] += cost
    for band in bands.values():
        for key in ('shares', 'settled_cost', 'settled_payout',
                    'unresolved_cost'):
            band[key] = round(band[key], 10)
        band['settled_pnl'] = round(
            band['settled_payout'] - band['settled_cost'], 10)
        band['settled_roi'] = (
            band['settled_pnl'] / band['settled_cost']
            if band['settled_cost'] > 1e-12 else None)
    return {
        'basis': 'NO-leg fill attribution at official settlement; excludes YES hedges, merges and cash recycling',
        **bands,
    }


def fresh_yes_violations(payload: dict[str, Any]) -> int:
    """Count YES fills that lacked an earlier NO fill in the same condition."""
    seen_no = set()
    violations = 0
    indexed = list(enumerate(payload.get('fills') or []))
    indexed.sort(key=lambda item: (float(item[1].get('ts') or 0), item[0])
                 if isinstance(item[1], dict) else (float('inf'), item[0]))
    for _index, fill in indexed:
        if not isinstance(fill, dict):
            continue
        cond = str(fill.get('cond') or '')
        leg = str(fill.get('leg') or '').lower()
        if leg == 'no':
            if cond:
                seen_no.add(cond)
        elif leg == 'yes' and cond not in seen_no:
            violations += 1
    return violations


NO_ONLY_VIOLATION = 'NO-only protocol violation: fresh YES fill observed'


DATA_QUALITY_PREFIX = 'DATA QUALITY violation: '


def data_quality_violation(
        metrics: dict[str, Any], *,
        min_fresh_book_coverage_avg: float = DEFAULT_MIN_FRESH_BOOK_COVERAGE_AVG,
        min_fresh_book_coverage_min: float = DEFAULT_MIN_FRESH_BOOK_COVERAGE_MIN,
        min_server_book_coverage: float = DEFAULT_MIN_SERVER_BOOK_COVERAGE,
        min_depth_book_coverage: float = DEFAULT_MIN_DEPTH_BOOK_COVERAGE,
        min_fill_depth_coverage: float = 1.0,
        max_fills_without_full_depth: int = 0,
        min_settlement_coverage: float = DEFAULT_MIN_SETTLEMENT_COVERAGE,
        max_stale_book_cost: float = DEFAULT_MAX_STALE_BOOK_COST,
        max_nobook_book_cost: float = DEFAULT_MAX_NOBOOK_BOOK_COST,
) -> str | None:
    """Reject a replay whose order-book inputs are too stale/incomplete.

    A queue model is not auditable when quote allocation repeatedly runs on a
    stale or missing touch.  These checks gate the input evidence, independent
    of whether the resulting PnL happens to be positive.
    """
    try:
        coverage = float(metrics.get('fresh_book_coverage_avg'))
    except (TypeError, ValueError, OverflowError):
        coverage = float('nan')
    if not math.isfinite(coverage) or coverage < float(min_fresh_book_coverage_avg):
        shown = 'missing' if not math.isfinite(coverage) else f'{coverage:.4f}'
        return (DATA_QUALITY_PREFIX + 'fresh book coverage '
                f'{shown} < {float(min_fresh_book_coverage_avg):.4f}')
    try:
        coverage_min = float(metrics.get('fresh_book_coverage_min'))
    except (TypeError, ValueError, OverflowError):
        coverage_min = float('nan')
    if (not math.isfinite(coverage_min)
            or coverage_min < float(min_fresh_book_coverage_min)):
        shown = 'missing' if not math.isfinite(coverage_min) else f'{coverage_min:.4f}'
        return (DATA_QUALITY_PREFIX + 'minimum fresh book coverage '
                f'{shown} < {float(min_fresh_book_coverage_min):.4f}')
    stale = float(metrics.get('stale_book_cost_max') or 0.0)
    if not math.isfinite(stale) or stale < 0:
        return DATA_QUALITY_PREFIX + 'stale book cost is invalid'
    if stale > float(max_stale_book_cost) + 1e-9:
        return (DATA_QUALITY_PREFIX + 'stale book cost '
                f'${stale:.4f} > ${float(max_stale_book_cost):.4f}')
    nobook = float(metrics.get('nobook_book_cost_max') or 0.0)
    if not math.isfinite(nobook) or nobook < 0:
        return DATA_QUALITY_PREFIX + 'missing book cost is invalid'
    if nobook > float(max_nobook_book_cost) + 1e-9:
        return (DATA_QUALITY_PREFIX + 'missing book cost '
                f'${nobook:.4f} > ${float(max_nobook_book_cost):.4f}')
    try:
        server_coverage = float(metrics.get('server_book_coverage'))
    except (TypeError, ValueError, OverflowError):
        server_coverage = float('nan')
    if (not math.isfinite(server_coverage)
            or server_coverage < float(min_server_book_coverage)):
        shown = ('missing' if not math.isfinite(server_coverage)
                 else f'{server_coverage:.4f}')
        return (DATA_QUALITY_PREFIX + 'server book provenance '
                f'{shown} < {float(min_server_book_coverage):.4f}')
    try:
        depth_coverage = float(metrics.get('depth_book_coverage'))
    except (TypeError, ValueError, OverflowError):
        depth_coverage = float('nan')
    if (not math.isfinite(depth_coverage)
            or depth_coverage < float(min_depth_book_coverage)):
        shown = 'missing' if not math.isfinite(depth_coverage) else f'{depth_coverage:.4f}'
        return (DATA_QUALITY_PREFIX + 'full depth coverage '
                f'{shown} < {float(min_depth_book_coverage):.4f}')
    fills = int(metrics.get('fills') or 0)
    missing_quote = metrics.get('fills_missing_quote_age')
    stale_quote = metrics.get('fills_stale_quote')
    if fills > 0:
        if (not isinstance(missing_quote, int) or not isinstance(stale_quote, int)
                or missing_quote < 0 or stale_quote < 0):
            return (DATA_QUALITY_PREFIX +
                    'fill quote provenance metrics are missing')
        if missing_quote or stale_quote:
            return (DATA_QUALITY_PREFIX + 'fill quote provenance incomplete: '
                    f'missing_age={missing_quote}, stale={stale_quote}')
        try:
            age_max = float(metrics.get('fill_quote_age_max'))
        except (TypeError, ValueError, OverflowError):
            age_max = float('nan')
        if not math.isfinite(age_max) or age_max < 0:
            return DATA_QUALITY_PREFIX + 'fill quote age is invalid'

        # Settlement is a separate execution fact.  Validate it before the
        # fill-depth provenance block so an incomplete settlement tape reports
        # its actual cause even when older replay output lacks newer depth
        # metrics.  Both checks remain fail-closed.
        try:
            settlement_coverage = float(metrics.get('settlement_coverage'))
        except (TypeError, ValueError, OverflowError):
            settlement_coverage = float('nan')
        if (not math.isfinite(settlement_coverage)
                or not 0.0 <= settlement_coverage <= 1.0):
            shown = ('missing' if not math.isfinite(settlement_coverage)
                     else f'{settlement_coverage:.4f}')
            return (DATA_QUALITY_PREFIX + 'settlement coverage '
                    f'{shown} is invalid')
        if settlement_coverage < float(min_settlement_coverage):
            return (DATA_QUALITY_PREFIX + 'settlement coverage '
                    f'{settlement_coverage:.4f} < '
                    f'{float(min_settlement_coverage):.4f}')

        missing_fee = metrics.get('fills_missing_fee_schedule')
        if (not isinstance(missing_fee, int) or isinstance(missing_fee, bool)
                or missing_fee < 0):
            return DATA_QUALITY_PREFIX + 'fee provenance metrics are missing'
        if missing_fee:
            return (DATA_QUALITY_PREFIX + 'fee provenance incomplete: '
                    f'fills_missing_fee_schedule={missing_fee}')
        fee_paid = metrics.get('fee_paid')
        if (not isinstance(fee_paid, (int, float))
                or isinstance(fee_paid, bool)
                or not math.isfinite(float(fee_paid)) or float(fee_paid) < 0):
            return DATA_QUALITY_PREFIX + 'fee paid is missing or invalid'
        fills_list = metrics.get('_fills')
        if fills > 0 and not isinstance(fills_list, list):
            return (DATA_QUALITY_PREFIX +
                    'retained fill rows are missing; summary counters alone '
                    'cannot prove per-fill execution evidence')
        if isinstance(fills_list, list):
            fee_violation = per_fill_fee_evidence_violation(fills_list)
            if fee_violation:
                return (DATA_QUALITY_PREFIX + 'per-fill fee evidence '
                        f'incomplete: {fee_violation}')

        # Aggregate book coverage is not enough: every actual fill must have
        # full L2 evidence for the queue/maker or sweep/taker leg that produced
        # it.  A touch-size or missing-size fallback is an execution-model
        # assumption, not observed depth, and cannot support a complete replay.
        depth_count_keys = (
            'fills_without_full_depth',
            'fills_missing_depth_provenance',
            'maker_fills_without_full_depth',
            'completion_fills_without_full_depth',
        )
        depth_counts = {key: metrics.get(key) for key in depth_count_keys}
        if (any(not isinstance(value, int) or isinstance(value, bool)
                or value < 0 for value in depth_counts.values())):
            return (DATA_QUALITY_PREFIX +
                    'fill depth provenance metrics are missing')
        maker_fallback = depth_counts['maker_fills_without_full_depth']
        completion_fallback = depth_counts[
            'completion_fills_without_full_depth']
        if (depth_counts['fills_without_full_depth']
                > int(max_fills_without_full_depth)
                or depth_counts['fills_missing_depth_provenance'] > 0):
            return (DATA_QUALITY_PREFIX +
                    'fill depth provenance incomplete: '
                    f"without_full_depth={depth_counts['fills_without_full_depth']}, "
                    f"missing_provenance={depth_counts['fills_missing_depth_provenance']}, "
                    f"maker_fallback={maker_fallback}, "
                    f"completion_fallback={completion_fallback}")
        if maker_fallback or completion_fallback:
            return (DATA_QUALITY_PREFIX +
                    'fill depth provenance incomplete: '
                    f'maker_fallback={maker_fallback}, '
                    f'completion_fallback={completion_fallback}')
        if (maker_fallback + completion_fallback
                != depth_counts['fills_without_full_depth']):
            return (DATA_QUALITY_PREFIX +
                    'fill depth provenance incomplete: fallback counts '
                    'disagree with fills without full depth')
        sources = metrics.get('fill_depth_sources')
        if not isinstance(sources, dict):
            return (DATA_QUALITY_PREFIX +
                    'fill depth source counts are missing or invalid')
        source_counts = {}
        for source, count in sources.items():
            if (not isinstance(source, str) or not source
                    or not isinstance(count, int) or isinstance(count, bool)
                    or count < 0):
                return (DATA_QUALITY_PREFIX +
                        'fill depth source counts are invalid')
            source_counts[source] = count
        if sum(source_counts.values()) != fills:
            return (DATA_QUALITY_PREFIX +
                    'fill depth source counts disagree with fills')
        full_l2_count = source_counts.get('full_l2', 0)
        expected_full = (fills
                         - depth_counts['fills_without_full_depth'])
        if full_l2_count != expected_full:
            return (DATA_QUALITY_PREFIX +
                    'fill depth source counts disagree with full-depth '
                    f'fills: full_l2={full_l2_count}, expected={expected_full}')
        try:
            fill_depth_coverage = float(metrics.get('fill_depth_coverage'))
        except (TypeError, ValueError, OverflowError):
            fill_depth_coverage = float('nan')
        if (not math.isfinite(fill_depth_coverage)
                or fill_depth_coverage < float(min_fill_depth_coverage) - 1e-9
                or fill_depth_coverage > 1.0 + 1e-9):
            shown = ('missing' if not math.isfinite(fill_depth_coverage)
                     else f'{fill_depth_coverage:.4f}')
            return (DATA_QUALITY_PREFIX + 'fill depth coverage '
                    f'{shown} < {float(min_fill_depth_coverage):.4f}')
        expected_coverage = 1.0 - (
            depth_counts['fills_without_full_depth'] / fills)
        if abs(fill_depth_coverage - expected_coverage) > 1e-9:
            return (DATA_QUALITY_PREFIX + 'fill depth coverage '
                    f'{fill_depth_coverage:.4f} disagrees with fill counts')
        per_fill_violation = metrics.get('per_fill_depth_evidence_violation')
        if per_fill_violation:
            return (DATA_QUALITY_PREFIX + 'per-fill depth evidence '
                    f'incomplete: {per_fill_violation}')
        # Own-order lifecycle is not provable from public book/print tapes.
        # This is the final, separate blocker after all public-data checks so a
        # specific fee/depth failure keeps its actual diagnosis.
        for index, fill in enumerate(fills_list):
            if not isinstance(fill, dict):
                continue
            if fill.get('own_order_lifecycle_verified') is True:
                continue
            if str(fill.get('cause') or '') == 'maker':
                return (DATA_QUALITY_PREFIX +
                        'own-order lifecycle unavailable: maker fill '
                        f'{index} has no authenticated order/fill evidence')
    return None


def per_fill_fee_evidence_violation(fills: Any) -> str | None:
    """Require explicit fee provenance on every retained fill."""
    if not isinstance(fills, list):
        return 'fills list is missing'
    for index, fill in enumerate(fills):
        if not isinstance(fill, dict):
            return f'fill {index} is not an object'
        fee = fill.get('fee')
        if (not isinstance(fee, (int, float)) or isinstance(fee, bool)
                or not math.isfinite(float(fee)) or float(fee) < 0):
            return f'fill {index} fee is missing or invalid'
        schedule = fill.get('fee_schedule')
        if not isinstance(schedule, dict):
            return f'fill {index} fee_schedule is missing'
        rate = schedule.get('rate')
        exponent = schedule.get('exponent')
        if (not isinstance(rate, (int, float)) or isinstance(rate, bool)
                or not math.isfinite(float(rate)) or not 0 <= float(rate) <= 1):
            return f'fill {index} fee rate is invalid'
        if (not isinstance(exponent, (int, float))
                or isinstance(exponent, bool)
                or not math.isfinite(float(exponent))
                or float(exponent) < 0 or float(exponent) != int(exponent)):
            return f'fill {index} fee exponent is invalid'
        if schedule.get('takerOnly') is not True:
            return f'fill {index} fee schedule is not taker-only'
        source = fill.get('fee_source')
        if source not in {'maker_zero_by_protocol', 'point_in_time_universe'}:
            return f'fill {index} fee source is invalid'
        if source == 'maker_zero_by_protocol' and abs(float(fee)) > 1e-12:
            return f'fill {index} maker fee is nonzero'
        if fill.get('cause') == 'completion' and source == 'point_in_time_universe':
            levels = fill.get('levels_used')
            if not isinstance(levels, list) or not levels:
                return f'fill {index} completion lacks consumed levels'
            try:
                # Use the same 5-decimal, per-level settlement arithmetic as
                # execution; never accept an aggregate check or a hardcoded
                # category rate.  The schedule above is the only authority.
                expected = float(pce.sweep_fee(
                    levels, fee_schedule=schedule))
            except (ValueError, TypeError, InvalidOperation) as exc:
                return f'fill {index} completion levels are invalid: {exc}'
            if abs(float(fee) - expected) > 1e-9:
                return (f'fill {index} fee does not recompute from levels: '
                        f'filled={fee}, expected={expected}')
    return None


def protocol_violation(scenario: dict[str, Any],
                       metrics: dict[str, Any]) -> str | None:
    """Return the frozen protocol failure for a pure-NO scenario, if any."""
    if not scenario.get('no_yes_init'):
        return None
    if int(metrics.get('fresh_yes_without_prior_no') or 0) > 0:
        return NO_ONLY_VIOLATION
    return None


def per_fill_depth_evidence_violation(summary: dict[str, Any],
                                       fills: Any) -> str | None:
    """Return why retained fills cannot prove full-L2 execution.

    Aggregate coverage counters are not enough: each retained fill must carry
    its own full-depth provenance.  Maker fills must identify finite queue-ahead
    shares; completion fills must reconcile their consumed levels with the
    filled size and average price.
    """
    expected = int(summary.get('fills') or 0)
    if not isinstance(fills, list):
        return 'fills list is missing'
    if len(fills) != expected:
        return f'fills list has {len(fills)} rows, summary says {expected}'
    for index, fill in enumerate(fills):
        if not isinstance(fill, dict):
            return f'fill {index} is not an object'
        if fill.get('depth_available') is not True:
            return f'fill {index} lacks explicit full-depth availability'
        if fill.get('depth_source') != 'full_l2':
            return f"fill {index} has depth source {fill.get('depth_source')!r}"
        if fill.get('depth_fallback_reason') is not None:
            return f"fill {index} carries fallback reason {fill.get('depth_fallback_reason')!r}"
        try:
            size = float(fill['size'])
            price = float(fill['price'])
        except (KeyError, TypeError, ValueError, OverflowError):
            return f'fill {index} has invalid size or price'
        if (not math.isfinite(size) or size <= 0
                or not math.isfinite(price) or price < 0 or price > 1):
            return f'fill {index} has invalid size or price'
        for key in ('depth_yes_book_hash', 'depth_no_book_hash'):
            if not isinstance(fill.get(key), str) or not fill.get(key):
                return f'fill {index} snapshot {key} is missing'
        # Synthetic provenance must be explicit.  A missing flag is unknown,
        # not permission to accept a potentially synthetic bootstrap book.
        if (fill.get('depth_synthetic') is not False
                or fill.get('yes_depth_synthetic') is not False
                or fill.get('no_depth_synthetic') is not False):
            return f'fill {index} snapshot is synthetic or has unknown provenance'
        sessions = fill.get('depth_session_ids')
        if (not isinstance(sessions, list) or len(sessions) != 2
                or any(not isinstance(value, str) or not value
                       for value in sessions)):
            return f'fill {index} snapshot session identity is missing'
        if sessions[0] != sessions[1]:
            return (f'fill {index} spans different L2 session snapshots: '
                    f'{sessions[0]!r} vs {sessions[1]!r}')
        for key in ('depth_yes_book_ts_ms', 'depth_no_book_ts_ms',
                    'depth_book_ts_ms', 'depth_last_applied_server_ts_ms',
                    'depth_last_received_ts',
                    'depth_last_applied_received_ts'):
            value = fill.get(key)
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                number = float('nan')
            if not math.isfinite(number) or number <= 0:
                return f'fill {index} snapshot {key} is invalid'
        if fill.get('depth_source') == 'full_l2':
            try:
                fill_ts = float(fill['ts'])
            except (KeyError, TypeError, ValueError, OverflowError):
                fill_ts = float('nan')
            if not math.isfinite(fill_ts) or fill_ts <= 0:
                return f'fill {index} fill timestamp is invalid'
            if float(fill['depth_last_applied_server_ts_ms']) > fill_ts * 1000.0 + 1e-9:
                return f'fill {index} depth snapshot postdates the fill'
            if float(fill['depth_last_received_ts']) > fill_ts + 1e-9:
                return f'fill {index} depth receive time postdates the fill'
        leg = fill.get('leg')
        if leg not in {'yes', 'no'}:
            return f'fill {index} has unknown leg {leg!r}'
        if fill.get('depth_book_hash') != fill.get(f'depth_{leg}_book_hash'):
            return f'fill {index} leg book identity disagrees with snapshot'
        if (float(fill['depth_book_ts_ms'])
                != float(fill[f'depth_{leg}_book_ts_ms'])):
            return f'fill {index} leg book identity disagrees with snapshot'
        if fill.get('depth_causal_complete') is not True:
            return f'fill {index} snapshot causal timing is incomplete'
        cause = fill.get('cause')
        if cause == 'maker':
            try:
                ahead = float(fill['depth_ahead_shares'])
            except (KeyError, TypeError, ValueError, OverflowError):
                return f'fill {index} lacks queue-ahead evidence'
            if not math.isfinite(ahead) or ahead < 0:
                return f'fill {index} has invalid queue-ahead evidence'
        elif cause == 'completion':
            levels = fill.get('levels_used')
            if not isinstance(levels, list) or not levels:
                return f'fill {index} lacks consumed ask levels'
            level_size = 0.0
            level_cost = 0.0
            for level in levels:
                if not isinstance(level, dict):
                    return f'fill {index} has an invalid ask level'
                try:
                    level_price = float(level['price'])
                    take = float(level['size'])
                except (KeyError, TypeError, ValueError, OverflowError):
                    return f'fill {index} has an invalid ask level'
                if (not math.isfinite(level_price) or not 0 <= level_price <= 1
                        or not math.isfinite(take) or take <= 0):
                    return f'fill {index} has an invalid ask level'
                level_size += take
                level_cost += take * level_price
            if abs(level_size - size) > 1e-9:
                return f'fill {index} ask levels do not sum to filled size'
            average = level_cost / level_size if level_size > 0 else float('nan')
            if not math.isfinite(average) or abs(average - price) > 1e-9:
                return f'fill {index} ask levels do not match fill price'
            if fill.get('depth_levels_used') != len(levels):
                return f'fill {index} level count provenance disagrees'
        else:
            return f'fill {index} has unknown cause {cause!r}'
    return None


def parse_replay(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text())
    if not isinstance(payload, dict) or not isinstance(payload.get('summary'), dict):
        raise ValueError('replay output has no summary')
    summary = payload['summary']
    buy_cost = float(summary.get('buy_cost') or 0.0)
    net = float(summary.get('realized_total', summary.get('total')) or 0.0)
    metrics = {
        'net_pnl': net,
        'roi': (net / buy_cost if buy_cost > 1e-12 else None),
        'fills': int(summary.get('fills') or 0),
        'buy_cost': buy_cost,
        'settlement_coverage': summary.get('settlement_coverage'),
        'unresolved_cost': float(summary.get('unresolved_cost') or 0.0),
        'max_inventory_cost': float(summary.get('max_inv') or 0.0),
        'max_event_inventory_cost': float(summary.get('max_event_inv') or 0.0),
        'max_drawdown_cost': float(summary.get('maxdd_mkt_cost') or 0.0),
        'max_drawdown_mark': float(summary.get('maxdd_mkt') or 0.0),
        'max_drawdown_last_mid': float(
            summary.get('maxdd_mkt_last_mid') or 0.0),
        'fresh_book_coverage_avg': summary.get('fresh_book_coverage_avg'),
        'fresh_book_coverage_min': summary.get('fresh_book_coverage_min'),
        'stale_book_cost_max': float(summary.get('stale_book_cost_max') or 0.0),
        'nobook_book_cost_max': float(summary.get('nobook_book_cost_max') or 0.0),
        'server_book_coverage': summary.get('server_book_coverage'),
        'depth_book_coverage': summary.get('depth_book_coverage'),
        'fills_missing_quote_age': summary.get('fills_missing_quote_age'),
        'fills_stale_quote': summary.get('fills_stale_quote'),
        'fill_quote_age_max': summary.get('fill_quote_age_max'),
        'fills_without_full_depth': summary.get('fills_without_full_depth'),
        'fills_missing_depth_provenance': summary.get(
            'fills_missing_depth_provenance'),
        'maker_fills_without_full_depth': summary.get(
            'maker_fills_without_full_depth'),
        'completion_fills_without_full_depth': summary.get(
            'completion_fills_without_full_depth'),
        'fill_depth_coverage': summary.get('fill_depth_coverage'),
        'fill_depth_sources': summary.get('fill_depth_sources'),
        'fill_depth_fallback_reasons': summary.get(
            'fill_depth_fallback_reasons'),
        'fills_missing_fee_schedule': summary.get(
            'fills_missing_fee_schedule'),
        'fee_paid': summary.get('fee_paid'),
        'fee_schedule_fill_sources': summary.get(
            'fee_schedule_fill_sources'),
        'per_fill_depth_evidence_violation': (
            per_fill_depth_evidence_violation(summary, payload.get('fills'))),
        'per_fill_fee_evidence_violation': (
            per_fill_fee_evidence_violation(payload.get('fills'))),
        '_fills': payload.get('fills'),
        'positions': int(summary.get('positions') or 0),
        'events': len(summary.get('event_pnl') or {}),
        'fresh_yes_without_prior_no': fresh_yes_violations(payload),
    }
    return {
        'summary': summary,
        'metrics': metrics,
        'band_attribution': settlement_band_attribution(payload),
        'config': payload.get('config'),
        'effective_config': payload.get('effective_config'),
        'sha256': _sha256(path),
        'bytes': Path(path).stat().st_size,
    }


def aggregate_report(*, run_id: str, input_manifest: dict[str, Any],
                     results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate scenarios while enforcing fail-closed status semantics.

    A caller-supplied ``status=complete`` is not authoritative: a row that
    carries an error (especially a data-quality violation) is failed.  This
    prevents stale or partially re-summarized rows from being ranked as
    complete evidence.
    """
    completed = [row for row in results
                 if row.get('status') == 'complete' and not row.get('error')]
    failed = [row for row in results
              if row.get('status') != 'complete' or row.get('error')]
    ranked = sorted(
        completed,
        key=lambda row: float(row.get('metrics', {}).get('net_pnl') or 0.0),
        reverse=True)
    return {
        'schema': 'research_backtest_report_v1',
        'run_id': run_id,
        'generated_at_utc': _utc(),
        'status': 'complete' if not failed else 'partial',
        'input_manifest': input_manifest,
        'scenario_count': len(results),
        'completed': len(completed),
        'failed': len(failed),
        'best_by_net_pnl': (
            ranked[0]['scenario']['name'] if ranked else None),
        'results': results,
        'failures': [
            {
                'scenario': row['scenario']['name'],
                'window': row['window']['name'],
                'error': row.get('error'),
                'log': row.get('log'),
            }
            for row in failed
        ],
        'claims': {
            'historical_only': True,
            'forward_wait_used': False,
            'live_orders': 0,
            'credentials_read': 0,
        },
    }


def _file_manifest(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {'path': str(path), 'exists': False}
    stat = path.stat()
    return {
        'path': str(path),
        'exists': True,
        'size': stat.st_size,
        'mtime_epoch': stat.st_mtime,
        'mtime_utc': _utc(stat.st_mtime),
    }


def _resolution_manifest(path: Path | None) -> tuple[dict[str, Any], str, int | None]:
    if path is None:
        return ({'path': None, 'exists': False},
                'coarse_end_plus_grace_fallback', None)
    manifest = _file_manifest(Path(path))
    if not manifest.get('exists'):
        return manifest, 'resolution_times_missing', None
    manifest['sha256'] = _sha256(path)
    try:
        payload = json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f'resolution-times sidecar is unreadable: {path}') from exc
    if not isinstance(payload, dict):
        raise ValueError('resolution-times sidecar must be a JSON object')
    times = payload.get('times')
    if not isinstance(times, dict):
        # A bare condition->timestamp map is accepted by the replay.  Preserve
        # it without pretending that absent summary metadata was observed.
        times = payload
    missing = payload.get('missing_settled')
    missing = missing if isinstance(missing, list) else []
    errors = payload.get('scan_errors')
    errors = errors if isinstance(errors, list) else []
    manifest.update({
        'source': payload.get('source'),
        'generated': payload.get('generated'),
        'conditions': payload.get('conditions'),
        'resolved': (payload.get('resolved')
                     if isinstance(payload.get('resolved'), int)
                     else len(times)),
        'timestamped': len(times),
        'missing_settled': len(missing),
        'scan_errors': len(errors),
        'complete': not missing and not errors,
    })
    return manifest, 'exact_resolution_timestamps', len(missing)


def _depth_manifest(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {'path': None, 'exists': False, 'complete': False,
                'error': 'depth tape not supplied'}
    path = Path(path)
    manifest = _file_manifest(path)
    if not manifest.get('exists'):
        raise ValueError(f'depth tape does not exist: {path}')
    summary_path = path.with_suffix('.summary.json')
    if not summary_path.exists():
        raise ValueError(f'depth summary does not exist: {summary_path}')
    try:
        summary = json.loads(summary_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f'depth summary is unreadable: {summary_path}') from exc
    if not isinstance(summary, dict):
        raise ValueError('depth summary must be a JSON object')
    if summary.get('schema') != 'poly_weather_l2_depth_tape_summary_v1':
        raise ValueError('depth summary has an unexpected schema')
    required = ('rows', 'empty_rows', 'depth_available', 'depth_missing')
    for key in required:
        value = summary.get(key)
        if not isinstance(value, int) or value < 0:
            raise ValueError(f'depth summary lacks a valid {key}')
    l2_paths = summary.get('l2_events')
    if not isinstance(l2_paths, list) or not l2_paths:
        raise ValueError('depth summary lacks L2 event sources')
    l2_manifests = [_file_manifest(Path(raw)) for raw in l2_paths]
    missing_inputs = [row['path'] for row in l2_manifests
                      if not row.get('exists')]
    nonempty = max(0, int(summary['rows']) - int(summary['empty_rows']))
    accounted = int(summary['depth_available']) + int(summary['depth_missing'])
    replay = summary.get('replay') or {}
    replay_manifest = (replay.get('manifest')
                       if isinstance(replay, dict) else None)
    l2_coverage_complete = (
        isinstance(replay_manifest, dict)
        and replay_manifest.get('coverage_complete') is True)
    # ``coverage_complete`` means every token had a usable state.  It does not
    # prove the absence of small timestamp regressions or skipped stale
    # snapshots.  Strict execution backtests require an explicit strict-clean
    # flag from the replay/depth artifact.
    l2_strict_clean = bool(
        isinstance(replay_manifest, dict)
        and replay_manifest.get('coverage_complete') is True
        and replay_manifest.get('clean_sessions') == replay_manifest.get('verified_sessions')
        and replay_manifest.get('verified_sessions', 0) > 0)
    # Session coverage alone does not prove that the bridge attached depth to
    # any usable touch row.  Zero available rows is a failed artifact even if
    # every scanned session was closed cleanly.
    depth_rows_complete = bool(int(summary['depth_available']) > 0)
    manifest.update({
        'summary_path': str(summary_path),
        'summary_sha256': _sha256(summary_path),
        'summary': {
            'schema': summary.get('schema'),
            'rows': int(summary['rows']),
            'empty_rows': int(summary['empty_rows']),
            'nonempty_rows': nonempty,
            'depth_available': int(summary['depth_available']),
            'depth_missing': int(summary['depth_missing']),
            'depth_top_mismatches': summary.get('depth_top_mismatches'),
            'missing_conditions_count': len(summary.get('missing_conditions') or []),
            'replay': replay,
            'l2_coverage_complete': l2_coverage_complete,
            'l2_strict_clean': l2_strict_clean,
            'clean_sessions': replay_manifest.get('clean_sessions') if isinstance(replay_manifest, dict) else None,
            'verified_sessions': replay_manifest.get('verified_sessions') if isinstance(replay_manifest, dict) else None,
        },
        'l2_events': l2_manifests,
        'complete': (not missing_inputs and accounted == nonempty
                     and depth_rows_complete and l2_coverage_complete
                     and l2_strict_clean),
        'missing_l2_inputs': missing_inputs,
    })
    return manifest


def input_manifest(*, books: Path, gt: Path, trades: Path,
                   universe: Path, current_universe: Path,
                   universe_old: Path | None = None, settled: Path | None = None,
                   family: str = DEFAULT_FAMILY,
                   resolution_times: Path | None = None,
                   depth_books: Path | None = None) -> dict[str, Any]:
    if current_universe is None:
        current_universe = DEFAULT_CURRENT_UNIVERSE
    if universe_old is None:
        universe_old = DEFAULT_UNIVERSE_OLD
    if settled is None:
        raise ValueError('settled path is required')
    resolution_manifest, settlement_mode, missing_timestamps = (
        _resolution_manifest(resolution_times))
    depth_manifest = _depth_manifest(depth_books)
    replay_books = Path(depth_books) if depth_books is not None else Path(books)
    return {
        'books': _file_manifest(replay_books),
        'touch_books': _file_manifest(Path(books)),
        'depth_tape': depth_manifest,
        'print_history': _file_manifest(gt),
        'realtime_trades': _file_manifest(trades),
        'universe_history': _file_manifest(universe),
        'current_universe': _file_manifest(current_universe),
        'universe_old': _file_manifest(universe_old),
        'family': family,
        'fee_schedule_source': 'causal_universe_hist_at_fill',
        'settled': _file_manifest(settled),
        'replay_code_sha256': _sha256(DEFAULT_REPLAY),
        'preregistration_sha256': (
            _sha256(ROOT / 'data' / 'research' / 'strategy_lab' /
                    'PREREGISTRATION.json')
            if (ROOT / 'data' / 'research' / 'strategy_lab' /
                'PREREGISTRATION.json').exists() else None),
        'scenario_config_sha256': hashlib.sha256(json.dumps(
            DEFAULT_SCENARIOS, sort_keys=True, separators=(',', ':')).encode()
        ).hexdigest(),
        'resolution_times': resolution_manifest,
        'settlement_mode': settlement_mode,
        'settlement_missing_timestamps': missing_timestamps,
        'settlement_note': (
            'Only conditions with an exact timestamp at/before the cutoff are '
            'settled; missing timestamps remain unresolved.'
            if settlement_mode == 'exact_resolution_timestamps' else
            'A winner is assumed known once endDate + grace <= settle cutoff; '
            'this is a coarse causal fallback.'),
    }


def _write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        '# Historical strategy backtest',
        '',
        f"- run: `{report['run_id']}`",
        f"- status: **{report['status']}**",
        '- forward wait: **none**',
        f"- completed: {report['completed']} / {report['scenario_count']}",
        '',
        '| window | scenario | status | fills | fresh YES | net PnL | ROI | mark DD | last-mid DD | settle coverage | stale cost |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for row in report['results']:
        m = row.get('metrics') or {}
        roi = m.get('roi')
        lines.append(
            f"| {row['window']['name']} | {row['scenario']['name']} | "
            f"{row['status']} | {m.get('fills', '')} | "
            f"{m.get('fresh_yes_without_prior_no', '')} | "
            f"{m.get('net_pnl', ''):.4f} | "
            f"{(roi if roi is not None else 0):.4%} | "
            f"{m.get('max_drawdown_mark', 0):.4f} | "
            f"{m.get('max_drawdown_last_mid', 0):.4f} | "
            f"{(m.get('settlement_coverage') or 0):.2%} | "
            f"{(m.get('fresh_book_coverage_avg') or 0):.2%} | "
            f"{m.get('stale_book_cost_max', 0):.4f} | "
            f"{m.get('nobook_book_cost_max', 0):.4f} |"
            if row['status'] == 'complete' else
            f"| {row['window']['name']} | {row['scenario']['name']} | "
            f"{row['status']} |  |  |  |  |  |  |  |  |  |")
    lines.extend([
        '',
        'Mark drawdown uses recorded book marks. The `last-mid DD` and `stale cost` columns expose mark uncertainty; a low fresh-book coverage is not a zero-drawdown result.',
        '',
        '## NO-leg settlement attribution',
        '',
        'This is fill-level attribution; it excludes YES hedges, merges and cash recycling.',
        '',
        '| window | scenario | band | settled PnL | ROI | unresolved cost |',
        '|---|---|---|---:|---:|---:|',
    ])
    for row in report['results']:
        attribution = row.get('band_attribution') or {}
        for band_name in ('0.80-0.90', '0.90-0.95', '>0.95'):
            band = attribution.get(band_name)
            if not band:
                continue
            roi = band.get('settled_roi')
            lines.append(
                f"| {row['window']['name']} | {row['scenario']['name']} | "
                f"{band_name} | {band.get('settled_pnl', 0):.4f} | "
                f"{(roi if roi is not None else 0):.2%} | "
                f"{band.get('unresolved_cost', 0):.4f} |")
    lines.extend([
        '',
        '## Decision rule',
        '',
        '- Reject a scenario if net PnL is negative or settlement coverage is below 99%.',
        '- Reject a replay when fresh-book coverage is below 95%, or when stale/missing-book cost is nonzero.',
        '- Reject a replay unless server timestamps, non-synthetic full L2, per-fill depth, fees, and exact L2 session coverage all pass.',
        '- Prefer the simpler core band when a layered variant does not add robust net PnL at 3x queue stress.',
        '- These are historical replays on local tape, not a forward sample.',
        '',
    ])
    path.write_text('\n'.join(lines))


def resummarize_run(run_dir: str | Path) -> dict[str, Any]:
    """Recompute metrics and band attribution from an existing raw run."""
    run_dir = Path(run_dir)
    report_path = run_dir / 'RESULTS.json'
    report = json.loads(report_path.read_text())
    input_manifest = report.get('input_manifest') or {}
    depth_status = input_manifest.get('depth_tape') or {}
    resolution_status = input_manifest.get('resolution_times') or {}
    enriched = []
    for row in report.get('results') or []:
        if row.get('status') != 'complete' or not row.get('raw_result'):
            enriched.append(row)
            continue
        parsed = parse_replay(run_dir / row['raw_result'])
        updated = dict(row)
        updated.update({
            'metrics': parsed['metrics'],
            'summary': parsed['summary'],
            'band_attribution': parsed['band_attribution'],
            'raw_sha256': parsed['sha256'],
            'raw_bytes': parsed['bytes'],
        })
        violation = (protocol_violation(
            updated.get('scenario') or {}, parsed['metrics'])
                     or data_quality_violation(parsed['metrics']))
        if (not violation
                and input_manifest.get('depth_tape', {}).get('path')
                and depth_status.get('complete') is not True):
            violation = DATA_QUALITY_PREFIX + 'L2 session/depth coverage is incomplete'
        if (not violation
                and input_manifest.get('resolution_times', {}).get('path')
                and resolution_status.get('complete') is not True):
            violation = DATA_QUALITY_PREFIX + 'resolution timestamps are incomplete'
        if violation:
            updated['status'] = 'failed'
            updated['error'] = violation
        enriched.append(updated)
    report['results'] = enriched
    completed = [row for row in enriched if row.get('status') == 'complete']
    failed = [row for row in enriched if row.get('status') != 'complete']
    report.update({
        'generated_at_utc': _utc(),
        'status': 'complete' if not failed else 'partial',
        'completed': len(completed),
        'failed': len(failed),
        'scenario_count': len(enriched),
    })
    ranked = sorted(
        completed,
        key=lambda row: float(row.get('metrics', {}).get('net_pnl') or 0.0),
        reverse=True)
    report['best_by_net_pnl'] = (
        ranked[0]['scenario']['name'] if ranked else None)
    report['failures'] = [
        {
            'scenario': row['scenario']['name'],
            'window': row['window']['name'],
            'error': row.get('error'),
            'log': row.get('log'),
        }
        for row in failed
    ]
    tmp = report_path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    os.replace(tmp, report_path)
    _write_markdown(report, run_dir / 'REPORT.md')
    return report


def run_matrix(*, scenarios: list[dict[str, Any]], windows: list[Window],
               out_root: Path, books: Path, gt: Path, trades: Path,
               universe: Path, current_universe: Path,
               universe_old: Path | None = None, settled: Path | None = None,
               family: str = DEFAULT_FAMILY,
               resolution_times: Path | None = None,
               depth_books: Path | None = None,
               dry_run: bool = False, timeout_seconds: float = 1800,
               allow_failed: bool = True) -> tuple[Path, dict[str, Any]]:
    if current_universe is None:
        current_universe = DEFAULT_CURRENT_UNIVERSE
    if universe_old is None:
        universe_old = DEFAULT_UNIVERSE_OLD
    if settled is None:
        raise ValueError('settled path is required')
    replay_books = Path(depth_books) if depth_books is not None else Path(books)
    tape_start, tape_end = read_jsonl_bounds(replay_books)
    for window in windows:
        validate_window(window, tape_start=tape_start, tape_end=tape_end)
    run_id = dt.datetime.now(dt.timezone.utc).strftime(
        'strategy_lab_%Y%m%dT%H%M%SZ')
    run_dir = out_root / run_id
    if not dry_run:
        run_dir.mkdir(parents=True, exist_ok=False)
    elif out_root.exists() and any(out_root.iterdir()):
        pass
    raw_dir = run_dir / 'raw'
    log_dir = run_dir / 'logs'
    if not dry_run:
        raw_dir.mkdir()
        log_dir.mkdir()
    results = []
    manifest = input_manifest(
        books=books, gt=gt, trades=trades, universe=universe,
        current_universe=current_universe, universe_old=universe_old,
        settled=settled, family=family,
        resolution_times=resolution_times, depth_books=depth_books)
    manifest.update({
        'replay_books': str(replay_books),
        'scenario_config_sha256': hashlib.sha256(json.dumps(
            scenarios, sort_keys=True, separators=(',', ':')).encode()
        ).hexdigest(),
        'tape_start': tape_start,
        'tape_start_utc': _utc(tape_start) if tape_start else None,
        'tape_end': tape_end,
        'tape_end_utc': _utc(tape_end) if tape_end else None,
        'scenarios': scenarios,
        'windows': [window.to_dict() for window in windows],
    })
    for window in windows:
        for scenario in scenarios:
            stem = f"{window.name}__{scenario['name']}"
            out = raw_dir / f'{stem}.json'
            log = log_dir / f'{stem}.log'
            cmd = build_replay_command(
                python=sys.executable, root=ROOT, scenario=scenario,
                window=window, out=out, books=replay_books, gt=gt, trades=trades,
                universe=universe, current_universe=current_universe,
                universe_old=universe_old, settled=settled, family=family,
                replay=DEFAULT_REPLAY, resolution_times=resolution_times)
            if dry_run:
                print(json.dumps({
                    'scenario': scenario['name'], 'window': window.name,
                    'command': cmd}, sort_keys=True))
                continue
            started = time.time()
            try:
                proc = subprocess.run(
                    cmd, cwd=ROOT, capture_output=True, text=True,
                    timeout=float(timeout_seconds))
                log.write_text(
                    f"$ {' '.join(cmd)}\n\nSTDOUT\n{proc.stdout}\n\n"
                    f"STDERR\n{proc.stderr}\n")
            except subprocess.TimeoutExpired as exc:
                log.write_text(
                    f"$ {' '.join(cmd)}\n\ntimeout after {timeout_seconds}s\n")
                results.append({
                    'scenario': scenario, 'window': window.to_dict(),
                    'status': 'failed', 'error': 'timeout',
                    'log': str(log.relative_to(run_dir)), 'metrics': {},
                })
                continue
            if proc.returncode != 0:
                results.append({
                    'scenario': scenario, 'window': window.to_dict(),
                    'status': 'failed',
                    'error': f'process exited {proc.returncode}',
                    'log': str(log.relative_to(run_dir)), 'metrics': {},
                    'duration_seconds': round(time.time() - started, 3),
                })
                if not allow_failed:
                    break
                continue
            try:
                parsed = parse_replay(out)
            except Exception as exc:  # noqa: BLE001 - preserve failed artifact
                results.append({
                    'scenario': scenario, 'window': window.to_dict(),
                    'status': 'failed',
                    'error': f'{type(exc).__name__}: {exc}',
                    'log': str(log.relative_to(run_dir)), 'metrics': {},
                })
                continue
            violation = (protocol_violation(scenario, parsed['metrics'])
                         or data_quality_violation(parsed['metrics']))
            if not violation and depth_books is not None:
                depth_status = manifest.get('depth_tape') or {}
                if depth_status.get('complete') is not True:
                    violation = (
                        DATA_QUALITY_PREFIX +
                        'L2 session/depth coverage is incomplete')
            if (not violation and resolution_times is not None
                    and (manifest.get('resolution_times') or {}).get(
                        'complete') is not True):
                violation = (
                    DATA_QUALITY_PREFIX +
                    'resolution timestamps are incomplete')
            if violation:
                results.append({
                    'scenario': scenario, 'window': window.to_dict(),
                    'status': 'failed',
                    'error': violation,
                    'log': str(log.relative_to(run_dir)), 'metrics': parsed['metrics'],
                })
                continue
            results.append({
                'scenario': scenario,
                'window': window.to_dict(),
                'status': 'complete',
                'metrics': parsed['metrics'],
                'summary': parsed['summary'],
                'band_attribution': parsed['band_attribution'],
                'raw_result': str(out.relative_to(run_dir)),
                'raw_sha256': parsed['sha256'],
                'raw_bytes': parsed['bytes'],
                'duration_seconds': round(time.time() - started, 3),
            })
        if not allow_failed and any(row['status'] != 'complete' for row in results):
            break
    if dry_run:
        return run_dir, {'status': 'dry_run', 'results': []}
    report = aggregate_report(
        run_id=run_id, input_manifest=manifest, results=results)
    json_path = run_dir / 'RESULTS.json'
    md_path = run_dir / 'REPORT.md'
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    _write_markdown(report, md_path)
    print(json.dumps({
        'run_dir': str(run_dir),
        'status': report['status'],
        'completed': report['completed'],
        'failed': report['failed'],
        'best_by_net_pnl': report['best_by_net_pnl'],
        'report': str(md_path),
    }, indent=2, sort_keys=True))
    return run_dir, report


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', action='append', default=None,
                        help='run only named scenarios (repeatable)')
    parser.add_argument('--window', action='append', default=None,
                        help='run only named historical windows (repeatable)')
    parser.add_argument('--windows-file', default=None,
                        help='JSON list of named windows; replaces defaults')
    parser.add_argument('--exploratory', action='store_true',
                        help='include the two explicitly preregistered exploratory scenarios')
    parser.add_argument('--all-windows', action='store_true',
                        help='run development, validation and latest')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--resummarize-run', default=None,
                        help='regenerate RESULTS.json/REPORT.md from existing raw output')
    parser.add_argument('--out-root', default=str(DEFAULT_OUT_ROOT))
    parser.add_argument('--timeout-seconds', type=float, default=1800)
    parser.add_argument('--books', default=str(DEFAULT_BOOKS),
                        help='source touch tape; depth tape provenance uses this path')
    parser.add_argument('--depth-books', default=None,
                        help='derived full-depth tape; defaults to '
                             'data/tape/books_depth.jsonl only when present '
                             'and --books is the default source tape')
    parser.add_argument('--gt', default=str(DEFAULT_GT))
    parser.add_argument('--trades', default=str(DEFAULT_TRADES))
    parser.add_argument('--universe', default=str(DEFAULT_UNIVERSE),
                        help='causal universe snapshot history (JSONL objects)')
    parser.add_argument('--current-universe', default=str(DEFAULT_CURRENT_UNIVERSE),
                        help='current universe JSON for asset lookup only')
    parser.add_argument('--universe-old', default=str(DEFAULT_UNIVERSE_OLD),
                        help='legacy universe JSON for asset lookup only')
    parser.add_argument('--family', default=DEFAULT_FAMILY,
                        choices=('highest', 'lowest', 'temperature', 'precip',
                                 'snow', 'weather', 'all'))
    parser.add_argument('--settled', default=str(DEFAULT_SETTLED))
    parser.add_argument(
        '--resolution-times',
        default=(str(DEFAULT_RESOLUTION_TIMES)
                 if DEFAULT_RESOLUTION_TIMES.exists() else None))
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.resummarize_run:
        report = resummarize_run(args.resummarize_run)
        print(json.dumps({
            'run_dir': args.resummarize_run,
            'status': report['status'],
            'completed': report['completed'],
            'failed': report['failed'],
            'best_by_net_pnl': report['best_by_net_pnl'],
        }, indent=2, sort_keys=True))
        return 0 if report['status'] == 'complete' else 2
    default_scenarios = load_scenarios(DEFAULT_SCENARIOS)
    all_scenarios = load_scenarios(
        DEFAULT_SCENARIOS + EXPLORATORY_SCENARIOS + DUAL_SCENARIOS)
    windows = load_windows(args.windows_file or DEFAULT_WINDOWS)
    if args.scenario:
        wanted = set(args.scenario)
        scenarios = [row for row in all_scenarios if row['name'] in wanted]
        missing = wanted - {row['name'] for row in scenarios}
        if missing:
            raise SystemExit(f'unknown scenarios: {sorted(missing)}')
    elif args.exploratory:
        scenarios = all_scenarios
    else:
        scenarios = default_scenarios
    if args.window:
        wanted = set(args.window)
        windows = [row for row in windows if row.name in wanted]
        missing = wanted - {row.name for row in windows}
        if missing:
            raise SystemExit(f'unknown windows: {sorted(missing)}')
    elif not args.all_windows:
        windows = [row for row in windows if row.name == 'latest']
    resolution = Path(args.resolution_times) if args.resolution_times else None
    if args.depth_books:
        depth_books = Path(args.depth_books)
    elif (Path(args.books) == DEFAULT_BOOKS and DEFAULT_DEPTH_BOOKS.exists()):
        depth_books = DEFAULT_DEPTH_BOOKS
    else:
        depth_books = None
    run_dir, report = run_matrix(
        scenarios=scenarios, windows=windows,
        out_root=Path(args.out_root), books=Path(args.books),
        gt=Path(args.gt), trades=Path(args.trades),
        universe=Path(args.universe),
        current_universe=Path(args.current_universe),
        universe_old=Path(args.universe_old),
        settled=Path(args.settled), family=args.family,
        resolution_times=resolution, depth_books=depth_books,
        dry_run=args.dry_run, timeout_seconds=args.timeout_seconds)
    if args.dry_run:
        return 0
    return 0 if report['status'] == 'complete' else 2


if __name__ == '__main__':
    raise SystemExit(main())
