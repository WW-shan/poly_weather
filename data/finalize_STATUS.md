# PROJECT STATUS — 自动聚合(报告 -> 结论草稿的机器状态)

- generated: 10-23 16:48:32
- CONCLUSION-READY: no — settlement coverage <100% (['2026-10-21T12:00:00Z'])
- 已有 fold-in 草稿: finalize_2026-10-16.folded, finalize_2026-10-16.md, finalize_2026-10-17.folded, finalize_2026-10-17.md, finalize_2026-10-18.folded, finalize_2026-10-18.md, finalize_2026-10-19.folded, finalize_2026-10-19.md, finalize_2026-10-20.md, finalize_2026-10-21.md

## 批次表(batch_summary 原始输出)
```
completed batches: 8

cohort                    symL$     vgL$       ΔL   Δbatch     cov         cap%      crit1 pooled (n, model, market, t)   acc
(symL$/vgL$/ΔL/Δbatch = live at one read, state-anchored, cohorts <= row; cov = settled/total.  Report-time realized is kept in --json only.)
2026-10-14T12:00:00Z    +112.55    +75.65    +36.90   +37.40  136/136   11.96v14.14                                       -    no
2026-10-15T12:00:00Z     +42.99   -151.88   +194.87  +146.33  186/186    13.49v8.84              n=228 0.2144v0.1559 t=4.77   6/6
2026-10-16T12:00:00Z     -19.73   -320.08   +300.35  +119.02  203/203 -15.58v-18.65               n=60 0.2156v0.1283 t=3.25   6/6
2026-10-17T12:00:00Z    +165.26    +37.79   +127.47  -181.89  191/191  -15.5v-18.48               n=43 0.2126v0.1644 t=1.42   6/6
2026-10-18T12:00:00Z    -472.16   -405.82    -66.34  -183.89  186/186  -15.5v-18.48               n=59 0.1688v0.1461 t=0.98   6/6
2026-10-19T12:00:00Z    -922.30   -877.88    -44.42   +22.50  178/178  -14.3v-12.54                n=32 0.156v0.1497 t=0.19   6/6
2026-10-20T12:00:00Z   -1154.51  -1116.62    -37.89    +4.10  195/195 -33.55v-46.89                n=75 0.1471v0.101 t=2.11    no
2026-10-21T12:00:00Z   -1265.85  -1170.15    -95.70   -57.84  123/125 -36.45v-54.37               n=54 0.1571v0.1543 t=0.11    no
  2026-10-14T12:00:00Z: VALUE GATE WINS ON CAPITAL
  2026-10-15T12:00:00Z: Brier 0.0623; dead-won@0.02 4/2509 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-16T12:00:00Z: Brier 0.0665; dead-won@0.02 2/609 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-17T12:00:00Z: Brier 0.0665; dead-won@0.02 2/609 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-18T12:00:00Z: Brier 0.0665; dead-won@0.02 2/609 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-19T12:00:00Z: Brier 0.0643; dead-won@0.02 1/259 locked-lost 0; VALUE GATE WINS ON CAPITAL
  2026-10-20T12:00:00Z: SYMMETRIC WINS ON CAPITAL
  2026-10-21T12:00:00Z: SYMMETRIC WINS ON CAPITAL

CONCLUSION-READY: no -- settlement coverage <100% (['2026-10-21T12:00:00Z'])
FINAL-GATE: no -- settlement coverage <100% (['2026-10-21T12:00:00Z'])
```

## 当前本地结算覆盖(state settled;post_settle 触发线见日志)
- 2026-10-14T12:00:00Z: 136/136 (100%)  [.done ✓]
- 2026-10-15T12:00:00Z: 186/186 (100%)  [.done ✓]
- 2026-10-16T12:00:00Z: 203/203 (100%)  [.done ✓;已折叠进结论]
- 2026-10-17T12:00:00Z: 191/191 (100%)  [.done ✓;已折叠进结论]
- 2026-10-18T12:00:00Z: 186/186 (100%)  [.done ✓;已折叠进结论]
- 2026-10-19T12:00:00Z: 178/178 (100%)  [.done ✓;已折叠进结论]
- 2026-10-20T12:00:00Z: 195/195 (100%)  [.done ✓;草稿待人工折叠]
- 2026-10-21T12:00:00Z: 123/125 (98%)  [.done ✓;草稿待人工折叠]
- 2026-10-22T12:00:00Z: 27/137 (20%)
- 2026-10-23T12:00:00Z: 0/127 (0%)
- 2026-10-24T12:00:00Z: 0/25 (0%)

## 待办读数日程
- 10-16 报告(自动,80% 结算触发)→ finalize 草稿 → 人工折叠 CONCLUSION §1/§2 + FINDINGS
- 10-17 报告(10-18 午后自动)→ 同上;两批齐 → CONCLUSION-READY 复核(§0-A)
- 10-18 报告(10-19 午后自动)→ 草稿;10-19 报告(10-20 午后自动)→ 草稿
- 10-20/21 干净稳健性批次(预注册;因 10-18/19 books 污染)→ 10-22 前后
- FINAL 门槛:6 批均 100% 结算 + 判据 1 方向 + §0-A2 机械规则;80% 报告只作方向验收
- C4 读数:10-17/18 市结算后跑 nowcast_gain.py(每日摘要已自动)
- C6 变体 + §63.7 queue_replay:10-20 首读(arms_readout / city_pnl / queue_replay)
- C1 非天气 + 全部变体 2 周读:~10-31
- 资金/实盘:仅在 CONCLUSION 改 FINAL 后推进(用户指示:最后做)
