#!/usr/bin/env python3
"""Forward gate for NO-only carry arms.

Pair-making gates require a 40% pair rate, which does not apply to a carry
strategy.  This gate instead requires, after a long enough forward sample:

  realized > 0 ; eq_mkt > 0 ; realized-cash maxDD < 25% of cap ;
  settlement coverage of mature due positions >= 95%.

The formal drawdown gate uses only booked cash events (merge, settle and
flatten).  It never uses an open-position mark.  The mark-to-market curves are
still printed as diagnostics for liquidation/staleness risk, but they cannot
change the PASS/FAIL verdict.

The settlement-coverage term is deliberately strict: a carry arm can look
profitable on realized merges/settles while holding a large unresolved book.
Use --min-age 120 for the long-horizon verdict.

``--settle-lag-hours`` exists because a market that ended minutes ago is not
evidence of a stuck settlement.  With a non-zero lag, positions whose endDate
is newer than ``now - lag`` are reported as future_open and excluded from the
coverage denominator.  The edge, fills, equity and drawdown gates are
unchanged; the lag only removes the mechanical UMA/CLOB settlement delay from
the coverage test.  Default 0 keeps every historical caller unchanged.

Run: python3 scripts/carry_gate.py
"""
import argparse
import collections
import datetime as dt
import json
import math
import os
import re

import pmlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

DEFAULT_DIRS = [
    'data/shadow_h8tier_8090_9095',
    'data/shadow_h8l3f100_8095',
    'data/shadow_h8l3f50_8095',
    'data/shadow_h8l3n_8095',
    'data/shadow_h8l3n_7595',
    'data/shadow_h8l3_7595',
    'data/shadow_h8l3_7595h',
    'data/shadow_h8l3_8095',
    'data/shadow_h8l5_7595',
]


EVENT_RE = re.compile(r'^(.*?-on-[a-z]+-\d+-\d{4})')


def epoch_iso(iso):
    try:
        return dt.datetime.strptime(iso, '%Y-%m-%dT%H:%M:%SZ').replace(
            tzinfo=dt.timezone.utc).timestamp()
    except Exception:
        return None


def load_events(state_dir):
    path = os.path.join(state_dir, 'events.jsonl')
    if not os.path.exists(path):
        return []
    return [row for _lineno, row in pmlib.iter_jsonl(
        path, strict=True, require_object=True)]


def event_epoch(e):
    """Timestamp used for a --since cut: fill print time, else booking time."""
    if e.get('ev') == 'fill' and e.get('print_ts') is not None:
        try:
            return float(e['print_ts'])
        except Exception:
            return 0.0
    try:
        return float(e.get('ts') or 0)
    except Exception:
        return 0.0


MAX_GATE_AGE_S = 300.0


def gate_freshness(state_dir, st, now=None, max_age_s=MAX_GATE_AGE_S):
    """Return whether the paper arm has a recent state/heartbeat.

    ``last_cycle_ts`` is the authoritative cycle clock when present.  Legacy
    arms did not write that field, so the heartbeat mtime is a compatible
    fallback.  A missing clock is stale rather than silently fresh: otherwise
    an old state file with good-looking metrics can earn a terminal verdict
    long after the process stopped.
    """
    if now is None:
        now = dt.datetime.now(dt.timezone.utc).timestamp()
    now = float(now)
    candidates = []
    try:
        state_ts = float(st.get('last_cycle_ts'))
    except (TypeError, ValueError, OverflowError):
        state_ts = None
    if state_ts is not None and math.isfinite(state_ts) and state_ts > 0:
        candidates.append(('state', state_ts))
    try:
        heartbeat_ts = os.path.getmtime(os.path.join(state_dir, 'heartbeat.txt'))
    except OSError:
        heartbeat_ts = None
    if (heartbeat_ts is not None and math.isfinite(heartbeat_ts)
            and heartbeat_ts > 0):
        candidates.append(('heartbeat', heartbeat_ts))
    if not candidates:
        return dict(fresh=False, fresh_age_s=None, fresh_source=None)
    source, latest = max(candidates, key=lambda item: item[1])
    age_s = now - latest
    # A future timestamp is not evidence of a live arm; fail closed rather
    # than allowing a bad clock or hand-edited state to remain fresh forever.
    fresh = 0.0 <= age_s <= float(max_age_s)
    return dict(fresh=fresh, fresh_age_s=age_s, fresh_source=source)


def freshness_wait(d):
    """Format a non-terminal freshness wait, preserving old PASS semantics."""
    age = d.get('fresh_age_s')
    try:
        return f'WAIT (stale {float(age):.0f}s)'
    except (TypeError, ValueError, OverflowError):
        return 'WAIT (stale)'


def events_since(events, since):
    return [e for e in events if event_epoch(e) >= float(since)]


def events_until(events, until):
    """Keep events strictly before a fixed research cutoff."""
    cutoff = float(until)
    out = []
    for event in events:
        ts = event_epoch(event)
        if not math.isfinite(ts) or ts <= 0:
            raise ValueError('event has an invalid timestamp')
        if ts < cutoff:
            out.append(event)
    return out


def event_key(slug):
    """City-date key for a weather slug, dropping the bucket suffix."""
    m = EVENT_RE.match(slug or '')
    return m.group(1) if m else (slug or '?')


def condition_meta(st):
    """conditionId -> {end, event} from state, without re-reading the tape.

    `_books_last` carries the slug for currently quoted conditions; positions
    carry an end timestamp frozen at fill time.  Both are already in state.json,
    so this stays cheap enough to run on every gate invocation.
    """
    out = {}
    for cond, b in (st.get('_books_last') or {}).items():
        if (isinstance(b, dict) and b.get('empty') is not True
                and b.get('slug')):
            out[cond] = dict(event=event_key(b['slug']))
    for cond, p in (st.get('positions') or {}).items():
        if not isinstance(p, dict):
            continue
        x = out.setdefault(cond, {})
        if p.get('end'):
            x['end'] = p['end']
        if p.get('slug'):
            x['event'] = event_key(p['slug'])
    for cond, end in (st.get('_end') or {}).items():
        if end:
            out.setdefault(cond, {})['end'] = end
    return out


def inventory_at(events, cutoff, booking_time=False):
    """Reconstruct open shares/cost immediately before ``cutoff``.

    A fill printed before a ``--since`` window can still pair with a fill inside
    it.  The gate must carry that cost into the unit-edge denominator instead of
    treating the later fill as an independent purchase.

    ``booking_time=True`` is for gates whose cutoff is defined on when a result
    was booked, not when the source print was observed.  The legacy default
    preserves print-time inventory reconstruction for historical research.
    """
    inv = {}

    def ts_of(e):
        raw = (e.get('print_ts') if not booking_time and e.get('ev') == 'fill'
               and e.get('print_ts') is not None else e.get('ts'))
        try:
            return float(raw or 0.0)
        except (TypeError, ValueError, OverflowError):
            return 0.0

    ordered = sorted(enumerate(events),
                     key=lambda item: (ts_of(item[1]), item[0]))
    for _idx, e in ordered:
        if ts_of(e) >= float(cutoff):
            continue
        cond, typ = e.get('cond'), e.get('ev')
        if not cond or typ not in ('fill', 'complete', 'complete_naked',
                                   'flatten', 'flatten_naked', 'settle',
                                   'merge'):
            continue
        if typ == 'settle':
            try:
                y = float(e.get('yes') or 0.0)
                n = float(e.get('no') or 0.0)
                payout = float(e.get('payout') or 0.0)
            except (TypeError, ValueError, OverflowError):
                continue
            if y > 1e-9 and n > 1e-9:
                tol = max(1e-3, 0.01 * max(y, n, 1.0))
                matches_yes = abs(payout - y) <= tol
                matches_no = abs(payout - n) <= tol
                if matches_yes == matches_no:
                    continue
            inv.pop(cond, None)
            continue
        pos = inv.setdefault(cond, dict(yes=0.0, no=0.0,
                                        yes_cost=0.0, no_cost=0.0))
        if typ == 'fill' or typ in ('complete', 'complete_naked'):
            leg = e.get('leg')
            if leg not in ('yes', 'no'):
                continue
            try:
                qty = max(0.0, float(e.get('size') or 0.0))
                px = float(e.get('price') or 0.0)
            except (TypeError, ValueError, OverflowError):
                continue
            if not (math.isfinite(qty) and math.isfinite(px)
                    and qty > 0 and 0 <= px <= 1):
                continue
            pos[leg] += qty
            pos[leg + '_cost'] += qty * px
        elif typ in ('flatten', 'flatten_naked'):
            leg = e.get('leg')
            if leg not in ('yes', 'no'):
                continue
            try:
                qty = min(max(0.0, float(e.get('size') or 0.0)),
                          max(0.0, pos[leg]))
                avg = float(e.get('avg') or 0.0)
            except (TypeError, ValueError, OverflowError):
                continue
            if qty <= 1e-9:
                continue
            if avg <= 0 and pos[leg] > 1e-9:
                avg = pos[leg + '_cost'] / pos[leg]
            pos[leg] -= qty
            pos[leg + '_cost'] -= avg * qty
            if pos[leg] <= 1e-9:
                pos[leg] = 0.0
                pos[leg + '_cost'] = 0.0
        elif typ == 'merge':
            matched = min(pos['yes'], pos['no'])
            if matched > 1e-9:
                ya = pos['yes_cost'] / pos['yes'] if pos['yes'] else 0.0
                na = pos['no_cost'] / pos['no'] if pos['no'] else 0.0
                pos['yes'] -= matched
                pos['no'] -= matched
                pos['yes_cost'] -= ya * matched
                pos['no_cost'] -= na * matched
    return {c: p for c, p in inv.items()
            if p['yes'] > 1e-9 or p['no'] > 1e-9}


def daily_and_cohort_stats(events, st):
    """Split realized cash into booking-day and expiry-cohort buckets.

    A fill is a buy on its print day.  MERGE and SETTLE are realized cash on
    their booking day, and are also attributed back to the market's end date so
    one settlement cluster cannot make a 5-day sample look like five good days.
    Event concentration is by city-date slug when state has one.
    """
    meta = condition_meta(st)
    def blank():
        return dict(fills=0, buy=0.0, shares=0.0, merge=0.0, settle=0.0,
                    flatten=0.0, n_real=0)

    days = collections.defaultdict(blank)
    cohorts = collections.defaultdict(blank)
    evs = collections.defaultdict(blank)
    for e in events:
        typ = e.get('ev')
        cond = e.get('cond')
        if typ not in ('fill', 'merge', 'settle', 'flatten'):
            continue
        try:
            ts = float(e.get('print_ts') if typ == 'fill' and e.get('print_ts')
                       is not None else e.get('ts'))
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f'{typ} event has a non-numeric timestamp')
        if not math.isfinite(ts) or ts <= 0:
            raise ValueError(f'{typ} event has an invalid timestamp')
        day = (dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime('%Y-%m-%d')
               if ts > 0 else '?')
        m = meta.get(cond) or {}
        cohort = (m.get('end') or '')[:10] or '?'
        event = m.get('event') or '?'
        d = days[day]
        c = cohorts[cohort]
        v = evs[event]
        if typ == 'fill':
            try:
                sz = float(e.get('size') or 0)
                px = float(e.get('price') or 0)
            except (TypeError, ValueError, OverflowError):
                raise ValueError('fill event has a non-numeric size/price')
            if not (math.isfinite(sz) and sz >= 0 and math.isfinite(px)
                    and 0 <= px <= 1):
                raise ValueError('fill event has an invalid size/price')
            for x in (d, c, v):
                x['fills'] += 1
                x['shares'] += sz
                x['buy'] += sz * px
        else:
            try:
                gain = float(e.get('gain') if typ == 'merge' else e.get('pnl') or 0)
            except (TypeError, ValueError, OverflowError):
                raise ValueError(f'{typ} event has a non-numeric cash value')
            if not math.isfinite(gain):
                raise ValueError(f'{typ} event has a non-finite cash value')
            d[typ] += gain
            c[typ] += gain
            v[typ] += gain
            for x in (d, c, v):
                x['n_real'] += 1

    def realized(x):
        return x['merge'] + x['settle'] + x['flatten']

    def summarize(bucket):
        vals = list(bucket.values())
        for x in vals:
            x['realized'] = realized(x)
            x['unit_c'] = (x['realized'] / x['shares'] * 100.0
                           if x['shares'] > 1e-9 else 0.0)
        return vals

    day_rows = summarize(days)
    cohort_rows = summarize(cohorts)
    event_rows = summarize(evs)
    active_days = [x for x in day_rows
                   if x['fills'] > 0 or abs(x['realized']) > 1e-9]
    realized_days = [x for x in day_rows if x['n_real'] > 0]
    realized_cohorts = [x for x in cohort_rows if x['n_real'] > 0]
    realized_events = [x for x in event_rows if x['n_real'] > 0]
    pos_days = sum(x['realized'] > 0 for x in realized_days)
    pos_cohorts = sum(x['realized'] > 0 for x in realized_cohorts)
    pos_events = sum(x['realized'] > 0 for x in realized_events)
    event_realized = [x['realized'] for x in realized_events]
    net_event_profit = sum(event_realized)
    profits = [value for value in event_realized if value > 0]
    # Concentration must use net realized profit, not only winning events.
    # Otherwise losing events enlarge the apparent denominator and allow an
    # over-concentrated book to pass.
    top_event_share = (max(profits) / net_event_profit
                       if profits and net_event_profit > 1e-9 else 0.0)
    return dict(
        active_days=len(active_days), realized_days=len(realized_days),
        pos_days=pos_days,
        pos_day_frac=(pos_days / len(realized_days) if realized_days else 0.0),
        worst_day=min((x['realized'] for x in realized_days), default=0.0),
        best_day=max((x['realized'] for x in realized_days), default=0.0),
        cohorts=len(cohort_rows), realized_cohorts=len(realized_cohorts),
        pos_cohorts=pos_cohorts,
        pos_cohort_frac=(pos_cohorts / len(realized_cohorts)
                         if realized_cohorts else 0.0),
        worst_cohort=min((x['realized'] for x in realized_cohorts), default=0.0),
        best_cohort=max((x['realized'] for x in realized_cohorts), default=0.0),
        events=len(event_rows), realized_events=len(realized_events),
        pos_events=pos_events,
        pos_event_frac=(pos_events / len(realized_events)
                        if realized_events else 0.0),
        worst_event=min((x['realized'] for x in realized_events), default=0.0),
        best_event=max((x['realized'] for x in realized_events), default=0.0),
        top_event_profit_share=top_event_share,
    )


def settle_coverage(positions, events, now=None, grace=3600,
                    settle_lag_hours=0.0):
    """Realized vs still-due settlement cost, excluding not-yet-mature markets.

    A position is coverage-eligible only after ``end + grace + lag``.  This
    prevents normal UMA/CLOB resolution delay from being counted as a failed
    settlement.  Missing end dates remain due (fail closed).
    """
    now = now or dt.datetime.now(dt.timezone.utc).timestamp()
    try:
        now = float(now)
        grace = float(grace)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('now/grace must be numeric')
    if not math.isfinite(now) or not math.isfinite(grace) or grace < 0:
        raise ValueError('now/grace must be finite and grace >= 0')
    try:
        lag = float(settle_lag_hours)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('settle_lag_hours must be numeric')
    if not math.isfinite(lag) or lag < 0:
        raise ValueError('settle_lag_hours must be finite and >= 0')
    cutoff = float(now) - lag * 3600.0
    settled_cost = 0.0
    seen = set()
    for e in events:
        if e.get('ev') != 'settle':
            continue
        try:
            ts = float(e.get('ts')) if e.get('ts') is not None else None
            payout = float(e.get('payout') or 0.0)
            pnl = float(e.get('pnl') or 0.0)
            yes_qty = float(e.get('yes') or 0.0)
            no_qty = float(e.get('no') or 0.0)
        except (TypeError, ValueError, OverflowError):
            raise ValueError('settle event has a non-numeric payout/pnl')
        if not math.isfinite(payout) or not math.isfinite(pnl):
            raise ValueError('settle event has a non-finite payout/pnl')
        if ts is not None and (not math.isfinite(ts) or ts <= 0):
            raise ValueError('settle event has an invalid timestamp')
        # A settle booked after the measurement time cannot make coverage
        # complete yet.  Events without a timestamp are legacy rows and remain
        # countable.
        if ts is not None and ts > now + 1e-9:
            continue
        key = (e.get('cond'), ts, round(payout, 6), round(pnl, 6),
               round(yes_qty, 6), round(no_qty, 6))
        if key in seen:
            continue
        seen.add(key)
        settled_cost += max(0.0, payout - pnl)
    due_open = future_open = 0.0
    for p in positions.values():
        if (float(p.get('yes') or 0) <= 1e-9 and
                float(p.get('no') or 0) <= 1e-9):
            continue
        cost = float(p.get('yes_cost') or 0) + float(p.get('no_cost') or 0)
        end = epoch_iso(p.get('end'))
        if end is None or end + grace <= cutoff:
            due_open += cost
        else:
            future_open += cost
    denom = settled_cost + due_open
    return dict(settled_cost=settled_cost, due_open_cost=due_open,
                future_open_cost=future_open,
                coverage=(settled_cost / denom if denom > 1e-9 else 1.0))


def equity_curve_from_log(lines):
    out = []
    for line in lines:
        m = re.search(r'\beq_mkt\s+(-?\d+(?:\.\d+)?)', line)
        if m:
            out.append(float(m.group(1)))
    return out


def equity_last_mid_curve_from_log(lines):
    out = []
    for line in lines:
        m = re.search(r'\beq_last_mid\s+(-?\d+(?:\.\d+)?)', line)
        if m:
            out.append(float(m.group(1)))
    return out


def equity_cost_curve_from_log(lines):
    out = []
    for line in lines:
        m = re.search(r'\beq_cost\s+(-?\d+(?:\.\d+)?)', line)
        if m:
            out.append(float(m.group(1)))
    return out


def book_coverage_curve_from_log(lines):
    out = []
    for line in lines:
        m = re.search(r'\bbook_cov\s+(-?\d+(?:\.\d+)?)', line)
        if m:
            out.append(float(m.group(1)))
    return out


def inventory_curve_from_log(lines):
    out = []
    for line in lines:
        m = re.search(r'\binv_sz\s+(-?\d+(?:\.\d+)?)', line)
        if m:
            out.append(float(m.group(1)))
    return out


def configured_cap_from_log(lines):
    for line in lines:
        m = re.search(r'max_exposure\s*=\s*\$?(-?\d+(?:\.\d+)?)', line)
        if m:
            return float(m.group(1))
    return None


def max_drawdown_curve(values):
    """Peak-to-trough drawdown from a zero starting balance.

    Starting at zero matters: a monotonic first loss is a real drawdown and
    must not disappear because the first observed point becomes the peak.
    """
    peak, dd = 0.0, 0.0
    for v in values:
        peak = max(peak, v)
        dd = max(dd, peak - v)
    return dd


CASH_EVENT_FIELDS = {'merge': 'gain', 'settle': 'pnl', 'flatten': 'pnl'}


def cash_curve_from_events(events, settlement_only=False):
    """Return cumulative booked-cash P&L points, grouped by timestamp.

    ``merge`` and ``flatten`` are realized cash too, but they are not final
    settlement.  ``settlement_only`` excludes both for the stricter diagnostic.
    No mark-to-market value is read here.
    """
    by_ts = collections.defaultdict(float)
    n_events = 0
    for event in events:
        typ = event.get('ev')
        if typ not in CASH_EVENT_FIELDS:
            continue
        if settlement_only and typ != 'settle':
            continue
        try:
            ts = float(event.get('ts'))
            value = float(event.get(CASH_EVENT_FIELDS[typ]) or 0.0)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f'{typ} event has a non-numeric cash value/timestamp')
        if not math.isfinite(ts) or ts <= 0 or not math.isfinite(value):
            raise ValueError(f'{typ} event has an invalid cash value/timestamp')
        by_ts[ts] += value
        n_events += 1
    cum = 0.0
    points = [(0.0, 0.0)]
    for ts in sorted(by_ts):
        cum += by_ts[ts]
        points.append((ts, cum))
    return points, n_events


def cash_drawdown_stats(events, settlement_only=False):
    """Realized-cash peak-to-trough statistics, with no open-position marks."""
    points, n_events = cash_curve_from_events(
        events, settlement_only=settlement_only)
    peak = maxdd = 0.0
    min_cum = 0.0
    peak_ts = trough_ts = None
    for ts, value in points:
        if value > peak:
            peak, peak_ts = value, ts
        if peak - value > maxdd:
            maxdd, trough_ts = peak - value, ts
        min_cum = min(min_cum, value)
    return dict(peak=peak, min=min_cum, maxdd=maxdd,
                loss_from_start=max(0.0, -min_cum),
                peak_ts=peak_ts, trough_ts=trough_ts,
                events=n_events)


def _finite_metrics(d, keys):
    for key in keys:
        if key not in d:
            return False
        try:
            value = float(d[key])
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(value):
            return False
    return True


def carry_verdict(d, min_age=120.0, maxdd_frac=0.25, min_cov=0.95,
                  min_unit_c=0.0, min_fills=0, min_buy=0.0):
    if not _finite_metrics(d, ('age', 'realized', 'equity', 'maxdd', 'cap',
                               'coverage', 'unit_c', 'fills', 'buy')):
        return 'FAIL:data'
    if not d.get('fresh', True):
        return freshness_wait(d)
    if d['age'] < min_age:
        return f"WAIT ({d['age']:.1f}h)"
    failed = []
    if d.get('fills', 0) < min_fills:
        failed.append('fills')
    if d.get('buy', 0.0) < min_buy:
        failed.append('buy')
    if d['realized'] <= 0:
        failed.append('real')
    if d['equity'] <= 0:
        failed.append('eq')
    if d['maxdd'] >= d['cap'] * maxdd_frac:
        failed.append('dd')
    if d['coverage'] < min_cov:
        failed.append('cov')
    if float(d.get('unit_c') or 0.0) < min_unit_c:
        failed.append('unit')
    return 'PASS' if not failed else 'FAIL:' + ''.join(failed)


def resolve_min_unit_c(value, min_fills=0, min_buy=0.0):
    """Reject a survival gate that forgot to specify its unit-edge floor.

    A fills/notional survival gate with ``--min-unit-c`` left at its old
    implicit default of zero can PASS a barely profitable arm.  Diagnostic
    calls without fills/buy gates may still omit it and default to 0.
    """
    if value is not None:
        return float(value)
    if min_fills > 0 or min_buy > 0:
        raise ValueError('--min-unit-c is required when --min-fills or '
                         '--min-buy is set; use 3.83 for the 120h gate')
    return 0.0


def longterm_verdict(d, days=30.0, min_unit_c=4.0, maxdd_frac=0.25,
                     min_cov=0.95, min_cohort_frac=0.55,
                     max_top_event=0.25):
    """Pre-registered 30-day confirmation gate (not the 120h survival gate)."""
    if not _finite_metrics(d, ('age', 'realized', 'equity', 'maxdd', 'cap',
                               'coverage', 'unit_c', 'realized_cohorts',
                               'pos_cohort_frac', 'top_event_profit_share')):
        return 'FAIL:data'
    if not d.get('fresh', True):
        return freshness_wait(d).replace('WAIT', 'LT_WAIT', 1)
    if d['age'] < days * 24.0:
        return f"LT_WAIT ({d['age'] / 24.0:.1f}/{days:.0f}d)"
    failed = []
    if d.get('realized', 0.0) <= 0:
        failed.append('real')
    if d.get('equity', 0.0) <= 0:
        failed.append('eq')
    if d.get('maxdd', 0.0) >= d.get('cap', 0.0) * maxdd_frac:
        failed.append('dd')
    if d.get('coverage', 0.0) < min_cov:
        failed.append('cov')
    if float(d.get('unit_c') or 0.0) < min_unit_c:
        failed.append('unit')
    if d.get('realized_cohorts', 0) < max(10, int(days * 0.5)):
        failed.append('cohorts')
    if d.get('pos_cohort_frac', 0.0) < min_cohort_frac:
        failed.append('poscohort')
    if d.get('top_event_profit_share', 1.0) > max_top_event:
        failed.append('event')
    return 'PASS' if not failed else 'FAIL:' + ''.join(failed)


def audit(state_dir, now=None, cap=None, since=None, settle_lag_hours=0.0,
          maxdd_basis='auto', reconstruct_mid=False,
          tape='data/tape/books.jsonl', until=None):
    if now is None:
        now = dt.datetime.now(dt.timezone.utc).timestamp()
    else:
        now = float(now)
    state_path = os.path.join(state_dir, 'state.json')
    if not os.path.exists(state_path):
        return None
    st = pmlib.load_json_strict(state_path)
    if not isinstance(st, dict):
        raise ValueError(f'{state_path}: state is not an object')
    ev_all = load_events(state_dir)
    if until is not None:
        ev_all = events_until(ev_all, until)
    ev = events_since(ev_all, since) if since is not None else ev_all
    fills = [e for e in ev if e.get('ev') == 'fill']
    buy = sum(float(e.get('size') or 0) * float(e.get('price') or 0)
              for e in fills)
    buy_sh = sum(float(e.get('size') or 0) for e in fills)
    age = ((now - float(since)) / 3600.0 if since is not None else
           (now - float(st.get('started') or now)) / 3600.0)
    tag = os.path.basename(state_dir)
    if tag.startswith('shadow_'):
        tag = tag[len('shadow_'):]
    log_path = 'logs_shadow_' + tag + '.txt'
    lines = []
    if os.path.exists(log_path):
        lines = open(log_path, errors='ignore').readlines()
    flat_curve = equity_curve_from_log(lines)
    last_curve = equity_last_mid_curve_from_log(lines)
    cost_curve = equity_cost_curve_from_log(lines)
    cov_curve = book_coverage_curve_from_log(lines)
    reconstructed = None
    if maxdd_basis == 'auto':
        basis = ('last_mid' if last_curve
                 and len(last_curve) == len(flat_curve) else 'flat')
    elif maxdd_basis in ('flat', 'last_mid', 'cost'):
        basis = maxdd_basis
    else:
        raise ValueError(f'unknown maxdd basis: {maxdd_basis!r}')
    chosen = {'flat': flat_curve, 'last_mid': last_curve,
              'cost': cost_curve}[basis]
    if len(chosen) != len(flat_curve):
        raise ValueError(f'{log_path}: {basis} curve length differs from eq_mkt')
    if basis == 'flat' and reconstruct_mid:
        try:
            import equity_curve
            reconstructed = equity_curve.summary(
                state_dir, tape=tape, max_stale=300)
            basis = 'last_mid_reconstructed'
            chosen = []
        except Exception as exc:
            reconstructed = dict(error=f'{type(exc).__name__}: {exc}')
            basis = 'flat_reconstruct_failed'
    mark_maxdd = (float(reconstructed['dd_max'])
                  if reconstructed and 'dd_max' in reconstructed
                  else max_drawdown_curve(chosen))
    log_cap = configured_cap_from_log(lines)
    effective_cap = float(cap if cap is not None else (log_cap or 8000.0))
    positions = st.get('positions') or {}
    # Coverage is a property of the whole book, not just the post-since slice:
    # a prior settle must still count as settled when judging coverage.
    cov = settle_coverage(positions, ev_all, now=now,
                          settle_lag_hours=settle_lag_hours)
    stats = daily_and_cohort_stats(ev, st)
    if since is not None:
        realized = sum(float(e.get('gain') if e.get('ev') == 'merge'
                             else e.get('pnl') or 0)
                       for e in ev if e.get('ev') in ('merge', 'settle', 'flatten'))
    else:
        realized = float(st.get('realized') or 0)
    opening = inventory_at(ev_all, since) if since is not None else {}
    opening_shares = sum(float(p.get('yes') or 0.0) + float(p.get('no') or 0.0)
                         for p in opening.values())
    opening_cost = sum(float(p.get('yes_cost') or 0.0) +
                       float(p.get('no_cost') or 0.0)
                       for p in opening.values())
    cash_stats = cash_drawdown_stats(ev)
    settlement_stats = cash_drawdown_stats(ev, settlement_only=True)
    open_cost = sum(float(p.get('yes_cost') or 0) +
                    float(p.get('no_cost') or 0)
                    for p in positions.values())
    equity_flat = float(st.get('eq_mkt') or 0)
    equity_last_mid = equity_flat
    if reconstructed and reconstructed.get('last'):
        equity_last_mid = float(
            reconstructed['last'].get('equity_mid', equity_last_mid))
    equity_value = (equity_last_mid
                    if reconstructed and reconstructed.get('last')
                    else equity_flat)
    freshness = gate_freshness(state_dir, st, now=now)
    return dict(name=os.path.basename(state_dir), age=age, fills=len(fills),
                buy=buy, buy_sh=buy_sh, realized=realized,
                **freshness,
                edge_pct=(realized / (buy + opening_cost) * 100.0
                          if buy + opening_cost > 1e-9 else 0.0),
                opening_shares=opening_shares,
                opening_cost=opening_cost,
                unit_c=(realized / (buy_sh + opening_shares) * 100.0
                        if buy_sh + opening_shares > 1e-9 else 0.0),
                equity=equity_value,
                equity_flat=equity_flat,
                equity_last_mid=equity_last_mid,
                open_cost=open_cost, settle_lag_hours=float(settle_lag_hours),
                max_inv=max(inventory_curve_from_log(lines), default=0.0),
                # Formal risk metric: booked cash only.  Mark paths below are
                # diagnostics and must not drive carry_verdict.
                maxdd=cash_stats['maxdd'],
                maxdd_basis='realized_cash',
                maxdd_mark=mark_maxdd,
                maxdd_mark_basis=basis,
                maxdd_realized=cash_stats['maxdd'],
                maxdd_settlement=settlement_stats['maxdd'],
                realized_peak=cash_stats['peak'],
                realized_min=cash_stats['min'],
                realized_loss_from_start=cash_stats['loss_from_start'],
                settlement_peak=settlement_stats['peak'],
                settlement_min=settlement_stats['min'],
                settlement_loss_from_start=settlement_stats['loss_from_start'],
                realized_cash_events=cash_stats['events'],
                settlement_cash_events=settlement_stats['events'],
                cap=effective_cap,
                maxdd_flat=max_drawdown_curve(flat_curve),
                maxdd_last_mid=((float(reconstructed['dd_max'])
                                 if reconstructed and 'dd_max' in reconstructed
                                 else max_drawdown_curve(last_curve))
                                if last_curve or reconstructed else None),
                maxdd_cost=(max_drawdown_curve(cost_curve)
                            if cost_curve else None),
                book_cov_min=(min(cov_curve) if cov_curve else
                              (1.0 - float(reconstructed['last']['stale_frac'])
                               if reconstructed and reconstructed.get('last')
                               else None)),
                maxdd_reconstruct_error=(reconstructed or {}).get('error'),
                **cov, **stats)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dirs', nargs='*', default=DEFAULT_DIRS)
    ap.add_argument('--min-age', type=float, default=120.0)
    ap.add_argument('--cap', type=float, default=None,
                    help='override risk cap; default reads max_exposure from each arm log')
    ap.add_argument('--min-unit-c', type=float, default=None,
                    help='minimum realized cents per bought share (target long-run '
                         'benchmark is 3.22c; use 4.0 for a stretch/surpass claim)')
    ap.add_argument('--min-fills', type=int, default=0,
                    help='minimum number of forward fills before a verdict (default 0; '
                         'use e.g. 200 for a 120h live gate)')
    ap.add_argument('--min-buy', type=float, default=0.0,
                    help='minimum forward buy notional before a verdict (default 0; '
                         'use e.g. 2000 for a 120h live gate)')
    ap.add_argument('--long-term-days', type=float, default=0.0,
                    help='also print the 30-day long-term verdict; 0 disables it')
    ap.add_argument('--since', default=None,
                    help='ISO UTC start; ignore fills/merges/settles before it '
                         'and compute age from it (for post-outage windows)')
    ap.add_argument('--settle-lag-hours', type=float, default=0.0,
                    help='exclude positions whose endDate is newer than '
                         'now-lag from coverage (default 0; B uses 72)')
    ap.add_argument('--maxdd-basis', choices=('auto', 'flat', 'last_mid', 'cost'),
                    default='auto',
                    help='mark-to-market diagnostic series only; the formal '
                         'drawdown gate always uses realized cash')
    ap.add_argument('--reconstruct-mid', action='store_true',
                    help='when logs lack eq_last_mid, rebuild the last-known-'
                         'mid curve from state/events/tape (slow but correct)')
    ap.add_argument('--tape', default='data/tape/books.jsonl',
                    help='book tape used by --reconstruct-mid')
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    since = None
    if a.since:
        since = epoch_iso(a.since)
        if since is None:
            raise SystemExit(f'bad --since {a.since!r}; use YYYY-MM-DDTHH:MM:SSZ')
    try:
        min_unit_c = resolve_min_unit_c(a.min_unit_c, a.min_fills, a.min_buy)
    except ValueError as exc:
        raise SystemExit(str(exc))
    if not math.isfinite(float(a.settle_lag_hours)) or a.settle_lag_hours < 0:
        raise SystemExit('--settle-lag-hours must be finite and >= 0')
    print(f"CARRY GATE min_age={a.min_age:.0f}h min_unit={min_unit_c:.2f}c "
          f"min_fills={a.min_fills} min_buy=${a.min_buy:,.0f} "
          f"settle_cov>=95% settle_lag={a.settle_lag_hours:g}h "
          f"eq>0 realized>0 cashDD<25% "
          f"since={a.since or 'state-start'}")
    print(f"{'arm':24s}{'age_h':>6}{'fills':>7}{'buy$':>9}{'edge%':>7}{'c/sh':>7}"
          f"{'realized':>9}{'eq_mkt':>9}{'maxinv':>8}{'cashDD':>8}"
          f"{'open$':>8} {'cov':>6}  verdict")
    for d in a.dirs:
        s = audit(d, now=now, cap=a.cap, since=since,
                  settle_lag_hours=a.settle_lag_hours,
                  maxdd_basis=a.maxdd_basis,
                  reconstruct_mid=a.reconstruct_mid, tape=a.tape)
        if not s:
            print(f"{d:22s}  no state")
            continue
        v = carry_verdict(s, min_age=a.min_age,
                          min_unit_c=min_unit_c,
                          min_fills=a.min_fills, min_buy=a.min_buy)
        lv = (longterm_verdict(s, days=a.long_term_days,
                               min_unit_c=4.0)
              if a.long_term_days > 0 else None)
        # Keep the full arm identity.  Truncating here made distinct arms that
        # shared a 24-character prefix indistinguishable to downstream gates.
        print(f"{s['name']:24s}{s['age']:>6.1f}{s['fills']:>7d}"
              f"{s['buy']:>9,.0f}{s['edge_pct']:>7.2f}{s['unit_c']:>7.2f}{s['realized']:>9.2f}"
              f"{s['equity']:>9.2f}{s['max_inv']:>8,.0f}{s['maxdd']:>8.2f}"
              f"{s['open_cost']:>8,.0f} {s['coverage']:>6.1%}  {v}"
              f" [dd={s.get('maxdd_basis')}]"
              f"{('  ' + lv) if lv else ''}")
        print(f"  markDD={s.get('maxdd_mark', 0.0):.2f} "
              f"[mark={s.get('maxdd_mark_basis')}] "
              f"settleDD={s.get('maxdd_settlement', 0.0):.2f} "
              f"realizedDD={s.get('maxdd_realized', 0.0):.2f} "
              f"cash_events={s.get('realized_cash_events', 0)} "
              f"settle_events={s.get('settlement_cash_events', 0)}")
        if s.get('maxdd_reconstruct_error'):
            print(f"  WARN maxDD reconstruction: {s['maxdd_reconstruct_error']}")
        print(f"  longterm  days={s['active_days']}/{s['realized_days']} pos={s['pos_days']} "
              f"({s['pos_day_frac']:.0%}) worst=${s['worst_day']:+,.0f} "
              f"best=${s['best_day']:+,.0f}  cohorts={s['cohorts']}/{s['realized_cohorts']} "
              f"pos={s['pos_cohorts']} ({s['pos_cohort_frac']:.0%}) "
              f"worst=${s['worst_cohort']:+,.0f} best=${s['best_cohort']:+,.0f}  "
              f"events={s['events']}/{s['realized_events']} pos={s['pos_events']} "
              f"({s['pos_event_frac']:.0%}) worst=${s['worst_event']:+,.0f} "
              f"best=${s['best_event']:+,.0f} "
              f"top_event_profit={s['top_event_profit_share']:.0%}")


if __name__ == '__main__':
    main()
