# Forward Gate Runbook（2026-10-25）

这是前向 gate 的操作清单。当前裁决以下节为准；旧臂清单保留为历史记录。
它不改变任何预注册阈值，也不授权实盘。

> **2026-11-03 terminal retirement：** 两个 120h paper finalist 已有不可变
> `.fail` marker，不能重启或补样本。lowonly 为 **128 fills / -13.46c /
> realized -$747.44 / `FAIL:fillsrealequnit`**；cap1000 为 **380 fills /
> -3.42c / realized -$125.03 / `FAIL:realequnit`**，两者 coverage 均 100%。
> watchdog 已把两者移出 `ACTIVE_DAEMONS`；当时还有 **10** 个核心/审计进程。
> 历史定义仍保留在 `PROCS` 供复现，但不得由 LaunchAgent 拉起。

> **2026-11-05m 当前边界：** 上述 10 个进程也已退役；watchdog 现在默认只
> 守护 `recorder` 与 `sweeper` 两个数据采集器（watchdog 自身另计，3/3 alive）。
> `gate_watch`、`deadline_ladder_live_audit`、weather shadow 和结算裁决链均不再
> 自动启动。本 runbook 保留为历史 gate 证据，不是当前启动清单。

> **2026-10-29 回撤口径：** 正式 `cashDD` 只由已实现现金事件
> （merge/settle/flatten）计算，未结算浮亏和盘口 mark 不进入 gate。
> `eq_mkt`/last-mid/flat maxDD 只保留为流动性和 stale-book 诊断；历史段落里
> 未标注的 `maxDD` 不得再当作结算现金回撤。

> **2026-10-28 05:xx CST 结论门禁拆分：** `data/CONCLUSION_READY.json`
> 现在同时记录 `ready`（legacy symmetric-vs-value-gate A/B）和
> `symmetric_ready`（B 的 symmetric-only 实盘范围）。当前
> legacy A/B=false（10-17/18/21 的 Δbatch 为负），但
> **symmetric_ready=true**；`live_combined` 只读取后者。B 仍因
> 120h/30d 前向 gate 未过而拒绝真实资金，门槛没有放宽。

> **2026-10-28 价带/资金复核：** q 收紧到 0.85–0.90 或 0.85–0.95
> 都降低 OOS total/edge（8.016c / 6.353c vs baseline 8.463c），
> q 0.80–0.95 保持不变。`$1K at-cap` OOS 为 5.567c/6.346c 且 b23
> 4× 为负；`$5K at-cap` OOS 为 8.692c/10.574c，与 `$7.5K` 基本
> 重合。**$5K 是 at-cap 最小正式测试资金，$1K 只作烟测。**
> 120h/30d gate 不变，仍不上真钱。
>
> **2026-10-28 11:xx CST `$5K` clean-six 完成：** 同口径补齐
> 6 窗 × 2×/4×，2× **+$1,324.15 / 6.954c / 638 fills / 5-of-6**，
> worst last-mid maxDD **$427.42（8.55%）**；4×
> **+$1,021.47 / 7.745c / 367 fills / 6-of-6**，worst maxDD
> **$386.85（7.74%）**。相对 `$7.5K` at-cap clean-six，保留
> **97.4%/97.1%** total 和 **98.5%/98.8%** 单位 edge；绝对回撤几乎
> 不变，`$5K` 的百分比回撤更高。b19 2× 只有 2.895c、b21 2× 为负，
> aggregate 过线不代表每窗都过。12/12 独立审计 0 errors。**仍
> NO-GO；不重启 PID 73832、不改参数、不上真钱。**

> **2026-10-28 11:4x CST `$5K` q-at-cap（watchlist，不晋级）：** 只把
> q sleeve 的 held-NO 补腿抬到 at-cap 3c。clean-six 2×
> **+$1,408.73 / 7.126c / 693 fills / merge +$44.65 / worst maxDD
> $440.19**，4× **+$1,082.41 / 7.910c / merge +$32.55 / worst maxDD
> $385.99**；相对 baseline +$84.58/+$60.94，但逐窗 t 仅
> **1.43/1.31**、95% CI 跨零。OOS 2× **+$394.04 / 8.376c**（edge 低于
> baseline 8.692c），OOS 4× **+$293.74 / 10.005c**（低于 baseline
> +$300.83 / 10.574c）。merge P&L 虽四个 scope 都上升，但 total/edge
> 不稳、clean-six 2× maxDD 反而增加，**q-at-cap 不晋级，主候选保持
> low85 at-cap 3c（b250_atcap3c）**。16/16 payload 独立审计 0 errors。
> 第十轮外部复核（Reddit/HN/公开 5 分钟 split-merge 研究）也支持
> “merge 是库存出口，不是风险归零按钮”；目标自己的 yes_only 累计亏损
> **−$137,749**、8 窗 pair cost > 1 的 572 个条件亏损
> **−$2,123.53**。不因“更多单/更多 merge”放宽 gate；不新增 delay、
> fraction、hold 或 merge-heavy 臂，不改 PID 73832，不上真钱、不上杠杆。

> **2026-10-28 11:5x CST 目标 SELL regime 与最终只读审计：** 全部
> activity windows 显示目标在 2026-08-05 后 **0 SELL**；44 个完整 24h
> 窗口共 366,673 BUY，当前是 buy + MERGE/CONVERSION/REDEEM。早期带
> SELL 的条件与 buy-only 条件的 realized P&L 有选择偏差，不能证明存在
> 缺失的卖出 alpha；**不新增 sell-exit sleeve**。`final_audit.py
> --symmetric-only` 审计快照为 **66 fills / 25 positions**、ledger PASS、
> B fill replay **66 / 0 violations**、51 arms PASS，唯一失败仍是
> **120h gate**。不重启、不改参数、不上真钱。

> **2026-10-28 12:05 CST parity 刷新：** 当前 atcap paper cycle 1521 /
> 68 fills / 26 positions；quote preview **98/98 exact、98/98 kept exact**，
> q_rows 82 / low_rows 16，off-grid/undersized/price-snapped 全 0；
> `audit_fills` **68 / 0 violations**，`ledger_audit` **0 real mismatch /
> 0 dup fill / 0 bad event**；frozen profile/paper config/conclusion ready
> 全 OK，**唯一失败仍是 120h gate**。没有 live fills，成交级 parity 仍
> pending；未重启、未改参数。

> **2026-10-28 05:5x CST 审计对象修正：** `final_audit.py` 的 B
> fill/ledger 检查原先仍指向旧 s150，`--symmetric-only` 报出的
> 124 fills 不是当前 `b250_atcap3c` 的证据。现已从
> `live_combined.PAPER_STATES[LIVE_PROFILE]` 派生审计目录并加回归
> 断言；当前 B fill replay 为 **checked 6 fills / 0 violations**。
> 修正后审计只剩 **120h 前向 gate** 一个失败；paper parity
> **98/98 rows、98/98 kept exact**，config v2 / queue_mult 2.0。

> **2026-10-28 05:xx CST 补腿延迟实验（否决）：** 只改
> `low.pair_complete_min_hold_hours` 的 3h/6h 单变量实验已完成：
> 3h clean-six +$1,315.13（-$44.53，1/6 正，95% CI
> [-$21.40, +$6.56]）且 OOS -$43.13；6h clean-six -$136.51、
> OOS -$42.37；4× 下 3h clean-six -$48.35、OOS -$52.19。24 个修正后
> payload 独立审计 24/24 OK。**不新增 hold-delay 臂，保持无延迟。**
> 补腿 cap-fraction 0.25/0.50/0.75 也只有弱信号：2× all8 最好 +$32.50，
> 4× all8 0.25 为 -$0.86、0.50 为 +$10.32，但 OOS 都 -$7.87；不晋级。
>
> **2026-10-28 数据口径门禁：** 研究 A/B 必须显式使用冻结
> `tape_20261025T1850Z/pyes_ledger.jsonl` + `--mid-hist-mode cycle`。
> `combined_historical_replay.py` 的默认 mid-history 已改为 `cycle`，
> 且 `--gate` 不再允许省略 `--pyes-file`。旧 OOS
> **+$372.98 / +$292.79** 是 book-mode，当前 cycle 基线为
> **+$381.33 / +$303.68**；两者不得混用。`atcap 2c/4c`、`yes24`、
> `YES 0.30–0.50` 的 cycle 重跑已完成，32 个 payload 审计 **32/32、
> 0 errors**；`low90` 等旧目录仍是 book-mode 历史，不作为有效 A/B。
> 完整清单：`data/research/end_horizon/input_mode_audit_2026-10-28.md`。

> **2026-10-27 17:3x CST s250 独立 A/B（当前）：** 剂量实验
> `low250_300_2026-10-27/` 的 54/54 窗独立审计通过。s250 在 120h +72h
> **+$3,592.90 / 6.683c / 4-of-4**，4× **+$3,081.53 / 7.966c / 4-of-4**，
> 72h 8w **6.189c**；s300 绝对额更高但尾部更差，只作上剂量压力。
> s250 shadow 已在 **2026-10-27 17:33:27 CST** 启动（PID 41565），首报价
> **2026-10-27T09:34:38Z / 17:34:38 CST（10 quotes）**；120h gate
> **2026-11-01T09:34:38Z / 17:34:38 CST**，30d gate
> **2026-11-26T09:34:38Z / 17:34:38 CST**，沿用 4.0c / 200 fills / $2K /
> 72h lag。B PID 64448、low200 PID 14974 未重启，仍全部 paper。

> **2026-10-27 17:5x CST s300 上剂量 A/B（当前）：** s300 历史绝对额最高
> （120h +$3,737.50 / 6.793c，4× +$3,377.90 / 8.364c），但 48h/72h edge
> 和尾部不如 s250。已启动独立 shadow（PID 47872），官方首报价
> **2026-10-27T09:49:47Z / 17:49:47 CST（11 quotes）**；120h gate
> **2026-11-01T09:49:47Z / 17:49:47 CST**，30d gate
> **2026-11-26T09:49:47Z / 17:49:47 CST**。与 s250 同参数，只差 low size；
> 不替换 B，不上真钱。

> **2026-10-27 16:3x CST low200 独立 A/B（当前）：** low200 已归档为
> `data/research/end_horizon/low200_2026-10-27/`，27/27 窗独立审计 0
> errors。shadow 已在 16:26:06 CST 启动（初始 PID 14974），首个非零报价
> **2026-10-27T08:28:07Z / 16:28:07 CST（35 quotes）**；配置
> `config_version=2 / queue_mult=2.0 / low_size=200`，与 B 只差 low size。
> 120h gate **2026-11-01T08:28:07Z / 16:28:07 CST**，30d gate
> **2026-11-26T08:28:07Z / 16:28:07 CST**；沿用 4.0c / 200 fills / $2K
> buy / 72h settle lag。B 的 PID 64448 未重启，两个臂都仍是 paper。
> 10-26 已 **219/219 FINAL、验收 6/6**；`final_audit` 仍 NOT READY，
> 剩余为 120h gate 和 criterion-1 方向（10-21/10-22）；不上真钱。

> **2026-10-27 15:xx CST 120h coverage 口径修正（历史，见上方 16:3x 当前）：** 四个冻结 5 天
> 窗口只延后最终 `--settle-cutoff`、成交与策略参数完全不变：baseline
> realized **4.299c / total 3.485c**；+48h **6.009c / 4-of-4**；+72h
> **6.105c / 4-of-4 / 最低 coverage 99.34%**。349 个有成交条件的结算滞后
> p95 **44.6h**、p99 **46.1h**、max **63.0h**。因此 B 的 120h gate 只在
> coverage 上使用 `--settle-lag-hours 72`，把最近 72h 内才到期的仓位视为
> `future_open`；4.0c edge、200 fills、$2K buy、eq>0、maxDD<25% 和 30d
> gate 全部不变，其他臂默认 lag=0。正式 120h/30d 时钟不变，仍未 PASS。
> 低带扩到 0.80–0.90 仍否决：8 窗 **5.13c→4.02c**、OOS
> **7.18c→3.10c**。证据见
> `data/research/end_horizon/b120_settlement_lag_2026-10-27/` 与 FINDINGS §524。

> **2026-10-27 13:0x CST 严格 fail-closed 收尾（历史，见上方 15:xx 当前）：** 结算/报告链和
> 天气缓存已全部拒绝坏 JSON、重复键、非有限值、坏事件行和冲突 endDate。
> 12:56 CST 全量复扫 raw 11,119 / weather 15,249 个 JSON、gt 763,004 /
> trades 133,258 / books 5,984,075 / universe_hist 1,532,102 / p_yes
> 2,204,432 行，全部 0 bad / 0 duplicate key / 0 non-finite / 0 API error /
> 0 crossed book；canonical B 决策账本 0 mismatch / 0 bad event / 0
> duplicate fill。37 窗独立审计 **37/37、0 errors**，聚合结果与冻结 summary
> 完全一致。12:55 CST B paper 为 **92 fills / 29 positions**，报价
> **91/91 exact**，92 笔成交审计 0 违规（62 笔仅能验证 print）；全量回归
> **600 passed**。`final_audit.py` 仍为 **NOT READY（2 项预期失败：120h
> gate 未到期、判据 1 方向不一致）**。仍 **NO-GO、不上真钱、不上杠杆、
> 不改参数**。

> **2026-10-27 10:35 CST 严格解析与当前快照（历史，见上方 13:0x 收尾）：** 数据扫描器、账本/
> 成交审计器和 37 窗证据聚合器已全部切到严格 JSON 解析。10:35 CST 全量
> 复扫 raw 11,074 / weather 15,149 个 JSON、gt 754,343 / trades 131,148 /
> books 5,934,495 / universe_hist 1,514,507 / p_yes 2,191,437 行，全部
> **0 bad / 0 duplicate key / 0 non-finite / 0 API error / 0 crossed book**；
> canonical B 决策账本 0 real/stale mismatch、0 bad event、0 duplicate fill。
> `audit_replay.py` 37/37、0 errors；全量回归 **569 passed**。10:30 CST 的
> B paper 快照为 **46 fills / 18 positions**，只读预览为 **77/77 行 exact**，
> 46 笔成交审计 0 违规（11 笔报价区间已裁剪，仅能验证 print）。当前快照在
> `data/research/end_horizon/paper_live_parity_current_2026-10-27.json`；
> 冻结证据中的 06:42、3 fills / 7 行快照保留为历史。`final_audit.py` 仍为
> **NOT READY（2 项：live forward gates、live conclusion ready）**。
> 仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

> **2026-10-27 最终证据清理（历史）：** B 的权威历史证据改为
> `data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/`。
> strict 120h **1,794 fills / +$1,772.39 / 4.299c / 4-of-4**；strict 8 窗
> **-$388.68 / 3-of-8 / 0.115c / maxDD $1,029.67**；strict OOS
> **-$154.11 / 0-of-3 / maxDD $679.09**；48h 8 窗 **+$1,015.40 / 5.130c /
> 7-of-8**、OOS **+$307.03 / 7.184c / 3-of-3**；72h 8 窗 **+$1,168.96 /
> 5.906c / 7-of-8**、OOS **+$332.64 / 7.783c / 3-of-3 / 100%
> coverage**。37/37 独立审计 0 错，并新增 exact quote-book、resolution
> coverage 和逐周期 fresh-book maxDD 独立重建；Gamma winner、closedTime、
> cache、sidecar、frozen endDate 与回放 settled map 另做独立对账；范围已从
> 349 个有成交条件扩到全部 **8,408/8,408** 个回放 settled 条件，0 错误。
> 上一版 resolutionfix
> 证据隔离到 `_quarantine_2026-10-27/pre_settlementfix/`；gracesettle 在
> `_quarantine_2026-10-27/pre_resolutionfix/`，tickprovenance 在
> `_quarantine_2026-10-27/pre_gracesettle/`。旧 1x B paper 账本隔离到
> `_quarantine_2026-10-27/pre_queue_mult_1x/`，新 B paper 于 03:16:55 CST
> 以 `queue_mult=2.0 / config_version=2` 从空账本启动，`paper_config_ok=true`
> 且报价行 parity exact。新账本目前 **34 fills / 13 个持仓**，10:05 CST
> 的预览为 **93/93 行 exact**；`final_audit.py` 为 **NOT READY（2 项失败：
> live forward gates、live conclusion ready）**，B fill replay 已 PASS。
> 120h/30d 前向 gate 与 `CONCLUSION_READY` 仍未过；全量回归 **563
> passed**。仍 **NO-GO、
> 不上真钱、不上杠杆、不改参数**。

## 2026-10-25 17:xx 历史裁决（数字已被上文替代）

> **2026-10-26 paper-arrival supersession:** the historical P&L numbers in this
> runbook predate the clean frozen tape and all paper/live parity fixes,
> including causal tick lookup, quote-then-settle ordering, and one post-print
> merge pass, and the paper desk's 2h print-arrival rule.  They are historical
> hypotheses only.  Current B evidence is
> `data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/`:
> strict 120h **1,794 fills / +$1,772.39 / 4.299c / 4-of-4**; strict 8w
> **-$388.68 / 3-of-8**; 48h 8w **+$1,015.40 / 5.130c / 7-of-8**; 48h OOS
> **+$307.03 / 7.184c / 3-of-3**; 72h 8w **+$1,168.96 / 5.906c / 7-of-8**;
> 72h OOS **+$332.64 / 7.783c / 3-of-3 / 100% coverage**.  The prior tickcausal
> run is quarantined under `pre_paper_arrival/`; 8 unique gt-only fill sweeps
> (27 payload fills) were provably >2h late and absent from real-time
> `trades.jsonl`.  Forward gate dates and the NO-GO rule are unchanged.
>
> **Universe correction:** the evidence now uses the full 7,091-condition
> highest-temperature universe, matching the paper/live desk, instead of the
> old 5,954 allow-list.  All 1,137 additional conditions first appear after
> 2026-10-23T16:30Z; only the three 10-23->24 OOS payloads changed (+2 sweeps,
> +6 payload fills).  The old allow-list evidence is in
> `_quarantine_2026-10-26/pre_fulluniverse_2026-10-26/`.

> **2026-10-27 tick/cash supersession（历史，已被 grace-settle 替代）:** the 37-window replay was rerun from
> the same frozen inputs after fixing final-cutoff settlement cash accounting
> and maker quote-tick provenance.  All 37 economic payloads are unchanged;
> 23/37 windows have a corrected end-of-run `cash` field.  The independent
> audit now reconciles cash and remains **37/37, 0 errors**.  Current evidence
> at that time was `final_audit_2026-10-27_frozen_tickprovenance/`; it was
> superseded first by gracesettle (now under `pre_resolutionfix/`) and then by
> the settlement-fixed tree; resolutionfix is under `pre_settlementfix/`.
> Forward gate dates and NO-GO are unchanged.

> **2026-10-26 19:26 CST gate recheck:** 10-23/10-24/10-25 are 159/159,
> 135/135 and 30/30; settlement coverage is 100%.  `final_audit.py` is
> **NOT READY with 4 failures**: live forward gates (120h not passed), live
> paper config (B has no config fingerprint and is still 1x), live conclusion
> ready (criterion-1 direction inconsistent on 10-21/10-22), supervision
> (noncanonical B argv).  The prereg gap is fixed: B was frozen before the
> 10-26 close with 34 model+market rows and a manifest hash; the CLOB probe
> now passes.  `verdict_preflight.py` reports only supervision.  `FINAL-GATE`
> is now explicitly labeled
> **LEGACY A/B ONLY; NOT B**; it is computed from legacy `data/shadow` /
> `data/shadow_vg` arms with 166 / 156 oversize groups.  No real money.

> **2026-10-26 13:4x queue parity guard（历史，已于 10-27 修复）:** the
> 37-window B evidence uses `queue_mult=2.0`, but the then-running B paper PID
> 88917 was launched without `--queue-mult` and used 1.0.  That process and
> ledger are now stopped and quarantined under `pre_queue_mult_1x/`; the clean
> B paper PID 64448 runs at 2.0 with `config_version=2` and
> `paper_config_ok=true`.  A legacy state without a config fingerprint may
> only be adopted at the historical 1x default; B's 2x restart used a fresh
> state directory.

- 当前有三个待前向裁决的候选：`shadow_combined_q200h2_low_s100_8095`、
  `shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095`，以及新的
  `shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095`。
- q200h2+low s100：8 窗实际共享引擎 **+$1,914.02 / 5.65c**；三日已结算
  子集仅 **+$8.85 / 0.12c**，10-23 已结算子集 **−$185.88 / −5.17c**，
  且仍有 **$1,246.30** 未结算。旧 +$2,610 是事后合并 fill log，作废。
- tail5：8 窗 **+$1,218.67 / 10.66c**；三日已结算子集 **+$133.26 /
  4.55c**、3/3 正，但 10-23 仍有 **$577.40** 未结算。绝对额较低，尾部更轻。
- 新 B（当前冻结磁带口径）：严格 120h **1,794 fills / +$1,772.39 /
  4.299c / 4-of-4**，maxDD $1,619.20、maxinv $5,388.97、未决成本
  $13,589.72；严格 8 窗 headline **-$388.68 / 3-of-8**，48h 8 窗
  **+$1,015.40 / 5.130c / 7-of-8**。120h 窗口内结算 455 次、释放成本
  $26,341.00；旧 hold-to-cutoff 的 1,271 fills / 6.750c 不再是当前口径。
- **OOS 口径警告：** 当前严格 cutoff-end OOS 为 **-$154.11 / 0-of-3**
  （189 fills，未决成本 $3,442.88）；48h 宽限 OOS **+$307.03 / 7.184c /
  3-of-3**、72h 宽限 OOS **+$332.64 / 7.783c / 3-of-3** 只是结算宽限
  敏感性，不是 120h 已实现。24h 窗口对 B 太短，
  正式裁决仍看 120h/30d 前向 gate。
- **执行 parity：** 2026-10-27 10:05 CST 的只读复核中，
  `combined_live_preview.py --profile b` 与 B 影子活动报价 **93/93 行完全
  一致**，missing/extra 0/0，off-grid/undersized/price-snapped 0/0，预算与
  事件 cap PASS；`live_combined.py --profile b --show-config` 参数一致。
  `_mid_hist` 已随 paper state 持久化，dry-run 复用 paper 历史；fill-level
  前向 parity 仍待真实 live 成交样本。
- 当前 strict 120h due coverage 为 **77.75%–97.93%**；48h 8 窗
  **50.76%–100%**、OOS **89.31%–100%**；72h 8 窗 **90.74%–100%**、
  OOS **100%–100%**。
  `settlement_coverage=1.0` 只表示没有到期未决仓位，不等于完整结算。
- 两个臂都继续运行、不改参数、不重启。120h gate：q200 **2026-10-30
  03:49 CST**，tail5 **2026-10-30 15:10 CST**（首报价 07:10Z）；30d gate：
  **2026-11-24 03:49 / 15:10 CST**。仍 **NO-GO，不碰真钱**。
- B 臂旧 1x/mixed-config 账本已于 2026-10-27 03:16:55 CST 停止并隔离；新 B
  使用空账本、`queue_mult=2.0 / config_version=2`。官方起点重置为新账本
  首个非零报价 **2026-10-26T19:17:25Z / 2026-10-27 03:17:25 CST**
  （旧起点 2026-10-25T10:27:03Z 仅作历史）。120h gate
  **2026-10-31T19:17:25Z / 2026-11-01 03:17:25 CST**，30d gate
  **2026-11-25T19:17:25Z / 2026-11-26 03:17:25 CST**。B 使用
  **$7.5k cash-only cap，不加杠杆**；若最终选它，账户建议 $10k 自有现金，
  先保留 25% 结算缓冲。
- 下面的旧臂清单是历史研究记录，不再全部视为“当前主线”；任何臂都不能
  绕过自己的 120h/30d gate。

## 历史前向臂清单（保留）

- 主前向：`shadow_h12q200m3c500_8095`（q200 queue1+sticky）
- 独立对照：`shadow_h12q200m3c500d100_8095`（再加 depth100）
- 六条 forward3：`h8l3j100/20`、`h8l3f100/50/20`、`h8tier`
- 独立低容量 hedge：`shadow_h12q200m3c500h3_8095`（3c）、
  `shadow_h12q200m3c500h2_8095`（2c）
- 独立低带容量：`shadow_low24_48_8085_8095`（NO 0.80–0.85、24–48h）
- 低带 2c 补腿 A/B：`shadow_low24_48_8085_h2_8095`（只加
  `--hedge-yes --min-edge 0.02`）
- 低带 2c 补腿 size30 A/B：`shadow_low24_48_8085_h2_s30_8095`
  （与 h2 只差 size/fav-size 20→30）
- 低带 2c 补腿 size100 A/B：`shadow_low24_48_8085_h2_s100_8095`
  （与 h2 只差 size/fav-size 20→100、exposure 3000→7500）
- 共享库存组合前向：`shadow_combined_q200h2_low_s100_8095`
  （q200 h2 + 低带 s100，同一 $7,500 暴露 / $500 事件 cap / 300 条件上限）
- **新共享库存主候选**：`shadow_combined_q200h2_low_m3_s150_8095`
  （q200 h2 不变；低带 min-edge 3c、size150；同一 $7,500 / $500 / 300 条件）
- **单位 edge 前向 A/B**：`shadow_combined_q200_8090_low_m3_s150_8095`
  （只把 q 的 `max-leg 0.95 -> 0.90`，其余同 m3 s150）
- **容量 A/B（full-q）**：`shadow_combined_q200h2_low_s300_c1000_8095`
  （只把低带 size 150→300、事件 cap $500→$1000，其余同 m3 s150）
- **容量 A/B（q8090）**：`shadow_combined_q200_8090_low_s300_c1000_8095`
  （q8090 + 同样的低带 s300/$1000 容量包）
- **目标价带 A/B**：`shadow_combined_q8590_low_s300_c1000_8095`
  （q 只做 0.85–0.90，低带 s300/$1000；八窗 10.45c / 8-of-8）
- **分配 A/B（q25 + low-first）**：
  `shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095`
  （q size25、低带优先；八窗 12.31c、事件下界 8.59c、strict 下界过目标 upper）
- **长期先验 A/B（q200 + low-first）**：
  `shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095`
  （q200、低带优先；八窗 10.84c、2× 11.86c、目标先验重估约 8.04c）
- **小尾段 q 分层 A/B**：`shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095`
  （q 0.85–0.88 base size 10；0.88–0.90 size 200；0.90–0.92 premium 67；
  八窗 715 fills / +$2,508.29 / 11.16c / 8-of-8；2× 480 fills / 11.92c。
  10-22 OOS 的增量只有 +$0.72，故这是证伪臂，不替换 q8892）
- **最小尾段 q 剂量 A/B**：`shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095`
  （q 0.85–0.88 base size 5；八窗 675 fills / +$2,508.84 / 11.43c / 8-of-8；
  2× 464 fills / +$2,176.39 / 12.14c；与 base10 构成 live A/B）
- **最小可执行高带尾部候选**：
  `shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095`
  （base5 q 分层 + 5 股 q 0.92–0.95 尾仓 + low m3 s150 / $500；
  四窗 335/356/352/319、4/4、+$3,242.56 / 10.99c；3× FIFO 仍 4/4；
  精确 sleeve 30d P(<4c)=4.78%。tail1–4 因 min_size=5 不可执行。）
- 低带、fair-value、nowcast 事件、max24/max48、盘口/时间过滤均不晋级

**Tail5 实盘 parity（只读，2026-10-25）：** 实盘入口是
`scripts/live_combined.py`，不是旧的单 sleeve `live.py`。先跑以下只读命令；
`row_parity.exact` 必须为 `true`，且 `budget_ok/event_cap_ok` 必须为
`true`，才可进入 dry-run：

```bash
python3 scripts/live_combined.py --show-config
python3 scripts/combined_live_preview.py \
  --state-dir data/shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095
python3 scripts/live_combined.py \
  --shadow-state data/shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095 \
  --no-merge --no-redeem
```

实盘在挂单前预扣 $500 城市-日期 cap；影子盘在 fill 时扣。cap 溢出时实盘
会缩量/丢弃少量报价，这是有意的真实执行保护，不是参数漂移。该 parity
**不解除 gate**，tail5 仍等 120h/30d。

## 时间点（CST）

| 时间 | 动作 |
|---|---|
| 2026-10-27 20:00 | 低带 settle cutoff；重跑 10-20/21 剩余未决条件（watchlist，不晋级） |
| 2026-10-28 20:30 | 六条 forward3 的 120h gate |
| 2026-10-29 10:09 | q200 的 120h gate |
| 2026-10-29 11:37 | d100 的 120h gate |
| h2/h3 首个非零报价后 120h | 预计 **2026-10-30 08:xx**，逐臂独立判定 |
| 2026-11-22 20:30 | forward3 的 30 天 gate |
| 2026-11-23 10:09 / 11:37 | q200/d100 的 30 天 gate |
| h2/h3 首个非零报价后 30 天 | 预计 **2026-11-24 08:xx**，逐臂独立判定 |
| low24_48_8085 首个非零报价后 120h/30d | **2026-10-30 00:56 / 2026-11-24 00:56**，独立判定 |
| low24_48_8085_h2 首个非零报价后 120h/30d | **2026-10-30 01:15 / 2026-11-24 01:15**，独立判定 |
| low24_48_8085_h2_s30 首个非零报价后 120h/30d | **2026-10-30 02:08 / 2026-11-24 02:08**，独立判定 |
| low24_48_8085_h2_s100 首个非零报价后 120h/30d | **2026-10-30 02:34 / 2026-11-24 02:34**，独立判定 |
| combined_q200h2_low_s100 首个非零报价后 120h/30d | **2026-10-30 03:49 / 2026-11-24 03:49**，独立判定 |
| combined_q200h2_low_m3_s150 首个非零报价后 120h/30d | **2026-10-30 04:54 / 2026-11-24 04:54**，独立判定 |
| combined_q200_8090_low_m3_s150 首个非零报价后 120h/30d | **2026-10-30 05:08 / 2026-11-24 05:08**，独立判定 |
| combined_q200h2_low_s300_c1000 首个非零报价后 120h/30d | **2026-10-30 07:00 / 2026-11-24 07:00**，独立判定 |
| combined_q200_8090_low_s300_c1000 首个非零报价后 120h/30d | **2026-10-30 07:00 / 2026-11-24 07:00**，独立判定 |
| combined_q8590_low_s300_c1000 首个非零报价后 120h/30d | **2026-10-30 07:47 / 2026-11-24 07:47**，独立判定 |
| combined_q8590_low_s300_c1000_q25_lowfirst 首个非零报价后 120h/30d | **2026-10-30 08:54 / 2026-11-24 08:54**，独立判定 |
| combined_q8590_low_s300_c1000_q200_lowfirst 首个非零报价后 120h/30d | **2026-10-30 09:10 / 2026-11-24 09:10**，独立判定 |
| combined_q8892_low_s300_c1000_q200_lowfirst 首个非零报价后 120h/30d | **2026-10-30 09:47 / 2026-11-24 09:47**，独立判定 |
| combined_q3tier_b10_low_s300_c1000_lowfirst 首个非零报价后 120h/30d | **2026-10-30 10:57 / 2026-11-24 10:57**，独立判定 |
| combined_q3tier_b5_low_s300_c1000_lowfirst 首个非零报价后 120h/30d | **2026-10-30 11:24 / 2026-11-24 11:24**，独立判定 |
| combined_qbase5_tail5_low_m3_s150_lowfirst 首个非零报价后 120h/30d | **2026-10-30 15:10 / 2026-11-24 15:10**，独立判定 |

## 10-23→24 正式 OOS（自动）

预注册：`data/research/end_horizon/prereg_oos_1023_1024_2026-10-25.json`。
低带 sleeve 是 24–48h，在 10-23→24 窗口内可持有到 10-25T12Z，因此必须
等 **`2026-10-24T12:00:00Z` 与 `2026-10-25T12:00:00Z` 两个 cohort 各自**
的全 highest universe 真实 0/1 覆盖达到 **95%**，才自动回放
base5/base10/q8892 的 1×/2×（缺任一 cohort 都 fail closed）：

```bash
python3 scripts/oos_watch.py --poll 600
```

`gate_watch` 过去曾纳入主 `watchdog.py` 的 `ACTIVE_DAEMONS`；自
**2026-11-05m** 起已随终止 gate 研究退役，当前不得恢复为常驻进程。
`oos_watch` 已完成并从当前 active set 退役；如需人工复核，只能使用下面的
单次命令。OOS 写 `done.json` 后 supervisor 会跳过它；历史 `gate_watch`
曾持续轮询终态 marker。2026-10-25 的 14 臂历史运行态已被后续退役取代。

输出目录：`data/research/end_horizon/oos_1023_1024_2026-10-25/`；全部六次
回放成功后才写 `done.json`。2026-10-26 19:48 CST 已把六份非因果明细
（固定未来 `settle_cutoff`）移入
`data/research/_quarantine_2026-10-26/oos_noncausal_2026-10-26/`。一个已在
运行的 watcher 于 20:12 CST 完成后又写回同一批非因果文件，20:14 CST 已把
这批重跑副本和两份 `done.json` 一并隔离；活跃目录只保留不含任何 OOS 指标的
marker，65 秒观察后未再次生成。这些明细不是 gate 证据。若需人工单次检查覆盖：

```bash
python3 scripts/oos_watch.py --once --no-refresh
```

不得在看到 OOS 后修改运行中参数；结果只作为独立时间外证据。

## 每次 gate 前先跑

```bash
python3 scripts/forward_gap_report.py --since 2026-10-24T04:30:47Z
python3 scripts/cohort_coverage.py --family highest \
  --end 2026-10-22T12:00:00Z --end 2026-10-23T12:00:00Z \
  --end 2026-10-24T12:00:00Z
python3 scripts/ledger_audit.py --state-dir data/shadow_h12q200m3c500_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_h12q200m3c500d100_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q200h2_low_s100_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q200h2_low_m3_s150_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q200_8090_low_m3_s150_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q200h2_low_s300_c1000_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q200_8090_low_s300_c1000_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q8590_low_s300_c1000_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095
python3 scripts/ledger_audit.py --state-dir data/shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095
python3 scripts/forward_band_report.py --since 2026-10-24T02:09:43Z \
  --json data/snapshots/forward_band_q200_120h.json \
  data/shadow_h12q200m3c500_8095
python3 scripts/forward_band_report.py --since 2026-10-24T03:37:32Z \
  --json data/snapshots/forward_band_d100_120h.json \
  data/shadow_h12q200m3c500d100_8095
```

- `forward_h12_gate.py --run` 会自动把同一份价带报告追加到 gate 输出，
  并写 `<arm>_<stage>_bands.json`；上面的命令用于 gate 前人工预检。
- 全 universe 覆盖和 legacy 持仓覆盖是不同口径；不得混用。
- 未决仓位不得用 mark、近 0/1 或假 0/1 结算。
- `forward_band_report.py` 的 `settle_c` 只含真实 0/1 结算，不含 MERGE；
  未决仓位只报成本，不用 mark 补齐。120h 裁决必须同时看价带 edge 和 fill 数。
- 前向窗口中途不 prune、不重启、不改参数；出现 ≥90s 缺口按既定规则记录/归档。
- **q200/d100 的 `quotes 0` 在 09Z–00Z 是预期**：事件 12Z 结束，
  `3–12h` 窗口只在每天 00Z–09Z 有报价；不要因空闲重启。

## 120h 门（逐臂独立）

```bash
python3 scripts/forward3_gate.py --run   # 六条 forward3，10-28 20:30 CST 后
python3 scripts/forward_h12_gate.py --run # 九条 h12，10-29 后逐臂判定
python3 scripts/gate_watch.py --poll 600  # 常驻：自动跑所有到期 120h/30d
```

`gate_watch.py` 只调用已有的冻结 gate runner；已有 PASS/FAIL marker 会
跳过。它不会改臂参数或阈值。运行日志 `logs_gate_watch.txt`，PID
`data/forward_h12/gate_watch.pid`（运行文件不提交）。

门槛：unit **≥3.83c/股**、fills **≥200**、买入 **≥$2K**、真实结算覆盖
**≥95%**、realized>0、eq_mkt>0、cashDD<25% cap。

**Live FIFO 校准（2026-10-25 13:0x）：** 匹配 allow-list/print tape 后，
q200 为历史 1× 的 **1.90×** 队列、d100 为 **2.00×**，不是 4–5×。
base5 的 2× 容量为 **290 fills/120h**，4× 为 **204/120h**。因此 fill 门
风险下降，但这不是 P&L/结算证据，低带也未校准；仍按原门槛和真实成交
判定，不得提前放行。详见 FINDINGS §474。

**低带 live FIFO 校准（2026-10-25 14:0x）：** 三个独立低带臂的隐含队列
为 **1.405× / 1.667× / 1.676×**，浅于 q 的 1.90×/2.00×。因此 2×
仍是保守基准，4× 只是尾部压力；但只有 32 个 live low fills，且
base5 low size300 未直接校准，不能据此降 200-fill 门。详见 FINDINGS §486。

**连续 120h 历史筛（2026-10-25 13:3x）：** 四个重叠 5 天窗、2× FIFO 为
**235–266 fills、+$896…+$1,225、10.34–13.86c、4/4 正**；4× 单窗
**203 fills、+$1,126**。但 2× 的 maxinv 已达 **$7,108–$7,368**，距
$7,500 仅 **$132–$392** 缓冲；这是历史 full-settlement 结果，不是第
120h 的 eq_mkt/coverage，不能当 PASS。详见 FINDINGS §477。

**Gate 时点回放（2026-10-25 13:4x）：** 把 settle cutoff 改到各窗口
终点并记录逐周期 eq_mkt/maxDD 后，base5 2× 为
**1,007 fills / realized +$4,142 / eq_mkt +$3,985 / 最差 maxDD $716
（9.5% cap）/ unit 11.79c**，四窗数值门全过；与 full-settlement 只差
**$118**。4× 队列为 **203/197/199/168 fills**，仅 1/4 过 200-fill。
历史没有 UMA 决议时间，因此 replay coverage 仍是乐观的 100%，不能替代
真实 120h 覆盖。容量是当前主要裁决点，不得降 200-fill 门。详见
FINDINGS §481。

**Gate 时点 A/B（2026-10-25 13:5x）：** 同四窗 2× 下 base5/base10/q8892
全部 4/4 过数值门；realized 分别为 **+$4,142 / +$4,168 / +$4,223**，
unit **11.79 / 11.67 / 11.70c**，最差 maxDD $716/$717/$697。q8892
有一窗正好 **200 fills**，容量缓冲最小。三臂差异不能区分，运行中参数
和门槛均不变，正式 120h gate 逐臂独立裁决。详见 FINDINGS §482。

**Coverage 机械风险（2026-10-25 14:0x）：** 按实际 03:24Z gate 时钟
重跑 base5 2×，收益/回撤仍过数值门；但 UMA 若在到期后 24h 完成，
coverage 只有 **74.4%–87.4%**。历史 10-24 cohort 在 +15.5h 仅
**69.1%**，10-23 到 +34h 才 **97.8%**。**不要为了过门停止最后
15–24h 开仓，也不要放宽 95% 门。** 120h 若 coverage FAIL，按结算
延迟失败记录；30d gate 才是第一个延迟不主导的检查点。详见
FINDINGS §483。

**Live-equivalent fill 下界（2026-10-25 14:1x）：** 研究回放新增
`--print-dedup-ts-cond`，与 live 的 `(print_ts, condition)` guard 对齐。
同窗成交条件与真实影子盘 **100% 重合**；live 是保守下界，raw per-print
2× 是乐观上界。四窗 120h dedup 为 base5 **216/220/217/180（3/4）**、
base10 **218/226/222/186（3/4）**、q8892 **187/187/172/149（0/4）**。
原始 2× 的 4/4 不能当成形式 gate 已通过；200-fill 门仍保持 200。
正式 gate 仍以臂真实 events 为准，详见 FINDINGS §487。

**五臂 dedup 容量 A/B（2026-10-25 14:2x）：** 现有
`combined_q200h2_low_m3_s150` 四窗 fills **279/265/242/275，4/4 过 200**，
realized **+$3,422 / 9.11c**、最差 maxDD $378；`combined_q200h2_low_s100`
为 **4/4** 但只有 +$2,552 / 6.70c。base5/base10 为 3/4，q8892 为 0/4。
m3 s150 是容量主候选，但 30d edge 和回撤仍需正式 gate，不能因此上资金。
详见 FINDINGS §488。

**m3 s150 队列压力（2026-10-25 14:3x）：** 同 dedup 口径下 3× FIFO
仍 **4/4**（233/237/237/241，unit 8.68c），4× 为 **3/4**
（204/206/208/189）。live 校准约 1.4–2.0×，所以有余量但 4× 尾部不厚；
200-fill 门不放宽。详见 FINDINGS §489。

**m3 s150 30d 风险（2026-10-25 14:3x）：** 目标先验下 edge 中位 5.43c、
p05 3.39c、**P(edge<4c)=12.04%**，明显差于 base5 的 4.11%；原因是 q
0.92–0.95 权重大。**m3 s150 只能作为 120h 容量候选，不能替代 base5 的
unit-edge/30d 角色。** 两个角色都要等各自的正式 gate。详见 FINDINGS §490。

**资本敏感性（2026-10-25 13:5x）：** 同四窗把 cap 提到 $10k 后为
**1,143 fills / +$5,226 / 12.47c**，比 $7.5k 多 **+$965（22.7%）**，
但百分比风险不会因放大本金自动下降。**$7.5k 仍是研究 cap，不上调，
不授权实盘。** 详见 FINDINGS §479。

**tail5 资本敏感性（2026-10-25 15:2x）：** $5k 仍 **4/4**（1,085 fills /
+$2,831 / 11.75c）但 maxinv 已占 98.3%；$7.5k 为 **1,362 / +$3,429 /
11.62c**、maxinv 86.2%；$10k 只多 **42 fills / $6.19 / −0.047c**。
**tail5 在 $7.5k 基本饱和，$10k 只提供结算缓冲，不放大策略收益。**
若选 tail5，账户 $8k 最低、$10k 更安全；若选 base5，$10k 才有额外收益。
详见 FINDINGS §495。仍 **NO-GO**。

**MERGE 拆账（2026-10-25 15:3x）：** tail5 的 merge 只占 realized
**0.75%**（8 天 $9.18 / $1,218.67），base5 0.70%，m3 2.48%。目标的高周转
来自 YES 选桶 + 配对引擎，不是通用 MERGE；我们 YES 腿极少，硬加
taker/merge 不能复制。**不新增 merge/pair 臂、不加 cap。** 详见
FINDINGS §496。仍 **NO-GO**。

**tail5 事件集中度（2026-10-25 15:4x）：** 8×24h gated replay 的 top1
事件占 **7.48%**、top5 **28.71%**，低于 base5 的 9.16%/31.54%；最差事件
−$120。30d event-bootstrap profit p05 **$4,059**、day-block p05
**$3,672**、负路径 0。集中度不是否决项；绝对利润仍低于 base5。详见
FINDINGS §498。仍 **NO-GO**。

## 30 天门（逐臂独立）

沿用同一 gate 脚本的 `--long-days 30` 路径。门槛：unit **≥4.0c/股**、
正 cohort **≥55%**、top-event 利润 **≤25%**、覆盖/资金/回撤同上。

**30d 风险 A/B（2026-10-25 14:1x）：** 在相同每日股数下，base5/base10/
q8892 的 edge 中位 **7.24/7.18/7.30c**、p05 **4.21/4.19/4.23c**、
P(<4c) **4.11/4.20/4.04%**、maxDD p05 **−$1,122/−$1,103/−$1,145**。
三臂基本打平；差异在稀疏先验误差内，不换臂，30d 真实 gate 裁决。
宽价带压力仍是 P(<4c)=19.2%。详见 FINDINGS §484。

**风险预判：** 用目标 6 个月 band-level 严格 0/1 对 base5 做 30 天压力，
unit 中位 5.53c、p05 **2.42c**，P(<4c)=**19.2%**，历史滚动最差 2.55c；
而负利润概率只有 0.29%、25% 回撤概率 0.93%。改用 104 个活动窗的精确
sleeve 后，30 天 edge 中位 **7.07c**、p05 **4.16c**、P(<4c)=**4.3%**、
25% 回撤概率 **0.35%**。两者是乐观/保守边界，真实风险在 **4–19%** 之间；
活动窗稀疏，不能取 4.3% 放松 gate。**120h 通过不等于 30 天通过，不能因
短期盈利放大仓位。** 详见 FINDINGS §472、§475。

## 分支

- **q200/d100 120h 失败**：不上实盘；不调参补救，保留历史研究记录，等新的
  独立样本或新策略。
- **120h 通过但 30 天未到**：继续观察，不上实盘；30 天未过不得用 120h 代替。
- **30 天通过**：才进入“是否需要最小实盘 probe”的用户决策；仍需账户、
  SDK/preflight、真实 post-only 小单和结算链路验证。
- **低带/fair-value/max24 等**：即使历史点估计通过，也不能替代 q200/d100
  的前向门；不得因单日结果重开。
- **q200+低带组合诊断（2026-10-24）**：q1 历史 +$1.9K/$2.2K，但低于目标
  事件上界；5× FIFO 只剩 +$0.7K/$0.8K、5-of-8，且严格下界跌破 4c。
  不新增组合前向臂，继续只跑 q200/d100。
- **q200+低带 2c 补腿组合（2026-10-25 02:5x 复核）**：旧
  `q200_hedgeyes2c_live_vol25` 的 +$907.80 回放不可复现。显式
  `--min-yes-mid 0 --min-vol24 25` 重跑 q200 h2 为 **962 fills /
  +$1,294.68 / 5.03c / 6-of-8 / 最差 −$90.75**。低带 s100
  **+$1,413.77/6.43c/7-of-8 / 最差 −$224.85 / maxevent $499 /
  覆盖 99.62%**；与 q200 h2 共享 $500 事件 cap 后 capped
  **+$2,626.28/5.57c/7-of-8 / 最差 −$275.00 / maxinv $7,647 /
  maxevent $499.30**，严格 **$2,559.13–$2,638.13**。目标八窗上界
  **$1,812.71**（刷新后 19 未决）；s100 保守下界高 **$746.42**。加上共享 $7,500 总暴露
  上限后为 **+$2,610.78 / 5.53c / 7-of-8 / 最差 −$275.00 / maxinv
  $7,487 / 严格 $2,543.63–$2,622.63**，保守下界仍高 **$730.92**。
  s80 为
  +$2,515.22/5.56c/7-of-8/最差 −$224.07，是低尾部备选；s30 为
  +$1,968.22/5.39c/6-of-8。10-13 全结算 OOS +$266.78/13.52c/54 fills，
  样本小且 top5 84.1%。s100 主候选、s80 低尾部备选；s30 仅低 size
  对照。组合 maxinv 超过单臂 $7,500 共享上限，实盘前必须补共享总暴露
  引擎。仍不授权实盘。证据：
  `combined_q200h2ym0vol25_low_h2_s100_summary_2026-10-25.json`、
  `target_econ_8w_strict_2026-10-25.json`、FINDINGS §419。
- **前向 8h 组成审计（2026-10-24）**：NO 低带仅 1%/0.3%，高带 67%/62%；
  目标低带 291 股中只有约 41 股通过我们的 allow/mid/spread/depth 过滤。
  不要为了补低带放宽过滤器；120h 门按价带分别报告。

## 当前结论

**NO-GO**。没有任何策略已同时通过 120h、30 天、全量真实结算和实盘前置。

## 10-24 cohort 结算等待（2026-10-24 23:10）

- 20:10 / 23:10 两轮检查后，10-24 cohort 仍只有 **21/657 = 3.2%**
  真实 0/1 结算；q200 的 24 个条件、d100 的 22 个条件均为 **0 resolved**。
- q200/d100 的 `settle_pnl` 仍为 **$0**，已实现只有 MERGE 的
  **+$9.06 / +$5.14**；不得用 mark、近 0/1 或事件预测补结果。
- 15:00Z 全量抓取正常（新增 7 个 resolved，cache 6,862），说明不是抓取
  故障，而是 10-24 UMA 尚未出结果。
- 轻量定向检查器 PID **65806** 每 6 小时只查当前 25 个 condition，计划在
  10-25 09:05/15:05/21:05、10-26 03:05/09:05/21:05、10-27 20:05 CST 运行；
  有 resolved 才更新 `settled_cache`，然后跑 q200/d100 价带报告。

## Gate preflight（2026-10-24 23:1x）

- `data/forward_h12/start.json`：q200 首个非零报价 **2026-10-24T02:09:43Z**，
  d100 **2026-10-24T03:37:32Z**，`complete=true`、`pending=[]`。
- dry-run `forward_h12_gate.py --now 2026-10-29T03:00:00Z`：q200 age
  **120.84h**、due 120h；d100 age **119.37h**、尚未 due，符合 10:09/11:37
  CST 分开判定。`forward3_gate.py --now 2026-10-28T13:00:00Z` 六臂均 due。
- `test_forward_h12_gate.py`、`test_forward_band_report.py`、
  `test_forward3_gate.py`、`test_ledger_audit.py`、`test_carry_gate.py`
  全部通过。到点仍按 gate 脚本的 PASS/FAIL 标记执行，不用 0 fills 或未决
  仓位代替结果。

## 独立前向候选：q200_hedgeyes3c（已启动）

预注册：`data/research/end_horizon/prereg_q200_hedgeyes3c_2026-10-24.json`。
它不是 q200/d100 的替代。2026-10-24 23:33 CST 已作为独立低容量前向臂
启动（watchdog `72312`，shadow PID `72356`）；当前 quotes 0，官方起点
取 00Z 后首个非零报价，不取进程启动时间。q200/d100 主 gate 的起点和
判定完全不变。

```bash
python3 scripts/shadow.py \
  --state-dir data/shadow_h12q200m3c500h3_8095 \
  --highest-only --max-exposure 7500 --size 200 --max-yes-mid 0.7 \
  --min-leg-price 0.80 --max-leg-price 0.95 --stable-3h 0.03 \
  --max-no-spread 0.04 --prewarm-mid --fav-size 200 --fav-size-min 0.80 \
  --premium-size 67 --premium-size-min 0.90 --improve 0 --ladder 3 \
  --ladder-budget --book-keep 300 --min-hours-to-end 3 --max-hours-to-end 12 \
  --max-event-exposure 500 --queue --queue-mult 1 --sticky \
  --hedge-yes --min-edge 0.03 --cycle 30 --minutes 1440
```

- 独立起点用首个非零报价，不用进程启动时间；120h/30 天分别判定。
- 历史八窗 q5 **+$381.08 / 4.66c / 6-of-8**；OOS 10-22 q5
  **+$60.76 / 10.34c**。容量低，不能拿它替代 q200 的绝对收益。
- **2026-10-25 00:2x 参数审计：** 旧八窗 q1/q5 用了 `--improve 1`，
  live h3 是 `--improve 0`。严格 live-matching q1 为 **+$504.76 / 4.72c /
  6-of-8 / 369 fills**，q5 为 **+$116.61 / 2.86c / 6-of-8 / 126 fills**。
  h3 继续跑，但历史先验只用 live-matching q1；不要引用旧 +$620/+$381。
- **2026-10-25 00:36 CST：** 手工 h3 start watcher（PID 73321）已停止。
  watchdog 统一记录 h2/h3 的首个非零报价，避免单臂 watcher 覆盖
  `start.json`；q200/d100 的已有起点不受影响。

## 独立前向候选：q200_hedgeyes2c（已启动）

预注册：`data/research/end_horizon/prereg_q200_hedgeyes2c_2026-10-25.json`。
严格 live-matching q1 八窗 **+$1,294.68 / 5.03c / 6-of-8 / 962 fills**，
q2 **+$926.48 / 4.98c / 6-of-8 / 635 fills**，q5 只有
**+$275.38 / 2.93c / 5-of-8**；OOS 10-22 为 **+$136.21 / 8.47c /
94.2% 覆盖**，10-13 为 **+$14.50 / 7.68c**（小样本）。已于
**2026-10-25 00:34:36 CST**
启动 `shadow_h12q200m3c500h2_8095`（watchdog PID 92609、shadow PID 92663）；
当前 quotes 0，官方起点取 00Z 后首个非零报价。独立 120h/30 天 gate，
不替代或救援 q200/d100/h3。

> **2026-10-25 02:5x 口径复核：** 旧 `q200_hedgeyes2c_live_vol25` 的
> +$907.80 回放不可复现。live h2 未传 `--min-yes-mid`（默认 0）和
> `--min-vol24`（默认 25）；显式 `--min-yes-mid 0 --min-vol24 25`
> 重跑八窗仍为 **962 fills / +$1,294.68 / 5.03c / 6-of-8 / 最差
> −$90.75 / maxinv $3,726 / maxevent $499**。`min_yes_mid` 被
> `min_leg 0.80` + `max_yes_mid 0.70` 非绑定；`min_vol24` 25/0 逐窗相同。
> q200 h2 继续前向，历史先验用这组数字。

```bash
python3 scripts/shadow.py \
  --state-dir data/shadow_h12q200m3c500h2_8095 \
  --highest-only --max-exposure 7500 --size 200 --max-yes-mid 0.7 \
  --min-leg-price 0.80 --max-leg-price 0.95 --stable-3h 0.03 \
  --max-no-spread 0.04 --prewarm-mid --fav-size 200 --fav-size-min 0.80 \
  --premium-size 67 --premium-size-min 0.90 --improve 0 --ladder 3 \
  --ladder-budget --book-keep 300 --min-hours-to-end 3 --max-hours-to-end 12 \
  --max-event-exposure 500 --queue --queue-mult 1 --sticky \
  --hedge-yes --min-edge 0.02 --cycle 30 --minutes 1440
```

## 独立前向候选：low24_48_8085（已启动）

预注册：`data/research/end_horizon/prereg_q20_low24_48_8085_2026-10-24.json`。
八窗 q1/q2/q5 为 **+$607.01/4.41c**、**+$424.45/4.20c**、
**+$246.89/4.05c**，覆盖 99.1%。已于 **2026-10-25 00:54:46 CST**
启动 `shadow_low24_48_8085_8095`（watchdog PID 98973、shadow PID 99012）。
首个非零报价已记录为 **2026-10-24T16:56:54Z（00:56:54 CST）**，quotes 18；
120h 为 **2026-10-30 00:56:54 CST**，30 天为 **2026-11-24 00:56:54 CST**。
独立 gate，不并入 q200 账本。`start.json` 当前 `complete=false`、
pending h2/h3 是预期状态。

已有 q200+low20 组合诊断：q1 **+$2,157 / 4.61c / 6-of-8**（严格下界
$1,997–$2,184），q5 **+$803 / 4.05c / 5-of-8**。目标八窗已知
**+$1,606.59**、事件上界 **$2,363**；q1 点估计仍低于目标上界，不能
据此宣称稳定超越。组合是否成立，等两条臂各自的前向 gate。

事件集中度（八窗）：q1 **198 事件 / 158 正，top1 12.7% / top5 36.9%**；
q2 top1 14.2%；q5 top1 16.3%。top1 均低于 30 天 gate 的 25%，但 top5
偏高，前向仍需按 cohort/事件拆开报告。

```bash
python3 scripts/shadow.py \
  --state-dir data/shadow_low24_48_8085_8095 \
  --highest-only --max-exposure 3000 --size 20 --max-yes-mid 0.7 \
  --min-leg-price 0.80 --max-leg-price 0.85 --prewarm-mid \
  --fav-size 20 --fav-size-min 0.80 --improve 0 --ladder 3 --ladder-budget \
  --book-keep 300 --min-hours-to-end 24 --max-hours-to-end 48 \
  --max-event-exposure 500 --max-touch-depth 100 --max-no-spread 0.04 \
  --queue --queue-mult 1 --sticky --min-vol24 0 --cycle 30 --minutes 1440
```

## 独立前向候选：low24_48_8085_h2（已启动）

预注册：`data/research/end_horizon/prereg_q20_low24_48_8085_h2_2026-10-25.json`。
它只比 low no-hedge 多 `--hedge-yes --min-edge 0.02`，是同一低带的补腿
A/B，不替代任何现有臂。八窗 q1 **+$529.10 / 6.26c / 7-of-8 / 622 fills /
98.8% 覆盖 / maxinv $970 / maxevent $170**；q2 +$478.49 / 7.38c；
q5 +$297.55 / 7.41c，但 249 fills 低于 120h 容量门。q1 相比 no-hedge
少约 $78 绝对收益，换来 +1.85c edge、7/8 正窗和 −$22 最差窗。

已于 **2026-10-25 01:14:18 CST** 启动（watchdog PID 6972、shadow PID
7073）；首个非零报价 **2026-10-25 01:15:27 CST /
2026-10-24T17:15:27Z**。120h 门 **2026-10-30 01:15:27 CST**，30 天门
**2026-11-24 01:15:27 CST**。10-13 OOS 为 +$42.66 / 8.20c / 39 fills /
100% 覆盖；10-22 OOS 当前 −$34.30 但只有 29.29% 真实结算，未决 $321.87，
**不可判**，结算后重跑。仍 **NO-GO**，不上实盘。

```bash
python3 scripts/shadow.py \
  --state-dir data/shadow_low24_48_8085_h2_8095 \
  --highest-only --max-exposure 3000 --size 20 --max-yes-mid 0.7 \
  --min-leg-price 0.80 --max-leg-price 0.85 --prewarm-mid \
  --fav-size 20 --fav-size-min 0.80 --improve 0 --ladder 3 --ladder-budget \
  --book-keep 300 --min-hours-to-end 24 --max-hours-to-end 48 \
  --max-event-exposure 500 --max-touch-depth 100 --max-no-spread 0.04 \
  --queue --queue-mult 1 --sticky --min-vol24 0 \
  --hedge-yes --min-edge 0.02 --cycle 30 --minutes 1440
```

## 低 size 对照：low24_48_8085_h2_s30（已启动）

预注册：`data/research/end_horizon/prereg_q20_low24_48_8085_h2_s30_2026-10-25.json`。
它只把 h2 的 size/fav-size 从 20 放大到 30，其余参数完全不变。八窗
**629 fills / +$733.69 / 6.55c / 7-of-8 / 最差 −$36.09 / maxinv $1,295 /
maxevent $247 / 覆盖 99.33%**。与 q200 h2 共享库存、共享 $500 事件 cap
后为 **+$1,968.22 / 5.39c / 6-of-8 / 最差 −$86.24 / 严格
$1,909.61–$1,978.61**，比目标上界高 $52.14；但 s80/s100 更强。s30
只作为低 size 对照，不是主候选。10-13 全结算 OOS 单独
+$69.16/9.72c，仅作方向性参考。仍不授权实盘。

已于 **2026-10-25 02:06:39 CST** 启动（watchdog PID 24563、shadow PID
24658）；首个非零报价 **2026-10-25 02:08:48 CST /
2026-10-24T18:08:48Z**（16 quotes）。120h 门 **2026-10-30 02:08:48 CST**，
30 天门 **2026-11-24 02:08:48 CST**。不替代 size20、q200/d100/h2/h3。

```bash
python3 scripts/shadow.py \
  --state-dir data/shadow_low24_48_8085_h2_s30_8095 \
  --highest-only --max-exposure 3000 --size 30 --max-yes-mid 0.7 \
  --min-leg-price 0.80 --max-leg-price 0.85 --prewarm-mid \
  --fav-size 30 --fav-size-min 0.80 --improve 0 --ladder 3 --ladder-budget \
  --book-keep 300 --min-hours-to-end 24 --max-hours-to-end 48 \
  --max-event-exposure 500 --max-touch-depth 100 --max-no-spread 0.04 \
  --queue --queue-mult 1 --sticky --min-vol24 0 \
  --hedge-yes --min-edge 0.02 --cycle 30 --minutes 1440
```

## 独立前向候选：low24_48_8085_h2_s100（主候选）

预注册：`prereg_q20_low24_48_8085_h2_s100_2026-10-25.json`。八窗
**646 fills / $17,579 买入 / 21,985 股 / +$1,413.77 / 6.43c / 7-of-8 /
最差 −$224.85 / maxevent $499 / 覆盖 99.62%**；单窗 maxinv $2,891，
连续持仓 low sleeve maxinv $5,382。与 live q200 h2 共享库存、共享
$500 事件 cap 后 **+$2,626.28 / 5.57c / 7-of-8 / 最差 −$275.00 /
maxinv $7,647 / maxevent $499.30**，严格 **$2,559.13–$2,638.13**，
比目标上界 $1,812.71 高 **$746.42**。10-13 全结算 OOS 组合
**+$266.78/13.52c/54 fills**，但 top5 84.1%，只能作方向性支持。
s100 是绝对额主候选，s80 是低尾部备选（+$2,515.22/5.56c/7-of-8/
最差 −$224.07）；s30 仅低 size 对照。组合 maxinv 已超过单臂
$7,500 的共享上限，实盘前必须补共享总暴露引擎。仍 **NO-GO**。

已于 **2026-10-25 02:33:20 CST** 启动（watchdog PID 34861、shadow PID
34924）；首个非零报价 **2026-10-25 02:34:29 CST /
2026-10-24T18:34:29Z**（20 quotes）。120h 门 **2026-10-30 02:34:29 CST**，
30 天门 **2026-11-24 02:34:29 CST**。

```bash
python3 scripts/shadow.py \
  --state-dir data/shadow_low24_48_8085_h2_s100_8095 \
  --highest-only --max-exposure 7500 --size 100 --max-yes-mid 0.7 \
  --min-leg-price 0.80 --max-leg-price 0.85 --prewarm-mid \
  --fav-size 100 --fav-size-min 0.80 --improve 0 --ladder 3 --ladder-budget \
  --book-keep 300 --min-hours-to-end 24 --max-hours-to-end 48 \
  --max-event-exposure 500 --max-touch-depth 100 --max-no-spread 0.04 \
  --queue --queue-mult 1 --sticky --min-vol24 0 \
  --hedge-yes --min-edge 0.02 --cycle 30 --minutes 1440
```

## 共享库存组合前向：combined_q200h2_low_s100（已启动）

预注册：`data/research/end_horizon/prereg_combined_q200h2_low_s100_2026-10-25.json`。
这不是把两份 fill log 事后拼接，而是 `scripts/combined_shadow.py` 每个
cycle 同时生成 q200 h2 与低带 s100 报价，共用同一 positions、同一
$7,500 总暴露 cap 和同一 $500 city-date 事件 cap。两 sleeve 同价报价
合并，fill 事件记录 `sleeves` / `sleeve_alloc`；组合条件上限 300，
每 40 cycle 做一次真实 resolution fetch。

历史八窗（事后共享 cap 回放）：**1,601 fills / 47,172 股 /
$38,097 买入 / +$2,610.78 / 5.53c / 7-of-8 / 最差 −$275.00 /
strict $2,543.63–$2,622.63**。目标同一刷新口径 strict
$1,423.23–$1,812.71，因此保守下界高 **$730.92**。但这是样本内、
s100 在八窗上选出的候选；目标长期 clean NO 单位 edge 约 7.63c，
仍高于本组合 5.53c。10-13 OOS 仅 54 fills / top5 84.1%，只作方向性
支持。**仍 NO-GO，前向数据不得用 mark 补齐。**

已于 **2026-10-25 03:48:19 CST** 启动（watchdog PID **64279**、
shadow PID 64357；04:34 为补心跳盯市字段单次切换到 PID **82494**）；
首个非零报价 **2026-10-25 03:49:27 CST /
2026-10-24T19:49:27Z**（12 quotes）。120h 门 **2026-10-30 03:49:27 CST**，
30 天门 **2026-11-24 03:49:27 CST**，独立判定，不替代 q200/d100/h2/h3。

```bash
python3 scripts/combined_shadow.py \
  --state-dir data/shadow_combined_q200h2_low_s100_8095 \
  --max-exposure 7500 --max-event 500 --max-quotes 300 \
  --settle-fetch-cycles 40 --book-keep 300 --cycle 30 --minutes 1440
```

## 共享库存新候选：combined_q200h2_low_m3_s150（已启动）

预注册：`data/research/end_horizon/prereg_combined_q200h2_low_m3_s150_2026-10-25.json`。
与旧组合相比只改低带 sleeve：`size/fav-size 100 -> 150`，
`min-edge 0.02 -> 0.03`；q200 h2 完全不变，仍共用 $7,500 暴露、
$500 城市-日期事件 cap 和 300 条件上限。

八窗（10-14..10-21，严格 0/1 结算）低带独立为 **235 fills / $8,963 买入 /
10,947 股 / +$1,471.88 / 13.45c / 8-of-8 / 最差 +$45.05**；与 q200 h2
真共享库存回放（05:30 修正）为 **1,170 fills / 35,067 股 / +$2,534.80 /
7.23c / 7-of-8 / 最差 −$46.00 / maxinv $4,834 / maxevent $499.11 /
strict $2,467.65–$2,601.95**。目标严格上界 $1,812.71，保守下界高
**$654.94**；同口径下绝对额、edge、尾部、库存均优于旧组合。
这比旧组合多 **$98.70**、单位 edge 高 **1.95c**、最差窗从 −$275 收窄到
−$21，库存更低；但 10-13 OOS 只有 33 fills / top5 95.42%，且 10-22/23
尚未完成真实结算，**不能称最终超越**。

size200 为 +$2,751.53 / 7.49c，但最差窗 −$59.13、maxinv $6,061；只多
$42，不晋级。**s150 为新主候选，s100/旧组合保留为对照；不再扫 size。**

已于 **2026-10-25 04:53:30 CST** 启动（watchdog PID **90553**、
shadow PID **90610**）；首个非零报价 **04:54:39 CST /
2026-10-24T20:54:39Z**（8 quotes，首轮为低带 sleeve，q200 尚未进入
3–12h 窗口）。120h 门 **2026-10-30 04:54:39 CST**，30 天门
**2026-11-24 04:54:39 CST**，独立判定，不替代其他臂。

```bash
python3 scripts/combined_shadow.py \
  --state-dir data/shadow_combined_q200h2_low_m3_s150_8095 \
  --max-exposure 7500 --max-event 500 --max-quotes 300 \
  --low-size 150 --low-min-edge 0.03 \
  --settle-fetch-cycles 40 --book-keep 300 --cycle 30 --minutes 1440
```

## 单位 edge 前向 A/B：combined_q200_8090_low_m3_s150（已启动）

预注册：`data/research/end_horizon/prereg_combined_q200_8090_low_m3_s150_2026-10-25.json`。
与 full-q m3 s150 只差 q sleeve 的 `max-leg-price 0.95 -> 0.90`；低带仍为
24–48h NO 0.80–0.85、size150、min-edge 3c。八窗严格 0/1 结算：

- q 0.80–0.90 **383 fills / 12,477 股 / +$627.26 / 5.03c**；单独看 edge
  与 full-q 相同，但少了一半股数。
- 真共享库存回放 **633 fills / 24,178 股 / +$2,112.95 / 8.74c /
  7-of-8 / 最差 −$63.61 / maxinv $3,590 / maxevent $499.11 /
  strict $2,045.80–$2,180.10**。
- 这是第一个同时高于目标长期 clean NO **7.63c** 和八窗 strict 上界
  **$1,812.71** 的组合：单位 edge 高 **1.11c**、严格下界高 **$233.09**；
  但绝对额比 full-q m3 s150 少 **$421.85**，且 10-13 OOS 只有 26 fills、
  top5 事件 **98.72%**，不能提前判 PASS。

已于 **2026-10-25 05:06:28 CST** 启动（watchdog PID **95578**、
shadow PID **95718**）；首个非零报价 **05:08:38 CST /
2026-10-24T21:08:38Z**（4 quotes，首轮仅 low sleeve，q 尚未进入 3–12h）。
120h 门 **2026-10-30 05:08:38 CST**、30 天门 **2026-11-24 05:08:38 CST**，
独立判定。仍 **NO-GO**，不上真钱。

```bash
python3 scripts/combined_shadow.py \
  --state-dir data/shadow_combined_q200_8090_low_m3_s150_8095 \
  --max-exposure 7500 --max-event 500 --max-quotes 300 \
  --q-max-leg 0.90 --low-size 150 --low-min-edge 0.03 \
  --settle-fetch-cycles 40 --book-keep 300 --cycle 30 --minutes 1440
```

## 容量 A/B：s300 / $1,000 事件 cap（已启动）

预注册：
`data/research/end_horizon/prereg_combined_q200h2_low_s300_c1000_2026-10-25.json`
与
`data/research/end_horizon/prereg_combined_q200_8090_low_s300_c1000_2026-10-25.json`。
两只臂都只改低带 **size 150→300、事件 cap $500→$1,000**；q sleeve 与各自
的 s150 基线完全一致，共用 $7,500 暴露、300 条件上限，低带仍为
24–48h NO 0.80–0.85、3c/0.98、spread≤4c、depth≤100、queue1+sticky、
hedge-yes。

八窗真共享库存、严格 0/1 结算：

| 配置 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent | strict 区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full-q s150/$500 | 1,170 | $28,674 | 35,067 | +$2,534.80 | 7.23c | 7/8 | −$46.00 | $4,834 | $499.11 | $2,467.65–$2,601.95 |
| **full-q s300/$1000** | **1,204** | **$30,502** | **37,289** | **+$2,707.05** | **7.26c** | **8/8** | **+$4.39** | **$5,055** | **$970.20** | **$2,639.90–$2,774.20** |
| q8090 s150/$500 | 633 | $19,815 | 24,178 | +$2,112.95 | 8.74c | 7/8 | −$63.61 | $3,590 | $499.11 | $2,045.80–$2,180.10 |
| **q8090 s300/$1000** | **665** | **$21,782** | **26,582** | **+$2,416.14** | **9.09c** | **7/8** | **−$13.48** | **$3,923** | **$970.20** | **$2,348.99–$2,483.29** |

事件 bootstrap 95% edge 区间分别只有 **4.10–9.95c** 和
**4.72–12.70c**，下界都低于目标 7.63c；10-13 OOS 分别 29/22 fills。
因此它们是容量 A/B，不是已证明的替代候选。

两只臂已于 **2026-10-25 06:57 CST** 启动；官方起点为首个非零报价
**2026-10-25 07:00:02 CST / 2026-10-24T23:00:02Z**。120h gate 为
**2026-10-30 07:00:02 CST**，30 天 gate 为 **2026-11-24 07:00:02 CST**，
逐臂独立判定。启动初期 0 fills 正常，不得因空闲重启。

```bash
python3 scripts/combined_shadow.py \
  --state-dir data/shadow_combined_q200h2_low_s300_c1000_8095 \
  --max-exposure 7500 --max-event 1000 --max-quotes 300 \
  --low-size 300 --low-min-edge 0.03 \
  --settle-fetch-cycles 40 --book-keep 300 --cycle 30 --minutes 1440

python3 scripts/combined_shadow.py \
  --state-dir data/shadow_combined_q200_8090_low_s300_c1000_8095 \
  --max-exposure 7500 --max-event 1000 --max-quotes 300 \
  --q-max-leg 0.90 --low-size 300 --low-min-edge 0.03 \
  --settle-fetch-cycles 40 --book-keep 300 --cycle 30 --minutes 1440
```

## 目标价带 A/B：q8590 + low s300/$1000（2026-10-25 07:4x 启动）

预注册：`data/research/end_horizon/prereg_combined_q8590_low_s300_c1000_2026-10-25.json`。
q sleeve 只做 **NO 0.85–0.90**，低带仍为 **0.80–0.85 / 24–48h、s300、
3c/0.98**。八窗真共享库存、严格 0/1：

| 配置 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent | strict 区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q8590 + low s150/$500 | 509 | $15,918 | 19,276 | +$1,958.48 | 10.16c | 8/8 | +$120.32 | $2,583 | $491 | $1,891.33–$2,025.63 |
| **q8590 + low s300/$1000** | **521** | **$17,181** | **20,811** | **+$2,174.05** | **10.45c** | **8/8** | **+$140.89** | **$3,209** | **$970** | **$2,106.90–$2,241.20** |

事件 bootstrap 95% edge 为 **5.94–13.76c**，下界低于目标 7.63c；10-13
全结算 OOS **21 fills / +$150.28 / 11.43c**，10-22 max-end 小样本
**10 fills / +$10.19 / 9.94c**。它是候选，不是 PASS。

已于 **2026-10-25 07:45:24 CST** 由新 watchdog 启动；官方起点为首个非零
报价 **2026-10-24T23:47:34Z / 2026-10-25 07:47:34 CST**（13 quotes，
首轮 low sleeve），不能用进程启动时间。120h gate **2026-10-30 07:47:34
CST**，30 天 **2026-11-24 07:47:34 CST**。启动命令：

```bash
python3 scripts/combined_shadow.py \
  --state-dir data/shadow_combined_q8590_low_s300_c1000_8095 \
  --max-exposure 7500 --max-event 1000 --max-quotes 300 \
  --q-min-leg 0.85 --q-max-leg 0.90 \
  --low-size 300 --low-min-edge 0.03 \
  --settle-fetch-cycles 40 --book-keep 300 --cycle 30 --minutes 1440
```

08:00 CST 验证：25 quotes / $4,225 notional；q 腿实际报价全部在
`0.85–0.90`（含 ladder 0.891–0.893），low 腿在 `0.80–0.85`；0 fills，
ledger audit OK，21 臂 forward gap 0 秒。官方起点不变。

队列压力：1× **521 fills / 10.45c / 8-of-8**，2× **359 / 11.44c /
8-of-8 / strict $1,860.71–$1,986.51**，5× **221 / 13.36c / 8-of-8 /
strict $1,534–$1,634**，10× **140 / 14.99c / 8-of-8**。2× 仍同时过
200-fill 与目标 upper；5× 只保住 fill 门；10× 已跌破 200-fill 门。
前向真实 fills 不足时不得降门槛。

## 合并臂的 120h / 30d gate（2026-10-25 15:1x 更新）

> **必须显式传 `--min-unit-c 3.83`。** 2026-10-25 06:1x 空跑发现旧命令
> 漏了该参数，`carry_gate.py` 会把它当成 0.00c，edge 为 0 也可能 PASS。
> 工具现已 fail-closed：只要设置了 `--min-fills` 或 `--min-buy`，未给
> `--min-unit-c` 会直接退出。30 天 verdict 仍固定使用 4.00c，不随 120h
> 参数改变。

到点后分别执行；`--since` 使用各臂首个非零报价，不用进程启动时间。

```bash
python3 scripts/carry_gate.py data/shadow_combined_q200h2_low_s100_8095 \
  --since 2026-10-24T19:49:27Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_q200h2_low_m3_s150_8095 \
  --since 2026-10-24T20:54:39Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_q200_8090_low_m3_s150_8095 \
  --since 2026-10-24T21:08:38Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_q200h2_low_s300_c1000_8095 \
  --since 2026-10-24T23:00:02Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_q200_8090_low_s300_c1000_8095 \
  --since 2026-10-24T23:00:02Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_q8590_low_s300_c1000_8095 \
  --since 2026-10-24T23:47:34Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095 \
  --since 2026-10-25T00:54:35Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095 \
  --since 2026-10-25T01:10:55Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095 \
  --since 2026-10-25T01:47:18Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095 \
  --since 2026-10-25T02:57:23Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095 \
  --since 2026-10-25T03:24:45Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30

python3 scripts/carry_gate.py data/shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095 \
  --since 2026-10-25T07:10:35Z --min-age 120 --min-unit-c 3.83 \
  --min-fills 200 --min-buy 2000 --long-term-days 30
```

> **2026-10-29 cashDD 口径（取代旧 mark maxDD gate）：** `carry_gate`
> 的正式 `maxDD` 现在是 `realized_cash`：只累计已写入 events 的 merge、
> settle 和 flatten，且以零为起点计算峰谷。未结算仓位、盘口 mid、flat
> fallback 都不进入正式判据。`maxdd_mark`、`maxdd_flat`、`maxdd_last_mid`
> 仍会输出，但只用于 stale-book/流动性诊断；`--maxdd-basis` 和
> `--reconstruct-mid` 只影响这个诊断值。历史 `[dd=last_mid...]` 数字
> 不能与新 cashDD 直接比较。

判定必须同时满足：realized>0、`eq_mkt`>0、cashDD<25% cap、settlement
coverage≥95%、fills≥200、buy≥$2,000、unit edge≥3.83c；30 天另加
≥15 个 realized cohorts、正 cohort≥55%、top event≤25%、unit edge≥4.00c。
若实际 fills 落在 §431 的 5×/10× 深队列区间，仍不得降低门槛，只能记录
为低容量并继续 30 天观察。

> **q8892 新臂（2026-10-25 09:47 官方起点）：** 历史八窗 1× **607 fills /
> +$2,450.38 / 11.07c / 8-of-8 / 事件下界 7.91c**；2× **405 fills /
> +$2,150.56 / 12.02c / 事件下界 8.53c**；10-13 OOS +$156.52 / 11.24c，
> 10-22 max-end +$34.78 / 8.23c。它只把 q 启动带改为 0.88–0.92，低带和
> 全部 gate 不变。q 的 0.88–0.90 为 200 股，**0.90–0.92 沿用 premium
> 67 股**；容量报告不得把后段按 200 股计算。到点仍按上面的完整判定，
> 不得降门槛。
