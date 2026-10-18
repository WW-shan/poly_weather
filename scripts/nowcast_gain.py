#!/usr/bin/env python3
"""C4: does the METAR nowcast add anything over the numerical forecast?

weather.annotate() now logs three predictions per (ts, cond) into
data/weather/pyes_ledger.jsonl:
    p      live      (METAR run-extreme when the station reported, else grid)
    p_grid grid      (Open-Meteo hourly reanalysis for elapsed local hours)
    p_none forecast  (no running extreme at all; full-sigma day-ahead forecast)

This tool pairs those snapshots with eventual bucket outcomes and asks, by
lead stratum:
  * Brier of each variant (is the nowcast LOWER-error than pure forecast?)
  * paired t on (p - p_grid) restricted to snapshots where METAR actually
    moved the number (p != p_grid) -- the honest "METAR increment" test.

Lead strata: 0-1 (same-day / day-ahead) vs 2+ (where nowcast information
should be irrelevant because the local day hasn't started).

Run: python3 scripts/nowcast_gain.py [--pages 4] [--json out.json]
"""
import os, sys, json, math, argparse, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

LEDGER = 'data/weather/pyes_ledger.jsonl'


def load_ledger(path=LEDGER):
    rows = []
    if not os.path.exists(path):
        return rows
    for line in open(path):
        try:
            d = json.loads(line)
        except Exception:
            continue
        if d.get('cond') is not None and d.get('p') is not None:
            rows.append(d)
    return rows


def parse_epoch(s):
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(str(s).replace('Z', '+00:00')).timestamp()
    except Exception:
        return None


def load_outcomes(pages=4):
    """cond -> (y, end_epoch).  Winners from closed gamma weather events."""
    from calibrate_weather import closed_events
    out = {}
    for e in closed_events(pages=pages):
        for m in e.get('markets', []):
            c = m.get('conditionId')
            if not c or not m.get('closed'):
                continue
            try:
                pr = json.loads(m.get('outcomePrices') or '[]')
                v = float(pr[0])
            except Exception:
                continue
            out[c] = (1 if v > 0.99 else 0, parse_epoch(m.get('endDate')))
    return out


def brier(units, key):
    rows = [u for u in units if u.get(key) is not None]
    if not rows:
        return None, 0
    return sum((float(u[key]) - u['y']) ** 2 for u in rows) / len(rows), len(rows)


def paired_t(units, a, b):
    """mean diff and t of (score_a - score_b) over units carrying BOTH, for
    tests we call it with predictions and diff the Brier terms directly."""
    dif = []
    for u in units:
        if u.get(a) is None or u.get(b) is None:
            continue
        dif.append((float(u[a]) - u['y']) ** 2 - (float(u[b]) - u['y']) ** 2)
    n = len(dif)
    if n < 2:
        return None, None, n
    m = sum(dif) / n
    sd = math.sqrt(sum((d - m) ** 2 for d in dif) / (n - 1))
    t = None if sd == 0 else m / (sd / math.sqrt(n))
    return m, t, n


def build_units(ledger, outcomes, require_cf=True):
    """Snapshots joined to outcomes.  require_cf keeps only rows carrying the
    C4 counterfactuals (p_grid/p_none/lead): a pre-C4 row has outcomes but no
    comparison fields, so counting it inflates the denominator and makes the
    METAR-moved test look like a measured 0 instead of an empty set."""
    units = []
    for d in ledger:
        if require_cf and d.get('p_grid') is None:
            continue
        o = outcomes.get(d['cond'])
        if not o:
            continue
        y, end = o
        ts = int(d.get('ts') or 0)
        if end and ts > end:             # snapshot after the market closed: not info
            continue
        units.append(dict(ts=ts, cond=d['cond'], lead=d.get('lead'), y=y,
                          p=d.get('p'), p_grid=d.get('p_grid'),
                          p_none=d.get('p_none')))
    return units


def report(units, collect=False):
    summary = dict(units=len(units), strata={})
    print(f"units (annotated snapshot x settled condition): {len(units)}")
    if not units:
        print("comparable annotated snapshots: 0 -- no settled market carries the C4 "
              "counterfactuals yet (annotation started 10-17; first annotated cohort "
              "settles 10-18).  NOT a measured zero.")
        summary['note'] = 'no comparable units yet'
        summary['metar_moved'] = 0
        summary['comparable'] = 0
        return summary if collect else None
    for name, lo, hi in (('lead 0-1', -99, 1), ('lead 2+', 2, 99)):
        sel = [u for u in units if u.get('lead') is not None and lo <= u['lead'] <= hi]
        if not sel:
            continue
        print(f"\n[{name}]  n={len(sel)}")
        st = dict(n=len(sel))
        for key, label in (('p', 'live (METAR when reported)'),
                           ('p_grid', 'grid nowcast'),
                           ('p_none', 'pure forecast (no nowcast)')):
            b, n = brier(sel, key)
            if b is None:
                continue
            st[f'brier_{key}'] = round(b, 4); st[f'brier_{key}_n'] = n
            print(f"   Brier {label:<30} {b:.4f}  (n={n})")
        d, t, n = paired_t(sel, 'p', 'p_none')
        if n >= 2:
            st['pair_pure'] = dict(diff=round(d, 4), t=(None if t is None else round(t, 2)), n=n)
            print(f"   paired Brier diff live-vs-pure: {d:+.4f}  t={t if t is None else round(t,2)}  n={n}")
        d, t, n = paired_t(sel, 'p', 'p_grid')
        if n >= 2:
            st['pair_grid'] = dict(diff=round(d, 4), t=(None if t is None else round(t, 2)), n=n)
            print(f"   paired Brier diff live-vs-grid: {d:+.4f}  t={t if t is None else round(t,2)}  n={n}")
        summary['strata'][name] = st
    comparable = [u for u in units if u.get('p') is not None and u.get('p_grid') is not None]
    metar_moved = [u for u in comparable if abs(u['p'] - u['p_grid']) > 1e-9]
    summary['metar_moved'] = len(metar_moved)
    summary['comparable'] = len(comparable)
    print(f"\nsnapshots where METAR moved p: {len(metar_moved)}/{len(comparable)} comparable")
    return summary if collect else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pages', type=int, default=4, help='closed_events pages')
    ap.add_argument('--json', default=None)
    ap.add_argument('--summary-json', default=None,
                    help='write only the compact per-stratum summary (daily series)')
    a = ap.parse_args()
    ledger = load_ledger()
    with_cf = [d for d in ledger if d.get('p_grid') is not None]
    print(f"ledger rows: {len(ledger)}  (with C4 counterfactuals: {len(with_cf)})")
    if not with_cf:
        print("no counterfactual rows yet -- annotate runs will start logging them")
        return
    outcomes = load_outcomes(a.pages)
    print(f"settled conditions available: {len(outcomes)}")
    units = build_units(ledger, outcomes)
    summary = report(units, collect=True)
    if a.summary_json:
        import time as _t
        summary['ts'] = int(_t.time())
        json.dump(summary, open(a.summary_json, 'w'), indent=1)
        print(f"-> {a.summary_json}")
    if a.json:
        json.dump(units, open(a.json, 'w'), indent=1)
        print(f"\n-> {a.json}")


if __name__ == '__main__':
    main()
