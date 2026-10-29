#!/usr/bin/env python3
"""Score archived multi-model weather forecasts against resolved markets.

Open-Meteo's Previous-Runs API exposes the forecast issued on an earlier day
(``temperature_2m_previous_dayN``).  This is point-in-time data, unlike a
reanalysis or a latest-run request for a past date.  We use several independent
models as a small ensemble and compare bucket probabilities with the market.

The default comparison is the day-ahead run (previous_day1) and the market at
24h before close.  No result is used as a trading signal until it beats the
market out of sample.
"""
import argparse
import collections
import concurrent.futures
import datetime as dt
import json
import math
import os
import re
import statistics
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import book_tape
from weather import bucket_bounds

WDIR = 'data/weather'
PR_URL = 'https://previous-runs-api.open-meteo.com/v1/forecast'
MODELS = ['ecmwf_ifs025', 'icon_seamless', 'gem_global',
          'meteofrance_seamless', 'ukmo_seamless', 'gfs025']
EVENT_RE = re.compile(
    r'^(highest|lowest)-temperature-in-(.+?)-on-([a-z]+)-(\d+)-(\d{4})$')
MONTHS = {m: i + 1 for i, m in enumerate(
    ['january', 'february', 'march', 'april', 'may', 'june', 'july',
     'august', 'september', 'october', 'november', 'december'])}


def event_date(slug):
    m = EVENT_RE.match(slug or '')
    if not m:
        return None
    return f"{m.group(5)}-{MONTHS[m.group(3)]:02d}-{int(m.group(4)):02d}"


def fetch_city(city, name, days=20, timeout=45):
    """Fetch and cache previous-day runs for one settlement station."""
    path = os.path.join(WDIR, f'prx_{name}_{city["lat"]:.3f}_{city["lon"]:.3f}.json')
    if os.path.exists(path) and os.path.getsize(path) > 100:
        try:
            return json.load(open(path, encoding='utf-8'))
        except Exception:
            pass
    hourly = ['temperature_2m_previous_day1', 'temperature_2m_previous_day2']
    params = dict(latitude=city['lat'], longitude=city['lon'],
                  hourly=','.join(hourly), models=','.join(MODELS),
                  past_days=str(days), forecast_days='0', timezone='auto')
    url = PR_URL + '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'User-Agent': 'poly-weather-research/1.0'})
    with urllib.request.urlopen(req, timeout=timeout) as fh:
        data = json.load(fh)
    if data.get('error'):
        raise RuntimeError(data.get('reason') or data['error'])
    os.makedirs(WDIR, exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh)
    os.replace(tmp, path)
    return data


def daily_maxima(payload, lead=1):
    """model -> local-date -> maximum hourly temperature (C)."""
    hourly = (payload or {}).get('hourly') or {}
    times = hourly.get('time') or []
    prefix = f'temperature_2m_previous_day{lead}_'
    out = {}
    for key, values in hourly.items():
        if not key.startswith(prefix):
            continue
        model = key[len(prefix):]
        days = {}
        for ts, value in zip(times, values):
            if value is None:
                continue
            day = ts[:10]
            days[day] = max(days.get(day, -1e9), float(value))
        out[model] = days
    return out


def norm_cdf(x, mu, sigma):
    return 0.5 * (1.0 + math.erf((x - mu) / (sigma * math.sqrt(2.0))))


def bucket_probability(values, bounds, mode='raw', sigma=1.0):
    """P(bucket) from member daily maxima.

    raw   : fraction of members inside the bucket (coarse, 1/6 steps)
    gauss : equal mixture of Gaussian kernels, one per member
    """
    if not values or not bounds:
        return None
    lo, hi = bounds
    if mode == 'raw':
        return sum(1.0 for v in values if lo <= v < hi) / len(values)
    if mode != 'gauss':
        raise ValueError(f'unknown probability mode {mode!r}')
    return sum(norm_cdf(hi, v, sigma) - norm_cdf(lo, v, sigma)
               for v in values) / len(values)


def load_conditions(lo, hi):
    """Deduplicated highest-temperature conditions with end date in range."""
    out, seen = [], set()
    for line in open('data/tape/universe_hist.jsonl', encoding='utf-8'):
        try:
            payload = json.loads(line)
        except Exception:
            continue
        for row in payload.get('rows') or []:
            cond = row.get('conditionId')
            if not cond or cond in seen:
                continue
            event = row.get('event') or ''
            if not event.startswith('highest-temperature-in-'):
                continue
            date = event_date(event)
            end = row.get('end') or ''
            if not date or not end or not (lo <= date <= hi):
                continue
            seen.add(cond)
            row = dict(row)
            row['date'] = date
            out.append(row)
    return out


def load_books(needed, starts, ends, path='data/tape/books.jsonl', tol=3600,
               empty_path=None):
    """Nearest live YES book per condition around its comparison time.

    Book clears split the tape into quote epochs.  A target inside a clear may
    not borrow a numeric row from the next epoch, and an older quote may not be
    reused after its clear.
    """
    wanted = set(needed)
    targets = {c: float(starts[c]) for c in wanted if c in starts}
    if not targets:
        return {}
    states = {
        c: dict(left_ts=None, left=None, left_empty=False,
                right_seen=False, right_ts=None, right=None, right_empty=False)
        for c in targets
    }
    lo = min(targets.values()) - tol
    hi = max(targets.values()) + tol
    for _, _, b in book_tape.iter_rows(path, empty_path=empty_path,
                                        strict=False):
        cond = b.get('cond')
        if cond not in targets:
            continue
        try:
            ts = float(b.get('ts'))
        except (TypeError, ValueError, OverflowError):
            continue
        if ts < lo or ts > hi:
            continue
        target = targets[cond]
        window_hi = min(float(ends.get(cond, target + tol)), target + tol)
        if ts > window_hi:
            continue
        state = states[cond]
        if ts <= target:
            if state['left_ts'] is None or ts > state['left_ts']:
                state.update(left_ts=ts, left=b,
                             left_empty=b.get('empty') is True)
            elif ts == state['left_ts'] and b.get('empty') is True:
                state.update(left_empty=True)
        elif not state['right_seen']:
            state.update(right_seen=True, right_ts=ts, right=b,
                         right_empty=b.get('empty') is True)
        elif ts == state['right_ts'] and b.get('empty') is True:
            state.update(right_empty=True)

    best = {}
    for cond, state in states.items():
        target = targets[cond]
        candidates = []
        # If the latest event at the target is a clear, the target is inside
        # an unobservable gap; even a later numeric row is a different epoch.
        if state['left_ts'] is not None and state['left_empty']:
            continue
        if (state['left_ts'] is not None
                and target - state['left_ts'] <= tol):
            candidates.append((target - state['left_ts'], state['left']))
        if (state['right_seen'] and not state['right_empty']
                and state['right_ts'] - target <= tol):
            candidates.append((state['right_ts'] - target, state['right']))
        if not candidates:
            continue
        dist, b = min(candidates, key=lambda item: item[0])
        try:
            mid = (float(b['yes_bid']) + float(b['yes_ask'])) / 2.0
            ya, na = float(b['yes_ask']), float(b['no_ask'])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        best[cond] = (dist, mid, ya, na)
    return best


def parse_ts(iso):
    return dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp()


def score(rows, forecast, outcomes, lead=1, mode='raw', sigma=1.0,
          book=None, compare_lead_hours=24.0):
    """Return condition-level scores for ensemble and market."""
    units = []
    for row in rows:
        cond = row['conditionId']
        if cond not in outcomes:
            continue
        bounds = bucket_bounds(row.get('bucket') or '')
        if not bounds:
            continue
        values = forecast.get(row['date']) or []
        p = bucket_probability(values, bounds, mode=mode, sigma=sigma)
        if p is None:
            continue
        y = 1.0 if outcomes[cond].get('yes') else 0.0
        rec = dict(cond=cond, date=row['date'], y=y, p=p,
                   brier=(p - y) ** 2)
        b = (book or {}).get(cond)
        if b:
            _, mid, ya, na = b
            rec.update(mid=mid, yes_ask=ya, no_ask=na,
                       brier_market=(mid - y) ** 2)
        units.append(rec)
    return units


def summarize(units, threshold=0.05, fee=0.0):
    ens = [u['brier'] for u in units]
    paired = [u for u in units if 'brier_market' in u]
    out = dict(n=len(units), ensemble_brier=statistics.mean(ens) if ens else None)
    if paired:
        out.update(n_paired=len(paired),
                   market_brier=statistics.mean(u['brier_market'] for u in paired),
                   brier_diff=statistics.mean(u['brier'] - u['brier_market'] for u in paired))
    bets = []
    for u in paired:
        p, mid = u['p'], u['mid']
        if p - mid > threshold and 0.01 < u['yes_ask'] < 0.99:
            price = u['yes_ask'] * (1.0 + fee)
            bets.append((u['y'] - price, 'yes'))
        elif mid - p > threshold and 0.01 < u['no_ask'] < 0.99:
            price = u['no_ask'] * (1.0 + fee)
            bets.append(((1.0 - u['y']) - price, 'no'))
    if bets:
        out.update(bets=len(bets), edge_c=statistics.mean(x[0] for x in bets) * 100,
                   pnl=sum(x[0] for x in bets),
                   yes_bets=sum(1 for x in bets if x[1] == 'yes'),
                   no_bets=sum(1 for x in bets if x[1] == 'no'))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--lo', default='2026-10-13')
    ap.add_argument('--hi', default='2026-10-22')
    ap.add_argument('--lead', type=int, default=1, choices=(1, 2))
    ap.add_argument('--mode', default='gauss', choices=('raw', 'gauss'))
    ap.add_argument('--sigma', type=float, default=1.0)
    ap.add_argument('--book-tol', type=float, default=3600.0)
    ap.add_argument('--threshold', type=float, default=0.05)
    ap.add_argument('--fee', type=float, default=0.0)
    ap.add_argument('--cities', default=None,
                    help='comma-separated city slugs; default all stations')
    ap.add_argument('--json-out', default=None)
    args = ap.parse_args(argv)

    cities = json.load(open(os.path.join(WDIR, 'stations.json'), encoding='utf-8'))
    if args.cities:
        keep = {x.strip() for x in args.cities.split(',') if x.strip()}
        cities = {k: v for k, v in cities.items() if k in keep}
    rows = load_conditions(args.lo, args.hi)
    by_city = collections.defaultdict(list)
    for row in rows:
        ev = row.get('event') or ''
        m = EVENT_RE.match(ev)
        if m:
            by_city[m.group(2)].append(row)

    payloads = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(fetch_city, city, name): name
                for name, city in cities.items() if name in by_city}
        for fut in concurrent.futures.as_completed(futs):
            name = futs[fut]
            try:
                payloads[name] = fut.result()
            except Exception as exc:
                print(f'fetch {name}: {exc}', file=sys.stderr)
    print(f'cities with forecasts: {len(payloads)}/{len(by_city)}; '
          f'conditions: {len(rows):,}')

    outcomes = json.load(open('data/settled_cache.json', encoding='utf-8'))
    starts, ends = {}, {}
    for row in rows:
        end = parse_ts(row['end'])
        cond = row['conditionId']
        ends[cond] = end
        starts[cond] = end - args.book_tol * 24  # replaced below for book target
    target_lead = args.lead * 24.0
    for row in rows:
        end = parse_ts(row['end'])
        starts[row['conditionId']] = end - target_lead * 3600.0
    book = load_books(set(starts), starts, {c: t + args.book_tol for c, t in starts.items()},
                      tol=args.book_tol)
    print(f'books matched: {len(book):,}')

    units = []
    for name, payload in payloads.items():
        fc = daily_maxima(payload, lead=args.lead)
        merged = collections.defaultdict(list)
        for model, days in fc.items():
            for day, value in days.items():
                merged[day].append(value)
        city_rows = [r for r in by_city[name] if r['conditionId'] in outcomes]
        units.extend(score(city_rows, merged, outcomes, lead=args.lead,
                           mode=args.mode, sigma=args.sigma, book=book,
                           compare_lead_hours=target_lead))

    summary = summarize(units, threshold=args.threshold, fee=args.fee)
    print(json.dumps(summary, indent=2, sort_keys=True))
    if args.json_out:
        json.dump(dict(summary=summary, units=units), open(args.json_out, 'w'),
                  indent=1)
        print('wrote', args.json_out)


if __name__ == '__main__':
    main()
