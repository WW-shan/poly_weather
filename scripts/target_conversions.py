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
import os, sys, json, subprocess, argparse, time, glob, hashlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from verify_merge_path import decode_calls
from eth_abi import decode as abi_decode

RPC = os.environ.get('POLYGON_RPC', 'https://polygon-bor-rpc.publicnode.com')
TARGET_ADAPTER = '0xada2005600dec949baf300f4c6120000bdb6eaab'
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
CACHE = 'data/target_events'


def _utc_now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _curl_args(proxy, timeout):
    args = ['curl', '-sS', '--max-time', str(timeout)]
    if proxy:
        args += ['--proxy', proxy]
    return args


def _normalise_event_metadata(slug, event):
    markets = event.get('markets') if isinstance(event, dict) else None
    if not isinstance(markets, list):
        markets = []
    out_markets = []
    for index, market in enumerate(markets):
        if not isinstance(market, dict):
            continue
        raw_index = market.get('idx', market.get('index', market.get('groupItemThreshold')))
        try:
            idx = int(raw_index)
        except (TypeError, ValueError):
            idx = index
        out_markets.append({
            'idx': idx,
            'title': (market.get('title') or market.get('groupItemTitle') or
                      market.get('question') or ''),
            'conditionId': str(market.get('conditionId') or market.get('condition_id') or '').lower(),
        })
    out_markets.sort(key=lambda row: row['idx'])
    return {
        'slug': slug,
        'title': event.get('title') if isinstance(event, dict) else None,
        'negRiskMarketID': str(event.get('negRiskMarketID') or event.get('neg_risk_market_id') or '').lower(),
        'endDate': event.get('endDate') if isinstance(event, dict) else None,
        'markets': out_markets,
    }


def load_event_metadata(paths):
    """Load local Gamma-shaped event metadata without network access.

    Accepts an ``events`` mapping, a slug-keyed mapping, or a list of event
    objects.  This is deliberately permissive about the outer container but
    strict about normalising market order to the event's explicit ``idx``.
    """
    out = {}
    for path in paths or []:
        path = str(path)
        if not os.path.exists(path):
            continue
        if path.endswith('.jsonl'):
            docs = []
            with open(path, encoding='utf-8') as handle:
                for line in handle:
                    try:
                        docs.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        else:
            try:
                docs = [json.load(open(path, encoding='utf-8'))]
            except (OSError, json.JSONDecodeError):
                continue
        for doc in docs:
            candidates = []
            if isinstance(doc, dict) and isinstance(doc.get('events'), dict):
                candidates = list(doc['events'].items())
            elif isinstance(doc, dict):
                if doc.get('slug') and isinstance(doc.get('markets'), list):
                    candidates = [(doc['slug'], doc)]
                else:
                    candidates = [(slug, event) for slug, event in doc.items()
                                  if isinstance(event, dict) and isinstance(event.get('markets'), list)]
            elif isinstance(doc, list):
                candidates = [(event.get('slug'), event) for event in doc
                              if isinstance(event, dict) and event.get('slug') and
                              isinstance(event.get('markets'), list)]
            for slug, event in candidates:
                if slug and isinstance(event, dict):
                    out[str(slug)] = _normalise_event_metadata(str(slug), event)
    return out


def parse_conversion_input(tx):
    """Decode one transaction object into convertPositions fields.

    Returns ``None`` when the transaction does not contain a valid
    ``convertPositions`` call.  Never infer a missing selector, market ID, bit
    set, or amount.
    """
    if not isinstance(tx, dict):
        return None
    raw_input = tx.get('input') or ''
    if not isinstance(raw_input, str) or not raw_input.startswith('0x'):
        return None
    try:
        calls = decode_calls(bytes.fromhex(raw_input[2:]), tx.get('to'))
    except Exception:
        return None
    matches = []
    for target, selector, payload in calls:
        if str(selector).lower() != '0xc64748c4':
            continue
        if str(target or '').lower() != TARGET_ADAPTER:
            continue
        try:
            market_id, index_set, amount = abi_decode(
                ['bytes32', 'uint256', 'uint256'], payload)
        except Exception:
            continue
        if not market_id or index_set <= 0 or amount <= 0:
            continue
        bits = [i for i in range(256) if index_set & (1 << i)]
        if len(bits) < 2:
            continue
        matches.append({
            'target': str(target or '').lower(),
            'selector': str(selector).lower(),
            'marketId': '0x' + market_id.hex(),
            'indexSet': int(index_set),
            'bits': bits,
            'popcount': len(bits),
            'amount': amount / 1e6,
            'cash': (len(bits) - 1) * amount / 1e6,
        })
    if len(matches) != 1:
        return None
    return matches[0]


def decode_conversion_rows(rows, txs, metas):
    decoded = []
    for row in rows:
        tx_hash = str(row.get('transactionHash') or '').lower()
        parsed = parse_conversion_input(txs.get(tx_hash))
        if not parsed:
            continue
        meta = metas.get(row.get('eventSlug')) or {}
        meta_market_id = str(meta.get('negRiskMarketID') or '').lower()
        if meta_market_id and parsed['marketId'].lower() != meta_market_id:
            # Bits are indices into one neg-risk market.  Mapping them onto a
            # different event's ladder would silently invent inventory and
            # labels, so leave the row undecoded and let callers fail closed.
            continue
        labels = {int(m['idx']): m['title'] for m in meta.get('markets', [])}
        decoded.append({
            'ts': row.get('timestamp'),
            'event': row.get('eventSlug'),
            'title': row.get('title'),
            'tx': tx_hash,
            'marketId': parsed['marketId'],
            'indexSet': parsed['indexSet'],
            'bits': parsed['bits'],
            'labels': [labels.get(i, f'#{i}') for i in parsed['bits']],
            'questionCount': len(labels) or None,
            'amount': parsed['amount'],
            'popcount': parsed['popcount'],
            'cash': parsed['cash'],
            'api_usdc': float(row.get('usdcSize') or 0),
            'conversionTarget': parsed['target'],
            'selector': parsed['selector'],
            'metadataComplete': bool(meta and meta.get('markets')),
            'labelsComplete': bool(meta and labels and
                                   all(not str(labels.get(i, '')).startswith('#')
                                       for i in parsed['bits'])),
        })
    return decoded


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
    out = _normalise_event_metadata(slug, e)
    with open(p, 'w', encoding='utf-8') as handle:
        json.dump(out, handle, ensure_ascii=False)
    return out


def batch_tx_inputs(hashes, chunk=40, rpc=None, proxy=None, retries=3, timeout=40):
    """Fetch transaction objects in JSON-RPC batches with retries.

    ``proxy=None`` preserves the historical ``PM_PROXY`` default.  Pass an
    empty string explicitly to disable the proxy.  The function returns only
    successful transaction objects; callers must compare the returned keys to
    the requested hashes and report missing entries.
    """
    rpc = rpc or RPC
    proxy = PROXY if proxy is None else proxy
    out = {}
    for offset in range(0, len(hashes), chunk):
        part = list(hashes[offset:offset + chunk])
        body = [{'jsonrpc': '2.0', 'id': i, 'method': 'eth_getTransactionByHash',
                 'params': [h]} for i, h in enumerate(part)]
        rows = []
        for attempt in range(max(1, retries)):
            args = _curl_args(proxy, timeout)
            args += ['-X', 'POST', '-H', 'Content-Type: application/json',
                     '--data', json.dumps(body), rpc]
            proc = subprocess.run(args, capture_output=True, text=True)
            try:
                rows = json.loads(proc.stdout)
            except Exception:
                rows = []
            if isinstance(rows, list) and rows:
                break
            if attempt + 1 < max(1, retries):
                time.sleep(min(8, 2 ** attempt))
        if not isinstance(rows, list):
            continue
        for row in rows:
            res = row.get('result') if isinstance(row, dict) else None
            if isinstance(res, dict) and res.get('hash'):
                out[str(res['hash']).lower()] = res
    return out


def capture_tx_inputs(hashes, raw_output=None, chunk=40, rpc=None, proxy=None,
                      retries=3, timeout=40):
    """Fetch and optionally persist raw transaction objects, resumably.

    Existing rows in ``raw_output`` are reused.  Newly fetched objects are
    appended immediately after each chunk with capture provenance, so an
    interrupted run does not require a second network capture for already
    persisted hashes.
    """
    wanted = sorted({str(h).lower() for h in hashes if h})
    txs = {}
    if raw_output and os.path.exists(raw_output):
        with open(raw_output, encoding='utf-8') as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict) and row.get('hash'):
                    txs[str(row['hash']).lower()] = row
    pending = [h for h in wanted if h not in txs]
    handle = None
    if raw_output:
        os.makedirs(os.path.dirname(raw_output) or '.', exist_ok=True)
        handle = open(raw_output, 'a', encoding='utf-8')
    try:
        for offset in range(0, len(pending), chunk):
            part = pending[offset:offset + chunk]
            fetched = batch_tx_inputs(part, chunk=chunk, rpc=rpc, proxy=proxy,
                                      retries=retries, timeout=timeout)
            if handle:
                for h in sorted(fetched):
                    row = dict(fetched[h])
                    row['_captured_at'] = _utc_now()
                    row['_rpc'] = rpc or RPC
                    handle.write(json.dumps(row, ensure_ascii=False) + '\n')
                handle.flush()
                os.fsync(handle.fileno())
            txs.update(fetched)
    finally:
        if handle:
            handle.close()
    return txs, [h for h in wanted if h not in txs]



def popcount(x):
    return bin(x).count('1')


def load_selected_conversion_rows(activity_paths=None, from_ts=None, to_ts=None,
                                  limit=None):
    """Load and filter CONVERSION rows from explicit activity paths or defaults."""
    if activity_paths is None:
        paths = sorted(set(
            glob.glob('data/activity_*.json')
            + glob.glob('data/win_*.json')
            + glob.glob('data/tr_*.json')
            + glob.glob('data/trades_probe.json')
            + glob.glob('data/activity_windows/*.jsonl')
        ))
    else:
        paths = []
        for raw in activity_paths:
            matches = sorted(glob.glob(str(raw)))
            if not matches and os.path.isfile(str(raw)):
                matches = [str(raw)]
            paths.extend(matches)
        paths = sorted(set(paths))
    rows = load_conversion_rows(paths)
    rows = filter_rows_by_ts(rows, from_ts, to_ts)
    if limit is not None:
        rows = rows[:int(limit)]
    return rows


def filter_rows_by_ts(rows, from_ts=None, to_ts=None):
    out = []
    for row in rows:
        try:
            ts = float(row.get('timestamp'))
        except (TypeError, ValueError):
            continue
        if from_ts is not None and ts < float(from_ts):
            continue
        if to_ts is not None and ts >= float(to_ts):
            continue
        out.append(row)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', '--cache-output', dest='json', default=None)
    ap.add_argument('--limit', type=int, default=None,
                    help='decode only the first N conversion rows (smoke tests)')
    ap.add_argument('--from-ts', type=float, default=None)
    ap.add_argument('--to-ts', type=float, default=None)
    ap.add_argument('--activity', action='append', default=None,
                    help='activity JSON/JSONL path or glob; repeatable')
    ap.add_argument('--rpc', default=None)
    ap.add_argument('--no-proxy', action='store_true')
    ap.add_argument('--raw-output', default=None,
                    help='append raw transaction objects to this JSONL file')
    ap.add_argument('--metadata', action='append', default=None,
                    help='local event metadata JSON/JSONL; repeatable')
    ap.add_argument('--no-fetch-metadata', action='store_true')
    ap.add_argument('--chunk', type=int, default=40)
    ap.add_argument('--retries', type=int, default=3)
    a = ap.parse_args()

    rows = load_selected_conversion_rows(
        activity_paths=a.activity,
        from_ts=a.from_ts,
        to_ts=a.to_ts,
        limit=a.limit,
    )
    if not rows:
        raise SystemExit('no CONVERSION rows selected')
    slugs = sorted({r['eventSlug'] for r in rows if r.get('eventSlug')})
    print(f'CONVERSION rows {len(rows)}  events {len(slugs)}  span '
          f'{time.strftime("%F %T", time.gmtime(rows[0]["timestamp"]))} -> '
          f'{time.strftime("%F %T", time.gmtime(rows[-1]["timestamp"]))} UTC')

    metadata_paths = a.metadata
    if metadata_paths is None:
        metadata_paths = ['data/research/end_horizon/weather_event_members_1014_1022.json']
        metadata_paths += sorted(glob.glob('data/target_events/*.json'))
    metas = load_event_metadata(metadata_paths)
    missing_meta = [slug for slug in slugs if slug not in metas]
    if missing_meta and not a.no_fetch_metadata:
        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = {ex.submit(event_meta, s): s for s in missing_meta}
            for f in as_completed(futs):
                s = futs[f]
                try:
                    m = f.result()
                except Exception:
                    m = None
                if m:
                    metas[s] = m
    missing_meta = [slug for slug in slugs if slug not in metas]
    print(f'event metadata local/fetched: {len(metas)}/{len(slugs)}; '
          f'missing={len(missing_meta)}')

    hashes = [str(r['transactionHash']).lower() for r in rows if r.get('transactionHash')]
    txs, missing_tx = capture_tx_inputs(
        hashes,
        raw_output=a.raw_output,
        chunk=a.chunk,
        rpc=a.rpc,
        proxy='' if a.no_proxy else None,
        retries=a.retries,
    )
    print(f'tx inputs available: {len(txs)}/{len(set(hashes))}; missing={len(missing_tx)}')

    decoded = decode_conversion_rows(rows, txs, metas)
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

    if missing_tx:
        print('\nmissing transaction hashes:')
        for h in missing_tx[:50]:
            print(' ', h)
        if len(missing_tx) > 50:
            print(f'  ... {len(missing_tx)-50} more')
    if missing_meta:
        print('\nmissing event metadata:')
        for slug in missing_meta[:50]:
            print(' ', slug)
        if len(missing_meta) > 50:
            print(f'  ... {len(missing_meta)-50} more')

    if a.json:
        os.makedirs(os.path.dirname(a.json) or '.', exist_ok=True)
        with open(a.json, 'w', encoding='utf-8') as handle:
            json.dump(decoded, handle, ensure_ascii=False, indent=1)
        print('\nwrote', a.json)


if __name__ == '__main__':
    main()
