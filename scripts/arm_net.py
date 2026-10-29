#!/usr/bin/env python3
"""Per-arm net P&L decomposition including naked-leg mark-to-market.

Breaks realized into merge / flatten / settle, and values the residual naked
inventory at the latest book mid.  Used to compare shadow_h8parb (flatten) vs
shadow_h8fs7 (hold) and to judge whether a strategy beats the target's
merge-minus-naked structure (FINDINGS §139/§140).

Usage: python3 scripts/arm_net.py [arm ...]
"""
import json, os, sys, glob, collections, argparse
import book_tape

TAIL_BYTES = 8_000_000

def f(x):
    try: return float(x or 0)
    except Exception: return 0.0

def _tail_rows(path, limit=TAIL_BYTES):
    """Parse object rows from the final ``limit`` bytes of one JSONL tape."""
    if not path or not os.path.exists(path):
        return []
    with open(path, 'rb') as fh:
        fh.seek(0, 2)
        size = fh.tell()
        start = max(0, size - int(limit))
        fh.seek(start)
        lines = fh.read().decode('utf-8', 'ignore').splitlines()
    if start:
        lines = lines[1:]             # discard a possibly partial first line
    out = []
    for line in lines:
        try:
            row = json.loads(line)
        except Exception:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def latest_books(path='data/tape/books.jsonl', empty_path=None):
    """Latest numeric book per condition after applying sidecar tombstones."""
    empty_path = (book_tape.empty_path_for(path)
                  if empty_path is None else empty_path)
    rows = _tail_rows(path) + _tail_rows(empty_path)

    def key(row):
        try:
            ts = float(row.get('ts'))
        except (TypeError, ValueError, OverflowError):
            ts = float('-inf')
        return ts, 1 if row.get('empty') is True else 0

    books = {}
    for b in sorted(rows, key=key):
        c = b.get('conditionId') or b.get('cond')
        if not c:
            continue
        if b.get('empty') is True:
            books.pop(c, None)
        else:
            books[c] = b
    return books

def mid(b, leg):
    if not b: return None
    yb, ya, nb, na = b.get('yes_bid'), b.get('yes_ask'), b.get('no_bid'), b.get('no_ask')
    try:
        return (float(yb) + float(ya)) / 2 if leg == 'yes' else (float(nb) + float(na)) / 2
    except Exception:
        return None

def arm_stats(d, books, since=0):
    ev_p = os.path.join(d, 'events.jsonl'); st_p = os.path.join(d, 'state.json')
    if not os.path.exists(ev_p): return None
    merge = flat = settle = 0.0; nm = nf = ns = 0
    for l in open(ev_p):
        try: e = json.loads(l)
        except Exception: continue
        if since and f(e.get('ts')) < since: continue
        if e.get('ev') == 'merge': merge += f(e.get('gain')); nm += 1
        elif e.get('ev') == 'flatten': flat += f(e.get('pnl')); nf += 1
        elif e.get('ev') == 'settle': settle += f(e.get('pnl', e.get('gain'))); ns += 1
    st = json.load(open(st_p)) if os.path.exists(st_p) else {}
    pos = st.get('positions', {})
    naked_cost = naked_mtm = 0.0
    for cond, x in pos.items():
        y, n = f(x.get('yes')), f(x.get('no'))
        if abs(y - n) <= 1e-9: continue
        leg = 'yes' if y > n else 'no'; qty = abs(y - n)
        avg = (f(x.get(leg + '_cost')) / x.get(leg)) if x.get(leg) else 0.0
        cost = avg * qty
        m = mid(books.get(cond), leg)
        naked_cost += cost; naked_mtm += qty * (m if m is not None else avg)
    realized = merge + flat + settle
    return dict(merge=merge, flat=flat, settle=settle, realized=realized,
                nm=nm, nf=nf, ns=ns, naked_cost=naked_cost, naked_mtm=naked_mtm,
                marked=realized + (naked_mtm - naked_cost))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', type=float, default=0, help='only events with ts >= this epoch')
    ap.add_argument('arms', nargs='*')
    a = ap.parse_args()
    arms = a.arms or ['data/shadow_h8fs7', 'data/shadow_h8parb', 'data/shadow_h8parb_c',
                      'data/shadow_h8fs10', 'data/shadow_h8fav6f', 'data/shadow_h8mid']
    books = latest_books()
    print(f"{'arm':22}{'merge$':>9}{'flat$':>8}{'settle$':>9}{'realized$':>10}"
          f"{'naked_cost':>11}{'naked_mtm':>10}{'MARKED$':>9}")
    for d in arms:
        s = arm_stats(d, books, a.since)
        if not s: print(f"{d:22} (no data)"); continue
        print(f"{d.replace('data/',''):22}{s['merge']:9.1f}{s['flat']:8.1f}{s['settle']:9.1f}"
              f"{s['realized']:10.1f}{s['naked_cost']:11.0f}{s['naked_mtm']:10.0f}{s['marked']:9.1f}")

if __name__ == '__main__':
    main()
