#!/usr/bin/env python3
"""Audit one fail-closed target capture without pretending cash reconciliation.

A single non-atomic closed/open/activity bundle can establish overlap, marks, and activity
cash flows.  It cannot establish a reconciled wallet cash balance because it
lacks starting/ending balances, deposits, withdrawals, and a second position
snapshot.  The output therefore says PARTIAL explicitly and reports the
conservative non-overlap total separately from the naive additive number.
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_snapshot as ts


def _num(value, field):
    if value is None:
        raise ValueError(f'{field} is missing')
    if type(value) is bool:
        raise ValueError(f'{field} is not numeric')
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{field} is not numeric') from exc
    if not math.isfinite(out):
        raise ValueError(f'{field} is not finite')
    return out


def _close(a, b, tol=1e-7):
    if type(a) is bool or type(b) is bool:
        raise ValueError('numeric comparison values must not be booleans')
    return abs(float(a) - float(b)) <= tol


def _manifest_diff(label, rebuilt, recorded):
    if isinstance(rebuilt, dict) and isinstance(recorded, dict):
        if set(rebuilt) != set(recorded):
            raise ValueError(
                f'manifest mismatch: {label} keys rebuilt={sorted(rebuilt)} '
                f'recorded={sorted(recorded)}')
        for key in rebuilt:
            _manifest_diff(f'{label}.{key}', rebuilt[key], recorded[key])
        return
    if isinstance(rebuilt, list) and isinstance(recorded, list):
        if len(rebuilt) != len(recorded):
            raise ValueError(f'manifest mismatch: {label} list length')
        for index, (left, right) in enumerate(zip(rebuilt, recorded)):
            _manifest_diff(f'{label}[{index}]', left, right)
        return
    if isinstance(rebuilt, bool) != isinstance(recorded, bool):
        raise ValueError(
            f'manifest mismatch: {label} got {rebuilt!r} expected {recorded!r}')
    numeric = (int, float)
    if (isinstance(rebuilt, numeric) and not isinstance(rebuilt, bool) and
            isinstance(recorded, numeric) and not isinstance(recorded, bool)):
        if not _close(rebuilt, recorded):
            raise ValueError(
                f'manifest mismatch: {label} got {rebuilt} expected {recorded}')
        return
    if rebuilt != recorded:
        raise ValueError(
            f'manifest mismatch: {label} got {rebuilt!r} expected {recorded!r}')


def _compare_manifest(rebuilt, manifest):
    _manifest_diff('manifest', rebuilt, manifest)


def _contained_path(snapshot_dir, relative, label):
    if not isinstance(relative, str) or not relative or os.path.isabs(relative):
        raise ValueError(f'{label} path must be relative and contained')
    root = os.path.realpath(snapshot_dir)
    candidate = os.path.realpath(os.path.join(root, relative))
    try:
        contained = os.path.commonpath([root, candidate]) == root
    except ValueError:
        contained = False
    if not contained:
        raise ValueError(f'{label} path escapes the snapshot directory')
    return candidate

def audit_snapshot(snapshot_dir):
    snapshot_dir = os.path.abspath(snapshot_dir)
    manifest_path = os.path.join(snapshot_dir, 'manifest.json')
    if not os.path.exists(manifest_path):
        raise FileNotFoundError(manifest_path)
    manifest = json.load(open(manifest_path))
    if manifest.get('schema_version') != ts.SNAPSHOT_SCHEMA_VERSION:
        raise ValueError(
            'unsupported or missing manifest schema_version: '
            f'{manifest.get("schema_version")!r}; '
            f'expected {ts.SNAPSHOT_SCHEMA_VERSION}')
    capture = manifest.get('capture')
    if not isinstance(capture, dict):
        raise ValueError('manifest capture metadata is missing')
    for field in ('started_utc', 'finished_utc', 'end_utc', 'window_hours'):
        if field not in capture:
            raise ValueError(f'manifest capture.{field} is missing')
    files = manifest.get('files')
    if not isinstance(files, dict) or set(files) != set(ts.OUTPUT_NAMES):
        raise ValueError('manifest files must contain closed/open/activity')
    receipts_manifest = manifest.get('receipts')
    if (not isinstance(receipts_manifest, dict) or
            set(receipts_manifest) != set(ts.OUTPUT_NAMES)):
        raise ValueError('manifest receipts must contain closed/open/activity')
    paths = {}
    receipt_paths = {}
    for key in ('closed', 'open', 'activity'):
        path = _contained_path(snapshot_dir, files[key]['path'], f'files.{key}')
        if not os.path.exists(path):
            raise FileNotFoundError(path)
        paths[key] = path
        receipt = _contained_path(
            snapshot_dir, receipts_manifest[key]['path'], f'receipts.{key}')
        if not os.path.exists(receipt):
            raise FileNotFoundError(receipt)
        receipt_paths[key] = receipt
    rebuilt = ts.build_manifest(
        paths['closed'], paths['open'], paths['activity'],
        capture['started_utc'], capture['finished_utc'], capture['end_utc'],
        receipt_paths=receipt_paths,
        window_hours=capture['window_hours'],
        sources=capture.get('sources'),
        temporal_consistency=capture.get('temporal_consistency',
                                         ts.TEMPORAL_CONSISTENCY),
    )
    _compare_manifest(rebuilt, manifest)

    closed = ts.load_jsonl(paths['closed'])
    opened = ts.load_jsonl(paths['open'])
    activity = ts.load_jsonl(paths['activity'])
    closed_assets = {row['asset'] for row in closed}
    open_by_asset = {row['asset']: row for row in opened}
    overlap_assets = set(closed_assets) & set(open_by_asset)
    overlap_net = sum(
        _num(open_by_asset[a].get('realizedPnl'), 'open.realizedPnl') +
        _num(open_by_asset[a].get('cashPnl'), 'open.cashPnl')
        for a in overlap_assets
    )
    open_net = rebuilt['open']['net_mark']
    closed_realized = rebuilt['closed']['realized']
    nonoverlap_net = open_net - overlap_net
    best_effort_total = closed_realized + nonoverlap_net

    activity_cash = dict(
        buy_usdc=rebuilt['activity']['buy_usdc'],
        sell_usdc=rebuilt['activity']['sell_usdc'],
        merge_usdc=rebuilt['activity']['merge_usdc'],
        conversion_usdc=rebuilt['activity']['conversion_usdc'],
        redeem_usdc=rebuilt['activity']['redeem_usdc'],
        rebate_usdc=rebuilt['activity']['rebate_usdc'],
        reward_usdc=rebuilt['activity']['reward_usdc'],
    )
    net_cash_flow = (
        activity_cash['sell_usdc'] + activity_cash['merge_usdc'] +
        activity_cash['redeem_usdc'] + activity_cash['rebate_usdc'] +
        activity_cash['reward_usdc'] - activity_cash['buy_usdc']
    )
    # CONVERSION moves inventory between outcome sets; its usdcSize is not a
    # wallet cash receipt.  Keep the legacy structural total as a diagnostic but
    # expose the cash-only number separately.
    net_structural_flow = net_cash_flow + activity_cash['conversion_usdc']
    activity_cash['net_cash_flow'] = net_cash_flow
    activity_cash['net_structural_flow'] = net_structural_flow

    warnings = list(manifest.get('warnings') or [])
    if overlap_assets:
        warnings.append(
            f'{len(overlap_assets)} open assets also appear in closed history; '
            'open overlap net is excluded from the conservative total')
    if rebuilt['open']['nonfinal_marks']:
        warnings.append(
            f'{rebuilt["open"]["nonfinal_marks"]} open rows have non-final marks')
    if not any(row.get('type') in ('DEPOSIT', 'WITHDRAWAL') for row in activity):
        warnings.append('activity has no DEPOSIT/WITHDRAWAL rows; wallet cash reconciliation is unavailable')

    return dict(
        snapshot_dir=snapshot_dir,
        manifest_sha256=ts._sha256(manifest_path),
        target_wallet=manifest.get('target_wallet'),
        capture=manifest['capture'],
        files=manifest['files'],
        receipts=rebuilt.get('receipts') or {},
        closed=dict(
            rows=rebuilt['closed']['rows'],
            unique_assets=rebuilt['closed']['unique_assets'],
            realized=closed_realized,
            final_0_1_rows=rebuilt['closed']['final_0_1_rows'],
            nonfinal_marks=rebuilt['closed']['nonfinal_marks'],
        ),
        open=dict(
            rows=rebuilt['open']['rows'],
            unique_assets=rebuilt['open']['unique_assets'],
            realized=rebuilt['open']['realized'],
            cash_pnl=rebuilt['open']['cash_pnl'],
            net_mark=open_net,
            final_0_1_rows=rebuilt['open']['final_0_1_rows'],
            nonfinal_marks=rebuilt['open']['nonfinal_marks'],
        ),
        overlap=dict(
            assets=len(overlap_assets),
            conditions=rebuilt['overlap']['conditions'],
            open_net=overlap_net,
        ),
        open_nonoverlap_net=nonoverlap_net,
        best_effort_total=best_effort_total,
        naive_additive_total=closed_realized + open_net,
        activity=activity_cash,
        activity_types=rebuilt['activity']['types'],
        reconciliation_status='PARTIAL',
        unreconciled=None,
        warnings=warnings,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('snapshot_dir')
    ap.add_argument('--json', default=None)
    args = ap.parse_args()
    out = audit_snapshot(args.snapshot_dir)
    print(f"snapshot {out['snapshot_dir']}")
    print(f"closed realized {out['closed']['realized']:+.2f}  "
          f"open net {out['open']['net_mark']:+.2f}  "
          f"overlap assets {out['overlap']['assets']}")
    print(f"non-overlap open {out['open_nonoverlap_net']:+.2f}  "
          f"conservative total {out['best_effort_total']:+.2f}  "
          f"naive additive {out['naive_additive_total']:+.2f}")
    print(f"activity net cash flow {out['activity']['net_cash_flow']:+.2f}  "
          f"conversion notional {out['activity']['conversion_usdc']:+.2f}  "
          f"structural total {out['activity']['net_structural_flow']:+.2f}")
    print(f"status {out['reconciliation_status']}  unreconciled={out['unreconciled']}")
    for warning in out['warnings']:
        print(f'WARN {warning}')
    if args.json:
        with open(args.json, 'w') as fh:
            json.dump(out, fh, indent=1, sort_keys=True)
        print('wrote', args.json)


if __name__ == '__main__':
    main()
