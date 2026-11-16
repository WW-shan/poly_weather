#!/usr/bin/env python3
import hashlib, json
from pathlib import Path
BASE=Path(__file__).resolve().parent
checks=[]
def check(name,ok,detail=None): checks.append({'name':name,'ok':bool(ok),'detail':detail})
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
pre=json.loads((BASE/'PREFLIGHT_ORIGINAL_H073.json').read_text())
failed={r['name'] for r in pre['checks'] if not r['ok']}
check('current_h073_ready_false',pre['ready'] is False)
check('preflight_9_of_12',pre['checks_passed']==9 and pre['checks_total']==12)
check('expected_failed_checks',failed=={
 'forward_coverage_complete','forward_terminal_proof_complete','lookback_terminal_proof_complete'},sorted(failed))
check('no_activity_rows_read',pre['reads_activity_rows'] is False)
focused=(BASE/'TEST_FOCUSED.log').read_text()
check('focused_3_passed','3 passed' in focused,focused.strip().splitlines()[-1])
full=(BASE/'TEST_FULL_SUITE.log').read_text()
check('full_3251_passed_5_skipped','3251 passed, 5 skipped' in full,
      [l for l in full.splitlines() if 'passed' in l][-1])
check('full_zero_swaps','0  swaps' in full)
freeze=json.loads((BASE/'CODE_FREEZE.json').read_text())
ok=True; detail={}
for name,item in freeze['files'].items():
    p=Path(item['path']); m=p.is_file() and sha(p)==item['sha256']; ok=ok and m; detail[name]=m
check('code_freeze_matches',ok,detail)
out={'schema':'poly_weather.stage_dq_audit.v1','checks':checks,
 'checks_passed':sum(r['ok'] for r in checks),'checks_total':len(checks),
 'all_pass':all(r['ok'] for r in checks),'pnl_used':False,
 'settlement_outcome_used':False,'orders_submitted':0,
 'live_account_orders_signed':0,'credentials_read':0}
(BASE/'AUDIT.json').write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
print(json.dumps(out,indent=2,sort_keys=True))
raise SystemExit(0 if out['all_pass'] else 2)
