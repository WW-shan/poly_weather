# PROJECT STATUS — 自动聚合(报告 -> 结论草稿的机器状态)

- generated: 10-31 23:00:00
- CONCLUSION-READY (LEGACY A/B): no — symmetric does not win the batch delta (['2026-10-17T12:00:00Z', '2026-10-18T12:00:00Z', '2026-10-21T12:00:00Z', '2026-10-28T12:00:00Z'])
- DEPLOYMENT-READY (SYMMETRIC-ONLY): **YES** — 15/15 batches completed; criterion 1 MARKET BETTER in 14; acceptance 6/6 in 14; symmetric-only selected (legacy A/B delta not evaluated)
- 已有 fold-in 草稿: finalize_2026-10-16.folded, finalize_2026-10-16.md, finalize_2026-10-17.folded, finalize_2026-10-17.md, finalize_2026-10-18.folded, finalize_2026-10-18.md, finalize_2026-10-19.folded, finalize_2026-10-19.md, finalize_2026-10-20.md, finalize_2026-10-21.md, finalize_2026-10-22.md, finalize_2026-10-23.md, finalize_2026-10-24.md, finalize_2026-10-25.md, finalize_2026-10-26.md, finalize_2026-10-27.md, finalize_2026-10-28.md

## 批次表(batch_summary 原始输出)
```
completed batches: 15

cohort                    symL$     vgL$       ΔL   Δbatch     cov         cap%      crit1 pooled (n, model, market, t)   acc
(symL$/vgL$/ΔL/Δbatch = live at one read, state-anchored, cohorts <= row; cov = settled/total.  Report-time realized is kept in --json only.)
2026-10-14T12:00:00Z    +112.55    +75.65    +36.90   +37.40  136/136   11.96v14.14                                       -    no
2026-10-15T12:00:00Z     +42.99   -151.88   +194.87  +146.33  186/186 -69.77v-103.74               n=251 0.208v0.1551 t=4.65   6/6
2026-10-16T12:00:00Z     -19.73   -320.08   +300.35  +119.02  203/203 -15.58v-18.65               n=60 0.2156v0.1283 t=3.25   6/6
2026-10-17T12:00:00Z    +165.26    +37.79   +127.47  -181.89  191/191  -15.5v-18.48               n=43 0.2126v0.1644 t=1.42   6/6
2026-10-18T12:00:00Z    -472.16   -405.82    -66.34  -183.89  186/186  -15.5v-18.48               n=59 0.1688v0.1461 t=0.98   6/6
2026-10-19T12:00:00Z    -922.30   -877.88    -44.42   +22.50  178/178  -14.3v-12.54                n=32 0.156v0.1497 t=0.19   6/6
2026-10-20T12:00:00Z   -1154.51  -1116.62    -37.89    +4.10  195/195 -52.22v-87.33                n=75 0.1471v0.101 t=2.11   6/6
2026-10-21T12:00:00Z   -1292.18  -1194.77    -97.41   -59.55  125/125 -52.22v-87.34              n=56 0.1783v0.1819 t=-0.14   6/6
2026-10-22T12:00:00Z   -1318.91  -1271.44    -47.47   +49.57  137/137 -52.76v-87.71              n=12 0.1301v0.1626 t=-1.18   6/6
2026-10-23T12:00:00Z   -1480.31  -1454.12    -26.19   +20.02  159/159 -49.88v-82.71                n=46 0.237v0.2049 t=1.05   6/6
2026-10-24T12:00:00Z   -1512.28  -1596.57    +84.29  +108.73  135/135 -49.63v-83.09               n=52 0.1674v0.1445 t=0.89   6/6
2026-10-25T12:00:00Z   -1537.28  -1640.06   +102.78   +13.53    30/30 -45.27v-66.75               n=32 0.2656v0.1701 t=3.07   6/6
2026-10-26T12:00:00Z   -1827.56  -2012.81   +185.25   +82.27  219/219 -51.65v-92.47               n=34 0.1105v0.0466 t=2.07   6/6
2026-10-27T12:00:00Z   -2095.33  -2370.21   +274.88   +89.62  235/235 -64.83v-116.35               n=51 0.2137v0.1626 t=1.82   6/6
2026-10-28T12:00:00Z   -2431.59  -2355.61    -75.98  -350.86  237/237 -71.08v-105.41                 n=39 0.175v0.159 t=0.56   6/6
  2026-10-14T12:00:00Z: VALUE GATE WINS ON CAPITAL
  2026-10-15T12:00:00Z: Brier 0.0681; dead-won@0.02 14/3383 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-16T12:00:00Z: Brier 0.0665; dead-won@0.02 2/609 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-17T12:00:00Z: Brier 0.0665; dead-won@0.02 2/609 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-18T12:00:00Z: Brier 0.0665; dead-won@0.02 2/609 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-19T12:00:00Z: Brier 0.0643; dead-won@0.02 1/259 locked-lost 0; VALUE GATE WINS ON CAPITAL
  2026-10-20T12:00:00Z: Brier 0.0685; dead-won@0.02 20/3351 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-21T12:00:00Z: Brier 0.0685; dead-won@0.02 20/3351 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-22T12:00:00Z: Brier 0.0685; dead-won@0.02 20/3351 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-23T12:00:00Z: Brier 0.0679; dead-won@0.02 16/3351 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-24T12:00:00Z: Brier 0.0679; dead-won@0.02 16/3351 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-25T12:00:00Z: Brier 0.0676; dead-won@0.02 17/3366 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-26T12:00:00Z: Brier 0.0673; dead-won@0.02 14/3354 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-27T12:00:00Z: Brier 0.0681; dead-won@0.02 14/3366 locked-lost 0; SYMMETRIC WINS ON CAPITAL
  2026-10-28T12:00:00Z: Brier 0.0681; dead-won@0.02 14/3379 locked-lost 0; SYMMETRIC WINS ON CAPITAL

CONCLUSION-READY (LEGACY A/B): no -- symmetric does not win the batch delta (['2026-10-17T12:00:00Z', '2026-10-18T12:00:00Z', '2026-10-21T12:00:00Z', '2026-10-28T12:00:00Z'])
DEPLOYMENT-READY (SYMMETRIC-ONLY): YES -- 15/15 batches completed; criterion 1 MARKET BETTER in 14; acceptance 6/6 in 14; symmetric-only selected (legacy A/B delta not evaluated)
FINAL-GATE (LEGACY A/B ONLY; NOT B): READY -- 6/6 batches; cohort sym 4 / vg 2; criterion1 7 batches; 方差主导,无法区分;干净批次自身方向不一致(冲突)
  note: this FINAL-GATE is the pre-registered 10-14..10-21 rule on data/shadow vs data/shadow_vg; it is NOT the B forward gate. Use `python3 scripts/live_combined.py --profile cap1000_atcap3c --check-live-gates` for the live-money gate. CONCLUSION-READY also requires every completed cohort to settle and criterion-1 direction to be consistent.
```

## 当前本地结算覆盖(state settled;post_settle 触发线见日志)
- 2026-10-14T12:00:00Z: 136/136 (100%)  [.done ✓]
- 2026-10-15T12:00:00Z: 186/186 (100%)  [.done ✓]
- 2026-10-16T12:00:00Z: 203/203 (100%)  [.done ✓;已折叠进结论]
- 2026-10-17T12:00:00Z: 191/191 (100%)  [.done ✓;已折叠进结论]
- 2026-10-18T12:00:00Z: 186/186 (100%)  [.done ✓;已折叠进结论]
- 2026-10-19T12:00:00Z: 178/178 (100%)  [.done ✓;已折叠进结论]
- 2026-10-20T12:00:00Z: 195/195 (100%)  [.done ✓;草稿待人工折叠]
- 2026-10-21T12:00:00Z: 125/125 (100%)  [.done ✓;草稿待人工折叠]
- 2026-10-22T12:00:00Z: 137/137 (100%)  [.done ✓;草稿待人工折叠]
- 2026-10-23T12:00:00Z: 159/159 (100%)  [.done ✓;草稿待人工折叠]
- 2026-10-24T12:00:00Z: 135/135 (100%)  [.done ✓;草稿待人工折叠]
- 2026-10-25T12:00:00Z: 30/30 (100%)  [.done ✓;草稿待人工折叠]
- 2026-10-26T12:00:00Z: 219/219 (100%)  [.done ✓;草稿待人工折叠]
- 2026-10-27T12:00:00Z: 235/235 (100%)  [.done ✓;草稿待人工折叠]
- 2026-10-28T12:00:00Z: 237/237 (100%)  [.done ✓;草稿待人工折叠]
- 2026-10-29T12:00:00Z: 217/217 (100%)
- 2026-10-30T12:00:00Z: 186/194 (96%)
- 2026-10-31T12:00:00Z: 3/186 (2%)
- 2026-11-01T12:00:00Z: 0/51 (0%)
- 2026-11-02T12:00:00Z: 0/8 (0%)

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
