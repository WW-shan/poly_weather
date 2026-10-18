#!/usr/bin/env python3
"""Human-readable P&L / risk report for the shadow desk."""
import json, os, time, glob, sys
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def ago(ts):
    d = time.time() - ts
    return f"{d/60:.0f}m" if d < 5400 else f"{d/3600:.1f}h"

st = json.load(open('data/shadow/state.json'))
run0 = st.get('started', 0)          # only this run's events (events.jsonl is append-only across restarts)
ev = [json.loads(l) for l in open('data/shadow/events.jsonl') if l.strip()]
ev = [e for e in ev if e.get('ts', 0) >= run0]
fills = [e for e in ev if e['ev'] == 'fill']
merges = [e for e in ev if e['ev'] == 'merge']
settles = [e for e in ev if e['ev'] == 'settle']
hours = max((time.time() - run0) / 3600, 1e-6) if run0 else \
        max((time.time() - min((f['print_ts'] for f in fills), default=time.time())) / 3600, 1e-6)

print("=" * 62)
print(f"SHADOW DESK REPORT   cycles {st['cycle']}   running {hours:.1f}h")
print("=" * 62)
print(f"fills            : {len(fills)}  ({len(fills)/hours:.1f}/h)")
print(f"  via mint       : {sum(1 for f in fills if f['cause']=='mint')} "
      f"({100*sum(1 for f in fills if f['cause']=='mint')/max(len(fills),1):.0f}%)")
print(f"merged sets      : {st.get('merged_sets',0):.1f}")
print(f"realized P&L     : ${st.get('realized',0):+.2f}")
if merges:
    gains = [m['gain']/m['size'] for m in merges if m['size']]
    print(f"  avg per set    : {100*sum(gains)/len(gains):.2f}%")
print(f"settled markets  : {len(settles)}  (pnl ${sum(s['pnl'] for s in settles):+.2f})")
pos = {c: p for c, p in st['positions'].items() if p['yes'] or p['no']}
ys = sum(p['yes'] for p in pos.values()); ns = sum(p['no'] for p in pos.values())
yc = sum(p['yes_cost'] for p in pos.values()); nc = sum(p['no_cost'] for p in pos.values())
print(f"open inventory   : {ys:.0f} Yes (${yc:.0f}) + {ns:.0f} No (${nc:.0f}) in {len(pos)} buckets")
print(f"equity (mid)     : ${st.get('eq_mkt',0):+.2f}")
print(f"equity (weather) : ${st.get('eq_wx',0):+.2f}")
print(f"cash             : ${st.get('cash',0):+.2f}")
print(f"\nnote: equity marks use the last recorded books; realized only counts")
print(f"      merges+settlements.  Settlements land when markets close.")
