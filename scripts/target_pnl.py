#!/usr/bin/env python3
"""True P&L of the reference address, including the open-position tail.

The data-api `/positions` endpoint reports, for every still-open position:
  initialValue  = size * avgPrice       (cost basis)
  currentValue  = size * curPrice
  cashPnl       = currentValue - initialValue
  realizedPnl   = realized P&L from the closed portion of that market

The earlier "+$38.2K" benchmark looked only at realized/merge cash flow.  That
is misleading: the address keeps every losing YES leg and only redeems/merges
the winning side, so its open-position tail is enormous.  This tool computes
the honest total = sum(realizedPnl) + sum(cashPnl) over all open positions and
breaks it down by entry-price bucket and expiry month.

The positions API hard-caps at 10,000 rows; if we hit the cap the output is a
lower bound (and says so).

Usage: python3 scripts/target_pnl.py [--address 0x...] [--json out.json]
"""
import os, sys, json, subprocess, argparse, time
from collections import Counter, defaultdict

ADDR = '0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D'
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
BASE = 'https://data-api.polymarket.com'


def curl_json(url, timeout=45):
    for _ in range(3):
        r = subprocess.run(['curl', '-sL', '--max-time', str(timeout), '--proxy', PROXY, url],
                           capture_output=True, text=True)
        try:
            return json.loads(r.stdout)
        except Exception:
            time.sleep(1.5)
    return None


def fetch_positions(addr):
    out, seen, off = [], set(), 0
    capped = False
    while off <= 20000:
        d = curl_json(f'{BASE}/positions?user={addr}&sizeThreshold=0&limit=500&offset={off}')
        if not isinstance(d, list) or not d:
            break
        new = 0
        for r in d:
            if not isinstance(r, dict):
                continue
            a = r.get('asset')
            if not a or a in seen:
                continue
            seen.add(a); out.append(r); new += 1
        if len(d) == 500 and new == 0:
            capped = True
            break
        if len(d) < 500:
            break
        off += 500
    return out, capped


def bucket(avg, outcome):
    yp = float(avg or 0) if outcome == 'Yes' else 1 - float(avg or 0)
    return min(0.9, int(yp * 10) / 10)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--address', default=ADDR)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    pos, capped = fetch_positions(a.address)
    lb = curl_json(f'{BASE}/v2/leaderboard?window=all&limit=10&user={a.address}')
    lb = (lb or {}).get('data') if isinstance(lb, dict) else None
    if isinstance(lb, list):
        lb = next((x for x in lb if (x.get('user_id') or '').lower() == a.address.lower()), None)

    def f(r, k):
        try:
            return float(r.get(k) or 0)
        except Exception:
            return 0.0

    tot = dict(n=len(pos), initial=sum(f(r, 'initialValue') for r in pos),
               current=sum(f(r, 'currentValue') for r in pos),
               realized=sum(f(r, 'realizedPnl') for r in pos),
               unrealized=sum(f(r, 'cashPnl') for r in pos))
    tot['net'] = tot['realized'] + tot['unrealized']
    print(f'address {a.address}')
    print(f'open positions {tot["n"]:,}{"  (API CAP -> lower bound)" if capped else ""}')
    print(f'  initial cost      ${tot["initial"]:>12,.2f}')
    print(f'  current value     ${tot["current"]:>12,.2f}')
    print(f'  realized P&L      ${tot["realized"]:>12,.2f}')
    print(f'  unrealized P&L    ${tot["unrealized"]:>12,.2f}')
    print(f'  TRUE NET          ${tot["net"]:>12,.2f}')
    if lb:
        print(f'  leaderboard now: pnl=${float(lb.get("pnl") or 0):,.2f}  '
              f'volume=${float(lb.get("volume") or 0):,.2f}')

    print('\nby entry YES-price bucket (YES mid = 1 - NO price for NO legs):')
    b = defaultdict(lambda: dict(n=0, shares=0.0, initial=0.0, current=0.0,
                                 realized=0.0, unrealized=0.0))
    for r in pos:
        k = bucket(r.get('avgPrice'), r.get('outcome'))
        x = b[k]
        x['n'] += 1; x['shares'] += f(r, 'size')
        x['initial'] += f(r, 'initialValue'); x['current'] += f(r, 'currentValue')
        x['realized'] += f(r, 'realizedPnl'); x['unrealized'] += f(r, 'cashPnl')
    print(f'  {"bucket":10}{"n":>7}{"shares":>11}{"initial$":>11}{"realized$":>11}'
          f'{"unreal$":>11}{"net$":>11}')
    for k in sorted(b):
        x = b[k]
        print(f'  {k:.1f}-{k+0.1:.1f} {x["n"]:7d}{x["shares"]:11,.0f}{x["initial"]:11,.0f}'
              f'{x["realized"]:11,.0f}{x["unrealized"]:11,.0f}'
              f'{x["realized"]+x["unrealized"]:11,.0f}')

    print('\nby expiry month:')
    m = defaultdict(lambda: dict(n=0, realized=0.0, unrealized=0.0))
    for r in pos:
        k = (r.get('endDate') or '')[:7]
        m[k]['n'] += 1; m[k]['realized'] += f(r, 'realizedPnl'); m[k]['unrealized'] += f(r, 'cashPnl')
    for k in sorted(m):
        x = m[k]
        print(f'  {k or "?":10} n={x["n"]:6d}  realized=${x["realized"]:10,.0f}  '
              f'unreal=${x["unrealized"]:10,.0f}  net=${x["realized"]+x["unrealized"]:10,.0f}')

    print('\ncomposition:', dict(Counter(r.get('outcome') for r in pos)))
    print('redeemable:', dict(Counter(bool(r.get('redeemable')) for r in pos)))
    if a.json:
        json.dump(dict(total=tot, leaderboard=lb, capped=capped,
                       buckets={str(k): v for k, v in b.items()},
                       months={k: v for k, v in m.items()},
                       composition=dict(Counter(r.get('outcome') for r in pos))),
                  open(a.json, 'w'), ensure_ascii=False, indent=1)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
