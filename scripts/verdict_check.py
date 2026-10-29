#!/usr/bin/env python3
"""Node-by-node acceptance check for a landed post-settlement verdict report.

PLAN.md's 4g waiting item lists seven checks that turn a generated report into
an accepted verdict.  This script runs the mechanical ones against the report
text (no network, nothing is written), so "did every node do its job?" is one
command instead of an ad-hoc reading:

  1. marker + tail  : .done/.done.json written; report ends with "end of report"
  2. ledger audit   : both arms real=0 stale=0 (the accounting base is sound)
  3. prereg verify  : each selected file scored; the cohort's pre-close rows
                      carry cost/model/market/ACTUAL + Brier(n>0); files frozen
                      after the cohort closed print their exclusion line
  4. adjudicate     : REALIZED TOTAL for both arms + the witnessed A/B verdict
                      lines (capital view, value-gate minus, FIFO)
  5. gate scorecard : calibration + dead-but-WON / locked-lost table present
  6. equity curve   : mid/hist/book marks + stale accounting + both winners
  7. criterion 1    : the frozen model-vs-market table is printed for the manual
                      conclusion (data only -- not auto-judged)

Exit 0 iff nodes 1-6 pass.

  python3 scripts/verdict_check.py [--cohort 2026-10-15T12:00:00Z] [--report PATH]
"""
import os, sys, re, json, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import post_settle
from pmlib import utc_epoch
import pmlib

ARMS = ['data/shadow', 'data/shadow_vg']
ROW_RE = re.compile(r'^  end (\S+)\s+n\s+(\d+)\s+cost \$\s*([+-]?[\d.]+)\s+model \$\s*'
                    r'([+-]?[\d.]+)\s+market \$\s*([+-]?[\d.]+)\s+ACTUAL \$\s*([+-]?[\d.]+)'
                    r'\s+\(pnl\s+([+-]?[\d.]+)\)', re.M)
BRIER_RE = re.compile(r"Brier on our positions' conditions:\s*([\d.]+)\s*\(n=(\d+)")
POSTCLOSE_RE = re.compile(r'post-close rows excluded:\s*(\d+)')
PAIRED_RE = re.compile(r'paired Brier \(same resolved rows\): model ([\d.]+) vs market '
                       r'([\d.]+)\s+n=(\d+)\s+diff\(model-market\)\s*([+-][\d.]+)'
                       r'(?:\s+t=([+-][\d.]+))?'
                       r'\s*->\s*(.+)')
POOLED_RE = re.compile(r'^\s*(?:freeze \S+ \S+ \(lead [\d.]+h\)|pooled)\s+n=\s*(\d+)'
                       r'\s+model ([\d.]+)\s+market ([\d.]+)\s+'
                       r'diff\(model-market\)\s*([+-][\d.]+)'
                       r'(?:\s+t=([+-][\d.]+))?\s*->\s*(.+)$', re.M)
FROZEN_RE = re.compile(r'frozen (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)')
TOTAL_RE = re.compile(r'---> REALIZED TOTAL \(merges\+settled\) \$([+-]?[\d.]+)')
PREREG_MANIFEST = 'data/prereg/SHA256SUMS.txt'


def sections(text):
    """[(cmd, body)] -- run_pipeline writes each step as a '$ cmd' header."""
    out, cur, buf = [], None, []
    for line in text.splitlines():
        if line.startswith('$ '):
            if cur is not None:
                out.append((cur, '\n'.join(buf)))
            cur, buf = line[2:].strip(), []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        out.append((cur, '\n'.join(buf)))
    return out


def with_cmd(secs, needle):
    return [b for c, b in secs if needle in c]


def unregistered_prereg_sections(secs, manifest=PREREG_MANIFEST):
    """Prereg files used by the report that are absent from SHA256SUMS."""
    registered = set()
    with open(manifest, encoding='utf-8') as fh:
        for line in fh:
            parts = line.strip().split(None, 1)
            if len(parts) != 2:
                continue
            rel = parts[1].strip().lstrip('*')
            registered.add(os.path.normpath(os.path.abspath(rel)))
    out = []
    for cmd, _body in secs:
        if 'preregister_settle.py --verify' not in cmd:
            continue
        m = re.search(r'--verify\s+(\S+)', cmd)
        if not m:
            out.append('?')
            continue
        path = m.group(1)
        if os.path.normpath(os.path.abspath(path)) not in registered:
            out.append(path)
    return out


def parse_end(iso):
    parsed = utc_epoch(iso)
    if parsed is None:
        raise ValueError(f'invalid UTC end timestamp: {iso!r}')
    return parsed


def check_marker(cohort, report_path, in_chain=False):
    if in_chain:
        return True, 'skipped in-chain (the .done marker is written after this report)'
    tag = cohort[:10]
    done = f'data/post_settle_{tag}.done'
    if not os.path.exists(done):
        return False, f"{done} missing (chain did not finish)"
    try:
        meta = pmlib.load_json_strict(done + '.json')
    except Exception as e:
        return False, f"{done}.json unreadable: {type(e).__name__}"
    if not isinstance(meta, dict):
        return False, f"{done}.json is not an object"
    if str(meta.get('cohort') or '') != str(cohort):
        return False, (f"{done}.json cohort {meta.get('cohort')!r} "
                       f"does not match {cohort!r}")
    try:
        n_open = int(meta.get('n_open'))
        n_res = int(meta.get('n_resolved'))
    except (TypeError, ValueError):
        return False, f"{done}.json has invalid n_open/n_resolved"
    if n_open < 0 or n_res < 0 or n_res > n_open:
        return False, f"{done}.json has impossible counts {n_res}/{n_open}"
    declared = meta.get('report')
    if declared and os.path.normpath(str(declared)) != os.path.normpath(report_path):
        return False, f"{done}.json report {declared!r} != {report_path!r}"
    if not os.path.exists(report_path):
        return False, f"{report_path} missing"
    text = open(report_path).read()
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        return False, f"{report_path} is empty"
    tail = lines[-1].strip()
    if tail != 'end of report':
        return False, f"report tail is {tail!r}, not 'end of report'"
    pct = 100 * n_res / n_open if n_open else 0
    return True, (f"n_open={n_open} n_resolved={n_res} ({pct:.0f}%); "
                  f"tail: end of report; report {len(text.splitlines())} lines")


def check_ledger(secs):
    bodies = with_cmd(secs, 'ledger_audit.py')
    if not bodies:
        return False, "ledger_audit section missing"
    body = bodies[0]
    if 'ledger audit: OK' not in body:
        return False, "no 'ledger audit: OK' line"
    arms = re.findall(r'^=== (data/\S+):', body, re.M)
    pairs = re.findall(r'real mismatches:\s*(\d+)\s+stale-replay conds:\s*(\d+)', body)
    if len(arms) < 2 or len(pairs) != len(arms):
        return False, (f"arm headers/summary mismatch: {len(arms)} header(s), "
                       f"{len(pairs)} summary line(s)")
    if not {'data/shadow', 'data/shadow_vg'}.issubset(set(arms)):
        return False, f"required arms missing from {arms}"
    bad = [f"{a}: real={r} stale={s}" for a, (r, s) in zip(arms, pairs)
           if int(r) or int(s)]
    if bad:
        return False, "; ".join(bad)
    return True, "; ".join(f"{a}: real=0 stale=0" for a in arms[:2])


def check_prereg(secs, cohort):
    bodies = with_cmd(secs, 'preregister_settle.py --verify')
    if not bodies:
        return False, "no preregister_settle --verify section"
    try:
        unregistered = unregistered_prereg_sections(secs)
    except Exception as exc:
        return False, f'prereg manifest unreadable: {type(exc).__name__}: {exc}'
    if unregistered:
        return False, f'unregistered prereg file(s): {unregistered}'
    end_ts = parse_end(cohort)
    tot_n = tot_model = tot_market = tot_actual = tot_brier_n = 0
    scored, excluded = [], []
    for b in bodies:
        head = re.search(r'pre-registration (\S+)', b)
        name = os.path.basename(head.group(1)) if head else '?'
        fz = FROZEN_RE.search(b)
        lead = (end_ts - time.mktime(time.strptime(fz.group(1), '%Y-%m-%d %H:%M:%S'))) \
            / 3600.0 if fz else None
        n_here = 0
        for m in ROW_RE.finditer(b):
            if m.group(1) != cohort:
                continue
            n_here += int(m.group(2))
            tot_model += float(m.group(4))
            tot_market += float(m.group(5))
            tot_actual += float(m.group(6))
        bm = BRIER_RE.search(b)
        if bm and n_here:
            tot_brier_n += int(bm.group(2))
        if n_here:
            tot_n += n_here
            scored.append(f"{name} n={n_here}"
                          + (f" lead {lead:.1f}h" if lead is not None else ""))
        elif lead is not None and lead < 0:
            exc = POSTCLOSE_RE.search(b)
            if not exc:
                return False, f"{name} froze {abs(lead):.1f}h after close but printed no exclusion"
            excluded.append(f"{name} excl {exc.group(1)}")
    if tot_n == 0:
        return False, "no cohort rows scored in any registration file"
    if tot_model <= 0:
        return False, "model column is empty (no pre-close model snapshot in the sample)"
    if tot_market <= 0:
        return False, "market column is empty"
    if tot_brier_n == 0:
        return False, "no Brier line with n>0"
    # criterion 1's pooled batch form: the chain's criterion1 step must have
    # produced the per-instant + pooled paired table
    c1bodies = with_cmd(secs, 'criterion1.py')
    if not c1bodies:
        return False, "criterion1 pooled section missing"
    if not re.search(r'^\s*pooled\s+n=', c1bodies[0], re.M):
        return False, "criterion1 section has no pooled line (cohort unresolved?)"
    # criterion 1's decisive form: a file that scored rows with market prices
    # must carry the paired model-vs-market Brier (same frozen instant)
    for b in bodies:
        rows = [m for m in ROW_RE.finditer(b) if m.group(1) == cohort]
        if rows and sum(float(m.group(5)) for m in rows) > 0 and not PAIRED_RE.search(b):
            head = re.search(r'pre-registration (\S+)', b)
            return False, (f"no paired model-vs-market Brier in "
                           f"{os.path.basename(head.group(1)) if head else '?'} "
                           f"(criterion 1 cannot be concluded from this file)")
    paired = PAIRED_RE.search(bodies[-1])
    detail = (f"{len(bodies)} file(s); scored n={tot_n} "
              f"(model ${tot_model:.0f} vs market ${tot_market:.0f} vs ACTUAL ${tot_actual:.0f}); "
              f"Brier n={tot_brier_n}"
              + (f"; post-close excluded in {len(excluded)}" if excluded else ""))
    return True, detail


def paired_lines(secs, cohort):
    """Per-file paired model-vs-market Brier as printed inside the report."""
    out = []
    for b in with_cmd(secs, 'preregister_settle.py --verify'):
        head = re.search(r'pre-registration (\S+)', b)
        m = PAIRED_RE.search(b)
        if not m:
            continue
        out.append(dict(file=os.path.basename(head.group(1)) if head else '?',
                        model=float(m.group(1)), market=float(m.group(2)),
                        n=int(m.group(3)), diff=float(m.group(4)),
                        t=float(m.group(5)) if m.group(5) else None,
                        verdict=m.group(6).strip()))
    return out


def check_adjudicate(secs):
    bodies = with_cmd(secs, 'adjudicate.py')
    if not bodies:
        return False, "adjudicate section missing"
    body = bodies[0]
    totals = TOTAL_RE.findall(body)
    if len(totals) < 2:
        return False, f"only {len(totals)} REALIZED TOTAL line(s)"
    if '--- verdict (realized+settled, NOT eq_wx) ---' not in body:
        return False, "verdict block missing"
    mm = re.search(r'value-gate minus symmetric:\s*\$([+-]?[\d.]+)\s+->\s+'
                   r'(VALUE GATE WINS|SYMMETRIC WINS|tie)', body)
    if not mm:
        return False, "A/B verdict line missing"
    try:
        sym_total, vg_total = float(totals[0]), float(totals[1])
        delta = float(mm.group(1))
    except ValueError:
        return False, "A/B totals or delta are not numeric"
    if abs((vg_total - sym_total) - delta) > 0.02:
        return False, (f"A/B delta {delta:+.2f} does not match totals "
                       f"({vg_total:+.2f} - {sym_total:+.2f} = "
                       f"{vg_total - sym_total:+.2f})")
    want = ('VALUE GATE WINS' if delta > 0 else
            'SYMMETRIC WINS' if delta < 0 else 'tie')
    got = mm.group(2).strip()
    if got != want:
        return False, f"A/B verdict {got} contradicts delta {delta:+.2f}"
    cap = re.search(r'capital view \(overlap window[^)]*\):\s*'
                    r'\+?(-?[\d.]+)% vs \+?(-?[\d.]+)%\s*->\s*(.+)', body)
    fifo = body.count('FIFO(2h)')
    if fifo < 2:
        return False, f"FIFO line appears {fifo} time(s), expected 2"
    cap_txt = f"capital {cap.group(1)}% vs {cap.group(2)}% ({cap.group(3).strip()})" \
        if cap else "capital view unparsed"
    return True, (f"symmetric ${totals[0]} vs value-gate ${totals[1]} -> {mm.group(2).strip()}; "
                  f"{cap_txt}")


def check_scorecard(secs):
    bodies = with_cmd(secs, 'gate_scorecard.py')
    if not bodies:
        return False, "gate_scorecard section missing"
    body = bodies[0]
    br = re.search(r'Brier ([\d.]+)\s+\(uniform-prior baseline ([\d.]+)\)', body)
    if not br:
        return False, "Brier line missing"
    if 'catastrophic cases' not in body or 'dead_n' not in body:
        return False, "tail-error table missing (dead-but-WON / locked-lost)"
    nb = len(re.findall(r'DEAD-but-WON', body))
    m02 = re.search(r'^\s*0\.02\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*$', body, re.M)
    if not m02:
        return False, "min_p 0.02 row missing"
    return True, (f"Brier {br.group(1)}; min_p 0.02: dead {m02.group(2)}/{m02.group(1)} WON, "
                  f"locked-lost {m02.group(4)}; {nb} catastrophic row(s) listed")


def check_equity(secs):
    bodies = with_cmd(secs, 'equity_curve.py')
    if not bodies:
        return False, "equity_curve section missing"
    body = bodies[0]
    winners = re.findall(r'equity winner \(([^)]+)\):\s*(\S+)', body)
    if len(winners) < 2:
        return False, "equity winner lines missing"
    missing = []
    for arm in ARMS:
        blk = re.search(r'^=== ' + re.escape(arm) + r'\b.*?(?=^=== |\Z)',
                        body, re.M | re.S)
        if not blk:
            missing.append(f"{arm} block")
            continue
        for needle in ('equity mid', 'equity hist', 'equity CLOB-book'):
            if needle not in blk.group(0):
                missing.append(f"{arm} {needle}")
    if missing:
        return False, "missing: " + ", ".join(missing)
    w = ", ".join(f"{k}: {v}" for k, v in winners)
    return True, f"mid/hist/book marks both arms; winners -> {w}"


def criterion1_table(secs, cohort):
    end_ts = parse_end(cohort)
    out = []
    for b in with_cmd(secs, 'preregister_settle.py --verify'):
        head = re.search(r'pre-registration (\S+)', b)
        fz = FROZEN_RE.search(b)
        rows = [m for m in ROW_RE.finditer(b)
                if m.group(1) == cohort and int(m.group(2)) > 0]
        if not rows:
            continue
        n = sum(int(m.group(2)) for m in rows)
        cost = sum(float(m.group(3)) for m in rows)
        model = sum(float(m.group(4)) for m in rows)
        market = sum(float(m.group(5)) for m in rows)
        actual = sum(float(m.group(6)) for m in rows)
        pnl = sum(float(m.group(7)) for m in rows)
        bm = BRIER_RE.search(b)
        lead = (end_ts - time.mktime(time.strptime(fz.group(1), '%Y-%m-%d %H:%M:%S'))) \
            / 3600.0 if fz else float('nan')
        out.append(dict(file=os.path.basename(head.group(1)) if head else '?',
                        lead=lead, n=n, cost=cost, model=model, market=market,
                        actual=actual, pnl=pnl,
                        brier=float(bm.group(1)) if bm else None,
                        brier_n=int(bm.group(2)) if bm else 0,
                        paired=PAIRED_RE.search(b)))
    return out


def pick_report(cohort=None, report=None):
    if report:
        return report
    tag = (cohort or '')[:10]
    if tag:
        return f'data/post_settle_{tag}.txt'
    done = sorted(f for f in os.listdir('data') if f.startswith('post_settle_')
                  and f.endswith('.done'))
    return 'data/' + done[-1].replace('.done', '.txt') if done else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cohort', default=None)
    ap.add_argument('--report', default=None)
    ap.add_argument('--in-chain', action='store_true',
                    help='run as the report\'s own last step: node 1 (.done) is '
                         'skipped because the marker is written after this report')
    a = ap.parse_args()
    cohort = a.cohort
    if not cohort:
        cands = post_settle.discover_cohorts(ARMS)
        cohort = cands[-1] if cands else None
    report = pick_report(cohort, a.report)
    if not cohort or not report or not os.path.exists(report):
        print(f"verdict check: no report for cohort {cohort or '-'} yet")
        return 1
    text = open(report).read()
    secs = sections(text)
    results = [("1 done & tail", *check_marker(cohort, report, a.in_chain)),
               ("2 ledger audit", *check_ledger(secs)),
               ("3 prereg verify", *check_prereg(secs, cohort)),
               ("4 adjudicate", *check_adjudicate(secs)),
               ("5 gate scorecard", *check_scorecard(secs)),
               ("6 equity curve", *check_equity(secs))]
    print(f"verdict check  cohort={cohort}  report={report}  "
          f"{time.strftime('%Y-%m-%d %H:%M:%S')}")
    fails = 0
    for name, ok, detail in results:
        if not ok:
            fails += 1
        print(f"  [{'ok  ' if ok else 'FAIL'}] {name:<17} {detail}")
    print("  --- criterion 1 raw table (manual conclusion into FINDINGS) ---")
    for r in criterion1_table(secs, cohort):
        print(f"    {r['file']:<44} lead {r['lead']:>5.1f}h  n {r['n']:>3}  "
              f"cost ${r['cost']:>7.2f}  model ${r['model']:>7.2f}  "
              f"market ${r['market']:>7.2f}  ACTUAL ${r['actual']:>7.2f}  "
              f"pnl ${r['pnl']:>+7.2f}  "
              + (f"Brier {r['brier']:.4f} (n={r['brier_n']})" if r['brier'] is not None else "")
              + (f"  paired: model {r['paired'].group(1)} vs market {r['paired'].group(2)}"
                 f" (n={r['paired'].group(3)}, diff {r['paired'].group(4)})"
                 if r['paired'] else ""))
    if a.in_chain:
        print("(in-chain self-check: node 1 runs post-hoc on the .done marker)")
    c1p = with_cmd(secs, 'criterion1.py')
    if c1p:
        print("  --- criterion 1 pooled (model vs market, paired) ---")
        for line in c1p[0].splitlines():
            if re.match(r'^\s*(freeze|pooled)\s', line) or 'NOTE' in line:
                print("  " + line.strip())
    print("ACCEPTED (6/6 acceptance nodes)" if not fails
          else f"NOT ACCEPTED ({fails} failing node(s))")
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
