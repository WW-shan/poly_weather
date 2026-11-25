#!/usr/bin/env python3
"""Classify target fills as maker or taker from CTFExchange OrderFilled logs.

This is an on-chain execution-role audit, not a profit model.  It fetches the
transaction receipts for target signals and decodes the verified CTFExchange
event:

    OrderFilled(bytes32 orderHash,address maker,address taker,uint8 side,
                uint256 tokenId,uint256 makerAmountFilled,
                uint256 takerAmountFilled,uint256 fee,bytes32 builder,
                bytes32 metadata)

The event signature and field order are verified from the deployed contract
source at 0xe2222d279d744050d28e00520010520000310f59.
"""
from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Iterable

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_first_buy_copy_oos as fb

ORDER_FILLED_TOPIC = (
    '0xd543adfd945773f1a62f74f0ee55a5e3b9b1a28262980ba90b1a89f2ea84d8ee')
CTF_EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'
DEFAULT_RPC = 'https://polygon-bor-rpc.publicnode.com'
DEFAULT_PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
EPS = 1e-9


def _topic_address(topic: str) -> str:
    return '0x' + str(topic).lower()[-40:]


def _asset_id(value: Any) -> str:
    text = str(value or '')
    if text.startswith('0x'):
        return str(int(text, 16))
    return text


def classify_party_roles(
    maker: str, taker: str, target: str,
) -> dict[str, Any] | None:
    """Classify a target's role in one OrderFilled event.

    ``maker``/``taker`` are the event topics.  A target-signed takerOrder is
    emitted as maker=target, taker=exchange, so the exchange marker is needed
    to distinguish it from a resting target maker order.
    """
    maker = str(maker).lower()
    taker = str(taker).lower()
    target = str(target).lower()
    maker_is_target = maker == target
    taker_is_target = taker == target
    if not maker_is_target and not taker_is_target:
        return None
    if maker_is_target and taker_is_target:
        event_role = 'both'
    elif maker_is_target:
        event_role = 'maker'
    else:
        event_role = 'taker'
    if maker_is_target:
        target_order = True
        order_role = 'taker' if taker == CTF_EXCHANGE else 'maker'
        role = 'both' if taker_is_target else order_role
    else:
        target_order = False
        order_role = None
        role = 'taker'
    return {
        'role': role,
        'event_role': event_role,
        'order_role': order_role,
        'target_order': target_order,
    }


def classify_receipt(receipt: dict[str, Any], *, target: str,
                     assets: set[str]) -> list[dict[str, Any]]:
    """Return matching OrderFilled records for the target and its assets."""
    target = str(target).lower()
    expected_assets = {_asset_id(asset) for asset in assets}
    rows = []
    for log in receipt.get('logs') or []:
        if not isinstance(log, dict):
            continue
        topics = [str(item).lower() for item in (log.get('topics') or [])]
        if len(topics) < 4 or topics[0] != ORDER_FILLED_TOPIC:
            continue
        raw_data = str(log.get('data') or '')
        if not raw_data.startswith('0x'):
            continue
        data = raw_data[2:]
        words = [data[index:index + 64] for index in range(0, len(data), 64)]
        if len(words) < 7:
            continue
        try:
            side = int(words[0], 16)
            token = str(int(words[1], 16))
            maker_amount = int(words[2], 16)
            taker_amount = int(words[3], 16)
            fee = int(words[4], 16)
        except ValueError:
            continue
        if token not in expected_assets:
            continue
        maker = _topic_address(topics[2])
        taker = _topic_address(topics[3])
        roles = classify_party_roles(maker, taker, target)
        if roles is None:
            continue
        rows.append({
            **roles,
            'side_code': side,
            'token': token,
            'maker': maker,
            'taker': taker,
            'maker_amount': maker_amount,
            'taker_amount': taker_amount,
            'fee': fee,
            'order_hash': topics[1],
            'log_index': log.get('logIndex'),
            'block_number': receipt.get('blockNumber'),
            'transaction_hash': receipt.get('transactionHash'),
            'contract': str(log.get('address') or '').lower(),
        })
    return rows



def requests_proxy(proxy: str) -> str:
    """Map Clash's shared SOCKS port to its HTTP proxy interface for requests."""
    proxy = str(proxy or '')
    for prefix in ('socks5h://', 'socks5://', 'socks4://'):
        if proxy.startswith(prefix):
            return 'http://' + proxy[len(prefix):]
    return proxy


def validate_fetch(receipts: dict[str, Any],
                   batch_errors: list[str],
                   expected: Iterable[str] | None = None) -> None:
    if expected is not None:
        missing = sorted(set(expected) - set(receipts))
        if missing:
            raise RuntimeError(
                f'RPC receipts incomplete: missing {len(missing)} of '
                f'{len(set(expected))}; first={missing[:3]}'
                + (f'; batch errors={batch_errors[:3]}' if batch_errors else ''))
    if not receipts and batch_errors:
        raise RuntimeError(
            'RPC returned no receipts; all batches failed: '
            + ' | '.join(batch_errors[:3]))

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _activity_paths(patterns: Iterable[str]) -> list[Path]:
    out = []
    seen = set()
    for pattern in patterns:
        for match in sorted(glob.glob(str(pattern))):
            path = Path(match)
            if path.is_file() and path.resolve() not in seen:
                seen.add(path.resolve())
                out.append(path)
    return out


def _even_sample(values: list[str], count: int) -> list[str]:
    if count <= 0 or len(values) <= count:
        return list(values)
    if count == 1:
        return [values[0]]
    indexes = [round(index * (len(values) - 1) / (count - 1))
               for index in range(count)]
    return [values[index] for index in indexes]


def _rpc_batch(txs: list[str], *, url: str, proxy: str,
               timeout: float = 30.0) -> list[dict[str, Any]]:
    payload = [{
        'jsonrpc': '2.0', 'id': tx,
        'method': 'eth_getTransactionReceipt', 'params': [tx],
    } for tx in txs]
    proxy = requests_proxy(proxy)
    proxies = {'http': proxy, 'https': proxy} if proxy else None
    last_error = None
    for attempt in range(3):
        try:
            response = requests.post(
                url, json=payload, proxies=proxies, timeout=timeout)
            response.raise_for_status()
            doc = response.json()
            if isinstance(doc, list):
                return doc
            return [doc]
        except Exception as exc:  # network boundary; retried and surfaced
            last_error = exc
            if attempt < 2:
                time.sleep(1.0 + attempt)
    raise RuntimeError(f'RPC batch failed: {last_error}')


def run_audit(*, activity_patterns: list[str], start_date: str,
              end_date: str, request_mode: str, sample: int,
              rpc_url: str, proxy: str, batch_size: int,
              workers: int, output_json: Path,
              output_events: Path) -> dict[str, Any]:
    paths = _activity_paths(activity_patterns)
    if not paths:
        raise ValueError('no activity files matched')
    if request_mode == 'all_buys':
        rows = fb.collect_target_buys(
            paths, start_date=start_date, end_date=end_date)
    else:
        rows = fb.collect_target_first_buys(
            paths, start_date=start_date, end_date=end_date)
    by_tx: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    tx_order = []
    for row in rows:
        tx = str(row.get('tx') or '')
        if not tx:
            continue
        if tx not in by_tx:
            tx_order.append(tx)
        by_tx[tx].append(row)
    selected = _even_sample(tx_order, int(sample))
    batches = [selected[index:index + int(batch_size)]
               for index in range(0, len(selected), int(batch_size))]
    receipts: dict[str, dict[str, Any]] = {}
    batch_errors = []
    with ThreadPoolExecutor(max_workers=max(1, int(workers))) as executor:
        futures = {
            executor.submit(_rpc_batch, batch, url=rpc_url, proxy=proxy): batch
            for batch in batches
        }
        for future in as_completed(futures):
            try:
                docs = future.result()
            except Exception as exc:
                batch_errors.append(str(exc))
                continue
            if isinstance(docs, dict):
                docs = [docs]
            for doc in docs:
                tx = str(doc.get('id') or '')
                receipt = doc.get('result')
                if tx and isinstance(receipt, dict):
                    receipts[tx] = receipt

    validate_fetch(receipts, batch_errors, selected)
    per_tx = {}
    raw_events = []
    role_counts = collections.Counter()
    missing = []
    no_match = []
    for tx in selected:
        receipt = receipts.get(tx)
        assets = {str(row.get('asset') or '') for row in by_tx[tx]}
        if receipt is None:
            missing.append(tx)
            per_tx[tx] = 'missing_receipt'
            continue
        records = classify_receipt(receipt, target=fb.TARGET_WALLET, assets=assets)
        if not records:
            no_match.append(tx)
            per_tx[tx] = 'no_target_orderfilled'
            continue
        roles = {row['role'] for row in records}
        role = 'both' if ('both' in roles or len(roles) > 1) else next(iter(roles))
        per_tx[tx] = role
        role_counts[role] += 1
        for record in records:
            raw_events.append({'tx': tx, **record})

    output_events.parent.mkdir(parents=True, exist_ok=True)
    with output_events.open('w', encoding='utf-8') as handle:
        for event in raw_events:
            handle.write(json.dumps(event, sort_keys=True) + '\n')
    matched = sum(role_counts.values())
    summary = {
        'kind': 'target_order_role_audit_v1',
        'target': fb.TARGET_WALLET,
        'orderfilled_topic': ORDER_FILLED_TOPIC,
        'contract_verified': '0xe2222d279d744050d28e00520010520000310f59',
        'source': 'https://polygonscan.com/address/0xe2222d279d744050d28e00520010520000310f59',
        'rpc_url': rpc_url,
        'sample_start_date': start_date,
        'sample_end_date': end_date,
        'request_mode': request_mode,
        'activity_paths': [
            {'path': path.as_posix(), 'sha256': _sha256(path)} for path in paths],
        'source_signals': len(rows),
        'unique_transactions': len(tx_order),
        'sampled_transactions': len(selected),
        'receipts_received': len(receipts),
        'matching_transactions': matched,
        'role_counts': dict(role_counts),
        'maker_share_of_matched': (
            (role_counts['maker'] + role_counts['both']) / matched
            if matched else None),
        'pure_taker_transactions': role_counts['taker'],
        'missing_receipts': missing,
        'no_target_orderfilled': no_match,
        'batch_errors': batch_errors,
        'matching_orderfilled_events': len(raw_events),
        'per_transaction_roles': per_tx,
        'events_path': output_events.as_posix(),
        'events_sha256': _sha256(output_events),
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity', action='append', required=True)
    ap.add_argument('--start-date', required=True)
    ap.add_argument('--end-date', required=True)
    ap.add_argument('--request-mode', choices=('first_buy', 'all_buys'),
                    default='first_buy')
    ap.add_argument('--sample', type=int, default=200,
                    help='even deterministic sample; 0 means all transactions')
    ap.add_argument('--rpc-url', default=DEFAULT_RPC)
    ap.add_argument('--proxy', default=DEFAULT_PROXY)
    ap.add_argument('--batch-size', type=int, default=20)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--output-json', required=True)
    ap.add_argument('--output-events', required=True)
    args = ap.parse_args()
    summary = run_audit(
        activity_patterns=args.activity, start_date=args.start_date,
        end_date=args.end_date, request_mode=args.request_mode,
        sample=args.sample, rpc_url=args.rpc_url, proxy=args.proxy,
        batch_size=args.batch_size, workers=args.workers,
        output_json=Path(args.output_json),
        output_events=Path(args.output_events))
    print(json.dumps({
        key: summary[key] for key in (
            'source_signals', 'unique_transactions', 'sampled_transactions',
            'receipts_received', 'matching_transactions', 'role_counts',
            'pure_taker_transactions', 'matching_orderfilled_events')
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
