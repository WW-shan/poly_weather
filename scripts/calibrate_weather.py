#!/usr/bin/env python3
"""Calibrate the weather layer against RESOLVED markets.

For every already-resolved temperature event we know the winning bucket; the
Open-Meteo historical daily extreme gives our grid estimate.  The difference
(winner bucket centre - grid value) is the station-vs-grid bias, which varies
by city and is systematic (e.g. Asian stations run ~+1C warmer than the grid).

Outputs data/weather/bias.json  {city: {bias, sigma, n}}  used by weather.p_yes.
"""
import sys, os, json, re, math, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import fetch, atomic_write_json, loads_strict
from weather import city_table, http_json, bucket_bounds, MONTHS

PAGE = 100         # events per request; offsets are PAGE-aligned
PAGE_TIMEOUT = 90  # gamma latency varies wildly (limit=100 measured 3.7s at
                   # 00:15 and 38s at 14:00 on 2026-10-16).  With the old 30s
                   # timeout a slow minute silently returned ZERO events --
                   # edge_ledger saw "no matched triples" and test_settle hit
                   # its SKIP path.  Slow gamma must degrade LOUDLY, and the
                   # page size must NOT shrink: the 14-day scorecard needs the
                   # deep pages (25/page measured 66 buckets vs 737 at 100).

HIST_TTL = 6 * 3600  # Open-Meteo history includes today; a week-old cache
                     # silently makes gate_scorecard score zero recent events.


def closed_events(pages=6, page=PAGE, timeout=PAGE_TIMEOUT, ttl=1800):
    """Recent CLOSED weather events from gamma (newest by 24h volume first).

    `pages` counts requests of `page` events each.  A failed page is retried
    once, then the whole scan fails: a truncated membership set must never be
    scored as if it were the complete closed-event universe."""
    out, seen = [], set()
    for off in range(0, pages*page, page):
        d = None
        for attempt in range(2):
            d = fetch(f"https://gamma-api.polymarket.com/events?tag_slug=weather&closed=true"
                      f"&limit={page}&offset={off}&order=volume24hr&ascending=false",
                      force=True, timeout=timeout, ttl=ttl)
            if isinstance(d, list):
                break
            if attempt:
                raise RuntimeError(
                    f'closed_events page offset={off} returned '
                    f'{type(d).__name__} after retry')
        for e in d:
            if not isinstance(e, dict) or not e.get('slug'):
                raise RuntimeError(f'closed_events page offset={off} has invalid event')
            if e['slug'] not in seen:
                seen.add(e['slug']); out.append(e)
        if len(d) < page: break
    else:
        raise RuntimeError(
            f'closed_events reached max pages={pages} page_size={page}; '
            'result would be truncated')
    return out

def winner_bucket(ev):
    got = []
    for m in ev.get('markets', []):
        if not m.get('closed'): continue
        pr = loads_strict(m.get('outcomePrices') or '[]')
        if not isinstance(pr, list):
            raise ValueError('outcomePrices is not a JSON array')
        try: p = float(pr[0])
        except Exception: continue
        if p > 0.99: got.append(m.get('groupItemTitle') or m['slug'])
    return got[0] if got else None

def bucket_center(label):
    """Point estimate of the resolving value implied by the winning bucket."""
    b = bucket_bounds(label)
    if not b: return None
    lo, hi = b
    if hi >= 90:  return lo + 0.5      # 'X or higher'  -> X
    if lo <= -90: return hi - 0.5      # 'X or below'   -> X
    return (lo + hi) / 2

def history_cache_stale(path, ttl=HIST_TTL, now=None):
    """True when the on-disk history must be refreshed."""
    if not os.path.exists(path):
        return True
    now = time.time() if now is None else float(now)
    return now - os.path.getmtime(path) > float(ttl)


def city_history(city, ttl=HIST_TTL):
    """One fetch per city: 92 past days of daily extremes."""
    out = os.path.join('data/weather', f"hist_{city['city']}_{city['lat']:.3f}_{city['lon']:.3f}.json")
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={city['lat']}&longitude={city['lon']}"
           f"&daily=temperature_2m_max,temperature_2m_min&timezone=auto&past_days=92&forecast_days=1")
    d = http_json(url, out, force=history_cache_stale(out, ttl=ttl))
    if not d: return {}
    dd = d.get('daily', {})
    return {t: (dd['temperature_2m_max'][i], dd['temperature_2m_min'][i])
            for i, t in enumerate(dd.get('time') or [])}

def main(days=14):
    cities = city_table()
    evs = closed_events()
    pat = re.compile(r'^(highest|lowest)-temperature-in-(.+?)-on-([a-z]+)-(\d+)-(\d{4})$')
    import datetime
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    rows, seen = [], set()
    hist_cache = {}
    for e in evs:
        m = pat.match(e['slug'])
        if not m: continue
        kind, city_slug, mon, dd, yyyy = m.groups()
        date = f"{yyyy}-{MONTHS[mon]:02d}-{int(dd):02d}"
        if date < cutoff: continue
        c = cities.get(city_slug)
        if not c or e['slug'] in seen: continue
        wb = winner_bucket(e)
        if not wb: continue
        if city_slug not in hist_cache: hist_cache[city_slug] = city_history(c)
        h = hist_cache[city_slug].get(date)
        if not h: continue
        v = h[0] if kind == 'highest' else h[1]
        if v is None: continue
        center = bucket_center(wb)
        if center is None: continue
        seen.add(e['slug'])
        rows.append(dict(slug=e['slug'], kind=kind, city=city_slug, date=date, grid=v,
                         winner=wb, center=center, delta=round(center - v, 2)))
    atomic_write_json('data/weather/calib.json', rows)
    print(f"samples: {len(rows)}  (last {days} days, closed events)")
    if not rows: return
    # unit-normalise Fahrenheit markets into C for the delta (bucket centre is already in C for F-labelled? no)
    ds = [r['delta'] for r in rows if 'or ' not in r['winner']]
    import statistics as st
    if ds:
        print(f"\nCelsius markets n={len(ds)}  delta median {st.median(ds):+.2f}  mean {st.mean(ds):+.2f}  sd {st.pstdev(ds):.2f}")
    per = {}
    for r in rows:
        if 'or ' in r['winner']: continue
        per.setdefault(r['city'], []).append(r['delta'])
    print(f"\n{'city':<16}{'n':>3}{'bias':>8}{'sd':>7}")
    out = {}
    for c, v in sorted(per.items(), key=lambda kv: -len(kv[1])):
        bias = st.mean(v); sd = st.pstdev(v) if len(v) > 1 else 0.0
        out[c] = dict(bias=round(bias, 3), sigma=round(max(sd, 0.8), 3), n=len(v))
        print(f"{c:<16}{len(v):>3}{bias:>8.2f}{sd:>7.2f}")
    allc = [r['delta'] for r in rows if 'or ' not in r['winner']]
    out['_default'] = dict(bias=round(st.median(allc), 3) if allc else 0.0,
                           sigma=round(max(st.pstdev(allc), 1.0), 3) if len(allc) > 1 else 1.5,
                           n=len(allc))
    atomic_write_json('data/weather/bias.json', out)
    print(f"\nbias table -> data/weather/bias.json  (default {out['_default']})")

if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('--days', type=int, default=14)
    main(ap.parse_args().days)
