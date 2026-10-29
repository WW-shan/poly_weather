#!/usr/bin/env python3
"""Honest mark-to-market equity curve for the two shadow arms (FINDINGS §67).

`realized` only counts closed pairs; `eq_mkt`/`eq_wx` in state.json are the
arm's own instantaneous self-marks.  Neither answers "what did the book look
like over time, in market prices?".  This script builds that curve:

    equity(t) = cash(t) + sum_cond [ yes(t)*mark_yes(t) + no(t)*mark_no(t) ]

with marks taken from the recorded tape (data/tape/books.jsonl), mid and bid
variants, and every position whose last book snapshot is older than
--max-stale seconds counted separately (stale inventory value + share), so a
curve that rests on hours-old prices cannot masquerade as a live mark.

Reconstruction is STATE-ANCHORED backwards: the live state.json is exact at
the right edge, events unwind it backwards.  For a fresh incarnation (state
'started' after the last reset) this is exact end to end; the pre-reset
prehistory of the event log belongs to earlier incarnations and is excluded
by default (samples start at state['started']).

Run: python3 scripts/equity_curve.py [--dirs data/shadow data/shadow_vg]
                                     [--grid 300] [--max-stale 600]
                                     [--csv data/equity_curve.csv] [--json out.json]
"""
import os, sys, json, time, bisect, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pmlib
import book_tape

EPS = 1e-9
DEFAULT_TAPE = 'data/tape/books.jsonl'


# ---------------------------------------------------------------- loading
def load_state(arm_dir):
    path = os.path.join(arm_dir, 'state.json')
    state = pmlib.load_json_strict(path)
    if not isinstance(state, dict) or not isinstance(state.get('positions') or {}, dict):
        raise ValueError(f'{path}: invalid state structure')
    return state


def load_events(arm_dir):
    out = []
    p = os.path.join(arm_dir, 'events.jsonl')
    if not os.path.exists(p):
        return out
    for _lineno, e in pmlib.iter_jsonl(p, strict=True, require_object=True):
        if e.get('ev') not in ('fill', 'merge', 'settle', 'complete', 'flatten'):
            continue
        if 'ts' not in e:
            raise ValueError(f'{p}:{_lineno}: event has no ts')
        out.append(e)
    out.sort(key=lambda e: e['ts'])
    return out


def load_book_index(path=DEFAULT_TAPE, empty_path=None):
    """cond -> (ts[], yes_bid[], yes_ask[], no_bid[], no_ask[]) sorted by ts."""
    rows = {}
    for source, lineno, r in book_tape.iter_rows(
            path, empty_path=empty_path, strict=True):
        c = r.get('cond')
        if not c:
            continue
        try:
            ts = int(r['ts'])
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ValueError(f'{source}:{lineno}: invalid book ts')
        key = (c, ts)
        if key in rows:
            raise ValueError(f'{source}:{lineno}: duplicate book condition/ts')
        if r.get('empty') is True:
            rows[key] = (None, None, None, None)
        else:
            rows[key] = (r.get('yes_bid'), r.get('yes_ask'),
                         r.get('no_bid'), r.get('no_ask'))
    per = {}
    for (c, ts) in sorted(rows):
        per.setdefault(c, []).append((ts,) + rows[(c, ts)])
    idx = {}
    for c, lst in per.items():
        idx[c] = ([t[0] for t in lst], [t[1] for t in lst], [t[2] for t in lst],
                  [t[3] for t in lst], [t[4] for t in lst])
    return idx


def load_clob_history(conds, cache_dir='data/clob_history', workers=8, force=False,
                      max_age=6 * 3600):
    """cond -> {'yes': (ts[], px[]), 'no': (ts[], px[])} last-trade price history.

    The tape stops at universe dropout; the CLOB keeps trading the market and
    prices-history has the whole day at 10-minute fidelity.  One fetch per token,
    cached under data/clob_history/<token>.json -- but the endpoint only covers
    the last 24h, so a cache older than max_age (6h) is refetched rather than
    silently truncating the curve's head."""
    from pmlib import fetch
    from concurrent.futures import ThreadPoolExecutor
    os.makedirs(cache_dir, exist_ok=True)
    tasks = []
    for c in conds:
        try:
            d = fetch(f"https://clob.polymarket.com/markets/{c}", force=False)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        for t in (d.get('tokens') or []):
            oc = str(t.get('outcome', '')).lower()
            tid = t.get('token_id')
            if oc in ('yes', 'no') and tid:
                tasks.append((c, oc, str(tid),
                              os.path.join(cache_dir, f"{tid}.json")))

    def get(task):
        c, oc, tid, path = task
        if os.path.exists(path) and not force:
            try:
                d = json.load(open(path))
                if (isinstance(d, dict) and d.get('px')
                        and time.time() - d.get('fetched', 0) <= max_age):
                    return (c, oc, d)
            except Exception:
                pass
        d = fetch(f"https://clob.polymarket.com/prices-history?market={tid}"
                  f"&interval=1d&fidelity=10", force=force)
        if not isinstance(d, dict) or not d.get('history'):
            return (c, oc, None)
        pts = sorted((int(pt['t']), float(pt['p'])) for pt in d['history']
                     if pt.get('t') is not None and pt.get('p') is not None)
        ts, px = [], []
        for t, pxv in pts:
            if ts and ts[-1] == t:
                px[-1] = pxv
            else:
                ts.append(t); px.append(pxv)
        out = dict(ts=ts, px=px, fetched=int(time.time()))
        try:
            with open(path, 'w') as fh:
                json.dump(out, fh)
        except Exception:
            pass
        return (c, oc, out)

    idx = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for c, oc, d in ex.map(get, tasks):
            if d and d.get('px'):
                idx.setdefault(c, {})[oc] = (d['ts'], d['px'])
    return idx


def step_px(ser, t):
    """Last traded price at or before t (no look-ahead); None if none."""
    if not ser:
        return None
    ts = ser[0]
    i = bisect.bisect_right(ts, t) - 1
    return None if i < 0 else ser[1][i]


# ---------------------------------------------------------------- core
def event_delta(e):
    """(cond, d_yes, d_no, d_cash, d_realized) or None."""
    if e['ev'] == 'fill':
        dy = e['size'] if e['leg'] == 'yes' else 0.0
        dn = e['size'] if e['leg'] == 'no' else 0.0
        return e['cond'], dy, dn, -e['size'] * e['price'], 0.0
    if e['ev'] == 'complete':
        leg = e.get('leg')
        if leg not in ('yes', 'no'):
            return None
        size, price = float(e.get('size') or 0.0), float(e.get('price') or 0.0)
        return (e['cond'], size if leg == 'yes' else 0.0,
                size if leg == 'no' else 0.0, -size * price, 0.0)
    if e['ev'] == 'flatten':
        leg = e.get('leg')
        if leg not in ('yes', 'no'):
            return None
        size, price = float(e.get('size') or 0.0), float(e.get('price') or 0.0)
        pnl = e.get('pnl')
        if pnl is None:
            avg = float(e.get('avg') or 0.0)
            pnl = size * (price - avg)
        return (e['cond'], -size if leg == 'yes' else 0.0,
                -size if leg == 'no' else 0.0, size * price, float(pnl))
    if e['ev'] == 'merge':
        return e['cond'], -e['size'], -e['size'], e['size'], e.get('gain', 0.0)
    if e['ev'] == 'settle':
        return (e['cond'], -e.get('yes', 0.0), -e.get('no', 0.0),
                e.get('payout', 0.0), e.get('pnl', 0.0))
    return None


def mark_at(idx, cond, t, max_stale):
    """(yes_mid, no_mid, yes_bid, no_bid, age, stale, nobook) for cond at t.

    age = t - last snapshot ts;  stale = age > max_stale.  A cond with no
    snapshot at or before t falls back to the earliest snapshot (age<0) or, if
    the cond never appears on the tape at all, to a neutral 0.5/0.5 with
    nobook=True (counted as stale: it is not a market mark)."""
    d = idx.get(cond)
    if not d:
        return 0.5, 0.5, 0.5, 0.5, None, True, True
    ts = d[0]
    i = bisect.bisect_right(ts, t) - 1
    pre = i >= 0
    if not pre:
        i = 0
    yb, ya, nb, na = d[1][i], d[2][i], d[3][i], d[4][i]
    age = t - ts[i]
    stale = (not pre) or (age > max_stale)
    nobook = any(v is None for v in (yb, ya, nb, na))
    ym = (yb + ya) / 2.0 if not nobook else 0.5
    nm = (nb + na) / 2.0 if not nobook else 0.5
    ybid = yb if yb is not None else 0.5
    nbid = nb if nb is not None else 0.5
    return ym, nm, ybid, nbid, age, stale or nobook, nobook


def build_series(state, events, idx, t_from=None, t_to=None, grid=300,
                 max_stale=600, px_idx=None):
    """List of sample dicts, ascending in ts.  See module docstring."""
    pos_now = {}
    for c, p in (state.get('positions') or {}).items():
        y, n = p.get('yes', 0.0), p.get('no', 0.0)
        if abs(y) > EPS or abs(n) > EPS:
            pos_now[c] = [y, n]
    cash_now = state.get('cash', 0.0)
    real_now = state.get('realized', 0.0)
    started = int(state.get('started') or (events[0]['ts'] if events else time.time()))

    if t_from is None:
        t_from = started
    t_from = int(t_from)
    if t_to is None:
        t_to = int(max(time.time(), events[-1]['ts'] if events else t_from))
    t_to = int(t_to)
    if t_to <= t_from:
        t_to = t_from + 1

    # base = state unwound through EVERY event (may be empty for a fresh arm)
    base_pos = {c: [v[0], v[1]] for c, v in pos_now.items()}
    base_cash, base_real = cash_now, real_now
    for e in events:
        d = event_delta(e)
        if not d:
            continue
        c, dy, dn, dc, dr = d
        p = base_pos.get(c)
        if p is None:
            p = base_pos[c] = [0.0, 0.0]
        p[0] -= dy; p[1] -= dn
        base_cash -= dc; base_real -= dr

    # sanity cap: never let a bogus/ancient t_from explode the grid
    if grid <= 0:
        grid = 300
    if (t_to - t_from) / grid > 4000:
        grid = max(int((t_to - t_from) / 4000), 1)

    # sample times: grid + every event ts + endpoints
    times = set()
    t = t_from
    while t <= t_to:
        times.add(t); t += grid
    for e in events:
        if t_from < e['ts'] < t_to:
            times.add(e['ts'])
    times.add(t_from); times.add(t_to)
    times = sorted(times)

    live = {c: [v[0], v[1]] for c, v in base_pos.items()}
    cash, real = base_cash, base_real
    ei = 0
    samples = []
    for tt in times:
        while ei < len(events) and events[ei]['ts'] <= tt:
            d = event_delta(events[ei])
            ei += 1
            if not d:
                continue
            c, dy, dn, dc, dr = d
            p = live.get(c)
            if p is None:
                p = live[c] = [0.0, 0.0]
            p[0] += dy; p[1] += dn
            cash += dc; real += dr
            if abs(p[0]) < EPS: p[0] = 0.0
            if abs(p[1]) < EPS: p[1] = 0.0
        inv_mid = inv_bid = inv_flat = stale_val = assumed_val = 0.0
        # hist marks require --clob-history; without it inv_hist would silently
        # value the whole book at 0 (equity_hist == cash) -- report None instead.
        inv_hist = None if px_idx is None else 0.0
        hist_val = hist_miss_val = 0.0
        max_age = None; n_open = n_stale = 0
        for c, (y, n) in live.items():
            if y <= EPS and n <= EPS:
                continue
            n_open += 1
            ym, nm, yb, nb, age, stale, nobook = mark_at(idx, c, tt, max_stale)
            v_mid = y * ym + n * nm
            inv_mid += v_mid
            inv_bid += y * yb + n * nb
            if px_idx is not None:
                d = px_idx.get(c)
                py = step_px((d or {}).get('yes'), tt)
                pn = step_px((d or {}).get('no'), tt)
                if py is not None or pn is not None:
                    hy = py if py is not None else (1 - pn)
                    hn = pn if pn is not None else (1 - py)
                    inv_hist += y * hy + n * hn
                    hist_val += v_mid
                else:
                    # no traded price at/before t: fall back to the tape mark
                    inv_hist += v_mid
                    hist_miss_val += v_mid
            # arm convention: a book older than its keep window (or absent)
            # is marked 0.5/0.5, not carried at the last price
            inv_flat += (0.5 * (y + n)) if stale else v_mid
            if nobook:
                assumed_val += v_mid
            if stale:
                n_stale += 1
                stale_val += v_mid
            if age is not None:
                max_age = age if max_age is None else max(max_age, age)
        samples.append(dict(
            ts=tt, iso=time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(tt)),
            cash=cash, realized=real, inv_mid=inv_mid, inv_bid=inv_bid,
            inv_flat=inv_flat,
            equity_mid=cash + inv_mid, equity_bid=cash + inv_bid,
            equity_flat=cash + inv_flat,
            inv_hist=inv_hist,
            equity_hist=(None if inv_hist is None else cash + inv_hist),
            hist_cov=(hist_val / inv_mid) if inv_mid > EPS else 0.0,
            hist_miss=hist_miss_val,
            stale_val=stale_val, assumed_val=assumed_val,
            stale_frac=(stale_val / inv_mid) if inv_mid > EPS else 0.0,
            n_open=n_open, n_stale=n_stale, max_age=(max_age if max_age is not None else -1)))
    return samples


def clob_books(held, cache_path='data/clob_now.json', max_age=900, workers=8):
    """cond -> {'yes': {'bid':..,'ask':..}, 'no': {...}} from LIVE order books.

    The market DOC is cached forever by pmlib.fetch and its `price` field can be
    days old (measured: a doc said Yes 0.07 while the live book bid/ask was
    0.99/0.996).  Only the token ids are taken from the doc (immutable); the
    prices come from /book?token_id= with force=True, cached in our own file
    with a timestamp for auditability.  held: cond -> {'yes','no'} legs needed."""
    from pmlib import fetch
    from concurrent.futures import ThreadPoolExecutor
    now = int(time.time())
    cache = {}
    if os.path.exists(cache_path):
        try:
            cache = json.load(open(cache_path))
            if now - cache.get('_ts', 0) > max_age:
                cache = {}
        except Exception:
            cache = {}
    tasks = []
    for c, legs in held.items():
        got = cache.get(c) or {}
        if all(got.get(leg, {}).get('bid') is not None or
               got.get(leg, {}).get('ask') is not None for leg in legs):
            continue
        try:
            d = fetch(f"https://clob.polymarket.com/markets/{c}", force=False)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        for t in (d.get('tokens') or []):
            oc = str(t.get('outcome', '')).lower()
            if oc in legs and t.get('token_id'):
                tasks.append((c, oc, str(t['token_id'])))

    def get(task):
        c, leg, tid = task
        bk = fetch(f"https://clob.polymarket.com/book?token_id={tid}", force=True)
        if not isinstance(bk, dict):
            return (c, leg, None)
        bids = bk.get('bids') or []
        asks = bk.get('asks') or []
        bb = max((float(b['price']) for b in bids), default=None)
        ba = min((float(a['price']) for a in asks), default=None)
        return (c, leg, dict(bid=bb, ask=ba))

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for c, leg, d in ex.map(get, tasks):
            if d:
                cache.setdefault(c, {})[leg] = d
    try:
        cache['_ts'] = now
        with open(cache_path, 'w') as fh:
            json.dump(cache, fh)
    except Exception:
        pass
    return cache


def book_mid(b):
    """mid from a live book; a one-sided book uses its own side."""
    if not b:
        return None, None
    bid, ask = b.get('bid'), b.get('ask')
    if bid is not None and ask is not None:
        return (bid + ask) / 2.0, bid
    if bid is not None:
        return bid, bid
    if ask is not None:
        return ask, None
    return None, None


# ---------------------------------------------------------------- analytics
def _dd(eq, samples):
    peak = eq[0]; dd = 0.0; peak_ts = samples[0]['ts']; uw = 0.0
    span = max(samples[-1]['ts'] - samples[0]['ts'], 1)
    for i, s in enumerate(samples):
        if eq[i] > peak:
            peak = eq[i]; peak_ts = s['ts']
        dd = max(dd, peak - eq[i])
        dt = (samples[i + 1]['ts'] - s['ts']) if i + 1 < len(samples) else 0
        if eq[i] < peak - 1e-9:
            uw += dt
    return dd, uw / span, peak_ts


def analyze(samples):
    if not samples:
        return None
    eq = [s['equity_mid'] for s in samples]
    dd, uw, peak_ts = _dd(eq, samples)
    out = dict(t0=samples[0]['ts'], t1=samples[-1]['ts'],
               eq_start=eq[0], eq_end=eq[-1], eq_min=min(eq), eq_max=max(eq),
               dd_max=dd, peak_ts=peak_ts, underwater_frac=uw, last=samples[-1])
    if any((s.get('hist_cov') or 0) > 0 for s in samples):
        eqh = [s['equity_hist'] for s in samples]
        ddh, uwh, _ = _dd(eqh, samples)
        out.update(hist_start=eqh[0], hist_end=eqh[-1], hist_min=min(eqh),
                   hist_max=max(eqh), dd_hist=ddh, underwater_hist=uwh)
    return out


def twa_equity(samples, t_from):
    """Time-weighted average of equity_mid over [t_from, end]."""
    num = 0.0
    prev = None
    base = None
    for s in samples:
        if s['ts'] <= t_from:
            base = s['equity_mid']
            continue
        break
    if base is None:
        base = samples[0]['equity_mid']
    prev = (t_from, base)
    for s in samples:
        if s['ts'] <= t_from:
            continue
        dt = s['ts'] - prev[0]
        if dt > 0:
            num += prev[1] * dt
        prev = (s['ts'], s['equity_mid'])
    span = samples[-1]['ts'] - t_from
    if span <= 0:
        return base, 0.0
    return num / span, span


def open_positions(state):
    """({cond: [yes, no]}, cash) with zero rows dropped."""
    pos = {}
    for c, p in (state.get('positions') or {}).items():
        y, n = p.get('yes', 0.0), p.get('no', 0.0)
        if abs(y) > EPS or abs(n) > EPS:
            pos[c] = [y, n]
    return pos, state.get('cash', 0.0)


def summary(arm_dir, tape=DEFAULT_TAPE, empty_tape=None, t_from=None,
            t_to=None, grid=300, max_stale=600, label=None, use_clob=False,
            use_clob_history=False):
    state = load_state(arm_dir)
    events = load_events(arm_dir)
    idx = load_book_index(tape, empty_path=empty_tape)
    px_idx = None
    if use_clob_history:
        pos, _ = open_positions(state)
        px_idx = load_clob_history(list(pos))
    samples = build_series(state, events, idx, t_from=t_from, t_to=t_to,
                           grid=grid, max_stale=max_stale, px_idx=px_idx)
    an = analyze(samples)
    an['dir'] = arm_dir
    an['state'] = state
    an['samples'] = samples
    an['label'] = label or arm_dir
    if use_clob and samples:
        last = samples[-1]
        pos, _ = open_positions(state)
        held = {}
        for c, (y, n) in pos.items():
            legs = set()
            if y > EPS: legs.add('yes')
            if n > EPS: legs.add('no')
            if legs: held[c] = legs
        cm = clob_books(held)
        val_mid = val_bid = 0.0
        n_clob = n_one_side = n_fb = 0
        miss_val = 0.0
        for c, (y, n) in pos.items():
            ym, nm, yb, nb, age, stale, nobook = mark_at(idx, c, last['ts'], max_stale)
            got = cm.get(c) or {}
            ymid, ybid = book_mid(got.get('yes'))
            nmid, nbid = book_mid(got.get('no'))
            if ymid is None and nmid is None:
                val_mid += y * ym + n * nm
                val_bid += y * yb + n * nb
                n_fb += 1
                continue
            # derive a missing leg from the other leg's live price
            if ymid is None: ymid = 1 - nmid
            if nmid is None: nmid = 1 - ymid
            if ybid is None: ybid = ymid
            if nbid is None: nbid = nmid
            if ((y > EPS and got.get('yes', {}).get('bid') is not None
                 and got.get('yes', {}).get('ask') is None) or
                (n > EPS and got.get('no', {}).get('bid') is not None
                 and got.get('no', {}).get('ask') is None)):
                n_one_side += 1
            val_mid += y * ymid + n * nmid
            val_bid += y * ybid + n * nbid
            n_clob += 1
        an['clob'] = dict(equity=last['cash'] + val_mid, equity_bid=last['cash'] + val_bid,
                          inv=val_mid, inv_bid=val_bid,
                          n_clob=n_clob, n_fallback=n_fb, n_one_side=n_one_side,
                          fetched=cm.get('_ts'))
    return an


def print_report(an, n_hours=999):
    s = an['last']
    print(f"\n=== {an['dir']}")
    print(f"  window {time.strftime('%m-%d %H:%M', time.localtime(an['t0']))}"
          f" -> {time.strftime('%m-%d %H:%M', time.localtime(an['t1']))}"
          f"  ({(an['t1']-an['t0'])/3600.0:.2f}h, {len(an['samples'])} samples)")
    print(f"  cash {s['cash']:+9.2f}   inventory mid {s['inv_mid']:8.2f}"
          f"   bid {s['inv_bid']:8.2f}   ({s['n_open']} conds)")
    print(f"  equity mid {s['equity_mid']:+9.2f}   bid {s['equity_bid']:+9.2f}"
          f"   (start {an['eq_start']:+.2f}, peak {an['eq_max']:+.2f},"
          f" min {an['eq_min']:+.2f})")
    print(f"  max drawdown ${an['dd_max']:.2f}"
          f"   time-underwater {100*an['underwater_frac']:.0f}%"
          f"   realized {s['realized']:+.2f}")
    st = an['state']
    print(f"  arm self-mark: eq_mkt {st.get('eq_mkt')} (recon diff vs flat"
          f" {s['equity_flat'] - (st.get('eq_mkt') or 0):+.2f})"
          f"   eq_wx {st.get('eq_wx')}")
    print(f"  equity flat (stale parts at 0.50, arm convention)"
          f" {s['equity_flat']:+9.2f}")
    if an.get('clob'):
        c = an['clob']
        fts = (time.strftime('%H:%M', time.localtime(c['fetched']))
               if c.get('fetched') else '?')
        print(f"  equity CLOB-book {c['equity']:+8.2f} (bid {c['equity_bid']:+8.2f})"
              f"  [live order books t={fts}; {c['n_clob']} conds,"
              f" tape fallback {c['n_fallback']}, one-sided {c['n_one_side']}]")
    if an.get('hist_end') is not None:
        print(f"  equity hist     {s['equity_hist']:+9.2f}  (CLOB last-trade history;"
              f" start {an['hist_start']:+.2f}, peak {an['hist_max']:+.2f},"
              f" min {an['hist_min']:+.2f}, maxDD ${an['dd_hist']:.2f},"
              f" covers {100*s['hist_cov']:.0f}%)")
    if s['inv_mid'] > EPS:
        print(f"  STALE marks: ${s['stale_val']:.2f} of ${s['inv_mid']:.2f}"
              f" inventory ({100*s['stale_frac']:.0f}%), {s['n_stale']}/{s['n_open']}"
              f" conds, worst age {s['max_age']/3600.0:.1f}h"
              if s['max_age'] and s['max_age'] > 0 else
              f"  STALE marks: ${s['stale_val']:.2f} of ${s['inv_mid']:.2f}"
              f" inventory ({100*s['stale_frac']:.0f}%), {s['n_stale']}/{s['n_open']} conds")
        if s['assumed_val'] > EPS:
            print(f"  (of which ${s['assumed_val']:.2f} has NO book at all -> 0.50/0.50)")
    print(f"  hourly equity (mid | hist):" +
          ("" if an.get('hist_end') is not None else
           "   [no CLOB history loaded -> hist = n/a; use --clob-history]"))
    last_bucket = None
    for x in an['samples']:
        b = x['ts'] // 3600
        if b != last_bucket:
            last_bucket = b
            _h = x.get('equity_hist')
            print(f"    {x['iso'][5:16]}  mid {x['equity_mid']:8.2f}"
                  f"   hist {(_h if _h is not None else float('nan')):8.2f}"
                  f"   inv {x['inv_mid']:8.2f}   stale {100*x['stale_frac']:3.0f}%")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dirs', nargs='+', default=['data/shadow', 'data/shadow_vg'])
    ap.add_argument('--tape', default=DEFAULT_TAPE)
    ap.add_argument('--empty-books-file', default=None,
                    help='tombstone sidecar; defaults next to --tape')
    ap.add_argument('--grid', type=int, default=300)
    ap.add_argument('--max-stale', type=int, default=600)
    ap.add_argument('--from', dest='t_from', type=int, default=None)
    ap.add_argument('--to', dest='t_to', type=int, default=None)
    ap.add_argument('--csv', default=None)
    ap.add_argument('--json', dest='json_out', default=None)
    ap.add_argument('--clob-history', action='store_true',
                    help='mark the WHOLE curve with CLOB last-trade history '
                         '(10-min fidelity, cached in data/clob_history/)')
    ap.add_argument('--clob', action='store_true',
                    help='also mark the final inventory at LIVE CLOB prices '
                         '(pmlib.fetch cache; fixes the stale-tape problem)')
    a = ap.parse_args()

    res = []
    for d in a.dirs:
        an = summary(d, tape=a.tape, empty_tape=a.empty_books_file,
                     t_from=a.t_from, t_to=a.t_to,
                     grid=a.grid, max_stale=a.max_stale, use_clob=a.clob,
                     use_clob_history=a.clob_history)
        print_report(an)
        res.append(an)

    if len(res) == 2:
        t0 = max(r['t0'] for r in res)
        print("\n-- overlap window (both arms) --")
        twas = {}
        for r in res:
            twa, span = twa_equity(r['samples'], t0)
            twas[r['dir']] = twa
            print(f"  {r['dir']:<18} TWA equity ${twa:9.2f} over {span/3600.0:.2f}h"
                  f"   end {r['eq_end']:9.2f}   maxDD ${r['dd_max']:6.2f}")
        print("\n-- equity verdict --")
        for r in res:
            s = r['last']
            print(f"  {r['dir']:<18} equity {s['equity_mid']:+9.2f} (bid {s['equity_bid']:+9.2f})"
                  f"   realized {s['realized']:+7.2f}"
                  f"   maxDD ${r['dd_max']:5.2f}"
                  f"   underwater {100*r['underwater_frac']:3.0f}%")
        a_, b_ = res
        print(f"  equity winner (tape-mid): "
              f"{'SYMMETRIC' if a_['eq_end'] >= b_['eq_end'] else 'VALUE GATE'}"
              f"  (${a_['eq_end']:.2f} vs ${b_['eq_end']:.2f})")
        if a_.get('hist_end') is not None and b_.get('hist_end') is not None:
            print(f"  equity winner (CLOB hist): "
                  f"{'SYMMETRIC' if a_['hist_end'] >= b_['hist_end'] else 'VALUE GATE'}"
                  f"  (${a_['hist_end']:.2f} vs ${b_['hist_end']:.2f})")
        if a_.get('clob') and b_.get('clob'):
            print(f"  CLOB-now winner: "
                  f"{'SYMMETRIC' if a_['clob']['equity'] >= b_['clob']['equity'] else 'VALUE GATE'}"
                  f"  (${a_['clob']['equity']:.2f} vs ${b_['clob']['equity']:.2f})")
        print("  NOTE: tape-mid freezes at universe dropout (see the stale line);"
              " CLOB hist/book are the honest 'now' marks.")

    if a.csv:
        with open(a.csv, 'w') as fh:
            fh.write('arm,ts,iso,cash,realized,inv_mid,inv_bid,inv_flat,'
                     'equity_mid,equity_bid,equity_flat,inv_hist,equity_hist,hist_cov,'
                     'stale_val,stale_frac,n_open,n_stale,max_age\n')
            for r in res:
                for s in r['samples']:
                    fh.write(f"{r['dir']},{s['ts']},{s['iso']},{s['cash']:.4f},"
                             f"{s['realized']:.4f},{s['inv_mid']:.4f},{s['inv_bid']:.4f},"
                             f"{s['inv_flat']:.4f},"
                             f"{s['equity_mid']:.4f},{s['equity_bid']:.4f},"
                             f"{s['equity_flat']:.4f},"
                             + (f"{s['inv_hist']:.4f},{s['equity_hist']:.4f}," if s.get('inv_hist') is not None else ",,")
                             + f"{s.get('hist_cov', 0.0):.4f},"
                             f"{s['stale_val']:.4f},{s['stale_frac']:.4f},"
                             f"{s['n_open']},{s['n_stale']},{s['max_age']}\n")
        print(f"\nwrote {a.csv}")
    if a.json_out:
        out = []
        for r in res:
            out.append(dict(dir=r['dir'], t0=r['t0'], t1=r['t1'],
                            eq_end=r['eq_end'], dd_max=r['dd_max'],
                            underwater_frac=r['underwater_frac'],
                            clob=r.get('clob'), last=r['last']))
        with open(a.json_out, 'w') as fh:
            json.dump(out, fh, indent=1)
        print(f"wrote {a.json_out}")


if __name__ == '__main__':
    main()
