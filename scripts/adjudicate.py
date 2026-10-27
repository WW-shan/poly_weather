#!/usr/bin/env python3
"""Final adjudication of the shadow experiment once markets settle.

The shadow desk keeps TWO books on the same tape:
  * data/shadow      symmetric market-making (buy both legs, merge the spread)
  * data/shadow_vg   value-gated (only bid a leg priced <= our weather fair value)

`eq_wx` (open inventory marked at our own weather p_yes) is CIRCULAR for the
value-gate arm -- the gate selects legs exactly the model likes -- so the only
honest verdict uses **realized (merges) + settled (redemptions)**:

  python3 scripts/adjudicate.py                      # both arms
  python3 scripts/adjudicate.py --dirs data/shadow   # one arm
  python3 scripts/adjudicate.py --watch --interval 900
"""
import sys, os, json, glob, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pmlib
from pmlib import fetch, resolved_winner, market_due

def winner_of(cond, cache):
    # closed-market resolutions are immutable -> cached on disk (pmlib.resolved_winner)
    return resolved_winner(cond, cache)

def _qre_realized(qre, idx):
    """Realized from one side of a queue-replay result pair.

    queue_replay.replay() may return None for a side (observed during the
    2026-10-18 network wedge: empty tape -> None), which must never take the
    settlement verdict down with it."""
    try:
        item = qre[idx]
    except (TypeError, IndexError):
        return None
    return item.get('realized') if isinstance(item, dict) else None


def arm_report(d, cache, live_marks=False):
    sp = os.path.join(d, 'state.json')
    if not os.path.exists(sp):
        print(f"\n### {d}: no state.json"); return None
    st = pmlib.load_json_strict(sp)
    if not isinstance(st, dict) or not isinstance(st.get('positions') or {}, dict):
        raise ValueError(f'{sp}: invalid state structure')
    run0 = st.get('started', 0)
    ev = []
    ep = os.path.join(d, 'events.jsonl')
    if os.path.exists(ep):
        for _lineno, e in pmlib.iter_jsonl(ep, strict=True,
                                           require_object=True):
            if e.get('ts', 0) >= run0: ev.append(e)
    fills = [e for e in ev if e.get('ev') == 'fill']
    merges = [e for e in ev if e.get('ev') == 'merge']
    settles = [e for e in ev if e.get('ev') == 'settle']
    completes = [e for e in ev if e.get('ev') == 'complete']
    flattens = [e for e in ev if e.get('ev') == 'flatten']
    pos = {c: p for c, p in st.get('positions', {}).items() if p['yes'] > 0 or p['no'] > 0}

    # realized now = merges booked + any settles already recorded
    realized = st.get('realized', 0.0)
    settled_now_pay = settled_now_cost = 0.0
    closed_rows, open_rows = [], []
    now = time.time()
    for cond, p in sorted(pos.items(), key=lambda kv: -(kv[1]['yes_cost'] + kv[1]['no_cost'])):
        cost = p['yes_cost'] + p['no_cost']
        # a market cannot resolve before its endDate -> skip the CLOB fetch for
        # positions still in the future (keeps the hourly daemon fast)
        if not market_due(p.get('end'), now):
            open_rows.append((cond, p, cost)); continue
        w = winner_of(cond, cache)
        if w is None:
            open_rows.append((cond, p, cost)); continue
        pay = p['yes'] * (1.0 if w['yes'] else 0.0) + p['no'] * (1.0 if w['no'] else 0.0)
        closed_rows.append((cond, p, cost, pay, pay - cost))
        settled_now_pay += pay; settled_now_cost += cost

    open_cost = sum(c for _, _, c in open_rows)
    open_sz = sum(p['yes'] + p['no'] for _, p, _ in open_rows)
    merge_gain = sum(m.get('gain', 0.0) for m in merges)
    sets = sum(m.get('size', 0.0) for m in merges)
    flatten_gain = sum(float(f.get('pnl') or 0.0) for f in flattens)
    complete_cost = sum(float(c.get('size') or 0.0) * float(c.get('price') or 0.0)
                        for c in completes)
    # realized that is NOT from merges/flattens = settled in past runs.
    # complete is a taker purchase; its gain is already in the following merge.
    realized_settled_past = realized - merge_gain - flatten_gain
    total_realized = realized + (settled_now_pay - settled_now_cost)

    print(f"\n### {d}")
    print(f"  cycles {st.get('cycle')}  fills {len(fills)}  "
          f"mint {100*sum(1 for f in fills if f.get('cause')=='mint')/max(len(fills),1):.0f}%")
    print(f"  merges {len(merges)}  sets {sets:.1f}  merge gain ${merge_gain:+.2f}"
          f"  (avg/set {100*merge_gain/sets if sets else 0:.2f}%)")
    if flattens or completes:
        print(f"  flattens {len(flattens)}  pnl ${flatten_gain:+.2f}   "
              f"completes {len(completes)}  cost ${complete_cost:.2f}")
    print(f"  settled past runs ${realized_settled_past:+.2f}  ({len(settles)} events)")
    print(f"  NEWLY settled positions {len(closed_rows)}: cost ${settled_now_cost:.2f} -> "
          f"pay ${settled_now_pay:.2f}  pnl ${settled_now_pay-settled_now_cost:+.2f}")
    print(f"  open inventory {open_sz:.0f} sh  cost ${open_cost:.2f}  ({len(open_rows)} buckets)")
    print(f"  ---> REALIZED TOTAL (merges+settled) ${total_realized:+.2f}"
          f"   vs eq_wx ${st.get('eq_wx',0):+.2f} (CIRCULAR, ignore for A/B)")
    # capital efficiency (§65): the A/B verdict in dollars ignores how much
    # capital each arm tied up.  Reconstructed from the event log.
    cap, cap_raw = {}, None
    try:
        import capital_efficiency as _ce
        _s = _ce.series(d)
        if _s:
            cap_raw = _s
            (avg_cost, avg_sh, _), span, real = _ce.twa(_s[0])
            hours = span / 3600.0
            rate = _s[2] / hours if hours else 0.0
            cap = dict(avg_inv=avg_cost, roi=(real / avg_cost) if avg_cost else None,
                       turnover=(_s[1] / avg_cost) if avg_cost else None,
                       holding=(avg_sh / rate) if rate else None,
                       t0=_s[0][0][0])
            print(f"  capital: avg inventory ${avg_cost:.0f}  "
                  f"realized/avg-inv {100*(cap['roi'] or 0):+.2f}%  "
                  f"turnover {(cap['turnover'] or 0):.2f}x  "
                  f"holding {(cap['holding'] or 0):.1f}h")
    except Exception as e:
        print(f"  capital: unavailable ({type(e).__name__}: {str(e)[:50]})")

    # rolling FIFO queue model on the same quotes (§63): if the shadow's
    # "a print at our price is our fill" assumption is what makes the arm look
    # good, this is where it shows up.  Best-effort: never break the verdict.
    qre = None
    try:
        import queue_replay as _qr
        led = 'data/queue_replay.jsonl' if d.startswith('data/') else None
        _o = _qr.replay(d, 'optimistic', quiet=True, validate=True, ledger=led)
        _q = _qr.replay(d, 'queue', quiet=True, ledger=led)
        qre = (_o, _q)
        v = _o.get('validate') or {}
        print(f"  queue replay (2h): shadow model ${_o['realized']:+.2f} / "
              f"FIFO ${_q['realized']:+.2f}   fills {_q['fills']}/{_o['fills']}"
              f"   (desk booked ${_o['desk_gain']:+.2f}; replay self-check "
              f"{v.get('coverage', 0):.0%} of {v.get('recorded', 0)} recorded)")
    except KeyError:
        print("  queue replay (2h): no quote intervals recorded yet")
    except Exception as e:
        print(f"  queue replay (2h): unavailable ({type(e).__name__}: {str(e)[:50]})")
    # market-marked equity (§67): realized ignores open inventory and eq_wx is
    # circular; the tape/flat/CLOB marks show what the book is worth right now.
    eq = None
    if pos:
        try:
            import equity_curve as _ec
            an = _ec.summary(d, use_clob=live_marks, use_clob_history=live_marks)
            last = an['last']
            eq = dict(eq_mid=an['eq_end'], eq_flat=last['equity_flat'],
                      eq_hist=an.get('hist_end'),
                      eq_book=(an.get('clob') or {}).get('equity'),
                      eq_book_bid=(an.get('clob') or {}).get('equity_bid'),
                      dd_mid=an['dd_max'], stale=last['stale_frac'],
                      realized=last['realized'])
            print(f"  equity (market marks): mid ${eq['eq_mid']:+.2f}"
                  f" (vs realized ${eq['eq_mid']-eq['realized']:+.2f})"
                  f"  flat(0.5) ${eq['eq_flat']:+.2f}"
                  f"  stale {100*eq['stale']:.0f}%  maxDD ${eq['dd_mid']:.2f}")
            if eq.get('eq_hist') is not None:
                extra = ""
                if eq.get('eq_book') is not None:
                    extra = (f"   (live book ${eq['eq_book']:+.2f}"
                             f" / bid ${eq['eq_book_bid']:+.2f})")
                print(f"  equity (CLOB hist) ${eq['eq_hist']:+.2f}{extra}")
        except Exception as e:
            print(f"  equity: unavailable ({type(e).__name__}: {str(e)[:50]})")
    if closed_rows:
        worst = sorted(closed_rows, key=lambda r: r[4])[:5]
        print("  worst settled legs:")
        for cond, p, cost, pay, pnl in worst:
            print(f"    {cond[:12]} cost {cost:6.2f} pay {pay:6.2f} pnl {pnl:+6.2f}")
    return dict(dir=d, realized=total_realized, merge_gain=merge_gain, sets=sets,
                eq=eq,
                roi=cap.get('roi'), turnover=cap.get('turnover'),
                holding=cap.get('holding'), avg_inv=cap.get('avg_inv'),
                cap_raw=cap_raw,
                queue_fifo=_qre_realized(qre, 1),
                queue_shadow=_qre_realized(qre, 0),
                settled_new=settled_now_pay - settled_now_cost, n_settled=len(closed_rows),
                n_settle_events=len(settles),
                flatten_gain=flatten_gain, complete_cost=complete_cost,
                n_flatten=len(flattens), n_complete=len(completes),
                open_cost=open_cost, eq_wx=st.get('eq_wx', 0.0), fills=len(fills))


def _no_settlement_notice(r0, r1):
    """True only when NEITHER arm has ever settled anything.

    `n_settled` counts positions settled in THIS run.  A FINAL 100% re-run has
    n_settled=0 on both arms even though hundreds of settle events are already
    in realized; keying the notice on n_settled alone printed a false
    "no settled positions yet -- markets close at 12:00Z; re-run after".
    """
    return (r0.get('n_settled', 0) + r1.get('n_settled', 0) == 0
            and r0.get('n_settle_events', 0) + r1.get('n_settle_events', 0) == 0)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dirs', nargs='+', default=['data/shadow', 'data/shadow_vg'])
    ap.add_argument('--watch', action='store_true')
    ap.add_argument('--interval', type=int, default=900)
    ap.add_argument('--equity-live', action='store_true',
                    help='market marks: also use CLOB history + live order books (§67)')
    a = ap.parse_args()
    try: sys.stdout.reconfigure(line_buffering=True)   # logs are files, not ttys
    except Exception: pass
    while True:
        cache = {}
        print("=" * 64)
        print(f"ADJUDICATION  {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 64)
        res = [arm_report(d, cache, live_marks=a.equity_live) for d in a.dirs]
        res = [r for r in res if r]
        if len(res) == 2:
            (r0, r1) = res
            print("\n--- verdict (realized+settled, NOT eq_wx) ---")
            for r in res:
                q = (f"  FIFO(2h) ${r['queue_fifo']:+.2f}/shadow ${r['queue_shadow']:+.2f}"
                     if r.get('queue_fifo') is not None else "")
                print(f"  {r['dir']:<20} realized ${r['realized']:+.2f}   "
                      f"merge ${r['merge_gain']:+.2f}  settled ${r['settled_new']:+.2f}  "
                      f"({r['n_settled']} settled){q}")
            ra, rb = r0.get('roi'), r1.get('roi')
            if r0.get('cap_raw') and r1.get('cap_raw'):
                # fair A/B: measure both arms over the OVERLAP window (they did
                # not start together); inventory carried in still counts.
                import capital_efficiency as _ce
                t0c = max(r0['cap_raw'][0][0][0], r1['cap_raw'][0][0][0])
                vals = []
                for r in (r0, r1):
                    smp, _, _ = r['cap_raw']
                    (ac, ash, _), span, real = _ce.twa(smp, t0c)
                    vals.append((real / ac) if ac else 0.0)
                ra, rb = vals
                print(f"  capital view (overlap window, from "
                      f"{time.strftime('%m-%d %H:%M', time.localtime(t0c))}): "
                      f"{100*ra:+.2f}% vs {100*rb:+.2f}%  -> "
                      f"{'VALUE GATE' if rb > ra else 'SYMMETRIC'} WINS ON CAPITAL")
            if r0.get('eq') and r1.get('eq'):
                print("  market marks (equity_curve, §67):")
                for r in res:
                    m = r['eq']
                    extra = ""
                    if m.get('eq_hist') is not None:
                        extra += f"  hist ${m['eq_hist']:+8.2f}"
                    if m.get('eq_book') is not None:
                        extra += f"  book ${m['eq_book']:+8.2f}"
                    print(f"    {r['dir']:<20} mid ${m['eq_mid']:+8.2f}"
                          f"  flat ${m['eq_flat']:+8.2f}{extra}   stale {100*m['stale']:.0f}%")
            d = r1['realized'] - r0['realized']
            print(f"  value-gate minus symmetric: ${d:+.2f}  "
                  f"-> {'VALUE GATE WINS' if d > 0 else 'SYMMETRIC WINS' if d < 0 else 'tie'}")
            if _no_settlement_notice(r0, r1):
                print("  (no settled positions yet -- markets close at 12:00Z; re-run after)")
        if not a.watch: break
        time.sleep(a.interval)

if __name__ == '__main__':
    main()
