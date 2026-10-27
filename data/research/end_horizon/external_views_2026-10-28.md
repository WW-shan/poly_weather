# 外部实战与网络观点复核（2026-10-28）

范围：只回答一个问题——预测市场做市里，“配对/merge 为主”是否比
“residual edge 为主”更安全、更稳定。这里的“外部”包括公开钱包、公开
代码、HN 讨论、行业博客和论文；匿名论坛观点只作为假设来源，不作为
统计证明。

## 1. 最接近的公开实战案例：Kacho / polymm

- 作者：Kacho（公开钱包 `polymarket.com/@b00k13`，代码
  `github.com/kachence/polymm`）。
- 时间：2026-01 至 2026-04，体育/电竞市场，限价单做市 + 反腿对冲。
- 规模：3,858 笔 bet，成交额约 `$95,830`，净实现 **+$4,973.06**。
- 拆分：
  - 已配对套利 **+$8,293.46**；
  - 未对冲的方向性残腿 **−$3,184.78**；
  - 取消比赛退款 **−$134.43**；
  - 费用/舍入 **−$1.19**。
- 月度净额：1 月 `+$1,897.61`、2 月 `+$2,505.56`、3 月
  `+$390.40`、4 月 `+$179.50`。胜率 47.5%，但这不是方向性胜率。
- 作者自己的归因：残腿下单时也按 ≥7% edge 计算，但实际被
  stale odds（最多约 30 分钟旧）、更快对手扫单、de-vig 偏差和
  扩张到自己不会定价的市场吃掉。后期把下单量降到 10 股。
- 结论：**配对腿赚钱，不等于整个策略无风险；未配对残腿是同一套
  执行流程的强制成本。**

来源：

- <https://kacho.io/polymarket-arbitrage-real-numbers>
- <https://kacho.io/why-my-polymarket-arbitrage-bot-lost-money>
- <https://github.com/kachence/polymm>

### 1.1 同一项目的审计事故

公开 issue #1 指出，仓库里的 `polymarket_attribution.py` 把同一钱包
算成 **$39,595.61**，而作者公开的净额是 **$4,973.06**，约 8 倍：

- 4,168 个 outcome token 中，414 个出现负净股数；
- 43,750 股“卖出了但从未买入”；
- 66% 的 P&L 落在这些异常条件里；
- 即使剔除异常条件，仍剩 `$13,369.12`，是公开值的 2.7 倍；
- 脚本最后用 leaderboard 总额减去链上重放值，把差额塞进
  `v2_era`，所以底部总能“对上”，但差额本身不可归因。

作者复现后删除了该脚本，并承认“broken independent check is worse
than none, because it launders a wrong number through an authoritative
looking total.” 这条对任何做钱包归因/回测的项目都适用：

- 必须有 share conservation（买入 − 卖出 − merge − settle 不为负）；
- 不能用“总额减重放”的 plug 掩盖缺失成交；
- 数据源分页/API 版本变化必须显式报错，不能静默截断。

来源：

- <https://github.com/kachence/polymm/issues/1>
- <https://github.com/kachence/polymm/issues/3>

## 2. HN 实战者观点

### 2.1 未配对库存比“找到价差”更难

HN 用户 `sharp_runner_84` 在双面套利帖下说：Polymarket CLOB 两侧深度
经常不对称（一侧 5k、另一侧 30k），一边瞬间成交、另一边不成交；必须
有 naked position tracker，在残腿平掉前停止新配对，否则会“以为在套利，
实际在累积方向性风险”。

来源：<https://news.ycombinator.com/item?id=47486268>
（主帖是 Benjamin-Cup 的自述：<https://news.ycombinator.com/item?id=47416315>）

### 2.2 美元 P&L 本身说明不了统计显著性

HN 用户 `jbowz` 对 Kacho 的评论：约 `$5k` 的实现盈亏本身信息量很小；
更有信息量的是 fill count 和每笔成交相对买入价的平均 edge。做市 edge
通常小且频繁， modest sample 就可能跨过 95% 线；同样 P&L 的方向性记录
则很少能做到。

来源：<https://news.ycombinator.com/item?id=48996331>
（主帖是 Kacho 的 Show HN：<https://news.ycombinator.com/item?id=48994970>）

### 2.3 容量和逆向选择

一个匿名 HN 做市帖描述：策略在 1 手时很好，但成交量相对市场变大后，
利润在某个点达到上限，之后逆向选择越来越重；作者还认为回测会高估，
因为真实对手会立刻对报价反应。

来源：<https://news.ycombinator.com/item?id=49851430>

这些是经验性观点，不是受控实验；但它们和我们的 2×/4× FIFO、
queue-ahead、fresh-book 审计要解决的问题一致。

## 3. 开源做市实现

### 3.1 `warproxxx/poly-maker`

README 明确警告：

> Market making on Polymarket is competitive and can lose money. This is
> a reference implementation and a research harness, not a
> guaranteed-profitable product. Test in `--paper` mode first; go live with
> small size.

策略层是 maker-only 双边报价：fair value、inventory skew、volatility/
toxicity 扩价、`QUIET/TRENDING/EVENT/REDUCE_ONLY/HALTED` 状态机、
per-market/neg-risk/event/total exposure caps、daily-loss kill switch。
它把“配对后 merge 回收 USDC”当作库存出口，而不是独立 alpha。

来源：<https://github.com/warproxxx/poly-maker>

### 3.2 merge 路径本身会失败

`poly-maker` issue #16：代码只 merge EOA 钱包，但用户的 token 在
Polymarket web/proxy 钱包里，交易因此失败；作者确认必须用 EOA 注册的
账户才能跑该 merge 路径。

这对我们是操作层提醒：**paper 的 merge 账本正确，不代表 live 的
钱包类型、签名路径、relayer/approval 路径正确。** 实盘前必须用实际
钱包做 dry-run，确认 `mergeable` 列表、持仓位置和交易路径一致。

来源：<https://github.com/warproxxx/poly-maker/issues/16>

## 4. 论文证据

- Feil & Nendel, *Optimal Market Making in Prediction Markets*,
  arXiv:2607.17991：预测市场做市要同时控制 running inventory 和
  terminal settlement risk；最优报价相对短视基准能显著改善 downside
  protection，同时保留大部分期望收益。
- *Executable Arbitrage and Market Efficiency in Prediction Markets*,
  arXiv:2608.00666：payoff-space no-arbitrage 不等于协议可执行套利；
  conversion 路径、资本锁定和库存回收决定可执行性。
- *Time-Varying Favorite-Longshot Bias in Polymarket Weather Markets*,
  arXiv:2610.13593：天气市场 longshot 高估主要在远期限，favorite 高估
  在最后 1–12 小时更强；Buy-NO 的 taker 结果不能直接当成 maker 收益。
- *Cooperative Multi-Agent Reinforcement Learning for Market Making on
  Prediction-Market Order Books*, arXiv:2610.26789：Polymarket 薄盘做市
  的 adverse selection 和库存风险很强；多个 held-out 配置都没有建立
  正的平均组合价值。
- *The Favorite-Longshot Bias in Prediction Markets*, arXiv:2609.12878：
  低价 longshot 的亏损幅度依赖合约分组方式，不能把“便宜 YES 默认
  归零”当作无害。

## 5. 天气市场特有的外部风险

- 2026-04 有公开报道称，巴黎机场附近温度传感器疑似被热风设备影响，
  并引发 Polymarket 天气盘调查。HN 讨论里也有人提醒：具体原因尚未
  被公开证实，热风枪说法可能是玩笑/伪造视频，不能当作已证实事实；
  但“结算源可被影响”这一风险类别是真实的。
  - <https://www.engadget.com/big-tech/someone-allegedly-used-a-hairdryer-to-rig-polymarket-weather-bets-155312411.html>
  - <https://news.ycombinator.com/item?id=48008326>
- 天气市场的 favorite-longshot bias 随期限变化；我们做 NO 0.80–0.95
  的 maker，不能把 taker Buy-NO 的历史结论直接搬过来，也不能假设
  临近结算的 favorite 价格一定安全。

## 6. 追加检索：pair lock 会衰减，执行原子性是独立风险

这一节是 2026-10-28 的第二次外部复核。上一节回答“目标是不是全靠
merge”；这一节回答“即使目标式 pair lock 曾经有效，它是否能被当成
长期稳定收益”。结论是：不能。外部证据同时支持“配对能降低单笔方差”
和“配对策略会被竞争、逆向选择和执行故障侵蚀”，两者并不矛盾。

### 6.1 Kacho 的 pair lock 不是稳定年金

Kacho 在复盘文章里给了同一批策略的月度拆分：

| 月份 | locked pair profit | fill rate |
|---|---:|---:|
| 2026-01 | +$2,865 | 37.4% |
| 2026-02 | +$4,158 | 15.0% |
| 2026-03 | +$1,254 | 5.0% |
| 2026-04 | +$17 | 1.0% |

配对利润在 2 月见顶，随后随成交率一起塌缩。作者的原话是：
“The edge was real. I was just too slow to keep it.” 这不是“merge
失效”，而是 maker 队列、报价新鲜度和竞争速度把 pair lock 的入口
关掉了。对一个依赖被动成交的天气做市策略，这个风险同样存在：天气
预报再准，如果报价排不到队、或者成交后补腿不来，pair lock 也不会
自动发生。

来源：<https://kacho.io/why-my-polymarket-arbitrage-bot-lost-money>

### 6.2 学术证据：套利容量有限，市场本身通常很准

- **NBA 套利容量**（arXiv:2605.00864）：75M+ 订单簿快照、173 场
  比赛；单市场可执行异常只有 7 段，中位持续 3.6 秒；组合套利 290
  段，中位收益 101 bps，但 76.9% 的机会平均只能执行 **14.8 股**，
  作者判断“risk-free extraction strictly to the retail scale”。这
  支持 pair/merge 不是可无限放大的容量策略。
- **天气市场信息效率**（arXiv:2609.23969）：用 Kalshi 七个美国城市
  五年数据构造市场隐含预报，六个城市优于最强单一公共预报 NBM；在
  首个小时末，市场预报 RMSE 约低 10%，而且市场通常领先公共预报更新。
  这说明天气市场的价格本身包含很强信息；我们不能假设“模型比市场准”
  就能稳定赚 edge，执行和选腿才是主战场。
- **最优做市**（arXiv:2607.17991）：预测市场做市必须同时控制 running
  inventory 和 terminal settlement risk；最优报价相对短视基准能改善
  downside protection，但代价是让渡一部分期望收益。
- **可执行套利**（arXiv:2608.00666）：payoff-space no-arbitrage 不
  等于协议可执行套利；conversion 路径、资本锁定和库存回收决定机会
  是否真的可吃。
- **订单簿微观结构**（arXiv:2604.24366）：Polymarket 公共订单簿
  推断的成交方向与链上 ground truth 只有约 59% 一致（面板均值
  0.615，95% CI 0.58–0.65）；做微观结构研究必须用链上 `OrderFilled`
  事件校准。这直接支持我们坚持 tape/链上对账、不能只信公共 feed 的
  做法。
- **幽灵成交/原子性缺口**（arXiv:2609.17902、arXiv:2606.16852）：
  Polymarket 是链下撮合、链上结算；订单在链下匹配后仍可能在链上
  失败。两篇论文分别统计到 1.8M 和 2.04M 笔回滚的 `matchOrders`，
  攻击者利用 Nonce Bump、Balance Drain、Allowance Revoke、Proxy Trap
  等路径让已匹配订单失效；高峰期回滚率可达 24.3%。对做市方的含义
  很直接：**看到 API 成交不等于链上成交，必须用钱包/USDC delta 或
  链上事件验证 fill，不能只信 positions/order API。**

### 6.3 开源实现和公开审计的补充

- `warproxxx/poly-maker` README 明确说做市“competitive and can lose
  money”，是 research harness，不是赚钱保证；merge 只走 EOA 路径，
  Safe/proxy 钱包的 relayer 路径尚未接通。这和 issue #16 的失败案例
  一致：**merge 账本正确，不代表钱包路径正确。**
- `linuzri/polymarket-bot` 的 2026-03 公开 live 状态是一个小型反例：
  约 `$94` 组合、all-time `+$0.18`、weather `+$8.59`。这不是统计
  证明，但说明“有天气模型 + 有真实成交”离稳定盈利还很远。
- Uruguabot 的公开审计（作者同时卖工具，存在利益冲突，但声称公开
  原始日志）报告：同一策略的 frictionless shadow A/B 为 `+11% ROI`，
  真实成交为 `−27%`；最大单笔亏损来自 bot 自动接管钱包里并非它开的
  仓位（约 `−$591/3 天`）；还遇到 positions API 滞后导致的 ghost
  fills。它给出的教训是“回测不建模滑点就是 fiction”“bot 没开的仓位
  绝不要自动接管”。这些和我们的 stale completion、fill-level parity、
  孤儿仓位隔离要求同向。

来源：

- <https://github.com/warproxxx/poly-maker>
- <https://github.com/warproxxx/poly-maker/issues/16>
- <https://github.com/linuzri/polymarket-bot>
- <https://uruguabot.com/blog/we-lost-270-building-a-polymarket-bot.html>

### 6.4 这些证据如何回答“merge 多是否更安全”

把一笔交易拆成两种状态：

- **已完成配对**：成本 `c = p_yes + p_no < 1`，merge 后锁住
  `1 - c - 费用`；在 merge 成功的前提下，这一笔的结算方向风险接近零。
- **未配对残腿**：不是“默认归零”，而是有期望值 `q - p`（YES）或
  `1 - q - p`（NO）和方差 `p(1-p)` 的二元仓位。它可能正 EV，也可能
  负 EV；关键在选腿和入场价。

因此“merge 比例上升”只说明完成配对的占比变了，不说明组合风险下降。
它可能来自三种完全不同的机制：

1. 完成率提高：残腿更少，通常是好事；
2. 放宽准入/增加尝试：pair 数量上升，但未配对库存和陈旧裸腿也上升，
   风险只是从方向性尾部换成了执行/库存尾部；
3. 陈旧补腿成交：首腿已经 merge 后旧挂单仍成交，产生计划外裸腿，
   这是纯坏风险。

外部证据正好覆盖这三种机制：Kacho 的 pair lock 被成交率衰减打断；
HN 的深度不对称说明完成率不是恒定的；幽灵成交论文说明链下成交和
链上结算之间存在原子性缺口；NBA 套利论文说明可执行容量很小。它们
共同支持一个更严格的标准：**只有同时改善 total、单位 edge、完成率、
未配对库存和最差事件损失，才算“更多 merge 更安全”。** 单看 merge
P&L 或 maxDD 会漏掉风险迁移。

### 6.5 证据边界

- 公开钱包和博客有幸存者偏差；Kacho 是体育/电竞，不是天气，只能
  迁移“maker 队列 + 逆向选择 + 残腿”的机制，不能迁移收益率。
- HN 是匿名经验，不是受控实验；只作为假设来源。
- arXiv 是预印本，未经同行评审；NBA/Kalshi 的结论也不能直接外推到
  Polymarket 天气盘。
- 目标地址的 pair lock/residual 数字来自 9 窗活动样本近似，不是完整
  钱包权益曲线；完整钱包口径仍按 README/FINDINGS 的更正，目标不是
  简单的“长期稳定盈利基准”。

## 7. 对当前策略的含义

1. **目标不是“全靠 merge”。** 目标长期结构中 pair lock 约
   `+$79.6K`，但 residual 约 `+$85.6K`、仅 YES 约 `−$137.7K`、仅 NO
   约 `+$6.0K`，总净额约 `+$33.5K`。它是“高完成率配对 + 残腿选择 −
   裸腿成本”，不是单腿默认亏所以可以忽略。这是 9 窗活动样本近似，
   不是完整钱包权益曲线。
2. **更多 merge 不是风险指标。** broad YES 变体把 merge P&L 从
   `+$41.18` 提到 `+$62.77`，maxDD 从 `$1,003.36` 降到 `$945.41`，
   但 total 从 `+$1,414.87` 降到 `+$1,386.61`；未配对 YES 从 409 股
   增到 1,272 股，同周期陈旧裸 NO 从约 3.4 股增到约 334 股。风险
   换了位置，不是消失。
3. **要学目标的是完成率和库存控制。** 目标 65 个 24h 窗口的
   NO-first/YES-first 条件完成率约 89%/92%；我们的 broad 变体反而
   增加了裸腿。下一步应优化“提高完成率、降低未配对库存、控制最差
   事件损失”，而不是提高 merged/buy。
4. **我们的主策略仍是 residual/结算主导。** low85 at-cap 3c 的
   merge 只占约 2.8%，settle 占约 97.2%；这不是目标结构的复制。它的
   优势是单位 edge 和 6/6 正窗，但样本重叠、没有 live fills，不能
   把历史正收益当成前向保证。
5. **数据完整性是策略的一部分。** Kacho 的 8 倍归因错误说明，缺失
   成交、负股数、API 分页截断和 plug 会把回测变成假结论。我们的
   `ledger_audit`/`audit_replay`/cost closure 方向正确；任何钱包级
   归因仍应补 share-conservation 检查。
6. **pair lock 本身也会衰减。** Kacho 的 fill rate 从 37.4% 降到
   1.0%，pair lock 从 2 月 `+$4,158` 降到 4 月 `+$17`；不能把历史
   merge 收入当成永久年金。我们的 72h/120h paper gate 和 live fills
   正是要验证这一点。

## 8. 当前决策（第二轮检索后）

- 主候选不变：**low85 at-cap 3c（b250_atcap3c）**。
- broad YES 只保留为风险优先研究候选，不注册 live/profile。
- 不上真钱、不上杠杆。
- 继续等 72h（`2026-10-30T15:26:42Z`）和 120h
  （`2026-11-01T15:26:42Z`）paper gate；不重启 PID 73832。
- 在 broad/目标式 pair engine 进入前向之前，先修复“首腿已合并后旧补腿
  挂单仍成交”的执行风险，并验证实际钱包的 merge 路径。

## 9. 第三轮外部检索：做市长期样本、天气效率与执行风险（2026-10-28 04:xx CST）

这一轮专门找反例：如果外部证据显示“做市/merge 长期也不稳定”，或者
“天气模型本身没有市场信息优势”，就必须降低对历史正收益的置信度。
结论是两者都足以阻止实盘，但没有推翻 low85 at-cap 3c 作为研究候选。

### 9.1 新增证据

- **Polymarket 长期交易者研究（SSRN 6443103）**：588M 笔交易、$67B
  成交量；前 1% 用户拿走 **76.5%** 利润；成功者主要用限价单提供
  流动性，失败者主要用市价单吃流动性；月度表现只有弱持续性，作者
  明确说可能是样本选择而非技能；没有证据表明内幕交易能解释最大
  赢家。含义：maker/限价结构是合理方向，但利润高度集中、持续性弱，
  六窗正收益不能证明长期技能。
- **Polymarket 做市强化学习（arXiv:2610.26789）**：在 417 个真实市场
  上训练，明确指出逆向选择、报价后果延迟、L2 数据无法识别单笔订单；
  held-out 评估中没有任何配置取得正的平均组合价值，最好的
  `D_BL_MARK_CURR` 也只有 **-4.3 ticks**，且每个配置只训练一个 seed。
  含义：连更复杂的做市模型都没有证明正 OOS，我们的回测必须靠真实
  fills 才能升级。
- **预测市场最优做市（arXiv:2607.17991）**：把二元结算风险写进
  HJB；最优报价同时控制 mark-to-market inventory 和到期结算风险，
  相对“只最大化瞬时 edge”的 myopic 基准能显著改善下行保护。含义：
  只看单位 edge 或只看 merge 都不够，必须把残腿结算风险纳入目标。
- **组合套利（arXiv:2610.23517）**：恢复 1.9M 条逻辑关系、255K+
  合约；在吃满显示深度并复用资金的理想条件下，已结算组合约每周
  **3.5%** 无风险回报（扣 spread/fees）；但作者明确指出腿在独立
  订单簿执行，存在“一腿成交、另一腿不成交”的风险，且关系发现/
  执行越贵，机会才越持久。含义：pair/merge 不是不存在，而是容量、
  延迟和执行问题；3.5%/周不是散户可复制的收益率。
- **天气市场效率（arXiv:2609.23969）**：Kalshi 七个美国城市五年
  数据中，市场隐含预报在 **6/7** 个城市优于最强单一公共预报 NBM；
  首小时结束约改善 **10% RMSE**，且市场对新的公共预报更新反应很慢。
  含义：仅凭“我们的天气模型比公共预报准”不能证明 edge；必须证明
  相对市场价、在可成交时点、扣执行成本后仍有 edge。
- **公开实现/设计观点**：`Polymarket/poly-market-maker` 自称
  experimental，不承诺盈利；`warproxxx/poly-maker` 把 merge 当库存
  出口而非独立 alpha；`OrderBookTrade/GhostGuard` 说明 API fill 可能
  对应链上 revert。另一个天气 bot 的设计文档
  （`suislanchez/.../issues/32`）提出 pre-hedged pairs、120 秒最大
  方向暴露、20–80% mid、$2K paper 起步，并声称做市奖励
  `$200–500/day`；这是未审计的设计/营销口径，只能当假设，不能当
  收益证据。
- **天气 bot 反例**：`linuzri/polymarket-bot` 在 2026-03 归档，
  公开状态约 all-time **+$0.18**、weather **+$8.59**；样本很小，但
  说明“有天气模型 + 真实成交”离稳定盈利很远。

### 9.2 对齐我们的结果

- 我们的 low85 at-cap 3c 在 clean-six 2× 为 **+$1,359.66 /
  7.063c / merge +$37.74 / maxDD $1,128.10**；OOS b22+b23 为
  **+$372.98 / 8.429c / maxDD $720.85**，4× 为 **+$292.79 /
  10.365c / maxDD $449.76**。这仍是“单位 edge 较高、容量较小、
  merge 占比很低”的结构，不是目标式 merge 策略。
- 三条 merge-heavy 分支（broad YES、YES 0.30–0.50、yes24）都在
  独立 OOS 上被否决：merge 上升、maxDD 有时下降，但 total/单位
  edge 或 residual 库存变差。外部证据与这个结果同向：**merge 比例
  不是风险指标，完成质量才是。**
- 目标长期不是“全靠 merge”：9 窗活动样本近似 pair lock 约
  **+$79.6K**、residual 约 **+$85.6K**、仅 YES 约 **−$137.7K**、
  仅 NO 约 **+$6.0K**、总净额约 **+$33.5K**；长期 6 个月的 8–10 月
  剔除每月 top1% 条件后仍为负。多单分散了单笔风险，但没有消除
  相关事件、裸腿和尾部集中风险。这是活动样本近似，不是完整钱包
  权益曲线。

### 9.3 结论

外部观点没有给出“merge 为主一定更安全”的支持；也没有证明
“edge 为主一定更差”。可复现的共识是：

1. 做市/限价提供流动性是 Polymarket 上可行的收益来源，但利润高度
   集中、持续性弱，必须看 fill-level edge 和 OOS。
2. pair/merge 能锁住已完成配对的方向风险，但会留下未配对库存、
   执行不同步、链上失败和容量风险；merge 增加可能只是风险迁移。
3. 天气市场本身信息效率较高，公共预报优势不等于市场 edge；必须
   相对市场价、在可成交时点验证。
4. 因此晋级标准不变：total、单位 edge、完成率、residual 库存、
   最差事件损失同时改善，且通过独立 OOS/前向 fills；单看 merge P&L
   或 maxDD 不够。

来源：

- <https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6443103>
- <https://news.ycombinator.com/item?id=48221877>
- <https://arxiv.org/abs/2610.26789>
- <https://arxiv.org/abs/2607.17991>
- <https://arxiv.org/abs/2610.23517>
- <https://arxiv.org/abs/2508.03474>
- <https://arxiv.org/abs/2609.23969>
- <https://github.com/Polymarket/poly-market-maker>
- <https://github.com/suislanchez/polymarket-kalshi-weather-bot/issues/32>
- <https://github.com/suislanchez/polymarket-kalshi-weather-bot/issues/19>
- <https://github.com/OrderBookTrade/GhostGuard>
- <https://github.com/linuzri/polymarket-bot>

## 10. 更新后的当前决策

- 主候选不变：**low85 at-cap 3c（b250_atcap3c）**。
- 不新增 merge-heavy 臂，不继续扫 at-cap 2c/4c/5c、broad YES、
  YES 0.30–0.50、yes24。
- 继续等 72h `2026-10-30T15:26:42Z`、120h
  `2026-11-01T15:26:42Z` paper gate；不重启 PID 73832。
- 实盘前仍要补：SDK `OpenOrder.condition_id` 核实、钱包级 share
  conservation、计划外裸腿归因、真实钱包 merge dry-run。
- 当前仍 **NO-GO，不上真钱、不上杠杆**。
