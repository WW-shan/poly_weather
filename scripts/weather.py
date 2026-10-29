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
import sys, os, json, math, time, re, subprocess, hashlib, glob
from datetime import datetime, timezone, timedelta
from pmlib import (atomic_write_json, is_error_payload, load_json_strict,
                   loads_strict)

WDIR = 'data/weather'
os.makedirs(WDIR, exist_ok=True)
GEO = 'https://geocoding-api.open-meteo.com/v1/search'
FC  = 'https://api.open-meteo.com/v1/forecast'

def http_json(url, out, force=False, timeout=25):
    if os.path.exists(out) and not force and os.path.getsize(out) > 2:
        try:
            cached = load_json_strict(out)
            if not is_error_payload(cached):
                return cached
        except Exception:
            pass
        # Do not keep a service-error body as a forecast cache entry.
        try: os.remove(out)
        except OSError: pass
    r = subprocess.run(['curl','-s','-f','--max-time',str(timeout),url],
                       capture_output=True)
    if r.returncode != 0 or not r.stdout: return None
    # Concurrent weather/desk processes may share this cache.  A direct
    # open(...,'w') can expose a torn body to another reader, which then
    # deletes the cache and refetches; that was one source of same-second p_yes
    # disagreements in the append-only ledger.  Publish the response atomically.
    tmp = f'{out}.{os.getpid()}.{time.time_ns()}.tmp'
    try:
        d = loads_strict(r.stdout.decode('utf-8'))
        if is_error_payload(d):
            raise ValueError('API error payload')
        with open(tmp, 'wb') as fh:
            fh.write(r.stdout)
        os.replace(tmp, out)
        return d
    except (OSError, ValueError, json.JSONDecodeError):
        try: os.remove(tmp)
        except OSError: pass
        return None

# ---------------------------------------------------------------- geocoding
def geocode(city_slug):
    """city slug (e.g. 'hong-kong') -> best-match entry."""
    name = city_slug.replace('-', ' ')
    out = os.path.join(WDIR, f"geo_{city_slug.replace(' ','_')}.json")
    url = f"{GEO}?name={name.replace(' ','+')}&count=10&language=en"
    d = http_json(url, out)
    res = (d or {}).get('results') or []
    if not res:
        # The first response may be a cached empty result or a transient
        # failure.  Do not turn that into a permanent negative cache.
        try: os.remove(out)
        except OSError: pass
        d = http_json(url, out, force=True)
        res = (d or {}).get('results') or []
        if not res:
            try: os.remove(out)
            except OSError: pass
            return None
    # prefer capitals / biggest population with a sane name match
    res = sorted(res, key=lambda x: (-(x.get('population') or 0)))
    top = res[0]
    return dict(city=city_slug, name=top['name'], lat=top['latitude'], lon=top['longitude'],
                tz=top.get('timezone'), cc=top.get('country_code'), pop=top.get('population') or 0,
                admin=top.get('admin1') or '')

def station_table():
    """city slug -> {station, lat, lon}.  Polymarket temperature markets resolve
    on a specific AIRPORT / observatory station (NOAA, HKO, ...), NOT the city
    grid point, so we forecast at the station's coordinates."""
    p = os.path.join(WDIR, 'stations.json')
    if not os.path.exists(p): return {}
    tab = load_json_strict(p)
    if not isinstance(tab, dict):
        raise ValueError(f'{p}: stations table is not an object')
    return tab

def city_table():
    path = os.path.join(WDIR, 'cities.json')
    if os.path.exists(path):
        tab = load_json_strict(path)
        if not isinstance(tab, dict):
            raise ValueError(f'{path}: city table is not an object')
    else:
        tab = {}
    uni = load_json_strict('data/tape/universe.json')
    if not isinstance(uni, list):
        raise ValueError('data/tape/universe.json: not a row list')
    pat = re.compile(r'^(highest|lowest)-temperature-in-(.+?)-on-([a-z]+-\d+-\d{4})$')
    slugs = sorted({m.group(2) for e in {r['event'] for r in uni}
                    if (m := pat.match(e))})
    changed = False
    for s in slugs:
        if s in tab:
            continue
        g = geocode(s)
        if g:
            tab[s] = g
            changed = True
        else:
            print("  !! geocode failed:", s, flush=True)
    if changed:
        atomic_write_json(path, tab)
    # override with the actual resolution-station coordinates
    for c, v in station_table().items():
        if c in tab:
            tab[c] = dict(tab[c], lat=v['lat'], lon=v['lon'],
                          station=v.get('station'), icao=v.get('icao'))
    return tab

# ---------------------------------------------------------------- forecasts
def fetch_forecast(city):
    """Hourly refresh; returns the raw Open-Meteo payload."""
    hour = datetime.now(timezone.utc).strftime('%Y%m%d%H')
    out = os.path.join(WDIR, f"fc_{city['city']}_{city['lat']:.3f}_{city['lon']:.3f}_{hour}.json")
    url = (f"{FC}?latitude={city['lat']}&longitude={city['lon']}"
           f"&hourly=temperature_2m&daily=temperature_2m_max,temperature_2m_min"
           f"&timezone=auto&forecast_days=3&past_days=1")
    return http_json(url, out)

METAR_API = 'https://aviationweather.gov/api/data/metar'

def fetch_metar(icao, hours=26, max_age=1200):
    """NOAA METAR observations for the exact station the market resolves on.
    These ARE the resolution source, so they beat any grid reanalysis."""
    if not icao: return []
    out = os.path.join(WDIR, f"metar_{icao}.json")
    if os.path.exists(out) and (time.time() - os.path.getmtime(out)) < max_age:
        try:
            cached = load_json_strict(out)
            if isinstance(cached, list):
                return cached
        except Exception:
            pass
    r = subprocess.run(['curl','-s','--max-time','25',
                        f"{METAR_API}?ids={icao}&hours={hours}&format=json"],
                       capture_output=True)
    try:
        rows = loads_strict(r.stdout.decode('utf-8'))
    except Exception:
        return []
    if isinstance(rows, list):
        try: atomic_write_json(out, rows)
        except Exception: pass
        return rows
    return []

def metar_extremes(rows, tz, date_str):
    """Station-local observed max/min (Celsius) for the given local date."""
    if not isinstance(rows, list) or not rows: return None, None
    try:
        from zoneinfo import ZoneInfo
        z = ZoneInfo(tz)
    except Exception:
        z = timezone.utc
    vals = []
    for o in rows:
        if not isinstance(o, dict):
            continue
        t, temp = o.get('obsTime'), o.get('temp')
        if t is None or temp is None: continue
        try:
            lt = datetime.fromtimestamp(int(t), z)
            temp = float(temp)
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        if not math.isfinite(temp):
            continue
        if lt.strftime('%Y-%m-%d') == date_str:
            vals.append(temp)
    if not vals: return None, None
    return max(vals), min(vals)

def _parse_ts(s):
    # Open-Meteo returns local ISO times (no tz suffix) when timezone=auto
    return datetime.strptime(s, '%Y-%m-%dT%H:%M')

def day_view(fc, date_str):
    """Extract per-date info: forecast tmax/tmin, running observed max/min so far."""
    if not fc: return None
    d, h = fc.get('daily', {}), fc.get('hourly', {})
    times_d = d.get('time') or []
    tmaxs = d.get('temperature_2m_max') or []
    tmins = d.get('temperature_2m_min') or []
    try:
        i = times_d.index(date_str)
        tmax, tmin = float(tmaxs[i]), float(tmins[i])
    except (ValueError, IndexError, TypeError, OverflowError):
        return None
    if not math.isfinite(tmax) or not math.isfinite(tmin):
        return None
    # hours already observed, judged in the CITY's local time (Open-Meteo returns
    # hourly times in the requested timezone and the offset in the payload)
    off = fc.get('utc_offset_seconds') or 0
    now_local = datetime.now(timezone.utc) + timedelta(seconds=off)
    run_max = run_min = None
    times, temps = h.get('time') or [], h.get('temperature_2m') or []
    if times:
        obs = []
        for t, v in zip(times, temps):
            if not isinstance(t, str) or not t.startswith(date_str) or v is None:
                continue
            try:
                observed_at = _parse_ts(t)
                value = float(v)
            except (TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(value):
                continue
            if observed_at <= now_local.replace(tzinfo=None):
                obs.append(value)
        run_max = max(obs) if obs else None
        run_min = min(obs) if obs else None
    return dict(tmax=tmax, tmin=tmin, run_max=run_max, run_min=run_min)

# ---------------------------------------------------------------- buckets
BUCKET_RE = re.compile(r'^(-?\d+)°C( or below| or higher)?$')
BUCKET_RE_F = re.compile(r'^(-?\d+)(?:-(-?\d+))?°F( or below| or higher)?$')

def _f_to_c(x):
    return (x - 32.0) * 5.0 / 9.0

def bucket_bounds(label, is_high=True):
    """Return (lo, hi) interval credited to the bucket, ALWAYS in Celsius.

    International markets are 1-degree Celsius buckets ('17°C', 'X or below').
    US markets are 2-degree Fahrenheit buckets ('44-45°F'); we convert their
    bounds to Celsius so the whole model stays in one unit.
    """
    if not isinstance(label, str):
        return None
    m = BUCKET_RE.match(label.replace('°', '°'))
    if m:
        v = int(m.group(1)); tail = m.group(2) or ''
        if tail == ' or below':  return (-99.0, v + 0.5)
        if tail == ' or higher': return (v - 0.5,  99.0)
        return (v - 0.5, v + 0.5)
    m = BUCKET_RE_F.match(label)
    if m:
        lo = int(m.group(1)); hi = int(m.group(2)) if m.group(2) is not None else lo
        tail = m.group(3) or ''
        if tail == ' or below':   flo, fhi = -999.0, lo + 0.5
        elif tail == ' or higher': flo, fhi = lo - 0.5, 999.0
        else:                      flo, fhi = lo - 0.5, hi + 0.5
        return (_f_to_c(flo), _f_to_c(fhi))
    return None

# ---------------------------------------------------------------- forecast error
# Real day-ahead FORECAST error of the daily extreme, measured with Open-Meteo's
# Previous-Runs API (scripts/forecast_error.py):  the error of the daily max
# forecast issued N days before the day, vs what the model later settled on.
#   lead 1: sd 1.09 (high) / 0.93 (low)      lead 2: 1.45 / 1.79
#   lead 3: 1.60 / 1.93
# The station-vs-grid sigma in bias.json does NOT contain this term, so p_yes
# must add it in quadrature or the gate is over-confident -- badly so for
# TOMORROW's markets, which are ~44% of the quoted universe.
FC_SIGMA = {'high': {0: 1.09, 1: 1.09, 2: 1.45, 3: 1.60},
            'low':  {0: 0.93, 1: 0.93, 2: 1.79, 3: 1.93}}

def fc_lead_sigma(lead_days, is_high=True):
    """Forecast-error sd (°C) for a market `lead_days` ahead of the local day."""
    tab = FC_SIGMA['high' if is_high else 'low']
    if lead_days is None: return tab[1]
    if lead_days <= 0: return tab[0]
    return tab.get(int(lead_days), tab[3])

def norm_cdf(x, mu, sigma):
    return 0.5 * (1 + math.erf((x - mu) / (sigma * math.sqrt(2))))

def p_yes(label, dv, is_high=True, sigma=1.5, bias=0.0, frac_left=None, fc_sigma=0.0):
    b = bucket_bounds(label)
    if not b or not dv: return None
    mu = dv.get('tmax') if is_high else dv.get('tmin')
    if mu is None: return None
    try:
        mu = float(mu) + float(bias)
        sigma = float(sigma)
        fc_sigma = float(fc_sigma or 0.0)
    except (TypeError, ValueError, OverflowError):
        return None
    if not (math.isfinite(mu) and math.isfinite(sigma)
            and math.isfinite(fc_sigma)):
        return None
    run = dv.get('run_max') if is_high else dv.get('run_min')
    if run is not None:
        try:
            run = float(run)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(run):
            return None
    # the day's extreme can only move one way from what is already observed
    if run is not None:
        mu = max(mu, run) if is_high else min(mu, run)
    # total sd = station-vs-grid (sigma) + day-ahead forecast error, in quadrature
    sg = math.sqrt(max(0.0, sigma * sigma + fc_sigma ** 2))
    # uncertainty about the final extreme shrinks as the local day elapses
    if run is not None and frac_left is not None:
        sg = sg * max(0.20, math.sqrt(max(frac_left, 0.0)))
    lo, hi = b
    if sg <= 0:
        return 1.0 if lo <= mu <= hi else 0.0
    p = norm_cdf(hi, mu, sg) - norm_cdf(lo, mu, sg)
    # deterministic override from the running extreme (today only):
    #   for HIGH markets the final V >= run_max; for LOW markets V <= run_min.
    if run is not None:
        open_top = hi >= 90.0
        open_bot = lo <= -90.0
        if is_high:
            if open_top and run >= lo: p = 1.0        # already >= the open-top edge
            elif run >= hi:            p = 0.0        # already above a bounded bucket
        else:
            if open_bot and run <= hi: p = 1.0        # already <= the open-bottom edge
            elif run <= lo:            p = 0.0        # already below a bounded bucket
    return p

MONTHS = {m: i+1 for i, m in enumerate(
    ['january','february','march','april','may','june','july','august','september','october','november','december'])}

def event_date(slug):
    pat = re.compile(r'^(highest|lowest)-temperature-in-(.+?)-on-([a-z]+)-(\d+)-(\d{4})$')
    m = pat.match(slug)
    if not m: return None, None
    return m.group(1), f"{m.group(5)}-{MONTHS[m.group(3)]:02d}-{int(m.group(4)):02d}"

def load_bias():
    p = os.path.join(WDIR, 'bias.json')
    if not os.path.exists(p): return {}
    bias = load_json_strict(p)
    if not isinstance(bias, dict):
        raise ValueError(f'{p}: bias table is not an object')
    return bias

def day_frac_left(tz, date_str):
    """Fraction of the station-local calendar day still ahead (0..1)."""
    try:
        from zoneinfo import ZoneInfo
        z = ZoneInfo(tz)
    except Exception:
        return None
    now = datetime.now(z)
    today = now.strftime('%Y-%m-%d')
    if today < date_str: return 1.0
    if today > date_str: return 0.0
    end = datetime(now.year, now.month, now.day, 23, 59, 59, tzinfo=z)
    return max(0.0, (end - now).total_seconds() / 86400.0)


def _append_pyes_ledger(path, rows, ts):
    """Append one weather prediction batch under an inter-process lock."""
    path = os.fspath(path)
    try:
        import fcntl
    except ImportError:
        fcntl = None
    lock = None
    if fcntl is not None:
        lock = open(path + '.lock', 'a+')
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
    try:
        with open(path, 'a', encoding='utf-8') as lf:
            for r in rows:
                lf.write(json.dumps(dict(ts=ts, cond=r['cond'], p=r['p_yes'],
                                         p_grid=r.get('p_grid'), p_none=r.get('p_none'),
                                         lead=r.get('lead')),
                                    allow_nan=False) + chr(10))
    finally:
        if lock is not None:
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            finally:
                lock.close()


def annotate(sigma=None):
    uni = load_json_strict('data/tape/universe.json')
    if not isinstance(uni, list):
        raise ValueError('data/tape/universe.json: not a row list')
    cities = city_table()
    bias_tab = load_bias()
    fc_cache, mt_cache = {}, {}
    rows = []
    for r in uni:
        kind, date = event_date(r['event'])
        if not kind: continue
        city_slug = re.match(r'^(highest|lowest)-temperature-in-(.+?)-on-', r['event']).group(2)
        c = cities.get(city_slug)
        if not c: continue
        if city_slug not in fc_cache:
            fc_cache[city_slug] = fetch_forecast(c)
            mt_cache[city_slug] = fetch_metar(c.get('icao'))
        dv = day_view(fc_cache[city_slug], date)
        dv_grid = dict(dv) if dv else None       # C4: grid nowcast, pre-METAR
        if dv:
            # the resolution station's OWN observations beat the grid reanalysis
            mx, mn = metar_extremes(mt_cache.get(city_slug), c.get('tz'), date)
            if mx is not None: dv['run_max'] = mx
            if mn is not None: dv['run_min'] = mn
        btab = bias_tab.get(city_slug) or bias_tab.get('_default') or dict(bias=0.0, sigma=1.5)
        sg = sigma if sigma is not None else btab.get('sigma', 1.5)
        fl = day_frac_left(c.get('tz'), date)
        try:
            from zoneinfo import ZoneInfo
            local_today = datetime.now(ZoneInfo(c['tz'])).date()
        except Exception:
            local_today = datetime.now(timezone.utc).date()
        lead_days = (datetime.strptime(date, '%Y-%m-%d').date() - local_today).days
        fc_sig = fc_lead_sigma(lead_days, is_high=(kind == 'highest'))
        p = p_yes(r['bucket'], dv, is_high=(kind == 'highest'), sigma=sg,
                  bias=btab.get('bias', 0.0), frac_left=fl, fc_sigma=fc_sig)
        if p is None: continue
        # C4 counterfactuals, computed from the SAME sigma/bias/frac_left so the
        # only moving part is which nowcast fed into mu/run:
        #   p_grid = grid reanalysis run-extreme (no METAR override)
        #   p_none = pure forecast, no running extreme and no shrinking sigma
        p_grid = p_none = None
        if dv_grid is not None:
            try:
                p_grid = p_yes(r['bucket'], dv_grid, is_high=(kind == 'highest'),
                               sigma=sg, bias=btab.get('bias', 0.0), frac_left=fl,
                               fc_sigma=fc_sig)
                p_none = p_yes(r['bucket'], dict(dv_grid, run_max=None, run_min=None),
                               is_high=(kind == 'highest'), sigma=sg,
                               bias=btab.get('bias', 0.0), frac_left=None,
                               fc_sigma=fc_sig)
            except Exception:
                pass
        rows.append(dict(cond=r['conditionId'], event=r['event'], bucket=r['bucket'],
                         slug=r['slug'], p_yes=round(p, 4), bias=btab.get('bias', 0.0),
                         sigma=sg, fc_sigma=round(fc_sig, 3), lead=lead_days, dv=dv,
                         p_grid=(None if p_grid is None else round(p_grid, 4)),
                         p_none=(None if p_none is None else round(p_none, 4))))
    expected = {str(r.get('conditionId')) for r in uni
                if r.get('conditionId') and event_date(r.get('event') or '')[0]}
    actual = {str(r['cond']) for r in rows}
    if (not expected or len(rows) != len(expected) or actual != expected):
        raise RuntimeError(
            f'weather annotation incomplete: {len(rows)}/{len(expected)} buckets')
    ts = int(time.time())
    # atomic: shadow (symmetric) and shadow_vg both call annotate() and read the
    # newest probs_*.json; a torn write here would crash the desk mid-cycle.
    atomic_write_json(os.path.join(WDIR, f"probs_{ts}.json"),
                      dict(ts=ts, sigma=sigma, rows=rows))
    # append-only prediction ledger: probs_*.json only keeps the last 3 snapshots,
    # but we need the FULL history of our live (forecast-based) p_yes to later score
    # it against the market price and the eventual outcome at matched times.
    _append_pyes_ledger(os.path.join(WDIR, 'pyes_ledger.jsonl'), rows, ts)
    for f in sorted(glob.glob(os.path.join(WDIR, 'probs_*.json')))[:-3]:
        try: os.remove(f)
        except OSError: pass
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
