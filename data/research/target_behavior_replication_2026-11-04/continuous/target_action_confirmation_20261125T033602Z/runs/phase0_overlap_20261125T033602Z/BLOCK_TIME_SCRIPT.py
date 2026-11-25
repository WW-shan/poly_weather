import json, time
from pathlib import Path
import requests

R = Path('data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase0_overlap_20261125T033602Z')
A = Path('data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/final_admission_ee9d_20261125T011701Z')
RPC = 'https://polygon-bor-rpc.publicnode.com'
PROXY = 'http://127.0.0.1:10808'
PROXIES = {'http': PROXY, 'https': PROXY}

u = json.load(open(A/'UNIVERSE_SNAPSHOT.json'))
conds = {str(x['conditionId']).lower() for x in u}
fills = [json.loads(x) for x in (R/'chain_lifecycle/fills.jsonl').read_text().splitlines() if x.strip()]
in_scope = [r for r in fills if str(r.get('condition') or '').lower() in conds]
blocks = sorted({int(r['block_number']) for r in in_scope})
block_times = {}

for start in range(0, len(blocks), 100):
    chunk = blocks[start:start+100]
    batch = [
        {'jsonrpc':'2.0','id':n,'method':'eth_getBlockByNumber','params':[hex(n),False]}
        for n in chunk
    ]
    last = None
    for attempt in range(5):
        try:
            p = requests.post(RPC, json=batch, proxies=PROXIES, timeout=45)
            p.raise_for_status()
            payload = p.json()
            if not isinstance(payload, list):
                raise RuntimeError(f'batch response is {type(payload).__name__}')
            got = {}
            for item in payload:
                if not isinstance(item, dict):
                    raise RuntimeError('batch item is not an object')
                if item.get('error'):
                    raise RuntimeError(str(item['error']))
                n = int(item['id'])
                result = item.get('result')
                if not isinstance(result, dict):
                    raise RuntimeError(f'block {n} result missing')
                ts = int(result['timestamp'], 16)
                got[n] = {
                    'timestamp': ts,
                    'timestamp_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(ts)),
                    'hash': result.get('hash'),
                }
            missing = sorted(set(chunk)-set(got))
            if missing:
                raise RuntimeError(f'missing blocks: {missing[:10]}')
            block_times.update(got)
            break
        except Exception as exc:
            last = exc
            time.sleep(min(8.0, 0.5*(2**attempt)))
    else:
        raise RuntimeError(f'block batch {start} failed: {last}')
    print(json.dumps({'completed':len(block_times),'total':len(blocks),'last':max(chunk)}), flush=True)

out = []
for row in fills:
    copy = dict(row)
    bt = block_times.get(int(row['block_number']))
    copy['block_time'] = bt['timestamp'] if bt else None
    copy['block_time_utc'] = bt['timestamp_utc'] if bt else None
    out.append(copy)
with (R/'FILLS_PIT.jsonl').open('w') as fh:
    for row in out:
        fh.write(json.dumps(row,sort_keys=True,separators=(',',':'))+'\n')
block_doc = {
    'schema':'polygon_block_time_cache_v1','rpc':RPC,'block_count':len(block_times),
    'blocks':{str(k):v for k,v in sorted(block_times.items())},
    'in_scope_fill_count':len(in_scope),
    'block_min':min(blocks),'block_max':max(blocks),
}
(R/'BLOCK_TIMES.json').write_text(json.dumps(block_doc,indent=2,sort_keys=True)+'\n')
print(json.dumps({'blocks':len(block_times),'fills':len(out),'in_scope_fills':len(in_scope),
                  'block_min':min(blocks),'block_max':max(blocks),
                  'time_min':min(x['timestamp'] for x in block_times.values()),
                  'time_max':max(x['timestamp'] for x in block_times.values())},indent=2))
