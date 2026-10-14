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
out = subprocess.run(['pgrep','-fl','recorder.py|sweeper.py|shadow.py'], capture_output=True, text=True)
for l in (out.stdout or '').splitlines():
    print("  " + l.strip()[:120])
if not out.stdout.strip(): print("  (none running)")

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

print("\n== shadow desk ==")
hb = 'data/shadow/heartbeat.txt'
if os.path.exists(hb):
    print("  " + open(hb).read().strip()[:160])
    print(f"  heartbeat {ago(os.path.getmtime(hb))} ago")
try:
    st = json.load(open('data/shadow/state.json'))
    pos = st.get('positions', {})
    open_sz = sum(p['yes'] + p['no'] for p in pos.values())
    open_cost = sum(p['yes_cost'] + p['no_cost'] for p in pos.values())
    print(f"  cycles {st.get('cycle')}  fills {st.get('fills_count')}  merged {st.get('merged_sets',0):.0f} sets")
    print(f"  realized ${st.get('realized',0):+.2f}   open inventory {open_sz:.1f} sh (${open_cost:.2f} cost)")
except Exception as e:
    print("  state:", e)

print("\n== fill model (r) ==")
if os.path.exists('data/tape/books.jsonl') and os.path.exists('data/tape/gt.jsonl'):
    try:
        sys.path.insert(0, 'scripts')
        from fill_model import load_prints, load_books, asset_map, run
        pr = load_prints('data/tape/gt.jsonl','data/tape/trades.jsonl')
        bk = load_books(); am = asset_map()
        r = run(ticks=1, prints=pr, books=bk, amap=am)
        if r:
            print(f"  improve1: {r['fills']} fills over {r['span_h']*60:.0f} min, "
                  f"r={r['r']:.2f}  (break-even 0.33)")
        else:
            print("  not enough overlapping tape yet")
    except Exception as e:
        print("  err:", e)
