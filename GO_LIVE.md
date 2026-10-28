# 实盘上线清单(GO-LIVE)

> **2026-10-29 回撤口径（当前）：** 正式 gate 的 `cashDD` 只取已实现现金
> （merge/settle/flatten），不再使用未结算盘口浮亏；`eq_mkt`/last-mid
> maxDD 只作流动性诊断。下面的历史 maxDD 数字保留为当时记录，不能与
> cashDD 直接比较。
>
> **2026-10-27 15:xx CST 120h coverage 口径修正（当前）：** B 的 120h gate
> 仍要求 realized ≥4.0c、≥200 fills、≥$2K buy、eq>0、cashDD<25% cap；
> 只把 coverage 分母改为“endDate+1h 已超过 72h 的成熟仓位”。依据：同一批
> 1,794 fills 的冻结 5 天窗口，baseline realized 4.299c/total 3.485c；
> 结算截止 +48h 为 **6.009c/4-of-4**，+72h 为 **6.105c/4-of-4 / 最低
> coverage 99.34%**；349 个成交条件结算滞后 p99 46.1h、max 63.0h。
> `forward_h12_gate.py` 只为 B 传 `--settle-lag-hours 72`，其他臂默认 0。
> 这是结算时滞口径修正，不是策略参数或 edge 门槛下调；120h/30d 时钟不变，
> 当前仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

> **2026-10-27 13:0x CST 严格 fail-closed 收尾（历史，见上方 15:xx 当前）：** 结算/报告链和
> 天气缓存已全部拒绝坏 JSON、重复键、非有限值、坏事件行和冲突 endDate。
> 12:56 CST 全量复扫 raw 11,119 / weather 15,249 个 JSON、gt 763,004 /
> trades 133,258 / books 5,984,075 / universe_hist 1,532,102 / p_yes
> 2,204,432 行，全部 0 bad / 0 duplicate key / 0 non-finite / 0 API error /
> 0 crossed book；canonical B 决策账本 0 mismatch / 0 bad event / 0
> duplicate fill。37 窗独立审计 **37/37、0 errors**。12:55 CST B paper 为
> **92 fills / 29 positions**，报价 **91/91 exact**，92 笔成交审计 0 违规
> （62 笔仅能验证 print）；全量回归 **600 passed**。`final_audit.py` 仍为
> **NOT READY（2 项预期失败）**，前向 gate 和 `CONCLUSION_READY` 仍 false。
> 仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

> **2026-10-27 10:35 CST 严格解析与当前快照（历史，见上方 13:0x 收尾）：** 数据扫描、账本/
> 成交审计和 37 窗证据聚合已全部改为严格 JSON 解析；10:35 CST 全量复扫
> 0 bad JSON / 0 duplicate key / 0 non-finite / 0 API error / 0 crossed
> book，canonical B 决策账本 0 real/stale mismatch、0 duplicate fill。
> `audit_replay.py` 37/37、0 errors；全量回归 **569 passed**。10:30 CST 的
> B paper 快照为 46 fills / 18 positions，报价计划 **77/77 行 exact**，46 笔成交
> 审计 0 违规（11 笔仅能验证 print）。当前快照在
> `data/research/end_horizon/paper_live_parity_current_2026-10-27.json`。
> 前向 gate 和 `CONCLUSION_READY` 仍 false，仍 **NO-GO、不上真钱、不上
> 杠杆、不改参数**。

> **2026-10-27 05:4x CST 结算与执行层清理（历史）：** 旧 B paper 账本没有配置
> 指纹且实际为 `queue_mult=1.0`，已停止并隔离到
> `_quarantine_2026-10-27/pre_queue_mult_1x/`。新 B paper 于 03:16:55 CST
> 从空账本启动，`config_version=2`、`queue_mult=2.0`，所有 sleeve 与数据源
> 指纹匹配；`paper_config_ok=true`，报价行/保留行 parity 均 exact，off-grid、
> undersized、price-snapped 均为 0。结算数据也已重建：旧 sidecar 只按
> 2026-10-23T16:30Z allow-list 抓取，漏掉 Kuala Lumpur 30C；新的不可变补充
> `resolution_20261026T2042Z` 覆盖 349/349 个有成交条件，并补上 1958Z
> 冻结 cache 漏掉的 Houston 82-83F NO winner；Houston 在 48h/72h
> `b23_oos` 各 **+$5.5471**。Gamma 对账已扩展到回放 settled 集合的
> **8,408/8,408** 个条件，winner/closedTime/cache/endDate/replay map
> 全部一致，0 错误。旧 resolutionfix 证据隔离到
> `_quarantine_2026-10-27/pre_settlementfix/`。Gamma winner、closedTime、
> cache、sidecar 和回放 settled map 已逐项对账。前向 gate 和
> `CONCLUSION_READY` 仍 false，仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

## 0. Combined 1K 实盘执行层（2026-10-29；仍 NO-GO）

**代码侧 parity 已完成，但 120h 前向 gate 未通过，仍不碰真钱。** 当前的
`scripts/live_combined.py --profile cap1000_atcap3c` 是实盘入口；旧的
`scripts/live.py` 保留为单 sleeve 兼容路径，不用于 combined 候选。
`live.py` 的普通真钱循环现在在代码中明确拒绝；下方旧候选章节中的
`live.py --live` 命令仅作为历史记录，不是可执行的上线指令。`--probe-order`
只用于后续 gate 通过后的最小协议验证。

已接通的执行语义：

1. 实盘与影子盘共用 `combined_shadow.quote_combined`，不复制策略公式；
   canonical 参数在 `combined_live_preview.CAP1000_ATCAP3C`，与 1K 影子臂
   逐项一致。
2. q sleeve：base/fav 25@0.80、premium 10@0.90、tail 5@0.92、
   leg 0.80–0.95、3–12h；low sleeve：20 股、min-edge 3c、leg 0.80–0.85、
   24–48h；`low-q` 分配、$1,000 总 cap、$67 城市-日期 cap、75 条件。
3. 实盘每轮加载 3h mid-history 预热并更新中间价历史；行情从 books tape
   增量读取，不再每 30 秒重读 >1GB 文件。
4. merged rows → intents 保留 tick snap、0.01 股向下取整、5 股最小单、
   同价去重和共享预算；下单前再执行城市-日期 cap。
5. 保留真实持仓、成交即撤对侧腿、reconcile 补量、MERGE/赎回和 live lock。

**Parity 证据（2026-10-29）：** 1K 影子快照与实盘 planner 的报价行/保留行
为 exact，missing/extra=0/0，off-grid/undersized=0，预算与事件 cap 通过；
最新证据在 `data/research/end_horizon/live_pipeline_2026-10-29/`。实盘预览
在挂单前预留事件额度；多笔同事件订单同时 resting 时，仍依赖逐轮 reconcile
和撤单保护，静态 parity 本身不构成实时风控证明。

**结论：** combined live parity 已不再是代码阻塞项；当前仍是 **NO-GO**，
因为 `cap1000_atcap3c` 的 120h 前向 gate 尚未到期/通过。真钱模式还必须显式
指定 `--profile cap1000_atcap3c`，官方首报价时间匹配，120h PASS marker 存在，
`CONCLUSION_READY.symmetric_ready=true`，并通过 live unlock 和单实例锁；
检查在创建交易 client 前完成。

```bash
# 只读：1K 有效配置 + 当前报价计划
python3 scripts/live_combined.py --show-config --profile cap1000_atcap3c

# 只读：1K 前向 gate 与最终结论 readiness
python3 scripts/live_combined.py --profile cap1000_atcap3c --check-live-gates

# 只读：对某个影子快照做逐行 parity 审计
python3 scripts/combined_live_preview.py \
  --profile cap1000_atcap3c \
  --state-dir data/shadow_combined_cap1000_q25_low20_atcap3c_8095

# dry-run：使用影子库存，不签名/不发单
python3 scripts/live_combined.py \
  --profile cap1000_atcap3c \
  --shadow-state data/shadow_combined_cap1000_q25_low20_atcap3c_8095 \
  --no-merge --no-redeem

# dry-run 循环（仍不发单）
python3 scripts/live_combined.py --profile cap1000_atcap3c --loop \
  --minutes 60 --interval 30

# 真钱入口；只有所有 gate 通过并显式解锁后才可运行
python3 scripts/live_combined.py --profile cap1000_atcap3c --loop \
  --minutes 1440 --interval 30 --live --confirm-live
```

> **2026-10-23 20:1x 到期宇宙与时距审计（最高优先级）**：旧
> 4.07/4.35/3.02/3.38 表使用 `--max-end`，只算本窗口到期子集，不是 watchdog
> 实盘臂的全到期宇宙。用实盘臂完整命令、无 max-end、真实 FIFO 复跑六个
> 100% 左右结算窗：size20 **+$556 / 14,239 股 / 3.90c / 5-of-6**；
> size100 **+$1,177 / 33,497 股 / 3.51c / 4-of-6**；
> size300 **+$1,556 / 45,051 股 / 3.45c / 4-of-6**。只有 size20 勉强高于
> 3.83c，余量仅 +0.07c；size100/300 均低于生存门。第 7 个 live 全到期窗
> 因 10-22 到期市场目前只有 26.6%（138/519）确定结算，**不可计入，也不可用
> mark 代替 realized**。新增 `max-hours-to-end=12` 前向 A/B：size100 七窗
> **+$637 / 9,822 股 / 6.49c / 6-of-7**，2× 队列 **7.46c / 5-of-7**；
> size300 **4.61c / 6-of-7**；size20 **6.37c / 6-of-7**。这些仍只是七窗历史
> 和刚起步的前向臂，**NO-GO，不碰真钱**。详见 FINDINGS §308–309。

> **2026-10-23 21:4x 容量臂与窗口口径（最新，优先）**：新增
> `h12s4j300_8095`（max12、NO spread<4c、size300/100）。七窗历史
> **+$1,569 / 39,540 股 / 3.97c / 6-of-7**。**同七窗（我方 10-14..20 /
> 目标活动文件 10-15..21）：目标 +$1,494.73 / 267,354.4 股 / 0.56c，我方
> 绝对额 105.0%，单位 edge 约 7.1 倍；领先仅 +$74，不能称稳定超越。此前
> 把文件名当开始日算出的 +$1,789 / 87.7% 是更早一天，撤回。** 2× FIFO
> 仍有 +$1,210 / 4.12c / 5-of-7，但未过 30 天 4.0c 门。已纳入 watchdog，
> 首个非零报价自动记录。它只是前向 A/B，**不是实盘许可**；主 forward3
> 和其余 h12 臂不变。
> 另开 `h12s4j300c500_8095`（同参数、$500/城市-日期事件上限）：七窗
> **+$1,580 / 38,452 股 / 4.11c / 6-of-7 / maxevent $500**，cap300 仅 3.58c、
> cap600 4.02c，属平台区。与无上限臂分别判定，不合并。

> **2026-10-23 20:30 CST 正式 forward3 起点（优先于旧 forward2）**：11:23:04Z
> 样本在 20:21–20:24 CST 遇到 165 秒结算抓取停顿，随后 recorder 又遇到代理抖动
> （books/trades 约 20:25–20:29 CST 中断），报价不连续，已整体作废并归档到
> `data/archive_pre_forward3/20261023T122712Z/`。结算网络调用已修为 `tries=1`
>（保留 40 条件轮转/缓存），八个相关臂从零库存重启；六个主臂在
> **2026-10-23T12:30:00Z** 同时恢复非零报价，这是唯一官方起点：120h 到
> **2026-10-28T12:30:00Z**，30 天到 **2026-11-22T12:30:00Z**。当前 gate 为
> `LT_WAIT` / `FAIL:realeq`（0 fills），不是 PASS；证据见
> `data/forward3/start.json`。旧 forward2 只作审计，不混算。仍 **NO-GO，不碰真钱**。

> **2026-10-23 17:4x 目标拆账更正（最高优先级）**：目标六窗
> 10-14→19（2,048 条件 / 232,442 股 / $119,694 买入）实际为
> **pair lock +$1,018、残腿 YES −$57、残腿 NO +$612、净 +$1,572
>（+0.68c/股，5/6 窗正）**。此前 +38c 的 target YES edge 来自 closed 腿
> realizedPnl（含 merge 锁价、残腿选择偏差），不能作为可交易信号。
> 我们同六窗 NO carry 3.6–4.1c/股（**max-end 子集；live 全到期为
> 3.51/3.45c**），单位 edge 已高于目标；但真实成交率、容量和尾部风险未验证，
> **仍 NO-GO，不上真钱**。详见 FINDINGS §300–301 与 §308。
> **七窗修正：** 第七窗 10-20→21（100% 结算）三档全负（−3.60/−2.50/−4.73c）；
> 七窗 size100 **+$788/3.02c**、size300 **+$1,344/3.38c**，均低于 3.83c 生存门。
> 目标活动七窗 **10-15..21 +$1,495（+0.56c/267,354 股）**；与我方
> 10-14..21 表错开一天，只作量级参考（见 FINDINGS §317），不能直接称“对齐”。
> 当前历史不支持任何“已过关”判断；120h 前向必须恢复到 3.83c，否则 NO-GO。
> 说明：下文凡出现 `+37.49c` / “paired YES 是主引擎”的段落均为已撤回旧口径，
> 以本顶部块和 FINDINGS §301/§307 为准。

> **2026-10-23 13:xx 长期审计与当前前向（最新，优先）**：
> 目标 5–10 月 closed realized 每月为正，但 8–10 月剔除每月 top1% 条件后
> **−$5,626/−$2,976/−$3,880**；长期可独立复制的仍是干净 NO 0.80–0.90
> （**1,316 / 66,547 股 / +3.98c / 5/6 月正**）和严格 `pair cost<=0.99`。
> 0.90–0.95 只有 **+0.92c、4/6 月正**；0.95+ 为 **−2.90c**。配对条件
> **+$162,261 = lock +$77,757 + residual +$84,504**，residual 主要是 YES
> 选桶，不是无风险套利。六窗严格回放：size20 join **3.93c / 5/6 /
> maxevent $250**，10× 6.58c；size100 join **4.07c / 4/6 / maxevent $687**，
> 10× 7.89c。size20 是长期风险调整候选，size100 是绝对收益候选。
> 前向已按 ladder 下限修复重启：起点 **2026-10-23 12:44:13**，120h 到
> **10-28 12:44:13**，30 天到 **11-22 12:44:13**。旧前向数据已归档
> `data/archive_pre_floor/`，不得混算。本轮新增否决：配对 min-edge 2c/3c
> 单窗为 −$9/−$3（1c 为 +$4）；cycle 10/15s 不如 30–60s。当前 **NO-GO**，
> 未到实盘。

> **2026-10-23 16:xx 根因（优先于“NO carry 已接近目标”的乐观解读）**：
> 目标同六日 NO 0.80–0.95 的 NO 腿 **−18.08c/股**、YES 腿 **+37.49c/股**，
> 净 −$6,449；paired 子集 **+$4.4K**，clean NO 子集 −$48。目标的主引擎是
> **paired YES 选桶 + 尾部**，不是裸 NO。我们的被动中价 YES 0.10–0.50 六窗
> **−3.03 到 −3.33c、1/6 正**。容量：$7.5K vs $15K 完全相同，最大库存
> $1.2K/$3.4K，`quoted_conditions≈112 < 250`，宽覆盖额外条件 −8.77c。
> 因此当前 NO-only 前向只是“小容量子策略验证”，不是目标复制；在补上中价
> YES 选择能力/真实队列优势前，不可能靠加钱或放宽覆盖达到目标量级。
> 目标同形双边配对引擎（YES 0.10–0.50 + NO 0.80–0.95，pair_cap 0.99）六窗
> size5 **−0.60c**、size20 **−0.45c**；MERGE 为正但残腿结算吃光，配对主臂
> 继续关闭。**旧“队列缩放 1.0/0.5/0.25 完全相同”结论已作废**：0.5/0.25 被
> `max(1.0, queue_mult)` 静默抬回 1.0；clamp 已修，<1x 需重跑，>=1x 压力
> 不受影响。模型/市场融合最优是纯市场
> （Brier 0.0765 vs 模型 0.1297）。机械路径已测尽，剩余只有前向和模型重建。
> 仍 **NO-GO**，不上真钱。详见 FINDINGS §294–296。
>
> **目标 YES 的底牌：** mid 0.2–0.5 的 target YES 实际胜率 62.7%–84.1%，
> 相对 mid 的 edge +37.8～+40.9c，成交价还低于 mid 1–4c；优势是 fair value +
> maker 队列/时点，不是可滞后跟随的信号。当前模型 Brier 0.1297 vs 市场
> 0.0765，无法复制。没有模型/执行突破前，不上真钱。
> Taker 跟单（吃 ask）整体 −2.23～−2.56c / −$733～−$851，也否决。
> 条件分类器 precision 27%–32%，但小时级 maker edge 仅 −9.9c 到 +0.5c；
> 选条件不等于拿到目标分钟级 edge。仍 **NO-GO**。
>
> **前向数据缺口：** 10-23 约 13:12–16:28 断网，watchdog 16:28 重启；重启后
> stable3h 需要重新预热，日志显示 `quotes 0`，预计约 19:30 CST（11:30Z）恢复。
> 12:44 CST（04:44Z）起的 120h 不是连续样本；恢复报价后用
> `carry_gate.py --since 2026-10-23T11:30:00Z`（按实际恢复时刻）重新起算官方
> 120h/30 天窗口，恢复前的 12:44–13:12 CST 段只作旧样本，不计入新 gate。
>
> **结算口径修正：** `readiness` 原先把所有 `.done` 标记当成 100% 完成，
> 曾把 10-21 的 122/125 显示成 125/125。已改为读取 `.done.json` 的
> `final`/`n_resolved`/`n_open`；当前 10-21 实际 **122/125（97.6%，not final）**，
> 还差 3 个条件，第七窗暂不能跑。

> **2026-10-23 12:xx 执行候选更新（优先）**：join touch + 小单成为新的前向候选。
> 六窗 sticky FIFO：size20 join **4.49c/股、+$428/6d、maxevent $267**，10× 队列
> **6.93c**；size100 join **4.21c、+$958/6d、maxevent $687**，10× **8.13c**。
> size20 单位 edge 高于目标 clean NO 的 **+3.98c**（12:xx 最新口径），size100 绝对额更高。已启动
> `h8l3j20_8095`（120h 到 10-28 11:51:40）与 `h8l3j100_8095`（到 11-03 10:59:44）
> 做 size dose A/B。`live.py --show-config` 对 size20 join 做了无资金 dry-run：
> 925 个条件、22 个 quote、88 个 intent、**0 个 off-grid/undersized**，未发送订单。
> 跟随目标信号、hybrid、数量分层、深挂均已否决。仍 **NO-GO**，等 120h/30 天。

> **2026-10-23 10:xx 长期配置更新（优先于下方所有历史候选）**：
> 三臂统一 **$7.5K + ladder3 + `--ladder-budget` + book-age 300s + cycle 30s**，
> 只改变 size：`h8tier_8090_9095`（300/100，容量上限对照）、
> `h8l3f100_8095`（100/50，长期风险平衡候选）、`h8l3f50_8095`（50/25，保守下限）。
> 另有 `h8l3f20_8095`（20/10，防守观察）于 **10:48:57** 单独启动，120h 到期
> 10-28 10:48:57，不与三主臂的 10:12:07 官方窗口混算。
> 新增 `h8l3j100_8095`（size100、join touch/improve0、$7.5K、ladder3、全层预算、
> 300s）于 **10:59:44** 单独启动，120h 到期 **11-03 10:59:44**。六窗 join：
> size100 正常 **4.04c**、10× **8.25c**；size300 10× **8.64c**，但 10× 成交量
> 只有 improve1 的约 30%–50%。它是深队列下的低容量候选，不是更高频替代；
> 前向 fills/edge 成立前不改主配置。
> 官方 120h 从 **2026-10-23 10:12:07** 起算（到期 10-28 10:12:07），
> 30 天观察期到 **2026-11-22 10:12:07**。
> 五窗完全结算：size300 **+$1,596 / 36,310 股 / 4.40c**（4/5 正，maxevent $1,054）；
> size100 **+$1,415 / 32,341 股 / 4.38c**（5/5 正，maxevent $687）；
> size50 **+$947 / 24,534 股 / 3.86c**（4/5 正）。10× FIFO：size300 4.57c、
> size100 3.90c。size200 被两侧夹击（3.70c/10× 3.60c），不进入官方臂；
> 单事件成本上限 $750 在 10× 仅 3.33c，正式否决。
> **第六个完整结算窗（10-19→20，只回放 10-20 到期市场）是负日：**
> size300 **−$58**、size100 **−$61**、size50 −$14、size20 +$26；目标同日 +$366。
> 六窗合计 size300 **3.67c**、size100 **3.63c**、size20 3.61c、size50 3.28c，
> **全部低于 3.83c 先验**。五窗 4.38/4.40c 只是有利样本，不能再当长期预期。
> 条件成本上限 $200/$300 六窗只有 3.42/3.36c，`complete_naked` 只有 0.41/0.57c，
> 均否决。120h 现在必须证明 edge 能恢复，而不是形式检查。
> 目标 6 个月长期证据：+$32,488 / $2.2047M = 1.47%；配对 +$169,472，但裸 YES
> −$39,100、裸 NO −$83,578、open 残留 −$14,306。真正跨月存活的是干净单腿
> NO 0.80–0.90：66,553 股、realized +3.98c、5/6 月正、37/42 城正；目标单事件
> 成本中位 $42、p99 $223、最大 $442。长期复制的是“小单、广覆盖、不押单事件”，
> 不是配对/方向预测/CONVERSION。10-21 之后 CLOB 仍未结算，历史只到 10-20 六窗；
> 当前仍 **NO-GO**，等三臂 120h + 30 天真实前向。
> 详见 `FINDINGS.md §280`、`PLAN.md` 顶部。

> **历史记录（已被上方 10:xx 覆盖）— 2026-10-23 08:xx 长期研究更新**：
> 当前研究主候选是 **`h8tier_8090_9095`**：NO 0.80–0.90 报价 300 股、0.90–0.95
> 报价 100 股，stable3h≤3c、NO spread<2c、ladder3、FIFO improve1、$6.5K 上限、
> **book-age 300s**。官方 120h 从 **2026-10-23 09:30:22** 起算；旧 900s 样本
> 已归档，不计入 gate。
> 长期先验 **+3.83c/股**；120h 门槛为 **≥3.83c + 200 fills + $2K 买入 + 真实结算
> 覆盖≥95%**。目标长期账本已确认是“配对主引擎 + 裸腿亏损”的净结果，配对不是无风险
> 套利；可复制核心是 NO favorite carry，不重启配对主臂。120h 只是生存门，
> **宣称长期稳定至少 30 天**，并看逐日/逐 cohort/逐事件正收益比例与 top-event 集中度
> （`carry_gate.py --long-term-days 30` 已输出）。当前臂约 1h、个位数 fills、realized 0，
> 仍 **WAIT / NO-GO**。
> 详见 `FINDINGS.md §263`、`TARGET_LONGTERM_ANALYSIS.md §0-D`。

> **历史记录（已被上方 10:xx 覆盖）— 2026-10-23 06:xx 状态：仍 NO-GO。** 下方所有 +$805/+$511、size15/30/45
> 日收益表述均为历史记录。目标数据刷新后为 **+$32,488 / $2.2047M = 1.47%**
> （57,892 closed + 21,000 open）；干净单腿 NO 0.80–0.95 的长期已实现 edge 为
> **+3.22c/股**（事件聚类 CI [+2.77c,+3.64c]），0.75–0.80 的结算 CI 跨零。
> **容量主候选：NO 0.80–0.95, stable3≤3c, spread<2c, ladder3, no-horizon, FIFO,
> size100, $6.5K 库存上限**。五窗正常 **+$1,764 / $29.48K buys / 5.98% /
> maxinv $6.44K，5/5 天正**；2× 队列 +$1,498；3× 队列 +$1,201（maxinv $5.39K）。
> 4× 队列仍 +$1,072（maxinv $5.07K，4 正 1 负）。
> 目标保守同期基准 expiry 10-15→19 为 +$1,243（约 $249/天），所以正常队列已略超、
> 3× 队列接近打平。**保守候选 size50 + $6.0K 上限：+$1,373、maxinv $5.72K；
> touch-sized 作为最低执行风险对照（+$591、maxinv $3.09K）；size200 仅激进上限。**
> 未参与筛选的 10-13 尾段 14h：size100 +$150 / $1.40K（10.71%，2× 队列 +$128），
> 100% settle coverage，说明剂量曲线不是纯粹五窗拟合。
> 新臂 **`h8l3f100_8095`（主）/ `h8l3f50_8095`（保守）/ `h8l3n_8095`（touch）**
> 已于 06:13 启动；旧 forced-size 臂只作剂量上限对照。
> **120h carry gate（realized、eq_mkt、maxDD、≥95% settle coverage）全部 WAIT**。
> 仍是 5 天历史，不能上真钱。详见 `CONCLUSION.md` 顶部与 `FINDINGS.md` §253–256。
> **预注册判定**：进入 $8K 实盘演练还要求 **unit edge ≥3.22c/股**；
> 宣称稳定超越目标要求 **≥4.0c/股且持续至少 30 天/两个月**。命令：
> `python3 scripts/carry_gate.py --min-age 120 --min-unit-c 3.22`。

> 目标:复现参考账户 `0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D` 的天气做市执行骨架，
> 但**不复制它的负 EV 尾巴**。刷新后的完整数据(57,892 closed + 21,000 open)在 2026-05→10 的
> 6 个完整月净 **+$32,488**、每月为正（3 月 +$1、4 月 −$2 可忽略），但仅占 $2.2047M
> 生命周期买入的 **1.47%**(FINDINGS §255)。旧的 −$57.1K 是截断数据,已作废。
> 实盘目标是正 EV,不是成交量。
> **代码侧与本地证据链已就绪,但研究结论尚未 FINAL(截至 2026-10-21 22:35 CST)。**
> `final_audit --symmetric-only` = **10/11 PASS,只剩 `batches 6/8`**(历史对称门禁,非当前策略)
> (coverage/acceptance/criterion1/batch-deltas/verdict/prereg/ledger/fills/arms(20)/
> preflight 全 PASS)。10-14..10-19 六批 **100% 结算**,10-15..10-19 **ACCEPTED 6/6**,
> 10-19 Δbatch **+$22.50**(对称胜)。
> **唯一阻塞是外部 UMA 结算(不是代码)**:10-20 仍 **37/195**,其中 157/158 未结条件
> 报 **"no UMA proposal indexed"**;抽查市场 `endDate=2026-10-20T12:00:00Z`、
> CLOB `closed=false`——预言机还没提案,无法也不应提前按价格结算。10-21 0/125、
> 10-22 0/12。
> **策略决定(2026-10-22 23:xx 修正)**:对称策略已被保守回测判死(−2.43c/股,§160),
> **实盘候选改为 favorite-only**(`h8fav6f`/`h8fav6g`,见下)。`final_audit --symmetric-only`
> 是历史门禁,不再代表实盘策略;当前实盘门禁以 favorite-only 的真实 settle 为准。
> **一键判定**:`python3 scripts/readiness.py` 把下面六道硬门聚合成一个 GO/NO-GO
> (并打印 10-20/10-21 的外部 UMA 结算进度),退出码 0 = 可上小资金实盘。
> **上线硬门(全部满足才通知用户上 VPS)**:①`CONCLUSION.md` 改为 **FINAL**;
> ②`verdict_preflight.py` → **READY**;③`forward_gate.py --min-age 120` 有候选 **PASS**;
> ④**band 候选 `h8fav8095`/`h8fav8595` 影子 ≥24h realized/marked 为正**;
> ⑤**band 候选真实 settle 净为正**(10-23/10-24 cohort,受 UMA 延迟影响);
> ⑥**4h 小额实盘演练通过**(mid-fill ≥1c、无裸腿失控、奖励记账正常)。
> `h8fav6f`/`h8fav6g`/`h8fav6f20`/`h8fav6h6` 只作对照,不再作为实盘门禁。
>
> **[2026-10-23 01:4x 长期复核，覆盖下文旧的容量/候选表述]** 目标 8–10 月的真实引擎是
> “size 约 5 股、200+ 条件、双边被动买、快速 MERGE/CONVERSION”，不是只买 NO 的 carry。
> 本地长期主候选因此改为 **`h8s5`（size5/最高温/$8K 双边）** 及其干净变体
> **`h8s5y10`（仅剔除 YES<0.10 深尾）**；`h8fav8595m3t15/30/45` 保留为 carry 对照。
> 33h 影子中 `h8s5` 盯市 **+$326**，但 `h8fs10`/`h8fav6f` 因裸腿盯市约 **−$1.2K/−$1.7K**；
> 样本太短，不能据此宣称长期正收益，也不改变“未完成 settle/队列验证前不上真钱”。
> **量级 caveat**：h8s5 仅买约 $4.6K/天（目标 $19K–$29K/天）；按目标 1.45% 毛利约
> $67/天，+$326/33h 对应 5.2% of buys，不能当 run-rate。FIFO queue 仅复现 83% 成交；
> 目标 4 个完整日的同窗配对锁利 $38–$238/天，首腿→MERGE 中位 1–2h，15 分钟内仅 4%–8%，
> 所以不能用 900s flatten。
> **配对引擎尚未过关**：size10+join+minYES 三天为 +$156/−$128/−$517，NO-first 为
> +$58/−$103/−$396，均被裸腿 mark 拖负；目标同日配对锁利 +$252/+$234/+$187。
> 当前长期最稳证据是 NO 0.85–0.95 carry（8/8 天、49 城多数正、size15 约 $123/天），
> m3 前向臂仍在 3h warm-up；在其 24h 影子 + 首批 settle 通过前不上真钱。
> 容量修正：m3 的实际覆盖是 **1,279/1,307=97.9%**（“18 条报价覆盖不足”不成立）；
> 按 7.9 天和真实 quote size 截断，size15 约 **$123/天**、size30 约 **$191/天**；
> 无队列损失的全成交上限为 size15/30/45 = **$140/$216/$263 每天**，成本
> **$1.9K/$2.85K/$3.45K 每天**。旧“$194/天、$6.3K/天成本、需 18 报价补偿”均作废。
> **预计时间线**:10-20 到 100% 约 **10-25~29**(157 个未结里有 **16 个真正未定**的
> 最低温市场:Seoul/London/Istanbul/Tel Aviv,若进 UMA 争议最长可拖 7 天),
> 10-21 随后再延 1–2 天;forward gate ~10-26。**不会早于 10-26,更可能 10-28 之后。**
> **实盘候选(2026-10-23 03:xx 最新)**:保守 fill_model 下 0.60+ 为 −1.78c，
> NO 0.80–0.95 为 +1.00c（已结算 +1.62c），0.90–0.95 为 +2.26c。
> 再叠加 **3h 价格稳定 ±1c + NO spread<2c**：5 天 tape **+6.32c/股、99.26% 胜率
> （407 笔仅 3 亏，总亏损 $41 占利润 3.5%）**、8/8 天为正、两个半样本 +6.31/+6.33c。
> **旧“$194/天”已修正为：size15 ≈ $123/天、size30 ≈ $191/天（7.9 天、真实 size 截断）；
> 全成交上限 size15/30/45 = $140/$216/$263 每天。** 覆盖回放为 **97.9%**，所以成本主要来自
> 队列/逆向选择，不是报价槽位。`h8fav8595m3t45` 已加入作为执行探针；不要把上限当已实现。
> 备选：`h8fav8595s3t30`（$121/天、99.3%、$1.7K/天，最稳）；
> `h8fav8595nt15`（$183/天、96.1%、$3.8K/天，容量对照）。
> 当前 frontrunner = **`h8fav9095s3t`**（需 3h warm-up，约 03:2x 开始报价）；
> `h8fav9095`/`h8fav8595`/`h8fav8095` 作带宽对照；`h8fav6f`/`h8fav6f20`/`h8fav6h6`
> 只作研究/高成交量对照。最终以影子 ≥24h + 真实 settle 决定，不预设赢家。
>
> **2026-10-22 17:4x 更新**：①逆向选择核查——h8fav6f +10min pickoff 34.8%、均值漂移 −0.68c，
> merge edge(~5-6c)扣后仍正，影子收益可信(§152)。②超越目标的杠杆：目标 size5 拿不到流动性
> 奖励(§115)；新增 `shadow_h8fav6f20`(favorite 腿放大到 rewardsMinSize=20)测 merge 在 size20 是否
> 存活,并为“merge+奖励”双收益铺路——奖励需实盘首日单独记账验证。③最终候选仍以 G6(h8fav6f
> 10-22 真实 settle>0)+ h8fav6f20 尺寸存活为准,未过不得上真钱。
>
> **奖励杠杆(修正 §208, 2026-10-23 00:4x)**:$1,284/天是 164 市场峰值上限,**不是可持续 run-rate**。
> 按 `h8fav6f20` 当前真实挂单,`reward_watch` 只有 **8–10 个 reward-eligible 市场、约 $28/天上限**;
> 148 个 active interval、225/226 裸腿、cash −$6,290、manual mark +$4。原因是便宜对侧 size5
> 低于 `rewardsMinSize=20`,且资金被裸腿占用。奖励只能当 **$28/天量级** 的补充,不能作为
> favorite-only 盈利性的主论据;若要放大,需两边都 20 股 + 更多资本,超出 $8K 的舒适范围。
> 三条独立证据（目标自身反事实 +$288/7.7h、两天 tape +4.04¢/股、forward arm）
> 都指向 `min_leg_price=0.60`。
> 并行研究 arm(不参与主判据):`shadow_h8c30`(cycle 30s 测重挂深度)、
> `shadow_h8fs`(贵腿 size 10)、`shadow_h8dg`(min_p_side 0.08 死腿过滤)。
> **在该命令输出 ALL CHECKS PASSED、`CONCLUSION.md` 改为 FINAL、且
> `verdict_preflight.py` 报 READY 之前,不要上真实资金。**
>
> **实盘双重锁复验(2026-10-20)**:`live.py` 默认锁定;
> `--probe-order --live --confirm-live` 实测输出 `REFUSED: real orders are locked`
> 并 `exit=2`,不创建 client、不签名、不发单。systemd 的 `ConditionPathExists`
> 是第二道锁。

---

## 0. 已经证明过的东西(不用再怀疑)

| 节点 | 证据 |
|---|---|
| 协议迁移 | 旧 neg-risk 交易所已死;新 = **CTF Exchange v2** `0xe2222d27…`(链上 160k+ 日志) |
| 订单格式 | EIP-712 domain v2 + 11 字段 Order;`hashOrder` 链上复现;真实成交签名可恢复 signer |
| 签名类型 | 代理钱包 → **signatureType=1 (POLY_PROXY)**;SDK 签出的摘要与独立参考**逐字节一致** |
| 抵押物 | 天气仓位是 **wcol** 抵押(CTF id 用 wcol 派生);交换用 **pUSD** |
| MERGE | 走 `NegRiskCollateralAdapter(0xadA20056…)`;SDK 构造的调用**逐字段等于**目标钱包真实成交 |
| REDEEM | 同一 adapter,`redeemPositions(pUSD,0x0,cond,[1,2])`(selector `0x01b7037c`) |
| 授权 | 目标钱包对全部现货/neg-risk 合约 pUSD allowance = MAX、CTF `isApprovedForAll=1` |
| 手续费 | **maker 0**,taker 5%;目标账户在成交里是 maker(`makerFeeAmounts` 全 0) |
| 策略经济性 | 盈亏平衡配对率 **r = 1/3**;我们影子盘 r ≈ 0.44,目标 ≈ 0.50 |
| 模型校准 | Brier 0.062(基线 0.083);`locked_lost = 0` —— **注意**:绝对校准好 ≠ 有预测优势,见下节 |

复现这些结论:

```bash
python3 scripts/live.py --check                       # 协议常量
python3 scripts/exchange_v2.py --verify               # 链上 hashOrder 自检
PRIVATE_KEY=0x<任意一次性密钥> python3 scripts/live.py --sign-check   # 签名交叉校验(不发单)
python3 scripts/verify_merge_path.py --sdk            # MERGE/REDEEM 路由(不发交易)
python3 scripts/gate_scorecard.py                     # 天气模型校准
python3 scripts/target_r.py                           # 我们 vs 目标的配对率
```

---

## 0.1 4g 判定结果(2026-10-15 夜)与对上线决策的含义

**A/B(判定标准事前写死,§64.3 判据 2:只用 realized+settled)**:
对称盘胜——`$301.40` vs 门控盘 `$243.37`(报告:`data/post_settle_2026-10-14.txt`);
三个独立市场口径(tape-mid / CLOB hist / live book)与 realized 同向。
门控盘唯一赢的维度是**资金效率**(+14.14% vs +11.96%,因它占用更少库存),
配平率 r ≈ 0.44/0.50 均高于盈亏平衡线 1/3。

**模型 vs 市场(判据 1 历史版,`edge_ledger.py`,同刻配对 Brier)**:
1~6h 尾部,市场显著优于我们的天气模型(n=232~389 个独立条件,
配对差 +0.034~+0.077,t=+4.6~+5.9,我们更准的比例仅 33~39%)。
含义:

1. **不要指望天气模型的预测 alpha**——`eq_wx` 类标记会系统性虚高
   (影子盘 eq_wx $769/$1090 vs 已实现 $301/$243 即为实证);
2. 价值门控的价值在**尾部风控**而非选股:dead-but-WON 仅 0.13%
   (min_p=0.02,14 天 3103 次判定)、locked-lost 0(`gate_scorecard`);
3. 策略的经济性回到**做市本身**(队列/库存/merge,§62/§63/§65);
   上线后监控指标应以 realized+配对率 r 为主,而不是模型期望值。

批次级判据 1/3(10-15 批次冻结登记 410 行,**关市前冻结**、含 model+market 列)
由 `post_settle` 自动跑(阈值 80%,报告落定后 `.done` 冻结);10-16 起每批已自动判完。

**运维前置(实证)**:笔记本合盖休眠会冻结全部守护进程(2026-10-15 实测停摆
2h42m + 唤醒后代理楔死 ~2.5h,追补打印因 interval 过期无法回放成交);
AC 下已挂 `caffeinate`(仅防空闲休眠),跨夜/结算窗口请勿合盖。
就绪检查:`python3 scripts/verdict_preflight.py`(一条命令出 READY)。

---

## 1. 硬性前置(只有你能做)

1. **非受限地区**的 Polymarket 账户(需能通过 KYC + 能访问 clob.polymarket.com)。
2. 持有**代理钱包**(Polymarket 网页端标准账户)及其**控制私钥**。
   - 不要用全新的裸 EOA:那会触发 SDK 的 deposit-wallet 部署流程,需要
     Builder/Relayer API key。
   - 判断方式:`--sign-check` 输出 `signatureType: 1` 即正确。
3. **pUSD 余额**:通过 Polymarket 充值/ramp，或按官方文档用 CollateralOnramp
   将 USDC.e 包装为 pUSD。当前 merge/redeem 返还 pUSD，可直接继续交易。
4. 用户当前计划资金 **$1,000**;对应实盘 profile `cap1000_atcap3c`
   (`max_exposure=1000`, paper state
   `data/shadow_combined_cap1000_q25_low20_atcap3c_8095`)。这是小资金烟测,
   不要按旧 `shadow_c8k`/$8,000 计划启动。

### 1.1 运行主机:必须用常开 VPS,不要用笔记本

本地笔记本只用于回测和研究。实盘必须部署到 24/7 常开主机,因为本机已实测过
合盖休眠冻结守护进程、代理楔死、`books.jsonl` 停写 469min 级断档;这些在回测里
是污染,在实盘里就是漏报价/漏成交/库存失控。

最低要求:

- Polymarket 允许的地区;先实测到 `clob.polymarket.com` 的延迟和丢包,再选机房。
- 2 vCPU / 4GB RAM / ≥100GB SSD(磁带和日志增长快),有线网络,禁止休眠。
- `systemd` 托管 `watchdog`(它再托管 recorder/sweeper/shadow/post_settle/
  finalize/adjudicate),`Restart=always`;live 单独一个 service。
- NTP 时间同步、磁盘水位告警、进程/心跳告警、日志轮转;至少一个外部监控探针。
- 私钥只放 `/etc/poly-weather.env`(`chmod 600`),不进 git、不进 shell history。
- 实盘钱包与研究盘隔离;同一私钥不要同时在笔记本和 VPS 跑。

模板在 `deploy/README.md` 和 `deploy/systemd/`;实盘路径有**双重锁**:
`live.service` 的 `ConditionPathExists` 与 `live.py` 自身的
`require_live_unlocked()` 都要求 `/etc/poly-weather/ALLOW_LIVE`(或手动运行时
`POLY_ALLOW_LIVE=1`)。未完成 FINAL 前不要创建该文件/设置该变量——手动执行
`--live --confirm-live` 也会被拒绝(exit 2,不签名不发单)。

环境变量:

```bash
export PRIVATE_KEY=0x...        # 控制代理钱包的私钥
export POLY_FUNDER=0x...        # 代理钱包地址(持仓在它上面)
# 不设 POLY_FUNDER 时代码会自动派生 POLY_PROXY 钱包并打印(§61.7);
# 只有资金在别的钱包上时才必须显式设置。
# 如本机 DNS 污染 *.polymarket.com 才需要:
# export ALL_PROXY=socks5h://127.0.0.1:10808 HTTPS_PROXY=$ALL_PROXY
# VPS 直连时显式设为空值(删除变量仍会使用默认本地 SOCKS5):
# export PM_PROXY=
```

---

## 2. 逐节点上线(每步都有明确的「通过标准」)

```bash
# ① 只读连通性 + 协议常量
python3 scripts/live.py --check
#    通过: 打印 exchange=0xe2222d27… / collateral=pUSD / sample book OK

# ② 就绪检查(只读,绝不下单)
python3 scripts/live.py --preflight
#    通过: VERDICT: READY
#    必须全绿: signer/wallet/wallet_type、gasless、链上 approvals、
#              pUSD 余额 > 0、无异常挂单
#    另有两行结算信息(只读): mergeable pairs / redeemable —— 账户现在能回收多少
#    ACTION NEEDED 项要先解决(典型:pUSD 余额为 0 -> 去 ramp)

# ②b 结算动作排练(只读,不发交易)
POLY_FUNDER=0x<你的代理钱包> python3 scripts/live.py --merge --redeem
#    打印: "N wallet conditions would merge (amount='max', chain-resolved)"
#          "M resolved positions, ~$X value"
#    这一步同时是 SDK 列表语义的自检:若两行都是 0 而账户明明有配对/已结算仓位,
#    说明 Paginator 解包坏了(见 FINDINGS §61.1)

# ③ 签名格式交叉校验(不发单;无 POLY_FUNDER 时自动派生代理钱包=实盘路径)
python3 scripts/live.py --sign-check
#    通过: signatureType=1 + "ECDSA recovers … match signer: True"
#          + on-chain hash 一致 + "exchange accepts the EOA signature: True"

# ④ 【关键一步】证明 CLOB 接受 v2 订单体
#    先解锁(仅在 FINAL + preflight READY 之后):
sudo install -m 600 -o polyweather -g polyweather /dev/null /etc/poly-weather/ALLOW_LIVE
#    或临时手动运行: export POLY_ALLOW_LIVE=1
python3 scripts/live.py --probe-order --live --confirm-live
#    做的是: 下 1 张「比最优买价低 3 tick」的极小 post-only 单(物理上不会成交),
#            确认 /order 接受后立即撤单。风险≈0。
#    通过: 订单被 ACCEPTED(不是 Rejected)，且撤单成功

# 注意：下面两步是旧单-sleeve 路径。执行 base5/tail5 时改用
# `python3 scripts/live_combined.py --loop ...`（见 §0 canonical 命令）。
# ⑤ 小额真机循环
python3 scripts/live.py --loop --interval 90 --merge --redeem         # 先 dry-run 看意图
#    dry-run 会打印意图样本 + `off-grid|undersized|out-of-range` 计数,该计数必须为 0
#    (离 tick 网格 / 低于最小量 / 价格出界 都会被 CLOB 拒单)
python3 scripts/live.py --loop --interval 90 --live --confirm-live --merge --redeem
#    通过: 出现真实成交 -> 对侧腿被自动撤 -> 配对后 MERGE -> 结算后 REDEEM

# ⑥ 运行监控(另开终端)
python3 scripts/status.py
python3 scripts/reconcile_settle.py
python3 scripts/adjudicate.py
```

---

## 3. 上线后每次成交都必须成立的不变量

- **成交即撤对侧腿**:每轮先 `detect_new_fills` 再 `cancel_opposite`——陈旧对侧腿
  绝不允许把配对成本推过 $1;成交游标**只在撤单成功后**才推进(§61.3)。
- **MERGE 金额用 `"max"`**:由 SDK 读**链上余额**解析,本地陈旧库存永不致死;
  每个 condition 独立调用,一个失败不影响其它(§61.2)。
- **SDK 列表必须解包 `Paginator`**:`list_positions` / `list_open_orders` /
  `list_account_trades` 返回的是 `Paginator`,直接迭代只拿到 `Page`(§61.1)。
- **配对成本 ≤ $0.99**:报价引擎在 `1 − min_edge` 处截断。
- **总敞口 ≤ `max_exposure`**($2000):含已有库存成本。
- **只挂 maker**(`post_only=True`);吃单要付 5% 手续费。
- **撤单作用域**:只撤「我们报过价的天气 token」;账户里手动单/其它策略单**不动**。
- **MERGE/REDEEM 全走官方 SDK**(自动选对 adapter + pUSD);
  当前协议返还的是 **pUSD**,回收后可直接用于后续 BUY。

关键参数(`scripts/live.py` 顶部 `CFG`,与影子盘**完全一致**):

```python
size=20, min_edge=0.01, tick=0.001, improve=1,
min_vol24=25, max_spread=0.15, mid_tol=0.02, min_p_side=0.02,
max_quotes=250, max_exposure=2000.0
```

---

## 4. 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `--sign-check` 输出 `signatureType: 3` | `POLY_FUNDER` 与控制私钥**不匹配**(SDK 回退到 deposit-wallet/session 路径)。检查两者是否成对。 |
| `Gasless transactions require a Builder API Key or Relayer API Key` | 用裸 EOA 触发了 deposit-wallet 部署。用**已部署的代理钱包**当 `POLY_FUNDER`。 |
| 订单被 Rejected | 看打印的 `code`:`not_enough_balance`=pUSD 不足;`post_only_would_cross`=价格穿价;再检查 price 是否在 tick 网格。 |
| 撤单显示 `cancelled n/m ... REFUSED` | CLOB 用 `not_canceled` 报部分失败(不抛异常);策略会**保留成交游标**并在下轮重试撤单。 |
| `merge` 报错 | 天气市场是 neg-risk + wcol;必须走 SDK(自动 `0xadA20056…`)。手写 `CTF.mergePositions(USDC,…)` 必 revert。 |
| 仓位赎回不了 | 市场未 `closed`(gamma 判胜 ≠ CLOB 已关闭,通常滞后数小时);`--redeem` 会每日重试。 |

---

## 5. 上线前的最后自检

```bash
python3 scripts/test_paircap.py
python3 scripts/test_shadow_state.py
python3 scripts/test_live_logic.py
python3 scripts/test_settle.py
python3 scripts/test_exchange_v2.py
python3 scripts/test_adjudicate.py
python3 scripts/test_watchdog.py
python3 scripts/test_queue_check.py
python3 scripts/test_queue_replay.py
python3 scripts/test_preregister.py
python3 scripts/test_capital_efficiency.py
python3 scripts/test_cohort_mark.py
```

十二项全 PASS 即可按 §2 顺序上线。

**诚实下界(§63)**:上实盘前先看 `python3 scripts/queue_replay.py --state-dir data/shadow`
与 `... data/shadow_vg` —— FIFO 队列模型下的 realized 才是可以拿去和成本比对的数
(§62 的「只算队首」偏乐观;§63 把队首/join 的量直接做进成交计算)。
`status.py` / `adjudicate.py` 已有常驻行,滚动证据写在 `data/queue_replay.jsonl`。

---

## 6. 向前门槛(2026-10-21 新增):什么叫"全部测试通过"

历史机器门禁(`final_audit.py --symmetric-only` ALL PASS + `CONCLUSION.md` FINAL +
`verdict_preflight.py` READY)只证明**历史判定链**完整;对称策略已被判死(§160)。
当前实盘策略是 **favorite-only**,上真钱前必须过
**向前实盘配置门槛**,因为影子盘 realized 才是策略能不能赚钱的直接证据。

### 6.1 候选配置(全部在跑)

| arm | 配置 | 作用 |
|---|---|---|
| `shadow_h8s5` | 仅最高温 / $8k / 5 股 | 目标画像 |
| `shadow_h8f50` | 上者 + 贵腿报价向 mid 0.5 | C7 增量 |
| `shadow_tight` | 全温度 / 仅 spread≤5¢ | 判定"紧价差"是否可替代"最高温" |
| `shadow_c5k` | 全温度 / $5k | 全温度对照 |
| `shadow_c8k` | 全温度 / $8k | 资金对照 |
| `shadow_h8c30` | h8s5 + cycle 30s | C9 重挂深度(早期 +28% 成交率) |
| `shadow_h8fs` | h8s5 + 贵腿 size 10 | C10 贵腿加码(早期 merge 利润率 6.3%) |
| `shadow_h8dg` | h8s5 + min_p_side 0.08 | C11 死腿过滤(早期库存毒尾 11%→4%) |
| **`shadow_h8fav6f`** | **min_leg 0.60 + max_yes 0.70 + fav10@0.60** | **当前 frontrunner；realized +$284 / MARKED +$200** |
| `shadow_h8fav6g` | min_leg 0.60 + max_yes 0.70 + fav10@0.80 | challenger；realized +$175 / MARKED +$34 |
| `shadow_h8fav6h6` | 同 h8fav6f，但只做关市前 6h | 时间门 A/B（14:00–20:00 CST 窗口） |
| `shadow_h8fav85` | NO ≥0.85，size10 | 甜点区上沿 A/B |
| `shadow_h8fav8595` | NO 0.85–0.95，size10 | 干净数据甜点区（+6~+9c/sh），刚启动 |
| `shadow_h8fav8095` | NO 0.80–0.95，size10 | 独立 tape 确认的宽甜点区（+5~+11c/sh），刚启动 |
| `shadow_h8fav6` | min_leg 0.60 + max_yes 0.70 + size 5 | 最低资本/最保守剂量 |

### 6.1b 带宽 A/B 矩阵(2026-10-23 新增)

| arm | 价格带 | 入场 | size | 当前状态 |
|---|---|---|---:|---|
| `h8fav8095` | NO 0.80–0.95 | 全天 | 10 | 刚启动，成交量优先 |
| `h8fav8595` | NO 0.85–0.95 | 全天 | 10 | 刚启动，每股优先 |
| `h8fav9095` | NO 0.90–0.95 | 全天 | 10 | 保守结算 edge 最高(+2.26c) |
| `h8fav9095h6` | NO 0.90–0.95 | 关市前 6h | 10 | 提高周转(0.91 轮/天) |
| `h8fav9095s3t` | NO 0.90–0.95 | 全天，3h 稳定 + NO spread<2c | 10 | 高 edge/低容量；需 3h warm-up |
| `h8fav8595s3t30` | NO 0.85–0.95 | 全天，3h 稳定 + NO spread<2c | 30 | 稳：$121/天、99.3%、占用 $1.7K/天 |
| `h8fav8595nt15` | NO 0.85–0.95 | 全天，nontoxic + NO spread<2c | 15 | 容量对照：$183/天、96.1%、占用 $3.8K/天 |
| **`h8s5`** | **最高温 / 双边 / size5** | **目标近期形态；33h 盯市 +$326，样本短** | **5** | **长期主候选基准** |
| **`h8s5y10`** | **h8s5 + 剔除 YES<0.10** | **干净 A/B；刚启动** | **5** | **验证配对质量是否提升** |
| **`h8fav8595m3t15`** | **NO 0.85–0.95** | **|3h 动量|≤3c + NO spread<2c** | **15** | **carry 对照：+6.69c、98.5%、8/8 天正；实际约 $123/天** |
| `h8fav8595m3t30` | NO 0.85–0.95 | 同上，size30 | 30 | carry 尺寸探针；实际约 $191/天 |
| `h8fav8595m3t45` | NO 0.85–0.95 | 同上，size45 | 45 | 全成交上限约 $263/天；需队列验证 |
| `h8fav85` | NO 0.85+ | 全天 | 10 | 含 0.95+，作上限对照 |
| `h8fav6f` | 腿 ≥0.60 | 全天 | 5/10 | 高成交量对照，保守口径 −1.78c |
| `h8fav6f20` | 腿 ≥0.60 | 全天 | 20 | 奖励/尺寸研究，实际奖励 ~$28/天 |

**决策规则**：至少 24h 影子数据 + 首次真实 settle 后，按
`realized/marked > 0`、`mid-fill ≥1c`、`结算胜率 ≥99%`、`无裸腿失控` 四条同时满足选赢家；
不满足就继续跑，不上真钱。不要用单条结算或单日 P&L 选 arm。

### 6.2 选择标准(同一 ≥5 天窗口)

**硬约束(全部满足才算赢家)**:
1. `realized > 0`(verdict 口径,merge+settle)
2. 最大回撤 `< 25%` 资金
3. 配对率 `r ≥ 40%`
4. `+10min pickoff ≤ 35%`

**优化目标**:在四项硬约束全部满足的候选里,按 **strict 队列下界的净 EV** 取最优。

> 原"判据 5:成交密度 ≥3 笔/分钟"已降为**加分项/非否决**(见 `CONCLUSION.md` §0-A6)。
> 依据:10s 周期可把重挂压到 27s、复现目标节奏,但 pickoff 从 30–34% 升到 68%,
> 即高密度成交是毒流;目标是亏损基准(−$56.9K),复制其密度=复制亏损。超越目标
> = 在 pickoff 纪律下做正 EV,而非追成交量。此修订不放宽盈利能力要求。

达到后,赢家成为实盘配置;否则继续迭代,**不上真钱**。

### 6.3 上真钱的顺序(不可跳步)

1. 机器门禁全绿 + 向前门槛达标
2. VPS `deploy/preflight.sh` READY(账户/授权/余额/CLOB 连通)
3. `--probe-order` 一笔极小远价 post-only,确认 `/order` 接受并撤单
4. **4 小时小资金演练**($500–1000,只跑赢家配置),核对真实成交率/滑点/奖励
5. 演练无异常后才把资金升到 $8k;`ALLOW_LIVE` 只在这一步创建

### 6.4 实盘启动命令(赢家配置)

> **2026-10-25 起：** 本节与 §6.5 保留的是旧单-sleeve `live.py` 命令。
> 当前 base5/tail5 双 sleeve 候选必须使用 `scripts/live_combined.py`；
> 两套入口不要混跑，也不要让 `live.py` 去执行 combined 参数。

`live.py` 现在支持与 shadow arm **完全相同的配置参数**(`--highest-only /
--max-exposure / --size / --max-spread / --min-edge / --fav-improve-frac /
--fav-size / --fav-size-min / --min-p-side / --min-yes-mid / --min-leg-price /
--max-leg-price / --max-yes-mid / --improve / --premium-size / --premium-size-min`)。
**历史首选（保留作回退）是 `h8fav8595m3t15`：
NO 0.85–0.95、|3h 动量|≤3c、NO spread<2c、size15；需要 3h warm-up。**
长期研究主候选已改为 §6.5 的 `h8tier_8090_9095`，仍在 120h 前向验证中。
备选 `h8fav8595s3t30`（size30，最稳）和 `h8fav8595nt15`（nontoxic，容量对照）。
先离线确认候选生效配置：

```bash
python3 scripts/live.py --show-config \
  --highest-only --max-exposure 8000 --size 15 \
  --min-leg-price 0.85 --max-leg-price 0.95 --max-yes-mid 0.70 \
  --stable-3h 0.03 --max-no-spread 0.02 \
  --fav-size 15 --fav-size-min 0.85
# 应打印 min_leg_price=0.85、max_leg_price=0.95、stable_3h=0.03、
# max_no_spread=0.02、size=15；稳定过滤器在离线计数时会临时关闭（需3h历史）
```

正式启动(需先有 `/etc/poly-weather/ALLOW_LIVE`)。**必须带齐所选候选的全部门槛
flag,否则会退回亏损的对称默认档**;`--interval 30` 与 systemd 单元一致:

```bash
python3 scripts/live.py \
  --highest-only --max-exposure 8000 --size 15 \
  --min-leg-price 0.85 --max-leg-price 0.95 --max-yes-mid 0.70 \
  --stable-3h 0.03 --max-no-spread 0.02 \
  --fav-size 15 --fav-size-min 0.85 \
  --merge --redeem \
  --loop --interval 30 --minutes 10080 \
  --live --confirm-live
```

> **stable3+tight 变体(2026-10-23 03:2x)**:若影子 `h8fav9095s3t` 通过,实盘命令追加
> `--stable-3h 0.01 --max-no-spread 0.02`;它需要 **3h warm-up**(启动后前 3h 不报价)。
> 5 天 tape: +6.32c/股、99.76% 胜率、约 3,660 股/天、$231/天,占用约 $3.4K/天。
>
> 校验(2026-10-23 02:0x):`--show-config` 正确解析为 min_leg_price=0.8 /
> max_leg_price=0.95 / max_mid=0.7 / fav_size=10 / fav_size_min=0.8 / size=10 /
> max_exposure=8000，并从实时盘口生成 **102 条报价、0 条 off-grid/undersized**。
> `h8fav8595` 只需把 `--min-leg-price` 改成 0.85、`--fav-size-min` 改成 0.85。
> systemd `poly-weather-live.service` 的 ExecStart 在实盘演练通过后再同步。

注意:`shadow.make_quotes()` 读的是 `shadow.CFG`,所以 `live.apply_config()`
会把每个覆盖同时写进 `live.CFG` 和 `shadow.CFG`;只设前者会让实盘悄悄跑回
"全温度 / $2k / size 20"的亏损默认档(已有回归测试 `test_config_plumbing`)。

### 6.5 长期分层候选（研究主候选，尚未获准实盘）

目标 6 个月干净单腿 NO 的长期数据不支持把 0.80–0.95 当同一价格带：
0.80–0.90 已实现 **+4.33c/股**，0.90–0.95 只有 **+1.46c/股**。因此新的研究主候选
`h8tier_8090_9095` 在 0.80–0.90 报 300 股，在 0.90–0.95 把 INITIATION 压到 100 股
（补腿不受限），库存上限 **$7.5K**，全层挂单预算。五窗完全结算为
**+$1,596 / 36,310 股 / 4.40c**（4/5 正，maxevent $1,054，maxinv $6.08K）。
同预算 size100 为 **+$1,415 / 32,341 股 / 4.38c**（5/5 正，maxevent $687）；
size50 为 **+$947 / 24,534 股 / 3.86c**。三臂都处于 **120h 前向验证初期**，
不得据此解锁实盘。

离线校验配置：

```bash
python3 scripts/live.py --show-config \
  --highest-only --max-exposure 7500 --size 300 \
  --min-yes-mid 1.0 --min-leg-price 0.80 --max-leg-price 0.95 \
  --max-yes-mid 0.70 --stable-3h 0.03 --max-no-spread 0.02 \
  --fav-size 300 --fav-size-min 0.80 \
  --premium-size 100 --premium-size-min 0.90 --ladder 3 --book-keep 300
# 应打印 size=300、fav_size=300、premium_size=100、premium_size_min=0.90、
# max_exposure=7500、ladder=3、book_keep=300；stable3h 在离线计数时临时关闭
# live.py 的 intents_from 始终按全层预算封顶，不需要也不接受 --ladder-budget。
```

通过 120h gate 后的正式命令模板（**现在不要运行**；仍需 `ALLOW_LIVE` 和 4h 小额演练）：

```bash
python3 scripts/live.py \
  --highest-only --max-exposure 7500 --size 300 \
  --min-yes-mid 1.0 --min-leg-price 0.80 --max-leg-price 0.95 \
  --max-yes-mid 0.70 --stable-3h 0.03 --max-no-spread 0.02 \
  --fav-size 300 --fav-size-min 0.80 \
  --premium-size 100 --premium-size-min 0.90 --ladder 3 --book-keep 300 \
  --merge --redeem \
  --loop --interval 30 --minutes 10080 \
  --live --confirm-live
```

分层臂的进入演练线使用更严格的 **unit ≥3.83c/股**（目标 6 个月 3:1 加权先验）：
`python3 scripts/carry_gate.py data/shadow_h8tier_8090_9095 --min-age 120 --min-unit-c 3.83 --min-fills 200 --min-buy 2000`。
旧 size100/50 对照仍用 3.22c。已有预注册的“稳定超越”线仍是 **4.0c 以上并持续
30 天/两个月**；达到目标核心 0.80–0.90 的 **4.33c** 才可讨论长期核心持平。

---

## 2026-10-27 B 执行层审计状态（当前）

- B 的 paper/live 报价计划已经逐行对齐：2026-10-27 10:05 CST 的只读复核为
  **93/93 行 exact**，`row_parity exact=true`、`kept_parity exact=true`，
  missing/extra 0/0，off-grid/undersized/price-snapped 0/0，预算和 $500
  event cap 均通过。`_mid_hist` 已持久化到 paper state，dry-run 会复用
  paper 的 3h 中间价历史；fill-level 前向 parity 仍待真实 live 成交样本。
- 实盘执行器与 paper 共用 `combined_shadow.quote_combined`；partial fill 保留
  residual，保护性撤单失败不推进 fill cursor，redeem 在 quote/reconcile 之后。
- 新 B paper PID 64448 以 `queue_mult=2.0 / config_version=2` 运行；
  当前 **34 fills / 13 个持仓**、库存成本 $744.81、realized +$0.38，
  `paper_config_ok=true`。旧 1x/mixed-config 账本
  已停止并隔离到 `_quarantine_2026-10-27/pre_queue_mult_1x/`；旧快照
  **258 fills / 44 个累计持仓（40 未平仓）**、库存成本 $2,509.95、realized
  +$37.70、market equity -$371.36 只作历史审计对照，不能并入新 gate 样本。
- 旧 B 数字（8.964c / 10.247c）来自污染的 `gt.jsonl`，已作废；当前冻结磁带
  口径见 `FINDINGS.md` §520：严格 120h **4.299c / 1,794 fills /
  +$1,772.39**，48h 8 窗 **5.130c / 7/8**、OOS **7.184c / 3/3**，72h 8 窗
  **5.906c / 7/8**、OOS **7.783c / 3/3 / 100% coverage**。
  headline `total` 只含 fresh mark；严格 8 窗 total 为 **-$388.68**
  （3/8 正），严格 OOS 为 **-$154.11**（0/3 正）；48h/72h 的残仓 mark
  全部 stale，headline total 等于 realized，把 stale mark 加进去的
  +$1,222.26/+$1,201.31 只作诊断。当前证据：
  `final_audit_2026-10-27_frozen_settlementfix/`（修复历史 `vol24` 与 tick
  前视、`max_mid` 配置、cycle mid history、报价/结算顺序、同周期合并时序、
  窗口内结算、`endDate+3600s` 宽限、paper 2h 迟到成交可见性、完整
  resolution 补充、Houston winner 和完整 highest-temperature universe 后的
  37/37 权威重跑；旧 allow-list 证据隔离到
  `_quarantine_2026-10-26/pre_fulluniverse_2026-10-26/`；旧 tickcausal 目录隔离到
  `pre_paper_arrival/`；更早的 10-27 目录分别隔离到
  `_quarantine_2026-10-27/pre_tick_cash/`、`pre_gracesettle/`、
  `pre_resolutionfix/` 和 `pre_settlementfix/`）。
  最终重跑修复 final residual 提前于 `endDate+3600s` 结算（仅
  `strict__b__16`，realized/total 各多计 +$4.46869）以及盘中午间权益使用
  过期盘口；37/37 独立审计、现金对账和 pair-cap/settle-grace 检查通过。
- 新 B 双 gate：120h **2026-10-31T19:17:25Z / 2026-11-01 03:17:25 CST**，
  30d **2026-11-25T19:17:25Z / 2026-11-26 03:17:25 CST**；
  `CONCLUSION_READY=false`，原因是
  **判据 1 方向不一致（10-21、10-22）**；`batch_summary.py` 的
  `FINAL-GATE` 虽显示 READY，但来自 legacy `data/shadow` / `shadow_vg`
  （166 / 156 组 oversize），不是干净 B gate；settlement coverage 已全部
  100%。10-23/24/25 分别为 159/159、135/135、
  30/30；LA 58-59F 于 16:19 CST closed No=1，winner 与 cache 一致，
  post_settle final marker 为 ACCEPTED（6/6）。
  `final_audit.py` 现为 **NOT READY（2 项失败：live forward gates、live
  conclusion ready）**；B fill replay 已对 34 笔 paper fills 通过，`paper
  config` 与 supervision 已 PASS。B 的
  2026-10-26 预注册已在 19:25 CST 收盘前补齐（34 行 model+market，哈希已入
  manifest），CLOB probe 现在 PASS。
  37 窗证据与当前 B paper 都使用 **`queue_mult=2.0`**；
  `live_combined.py --profile b --check-live-gates` 现在只报 forward gate
  和结论门未过，`paper_config_ok=true`。
  禁止 `--live --confirm-live`，禁止上杠杆。

只有以下全部满足后才讨论小额实盘：

1. `live_combined.py --profile cap1000_atcap3c --check-live-gates` 返回 0；
2. `cap1000_atcap3c` 的官方 120h PASS marker 存在且首报价时间一致；
3. `CONCLUSION_READY.symmetric_ready` 为 true；
4. 1K paper 有足够的前向 fills、完整 ledger 对账和已结算样本；
5. 独立小额 live 演练通过，资金为自有现金且不超过冻结 profile 的 $1K cap。
