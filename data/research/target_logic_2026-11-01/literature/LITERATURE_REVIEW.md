# 外部研究综述：目标交易逻辑与新回测约束

- **检索日期：** 2026-11-01
- **检索方式：** arXiv API，9 组查询，去重后 94 条记录；按相关性选 17 篇。
- **证据级别：** 摘要级检索 + 本地项目证据交叉；未把摘要结论当作全文级证明。
- **用途：** 约束新策略设计，不是给旧策略背书。

原始检索结果保存在 `arxiv_*.xml`，结构化书目在 `SOURCES.tsv` / `SOURCES.json`。

---

## 1. 最直接的结论

外部研究支持我们把目标建模为**状态依赖的库存/配对问题**，而不是静态价格带策略：

1. 预测市场的做市与普通股票做市不同，必须同时控制**库存风险**和**结算风险**；最优报价依赖库存、市场信念、距结算时间和风险厌恶程度。[1]
2. 库存做市的理论核心是：报价随库存偏移，目标不是每笔都赚，而是在有限期限内最大化风险调整后的终端财富。[4][5]
3. 配对/complete-set 套利不是无条件的：只有在**深度可执行、协议支持、资金可回收**时才接近无风险；单腿成交后仍有完成风险和资本锁定。[6][7]
4. 天气预测市场的价格本身可能比公共天气预报更准；不能假设“我们有天气模型”就自动有 alpha。[2]
5. Polymarket 天气市场存在**时变的 favorite-longshot bias**：远月 longshot 可能被高估，临近结算的最后 1–12 小时 favorite 可能被高估；简单按价格带买 NO 不够。[3][9]
6. 预测市场回测必须使用事件驱动、maker/taker、手续费和结算建模；忽略这些会系统性高估策略。[8]
7. Polymarket 公共盘口推断的交易方向与链上真实方向只有约 59% 一致；微观结构研究必须尽量用链上 OrderFilled，而不是只看公共 tape。[10]
8. 逆向选择和成交概率会显著改变回测结果；忽略 adverse fills 会夸大短期做市收益。[11][12]

---

## 2. 与目标逻辑的对应关系

### 2.1 目标像库存做市，而不是“预测温度”

[1] 的预测市场做市框架把市场价视为潜在信念扩散的条件概率，做市商选择 bid/ask 以最大化终端财富，同时惩罚 mark-to-market 库存风险和结算时的剩余仓位风险。最优报价随库存、市场信念、时间和风险厌恶变化。

这与目标的行为高度一致：

- 目标不是只买一个方向；
- 它在同一事件的多 bucket 中保留 YES/NO 库存；
- 它用小单、被动报价、慢速补腿；
- 它用 merge/conversion 回收或重塑库存；
- 它的 P&L 不是单笔方向判断，而是库存路径的结果。

因此，**“同一个价格在不同库存状态下含义不同”不是我们的主观解释，而是库存做市理论的自然结论。**

### 2.2 Pair lock 是条件套利，不是无风险套利

[6] 研究逻辑相关合约的组合套利，强调必须用深度感知的可执行组合，而不是只看 payoff 恒等式。[7] 进一步区分了 payoff-space no-arbitrage 和 protocol-executable no-arbitrage：Polymarket 的 NegRisk 只支持 NO→YES 方向，资本锁定和库存回收会改变套利是否真的可执行。

对我们的含义：

- YES+NO ≤1 的 pair lock 只有在两条腿都能成交、且 merge/conversion 可执行时才是锁价；
- 第一腿成交后，第二腿未完成就是裸库存风险；
- merge 是资本回收，不是 alpha；
- conversion 是价值中性的库存转换，不应单独当作收益来源；
- 回测必须把“未完成配对”的残腿成本和资本占用算进去。

这直接支持我们不再把 `merge` 或 `pair lock` 当作免费钱。

### 2.3 天气市场：市场本身可能是更强的预测器

[2] 用 Kalshi 五年数据比较市场隐含预报和公共天气预报，发现市场在 7 个城市中的 6 个优于最佳单一公共预报 NBM，且在首个交易小时就领先，之后公共预报向市场靠拢。

对我们的含义：

- 不能假设“天气模型比市场准”；市场可能已经吸收了更及时的预报；
- 残腿选择如果只依赖公共天气模型，很可能没有 alpha；
- 更合理的特征是**市场隐含分布 + 公共预报变化 + 时间到结算 + 订单流**，而不是单一 fair value；
- 目标 residual 的尾部收益可能来自市场微观结构/相对价值，而不一定是天气模型。

### 2.4 Favorite-longshot bias 是时变的

[3] 研究 Polymarket 日最高温市场，发现：

- longshot 高估主要出现在较远期限；
- favorite 高估在最后 1–12 小时更强；
- 简单的概率重校准没有显著收益；
- Buy-NO 的主要定价错误集中在 favorite 端。

[9] 在更大样本上发现低价格买入长期亏损、高价格买入小幅盈利，但结果对“按合约还是按父事件分组”敏感。

对我们的含义：

- 不能用一个固定的 NO 价格带概括天气市场；
- 同一 NO 价格在远月/近月、不同事件结构下含义不同；
- 目标在 24–48h 窗口交易，恰好处于 longshot/favorite bias 转换的区域；
- 新策略应把**距结算时间**和**事件分组**作为核心状态，而不是只按价格分桶。

### 2.5 校准是条件性的

[13] 用 3.53 亿笔交易、42.9 万个二元合约发现，预测市场价格的校准随领域、距结算时间和交易规模变化；政治市场有持续 underconfidence，但天气/其他领域不同。

对我们的含义：

- 不能把市场价格直接当作全局概率；
- 校准模型应按领域、时间、交易规模、事件类型分层；
- 目标 residual 的选择可能是“条件校准 + 相对价值”，不是简单方向预测。

### 2.6 逆向选择和回测偏差

[11] 表明，成交概率和 adverse fills 会显著影响做市策略的回测；忽略它们会严重高估短期策略。[12] 研究限价单放置、流动性不平衡和延迟，指出知情流和延迟会侵蚀报价优势。

对我们的含义：

- 历史 print 穿透虚拟 bid 不等于真实成交；
- 必须使用 arrival proof、队列压力、partial fill、cancel/replace 延迟；
- 必须报告 post-fill markout 和 adverse selection；
- 旧 q8590 的历史正收益在 arrival proof 后大幅缩水，与这些研究一致。

### 2.7 Polymarket 微观结构数据质量

[10] 用 300 亿条盘口事件和链上成交记录研究 Polymarket，发现：

- longshot spread premium；
- 深度曲线比 top-of-book 更均匀；
- 公共盘口推断的交易方向与链上真实方向只有约 59% 一致；
- 需要链上 OrderFilled 事件才能可靠研究微观结构。

对我们的含义：

- 我们现有 tape 的交易方向、成交归属和队列位置可能有测量误差；
- 新回测应优先使用链上成交/订单事件；如果只能用公共 tape，必须标注方向误差和覆盖限制；
- 不能把“print 发生”直接当成“我们的订单成交”。

### 2.8 预测市场回测框架

[8] 提出 PredictionMarketBench：事件驱动回放、maker/taker 语义、手续费、结算、可复现轨迹；基线显示 naive agent 会被交易成本和结算损失打败。

对我们的含义：

- 新回测应按事件组织，而不是按日历窗口；
- 必须模拟 maker/taker、手续费、结算和资本占用；
- 应冻结 episode、数据和代码版本；
- 结果要包含失败轨迹，而不是只报告正收益。

---

## 3. 对目标函数的新约束

外部研究支持以下目标函数形式，但权重仍需用目标行为估计：

```text
maximize E[
    terminal cash
    - lambda_inventory * inventory_risk
    - lambda_settlement * residual_settlement_risk
    - lambda_capital * capital_lockup
]
subject to:
    pair cost <= 1 for completion
    completion probability >= threshold
    time-to-resolution in [24h, 48h]
    size <= 5 shares per order
    event/city/residual caps
```

关键不是公式本身，而是：

- **库存状态是状态变量；**
- **结算风险是终端风险；**
- **资本锁定是机会成本；**
- **完成概率是可估计的，不是事后才知道；**
- **价格带只是结果，不是策略定义。**

---

## 4. 文献没有回答的问题

1. 目标的真实风险厌恶系数和库存惩罚权重；
2. 目标的 residual 选择是天气 nowcast、市场相对价值，还是尾部运气；
3. 目标在 Polymarket 的队列位置、撤单速度和真实成交概率；
4. 目标的 5 股小单是否只是资金约束，还是刻意的 adverse-selection 控制；
5. 目标在 2026-08-05 后停止 SELL 的原因；
6. 目标策略在 forward regime 中是否持续。

这些必须用本地事件级数据和前向 paper 证据回答，不能靠文献推断。

---

## 5. 对新策略设计的直接影响

新策略不应是“NO 0.50–0.70 / 0.80–0.90 价格带”的另一个变体，而应是：

1. **事件级状态机**：库存、pair cost、完成概率、时间、事件暴露；
2. **双边第一腿**：允许 YES-first 和 NO-first；
3. **条件化补腿**：只有 pair cost ≤1 且完成概率足够时才报第二腿；
4. **残腿风险预算**：按 event/city/condition 限制，而不是只看总 exposure；
5. **资本周转目标**：报告 P&L per dollar-day、merge/buy、平均资本占用；
6. **决策时因果**：只用当时可见的盘口、成交、预报和市场隐含概率；
7. **事件级 bootstrap**：以 city-date event 为重采样单位；
8. **失败优先报告**：覆盖、配对、残腿、markout 不过就拒绝，不做事后价格带补救。

---

## 6. 参考来源

1. Feil, D.; Nendel, M. *Optimal Market Making in Prediction Markets.* arXiv:2607.17991, 2026-07-20. https://arxiv.org/abs/2607.17991
2. Crosier, A. W. *Prediction Markets Beat the Weather Forecast on Tomorrow's High Temperature.* arXiv:2609.23969, 2026-09-21. https://arxiv.org/abs/2609.23969
3. Qiu, S.; Qiu, H. *Time-Varying Favorite-Longshot Bias in Polymarket Weather Markets.* arXiv:2610.13593, 2026-10-09. https://arxiv.org/abs/2610.13593
4. Feys, F. M. V. *Avellaneda-Stoikov and Cartea-Jaimungal as One Framework.* arXiv:2606.01477, 2026-05-31. https://arxiv.org/abs/2606.01477
5. Guéant, O.; Lehalle, C.-A.; Fernandez Tapia, J. *Dealing with the Inventory Risk.* arXiv:1105.3115, 2011-05-16. https://arxiv.org/abs/1105.3115
6. Shi, H.; Zhai, D. *Combinatorial Arbitrage in Prediction Markets.* arXiv:2610.23517, 2026-10-16. https://arxiv.org/abs/2610.23517
7. Gebele, J.; Mutzel, T.; Matthes, F. *Executable Arbitrage and Market Efficiency in Prediction Markets.* arXiv:2608.00666, 2026-08-01. https://arxiv.org/abs/2608.00666
8. Arora, A.; Malpani, R. *PredictionMarketBench.* arXiv:2602.00133, 2026-01-28. https://arxiv.org/abs/2602.00133
9. Cardozo, M.; Rivero-Wildemauwe, J. I. *The Favorite-Longshot Bias in Prediction Markets: Evidence from Polymarket.* arXiv:2609.12878, 2026-09-11. https://arxiv.org/abs/2609.12878
10. *The Anatomy of a Decentralized Prediction Market: Microstructure Evidence from the Polymarket Order Book.* arXiv:2604.24366, 2026-04-27. https://arxiv.org/abs/2604.24366
11. Lalor, L.; Swishchuk, A. *Market Simulation under Adverse Selection.* arXiv:2409.12721, 2024-09-19. https://arxiv.org/abs/2409.12721
12. *Limit Order Strategic Placement with Adverse Selection Risk and the Role of Latency.* arXiv:1610.00261, 2016-10-02. https://arxiv.org/abs/1610.00261
13. Le, N. A. *Decomposing Crowd Wisdom: Domain-Specific Calibration Dynamics in Prediction Markets.* arXiv:2602.19520, 2026-02-23. https://arxiv.org/abs/2602.19520
14. Guéant, O. *Optimal market making.* arXiv:1605.01862, 2016-05-06. https://arxiv.org/abs/1605.01862
15. Zhai, D. *Public Trader Identity: Adverse Selection and Return Predictability.* arXiv:2608.04373, 2026-08-05. https://arxiv.org/abs/2608.04373
16. *Two Models of Event Finality: Functional Alignment, Contestability, and Empirical Comparability on Polymarket and Kalshi.* arXiv:2610.00183, 2026-09-17. https://arxiv.org/abs/2610.00183
17. *Resolution Is Not Settlement, Part II: Protocol Finality and Observed Redemption on Polymarket.* arXiv:2609.15373, 2026-09-14. https://arxiv.org/abs/2609.15373
