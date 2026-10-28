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
  **+$381.33 / 8.463c / maxDD $737.97**，4× 为 **+$303.68 /
  10.536c / maxDD $463.16**。这仍是“单位 edge 较高、容量较小、
  merge 占比很低”的结构，不是目标式 merge 策略。
- 三条 merge-heavy 分支（broad YES、YES 0.30–0.50、yes24）的
  cycle 重跑已完成：yes24 OOS 2× 只多 +$1.56、4× -$11.12；
  YES 0.30–0.50 clean-six 2×/4× -$58.40/-$37.91、OOS
  -$47.85/-$14.80。merge 上升、maxDD 有时下降，但 total 和单位
  edge 变差。外部证据仍同向：**merge 比例不是风险指标，完成质量
  才是。**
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

## 11. 第四轮：天气实盘复盘与“多单=低风险”的反驳（2026-10-28）

这一节专门回答用户提出的直觉：**“目标地址有非常多单，单腿归零的
概率会相乘，所以风险不大；merge 多应该比 edge 多更安全。”**
新增材料里既有天气市场的公开负结果，也有做市者的实盘复盘。结论是：
**多单可以降低“全部归零”的概率，但不能把负期望变成正期望；merge
只是把风险从方向性残腿转移到完成率、执行和库存，不能单独当作
低风险证据。**

### 11.1 天气市场的公开实战结果

#### A. `jattree/weather-edge`：市场比公共天气模型更准

这是一个公开的 Polymarket 日最高温 bot 复盘，作者在修完数据、站点、
结算源和费用问题后，仍然选择退役：

- 实盘 proving run：**$210 → $51.61（−75.4%）**；
- 697 个事件、收盘前 36 小时评分：模型 log-loss **1.59**，
  Jev **1.95**，市场 **1.31**；市场在胜出桶上的概率 **32.8%**，
  模型 **25.7%**；
- 最优模型/市场混合权重是 **100% 市场、0% 模型**；
- 按市场价 + 1¢ 半价差 + taker fee 模拟 1,905 笔，单笔
  **−13.9% ± 5.3%**；
- 作者的关键教训：**“预测准确”不等于“市场 edge”**；回测不建模
  fees/spread/fill 就是 fiction；结算站点、舍入和本地日必须逐项
  对齐。

限制：只有 2026-08-25 至 09-25 一个月、晚夏样本，模型是简单的
Normal + 偏差修正；不能外推成“所有天气策略都无效”。但它直接证明：
**用同一批公共天气数据，市场通常已经把信息定价得比模型好。**

来源：

- <https://github.com/jattree/weather-edge>
- <https://github.com/jattree/weather-edge/blob/main/docs/FINDINGS_2026-09.md>

#### B. `Shin00b1/london-weather-bot`：小资金做市被逆向选择吃掉

这是伦敦日最高/最低温市场的完整研究复盘。作者最后只保留一个
“dawn-lock”边缘：最低温在 06:00 UTC 前已经由 METAR 决定，而市场
还没完全重定价；这不是预测天气，而是买“已经发生、市场还没反应”的
结果。其余方向大多被关闭：

- 日最高温的镜像策略：**115 天 point-in-time 扫描后关闭**，所有
  假设都已被市场定价；扣费后是负和；
- 小资金做市：**$50–100/天规模下，maker reward 太小，方向性做市
  被 adverse selection 吃掉**；作者明确写“at our scale, we are
  takers”；
- 资本充足的 maker 大约 **$0.29/天/市场** 的 spread capture，但
  这需要规模、基础设施和持续在线；
- 唯一边缘也在衰减：4 月 7 笔、8 月 1 笔、9 月 1 笔；可买价格从
  ~0.53 的错价走向 0.90+ 的“已重定价”；
- 作者把 maker 的 first days 记为 **−$96、−$136**，并把
  “min-side market making”标为 **CLOSED: adverse selection**。

限制：伦敦、单城市、样本小，很多结果是 paper/forward；但它的方向
和我们的回测一致：**小资金做市的瓶颈不是“有没有报价”，而是成交
后的逆向选择、补腿和容量。**

来源：

- <https://github.com/Shin00b1/london-weather-bot>
- <https://github.com/Shin00b1/london-weather-bot/blob/main/RECAP.md>

#### C. Kacho 的天气/加密做市试验：两周约 −$280

Kacho 在公开钱包 `@w34th3r` 上同时测试 crypto up/down 和天气做市，
公开写到自己两周约 **−$280**、其中一天 **−$80**；他同时说明：

- 作为 taker，利润被 fees 吃掉；
- 作为 maker，仍然没有做出正利润；
- 他认为更容易的方向是“能 farm rewards 的市场”，而不是纯天气
  方向预测。

这不是纯天气、也不是统计证明，但它是“有真实成交、有公开钱包、
天气做市仍然没跑通”的反例，和 `jattree` 的负结果同向。

来源：

- <https://kacho.io/everything-and-nothing>
- <https://www.reddit.com/r/PredictionsMarkets/comments/1va6usk/two_months_running_polymarket_bots_in_public_the/>

#### D. 5 分钟加密市场研究：whale 赚的是 supply side，不是预测

一位做市研究者在 1.7M 根 K 线、4,600 个已结算窗口上测试了
arbitrage、momentum、directional、maker/taker 等策略，公开结论是：

- 订单簿“非常校准”，方向性信号在扣费后基本没有可成交 edge；
- leaderboard 上的大钱包主要赚 **spread + maker rebates +
  split/merge + scale**，不是预测；
- merge 窗口会被 bot 在毫秒级抢走；未配对腿（orphan）是结构性
  成本，不能靠“单腿默认归零”忽略；
- 小资金做同样的 supply-side 生意，spread 收入覆盖不了时间和
  基础设施，且 reward 计划偏向规模和 uptime。

注意：作者在文末推广自己的交易终端，文章也有 AI 生成/营销成分；
因此只把它当作**机制观察**，不把它当作收益证明。它的价值在于
和 Kacho、HN 的实盘反馈互相印证：**merge 是库存出口，不是独立
alpha。**

来源：

- <https://www.reddit.com/r/PredictionsMarkets/comments/1uoqskg/how_efficient_are_polymarkets_5min_crypto_markets/>
- <https://www.reddit.com/r/Polymarket/comments/1un85mg/i_spent_7_months_testing_every_strategy_on/>

## 12. 第五轮：独立天气回测、44 天做市实盘与延迟实验（2026-10-28）

这一轮补三类此前没有直接引用的公开证据：独立天气模型/市场对比、
天气做市的真实成交账本，以及一个声称有 intraday edge 的天气工具。
它们的共同价值不是给出一个可直接复制的收益率，而是校准我们对
“模型 edge”“maker 利润”和“补腿延迟”的预期。

### 12.1 `Bensidebotham/weather-vs-market`：市场在每个 lead 都更准

这是一个预注册、只读的天气市场研究，不是交易 bot。它把 Kalshi /
Polymarket 的日最高温 bucket 与偏差修正后的 GFS+ECMWF 模型在同一
时点比较，使用 2025-07 至 2026-09 的 OOS 数据、按 city-day 配对
bootstrap：

| venue | lead | city-days | model Brier | market Brier | model − market [95% CI] |
|---|---|---:|---:|---:|---:|
| Kalshi | D-1 12:00 | 1,756 | 0.854 | 0.667 | +0.186 [+0.172, +0.200] |
| Kalshi | D 08:00 | 1,781 | 0.808 | 0.565 | +0.243 [+0.224, +0.260] |
| Polymarket | D-1 12:00 | 1,283 | 0.778 | 0.649 | +0.129 [+0.114, +0.143] |
| Polymarket | D 08:00 | 1,306 | 0.743 | 0.563 | +0.180 [+0.162, +0.199] |

它的第二个预注册检验把市场概率和模型概率做幂池化，训练集只给模型
约 1/4 权重；OOS 中模型没有增加信息，Polymarket 的 blend 反而比市场
差 **+0.011 / +0.010 Brier**。作者也明确说明：模型故意只使用 lead
时点已经发布的旧预报，所以这不是“最好的天气模型”对市场的测试；
但它足以证明**公共天气模型在常规 lead 上通常没有市场没有的信息**。

这和我们自己的 `jattree/weather-edge`、`Shin00b1/london-weather-bot`
证据同向：天气模型更准不等于可成交 edge；真正需要证明的是“在订单
簿上、扣掉 spread/fee、在可成交时点”相对市场的优势。

来源：

- <https://github.com/Bensidebotham/weather-vs-market>
- <https://github.com/Bensidebotham/weather-vs-market/blob/main/docs/RESULTS.md>
- <https://github.com/Bensidebotham/weather-vs-market/blob/main/docs/FINDINGS.md>

### 12.2 `Tanuj-07/polymarket-market-making`：44 天实盘，交易本身几乎不赚钱

这是一个公开结果的 Polymarket US 天气做市实盘，交易 2026-09-05 至
2026-10-18，共 44 天，使用 Kalshi 同一 bucket 的中价作为 fair value，
98% 成交是 maker。最终数字：

- 平均占用资本约 **$33.80**，总回报 **+203.1% / +$68.64**；
- 但拆开是：交易 **+$4.75**、maker rebate **+$52.53**、流动性奖励
  **+$11.36**；
- 23,628 fills / 37,931 contracts；交易为正的天数只有 **23/44
  (52.3%)**；
- 最后 7 天 **−1.0%/天**，最后完整版本 v1.12.2 为 **−8.0%/天**；
- 最差回撤 **−$10.62 / −20.7%**；作者说多数亏损来自被更快知道
  信息的交易者 pick off；
- 2026-09-23 Polymarket 把天气市场每日奖励池从 **$750 降到 $185**；
  2026-10-19 小额 maker rebate 也结束；作者在 10-18 停止 bot。

这条证据很重要，因为它把“做市毛利”和“rebate/reward”分开记账。
**在一个真实运行 44 天、98% maker、使用外部 fair value 的天气 bot
上，spread 交易本身只有 +$4.75；总回报几乎全部来自平台补贴。** 我们
的回测没有把 rebate/reward 当成收益，因此我们的 7c 级别 edge 必须
独立成立；如果未来实盘没有补贴，不能用“目标地址长期盈利”来替代
自身 edge 的验证。

限制：只有 44 天、$60 上限、没有代码/逐笔订单数据；收益率不能外推
到更大资金，也不能证明同一 fair value 在别的城市有效。

来源：

- <https://github.com/Tanuj-07/polymarket-market-making>

### 12.3 `jampongsathorn/wxedge`：intraday 假设很强，但作者自己标了执行缺口

这个仓库研究 Polymarket 日最高温，声称在 50 个城市、85 天、4,142 个
market-day 上，日最高温几乎都在当地 13:00–17:00 发生，15:00 后
“最高值基本锁定”，因此可以用“已观测 max + 历史剩余升温分布”做
intraday 概率，而不是只靠日预报。它的策略文档给出的建议是：

- 只在当地 15:00–17:00 交易；
- 只买 ask 0.02–0.25 的 bin；
- 模型 p≥0.90（或宽口径 p≥0.35）；
- 持有到结算，默认不 take-profit；可接受 −25% stop；
- 用 IEM METAR 而不是 NWS 5-min 作为观测源；
- 不要按历史城市收益选城市：作者自己报告 train 80.2% → test 43.5%
  的过拟合；
- “紧邻热门 bin”规则在 16:00–17:00 的 ROI 为 **−46% / −76%**。

但作者在 README 和策略文档里同时明确写了三个关键限制：回测用的是
**last-trade 小时价格，不是实时 ask/size**；没有扣 fee/spread；只有
一个季节、85 天，且 forward test 还没跑完。其 `data/forward_stats.json`
只有 n=24，不能当成已验证的 forward 收益。因此这份材料只能作为
**“盘中已发生信息可能比日预报更有价值”的假设来源**，不能作为我们
当前 NO carry 策略的收益证明，也不能据此放宽成交/结算门禁。

来源：

- <https://github.com/jampongsathorn/wxedge>
- <https://github.com/jampongsathorn/wxedge/blob/main/STRATEGY.md>
- <https://github.com/jampongsathorn/wxedge/blob/main/reports/strategy_full.md>

### 12.4 `martinjmz97/prediction-markets-research`：加宽 spread 不能救负期望

这是一个公开的预测市场做市研究（主要是体育，不是天气），作者在
182 个 round-trip 上记录到：

- 总 realized PnL **−$172.55**，win rate **29.1%**；
- 负 PnL 的 **90.5%** 集中在 `forced_flatten`（被动腿不平、最后
  被迫平仓）；
- 把 half-spread 从 1c 加宽到更大，PnL 没有变成正；作者报告加宽
  spread 本身“in no point in the tested range”建立正 edge；
- 项目最后暂停，而不是继续调参。

它不是天气市场证据，和我们的城市/期限/合约结构不同；但它精确展示
了“配对腿不平 → 被迫平仓 → 亏损集中”的执行机制。这支持我们把
完成率、残腿库存、最差事件损失和 forced flatten 归因放在 merge
比例之前。

来源：

- <https://github.com/martinjmz97/prediction-markets-research>
- <https://github.com/martinjmz97/prediction-markets-research/blob/main/POLYMARKET_MM.md>

### 12.5 HN 双面套利复盘：风险是 execution imbalance

HN 上 `Risk Management and Hedging in a Polymarket Dual-Side Arbitrage
Bot` 的作者把双面套利的第一风险定义为 **execution imbalance**：一边
成交、另一边不成交，时间到后未配对腿变成全额方向风险。作者给出的
控制手段包括未配对库存上限、按时间强制补腿、渐进对冲、流动性感知、
临近结算紧急平仓和订单升级。这些是经验性建议，不是受控实验；但它
和上面的 44 天实盘、Kacho 的 pair lock 衰减、我们的 stale completion
问题是同一个机制。

来源：

- <https://news.ycombinator.com/item?id=47416315>

### 12.6 这一轮对我们问题的回答

1. **市场通常已经吸收了公共天气模型的信息。** 独立 OOS 天气回测中，
   Polymarket 在 1,283–1,306 个 city-day 上每个 lead 都优于模型；
   模型加入市场概率后没有增量信息。我们不能把“模型 p_yes 更准”当作
   edge，必须用可成交报价和实际 fill 证明。
2. **做市的 spread 本身很薄，补贴可能占大头。** 44 天天气实盘里交易
   只有 +$4.75，rebate/reward 才是 +$63.89；补贴被削减后作者停止。
   我们的回测没有把补贴算入，这是保守的；但实盘也不能依赖补贴。
3. **目标地址的 6–12h 延迟不是可复制的定时器。** 我们的 3h/6h
   `pair_complete_min_hold_hours` 实验在 corrected cycle 口径下
   clean-six 3h **−$44.53**、6h **−$136.51**；OOS 两者都约
   −$42～−43；4x 下 3h clean-six **−$48.35**、OOS **−$52.19**。
   目标的高延迟盈利来自其完成质量、选腿和 queue，不是“等 6 小时”
   本身。
4. **merge 比例仍不是风险指标。** 目标 `pc<=1` 为正、`pc>1` 为负，
   而我们的 at-cap 已经强制 pair cost <= 1−3c；继续提高 merge/buy
   或放宽补腿 edge 没有通过 OOS。真正要监控的是 residual、最差事件
   损失、forced flatten、completion 和单位 edge。

**结论不变：主候选仍是 low85 at-cap 3c（`b250_atcap3c`）；不新增
merge-heavy 臂、不加补腿延迟、不上真钱、不上杠杆。** 当前只等
72h/120h paper gate 和实盘前的钱包级执行审计。

### 12.7 2026-10-28 追加网络检索：结算源操纵与强制平仓

这轮补查没有找到“天气做市稳定盈利”的新证据，但找到两个必须纳入
风险清单的公开材料：

1. **天气结算源本身可能被操纵。** 2026-04 的公开报道称，巴黎机场
   附近的温度传感器疑似被人为加热，影响了 Polymarket 天气合约；
   HN 讨论和多家媒体报道使用了“hairdryer”说法，法国方面有调查。
   这是**指控/调查中的事件，不是已判决事实**，但对策略的含义很直接：
   天气市场不是只承担预报误差，还承担物理站点、结算源和监管风险。
   选择市场时应避开站点不透明、流动性过薄、容易被单点影响的城市/
   合约；不能把“历史结算稳定”当作永久保证。
2. **天气做市开源实现把残腿强制平仓当默认出口。**
   `janneschoen/market-making-pm` 是一个天气市场双边做市实现：
   inventory-skewed quotes、post-only、每轮先撤单再报价；未配对
   库存用 FOK 市价单强制拉平，README 明确说 merge 尚未实现，也没有
   公开 PnL/成交样本。它支持我们的判断：**真正的风险不是“有没有
   merge”，而是残腿能否低成本退出；强制平仓会把 spread 利润变成
   滑点和逆向选择损失。**

来源：

- <https://news.ycombinator.com/item?id=47878208>
- <https://www.telegraph.co.uk/business/2026/04/23/hairdryer-used-trick-weather-sensor-34000-polymarket-bet/>
- <https://www.engadget.com/big-tech/someone-allegedly-used-a-hairdryer-to-rig-polymarket-weather-bets-155312411.html>
- <https://github.com/janneschoen/market-making-pm>

这两条都不改变当前回测结论，但强化了“先小资金、先 forward、先
结算源/执行审计”的门槛。

#### E. 成功 bot 的公开拆解：先积累一侧，再平衡

`r/PolymarketTrading` 的一个长帖拆解了 gabagool22 一类成功 bot：

- “同时买 YES+NO 的纯套利”只对一半时间成立；另一半只有一腿成交，
  剩下的是方向性暴露；
- 成功 bot 更像“先用 maker 单积累一侧，再在合适价格补另一侧”，
  并控制平均配对成本 <$1；
- merge 被用来快速回收资本，但**只在已经持有两腿时可用**；一旦
  变成单腿，merge 帮不上忙；
- 小资金最难的不是看到价差，而是保证补腿能成交、且不被逆向选择。

来源：

- <https://www.reddit.com/r/PolymarketTrading/comments/1qcopmw/trying_to_understand_the_strategy_succesful_bots/>

#### F. 公开钱包的“仓位虚高”警告

一位跟踪高频 arb/merge bot 的 Reddit 用户提醒：一些 bot 页面显示
**€100K+ 仓位，真实可能只有 €10K**；高频 conversion/merge 会让
UI 的仓位和 P&L 曲线失真。他的规则是：

- 只看链上现金/仓位，不看 UI 曲线；
- 所有 KPI/PnL 必须从链上重算。

这和我们坚持的 share conservation、USDC delta、chain fill 验证
完全一致；也说明“目标地址看起来一直赚”不能直接拿 UI 数字当证据。

来源：

- <https://www.reddit.com/r/PredictionsMarkets/comments/1vyp4rf/comment/p5yn8mr/>

### 11.2 为什么“多单相乘”不能证明低风险

把一笔未配对腿看成一个二元仓位：买入价 `p`，结算价值 `1` 的概率
为 `q`。它的期望 P&L 是 `q - p`，方差是 `p(1-p)`。如果同时有
`N` 笔**独立同分布**的腿：

- 期望损失/收益是 `N × (q - p)`，**线性相加**；
- 全部归零的概率是 `q^N`（若 `q` 是归零概率），确实会变小；
- 但“全部归零”不是唯一风险；更常见的是**组合整体亏损**，其概率
  取决于每笔的期望和相关性，而不是 `q^N`；
- 如果每笔期望为负，`N` 越大，总期望亏得越多；多单只是把“一次
  大亏”变成“很多次小亏”，不是消除亏损。

天气残腿还不满足独立性：同一城市同一天的相邻温度桶互斥，不同
城市受同一轮天气系统影响，模型误差也会跨城市相关。因此不能把
每笔残腿当成独立伯努利试验来乘概率。

目标地址自己的数据也说明了这一点：

- 长期 23,465 个双边条件：总 P&L **+$165.2K**，其中 pair lock
  **+$79.6K**、residual **+$85.6K**；但仅 YES 条件 **−$137.7K**、
  仅 NO **+$6.0K**，总净额只有 **+$33.5K**；
- clean-six 的 pair lock 六个窗口全正，但 total 只有 **4/6** 正；
- 8–10 月剔除每月 top1% 条件后，整体净额分别约
  **−$5.7K / −$10.2K / −$10.8K**；
- 9 窗活动样本里，merge 比例约 **15.8%–25.9%**，pair lock 在
  有 merge 的窗口全为正，但 total 仍有多个负窗（10-01、10-19、
  10-21 等）。**merge 为正 ≠ 组合为正。**

换句话说，目标不是“靠 merge 把风险乘没”，而是：

> 高完成率配对 + 残腿选桶/尾部收益 − 裸腿成本

它的长期净额只有约 **1.47%** 的毛买入额（0.55¢/股），而且对
top1% 条件敏感。这是“薄利、分散、带尾部”的生意，不是无风险套利。

### 11.3 我们的回测怎么回答“要不要多加 merge”

我们不是没有试过：

- 目标式 pair engine（size20、pair cap 0.98、2c 补腿、allow-single-
  leg、pair-at-cap）：clean-six **+$31.94 / 0.153c**，仅 **3/6** 正；
  pair lock **+$128.83**、residual **−$96.88**、merge/buy **13.4%**；
- b15 把 pair cap 放宽到 0.99、补腿放到 1c：merge/buy 从 **13.0%**
  升到 **17.0%**，但 total 从 **$193.91** 降到 **$185.42**；
- YES floor 0.05：merge 更少、total 更低（**$185.43**）；
- broad YES / YES 0.30–0.50 / yes24 三条 merge-heavy 分支：merge
  上升、maxDD 有时下降，但 total、单位 edge 或 residual 库存变差，
  均被独立 OOS 否决。

这说明：**merge 比例不是风险指标，完成质量和残腿选择才是。**
强行提高 merge 可能只是把风险从“方向性残腿”迁移到“补腿价格、
未配对库存、陈旧 quote、链上 merge 失败和资本锁定”。

主候选 **low85 at-cap 3c（b250_atcap3c）** 的结构相反：clean-six
**+$1,359.66 / 7.063c**，其中 merge 只有 **+$37.74（2.78%）**，
residual 结算 **+$1,321.92**；OOS b22+b23 **+$381.33 / 8.463c**，
4× **+$303.68 / 10.536c**。它确实更依赖 residual edge，但单位 edge
和 OOS 都更好。风险不在于“edge 高”本身，而在于：

1. residual edge 是否在未参与选参的窗口继续成立；
2. 真实 fills 是否和 2× FIFO 回放一致；
3. 补腿失败、陈旧 quote、merge 后旧单成交是否被正确隔离；
4. 最差事件损失和相关性是否在可接受范围。

因此当前决策不变：**保留 low85 at-cap 3c，不为了 merge 比例强行
降 edge；不新增 merge-heavy 臂。** 如果以后要试 hybrid，必须在
未参与选参的 OOS 上同时改善 total、单位 edge、完成率、residual
库存和最差事件损失，单看 merge P&L 或 maxDD 不晋级。

### 11.4 本轮新增来源

- <https://github.com/jattree/weather-edge>
- <https://github.com/jattree/weather-edge/blob/main/docs/FINDINGS_2026-09.md>
- <https://github.com/Shin00b1/london-weather-bot>
- <https://github.com/Shin00b1/london-weather-bot/blob/main/RECAP.md>
- <https://kacho.io/everything-and-nothing>
- <https://www.reddit.com/r/PredictionsMarkets/comments/1va6usk/two_months_running_polymarket_bots_in_public_the/>
- <https://www.reddit.com/r/PredictionsMarkets/comments/1uoqskg/how_efficient_are_polymarkets_5min_crypto_markets/>
- <https://www.reddit.com/r/Polymarket/comments/1un85mg/i_spent_7_months_testing_every_strategy_on/>
- <https://www.reddit.com/r/PolymarketTrading/comments/1qcopmw/trying_to_understand_the_strategy_succesful_bots/>
- <https://www.reddit.com/r/PredictionsMarkets/comments/1vyp4rf/comment/p5yn8mr/>

## 13. 第六轮：公开负结果、天气价格效率与“高胜率陷阱”（2026-10-28）

这一轮是按“网络上别人怎么看”做的补充检索。重点不是再找一个成功案例，
而是找独立反例和可复现数字，回答三个问题：

1. 天气市场是否真的能被公共模型或做市稳定打败；
2. “merge 多 / 胜率高”是否等于低风险；
3. 公开天气 bot 的收益有多少是记账或 paper 假象。

### 13.1 Shelfware Labs：12 个策略、28,900 个市场、0 个可复制 edge

`shelfwarelabs.com` 是一个专门记录预测市场负结果的公开研究站。作者称
自己建了 scanner、paper ledger 和链上取证库，系统测试了结构套利、
sharp book 参考价、复制 leaderboard、做市、天气和跨所价差。站点首页
给出的汇总是：

- 分析 12 个策略、扫描 28,900 个市场；
- 找到 293 个“套利”，按真实费用、深度和资金占用复核后为 **0**；
- 天气五模型回测的 Brier 为 **0.13**，市场为 **0.09**（越低越好）；
- 尝试天气做市时撞上作者称为 **“37¢ wall”** 的 settlement-variance
  floor，而不是靠继续加宽 spread 解决；
- 作者曾找到一个天气 edge，但后来发现它主要来自 7 月破纪录热穹顶，
  也就是 regime-specific，而不是可长期重复的模型优势。

这些文章是匿名博客、不是同行评审；而且天气专题本身在站点上处于
“shelved”状态，能读到的是首页摘要而不是完整实验。因此它不能当作
统计证明，只能作为独立负结果，和 `jattree`、`Shin00b1`、Kacho 的
实盘复盘互相印证：**天气模型更准、或者做市报价更宽，都不自动等于
可成交的长期收益。**

来源：

- <https://shelfwarelabs.com/>
- <https://shelfwarelabs.com/articles/welcome-to-shelfware-labs.html>

### 13.2 arXiv:2610.13593：favorite 在临近结算时被高估，longshot 在远期限被高估

这篇 2026-10 的论文直接研究 Polymarket 日最高温市场，使用 2025-12-05
至 2026-07-31、10 个城市、2,189 个事件、21,697 个 bucket、854 万笔
taker 成交。训练/验证/测试按时间切分，测试集是 2026-07 的 310 个事件。

主要结果：

- **longshot**（YES 0–0.10）的高估主要在 30–48 小时；到临近结算时
  反而接近校准，甚至略低估；
- **favorite**（YES 0.75–0.95）的高估集中在最后 1–12 小时；6 小时处
  的事件加权偏差约 **−10¢**，比 48 小时 longshot 偏差大约一个数量级；
- 7 月 Buy-NO 诊断（每笔 $10 notional，使用 taker 均价）：

| 规则 | 窗口 | 笔数 | NO 胜率 | 扣费前 ROI | 扣费后 ROI |
|---|---|---:|---:|---:|---:|
| favorite YES 0.75–0.95 | 1–12h | 184 | 20.7% | +54.96% | +50.71% |
| longshot YES 0–0.10 | 30–48h | 11,924 | 97.8% | −0.13% | −0.23% |

favorite 规则扣费后单笔约 **+$5.07**，但 95% CI 很宽（每 $1 notional
约 `[+1.76, +102.98]` 美分）；longshot 规则虽然胜率 97.8%，扣费后仍是
负的，CI 跨零。作者明确写了三个限制：只测了一个月、只做 taker 均价、
**没有订单簿深度、bid-ask spread 和滑点**，所以这不是可执行收益证明。

对我们的含义：

- 这篇论文支持“高胜率 ≠ 赚钱”：97.8% 胜率的 longshot Buy-NO 仍然
  扣费后为负；
- 它指出的可研究方向是“临近结算的 favorite YES 被高估”，对应的是
  **买便宜的 NO（0.05–0.25）**，不是我们现在做的 **NO 0.80–0.95**；
- 因此它不能直接给 low85 背书，也不能据此把当前候选改成 taker
  Buy-NO。若以后要试，必须作为独立、预注册的 arm，用真实 depth/
  spread/slippage 和未参与选参的 OOS 验证；当前 gate 前不新增。

来源：

- <https://arxiv.org/abs/2610.13593>

### 13.3 公开天气 bot：edge 会衰减，paper 账本会虚增

#### A. `BallesJr/polymarket-weather-edge`：干净样本先正后负

这是一个只做 paper 的 Polymarket 日最高温 bot，作者在 2026-08-12 的
README 里公开了 clean-regime 结果：

- 2026-06-10 至 07-10：527 笔，胜率比盈亏平衡高 **+2.7pp**，
  实现 **+$157**；
- 2026-07-10 至 08-12：847 笔，胜率比盈亏平衡低 **−2.4pp**，
  实现 **−$592**，t = −2.79；
- 组合从 $10,000 降到 $8,696，总 PnL **−$1,196**；
- 作者把原因指向 Gaussian 模型对热浪尾部的低估，并记录了一个 RF
  特征镜像 bug，导致线上模型退化成纯价格带规则。

这不是实盘，也不能证明所有天气模型都无效；但它说明“修完数据后
看起来有 edge”仍可能在下一个 regime 失效，和我们的 OOS/4× 压力
测试要解决的问题一致。

来源：

- <https://github.com/BallesJr/polymarket-weather-edge>

#### B. 小资金天气实盘：paper 和 live 是两套游戏

Reddit `r/PolymarketProtestClub` 一位运行了不到两周的小资金天气 bot
作者总结：paper 好看，live 会被 thin liquidity、stale price、slippage、
partial fill 和重复坏 setup 吃掉；截图胜率 19%，把 Miami 的一簇坏单
拆开后约 37%；最有用的失败不是“策略全错”，而是“同一个 failure mode
重复出现”。这和我们在实盘前坚持 fill-level audit、stale quote 隔离、
按城市/事件归因是同一件事。

来源：

- <https://www.reddit.com/r/PolymarketProtestClub/comments/1srhbgi/my_lessons_from_building_a_small_live_polymarket/>

#### C. “$300 → $101K” 的天气 bot：评论指出 paper 记账会凭空造股

一个高热度帖子声称某个天气 bot 把 $300 做到 $101K。评论区有人复核
其开源仓库后指出：paper trade 的记账存在舍入 bug，每笔会“凭空”多出
一点 shares，作者自己承认 49 笔后余额会变成应有的约 **2.5 倍**；该
仓库后来已不可访问，无法独立复现。这个案例不能证明该 bot 一定亏钱，
但它精确说明：**没有 share conservation 的 paper PnL 可以非常漂亮，
同时完全不可用。**

来源：

- <https://www.reddit.com/r/PredictionTrading/comments/1sgs4qy/bot_turned_300_101k_in_2_months_on_polymarket/>

#### D. 公开 repo 的整体评价：多数是教材，不是可部署 edge

`r/PredictionMarkets` 的 “Which GitHub prediction market strategies are
actually worth taking seriously?” 讨论里，几位实盘者的共识是：

- 公开 repo 更适合当教材；真正的工作是 market-specific rules、数据
  清洗、暂停条件、sizing 和 fill 验证；
- 回测如果按 mid 成交，就不是在测策略，而是在测一个更友好的市场；
- 有人报告自己有盈利 bot，但约 **$20/day**，而且 scaling 很难，
  需要大量市场特定配置；
- 天气被反复提到是“数据质量 + 本地预报”问题，不是简单预测问题；
  也有人直接说 weather 里 insider 很强。

来源：

- <https://www.reddit.com/r/PredictionMarkets/comments/1uyu0zm/which_github_prediction_market_strategies_are/>
- <https://www.reddit.com/r/PredictionMarkets/comments/1uvya0q/i_tried_to_beat_kalshi_heres_what_failed/>

#### E. 目标地址的公开宣传：UI PnL 不能代替链上 PnL

Reddit 上有一个推广帖声称目标钱包（`0x496f...`）在 120 天里做了
17,332 笔预测、平均 **$209/day**，并把“自动化天气 bot”作为卖点。
评论区有人要求看 realized vs open PnL、最大回撤、成交时间戳和
quote 时可成交的深度；帖子没有给出这些审计数据。这个数字本身不能
作为目标地址长期盈利的证据，更不能证明我们的策略可以复制它。

我们自己的链上分解（23,465 个 paired、pair lock +$79.6K、residual
+$85.6K、yes_only −$137.7K、总净额约 +$33.5K）比 UI/推广口径更
接近可归因结果；即便如此，它仍是对活动窗口的近似，不是完整权益
曲线。结论不变：**看 fill、share conservation 和现金 delta，不看
截图曲线。**

来源：

- <https://www.reddit.com/r/Polymarket/comments/1w2mx0d/found_a_polymarket_bot_making_209day_from_weather/>

### 13.4 这些外部观点如何回答“merge 多是否更安全”

没有一条独立证据支持“merge 比例高 = 风险低”。相反，证据一致指向：

1. **merge 是库存出口，不是独立 alpha。** 它只在已经持有两腿时可用；
   单腿时 merge 帮不上忙。真正决定结果的是首腿选择、补腿质量、
   配对成本、残腿库存和最差事件损失。
2. **做市 spread 很薄，补贴可能占大头。** 44 天天气做市实盘里交易
   本身只有 **+$4.75**，rebate/reward 才是 **+$63.89**；Kacho 的
   天气/加密做市试验两周约 **−$280**，天气做市没有跑正；Shelfware
   的天气做市撞上 **37¢ wall**。
3. **高胜率可以亏钱。** 上面 longshot Buy-NO 胜率 97.8%，扣费后仍是
   −0.23%；目标地址的 pair lock 也有多个负窗口。胜率、merge P&L、
   UI 曲线都不能单独作为风险指标。
4. **目标地址的长期净额是薄的。** 我们自己的链上分解是 23,465 个
   paired、pair lock +$79.6K、residual +$85.6K，但 yes_only −$137.7K、
   no_only +$6.0K，总净额约 +$33.5K；这不是“靠 merge 把风险乘没”，
   而是“高完成率 + 选腿 + 尾部收益 − 裸腿成本”。
5. **我们的 at-cap 3c 已经强制 pair cost ≤ 1−3c。** 继续通过放宽
   cap、提高 merge fraction 或加补腿延迟来增加 merge，在 corrected
   cycle 口径下没有改善 OOS；clean-six 的 cap-fraction 小改善也跨零，
   不构成晋级证据。

因此“edge 高所以危险、merge 高所以安全”这个二分法是错的。正确的
风险分解是：

> 单位 edge × 可成交容量 − 补腿/滑点/费用 − 残腿尾部损失 − 相关性

merge 只是把已完成配对的方向风险换成 pair cost 和链上执行风险，
并不会消除未配对库存。

### 13.5 本轮结论与当前动作

外部观点没有推翻、反而强化了当前判断：

1. 天气市场本身很有效；公共天气模型、五模型 ensemble、普通做市
   都不能仅凭“模型更准”或“spread 更宽”证明长期 edge。
2. 目标地址的优势主要来自高完成率、首腿/残腿选择和 pair cost 控制，
   不是单纯的 merge 比例；目标长期净额也很薄，且对 top1% 条件敏感。
3. 公开天气 bot 的“高收益”经常混有 paper 记账 bug、未实现 PnL、
   rebate/reward 或单次幸运尾部；必须用链上/逐笔 fill、share
   conservation 和 OOS 复核。
4. 当前主候选仍是 **low85 at-cap 3c（`b250_atcap3c`）**；不新增
   merge-heavy 臂、不加补腿延迟、不上真钱、不上杠杆。
5. 继续等 72h / 120h paper gate；gate 通过后若要继续研究，优先做
   “首腿/残腿选择”而不是继续扫补腿价。`arXiv:2610.13593` 的 late
   favorite NO 只能作为独立待验证假设，不能在当前 gate 前改主策略。

### 13.6 本轮新增来源

- <https://shelfwarelabs.com/>
- <https://arxiv.org/abs/2610.13593>
- <https://arxiv.org/abs/2609.23969>
- <https://github.com/BallesJr/polymarket-weather-edge>
- <https://www.reddit.com/r/PolymarketProtestClub/comments/1srhbgi/my_lessons_from_building_a_small_live_polymarket/>
- <https://www.reddit.com/r/PredictionTrading/comments/1sgs4qy/bot_turned_300_101k_in_2_months_on_polymarket/>
- <https://www.reddit.com/r/PredictionMarkets/comments/1uyu0zm/which_github_prediction_market_strategies_are/>
- <https://www.reddit.com/r/PredictionMarkets/comments/1uvya0q/i_tried_to_beat_kalshi_heres_what_failed/>

## 14. 第七轮：执行原子性、转换利润衰减与天气结算争议（2026-10-28）

这一轮只补前面没有覆盖的三类证据：纯配对/组合套利的真实容量、
conversion/merge 的利润是否可持续、以及天气结算是否真的可以按
“每单独立归零”来相乘。结论先说：**没有一条外部证据支持“merge
比例越高越安全”；相反，merge 只是库存出口，真正的风险在首腿选择、
补腿质量、链上最终性和同一天气事件的相关性。**

### 14.1 纯配对/组合套利的容量很小

`Arbitrage Analysis in Polymarket NBA Markets`（arXiv:2605.00864）用
75,088,497 个 LOB 快照、173 场 NBA、3,042 个市场（2026-02-04 至
2026-03-04）测“可执行套利”：

- 单市场 in-game 套利只有 **7 次**，中位持续 **3.6 秒**；
- 跨市场组合套利有 **290 次**，中位收益 **101 bps**，但 **76.9%**
  的机会平均只能成交 **14.8 股**；
- 按每机会 $100 预算， capped profit 只有 **$559.59**，uncapped
  理论值 **$2,032.75**；深度是硬约束。

这不是天气市场，但二元互补/多市场组合的机制相同。它说明“无风险
价差”不是可以无限放大的年金；如果目标账户长期有大额 pair lock，
收益很难主要来自“买 YES + 买 NO < $1”的纯套利，而更可能来自
先做出一腿、再用补腿把已有库存的价差锁住。

`Combinatorial Arbitrage in Prediction Markets`（arXiv:2610.23517）
给出更宽的理想上限：42 天、约 745,000 个二元合约、73.22B 条订单簿
消息，检测到 **491,827** 个套利窗口；一个吃掉全部展示深度、按结算
回收资金的理想套利者，六周赚 **$2.50M**，在峰值 **$11.1M** 资金上
约 **3.5%/周**，按结算口径约 **4.8%/周**。但作者明确说真实套利者
受多腿不同步、部分成交、延迟和关系发现成本约束；这些机会在
“发现和执行更贵”的地方才持续更久。**这是理想上限，不是我们的
预期收益，也不能拿来证明 merge 比例越高越好。**

### 14.2 conversion/merge：利润在衰减，而且高度集中

`Executable Arbitrage and Market Efficiency in Prediction Markets`
（arXiv:2608.00666）把“payoff 等价”与“协议可执行”分开，重建了
Polymarket neg-risk conversion 和结算篮子：

- 估计机制相关套利利润 **$1.118M**，其中 converter-enabled
  **$1.086M（约 97%）**，结算篮子只有 **$32,283**；
- CLOB 样本里正偏差集中在 **YES 侧 2,098 次**，NO 侧只有 **36 次**；
  NO 侧可精确测持续时间的只有 5 次，中位 **7.99 秒**，YES 侧 253 次、
  中位 **16.15 秒**（样本太小，不能做强分布比较）；
- 剔除一个异常集群后，最赚钱的 10 个地址拿走约 **75%** 的
  converter 利润；完整 NO→collateral 只占 **18.9%（$205,531）**，
  其余主要来自部分 conversion 和返回 YES 库存的管理；
- 每笔 conversion 的中位利润从 2024-07 前的约 **$1**，降到
  2024 末/2025 的约 **$0.20**，再到 2026 初的约 **$0.08**，
  同时负尾变大。

边界很重要：这篇论文测的是 **neg-risk 多结果 conversion**，不是我们
二元的 YES+NO merge。但它给出的经济含义直接适用：conversion/merge
本身不是 alpha，它是把已经拿到的价差和库存换成现金的**出口**；
竞争会把出口的利润压薄。目标账户的 merge 收入，必须和它的首腿
成交价、补腿成功率、residual 选择一起看，不能单独当成稳定收益。

社区里有一个对 Bitgod 多区间 conversion + merge 的拆解（未经独立
审计，只作机制示例）：约 **$70,000** 前置资金、1,113 次操作、
17 次 conversion、69 次 merge，单个区间净赚约 **$3,616**；评论者
的总结是“capital + mechanics arbitrage, not market timing”，需要
复杂精确的计算和快速执行。它同样说明：这类收益的门槛是资金、
机制和执行力，不是“多点 merge 就自动低风险”。

二元市场还有一个结构事实：YES/NO 订单簿是镜像的，YES bid 0.40
同时就是 NO ask 0.60。若 `ask_yes + ask_no < 1`，等价于
`ask_yes < bid_yes`，即订单簿交叉；正常匹配引擎不会长期允许这种
状态。所以二元 pair 的“同时买两腿锁 $1”本身不是可持续的免费午餐。
目标式 merge 的真实流程是：先承担首腿风险，再用补腿把风险换成
pair cost；补腿不到，merge 就不会发生，风险仍在。

### 14.3 天气结算风险不是独立同分布

Fidonis 的 Polymarket resolution integrity 数据（2025-03 至 2026-04）
按类别统计 UMA 争议率：

| 类别 | 争议市场 / 样本 | 争议率 |
|---|---:|---:|
| geopolitics | 75 / 2,065 | 3.588% |
| entertainment | 39 / 1,508 | 2.546% |
| politics | 105 / 5,558 | 1.882% |
| **science_weather** | **105 / 5,962** | **1.755%** |
| econ | 10 / 865 | 1.136% |
| sports | 66 / 20,355 | 0.325% |
| crypto | 101 / 42,340 | 0.239% |

整体有 **8.1%** 的 UMA 结算成交量经过争议；2026-04（临时月）按成交量
是 **17.5%**，按市场数只有 **0.13%**。这里的“争议”不等于最终判错，
也可能只是延迟或语义争议；`science_weather` 也不只包含城市温度。
但天气的争议率明显高于 sports/crypto，且同一城市、同一站点、同一天
的多个 bucket 会共享同一个物理结果和同一套 resolution 规则。

因此“每个订单都独立，归零概率相乘”不成立：如果多个仓位押的是同一
站点同一天的温度，它们的方向风险高度相关；一次异常读数、站点迁移、
规则解释或 UMA 争议可以同时影响一整簇仓位。需要的是事件/城市/站点
级 cap 和最差事件损失，而不是只看单笔期望。

### 14.4 Ghost fills：撮合成功不等于链上成交

`The Ghosts of Polymarket`（arXiv:2606.16852）分析了 2025-08 至
2026-08 的 **2,037,304** 笔回滚 `matchOrders`：其中 **994,196**
可归因于 nonce bump、balance drain、allowance revoke、proxy trap
四类攻击；最严重一小时 **24.3%** 的 matchOrders 回滚；涉及
**$1.83B** collateral，攻击者让操作方烧掉约 **$162K** gas。另有
**167** 个 Polymarket-like 合约分布在 10 条链、至少 **$23M** 用户资金。

这直接说明：CLOB 的 off-chain match 不是 on-chain finality。paper
账本若把“matched”当成“filled”，会得到 ghost position；live 若在
成交未最终确认时撤掉反腿或执行 merge，也可能留下未计划裸腿。本轮
据此检查了 `scripts/live.py` 的成交入口，发现原实现确实没有过滤
account-trades 的 `status`，已修正为：

- 只有 `CONFIRMED` 才记账；`MATCHED`、`MATCHED_NOT_BROADCASTED`、
  `MINED`、`RETRYING` 都是非终态，不记账，并把游标压回最早的非终态，
  防止“较新的已确认成交”把较旧的待确认成交永久跳过；
- 非终态**仍立即撤反腿**，只是不记账；如果该 match 之后回滚，下一
  个 cycle 可以重新报价。这样不会把 ghost fill 风险换成“反腿继续挂着”
  的风险；
- `FAILED` 是终态，但不作为 fill；未知显式状态 fail-closed；
- 旧客户端/测试没有 `status` 字段时保留 legacy 行为，避免破坏兼容；
- merge 路径原本已有 `wait()` 终态检查，失败会抛异常；这次补的是
  **成交入口**的最终性，而不是 merge 调用本身。

回归：`scripts/test_live_logic.py` **41 passed**，
`scripts/test_live_combined.py` **30 passed**；新增测试覆盖
“待确认不记账但撤反腿”“较旧待确认不被较新确认越过”“未知状态
fail-closed”。

### 14.5 社区观点是分裂的，不能只挑好消息

- `r/PredictionMarkets` 有人说天气是唯一还让他意外的 bucket：默认
  Polymarket 对短期降水和温度的定价较差，简单 NOAA 模型经常能找到
  mispricing；但同一评论也指出公开实现普遍缺 inventory management
  和“什么时候撤报价”的逻辑。
- 另一个 `r/PredictionsMarkets` 实盘者说：**“I could not reliably get Crypto or Weather
  markets making money using a bot. Sports, eSports worked ok”**。
- `r/defi` 一位用户先说做市“deadass profitable”，几天后更新说
  Polymarket 变得太有效，“not really worth it anymore”，自己开始
  亏钱；另一位说天气的 edge 更像 mispricing 而不是真正的 MM，
  informed flow 一多，MM 就更难。
- 目标钱包 `0x496f...` 的推广帖下面，最有价值的评论不是胜率，而是
  要求 **realized vs open PnL、max drawdown、fill timestamps 对
  展示深度、以及退出价是否真的可成交**。这和我们要求逐笔 fill、
  share conservation、OOS 的口径一致。

这些是匿名/半匿名经验，不是受控实验；正面和负面都有，不能证明天气
做市一定赚或一定亏。它们共同指向的是：**edge 会衰减，执行和库存
管理才是长期差异。**

### 14.6 对“merge 多是否更安全”的最终回答

1. **merge 比例不是风险指标。** 已完成配对把方向风险换成 pair cost，
   但未配对库存、补腿失败、陈旧 quote、链上回滚和资本锁定仍在。
2. **纯套利容量很小。** NBA 的单市场套利中位只有 3.6 秒，76.9% 的
   组合套利机会平均只能做 14.8 股；目标账户的长期 P&L 很难主要靠“无风险
   merge”解释，必须来自首腿选择、补腿价差和 residual 管理。
3. **更多 merge 可能降低单笔方向风险，但会提高完成率依赖、执行
   原子性、资金占用和竞争风险。** 如果为了 merge 比例而提高补腿价，
   等于用 edge 换完成率；我们的 at-cap 3c 只允许补到仍然锁 3c 的
   价格，不越过这条线。
4. **评价标准必须同时看 total、单位 edge、merge P&L、residual 库存、
   maxDD、最差事件损失和 fill finality。** 只看 merge 或只看胜率都会
   误导。
5. **当前决策不变：** 主候选仍是 **low85 at-cap 3c（b250_atcap3c）**；
   不新增 merge-heavy 臂，不为了 merge 比例降 edge，不上真钱、不上
   杠杆；继续等 72h/120h paper gate。
6. **下一步优先研究首腿/残腿选择**（side、price band、pair cost、
   completion delay、hours-to-end、spread/depth），而不是继续扫补腿
   价或提高 merge 比例。

### 14.7 本轮新增来源

- <https://arxiv.org/abs/2605.00864>
- <https://arxiv.org/abs/2610.23517>
- <https://arxiv.org/abs/2608.00666>
- <https://arxiv.org/abs/2606.16852>
- <https://fidonis.org/integrity/polymarket/2026-07/>
- <https://fidonis.org/integrity/polymarket/2026-07/base_rate_category.csv>
- <https://www.reddit.com/r/Polymarket/comments/1w2mx0d/found_a_polymarket_bot_making_209day_from_weather/p6z5gwk/>
- <https://www.reddit.com/r/polymarket_bets/comments/1rvz8hh/how_did_bitgod_get_yes_at_4_cents_on_polymarket/ob2c169/>
- <https://www.reddit.com/r/defi/comments/1pske8j/is_market_making_on_polymarket_profitable/o5il2re/>
- <https://www.reddit.com/r/defi/comments/1pske8j/is_market_making_on_polymarket_profitable/oa0xt8h/>
- <https://www.reddit.com/r/defi/comments/1pske8j/is_market_making_on_polymarket_profitable/ooe3fq8/>
- <https://www.reddit.com/r/PredictionsMarkets/comments/1uju247/reality_of_trading_bots_in_polymarket_ideas/our5l2k/>
- <https://www.reddit.com/r/PredictionMarkets/comments/1uyu0zm/which_github_prediction_market_strategies_are/oy27ifw/>

## 15. 第八轮：公开天气做市、CLOB maker 收益来源与留出负结果（2026-10-28 10:00 CST）

这一轮不再重复“目标地址是不是靠 merge”这一问，而是检索公开天气做市
实现、Polymarket 做市研究和另一条更接近我们当前 residual 结构的证据。
结论先说：**外部证据不但没有证明“merge 比例越高越安全”，反而把风险
指向了未配对首腿、补腿成功率、库存出口和事件相关性；同时有一条证据
支持 residual edge 可能真实存在，但它要求更严格的尾部控制，而不是
提高 merge 比例。**

### 15.1 公开天气做市仓库：merge 往往不是已实现的核心路径

`janneschoen/market-making-pm` 是一个明确面向 Polymarket 天气温度市场的
公开实现。README 的设计是：扫描 15 个城市，在 `[36h, 12h]` 的结算窗口
内同时挂 YES/NO 买单（默认每边 `$20`、5 秒刷新），用 inventory skew
降低单边库存，再在报价周期前后做 neutralisation。

关键细节有三点：

- 它把“YES + NO 同时成交”称为生成一对可赎回的完整仓位；但这句话的
  前提是**两边都成交**，不是挂出两边就自动无风险。
- 周期前后如果 YES/NO 数量不等，代码会在当前市场 bid 用 FOK 市价单
  强制卖出多余的一边，明确接受滑点，理由是“持有到结算等同于没有 edge
  的二元赌博”。
- README 明确写着：**“Redeeming equal YES+NO pairs for USDC
  (Polymarket splitting/merging) is not yet implemented.”** 当前实现只会
  持有配对 token，尚未把配对仓位 merge 回 USDC；merge 被列为 planned
  improvement。

这说明，公开的天气做市者首先解决的是**未配对库存和强制退出**，而不是
自动获得 merge 收益。它只是工程说明，不是盈利证明；但它直接反驳了
“只要两边都挂单，merge 就会自然提供安全垫”的想法。对这个仓库而言，
真实风险发生在配对完成之前，以及 neutralisation 的市价滑点上。

来源：<https://github.com/janneschoen/market-making-pm>

### 15.2 另一个天气 bot：预测模型本身可能没有增量信息

`P0K5/MeteoEdge` 的 issue #1073 记录了一个公开天气项目的失败收尾。该项
目自己写道：预测 thesis 已结束，`M3` 的 `BSS = -0.4123`，`M3b FAIL`、
`M3c NULL`；把模型概率加入市场价格后，模型系数 `c = 0.0125`，95%
station-day block CI `[-0.0875, +0.1281]`，`P(c>0)=0.59`，且样本外
加入模型后组合预测反而更差。作者据此关闭实时交易，把研究转向订单簿
微观结构。

这条证据的边界很重要：它是一个项目自己的研究记录，不是同行评审论文，
不能外推成“所有天气模型都无效”。但它和前面第五、第六轮的公开天气
研究方向一致：**天气预测准确率本身不等于可交易 edge；市场往往已经
吸收了公共预报信息。**

同一项目的 README 还给了两个执行层参数：`MAX_EDGE_CENTS=20`，理由是
“更高的 edge 可能意味着 adverse selection”；`MAX_MINUTES_TO_SETTLEMENT=1440`，
用来避免陈旧数据。它把单笔仓位设得很小，并设置日亏损、持仓数、
drawdown、流动性下限等硬限制。该 issue 对长期容量的估计也很保守：
1 contract 约 `$2/day`，50 contracts 约 `$110/day`，对应约 `$12.5k`
循环资金，且明确说这是容量受限的单一 venue 交易。

来源：

- <https://github.com/P0K5/MeteoEdge/issues/1073>
- <https://github.com/P0K5/MeteoEdge>

### 15.3 学术负结果：Polymarket 做市 RL 在留出市场没有正平均组合价值

`Cooperative Multi-Agent Reinforcement Learning for Market Making on
Prediction-Market Order Books`（arXiv:2610.26789）在 417 个真实 Polymarket
市场上重建 order-level LOB，训练 cooperative quoter + risk manager。论文
摘要明确说：虽然 redesigned single-agent 比 baseline 更频繁报价、held-out
亏损更小，但 **“None establishes positive average portfolio value in
periodic held-out evaluation”**，且每个配置只有一个 seed。

这不是针对 merge 的实验，不能直接回答 pair cost；但它说明两点：

- 即使有复杂的状态特征、库存控制和多智能体分解，做市也不保证在留出
  市场上取得正的平均组合价值；
- 回测/训练集上的改善不能替代独立留出评估，单 seed 的正结果尤其不能
  当作可部署证据。

这和我们坚持 clean-six、b22/b23 OOS、2×/4× FIFO 和独立审计的理由一致。

来源：<https://arxiv.org/abs/2610.26789>

### 15.4 反向证据：CLOB maker 可能赚的是 residual/tail rent，而不是 spread

`Who Aggregates Information? Screening, Rent, and the Coexistence of CLOB
and AMM Prediction Markets`（arXiv:2609.20017）用交易级证据讨论预测市场
CLOB 的 maker 收益。它的核心结论是：maker 的利润不一定来自买卖价差，
而可能来自**持有被低估的一侧直到结算**；这是一种 behavioral tail demand
带来的 screening rent，而不是经典的、由噪声流支付的 spread。

这条证据对我们很关键，因为它既有支持，也有明确边界：

- **支持：** 目标账户长期 residual 为正、以及我们 low85 的 residual
  结算收益，可能是真实的 maker 经济来源；不是所有 maker 都必须靠 merge。
- **限制：** residual/tail rent 本质上承担了结算方向和相关性风险；它不
  是“高 edge 所以安全”，也不是“多 merge 就能消除”。如果只提高 merge
  比例，反而可能把 residual 的尾部收益换成更低的单位 edge 和更高的完成
  率依赖。

论文研究的是主要预测市场 CLOB，不是我们的城市温度桶，不能把系数直接
搬到天气；它只用于解释机制和提出风险假设。

来源：<https://arxiv.org/abs/2609.20017>

### 15.5 这些观点如何落到我们的策略上

把新证据和之前的链上分解放在一起，回答仍然是：

1. **merge 是库存出口，不是独立 alpha。** 只有首腿成交、补腿成功、
   pair cost 仍低于 1、链上 merge 成功，merge 才把方向风险换成已实现
   价差；任何一步失败，风险仍在首腿或补腿库存上。
2. **merge 比例可以因为不同原因上升。** 可能是 pair cost 改善，也可能
   是放宽补腿价、降低 edge、增加未配对库存或改变选腿；所以比例本身
   不能作为风险指标。
3. **目标地址的长期结果不是纯 merge 年金。** 现有分解是 pair lock
   + residual，且 residual 与 YES/NO 选腿、尾部事件和 top1% 条件高度
   相关；clean-six 的 pair lock 可以全正，但 total 仍有负窗。
4. **residual edge 可能真实存在，但必须按尾部风险定价。** 15.4 的
   CLOB 证据支持这一点，同时也说明不能把“高单位 edge”误解成低风险。
5. **公开天气实现和学术负结果都要求更严格的 OOS。** 预测模型可能没有
   增量信息，做市 RL 也可能在留出市场上没有正收益；不能用训练集或
   单 seed 的改善替代真实前向验证。
   另一个公开天气研究仓库 `historysquared/poly-kalshi-weather-copy-bot`
   也把目标写成“可成交价格、扣除成本和真实延迟后的净 EV”，而不是预测
   准确率；这是方法论上的同向证据，不是收益结果。

当前候选仍是 **low85 at-cap 3c（`b250_atcap3c`）**：clean-six
**+$1,359.66 / 7.063c**，其中 merge **+$37.74（2.78%）**、residual
**+$1,321.92**；OOS b22+b23 **+$381.33 / 8.463c**，4×
**+$303.68 / 10.536c**。low90 修正后虽然绝对额更高（2× **+$448.43 /
7.121c**、4× **+$396.36 / 8.974c**），但单位 edge 和 worst maxDD 仍差于
low85，clean-six 的 b20 事件仍为负，因此不晋级。

low90 的 b23 已用 `supplement_resolution_20261028` 修正到 coverage
1.0；low85 baseline 的 b22/b23 也已用同一缓存重跑，四个 payload 的
fill 哈希与旧 cycle baseline 逐笔一致，OOS 仍为 **+$381.33 / 8.463c**
（2×）和 **+$303.68 / 10.536c**（4×），所以两者现在是比较干净的
同口径对照。low90 仍因单位 edge 和 worst maxDD 更差而不晋级。下一步
应做首腿/残腿选择实验，而不是继续扫补腿价或新增 merge-heavy 臂。

**决策不变：不上真钱、不上杠杆、不改主候选参数；继续等 72h/120h
paper gate。** 任何未来的 merge 增加方案，必须同时在未参与选参的 OOS
上改善 total、单位 edge、merge、residual 库存、maxDD、最差事件损失和
fill finality，不能只拿 merge 比例或 maxDD 单项晋级。

### 15.6 本轮新增来源

- <https://github.com/janneschoen/market-making-pm>
- <https://github.com/P0K5/MeteoEdge>
- <https://github.com/P0K5/MeteoEdge/issues/1073>
- <https://github.com/historysquared/poly-kalshi-weather-copy-bot>
- <https://arxiv.org/abs/2610.26789>
- <https://arxiv.org/abs/2609.20017>
- <https://news.ycombinator.com/item?id=47486268>
- <https://news.ycombinator.com/item?id=48461522>

## 16. 第九轮：直接读公开天气做市代码与“配对完成率”反例（2026-10-28 11:xx CST）

这一轮不是继续找“天气做市很赚钱”的标题，而是直接读仓库代码、README
和公开账本，优先找能推翻当前候选的反例。结论仍然没有变成“可以上
真钱”，但把“merge 比例更高是否更安全”回答得更具体了。

### 16.1 `fudamuboy/PolySignal`：配对做市必须用完成率覆盖残腿成本

这是一个明确以“扣掉 fee、spread、queue 后是否真的赚钱”为目标的
Polymarket paper-trading 项目，包含 YES+NO 双边 maker、pair merge、
未平残腿 unwind 和逐策略归因。作者公开了一个很关键的自我审计：

- 早期模拟器曾显示 **+$2,868 / $50 资本**，但审计发现利润来自模拟器
  的乐观假设，不是策略；
- 修正后，模拟器按真实盘口 walk、真实 feeSchedule、tick、最小单和
  真实 trade print 推进 maker queue；
- 作者明确写：**“No strategy has yet shown a positive expected value
  over a long paper run.”**
- 他们测到的一个 pair 大约锁 **1c/股**，但 unwind 一条卡住的腿要
  **3–6c/股**，因此大约需要 **5–6 个完成配对** 才能覆盖一次 unwind。

这条证据直接反驳“多 merge 就天然更安全”：如果补腿成功率没有提高，
只是增加了更多首腿和更多待补库存，merge 比例的上升反而可能意味着
更大的 unwind 尾部。真正要优化的是 **pair completion rate × pair
edge − unwind cost**，而不是 merge 占比。

来源：<https://github.com/fudamuboy/PolySignal>

### 16.2 `BallesJr/polymarket-weather-edge`：天气 NO 的方向性 edge 会衰减

这是一个直接交易 Polymarket 日最高温、只做 T+0 BUY_NO、用 METAR +
Open-Meteo 构造概率的公开 paper bot。README 的 clean-regime 结果：

| 区间 | trades | 实际胜率 vs 盈亏平衡 | realized PnL |
|---|---:|---:|---:|
| 2026-06-10–07-10 | 527 | 32.5% vs 29.8% | **+$157** |
| 2026-07-10–08-12 | 847 | 28.9% vs 31.3% | **−$592** |

作者自己写：早期 clean-regime edge 没有在 OOS 保持，后半段的美元 PnL
在统计上显著为负（t = −2.79），怀疑是热浪尾部/模型校准而不是执行
链路；组合总 PnL 还包含更早的 buggy 时期，整体为负。它不是做市策略，
不能直接外推到我们的 maker，但它证明：**“天气模型 + NO 方向”本身
不是稳定 edge，样本外会衰减，尾部天气尤其危险。**

来源：<https://github.com/BallesJr/polymarket-weather-edge>

### 16.3 `Darson2004/prediction-market-microstructure`：库存才是 P&L 漏斗

这是一个跨 Kalshi/Polymarket 的微观结构研究工具，公开了可复现的
数字和限制：

- taker/taker 跨场所套利在 328 个可执行样本里只有 **22%** 费用后为正，
  均值 **−1.39c/contract**；
- maker/taker 版本在 **74%** 样本为正、均值 **+1.14c**，但这是上界，
  因为它假设 resting leg 一定成交；
- 被动 maker fill 的 5 秒 mark-out 约 **+0.44c**，只有 **6.8%**
  adverse；但 mark-to-mid 的实现 P&L 只有 **+0.20–0.23c/contract**，
  且期末仍有 **22%** 成交量留在库存里；
- 作者的原话是：**“The P&L leaks through inventory, not bad fills.”**

这和我们看到的 target/our decomposition 一致：成交本身可能不差，
但未配对库存、期末结算和库存出口决定最终 P&L。把 merge 当成“无风险
出口”会忽略库存路径和残腿成本。

来源：<https://github.com/Darson2004/prediction-market-microstructure>

### 16.4 `let-the-dreamers-rise/brier`：通用争议过滤器不能替代天气结算源审计

这个项目用 3,464 个已结算市场、$26B 成交量、157 个争议做问题措辞与
UMA dispute 的关系：

- 高成交量（>$6.8M）的 flagged 问题争议率 **16.2% vs 8.1%**
  （z=3.33）；
- 但低于 $6.8M 的层没有可测效果，pooled 结果也不显著；
- 1,192 个开放市场里 **76.1%** 没有可抓取的 resolution source，
  对应 **89.9%** 的流动性；**72.5%** 依赖“credible reporting”的人类
  判断。

天气合约的关键风险不是“问题措辞是否含糊”，而是 **结算站点、观测值、
争议和 UMA 路径**。通用的 wording filter 不能替代对每个城市/站点的
resolution source 审计；这也解释了为什么我们把 Toronto 17C 缺 print、
巴黎站点争议和 settlement coverage 作为独立数据问题，而不是策略参数。

来源：<https://github.com/let-the-dreamers-rise/brier>

### 16.5 公开仓库的质量边界

- `janneschoen/market-making-pm`：直接做 Polymarket 天气双边做市，
  有 inventory skew 和 FOK 强制拉平，但 README 明确写 **merge 尚未
  实现**，也没有公开 PnL；它只能作为执行结构参考，不能作为盈利证据。
- `RiekertQuant/polymarket-weather-bot-poc`：明确 paper-only、live
  broker 未实现，回测还支持 synthetic data；同样不能作为 live edge
  证据。
- `spencerfletcher/market-maker`：工程和风险控制很完整，但作者明确
  说 **results withheld，no claim about profitability**；它的价值是
  “fill selection / queue / durable state”的检查清单，不是收益证明。

这些仓库共同说明：公开“天气做市 bot”很多只是管道和报价框架，真正
能回答“长期是否赚钱”的，仍然必须是可审计的 fills、库存、settlement
和 OOS，而不是代码存在或 README 的收益截图。

### 16.6 本轮结论

外部证据仍然支持当前决策：

1. **merge 是库存出口，不是独立 alpha。** 它的价值取决于首腿质量、
   补腿完成率、pair cost 和 unwind 成本。
2. **提高 merge 比例不等于降低风险。** 如果没有提高完成率，只是增加
   首腿/待补库存，风险会从方向性尾部迁移到执行和库存尾部。
3. **天气方向性 edge 会 OOS 衰减。** 公开 NO bot 的 +$157 → −$592
   是一个直接反例；我们的 residual/settlement 结构必须靠前向 fills
   验证，不能靠历史 7c edge 外推。
4. **结算源和库存路径是天气市场的独立风险。** 通用的问题措辞过滤器
   不够，必须继续做站点审计、share conservation、merge dry-run 和
   ghost-fill 最终性检查。
5. **当前候选不变：** low85 at-cap 3c（`b250_atcap3c`）；不新增
   merge-heavy 臂、不为了 merge 比例降 edge、不上真钱、不上杠杆。

### 16.7 本轮新增来源

- <https://github.com/fudamuboy/PolySignal>
- <https://github.com/BallesJr/polymarket-weather-edge>
- <https://github.com/Darson2004/prediction-market-microstructure>
- <https://github.com/let-the-dreamers-rise/brier>
- <https://github.com/janneschoen/market-making-pm>
- <https://github.com/RiekertQuant/polymarket-weather-bot-poc>
- <https://github.com/spencerfletcher/market-maker>

## 17. 第十轮外部复核：目标钱包的公开讨论与“多单=低风险”的反例

这一轮专门核对一个直觉：目标地址下了非常多的单，即使单腿会归零，只要
单数足够多，组合风险是不是自然就很小，merge 多是不是就可以替代 edge。
公开讨论和目标的长期链上分布都说明，这个直觉只说对了一半：**分散能降低
单笔下注的方差，但不能自动消除相关性、执行失败和残腿成本。**

### 17.1 目标钱包被公开识别为一个天气 bot，但社区没有把它当成无风险套利

Reddit 帖子 `Found a Polymarket bot making $209/day from weather markets`
把目标地址 `0x496f76...` 直接贴了出来，并描述为约 17,332 次预测、
120 天平均约 `$209/天`、主要买天气 YES/NO 的自动账户：

- 原帖：<https://www.reddit.com/r/Polymarket/comments/1w2mx0d/found_a_polymarket_bot_making_209day_from_weather/>
- 地址回复：<https://www.reddit.com/r/Polymarket/comments/1w2mx0d/found_a_polymarket_bot_making_209day_from_weather/p6tu9m3/>

最有价值的不是收益截图，而是评论里的审计意见：

> “The useful audit is not its win rate; it is whether the apparent edge
> survives fees, spreads, partial fills, and the bot's own market impact.
> I'd want realized vs. open PnL, max drawdown, fill timestamps against the
> displayed book, and whether exits at the quoted price were actually
> available at its size. ... a 17k-trade equity curve can also be very good
> accounting.”

来源：<https://www.reddit.com/r/Polymarket/comments/1w2mx0d/found_a_polymarket_bot_making_209day_from_weather/p6z5gwk/>

这和我们的判断一致：**交易笔数多、UI PnL 平滑，不等于策略在真实成交、
真实库存和真实结算下低风险。** 必须看 realized/open、max drawdown、
逐笔时间戳、盘口可成交性、fee/spread 和 size impact。目标地址的链上
历史正好提供了这种审计样本，而不是它的宣传数字。

### 17.2 公开天气做市测试：wide spread 能赚钱，不等于专用天气模型能稳定赚钱

Kacho（`@b00k13`）公开了另一个天气做市测试。他的 spread-farming 钱包
曾赚约 `$1,200`，主要来自天气和 mentions 市场的宽价差；但把资金转到
专用天气做市钱包 `@w34th3r` 后，前两周是 **-$280**，其中一天 **-$80**。
他同时说天气市场“quite competitive”，并在评论中提到天气市场的结算机制
和奖励池还可能变化。

- 帖子：<https://www.reddit.com/r/PredictionsMarkets/comments/1va6usk/two_months_running_polymarket_bots_in_public_the/>
- 评论（奖励/结算变化）：<https://www.reddit.com/r/PredictionsMarkets/comments/1va6usk/two_months_running_polymarket_bots_in_public_the/p0tpqjl/>

这不是受控实验，也不是长期结论；但它是一个重要的现实校准：

1. **宽 spread 本身不是 alpha。** 价差需要覆盖 fill 后的库存、补腿和
   unwind 成本；把“能挂到宽价差”当成正期望，会把执行风险误当成收益。
2. **天气做市有竞争和学习曲线。** 同一个作者的运动套利钱包可以赚钱，
   不代表天气钱包一开始就能复制；市场结构、结算源和参与者都不同。
3. **短样本可能为负，不能只看宣传的 win rate。** 我们的 `$5K` 回测也
   有 b19 低 edge、b21 2x 负收益；aggregate 过线不等于每窗都过。

### 17.3 5 分钟加密市场研究：split/merge 是库存工厂，不是免费收益

一份公开的 7 个月、约 170 万根 K 线、4,600 个已结算 5 分钟窗口的研究，
明确把“leaderboard 钱包如何赚钱”拆成 split/merge、maker rebate 和规模，
而不是预测：

- 帖子：<https://www.reddit.com/r/PredictionsMarkets/comments/1uoqskg/how_efficient_are_polymarkets_5min_crypto_markets/>

作者的核心机制描述值得直接引用其含义：

- `SPLIT` 是 `$1 -> 1 Up + 1 Down`，`MERGE` 是反向的库存转换；两者本身
  不产生方向性观点，也不自动产生利润；
- “split-sell”要求两边都作为 maker 成交；如果先卖出的恰好是后来获胜的
  腿，留下的就是裸的亏损腿，MERGE 也不能把已经卖掉的赢家腿变回来；
- merge 窗口会被更快的 bot 在毫秒级拿走；小资金没有库存、延迟和规模，
  不能假设自己能稳定吃到这些窗口；
- 作者观察到的大钱包收益来自 spread + rebate + split/merge + scale，
  同时“pages of total losses”是库存成本的一部分。

这份研究不是天气市场，不能把它的收益率外推到我们；但它精确说明了
**merge 多并不等于风险低**。merge 只是把“两腿都存在”的库存换成现金；
真正的风险在于首腿成交后、第二腿成交前的那段裸库存，以及最后没有
配上的残腿。把 merge 比例做大，如果没有同时提高完成率和降低 unwind
成本，只是把风险从“方向性归零”迁移到“执行失败/库存路径”。

### 17.4 HN 的同一结论：先管未配对库存，再谈价差

HN 双面套利讨论里，实战者把第一风险定义为 execution imbalance，而不是
价格方向：一侧瞬间成交、另一侧深度不足时不成交，时间到后会变成全额
方向风险；建议设置 naked-position tracker，在残腿平掉前停止新增配对。

- 主帖：<https://news.ycombinator.com/item?id=47416315>
- 评论：<https://news.ycombinator.com/item?id=47486268>

这和目标地址的高完成率并不矛盾：目标不是“没有残腿”，而是用大量小单、
快速补腿和选腿把残腿的分布压小；它的长期 `yes_only` 仍然大幅亏损。
没有目标的成交速度、库存和规模，就不能把它的 merge 比例直接当成我们的
风险上限。

### 17.5 用目标自己的数据检验“单多=风险小”

我们的权威目标快照（截至 2026-10-24，closed + open mark）给出更细的
结构，而不是只看总收益：

| 目标结构 | 条件数 | P&L |
|---|---:|---:|
| paired | 23,465 | **+$165,238** |
| yes_only | 29,397 | **−$137,749** |
| no_only | 4,122 | **+$5,995** |
| 全部 | 56,984 | **+$33,484** |

也就是说，目标确实靠大量小单分散，但它的未配对 YES 腿累计亏损
**$137,749**，不是“归零也没关系”的小噪声。paired 条件内部再拆：

- pair lock **+$79,595**；
- residual **+$85,643**；

residual 并不是零；目标在 cheap YES 上的选腿贡献了很大的正残差，同时也
承担了 yes_only 的大额负残差。把它称为“纯 merge 年金”会漏掉一半的
收益来源和大部分亏损来源。

再看目标 8 个活动窗口的 clean 样本（`target_pair_selection_8w_2026-10-27`，
这是已提交的保守样本）：

| 指标 | 数值 |
|---|---:|
| 条件数 / 完成数 | 2,447 / 1,825 |
| 完成率 | **74.58%** |
| pair lock | **+$1,409.39** |
| residual | **−$112.90** |
| total | **+$1,296.49** |
| pair cost ≤ 1 的配对（仅 paired） | 1,253 个，**+$3,445.63** |
| pair cost > 1 的配对（仅 paired） | 572 个，**−$2,123.53** |

这个表是关键：目标并不是“只要 merge 就赚”。它同一批配对里，
pair cost > 1 的 572 个条件亏了 **$2,123.53**，把 pair cost ≤ 1 的
利润吃掉一大块。**完成率和 pair cost 必须同时成立**；只看 merged/buy
或只看 merge P&L，会把“配对数量”误当成“配对质量”。

口径说明：上面两行只统计 **paired conditions**，合计为 paired P&L
**+$1,322.10**；`all` total **+$1,296.49** 还包含未配对条件的净贡献
**−$25.61**。因此不能用这两行直接反推所有条件的 total。

最后看已提交快照里的 17 个活动窗口（不是完整钱包权益，也不是连续日期；
部分窗口有缺失条件）：pair lock 合计约 **+$2,482**，residual 合计约
**+$1,047**，total 约 **+$3,529**；窗口 total 从 **−$477** 到
**+$1,038**，有 **5/17** 个窗口为负。即使目标有几千个条件、长期月度
为正，日级路径仍然会有明显的负窗口。多单降低的是单笔下注方差，不是把
组合方差变成零。

数据口径：这段来自已提交的
`data/snapshots/target_activity_econ_all_2026-10-23.json`，共 17 个采样
窗口；窗口并非连续日历日，部分窗口有未决/缺失条件，因此只作为描述性
现金流，不作为完整钱包权益或统计显著性证据。

此前文档中的 65 窗口分析基于本地 `data/activity_windows/` 集合，未作为
本轮可复现提交证据；17 窗口快照和 65 窗口样本不是同一个样本，不能把
两者的绝对额相加或互相校验。

### 17.6 结论：用户直觉中哪部分成立，哪部分不成立

**成立的部分：**

- 在每笔独立、每笔正期望、单笔 size 很小、且不会同时爆掉的条件下，
  增加单数确实能把单笔归零的方差摊薄；
- 目标的“大量小单 + 高完成率 + 严格 pair cost”是一种真实的风险管理
  方式，不是单纯靠预测；
- merge 能回收资本、降低持有到结算的库存，所以它是有价值的库存出口。

**不成立的部分：**

- 单数多不等于独立性；同一天、同一城市、同一天气事件、同一结算源、
  同一模型偏差会让很多单同时错；
- merge 多不等于完成率高；没有第二腿时，merge 帮不上忙；
- merge 多不等于 pair cost 低；pair cost > 1 的“完成”会直接锁亏；
- 目标也有未配对 YES 腿的 **−$137,749** 和负的日级窗口，不能把它的
  UI 曲线当成无风险证明；
- 降低 edge 去换 merge，只有在新完成率带来的 pair lock 足以覆盖
  residual/unwind 成本时才成立；我们的 q-at-cap `/5K` 结果正是
  merge 上升但 total/edge 不稳定，因此不晋级。

因此，当前策略不应“为了 merge 而 merge”。正确的优化目标是：

> **首腿质量 × 补腿完成率 × pair cost 控制 − 残腿/unwind 成本**

这比“merge 比例”更接近目标真正的长期做法。主候选仍是 low85 at-cap 3c
（`b250_atcap3c`）；q-at-cap 只保留为 watchlist，不上真钱、不上杠杆。

### 17.7 本轮新增来源

- <https://www.reddit.com/r/Polymarket/comments/1w2mx0d/found_a_polymarket_bot_making_209day_from_weather/>
- <https://www.reddit.com/r/Polymarket/comments/1w2mx0d/found_a_polymarket_bot_making_209day_from_weather/p6z5gwk/>
- <https://www.reddit.com/r/PredictionsMarkets/comments/1va6usk/two_months_running_polymarket_bots_in_public_the/>
- <https://www.reddit.com/r/PredictionsMarkets/comments/1uoqskg/how_efficient_are_polymarkets_5min_crypto_markets/>
- <https://news.ycombinator.com/item?id=47416315>
- <https://news.ycombinator.com/item?id=47486268>

## 18. 第十一轮：HN/GitHub 复核与目标 8 窗尾部集中度（2026-10-28 12:2x CST）

这一轮只补两类材料：可直接读到原文的 HN/GitHub 实战记录，以及用已提交的
目标 8 窗条件级数据做一次尾部集中度复核。Reddit 原帖当前返回 403，没有
重新抓取；第 17 节的 Reddit 摘要仍按已归档材料使用，不把本次未读到的内容
当成新证据。

### 18.1 HN 的同一结论：风险是 execution imbalance

HN 帖子 *Risk Management and Hedging in a Polymarket Dual-Side Arbitrage
Bot* 的作者把“买 YES + 买 NO < 1 就锁定利润”拆成真实执行流程，明确写：

> The real risk is not price direction — it's execution imbalance.

同一帖列出的失败路径包括：一腿成交、另一腿没有成交；临近结算时被迫用
更差价格补腿；深度不足导致看似存在的价差无法成交；以及临近 resolution
时的流动性消失。作者给出的优先级不是“找更多便宜 pair”，而是
**限制未配对库存、按时间强制补腿、逐步对冲、最后清掉裸腿**。

评论者 `sharp_runner_84` 补充了更具体的盘口观察：Polymarket CLOB 两侧
深度可能一侧 5k、另一侧 30k，一腿瞬间成交而另一腿没有；如果没有
naked-position tracker，并在裸腿关闭前停止新增配对，就会“以为在套利，
实际在累积方向性风险”。另一个 HN 盘口观察帖也报告 Kalshi/Polymarket
深度约 30–50k 对 5–10k、一边重定价后另一边 2–3 秒跟随，说明补腿窗口
本身是竞争性的，不是稳定可吃的无风险收益。

这些是交易者经验，不是受控实验；但它们与我们看到的 pair completion、
residual inventory 和 merge 路径完全同向。

### 18.2 公开仓库里可核对的数字

本轮重新核对了三个公开仓库的 README/issue，而不是只看标题：

- **Kacho / `polymm`**：公开钱包的已配对套利约 **+$8,293**，被迫留下的
  方向性残腿约 **−$3,185**，净额约 **+$5k**；作者自己的复盘把亏损归因于
  adverse selection、补腿延迟和“book of +EV bets still lost money”。
  这直接说明“配对腿赚钱”不等于“整个策略无风险”。
- **`fudamuboy/PolySignal`**：完成一对 maker YES+NO 大约锁 **1¢/股**，
  但 unwind 一条卡住的腿要 **3–6¢/股**，所以约需 **5–6 个完成配对**
  才能覆盖一次 unwind；README 同时写明，经过真实盘口、fee、queue 修正后，
  **还没有策略在长期 paper run 中显示正期望**。
- **`Darson2004/prediction-market-microstructure`**：被动 maker fill 的
  5 秒 mark-out 约 **+0.44¢**、只有约 **6.8%** adverse，但 mark-to-mid
  实现 P&L 只有 **+0.20–0.23¢/contract**，期末仍有约 **22%** 成交量留在
  库存；作者的结论是 **“The P&L leaks through inventory, not bad fills.”**
  同一仓库还记录：期末一次性 flatten 31k 张合约的跨价成本约 **$439**，
  足以把正的半边翻负。这正是“多单”不能替代库存管理的量化例子。

### 18.3 工程实现层面的警告

GitHub 上另一个公开 bot 的审计 issue（`ceer-quant/BlitzkriegBot` #461）
列出了四种会把 merge 误当成无风险收益的工程错误：

1. 本地扣掉 YES+NO 后立刻给现金记账，但没有等待链上/venue 的 merge 确认；
2. 补腿升级路径没有“首腿成本 + 补腿成本 ≤ 1”的硬约束，pair cost > 1
   仍然可以发单；
3. 风险敞口只统计已成交持仓，不统计 resting/live 挂单；
4. 手动下单路径绕过统一风控。

这不是收益证据，也不代表所有实现都会犯；但它精确说明了为什么
“merge 成功”必须和**链上确认、pair cost、挂单敞口、统一风控**一起验证。
另一个公开 issue（`AI-Degen-69/spread-hunter` #699）则把 orphan leg 的
stop-loss/hedge completion 改成事件驱动，原因是 1 秒轮询窗口内价格就可能
穿过止损线；这再次说明执行延迟本身就是风险，不是记账细节。

### 18.4 目标 8 窗条件级数据的尾部复核

用已提交的 `target_pair_selection_8w_2026-10-27.json` 重算（不是新的策略
拟合，只是把已有条件按 P&L 排序）：

| 口径 | 条件数 | total | pair lock | residual |
|---|---:|---:|---:|---:|
| all | 2,447 | **+$1,296.49** | +$1,409.39 | −$112.90 |
| paired | 1,825 | **+$1,322.10** | +$1,409.39 | −$87.29 |
| pair cost ≤ 1 | 1,253 | **+$3,445.63** | +$2,815.27 | +$630.36 |
| pair cost > 1 | 572 | **−$2,123.53** | −$1,405.88 | −$717.66 |
| unpaired | 622 | **−$25.61** | $0 | −$25.61 |

这张表最重要的不是“paired 为正”，而是 **pair cost > 1 的 572 个条件把
低成本配对的利润吃掉了约 62%**。完成率高并不自动等于赚钱；如果补腿价格
已经把成本推到 1 以上，完成只是把方向风险换成确定的负 pair lock。

再做一次纯描述性的尾部检查：把 2,447 个条件按 total 从高到低排序，最高的
**25 个条件（约 1%）合计 +$1,801.00**；去掉这 25 个后，剩余 2,422 个条件
合计 **−$504.51**。这 25 个里有 24 个是 paired、1 个是 unpaired；说明目标
的 8 窗正 total 并不是“每一单都很小所以自然稳定”，而是少数大赢家覆盖了
大量小亏和 pair cost > 1 的损失。该检查是描述性的，不能据此做因果推断，
也不能外推成完整钱包权益；但它足以反驳“单数多就把归零概率相乘，所以风险
很小”的直觉。

补充一个容易误读的相关性：在 17 个已提交活动窗口里，merge 比例与 total
的 Pearson 相关约 **0.51**，与单位 edge 约 **0.76**。这看起来支持
“merge 多的窗口更好”，但它是横截面相关，不是“把补腿价格放宽”的因果
效果；高 merge 窗口往往本来就是完成条件更好的窗口。真正能回答策略问题的是
同输入、只改一个参数的 A/B，而我们的 A/B 结果并不支持为了 merge 牺牲 edge。

### 18.5 为什么“多单相乘”不是组合风险公式

设第 i 条残腿的获胜概率为 `q_i`、买入价为 `p_i`，则它的期望 P&L 是
`q_i - p_i`，方差是 `p_i(1-p_i)`。N 条腿的组合期望是

> `E[Σ PnL_i] = Σ (q_i - p_i)`

组合方差还要加上协方差：

> `Var(Σ PnL_i) = Σ p_i(1-p_i) + 2 Σ Cov(PnL_i, PnL_j)`

`(1-q)^N` 只是“N 条腿全部归零”的概率，不是“组合亏钱”的概率。组合是
求和，不是要求每一单都赢；如果每条残腿期望为负，增加 N 只会让期望亏损
线性变大，亏损概率通常更高。天气残腿尤其不独立：同城同日的温度桶互斥，
不同城市受同一轮天气系统影响，模型误差和结算源也是共同因子。多单能降低
单笔下注方差，但不能把相关性、补腿失败和 pair cost > 1 消掉。

merge 的作用是有限的：它只对**已经拥有的等量 YES+NO** 生效，把这对
份额转成 $1；没有第二腿时 merge 帮不上忙。因此正确的目标不是最大化
`merged/buy`，而是：

> **首腿质量 × 补腿完成率 × pair cost 控制 − 残腿/unwind 成本**

只有当新增 merge 来自“更高完成率、pair cost 仍 < 1、残腿库存不上升”，
它才是风险改善；如果来自放宽补腿价格、降低首腿 edge 或增加尝试次数，
风险只是从方向性尾部转移到库存/执行尾部。

### 18.6 本轮结论

- 外部实战与公开仓库没有支持“merge 为主就一定更安全”；它们更一致地
  指向 **完成率、pair cost、残腿库存和执行原子性**。
- 目标不是纯 merge：长期 paired 为正，但 yes_only 累计大幅为负，8 窗
  pair cost > 1 的子集亏 **−$2,123.53**，且正 total 对少数大赢家高度敏感。
- 我们的 q-at-cap `$5K` 实验确实提高了 merge P&L（+$8.50），但 total
  增量只有 +$84.58、t=1.43、95% CI 跨零，worst maxDD 还增加 $12.76；
  OOS 2× edge 下降 0.316c，OOS 4× total 下降 $7.09。**不晋级。**
- broad YES 变体把 merge P&L 从 +$41.18 提到 +$62.77、maxDD 从
  $1,003.36 降到 $945.41，但未配对 YES 从 409 股增到 1,272 股，total
  从 +$1,414.87 降到 +$1,386.61；这是风险迁移，不是风险消失。
- cheap YES + at-cap 把 merge/buy 从 12.11% 提到 12.60%，total 反而从
  −$5.57 恶化到 −$9.52；**正式关闭。**

**当前决策不变：主候选仍是 low85 at-cap 3c（`b250_atcap3c`）；不新增
merge-heavy 臂，不为了 merge 比例强行降低 edge；继续等 72h/120h paper
gate，仍为 NO-GO，不上真钱、不上杠杆。**

### 18.7 本轮新增来源

- <https://news.ycombinator.com/item?id=47416315>
- <https://news.ycombinator.com/item?id=47486268>
- <https://news.ycombinator.com/item?id=47500591>
- <https://github.com/kachence/polymm>
- <https://github.com/fudamuboy/PolySignal>
- <https://github.com/Darson2004/prediction-market-microstructure>
- <https://github.com/ceer-quant/BlitzkriegBot/issues/461>
- <https://github.com/AI-Degen-69/spread-hunter/issues/699>

## 19. 第十二轮：天气模型/做市的外部负面结果与 30-42h 迁移检验（2026-10-28 13:xx CST）

这一轮补两类此前没有直接纳入的公开材料：天气温度市场的实测负面结果，
以及带真实盘口/延迟的预测市场做市回测。随后用目标地址的 8 窗条件数据
检验“30-42h 更好”是否可以迁移到我们的 low85 sleeve。

### 19.1 天气预测本身：市场通常比公共模型更准

`jattree/weather-edge` 是一个公开的 Polymarket 日最高温交易项目，作者在
修完数据/结算 bug 后做了 697 个事件的 36h 前向评分：

| 指标（36h before close） | 公共模型 | 市场 |
|---|---:|---:|
| 获胜桶概率 | 25.7% | **32.8%** |
| Log-loss（越低越好） | 1.59 | **1.31** |
| 最优模型/市场混合权重 | 0% 模型 | **100% 市场** |
| 模拟交易（5% edge、1c 半价差、taker fee） | — | **-13.9% ± 5.3% / 笔** |

作者的实盘 proving run 从 **$210 亏到 $51.61（-75.4%）**，最终把项目
标记为 retired，并明确写“市场击败了模型”。`BallesJr/polymarket-weather-edge`
的 paper 结果也类似：早期 clean-regime **+$157**，随后一段 **-$592**，
全组合约 **-$1,196**。这些不是受控实验，但和我们的选择一致：不要把
“比市场更会预测天气”当成主 edge；天气市场本身已经吸收了公共预报和
站点偏差，执行/库存/配对才是我们可以研究的部分。

### 19.2 做市与配对：外部负面结果同样指向库存，而不是 merge 比例

- `martinjmz97/prediction-markets-research`：50 个 event 的 shadow
  market-making，按 event 聚类后 **每一轮均值都为负**（t≈-3.4 到 -3.5）；
  把半价差从 1c 扩到 8c 不能修复，因为 organic fills 改善、forced
  flatten 同步恶化；用 48,446 笔真实成交校准的 toxic-flow 检测器也几乎
  没有离散信号。作者的解释是二元市场向已知结果收敛时，未关闭库存要
  吃完整段移动，股票做市的直觉不能直接迁移。
- `achillekrtf/polymarket-mm-backtest`：8,640 个 BTC 5 分钟市场、1,290 万
  笔 taker 成交。maker 在成交瞬间相对 spot fair value 约 **+108bp**，
  30 秒后 **+57bp**，到 resolution 只剩 **+5.5bp（95% CI -9 到 +20）**；
  加上 rebate 才约 **+42bp**。带现实延迟的模拟 quoter 在所有配置下都亏。
  这是对我们回测的直接警告：fill-time edge 会随库存和逆向选择衰减，
  必须用 live fill 验证，不能只看成交瞬间的价差。
- `fudamuboy/PolySignal`：README 明确写“还没有任何策略在长期 paper run
  中显示正期望”，并列出乐观 fill、缺 fee、忽略 queue 会把亏损策略变成
  漂亮回测；它的 merge 路径也尚未生产化。这个项目和我们的 paper/live
  parity、fee、queue、merge 路径检查是同向的。

### 19.3 目标 30-42h 信号：是 residual 选择，不是 merge 信号

目标 8 窗的 NO-first 条件按 hours-to-end 分桶（`target_pair_selection_8w`）：

| band | n | paired | completion | total | pair lock | residual |
|---|---:|---:|---:|---:|---:|---:|
| 24-30h | 137 | 88 | 64.2% | -$41.93 | +$89.86 | -$131.78 |
| 30-36h | 184 | 148 | 80.4% | +$267.50 | +$117.21 | +$150.29 |
| 36-42h | 304 | 244 | 80.3% | +$240.10 | +$72.68 | +$167.41 |
| 42-48h | 283 | 235 | 83.0% | -$436.29 | +$114.76 | -$551.06 |
| **30-42h** | **488** | **392** | **80.3%** | **+$507.59** | **+$189.89** | **+$317.70** |

30-42h 的正 total 约 **63% 来自 residual**，pair lock 只占约 37%；而
42-48h 的 pair lock 仍是正的，亏的是 residual。也就是说，时间桶改变的是
目标自己的残腿结果，不是 merge 锁价能力。事件聚类 bootstrap 的 30-42h
total 95% 区间仍跨零，且集中在少数 city-day，不能当成稳定因果信号。

更重要的是，目标自己的 **NO 0.80-0.85**（我们的 low sleeve 实际价格带，
含 0.85 端点）没有这个优势：

| band | n | paired | total | pair lock | residual |
|---|---:|---:|---:|---:|---:|
| 24-30h | 12 | 8 | +$22.61 | -$4.36 | +$26.97 |
| 30-36h | 16 | 15 | +$3.13 | +$19.20 | -$16.07 |
| 36-42h | 28 | 28 | -$12.98 | -$23.76 | +$10.79 |
| 42-48h | 37 | 34 | -$18.01 | -$10.68 | -$7.34 |
| **30-42h** | **44** | **43** | **-$9.84** | **-$4.56** | **-$5.28** |

把 low sleeve 从 24-48h 收到 30-42h 的单变量回测也否决了它：clean-six
2x 从 **+$1,324.15 / 6.954c / 638 fills** 降到
**+$543.53 / 4.089c / 526 fills**，6/6 窗口变差，paired 95% CI
**[-$241.94, -$18.27]**；4x 从 **+$1,021.47 / 7.745c / 367 fills** 降到
**+$311.76 / 3.507c / 279 fills**，6/6 窗口变差，95% CI
**[-$192.37, -$44.20]**。OOS 2x/4x total 也分别少 **$98.29 / $96.83**；
OOS 单位 edge 上升只是成交数从 169/97 降到 131/66 的“少做”效应，不是
策略改善。18/18 payload 独立审计 0 errors。

### 19.4 本轮结论

- 外部天气项目的实测结果不支持“用公共模型预测天气就能稳定赚钱”；市场
  的价格校准通常更好。我们的研究重点应继续放在库存、配对完成和 residual
  选择，而不是天气方向预测。
- 外部做市/配对记录一致指向 **execution imbalance、库存和 fee/queue**；
  没有可信材料支持“merge 比例越高，组合风险越低”。
- 目标的 30-42h 现象是 **residual 选择**，不是 merge 信号；在我们的
  0.80-0.85 价格带上不存在，单变量回测显著变差。**否决 30-42h 过滤，
  保持 24-48h。**
- 主候选仍是 **low85 at-cap 3c（`b250_atcap3c`）**；不新增时间窗或
  merge-heavy 臂，不改 PID 73832，不上真钱、不上杠杆。

### 19.5 本轮新增来源

- <https://github.com/jattree/weather-edge>
- <https://github.com/jattree/weather-edge/blob/main/docs/FINDINGS_2026-09.md>
- <https://github.com/BallesJr/polymarket-weather-edge>
- <https://github.com/martinjmz97/prediction-markets-research>
- <https://github.com/achillekrtf/polymarket-mm-backtest>
- <https://achillekrtf.github.io/articles/polymarket-btc-5m-market-making/>
- <https://github.com/fudamuboy/PolySignal>

## 20. 第十三轮：独立天气 walk-forward 正结果、公开配对执行测量与目标 residual 稳健性（2026-10-28）

这一轮补两类材料：一是目前看到的、最接近“严格 walk-forward 且为正”的
公开天气研究；二是对目标账户 residual 的月度/事件聚类/集中度复核。结论
不是“天气完全没有 edge”，也不是“目标纯靠 merge”，而是：

1. **天气预测 edge 可以在严格 walk-forward 下存在，但容量小、季节性强，
   而且跨场馆结算口径会直接破坏可迁移性。**
2. **目标最近的利润更接近“pair lock 为主、residual 为副产物”；长期样本
   里 residual 确实为正，但它不是每月稳定、也不是可以按价格带直接复制的
   规则。**
3. **多单降低“全部归零”的概率，不等于降低组合期望亏损；残腿的相关性和
   单笔 sizing 才是尾部来源。**

### 20.1 `abelianbee/isobar`：严格 walk-forward 的天气正结果，但不在 Polymarket

`isobar` 研究 Kalshi 和 Polymarket 的日最高温 bracket。它用 13 个数值天气
模型做 per-station bias correction，再用一个把市场价保留在模型里的
three-parameter logistic；所有 blend 权重只用目标年之前的年份，logistic
每月只用之前月份重新拟合，推断按 city-day event 聚类。

公开结果：

- Kalshi 日高温 bracket：**6,977 笔**，**+4.8c/contract**，
  event-clustered **t = 9.17**，66% 交易为正，**7.9% return on cost**；
- 冬季（Nov-Mar）约 **+7.6c/contract**，夏季（Jun-Sep）只有
  **+2.2c/contract**；
- 把 blend 在日期之间 shuffle 的 placebo 把系数从 0.41 降到 0.013，
  剩余 P&L 不显著（t = 1.5）；leave-one-station-out 的 t 仍在 7.7-9.7；
- Polymarket 跨场馆检验：**1,333 笔 / +2.9c / t = 2.4**，冻结系数后
  **+2.6c**；但同 station、同 bucket 的合约有 **16%** 在两个场馆结算
  不同，作者因此撤回了“Kalshi 领先价格发现”的强解释；
- 作者明确说这是历史模拟，fills 按 quoted bid/ask + Kalshi taker fee
  建模，不是真实成交；容量 modest，且主要 edge 在一个冬季。

对我们的含义：

- 这是目前最强的反例：**不能因为 `jattree` 的公共模型失败，就断言所有
  天气策略都没有 edge。** 严格 walk-forward、event 聚类、结算源对齐和
  模型/市场混合，确实可能留下小而薄的 edge。
- 但它支持的是 **预测/信息处理 edge**，不是 merge。它也再次说明
  **event-level 聚类是必须的**：同一 city-day 的多个 bucket 不是独立
  样本；按 condition 做显著性会严重高估置信度。
- 16% 的跨场馆结算差异对我们尤其重要：Polymarket 的 station、local day、
  rounding、resolution source 必须逐项对齐；不能把 Kalshi 的结论直接
  搬到 Polymarket 天气盘。

来源：<https://github.com/abelianbee/isobar>

### 20.2 `newprojectspw/pulsearb`：公开配对 maker 的实测仍是负的

该项目在 2026-09-13 的 4 小时、160 个 5 分钟加密窗口上，用 20 shares/leg
测量“双边挂单、等 pair、merge”的公开实现：

- 留下订单在 best bid 下方等待：**−583.54 USDC**；
- 100ms 内主动收回：**−31.87 USDC**，约 **−95%** 是 adverse selection；
- 加“pair lock”后更差：111 → 64 pairs，净额没有改善；
- 双边都成交时，`pUp + pDown` 的实付合计在 **1.05–1.25**，不是 <1；
- 作者检查的三个公开 bot 没有一个有可信的正结果；唯一公开结果的是
  **−$15.51**。

限制：这是 5 分钟加密市场，不是天气；不能直接外推到我们的 24-48h
天气盘。但它精确展示了“很多小单 + 等 merge”为什么不自动等于低风险：
**pair 成交价、队列位置和被迫 unwind 的成本才是决定项。**

来源：<https://github.com/newprojectspw/pulsearb/pull/122>

### 20.3 目标 residual 稳健性：pair lock 稳定，residual 不是每月稳定

新增可复现脚本 `scripts/target_residual_robustness.py`，从完整
`target_closed.jsonl` + `target_open.jsonl` 重建 23,465 个双边条件，按
matched shares 拆成 pair lock 和 residual；推断只用 exact 0/1 结算的
22,970 个条件，并按 city-day event 聚类。证据：
`data/research/end_horizon/target_residual_robustness_2026-10-28/`。

全样本：

| scope | conditions | events | total | pair lock | residual |
|---|---:|---:|---:|---:|---:|
| all paired | 23,465 | 5,267 | +$165,238 | +$79,595 | +$85,643 |
| resolved | 22,970 | 5,139 | +$163,360 | +$78,988 | +$84,372 |

关键不是总额，而是月度稳定性：

| month | conditions | total | pair lock | residual |
|---|---:|---:|---:|---:|
| 2026-05 | 5 | -$27 | +$15 | -$42 |
| 2026-06 | 61 | +$95 | +$36 | +$59 |
| 2026-07 | 2,525 | +$7,964 | +$8,347 | **-$384** |
| 2026-08 | 6,864 | +$36,706 | +$18,623 | +$18,083 |
| 2026-09 | 7,750 | +$73,691 | +$33,170 | +$40,521 |
| 2026-10 | 5,765 | +$44,932 | +$18,796 | +$26,136 |

- **pair lock 6/6 月为正**，但 5/6 月样本很小（5 和 61 个条件），不能把
  “6/6”当成强统计证据；真正有量的 7-10 月 pair lock 也都是正的。
- **residual 不是每月为正**：7 月为负；8-10 月为正，但 8-10 月的正
  residual 与目标停止 SELL、改为 buy/merge 的 regime 变化重叠，不能
  直接当成因果。
- 最近 8 个 24h 活动窗（10-14 至 10-22）的单窗汇总则是
  **pair lock +$1,409、residual -$113、total +$1,296**：在这段样本里，
  用户直觉“配对为主、residual 是副产物”更接近事实。

按 YES 入场价带拆 residual：

| YES band | n | YES win | edge | total | pair lock | residual |
|---|---:|---:|---:|---:|---:|---:|
| 0.00-0.05 | 1,084 | 2.5% | -1.0c | +$3,046 | +$3,569 | -$523 |
| 0.05-0.10 | 10,395 | 7.3% | -1.1c | -$2,959 | +$18,858 | **-$21,817** |
| 0.10-0.20 | 4,197 | 20.6% | +6.1c | +$39,866 | +$27,903 | +$11,963 |
| 0.20-0.30 | 2,641 | 39.5% | +14.8c | +$40,283 | +$19,736 | +$20,547 |
| 0.30-0.50 | 3,336 | 55.3% | +16.5c | +$58,381 | +$13,366 | **+$45,015** |
| 0.50-0.70 | 1,211 | 74.7% | +17.4c | +$24,099 | -$2,234 | +$26,332 |
| 0.70-0.90 | 86 | 83.1% | +1.8c | +$529 | -$1,560 | +$2,089 |
| 0.90-1.01 | 20 | 95.0% | +1.2c | +$115 | -$651 | +$766 |

这解释了为什么“目标 residual 是副产物”只说对了一半：

- 目标 residual 的主要正贡献来自 **YES 0.20-0.70 的方向性选桶**；
  0.05-0.10 的 cheap YES 残腿是明确的负贡献（-$21,817）。
- 这不是“单腿默认归零所以无所谓”，而是目标在部分价格带选对了 YES；
  这种选桶能力没有被我们复现：target-like YES 0.30-0.50 sleeve 在
  clean-six 2x 为 +$1,301.26（比 baseline 少 $58.40），OOS 2x/4x 分别
  少 $47.85 / $14.80，已否决。

事件聚类 bootstrap（按 5,139 个 city-day event 重采样）：

| metric | observed | 95% CI | negative paths |
|---|---:|---:|---:|
| total | +$163,360 | [+$158,163, +$168,491] | 0.0% |
| pair lock | +$78,988 | [+$74,815, +$83,166] | 0.0% |
| residual | +$84,372 | [+$79,093, +$89,683] | 0.0% |

这个区间说明：在这份目标样本里，residual 不是“纯噪声”。但它仍然是
**目标已选择库存的事后归因**，不是可迁移规则；而且条件级集中度很高：

- residual 的 top 5% 条件贡献 **+$80,513 / +$84,372**，剔除后只剩
  **+$3,860**；
- pair lock 的 top 5% 条件贡献 **+$52,093 / +$78,988**，剔除后剩
  **+$26,895**；
- 事件级集中度较低（residual top 5% events 为 +$28,655），说明目标不是
  只靠一个城市/一天；但单条件 sizing 仍然决定大部分金额。

按 synthetic pair cost 拆：

| pair cost | n | total | pair lock | residual |
|---|---:|---:|---:|---:|
| <=0.95 | 8,703 | +$140,861 | +$106,358 | +$34,503 |
| 0.95-1.00 | 4,166 | +$24,851 | +$5,560 | +$19,291 |
| 1.00-1.05 | 5,095 | +$2,961 | -$5,860 | +$8,821 |
| >1.05 | 5,006 | **-$5,312** | **-$27,070** | +$21,758 |

这张表直接回答“merge 多是不是更安全”：**pair cost 超过 1 时，pair lock
本身已经是负的；如果 residual 不够强，整组就是亏的。** 目标能把
1.00-1.05 做成小幅正 total，靠的是 residual，不是 merge。

### 20.4 本轮结论

- **不能再说“目标纯靠 merge”**：长期样本里 pair lock 约 +$79.6K，
  residual 约 +$85.6K；但 residual 集中在少数大条件和 YES 0.20-0.70，
  不是每月稳定、也不是我们已经复现的规则。
- **也不能再说“多单所以风险小”**：多单只降低“全部归零”的联合概率；
  期望亏损仍按仓位线性相加，天气桶之间还相关。目标自己的 pair cost >1.05
  子集 total 为负；最近 8 窗 residual 为负；这些都说明风险没有被 merge
  消除，只是换了位置。
- **我们的主候选仍是 low85 at-cap 3c（`b250_atcap3c`）**：它是 NO
  favorite carry + 少量 at-cap completion，不是目标式 pair engine；
  merge 只占约 2.7%，收益主要来自结算。它的优势是单位 edge 和
  clean-six 4x 6/6 正窗（2x 为 5/6）；劣势是 directional/settlement 尾部、容量小、
  还没有足够前向 fills。
- **不新增 merge-heavy / target-residual 臂。** 下一步只做两件事：
  等 72h/120h paper gate 和 2026-10-27 batch 自然结算；在真实前向 fills
  上验证 quote/fill/ledger parity。若以后要研究 target residual，必须先
  找到可在 entry 时观测、按 event 聚类、OOS 仍为正的特征，而不是按
  YES 价带或事后赢家反推。

### 20.5 目标自己的首腿 NO 价带：0.80-0.90 也是 residual 驱动

`scripts/target_no_favorite_band.py` 进一步按首腿 side + price 重切 8 个
24h 活动窗，避免把目标所有条件混在一起：

| 首腿 band | n | total | edge | pair lock | residual | days+ |
|---|---:|---:|---:|---:|---:|---:|
| NO 0.80-0.90 | 257 | **+$629.2** | +1.73c | **+$33.4** | **+$595.8** | 7/9 |
| NO 0.80-0.85 | 101 | +$177.9 | +1.11c | -$24.1 | +$201.9 | 7/9 |
| NO 0.85-0.90 | 156 | +$451.3 | +2.21c | +$57.5 | +$393.9 | 7/9 |
| NO 0.90-1.00 | 486 | +$712.6 | +1.86c | -$226.0 | +$938.6 | 8/9 |
| NO 0.50-0.70 | 313 | **-$756.0** | **-1.59c** | **+$374.0** | **-$1,130.0** | 3/9 |

事件聚类 bootstrap 也同向：NO 0.80-0.90 的 total 95% CI
**[+$38.4, +$1,193.8]**、residual **[+$24.8, +$1,150.9]**；
NO 0.50-0.70 的 total CI **[-$1,501.8, -$7.3]**、residual
**[-$1,859.6, -$388.0]**。目标自己的 **0.50-0.70** 首腿有正 pair
lock，但 residual 把锁利全部吃回去；这比任何外部观点都更直接地说明
“更多 merge 不等于更安全”。目标 0.80-0.90 的正 total 则主要是
residual/结算，和我们的 low85 carry 同向，而不是目标式 merge engine。

把同一首腿定义扩到全部 **65 个 24h 活动窗**（21,519 个可定位首腿、
5,030 个 event）后，结论需要更精确：NO 0.80-0.90 total
**+$4,537.3 / 1.706c、6/6 月正**，其中 0.85-0.90 **+$4,094.4 /
2.904c、6/6 月正**，而 0.80-0.85 只有 **+0.354c**；NO 0.50-0.70
total **+$2,381.4 / 0.725c**、pair lock **+$2,273.0**、residual
**+$108.4**，5/6 月正但事件 CI **[-$302, +$5,043]** 跨零。也就是说，
**0.50-0.70 不是必亏**，而是“低单位 edge、靠 pair lock 和少数月份”
的结构；最近 8 窗的负 total 是样本特例。未配对 NO 0.80-0.90 为
**+4.061c / 6/6 月正**，配对的同带只有 **+1.047c**，配对/补腿确实
消耗 leg edge。目标 leg-level sleeve prior 更高（low 0.80-0.85/24-48h
**+9.61c、6/6 月**；q 0.85-0.90/3-12h **+12.31c**），差额就是补腿、
pair lock 和库存管理成本；不能把 leg-level edge 当成 merge 策略收益。
这两个 prior 是 **clean single-leg NO 的逐笔结果**，不是配对条件 P&L，
不能和上表直接混算。

证据：`data/research/end_horizon/target_no_favorite_band_2026-10-28/`。
全 24h 证据：`data/research/end_horizon/target_activity_band_2026-10-28/`。

### 20.6 本轮新增来源

- <https://github.com/abelianbee/isobar>
- <https://github.com/newprojectspw/pulsearb/pull/122>
- `scripts/target_residual_robustness.py`
- `data/research/end_horizon/target_residual_robustness_2026-10-28/README.md`
- `scripts/target_no_favorite_band.py`
- `data/research/end_horizon/target_no_favorite_band_2026-10-28/README.md`
- `data/research/end_horizon/target_activity_band_2026-10-28/README.md`
