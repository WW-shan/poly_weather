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
import os, sys, json, time, argparse, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pmlib
import shadow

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
    'data/shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095': [
        'data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    # Actual live-gate B profile (at-cap low sleeve).  Keep the exact profile
    # state directory here; auditing only its non-at-cap sibling is not enough.
    'data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095': [
        'data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095': [
        'data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095': [
        'data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_combined_q25_low_s20_c67_lowfirst_8095': [
        'data/tape/gt.jsonl', 'data/tape/trades.jsonl'],
    'data/shadow_combined_cap1000_q25_low20_atcap3c_8095': [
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
    """Same sweep/price/queue rule as shadow.process_prints, count-level.

    A print that only consumes the recorded FIFO depth ahead of us is not an
    expected fill.  The old count ignored ``ahead`` and therefore flagged a
    correct zero-fill (B: 9.78 shares against 70 shares ahead) as a dead desk.
    """
    prints = dedupe_prints(prints)
    # Queue-ahead consumption is stateful across prints within one audit, but
    # the caller's retained intervals must stay immutable across repeated
    # audits/tests.
    intervals = [dict(iv) for iv in intervals]
    by = {}
    for iv in intervals:
        by.setdefault((iv['cond'], iv['leg']), []).append(iv)
    n = 0
    # shadow.process_prints first collapses same-wallet/side/asset/second rows
    # into one economic sweep.  Counting raw rows would overstate expected
    # fills for a multi-level taker order.
    for p in shadow.collapse_prints(prints):
        cl = amap.get(p.get('asset'))
        if not cl:
            continue
        cond, leg = cl
        other = 'no' if leg == 'yes' else 'yes'
        if p['side'] == 'SELL':
            cands = sorted(by.get((cond, leg), []),
                           key=lambda iv: -float(iv['price']))
            hit = _consume_expected(cands, p, 'SELL')
        else:
            cands = sorted(by.get((cond, other), []),
                           key=lambda iv: (1.0 - float(iv['price'])))
            hit = _consume_expected(cands, p, 'BUY')
        n += 1 if hit else 0
    return n


def dedupe_prints(prints):
    """Collapse the same economic print read from both tape files.

    The paper desk reads ``gt.jsonl`` and ``trades.jsonl`` and dedups the
    identical raw row before fill replay.  The audit must use the same
    identity; otherwise one trade appears as two levels and can look large
    enough to clear the recorded FIFO depth.
    """
    seen, out = set(), []
    for p in prints:
        key = (p.get('ts'), p.get('cond'), p.get('asset'), p.get('price'),
               p.get('size'), p.get('side'), p.get('wallet'))
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def _consume_expected(intervals, print_row, side):
    """Whether a sweep can reach a live order after consuming queue ahead.

    This is intentionally conservative: if every matching order is protected
    by more ahead volume than the print carries, the print is not expected.
    """
    levels = print_row.get('levels') or []
    if not levels:
        return False
    pmin = min(float(px) for px, _sz in levels)
    pmax = max(float(px) for px, _sz in levels)
    used = 0.0
    eps = 1e-9
    for iv in intervals:
        t0 = float(iv.get('t0') or 0.0)
        t1 = iv.get('t1')
        ts = float(print_row.get('ts') or 0.0)
        if ts < t0 or (t1 is not None and ts >= float(t1)):
            continue
        if side == 'SELL':
            if pmin > float(iv['price']) + eps:
                continue
        else:
            threshold = 1.0 - float(iv['price'])
            if pmax < threshold - eps:
                continue
        left = shadow.sweep_reach(print_row, float(iv['price']), side) - used
        if left <= eps:
            continue
        remaining = iv.get('remaining', iv.get('size'))
        if remaining is None:
            remaining = 1.0
        if float(remaining or 0.0) <= 1e-12:
            continue
        ahead = max(0.0, float(iv.get('ahead') or 0.0))
        if ahead > 0:
            eaten = min(left, ahead)
            iv['ahead'] = ahead - eaten
            left -= eaten
            used += eaten
        if left <= eps:
            break
        take = min(left, float(remaining))
        if take > eps:
            return True
    return False


def interval_coverage(intervals, requested_since, state_mtime, lag_grace):
    """Return the part of the requested window covered by retained intervals.

    ``combined_shadow`` and ``shadow`` prune quote intervals after 7200s.  A
    24h fill audit must not compare a 24h fill count against only the last 2h
    of quote history: that produced the misleading B ``expected=1 /
    booked=123`` result.  The returned end is the state snapshot minus the
    deliberate ingest grace, so late prints are not judged prematurely.
    """
    starts = [float(iv['t0']) for iv in intervals
              if iv.get('t0') is not None]
    if not starts:
        return None, None
    since = max(float(requested_since), min(starts))
    until = float(state_mtime) - float(lag_grace)
    if until < since:
        return None, None
    return since, until


def classify(exp, got, min_ratio, has_open, state_age=None,
             stale_after=600.0, coverage_s=None, warmup_s=900.0):
    """Flag string for one arm.  An arm that is not currently resting any
    quotes (e.g. pinned at its exposure cap) cannot fill by design: its old,
    closed intervals must not be reported as a fill bug. Stale state is also
    not a current fill verdict; process supervision owns that failure class."""
    if state_age is not None and state_age > stale_after:
        return 'STALE_STATE: not a current fill verdict'
    if (exp > 0 and got == 0 and coverage_s is not None
            and float(coverage_s) < float(warmup_s)):
        return (f'WARMUP: insufficient post-restart coverage '
                f'({float(coverage_s):.0f}s < {float(warmup_s):.0f}s)')
    if exp > 0 and got == 0:
        if not has_open:
            return ''
        return 'FLAG: zero fills despite qualifying prints'
    if exp and (got / exp) < min_ratio:
        return f'low ratio (<{min_ratio:.0%})'
    return ''


def audit_warmup_age(st, coverage_s, state_mtime):
    """Seconds since this process generation began, with legacy fallback."""
    try:
        started = float((st or {}).get('generation_started'))
    except (TypeError, ValueError, OverflowError):
        return coverage_s
    if (not math.isfinite(started) or started <= 0
            or not math.isfinite(float(state_mtime))):
        return coverage_s
    return max(0.0, float(state_mtime) - started)


def booked_fills(arm, since, until=None):
    n = 0
    p = os.path.join(arm, 'events.jsonl')
    if not os.path.exists(p):
        return 0
    for _lineno, d in pmlib.iter_jsonl(p, strict=True, require_object=True):
        # Match the expected side's clock: print_ts is the trade time.  Using
        # the event wall-clock `ts` counts late-delivered old prints and can
        # produce a nonsensical booked/expected ratio > 1.
        ts = d.get('print_ts', d.get('ts', 0))
        if (d.get('ev') == 'fill' and ts >= since
                and (until is None or ts <= until)):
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
    ap.add_argument('--warmup', type=float, default=900.0,
                    help='do not issue a zero-fill verdict before this much '
                         'post-restart interval coverage')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    requested_since = int(time.time() - a.window)
    print(f"{'arm':<16}{'prints':>9}{'fills':>8}{'uncovered':>10}"
          f"{'fills/print':>12}"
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
        all_intervals = st.get('intervals', [])
        coverage_since, coverage_until = interval_coverage(
            all_intervals, requested_since, state_mtime, a.lag_grace)
        if coverage_since is None:
            audit_since, audit_until = requested_since, expected_until
            intervals = []
        else:
            audit_since, audit_until = coverage_since, coverage_until
            intervals = [
                iv for iv in all_intervals
                if iv.get('t0') is not None
                and float(iv['t0']) <= audit_until
                and (iv.get('t1') is None or float(iv['t1']) > audit_since)]
        prints = []
        for pf in prints_files:
            if not os.path.exists(pf):
                continue
            for _lineno, d in pmlib.iter_jsonl(pf, strict=True,
                                               require_object=True):
                if print_eligible(d, audit_since, audit_until):
                    prints.append(d)
        exp = count_expected(intervals, prints, build_amap(arm))
        got = booked_fills(arm, audit_since, audit_until)
        requested_got = booked_fills(arm, requested_since, expected_until)
        uncovered = max(0, requested_got - got)
        ratio = (got / exp) if exp else float('nan')
        has_open = any(iv.get('t1') is None for iv in all_intervals)
        coverage_s = (None if coverage_since is None
                      else max(0.0, coverage_until - coverage_since))
        warmup_age = audit_warmup_age(st, coverage_s, state_mtime)
        flag = classify(exp, got, a.min_ratio, has_open, state_age,
                        a.stale_after, coverage_s=warmup_age,
                        warmup_s=a.warmup)
        if flag and not flag.startswith(('STALE_STATE:', 'WARMUP:')):
            bad.append(arm)
        note = flag or ('ok' if has_open or got else 'idle')
        if coverage_since is None:
            note = flag or 'no retained interval coverage'
        print(f"{arm:<16}{exp:>9}{got:>8}{uncovered:>10}"
              f"{(f'{ratio:.2f}' if exp else '-'):>12}"
              f"{state_age:>10.0f}s  {note}")
        out[arm] = dict(expected=exp, booked=got,
                        requested_booked=requested_got,
                        uncovered_booked=uncovered,
                        coverage_start=(None if coverage_since is None
                                        else round(coverage_since, 3)),
                        coverage_end=(None if coverage_until is None
                                      else round(coverage_until, 3)),
                        coverage_s=(None if coverage_since is None
                                    else round(coverage_until - coverage_since, 3)),
                        warmup_age_s=(None if warmup_age is None
                                      else round(warmup_age, 3)),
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
