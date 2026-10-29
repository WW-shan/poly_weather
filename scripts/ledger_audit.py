#!/usr/bin/env python3
"""Audit the shadow ledger: events.jsonl (fill/merge/settle) vs state.json.

Scope: only events at/after the state's own `started` timestamp are replayed,
because a desk's state is rebuilt from scratch when it is restarted fresh
(earlier events belong to a previous, archived ledger).  `--since` overrides
the anchor for manual investigation.

What it reports
  * real mismatch  : replay total differs from the state position by > --tol
                     for a leg (yes/no) of a *currently held* condition, or a
                     condition with events but no state position
  * rounding       : agreement to < 1e-3 but not exact (float book-keeping)
  * dup groups     : >1 fill event with an identical
                     (print_ts, cond, leg, price, size, cause) written at
                     different wall times -- evidence of the desk re-processing
                     a print after a crash-restart before state was saved
                     (see FINDINGS.md "events WAL")

`--prune-dups` repairs the duplicate-event class: for a leg whose replay
total exceeds the state it keeps the LAST copy of each duplicate group and
drops the extra ones, backing the file up first.  The prune is verified by
re-running the audit; if it does not clear all real mismatches the backup is
restored and the script exits non-zero.

Exit code 0 iff no real mismatch remains.
"""
import argparse, json, math, os, shutil, sys, time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib

TOL = 1e-3


def _finite(value, label, minimum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{label} is not numeric')
    if not math.isfinite(float(value)):
        raise ValueError(f'{label} is not finite')
    if minimum is not None and float(value) < minimum:
        raise ValueError(f'{label} is below {minimum}')


def _validate_event(e):
    if not isinstance(e, dict):
        raise ValueError('event row is not an object')
    ev = e.get('ev')
    if ev not in ('fill', 'merge', 'complete', 'flatten', 'settle'):
        raise ValueError(f'event has invalid ev: {ev!r}')
    _finite(e.get('ts'), 'event ts', minimum=0)
    if not isinstance(e.get('cond'), str) or not e['cond']:
        raise ValueError('event cond is missing')
    if ev == 'fill':
        if e.get('leg') not in ('yes', 'no'):
            raise ValueError('fill leg is invalid')
        _finite(e.get('size'), 'fill size', minimum=0)
        _finite(e.get('price'), 'fill price', minimum=0)
        if float(e['price']) > 1.0:
            raise ValueError('fill price exceeds 1')
    elif ev == 'merge':
        _finite(e.get('size'), 'merge size', minimum=0)
        for key in ('yes_avg', 'no_avg', 'gain'):
            if key in e and e[key] is not None:
                _finite(e[key], f'merge {key}')
    elif ev in ('complete', 'flatten'):
        if e.get('leg') not in ('yes', 'no'):
            raise ValueError(f'{ev} leg is invalid')
        _finite(e.get('size'), f'{ev} size', minimum=0)
        _finite(e.get('price'), f'{ev} price', minimum=0)
        if float(e['price']) > 1.0:
            raise ValueError(f'{ev} price exceeds 1')
    else:
        _finite(e.get('yes', 0), 'settle yes', minimum=0)
        _finite(e.get('no', 0), 'settle no', minimum=0)
        _finite(e.get('payout', 0), 'settle payout', minimum=0)


def _validate_positions(st):
    positions = st.get('positions', {})
    if positions is None:
        positions = {}
    if not isinstance(positions, dict):
        raise ValueError('state positions is not an object')
    for cond, pos in positions.items():
        if not isinstance(cond, str) or not cond or not isinstance(pos, dict):
            raise ValueError('state position entry is invalid')
        for key in ('yes', 'no', 'yes_cost', 'no_cost'):
            _finite(pos.get(key, 0), f'position {cond} {key}', minimum=-TOL)
    return positions

def load_events(path, return_bad=False):
    """Read events; return malformed complete lines separately.

    A torn final line (no newline) is ignored because the desk may be appending
    while the audit runs; startup WAL reconciliation owns that case.  Any other
    malformed line is corruption and must fail the audit instead of silently
    shrinking the replay.
    """
    out, bad = [], []
    if not os.path.exists(path):
        return (out, bad) if return_bad else out
    lines = open(path, 'rb').readlines()
    for i, raw in enumerate(lines, 1):
        if not raw.strip():
            continue
        try:
            value = pmlib._loads_strict(raw.decode('utf-8'))
            if not isinstance(value, dict):
                raise ValueError('event row is not an object')
            _validate_event(value)
            out.append(value)
        except Exception as e:
            if i == len(lines) and not raw.endswith(b'\n'):
                continue
            bad.append((i, type(e).__name__))
    return (out, bad) if return_bad else out

def replay(events, since):
    """Per-condition leg totals from the event log."""
    pos = defaultdict(lambda: dict(yes=0.0, no=0.0))
    for e in events:
        _validate_event(e)
        if e.get('ts', 0) < since:
            continue
        c = e.get('cond')
        if not c:
            continue
        if e['ev'] == 'fill':
            pos[c][e['leg']] += e['size']
        elif e['ev'] == 'merge':
            pos[c]['yes'] -= e['size']
            pos[c]['no'] -= e['size']
        elif e['ev'] == 'complete':
            # complete_naked() buys the missing leg at the ask.  It is an
            # inventory-increasing event, not a fill against a resting quote.
            leg = e.get('leg')
            if leg in ('yes', 'no'):
                pos[c][leg] += float(e.get('size') or 0.0)
        elif e['ev'] == 'flatten':
            # flatten_naked() sells the residual leg at the touch bid.
            leg = e.get('leg')
            if leg in ('yes', 'no'):
                pos[c][leg] -= float(e.get('size') or 0.0)
        elif e['ev'] == 'settle':
            pos[c]['yes'] -= e.get('yes', 0.0)
            pos[c]['no'] -= e.get('no', 0.0)
    return pos

def dup_groups(events, since):
    g = defaultdict(list)
    for e in events:
        if e['ev'] != 'fill' or e.get('ts', 0) < since:
            continue
        k = (e.get('print_ts'), e.get('cond'), e.get('leg'), e.get('price'),
             e.get('size'), e.get('cause'), e.get('wallet'), e.get('asset'))
        g[k].append(e)
    return {k: v for k, v in g.items() if len(v) > 1}

def audit_dir(d, since=None, tol=TOL, verbose=True):
    state_path = os.path.join(d, 'state.json')
    events_path = os.path.join(d, 'events.jsonl')
    st = pmlib.load_json_strict(state_path)
    if not isinstance(st, dict):
        raise ValueError(f'{state_path}: state root is not an object')
    events, bad_events = load_events(events_path, return_bad=True)
    anchor = since if since is not None else int(st.get('started', 0))
    positions = _validate_positions(st)
    pos = replay(events, anchor)
    dups = dup_groups(events, anchor)

    real, rounding, stale = [], [], []
    conds = set(positions) | set(pos)
    for c in sorted(conds):
        s = positions.get(c, dict(yes=0.0, no=0.0))
        r = pos.get(c, dict(yes=0.0, no=0.0))
        held = (s.get('yes', 0) > 1e-9 or s.get('no', 0) > 1e-9)
        dy, dn = r['yes'] - s.get('yes', 0), r['no'] - s.get('no', 0)
        if not held and abs(r['yes']) < 1e-9 and abs(r['no']) < 1e-9:
            continue
        if abs(dy) > tol or abs(dn) > tol:
            rec = dict(cond=c, d_yes=dy, d_no=dn, replay=r, state=s, held=held)
            # is the excess explained by duplicate event copies?
            excess = 0.0
            for k, evs in dups.items():
                cc, leg, sz = k[1], k[2], k[4]
                if cc != c:
                    continue
                n_extra = len(evs) - 1
                if leg == 'yes' and dy > 0 and abs(sz * n_extra - dy) < tol:
                    excess += sz * n_extra
                if leg == 'no' and dn > 0 and abs(sz * n_extra - dn) < tol:
                    excess += sz * n_extra
            rec['dup_explained'] = excess > 0
            (real if held else stale).append(rec)
        elif abs(dy) > 1e-9 or abs(dn) > 1e-9:
            rounding.append(dict(cond=c, d_yes=dy, d_no=dn))

    if verbose:
        print(f"=== {d}: events since {time.strftime('%m-%d %H:%M:%S', time.localtime(anchor))} "
              f"(state cycle {st.get('cycle')}, ev_size {st.get('ev_size')})")
        print(f"    real mismatches: {len(real)}   stale-replay conds: {len(stale)}   "
              f"rounding-only: {len(rounding)}   dup fill groups: {len(dups)}   "
              f"bad event lines: {len(bad_events)}")
        for lineno, kind in bad_events[:10]:
            print(f"    [BAD EVENT] line {lineno}: {kind}")
        for rec in real + stale:
            tag = 'DUP-EXPLAINED' if rec['dup_explained'] else 'UNEXPLAINED'
            print(f"    [{tag}] {rec['cond'][:14]} d=({rec['d_yes']:+.3f},{rec['d_no']:+.3f}) "
                  f"replay=({rec['replay']['yes']:.3f},{rec['replay']['no']:.3f}) "
                  f"state=({rec['state'].get('yes', 0):.3f},{rec['state'].get('no', 0):.3f}) "
                  f"held={rec['held']}")
        for k, evs in sorted(dups.items(), key=lambda x: -len(x[1])):
            ts = [e['ts'] for e in evs]
            print(f"    dup x{len(evs)} print_ts={k[0]} {k[1][:12]} {k[2]} px={k[3]} sz={k[4]} "
                  f"written {[time.strftime('%H:%M:%S', time.localtime(t)) for t in ts]}")
    return dict(real=real, stale=stale, rounding=rounding, dups=dups,
                bad_events=bad_events, anchor=anchor,
                state=st, events=events, path=d)

def prune_dups(res):
    """Drop the extra copies of duplicate fill events on legs where the replay
    total overshoots the state.  Verified by re-audit; restores on failure."""
    d, events, st = res['path'], res['events'], res['state']
    anchor = res['anchor']
    overshoot = {(r['cond'], 'yes'): round(r['d_yes'], 4) for r in res['real'] + res['stale'] if r['d_yes'] > TOL}
    overshoot.update({(r['cond'], 'no'): round(r['d_no'], 4) for r in res['real'] + res['stale'] if r['d_no'] > TOL})
    if not overshoot:
        print(f"{d}: nothing to prune")
        return 0
    drop = set()
    by_leg = defaultdict(list)
    for k, evs in res['dups'].items():
        by_leg[(k[1], k[2])].append((k, evs))
    for (cond, leg), groups in by_leg.items():
        need = overshoot.get((cond, leg), 0.0)
        for k, evs in sorted(groups, key=lambda x: -x[1][0]['ts']):
            if need <= TOL:
                break
            # keep the last-written copy (the one whose state effect committed)
            for e in evs[:-1]:
                drop.add(id(e))
            need = round(need - k[4] * (len(evs) - 1), 4)
    if not drop:
        print(f"{d}: no droppable duplicate events (mismatch is not the dup class)")
        return len(res['real']) + len(res['stale'])
    bak = os.path.join(d, 'events.jsonl.bak_%d' % int(time.time()))
    shutil.copy2(os.path.join(d, 'events.jsonl'), bak)
    events_path = os.path.join(d, 'events.jsonl')
    tmp = f'{events_path}.{os.getpid()}.tmp'
    try:
        with open(tmp, 'w') as fh:
            for e in events:
                if id(e) not in drop:
                    fh.write(json.dumps(e) + '\n')
        os.replace(tmp, events_path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    after = audit_dir(d, since=anchor, verbose=False)
    if after['real'] or after['stale']:
        shutil.copy2(bak, os.path.join(d, 'events.jsonl'))
        print(f"{d}: prune did NOT reconcile (real={len(after['real'])} stale={len(after['stale'])}); "
              f"restored backup {os.path.basename(bak)}")
        return len(after['real']) + len(after['stale'])
    print(f"{d}: pruned {len(drop)} duplicate event(s); backup {os.path.basename(bak)}; "
          f"re-audit clean (real=0 stale=0 rounding={len(after['rounding'])})")
    return 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state-dir', action='append', default=None,
                    help='state dir to audit (default: data/shadow and data/shadow_vg)')
    ap.add_argument('--since', type=int, default=None, help='replay anchor (unix ts); default state.started')
    ap.add_argument('--tol', type=float, default=TOL)
    ap.add_argument('--prune-dups', action='store_true', help='remove crash-duplicate fill events (verified)')
    ap.add_argument('--json', default=None, help='also write the summary here')
    a = ap.parse_args()
    dirs = a.state_dir or ['data/shadow', 'data/shadow_vg']
    fails = 0
    summary = {}
    for d in dirs:
        if not os.path.exists(os.path.join(d, 'state.json')):
            print(f'{d}: state.json missing; refusing to skip the requested ledger')
            fails += 1
            continue
        res = audit_dir(d, since=a.since, tol=a.tol)
        if a.prune_dups and not res['bad_events'] and (res['real'] or res['stale']):
            fails += prune_dups(res)
        else:
            fails += len(res['real']) + len(res['stale']) + len(res['bad_events'])
        summary[d] = dict(real=len(res['real']), stale=len(res['stale']),
                          rounding=len(res['rounding']), dups=len(res['dups']),
                          bad_events=len(res['bad_events']), anchor=res['anchor'])
    if a.json:
        pmlib.atomic_write_json(
            a.json, dict(ts=int(time.time()), summary=summary))
    print("ledger audit:", "OK" if fails == 0 else f"{fails} unresolved mismatch(es)")
    return 0 if fails == 0 else 1

if __name__ == '__main__':
    sys.exit(main())
