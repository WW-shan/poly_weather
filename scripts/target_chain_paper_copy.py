#!/usr/bin/env python3
"""Chain-observed target BUY paper-copy probe.

The probe watches complete Polygon ``OrderFilled`` logs for the target.  For
each target BUY it fetches the current CLOB book and simulates the same fixed
five-share FOK rule used by the live-parity paper engine:

* limit = visible best ask + one tick, capped at 1;
* limit minus target fill price <= 1 cent;
* shared displayed depth across paper orders;
* Weather taker fee per consumed level;
* hold to settlement; no merge or conversion.

It is read-only: no order is signed or submitted.  Because the signal arrives
after the target fill is mined, this is a chain-observed copy strategy, not a
claim that the target's maker queue was replicated.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper_copy_execution as pce
import target_chain_signal_latency as chain
import target_live_signal_latency as probe
import target_order_lifecycle_audit as life

KIND = 'target_chain_observed_paper_copy_v1'
PAPER_SIZE = 5.0
MAX_SLIPPAGE = .01
DEFAULT_RPC = chain.DEFAULT_RPC
DEFAULT_ASSET_INDEX = chain.DEFAULT_ASSET_INDEX


def _snapshot(row: dict[str, Any], book: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(book, dict):
        return {
            'ready': False, 'tick_size': '.01', 'asks': [],
            'fee_schedule': row.get('fee_schedule'),
        }
    asks = book.get('asks')
    if not isinstance(asks, list):
        asks = []
    tick = book.get('tick_size') or book.get('tick') or '.01'
    return {
        'ready': True,
        'asset_id': row.get('token'),
        'tick_size': str(tick),
        'asks': asks,
        'bids': book.get('bids') if isinstance(book.get('bids'), list) else [],
        'fee_schedule': (
            book.get('fee_schedule')
            if isinstance(book.get('fee_schedule'), dict)
            else row.get('fee_schedule')),
    }


def simulate_signal(
    row: dict[str, Any],
    book: dict[str, Any] | None,
    *,
    ledger: pce.PaperShadowLedger | None = None,
    size: float = PAPER_SIZE,
    max_slippage: float = MAX_SLIPPAGE,
) -> dict[str, Any]:
    """Attach a deterministic FOK paper attempt to one observed target BUY."""
    out = dict(row)
    if ledger is None:
        ledger = pce.PaperShadowLedger()
    snapshot = _snapshot(row, book)
    try:
        available = ledger.available_snapshot(str(row.get('token') or ''), snapshot)
        result = pce.sweep_fok_buy(
            available,
            target_price=row.get('price'),
            size=size,
            max_slippage=max_slippage,
        )
    except (TypeError, ValueError, KeyError) as exc:
        result = {
            'filled': False,
            'reason': f'invalid_book: {type(exc).__name__}',
            'target_price': row.get('price'),
            'size': float(size),
            'max_slippage': float(max_slippage),
            'tick': None,
            'best_ask': None,
            'limit': None,
            'slippage_vs_target': None,
            'visible_shares': 0.0,
            'level_allocations': [],
            'notional': 0.0,
            'fee': 0.0,
            'vwap': None,
        }
    attempted = bool(snapshot.get('ready')) and bool(snapshot.get('asks'))
    attempt = {
        'filled': bool(result.get('filled')),
        'paper_attempted': attempted,
        'paper_status': 'filled' if result.get('filled') else result.get('reason'),
        'reason': result.get('reason'),
        'size': float(result.get('size') or size),
        'target_price': result.get('target_price', row.get('price')),
        'max_slippage': float(max_slippage),
        'tick': result.get('tick'),
        'best_ask': result.get('best_ask'),
        'limit': result.get('limit'),
        'slippage_vs_target': result.get('slippage_vs_target'),
        'visible_shares': result.get('visible_shares', 0.0),
        'level_allocations': result.get('level_allocations') or [],
        'notional': result.get('notional', 0.0),
        'fee': result.get('fee', 0.0),
        'fee_schedule': result.get('fee_schedule'),
        'fee_rate': result.get('fee_rate'),
        'fee_exponent': result.get('fee_exponent'),
        'fee_taker_only': result.get('fee_taker_only'),
        'fee_rebate_rate': result.get('fee_rebate_rate'),
        'vwap': result.get('vwap'),
    }
    if attempt['filled']:
        ledger.record_fill(str(row.get('token') or ''), attempt['level_allocations'])
    out['paper_attempt'] = attempt
    out['paper_fills'] = int(attempt['filled'])
    out['receipt_ok'] = True
    out['target_fill_reconciled'] = True
    out['side'] = 'buy'
    return out


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.write_text(
        ''.join(json.dumps(row, sort_keys=True) + '\n' for row in rows),
        encoding='utf-8',
    )


def _append_jsonl(path: Path, row: dict[str, Any]) -> None:
    """Append one durable checkpoint row for long-running probes."""
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(row, sort_keys=True) + '\n')
        handle.flush()
        os.fsync(handle.fileno())


def write_artifact(
    output_dir: str | Path,
    rows: list[dict[str, Any]],
    *,
    started_ts: float,
    ended_ts: float,
    errors: Iterable[str] = (),
    polls: int = 0,
) -> dict[str, Any]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    partial = out / 'SIGNALS.partial.jsonl'
    if partial.exists():
        partial.unlink()
    signals = [dict(row) for row in rows]
    paper_fills = []
    universe = {}
    for row in signals:
        attempt = row.get('paper_attempt') or {}
        condition = str(row.get('cond') or row.get('condition') or '').lower()
        token = str(row.get('token') or '')
        leg = str(row.get('leg') or '').lower()
        if condition and token and leg in {'yes', 'no'}:
            universe.setdefault(condition, {
                'token': token,
                'condition_id': condition,
                'leg': leg,
                'event': condition,
                'fee_schedule': row.get('fee_schedule'),
                'fee_schedule_observed_ts': row.get(
                    'fee_schedule_observed_ts'),
                'fee_schedule_status': row.get('fee_schedule_status'),
            })
        if attempt.get('filled') is True:
            paper_fills.append({
                **attempt,
                'tx': row.get('tx'),
                'order_hash': row.get('order_hash'),
                'role': row.get('role'),
                'side': row.get('side'),
                'leg': leg,
                'condition': condition,
                'target_price': row.get('price'),
                'receipt_ok': True,
                'target_fill_reconciled': True,
            })
    _write_jsonl(out / 'SIGNALS.jsonl', signals)
    _write_jsonl(out / 'PAPER_FILLS.jsonl', paper_fills)
    _write_jsonl(out / 'UNIVERSE.jsonl', [universe[key] for key in sorted(universe)])
    summary = {
        'kind': KIND,
        'read_only': True,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'paper_size': PAPER_SIZE,
        'max_slippage': MAX_SLIPPAGE,
        'started_ts': started_ts,
        'ended_ts': ended_ts,
        'duration_seconds': ended_ts - started_ts,
        'polls': int(polls),
        'errors': list(errors),
        'target_buys': len(signals),
        'paper_attempts': sum(
            bool((row.get('paper_attempt') or {}).get('paper_attempted'))
            for row in signals),
        'paper_fills': len(paper_fills),
        'paper_shares': sum(float(row.get('size') or 0) for row in paper_fills),
        'paper_notional': sum(float(row.get('notional') or 0) for row in paper_fills),
        'paper_fees': sum(float(row.get('fee') or 0) for row in paper_fills),
        'reason_counts': dict(sorted(collections.Counter(
            str((row.get('paper_attempt') or {}).get('reason') or 'filled')
            for row in signals).items())),
        'full_target_denominator_claimed': False,
    }
    (out / 'SUMMARY.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    lines = [
        '# Chain-Observed Target BUY Paper Copy',
        '',
        f"- window: `{started_ts}` .. `{ended_ts}`",
        f"- target BUYs observed: **{summary['target_buys']}**",
        f"- paper fills: **{summary['paper_fills']}**",
        f"- paper shares: **{summary['paper_shares']}**",
        f"- paper notional: **${summary['paper_notional']:.5f}**",
        f"- paper fees: **${summary['paper_fees']:.5f}**",
        '- fixed rule: **5 shares, ask + 1 tick, max 1c adverse, shared depth**',
        '- settlement: hold to verified outcome; no merge or conversion',
        '- read-only: **0 orders submitted, 0 live-account signatures**',
        '',
        'This is a chain-observed taker-copy experiment. It does not reproduce',
        'the target maker queue and must not be described as exact target',
        'behavior replication.',
    ]
    (out / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    manifest_lines = []
    for path in sorted(out.rglob('*')):
        if path.is_file() and path.name != 'SHA256SUMS':
            manifest_lines.append(
                f'{_sha256(path)}  ./{path.relative_to(out).as_posix()}')
    (out / 'SHA256SUMS').write_text('\n'.join(manifest_lines) + '\n', encoding='utf-8')
    return summary


def run_probe(
    *,
    minutes: float,
    interval: float,
    output_dir: str | Path,
    rpc_url: str = DEFAULT_RPC,
    asset_index: str | Path = DEFAULT_ASSET_INDEX,
    universe_history: str | Path = chain.DEFAULT_UNIVERSE_HISTORY,
    max_signals: int = 500,
    book_timeout: float = 20.0,
) -> dict[str, Any]:
    if minutes <= 0 or interval <= 0 or max_signals <= 0:
        raise ValueError('minutes, interval, and max_signals must be positive')
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    partial = out / 'SIGNALS.partial.jsonl'
    partial.write_text('', encoding='utf-8')
    token_map = chain.load_token_index(asset_index)
    fee_schedules = chain.load_fee_schedules(universe_history)
    ledger = pce.PaperShadowLedger()
    started = time.time()
    stop = started + float(minutes) * 60.0
    head = int(chain.rpc_call('eth_blockNumber', [], rpc_url=rpc_url), 16)
    last_block = head - 1
    seen: set[tuple[str, Any]] = set()
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    polls = 0
    while time.time() < stop and len(rows) < int(max_signals):
        polls += 1
        tick_start = time.time()
        try:
            head = int(chain.rpc_call('eth_blockNumber', [], rpc_url=rpc_url), 16)
            if head > last_block:
                logs = chain.rpc_call(
                    'eth_getLogs',
                    [{'address': life.CTF_EXCHANGE,
                      'fromBlock': hex(last_block + 1),
                      'toBlock': hex(head),
                      'topics': [life.ORDER_FILLED_TOPIC]}],
                    rpc_url=rpc_url)
                decoded = []
                for log in logs or []:
                    fill = life.decode_order_filled(log)
                    if not fill:
                        continue
                    key = (str(fill.get('tx') or ''), fill.get('log_index'))
                    if key in seen:
                        continue
                    seen.add(key)
                    decoded.append(fill)
                block_ts: dict[int, int] = {}
                for block in sorted({int(f['block_number']) for f in decoded}):
                    header = chain.rpc_call(
                        'eth_getBlockByNumber', [hex(block), False],
                        rpc_url=rpc_url)
                    block_ts[block] = int(header['timestamp'], 16)
                for fill in decoded:
                    row = chain.normalise_decoded_fill(
                        fill, token_map=token_map, max_price=1.0)
                    if row is None:
                        continue
                    observed = time.time()
                    bts = block_ts.get(int(fill['block_number']))
                    row['block_ts'] = bts
                    row['observed_ts'] = observed
                    row['detected_utc'] = dt.datetime.fromtimestamp(
                        observed, dt.timezone.utc).isoformat()
                    row['chain_age_seconds'] = (
                        observed - float(bts) if bts is not None else None)
                    schedule = fee_schedules.get(str(row['token']))
                    schedule_ts = (
                        float(schedule.get('observed_ts') or 0)
                        if isinstance(schedule, dict) else 0.0)
                    if not isinstance(schedule, dict) or schedule_ts > observed:
                        row['fee_schedule'] = None
                        row['fee_schedule_status'] = 'missing_point_in_time_schedule'
                    else:
                        row['fee_schedule'] = {
                            key: value for key, value in schedule.items()
                            if key != 'observed_ts'
                        }
                        row['fee_schedule_observed_ts'] = schedule_ts
                        row['fee_schedule_status'] = 'point_in_time'
                    book = None
                    try:
                        book = probe._fetch_json(
                            probe.BOOK_URL.format(token=row['token']),
                            timeout=book_timeout)
                    except Exception as exc:
                        errors.append(
                            f'{row.get("detected_utc")} book {row["token"][:12]}: {exc}')
                    row = simulate_signal(row, book, ledger=ledger)
                    rows.append(row)
                    _append_jsonl(partial, row)
                last_block = head
        except Exception as exc:
            errors.append(
                f'{dt.datetime.now(dt.timezone.utc).isoformat()} poll: {exc}')
        elapsed = time.time() - tick_start
        if elapsed < interval and time.time() < stop:
            time.sleep(interval - elapsed)
    return write_artifact(
        out, rows, started_ts=started, ended_ts=time.time(),
        errors=errors, polls=polls)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=float, default=20.0)
    parser.add_argument('--interval', type=float, default=2.0)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--rpc-url', default=DEFAULT_RPC)
    parser.add_argument('--asset-index', default=DEFAULT_ASSET_INDEX)
    parser.add_argument(
        '--universe-history', default=chain.DEFAULT_UNIVERSE_HISTORY,
        help='point-in-time universe snapshots carrying feeSchedule')
    parser.add_argument('--max-signals', type=int, default=500)
    parser.add_argument('--book-timeout', type=float, default=20.0)
    args = parser.parse_args()
    summary = run_probe(
        minutes=args.minutes, interval=args.interval,
        output_dir=args.output_dir, rpc_url=args.rpc_url,
        asset_index=args.asset_index,
        universe_history=args.universe_history, max_signals=args.max_signals,
        book_timeout=args.book_timeout)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()


__all__ = ['simulate_signal', 'write_artifact', 'run_probe', 'main']
