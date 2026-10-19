# PROJECT STATUS — 自动聚合(报告 -> 结论草稿的机器状态)

- generated: 10-19 21:15:30
- CONCLUSION-READY: no — settlement coverage <100% (['2026-10-16T12:00:00Z', '2026-10-17T12:00:00Z', '2026-10-18T12:00:00Z'])
- 已有 fold-in 草稿: finalize_2026-10-16.folded, finalize_2026-10-16.md, finalize_2026-10-17.folded, finalize_2026-10-17.md, finalize_2026-10-18.folded, finalize_2026-10-18.md

## 批次表(batch_summary 原始输出)
```
completed batches: 5

cohort                    symL$     vgL$       ΔL   Δbatch     cov         cap%      crit1 pooled (n, model, market, t)   acc
(symL$/vgL$/ΔL/Δbatch = live at one read, state-anchored, cohorts <= row; cov = settled/total.  Report-time realized is kept in --json only.)
2026-10-14T12:00:00Z    +112.55    +75.65    +36.90   +37.40  136/136   11.96v14.14                                       -    no
2026-10-15T12:00:00Z     +42.99   -151.88   +194.87  +146.33  186/186    13.49v8.84              n=228 0.2144v0.1559 t=4.77   6/6
2026-10-16T12:00:00Z     +71.38   -240.39   +311.77  +130.51  196/203    14.44v6.32               n=48 0.2098v0.1205 t=2.78   6/6
2026-10-17T12:00:00Z    +197.68    +62.84   +134.84  -185.91  184/191   18.88v19.77               n=36 0.1772v0.1748 t=0.08   6/6
2026-10-18T12:00:00Z    -439.73   -380.40    -59.33  -184.26  184/186    9.44v18.41              n=40 0.1272v0.1357 t=-0.37   6/6
  2026-10-14T12:00:00Z: VALUE GATE WINS ON CAPITAL
  2026-10-15T12:00:00Z: Brier 0.0623; dead-won@0.02 4/2509 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-16T12:00:00Z: Brier 0.0627; dead-won@0.02 3/2099 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-17T12:00:00Z: Brier 0.0644; dead-won@0.02 3/1652 locked-lost 0; VALUE GATE WINS ON CAPITAL
  2026-10-18T12:00:00Z: Brier 0.0655; dead-won@0.02 2/1134 locked-lost 0; VALUE GATE WINS ON CAPITAL

CONCLUSION-READY: no -- settlement coverage <100% (['2026-10-16T12:00:00Z', '2026-10-17T12:00:00Z', '2026-10-18T12:00:00Z'])
FINAL-GATE: no -- batches 5/6
```

## 当前本地结算覆盖(state settled;post_settle 触发线见日志)
- 2026-10-14T12:00:00Z: 136/136 (100%)  [.done ✓]
- 2026-10-15T12:00:00Z: 186/186 (100%)  [.done ✓]
- 2026-10-16T12:00:00Z: 196/203 (97%)  [.done ✓;已折叠进结论]
- 2026-10-17T12:00:00Z: 184/191 (96%)  [.done ✓;已折叠进结论]
- 2026-10-18T12:00:00Z: 184/186 (99%)  [.done ✓;已折叠进结论]
- 2026-10-19T12:00:00Z: 2/178 (1%)
- 2026-10-20T12:00:00Z: 0/68 (0%)
- 2026-10-21T12:00:00Z: 0/14 (0%)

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
