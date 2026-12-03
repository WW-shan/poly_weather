#!/usr/bin/env python3
"""Refresh a frozen Stage AI visible-signal paper artifact with settlements.

Only this executable subset is evaluated: every target BUY order that the live
pending observer actually saw, reconciled, and paper-filled.  The tool does not
claim coverage of target fills missed by the pending feed, and it does not
change the frozen signal, size, price, delay, or inventory rules.

Only closed CLOB markets with a definite YES/NO winner are admitted to the
provenance-verified settlement cache.  Open, indeterminate, malformed, or
unavailable markets remain unresolved and are retained in the PnL worst/best
bounds by the Stage AI settlement engine.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Callable, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pmlib
import target_paper_copy_settlement as settlement

KIND = 'stage_ai_visible_signal_settlement_refresh_v1'
ROOT = Path(__file__).resolve().parent.parent
FetchMarket = Callable[[str], dict[str, Any] | None]


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding='utf-8') as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f'{path}:{lineno}: invalid JSON') from exc
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: row is not an object')
            rows.append(row)
    return rows


def _condition(row: dict[str, Any]) -> str:
    return str(row.get('condition') or row.get('cond') or '').lower()


def _write_json(path: str | Path, value: Any) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n',
        encoding='utf-8')


def default_fetch_market(cond: str) -> dict[str, Any] | None:
    """Fetch one market directly from the official CLOB."""
    return pmlib.fetch(
        f'https://clob.polymarket.com/markets/{cond}',
        force=True,
        timeout=20,
        tries=2,
        breaker=False,
    )


def _market_winners(market: dict[str, Any]) -> dict[str, bool] | None:
    winners: dict[str, bool] = {}
    tokens = market.get('tokens')
    if not isinstance(tokens, list):
        return None
    for token in tokens:
        if not isinstance(token, dict) or 'winner' not in token:
            continue
        outcome = str(token.get('outcome') or '').strip().lower()
        if outcome in {'yes', 'no'}:
            winners[outcome] = bool(token['winner'])
    if set(winners) != {'yes', 'no'} or winners['yes'] == winners['no']:
        return None
    return winners


def _status_row(market: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(market, dict):
        return {'status': 'error', 'reason': 'market fetch returned no object'}
    closed = market.get('closed')
    winners = _market_winners(market)
    if closed is not True:
        return {
            'status': 'unresolved',
            'reason': 'market is not closed',
            'closed': False,
            'end_date_iso': market.get('end_date_iso') or market.get('endDate'),
        }
    if winners is None:
        return {
            'status': 'unresolved',
            'reason': 'closed market has no definite winner',
            'closed': True,
            'end_date_iso': market.get('end_date_iso') or market.get('endDate'),
        }
    return {
        'status': 'verified',
        'reason': None,
        'closed': True,
        'yes': winners['yes'],
        'no': winners['no'],
        'end_date_iso': market.get('end_date_iso') or market.get('endDate'),
    }


def _verified_cache_row(market: dict[str, Any], winners: dict[str, bool]) -> dict[str, Any]:
    return {
        'yes': winners['yes'],
        'no': winners['no'],
        'raw_market': market,
        'raw_market_sha256': pmlib.canonical_json_sha256(market),
        'provenance': 'clob_market_response',
    }


def _write_manifest(directory: Path) -> None:
    lines = []
    for path in sorted(directory.rglob('*')):
        if path.is_file() and path.name != 'SHA256SUMS':
            lines.append(
                f'{_sha256(path)}  ./{path.relative_to(directory).as_posix()}')
    (directory / 'SHA256SUMS').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _write_readme(path: Path, result: dict[str, Any]) -> None:
    audit = result['fetch_audit']
    pnl = result['pnl']
    lines = [
        '# Stage AI Visible-Signal Paper Settlement Refresh',
        '',
        f"- generated: `{result['generated_utc']}`",
        f"- source artifact: `{result['source_artifact']}`",
        f"- requested / verified / unresolved / error conditions: "
        f"**{audit['requested_conditions']} / {audit['verified_conditions']} / "
        f"{audit['unresolved_conditions']} / {audit['error_conditions']}**",
        f"- paper fills / resolved / unresolved: "
        f"**{pnl['paper_fills']} / {pnl['resolved_fills']} / "
        f"{pnl['unresolved_fills']}**",
        f"- all-in cost: **${pnl['paper_all_in_cost']:.5f}**",
        f"- net resolved: **{pnl['net_resolved']:+.5f}**",
        f"- net worst / best: **{pnl['net_worst']:+.5f} / "
        f"{pnl['net_best']:+.5f}**",
        f"- PnL label: **{pnl['pnl_label']}**",
        '',
        'This artifact evaluates only the target orders visible to the frozen',
        'live pending observer. It does not repair missed target order coverage',
        'and must not be used to estimate full target behavioral economics.',
        '',
        'Only official closed CLOB markets with a definite winner enter the',
        'provenance-verified settlement cache. Unresolved markets are retained',
        'at zero payout in net worst and full payout in net best.',
        '',
        'Production remains NO-GO. No order was submitted or signed.',
    ]
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def run_refresh(
    artifact_dir: str | Path,
    output_dir: str | Path,
    *,
    fetch_market: FetchMarket | None = None,
    generated_utc: str | None = None,
) -> dict[str, Any]:
    artifact = Path(artifact_dir)
    output = Path(output_dir)
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f'output directory is not empty: {output}')
    output.mkdir(parents=True, exist_ok=True)

    fills = _load_jsonl(artifact / 'PAPER_FILLS.jsonl')
    legacy_fee_fills = 0
    for row in fills:
        attempt = row.get('paper_attempt')
        if not isinstance(attempt, dict):
            continue
        if (attempt.get('filled') is True
                and not isinstance(attempt.get('fee_schedule'), dict)):
            # This frozen artifact predates feeSchedule capture.  Its stored
            # fee was produced by the documented weather 5%/exp-1 formula.
            attempt['fee_schedule'] = {
                'rate': 0.05,
                'exponent': 1,
                'takerOnly': True,
                'rebateRate': 0.25,
            }
            row['legacy_fee_schedule_provenance'] = 'weather_5pct_v1'
            legacy_fee_fills += 1
    conditions = sorted({cond for row in fills if (cond := _condition(row))})
    if not conditions:
        raise ValueError('PAPER_FILLS has no conditions')

    fetcher = fetch_market or default_fetch_market
    cache: dict[str, dict[str, Any]] = {}
    statuses: dict[str, dict[str, Any]] = {}
    for cond in conditions:
        try:
            market = fetcher(cond)
            status = _status_row(market)
        except Exception as exc:  # fetch failures stay explicit and unresolved
            market = None
            status = {
                'status': 'error',
                'reason': f'{type(exc).__name__}: {exc}',
            }
        statuses[cond] = status
        if status['status'] == 'verified':
            cache[cond] = _verified_cache_row(market, {
                'yes': bool(status['yes']),
                'no': bool(status['no']),
            })

    settled_cache = output / 'SETTLED_CACHE.json'
    _write_json(settled_cache, cache)
    generated = generated_utc or dt.datetime.now(dt.timezone.utc).isoformat()
    pnl = settlement.settle_paper_copy(
        artifact,
        settled_cache=settled_cache,
        output=output / 'PAPER_PNL.json',
        generated_utc=generated,
    )

    counts = {
        name: sum(row['status'] == name for row in statuses.values())
        for name in ('verified', 'unresolved', 'error')
    }
    audit = {
        'kind': KIND,
        'generated_utc': generated,
        'source_artifact': str(artifact),
        'source_hashes': {
            'signals_sha256': _sha256(artifact / 'SIGNALS.jsonl'),
            'paper_fills_sha256': _sha256(artifact / 'PAPER_FILLS.jsonl'),
            'universe_sha256': _sha256(artifact / 'UNIVERSE.jsonl'),
        },
        'requested_conditions': len(conditions),
        'legacy_fee_schedule_fills': legacy_fee_fills,
        'verified_conditions': counts['verified'],
        'unresolved_conditions': counts['unresolved'],
        'error_conditions': counts['error'],
        'statuses': statuses,
        'settlement_scope': (
            'only live-pending-visible, receipt-reconciled Stage AI paper fills'),
        'full_target_denominator_coverage_claimed': False,
        'signal_parameters_changed': False,
        'outcome_filtering': False,
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
    }
    _write_json(output / 'FETCH_AUDIT.json', audit)
    result = {
        'kind': KIND,
        'generated_utc': generated,
        'source_artifact': str(artifact),
        'fetch_audit': audit,
        'pnl': pnl,
    }
    _write_readme(output / 'README.md', result)
    _write_manifest(output)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact_dir')
    parser.add_argument('output_dir')
    parser.add_argument('--generated-utc')
    args = parser.parse_args()
    result = run_refresh(
        args.artifact_dir,
        args.output_dir,
        generated_utc=args.generated_utc,
    )
    print(json.dumps({
        'fetch_audit': {
            key: result['fetch_audit'][key]
            for key in (
                'requested_conditions', 'verified_conditions',
                'unresolved_conditions', 'error_conditions')
        },
        'pnl': {
            key: result['pnl'].get(key)
            for key in (
                'paper_fills', 'resolved_fills', 'unresolved_fills',
                'paper_all_in_cost', 'net_resolved', 'net_worst', 'net_best',
                'pnl_label')
        },
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()


__all__ = ['run_refresh', 'default_fetch_market', 'main']
