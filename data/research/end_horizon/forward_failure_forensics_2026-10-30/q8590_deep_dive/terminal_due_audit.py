#!/usr/bin/env python3
"""Read-only due-at-cutoff finalization audit for terminal h12 arms."""
import collections, csv, datetime as dt, glob, json, math, os, re, sys
ROOT = '/Users/ww/Project/poly_weather'
os.chdir(ROOT)
sys.path.insert(0, 'scripts')
import carry_gate as cg

CST = dt.timezone(dt.timedelta(hours=8))
UTC = dt.timezone.utc
CUTOFF_WALL = dt.datetime(2026, 10, 30, 11, 20, tzinfo=CST)
CUTOFF_TS = CUTOFF_WALL.timestamp()
START = json.load(open('data/forward_h12/start.json'))['arms']
CACHE = {str(k).lower(): v for k, v in json.load(open('data/settled_cache.json')).items()}
FORENSIC = json.load(open('/tmp/poly_weather_forensic_output.json'))
EXACT_EQ = {r['arm']: (r.get('exact_120_snapshot') or {}).get('equity')
            for r in FORENSIC.get('failed_arms', [])}

def load_json(p):
    return json.load(open(p, encoding='utf-8'))

def finite(x):
    try:
        return math.isfinite(float(x))
    except Exception:
        return False

def ts_iso(ts):
    return dt.datetime.fromtimestamp(ts, UTC).isoformat().replace('+00:00', 'Z')

def parse_report(path):
    text = open(path, encoding='utf-8').read()
    hdr = next((x for x in text.splitlines() if x.startswith('CARRY GATE')), '')
    mm = re.search(r'min_unit=([\d.]+)c', hdr)
    min_unit = float(mm.group(1)) if mm else 3.83
    mm = re.search(r'since=(\S+)', hdr)
    since = mm.group(1) if mm else None
    row = None
    for line in text.splitlines():
        m = re.match(r'^(shadow_\S+)\s+([\d.]+)\s+(\d+)\s+([\d,]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+([\d,]+)\s+(-?[\d.]+)\s+([\d,]+)\s+([\d.]+)%\s+(\S+)', line)
        if not m:
            continue
        g = m.groups()
        row = dict(name=g[0], age_h=float(g[1]), fills=int(g[2]),
                   buy=float(g[3].replace(',', '')), edge_pct=float(g[4]),
                   unit_c=float(g[5]), realized=float(g[6]), eq_mkt=float(g[7]),
                   maxinv=float(g[8].replace(',', '')), cash_dd=float(g[9]),
                   open_cost=float(g[10].replace(',', '')),
                   coverage=float(g[11]) / 100.0, verdict=g[12])
        break
    if row is None:
        raise ValueError(f'no report row: {path}')
    row.update(min_unit_c=min_unit, since=since, report_path=path)
    m = re.search(r'_(\d{8}T\d{6}Z)\.txt$', os.path.basename(path))
    row['report_utc'] = m.group(1) if m else None
    row['report_ts'] = (dt.datetime.strptime(row['report_utc'], '%Y%m%dT%H%M%SZ')
                        .replace(tzinfo=UTC).timestamp() if row['report_utc'] else None)
    return row

def marker_report(marker):
    lines = [x.strip() for x in open(marker, encoding='utf-8') if x.strip()]
    p = lines[1] if len(lines) > 1 else ''
    if p and not os.path.isabs(p):
        p = os.path.join(ROOT, p)
    return p if p and os.path.exists(p) else None

def event_cash(events):
    out = dict(merge=0.0, settle=0.0, flatten=0.0,
               settle_win=0.0, settle_loss=0.0,
               settle_win_n=0, settle_loss_n=0, realized=0.0)
    for e in events:
        typ = e.get('ev')
        if typ == 'merge':
            v = float(e.get('gain') or 0.0)
            out['merge'] += v
        elif typ == 'settle':
            v = float(e.get('pnl') or 0.0)
            out['settle'] += v
            if v >= 0:
                out['settle_win'] += v
                out['settle_win_n'] += 1
            else:
                out['settle_loss'] += v
                out['settle_loss_n'] += 1
        elif typ == 'flatten':
            v = float(e.get('pnl') or 0.0)
            out['flatten'] += v
    out['realized'] = out['merge'] + out['settle'] + out['flatten']
    return out

def inventory_stats(inv):
    shares = cost = yes = no = 0.0
    for p in (inv or {}).values():
        y = float(p.get('yes') or 0.0)
        n = float(p.get('no') or 0.0)
        shares += y + n
        yes += y
        no += n
        cost += float(p.get('yes_cost') or 0.0) + float(p.get('no_cost') or 0.0)
    return dict(conditions=len(inv or {}), shares=shares, cost=cost, yes=yes, no=no)

def cache_winner(cond):
    w = CACHE.get(str(cond).lower())
    if not isinstance(w, dict):
        return None
    if w.get('yes') is True and w.get('no') is False:
        return 'yes'
    if w.get('no') is True and w.get('yes') is False:
        return 'no'
    return None

def state_winner(st, cond):
    p = (st.get('positions') or {}).get(cond) or {}
    s = p.get('settled')
    if not isinstance(s, dict):
        return None
    if s.get('yes') is True and s.get('no') is False:
        return 'yes'
    if s.get('no') is True and s.get('yes') is False:
        return 'no'
    # Legacy state records only the losing YES flag for a NO winner.
    if s.get('yes') is False and s.get('no') is None:
        return 'no'
    return None

def event_winner(events, cond, cutoff):
    for e in events:
        if e.get('ev') != 'settle' or str(e.get('cond')).lower() != str(cond).lower():
            continue
        if cg.event_epoch(e) <= cutoff:
            continue
        try:
            y = float(e.get('yes') or 0.0)
            n = float(e.get('no') or 0.0)
            payout = float(e.get('payout') or 0.0)
        except Exception:
            continue
        tol = max(1e-5, 0.01 * max(y, n, 1.0))
        if y > 1e-9 and n <= 1e-9:
            if abs(payout - y) <= tol:
                return 'yes'
            if payout <= tol:
                return 'no'
        if n > 1e-9 and y <= 1e-9:
            if abs(payout - n) <= tol:
                return 'no'
            if payout <= tol:
                return 'yes'
        if y > 1e-9 and n > 1e-9:
            my = abs(payout - y) <= tol
            mn = abs(payout - n) <= tol
            if my != mn:
                return 'yes' if my else 'no'
    return None

def winner_for(cond, st, events, cutoff):
    return cache_winner(cond) or state_winner(st, cond) or event_winner(events, cond, cutoff)

def end_map(st):
    out = {}
    for c, p in (st.get('positions') or {}).items():
        if isinstance(p, dict) and p.get('end'):
            out[c] = p['end']
    for c, x in (st.get('_end') or {}).items():
        if x:
            out[c] = x
    return out

def finalize(inv, st, events, cutoff, due_only):
    rows = []
    total = value = cost = 0.0
    unresolved = known_due_cost = unresolved_due_cost = 0.0
    wins = losses = 0.0
    win_n = loss_n = 0
    ends = end_map(st)
    for cond, p in sorted((inv or {}).items()):
        y = float(p.get('yes') or 0.0)
        n = float(p.get('no') or 0.0)
        pc = float(p.get('yes_cost') or 0.0) + float(p.get('no_cost') or 0.0)
        if y + n <= 1e-9:
            continue
        end = cg.epoch_iso(ends.get(cond))
        due = end is None or end + 3600.0 <= cutoff
        w = winner_for(cond, st, events, cutoff)
        row = dict(cond=cond, yes=y, no=n, cost=pc, end=ends.get(cond),
                   due=bool(due), winner=w, payout=None, pnl=None)
        if due_only and not due:
            unresolved += pc
            row['bucket'] = 'future_open'
            rows.append(row)
            continue
        if w is None:
            unresolved += pc
            if due:
                unresolved_due_cost += pc
            row['bucket'] = 'unresolved'
            rows.append(row)
            continue
        payout = y if w == 'yes' else n
        pnl = payout - pc
        total += pnl
        value += payout
        cost += pc
        if due:
            known_due_cost += pc
        if pnl >= 0:
            wins += pnl
            win_n += 1
        else:
            losses += pnl
            loss_n += 1
        row.update(payout=payout, pnl=pnl, bucket='settled_known')
        rows.append(row)
    return dict(pnl=total, value=value, cost=cost, unresolved_cost=unresolved,
                unresolved_due_cost=unresolved_due_cost,
                known_due_cost=known_due_cost, wins=wins, losses=losses,
                win_conditions=win_n, loss_conditions=loss_n, rows=rows)

def settle_cost_before(events, cutoff):
    seen = set()
    total = 0.0
    for e in events:
        if e.get('ev') != 'settle':
            continue
        ts = cg.event_epoch(e)
        if ts > cutoff + 1e-9:
            continue
        try:
            payout = float(e.get('payout') or 0.0)
            pnl = float(e.get('pnl') or 0.0)
            y = float(e.get('yes') or 0.0)
            n = float(e.get('no') or 0.0)
        except Exception:
            continue
        key = (e.get('cond'), ts, round(payout, 6), round(pnl, 6),
               round(y, 6), round(n, 6))
        if key in seen:
            continue
        seen.add(key)
        total += max(0.0, payout - pnl)
    return total

def cash_dd(events, extra_rows, cutoff):
    by_ts = collections.defaultdict(float)
    for e in events:
        typ = e.get('ev')
        if typ not in ('merge', 'settle', 'flatten'):
            continue
        try:
            ts = float(e.get('ts'))
            val = float(e.get('gain') if typ == 'merge' else e.get('pnl') or 0.0)
        except Exception:
            continue
        by_ts[ts] += val
    for r in extra_rows:
        if r.get('pnl') is not None:
            by_ts[float(cutoff)] += float(r['pnl'])
    cum = 0.0
    peak = dd = 0.0
    points = [(0.0, 0.0)]
    for ts in sorted(by_ts):
        cum += by_ts[ts]
        points.append((ts, cum))
    for _ts, val in points:
        peak = max(peak, val)
        dd = max(dd, peak - val)
    return dict(maxdd=dd, min=min(v for _, v in points), events=len(by_ts))

def parse_log_eq(arm, cutoff):
    tag = arm[7:] if arm.startswith('shadow_') else arm
    p = f'logs_shadow_{tag}.txt'
    if not os.path.exists(p):
        return None, None
    rows = []
    for line in open(p, errors='ignore'):
        m = re.match(r'^\[(\d\d):(\d\d):(\d\d)\] cycle (\d+):.*\beq_mkt\s+(-?\d+(?:\.\d+)?)', line)
        if m:
            rows.append((int(m.group(1))*3600 + int(m.group(2))*60 + int(m.group(3)),
                         int(m.group(4)), float(m.group(5)), line.strip()))
    if not rows:
        return None, None
    mdate = dt.datetime.fromtimestamp(os.path.getmtime(p), CST).date()
    dates = [None] * len(rows)
    dates[-1] = mdate
    for i in range(len(rows)-1, 0, -1):
        dates[i-1] = dates[i] - (dt.timedelta(days=1) if rows[i-1][0] > rows[i][0] else dt.timedelta())
    best = None
    for r, d in zip(rows, dates):
        ts = dt.datetime.combine(d, dt.time(), CST).timestamp() + r[0]
        if ts <= cutoff and (best is None or ts > best[0]):
            best = (ts, r[2], r[3])
    return (best[1], best[2]) if best else (None, None)

def flags_for(realized, equity, unit, coverage, cash_dd, cap, fills, buy, min_unit):
    f = []
    if realized <= 0: f.append('real')
    if equity <= 0: f.append('eq')
    if cash_dd >= cap * 0.25: f.append('dd')
    if coverage < 0.95: f.append('cov')
    if unit < min_unit: f.append('unit')
    if fills < 200: f.append('fills')
    if buy < 2000: f.append('buy')
    return f

rows = []
reports = {}
for marker in sorted(glob.glob('data/forward_h12/gate/*.fail')):
    arm = os.path.basename(marker)[:-len('_120h.fail')]
    rp = marker_report(marker)
    if not rp:
        continue
    rep = parse_report(rp)
    rep['marker'] = marker
    reports[arm] = rep

# Include only arms whose official 120h cutoff was at/before the requested wall cutoff.
for arm, rep in sorted(reports.items(), key=lambda kv: kv[1]['since']):
    since = cg.epoch_iso(rep['since'])
    cutoff = since + 120 * 3600.0
    if cutoff > CUTOFF_TS + 1e-9:
        continue
    st = load_json(f'data/{arm}/state.json')
    events = cg.load_events(f'data/{arm}')
    opening = cg.inventory_at(events, since)
    open_cut = cg.inventory_at(events, cutoff)
    opens = inventory_stats(opening)
    opencs = inventory_stats(open_cut)
    fills = [e for e in events if e.get('ev') == 'fill'
             and since - 1e-9 <= cg.event_epoch(e) < cutoff - 1e-9]
    buy = sum(float(e.get('size') or 0.0) * float(e.get('price') or 0.0) for e in fills)
    buy_sh = sum(float(e.get('size') or 0.0) for e in fills)
    cash_events = [e for e in events if e.get('ev') in ('merge', 'settle', 'flatten')
                   and since - 1e-9 <= cg.event_epoch(e) < cutoff - 1e-9]
    cash = event_cash(cash_events)
    due = finalize(open_cut, st, events, cutoff, due_only=True)
    all_known = finalize(open_cut, st, events, cutoff, due_only=False)
    denom = buy_sh + opens['shares']
    final_due_real = cash['realized'] + due['pnl']
    final_all_real = cash['realized'] + all_known['pnl']
    due_unit = final_due_real / denom * 100.0 if denom > 1e-9 else 0.0
    all_unit = final_all_real / denom * 100.0 if denom > 1e-9 else 0.0
    required = rep['min_unit_c'] / 100.0 * denom
    settled_cost = settle_cost_before(events, cutoff)
    ends = end_map(st)
    due_open_cost = future_open_cost = 0.0
    for cond, p in open_cut.items():
        pc = float(p.get('yes_cost') or 0.0) + float(p.get('no_cost') or 0.0)
        end = cg.epoch_iso(ends.get(cond))
        if end is None or end + 3600.0 <= cutoff:
            due_open_cost += pc
        else:
            future_open_cost += pc
    cov_denom = settled_cost + due_open_cost
    cov_asof = settled_cost / cov_denom if cov_denom > 1e-9 else 1.0
    cov_known = ((settled_cost + due['known_due_cost']) / cov_denom
                 if cov_denom > 1e-9 else 1.0)
    dd_due = cash_dd(cash_events, due['rows'], cutoff)
    dd_all = cash_dd(cash_events, all_known['rows'], cutoff)
    exact_eq = EXACT_EQ.get(arm)
    exact_eq_line = None
    if exact_eq is None:
        exact_eq, exact_eq_line = parse_log_eq(arm, cutoff)
    if exact_eq is None:
        exact_eq = rep['eq_mkt']
    cap = float((st.get('config') or {}).get('exposure') or 7500.0)
    exact_flags = flags_for(final_due_real, exact_eq, due_unit, cov_asof,
                            dd_due['maxdd'], cap, len(fills), buy, rep['min_unit_c'])
    all_flags = flags_for(final_all_real, exact_eq, all_unit, cov_known,
                          dd_all['maxdd'], cap, len(fills), buy, rep['min_unit_c'])
    observed_flags = flags_for(rep['realized'], rep['eq_mkt'], rep['unit_c'],
                               rep['coverage'], rep['cash_dd'], cap,
                               rep['fills'], rep['buy'], rep['min_unit_c'])
    rows.append(dict(
        arm=arm, since=rep['since'], official_since=(START.get(arm) or {}).get('first_nonzero_quotes_utc'),
        since_match=rep['since'] == (START.get(arm) or {}).get('first_nonzero_quotes_utc'),
        cutoff=ts_iso(cutoff), report_utc=rep['report_utc'], report_age_h=rep['age_h'],
        gate_lag_h=rep['age_h'] - 120.0, min_unit_c=rep['min_unit_c'], cap=cap,
        report=rep, observed_flags=observed_flags,
        opening=opens, open_cutoff=opencs,
        due_open=dict(conditions=sum(1 for r in due['rows'] if r['due']),
                      cost=due_open_cost), future_open=dict(conditions=sum(1 for r in due['rows'] if not r['due']),
                                                           cost=future_open_cost),
        cash=cash, due_final=due, all_known_final=all_known,
        exact_cutoff=dict(fills=len(fills), buy=buy, buy_sh=buy_sh, realized=cash['realized'],
                          denom=denom, unit_c=(cash['realized']/denom*100 if denom > 1e-9 else 0.0)),
        due_final_real=final_due_real, due_final_unit_c=due_unit,
        due_final_required=required, due_final_gap=required-final_due_real,
        all_known_real=final_all_real, all_known_unit_c=all_unit,
        all_known_gap=required-final_all_real,
        coverage_asof=cov_asof, coverage_known=cov_known,
        settled_cost=settled_cost, due_open_cost=due_open_cost,
        future_open_cost=future_open_cost,
        dd_due=dd_due, dd_all=dd_all,
        exact_eq=exact_eq, exact_eq_line=exact_eq_line,
        exact_flags=exact_flags, all_known_flags=all_flags,
        report_recon=dict(report_realized=rep['realized'], exact_realized=cash['realized'],
                          report_buy=rep['buy'], exact_buy=buy,
                          report_unit=rep['unit_c'],
                          exact_unit=(cash['realized']/denom*100 if denom > 1e-9 else 0.0)),
        unresolved_due_cost=due['unresolved_due_cost'],
        unresolved_all_cost=all_known['unresolved_cost'],
    ))

out = dict(generated_utc=ts_iso(dt.datetime.now(UTC).timestamp()),
           requested_wall_cutoff=CUTOFF_WALL.isoformat(),
           terminal_count=len(rows),
           note='due-only finalization uses winners known now only for markets due at official cutoff; future-open is not injected into the 120h counterfactual',
           rows=rows)
json.dump(out, open('/tmp/poly_weather_terminal_due_audit.json', 'w'), indent=1, default=list)
with open('/tmp/poly_weather_terminal_due_audit.csv', 'w', newline='') as fh:
    cols = ['arm','since','since_match','cutoff','report_utc','report_age_h','gate_lag_h',
            'report_realized','report_eq','report_unit_c','report_coverage','report_cash_dd',
            'observed_flags','opening_shares','opening_cost','open_conditions','open_cost',
            'due_conditions','due_cost','future_conditions','future_cost',
            'due_final_real','due_final_unit_c','due_final_required','due_final_gap',
            'all_known_real','all_known_unit_c','all_known_gap','coverage_asof','coverage_known',
            'dd_due','exact_eq','exact_flags','all_known_flags','unresolved_due_cost']
    w = csv.DictWriter(fh, fieldnames=cols)
    w.writeheader()
    for r in rows:
        w.writerow(dict(
            arm=r['arm'], since=r['since'], since_match=r['since_match'], cutoff=r['cutoff'],
            report_utc=r['report_utc'], report_age_h=r['report_age_h'], gate_lag_h=r['gate_lag_h'],
            report_realized=r['report']['realized'], report_eq=r['report']['eq_mkt'],
            report_unit_c=r['report']['unit_c'], report_coverage=r['report']['coverage'],
            report_cash_dd=r['report']['cash_dd'], observed_flags='+'.join(r['observed_flags']),
            opening_shares=r['opening']['shares'], opening_cost=r['opening']['cost'],
            open_conditions=r['open_cutoff']['conditions'], open_cost=r['open_cutoff']['cost'],
            due_conditions=r['due_open']['conditions'], due_cost=r['due_open']['cost'],
            future_conditions=r['future_open']['conditions'], future_cost=r['future_open']['cost'],
            due_final_real=r['due_final_real'], due_final_unit_c=r['due_final_unit_c'],
            due_final_required=r['due_final_required'], due_final_gap=r['due_final_gap'],
            all_known_real=r['all_known_real'], all_known_unit_c=r['all_known_unit_c'],
            all_known_gap=r['all_known_gap'], coverage_asof=r['coverage_asof'],
            coverage_known=r['coverage_known'], dd_due=r['dd_due']['maxdd'],
            exact_eq=r['exact_eq'], exact_flags='+'.join(r['exact_flags']),
            all_known_flags='+'.join(r['all_known_flags']),
            unresolved_due_cost=r['unresolved_due_cost']))
print('wrote /tmp/poly_weather_terminal_due_audit.json/.csv')
print('arms', len(rows), 'since_match', sum(r['since_match'] for r in rows))
print('due flags', collections.Counter('+'.join(r['exact_flags']) for r in rows))
print('all-known flags', collections.Counter('+'.join(r['all_known_flags']) for r in rows))
for r in rows:
    print(f"{r['arm']}\topen=${r['open_cutoff']['cost']:.0f}\tdue=${r['due_open']['cost']:.0f}\tfuture=${r['future_open']['cost']:.0f}\t"
          f"Rdue={r['due_final_real']:+.2f}\tUdue={r['due_final_unit_c']:+.2f}c\tRall={r['all_known_real']:+.2f}\tUall={r['all_known_unit_c']:+.2f}c\t"
          f"cov={r['coverage_asof']:.1%}\tflags={','.join(r['exact_flags'])}\tall={','.join(r['all_known_flags'])}")
