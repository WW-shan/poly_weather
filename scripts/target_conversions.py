#!/usr/bin/env python3
"""Decode every CONVERSION of the reference address into event-level detail.

The data-api CONVERSION row gives only an eventSlug and a notional amount.  The
actual on-chain call is:

    NegRiskCtfCollateralAdapter.convertPositions(
        marketId = event.negRiskMarketID,
        indexSet = bitmask of question indices whose NO tokens are burned,
        amount   = shares of each selected NO)

It returns:
    * (popcount(indexSet)-1) * amount USDC (wrapped to pUSD), and
    * amount YES in every *unselected* outcome.

The API's usdcSize is NOT the cash proceeds when popcount>2 (it reports one
unit of amount), so cash-flow studies that sum usdcSize undercount.  This tool
reconstructs the true cash and maps bit indices to the event's bucket labels.

Usage:
  python3 scripts/target_conversions.py [--json /tmp/conversions.json]
"""
import os, sys, json, subprocess, argparse, time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from verify_merge_path import decode_calls
from eth_abi import decode as abi_decode

RPC = os.environ.get('POLYGON_RPC', 'https://polygon-bor-rpc.publicnode.com')
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
CACHE = 'data/target_events'


def curl_json(url, timeout=30):
    r = subprocess.run(['curl', '-sL', '--max-time', str(timeout), '--proxy', PROXY, url],
                       capture_output=True, text=True)
    return json.loads(r.stdout)


def _iter_records(path):
    text = str(path)
    if text.endswith('.jsonl'):
        with open(path, encoding='utf-8') as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    yield row
        return
    with open(path, encoding='utf-8') as handle:
        doc = json.load(handle)
    if isinstance(doc, list):
        rows = doc
    elif isinstance(doc, dict) and isinstance(doc.get('data'), list):
        rows = doc['data']
    else:
        rows = []
    for row in rows:
        if isinstance(row, dict):
            yield row


def load_conversion_rows(paths):
    """Load CONVERSION rows from activity JSON and activity-window JSONL.

    The original decoder used ``load_all()`` and silently omitted
    ``data/activity_windows/*.jsonl``, missing most later conversions.  Merge
    both sources and de-duplicate overlapping windows before decoding.
    """
    records = {}
    for path in paths:
        if not os.path.exists(path):
            continue
        for row in _iter_records(path):
            if str(row.get('type') or '').upper() != 'CONVERSION':
                continue
            key = (
                str(row.get('transactionHash') or '').lower(),
                row.get('timestamp'),
                str(row.get('conditionId') or '').lower(),
                row.get('eventSlug'),
                row.get('size'),
                row.get('usdcSize'),
            )
            records[key] = row
    return sorted(records.values(), key=lambda row: (
        float(row.get('timestamp') or 0),
        str(row.get('transactionHash') or ''),
    ))


def event_meta(slug):
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, slug + '.json')
    if os.path.exists(p) and os.path.getsize(p) > 100:
        return json.load(open(p))
    url = 'https://gamma-api.polymarket.com/events?slug=' + slug
    d = curl_json(url)
    if not isinstance(d, list) or not d:
        return None
    e = d[0]
    out = {
        'slug': slug,
        'title': e.get('title'),
        'negRiskMarketID': (e.get('negRiskMarketID') or '').lower(),
        'endDate': e.get('endDate'),
        'markets': [{'idx': i, 'title': m.get('groupItemTitle'),
                     'conditionId': (m.get('conditionId') or '').lower()}
                    for i, m in enumerate(e.get('markets') or [])],
    }
    json.dump(out, open(p, 'w'), ensure_ascii=False)
    return out


def batch_tx_inputs(hashes, chunk=40):
    out = {}
    for i in range(0, len(hashes), chunk):
        part = hashes[i:i + chunk]
        body = [{'jsonrpc': '2.0', 'id': j, 'method': 'eth_getTransactionByHash',
                 'params': [h]} for j, h in enumerate(part)]
        r = subprocess.run(['curl', '-s', '--max-time', '40', '-X', 'POST',
                            '-H', 'Content-Type: application/json',
                            '--data', json.dumps(body), '--proxy', PROXY, RPC],
                           capture_output=True, text=True)
        try:
            rows = json.loads(r.stdout)
        except Exception:
            rows = []
        for row in rows:
            res = row.get('result') or {}
            if res.get('hash'):
                out[res['hash'].lower()] = res
    return out


def popcount(x):
    return bin(x).count('1')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', default=None)
    ap.add_argument('--limit', type=int, default=None,
                    help='decode only the first N conversion rows (smoke tests)')
    a = ap.parse_args()

    paths = sorted(set(
        glob.glob('data/activity_*.json')
        + glob.glob('data/win_*.json')
        + glob.glob('data/tr_*.json')
        + glob.glob('data/trades_probe.json')
        + glob.glob('data/activity_windows/*.jsonl')
    ))
    rows = load_conversion_rows(paths)
    if a.limit is not None:
        rows = rows[:a.limit]
    slugs = sorted({r['eventSlug'] for r in rows if r.get('eventSlug')})
    print(f'CONVERSION rows {len(rows)}  events {len(slugs)}  span '
          f'{time.strftime("%F %T", time.gmtime(rows[0]["timestamp"]))} -> '
          f'{time.strftime("%F %T", time.gmtime(rows[-1]["timestamp"]))} UTC')

    metas = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(event_meta, s): s for s in slugs}
        for f in as_completed(futs):
            s = futs[f]
            try:
                m = f.result()
            except Exception:
                m = None
            if m:
                metas[s] = m
    print(f'event metadata cached: {len(metas)}/{len(slugs)}')

    txs = batch_tx_inputs([r['transactionHash'] for r in rows])
    print(f'tx inputs fetched: {len(txs)}/{len(rows)}')

    decoded = []
    for r in rows:
        tr = txs.get(r['transactionHash'].lower())
        if not tr:
            continue
        try:
            calls = decode_calls(bytes.fromhex((tr.get('input') or '0x')[2:]), tr.get('to'))
        except Exception:
            continue
        conv = None
        for target, sel, payload in calls:
            if sel == '0xc64748c4':
                mid, idxset, amount = abi_decode(['bytes32', 'uint256', 'uint256'], payload)
                conv = (target, '0x' + mid.hex(), idxset, amount / 1e6)
                break
        if not conv:
            continue
        target, mid, idxset, amount = conv
        meta = metas.get(r['eventSlug']) or {}
        labels = {m['idx']: m['title'] for m in meta.get('markets', [])}
        bits = [i for i in range(256) if idxset & (1 << i)]
        k = len(bits)
        cash = max(0, k - 1) * amount
        decoded.append(dict(
            ts=r['timestamp'], event=r['eventSlug'], title=r.get('title'),
            tx=r['transactionHash'], marketId=mid, indexSet=idxset,
            bits=bits, labels=[labels.get(i, f'#{i}') for i in bits],
            questionCount=len(labels) or None, amount=amount,
            popcount=k, cash=cash, api_usdc=float(r.get('usdcSize') or 0),
        ))

    print(f'decoded {len(decoded)}/{len(rows)}')
    print('\n== popcount / true cash ==')
    pc = Counter(d['popcount'] for d in decoded)
    for k in sorted(pc):
        sub = [d for d in decoded if d['popcount'] == k]
        print(f'  popcount {k}: n={pc[k]:4d}  amount={sum(d["amount"] for d in sub):9.2f}  '
              f'true cash={sum(d["cash"] for d in sub):9.2f}  '
              f'api usdc={sum(d["api_usdc"] for d in sub):9.2f}')
    print(f'  TOTAL true cash ${sum(d["cash"] for d in decoded):,.2f}  '
          f'api usdc ${sum(d["api_usdc"] for d in decoded):,.2f}  '
          f'understated ${sum(d["cash"]-d["api_usdc"] for d in decoded):,.2f}')

    print('\n== converted bucket positions (how often each question index is in indexSet) ==')
    idx_ct = Counter(i for d in decoded for i in d['bits'])
    for i, n in idx_ct.most_common():
        # label from the most common event's mapping for readability
        lab = Counter(tuple(d['labels'][j] for j in range(len(d['bits'])) if d['bits'][j] == i)
                      for d in decoded if i in d['bits']).most_common(1)
        print(f'  index {i:2d}: {n:4d} conversions   e.g. {lab[0][0] if lab else ""}')

    print('\n== indexSet shapes ==')
    shapes = Counter(tuple(d['bits']) for d in decoded)
    for bits, n in shapes.most_common(20):
        print(f'  {bits}: {n}')

    print('\n== top events by true conversion cash ==')
    ev = defaultdict(lambda: dict(n=0, cash=0.0, amount=0.0, idx=Counter()))
    for d in decoded:
        x = ev[d['event']]
        x['n'] += 1; x['cash'] += d['cash']; x['amount'] += d['amount']
        x['idx'].update(d['bits'])
    for s, x in sorted(ev.items(), key=lambda kv: -kv[1]['cash'])[:20]:
        print(f'  {x["cash"]:8.2f}  n={x["n"]:2d} amt={x["amount"]:7.2f}  {s}  idx={dict(x["idx"])}')

    print('\n== per-conversion detail (first 25) ==')
    for d in decoded[:25]:
        print(f'  {time.strftime("%m-%d %H:%M", time.gmtime(d["ts"]))}  '
              f'${d["cash"]:6.2f} amt={d["amount"]:6.2f} k={d["popcount"]} '
              f'bits={d["bits"]} labels={d["labels"]}  {d["event"]}')

    if a.json:
        json.dump(decoded, open(a.json, 'w'), ensure_ascii=False, indent=1)
        print('\nwrote', a.json)


if __name__ == '__main__':
    main()
