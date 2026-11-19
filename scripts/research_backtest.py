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
import os
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_ROOT = ROOT / 'data' / 'research' / 'strategy_lab' / 'runs'
DEFAULT_BOOKS = ROOT / 'data' / 'tape' / 'books.jsonl'
DEFAULT_GT = ROOT / 'data' / 'tape' / 'gt.jsonl'
DEFAULT_TRADES = ROOT / 'data' / 'tape' / 'trades.jsonl'
DEFAULT_UNIVERSE = ROOT / 'data' / 'tape' / 'universe_hist.jsonl'
DEFAULT_SETTLED = ROOT / 'data' / 'settled_cache.json'
DEFAULT_REPLAY = ROOT / 'scripts' / 'combined_historical_replay.py'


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
                         universe: Path, settled: Path,
                         replay: Path | None = None,
                         resolution_times: Path | None = None,
                         exposure: float = 7500.0,
                         max_event: float = 500.0,
                         max_quotes: int = 300) -> list[str]:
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
        '--books-file', str(books),
        '--gt-file', str(gt),
        '--trades-file', str(trades),
        '--universe-hist-file', str(universe),
        '--universe-file', str(root / 'data' / 'tape' / 'universe.json'),
        '--universe-old-file', str(root / 'data' / 'tape' / 'universe_old.json'),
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


def protocol_violation(scenario: dict[str, Any],
                       metrics: dict[str, Any]) -> str | None:
    """Return the frozen protocol failure for a pure-NO scenario, if any."""
    if not scenario.get('no_yes_init'):
        return None
    if int(metrics.get('fresh_yes_without_prior_no') or 0) > 0:
        return NO_ONLY_VIOLATION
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
        'stale_book_cost_max': float(summary.get('stale_book_cost_max') or 0.0),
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
    completed = [row for row in results if row.get('status') == 'complete']
    failed = [row for row in results if row.get('status') != 'complete']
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


def input_manifest(*, books: Path, gt: Path, trades: Path,
                   universe: Path, settled: Path) -> dict[str, Any]:
    return {
        'books': _file_manifest(books),
        'print_history': _file_manifest(gt),
        'realtime_trades': _file_manifest(trades),
        'universe_history': _file_manifest(universe),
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
        'settlement_mode': (
            'coarse causal fallback: settled only when endDate + grace <= '
            'settle cutoff; exact resolution timestamps absent'),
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
            f"{m.get('stale_book_cost_max', 0):.4f} |"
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
        '- Reject a scenario if net PnL is negative or settlement coverage is incomplete.',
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
        violation = protocol_violation(
            updated.get('scenario') or {}, parsed['metrics'])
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
               universe: Path, settled: Path,
               resolution_times: Path | None = None,
               dry_run: bool = False, timeout_seconds: float = 1800,
               allow_failed: bool = True) -> tuple[Path, dict[str, Any]]:
    tape_start, tape_end = read_jsonl_bounds(books)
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
        books=books, gt=gt, trades=trades, universe=universe, settled=settled)
    manifest.update({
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
                window=window, out=out, books=books, gt=gt, trades=trades,
                universe=universe, settled=settled, replay=DEFAULT_REPLAY,
                resolution_times=resolution_times)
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
            violation = protocol_violation(scenario, parsed['metrics'])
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
    parser.add_argument('--exploratory', action='store_true',
                        help='include the two explicitly preregistered exploratory scenarios')
    parser.add_argument('--all-windows', action='store_true',
                        help='run development, validation and latest')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--resummarize-run', default=None,
                        help='regenerate RESULTS.json/REPORT.md from existing raw output')
    parser.add_argument('--out-root', default=str(DEFAULT_OUT_ROOT))
    parser.add_argument('--timeout-seconds', type=float, default=1800)
    parser.add_argument('--books', default=str(DEFAULT_BOOKS))
    parser.add_argument('--gt', default=str(DEFAULT_GT))
    parser.add_argument('--trades', default=str(DEFAULT_TRADES))
    parser.add_argument('--universe', default=str(DEFAULT_UNIVERSE))
    parser.add_argument('--settled', default=str(DEFAULT_SETTLED))
    parser.add_argument('--resolution-times', default=None)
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
    windows = load_windows(DEFAULT_WINDOWS)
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
    run_dir, report = run_matrix(
        scenarios=scenarios, windows=windows,
        out_root=Path(args.out_root), books=Path(args.books),
        gt=Path(args.gt), trades=Path(args.trades),
        universe=Path(args.universe), settled=Path(args.settled),
        resolution_times=resolution, dry_run=args.dry_run,
        timeout_seconds=args.timeout_seconds)
    if args.dry_run:
        return 0
    return 0 if report['status'] == 'complete' else 2


if __name__ == '__main__':
    raise SystemExit(main())
