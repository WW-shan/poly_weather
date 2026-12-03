#!/usr/bin/env python3
"""Correct existing Stage-O role audits after the takerOrder role fix.

The original audit classified event-topic maker=target as maker even when the
target's order was a calldata takerOrder and the event's taker topic was the
exchange.  This utility reclassifies the already-captured OrderFilled events;
it does not refetch receipts.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_order_role_audit as role_audit

TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'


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


def reclassify_events(
    events: Iterable[dict[str, Any]],
    target: str = TARGET,
) -> tuple[list[dict[str, Any]], dict[str, str], dict[str, int]]:
    rows = []
    by_tx: dict[str, set[str]] = collections.defaultdict(set)
    for event in events:
        row = dict(event)
        roles = role_audit.classify_party_roles(
            row.get('maker') or '', row.get('taker') or '', target)
        if roles is None:
            continue
        row.update(roles)
        rows.append(row)
        tx = str(row.get('tx') or row.get('transaction_hash') or '').lower()
        if tx:
            by_tx[tx].add(str(roles['role']))
    per_tx = {}
    counts: collections.Counter[str] = collections.Counter()
    for tx, roles in by_tx.items():
        role = 'both' if 'both' in roles or len(roles) > 1 else next(iter(roles))
        per_tx[tx] = role
        counts[role] += 1
    return rows, per_tx, dict(counts)


def reclassify_summary(
    summary: dict[str, Any], events_path: str | Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    events = _load_jsonl(events_path)
    rows, per_tx, counts = reclassify_events(events)
    out = dict(summary)
    matched = sum(counts.values())
    out['role_counts'] = counts
    out['maker_share_of_matched'] = (
        (counts.get('maker', 0) + counts.get('both', 0)) / matched
        if matched else None)
    out['pure_taker_transactions'] = counts.get('taker', 0)
    out['per_transaction_roles'] = per_tx
    out['matching_transactions'] = matched
    out['role_correction'] = {
        'reason': 'target-signed takerOrder emits maker=target,taker=exchange; exchange marker identifies taker order',
        'source': 'reclassified from existing OrderFilled event capture; no receipt refetch',
    }
    return out, rows


def run(audit_dir: str | Path, output_dir: str | Path) -> list[dict[str, Any]]:
    source = Path(audit_dir)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for summary_path in sorted(source.glob('*.json')):
        if summary_path.name.endswith('.events.json'):
            continue
        summary = json.loads(summary_path.read_text(encoding='utf-8'))
        events_name = summary_path.stem + '.events.jsonl'
        events_path = source / events_name
        if not events_path.exists():
            continue
        corrected, rows = reclassify_summary(summary, events_path)
        events_out = out / events_name
        with events_out.open('w', encoding='utf-8') as handle:
            for row in rows:
                handle.write(json.dumps(row, sort_keys=True) + '\n')
        corrected['events_path'] = str(events_out)
        corrected['events_sha256'] = _sha256(events_out)
        corrected['source_events_path'] = str(events_path)
        corrected['source_events_sha256'] = _sha256(events_path)
        summary_out = out / summary_path.name
        summary_out.write_text(
            json.dumps(corrected, indent=2, sort_keys=True) + '\n',
            encoding='utf-8')
        results.append({
            'summary': str(summary_out),
            'events': str(events_out),
            'role_counts': corrected['role_counts'],
            'matching_transactions': corrected['matching_transactions'],
        })
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--audit-dir', required=True)
    ap.add_argument('--output-dir', required=True)
    args = ap.parse_args()
    results = run(args.audit_dir, args.output_dir)
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
