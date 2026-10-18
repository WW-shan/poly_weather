#!/usr/bin/env python3
"""Settlement scorecard for the weather gate, on RESOLVED markets.

The desk never wants to accumulate the LOSING leg.  Its weather layer assigns
p_yes to every bucket and only quotes a leg the model thinks can win:

    quote Yes  iff p_yes >= min_p_side
    quote No   iff p_yes <= 1 - min_p_side

So a "dead" bucket (p_yes < min_p_side) is quoted NO-ONLY, and a "locked" one
(p_yes > 1-min_p_side) is quoted YES-ONLY.  The catastrophic error is a dead
bucket that WINS (our No leg redeems at $0) or a locked bucket that LOSES (our
Yes leg redeems at $0).

This tool replays that decision on already-resolved temperature events: it
recomputes p_yes from the station-grid daily extreme (data/weather/hist_*.json)
with the calibrated bias/sigma (data/weather/bias.json), then scores the gate
against the actual winner.  It reports Brier score and the tail-error rates at
several min_p_side thresholds, so we can pick a threshold with evidence.

  python3 scripts/gate_scorecard.py --days 14
"""
import sys, os, json, re, math, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from weather import city_table, bucket_bounds, p_yes, MONTHS
from calibrate_weather import closed_events, winner_bucket, city_history

def market_labels(ev):
    out = []
    for m in ev.get('markets', []):
        lab = m.get('groupItemTitle') or m.get('slug')
        if lab and bucket_bounds(lab): out.append(lab)
    return out

def main(days=14, thresholds=(0.02, 0.05, 0.10, 0.15)):
    cities = city_table()
    bias = json.load(open('data/weather/bias.json'))
    evs = closed_events()
    pat = re.compile(r'^(highest|lowest)-temperature-in-(.+?)-on-([a-z]+)-(\d+)-(\d{4})$')
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    hist_cache = {}
    rows = []
    for e in evs:
        m = pat.match(e['slug'])
        if not m: continue
        kind, city_slug, mon, dd, yyyy = m.groups()
        date = f"{yyyy}-{MONTHS[mon]:02d}-{int(dd):02d}"
        if date < cutoff: continue
        c = cities.get(city_slug)
        if not c: continue
        wb = winner_bucket(e)
        if not wb: continue
        if city_slug not in hist_cache: hist_cache[city_slug] = city_history(c)
        h = hist_cache[city_slug].get(date)
        if not h: continue
        v = h[0] if kind == 'highest' else h[1]
        if v is None: continue
        bt = bias.get(city_slug) or bias.get('_default') or dict(bias=0.0, sigma=1.5)
        dv = dict(tmax=v, tmin=v, run_max=None, run_min=None)
        labels = market_labels(e)
        if len(labels) < 2: continue
        for lab in labels:
            p = p_yes(lab, dv, is_high=(kind == 'highest'),
                      sigma=bt.get('sigma', 1.5), bias=bt.get('bias', 0.0))
            if p is None: continue
            rows.append(dict(slug=e['slug'], city=city_slug, label=lab,
                             p=round(p, 4), win=1 if lab == wb else 0))
    n = len(rows)
    nwin = sum(r['win'] for r in rows)
    print(f"resolved buckets: {n}   winners: {nwin}   markets: {len(set(r['slug'] for r in rows))}  (last {days} days)")
    if not n: return
    brier = sum((r['p'] - r['win']) ** 2 for r in rows) / n
    base = sum((nwin / n - r['win']) ** 2 for r in rows) / n
    print(f"Brier {brier:.4f}   (uniform-prior baseline {base:.4f})   lower is better")

    print(f"\n{'min_p':>6}{'dead_n':>8}{'dead_won':>10}{'locked_n':>10}{'locked_lost':>13}{'contested':>11}")
    for mp in thresholds:
        dead   = [r for r in rows if r['p'] < mp]
        locked = [r for r in rows if r['p'] > 1 - mp]
        cont   = [r for r in rows if mp <= r['p'] <= 1 - mp]
        dw = sum(r['win'] for r in dead)
        ll = sum(1 - r['win'] for r in locked)
        print(f"{mp:>6.2f}{len(dead):>8}{dw:>10}{len(locked):>10}{ll:>13}{len(cont):>11}")

    # reliability: bin p_yes, compare mean(p) to the realised win rate
    print(f"\n{'bin':>12}{'n':>7}{'mean_p':>9}{'win_rate':>10}")
    edges = [0, .01, .02, .05, .10, .20, .35, .50, .65, .80, .90, .95, 1.01]
    for lo, hi in zip(edges, edges[1:]):
        b = [r for r in rows if lo <= r['p'] < hi]
        if not b: continue
        mp = sum(r['p'] for r in b) / len(b)
        wr = sum(r['win'] for r in b) / len(b)
        print(f"{lo:>5.2f}-{hi:<5.2f}{len(b):>7}{mp:>9.3f}{wr:>10.3f}")

    print("\ncatastrophic cases (dead bucket that WON / locked bucket that LOST):")
    bad = [r for r in rows
           if (r['p'] < 0.05 and r['win'] == 1) or (r['p'] > 0.95 and r['win'] == 0)]
    for r in sorted(bad, key=lambda z: z['p'])[:20]:
        tag = "DEAD-but-WON" if r['win'] else "LOCKED-but-LOST"
        print(f"  p={r['p']:.3f} {tag:<14} {r['city']:<14} {r['label']}")
    if not bad: print("  (none)")

    print("\nworst miscalibrations (|p - win| largest, contested only):")
    mis = sorted([r for r in rows if 0.02 <= r['p'] <= 0.98],
                 key=lambda z: -abs(z['p'] - z['win']))[:12]
    for r in mis:
        print(f"  p={r['p']:.3f} win={r['win']}  {r['city']:<14} {r['label']}")

if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=14)
    a = ap.parse_args()
    main(a.days)
