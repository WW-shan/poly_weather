#!/usr/bin/env python3
"""Validate durable continuous-research records without mutating them."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

SPECS = {
    'HYPOTHESES.tsv': ['ID','Layer','Mechanism','Prediction if true','Falsifier','Cheapest test','Status'],
    'TRIALS.tsv': ['ID','Parent','Hypothesis','Data slice','Command/config','Metric','Guard','Result','Verdict','Evidence'],
    'PARAMETER_EFFECTS.tsv': ['Parameter/decision','Tested range','Measured effect','Applicable slice','Interaction/limit','Confidence','Evidence'],
}
REQUIRED = ['MISSION.md','STATE.json','LEDGER.jsonl','HYPOTHESES.tsv','TRIALS.tsv','PARAMETER_EFFECTS.tsv','FINDINGS.md','NEXT_ACTION.md','HANDOFF.md']

def validate(root: Path) -> dict:
    errors=[]
    for name in REQUIRED:
        if not (root/name).is_file(): errors.append(f'missing {name}')
    state={}
    try:
        state=json.loads((root/'STATE.json').read_text())
        if state.get('schema')!='target_research_state_v1': errors.append('bad STATE schema')
        if not isinstance(state.get('cycle'),int): errors.append('STATE cycle is not int')
        if state.get('status') not in {'RUNNING','COMPLETE','BLOCKED','PAUSED'}: errors.append('bad STATE status')
    except Exception as exc:
        errors.append(f'STATE parse: {type(exc).__name__}: {exc}')
    counts={}
    for name,header in SPECS.items():
        try:
            lines=(root/name).read_text().rstrip('\n').splitlines()
        except FileNotFoundError:
            continue
        if not lines or lines[0].split('\t')!=header:
            errors.append(f'{name}: header mismatch')
            continue
        ids=set()
        for lineno,line in enumerate(lines[1:],2):
            cols=line.split('\t')
            if len(cols)!=len(header): errors.append(f'{name}:{lineno}: {len(cols)} columns, expected {len(header)}')
            if not cols[0]: errors.append(f'{name}:{lineno}: blank ID')
            if cols[0] in ids: errors.append(f'{name}:{lineno}: duplicate ID {cols[0]}')
            ids.add(cols[0])
        counts[name]=len(lines)-1
    try:
        ledger=[]
        for lineno,line in enumerate((root/'LEDGER.jsonl').read_text().splitlines(),1):
            if not line.strip(): errors.append(f'LEDGER:{lineno}: blank line'); continue
            row=json.loads(line)
            if 'event' not in row: errors.append(f'LEDGER:{lineno}: missing event')
            if 'ts' not in row: errors.append(f'LEDGER:{lineno}: missing ts')
            ledger.append(row)
    except Exception as exc:
        errors.append(f'LEDGER parse: {type(exc).__name__}: {exc}')
        ledger=[]
    return {'ok':not errors,'errors':errors,'cycle':state.get('cycle'),'counts':counts,'ledger_events':len(ledger),'mission_id':state.get('mission_id'),'goal_id':state.get('goal_id')}

def main() -> None:
    p=argparse.ArgumentParser(); p.add_argument('--root',default=str(Path(__file__).resolve().parent)); args=p.parse_args()
    result=validate(Path(args.root)); print(json.dumps(result,indent=2,sort_keys=True))
    if not result['ok']: raise SystemExit(1)

if __name__=='__main__': main()
