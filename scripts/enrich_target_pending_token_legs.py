#!/usr/bin/env python3
"""Post-hoc token-to-YES/NO enrichment for Stage AE pending observations.

The live asset index can lag newly listed weather markets. This script preserves
the live ``leg`` field, resolves only missing tokens through CLOB market
metadata, and writes a separate derived file for leg-level analysis.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Iterable

MARKET_URL = 'https://clob.polymarket.com/markets/{condition}'
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
KIND = 'target_pending_token_leg_enrichment_v1'


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text().splitlines()
            if line.strip()]


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with path.open('w', encoding='utf-8') as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + '\n')


def resolve_leg(
    token_id: str, condition_id: str, market: dict[str, Any]
) -> str:
    market_condition = str(market.get('condition_id') or '').lower()
    condition_id = str(condition_id or '').lower()
    if market_condition != condition_id:
        raise ValueError(
            f'condition mismatch: {market_condition} != {condition_id}')
    token_id = str(token_id)
    for token in market.get('tokens') or []:
        if str(token.get('token_id') or '') == token_id:
            outcome = str(token.get('outcome') or '').lower()
            if outcome in {'yes', 'no'}:
                return outcome
            raise ValueError(f'unsupported outcome {outcome!r} for {token_id}')
    raise ValueError(f'token {token_id} absent from condition {condition_id}')


def enrich_signals(
    signals: Iterable[dict[str, Any]], markets: Iterable[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Keep live legs, resolve only missing legs, and summarize by resolved leg."""
    market_by_condition = {
        str(market.get('condition_id') or '').lower(): market
        for market in markets}
    rows = []
    for signal in signals:
        row = dict(signal)
        live_leg = row.get('leg')
        if live_leg in {'yes', 'no'}:
            resolved, source = live_leg, 'asset_index'
        else:
            market = market_by_condition.get(
                str(row.get('condition') or '').lower())
            try:
                resolved = resolve_leg(
                    str(row.get('token') or ''),
                    str(row.get('condition') or ''), market or {})
                source = 'clob_market'
            except (TypeError, ValueError):
                resolved, source = None, 'unresolved'
        row['resolved_leg'] = resolved
        row['leg_source'] = source
        rows.append(row)
    by_leg: dict[str, dict[str, int]] = {}
    for row in rows:
        label = row.get('resolved_leg') or 'unknown'
        bucket = by_leg.setdefault(
            label, {'events': 0, 'pre_copyable': 0, 'post_copyable': 0})
        bucket['events'] += 1
        bucket['pre_copyable'] += bool(row.get('copyable_pre'))
        bucket['post_copyable'] += bool(row.get('copyable_post'))
    missing_original = sum(row.get('leg') not in {'yes', 'no'} for row in rows)
    return rows, {
        'kind': KIND,
        'events': len(rows),
        'missing_original': missing_original,
        'resolved_missing': sum(
            row.get('leg') not in {'yes', 'no'}
            and row.get('resolved_leg') in {'yes', 'no'} for row in rows),
        'unresolved_missing': sum(
            row.get('leg') not in {'yes', 'no'}
            and row.get('resolved_leg') not in {'yes', 'no'} for row in rows),
        'by_leg': dict(sorted(by_leg.items())),
        'production': 'NO-GO',
        'promotion_authority': False,
    }


def _fetch_market(condition: str, *, timeout: float = 20.0) -> tuple[dict[str, Any], dict[str, Any]]:
    proc = subprocess.run([
        'curl', '-sS', '-f', '--max-time', str(timeout),
        '--proxy', PROXY, MARKET_URL.format(condition=condition),
    ], capture_output=True, text=True, timeout=timeout + 3.0)
    if proc.returncode != 0:
        raise RuntimeError(f'curl rc={proc.returncode}: {proc.stderr[:300]}')
    market = json.loads(proc.stdout)
    if not isinstance(market, dict):
        raise ValueError('market response is not an object')
    metadata = {
        'condition': condition,
        'fetched_ts': time.time(),
        'fetched_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'source_url': MARKET_URL.format(condition=condition),
        'response_sha256': _sha256_bytes(
            json.dumps(market, sort_keys=True, separators=(',', ':')).encode()),
        'response': market,
    }
    return market, metadata


def run(result_dir: str | Path) -> dict[str, Any]:
    out = Path(result_dir)
    signals = _load_jsonl(out / 'signals.jsonl')
    missing = sorted({
        str(row.get('condition') or '').lower()
        for row in signals if row.get('leg') not in {'yes', 'no'}
        and row.get('condition')})
    metadata_path = out / 'market_metadata.jsonl'
    if metadata_path.exists():
        metadata = _load_jsonl(metadata_path)
    else:
        metadata = []
        for condition in missing:
            _market, item = _fetch_market(condition)
            metadata.append(item)
        _write_jsonl(metadata_path, metadata)
    markets = [row.get('response') or {} for row in metadata]
    enriched, summary = enrich_signals(signals, markets)
    summary['missing_conditions'] = len(missing)
    summary['metadata_records'] = len(metadata)
    summary['metadata_sha256'] = (
        hashlib.sha256(metadata_path.read_bytes()).hexdigest()
        if metadata_path.is_file() else None)
    _write_jsonl(out / 'signals_with_resolved_legs.jsonl', enriched)
    (out / 'TOKEN_LEG_ENRICHMENT.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('result_dir')
    args = parser.parse_args()
    print(json.dumps(run(args.result_dir), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
