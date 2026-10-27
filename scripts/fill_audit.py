#!/usr/bin/env python3
"""Expected-vs-booked fill audit for every shadow arm.

Catches the "quotes rest but can never fill" failure class (found live
2026-10-17: shadow_nw's periodic _amap rebuild dropped non-weather tokens and
80 minutes of qualifying prints produced zero fills).  For each arm:

  * load its intervals from state.json
  * replay its OWN print tape over the last `--window` seconds with the same
    matching rule as shadow.process_prints:
        SELL print on token T  fills our bid on T if px <= our price
        BUY  print on token T  fills our bid on other(T) if our price >= 1 - px
  * count prints that match at least one active interval ("qualifying prints")
  * count booked fill events in the same window
  * FLAG when expected > 0 and booked == 0, or booked/expected < threshold

One print can sweep several price levels / intervals and produce several fill
events, so booked/qualifying-prints can legitimately exceed 1.0.  The flag is
for the opposite failure: quotes rested but nothing was booked.

Run: python3 scripts/fill_audit.py [--window 7200]
"""
import os, sys, json, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pmlib

ARMS = {
    'data/shadow': ['data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_vg': ['data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_nc': ['data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_rs': ['data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_ct': ['data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_e2': ['data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_c1k': ['data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_nw': ['data/tape/nonweather_trades.jsonl'],
    # The live-gate profile.  Keep it in the same expected-vs-booked audit as
    # the legacy arms; a green legacy arm must never hide a dead B desk.
    'data/shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095': [
        'data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
}
UNI = {
    'data/shadow_nw': 'data/tape/nonweather_universe.json',
}
WEATHER_UNIS = ('data/tape/universe.json', 'data/tape/universe_hist.jsonl')


def build_amap(arm):
    m = {}
    paths = [UNI[arm]] if arm in UNI else list(WEATHER_UNIS)
    for p in paths:
        if not os.path.exists(p):
            continue
        if p.endswith('.jsonl'):
            for lineno, doc in pmlib.iter_jsonl(p, strict=True,
                                                require_object=True):
                rows = doc.get('rows', [])
                if not isinstance(rows, list):
                    raise ValueError(f'{p}:{lineno}: rows is not a list')
                for r in rows:
                    if not isinstance(r, dict):
                        raise ValueError(f'{p}:{lineno}: universe row is not an object')
                    if r.get('yes'):
                        m.setdefault(r['yes'], (r['conditionId'], 'yes'))
                    if r.get('no'):
                        m.setdefault(r['no'], (r['conditionId'], 'no'))
        else:
            doc = pmlib.load_json_strict(p)
            rows = doc.get('rows') if isinstance(doc, dict) else doc
            if not isinstance(rows, list):
                raise ValueError(f'{p}: universe document has no row list')
            for r in rows:
                if not isinstance(r, dict):
                    raise ValueError(f'{p}: universe row is not an object')
                if r.get('yes'):
                    m.setdefault(r['yes'], (r['conditionId'], 'yes'))
                if r.get('no'):
                    m.setdefault(r['no'], (r['conditionId'], 'no'))
    return m


def count_expected(intervals, prints, amap):
    """Same match rule as shadow.process_prints, count-level."""
    by = {}
    for iv in intervals:
        by.setdefault((iv['cond'], iv['leg']), []).append(iv)
    n = 0
    for p in prints:
        cl = amap.get(p.get('asset'))
        if not cl:
            continue
        cond, leg = cl
        other = 'no' if leg == 'yes' else 'yes'
        if p['side'] == 'SELL':
            cands = by.get((cond, leg), [])
            hit = any(iv['t0'] <= p['ts'] and (iv['t1'] is None or p['ts'] < iv['t1'])
                      and p['price'] <= iv['price'] + 1e-9 for iv in cands)
        else:
            cands = by.get((cond, other), [])
            hit = any(iv['t0'] <= p['ts'] and (iv['t1'] is None or p['ts'] < iv['t1'])
                      and iv['price'] >= (1 - p['price']) - 1e-9 for iv in cands)
        n += 1 if hit else 0
    return n


def classify(exp, got, min_ratio, has_open, state_age=None,
             stale_after=600.0):
    """Flag string for one arm.  An arm that is not currently resting any
    quotes (e.g. pinned at its exposure cap) cannot fill by design: its old,
    closed intervals must not be reported as a fill bug. Stale state is also
    not a current fill verdict; process supervision owns that failure class."""
    if state_age is not None and state_age > stale_after:
        return 'STALE_STATE: not a current fill verdict'
    if exp > 0 and got == 0:
        if not has_open:
            return ''
        return 'FLAG: zero fills despite qualifying prints'
    if exp and (got / exp) < min_ratio:
        return f'low ratio (<{min_ratio:.0%})'
    return ''


def booked_fills(arm, since):
    n = 0
    p = os.path.join(arm, 'events.jsonl')
    if not os.path.exists(p):
        return 0
    for _lineno, d in pmlib.iter_jsonl(p, strict=True, require_object=True):
        # Match the expected side's clock: print_ts is the trade time.  Using
        # the event wall-clock `ts` counts late-delivered old prints and can
        # produce a nonsensical booked/expected ratio > 1.
        if d.get('ev') == 'fill' and d.get('print_ts', d.get('ts', 0)) >= since:
            n += 1
    return n


def print_eligible(d, since, cutoff):
    """Whether a tape print is old enough to judge against this state.

    The recorder/sweeper can append a print a few seconds before the shadow
    desk's next cycle reads it.  Counting that print as "expected" before the
    desk has had a chance to process it creates a transient false zero-fill
    alarm (observed on B at 19:17 CST: the print was ingested at 19:17:34 and
    the desk filled it at 19:17:39).  Prefer the exact ingest timestamp when
    present, and apply the same lag to the trade clock for legacy rows.
    """
    try:
        ts = float(d.get('ts') or 0)
    except (TypeError, ValueError):
        return False
    if ts < float(since) or ts > float(cutoff):
        return False
    if d.get('ingest_ts') is not None:
        try:
            if float(d['ingest_ts']) > float(cutoff):
                return False
        except (TypeError, ValueError):
            return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--window', type=float, default=7200)
    ap.add_argument('--min-ratio', type=float, default=0.05)
    ap.add_argument('--stale-after', type=float, default=600.0,
                    help='suppress fill verdicts when state.json is older than this many seconds')
    ap.add_argument('--lag-grace', type=float, default=300.0,
                    help='ignore prints newer than state_mtime - this many seconds')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    since = int(time.time() - a.window)
    print(f"{'arm':<16}{'prints':>9}{'fills':>8}{'fills/print':>12}"
          f"{'state_age':>11}  status")
    bad = []
    out = {}
    for arm, prints_files in ARMS.items():
        if not os.path.exists(os.path.join(arm, 'state.json')):
            continue
        state_path = os.path.join(arm, 'state.json')
        st = pmlib.load_json_strict(state_path)
        if not isinstance(st, dict) or not isinstance(st.get('intervals') or [], list):
            raise ValueError(f'{state_path}: invalid state structure')
        state_mtime = os.path.getmtime(state_path)
        state_age = max(0.0, time.time() - state_mtime)
        expected_until = state_mtime - float(a.lag_grace)
        intervals = [iv for iv in st.get('intervals', [])
                     if iv.get('t0') and (iv.get('t1') is None or iv['t1'] >= since)]
        prints = []
        for pf in prints_files:
            if not os.path.exists(pf):
                continue
            for _lineno, d in pmlib.iter_jsonl(pf, strict=True,
                                               require_object=True):
                if print_eligible(d, since, expected_until):
                    prints.append(d)
        exp = count_expected(intervals, prints, build_amap(arm))
        got = booked_fills(arm, since)
        ratio = (got / exp) if exp else float('nan')
        has_open = any(iv.get('t1') is None for iv in st.get('intervals', []))
        flag = classify(exp, got, a.min_ratio, has_open, state_age,
                        a.stale_after)
        if flag and not flag.startswith('STALE_STATE:'):
            bad.append(arm)
        note = flag or ('ok' if has_open or got else 'idle')
        print(f"{arm:<16}{exp:>9}{got:>8}{(f'{ratio:.2f}' if exp else '-'):>12}"
              f"{state_age:>10.0f}s  {note}")
        out[arm] = dict(expected=exp, booked=got,
                        ratio=(None if not exp else round(ratio, 3)),
                        state_age_s=round(state_age, 1), flag=flag or None)
    print(f"\nwindow {a.window/3600:.1f}h; flagged: {bad if bad else 'none'}")
    print("fills/print > 1 is normal (one print can sweep multiple intervals).")
    if a.json:
        json.dump(dict(ts=int(time.time()), window=a.window, arms=out),
                  open(a.json, 'w'), indent=1)
        print(f"-> {a.json}")


if __name__ == '__main__':
    main()
