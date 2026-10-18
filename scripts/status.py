#!/usr/bin/env python3
"""One-screen pipeline status: processes, tape freshness, shadow P&L."""
import os, json, time, glob, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

def ago(ts):
    d = time.time() - ts
    if d < 90: return f"{d:.0f}s"
    if d < 5400: return f"{d/60:.0f}m"
    return f"{d/3600:.1f}h"

def lines(path):
    try: return sum(1 for _ in open(path)) if os.path.exists(path) else 0
    except Exception: return -1

print("== processes ==")
out = subprocess.run(['pgrep','-fl',
                      'recorder.py|sweeper.py|shadow.py|post_settle.py|adjudicate.py|prereg_watch.py|watchdog.py'],
                     capture_output=True, text=True)
plines = [l.strip() for l in (out.stdout or '').splitlines()]
for l in sorted(plines, key=lambda s: s.split()[1] if len(s.split()) > 1 else s):
    print("  " + l[:120])
if not out.stdout.strip(): print("  (none running)")
else:
    # one line per expected daemon: the supervisor counts on exactly these
    import collections
    names = collections.Counter()
    for l in plines:
        for nm in ('recorder.py', 'sweeper.py', 'shadow.py', 'post_settle.py',
                   'adjudicate.py', 'prereg_watch.py', 'watchdog.py'):
            if nm in l:
                names[nm] += 1
                break
    print("  counts: " + ", ".join(f"{k} x{v}" for k, v in sorted(names.items())))

print("\n== tape ==")
for f, desc in [('data/tape/gt.jsonl','sweeper prints (authoritative)'),
                ('data/tape/trades.jsonl','global head feed'),
                ('data/tape/books.jsonl','book snapshots')]:
    if os.path.exists(f):
        n = lines(f)
        print(f"  {desc:<28} {n:>8} lines   last write {ago(os.path.getmtime(f))} ago")

print("\n== universe ==")
try:
    u = json.load(open('data/tape/universe.json'))
    print(f"  {len(u)} buckets   refreshed {ago(os.path.getmtime('data/tape/universe.json'))} ago")
except Exception as e:
    print("  missing:", e)

print("\n== weather ==")
fs = sorted(glob.glob('data/weather/probs_*.json'))
if fs:
    d = json.load(open(fs[-1]))
    rows = d['rows']
    dead = sum(1 for r in rows if r['p_yes'] < .02)
    lock = sum(1 for r in rows if r['p_yes'] > .98)
    print(f"  {len(rows)} buckets annotated  ({dead} dead, {lock} locked, {len(rows)-dead-lock} contested)")
    print(f"  probs updated {ago(os.path.getmtime(fs[-1]))} ago")
else:
    print("  no probs yet (run scripts/weather.py)")

for label, d in [('shadow desk (symmetric MM)', 'data/shadow'),
                 ('shadow_vg (value-gate A/B)', 'data/shadow_vg'),
                 ('shadow_nc (no-bad-cities C6, §89)', 'data/shadow_nc'),
                 ('shadow_rs (reward-size C6, §90)', 'data/shadow_rs'),
                 ('shadow_ct (contested C6, §95)', 'data/shadow_ct'),
                 ('shadow_e2 (min_edge 2% C6, §95)', 'data/shadow_e2'),
                 ('shadow_c1k (half-capital C6, §95)', 'data/shadow_c1k'),
                 ('shadow_nw (non-weather C1, §94)', 'data/shadow_nw')]:
    print(f"\n== {label} ==")
    hb = os.path.join(d, 'heartbeat.txt')
    if os.path.exists(hb):
        print("  " + open(hb).read().strip()[:160])
        print(f"  heartbeat {ago(os.path.getmtime(hb))} ago")
    try:
        st = json.load(open(os.path.join(d, 'state.json')))
        pos = st.get('positions', {})
        open_sz = sum(p['yes'] + p['no'] for p in pos.values())
        open_cost = sum(p['yes_cost'] + p['no_cost'] for p in pos.values())
        print(f"  cycles {st.get('cycle')}  fills {st.get('fills_count')}  merged {st.get('merged_sets',0):.0f} sets")
        # ledger WAL: events.jsonl must never run past the committed byte size
        try:
            import ledger_audit as _la
            _res = _la.audit_dir(d, verbose=False)
            _bad = len(_res['real']) + len(_res['stale'])
            print(f"  ledger: {'OK' if _bad == 0 else f'{_bad} MISMATCH'} "
                  f"(rounding {len(_res['rounding'])}, dup groups {len(_res['dups'])}, "
                  f"ev commits cycle {st.get('cycle')})")
        except Exception as e:
            print("  ledger:", e)
        print(f"  realized ${st.get('realized',0):+.2f}   eq_wx ${st.get('eq_wx',0):+.2f}   "
              f"open inventory {open_sz:.1f} sh (${open_cost:.2f} cost)")
        # market-marked equity (§67, tape+flat marks; CLOB marks need --clob/--clob-history)
        try:
            import equity_curve as _ec
            an = _ec.summary(d)
            s = an['last']
            print(f"  market marks: equity(mid) ${an['eq_end']:+.2f}  flat ${s['equity_flat']:+.2f}"
                  f"  stale {100*s['stale_frac']:.0f}%  maxDD ${an['dd_max']:.2f}")
        except Exception as e:
            print("  equity:", e)
    except Exception as e:
        print("  state:", e)


def qc_main_quiet(state_dir):
    """queue_check numbers for one state dir (no printing)."""
    import sys as _sys, os as _os
    _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    import queue_check as qc
    fills, events = qc.load_fills(state_dir)
    try:
        import json as _json
        n_have = int(_json.load(open(_os.path.join(state_dir, 'state.json')))['fills_count'])
        if n_have and n_have < len(fills):
            fills = fills[-n_have:]
            keep = {id(f) for f in fills}
            events = [e for e in events if e.get('ev') != 'fill' or id(e) in keep]
    except Exception:
        pass
    idx = qc.load_books({f['cond'] for f in fills})
    head = 0
    for f in fills:
        k, _a, _m = qc.classify(f, idx, 300)
        if k == 'A':
            head += 1
    real_all, _ = qc.replay(events, lambda e: True)
    real_def, _ = qc.replay(events, lambda e: qc.classify(
        e, idx, 300)[0] == 'A')
    return dict(real_all=real_all, real_def=real_def,
                head_share=(head / len(fills)) if fills else 0.0)

print("\n== queue position (shadow realism, §62) ==")
try:
    for sd in ('data/shadow', 'data/shadow_vg'):
        try:
            out = qc_main_quiet(sd)
            print(f"  {sd:<16} booked ${out['real_all']:6.2f}   "
                  f"queue-head-only ${out['real_def']:6.2f}   "
                  f"(head fills {out['head_share']:.0%})")
        except Exception as e:
            print(f"  {sd:<16} err {type(e).__name__}: {str(e)[:60]}")
except Exception as e:
    print("  queue_check unavailable:", type(e).__name__, str(e)[:80])

print("\n== FIFO queue replay of our own quotes (§63, rolling 2h) ==")
try:
    import queue_replay as qr
    for sd in ('data/shadow', 'data/shadow_vg'):
        try:
            opt = qr.replay(sd, 'optimistic', quiet=True)
            que = qr.replay(sd, 'queue', quiet=True)
            print(f"  {sd:<16} shadow model ${opt['realized']:6.2f}   "
                  f"FIFO ${que['realized']:6.2f}  "
                  f"({que['fills']}/{opt['fills']} fills, "
                  f"desk booked ${opt['desk_gain']:.2f})")
        except Exception as e:
            print(f"  {sd:<16} err {type(e).__name__}: {str(e)[:60]}")
except Exception as e:
    print("  queue_replay unavailable:", type(e).__name__, str(e)[:80])

print("\n== fill model (r, tape counterfactual) ==")
if os.path.exists('data/tape/books.jsonl') and os.path.exists('data/tape/gt.jsonl'):
    try:
        sys.path.insert(0, 'scripts')
        from fill_model import load_prints, load_books, asset_map, run
        pr = load_prints('data/tape/gt.jsonl','data/tape/trades.jsonl')
        bk = load_books(); am = asset_map()
        r = run(ticks=1, prints=pr, books=bk, amap=am)
        if r:
            print(f"  improve1: {r['fills']} fills over {r['span_h']*60:.0f} min, "
                  f"r={r['r']:.2f} (all) / r_mat={r['r_m']:.2f} (right-censoring removed)")
            print(f"  break-even 0.33; see scripts/target_r.py for the like-for-like test")
        else:
            print("  not enough overlapping tape yet")
    except Exception as e:
        print("  err:", e)

print("\n== realized r: ours vs target desk (same estimator) ==")
try:
    sys.path.insert(0, 'scripts')
    from target_r import load_target, load_ours, r_trailing
    tgt, ours = load_target(), load_ours()
    if tgt and ours:
        te, to = max(t for _,_,t in tgt), max(t for _,_,t in ours)
        print(f"  {'window':>8}{'target r':>10}{'n':>6}{'ours r':>9}{'n':>6}")
        for W in (900, 1800, 3600, 7200):
            bt, ot = r_trailing(tgt, W, te); bo, oo = r_trailing(ours, W, to)
            nt, no = bt+ot, bo+oo
            print(f"  {W/3600:>7.1f}h{(bt/nt if nt else 0):>10.3f}{nt:>6}"
                  f"{(bo/no if no else 0):>9.3f}{no:>6}")
        print("  (target's uncensored r ~0.50 over its full 13.7h history)")
    else:
        print("  need both target activity and shadow fills")
except Exception as e:
    print("  err:", e)
