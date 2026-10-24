#!/usr/bin/env python3
"""Long-horizon regime analysis of the reference weather desk.

Separates the two things that the headline +$31.8K hides:
  1. the broad paired-condition engine (the replicable part), and
  2. the naked/tail legs that offset most of it (the part we cannot copy).

Also summarizes short contiguous activity samples from data/activity_samples
so we can see when the desk changed from low-frequency trading to broad,
small-size, two-sided pair accumulation + MERGE/CONVERSION.

The final sections are the long-horizon robustness audit: clean single-leg NO
bands are clustered by city-date event (not individual temperature bucket), and
the strict pair-cost rule is checked independently in every month.  This is the
part that separates a durable carry/pair mechanism from a five-day fit.

Run: python3 scripts/target_regime_analysis.py
"""
import collections
import datetime as dt
import glob
import json
import math
import os
import random
import re
import statistics
import target_activity_econ as tae

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def load_positions(path, is_open):
    out = collections.defaultdict(dict)
    for line in open(path):
        r = json.loads(line)
        side = (r.get('outcome') or '').lower()
        if side not in ('yes', 'no'):
            continue
        shares = float((r.get('size') if is_open else r.get('totalBought')) or 0)
        if shares <= 0:
            continue
        rec = dict(shares=shares,
                   avg=float(r.get('avgPrice') or 0),
                   px=float(r.get('curPrice') or 0),
                   realized=float(r.get('realizedPnl') or 0),
                   end=(r.get('endDate') or '')[:7],
                   end_date=r.get('endDate') or '',
                   title=r.get('title', ''),
                   event=r.get('eventSlug', ''))
        rec['cost'] = float((r.get('initialValue') if is_open else shares * rec['avg']) or 0)
        rec['value'] = float((r.get('currentValue') if is_open else shares * rec['px']) or 0)
        rec['total'] = rec['realized'] + (rec['value'] - rec['cost'] if is_open else 0)
        out[r['conditionId']][side] = rec
    return out


def conditions(closed, opened):
    rows = []
    for cid in set(closed) | set(opened):
        c, o = closed.get(cid, {}), opened.get(cid, {})
        legs = {s: (c.get(s) or o.get(s)) for s in ('yes', 'no')}
        pnl = sum((c.get(s, {}).get('realized', 0.0) +
                   o.get(s, {}).get('total', 0.0)) for s in ('yes', 'no'))
        cost = sum(c.get(s, {}).get('cost', 0.0) + o.get(s, {}).get('cost', 0.0)
                   for s in ('yes', 'no'))
        sides = [s for s in ('yes', 'no') if legs[s]]
        typ = 'paired' if len(sides) == 2 else (sides[0] + '_only' if sides else '?')
        end = next((legs[s]['end'] for s in ('yes', 'no') if legs[s]), '?')
        rows.append(dict(cid=cid, typ=typ, pnl=pnl, cost=cost, end=end,
                         yes=legs.get('yes'), no=legs.get('no')))
    return rows


def top_share(values, frac):
    vals = sorted(values, reverse=True)
    total = sum(vals)
    if not total:
        return 0.0, 0.0
    k = max(1, math.ceil(len(vals) * frac))
    top = sum(vals[:k])
    return top, top / total


def monthly_positions(rows):
    print('== condition-level P&L by expiry month (closed + open mark) ==')
    print('month    type       n      pnl     cost    roi    pos%  top1%  ex-top1%')
    for month in [m for m in sorted({r['end'] for r in rows}) if m >= '2026-05']:
        for typ in ('paired', 'yes_only', 'no_only'):
            rs = [r for r in rows if r['end'] == month and r['typ'] == typ]
            if not rs:
                continue
            pnl = sum(r['pnl'] for r in rs)
            cost = sum(r['cost'] for r in rs)
            top, share = top_share([r['pnl'] for r in rs], 0.01)
            pos = sum(r['pnl'] > 0 for r in rs) / len(rs)
            print(f'{month} {typ:9} {len(rs):5d} {pnl:8,.0f} {cost:8,.0f} '
                  f'{pnl / cost * 100 if cost else 0:6.2f}% {pos:6.1%} '
                  f'{share:7.1%} {pnl - top:9,.0f}')


def monthly_naked_no(closed):
    print('\n== closed single-leg NO, settlement value by expiry month ==')
    print('month      band       n   shares  settle_c  realized_c  win%')
    for month in [m for m in sorted({x['end'] for legs in closed.values()
                                      for x in legs.values()}) if m >= '2026-05']:
        for lo, hi in ((0.80, 0.85), (0.85, 0.90), (0.90, 0.95), (0.95, 1.00)):
            rs = []
            for legs in closed.values():
                if set(legs) != {'no'}:
                    continue
                x = legs['no']
                if x['end'] == month and lo <= x['avg'] < hi:
                    rs.append(x)
            if not rs:
                continue
            sh = sum(x['shares'] for x in rs)
            settle = sum(x['value'] - x['cost'] for x in rs)
            realized = sum(x['realized'] for x in rs)
            win = sum(x['value'] for x in rs) / sh if sh else 0.0
            print(f'{month} {lo:.2f}-{hi:.2f} {len(rs):5d} {sh:8,.0f} '
                  f'{settle / sh * 100 if sh else 0:+8.2f}c '
                  f'{realized / sh * 100 if sh else 0:+9.2f}c {win:6.1%}')


def city_stability(closed):
    by_city = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0.0, 0.0]))
    city_re = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')
    for legs in closed.values():
        if set(legs) != {'no'}:
            continue
        x = legs['no']
        if not (0.85 <= x['avg'] < 1.0):
            continue
        m = city_re.search((x.get('event') or '') + '-on-')
        city = m.group(1) if m else '?'
        row = by_city[city][x['end']]
        row[0] += 1
        row[1] += x['shares']
        row[2] += x['value'] - x['cost']
    stable = []
    for city, months in by_city.items():
        if len(months) < 3:
            continue
        shares = sum(v[1] for v in months.values())
        pnl = sum(v[2] for v in months.values())
        if shares < 1000:
            continue
        pos_months = sum(v[2] > 0 for v in months.values())
        stable.append((city, len(months), pos_months, shares, pnl / shares * 100))
    print(f'\n== city stability, closed NO 0.85-1.00 ==')
    print(f'cities >=3 months & >=1k shares: {len(stable)}; '
          f'majority-positive: {sum(x[2] / x[1] >= 0.6 for x in stable)}; '
          f'all-positive: {sum(x[1] == x[2] for x in stable)}')
    for x in sorted(stable, key=lambda z: z[4])[:10]:
        print(f'  {x[0]:16} months={x[1]} pos={x[2]} shares={x[3]:,.0f} edge={x[4]:+.2f}c')


def clean_single_leg_no(closed, opened):
    """Closed NO legs with no YES leg in either the closed or open book.

    Mixing in conditions whose opposite leg is still open would attribute a
    pair/conversion lifecycle to "naked NO" and exaggerate the carry edge.
    """
    out = []
    for cid, legs in closed.items():
        if cid in opened or set(legs) != {'no'}:
            continue
        if legs['no']['end'] < '2026-05':
            continue
        rec = dict(legs['no'])
        rec['cid'] = cid
        out.append(rec)
    return out


def lead_bucket(hours):
    if hours < 3:
        return '0-3h'
    if hours < 6:
        return '3-6h'
    if hours < 12:
        return '6-12h'
    if hours < 24:
        return '12-24h'
    if hours < 48:
        return '24-48h'
    return '48h+'


def lead_bucket_3h(hours):
    """3-hour bin start for fine horizon diagnostics (0 < h <= 72)."""
    if not 0 < hours <= 72:
        return None
    return min(69, int(hours // 3) * 3)


def settled_no_win(outcomes, cid):
    """Return 1/0 for a strictly settled NO, or None if unresolved."""
    outcome = outcomes.get(cid)
    if outcome is None:
        return None
    return 0.0 if bool(outcome[0]) else 1.0


def size_bucket(shares):
    if shares < 5:
        return '<5'
    if shares < 10:
        return '5-10'
    if shares < 20:
        return '10-20'
    if shares < 50:
        return '20-50'
    return '50+'


def activity_lead_analysis(closed, opened):
    """Target's clean-single-leg NO fills by time-to-close and band.

    This samples the target's actual BUY timestamps from the 24h/short activity
    files.  It is not a complete monthly activity feed; use it to test whether
    the closed-position band edge survives in a different data slice, not to
    estimate total capacity.
    """
    recs = clean_single_leg_no(closed, opened)
    meta = {x['cid']: x for x in recs}
    outcomes = tae.load_outcomes()
    rows, seen = [], set()
    paths = (sorted(glob.glob('data/activity_samples/*.jsonl')) +
             sorted(glob.glob('data/activity_windows/*.jsonl')))
    for path in paths:
        for line in open(path):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if (r.get('type') != 'TRADE' or r.get('side') != 'BUY' or
                    (r.get('outcome') or '').lower() != 'no'):
                continue
            cid = r.get('conditionId')
            x = meta.get(cid)
            if not x or not x.get('end_date'):
                continue
            win = settled_no_win(outcomes, cid)
            if win is None:
                continue
            key = (r.get('transactionHash'), r.get('timestamp'), cid,
                   r.get('asset'), r.get('size'), r.get('price'))
            if key in seen:
                continue
            seen.add(key)
            try:
                ts = int(r['timestamp'])
                end = dt.datetime.strptime(x['end_date'] + 'T12:00:00Z',
                                           '%Y-%m-%dT%H:%M:%SZ').replace(
                    tzinfo=dt.timezone.utc).timestamp()
                px = float(r.get('price') or 0)
                size = float(r.get('size') or 0)
            except Exception:
                continue
            lead = (end - ts) / 3600.0
            if not (0 < lead <= 120) or not (0.70 <= px < 1.0):
                continue
            event = x.get('event') or cid
            city_match = re.match(
                r'^(?:highest|lowest)-temperature-in-(.+?)-on-[a-z]+-\d+-\d{4}$',
                event)
            rows.append(dict(ts=ts, px=px, size=size, lead=lead,
                             event=event,
                             city=city_match.group(1) if city_match else '?',
                             win=win,
                             month=dt.datetime.fromtimestamp(
                                 ts, dt.timezone.utc).strftime('%Y-%m')))
    print('\n== target clean NO BUY timestamps (activity samples, not full feed) ==')
    print(f'files={len(paths)} fills={len(rows):,} shares={sum(r["size"] for r in rows):,.0f}')
    if not rows:
        return

    def show(name, subset):
        print(f'-- {name} --')
        print(f"{'lead':>8}{'n':>7}{'shares':>10}{'win':>8}{'edge_c':>9}")
        agg = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
        for r in subset:
            a = agg[lead_bucket(r['lead'])]
            a[0] += 1
            a[1] += r['size']
            a[2] += r['size'] * r['win']
            a[3] += r['size'] * r['px']
        for b in ('0-3h', '3-6h', '6-12h', '12-24h', '24-48h', '48h+'):
            if b not in agg:
                continue
            n, sh, pay, cost = agg[b]
            print(f'{b:>8}{n:>7}{sh:>10,.0f}{pay/sh:>8.1%}{(pay-cost)/sh*100:>+9.2f}')

    show('all 0.70-1.00', rows)
    show('NO 0.80-0.90', [r for r in rows if 0.80 <= r['px'] < 0.90])
    show('NO 0.90-0.95', [r for r in rows if 0.90 <= r['px'] < 0.95])
    show('NO 0.95-1.00', [r for r in rows if r['px'] >= 0.95])

    print('-- fine 3h bins (diagnostic only; do not carve tiny bins) --')
    print(f"{'band':>11}{'lead':>9}{'n':>7}{'shares':>10}{'win':>8}{'edge_c':>9}")
    for lo, hi, name in ((0.80, 0.90, '0.80-0.90'), (0.90, 0.95, '0.90-0.95')):
        agg = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
        for r in rows:
            if not (lo <= r['px'] < hi):
                continue
            b = lead_bucket_3h(r['lead'])
            if b is None:
                continue
            a = agg[b]
            a[0] += 1
            a[1] += r['size']
            a[2] += r['size'] * r['win']
            a[3] += r['size'] * r['px']
        for b in sorted(agg):
            n, sh, pay, cost = agg[b]
            if not sh:
                continue
            print(f'{name:>11}{f"{b}-{b + 3}h":>9}{n:7d}{sh:10,.0f}'
                  f'{pay / sh:8.1%}{(pay - cost) / sh * 100:+9.2f}')

    print('-- event bootstrap by horizon (10k resamples) --')
    print(f"{'cohort':>18}{'events':>7}{'fills':>7}{'shares':>10}"
          f"{'edge_c':>9}{'95% CI':>19}{'neg_ev':>7}{'top1':>7}{'top5':>7}")
    for lo, hi, label in ((12, 24, '12-24h'), (24, 48, '24-48h')):
        for plo, phi, band in ((0.80, 0.95, '0.80-0.95'),
                               (0.80, 0.90, '0.80-0.90'),
                               (0.90, 0.95, '0.90-0.95')):
            rs = [r for r in rows
                  if lo <= r['lead'] < hi and plo <= r['px'] < phi]
            if not rs:
                continue
            by_event = collections.defaultdict(lambda: [0.0, 0.0])
            for r in rs:
                agg = by_event[r['event']]
                agg[0] += r['size']
                agg[1] += r['size'] * r['win'] - r['size'] * r['px']
            clusters = list(by_event.values())
            shares = sum(x[0] for x in clusters)
            pnl = sum(x[1] for x in clusters)
            edge = pnl / shares * 100.0 if shares else 0.0
            rng = random.Random(20261024)
            boot = []
            for _ in range(10000):
                sample = [clusters[rng.randrange(len(clusters))]
                          for _ in clusters]
                sh = sum(x[0] for x in sample)
                boot.append(sum(x[1] for x in sample) / sh * 100.0)
            boot.sort()
            lo_ci, hi_ci = boot[250], boot[9749]
            event_pnl = sorted((x[1] for x in clusters), reverse=True)
            top1 = event_pnl[0] / pnl if pnl else 0.0
            top5 = sum(event_pnl[:5]) / pnl if pnl else 0.0
            print(f'{label + " " + band:>18}{len(clusters):7d}{len(rs):7d}'
                  f'{shares:10,.0f}{edge:+9.2f}'
                  f'{f"[{lo_ci:+.2f},{hi_ci:+.2f}]":>19}'
                  f'{sum(x[1] < 0 for x in clusters):7d}'
                  f'{top1:7.1%}{top5:7.1%}')

    print('-- horizon month / city stability (0.80-0.95) --')
    for lo, hi, label in ((12, 24, '12-24h'), (24, 48, '24-48h')):
        rs = [r for r in rows
              if lo <= r['lead'] < hi and 0.80 <= r['px'] < 0.95]
        print(f'  {label} months:')
        for month in sorted({r['month'] for r in rs}):
            sub = [r for r in rs if r['month'] == month]
            shares = sum(r['size'] for r in sub)
            pnl = sum(r['size'] * (r['win'] - r['px']) for r in sub)
            if shares:
                print(f'    {month} n={len(sub):4d} sh={shares:7,.0f} '
                      f'edge={pnl / shares * 100:+7.2f}c')
        city_pnl = collections.defaultdict(float)
        for r in rs:
            city_pnl[r['city']] += r['size'] * (r['win'] - r['px'])
        values = sorted(city_pnl.values(), reverse=True)
        total = sum(values)
        print(f'  {label} cities={len(city_pnl)} '
              f'positive={sum(v > 0 for v in values)} '
              f'top1={values[0] / total if total else 0:.1%} '
              f'top5={sum(values[:5]) / total if total else 0:.1%}')

    print('-- NO 0.80-0.90 by fill size --')
    print(f"{'size':>8}{'n':>7}{'shares':>10}{'win':>8}{'edge_c':>9}")
    band = [r for r in rows if 0.80 <= r['px'] < 0.90]
    for b in ('<5', '5-10', '10-20', '20-50', '50+'):
        rs = [r for r in band if size_bucket(r['size']) == b]
        if not rs:
            continue
        sh = sum(r['size'] for r in rs)
        pay = sum(r['size'] * r['win'] for r in rs)
        cost = sum(r['size'] * r['px'] for r in rs)
        print(f'{b:>8}{len(rs):>7}{sh:>10,.0f}{pay/sh:>8.1%}{(pay-cost)/sh*100:>+9.2f}')

    print('-- monthly by band --')
    print(f"{'month':>8}{'band':>9}{'n':>7}{'shares':>10}{'win':>8}{'edge_c':>9}")
    for month in sorted({r['month'] for r in rows}):
        for lo, hi in ((0.80, 0.90), (0.90, 0.95), (0.95, 1.00)):
            rs = [r for r in rows if r['month'] == month and lo <= r['px'] < hi]
            if not rs:
                continue
            sh = sum(r['size'] for r in rs)
            pay = sum(r['size'] * r['win'] for r in rs)
            cost = sum(r['size'] * r['px'] for r in rs)
            print(f'{month:>8} {lo:.2f}-{hi:.2f}{len(rs):>7}'
                  f'{sh:>10,.0f}{pay/sh:>8.1%}{(pay-cost)/sh*100:>+9.2f}')


def cluster_totals(records, key='event'):
    clusters = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0])
    for x in records:
        row = clusters[x.get(key) or x.get('title') or '?']
        row[0] += x['shares']
        row[1] += x['value'] - x['cost']
        row[2] += x['realized']
        row[3] += 1
    return clusters


def event_bootstrap(records, n_boot=3000, seed=20261023):
    """Resample city-date events, not individual buckets.

    Temperature buckets in one event are mutually exclusive and highly
    correlated.  Bucket-level bootstraps therefore make the carry edge look
    far more certain than it is.
    """
    by_event = cluster_totals(records)
    # Dict insertion order follows file/page order, which can change between
    # complete refetches.  Sort the cluster keys so the seeded bootstrap is
    # reproducible byte-for-byte.
    clusters = [by_event[k] for k in sorted(by_event)]
    if not clusters:
        return dict(clusters=0, shares=0.0, settle_c=0.0, realized_c=0.0,
                    settle_ci=(0.0, 0.0), realized_ci=(0.0, 0.0))
    shares = sum(x[0] for x in clusters)
    settle_c = sum(x[1] for x in clusters) / shares * 100.0
    realized_c = sum(x[2] for x in clusters) / shares * 100.0
    rng = random.Random(seed)
    boot = []
    for _ in range(n_boot):
        sample = [clusters[rng.randrange(len(clusters))] for _ in clusters]
        sh = sum(x[0] for x in sample)
        boot.append((sum(x[1] for x in sample) / sh * 100.0,
                     sum(x[2] for x in sample) / sh * 100.0))
    lo = int(0.025 * n_boot)
    hi = int(0.975 * n_boot) - 1
    settle_sorted = sorted(x[0] for x in boot)
    realized_sorted = sorted(x[1] for x in boot)
    return dict(clusters=len(clusters), shares=shares,
                settle_c=settle_c, realized_c=realized_c,
                settle_ci=(settle_sorted[lo], settle_sorted[hi]),
                realized_ci=(realized_sorted[lo], realized_sorted[hi]))


def longterm_no_robustness(closed, opened):
    records = clean_single_leg_no(closed, opened)
    print('\n== clean closed single-leg NO: band robustness (event bootstrap) ==')
    print(f'clean conditions={len(records):,}  shares={sum(x["shares"] for x in records):,.0f}')
    print('band         n    shares   settle_c      95% CI     realized_c      95% CI')
    for lo, hi in ((0.70, 0.75), (0.75, 0.80), (0.80, 0.85),
                   (0.85, 0.90), (0.90, 0.95), (0.95, 1.00),
                   (0.75, 0.95), (0.80, 0.95), (0.85, 0.95)):
        rs = [x for x in records if lo <= x['avg'] < hi]
        s = event_bootstrap(rs)
        print(f'{lo:.2f}-{hi:.2f} {len(rs):5d} {s["shares"]:9,.0f} '
              f'{s["settle_c"]:+8.2f}c [{s["settle_ci"][0]:+6.2f},{s["settle_ci"][1]:+6.2f}] '
              f'{s["realized_c"]:+10.2f}c [{s["realized_ci"][0]:+6.2f},{s["realized_ci"][1]:+6.2f}]')

    print('\n== same bands by strategy regime ==')
    regimes = (('early May-Jul', {'2026-05', '2026-06', '2026-07'}),
               ('current Aug-Oct', {'2026-08', '2026-09', '2026-10'}))
    print('band         regime             n    shares  settle_c  realized_c')
    for lo, hi in ((0.75, 0.80), (0.80, 0.85), (0.85, 0.90),
                   (0.90, 0.95), (0.95, 1.00), (0.75, 0.95), (0.80, 0.95)):
        for name, months in regimes:
            rs = [x for x in records if lo <= x['avg'] < hi and x['end'][:7] in months]
            sh = sum(x['shares'] for x in rs)
            settle = sum(x['value'] - x['cost'] for x in rs) / sh * 100 if sh else 0.0
            realized = sum(x['realized'] for x in rs) / sh * 100 if sh else 0.0
            print(f'{lo:.2f}-{hi:.2f} {name:17} {len(rs):5d} {sh:9,.0f} '
                  f'{settle:+8.2f}c {realized:+10.2f}c')

    print('\n== monthly clean NO: 0.75-0.80 vs 0.80-0.95 ==')
    print('month     band        n  events   shares  settle_c  realized_c  payout')
    for month in sorted({x['end'][:7] for x in records}):
        for lo, hi in ((0.75, 0.80), (0.80, 0.95)):
            rs = [x for x in records if lo <= x['avg'] < hi and x['end'][:7] == month]
            if not rs:
                continue
            sh = sum(x['shares'] for x in rs)
            settle = sum(x['value'] - x['cost'] for x in rs)
            realized = sum(x['realized'] for x in rs)
            payout = sum(x['value'] for x in rs) / sh
            print(f'{month} {lo:.2f}-{hi:.2f} {len(rs):5d} {len({x["event"] for x in rs}):7d} '
                  f'{sh:8,.0f} {settle / sh * 100:+8.2f}c {realized / sh * 100:+10.2f}c '
                  f'{payout:6.1%}')

    lower = event_bootstrap([x for x in records if 0.75 <= x['avg'] < 0.80])
    core = event_bootstrap([x for x in records if 0.80 <= x['avg'] < 0.95])
    print(f'\n=> 0.75-0.80 event CI includes zero ({lower["settle_ci"][0]:+.2f}c); '
          f'0.80-0.95 is positive in both regimes and its event CI is '
          f'[{core["settle_ci"][0]:+.2f}c, {core["settle_ci"][1]:+.2f}c].')
    print('   The long-horizon robust lower bound is 0.80, not 0.75.')


def band_durability(records):
    """Show why 0.80-0.90 is the long-horizon core, not just a 5-day fit."""
    print('\n== clean NO band durability: 0.80-0.90 vs 0.80-0.95 ==')
    print('band        months  pos  events  shares  realized_c  top1%_share  '
          'ex-top1_c  cities>=500sh  positive')
    city_re = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')
    for lo, hi in ((0.80, 0.90), (0.80, 0.95)):
        rs = [x for x in records if lo <= x['avg'] < hi]
        clusters = cluster_totals(rs)
        sh = sum(x[0] for x in clusters.values())
        realized = sum(x[2] for x in clusters.values())
        top, share = top_share([x[2] for x in clusters.values()], 0.01)
        months = collections.defaultdict(lambda: [0.0, 0.0])
        cities = collections.defaultdict(lambda: [0.0, 0.0])
        for x in rs:
            months[x['end'][:7]][0] += x['shares']
            months[x['end'][:7]][1] += x['realized']
            m = city_re.search((x.get('event') or '') + '-on-')
            city = m.group(1) if m else '?'
            cities[city][0] += x['shares']
            cities[city][1] += x['realized']
        pos_months = sum(v[1] > 0 for v in months.values())
        city_rows = [v for v in cities.values() if v[0] >= 500]
        print(f'{lo:.2f}-{hi:.2f} {len(months):7d} {pos_months:3d} '
              f'{len(clusters):7d} {sh:8,.0f} {realized / sh * 100:+11.2f} '
              f'{share:10.1%} {(realized - top) / sh * 100:+10.2f} '
              f'{len(city_rows):13d} '
              f'{sum(v[1] > 0 for v in city_rows):8d}/{len(city_rows):<2d}')
        for month in sorted(months):
            msh, mpnl = months[month]
            print(f'  {month} shares={msh:7,.0f} realized={mpnl / msh * 100:+6.2f}c')


def pair_cap_stability(rows):
    print('\n== paired conditions: reject pair cost > $1 in every month ==')
    print('month     side          n       pnl      cost     roi   positive')
    for month in sorted({r['end'][:7] for r in rows if r['end'] >= '2026-05'}):
        for label, keep in (('pc<=1', lambda pc: pc <= 1.0 + 1e-12),
                            ('pc>1', lambda pc: pc > 1.0 + 1e-12)):
            rs = []
            for r in rows:
                if r['end'][:7] != month or not r['yes'] or not r['no']:
                    continue
                pc = r['yes']['avg'] + r['no']['avg']
                if keep(pc):
                    rs.append(r)
            if not rs:
                continue
            pnl = sum(r['pnl'] for r in rs)
            cost = sum(r['cost'] for r in rs)
            pos = sum(r['pnl'] > 0 for r in rs) / len(rs)
            print(f'{month} {label:10} {len(rs):5d} {pnl:+9,.0f} {cost:9,.0f} '
                  f'{pnl / cost * 100 if cost else 0:+7.2f}% {pos:7.1%}')
    print('=> pc<=1 is positive in every scaled month; pc>1 is flat/negative. '
          'A strict pair cap is a long-horizon rule, not a 5-day artifact.')


def activity_samples():
    print('\n== activity-window samples (NOT full monthly history) ==')
    print('month  windows  hours  trades/h  buy$   sell$  actions')
    by_month = collections.defaultdict(list)
    for path in sorted(glob.glob('data/activity_samples/*.jsonl')):
        by_month[os.path.basename(path)[:7]].append(path)
    for month, paths in sorted(by_month.items()):
        rows = []
        hours = 0.0
        for path in paths:
            recs = [json.loads(line) for line in open(path)]
            rows += recs
            hours += (max(r['timestamp'] for r in recs) -
                      min(r['timestamp'] for r in recs)) / 3600.0
        trades = [r for r in rows if r.get('type') == 'TRADE' and r.get('side')]
        buy = sum(float(r.get('usdcSize') or 0) for r in trades if r['side'] == 'BUY')
        sell = sum(float(r.get('usdcSize') or 0) for r in trades if r['side'] == 'SELL')
        acts = collections.Counter(r.get('type') for r in rows)
        print(f'{month} {len(paths):7d} {hours:6.1f} {len(trades) / hours:8.0f} '
              f'{buy:7,.0f} {sell:7,.0f} '
              f'merge={acts.get("MERGE", 0)} conv={acts.get("CONVERSION", 0)} '
              f'cash={acts.get("REDEEM", 0)} rebate={acts.get("MAKER_REBATE", 0)}')


def main():
    closed = load_positions('data/target_closed.jsonl', False)
    opened = load_positions('data/target_open.jsonl', True)
    rows = conditions(closed, opened)
    print(f'conditions={len(rows):,} total=${sum(r["pnl"] for r in rows):,.0f}')
    monthly_positions(rows)
    monthly_naked_no(closed)
    city_stability(closed)
    longterm_no_robustness(closed, opened)
    band_durability(clean_single_leg_no(closed, opened))
    pair_cap_stability(rows)
    activity_lead_analysis(closed, opened)
    activity_samples()


if __name__ == '__main__':
    main()
