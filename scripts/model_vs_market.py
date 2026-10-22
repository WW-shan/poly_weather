#!/usr/bin/env python3
"""Local model-vs-market scorecard using settled_cache + tape (no network).

At a fixed lead before close, compare our p_yes (pyes_ledger) with the market
yes mid: Brier, log-loss, and a taker value-bet P&L held to settlement.
Run: python3 scripts/model_vs_market.py --lead 6
"""
import json, os, sys, bisect, math, argparse, collections, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

def epoch(s):
    return datetime.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(
        tzinfo=datetime.timezone.utc).timestamp()

def load_end():
    m = {}
    for line in open('data/tape/universe_hist.jsonl'):
        try: d = json.loads(line)
        except Exception: continue
        for r in d.get('rows', []):
            if r.get('conditionId') and r.get('end'):
                try: m[r['conditionId']] = epoch(r['end'])
                except Exception: pass
    return m

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lead', type=float, default=6.0)
    ap.add_argument('--tol', type=float, default=0.75)
    a = ap.parse_args()
    end = load_end()
    settled = json.load(open('data/settled_cache.json'))
    out = {c: ('yes' if v.get('yes') else 'no') for c, v in settled.items()}

    # p_yes nearest target per condition
    pt = {}
    n = 0
    with open('data/weather/pyes_ledger.jsonl') as fh:
        for line in fh:
            n += 1
            try: e = json.loads(line)
            except Exception: continue
            c = e.get('cond'); ts = e.get('ts'); p = e.get('p')
            if c not in end or c not in out or ts is None or p is None: continue
            target = end[c] - a.lead*3600
            d = abs(ts - target)
            if d > a.tol*3600: continue
            old = pt.get(c)
            if old is None or d < old[0]: pt[c] = (d, float(p), ts)
    print(f'ledger lines={n:,} matched p_yes={len(pt):,}')

    bt = {}
    with open('data/tape/books.jsonl') as fh:
        for line in fh:
            try: b = json.loads(line)
            except Exception: continue
            c = b.get('cond')
            if c not in pt: continue
            ts = b.get('ts'); target = end[c] - a.lead*3600
            d = abs(ts - target)
            if d > a.tol*3600: continue
            try: mid = (float(b['yes_bid']) + float(b['yes_ask']))/2
            except Exception: continue
            old = bt.get(c)
            if old is None or d < old[0]: bt[c] = (d, mid, float(b['yes_ask']), float(b['no_ask']), ts)
    print(f'matched books={len(bt):,}')
    cs = sorted(set(pt) & set(bt))
    print(f'paired sample={len(cs):,}')
    if not cs: return
    def score(p, y): return (p-y)**2
    bp = sum(score(pt[c][1], 1 if out[c]=='yes' else 0) for c in cs)/len(cs)
    bm = sum(score(bt[c][1], 1 if out[c]=='yes' else 0) for c in cs)/len(cs)
    print(f'Brier model={bp:.5f} market={bm:.5f} diff={bp-bm:+.5f} (negative = model better)')
    # calibration
    cal = collections.defaultdict(lambda: [0,0.0,0.0])
    for c in cs:
        p = pt[c][1]; k = min(int(p*10),9)
        cal[k][0]+=1; cal[k][1]+=p; cal[k][2]+= (1 if out[c]=='yes' else 0)
    print('model calibration:')
    for k in sorted(cal):
        n_,sp,sy=cal[k]; print(f'  p {k/10:.1f}-{k/10+0.1:.1f} n={n_:5d} mean_p={sp/n_:.3f} win={sy/n_:.3f}')
    # value bets: model vs mid, taker at ask, held to settle
    print('\nvalue-bet taker P&L (hold to settlement):')
    for thr in (0.02,0.05,0.10):
        pnl=0.0; sh=0; wins=0
        for c in cs:
            p=pt[c][1]; mid=bt[c][1]; ya=bt[c][2]; na=bt[c][3]
            if p-mid>thr and 0.01<ya<0.99:
                win=1.0 if out[c]=='yes' else 0.0; pnl+=win-ya; sh+=1; wins+=win
            elif mid-p>thr and 0.01<na<0.99:
                win=1.0 if out[c]=='no' else 0.0; pnl+=win-na; sh+=1; wins+=win
        if sh: print(f'  thr={thr:.2f} bets={sh:5d} win={wins/sh:5.1%} pnl/sh={pnl/sh*100:+6.2f}c total=${pnl:7.1f}')

if __name__=='__main__': main()
