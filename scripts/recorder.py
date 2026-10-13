#!/usr/bin/env python3
"""Live tape recorder for the weather-market universe.

Records, on a loop:
  * the CLOB order book (both legs of every target bucket)   every `--book-every` s
  * the global trade tape, filtered to target markets        every `--trade-every` s

Output:
  data/tape/books.jsonl    one line per bucket per book snapshot
  data/tape/trades.jsonl   one line per executed trade in a target market
  data/tape/universe.json  the token universe being tracked

This is the raw material for measuring the maker fill rate `r`, the one
parameter the P&L model is most sensitive to.
"""
import sys, os, json, time, argparse, signal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import fetch
from scan import get_events, books, best

CLOB = "https://clob.polymarket.com"
DATA = "https://data-api.polymarket.com"
STOP = False
signal.signal(signal.SIGINT, lambda *a: globals().__setitem__('STOP', True))

def universe(min_vol=50.0, max_spread=0.20):
    evs = get_events()
    rows = []
    for e in evs:
        for m in e.get('markets', []):
            if not m.get('active') or m.get('closed'): continue
            if (m.get('volume24hr') or 0) < min_vol: continue
            tids = m.get('clobTokenIds')
            if not tids: continue
            try: tids = json.loads(tids) if isinstance(tids, str) else tids
            except Exception: continue
            if len(tids) != 2: continue
            rows.append(dict(event=e['slug'], bucket=m.get('groupItemTitle') or m['slug'],
                             slug=m['slug'], conditionId=m.get('conditionId'),
                             yes=tids[0], no=tids[1],
                             vol24=m.get('volume24hr') or 0, end=m.get('endDate')))
    return rows

def snap_books(uni, fh):
    toks = [t for r in uni for t in (r['yes'], r['no'])]
    bk = books(toks)
    ts = int(time.time()); n = 0
    for r in uni:
        by, bn = bk.get(r['yes']), bk.get(r['no'])
        if not by or not bn: continue
        yb, ybz = best(by['bids'], 'bid'); ya, yaz = best(by['asks'], 'ask')
        nb, nbz = best(bn['bids'], 'bid'); na, naz = best(bn['asks'], 'ask')
        if None in (yb, ya, nb, na): continue
        fh.write(json.dumps(dict(ts=ts, cond=r['conditionId'], slug=r['slug'],
            yes_bid=yb, yes_ask=ya, no_bid=nb, no_ask=na,
            yes_bid_sz=ybz, no_bid_sz=nbz, yes_ask_sz=yaz, no_ask_sz=naz)) + '\n')
        n += 1
    fh.flush()
    return n

def poll_trades(uni, fh, state, max_pages=8, window=1800):
    """Record every trade in our markets from the newest pages of the global tape.

    The feed is newest-first but NOT strictly ordered and lags a few minutes,
    so we do not use a cursor: we re-scan a time window and de-duplicate.
    """
    mkt = {r['conditionId']: r for r in uni}
    seen = state.setdefault('seen', set())
    now = int(time.time())
    added = 0
    for page in range(max_pages):
        d = fetch(f"{DATA}/trades?limit=500&offset={page*500}", force=True)
        if not d: break
        for t in d:
            if now - t['timestamp'] > window: continue
            cid = t.get('conditionId')
            if cid not in mkt: continue
            k = (t['timestamp'], cid, t.get('asset'), t['price'], t['size'], t['side'])
            if k in seen: continue
            seen.add(k)
            fh.write(json.dumps(dict(ts=t['timestamp'], cond=cid, price=t['price'],
                size=t['size'], side=t['side'], asset=t['asset'],
                wallet=t['proxyWallet'], bucket=mkt[cid]['bucket'])) + chr(10))
            added += 1
        if len(d) < 500: break
    fh.flush()
    return added

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=30)
    ap.add_argument('--book-every', type=int, default=60)
    ap.add_argument('--trade-every', type=int, default=15)
    a = ap.parse_args()
    uni = universe()
    json.dump(uni, open('data/tape/universe.json', 'w'))
    print(f"universe: {len(uni)} buckets", flush=True)
    bf = open('data/tape/books.jsonl', 'a')
    tf = open('data/tape/trades.jsonl', 'a')
    state = {'seen': set()}
    t_end = time.time() + a.minutes*60
    last_book = 0.0; last_trade = 0.0
    while time.time() < t_end and not STOP:
        now = time.time()
        if now - last_trade >= a.trade_every:
            try:
                n = poll_trades(uni, tf, state)
                print(f"[{time.strftime('%H:%M:%S')}] trades +{n}", flush=True)
            except Exception as e: print("trade err", e, flush=True)
            last_trade = now
        if now - last_book >= a.book_every:
            try:
                n = snap_books(uni, bf)
                print(f"[{time.strftime('%H:%M:%S')}] books {n} buckets", flush=True)
            except Exception as e: print("book err", e, flush=True)
            last_book = time.time()
        time.sleep(2)
    bf.close(); tf.close()
    print("done", flush=True)

if __name__ == '__main__':
    main()
