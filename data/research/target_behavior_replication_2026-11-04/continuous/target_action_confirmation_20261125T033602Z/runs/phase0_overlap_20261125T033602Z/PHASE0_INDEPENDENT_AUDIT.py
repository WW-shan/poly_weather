import hashlib, json
from collections import defaultdict
from pathlib import Path

R=Path('data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase0_overlap_20261125T033602Z')
A=Path('data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z')
START=1795558567.799967; STOP=1795569360.3717859

def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def ev(r): return str(r.get('eventSlug') or r.get('event') or r.get('slug') or r.get('title') or '')
def key(r, chain=False):
 try:
  if chain: return (str(r.get('tx') or '').lower(),str(r.get('condition') or '').lower(),str(r.get('side') or '').lower(),round(float(r.get('activity_price')),8),round(float(r.get('target_size')),6),int(float(r.get('activity_ts'))))
  return (str(r.get('transactionHash') or '').lower(),str(r.get('conditionId') or '').lower(),str(r.get('side') or '').lower(),round(float(r.get('price')),8),round(float(r.get('size')),6),int(float(r.get('timestamp'))))
 except Exception: return None

u=json.load(open(A/'UNIVERSE_SNAPSHOT.json'))
urows=u.get('rows') if isinstance(u,dict) else u
conds={str(x['conditionId']).lower() for x in urows if isinstance(x,dict)}
act=[json.loads(x) for x in (R/'TARGET_ACTIVITY.jsonl').read_text().splitlines() if x.strip()]
fills=[json.loads(x) for x in (R/'FILLS_PIT.jsonl').read_text().splitlines() if x.strip()]
orders=[json.loads(x) for x in (R/'chain_lifecycle/orders.jsonl').read_text().splitlines() if x.strip()]
act_scope=[x for x in act if str(x.get('conditionId') or '').lower() in conds]
act_trades=[x for x in act_scope if str(x.get('type') or '').upper()=='TRADE']
act_keys={key(x) for x in act_trades}-{None}
fill_scope=[x for x in fills if str(x.get('condition') or '').lower() in conds]
fill_keys={key(x,True) for x in fill_scope}-{None}
act_tx={str(x.get('transactionHash') or '').lower() for x in act_trades if x.get('transactionHash')}
fill_tx={str(x.get('tx') or '').lower() for x in fill_scope if x.get('tx')}
target_fills=[x for x in fill_scope if x.get('target_order') is True]
counter_fills=[x for x in fill_scope if x.get('target_order') is not True]
orders_scope=[x for x in orders if str(x.get('condition') or '').lower() in conds]
# independent event eligibility
events=defaultdict(lambda:{'trade_rows':0,'trade_matches':0,'target_fills':0})
for x in act_scope:
    events[ev(x)]
for x in act_trades:
 b=events[ev(x)]; b['trade_rows']+=1
for x in target_fills:
 events[ev(x)]['target_fills']+=1
for x in act_trades:
 k=key(x); events[ev(x)]['trade_matches'] += int(k in fill_keys)
eligible=[e for e,b in events.items() if b['trade_rows']>0 and b['trade_matches']==b['trade_rows'] and b['target_fills']>0]
claimed=json.loads((R/'PHASE0_RESULT.json').read_text())
checks={
 'claimed_status_pass_overlap': claimed.get('status')=='PASS_OVERLAP',
 'activity_complete': json.loads((R/'TARGET_ACTIVITY_RECEIPT.json').read_text()).get('complete') is True,
 'activity_rows_1062': len(act)==1062,
 'activity_trade_rows_741': sum(1 for x in act if str(x.get('type') or '').upper()=='TRADE')==741,
 'in_scope_activity_684': len(act_scope)==684,
 'in_scope_trades_498': len(act_trades)==498,
 'all_in_scope_activity_trades_match_fills': act_keys <= fill_keys,
 'all_in_scope_fills_have_activity_key': fill_keys <= act_keys,
 'in_scope_fills_528': len(fill_scope)==528,
 'target_order_fills_498': len(target_fills)==498,
 'counterparty_taker_fills_30': len(counter_fills)==30,
 'target_orders_488': len(orders_scope)==488,
 'conditions_116': len({str(x.get('condition') or '').lower() for x in fill_scope})==116,
 'tokens_150': len({str(x.get('token') or '') for x in fill_scope})==150,
 'all_fill_tx_in_activity_tx': fill_tx <= act_tx,
 'all_in_scope_fill_block_times_present': all(x.get('block_time') is not None for x in fill_scope),
 'all_in_scope_fill_times_in_window': all(START <= float(x['block_time']) <= STOP for x in fill_scope),
 'no_sells': all(str(x.get('side') or '').lower()=='buy' for x in fill_scope),
 'event_count_54': len(events)==54,
 'phase1_eligible_events_47': len(eligible)==47,
 'claimed_hash_matches': claimed.get('inputs',{}).get('activity_sha256')==sha(R/'TARGET_ACTIVITY.jsonl') and claimed.get('inputs',{}).get('fills_pit_sha256')==sha(R/'FILLS_PIT.jsonl'),
 'inventory_not_claimed': claimed.get('reconciliation',{}).get('inventory_complete_events') is None,
 'inventory_status_explicit': claimed.get('reconciliation',{}).get('inventory_status')=='NOT_EVALUATED_PHASE1_REQUIRES_FULL_EVENT_LIFECYCLE',
}
status='PASS' if all(checks.values()) else 'FAIL'
out={
 'schema':'target_ee9d_phase0_independent_audit_v1','status':status,
 'source':str(R/'PHASE0_RESULT.json'),'source_sha256':sha(R/'PHASE0_RESULT.json'),
 'checks':checks,'failed_checks':sorted(k for k,v in checks.items() if not v),
 'recomputed':{'activity_rows':len(act),'activity_trade_rows':741,'in_scope_activity_rows':len(act_scope),'in_scope_trade_rows':len(act_trades),'fills_in_scope':len(fill_scope),'target_order_fills':len(target_fills),'counterparty_taker_fills':len(counter_fills),'target_orders':len(orders_scope),'events':len(events),'phase1_eligible_events':len(eligible),'conditions':len({str(x.get('condition') or '').lower() for x in fill_scope}),'tokens':len({str(x.get('token') or '') for x in fill_scope}),'fill_shares':sum(float(x.get('fill_shares') or 0) for x in fill_scope),'fee_raw_units':sum(int(x.get('fee') or 0) for x in fill_scope),'block_time_min':min(x['block_time'] for x in fill_scope),'block_time_max':max(x['block_time'] for x in fill_scope)},
 'limitations':['Inventory completeness is not claimed in Phase 0.','Independent audit checks overlap and reconciliation only.','No PnL or execution is evaluated.'],
}
(R/'PHASE0_INDEPENDENT_AUDIT.json').write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
print(json.dumps({'status':status,'failed_checks':out['failed_checks'],'recomputed':out['recomputed']},indent=2,sort_keys=True))
raise SystemExit(0 if status=='PASS' else 1)
