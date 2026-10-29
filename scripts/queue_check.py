#!/usr/bin/env python3
"""Quantify the shadow desk's queue-position assumption (FINDINGS §62).

The shadow fill model is: "a print at/below our bid == our fill".  In reality a
price level is FIFO -- makers already resting ahead of us absorb size first.
The recorder's book snapshots (every ~2 min) carry the BEST bid and its size,
which is enough to classify every shadow fill:

  A  our price >  best_bid before the print   -> we set a new best (queue HEAD)
  B  our price == best_bid, print >  resting  -> the level was cleared through
                                                 us (defensible)
  B_ our price == best_bid, print <= resting  -> makers ahead would have eaten
                                                 it (OPTIMISTIC)
  C  our price <  best_bid                    -> behind a better level; only a
                                                 sweep >= that level reaches us
  ?  no fresh snapshot                        -> unclassifiable

Then it replays the event log DROPPING the optimistic fills, i.e. computes the
realized P&L a perfect-queue desk would have had.  That number -- not the raw
shadow realized -- is the honest lower bound to take live.

Run: python3 scripts/queue_check.py [--state-dir data/shadow] [--max-stale 300]
"""
import os, sys, json, argparse, bisect
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import book_tape

BOOKS = 'data/tape/books.jsonl'


def load_fills(state_dir):
    fills, events = [], []
    path = os.path.join(state_dir, 'events.jsonl')
    for line in open(path):
        try:
            e = json.loads(line)
        except Exception:
            continue
        events.append(e)
        if e.get('ev') == 'fill':
            fills.append(e)
    return fills, events


def load_books(conds, path=None, empty_path=None):
    """cond -> {'yes': [(ts,bid,sz)], 'no': [...]} for the conditions we filled."""
    idx = {}
    for source, lineno, b in book_tape.iter_rows(
            path or BOOKS, empty_path=empty_path, strict=True):
        try:
            c = b['cond']
            ts = float(b['ts'])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{source}:{lineno}: malformed book row') from exc
        if c not in conds:
            continue
        d = idx.setdefault(c, {'yes': [], 'no': []})
        if b.get('empty') is True:
            # The tombstone is condition-level, matching shadow.latest_books:
            # neither leg may fall back to a quote from before the clear.
            d['yes'].append((ts, -1.0, 0.0))
            d['no'].append((ts, -1.0, 0.0))
            continue
        try:
            yb = float(b['yes_bid'])
            nb = float(b['no_bid'])
            ysz = float(b.get('yes_bid_sz') or 0.0)
            nsz = float(b.get('no_bid_sz') or 0.0)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{source}:{lineno}: malformed book row') from exc
        d['yes'].append((ts, yb, ysz))
        d['no'].append((ts, nb, nsz))
    return idx


def book_before(idx, cond, leg, ts):
    rows = (idx.get(cond) or {}).get(leg) or []
    i = bisect.bisect_right([r[0] for r in rows], ts) - 1
    if i < 0:
        return None
    snap = rows[i]
    return None if snap[1] < 0 else snap


def classify(fill, idx, max_stale):
    """-> (class, size_ahead_of_us, method).

    DECISIVE method (fills logged after §62 instrumentation): we know the REAL
    best bid/size at the instant we quoted.
      A  quote-time best bid < our price -> we CREATED a level (FIFO head)
      B  quote-time best bid == our price -> we JOINED; `q_bid_sz` is ahead of us
      C  quote-time best bid > our price -> we were behind the best
    FALLBACK (older fills): only "best bid right before the print" is known, so
    class B_ (print <= resting size) is *possibly* optimistic -- the level may
    have been ours all along; the two cohorts are reported separately.
    """
    px, psz = float(fill['price']), float(fill['size'])
    q = fill.get('q_bid')
    if q is not None:
        q = float(q)
        ahead = float(fill.get('q_bid_sz') or 0.0)
        if px > q + 1e-9:
            return 'A', 0.0, 'quote'
        if px < q - 1e-9:
            return 'C', None, 'quote'
        return ('B' if psz > ahead + 1e-9 else 'B_'), ahead, 'quote'
    snap = book_before(idx, fill['cond'], fill['leg'], fill.get('print_ts') or fill['ts'])
    if not snap:
        return '?', None, 'book'
    ts, bid, sz = snap
    if (fill.get('print_ts') or fill['ts']) - ts > max_stale:
        return '?', None, 'book'
    if px > bid + 1e-9:
        return 'A', 0.0, 'book'
    if px < bid - 1e-9:
        return 'C', None, 'book'
    return ('B' if psz > sz + 1e-9 else 'B_'), float(sz or 0.0), 'book'


def replay(events, keep):
    """Realized P&L replaying only the fills `keep` approves (same merge rule
    as shadow.do_merges: merge min(yes,no) whenever a pair exists)."""
    pos, realized, merged = {}, 0.0, 0.0
    for e in events:
        if e.get('ev') != 'fill':
            continue
        if not keep(e):
            continue
        c = e['cond']
        p = pos.setdefault(c, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
        leg, sz, px = e['leg'], float(e['size']), float(e['price'])
        p[leg] += sz
        p[leg + '_cost'] += sz * px
        m = min(p['yes'], p['no'])
        if m > 1e-9:
            ya = p['yes_cost'] / p['yes'] if p['yes'] else 0.0
            na = p['no_cost'] / p['no'] if p['no'] else 0.0
            realized += m * (1.0 - ya - na)
            merged += m
            p['yes'] -= m; p['no'] -= m
            p['yes_cost'] -= ya * m; p['no_cost'] -= na * m
    return realized, merged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state-dir', default='data/shadow')
    ap.add_argument('--max-stale', type=float, default=300.0)
    ap.add_argument('--books', default=BOOKS)
    ap.add_argument('--empty-books-file', default=None,
                    help='tombstone sidecar; defaults next to --books')
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--no-align', action='store_true',
                    help='do not trim the event log to the current state era')
    a = ap.parse_args()

    fills, events = load_fills(a.state_dir)
    # events.jsonl survives state resets, so it can span two eras (the symmetric
    # desk does: 990 fill events vs a state counter of 665).  Align the replay
    # with the CURRENT state by keeping only its most recent `fills_count` fills.
    if not a.no_align:
        try:
            n_have = int(json.load(open(os.path.join(a.state_dir, 'state.json')))['fills_count'])
        except Exception:
            n_have = None
        if n_have and n_have < len(fills):
            keep_idx = {id(f) for f in fills[-n_have:]}
            fills = fills[-n_have:]
            events = [e for e in events if e.get('ev') != 'fill' or id(e) in keep_idx]
            # NOTE: id() differs after re-slicing; rebuild the filter by identity
            fills = [e for e in events if e.get('ev') == 'fill']
            if not a.quiet:
                print(f"(aligned to the state era: last {len(fills)} fills; "
                      f"use --no-align for the whole log)")
    idx = load_books({f['cond'] for f in fills}, path=a.books,
                     empty_path=a.empty_books_file)
    counts, sizes, notional, classes, cohort = {}, {}, {}, {}, {}
    for f in fills:
        k, _ahead, method = classify(f, idx, a.max_stale)
        classes[id(f)] = k
        cohort[method] = cohort.get(method, 0) + 1
        counts[k] = counts.get(k, 0) + 1
        sizes[k] = sizes.get(k, 0.0) + float(f['size'])
        notional[k] = notional.get(k, 0.0) + float(f['size']) * float(f['price'])
    tot_n = max(sum(counts.values()), 1)
    order = ['A', 'B', 'B_', 'C', '?']
    label = {'A': 'queue HEAD (new best)      ',
             'B': 'level cleared through us   ',
             'B_': 'makers ahead could absorb  ',
             'C': 'behind a better bid        ',
             '?': 'unclassifiable             '}
    if not a.quiet:
        print(f"shadow fills analysed: {tot_n}  ({a.state_dir})   "
              f"cohorts: quote-time={cohort.get('quote',0)} book-snapshot={cohort.get('book',0)}")
        print(f"{'class':<28} {'fills':>7} {'share':>7} {'size':>12} {'notional':>12}")
        for k in order:
            if k not in counts:
                continue
            print(f"{label[k]:<28} {counts[k]:>7} {counts[k]/tot_n:>6.1%} "
                  f"{sizes[k]:>12.1f} {notional[k]:>12.2f}")

    def defensible(e):
        return classes.get(id(e), '?') in ('A', 'B')

    real_all, merged_all = replay(events, lambda e: True)
    real_def, merged_def = replay(events, defensible)
    if not a.quiet:
        print(f"\nrealized (all fills, as booked)     ${real_all:8.2f}  ({merged_all:.1f} sets)")
        print(f"realized (queue-head fills only)    ${real_def:8.2f}  ({merged_def:.1f} sets)"
              f"   <- honest lower bound")
        if real_all:
            print(f"optimistic share of realized        {(real_all-real_def)/real_all:6.1%}")
    return dict(counts=counts, sizes=sizes, real_all=real_all, real_def=real_def)


if __name__ == '__main__':
    main()
