#!/usr/bin/env python3
"""Rebuild execution books for a frozen target-forward signal set at several delays.

The signal set is immutable: this tool never re-runs signal selection, filters
by outcome, or changes the price/slippage/depth/inventory rules.  For each
delay it only rebases ``exec_ts = signal_ts + delay`` and asks the existing
causal book loader for the first book at or after that execution time.

This is execution-sensitivity research, not a promotion gate and not a
production strategy.  Production remains NO-GO.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_fill_copy_backtest as tfc
import target_taker_order_copy_oos as audit
import target_taker_settlement_refresh as refresh

EPS = 1e-9
DEFAULT_DELAYS = (5.0, 15.0, 30.0, 60.0)
DEFAULT_FEES = (0.0, 0.005, 0.01)
DEFAULT_MAX_BOOK_WAIT = 300.0
DEFAULT_MAX_BOOK_AGE = 300.0
DEFAULT_EXTRA_TICKS = 1.0
DEFAULT_MAX_SLIPPAGE = 0.01
BOOK_FIELDS = ('book', 'book_ts', 'book_wait', 'book_age', 'book_selection')
FILL_FIELDS = ('fill_ts', 'fill_price', 'fill_size', 'fill_events',
               'fill_channel')


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f'non-object row in {path}')
            rows.append(row)
    return rows


def _expected_count(source_result: dict[str, Any]) -> int | None:
    primary = source_result.get('primary') or {}
    summaries = primary.get('summary_by_fee') or {}
    for key in ('0.0000', '0', '0.0'):
        row = summaries.get(key)
        if isinstance(row, dict) and row.get('requests') is not None:
            return int(row['requests'])
    summary = primary.get('summary') or {}
    if summary.get('requests') is not None:
        return int(summary['requests'])
    sample = source_result.get('sample') or {}
    if sample.get('requests_after_tx_dedupe') is not None:
        return int(sample['requests_after_tx_dedupe'])
    return None


def load_frozen_signals(source_dir: str | Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load and integrity-check the frozen selected signals.

    The count and hash are taken from the source result when available.  A
    mismatch is a hard data-integrity failure, not a strategy filter.
    """
    source_dir = Path(source_dir)
    result_path = source_dir / 'result.json'
    signals_path = source_dir / 'selected_signals.jsonl'
    if not result_path.is_file() or not signals_path.is_file():
        raise FileNotFoundError(
            f'source dir must contain result.json and selected_signals.jsonl: {source_dir}')
    source_result = json.loads(result_path.read_text(encoding='utf-8'))
    signals = _load_jsonl(signals_path)
    actual_hash = _sha256(signals_path)
    expected_hash = (
        (source_result.get('settlement_refresh') or {}).get('source_signals_sha256')
        or (source_result.get('sample') or {}).get('selected_signals_sha256')
        or (source_result.get('sample') or {}).get('signals_sha256')
    )
    if expected_hash and actual_hash != str(expected_hash):
        raise ValueError(
            f'frozen signal hash mismatch: expected {expected_hash}, got {actual_hash}')
    expected_count = _expected_count(source_result)
    if expected_count is not None and expected_count != len(signals):
        raise ValueError(
            f'frozen signal count mismatch: expected {expected_count}, got {len(signals)}')

    for index, row in enumerate(signals):
        cond = str(row.get('cond') or '').lower()
        side = str(row.get('side') or '').lower()
        event = str(row.get('event') or '')
        signal_ts = _finite(row.get('signal_ts'))
        signal_price = _finite(row.get('signal_price'))
        target_size = _finite(row.get('target_size'))
        markets = row.get('markets')
        if (not cond or not event or side not in {'yes', 'no'}
                or signal_ts is None or signal_price is None
                or not (0.0 < signal_price < 1.0)
                or target_size is None or target_size <= 0.0
                or not isinstance(markets, list) or not markets):
            raise ValueError(f'invalid frozen signal at row {index}: {row!r}')
    primary_summary = (source_result.get('primary') or {}).get('summary') or {}
    if not primary_summary:
        primary_summary = (
            (source_result.get('primary') or {}).get('summary_by_fee') or {}
        ).get('0.0000') or {}
    selected_conditions = sorted({str(row['cond']).lower() for row in signals})
    meta = {
        'source_dir': str(source_dir),
        'result_path': str(result_path),
        'signals_path': str(signals_path),
        'result_sha256': _sha256(result_path),
        'signals_sha256': actual_hash,
        'expected_signals_sha256': expected_hash,
        'signals_count': len(signals),
        'expected_signals_count': expected_count,
        'selected_conditions': len(selected_conditions),
        'source_result_primary_summary': primary_summary,
        'source_effective_outcomes_sha256': (
            (source_result.get('settlement_refresh') or {}).get(
                'effective_outcomes_sha256')),
        'all_fresh_any': all(bool(row.get('_fresh_any')) for row in signals),
        'all_yes': all(str(row.get('side') or '').lower() == 'yes' for row in signals),
        'max_signal_price': max(float(row['signal_price']) for row in signals),
        'signal_identity_sha256': _signal_identity_sha256(signals),
    }
    return signals, meta


def _signal_identity_sha256(signals: Iterable[dict[str, Any]]) -> str:
    identity = []
    for row in signals:
        identity.append({
            'source_order_hash': str(row.get('source_order_hash') or ''),
            'tx': str(row.get('tx') or ''),
            'event': str(row.get('event') or ''),
            'cond': str(row.get('cond') or '').lower(),
            'side': str(row.get('side') or '').lower(),
            'signal_ts': float(row['signal_ts']),
            'signal_price': float(row['signal_price']),
            'target_size': float(row['target_size']),
        })
    identity.sort(key=lambda item: (
        item['signal_ts'], item['event'], item['cond'],
        item['source_order_hash'], item['tx']))
    return _canonical_sha256(identity)


def _filled_conditions(events: Iterable[dict[str, Any]]) -> set[str]:
    out: set[str] = set()
    for event in events:
        for fill in event.get('fills_detail') or []:
            cond = str(fill.get('cond') or '').lower()
            size = _finite(fill.get('size'))
            if cond and size is not None and size > EPS:
                out.add(cond)
    return out


def rebase_signal_delay(signals: Iterable[dict[str, Any]],
                        delay_seconds: float) -> list[dict[str, Any]]:
    """Copy signals with a new execution time and no inherited book/fill state."""
    delay = _finite(delay_seconds)
    if delay is None or delay < 0.0:
        raise ValueError(f'invalid delay_seconds: {delay_seconds!r}')
    out = []
    for raw in signals:
        signal_ts = _finite(raw.get('signal_ts'))
        if signal_ts is None:
            raise ValueError('signal_ts is required for every frozen signal')
        row = dict(raw)
        row['exec_ts'] = signal_ts + delay
        for key in BOOK_FIELDS + FILL_FIELDS:
            row[key] = None
        out.append(row)
    return out


def _markets_by_event(signals: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in signals:
        event = str(row.get('event') or '')
        markets = row.get('markets')
        if event and isinstance(markets, list) and markets:
            out.setdefault(event, markets)
    return out


def _quantile(values: Iterable[float], fraction: float) -> float | None:
    items = sorted(float(value) for value in values)
    if not items:
        return None
    if len(items) == 1:
        return items[0]
    position = (len(items) - 1) * float(fraction)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return items[lower]
    weight = position - lower
    return items[lower] * (1.0 - weight) + items[upper] * weight


def _execution_diagnostics(loaded: Iterable[dict[str, Any]],
                           summary: dict[str, Any],
                           events: Iterable[dict[str, Any]], *,
                           extra_ticks: float,
                           max_slippage: float | None) -> dict[str, Any]:
    rows = list(loaded)
    missing_book = 0
    no_quote = 0
    slippage_blocked = 0
    candidate = 0
    book_waits = []
    for row in rows:
        if row.get('book') is None:
            missing_book += 1
            continue
        book = row.get('book')
        if not isinstance(book, dict):
            missing_book += 1
            continue
        wait = _finite(row.get('book_wait'))
        if wait is not None:
            book_waits.append(wait)
        quote = tfc._book_quote(book, str(row.get('side') or '').lower(),
                                extra_ticks=float(extra_ticks))
        if quote is None:
            no_quote += 1
            continue
        price, _depth = quote
        signal_price = _finite(row.get('signal_price'))
        if (max_slippage is not None and signal_price is not None
                and price - signal_price > float(max_slippage) + EPS):
            slippage_blocked += 1
            continue
        candidate += 1
    fills = int(summary.get('fills') or 0)
    signal_to_fill = []
    fill_price_delta = []
    for event in events:
        for fill in event.get('fills_detail') or []:
            ts = _finite(fill.get('ts'))
            signal_ts = _finite(fill.get('signal_ts'))
            price = _finite(fill.get('price'))
            signal_price = _finite(fill.get('signal_price'))
            if ts is not None and signal_ts is not None:
                signal_to_fill.append(ts - signal_ts)
            if price is not None and signal_price is not None:
                fill_price_delta.append(price - signal_price)
    book_matched = len(rows) - missing_book
    return {
        'requests': len(rows),
        'book_matched': book_matched,
        'missing_book': missing_book,
        'book_coverage': book_matched / len(rows) if rows else None,
        'no_quote': no_quote,
        'slippage_blocked': slippage_blocked,
        'candidate_after_slippage': candidate,
        'fills': fills,
        'depth_or_other_no_fill': max(0, candidate - fills),
        'fill_request_coverage': fills / len(rows) if rows else None,
        'fill_rate_given_book': fills / book_matched if book_matched else None,
        'book_wait_p50_seconds': _quantile(book_waits, .50),
        'book_wait_p90_seconds': _quantile(book_waits, .90),
        'book_wait_max_seconds': max(book_waits) if book_waits else None,
        'signal_to_fill_p50_seconds': _quantile(signal_to_fill, .50),
        'signal_to_fill_p90_seconds': _quantile(signal_to_fill, .90),
        'signal_to_fill_max_seconds': max(signal_to_fill) if signal_to_fill else None,
        'fill_price_minus_signal_p50': _quantile(fill_price_delta, .50),
        'fill_price_minus_signal_p90': _quantile(fill_price_delta, .90),
        'fill_price_minus_signal_max': (
            max(fill_price_delta) if fill_price_delta else None),
    }


def evaluate_delay(signals: Iterable[dict[str, Any]],
                   outcomes: dict[str, bool],
                   books_path: str | Path,
                   empty_books_path: str | Path, *,
                   delay_seconds: float,
                   max_book_wait: float = DEFAULT_MAX_BOOK_WAIT,
                   max_book_age: float = DEFAULT_MAX_BOOK_AGE,
                   extra_ticks: float = DEFAULT_EXTRA_TICKS,
                   max_slippage: float | None = DEFAULT_MAX_SLIPPAGE,
                   fee_per_share: float = 0.0) -> dict[str, Any]:
    rebased = rebase_signal_delay(signals, delay_seconds)
    loaded = tfc.load_book_at_requests(
        rebased, books_path, empty_books_path, max_age=max_book_age,
        selection='first_after', max_wait=max_book_wait)
    loaded.sort(key=lambda row: (
        float(row.get('exec_ts') or 0.0), str(row.get('event') or ''),
        str(row.get('cond') or ''), str(row.get('source_order_hash') or '')))
    markets = _markets_by_event(rebased)
    summary, events = audit.evaluate_requests(
        loaded, markets_by_event=markets, outcomes=outcomes,
        select_only=True, fee_per_share=float(fee_per_share),
        extra_ticks=float(extra_ticks), max_slippage=max_slippage)
    execution = _execution_diagnostics(
        loaded, summary, events, extra_ticks=float(extra_ticks),
        max_slippage=max_slippage)
    return {
        'delay_seconds': float(delay_seconds),
        'summary': summary,
        'events': events,
        'requests': loaded,
        'execution': execution,
    }


def _compact_events(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = (
        'event', 'fills', 'fill_events', 'buy_cost', 'buy_shares',
        'merge_shares', 'merge_cash', 'conversion_count', 'conversion_cash',
        'net_worst', 'net_best', 'traded_conditions', 'settlement_conditions',
        'resolved_conditions', 'coverage', 'peak_capital',
    )
    return [{key: row.get(key) for key in keys} for row in rows]


def _delay_key(value: float) -> str:
    number = float(value)
    return str(int(number)) if number.is_integer() else str(number)


def _fee_key(value: float) -> str:
    return f'{float(value):.4f}'


def _render_markdown(result: dict[str, Any]) -> str:
    def pct(value: Any) -> str:
        return '—' if value is None else f'{100.0 * float(value):.1f}%'

    def money(value: Any) -> str:
        return '—' if value is None else f'{float(value):+.2f}'

    lines = [
        '# Target Forward Execution Delay Sensitivity',
        '',
        '> Research-only. The frozen signal set is held constant; only the',
        '> execution delay and the resulting causal book are changed.',
        '',
        f"- status: **{result['status']}**",
        f"- production: **{result['production']}**",
        f"- source signals: **{result['source']['signals_count']}**",
        f"- source SHA-256: `{result['source']['signals_sha256']}`",
        f"- selected signal conditions: **{result['source']['selected_conditions']}**",
        f"- filled at frozen 30s: **{result['source']['traded_conditions']}**",
        f"- settlement coverage (filled conditions): **{pct(result['source']['settlement_coverage'])}**",
        f"- verified traded conditions: **{result['source']['verified_traded_conditions']} / {result['source']['traded_conditions']}**",
        f"- audit: **{'PASS' if result['audit']['ok'] else 'FAIL'}**",
        '',
        '| delay | requests | books | fills | fill/book | net fee=0 | unit fee=0 | net fee=.005 | coverage | book wait p90 |',
        '|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for key, payload in result['delays'].items():
        summary = payload['summary_by_fee']['0.0000']
        stress = payload['summary_by_fee'].get('0.0050')
        execution = payload['execution']
        lines.append(
            f"| {key}s | {execution['requests']} | {execution['book_matched']} | "
            f"{execution['fills']} | {pct(execution['fill_rate_given_book'])} | "
            f"{money(summary.get('net_worst'))} | "
            f"{float(summary.get('unit_edge') or 0) * 100:+.2f}c | "
            f"{money(None if stress is None else stress.get('net_worst'))} | "
            f"{pct(summary.get('coverage'))} | "
            f"{execution['book_wait_p90_seconds'] if execution['book_wait_p90_seconds'] is not None else '—'}s |")
    lines += [
        '',
        '## Interpretation',
        '',
        'This table isolates execution timing. It does not re-select signals,',
        'filter by outcomes, add a price/concentration gate, or claim that the',
        'forward sample is resolved. The existing Stage-T data-quality rules',
        'remain unchanged, and production remains **NO-GO**.',
        '',
        '## Limitations',
        '',
    ]
    for limitation in result['limitations']:
        lines.append(f'- {limitation}')
    lines.append('')
    return '\n'.join(lines)


def run_sensitivity(
    *,
    source_dir: str | Path,
    outcomes: dict[str, bool] | None = None,
    books_path: str | Path,
    empty_books_path: str | Path,
    output_dir: str | Path,
    settled_path: str | Path | None = None,
    delays: Iterable[float] = DEFAULT_DELAYS,
    fees: Iterable[float] = DEFAULT_FEES,
    max_book_wait: float = DEFAULT_MAX_BOOK_WAIT,
    max_book_age: float = DEFAULT_MAX_BOOK_AGE,
    extra_ticks: float = DEFAULT_EXTRA_TICKS,
    max_slippage: float | None = DEFAULT_MAX_SLIPPAGE,
) -> dict[str, Any]:
    source_dir = Path(source_dir)
    output_dir = Path(output_dir)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f'output directory is not empty: {output_dir}')
    signals, source_meta = load_frozen_signals(source_dir)
    if outcomes is None:
        if settled_path is None:
            raise ValueError('settled_path or outcomes is required')
        outcomes = refresh.load_verified_outcomes(settled_path)
    outcomes = {str(key).lower(): bool(value) for key, value in outcomes.items()}
    delay_values = tuple(sorted({float(value) for value in delays}))
    fee_values = tuple(sorted({float(value) for value in fees}))
    if not delay_values or any(value < 0 for value in delay_values):
        raise ValueError('delays must be a non-empty set of non-negative seconds')
    if not fee_values or any(value < 0 for value in fee_values):
        raise ValueError('fees must be a non-empty set of non-negative values')
    if 0.0 not in fee_values:
        fee_values = (0.0, *fee_values)

    source_identity = source_meta['signal_identity_sha256']
    baseline_summary, baseline_events = audit.evaluate_requests(
        signals, markets_by_event=_markets_by_event(signals), outcomes=outcomes,
        select_only=True, fee_per_share=0.0,
        extra_ticks=float(extra_ticks), max_slippage=max_slippage)
    filled_conditions = _filled_conditions(baseline_events)
    traded_outcomes = {
        cond: bool(outcomes[cond]) for cond in sorted(filled_conditions)
        if cond in outcomes
    }
    source_meta.update({
        'settled_path': None if settled_path is None else str(settled_path),
        'settled_sha256': None if settled_path is None else _sha256(settled_path),
        'verified_outcomes_count': len(outcomes),
        'traded_conditions': len(filled_conditions),
        'verified_traded_conditions': len(traded_outcomes),
        'settlement_coverage': (
            len(traded_outcomes) / len(filled_conditions) if filled_conditions else None),
        'effective_outcomes_sha256': _canonical_sha256(traded_outcomes),
        'effective_outcomes_matches_source': (
            not source_meta.get('source_effective_outcomes_sha256')
            or _canonical_sha256(traded_outcomes)
            == source_meta.get('source_effective_outcomes_sha256')),
        'baseline_30s': {
            'requests': baseline_summary.get('requests'),
            'fills': baseline_summary.get('fills'),
            'buy_cost': baseline_summary.get('buy_cost'),
            'buy_shares': baseline_summary.get('buy_shares'),
            'net_worst': baseline_summary.get('net_worst'),
            'settlement_conditions': baseline_summary.get('settlement_conditions'),
            'coverage': baseline_summary.get('coverage'),
        },
    })

    delays_out: dict[str, Any] = {}
    all_loaded: dict[str, list[dict[str, Any]]] = {}
    for delay in delay_values:
        base = evaluate_delay(
            signals, outcomes, books_path, empty_books_path,
            delay_seconds=delay, max_book_wait=max_book_wait,
            max_book_age=max_book_age, extra_ticks=extra_ticks,
            max_slippage=max_slippage, fee_per_share=0.0)
        summaries = {'0.0000': base['summary']}
        events_by_fee = {'0.0000': base['events']}
        for fee in fee_values:
            key = _fee_key(fee)
            if key == '0.0000':
                continue
            summary, events = audit.evaluate_requests(
                base['requests'], markets_by_event=_markets_by_event(signals),
                outcomes=outcomes, select_only=True, fee_per_share=float(fee),
                extra_ticks=float(extra_ticks), max_slippage=max_slippage)
            summaries[key] = summary
            events_by_fee[key] = events
        key = _delay_key(delay)
        delays_out[key] = {
            'delay_seconds': float(delay),
            'summary_by_fee': summaries,
            'summary': summaries['0.0000'],
            'execution': base['execution'],
            'events': _compact_events(events_by_fee['0.0000']),
        }
        all_loaded[key] = base['requests']

    checks: dict[str, bool] = {
        'source_hash_present': bool(source_meta['expected_signals_sha256']),
        'source_hash_matches': (
            not source_meta['expected_signals_sha256']
            or source_meta['signals_sha256'] == source_meta['expected_signals_sha256']),
        'source_count_matches': (
            source_meta['expected_signals_count'] is None
            or source_meta['signals_count'] == source_meta['expected_signals_count']),
        'all_delays_present': set(delays_out) == {
            _delay_key(value) for value in delay_values},
        'fee_zero_present': '0.0000' in next(iter(delays_out.values()))['summary_by_fee']
        if delays_out else False,
    }
    source_summary = source_meta.get('source_result_primary_summary') or {}
    baseline = source_meta.get('baseline_30s') or {}
    if source_summary.get('requests') is not None:
        checks['source_baseline_requests_match'] = (
            int(baseline.get('requests') or 0) == int(source_summary['requests']))
    if source_summary.get('fills') is not None:
        checks['source_baseline_fills_match'] = (
            int(baseline.get('fills') or 0) == int(source_summary['fills']))
    if source_summary.get('traded_conditions') is not None:
        checks['source_baseline_conditions_match'] = (
            int(baseline.get('settlement_conditions') or 0)
            == int(source_summary['traded_conditions']))
    for key, payload in delays_out.items():
        loaded = all_loaded[key]
        delay = float(payload['delay_seconds'])
        summaries = payload['summary_by_fee']
        checks[f'{key}s_request_count_preserved'] = len(loaded) == len(signals)
        checks[f'{key}s_signal_identity_preserved'] = (
            _signal_identity_sha256(loaded) == source_identity)
        checks[f'{key}s_exec_ts_rebased'] = all(
            abs(float(row['exec_ts']) - (float(row['signal_ts']) + delay)) <= EPS
            for row in loaded)
        checks[f'{key}s_book_ts_causal'] = all(
            row.get('book_ts') is None
            or float(row['book_ts']) >= float(row['exec_ts']) - EPS
            for row in loaded)
        checks[f'{key}s_book_wait_bounded'] = all(
            row.get('book_wait') is None
            or float(row['book_wait']) <= float(max_book_wait) + EPS
            for row in loaded)
        checks[f'{key}s_select_only'] = all(
            bool(summary.get('select_only')) for summary in summaries.values())
        checks[f'{key}s_no_merge_or_conversion'] = all(
            abs(float(summary.get('merge_shares') or 0.0)) <= EPS
            and int(summary.get('conversion_count') or 0) == 0
            for summary in summaries.values())
        checks[f'{key}s_fee_fills_reconcile'] = all(
            int(summary.get('fills') or 0) == int(payload['summary'].get('fills') or 0)
            for summary in summaries.values())
        checks[f'{key}s_book_coverage_reconcile'] = (
            payload['execution']['book_matched']
            + payload['execution']['missing_book'] == len(loaded))
    audit_doc = {
        'kind': 'target_forward_delay_sensitivity_audit_v1',
        'ok': all(checks.values()),
        'checks': checks,
        'source_signal_identity_sha256': source_identity,
        'source_signals_count': len(signals),
        'delays': [_delay_key(value) for value in delay_values],
        'fees': [_fee_key(value) for value in fee_values],
    }
    result = {
        'kind': 'target_forward_delay_sensitivity_v1',
        'status': 'EXPLORATORY_EXECUTION_SENSITIVITY',
        'production': 'NO-GO',
        'source': source_meta,
        'protocol': {
            'book_selection': 'first_after',
            'max_book_wait_seconds': float(max_book_wait),
            'max_book_age_seconds': float(max_book_age),
            'extra_ticks': float(extra_ticks),
            'max_slippage': None if max_slippage is None else float(max_slippage),
            'copy_fraction': 1.0,
            'inventory': 'select-only; MERGE/CONVERSION disabled',
            'depth_policy': 'displayed ask depth shared per causal book snapshot',
            'delays_seconds': [float(value) for value in delay_values],
            'fees_per_share': [float(value) for value in fee_values],
        },
        'delays': delays_out,
        'audit': audit_doc,
        'limitations': [
            'The signal set is frozen; only execution delay and the resulting causal book change.',
            'This is not a new signal, filter, gate, or promotion claim.',
            'The forward sample remains DATA_BLOCKED while the existing Stage-T settlement/fill gates are unmet.',
            'Public books do not reveal queue position, hidden liquidity, or cancellations.',
            'Unresolved positions are marked at zero in net_worst and at maximum residual payout in net_best.',
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / 'RESULT.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    (output_dir / 'EXECUTION_AUDIT.json').write_text(
        json.dumps(audit_doc, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    (output_dir / 'EFFECTIVE_OUTCOMES.json').write_text(
        json.dumps(traded_outcomes, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    for key, loaded in all_loaded.items():
        with (output_dir / f'requests_delay_{key}s.jsonl').open('w', encoding='utf-8') as handle:
            for row in loaded:
                handle.write(json.dumps(row, sort_keys=True) + '\n')
    for key, payload in delays_out.items():
        (output_dir / f'events_delay_{key}s.json').write_text(
            json.dumps(payload['events'], indent=2, sort_keys=True) + '\n',
            encoding='utf-8')
    (output_dir / 'README.md').write_text(_render_markdown(result), encoding='utf-8')
    if not audit_doc['ok']:
        raise RuntimeError(f'execution delay audit failed: {audit_doc["checks"]}')
    return result


def _parse_float_list(text: str) -> tuple[float, ...]:
    values = []
    for part in str(text).split(','):
        if not part.strip():
            continue
        values.append(float(part))
    return tuple(values)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', required=True)
    parser.add_argument('--settled', default='data/settled_cache.json')
    parser.add_argument('--books', default='data/tape/books.jsonl')
    parser.add_argument('--empty-books', default='data/tape/books_empty.jsonl')
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--delays', default='5,15,30,60')
    parser.add_argument('--fees', default='0,0.005,0.01')
    parser.add_argument('--max-book-wait', type=float, default=DEFAULT_MAX_BOOK_WAIT)
    parser.add_argument('--max-book-age', type=float, default=DEFAULT_MAX_BOOK_AGE)
    parser.add_argument('--extra-ticks', type=float, default=DEFAULT_EXTRA_TICKS)
    parser.add_argument('--max-slippage', type=float, default=DEFAULT_MAX_SLIPPAGE)
    args = parser.parse_args()
    result = run_sensitivity(
        source_dir=args.source_dir,
        settled_path=args.settled,
        books_path=args.books,
        empty_books_path=args.empty_books,
        output_dir=args.output_dir,
        delays=_parse_float_list(args.delays),
        fees=_parse_float_list(args.fees),
        max_book_wait=args.max_book_wait,
        max_book_age=args.max_book_age,
        extra_ticks=args.extra_ticks,
        max_slippage=args.max_slippage,
    )
    print(json.dumps({
        'output_dir': args.output_dir,
        'audit_ok': result['audit']['ok'],
        'source_signals': result['source']['signals_count'],
        'delays': {
            key: {
                'requests': payload['execution']['requests'],
                'books': payload['execution']['book_matched'],
                'fills': payload['execution']['fills'],
                'net_fee_0': payload['summary_by_fee']['0.0000']['net_worst'],
                'net_fee_0005': (
                    None if payload['summary_by_fee'].get('0.0050') is None
                    else payload['summary_by_fee']['0.0050'].get('net_worst')),
                'coverage': payload['summary_by_fee']['0.0000']['coverage'],
            }
            for key, payload in result['delays'].items()
        },
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
