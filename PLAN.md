# 天气市场量化 —— 路线图

> **2026-10-23 20:1x 数据口径更正（最高优先级）**：此前回放表里的
> `--max-end` 只统计本窗口到期市场，不能代表 live 全到期臂。实盘同命令六窗：
> size20 **3.90c / +$556 / 14,239 股 / 5-of-6**；size100 **3.51c / +$1,177 /
> 33,497 股 / 4-of-6**；size300 **3.45c / +$1,556 / 45,051 股 / 4-of-6**。
> 只有 size20 勉强过 3.83；第 7 个 live 全到期窗因 10-22 仅 26.6% 结算，
> 暂不可计。新增 max-hours-to-end=12 的 `h12j100_8095` / `h12j20_8095`
> 前向 A/B：size100 七窗 **+$637 / 9,822 股 / 6.49c / 6-of-7**，2× 队列
> **7.46c / 5-of-7**；size300 **4.61c / 6-of-7**；size20 **6.37c / 6-of-7**。
> 这些仍只是七窗历史和刚起步的前向样本，**NO-GO，不碰真钱**。详见 FINDINGS §308–309。

### 立即检查点（2026-10-23 20:16 CST）

- **2026-10-24 09:5x 数据完整性修复（优先）**：目标 closed `curPrice`
  有 30 个 clean NO 条件 / 659 股仍非 0/1，已被 strict settlement 口径排除；
  各带 edge 只变 0.00–0.01c，30 天 p05 full band 2.35c→**2.31c**，门不下调。
  同时修复 shadow 报价边界 `[t0,t1]` 双计，`h8l3f50` 的 25 股重复已修账；
  13 个正式前向臂已用修复版重启，官方起点不变，报价中断不足 1 分钟。
  详见 FINDINGS §335–337。
- **10-22 结算口径**：截至 10-22 expiry 的**九日合计**最高温覆盖为
  **4,278/4,666 = 91.68%**；但 **10-22 单日 cohort 只有 138/519 = 26.6%**
  真实结算。不得把 aggregate 91.68% 当成 10-22 覆盖率，也不得用近 0/1 价格或
  mark 代替。10-24 00:2x 重新抓取后新增 43 个 resolved，未决仍以 CLOB
  `closed=False / winner=False` 为准；继续等待真实 `winner` 和单 cohort ≥95%。
- **max12 前向**：`h12j100_8095` / `h12j20_8095` 在 20:07 CST 启动，因天气市场
  12Z 到期，12Z 后暂时 `quotes 0`；约 00Z 进入 12h 窗口。等首个非零报价时记录
  精确 UTC 起点，再跑 `carry_gate --since <time> --min-age 120 --min-unit-c 3.83`。
  **新增容量臂 `h12s4j300_8095`**（21:07 CST 启动，spread<4c、size300/100）：
  七窗 **+$1,569 / 39,540 股 / 3.97c / 6-of-7**，事件集中度 top1 **6.75%**、
  top5 **29.3%**；**同七窗（我方 10-14..20 / 目标文件 10-15..21）目标是
  +$1,494.73 / 267,354.4 股 / 0.56c，我方 +$1,568.91 / 39,540.7 股 /
  3.97c，绝对额 105.0%，领先仅 +$74，不能称稳定超越。此前把文件名当开始
  日算出的 +$1,789 / 87.7% 是更早一天，撤回。**
  2× FIFO 仍 +$1,210/4.12c/5-of-7，但未过 30 天 4.0c 门。
  **新增事件尾部 A/B `h12s4j300c500_8095`**（22:0x CST 启动，其余相同、
  `--max-event-exposure 500`）：七窗 **+$1,580 / 38,452 股 / 4.11c / 6-of-7**，
  maxevent **$500**；cap300 只有 3.58c，cap600 为 4.02c，500/600 是平台。
  两条臂分别判定，不合并。
  该臂独立判定，不替换 `h12j100`/`h12j20`，也不并入主 forward3。
  **23:1x 复核：** 12–48h 分期限六窗仅 **+$610/24,513 股/2.49c**；
  Previous-Runs 六模型集合在配对样本的 Brier 仍差于市场（raw +0.0269、
  Gaussian +0.0148），maker 强分歧也仅 +0.41c。两者均否决，不改主候选。
  详见 FINDINGS §324。
  **23:5x 新正优化：** 候选真实 fill 中关市前 0–3h 为 **−2.56c/股**，
  只加 `--min-hours-to-end 3` 后七窗 **+$1,713/34,211 股/5.01c/6-of-7**；
  再加事件上限 $500 为 **+$1,724/33,011/5.22c/6-of-7**，2× FIFO
  **+$1,306/5.36c/6-of-7**。已新增独立前向臂
  `shadow_h12s4j300m3c500_8095`，与 c500 只差 3h floor；历史仍可能过拟合，
  详见 FINDINGS §325。
  **23:5x+ size 扫描：** 同规则 size200 更优，七窗 **+$1,791/31,566 股/
  5.67c/6-of-7**，2× **+$1,397/5.99c/6-of-7**；已另开
  `shadow_h12s4j200m3c500_8095`，与 size300 臂并行判定。
  用 `scripts/record_h12_start.py` 自动捕捉全部 h12 臂的首个非零报价，写入
  `data/forward_h12/start.json`；记录逻辑已并入 watchdog，不依赖额外 PID。
  **00:5x 独立带优化：** `0.80–0.90` 单独版本七窗 **+$1,248 / 18,400 股 /
  6.78c / 6-of-7**，独立 `10-13→14` 窗 **+$48 / 420 / 11.43c**（其中
  Seattle 单事件占 94%，仅弱支持）；目标长期 clean NO 的 settlement 为
  0.80–0.90 **+7.63c**、0.90–0.95 **+6.16c**、full **+7.05c**，均 6/6 月正；
  旧 +3.98/+0.92 是含 MERGE/CONVERSION 的 realized，不能当持有先验。已在首个报价前
  新增 `shadow_h12s4j200m3c500_8090` 作为独立前向 A/B，不替代 full-band
  size200，也不下调门槛。详见 FINDINGS §326。
  **长期 30 天风险（settlement）：** 独立日 bootstrap 看似很高（full band
  中位 +$10.6K/30d），但真实重叠 30 天窗口 p05 仅 **2.35c**、最差 **1.63c**，
  低于 4.0c 门；因此 30 天 gate 保留，不因长期均值为正而放宽。详见 FINDINGS §328。
  **0.95–1.00 否决：** 即使目标该带 settlement +2.68c，放到我们的队列后
  full-band + 67 股小仓从 **+$1,791/5.67c/6-of-7** 退到 **+$1,619/4.32c/5-of-7**
  （未决 $70；全赢也只有 4.51c），不新增前向臂。详见 FINDINGS §329。
  **高带 premium 67→100 否决：** 32,170 股只换来 +$1,741/5.41c，低于
  67 股的 +$1,791/5.67c。保留 67。详见 FINDINGS §330。
  **窄带 size300 否决：** +$1,195/6.25c 低于 size200 的 +$1,248/6.78c；
  窄带前向臂保持 200。详见 FINDINGS §331。
  **活动样本扩到 43 窗：** 0.80–0.90 的 0–12h 仍 +13.5～15.0c，且各月正；
  0.90–0.95 也各月正，但 48h+ 为 −0.57c。max12/min3 方向不变。详见 FINDINGS §332。
  **七窗大额成交复核：** 50–100 股 +6.34c、100+ 股 +6.60c，七窗聚合仍正；
  10-14 坏窗的大额负值是 regime 方差，不砍 size200。详见 FINDINGS §333。
  **活动样本 event bootstrap：** 0.80–0.90 的 0–12h **+14.17c**
  CI[+13.34,+15.18]，12h+ +4.70c CI 跨零；统计上支持 max12。详见 FINDINGS §334。
- **主 forward**：`12:30:00Z` 起，120h 检查 **2026-10-28T12:30:00Z**；
  30 天 **2026-11-22T12:30:00Z**。使用 `scripts/forward3_gate.py`，不要用
  旧的 `forward_gate.py`（后者是历史 pair/favourite 列表，会漏 forward3
  六臂并误报 PASS）。13.4h 早期读数六臂 realized 正、eq_mkt 负，均未到门。
- **下一次历史扩样**：10-22 结算覆盖达到 95% 后，补 live 全到期第 7 窗；
  10-23 到期市场随后加入。不要为了凑七窗而用 max-end 替代 live 宇宙。

### max12 前向预注册（2026-10-23 20:3x）

- 起点：`h12j100_8095` 与 `h12j20_8095` 两者首个非零报价时刻（预计
  2026-10-24 00Z 附近；以日志/心跳为准，不用 20:07 CST 启动时刻）。
- 全部 h12 臂（含新增 `h12s4j200m3c500_8090`）都以各自首个非零报价为起点；
  各臂分别判定，不合并。
- 120h 生存门与主 gate 完全相同：unit **≥3.83c/股**、fills **≥200**、
  买入 **≥$2K**、真实结算覆盖 **≥95%**、realized>0、eq_mkt>0、
  maxDD<25% cap。不得用 mark 替代未结算头寸。
- 30 天门：unit **≥4.0c/股**、正 cohort **≥55%**、top-event 利润 **≤25%**、
  覆盖/资金/回撤同上。各臂分别判定，不合并。
- 预注册后不调 size、价格带、stable/spread、ladder、book-age 或城市名单；
  任何调参都必须新开 A/B 并从新的干净起点计时，旧样本作废。

## 当前计划（2026-10-23 13:xx，优先于下方历史路线图）

1. **历史数据边界**：现在是 **10-14→21 七个完整窗口**。10-21 cohort 已
   **125/125（100%，DONE）**；用 `fetch_resolutions.py` 回填后，第七窗
   10-20→21 **max-end 子集** coverage **100%**，未用 mark。**禁止把未结算仓位当
   realized。** live 全到期第 7 窗仍需等 10-22 结算。旧七窗结果见 §3/§307：
   连续两窗为负，所有 size 都跌破 3.83c（max-end）；历史不能硬凑
   30 天，长期仍靠 120h/30 天真实前向。
2. **当前前向窗口（2026-10-23 20:30 CST 干净重启）**：统一 `$7.5K`、
   `ladder3`、`--ladder-budget`、`book-age 300s`、`cycle 30s`、NO 0.80–0.95、
   stable3h≤3c、NO spread<2c。11:23:04Z 样本因 165 秒结算停顿 + recorder 代理
   抖动（报价不连续）作废，归档到 `data/archive_pre_forward3/20261023T122712Z/`。
   结算网络调用改为 `tries=1`，保留轮转/缓存；重建 4h prewarm 后六臂从零库存重启，
   **2026-10-23T12:30:00Z** 为唯一官方起点；120h 到
   **2026-10-28T12:30:00Z**，30 天到 **2026-11-22T12:30:00Z**。主臂：
   - `h8l3j100_8095`：100/50、join touch，**绝对收益主候选**；
   - `h8l3j20_8095`：20/10、join touch，**长期风险调整候选**；
   - `h8tier_8090_9095`：300/100、improve1，**容量上限对照**；
   - `h8l3f100_8095` / `h8l3f50_8095` / `h8l3f20_8095`：improve1 对照。
   - `h12j100_8095` / `h12j20_8095`（20:07 CST 新增）：仅报价 12h 内到期，
     其余参数同上；12Z 后空闲，约 00Z 进入 12h 窗口。它们的前向起点另行记录，
     不并入 12:30:00Z 主 gate。
   当前 gate 应为 `LT_WAIT`/`FAIL:realeq`，不能用开工时的 0 fills 当 PASS。
   若再次断网导致报价中断，必须再次归档重置；缺口段不得混入 120h。
3. **旧 max-end 回放（300s、ladder3、全层预算、sticky FIFO、0.80–0.95）**：
   **下表是 `--max-end` 子集，不是 live 全到期；live 复跑见顶部更正与 §308。**

   | size（0.80–0.90 / 0.90–0.95） | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
   |---:|---:|---:|---:|---:|---:|---:|
   | 5 / 5 join | $3.12K | 4,138 | +$156 | 3.77c | 5/6 | $97 |
   | 10 / 5 join | $4.03K | 5,417 | +$207 | 3.82c | 5/6 | $132 |
   | 20 / 10 join | $7.01K | 9,220 | +$362 | **3.93c** | **5/6** | **$250** |
   | 50 / 25 join | $12.76K | 16,110 | +$590 | 3.66c | 4/6 | $463 |
   | 100 / 50 join | $18.31K | 22,524 | +$916 | **4.07c** | 4/6 | **$687** |
   | 100 / 50 improve1 | $21.58K | 27,272 | +$1,033 | 3.79c | 4/6 | $687 |
   | 300 / 100 improve1 | $27.67K | 34,126 | +$1,484 | **4.35c** | 4/6 | **$1,088** |
   | 500 / 200 join（研究） | $23.73K | 28,316 | +$1,242 | 4.39c | 4/6 | $1,059 |

   10× FIFO：size20 join 6.58c / +$104 / maxevent $109；size100 join 7.89c /
   +$414 / maxevent $375；size300 improve1 3.17c / +$607 / maxevent $1,054。
   10× 的“edge 更高”是成交容量缩小后的选择偏差，不能当作大容量收益。
   **七窗修正（加入 10-20→21，全部 100% 结算）：** size100 join 合计
   **+$788 / 26,080 股 / 3.02c / 4/7**；size300 improve1 **+$1,344 /
   39,736 股 / 3.38c / 4/7**；size20 join **+$292 / 10,700 股 / 2.73c /
   5/7**。第七窗三档分别 **−3.60/−2.50/−4.73c**，连续第二窗负值。
   **历史 edge 已跌破 3.83c 生存门；size100/300 不再有“历史已过关”资格。**
   size100 join 仍是绝对收益候选、size20 join 是低风险候选，但都必须由前向
   重新证明真实 fills 和结算 edge。
   子带/高价带复核：0.85–0.95 七窗 3.30c（5/7），全带 premium300 3.58c（4/7），
   均仍低于 3.83c；坏日亏损集中在 0.80–0.85，0.90–0.95 是缓冲。**没有七窗
   配置过关**；不改当前前向臂，避免重启丢样本。详见 FINDINGS §307.1。
   城市排除：旧 12 城名单七窗只有 2.84c，去掉 London 也只有 3.36c（基线
   3.38c）；London 是最大正贡献城市。**不启用城市白名单。** 详见 FINDINGS §307.2。
   队列压力：2× **5.30c/+$851**、5× **6.49c/+$603**、10× **7.89c/+$414**；
   深度越深成交越少、单位 edge 越高，但绝对额下降。5× 仍高于 3.83c 门。
   条件级上限已复核：cap200 3.87c、cap300 3.74c，均低于基线 4.07c，正窗数
   不变；不加入主配置。
   其他天气家族已复核：最低温六窗仅 3 笔/50 股/+$3，降水/雪首窗 0 成交；
   当前没有可用流动性，**只做最高温**。详见 FINDINGS §306。
   **目标对照（已按 10-14→20 对齐）：** 目标六窗
   **+$1,534 / 232,909 股（+0.66c）**，size300 回放 **+$1,484 / 34,126 股
   （+4.35c）**；七窗目标 **+$1,495 / 267,354 股（+0.56c）**，size300
   **+$1,344 / 39,736 股（+3.38c）**，净额是目标 90%、股数 15%。此前
   +$1,572 是 10-13→19 错位一天的样本，不再用于对照。
4. **120h 只作生存门**：unit ≥3.83c/股、fills ≥200、买入 ≥$2K、realized>0、
   eq_mkt>0、真实结算覆盖≥95%、maxDD<25% cap。六窗不是稳定 4.4c，七窗更只有
   2.7–3.4c；**若前向不恢复到 3.83c，直接降档/停止，不用短窗数字救结果，也
   不下调门槛。**
5. **30 天长期门**：unit ≥4.0c/股、正 cohort ≥55%、top-event 利润≤25%、
   realized/eq_mkt>0、maxDD<25%、真实结算覆盖≥95%。命令：
   `python3 scripts/carry_gate.py data/shadow_h8l3j20_8095 data/shadow_h8l3j100_8095 --since 2026-10-23T12:30:00Z --min-age 120 --min-unit-c 3.83 --long-term-days 30`
   以及对 `h8tier_8090_9095` / `h8l3f100_8095` 各跑一遍；`h12j100_8095` /
   `h12j20_8095` 用其实际首个非零报价时间另跑一组。
6. **目标长期学习（新脚本）**：`python3 scripts/target_longterm_persistence.py`。
   目标 5–10 月已实现现金每月为正（+$2,252/+$2,355/+$7,493/+$5,869/+$17,264/
   +$10,956），但剔除每月 top1% 条件后 8–10 月为 **−$5,626/−$2,976/−$3,880**；
   剔除 top5% 后 7–10 月为 **−$5,366/−$27,785/−$43,317/−$28,974**。
   逐日 cohort 162 正/19 负、最差 −$1,699、最大回撤 −$3,877。目标是
   **小单、广覆盖、配对锁价 + 中价 YES 选择 + 尾部大赢单 − 裸腿失血** 的组合，
   不是“每天都稳定赚”。
7. **长期可复制核心（settlement 口径）**：干净单腿 NO **0.80–0.90** 66,547 股
   **+7.63c**、**0.90–0.95** 43,031 股 **+6.16c**、full **0.80–0.95**
   109,578 股 **+7.05c**；三者均 **6/6 月正**。旧 realized 数字
   （+3.98c / +0.92c / +2.78c）被目标 MERGE/CONVERSION 现金流压低，不是
   持有到期 edge。0.95–1.00 settlement 只有 +2.69c，仍只做小仓/不放宽。
8. **配对不是无风险套利**：closed+open 双边条件 +$162,261，其中 pair lock
   +$77,757、residual +$84,504；YES 赢的条件 +$152,514，NO 赢仅 +$6,756。
   `pair cost<=1` 每月为正，`>1` 每月打平/亏损。两腿间隔中位约 4–5h，
   15 分钟内仅 4%–8%。**不重启配对主臂、不复制 CONVERSION、不跟随目标信号。**
9. **本轮新增否决**：把 `--min-edge` 提到 2c/3c 的严格配对门槛，在 10-14 单窗
   只得到 −$9/−$3（1c 为 +$4）；cycle 10/15/30s 为 1.57/1.66/1.93c，未改善。
   配对瓶颈仍是残腿，不是锁价门槛或刷新频率。详见 FINDINGS §292–293。
10. **容量/覆盖也不是答案（六窗）**：$7.5K 与 $15K 暴露结果完全一样
    （size20 最大库存 $1.2K；size100 $3.4K），`quoted_conditions` 约 112、
    低于 `max_quotes=250`；加钱/加 quote cap 无效。宽覆盖 size5 为
    **+0.64c/45,054 股**，但核心未覆盖的额外条件 **−8.77c/6,601 股**；
    放宽 stable/spread 只引入毒性流。详见 FINDINGS §294。
11. **根因更正（17:4x，优先）**：按活动流水 + MERGE + 残腿结算重建六窗
    （`scripts/target_activity_econ.py`），目标 2,048 条件 / 232,442 股 /
    $119,694 买入，**pair lock +$1,018、残腿 YES −$57、残腿 NO +$612、
    净 +$1,572（+0.68c/股，5/6 窗正）**。此前的 YES +37.8～+40.9c 来自
    closed 腿的 realizedPnl，包含 merge 锁价且只保留未合并残腿，存在选择偏差；
    目标的残腿 YES 实际约为 0。**撤回“用六窗 +38c 证明目标主引擎是中价 YES
    选桶”的结论**；长期 closed 归因仍有 residual YES，但活动窗只有 17 天，
    不能用 closed 腿反推可交易方向 edge，需更完整活动流水才能拆分。
    我们同一六窗的 NO carry 为 3.6–4.1c/股，已是目标净单位 edge 的约 5–6 倍，
    但成交量/真实队列仍未验证，不能据此上真钱。详见 FINDINGS §300–301。
12. **目标同形双边配对也不成立**：YES 0.10–0.50 + NO 0.80–0.95 双边、
    `pair_cap=0.99`、六窗 size5 **−0.60c/1/6 正**、size20 **−0.45c/3/6 正**；
    MERGE 层 +$915/+$3,347，但残腿结算 −$1,150/−$3,972。配对主臂继续不重启。
    详见 FINDINGS §295。
13. **研究阶段结论**：`queue_mult=1.0/0.5/0.25` 六窗结果完全一样，队列深度
    不是瓶颈；模型/市场融合最优仍是 **纯市场**（Brier 0.0765 vs 模型 0.1297）。
    跟单、配对主臂、中价 YES、严格门槛、cycle、深挂、宽覆盖均被否决。
    stable 回看时长也已扫：0.5h/1h 放量但转负（−0.79/−1.29c），2h 仅 1.36c，
    **3h 4.07c 仍是峰值**；不改主配置。详见 FINDINGS §303。
    现在不再把“重建中价 YES 模型”当作必经路径；主线改为 **验证 NO carry 的
    真实成交、单位 edge 和容量扩展**。详见 FINDINGS §294–301。
14. **YES 策略补充否决**：六窗 YES 0.50–0.60 被动 carry，size5/20、有无
    stable3h 全部为负：−1.81 到 −3.58c/股，正窗 0–2/6，最差 −$671。
    不新增 YES 0.50–0.60 前向臂。详见 FINDINGS §300。
15. **Target-selection 分类器也只解决“条件”**：六窗 book 特征、按日期切
    10-14→17 训练 / 10-18→19 测试，目标下一小时 YES 选择的 precision
    **27%–32%**（随机 9%–12%），说明选择可预测；但小时快照 maker 入场
    edge **−9.9c 到 +0.5c**，目标自身在小时样本上也只有 +0.64c，远不是
    +38c。**选条件≠拿到时点 edge**；优势是分钟级 fair value + 队列。
    详见 §299。不继续做条件分类器。
16. **30 天通过后**：live 的 ladder3 与全层级预算已补齐；再做 VPS preflight →
    probe-order → 4h $500–$1,000 小额演练 → 对账真实成交/奖励/结算，再决定
    实盘规模。**当前 NO-GO，不碰真钱。** 资金建议：shadow 为 $0；首个真实
    演练账户用 **$10,000**，但策略 `max_exposure` 仍保持 **$7,500**。七窗
    full-band size200 峰值库存 **$5,305**，对 $7.5K 只剩 $2,195 缓冲；
    $10K 账户提供约 $4,695 的结算滞后缓冲。$7.5K 是最低可行，不建议更低；
    不要靠加资金/加 quote cap 放大收益，容量瓶颈不是资金。

## 已验证的结论 (Step 2)

**edge 真实存在, 但形态是「做市」不是「预测」。**

| 指标 | 实测值 |
|---|---|
| 活跃天气事件 | 372 个(有双边报价的 230 个) |
| 可报价档位 | 1,487 个 |
| **双边价差中位数** | **2.00%** (均值 3.52%, p90 8.10%) |
| 价差 ≥2% 的档位 | 788 个 |
| 价差 ≥5% 的档位 | 353 个 |
| 价差 ≥10% 的档位 | 127 个 |
| taker 双边买入 | **恒亏** (手续费 5% + 价差, takerOnly) |
| 天气市场手续费 | taker 5%, **maker 0**, 另有 25% 返佣 |

### 关键结构性事实

1. **手续费把 taker 路线彻底堵死**: `feeSchedule = {rate:0.05, takerOnly:true}`。必须做 maker。
2. **高成交量市场的价差极窄**: 香港 $55k 成交量的事件, 价差中位只有 **0.10%**; 而 20% 价差的档位日成交量常常是 **$0**。
   → 钱在「冷门但有人报价」的中间地带, 不在头部市场。
3. **做市奖励**: `rewardsMinSize` 多为 20~50 股, `rewardsMaxSpread` 多为 4.5¢ —— 在中间价 ±4.5¢ 内挂够量就能拿奖励(奖励池金额 gamma 未暴露)。

## 策略模型 (Step 3)

对每个档位双边挂买单:
```
Yes @ yes_bid        成本 yes_bid
No  @ 1 - yes_ask    成本 1 - yes_ask
```
- **两腿都成交** → 持有完整组合 → `MERGE` 换 $1 → 锁定 `spread`
- **只成交一腿** → 单边库存, 按中间价计公允价值 → 期望亏 `spread/2`

单次首笔成交(规模 s, 双腿成交概率 r)的期望值:
```
EV = s · spread · ( r − (1−r)/2 )      盈亏平衡点 r = 1/3
```

用目标钱包自身成交数据校准后:

| 资金 | 日名义成交 | 日净利 | 日收益率 |
|---|---|---|---|
| $10,000 | $13,974 | $204 | 2.04% |
| $30,000 | $13,974 | $204 | 0.68% |
| $100,000 | $13,974 | $204 | 0.20% |

**盈亏平衡的 `r = 1/3` 是整个策略的命门。** 反推目标钱包: 净收益率 ~1% / 中位价差 2% ⇒ 他的 r ≈ **0.67**。

## Edge 分布规律 (快照实测)

按**距结算时间**:

| 距结算 | 档位数 | 价差中位 | ≥2% 占比 | 日成交量中位 |
|---|---|---|---|---|
| <6h | 197 | 1.60% | 47% | $1,265 |
| 6-24h | 538 | 1.20% | 40% | $271 |
| 24-48h | 500 | 3.00% | 62% | $22 |
| >48h | 252 | 3.00% | 68% | $15 |

→ 价差最宽的是**还没开始成交的远期市场**; 越临近结算价差越窄。

按**档位价格**:

| yes_bid | 档位数 | 价差中位 | 日成交量中位 |
|---|---|---|---|
| 0-5¢ | 872 | 1.00% | $72 |
| **5-20¢** | 243 | **4.00%** | $194 |
| **20-50¢** | 239 | **4.00%** | $347 |
| 50-80¢ | 68 | 3.00% | $878 |
| 80-100¢ | 65 | 3.10% | $22 |

→ 钱在 **5-50¢ 的中概率档位**; 接近 0/1 的档位价差被压到 1%。

按**盘口流动性**:

| 流动性 | 档位数 | 价差中位 | 日成交量中位 |
|---|---|---|---|
| <$100 | 61 | 7.00% | $1 |
| $100-1k | 393 | 3.70% | $30 |
| **$1k-10k** | 999 | **1.50%** | $152 |
| >$10k | 34 | 2.50% | $1,477 |

→ **报价宇宙应锁定: $1k-10k 流动性 + 5-50¢ 价格区间**。

## 目录

```
scripts/pmlib.py       抓取层(经 SOCKS5 代理 + 容错 JSON + 缓存)
scripts/scan.py            盘口扫描 / 事件拉取(所有模块复用)
scripts/recorder.py        常驻盘口采集 + 全局成交流头(实时层)
scripts/sweeper.py         逐市场权威成交采集(完整层, 写入 gt.jsonl)
scripts/fill_model.py      双渠道填充模型 → r 测量
scripts/weather.py         天气层: 城市/预报/档位概率(lead-aware sigma)
scripts/forecast_error.py  真实预报误差(Previous-Runs API) + 诚实门控记分卡
scripts/quote_engine.py    报价引擎(edge 过滤 + 天气门控 + 库存 skew)
scripts/ctf.py             CTF/NegRiskAdapter 常量 + wcol positionId 计算
scripts/exchange_v2.py     CTF Exchange v2 订单格式独立参考(链上自检; 旧 SDK 已失效)
scripts/test_exchange_v2.py  离线回归: v2 订单格式锚定真实链上成交
scripts/verify_merge_path.py  链上验证抵押物(决定 MERGE 调用)
scripts/shadow.py          影子纸面做市(实盘口径 P&L)
scripts/status.py          一条命令看全局状态
scripts/simulate.py        P&L 模型 + 敏感性
scripts/load_all.py        加载已抓取的钱包历史
data/tape/                 盘口/成交/universe 磁带
data/shadow/               影子盘状态与事件
data/weather/              城市表/预报缓存/档位概率
ANALYSIS.md               目标钱包行为分析
FINDINGS.md               阶段性结论(含本轮修正)
PLAN.md                    本文件
```

## 下一步 (Step 4+)

- [x] **4a 建时间序列**: 已改成常驻采集(recorder.py 盘口每 ~2.5min + sweeper.py 逐市场权威成交),
      后台存活于 `nohup`/`start_new_session`。注意: 全局成交流头部轮询实测**只有 49% 覆盖率**,
      权威口径必须用 sweeper 的 per-market 全量拉取(data/tape/gt.jsonl)。
- [x] **4b 成交率实测 (口径已澄清)**: 双渠道填充模型见 FINDINGS §9。
      关键修正(FINDINGS §22): 早期 r≈0.25<1/3 是**右删失偏差**——配对要数小时。
      用同一估计量对照目标账户 realized 成交(`scripts/target_r.py`), 相同观测窗口下
      我们 r ≥ 目标; 目标去删失后真实 r ≈ **0.50** (> 盈亏平衡 1/3)。策略成立。
- [x] **4c 气象数据源**: `scripts/weather.py` — Open-Meteo 直连, 49 城, 每档 p_yes;
      已核对坐标表(data/weather/cities.json)。"当日已观测极值"会把档位钉死为 0/1。
- [x] **4d 库存风控 (v1)**: quote_engine 增加 `min_p_side` 门控 —— 只挂**胜方腿**,
      不接必输腿的垃圾单; 原有库存 skew 保留。
      sigma 已含**真实预报误差**(lead-aware, §47): 今天/明天用不同的预报误差项,
      明天的市场不再被高估置信度。
- [x] **4e 执行层 (代码就绪, 待资金)**: `scripts/live.py` — py-clob-client 经 SOCKS5 代理
      连通性已验证(get_ok/server_time/tick_size); 默认 dry-run 打印下单意图;
      `--live --confirm-live` + PRIVATE_KEY/POLY_FUNDER 才会真实下单;
      MERGE 走 CTF `mergePositions`(已实现, 未在链上实测)。
      仍需: 非受限地区账户 + USDC 充值 + 小额实测。
- [x] **4f 影子交易 (进行中)**: `scripts/shadow.py` 用真实盘口+真实成交做纸面做市,
      实时输出 fills/merges/realized P&L, 为实盘提供无风险验证。
      已修: 配对成本封顶(§31/§36)、站点+METER 天气层(§24-26)、tick(§29)、end-date 固化(§39)。
- [x] **4g 结算裁决 (A/B 已决)**: 10-14T12Z 桶 136/136 结算(100%),`post_settle` 自动链
      全节点通过并写下 `data/post_settle_2026-10-14.txt`(§74.1)。判定标准事前写死(§64.3 判据 2,
      realized+settled):**对称盘 $301.40 vs 门控盘 $243.37 → 对称盘胜**;三个市场口径
      (tape-mid/CLOB hist/live book)同向;门控盘唯一赢的维度是资本效率(14.14% vs 11.96%)。
      判据 1/3(模型 vs 市场、Brier)样本在 10-15 批次,明日 12:00Z 结算后由守望器自动跑
      (post_settle 已在跑,含 74.2 的登记选择修复)。
- [ ] **4h 实盘前置 (需用户)**: 非受限地区账户 + 充值 + 小额真机验证。
      `scripts/live.py` 已重写为基于**官方 `polymarket-client` SDK**(§51.4):
      `GO_LIVE.md` §0.1 新增"4g 判定结果与上线决策含义"(对称盘胜/市场比模型准/
      门控=尾部风控),上线决策证据链已收敛到该文档。
      下单 post_only、撤单、持仓、成交、MERGE、赎回全走 SDK; 保留策略层
      (报价引擎 / 库存 skew / 成交即撤对侧腿 / 总敞口上限)。
      协议已迁到 CTF Exchange **v2**(`0xe2222d27…`), 抵押物 **pUSD**;
      `py-clob-client` 已被官方归档、对新协议完全失效。
      `--preflight` 提供只读 GO/NO-GO 就绪检查(签名/钱包类型/gasless/approvals/pUSD 余额);
      `--probe-order` 下一张远离中间价的极小 post-only 单, 验证 CLOB 接受 v2 订单体后立即撤单。
      仍缺: (a) 非受限地区账户 + 资金(USDC 经 Polymarket ramp 成 pUSD);
      (b) 小额真机首单(确认 `/order` 接受 v2 订单体); (c) 代理钱包 gasless 路径实测;
      (d) 结算自动 redeem 实测。

### 第 12 轮补充(实盘层 SDK 语义审计, §61)

- [x] **§61.1 致命**:SDK 三个列表方法(`list_positions`/`list_open_orders`/`list_account_trades`)
      返回 `Paginator`,直接迭代只得到 `Page` → 实盘库存为空、撤单崩、**成交检测恒空**(§36 静默失效)。
      已加 `sdk_items()` 解包 + 真机验证(修前 0 可合并/0 可赎回 → 修后 17/11)。
- [x] **§61.2**:MERGE 金额改 `"max"`(链上余额解析)+ 逐条件独立调用。
- [x] **§61.3**:成交游标只在保护性撤单**成功之后**推进(`cancel_opposite` 失败返回 -1)。
- [x] **§61.5**:`not_canceled` 视为失败;拒单不计入 placed 并打印 code。
- [x] **§61.6**:对侧腿三级解析(persisted pair map → universe → `condition_id` 兜底)。
- [x] **§61.7**:未设 `POLY_FUNDER` 时自动派生 POLY_PROXY 钱包。
- [x] **§61.8**:live 状态原子写 + 损坏隔离。
- [x] **§61.10**:权威磁带去重键补 `wallet`(实测 0.4% 真实成交曾被吞,重启后首轮回捞 +119 笔);
      量清 sweeper 500 行上限的安全余量(最活跃市场 5 分钟 40 笔 vs 500)。
- [x] **§61.11**:watchdog `.pids` 对齐真实 pid + 重复实例收敛 + `is_daemon()` 严格身份校验
      (修掉实测的"误杀命令行含脚本文本的 shell"问题),新增 `test_watchdog.py`。
- [x] **4g 结算裁决(10-14T12Z 桶)**:20:21 达 136/136(100%)→ 自动链全绿(§74.1)。
      A/B 终判:对称盘胜($301.40 vs $243.37 realized+settled);判据 1/3 待 10-15 批次
      (明日 12:00Z 关市结算,守望器阈值 80% 自动触发)。

### 第 13 轮补充(队列现实性:从「定性边界」到「可重放的模型」)

- [x] **§62 分类学**:`scripts/queue_check.py` 把每笔影子成交按**报价时刻真实盘口**
      (q_bid/q_bid_sz 仪器化)分成 head/join/B_/C/?,给出「只算队首」的硬过滤下界;
      `status.py` 常驻一行,`test_queue_check.py` 回归。
- [x] **§63 FIFO 重放**:`scripts/queue_replay.py` 用显式队列模型(打印先喂给排在我们
      前面的人)从打印磁带重放我们自己的报价,两种模式(queue/optimistic)、两种视图
      (seeded 反推起点库存 / flow 零库存)。修正了三个实测坑:REBUILD(37%→96% 自检
      coverage)、种子库存必须从事件日志反推($1.46→$3.68 对账 $4.06)、`ahead` 对
      「我们开出新价位」误扣(语义 bug)。`status.py`/`adjudicate.py` 常驻,
      滚动证据写 `data/queue_replay.jsonl`;`test_queue_replay.py` 回归 7 项。
- [x] **§63.6 口径统一**:`scripts/queue_ab.py` 同窗口对照三个仪器 → 结论一致
      (当前行情段**对称盘更耐队列**),并定位 §62.2 旧结论的反向来源
      (A 类占比随小时从 84% 漂到 ~50% + 门控盘只有 11Z 之后的数据)。
- [x] **§64 结算事前登记**:`scripts/preregister_settle.py` 在结算前把现持仓的
      「模型预期兑现」与「市场价隐含兑现」冻结到 `data/prereg/*.json`(带 state sha1、
      拒绝覆盖);`--verify` 在同一份文件上做结算后对账(实际 vs 模型 vs 市场)。
      10-14 批次缺模型登记的原因(天气层在当地观测日开始后停止定价)与修复
      (`q_pyes` 随 interval/成交落盘,前向自动登记)见 FINDINGS §64.2。
      回归:`scripts/test_preregister.py`。
- [x] **实盘 dry-run 可见性**:`live.py` 的 dry-run 现在打印意图样本(cond/leg/px/sz/tick)
      与 `off-grid|undersized|out-of-range` 计数(当前 0/89),不用真下单就能看出
      「这些单会不会被拒」。另完成只读链路复验:`live.py --check`、`verify_merge_path.py --sdk`。
- [x] **§63.7 报价位置反事实**:`queue_replay.py --shift-joins` 把 JOIN 上移 1 tick
      (拒绝上穿 ask)→ 成交量 +85~94%,realized 持平(−3%/+1%)⇒ 队列位置不是 P&L 杠杆;
      现行「能 improve 就 improve、否则 join」的规则被验证合理。
- [x] **§65 资金效率**:`scripts/capital_efficiency.py` 用事件日志重建库存-时间曲线,
      给出单位资金收益/周转/持有时间;重叠窗口下对称盘 +1.86% vs 门控盘 +1.47%
      (绝对 realized 2.5:1,资本口径 1.26:1),已接入 `adjudicate.py` 裁决输出;
      回归 `test_capital_efficiency.py`。
- [x] **§66 结算前市场标记**:`scripts/cohort_mark.py` 用**当前 CLOB 价**(不是我们
      已停更的快照)给待结算批次打标 → 10-14 批次两盘都小幅为正(对称 +$11.90/+1.5%,
      门控 +$36.02/+5.3%),修正了 §64.1 快照口径的 −$73/−$42 假象;
      `preregister_settle.py` 新增 `--clob`。回归 `test_cohort_mark.py`。
- [x] **§67 诚实权益曲线**:`scripts/equity_curve.py` 以 state 为右端锚、事件日志反向退账,
      重建 `realized/cash/持仓` 时间序列;四个 mark 口径全部显式(tape 最后盘口 / flat 0.5
      自评 / CLOB 最后一笔成交历史 / CLOB 实时订单簿),陈旧库存单独计量(stale_val/frac)。
      实测终值横跨 −$63 ~ +$624(tape vs 自评 eq_wx),两个 CLOB 口径收在 ±$21 内;
      曲线形状:中午真实回撤(−$55/−$41)→ 下午随死市场收敛回升(+$51/+$61 峰)。
      顺带修正 `--clob` 的取价路径(`markets/<cond>` 文档永久缓存不可信 → 改抓
      `/book?token_id=` 实时盘口并落盘时间戳)。产物 `data/equity_curve.csv`、
      `logs_equity_curve.txt`;回归 `scripts/test_equity_curve.py`。
- [x] **§67.7 常驻化**:`adjudicate.py --watch --equity-live`(watchdog 表已更新)每小时
      打印四种口径的市价权益;`status.py` 影子段加 `market marks` 一行;守护周期提到
      **7 天**覆盖两个结算窗口;`data/clob_history/` 加 6h TTL(过了就重抓,避免曲线头部
      被 24h 窗口截断);对 10-15 批次补了带 tag 的二次事前登记
      (`prereg_2026-10-14_t1630_*.json`)。
- [x] **§68 结算守卫(审计发现,已修)**:`closed=True` 而两个 token `winner` 双 false 的
      "关闭未决"中间态,在原实现里会被当已定结算 —— `shadow.settle()` 会按 $0 赔付并
      **清零仓位**(不可逆),`pmlib.resolved_winner()` 会把假决议写进**永久**缓存,
      `cohort_mark` 会同时宣称 Yes 必死/No 必兑现,`edge_ledger` 会把 ~0.5 的 gamma
      价当 "No 赢"。四处全部改为"恰好一方为真才算定局",未决一律等待;回归
      `test_settle.py`(新增离线打桩)与 `test_cohort_mark.py`;修复代码已随影子盘
      重启上线,赶在今晚结算窗口之前。
- [x] **§69 结算守望器**:`scripts/post_settle.py --watch`(已进 watchdog 表,覆盖
      10-14/10-15 两个批次)在批次决议 ≥80% 时自动跑完整 4g 判定链并写
      `data/post_settle_<日期>.txt`;`.done` 标记防重跑,跑完 idle 不退出。
      回归 `test_post_settle.py`(离线)。
- [x] **§70 结算彩排**:`scripts/test_settle_rehearsal.py` 在真实账本的临时副本 + 打桩决议上
      跑完整条 4g 链(settle→reconcile→prereg verify→cohort_mark→adjudicate→equity),
      五条独立路径收敛到同一结算值(10-14 批次:92 条件,$769.88 → $666.76);
      **抓到并修复 `reconcile_settle.py` 缺 `import time`**(今晚自动链第一步会崩)。
- [x] **§71 台账审计 + events WAL**:新增 `ledger_audit.py`(重放锚点=state 谱系起点),把 120 个
      伪差异收敛到**恰好 3 处真实差异**(13:35-13:37 崩溃-重启链:同一 print 写成 3 条事件、
      state 只记 1 次);根因 = 旧版就地写 universe.json 被杀留半截文件 → `load_universe` 崩溃 →
      事件已 flush 而 state 未提交 → watchdog 重启后**重放同一 tape**、remaining 复原再记一次。
      修复三层:(a) `shadow.py` events WAL(`flush → ev_size → save_state`,启动截断未提交尾部;
      实测注入假事件 → `truncated (122 bytes)`);(b) `load_universe` 重试 3 次 + 回退 +
      冷启动跳过周期(不再崩溃);(c) `--prune-dups` 修剪历史幻影事件(shadow 2 / vg 4,备份+
      重审 0 差异,不通过自动回滚)。`post_settle` 链加第 0 步 `ledger_audit`;`status.py`
      增加 `ledger:` 行。回归 `test_ledger_audit.py` / `test_shadow_wal.py` /
      更新 `test_shadow_state.py`(18 个回归全绿)。
- [x] **§72 universe 双 bug 修复**:`recorder.parse_end` 把 Zulu 当本地时间 ⇒ 本地 12:00 起
      609 个 12Z 市场被提前 8 小时除名(快照 11:38 的 1224 行/615 个 12Z → 12:02 的 615/0;
      两盘 138/143 个持仓条件失去 book,flat 口径虚高到 +$375/stale 66%);另修复 gamma
      部分页覆写(17:13 728→348,单页实测 100/100/100/58/0/0)⇒ `merge_universe()` 并集保底、
      只经到期收缩(recorder/sweeper 启动+刷新共用)。一次性修盘 `rebuild_universe.py`
      (hist 12h 并集,756→1481,持仓缺口→0),重启后 `1529 buckets (1390 fresh)`,12Z 行 697。
      回归 `test_universe_merge.py`(19/19 全绿)。详见 FINDINGS §72。
- [x] **§73 结算夜闸门三修**:关市后在真数据上连抓到 (a) `settle()` 的固定
      `due[:40]` 窗口会饿死排在"尚未 closed 的堵头"之后的已决议仓位 ⇒ 每轮
      `shuffle` 后切片(+离线饿死回归);(b) **拦路虎**:`post_settle` 的阈值分母
      只数仍有持仓量的仓位,影盘结算后仓位清零即离队 ⇒ 分母被自己的结算掏空、
      80% 判定可能永远不触发 ⇒ `settle()` 写入永久 `settled` 标记、
      `cohort_status` 继续计入已结算出队条件(+回归);(c) 彩排的 $1 固定容差随
      账本涨到 1130 股而失效 ⇒ 改为 0.1¢/股的比例容差。三修已随进程重启上线;
      详见 FINDINGS §73。
- [x] **4g 10-14T12Z 判定链**(20:23 完成,报告 `data/post_settle_2026-10-14.txt`):
      ledger_audit → reconcile_settle ×2 → prereg --verify ×4 → cohort_mark ×2 →
      adjudicate --equity-live → equity_curve --clob --clob-history,全节点 0 退出。
- [x] **判定产物修复 + 重发(14:54,§87)**:发现 13:38 报告里 `gate_scorecard` 段被
      **静默截断**(737 桶 vs 全量 4631——gamma 页 5-6MB、限速下超 30s 硬超时,
      旧代码失败即 break 且无告警;同时 test_settle 出现 SKIP、closed_events 返 0)。
      修复:超时 90s + 失败**打印告警** + 新增 `fetch(ttl=)` 让 30 分钟内的多云消费
      方共用同一次抓取(页大小保持 100,实测 25/页会把 14 天窗口砍到 66 桶)+
      `breaker_cooldown()` 诊断 + test_settle 有界重试。`--force` 重发报告(14:54,
      n_resolved=167/186=90%),验收仍 6/6。首版留档
      `/tmp/report10-15_1340_backup.txt`。
- [x] **4g 判定完成(10-16 13:38,§86)**:10-16 13:29:42 达 154/186(83%)自动触发,
      报告 540 行 + `.done`;验收 6/6 ACCEPTED(链内自检 + 落盘后阻塞验收两次一致);
      **判据 1:池化 n=204,model 0.2198 vs market 0.1594,+0.0605,t=+4.60 →
      市场显著更好**(独立复算 t=+4.61);**判据 2:对称盘 +$288.19 vs 门控 +$59.84,
      SYMMETRIC WINS(−$228.35),资本效率 +9.86% vs +4.51% 同向**;判据 3 scorecard
      min_p 0.02 dead-but-WON 2/397、locked-lost 0 → 阈值稳健。残余 32 条件
      (美西等尾部,时区门控)不影响 ≥80% 口径。**10-16/10-17 批次自动接管中。**
- [x] **4g 10-15 批次判定(已完成,见 §86/§87;以下保留原始判据存档)**:
      10-15 批次 2026-10-16 13:29 自动触发(post-close 13.5h)、14:54 重发终版;
      判据 1 池化 n=228(0.2144 vs 0.1559,t=+4.77,市场显著更好)、判据 2 对称盘
      +$361.47 vs 门控 +$154.03(−$207.44)、判据 3 全量 4631 桶阈值稳健;验收 6/6。
- [x] ~~**4g 等待项(10-15 批次)**~~ 已由 10-15 终版报告结清;其验收清单已成为例行模板(§86 七条 + `verdict_check` 6 节点),自动链对每一批重复执行,无需人工盯——10-16/10-17 落地后按同一清单复核即可。
- [x] **§77 后续批次铺轨(22:12)**:`verify()` 排除关市后冻结的行(既有文件零影响,
      原口径复算逐字一致);冻结 `prereg_2026-10-15_*`(10-16 有效行 43/44);`post_settle`
      批次改为自动发现(实测 10-14~10-17 全在列),明日 10-15 完成后自动接管 10-16。
- [x] **§78 登记冻结自动化(22:19)**:新增 `prereg_watch.py` 守护进程(每日一次、
      写一次幂等、迟跑无害),watchdog 已挂起并实测首轮 `present`;无人值守链闭合。
- [x] **§79 网络熔断器(22:35)**:`pmlib.fetch` 连续 3 次失败即 120s 快速失败 +
      到期探测、成功清零;把 §76 那类"楔死数小时"压缩到分钟级,7 个网络型进程
      已换新代码;回归 21/21。
- [x] **最终彩排(00:38,§84)**:完整链 15 步零失败(1088s),报告自带
      `ACCEPTED (6/6)` + criterion1 池化段(n=51 时点读数);`post_settle` 已换代
      (pid 90597)。**到此为止,明日判定所需的全部节点均已就位并有彩排证据。**
- [x] **判据 1 批次版落地(00:25,§84)**:`--verify` 增同刻配对 Brier 行;
      新 `criterion1.py` 做跨文件池化(两臂去重、同条件不同冻结时刻=独立单元、
      邻近聚类合并相隔秒级的两盘冻结);进链(硬步骤)+ 回归;真实首读 n=21
      (0.0821 vs 0.0774,t=+0.18,不显著——远月 28h lead 样本,明日全量裁决)。
- [x] **链内自检 + 第二条彩排(00:04,§83)**:`post_settle` 链尾加 `verdict_check
      --in-chain`(软步骤,把节点 2~6 的 PASS/FAIL 与判据 1 原表写进报告) +
      `.done` 落盘后自动跑阻塞版全 6 节点验收并把一行结论写进 `logs_post_settle.txt`;
      第二条彩排 1065s 零失败,报告内自检 `ACCEPTED (6/6)`;守护进程已换代
      (pid 79105);回归 22/22;preflight READY。
      明日只需:`python3 scripts/verdict_check.py --cohort 2026-10-15T12:00:00Z`
      (或直接看 `logs_post_settle.txt` 的 `-> acceptance:` 行)。
- [x] **验收脚本 + 10-15 全链彩排(23:39,§83)**:新增 `verdict_check.py`(6 节点验收
      + 判据 1 原表,只读不写)+ 回归 22/22;对 10-14 旧报告(正确拒 3/5)与 10-15 彩排
      报告(5/5 全 ok)双向验证;10-15 彩排 14 步零失败(1116s,不写 .done);
      `caffeinate` 续期 72h(覆盖 10-15/16/17 三个决议窗口)。
- [x] **状态面板补全 + 明日样本预核(22:40)**:`status.py` 进程段含全部 8 个守护
      进程与每类计数;10-15 判据 1/3 样本预核:shadow 192 行/99 条件、vg 218 行/
      112 条件(均含 model+market),明日可直接落锤。
- [x] **判定前就绪检查(22:36)**:新增 `verdict_preflight.py`(监管/台账/新鲜度/
      登记覆盖/.done/CLOB/磁盘,一条命令出 READY);首跑全绿。AC 下已挂
      `caffeinate -s`(30h)防空闲休眠。
- [x] **全链干跑(22:54~23:15,§80)**:对 10-16 用与自动运行同一代码路径跑到
      /tmp,12 步命令零失败(含新 gate_scorecard、新登记文件、post-close 排除);
      不写 `.done`,不影响明日自动触发。
- [x] **跨源结算一致性(23:10,§81)**:CLOB 与 gamma 在 223 个已结仓位上
      零分歧——判定报告的两套判据(realized / Brier)建立在同一套胜负上。
- [x] **实盘路径干跑复验(23:14,§82)**:`live.py` 单轮 dry-run 在当前数据上
      48 意图/29 市场,off-grid 等门槛计数全 0、买卖对称、不签名不下单;
      4h 的非凭据部分全部就绪。
- [x] **edge_ledger 历史版检验(20:5x 首跑,§75)**:配对 Brier(同刻 p_yes vs 市场 mid,
      1~6h lead,n=232~389)→ **市场显著更好**(t=+4.6~+5.9);`eq_wx` 虚高获独立印证。
      批次版判据 1/3 仍等 10-15(明日自动)。
- [x] **gate_scorecard 补进自动链(§75.1)**:14d 5830 桶,Brier 0.0625;dead-but-WON
      0.13%@min_p=0.02、locked-lost 0 → 现行门控阈值最优;§64.3 第五条命令此前
      不在 post_settle 链里,已补+回归。

## 剩余工作与后续计划 (2026-10-17 版)

### A. 自动进行中(无需人工干预)
- [x] **10-16 批次判定 — 完成(10-17 14:35,§98)**:ACCEPTED 6/6;realized
      sym **+$392.67** vs vg **+$102.31**(Δ +$290.36,SYMMETRIC);判据 1 n=48
      **MARKET BETTER t=+2.78**;资本效率 14.44% vs 6.32%。本批 cohort 增量
      (10-18 19:5x live,196/203=96.6%)sym +$28.39 vs vg −$88.52 → 对称
      **+$116.91(暂定;80% 报告时为 +$70.74)**。**中期门控领先 +$174 未兑现**
      (剩仓/结算在美区结算后定形;中期读数不作判定)。3/4 批,已折叠进
      CONCLUSION §1/§2 + FINDINGS §98。
      判据 1 冻结样本量(单元口径校正):10-16 = **60**、10-17 = **43**(此前 93/55~61
      为行数口径,高估;见 CONCLUSION §2)。
      **工程**:批汇总正则修复(`n= 48` 空格格式;否则 4/4 时 READY 永远判不过),41/41 绿。
      **最后一公里已自动化(10-17 04:0x)**:`scripts/finalize_watch.py`(watchdog 托管,
      每 20min 轮询)在 `.done` 落地后自动产出 `data/finalize_<tag>.md` 草稿 +
      `data/finalize_STATUS.md` + `data/CONCLUSION_READY.json`。
- [x] **10-17 批次判定 — 完成(10-18 14:20,§101)**:ACCEPTED 6/6;累计水平
      sym **+$494.95** vs vg **+$293.27**;但**本批 cohort 归属**:
      (10-18 19:5x live,184/191=96.3%)sym **+$126.30** vs vg **+$303.23
      → 门控胜 +$176.93(暂定;80% 报告时为 +$191.70)**。
      判据 1 n=36 **MARKET better but insignificant(t=+0.08)**;资本效率
      18.88% vs 19.77%(VG +0.89pp;注:该资本口径为 era 累计,100% 终版重算后
      翻为对称胜 −15.50% vs −18.48%,仅作辅助,判定以 Δbatch 为准,见 FINDINGS §139)。
      本批窗口 books 停摆 66%(§100)。
      **§0-A 条件 3 不成立(realized+资本均门控胜)→ 追加 10-18/10-19 两批确认;
      FINAL 暂缓至 10-20。**
- [x] **口径修正(10-18 19:5x)**:`cohort_preview`/`batch_summary` 统一按
      `state.started` 锚定,排除 10-14 旧重开账本(10-14 cohort sym 由 +$42.19
      修正为 +$36.90);`batch_summary` 主表改为同一时点 live 累计 + 本批 Δ,
      报告 era-cumulative 只留 JSON 审计。**FINAL 需 100% 结算覆盖**,80% 只触发
      自动报告/方向验收。
- [x] **post_settle 空 cohort 重试(10-18 20:31)**:采样确认进程不是卡死,而是
      某次 tick 读到空 cohort 后直接 sleep 1800s;现在空 cohort 60s 后重试并打
      WARNING,不再静默跳过整轮。`test_post_settle.py` 通过。
- [x] **全盘成交审计(10-18 20:4x)**:`audit_fills` 扩到 8 个影子盘,主盘/vg/nc/
      rs/ct/e2/c1k/nw 全部 **0 violations、0 pair-cap**;`fill_audit` 统一
      `print_ts` 口径,`audit_fills` 把旧条件/已修剪 interval 标 stale/unverifiable。
- [x] **影子盘资金上限 bug(10-18 19:4x)**:`process_prints` 现在在迟到成交入账时
      同时执行 `max_exposure` 上限;修复前 `shadow_c1k` 曾到 $1002/$1000(0.2%),
      回归 `test_shadow_gate.py` 已钉住。历史 0.2% 越界保留并标注,不改主盘参数。
- [~] **10-18 / 10-19 确认批次**:10-18 已于 **2026-10-19 13:46 判定**
      (报告 `data/post_settle_2026-10-18.txt`,ACCEPTED 6/6):
      **门控胜 Δbatch −$236.66**(sym −$71.30 / vg +$165.36,CLOB 覆盖 151/186=81%
      暂定);资本效率 9.44% vs 18.41%(门控 +8.97pp;注:era 累计口径,100% 终版
      重算后为对称胜 −15.50% vs −18.48%,仅作辅助,见 FINDINGS §139);判据 1 pooled n=40,
      model 0.1272 vs market 0.1357,**t=−0.37 → MODEL better(不显著,首次方向翻转)**。
      10-19 报告(预计 10-20 午后)是分支决定点:门控胜 → 六批 3:3 → 写
      "门控可能有优势";对称胜 → 六批对称胜 4 批 → 写"门控无稳定优势"。
      **数据质量预注册(10-18 20:23)**:10-18 books 静默 19.61%;10-19 断网前
      基线已 27.46%(最大 469min),两批都不算干净窗口;10-20/21 干净批次无条件补。
- [x] **10-16/17/18 状态侧 100% 覆盖(10-20 15:5x)**:`cohort_status` 现场为
      203/203、191/191、186/186;`cohort_bounds` 剩余均为 0;修正账本方向仍为
      10-16 对称、10-17 门控、10-18 门控。**报告文本仍是 80% 时点**,FINAL 前
      仍需逐批 `--force` 重跑。
- [x] **10-16/17/18 100% 终版报告重跑(10-20 16:51-17:00)**:三批均用
      `post_settle.py --force` 重跑,`verdict_check` 全部 **ACCEPTED 6/6**;
      报告内嵌自检也读取当前临时报告(修复了旧 `out_path` 自检假绿)。终版
      criterion 1:10-16 n=60 t=+3.25;10-17 n=43 t=+1.42;10-18 n=59 t=+0.98
      (后两批 MARKET better,不显著)。
- [ ] **FINAL 前的剩余 100% 重跑**:10-19/20/21 报告落地并到 100% 后,仍需用
      `python3 scripts/post_settle.py --cohort <cohort> --force` 生成终版;
      之后重跑 `verdict_check.py`、`batch_summary.py`、`cohort_bounds.py`。
      10-14 是唯一 legacy 报告(旧 prereg 无 model 列、旧报告无 scorecard),
      不伪造 6/6;`final_audit` 只对 10-14 显式豁免。
### FINAL 日操作手册(10-19 22:3x 写定)

按顺序执行,任一步失败即停:

1. **等全部 8 批 100%**:10-14..10-19(主 6 批)+ 10-20/21(干净批次)。
   香港兜底最晚 10-26 中午 CST;若某批仍 <100%,用 `cohort_bounds.py` 记录
   剩余条件与上下界,不得提前写 FINAL。
2. **逐批重跑报告**(`.done` 会让 watch 跳过,必须 `--force`;必须使用
   `7c8f6a8` 之后的代码,旧 10-16/17/18 报告里的
   "no settled positions yet" 是修复前的误报,统一重跑后会消失):
   ```bash
   python3 scripts/post_settle.py --cohort <cohort> --force
   ```
   10-16/17/18 已于 10-20 完成;对 10-19/20/21 以及任何报告时点 <100% 的
   批次各跑一次;原子写保证失败不丢旧报告。
3. **刷新批次汇总**:`python3 scripts/batch_summary.py`
4. **刷新草稿**(可选,便于对照):`python3 scripts/finalize_watch.py --once --force --since 2026-10-16`
5. **全量审计**:`python3 scripts/final_audit.py` — 必须输出
   "ALL CHECKS PASSED — safe to write FINAL";任何 FAIL 都不得写 FINAL。
6. **全量回归**:`for t in scripts/test_*.py; do python3 "$t" || break; done`
7. **人工折叠**:把 10-19/20/21 的结果写入 CONCLUSION §1/§2、FINDINGS、
   PLAN;核对 §A2 机械措辞;把 CONCLUSION 标题改为 **FINAL**。
8. **实盘前**:`verdict_preflight.py` READY → 通知用户准备账户/资金/VPS →
   `GO_LIVE.md` 第 1/2 节三步走(先 dry-run,再极小 probe,再 4h 小额)。

- [x] **香港兜底结算期限核实(10-19 22:2x)**:市场规则原文——"若观察日后第 7 天
      23:59 ET 仍无数据,按最低档结算"。对应 CST 期限:10-16 → 10-24 中午、
      10-17 → 10-25 中午、10-18 → **10-26 中午**。因此 FINAL 的 100% 覆盖
      **最早 10-26 午后**,与 10-20/21 干净批次(10-22/23)不冲突。
- [x] **FINAL 裁决只认预注册 8 批(10-20 23:1x)**:`final_gate` 固定
      `10-14..10-21`;10-22 及更晚 cohort 即使生成 `.done` 也不进入 §A2 裁决,
      防止单个杂散条件把结论误判成“冲突”。回归已钉住。
- [x] **FINAL 全量审计脚本(10-19 22:1x)**:`scripts/final_audit.py` 一条命令
      只读核对 11 项硬性条件(批次数≥8、覆盖 100%、验收 6/6、判据 1 无显著翻转、
      Δbatch 齐全、§A2 机械裁决、预注册哈希、ledger、fill audit、8 盘 integrity、
      进程监督),全部 PASS 才输出 "safe to write FINAL"。写 FINAL 前必须先跑。
- [x] **books 抓取饥饿二次修复(10-20 05:4x)**:§123 的 stale_first 仍有两处
      漏洞——失败 chunk 因时间戳不更新而永久霸占队首;单边无 bid 的不可报价
      条件因 `book_seen` 不更新而永久最旧。修复为 `touch_stale=True`(尝试即
      更新时间戳)+ 两腿 book 成功即标记 seen。10-20 现场:Jeddah 38C 267min
      断档恢复;118 个持仓条件中 0 个可报价条件 stale >30min;回归 48/48。
      既有断档不可回填,10-20 仍带 caveat;后续窗口机制已封堵。
- [x] **结算截止规则核实(10-20 23:2x)**:天气市场规则写明“观察日次日
      11:59 PM ET 或首个次日数据点,先到者结算”。对应 CST:10-19→10-21 中午、
      10-20→10-22 中午、10-21→10-23 中午。HK 7 天兜底只影响 10-16/17/18
      (已 100%),不再是关键路径。
- [x] **UMA 争议核实(10-21 01:3x)**:10-19 剩余 42 个里 **14 个
      `umaResolutionStatus='disputed'`**(paris 6 / warsaw 4 / milan 3 /
      sao-paulo 1),26 个未提案。80%(143)仍可能今天到;但 100% 取决于 UMA/DVM,
      **可能顺延数天**。FINAL 时间线改为“10-23 之后,取决于 UMA 争议”,
      不设假的硬期限。
- [ ] **10-20 / 10-21 干净稳健性批次(预注册)**:因 10-18/19 均带 books 污染,
      FINAL 前无条件补这两批;与主 6 批并列报告,不替换。若方向冲突 → 写
      "方差主导,无法区分,不上门控";同向才写方向结论。
      **基线已核(10-22 09:5x)**:10-20 静默 3.42%(195/195)、10-21 静默
      4.52%(125/125),均干净;`final_audit` 只剩缺这两批报告。
- [x] 每晚 21:00+ `prereg_watch` 自动冻结次日登记(判据 1 的样本来源),已常驻。
      **10-20 已于 21:14:22 冻结**(两臂 + SHA256SUMS 全部 OK;cohort 行
      sym 163 / vg 183,model/market 齐全)。

### B. 阻塞项(需用户输入)
- [ ] **4h 真机三步**(唯一需要凭据的事):非受限地区账户 + `PRIVATE_KEY` + USDC/pUSD;
      步骤:`live.py --preflight` → `--probe-order --live`(极小单)→ 小额循环;
      通过标准见 `GO_LIVE.md` §1/§2。

### C. 研究队列(我方即可推进,按优先级)
- [x] **C1 非天气市场扫描 — 步骤 1 完成(§88)**:新工具 `scripts/scan_tags.py`
      (9 tag × 前 60 市场,337 个双腿市场,快照 `data/snapshots/tags_scan_*.json`)。
      修掉两个取数 bug(`/markets` 忽略 tag_slug;`/books` 的 asks 最优在最后)。
      结果:**候选 44 个**——四条件非天气独有;最同构的是 **crypto 价格阈值阶梯**
      (btc-above-82k-oct21: 空间 2%/深度 250/vol $26.8k),tech/business/geopolitics
      有零散候选;价格历史核对确认非僵尸盘口。判据=space≥1%(2 tick 后)+ 深度≥20 +
      未交叉 + vol24≥$500 + maker 免费。
- [x] **C1 步骤 2 — 基础设施+开盘(§94)**:`nonweather_universe.py`(初始 26 市场,
      每日重建;当前 **41 市场**)、
      recorder 非天气独立通道、`shadow.py` 非门控模式、watchdog 托管,
      **只读影子盘 `shadow_nw` 已于 2026-10-17 01:12 开盘**(22 市场/44 腿/$414)。
      每日 tag 扫描(`tag_scan_daily.py`)与 `tag_persistence.py` 继续跑;
      **非天气名单已入每日链**(02:07 起每日重建;当前 41 市场,recorder ≤30min 内取用)。
      **01:45 补丁**:非天气成交改逐市场轮询(capture 11%→93%,§94 附注),
      审计工具 `capture_audit.py` 可随时复测。
      **02:30 修复**:`_amap` 周期刷新丢非天气 token 导致"永不成交"(§94 附注),
      已修+实盘验证(4 分钟 3 笔);realized 纪元自 02:27 起算。
      **回归网**:`fill_audit.py`(+test)对 8 盘常态核对 应成交 vs 实成交
      (天气盘 ratio 0.61~0.72 为正常带;0 成交即 FLAG),已入每日链。
      **rs 保真**:size_map 每小时重建(池名单漂移曾致 7.5% 报价低于门槛),已修+复测 OK;
      arms_readout 增"paired%"列(成交→配对转化率;新盘 20~31% vs 老盘 48~53%,随龄收敛)。
      **10-20 决策点(改为续/扩/杀)**:crypto 候选 3 天 ≥2/3 过筛率,差→关停本线。
- [x] **C2 按城市 P&L 排名 — 完成(§89)**:`scripts/city_pnl.py`(+`test_city_pnl.py`,
      25/25 绿),快照 `data/snapshots/city_pnl_2026-10-17.json`。49 城,未映射 0。
      两盘皆正 27 城(helsinki/taipei/chicago 两盘 Top-3)、皆负 12 城
      (atlanta −70/−51、shenzhen −76/−30、munich −41/−42 最重)、符号翻转 10 城。
      剔除 12 双亏城回吐 +327.9/+290.0,但翻转城=过拟合警告 → 改为 C6 影子变体验证。
      口径=事件日志全量累计,与 4g 报告窗口不同,只用于城市间相对排名。
      **10-16 结算波后刷新(§99)**:双亏城 12→16;原排除城 11/12 仍双亏,新进
      shanghai/lucknow/seoul/jeddah/guangzhou → 固定名单不稳,10-20 按
      "固定名单 vs 动态最差城"两种口径一起评估,不中途改 nc 参数。
- [x] **C3 做市奖励金化 — 完成(§90)**:`scripts/rewards_yield.py`(+`test_rewards_yield.py`,
      26/26 绿),官方公式对拍(S=((v−s)/v)²、双边取 min、单边/3、mid 区间外必须双边)。
      全宇宙 443 活跃池 **$12,101/天**(380 个 10-16 新开);可报价子集 294 池 $8,560/天;
      现政策达标 161 池 $4,705/天,加码到 rewardsMinSize 后 199 池 $7,253/天;
      最肥池 min=100 股(我们 size=20 进不去),min=20 的 $56-58/天池双腿≈$20 名义。
      **影子盘无真实挂单 → 奖励收入只能实盘测量**;奖励不改逆向选择,门控保留。
- [x] **C3b — 完成(§93)**:`scripts/reward_share.py`(+test)。触价竞争折算后
      $4,982/天上限 → **$1,424/天**(28.6%),份额多在 38%~65%;偏乐观(深层不可见+
      竞争还在涌入)。快照 `data/snapshots/reward_share_2026-10-17.json`。
- [x] **C4(上)记账与工具 — 完成(§92)**:`weather.annotate` 现在每快照记 3 个变体
      (p/p_grid/p_none + lead);`scripts/nowcast_gain.py`(+test,28/28 绿)按 lead
      0-1 / 2+ 分层出 Brier 与配对 t。即刻背景:lead-1 预报误差 sd=1.09°C;
      真实误差口径下 dead-but-won 9@0.02(§86 事后口径 4/2509)、locked-lost 仍 0。
- [x] **C4(下)读数 — 完成(10-18,§102)**:485 条件、64,516 快照(按条件聚合,
      避免快照自相关虚高)。live Brier **−0.0103 vs pure**(t=−4.47),
      METAR 改动子集 **−0.0243**(t=−4.50),78% 条件更优 → **nowcast 有效,保留**;
      `min_p_side` 无需按 lead 分档(尾部误差已近零)。注意与"市场更准"不矛盾。
      01:2x 首查:3105 行带对照字段、0 个 METAR 改变了 p(夜间 run 不 binding,预报值
      更高;Tokyo 样例:METAR run_max 22.0 vs 网格 19.6,但 mu=预报 22.8 已溢出);
      统计质量等 10-17/18 市结算后才有。**每日摘要已自动化**
      (`data/snapshots/nowcast_gain_<date>.json`,含分层 Brier/配对 t/改动计数)。
- [x] **C5 队列保真度仪表 — 完成(§91)**:`scripts/queue_survival.py`(+test,27/27 绿)。
      B_ 占比 44.4%→55.6% 上升(10-16 跳升与奖励上线同刻,maker 变多的
      假设);taker 大小估计 B_ 存活率 ~24%。对称:raw $1381/strict $618/calibrated $798;
      门控 strict $607/calibrated $820;规划用 strict 下界,实盘首周复核。
      快照 `data/snapshots/queue_survival_2026-10-18_preclose.json`。
- [ ] **C5b(持续)**:每 1-2 天重跑 `queue_survival.py`,观察 B_ 占比是否继续爬升。
      **已自动化**:每日任务追加 queue_replay 滚动反事实 4 行(两盘 × 基线/--shift-joins)
      到 `data/snapshots/queue_replay_ledger.jsonl`。小窗首测(121min):"join 也上抬
      1 tick"→ 成交 19→28、realized $1.90→$2.22(样本小,累积几天再判定)。
- [ ] **C6 策略变体 A/B**(影子可并行,成本≈0):"只做 contested 桶"/"只做近月"/
      不同 `min_edge`/不同库存上限,各起一个对照盘,每 2 周读一次结果。
      **新增(§89)**:加"排除 12 个 persistent-negative 城市"变体(名单=两盘皆负:
      atlanta/shenzhen/munich/chongqing/ankara/london/kuala-lumpur/milan/moscow/
      karachi/istanbul/seattle),与全量盘并行 2 周后比较;若优势稳定再考虑合并。
      **新增(§90)**:"奖励型尺寸"变体——报价 size 抬到 max(cfg_size, rewardsMinSize)
      (资本允许时),影子验证对 merge/库存的影响(奖励收入影子测不到,留实盘测)。
      **10-19 03:18 收紧**:`shadow_rs` 只报价活跃奖励池,避免名单刷新窗口
      产生低于 `rewardsMinSize` 的报价;变更前后读数分段比较。
      **已开(§95)**:`shadow_ct`(contested 0.15~0.85)、`shadow_e2`(min_edge 2%)、
      `shadow_c1k`($1k 上限,半资金曲线);连同 nc/rs 共 5 个 C6 盘并行。
      **完整性审计**:`arms_readout.py`(+test)逐盘核对策略不变量;首跑抓出并修复了
      rs 盘的"再平衡腰斩奖励尺寸"冲突,现 8/8 盘 OK。
      **共同窗口(10-18 补)**:变体启动时间不同,2 周读数不得直接比
      `state.realized`;`arms_readout.py` 新增 `c18+$`(cohort end >= 10-18,按
      `state.started` 锚定),10-20/10-31 的 C6 排序以该列为准。非天气 nw 盘
      用自己的 universe,不适用该列。
      **nc 变体先行证据(§96)**:成交后+1h 漂移最差城市(jeddah/busan/chongqing/
      shenzhen/KL/istanbul)与 §89 双亏城重叠 → 机制上支持城市过滤,10-20 一并评。每日快照入
      `data/snapshots/arms_<date>.json` 与 `rewards_<date>.json`(tag_scan_daily 内),
      2 周后读逐日轨迹而非单点。
      主盘/门控盘已实测被 $2k 上限卡住 21~23% 时间(库存 +$720/天),**不中途改主盘参数**
      (保 4g 可比性),资金问题交给 c1k 与实盘阶段回答。

### D. 工程质量(低优先,空闲时做)
- [x] **VPS venv 部署修正(10-19 02:15)**:systemd watchdog/live 改用
      `/opt/poly_weather/.venv/bin/python3`,部署文档补齐 venv/pip/预检;
      新增只读 `deploy/preflight.sh`;Linux 跳过 macOS `caffeinate`;
      直连必须显式 `PM_PROXY=` 空值;preflight 依赖探测修正为 `polymarket`;
      preflight 以 polyweather 用户运行,避免 root-owned 缓存;
      部署文档顺序修正为先建用户/目录再 clone/chown;
      `test_deploy_config.py` 静态回归和临时 venv 实跑均通过。
- [x] **奖励尺寸完整性(10-19 00:21)**:固定奖励尺寸模式禁用配对补全,
      防止报价被缩到 `rewardsMinSize` 以下;`arms_readout` 只审计活跃奖励池。
      10-19 03:18 再收紧为**只报价 size_map 内市场**,消除名单刷新窗口;
      `shadow_rs`/`shadow_c1k` 已重启,当前 8 盘 integrity 全 OK。
- [x] **监督链单例锁(10-19 00:04)**:watchdog 持有 `.watchdog.lock`;
      tag_scan_daily 的 keepalive 改用同一把锁,避免 pgrep 假阴性导致
      watchdog/scan_tags 递归派生。修复 tape-health JSON 写入缺 `json`
      导入,以及 status.py 把 pgrep 自身计成重复 recorder 的假阳性;
      全量回归 46/46,现场收敛为单 watchdog。
- [x] **磁带快照停摆修复(10-18 23:30)**:zombie/启动宽限 + smart-search timeout +
  books 30s/4 并发 + trades/extra-trades 预算 + shadow settle 8s 预算;一轮 books
  覆盖 60→791 bucket,影子盘恢复报价。回归 `test_watchdog.py`、`test_tape_watch.py`、
  `test_pmlib_fetch.py`、`test_scan_budget.py`、`test_shadow_gate.py`。
- [~] gamma 慢页缓解:**暂缓,原因已复核**——瓶颈是代理带宽(5-6MB/页 × 顺序下载),
      并行取页共用同一条管子,收益存疑;`end_date_min` 过滤会改动判定链的输入口径
      (§86 覆盖率依赖完整窗口),在 10-16/10-17 判定季不冒这个险。10-19 后再评估。
- [x] **跨批次结论汇总 — 完成**:`scripts/batch_summary.py`(+test) 一条命令列出所有已完成
      批次的 sym/vg realized、Δ、资本效率、判据1 池化、6/6 验收、Brier/灾难行,并自动评
      CONCLUSION-READY(≥4 批 + 判据1 全 MARKET BETTER + 验收全 6/6 + 对称胜 Δ)。
      当前:2/4 批(10-14/10-15),快照 `data/snapshots/batch_summary_2026-10-17.json`。
- [x] **磁盘水位告警 — 完成**:`tag_scan_daily.py` 每日检查(free<20GB 或 data/>10GB
      打 WARN;当前 361GB free / data 1.03GB -> ok)。归档仍未做(余量充足,不急)。

### E. 里程碑判据(何时可以说"定论")
- [ ] **favorite-only 真 settle gate**:`h8fav6f`/`h8fav6g` 目前只有投影
      (10-22 10:2x:`h8fav6f` 残余 $4,662→结算 +$243/+5.2%;`h8fav6g` $2,858→+$130/+4.5%)
      和独立 tape 回测。**真样本时间线**:两臂各持 145/144 个 10-22 cohort 条件,
      10-22 20:00 CST 关市后 UMA 陆续结算 → 今晚/明晨出首批真实 settle;10-23 cohort
      94/90 个次日结算。**必须等 10-22 cohort 真实结算为正**,才允许进入
      `GO_LIVE.md` 的 4h 真机三步。否则保持 NO-GO。
- [ ] **forward gate 判据修订(§0-A6,10-22 10:2x)**:fpm≥3 降为加分项/非否决
      (10s 周期可复现目标节奏但 pickoff 30-34%→68%,即毒流);硬约束改为
      realized>0 / maxDD<25% / pair≥40% / pickoff≤35%,在此四项内按 strict 净 EV 取优。
      `scripts/forward_gate.py` 已同步(显示 fpm 但不作为 FAIL 项)。
- [x] 奖励 accrual 工具:`scripts/reward_watch.py`(+test)已建,从实际挂单估上限;
      实盘演练用它记账。
- [ ] **奖励捕获(实盘测量项,影子无法验证)**:`rewards_yield.py` 今日可报价池
      **$7,301/天**(上限),§93 竞争份额 ~$1.4k/天;`rewardsMinSize≈20` 股,
      目标 size 5 拿不到。`shadow_rs` −$1,376 仅价差/结算、不含奖励,故不否决。
      实盘 4h 演练需把报价 size 提到 ≥20 于奖励池市场,**单独记账奖励 accrual**
      (按日 epoch),与价差/结算 P&L 分开;实测到真实奖励前不当收入。
- [ ] **10-16 与 10-17 两批**判定 6/6 且判据 1/2 方向一致 → 模型无市场外优势、
      价值门控不利的结论从 2 批扩到 **4 批**,可写"定论"并据此关闭门控分支。
      检查工具已就绪:`python3 scripts/batch_summary.py`(自动评 CONCLUSION-READY);
      **最终结论落点 `CONCLUSION.md` 已建并持续更新(§0 预注册规则 + 批次表 + 变体中间读数)**。
- [ ] **C1 步骤 1 表**产出 → 决策"是否开非天气影子盘";若开,2 周数据后再判。
- [ ] **4h 真机**三小步通过 → 4h 小额实盘 → 与影子盘对比(滑点/成交率/r)。

## 守护进程持久化(2026-10-22 11:0x)

watchdog 现由 LaunchAgent `com.polyweather.watchdog`(`deploy/com.polyweather.watchdog.plist`,
RunAtLoad+KeepAlive)托管,跨登录/重启自动拉起;`nohup ... &` 在本机随 shell 退出会被回收,
不要再那样起守护进程。重载:`launchctl unload/load ~/Library/LaunchAgents/com.polyweather.watchdog.plist`。

**2026-10-23 21:0x 修复**:旧 plist 的 Python 路径 `3.11.17` 已失效,LaunchAgent 实际
未运行;现已改为 `/opt/homebrew/opt/python@3.11/bin/python3.11`,并让 watchdog 把所有
`python3` 子进程重写为自身解释器(`child_argv`),避免 launchd 的 PATH 把 desk 静默
降到 Apple 3.9。h12 首个非零报价的记录也并入 watchdog 主循环,不再依赖会被 shell
回收的 `nohup` 监控进程。当前 LaunchAgent `state=running`。

## 硬性前置条件

1. **网络**: 当前机器所有 `*.polymarket.com` 直连均超时/DNS 污染, 必须部署海外 VPS 或稳定代理。
   **运行环境**: 笔记本合盖休眠会冻结全部守护进程(2026-10-15 实测:休眠 2h42m +
   唤醒后代理楔死 ~2.5h,合计桌面无报价 ~7h48m;追补打印因 interval 过期无法回放成交,§76);
   跨夜/结算窗口需保持不休眠(或换常开主机);**已做(§95 工程)**:watchdog 增
   磁带陈旧自愈——books.jsonl 停写 >20min / gt.jsonl >30min 且进程存活 → 重启
   并带 30min 冷却(`test_tape_watch.py` 钉住)。
   **已做**:AC 电源下挂多窗口 `caffeinate -s`(10-17 02:10 补 72h 窗),且每日任务
   自动检查/续挂(**自续,理论上无限期**;`pgrep -fl caffeinate` 可见)——
   仅阻止**空闲**休眠;合盖休眠不受其保护,仍须避免。
2. **账户**: Polymarket 需要非受限地区账户 + 充值(USDC on Polygon)。
3. **资金**: 建议 ≥$10k 起步(低于此, 固定成本占比过高)。**§95 实测补充**:影子盘
   $2k 上限下,夜间结算时滞造成 6.3h+ 大块停摆(全窗口 22.9% 被卡);要 24h 不限流,
   天气盘 ≈ 两个 cohort 库存 ≈ $4k;≥$10k 覆盖多日周转+gas/结算缓冲。

## 2026-10-21 15:05 实盘策略决定

- 用户明确:**实盘只做对称做市**;价值门控仅保留为研究对照,不上真机。
- 新增 `python3 scripts/final_audit.py --symmetric-only`:仍要求 8 批 100%、
  每批 6/6、ledger/fills/arms/preflight 全绿,只跳过 A/B 分支选择。
- 10-19 方向已由 `cohort_bounds` 锁为对称胜(总区间 `[+0.34, +24.08]`);
  主六批机械比分 **对称 4 : 门控 2**。
- 10-20/21 仍按 §A5 作为**对称策略本身的干净稳健性批次**,不能因放弃门控而跳过。

- [x] **用户资金决定(10-21 15:4x)**:实盘计划资金 **$8,000**;新增
      `shadow_c8k`(`--max-exposure 8000`)作为目标资金 arm,与 `shadow_c5k`
      形成 $2k → $5k → $8k 资金曲线。主盘参数不变。
