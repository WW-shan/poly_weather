#!/usr/bin/env python3
"""Decisive test: does OUR live weather model beat the MARKET price?

The strategy is market-making, so it does not NEED an edge over the market -- but
if the model IS better, a value gate (buy only legs priced below fair value)
would raise per-fill EV.  This tool answers that question with data instead of
opinion, by scoring, on RESOLVED markets, at matched times:

    Brier(our p_yes)   vs   Brier(market yes mid)

Inputs:
  data/weather/pyes_ledger.jsonl   {ts, cond, p}     (our live p_yes snapshots)
  data/tape/books.jsonl            {ts, cond, yes_bid, yes_ask, ...}
  gamma closed events              cond -> winner yes/no

  python3 scripts/edge_ledger.py --lead 6      # score snapshots ~6h before close
"""
import sys, os, json, glob, argparse, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from calibrate_weather import closed_events
from pmlib import utc_epoch, load_pyes_ledger
import book_tape

def load_ledger():
    p = 'data/weather/pyes_ledger.jsonl'
    return [(int(e['ts']), e['cond'], float(e['p']))
            for e in load_pyes_ledger(p)]

def load_book_mids(path='data/tape/books.jsonl', empty_path=None):
    """cond -> sorted [(ts, yes_mid-or-None)] with clears preserved."""
    d = {}
    if not os.path.exists(path): return d
    for _, _, b in book_tape.iter_rows(path, empty_path=empty_path,
                                        strict=False):
        cond = b.get('cond')
        ts = b.get('ts')
        if not cond or ts is None: continue
        if b.get('empty') is True:
            d.setdefault(cond, []).append((ts, None))
            continue
        try: mid = (float(b['yes_bid']) + float(b['yes_ask'])) / 2
        except Exception: continue
        d.setdefault(cond, []).append((ts, mid))
    for c in d: d[c].sort(key=lambda row: row[0])
    return d

def winners():
    """cond -> (outcome 1/0, endDate-ts) for CLOSED weather markets."""
    out = {}
    for e in closed_events(pages=4):
        for m in e.get('markets', []):
            cid = m.get('conditionId')
            if not cid or not m.get('closed'): continue
            try: pr = json.loads(m.get('outcomePrices') or '[]')
            except Exception: continue
            if len(pr) < 2: continue
            try: py = float(pr[0])
            except Exception: continue
            # only a DEFINITE resolution counts: a closed-but-unresolved market
            # carries outcomePrices ~[0.5, 0.5] in gamma, and treating that as
            # "no won" would poison the model-vs-market ledger (FINDINGS §68).
            if not (py > 0.99 or py < 0.01):
                continue
            end = m.get('endDate') or ''
            end_ts = utc_epoch(end)
            out[cid] = (1 if py > 0.99 else 0, end_ts)
    return out

def mid_at(series, ts, tol):
    import bisect
    if not series: return None
    i = bisect.bisect_right([r[0] for r in series], ts) - 1
    # At the query instant, the latest event must be a live numeric quote.
    # A tombstone here means the whole gap is unquotable; do not jump to a
    # numeric row on the other side of that clear.
    if i >= 0 and series[i][1] is None: return None
    candidates = []
    if i >= 0:
        candidates.append(series[i])
    j = i + 1
    if j < len(series) and series[j][1] is not None:
        candidates.append(series[j])
    if not candidates: return None
    best = min(candidates, key=lambda r: abs(r[0] - ts))
    return best[1] if abs(best[0] - ts) <= tol else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lead', type=float, default=6, help='hours before end to score')
    ap.add_argument('--tol', type=int, default=3600, help='max book-age gap (s)')
    a = ap.parse_args()
    led = load_ledger(); mids = load_book_mids(); win = winners()
    print(f"ledger rows {len(led)}   markets with books {len(mids)}   closed markets {len(win)}")
    if not led:
        print("ledger empty -> run the weather layer for a while first"); return
    # group ledger by cond
    by = {}
    for ts, cond, p in led: by.setdefault(cond, []).append((ts, p))
    # end time per cond from the book series (last snapshot) as a proxy
    our_b, mkt_b, n = 0.0, 0.0, 0
    for cond, rows in by.items():
        if cond not in win or cond not in mids: continue
        y, end_ts = win[cond]
        if not end_ts: continue
        tgt = end_ts - a.lead * 3600
        cand = min(rows, key=lambda r: abs(r[0] - tgt))
        if abs(cand[0] - tgt) > 3 * 3600: continue      # snapshot not near the lead
        q = mid_at(mids[cond], cand[0], a.tol)
        if q is None: continue
        our_b += (cand[1] - y) ** 2; mkt_b += (q - y) ** 2; n += 1
    if not n:
        print("no matched (our p, market q, outcome) triples yet"); return
    print(f"\nmatched {n} (cond, snapshot) pairs at lead {a.lead}h")
    print(f"  Brier OUR model : {our_b/n:.4f}")
    print(f"  Brier MARKET    : {mkt_b/n:.4f}")
    print(f"  -> {'OUR model better' if our_b < mkt_b else 'MARKET better'} "
          f"(diff {100*(our_b-mkt_b)/n:+.4f})")

if __name__ == '__main__':
    main()
