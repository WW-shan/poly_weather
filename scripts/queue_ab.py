#!/usr/bin/env python3
"""Same-window cross-check of the two queue instruments + the A/B arms (§63.6).

§62 (queue_check) classifies RECORDED fills with the book snapshot and replays a
hard "keep class-A only" filter over the epoch.  §63 (queue_replay) re-derives
the fills from the print tape with an explicit FIFO model.  Over the whole epoch
the two disagree about which arm is queue-robust -- because the epoch aggregates
different regimes (the class-A share drifts from 84% to ~50% during the day, and
the value-gate arm only exists after 11Z).  Matched on the SAME rolling window
they agree, and that is the comparison that matters for the A/B decision.

Run: python3 scripts/queue_ab.py [--dirs data/shadow data/shadow_vg]
"""
import os, sys, json, time, collections, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import queue_check as qc
import queue_replay as qr


def window(d):
    """(t0, window fills, window events) for one state dir."""
    st = json.load(open(os.path.join(d, 'state.json')))
    t0 = min(iv['t0'] for iv in st['intervals'])
    fills, events = qc.load_fills(d)
    return t0, [f for f in fills if f.get('print_ts', 0) >= t0], \
        [e for e in events if e.get('ts', 0) >= t0]


def hour_shares(d):
    """A/B/B_/C shares per hour -- shows the regime drift that breaks epoch sums."""
    fills, _ = qc.load_fills(d)
    idx = qc.load_books({f['cond'] for f in fills})
    bins = collections.defaultdict(collections.Counter)
    for f in fills:
        h = time.strftime('%HZ', time.localtime(f.get('print_ts') or f['ts']))
        bins[h][qc.classify(f, idx, 300)[0]] += 1
    return bins


def report(d):
    t0, fills, events = window(d)
    idx = qc.load_books({f['cond'] for f in fills})
    cls = {id(f): qc.classify(f, idx, 300)[0] for f in fills}
    n = collections.Counter(cls.values())
    allr, _ = qc.replay(events, lambda e: True)
    ar, _ = qc.replay(events, lambda e: qc.classify(e, idx, 300)[0] == 'A')
    abr, _ = qc.replay(events, lambda e: qc.classify(e, idx, 300)[0] in ('A', 'B'))
    o = qr.replay(d, 'optimistic', quiet=True, seed=False)
    q = qr.replay(d, 'queue', quiet=True, seed=False)
    osd = qr.replay(d, 'optimistic', quiet=True, seed=True)
    qsd = qr.replay(d, 'queue', quiet=True, seed=True)
    print(f"\n=== {d}   window from {time.strftime('%H:%M', time.localtime(t0))} "
          f"({len(fills)} fills: " + " ".join(f"{k}={n.get(k,0)}" for k in ('A','B','B_','C','?')) + ")")
    print(f"  [§62 hard filter, zero inv]  all ${allr:5.2f}   A-only ${ar:5.2f} ({ar/max(allr,1e-9):.0%})"
          f"   A+B ${abr:5.2f} ({abr/max(allr,1e-9):.0%})")
    print(f"  [§63 FIFO, flow]             shadow ${o['realized']:5.2f}  FIFO ${q['realized']:5.2f} "
          f"({q['realized']/max(o['realized'],1e-9):.0%})   fills {q['fills']}/{o['fills']}")
    print(f"  [§63 FIFO, seeded]           shadow ${osd['realized']:5.2f}  FIFO ${qsd['realized']:5.2f} "
          f"({qsd['realized']/max(osd['realized'],1e-9):.0%})   fills {qsd['fills']}/{osd['fills']}"
          f"   (desk booked ${osd['desk_gain']:.2f})")
    return dict(dir=d, t0=t0, fills=len(fills), classes=dict(n), allr=allr, a_only=ar,
                ab=abr, fifo_flow=q['realized'], shadow_flow=o['realized'],
                fifo_seeded=qsd['realized'], shadow_seeded=osd['realized'])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dirs', nargs='+', default=['data/shadow', 'data/shadow_vg'])
    a = ap.parse_args()
    res = [report(d) for d in a.dirs]
    print("\n-- per-hour class-A share (the regime drift that breaks epoch totals) --")
    for d in a.dirs:
        bins = hour_shares(d)
        print(f"  {d}")
        for h in sorted(bins):
            c = bins[h]; n = sum(c.values())
            print(f"    {h}  n={n:4d}  A {100*c['A']/n:3.0f}%  B {100*c['B']/n:3.0f}%  "
                  f"B_ {100*c['B_']/n:3.0f}%  C {100*c['C']/n:3.0f}%  ? {100*c['?']/n:3.0f}%")
    if len(res) == 2:
        print("\n-- verdict (same window, all three instruments) --")
        for r in res:
            print(f"  {r['dir']:<18} §62 A-only {r['a_only']/max(r['allr'],1e-9):5.0%}   "
                  f"§63 FIFO flow {r['fifo_flow']/max(r['shadow_flow'],1e-9):5.0%}   "
                  f"§63 FIFO seeded {r['fifo_seeded']/max(r['shadow_seeded'],1e-9):5.0%}")
        print("  (higher = more queue-robust; see FINDINGS §63.6)")


if __name__ == '__main__':
    main()
