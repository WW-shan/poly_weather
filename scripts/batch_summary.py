#!/usr/bin/env python3
"""E-milestone readout: one table across every COMPLETED verdict batch.

Parses data/post_settle_*.txt (only those with a sibling .done marker) into
the numbers that decide the final conclusion:
  * realized+settled for BOTH arms and the delta (audit口径, not eq_wx)
  * the capital-efficiency overlap view
  * criterion 1 pooled (model vs market, paired t)
  * the 6/6 acceptance result and the gate-scorecard Brier / catastrophic rows

Also prints two checks:
  * legacy CONCLUSION-READY: >=4 accepted batches, criterion 1 consistent,
    and symmetric wins the historical A/B batch delta;
  * DEPLOYMENT-READY: the same evidence gates with the operator's explicit
    symmetric-only scope, so the legacy A/B branch remains visible but does
    not block the B desk.

Run: python3 scripts/batch_summary.py [--json out.json]
"""
import os, sys, json, glob, re, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pmlib

RE_ARM = r"data/{arm}\s+realized \$([+-][\d.]+)\s+merge \$([+-][\d.]+)\s+settled \$([+-][\d.]+)"
RE_DELTA = r"value-gate minus symmetric: \$([+-][\d.]+)\s+-> (.+)"
RE_CAP = r"capital view \(overlap window, from ([\d\- :]+)\): ([+-][\d.]+)% vs ([+-][\d.]+)%\s+-> (.+)"
RE_POOL = r"pooled\s+n=\s*(\d+)\s+model ([\d.]+)\s+market ([\d.]+)\s+diff\(model-market\) ([+-][\d.]+)\s+t=\s*([+-][\d.]+)\s+-> (.+)"
RE_ACC = r"ACCEPTED \((\d)/6 acceptance nodes\)"
RE_FINAL_ACC = r"(?im)^\s*FINAL ACCEPTANCE:\s*(.+)$"
RE_BRIER = r"Brier ([\d.]+)\s+\(uniform-prior baseline"
RE_MARK = r"data/shadow\s+mid \$ *([+-][\d.]+)"
LEGACY_C1 = {'2026-10-14T12:00:00Z'}


def _load_state(path):
    st = pmlib.load_json_strict(path)
    if not isinstance(st, dict):
        raise ValueError(f'{path}: state is not an object')
    positions = st.get('positions') or {}
    if not isinstance(positions, dict):
        raise ValueError(f'{path}: positions is not an object')
    return st


def parse_report(text):
    out = {}
    m = re.search(RE_ARM.format(arm='shadow'), text)
    if m:
        out['sym_realized'] = float(m.group(1))
        out['sym_merge'] = float(m.group(2))
        out['sym_settled'] = float(m.group(3))
    m = re.search(RE_ARM.format(arm='shadow_vg'), text)
    if m:
        out['vg_realized'] = float(m.group(1))
        out['vg_merge'] = float(m.group(2))
        out['vg_settled'] = float(m.group(3))
    if 'sym_realized' in out and 'vg_realized' in out:
        out['delta'] = round(out['sym_realized'] - out['vg_realized'], 2)
    m = re.search(RE_DELTA, text)
    if m:
        out['delta_line'] = float(m.group(1))
        out['delta_verdict'] = m.group(2).strip()
    m = re.search(RE_CAP, text)
    if m:
        out['cap_sym_pct'] = float(m.group(2))
        out['cap_vg_pct'] = float(m.group(3))
        out['cap_verdict'] = m.group(4).strip()
    m = re.search(RE_POOL, text)
    if m:
        out['c1_n'] = int(m.group(1))
        out['c1_model'] = float(m.group(2))
        out['c1_market'] = float(m.group(3))
        out['c1_diff'] = float(m.group(4))
        out['c1_t'] = float(m.group(5))
        out['c1_verdict'] = m.group(6).strip()
    def acceptance_value(line):
        if re.search(r"\bNOT\s+ACCEPTED\b", line, re.I):
            return 'no'
        m = re.search(RE_ACC, line, re.I)
        return f"{m.group(1)}/6" if m else 'no'

    finals = list(re.finditer(RE_FINAL_ACC, text))
    if finals:
        # An explicit terminal result is authoritative.  A malformed final
        # line still means "not accepted"; never fall back to an earlier soft
        # in-chain ACCEPTED line.
        out['accept'] = acceptance_value(finals[-1].group(1))
    else:
        # Legacy reports predate the explicit final line.  The LAST acceptance
        # line is authoritative: reports may contain an in-chain ACCEPTED
        # followed by a post-hoc NOT ACCEPTED, or two ACCEPTED lines without a
        # shell-command boundary between them.
        matches = list(re.finditer(
            r'(?im)^\s*(?:NOT\s+)?ACCEPTED\b.*$', text))
        if not matches:
            out['accept'] = 'no'
        else:
            in_chain = [m.start() for m in re.finditer(
                r'(?im)^\s*\$ .*verdict_check\.py.*--in-chain\b.*$', text)]
            last = matches[-1]
            lone_in_chain = False
            if len(matches) == 1 and in_chain:
                start = in_chain[-1]
                next_cmd = text.find('\n$ ', start)
                end = len(text) if next_cmd < 0 else next_cmd
                lone_in_chain = start <= last.start() < end
            out['accept'] = ('no' if lone_in_chain
                             else acceptance_value(last.group(0)))
    m = re.search(RE_BRIER, text)
    if m:
        out['brier'] = float(m.group(1))
    m = re.search(r"min_p 0\.02:\s*dead (\d+)/(\d+) WON, locked-lost (\d+)", text)
    if m:
        out['dead_won_002'] = int(m.group(1))
        out['dead_n_002'] = int(m.group(2))
        out['locked_lost_002'] = int(m.group(3))
    return out


def load_batches():
    out = []
    for txt in sorted(glob.glob('data/post_settle_*.txt')):
        base = txt[:-4]
        if not os.path.exists(base + '.done'):
            continue
        meta = {}
        meta_path = base + '.done.json'
        if os.path.exists(meta_path):
            try:
                meta = pmlib.load_json_strict(meta_path)
                if not isinstance(meta, dict):
                    continue
            except Exception:
                # A corrupt marker cannot prove which cohort/report it belongs
                # to; exclude it rather than letting the final gate count it.
                continue
        tag = os.path.basename(base).replace('post_settle_', '')
        cohort = meta.get('cohort') or tag
        if meta.get('cohort') and str(meta['cohort'])[:10] != tag:
            continue
        try:
            with open(txt, encoding='utf-8') as fh:
                text = fh.read()
        except (OSError, UnicodeError):
            # A directory named *.txt, a permissions error, or invalid UTF-8
            # cannot prove a completed report.  Skip it instead of crashing the
            # whole gate.
            continue
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines or lines[-1] != 'end of report':
            continue
        r = parse_report(text)
        r['report'] = txt
        r['cohort'] = cohort
        r['n_resolved'] = meta.get('n_resolved')
        r['n_open'] = meta.get('n_open')
        r['marker_final'] = meta.get('final') is True
        try:
            marker_res = int(meta.get('n_resolved'))
            marker_open = int(meta.get('n_open'))
        except (TypeError, ValueError):
            marker_res = marker_open = None
        r['marker_terminal'] = (r['marker_final'] and marker_open is not None
                                and marker_open > 0
                                and marker_res == marker_open)
        if marker_res is not None and marker_open is not None and marker_open > 0:
            # Report-time coverage is frozen in the marker.  Current state may
            # have advanced since then; gates must not silently substitute it.
            r['coverage_resolved'] = marker_res
            r['coverage_total'] = marker_open
            r['coverage_pct'] = round(100.0 * marker_res / marker_open, 1)
        out.append(r)
    return out


DEFAULT_PRINTS = ('data/tape/gt.jsonl', 'data/tape/trades.jsonl')


def cohort_batch_pnl(cohort, arms=('data/shadow', 'data/shadow_vg'),
                     prints=DEFAULT_PRINTS, ends=None):
    """(sym, vg) P&L attributed to this cohort's conditions (merge+settle).

    Two corrections this function must carry (both learned the hard way):

    1. The report's "realized" is ERA-CUMULATIVE; its Δ is the cumulative gap,
       not the batch's result.  On 2026-10-17 the cumulative line said
       SYMMETRIC +$201.68 while the batch itself was VALUE GATE +$191.70.
    2. The desk's live events.jsonl still carries replayed-print duplicates
       (found 2026-10-18: 159 groups / 645.87 shares on the main arm), so the
       batch number must come from the print-size-capped replay -- the same
       ledger the conclusions quote (CONCLUSION §1 note).  Live events are
       only the input; repair_replay caps each fill at its print's size.
    """
    import cohort_preview as cp
    import repair_replay as rr
    custom = (ends is not None or prints != DEFAULT_PRINTS
              or arms != ('data/shadow', 'data/shadow_vg'))
    if ends is None:
        if not hasattr(cohort_batch_pnl, '_ends'):
            cohort_batch_pnl._ends = cp.cond_end_map()[0]
        ends = cohort_batch_pnl._ends
    if custom:
        size_maps = rr.print_size_maps(prints)
    else:
        if not hasattr(cohort_batch_pnl, '_size_maps'):
            cohort_batch_pnl._size_maps = rr.print_size_maps(prints)
        size_maps = cohort_batch_pnl._size_maps
    by_cond, by_asset = size_maps
    out = []
    for arm in arms:
        ev = []
        p = os.path.join(arm, 'events.jsonl')
        if not os.path.exists(p):
            raise FileNotFoundError(p)
        for _lineno, event in pmlib.iter_jsonl(
                p, strict=True, require_object=True):
            ev.append(event)
        sp = os.path.join(arm, 'state.json')
        since = int(_load_state(sp).get('started', 0) or 0)
        rep = rr.replay(ev, by_cond, since=since, ends=ends,
                        asset_sizes=by_asset)
        out.append(round(rep['cohort'].get(cohort, 0.0), 2))
    return out[0], out[1]


def cohort_coverage(cohort, arms=('data/shadow', 'data/shadow_vg')):
    """Distinct conditions with an open or settled position in this cohort.

    Settlement is a market-level fact, not an arm-level one.  If either arm
    has the ``settled`` marker, the condition is resolved even when the other
    arm still has an open position (the same aggregation used by
    ``post_settle.cohort_status``).  Counting the first arm only can leave a
    cohort below 100% forever and block the final gate.
    """
    by_cond = {}
    for arm in arms:
        p = os.path.join(arm, 'state.json')
        if not os.path.exists(p):
            raise FileNotFoundError(p)
        st = _load_state(p)
        for c, pos in st.get('positions', {}).items():
            if pos.get('end') != cohort:
                continue
            r = by_cond.setdefault(c, dict(open=False, settled=False,
                                           reopened=False, settled_arm=None))
            has_open = pos.get('yes', 0) > 0 or pos.get('no', 0) > 0
            if has_open:
                r['open'] = True
                if r['settled_arm'] == arm:
                    r['reopened'] = True
            if pos.get('settled'):
                r['settled'] = True
                if has_open:
                    r['reopened'] = True
                r['settled_arm'] = arm
    total = sum(1 for r in by_cond.values() if r['open'] or r['settled'])
    resolved = sum(1 for r in by_cond.values()
                   if r['settled'] and not r['reopened'])
    return resolved, total


def live_cumulative(cohort, arm):
    """Current merge+settle P&L for cohorts up to `cohort`, state-anchored."""
    import cohort_preview as cp
    if not hasattr(live_cumulative, '_c'):
        ends, slugs = cp.cond_end_map()
        evs, anchors = {}, {}
        for a in ('data/shadow', 'data/shadow_vg'):
            p = os.path.join(a, 'events.jsonl')
            rows = []
            if not os.path.exists(p):
                raise FileNotFoundError(p)
            for _lineno, event in pmlib.iter_jsonl(
                    p, strict=True, require_object=True):
                rows.append(event)
            evs[a] = rows
            sp = os.path.join(a, 'state.json')
            anchors[a] = int(_load_state(sp).get('started', 0) or 0)
        live_cumulative._c = (ends, evs, anchors)
    ends, evs, anchors = live_cumulative._c
    total = 0.0
    for e in evs[arm]:
        if e.get('ts', 0) < anchors[arm]:
            continue
        end = ends.get(e.get('cond'))
        if not end or end > cohort:
            continue
        if e.get('ev') == 'merge':
            total += float(e.get('gain') or 0)
        elif e.get('ev') == 'flatten':
            total += float(e.get('pnl') or 0)
        elif e.get('ev') == 'settle':
            total += float(e.get('pnl') or 0)
    return round(total, 2)


def enrich_rows(rows):
    """Fill batch_delta + coverage_pct on rows from load_batches().

    load_batches() only parses the report text; the state-anchored batch delta
    and the live settlement coverage need the event logs.  Gates call this
    themselves so a direct `final_gate(load_batches())` cannot silently see
    None and report a misleading "batches N/6".
    """
    for r in rows:
        if r.get('batch_delta') is None:
            try:
                sy, vg = cohort_batch_pnl(r['cohort'])
                # No events at all -> leave None so legacy rows fall back to
                # the report verdict instead of being "enriched" to a fake 0.
                if abs(sy) + abs(vg) > 1e-9:
                    r['batch_delta'] = round(sy - vg, 2)
            except Exception:
                pass
        if r.get('coverage_pct') is None:
            try:
                res, tot = cohort_coverage(r['cohort'])
                if tot:
                    r['coverage_pct'] = round(100.0 * res / tot, 1)
                    r['coverage_resolved'], r['coverage_total'] = res, tot
            except Exception:
                pass
    return rows


def coverage_complete(row):
    """Strict coverage check that cannot be fooled by display rounding.

    ``coverage_pct`` is rounded to one decimal for the table, so 1999/2000
    displays as 100.0%.  Gates must use the raw resolved/total counts when
    available.
    """
    res, tot = row.get('coverage_resolved'), row.get('coverage_total')
    if res is not None and tot is not None:
        try:
            return int(tot) > 0 and int(res) >= int(tot)
        except (TypeError, ValueError):
            return False
    pct = row.get('coverage_pct')
    # Unknown coverage is not "complete".  A gate must never pass because the
    # state/report reader failed to supply a count.
    if pct is None:
        return False
    try:
        return float(pct) >= 100.0
    except (TypeError, ValueError):
        return False


def conclusion_ready(rows, symmetric_only=False):
    """Evidence-faithful E-milestone gate.

    The 10-14 report predates the in-chain criterion-1 table and the 6/6
    acceptance block, so fields are checked over the batches that CARRY them,
    while still requiring at least 3 batches of criterion-1 evidence and >=4
    completed batches overall.

    ``symmetric_only=True`` is the operator's explicit deployment scope: the
    historical symmetric-vs-value-gate A/B branch is retained as research
    evidence, but a negative batch delta no longer blocks the symmetric desk.
    Coverage, acceptance, criterion-1 and data-completeness checks are NOT
    relaxed.
    """
    enrich_rows(rows)
    if len(rows) < 4:
        return False, f"batches {len(rows)}/4"
    duplicate = duplicate_cohorts(rows)
    if duplicate:
        return False, f"duplicate cohort ({duplicate})"
    nonterminal = [r['cohort'] for r in rows
                   if r.get('marker_terminal') is False]
    if nonterminal:
        return False, f"non-terminal .done marker ({nonterminal})"
    incomplete = [r['cohort'] for r in rows if not coverage_complete(r)]
    if incomplete:
        return False, f"settlement coverage <100% ({incomplete})"
    missing_c1 = [r['cohort'] for r in rows
                  if r['cohort'] not in LEGACY_C1 and 'c1_verdict' not in r]
    if missing_c1:
        return False, f"criterion1 missing in modern batches ({missing_c1})"
    with_c1 = [r for r in rows if 'c1_verdict' in r]
    if len(with_c1) < 3:
        return False, f"criterion1 evidence only in {len(with_c1)}/4 batches"
    # Match final_audit.criterion1_verdict: only a *statistically significant*
    # MODEL BETTER result requires a recheck.  A lowercase
    # "MODEL better but insignificant (|t|<2)" is not a contradiction; treating
    # it as one let a n=12/56 noise sample block the E-milestone forever while
    # final_audit reported the same evidence as passing.
    flips = [r['cohort'] for r in with_c1
             if 'MODEL BETTER' in (r.get('c1_verdict') or '').upper()
             and abs(float(r.get('c1_t') or 0.0)) >= 2.0]
    if flips:
        return False, f"significant MODEL BETTER; recheck required ({flips})"
    bad_acc = [r['cohort'] for r in rows if acceptance_bad(r)]
    if bad_acc:
        return False, f"acceptance not 6/6 ({bad_acc})"
    acc = [r for r in rows if r.get('accept') == '6/6']
    if symmetric_only:
        return True, (f"{len(rows)}/{len(rows)} batches completed; criterion 1 MARKET BETTER in "
                      f"{len(with_c1)}; acceptance 6/6 in {len(acc)}; "
                      "symmetric-only selected (legacy A/B delta not evaluated)")
    # Prefer the state-anchored BATCH delta; the report's delta_verdict is
    # era-cumulative and can disagree with the batch (10-18: cumulative said
    # SYMMETRIC WINS while the batch was VALUE GATE +$189.85).
    d = [r for r in rows if r.get('batch_delta') is not None]
    if d:
        if _iso_cohorts(rows):
            missing_delta = [r['cohort'] for r in rows
                             if r.get('batch_delta') is None]
            if missing_delta:
                return False, f"missing batch delta ({missing_delta})"
        bad = [r['cohort'] for r in d if r['batch_delta'] <= 0]
        if bad:
            return False, f"symmetric does not win the batch delta ({bad})"
        return True, (f"{len(rows)}/{len(rows)} batches completed; criterion 1 MARKET BETTER in "
                      f"{len(with_c1)}; acceptance 6/6 in {len(acc)}; symmetric wins batch delta "
                      f"in {len(d)}")
    d = [r for r in rows if 'delta_verdict' in r]
    if d and not all('SYMMETRIC' in r['delta_verdict'] for r in d):
        return False, "symmetric does not win the audit delta everywhere"
    return True, (f"{len(rows)}/{len(rows)} batches completed; criterion 1 MARKET BETTER in "
                  f"{len(with_c1)}; acceptance 6/6 in {len(acc)}; symmetric wins audit delta "
                  f"in {len(d)}")


# The pre-registered decision set is FIXED: six main batches (10-14..10-19)
# plus two clean robustness batches (10-20/21).  Cohorts after 10-21 must never
# enter the mechanical verdict -- a single stray condition on 10-22 would
# otherwise be read as a "clean batch" and could flip the conclusion to
# "conflict".  Synthetic (non-ISO) cohorts keep the legacy positional behavior
# used by unit tests.
DESIGNATED_COHORTS = [f'2026-10-{d}T12:00:00Z' for d in range(14, 22)]
LEGACY_ACCEPTANCE = {'2026-10-14T12:00:00Z'}


def acceptance_bad(row):
    """True when a batch carries a non-6/6 acceptance result.

    The one pre-acceptance legacy cohort (10-14) is exempt.  Rows without an
    ``accept`` field are synthetic/legacy fixtures only when they belong to
    that cohort; every modern batch must explicitly carry ``6/6``.  A missing
    field on a modern report is a parse failure, not "unjudged".
    """
    cohort = str(row.get('cohort') or '')
    if cohort in LEGACY_ACCEPTANCE:
        return False
    accept = row.get('accept')
    return accept != '6/6'


def _iso_cohorts(rows):
    return bool(rows) and all(str(r.get('cohort', ''))[:2] == '20' for r in rows)


def duplicate_cohorts(rows):
    """Return cohort keys that occur more than once in the completed set."""
    counts = {}
    for row in rows:
        cohort = str(row.get('cohort') or '')
        counts[cohort] = counts.get(cohort, 0) + 1
    return sorted(cohort for cohort, n in counts.items() if n > 1)


def final_gate(rows):
    """Apply CONCLUSION §0-A2 mechanically once all eight batches exist."""
    enrich_rows(rows)
    duplicate = duplicate_cohorts(rows)
    if duplicate:
        return False, f"duplicate cohort ({duplicate})"
    if _iso_cohorts(rows):
        by = {r['cohort']: r for r in rows}
        missing = [c for c in DESIGNATED_COHORTS if c not in by]
        if missing:
            return False, (f"batches {len(DESIGNATED_COHORTS)-len(missing)}/8 "
                           f"(missing {[c[:10] for c in missing]})")
        rows = [by[c] for c in DESIGNATED_COHORTS]
    if len(rows) < 6:
        return False, f"batches {len(rows)}/6"
    nonterminal = [r['cohort'] for r in rows
                   if r.get('marker_terminal') is False]
    if nonterminal:
        return False, f"non-terminal .done marker ({nonterminal})"
    incomplete = [r['cohort'] for r in rows if not coverage_complete(r)]
    if incomplete:
        return False, f"settlement coverage <100% ({incomplete})"
    bad_acc = [r['cohort'] for r in rows if acceptance_bad(r)]
    if bad_acc:
        return False, f"acceptance not 6/6 ({bad_acc})"
    c1 = [r for r in rows if 'c1_verdict' in r]
    flip = [r['cohort'] for r in c1
            if 'MODEL BETTER' in r.get('c1_verdict', '').upper()
            and abs(r.get('c1_t', 0)) >= 2]
    if flip:
        return False, f"criterion 1 MODEL BETTER with |t|>=2 ({flip}); recheck required"
    primary = rows[:6]
    extra = rows[6:]
    deltas = []
    for r in primary:
        d = r.get('batch_delta')
        if d is None:
            return False, f"missing cohort delta ({r['cohort']})"
        if abs(float(d)) <= 1e-9:
            return False, f"zero cohort delta is not a verdict ({r['cohort']})"
        deltas.append((r['cohort'], d))
    sym_n = sum(1 for _, d in deltas if d > 0)
    vg_n = sum(1 for _, d in deltas if d < 0)
    both_vg = all(d < 0 for _, d in deltas[-2:])
    if both_vg and sym_n == vg_n:
        verdict = "门控可能有优势(3:3);实盘前再追加批次或双轨小额"
    elif both_vg:
        verdict = f"追加两批均门控胜,但总比例 {sym_n}:{vg_n};人工复核"
    elif sym_n >= 4:
        verdict = "门控无稳定优势;默认对称"
    else:
        verdict = "方差主导,无法区分;默认对称"
    if extra:
        ed = []
        for r in extra:
            d = r.get('batch_delta')
            if d is None:
                return False, f"missing cohort delta ({r['cohort']})"
            if abs(float(d)) <= 1e-9:
                return False, f"zero cohort delta is not a verdict ({r['cohort']})"
            ed.append(d)
        extra_vg = all(d < 0 for d in ed)
        extra_sym = all(d > 0 for d in ed)
        if extra_vg and '无稳定优势' in verdict:
            verdict = "方差主导,无法区分;干净批次与主 6 批冲突"
        elif extra_sym and '门控可能有优势' in verdict:
            verdict = "方差主导,无法区分;干净批次与主 6 批冲突"
        elif not extra_vg and not extra_sym:
            verdict = "方差主导,无法区分;干净批次自身方向不一致(冲突)"
        else:
            verdict += ";10-20/21 干净批次同向"
    return True, (f"6/6 batches; cohort sym {sym_n} / vg {vg_n}; "
                  f"criterion1 {len(c1)} batches; {verdict}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    rows = load_batches()
    print(f"completed batches: {len(rows)}\n")
    duplicate = duplicate_cohorts(rows)
    if duplicate:
        print(f"WARNING: duplicate cohort report(s): {duplicate}; gates fail closed\n")
    hdr = (f"{'cohort':<22}{'symL$':>9}{'vgL$':>9}{'ΔL':>9}{'Δbatch':>9}{'cov':>8}"
           f"{'cap%':>13}{'crit1 pooled (n, model, market, t)':>40}{'acc':>6}")
    print(hdr)
    print("(symL$/vgL$/ΔL/Δbatch = live at one read, state-anchored, cohorts <= row; "
          "cov = settled/total.  Report-time realized is kept in --json only.)")
    for r in rows:
        cap = (f"{r.get('cap_sym_pct')}v{r.get('cap_vg_pct')}"
               if 'cap_sym_pct' in r else '-')
        c1 = (f"n={r.get('c1_n')} {r.get('c1_model')}v{r.get('c1_market')} t={r.get('c1_t')}"
              if 'c1_n' in r else '-')
        try:
            sy, vg = cohort_batch_pnl(r['cohort'])
            r['sym_cohort'], r['vg_cohort'] = sy, vg
            r['batch_delta'] = round(sy - vg, 2)
            bd = f"{r['batch_delta']:+.2f}"
        except Exception:
            bd = '-'
        try:
            syL = live_cumulative(r['cohort'], 'data/shadow')
            vgL = live_cumulative(r['cohort'], 'data/shadow_vg')
            dL = round(syL - vgL, 2)
            if (r.get('coverage_resolved') is None
                    or r.get('coverage_total') is None):
                res, tot = cohort_coverage(r['cohort'])
                r['coverage_resolved'], r['coverage_total'] = res, tot
                r['coverage_pct'] = round(100.0 * res / tot, 1) if tot else None
            else:
                res, tot = r['coverage_resolved'], r['coverage_total']
            r['sym_live'], r['vg_live'], r['delta_live'] = syL, vgL, dL
            live = f"{syL:>+9.2f} {vgL:>+9.2f} {dL:>+9.2f}"
            cov = f"{res}/{tot}" if tot else '-'
        except Exception:
            live, cov = f"{'-':>9} {'-':>9} {'-':>9}", '-'
        print(f"{r['cohort']:<22}{live}{bd:>9} {cov:>8} {cap:>13}{c1:>40}"
              f"{r.get('accept', '-'):>6}")
    for r in rows:
        extra = []
        if 'brier' in r:
            extra.append(f"Brier {r['brier']}")
        if 'dead_won_002' in r:
            extra.append(f"dead-won@0.02 {r['dead_won_002']}/{r['dead_n_002']} "
                         f"locked-lost {r['locked_lost_002']}")
        if r.get('cap_verdict'):
            extra.append(r['cap_verdict'])
        if extra:
            print(f"  {r['cohort']}: " + "; ".join(extra))
    ok, why = conclusion_ready(rows)
    sym_ok, sym_why = conclusion_ready(rows, symmetric_only=True)
    print(f"\nCONCLUSION-READY (LEGACY A/B): {'YES' if ok else 'no'} -- {why}")
    print(f"DEPLOYMENT-READY (SYMMETRIC-ONLY): {'YES' if sym_ok else 'no'} -- {sym_why}")
    fok, fwhy = final_gate(rows)
    print(f"FINAL-GATE (LEGACY A/B ONLY; NOT B): {'READY' if fok else 'no'} -- {fwhy}")
    print("  note: this FINAL-GATE is the pre-registered 10-14..10-21 rule on "
          "data/shadow vs data/shadow_vg; it is NOT the B forward gate. "
          "Use `python3 scripts/live_combined.py --profile cap1000_atcap3c --check-live-gates` "
          "for the live-money gate. "
          "CONCLUSION-READY also requires every completed cohort to settle and "
          "criterion-1 direction to be consistent.")
    if a.json:
        pmlib.atomic_write_json(
            a.json,
            dict(batches=rows, conclusion_ready=ok, reason=why,
                 symmetric_ready=sym_ok, symmetric_reason=sym_why,
                 scope='legacy-ab+symmetric-only'))
        print(f"-> {a.json}")


if __name__ == '__main__':
    main()
