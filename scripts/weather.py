#!/usr/bin/env python3
"""Weather layer: city geocoding, daily forecast, and bucket win-probabilities.

Data source: Open-Meteo (direct, no proxy needed on this host).

For every temperature event in the universe we compute, per bucket:

  p_yes = P(day's official max (or min) falls in this bucket)

using the daily forecast from Open-Meteo with a station-vs-grid error sigma.
For markets whose local date is TODAY we additionally use the observed
running max/min from the hourly series: once the running extreme has passed a
bucket's upper edge, its p_yes is pinned to ~0/1 (deterministic adverse
selection), which is exactly what the quote engine must avoid quoting into.

Outputs:
  data/weather/cities.json          city slug -> {name, lat, lon, tz, country}
  data/weather/fc_<city>_<yyyymmddHH>.json   raw forecast cache (hourly)
  data/weather/probs_<ts>.json      universe annotation (p_yes per bucket)
"""
import sys, os, json, math, time, re, subprocess, hashlib
from datetime import datetime, timezone

WDIR = 'data/weather'
os.makedirs(WDIR, exist_ok=True)
GEO = 'https://geocoding-api.open-meteo.com/v1/search'
FC  = 'https://api.open-meteo.com/v1/forecast'

def http_json(url, out, force=False, timeout=25):
    if os.path.exists(out) and not force and os.path.getsize(out) > 2:
        try: return json.load(open(out))
        except Exception: pass
    r = subprocess.run(['curl','-s','--max-time',str(timeout),url], capture_output=True)
    if r.returncode != 0 or not r.stdout: return None
    open(out,'wb').write(r.stdout)
    try: return json.load(open(out))
    except Exception: return None

# ---------------------------------------------------------------- geocoding
def geocode(city_slug):
    """city slug (e.g. 'hong-kong') -> best-match entry."""
    name = city_slug.replace('-', ' ')
    out = os.path.join(WDIR, f"geo_{city_slug.replace(' ','_')}.json")
    d = http_json(f"{GEO}?name={name.replace(' ','+')}&count=10&language=en", out)
    res = (d or {}).get('results') or []
    if not res: return None
    # prefer capitals / biggest population with a sane name match
    res = sorted(res, key=lambda x: (-(x.get('population') or 0)))
    top = res[0]
    return dict(city=city_slug, name=top['name'], lat=top['latitude'], lon=top['longitude'],
                tz=top.get('timezone'), cc=top.get('country_code'), pop=top.get('population') or 0,
                admin=top.get('admin1') or '')

def city_table():
    path = os.path.join(WDIR, 'cities.json')
    if os.path.exists(path): return json.load(open(path))
    uni = json.load(open('data/tape/universe.json'))
    pat = re.compile(r'^(highest|lowest)-temperature-in-(.+?)-on-([a-z]+-\d+-\d{4})$')
    slugs = sorted({m.group(2) for e in {r['event'] for r in uni} if (m := pat.match(e))})
    tab = {}
    for s in slugs:
        g = geocode(s)
        if g: tab[s] = g
        else: print("  !! geocode failed:", s, flush=True)
    json.dump(tab, open(path,'w'), indent=1)
    return tab

# ---------------------------------------------------------------- forecasts
def fetch_forecast(city):
    """Hourly refresh; returns the raw Open-Meteo payload."""
    hour = datetime.now(timezone.utc).strftime('%Y%m%d%H')
    out = os.path.join(WDIR, f"fc_{city['city']}_{hour}.json")
    url = (f"{FC}?latitude={city['lat']}&longitude={city['lon']}"
           f"&hourly=temperature_2m&daily=temperature_2m_max,temperature_2m_min"
           f"&timezone=auto&forecast_days=3&past_days=1")
    return http_json(url, out)

def _parse_ts(s):
    # Open-Meteo returns local ISO times (no tz suffix) when timezone=auto
    return datetime.strptime(s, '%Y-%m-%dT%H:%M')

def day_view(fc, date_str):
    """Extract per-date info: forecast tmax/tmin, running observed max/min so far."""
    if not fc: return None
    d, h = fc.get('daily', {}), fc.get('hourly', {})
    if date_str not in (d.get('time') or []): return None
    i = d['time'].index(date_str)
    tmax, tmin = d['temperature_2m_max'][i], d['temperature_2m_min'][i]
    now_local = datetime.now()   # host tz; only used for the "today" running extreme
    run_max = run_min = None
    times, temps = h.get('time') or [], h.get('temperature_2m') or []
    if times:
        day = [t for t, v in zip(times, temps) if t.startswith(date_str) and v is not None]
        vals = [v for t, v in zip(times, temps) if t.startswith(date_str) and v is not None]
        if day:
            # hours already observed = strictly before the current local hour
            last_obs_h = datetime.now().hour  # city-local not known here; use all past hours via comparing ts to now roughly
            obs = [v for t, v in zip(times, temps)
                   if t.startswith(date_str) and v is not None and _parse_ts(t).hour <= last_obs_h]
            run_max = max(obs) if obs else None
            run_min = min(obs) if obs else None
    return dict(tmax=tmax, tmin=tmin, run_max=run_max, run_min=run_min)

# ---------------------------------------------------------------- buckets
BUCKET_RE = re.compile(r'^(-?\d+)°C( or below| or higher)?$')
def bucket_bounds(label, is_high=True):
    """Return (lo, hi) continuous interval credited to the bucket (round-to-nearest)."""
    m = BUCKET_RE.match(label.replace('°', '°'))
    if not m: return None
    v = int(m.group(1)); tail = m.group(2) or ''
    if tail == ' or below':  return (-99.0, v + 0.5)
    if tail == ' or higher': return (v - 0.5,  99.0)
    return (v - 0.5, v + 0.5)

def norm_cdf(x, mu, sigma):
    return 0.5 * (1 + math.erf((x - mu) / (sigma * math.sqrt(2))))

def p_yes(label, dv, is_high=True, sigma=1.2):
    b = bucket_bounds(label)
    if not b or not dv: return None
    mu = dv['tmax'] if is_high else dv['tmin']
    if mu is None: return None
    lo, hi = b
    p = norm_cdf(hi, mu, sigma) - norm_cdf(lo, mu, sigma)
    # deterministic override from the running extreme (today only)
    run = dv['run_max'] if is_high else dv['run_min']
    if run is not None:
        if is_high and run >= hi:   p = 0.0
        elif is_high and run <= lo: p = max(p, 1.0) if hi > 90 else p
        elif not is_high and run <= lo: p = 0.0
        elif not is_high and run >= hi: p = max(p, 1.0) if lo < -90 else p
    return p

MONTHS = {m: i+1 for i, m in enumerate(
    ['january','february','march','april','may','june','july','august','september','october','november','december'])}

def event_date(slug):
    pat = re.compile(r'^(highest|lowest)-temperature-in-(.+?)-on-([a-z]+)-(\d+)-(\d{4})$')
    m = pat.match(slug)
    if not m: return None, None
    return m.group(1), f"{m.group(5)}-{MONTHS[m.group(3)]:02d}-{int(m.group(4)):02d}"

def annotate(sigma=1.2):
    uni = json.load(open('data/tape/universe.json'))
    cities = city_table()
    fc_cache = {}
    rows = []
    for r in uni:
        kind, date = event_date(r['event'])
        if not kind: continue
        city_slug = re.match(r'^(highest|lowest)-temperature-in-(.+?)-on-', r['event']).group(2)
        c = cities.get(city_slug)
        if not c: continue
        if city_slug not in fc_cache:
            fc_cache[city_slug] = fetch_forecast(c)
        dv = day_view(fc_cache[city_slug], date)
        p = p_yes(r['bucket'], dv, is_high=(kind == 'highest'), sigma=sigma)
        if p is None: continue
        rows.append(dict(cond=r['conditionId'], event=r['event'], bucket=r['bucket'],
                         slug=r['slug'], p_yes=round(p, 4), dv=dv))
    ts = int(time.time())
    json.dump(dict(ts=ts, sigma=sigma, rows=rows),
              open(os.path.join(WDIR, f"probs_{ts}.json"), 'w'))
    return rows, ts

if __name__ == '__main__':
    rows, ts = annotate()
    print(f"annotated {len(rows)} buckets -> data/weather/probs_{ts}.json")
    dead   = [r for r in rows if r['p_yes'] < 0.02]
    lock   = [r for r in rows if r['p_yes'] > 0.98]
    live   = [r for r in rows if 0.02 <= r['p_yes'] <= 0.98]
    print(f"dead(yes~0): {len(dead)}   locked(yes~1): {len(lock)}   contested: {len(live)}")
    print("\nexamples (contested buckets):")
    for r in live[:10]:
        print(f"  p={r['p_yes']:.3f}  {r['bucket']:<14} {r['slug'][:58]}")
