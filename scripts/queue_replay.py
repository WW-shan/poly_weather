#!/usr/bin/env python3
"""FIFO queue replay of the shadow desk's own quotes (FINDINGS §63).

queue_check.py (§62) *classifies* recorded bookings after the fact.  This module
instead re-derives the fills from the authoritative print tape, so the P&L number
itself is queue-aware and does not depend on the shadow model's booking choices:

  ahead(level) for an interval
      our price >  quote-time best bid -> 0          (we created the level: HEAD)
      our price == quote-time best bid -> q_bid_sz   (makers already ahead)
      our price <  quote-time best bid -> q_bid_sz   (we sit behind the top)
      (older intervals without q_bid fall back to the book snapshot at quote time)
  a print that reaches our level consumes `ahead` first; only the remainder fills
  us (partial fills consume `remaining`).  The pair-cost cap is enforced exactly
  as shadow.process_prints does.

Modes:
  --mode queue       FIFO model above (default) -- the number to trust.
  --mode optimistic  ahead := 0 everywhere -> reproduces the shadow desk's own
                     fill model.  Used by --validate: if the replay (with the
                     desk's own quote set) does not reproduce the desk's recorded
                     fills, the FIFO number is not comparable to it either.

REBUILD semantics (important): the replay always starts every interval from its
FULL size (`iv['size']`).  state.json's `remaining` has already been decremented
by the desk as it booked fills, so starting from it would double-charge those
prints: measured coverage was 37% (46/126) that way vs 98% (121/124) rebuilding.
The replay therefore re-derives the whole window from scratch and must be read as
"what these quotes would have earned in the last ~2h", not as a delta to
state['realized'].

Known approximations (inherited from the shadow model, unchanged here):
  * print-matching conditions are shadow's: SELL of the leg at px <= our bid, or
    BUY of the complement at px >= 1 - our bid (mint channel).
  * `ahead` uses the recorded best-bid level only; deeper levels a sweep would
    have to clear first are not modelled -- so `queue` is an UPPER bound on the
    true FIFO fill count (it never helps us: unknown levels default to 0 ahead,
    and the run reports how many intervals that was).
  * the pair-cap is applied after the fact (a blocked fill is dropped rather than
    redirected to the next-best interval).

Prints: data/tape/gt.jsonl (authoritative).  Quotes: <state-dir>/state.json.

Run: python3 scripts/queue_replay.py [--state-dir data/shadow] [--validate]
     python3 scripts/queue_replay.py --mode optimistic --validate    # coverage gate
"""
import os, sys, json, argparse, bisect, math, time
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import book_tape

PRINTS = 'data/tape/gt.jsonl'
UNIVERSE = 'data/tape/universe.json'
BOOKS = 'data/tape/books.jsonl'
MIN_EDGE = 0.01
EPS = 1e-9


def load_tokens():
    """conditionId -> (yes_token, no_token).  The replay needs to know which
    token is 'ours' for a leg, otherwise prints come out with the wrong sign."""
    tok = {}
    for r in json.load(open(UNIVERSE)):
        tok[r['conditionId']] = (str(r['yes']), str(r['no']))
    return tok


def load_ticks():
    """conditionId -> tick (0.001 / 0.01).  Needed by --shift-joins."""
    out = {}
    for r in json.load(open(UNIVERSE)):
        out[r['conditionId']] = r.get('tick') or 0.001
    return out


def load_prints(conds, t_min, t_max=None):
    """(cond, asset) -> [(ts, side, price, size)] in ``[t_min, t_max)``."""
    canon = {}
    for cond, pair in load_tokens().items():
        if cond == '_end' or not pair:
            continue
        canon[str(pair[0])] = cond
        canon[str(pair[1])] = cond
    idx = {}
    for line in open(PRINTS):
        try:
            p = json.loads(line)
        except Exception:
            continue
        if p['ts'] < t_min or (t_max is not None and p['ts'] >= t_max):
            continue
        asset = str(p['asset'])
        cond = canon.get(asset) or p.get('cond')
        if cond not in conds:
            continue
        idx.setdefault((cond, asset), []).append(
            (p['ts'], p['side'], float(p['price']), float(p['size'])))
    for v in idx.values():
        v.sort()
    return idx


def build_hits(ivs, tok, prints):
    """Group intervals by (cond, leg) and attach every print that can reach them.

    direct: a SELL of OUR token at px <= our bid fills us.
    mint:   a BUY of the COMPLEMENT at px where 1 - px <= our bid mints the pair.
    """
    groups = {}
    for iv in ivs:
        groups.setdefault((iv['cond'], iv['leg']), []).append(iv)
    for g in groups.values():
        g.sort(key=lambda iv: iv['t0'])
    hits = {}
    for (cond, leg) in groups:
        if cond not in tok:
            continue
        ours, other = (tok[cond][0], tok[cond][1]) if leg == 'yes' else (tok[cond][1], tok[cond][0])
        ev = []
        for (ts, side, px, sz) in prints.get((cond, ours), []):
            if side == 'SELL':
                ev.append((ts, 'sell', px, sz))
        for (ts, side, px, sz) in prints.get((cond, other), []):
            if side != 'SELL':
                ev.append((ts, 'mint', px, sz))
        ev.sort()
        hits[(cond, leg)] = ev
    return groups, hits


def load_levels(ivs, t_min, snaps=None, books_path=None, empty_path=None):
    """Best bid / size (+ ask) at our leg's price level when we quoted.

    bid/size source 1 (decisive, §62 instrumentation): q_bid/q_bid_sz captured at
    quote time.  Source 2 (fallback for intervals quoted before that shipped, or
    when the quote-time value is missing): the last book snapshot at/before t0.
    The ASK always comes from the snapshot (or q_ask once the desk records it);
    it is only needed by --shift-joins, which must never cross it.

    Returns {id(iv): (bid, size, ask, source)} with bid=None for unknown.
    """
    conds = {iv['cond'] for iv in ivs}
    if snaps is None:
        snaps = {}
        path = books_path or BOOKS
        for _source, _lineno, b in book_tape.iter_rows(
                path, empty_path=empty_path, strict=False):
            try:
                ts = float(b['ts'])
                cond = str(b.get('cond') or '')
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if ts < t_min - 600 or cond not in conds:
                continue
            snaps.setdefault(cond, []).append(dict(b, ts=ts, cond=cond))
        for v in snaps.values():
            v.sort(key=lambda b: (float(b['ts']),
                                  1 if b.get('empty') is True else 0))
    out = {}
    for iv in ivs:
        rows = snaps.get(iv['cond']) or []
        i = bisect.bisect_right([float(b['ts']) for b in rows], iv['t0']) - 1
        snap = rows[i] if i >= 0 else None
        if snap is not None and snap.get('empty') is True:
            # A tombstone makes the fallback snapshot unknown.  A quote-time
            # q_bid remains decisive below, but no old ask may cross the gap.
            snap = None
        bid_s = sz_s = ask = None
        if snap is not None:
            bid_s, sz_s = snap.get(iv['leg'] + '_bid'), (snap.get(iv['leg'] + '_bid_sz') or 0.0)
            ask = snap.get(iv['leg'] + '_ask')
        if iv.get('q_ask') is not None:       # quote-time ask wins once recorded
            ask = float(iv['q_ask'])
        if iv.get('q_bid') is not None:
            out[id(iv)] = (float(iv['q_bid']), float(iv.get('q_bid_sz') or 0.0),
                           None if ask is None else float(ask), 'quote')
        elif snap is None:
            out[id(iv)] = (None, 0.0, None, 'unknown')
        else:
            out[id(iv)] = (None if bid_s is None else float(bid_s), float(sz_s or 0.0),
                           None if ask is None else float(ask), 'snapshot')
    return out


def shift_joins(ivs, levels, tick=None):
    """Counterfactual: re-price every JOIN quote one tick better.

    A JOIN ('our price == the resting best bid') sits BEHIND the makers already
    at that level, so a print has to clear their size before it reaches us.  One
    tick above the recorded best bid makes us the HEAD (ahead = 0).  We refuse to
    shift when the new price would touch/cross the recorded ask: that order would
    be a taker and post_only would reject it.

    Returns (n_shifted, n_skipped_crossing, n_skipped_unknown).
    """
    tick = tick or {}
    shifted = skipped = unknown = 0
    for iv in ivs:
        bid, _sz, ask, src = levels.get(id(iv), (None, 0.0, None, 'unknown'))
        if bid is None:
            unknown += 1
            continue
        if abs(iv['price'] - bid) > EPS:            # not a join (head or behind)
            continue
        t = tick.get(iv['cond']) or 0.001
        new = round(iv['price'] + t, 6)
        if ask is None or new >= ask - EPS:
            skipped += 1
            continue
        iv['price'] = new
        shifted += 1
    return shifted, skipped, unknown


def ahead_of(iv, mode, levels):
    """(size ahead of us at our level, unknown?) under the FIFO model.

      our price >  quote-time best bid -> 0          we CREATED the level: HEAD
      our price == quote-time best bid -> q_bid_sz   we JOINED a resting level
      our price <  quote-time best bid -> q_bid_sz   we sit behind the top level
                                         (a lower bound: deeper levels a sweep
                                          must clear first are not modelled)
    """
    if mode == 'optimistic':
        return 0.0, False
    bid, sz, _ask, src = levels.get(id(iv), (None, float(iv.get('q_bid_sz') or 0.0), None, 'unknown'))
    if bid is None:
        return 0.0, True                    # unknown -> 0 ahead (run reports it)
    if iv['price'] > bid + EPS:
        return 0.0, False
    return sz, False


def level_class(iv, levels):
    """'head' / 'join' / 'behind' / '?' for the level our quote opened."""
    bid = levels.get(id(iv), (None, 0.0, None, 'unknown'))[0]
    if bid is None:
        return '?'
    if iv['price'] > bid + EPS:
        return 'head'
    if iv['price'] < bid - EPS:
        return 'behind'
    return 'join'


def _event_ts(event):
    try:
        ts = float(event.get('ts') or 0.0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return ts if ts > 0 else 0.0


def _settle_event_definite(event):
    """Whether an in-window settle event can safely clear inventory.

    A two-sided zero-payout row (or an equal payout on both held legs) does not
    identify a winner.  It must remain unresolved rather than being silently
    treated as a YES or NO settlement.
    """
    if isinstance(event.get('winner'), bool):
        return True
    try:
        y = max(0.0, float(event.get('yes') or 0.0))
        n = max(0.0, float(event.get('no') or 0.0))
        payout = max(0.0, float(event.get('payout') or 0.0))
    except (TypeError, ValueError, OverflowError):
        return False
    if y > EPS and n > EPS:
        tol = max(1e-3, 0.01 * max(y, n, 1.0))
        return (abs(payout - y) <= tol) != (abs(payout - n) <= tol)
    return True


def _apply_window_event(inv, event):
    """Apply one inventory-changing event to a replay position map."""
    cond = event.get('cond')
    typ = event.get('ev')
    if not cond:
        return
    if typ == 'settle':
        if _settle_event_definite(event):
            inv.pop(cond, None)
            return True
        return False
    pos = inv.setdefault(cond, dict(yes=0.0, no=0.0,
                                    yes_cost=0.0, no_cost=0.0))
    if typ in ('complete', 'complete_naked'):
        leg = event.get('leg')
        if leg not in ('yes', 'no'):
            return False
        try:
            qty = max(0.0, float(event.get('size') or 0.0))
            px = float(event.get('price') or 0.0)
        except (TypeError, ValueError, OverflowError):
            return
        if not (qty > EPS and math.isfinite(px) and 0 <= px <= 1):
            return False
        pos[leg] += qty
        pos[leg + '_cost'] += qty * px
    elif typ in ('flatten', 'flatten_naked'):
        leg = event.get('leg')
        if leg not in ('yes', 'no'):
            return False
        try:
            qty = min(max(0.0, float(event.get('size') or 0.0)),
                      max(0.0, pos.get(leg, 0.0)))
            avg = float(event.get('avg') or 0.0)
        except (TypeError, ValueError, OverflowError):
            return
        if qty <= EPS:
            return False
        if avg <= 0 and pos.get(leg, 0.0) > EPS:
            avg = pos.get(leg + '_cost', 0.0) / pos[leg]
        pos[leg] -= qty
        pos[leg + '_cost'] -= avg * qty
        if pos[leg] <= EPS:
            pos[leg] = 0.0
            pos[leg + '_cost'] = 0.0
    return False


def simulate(groups, hits, mode='queue', levels=None, inv=None,
             min_edge=MIN_EDGE, window_events=None, t_max=None, t_min=None):
    """Replay every print against the intervals; return (fills, merged, realized).

    Intervals start from their FULL size (see module docstring: `remaining` in
    state.json already has the desk's bookings subtracted).

    `inv` (mutable, from seed_inventory) is the desk's inventory at the window
    start.  The mirror of shadow.process_prints is exact here:
      * a fill is only accepted while the opposite leg keeps the pair
        <= 1 - min_edge (the live desk cancels the opposite quote on a fill);
      * pairs are merged as soon as they complete, booking $1 - cost basis.
    Without the seeded inventory the window number is not comparable to the
    desk's own realized: a leg bought before the window still pairs with a fill
    inside it, and that gain is invisible to a zero-inventory replay.
    """
    if inv is None:
        inv = {}
    fills, merged, realized, unknown_iv = [], 0.0, 0.0, 0
    stats = dict(ahead_eaten=0.0, reach=0.0, head=0, join=0, behind=0, **{'?': 0})

    events_by_cond = {}
    for event in window_events or []:
        if event.get('ev') not in ('settle', 'complete', 'complete_naked',
                                   'flatten', 'flatten_naked'):
            continue
        ts = _event_ts(event)
        if (ts <= 0 or (t_min is not None and ts < t_min)
                or (t_max is not None and ts >= t_max)):
            continue
        events_by_cond.setdefault(event.get('cond'), []).append((ts, event))
    for rows in events_by_cond.values():
        rows.sort(key=lambda pair: pair[0])
    event_cursor = {cond: 0 for cond in events_by_cond}
    resolved = set()

    def apply_events(cond, before=None):
        rows = events_by_cond.get(cond) or []
        i = event_cursor.get(cond, 0)
        while i < len(rows):
            ts, event = rows[i]
            if before is not None and ts >= before:
                break
            if _apply_window_event(inv, event):
                resolved.add(cond)
            i += 1
        event_cursor[cond] = i

    def pos_of(cond):
        return inv.setdefault(cond, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))

    def cap_ok(r, acq_leg, price):
        opp = 'no' if acq_leg == 'yes' else 'yes'
        if r[opp] > EPS and (r[opp + '_cost'] / r[opp]) + price > 1 - min_edge:
            return False
        return True

    def book(r, leg, size, price):
        """Add a fill and merge a complete pair immediately (shadow merges at the
        end of every cycle; a 90s delay is immaterial to the totals)."""
        nonlocal merged, realized
        r[leg] += size
        r[leg + '_cost'] += size * price
        m = min(r['yes'], r['no'])
        if m > EPS:
            ya = r['yes_cost'] / r['yes'] if r['yes'] else 0.0
            na = r['no_cost'] / r['no'] if r['no'] else 0.0
            realized += m * (1.0 - ya - na)
            merged += m
            r['yes'] -= m; r['no'] -= m
            r['yes_cost'] -= ya * m; r['no_cost'] -= na * m

    for (cond, leg), g in groups.items():
        ev = hits.get((cond, leg))
        if ev is None:
            continue
        for iv in g:
            iv['_rem'] = float(iv['size'])       # REBUILD (see module docstring)
            iv['_ahead'], unk = ahead_of(iv, mode, levels or {})
            unknown_iv += 1 if unk else 0
        for (ts, kind, px, sz) in ev:
            apply_events(cond, before=ts)
            if cond in resolved:
                continue
            cands = []
            for iv in g:
                t_end = iv.get('t1')
                # Intervals are half-open [t0, t1).  A replacement closes the
                # old interval at the same second the new one opens; accepting
                # t1 here would let one print fill both copies.
                if ts < iv['t0'] or (t_end is not None and ts >= t_end):
                    continue
                if kind == 'sell':
                    if px <= iv['price'] + EPS:
                        cands.append(iv)
                else:
                    if iv['price'] >= (1 - px) - EPS:
                        cands.append(iv)
            if not cands:
                continue
            stats['reach'] += sz
            r = pos_of(cond)
            cands = [iv for iv in cands if cap_ok(r, iv['leg'], iv['price'])]
            if not cands:
                continue
            # A taker sweep hits the highest bid first.  The old ascending sort
            # on SELL filled the worst rung first, diverging from the replay
            # and from exchange matching.
            cands.sort(key=lambda iv: (-iv['price'], iv['t0']))
            left = sz
            for iv in cands:
                if left <= EPS:
                    break
                ahead = iv['_ahead']
                if ahead > EPS:                       # queue ahead of us eats first
                    before = left
                    eaten = min(ahead, left)
                    iv['_ahead'] = ahead - eaten
                    stats['ahead_eaten'] += eaten
                    left -= eaten
                    if left <= EPS:
                        break
                take = min(left, iv['_rem'])
                if take <= EPS:
                    continue
                iv['_rem'] -= take
                left -= take
                book(r, iv['leg'], take, iv['price'])
                fills.append(dict(ts=ts, cond=cond, leg=leg, price=iv['price'],
                                  size=take, cause='sell' if kind == 'sell' else 'mint'))
    for cond in events_by_cond:
        apply_events(cond)
    fills.sort(key=lambda f: f['ts'])
    return fills, merged, realized, unknown_iv, stats


def apply_merges(fills, min_edge=MIN_EDGE):
    """Same pair-cost cap + $1 merge rule as shadow.py (do_merges/process_prints)."""
    pos, realized, merged, dropped = {}, 0.0, 0.0, 0
    for f in fills:
        p = pos.setdefault(f['cond'], dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
        opp = 'no' if f['leg'] == 'yes' else 'yes'
        if p[opp] > EPS and (p[opp + '_cost'] / p[opp]) + f['price'] > 1 - min_edge:
            dropped += 1
            continue
        p[f['leg']] += f['size']
        p[f['leg'] + '_cost'] += f['size'] * f['price']
        m = min(p['yes'], p['no'])
        if m > EPS:
            ya = p['yes_cost'] / p['yes'] if p['yes'] else 0.0
            na = p['no_cost'] / p['no'] if p['no'] else 0.0
            realized += m * (1.0 - ya - na)
            merged += m
            p['yes'] -= m; p['no'] -= m
            p['yes_cost'] -= ya * m; p['no_cost'] -= na * m
    return realized, merged, dropped


def seed_inventory(state_dir, t_min, verbose=False):
    """Reconstruct the desk's inventory at the window start FROM THE EVENT LOG.

    Not from state.json's positions: those are current, and un-booking only the
    events stamped inside the window leaves the boundary ambiguous (a print from
    t_min-60 booked at t_min+20, merged at t_min+30 -- is it inside or outside?).

    Instead we replay the whole epoch the way the desk booked it:
      * fills are keyed by print_ts (the desk can only book a print after it was
        printed, so a merge before t_min can only consume fills printed before
        t_min -- the two boundaries are consistent);
      * settles are keyed by ts and ZERO the condition (a resolved market must
        not leave phantom legs that would block cap_ok for the rest of the run);
      * pairs are merged continuously, so no stale complete pair survives;
      * complete_naked/flatten_naked inventory changes are applied too.
    A zero-inventory replay cannot see gains where one leg predates the window:
    measured $1.46 vs the desk's $4.47 of in-window merge gain."""
    inv = {}
    path = os.path.join(state_dir, 'events.jsonl')
    if not os.path.exists(path):
        return inv
    events = []
    for line in open(path):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get('ev') in ('fill', 'settle', 'complete', 'flatten'):
            events.append(e)
    def economic_time(e):
        if e.get('ev') == 'fill':
            return float(e.get('print_ts') if e.get('print_ts') is not None
                         else e.get('ts') or 0)
        return float(e.get('ts') or 0)

    # Fills belong at their PRINT time, not the (possibly much later) booking
    # time.  Sorting by booking time can put a pre-window fill after the settle
    # that should wipe its market, leaving phantom inventory in the seed.
    events.sort(key=economic_time)
    for e in events:
        if e['ev'] == 'settle':
            if e.get('ts', 0) < t_min:
                if _settle_event_definite(e):
                    inv.pop(e.get('cond'), None)
            continue
        if e['ev'] == 'fill':
            fill_ts = e.get('print_ts')
            if fill_ts is None:
                fill_ts = e.get('ts', 0)
            if fill_ts >= t_min:
                continue
            r = inv.setdefault(e['cond'], dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
            r[e['leg']] += e['size']
            r[e['leg'] + '_cost'] += e['size'] * e['price']
        elif e['ev'] == 'complete':
            if e.get('ts', 0) >= t_min:
                continue
            r = inv.setdefault(e['cond'], dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
            r[e['leg']] += e['size']
            r[e['leg'] + '_cost'] += e['size'] * e['price']
        elif e['ev'] == 'flatten':
            if e.get('ts', 0) >= t_min:
                continue
            r = inv.get(e['cond'])
            if not r:
                continue
            qty = min(float(e.get('size') or 0.0), r.get(e['leg'], 0.0))
            if qty <= EPS:
                continue
            avg = float(e.get('avg') or 0.0)
            if avg <= 0 and r.get(e['leg'], 0.0) > EPS:
                avg = r.get(e['leg'] + '_cost', 0.0) / r[e['leg']]
            r[e['leg']] -= qty
            r[e['leg'] + '_cost'] -= avg * qty
            if r[e['leg']] <= 1e-9:
                r[e['leg']] = 0.0
                r[e['leg'] + '_cost'] = 0.0
        else:
            continue
        m = min(r['yes'], r['no'])
        if m > EPS:                       # the desk merges every cycle
            ya = r['yes_cost'] / r['yes'] if r['yes'] else 0.0
            na = r['no_cost'] / r['no'] if r['no'] else 0.0
            r['yes'] -= m; r['no'] -= m
            r['yes_cost'] -= ya * m; r['no_cost'] -= na * m
    inv = {c: r for c, r in inv.items()
           if r.get('yes', 0.0) > 1e-9 or r.get('no', 0.0) > 1e-9}
    if verbose:
        legs = sum(p['yes'] + p['no'] for p in inv.values())
        print(f"  seed: {len(inv)} conditions, {legs:.1f} legs carried into the window")
    return inv


def desk_window_pnl(state_dir, t_min, t_max=None):
    """The desk's OWN realised gain for the same window (merge gains + settle
    pnl), for a like-for-like sanity check of the replay's accounting."""
    gain = 0.0
    path = os.path.join(state_dir, 'events.jsonl')
    if not os.path.exists(path):
        return 0.0
    for line in open(path):
        try:
            e = json.loads(line)
        except Exception:
            continue
        ts = e.get('ts', 0)
        if ts < t_min or (t_max is not None and ts >= t_max):
            continue
        if e['ev'] == 'merge':
            gain += e.get('gain', 0.0)
        elif e['ev'] == 'flatten':
            gain += e.get('pnl', 0.0)
        elif e['ev'] == 'settle':
            gain += e.get('pnl', 0.0)
    return gain


def recorded_fills(state_dir, t_min, t_max=None):
    out = []
    path = os.path.join(state_dir, 'events.jsonl')
    if not os.path.exists(path):
        return out
    for line in open(path):
        try:
            e = json.loads(line)
        except Exception:
            continue
        ts = e.get('print_ts')
        if ts is None:
            ts = e.get('ts', 0)
        if (e.get('ev') == 'fill' and ts >= t_min
                and (t_max is None or ts < t_max)):
            out.append(e)
    return out


def _fill_economic_key(f, recorded=False):
    """Identity of one economic fill, not just condition/leg/price.

    A partial replay fill must not satisfy a different-sized recorded print,
    and a fill in another second is not evidence of the same fill.
    """
    raw_ts = f.get('print_ts') if recorded else f.get('ts')
    if raw_ts is None:
        raw_ts = f.get('ts')
    try:
        ts = round(float(raw_ts or 0.0), 6)
    except (TypeError, ValueError, OverflowError):
        ts = 0.0
    try:
        size = round(float(f.get('size') or 0.0), 6)
    except (TypeError, ValueError, OverflowError):
        size = 0.0
    try:
        price = round(float(f.get('price') or 0.0), 6)
    except (TypeError, ValueError, OverflowError):
        price = 0.0
    return (f.get('cond'), f.get('leg'), size, price, ts)


def coverage(fills, rec):
    """How many recorded fills the replay reproduces, using full economic keys."""
    mine, theirs = {}, {}
    for f in fills:
        k = _fill_economic_key(f)
        mine[k] = mine.get(k, 0) + 1
    for e in rec:
        k = _fill_economic_key(e, recorded=True)
        theirs[k] = theirs.get(k, 0) + 1
    matched = sum(min(v, theirs.get(k, 0)) for k, v in mine.items())
    return dict(recorded=len(rec), replayed=len(fills), matched=matched,
                coverage=(matched / len(rec)) if rec else 0.0,
                replay_only=sum(mine.values()) - matched,
                missed=len(rec) - matched)


def replay(state_dir, mode='queue', validate=False, quiet=False, seed=True,
           ledger=None, shift=False):
    st = json.load(open(os.path.join(state_dir, 'state.json')))
    ivs = list(st['intervals'])
    if not ivs:
        print("no intervals recorded yet")
        return None
    tok = load_tokens()
    t0 = min(iv['t0'] for iv in ivs)
    conds = {iv['cond'] for iv in ivs}
    t_end = max((iv.get('t1') or iv['t0']) for iv in ivs)
    prints = load_prints(conds, t0, t_end)
    levels = load_levels(ivs, t0)
    shift_info = None
    if shift:
        shift_info = shift_joins(ivs, levels, load_ticks())
    groups, hits = build_hits(ivs, tok, prints)
    unmapped = sum(1 for c in conds if c not in tok)

    inv0 = seed_inventory(state_dir, t0, verbose=not quiet) if seed else {}
    window_events = []
    path = os.path.join(state_dir, 'events.jsonl')
    if os.path.exists(path):
        for line in open(path):
            try:
                event = json.loads(line)
            except Exception:
                continue
            if event.get('ev') in ('settle', 'complete', 'complete_naked',
                                   'flatten', 'flatten_naked'):
                window_events.append(event)
    fills, merged, realized, _unknown_iv, stats = simulate(
        groups, hits, mode, levels, inv0,
        window_events=window_events, t_max=t_end, t_min=t0)
    for iv in ivs:                       # level classes over ALL window intervals
        stats[level_class(iv, levels)] += 1
    srcs = Counter(v[3] for v in levels.values())
    desk_gain = desk_window_pnl(state_dir, t0, t_end)

    out = dict(fills=len(fills), merged=merged, realized=realized, desk_gain=desk_gain,
               intervals=len(ivs), unmapped=unmapped, levels_src=dict(srcs),
               size=sum(f['size'] for f in fills), t0=t0, stats=stats,
               shift=shift_info,
               window=(t_end - t0))
    if validate:
        out['validate'] = coverage(fills, recorded_fills(state_dir, t0, t_end))
    if not quiet:
        print(f"{state_dir}  mode={mode}  intervals={len(ivs)}  "
              f"window {out['window']/60:.0f}min"
              + (f"  (unmapped conds: {unmapped})" if unmapped else ""))
        if shift_info:
            print(f"  --shift-joins: re-priced {shift_info[0]} JOINs one tick better"
                  f"  (refused {shift_info[1]}: would cross the ask;"
                  f"  {shift_info[2]} unknown)"
                  + ("   [COUNTERFACTUAL: the desk did NOT quote like this]"
                     if mode != 'optimistic' else ""))
        print(f"  fills {out['fills']:5d}  size {out['size']:9.1f}  "
              f"merged {out['merged']:8.1f} sets  realized ${out['realized']:7.2f}"
              f"   (desk booked ${out['desk_gain']:.2f} in the same window)")
        if mode != 'optimistic':
            n = max(1, len(ivs))
            print(f"  ahead source: quote-time {srcs.get('quote', 0)}  "
                  f"snapshot {srcs.get('snapshot', 0)}  unknown->0 {srcs.get('unknown', 0)}")
            print(f"  levels: head {stats['head']} ({stats['head']/n:.0%})  "
                  f"join {stats['join']} ({stats['join']/n:.0%})  "
                  f"behind {stats['behind']} ({stats['behind']/n:.0%})  ? {stats['?']}"
                  f"  |  queue absorbed {stats['ahead_eaten']:.0f} of "
                  f"{stats['reach']:.0f} print size reaching our levels")
        if validate:
            v = out['validate']
            note = ('' if mode == 'optimistic' else
                    '   [FIFO denies fills the shadow booked -> lower by design]')
            print(f"  validate: recorded {v['recorded']} vs replayed {v['replayed']} "
                  f"-> matched {v['matched']} ({v['coverage']:.0%} coverage; "
                  f"replay-only {v['replay_only']}, missed {v['missed']}){note}")
    if ledger and out:
        row = dict(ts=int(time.time()), state_dir=state_dir, mode=mode, seed=seed,
                   **{k: v for k, v in out.items() if k != 'validate'})
        if 'validate' in out:
            row['coverage'] = out['validate']['coverage']
        with open(ledger, 'a') as fh:
            fh.write(json.dumps(row) + '\n')
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state-dir', default='data/shadow')
    ap.add_argument('--mode', choices=('queue', 'optimistic'), default='queue')
    ap.add_argument('--validate', action='store_true')
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--no-seed', action='store_true',
                    help='zero starting inventory: only pairs whose BOTH legs '
                         'were filled inside the window count (flow view)')
    ap.add_argument('--shift-joins', action='store_true',
                    help='COUNTERFACTUAL: re-price every JOIN one tick better (HEAD) '
                         'and replay; never crosses the recorded ask')
    ap.add_argument('--ledger', default=None,
                    help='append the result as one JSON line (rolling record). '
                         'Add --validate so the row carries the coverage self-check; '
                         'coverage is only meaningful for --mode optimistic')
    a = ap.parse_args()
    replay(a.state_dir, a.mode, a.validate, a.quiet, seed=not a.no_seed,
           ledger=a.ledger, shift=a.shift_joins)


if __name__ == '__main__':
    main()
