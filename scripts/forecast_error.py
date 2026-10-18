#!/usr/bin/env python3
"""Measure the REAL forecast error of the weather layer (closes §38's caveat).

The gate scorecard (§38) scored p_yes using the *post-hoc* grid daily extreme as
mu -- i.e. it pretended we knew the grid value perfectly.  In production mu is an
Open-Meteo FORECAST, so the true sigma must also carry the forecast error.

Open-Meteo's Previous-Runs API exposes exactly what was forecast N days ago:

    hourly=temperature_2m_previous_day1   <- the run issued 1 day before

so we can measure, per station and per lead, the error of the day-ahead daily
extreme, then rebuild the scorecard with a realistic sigma.

  python3 scripts/forecast_error.py --days 14
"""
import sys, os, json, re, math, datetime, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from weather import city_table, http_json, bucket_bounds, p_yes, MONTHS, fc_lead_sigma
from calibrate_weather import closed_events, winner_bucket

PR = 'https://previous-runs-api.open-meteo.com/v1/forecast'
WDIR = 'data/weather'
LEADS = [1, 2, 3]

def pr_fetch(city, days=14):
    out = os.path.join(WDIR, f"pr_{city['city']}_{city['lat']:.3f}_{city['lon']:.3f}.json")
    vars_ = "temperature_2m" + "".join(f",temperature_2m_previous_day{k}" for k in LEADS)
    url = (f"{PR}?latitude={city['lat']}&longitude={city['lon']}&hourly={vars_}"
           f"&past_days={days}&forecast_days=0&timezone=auto")
    return http_json(url, out, force=not os.path.exists(out))

def daily_extreme(payload, var):
    """{local_date: (max, min)} from an hourly series (local times)."""
    h = (payload or {}).get('hourly') or {}
    times, vals = h.get('time') or [], h.get(var) or []
    day = {}
    for t, v in zip(times, vals):
        if v is None: continue
        d = t[:10]
        mx, mn = day.get(d, (None, None))
        mx = v if mx is None else max(mx, v)
        mn = v if mn is None else min(mn, v)
        day[d] = (mx, mn)
    return day

def collect(days=14):
    cities = city_table()
    rows = []
    for slug, c in cities.items():
        if 'lat' not in c: continue
        p = pr_fetch(c, days)
        if not p or 'hourly' not in p: continue
        cur = daily_extreme(p, 'temperature_2m')
        for k in LEADS:
            fc = daily_extreme(p, f'temperature_2m_previous_day{k}')
            for d, (fmax, fmin) in fc.items():
                if d not in cur: continue
                cmax, cmin = cur[d]
                # skip the most recent day: it is still being written by the model
                if d >= datetime.date.today().isoformat(): continue
                rows.append(dict(city=slug, date=d, lead=k,
                                 fmax=fmax, fmin=fmin, cmax=cmax, cmin=cmin,
                                 emax=fmax - cmax, emin=fmin - cmin))
    return rows

def main(days=14):
    rows = collect(days)
    if not rows:
        print("no data"); return
    print(f"forecast-error samples: {len(rows)}   cities: {len(set(r['city'] for r in rows))}   days: {days}")
    print(f"\n{'lead':>5}{'n':>6}{'bias':>8}{'sd':>8}{'p90|e|':>9}{'p95|e|':>9}{'max|e|':>9}   (daily-max, °C)")
    sig = {}
    for k in LEADS:
        e = [r['emax'] for r in rows if r['lead'] == k]
        if not e: continue
        ae = sorted(abs(x) for x in e)
        q = lambda f: ae[min(len(ae) - 1, int(f * len(ae)))]
        sd = st.pstdev(e) if len(e) > 1 else 0.0
        sig[k] = sd
        print(f"{k:>5}{len(e):>6}{st.mean(e):>8.2f}{sd:>8.2f}{q(.90):>9.2f}{q(.95):>9.2f}{max(ae):>9.2f}")
    print("\nsame for daily-MIN (lowest-temperature markets):")
    print(f"{'lead':>5}{'n':>6}{'bias':>8}{'sd':>8}")
    for k in LEADS:
        e = [r['emin'] for r in rows if r['lead'] == k]
        if e: print(f"{k:>5}{len(e):>6}{st.mean(e):>8.2f}{(st.pstdev(e) if len(e)>1 else 0):>8.2f}")
    json.dump(dict(n=len(rows), sigma={str(k): round(v, 3) for k, v in sig.items()}),
              open(os.path.join(WDIR, 'fc_sigma.json'), 'w'), indent=1)
    print(f"\nforecast sigma (lead 1) = {sig.get(1, 0):.2f} °C   -> data/weather/fc_sigma.json")

    # ---- rebuild the gate scorecard with a REALISTIC mu (the day-ahead forecast)
    scorecard(days, sig.get(1, 1.5))

def scorecard(days, fc_sigma):
    """Replay the dead/locked gate using mu = previous_day1 forecast + station bias."""
    cities = city_table()
    bias = json.load(open(os.path.join(WDIR, 'bias.json')))
    evs = closed_events()
    pat = re.compile(r'^(highest|lowest)-temperature-in-(.+?)-on-([a-z]+)-(\d+)-(\d{4})$')
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    fc_cache = {}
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
        if city_slug not in fc_cache:
            fc_cache[city_slug] = collect_city_fc(c, date)
        fcd = fc_cache[city_slug].get(date)
        if not fcd: continue
        v = fcd[0] if kind == 'highest' else fcd[1]     # the day-ahead forecast extreme
        if v is None: continue
        bt = bias.get(city_slug) or bias.get('_default') or dict(bias=0.0, sigma=1.5)
        is_high = (kind == 'highest')
        # total sigma = station-vs-grid sigma (bias.json) + day-ahead forecast error
        fcs = fc_lead_sigma(1, is_high=is_high)
        tot = math.sqrt(bt.get('sigma', 1.5) ** 2 + fcs ** 2)
        dv = dict(tmax=v, tmin=v, run_max=None, run_min=None)
        for m2 in e.get('markets', []):
            lab = m2.get('groupItemTitle') or m2.get('slug')
            if not lab or not bucket_bounds(lab): continue
            p = p_yes(lab, dv, is_high=is_high, sigma=tot, bias=bt.get('bias', 0.0))
            if p is None: continue
            rows.append(dict(slug=e['slug'], city=city_slug, label=lab,
                             p=round(p, 4), win=1 if lab == wb else 0))
    n = len(rows)
    if not n:
        print("\n[scorecard] no matched resolved buckets"); return
    nwin = sum(r['win'] for r in rows)
    brier = sum((r['p'] - r['win']) ** 2 for r in rows) / n
    print(f"\n=== gate scorecard with REAL day-ahead forecast (sigma_fc={fc_sigma:.2f}) ===")
    print(f"resolved buckets {n}   winners {nwin}   markets {len(set(r['slug'] for r in rows))}")
    print(f"Brier {brier:.4f}")
    print(f"\n{'min_p':>6}{'dead_n':>8}{'dead_won':>10}{'locked_n':>10}{'locked_lost':>13}{'contested':>11}")
    for mp in (0.02, 0.05, 0.10, 0.15):
        dead = [r for r in rows if r['p'] < mp]
        locked = [r for r in rows if r['p'] > 1 - mp]
        cont = [r for r in rows if mp <= r['p'] <= 1 - mp]
        print(f"{mp:>6.2f}{len(dead):>8}{sum(r['win'] for r in dead):>10}"
              f"{len(locked):>10}{sum(1-r['win'] for r in locked):>13}{len(cont):>11}")
    bad = [r for r in rows if (r['p'] < 0.05 and r['win'] == 1) or (r['p'] > 0.95 and r['win'] == 0)]
    print(f"\ncatastrophic (dead-but-won / locked-but-lost): {len(bad)}")
    for r in sorted(bad, key=lambda z: z['p'])[:15]:
        print(f"  p={r['p']:.3f} {'DEAD-but-WON' if r['win'] else 'LOCKED-but-LOST':<14} {r['city']:<14} {r['label']}")

def collect_city_fc(city, date):
    """{date: (day-ahead forecast max, min)} for a single city."""
    p = pr_fetch(city, 14)
    if not p: return {}
    return daily_extreme(p, 'temperature_2m_previous_day1')

if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('--days', type=int, default=14)
    main(ap.parse_args().days)
