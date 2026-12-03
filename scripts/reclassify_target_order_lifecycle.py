#!/usr/bin/env python3
"""Rebuild Stage-Q lifecycle data from already-mapped raw fill rows.

The first Stage-Q run classified a target-signed takerOrder as a maker because
OrderFilled emits the target in its ``maker`` topic.  This utility re-decodes
the already-captured raw amounts/addresses, fixes target-side cash/share
assignment, and re-aggregates target-owned orders without another RPC log scan.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_order_lifecycle_audit as audit

CTF_EXCHANGE = audit.CTF_EXCHANGE


def _topic(address: str) -> str:
    return '0x' + '0' * 24 + str(address).lower()[2:]


def _word(value: Any) -> str:
    return f'{int(value):064x}'


def legacy_fill_to_log(row: dict[str, Any]) -> dict[str, Any]:
    """Reconstruct an OrderFilled log from a Stage-Q fill row."""
    return {
        'address': CTF_EXCHANGE,
        'topics': [
            audit.ORDER_FILLED_TOPIC,
            str(row['order_hash']).lower(),
            _topic(row['maker']),
            _topic(row['taker']),
        ],
        'data': '0x' + ''.join(_word(value) for value in (
            row['side_code'], row['token'], row['maker_amount'],
            row['taker_amount'], row.get('fee', 0), 0, 0)),
        'blockNumber': hex(int(row.get('block_number') or 0)),
        'transactionHash': str(row.get('tx') or '').lower(),
        'logIndex': hex(int(row.get('log_index') or 0)),
    }


def rebuild_fills(
    legacy_fills: Iterable[dict[str, Any]],
    activity_rows: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    raw = []
    for row in legacy_fills:
        decoded = audit.decode_order_filled(legacy_fill_to_log(row))
        if decoded is None:
            raise ValueError(
                f'could not re-decode legacy fill {row.get("order_hash")}')
        raw.append(decoded)
    return audit.enrich_fills(raw, activity_rows)


def resolve_activity_paths(patterns: list[str]) -> list[Path]:
    return audit.role_audit._activity_paths(patterns)


def _load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding='utf-8') as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append(row)
    return rows


def _sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def run(
    *, fills_path: str | Path, activity_patterns: list[str],
    start_date: str, end_date: str, output_dir: str | Path,
    old_result_path: str | Path | None = None,
) -> dict[str, Any]:
    legacy = _load_jsonl(fills_path)
    activity_paths = resolve_activity_paths(activity_patterns)
    if not activity_paths:
        raise ValueError('no activity files matched')
    activity = audit.collect_target_activity(
        activity_paths, start_date=start_date, end_date=end_date)
    fills = rebuild_fills(legacy, activity)
    fills = [row for row in fills if row.get('activity_price') is not None]
    orders = audit.aggregate_orders(fills)
    summary = audit.summarize(fills, orders)
    summary['unmapped_fills'] = 0
    summary['raw_unmapped_fills'] = 0
    if old_result_path and Path(old_result_path).exists():
        old = json.loads(Path(old_result_path).read_text(encoding='utf-8'))
        summary['raw_unmapped_fills'] = int(
            (old.get('summary') or {}).get('raw_unmapped_fills') or 0)
    blocks = [int(row.get('block_number') or 0) for row in fills
              if row.get('block_number') is not None]
    result = {
        'kind': 'target_order_lifecycle_audit_v2_role_corrected',
        'status': 'PUBLIC_ONCHAIN_LIFECYCLE_AUDIT_ROLE_CORRECTED',
        'production': 'NO-GO',
        'target': audit.TARGET_WALLET,
        'contract': audit.CTF_EXCHANGE,
        'block_range': {
            'from': min(blocks) if blocks else None,
            'to': max(blocks) if blocks else None,
        },
        'role_correction': {
            'reason': 'OrderFilled maker topic includes target-signed takerOrder; exchange-as-taker identifies target takerOrder',
            'source': 'existing Stage-Q mapped fills; no new log scan',
        },
        'sample': {
            'start_date': start_date,
            'end_date': end_date,
            'source_fills': str(fills_path),
            'source_fills_sha256': _sha256(fills_path),
            'activity_paths': [
                {'path': str(path), 'sha256': _sha256(path)}
                for path in activity_paths
            ],
            'activity_rows': len(activity),
        },
        'summary': summary,
        'limitations': [
            'The order timestamp is the signed order timestamp, not a confirmed submission time.',
            'Calldata/events expose original order parameters and fills, not cancellations or queue priority.',
            'A target-signed takerOrder is included in target order aggregation; target-as-taker against another maker is not.',
            'This audit does not estimate PnL or change the NO-GO status.',
        ],
    }
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    with (out / 'fills.jsonl').open('w', encoding='utf-8') as handle:
        for row in fills:
            handle.write(json.dumps(row, sort_keys=True) + '\n')
    with (out / 'orders.jsonl').open('w', encoding='utf-8') as handle:
        for row in orders:
            handle.write(json.dumps(row, sort_keys=True) + '\n')
    (out / 'result.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    (out / 'README.md').write_text(
        audit._render_markdown(result), encoding='utf-8')
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--fills', required=True)
    ap.add_argument('--activity', action='append', required=True)
    ap.add_argument('--start-date', required=True)
    ap.add_argument('--end-date', required=True)
    ap.add_argument('--old-result', default=None)
    ap.add_argument('--output-dir', required=True)
    args = ap.parse_args()
    result = run(
        fills_path=args.fills,
        activity_patterns=args.activity,
        start_date=args.start_date,
        end_date=args.end_date,
        output_dir=args.output_dir,
        old_result_path=args.old_result,
    )
    print(json.dumps(result['summary'], indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
