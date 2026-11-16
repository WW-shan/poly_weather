#!/usr/bin/env python3
"""Independent recomputation for the Stage DP conversion cost-basis artifact."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = next(parent for parent in BASE.parents if (parent / 'scripts').is_dir())
sys.path.insert(0, str(ROOT / 'scripts'))
import analyze_conversion_cost_basis as acb

CJ = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_behavior_replication_20261108T1224Z/artifacts/stage_cj_h041_h021_forward_inventory_20261115T1825Z'
checks = []
def check(name, ok, detail=None):
    checks.append({'name': name, 'ok': bool(ok), 'detail': detail})

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

summary = json.loads((BASE / 'analysis' / 'SUMMARY.json').read_text())
rows = [json.loads(line) for line in (BASE / 'analysis' / 'CONVERSION_COST_BASIS.jsonl').read_text().splitlines() if line.strip()]
recon = json.loads((BASE / 'analysis' / 'INVENTORY_RECONCILIATION.json').read_text())

check('conversion_rows_1021', len(rows) == 1021 and summary['conversions'] == 1021, len(rows))
check('all_conversions_complete', summary['data_incomplete_conversions'] == 0)
check('all_events_have_metadata', summary['events_without_metadata'] == 0)
check('inventory_matches_176', recon['matches'] == 176 and recon['mismatches'] == 0 and recon['missing_events'] == 0,
      {k: recon[k] for k in ('events', 'matches', 'mismatches', 'missing_events')})
check('no_pnl_or_settlement', summary['pnl_used'] is False and summary['settlement_outcome_used'] is False)

focused = (BASE / 'TEST_FOCUSED.log').read_text()
check('focused_4_passed', '4 passed' in focused, focused.strip().splitlines()[-1])
full = (BASE / 'TEST_FULL_SUITE.log').read_text()
check('full_suite_3248_passed_5_skipped', '3248 passed, 5 skipped' in full,
      [line for line in full.splitlines() if 'passed' in line][-1])
check('full_suite_zero_swaps', '0  swaps' in full)

freeze = json.loads((BASE / 'CODE_FREEZE.json').read_text())
freeze_ok = {}
for name, item in freeze['files'].items():
    path = ROOT / item['path']
    freeze_ok[name] = path.is_file() and sha(path) == item['sha256']
check('code_freeze_matches', all(freeze_ok.values()), freeze_ok)

with tempfile.TemporaryDirectory() as td:
    re_rows, re_events, re_summary, re_recon = acb.analyze(
        CJ / 'ACTIVITY_COHORT.jsonl', CJ / 'CONVERSIONS.jsonl',
        cohort_path=CJ / 'COHORT.jsonl', artifact=CJ,
        ledger_events_path=CJ / 'LEDGER_EVENTS.jsonl')
    numeric = ('conversions', 'complete_conversions', 'data_incomplete_conversions',
               'events', 'total_amount_shares', 'total_burned_no_cost_basis',
               'total_cash_returned', 'total_minted_yes_shares',
               'total_net_cost_basis', 'weighted_unit_cost_basis',
               'negative_net_cost_conversions', 'zero_minted_share_conversions')
    check('independent_recompute_matches',
          all(re_summary[k] == summary[k] for k in numeric),
          {k: [summary[k], re_summary[k]] for k in numeric if re_summary[k] != summary[k]})
    check('independent_inventory_matches',
          re_recon['matches'] == 176 and re_recon['mismatches'] == 0)

result = {
    'schema':'poly_weather.stage_dp_audit.v1',
    'checks':checks,
    'checks_passed':sum(row['ok'] for row in checks),
    'checks_total':len(checks),
    'all_pass':all(row['ok'] for row in checks),
    'pnl_used':False,'settlement_outcome_used':False,
    'orders_submitted':0,'live_account_orders_signed':0,'credentials_read':0,
}
(BASE / 'AUDIT.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
print(json.dumps(result, indent=2, sort_keys=True))
raise SystemExit(0 if result['all_pass'] else 2)
