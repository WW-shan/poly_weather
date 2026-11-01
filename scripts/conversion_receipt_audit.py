#!/usr/bin/env python3
"""Audit conversion receipts for status and PositionsConverted amountOut.

This is a read-only research tool.  It does not send transactions.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from eth_hash.auto import keccak
from eth_abi import decode as abi_decode

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import target_conversions as tc

ADAPTER = tc.TARGET_ADAPTER
POSITIONS_CONVERTED = '0x' + keccak(
    b'PositionsConverted(address,bytes32,uint256,uint256,uint256)').hex()


def parse_positions_converted(receipt: dict, expected_market_id: str | None = None) -> dict:
    if not isinstance(receipt, dict):
        raise ValueError('receipt is not an object')
    if str(receipt.get('status') or '').lower() not in ('0x1', '1'):
        raise ValueError(f"receipt status is not success: {receipt.get('status')!r}")
    matches = []
    for log in receipt.get('logs') or []:
        if not isinstance(log, dict):
            continue
        if str(log.get('address') or '').lower() != ADAPTER:
            continue
        topics = log.get('topics') or []
        if not topics or str(topics[0]).lower() != POSITIONS_CONVERTED:
            continue
        if len(topics) != 4:
            continue
        data = str(log.get('data') or '')
        if not data.startswith('0x') or len(data) < 130:
            continue
        amount, amount_out = abi_decode(['uint256', 'uint256'], bytes.fromhex(data[2:]))
        matches.append({
            'initiator': str(topics[1])[-40:].lower(),
            'marketId': '0x' + str(topics[2])[2:].lower(),
            'indexSet': int(str(topics[3]), 16),
            'amount': amount / 1e6,
            'amountOut': amount_out / 1e6,
        })
    if len(matches) != 1:
        raise ValueError(f'expected exactly one PositionsConverted log, got {len(matches)}')
    out = matches[0]
    if expected_market_id and out['marketId'].lower() != str(expected_market_id).lower():
        raise ValueError(f"market mismatch: {out['marketId']} vs {expected_market_id}")
    if abs(out['amount'] - out['amountOut']) > 1e-9:
        raise ValueError(f"amountOut differs from amount: {out['amount']} vs {out['amountOut']}")
    return out


def batch_receipts(hashes: list[str], rpc: str, chunk: int = 20, retries: int = 4) -> dict:
    out = {}
    for offset in range(0, len(hashes), chunk):
        part = hashes[offset:offset + chunk]
        body = [{'jsonrpc': '2.0', 'id': i, 'method': 'eth_getTransactionReceipt',
                 'params': [h]} for i, h in enumerate(part)]
        for attempt in range(max(1, retries)):
            proc = subprocess.run([
                'curl', '-sS', '--max-time', '40', '-X', 'POST',
                '-H', 'Content-Type: application/json', '--data', json.dumps(body), rpc,
            ], capture_output=True, text=True)
            try:
                rows = json.loads(proc.stdout)
            except Exception:
                rows = []
            if isinstance(rows, list) and rows:
                for row in rows:
                    result = row.get('result') if isinstance(row, dict) else None
                    if isinstance(result, dict) and result.get('transactionHash'):
                        out[str(result['transactionHash']).lower()] = result
                if all(h.lower() in out for h in part):
                    break
            if attempt + 1 < max(1, retries):
                time.sleep(min(8, 2 ** attempt))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity', action='append', default=None)
    ap.add_argument('--from-ts', type=float, required=True)
    ap.add_argument('--to-ts', type=float, required=True)
    ap.add_argument('--rpc', default='https://rpc-mainnet.matic.quiknode.pro')
    ap.add_argument('--chunk', type=int, default=20)
    ap.add_argument('--output', required=True)
    args = ap.parse_args()
    paths = args.activity or sorted(str(p) for p in (ROOT / 'data/activity_windows').glob('*.jsonl'))
    rows = tc.load_conversion_rows(paths)
    rows = tc.filter_rows_by_ts(rows, args.from_ts, args.to_ts)
    by_tx = {}
    for row in rows:
        by_tx[str(row['transactionHash']).lower()] = row
    hashes = sorted(by_tx)
    receipts = batch_receipts(hashes, args.rpc, args.chunk)
    decoded = []
    errors = []
    for tx in hashes:
        receipt = receipts.get(tx)
        if not receipt:
            errors.append({'tx': tx, 'error': 'missing receipt'})
            continue
        try:
            parsed = parse_positions_converted(receipt, by_tx[tx].get('conditionId'))
            decoded.append({'tx': tx, 'event': by_tx[tx].get('eventSlug'), **parsed})
        except Exception as exc:
            errors.append({'tx': tx, 'error': str(exc)})
    out = {
        'activity_rows': len(rows), 'unique_transactions': len(hashes),
        'receipts': len(receipts), 'decoded': len(decoded), 'errors': errors,
        'amount_out_equal_amount': sum(abs(x['amount'] - x['amountOut']) < 1e-9 for x in decoded),
        'adapter': ADAPTER,
        'positions_converted_topic': POSITIONS_CONVERTED,
        'records': decoded,
    }
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: out[k] for k in ('activity_rows', 'unique_transactions', 'receipts', 'decoded',
                                          'amount_out_equal_amount', 'adapter')}, indent=2))
    print('errors', len(errors))
    if errors:
        print(json.dumps(errors[:10], indent=2))


if __name__ == '__main__':
    main()
