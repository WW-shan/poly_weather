# 下一轮目标复制研究计划（2026-12-01）

- **状态：** `WAITING_FOR_COLLECTOR_DATA`
- **性质：** 研究预注册草案，不是回测结果，不是实盘授权
- **生产结论：** 仍为 `NO-GO`
- **核心目的：** 修正 maker 费率与执行假设，定义采集器产出新数据后可直接执行的目标复制回测

> 本文件在任何新数据被读取前冻结研究问题、基准配置、指标和验收门。
> 新数据到位后，只能按本文件执行一次；若样本不足，结论必须是
> `DATA_INCOMPLETE`，不能通过扩窗、调参或改门槛补救。

---

## 0. 本轮修正

### 0.1 maker 费率

Polymarket 天气市场的费率结构是 **takerOnly**：

- 我方 maker 成交：**手续费 0**
- 我方 taker 成交：按 point-in-time fee schedule 计费
- maker rebate：只有存在明确证据时才计入；否则按 0

因此：

1. 所有 maker 策略的主结果不得扣 0.5c/1c “手续费”
2. `--fee-per-share 0.005/0.01` 只能作为附录压力测试
3. fee stress 不得参与 `PASS/FAIL`
4. 只有 `target-taker` 等主动吃单分支才使用真实 taker fee

### 0.2 防御性回测

不再把多个任意悲观假设叠加成一个 gate：

- 不再默认使用 `3x queue`
- 不再把 `50% fill fraction` 与 queue stress 同时施加
- 不再把 `all-unresolved-loss` 当主策略结论
- 不再把 `--require-arrival-proof` 的结果当唯一经济基准
- `stale book`、缺失 fee schedule、无法因果定位的盘口仍然禁止用于成交

原则：

> 主结果只使用一个可解释、可校准的现实基准；其他压力测试只做单变量敏感性，不参与主判定。

---

## 1. 要复制的对象

目标钱包：

`0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D`

目标不是“天气预测机”，而是一个：

- maker 为主
- 中位成交约 5 股
- 99% 做 highest-temperature
- 覆盖约 49 个城市
- 每个事件约 4–5 个连续温度桶
- 首腿中位约 37–40 小时前进入
- 75% 左右的首腿在 24–48 小时窗口
- pair completion 约 61.6–74.6%
- merge / buy shares 约 23.5–28.3%
- 高频使用 MERGE / CONVERSION 回收和重塑库存
- 裸 cheap YES 是主要亏损源
- 最近样本单位 edge 约 +0.425c/share
- 全账本口径约 +0.515c/share
- 65 个 24h 窗口口径约 +0.99c/share

因此下一轮研究的问题不是：

- 天气模型能否预测赢家
- 能否在目标成交后追单
- 能否在静态价格带里继续扫参数

而是：

> **能否用 5 股小单、宽覆盖、4–5 桶、24–48 小时窗口和正确的库存回收流程，在 maker 零手续费下复现一个稳定为正的 pair-assembly desk？**

---

## 2. 研究假设

### H1（主假设）

目标的可复制 edge 主要来自：

1. 连续桶选择；
2. 小单被动成交；
3. 双腿/补腿配对；
4. MERGE 回收资金；
5. 控制裸 cheap YES 尾部。

如果 H1 成立，则：

- 单位 edge 不需要达到 3.83c
- 稳定正值应落在约 **+0.2c 到 +1.0c/share**
- 收益主要由成交次数、资金周转和低库存占用放大，而不是单笔大 edge

### H2

NO 0.50–0.70 的 cheap-pair completion sleeve 可以提供薄但真实的 pair lock。
该 sleeve 只允许：

- 已持有 NO 后买 YES 完成配对
- 或已持有 YES 后买 NO 完成配对
- 禁止裸开 cheap YES

### H3

NO 0.80–0.90 的低价 carry 在 **5 股小单** 下可能有效，但必须满足：

- 24–48 小时进入
- 不追高
- 事件、城市、残腿三层 cap
- 不因为短期亏损加仓

### H4

残腿选择和 conversion 后库存形态是净收益的主要风险来源。
conversion 本身不是 alpha，只有与目标式选桶和残腿控制结合时才值得测试。

---

## 3. 数据触发条件

只有同时满足以下条件，才允许启动回测：

### 3.1 采集器数据

- 新自然停止的 L2 session
- `session_complete=true`
- `session_clean=true`
- 全部注册 token ready/seen
- fee schedule 完整
- 0 gaps / reconnects / errors / server-time regressions
- replay 21/21 PASS
- trade coverage 27/27 PASS
- session boundary / fee gate 11/11 PASS
- 目标 activity 在精确窗口内 cursor complete

### 3.2 样本独立性

- 必须是 **2026-12-01 之后** 新采集的数据
- 不得复用已经被检查过的 10 月或 11 月窗口
- 不得用新数据补旧窗口
- 不得先看结果再决定样本范围

### 3.3 最低样本量

- 至少 **20 个 active days**
- 至少 **500 fills**
- 至少 **100 个 city-date events**
- 结算覆盖至少 **95%**

不满足时：

- 结论只能是 `DATA_INCOMPLETE`
- 不调参
- 不降门槛
- 不把未结算头寸当作获胜

---

## 4. 主回测配置

### 4.1 Universe

- 天气最高/最低温市场
- 只使用事件发生前可见的 PIT universe
- 以目标在先前 24 小时有公开 TRADE 的事件作为 target-active 发现集
- 每个事件包含所有当时 active 的温度桶
- 禁止使用事件结束后的 winner、closedTime 或结算信息做入场

### 4.2 交易节奏

- 主要在距结算 **24–48 小时** 报价
- 允许 12–48 小时作为诊断，不作为重新选参依据
- 每 30 秒更新一次
- 不追价、不因为短期行情改变预注册 bucket 集合

### 4.3 下单结构

主基准：

- **每腿 5 股**
- 每事件最多 **5 个桶**
- 每事件最多 **10 个活跃报价**
- maker-only
- 不允许主动吃单
- 不做 market order
- 不在盘口为空或过期时成交

### 4.4 配对与库存

- 首腿可以是 YES 或 NO
- 补腿只有在 `yes_cost + no_cost <= 1 - min_pair_edge` 时允许
- `min_pair_edge` 冻结为 **0.01**
- 配对后立即 MERGE
- 裸 cheap YES 价格 `< 0.10` 禁止
- 单事件成本 cap：**$20**
- 单城市成本 cap：**$100**
- 总成本 cap：**$500**
- 最大残腿库存：**$100**
- FIFO 库存回收

### 4.5 Conversion

- 只有在 conversion index set、receipt 和库存路径全部可解码时才进入主回测
- 否则 conversion 只作为单独诊断 arm
- 不允许把 conversion cash 当独立 alpha
- 不允许从价格或标题推断 index set

---

## 5. 主指标

所有指标必须在同一冻结样本上计算：

- 净 PnL = realized cash + official settlement
- fills
- shares
- active days
- city-date events
- unit edge（c/share）
- pair completion（condition-level）
- merge / buy shares
- residual YES / NO shares
- cash drawdown
- top-1 event contribution
- top-5 event contribution
- 10m post-fill markout median / coverage
- 1h post-fill markout median / coverage
- adverse-selection pickoff rate
- 未结算成本
- fee paid（maker 必须为 0）

mark-to-market 只做诊断，不作为主 PnL。
无法结算的残腿必须进入 `unresolved_cost`，不能当作赢或零。

---

## 6. 目标复制研究门

这不是生产门，也不替代生产门。

### 6.1 样本门

- active days >= 20
- fills >= 500
- city-date events >= 100
- settlement coverage >= 95%
- fee schedule coverage = 100%

### 6.2 行为门

- pair completion >= 50%
- merge / buy shares >= 15%
- median pair cost <= 0.99
- 裸 cheap YES initiation = 0
- 单事件最大成本 <= $20
- 单城市最大成本 <= $100
- 总成本 <= $500

### 6.3 经济门

- net PnL > 0
- unit edge >= +0.20c/share
- 正收益 active days >= 60%
- top-1 event 对总利润贡献 <= 25%
- top-5 event 对总利润贡献 <= 60%
- 10m markout median >= 0
- 1h markout median >= -0.5c
- cash drawdown <= 20% of deployed capital，且绝对额 <= $150
- 未结算成本 <= 买入成本的 15%

### 6.4 判定

- 全部通过：`TARGET_REPLICATION_PASS_RESEARCH_ONLY`
- 样本不足：`DATA_INCOMPLETE`
- 任一经济/行为门失败：`TARGET_REPLICATION_FAIL`
- 任何情况下都不能直接进入实盘

**禁止使用 3.83c 生产门判定 target-replication。**
3.83c 只属于原有 clean-NO 生产策略，不能拿来否决一个目标自身只有 0.4–1c edge 的机制研究。

---

## 7. 执行模型

### 7.1 主模型

- maker 手续费 = 0
- 使用因果 full-depth L2 盘口
- 队列按当时可见 touch depth 计算
- 只有成交价穿过我方报价且前方队列被消耗时才算 fill
- 不允许“看到目标成交后同价挂单就假设成交”

### 7.2 单变量敏感性

只允许一次改一个轴：

- queue ahead：0.5x / 1x / 2x
- fill probability：50% / 75% / 100%（仅诊断）
- 10m / 1h markout：0 / 0.5c / 1c adverse（仅诊断）
- settlement coverage：95% / 100%（仅诊断）

禁止同时叠加。

### 7.3 arrival proof

- 主结果使用带真实成交时间的权威成交流
- 只要报价在成交前存在且盘口因果，可计入
- `ingest_ts` 和 `--require-arrival-proof` 只用于数据可见性审计
- 如果无法证明报价在成交前存在，则该 fill 不得进入主结果

---

## 8. 数据到位后的执行顺序

1. 冻结新 session 清单、manifest、SHA-256。
2. 跑 session admission：complete/clean、21/21、27/27、11/11。
3. 冻结目标 activity 精确窗口和 cursor receipt。
4. 构建 PIT universe；禁止 post-signal backfill。
5. 生成并冻结 PREREG JSON 和代码哈希。
6. 只运行一次主基准。
7. 跑独立审计，检查 fill、fee、queue、depth、库存和结算。
8. 输出 `PASS / FAIL / DATA_INCOMPLETE`。
9. 更新 `FINDINGS.md`、`HANDOFF.md` 和本目录结果文件。
10. 不调参、不重跑、不扩窗；除非用户明确开启新一轮研究。

---

## 9. 明确不做

- 不做静态价格带 sweep
- 不追目标成交
- 不用 taker 成交模拟 maker 策略
- 不对 maker 加 fee stress
- 不用 3x queue 作为主 gate
- 不把 50% fill 与 queue stress 叠加
- 不把 all-unresolved-loss 当主 PnL
- 不用 3.83c 否决 target replication
- 不把未结算头寸当成获胜
- 不上真钱、不签名、不读 credentials、不下单

---

## 10. 结果文件约定

新数据回测完成后，必须产出：

- `PREREG.json`
- `PREREG.sha256`
- `SESSION_INPUTS.json`
- `BASELINE_RESULT.json`
- `BASELINE_RESULT.md`
- `INDEPENDENT_AUDIT.json`
- `FINDINGS.md`
- `HANDOFF.md`

最终只允许一个状态：

- `TARGET_REPLICATION_PASS_RESEARCH_ONLY`
- `TARGET_REPLICATION_FAIL`
- `DATA_INCOMPLETE`

---

## 11. 当前动作

**现在不跑回测。** 当前只等待采集器产生满足第 3 节条件的新数据。

数据到位后的第一件事不是调策略，而是：

1. 验证 session admission；
2. 冻结输入；
3. 按本计划跑一次主基准。

在此之前，任何参数选择都不算预注册，任何历史 headline 都不算新证据。