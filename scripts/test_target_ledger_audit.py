#!/usr/bin/env python3
"""Tests for single-snapshot target ledger audit."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_ledger_audit as audit
import target_snapshot as ts
import test_target_snapshot as snapshot_tests


TARGET = ts.TARGET_WALLET


def row(asset, cond, realized, cash, cur=1.0, side='Yes', initial=10.0,
        current=10.0, **overrides):
    out = dict(proxyWallet=TARGET, asset=asset, conditionId=cond,
               outcome=side, avgPrice=0.5, totalBought=20, realizedPnl=realized,
               cashPnl=cash, initialValue=initial, currentValue=current,
               curPrice=cur, size=10.0, endDate='2026-10-30', timestamp=100)
    out.update(overrides)
    return out


def act(kind, usdc, **overrides):
    out = dict(proxyWallet=TARGET, transactionHash='0x' + kind + str(usdc),
               timestamp=1793361600, type=kind, asset='a1', size=5, price=0.2,
               side='BUY', outcome='Yes', usdcSize=usdc)
    out.update(overrides)
    return out


def write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows))


def make_snapshot(tmp_path):
    snap = tmp_path / 'snap'
    snap.mkdir()
    closed = [row('shared', 'c1', 2.0, 0.0, cur=1.0),
              row('closed2', 'c2', -1.0, 0.0, cur=0.0, side='No')]
    opened = [row('shared', 'c1', 0.5, -0.25, cur=1.0),
              row('open2', 'c3', 0.0, 0.1, cur=1.0, side='No')]
    activity = [
        act('TRADE', 5.0, side='BUY'),
        act('TRADE', 3.0, side='SELL', transactionHash='0xsell'),
        act('MERGE', 4.0, side='', transactionHash='0xmerge'),
        act('CONVERSION', 2.0, side='', transactionHash='0xconv'),
        act('REDEEM', 6.0, side='', transactionHash='0xredeem'),
        act('MAKER_REBATE', 0.1, side='', transactionHash='0xrebate'),
        act('REWARD', 0.2, side='', transactionHash='0xreward'),
    ]
    files = {'closed.jsonl': closed, 'open.jsonl': opened,
             'activity.jsonl': activity}
    for name, rows in files.items():
        write_jsonl(snap / name, rows)
    paths = {'closed': snap / 'closed.jsonl',
             'open': snap / 'open.jsonl',
             'activity': snap / 'activity.jsonl'}
    strict = snapshot_tests.strict_receipts(paths)
    receipt_paths = {}
    for key, payload in strict.items():
        receipt_path = snap / (key + '.jsonl.receipt.json')
        receipt_path.write_text(json.dumps(payload))
        receipt_paths[key] = str(receipt_path)
    manifest = ts.build_manifest(
        str(snap / 'closed.jsonl'), str(snap / 'open.jsonl'),
        str(snap / 'activity.jsonl'), '2026-10-30T12:00:00Z',
        '2026-10-30T12:01:00Z', '2026-10-30T12:00:00Z',
        receipt_paths=receipt_paths, sources=snapshot_tests.strict_sources())
    (snap / 'manifest.json').write_text(json.dumps(manifest))
    return snap


def test_audit_separates_overlap_and_activity_cashflows(tmp_path):
    snap = make_snapshot(tmp_path)
    out = audit.audit_snapshot(str(snap))
    assert out['closed']['realized'] == 1.0
    assert out['open']['net_mark'] == 0.35
    assert out['overlap']['assets'] == 1
    assert out['overlap']['open_net'] == 0.25
    assert abs(out['open_nonoverlap_net'] - 0.1) < 1e-12
    assert abs(out['best_effort_total'] - 1.1) < 1e-12
    assert out['activity']['buy_usdc'] == 5.0
    assert out['activity']['sell_usdc'] == 3.0
    assert out['activity']['merge_usdc'] == 4.0
    assert out['activity']['conversion_usdc'] == 2.0
    assert out['activity']['redeem_usdc'] == 6.0
    # CONVERSION is an inventory transformation, not wallet cash.  It is
    # reported separately and must not inflate the cash flow.
    assert abs(out['activity']['net_cash_flow'] - 8.3) < 1e-12
    assert abs(out['activity']['net_structural_flow'] - 10.3) < 1e-12
    assert out['reconciliation_status'] == 'PARTIAL'
    assert out['unreconciled'] is None


def test_audit_rejects_manifest_tampering(tmp_path):
    snap = make_snapshot(tmp_path)
    manifest = json.load(open(snap / 'manifest.json'))
    manifest['closed']['realized'] = 999
    (snap / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='manifest'):
        audit.audit_snapshot(str(snap))


def test_audit_requires_all_snapshot_files(tmp_path):
    snap = make_snapshot(tmp_path)
    (snap / 'open.jsonl').unlink()
    with pytest.raises(FileNotFoundError):
        audit.audit_snapshot(str(snap))


if __name__ == '__main__':
    raise SystemExit('run with pytest')


def test_num_rejects_missing_or_none_pnl():
    for value in (None, 'missing'):
        with pytest.raises(ValueError, match='realizedPnl'):
            audit._num(value, 'realizedPnl')


@pytest.mark.parametrize('value', [True, False])
def test_num_rejects_boolean_pnl(value):
    with pytest.raises(ValueError, match='realizedPnl|numeric'):
        audit._num(value, 'realizedPnl')


def test_audit_rejects_legacy_manifest_without_schema_version(tmp_path):
    snap = make_snapshot(tmp_path)
    manifest = json.load(open(snap / 'manifest.json'))
    manifest.pop('schema_version')
    (snap / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='schema_version'):
        audit.audit_snapshot(str(snap))


@pytest.mark.parametrize(('rebuilt', 'recorded'), [(1, True), (0, False)])
def test_manifest_comparison_rejects_bool_int_equivalence(rebuilt, recorded):
    with pytest.raises(ValueError, match='manifest mismatch'):
        audit._compare_manifest({'value': rebuilt}, {'value': recorded})


def test_audit_rejects_receipt_tampering_after_manifest(tmp_path):
    snap = make_snapshot(tmp_path)
    receipt_path = snap / 'closed.jsonl.receipt.json'
    receipt = json.load(open(receipt_path))
    receipt['rows_fetched'] += 1
    receipt_path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match='receipt|sha256|row counts'):
        audit.audit_snapshot(str(snap))


def test_audit_rejects_missing_receipts_with_explicit_error(tmp_path):
    snap = make_snapshot(tmp_path)
    manifest = json.load(open(snap / 'manifest.json'))
    manifest.pop('receipts')
    (snap / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='receipts'):
        audit.audit_snapshot(str(snap))


def test_audit_rejects_tampered_file_row_count(tmp_path):
    snap = make_snapshot(tmp_path)
    manifest = json.load(open(snap / 'manifest.json'))
    manifest['files']['open']['rows'] += 1
    (snap / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='manifest'):
        audit.audit_snapshot(str(snap))


def test_audit_rejects_tampered_activity_statistic(tmp_path):
    snap = make_snapshot(tmp_path)
    manifest = json.load(open(snap / 'manifest.json'))
    manifest['activity']['buy_usdc'] += 1
    (snap / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='manifest'):
        audit.audit_snapshot(str(snap))


def test_audit_rejects_tampered_warnings(tmp_path):
    snap = make_snapshot(tmp_path)
    manifest = json.load(open(snap / 'manifest.json'))
    manifest['warnings'].append('fabricated warning')
    (snap / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='manifest'):
        audit.audit_snapshot(str(snap))


def test_audit_rejects_tampered_receipt_commit_flag(tmp_path):
    snap = make_snapshot(tmp_path)
    manifest = json.load(open(snap / 'manifest.json'))
    manifest['receipts']['closed']['complete'] = False
    (snap / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='manifest'):
        audit.audit_snapshot(str(snap))


def test_audit_rejects_path_escape(tmp_path):
    snap = make_snapshot(tmp_path)
    manifest = json.load(open(snap / 'manifest.json'))
    manifest['files']['closed']['path'] = '../closed.jsonl'
    (snap / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='path|contain'):
        audit.audit_snapshot(str(snap))
