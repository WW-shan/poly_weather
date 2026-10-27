#!/usr/bin/env python3
"""Post-verdict finalizer: draft the CONCLUSION/FINDINGS fold-in the moment a
post_settle report lands, so no batch sits un-synthesised.

For every data/post_settle_<tag>.done newer-or-equal than --since, this watcher
(when data/finalize_<tag>.md does not exist yet):
  1. refreshes scripts/batch_summary.py (4-batch table + CONCLUSION-READY)
  2. re-runs the blocking six-node acceptance (verdict_check.py --cohort)
  3. re-runs cohort_preview.py --cohort (final merge/settle split)
  4. writes data/finalize_<tag>.md: the CONCLUSION §2 skeleton filled with the
     audited numbers + the PRE-REGISTERED branch text (CONCLUSION §0-A 第3条 /
     §2 两分支解读) selected mechanically from the audit delta.

The draft is deliberately NOT folded into CONCLUSION.md automatically: it is
the reviewable artifact.  Marker = the draft file's existence (--force redo).

Run: python3 scripts/finalize_watch.py --once
     python3 scripts/finalize_watch.py --watch --interval 1200 --minutes 1440
"""
import os, sys, json, time, glob, subprocess, argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import batch_summary as bs  # noqa: E402  (parse_report reuse; import-safe)

BRANCH_SYM = (
    "**对称胜分支(预注册)**:与已判批次同向 → 累计方向;当 `batch_summary.py` "
    "CONCLUSION-READY=YES 时按 §0-A 写定论(标题改 FINAL),并记录中期观察"
    "(门控曾领先,§86 附注)为何未兑现。"
)
BRANCH_VG = (
    "**门控胜分支(预注册,严格执行,不翻案)**:§0-A 第 3 条不成立 → 按复核流程处理:"
    "①核对本批覆盖率/样本;②记录“A/B 结果由剩仓堆积主导、日间方差大”(§86 附注机制);"
    "③追加 10-18/10-19 两批再评;④实盘决策不变(两边都不上真机门控——差异是方差不是 alpha)。"
)


def load_done_meta(base):
    """Read a post_settle marker, or None when it is not trustworthy.

    Legacy markers without ``.done.json`` are allowed (they predate the
    metadata file).  A present but unreadable/non-object marker, or one without
    a cohort, must never be turned into a finalize draft with guessed metadata.
    """
    p = base + '.done.json'
    if not os.path.exists(p):
        return {}
    try:
        meta = json.load(open(p))
    except Exception:
        return None
    if not isinstance(meta, dict) or not meta.get('cohort'):
        return None
    return meta


def pending(since):
    """post_settle reports with .done, tag >= since, and no draft yet."""
    out = []
    for txt in sorted(glob.glob('data/post_settle_*.txt')):
        tag = os.path.basename(txt).replace('post_settle_', '').replace('.txt', '')
        if tag < since:
            continue
        base = txt[:-4]
        if not os.path.exists(base + '.done'):
            continue
        meta = load_done_meta(base)
        if meta is None:
            continue
        if meta and str(meta.get('cohort') or '')[:10] != tag:
            continue
        try:
            lines = [line.strip() for line in open(txt) if line.strip()]
        except Exception:
            continue
        if not lines or lines[-1] != 'end of report':
            continue
        draft = base.replace('post_settle_', 'finalize_') + '.md'
        out.append((tag, txt, draft))
    return out


def run(cmd, timeout=1200):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or '') + (r.stderr or '')
    except Exception as e:
        return 1, f"(failed to run {cmd}: {e})"


def choose_branch(r):
    """Mechanical branch pick from the BATCH's own delta.

    The report's adjudicate line is ERA-CUMULATIVE (it includes merge P&L from
    cohorts that have not settled yet), so it can disagree with the batch --
    10-18 read "SYMMETRIC WINS" cumulatively while the batch itself was VALUE
    GATE +$189.85 (CONCLUSION §2 / §110).  Prefer the state-anchored batch
    numbers when the caller supplies them; fall back to the parsed report
    numbers only when it does not.
    """
    sym, vg = r.get('batch_sym'), r.get('batch_vg')
    if sym is not None and vg is not None:
        return ('sym', BRANCH_SYM) if sym >= vg else ('vg', BRANCH_VG)
    v = (r.get('delta_verdict') or '')
    if 'SYMMETRIC' in v:
        return 'sym', BRANCH_SYM
    if 'VALUE GATE' in v:
        return 'vg', BRANCH_VG
    sym, vg = r.get('sym_realized'), r.get('vg_realized')
    if sym is not None and vg is not None:
        return ('sym', BRANCH_SYM) if sym >= vg else ('vg', BRANCH_VG)
    return 'unknown', "**(delta 未能解析——人工判读报告后手填)**"


def compose_draft(tag, txt, r, meta, bs_out, acc_out, prev_out, now):
    cohort = meta.get('cohort') or '?'
    # State-anchored batch delta first (see choose_branch): the report's own
    # realized line is era-cumulative and must not drive the branch.
    try:
        batch_sym, batch_vg = bs.cohort_batch_pnl(cohort)
        # No events at all is unknown, not a 0-vs-0 "symmetric win".  Leave the
        # report fallback in place so the draft cannot fabricate a branch.
        if abs(batch_sym) + abs(batch_vg) > 1e-9:
            r = dict(r, batch_sym=batch_sym, batch_vg=batch_vg)
    except Exception:
        pass
    br_key, br_text = choose_branch(r)
    acc = r.get('accept', 'no')
    try:
        res, tot = bs.cohort_coverage(cohort)
        cov = f"{res}/{tot} ({100.0 * res / tot:.1f}%)" if tot else '(no positions)'
    except Exception as e:
        res = tot = None
        cov = f'(unavailable: {type(e).__name__})'
    cap = (f"{r.get('cap_sym_pct')}% vs {r.get('cap_vg_pct')}% → "
           f"{r.get('cap_verdict')}" if 'cap_sym_pct' in r else '(缺失)')
    c1 = (f"n={r.get('c1_n')}, model {r.get('c1_model')}, market {r.get('c1_market')}, "
          f"diff {r.get('c1_diff')}, t={r.get('c1_t')}, 方向 {r.get('c1_verdict')}"
          if 'c1_n' in r else '(缺失——本批未携带池化判据1)')
    L = []
    A = L.append
    A(f"# FINALIZE DRAFT — 批次 {tag}(自动生成;fold-in 前必须人工过一遍)")
    A("")
    A(f"- cohort: `{meta.get('cohort', '?')}` / report: `{txt}` / generated: {now}")
    A(f"- .done.json: n_resolved={meta.get('n_resolved')} "
      f"n_open={meta.get('n_open')} (写 .done 时刻)")
    A(f"- 当前结算覆盖: {cov}; **FINAL 需 100%**")
    if res is not None and tot and res < tot:
        A(f"> **WARNING: 还有 {tot - res} 个条件未结算;本批数值仍是暂定,"
          f"不得写 FINAL。**")
    A(f"- 本批验收(in-chain ACCEPTED): **{acc}**")
    A("")
    A("## 1. CONCLUSION §2 骨架(自动填充值,逐项对照报告原文)")
    A(f"- [x] verdict_check: {acc}  (下方原始输出为准)")
    A(f"- [x] 判据1 池化: {c1}")
    if 'batch_sym' in r:
        A(f"- [x] 本批 cohort Δbatch: sym ${r['batch_sym']} / vg ${r['batch_vg']} / "
          f"Δ ${round(r['batch_sym'] - r['batch_vg'], 2)}  "
          f"(**本批归属;分支以此为准**)")
    A(f"- [x] 报告累计 realized(纪元口径,仅背景): sym ${r.get('sym_realized')} / "
      f"vg ${r.get('vg_realized')} / Δ ${r.get('delta')}  ({r.get('delta_verdict', '-')})")
    A(f"- [x] 资本效率: {cap}")
    A(f"- [x] Brier {r.get('brier', '-')}; dead-won@0.02 "
      f"{r.get('dead_won_002', '-')}/{r.get('dead_n_002', '-')} locked-lost "
      f"{r.get('locked_lost_002', '-')}")
    A("- [ ] 7 条清单复核(§86):ledger/prereg/scorecard/equity/…——见报告正文与下方验收输出")
    A("")
    A(f"## 2. 预注册分支(机械选择: {'对称胜' if br_key == 'sym' else '门控胜' if br_key == 'vg' else '未定'})")
    A("")
    A(br_text)
    A("")
    A("## 3. fold-in 前人工复核清单")
    A("- [ ] 报告覆盖率/样本构成是否异常(与判据1 的 n 对照 CONCLUSION §2 预期)")
    A("- [ ] `batch_summary.py` 已刷新到本批(见下),CONCLUSION-READY 状态记录")
    A("- [ ] FINDINGS 记一段(§编号顺延);CONCLUSION §1 表填本批行、§2 勾选")
    A("- [ ] 若为门控胜分支:把追加 10-18/10-19 两批写进 PLAN(不翻案)")
    A("")
    A("## 4. batch_summary 原始输出")
    A("```")
    A((bs_out or '').strip()[:4000])
    A("```")
    A("")
    A("## 5. verdict_check 原始输出(blocking 六节点)")
    A("```")
    A((acc_out or '').strip()[:4000])
    A("```")
    A("")
    A("## 6. cohort_preview 原始输出(merge/settle 终值)")
    A("```")
    A((prev_out or '').strip()[:2000])
    A("```")
    A("")
    return "\n".join(L)


STATUS_PATH = 'data/finalize_STATUS.md'
READY_PATH = 'data/CONCLUSION_READY.json'

READS_CALENDAR = """- 10-16 报告(自动,80% 结算触发)→ finalize 草稿 → 人工折叠 CONCLUSION §1/§2 + FINDINGS
- 10-17 报告(10-18 午后自动)→ 同上;两批齐 → CONCLUSION-READY 复核(§0-A)
- 10-18 报告(10-19 午后自动)→ 草稿;10-19 报告(10-20 午后自动)→ 草稿
- 10-20/21 干净稳健性批次(预注册;因 10-18/19 books 污染)→ 10-22 前后
- FINAL 门槛:6 批均 100% 结算 + 判据 1 方向 + §0-A2 机械规则;80% 报告只作方向验收
- C4 读数:10-17/18 市结算后跑 nowcast_gain.py(每日摘要已自动)
- C6 变体 + §63.7 queue_replay:10-20 首读(arms_readout / city_pnl / queue_replay)
- C1 非天气 + 全部变体 2 周读:~10-31
- 资金/实盘:仅在 CONCLUSION 改 FINAL 后推进(用户指示:最后做)"""


def read_cohort_coverage(log='logs_post_settle.txt', since=''):
    """Latest (resolved,total,pct) per cohort from the watch log + .done flag.
    Draft flags only apply to batches inside the finalize window (>= since)."""
    import re
    out = {}
    if os.path.exists(log):
        for line in open(log):
            m = re.search(r'cohort (\S+): (\d+)/(\d+) resolved \((\d+)%\)', line)
            if m:
                out[m.group(1)] = dict(res=int(m.group(2)), tot=int(m.group(3)),
                                       pct=int(m.group(4)))
    # The watch log line is frozen at report-trigger time.  For the status table,
    # prefer the current local state markers so a settled batch does not keep
    # showing its old 80% trigger coverage.
    for cohort in list(out):
        try:
            res, tot = bs.cohort_coverage(cohort)
            if tot:
                out[cohort].update(res=res, tot=tot,
                                   pct=int(round(100.0 * res / tot)))
        except Exception:
            pass
    for cohort, d in out.items():
        tag = cohort[:10]
        d['done'] = os.path.exists(f'data/post_settle_{tag}.done')
        if d['done'] and tag >= since:
            d['draft'] = os.path.exists(f'data/finalize_{tag}.md')
            d['folded'] = os.path.exists(f'data/finalize_{tag}.folded')
    return out


def compose_status(now, batch_out, cohorts, drafts, ready, why,
                   sym_ready=None, sym_why=''):
    L = []
    A = L.append
    A('# PROJECT STATUS — 自动聚合(报告 -> 结论草稿的机器状态)')
    A('')
    A(f'- generated: {now}')
    A(f'- CONCLUSION-READY (LEGACY A/B): {"**YES**" if ready else "no"} — {why}')
    if sym_ready is not None:
        A(f'- DEPLOYMENT-READY (SYMMETRIC-ONLY): '
          f'{"**YES**" if sym_ready else "no"} — {sym_why}')
    A(f'- 已有 fold-in 草稿: {", ".join(drafts) if drafts else "(无)"}')
    A('')
    A('## 批次表(batch_summary 原始输出)')
    A('```')
    A((batch_out or '').strip())
    A('```')
    A('')
    A('## 当前本地结算覆盖(state settled;post_settle 触发线见日志)')
    for cohort in sorted(cohorts):
        d = cohorts[cohort]
        if not d.get('done'):
            flag = ''
        elif 'draft' in d:
            if d.get('folded'):
                flag = '  [.done ✓;已折叠进结论]'
            elif d['draft']:
                flag = '  [.done ✓;草稿待人工折叠]'
            else:
                flag = '  [.done ✓;草稿待生成]'
        else:
            flag = '  [.done ✓]'
        A(f"- {cohort}: {d['res']}/{d['tot']} ({d['pct']}%){flag}")
    A('')
    A('## 待办读数日程')
    A(READS_CALENDAR)
    A('')
    return '\n'.join(L)


def write_status(since='2026-10-16'):
    import subprocess as _sp
    now = time.strftime('%m-%d %H:%M:%S')
    rc, out = 0, ''
    try:
        r = _sp.run(['python3', 'scripts/batch_summary.py'], capture_output=True,
                    text=True, timeout=300)
        out = r.stdout or ''
    except Exception as e:
        rc, out = 1, f'(batch_summary failed: {e})'
    lines = out.splitlines()
    m = [l for l in lines if l.startswith('CONCLUSION-READY')]
    ready = bool(m) and 'YES' in m[0]
    why = (m[0].split('--', 1)[1].strip() if m and '--' in m[0] else '?')
    sm = [l for l in lines if l.startswith('DEPLOYMENT-READY')]
    sym_ready = bool(sm) and 'YES' in sm[0]
    sym_why = (sm[0].split('--', 1)[1].strip() if sm and '--' in sm[0] else '?')
    import glob as _g
    drafts = sorted(os.path.basename(f) for f in
                    _g.glob('data/finalize_*') if not f.endswith('STATUS.md'))
    text = compose_status(now, out, read_cohort_coverage(since=since), drafts,
                          ready, why, sym_ready, sym_why)
    with open(STATUS_PATH, 'w') as fh:
        fh.write(text)
    json.dump(dict(ready=ready, reason=why,
                   symmetric_ready=sym_ready, symmetric_reason=sym_why,
                   scope='legacy-ab+symmetric-only',
                   ts=time.strftime('%Y-%m-%d %H:%M:%S')),
              open(READY_PATH, 'w'), indent=1)
    print(f'[{now}] status -> {STATUS_PATH} '
          f'(legacy A/B: {"YES" if ready else "no"}; '
          f'symmetric deployment: {"YES" if sym_ready else "no"})',
          flush=True)
    return ready


def finalize_one(tag, txt, draft, now):
    base = txt[:-4]
    meta = load_done_meta(base)
    if meta is None:
        return 1, 1, 1
    r = bs.parse_report(open(txt).read())
    r['cohort'] = meta.get('cohort') or tag
    day = time.strftime('%Y-%m-%d')
    rc0, bs_out = run(['python3', 'scripts/batch_summary.py', '--json',
                       f'data/snapshots/batch_summary_{day}.json'])
    cohort = meta.get('cohort') or (tag + 'T12:00:00Z')
    rc1, acc_out = run(['python3', 'scripts/verdict_check.py',
                        '--cohort', cohort], timeout=900)
    rc2, prev_out = run(['python3', 'scripts/cohort_preview.py',
                         '--cohort', cohort])
    text = compose_draft(tag, txt, r, meta, bs_out, acc_out, prev_out, now)
    if rc1 != 0:
        text = (f"> **WARNING: blocking verdict_check rc={rc1} — 验收未过或出错,"
                f"折叠前先查报告!**\n\n" + text)
    with open(draft, 'w') as fh:
        fh.write(text)
    return rc0, rc1, rc2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', default='2026-10-16',
                    help='only batches whose tag >= this (default 2026-10-16)')
    ap.add_argument('--watch', action='store_true')
    ap.add_argument('--interval', type=float, default=1200)
    ap.add_argument('--minutes', type=float, default=1440,
                    help='self-terminate after this many minutes (watchdog restarts)')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--once', action='store_true')
    a = ap.parse_args()

    print(f"[{time.strftime('%m-%d %H:%M:%S')}] finalize_watch up; since={a.since} "
          f"watch={a.watch} interval={int(a.interval)}s", flush=True)
    write_status(since=a.since)
    t_end = time.time() + a.minutes * 60
    while True:
        now = time.strftime('%m-%d %H:%M:%S')
        todo = [(t, x, d) for (t, x, d) in pending(a.since)
                if a.force or not os.path.exists(d)]
        if a.watch and not todo:
            print(f"[{now}] waiting for post_settle .done (nothing to finalize)",
                  flush=True)
        for tag, txt, draft in todo:
            print(f"[{now}] finalizing {tag} -> {draft}", flush=True)
            rc0, rc1, rc2 = finalize_one(tag, txt, draft, now)
            print(f"[{now}] {tag}: draft written (batch_summary rc={rc0}, "
                  f"verdict_check rc={rc1}, preview rc={rc2})", flush=True)
        if todo:
            a.force = False
            write_status(since=a.since)
        if not a.watch or a.once or time.time() > t_end:
            if not todo:
                print(f"[{now}] nothing to finalize "
                      f"(waiting for post_settle .done; watch={a.watch})", flush=True)
            break
        time.sleep(a.interval)
    return 0


if __name__ == '__main__':
    sys.exit(main())
