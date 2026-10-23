#!/usr/bin/env python3
"""One-shot GO/NO-GO for taking the symmetric arm live (read-only).

Aggregates the six hard gates written in GO_LIVE.md:

  G1  final_audit --symmetric-only   -> "ALL CHECKS PASSED"
  G2  CONCLUSION.md                  -> status FINAL (not 工作稿/进行中)
  G3  verdict_preflight.py           -> READY
  G4  forward_gate.py --min-age 120  -> a candidate PASS
  G5  h8s5 real settlement           -> model validation, >=1 cohort net > 0
  G6  h8fav6g real settlement        -> LIVE CANDIDATE, >=1 cohort net > 0

It also prints the external UMA settlement progress parsed from
logs_post_settle.txt, because that is the usual long pole.

Exit 0 only when all six gates pass.  Nothing here places orders.
"""
import os, sys, re, json, subprocess, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def run(cmd, timeout=600):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (p.stdout or '') + (p.stderr or ''), p.returncode
    except subprocess.TimeoutExpired as e:
        return f"TIMEOUT after {timeout}s: {e}", 124


def last_line(out):
    for ln in reversed([x for x in out.splitlines() if x.strip()]):
        return ln.strip()
    return ''


def gate1():
    out, rc = run([sys.executable, 'scripts/final_audit.py', '--symmetric-only'], 900)
    ok = rc == 0 and 'ALL CHECKS PASSED' in out
    return ok, last_line(out)


def gate2():
    p = 'CONCLUSION.md'
    if not os.path.exists(p):
        return False, 'CONCLUSION.md missing'
    txt = open(p, encoding='utf-8', errors='replace').read()
    head = txt[:1200]
    is_final = ('FINAL' in head) and ('工作稿' not in head) and ('进行中' not in head)
    first = next((l.strip() for l in txt.splitlines() if l.strip()), '')
    return is_final, first[:120]


def gate3():
    out, rc = run([sys.executable, 'scripts/verdict_preflight.py'], 300)
    ok = rc == 0 and re.search(r'^READY\s*$', out, re.M) is not None
    return ok, last_line(out)


def gate4():
    out, rc = run([sys.executable, 'scripts/forward_gate.py', '--min-age', '120'], 900)
    ok = 'PASS (a candidate' in out
    hit = next((l.strip() for l in out.splitlines() if 'PASS' in l and 'FORWARD GATE' not in l), '')
    return ok, (hit or last_line(out))


def gate5():
    """h8s5 model-settle sanity: judge a cohort only once it is >=80% settled,
    using that cohort's own settle P&L (not a single lucky condition)."""
    p = 'data/shadow_h8s5/events.jsonl'
    if not os.path.exists(p):
        return False, 'h8s5 events missing'
    settles = []
    for line in open(p):
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get('ev') == 'settle':
            settles.append(e)
    prog = []
    chosen = None
    for pref in ('2026-10-21', '2026-10-22', '2026-10-23'):
        cs = _cohort_state('h8s5', pref)
        if not cs:
            continue
        could, settled = cs
        frac = len(settled) / len(could) if could else 0.0
        prog.append(f'{pref[5:]}:{len(settled)}/{len(could)}')
        if chosen is None and frac >= 0.80:
            chosen = (pref, could, settled)
    if chosen is None:
        return False, 'no h8s5 cohort >=80% settled yet (' + ' '.join(prog) + ')'
    pref, could, settled = chosen
    pnl = sum(float(e.get('pnl') or 0) for e in settles if e.get('cond') in could)
    return pnl > 0, f'{pref} {len(settled)}/{len(could)} settled, net ${pnl:+.2f}'


def _cohort_state(arm, end_prefix):
    """(#could-settle, #settled, set_of_conds) for one arm's cohort by end date."""
    p = f'data/shadow_{arm}/state.json'
    if not os.path.exists(p):
        return None
    st = json.load(open(p))
    pos = st.get('positions', {})
    could = set()
    settled = set()
    for c, pp in pos.items():
        if not str(pp.get('end', '')).startswith(end_prefix):
            continue
        if pp.get('settled') or pp.get('yes', 0) > 0 or pp.get('no', 0) > 0:
            could.add(c)
        if pp.get('settled'):
            settled.add(c)
    return could, settled


def gate6():
    """favorite-only live candidates: the 10-22 cohort must be >=80% settled AND
    its own real settle P&L > 0 (CONCLUSION §117/§118 pre-registration).
    A single lucky condition settling must NOT flip the gate."""
    out = []
    ok_all = True
    for arm in ('h8fav6f', 'h8fav6g'):
        p = f'data/shadow_{arm}/events.jsonl'
        if not os.path.exists(p):
            out.append(f'{arm}: missing')
            ok_all = False
            continue
        cs = _cohort_state(arm, '2026-10-22')
        could, settled = cs if cs else (set(), set())
        frac = len(settled) / len(could) if could else 0.0
        pnl = 0.0
        n = 0
        for line in open(p):
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except Exception:
                continue
            if e.get('ev') == 'settle' and e.get('cond') in could:
                n += 1
                pnl += float(e.get('pnl') or 0)
        tag = f'{arm}: 10-22 {len(settled)}/{len(could)} ({frac*100:.0f}%) settled, cohort P&L ${pnl:+.2f}'
        if frac < 0.80:
            out.append(tag + ' -- <80%, hold')
            ok_all = False
        else:
            out.append(tag)
            ok_all = ok_all and pnl > 0
    return ok_all, '; '.join(out)


def settlement_progress():
    """Latest (resolved, open, done) per cohort.

    In-flight cohorts come from the newest `resolved a/b` line in the log
    (always take the last match).  A `.done` marker is written at the 80%
    trigger and is NOT proof of 100% settlement.  Only a marker whose
    `.done.json` has ``final: true`` (or a legacy marker with a==b and no
    explicit ``final: false``) is shown as complete.
    """
    import glob
    latest = {}
    p = 'logs_post_settle.txt'
    pat = re.compile(r'cohort (\S+): (\d+)/(\d+) resolved')
    if os.path.exists(p):
        for line in open(p, errors='replace'):
            m = pat.search(line)
            if m:
                latest[m.group(1)] = (int(m.group(2)), int(m.group(3)))
    out = []
    for cohort in sorted(latest):
        a, b = latest[cohort]
        date = cohort[:10]
        marker = f'data/post_settle_{date}.done'
        meta_path = marker + '.json'
        meta = {}
        if os.path.exists(meta_path):
            try:
                meta = json.load(open(meta_path))
            except Exception:
                meta = {}
        # The log stops once the 80% report trigger fires; the frozen marker
        # may therefore be newer than the last "resolved a/b" log line.
        mr = meta.get('n_resolved')
        mo = meta.get('n_open')
        if mr is not None and mo is not None and int(mr) > a:
            a, b = int(mr), int(mo)
        if meta.get('final') is True:
            done = True
        elif meta.get('final') is False:
            done = a >= b and b > 0
        else:
            done = os.path.exists(marker) and a >= b and b > 0
        out.append((cohort, a, b, done))
    return out


def main():
    gates = [
        ('G1 final_audit(symmetric)', gate1),
        ('G2 CONCLUSION=FINAL', gate2),
        ('G3 verdict_preflight', gate3),
        ('G4 forward_gate 120h', gate4),
        ('G5 h8s5 model settle', gate5),
        ('G6 favorite-only real settle', gate6),
    ]
    print('=' * 78)
    print(f'LIVE READINESS   {time.strftime("%Y-%m-%d %H:%M:%S")}')
    print('=' * 78)
    results = []
    for name, fn in gates:
        ok, detail = fn()
        results.append((name, ok))
        print(f"  [{'PASS' if ok else 'FAIL'}] {name:<26} {detail}")

    prog = settlement_progress()
    if prog:
        print('\n  external settlement (UMA) progress:')
        for cohort, a, b, done in prog:
            pct = (100.0 * a / b) if b else 0.0
            tag = '  DONE' if done else ''
            print(f'    {cohort}  {a}/{b}  ({pct:.0f}%){tag}')

    all_ok = all(ok for _, ok in results)
    print('\n' + '=' * 78)
    if all_ok:
        print('GO: all six hard gates pass — favorite-only candidate is clear for a small live test.')
    else:
        fails = [n for n, ok in results if not ok]
        print(f'NO-GO: {len(fails)} gate(s) failing -> {", ".join(fails)}')
    print('=' * 78)
    return 0 if all_ok else 1


if __name__ == '__main__':
    sys.exit(main())
