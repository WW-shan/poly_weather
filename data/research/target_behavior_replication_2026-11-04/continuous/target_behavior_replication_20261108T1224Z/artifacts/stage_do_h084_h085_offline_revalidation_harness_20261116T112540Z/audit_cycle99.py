#!/usr/bin/env python3
"""Independent checks for the Stage DO revalidation harness artifact."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = next(parent for parent in BASE.parents if (parent / 'scripts').is_dir())
sys.path.insert(0, str(ROOT / 'scripts'))
import revalidate_h073_windows as rw
import target_h073_forward_evaluator as ev

checks = []
def check(name, ok, detail=None):
    checks.append({'name': name, 'ok': bool(ok), 'detail': detail})

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

focused = (BASE / 'TEST_FOCUSED.log').read_text()
check('focused_suite_101_passed', '101 passed' in focused, focused.strip().splitlines()[-1])
full = (BASE / 'TEST_FULL_SUITE.log').read_text()
check('full_suite_3244_passed_5_skipped',
      '3244 passed, 5 skipped' in full,
      [line for line in full.splitlines() if 'passed' in line][-1])
check('full_suite_zero_swaps', '0  swaps' in full)

pre = json.loads((BASE / 'H082_PREFLIGHT.json').read_text())
check('h082_preflight_all_match', pre.get('all_match') is True,
      {row['name']: row['match'] for row in pre['files']})
check('h082_prereg_sidecar_match', pre.get('prereg_sidecar_match') is True)

selection = json.loads((BASE / 'legacy_selection' / 'LEGACY_SELECTION.json').read_text())
rows = selection['windows']
keys = [(r['floor'], r['end'], r['data_path']) for r in rows]
check('selection_has_358_windows_at_snapshot', len(rows) == 358, len(rows))
check('selection_schema_v5_empty_confirmed',
      all(r['receipt_schema_version'] <= 5 and r['next_offset_proof'] == 'empty_confirmed' for r in rows))
check('selection_keys_unique', len(keys) == len(set(keys)))
check('selection_hashes_are_sha256',
      all(isinstance(r['data_sha256'], str) and len(r['data_sha256']) == 64 for r in rows))

freeze = json.loads((BASE / 'CODE_FREEZE.json').read_text())
freeze_ok = {}
for name, item in freeze['files'].items():
    path = ROOT / item['path']
    freeze_ok[name] = path.is_file() and sha(path) == item['sha256']
check('code_freeze_matches', all(freeze_ok.values()), freeze_ok)

# Synthetic end-to-end: exact match builds; mismatch refuses.
with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    src = tmp / 'source'
    src.mkdir()
    (src / 'raw/activity').mkdir(parents=True)
    windows = []
    for name, floor, end in [('a', 100, 160), ('b', 200, 260)]:
        data = src / f'raw/activity/{name}.jsonl'
        data.write_text(json.dumps({'timestamp': end - 1, 'tx': name}) + '\n')
        receipt = {
            'schema_version': 5, 'next_offset_proof': 'empty_confirmed',
            'complete': True, 'published': True, 'cap_hit': False,
            'errors': [], 'cross_page_duplicate_count': 0,
            'floor': floor, 'end': end, 'row_count': 1,
            'data_sha256': sha(data), 'empty_confirmations': 3,
            'terminal_confirmations': 3, 'pages_requested': 30,
        }
        receipt_path = src / f'raw/activity/{name}.receipt.json'
        receipt_path.write_text(json.dumps(receipt))
        windows.append({
            'label': 'FORWARD', 'floor': floor, 'end': end,
            'data_path': f'raw/activity/{name}.jsonl',
            'receipt_path': f'raw/activity/{name}.receipt.json',
            'data_sha256': sha(data), 'row_count': 1, 'status': 'COMPLETE',
            'command': ['python3', 'fetch_activity_window.py', '--pages', '30'],
            'receipt': receipt,
        })
    (src / 'ACTIVITY_WINDOWS.jsonl').write_text(''.join(
        json.dumps(row) + '\n' for row in windows))
    (src / 'BOOK_SNAPSHOTS.jsonl').write_text('{"book": {}}\n')
    source_before = {p.relative_to(src): sha(p) for p in src.rglob('*') if p.is_file()}

    def fake_fetch(record, data_path, receipt_path):
        payload = (src / record['data_path']).read_bytes()
        data_path.parent.mkdir(parents=True, exist_ok=True)
        data_path.write_bytes(payload)
        receipt = dict(record['receipt'], schema_version=6,
                       next_offset_proof='cursor_exhausted',
                       terminal_confirmations=0, data_sha256=sha(data_path))
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt))
        return receipt

    out = tmp / 'revalidated'
    result = rw.run_revalidation(src, tmp / 'work', fetch_one=fake_fetch,
                                 build_artifact=out)
    source_after = {p.relative_to(src): sha(p) for p in src.rglob('*') if p.is_file()}
    check('synthetic_all_match', result['all_match'] is True, result['status_counts'])
    check('synthetic_source_untouched', source_before == source_after)
    updated = [json.loads(line) for line in (out / 'ACTIVITY_WINDOWS.jsonl').read_text().splitlines()]
    coverage = ev.validate_forward_coverage(updated, start_ts=100, required_end_ts=260)
    check('synthetic_derived_terminal_proof_complete',
          coverage['terminal_proof_status'] == 'COMPLETE'
          and coverage['legacy_empty_confirmed_windows'] == 0, coverage)

    def bad_fetch(record, data_path, receipt_path):
        receipt = fake_fetch(record, data_path, receipt_path)
        data_path.write_text(json.dumps({'timestamp': record['end'] - 1, 'tx': 'changed'}) + '\n')
        receipt['data_sha256'] = sha(data_path)
        receipt_path.write_text(json.dumps(receipt))
        return receipt

    refused = False
    try:
        rw.run_revalidation(src, tmp / 'work2', fetch_one=bad_fetch,
                            build_artifact=tmp / 'must_not_exist')
    except RuntimeError:
        refused = True
    check('synthetic_mismatch_refuses_artifact', refused and not (tmp / 'must_not_exist').exists())

summary = {
    'schema': 'poly_weather.stage_do_audit.v1',
    'checks': checks,
    'checks_passed': sum(row['ok'] for row in checks),
    'checks_total': len(checks),
    'all_pass': all(row['ok'] for row in checks),
    'pnl_used': False,
    'settlement_outcome_used': False,
    'orders_submitted': 0,
    'live_account_orders_signed': 0,
    'credentials_read': 0,
}
(BASE / 'AUDIT.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
print(json.dumps(summary, indent=2, sort_keys=True))
raise SystemExit(0 if summary['all_pass'] else 2)
