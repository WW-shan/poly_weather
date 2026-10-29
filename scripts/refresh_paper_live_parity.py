#!/usr/bin/env python3
"""Refresh the read-only paper/live parity evidence for the B state.

The snapshot combines:
  * the live quote planner preview (row/kept parity, tick, min-size, caps);
  * the independent audit_fills replay of the paper run's fills;
  * live_combined's frozen forward-gate status;
  * current paper state counters.

Nothing is placed, cancelled, signed, or written outside the output JSON.

Run:
  python3 scripts/refresh_paper_live_parity.py \
    --state-dir data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095 \
    --out data/research/end_horizon/paper_live_parity_atcap.json
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import pmlib


def profile_for_state_dir(state_dir):
    """Return the registered profile whose paper state matches state_dir."""
    cwd = os.getcwd()
    target = os.path.abspath(state_dir)
    try:
        import live_combined as lc
    finally:
        os.chdir(cwd)
    matches = []
    for profile, path in lc.PAPER_STATES.items():
        if os.path.abspath(os.path.join(ROOT, path)) == target:
            matches.append(profile)
    return matches[0] if len(matches) == 1 else None


def resolve_profile(state_dir, requested=None):
    """Resolve a profile, refusing a state/profile mismatch."""
    inferred = profile_for_state_dir(state_dir)
    if requested is None:
        if inferred is None:
            raise ValueError(
                f'cannot infer profile from state dir {state_dir!r}; '
                'pass --profile explicitly')
        return inferred
    if inferred is not None and requested != inferred:
        raise ValueError(
            f'profile {requested!r} does not match state dir {state_dir!r}; '
            f'inferred {inferred!r}')
    return requested


def _run(cmd, timeout=180):
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, (proc.stdout or '') + (proc.stderr or '')


def _json_output(out):
    text = (out or '').strip()
    try:
        return pmlib.loads_strict(text)
    except ValueError:
        start, end = text.find('{'), text.rfind('}')
        if start >= 0 and end > start:
            return pmlib.loads_strict(text[start:end + 1])
    raise ValueError('command did not emit a JSON object')


def _iso_now():
    now = dt.datetime.now(dt.timezone.utc)
    cst = now.astimezone(dt.timezone(dt.timedelta(hours=8)))
    return (now.strftime('%Y-%m-%dT%H:%M:%SZ'),
            cst.strftime('%Y-%m-%d %H:%M:%S CST'))


def _pid_for(state_dir):
    rc, out = _run(['ps', '-axo', 'pid=,command='], timeout=30)
    if rc != 0:
        return None
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and 'combined_shadow.py' in parts[1] \
                and f'--state-dir {state_dir}' in parts[1]:
            try:
                return int(parts[0])
            except ValueError:
                pass
    return None


def _fill_audit(state_dir):
    rc, out = _run([
        sys.executable, 'scripts/audit_fills.py',
        '--state', os.path.join(state_dir, 'state.json'),
        '--events', os.path.join(state_dir, 'events.jsonl'),
    ], timeout=180)
    m = re.search(
        r'checked (\d+) fills: (\d+) violations, (\d+) unverifiable.*?'
        r'(\d+) stale-condition', out, re.S)
    if not m:
        raise ValueError(f'cannot parse audit_fills output (rc={rc}): {out[-500:]}')
    pair = re.search(r'pair-cap violations: (\d+)', out)
    size = re.search(r'fill-size violations: (\d+)', out)
    if pair is None or size is None:
        raise ValueError(f'cannot parse audit_fills counters (rc={rc}): {out[-500:]}')
    checked, bad, unverifiable, stale = (int(x) for x in m.groups())
    return dict(
        checked=checked, violations=bad, unverifiable=unverifiable,
        stale_condition=stale, pair_cap_violations=int(pair.group(1)),
        fill_size_violations=int(size.group(1)), returncode=rc,
        clean=(rc == 0 and bad == 0 and unverifiable == 0 and stale == 0
               and int(pair.group(1)) == 0 and int(size.group(1)) == 0),
    )


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--state-dir', required=True)
    ap.add_argument(
        '--profile', default=None,
        help='registered paper profile; inferred from --state-dir by default')
    ap.add_argument('--out', required=True)
    args = ap.parse_args(argv)

    try:
        args.profile = resolve_profile(args.state_dir, args.profile)
    except ValueError as exc:
        raise SystemExit(str(exc))

    rc, out = _run([sys.executable, 'scripts/combined_live_preview.py',
                    '--state-dir', args.state_dir, '--profile', args.profile],
                   timeout=180)
    if rc != 0:
        raise SystemExit(f'combined_live_preview failed rc={rc}: {out[-1000:]}')
    preview = _json_output(out)

    rc, out = _run([sys.executable, 'scripts/live_combined.py', '--profile',
                    args.profile, '--check-live-gates'], timeout=180)
    if rc not in (0, 1, 2):
        raise SystemExit(f'live_combined gate check failed rc={rc}: {out[-1000:]}')
    gate = _json_output(out)

    state_path = os.path.join(args.state_dir, 'state.json')
    state = pmlib.load_json_strict(state_path)
    config = state.get('config') if isinstance(state.get('config'), dict) else {}
    started = int(state.get('started') or 0)
    fills = []
    events_path = os.path.join(args.state_dir, 'events.jsonl')
    if os.path.exists(events_path):
        for _lineno, event in pmlib.iter_jsonl(
                events_path, strict=True, require_object=True):
            if event.get('ev') == 'fill' and event.get('ts', 0) >= started:
                fills.append(event)

    audit = _fill_audit(args.state_dir)
    utc, cst = _iso_now()
    quote_keys = (
        'rows', 'kept', 'row_parity', 'kept_parity', 'off_grid', 'undersized',
        'price_snapped', 'budget_ok', 'event_cap_ok', 'event_trimmed',
        'event_dropped', 'event_resized', 'max_event_usage',
        'inventory_cost', 'budget', 'q_rows', 'low_rows',
    )
    quote_preview = {key: preview.get(key) for key in quote_keys}
    payload = {
        'checked_utc': utc,
        'checked_cst': cst,
        'profile': args.profile,
        'paper_state_dir': args.state_dir,
        'paper_pid': _pid_for(args.state_dir),
        'paper_started_epoch': started,
        'paper_cycle': state.get('cycle'),
        'paper_fills': len(fills),
        'paper_positions': len(state.get('positions') or {}),
        'paper_cash': state.get('cash'),
        'paper_realized': state.get('realized'),
        'paper_eq_mkt': state.get('eq_mkt'),
        'paper_eq_wx': state.get('eq_wx'),
        'queue_mult': config.get('queue_mult'),
        'config_version': config.get('config_version'),
        'paper_config_ok': bool(gate.get('paper_config_ok')),
        'paper_config_reason': gate.get('paper_config_reason') or '',
        'quote_preview': quote_preview,
        'forward_fill_audit': audit,
        'note': ('Read-only snapshot of the clean paper ledger. Quote-plan parity '
                 'and fill provenance are independently checked. No live fills '
                 'exist yet, so fill-level paper/live comparison remains pending. '
                 'Forward gates are intentionally not ready.'),
        'live_gate_status': gate,
    }
    tmp = f'{args.out}.{os.getpid()}.tmp'
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, indent=1, sort_keys=True)
        fh.write('\n')
    os.replace(tmp, args.out)
    print(f'refresh_paper_live_parity: wrote {args.out}')
    print(json.dumps({k: payload[k] for k in (
        'paper_cycle', 'paper_fills', 'paper_positions', 'paper_cash',
        'paper_eq_mkt', 'queue_mult', 'config_version')}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
