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

来源：<https://news.ycombinator.com/item?id=47416315>

### 2.2 美元 P&L 本身说明不了统计显著性

HN 用户 `jbowz` 对 Kacho 的评论：约 `$5k` 的实现盈亏本身信息量很小；
更有信息量的是 fill count 和每笔成交相对买入价的平均 edge。做市 edge
通常小且频繁， modest sample 就可能跨过 95% 线；同样 P&L 的方向性记录
则很少能做到。

来源：<https://news.ycombinator.com/item?id=48994970>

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

## 6. 对当前策略的含义

1. **目标不是“全靠 merge”。** 目标长期结构中 pair lock 约
   `+$79.6K`，但 residual 约 `+$85.6K`、仅 YES 约 `−$137.7K`、仅 NO
   约 `+$6.0K`，总净额约 `+$33.5K`。它是“高完成率配对 + 残腿选择 −
   裸腿成本”，不是单腿默认亏所以可以忽略。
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

## 7. 当前决策

- 主候选不变：**low85 at-cap 3c（b250_atcap3c）**。
- broad YES 只保留为风险优先研究候选，不注册 live/profile。
- 不上真钱、不上杠杆。
- 继续等 72h（`2026-10-30T15:26:42Z`）和 120h
  （`2026-11-01T15:26:42Z`）paper gate；不重启 PID 73832。
- 在 broad/目标式 pair engine 进入前向之前，先修复“首腿已合并后旧补腿
  挂单仍成交”的执行风险，并验证实际钱包的 merge 路径。
