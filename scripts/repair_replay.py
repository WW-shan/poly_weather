#!/usr/bin/env python3
"""Replay an arm's event ledger with per-print size caps.

The shadow desk can re-process an old print after a restart (recent_keys is
only 4k entries).  This tool rebuilds a corrected historical ledger:
  * fills on the same (print_ts, cond) are capped at the print's total size;
  * merges are capped at available inventory and their gain is recomputed;
  * settles are replayed from the event's payout (winner inferred).

It is an analysis/recovery tool, not a live state writer.  Output is JSON with
realized/cash/cohort P&L and the dropped fill shares.
"""
import argparse
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def print_size_maps(paths):
    """Return condition-level and asset-level print-size caps.

    The condition-level map is kept for legacy callers/tests.  The asset-level
    map is the authoritative cap: one condition can have YES and NO prints in
    the same second, and a fill on one asset must not consume the other
    asset's print size.
    """
    by_cond = collections.defaultdict(float)
    by_asset = collections.defaultdict(float)
    seen = set()
    for p in paths:
        if not os.path.exists(p):
            continue
        for line in open(p):
            try:
                t = json.loads(line)
            except Exception:
                continue
            k = (t.get('ts'), t.get('cond'), t.get('asset'), t.get('price'),
                 t.get('size'), t.get('side'), t.get('wallet'))
            if k in seen:
                continue
            seen.add(k)
            sz = float(t.get('size') or 0)
            ts, cond = t.get('ts'), t.get('cond')
            by_cond[(ts, cond)] += sz
            asset = t.get('asset')
            if asset:
                by_asset[(ts, cond, asset)] += sz
    return dict(by_cond), dict(by_asset)


def print_sizes(paths):
    """Condition-level caps (backward-compatible helper)."""
    return print_size_maps(paths)[0]


def replay(events, sizes, since=0, ends=None, asset_sizes=None):
    sizes = dict(sizes)
    asset_sizes = dict(asset_sizes) if asset_sizes is not None else None
    cash = realized = 0.0
    pos = {}
    cohort = collections.defaultdict(float)
    dropped = 0.0
    def economic_time(e):
        raw = (e.get('print_ts') if e.get('ev') == 'fill'
               and e.get('print_ts') is not None else e.get('ts'))
        try:
            return float(raw or 0)
        except (TypeError, ValueError, OverflowError):
            return 0.0

    ordered = sorted(enumerate(events),
                     key=lambda item: (economic_time(item[1]), item[0]))
    for _original_pos, e in ordered:
        event_ts = economic_time(e)
        if event_ts < since:
            continue
        c = e.get('cond')
        if not c:
            continue
        if e.get('ev') == 'fill':
            original = float(e.get('size') or 0)
            take = original
            asset = e.get('asset')
            akey = ((e.get('print_ts'), c, asset)
                    if asset and asset_sizes is not None else None)
            allow = asset_sizes.get(akey) if akey is not None else None
            if allow is not None:
                take = min(take, max(0.0, allow))
                asset_sizes[akey] = allow - take
            else:
                # Legacy events may have no asset.  Fall back to the
                # condition-level cap rather than silently uncapping them.
                key = (e.get('print_ts'), c)
                allow = sizes.get(key)
                if allow is not None:
                    take = min(take, max(0.0, allow))
                    sizes[key] = allow - take
            if take <= 1e-9:
                dropped += original
                continue
            if take < original:
                dropped += original - take
            p = pos.setdefault(c, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
            leg = e['leg']
            px = float(e.get('price') or 0)
            p[leg] += take
            p[leg + '_cost'] += take * px
            cash -= take * px
        elif e.get('ev') == 'complete':
            # Taker purchase of the missing leg.  It is not a print-capped
            # maker fill, but it changes inventory/cash and must be replayed
            # before the following merge.
            leg = e.get('leg')
            if leg not in ('yes', 'no'):
                continue
            qty = float(e.get('size') or 0)
            px = float(e.get('price') or 0)
            if qty <= 1e-9:
                continue
            p = pos.setdefault(c, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
            p[leg] += qty
            p[leg + '_cost'] += qty * px
            cash -= qty * px
        elif e.get('ev') == 'flatten':
            # Sale of a residual leg: remove its cost basis and book the P&L
            # carried by the event (or recompute it from avg if absent).
            leg = e.get('leg')
            p = pos.get(c)
            if not p or leg not in ('yes', 'no'):
                continue
            ev_qty = float(e.get('size') or 0)
            qty = min(ev_qty, p[leg])
            if qty <= 1e-9:
                continue
            px = float(e.get('price') or 0)
            avg = float(e.get('avg') or 0)
            if avg <= 0 and p[leg] > 0:
                avg = p[leg + '_cost'] / p[leg]
            pnl = float(e.get('pnl')) if e.get('pnl') is not None else qty * (px - avg)
            if e.get('pnl') is not None and ev_qty > 0 and qty < ev_qty - 1e-9:
                pnl *= qty / ev_qty
            p[leg] -= qty
            p[leg + '_cost'] -= avg * qty
            if p[leg] <= 1e-9:
                p[leg] = 0.0
                p[leg + '_cost'] = 0.0
            cash += qty * px
            realized += pnl
            if ends:
                cohort[ends.get(c, '?')] += pnl
        elif e.get('ev') == 'merge':
            p = pos.get(c)
            if not p:
                continue
            m = min(float(e.get('size') or 0), p['yes'], p['no'])
            if m <= 1e-9:
                continue
            ya = p['yes_cost'] / p['yes'] if p['yes'] else 0.0
            na = p['no_cost'] / p['no'] if p['no'] else 0.0
            gain = m * (1.0 - ya - na)
            p['yes'] -= m; p['no'] -= m
            p['yes_cost'] -= ya * m; p['no_cost'] -= na * m
            cash += m; realized += gain
            if ends:
                cohort[ends.get(c, '?')] += gain
        elif e.get('ev') == 'settle':
            p = pos.get(c)
            if not p:
                continue
            y, n = float(e.get('yes') or 0), float(e.get('no') or 0)
            payout = float(e.get('payout') or 0)
            tol = max(1e-3, 0.01 * max(y, n, 1.0))
            if y > 1e-9 and n > 1e-9:
                # A two-sided settle does not identify a winner when the
                # payout matches both legs (or neither, e.g. payout zero).
                # Leave it unresolved rather than guessing YES/NO.
                matches_yes = abs(payout - y) <= tol
                matches_no = abs(payout - n) <= tol
                if matches_yes == matches_no:
                    py = None
                else:
                    py = 1.0 if matches_yes else 0.0
            elif payout <= 1e-9:
                # A zero payout on a one-sided position means that held leg
                # lost; the event still identifies the outcome for our book.
                py = 0.0 if y > 1e-9 and n <= 1e-9 else 1.0
            elif y > 1e-9 and abs(payout - y) <= tol:
                py = 1.0
            elif n > 1e-9 and abs(payout - n) <= tol:
                py = 0.0
            else:
                py = None
            if py is None:
                continue
            payout = p['yes'] * py + p['no'] * (1.0 - py)
            cost = p['yes_cost'] + p['no_cost']
            cash += payout; realized += payout - cost
            if ends:
                cohort[ends.get(c, '?')] += payout - cost
            p['yes'] = p['no'] = p['yes_cost'] = p['no_cost'] = 0.0
    return dict(cash=round(cash, 6), realized=round(realized, 6),
                dropped_shares=round(dropped, 6), positions=pos,
                cohort={k: round(v, 6) for k, v in cohort.items()})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state', required=True)
    ap.add_argument('--events', required=True)
    ap.add_argument('--prints', nargs='+',
                    default=['data/tape/gt.jsonl', 'data/tape/trades.jsonl'])
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    st = json.load(open(a.state))
    ev = [json.loads(l) for l in open(a.events) if l.strip()]
    from cohort_preview import cond_end_map
    ends = cond_end_map()[0]
    by_cond, by_asset = print_size_maps(a.prints)
    out = replay(ev, by_cond, since=int(st.get('started', 0)), ends=ends,
                 asset_sizes=by_asset)
    print(f"realized {out['realized']:+.2f}  cash {out['cash']:+.2f}  "
          f"dropped {out['dropped_shares']:.2f} shares")
    for k, v in sorted(out['cohort'].items()):
        print(f"  {k}: {v:+.2f}")
    if a.json:
        json.dump(out, open(a.json, 'w'), indent=1)


if __name__ == '__main__':
    main()
