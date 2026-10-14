#!/usr/bin/env python3
"""Shadow (paper) desk: run the merge-making strategy against the live tape.

Every cycle:
  1. refresh quotes from the latest recorded book snapshot
     (quote_engine + weather p_yes gating: never quote the losing side)
  2. cancel/replace: close the previous quote intervals, open new ones
  3. replay freshly arrived prints (gt.jsonl sweeps + trades.jsonl head feed)
     against every order interval that was active at the print's timestamp
        direct      print SELL T  @ p  fills our bid on T     if p <= y
        complement  print BUY  T' @ p  fills our bid on T     if p >= 1 - y
  4. merge any complete pairs (1 Yes + 1 No -> $1), book realized P&L
  5. settle positions in markets that have closed (gamma outcomePrices)
  6. persist state + append events, print a heartbeat line

State:  data/shadow/state.json      orders, positions, offsets, pnl
Events: data/shadow/events.jsonl    fills / merges / settles
Heartbeat: data/shadow/heartbeat.txt

Honest limitations (documented): queue position at our price is ignored
(assume fill), and our replacement cadence (one cycle) differs from a real
desk's re-quoting behaviour.
"""
import sys, os, json, time, glob, argparse, signal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from quote_engine import quote_bucket
from weather import annotate as weather_annotate, WDIR as WDIR_

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
SHADOW = 'data/shadow'
os.makedirs(SHADOW, exist_ok=True)
STOP = False
signal.signal(signal.SIGINT, lambda *a: globals().__setitem__('STOP', True))

CFG = dict(size=20, min_size=5, min_edge=0.01, tick=0.001, improve=1,
           min_vol24=25, max_spread=0.15, mid_tol=0.02,
           min_p_side=0.02, max_quotes=250, max_exposure=2000.0)

# ---------------------------------------------------------------- helpers
def load_state():
    p = os.path.join(SHADOW, 'state.json')
    if os.path.exists(p):
        try: return json.load(open(p))
        except Exception: pass
    return dict(cash=0.0, realized=0.0, positions={}, intervals=[],
                offsets={'gt.jsonl': 0, 'trades.jsonl': 0, 'books.jsonl': 0},
                recent_keys=[], merged_sets=0.0, fills_count=0, cycle=0,
                started=time.time())

def save_state(st):
    st['recent_keys'] = st['recent_keys'][-4000:]
    tmp = os.path.join(SHADOW, 'state.json.tmp')
    json.dump({k: v for k, v in st.items() if not k.startswith('_')}, open(tmp, 'w'))
    os.replace(tmp, os.path.join(SHADOW, 'state.json'))

def tail_jsonl(path, off):
    """Read new complete lines from an append-only file. Returns (rows, new_off)."""
    if not os.path.exists(path): return [], off
    size = os.path.getsize(path)
    if off > size: off = 0                      # file truncated/rotated
    with open(path) as fh:
        fh.seek(off)
        data = fh.read()
    rows, nl = [], data.rfind('\n')
    if nl < 0: return [], off
    new_off = off + nl + 1
    for l in data[:nl].split('\n'):
        if not l.strip(): continue
        try: rows.append(json.loads(l))
        except Exception: pass
    return rows, new_off

def latest_books(new_rows, state, keep):
    """new_rows: freshly tailed book rows. state['_books_last'] holds latest per cond."""
    last = state.setdefault('_books_last', {})
    for b in new_rows:
        c = b['cond']
        if c not in last or b['ts'] >= last[c]['ts']:
            last[c] = b
    ts_now = time.time()
    return {c: b for c, b in last.items() if ts_now - b['ts'] <= keep}

def load_universe():
    uni = json.load(open('data/tape/universe.json'))
    tok, vol = {}, {}
    for r in uni:
        tok[r['conditionId']] = (r['yes'], r['no'])
        vol[r['conditionId']] = r.get('vol24', 0)
        if 'tick' not in r: r['tick'] = 0.001
        if 'end' in r: tok.setdefault('_end', {}).setdefault(r['conditionId'], r['end'])
    return uni, tok, vol

def load_pyes(max_age=2700):
    fs = sorted(glob.glob(os.path.join(WDIR_, 'probs_*.json')))
    if not fs or time.time() - os.path.getmtime(fs[-1]) > max_age:
        weather_annotate()
        fs = sorted(glob.glob(os.path.join(WDIR_, 'probs_*.json')))
    if not fs: return {}, {}
    d = json.load(open(fs[-1]))
    return {r['cond']: r['p_yes'] for r in d['rows']}, d

# ---------------------------------------------------------------- fills
def process_prints(prints, st, events_fh, now):
    """Replay new prints against active order intervals. Returns fills list."""
    active = [iv for iv in st['intervals'] if iv['t1'] is None or iv['t1'] >= min(p['ts'] for p in prints)] \
             if prints else []
    by_cond_leg = {}
    for iv in active:
        by_cond_leg.setdefault((iv['cond'], iv['leg']), []).append(iv)
    fills = []
    for p in sorted(prints, key=lambda x: x['ts']):
        side, asset, px, sz, ts = p['side'], p['asset'], p['price'], p['size'], p['ts']
        cond_leg = st['_amap'].get(asset)
        if not cond_leg: continue
        cond, leg = cond_leg
        other = 'no' if leg == 'yes' else 'yes'
        if side == 'SELL':
            cands = by_cond_leg.get((cond, leg), [])
            cands = [iv for iv in cands if iv['t0'] <= ts and (iv['t1'] is None or ts <= iv['t1'])
                     and px <= iv['price'] + 1e-9]
        else:
            cands = by_cond_leg.get((cond, other), [])
            cands = [iv for iv in cands if iv['t0'] <= ts and (iv['t1'] is None or ts <= iv['t1'])
                     and iv['price'] >= (1 - px) - 1e-9]
        if not cands: continue
        # best price first, then oldest
        cands.sort(key=lambda iv: (iv['price'] if side == 'SELL' else -iv['price'], iv['t0']))
        left = sz
        for iv in cands:
            if left <= 1e-9: break
            take = min(left, iv['remaining'])
            if take <= 1e-9: continue
            iv['remaining'] -= take; left -= take
            fills.append(dict(ts=ts, cond=cond, leg=iv['leg'], price=iv['price'], size=take,
                              cause='sell' if side == 'SELL' else 'mint'))
            events_fh.write(json.dumps(dict(ev='fill', ts=int(time.time()), print_ts=ts,
                cond=cond, leg=iv['leg'], price=iv['price'], size=round(take, 4),
                cause='sell' if side == 'SELL' else 'mint')) + '\n')
    for f in fills:
        pos = st['positions'].setdefault(f['cond'], dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
        pos[f['leg']] += f['size']
        pos[f['leg'] + '_cost'] += f['size'] * f['price']
        st['cash'] -= f['size'] * f['price']
        st['fills_count'] += 1
    return fills

def do_merges(st, events_fh, min_pair=0.0):
    """Merge complete pairs for $1 each."""
    n = 0.0
    for cond, pos in st['positions'].items():
        m = min(pos['yes'], pos['no'])
        if m <= max(min_pair, 1e-9): continue
        yes_avg = pos['yes_cost'] / pos['yes'] if pos['yes'] else 0
        no_avg  = pos['no_cost'] / pos['no'] if pos['no'] else 0
        gain = m * (1.0 - yes_avg - no_avg)
        st['cash'] += m
        st['realized'] += gain
        st['merged_sets'] += m
        pos['yes'] -= m; pos['no'] -= m
        pos['yes_cost'] -= yes_avg * m; pos['no_cost'] -= no_avg * m
        n += m
        events_fh.write(json.dumps(dict(ev='merge', ts=int(time.time()), cond=cond, size=round(m, 4),
                                        yes_avg=round(yes_avg, 4), no_avg=round(no_avg, 4),
                                        gain=round(gain, 4))) + '\n')
    return n

def settle(st, events_fh, universe_end):
    """Redeem positions in markets whose endDate has passed.

    Resolution source: CLOB /markets/<conditionId> -> tokens[].winner
    (gamma's condition filter is unreliable: `condition_id` is ignored).
    """
    from pmlib import fetch as pmfetch
    now = time.time()
    due = []
    for cond, pos in list(st['positions'].items()):
        if pos['yes'] <= 0 and pos['no'] <= 0: continue
        end_iso = universe_end.get(cond)
        if not end_iso: continue
        try:
            end_ts = time.mktime(time.strptime(end_iso, '%Y-%m-%dT%H:%M:%SZ')) - time.timezone
        except Exception: continue
        if now > end_ts + 3600: due.append(cond)
    got = 0
    for cond in due[:40]:
        pos = st['positions'][cond]
        try:
            d = pmfetch(f"https://clob.polymarket.com/markets/{cond}", force=True)
        except Exception:
            continue
        if not isinstance(d, dict) or not d.get('closed'): continue
        win = {}
        for t in (d.get('tokens') or []):
            if 'winner' in t: win[str(t.get('outcome', '')).lower()] = bool(t['winner'])
        if 'yes' not in win or 'no' not in win: continue
        py, pn = (1.0 if win['yes'] else 0.0), (1.0 if win['no'] else 0.0)
        payout = pos['yes']*py + pos['no']*pn
        cost = pos['yes_cost'] + pos['no_cost']
        st['cash'] += payout
        st['realized'] += payout - cost
        events_fh.write(json.dumps(dict(ev='settle', ts=int(time.time()), cond=cond,
            yes=pos['yes'], no=pos['no'], payout=round(payout, 4),
            pnl=round(payout - cost, 4))) + '\n')
        pos['yes'] = pos['no'] = pos['yes_cost'] = pos['no_cost'] = 0.0
        got += 1
    return got

# ---------------------------------------------------------------- quotes
def make_quotes(books, tok, vol, pys, st):
    inv = {c: (p['yes'], p['no'],
               (p['yes_cost'] / p['yes'] if p['yes'] else 0.0),
               (p['no_cost'] / p['no'] if p['no'] else 0.0))
           for c, p in st['positions'].items() if p['yes'] or p['no']}
    out = []
    for cond, b in books.items():
        t = tok.get(cond)
        if not t or cond not in pys: continue
        row = dict(conditionId=cond, bucket=b.get('slug', '')[-24:], yes_token=t[0], no_token=t[1],
                   tick=b.get('tick') or 0.001,
                   yes_bid=b['yes_bid'], yes_ask=b['yes_ask'], no_bid=b['no_bid'], no_ask=b['no_ask'],
                   yes_bid_sz=b.get('yes_bid_sz', 0), no_bid_sz=b.get('no_bid_sz', 0),
                   vol24=vol.get(cond, 0), p_yes=pys[cond])
        mid = (row['yes_bid'] + row['yes_ask']) / 2
        yo, no, edge = quote_bucket(row, CFG, inv.get(cond), pys[cond], p_alt=mid)
        if not yo and not no: continue
        # rank by edge * flow weight: capital should sit where takers actually trade
        import math as _m
        score = edge * _m.sqrt((vol.get(cond, 0) or 0) + 100.0)
        out.append((score, cond, yo, no))
    out.sort(key=lambda z: -z[0])
    out = out[:CFG['max_quotes']]
    # notional cap over TOTAL exposure = existing inventory cost + new quotes
    inv_cost = sum(p['yes_cost'] + p['no_cost'] for p in st['positions'].values())
    budget = max(0.0, CFG['max_exposure'] - inv_cost)
    kept, used = [], 0.0
    for edge, cond, yo, no in out:
        cost = sum(o['price'] * o['size'] for o in (yo, no) if o)
        if used + cost > budget: continue
        used += cost; kept.append((edge, cond, yo, no))
    return kept

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=1440)
    ap.add_argument('--cycle', type=int, default=90)
    ap.add_argument('--book-keep', type=int, default=900)
    a = ap.parse_args()

    st = load_state()
    from fill_model import asset_map
    st['_amap'] = asset_map()

    ev = open(os.path.join(SHADOW, 'events.jsonl'), 'a')
    print(f"shadow desk starting; cycle {a.cycle}s, state cycle {st['cycle']}", flush=True)
    t_end = time.time() + a.minutes * 60
    while time.time() < t_end and not STOP:
        t0 = time.time()
        st['cycle'] += 1
        books_new, st['offsets']['books.jsonl'] = tail_jsonl('data/tape/books.jsonl',
                                                             st['offsets']['books.jsonl'])
        gt_new, st['offsets']['gt.jsonl'] = tail_jsonl('data/tape/gt.jsonl', st['offsets']['gt.jsonl'])
        tr_new, st['offsets']['trades.jsonl'] = tail_jsonl('data/tape/trades.jsonl',
                                                           st['offsets']['trades.jsonl'])
        seen = set(tuple(k) for k in st['recent_keys'])
        prints = []
        for p in gt_new + tr_new:
            k = (p.get('ts'), p.get('cond'), p.get('asset'), p.get('price'), p.get('size'), p.get('side'))
            if k in seen: continue
            seen.add(k); st['recent_keys'].append(list(k))
            prints.append(p)
        now_book = time.time()
        books = latest_books(books_new, st, a.book_keep)

        fills = process_prints(prints, st, ev, now_book)
        merged = do_merges(st, ev)
        # close previous intervals, open new ones
        for iv in st['intervals']:
            if iv['t1'] is None: iv['t1'] = int(now_book)
        st['intervals'] = [iv for iv in st['intervals'] if iv['t1'] > now_book - 7200]
        uni, tok, vol = load_universe()
        if st['cycle'] % 10 == 1:
            st['_amap'] = asset_map()
        pys, praw = load_pyes()
        nq = 0
        for edge, cond, yo, no in make_quotes(books, tok, vol, pys, st):
            for leg, o in (('yes', yo), ('no', no)):
                if not o: continue
                st['intervals'].append(dict(cond=cond, leg=leg, price=o['price'], size=o['size'],
                                            remaining=o['size'], t0=int(now_book), t1=None))
                nq += 1
        settled = 0
        if st['cycle'] % 40 == 0:
            settled = settle(st, ev, tok.get('_end', {}))
        save_state(st)

        inv_cost = sum(p['yes_cost'] + p['no_cost'] for p in st['positions'].values())
        inv_sz = sum(p['yes'] + p['no'] for p in st['positions'].values())
        # mark-to-model: value open inventory at market mid and at weather p_yes
        eq_mkt = eq_wx = st['cash']
        for cond, pos in st['positions'].items():
            if pos['yes'] <= 0 and pos['no'] <= 0: continue
            b = books.get(cond)
            pm = ((b['yes_bid'] + b['yes_ask']) / 2) if b else 0.5
            pw = pys.get(cond, 0.5)
            eq_mkt += pos['yes'] * pm + pos['no'] * (1 - pm)
            eq_wx  += pos['yes'] * pw + pos['no'] * (1 - pw)
        st['eq_mkt'] = round(eq_mkt, 2); st['eq_wx'] = round(eq_wx, 2)
        line = (f"[{time.strftime('%H:%M:%S')}] cycle {st['cycle']}: prints {len(prints)} "
                f"fills {len(fills)} merged {merged:.1f}sets quotes {nq} "
                f"cash {st['cash']:.2f} realized {st['realized']:.2f} inv_sz {inv_sz:.1f} "
                f"eq_mkt {eq_mkt:.2f} eq_wx {eq_wx:.2f} ({time.time()-t0:.1f}s)")
        print(line, flush=True)
        open(os.path.join(SHADOW, 'heartbeat.txt'), 'w').write(line + '\n')
        ev.flush()
        dt = time.time() - t0
        if dt < a.cycle: time.sleep(a.cycle - dt)
    save_state(st)
    print("shadow desk stopped", flush=True)

if __name__ == '__main__':
    main()
