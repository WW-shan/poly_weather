# 阶段性结论 (2026-10-13)

> **2026-10-29 修正（实盘抵押物回路，覆盖旧 §51/§54 的 USDC 说法）：**
> 当前 Polymarket 官方文档明确写明，Protocol V2 与 CTF/neg-risk 的
> merge/redeem 都返还 **pUSD**；CTF collateral adapter 会在内部处理
> USDC.e 的包装。旧记录中“merge/redeem 付 USDC、用户不能自行 wrap、
> 必须手动 ramp”已过时。实盘仍每轮读取 pUSD 余额并保留
> `collateral_guard`，但回收资金可直接进入下一轮 BUY，纸面/实盘的复利
> 路径不再是结构性差异。运行时说明以 `docs/LIVE_PIPELINE.md` 为准。

> **2026-10-27 13:0x CST 严格 fail-closed 收尾（当前）：** 结算/报告链剩余
> 静默跳过已改为拒绝坏数据。12:56 CST 全量复扫 raw 11,119 / weather
> 15,249 个 JSON、gt 763,004 / trades 133,258 / books 5,984,075 /
> universe_hist 1,532,102 / p_yes 2,204,432 行，全部 0 bad / 0 duplicate
> key / 0 non-finite / 0 API error / 0 crossed book；canonical B 决策账本
> 0 mismatch / 0 bad event / 0 duplicate fill。37 窗独立审计 **37/37、0
> errors**，聚合结果与冻结 summary 完全一致。12:55 CST B paper 为
> **92 fills / 29 positions**，报价 **91/91 exact**，92 笔成交审计 0 违规
> （62 笔仅能验证 print provenance）；全量回归 **600 passed**。
> `final_audit.py` 仍为 **NOT READY（2 项预期失败）**。本轮未发现新的活跃
> 坏数据，未新增隔离；已刷新 `DATA_QUALITY.json`、当前 parity 快照和
> `CONCLUSION_READY.json`。仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

> **2026-10-27 05:4x CST 最终结算证据清理（历史，见上方 13:0x 收尾）：** 37 窗最终重跑累计修复了
> 残仓 `endDate+3600s` 宽限边界（仅 `strict__b__16`，realized/total 各多计
> **+$4.46869**）、盘中午间权益的过期盘口使用、实时成交 key 的到达证据
> 优先级；审计新增 pair-cap、settle-grace、exact quote-book、resolution
> coverage 和逐周期 fresh-book maxDD。本轮又修复旧 sidecar 只按
> 2026-10-23T16:30Z allow-list 抓取、漏掉 Kuala Lumpur 30C，并进一步发现
> 1958Z 冻结 `settled_cache` 漏掉 Houston 82-83F 的明确 NO winner；新补充
> 覆盖 349/349 个有成交条件，Houston 的 32.63 NO @ 0.83 在 48h/72h
> `b23_oos` 各 +$5.5471。Gamma 原始 winner/closedTime、cache、sidecar、
> frozen endDate 与回放 settled map 已逐项对账；全部 **8,408/8,408** 个
> 回放 settled 条件一致，0 错误。当前证据为
> `data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/`：
> strict 120h **+$1,772.39 / realized 4.299c / total 3.485c / 4-of-4**；
> strict 8 窗 **-$388.68 / realized 0.115c / total -1.964c / total 正窗
> 3-of-8 / maxDD $1,029.67**；strict OOS **-$154.11 / realized 0.089c /
> total -3.606c / total 正窗 0-of-3 / maxDD $679.09**；48h 8 窗
> **+$1,015.40 / 5.130c /
> 7-of-8**、OOS **+$307.03 / 7.184c / 3-of-3**；72h 8 窗 **+$1,168.96 /
> 5.906c / 7-of-8**、OOS **+$332.64 / 7.783c / 3-of-3**。37/37 独立审计
> 0 错、4,515 maker fills、现金对账全过；两个窗口重跑逐字节一致。06:58
> CST 活跃 tape 全量语义复扫 0 错误；canonical B paper 决策账本为
> **0 real/stale mismatch、0 bad event、0 duplicate fill**（仅 1 组浮点
> 舍入），其他研究臂的 3,210 个历史重复组已单独标为非决策证据，2 个无
> events 的空账本已移入隔离区；8 个后写入错误缓存已隔离（最后 3 个来自旧
> adjudicate 进程，已用新代码重启），p_yes 账本按加载器
> 语义去掉 3,200,308 条重复行。全量回归 **550 passed**。旧 resolutionfix
> 证据隔离到
> `_quarantine_2026-10-27/pre_settlementfix/`，更早 gracesettle 在
> `_quarantine_2026-10-27/pre_resolutionfix/`，tickprovenance 在
> `_quarantine_2026-10-27/pre_gracesettle/`；
> 旧 1x B paper 账本隔离到 `_quarantine_2026-10-27/pre_queue_mult_1x/`，
> 新 B paper 以 `queue_mult=2.0` 从空账本启动且 parity 通过；06:42 CST 已有
> **3 笔前向成交**，独立 fills 审计 0 违规，`final_audit` 只剩 forward gate
> 和 CONCLUSION_READY 两项失败。仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

> **2026-10-27 01:30 CST 证据清理（历史，已被 grace-settle 替代）：** 37 窗 B 历史证据已从同一冻结
> 磁带重跑。最终 cutoff 残仓 payout 现在进入运行末 `cash`；maker fill 的
> quote tick 不再复用本周期最后一行的值。独立审计新增现金对账，37/37
> 通过；经济字段 37/37 不变，23/37 窗口 `cash` 修正 $50.21–$3,365.36。
> 该轮证据为
> `final_audit_2026-10-27_frozen_tickprovenance/`，现已被
> resolutionfix 证据替代并隔离 tickprovenance 到
> `_quarantine_2026-10-27/pre_gracesettle/`。全量回归
> **509 passed**。仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

> **2026-10-26 16:31 CST 门禁复核（历史）：** 10-23/10-24/10-25 已分别达到
> **159/159、135/135、30/30**；LA 58-59F 于 16:19 CST closed No=1，
> winner 与 `settled_cache` 一致，post_settle final marker 为 ACCEPTED（6/6）。
> `final_audit.py` 因此为 **NOT READY（supervision + CLOB registration
> probe 失败）**；settlement coverage 已全部通过；
> `verdict_preflight.py` 为 NOT READY（supervision、当日 prereg、CLOB probe），
> `batch_summary.py` 的 FINAL-GATE 显示 READY，但其 sym/vg 来源是 legacy
> `data/shadow` / `shadow_vg`（`audit_fills.py` 分别 166 / 156 组 oversize），
> 不是干净 B gate；CONCLUSION-READY 为
> **no: criterion 1 direction not consistent（10-21、10-22）**。
> 仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

> **2026-10-26 13:4x queue parity 发现（历史，已修复）：** 37 窗 B 证据使用
> **`queue_mult=2.0`**，但当时的 B paper PID 88917 启动时没有 `--queue-mult`，
> 实际是旧默认 **1.0**。该进程和账本已停止并隔离到
> `_quarantine_2026-10-27/pre_queue_mult_1x/`；新 B paper PID 84492 从空账本
> 以 `queue_mult=2.0 / config_version=2` 启动，报价计划 parity exact，
> `paper_config_ok=true`。旧 mixed-config 样本不能并入新 gate。

> **2026-10-26 paper-arrival 修复（历史）：** 在 causal tick、报价/结算
> 顺序和同周期合并时序之后，又修复了 sweeper 迟到成交的 paper 可见性。
> 8 个独立 fill sweep（27 条 payload fill）可证明晚于成交 2 小时且实时
> `trades.jsonl` 未捕获；paper 会丢弃。严格 120h 为
> **+$1,772.39 / 4.299c / 4/4 正 / 1,794 fills**，严格 8 窗 total
> 当时为 **-$384.21 / 3/8 正**（最终 grace-settle 为 **-$388.68**），
> 严格 OOS **-$154.11 / 0/3 正**；48h OOS 为
> **+$301.48 / 7.054c**，72h OOS 为 **+$327.10 / 7.653c / 98.42%–100%
> coverage**。旧 tickcausal 目录隔离到 `pre_paper_arrival/`，该版
> tickprovenance 目录随后隔离到 `pre_gracesettle/`；独立审计
> **37/37 audited, 0 errors**，4,515 笔成交因果 tick 全部一致且 0 笔违反
> 2h 可见性。采集器现在写入 `ingest_ts`。仍 **NO-GO、不上真钱、不上杠杆、
> 不改参数**。

## 1. 数据通道已打通

本机 `*.polymarket.com` 直连全部超时/DNS 污染。经 `127.0.0.1:10808` SOCKS5 代理后
**gamma / clob / data-api 三个 API 全部可用**，包括 CLOB 全深度盘口与批量 `/books`。
数据层见 `scripts/pmlib.py`。

## 2. 目标账户 = 天气市场做市商

`0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D`：总盈亏 **+$38.2K** / 总交易量 **$4M** / 净收益率 **0.96%**。

行为特征(19 小时、7897 条记录)：

- **100% 只买(0 卖)**，同档位 Yes/No 两腿都买
- 两腿成本之和 < $1 时立刻 `MERGE` 换回 $1，锁定差价
- 中位单笔 **5 股 / $2.5**，**4.6 笔/分钟**，覆盖 690 个市场
- 日均买入 **$18k**，占天气市场成交额的 **1.24%**

## 3. 手续费结构决定了只能做 maker

天气市场 `feeSchedule = {rate: 0.05, takerOnly: true, rebateRate: 0.25}`

- **taker 收 5%**（还有价差）→ 吃单套利恒亏
- **maker 免费**，且有 25% 手续费返佣
- 另有做市奖励：`rewardsMinSize` 多为 20~50 股，`rewardsMaxSpread` 多为 4.5¢

## 4. Edge 实测（真实 CLOB 盘口，1803 个可报价档位）

| 口径 | 中位 | 均值 | ≥2% | ≥5% | ≥10% |
|---|---|---|---|---|---|
| 全部档位 | 3.00% | 12.26% | 1095 | 600 | 369 |
| **真实性过滤后**<br>(spread<20% + vol24>$50 + 深度≥20) | **1.00%** | 2.17% | 181/471 | — | — |

**关键**: 宽价差档位几乎全是「两腿都只挂 1¢ 低球单」的死市场，会成交的只有
一文不值的那一腿 —— 这是**逆向选择陷阱**，不是套利。`quote_engine.py` 已内置
一致性过滤（`yes_mid + no_mid ≈ 1`）剔除这类假 edge。

## 5. Edge 的分布规律

**按流动性**：

| 流动性 | 档位数 | 价差中位 | 日成交量中位 |
|---|---|---|---|
| <$100 | 61 | 7.00% | $1 |
| $100-1k | 393 | 3.70% | $30 |
| **$1k-10k** | 999 | **1.50%** | $152 |
| >$10k | 34 | 2.50% | $1,477 |

**按档位价格**：5-50¢ 区间价差最宽(4%)；接近 0/1 的档位被压到 1%。

**按距结算**：>48h 的市场价差 3%、但成交量只有 $15；<6h 的价差 1.6%、成交量 $1,265。

## 6. P&L 模型

双边挂单，两腿都成交 → MERGE 锁 `spread`；只成交一腿 → 单边库存，期望亏 `spread/2`。

```
EV = s · spread · ( r − (1−r)/2 )       盈亏平衡 r = 1/3
```

| 资金 | 日名义成交 | 日净利 | 日收益率 |
|---|---|---|---|
| $10,000 | $13,974 | $204 | 2.04% |
| $30,000 | $13,974 | $204 | 0.68% |
| $100,000 | $13,974 | $204 | 0.20% |

反推目标账户：净收益率 0.96% ÷ 中位价差 ~2% ⇒ **r ≈ 0.6~0.7**。

## 7. 还没解决的

- **r 的真实值**：正在用 `recorder.py` + `fill_model.py` 实测。初测样本下
  「被动挂在最优价」的成交率极低(0.016 次/档位/小时)，与目标账户的 0.5 次/档位/小时
  差 30 倍 —— 强烈提示**目标账户是靠「报价改善」(比最优价多挂 1 tick 抢队列)拿成交的**，
  这也解释了为什么他能在薄盘里做到 4.6 笔/分钟。
- **实盘验证**：需要非受限地区账户 + USDC，用小额真实挂单测 r。

## 8. 结论

策略机制清晰、edge 真实存在，但**净利润率只有 1% 量级**，属于高频薄利生意：

- 值得做的条件：能拿到 maker 零手续费 + 有做市奖励 + 资金 ≥$10k + 有稳定低延迟通道
- 致命风险：**逆向选择**（只在亏钱那腿成交）。报价引擎的过滤逻辑和库存风控是生死线

---

# 补充结论 (2026-10-14) —— 上一版的「致命矛盾」已解决

## 9. 关键修正: 成交有两个渠道, 互补撮合才是主渠道

上一版把「打到买价的 SELL 成交」当成唯一成交来源, 导致 26 分钟全市场只有 23 笔、
和目标账户 ~120 笔对不上。逐 tx 对账后发现真实机制:

Polymarket 的 neg-risk 市场里, 挂在 **Yes 上的买单**不仅能被「卖 Yes」打到, 还能被
**买入 No 的 taker** 通过铸币配对吃掉 —— taker 付 p 买 No, 我们的 Yes 买单在 y,
只要 **p ≥ 1 − y** 交易所就铸 1 个完整组合: taker 拿 No, 我们拿 Yes。反向同理。

对目标账户 20 个主力市场逐笔对账(798 笔归类):

| 渠道 | 笔数 | 占比 | 判定依据 |
|---|---|---|---|
| **互补撮合** (taker 买对侧) | 534 | 67% | 成交价 p 与他的挂单价满足 p ≈ 1 − y, 92% 吻合到 1¢ 内 |
| 直接成交 (taker 卖到买价) | 90 | 11% | 成交流 SELL 行, 价格=他的买价 |
| 未归类 (大单混扫/多档均价) | 174 | 22% | 平均价导致价格关系模糊 |

- 成交流每行 = 一个 taker 成交, **maker 方的成交不会单独出行**; 他的 60 笔里只有 9 笔
  带他钱包(他主动吃单), 其余 51 笔都是「别人的 taker 行」—— 通过 tx hash 精确对上。
- 单一报价档被整笔吃的比例: 他吃到的份额 / 该笔 taker 单 size 中位数 **0.95**
  (天气簿很薄, taker 小单基本只对上一个 maker)。
- **含义**: 报价引擎只要挂在对的价位, 曝光面远大于「等别人砸盘」—— 任何方向的
  taker 流都可能吃我们的挂单。fill_model.py 已按双渠道重写。

## 10. 数据基础设施修复 (上一版数据稀疏的根因)

1. **stale universe bug**: 采集器复用事件缓存, 08:41 启动时 1469 个档位里 585 个
   已经结束(当日市场已结算) —— 采的是死市场, 当然没成交。recorder/sweeper 现在
   强制刷新事件并每 30 分钟滚动 universe(当日市场会换日)。
2. **全局成交流不可靠**: 对 12 个市场做 20 分钟基准对账, 头部轮询+翻页的
   全球成交流**覆盖率仅 49%** (34/69)。已改为双轨:
   - `recorder.py`: 全局头高频轮询(实时层, 用于影子盘即时反应)
   - `sweeper.py`: 逐市场全量拉取(完整层, gt.jsonl, 权威口径, ~8min/轮)
3. 进程跨轮存活: 用 `start_new_session` 脱离会话进程组, 三个常驻进程
   (recorder/sweeper/shadow)已稳定运行。

## 11. 天气风控层 (上线)

- `scripts/weather.py`: Open-Meteo 直连(无需代理), 49 城坐标已核对;
  每档输出 p_yes(正态, σ=1.2°C); **当日已观测极值** 会把档位钉死为 0/1。
- 首轮标注: 700 档中 dead(p_yes<2%) 304 个, locked(>98%) 51 个, 争夺中 345 个。
- 风控规则(quote_engine `min_p_side=0.02`): **只挂胜方腿** ——
  必输腿的垃圾单不接(单边库存里, 停在赢面那腿可以 $1 兑付, 停在输面那腿直接归零)。

## 12. 影子交易引擎 (上线)

`scripts/shadow.py`: 每 90s 一轮 —— 按最新盘口+天气概率生成报价(edge 排序、敞口上限 $2000),
cancel/replace 生成订单区间; 用真实成交流(gt 完整层 + 全局实时层)回放撮合:
- SELL 打到买价 → 成交; 对侧 BUY 且 p ≥ 1−y → 铸币成交;
- 双边≥min 即时 MERGE 记 realized; 市场关闭后用 gamma outcomePrices 结算兑现。
- 状态在 `data/shadow/`, `scripts/status.py` 一条命令看全局。

## 13. r 的当前估计 (初步, 样本小)

55 分钟有效覆盖(有盘口+有成交的重叠窗口), improve1 口径:

| 口径 | fills/bkt/h | sh/bkt/h | r |
|---|---|---|---|
| join | 0.29 | 8.4 | 0.09 |
| improve1 | 0.34 | 9.0 | 0.10 |

对比目标账户 ≈1.4 fills/bkt/h、r≈0.6~0.7 —— 还差 4~6 倍, **但样本还远不够**:
旧窗口的成交流有 49% 覆盖率的污染, 干净窗口只有 15 分钟。继续积累后重测
(`python3 scripts/status.py` 内嵌 r 估计)。

预期 r 会随窗口增长而上升(第二次腿成交需要时间); 若稳定在目标账户半值以下,
需要复核: 报价深度(1 tick vs 更激进)、宇宙选择(集中到高流量档位)。

---

# 第二轮补充 (2026-10-14 上午)

## 14. 天气层校准 (对已结算市场回归)

用 14 天 430 个已结算温度事件, 对比 Open-Meteo 历史日极值与实际胜出档位:

- **档位语义确认**: `X°C` = 四舍五入到 X(±0.5 窗口), `X or below/higher` = 单边阈值。
- **站点 vs 网格系统性偏差**: 全样本中位 +0.2°C, 但**逐城市差异显著**:
  东京 +1.60、台北 +1.57、深圳 +1.39、首尔 +0.97、上海 +0.95、圣保罗 +1.00
  vs 赫尔辛基 −1.60、米兰 −1.23、华沙 −1.21、慕尼黑 −1.14。
- **离散度**: 全局 sd ≈ 1.53°C(此前用 σ=1.2 明显偏窄) → 现在 σ 取逐城市 sd(下限 0.8)。
- 偏差表落在 `data/weather/bias.json`(`scripts/calibrate_weather.py` 可重跑)。
- 校准后 p_yes 与市场中间价的对齐: 全样本 |p−mid| 中位 **0.05**;
  深度死档(p<2%)市场中间价中位 0.009、差 0.008(高度一致)。

## 15. 保守风控: 两个"意见"都同意才挂腿

校准暴露出网格模型和市场(含实况观测)偶发 2°C 级分歧(如东京当日)。
quote_engine 现在要求 **天气模型与市场中间价同时** 认为某腿能赢才挂:

```
allow_yes = min(p_wx, mid) >= 2%
allow_no  = max(p_wx, mid) <= 98%
```

买到一个真死的腿是唯一会造成实质亏损的错误, 这条规则把该风险降到两个独立
信号同时犯错的概率。

## 16. 影子盘首批实绩 (09:05–09:30, 25 分钟)

| 指标 | 值 |
|---|---|
| 轮次 | 19 |
| 成交笔数 | 77 |
| MERGE 组数 | 61 组 |
| realized | **+$0.50** (单组均 3.1% 价差) |
| 敞口 | 576 股 / $271 成本 |
| MTM(市场中间价) | −$6.98 |
| MTM(天气模型) | +$33.72 |

- 成交验证: 抽样核对通过(taker 买 Yes @0.337 → 我们挂 No @0.681 铸币成交, 0.337 ≥ 1−0.681 ✓)。
- 已确认首个 MERGE 回路可用; 结算路径已离线预演(CLOB `/markets/<cid>` 的
  `tokens[].winner` 才是可靠结算源, gamma 的 condition 过滤不可用)。
- 两个 MTM 口径的差额 = 天气模型 vs 市场的分歧, 也是后续要监控的核心指标:
  若 eq_mkt 持续为负而 eq_wx 为正, 说明我们系统性买在市场不认可的一侧。

## 17. r 的最新进展

improve1 口径 r: 0.10 (55min 覆盖) → **0.21** (数据翻倍后)。仍随覆盖窗口增长,
继续收敛中。目标账户 19 小时窗口的**实测 r = 0.46**(668 个有成交市场, 307 个双腿),
盈亏平衡 1/3 —— 参照系明确。

---

# 第三轮补充 (2026-10-14 09:40)

## 18. 机制与会计全部对上

| 检查 | 结果 |
|---|---|
| 影子盘逐笔审计(`audit_fills.py`) | 112 笔成交, **0 违规**(每笔都能对上真实成交流的价格关系 + 当时确有报价存活) |
| 成交渠道 | mint 互补 88% / 直接砸价 12% —— 与目标账户观测(67~90%)一致 |
| MERGE 回路 | 113.4 组, 平均每组 **+1.63%** |
| 外部校准 | 目标账户 5.1 笔/分钟 vs 我们 3.2 笔/分钟(量级相符) |
| r 进展 | 0.10 → 0.21 → 0.238 → **0.256**(improve1, 随覆盖窗口持续上升) |

## 19. 修正的 bug / 结构性发现

1. **tick 尺寸**: 一半市场的 `orderPriceMinTickSize = 0.01`(不是 0.001)。
   报价/填充模型已改为按市场 tick 计算 improve。修正后 r 从 0.238 → 0.256(1 tick=1¢ 的市场更容易被吃到)。
2. **做市奖励不存在**: CLOB 市场对象 `rewards.rates = None`; 12000 个采样市场中仅 38 个天气相关
   且额度极小。**气温档位市场没有流动性奖励**, 收益只能来自价差 + 25% maker 返佣。
3. **敞口上限**: 原来只约束新挂单, 未计入已有库存 → 已改为「库存成本 + 新挂单 ≤ $2000」。
4. **配对补全例外**: 持有单边库存时, 允许挂另一腿(即使概率门控拦着), 条件是
   `平均成本 + 新价 < 1 − min_edge` —— 这种配对是**无风险**的, 不该被风控误伤。
5. **实时成交流仍不完整**: 全局 head 轮询近期只覆盖天气流的 ~15-20%
   (之前测的 49% 也偏低)。影子盘的成交主要靠 sweeper 的权威层回填(5~10min 延迟);
   实盘应改用 CLOB WebSocket 订阅。

## 20. 当前账本 (09:40, 运行 ~35 分钟)

```
fills 112 (88% mint)   merged 113.4 sets   realized +$0.98 (1.63%/set)
open inventory 349 Yes($70) + 508 No($330) in 67 buckets
equity(market mid) -$0.22      equity(weather model) +$90.52
```

两个标记口径的差额 = 天气模型与市场的分歧。结算(每晚 20:00 CST 前后)会给出裁决:
若天气模型系统性正确, equity_wx 会兑现; 若市场更准, 则要收紧概率门控(提高 min_p_side
或直接以市场中间价为准)。**这是下一个必须观察的节点。**

## 21. 实盘执行层 (4e) 代码就绪

`scripts/live.py`:
- py-clob-client 0.34.6 经 SOCKS5 代理连通性已验证(`get_ok` / `get_server_time` / `get_tick_size` / `get_neg_risk`);
- 默认 dry-run(打印下单意图); 真实下单需要 `--live --confirm-live` + `PRIVATE_KEY` / `POLY_FUNDER`;
- MERGE 通过 CTF `mergePositions`(已实现, 未在链上实测);
- 尚缺: 非受限地区账户 + USDC 充值 + 小额真机验证 + 用真实持仓替换纸面库存作为风控输入。

---

# 第四轮 (2026-10-14 09:45) —— 「r < 1/3」警报解除：那是右删失偏差

## 22. 决定性对照：同口径下我们与目标账户轨迹一致

之前 `fill_model.py` 测出的 r≈0.25（对照盈亏平衡 1/3）看起来是致命信号。**这是测量偏差，不是策略问题。**

原因：r = P(双腿成交 | 至少一腿成交)。**配对需要数小时**。我们只观测了 1~2 小时，
那些「刚刚才成交第一腿」的档位被算成「单腿」，把 r 系统性拉低。目标账户的 0.46/0.52
之所以高，只是因为它的观测窗口是 13.7~19 小时。

**把同一个估计量同时套到两个账户的 realized 成交上**（`scripts/target_r.py`）：

目标账户（已验证 +$38.2K，4061 笔，13.7h）的 realized r 随观测窗口：

| 窗口 | 0.2h | 0.5h | 1h | 2h | 4h | 8h | 20h |
|---|---|---|---|---|---|---|---|
| 目标 r | 0.000 | 0.039 | 0.140 | 0.200 | 0.295 | 0.428 | **0.519** |

去掉右删失（只看「首腿成交已满 W 秒」的档位）：目标 r ≈ **0.47~0.51** —— 这才是真实配对率。

我们的影子盘（realized，同估计量）：

| 窗口 | 0.2h | 0.5h | 1h |
|---|---|---|---|
| 目标 r | 0.000 | 0.039 | 0.140 |
| **我们 r** | **0.062** | **0.132** | **0.213** |

**在相同观测窗口下，我们的 realized r 始终 ≥ 目标账户**。所以：
- 「r < 1/3 ⇒ 策略亏钱」的结论**撤销**；
- 真实 r ≈ 0.5（目标口径），远高于盈亏平衡 0.333；
- 我们的短窗口数字会随采集时长自然抬升，不需要改策略。

`scripts/status.py` 已内置这条同口径对照，`scripts/target_r.py` 可单独重跑。
`fill_model.py` 也新增了去删失的 `r_mat` 口径（60m 窗口样本仍小，待数据积累）。

## 23. 当前账本 (09:45, 运行 ~40 分钟)

```
fills 140   merged 165 sets   realized +$3.94
open inventory 991 sh ($433 cost)
equity(market mid) -$11.69     equity(weather model) +$106.22
```

下一步仍是**结算裁决**：等今晚温度市场出结果，看 eq_wx 是否兑现（见 §20）。

---

# 第五轮 (2026-10-14 10:05) —— 天气层三处结构性修正

## 24. 结算源不是城市，是「机场气象站」

逐市场读 `description` 后发现：**几乎每个温度市场都按特定机场/气象台的观测结算**，
不是城市中心网格。例：

| 市场 | 结算源 | 站点 |
|---|---|---|
| Seoul | NOAA | **Incheon Intl Airport** (rksi) |
| Wellington | NOAA | **Wellington Intl Airport** (nzwn) |
| Tokyo | NOAA | **Tokyo Haneda Airport** (rjtt) |
| Hong Kong | HKO | 香港天文台 |
| US 城市 | NOAA | 各机场 (LaGuardia / O'Hare / ...) |

而我们的天气层用的是**城市中心**坐标。首尔市区网格当日最低 9.2°C，仁川机场实测 14°C
—— 差 4.8°C，直接把档位判断打反。

**修正**：新增 `data/weather/stations.json`(49 城 → 站点坐标 + ICAO)，
`city_table()` 用站点坐标覆盖城市中心。用站点坐标重跑校准(`--days 21`, 558 样本)：

| 城市 | 城市中心偏差 | 站点偏差 |
|---|---|---|
| 全局 sd | **1.65** | **1.26** |
| 上海 | +0.95 | **+0.07** |
| 深圳 | +1.39 | **+0.17** |
| 首尔 | +0.98 | **+0.13** |
| 慕尼黑 | −1.14 | **+0.20** |
| 米兰 | −1.23 | **−0.03** |
| 赫尔辛基 | −1.60 | **−0.60** |

系统性偏差大面积塌缩 → **站点坐标确认正确**。

## 25. 美国市场是华氏度、2°F 宽档位

US 市场档位形如 `44-45°F`、`62°F or higher`，此前 `BUCKET_RE` 只认 `°C`，
导致 **219 个(18%) 美国档位完全没有 p_yes，被影子盘整段跳过**。
现已支持：`bucket_bounds()` 把 °F 档位换算成 °C 边界，全模型统一用摄氏度。
修正后标注档位数 835 → **1043**，影子盘报价 222 → 294。

## 26. 直接用 NOAA METAR 实测(就是结算源本身)

`https://aviationweather.gov/api/data/metar?ids=<ICAO>&hours=26&format=json`
返回**结算站点自己的逐时实测**(NOAA)。Wellington 站点实测 = **17°C**，
而 Open-Meteo 网格给 16.4°C —— 市场(17°C 档 90.5%)是对的，我们错了。

三处改进：
1. `run_max/run_min` 改用 METAR 站点实测(缺失时回退 Open-Meteo 逐时)；
2. **锚定**：终值只能单向移动 —— 最高温市场 `mu = max(forecast, run_max)`，最低温反之；
3. **sigma 随白昼收缩**：`sigma_eff = sigma · sqrt(当日剩余比例)`，临近收盘不确定性自然变小。

效果：Wellington 17°C 档 0.30 → 0.42；Tokyo 26°C 档 0.15 → 0.24；当日档位
|模型−市场| 中位数降到 **0.036**。

## 27. 干净重启

旧影子盘库存是用**错模型**(城市中心 + 无 METAR)建的，已归档到
`data/shadow/state_prestationfix_*.json` 并清零重开。新影子盘(10:03 起)使用修正后的
天气层，报价 294 档(含美国 °F 市场)。r 的历史仍保留在 `events.jsonl`(append-only)。

## 28. 待办更新

- 结算裁决仍是关键节点，但现在检验的是**修正后**的模型。
- 残余分歧(如 Austin 峰值档位差 ~2°C)说明网格↔站点仍有日级误差；后续可考虑
  把 METAR 实测直接并入 sigma 估计，或对高分歧城市单独放宽。

## 29. tick 尺寸修正(第二处)

盘口磁带的行**不含 `tick` 字段**，而 `quote_engine` 对缺失 tick 一律回退 0.001 ——
但 **441/1224 个市场的真实 tick 是 0.01**。后果：

1. 影子盘对这些市场按 0.001 网格报价(比真实更精细)，成交假设偏乐观；
2. `fill_model` 的 improve 也用错 tick；
3. **实盘会直接被拒**：`py_clob_client.create_order` 里有 `price_valid(price, tick_size)`
   校验，非网格价报错。

修正：`load_universe()` 现在返回 tick 表，`make_quotes()` 用它；`recorder.snap_books`
开始把 tick 写进每行；`fill_model` 也按 universe tick 计算。修正后 counterfactual
**r = 0.384**(improve1)，远高于盈亏平衡 0.333。

## 30. 实盘执行层核对

读 `py-clob-client 0.34.6` 源码确认：
- `post_order(order, orderType, post_only=False)` —— **必须传 `post_only=True`** 才能
  保证 maker 成交(否则可能吃单，付 5% taker 费)；
- `create_order` 自动解析 tick 并校验价格网格(见 §29)；
- `get_orders` 需要翻页(默认只取第一页)；
- 真实持仓要用 data-api `/positions?user=`(SDK 无 `get_positions`)。
这些已记入 `scripts/live.py` 的待改清单。

## 31. 杜绝「亏损配对」(第二处真实亏损源)

审计 `events.jsonl` 的 35 次 MERGE：**12 次是亏的**，最差一笔
`yes_avg 0.661 + no_avg 0.609 = 1.27` → 每组亏 0.27。

根因：报价引擎的**正常路径**只约束「当前盘口下 qy+qn < 1」，**没有约束「已持腿的
平均成本 + 新腿报价」**。当某一档的盘口在两次成交之间大幅移动(例如 Yes 从 0.65 跌到
0.39)，我们会先买到 Yes@0.66，再"补"一个 No@0.61，合计 1.27 —— 必亏配对。

修正(`quote_engine.py`)：
```
if iy > 0 and (iy_avg + qn) > 1 - min_edge: allow_no  = False
if inn> 0 and (inn_avg + qy) > 1 - min_edge: allow_yes = False
```
即：**已持腿的均价给对侧报价设上限**，绝不在 >$1 的成本上完成配对。
单测验证：持有 Yes@0.66 时 No 报价被拦(0.66+0.331=0.991>0.99)；
持有 Yes@0.20 时 No 仍可报。

## 32. 当前干净基线 (10:21 起)

前两版影子盘状态已归档(`state_prestationfix_*` / `state_v1_preclean_*`)，现以
**全部修正**(站点坐标 + METAR + °F + tick + 无亏损配对)重开，272 档报价。
`events.jsonl` 保留全部历史(用于 r 分析)。

## 33. 本轮修正清单汇总

| # | 问题 | 影响 | 修正 |
|---|---|---|---|
| 24 | 用城市中心而非**机场站点**坐标 | 系统性温度偏差(sd 1.65) | `stations.json` 站点坐标 → sd 1.26 |
| 25 | 美国市场是 **°F/2°F 档**，解析不到 | 219 档(18%)完全没报价 | `bucket_bounds` 支持 °F |
| 26 | 没有站点**实测**，仅网格 | 当日极值判断错(Wellington 差 0.7°C) | 接 NOAA METAR 实测 + 锚定 + sigma 收缩 |
| 29 | 盘口无 tick 字段 → 全按 0.001 | 影子偏乐观 / 实盘被拒 | universe tick 贯通; r 0.35→0.384 |
| 31 | 正常路径不约束**已持腿成本** | 12/35 次 MERGE 亏损 | 对侧报价受已持腿均价封顶 |
| — | 实盘未用 `post_only` | 可能吃单付 5% 费 | `post_order(..., post_only=True)` |

## 34. 采集器静默崩溃 + 看门狗

**sweeper 于 10:16 崩溃**：`universe_hist.jsonl` 的刷新块用了
`with open(...) as fh:` —— **复用了 gt.jsonl 的句柄名**，with 退出时把权威磁带文件
关掉了，下一次 `fh.write` 直接抛 `ValueError: I/O operation on closed file`。
权威成交层因此静默停了 11 分钟(只有 recorder 的实时头feed 还在补)。

修正：刷新块改用独立句柄名 `ufh`；`run_cycle()` 抽成函数；主循环加 try/except，
**任何单轮异常都不再杀死守护进程**(若句柄被关则自动重开)。

另新增 `scripts/watchdog.py`：每 60s 检查 recorder/sweeper/shadow 是否存活，
缺失即重启(同 `start_new_session`)。三进程 + 看门狗现在常驻。

## 35. 运行态

```
recorder 32545   shadow 35263   sweeper 36264   watchdog 36265
```

## 36. 幽灵亏损配对(第三处真实亏损源 + 影子盘保真度修正)

修掉 §31 后，基线(10:21 起)的 8 次 MERGE 里**仍有 3 次亏损**，合计 −$0.57，
把同一窗口 +$0.03 的利润全部吃光：

| cond | yes_avg | no_avg | 合计 | gain |
|---|---|---|---|---|
| 0x9fffc7… | 0.400 | 0.6642 | 1.0642 | −0.321 |
| 0xe027ba… | 0.940 | 0.0765 | 1.0165 | −0.149 |
| 0xd7512b… | 0.150 | 0.8700 | 1.0200 | −0.100 |

**根因：跨 cycle 的陈旧报价。** 两腿是在**不同 cycle**(盘口已移动)挂出的；
而 sweeper 逐市场轮询使成交流水**迟到**(本例约 15 分钟)，成交被回溯匹配到
「当时」的 interval。挂单那一刻库存是 0，所以 §31 的「已持腿封顶」**根本
没被触发**——直到很久以后成交才被认领。

机制复现(cond 0x9fffc7…)：cycle 1 盘口 yes_bid≈0.399 → 挂 Yes@0.40；
cycle 3 盘口 no_bid≈0.659 → 挂 No@0.67。两个 interval 各自合法(单 cycle 内
qy+qn≤0.99)，但它们的成交在不同时刻到达，合起来 1.07 → 必亏。

**修正(`shadow.process_prints`)**：回放时维护**运行中库存**，按 print 时间
顺序施加与报价引擎**同款**的封顶——已持对侧腿均价 + 本腿成交价 > `1 − min_edge`
即拒绝该成交。等价于「实盘一旦某腿成交，立刻撤/改对侧报价」，从而不再产生
幽灵亏损配对。回归测试 `scripts/test_paircap.py`(3 例：陈旧腿被拦、盈利配对放行、
反序同样被拦)。

**实盘含义(必须做)**：`live.py` 的挂单循环要在**每次成交回报后立即撤/改对侧腿
报价**；否则实盘会真实产生这类亏损配对。影子盘已以修复代码重开(10:42 起)，
旧状态归档为 `state_phantomloss_*`。

## 37. 运行态(第二版)

```
recorder 32545   shadow 39305(修复后干净重开)   sweeper 36264   watchdog 36265
```

## 38. 天气门控裁决记分卡(用结算数据)

新增 `scripts/gate_scorecard.py`：用最近 14 天**已结算**的温度事件(6138 档 / 558 市场)
重算模型 p_yes(站点网格极值 + 校准 bias/sigma)，与真实胜者比对：

- **Brier 0.0619** vs 均匀先验 0.0826。
- **可靠性表逐箱吻合**(模型校准良好)：

  | p 区间 | n | 预测均值 | 实际胜率 |
  |---|---|---|---|
  | 0.02-0.05 | 445 | 0.033 | 0.022 |
  | 0.05-0.10 | 471 | 0.072 | 0.062 |
  | 0.10-0.20 | 671 | 0.147 | 0.148 |
  | 0.20-0.35 | 743 | 0.271 | 0.252 |
  | 0.35-0.50 | 460 | 0.415 | 0.480 |

- **门控尾部错误**(被判「死」p<min_p_side 却实际赢)：`min_p_side=0.02` 时
  **3/3332 (0.09%)**；0.05→13；0.10→42；0.15→90。→ 当前 `min_p_side=0.02`
  **有证据支持，不应调高**。
- 局限：用**事后网格极值**当 mu，**低估**了实盘预报误差(Open-Meteo 的
  historical-forecast API 返回的是再分析、非当时发布的预报，无法还原真实预报误差)。
  真实尾部错误会高于此表，故 0.02 仍需保留安全边际。

## 39. 结算路径两处加固

- **新增 `scripts/reconcile_settle.py`**：把影子盘持仓与**真实结算**对账，直接检验
  `eq_wx` 是否兑现。当前 51 个持仓 **0 个已结算**(都是 10/14 当日市场，待今晚)。
- **end-date 固化(潜在 bug)**：`settle()` 原先依赖**当前** universe 的 endDate，但市场
  结算后会从 universe 掉出(每 30min 刷新)，届时该持仓 **永远无法结算**(静默)。
  修正：建仓时把 endDate 存进持仓记录(`pos['end']`)，`settle()` 优先用它。
- 影子盘以两处修正重开(10:49 起)。

## 40. 运行态(第三版)

```
recorder 32545   shadow 41073   sweeper 36264   watchdog 36265
```

## 41. 实盘执行层升级(落实 §36 的实盘半边)

`scripts/live.py` 从**一次性**脚本改成**循环式执行器**：

- **真实持仓做风控输入**：`fetch_positions`(data-api `/positions`，分页已核验
  5000 条无重复) → `inventory_from_positions` → quote_engine。**不再依赖影子盘
  虚拟库存**。
- **成交即撤对侧腿(§36 的实盘半边)**：`detect_new_fills`(CLOB `/trades?after=ts`)
  → `cancel_opposite`(`cancel_market_orders(market=cond, asset_id=对侧腿)`)。这样
  某腿成交后，对侧的陈旧挂单**立即撤掉**，绝不可能完成 >$1 的配对。
- `--loop --interval` 常驻，单轮异常不杀进程；dry-run 默认，`--live --confirm-live`
  + `PRIVATE_KEY`/`POLY_FUNDER` 才真实下单(全部 `post_only=True`)。
- 回归测试 `scripts/test_live_logic.py`(撤单方向、库存聚合)。
- **仍需用户**：非受限地区账户 + USDC 充值 + 小额真机验证(先极小 size 测一个 bucket
  的挂单+merge)。

## 42. 结算路径端到端验证(不等今晚)

用**已结算**市场(上海 10/13)构造合成持仓，直接调用 `shadow.settle()`：

- 赢腿桶(`29°C`) 持 Yes 10 股 → payout **$10.0**, pnl +1.0
- 输腿桶(`20°C or below`) 持 Yes 10 股 → payout **$0.0**, pnl −2.0
- `cash` 正确 +$10.00。

→ 结算路径(读 CLOB `tokens[].winner` → 记账 → 清零持仓)**端到端正确**。
测试 `scripts/test_settle.py`。**#1 节点的机制风险已提前排除**，剩下的只是
「模型预测的 eq_wx 是否兑现」，需等今晚市场结算。

## 43. 逆向选择观察 + 价值门控 A/B(关键战略节点)

**观察**：开放库存(6 个持仓)中 5 个被天气模型标记为**低于成本**；`eq_wx` −$14.31
vs `eq_mkt` −$3.01。典型案例 HK 29°C(cond `0x00aa8a2b`)：模型 p=0.42(Yes 公允 0.42)，
成交时市场 Yes≈0.18，我们却以 **0.80 买入 No**(模型公允 0.58)——买在了模型认为
**贵**的一侧；随后市场 Yes 升到 0.36(朝我们模型靠拢)，我们浮亏。

**但**：全部 345 笔成交平均 edge = **+0.045**(57% 低于公允值)。配对成功的是好腿，
**未配对(被留下)的才是逆选择腿**——所以「开放库存偏负」在机制上属**预期内**。

**核心问题**：我们的模型是否**比市场更准**？
- 若更准 → 应只买便宜腿(价值门控)，会显著提升 per-fill EV；
- 若只是噪声 → 价值门控会砍掉约一半成交量(有害)。

**决定**：**不改主策略**(证据不足)，改为**用数据裁决**：
- 新增**预测台账** `data/weather/pyes_ledger.jsonl`(每次刷新记录 ts/cond/我们的 p)，
  待市场结算后即可**公平**对比「我们的 p vs 市场价 vs 结果」。
- 新增**价值门控** `quote_engine.value_gate`(**默认关**)：只买价格 ≤ 模型公允值的腿。
  单测：HK 案例拦住 No@0.81、保留 Yes@0.18；有效市场(Yes 0.41/0.43, p=0.42)两腿都放行。
- 新增 `shadow.py --state-dir/--value-gate`，跑 **A/B 对照盘**(`data/shadow_vg`)，
  与主盘同 tape 并行，数小时后对比 `eq_wx`/realized 即可裁决。

## 44. 配对成本封顶生效确认(§36 效果实测)

主盘(10:49 起、含 §36 修复)到 11:09 的运行：

- 106 fills → **11 merges / 145.2 sets**
- **0 次亏损配对**(修复前基线 3/8 次亏损)
- realized **+$4.12**；per-set gain 均值 **2.34%** / 中位 **2.00%**(= 报价价差)
- 11 次 merge 全部 gain ≥ 1.0%(min +1.00% = min_edge, max +5.94%)

→ §36 的「已持腿均价给对侧报价封顶」**完全消除了亏损配对**，且未伤害正常配对。

## 45. 运行态(第四版: 含 A/B 对照盘)

```
recorder 32545   sweeper 36264   watchdog 45148
shadow(主, 对称做市)      41073
shadow_vg(价值门控 A/B)   44553   -> data/shadow_vg/
```

## 46. A/B 评估的重要 caveat(必须用 realized, 不能用 eq_wx)

`eq_wx` 是按**我们的天气模型**标记库存的；而价值门控恰恰是「只买 ≤ 模型公允值的腿」。
所以门控盘的 `eq_wx` 在构造上必然好看——**用它比较是循环论证**。
A/B 的**真正裁决**必须用 **realized(merge) + settled(结算)**：
- 主盘(对称): 靠 merge 赚价差, 但持有更多逆选择库存;
- 门控盘: merge 少(更常只挂一腿), 但每腿买入价 ≤ 模型公允值 → 靠**结算**兑现。
两者都要等**今晚市场结算**才能分出高下。
另一条独立证据线是 `edge_ledger.py`(我们的 live p vs 市场价 vs 结果)——同样需数天积累。

## 47. 真实预报误差测量 + 门控 sigma 修正(关闭 §38 的核心局限)

§38 的记分卡用**事后网格极值**当 mu，**低估**了实盘误差。本轮用 Open-Meteo
**Previous-Runs API**(`temperature_2m_previous_day1/2/3` = N 天前那次运行发布的
预报)直接测出**真实预报误差**，并据此修正模型。

新增 `scripts/forecast_error.py`：49 城 × 14 天 × lead 1/2/3，比较
「N 天前的预报日极值」与「模型最终落定的日极值」：

| lead | 日最高 sd | 日最低 sd | p95\|e\| |
|---|---|---|---|
| 1 天 | **1.09°C** | 0.93°C | 2.30 |
| 2 天 | 1.45°C | 1.79°C | 3.10 |
| 3 天 | 1.60°C | 1.93°C | 3.30 |

**关键缺陷**：`bias.json` 的 sigma(中位 0.91、默认 1.26)只含**站点 vs 网格**偏差，
**不含预报误差**；而宇宙里 **44%(472/1080)的桶是明天的市场(lead=1)**。于是
明天的市场被系统性**高估置信度**——例：桶在预报值 3°C 之外时，旧 p=0.006
(判死→只挂 No)，加上预报误差后 p=0.037(contested→双腿)。

**修正 `weather.py`**：新增 `FC_SIGMA` 表 + `fc_lead_sigma(lead,is_high)`，
`p_yes` 新增 `fc_sigma` 参数，总 sigma = `sqrt(站点sigma² + 预报误差sigma²)`，
再按 `frac_left` 收缩；`annotate()` 按市场 lead 传入并记录 `fc_sigma/lead`。

**效果(当前宇宙)**：dead 桶 **593→460**、contested **487→620**(133 个桶从
「只挂 No」回到「双腿」)。即旧模型在明天的市场上**过度自信**，在真实有
2~5% 胜率的桶上单边累积 No。

**重算门控记分卡(诚实的 day-ahead 预报 + lead-aware sigma)**：

| min_p | dead_n | dead_won | 尾部错误率 |
|---|---|---|---|
| 0.02 | 2517 | **13** | **0.52%** |
| 0.05 | 3168 | 36 | 1.14% |
| 0.10 | 3838 | 84 | 2.19% |
| 0.15 | 4416 | 148 | 3.35% |

Brier **0.0719**(vs §38 的 0.0619、均匀先验 0.0826)——仍显著优于先验，但
**安全边际比 §38 以为的薄 ~5 倍**(0.09%→0.52%)。

**结论**：
- `min_p_side=0.02` **仍然正确**：阈值越高，被判「死」的桶越多、其中真赢的也越多
  (错误率单调上升 0.52%→3.35%)，即**调高 min_p_side 反而增加单边 No 风险**。
- 经济性仍然为正：No-only 买入价 qn≈0.951(市场 Yes≈0.05) < 公允 1−p，EV≈
  p_model − p_true + spread/2 > 0；尾部错误只增加**方差**，不翻转符号。
- 这是**模型修正**(补上被漏掉的误差项)，主盘与门控盘用同一模型，A/B 仍可比。

## 48. 开放问题：日内 sigma 收缩过慢(待结算验证)

修 §47 后重看开放库存：按**市场中间价**标记 **−1.3%**(成本 $509)，按**我们的模型**
标记 **+20.1%**。差距集中在约 10 个仓位上，典型是「市场已近结算、我们仍分歧」：

| 例子 | 市场 mid | 我们 p | 持仓 | 成本 |
|---|---|---|---|---|
| Wellington 17°C | Yes 0.978 | **0.426** | No 37.4 股 | $1.47 |
| (另一档) | Yes 0.019 | 0.241 | Yes 80 股 | $3.20 |

Wellington 案例：METAR 已观测到 **17.0°C**、桶 [16.5,17.5)、当地 16:28。
`mu=max(16.5+bias,17.0)=17.0`，但 `sigma_eff = sqrt(1.142²+1.09²)·sqrt(0.31)=0.88`
→ p=0.43。市场给 0.978——**日峰值已过、最高温基本锁定**，而我们的 `sqrt(frac_left)`
收缩把不确定性留得太大。

**含义**：`sqrt(frac_left)` 把不确定性当作在整天里均匀衰减，忽略了**日变化循环**
(最高温通常在午后 14–16 时定型)。更合理的模型是用**小时预报序列**定位当日峰值
小时、峰值过后大幅收缩 sigma；或直接用 `剩余小时预报的 max` 作为 `R` 的均值，
`final = max(run_max, R)`。

**为何暂不改**：(a) 无法在今晚结算前验证；(b) 方向性风险——把 sigma 压得
更小会让 p_yes 更极端，**加剧**门控的单边行为(与 §47 想缓解的相反)；(c) 涉及
金额很小(该仓仅 $1.47)。**留待结算后**用 `edge_ledger.py` + 已结算数据判定
「模型 vs 市场」谁更准，再决定是否引入日内修正。

**自动裁决已就位**：`scripts/adjudicate.py --watch --interval 3600`
(后台 `logs_adjudicate.txt`)——今晚 21:00 CST(12:00Z+1h)结算后自动记录
主盘 vs 门控盘的 realized+settled 裁决。

## 49. 实盘致命缺陷修正：天气市场是 **neg-risk**，MERGE 必须走 NegRiskAdapter

**发现(链上验证)**：天气市场全部是 **neg-risk**(`GET /neg-risk?token_id=` 返回
`{"neg_risk": true}`)。目标钱包的真实活动也证实了这点：

| 活动类型 | 次数 |
|---|---|
| TRADE | 4075 |
| **MERGE** | **1125** |
| **CONVERSION** | **255**(neg-risk 专有) |
| REDEEM | 43 |

**缺陷**：`live.py` 的 `merge_complete_sets` 原来直接调
`CTF.mergePositions(USDC, 0x0, conditionId, [1,2], amount)`。但 neg-risk 市场的
CTF 仓位是**用适配器的 WrappedCollateral 抵押**的，不是 USDC：

- `NegRiskAdapter.mergePositions(bytes32,uint256)` 源码：
  `ctf.mergePositions(address(wcol), bytes32(0), _conditionId, partition, _amount)`
  —— 抵押物是 **wcol**。
- 链上读取(0xd91E80cF…)：`col()` = **USDC**、`wcol()` = **0x3a3bd7bb…**。
- CTF 的 positionId = `keccak(collateralToken, collectionId)`，**依赖抵押物地址**。
  用 USDC 算出的 positionId 我们**根本不曾持有** → 调用必然 revert。

→ **MERGE 永远失败，资金卡死在未配对的两腿上**(策略靠 merge 回收资金周转)。

**修正 `scripts/live.py`**：
- 新增 `merge_kind(client, cond, tok)`：`neg-risk` → 走适配器；否则走 CTF；
  拿不到信息时**默认 neg-risk**(对本策略宇宙是安全方向)。
- `merge_complete_sets` 改为 `NegRiskAdapter.mergePositions(conditionId, amt)`，
  并先做一次 `CTF.setApprovalForAll(NEG_RISK_ADAPTER, true)`。
- 合约常量固化：CTF `0x4D97DCd9…`、USDC `0x2791Bca1…`、
  NegRiskAdapter `0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296`。
- 回归测试 `scripts/test_live_logic.py` 增加 `merge_kind` 用例(含 API 失败时
  的安全默认)。
- 注：调用方必须是**持有仓位**的地址。用 Polymarket 代理钱包时仓位在代理里，
  必须经代理(signature_type=1 relayer)执行，不能直接用裸 EOA。

**顺带发现**：neg-risk 还有 `convertPositions(marketId,indexSet,amount)`——
把 k 个桶的 No 换成其余桶的 Yes + (k−1) USDC(恒等式
`Σ No(i) = Σ_{j≠i} Yes(j) + 1`，本身无套利，是**调仓工具**)。目标用了 255 次，
我们暂不建模。

## 50. §49 的链上决定性证明 + 赎回路径补全

**证明(可复现)**：新增 `scripts/verify_merge_path.py`。CTF 的 ERC-1155 positionId 是
`keccak256(collateralToken ++ collectionId)`, **抵押物地址被烧进 id**, 所以只要比对
「真实烧掉的 id」和「用不同抵押物算出的 id」就能定案：

1. 目标钱包某次 MERGE 交易(`0x92d16ac2…`, São Paulo 24°C)里 CTF 烧掉的 id:
   `0x1218b55e…`(Yes) / `0x30300b76…`(No)。
2. 用三种抵押物重算该 condition 的 positionId:

| 抵押物 | Yes id 前缀 | 匹配? |
|---|---|---|
| **wcol** `0x3a3bd7bb…` | `0x1218b55e…` | ✅ |
| pUSD `0xc011a7e1…` | `0xc3fa2bf8…` | ❌ |
| USDC `0x2791bca1…` | `0xc46d8c37…` | ❌ |

3. 直接读**目标钱包当前持仓**:Zhengzhou 某档 Yes **358.33 股**在 wcol id 上,
   pUSD/USDC id 上均为 **0**。

→ 定案：neg-risk 天气市场的仓位是 **wcol 抵押**。`CTF.mergePositions(USDC, …)`
必然 revert;正确调用是 `NegRiskAdapter.mergePositions(conditionId, amount)`。

**新增 `scripts/ctf.py`**(共享):`collection_id` / `position_id` / `position_ids` /
`balance_of` + 合约常量(CTF / USDC / NegRiskAdapter / wcol)。`live.py` 与
`verify_merge_path.py` 共用。

**`live.py` 补全赎回**：`redeem_resolved()` —— 用 data-api 的 `redeemable` 标记 +
`currentValue > $0.05` 过滤(输腿赎回 $0, 不值得烧 gas), 读**链上 wcol 余额**(不用
API 的取整 size), 调 `NegRiskAdapter.redeemPositions(conditionId, [yesAmt,noAmt])`
→ 赎回 + unwrap → USDC。CLI 加 `--redeem`。`--check` 现在会打印 neg-risk/抵押物/适配器。

**执行路径(仍未解决, 需用户侧设定)**：`msg.sender` 必须是**持有仓位**的地址。
Polymarket 代理钱包是 **EIP-1167 最小代理**(实测目标 0x496f76… → 实现
0x44e999d5…, 45 字节 runtime), 仓位在代理里, 裸 EOA 交易会失败 —— 必须
经代理 / Polymarket relayer 执行, 或直接用 **signature_type=0**(EOA 自持)交易,
使 holder == signer。已在 `live.py` 与文档中写明。

## 51. 抵押物迁移:天气市场已迁到 **CTF Exchange v2 + pUSD**(实盘签名必须重写)

**背景**:§49-50 定案「neg-risk 仓位由 wcol 抵押、MERGE 走 NegRiskAdapter」。
本轮继续追查「目标钱包持有 8798 pUSD、0 USDC」这条线索,结论是**协议整体迁移**:
旧 neg-risk 交易所已停用,天气市场现在跑在一个新交易所上,抵押物从 USDC 换成了
**pUSD(Polymarket USD)**。这直接决定了实盘能不能下单。

### 51.1 链上事实(2026-10-14 实测)

| 交易所 | 地址 | 近 9000 区块(~5h)日志 | collateral |
|---|---|---|---|
| **新**(live) | `0xe2222d279d744050d28e00520010520000310f59` | **163,286** | **pUSD** |
| 旧 neg-risk | `0xC5d563A36AE78145C45a50134d48A1215220f80a` | **0(已死)** | USDC |
| 旧 binary | `0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E` | 960(残余) | USDC |

- 目标钱包最近 24 笔 TRADE 的 `tx.to` **全部**是 `0xe2222d27`。
- 新交易所 `getCollateral()` = `0xc011a7e12a19f7b1f670d46f03b03f3342e82dfb` = **pUSD**;
  `getCtfCollateral()` = wcol `0x3a3bd7bb…`;`getCtf()` = CTF;
  `getFeeReceiver()` = `0x115f48dc…`(实盘成交里的收费地址);
  `getProxyImplementation()` = `0x44e999d5c2f66ef0861317f9a4805ac2e90aeb4f`
  ——**与目标代理钱包 `0x496f76bd…` 的实现地址一致**,确认目标就在这个交易所交易。
- CLOB 的 token_id 仍是 **wcol 派生**(`scripts/ctf.py` 复算 = API token_id,§50 结论不变)。
- pUSD = `CollateralToken`(Sourcify 已验证,impl `0xCe84E053…`):`wrap/unwrap` 需要
  `WRAPPER_ROLE`,即**用户不能自己包装**,只能经 Polymarket 的 ramp 把 USDC 存成 pUSD。
- `NegRiskAdapter.col()` 仍是 **USDC** → `adapter.mergePositions` 赎回/合并**付 USDC**。
  所以资金回路是:`USDC --ramp--> pUSD --下单--> 仓位 --merge/redeem--> USDC`。

### 51.2 新交易所的订单格式(**EIP-712 v2,已逐字节验证**)

用 Sourcify 的已验证源码(`src/exchange/libraries/Structs.sol`、`mixins/Hashing.sol`):

```
domain:  name="Polymarket CTF Exchange", version="2", chainId=137,
         verifyingContract=0xe2222d27…        (EIP-712 domainSeparator 0x9b858f53…)
struct Order {
    uint256 salt; address maker; address signer; uint256 tokenId;
    uint256 makerAmount; uint256 takerAmount; uint8 side;
    uint8 signatureType; uint256 timestamp; bytes32 metadata;
    bytes32 builder; bytes signature;
}
ORDER_TYPEHASH = 0xbb86318a2138f5fa8ae32fbe8e659f8fcf13cc6ae4014a707893055433818589
```

相对旧版:**去掉了 `taker` 字段**、`expiration`→`timestamp`(毫秒)、
`nonce`/`feeRateBps` → `metadata`/`builder`(bytes32),字段顺序也变了。
`signatureType`:0=EOA、1=POLY_PROXY、2=POLY_GNOSIS_SAFE、3=POLY_1271。

**验证方式(可复现)**:
1. 取真实成交 tx `0x3d87beac…`(广州 35°C 天气盘,`matchOrders` 选择器 `0x3c2b4399`);
2. 本地按上式算 taker/maker 订单的 EIP-712 digest,
   **与链上 `exchange.hashOrder(order)` 逐字节相同**;
3. 用 `eth_account._recover_hash` 恢复 maker 订单签名 → `0x11d7f472d31556106089a140a1929f3ab0d526db`
   = 订单 `signer` 字段(= 目标代理 `0x496f76bd…` 的控制 EOA);
4. `exchange.validateOrderSignature(orderHash, order)` 返回成功。
   以上固化在 `scripts/test_exchange_v2.py`(纯离线回归测试)。

### 51.3 影响:`py-clob-client` 直接**不可用**

- PyPI 最新 `py-clob-client` 0.34.6 / `py_order_utils` 0.3.2 仍把 neg-risk 交易所硬编码为
  **旧地址 `0xC5d563A3…`**、domain 版本写死 **"1"**、订单结构体是**旧的 13 字段**。
  → 它签出来的订单:验证合约错 + typehash 错,**必被拒绝**;而且旧交易所已死,链上也落不了。
- 修正:新增 **`scripts/exchange_v2.py`** —— 用 v2 domain/typehash/结构体构造并签名订单,
  附带 `hashOrder`/`validateOrderSignature` 链上自检。`live.py` 改为:
  - 下单用 `exchange_v2.build_order(...)` + `exchange_v2.ApiOrder`(复用 py-clob-client 的
    L2 鉴权/HTTP 层,只替换订单体);
  - `--check` 打印 v2 交易所/pUSD/域名,并明确警告 SDK 仍指向死交易所;
  - 新增 `--sign-check`:用真实天气 token 签一单并**链上校验**(不发钱、不下单)。
- MERGE/REDEEM **不变**(仍走 NegRiskAdapter,§49-50);注意 merge 付的是 USDC,
  要再交易需经 Polymarket 把 USDC 换成 pUSD。

**仍未验证**:CLOB `/order` 接口对 v2 订单 JSON 的接受度(需要真实 API 凭证;
本地只能用 `validateOrderSignature` 证明**链上**会认)。实盘小额首单时必须先确认这一点。

### 51.4 官方 SDK 迁移(决定性证据)+ 实盘层重写

追查 `py-clob-client` 上游发现它**已被官方归档**:

- GitHub README 顶部:「This repository has been archived and is no longer
  maintained. The client is no longer functional... Please migrate to our new
  unified SDK: https://github.com/Polymarket/py-sdk」(归档提交 2026-05-11);
  最后一个 release 是 v0.34.6(2026-02-19),之后的提交都是归档说明。
- 新官方 SDK = **`polymarket-client`**(PyPI,当前 0.13.0,要求 Python ≥3.11),
  仓库 `Polymarket/py-sdk`。

新 SDK 的 `environments.py`(production 配置)**直接印证**了本轮全部链上结论:

| 字段 | 值 |
|---|---|
| `neg_risk_exchange` | **`0xe2222d279d744050d28e00520010520000310F59`** |
| `collateral_token` | **`0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB`**(pUSD) |
| `conditional_tokens` | `0x4D97DCd9…`(CTF) |
| `neg_risk_adapter` | `0xd91E80cF…` |
| `proxy_factory` / `proxy_implementation` | `0xaB45c5A4…` / `0x44e999d5…` |
| `standard_exchange` / `exchange_v3` | `0xE1111800…` / `0xe3333700…` |
| `clob_url` | `https://clob.polymarket.com`(**不变**) |

它的 `typed_data.py` 里 ORDER 类型串、domain(name="Polymarket CTF Exchange",
version="2")、字段顺序与 `scripts/exchange_v2.py` **完全一致**;POLY_1271
(sigType=3)的签名尾缀(domainSep+contentsHash+typeString+长度)**逐字节相同**。
交叉验证:用官方 SDK 的 `create_limit_order` 签一单,与我们的
`struct_hash`/`domain_separator`/`poly1271_trailer` 全部匹配(`live.py --sign-check`)。

官方 SDK 还提供了**代理/存款钱包 + gasless relayer** 执行路径
(`SecureClient.create(private_key=…, wallet=<funder>)`、`setup_gasless_wallet`、
`is_gasless_ready`),这正是 §49 遗留的「msg.sender 必须是持仓地址」难题的官方解法。

已验证合约快照存于 `data/contracts/`(Sourcify 抓取的 ABI+源码,见该目录 README)。

**`scripts/live.py` 已重写**为基于官方 SDK(替代已死的 py-clob-client):
- 读:`PublicClient`;交易:`SecureClient`(EOA 或 `POLY_FUNDER` 代理钱包);
- 下单 `place_limit_order(..., post_only=True)`、撤单 `cancel_market_orders`/
  `cancel_orders`、持仓 `list_positions`、成交 `list_account_trades`、
  合并 `merge_multiple_positions`、赎回 `redeem_positions`(SDK 内部按市场
  自动选 neg-risk 路径);
- 保留原策略层(报价引擎 / 库存 skew / 成交即撤对侧腿 / 总敞口上限);
- `--sign-check` 用 SDK 签单并与 `exchange_v2.py` 交叉校验;
- 旧的手写 web3 MERGE/赎回(`_chain`/`merge_kind`)删除 —— 由 SDK 接管。

回归测试:`scripts/test_live_logic.py` 已更新(撤对侧腿用 `token_id=`、
库存聚合兼容 SDK 模型与 dict、merge 请求构造、reconcile 撤旧挂新 post_only、
成交流游标);`test_exchange_v2.py` 锚定链上真实成交。全部通过。

## 52. 迁移后手续费结构复核:**maker 仍然免费**(策略经济性不变)

§51 的迁移会不会顺带改手续费?这决定整个策略是否还成立,所以逐笔核了链上。

**新交易所的收费逻辑**(已验证源码 `src/exchange/mixins/Fees.sol`):
- 手续费**不再写进订单**(v2 Order 去掉了 `feeRateBps`),改由 operator 在
  `matchOrders` 里逐笔传入 `takerFeeAmount` / `makerFeeAmounts[]`;
- 链上只做上限校验:`fee ≤ cashValue × maxFeeRateBps/10000`,
  `maxFeeRateBps` 默认 **500(5%)**,`getMaxFeeRate()` 可读。

**实测(目标钱包最近 12 笔真实 `matchOrders`)**:`makerFeeAmounts` **全部为 0**,
`takerFeeAmount` > 0(合计 2.641 pUSD)。

| 交易 | takerFee | makerFees | 撮合名义 |
|---|---|---|---|
| `0x3d87beac…` | 0.054630 | `[0,0]` | 3.4469 |
| `0xa584d9ac…` | 0.111470 | `[0,0,0]` | 7.3503 |
| `0xa226847ac4…` | 1.217700 | `[0,0,0,0]` | 44.2800 |
| `0x7e36617319…` | 0.365400 | `[0,0,0]` | 17.4000 |

→ **maker 免费、taker 收费** 这一核心性质在迁移后**保持不变**;我们的策略
100% 走 maker(`post_only=True`),所以「盈亏平衡 r=1/3」与全部 P&L 模型无需修改。
做市奖励参数也仍为 `min_size=20, max_spread=4.5¢`,且奖励仍以 **USDC** 计价
(gamma 市场对象的 `rewards.rates[].asset_address = USDC`)。

注:taker 费率因价格而异(实测 ~1.1%–2.8% 的名义占比),我们不碰 taker,故不建模。

## 53. 实盘就绪检查(`--preflight`)+ 一处钱包归属修正

协议迁移(§51)后,实盘能否一次成功取决于几个账户侧前置条件,而它们过去散落在
`--check --live`(要求 `--confirm-live`)里,不方便单跑。本轮补上:

### 53.1 `scripts/live.py --preflight`(只读 GO/NO-GO)

用真实 `SecureClient`(与下单同一条路径)做只读检查,**不下任何单**:

1. `signer`(签名 EOA)/ `wallet`(交易钱包)/ `wallet_type`(EOA / POLY_PROXY / DEPOSIT_WALLET);
2. `is_gasless_ready()` —— 代理钱包的 gasless relayer 是否可用;
3. `get_trading_approvals_state()` —— ERC-20 抵押物 + ERC-1155 CTF 授权是否齐全
   (**实盘最常见的失败点**);缺失时打印缺哪几个并给出 `setup_trading_approvals()` 修复命令;
4. `get_balance_allowance(asset_type='COLLATERAL')` —— **pUSD** 余额
   (pUSD 只能由 Polymarket 的 ramp 把 USDC 换成,用户无 `WRAPPER_ROLE`,见 §51.1);
5. 一个真实天气 token 的 conditional 余额;当前挂单数 / 持仓数;
6. 末尾给出 `READY` / `NOT READY` 结论。

任一硬项(gasless / approvals / pUSD)不过 → `NOT READY`。
`--preflight` 只需 `PRIVATE_KEY`(不必 `--live --confirm-live`)。

### 53.2 `_funder()` 修正:交易钱包优先于签名 EOA

原实现 `_funder = POLY_FUNDER or client.signer`。`client.signer` 是**签名 EOA**,
而持仓/成交属于 `client.wallet`(deposit/proxy 钱包)。当钱包类型不是 EOA 时,
用签名 EOA 去 `list_positions(user=...)` 会**查错账户**(空仓)。
修正为 `POLY_FUNDER or client.wallet or client.signer`,与官方 SDK 语义一致。
已加离线回归 `test_live_logic.py::test_funder` 与 `test_preflight`(FakeClient,无网络)。

**回归**:`test_paircap` / `test_live_logic` / `test_settle` / `test_exchange_v2` 全通过;
`live.py --check` 正常(打印 v2 交易所 / pUSD / 示例盘口 `neg_risk=True`)。

### 53.3 授权检查必须用**链上真值**(SDK 的 `is_fully_approved` 会误报)

`SecureClient.get_trading_approvals_state()` 的"必需授权集合"**包含永续合约
(perps) 存款合约 `0xDCa4af75…`**(= 环境配置里的 `perps_deposit_contract`),
它跟天气现货做市**毫无关系**。实测目标钱包(在正常成交中):

- SDK: `is_fully_approved = **False**`,唯一缺失项 = pUSD → `0xDCa4af75…`(perps 存款);
- 链上直读(ERC-20 `allowance` / ERC-1155 `isApprovedForAll`):

| 授权 | 目标钱包 |
|---|---|
| pUSD → neg-risk exchange v2 `0xe2222d27…` | **MAX** |
| pUSD → neg-risk adapter `0xd91E80cF…` | **MAX** |
| pUSD → collateral adapter `0xAdA100Db…` | **MAX** |
| pUSD → nr collateral adapter `0xadA20056…` | **MAX** |
| CTF → neg-risk exchange v2 | **1** |
| CTF → neg-risk adapter | **1** |
| pUSD → perps_deposit `0xDCa4af75…` | 0(无关) |
| pUSD → auto_redeem_operator | 0(无关) |

→ 只信 `is_fully_approved` 会把**完全可交易的账户误判为 NOT READY**。
`--preflight` 因此改用 `ctf.weather_approvals(wallet)`(直接 RPC 读
`allowance`/`isApprovedForAll`)作为**判定依据**;SDK 视图仅作提示,并显式标注
"perps-deposit items are IRRELEVANT here"。新增 `ctf.py` 助手:
`allowance()` / `is_approved_for_all()` / `weather_approvals()`。

**真机冒烟(一次性密钥,已把 `_ensure_wallet_ready` 置为 no-op 以免发交易)**:
`SecureClient.create` 经代理 bootstrap 凭证成功;`cmd_preflight` 端到端跑通
(6 项链上授权 + SDK 视图 + pUSD 余额 + 示例 conditional 余额 + 挂单/持仓),
一次性账户正确判为 NOT READY(0 pUSD)。

## 54. MERGE 路由再修正:当前协议走 **NegRiskCollateralAdapter + pUSD**(§49-50 已过时)

§49-50 的结论是「MERGE 走 `NegRiskAdapter(0xd91E80cF).mergePositions(conditionId, amount)`」。
那是 **v2 迁移之前**的形态。本轮用**目标钱包近期真实 merge 交易**逐笔解码后修正。

### 54.1 解码方法(可复现:`verify_merge_path.py --tx <hash>`)

目标钱包是 **POLY_PROXY**(EIP-1167 最小代理),交易经 gasless relayer 发出,结构为

```
tx.to = RelayHub(0xd216153c…)   selector 0x405cec67 = relayCall(address,address,bytes,…)
   └─ relayCall.to = ProxyFactory(0xab45c5a4…)  selector 0x34ee9791 = proxy((uint8,address,uint256,bytes)[])
        └─ sub-call → 真正的合约调用
```

`verify_merge_path.py --tx <hash>` 现在会**递归展开**这层嵌套并打印真实目标合约/selector/参数。

### 54.2 结果:40 笔近期 merge 交易,100% 走 collateral adapter

抽样(近 ~12000 区块内、目标钱包的 40 笔 `TransferBatch` 交易):

| 目标合约 | selector | 次数 |
|---|---|---|
| `0xada20056…` = **`neg_risk_collateral_adapter`** | `0x9e7212ad` = `mergePositions(address,bytes32,bytes32,uint256[],uint256)` | 22 |
| `0xada20056…` | `0xc64748c4` = `convertPositions(bytes32,uint256,uint256)` | 14 |
| 旧 `NegRiskAdapter 0xd91E80cF…` | — | **0** |

一笔真实 MERGE(惠灵顿 17°C,`0xd5266771…`)逐字段:

```
neg_risk_collateral_adapter.mergePositions(
    collateral = pUSD 0xc011a7e1…,
    parentCollectionId = 0x0,
    conditionId = 0x4eed3907…,
    indexSets = [1, 2],
    amount = 5.0 shares)
```

### 54.3 与 SDK / 我们的实盘层的关系(关键)

- 官方 `polymarket-client` 的 `merge_multiple_positions(condition_id=…)` 经
  `normalize_market_position_context` 判定 `neg_risk=True` 后,正是构造
  `target=neg_risk_collateral_adapter, collateral=pUSD` 的 `mergePositions(...)`
  —— **与实盘逐字节一致**。所以 `live.py` 用 SDK 的 merge 路径是**正确的**,无需手写。
- 仓位**仍**是 wcol 抵押(§50 不变):Wellington 该档 `no=21.14` 股在 wcol 派生 id 上,
  pUSD/USDC 派生 id 上为 0。adapter 的 `mergePositions` 收 pUSD、内部处理 wcol 解包。
- **旧结论的风险已消除**:若照 §49-50 手写 `NegRiskAdapter.mergePositions(conditionId, amount)`,
  在当前协议下会打到错误合约。`live.py` 早已改用 SDK,不受影响。

### 54.4 文档/工具修正

- `verify_merge_path.py`:docstring + verdict 改为「走 NegRiskCollateralAdapter + pUSD」;
  新增 `--tx` 的内层调用解码(relay→proxy→merge),结论可一键复现。
- `ctf.py` 增常量 `NEG_RISK_COLLATERAL_ADAPTER`。
- `--preflight` 的授权检查也已覆盖该 adapter 的 pUSD allowance(§53.3)。

## 55. 实盘 go-live 运行手册(代码侧全部就绪,最后一步需用户)

§51-54 之后,协议/签名/抵押物/授权/路由**全部有链上或真机证据**。唯一还需用户
(真实账户 + 资金)执行的是「CLOB 是否接受 v2 订单体」这一步。为此新增
`live.py --probe-order`:下**一张**远离中间价的**极小 post-only** 单(3 tick 低于最优买价
→ 物理上不可能成交),确认 `/order` **接受**后**立即撤单**。风险≈0,却能在**花钱做市之前**
证明整条签名/下单链在真实账户上可用。

### 上线顺序(逐节点)

```bash
# 0. 只读连通性 + 协议常量
python3 scripts/live.py --check

# 1. 就绪检查(需 PRIVATE_KEY;只读,不下单)
python3 scripts/live.py --preflight
#    -> 必须全绿: wallet_type / gasless / 链上 approvals / pUSD 余额 > 0
#    pUSD 需经 Polymarket ramp 用 USDC 兑换(用户无 WRAPPER_ROLE, §51.1)

# 2. 签名格式交叉校验(不发单)
python3 scripts/live.py --sign-check

# 3. 【关键】CLOB 接受 v2 订单体(下 1 张极小单 -> 确认 -> 撤)
python3 scripts/live.py --probe-order --live --confirm-live

# 4. 小额真机:先 dry-run 看意图,再 --live 起循环
python3 scripts/live.py --loop --interval 90          # dry-run
PRIVATE_KEY=... POLY_FUNDER=... python3 scripts/live.py --loop --interval 90 --live --confirm-live --merge --redeem

# 5. 运行监控
python3 scripts/status.py
python3 scripts/reconcile_settle.py                   # 结算对账
```

### 关键不变量(上线后每次成交都必须成立)

- **成交即撤对侧腿**:`run_cycle` 每轮先 `detect_new_fills` 再 `cancel_opposite`(§36 实盘半边)。
- **配对成本封顶 ≤ $0.99**:`make_quotes` 的 `budget = max_exposure − inv_cost`(§31/§36)。
- **总敞口 ≤ `CFG['max_exposure']`**($2000)。
- **MERGE/REDEEM 全走官方 SDK**(自动选 `neg_risk_collateral_adapter` + pUSD,§54);
  回收的是 **USDC**,要再交易需经 ramp 换回 pUSD。
- **只挂 maker**(`post_only=True`);taker 收 5% 手续费,maker 0(§52)。

### 仍未验证(需用户)

- `/order` 对 v2 订单体的真实接受度 → 由 `--probe-order` 在用户账户上一次证明;
- 代理钱包 gasless 路径的端到端成交;
- 结算后自动 redeem 的链上落地。

以上三步都是**用户账户侧**动作,代码与本地证据链已就绪。

## 56. 影子盘数据不变量审计(诚实化)+ 分辨率缓存

### 56.1 `audit_fills.py` 之前把「超出保留窗口」误报为 VIOLATION

审计对每笔 fill 检查两件事:① 在 tape(`gt.jsonl`/`trades.jsonl`)里存在对应的真实打印
且价格关系正确(`print_ok`);② `state.json` 的报价区间历史里当时有活跃区间(`interval_ok`)。
但 `shadow.py` 只保留最近 ~2h 的区间(`t1 > now_book - 7200`),所以**老成交必然
`interval_ok=False`**——旧输出报出 448/829「VIOLATION」,其实**全部 `print_ok=True`**,
是保留窗口造成的假阳性。

**修正**:
- 用最老保留区间的 `t0` 作 horizon;`print_ts < horizon` 且 `print_ok=True` 的 fill 记为
  **unverifiable(区间记录已裁剪)**,不再算违规;只有 `print_ok=False`(或窗口内
  `interval_ok=False`)才算 VIOLATION。
- `events.jsonl` 是**跨重启追加**的;审计现在像 `adjudicate.py` 一样只审**当前 run**
  (`ts >= state.started`)。修前那 15 笔「配对成本 >$1」全是 **pre-run 历史事件**
  (§36 修复之前的),当前 run 内为 0。

**当前 run 实测(13:05 CST)**:

| 指标 | data/shadow |
|---|---|
| fills 审计 | 501 笔,**0 违规**,129 笔 unverifiable(pruned,`print_ok=True`) |
| merge 配对成本 ≤$1 | 68 笔,**0 违规**(`yes_avg+no_avg ≤ 1` ⇔ `gain ≥ 0`) |

→ §36 的「配对成本封顶」不变量在真实累计数据上**成立**。

### 56.2 `pmlib.resolved_winner()`:只缓存**已关闭**市场

`reconcile_settle.py` / `adjudicate.py` 对每个持仓市场调
`clob.polymarket.com/markets/<cond>`(`force=True`),142 个仓位一次要 ~4.5 分钟。
新增 `pmlib.resolved_winner(cond, mem=None)`:已关闭市场的 winner **不可变**,故落盘
`data/settled_cache.json` 永久缓存;**未关闭市场从不缓存**(可能稍后结算)。这样结算后
分析可**快速重复运行**,且 `adjudicate --watch` 每小时一遍也不再重复拉取已结算市场。

**注**:试过用 gamma `markets?condition_ids=[...]` 批量取分辨率以加速首跑,但 gamma
**默认过滤掉已关闭市场**(返回 0),而 `closed=True` 时 SDK 的 `Market` 模型又未暴露
winner 字段;逐市场走 CLOB `tokens[].winner` 是**全项目已验证**的正确路径,故不改。

## 57. 实盘循环加固:集成测试 + 撤单作用域收窄

### 57.1 `run_cycle` 集成测试(核心编排此前无覆盖)

`run_cycle` 是实盘循环的骨架(成交检测→撤对侧腿→报价→撤旧挂新→merge→redeem),
此前只被拆成单元测试。新增 `test_live_logic.py::test_run_cycle`:用合成 ctx
(1 个双边盘口)+ FakeClient 跑通整条链路,断言

- 新成交(Yes 腿)→ **先**撤对侧腿(No);游标 `last_trade_ts` 推进;
- 下 2 张 `post_only` 的 BUY 报价;
- `merge_multiple_positions` 与 `redeem_positions` 被调用;
- **dry-run 路径不碰账户**(0 次撤单/下单)。

### 57.2 `reconcile` 撤单作用域:只撤「本策略管理的 token」

原 `reconcile` 把**所有**不在本周期意图里的挂单都撤掉——若账户里还有别的市场
(手动单/其它策略)也会被误撤。现在 `reconcile(..., managed=<token set>)`:
**只撤 managed 集合内的陈旧单**,集合外的挂单原样保留。`run_cycle` 用天气宇宙的
全部 token(而非仅当日意图)作为 managed,所以某档因门控被关闭时,它的陈旧单
**仍会被撤**(不会残留)。回归:`test_reconcile` 新增「保留其它市场挂单」用例。

**回归**:`test_paircap` / `test_live_logic` / `test_settle` / `test_exchange_v2` 全通过;
`live.py` dry-run 正常(126 intents / 78 buckets,与 shadow 一致)。

## 58. 最终裁决记账的回归测试(`test_adjudicate.py`)

§43/§46 的 A/B 结论只认 **realized(merges+settled)**,不认 eq_wx(对价值门控盘是循环论证)。
新增 `test_adjudicate.py` 锁定 `arm_report` 的记账,覆盖影子盘被裁决时的两种状态:

- **(A) 市场仍开着** → 裁决时自行用 winner 结算:cost/pay/pnl 归入
  `settled_new` 并计入 `total_realized`;未结算仓位留在 `open_cost`。
- **(B) 已被 `shadow.settle` 结算** → 仓位清零、pnl 已在 `realized` 里:
  `n_settled=0`、`settled_new=0`,且 `realized − merge_gain = 已结算部分`,**不重复计**。

两态都通过。这样今晚 21:00 CST 结算后,无论影子进程是否已自动结算,`adjudicate`
给出的「对称盘 vs 门控盘」终判都**不会重复计或漏计**。

## 59. 目标账户身份确认(maker / signatureType=1)+ SDK 签名类型映射

`ANALYSIS.md` §6 的旧「待确认项」(他是 maker 还是 taker)现已有链上定论:

- 真实成交 `0x3d87beac…`(广州 35°C)里,他的订单在 **`makerOrders[]`** 内:
  `maker=0x496f76bd…`(代理)、`signer=0x11d7f472…`(控制 EOA)、
  **`signatureType=1`(POLY_PROXY)**;taker 是另一个地址 `0x19bbf4fd…`。
- 与 §52 一致:他涉及的 `matchOrders` 里 `makerFeeAmounts` 全 0、`takerFeeAmount>0`。

**SDK 签名类型映射(真机验证)**:`SecureClient.create(...).create_limit_order(...)`

| 钱包类型 | `wallet_type` | `signatureType` |
|---|---|---|
| 代理钱包(POLY_FUNDER 传代理地址) | `POLY_PROXY` | **1** |
| 默认存款钱包(wallet=None) | `DEPOSIT_WALLET` | 3(POLY_1271) |

→ 若用**代理钱包**(与目标同构)跑实盘,SDK 会签出 **type=1**,与链上已验证的格式一致。
`test_exchange_v2.py` 已把这两条钉死:`MAKER0` 的 `maker`/`signatureType=1` 断言 +
从真实签名恢复 signer(type-1 路径),以及 taker 的 type-3 POLY_1271 trailer。
`exchange_v2.py` 的 `SIG_POLY_PROXY=1` 常量与 SDK 一致。

## 60. 数据持久化加固 + 校验工具诚实化(第 11 轮)

本轮逐节点复核了「上一轮刚改、尚未验证」的几处,并修掉三个真实缺陷。

### 60.1 `universe.json` / `probs_*.json` 原子写 + 读取回退

- `recorder.py`/`sweeper.py` 每 ~30min 重写 `data/tape/universe.json`,而 `shadow.py`
  每 90s 读它;原来用 `json.dump(open(...,'w'))` **非原子**——写方被杀在写一半,文件
  永久损坏,shadow 会**无限崩溃循环**(watchdog 每 60s 拉起又崩)。
  改用 `pmlib.atomic_write_json`(tmp + `os.replace`),并给 `shadow.load_universe()`
  加**最近一份好副本回退**(冷启动遇损坏仍 fail-loud,不静默返回空宇宙)。
- 同类隐患:`weather.py` 的 `probs_<ts>.json`(两个 shadow 进程都会写/读)与 `cities.json`
  (读取无 try/except)也改为原子写。
- **本轮实测踩中该故障**:一次测试脚本误把 `{corrupt` 写进 `universe.json` 且未恢复,
  旧 shadow 立即崩溃循环,watchdog 在 13:36/13:37 连续重启——恰好证明了这个回退的必要性。
  已从 `universe_hist.jsonl` 最后一行恢复(647 桶)。**教训:测试不得直接改生产数据文件。**

### 60.2 `test_settle.py` 不稳定的根因:gamma 与 CLOB 的 `closed` 不同步

`test_settle` 一度报「winner position not zeroed」。根因**不是** `settle` 的 bug:

- `winner_bucket()` 用 **gamma** 的 `outcomePrices`(Yes≈1.0)判胜者;而 `settle()` 以
  **CLOB** 逐市场 `closed` 为准。gamma 在数学上决出的**瞬间**就把 Yes 价打到 1.0,
  CLOB 的 `closed` 要**滞后数小时**才翻。实测 25 个已判胜市场:24 个 CLOB 已关,唯一
  未关的是最新一场(nyc oct-13)。
- 因此 `settle()` 会正确跳过尚未 `closed` 的获胜市场,**下轮自愈**(不丢钱,只是晚结)。
- 修法:测试改为**以 CLOB 真值**挑「已确认的胜/负市场对」(`clob_state()`),不再依赖
  gamma;找不到就 `exit(2)`(环境异常,不静默跳过)。修后 2 仓位、`cash=10.00` 通过。

### 60.3 `--sign-check` 重做:自包含 + 类型感知

- 原 `--sign-check` 需要 `POLY_FUNDER`;给一次性密钥会走 SDK 的 `_ensure_wallet_ready`
  →`_deploy_default_deposit_wallet`,而部署需 Builder/Relayer key → 报错。
- 深挖 SDK `try_classify_wallet_type`:只有 `wallet == derive_proxy_wallet_address(signer)`
  才判 `POLY_PROXY`;不匹配则**回退** `DEPOSIT_WALLET`+`SESSION_KEY`(其签名是**包裹式**,
  与实盘格式不同)。三种真机输出:

  | 账户 | `wallet_type`/`signer_type` | `signatureType` | 签名长度 | 交叉校验 |
  |---|---|---|---|---|
  | 派生代理钱包 | POLY_PROXY/OWNER | **1** | 65B | 用我们的 `order_hash` 恢复 signer ✓ |
  | 派生存款钱包 | DEPOSIT_WALLET/OWNER | 3 | 317B | trailer 逐字节一致 ✓ |
  | 任意地址(不匹配) | DEPOSIT_WALLET/SESSION_KEY | 3 | 415B | 包裹式,参考不建模 |

- 改后:`--sign-check` 无 `POLY_FUNDER` 时**自动派生代理钱包**(即实盘路径)、跳过部署门控
  (纯签名、不发钱)、并**类型感知**地交叉校验——type-1 用我们的 `order_hash` 恢复 signer,
  type-3 校验 1271 trailer(domain+structHash+typeString+len)。两种情形实测均通过,
  且 EOA 订单链上 `hashOrder` 一致、`validateOrderSignature` 通过。
- 结论不变且更强:用户用**代理钱包**跑实盘时,SDK 签出的 type-1 订单与我们独立参考
  **逐字节一致**;`live.py` 的下单走 SDK `place_limit_order`,`exchange_v2.py` 仅作校验参考。

### 60.4 Polygon RPC 重试(`exchange_v2._eth_call` / `ctf.rpc`)

公共 RPC 限流时偶发 `{"result":null,"error":null}`,无重试会让 `--sign-check` 出现
**假失败**(`hashOrder=None`/`validateOrderSignature=False`)、`--preflight` 出现**假
Unknown**(approvals=None)。两处 `_eth_call` 均改为**带退避重试**(4 次,0.8/1.6/2.4s),
并**区分**限流与真 revert(真 revert 立即返回,不重试)。实测连续 6 次 `hashOrder`+`validate`
全绿;目标钱包 `weather_approvals` 全部 True。

### 本轮验证矩阵

| 项 | 结果 |
|---|---|
| `test_paircap` / `test_live_logic`(8) / `test_settle` / `test_exchange_v2`(16) / `test_adjudicate`(2) | 全 PASS |
| `live.py --check` / `--sign-check`(type-1 & type-3) | OK |
| 4 守护进程(recorder/sweeper/shadow/shadow_vg)以新代码重启 | 各 1 进程,cycle 正常 |
| `universe.json`/`probs_*.json` 原子写、无残留 `.tmp` | OK |

### 60.5 `freeze_ends`:`end` 缺失的持仓会被永久漏结(真实漏洞)

- `recorder.universe()` 对 `endDate` 已过的市场**立即剔除**;而 `shadow.settle()` 依赖
  `pos['end']`(建仓固化,§39),回退才用当前宇宙的 `_end`。若某持仓**从未**记到 `end`
  (旧 state,或 `process_prints` 在 `st['_end']` 刷新之前跑),市场一过期就从宇宙消失,
  该持仓**永远无法被 settle 赎回**——成本进不了 realized,`eq_wx` 虚高。
- 实测命中:`data/shadow_vg/state.json` 有 **2 个持仓缺 `end`**(香港/安卡拉 10-15,成本合计 $4.36)。
- 修法:抽出 `shadow.freeze_ends(st, end_map)`,主循环每轮从当前宇宙**回填**缺失的 `end`
  (幂等、不覆盖已有值)。重启后两盘 `missing_end=0`。
- 新增离线回归 **`scripts/test_shadow_state.py`**:`load_universe` 撕裂回退 + 冷启动损坏
  fail-loud、`freeze_ends` 回填/不覆盖/幂等、`atomic_write_json` 无残留 tmp。
- 另:`atomic_write_json` 的临时名改为**含 pid+随机**——recorder 与 sweeper 会同时重写
  `universe.json`(两个 shadow 同时重写 `probs_*.json`),固定 `path+'.tmp'` 会让一个写方
  重命名另一个仍在写的数据;4 写 3 读的压力测试:0 撕裂读、0 残留。

### 60.6 实盘挂单作用域加固 + 裁决工具提速

- **`run_cycle` 的 `managed` 收窄有个盲点**:它只含**当前宇宙**的 token。市场若因
  `volume24hr`/价差被 `universe()` 筛掉(**但仍在交易**),它的挂单既不再被报价、也
  **不会**被撤——会变成孤儿单,可能在已不跟踪的盘口上成交。修法:`managed` 并入
  **持久化的「近期报过价」token 集**(`st['quoted_tokens']`,有界 4000),掉出宇宙的
  市场其陈旧单仍会被撤。`test_live_logic.test_run_cycle` 新增断言(空宇宙下仍撤 TY)。
- **`adjudicate` / `reconcile_settle` 提速**:原来对**每个**开放持仓都抓一次 CLOB
  `resolved_winner`(342 个条件 ≈ 6 分钟)。新增 `pmlib.market_due(end)`:市场
  **不可能在其 endDate 之前结算**,故 endDate 未到直接跳过抓取。`adjudicate` 从
  ~6min 降到 **0.05s**(所有市场都在未来时)。裁决守护进程已重启加载新代码。
- **影子盘成交模型的诚实边界**:`process_prints` 对「成交价 ≤ 我们的买价」(SELL print)
  即判成交,不建**队列位置**模型。缓解:报价引擎 `improve=1` 在最优买价上**加 1 tick**,
  在该价位通常是**唯一**挂单 → 队列优先,故该乐观假设被大幅削弱。但影子盘仍**不**建模
  自成交、限频、以及「同价位多个做市商」的竞争;因此影子 realized 应视为**上界**,
  实盘打折看待。§55 的 `--probe-order`/小额实测正是为闭合这一差距。

### 60.7 MERGE / REDEEM 路由闭环验证(本地构造,不发交易)

§54 的结论(走 `NegRiskCollateralAdapter.mergePositions(pUSD,0x0,cond,[1,2],amt)`)原先只有
**链上解码**一侧的证据。本轮补上另一侧:`verify_merge_path.py --sdk` 用官方 SDK
**本地构造**(绝不发送)一笔 merge 调用并逐项核对——

```
SDK context: protocol=ctf  neg_risk=True  adapter=0xadA2005600Dec949baf300f4C6120000bDB6eAab
             position ERC1155=0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296
built call -> to=0xadA2005600Dec949baf300f4C6120000bDB6eAab selector=0x9e7212ad
   collateral=pUSD  parentCollectionId=0x0  indexSets=[1,2]  conditionId=匹配
```

**REDEEM 同样核对**(赢了的仓位若赎不回,钱就卡住):

```
redeem call -> to=0xadA2005600Dec949baf300f4C6120000bDB6eAab selector=0x01b7037c
   collateral=pUSD  parentCollectionId=0x0  indexSets=[1,2]
```

selector `0x01b7037c` = `keccak("redeemPositions(address,bytes32,bytes32,uint256[])")[:4]`,
目标同为 **NegRiskCollateralAdapter**;且该合约的 **Sourcify 已验证源码**
(`data/contracts/neg_risk_collateral_adapter_sources.json`)里
`CtfCollateralAdapter.redeemPositions(address,bytes32,bytes32,uint256[])` 确实存在。

全部 OK。即:SDK 按市场的 `neg_risk` 标志把 `adapter_address` 解析为
**NegRiskCollateralAdapter**、`position_erc1155_address` 解析为 **NegRiskAdapter**,
并编码出与目标钱包真实成交**逐字段一致**的调用。→ `live.py` 的
`merge_multiple_positions(condition_id=...)` / `redeem_positions(condition_id=...)`
**无需任何手写调用**,MERGE 与 REDEEM 两条路由均已被两侧证据夹死。

---

## §61 实盘层 SDK 语义缺陷(第 12 轮:三处只在真机上才会爆的 bug)

本轮对 `scripts/live.py` 做**逐 SDK 调用**核查(把 13 个用到的 SDK 方法全部打印返回类型),
抓出三个"dry-run 与单测永远看不见、一旦上真机就致命"的缺陷。三处**全部在真实 SDK +
真实数据上验证过修复**。

### 61.1 致命:SDK 的 `Paginator` 迭代产出的是 `Page`,不是条目

`polymarket.pagination.Paginator.__iter__` **yield `Page` 对象**(条目在 `page.items` 里),
取条目要用 `.iter_items()`。而我们三处列表调用都写成了 `for x in client.list_xxx(...)`:

| 调用 | 返回类型 | 我们曾经的后果(实盘) |
|---|---|---|
| `list_positions` | `Paginator[Position]` | 库存恒为空 → 报价不认已有仓、配对逻辑失效、敞口统计为 0 |
| `list_open_orders` | `Paginator[OpenOrder]` | `Page` 没有 `.asset_id` → `reconcile` 抛 `AttributeError` → 循环只打印 cycle error,**一张单都挂不出** |
| `list_account_trades` | `Paginator[ClobTrade]` | **新成交恒检测不到** → §36「成交即撤对侧腿」**静默永不触发** |

第三行是最险的:它不报错、不崩溃,只是**保护性撤单永远不发生**,而陈旧对侧腿正是把
配对成本推过 $1 的唯一路径。

修复:新增 `live.sdk_items()`(优先 `.iter_items()`,兼容裸 list 与已迭代的 `Page` 列表),
所有 9 个调用点统一走它。

**真机验证**(只读 `PublicClient` + 目标钱包 `0x496f76BD…`):

```
修复前: merge plan (dry): wallet view says nothing mergeable
        redeem: nothing redeemable
修复后: merge plan (dry): 17 wallet conditions would merge (amount='max', chain-resolved)
        redeem plan (dry): 11 resolved positions, ~$5.76 value
```

同一个钱包、同一时刻、同一个 SDK,只差"有没有解包 Page"。反向证明该 bug 真实存在且
影响面就是这个数量级。

### 61.2 MERGE 金额语义:必须让**链上余额**决定,且逐条件隔离

读 SDK 源码(`clients/secure.py::merge_multiple_positions` →
`resolve_merge_amount_from_balances`):`amount` 是**原始单位(1e6)**,且 SDK 会先
`eth_call` 读 ERC-1155 双余额,`amount > min(yes,no)` 时直接抛
`UserInputError("Requested merge amount ... exceeds the maximum mergeable amount")`。
我们原先用本地库存算 `int(m*1e6)`(数据源是 data-api,天然滞后于链上)——
一旦滞后就会**报错并被吞成一行 print**。

修复后的语义:
* 候选集 = **SDK 的 `status='MERGEABLE'` 列表**(交易所自己的"可配对"口径)∪ 本地配对 ≥0.5;
* 金额一律 `"max"`,由 SDK 用**链上余额**解析 → 本地陈旧永不致死;
* **每个 condition 一次调用**:失败只影响它自己(批量 API 会把所有调用打包进一笔 relayer 交易,
  一笔 revert 全批归零);
* `mergeable_conditions()` 抛错时回退本地库存而不是静默跳过。

### 61.3 §36 的顺序不变量:成交游标必须在保护动作**之后**推进

`detect_new_fills()` 原先在解析完成交的**同时**推进 `st['last_trade_ts']`。
若随后 `cancel_market_orders` 因网络抖动失败:异常被 `cancel_opposite` 吞掉、
游标已经前进 → 这笔成交的"撤对侧腿"**永远不会重试**。
现在:`cancel_opposite` 失败返回 `-1`(而不是 0),`detect_new_fills(advance=False)`
把新值放进 `_pending_ts`,**只有全部保护动作成功**才落地游标;否则下轮重来(撤单幂等)。
新增回归 `test_fill_cursor_protection`。

### 61.4 测试假客户端升级为**真实 SDK 分页语义**

`test_live_logic.py` 原先的 fake 返回裸 list —— 这正是 61.1 能藏这么久的根因:
**测试比真实 SDK 更宽松**。现在 fake 一律返回 `Paginator(Page(...))`
(`__iter__` 出 Page、`iter_items()` 出条目),并新增:

* `test_sdk_items`(单页/多页/裸 list/已迭代 Page 列表/None);
* `test_merge` 改为断言 `amount='max'`、钱包视图优先、回退本地、单条件失败隔离;
* `test_fill_cursor_protection`(撤单失败→游标不动;成功→前进);
* `run_cycle` 集成测试的成交/持仓/挂单全部走 Paginator fake。

> 教训(写给下一轮):**凡是 SDK 的列表方法,先看返回注解**。
> 本仓库用到的 13 个 SDK 方法里恰好 3 个是分页的,已全部核对完毕。
### 61.5 撤单"部分失败"不抛异常 + 拒单被当成成功

`CancelOrdersResponse` 的字段是 `canceled: tuple[OrderId,...]` **和**
`not_canceled: dict[OrderId, str]`。也就是说:**撤单失败不抛异常**,只写在 `not_canceled` 里。
老代码 `client.cancel_market_orders(...)` 之后直接 `return 1`(认为保护成功)——
CLOB 只要回一个 `not_canceled`,§36 就被静默绕过。

同理 `place_limit_order` 返回 `AcceptedOrder.ok=True` / `RejectedOrder.ok=False`
(`code ∈ {not_enough_balance, post_only_would_cross, ...}`, `message`),
老代码用 `type(r).__name__.startswith('Rejected')` 判断且**先 `placed += 1` 再判断**,
拒单也被计成"已挂上"。

修复:
* 新增 `cancel_result(res)` → `(n_canceled, failures)`;
* `cancel_opposite`: 有 `not_canceled` → 返回 **-1**(未保护,游标不前进,下轮重试);
* `reconcile`: 打印 `cancelled n/m` + REFUSED 明细;挂单按 `ok` 判断,
  拒单打印 `code + message` 且**不计入** placed。

§36 的完整保护链因此变成:
`成交 → 撤对侧腿 → 断言 not_canceled 为空 → 才推进游标`。

### 61.6 成交发生在"已掉出宇宙"的市场时,仍要能撤对侧腿

`cancel_opposite` 原先只查当日 universe 的 token→对侧 token 映射。市场若已掉出宇宙
(§60.6 已修过挂单侧),成交侧又会漏保护。

现在三级解析:
1. `st['tok_pairs']`(**持久化**的 token↔对侧 token,随 managed 集合有界保存);
2. 当日 universe 映射;
3. 兜底:`ClobTrade.condition_id` ← → `OpenOrder.condition_id`(CLOB 每张挂单和每笔成交
   都自带 conditionId)→ 撤掉同 condition 的所有挂单。

三者都拿不到 → 返回 `-1`(未保护),绝不假装成功。

### 61.7 `--live` 未设 `POLY_FUNDER` 时的默认钱包

SDK `SecureClient.create(wallet=None)` 的默认是**签名者的 deposit wallet**,会触发
`_ensure_wallet_ready()` **部署**流程(需要 Builder/Relayer API key,裸 EOA 直接报错);
而 Polymarket 网页标准账户是 **POLY_PROXY** 钱包(§60.3 已证 signatureType=1)。
现在 `build_client(live=True)` 在未设 `POLY_FUNDER` 时**自动派生代理钱包**并打印提醒,
与 `--sign-check` 走同一条路径;资金在别处时显式设 `POLY_FUNDER` 覆盖。
### 61.8 实盘状态文件:原子写 + 损坏隔离

`save_state` 改用 `pmlib.atomic_write_json`(唯一 tmp 名,避免与其它写者互踩),
`load_state` 不再**静默**回退空状态:损坏文件改名 `*.corrupt-<ts>` 并打印 WARN。
理由:state 里存着 `tok_pairs`(token↔对侧)与 `quoted_tokens`,静默清空等于丢掉
"哪些挂单归我们管"的记忆 → 孤儿单无人撤。回归测试 `test_state_persistence`。

### 61.9 本轮回归面(全绿)

```
test_paircap / test_shadow_state / test_exchange_v2(16) / test_adjudicate /
test_live_logic(新增 5 项: sdk_items / 撤单失败检测 / 拒单不计 / §36 游标顺序 /
                 状态持久化 + 对侧腿三级兜底) / test_settle(网络)
```
真机只读复核:`--check`、`--probe-order`(dry)、`--merge --redeem`(真钱包 17 可合并 / 11 可赎回)、
`--loop`(dry,2 轮)、`--sign-check`。
### 61.10 权威磁带:去重键漏了 `wallet`(0.4% 真实成交被吞)

`sweeper.py` 的打印去重键是 `(ts, cond, asset, price, size, side)`。抽样 12 个最活跃市场
(3632 行 API 数据)实测:**0.96% 的行在该键上碰撞,其中 15 行是不同钱包的两笔真实成交**
——它们被当成重复行丢弃。`shadow.py` 的跨文件(gt+trades)去重键同样漏了钱包。

修复:两处键都加入 `wallet`(新增 `sweeper._pkey()`)。重启后第一个 sweep 周期
**新增 +119 笔**此前被吞的打印(从 6h 窗口里回捞),方向与预期一致。

> 影响面:轻微**低估**成交密度 → 影子盘成交略偏保守;修后更贴近真实成交流。

同时量清了 sweeper 的「500 行上限」是否安全:最活跃市场在任意 5 分钟窗口内最多
**40 笔**(一次 pull 上限 500,扫描周期 ~4 分钟,692 个市场)→ 12× 余量,权威口径成立。

### 61.11 守护进程 watchog:陈旧 `.pids` + 重复实例 + 误杀风险

三个问题,全部实测复现并修好:

1. **`.pids` 会陈旧**:`.pids` 里的 `watchdog` 条目是一次早已退出的实例(45148),
   而真实守护进程是 51284。watchdog 从不写自己的 pid,也不刷新已存活进程的 pid
   (只有重启时才写)→ 现在每轮 tick 都对齐**真实 pid**,启动时写入自身 pid。
2. **重复实例无人管**:两个 shadow 共用一个 state 文件会互相覆盖。现在检测到重复时,
   保留 `.pids` 里记录的那个(若还活着),否则保留最老的,其余先 `SIGINT`(优雅退出,
   保存状态)再 `SIGTERM`。
3. **`pgrep -f` 会匹配任何命令行里含该文本的进程**(编辑器、grep、shell 一行命令)。
   实测:第一版去重逻辑**误杀了发起测试的 shell**(exit 143)——
   因为它的命令行里正好含有被匹配的脚本文本。
   现在「杀重复」前必须通过**严格身份校验** `is_daemon()`:argv[0] 必须是 python 解释器、
   脚本名一致、且后续 flag **完全相同**;不通过者只算「有东西在跑」(不重启),**绝不动手**。

端到端验证:用一个命令行含 `scripts/shadow.py --value-gate` 但非 python 的诱饵进程
(`sh -c while true... scripts/shadow.py --value-gate --minutes 1440`) →
watchdog 连续两轮未杀它、未重启、真身与 shell 均无恙。
新增回归 `scripts/test_watchdog.py`(重启/pid 对齐/去重两种情形/严格身份校验/陌生进程不杀),
且**测试不触碰仓库真实 `.pids`**(用临时目录)。
---

## §62 影子的队列位置假设:从「定性边界」变成**可测量、可给上下界**

影子成交模型是「有成交打到我们的价 → 我们成交」。真实价档是 **FIFO**:同价上排在前面的
maker 先被吃。此前这条只写成一句"影子 realized 是上界"。本轮把它变成测量,并给出
**悲观下界**。

### 62.1 方法(`scripts/queue_check.py`)

用 recorder 的盘口快照(**最优买价 + 该价位挂量**,每 ~2 分钟一张)+ 影子事件日志里
每笔成交的(我们的报价价、成交量、成交渠道、`print_ts`),把每笔影子成交分类:

| 类 | 判定(打印时刻) | 含义 |
|---|---|---|
| A | 我们价 **>** 真实最优买价 | 该价位只有我们 → **确定队首** |
| B | 我们价 = 最优价, 打印量 > 该价位挂量 | 该档被吃穿 → 我们吃到剩余 → 可辩护 |
| B_ | 我们价 = 最优价, 打印量 ≤ 挂量 | 前面的 maker 能把量全吃掉 → **可能轮不到我们** |
| C | 我们价 < 最优价 | 我们排在更优价后面 |
| ? | 快照缺失/过期(>5min) | 无法判定 |

再做一次**只保留 A+B 成交**的事件重放(合并规则与 `shadow.do_merges` 相同)→ 得到
「完美队列下界」。为避免跨 state 重置混用两个纪元,默认按 `state.json` 的
`fills_count` 对齐事件尾部(`--no-align` 关闭)。

### 62.2 实测(对齐纪元:对称盘 665 笔 / 门控盘 553 笔)

```
对称盘 data/shadow             门控盘 data/shadow_vg
A  队首        58.6% (60%量)    A  队首        52.1% (56%量)
B_ 可能轮不到   38.6% (30%量)    B_ 可能轮不到   44.5% (35%量)
C  更优价在前    1.4%             C  更优价在前    1.6%
?  不可判        1.2%             ?  不可判        1.4%

realized 按记账        $38.07          $14.17   (state: $39.93 / $14.04 ← 复算吻合)
realized 只算队首      $14.32          $ 9.02   ← 悲观下界
依赖同价成交的比例      62.4%            36.4%
```

结论(决策级):

1. **两个盘在悲观下界下仍为正** → 策略的 realized 不是纯粹的队列幻觉。
2. 但**对称盘有 62% 的 realized 依赖"同价有人排在我们前面"的成交**,门控盘只有 36%
   → 门控盘(只在腿价 ≤ 模型公允值时挂)**对队列假设更鲁棒**。
3. A/B 差距从 +$25 收窄到 **+$5.3**(仍是对称盘胜,但薄)。

### 62.3 已知歧义 + 已加的仪器化

> **勘误(§63.6)**:62.2 的结论 2「门控盘对队列假设更鲁棒」是**样本错配**(门控盘
> 只有 11Z 之后的数据 + epoch 汇总把 A 类占比随小时的漂移混在一起)。放到同一窗口
> 用三个仪器对照,答案相反:对称盘更耐队列。详见 §63.6。


类 B_ 的判定依赖「打印时另有 maker 与同价」——**谁先到这个价位无法回溯**(我们的报价
是虚构的,不在真实盘口里)。

因此给 `shadow.py` 加了**报价时刻仪器化**:建 interval 时记录该腿当时的真实最优买价与
挂量(`q_bid`/`q_bid_sz`),成交事件里一并落盘。未来的成交可**决定性**分类:

* `q_bid < 我们价` → 我们**开了一个此前不存在的价位** → 后来者都在我们后面 → 队首;
* `q_bid == 我们价` → 我们**加入已有价位**,`q_bid_sz` 就是排在我们前面的量;
* `q_bid > 我们价` → 我们挂在更优价后面。

`queue_check.py` 已优先用这套字段(旧成交自动回退到快照法,并把两个 cohort 分开报数)。
影子盘已重启加载该逻辑。
**仪器化已实测生效**:重启后新建的 interval 立即带上真实盘口(样例:
`price 0.09 / q_bid 0.09 / q_bid_sz 30.0`,即我们**加入**了一个 30 股在前面的价位;
另一例 `price 0.10 / q_bid 0.09` 即我们**开出新价位**)。老 interval(重启前建)遗留
`q_bid=null` 会自动回退快照法,并在 cohort 计数里单列,不会污染结论。

`status.py` 新增一行常驻显示:`booked $X / queue-head-only $Y (head fills Z%)`,
两个盘各一行 —— 上实盘前的"诚实下界"随时可见。

回归:`scripts/test_queue_check.py`(quote-time 四类判定与优先级、快照回退与过期→`?`、
重放只保留指定成交、state 纪元对齐)。
---

## §63 队列重放:把「队列位置」直接做进 P&L(§62 的严格版)

§62 是**事后分类**:先接受影子的全部成交,再按快照把每笔标成 A/B/B_/C/?,最后只留 A+B 求下界。
它有个结构性乐观:类 B(打印量 > 该档挂量)被当作「我们吃到**全部**」,而真正的 FIFO 下
即使该档被吃穿,我们也只拿到**剩余量**。§62 的 `B_` 又依赖「打印时同价上有多少量」这个
只能间接推断的量。§63 不再分类,而是**用显式队列模型把报价重放一遍**,
让队列位置直接进入成交/P&L 计算。

### 63.1 方法(`scripts/queue_replay.py`)

输入:`<state-dir>/state.json` 的 **interval**(我们真实的报价:价、量、起止时刻、报价时刻的
真实最优买价/挂量 `q_bid`/`q_bid_sz`)+ `data/tape/gt.jsonl`(权威打印)。

队列模型(每笔打印先喂给排在我们前面的人,剩下的才轮到我们):

| 报价时刻我们的价 vs 真实最优买价 | `ahead`(排在我们前面的量) |
|---|---|
| 我们价 **>** 最优买价 | 0 —— 这个价位是我们**开**的,后来者都在我们后面 |
| 我们价 **=** 最优买价 | `q_bid_sz` —— 我们**加入**已有队列 |
| 我们价 **<** 最优买价 | `q_bid_sz` —— 我们排在更优价后面(下界:更深的档未建模) |
| 缺 `q_bid`(§62.3 仪器化之前建的 interval) | 用报价时刻的盘口快照回退;连快照都没有 → 0 并**计数上报** |

渠道语义与影子完全一致(direct:同腿 SELL 且 px ≤ 我们价;mint:对腿 BUY 且 1-px ≤ 我们价);
`pair-cost cap` 也在成交时逐笔执行(与 `shadow.process_prints` 同构)。

两种模式:
* `--mode queue` FIFO 模型(默认,要看的数);
* `--mode optimistic` `ahead := 0`,复现影子的成交模型 —— 用它做**自检**(`--validate`)。

两种视图:
* **seeded**(默认):从**事件日志反推**窗口起点的库存再重放(见 63.2);
* `--no-seed` **flow**:零库存,只统计「双腿都在窗口内成交」的配对 —— 更保守的纯流量视图。

### 63.2 两个必须修的坑(都是先错后对的实测)

1. **REBUILD:绝不能从 `state.remaining` 起步。** `remaining` 已经被影子把窗口内那些打印
   扣过一次;重放又把同一批打印从头喂一遍 → **双重扣减**。首测 coverage 只有
   **37%(46/126)**。改成每个 interval 从**原始 `size`** 重建后 → **96%(120/128)**。
   重放必须整体理解为「这 2h 这些报价能挣多少」,而不是对 `state.realized` 的增量。
2. **种子库存要从事件日志反推,不能从 positions 倒扣。** 窗口起点若为零库存,
   「一条腿在窗口前买入、另一条腿在窗口内买入」的收益全部看不见:实测 realized 只有
   **$1.46**,而影子同一窗口账面是 **$4.47**。正确做法是把整个 epoch 的 fill 按
   `print_ts`、settle 按 `ts` 重放(边界自洽:结算前的 merge 只可能吃掉 `print_ts` 更早的
   fill),反推出窗口起点的库存/成本再开跑 → 复现 **$3.68–4.14 vs 账面 $4.06**。
3. **`ahead` 语义 bug(本轮自查发现)**:旧实现只要 `q_bid` 存在就扣 `q_bid_sz`,
   连「我们开出新价位」(价格高于当时最优买价)也扣 —— 与文档模型自相矛盾。
   修正为 `price > bid → 0`,并把 `head/join/behind/?` 分类与 `ahead` 统一到同一个
   `levels` 视图上。

### 63.3 实测(滚动 2h 窗口,2026-10-14 15:25 CST,窗口 13:17–15:25)

| | 对称盘 `data/shadow` | 门控盘 `data/shadow_vg` |
|---|---|---|
| 窗口内 interval | 8454(head 63% / join 37%) | 9197(head 56% / join 44%) |
| 队列吸收的量 | 2058 / 7500 触及我们价位的打印量 | 2704 / 9483 |
| 影子模型(seeded 视图) | 125 笔 → realized **$3.68** | 155 笔 → **$3.61** |
| **FIFO(seeded 视图)** | 78 笔 → **$3.27**(−11%) | 93 笔 → **$2.48**(−31%) |
| 影子模型(flow 视图) | $1.16 | $1.09 |
| **FIFO(flow 视图)** | **$0.97**(−16%) | **$0.26**(−76%) |
| 影子同窗口账面 | $4.06 | $3.83 |
| 自检 coverage(optimistic) | 94%(120/128) | 96%(150/157) |

结论:

1. **FIFO 下两个盘仍为正** → 策略的 realized 不是队列幻觉(与 §62 一致)。
2. 但队列惩罚**不对称**,而且比 §62 读出来的更重:对称盘只掉 11~16%,
   门控盘掉 31%(seeded)/ 76%(flow)。**§62「门控盘对队列更鲁棒」的初读被推翻** ——
   那正是类 B「全量成交」假设的系统性偏差:门控盘 join 已有价位的比例更高(44% vs 37%),
   每次 join 都被 §62 高估,被 §63 正确折价。
3. flow 视图(零库存、只算窗口内双腿闭合)里门控盘几乎归零($0.26):
   它的配对更依赖「每一笔都能拿到」,也就更依赖队列位置。
4. 因此上实盘的「诚实下界」应引用 **§63 FIFO(seeded)**;`--no-seed`(flow)是更保守的另一口径。
   §62 的「只算队首」(硬过滤)是**另一种**、更粗暴的悲观口径,不能直接与本节数字比大小
   —— 两者的差别在 63.6 里做了同窗口对照。

### 63.4 已知边界(写在前面,避免过度解读)

* **2h 滚动窗口**:state 只保留最近 2h 的 interval,所以这是「稳态最近 2h」的口径,
  不是全 epoch;seeded 视图含「窗口开始前就持有的库存」的兑现收益(对做市商是真实稳态口径),
  flow 视图则完全不含。
* **窗口按 `print_ts` 划分**:被影子在窗口内记账、但打印时间在窗口前的成交(每窗口约 19 笔)
  归上一个窗口,不重复计。
* 快照回退的 `ahead` 是近似(用最优档的挂量代表我们价位前面的量);
  未知 → 0 且计数(当前 0 个未知)。
* 合并时机:重放是「成交即合并」,影子是每周期(90s)合并一次 —— 对 2h 总量无影响。
* 自检 coverage 96% 而非 100%:影子同时吃 `trades.jsonl`(窗口内只有 8 条不在 gt.jsonl)、
  pair-cap 的候选重定向差异、以及窗口边界。

### 63.5 常驻化

* `status.py` 新增一节:`shadow model $X / FIFO $Y (n/m fills, desk booked $Z)` 两行;
* `adjudicate.py`(每小时常驻)每次同时打印该行,并把结果**追加**到
  `data/queue_replay.jsonl`(滚动证据,裁决时可直接看趋势);
* 回归:`scripts/test_queue_replay.py` —— REBUILD 语义、FIFO head/join、未知 ahead 计数、
  pair-cap + $1 合并记账、窗口闭合、coverage 口径、事件日志反推种子库存与窗口账面。

### 63.6 同窗口交叉核对:与 §62 的口径分歧从哪来

§62 的 epoch 口径说「门控盘对队列更鲁棒」($14.59/$38.43=38% vs $9.18/$14.82=62%),
§63 的 FIFO 说相反。把两个仪器放到**同一个窗口、同一批成交**上,分歧就消失了
(2026-10-14 13:28 起,对称盘 116 笔 / 门控盘 146 笔窗口内成交):

| 同窗口口径 | 对称盘 | 门控盘 |
|---|---|---|
| §62 硬过滤(只留 A 类,零库存) | $1.04 / $1.30 = **80%** | $0.27 / $0.54 = **50%** |
| §63 FIFO(flow,零库存) | $1.10 / $1.22 = **90%** | $0.16 / $1.11 = **15%** |
| §63 FIFO(seeded) | $3.21 / $3.44 = **93%** | $3.13 / $4.31 = **73%** |
| 影子模型同窗口账面 | $3.88 | $4.53 |

三个仪器**同向**:当前行情段里对称盘比门控盘更耐队列。分歧的真因是 **A 类占比随
行情/时间漂移**,epoch 汇总把不同时代混在一起了(§62 的 epoch 数还叠加了
「早期账单决定后期库存链」的蝴蝶效应):

```
逐小时 A(队首)占比        09Z    10Z    11Z    12Z    13Z    14Z    15Z
对称盘                    84%    77%    60%    52%    57%    47%    52%
门控盘                     -      -     58%    47%    53%    38%    50%
```

所以 **§62.2 的结论 2「门控盘对队列假设更鲁棒得多」应视为被本节推翻**:那是
「门控盘只有 11Z 之后的数据 + epoch 汇总」造成的样本错配;在**可比的窗口**上,
两个仪器都给出相反且一致的答案。§62 仍然有效的是它的分类学(A/B/B_/C 占比、
"B ≡ 全量成交"这个乐观假设的存在性)和对「不是队列幻觉」的佐证。

**决策影响**:目前 A/B 的累计 realized(对称 $40.30 / 门控 $14.68)与队列鲁棒性
(§63)两项都指向对称盘;门控盘唯一的原始卖点(队列更鲁棒)在严格仪器下不成立。
最终裁决仍以明日结算后的 `adjudicate.py` 为准(见 §64 待写)。
---

## §64 结算事前登记:把「模型 vs 市场 vs 实际」在结算前写死

结算是这套系统唯一无法回滚的检验,也是最容易被事后解释的一步(「这个桶本来就不该
买」)。所以本轮加了一个**事前登记**节点:在结算发生之前,把每个持仓的两种兑现预测
冻结到磁盘。

工具:`scripts/preregister_settle.py` → `data/prereg/prereg_<UTC date>_<arm>.json`
(记录 state 文件 sha1、逐仓位的 `p_yes` / 市场中间价 / 预期兑现额;**拒绝覆盖**已有文件,
保证不可篡改)。回归:`scripts/test_preregister.py`(聚合口径 / 不覆盖 / 对已结算市场
的 `--verify` 记账)。

### 64.1 冻结记录(2026-10-14 15:34 CST)

| arm | 结算批次(`end`) | 仓位 | 成本 | **模型预期兑现** | **市场价隐含兑现** |
|---|---|---|---|---|---|
| 对称盘 | 10-14T12:00Z | 92 | $769.88 | *(无模型,见 64.2)* | $697.32 |
| 对称盘 | 10-15T12:00Z | 93 | $710.38 | $781.42 | $687.91 |
| 门控盘 | 10-14T12:00Z | 87 | $680.64 | *(无模型)* | $638.23 |
| 门控盘 | 10-15T12:00Z | 106 | $841.49 | $1,148.82 | $812.86 |

两个读法(都由明天实际结算裁决):

1. **市场价把我们现在的库存估得低于成本**(10-15 批次:市场隐含 $687.91 < 成本 $710.38)
   —— 即按当前盘口平仓会亏。这是做市库存的正常形态(我们吃的就是 taker 不想要的腿),
   但它把风险也说清楚了:兑现完全取决于**天气层是否比市场更准**。
2. **模型认为库存是赚的**(10-15 批次 $781.42 > 成本 $710.38),门控盘尤其激进
   ($1,148.82 vs 市场 $812.86)。`eq_wx` 与市场价的裂口就在这里;明天实际结算会
   直接告诉我们谁对。

### 64.2 10-14T12Z 批次的模型登记缺口(诚实记录)

天气层在事件的**当地观测日**开始之后就不再给该事件定价(否则会把「已观测极值」
当成预测 —— 档位被钉成 0/1)。所以 10-14 的桶在今天 14:33 CST 之后的 probs 文件里
已经不存在(现存 3 个 probs 文件只含 10-15/10-16)。因此:

* 10-14 批次现在只有**市场隐含**的事前登记,**没有模型登记**;
* 明天对该批次能做的检验:市场隐含 vs 实际(以及不依赖模型的 realized+settled A/B 对比)。

**前向修复(已完成)**:影子的 interval 现在同时记录报价时刻的模型 p_yes(`q_pyes`),
成交事件一并落盘 —— 此后每个仓位天然带着「成交时刻的模型看法」,任何 cohort 都能
等价于自动事前登记。两个影子盘已重启验证字段生效(样例
`price 0.55 / q_bid 0.55 / q_pyes 0.2318`)。

### 64.3 结算后的固定流程(判定标准先写在结算前)

```bash
python3 scripts/reconcile_settle.py                  # 持仓 vs 实际结算
python3 scripts/preregister_settle.py --verify data/prereg/prereg_2026-10-14_data_shadow.json
python3 scripts/preregister_settle.py --verify data/prereg/prereg_2026-10-14_data_shadow_vg.json
python3 scripts/adjudicate.py                        # realized+settled(含 §63 FIFO 行)
python3 scripts/gate_scorecard.py --days 14          # 门控 vs 已结算结果
```

判定标准(事前写死):

1. 10-14 批次 **ACTUAL ≈ 市场隐含** → 天气层在尾部没有优势,`eq_wx` 是虚的;
   **ACTUAL ≈ 模型预期** → `eq_wx` 可信(该批次无模型登记,以 10-15 批次的 model 列替代检验)。
2. A/B 终判只用 **realized+settled**(绝不引用 `eq_wx`);
   若两盘打平,则以 §63 的 FIFO 口径为第二判据。
3. `--verify` 的 Brier 只对「有模型登记」的已结算仓位计算,样本量随批次累积。
---

### 63.7 报价位置的反事实实验(`--shift-joins`)

队列重放还能回答一个策略问题:**如果我们永远站在队首,会不会更赚?**
`queue_replay.py --shift-joins` 把每个 JOIN 型报价上移 1 tick(变成 HEAD,`ahead=0`),
并拒绝会上穿 ask 的(那会变成 taker,post-only 拒单),然后用**同一批打印**重放。

实测(冻结 2026-10-14 15:41 CST,滚动 2h):

| | 对称盘 | 门控盘 |
|---|---|---|
| JOIN 占比 | 37% | 45% |
| 拒绝上移(会穿 ask) | 275 | 526 |
| FIFO fills 基线 → 上移 | 54 → **100**(+85%) | 62 → **120**(+94%) |
| FIFO realized(seeded)基线 → 上移 | $3.07 → **$2.99**(−3%) | $3.29 → **$3.32**(+1%) |
| FIFO realized(flow)基线 → 上移 | $0.96 → **$1.03**(+7%) | $0.06 → **$0.23**(4×,绝对值极小) |

结论:

1. **队列位置的成本就是 1 tick**:上移能拿回 +85~94% 的成交量,但每笔少赚 1 tick,
   seeded 口径下 realized 基本持平 → 「排队 vs 抢价」在已观测的成交上**近乎等价**。
2. flow(冷启动)口径下上移略好(+7% / +$0.17),说明**没有存量库存时**更激进的挂价
   有点优势,但没有量级差异。
3. 因此队列位置**不是** P&L 的主要杠杆(与 §63.3 一致:队列惩罚 11~31%,而主动上移
   并不能改善)。现行规则(模型价允许时 improve 1 tick,否则 join 收下那一 tick 的边际)
   被这个实验验证是合理的。
4. **限制**:重放假设打印外生(无需求弹性)。真实盘口里挂到队首会改变 taker 的选择
   (可能吃到更多,也可能吃到更毒的流),模型无法表达 —— 本实验只能说明
   「在已观测到的打印上,上移不划算」,不能说明真实世界里上移无益。

---

## §65 资金效率:A/B 的第二判据

§62-63 的 A/B 都用**绝对美元**,但真正上实盘时约束是**有限资金**。用事件日志重建
每时每刻的库存成本(成交扣现金进库存,merge/settle 把现金还回来),得到:

* `avg inventory`(时间加权平均库存成本)= 这条策略实际占用的资金;
* `turnover` = 累计成交名义额 / 平均库存;
* `realized / avg inventory` = 单位占用资金的收益(epoch 口径);
* `holding` = Little 定律 L/λ(平均库存股数 ÷ 成交速率),即一条腿平均压多久。

**公平窗口**:两个盘不是同时启动的(门控盘 11:04 才有数据),所以按**重叠窗口**
(2026-10-14 11:04 起 4.63h)对比:

| | 对称盘 | 门控盘 |
|---|---|---|
| 窗口内成交名义额 / 股数 | $2,233.9 / 5,307.5 sh | $1,999.6 / 5,001.4 sh |
| 平均库存 | $2,075.27 | $1,048.08 |
| realized | $+38.63 | $+15.38 |
| **realized / 平均库存** | **+1.86%** | **+1.47%** |
| turnover | 1.08x | 1.91x |
| holding(L/λ) | 4.38h | 2.58h |

结论:

1. **资本维度上对称盘仍然赢,但优势小得多**:绝对 realized 是 2.5:1,单位资金收益只有
   1.26:1。门控盘用**一半的库存**挣到了 40% 的钱。
2. 门控盘的真实短板是**资金利用率不足**(同样的窗口,它只敢投 $1.0k 库存、拿到的
   绝对收益低),而不是「单位资金不赚钱」—— 它只是没那么激进地吃单。
3. 样本只有 4.6h,任何「日化/年化」外推都不可靠;这里的数字只用于**两盘相对比较**。
4. `adjudicate.py` 的裁决输出已加入该口径(默认打印重叠窗口的 capital 行),
   `scripts/capital_efficiency.py` 可单独复跑;回归 `scripts/test_capital_efficiency.py`
   (库存序列、子窗口起点、Little 定律口径)。

**当前三轮判据汇总(都指向同一侧)**:

| 判据 | 对称盘 | 门控盘 | 胜者 |
|---|---|---|---|
| 累计 realized(epoch) | $40.49 | $15.38 | 对称 |
| 队列鲁棒性(§63.6 同窗口三仪器) | 90~93% | 15~73% | 对称 |
| 单位资金收益(§65 重叠窗口) | +1.86% | +1.47% | 对称 |
| 资金利用率(turnover) | 1.08x | 1.91x | 门控 |

门控盘唯一赢在周转率;若未来要重新评估它,应当测的是「提高门控盘的挂单量/覆盖面」,
而不是继续论证它的队列位置优势(§62.2 的旧读法已被 §63.6 推翻)。
---

## §66 结算前的「市场定论」标记:`cohort_mark.py`(以及对 §64.1 的一处修正)

### 66.1 方法

温度市场在**观测日结束之后、正式结算之前**通常已经收敛:死桶报 0.001,活桶报 0.999。
所以用**当前 CLOB 价**给每个持仓打标,就是结算的一个近乎无偏的预估 —— 而且它比结算早
若干小时,可以拿来检验 `eq_wx`(我们自己的模型标记)。

`scripts/cohort_mark.py --end <endDate>`:逐条件取 `clob.polymarket.com/markets/<cond>`
的 YES 价(pmlib 缓存),算 `yes*py + no*(1-py)`,并按
`dead(<2c) / locked(>98c) / contested` 分组。

### 66.2 实测(2026-10-14 约 15:50 CST,`10-14T12:00Z` 批次)

| | 对称盘 `data/shadow` | 门控盘 `data/shadow_vg` |
|---|---|---|
| 仓位 n | 92 | 87 |
| 成本 | $769.88 | $680.64 |
| **当前 CLOB 标记** | **$781.79(+$11.90,+1.5%)** | **$716.66(+$36.02,+5.3%)** |
| dead<2c 组 | n=27,$256.64 → $282.06(+25.43) | n=26,$260.88 → $310.67(+49.79) |
| locked>98c 组 | n=4,$4.05 → $0.43(−3.62) | n=4,$6.06 → $11.21(+5.15) |
| contested 组 | n=61,$509.20 → $499.30(−9.90) | n=57,$413.70 → $394.78(−18.91) |
| **两盘合并(去重条件)** | 109 个条件:$878.80 → **$888.10(+$9.31,+1.1%)** |

读法:两个盘的 10-14 批次在结算前都是**小幅为正**,利润全部来自「死市场里的 NO 腿」
(我们在市场判定之前买到的赢方腿),未定盘口部分是负的(买入后中间价对我们不利,
是库存的常态)。门控盘在这一批更赚,因为它只买 ≤ 模型公允值的腿 —— 也就是更常买到
这些后来变成赢家的便宜腿。

### 66.3 修正 §64.1 的「市场价隐含兑现」

§64.1 那一列用的是 `_books_last`(我们记录的盘口快照),算出 10-14 批次 −$73/−$42。
**但市场一旦掉出宇宙,recorder 就不再刷新它的盘口**:10-14 批次的市场几小时前就已
掉出(`universe()` 按 gamma 的 `active/closed` + `endDate` 过滤,而 CLOB 此时仍在
`accepting_orders: True` 地交易它们)。所以那一列是**陈旧快照**,不是市场共识。

用当前 CLOB 价重算后符号翻转:

| 口径 | 对称盘 10-14 | 门控盘 10-14 |
|---|---|---|
| §64.1 快照口径(陈旧) | $697.32(−$72.57) | $638.23(−$42.41) |
| §66 当前 CLOB 口径 | $781.79(+$11.90) | $716.66(+$36.02) |

**结论修正**:市场并没有认为这批库存必亏;「市场比我们悲观」这个说法在 10-14 批次上
不成立。`preregister_settle.py` 已新增 `--clob`(当前 CLOB 价列,带缓存),
今后的登记同时冻结「模型 / 快照 / 当前 CLOB」三个口径。

同时这解释了 §64.2 的另一个假象:我们以为天气层「停止定价」了 10-14 事件,其实
`annotate()` 并不按日期过滤 —— 是**宇宙**先把这些市场剔除了(见 `universe()` 的
`active/closed` 过滤),`annotate()` 只覆盖宇宙内的市场。天气层对这些桶的最后一次
定价写在 `data/weather/pyes_ledger.jsonl`(append-only 台账)里,可用它做真正的
事后评分。

### 66.4 明日核对

结算后 `cohort_mark.py` 的 mark 与 `preregister_settle.py --verify` 的 ACTUAL 应当
接近一致(差值 = 「提前一天用市场价预估结算」的误差),这本身是一次有意义的校验;
若差得远,说明收敛价在结算前并不可信,以后的事前登记就得以 CLOB 口径为主。

回归:`scripts/test_cohort_mark.py`(赔付数学、dead/locked/contested 分组、无价仓位
计入成本但不计入标记 —— 绝不悄悄按 0 估值)。

## §67 诚实权益曲线:realized / 自评 / 市价三个口径差多远

影子盘此前只有两个数字面:事件日志的 `realized`(只认已配对/已结算)与 state.json 的
`eq_mkt`/`eq_wx`(瞬时自评)。谁都回答不了「账面随时间怎么走、走路时市场认不认这个价」。
本节把它做成一个可复跑的工具 `scripts/equity_curve.py`。

### 67.1 方法

```
equity(t) = cash(t) + Σ_cond [ yes(t)·mark_yes(t) + no(t)·mark_no(t) ]
```

- 重建是 **state-anchored 反向退账**:state.json 在右端精确,事件日志( fill/merge/settle)
  往回退 —— 起点 = 当前持仓 − 全部事件,再正向走路。影子盘每次重启前的旧世代
  事件默认不采样(采样从 `state.started` 起),避免把数次状态手术混进同一条线。
- `realized(t)` 同法退账(merge gain / settle pnl),`cash(t)` 同法退账。
- **四个 mark 口径全部显式列出,不允许偷偷挑一个**:

| 口径 | 来源 | 性质 |
|---|---|---|
| tape | 我们录的最后一笔盘口中间价 | 市场掉出宇宙后会冻结 → 打 stale 标 |
| flat 0.5 | 影子盘自己的约定(book >15min 未更新按 0.5 计) | 与 `state.eq_mkt` 对账,差 <$3 |
| hist | CLOB `prices-history` 最后一笔成交价(10min 粒度、逐 token、本地缓存) | 掉出宇宙后仍然有效 |
| book | CLOB 实时订单簿 bid/ask(force 抓取,落盘时间戳) | "现在"的最强证据 |

### 67.2 实测(2026-10-14 16:09 CST,5min 网格,216-217 个样本)

| 终值口径 | 对称盘 | 门控盘 |
|---|---|---|
| tape mid(49%/42% 库存陈旧) | −$63.05 | −$63.32 |
| tape bid(悲观清理价) | −$149.37 | −$153.09 |
| flat 0.5(= 盘子自评 eq_mkt) | +$257.20 | +$254.81 |
| **CLOB hist(最后一笔成交)** | **+$7.39** | **+$20.76** |
| **CLOB book mid(实时盘口)** | **−$17.82** | **+$6.53** |
| CLOB book bid | −$61.84 | −$42.49 |
| 同期 realized | +$41.09 | +$15.58 |
| 同期 eq_wx(模型自评) | +$402.34 | +$624.05 |

**四个口径横跨 −$63 到 +$624**,这就是「账面权益」在结算前的真实不确定度。
tape 与 flat 两口径的两个理由都在别的节点找到过(§64.1 / §66.3):
tape 在掉出宇宙后冻结,flat 把「最后一笔是 0.002 的死市场」按 0.5 计。两个 CLOB 口径
覆盖 99-100% 库存价值,彼此差 $14-25(最后一笔 vs 现盘口),是当前唯一可信的"账面"。

### 67.3 三个修正 / 发现

1. **`markets/<cond>` 文档的 `price` 字段不可信。** `pmlib.fetch` 是永久缓存,文档可能
   是几天前抓的。实测:某市场 doc 说 Yes 0.07,实时订单簿是 **0.99/0.996**;另一个 doc
   说 0.5/0.5,实际 NO 侧 bid 0.999、YES 侧只有 ask 0.001。`--clob` 因此改为直接抓
   `/book?token_id=`,token id 取自 doc(不可变),价格用 force 抓并落盘时间戳
   (`data/clob_now.json`)。这个坑是 §66 那次「CLOB 翻转」的同源兄弟:凡是 `price` 字段
   都要问一句"这个缓存多老了"。
2. **tape 曲线在宇宙掉出之后系统性偏低**(不是噪声):49%/42% 的库存价值躺在 >10min
   陈旧的快照上,而 CLOB 历史显示这些市场后来几乎全部朝「更像我方赢」的方向收敛
   (与 §66 的 +$85 翻转同源)。所以"账面一路阴跌到 −$63"里有一半是标记残缺。
3. **自评 `eq_wx` 不能当账面**(+$402/+$624 vs 市价 ±$20):它是天气层 p_yes 的自评,
   结算前没有市场背书;但它也是模型相对市场的"分歧仓位"清单,今晚结算就是它的判卷。

### 67.4 曲线形状(hist 口径,每小时)

| 时刻 | 对称盘 mid | 对称盘 hist | 门控盘 mid | 门控盘 hist | 库存(对称/门控) |
|---|---|---|---|---|---|
| 11:0x | +0.12 | +2.28 | +12.69 | +12.69 | $146 / $0 |
| 12:00 | −26.63 | −22.34 | −36.29 | −34.44 | $710 / $674 |
| 13:0x | −40.38 | −8.70 | −27.94 | +45.40 | $1020 / $909 |
| 14:0x | −42.74 | +45.45 | −52.08 | +25.43 | $1186 / $1254 |
| 15:0x | −47.14 | +44.52 | −52.62 | +19.14 | $1366 / $1419 |
| 16:0x | −50.44 | +7.39 | −63.41 | +12.57 | $1447 / $1511 |

真实回撤集中在中午(对称盘 hist 谷 −$55.15,门控盘 −$41.10),下午随死市场收敛回升
(对称盘峰 +$51.42,门控盘 +$61.24)。也就是说当日 P&L 的形状是「上午逆风、下午收敛」,
而不是 tape 口径画的「一路阴跌」。这个形状和 §65 的持有时间(4.4h/2.6h)互相吻合:
利润不是来自持续持有,而是来自「耐心等到市场朝我方收敛」。

### 67.5 A/B 第四判据:市价口径下两边是平的(赢家取决于用哪个口径)

| 判据 | 赢家 | 幅度 |
|---|---|---|
| realized | 对称盘 | +$41.1 vs +$15.6 |
| 队列鲁棒(§63) | 对称盘 | A-only 80% vs 50%;flow 90% vs 15% |
| 资金效率(§65) | 对称盘 | +1.86% vs +1.47% |
| **市价权益(本节)** | **门控盘**(两个 CLOB 口径都是) | hist +$13.4;book +$24.4 |
| 模型自评 eq_wx | 门控盘 | +$222 |

对称盘的 realized 领先是用**未实现浮亏**换的:live 口径下它的开仓账面 −$17.8
(相对 realized 是 −$58.9 的浮亏),门控盘 +$6.5(浮亏仅 −$9.1)。两边差额($30-47)
小于单一标记方法内的口径噪声($14-25),所以「谁更优」在这一层**不下结论** —— 今晚
21:00 CST 的结算(§64.3 的既定流程)才是这一层的终判。判定标准已写死:若 live 口径的
浮亏差在结算后消失(即对称盘的 deep-stale 库存按 CLOB 收敛价兑现),对称盘的
realized 领先就是真的;若浮亏成真,则门控盘在权益口径反超,需要重估对称盘的
「无门控」是否在死市场里接了太多下跌中的刀。

### 67.6 用法 + 回归

```bash
python3 scripts/equity_curve.py                      # tape/flat 两口径(离线,秒级)
python3 scripts/equity_curve.py --clob               # + 实时订单簿(--json/--csv 输出)
python3 scripts/equity_curve.py --clob --clob-history # + CLOB 历史价全曲线(首次约 2.5min,
                                                      #   缓存在 data/clob_history/<token>.json)
```

回归:`scripts/test_equity_curve.py`(state 反向退账、买在中间价权益不动、merge 现金流、
future-book/no-book 的陈旧标记、flat 口径、子窗口、回撤/水下占比/TWA、CSV 导出)。
产物:`data/equity_curve.csv`(长表,含 stale_frac/hist_cov)、`logs_equity_curve.txt`。

### 67.7 常驻化与可见性

- `adjudicate.py --watch` 现在带 `--equity-live`(watchdog 表已更新):每小时裁决行里
  多一行四种口径的市价权益 + 一行 CLOB hist/live-book,同时打印 `stale%`。
  `market marks: mid $-65.04 (vs realized $-106.24)  flat $+255.20  stale 47%  maxDD $70.24`
  / `equity (CLOB hist) $+7.90   (live book $-19.31 / bid $-65.34)`。
  实测一轮 7.4s(缓存命中;首轮含抓取约 2-3 分钟),不阻塞主流程。
- `status.py` 的每个影子段新增一行 `market marks: equity(mid) ... flat ... stale ... maxDD`。
- 守护周期从 24h 提到 **7 天**(`--minutes 10080`),覆盖 10-14T12Z(今晚)与 10-15T12Z
  (明晚)两个结算窗口,避免裁决/采集在结算前一刻自然到期。
- `data/clob_history/` 落盘逐 token 的 CLOB 成交价历史(每天 `interval=1d`,滚动),
  `data/clob_now.json` 落盘实时盘口快照(带抓取时间戳,`--max-age` 900s)。

## §68 结算守卫:closed 但未决的市场绝不能被"结算"

写 §67 的 CLOB 取价时顺手审计了结算路径,发现一个**会永久毁库存**的隐患。

### 68.1 问题

`shadow.settle()` 与 `pmlib.resolved_winner()` 的判定是:

```python
if d.get('closed'):                       # 市场已关闭
    win = {outcome: bool(winner) for ...} # 收集两个 token 的 winner 标志
    if 'yes' in win and 'no' in win:      # ← 只要两个键都在就接受!
        ...结算...
```

但实测里存在(且很容易出现)**`closed=True` 而两个 token 的 `winner` 都是 false**
的中间态:市场停止交易 ≠ UMA 已定出赢家。此时:

- `shadow.settle()` 会写一条 `payout=0` 的 settle 事件并把仓位清零 → **库存被销毁**、
  账面记一笔全损,而且**不可逆**(state 只保存零仓位后的结果);
- `pmlib.resolved_winner()` 会把这个 `{'yes': False, 'no': False}` 写进
  `data/settled_cache.json` —— 那个缓存是**永久**的,后续 `adjudicate.py` /
  `reconcile_settle.py` / `gate_scorecard.py` / `edge_ledger.py` 全都会读到这个
  假决议,一路错到底。

证据:我们对持仓市场逐个查过 CLOB——已定赢的市场是 `closed=True` 且恰好一个
`winner=True`(抽查 6 个 10-13 桶全部如此);而未定的市场(如 `0x00aa8a2b`,
end 10-14T00:00Z 已过 8 小时)是 `closed=False`、`winner` 双双 false、价格
0.001/0.999 仍在 `accepting_orders`。也就是说 `closed=True`+双 false 的窗口即使
罕见也完全可能出现在"停止交易、等待 UMA"的几小时里 —— 而这个窗口正好是
我们每 60 分钟轮询 settle() 的时刻。我们的 92 个 10-14 仓位今晚 20:00Z 关市,
21:00 起 settle() 就会开始对着这个状态轮询。

### 68.2 修复(四处 + 回归)

审计沿着"谁读 winner/决议"全链路走了一遍,共四处:

1. `shadow.settle()`:`if win['yes'] == win['no']: continue`(未决就等下一轮;
   真·split 结算在这种表示下也无法用 winner 标志区分,同样应当等);
2. `pmlib.resolved_winner()`:只有**恰好一方为 True**才接受,并写永久缓存;
3. `cohort_mark.clob_yes_price()` 的 winner 兜底:双 false 时返回
   `(None, True, 'unresolved')` 而不是 0 —— 否则它会同时宣称"Yes 必死、No 必兑现",
   把未决市场按已定结算打进 mark;
4. `edge_ledger.winners()`(gamma `outcomePrices` 口径):只有 `p>0.99` 或 `p<0.01`
   才算定局,`~[0.5,0.5]` 的关闭未决市场直接跳过,避免污染"模型 vs 市场"台账。

回归:
- `test_settle.py` 新增**离线**打桩段:`closed=True`+双 false → 不结算、仓位原样保留、
  不写缓存;同一轮里正常市场照常结算;`closed=False` 跳过。网络段(真实已结算市场)照旧通过。
- `test_cohort_mark.py` 新增 `clob_yes_price` 打桩:未决 → `unresolved`(mark=None),
  已决 → 用 winner 标志。
- 新增 `test_edge_ledger.py`(离线):gamma 定局过滤(0.5/0.5 跳过)、三要素匹配的
  Brier 数字逐位核对(our 0.0250 vs market 0.3250)、无数据必须显式说 "no matched" ——
  这是 4g 之后"模型 vs 市场谁更准"那一步的预演。

修复后重启了两个影子进程(watchdog 60s 内自动拉起新代码),赶在今晚结算窗口之前生效。

## §69 结算后判定自动化:守望器

整个 4g 判定链(reconcile → prereg --verify → cohort_mark → adjudicate + 权益曲线)
此前需要人肉在结算后逐个跑;而结算发生在批次关市后 **数小时到过夜**(实测未决市场
关市 8 小时仍未定局,§68.1),很容易错过或在错误的时间点跑。`scripts/post_settle.py`
把它变成一个常驻守望器:

- 每 `--interval`(默认 30min)对每个 cohort 的**去重条件**做一次决议检查
  (`pmlib.resolved_winner`,永久缓存;未决的每轮重抓一次);
- 当该 cohort 的已决议比例 ≥ `--threshold`(默认 80%)时,按**冻结顺序**跑完
  4g 全链,输出 tee 到 `data/post_settle_<日期>.txt`,并写 `.done` + `.json` 摘要;
- 跑完后**不退出**(继续 idle),这样 watchdog 视其为存活守护项、
  不会重复触发;`--force` 用于人工提前重跑。
- watchdog 表里已带两个批次:`2026-10-14T12:00:00Z` 与 `2026-10-15T12:00:00Z`
  (10-14 批次:179 个条件、0 已决议,守望已就位)。

回归:`scripts/test_post_settle.py`(跨盘去重计数、阈值门控、冻结流水线顺序与
报告落盘;全部打桩、离线)。

## §70 结算彩排:五条独立路径必须收敛到同一个数

`post_settle.py` 会在今晚批次决议后自动跑完整 4g 链,但那条链此前从未在**真实规模**
的数据上端到端跑过(单测都是合成小样本)。`scripts/test_settle_rehearsal.py` 把它
在真实账本的**临时副本**上完整走一遍:时钟前移到批次 end+grace 之后、CLOB 打桩按
"最后一笔盘口"宣布赢家(mid ≥ 0.5 → Yes),不碰任何生产文件。

实测(10-14 批次,92 个条件,成本 $769.88):

| 路径 | 结果 |
|---|---|
| 1. `shadow.settle()`(打桩决议) | 92 笔结算,pay **$666.76**,pnl −$103.12;cash/realized/仓位清零逐项核对 |
| 2. `reconcile_settle.py`(结算前账本) | closed 92,pay **$666.76**,pnl −$103.12 |
| 3. `preregister_settle.py --verify`(冻结文件) | ACTUAL **$666.76**(frozen: model $0.00 / market $697.32) |
| 4. `cohort_mark.py`(独立取价路径) | mark $667.48(与 1-3 差 = 0.999/0.001 报价面额,<$1) |
| 5. `adjudicate` + `equity_curve`(结算后副本) | realized −$60.34 = 42.78 − 103.12(state 一致),剩 103 个条件(10-15 批次)未动 |

**彩排抓到一个真 bug**:`reconcile_settle.py` 的 `main()` 用了 `time.time()` 但
import 里没有 `time` —— 也就是今晚自动链的**第一步**必然 NameError 崩溃(它此前只被
单测/间接调用过,从未以脚本形态跑过)。已修并实测(现可正常打印 "closed positions: 0")。

另一个口径教训记在这里:同一批 92 个条件、同一成本 $769.88,三个口径给出三个答案 ——
**最后一笔盘口按"谁赢"二值化 −$103**(彩排用)、**冻结快照按概率期望 −$72.6**(§64.1)、
**当前 CLOB −$103+$115=+$11.9**(§66)。前两者的差 = 二值化 vs 概率期望,后者 = 快照陈旧。
今晚 ACTUAL 落地时会三选一,这正是 §64.3 事前写死的判据要检验的东西。

回归:彩排本身即回归(离线、1.5s、全打桩;`test_settle_rehearsal.py`)。

## §71 事件台账 vs state 一致性审计:三处幻影事件的完整归因 + events WAL

**起因**:capital_efficiency / queue_replay / 各类审计消费 `events.jsonl`,而
settle 与权益只认 `state.json`;两者若漂移,所有"事件口径"的数字都是错的。
新增 `scripts/ledger_audit.py`(逐条件重放 fill/merge/settle → 与 state 持仓逐腿对账,
并列出重复 fill 组),本轮把它作为常驻检查项。

### 71.1 审计锚点必须是 state 的谱系起点(否则 120 个伪差异)

盘在上午被多次"重开"(§32/§36/§39:10:03 / 10:21 / 10:41 三次以修正后代码+新 state 重开,
快照分别归档为 `state_prestationfix/v1_preclean/pre_paircap/phantomloss/pre_endfix`),
而 `events.jsonl` 是**跨重开累加**的:里面 09:08-10:49 的事件属于已归档的旧账本。
拿全量事件重放 → shadow 出现 **120 处"差异"**(多为 state 已被手动清零/重建的条件)。

修正:`ledger_audit` 默认用 state 自己的 `started`(= 当前账本诞生时刻;
shadow 10:49:13 / vg 11:01:55)做重放锚点。结果立刻干净:

| 盘 | 真实差异 | 纯浮点舍入(<1e-3) | 重复 fill 组 |
|---|---|---|---|
| shadow | **1** | 56 | 9 |
| shadow_vg | **2** | 55 | 6 |

### 71.2 三处真实差异:13:35-13:37 的崩溃-重启链(已完全归因)

| 盘 | cond | 腿 | events 重放 | state | 差 |
|---|---|---|---|---|---|
| shadow | `0x2e07075a…` | yes | 34.27 | 24.01 | +10.26 = 2×5.13 |
| shadow_vg | `0x025e9722…` | yes | 50.76 | 16.92 | +33.84 = 2×16.92 |
| shadow_vg | `0x12f2ab4f…` | no | 35.0 | 15.0 | +20 = 2×10 |

三处都是**同一个 print 被写成 3 条 fill 事件,而 state 只入账 1 次**,
写入时刻 13:35:45 / 13:36:04 / 13:37:04 与 watchdog 的两条重启记录一一对应。
完整链条(证据齐全):

1. 13:34:15 cycle 111 正常提交。之后 `data/tape/universe.json` 在盘上被读到坏文件
   (`{` 开头即断——旧版 recorder/sweeper 是**就地截断写** `open(...,'w')`,
   被杀在写一半时留下半截文件;当时运行的 shadow 还没有 fallback,行号 88 可证),
   cycle 112 在 `load_universe()` 抛 `JSONDecodeError`。
2. 崩溃发生在 `process_prints` **之后**、`save_state` **之前**:fill 事件已写进
   (进程退出时文件对象 GC flush 落盘),但 positions/offsets/`recent_keys`/
   `interval.remaining` 全部回滚到 cycle 111。
3. watchdog 13:36:04 重启 → 从 cycle 111 恢复:同一段 tape 重读、同一 print 键不在
   recent_keys、interval 的 remaining 也复原 → **再匹配一次**,再写一条事件。13:36:04
   的那次运行同样崩在 load_universe;13:37:04 第三次运行成功提交。
4. 净效果:state(真账,缺 state 的"第三次"提交)= 1 份;events = 3 份。

**影响**:settle/权益用 state,不受影响;受污染的是 events 口径 ——
capital_efficiency 的部署资金、queue_replay 的成交序列各多算 10.26/20/33.84 股。

### 71.3 另一类重复(x2 组)不修,但要计量

8/4 组 x2(同 print_ts、同腿/价/量,写入时刻相同或相隔数分钟)与上述**不同**:
state 与 events **完全自洽**(state 自己也记了两份),所以不出现在 71.1 的真实差异里。
来源有三种:(a) tape 层面同一笔成交出现两条不同钱包的记录 —— sweeper 的 `_pkey`
**故意**带 wallet(实测 ~1% 的经济字段碰撞是真两笔),无法从盘面区分"幻影 vs 第二笔";
(b) 上午热更新期间 state 被从旧快照恢复过一次,重放窗口内的成交被合法重记;
(c) 同一笔大 print 在**同一周期**吃穿我们两个同价 interval(17:14:26 实测:
一笔 sz=60 的 print 一次成交两块 5 股 @0.88;匹配循环本来就是 `left=sz` 逐 interval 消耗,
两腿各自独立入账)——这条其实是模型对"重挂单仍享队首"的乐观假设,与 §62 的
queue-head-only 口径配对使用即可。
两者都保留(成本量级 <$10/盘),但从此**可测**:`ledger_audit` 每次都会列出重复组。

### 71.4 修复三层(已上线)

1. **events WAL**(`shadow.py`):提交顺序固定为
   `ev.flush()` → `st['ev_size']=文件大小` → `save_state()`;启动时
   `reconcile_events_file()`:文件大于已提交 → **截断未提交尾部**(这次崩溃正是尾部),
   小于、已提交边界不在换行处 → **REFUSED/exit 2**,旧 state 无 `ev_size` →
   `migrated`(只采纳完整行前缀,丢弃 torn tail)。
   语义:事件要么与 state 同批提交、要么被丢弃后由 tape 重放**幂等重建** → exactly-once。
   `tail_jsonl()` 对完整坏行、非对象行、NaN/Infinity 同样 fail-closed；只有文件
   末尾尚未换行的 torn tail 会留到下一轮。`seed_processed_prints()` 遇到坏事件行
   也拒绝启动，不再静默跳过。
2. **`load_universe()` 加固**:读失败重试 3 次(1s),仍坏则用上一份好副本;
   冷启动(无副本)时**跳过该周期**而不是崩溃 —— crash-restart 循环正是幻影事件的温床。
3. **`ledger_audit.py --prune-dups`**:对 replay>state 的腿,保留重复组中**最后写入**
   (即其 state 效果被提交)的那份、删多余的;先备份,删后自动重审,**不通过自动回滚**。

**实测验证**(端到端):杀掉 shadow → 注入一条假事件(999 股,122 字节)→
watchdog 重启 → 日志 `events WAL reconcile: truncated (122 bytes)`,state 的
`ev_size` 与文件严格相等,`ledger_audit` OK。

### 71.5 历史修剪 + 常驻化

- 修剪:shadow 删 2 条、vg 删 4 条(备份 `events.jsonl.bak_1791968458`),重审
  **real=0 / stale=0**(rounding 56/55 保留,重复组只读展示);state 未动。
- `post_settle.py` 的 4g 链新增**第 0 步** `ledger_audit --json data/ledger_audit.json`
  (不通过 → INCOMPLETE,下轮重试);`status.py` 增加 `ledger:` 一行。

**回归**:`test_ledger_audit.py`(A 崩溃重复→DUP-EXPLAINED→prune 修复;B 自洽重复
不得误报/误删;C 浮点噪声只进 rounding;幂等)、`test_shadow_wal.py`
(migrated/truncated/ok/short/missing 五态)、`test_shadow_state.py`(冷启动改判为跳过周期)。

### 71.6 顺带修掉的一个显示缺陷(equity_curve)

不带 `--clob-history` 跑 `equity_curve.py` 时,`inv_hist` 恒为 0,于是
`equity_hist = cash` 被打印成一个像模像样的数字(实测 vg 显示 −1603.22 = 现金);
这会在对照时误导读者。现在无历史数据时输出 `hist n/a` + 明确提示,CSV 对应列写空
(带 `--clob --clob-history` 的正式口径不受影响,17:15 实测 vg:hist +26.59、
CLOB 实时簿 +17.58、flat +267.81 与盘子自评 eq_mkt **差值 0.00**)。

### 71.7 当前运行态与验收(修复上线后)

```
recorder 81760  sweeper 3749  shadow 35178  shadow_vg 34896
watchdog 26917  adjudicate 22308  post_settle 30051        (.pids 一致)
```

- 两盘 WAL 提交严格对齐:`ev_size == events.jsonl 大小`(cycle 253/245 抽查);
  注入式崩溃演练通过(`truncated (122 bytes)`)。
- `ledger_audit`:real=0 / stale=0(shadow 56 rounding + 8 重复组;vg 55 + 4)。
- 18/18 回归全绿;`post_settle` 链第 0 步已挂 `ledger_audit`。

## §72 universe 双 bug:东八区误读(提前 8h 过期) + 部分页覆写(已修 + 已修盘)

**起因**:上一轮把 17:13 的 728→348 归因为 gamma 分页抖动,准备只做「并集保底」。
落地 `merge_universe()` 时先按 12h 窗口把历史快照并起来做一次修复演练,结果暴露出
**第二个独立 bug**:12:02 的快照从 1224 行掉到 615 行,且 615 行里 `end=12:00Z`
的市场**一个都没有** —— 它们是被我们自己的过滤器提前 8 小时踢掉的。

### 72.1 Bug A:`parse_end` 把 Zulu 时间当本地时间(提前 8h 过期)

`recorder.parse_end()` 原为 `strptime(s,'%Y-%m-%dT%H:%M:%SZ').timestamp()`:
strptime 产出 **naive** datetime,`.timestamp()` 按**本地时区**解释 ⇒ CST 下每个
`12:00Z` 都被读成 `04:00Z`,市场在本地 12:00 就被判"已过期"(真实关市 20:00 CST)。

快照证据(`universe_hist.jsonl`,列 `end=12:00Z` 的行数):

| 本地时刻 | 行数 | 其中 12Z 行 |
|---|---|---|
| 11:38:46 | 1224 | 615 |
| **12:02:19** | **615** | **0** |
| 17:02:58 | 728 | 0 |

12:00 本地一到,609 个**仍在交易**(还有 8 小时)的 10-14 批次市场被从 universe 全员除名。
后果:recorder 不再抓它们的盘口、sweeper 不再抓它们的成交、两盘影子在它们上的
**138/143 个持仓条件**全部失去 book ⇒ 权益自评的 flat(0.5)口径被抬到 +$375/+$336、
stale 66%。反证:CLOB 文档 `active=True, closed=False, acceptingOrders=True,
endDate=2026-10-14T12:00:00Z`,gamma 也照常列出 —— 纯粹是我们自己读错。

**修复**:改用与 pmlib/shadow/edge_ledger 相同的 UTC 惯用法
`time.mktime(time.strptime(s, fmt)) - time.timezone`(CST 无 DST,该式精确;不解析的串仍返回 0.0)。

### 72.2 Bug B:部分页覆写(728→348)

gamma 事件分页不可靠:单页实测 offset 0/100/200/300/400/500 = 100/100/100/58/0/0 行,
顺序请求亦然(`get_events` 拉 6 页,遇空页提前 break)。旧逻辑拿「本次 fetch 的行集」
**直接覆写** universe.json:17:13 那次只拿到 348 行,380 个活跃市场被除名。
`universe_hist` 里同类骤降多次:10:38 930 vs 一拍前 1232、14:07 377 vs 一拍后 667。

**修复**:`merge_universe(old, new)` —— **并集保底、只经到期收缩**:新行覆盖同
conditionId 的旧行(vol24/tick 取新值),旧行存活到自己的 endDate。fetch 空/部分不再
造成除名。recorder 与 sweeper 的启动及每 30min 刷新走同一函数;hist 行新增 `fresh`
字段(本次 fetch 的原始行数),事后可区分「真收缩」与「部分页」。

### 72.3 修盘 + 上线实测

- 一次性修盘 `scripts/rebuild_universe.py`:12h 窗口内全部 hist 快照 + 当前文件并集、
  到期过滤后原子写回(默认干跑)。修盘 756(已被 17:13 部分页削过) → **1481**,
  两盘持仓条件缺口 138/143 → **0**;备份 `universe.json.bak_before_rebuild_*`。
- 重启 recorder/sweeper(带两处修复)启动日志:`universe: 1529 buckets (1390 fresh)`,
  其中 12Z 行 **697**(此前 0)。
- 回归 `scripts/test_universe_merge.py`:部分页并集(fresh 覆盖/顺序稳定)、空 fetch 不动、
  双边到期过滤、去重、**parse_end UTC 锚定 + "12Z 必须活过本地正午"**、rebuild 窗口并集
  (含坏行容忍)。全套 **19/19** 绿。

### 72.4 插曲:watchdog 被"冒名者"延迟一拍(设计如此,记录在案)

杀掉 recorder/sweeper 后,watchdog 用宽松的 `pgrep -f "scripts/recorder.py"` 判"是否还活着"
(防双开);当时排查用的监控 shell 命令行里恰好含这两个字符串 ⇒ 被当成存活候选,重启
推迟到下一个 tick(≤60s)。`is_daemon()` 的严格校验只用于"杀重复",不用于"是否启动";
这是「宁晚一拍,不双开有状态进程」的有意取舍。事后 `.pids` 显示 43159/43161 正常接管。

### 72.5 残余 stale 的构成(修完后实测,属设计边界不属 bug)

修盘后 stale 从 66% 降到 21-30%;剩下的部分用 live CLOB 逐仓比对(`equity_curve --clob`:
"204 conds, one-sided 19")定性为两类,均与 universe 无关:

1. **单边盘口的临期死市场**:如上海 23°C(`0xd9b69fd0`),YES 只有 asks(0.001)、NO 只有
   bids(0.999)——真盘口就是单边。`snap_books` 要求四价齐全才落盘(quote_engine 用
   yes_bid/yes_ask/no_bid/no_ask 做配对定价),这类市场天然无行可写 ⇒ 该仓位置为 stale,
   flat(0.5)口径对它天然高估(真值 ≈0)。这是**口径约定**问题,不是采集缺陷。
2. **快照窗口内的覆盖抖动**:recorder 单轮 books 全量 1529 桶约 2.5-3 分钟,期权的
   `--max-stale 600`/桌面 `--book-keep 900` 都大于该周期,正常情况不 stale;单轮内
   临时变成单边的市场会跳过一拍。

**结论**:stale 剩余部分不可通过 universe 修复消除;若未来要压到 <10%,需要给
`snap_books` 增加"部分盘口行"(缺失边记 null)+ quote_engine 单边模式——属功能变更,
排在结算夜之后评估,不在窗口期动刀。

## §73 结算夜实战抓到并修掉的三个闸门缺陷(rotation / cohort 计数 / 彩排容差)

关市后(20:00 CST,12Z 批次)按"一层一层"推进,在真数据上连抓到三个只在结算夜才
显形的问题。三者都不是"新功能",而是让今晚的自动链能真正跑起来的前提。

### 73.1 `settle()` 的 `due[:40]` 固定窗口会饿死队尾(已修)

12Z 批次关市 1h 后同时进入 due 的仓位有 **137 个**,而 `shadow.settle()` 每轮只取
`due[:40]`,且 `due` 的构造顺序固定(字典序=建仓顺序)。若队首聚着一批"CLOB 尚未
`closed`"的市场(12Z 决议是分批落地的),队尾的已决议仓位会被**无限重试的头 40 个饿死**。
实测影子盘(其字典顺序恰好把头名包含在内)当晚 21:0x 就结掉了 `0x33ff3e62`(NO 赢,
影盘持 80 YES → 归零,realized 从 79.02 调到 78.59),而 vg 盘同一条件迟迟不动——
正是这个偏序在起作用。

**修复**:当 `len(due) > 40` 时先 `random.shuffle(due)` 再切片。语义不变(每轮仍是
≤40 次 CLOB 查询),但任何 due 仓位都会在几轮内被尝试一次。
**回归**:`test_settle.py` 新增 `test_settle_no_starvation` —— 60 个 due(50 个
"closed 未决"堵头 + 10 个已决议),断言 10 个已决议在数轮内全部结清、50 个未决
仓位从未被清零。离线秒级。

### 73.2 `post_settle` 的阈值分母会被"结算"掏空(已修,这才是**拦路虎**)

守望器判据是 `n_res/n_open ≥ 80%`,而 `cohort_status` 只统计**仍有持仓量**的仓位:
`settle()` 结掉一个仓位后 `yes=no=0`,下一轮扫描它就**离开分母**。也就是说
"决议→影盘 1h 内结算→离开队列"的比赛里,分子的增长总被自己的结算抹掉 ——
若按原样运行,今晚最可能的结局是:**所有市场都结算完了,守望器仍打印 0/N,
自动链永远不触发**(而仓位全空时 `n_open=0`,判据直接短路)。

**修复(两层)**:
1. `shadow.settle()` 在清零处**留下永久标记** `pos['settled']={'yes':…,'ts':…}`
   (顺带成为逐仓审计线索);
2. `post_settle.cohort_status()` 把"已结算出队"的条件继续计入分母与分子
   (仅当 `settled` 标记存在;历史遗留的既无标记又无持仓量条目仍按"合并消化"忽略)。

**回归**:`test_post_settle.py` 新增 settled-out 用例(零持仓量+标记 → 计入
总数与已决数,75% 分数正确);`test_settle.py` 断言标记被写入/未决仓位不带标记。
已随三个进程重启上线(21:25/21:26),新口径首个输出 `0/136`(唯一一枚在修复前
结算的 0x33ff 无标记、不计数,占 137 分母的 0.7%,不影响 80% 判定)。

### 73.3 彩排容差随账本增长而失效(测试基建,已修)

`test_settle_rehearsal.py` 有一条 `abs(marked - pay_tot) < 1.0` 的硬编码容差:
cohort_mark 按 0.999/0.001 计价、settle 按 1/0 赔付,差额=0.1¢×总股数。今日
书变大到 **1,130 股**后该差额 1.13 美元,断言首次变红(19/19 → 18/19)。这说明
"彩排"确实会随生产数据漂移而失效——是好探针,但容差必须成比例:
改为 `0.001 × 总股数 + 0.01`。复跑后五路再次收敛。

### 73.4 结算分批落地的节奏确认(vg 盘现场复核,无需修改)

vg 盘重启后首轮 settle(cycle 960)结掉 25 个 10-14 仓位中的 12 个,次轮
(cycle 1000)再结 5 个,余 8 个。现场复核余下 8 个:稍后逐一查询**全部返回
干净胜负**(closed=True 且恰好一个 winner);同路径突发 24 次 fetch 也 24/24
成功。结论:不是 fetch 瞬时失败、更不是卡死,而是 **CLOB 的决议按批落地**,
桌面每轮结掉"此刻已终局"的部分,余量按 40-cycle(~1h)重试自然收敛。
40-cycle 的 settle 重试节奏被确认是恰当的,无需改动 `shadow.settle()`。

---

## §74 4g 判定链真数据首跑(完成)+ 复核中抓到的四个新缺陷

### 74.1 主机重启打崩全队 → 恢复,判定链自动触发并全节点通过

18:08 主机重启(非进程崩溃;kern.boottime 证实),7 个守护进程全灭。当日另有
12:36→17:56 合盖休眠停摆(取证与影响见 §76;10-14 批次交易日在前一天、
当日 tape 无大缺口,判定不受影响)。20:21 恢复后 `post_settle` 首轮 tick 即命中 10-14T12Z 桶
**136/136(100%,阈值 80%)**,自动跑完整条链,20:23 写入
`data/post_settle_2026-10-14.txt` + `.done`。逐节点复核(报告全文含各步输出):

| 节点 | 结果 |
|---|---|
| ledger_audit | real=0 / stale=0(shadow 99 rounding + 47 重复组;vg 97 + 43) |
| reconcile_settle ×2 | 结清 22 仓 cost $164.97→pay $148.85(−16.12);25 仓 $236.89→$241.60(+4.71) |
| prereg --verify ×4 | 10-14 登记行 ACTUAL $763.06/$691.72 vs 冻结市场 $697.32/$638.23(model 列 $0.00,见 74.6) |
| cohort_mark ×2 | settle 口径与逐仓赔付一致(与彩排同款五路收敛) |
| adjudicate --equity-live | realized+settled:对称 **$301.40** vs 门控 **$243.37**;资本口径 +11.96% vs +14.14% |
| equity_curve --clob --clob-history | CLOB hist $606.93 vs $510.95;live book $60.51 vs −$93.28;tape-mid $80.20 vs −$41.98 |

审计说明:该报告由当晚的链版本生成,**不含**其后新增的两处——(a) `gate_scorecard`
一节(§75.1 补入,加法步骤)与 (b) §77.1 的"关市后冻结行不计分"过滤(10-14/10-15
四个登记文件均为关市前冻结,过滤对它们零行生效)。两处对 10-14 报告的既有数字
**零影响**(已分别验证:文件集合相同、过滤打印为空);10-15 及以后的报告两者都在。

**§64.3 判据 2(A/B 只用 realized+settled)已决:对称盘(主盘)胜**
(${301.40} vs ${243.37},差 $58.03;三个市场口径同向,资本口径是门控盘唯一赢的维度)。
判据 1(模型 vs 市场)与判据 3(Brier)的样本在 10-15 批次——登记行的 `p_yes`
只覆盖 10-15 事件,明日 12:00Z 结算后由守望器自动跑同一链(已挂跑,1800s 轮询)。

### 74.2 `post_settle` 登记文件按**文件名**选 → 10-15 判定会静默漏掉判据 1(已修)

默认选择原本是 `prereg_*<cohort日期>*_shadow*.json`。但覆盖 10-15 批次定价的
两个二次登记文件名叫 `prereg_2026-10-14_t1630_*`(10-14 冻结、行覆盖 10-15),
glob 一条都匹配不到 → 明日 10-15 链会**跳过全部 --verify**、照写 `.done`
(失败静默)。修复:按**内容**选择(rows 里存在该 cohort 的 `end` 才入选);
实测两批次均选到全部 4 个文件(10-14 与旧行为一致,已跑报告不变)。
回归:`test_post_settle.py` 新增 "prereg picked by row content" 用例。

### 74.3 `pmlib` 可选回退 fetcher 缺失 → post_settle 崩溃循环(已修)

20:24/20:25 watchdog 连续重启 post_settle 两次:一次 SOCKS curl 失败转
`_via_smartsearch`(本机没有 `smart-search` 二进制)→ 未捕获 FileNotFoundError
直接打死进程;watchdog 只能重启进同一崩溃。修复:(a) 回退缺二进制/OSError 返回
False;(b) `fetch()` 包住回退链,任何回退异常按"本次失败"进入重试。回归:
`test_pmlib_fetch.py`(缺二进制→False;双路失败→None 且重试 N 次;成功短路)。

### 74.4 彩排的固定 +6h 假时钟随真实时间漂移而失效(测试基建,已修)

`test_settle_rehearsal.py` 原用固定 +6h 位移。真实时间越过 12:40Z 后,该位移把
10-15 批次也推入"逾期",`settle()` 面对 >40 个 due 走 shuffle 采样,而循环在
`got==0` 即 break → 目标批次可能一轮都没被抽到(实测连跑两次得 0/22、19/22)。
修复:偏移按目标 `end + 1h` 计算 + 循环到全部结清(与墙钟无关,确定性)。

### 74.5 重复组的第三类成因已定位(recent_keys 窗口 < interval 保留期)

审计里 6 组 x3(同一 print 相隔 5min~2h 被成交 2~3 次)。证据链:
(a) 盘的去重集 `recent_keys` 每次 save 截到 **4000 键**(按实测 ~100 打印/90s
≈ **1 小时**),而 `intervals` 保留 **2 小时**(`t1 > now-7200`),且撮合允许
`t0 ≤ print_ts ≤ t1` 的旧 print 成交 → 落在 1~2h 间被**重复投递**的 print
必然二次成交;(b) 重复投递有实源:`trades.jsonl` 里存在 **90 条逐字节完全相同**
的重复行(recorder 重启后 30min 窗口重放;两条一组的行号偏移恒定 11),
且 6 组 x3 中 3 组的 print **同时存在于 gt.jsonl 与 trades.jsonl**。
代价量级:6 组 x3 多计约 10~20 股/盘(<$10),两盘对称、逐组可审计(§71.3 已定
保留+计量),因此**不修**;登记为已知类别,修法备选=窗口覆盖保本期或按
print 年龄闸门。今日 x3 全部出现在 11:00 前,之后只剩同刻 x2(已知合法类)。

### 74.6 判定链其余复核记录

- 10-14 批次 `model $0.00` 是**预期**:登记行 `p_yes` 仅覆盖 10-15 事件
  (`n_no_model=92`,与 §64.3 "以 10-15 批次的 model 列替代检验"一致);
  `preregister_settle.verify()` 只对有模型登记的已结仓位求和与算 Brier。
- `adjudicate` 的 `eq_wx $769/$1089.87` 行是 CIRCULAR(用模型价自我标价),
  判定链按 §64.3 只引用 realized+settled 与市场口径,未被引用入判。
- equity_curve 的 "tape-mid 在 universe 撤市后冻结" 已在输出内注明
  (`stale 100%` 行),CLOB hist/book 为诚实的 "now" 口径,二者与 realized
  同向给出同一赢家。

### 74.7 watchdog 假阳性阻塞重启(已修)+ 运行态

实测:sweeper 被 SIGINT 后在 `ThreadPoolExecutor` 收尾处 drain 未完成任务
(>13min 不退出);SIGKILL 后新 sweeper **迟迟不拉起**——因为 watchdog 用
`pgrep -f` 的**宽松命中**做"是否存活"判断,操作员 shell 里含
`scripts/sweeper.py` 字样的命令行被当成"活着",永不重启。修复:新增
`same_script()`(python 进程且 argv[1] 为同一脚本,忽略 flags)作为重启判据,
shell/grep/decoy 不再阻塞;同脚本异 flags(可能是自定义 A/B 盘)仍不双启、不误杀。
回归:`test_watchdog.py` 两用例("stranger 不阻塞" + "同脚本仍阻塞")。
watchdog 以 `--minutes 2880`(48h)重启覆盖明日结算窗口;重启后正确识别全部 6 个
在跑进程(无重复启动),`sweeper` 重新 seed(13185 prints/6h)、universe 979 桶
(10-15 批次关市后自然收缩),post_settle 已在 10-15 桶等待(2/186)。

**运行态**(20:39,全部 `start_new_session` 分离,watchdog pid 16718):
recorder 15348 / sweeper 16344 / shadow 15352 / shadow_vg 15355 /
post_settle 15357 / adjudicate 15359。回归 **20/20 全绿**
(新增 test_pmlib_fetch.py;watchdog/post_settle/rehearsal 三处更新;
彩排默认批次改为"最早未决批次",当前即 10-15)。

---

## §75 模型 vs 市场:首次产出决定性结论(市场显著更好,`eq_wx` 虚高被独立印证)

§64.3 判据 1 的批次版(冻结登记行 vs 实际)要等 10-15 批次;但历史版检验
`edge_ledger.py` 今天样本已足(此前一直报空):对**已确定结算**的天气市场,取
我们 p_yes 快照与市场 yes mid 在**同一时刻**配对(±1h 盘口容差,快照须落在
关市前 `lead±3h` 内),算配对 Brier 差:

| lead | 配对数(独立 cond) | Brier 我们 | Brier 市场 | 配对差(我们−市场) | t | 我们更准的比例 |
|---|---|---|---|---|---|---|
| 1h | 232 | 0.1488 | **0.0718** | +0.0769 ± 0.0133 | **+5.8** | 88/232 (38%) |
| 3h | 230 | 0.1498 | **0.0726** | +0.0772 ± 0.0130 | **+5.9** | 75/230 (33%) |
| 6h | 389 | 0.1110 | **0.0772** | +0.0338 ± 0.0074 | **+4.6** | 151/389 (39%) |
| 12h/24h | 8 | — | — | — | — | 样本过小,不作结论 |

**结论:在 1~6h 尾部,**市场价隐含概率显著优于我们的天气模型**(条件级配对数
232~389,全部 p<1e-4 量级);这与 4g 的 A/B 观感完全一致——`eq_wx`(用同一套
p_yes 标价,$769/$1089.87)相对已实现($301/$243)系统性虚高。

证据链闭合性:写入 `data/weather/pyes_ledger.jsonl` 的 p 与桌面 `eq_wx`/价值门控
读取的 `probs_*.json` 出自**同一次** `weather.annotate()` 调用(`weather.py:311-319`),
即被评分的模型就是定价用的模型,不存在口径分叉。

限制与后续:(a) 这测的是"我们的 p vs 市场 mid 的校准",不等于做市策略本身亏钱
(对称盘 realized 为正;价值门控只在"用模型当过滤器"的意义上受影响);
(b) 近 24h 子样本仅 3~8 条,不能用来声称"修正后模型已翻盘"——明日 10-15 批次的
冻结登记行(92 条有 p_yes 的已结仓位,Brier 判据 3)给批次级样本;
(c) 若明日批次版仍一致,4g 的两个"模型面"判据即双双落锤:eq_wx 标记不可信、
模型在尾部无优势,策略价值回到"做市+库存管理"本身(§62/§65 的口径)。

### 75.1 门控尾部记分卡(§64.3 的第五条命令,今日补进自动链)

`gate_scorecard.py --days 14`(5830 个已结 bucket / 530 个市场):

* 总体 Brier 0.0625(均匀先验基线 0.0826);低尾校准极好:
  `p 0.001→win 0.001`、`0.014→0.004`、`0.033→0.025`、`0.073→0.056`、
  `0.147→0.161`、`0.271→0.243`(0.5 以上样本 n≤8,不作结论)。
* 尾部灾难率(min_p=当前 0.02):**dead-but-WON 4/3158(0.13%)**、locked-lost 0;
  抬到 0.05/0.10/0.15 → 15/3593、40/4036、91/4377 —— 现行 0.02 阈值是这组
  数据里的最优取舍(与 CFG.min_p_side=0.02 一致)。
* 与 §75 合并解读:**模型"平均校准好"但"锐度不如市场"**(两支尺度不同:
  这里是绝对校准,edge_ledger 是同刻配对)。对价值门控的含义:门控筛掉的
  垃圾腿确实多半是垃圾(0.13% 灾难率),但"用模型判贵贱"不会给出 alpha。

**流程修复**:`post_settle.run_pipeline` 缺这条 §64.3 命令,已补(adjudicate 后、
equity_curve 前,与冻结清单一一致);`test_post_settle.py` 顺序断言同步更新,
重跑通过。10-15 批次的自动报告将含全部 5 条冻结命令。

---

## §76 今日停摆取证:合盖休眠 5h20m + 重启 2h,及其对 10-15 批次的成交模拟影响

### 76.1 事实链(逐条证据,修正 §74.1 的粗略口径)

精确时间线(每个数字都有现场证据):

| 时段(CST) | 事件 | 证据 |
|---|---|---|
| 12:36:43 前 | 正常,但 cycle 943 已 `quotes 0`、eq_mkt 卡 1204(books 已陈旧) | desk 日志 |
| ~12:38→15:20 | **整机挂起(合盖休眠)~2h42m** | cycle 943→944 墙钟跳 320min,而 944 自身耗时字段仅 **9418.3s**(=17:56:56−9418s ⇒ 944 实际 15:19:58 才启动) ⇒ 中间 ~2h42m 进程未被调度 |
| 15:20→17:50 | **唤醒后网络楔死 ~2.5h**:所有网络型 cycle 全部阻塞 | books.jsonl 此行段**零行**(book 快照无法回补);sweeper cycle 308 耗时 13318s(内嵌 "200/1394 … 11980s");desk cycle 944 耗时 **9418s** |
| 17:50→18:02 | 网络恢复:books 复写(1789/2980 行),sweeper 收尾,gt 一次性补 17278 条 | books/gt/sweeper 日志 |
| 18:07:26→18:08:11 | 重启(kern.boottime 18:08:11),全队再灭 | 进程记录 |
| 18:08→20:26 | 重启停机 | cycle 942(vg)耗时 259.3s、墙钟跳 139min |

另注:当日 00:42→02:04 还有一次同类的"网络楔死"实例——两个盘同刻各出现一个
耗时 **2681s/2685s** 的 cycle(共享依赖阻塞),非休眠。合计桌面无报价窗口
**≈12:38→20:26(约 7h48m,含少量 quotes=0 的过渡 cycle)**;gt 权威带在
18:02 与 20:08 两次 sweeper 重扫后**已全部愈合**(12:30–19:00 每 30min 均有数据),
books 的 15:20–17:50 缺口**不可回补**。此前 §74.1 只记了重启窗口。

### 76.2 对成交模拟的实际影响(关键限定)

唤醒后的追补批次:cycle 945 "prints 2337, fills 0"、946 "prints 4344, fills 0"
(正常 cycle 是 fills 1~11/90s)。原因:fill 模拟要求打印落进某个**仍被保留**的
quote interval(`t0≤print_ts≤t1`,且 `t1 > now-7200`);休眠/停机窗口内的 interval
从未存在或早已过期 ⇒ **追补回来的 6.6k+ 条打印几乎全部无法回放成交**(实测 0~1 笔)。

结论(写作纪律:这是事实,不是估算):10-15 批次最后一天的影子成交量缺口
≈7h20m 的实时报价时段,两盘同时缺失;这些窗口若在实时环境本会有正常成交。
因此:
1. **A/B 相对比较仍有效**(两盘损失同一时间窗,判定口径 realized+settled 不受系统性偏置);
2. **绝对数字不可与完整交易日横比**,明日 10-15 报告需带此限定;
3. 该缺口**无法回补**(interval 状态已不存在),只能防复发:机器休眠即停摆,
   跨夜/结算窗口应避免合盖或改用不休眠主机(已写入 PLAN 前置条件)。

---

## §77 后续批次自动化:登记合法性与批次发现(为明日之后铺轨)

### 77.1 登记的"关市后行"不再计分(preregister_settle.verify,已修)

今晚 22:12 需要为 10-16/10-17 冻结登记(否则其批次没有 model 样本),但此刻
10-15 已关市 2h——若照旧冻结,新文件里 157~170 条 10-15 行会带着"能看见天气"
的预测进入明日的判据 1/3,虚增模型名气。

修复:`verify()` 按原则过滤——**冻结时刻该批次已关市的行不计分**(文件保留全量
快照供审计,只影响计分),并打印排除条数。对既有四个文件**零影响**(它们全部
在各自批次关市前冻结:10-14 行 07:34Z/08:24Z 冻结 vs 12:00Z 关市);粗验:
`prereg_2026-10-14_data_shadow.json` 的 10-14 行仍为 n=92 / cost $769.88 /
ACTUAL $763.06,与 20:23 报告逐字一致。回归:`test_preregister.py` 新增
"post-close rows not scored" 用例(并修正原用例的冻结时钟前提)。

### 77.2 今日冻结 10-16/10-17 登记(两步)

`preregister_settle.py --clob` → `prereg_2026-10-15_{data_shadow,data_shadow_vg}.json`:
shadow 有效行 43(10-16)+3(10-17),vg 44+4;10-15/10-14 行(157/170/8)按 77.1
自动排除。10-16 批次的判据 1/3 样本(模型列:p_yes 来自 `probs_*.json`)就此锁定。

**明日 10-15 样本预核**(22:40):关市前冻结的两个文件覆盖 shadow 93+99 行
(全部有 model/market;并集 99 个条件)、vg 106+112 行(并集 112 个条件);
两盘当前 10-15 持仓 158/170 个条件,冻结样本覆盖 99/112(60~66%)——未覆盖的是
冻结之后才建仓的部分,属设计语义(登记只能定价冻结时刻已存在的仓位)。
判据 1/3 的批次级样本量 n≈192/218 行,足以落锤。

### 77.3 `post_settle` 批次表改为**自动发现**(不再写死)

原 argv 写死 `--cohort 10-14 10-15`,10-15 判定跑完后不会自动接管 10-16。
现在 `--cohort` 缺省时每轮从两盘 state 发现批次(持仓量>0 或带 `settled` 标记),
批次集合变化时打印一行;watchdog 的 argv 同步去掉写死列表。实测输出:
`cohorts under watch: 10-14, 10-15, 10-16, 10-17`(.done 批次自动跳过)。
回归:`test_post_settle.py` 新增 discovery 用例。

**运行态**(22:15):watchdog 43530(新代码,48h 窗口)+ post_settle 43792
(`--watch --interval 1800`,自动批次);全量回归 **20/20 全绿**。

---

## §78 每日事前登记自动化:`prereg_watch.py`(补上最后一环无人值守)

§77 把"登记合法性"和"批次发现"自动化后,剩下的唯一人工环节是**每天冻结一次
登记**(今晚 22:12 的文件是手动补的)。新增 `scripts/prereg_watch.py`:

* 每 `--interval`(默认 900s)检查 `data/prereg/prereg_<UTC日期>_<arm>.json`
  是否存在;缺则在本地 `--at`(默认 21 时,即 12:00Z 日切后不久、次日批次
  开始建仓时)调用 `preregister_settle.py --clob` 冻结一次;
* 写一次即幂等:文件存在就不再调用(writer 本身也拒绝覆盖);
* 迟跑无害:若机器休眠导致当天很晚才跑,关市后冻结的行在计分时被 §77.1 排除,
  提前关市之前冻结的行照常有效;
* 状态变化才打一行日志(`prereg <day>: present|waiting|frozen`),便于远观。

watchdog `PROCS` 增加 `prereg` 条目(日志 `logs_prereg.txt`)。回归:
`test_prereg_watch.py`(触发时点前不冻、缺文件只冻一次、已存在绝不重冻、
arm 标签与 writer 命名一致);全量 **21/21 全绿**。

**实测**:watchdog 45148 拉起 `prereg_watch` 45174,首轮即输出
`prereg 2026-10-15: present`(今日文件已在,零重复写入)。当前守护进程 8 个:
recorder/sweeper/shadow/shadow_vg/post_settle/adjudicate/prereg + watchdog。

### 78.1 判定前就绪检查:一条命令(`verdict_preflight.py`)

把散落的核查固化为 `scripts/verdict_preflight.py`:监管(逐个 PROCS 的精确身份
校验,各恰 1 个)→ 台账(两盘 real/stale=0)→ tape 新鲜度(books<15min、gt<45min)
→ 目标批次的关市前登记(模型/市场列 ≥30 行;post-close 文件按 §77.1 跳过)→
`.done` 标记(旧批次 done、目标批次 pending)→ CLOB `/markets` 实弹可达 → 磁盘
余量。退出码非 0 即有 FAIL,方便脚本化巡检。

**首跑(22:36,目标 10-15)全绿**:`READY` —— 4 个登记文件/410 行(模型 410、
市场 410)、台账两盘 real=0、tape 1 分钟新鲜、CLOB 可达、磁盘 339GB。

---

## §80 全链干跑(10-16 批次,与自动运行同一代码路径)

直接调用 `post_settle.run_pipeline('2026-10-16T12:00:00Z', 两盘, /tmp/...)`
跑到临时路径(不触碰任何 `.done`),验证今晚改动后的完整链条在真实数据上零失败:

* **命令序列 12 步全绿**:ledger_audit → reconcile×2 → prereg --verify×6(4 个
  关市前 + 今晚 2 个新文件,均由 §77.3 的内容式选择纳入)→ cohort_mark×2 →
  adjudicate --equity-live → **gate_scorecard(§75.1 新增)** → equity_curve;
  `failed steps: none`,报告以 `end of report` 收尾。
* 新文件的 verify 行为符合设计:打印 `post-close rows excluded: 157/178`,
  只保留 46/48 条有效行。
* gate_scorecard 实时数据(14d 5731 桶):Brier 0.0624,min_p=0.02 时
  dead-but-WON 4/3103、locked-lost 0 —— 与 §75.1 结论一致,门控阈值稳健。
* 干跑不写 `.done`(`data/post_settle_2026-10-16.*` 均不存在),明日的自动
  触发不受影响。

---

## §81 跨源结算一致性:CLOB 与 gamma 在 223 个已结仓位上零分歧

判定报告内部混用两个独立结算源:**CLOB** `/markets/<id>` 的 `tokens[].winner`
(驱动 `settle()` / `reconcile_settle` / `cohort_mark` / `prereg --verify`)与
**gamma** `closed_events` 的 `outcomePrices`(驱动 `gate_scorecard` /
`edge_ledger`)。若两者对同一市场给出不同胜负,报告会自相矛盾。

现场核对:取两盘 state 里全部 `settled` 标记(盘结算时记录的方向)与 gamma 的
确定结算(`outcomePrices` 收敛到 0/1)逐一比对——

| 盘 | 标记数 | 可比对 | 分歧 |
|---|---|---|---|
| data/shadow | 113 | 113 | **0** |
| data/shadow_vg | 110 | 110 | **0** |

223/223 完全一致(且 0 个"gamma 尚未终局")。复现:

```python
import sys, json; sys.path.insert(0,'scripts')
import edge_ledger as el
gwin = el.winners()                      # gamma: cond -> (1/0, end_ts)
for arm in ('data/shadow','data/shadow_vg'):
    st = json.load(open(arm + '/state.json'))
    for c,p in st['positions'].items():
        s = p.get('settled')
        if s and c in gwin: assert bool(s['yes']) == bool(gwin[c][0]), c
print('cross-source outcomes agree')
```

含义:两处结论(判据 2 的 realized+settled 与判据 1/3 的 Brier)建立在**同一套
胜负**上,不会因数据源差异产生内部矛盾。

---

## §82 实盘路径干跑复验(当前数据,无凭据)

4h 的代码侧在今晚数据上重新验一遍 `scripts/live.py`(默认单轮 dry-run,
不签名不下单):

* `[23:14:12] intents 48 over 29 buckets (inventory cost $1720)` —— 报价覆盖当日
  开放批次(10-16/10-17)的 29 个市场;
* **`off-grid|undersized|out-of-range: 0`**(上线第 ⑤ 步的硬门槛);买卖腿对称
  (yes 24 / no 24),样例两条腿合计 $0.94 < $1(符合配对封顶);
* 结尾明确 `DRY RUN: nothing signed or sent.`

库存来源澄清(复核时确认):无钱包配置时 dry-run 的库存取**影子盘 state 的当前
持仓**(`shadow.load_state()['positions']`,每 90s 新鲜),`data/live_state.json`
只存报价记账(`quoted_tokens`/`last_trade_ts`),不是库存快照——所以 "inventory
cost $1720" 是当刻的真实影子账本,干跑结论有效。

配合已通过的 `--check`(协议常量/交易所地址/样例盘口)与按预期停在缺
`PRIVATE_KEY` 的 `--preflight`,4h 的**非凭据部分全部就绪**;真机三小步
(preflight → `--probe-order --live` → 小额循环)见 `GO_LIVE.md` §2。

---

## §79 `pmlib.fetch` 熔断器:网络楔死时不再把守护进程拖成数小时

§76 的现场证据:唤醒后代理楔死,所有网络型循环把**上百个 curl 30s 超时**串成
长队——桌面 cycle 9418s/2681s、sweeper cycle 13318s。这类"活着但冻结"的
失败模式,watchdog 的存活检查天然看不见,但每多一个引用方就把代价放大一倍。

修复:在 `fetch()` 内加**进程级熔断器**——
* 连续 **3 次** fetch 调用失败(每次内含 3 tries)→ 置 120s 冷却;
* 冷却期内 fetch **立即返回 None**(不发起 curl),调用方语义不变(它们本就
  把 None 当"本次失败,稍后重试");缓存命中路径在熔断判断之前,不受影响;
* 冷却到期后放**一次探测**;任一成功即清零计数。
* 触发时打印一行(`pmlib.fetch: 3 consecutive failed fetches -> short-circuiting
  for 120s`),日志里直接可辨。

效果:楔死期间,一个"标注全量 1000+ 桶"的 pass 从 ~2.5h 缩到**几分钟内走完**
(后续调用全部瞬时失败),守护进程保持心跳与重试节奏;网络恢复后自动放行。
回归:`test_pmlib_fetch.py` 新增两用例(熔断后不再发起尝试、成功清零计数)。
全量 **21/21 全绿**;7 个网络型守护进程已全部重启载入(recorder 47540 /
shadow 47550 / shadow_vg 47554 / post_settle 47558 / adjudicate 47562 /
prereg_watch 47566 + sweeper 由 watchdog 换代)。

---

## §83 判定前夜:10-15 全链彩排(14 步零失败)+ 验收清单脚本化(`verdict_check.py`)

PLAN 的 4g 等待项把"报告落地后的验收"列为 7 条人工清单。明日报告预计在
10-16 12:00~18:00 CST 由 `post_settle` 自动产出;为把"逐节点核对"变成**一条
命令、可复跑、留证据**,新增 `scripts/verdict_check.py`(只读报告文本,不联网、
不写盘):

1. `.done`/`.done.json` 齐 + 报告尾行必须是 `end of report`(非 `INCOMPLETE`);
2. `ledger_audit` 两盘 real=0/stale=0 + `ledger audit: OK`;
3. `prereg --verify` 每个文件:cohort 行含 cost/model/market/ACTUAL,Brier(n>0),
   **关市后冻结的文件必须打印排除行**(§77.1 口径);
4. `adjudicate`:两条 REALIZED TOTAL + capital view + value-gate minus + FIFO×2;
5. `gate_scorecard`:Brier/校准表/dead-but-WON 段;
6. `equity_curve`:mid/hist/book 三口径 × 两盘 + 两个 winner 行;
7. 判据 1 原表:每个登记文件的 lead(h)、n、cost/model/market/ACTUAL/pnl、Brier
   ——数据留给人/模型落结论(不自动判分)。

前 6 条 rc → `ACCEPTED (6/6 acceptance nodes)` / `NOT ACCEPTED`,节点 7 打印原表。

**接线**:该脚本同时是 `post_settle` 全链的**第 7 步(软步骤)**——`--in-chain` 跳过
节点 1(`.done` 在报告写完后才落),把节点 2~6 的 PASS/FAIL 与判据 1 原表**写进
报告本身**;软步骤的 rc 只记录(`[soft step: rc=N; ... does NOT block the verdict]`)
不阻塞 `.done`——检查器自身的 bug 绝不能吞掉一个真判定,而事后(带节点 1 的)
手动跑是阻塞口径。为让子进程看到已写内容,`run()` 在起子进程前 `sink.flush()`。

**自测**:`scripts/test_verdict_check.py` 用合成报告 + 7 处变异(尾标
INCOMPLETE、real=3、model 列空、缺排除行、缺 A/B 行、删 scorecard 段、删 winner
行)逐一命中;全量回归 **22/22 全绿**(新增 1 个测试文件)。

**真实产物交叉验证**(避免"自测只证明自洽"):
* 对 `data/post_settle_2026-10-14.txt`(旧链)运行:节点 1/2/4/6 ok——节点 4 解出
  `symmetric $+301.40 vs value-gate $+243.37`、`capital 11.96% vs 14.14%`,与
  §64.3 结论逐字一致;节点 3 FAIL(model 列为空——10-14 行无 probs 快照,当时判据 1
  走的是 edge_ledger 历史版)、节点 5 FAIL(scorecard 彼时未接入链)。旧报告被
  正确拒绝,新链要求被正确定义。
* 对 10-15 彩排报告 `/tmp/rehearse_10-15.txt`(同一代码路径):除 marker 外
  5/5 全 ok——ledger 两盘 real=0/stale=0;prereg 6 文件(n=23 已决议部分、
  model $264 vs market $194 vs ACTUAL $139、Brier n=23、post-close 排除 2 文件);
  adjudicate symmetric $+291.72 vs $+223.94、capital 10.58% vs 14.92%;
  scorecard Brier 0.0624、min_p 0.02 dead 4/3103 WON、locked-lost 0;
  equity 双 winner=symmetric。

**10-15 彩排(23:20~23:39,§80 同代码路径)**:14 步命令(ledger_audit →
reconcile ×2 → prereg --verify ×6 → cohort_mark ×2 → adjudicate → gate_scorecard
→ equity_curve)零失败,1116s,不写 `.done`。新冻结文件(`prereg_2026-10-15_*`)
各自打印 `post-close rows excluded: 157/178`(其 10-15 行已过期),10-16/10-17 行
(43+3 / 44+4)有效。判据 1 的样本确认来自 10-14 冻结的 4 个文件:shadow 93+99、
vg 106+112,逐行 p_yes/model/market 三列齐全(源 `probs_*.json`)——明日判据 1
可直接落锤。

**链内自检实测(00:03,第二条彩排 `/tmp/rehearse2_10-15.txt` 1065s 零失败)**:
报告倒数第二段即验收自检,6 个节点在该时点(38 行已决议)全 `[ok]`,并以
`ACCEPTED (6/6 acceptance nodes)` 收尾——明日报告落地时这一段会直接给出判定证据;
`--in-chain` 的节点 1 打印 `skipped in-chain`(marker 由 main 在本步骤之后写),
另加 `acceptance_check()`:`.done` 一落就带**阻塞口径**跑一次全 6 节点验收,把
`-> acceptance: ACCEPTED (6/6 ...)` 或 `-> ACCEPTANCE FAILED ...` 写进
`logs_post_settle.txt`——只读日志即可判断是否通过。守护进程已换代
(SIGINT 47558 → watchdog 00:03 起 pid 79105,载入含自检的新链)。

**又一个被会话回收的进程(23:17~23:37)**:用 `nohup ... &` 起的 72h `caffeinate`
在 exec 会话结束时被杀(只剩 22:34 的 30h 那份);已用
`Popen(start_new_session=True)` 重挂(pid 73629,至 10-18 ~23:35,跨 10-15/16/17
三个决议窗口)。教训与 §74 同源:**凡需跨会话存活的进程,必须新会话/脱离终端**。

**运行态(00:04)**:8 个守护进程全在(`post_settle` 已换代 pid 79105);两窗口
`caffeinate`(30h + 72h)生效;`verdict_preflight.py` 复检 **READY**(登记 4 文件/
410 行、model/market 各 410);10-15 覆盖进度 14/186(8%,23:39),按先例应于
10-16 12:00~18:00 触及 80%,届时报告自带 6/6 验收结论 + 判据 1 原表(410 行)。

---

## §84 判据 1 的批次版落地:同刻配对 Brier(model vs market)+ 池化 t(`criterion1.py`)

§64.3 判据 1 要的是"模型 vs 市场在**同一行**上的对比"。此前报告里 `--verify` 只给
我方 Brier(n 行)与三列期望值求和,市场基准它自己注明 "would need its own frozen
mid";而冻结行其实**每行都带 mid**(§64 快照时一并写入),所以配对根本不需要 tape
匹配。本轮补齐两层:

* `preregister_settle.py --verify` 在每条 cohort 行后新增:
  `paired Brier (same resolved rows): model X vs market Y  n=N  diff(model-market)
  ±D  t=±T  -> 结论`;符号约定 **diff = model − market(正=市场更好)**,|t|<2 记
  insignificant,n<2 不给 t。
* 新脚本 `scripts/criterion1.py --cohort ...` 做**池化版**:只取关市前冻结的文件;
  按(冻结时刻, 条件)去重两臂——两盘同一 cond 的 p/mid 应当逐位相同,脚本核验并在
  不一致时打 `NOTE arms disagree`;同一条件在不同冻结时刻算**两个独立单元**;输出
  逐时刻分解 + 池化配对 Brier/t。回归 `scripts/test_criterion1.py`(两臂去重 /
  相隔 2s 合并 / 跨桶边界 1s 差也合并 / 关市后冻结排除 / 未决跳过 / t 数值)。
* 进 `post_settle` 链(prereg `--verify` 之后、cohort_mark 之前,硬步骤);链内自检
  的 node 3 同时要求 per-file 配对行与池化块。

**真实数据首读(00:20,10-15 批次 n=21/410 已决议)**:15:34Z 冻结 n=10:model 0.0848 /
market 0.0666(diff +0.0182,t=+0.40);16:24Z 冻结 n=11:model 0.0797 / market 0.0871
(−0.0074,t=−0.24);**池化 n=21:0.0821 vs 0.0774(+0.0048,t=+0.18)→ 方向偏市场,
不显著**。与 §75 的历史版(1~6h lead、n=232~389,市场显著更好)不矛盾:本批是
**27~28h lead** 的远月快照,双方都未定价充分,且 n 远未积累;明日全量(池化
n≈192~218)才是判据 1 的裁决样本。

**最终彩排(00:38,`/tmp/rehearse4_10-15.txt`,1088s,15 步零失败)**:链已含
criterion1(硬步骤)与链内自检;报告自带 `ACCEPTED (6/6 acceptance nodes)`,其
criterion 1 段:冻结 15:34 n=25(model 0.0589 / market 0.0840,t=−1.00)、冻结 16:24
n=26(0.0577 / 0.0936,t=−1.66)、**池化 n=51:0.0583 vs 0.0888(diff −0.0305,
t=−1.87,方向偏模型但不显著)**。判定以报告落地时的池化行为准(届时 n≈192~218);
守护进程已换代(pid 90597,00:39 载入最终链)。

**边界发现(实测,已修)**:两盘冻结相隔 1~2 秒(16:24:59 vs 16:25:01),固定宽度分桶
会把它们放进相邻桶→同一信息集被重复计数(池化 n 虚大 30→21);改为**邻近聚类**
(300s 容差,链式)后正确合并,回归钉了"跨桶边界 1s 差"用例。

---

## §85 登记指纹清单 + 覆盖轨迹(判定前的防篡改与时间预测)

**指纹(防篡改)**:`data/prereg/SHA256SUMS.txt` 记录 6 个登记文件的 sha256
(10-14×4 + 10-15×2),`shasum -a 256 -c` 复验全 OK。`prereg_watch.py` 新增
`fingerprint()`:每日冻结成功后把新文件哈希**只追加**进同一清单(已列出的文件绝不
重写/重复追加;写失败静默降级不阻塞冻结)——这样明日判定时可以用一条命令证明
"模型/市场那几列确实是关市前写死的"。回归:`test_prereg_watch.py`(清单两条、
哈希与文件一致、重跑不重复)。

**覆盖轨迹(10-15 批次,关市 20:00 CST = 12:00Z)**:

| 时刻(CST) | 距关市 | 决议 | 占比 |
|---|---|---|---|
| 23:04 | 3.1h | 4/186 | 2% |
| 23:39 | 3.6h | 14/186 | 8% |
| 00:06 | 4.1h | 17/186 | 9% |
| 00:41 | 4.7h | **50/186** | **27%** |

快于 10-14 的先例(4.5h 11%)——若节奏延续,80% 阈值**可能早于 12:00 CST 触发**;
daemon 每 30 分钟自查,无论几点触发都会自动出报告(含 6/6 自检)。

**状态**:回归 23/23;preflight READY;`post_settle` pid 90597(最终链);
两窗口 caffeinate(至 10-17 04:34 / 10-18 ~23:35);无 `.done` 提前落地。

**判据 1 的跨源对拍(00:52)**:独立实现(读冻结文件直算,不改用 criterion1 的代码)
+ 独立结算源(gamma `closed_events`,不走 pmlib 缓存)重算——

* 与 pmlib 的交集 10 个条件上,**胜负零分歧**;
* 同一子集池化:`n=10 model 0.1377 market 0.0873 diff +0.0504 t=+1.05`——两套
  实现、两套结算源**逐位一致**(CROSS-SOURCE AGREE)。

注:gamma 的 `closed_events` 分页窗口只覆盖 10-15 批次的一小部分条件(交集 10 vs
pmlib 已决 57),所以批判决以 pmlib(逐条件 CLOB,永久缓存)为准;§81 已证明
CLOB↔gamma 在 223 个已结仓位上零分歧,本行是判据 1 的第二次同向验证。

**未决尾部的构成(10:10 采样,10-15 批次 125/186)**:按城市聚合后发现尾部**不是随机
卡死,而是时区门控**——未决集中在 `hong-kong 8`、US 各城 34(chicago 5 / nyc 5 /
atlanta 4 / denver 4 / houston 3 / miami 3 / LA 3 / dallas 2 / austin 2 / seattle 2 /
SF 1)、`sao-paulo 5`、`milan 4`、`mexico-city 3` 等;已决的则以亚洲/欧洲/大洋洲为主
(seoul 10 / tokyo 7 / wuhan 7 / singapore 6 …)。即:**当地观测日尚未结束的市场
(尤其美西,10-16 15:00 CST 才日终)无法提前结算**,与 10-14 先例一致(那批也是
20:00 CST 前后补齐)。80% 阈值预期在**美西日终之后的结算潮**中触发(15:00~17:00 CST),
不是失速;阈值与判定协议保持事前写死不变。

**判定前的中间态(10:40,10-15 已决 67%,仅记录不作结论)**:daemon 每小时
`adjudicate --equity-live` 的实时读数:

| 口径 | 对称盘 | 门控盘 |
|---|---|---|
| REALIZED TOTAL(merges+settled,累计) | **+$202.15** | **−$59.75** |

`value-gate minus symmetric: $-261.89 -> SYMMETRIC WINS`(与 10-14 的同向且更大)。
原因线索:本批已结算的部位里多笔 `pay $0.00`(门控盘重仓"模型说低估"的尾部桶);
但剩余 61 个条件(美西/香港等)未决,**最终以报告落地时为准**。若方向保持,这将
是"价值门控在远月尾部桶上被市场反杀"的第二个独立样本(第一个是 10-14 的
−$58.03),对 §65 的资金效率结论有直接影响。

---

## §86 **4g 判定落地(10-15 批次)**:判据 1 市场显著更好;判据 2 对称盘胜;验收 6/6

**触发与产物**:10-16 13:29:42 覆盖达 **154/186(83%)** ≥80% → `post_settle` 自动
跑完整链;13:38:44 首次落盘。**14:54 重发**(修掉 §87 的 scorecard 静默截断后重跑,
真实代码路径 `--force`):`data/post_settle_2026-10-15.txt`(532 行, n_open=186,
n_resolved=**167/186 = 90%**),`.done/.done.json` 同步刷新,落盘后阻塞验收再次
`ACCEPTED (6/6)`。两版数字差异已在下面标注为"13:38 首版 → 14:54 终版"。**触发时点 = 关市后 13.5h**(10-15 20:00 CST → 10-16
13:29 CST),快于 10-14 先例(16.3h 时 79%);残余 32 个条件未决(美西/香港等尾部),
符合"当地观测日未结束"的时区门控判断(§85)。链内自检与落盘后的阻塞验收**两次
均 `ACCEPTED (6/6 acceptance nodes)`**(daemon 日志第 547 行 `-> acceptance:`)。

**判据 1(模型 vs 市场,同刻配对 Brier)**:池化 **n=204**,两冻结时刻分解:

| 冻结(lead) | n | model | market | diff(model−market) | t | 结论 |
|---|---|---|---|---|---|---|
| 10-14 15:34(28.4h) | 112 | 0.2182 | 0.1603 | +0.0579 | +3.32 | MARKET BETTER |
| 10-14 16:24(27.6h) | 116 | 0.2107 | 0.1517 | +0.0590 | +3.42 | MARKET BETTER |
| **池化** | **228** | **0.2144** | **0.1559** | **+0.0585** | **+4.77** | **MARKET BETTER(显著)** |

(13:38 首版:池化 n=204,0.2198 vs 0.1594,+0.0605,t=+4.60——同向同量级。)

独立复算(另写实现、同一数据、报告后 2 条件新决):n=206 → model 0.2178 /
market 0.1578 / diff +0.0600 / t=+4.61,同一结论。与 §75 的历史版(**1~6h lead**,
n=232~389,t=+4.6~+5.9,市场更好)在**两个不同时间尺度上独立同向**——天气层的
`p_yes` 在远月(27~28h)与近月(1~6h)都不优于市场。三列记账形式(同一报告)同向:
如 t1630 对称盘 `cost $695.54 / model $764.48 / market $656.38 / ACTUAL $478.90`
——模型与市场都高估,模型高估更多。

**判据 2(A/B 终判,realized+settled,绝不引用 eq_wx)**:

| 盘 | realized+settled | 其中 merge / settled | FIFO(2h) | 资本效率 |
|---|---|---|---|---|
| 对称盘 | **+$361.47** | +556.38 / +33.02 | $+62.26(desk $69.24) | **+13.49%** |
| 门控盘 | **+$154.03** | +498.51 / +3.57 | $+89.61(desk $107.90) | +8.84% |

`value-gate minus symmetric: $-207.44 -> SYMMETRIC WINS`;资本效率也翻转为对称盘胜
(10-14 是门控盘 +14.14% vs +11.96%)。FIFO(2h) 第二判据本版略偏向门控盘
(89.61 vs 62.26 的模型口径;desk 口径 107.90 vs 69.24),与主判据相反——按事前
约定**主判据 realized+settled 优先**,FIFO 仅在两盘打平时启用(§64.3 判据 2),故不改
结论;此处如实记录供复核。(13:38 首版:A/B −$228.35,资本 9.86% vs 4.51%。)
**两批合并**:10-14 −$58.03 + 10-15 −$207.44 → 价值门控在两个独立批次上按
realized+settled 都输;与判据 1 的"市场更好"自洽(门控按模型买"低估"腿,模型错→
门控受伤更重)。

**判据 3(门控阈值体检,`gate_scorecard --days 14`,全量版)**:4631 buckets/421 winners,
Brier 0.0623;`min_p 0.02: dead-but-WON 4/2509 = 0.16%, locked-lost 0/0`;0.05/0.10/0.15
档 dead-but-WON 13/2851、35/3216、71/3481(0.45%/1.1%/2.0%),locked-lost 0/0/2 → 阈值
越松尾部错误越多、越紧样本越少,0.02 仍是最优点。(13:38 首版只有 737 桶,是
gamma 慢导致的静默截断,见 §87;结论未变但证据更足。)

**权益口径(§67,14:54 终版)**:tape-mid 对称 −$85.62 vs 门控 −$289.23;CLOB hist
+$1136.41 vs +$923.22;两个 winner 均 SYMMETRIC;stale 31%/30%(账本新鲜,与 10-14
的 100% 陈旧形成对照——那次是 §76 停摆的后果)。

**结论(4g)**:① 判据 1 → **市场显著更好,模型无外生优势**(两个时间尺度、两套独立
实现);② 判据 2 → **对称盘胜**(realized+settled 与资本效率双输面);③ 判据 3 →
现行门控阈值稳健,但门控策略本身证据不利;④ 验收链、自检、跨源对拍全部通过。
**上线含义**:4h 实盘若要继续,不采用价值门控(或至少先对尾部/远月桶重估);
下一步可跑的加强验证是 10-16 批次(自动接管,判定窗口约 10-17 午间)。

**收尾归因(13:58,§86 附带)**:判定落地后跑全量回归时 `test_settle.py` 出现一次
非零退出。定位:**不是逻辑回归**——该测试用 `force=True` 现场问 CLOB 确认"赢/输
桶对",当时端点高延迟(markets 6.2s / book 2.2s,均可达但慢),叠加判定链自身的
6 个 `--verify`(每个要问上百个条件)与我的独立复算,并发把 `pmlib` 熔断器打到
fast-fail,扫描落空 → 测试按设计 `SKIP (rc=2)`。修法:把扫描改成**有界重试**
(4 次、退避 3/6/9s、每次新缓存),并把 SKIP 的成因打印出来;单跑复验通过。
教训:对 `clob.polymarket.com/markets` 的 `force=True` 调用是有速率代价的,
大批量复算应与判定链错峰。守护进程不受影响(books 13:55 / gt 13:58 仍新鲜)。

---

## §87 scorecard 在判定中是"静默截断"的:gamma 变慢 + 硬编码 30s 超时 → 修 TTL 缓存并重发报告

**发现(14:35~14:50)**:判定落地后复核时,`gate_scorecard --days 14` 全量跑出
**4631 桶**,而 13:38 报告里只有 **737 桶**;同时 `test_settle.py` 出现 SKIP、
`closed_events(pages=2)` 返回 **0 事件**。逐步定位:

1. gamma `/events` 的响应随 page 增大而**巨慢**:limit=5 → 1.5s,limit=25 → 9.6s,
   limit=100 → 38s(**当天早些时候仅 3.7s**);缓存文件显示每页 **5~6 MB**(近期
   天气事件单场含 452~964 个市场),是代理带宽(~40-200 KB/s)在拖。
2. `closed_events()` 用 `fetch(force=True)` 默认 **timeout=30**;一旦某页超时,
   旧代码 `if not d: break` **静默**截断事件列表 → scorecard 少算(737 vs 4631)、
   edge_ledger 空、test_settle 走 SKIP。**没有一行告警**,这是最危险的部分。
3. 另有一条隐性交互:**熔断器(§79)在单进程内会吞掉重试**——3 次失败后 120s 内
   所有 fetch 直接返回 None,所以"多试几次"在原地无效。

**修复**:
* `closed_events(pages, page=100, timeout=90, ttl=1800)`:超时 90s;某页失败**打印
  告警**并说明覆盖可能不足(不再静默);**不改页大小**——实测 25/页会把 14 天窗口
  砍到 66 桶(0.6 万→0.06 万),深度必须保住。
* `pmlib.fetch(..., ttl=N)`:强制刷新时,若缓存副本比 ttl 新则直接复用。gamma 页面
  按时序排列、内容变化以小时计,30 分钟 TTL 让 scorecard/edge_ledger/forecast_error/
  测试/判定链**共用同一次 30MB 抓取**;回归钉了"新鲜复用/过期重取"两态。
* 新增 `pmlib.breaker_cooldown()` 诊断:调用方要重试可精确等过冷却,而不是空转;
  `test_settle.py` 的扫描改为**有界重试 + 冷却等待**,并打印 SKIP 成因。

**重发**:`post_settle --force --cohort 2026-10-15T12:00:00Z`(14:51~14:54,全部
走真实代码路径)重写报告与 `.done`;落盘后阻塞验收 `ACCEPTED (6/6)`。首版报告
保留在 `/tmp/report10-15_1340_backup.txt` 作为审计对照;§86 的数字已按终版更新,
两版差异(略)不影响任何结论方向。

**教训(写给未来的自己)**:任何"外部列表 + 分页 + 失败即 break"的取数路径,
失败必须是**可见**的;而带 TTL 的缓存对"又大又慢、变化缓慢"的上游(这里是 5-6MB/页
的 gamma)是必需品,不是优化。

---

## §88 C1 非天气市场扫描(步骤 1):四条件并非天气独有——**crypto 阈值阶梯**与部分 tech/商业盘也过关

**动机**:天气的 edge 不是"天气",而是四条件(maker 免费 / 两腿合计 <$1 的空间 /
有 taker 流量 / 结算快)。§4-§5 只量过天气,本轮用同一公式跨 tag 量一遍:
`space = 1 − (yes_bid + no_bid)`、`postable = space − 2·tick`(两腿各改善 1 tick)、
深度=两腿最优价挂量取小、流量=vol24(新工具 `scripts/scan_tags.py`,快照落
`data/snapshots/tags_scan_*.json`)。

**过程中修掉两个取数 bug(都会给出错误结论,记录以备将来)**
1. **gamma `/markets` 忽略 `tag_slug`**——9 个 tag 返回**同一批**全局头部市场(表现:
   每个 tag 的统计逐位相同)。`tag_slug` 只在 `/events` 上生效;已改为拉事件再摊平市场。
2. **CLOB `/books` 的 `asks` 数组是"最优在最后"**(bids 也是),与直觉相反。用
   `asks[0]` 会取到**最差卖价**,使 ask 和 ≈ 1.98(荒谬值);已用 tape 逐桶对拍确认
   (tape `yes_ask` = `asks[-1]`)。**bids 取 `[-1]` 是对的,所以 space/depth 数字未受影响。**

**另一处判据修正**:初版用 `|mid_yes + mid_no − 1| ≤ 0.05` 当"账面一致"过滤,把
**宽价差市场**(mid 天然分散)全部误杀——business 的 22 个候选被砍到 0。正确的
病态判据是"交叉盘(ask<bid)"与"极宽(买卖差 >25¢)";已改。

**修正后的结果(9 tag × 前 60 市场,337 个双腿市场)**:通过
postable≥1% + 深度≥20 + 未交叉 + vol24≥$500 + maker 免费 的候选 **44 个**:

| 类别 | 代表候选(space / 深度 / vol24) |
|---|---|
| **crypto(阈值阶梯!)** | `bitcoin-above-82k-oct-21` 2.0% / **250 股** / $26.8k;`bitcoin-dip-80k-oct-16` / $45k;`btc-above-80k-oct-18` 1.1% / 112 / $13.4k;`papertrade-fdv` 16% / 27 / $10.4k |
| tech | `anthropic 第二佳代码竞技场` 2% / 90 / $4.1k;`astra 模型发布` 1% / **272** / $3.2k;`fable 5.2` 1% / 103 / $6.7k;`hayden 热搜` 10% / 40 / $5.4k |
| business | `苹果市值第一` 3.9% / 53 / $10.3k;`十年期美债<4%` 1.6% / **239** / $2.6k;`alphabet 第三` 8% / 31 / $1.9k |
| geopolitics/politics | `以色列对叙利亚行动` 3% / 51 / $36.1k;`法国大选 Glucksmann` 1.1% / 20 / **$199k** |
| **weather(对照)** | `chicago 最高温` 9.1% / 72 / $13.1k(与前几轮的天气扫描一致) |

**真实性核对(防僵尸盘口)**:对前 10 个候选拉 CLOB `prices-history`(近 24h、30 分钟
粒度):**全部有 24~43 个成交点,末价都落在当前买卖带内或刚触过带边**——不是没人
交易的死盘。对照:tag 层面 crypto 的 `vol/depth` 周转 196、weather 482、politics 42、
sports 19;而"只有空间没流量"的典型是 economics(vol24 中位 $40)。

**结论(步骤 1)**:四条件**并非天气独有**。最接近天气同构的是
**crypto 价格阈值市场**(多行权价 × 多日期、每日/每周结算、maker 免费、薄档位有真实
流量)——可迁移性最高;tech/business/geopolitics 里也有零散候选,但每个市场是
"一次性事件",没有天气那种每天复购的流水线结构。
**下一步(步骤 2)**:对 crypto 阈值阶梯起一个**只读影子观察盘**(无资金,复用
`quote_engine` 的对称口径,不做模型门控——A/B 已证对称更稳),跑 1~2 周后比较
realized/成交率与天气盘;同时把每 24h 的 tag 扫描落盘,观察候选的**持续性**。

---

## §89 C2 按城市 P&L 排名:少数城市扛大梁,**atlanta/shenzhen/munich 两盘双亏**(候选剔除,但先影测)

**工具**:`scripts/city_pnl.py`(新,含 `scripts/test_city_pnl.py` 回归,25/25 绿)。
把 `events.jsonl` 的 merge gain 与 settle pnl 按 condition 汇总,城市从市场 slug
(`temperature-in-<city>-on-`)还原——映射来源 `universe_hist.jsonl`+`universe.json`
并集(市场退市后仍可归属),**未映射条件 0**。快照:`data/snapshots/city_pnl_2026-10-17.json`。

**口径警告**:这是**事件日志全量累计**(含更早纪元、无时间过滤),与 4g 报告的
`realized+settled` 窗口不同;绝对值($456.8/$331.9)对不上报告数字是正常的,
本表用于**城市间相对排名**,不用于核对总账。

**结果(两盘 realized = merge + settle,49 城)**

| 城市 | 对称盘 | 门控盘 | 备注 |
|---|---|---|---|
| helsinki | +76.4 | +65.4 | **两盘前三** |
| taipei | +57.2 | +51.0 | **两盘前三**,成交仅 65/54 笔——单笔质量高 |
| chicago | +50.7 | +43.0 | **两盘前三** |
| hong-kong | +18.6 | +74.9 | 流量王(303/253 成交),两盘皆正 |
| wellington | +72.3 | +12.4 | 流量高(261/217) |
| tokyo / madrid / amsterdam / beijing / cape-town | 均正 | 均正 | 稳定正贡献 |
| chengdu / dallas | +8.2 / +24.0 | +62.6 / +55.7 | 门控盘更强 |
| **atlanta** | **−70.3** | **−50.9** | 两盘双亏 |
| **shenzhen** | **−75.8** | **−30.4** | 两盘双亏,成交 126/119 不算少 |
| **munich** | **−41.0** | **−41.7** | 两盘双亏,成交 99/115 |
| chongqing / ankara / london / kuala-lumpur | 负 | 负 | 两盘同向为负 |
| singapore / shanghai / warsaw / austin 等 10 城 | 正↔负 | 符号翻转 | 噪声大,单盘结论不可信 |

**统计**:两盘城市级相关 **0.724**;两盘皆正 27 城、皆负 12 城、翻转 10 城。
对称盘 35 城正(+802.3)对 14 城负(−345.5);门控盘 29 城正(+723.2)对 20 城负(−391.3)。
**若剔除两盘皆负的 12 城**:对称 +327.9、门控 +290.0(回吐变贡献)。
最差城市都有可观成交量(atlanta 54 笔、munich 99 笔),不是"没成交所以没成本",
更像**持续被逆向选择**(报价挂在被知情流量打的档位上)。

**决策(谨慎)**:post-hoc 按城市剔除有过拟合风险(10 个翻转城就是证据),
不直接改实盘配置。**加为 C6 影子变体**:起一个"排除 persistent-negative 城市
名单"的对照盘,与全量盘并行 2 周比 realized/成交率;若优势稳定再合并。
同时把"两盘皆正 27 城"作为 §13"集中到高流量档位"的城市级证据(两盘三项
Top-3 一致:helsinki/taipei/chicago,不是偶然)。

---

## §90 C3 做市奖励金化:官方公式对拍后——天气奖励池 **$12.1k/天**,我们的尺寸政策把大头让在桌上

**动机**:§4 起我们把"maker 免费"当四条件之一,但 `rewardsMinSize`/`rewardsMaxSpread`/
`clobRewards` 从未金化。本轮把官方文档(经 SOCKS 代理拉 `docs.polymarket.com/programs/
liquidity-rewards.md` + `market-data/market-details.md`)逐条对拍,写了
`scripts/rewards_yield.py`(+`test_rewards_yield.py`,26/26 绿),纯计算,无资金。

**官方计分(照抄,docs 2026-10-17)**
- `S(v,s) = ((v−s)/v)² · b`,`v`=rewardsMaxSpread(cents),`s`=距**尺寸裁剪后中点**的
  距离(cents);`rewardsMinSize`(股)以下**记 0 分**。
- `Q_one` = m 上买单 + m′(互补腿)上卖单的 ΣS·size;`Q_two` = 镜像。
  **我们的结构(YES bid + NO bid)恰好落在 Q_one/Q_two 两侧 → 官方鼓励的双边形态。**
- `Q_min = max(min(Q_one,Q_two), max(Q_one,Q_two)/3)`(mid∈[0.10,0.90]);
  区间外单边=0,必须双边。每分钟随机采样、每天 ≤1440 采;按 `Q_epoch` 份额分池,
  **UTC 0 点日结,pUSD,< $1 不付**。
- 单位:`rewardsMinSize` 股 / `rewardsMaxSpread` 分 / `rewardsDailyRate` $/天(生效期字段)。

**读数(快照 `data/snapshots/rewards_2026-10-17.json`,2026-10-17 00:4x)**
- 全宇宙:**443 个活跃奖励市场、Σ $12,101/天**;其中 380 个是 **10-16 才开**的
  (新补贴,竞争大概率还在爬坡,此读数偏早)。
- 可报价子集(有 probs + 新鲜盘口 + 过 quote_engine 过滤):**294 市场、Σ $8,560/天**。
- 按现政策(size≤20)满足门槛的市场 161 个、池 **$4,705/天**;把 min 以下短腿按
  `rewardsMinSize` 加码(触价深度允许时)可覆盖 199 市场、**$7,253/天**;
  **净让掉 $3,855/天**,大头是 `min=100 股` 的肥池——我们 size=20 在数学上进不去。
- 最肥单市场:`shanghai 28°C $215/天`(min 100)、`27°C $170`、`qingdao 23°C $116`、
  `tokyo 24°C $113`、singapore/taipei/guangzhou/KL `33°C ≈$110`。
- 效率最高的(每 $ 需名义资金):`min=20` 的 **$56~58/天**池(istanbul/atlanta/austin/
  paris/tel-aviv/beijing/helsinki…),双腿各 20 股 ≈ **$20 名义资金**;我们现报价在这些
  市场已达标(Q_min 4~16),89 个这类市场池子合计 **$2,514/天**。
- 城市池(可报价子集):shanghai 534,tokyo/wellington/shenzhen/guangzhou/busan/beijing
  各 300,singapore 285($/天)。
- 当前实际挂单瞬间:对称盘 12 单中 1 单达标、门控盘 9 单中 2 单——瞬时低,但这是挂单
  节奏问题(每 cycle 重挂),政策层面见上。

**结论与边界**:若文档兑现,奖励量级与 merge 收入同量级(甚至更大),**但这是"独占池"的上限**:
(1) 实际收入 = Q我们/ΣQ全体,竞争份额本地不可观测;(2) 奖励只在**真实挂单**上产生,
影子盘永远测不出这一项 → 只能实盘小额首日实测;(3) "尺寸裁剪后中点"用 touch 中值近似;
(4) 奖励**不改变逆向选择风险**,不得为奖励去接 dead bucket 的单腿——`min_p_side` 门控保留。

**行动(不改实盘结论)**:
- C6 增一个**奖励型尺寸政策**变体:`报价 size = max(5, min(20, depth))` → 改为
  `max(cfg_size, rewardsMinSize)`(资本允许时),影子只能验证它对 merge/库存的影响,
  奖励收入列为实盘阶段独立测量项(首日先验 $1 起付)。
- 追一个 `C3b`:用 tape 触价深度粗估竞争的 `ΣQ_min`(下界),缩小"上限"与实际的距离。

---

## §91 C5 队列保真度:B_ 占比 **44%→55.6% 上升**,taker 大小校准后 ~24% 才能到达我们

**工具**:`scripts/queue_survival.py`(+`test_queue_survival.py`,27/27 绿),快照
`data/snapshots/queue_survival_2026-10-18_preclose.json`。把 §62 的填充分类(A 新档位/B 穿过
我们/B_ 前面的人可吸收/C 在更优价后面)做成**按 UTC 日时序**,并用同市场 tape
taker 打印大小估计每个 B_ 的存活率 `P(print_size > 前方挂量)`。

**读数(当前 state 纪元内)**

| 盘 | 10-14 | 10-15 | 10-16 | 10-17 | 10-18 | B_ 存活均值 |
|---|---|---|---|---|---|---|
| 对称 `data/shadow` | 44.4% | 49.4% | 54.5% | 55.1% | **55.6%** | 0.24(4135 个 B_) |
| 门控 `data/shadow_vg` | 45.4% | 49.8% | 53.6% | 54.3% | **55.2%** | 0.24(4205 个 B_) |

- **B_ 占比单调上升**;且 10-16 跳升的时点与 §90 奖励池 10-16 上线吻合——假设:
  奖励把 maker 吸引到同价位,我们从"创造新档位"(A)越来越多变成"加入已有档位"(B_)。
- taker 大小校准:平均只有 **~24%** 的 B_ 打印大于我们前方的挂量(即真正能轮到我)。
- 两界与校准(本工具的 era 重放,**不是队列窗口口径**,不与 §86 报告数字对比):
  对称 raw $1381.30 / strict(全丢 B_) $618.40 / **calibrated $798.00**;
  门控 raw $1508.12 / strict $606.87 / calibrated $819.52。

**结论**:影子 raw 数字随竞争上升而**越来越乐观**;规划用 strict 下界($607-618 口径),
"最可能值"用 calibrated;两者都应在实盘首周用真实成交复核(那时 B_ 假设直接消失)。
工具已可随时重跑观察 B_ 占比是否继续爬——若爬,说明影子的成交率需要更大幅折减。

**方法边界**:calibrated 是按存活率的线性插值(成交→merge 归因非线性);taker 分布
按 (cond, token) 池化,少数市场样本 <8 时回退全局分布;这些都是明示的近似。

---

## §92 C4(上)模型增量的诚实测试:记账已上线 + 即刻背景——lead-1 预报误差 sd≈1.09°C,稳健性差于 §86 的事后口径

**背景读数**(`forecast_error.py`,previous-runs API,2058 样本/49 城/14 天):
- 日最高温预报误差:lead1 **sd 1.09°C**(p90 1.8),lead2 1.45,lead3 1.60;
  日最低温:0.93 / 1.79 / 1.93。→ 我们生产用的 `fc_lead_sigma(lead)` 有实测依据。
- 用**真实预报误差**重跑 §86 的门控体检:3685 桶、Brier 0.0725;
  **dead-but-won 9 个 @min_p=0.02**(事后口径 §86 是 4/2509),0.15 档 26 个;
  **locked-but-lost 仍为 0**(所有档位)。→ 结论不翻转,但"dead"侧阈值在真实误差下
  更脆弱(0.25%→0.6%@0.02 → 1.4%@0.15);"locked"侧继续稳健。

**记账上线(为 lead 分层增量测试)**:`weather.annotate()` 现在把每个快照的三种预测
写进 `pyes_ledger.jsonl`:
- `p`=live(METAR 站点实况优先)、`p_grid`=网格 reanalysis nowcast(无 METAR)、
  `p_none`=纯数值预报(无 running extreme、无 sigma 收缩),另记 `lead`。
  三者共用同一 sigma/bias/frac_left,唯一变动是 nowcast 来源。

**评分工具**:`scripts/nowcast_gain.py`(+`test_nowcast_gain.py`,28/28 绿):
把快照与 `closed_events` 的结算结果按 (ts, cond) 配对(收盘后快照剔除),
按 lead 0-1 / 2+ 分层输出 Brier(三种变体)与配对 t(live vs grid / live vs none)。
当前 ledger 里的历史行没有对照字段 → **读数需等 1~3 天新快照积累**。
目的不是找 alpha(§75/§86 已否证),而是界定 nowcast 在 lead≤1 的风控价值、
决定 `min_p_side` 是否需要按 lead 分档。

**实证(01:07)**:影子盘重启加载新代码后,首三个快照(probs_1792170259/264/268)
769/769 行均带 `p_grid`/`p_none`,`pyes_ledger` +3105 行——记账链路已工作,
结算对拍数据从今天开始积累。

---

## §93 C3b 竞争份额估计:触价深度折算后 ~$1.4k/天(仍偏乐观的下探值)

**方法**:`scripts/reward_share.py`(+`test_reward_share.py`):对 §90 中我们已达标
(`Q_min>0`)的 153 个市场,把**可见触价挂量**当作全部竞争(以触价距离计 S),算
`share ≈ Q我们/(Q我们+Q竞争)`。快照 `data/snapshots/reward_share_2026-10-17.json`。

**读数**:solo 上限 $4,982/天 → 触价缩水后 **$1,424/天**(上限的 28.6%)。
份额分布大多在 **38%~65%**,个别市场触价不达标 → 100%(竞争为 0 的低估)。

**边界(必须记住)**:这是**偏乐观**的下探,不是期望值——(1) 带内更深的挂单不可见,
真实 ΣQ_min 只会更大;(2) 比触价更近中点的挂单 S 更高;(3) 奖励 10-16 才上线,
maker 正在涌入(B_ 占比 §91 同日跳升是旁证),份额会随时间衰减。

**与 §90 合并的结论**:奖励维度量级真实存在(即使打对折也有 ~$0.7k/天),但在实盘
首日实测前,一切数字按"上限/参考"对待;报价尺寸不够 `rewardsMinSize` 的市场(§90
的 $3,855/天让出部分)才是最确定的"可修复漏损"。

**§88 附注(2026-10-17 01:00)**:已上线 `scripts/tag_persistence.py`(每日一扫描由
`tag_scan_daily.py` 常驻,watchdog 托管)作为 10-20 决策读数。首个 27 分钟窗口的 7 次
扫描显示:候选集**帧间轮换很大**(0 个市场 7/7 过筛;≥4/7 的 19 个以 weather/tech/
business 为主,crypto 0 个)。判读纪律:每 tag 只取前 60 市场,"未过筛"≠退市——
表内同时给"过筛/采样"两列;真正的判定用 **3 天 × 每日扫描** 的 ≥2/3 过筛率。

---

## §94 C1 步骤 2 提前开跑:非天气**只读影子盘 `shadow_nw` 已上线**(不等 10-20)

**决策调整**:原计划"等 3 天 tag 持续性再决定是否开盘"。只读影子盘无资金、无风险、
成本≈0,提前开跑只是把数据起点前移 3 天;10-20 的持续性读数改为**续/扩/杀**的判据。

**工程(全部离线可得,天气管线零改动)**
1. `scripts/nonweather_universe.py`(+`test_nonweather_universe.py`):从最新 tag 扫描
   快照按 §88 四条件筛非天气市场,合并旧名单(防中途掉出)、按 end 过期淘汰、
   score=postable×min(depth,200)×√vol24 截断。首版 **26 个市场**(BTC 阶梯、tech、
   business、geopolitics),落 `data/tape/nonweather_universe.json`。
2. `recorder.py` 增非天气通道:**独立文件** `data/tape/nonweather_books.jsonl` /
   `nonweather_trades.jsonl`(天气的 books/trades/universe 一秒都不受影响——
   post_settle 的批次发现、criterion1、city_pnl 等都看不到这些行)。刷新时自动
   重读名单文件,名单更新即生效。
3. `shadow.py` 增 `--books-file/--prints-files/--universe-file/--no-weather-gate`
   (默认值=旧行为,天气盘不受影响);非门控时对 universe 里所有市场对称报价,
   asset 映射含本盘 universe。
4. watchdog 增 `shadow_nw` 条目(现守护 **12 个**进程)。

**首日现场**:开盘即 22 个市场 44 条报价(双腿、$414 名义),例:BTC-above-82k
yes 0.38/0.40 盘口;未门控报价出现极端档(0.956/0.034)属预期,由结算数据裁决。
读数口径:与天气两盘同源(merge+settle),每 2 周与 §89/§86 的结果对比;若 crypto
候选 10-20 持续性差,本条线直接关停,成本已沉没为零。

**边界**:非天气市场是"一次性事件"合集,没有天气的每日复购结构;本盘验证的是
"四条件(免费 maker/空间/流量/快结算)是否在非天气域也能产生正 realized",
不是复制天气的规模。

**踩坑记录(写给未来)**:①附加通道的 flush——`poll_trades` 原来只 flush 天气句柄,
非天气行压在 8KB 缓冲区里,重启进程会把它们全部丢掉(表现为"抓到了但文件是空的");
已修(`extra_fh.flush()`)。②全局 /trades 窗口很浅:1000~2000 行常只覆盖 1~3 分钟
的全站成交,4s 轮询在夜间安静时够用,白天高峰期可能漏抓——非天气盘没有 sweeper
地面真值兜底,这是该盘 realized 的已知下界来源(方向性偏差:漏抓≈少成交,不虚增)。

---

## §95 C6 变体盘扩编 + 资金需求实测:$2k 上限把主盘**卡住 21~23% 的时间**

**新开 3 个零成本 C6 变体盘**(watchdog 托管,与主盘/门控盘同 tape 并行):
- `shadow_ct`:只做 contested 桶(`--contested-band 0.15,0.85`,按 p_yes 过滤);
- `shadow_e2`:`--min-edge 0.02`(更肥的报价才挂;顺带验证"报价退回触点不改善"的取舍);
- `shadow_c1k`:`--max-exposure 1000`(**半资金**盘——直接量化"钱少一半会损失多少")。
新开关皆有回归(`test_shadow_gate.py` 扩 3 例);开盘首轮:ct 270 腿 / e2 278 / c1k 151。

**发现:两个主力盘早已被资金上限打满**。开盘时主盘 `inv_cost $1927/$2000`、
门控盘 `$1942/$2000` → 每周新增报价预算只剩 ~$60~73(17/14 腿),而新盘同一时刻
能挂 270 腿。**过去两天的 realized 是在被卡状态下取得的**。

**资金需求实测**(`scripts/capital_need.py`,+`test_capital_need.py`,台账重放):

| 盘 | 窗口 | 库存成本 p50 / p95 / max | ≥cap−100 时间占比 | 净库存积累 |
|---|---|---|---|---|
| data/shadow | 64.1h | $1704 / **$1975** / $1988 | **22.9%** | **+$721/天** |
| data/shadow_vg | 62.3h | $1802 / $1980 / $1997 | 20.3% | +$744/天 |

- 要 95%/99% 时间不被卡,上限需要 **≥$1,975/$1,978**——即 $2k 上限从"安全垫"
  变成了"硬墙";库存以 ~$720/天净积累,不加钱就只能靠限流。
- 交叉参考 §65:overlap 窗口 ROI +16.25%(对称)/+18.45%(门控)是按**平均库存**
  ($2.7k/$1.7k 成本口径)算的;被卡状态下这个 ROI 含"限流保护"成分。
- 对"多大资金"的直接含义:按现强度,**每车(quote cohort)需要 ~$2k 且持续补水**;
  半资金曲线由 `shadow_c1k` 定量,2 周后与主盘对比可得"资本边际收益"的第一手数据。
  GO_LIVE 的 ≥$10k 建议维持(还含 gas/结算缓冲/多日周转)。

**读表纪律**:这 5 个新盘(ct/e2/c1k/nc/rs)+ nw 都是对照实验,**不进入 4g 判定链**
(判定只读 `data/shadow` 与 `data/shadow_vg`);两周后统一用 `capital_need.py` +
`city_pnl.py` + `queue_survival.py` 三件套读差异。

**§95 附注(01:35,资金锁定的解剖)**:主盘 $1927 库存 = **$1709(165 个仓)是
10-16 批次"已关市、等结算"的仓位** + $218 活跃批次 + $0 已结算残仓。也就是说
"被卡"不是 bug,是**结算时滞锁资**:10-15 批次的 settle 波从收盘后 +1.9h 到 +30.5h、
中位 **+12.1h**;10-16 批次收盘才 5.5h,刚落了 12 笔(最早 +3.4h)。
封锁时段(成本≥$1900)明细:白天是 0.1~0.6h 的碎片(填满→merge 回血),**大块是
10-16 19:06 → 10-17 01:26 的 6.3h+**(收盘批次压库存+新批次无处报价);全窗口
14.7h/64.1h=22.9%。**推论:天气盘要 24h 不被限流,上限 ≈ 两个 cohort 的库存 ≈ $4k**;
$2k 只够一个 cohort,每天夜间必然停摆 ~6h。实盘 ≥$10k 的建议不变(加 gas/结算缓冲)。

**§94 附注(01:45,非天气成交抓取率修复)**。实测全局 `/trades` 窗口极浅:500 行只覆盖
**~15 秒**全站成交(≈2000 笔/分钟),route 进全局 feed 的旧通道对非天气市场实测
**只抓到 11%**(1/9 笔,漏 $430 名义)。修复:
- 新审计工具 `scripts/capture_audit.py`(+test):用 `?market=<cond>` 逐市场拉取做
  地面真值,对比 `nonweather_trades.jsonl` 算覆盖率/漏单名义额。
- recorder 非天气通道改为**逐市场轮询**(26 市场 × 60s,limit 500);重启即回填 24h
  **1203 笔**。复测(since 01:00):**27/29 = 93.1%,漏 $3.01**(此前 11%/漏 $430)。
- 残余边界:极活跃市场(如 Glucksmann,$199k vol)单轮可能超 500 笔;漏抓方向保守
  (少算成交,不虚增 realized)。天气盘不受影响(sweeper 有地面真值)。

**§95 附注(02:0x,实验完整性审计 + 一个策略冲突修复)**。新工具 `scripts/arms_readout.py`
(+test)对 8 个盘子逐条核对声明的策略不变量(资金上限/contested 带/edge 下限/排除城市/
奖励尺寸),并打印统一读数表。首跑抓到 **`shadow_rs` 违约**:38/95 个奖励池市场挂单
**恰好是 rewardsMinSize 的一半**——系 quote_engine 的库存再平衡逻辑
(`iy>inn → y_sz=int(y_sz*0.5)`)把固定尺寸腰斩,导致这些腿奖励得 0 分,破坏实验。
**修复**:`size_map`(固定尺寸)模式下跳过再平衡减半(风险控制交给 pair/edge 约束);
回归钉住(病态库存下固定尺寸不被腰斩)。重启后复测 **8/8 盘全部 OK**。
教训:凡"策略开关"都要有**独立的不变量审计**,否则实验跑两周可能测的是别的东西。

---

## §96 逆向选择度量(新):成交后 +1h 中值价平均逆向 **1.1¢**、46% 被"打穿"——§89 双亏城市的机制

**工具**:`scripts/adverse_selection.py`(+`test_adverse_selection.py`)。对每笔(era 对齐的)
成交:取成交时点前 ≤600s 的盘口中值 与 +10min/+1h 的首个盘口中值,
`drift = mid(t+H) − 成交价`;我们是买入方,**负漂移=被逆向选择(picked off)**。城市走
`city_pnl.cond_city_map`。快照 `data/snapshots/adverse_selection_{shadow,shadow_vg}.json`。

**读数(对称盘,n=3048 @+1h,3048/3830 可测)**

| 口径 | 均值 | 中值 | pickoff(<-1¢) |
|---|---|---|---|
| +10min | −0.65¢ | +0.50¢ | 35.9% |
| +1h | **−1.08¢** | −0.50¢ | **45.9%** |

门控盘同量级(−1.18¢ / 46.6%)——**门控不解决逆向选择**(它选"买哪条腿",不选"报价是否过时")。

**城市分化(±1h 漂移)**:最差 jeddah −9.9¢(n=34)、busan −5.5¢、chongqing −4.7¢、
austin −4.5¢、**tokyo −4.1¢**、kuala-lumpur −4.0¢、**shenzhen −3.8¢**、istanbul −3.6¢、
shanghai −3.6¢;最好 **cape-town +5.9¢**、taipei +3.1¢、helsinki +2.2¢、moscow +2.0¢。

**与 §89 互证**:shenzhen/chongqing/kuala-lumpur/istanbul 是"坏 P&L + 坏漂移"双料;
helsinki/taipei/cape-town 是"好 P&L + 好漂移"双料——**机制证据支持 nc 变体的城市过滤**,
不必等两周 realized。反例 **tokyo**:P&L 正(靠 merge)但漂移差(剩仓毒性),说明
merge 收入与 leftover 毒性是两个独立通道,城市评分需要双指标。

**量级含义**:平均 1.1¢ 漂移 vs 名义 edge 1~3¢/对 → 逆向漂移吃掉名义 edge 的
1/3~100% 不等,是影子 realized 相对"edge×成交"算术的主要漏损机制,与 §91 队列
折减、§95 库存锁定共同构成"诚实下界"三件套。

**行动**:jeddah/busan 样本小(n≈35)且 Jeddah 是极端离群,暂不剔除;把
jeddah/busan/austin/tel-aviv 列入**城市观察名单**,与 nc 变体/§89 名单在 10-20 一并评估。

**§94 附注(02:30,C1 影子盘"永远不成交"bug——实盘级验证抓出)**。深检"nw 盘 0 成交"时发现:
过去 1 小时有 **16 笔满足条件的 SELL 打印**落在开放区间内、价格 ≤ 我们的买价,
但账面 0 笔成交。根因:`shadow.py` 的**周期性 `_amap` 重建**(每 10 个 cycle)
调用了 `asset_map()` 的**默认路径(仅天气 universe)**,把非天气 token 从
asset→(cond,leg) 映射里**静默抹掉**——nw 盘从第 11 个周期起永远无法把打印
映射到区间,即"挂着单但永不成交"。修复:`amap_paths()` 统一携带本盘 universe
(boot 与周期刷新共用),回归钉住。**实盘验证**:重启后 4 分钟内成交 3 笔
(cash -$27.10, 库存 44.2 股),对照修复前 80+ 分钟 0 成交。
影响窗口 01:20~02:27(约 1h)的 nw 成交永久丢失(保守方向);C1 实验的
realized 纪元自 02:27 起算。教训:凡"映射/名单"类状态,必须审计**周期刷新路径**
是否与 boot 路径一致——这个 bug 差一点让两周的 C1 读数得出"非天气无 edge"的假结论。

**§86 附注(03:16,10-16 批次中期观察,非结论;以正式报告为准)**。结算波进行到
40%(82/203)时的 cohort 维度实时汇总:
- 对称:merge +$379.61 + settle **−$124.48** = +$255.13;
- 门控:merge +$461.24 + settle **−$45.44** = +$415.80 —— **门控暂领先 $161**,
  与 10-15(对称领先 $207)方向相反。
**按城市拆解 settle 亏损(发现机制)**:两盘亏损集中在**同样几个城市**
(seoul/shanghai/KL/singapore/guangzhou),但对称的亏损是门控的 3~6 倍
(shanghai −67 vs −10、seoul −39 vs −22、KL −27 vs ~0)。
含义:两臂 quote 同一条 tape,A/B 差异**由"哪些剩仓堆积"决定,而非 merge 流量**——
门控通过"只买 ≤ 公允值的腿"在同样的城市少接了几笔最终变垃圾的腿。
这再次印证剩仓/regret 风险是主战场(§96),且左尾高度城市化(§89)。
(中期数会随剩余 60% 结算显著变化;正式 `post_settle` 报告落地后本节以上述
报告数字为准,本节仅存档观察。)

## §97 收尾自动化:批次报告 -> 结论草稿的最后一公里(10-17 04:0x)

问题:`post_settle` 链在报告落地时产出 `.done` + 链内 6/6 验收,但"把报告折叠进
CONCLUSION/FINDINGS"仍靠人工;10-16/10-17 判定窗口跨夜,无人值守时报告会悬置。

做法:新增 `scripts/finalize_watch.py`(+`test_finalize_watch.py`,41/41 全绿),
watchdog 托管、20min 轮询。任一 `data/post_settle_<tag>.done` 出现且尚无对应
`data/finalize_<tag>.md` 时自动:
1. 刷新 `batch_summary.py`(--json 快照,批数/判据1/验收/结论就绪状态);
2. 复跑 blocking 六节点验收(`verdict_check.py --cohort`);
3. 复跑 `cohort_preview.py`(merge/settle 终值);
4. 写 `data/finalize_<tag>.md`:CONCLUSION §2 骨架自动填充 + **预注册分支
   机械选择**(对称胜/门控胜,取自审计 Δ,两分支文本照录 §0-A 与 §2 解读)
   + fold-in 前人工复核清单 + 三段原始输出(验收/批汇总/预览)。

纪律:草稿**不自动改 CONCLUSION/FINDINGS**——折叠前必须人工过 §3 清单
(覆盖率/样本、验收、判据方向),保证"报告 -> 定论"始终有人签字。
部署验证:watchdog 重生链路 OK(被杀 70s 内自动拉起);用 10-15 报告端到端
干跑(伪装 tag 10-99)产出 draft 后清理,四节齐全、无残留。
生效范围:`--since 2026-10-16`(10-16、10-17,及若门控胜需追加的 10-18/10-19)。

**§97 附注(04:22)**:同一守护进程同时维护 `data/finalize_STATUS.md`(每 20min
刷新:批次表 + 各 cohort 结算进度 + 待办读数日程 + 草稿状态)与
`data/CONCLUSION_READY.json`(机器就绪标记,供"是否可以谈资金"的判定引用)。
判据 1 的样本量口径校正:以 `criterion1` 单元(instant×cond)为准——10-16 批
冻结 **60 单元**、10-17 批 **43 单元**(此前"93/55~61"是行数口径,已改);
10-16 在 43% 结算子集上的判定前观察:n=20 时已 MARKET BETTER(t=+2.11,非结论)。

## §98 10-16 批判定(3/4):对称盘再胜——中期"门控领先"未兑现,剩仓方差主导

**结果(2026-10-17 14:35 自动链;ACCEPTED 6/6;14:36 阻塞复跑一致)**
- realized(纪元累计口径):sym **$+392.67** / vg **$+102.31** → Δ **+$290.36**,SYMMETRIC WINS
  (较 10-15 报告的 +207.44 继续扩大;本批**增量差** +$82.92)。
- 本批 cohort 事件账本(与累计口径互补):sym merge +$379.61(416 sets)+ settle
  **−$264.48**(134 笔)= **+$115.14**;vg merge +$461.24(477)+ settle **−$416.84**
  (164 笔)= **+$44.40** → 本批对称 **+$70.74**。
- 资本效率(报告 overlap 口径):14.44% vs 6.32% → SYMMETRIC WINS ON CAPITAL。
- 判据 1 池化:n=48,model 0.2098 vs market 0.1205,diff +0.0893,**t=+2.78 → MARKET BETTER**
  (第三次 MARKET BETTER;60 个冻结单元中 48 个参与池化,177/203=87% 结算触发)。
- Brier 0.0627;dead-won@0.02 3/2099,locked-lost 0;12 条灾难行。
- 触发时点:关市(10-16 20:00 CST)后 **18.6h** 出报告——与 10-15 批的 18.9h 几乎一致,
  说明"次日 14:30-15:30 落地"是可复用的运行规律。

**中期信号为何反转(机制,预注册要求记录)**:03:52 在 43% 结算时门控领先 +$174
(§86 附注);终值反转。- 中期 settle 仅覆盖亚/欧部分城市,且亏损高度集中
(seoul/shanghai/KL/singapore);- 终值 merge 两盘接近(+379.61 vs +461.24,差 $81.6),
而 settle 终值 vg 深得多(−264.48 vs −416.84,差 $152.4)→ **A/B 差异由剩仓/结算主导**,
方向要等剩余 57%(尤其美区)结算完才定形;- 预注册写明中期读数不作判定,本次严格执行。
含义:后续批次的**日间中期预览一律只作运维信号,不得用于判读或调参**。

**工程(自动化抓到的真 bug)**:`batch_summary.py` 的判据 1 正则不兼容 criterion1
新输出格式("pooled  n= 48" 等号后有空格)→ 10-16 的池化行会被漏读,若到 4/4 时
仍未修,CONCLUSION-READY 会因"crit1 仅覆盖 2 批"永远判不过。已修复(容错 `n=\s*`、
`t=\s*`)并加回归用例(test_batch_summary 新旧两种格式),41/41 全绿。
这正是 `finalize_watch` 草稿流程的价值:机器先跑一遍解析,人工折叠前看到"判据1 缺失"
的异常信号。

**下一判据**:10-17 批(今晚 20:00 CST 关市,预计 10-18 14:30-15:30 落地)。
若同为对称胜 + 6/6 + 判据 1 MARKET BETTER → §0-A 三条件在两批全部成立 → 4/4 →
CONCLUSION 改 FINAL(模型无市场外优势 + 门控无优势,写定论;实盘只走对称盘路径)。

## §99 C4 首读的诚实结论:现在还测不了(0 个可比单元)+ 城市表 10-16 后刷新

**C4(下)首读(10-17 14:4x)**:运行 `nowcast_gain.py --pages 4` 得到
"settled conditions 4361, 78,496 units"——但检查发现这 78k 全部是**没有对照字段**
的 C4 前旧行(p_grid/lead 均为 None),METAR 对照行(94,282 条)的 cond 全部属于
**尚未结算**的 10-17/10-18 批次。即当前可比集是 **0**,之前的 "0/78496 moved"
是**假阴性**(把没有对照字段的行算进分母)。
- 修复:`build_units(require_cf=True)` 只保留带对照字段的行;空集时明确输出
  "NOT a measured zero"(并写进 summary),不再打印误导性的 0/N。
- 回归:test_nowcast_gain 增补"旧行剔除/空集显式"用例,全绿。
- **真读数时间**:标注始于 10-17 凌晨,第一个带标注且已结算的 cohort 是 10-17
  (10-18 结算后才可评)。C4 的判定(min_p_side 是否按 lead 分档)推迟到 10-18+。
- 机制备忘(§92 已记录):此实现里 mu=预报最大值,run-extreme 很少 binding;
  若 10-18 后仍无 METAR 改动样本,结论就是"该 nowcast 在本框架下无可测增量",
  同样是有价值的否证结果,不硬凑。

**城市 P&L 刷新(10-16 完整结算波后,§89 口径)**:两盘双亏城 **12→16**;
原 12 个排除城中 11 个仍双亏(仅 milan 掉出),新进双亏:**shanghai(−122/−126)、
lucknow(−93/−72)、seoul(−24/−59)、jeddah(−0.5/−29)、guangzhou(−6/−11)**。
两盘双正 Top:tokyo(+264/+201)、tel-aviv(+74/+57)、helsinki(+69/+60)、
hong-kong(+36/+89)、taipei(+65/+54)。**含义**:坏城市集合会随结算波轮换
(shanghai/lucknow 本波最重),nc 变体的固定排除名单**不能直接合并进主盘**;
10-20 读数时按"固定名单 vs 动态最差城"两种口径一起评估,避免事后挑城。
快照:`data/snapshots/city_pnl_2026-10-17_post1016.json`。

## §100 数据完整性审计(10-18 故障窗口)：哪些数据可用、哪些作废、修了什么

**事故时间线(10-18)**
- ~00:43-03:45 CST:磁带停写(03:45 检测 gt.jsonl 陈旧 182min)——代理楔死,
  recorder/sweeper 进程存活但不出数;watchdog 按磁带陈旧自愈于 03:46 重启 sweeper。
- 03:46-03:57 `adjudicate` 每分钟崩溃一次:代码在 queue_replay 返回 `None` 时执行
  `qre[1]['realized']` → TypeError;watchdog 陷入重启循环。
- 03:57 watchdog 到达 `--minutes 1440` 期限退出("watchdog stopped"),无人再拉起
  adjudicate → 直到 08:36 手工修复并重启。
- 23:37-08:18 post_settle 的 10-17 覆盖率冻结在 18/191(9%):不是市场没结算,而是
  代理间歇失败触发 pmlib 熔断,`resolved_winner` 拿不到新结果(本地缓存只保留旧值)。
  直接抽样 15 个"未结算"条件:**13 个 CLOB 已 closed、0 次 fetch 失败**;08:49 tick
  恢复为 **131/191(69%)**。该 9% 读数是**假停滞**,不可引用。

**数据可用性判定**
- 台账:`ledger_audit` = OK(重复组为已知的重复打印,非坏账);`state.realized` 与
  adjudicate 重算一致。
- **10-16 判定(10-17 14:35 生成)不受影响**,其窗口无故障。
- **10-17 批次窗口含 ~3h 停摆**:两臂对称受影响 → realized 绝对水平偏低、A/B 差额
  噪声变大;判据 1(盘前冻结)不受影响。解读时必须带此 caveat,不得只凭本批
  realized 差额下结论。
- **作废快照**:`fill_audit_2026-10-18.json`(expected=0,窗口内含停摆)→ 已用健康
  1h 窗口重跑:`fill_audit_2026-10-18_rerun.json`,8 盘 ratio 0.53-0.75、无 FLAG。
- `queue_survival_2026-10-18.json`:只含完整日 10-14..10-17,未受污染。
- **口径 bug(重要)**:`arms_readout.py` 原用 `queue_check.replay` 只算 fills+merges,
  **漏掉结算亏损**——同一主盘读出 1095 vs state 493。若直接用于 10-20 变体对照,
  C6 排序会失真(如 ct 盘 merge-only +285,实际 realized −31)。已改为
  `state.realized`(merges+settled,裁决口径),merge-only 仅存 `--json` 的
  `merge_realized` 诊断列;重跑快照,7/8 盘与 state 完全一致(ct 差 0.15 为读取瞬间
  的实时更新)。

**修复(已部署)**
1. `adjudicate._qre_realized`:queue_replay 任一臂为 None 时返回 None,不再杀死裁决;
   回归已加。
2. watchdog:改为 `--minutes 100000`(不再 24h 自杀);tick 异常包裹(单次坏 tick
   不再拖垮监督者);`tag_scan_daily` 每日 keepalive 兜底。
3. `tag_scan_daily`:新增磁带健康门(>30min 停写即跳过 print 派生快照),并写
   `data/snapshots/tape_health_<day>.json`;10-18 起生效。
4. 全量回归 41 文件绿(含新增 adjudicate/nowcast 用例)。

**纪律**:10-17 判定落地后,报告 realized 差额将标注"含停摆窗口";核心结论仍以
判据 1(模型 vs 市场,盘前冻结)与 4 批方向一致性为准,不拿受影响窗口的单一
数字凑结论。

**§100 附注:各批窗口的磁带覆盖率(10-18 09:30 实测)**

| 批次 | 窗口 | gt 静默 | books 静默 | books 最大断档 |
|---|---|---|---|---|
| 10-14 | 24.4h | 0min(0%) | **660min(45.1%)** | 338min |
| 10-15 | 18.9h | 0min(0%) | 35min(3.1%) | 23min |
| 10-16 | 18.6h | 0min(0%) | 79min(7.0%) | 18min |
| 10-17 | 13.4h(进行中) | 109min(13.5%) | **532min(66.0%)** | 469min |
| 10-18 | 24h | —(未单独统计) | **19.7%**(186 持仓条件、7191 cond-h) | 1032min |

口径与含义:
- **gt 静默会被 sweeper 重启后的回补掩盖**(回补打印保留原始成交时间,但影子盘
  的报价区间已过期,不会成交)——所以 gt 看起来连续不代表没停摆;真正诚实的
  停摆信号是 **books**(快照只能实时生成,不可回补)。
- 健康窗口的 books 最大断档 ≈18min(recorder 全量快照周期),故 >30min 即故障。
- 10-14 与 10-17 的作价窗口分别有 ~45%/66% 的 books 停摆;两臂同时停摆,
  A/B 方向不受系统性偏置,但 **realized 水平显著低估、差额噪声放大**。
  10-15/10-16 基本干净。
- 该表进入最终结论的"数据质量"段:**任何跨批 realized 幅度比较必须带此 caveat**;
  判据 1(盘前冻结)与验收链不受影响。也再次说明实盘必须用常开 VPS。

## §101 10-17 判定(4/4):对称 realized 再胜 +$201.68;判据1 方向一致但不显著;按预注册追加两批确认

**结果(2026-10-18 14:20 自动;ACCEPTED 6/6;14:23 阻塞复跑一致)**
- 累计水平(报告口径):sym **$+494.95** / vg **$+293.27** → 累计差 **+$201.68**
  (对称仍领先;这是 10-14 以来累计,不是本批结果)。
- **本批 cohort 账本(10-18 14:4x 校正)**:sym merge +416.87 + settle −219.32 =
  **+$197.55**;vg +477.70 −88.46 = **+$389.25** → **VALUE GATE WINS 本批 +$191.70**;
  累计差因此收窄 −$88.68。
- 资本效率(overlap 累计):**18.88% vs 19.77% → VALUE GATE WINS ON CAPITAL(+0.89pp)**。
- 判据 1 池化:**n=36**,model 0.1772 vs market 0.1748,diff **+0.0023**,**t=+0.08
  → MARKET better but insignificant**。分瞬间:10-15 22:12(lead 45.8h) n=4
  model 0.2198 vs market 0.2789(MODEL better,不显著);10-16 21:12(lead 22.8h) n=32
  model 0.1718 vs market 0.1618(MARKET better,不显著)。冻结 43 单元中 36 个参与池化。
- Brier 0.0644;dead-won@0.02 3/1652,locked-lost 0;11 条灾难行。
- 覆盖:155/191(81%)触发;关市后 **18.3h** 出报告(与 10-15 的 18.9h、10-16 的 18.6h 一致)。

**预注册判定(§0-A)**:条件 1(6/6)✓;条件 2 方向一致但不显著 → 按 §0-A1 记
"方向一致(样本小)"、降级措辞(不因 p 值单独加批);条件 3 的资本效率**未满足**
(门控 +0.89pp)→ **触发复核路径:不翻案,追加 10-18/10-19 两批再结。**
**数据质量**:本批窗口 books 停摆 66%(00:40-08:30,469min),影子盘 01:00-08:00
零成交;两臂对称,realized 水平低估、资本效率分母含大量闲置库存,0.89pp 在噪声内。
判据 1 的盘前冻结不受影响。**不做例外**——用两批干净窗口确认(§100 附注)。

**四批合成(截至 10-18)**
- 模型 alpha:判据 1 方向 **4/4 MARKET**(t=+4.77/+2.78/+0.08;10-14 无该表),
  3 次显著、1 次不显著 → "模型无市场外优势"证据稳固但非 4/4 全显著。
- 价值门控:按 **cohort 单批归属**(10-18 19:5x live)3 批对称胜(10-14 +36.90 /
  10-15 +157.96 / 10-16 +116.91,后两批仍 96% 覆盖)、**1 批门控胜(10-17 −176.93)**;
  资本效率 **2/2 分裂**(10-14 VG、10-15/16 SYM、10-17 VG),不提供单向证据。
  **"门控无优势"未被证实**,不能说 4/4;FINAL 还要等 100% 覆盖 + 10-18/10-19。
- 下一步:10-18 批今晚关市(10-19 报告)、10-19 批(10-20 报告);两批 6/6 且
  realized 不翻向、判据 1 方向不翻向 → 写 FINAL(标题改 FINAL,补齐 §3/§5/§6)。

## §102 C4 首个真实读数(10-18):METAR nowcast **有效**——但这是"我们更准",不是"比市场更准"

**样本**:64,516 个(标注快照 × 已结算条件),覆盖 **485 个条件**;lead 0 占 56,091、
lead 1 占 8,187、lead −1 占 238。首个带标注且已结算的 cohort = 10-17。
**正确统计口径**:快照高度自相关(同一条件几十个快照),按**条件**取均值后再做配对 t;
快照级 t=−40 是虚高,不得引用。
- 全样本(485 条件):live Brier **−0.0103** vs pure forecast(t=**−4.47**);
  live **−0.0120** vs grid nowcast(t=**−4.22**);**78%** 条件 live 更优。
- METAR 实际改动 p 的子集(266 条件,10,820 快照):live **−0.0243** vs pure
  (t=**−4.50**);live **−0.0324** vs grid(t=**−4.81**);**79%** 条件更优。
- 机制:同日内 running-extreme 一旦 binding,概率明显修正;grid(再分析)反而
  不如纯预报,METAR 的增量是真实来源。
**判定**:
1. **nowcast 保留**(p 使用 METAR 是对的);`min_p_side` 无需按 lead 改档——
   门控尾部误差已极小(dead-won@0.02 3/1652、locked-lost 0),没有可修的空间。
2. 与"模型无市场外 alpha"(§75/§84/§98/§101)不矛盾:**我们比自己的纯预报更准,
   但市场仍比我们准**。C4 修的是"内部精度",不是"相对市场的 edge"。
3. 数据质量:首读的 "0/78496" 假阴性已修(§99);本次是修复后的首个有效读数。

**§101 附注:累计口径 vs 单批归属(10-18 14:45,重要方法学修正)**
`post_settle` 报告的 "realized / value-gate minus symmetric" 是**纪元累计水平**
(从 10-14 起),其 Δ 的变化 = 本批窗口对累计差的贡献,但**不能把累计 Δ 当作本批
P&L**。单批归属用 `cohort_preview.py`(按条件所属 cohort 汇总 merge+settle):

> 下表是 10-18 14:45 的历史快照;10-18 19:5x 的锚点/覆盖率校正见 §104。

| 批次 | sym cohort P&L | vg cohort P&L | 本批 Δ |
|---|---|---|---|
| 10-14 | +$117.84 | +$75.65 | **+$42.19** |
| 10-15 | −$69.76 | −$227.52 | **+$157.76** |
| 10-16 | +$115.14 | +$44.40 | **+$70.74** |
| 10-17 | +$197.55 | +$389.25 | **−$191.70** |

- 结论:**3 批对称 / 1 批门控**;累计水平 +$201.68 对称是前三批优势的残留。
  10-17 的累计差变化 −$88.68 与 cohort 口径同向(幅度差异来自结算归属时点)。
- 10-17 的机制:merge 两盘接近(vg 略高 +60.83),但 settle 亏损 sym −219.32 vs
  vg −88.46 → 门控本批剩仓更干净(与 §86 附注机制一致,方向可反转)。
- 纪律:此后所有批次结论一律以 **cohort 单批 Δ** 表述;累计水平只作背景。
  这也是 §0-A 条件 3 在 10-17 明确不成立、必须追加 10-18/10-19 的依据。

**§101 附注 2**:cohort 单批 P&L 是**活数**——迟到结算会继续归入该 cohort
(10-16 的 Δbatch 从报告时的 +70.74 变为 10-18 14:45 的 +116.91;10-17 当前
155/191 已结算,仍有 36 个未结算)。因此跨批比较必须**同一读取时点**;最终结论
引用时标注读取时间与已结算比例。`batch_summary.py` 已新增 `Δbatch` 列
(累计与单批并列),防止再混淆。

## §103 10-18 中期刷新(城市/逆向选择):坏城市集合继续漂移——固定排除名单的风险再确认

**城市 P&L(截至 10-18 14:4x,含 10-17 结算波)**:49 城;两盘双亏 **14 城**
(10-17 快照是 16 城,再之前 12 城)。当前双亏最重:shanghai(−184/−173)、
shenzhen(−100/−112)、london(−100/−67)、seoul(−81/−94)、lucknow(−81/−73)、
austin(−31/−75)。nc 固定排除的 12 城中仍有 **7 个**双亏(atlanta/shenzhen/munich/
chongqing/london/KL/karachi),但 **moscow 已转为双正**,ankara/istanbul/milan/seattle
也不再双亏。两盘双正 Top:beijing(+278/+235)、tel-aviv(+256/+169)、tokyo(+245/+165)、
hong-kong、helsinki。**含义**:坏城市高度随结算波轮换,固定名单会漏掉新雷
(shanghai/lucknow/austin)并误伤已恢复城;**10-20 必须按"固定名单 vs 动态最差城"
两种口径评估 nc,不能只看固定名单**。

**逆向选择(成交后 +1h)**:
- sym:mean drift −0.91¢、median +0.15¢、pickoff(<−1¢) 38.0%(n=6814,+10min);
  +1h 口径与 §96 一致量级。最差:busan/shenzhen/KL/jeddah/austin/tokyo/taipei;
  最好:amsterdam/wuhan/hong-kong/sao-paulo/manila。
- vg:mean −0.60¢、median −0.50¢、pickoff 46.7%(n=5703);最差:panama-city(小样本)、
  jeddah/KL/taipei/busan。**门控不消除逆向选择**(与 §96 一致)。
- 注:城市级逆向排名噪声大(单城 n 可小到 7),只作机制参考,不作剔除依据;
  剔除决策仍以 cohort P&L + nc 实盘影子的 10-20 读数为准。

## §104 批次 P&L 口径校正(10-18 19:5x):旧账本锚点、结算覆盖率、未来批次 merge

**触发**:10-18 19:4x 复核 `batch_summary.py` 时发现三处会让回测数字失真的口径问题。
它们不影响判据 1/验收方向,但影响 realized 幅度,必须在 FINAL 前修掉。

1. **旧重开账本混入 10-14**:`cohort_preview.py` 原来直接汇总整个
   `events.jsonl`;10-14 盘在 09:08-10:49 有过多次重开,旧事件仍在文件里。
   按 `state.started` 锚定后,10-14 sym cohort 由 **+$117.84 修正为 +$112.55**
   (vg 不变),本批 Δ 由 **+$42.19 修正为 +$36.90**。`batch_summary.py` 与
   `cohort_preview.py` 已统一锚定,回归 `test_cohort_preview.py` 钉住。
2. **80% 报告值不是终值**:10-16/10-17 报告在 87%/81% 结算时生成;到 10-18
   19:5x 已到 **196/203(96.6%)/184/191(96.3%)**,cohort P&L 随之变化:
   - 10-16:sym **+$28.39** / vg **−$88.52** → Δ **+$116.91**(报告时 +$70.74);
   - 10-17:sym **+$126.30** / vg **+$303.23** → Δ **−$176.93**(报告时 −$191.70)。
   方向均未翻。**FINAL 必须等 100% 结算**;未结算仓单列成本/上下界。
3. **报告 era-cumulative 含未来批次 merge**:10-15 报告写 realized +$361.47,
   但 10-14+10-15 cohort 到 10-18 19:5x 只有 +$112.55−$69.56=**+$42.99**;
   差额来自 10-16/10-17 尚未结算仓已经 merge 的收益。它不是"截至 10-15 的累计",
   不能拿来做跨批累计或单批结论。`batch_summary.py` 主表已改为同一时点
   `symL$/vgL$/ΔL/Δbatch`(只汇总到本行 cohort),报告值仅留 `--json` 审计。

**同一时点 live 快照(10-18 19:5x,`data/snapshots/batch_summary_2026-10-18_live.json`)**:

| 批次 | symL | vgL | ΔL | Δbatch | 覆盖 |
|---|---|---|---|---|---|
| 10-14 | +$112.55 | +$75.65 | +$36.90 | +$36.90 | 136/136 |
| 10-15 | +$42.99 | −$151.88 | +$194.87 | +$157.96 | 186/186 |
| 10-16 | +$71.38 | −$240.39 | +$311.77 | +$116.91 | 196/203 |
| 10-17 | +$197.68 | +$62.84 | +$134.84 | −$176.93 | 184/191 |

**方向结论不变**:4 批中 **3 批对称胜 / 1 批门控胜**;10-17 的 realized 与资本效率
仍是门控胜,判据 1 仍是 MARKET better(t=+0.08,不显著)。但 FINAL 暂缓:
10-16/10-17 未到 100% 覆盖,且 10-18/10-19 两批确认尚未落地。

**附带修复**:`shadow.process_prints` 现在在迟到成交入账时也执行
`max_exposure` 上限;此前 `shadow_c1k` 曾到 $1002/$1000(0.2% 越界),
`test_shadow_gate.py` 已加回归。历史越界保留并标注,不中途改主盘参数。

**成交真实性审计(10-18 20:2x)**:`audit_fills.py` 对主盘当前 run 的
**7,879 笔**影子成交逐笔核对 tape 打印与报价区间:
- **0 笔无 tape 支撑**(每笔都有同 `print_ts` 的 SELL/mint 打印);
- 7,739 笔的报价区间已被 2h 保留窗修剪,只能验证 print,不能验证 interval;
- **0 笔 pair-cap 违规**(yes_avg+no_avg>1 或 merge gain<0)。
`ledger_audit` 同期 real=0/stale=0。结论:影子成交不是凭空造的,但
"报价当时是否真的排在队首"仍需 §91 的队列折减,不能把 raw P&L 当实盘。

**全盘成交审计(10-18 20:4x)**:扩展到所有影子盘后,结果:
| 盘 | fills | violations | pair-cap | 备注 |
|---|---:|---:|---:|---|
| shadow | 7,885 | **0** | **0** | 7,815 笔 interval 已修剪,print 全部可核 |
| shadow_vg | 8,057 | **0** | **0** | 7,910 笔 interval 已修剪 |
| shadow_nc | 3,735 | **0** | **0** | 3,609 笔已修剪 |
| shadow_rs | 1,825 | **0** | **0** | 当前无 interval 留存,全部按 print 核 |
| shadow_ct | 3,407 | **0** | **0** | 3,278 笔已修剪 |
| shadow_e2 | 3,930 | **0** | **0** | 3,848 笔已修剪 |
| shadow_c1k | 1,842 | **0** | **0** | 全部按 print 核 |
| shadow_nw | 460 | **0** | **0** | 66 笔属已掉出 universe 的旧条件,标记 stale 不判坏账 |

**旧 print 重放修正(10-18 21:5x)**:上面的逐笔审计只验证了“每笔成交都有 tape
print 支撑”,没有验证同一 print 是否被重复消费。全量 size-cap 检查发现重启后
`recent_keys` 淘汰导致旧 print 再次成交:主盘 **159 组 / 645.87 股**、vg
**152 组 / 616.18 股**。`repair_replay.py` 按 `(print_ts, cond)` 的 print 总量封顶后
重建账本:主盘 realized **+$576.50 → +$564.29**,vg **+$441.38 → +$437.00**
(当前时点;vg 旧快照 +$439.21 后又新增成交);四批 cohort Δ 为
**+$37.40 / +$146.33 / +$130.51 / −$185.91**,**3:1 方向不变**。修复为
`processed_prints` 持久化(20k 条)+ 2h 旧 print 年龄门 + 启动回填 events;
重启后 8 盘共 22 笔新成交,size-cap 超量 **0**。live state 不中途改写,保留作
运行记录;结论/批次表引用修正重放。回归:`test_repair_replay.py`、
`test_audit_fills.py`、`test_shadow_gate.py`。

工具修正:`fill_audit` 统一用 `print_ts` 统计 booked(否则迟到打印会造成
ratio>1 的假象);`audit_fills` 把 interval 缺失/旧条件映射缺失分别记为
unverifiable/stale,只有**无 tape print** 才判 violation。结论:影子成交
没有凭空造单,配对上限也没有被破坏。

**10-18 关市后磁带审计(20:01)**:186 个持仓条件全部有 books;合计
7,211.7 cond-h,>30min 断档合计 **85,045 cond-min = 19.65%**,最大单条件断档
**1,032min**;已知 00:43-08:30 的 ~469min 停摆仍在窗口内。两臂同时受影响,
因此 10-18 的 A/B 方向可用,但**绝对 realized/资本效率必须带停摆 caveat**,
不能当作干净窗口与 10-15/10-16 直接比幅度。工具:`scripts/tape_coverage.py`
(+test);快照:`data/snapshots/tape_coverage_2026-10-18_held.json`。

**10-19 断网前基线(20:23)**:25 个持仓条件、541.2 cond-h,books 静默
**27.46%**,最大断档 **469.4min**——10-19 市场在 10-18 凌晨停摆期间已有交易,
所以它**在新增 4h 断网之前就不是干净窗口**。若 20:xx-24:xx 再断,10-19 只能
作方向/机制参考,不能宣称"干净确认批";若 10-18/19 结果接近 3:3,应追加
10-20/21 的干净批次再上实盘。快照:
`data/snapshots/tape_coverage_2026-10-19_prebaseline.json`。

**10-19 关市前复核(22:27)**:28 个持仓条件、638.6 cond-h,books 静默
**26.84%**,最大断档仍为 469.4min;20:23 之后没有新增 4h 断网。10-19 仍带
凌晨停摆污染,但污染幅度没有继续扩大。快照:
`data/snapshots/tape_coverage_2026-10-19_preclose_2226.json`。

**香港未结算条件(22:2x)**:10-16/10-17 剩余各 7 个条件全部是 Hong Kong
温度市场。CLOB 显示 `closed=false / active=true / accepting_orders=true`,
Gamma 描述写明:若 HKO 数据在观察日后第 7 天 23:59 ET 前仍未发布,市场按
最低档兜底结算。对应 10-16 批次约 10-24、10-17 批次约 10-25(CST)。因此
当前 96%/97% 覆盖不是漏结算,而是合约等待期;方向已由 2^7 枚举钉死,
100% 只影响精确幅度。

**10-18 持仓结构预览(20:35,tape/model mark,非结算)**:sym 158 个开放条件、
vg 177 个。两盘最大 mark 亏损高度重叠:hong-kong(sym −$76/vg −$78)、
tel-aviv(−$85/−$65)、shenzhen(−$59/−$57)、jeddah(−$57/−$53)、
seoul/chongqing/guangzhou 也在负端。sym 的 merge 领先只有 +$5,而 vg 多持
19 个条件(含 moscow/wellington 的负 mark)→ **结算后方向可能翻**;这正是
10-18 必须等 post_settle、不能拿关市前 merge 预览当结论的原因。

**10-18 差异归因(20:36)**:逐条件拆开后,两盘共享 149 个条件,sym-only 9 个、
vg-only 28 个。vg-only 的 mark 亏损都很小(最大 shenzhen −$4.21),**不足以解释**
两盘差异;真正的大头在共享条件上的仓位差:wellington(vg−sym **−$40.7**)、
moscow(**−$22.3**)、warsaw(**−$19.8**)、seoul(**−$17.8**)、wuhan(−$11.0)、
chengdu(−$9.9)。含义:10-18 的 A/B 若翻向,机制是**同一批市场的库存/剩仓
规模不同**,不是门控选到了不同的市场。这与 §86/§101"剩仓/结算方差主导"一致。

**10-16/10-17 未结算条件的稳健性边界(22:3x,修正账本)**:两批各剩 7 个
未结算条件;对每个条件枚举 yes/no 两种结果(2^7=128 种组合),用
`scripts/cohort_bounds.py` 在 print-size-capped 重放仓位上计算 Δbatch:
- 10-16:当前 Δbatch **+$130.51**,未结算贡献 **[−$38.72, +$8.45]** →
  总区间 **[+$91.79, +$138.96]**,**对称胜在所有结果下都成立**。
- 10-17:当前 Δbatch **−$185.91**,未结算贡献 **[−$56.27, +$35.39]** →
  总区间 **[−$242.17, −$150.52]**,**门控胜在所有结果下都成立**。
含义:96% 覆盖下**方向已稳健**,100% 结算只影响精确幅度,不会改变 10-16/17 的
胜负方向。这是 §0-A3 要求 100% 冻结的有力补充,但不替代精确终值。

## 105. 监督链停摆修复(2026-10-18 22:30-23:30)

**现象**:22:30 后 `books.jsonl` 停写 58min,天气影子盘日志停在 22:31,但进程
仍显示存活;watchdog 直到 22:57 才报 stale。根因不是单点,而是几条串行慢路径叠加:

1. recorder 的 `/books` 快照对 1077 个 bucket 串行发 18 个 chunk;代理慢时每
   chunk 可等 30s,一轮 >20min。
2. `pmlib._via_smartsearch()` 的兜底子进程没有 timeout,可能无限挂住。
3. recorder 启动时 `universe(force=True)` 先拉 gamma 慢页,首个快照被推迟。
4. 非天气 trades 每轮 40 个市场、每个最多 30s,排在 books 前面。
5. 影子盘 `settle()` 每轮最多串行查 40 个未结算市场,每个 30s,导致报价循环
   20-30min 不写 heartbeat。
6. recorder 一度变成 zombie,watchdog 的 `ps args` 身份检查仍把它当活进程。

**修复**:

- watchdog:zombie/`<defunct>` 识别 + `SIGTERM` 后 3s 升级 `SIGKILL`;新进程
  300s 启动宽限,避免刚重启就被旧 tape 检查误杀(`test_watchdog.py`)。
- pmlib:smart-search 兜底加 timeout(`test_pmlib_fetch.py`)。
- scan/recorder:book 快照加 30s 总预算、10s 单请求、4 并发、chunk 轮换;
  recorder 启动直接用磁盘 universe;trades/extra-trades 各加 10s 预算并轮换市场
  (`test_scan_budget.py`)。
- shadow:settle 加 8s 总预算 + 8s 单请求,保证每 90s 报价循环能返回
  (离线 settle 回归仍通过)。

**结果(23:30)**:一轮 books 写入 **791** 个 bucket(此前 60),天气影子盘
恢复报价(主盘 8 / vg 31 / nc 12 / ct 15 / e2 15);23:12 后新成交 0 超量、
0 缺 tape 依据。10-18/10-19 的这 58min 缺口仍计入污染率,最终结论继续按
10-20/21 干净批次确认。

## 106. 10-19 批次判定(2026-10-21 17:49 自动,100% 终版)

- 验收:**ACCEPTED 6/6**,178/178 resolved。
- 判据 1 池化:n=32,model 0.1560 vs market 0.1497,diff +0.0063,
  t=+0.19 → MARKET better(不显著);按 §A1 记"方向一致(样本小)"。
- 本批 cohort 修正账本(print-size-capped):sym **−$446.27** /
  vg **−$468.77** → **SYMMETRIC WINS +$22.50**。报告 adjudicate 的
  sym −$395.79 / vg −$224.38 是 era-cumulative,不是本批归属。
- 资本效率(era 累计辅助):−14.30% vs −12.54% → VALUE GATE;不参与裁决。
- Brier 0.0643;dead-won@0.02 1/259,locked-lost 0。
- 数据质量:held-only books 静默 **15.71%**,最大断档 **511.9min**;
  仍带 §A4 caveat。
- 六批合计:对称 4(10-14/15/16/19)/ 门控 2(10-17/18);按 §A2 ①
  初判"门控无稳定优势",等 10-20/21 干净批次确认。

## 106. 监督链单例锁修复(2026-10-19 00:04)

**现象**:`tag_scan_daily` 的每日 `watchdog_keepalive` 在已有 watchdog 时
仍报告 re-armed,随后出现多个 `watchdog.py --minutes 100000` 与多个
`tag_scan_daily` 实例;每个新 watchdog 又拉起 scan_tags,形成递归派生。

**根因**:keepalive 用 `pgrep -f scripts/watchdog.py` 作为唯一判据,现场出现
假阴性;而 watchdog 自身没有单例互斥,于是新实例可以和旧实例并存。多个
watchdog 的 duplicate 逻辑又反复重启 `tag_scan_daily`,使问题自放大。

**修复**:
- `watchdog.py` 启动时持有 `.watchdog.lock` 的 `flock(LOCK_EX|LOCK_NB)`;
  第二个实例直接打印 `watchdog already running` 并退出。
- `tag_scan_daily.watchdog_keepalive()` 改为检查同一把锁,不再依赖 pgrep。
- 修复每日 `tape_health_*.json` 写入缺少 `json` 导入导致的 `NameError`,
  并抽出可回归测试的 `write_tape_health()`。
- 修复 `status.py` 把 `pgrep -fl` 自身命令误计为 recorder 的假重复
  (面板曾显示 recorder x2);进程列表只保留含 `scripts/` 的真实命令行。
- `.watchdog.lock` 加入 `.gitignore`。

**验证(00:04-00:06 CST)**:
- 全量回归 **46/46 PASS**;
- 手动再启动一个 watchdog 得到 `watchdog already running; exiting`;
- 现场收敛为 1 个 watchdog、1 个 tag_scan_daily,无递归新实例;
- `status.py` 进程计数恢复为 recorder x1、sweeper x1、shadow x8;
- 每日链完整跑完,`tape_health_2026-10-19.json` 正常落盘。

## 107. 奖励尺寸变体与审计口径修复(2026-10-19 00:21)

**现象**:`arms_readout` 报告 `shadow_rs` 有 4/7 个开放条件低于
`rewardsMinSize`;其中一部分是已不在活跃奖励池的普通市场,另一部分确由
固定奖励尺寸模式下的配对补全造成。

**根因**:
- `quote_engine` 的配对补全把报价压到持仓量,即使 `size_map` 已指定
  `rewardsMinSize`,因此会把 100 股报价缩成 5 股。
- `arms_readout` 的 size 检查只看了 meta 是否存在,没有过滤
  `active=False/daily=0` 或超出 `--reward-size-max` 的市场,产生假阳性。

**修复**:
- 固定奖励尺寸模式下禁用配对补全;未被门控允许的腿宁可不挂,也不生成
  低于奖励门槛的报价。普通对称盘行为不变。
- `check_reward_size()` 只统计活跃、日奖励 >0、且 `rew_min` 在
  `[5, max_rew]` 范围内的池;新增回归用例。
- 重启 `shadow_rs` 与 `shadow_c1k` 加载最新代码。`shadow_c1k` 的历史
  0.2% 越界随结算/重启回落到 **$988.15/$1000**,当前 8 盘 integrity
  全部 **OK**。

**验证**:`test_shadow_gate.py`、`test_arms_readout.py` 及全量回归均通过;
`arms_readout` 当前显示 rs 2 个开放条件、c1k 0 个开放条件,全部 OK。

## 108. VPS systemd 使用 venv(2026-10-19 02:15)

**问题**:两个 systemd 单元原先直接调用 `/usr/bin/python3`,但部署依赖
(`polymarket-client`、`eth-account`)应装在项目 venv 中;Ubuntu 24.04 的
系统 Python 受 PEP 668 管理,直接依赖系统 site-packages 会部署失败。

**修复**:watchdog/live 单元统一改为
`/opt/poly_weather/.venv/bin/python3`;`deploy/README.md` 增加
`python3 -m venv .venv`、`pip install -r requirements.txt`、venv 预检和
journalctl 排障步骤;新增只读 `deploy/preflight.sh`(venv/依赖/env 权限/
磁盘/CLOB/ALLOW_LIVE/账户)和 `test_deploy_config.py` 静态回归。
同时修正 `tag_scan_daily` 的 macOS `caffeinate` 调用:Linux VPS 直接跳过,
不再每天打印无害的 keepalive 失败日志。
另外明确直连语义:代码在 `PM_PROXY` 未设置时默认走本机 SOCKS5,所以 VPS
直连必须显式写 `PM_PROXY=` 空值,不能删除变量;preflight 已按此区分
"empty (direct)" 与 "unset (default local proxy)"。
实际演练还发现依赖探测模块名应为 `polymarket`(官方包名是
`polymarket-client`),已修正并用临时 venv/0600 env 跑通完整 preflight。
preflight 也改为以 `polyweather` 用户运行,env 文件归该用户所有,
避免 root 运行 `live.py --check` 生成 root-owned 缓存文件。
部署顺序也已修正:先创建 `polyweather` 用户和 `/opt/poly_weather`,再
clone/rsync 并 `chown`,最后建 venv;避免文档按顺序执行时因目录不存在或
root-owned 文件失败。

## 109. reward-size 变体只报价活跃奖励池(2026-10-19 03:18)

**现象**:`shadow_rs` 在两次 `size_map` 刷新之间出现 2/12 个活跃奖励池
报价低于 `rewardsMinSize`。

**根因**:奖励池名单每小时刷新;新出现的奖励市场在刷新前不在
`CFG['size_map']`,于是按普通默认尺寸报价。不是配对补全,而是名单漂移窗口。

**修复**:`--reward-size` 同时启用 `reward_size_only`,只报价当前
`size_map` 中的市场;名单外市场跳过,等下一次刷新后再进入。新增
`test_shadow_gate` 用例。重启后 `shadow_rs` 当前 11 个活跃奖励 interval,
低于门槛 **0 个**,8 盘 integrity 全 OK。

## 110. 10-18 批次判定(2026-10-19 13:46 自动链):门控连续第二批胜;判据 1 方向首次翻转(不显著)

**报告**:`data/post_settle_2026-10-18.txt`(13:40 生成,13:46 `.done`);
`verdict_check --cohort 2026-10-18T12:00:00Z` → **ACCEPTED 6/6**。

**本批 cohort 账本(修正账本;CLOB 侧 151/186=81% 覆盖,暂定)**:
- sym:merge +$376.75 + settle −$448.05 = **−$71.30**
- vg:merge +$371.74 + settle −$206.38 = **+$165.36**
- → **VALUE GATE WINS 本批 +$236.66**(资本效率 9.44% vs 18.41%,门控 +8.97pp)

**判据 1(盘前冻结,同刻配对 Brier)**:报告时点 pooled n=40,
model 0.1272 vs market 0.1357, diff −0.0086, t=−0.37(MODEL better,不显著)。
**结算增长后复算(15:3x,n=57)**:model 0.1729 vs market 0.1503,
diff **+0.0226, t=+0.94 → MARKET better(不显著)**——**方向在 40→57 之间
翻回**,说明报告时点的"MODEL better"是小样本噪声,不构成方向翻转证据。
按 §A2 降级触发(翻转且 |t|≥2)两次都没达到;100% 结算后终算。

**口径陷阱(再次确认)**:报告 adjudicate 行的
"value-gate minus symmetric: $-24.95 → SYMMETRIC WINS" 是**纪元累计**
(sym −$174.24 vs vg −$199.19,含 10-19/20 未结算 merge);本批归属以
Δbatch 为准(门控胜 +$236.66)。与 10-17 的"累计 ≠ 本批"是同一条纪律。

**机制**:merge 两盘几乎相同(+376.75 vs +371.74),差异全部来自 settle:
sym −$448.05 vs vg −$206.38。sym 的结算亏损集中在 amsterdam −$103.9
(单城,vg 未持有该批条件)、shenzhen −$37.0、moscow −$36.1、chongqing
−$35.0、paris −$33.5、istanbul −$32.3;vg 最差 wellington −$46.9、
chongqing −$36.2、chengdu −$32.9。即本批方向由**剩仓分布**决定,
与 §86/§101 记录的"库存/剩仓规模主导"机制一致。

**数据质量**:本批 books 静默 19.61%(held-only,186/186 有 books,
最大断档 1032min);按 §A4/A5,10-20/21 干净批次无条件执行。

**结算追赶后的复核(14:29)**:修复影子盘结算滞后(§111/§112)后,state 侧覆盖
从 28/186 追到 **182/186(98%)**,Δbatch 由报告时点的 −$236.66 收敛为
**−$189.85**(sym −$439.73 / vg −$384.73)。剩余 4 个条件枚举
(`cohort_bounds.py`)区间 **[−$213.67, −$167.68] → 门控胜在所有结果下成立**。
方向稳健,数值等 100% 结算后冻结。

**下一步**:10-19 报告(预计 10-20 午后)是 §A2 分支决定点:
- 10-19 门控胜 → 六批 3:3 → 写"门控可能有优势",实盘前追加批次或双轨;
- 10-19 对称胜 → 六批对称胜 4 批 → 写"门控无稳定优势"。
FINAL 仍需:六批 100% 结算 + 10-20/21 干净批次同向 + FINAL-GATE 通过。

## 111. 影子盘结算走永久缓存(2026-10-19 14:10)

**现象**:10-18 批次在 CLOB 侧已判定 151/186(81%,报告节点 1),但影子盘
state 侧只结算了 52/159(sym)/50/179(vg);`batch_summary` 覆盖列显示 28/186,
`cohort_bounds` 因此报"unresolved 158、方向可翻"——与报告口径严重脱节。

**根因**:`shadow.settle()` 绕过 `pmlib` 的永久结算缓存
(`data/settled_cache.json`),对每个 due 条件重新联网抓取(8s 超时、8s 预算、
每 40 周期一轮、每轮上限 40 个)。而 post_settle 等消费者早已把答案写进缓存,
desk 却不知道,于是同一批条件被反复抓取,吞吐被网络预算卡死。

**修复**:
- `pmlib` 新增 `resolved_cache()`(只读快照)、`cached_winner()`(只查缓存、
  绝不联网)、`remember_resolution()`(把外部发现的确定结果写回共享缓存;
  closed-but-unresolved 的 both-false 永不写)。
- `shadow.settle()` 每轮读一次缓存快照,命中即结算;未命中才联网,抓到确定
  结果后 `remember_resolution()` 回写,其他消费者直接受益。
- 回归:`test_settle.py` 新增 `test_settle_uses_permanent_cache`(缓存命中必须
  零网络调用);`test_settle_rehearsal.py` 改为封闭缓存(合成 winners 不与真实
  缓存混用)。全量 **47/47 PASS**。

**验证(14:10)**:8 盘重启加载新代码;主盘 10-18 结算数一轮内 **52 → 90**
(+38),vg 待其下一 settle 轮(每 40 周期)。state 侧覆盖将逐步追平 CLOB 侧,
`batch_summary`/`cohort_bounds` 的 FINAL 口径不再被 desk 结算滞后拖累。

## 112. finalize_watch 分支口径修复 + 结算缓存排空(2026-10-19 14:33)

**问题 A(finalize 分支选错)**:10-18 自动草稿按报告 adjudicate 行的
"SYMMETRIC WINS"(纪元累计:sym −$174.24 vs vg −$199.19)选了"对称胜"分支,
但本批归属 Δbatch 是**门控胜 −$189.85**。这正是 §101/§110 反复记录的
"累计 ≠ 本批"陷阱,只是这次踩在自动工具里。

**修复 A**:`choose_branch()` 优先使用 state-anchored 的
`batch_summary.cohort_batch_pnl(cohort)`(本批归属),报告累计数只作背景行;
`compose_draft()` 同时打印两者并标注"分支以此为准"。回归
`test_finalize_watch.py` 新增"batch delta 优先于累计 verdict"用例。

**问题 B(结算缓存排空)**:§111 的缓存修复后,desk 仍受"每 40 周期一轮、
每轮 40 个"的抓取预算限制;缓存命中本不需要网络,却同样被限额。主盘在
14:09 一轮只 +38。

**修复 B**:`settle()` 拆成两段——**每轮**先零成本排空缓存命中(不设上限),
联网抓取仍保持每 40 周期、每轮 40 个 + 8s 预算(缓存未命中才联网,抓到后
`remember_resolution()` 回写共享缓存)。新增 `fetch=False` 参数与三个回归
用例(缓存命中零网络、60 命中一次排空、fetch=False 不触网)。

**验证(14:29)**:主盘 10-18 **158/158 全结算**;vg 追到 173/177(剩 4 个
CLOB 仍未 closed,外部等待)。`cohort_bounds` 复核:剩余 4 个条件枚举区间
**[−$213.67, −$167.68] → 门控胜在所有结果下成立**。全量回归 **47/47 PASS**。

## 113. Δbatch 统一到修正账本口径(2026-10-19 14:5x)

**问题**:CONCLUSION §1 的纪律写明"Δbatch 已改用按 print 上限重放的修正账本;
单批只认它",但 `batch_summary.cohort_batch_pnl()` 实际仍读 live
`events.jsonl`(含 10-18 发现的重放重复成交)。两个工具给出不同数字:
`batch_summary` 10-18 Δbatch = −$189.85,`cohort_bounds`(修正账本) = −$179.94。
FINAL-GATE 的 3:3 / 4:2 机械判定正是用 Δbatch,口径不统一会在写 FINAL 时
直接改变结论。

**修复**:`cohort_batch_pnl()` 改为 `repair_replay.replay()`(print-size-capped)
计算本批归属,与 `cohort_bounds` 完全同源;支持 `arms`/`prints`/`ends` 注入
以便离线回归。`test_batch_summary.py` 新增合成用例:同一 print 被重复成交两次
时,只有按 print 上限的份额计入。

**验证**:五批修正账本 Δbatch = **+$37.40 / +$146.33 / +$130.51 / −$185.91 /
−$179.93**(与 CONCLUSION §1 表逐行一致);10-18 由 −$189.85 校正为 −$179.93,
方向不变(门控胜)。全量回归 **47/47 PASS**。

## 114. C4 nowcast 全量复读 + 队列存活滚动读数(2026-10-19 14:47)

**C4(METAR nowcast 增量)**:`nowcast_gain.py --pages 2` 全量复读
- lead 0-1h:n=203,353,live Brier **0.0728** vs pure forecast **0.0782**
  (diff −0.0054,t=−55.0);vs grid nowcast 0.0795(diff −0.0068,t=−54.9)。
- lead 2+:无差异(0.0860 全同),符合"nowcast 只在临近窗口起作用"的机制。
- 结论不变:**nowcast 保留**(内部精度提升显著);"市场更准"的判据 1 结论
  不受影响(那是模型 vs 市场,不是模型 vs 模型)。

**队列存活滚动(10-14 起)**:
| 日期 | sym fills | sym B_占比 | sym B_存活 | vg fills | vg B_占比 | vg B_存活 |
|---|---|---|---|---|---|---|
| 10-14 | 1267 | 44.4% | 0.24 | 1166 | 45.4% | 0.23 |
| 10-15 | 1127 | 49.4% | 0.19 | 1123 | 49.8% | 0.21 |
| 10-16 | 1790 | 54.5% | 0.22 | 1996 | 53.6% | 0.22 |
| 10-17 | 1945 | 55.1% | 0.26 | 2035 | 54.3% | 0.25 |
| 10-18 | 1836 | 55.4% | 0.24 | 1901 | 54.3% | 0.25 |
| 10-19(进行中) | 653 | 50.8% | 0.24 | 364 | 47.0% | 0.25 |

era 口径 realized raw $1549.93 / strict $709.88 / calibrated $908.51(sym);
vg raw $1632.94 / strict $675.86 / calibrated $902.36。B_ 占比稳定在 50-55%,
存活 0.24 未见恶化——§91 的折减纪律(规划用 strict 下界)继续有效。

## 115. 已知口径限制:资本效率仍读 live 账本(2026-10-19 15:0x,不改动)

`capital_efficiency.py`(以及报告里的 `capital view` 行)与 §113 修复前的
`batch_summary` 一样,直接读 `events.jsonl` 的 live 账本,因此理论上含 10-18
发现的重放重复成交(主盘 159 组 / 645.87 股)。

**为何不改**:①资本效率在 §0-A2 里是**辅助指标**,"不单独否决";②它是
时间加权口径(realized / 平均库存成本),重复成交同时抬高分子(realized)与
分母(库存成本),影响部分抵消;③10-18 的差距是 9.44% vs 18.41%(+8.97pp),
远超账本口径误差量级,方向不会翻;④报告已冻结(6/6 验收),中途改口径会
破坏"同一读取时点比较"的纪律。

**记录在案**:写 FINAL 时资本效率沿用报告值并标注该限制;若 FINAL 的 100%
重跑(§PLAN 步骤)后两臂资本效率接近(<1pp),再用修正账本重算一次作为敏感性
检查。realized/Δbatch 以 §113 的修正账本为准,不受此限制。

## 116. post_settle 重跑原子化(2026-10-19 15:1x)

**问题**:`run_pipeline()` 直接以 `open(out_path, 'w')` 打开报告文件,即重跑
(`--force`)会**先截断上一版报告**;若链条中途某步失败,旧报告就永久丢失。
FINAL 的 100% 重跑正是这种"决定性重跑",丢报告不可接受。

**修复**:改为写 `out_path + '.tmp'`,全链成功后 `os.replace()` 原子替换;
失败时保留旧报告并把半成品留在 `.tmp` 供排查(日志打印提示)。新增回归
用例:失败的 `--force` 重跑后旧报告内容不变。

**验证**:`test_post_settle.py` 全绿(含新用例);全量回归 **47/47 PASS**。

## 117. 预注册指纹清单补录 10-16 两个文件(2026-10-19 15:2x)

**现象**:`shasum -a 256 -c data/prereg/SHA256SUMS.txt` 报 10-16 的两个
预注册文件"未列出"——文件在盘上,但清单里没有条目(清单机制 10-18 21:12
才随 `prereg_watch.fingerprint()` 建立,10-16 冻结时还不存在)。

**补录与可信性**:用 `fingerprint()` 补录两行(append-only,已有行不动):
- `prereg_2026-10-16_data_shadow.json` sha256 `5243341f…`
- `prereg_2026-10-16_data_shadow_vg.json` sha256 `0028cabef…`

事后补录本身不构成"冻结时指纹",但可信性由两条独立证据支撑:①文件 mtime
为 **10-16 21:12**(冻结时刻,早于清单机制);②两个文件自 `cbcf1f6`
(10-18 21:07)入库以来 `git diff` 为空,git 历史即哈希链。清单现 12 行
全部 `OK`。

**纪律**:今后每个新冻结日由 `prereg_watch` 自动追加;若再发现缺失,同样用
git 历史 + mtime 双重佐证后补录,并在本节记录。

## 118. 判据 1 随结算增长的复算读数(2026-10-19 15:3x)

报告时点的判据 1 只覆盖当时已结算的单元;随结算增长复算(仍用盘前冻结行,
不是新信息集),三个批次的读数如下:

| 批次 | 报告时点 | 复算(15:3x) | 方向 |
|---|---|---|---|
| 10-16 | n=48, t=+2.78, MARKET BETTER | **n=56, model 0.2198 vs market 0.1362, t=+2.99** | MARKET BETTER(更显著) |
| 10-17 | n=36, t=+0.08, MARKET better(不显著) | **n=42, model 0.2165 vs market 0.1684, t=+1.38** | MARKET better(方向一致,仍不显著) |
| 10-18 | n=40, t=−0.37, MODEL better | **n=57, model 0.1729 vs market 0.1503, t=+0.94** | MARKET better(方向翻回) |

**关键教训**:10-18 报告时点的"MODEL better"(t=−0.37)在 n=40→57 之间翻回
MARKET better——小样本下方向不稳定,**报告时点的判据 1 不能当方向证据**,
必须等 100% 结算终算(§A3 的纪律再次被验证)。10-16 反而随样本增大显著性
提高,10-17 方向稳定。

**当前方向汇总(复算口径)**:5 批全部 MARKET better(10-16 显著,其余不显著),
无"模型更好"证据。

## 119. 守护日志轮转(2026-10-19 15:4x)

**问题**:所有守护进程的 stdout 直接 append 到 `logs_*.txt`,**没有任何轮转**。
`logs_sweeper.txt` 一周内长到 **730MB**(sweeper 每轮打印逐市场进度);
VPS 目标规格只有 100GB SSD,长期运行会撑爆磁盘。`tag_scan_daily` 的
disk_check 只监控 `data/` 与总剩余,不会阻止单个日志文件无限增长。

**修复**:`watchdog.rotate_log()`(copytruncate 语义)——守护进程以 append
模式持有 fd,rename-only 轮转会让新文件在下次重启前一直为空;正确做法是
把 `.N-1` 移位到 `.N`、把当前文件复制为 `.1`、再**原地截断**(写者继续
追加到同一 inode)。阈值 64MB,保留 2 份。watchdog 每轮 tick 后调用
`rotate_logs()`(纯 stat,开销可忽略)。新增回归用例(未超阈值不动、
超阈值轮转、二次轮转移位、文件缺失 no-op)。

**现场处理**:手动跑一次 `rotate_logs()`,730MB 的 sweeper 日志归档为
`.1` 并截断;验证 sweeper 继续正常写入(下一轮进度行已出现)。
全量回归 **47/47 PASS**。

## 120. final_gate/conclusion_ready 自富化(2026-10-19 15:5x)

**问题**:`load_batches()` 只解析报告文本,`batch_delta` 与 `coverage_pct`
是在 `main()` 的打印循环里才补上的。任何直接调用
`final_gate(load_batches())` / `conclusion_ready(load_batches())` 的路径
都会看到 `None`,前者静默返回 "batches N/6"——FINAL 判定的核心函数给出
误导性原因。当前只有 `main()` 调用,但这是写 FINAL 时最容易踩的坑。

**修复**:新增 `enrich_rows(rows)`,两个 gate 入口先自行富化(Δbatch 用
§113 的 print-size-capped 修正账本,覆盖用 live state);无任何事件的行
保持 `None` 以回退到报告 verdict(legacy 批次语义不变)。
另修 `cohort_batch_pnl` 的缓存污染:仅在默认 arms/prints/ends 下复用
模块级缓存,自定义参数(测试注入)每次重算。

**验证**:新增真实行为测试(6 个未富化行 → `final_gate` 自行算出 3:3);
真实数据下 `final_gate(load_batches())` 正确输出
"batches 5/6" 且五行 Δbatch/覆盖齐全。全量回归 **47/47 PASS**。

## 121. 实盘代码级双重锁(2026-10-19 16:0x)

**问题**:`GO_LIVE.md` 声称实盘受 `/etc/poly-weather/ALLOW_LIVE` 保护,但该
检查只在 systemd 单元的 `ConditionPathExists` 里;**手动执行
`python3 scripts/live.py --probe-order --live --confirm-live` 可完全绕过**,
直接签名发单。

**修复**:`live.py` 新增 `live_unlocked()` / `require_live_unlocked()`,
在任何 `--live --confirm-live` 路径(probe-order、loop、merge/redeem)之前
强制检查:标记文件存在,或 `POLY_ALLOW_LIVE=1`。默认锁定,拒绝时 exit 2,
不创建 client、不签名、不发单。systemd 的 Condition 保留(第二道锁)。

**验证**:真实 CLI `--probe-order --live --confirm-live` 输出
"REFUSED: real orders are locked" 且 exit 2;`--check` 等只读路径不受影响;
新增离线回归(marker/env 四种组合)。GO_LIVE 文档补充解锁步骤与警告。
全量回归 **47/47 PASS**。

## 122. reward size_map 刷新窗口复现与修复(2026-10-19 16:2x)

**现象**:16:15 的 `arms_readout` 报 `shadow_rs` **2/17 报价低于
rewardsMinSize**——§109 的"只报价活跃奖励池"修复后本不该出现。

**根因**:奖励池的 `rewardsMinSize` 会**盘中变化**(实测 Milan 20C 从 20 涨到
100),而 `size_map` 只在 `cycle % 40 == 1` 时重建(约 60 分钟)。刷新窗口内
旧报价(按旧门槛 size=20)仍挂在盘上,新元数据一到就被审计标为低于门槛。
这是**元数据漂移窗口**,不是报价逻辑错误。

**修复**:刷新周期收紧到 `cycle % 10 == 1`(约 15 分钟);`build_size_map`
本身耗时约 2.7s(遍历 raw cache),15 分钟一次可忽略。新增回归:断言刷新
周期 ≤10 周期,防止以后被调回慢周期。

**验证**:重启 `shadow_rs`(pid 70686)后,开放 interval 的 below-min 从
2/17 降到 **0/15**,`arms_readout` 两次复查均 `OK`。全量回归 **47/47 PASS**。

## 123. books 抓取分块饥饿修复(2026-10-19 18:4x)

**现象**:10-19 批次 held-only 覆盖审计显示**单个条件最大断档 511.9 分钟**
(Madrid 12C,10-18 22:30 → 10-19 07:02),而全局 books 磁带同期无缺口——
说明不是磁带停摆,而是该条件所在的抓取分块被长期跳过。

**根因**:`scan.books()` 在带预算(budget)时**随机打乱分块**。预算 30s、
universe ~1500 token、BATCH 分块下每轮只能覆盖一部分;随机顺序没有公平性
保证,慢分块可以连续多轮排在预算耗尽之后(实测 512 分钟)。

**修复**:新增 `stale_first={token: last_seen_ts}`,带预算时按"块内最陈旧
token"升序排序——每轮先抓最久未覆盖的块,任何 token 的覆盖间隔都有上界。
recorder 持久化 `state['book_seen']`(每 token 最后成功时间,自动裁剪到
当前 universe),并在每次 `snap_books` 传入。

**验证**:重启 recorder 后,Madrid 12C 从 512 分钟无覆盖恢复到 **1.3 分钟前**;
最近 5 分钟内有 books 的 distinct 条件 **952 个**。新增回归(预算只够一块时,
最陈旧 token 所在块必须第一个被请求)。全量回归 **47/47 PASS**。

**影响**:10-18/19 的既有断档记录不变(已发生的污染照旧计入),但 10-20/21
干净批次及之后所有窗口的覆盖公平性有了机制保证。

## 124. 10-19 关市前快照(2026-10-19 19:5x)

- **持仓**:177 个条件两盘合计(sym 145 / vg 163 开放,含共享)。
- **books 覆盖**:177/177 有 books;静默 **15.73%**(最大断档 511.9min,即 §123
  修复前 Madrid 12C 的饥饿窗口;修复后新缺口应有上界)。
- **关市前 merge 预览(非判定)**:sym **+$305.47** / vg **+$272.43** →
  对称暂领先 **+$33.04**;settle 尚未开始,按 10-17/10-18 的先例,
  结算亏损分布可能翻转方向,**不能当结论**。
- 快照:`data/snapshots/tape_coverage_2026-10-19_preclose.json`。
- 报告预计 10-20 午后自动落地(80% 阈值);这是 §A2 分支决定点
  (门控胜 → 六批 3:3;对称胜 → 对称 4 批)。

## 125. 10-19 预注册冻结(2026-10-19 21:13)

- `prereg_2026-10-19_data_shadow.json`:**206 行**;`..._vg.json`:**251 行**;
  均在 12:00Z 关市**之后**冻结,但行覆盖 10-19/20/21 三个 cohort,
  评分时按 §77.1 排除已关市行(10-19 行只作留档)。
- 指纹:`31022f26…` / `a8669d12…`,已追加进 `SHA256SUMS.txt`,
  全清单 `shasum -c` **OK**。
- 冻结内容(部分):10-19 n=164、10-20 n=63、10-21 n=9
  (cost/model/market/clob 四列齐全)。
- 意义:10-20/21 干净批次的判据 1 样本已就位;10-19 的判据 1
  仍以 10-18 冻结的 50 行为准(关市前)。

## 126. 10-18 覆盖推进与 FINAL 期限(2026-10-19 22:2x)

- 10-18 state 侧覆盖 **184/186(98.9%)**,剩余 2 个均为 Hong Kong 最低温
  24/25°C;Δbatch 收敛为 **−$184.27**,枚举区间
  **[−$209.86, −$183.89] → 门控胜在所有结果下成立**。
- 10-16/17 覆盖保持 196/203、184/191(剩余全是香港)。
- 香港市场规则原文核实:观察日后第 7 天 23:59 ET 无数据则按最低档结算。
  CST 期限:10-16 → 10-24 中午、10-17 → 10-25 中午、**10-18 → 10-26 中午**。
- 因此 FINAL 的 100% 覆盖最早 **10-26 午后**;10-20/21 干净批次(预计
  10-22/23 结算)先行完成,不冲突。
- 新增 `scripts/final_audit.py`(11 项只读硬检查),当前正确报
  NOT READY(批次数 5/8、覆盖未满、§A2 待 10-19)。

## 127. 预注册守望 24h 到期自动接力验证(2026-10-19 23:59)

`prereg_watch` 以 `--minutes 1440` 运行,10-18 23:58 启动的实例在
**10-19 23:59:15 到期退出**,watchdog 在同一 tick 内拉起新实例
(pid 77609),日志 `[10-19 23:59:15] restarted prereg pid 77609`。
新实例窗口覆盖到 10-20 23:59,今晚 21:12 的 10-20 冻结无忧。

这是对 §106 单例锁 + keepalive 链路的又一次现场验证:supervisor 自身
到期不会造成预注册断档。

## 128. reward size_map 改为每轮刷新(2026-10-20 01:00)

**复现**:§122 把刷新周期从 40 收紧到 10 周期(~15min)后,10-20 00:55 再次出现
`shadow_rs` **4/40 低于 rewardsMinSize**。查因:新 gamma 载荷在 **00:51** 把
Singapore 33C / Wuhan 17C 的 `rewardsMinSize` 更新为 100,而 size_map 上次刷新
在 00:36——仍是元数据漂移窗口。

**修复**:奖励臂改为**每轮刷新** size_map(`load_reward_meta` 实测 2.75s,
周期 90s,约 3% 开销);日志仍每 10 轮打印一次避免刷屏。回归改为断言
"刷新是无条件的"(不再允许任何 modulo 条件)。

**验证**:重启 `shadow_rs`(pid 90706)后开放 interval **0/18 违规**,
周期耗时 2-3s。全量回归 **48/48 PASS**。

**说明**:这是研究变体盘的奖励门槛保真;主盘/门控盘的 4g A/B 不受影响。

## 129. 10-19 结算波开始落地(2026-10-20 01:15)

关市后结算推进:
- 00:09:35 → 22/178(12%)
- 00:43:28 → 40/178(22%)
- 01:15:53 → **51/178(29%)**

速率约 5.5%/小时;若保持,80% 阈值约在 **10:30-11:00 CST** 到达
(早于原先按 10-18 节奏估计的 14:00)。届时 `post_settle` 自动生成
`data/post_settle_2026-10-19.txt`,这是 §A2 的分支决定点。

## 130. 10-19 中期预览:门控暂时反超(2026-10-20 01:5x,30% 覆盖,非结论)

`cohort_preview --cohort 2026-10-19T12:00:00Z`(53/178=30%):
- sym:merge +$319.98 + settle −$242.93 = **+$77.05**
- vg:merge +$283.05 + settle −$161.30 = **+$121.75**
- Δbatch ≈ **−$44.70 → 门控暂领先**

与关市前 merge-only 预览(sym +$305.47 vs vg +$272.43,sym 领先 +$33)
方向相反——settle 亏损再次主导,与 10-17/10-18 的机制一致。
**这是中期观察,不作判定**:仅 30% 覆盖,美国市场(观测日 12:00-13:00 CST
结束)尚未进入结算。若最终保持门控胜,六批为 **3:3**,按 §A2 ② 写
"门控可能有优势";若翻回对称胜,则对称 4 批,按 §A2 ① 写"门控无稳定优势"。

## 131. books 抓取饥饿二次修复(2026-10-20 05:4x)

**发现**:10-20 干净批次出现 Jeddah 38C(10-19 20:00 → 10-20 00:27)
**267 分钟**无 books;另有 5 个持仓条件 stale 3.7-6.3 小时,而全局磁带一直
健康(每轮 850-930 buckets)。§123 的 stale_first 修复没有覆盖两个漏洞:

1. **失败 chunk 永久霸占队首**:`stale_first` 只记录"最后成功时间",失败
   chunk 的时间戳永不更新,下一轮仍是最旧、仍被优先重试;预算只够 3 个
   chunk 时,它可能连续多轮占掉一个名额。
2. **不可报价条件永久霸占队首**:`snap_books` 只在四边(yes/no bid/ask)
   齐全时才更新 `book_seen`;一侧无 bid 的市场(10-20 有 7 个持仓条件属于
   此类)永远保持最旧,持续抢占预算。

**修复**:
- `scan.books(..., touch_stale=True)`:每个 chunk 请求后即更新时间戳,
  失败 chunk 下一轮自然排到未尝试 chunk 之后;
- `recorder.snap_books`:只要两腿 book 成功返回就更新 `book_seen`,
  即使某侧无 bid/ask(不可报价但仍然"已覆盖")。

**回归**:`test_scan_budget.py` 新增两个用例(失败 chunk 轮转、
单边盘口仍标记 seen);全量 **48/48 PASS**。两轮修复分别重启 recorder
(pid 54496 → 57495)。

**修复后现场验证(05:4x)**:
- Jeddah 38C 恢复,最后写入 1.6 分钟前;
- 并发探测 10-20 全部 118 个持仓条件:**111 个四边齐全、7 个单边无 bid、
  0 个 fetch 失败、0 个可报价条件 stale >30min**;
- 覆盖快照:`data/snapshots/tape_coverage_2026-10-20_0512_pre_fix.json`
  (修复前,静默 3.38%、最大断档 267.2min)与
  `..._0545_post_fix.json`(修复后,历史断档保留、机制已封堵)。

**口径说明**:267 分钟的既有断档无法回填,10-20 的 books 静默率仍带
caveat;但修复后所有可报价持仓条件都在 30 分钟内被覆盖,后续窗口不再
产生同类饥饿。

**09:5x 复核(修复后 4 小时)**:10-20 持仓条件增至 156 个,并发探测结果:
**140 个四边齐全、12 个单边(一侧无 bid)、4 个临时 fetch 失败、0 个可报价
条件 stale >30min**。`tape_coverage` 报出的 1062.7min 最大断档是 Singapore
29C——该市场 yes 侧无 bid、no bid 0.999,早已单边锁定,不可报价;其余
one-sided 条件同理。结论:§123+§131 修复后,所有**可报价**持仓条件都在
30 分钟内被覆盖;覆盖率工具对单边市场的静默计入了分母,读 FINAL 数据质量
时需按"可报价"口径解释。


## 132. 前五批 100% 结算复核；10-19 继续等外部结算(2026-10-20 15:5x)

**前五批覆盖已到 100%**。10-20 15:5x 用 `post_settle.cohort_status` 现场核对：
10-16 **203/203**、10-17 **191/191**、10-18 **186/186**；`cohort_bounds`
对这三批的 unresolved 均为 **0**。旧 `finalize_STATUS.md` 仍停在 10-19 21:15，
其中的 196/203、184/191、184/186 是历史快照，不能当当前覆盖。

**重算五批修正账本(`batch_summary.py`，同一读取时点)**：

| cohort | sym cohort | vg cohort | Δbatch | 方向 |
|---|---:|---:|---:|---|
| 10-14 | +$113.05 | +$75.65 | +$37.40 | 对称 |
| 10-15 | −$83.19 | −$229.52 | +$146.33 | 对称 |
| 10-16 | −$43.26 | −$162.28 | +$119.02 | 对称 |
| 10-17 | +$179.27 | +$361.16 | −$181.89 | 门控 |
| 10-18 | −$629.83 | −$445.94 | −$183.89 | 门控 |

方向和旧快照一致：**对称 3 批 / 门控 2 批**。10-16 从旧 `+$130.51` 收敛到
`+$119.02`，10-17 从 `−$185.91` 收敛到 `−$181.89`，10-18 从 `−$179.93`
收敛到 `−$183.89`；只是精确幅度变化，没有翻转。

**10-19 仍在等外部结算**：16:00 tick 为 **121/178(68%)**，仍需 22 个条件到
80% 触发线；修正账本暂为 `Δbatch +$20.50`(对称微领先)，剩余 57 个条件，
`cohort_bounds` 区间 `[−$525.18, +$447.24]`，方向仍可翻转。抽样 12 个未结算
条件(跨 12 城市)CLOB 全部返回 **OPEN**，不是本地管线卡住；`post_settle`
PID 43436 正常存活，下一次自动检查 16:30 左右。10-20/10-21 cohort 尚未到
结算时点，日志中的 0 是预期值。

**审计状态**：`verdict_preflight` 为 **READY**(监督/台账/磁带/预注册/CLOB/
磁盘均 ok)；`final_audit` 仍为 **NOT READY**，仅因批次数 5/8 与 verdict rule
未满足，coverage 检查已通过。**仍不能进入 FINAL，更不能上真实资金。**

## 133. 100% 终版报告验收修复；前五批终算(2026-10-20 17:0x)

**触发**:对 10-16 执行 FINAL 手册中的 `post_settle --force` 后，报告显示
`acceptance: NOT ACCEPTED (1 failing node(s))`，节点 4 报
`A/B verdict line missing`；但报告内嵌的 in-chain 自检却仍显示 6/6。两个现象
同时出现，说明验收链自身有两处缺陷。

**根因 1(检查器)**:`adjudicate.py` 在 value-gate 领先时输出带正号的金额
`$+97.93`，`verdict_check.check_adjudicate` 的正则只接受 `-?[\d.]+`，因此
合法行被判缺失。旧批次的该行恰好为负数，所以长期未暴露。

**根因 2(自检路径)**:`post_settle.run_pipeline` 原子写入 `out_path.tmp`，但
in-chain 自检把旧的 `out_path` 作为 `--report` 传入。自检因此读上一版报告，
可能显示旧的 6/6；真正落盘后的阻塞验收才会暴露错误。这是**假绿**，比单纯的
正则 bug 更危险。

**修复与验证**:
- `verdict_check` 接受 `[+-]?` 金额；新增正号 A/B 行回归。
- in-chain 自检改读 `tmp_path`；新增路径回归，断言自检不能读旧报告。
- 两个新测试先红后绿；全量回归 **48/48 PASS**。
- 10-16 重跑后 **ACCEPTED 6/6**，`.done.json` 为 203/203。

**前五批终版报告**:
- 10-16: sym −$43.26 / vg −$162.28 → **Δbatch +$119.02(对称)**；
  criterion 1 final n=60, model 0.2156 vs market 0.1283, t=+3.25。
- 10-17: sym +$179.27 / vg +$361.16 → **Δbatch −$181.89(门控)**；
  criterion 1 final n=43, model 0.2126 vs market 0.1644, t=+1.42(不显著)。
- 10-18: sym −$629.83 / vg −$445.94 → **Δbatch −$183.89(门控)**；
  criterion 1 final n=59, model 0.1688 vs market 0.1461, t=+0.98(不显著)。
- 10-16/17/18 三份 100% 终版报告均已 `--force` 重跑并通过 **6/6**。

**口径修正**:10-18 不再是“方向不稳定(40→57 翻转)”。100% 终算 n=59 为
**MARKET better(不显著)**；10-17 同向但不显著。按 §A1 记为“方向一致
(样本小)”，不因 p 值追加批次。10-16 仍显著 MARKET better。

**legacy 例外**:10-14 的旧 prereg 文件没有 pre-close `model_expected` 列，
旧报告也没有 `gate_scorecard` 段，因此它无法满足当前 6/6 节点。该批保留旧
报告，不伪造验收；`final_audit` 只对 10-14 做显式 legacy 豁免，其他任何批次
缺 6/6 都会 FAIL。`final_audit` 摘要已改为“all N modern 6/6; legacy exempt:
2026-10-14”，并新增回归。

**10-19 进度**:17:02 tick 为 **124/178(70%)**，距 80% 触发线还差 19 个条件；
Atlanta 已关闭市场已补入永久缓存并由 vg 结算，其余抽样仍为 OPEN。当前仍不
能写 FINAL。

## 134. 10-20 预注册冻结与干净批次覆盖率(2026-10-20 21:2x)

**10-20 预注册已自动冻结**:`prereg_watch` 于 **21:14:22** 写入两臂文件并更新
`SHA256SUMS.txt`:
- `prereg_2026-10-20_data_shadow.json`(231 行;cohort 163 行,model/market 各 163)
- `prereg_2026-10-20_data_shadow_vg.json`(252 行;cohort 183 行,model/market 各 183)
- `shasum -a 256 -c data/prereg/SHA256SUMS.txt` → 全部 **OK**。

**10-20 磁带覆盖(held-only,21:0x)**:
- **195/195 个持仓条件有 books**;
- 静默 **3.42%**(17,906.5 cond-min / 8,727.0 cond-h);
- 最大断档 **1062.7min**,仍是 Singapore 29C 这个 yes 侧无 bid 的单边锁定市场,
  按 §131 的“可报价口径”不计入可报价覆盖缺口。
- 对比 10-19 held-only:静默 **15.71%**、最大断档 511.9min——10-19 确实比
  10-20 脏,§A4/A5 把 10-19 当污染批、10-20 当干净批的口径有数据支撑。

**10-19 结算仍等外部 oracle**:21:14 tick 为 **136/178(76%)**;21:2x 全量探测
剩余 **42 个条件,CLOB 全部 `OPEN`**(0 closed,0 fetch fail)。分布:
paris 6 / madrid 6 / london 5 / cape-town 4 / amsterdam 4 / warsaw 4 /
toronto 3 / sao-paulo 3 / milan 3 / munich 3 / mexico-city 1。**不是本地管线
卡住**,不能人工猜结果;继续等下一 tick。

**当前仍不能写 FINAL**:10-19 未到 80% 触发线;10-20/21 尚未结算;8 批终版
报告与 `final_audit` 都未齐。

## 135. C5b 队列保真与 C4 nowcast 全量复读(2026-10-20 21:5x)

**C5b 队列存活(`queue_survival.py`,截至 10-20)**:
- 主盘 B_ 占比:10-14 44.4% → 10-15 49.4% → 10-16 54.5% → 10-17 55.1%
  → 10-18 55.4% → 10-19 49.2% → **10-20 58.6%**;B_ 存活均值稳定在
  **0.24** 附近。
- 主盘 realized raw **$2103.32**,strict(drop B_) **$900.11**,calibrated
  **$1186.59**;vg raw **$2277.69**,strict **$924.36**,calibrated **$1246.42**。
- 结论:影子 realized 的“乐观折扣”没有消失,B_ 占比还在上升。规划与实盘预期
  **必须用 strict 下界**,不能用 raw/calibrated 当承诺。

**C4 METAR nowcast 全量复读(`nowcast_gain.py`)**:
- ledger 873,298 行,其中 751,905 行带 C4 反事实;可结算条件 **4,370**,
  单元 **393,512**(首读仅 485 条件)。
- lead 0-1h(n=368,568):live(METAR) Brier **0.0768** vs grid nowcast
  0.0825 vs pure forecast **0.0806**;paired diff live-vs-pure **−0.0037**,
  **t=−52.65**;live-vs-grid **−0.0057,t=−68.12**。
- lead 2h+(n=24,944):三者均为 0.0904,无差异(符合“实况只影响临近窗口”)。
- 31,279/393,512 快照中 METAR 实际改变了 p。结论:**nowcast 的内部精度增益
  在大样本上确认**,但不改变“市场比模型更准”的判据 1 结论。

## 136. 10-19 剩余市场为何停在 136/178(2026-10-20 22:1x)

10-19 从 20:13 起一直停在 **136/178(76%)**。22:0x 全量探测剩余 42 个条件:
**42/42 在 CLOB 仍为 `OPEN`,0 closed、0 fetch fail**。抽查
`highest-temperature-in-paris-on-october-19-2026-15c` 的 CLOB 元数据:
- `closed=False`,`active=True`,`accepting_orders=True`,`archived=False`;
- `end_date_iso=2026-10-19T00:00:00Z`(注意是观察日**开始**,不是结束);
- 规则:按 NOAA 在 Paris-Le Bourget 站当日 “Temp” 列最高读数,落在对应档位结算。

即 Polymarket 天气市场**不会在 endDate 自动关闭**,而是等 oracle/UMA 提案后
才 `closed=True` 并给出 winner。所以 10-19 卡在 76% 是**外部 oracle 时点**,
不是 post_settle/recorder 的故障;不能人工猜结果,也不能提前触发判定。
处理:继续按 1800s tick 轮询;每次轮询顺带探测剩余条件,若出现 `CLOSED`
立即 `remember_resolution()` 写入永久缓存,影子盘下一轮即可结算。

**覆盖影响**:10-19 的 80% 报告时点会晚于原估的“10-20 午后”;10-20/21 的
判定与 FINAL 时间线相应后移。这不改变预注册规则,只是等待外部状态。

## 137. FINAL 机械裁决限定为预注册 8 批(2026-10-20 23:1x)

**隐患**:`post_settle` 自动发现已把 **10-22**(当时 1 个持仓条件)纳入监视。
`batch_summary.final_gate` 原先把 `rows[6:]` 一律当“干净批次”。一旦 10-22 也
生成 `.done`,它会被误当成第 3 个 clean batch:若方向与 10-20/21 不同,机械规则
会输出“干净批次自身方向不一致(冲突)”,从而污染 §A2 结论。

**修复**:
- 新增固定名单 `DESIGNATED_COHORTS = 10-14..10-21`(6 主批 + 2 干净批)。
- `final_gate` 对 ISO cohort 先按名单筛选:缺任一批 → 明确报
  `batches N/8 (missing [...])`;名单外的 cohort(如 10-22)**不参与裁决**。
- 合成/非 ISO 名称的单元测试仍走原 positional 逻辑,不影响既有测试。
- 新增回归:8 批 + 一个方向相反的 10-22 → 仍输出 10-20/21“同向”;
  缺 10-21 → 报 8 批缺失。

**验证**:`test_batch_summary.py` 先红后绿;全量回归 **48/48 PASS**;
`final_audit` 的 verdict 行现在正确显示
`batches 5/8 (missing ['2026-10-19','2026-10-20','2026-10-21'])`。

## 138. 天气市场结算截止规则与 FINAL 时间线(2026-10-20 23:2x)

抽查 10-19 巴黎 15C 市场的完整 CLOB `description`,规则原文关键句:

> “This market will resolve once the first data point for the following date
> has been published on the resolution source, or by **11:59 PM ET on the day
> following the observation date**, whichever comes first.”

另有兜底:若次日 23:59 ET 仍无 NOAA 数据 → 改用 Weather Underground 日观测表;
仍无数据 → 按最低档结算。另有“源数据明显错误时最多保留 7 天等更正”的条款,
但那是异常路径,不是常规结算路径。

**换算到 CST(ET+13h,夏令时)**:
- 观察日 10-19 → 最迟 **10-21 11:59 CST**(约中午)关闭;
- 观察日 10-20 → 最迟 **10-22 11:59 CST**;
- 观察日 10-21 → 最迟 **10-23 11:59 CST**。

**对 FINAL 的含义**:
- 10-19 的 80% 触发与报告,合理预期在 **10-21 上午**前完成(可能更早);
- 10-20 报告在 **10-22 午后**,10-21 报告在 **10-23 午后**;
- 因此 8 批全部 100% 的合理最早时点是 **10-23 午后**;
  若遇异常更正路径,则可能顺延,但不需要等到 10-26(HK 兜底只影响
  10-16/17/18,而它们已在 10-20 达到 100%)。
- 结论:FINAL 时间线可收敛到 **10-23 前后**,不需要无限期等待。

## 139. 资本效率是 era 累计口径，终版重算后方向翻转(2026-10-20 23:2x)

**发现**:用 100% 终版报告重跑 `finalize_watch --force` 后,10-16/17/18 的
adjudicate “capital view (overlap window, from 10-14 11:04)” 分别为:
- 10-16: **−15.58% vs −18.65% → SYMMETRIC WINS ON CAPITAL**
- 10-17: **−15.50% vs −18.48% → SYMMETRIC WINS ON CAPITAL**
- 10-18: **−15.50% vs −18.48% → SYMMETRIC WINS ON CAPITAL**

而旧报告时点(更短重叠窗口)曾是 10-17 **18.88% vs 19.77%(VG +0.89pp)**、
10-18 **9.44% vs 18.41%(VG +8.97pp)**。同一指标随 era 延长**方向翻转**,
说明它是**窗口伪影**,不能当批次级证据。

**影响**:
- §0-A 条件 3 的资本腿在 10-17 由“门控胜”变为“对称胜”;但 realized 腿仍是
  门控胜(−$181.89),**条件 3 依然不成立**,复核路径不变。
- 10-18 的 §A2 判定以 **Δbatch(门控 −$183.89)** 为主,资本为辅助,结论不变。
- 六批 3:2 的格局不受影响。

**文档修正**:CONCLUSION §1 表的资本列改为终版报告口径并加 `*` 脚注(era 累计、
不可跨行比较);§2 的 10-17/10-18 资本条目同步改为对称胜并注明旧值是短窗口
时点值。**判定依据统一为 Δbatch,资本只作辅助。**

## 140. adjudicate 的“no settled positions yet”误报修复(2026-10-20 23:3x)

**现象**:10-16 的 100% 终版报告里仍打印
`(no settled positions yet -- markets close at 12:00Z; re-run after)`,
但同一段已显示 “settled past runs $-2536.25 (858 events)”。人工折叠时极易误读。

**根因**:该提示的条件是 `r0['n_settled'] + r1['n_settled'] == 0`,而
`n_settled` 只统计**本次运行新结算**的仓位。FINAL 的 100% 重跑时所有仓位早已
在历史轮次结算为零,`n_settled` 必然为 0,于是提示被误触发。

**修复**:
- `arm_report` 增加 `n_settle_events=len(settles)`(历史 settle 事件数);
- 新增 `_no_settlement_notice(r0,r1)`:只有两臂 **既无本次新结算、也无任何历史
  settle 事件**时才返回 True;
- `main` 改用该 helper。
- 新增回归:历史 858/944 事件但新结算 0 → 不打印;真正全空 → 打印;
  有本次新结算 → 不打印。

**验证**:`test_adjudicate.py` 先红后绿;全量回归 **48/48 PASS**;
真实账本两臂 settle 事件为 **865 / 958**,因此新逻辑下该提示不会出现。

## 141. 10-19 剩余市场 14 个处于 UMA 争议(2026-10-21 01:3x)

01:00 tick 时 10-19 仍 **136/178(76%)**;同一时刻 10-20 已开始结算(4/195)。
为解释差异,用 gamma API 逐个查 10-19 剩余 42 个条件的
`umaResolutionStatus`:

| 状态 | 数量 | 说明 |
|---|---:|---|
| `None`(open) | 26 | 尚未提案/待 oracle 处理 |
| `disputed` | **14** | 已提案但被争议,进入 UMA DVM 流程 |
| fetch fail | 2 | 临时网络失败 |

disputed 城市分布:paris 6、warsaw 4、milan 3、sao-paulo 1。
抽查巴黎 15C:gamma `closed=False, active=True, acceptingOrders=True,
umaResolutionStatus='disputed'`;CLOB 同样 `closed=False`。

**含义**:
- 10-19 的 **80% 触发**(143/178,还差 7 个)**仍可能今天发生**——只要 26 个
  `None` 市场里有 7 个先结算;
- 但 **100% 覆盖**取决于 14 个 disputed 市场的 UMA/DVM 结果,可能顺延数天,
  不能保证 10-21 中午完成;
- 这是**外部争议流程**,不是本地故障,也不能人工猜结果。继续按 tick 轮询,
  每次顺带探测 `CLOSED` 并写永久缓存。
- FINAL 时间线因此从“10-23 午后”改为“**10-23 之后,取决于 UMA 争议**”;
  不设假的硬期限。

## 142. 10-19 已过规则截止时点仍未结算(2026-10-21 12:0x)

市场规则写明“观察日次日 11:59 PM ET(10-21 11:59 CST)或首个次日数据点,
先到者结算”。**12:06 CST 已过该时点**,但 10-19 仍为 **136/178(76%)**;
剩余 42 个在 gamma/CLOB 侧:
- `umaResolutionStatus=None`(未提案) **25**
- `umaResolutionStatus='disputed'` **14**
- 临时 fetch fail **3**
- CLOB `closed=True` **0 / 42** —— 全部仍 OPEN。

这说明 Polymarket 的实际结算流程**没有在规则文本的次日截止时点完成**;
14 个争议市场需要 UMA DVM,25 个未提案市场也没有自动兜底关闭。80% 触发线
(143/178)**尚未达到**,按预注册不能人工猜结果或提前判定。

**状态判定**:本地工程侧已无可推进项(回归 48/48、10-15..10-18 均 6/6、
实盘双锁复验通过);FINAL 的唯一阻塞是 **Polymarket/UMA 外部结算**。
watchers(`post_settle`/`finalize_watch`/`prereg`/watchdog)继续运行,
一旦 `.done` 落地会自动生成报告与草稿。

## 143. 10-19 不结算的真实机制：逐档位 UMA 提案 + 争议(2026-10-21 13:0x)

用户质疑“为什么只是等”。这次查到根因，不是本地故障，而是 **Polymarket 的
逐档位 UMA 提案/争议机制**：

**机制**
- 每个城市-日期事件是 neg-risk 事件,但**每个温度档位有独立的 UMA 请求**
  (`questionID` 每档不同,`negRiskRequestID` 为事件级)。
- resolver 对每档提议 YES(1e18)或 NO(0),liveness 只有 **900 秒**
  (`customLiveness=900`,`umaBond=250`)。
- 任何一方 dispute 后,该档进入 UMA DVM(代币投票),**可能数天**。
- 我们抽到的状态历史:`umaResolutionStatuses =
  ["proposed","proposed","disputed","disputed"]` —— 已经历两轮提案+争议。

**现场证据:resolver 提案 vs ASOS 实际最高温**

| 事件 | ASOS 实际 | resolver 提议 YES | 争议档位 |
|---|---|---|---|
| Paris high | **13.0°C** | 13°C(正确) | 7/11 |
| Warsaw | **9.0°C** | **10°C(错误)** | 11/11 |
| Milan | 20.0°C | 20°C(正确) | 7/11 |
| Sao Paulo | 22.0°C | 22°C(正确) | 7/11 |
| Paris low | 3.0°C | 3°C(正确) | 10/11 |

数据源:Iowa State ASOS(LFPB/EPWA/LIMC/SBGR)当日 tmpf 换算 °C;
提案值来自 Polymarket 页面内嵌的 `/api/market/resolutionData`。

**结论**
1. **Warsaw 是错误提案**:实际 9°C,resolver 却提 10°C YES,所以 11 个档位全被争议。
2. 其他城市提案与 ASOS 一致,但仍被争议——说明**落败档位持有者有经济动机去
   dispute**(拖延/赌 DVM 改判),争议本身不等于提案错误。
3. 未争议的档位正常 resolved;争议档位保持 OPEN,所以出现“部分结算”。
4. 何时结束取决于 UMA DVM,不由我们控制;人工猜结果违反预注册。

**我们的暴露(仅情景估计,非判定)**:按城市内所有持仓重算,

| 情景 | sym | vg | Δ(sym-vg) |
|---|---:|---:|---:|
| Paris high 13°C(提议=实际) | −$13.10 | +$4.44 | **−$17.55** |
| Warsaw 9°C(实际) | **+$92.61** | **+$95.67** | −$3.06 |
| Warsaw 10°C(错误提议) | −$24.53 | −$40.93 | +$16.41 |
| Milan 20°C | −$22.93 | −$11.77 | −$11.16 |
| Sao Paulo 22°C | +$0.68 | −$0.04 | +$0.72 |
| Paris low 3°C | −$1.21 | −$1.32 | +$0.11 |

**要点**:Warsaw 是绝对 P&L 的最大摆幅(正确 9°C 时两臂各 +$93/+$96;错误
10°C 时各 −$25/−$41);Paris 是**方向差**的最大摆幅(Δ −$17.55)。这些只是
ASOS 情景,不是结算结果,继续等 `.done`。

## 144. 10-19 剩余 7 档的实时诊断 + 两个"纯等"缺陷修复(2026-10-21 14:2x)

### 剩余档位与真实摆幅(14:19 CST)

- 覆盖 **171/178 (96%)**;corrected Δbatch **+15.83**。
- 未结算 7 档贡献 **[−20.49, +8.25]**,总区间 **[−4.66, +24.08]** →
  **方向仍可翻**,不能提前写 §A2 分支。
- 按最后成交价隐含概率加权,期望终值 **+21.25**(情景估计,非判定)。
- 7 档中:**3 档已 dispute 后重新 proposed**(Paris low 2/3、Sao Paulo 22),
  **4 档 Gamma 尚未索引到 UMA 提案**(Toronto 18/20/21、Mexico City 24)。
- 尾部风险:Mexico City 24°C YES(p=0.003)单独 **−$9.02**;
  Paris low 2°C YES(p=0.244)**−$4.89**。这就是还要等最后 7 档的量化理由。

诊断工具:

```
python3 scripts/dispute_watch.py --cohort 2026-10-19T12:00:00Z
```

### 缺陷 1:并发写同一 .tmp

手动 `--force` 与常驻 watcher 同时跑同一 cohort:两者共用
`data/post_settle_<tag>.txt.tmp`,一个 `os.replace()` 消费另一个的文件后,
另一个 fd 继续写已发布的 inode,报告尾部出现重复 equity 段。
修复:`fcntl.flock(out_path + '.lock')`,第二个 writer 立即返回 `['busy']`,
不执行任何 pipeline 步骤;锁保持到 `os.replace()` 完成。

### 缺陷 2:100% 永不自动冻结

`.done` 在 80% 触发时就写;watcher 见到 `.done` 直接 `continue`,所以即使
之后到 100% 也不会重跑,终值冻结只能靠人半夜手动 `--force`。
修复:`.done.json` 增 `final` 标志;`final=false` 且覆盖 100% 时自动重跑一次
并冻结;legacy marker(无 `final`)不重跑历史批次,避免 restart 后逐个重放
10-14..10-18。

### 验证

- 10-19 报告重跑:1 个 header / 1 个 `end of report` / 1 个 equity verdict;
  `verdict_check` **ACCEPTED 6/6**。
- 全量 `scripts/test_*.py`(49 个测试脚本)通过,含并发锁与 100% 自动冻结用例。

## 145. 10-19 剩余 7 档的事件级真相(2026-10-21 14:2x)

逐事件抓 Gamma 全量档位后,7 个未结算不是 7 个独立争议:

| 事件 | 事件内状态 | 我们持有的未结算档 | 机制 |
|---|---|---|---|
| Toronto high | 13°C/14°C `disputed`;其余 9 档 `hist=[]` | 18/20/21 | 事件被底部两档的 DVM 卡住 |
| Paris low | 7 档 `resolved`;2/3°C `proposed`(dispute 后重提) | 2/3 | 只剩这两档,过 liveness 应结算 |
| Sao Paulo high | 16°C `disputed`;22°C `proposed`;其余 `resolved` | 22 | 22 被 16°C 的 DVM 卡住 |
| Mexico City high | **11 档全部 `hist=[]`** | 24 | resolver 尚未对任何档提案 |

ASOS 核对(5-min tmpf 换算 °C):

- Toronto CYYZ 10-19 最高 **21.0°C**(19:00 UTC)→ 21°C 档 YES;
  市场定价 0.9805,一致。
- Mexico City MMMX 10-19 最高 **23.0°C**(21:40 UTC)→ 24°C 档 NO;
  市场定价 NO 0.9975,一致。

所以不是“数据不明”,而是 **resolver 的提案队列 + 事件级锁**:同一 neg-risk
事件里只要有一档进了 DVM,其余档可能全部保持 OPEN;Mexico City 则是整个
事件还没开始提案。这两种都不由我们控制,也不应靠猜结果绕过预注册。

**旁证**:Toronto 被争议的是 13°C/14°C 两个底部档(价格仅 0.001),而规则里
有“NOAA 数据缺失则按最低档”的兜底条款——落败档持有者有动机 dispute 底部
档,把事件拖进 DVM 赌兜底解释。这是情景假设,不是已证实的动机。

**14:28 CST 复核**:Sao Paulo 16°C 的状态历史已变成
`proposed, proposed, disputed, disputed, proposed, proposed, disputed, disputed`
——**DVM 裁决后的重新提案又被 dispute 了一次**,事件重新进 DVM。Paris low
2/3°C 仍是 `proposed`(历史 6 项),说明重提后还在 liveness/索引阶段。
这解释了为什么“已经 dispute 过一轮”仍可能再拖数天:争议可以重复发起。

## 146. 到期市场离开 universe 导致仓位永不 settle(2026-10-21 14:37)

**现象**:`data/shadow` 与 `data/shadow_e2` 各有一笔 Toronto 21°C
(`0x4872f787…`)活仓缺少 `end` 字段。cohort replay 仍能按 tape 历史把它算进
bounds,但 `shadow.settle()` 永远跳过它,所以 live book 永远不会兑现。

**根因链**:

1. `save_state()` 丢弃所有 `_` 前缀字段,包括 `_end`;
2. 每轮 `st['_end'] = tok.get('_end', {})` 又被当前 universe 覆盖;
3. recorder.universe() 在 endDate 后立即删除市场,晚到的 print 建仓时
   `_end` 已没有该 condition,`pos['end']` 永远为空;
4. `settle()` 只认 `pos['end']` 或当前 universe,于是永远 continue。

**修复**:

- `save_state()` 持久化 `_end`;
- `merge_ends()` 做 sticky merge,旧条目不再被覆盖;
- `historical_ends(conds)` 从 `universe.json` / `universe_hist.jsonl` 流式回填
  缺失 id(367MB 历史文件只扫一次、找到即停,实测 0.7s);
- `settle()` 改用 `st['_end']` 而不是易失的 `tok['_end']`;
- 重启 `shadow` / `shadow_vg` / `shadow_e2` 后,三臂的 Toronto 21 都已回填
  `end=2026-10-19T12:00:00Z`。

**影响**:cohort bounds 一直用 tape replay,该仓已在 `−0.72/+0.86` 的
Toronto 21 行里,所以已发布的 Δbatch 没有被污染;但 live state/equity 会漏掉
兑现,属于必须修的真实缺陷。全量 49 个测试脚本通过。

**事件互斥收紧(离线诊断,14:45)**:把同一 neg-risk 事件的档位视为互斥
(只能一个 YES,或未持有档获胜),未结算贡献从 `[−20.49,+8.25]` 收紧到
`[−18.91,+8.25]`,总区间 **`[−3.08,+24.08]`**;仍含负值,所以机械上仍不能
宣布方向。翻转需要 Toronto 18 YES、Paris low 2 YES、Sao Paulo 22 NO、
Mexico City 24 YES 四个尾部同时发生;按最后成交价独立估算约 `3e-9`,但
概率估计不是预注册判定,只作风险说明。

## 147. 10-19 方向已机械锁死为对称胜(2026-10-21 15:0x)

Paris low 2°C/3°C 已结算:**2°C = NO,3°C = YES**。10-19 当前:

- 覆盖 **173/178**,Δbatch **+15.93**;
- 剩余 5 档(Toronto 18/20/21、Sao Paulo 22、Mexico City 24)贡献区间
  **`[−15.59, +8.14]`**;
- 总区间 **`[+0.34, +24.08]` → SYMMETRIC WINS IN ALL OUTCOMES`**。

因此主六批的机械比分已锁定为 **对称 4 批(10-14/15/16/19):门控 2 批
(10-17/18)**;按 §A2 ①,结论方向是“**门控无稳定优势**”,但仍需:

1. 10-19 到 100% 后冻结最终 realized(方向已不再可翻);
2. 10-20/21 干净批次按 §A5 并列核验;若与主六批冲突,最终写“方差主导,
   不上门控”,不强行写优势;
3. `final_audit.py` 全绿后才可把 CONCLUSION 改 FINAL。

**策略含义**:价值门控不是预测 alpha(判据 1 一直显示模型没有市场外优势),
它只是尾部风险覆盖层;六批实测没有稳定优势。默认实盘策略应为**对称做市**,
门控不上真机,除非 10-20/21 出现相反证据。

## 148. 目标地址样本全是最高温；我们的最低温切片为负(2026-10-21 15:2x)

对 `data/activity_2500.json` / `data/sp_tr.json` 的 slug 统计:

- 目标地址样本 **500/500 = highest-temperature**,没有 lowest-temperature。
- 我们的主盘成交 **11,635 highest / 379 lowest**;最低温 realized **−$90.7**,
  最高温 realized **−$334.8**。所以“最高温-only”是一个真实可测的筛选。

但不能照抄目标地址的城市名单。目标样本 top cities 在我们的主盘里多为负:

| city | our realized |
|---|---:|
| Guangzhou | −$50.50 |
| Paris | −$32.23 |
| Dallas | −$40.07 |
| NYC | −$41.61 |
| Munich | −$58.67 |
| Chongqing | −$102.24 |
| Jeddah | −$74.17 |
| Seoul | −$108.16 |
| Milan | −$41.62 |
| Helsinki | +$51.87 |
| Denver | +$12.69 |

结论:差距不是“选哪个资产/哪个城市”,而是**成交密度 + 执行质量**。目标约
4.6 笔/分钟、690 个市场;我们约 1.15 笔/分钟、1,177 个条件。主盘库存约
$1,916,已贴 $2,000 上限。

新增两个独立 paper arm(不动主盘):

- `data/shadow_h`:`--highest-only`,匹配目标的最高温样本;
- `data/shadow_c5k`:`--max-exposure 5000`,测试资金上限是否是成交密度瓶颈。

两个 arm 已由 watchdog 接管,样本还太小,暂不作结论。

## 149. 资金/最高温 arm 早期结果(2026-10-21 15:50)

| arm | fills | f/min | realized | pair(累计) | inv |
|---|---:|---:|---:|---:|---:|
| primary $2k | 11,731 | 1.13 | −$421.49 | 52% | $1,934 |
| c5k | 200 | 7.02 | +$3.28 | 12% | $740 |
| h (highest-only) | 124 | 5.17 | +$3.74 | 17% | $372 |
| h5k | 105 | 7.78 | +$1.09 | 11% | $410 |
| c8k (live target) | 47 | 6.27 | +$0.15 | 7% | $175 |

目标地址约 **4.6 笔/分钟**;我们放开资金后已经 **5～8 笔/分钟**。这说明
$2k 上限确实是主盘成交密度的第一瓶颈。

**不要用 20 分钟的累计配对率判断**:目标地址自己的 realized r 随观测窗口为
0.2h=0.0、0.5h=0.039、1h=0.140、2h=0.200、4h=0.295、8h=0.428、20h=0.519。
我们这些 arm 才 20 分钟左右,累计 7～17% 已经不低于目标同年龄轨迹。需要
1～2 小时让配对成熟,5～7 天再判断绝对 P&L 和 pickoff。

**15:55 配对率轨迹(同口径 `target_r.py --dirs ...`)**:

| 窗口 | target r | c5k | c8k | h5k |
|---|---:|---:|---:|---:|
| 0.2h | 0.000 | 0.125 | 0.127 | 0.134 |
| 0.5h | 0.039 | 0.128 | 0.127 | 0.136 |
| 1.0h | 0.140 | 0.128 | 0.127 | 0.136 |

新 arm 在 0.2/0.5h 明显领先目标同年龄轨迹,1h 与目标接近(样本仍短)。
说明“资金放开 → 成交密度上来 → 配对按预期发生”这条链路成立;接下来关键是
1～2h 后的 pickoff 和 5～7 天的绝对 P&L。

## 150. 高资金 arm 的早期成交质量(2026-10-21 15:5x)

同一 `adverse_selection.py` 的 +10 分钟口径:

| arm | n | mean drift | median | pickoff |
|---|---:|---:|---:|---:|
| 主盘 $2k | 11,142 | −0.0072 | +0.0050 | **37.5%** |
| c5k | 178 | **+0.0009** | 0.0000 | **25.8%** |
| h5k | 69 | +0.0008 | 0.0000 | 31.9% |
| c8k | 16 | −0.0029 | +0.0008 | 37.5%(样本太小) |

这说明放开资金不只是把成交变多,早期成交质量也可能改善(库存/报价不再被
$2k 顶死)。但 +10min ≠ +1h,且时段/样本不同;必须等 1～2 小时和 5～7 天确认。

另外:我们的中位单笔约 7 股,目标样本约 5 股;如果 +1h pickoff 仍高,下一步
再单独测 size=5,不要一次改多个变量。

**15:56 更新**:c8k 样本增加到 n=36 后,+10min 均值漂移 **−0.76¢**、
pickoff **36.1%**,反而差于 c5k(n=194,+0.11¢,25.8%)和 h5k(n=89,
−0.07¢,31.5%)。说明资金不是越多越好;c8k 可能过于激进或样本仍小。
**$5k 目前更像 sweet spot**;$8k 是否可用要等 +1h 和更长样本,不能因为
用户能放 $8k 就默认 $8k 是最优。

## 151. 目标地址的钱到底从哪来:现金流拆解(2026-10-21 16:2x)

问题:此前只确认了"两腿买入 + MERGE"这个**行为假设**,没有把它的钱按现金流
拆开。用 `scripts/analyze_target.py` 对 `data/activity_*.json` +
`data/tr_*.json`(去重 7897 条,其中连续块 2026-10-12 16:00 → 10-13 12:22,
19.78h)做拆解:

**账户行为(连续块):**
- 5,358 笔成交,**全部 BUY,0 卖**;4.51 笔/分钟;日均 6,501 笔
- 均单 5.34 股 / 中位 5 股;均价 $0.536 / 中位 $0.560
- 548 个 condition、131 个 event;日买入 $17,990、日换手 $40,046

**现金流入构成(总额 $18,180):**

| 管道 | 金额 | 占流入 |
|---|---:|---:|
| MERGE(两腿合成 $1) | $11,968 | 65.8% |
| REDEEM(结算赢腿) | $3,410 | 18.8% |
| CONVERSION(neg-risk 转换) | $2,723 | 15.0% |
| maker/taker rebate | $78 | 0.43% |

**价格×腿结构(关键):**

| 买入价 | Yes | No | Yes 占比 |
|---|---:|---:|---:|
| 0.0-0.3 | 1,406 | 0 | 100% |
| 0.3-0.5 | 545 | 284 | 66% |
| 0.5-0.7 | 201 | 966 | 17% |
| 0.7-1.0 | 0 | 1,956 | 0% |

即:它在每个温度档上**同时买便宜腿(0.05 的 Yes)和贵腿(0.94 的 No)**,两端
大致平衡(≥0.9 占 14.7%,<0.1 占 11.1%)。贵腿不是低球单:≥0.9 的成交
均值 0.944、中位 0.95、最高 0.985。

**结论:它不是靠预测赚钱。** 它是靠
`(1 − 两腿成本) × 换手` —— 每对只赚 0.4¢~5¢ 的薄利,但一天做 $4 万换手,
生命周期 $4M 换手 × 0.96% ≈ +$38.2K。**edge 是运营性的(队列/成交率/
资金周转),不是信息性的。**

**我们的执行差在哪(同一口径):**

| 指标 | 目标 | 我们主盘 $2k | c5k |
|---|---:|---:|---:|
| 成交价 ≥0.9 占比 | 14.7% | 2.2% | 6.8% |
| 成交价 <0.1 占比 | 11.1% | 25.3% | 27.5% |
| 均单股数 | 5.3 | 7.9 | 8.8 |
| 均成交价 | 0.536 | 0.341 | 0.404 |
| 笔/分钟 | 4.51 | 1.16 | 7.9 |

主盘 P&L 拆解(173h):
- MERGE 锁价收益 **+$2,217.8**(负 merge 仅 −$6.5)
- 结算亏损 **−$2,644.6**
- 净 realized **−$431.9**;残余库存成本 $1,930(已贴 $2k 上限)

结算亏损按买入价分桶:0.2-0.3 **−$1,091**、0.1-0.2 −$643、0.0-0.1 −$418;
0.6-0.9 反而是正。**亏损集中在"低价腿到期归零"** —— 我们只在便宜腿被
逆向选择成交,贵腿几乎不成交(≥0.9 仅 2.2%),所以合不上对。

**三个可执行差距(按影响排序):**
1. **贵腿成交严重不足**:目标 14.7% 成交在 ≥0.9,我们 2.2%。我们挂的贵腿
   基本是 0.81-0.89 的"公平价",不成交;目标会顶到 0.94-0.97 去拿成交。
2. **没有 CONVERSION**:目标 15% 的流入来自 neg-risk 转换,我们的 shadow
   只有 merge,`shadow.py` 无转换逻辑。
3. **换手速度**:$2k 上限把库存顶死(38% 时间被卡),日换手远低于目标。

**已加的对照 arm:** `data/shadow_h8s5` = highest-only + $8k + 5 股,
精确复刻目标(最高温、5 股、$8k),已由 watchdog 接管。下一步按单变量原则
先测"贵腿报价更激进/放开极端档"这一个变量,不同时改 size 和城市。

## 152. C7 贵腿报价 arm:报价结构已对齐目标(2026-10-21 16:2x)

§151 的差距 #1(贵腿成交不足)落地为单变量实验:`--fav-improve-frac F`
——把价格 >0.5 的那条腿从"touch+1 tick"改为向 mid 走 F 比例(仍封顶
ask−tick,保持 maker;pair 上限仍是 $1−min_edge,超了先让便宜腿回撤)。

新增 `data/shadow_f50`(`--fav-improve-frac 0.5`,其余与主盘完全一致),
已由 watchdog 接管。开跑 2 个 cycle 后的**报价**结构:

| arm | 报价 <0.1 | 报价 ≥0.9 |
|---|---:|---:|
| 主盘 | 34.1% | 1.8% |
| **f50** | **15.7%** | **13.7%** |
| 目标成交(基准) | 11.1% | 14.7% |

报价侧已经从"只挂便宜腿"变成和目标同一量级的两端平衡。下一步看成交侧
(≥0.9 成交占比能否从 2% 拉到 10%+)和结算亏损是否收窄。回归测试 50/50 通过。

**16:35 更新(f50 开跑 13 分钟):成交侧也开始对齐。** f50 已有 32 笔成交:
`>=0.9` 占 **9.4%**(主盘 2.2%)、`<0.1` 占 **12.5%**(主盘 25.3%),
已接近目标的 14.7% / 11.1%;3 次 merge、锁价 +$0.58。样本仍小,但方向正确:
**贵腿报价向 mid 靠拢后,贵腿真的开始成交了。** 继续观察 +1h pickoff 与结算亏损。

## 153. 资金/尺寸 arm 的 pickoff 收敛:早先的"质量改善"是噪声(2026-10-21 16:4x)

样本变长后,同一 `adverse_selection.py` 的 +10 分钟口径全部回落到 35–45%,
早先 25% 的读数是小样本噪声:

| arm | 配置 | n | mean drift | pickoff |
|---|---|---:|---:|---:|
| c5k | $5k / 20 股 / 全温度 | 641 | −0.69¢ | 37.6% |
| h | $2k / 20 股 / 仅最高温 | 430 | −0.50¢ | 34.7% |
| h5k | $5k / 20 股 / 仅最高温 | 566 | −0.97¢ | 42.6% |
| c8k | $8k / 20 股 / 全温度 | 518 | −1.16¢ | 43.1% |
| c8s5 | $8k / 5 股 / 全温度 | 294 | −1.30¢ | 45.2% |
| **h8s5** | **$8k / 5 股 / 仅最高温** | 95 | **−0.22¢** | **29.5%** |
| f50 | $2k / 20 股 / 全温度 + 贵腿 0.5 | 12 | −0.40¢ | 25.0%(n 太小) |

**结论(早期,非终局):**
- 单纯加资金**不改善**成交质量(c5k 37.6% → c8k 43.1%);资金越多,越容易吃到大单。
- 单纯缩小到 5 股在全温度盘上**更差**(c8s5 45.2%)。
- **只有"仅最高温 + 5 股"同时做,才明显更好**(h8s5 29.5%)——正好是目标账户的
  画像(100% 最高温、中位 5 股)。这支持"最高温筛选"是真实有效的执行过滤,
  而不是事后拟合城市。
- f50 的贵腿报价让成交结构对齐目标,但样本 48 笔,还不能判断 pickoff。

当前 realized 全部为正但样本只有 1–2 小时(c5k +$29.6 / h +$27.9 / h5k +$19.2 /
c8k +$13.0 / c8s5 +$3.5 / h8s5 +$0.8 / f50 +$1.1),**不能当结论**。

## 154. 关键:全温度盘的两腿报价和只有 0.91,最高温盘是 0.99(2026-10-21 16:5x)

把当前 cycle 的**两腿报价和**(yes 报价 + no 报价)按 arm 拆开:

| arm | 配置 | pair sum p50 | <0.90 | ≥0.97 |
|---|---|---:|---:|---:|
| 主盘 | 全温度 $2k | **0.910** | **44%** | 2% |
| f50 | 全温度 + 贵腿0.5 | 0.980 | 2% | 67% |
| h8s5 | **仅最高温** $8k/5股 | **0.990** | 1% | 87% |
| h8f50 | 最高温+贵腿0.5 | 0.985 | 0% | 92% |

**这是比"贵腿报价"更根本的发现:**
- 全温度盘里大量档位的两腿 bid 和只有 0.76–0.91,即 9–24¢ 的"账面 edge"。
  这种宽价差档位两腿都成交的概率极低,只会成交即将归零的便宜腿 → 正是
  §151 里 82% 结算亏损的来源。
- **最高温盘的 pair sum 天然是 0.99**,两腿都贴着 bid 也能锁 ~1¢,且两边都会成交。
  这解释了为什么目标账户样本 100% 是 highest-temperature:它不是选城市,是选
  **紧价差、能双边成交的流动性**。
- 目标生命周期 0.96% 的净收益率,正是"1¢/对 × 高换手"的结果,而不是宽价差。

**策略含义:** 实盘配置应以 **highest-only** 为底座;全温度盘(c5k/c8k)的
"高 edge"是假 edge,应降级为对照。C7(贵腿报价)在全温度盘上有效(0.91→0.98),
但在最高温盘上边际很小(0.990→0.985),因为最高温盘本来就紧。

新增 `shadow_h8f50`(最高温+$8k+5股+贵腿0.5),与 `shadow_h8s5` 单变量对照,
验证 C7 在紧盘上是否还有增量。

**16:49 更新:C8 紧价差 arm 已上线并确认过滤生效。** `shadow_tight`
(`--max-spread 0.05`,其余同主盘)首个 cycle:128 个 condition、119 对报价,
**pair sum p50=0.990、94% ≥0.97**、spread p50=2¢/max 5¢。也就是说:
**"只挂紧价差档"可以在全温度池里拿到和目标一样的 0.99 两腿成本,而且覆盖
128 个 condition(比 highest-only 更宽)。** 这用来判定:起作用的到底是
"最高温"这个标签,还是"紧价差"这个流动性特征。若 tight-only 与 highest-only
表现相当,实盘可用更宽的池子换更高成交密度。

## 155. 新 arm 首批成交画像 + 填充模型的已知偏差(2026-10-21 17:0x)

| arm | age | fills | f/min | ≥0.9 | <0.1 | realized |
|---|---:|---:|---:|---:|---:|---:|
| h8s5(最高温+$8k+5股) | 0.72h | 307 | 7.16 | **9.8%** | 16.6% | +$3.28 |
| h8f50(+贵腿0.5) | 0.29h | 87 | 4.95 | 4.6% | 17.2% | +$0.29 |
| tight(spread≤5¢) | 0.19h | 19 | 1.65 | 5.3% | 21.1% | $0.00 |
| 目标(基准) | — | — | 4.5 | 14.7% | 11.1% | +0.96%/量 |

**h8s5 的成交画像最接近目标**(9.8% / 16.6% vs 14.7% / 11.1%),且不靠 C7;
C7 在最高温紧盘上暂未见增量。

**填充模型的已知偏差(必须带着看):** 我们的 tape 是 **87% BUY / 13% SELL**
(`gt.jsonl` 457k 条)。紧价差盘的两腿 bid 和≈0.99,只有 SELL 打印能直接打到我方
bid;BUY 打印走 mint 路径时要求 `我方 bid ≥ 1 − px`,在紧盘上几乎不成立。因此
**tight arm 在模型里天然偏慢**(1.65 笔/分),这不代表真实盘口不会成交——目标
账户在紧盘上实测 4.5 笔/分。结论:**tight arm 只能作弱证据,h8s5/h8f50 才是
模型能可靠评估的实盘候选。** 新 arm 的 realized 目前只有 merge 收益,
第一次结算要到 10-22 12Z 之后,届时才有真正的 merge+settle 读数。

## 156. 4 天 tape 回测:highest-only 严格优于全温度;C7 增量很小(2026-10-21 21:xx)

用 `scripts/backtest_fillmix.py`(基于 `fill_model.run`,逐 print 对历史 book 重放)
在**已录制的 4 天 tape**(289k prints / 1.62M book snapshots)上比较报价配置:

| 配置 | buckets | f/bkt/h | r_all | r_mat |
|---|---:|---:|---:|---:|
| 全温度 wide .15 | 3440 | 1.798 | 0.770 | 0.773 |
| 全温度 tight .05 | 3440 | 1.473 | 0.795 | 0.798 |
| 全温度 tight .03 | 3440 | 0.927 | 0.797 | 0.799 |
| **最高温 wide .15** | 2595 | **2.497** | **0.858** | **0.861** |
| 最高温 tight .05 | 2595 | 2.055 | 0.870 | 0.872 |
| 最高温 wide imp5 | 2595 | 2.716 | 0.872 | 0.873 |

**最高温同时提高成交强度和配对率**(2.50 vs 1.80 f/bkt/h;r 0.86 vs 0.77),
是严格占优,不是取舍。紧价差进一步提高 r 但降低成交量。

**C7(贵腿报价向 mid)在回测里增量很小**:highest-only wide 下 fav_frac 0→1.0
只把 r 从 0.863 拉到 0.869、成交量基本不变;tight .05 下 r 0.874→0.877。
即 §155 的成交结构改善(便宜腿占比下降)真实存在,但**对总成交/配对率影响有限**。
实盘配置的重心应放在 **highest-only + 适度提高 improve ticks**,而不是 C7。

**必须带的偏差**:`fill_model` 的 r 是"1h 内两腿都有成交"的宽松口径(0.86),
高于 shadow 实际 realized r(52%)和目标 0.46–0.52。它只能用于**相对比较**,
不能当绝对收益预测。

## 157. 前向 5–6 小时:h8s5 成交结构最接近目标(2026-10-21 21:2x)

所有新 arm 已跑 4.6–6.1h。**注意:目前 realized 只有 MERGE 收益,新 arm 尚无结算**
(第一次结算在 10-22 12Z 之后),所以不能当最终盈利。

| arm | fills | <0.1 | ≥0.9 | 均价 | mergeG | settle | resid$ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 主盘 | 12,333 | 25.4% | 2.2% | 0.341 | +2,276 | −2,624 | 1,989 |
| c8k | 2,448 | 22.8% | 7.2% | 0.411 | +239 | 0 | 4,497 |
| **h8s5** | 1,062 | **17.6%** | **11.0%** | **0.451** | +60 | 0 | 791 |
| **h8f50** | 935 | **18.0%** | **10.9%** | **0.464** | +42 | 0 | 846 |
| tight | 758 | 27.0% | 9.8% | 0.413 | +53 | 0 | 1,788 |
| f50 | 1,034 | 19.2% | 4.2% | 0.413 | +119 | 0 | 1,800 |
| 目标基准 | — | 11.1% | 14.7% | 0.536 | — | — | — |

**h8s5 的成交结构最接近目标**(17.6%/11.0% vs 主盘 25.4%/2.2%),残余库存也最小($791)。
配对率 5–6h 已到 41–61%(主盘 52%),全部高于盈亏平衡 33%。

**方法学警告:** 用 `fill_model` 直接算"锁价 P&L"不可信——它没有 shadow 的
pair-cap 和库存约束,ticks=5 时会算出 −$106k 的假亏损(把 pair cost 推到 >1)。
`fill_model` 只能用于相对比较 fill/配对率;真 P&L 必须看 shadow 的 merge+settle。

**决定性读数:10-22 12Z 后新 arm 第一次结算。** 只有结算亏损也被压住,
h8s5/h8f50 才算真正跑通;在那之前一切 merge 收益都偏乐观。

**21:25 补充:残余库存结构给出更强证据。** 按持有腿的买入价分桶:

| 买入价 | 主盘 residual | h8s5 residual |
|---|---:|---:|
| 0.0–0.3(易归零) | **48%**($949) | **10%**($83) |
| 0.3–0.9 | 50%($1,006) | 67%($529) |
| 0.9–1.0(接近必付$1) | 2%($34) | **23%**($183) |
| 合计成本 | $1,989 | $795 |

主盘的结算亏损 82% 来自 <0.3 的便宜腿;而 **h8s5 的残余里只有 10% 在 <0.3,
23% 在 0.9–1.0(结算大概率付 $1)**。这是"h8s5 结算亏损会显著小于主盘"的
直接结构证据。仍需 10-22 实际结算确认,但方向已经很清楚。

## 158. 工作资金需求:目标画像只需 ~$850,$8k 是严重过配(2026-10-21 21:4x)

按事件流重建每个 arm 的**库存成本时间序列**(buy cost − merge cost):

| arm | 当前库存 | 峰值库存 | 上限 |
|---|---:|---:|---:|
| **h8s5** | **$810** | **$843** | $8,000 |
| h8f50 | $854 | $873 | $8,000 |
| c5k | $4,302 | $4,321 | $5,000 |
| c8k | $4,685 | $4,723 | $8,000 |

**库存是稳定的,不是累积的**(merge 跟得上 fill)。h8s5 只用 $843 峰值,
**上限 $8k 只用了 10.5%**——它根本不是资金瓶颈。

覆盖度也不缺:
- h8s5:350 个 condition / 5.4h = **65 cond/h**
- 目标:548 个 condition / 19.8h = **28 cond/h**
- 但每 condition 成交:h8s5 3.1 笔 vs 目标 **9.8 笔**

即:**目标是在更少的市场里反复成交(队列/流动性优势),我们是铺得更宽、每个市场成交更少。**
这也是为什么目标用 ~$5.2k 库存、我们只用 ~$0.85k。

**容量结论:** 在"5 股 / 最高温 / 紧盘"这个目标画像下,策略的**自然工作资金约 $1–2k**。
想真正用掉 $8k,只有两条路:①放大 size(成交结构变差,§157 已证);②提高单市场
重复成交率(需要队列优势,不是加钱能解决)。**所以"资金越多越有用"不成立。**
建议实盘起步 $2–3k,只有库存利用率持续 >50% 再考虑加。

## 159. 更正 §158:按"每 condition·小时"算,我们并不缺成交频率(2026-10-21 21:5x)

§158 用"总成交/总 condition"比较不同观测窗口,得出"目标每 condition 成交更多"
是**错的**。按同一时间口径重算:

| | fills/cond/h |
|---|---:|
| 目标 | 0.494 |
| h8s5 | 0.577(全窗口) |
| h8s5(去掉启动后 0.5h) | **0.50** |
| c8k | 1.139 |
| 主盘 $2k | 0.058(资金卡死) |

**结论:去掉启动瞬态后,h8s5 的每 condition 成交频率(0.50/h)与目标(0.49/h)几乎相同。**
所以"成交频率/覆盖"不是差距;c8k 反而过度(2.3x)。

**重要模拟偏差:启动瞬态。** h8s5 每 30 分钟成交:
`238 → 160 → 106 → 131 → 88 → 83 → 59 → 64 → 63 → 66 → 39`。
第一段 238 笔是 shadow 启动时把磁带里近 2h 的旧打印一次性回放造成的**启动爆发**,
不代表稳态。稳态约 **60–80 笔/30min(2–2.7 笔/分)**,低于表观 3.38 笔/分。
所有新 arm 的 realized 都含这段瞬态,偏乐观。

**真正剩下的差距只有质量/结算**:h8s5 便宜腿占比 17.5% vs 目标 11.1%,
最终由 10-22 第一次 settle 验证。

## 160. 去掉启动瞬态后的稳态对比:h8s5 的 merge 利润率最高,C7 反而更低(2026-10-21 21:5x)

`compare_target.py --warmup-min 30`(剔除启动回放爆发,`print_ts` 早于启动的不算):

| | age_h | f/min | size | price | <0.1 | ≥0.9 | buy$/day | inv$ | inv/vol | **mg/vol** | net/vol |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 目标 | 19.8 | 4.51 | 5.3 | 0.536 | 11.1% | 14.7% | 17,990 | 5,232 | 0.291 | — | **+0.96%** |
| 主盘 | 178 | 1.10 | 7.8 | 0.336 | 25.9% | 2.1% | 4,296 | 1,989 | 0.463 | 7.08% | −1.10% |
| c5k | 5.9 | 5.74 | 7.8 | 0.402 | 23.2% | 6.4% | 27,091 | 4,295 | 0.159 | 3.28% | +3.33%* |
| c8k | 5.6 | 6.56 | 7.7 | 0.411 | 22.2% | 7.0% | 31,482 | 4,701 | 0.149 | 3.29% | +3.35%* |
| **h8s5** | 4.9 | 2.74 | 4.5 | 0.451 | 17.5% | 11.2% | 8,214 | 811 | **0.099** | **3.52%** | +3.65%* |
| h8f50 | 4.5 | 2.70 | 4.5 | 0.467 | 17.9% | 11.9% | 8,338 | 859 | 0.103 | **2.66%** | +2.75%* |

\* merge-only,未结算。

**两个硬结论:**
1. **h8s5 的 merge 利润率最高(3.52%)、资金效率最高(inv/vol 0.099)**;c5k/c8k 靠放大
   size 把量做大(3–4x),但利润率更低、库存占用高 5–6 倍。
2. **C7(贵腿报价 0.5)反而把 merge 利润率从 3.52% 压到 2.66%**,成交结构几乎没改善
   (17.9% vs 17.5% <0.1)。**C7 在最高温紧盘上应放弃。**

所以实盘候选确定是 **h8s5(不加 C7)**,剩余唯一未知是 10-22 的结算亏损。

## 161. 结算前向投影:用主盘的分价桶结算率套到新 arm 的残余(2026-10-21 22:0x)

`scripts/settle_projection.py`:主盘 900+ 个已结算 condition 给出"按买入价分桶的
每股结算 P&L",套到 h8s5 / c8k 的当前残余库存。

**主盘分桶结算率(每股):**
0.0-0.1 −4.9¢ | 0.1-0.2 −8.1¢ | 0.2-0.3 −15.3¢ | 0.4-0.5 −21.0¢ |
0.6-0.7 +12.9¢ | 0.8-0.9 +10.2¢ | 0.9-1.0 +7.7¢

**投影结果:**

| arm | 残余成本 | 投影结算 | 占残余 | 稳态 merge/天 | 投影 net/天 | net/库存 |
|---|---:|---:|---:|---:|---:|---:|
| **h8s5** | $811 | **−$78** | −9.6% | +$289 | **+$211** | **26%/天** |
| c8k | $4,720 | **−$607** | −12.9% | +$1,036 | **+$429** | 9.1%/天 |

**读法(必须带 caveat):**
- 两者**投影都是净正**;c8k 绝对更高(+$429 vs +$211),因为量是 3.8 倍
- 但 h8s5 **每美元库存回报 26%/天 vs c8k 9.1%/天**,残余风险只有 1/6
- h8s5 的结算率(−9.6%)明显好于 c8k(−12.9%),证明"最高温+5股"的残余结构更干净
- 这是**跨市场外推 + 假设残余每天周转一次**的粗估,不是实测;10-22 12Z 的
  第一次 settle 会给出真值

**对"资金越多越有用"的最终回答:** 绝对收益确实随资金/成交量上升(c8k > h8s5),
但**边际效率大幅下降、残余风险放大 6 倍**。是否值得取决于目标:要绝对额用 c8k,
要效率/低风险用 h8s5。两者都还没经过真实结算验证。

## 162. 结算率跨批次稳定性验证:便宜腿的亏损率很稳(2026-10-21 22:0x)

把主盘按 cohort 拆开,看分桶结算率是否稳定(这决定 §161 投影可信度):

| cohort | <0.3 结算/股 | ≥0.6 结算/股 |
|---|---:|---:|
| 10-14 | −6.4¢ (n=1310) | +13.2¢ (n=711) |
| 10-15 | −9.8¢ (n=2797) | +2.4¢ (n=952) |
| 10-16 | −9.0¢ (n=4756) | +19.8¢ (n=781) |
| 10-17 | −5.0¢ (n=4674) | −0.7¢ (n=562) |
| 10-18 | −10.3¢ (n=4907) | +14.8¢ (n=459) |
| 10-19 | −13.2¢ (n=4723) | −2.2¢ (n=717) |

- **<0.3 便宜腿:−5 ~ −13¢/股,均值约 −9¢,方向从不翻正** → 投影里"便宜腿必亏"
  是稳健的,§161 的 −9.6% 残余结算率可信。
- ≥0.6 贵腿:+13/+2/+20/−1/+15/−2,均值约 +8¢,但**逐批方差大** → 投影对贵腿
  的部分不确定性较高。
- 所以 h8s5 的净正投影**主要取决于它把 <0.3 的残余压到多低**(它只有 10%),
  而不是贵腿的运气。

**时间线风险:** 10-20 从 20:41 到 21:44 一直停在 37/195(19%),UMA 结算明显偏慢;
若有个别市场进入争议,按规则最长可拖到 7 天。`batches 6/8` 可能要到 10-27 前后
才全绿。这是外部结算延迟,不是代码问题。

## 163. 结算投影的留出验证:它偏乐观 ~2x,但 h8s5 仍有安全垫(2026-10-21 22:0x)

用 10-14..10-18 的分桶结算率去预测**完全未参与训练**的 10-19:

| | 金额 |
|---|---:|
| 10-19 实际结算 | **−$770.1** |
| 投影(训练集分桶率) | −$366.7 |
| 误差 | **+$403.4(投影只报了实际的一半)** |

即 **§161 的结算投影偏乐观约 2 倍**(逐批分桶率方差大,0.1/0.2/0.3 桶实际都比训练均值差)。

**把 2 倍悲观修正套回去:**

| arm | merge/天 | 投影结算(×2) | 修正后 net/天 | 结论 |
|---|---:|---:|---:|---|
| **h8s5** | +$289 | −$156 | **+$133** | **仍为正** |
| c8k | +$1,036 | −$1,214 | **−$178** | **翻负** |

**这是目前最强的一条证据:**
- **h8s5 有安全垫**——即使结算比投影差一倍,仍净正
- **c8k 很脆弱**——同样的悲观修正就翻负
- 再次印证:不该靠放大 size/资金去堆绝对量,应该做"最高温 + 5 股"的干净残余

**最终仍需 10-22 12Z 实测结算确认;但方向已经很清楚:h8s5 > c8k。**

## 164. 10-20 结算瓶颈诊断:卡在 UMA 正式关市,不是市场没结论(2026-10-21 22:1x)

shadow 里 10-20 仍有 **135 个未结算** condition。抽样 8 个查 gamma:

| condition | closed | active | uma | outcomePrices |
|---|---|---|---|---|
| 0x35fd4c36ec | False | True | None | **0.39 / 0.61(真的未定)** |
| 0xe01e4d4c9a | False | True | None | 0.0025 / 0.9975 |
| 0xbce4b06bd1 | False | True | None | 0.0115 / 0.9885 |
| 0xbef3f22fca | False | True | None | 0.0075 / 0.9925 |
| 0x809b8f9ab5 | False | True | None | 0.0005 / 0.9995 |
| 0xc3c3cd88d3 | False | True | None | 0.006 / 0.994 |
| 0x2450ff8f39 | False | True | None | 0.98 / 0.02 |
| 0xeb03410333 | False | True | None | 0.005 / 0.995 |

**7/8 的价格已经在 0/1 附近(市场早已有结论),但 `closed=False`、`umaResolutionStatus=None`
——卡在 UMA 正式提案/确认,不是市场还在犹豫。** 只有 1 个(0x35fd4c36ec)真的未定。

所以 `batches 6/8` 的延迟**纯粹是 UMA 关市延迟**,代码/判定链没有问题。
`resolved_winner` 要求 `closed=True` 且两腿 winner 互斥才结算,这是对的——不能按
价格提前结算(会有尾部风险)。只能等。

## 165. 时间线细化:10-20 的 UMA 结算比 10-19 慢约 4 倍(2026-10-21 22:2x)

用同一"结束后小时数"对比两个 cohort 的结算进度:

| 结束后 | 10-19 进度 | 10-20 进度 |
|---|---|---|
| 33.2h | **136/178 = 76%** (10-20 21:14) | **37/195 = 19%** (10-21 21:14) |
| 42.6h | 136/178 = 76% | — |
| 53.6h | 178/178 = 100% (10-21 17:37) | — |

- 10-19 在 33h 已 76%,53.6h 到 100%
- 10-20 在同样 33h 只有 19% → **慢约 4 倍**
- 原因:10-20 有至少一个市场(0x35fd4c36ec)价格 0.39/0.61 真的未定,可能拖住整批

**据此估算:**
- 10-20 到 100% 可能要 **100–150h**(10-25 ~ 10-27)
- 10-21 随后,可能 **10-27 ~ 10-28**
- `final_audit` 全绿大概率 **10-26 之后**,不是明天

这是外部 UMA 节奏,无法加速。代码侧 10/11 已 PASS,只等这两批。

## 166. 目标地址的运营节奏 vs 我们:差在"同一市场反复成交"(2026-10-21 22:3x)

`scripts/target_ops.py` 从成交时间戳反推运营节奏(目标 19.8h vs h8s5 5.6h):

| 指标 | 目标 | h8s5 | 差距 |
|---|---:|---:|---|
| **fills / condition 中位** | **7** | **2** | **3.5x** |
| fills / condition p90 | 23 | 6 | 3.8x |
| 同 condition 两次成交间隔(中位) | 300s | 573s | 1.9x |
| 同 condition 间隔 p25 | **19s** | 117s | 6x |
| 配对完成延迟(中位) | 3.9h | 1.1h | 我们更快 |
| **pair→merge 延迟(中位)** | **176s** | **418s** | **2.4x** |
| 单笔 size 均值 | 5.3 | 4.5 | — |
| size p90 / max | 8 / 50 | 5 / 5 | 我们固定 5 |
| 并发活跃 condition / 30min | 66 | 46 | 1.4x |

**核心结论:目标不是靠更大的单笔,而是靠"在同一个市场反复成交 7 次"**——
它成交后立刻重新挂回队列(p25 间隔只有 19s),配对后 ~3 分钟就 merge 回收资金,
然后继续在同一批市场里循环。我们每 condition 只成交 2 次,merge 要 418s,
资金周转慢,所以总量上不去。

**可优化项(按影响排序):**
1. **成交后立即重挂/重定价**(不是等 90s cycle)→ 直接提高 fills/condition
2. **配对后立即 merge**(不等 cycle)→ 释放资金、降低库存
3. **动态 size**:目标 p90=8、max=50;在深盘/紧盘上放大,薄盘保持 5
4. **提高并发覆盖**:66 vs 46 个 condition
5. **超越点**:目标没有天气模型;我们可用校准模型只避开"必死腿"(不是价值下注),
   同等成交量下选得更干净;再叠加 reward 池 sizing 和 CONVERSION

已上线 `shadow_h8c30`(highest+$8k+5股+**cycle 30s**)单变量测试"重挂速度"是否是
fills/condition 的主因。watchdog 已接管(18 arms)。

## 167. 目标的 size 不是固定 5:它在两个极端加码(2026-10-21 22:5x)

目标按成交价的单笔 size:

| 价格桶 | 均值 | 中位 | p90 | max |
|---|---:|---:|---:|---:|
| **0.0-0.1** | **9.3** | 5 | **23.3** | **50** |
| 0.1-0.7 | 4.1–4.4 | 5 | 5 | 8–10 |
| 0.7-0.9 | 5.0–5.2 | 5 | 8 | 8 |
| **0.9-1.0** | **6.5** | **8** | 8 | 8 |

**它在两个极端加码,中间固定 5:**
- **便宜腿(0.0-0.1):均值 9.3、p90 23、最大 50**——因为每股下行有界(0.05/股),
  放大后绝对风险仍小;多买的部分即使归零,损失也有限
- **贵腿(0.9-1.0):中位 8**——提高配对概率
- 中间价格:严格 5 股

**对我们的含义:**
- 我们固定 5 股,把"便宜腿可放大的有界风险"这块机会让掉了
- **但不能盲目照抄**:我们的便宜腿是被逆向选择的(主盘 0.2-0.3 桶 −15¢/股),
  放大只会放大亏损
- **正确顺序:先把成交质量(队列/贵腿成交)做好,再在"确认不毒的便宜腿"上放大**
- 这也是"超越"的一条路:目标没有天气模型,我们可以只在模型确认不会归零的
  便宜腿上放大,风险调整后可能优于目标

`shadow_h8c30`(cycle 30s)已跑,首 cycle 报价 395,观察 fills/condition 是否上升。

## 168. 目标地址运营拆解与优化路线(2026-10-21 22:2x)

用户问:目标到底怎么操作、我们还能优化什么、能否超越。重新按"同一口径"核了
一遍,把**已证实**与**模拟偏差**分开。

### 168.1 目标的操作循环(ground truth,非模拟)

1. **只做最高温**,且覆盖整条桶阶梯:20h 内 110 个 event / 445 个 condition
   (≈4 桶/event),样本 500/500 = highest-temperature。
2. **全 BUY、0 SELL**;每个桶两侧挂 bid:便宜腿(<0.3)100% 买 Yes,贵腿(>0.7)
   100% 买 No;中间价严格 5 股,两个极端加码(便宜腿均值 8–9、p90 20、max 50;
   贵腿中位 8)。
3. **反复成交**:fills/condition 中位 **7**(p90 22–23,max 55–60);同一 condition
   两次成交间隔 p25 **19s**、中位 300s。即成交后几乎立刻重新挂回队首,而不是等
   一个长周期。
4. **配对后立刻回收**:pair→MERGE 中位 **176s**(p25 53s)。
5. **现金管道**:MERGE 65.8% + REDEEM 18.8% + **CONVERSION 15.0%** + 返佣 0.43%。
   生命周期 +$38.2K / $4M 换手 = **0.96% 净收益率**。

**它不是预测方向,是靠"薄价差 × 极高换手 × 资金快速回收"赚钱。** 单对锁定的
毛价差只有 **0.40%**(加权 pair cost 0.996),且 220 对里有 **78 对 pair cost > $1**
(锁的是负价差)——说明它为了成交会接受很薄的边际。

### 168.2 我们 vs 他(同一口径,剔除启动瞬态)

| 指标 | 目标 | h8s5 | 读法 |
|---|---:|---:|---|
| fills/min | 4.5–5.0 | 2.6–3.2 | 量差 ~1.7x |
| fills/condition 中位 | **7** | **2–3** | **深度差 2–3x(核心)** |
| 同 condition 间隔 p25 | **19s** | **114s** | 重挂慢 6x |
| 独有 condition/小时 | 32.5 | **52.3** | 我们反而更"广而浅" |
| 同时活跃 condition/30min | 66 | 46 | 我们同时铺得少 |
| pair→merge | 176s | 418s* | *影子是打印滞后,非真实 |
| 单笔 size p90/max | 8 / 50 | 5 / 5 | 极端档没加码 |
| merge 利润率 | ~0.40%(毛) | **3.48%** | 我们每对赚得多得多 |
| 库存/成交额 | 0.291 | **0.099** | 我们资金效率高 3x |

**关键更正(防止被中位数带偏):** 我们不是"覆盖不够",而是**广而浅**——每小时
触达的独有 condition(52)比目标(32)还多,但每个只成交 2–3 次;目标集中在更少
的市场上反复成交 7 次。所以差距在**同一市场的深度/重挂**,不是"再开更多城市"。

### 168.3 真正的差距(按可改进性排序)

1. **深度(重挂到队首)**:p25 19s vs 114s。目标成交后立即改价重挂;我们等 90s
   cycle。`shadow_h8c30`(cycle 30s)正在测这条。
2. **极端档 size**:目标便宜腿 p90 20、贵腿中位 8;我们固定 5。`shadow_h8fs`
   (贵腿 10 股)正在测;便宜腿加码**必须**先过"死腿过滤",否则放大逆向选择。
3. **同时活跃面**:66 vs 46。要"守住"一批流动性好的 condition 持续报价,而不是
   每轮按 edge×√vol 重新洗牌把它们洗掉。
4. **CONVERSION**:目标 15% 流入来自 neg-risk 转换,我们**完全没有**。但注意:
   我们现在只用 $811/$8k,并不缺资金,所以 conversion 是**放大规模后的效率工具**,
   不是当前瓶颈。
5. **结算质量**:主盘 82% 的结算亏损来自 <0.3 便宜腿;h8s5 已把它压到 10%,但仍
   是唯一能让净值翻负的风险点。

### 168.4 可以"超越"的地方(有依据,不是口号)

1. **pair-cost 纪律(仅在 merge 这一项)**:我们拒绝任何 >$1 的配对(quote_engine
   的 pair-cap);目标有 78/220 对在 >$1 成交。**merge 利润率** 3.48% vs 目标 0.40%
   ——这一项我们赚 8 倍。但目标还有 REDEEM(18.8%)+CONVERSION(15%)把总净收益补回来,
   所以总净/买入额目标仍略高(见 168.5)。结论:**质上我们不输,但只有把量做上去才
   能兑现成绝对收益。**
2. **资金效率**:库存/成交额 0.099 vs 0.291,我们 3x 更省资金。$8k 对 h8s5 是
   严重过配($2–3k 足够)。
3. **模型只做"死腿过滤"(不是价值下注)**:用校准 p_yes 只屏蔽"几乎必死"的腿,
   把 82% 的结算亏损源切掉,不改变做市本质。价值门控 arm 只比对称少亏 $146、
   且不是干净胜出,所以**不要全盘价值门控**;只做窄口径的死腿过滤。
4. **conversion + 全阶梯**:等规模上去、资金开始受限时,补 neg-risk 转换,可在
   同等库存下多周转 ~27%。

### 168.5 差距还剩多少(量化)

- 目标:**≈$384/天**(0.96% × 日换手 ~$4 万),买盘 $17,990/天。
- h8s5(2x 悲观结算修正后):**≈+$133/天**,买盘 $7,919/天。
- **绝对差 ≈ 2.9x**,拆成:量(买盘 2.27x)× 净/买入额(目标 2.13% vs 我们投影 1.68%,
  1.27x)。两者都差,但**量是主因**;而量差又主要来自"同一市场深度"(7 vs 2–3 次成交),
  不是资金不够。目标的总净收益里 REDEEM+CONVERSION 占 34%,这是我们还缺的一块。
- 结论:把 $8k 加到 $80k **不会**缩小差距;提高"同一市场反复成交 + 极端档有界加码"
  才会。c8k 已证明放大资金在悲观结算下翻负。

### 168.6 必须记住的模拟偏差

- 影子成交模型**不模拟队列**,且 tape 87% 是 BUY(SELL 才直接打我方 bid),所以
  **绝对成交率、cycle 快慢的影响都不可全信**;只有小资金实盘能验证。
- 新 arm 的 realized 目前只有 merge,第一次真实 settle 在 **10-22 12Z 后**。
- `final_audit` 10/11 PASS,只差 `batches 6/8`(10-20 UMA 关市慢 4 倍,外部延迟)。

**下一步(不靠加钱):** ①h8c30/h8fs 出稳态读数;②把"守住流动性好的 condition"
做成单变量 arm;③10-22 结算后看 h8s5 的真实 merge+settle;④再决定是否补 conversion。

### 168.7 已上线的对照 arm(2026-10-21 22:2x)

- `shadow_h8c30`:highest+$8k+5股+**cycle 30s** —— 测"重挂速度"。
- `shadow_h8fs`:highest+$8k+5股+**贵腿 size 10** —— 测"极端档加码"。
- `shadow_h8dg`(新):highest+$8k+5股+**min_p_side 0.08** —— 窄口径"死腿过滤",
  只跳过模型判定近乎必死的腿(不是价值门控)。首 cycle 报价 349(对照 h8s5 约 385),
  说明确实滤掉了约 9% 的腿。第一次真实 settle 同样在 10-22 12Z 后。

## 169. 一键上线判定 + 重挂深度实验的早期读数(2026-10-21 22:5x)

**新增 `scripts/readiness.py`**:把 GO_LIVE 的五道硬门聚合成一个 GO/NO-GO:
G1 `final_audit --symmetric-only`、G2 `CONCLUSION=FINAL`、G3 `verdict_preflight`、
G4 `forward_gate --min-age 120`、G5 h8s5 真实 settle 净正;并打印外部 UMA 结算进度。
当前 = **NO-GO**(G1 batches 6/8、G2 工作稿、G4 未到 120h、G5 0 settle;G3 READY)。

**C9(cycle 30s)早期读数**(1.0h,剔除启动后 0.45h,样本少,仅方向性):
- h8c30 同 condition 间隔 **p25 ≈ 22s**,已接近目标的 19s;h8s5 是 124s。
- 说明"缩短 cycle → 成交后更快重挂"这条机制**确实生效**;是否能转成更高 fills/$
  还要等 2–3h 稳态(现在 f/cond 仍只有 1,窗口太短)。

**C10/C11**:h8fs(贵腿 10)、h8dg(死腿过滤)均 <1h,暂不下结论。

## 170. C9/C10/C11 早期横评(2026-10-21 22:5x,样本尚小)

按"股数"而非"笔数"统计(笔数会被大单扭曲),剔除启动 30min:

| arm | age | f/min | merge 利润率 | 成交 <0.1 | 成交 0.1–0.3 | 当前库存 <0.3 |
|---|---:|---:|---:|---:|---:|---:|
| h8s5 基准 | 6.7h | 2.44 | 3.9% | 18% | 15% | 11% |
| **h8c30** cycle30s | 1.1h | **3.12** | 4.0% | 21% | 18% | 6% |
| h8fs 贵腿10 | 0.9h | 3.96 | 4.2% | 14% | 17% | 4% |
| h8dg 死腿0.08 | 0.6h | 7.06* | 4.1% | **0%** | 50%* | **4%** |

\*h8dg 只有 20 股、0.1h 的稳态样本,比例不可当真;但**库存结构**更有意义:
h8dg 开放库存 <0.3 只占 **4%**(h8s5 11%),`<0.1` 归零——死腿过滤确实在把
"最毒的一截"切掉,同时 merge 利润率没有下降(4.1% vs 3.9%)。

**方向性结论(待 4–6h 确认):**
1. **C9 值得上**:cycle 30s 把成交率提高约 28%(2.44→3.12 f/min),merge 利润率不降。
   这是"提高同一市场深度"最直接的一条。
2. **C11 有希望**:死腿过滤把库存毒尾从 11% 压到 4%,且不牺牲 merge 利润率;
   但它把成交集中到 0.1–0.3(这一桶在主盘结算仍是 −8~−15c/股),所以**可能还需要
   把阈值从 0.08 提到 0.12–0.15**,等 h8dg 跑够再定。
3. **C10 暂不显著**:贵腿 size 10 的成交率/利润率与基准同量级,需更长窗口。

## 171. 修实盘一个会"越做越浅"的缺陷:部分成交后没有补单(2026-10-21 23:0x)

`live.reconcile()` 原来只按 `(token, price)` 判断"这档已有单",**忽略剩余数量**。
于是 5 股的单被成交 3 股后,剩 2 股仍被当作"已在场",不会补回 5 股;每次成交都让
实盘挂单变薄,而 shadow 每 cycle 都用全新满额 interval,假设永远满额。
这会造成 **live 深度系统性低于回测**,正好对应目标"同一市场反复成交 7 次"而我们
只有 2–3 次的差距。

**修复**:reconcile 现在读 SDK `OpenOrder.original_size - size_matched` 得到剩余量,
按差额补回目标 size;价格不变的整单不撤不重挂(保留队列优先级)。注意交易所
**最小单 5 股**:
- 差额 ≥ 5 股 → 下**增量单**(保留原单队列位置);
- 差额 < 5 股 → 撤掉剩余小单、重下满额单(否则 <5 股补单会被直接拒)。
新增 3 个单测(5 股部分成交→撤小单重下 5;10 股→增量补 8;满额→不动)。
51 个离线测试全过。

> 这是**实盘执行层**的修正,影子盘无法直接验证收益,但它是 live 与回测口径一致、
> 以及追平目标"深度"的必要条件。上 VPS 前会再跑 `--probe-order` 验证真实下单。

## 172. 新 arm 的结算投影:h8fs 目前最好(2026-10-21 23:0x,早期)

把主盘 900+ 已结算 condition 的分价桶结算率,套到各 arm 当前残余库存
(`settle_projection.py`,已扩到 h8c30/h8fs/h8dg):

| arm | age | merge/天 | merge 利润率 | 残余成本 | 投影结算 | 结算率 | 投影净/天* |
|---|---:|---:|---:|---:|---:|---:|---:|
| h8s5 | 6.9h | 240 | 4.0% | $818 | −$85 | −10.3% | 155 |
| h8c30 | 1.3h | 136 | 3.5% | $371 | −$30 | −8.2% | 106 |
| **h8fs** | 1.1h | 271 | **6.3%** | $335 | **−$11** | **−3.4%** | **260** |
| h8dg | 0.8h | 129 | 3.6% | $243 | −$12 | −4.8% | 117 |
| c8k | 7.5h | 899 | 5.7% | $5,099 | −$666 | −13.1% | 233 |

\*净/天 = merge/天 + 当前残余的一次性投影(上界;不是稳态日收益)。新 arm 年龄短、
merge/天 被启动放大,**只看利润率与结算率两个比值**。

**信号(待 4–6h 确认):**
1. **h8fs(贵腿 10 股)目前最好**:merge 利润率 6.3%(vs 基准 4.0%)、投影结算率
   −3.4%(vs −10.3%)。原因合理:0.9+ 的贵腿结算本身是 **+7.7c/股**,放大它既提高
   配对率又改善残余质量。
2. **h8dg(死腿过滤)** 结算率 −4.8%,确实把毒尾压下去了,但 merge 利润率没提升。
3. **h8c30(cycle30s)** 成交率最高,但 merge 利润率略降(3.5%),净效果要等更久。
4. **所有 arm 的最大亏损桶都是 0.4–0.5(−21c/股)**——这是中价逆向选择,现有三个
   lever 都没直接解决;是下一步要研究的点(可能需要中价库存/报价偏斜)。

**可能的实盘组合(等数据)**:h8fs + h8c30(贵腿加码 + 30s 重挂)可能同时拿到
"深度"和"残余质量";但先保持单变量,等各自 4–6h 稳态再决定。

## 173. 更正:结算亏损不是"只在低价腿",而是**所有价位的未配对残余**(2026-10-21 23:1x)

把主盘 932 个已结算 condition 按"买入腿价"和"桶的 YES 价 p"两种口径拆开
(严格用 payout 反推 winner,不再 50/50 乱分):

**按买入腿价(每股结算 P&L):**

| 腿价桶 | YES | NO |
|---|---:|---:|
| 0.0–0.1 | −5.3c | −6.1c |
| 0.1–0.3 | −9~−14c | −13~−25c |
| 0.3–0.6 | −15~−26c | −10~−26c |
| 0.6–0.9 | −18c(仅150股) | **+1~+11c** |
| ≥0.9 | +7c | +8c |

**按桶的 YES 价 p(两腿合计):**

| p 桶 | 股数 | 结算 P&L | c/股 |
|---|---:|---:|---:|
| <0.2 | 32,652 | −$624 | −1.9c |
| 0.2–0.4 | 26,527 | −$783 | −3.0c |
| 0.4–0.6 | 11,008 | −$604 | −5.5c |
| 0.6–0.8 | 6,034 | −$425 | −7.0c |
| ≥0.8 | 2,825 | −$184 | −6.5c |

**两个关键更正:**
1. **不是"<0.3 便宜腿占 82%"**:按腿价,0.1–0.6 才是主亏区(约 −$3,700);
   按桶价,**每个 p 区间都是负的**(p 越高反而越差)。
2. **结算 P&L 只来自"未配对的残余腿"**——完全配对的部分已经 merge 成 $1,
   不进结算。所以本质是:**配对率不够 → 留下单边残余 → 被逆向选择**,
   而不是"某个价位不能做"。这也解释了为什么目标要死磕 fills/condition(7 次)
   和 176s 内 merge:它在拼命把残余变成配对。

**策略含义(与已有 lever 一致):**
- 提高配对率 r 比"避开某个价格带"更根本。C9(30s 重挂)、C10(贵腿加码)、
  以及刚修的 live 部分成交补单,全部是在提高"第二腿成交"的概率。
- 死腿过滤(0.08)只能切掉 <0.1 的一小截(约 −$461),**不是主药**;别把它当银弹。
- 下一步真正该测的是"提高配对率"的组合,而不是再按价格带切市场。

## 174. 配对率不是差距:h8s5 的 realized r 已经追平目标(2026-10-21 23:1x)

用同一个估计量(`target_r.py`)对 h8s5 与目标做**同龄窗口**对比:

| 窗口(uncensored) | 目标 r | h8s5 r |
|---|---:|---:|
| 0.5h | ~0.50 | **0.540** |
| 1.0h | ~0.50 | **0.528** |
| 2.0h | ~0.50 | **0.506** |

**h8s5 的配对率(0.51–0.54)不低于目标的 ~0.50。** 所以 §173 里"提高配对率"不是
当前的主要缺口——配对速度已经够。

**那差距在哪?**
- 按**股数**的 merge 比例:目标 8,254 / 21,040 = **39.2%**,h8s5 1,694 / 5,364 = **31.6%**
  (差 ~8pp,但两者都有 ~60% 的残余,不是"我们特别差")。
- 真正没验证的是**残余腿到期怎么结算**:目标有 REDEEM 18.8% + **CONVERSION 15.0%**
  把残余变成现金;我们 shadow **没有 conversion**,残余只能等结算。
- 换句话说:配对没问题,**差距在"残余的结算质量 + conversion"**,而这只能由
  **10-22 12Z 的第一次真实 settle** 来回答。

**结论修正:不要再往"提高配对率"上加码**;现有 lever(C9 速度/C10 贵腿加码/
live 补单)的作用是提高**股数级**的配对和残余质量,不是提高 condition 级 r。
下一步等 10-22 结算,再看要不要补 conversion。

## 175. 按当前盘口 mark 残余 + 结算路径彩排(2026-10-21 23:1x)

**按最新盘口 mid 给各 arm 的未结残余定价**(6h book keep,全部可定价):

| arm | 未结 positions | 残余成本 | 盘口 mark | 未实现 | 已实现 | 合计 |
|---|---:|---:|---:|---:|---:|---:|
| h8s5 | 340 | $823 | $713 | **−$111(−13.5%)** | +$66 | **−$45** |
| h8c30 | 135 | $384 | $376 | −$9(−2.3%) | +$6 | −$3 |
| h8fs | 126 | $362 | $355 | −$7(−1.9%) | +$9 | **+$3** |
| h8dg | 95 | $264 | $263 | −$1(−0.2%) | +$5 | **+$5** |

**必须带 caveat**:这是**年龄偏置**的——h8s5 跑了 7h,老仓被市场逆向移动了 7h;
h8dg 只跑了 0.9h,新仓还没来得及变差。所以**不能据此说 h8dg 更好**,只能说
h8s5 的当前账面已经浮亏 −13.5%,而新仓还没暴露。**唯一公平的裁决仍是 10-22 真实结算。**

**结算路径彩排 OK**:`test_settle_rehearsal.py` 对 10-20 的 134 个未结 condition
跑五条独立路径(shadow.settle / reconcile / prereg / cohort_mark / adjudicate),
**五条结果完全一致**(cost $1,293.91 → pay $569.97 → pnl −$723.94)。结算机器没问题,
10-20 一旦 UMA 关市就能正确落地。

## 176. 10-20 为什么慢:16 个**真正未定**的市场(不是单纯提案慢)(2026-10-21 23:2x)

用 `dispute_watch --json` 拿到 157 个未结 condition 的盘口 pYES 分布:

| 状态 | 数量 |
|---|---:|
| 价格已在 0/1 附近(p<0.02 或 >0.98) | 117 |
| 接近 0/1(0.02–0.1 / 0.9–0.98) | 24 |
| **真正未定(0.1–0.9)** | **16** |

那 16 个"真未定"集中在 **最低温** 市场:
Seoul(Incheon) 最低温 11C **p=0.499**、12C 0.147、13C 0.755、14C 0.249;
Tel Aviv 最高温 25C 0.167 / 26C 0.715;London 最低温 10/11/12C 0.39–0.59;
Istanbul 4C/13C;Shenzhen 32C。

**含义:**
- 117 个"已定但没提案"会分批慢慢关市(和 10-19 一样)。
- 但这 **16 个真未定**说明:10-20 不是"代码慢",而是**部分最低温市场本身还没结论**;
  若进入 UMA 争议,按规则最长可拖 **7 天**。
- 所以 `final_audit` 的 `batches 8/8` **有可能晚于 10-27**,要到 **10-28~29 甚至更晚**。
  这仍是外部节奏,无法加速;能做的就是继续盯,并在 10-22 先拿 h8s5 的 settle 真值。

**注意:** 我们实盘候选是 **highest-only**,不碰这些最低温市场;它们拖的是
"主盘 A/B 的历史批次判定",不是 h8s5 的实盘表现。两者要分开看。

## 177. 更正:h8s5 的第一次真实结算不是 10-22,而是 **10-21 cohort**(2026-10-21 23:2x)

查 h8s5 未结仓位的 endDate:

| 到期日 | 未结 position 数 |
|---|---:|
| **2026-10-21** | **121** |
| 2026-10-22 | 195 |
| 2026-10-23 | 25 |

原因:天气市场 `endDate=2026-10-21T12:00:00Z` = **CST 20:00**,而 h8s5 在
16:15 CST 就启动了,所以在 10-21 关市前做了约 3.75h,持有 121 个 10-21 仓位。

**含义:**
- h8s5 的**第一次真实 settle 是 10-21 cohort**(已在 20:00 CST 关市,当前 0/125,
  正在等 UMA),不是之前说的 10-22。预计 **10-22~23** 能看到第一批真值。
- h8s5 是 highest-only,持有的 10-21 仓位都是**最高温**市场,不涉及拖累主盘的
  那 16 个最低温争议市场,所以它的结算大概率比主盘 10-20/10-21 批次快。
- 10-22(195 个)、10-23(25 个)随后陆续结算。

## 178. 深挖目标地址(2):桶位选择、pair 经济学、以及"它其实不是配对策略"(2026-10-21 23:3x)

用户要求"仔细检查借鉴目标地址,看还有什么可优化"。重跑 10-12 16:00→10-13 12:22
连续块(19.8h,5,358 笔)的**按桶 YES 价**口径:

### 178.1 目标只在"低 YES 价"桶里做,且从不碰 YES>0.7

按成交股数的桶 YES 价分布:

| 桶 YES 价 | 目标占比 | 我们 h8s5 | h8dg |
|---|---:|---:|---:|
| <0.1 | **37%** | 27% | 11% |
| 0.1–0.3 | **32%** | 26% | 38% |
| 0.3–0.5 | 23% | **31%** | 34% |
| 0.5–0.7 | 8% | **13%** | 14% |
| 0.7–0.9 | **0%** | 1% | 3% |
| ≥0.9 | **0%** | 2% | 0% |

**目标 70% 的股数在 YES<0.3,0% 在 YES>0.7。** 这意味着它**从不买"便宜 NO"**
(便宜 NO 只出现在高 YES 桶),它的残余永远是"便宜 YES(下行有界)+ 贵 NO(高胜率)"。
我们则在 0.3–0.7 超配,还买了 3% 的 YES>0.7(留下便宜的毒 NO)。

### 178.2 pair 经济学:目标的 edge 集中在最便宜的桶

按桶 YES 价统计两腿 pair cost(仅在双腿都成交的 condition 上):

| 桶 YES 价 | 目标 mean | <$1 占比 | 我们 h8s5 mean | <$1 占比 |
|---|---:|---:|---:|---:|
| <0.1 | **0.964** | **93%** | 0.975 | 100% |
| 0.1–0.3 | 0.977 | 68% | **0.958** | 100% |
| 0.3–0.5 | 0.994 | 59% | **0.963** | 98% |
| 0.5–0.7 | **1.012** | 54% | **0.967** | 89% |

**目标在 <0.1 桶的 pair cost 最好(93% 锁正价差,均 +3.6c);越往高价越差,0.5–0.7
均值已 >1(负价差)。** 我们的 pair 经济学反而在 0.1–0.7 更好(更严的 pair-cap),
但我们在"edge 最好的 <0.1 桶"占比不如目标。

### 178.3 最重要的更正:**目标不是"配对+merge"策略**

| 指标 | 目标 | h8s5 |
|---|---:|---:|
| 双腿都成交的 condition 股数占比 | 74% | 81% |
| merge 股数 / 总成交股数 | **22.5%** | 31.9% |
| 双腿 condition 的 merged/both | 30% | 39% |
| 双腿 condition 的 \|yes−no\| 中位 | **17.9 股** | 5.0 股 |
| 两腿等量的 condition | 4/295 | 14/193 |

**目标的两腿严重不对称(中位差 17.9 股),merge 率只有 22.5%——比我们还低。**
它不是靠"把两腿配平后 merge";它是**大量买入、只 merge 能配的部分,把 70%+ 的
残余当作一个方向性组合持有到 REDEEM / CONVERSION**。它的 +$38.2K 里,REDEEM 18.8%
+ CONVERSION 15.0% 是重要来源。

所以"我们残余太多"不是问题——**问题是我们残余的'成分'不如它**:它残余是低 YES 桶的
便宜 YES + 贵 NO(两端都有利),我们残余里有 12% 是高 YES 桶的便宜 NO(几乎必亏)。

### 178.4 CONVERSION 是事件级的

373 笔 CONVERSION 的 `conditionId` 与任何 TRADE **0 重叠**,但 `eventSlug` 100% 重叠
——它是 **neg-risk 事件级转换**(把一组 NO 仓位换成 YES/现金),不是单市场操作。
规模中位 5 股、p90 15。**我们的 shadow 完全没有这一层**,这是结构性缺口。

### 178.5 可执行的优化(按证据强度)

1. **C12:加 YES 价上限 0.7** —— 已实现 `--max-yes-mid 0.7`,并上线 `shadow_h8y7`
   (第 21 个 arm)。直接照抄目标"0% 高于 YES 0.7",切掉最毒的便宜 NO 残余。
2. **向 <0.3 桶倾斜**(目标 70% vs 我们 53%):下一步可测 `--max-yes-mid 0.5` 或在
   quote 排序里给低 YES 桶加权。
3. **CONVERSION(事件级)**:规模上去、资金受限后补,能显著提高残余回收。
4. **入场价逆向选择**:h8s5 残余按盘口 mark 是 −13.5%,说明我们**买在了 fair 之上**
   ——这是队列/速度问题,靠 live 补单修复 + C9(30s 重挂)解决,不是换桶能解决的。

## 179. 目标的钱到底从哪来(3):**它的"做市"本身不赚钱,赚的是残余兑付 + conversion**(2026-10-21 23:4x)

把目标 19.8h 连续块按 condition 拆现金流的**关键分解**:

| 分组 | conditions | buy | merge | redeem | conv | net |
|---|---:|---:|---:|---:|---:|---:|
| **本块内买入的** | 546 | $14,357 | $11,968 | $632 | — | **−$1,757** |
| 只兑付(块前持仓) | 53 | $0 | $0 | $2,779 | — | **+$2,779** |
| 事件级 CONVERSION | — | — | — | — | ~$2,723 | +$2,723 |

**结论(注意口径):** 上面的 merge/redeem/conv 是"把持仓变成现金"的**清算流入**,
不等于利润;真实利润 = 清算流入 + 期末残余价值 − 买入成本。按这个口径:
- 窗口内"买入+merge"这一层,merge 收益只有 **≈+$48**(0.4% × $11,968),基本打平;
  若把残余按成本计,本窗口净现金 +$3,823 − 残余成本 ~$4,000 ≈ **打平/微亏**。
- 所以目标的 +$38.2K 生命周期收益,来自**长期累积的残余仓位到期兑付/转换时的
  有利价差**,不是某个窗口的做市价差。
- 换句话说:**它的"做市"只是获客/建仓手段,真正的 alpha 在'买入的尾巴最终值多少'。**

它的 merge 回收率 = merge USDC / buy USDC = **83.4%**;我们 h8s5 = **70%**(7.6h)。
差 ~13pp,意味着我们每买 $1 只有 $0.70 通过 merge 收回,残余更多。
(注:这个比值受"期初库存"影响,目标连续运行、有大量存量可 merge;我们新盘从 0 起,
会随年龄上升,不能直接当永久差距。)

**这对策略的含义(重要):**
- 不要把"做市价差"当成利润来源——目标自己这一层都是亏的。
- **真正的引擎是"把有利的残余拿住到期 + conversion"**:目标残余是低 YES 桶的
  **贵 NO(卖尾部保险)**,大概率兑付 $1;偶尔的便宜 YES 只是有界小亏。
- 所以我们该优化的是**残余成分 + conversion**,不是继续抠 1 tick 价差。

**已上线的剂量实验**:`shadow_h8f20` = h8s5 + **贵腿 size 20**(目标便宜腿 p90≈20)。
与 h8fs(size 10)、h8s5(size 5)构成 5/10/20 的剂量-反应,检验"加大尾部保险仓位"
是否把 merge 回收率和残余质量拉向目标。

## 180. 用**真实结算结果**做的事后策略评估:只有 YES 0.1–0.3 桶是赚的(2026-10-22 00:0x)

不看影子模型,直接拿主盘 1,202 个 condition 的**真实 realized(merge+settle)**,按
**入场时的桶 YES 价**分组:

| 入场桶 YES 价 | conds | 买入$ | 真实 P&L | ROI | 每 cond |
|---|---:|---:|---:|---:|---:|
| <0.1 | 336 | $5,279 | +$6 | **0.1%** | +$0.0 |
| **0.1–0.3** | **462** | **$16,662** | **+$509** | **+3.1%** | +$1.1 |
| 0.3–0.5 | 227 | $7,168 | −$339 | −4.7% | −$1.5 |
| 0.5–0.7 | 103 | $3,364 | −$44 | −1.3% | −$0.4 |
| **0.7–0.9** | 45 | $1,356 | **−$447** | **−32.9%** | −$9.9 |
| ≥0.9 | 29 | $352 | −$27 | −7.6% | −$0.9 |
| 合计 | 1,202 | $34,182 | −$342 | −1.0% | |

**结论(强证据):**
1. **唯一赚钱的桶是 YES 0.1–0.3(+3.1%),而且它吃掉一半资金($16.7k/$34k)。**
2. **YES 0.7–0.9 是灾难(−32.9%)**——高 YES 桶里我们买的便宜 NO 几乎必亏,
   单这一档就 −$447,比全书总亏(−$342)还大。
3. 若只做 <0.3,主盘从 **−$342 变成约 +$515**(+$857 摆动);0.3 以上全部应砍。

这与目标"70% 在 YES<0.3、0% 在 >0.7"的方向一致,但**我们的数据比目标更极端:
0.3 以上就该停**。已上线 `shadow_h8y3`(`--max-yes-mid 0.3`)做单变量验证。

**注意**:这是"在已成交 condition 上按入场价分组"的事后归因,不是完整回测;但它用的是
**真实结算**,比影子模型可信,且过滤条件(桶 YES 价)在入场时可知,是可执行的前置规则。

## 181. 稳健性 + 逐腿拆解:robust 的只有"别做 YES>0.7",0.1–0.3 甜区其实很吵(2026-10-22 00:0x)

### 181.1 分 cohort 看,桶位 edge 很不稳
按结算日分组的 ROI:

- **0.7–0.9:8 个 cohort 里 7 个负**(−5%/−100%/−100%/−18%/+14%/−61%/−100%/−100%)→ **稳健地坏**。
- 0.1–0.3:+8.5%/−1.1%/+4.8%/−8.8%/+6.9%/−3.7%/+6.9%/+0.6% → **均值略正但方差大**,
  不是稳定甜区。
- <0.1、0.3–0.7 同样正负交错。

**结论:aggregate 的"0.1–0.3 +3.1%"不能当稳定 alpha;唯一稳健的是"避开 0.7–0.9"。**

### 181.2 逐腿拆解残余(用残余成本,不是总买入):灾难在"高 YES 桶的便宜 NO"
| 桶 YES | YES 腿 ROI | NO 腿 ROI |
|---|---:|---:|
| <0.1 | −87.9%(彩票,有界) | **+8.6%(好保险)** |
| 0.1–0.3 | −60.1% | −16.6% |
| 0.3–0.5 | −48.6% | −39.0% |
| 0.5–0.7 | −29.5% | −37.7% |
| **0.7–0.9** | +35.0% | **−91.5%(−$510)** |
| ≥0.9 | +8.0% | −100%(−$40) |

**两条硬结论:**
1. **唯一稳定赚钱的残余腿是"NO on YES<0.1"(NO>0.9)**,+8.6%——这是"卖最保险的尾部保险"。
2. **"NO on YES 0.7–0.9"(便宜 NO)是 −91.5% 的灾难**;砍掉它就砍掉了全书最大的单点亏损。

### 181.3 目标的时间行为:不提前收手,固定 size 到关市
目标成交距关市:中位 14h、p25 6.3h;最后 6h 仍有 982 笔、最后 2h 372 笔;
size 在各时间段都稳定在 5–5.8 股。**它不做"临近结算减仓/停手",而是恒定 size 持有到结算。**
所以"到期前收手"不是它赚钱的原因;持有到兑付才是策略的一部分。

**对优化的含义:**
- **`max_yes_mid=0.7`(h8y7)是稳健、有据的一刀**;`0.3`(h8y3)更激进且 edge 很吵。
- 更精细的一刀是 **NO 报价下限 0.9**(只买 NO≥0.9 的"最保险保险"),但这会把量砍得很小,
  需要单独 arm 验证。

## 182. 2 天 tape 回测:max-YES 0.7 几乎免费,0.3 会砍半量并降低配对(2026-10-22 00:0x)

`backtest_fillmix.py --days 2`(fill_model 反事实,绝对 r 偏高,只看**相对**):

| 配置 | fills | fills/bkt/h | r_all |
|---|---:|---:|---:|
| highest wide(≤0.97) | 71,515 | 2.393 | 0.870 |
| **highest y≤0.7** | 68,231 | 2.283 | **0.870** |
| highest y≤0.5 | 58,466 | 1.956 | 0.860 |
| highest y≤0.3 | 37,102 | 1.241 | **0.808** |

- **y≤0.7:只掉 4.6% 的成交,配对率完全不变** → 几乎免费的稳健优化(h8y7)。
- y≤0.5:掉 18% 成交,配对率略降。
- **y≤0.3:掉 48% 成交,配对率从 0.870 降到 0.808** → 代价很大(h8y3 只能当探索)。

**结论:稳健、低代价的一刀是 `max_yes_mid=0.7`;0.3 会把量砍半且伤配对。**
这和 §181 的"唯一稳健的是避开 YES>0.7"一致。

## 183. 重要更正:merge 回收率的"70% vs 83%"是**启动瞬态**,稳态下我们 ~100%+(2026-10-22 00:0x)

把 h8s5 的 merge 回收率按时间窗口拆开(buy USDC 是窗口内买入,merge USDC 是窗口内 merge):

| 窗口 | buy$ | merge$ | 回收率 |
|---|---:|---:|---:|
| 0–2h(启动建仓) | $1,393 | $556 | **40%** |
| 2–4h | $570 | $559 | **98%** |
| 4–6h | $431 | $497 | **115%** |
| 6–8h | $151 | $174 | **115%** |
| 累计 0–8h | $2,545 | $1,786 | 70% |

**关键:累计 70% 完全是被启动期(0–2h,40%)拖低的;进入稳态后(2h 起)回收率是
98%–115%。** >100% 是因为在用前一段的库存 merge。

**含义:**
1. §179 说的"我们 70% vs 目标 83%"**不是真实差距**——那是拿我们的启动瞬态比目标的
   长期稳态。**稳态下我们的回收率反而比目标高。**
2. 残余($823)不是"每天新增的亏损",而是**一次性工作库存**;稳态下 buy≈merge,
   库存基本不增长。
3. 所以策略经济性 = **merge 利润率 × 周转 − 工作库存的一次性结算损益**。
   只要 merge 利润率稳住、库存结算不太差,长期就是正的——这正是目标能赚钱的结构。

**对所有新 arm 的提醒:merge 回收率在 <2h 的读数一律不可比,必须等 ≥4h 稳态。**

## 184. 事后策略评估(真实 P&L):唯一正的累计过滤是 **YES<0.3**(2026-10-22 00:0x)

对 932 个已结算 condition,按**入场桶 YES 价**过滤,累加**真实 merge+settle P&L**:

| 过滤 | conds | 买入$ | P&L | ROI |
|---|---:|---:|---:|---:|
| YES<0.1 | 261 | $4,342 | −$54 | −1.3% |
| YES<0.2 | 454 | $10,596 | −$12 | −0.1% |
| **YES<0.3** | **610** | **$17,557** | **+$131** | **+0.7%** |
| YES<0.4 | 719 | $21,216 | −$36 | −0.2% |
| YES<0.5 | 800 | $23,960 | −$269 | −1.1% |
| YES<0.7 | 879 | $26,692 | −$340 | −1.3% |
| 全部 | 932 | $28,176 | −$815 | −2.9% |

单桶:0.1–0.2 **+0.7%**、0.2–0.3 **+2.1%**、0.3–0.4 −4.5%、0.4–0.5 −8.5%、
**0.7–1.0 −32.0%**。

**结论:**
1. **`YES<0.3` 是唯一 ROI 为正的累计过滤(+0.7%),把全书从 −$815 拉到 +$131。**
2. 0.3 以上全负,0.7+ 是灾难。
3. **代价**:2 天 tape 回测显示 ≤0.3 掉 ~48% 成交(§182)。所以是"**高 ROI、低绝对量**"的
   取舍;目标走的是"薄利、高量、残余有利"的路线。

**这对"达到/超越"的含义:** 如果我们资金有限、要正 ROI,`YES<0.3`(h8y3)是事后最优;
如果要像目标那样做绝对量,就得保留更多桶但把残余质量做上去。两条路都要用 10-21/10-22
真实 settle 验证。**h8y3 从"探索"升级为"ROI 最优候选"**,与 h8y7(保量)、h8best(组合)
一起跑。

## 185. 只保留最高温后,唯一赚钱的仍是 YES 0.1–0.3(+1.5%);最低温全负(2026-10-22 00:1x)

把主盘 932 个已结算 condition 用 universe_hist 映射回 slug,拆 highest/lowest:

**HIGHEST(我们的实盘universe,占 97% 量):**
| 桶 YES | conds | buy$ | 真实 P&L | ROI |
|---|---:|---:|---:|---:|
| <0.1 | 232 | $4,065 | −$52 | −1.3% |
| **0.1–0.3** | **337** | **$13,001** | **+$197** | **+1.5%** |
| 0.3–0.5 | 183 | $6,329 | −$385 | −6.1% |
| 0.5–0.7 | 72 | $2,652 | −$51 | −1.9% |
| **0.7–0.9** | 30 | $1,156 | **−$399** | **−34.5%** |
| ≥0.9 | 8 | $149 | −$25 | −17.0% |
| 合计 | 872 | $27,352 | −$716 | −2.6% |

**LOWEST:所有桶全负,合计 −12.0%**(印证 highest-only 是对的)。

**结论:**
1. **在 highest-only 里,唯一赚钱的桶是 YES 0.1–0.3(+1.5%),占一半资金($13k/$27k)。**
2. 0.7–0.9 是 −34.5% 的灾难;0.3 以上全负。
3. **纯甜区 = YES 0.1–0.3**;`<0.1` 对我们略负(−1.3%),但目标在 <0.1 是赚的(执行差异)。

**策略含义:** 资金有限要正 ROI → **YES 0.1–0.3**;这比 h8y3(0.03–0.3,含略负的 <0.1)
更纯。已把这一档记为"甜区候选",等 h8y3/h8best 稳态数据后决定是否再加一个
`min_mid=0.1, max_mid=0.3` 的纯甜区 arm。

## 186. <0.1 桶为什么我们亏、目标赚:我们残余是"彩票 YES",fav_size 把它翻成"保险 NO"(2026-10-22 00:1x)

看未结残余的**股数**构成(按桶 YES 价分):

| arm | <0.1 桶 YES 股数/成本 | <0.1 桶 NO 股数/成本 |
|---|---:|---:|
| h8s5 | **522 股 / $56** | 148 股 / $132 |
| h8fs(fav10) | 108 股 / $7 | **177 股 / $164** |
| h8f20(fav20) | 26 股 / $2 | **34 股 / $32** |

**关键机制:**
- h8s5 在 <0.1 桶持有 **522 股便宜 YES(彩票,88% 归零)** vs 只有 148 股 NO(保险)。
  按股数严重偏"彩票"→ 结算亏($56 的 YES 基本全损)。
- `fav_size`(把 >=0.9 腿放大)在 <0.1 桶正好放大 **NO(保险)**:h8fs 变成 NO 177 股 > YES 108 股;
  h8f20 更极端(NO 34 vs YES 26)。**把"彩票仓"翻成"保险仓"。**
- 这与 §181 的逐腿结果一致:NO on <0.1 是 +8.6%(好保险),YES on <0.1 是 −87.9%(彩票)。

**结论:**
1. **<0.1 桶能不能赚,取决于残余是"保险 NO"还是"彩票 YES"。** 目标偏保险(它买 NO 1956 笔 > YES 1406 笔),所以赚;我们偏彩票,所以亏。
2. **`fav_size` 是纠正这个的正确杠杆**(只放大 >=0.9 腿,不放大 0.7–0.9 的毒 NO)。
3. 因此组合 `max-YES 0.7 + fav_size 10 + cycle30`(h8best)在机制上是对的:
   - <0.1:靠 fav_size 变保险仓;
   - 0.1–0.3:正常做市吃 merge;
   - >0.7:靠 max-YES 砍掉毒 NO。

**下一步:** 等 h8fs/h8f20/h8best 跑够 ≥4h,看 <0.1 残余是否真的变成"保险主导"、
以及结算投影是否转正。

## 187. 结算投影排名:h8fs(fav_size 10)的残余最干净(−2.2%),h8s5 最差(−9.8%)(2026-10-22 00:1x)

用主盘 900+ 已结算 condition 的分价桶结算率,套到各 arm 当前残余:

| arm | 残余成本 | 投影结算 | 结算率 |
|---|---:|---:|---:|
| **h8fs(fav10)** | $515 | −$11.5 | **−2.2%** |
| h8f20(fav20) | $153 | −$5.7 | −3.7% |
| h8y3(≤0.3) | $37 | −$1.4 | −4.0%* |
| h8dg(dead-leg) | $355 | −$20.4 | −5.8% |
| h8c30(cycle30) | $431 | −$29.5 | −6.8% |
| h8s5(基准) | $834 | −$81.9 | **−9.8%** |
| h8y7(≤0.7) | $159 | −$17.8 | −11.3%* |
| c8k | $5,342 | −$701.6 | −13.1% |

\*残差小、噪声大,不可当定论。

**结论:h8fs(fav_size 10)的残余质量明显最好(−2.2% vs 基准 −9.8%)**,与 §186 的
"fav_size 把 <0.1 彩票仓翻成保险仓"机制一致。这是目前最有希望的实盘候选。
h8f20 更激进但略差(−3.7%),说明 fav_size 不是越大越好,10 附近可能最优。

**下一步:等 h8fs 跑够 ≥4h,再核对它的 merge 利润率、fills/min、残余成分是否稳定;
若稳定,`fav_size 10` 应进入最终实盘配置。**

## 188. 粗略 net/day 排名(早期,噪声大):h8dg/h8c30/h8fs 都高于 h8s5(2026-10-22 00:1x)

`net/day ≈ 稳态 merge/天 + 一次周转的结算投影`(粗估,新 arm 的 merge/天受启动放大):

| arm | age | merge/天 | merge 利润率 | 结算投影 | net/天* |
|---|---:|---:|---:|---:|---:|
| h8dg | 1.9h | 227 | 5.4% | −20 | **206** |
| h8c30 | 2.3h | 204 | 4.6% | −30 | 174 |
| h8fs | 2.1h | 176 | 4.4% | −12 | 164 |
| h8s5 | 7.9h | 226 | 4.1% | −82 | 144 |
| h8f20/h8y7/h8y3/h8best | <0.5h | — | — | — | 太年轻 |

**方向(待稳态确认):三个优化 arm 的粗估 net/day 都高于基准 h8s5**,尤其 h8dg(dead-leg)
和 h8c30(cycle30)。但新 arm 的 merge/天被启动放大,这个排名**只能当方向,不能当定论**。

**必须等 ≥4h 再用同一"稳态窗口"重算**,否则会重犯 §183 的启动瞬态错误。

## 189. 目标**不做库存再平衡**:它反而在"已经持有的一侧"继续加仓(69% 量)(2026-10-22 00:1x)

按每笔成交前的 running inventory,判断它买的是"欠配侧(lagging)"还是"已超配侧(leading)":

| 买入方向 | 笔数 | 均 size | 中位 |
|---|---:|---:|---:|
| **leading(已持有那侧)** | **3,305** | 5.55 | 5 |
| lagging(欠配那侧) | 1,454 | 4.79 | 5 |
| neutral(平) | 599 | 5.48 | 5 |

**69% 的成交量买在"已经持有的一侧"**——目标**不做配对再平衡**,而是让仓位越积越偏。

**这解释了两件事:**
1. 为什么它两腿极不对称(中位 |yes−no| 17.9 股)、merge 率只有 22.5%——它根本不追求配平。
2. 为什么它能"长 NO 保险":在低 YES 桶,零售买便宜 YES(彩票),目标接的是 NO 保险;
   一旦开始积累 NO,它就继续加 NO(leading),把保险仓做大。

**我们相反:quote_engine 有 inventory 再平衡(`if iy>inn: y_sz*=0.5; if inn>iy: n_sz*=0.5`),
会**缩小已经持有的一侧**——在 <0.1 桶等于**阻止我们积累保险 NO**,结果我们留下的是
522 股彩票 YES vs 148 股保险 NO(§186),正好做反了。

**`fav_size` 之所以有效**:它在再平衡 shrink 之后执行 `n_sz=max(n_sz,fav_sz)`,
**把保险侧重新放大**,绕过再平衡。h8fs 的 <0.1 已翻成 NO 177 > YES 108。

**可执行的下一步:** 测试"保险侧不再平衡"(或更强 fav_size),让 <0.1 桶的 NO 保险
能像目标那样持续累积;h8f20(fav20)就是这个方向的更强剂量。

## 190. 关键结论:**按每美元换手,我们已经比目标好 2–3 倍;差的是"量"不是"效率"**(2026-10-22 00:1x)

| arm | buy/天 | merge/天 | merge 利润率 | 结算投影 | net/天 | **net/换手** |
|---|---:|---:|---:|---:|---:|---:|
| h8s5 | $6,359 | $227 | 4.1% | −$81 | $146 | **2.3%** |
| h8fs | $8,429 | $172 | 4.4% | −$11 | $161 | **1.9%** |
| h8dg | $6,221 | $220 | 5.3% | −$20 | $200 | **3.2%** |
| h8c30 | $6,203 | $200 | 4.5% | −$31 | $169 | 2.7% |
| **目标** | ~$40,000 | — | 0.4%(pair) | — | **~$384** | **0.96%** |

**核心结论:**
1. **目标 net/换手 = 0.96%;我们的 h8 系列是 1.9%–3.2%,比目标高 2–3 倍。**
2. 目标 net/天($384)比我们高,只是因为它的**换手是我们的 5–6 倍**($40k vs $6–8k)。
3. **我们不是效率不够,是"没把资金/规模铺开"。**

**这意味着"达到甚至超越"的路径很清楚:**
- h8s5 的工作库存只有 ~$830(占 $8k 的 10%)→ **有 ~10x 资金头寸没用上**。
- 在已验证的盈利配置(h8fs/h8dg/h8best)里**放大 size**(5→10→20),换手可翻 2–4 倍,
  按 1.9%–3.2% 的 net/换手,**绝对收益就能追上甚至超过目标的 $384/天**。
- 风险:残余和结算风险也线性放大;所以要先小步放大,并用真实 settle 验证。

**这比"继续抠 1 tick"重要得多:下一步应该测 size 放大(在 ≤0.7 + fav_size 配置上),
而不是再改报价逻辑。**

## 191. 稳态横评(≥2h):**fav_size 才是关键,cycle30 单独不改善残余**;h8fs 领先(2026-10-22 00:1x)

| arm | age | f/min | merge 利润率 | merge 回收* | <0.1 残余 YES/NO 股 | 结算率 |
|---|---:|---:|---:|---:|---:|---:|
| **h8fs(fav10)** | 2.2h | **2.45** | 4.4% | 47%* | **113 / 173(保险主导)** | **−2.3%** |
| h8dg(dead-leg) | 2.0h | 2.15 | **5.3%** | 66% | 36 / 65(保险) | −5.7% |
| h8c30(cycle30) | 2.4h | 2.27 | 4.7% | 72% | **127 / 58(彩票主导)** | −7.4% |
| h8s5(基准) | 8.0h | 2.14 | 4.1% | 86% | **522 / 148(彩票主导)** | −9.7% |

\*merge 回收仍受年龄影响(h8fs 2.2h,会继续上升)。

**关键结论:**
1. **`fav_size` 是决定性杠杆**:h8fs/h8dg 的 <0.1 残余变成"保险主导"(NO>YES),
   结算率 −2.3%/−5.7%;而 **h8c30(只改 cycle30、无 fav_size)仍是"彩票主导"
   (YES 127 > NO 58),结算 −7.4%** → **cycle30 单独不能改善残余质量。**
2. **h8fs(fav10)目前领先**:保险主导 + 最高 f/min(2.45)+ 好利润率(4.4%)+ 最好结算率(−2.3%)。
3. h8dg 利润率最高(5.3%)、也保险主导,但 f/min 略低、结算率稍差。

**策略收敛方向:实盘配置 = highest-only + max-YES 0.7 + fav_size 10 + 5 股;
cycle30 可选(提量,但不解决残余)。等 h8fs 到 4h 再最终确认。**

## 192. 别盲目照抄目标的 size:它在 <0.1 桶其实是"YES/NO 大致平衡"(2026-10-22 00:2x)

目标按桶 YES 价 × 腿的**单笔 size**:

| 桶 YES | YES 笔数/均值/中位 | NO 笔数/均值/中位 |
|---|---:|---:|
| <0.1 | 586 / 9.3 / 5 | 821 / 6.2 / 7 |
| 0.1–0.3 | 883 / 4.4 / 5 | 1192 / 5.1 / 5 |
| 0.3–0.5 | 557 / 4.3 / 5 | 950 / 4.3 / 5 |
| 0.5–0.7 | 126 / 4.5 / 5 | 243 / 4.1 / 5 |
| >0.7 | 0 | 0 |

- <0.1 桶:**YES 586 笔×9.3≈5,450 股,NO 821 笔×6.2≈5,090 股 → 大致平衡**
  (它单笔把彩票 YES 下得更大,但 NO 笔数更多,总量打平)。
- **所以目标不是"保险重仓",而是"两端都下、总量打平"。** 它靠执行(队列/速度/merge)
  把平衡的组合做成正收益。

**对我们的含义:**
- 我们 h8s5 的 <0.1 是 **522 YES vs 148 NO(严重彩票偏)**——这是我们亏的根因。
- `fav_size` 把我们翻成 NO 偏(h8fs 113 YES vs 173 NO),**这是"纠偏",不是照抄目标**;
  对我们有效,但不要误以为目标也是这么做的。
- **结论:size 结构要按"我们自己的残余偏差"来调,不能照抄目标的 size 分布。**

## 193. 逆向选择(pickoff)横评:优化 arm 明显低于基准(2026-10-22 00:2x)

pickoff = 成交后 10 分钟内 mid 逆向移动 >1c 的成交占比(越低越好)。这是**逐笔指标,
不受年龄影响**:

| arm | fills | pickoff(10m) |
|---|---:|---:|
| h8s5(基准) | 1,244 | **32%** |
| h8fs(fav10) | 336 | **27%** |
| h8dg(dead-leg) | 284 | 28% |
| h8c30(cycle30) | 386 | 28% |
| h8y7(≤0.7) | 147 | 29% |
| h8y3(≤0.3) | 49 | **26%** |
| h8f20(fav20) | 128 | 29% |
| h8best | 82 | 37%*(n=41,噪声) |

**结论:所有优化 arm 的 pickoff 都低于基准(26–29% vs 32%)。**
- **fav_size(27%)和 cycle30(28%)都能降低逆向选择**——fav_size 让残余偏保险,
  cycle30 让陈旧报价更快被撤/重挂。
- 这从"逐笔成交质量"维度再次支持:h8fs / h8c30 / h8y3 是更好的执行。
- h8best 的 37% 是 41 笔噪声,不能当定论。

## 194. 盘口深度支持"放大 size":63% 的桶两腿都有 ≥10 股,50% 有 ≥20 股(2026-10-22 00:2x)

对 240 个可报价 highest-temp condition 统计最优买价上的挂单深度:

| | p10 | p25 | median | p75 | p90 |
|---|---:|---:|---:|---:|---:|
| yes_bid_sz | 5 | 26 | **112** | 170 | 262 |
| no_bid_sz | 5 | 10 | **45** | 145 | 201 |

两腿同时满足深度的比例:
- ≥5 股:**97%**
- ≥10 股:**63%**
- ≥20 股:**50%**
- ≥50 股:33%

**结论:盘口深度足以支撑把 size 从 5 放大到 10(63% 的桶),甚至 20(50% 的桶)。**
这从"可执行性"维度支持 §190 的"放大 size 追平/超过目标绝对收益"的路径。
(注意:这是最优买价深度;我们 improve 1 tick 后深度可能略薄,真实冲击仍需实盘验证。)

## 195. 参考地址真实盈亏：资料页 +$39.65K 是 realized-only，计入未平仓尾巴后是 **−$57.1K**(2026-10-22 01:0x)

**这是对前面所有“目标赚钱”结论的总更正。** Polymarket 资料页当前
`headlinePnl = $39,650.93`、volume `$4,283,905`、trades `32,083`；但页面自己的
tooltip 明确写着：**“Profit/loss here includes only realized gains and losses.
Unrealized gains and losses on open positions aren't included.”**
用 `data-api /positions` 拉全量未平仓仓位（API 上限 10,500 个），逐仓计算：

```
真实总账 = Σ realizedPnl + Σ cashPnl
```

| 入场 YES 价桶 | 仓位数 | 初始成本 | 已实现 | 浮动 | 净盈亏 |
|---|---:|---:|---:|---:|---:|
| **0.0–0.1** | 9,305 | $94,387 | +$26,348 | −$92,564 | **−$66,217** |
| **0.1–0.2** | 622 | $9,867 | +$19,525 | −$9,711 | **+$9,814** |
| **0.2–0.3** | 307 | $7,958 | +$9,981 | −$7,636 | **+$2,345** |
| 0.3–0.4 | 161 | $5,229 | +$4,510 | −$5,047 | −$537 |
| 0.4–0.5 | 77 | $3,330 | +$1,698 | −$3,172 | −$1,474 |
| 0.5–0.6 | 23 | $1,172 | +$249 | −$1,113 | −$864 |
| 0.6+ | 5 | $272 | +$30 | −$219 | −$189 |
| **合计** | **10,500** | **$122,215** | **+$62,340** | **−$119,462** | **−$57,122** |

- 仓位构成：**10,478 YES / 22 NO**；10,114 个已可赎回但当前价值≈0 的 YES 尾巴。
- **把仓位按 redeemable 拆开，亏损全部在已结算的输腿：**
  - 未结算（active）370 仓：成本 $4,865，当前 $2,728，已实现 +$2,180，
    浮动 −$2,137，**净 +$43（约等于零）**；其中 358 YES / 12 NO。
  - 已可赎回（resolved）9,628 仓：成本 $112,474，当前 $0，已实现 +$56,281，
    浮动 −$112,474，**净 −$56,193**；其中 9,618 YES / 10 NO。
  - 含义：它的“做市”本身约打平；**累计亏损全部是结算后没价值的 YES 输腿**。
    这不是一次性回撤，而是策略结构：NO 赢腿被 redeem 拿走现金，YES 输腿留在钱包。
- 到期月：2026-09 净 −$32,180；2026-10 净 −$24,940。不是偶发单月。
- 当前 leaderboard：**今日 PnL −$492，今日量 $28,645**。
- **执行本身不是问题**：最近 7.7h 的 2,283 笔成交，1,852 笔能对上当时盘口；
  相对 mid 的平均入场 edge = **+1.94¢/股**（中位 +1.92¢，仅 18.5% 为负），
  说明它确实在赚价差。`<0.1` 桶的入场 edge 只有 +1.0~1.4¢，却要承担
  90%+ 归零的 YES 尾巴——**低 edge + 高尾险**才是亏损根源。
- 之前的 +$38.2K / $4M 来自 realized/merge 口径，**没有扣掉未平仓 YES 尾巴**；
  这正是“做市价差看起来赚钱、结算把利润全吐回去”的典型。
- 可复现：`python3 scripts/target_pnl.py --json /tmp/target_pnl.json`。

**策略含义（决定性）：**
1. **不要以它的成交量/仓位规模为目标**；它是负 EV 的铺量机器。
2. 它唯一净正的是 **YES 0.1–0.3**（与我们 932 个已结算 condition 的结论一致）。
3. 我们的 h8s5 也有同样的 `<0.1` YES 尾巴（当前快照：YES 361 股 vs NO 保险 210 股），
   必须用 `min_yes_mid` 硬切；`fav_size` 只是把尾巴翻成保险，还不够彻底。

## 196. CONVERSION 的链上真相：公平价值中性，不是利润来源(2026-10-22 01:0x)

`scripts/target_conversions.py` 解码了目标 373 笔 CONVERSION 的全部 tx：

- 373 笔全部走 `NegRiskCtfCollateralAdapter.convertPositions(marketId,indexSet,amount)`。
- **354/373 是 popcount=2**（两个桶），18 笔 popcount=3，1 笔 popcount=4。
- 转换的桶集中在事件中部（index 4–8），通常是相邻温度档：
  `(5,7)` 55 次、`(4,6)` 39 次、`(5,6)` 37 次、`(4,7)` 25 次。
- 真实现金 = `(popcount−1) × amount`；总现金 $2,723，与 API usdcSize 一致。
- 合约恒等式：把 k 个桶的 NO 换成“其余桶的 YES + (k−1) 美元”。
  期望价值严格等于原来的 k 个 NO（`ΣNO = Σ_{j∉S}YES + k−1`），
  **没有 alpha，只是把集中 NO 仓位换成现金 + 分散 YES 的调仓工具。**
- 目标在事件生命周期中段（中位距结束约 26h）反复做 5 股级别的转换，
  更像资金回收/库存重置，不是结算套利。

**含义：** 我们资本利用率只有 ~10%，不需要优先做 conversion；
先把 YES 尾巴切掉，比补 conversion 重要一个数量级。

## 197. C14/C15/C16 优化臂已上线：硬切 YES 彩票尾巴 + 只做 0.1–0.3 甜区(2026-10-22 01:0x)

基于 §195 的目标真实亏损结构，新增代码与 arm：

- `quote_engine` 新增 `min_yes_mid`：YES mid 低于阈值时**不主动开 YES 腿**；
  但已持有 NO 时仍允许 `qy + no_avg ≤ 1 − min_edge` 的 pair-completion。
- `fav_size_min` 可配置（默认 0.90）：可把 0.7–0.9 的 NO 保险腿也放大到 10 股。
- 新 arm：
  - `h8clean` = max_yes 0.7 + min_yes 0.10 + fav10 + cycle30
  - `h8clean2` = max_yes 0.7 + min_yes 0.20 + fav10 + cycle30
  - `h8sweet` = 0.10 ≤ YES ≤ 0.30 + cycle30
  - `h8sweetf` = 甜区 + fav10 @ 0.70
  - `h8fs7` = max0.7 + min_yes0.10 + fav10 @ 0.70 + cycle30

**待验证：** ≥4h 稳态的 fills/min、merge 利润率、`<0.1` 残余、结算投影；
若 `h8sweetf` 在成交量可接受的前提下残余转正，它就是比目标更干净的实盘候选。

## 198. 目标地址的**入场 edge 随 size 衰减**：>10 股基本没有 edge(2026-10-22 01:1x)

把最近 7.7h 的 1,852 笔可对上盘口的成交按 size 分组，比较成交价 vs 当时 mid：

| size | n | 平均入场 edge | 中位 |
|---|---:|---:|---:|
| 0–3 股 | 303 | **+2.31¢** | +2.00¢ |
| 3–5 股 | 184 | **+2.53¢** | +2.00¢ |
| 5–10 股 | 1,309 | **+1.85¢** | +1.75¢ |
| 10–20 股 | 30 | **−0.17¢** | −0.50¢ |
| 20–50 股 | 23 | **−0.04¢** | −0.20¢ |
| 50+ 股 | 3 | −0.12¢ | −0.10¢ |

按 YES 桶拆，`<0.1` 桶尤其明显：size 0–5 的 edge +2.07¢，5–10 降到 +1.21¢，
10+ 变成 **−0.11¢**。也就是说：**目标自己也是靠 5 股左右的小单赚 edge；
10 股以上它开始付价差/被逆选择。** 这与我们 h8s5 的 5 股基础 size 一致，
也意味着“资金 $8k 就直接 size 20”是错的；正确顺序是先验证 size 10，
size 20 只有在真实成交仍保持 edge 时才允许。

**策略含义：** 我们的 `h8fs10/h8fs20` 是剂量实验，不是默认上线配置。
在 ≥4h 结果出来前，实盘候选仍是 size 5；size 10 最多是下一步。

## 199. 结算率必须用**去重回放**：只有 >=0.60 的腿是正 EV；0.4–0.6 是最差区(2026-10-22 01:2x)

`data/shadow/events.jsonl` 有 replay 重复（`ledger_audit` 报 159 组 / 约 580 股）。
直接用 fill 汇总会把 0.4–0.6 桶算成正的（假象）。新增 `scripts/settle_rates.py`：
按 `repair_replay` 的 per-print size cap 去重，再在每次 settle 时用**修正后的
持仓**分腿记账。结果 902/933 个 settle 能精确对上 payout，31 个无法对上则跳过。

**干净的分腿结算率（每腿按自己的入场价分桶）：**

| 腿入场价 | 结算 P&L/股 | ROI |
|---|---:|---:|
| 0.0–0.1 | −4.99¢ | −86% |
| 0.1–0.2 | −8.39¢ | −59% |
| 0.2–0.3 | −17.53¢ | −71% |
| 0.3–0.4 | −8.85¢ | −26% |
| **0.4–0.5** | **−18.26¢** | **−40%** |
| 0.5–0.6 | −4.49¢ | −8% |
| **0.6–0.7** | **+7.80¢** | **+12%** |
| 0.7–0.8 | −0.63¢ | −1% |
| 0.8–0.9 | +1.90¢ | +2% |
| **0.9–1.0** | **+8.17¢** | **+9%** |

**结论：只有 >=0.60 的腿有正结算 EV；0.4–0.6 是最差区，必须避免主动开仓。**
这解释了为什么 h8s5/h8fs 的 merge 层赚钱、净账仍负：它们在 0.4–0.6 留下了
大量负 EV 腿。修正后的残余投影：

| arm | 残余成本 | 残余投影 | merge 利润率 | 合计 |
|---|---:|---:|---:|---:|
| h8s5 | $856 | −$95.5 (−11.2%) | +3.4% | 约 −0.9% |
| h8fs | $644 | −$25.2 (−3.9%) | +1.7% | 约 −1.0% |
| h8f20 | $650 | −$9.2 (−1.4%) | +0.7% | 约 −0.9% |

**下一步（C19）：`min_leg_price=0.60` 只主动开 >=0.6 的 favorite 腿；
cheap 腿只在已持有 favorite 时用于 pair-completion。** 已上线
`h8fav6` / `h8fav6f` / `h8fav7`，这是目前最有希望把净账翻正的杠杆。

## 200. **核心 edge 表**：入场 edge + 结算率，只有腿价 >=0.60 的总 edge 为正(2026-10-22 01:3x)

把目标最近 7.7h 的 1,852 笔可对上盘口的成交，按**腿价**分组算入场 edge；
再叠加 §199 的干净结算率：

| 腿入场价 | 入场 edge/股 | 结算 P&L/股 | **合计/股** |
|---|---:|---:|---:|
| 0.0–0.1 | +1.26¢ | −4.99¢ | **−3.73¢** |
| 0.1–0.2 | +2.40¢ | −8.39¢ | **−5.99¢** |
| 0.2–0.3 | +2.83¢ | −17.53¢ | **−14.70¢** |
| 0.3–0.4 | +2.62¢ | −8.85¢ | **−6.23¢** |
| 0.4–0.5 | +2.63¢ | −18.26¢ | **−15.63¢** |
| 0.5–0.6 | +2.16¢ | −4.49¢ | **−2.33¢** |
| **0.6–0.7** | +2.14¢ | **+7.80¢** | **+9.94¢** |
| 0.7–0.8 | +2.21¢ | −0.63¢ | **+1.58¢** |
| 0.8–0.9 | +1.79¢ | +1.90¢ | **+3.69¢** |
| **0.9–1.0** | +0.50¢ | **+8.17¢** | **+8.67¢** |

**这是目前最强的一条证据：**
- 0.0–0.6 的所有腿，入场 edge 都被结算负 EV 吃掉，净亏；
- 0.6 以上全部为正，尤其 0.6–0.7（+9.9¢/股）和 0.9–1.0（+8.7¢/股）。
- 因此正确策略不是“双腿对称买”，而是**只主动开 >=0.60 的 favorite 腿；
  cheap 腿只在已持有 favorite 时用于无风险 pair-completion**。
- 这也解释了目标为什么“看起来每笔都在赚价差，最后却亏”：它把大量 cheap 腿
  当成了做市库存，而不是只当作配对工具。

`h8fav6/h8fav6f/h8fav7` 就是这条证据的直接实验。若它们 4h 后仍保持正
残余投影，实盘候选应从 `h8fs` 切换到 favorite-only。

## 201. 用目标自己的成交流反事实：**只做 >=0.60 的腿，7.7h 从 −$132 变 +$288**(2026-10-22 01:4x)

把 §200 的“入场 edge + 结算率”直接套到目标最近 7.7h 的 1,852 笔可对上盘口的成交：

| 只保留腿价 | 成交笔数 | 股数 | 估计 P&L（7.7h） |
|---|---:|---:|---:|
| 全部（实际） | 1,852 | 9,847 | **−$132** |
| >=0.4 | 1,166 | 6,062 | +$116 |
| >=0.5 | 938 | 5,112 | +$265 |
| **>=0.6** | **718** | **4,179** | **+$288** |
| >=0.7 | 539 | 3,405 | +$212 |

**这是最直接的反事实：** 目标不是没有 edge，而是把大量 <0.6 的负 EV 腿也吃进来了。
只保留 >=0.6 的 favorite 腿，**同样的市场流、同样的 7.7h，从 −$132 变成 +$288**
（约 +$900/day 的毛估计，未扣资金/容量限制）。0.7 以上反而下降，说明 0.6–0.7
这一段不能丢；`min_leg_price=0.60` 是最优点附近，不是越高越好。

**对实盘的直接含义：** 先把 `min_leg_price=0.60` 作为硬门；`h8fav6/h8fav6f`
如果 4h 后仍正，就是比 h8fs 更接近“目标的反事实最优”。

## 202. 两天 tape 独立回测：favorite-only >=0.60 的结算 EV = **+4.04¢/股**(2026-10-22 09:2x)

用 `fill_model`（双渠道成交模型）回放最近 2 天 highest-temperature tape，按
不同 `min_leg_price` 过滤后用 §199 的干净结算率给每笔 fill 记结算 P&L。
这是**独立于前瞻 arm**的静态回测；没有库存/配对复利，所以是偏保守的下界：

| min_leg_price | fills | 结算 P&L/股 |
|---|---:|---:|
| 0.0（全部） | 20,056 | **−4.68¢** |
| >=0.4 | 11,398 | −2.38¢ |
| >=0.5 | 8,595 | +1.79¢ |
| **>=0.6** | **5,723** | **+4.04¢** |
| >=0.7 | 3,752 | +2.42¢ |

- `>=0.6` 是最优点：比 0.5 好 2.25¢/股，比 0.7 好 1.62¢/股。
- 与 §200/§201 的“目标自身成交流反事实”（>=0.6 最优、7.7h 从 −$132 到 +$288）
  完全同向；两条独立证据都指向 **0.60 门槛**。
- 0.6 以下全部负 EV；这解释了为什么 h8s5/h8fs 即使 merge 赚钱，净账仍接近零/负。

**含义：** 实盘候选从 `h8fs` 切换到 `h8fav6*`；`h8fav6f`（size 10 favorite）
是绝对收益候选，`h8fav6g`（仅 >=0.8 加码）是低资本/低 pickoff 候选。

## 203. 8h 成熟读out：**favorite-only 首次把净账明确翻正**(2026-10-22 09:2x)

`arm_econ.py`（干净结算率；不含 5min 启动回放）8h 结果：

| arm | f/min | buy$ | merge% | 残余$ | 结算投影 | **net/vol** | **net/day** | 总暴露/$8k |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **h8fav6f** | **2.04** | $4,793 | 0.6% | $3,939 | +$212 | **+5.00%** | **+$723** | $5.7k |
| h8fav6g | 1.47 | $3,203 | 0.6% | $2,471 | +$115 | +4.25% | +$421 | $3.6k |
| h8fav6 | 0.97 | $1,322 | 1.2% | $822 | +$46 | +4.63% | +$185 | $1.1k |
| h8fav6j (join) | 0.95 | $1,287 | 1.4% | $740 | +$41 | +4.57% | +$180 | — |
| h8fav6w (no YES cap) | 1.01 | $1,362 | 1.1% | $827 | +$47 | +4.61% | +$193 | — |
| h8fs | 1.50 | $2,688 | 1.8% | $1,269 | +$2 | +1.87% | +$108 | — |
| h8s5 | 1.62 | $3,415 | 2.9% | $1,008 | −$112 | **−0.32%** | −$15 | — |

**关键：**
1. **h8fav6f 是目前唯一同时做到高成交（2.04/min）和显著正净账的 arm**：
   +5.00% net/vol、投影 +$723/day；总暴露 $5.7k，$8k 上限内。
2. h8fav6g 更保守（$3.6k 暴露、pickoff 更低），作为 fallback。
3. h8s5/h8fs 的 merge 层仍然赚钱，但残余负 EV 把净账拖到 −0.3%/+1.9%。
4. `h8fav6j`（join）与 `h8fav6` 几乎一样，说明 edge 主要来自“只做 favorite”，
   不是报价改善；`h8fav6w`（不设 YES 上限）也几乎一样，0.7 上限不是关键。
5. **目前仍是投影，不是已结算真值**；10-22/10-23 cohort 真实 settle 前不能上真钱。
   但三条独立证据（目标反事实、两天 tape、8h forward）同向，证据强度已足够把
   h8fav6f/h8fav6g 作为正式实盘候选。

**当前选择：** 实盘先 `h8fav6g`（保守），G6 通过后可直接切 `h8fav6f`（更高绝对收益）。

## 107. 10-20/21 干净窗口基线(2026-10-22 09:5x)

`tape_coverage.py --held-only` 对两批全持仓条件的审计:

- **10-20**:195/195 条件有 books,8,727 cond-h,静默 **3.42%**;最大单条件断档
  1,062.7min(个别条件早期未开),总体仍干净。
- **10-21**:125/125 条件有 books,5,648 cond-h,静默 **4.52%**,最大断档 197.5min。
- 两批都明显优于 10-18(19.61%)/10-19(15.71%),可作为 §A5 的干净稳健性批次。
  快照:`data/snapshots/tape_coverage_2026-10-20_clean.json`、
  `data/snapshots/tape_coverage_2026-10-21_clean.json`。

`final_audit.py` 当前只剩两个预期失败:`batches 6/8` 和 `verdict rule`(缺
10-20/21);coverage/acceptance/criterion1/prereg hashes/ledger/fills/arms/
supervision 全部 PASS。

## 108. C4 nowcast 10-22 全量复读(2026-10-22 09:5x)

`nowcast_gain.py` 最新读数:可结算单元 **494,669**(10-20 为 393,512):

- lead 0-1h:n=452,643;live(METAR) Brier **0.0766** vs pure **0.0798**,
  diff **−0.0032,t=−52.74**;vs grid nowcast 0.0815(diff −0.0049,t=−70.45)。
- lead 2h+:n=42,026,三列全为 0.0882,无差异。
- METAR 实际改变 p 的快照 33,680 个(10-20 为 31,279)。
- 结论不变:**nowcast 保留**(内部精度增益显著),`min_p_side` 无需按 lead 分档;
  这不改变"市场比我们更准"的判据 1。

## 109. C5b 队列保真 10-22 滚动读数(2026-10-22 09:5x)

`queue_survival.py` 最新快照:

- 主盘:B_ 笔数 **6,357**,平均存活 **23.84%**;raw realized $2,220.80,
  strict 下界 **$939.85**,calibrated **$1,245.27**。
- 门控盘:B_ 笔数 **6,582**,平均存活 **23.62%**;raw $2,467.34,
  strict 下界 **$1,010.16**,calibrated **$1,354.41**。
- B_ 占比仍高、存活率仍约 24%;实盘规划继续使用 **strict 下界**,
  不用 raw/eq_wx 作为收益承诺。

## 110. favorite-only 逆向选择复核(2026-10-22 10:0x)

`adverse_selection.py --dir data/shadow_h8fav6f/g`:

- `h8fav6f`:1,153 笔有 book 基准;+10min mean −0.53c、pickoff **34.0%**;
  +1h mean −0.82c、pickoff 40.7%。
- `h8fav6g`:794 笔;+10min mean −0.44c、pickoff **30.5%**;
  +1h mean −1.00c、pickoff 37.2%。
- 两者 +10min pickoff 均低于 35% 门槛,但 +1h 仍有负漂移;实盘按 strict
  队列下界和首周真实成交率复核,不能把 raw 投影当承诺。


## 111. 目标地址 CONVERSION 解码：**354/373 是相邻两桶 NO-NO 转换**(2026-10-22 10:1x)

`target_conversions.py` 全量解码(373 笔 CONVERSION,90 个事件,10-12 16:36 →
10-13 11:31 UTC),按链上 `convertPositions(marketId,indexSet,amount)` 还原真实
现金流:

- popcount 2:**354 笔**,amount/true cash 均为 $2,630.52(相邻两桶)。
- popcount 3:18 笔,true cash $90.28;popcount 4:1 笔,$2.22。
- 合计 true cash **$2,723.02**,与 API usdcSize **完全一致**(本样本无低估;
  早前"popcount>2 会低估"的风险在本窗口未触发)。
- 最高频 indexSet 形状: `(5,7)` 55 次、`(4,6)` 39、`(5,6)` 37、`(4,7)` 25 ——
  清一色**相邻温度桶的 NO-NO 转换**,把两个相邻 NO 烧成 1×amount 现金 +
  其余所有桶的 YES。这是目标**低价铺 YES 阶梯**的核心手法,不是 YES+NO merge。
- 含义:目标的高成交/高转换密度来自"买相邻 NO → 转换 → 得到整条 YES 尾巴",
  其 YES<0.1 彩票尾巴正是净亏 −$66K 的来源。**不能照搬**;但 popcount=2 的
  相邻桶转换在 min_leg>=0.60 的 favorite 语境下是否可用于更便宜地补齐 YES 腿,
  值得作为受控实验(不引入 cheap YES 尾巴)。

## 112. favorite-only 密度杠杆早读：10s 周期/0.5c edge 把 fpm 抬到 2.7–3.6(2026-10-22 10:1x)

新一批密度 arm 今晨 ~09:40 起,样本仅 0.4–0.9h,仅作方向参考:

| arm | age_h | fills | fpm | realized | cash |
|---|---:|---:|---:|---:|---:|
| h8fav6c10 (10s cycle) | 0.4 | 92 | 3.60 | 5.81 | −366 |
| h8fav6f_e5 (0.5c edge) | 0.9 | 170 | 3.32 | 6.88 | −753 |
| h8fav6p (pair@cap) | 0.4 | 72 | 2.82 | 3.88 | −340 |
| h8fav6s8 (size 8) | 0.9 | 140 | 2.71 | 3.95 | −439 |
| h8fav6jf (join touch) | 0.8 | 123 | 2.69 | 4.73 | −573 |
| h8fav6gp (pair@cap,g) | 0.4 | 65 | 2.54 | 2.26 | −262 |
| h8fav6f (baseline) | 9.0 | 1187 | 2.21 | 40.82 | −4501 |
| h8fav6g (baseline) | 8.8 | 813 | 1.55 | 27.28 | −2774 |

- 方向:加快重挂(30s→10s)和降低 min_edge(1c→0.5c)确实提高成交密度,
  且仍只做 >=0.60 腿,未引入 cheap 尾巴。
- 但 0.4–0.9h 样本不足,不能据此改判;需满 120h forward 窗口再评估
  realized/pair/pickoff/fpm 四项。
- forward gate 现状:核心候选 h8fav6f fpm 2.21、pair 38%、pickoff 35%;
  h8fav6g fpm 1.55、pair 32%、pickoff 31%。**fpm>=3 与 pair>=40% 两条未过**,
  仍 NO-GO;密度杠杆是唯一有希望同时满足 fpm 与正 EV 的路径。

## 113. 密度 vs 逆向选择不可兼得：10s 周期把间隔压到 27s，但 pickoff 升到 50–68%(2026-10-22 10:2x)

用同一 `adverse_selection.py` 口径对比 favorite-only 家族:

| arm | 机制 | fills | 同条件间隔 中位 / p25 | +10min pickoff | mean drift |
|---|---|---:|---:|---:|---:|
| h8fav6f | 基线 90s cycle | 1205 | 1374s / 198s | **34.0%** | −0.53c |
| h8fav6g | 基线 90s cycle | 825 | 1363s / 186s | **30.5%** | −0.44c |
| h8fav6c10 | 10s cycle | 113 | **27s / 10s** | **68.4%** (n=79) | −5.2c |
| h8fav6f_e5 | 0.5c edge | 189 | 71s / 18s | **50.0%** (n=150) | −2.5c |
| h8fav6p | pair@cap | 90 | 58s / 21s | (待测) | — |

- 目标对照:同条件间隔中位 **300s / p25 19s**。10s 周期(27s/10s)已**快于目标**,
  说明"重挂速度"这个密度杠杆完全可用、且能复现目标的成交节奏。
- 但代价是**逆向选择翻倍**:基线 pickoff 30–34%,快重挂/低 edge 升到 50–68%,
  mean drift 从 −0.5c 恶化到 −2.5~−5.2c。多出来的成交大多是毒流。
- 机制解释:持续贴在 touch 上重挂 → 被知情流反复打穿;目标 4.5 fills/min 的高
  密度本身就是这个毒流结构,也是它净亏 −$56.9K 的原因之一。**不能靠加速重挂
  去凑 fpm≥3**,那等于复制目标的亏损模式。
- 结论:提高 P&L 应优先走**不增加 per-condition 逆向选择**的杠杆——
  ①加大 size(5→8/10,固定密度下放大每笔正 EV);②扩大**独立条件覆盖**
  (更多 condition 同时报价,分散毒流);而不是加快同一条件的重挂。
- 注意:快臂样本仅 0.4–0.9h、books 快照中位间隔 155s,drift 有少量基准陈旧
  成分;但基线用同一口径,相对差异(30% vs 68%)方向明确,需 120h 确认幅度。

## 114. favorite-only 成交价构成:约 75% 是 ≥0.60 主动腿,25% 是平价 pair-completion(2026-10-22 10:2x)

`h8fav6f` 1208 笔成交价中位 **0.700**、min 0.022;其中 **297 笔(24.6%)<0.60**,
全部是已持 favorite 后、`qy+no_avg<=1-min_edge` 触发的**平价补腿**,不是主动
开 cheap 腿。密度臂同构(c10 31/113、f_e5 26/189、s8 33/156)。
含义:min_leg 0.60 的"只开正 EV 腿"约束被正确执行;cheap 成交是锁利的配对,
不违背 §C19 结论。放大 size 时须保持 pair-completion 的 `<=1-min_edge` 上限。

## 115. 奖励是被影子模型漏掉的最大潜在收益线；目标 size 5 拿不到(2026-10-22 10:3x)

`rewards_yield.py` 当前读数(10-22):
- 全宇宙奖励池 **$11,570/天**(469 个有池市场);我们**可报价子集 $7,301/天**
  (pool_eligible),另有 $798/天因尺寸/带宽让出。
- Top 城市:london $400、hong-kong $300、nyc $300、tokyo $291、paris $232/天。
- `rewardsMinSize` 多为 **20 股**、`rewardsMaxSpread` **4¢**。**报价 <20 股记 0 分。**

关键盲点:
- **影子盘不建模奖励收入**。`shadow_rs`(奖励型尺寸,129.8h、3,224 笔)realized
  **−$1,376** 只是价差+结算+merge,**不含任何奖励**。因此它**不是**对奖励策略的
  有效否决——加回奖励后可能翻正(§93 竞争份额 ~$1.4k/天)。
- 目标地址成交 size 均值 **5.3** << rewardsMinSize 20 → **目标完全拿不到奖励**。
  它纯靠价差+结算,这正是其净亏 −$56.9K 的结构。**奖励是与目标正交的额外维度。**

战略含义:
1. 核心策略(favorite-only size 5–10)是"纯价差+结算",投影 +5%/天,用来**跑赢
   目标的亏损**;这部分影子可验证,等真实 settle。
2. **奖励捕获是更大的上行情景**:把奖励池市场的报价 size 提到 `>=rewardsMinSize`
   (20–50 股),可争取 §93 的 ~$1.4k/天(上限 $7.3k/天)。但影子无法验证奖励,
   只能**实盘首日实测**;且 size 放大带来库存风险(shadow_rs −$1,376 即为代价)。
3. 结论:实盘 4h 演练必须**单独记账奖励 accrual**(Polymarket 按日 epoch 结算),
   与价差/结算 P&L 分开;在实测到真实奖励前,不把 $7.3k/$1.4k 当收入。
4. 奖励不改变逆向选择;不得为奖励去接 dead bucket 单腿,`min_p_side` 门控保留。

## 116. 目标成交的“距关市时间”结构 + arm 体检:正 EV 集中在 12–48h,尾盘只剩胶着桶(2026-10-22 10:4x)

目标 5,858 笔 TRADE(10-09 19:03 → 10-13 12:22 UTC)按距关市小时分桶:

| 距关市 | fills | 占比 | 中位价 | 均值价 | ≥0.60 腿占比 |
|---|---:|---:|---:|---:|---:|
| 0–3h | 535 | 9% | 0.520 | 0.525 | 38% |
| 3–6h | 447 | 8% | 0.470 | 0.467 | 35% |
| 6–12h | 1101 | 19% | 0.540 | 0.538 | 42% |
| 12–24h | 1354 | 23% | 0.690 | 0.610 | 58% |
| 24–48h | 1809 | 31% | 0.640 | 0.573 | 55% |
| 48–96h | 165 | 3% | 0.720 | 0.608 | 55% |

- 目标成交**主战场在 12–48h(54%)**,那里中位价 0.64–0.69、55–58% 是 ≥0.60 腿。
- **临关市 0–6h 只剩 17% 成交,且中位价跌到 0.47–0.52、≥0.60 只占 35–38%**——
  因为锁定的 favorite 桶早已不成交,尾盘还在交易的是仍胶着的中间桶(0.4–0.6,
  §200 的负 EV 区)。这解释目标为何"每笔赚价差却净亏":尾盘接的是胶着毒流。
- 含义:`min_leg 0.60` 已**隐含时间过滤**——它自动排除尾盘胶着桶,所以我们的
  favorite-only 天然避开这段毒流;无需再加显式时间门。若将来要提密度,应加在
  12–48h 窗口的 favorite 桶,而不是尾盘。

**arm 体检(`arm_econ.py`,含 warmup 30m + 结算投影)**:
- favorite-only 家族整体稳健为正:`h8fav6f` **4.98%**($793/day)、`h8fav6j`
  (join-touch,improve 0)**4.97%**($196/day)、`h8fav6w`(无 max_yes 帽)**4.32%**、
  `h8fav6g` **4.29%**($442/day)、`h8fav6` 4.13%——**非单臂侥幸**。
- 旧候选 `h8s5` 已 **−0.23%**(−$9.8/day);`h8y3`/`h8y7`/`h8join` 均负。
- 细节:improve 0(join touch)per-fill EV 最好但成交少;去掉 max_yes 0.70 帽
  (h8fav6w)仍 +4.3%,说明该帽非必需但略增益(避高 YES 桶的 cheap-NO 残差)。

**回归**:全量 52/52 测试通过(10-22 10:4x)。

## 117. 10-22 cohort 持仓构成与今晚真实结算预注册(2026-10-22 10:5x)

`h8fav6f` 10-22 cohort:144 个条件、144 条腿(几乎每条件单腿),**92%(133/144)
腿价 ≥0.60**,4,116 股;价格分布 0.6:41、0.7:23、0.8:27、0.9:42(少量 <0.6 为
pair-completion 残仓)。`h8fav6g`:130/144 ≥0.60,2,345 股。

**策略本质再确认**:这不是无风险做市,而是**在 neg-risk 温度阶梯上分散卖尾部风险**
——对每个城市事件,恰好一个桶结算 YES;我们持 NO 的那些桶里只有"命中的那个"会
输掉权利金,其余全赢。因此单事件损失有界、跨 14–15 个城市事件高度分散,结算方差
可控。§200 的 0.6–0.9 正 EV 正是"favorite 溢价/反转 longshot 偏差"。

**今晚结算预注册(写于结算前)**:
- 触发:两臂 10-22 cohort 各自 **≥80% 条件已结算** 时读真实 settle。
- 判定:①`h8fav6f` 与 `h8fav6g` 的 10-22 cohort 真实 settle P&L **均 > 0** 且
  ②合并 settle P&L > 0 → 视为 G6 首关通过,继续等 10-23 cohort 与 120h forward;
  任一 ≤0 → 维持 NO-GO,逐城市/腿价诊断是否 regime 变了(不用投影掩盖真实值)。
- 只用 `_book_settle` 真实记账值;投影(§116 的 +5%)仅作对照,不作判定。
- 预测(对照用):按 §200 费率,`h8fav6f` 10-22 cohort 预期约 +$150~+$250,
  `h8fav6g` 约 +$80~+$130;若显著低于下界,说明当前 regime 的 favorite 溢价变薄。

## 118. 修正:≥0.60 结算溢价是**高方差噪声**,非单调衰减;单 cohort 读数不可过度解读(2026-10-22 11:0x)

上一版按“结算中位时点”把主盘已结算腿分成 early/late,得到 ≥0.60 从 +5.36c 跌到
+1.41c,一度疑似“奖励上线后 maker 涌入、favorite 溢价衰减”。**按结算日细查后推翻**:

| 结算日 | 全部股 | 全部 c/sh | ≥0.60 股 | ≥0.60 c/sh | ≥0.60 $ |
|---|---:|---:|---:|---:|---:|
| 10-14 | 1987 | +4.3 | 382 | +1.5 | +6 |
| 10-15 | 3359 | −7.7 | 747 | +4.5 | +34 |
| 10-16 | 5355 | −6.5 | 607 | +10.6 | +64 |
| 10-17 | 3454 | −4.6 | 282 | +1.4 | +4 |
| 10-18 | 7130 | −4.5 | 365 | −8.6 | −31 |
| 10-19 | 11157 | −13.9 | 436 | +17.0 | +74 |
| 10-20 | 1530 | −3.1 | 137 | −18.3 | −25 |
| 10-21 | 1859 | −7.5 | 398 | +0.5 | +2 |

- 每日 ≥0.60 样本仅 137–747 股(几十到百来条腿),**日内标准差 ~12c**,所以
  ±10~18c 的日波动在噪声范围内;**没有单调衰减趋势**。early/late 的差异纯粹是
  把 10-16(+10.6)划进 early、把 10-18(−8.6)/10-20(−18.3)划进 late 的分割伪影。
- **聚合全期 ≥0.60 = +3.8c/股(3,353 股)**,与 §200 的 +4.04c 一致 → **favorite
  正 EV 仍然成立**,只是必须用大样本看,不能看单日。
- 方法纪律:①单 cohort 结算(如今晚 10-22)是**一次抽样**,h8fav6f 约 4,100 股,
  比历史单日大,信息量更高,但仍需 10-23 cohort 与 120h forward 复核,不能一夜定论;
  ②报告 ≥0.60 结算时必须给样本股数与日间区间,不能只报均值。

**对上一条 §117 预注册的细化**:`h8fav6f` 10-22 单夜预期 +$150~250(全期费率),
但单夜抽样误差约 ±$80~120;判定“G6 通过”要求两臂均 >0 **且**随后 10-23 cohort
不反转,才进入 4h 实盘演练——不因一夜为正就上真钱。

## 119. 0.7–0.8 腿价是“零期望+肥左尾”的 NO 带;支持 h8fav6g 作为低方差候选(2026-10-22 11:1x)

主盘已结算腿按价格带拆解(全期,干净 replay):

| 腿价带 | 股数 | c/sh | $ | 说明 |
|---|---:|---:|---:|---|
| 0.6–0.7 | 1201 | **+7.80** | +94 | 最强 |
| 0.7–0.8 | 1068 | **−0.63** | −7 | ≈0,但全是 NO 腿(YES 0.2–0.3) |
| 0.8–0.9 | 772 | +1.90 | +15 | |
| 0.9–1.0 | 313 | +8.17 | +26 | |
| **≥0.60 全部** | 3353 | **+3.79** | +127 | |
| ≥0.60 剔除 0.7–0.8 | 2285 | **+5.86** | +134 | 点估计更好但样本更小 |

- 0.7–0.8 带**全部是 NO 腿**(NO 价 0.7–0.8 ⇒ YES 0.2–0.3):卖的是"20–30% 会赢"
  的桶的 NO。日间结果 `+24, −5.5, +24.7, +25.9, −9.1, +28, −59.2, −33.9` c/sh ——
  期望≈0 但**左尾很肥**(10-20/21 连续爆冷,−59c/−34c)。这是"零期望换尾部风险"的
  劣质风险调整下注,不是稳定 edge。
- **风险偏好含义**:`h8fav6g` 用 `fav_size_min 0.80` 只在 ≥0.80 加码,天然把
  大仓位放在 0.8–1.0(更安全)且几乎不碰 0.7–0.8 大仓;`h8fav6f` 在 0.60 就加码,
  背了 930 股 0.7–0.8 的尾部。**故 h8fav6g 是低方差首选,h8fav6f 是绝对收益候选**,
  与 GO_LIVE 既有定位一致。
- 不建议仅凭点估计(+5.86c)就加"硬剔除 0.7–0.8"的臂:该带 1068 股的点估计与 0
  不可区分,剔除主要是**降尾部/降方差**的稳健性理由,不是显著增益。若要上,应作为
  h8fav6g 的对照臂在 120h 窗口里比,而不是事后改主策略。

## 120. 城市级剔除经不起样本外检验——只有 dallas 弱一致;不做城市排除(2026-10-22 11:2x)

把主盘已结算 ≥0.60 腿按城市聚合,再按结算中位时点分 early/late 两半做**样本外**
一致性检验(每城两半各需 ≥40 股):

| 城市 | early 股 | early c | late 股 | late c | 判定 |
|---|---:|---:|---:|---:|---|
| dallas | 124 | −19.8 | 53 | −39.5 | **两半都负(唯一)** |
| los-angeles | 40 | +10.4 | 45 | +29.5 | 两半都正 |
| paris | 92 | +22.5 | 97 | +4.2 | 两半都正 |
| seoul | 72 | +19.0 | 114 | −1.7 | 翻转 |
| shenzhen | 100 | −46.1 | 88 | +37.6 | **符号翻转→噪声** |

- 40 个城市里,只有 **dallas** 两半都负(合计 177 股、−26c、−$45);其余"最差城市"
  多是单次爆冷的噪声——`shenzhen` 前半 −46c、后半 +37.6c 就是铁证。
  `bad-only-early=1 / bad-only-late=1`,典型的**多重比较噪声分布**。
- dallas 的负号有机制支撑(德州对流天气、预报误差大),但 177 股不足以下硬规则;
  若要利用,只能作为**观察项**:在 120h forward 里单独跟踪 dallas 的 ≥0.60 EV,
  连续两批为负再考虑软排除。
- **结论:不做城市排除**。按城市切是过拟合陷阱,会显著高估收益(全样本剔除 7 个
  "最差城市"会把 +3.8c 虚抬到 +10c,但样本外必然回落)。策略保持全城市。

## 121. 实验完整性审计:favorite-only 臂配置正确、cheap 腿 100% 是合法 pair-completion(2026-10-22 10:4x)

- **配置核对**(运行进程 argv + 启动日志):`h8fav6f`(pid1735)= min_leg 0.60 /
  max_yes 0.70 / fav_size 10 @>=0.60 / size 5 / cycle 30;`h8fav6g`(pid1743)= 同前但
  fav_size 10 @>=0.80。与 watchdog 定义一致,**无参数漂移**。
- **成交完整性**:h8fav6f 334 笔 <0.60 成交、h8fav6g 263 笔。按条件聚合:
  **含 <0.60 成交的条件,100% 也持有过 >=0.60 的 favorite 腿**(h8fav6f 117/117,
  h8fav6g 100/100)——即所有 cheap 腿都是"已持 favorite 后、`qy+no_avg<=1-min_edge`
  锁利"的平价补腿,不是裸开负 EV 腿。抽查 0xce08b3d7(持 NO@0.94 买 YES@0.044)、
  0x4e3a2005(持 YES@0.60/0.67 买 NO@0.32-0.33)均锁定 1.6–7c。
- 早前"7/19 笔 cheap 无对侧"是**重放顺序伪影**(延迟 print 在 merge 之后才重放),
  条件级核对全部有对侧 favorite,无泄漏。P&L 与策略口径均无问题。

## 122. $8k 资金充足性:够 h8fav6g(峰值 $2.9k),h8fav6f 跨 2 cohort 可能触顶(2026-10-22 10:5x)

按 events 重放峰值已用资金(max_exposure=$8k):

| arm | 峰值占用 | 终值占用 | 触顶(>7k)时间占比 |
|---|---:|---:|---:|
| h8fav6f | **$4,774** | $4,774 | 0.0% |
| h8fav6g | **$2,938** | $2,938 | 0.0% |
| h8fav6 | $865 | $849 | 0.0% |

- 单 cohort 下 `h8fav6g` 峰值 $2.9k、$8k 有 ~63% 余量;`h8fav6f` $4.8k、~40% 余量,
  目前均未触顶、无 cap-starvation(不像早期 $2k 臂夜间被卡停摆)。
- 风险点:若 UMA 结算滞后使**两个 cohort 库存叠加**,`h8fav6f` 峰值可能逼近 $8–9k,
  届时会触顶少报价;`h8fav6g` 两 cohort ~$6k 仍在 $8k 内。**这进一步支持 $8k 首选
  `h8fav6g`**;若改上 `h8fav6f`,建议资金提到 ≥$10k 或错峰结算。

## 123. 目标地址完整操作研究(汇总,详见 TARGET_OPERATIONS.md)(2026-10-22 11:0x)

用**两个相隔 9 天的独立窗口** + 终身 /positions 交叉印证:
- **只买不卖**:旧窗 5,858 笔、新窗 2,661 笔 **100% BUY、零 SELL**;终身持仓 10,500 个
  里 **10,473 YES / 27 NO** —— 买的 NO favorite 赢了被 redeem 走,输的 YES 全留着。
- **双边挂单**:买 NO 均价 0.785(favorite 侧)、买 YES 均价 0.20–0.24(longshot 侧);
  99% highest-temperature;193 事件/49 城;每事件选择性买 ~4 桶;size 中位 5。
- **结构回收**:MERGE 回收 68–82% 买入额(配对价差中位仅 ~1.8¢,98/307 对成本 >1 是亏损对);
  CONVERSION 354/373 为相邻 NO-NO($2,723);REDEEM 赢腿 $1。
- **真实 P&L**：cost $122,968 / 现值 $3,768 / realized +$62,350 / unrealized −$119,200 /
  **TRUE NET −$56,850**;**0.0–0.1 YES 桶 107 万股净 −$65,985 = 全部亏损源**。
- **择时**:距关市中位 14h、54–55% 在 12–48h、<6h 占 24%(两窗口一致)。
- **判定**:目标**不是可复制盈利策略**,而是"只买不卖+持有输腿"的亏损累加器;其唯一正 EV
  元素(favorite 腿+merge 回收+不持 cheap YES)已被我方 favorite-only 吸收。据此提出的
  时间窗/城市剔除/追密度三项优化均经样本外检验**被否定**(噪声/毒流),不采纳。

## 124. 结算按"方向×价格"拆解:稳健核心是 **NO 侧 ≥0.60**;新开 NO-only 臂 h8fav6n(2026-10-22 11:0x)

把主盘已结算腿按 (方向, 价格带) 拆开,并分 early/late 两半做样本外:

| 组 | early c/sh | late c/sh | 稳健? |
|---|---:|---:|---|
| **NO ≥0.60** | **+5.25** (1,981 sh) | **+4.34** (1,204 sh) | **两半都正,稳健** |
| YES ≥0.60 | +10.33 (44 sh) | −26.83 (125 sh) | 符号翻转,噪声 |
| NO <0.60 | −1.78 | −15.31 | 都负 |
| YES <0.60 | −6.88 | −9.37 | 都负 |

- **结论:稳健正 EV 只在 "NO 侧、价格≥0.60"**(买"会输的桶"的 NO)。YES 腿(即便 0.6–0.7)
  与 NO<0.6 都不稳或为负。§200 的 0.6–0.7 "+7.8c" 实际全部由 NO 腿贡献(+11.79c),
  YES 0.6–0.7 是 −24c(但 133 股、两半翻转,属噪声)。
- 我方 favorite-only book 在 ≥0.60 已是 **95% NO / 5% YES**,方向已基本正确;YES 那 5%
  是唯一可进一步剔除的噪声成分。
- **据此新开 `shadow_h8fav6n`(NO-only)**:`--min-leg-price 0.60 --min-yes-mid 0.99`
  (关掉所有 YES 主动腿,pair-completion YES 仍可补对)。已确认 243 条活跃报价 **全 NO、
  全 ≥0.60、零 YES**。与 `h8fav6f` 是一变量 A/B,验证"去掉 YES 噪声是否提升净 EV"。

## 125. 工程:watchdog 改为 LaunchAgent 托管(防宕机/重启失管)(2026-10-22 11:0x)

发现原 watchdog 只是 nohup 孤儿(ppid=1 但无 launchd job);一旦被杀/重启,本环境里
`nohup ... &` 会随 shell 退出被回收,导致整夜无人看护风险。已建
`deploy/com.polyweather.watchdog.plist` → `~/Library/LaunchAgents/`,`RunAtLoad+KeepAlive`,
`launchctl load` 后 watchdog(pid 44953,ppid=1,`launchctl list` 可见)持久化,登录/重启自动拉起。

## 126. 目标地址实时监控快照(2026-10-22 11:10 CST / 03:10 UTC)(2026-10-22 11:1x)

最新拉取 200 条(02:55–03:10 UTC):**TRADE 168 全 BUY、零 SELL**;MERGE 31、CONVERSION 1。
最新成交 = 03:10:05 UTC(Hong Kong Oct22 YES BUY@0.51,5 股)——**此刻仍在实时双边买入**。
近 15 分钟 ~11 笔/分(高于 10-21~22 窗口的 4.08/min),说明它近期进一步提速;
"只买不卖"的核心特征在新窗口继续保持。纳入常规监控:若哪天出现 SELL,才说明它开始
止损/换手,需重新评估其操作范式。

## 127. 结算进度更新:10-21 开始动(2%→6%),10-20 仍卡 19%(2026-10-22 11:1x)

- 权威(UMA)进度:10-20 **38/195(19%)**、10-21 **8/125(6%)**、10-22 0/28、10-23 0/1。
  10-21 由早前 3/125(2%)升至 8/125,**开始结算**。
- h8s5 持 121 个 10-21 条件,但 **settled_cache 中 0 个**(CLOB 尚未 closed+winner),
  故 G5 本地 settle 仍 0——**非 bug,是时滞**;随 UMA 继续解析会陆续落。
- **10-20 卡在 19% 逾 1 小时**(10:28→11:02→11:12 均 38/195),需关注:若持续停滞,
  G1(final_audit 需 10-20/21 到 100%)会被拖;必要时用 cohort_bounds 记录剩余上下界。
- G5/G6 仍 0;门禁仍 NO-GO。这是外部 UMA 时间闸,本地不可加速。

## 128. cohort_bounds:10-20/21 A/B 方向无法抄近路,FINAL 必须等 UMA 全解析(2026-10-22 11:1x)

`cohort_bounds.py`:
- 10-20:修正 Δbatch −$37.37,未解析 157 个,贡献区间 [−$2,328.85, +$1,283.56],
  总区间 [−$2,366.22, +$1,246.19] → **UNRESOLVED(方向可翻)**。
- 10-21:Δbatch −$76.70,未解析 117 个,区间 [−$1,318.86, +$894.56] → **UNRESOLVED**。
- 含义:两批 A/B 方向在剩余仓位落定前不可判,**不能用 bounds 提前锁 FINAL**;G1
  必须等 UMA 把 10-20/21 解析到 100%。这只影响 FINAL 文档,不影响 favorite-only
  上线判定(G5/G6 走 10-21/10-22 真实 settle + 120h forward)。

## 129. 新增奖励 accrual 实测工具 reward_watch.py(补影子盲点)(2026-10-22 11:2x)

影子 P&L 不建模流动性奖励。新增 `scripts/reward_watch.py`:读取某臂**实际挂单 intervals**,
按官方公式(复用 rewards_yield 的 order_score/q_min)对每个奖励市场算我们的 Q_min、
与可见触价竞争份额,给出**每日奖励上限** `daily_rate * ourQ/(ourQ+compQ)`。
- 验证:当前 favorite-only 臂 size 5/10 < rewardsMinSize(20) → **$0**(正确);把 size
  模拟抬到 25 → 上限 **$1,355–1,358/天**(173 市场,与 §90/§93 的 ~$1.4k 一致)。
- 用途:实盘 4h 演练时,若按 size≥20 报价,用它记账估计奖励 accrual(与价差/结算 P&L
  分开);当前 favorite-only 尺寸拿不到奖励,印证 §115。`test_reward_watch.py` 锁定行为。

## 130. 加固 readiness G6:10-22 cohort 必须 ≥80% 结算且该 cohort P&L>0(2026-10-22 11:2x)

原 G6 只查"有 settle 事件且累计 pnl>0"——**1 个条件结算 +$0.5 就会误触 GO**,与预注册
"10-22 cohort ≥80% 结算才读"不符,存在实盘误判风险。已改 `readiness.py` gate6:
- 对 h8fav6f/g,取 state 里 end=2026-10-22 的 cohort(可结算=open+settled);
- 只统计**该 cohort 条件**的 settle P&L;要求 `settled/could >= 80%` **且** cohort pnl>0。
- 现状:h8fav6f 0/146(0%)、h8fav6g 0/148(0%) → hold(G6 FAIL,符合预期)。
`test_readiness` 通过。

## 131. 同步加固 readiness G5(h8s5 模型盘)同上口径(2026-10-22 11:2x)

G5 原也是"任一 settle 即判 pnl 正负"。已改为:在 h8s5 的 10-21/22/23 cohort 中,找
第一个 `settled/could>=80%` 的 cohort,只统计该 cohort 的 settle P&L 要求 >0;否则 hold。
现状:10-21 0/121、10-22 0/211、10-23 0/145 → 正确 hold。`test_readiness` 通过。

## 132. 10-20 停滞根因:个别温度桶市场在 CLOB 仍 open(非 UMA 争议)(2026-10-22 12:0x)

抽 8 个 10-20 未解析条件查 CLOB:全部 `closed=False, active=True, accepting_orders=True`。
例:"Will the highest temperature in Munich be 13°C on October 20?"(end 10-20T00:00Z)至今
仍未关市。即 **10-20 卡在 19% 是因为个别桶市场 Polymarket 迟迟不 close,不是 UMA 争议**。
- 含义①:FINAL(G1 需 10-20 到 100%)可能被这些卡死桶长期拖住 → 必须用 cohort_bounds
  记录剩余上下界,或按"已解析主体 + 剩余有界"写 FINAL。
- 含义②:这正说明 **G6 用"cohort ≥80% 结算"而非 100% 是对的**——容忍个别卡死桶,
  只要主体 80% 结算即可读真实 P&L。G5/G6 已按 80% 加固(§130/131)。
- 不影响 favorite-only 上线判定主逻辑(10-22/10-23 cohort 主体会正常关市结算)。

## 133. 结算开始推进 + G5 首批真实数据(2026-10-22 13:4x)

- UMA/CLOB 进度:10-20 47/195(24%)、10-21 13/125(10%)、10-22 0/46(0%,今晚关市)。
  较上午(19%/6%)明显推进,解析波在进行。
- **h8s5 已开始真实结算:10-21 cohort 3/121(2.5%)**,3 笔全是廉价 YES 腿归零
  (yes 3/10/9.75,payout 0,pnl −1.08/−1.15/−1.56,合计 −$3.79)——对称盘 cheap YES
  污染的典型表现。
- G5 需 10-21 ≥80% 结算才判(现 2.5%);G6 需 10-22 ≥80%(现 0,今晚结算)。
- **需关注的门禁设计问题**:G5 是"h8s5 对称模型盘 net>0"验证。若 h8s5 的 10-21 因
  cheap YES 拖累 net<0,G5 会一直 FAIL,**可能阻塞 favorite-only 的 GO**——而实盘
  候选是 favorite-only(G6),不是对称盘。待 10-21 结算到 80% 看 h8s5 net 方向;
  若为负,应判定"G5 是旧对称策略验证,不应对 favorite-only 上线一票否决",按预注册
  精神调整为参考项而非阻塞项(需在数据落地后据实判断,不提前挪门槛)。

## 134. h8s5 结算 5 笔:4 cheap-YES 归零 + 1 NO 爆冷;提醒 favorite-only 的尾部风险(2026-10-22 14:0x)

h8s5 累计 −$14.44(5 笔):yes=3/10/9.8/5 全 payout0(−1.08/−1.15/−1.56/−3.05),
+ **no=10 payout0 输 −$7.60**(该桶爆冷赢,NO favorite 归零)。
- 前者是对称盘 cheap YES 污染(与我们无关);**后者是 favorite-only 同样承受的尾部**:
  NO favorite(≈0.76/股)被爆冷 → −0.76/股。这是 favorite-only 的核心风险,靠"多城市
  事件分散 + ≥80% 大样本"消化,单笔会很难看。G5/G6 用 ≥80% cohort 聚合判正是为此。

## 135. 【重大更正】目标地址长期是盈利的:净 ≈ +$265K、ROI 21.6%;利润引擎=买被低估的 YES(尤其廉价 YES)(2026-10-22 14:5x)

**推翻 §123 的"净 −$56.85K、亏损累加器"结论。** 根因:`target_pnl.py` 只加总了
`/positions`(未平仓,且被 10,500 截断),**漏掉了 `/closed-positions`(已完全平仓)的
realized**。用户指出"目标长期一直盈利",经全量数据核实为**真**:
- CLOSED 44,479 笔:`realizedPnl` **+$332,099**,成本(ΣtotalBought×avgPrice)$1,061,477。
- OPEN 17.5–20.5K 笔(API 截断不稳):`realizedPnl` +$96,537,`cashPnl` **−$163,547**,成本 $168,589。
- **终身净 = +332,099 + 96,537 − 163,547 = +$265,090;ROI ≈ 21.6%(成本 ~$1.23M)**。
- 资产级 open∩closed 重叠=0(无重复计算);开放输家 endDate 跨 2026-08/09/10,覆盖全历史。
- `/v2/leaderboard` 报 pnl −$132、volume $10,828 —— volume 比实际($1.2M 成本)小 100 倍,
  **该 leaderboard 口径不可用**,以持仓级数据为准。

**利润机制(38,929 笔 closed 拆解)**:
| 组 | 笔数 | realized | 成本 | ROI |
|---|---:|---:|---:|---:|
| **YES 全部** | 24,209 | **+$305,311** | $314,217 | **97%** |
| YES 0.0–0.1 | 13,909 | +$86,268 | $50,328 | **171%** |
| YES 0.1–0.2 | 3,136 | +$80,036 | $44,750 | **179%** |
| YES 0.2–0.6 | 4,780 | +$133,596 | — | 38–97% |
| NO 全部 | 14,720 | +$57,922 | $631,715 | 9%(0.9–1.0 为 −1%) |

- **引擎 = 买 YES(尤其廉价 YES 0–0.2,ROI 170%+)**:市场系统性**低估温度桶 YES**
  (反转 longshot 偏差),目标以 maker 买在 fair 之下、持有到 $1 兑付;多数归零(开放
  −$163K),少数中奖(closed +$332K),净 +$169K on YES + NO +$58K + 其它 ≈ +$265K。
- **对策略的含义(关键)**:favorite-only(避开 cheap YES)**很可能错了**——它恰好砍掉了
  主要 edge。§200/§202 显示我方 cheap YES 亏,但那是 **~9 天短窗**,而目标的 edge 靠
  **数月里罕见尾部命中**兑现;短窗看不到。**必须按"长期"口径重估:买 YES 跨阶梯
  (含廉价尾部)是否 +EV。**
- 下一步:①新开"YES 全阶梯/廉价 YES"影子臂,按长期口径评估;②用目标 closed 数据做
  入场价-结算的长期 edge 表(替代 §200 短窗表);③重新审视 favorite-only 是否该并入
  YES-buying。

## 136. 净贡献按桶归因:真正引擎=买 YES 0.1–0.6(净 +$220K);最深廉价 YES 与 NO 0.9–1.0 反而亏(2026-10-22 15:0x)

把 closed 赢家与 open 输家按"方向×入场价"合并(closed 48,169 + open 10,500 样本),
算每桶**净贡献 = closed_realized + open_realized + open_cashPnl**:

| 桶 | 净$ | | 桶 | 净$ |
|---|---:|---|---|---:|
| **YES 0.0–0.1** | **−11,585** | | NO 0.0–0.3 | +10,626 |
| **YES 0.1–0.2** | **+89,505** | | NO 0.3–0.8 | +48,375 |
| **YES 0.2–0.3** | +59,127 | | **NO 0.9–1.0** | **−14,816** |
| **YES 0.3–0.4** | +38,649 | | | |
| YES 0.4–0.5 | +21,983 | | | |
| YES 0.5–0.6 | +10,747 | | 合计 | **+243,669** |

- **真正利润引擎 = YES 0.1–0.6(合计约 +$220K)**:买中等概率温度桶的 YES、持有到兑付。
- **最深廉价 YES(0.0–0.1)反而净亏 −$11.6K**(赢家 +$54K 抵不过输家 −$92K)——与
  我方影子 §200 的 cheap-YES 亏一致;**我上一条"廉价 YES 是引擎"说错了,是 0.1–0.6**。
- **NO 0.9–1.0(最"安全"的 favorite)净亏 −$14.8K**;NO 仅 0.3–0.8 小幅正。
- 机制:市场**低估中等概率温度桶 YES(0.1–0.6)**,高估极端尾部与高 NO。目标以 maker
  买 0.1–0.6 的 YES、持有兑付 → 长期净 +$244K。
- **对策略的含义**:favorite-only(只买 >=0.6)恰好**错过了 YES 0.1–0.6 这个主引擎**,
  还吃进了 NO 0.9–1.0 的负项——方向可能整个错了。**需按长期口径重估"买 YES 0.1–0.6"**。
- 待解矛盾:我方 9 天影子 YES 0.1–0.6 结算为负(§200),但目标多月该桶净 +$220K。
  差异可能来自:样本期太短(尾部赢家未累积)/ 入场价(maker 买在 bid vs 我方)/ 我方
  该桶到达结算的多是 naked 补腿残仓。**必须新开"买 YES 0.1–0.6"影子臂按长期口径验证**。

## 137. 新开 shadow_h8mid:只做 YES mid 0.10–0.60 桶的双边,验证目标净引擎(2026-10-22 15:4x)

按 §136(净引擎=YES 0.1–0.6),新增影子臂 `shadow_h8mid`:`--min-mid 0.10
--max-yes-mid 0.60`(只报价 YES mid∈[0.1,0.6] 的桶,双边),排除深度尾部(<0.1)与
高位(>0.6)。新增 `shadow.py --min-mid`(quote_engine 的 min_mid 已有,仅补 CLI)。
- 实测:414 条报价(200 YES/214 NO),底层 YES mid 0.10–0.595,**无深度尾部泄漏**;
  `test_shadow_gate` 通过。用于按**长期口径**检验"买 YES 中段"是否复现目标 +$220K 引擎。
- 与 favorite-only 家族(h8fav6*/h8fav6n)并跑对照:若长期 h8mid 显著为正,说明应放弃
  favorite-only、转向"买 YES 0.1–0.6"(目标真正 edge);若仍为负,则目标 edge 不可
  由我方执行复现(需查入场价/选择)。

## 138. 长期入场价-结算 edge 表(目标全历史 4.32M 股,每股口径) —— 替代短窗 §200(2026-10-22 15:5x)

用 closed(48,169 赢家)+open(10,500 输家)按 (方向, 0.05 价位) 合并,算**净 c/股**:

| 组 | 净 c/股 | 股数 | | 组 | 净 c/股 |
|---|---:|---:|---|---|---:|
| YES 0.10–0.15 | **+23.0** | 219K | | NO 0.00–0.50 | +2~+10 |
| YES 0.15–0.20 | +23.7 | 165K | | NO 0.50–0.85 | +0.5~+6 |
| YES 0.20–0.30 | +22.1/+18.2 | 150K/121K | | **NO 0.90–0.95** | **−3.4** |
| YES 0.30–0.60 | +17~+21 | 1.05M 合计 | | **NO 0.95–1.00** | **−11.2** |
| **YES 0.05–0.10** | **−1.43** | 1.98M | | | |
| YES 0.00–0.05 | +18.2 | 87K | | | |

- **YES 0.10–0.60 统一 +17~+24c/股 = 主引擎**;YES 0.05–0.10 净 −1.4c(深尾);NO 0.90–1.00 净 −3~−11c。
- 合计:YES +6.77c/股(3.15M 股)、NO +2.60c/股(1.17M 股)、**全盘 +5.64c/股(+$244K)**。
- **与短窗 §200 的对比(关键教训)**:§200(7.7h)只看到 0.6–0.7/0.9–1.0 正、cheap 负,据此得出
  favorite-only;但长期表显示**主引擎是 YES 0.10–0.60(+20c/股)**,短窗那几档没赢够所以
  看不见。**短窗会把策略带偏**;这解释了为何我方 9 天影子 YES 0.1–0.6 为负、而目标长期为正。
- 结论:**正确方向 = 买 YES 0.10–0.60(可含该桶 NO)**,而非 favorite-only;`h8mid` 正是此实验。

## 139. 【重大更正 2】完整数据下目标净 +$31.8K(非 +$265K);真 edge=成对 merge 套利,裸单腿吃光利润(2026-10-22 16:4x)

§135–§138 的 “+$265K / 买 YES 0.1–0.6 是引擎” **建立在截断数据上,结论作废**。用稳定排序
全量重抓后(closed 57,681、open 20,804,见 `TARGET_LONGTERM_ANALYSIS.md`):

- **closed 已实现 +$46,223**(旧 48,169 文件 +$300,385 漏了 9,512 条、合计 **−$254,076**,
  几乎全是亏损 NO 单);**open 净 −$14,456**(旧 10,500 只含最大单,补入的小额单其实为正)。
- **5–10 月 6 个完整月净 +$31,767,每月都为正**(5月+2.3K/6月+2.4K/7月+7.5K/8月+5.9K/9月+10.3K/10月+3.4K;
  3月+$1、4月−$2 可忽略),但仅占 $2.19M 生命周期买入额的 **1.45%**(0.54¢/股)——
  是薄利高频,不是印钞机。
- **按 condition 拆解(关键)**:成对(YES+NO 并 merge)15,473 条件 **+$168,026**(pair cost
  中位 0.978、59% <$1、60% 为正、ROI≈12.8%)= **真 edge**;裸 YES 15,615 条件 **−$39,149**;
  裸 NO 11,120 条件 **−$82,654**;open 残留 −$14,456。**套利 +$168K 被裸单腿 −$136K 吃掉,
  只剩 +$32K。**
- **§136/§138 的 “买 YES 0.1–0.6 = +$220K” 是 merge 记账假象**(利润记 YES 腿、成本记 NO 腿);
  裸 YES 条件实测 **−$39K**。因此**不要按“买 YES 中段”复制目标**——那是亏钱的一半。
- **应复制**:只在 **pair cost<1(≤0.98)** 时双边成交并立即 merge 的市场中性套利 + 高分散小单;
  **应避免**:裸单腿持有到归零(必须严格成对完成率/库存上限)。
- 下一步:新增“成对 merge 套利”影子臂,验证我方成交能否复现 ~2¢/股;h8mid 继续并跑作对照。

## 140. 我方策略净值分解:merge 赚、裸腿亏,尚未证明净正;新增 flatten 实验 h8parb(2026-10-22 16:5x)

把 §139 的“目标=成对套利 + 裸腿拖累”套到**我方影子盘**上,发现我们**复现了同一个问题**:

- 全 17 个臂累计 **4,630 次真实结算,合计 −$15,950**(settle P&L 全为负)。
- `arm_net.py` 逐臂分解(merge 收益 / flatten / settle / 裸腿按最新盘口 MTM):
  | 臂 | merge$ | 裸腿成本 | 裸腿MTM | **MARKED$** |
  |---|---:|---:|---:|---:|
  | h8fs10 | +348 | 7,627 | 6,989 | **−290** |
  | h8fs7 | +179 | 5,917 | 5,574 | **−164** |
  | h8fav6f | +232 | 7,658 | 7,412 | **−13**(最接近打平) |
  | h8mid | +9 | 452 | 420 | **−23** |
  → **merge 收益基本被裸单腿的浮亏/结算亏吃光**。裸腿构成上,`h8fs10` 还压着 2,292 股
  廉价 YES(均价 0.28,毒侧);`h8fav6f` 裸腿几乎全是高价 favorite NO(0.79),所以最接近打平。
- 结论:**我方目前只是复现了目标的结构,没有超越它**。要净正,必须“保住 merge edge + 砍掉裸腿 bleed”。

**已实现修复(本轮)**:`shadow.py` 新增 `--flatten-naked`(默认关):每轮 merge 后,把某桶
“多出来的一边”裸腿按当前 touch bid 卖出并记账,把**不确定的结算亏损(实测约 −7c/股)换成
已知的小价差成本(约 1–2c/股)**。`test_flatten.py` 6 用例通过(含减超额量、flatten_min、
max_loss_frac 门控)。全量 77 测试通过。
- 新臂 **`shadow_h8parb`** = `h8fs7` 完全相同配置 + `--flatten-naked --flatten-max-loss-frac 0.25`
  (干净 A/B:h8fs7 持有 vs h8parb 平仓)。已由 watchdog 拉起(pid 21058,报价 424 桶,flatten ON)。
- 评估:用 `arm_net.py` 逐臂看 merge/flatten/settle/MARKED;决定性指标是**未来 cohort 的真实
  settle + flatten 合计净值**,而非日内 merge 账面。等 10-22 cohort(今晚 20:00 CST 关市)结算后对比。

## 141. 目标成对完成极快(中位 1.2min):flatten 宽限期 900s 不会误伤配对;h8parb 评估规则(2026-10-22 17:0x)

> **2026-10-23 01:5x 更正（以此为准）**：四个完整 24h 窗口（§229）显示首腿间隔中位
> **4.1–5.2h**、首买→首 MERGE 中位 **1.0–2.0h**、15 分钟内完成仅 **4%–8%**。本节
> “中位 1.2min、86% 在 5min 内”无法复现，不能再作为 900s flatten 的依据；15min grace
> 会误杀大部分配对。`h8parb` 的评估仍需基于真实 cohort，但默认风控不能假设秒级配对。

从目标活动(10-09→10-13 与 10-21→10-22,共解析约 9,873 事件/866 个买入条件)统计
“首次 BUY → 首次 MERGE”的时延:
- 中位 **1.2 min**、p25 0.7、p75 2.5、p90 6.9;**86% 在 5min 内、95% 在 15min 内、96% 在 30min 内**完成配对。
- 含义:目标的成对是**秒级/分钟级**完成的;我方 `--flatten-grace 900`(15min)足够让
  95% 的可配对腿先完成,只把约 5% 的“慢配”裸腿平仓——不会误杀 merge edge。若后续想更
  快降敞口,可再开 grace=300 的臂做敏感性对照。

**h8parb(flatten)vs h8fs7(hold)预注册评估规则(写于数据之前)**:
- 只用**真实结算 + flatten 记账**,不用日内 merge 账面;评估窗口为 h8parb 启动后新产生的
  cohort(10-22 及以后)。
- 判据:① 同一 cohort 内 `MARKED = merge + flatten + settle + (裸腿MTM−成本)` 逐日对比;
  ② h8parb 的 **flatten+settle 合计**应优于 h8fs7 的 settle 合计(即平仓确实省下亏损);
  ③ 若 h8parb 的裸腿敞口(未平仓成本)显著低于 h8fs7 且 net 不劣 → flatten 有效;
  ④ 若 flatten 成本(小价差)反而超过持有到结算的亏损 → 关掉 flatten,回退持有。
- 只有当一个**完全结算的 cohort** 在 h8parb 上 net>0,才把它列为实盘候选;否则继续优化。

## 142. 持有裸腿的真实代价 ≈ −8.65c/股 vs flatten 价差 ~1–2c/股:flatten 理论上能省 ~6c/股(2026-10-22 16:5x)

把全 48 个影子臂的 settle 事件汇总(4,821 次、200,800 股已结算):
- **合计 settle P&L −$17,375 = −8.65c/股**。老对称臂样本最大最稳:shadow −7.48c、vg −7.30c、
  e2 −8.20c、nc −8.64c、rs −10.49c、ct −9.53c、c1k −10.09c。
- 含义:把裸腿**持有到结算**,每股平均亏约 8.65c。而 `flatten_naked` 在 touch bid 卖出,
  成本只是买卖价差 ~1–2c/股(且 `--flatten-max-loss-frac` 可挡住深度亏损单不卖)。
- 因此 **flatten 预期能把裸腿代价从 ~8.65c 降到 ~1–2c,每股省约 6c**;只要不误杀配对
  (宽限 900s 已证目标 95% 配对在 15min 内完成),就应显著改善净值。
- 待验证:flatten 的真实成交假设(按 touch bid 卖出、假设有外部深度)是否成立;以及
  `max_loss_frac` 门槛(0.25 偏松,后续测 0.10 更紧的门槛)。h8parb(0.25) 已在跑,
  与 h8fs7(持有)构成 A/B。

## 143. flatten 反事实回测:已结算裸腿若按成本 −2% 平仓可省 ~$16K;但有“放弃赢家”取舍(2026-10-22 17:0x)

对全部已结算裸腿(4,821 条、200,801 股、成本 $50,225、兑付 $32,850、实际 pnl −$17,375,
胜率仅 27%、均价 0.25)做反事实:若在成交后按 **成本×(1−x)** 立即平仓:

| 平仓亏损 x | 反事实 pnl | vs 实际(−$17,375) |
|---|---:|---:|
| 1% | −$502 | **+$16,873** |
| 2% | −$1,005 | **+$16,370** |
| 5% | −$2,511 | +$14,864 |
| 10% | −$5,023 | +$12,352 |
| 25% | −$12,556 | +$4,819 |

- **方向明确**:持有到结算平均 −8.65c/股,远差于平仓的 1–2c 价差成本;即便平仓亏损到 10% 仍更优。
- **必须记住的取舍**:该反事实是“全平”,会**放弃 27% 会赢的腿**(它们本来兑付 $1)。赢家多在
  高价 favorite 侧;所以更优的规则可能是**“便宜的、大概率归零的裸腿平仓;高价的 favorite 裸腿
  持有到兑付”**(按 entry 价分侧)。当前 h8parb 用 min_yes_mid 0.10/max 0.70,腿价居中,先看
  全平基线;若结果显示“平仓伤到赢家”,再加 `--flatten-max-entry 0.5` 只平便宜腿。
- 真实假设:反事实按“成交即平仓”算;实际有 15min 宽限,残腿可能已逆向漂移,故实际改善会小于
  上表(但方向不变)。等 h8parb 真实 flatten 记账验证。

## 144. 实测:h8parb 全平会平掉高价 favorite(放弃 ~$1.13 潜在兑付),加 entry 门槛 h8parb_c(2026-10-22 17:0x)

h8parb(flatten all)首个真实 flatten(17:06)平掉的是 **NO@0.88(avg0.89)、NO@0.94(avg0.942)**
两条**高价 favorite**,flatten pnl 仅 −$0.05/−$0.01。但它们大概率结算成 $1:
- NO 0.89×5 若兑付 → +$0.55;NO 0.942×10 → +$0.58;合计约 **+$1.13 被放弃**,只换来 $0.06 价差节省。
- 结论:**全平错误——必须保留高价 favorite(大概率赢),只平便宜腿(大概率归零)**。

已实现 `--flatten-max-entry`(avg entry ≤ 阈值才平,否则持有),8 用例通过。三臂 A/B:
- `h8fs7` = 持有全部(对照)
- `h8parb` = 全平(naive 基线,已证会弃赢家)
- `h8parb_c` = **只平 avg≤0.5 的便宜腿、保留 favorite**(精修,17:08 已启动)
预期 `h8parb_c > h8fs7 > h8parb`。评估仍以“完全结算 cohort 的真实 net”为准。
> 注意:shadow 的 realized 只记 flatten 当时的 pnl(−$0.06),**看不到被放弃的 $1.13**;
> 所以必须靠同配置 A/B(h8fs7 持有 vs h8parb 平仓)在同一 cohort 上对比,才能看到真实代价。

## 145. 裸腿结算亏损是普遍现象(大样本臂 −7~−10c/股),但高价 favorite 接近公允 → “平便宜、留 favorite”设计成立(2026-10-22 17:1x)

按臂统计 settle 的每股盈亏(≥8 次结算):
- 大样本对称臂普遍 **−7~−10c/股**:shadow −7.47、vg −7.30、e2 −8.20、nc −8.56、rs −9.48、
  ct −9.52、c1k −10.04。
- h8 臂小样本噪声大:h8s5 −14.2c(24 次)、h8f50 −22.9c(22 次)、h5k −1.8c(27 次)、
  c8k +1.3c(29 次)。→ **裸腿 bleed 不是对称臂独有,而是普遍负;不能靠“换 config”天然规避。**
- 但**高价 favorite 更接近公允**:h8parb 实测把 NO@0.88(avg0.89)平在 0.88 只亏 $0.05,
  而若按市价 0.89 真概率持有,EV≈0(赢 +0.11/输 −0.89 相抵)。说明:**便宜腿(大概率归零)
  该平,高价 favorite(近公允)该持有到兑付**。
- 故设计确定:`h8parb_c` = **avg≤0.5 平仓 + >0.5 持有**;三臂 A/B(h8fs7 全持 / h8parb 全平 /
  h8parb_c 平便宜留 favorite)正在跑,谁赢由真实结算决定,不预设。
- 实测:h8parb 已 flatten 16 笔、144 股、−$0.97(−0.67c/股)——平仓价差成本确实很低(<1c),
  与“持有 −8.65c”形成鲜明对比;问题只在“是否误平赢家”,由 entry 门槛解决。

## 146. 三臂 A/B 实盘按设计分化:h8parb_c 只平便宜腿、零 favorite;arm_net 加 --since 同窗口对比(2026-10-22 17:2x)

- **entry 门槛实盘生效**:`h8parb_c` 已 flatten 2 笔,entry=[0.47, 0.50](全部 ≤0.5,0 条 favorite),
  −$0.10/10 股 = **−1.0c/股**;`h8parb`(全平)已 flatten 103 笔,entry 覆盖 0.02–0.96,
  其中 **46 条 >0.5 是 favorite**,−$23.06/856 股 = **−2.69c/股**(且放弃这些 favorite 的兑付上行)。
- 结论:**设计正确**——只平便宜腿(大概率归零)成本 ~1c/股,保留 favorite 的上行;全平既亏价差又弃赢家。
- `arm_net.py` 新增 `--since <epoch>`:只统计某时刻后的事件,用于三臂**同窗口**公平对比
  (三臂启动时间不同,全时口径会被 h8fs7 的历史裸腿书污染)。
- 三臂现状(均同 quoting 配置):`h8fs7` 持有全部 / `h8parb` 全平 / `h8parb_c` 平便宜留 favorite。
  预期 `h8parb_c ≥ h8fs7 ≫ h8parb`;最终以 10-22 cohort 真实结算(今晚 20:00 CST 关市)为准。

## 147. 重要反转:favorite 是系统性高估、持有会亏(目标 NO0.95–1.0 −11.2c/股;10-20 locked>98c 9 条 −$193)→ “留 favorite”未必对,交三臂 A/B 定夺(2026-10-22 17:3x)

此前 §144/§145 我倾向“平便宜腿、留高价 favorite”。但两条证据指向相反:
- **目标完整数据 §138**:NO 0.95–1.00 净 **−11.2c/股**、NO 0.90–0.95 −3.4c/股——**接近确定的
  favorite 系统性高估,持有到兑付是亏的**(§136 同向:NO 0.9–1.0 净 −$14.8K)。
- **10-20 cohort_mark**:`data/shadow` 的 9 个“locked>98c”仓位成本 $195.70、现值仅 $2.22
  (**−$193.48**)——看似锁定的 favorite 整批崩掉。
- 含义:持有 favorite 并非安全;**全平(h8parb,−2.69c/股价差)可能优于持有(−11c/股)**。
  但单笔实盘例(NO@0.88 平 −$0.05 vs 若赢 +$0.55)又提示赢家会被弃。**方向不确定,必须实测。**

**因此不预设结论**,让三臂 A/B 用真实结算裁决:
- `h8fs7` 全持有 / `h8parb` 全平 / `h8parb_c` 平便宜留 favorite。
- 关键指标:同一完全结算 cohort 的 `merge+flatten+settle` 净额(用 `arm_net --since`)。
- 谁净额最高谁赢;若“全平”胜出,说明 favorite 也应平;若“留 favorite”胜出,说明目标那批
  favorite 亏损是其自身逆向选择、非普遍规律。

## 148. 决定性更正:按腿自身入场价,favorite YES 赚(+11~20c/股)、favorite NO 大亏(0.85–1.0 档 −12.7~−23.6c/股)→ “留 favorite”错,全平更优(2026-10-22 17:4x)

用**完整**目标数据(closed 57,681 + open 20,804),按每条腿自身 avgPrice 分桶(不是 YES 等价价):

| 方向 | 入场价 | n | 净$ | 股数 | c/股 |
|---|---|---:|---:|---:|---:|
| Yes | 0.85–0.90 | 17 | +126 | 1,084 | **+11.6** |
| Yes | 0.90–0.95 | 23 | +281 | 1,385 | **+20.3** |
| No | 0.85–0.90 | 3,024 | −31,604 | 248,124 | **−12.7** |
| No | 0.90–0.95 | 4,780 | −60,106 | 355,726 | **−16.9** |
| No | 0.95–1.00 | 5,255 | −57,401 | 243,688 | **−23.6** |

- **favorite YES 赢钱(命中兑付 $1);favorite NO 系统性大亏**(大样本 85 万股)——市场高估
  “几乎不会命中”的 NO,尾部命中率高于定价。
- **我方裸腿恰是 NO 为主**:h8fs10 裸腿 9,011 股 NO@0.774 vs 2,292 股 YES@0.276;h8parb_c 亦然。
  → **持有这些 favorite NO 到结算会大亏(目标同档 −12.7~−23.6c);按 bid 平仓只亏 ~2.7c,
  全平明显更优。**
- **更正 §144/§145 的“留 favorite”倾向**:那只对 favorite YES 成立;对 NO favorite 应平仓。
  因此 `h8parb`(全平)很可能优于 `h8parb_c`(留 favorite NO)和 `h8fs7`(全持有)。
- 三臂 A/B 继续跑,用真实结算确认;若全平胜出,则最终策略=**成对 merge 套利 + 全平裸腿**。

## 149. 【更正 §148】merge 记账 + open 幸存者偏差双重污染;干净口径下“便宜腿亏、favorite 腿接近公允”→ h8parb_c(平便宜留 favorite)才是对的(2026-10-22 17:4x)

§148 用“目标 closed+open 按腿自身价的 net c/股”得出“favorite NO 亏 −12~−24c”,**是错的**,有两个偏差:
1. **closed 的 realizedPnl 含 merge 记账**:NO 腿常被当作配对成本腿,realized 亏损不代表“持有到结算”亏。
2. **open 持仓有幸存者偏差**:赢家被 REDEEM/MERGE 进了 closed,**留在 open 的几乎都是输家**——所以 open 一律显示负(实测 open 纯结算 −10.3c/股,连 favorite 都 −44c/股,正是“留下的都是输家”)。

**最干净的口径 = 影子盘自己的 settle 事件**(市场关市时仍在手的仓位,含赢家兑付 $1、也含输家归零,无偏):
- 全体 48 臂:4,821 次结算、200,801 股、−$17,375 = **−8.65c/股**(主要来自对称臂的便宜腿)。
- **h8 类臂几乎打平**:h5k −1.8c、c8k +1.3c、c8s5 −1.4c;对称臂 −7~−10c。
- 结论:**便宜腿(<0.5)持有大亏(→应平仓,省 ~6-8c);favorite 腿(>0.5)持有接近公允(→应保留,别为省 2-3c 价差弃掉)**。

**因此最终策略设计回到 `h8parb_c`:平便宜腿 + 留 favorite**(§144/§145 方向对,§148 的“全平”结论作废)。
- `h8parb`(全平)会对 ~fair 的 favorite 也付 2-3c 价差 → 略亏;
- `h8fs7`(全持有)会把便宜腿持有到归零 → 大亏;
- `h8parb_c`(平便宜留 favorite)理论最优。
- 10-22 结算前投影(用目标 P(win) 分桶)每股净:h8parb_c **+5.97c** > h8fs7 +5.75c > h8parb +5.4c(仅方向参考,以真实结算为准)。

## 150. 定论:影子盘真实结算按入场价分桶——便宜腿 −10.2c/股、favorite 腿 −0.1c/股(基本公允)→ h8parb_c 确为最优设计(2026-10-22 17:5x)

用**影子盘自己的 settle 事件**(cost=payout−pnl、avg=cost/股,无偏,含赢家)按入场价分桶(4,968 次、207,098 股):

| 入场价 | n | 股数 | pnl$ | c/股 |
|---|---:|---:|---:|---:|
| 0.0–0.1 | 1,662 | 66,050 | −3,544 | −5.4 |
| 0.1–0.2 | 836 | 51,485 | −5,260 | −10.2 |
| 0.2–0.3 | 480 | 27,899 | −4,823 | **−17.3** |
| 0.3–0.4 | 411 | 17,532 | −2,569 | −14.7 |
| 0.4–0.5 | 280 | 10,630 | −1,538 | −14.5 |
| 0.5–0.6 | 330 | 11,234 | −500 | −4.4 |
| 0.6–0.7 | 310 | 8,824 | +589 | +6.7 |
| 0.7–0.8 | 278 | 7,649 | −533 | −7.0 |
| 0.8–0.9 | 250 | 3,928 | +260 | +6.6 |
| 0.9–1.0 | 131 | 1,867 | +142 | +7.6 |
| **合计** | 4,968 | 207,098 | −17,777 | **−8.6** |

- **便宜腿 <0.5:−10.22c/股**;**favorite ≥0.5:−0.12c/股(基本公允)**。
- 最差区是 **0.2–0.5(−15~−17c)**;≥0.6 基本为正。
- 结论:**平 <0.5(甚至 <0.6 更稳)、留 ≥0.6 favorite**。h8parb_c(阈值 0.5)方向正确;
  若要更稳可把阈值提到 0.6(0.5–0.6 档仍 −4.4c)。全平(h8parb)会把 ~fair 的 favorite 也付价差;
  全持有(h8fs7)会把便宜腿持有到 −10c。**h8parb_c 确为最优设计**,等 10-22 结算确认。

## 151. 候选排名(结算前):旧 favorite-only `h8fav6f` 仍是最优——10-22 每股 merge +6.24c、全时 MARKED +$36(唯一为正);flatten 臂是挑战者(2026-10-22 17:4x)

同 cohort 对比(10-22,结算前仅 merge,settle=0):
| 臂 | merge$ | 股数 | c/股 | 说明 |
|---|---:|---:|---:|---|
| **h8fav6f**(favorite-only) | +227.4 | 3,644 | **+6.24** | 只开 ≥0.6 腿+机会性配对;裸腿是 favorite |
| h8fav6g(0.8 加权) | +116.4 | 2,847 | +4.09 | |
| h8fs7(0.1–0.7 全开) | +168.9 | 3,717 | +4.54 | 加了便宜腿,每股 merge 被稀释 |
| h8parb_c(平便宜留 favorite) | +2.6 | 131 | +0.94 | 刚起,样本小 |

全时 MARKED(merge + 裸腿MTM−成本):**h8fav6f +$36(唯一正)**;h8fav6g −$202;h8parb_c −$0.7。
- h8fav6f 裸腿构成:几乎全是高价 favorite(天然不持便宜腿),按 §150 favorite 结算 ~flat,故其 merge 利润
  基本能留下 → **favorite-only(只开 favorite + 机会性配对)是当前最优,且不需要 flatten**(因为它根本不
  initiate 便宜腿)。
- 含义:**最简最优 = favorite-only;flatten 是“若坚持 quote 便宜/中段腿”时的补救**。若 favorite-only
  的 10-22 真实结算为正,它就是最终形态,无需引入 flatten 复杂度。
- 待 10-22 结算确认:h8fav6f vs h8parb_c vs h8fs7 的真实每股价净额。

## 152. 逆向选择核查:favorite-only 成交后漂移可控(pickoff 34.8%、−0.68c),影子 merge edge(~5-6c)扣后仍正;h8parb_c 31.4%(2026-10-22 17:4x)

`adverse_selection.py`(fill 后 +10min/+1h 的 mid 漂移):
- **h8fav6f**:+10min n=2707 均值 drift **−0.68c**、中位 +0.30c、pickoff(<-1c) **34.8%**;+1h 均值 −0.74c、pickoff 42%。
- **h8parb_c**:+10min 均值 −0.09c、中位 0.0、pickoff **31.4%**。
- 解读:成交后中位漂移为正(多数成交不被砸),均值 −0.7c 是尾部 pickoff;我们 merge 中位 ~1.2min,
  所以 +10min 口径更相关。**merge edge ~5-6c 扣掉 ~0.7c 逆向选择,净仍 ~5c** → 影子盘收益可信,
  不是“假设必成交”的幻觉。两臂 pickoff 均 <35% 门槛。
- 注意:+1h pickoff 升到 42%,说明“配对越慢、被砸越多”——进一步支持**尽快 merge / 平便宜腿**。

## 153. favorite 家族稳健:10-22 每股 merge edge 普遍 6–7c;h8fav6f 绝对最高、h8fav6jf 每股最高(2026-10-22 17:4x)

同 cohort(10-22,结算前 merge)对比全部 favorite 家族:
| 臂 | merge$ | 股数 | c/股 | fills |
|---|---:|---:|---:|---:|
| h8fav6jf(join+size10) | 177.6 | 2,591 | **6.85** | 2,217 |
| h8fav6n(NO-only) | 161.2 | 2,449 | 6.58 | 1,896 |
| **h8fav6f** | **227.6** | 3,649 | 6.24 | 2,726 |
| h8fav6c10(cycle10) | 186.2 | 3,003 | 6.20 | 2,432 |
| h8fav6f_e5(min_edge 0.5c) | 192.1 | 3,277 | 5.86 | 2,508 |
| h8fav6g / fav7 / fav6w / fav6 | 39–117 | — | 3.6–4.1 | — |

- 结论:favorite-only 的 merge edge **跨配置稳定在 6–7c/股**(非单臂侥幸);`h8fav6f` 绝对收益最高
  ($227.6, fills 最多),`h8fav6jf`(join touch)每股最高但成交略少。**参数已较好,无明显更优配置**。
- 最终候选仍以“merge edge 高 + 裸腿 favorite 结算 ~flat”综合,由 10-22 真实结算定 h8fav6f vs h8fav6jf。

## 154. 【超越目标的杠杆】favorite 腿放大到 rewardsMinSize=20:奖励上限 ~$1,284/天(164 市场);size 5/10 为 $0(2026-10-22 17:5x)

`reward_watch.py`(按臂实际挂单估算奖励 run-rate 上限 = daily_rate × ourQmin/(ourQmin+可见touch竞争)):
- **`h8fav6f20`(favorite 腿 size 20):估计奖励上限 ≈ $1,283.56/天,覆盖 164 个市场**(compQ 多为 0)。
- `h8fav6f`(size 5/10,<rewardsMinSize 20):**$0/天**(完全不达标,拿不到)。
- 这正是 §115 说的“目标 size5 拿不到奖励”;favorite-only 放大到 20 就能**在 merge edge(~$250/天)
  之外再叠加奖励**——是超越目标(+$32K/7mo ≈ $150/天)最现实的路径。

**重要 caveat**:
1. $1,284/天是**上限**(假设 compQ=0、无更深的竞争);真实份额 = ourQmin/(ourQmin+全部竞争),
   实际可能只有 10–30% → 仍 ~$130–390/天,与目标同量级或更高,且是额外收益。
2. 奖励**不在影子盘 P&L 里**(shadow 不建模奖励),所以 h8fav6f20 的 shadow 净值不体现这块;
   **必须实盘首日单独记账验证**(Polymarket 按日 epoch 发放)。
3. size 20 放大 naked 风险:单个 favorite 若爆冷,亏 20×0.85≈$17;但 favorite 爆冷概率低,
   且 $8k 敞口内可控。需实盘观察。
4. 结论:**实盘候选 = favorite-only + favorite 腿 size=rewardsMinSize(20)**,目标 = merge edge
   + 奖励双收;奖励上限 $1.28k/天,实盘实测份额。这比“只追 merge edge”更可能超越目标。

## 155. 奖励策略资金可行性:h8fav6f20 挂单名义额 $3,995(<$8k),奖励上限 $1,284/天 = $321/天每$1000名义额(2026-10-22 17:5x)

核 h8fav6f20 当前活跃挂单:253 档(250 档 size20 + 3 档 size5),**resting notional 仅 $3,995**,
远低于 $8k 敞口上限 → **favorite 腿放大到 rewardsMinSize 在 $8k 资金内完全可行**。
- 奖励上限 $1,284/天 ÷ $3,995 名义 = **$321/天 每 $1,000 名义额**(上限口径,compQ=0)。
- 即便真实只拿到 10–30% 份额,仍是 **$128–385/天**,叠加 merge edge(~$250/天)→ 明显高于目标 ~$150/天。
- 结论:**$8k 足以跑“favorite-only + fav-size20 抓奖励”**,且名义额有余量(可覆盖更多市场或应对竞争加价)。
  实盘演练时:①记录 resting notional 与 reward 记账;②监控 fill 后预算占用(merge 回收是否足以维持覆盖);
  ③若奖励份额太低,再提 size/缩市场。

## 156. 5 天历史 tape 离线回测:merge 配对率 r=0.77–0.87(远高于盈亏平衡 1/3)→ 策略结构性 +EV(2026-10-22 17:5x)

`backtest_fillmix.py --days 5`(355k prints / 2.1M books,print-vs-book 回放):
| 配置 | buckets | fills | f/bkt/h | r_all | r_mat |
|---|---:|---:|---:|---:|---:|
| all wide .15 | 4,068 | 176,543 | 1.75 | 0.773 | 0.778 |
| all tight .05 | 4,068 | 144,060 | 1.42 | 0.794 | 0.799 |
| highest wide .15 | 3,095 | 167,816 | 2.44 | **0.857** | 0.863 |
| highest tight .05 | 3,095 | 137,743 | 2.00 | 0.860 | 0.866 |
| highest y<=0.7 | 3,095 | 159,796 | 2.33 | **0.855** | 0.861 |
| highest y<=0.5 | 3,095 | 136,658 | 1.99 | 0.849 | 0.854 |

- **r = P(两腿都成交 | 至少一腿成交) ≈ 0.85(highest-only)**,而 `simulate.py` 的盈亏平衡是 **r=1/3**。
  按 EV = spread×(r−(1−r)/2):r=0.85、pair spread ~6c → **EV ≈ 4.6c/股**,与影子盘实测 merge edge
  (5–6c)一致。**策略结构性 +EV,不需要等今晚结算即可确认方向。**
- caveat:fill_model 忽略队列(§62),fills 偏高;但“条件配对率 r”对队列不敏感(能成交即大概率配成),
  故 r≈0.85 可信度较高。这解释了为何 favorite-only 长期能赚:配对率高 + pair spread 正。
- 结论:merge 策略**不是运气**,是结构性的(85% 配对、6c spread);配合 favorite-only 避免便宜腿、
  size20 抓奖励,是可持续的长期盈利形态。

## 157. 诚实修正 merge edge:h8fav6f 实际 pair cost 中位 0.968(≈3.2c),均值 5.3c 是被尾部拉高;典型 edge ~3c 非 5-6c(2026-10-22 18:0x)

之前报“merge edge 5-6c”用的是**均值**,但影子盘实际 merge 的 pair cost 分布:
- h8fav6f:pair_cost p10=0.879 p25=0.936 **median=0.968** p75=0.980 p90=0.987 → **中位 edge 仅 3.2c**;均值 5.3c 被 p10 低尾(12c)拉高。
- h8fs7:median 0.973(2.7c),均值 3.9c。
- 对照历史 tape 快照:highest-temp 双边成本(yes_bid+no_bid)中位 **0.986(1.4c)**、p25 0.970、p10 0.950,100% <1。
- 解读:影子盘在**较早、较宽**的盘口挂单成交,故 pair cost(0.968)优于“当前临近结算”的窄盘口(0.986);
  但真实执行会介于两者之间。**典型 merge edge ≈ 3c/股(中位),不是 5-6c;均值 5.3c 是尾部驱动。**
- 扣逆向选择 ~0.7c 后,典型净 edge ~2.3c/股,尾部均 ~4.6c。**策略仍 +EV(配对率 0.85>>1/3),但预期收益应
  按“中位 3c”而非“均值 5-6c”来估。** 实盘演练须以真实 fill 的 pair cost 为准,别被均值误导。

## 158. 关键运维:UMA 结算以“天”计且会卡住 → 影子 G6 不是今晚能确认的,不应无限期阻塞实盘(2026-10-22 20:1x)

真实时间推进到 20:06(10-22 于 20:00 CST 关市)后核查结算节奏:
- **10-20**(已关市 ~2 天):今天 13:22→19:42 从 47/195 → 189/195(6.5h 推进 140 个),仍未 100%。
- **10-21**(24h 前关市):15:42→19:44 **一直卡在 20/125(16%),4 小时零进展**。
- **10-22**(刚关市):0/135;各臂 10-22 settle 事件 0。
- 含义:**影子 G6(10-22 ≥80% 结算)需要 1–2 天以上,且 10-21 显示可能长时间卡住**。
  在会话里等 G6 不现实;它不该无限期阻塞实盘决策。

**离线验证已完成(可替代“等结算”作为方向确认)**:
- 配对率 r=0.855–0.869(5 天历史 tape,远高于盈亏平衡 1/3)。
- merge edge 中位 pair cost 0.968(≈3.2c/股),均值 5.3c(尾部);逆向选择 pickoff 34.8%、−0.68c。
- 结论:**策略结构性 +EV,方向已定**;结算只是“慢确认”,不是“未知风险”。

**对计划的调整建议**:
1. **不再无限期等影子 G6**;G6 继续后台自动跑,作为事后确认(1–2 天后)。
2. 用 **$8k 实盘小资金演练**作为更快、更真实的验证:实盘能**即时**观察到 fill/merge/奖励
   (结算仍慢,但不必等全部结算即可判断成交质量与 make/merge 是否如影子盘)。
3. 首日重点:真实 pair cost、合并率、奖励记账、有无异常(未配对腿、撤单、拒单)。
> 这是“到实盘”的依据:离线能证明的都证完了,剩下三项(真实成交、奖励、慢结算)只能实盘观察。

## 159. 【重要诚实修正】含真实结算的历史回测给出与影子盘相反的结论:对称 −2.43c/股 → 离线证据矛盾,策略 +EV 未被证实,实盘成为决定性一步(2026-10-22 20:1x)

`backtest_fav_pnl.py`(fill_model 当前盘口成交 + `settled_cache` 真实赢家)在 5 天 tape/1,358 个已结算条件上回放:

| 配置 | fills | shares | pairs | merge$ | settle(已结算)$ | 裸腿 | **TOTAL** | c/股 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fav-only (leg≥0.6, yes_mid≤0.7) | 69,965 | 2.48M | 38,903 | −13,163 | −28,437 | 2.40M | **−41,599** | **−1.68** |
| fav-only (leg≥0.7) | 47,114 | 1.80M | 63 | −29 | −16,803 | 1.80M | −16,832 | −0.94 |
| symmetric (all) | 242,878 | 7.15M | 2.60M | **−3,107** | **−170,597** | 1.96M | **−173,704** | **−2.43** |

- **fill_model 按“打印时的当前盘口”成交(激进重挂);影子盘按“挂单时的旧盘口(陈旧报价)”成交(被动)。**
  两者对成交价假设相反,导致 影子 merge +5c vs 回测 merge ≈打平/−。这是**模型假设的分歧,不是数据错误**。
- 更关键:**fav-only 在 fill_model 里 r 崩到 0.027**——因为它只挂 ≥0.6 的一条腿,而同一桶另一腿必 <0.4,**永远无法靠“两腿都挂”配对**;影子的 +5c 配对依赖
  **quote_engine 的“补对例外”**(持有 favorite 后低价挂另一腿),fill_model 未建模。所以该回测对 fav-only **无效**,但对对称策略有效。
- **对对称策略的结论可信**:merge ≈打平、裸腿结算 −$170K → **−2.43c/股**,与影子 symmetric arm(−1.3c/股)方向一致 → **对称策略确实亏**。
- **对 fav-only 的结论仍不确定**:影子(+5c merge,陈旧报价)与保守回测(当前盘口,亏)矛盾;真相取决于**真实成交能否拿到优于当前 touch 的价格**——这**只有实盘能判定**。

**结论(必须诚实)**:
1. 之前“策略结构性 +EV(r=0.85、edge 3c)”的乐观结论**建立在影子盘的陈旧报价假设上,未被真实结算证实**。
2. 保守口径(当前盘口成交)下,fav-only 与 symmetric 都可能亏;+EV 的关键是**成交价优势(被动挂单/队列位置)**。
3. **因此实盘不是“锦上添花”,而是唯一能判定策略是否真赚钱的一步**。$8k 小资金演练要重点测:真实 fill 的 pair cost vs 当时中价、pickoff、merge 率。

## 160. 精确修正 §159:保守回测“判死”的是对称策略,不是 favorite-only;fav-only 的 +EV 取决于“补对”成交价(离线无法建模)(2026-10-22 20:2x)

§159 把“保守回测 −2.43c/股”当成对整体策略的否决,**过度概括了**。精确区分:
1. **对称策略(无 min_leg)**:fill_model 两腿都能挂、配对有效 → 回测 −2.43c/股**可信**,且与影子
   symmetric arm(−1.3c/股)同向 → **对称策略确认亏损**(便宜裸腿结算 −$170K 吃掉了一切)。**对称判死。**
2. **favorite-only(min_leg 0.60)**:fill_model 只挂 ≥0.6 的一条腿,**未建模 quote_engine 的“补对例外”**
   (持有 favorite 后,低价挂/买另一腿把对子补成)→ 回测 r=0.027、几乎全裸腿 → **该口径对 fav-only 无效**,
   −1.68c 不能作为否决证据。
3. 因此:**favorite-only 仍是最有希望的候选,但其 +EV 依赖“补对那一腿的成交价”**——影子盘用陈旧报价
   估出 merge +3.2c(中位) − 逆向 0.7c ≈ **+2.5c/股**,裸腿是 favorite(§150 结算 ~flat);但这一条
   **fill_model 无法验证,只能实盘测**。

**结论(精确版)**:
- 别再碰对称策略(已证亏)。
- favorite-only 是唯一候选;它的生死取决于实盘“补对腿”能否以优于当前 touch 的价格成交。
- **$8k 实盘演练的核心指标**:补对腿的实际成交价 vs 当时盘口/中价(是否真有 1–2c 优势)、merge 率、pickoff。

## 204. 【长期机制最终更正】目标 +$168K 是“双边条件净 P&L”，不是可观测的 merge 套利；真正可复制的长期 edge = favorite maker carry + 奖励，长尾方向利润我们复制不了（2026-10-22 23:4x）

### 204.1 先把口径钉死
- `closed` 的 condition 级 `realizedPnl` 是权威口径，按**仅 closed** 的条件结构分组：
  - **双边条件（YES+NO 都交易过）15,473 个：+$168,026**
  - 只 YES 15,615 个：−$39,149
  - 只 NO 11,120 个：−$82,654
  - **closed 合计 +$46,223**（与文件逐行求和一致）。
- 把 open 持仓按 `realizedPnl + currentValue − initialValue` 计入、并按**全口径（closed+open）**
  重新分组（131 个 asset 同时出现在两边，已显式相加）：
  - **双边条件 22,833 个：+$161,236**
  - 只 YES 28,590 个：**−$135,107**
  - 只 NO 4,098 个：**+$5,638**
  - **总计 +$31,767；5–10 月每月为正**（2,273 / 2,364 / 7,480 / 5,871 / 10,341 / 3,438）。
- 两组的差异来自“mixed”条件（一腿已 closed、另一腿仍在 open）：全口径下它们被归入双边，
  不能和 closed-only 表逐项对比。**稳健结论是：双边条件 +$161K，只 YES 条件 −$135K，
  只 NO 条件约打平；杀手是裸 YES，不是裸 NO。**
- **`+$168K` 不能叫“merge 套利利润”**。用 `matched_sh*(1−pair_cost)` 合成 merge 只有约 **$94K**，与 realizedPnl 差 $74K；因为 `totalBought/avgPrice` 跨多次买入/merge/conversion，不能用它反推套利收益。权威事实只有“双边条件的净 P&L 是 +$168K”。

### 204.2 活动流水：低 pair cost 不是同时套利，是“先押对方向、后补腿锁盈”
- 旧窗口 4,075 笔 BUY / 445 个条件，其中 231 个条件两腿都买过。
- 两腿成交时间差：**中位 2.60h，p25 0.84h，p75 4.80h，p90 7.25h**。
- 4 天窗口内最低的 pair cost 也只有 **0.837**（Milan 20°C，两腿相隔 0.5h）；没有“同时 0.35 买 YES+NO”这种事。
- 生命周期里 pc<0.8 的条件确实贡献 +$61K（37c/匹配股），但那是早期长尾仓后来变成 favorite、再低价补 NO 锁定的**方向性浮盈**，不是无风险价差。
- 结论：目标长期赚钱的核心不是“纯套利”，而是**双边库存管理 + 对天气方向的早期判断**；低 pc 的高利润不可当作可复制 arb。

### 204.3 干净的单腿结算：favorite-longshot bias 是真的
只用 closed 单腿（无 merge 污染），按入场价看结算胜率：

| 腿/价格 | 条件数 | 股数 | 均价 | 实际胜率 | 每股 edge |
|---|---:|---:|---:|---:|---:|
| NO 0.70–0.75 | 240 | 12,398 | 0.727 | 80.2% | **+7.51c** |
| NO 0.75–0.80 | 353 | 16,780 | 0.778 | 82.3% | **+4.50c** |
| NO 0.80–0.85 | 574 | 28,676 | 0.827 | 88.7% | **+5.96c** |
| NO 0.85–0.90 | 726 | 36,355 | 0.875 | 96.3% | **+8.85c** |
| NO 0.90–0.95 | 888 | 41,293 | 0.927 | 98.8% | **+6.10c** |
| YES 0.05–0.10 | 12,070 | 618,902 | 0.090 | 1.1% | **−7.94c** |

- favorite NO 0.70–0.95 全部为正，合计约 **+$9.6K**；便宜 YES 0.05–0.10 是 **−$49K**（按股数加权 −7.9c）。这就是“长期正收益但很薄”的来源：favorite carry 覆盖不了所有长尾，但双边条件把它拉正。
- 对我们要复制的含义：**只做 favorite 侧、绝不主动买 0.05–0.10 的 YES**。这与 h8fav6f 的 `min_leg_price=0.60` 完全一致。

### 204.4 不依赖队列的 taker 检验：edge 主要在“maker 成交价”，不在“看得准”
`fav_carry_taker.py`：在关市前固定时点买 favorite 腿并持有到结算（1 股/条件，settled_cache 1,362 个已结算条件，样本 893–939）：

| 距关市 | 买 ask | 买 mid | 买 bid（maker） |
|---|---:|---:|---:|
| 24h | −0.68c | +0.79c | +2.26c |
| 12h | +0.28c | +2.51c | **+4.73c** |
| 6h | +1.09c | +3.67c | **+6.25c** |
| 3h | +1.57c | +3.91c | **+6.26c** |

- **按 ask 追价几乎不赚**（12h 仅 +0.28c，24h 还亏）；按 bid 被动成交则稳定 **+4.7–6.3c/股**。
- 6h/3h 明显好于 24h/12h；0.6–0.7 档在 24h 是 −5.65c，6h/3h 才转正。**“临近关市 + 被动 maker”两者缺一不可。**
- 这解释了影子盘与保守回测的矛盾：影子盘假设被动成交（bid），fill_model 按当前盘口追价；真实策略必须测“能否在 bid 上排到队”。

### 204.5 我们的天气模型没有方向 edge，不能复制目标的早期长尾
`model_vs_market.py --lead 6`（893 个已结算条件，pyes_ledger 与 tape 对齐）：
- **Brier：模型 0.1986 vs 市场 0.1080**（模型显著更差）。
- 模型在 0.2–0.4 档系统性高估（例如 0.2–0.3 预测均值 0.248、实际 0.250 看似平，但 0.3–0.4 预测 0.342、实际 0.444，整体 Brier 被尾部拖坏）。
- 按模型 vs mid 做 taker 价值下注：thr 2c → 699 注、−5.76c/股；thr 5c → −6.05c；thr 10c → −6.88c。**全部亏。**
- 因此目标“早期买 0.1–0.3 长尾、走对后补腿”的 +$168K 主体，**用我们现有模型复制不了**；不要为了追这个数字去放开 `min_leg_price`。

### 204.6 最终长期策略结论
1. **可复制且已被干净数据支持**：favorite 腿（NO/YES ≥0.60，重点 0.70–0.95）被动 maker 挂 bid，持有到结算或补对；干净单腿 +5–7c/股，tape maker +4.7–6.3c/股。
2. **可叠加**：rewardsMinSize=20 的流动性奖励（上限 $1,284/天，实际份额待实盘）；size 5/10 拿不到。
3. **必须避免**：主动买 0.05–0.10 长尾 YES（−7.9c/股）、裸单腿持有到归零（目标单腿合计 −$122K）、追价 taker（ask 几乎不赚）。
4. **不可复制**：目标的早期长尾方向选择（我们的模型 Brier 0.199 vs 市场 0.108）。所以“超越目标”的现实路径不是复制他的 +$168K 双边 P&L，而是**用 favorite maker carry + 奖励 + 严格避免长尾**，把每美元名义额的收益做高。
5. **离线到此为止**：剩下的关键未知只有真实被动成交率/成交价、奖励份额、结算延迟。已新增 `h8fav6h6`（只做关市前 6h 的 favorite）做 A/B；实盘仍是最终裁决。

## 205. 目标现金流/周转：13.6h 窗口买入 $11.1K、结构回收 $12.0K、净现金 +$0.9K → 接近自我融资（2026-10-23 00:0x）

用 `data/activity_*.json` 的**实际时间戳**（不是文件拉取窗口）重算：
- 窗口 **2026-10-12 21:53:54 → 2026-10-13 11:34:13 UTC，13.67h**，5,500 条。
- BUY **$11,104**；SELL $0；MERGE **$8,254**；CONVERSION **$1,782**；REDEEM **$1,883**；
  rebate $78。结构回收合计 **$11,997**，**净现金 +$894（+8.05% of buys）**。
- 日化：买入 **$19.5K/天**、merge **$14.5K/天**、redeem **$3.3K/天**。
- 成交 4,075 笔 / 445 个条件；size 中位 5、均值 5.18、p90 8、max 41.7。

**含义**：
1. 目标不是“压一大笔库存等结算”，而是**高频买入→merge/redeem 快速回收→再买**；13.6h 内回收额
   已覆盖买入额并多出 $894，接近自我融资。这与“月净 +$31.8K / 毛买入 $2.19M = 1.45%”一致：
   利润薄，但周转极快。
2. 对 $8K 实盘：约束不是“总买入额”，而是**在途库存 + 未配对腿 + 结算延迟**。h8fav6f20 的
   resting notional $3,995 在 $8K 内可行，但必须留出未结算/未配对缓冲；不能把 $8K 全部挂满。
3. 目标的 445 条件/13.6h、size 5 的广度，说明“多市场小单”是长期稳定的必要条件；单市场重仓
   会把 thin edge 变成 tail risk。
4. caveat：这是单一 13.6h 窗口，且 activity API 只给最近 5,500 条；不能据此推算年化 ROI，
   也不能推断账户总权益（可能有出入金）。只用于**周转/现金流形状**的判断。

## 206. 近期目标的操作已变成“分钟级到小时级的近 pair-cost-1 做市”，不是早期的长尾彩票（2026-10-23 00:1x）

把 §205 的 13.6h 活动窗口（231 个双边条件，全部能匹配到 closed）按**两腿时间差**和
**pair cost** 分组，看已结算 P&L：

| 两腿时间差 | 条件数 | 匹配股数 | P&L | 每匹配股 |
|---|---:|---:|---:|---:|
| <5min | 13 | 157 | +$212 | +135c |
| 5min–1h | 52 | 863 | +$217 | +25.2c |
| 1–4h | 92 | 1,842 | +$257 | +14.0c |
| >4h | 74 | 1,897 | +$15 | +0.8c |

| pair cost | 条件数 | 匹配股数 | P&L | 每匹配股 |
|---|---:|---:|---:|---:|
| 0–0.9 | 9 | 253 | +$44 | +17.3c |
| 0.9–0.98 | 106 | 1,679 | +$297 | +17.7c |
| 0.98–1.02 | 68 | 1,592 | +$233 | +14.6c |
| >1.02 | 48 | 1,235 | +$127 | +10.3c |

**解读**：
1. 利润不在“同时 <5min 套利”（只有 13 个条件、$212），而在 **5min–4h 的补腿/做市**（$474/$701）。
2. 近期 231 个条件的总 P&L 只有 **+$701/13.6h**，且 pair cost 0.9–1.02 贡献 $530；这是**薄利高频
   的近中性做市**，不是早期那种“0.1 买长尾、0.8 补腿”的大方向利润。
3. 与生命周期数据并不矛盾：生命周期 pc<0.9 的高利润主要来自 7–8 月的早期长尾仓；**近期他已经
   转向更密的双边报价**。这也解释了为何他的整体净/毛只有 1.45%。
4. 对我们的含义：**h8fav6f 的“favorite 腿 + 分钟级补对”与目标近期行为同构**；不要去追他
   历史上下注长尾的那部分（我们的模型也没有那个 edge，见 §204.5）。
5. caveat：13.6h、231 条件、$701 是很小的样本；只用于判断“近期操作形状”，不能外推年化。

## 207. CONVERSION 不是免费利润：现金 + 未选中桶 YES 篮子 = 被烧 NO 的当前成本（2026-10-23 00:3x）

目标在 19h 内做了 **373 笔 CONVERSION**（354 笔 popcount=2、18 笔 k=3、1 笔 k=4），
API 现金合计 **$2,723**，看起来像一笔额外收益。但负风险转换的结构是：

```
烧掉 k 个桶各 amount 股 NO
收到 (k-1)*amount 现金
+ 每个未选中桶 amount 股 YES
```

在事件内 `YES_i + NO_i = 1`、`sum YES_i = 1` 的公平价格下：

```
现金 + YES 篮子价值 = (k-1)*a + a*sum_{未选中}(1-NO_i)
                   = a*sum_{选中} NO_i
                   = 被烧 NO 的当前成本
```

**所以转换本身是价值中性的退出/再平衡，不是独立套利 edge。** 它把“多个桶的 NO 库存”
换成“现金 + 其余桶的 YES”，降低单桶集中度、回收现金；真正的盈亏来自当初买 NO 的价格，
而不是转换动作。旧文把 `$2,723` 当现金收益是误导。

- 这也解释了为什么目标近期 conversion 频繁但整体净/毛只有 1.45%：它是**库存管理工具**，
  不是印钞机。
- 只有在事件内 NO 价格之和 > N-1（或 YES 之和 <1）时才有真套利；这需要转换时刻的完整盘口。
  我们的 tape 从 **2026-10-13 14:08 UTC** 才开始，覆盖不到这批 10-12/13 的转换，无法离线证实
  是否存在这种瞬时错价。
- **策略结论**：不把 CONVERSION 当作独立 alpha 加入；继续只做“同桶 YES+NO merge + favorite carry”。
  如果未来实盘看到事件内 `sum NO > N-1` 的瞬时错价，再单独做转换套利，且必须用当时盘口记账。

## 208. 奖励上限重大修正：$1,284/天是 164 市场峰值上限，实际 h8fav6f20 只有约 $28/天（2026-10-23 00:4x）

§154 的 `$1,283.56/天` 是**理论上限**：假设 164 个 reward-eligible 市场全部有我们的
size-20 双边挂单、且 compQ≈0。用 `reward_watch.py` 对 `h8fav6f20` 的**当前真实挂单**重算：

```
=== data/shadow_h8fav6f20: estimated reward ceiling $27.99/day over 6 markets ===
[diag] active_iv=148 reward-eligible markets=8 quote_sizes=[5.0, 20]
```

- 只有 **8–10 个条件**真正进入奖励计分；148 个 active interval 里绝大多数是**单边 favorite NO**，
  对侧 YES 只有 5 股。
- 奖励规则 `rewards_yield.order_score`: **`size < rewardsMinSize` 直接 score=0**。`fav_size=20`
  只放大 favorite 腿，便宜对侧仍是 `size=5 < rew_min=20`，所以多数市场的 `Qmin` 只有单边
  1/3 credit，甚至为 0。
- 同时 `h8fav6f20` 已有 **989 fills / 226 positions / 225 裸腿**，cash **−$6,290**，
  realized +$48，按当前盘口手工 mark 只有 **+$4**——资金被裸腿占用，无法继续覆盖 164 市场。
- 因此：**奖励不是 $1,284/天的稳定现金流，实际是 $28/天量级的补充**。要放大奖励，必须
  两边都挂 ≥`rewardsMinSize`（20 股），resting notional 和裸腿风险都会显著上升；在 $8K 账户内
  不可能同时覆盖 164 个市场。
- **对结论的影响**：favorite-only 的盈利性不能靠“+$1,284/天奖励”来论证；奖励只能作为
  小额 upside，实盘首日单独记账。超越目标的路径回到 **favorite maker carry + 严格配对纪律**，
  而不是奖励幻想。

## 209. 目标真实成交价实测：平均只比 mid 好 +0.89c(YES)/+1.13c(NO)，被动 maker edge ≈1c；favorite 的收益主要来自结算胜率（2026-10-23 01:0x）

用 `data/target_hist/activity_*.json`（10-21 16:00 → 10-22 02:52 UTC）与 tape 盘口逐笔对齐
（±3min 内最近快照），匹配 **2,170 笔 BUY**（YES 931 / NO 1,239）：

| 腿 | 相对 mid | 相对 ask | 相对 bid | 成交在 bid | 低于 mid | 高于 mid |
|---|---:|---:|---:|---:|---:|---:|
| YES | **+0.89c**（中位 +1.00c） | +2.94c | −1.16c | 33.5% | 69.0% | 26.4% |
| NO | **+1.13c**（中位 +1.50c） | +3.16c | −0.91c | 36.7% | 69.8% | 25.4% |

按价格分桶（相对 mid 的优势）：

| 腿/价格 | n | mid edge |
|---|---:|---:|
| YES 0.00–0.10 | 221 | +0.96c |
| YES 0.10–0.30 | 285 | +1.02c |
| YES 0.30–0.50 | 320 | +0.88c |
| YES 0.50–0.70 | 103 | +0.36c |
| NO 0.30–0.50 | 149 | +2.33c |
| NO 0.50–0.70 | 405 | +1.55c |
| NO 0.70–0.85 | 304 | +0.95c |
| NO 0.85–1.00 | 376 | **+0.23c** |

**结论**：
1. 目标确实是 maker（约 70% 成交低于 mid），但**真实成交价优势只有约 1c**，不是 5–6c。
   我们影子盘的 pair cost 中位 0.968（3.2c）偏乐观；实盘必须按“mid edge ≈1c”重估。
2. 对 favorite NO ≥0.85，成交价优势只有 **+0.23c**，几乎可以忽略。它能赚钱主要靠
   **结算胜率高于价格**（干净单腿 NO 0.85–0.90 胜率 96.3% vs 均价 0.875，+8.85c）。
   也就是说：**favorite carry 的本质是 favorite-longshot bias，不是 maker 价差。**
3. 对 NO 0.50–0.70，maker edge +1.55c 更明显，但结算 edge 不稳定（0.60–0.70 干净单腿
   实际是 −2.7 到 −9.5c），所以不能只看成交价差。
4. 这解释了为什么目标整体净/毛只有 1.45%：每笔 maker 优势 ~1c，扣掉逆向选择和裸腿后
   只剩 0.54c/股。
5. **实盘核心指标应改为**：真实成交的 `mid - fill` 是否 ≥1c、favorite 腿的结算胜率是否
   仍高于价格 2–6c；而不是只看 merge pair cost。若实盘 mid edge <0.5c 且结算胜率没有
   溢价，策略应停止。

## 210. 长期 edge 的核心确认：单腿 NO 0.85–1.00 的**结算价值** +6.7c/股（6 个月每月为正、49 城 48 城为正；已实现现金口径见 §217）（2026-10-23 01:2x）

只用 closed 单腿（无 merge 污染）、NO 入场价 0.85–1.00：

| 月份 | 条件数 | 股数 | 均价 | 胜率 | P&L | 每股 |
|---|---:|---:|---:|---:|---:|---:|
| 2026-05 | 40 | 902 | 0.872 | 100.0% | +$116 | +12.83c |
| 2026-06 | 146 | 4,155 | 0.877 | 90.2% | +$100 | +2.42c |
| 2026-07 | 1,214 | 51,821 | 0.904 | 97.2% | +$3,489 | +6.73c |
| 2026-08 | 585 | 24,391 | 0.926 | 99.0% | +$1,567 | +6.43c |
| 2026-09 | 2,210 | 141,368 | 0.926 | 100.0% | +$10,410 | +7.36c |
| 2026-10 | 2,201 | 115,710 | 0.933 | 99.3% | +$6,973 | +6.03c |
| **合计** | **6,396** | **338,347** | **0.928** | **99.1%** | **+$22,655** | **+6.70c** |

- **每个月都为正**，且 7–10 月放量后仍有 +6 到 +7.4c/股；不是单月偶然。
- 49 个城市里 **48 个为正**；只有 **Istanbul −3.46c（n=90，4,540 股，均价 0.954，胜率 91.9%）**
  明显为负，Panama City 仅 +1.08c。其余 47 城 +4.5 到 +8.5c。
- 价格带：0.85–0.90 +8.85c、0.90–0.95 +6.10c、0.95–1.00 +2.67c（见 §204.3）。
  **甜点区是 0.85–0.95，不是越高越好。**
- 这是 favorite-longshot bias 的直接证据：市场把 0.85–0.95 的 NO 定价得略低，
  实际胜率 99% 左右；按**结算价值**看仍 +6–7c/股。**但这不是目标的已实现现金**：
  0.90–0.95 的 realized 只有 +1.83c，差异来自 CONVERSION 的 YES 篮子记在别的条件上（§217）。
  实盘预期请用保守 fill_model 的 +2.26c。
- **这是目标长期盈利的核心，也是我们最该复制的部分**：`h8fav85` 就是只做这个价格带
  （NO 0.85+，`max_yes_mid 0.7` 自动排除高 YES 桶）。它比 h8fav6f 的 0.60+ 更聚焦，
  但成交机会更少；A/B 正在跑。
- caveat：这是目标自己的单腿选择，不是随机抽样；但 6 个月、49 城、6,396 个条件的
  一致性足以把它当作真实 bias，而不是过拟合。Istanbul 是否剔除留待实盘/更长样本，
  不要仅凭 90 个条件就加硬过滤。

## 211. 独立 tape 回放确认：NO 0.80–0.95 是甜点区，0.95+ 几乎无 edge；必须按 bid 被动成交（2026-10-23 01:4x）

`fav_band_carry.py` 在**全部已结算市场**（settled_cache）上，按固定时点买入指定价格带的
NO 并持有到结算；不依赖目标持仓，也不依赖挂单队列。bid 口径（每股）：

| NO 价格带 | 12h | 6h | 3h | 12h n |
|---|---:|---:|---:|---:|
| 0.60–0.70 | +2.29c | +6.77c | +6.76c | 165 |
| 0.70–0.75 | +2.28c | +16.19c | +12.81c | 92 |
| 0.75–0.80 | +2.00c | +12.58c | +8.30c | 69 |
| **0.80–0.85** | **+5.09c** | **+8.01c** | **+9.18c** | 91 |
| **0.85–0.90** | **+9.74c** | +4.48c | **+11.04c** | 114 |
| **0.90–0.95** | **+4.82c** | +3.99c | **+6.33c** | 160 |
| 0.95–1.00 | +0.49c | +0.78c | +1.02c | 214 |

- **0.95–1.00 几乎无 edge**（+0.5~1.0c），且 ask 口径在 12h/6h 是负的（−1.22c / −0.67c）。
  这直接支持给 `max_leg_price=0.95` 设上限。
- **0.80–0.95 在 12h/3h 都稳定为正**（+4.8 到 +11.0c）；0.70–0.80 的 6h/3h 高值样本只有
  35–55 个条件，12h 只有 +2.0~+2.3c，不能当作稳定 edge。
- 0.85–0.95 的 ask 口径在 6h 是 **−0.13c**，bid 口径是 **+4.04c**：**必须做 maker**，
  追 ask 会把 edge 全部吃掉。
- 这与目标自身单腿数据（§210）方向一致，且样本独立：**NO 0.80–0.95 被动 bid + 持有到结算**
  是当前最可靠的长期策略形态。
- 已新增两条 A/B：`h8fav8595`（0.85–0.95）和 `h8fav8095`（0.80–0.95），与 `h8fav85`（0.85+）、
  `h8fav6f`（0.60+）并跑；最终由影子/实盘的成交率和结算 P&L 决定。

## 212. 资金周转实测：MERGE 距首笔买入中位 3.48h，REDEEM 要等关市后约 20.5h（2026-10-23 01:5x）

用 13.6h 活动窗口的 TRADE/MERGE/REDEEM 时间戳：

| 事件 | 样本 | 距首笔买入 | 距关市 |
|---|---:|---:|---:|
| MERGE | 1,125 | **中位 3.48h**（p25 0.50h、p75 7.76h、p90 10.34h） | 中位 −10.4h（关市前发生） |
| REDEEM | 4（可匹配） | — | 中位 **+20.5h** |

- **配对 merge 是最快的资金回收器**：一半的 merge 在首笔买入后 3.5h 内完成，p90 也在 10.3h 内。
  这解释了为什么目标能在 ~$8K 量级的活跃资金上做出 $11K/13.6h 的买入额。
- **裸 favorite 持有到结算则慢得多**：REDEEM 要等关市后约 20.5h（UMA 结算延迟），
  这期间资金被锁住。实盘必须为“未配对 favorite 腿”预留缓冲，不能把 $8K 全挂满。
- **策略含义**：配对完成应尽量用**被动 maker**（目标 median 3.5h 回收），不要用 taker 追价
  （`h8comp` 的 taker completion 实测亏损）；裸 favorite 只做 0.80–0.95 的甜点区，
  并接受约 1 天的结算占用。
- 对 $8K 实盘的资本计划：把资金分成“配对周转池 + 裸 favorite 结算池”，
  前者目标 3–8h 回收，后者按 1 天占用估算；不要用总买入额/日来估算所需资金。

## 213. 保守 fill_model 容量回测：只有 NO 0.80–0.95 这一带为正；0.60+ 整体仍亏（2026-10-23 02:0x）

`backtest_fav_pnl.py` 增加 `max_leg_price` 后，用 5 天 tape（527,707 prints / 3,535,127 books）
+ `settled_cache`（1,365 条件）回放，按 bid 成交、无 pair-completion 模型、持有到结算：

| 配置 | fills | shares | merge$ | settle(已结算)$ | TOTAL | 全样本 c/股 | 已结算 c/股 |
|---|---:|---:|---:|---:|---:|---:|---:|
| favorite 0.60+ | 70,932 | 2,519,751 | −$13,239 | −$31,655 | **−$44,894** | **−1.78c** | −2.07c |
| band NO 0.80–0.95 | 25,897 | 1,012,847 | 0 | +$10,138 | **+$10,138** | **+1.00c** | **+1.62c** |
| band NO 0.85–0.95 | 18,186 | 707,055 | 0 | +$8,189 | **+$8,189** | **+1.16c** | **+1.87c** |
| band NO 0.95–1.00 | 5,309 | 209,660 | 0 | +$214 | +$214 | +0.10c | +0.20c |
| symmetric | 246,092 | 7,258,342 | −$5,081 | −$168,271 | −$173,351 | −2.39c | — |

- **0.60+ 整体在保守口径下仍是负的**：0.60–0.80 的腿把 0.80+ 的正 edge 吃掉了。这解释
  为什么 h8fav6f 影子盘看起来 +$284，但一旦按保守成交价重放就变负——它的利润依赖更宽的
  0.60–0.80 腿和乐观配对。
- **0.80–0.95 / 0.85–0.95 是唯一在保守口径下为正的子集**：已结算部分 +1.62/+1.87c/股，
  且 0.95–1.00 只有 +0.20c。**这与 §210/§211 完全一致。**
- caveat：fill_model 假设“print 打到 bid 就成交”，忽略队列，fills 偏多；但它对**方向/排序**
  的判断可信：0.95+ 明显衰减、0.60–0.80 是负贡献、0.80–0.95 是正贡献。
- **策略更新**：实盘候选从“favorite 0.60+”改为 **NO 0.80–0.95 被动 bid + 持有到结算**；
  `h8fav8595`/`h8fav8095` 正是这两个配置。h8fav6f 只作为高成交量对照，不再作为首选。

## 214. 带宽策略的逆向选择：成交后 +10m 均价 −2.19c、pickoff 48.4%，但持有到结算仍 +1.62c/股（2026-10-23 02:2x）

`band_adverse.py` 对 NO 0.80–0.95 的保守 fill_model 成交逐笔做成交后漂移：

| 指标 | +10min | +60min |
|---|---:|---:|
| 样本 | 25,384 | 24,100 |
| 平均漂移 | **−2.19c** | **−2.62c** |
| 中位漂移 | −0.70c | −1.00c |
| pickoff（漂移 < −1c） | **48.4%** | 50.3% |

按价格带：0.80–0.85 −2.49c、0.85–0.90 −2.35c、0.90–0.95 −1.80c（+10m）。

**但同一批成交持有到结算**：625,380 股，成本 $548,150，兑付 $558,289，
**+$10,138 / +1.62c/股**（已结算部分）。

含义：
1. 带宽策略**不是短线做市**，而是“扛住成交后 −2c 的浮亏、持有到结算吃 99% 胜率”的 carry。
   如果实盘需要中途止损/被迫平仓，这个 edge 会被逆向选择吃掉。
2. pickoff 48.4% 明显高于 h8fav6f 的 34.8%（§152），说明 0.80–0.95 的成交更毒；
   但它换来了更高的结算胜率/更低的买入价，最终仍为正。
3. **实盘验收必须看结算 P&L，而不是成交后 10 分钟 mark**；同时必须确认账户能承受
   未结算浮亏，不会因为保证金/心理压力中途砍仓。
4. 风险点：+1.62c/股很薄，若真实胜率从 99% 掉到 97–98%，或成交价比回测再差 1c，
   策略就会归零。实盘首日必须逐笔记录 `fill - mid`、+10m 漂移、最终结算胜率。

## 215. 带宽内部再分层：0.90–0.95 的保守结算 edge 最高（+2.26c），且逆向漂移最小（−1.80c）（2026-10-23 02:3x）

§214 的同一批 625,380 股按入场价再分：

| 子带 | 已结算股数 | 成本 | P&L | 结算 edge | +10m 漂移 |
|---|---:|---:|---:|---:|---:|
| 0.80–0.85 | 188,629 | $154,695 | +$1,949 | **+1.03c** | −2.49c |
| 0.85–0.90 | 192,229 | $167,473 | +$3,487 | **+1.81c** | −2.35c |
| 0.90–0.95 | 226,231 | $208,605 | +$5,121 | **+2.26c** | **−1.80c** |

- **0.90–0.95 同时具备最高的保守结算 edge 和最小的逆向漂移**，是带宽内最优的子带。
- 0.80–0.85 虽然成交更多，但结算 edge 只有 +1.03c、漂移 −2.49c，风险调整后最差。
- 与目标单腿数据（0.85–0.90 +8.85c、0.90–0.95 +6.10c）不完全同序，因为目标样本是他
  自己选择的单腿仓，而 fill_model 是全市场被动成交；两者都支持“0.80–0.95 为正、0.95+ 衰减”，
  但保守口径更偏向 0.90–0.95。
- 已新增 `h8fav9095`（NO 0.90–0.95，56 条报价）与 `h8fav8595`、`h8fav8095` 并跑。
  最终实盘候选按 **影子 realized/marked + 真实 settle** 三选一，不预设。

## 216. $8K 容量估算：0.90–0.95 全仓一轮约 +$195；按 12h/6h/3h 入场约 $144/$177/$200 每天（2026-10-23 02:4x）

用保守 fill_model 的 0.90–0.95 子带 edge **+2.26c/股**、均价 0.925、资金 $8,000：

```
shares per full turn = 8000 / 0.925 ≈ 8,649
P&L per turn         = 8,649 * 0.0226 ≈ $195
```

按“入场提前量 + 关市后约 20.5h 结算”估算周转：

| 入场时点 | 占用时长 | 每天周转 | 日 P&L（全仓） |
|---|---:|---:|---:|
| 关市前 12h | 32.5h | 0.74 | **≈$144** |
| 关市前 6h | 26.5h | 0.91 | **≈$177** |
| 关市前 3h | 23.5h | 1.02 | **≈$200** |

- 目标长期约 **$150/天**；所以 $8K 做 0.90–0.95 在保守 edge 下**只能打平到略超**，
  想稳定超越必须靠：①更好的真实成交价（目标实测 mid edge ~1c，我们若只有 0.5c 就不够）；
  ②更快周转（pair completion / 更晚入场）；③少量奖励（实际约 $28/天量级）。
- 这不是“保证收益”：全仓假设不现实（fills 是渐进的、结算会延迟、不是每天都能满仓），
  实际日 P&L 会低于表中值；它只是**上限量级**。
- 结论：$8K 是“能验证策略、但不容易大幅超越目标”的资金量。若实盘 mid edge ≥1c、
  结算胜率保持 99%，目标量级可达；若要明显超越，需要更大资金或更高周转，而不是加杠杆。

## 217. 重要口径修正：§210 的 +6.70c 是“结算价值”，不是目标已实现现金；0.90–0.95 的 realized 只有 +1.83c（2026-10-23 02:5x）

同一批 closed 单腿 NO，用两种口径对比：

| NO 价格带 | 结算价值 `curPrice*shares−cost` | 已实现 `realizedPnl` | 差异 |
|---|---:|---:|---:|
| 0.80–0.85 | +5.96c | **+5.04c** | −0.92c |
| 0.85–0.90 | +8.85c | **+4.29c** | −4.56c |
| 0.90–0.95 | +6.10c | **+1.83c** | −4.27c |
| 0.95–1.00 | +2.67c | **−2.08c** | −4.74c |

- 差异来自 **CONVERSION/MERGE 的现金分配**：转换时 NO 腿的 `realizedPnl` 只记现金部分，
  换来的“未选中桶 YES 篮子”记在**别的 condition** 上；用 condition 级 `realizedPnl`
  无法完整归因，`curPrice*shares−cost` 也不是他的真实现金流。
- **§210 的 +6.70c 应读作“结算价值”，不是“已实现现金”。** 目标在 0.90–0.95 的
  已实现现金只有 **+1.83c/股**，与保守 fill_model 的 **+2.26c** 很接近。
- 对**我们这种不主动做 CONVERSION 的带宽策略**，应以保守 fill_model 的
  **+2.26c/股（0.90–0.95）** 作为实盘预期，而不是 +6.7c；+6.7c 是目标单腿选择的
  结算价值上界，不能直接搬用。
- 这不改变“0.90–0.95 是甜点区、0.95+ 衰减”的结论；它只把**收益预期**从 6–7c 下调到 2c 量级。
  §216 的 $8K 日收益估算本来就是按 +2.26c 算的（$144/$177/$200），仍然成立。

## 218. 0.90–0.95 带宽的逐日稳定性：5 正 3 小负，负日 −0.3~−0.9c；6–12h 负值是尾部驱动，不要硬加时间门（2026-10-23 03:0x）

保守 fill_model 的 0.90–0.95 成交按结算日聚合：

| 日期 | 股数 | P&L | 每股 |
|---|---:|---:|---:|
| 10-14 | 3,927 | +$277 | +7.05c |
| 10-15 | 26,531 | +$1,906 | +7.18c |
| 10-16 | 49,229 | +$1,448 | +2.94c |
| 10-17 | 43,363 | +$914 | +2.11c |
| 10-18 | 33,446 | −$98 | −0.29c |
| 10-19 | 30,659 | −$265 | −0.86c |
| 10-20 | 46,544 | −$233 | −0.50c |
| 10-21 | 10,824 | +$752 | +6.95c |

- **5 天正、3 天小负**；负日只有 −0.3 到 −0.9c，正日 +2.1 到 +7.2c。回撤形状可接受，
  但不是“每天必赚”。
- 6–12h 子窗口 pooled −1.59c，看似该跳过；但逐日看是 **4 正 4 负**，且被 10-20 的
  −13.36c 单日主导。**这是尾部噪声，不是稳定时间规律，不能硬加 `skip 6-12h` 门。**
- 3–6h 在 6 个有样本日里 5 天为正（仅 10-17 −4.63c）；12–24h 在 8 天里 7 天为正
  （仅 10-19 −6.04c）；24h+ 7/8 为正。都只是“倾向”，不足以做硬门。
- **结论**：主策略保留全天 0.90–0.95（`h8fav9095`），`h8fav9095h6` 只作为“更高周转”
  A/B；不要为了历史 6–12h 的负值去拟合时间门。
- 实盘预期：按 +2.26c/股、5/8 天正、负日 <1c 来设定心理和资金缓冲；不要用单日 P&L
  判断策略失效，至少看 ≥5 天和 ≥100 笔成交。

## 219. 可解释过滤器：0.90–0.95 + 3h 价格稳定(±1c) + NO spread<2c = **+6.32c/股**，两个半样本一致（2026-10-23 03:1x）

`band_features.py` 对 0.90–0.95 的 6,241 笔保守成交做特征分组：

| 特征 | 子组 | 股数 | edge | 胜率 |
|---|---|---:|---:|---:|
| 1h 动量 | stable（±0.5c） | 66,741 | +3.43c | 96.02% |
| 1h 动量 | >+2c | 62,533 | **−0.54c** | 91.97% |
| 3h 动量 | stable（±1c） | 55,756 | +4.87c | 97.64% |
| 3h 动量 | >+5c | 50,965 | **−1.48c** | 90.80% |
| 3h 动量 | <−5c | 8,312 | **−14.44c** | 77.18% |
| NO spread | <2c | 79,832 | +3.78c | 96.82% |
| NO spread | 2–5c | 156,192 | +0.77c | 92.92% |

组合过滤：

| 组合 | 股数 | edge | 胜率 |
|---|---:|---:|---:|
| nontoxic（排除 1h>+2c / 3h>+5c / 3h<−5c） | 157,440 | +3.53c | 96.01% |
| tight（NO spread<2c） | 79,832 | +3.78c | 96.82% |
| nontoxic+tight | 54,048 | **+4.80c** | 97.92% |
| stable3+tight | 18,299 | **+6.32c** | **99.76%** |

**时间切分验证**（A=10-14..10-17，B=10-18..10-21）：

| 组合 | A 半样本 | B 半样本 |
|---|---:|---:|
| stable3+tight | **+6.31c**（8,966 股，99.77%） | **+6.33c**（9,333 股，99.75%） |
| nontoxic+tight | +6.65c | +3.01c |
| stable1+tight | +6.96c | +1.95c |

- **stable3+tight 是唯一在两个半样本几乎完全相同的结果**（+6.31 vs +6.33c），
  不是单期过拟合；nontoxic/stable1 在 B 半样本明显衰减。
- 解释：0.90–0.95 的 favorite 如果过去 3h 价格稳定、且 NO spread<2c，说明市场共识强、
  没有正在进行的重新定价；此时买入并持有到结算，胜率 99.75%，稀有爆冷才亏。
- 已实现为 `--stable-3h 0.01`（NO mid 3h 变化 ≤1c）和 `--max-no-spread 0.02`；
  需要 **3h warm-up** 才有历史。新臂 `h8fav9095s3t` 已启动，约 03:2x 后开始报价。
- caveat：5 天 tape、stable3+tight 只有 407 笔/18,299 股；半样本一致是强证据，但仍需
  影子 ≥24h + 实盘验证。18k 股/5 天对 $8K 足够（约 2.1 轮），但 fills 会更稀疏。

## 220. stable3+tight 的**无限深度**容量上限：约 3,660 股/天、$231/天（真实挂单 size 截断后的容量见 §222，size10 仅 $44–53/天）（2026-10-23 03:2x）

stable3+tight（NO 0.90–0.95、3h 稳定 ±1c、NO spread<2c）在 5 天 tape 上：

- **18,299 股 / 5 天 ≈ 3,660 股/天**；按均价 0.925，占用约 **$3,385/天**。
- 按 **+6.32c/股**，日 P&L ≈ **$231/天**（未计未成交/滑点）。
- 对比：目标约 **$150/天**；未过滤带宽 +2.26c 约 $144–200/天（取决于入场时点）。
- $8K 账户只用了约 **42%** 的资金/天，剩余 ~$4.6K 作为未结算/稀有爆冷/回撤缓冲；
  这比“满仓带宽”更稳。
- 胜率 99.76%（407 笔里约 1 笔亏损）；单笔亏损约 0.9/股，必须留足缓冲。
- caveat：18k 股/5 天是 tape 上的**被动成交上限**，实盘队列/竞争可能更低；$231/天是
  “如果拿到这些成交”的量级，不是保证。若实盘只拿到一半成交，仍有 ~$115/天，接近目标；
  若 mid edge 再差 1c，则约 $160/天，仍可能略超。
- **当前最优候选**：`h8fav9095s3t`（已启动，03:2x 后 warm-up 完成）。它把“带宽 + 稳定性
  + 紧 spread”三个可解释条件叠在一起，是目前唯一在半样本上完全一致的配置。

## 221. stable3+tight 的逐日与尾部：8/8 天正、+5.97~+6.53c；407 笔仅 3 笔亏损，总亏损 $41（占利润 3.5%）（2026-10-23 03:4x；容量修正见 §222）

stable3+tight（NO 0.90–0.95、3h 稳定 ±1c、NO spread<2c）：

| 结算日 | 成交笔数 | 股数 | edge | 胜率 |
|---|---:|---:|---:|---:|
| 10-14 | 45 | 1,927 | +6.09c | 100.0% |
| 10-15 | 41 | 2,216 | +6.09c | 100.0% |
| 10-16 | 75 | 2,259 | +6.46c | 100.0% |
| 10-17 | 37 | 2,564 | +6.53c | 99.21% |
| 10-18 | 60 | 2,148 | +5.97c | 98.90% |
| 10-19 | 74 | 3,828 | +6.43c | 100.0% |
| 10-20 | 56 | 2,637 | +6.45c | 100.0% |
| 10-21 | 19 | 720 | +6.51c | 100.0% |
| **合计** | **407** | **18,299** | **+6.32c** | **99.26%** |

- **8/8 天全部为正**，且每天都在 +5.97 到 +6.53c 的窄区间；这不是某一天/某一笔撑起来的。
- 407 笔里只有 **3 笔亏损**：10-18 20.27 股 @0.95、10-19 11.78 股 @0.93、10-19 11.88 股 @0.916；
  **总亏损成本 $41.09**，而总利润 **$1,156.81**——亏损只占利润 **3.5%**。
- 这说明它不是“靠躲开爆冷”的幸存者偏差；高胜率（99.26%）+ 小额亏损尾巴本身就能承受。
- 容量：18,299 股/5 天 ≈ 3,660 股/天；$8K 只占用约 $3.4K/天，剩余缓冲充足。
- caveat：5 天 tape、407 笔；实盘队列/竞争可能让成交更少或更差。但逐日一致性 + 两个半样本一致
  + 尾部只有 3 笔小亏，已经把“这是不是偶然”这个问题回答得相当强。
- **当前结论**：stable3+tight 是唯一同时满足“可解释、样本外一致、逐日稳定、尾部可控”的配置，
  作为 $8K 实盘主候选；其余带宽/时间门臂只作对照。

## 222. 容量二次修正：$231/天是无限深度；size 10 只有 $44–53/天，size 30 约 $121，size 45 约 $151（2026-10-23 04:0x）

`fill_model` 用**打印成交量**当成交股数，没有按我们的挂单 size 截断。按真实挂单 size 重算
（stable3+tight，5 天已结算样本）：

| 价格带 | size 5 | size 10 | size 20 | size 30 | size 45 |
|---|---:|---:|---:|---:|---:|
| NO 0.90–0.95 | $24/天 | $44/天 | $74/天 | $94/天 | $117/天 |
| NO 0.85–0.95 | $27/天 | $53/天 | $94/天 | **$121/天** | **$151/天** |
| NO 0.80–0.95 | $31/天 | $57/天 | $95/天 | $117/天 | $142/天 |

- **§220/§221 的 $231/天是“无限深度”上限，作废。** 真实 size 10 只有 $44–53/天，
  远低于目标 $150/天；size 30 约 $121/天；size 45 才约 $151/天（打平目标）。
- 为什么 size 10 这么低：stable3+tight 的打印成交量中位 **17 股**、p75 **40 股**、
  p90 **100 股**；size 10 只能吃到每笔的前 10 股。
- **按打印大小看 edge，大单并没有更差**：
  - <10 股：+1.87c（胜率 92.5%）
  - 10–20 股：+6.02c（98.4%）
  - 20–50 股：+7.13c（99.5%）
  - 50–100 股：+7.55c（100%）
  - 100+ 股：+5.74c（97.5%）
  小单反而是低 edge；size 20–45 能吃到高 edge 的中大单。
- **现实结论**：$8K 做 0.85–0.95 + stable3+tight，size 30–45，约 **$121–151/天**，
  占用约 **$1.7–2.1K/天**。这不是“稳定超越目标”，而是**接近/打平**；要明显超越，
  需要更多市场覆盖/更高成交频率，或实盘拿到比 fill_model 更好的成交价。
- 已新增 `h8fav8595s3t30`（0.85–0.95，stable3+tight，size 30）验证大 size 的真实成交；
  它同样需要 3h warm-up。

## 223. 两个最终候选的取舍：stable3 size30（$121/天、99.3% 胜率）vs nontoxic size15（$183/天、96.1% 胜率）（2026-10-23 04:2x）

按真实挂单 size 截断、0.85–0.95 带宽：

| 配置 | size | 股/天 | $/天 | 占用/天 | 胜率 |
|---|---:|---:|---:|---:|---:|
| stable3+tight | 10 | 933 | $53 | $859 | 99.3% |
| stable3+tight | 30 | 1,896 | **$121** | $1,747 | **99.26%** |
| stable3+tight | 45 | 2,313 | **$151** | $2,131 | 99.26% |
| nontoxic+tight | 10 | 3,136 | **$134** | $2,873 | 95.88% |
| nontoxic+tight | 15 | 4,191 | **$183** | $3,843 | **96.06%** |
| nontoxic+tight | 20 | 5,021 | **$223** | $4,605 | 96.18% |

- **stable3 size30/45**：per-share +6.3c、胜率 99.3%、尾部极小（§221），但成交少，
  $121–151/天，基本是“打平目标”；资金占用低（$1.7–2.1K/天），$8K 很安全。
- **nontoxic size15**：per-share 约 +4.8c、胜率 96.1%、成交多 2–4 倍，
  **$183/天，比目标 $150 高约 22%**；资金占用 $3.8K/天，仍在 $8K 内，但尾部更大。
- 两者不是“谁绝对更好”，而是风险/收益取舍：
  - 想**稳**：stable3 size30，接受 $121/天（略低于目标）。
  - 想**超越**：nontoxic size15，接受 96% 胜率和更大回撤；需要实盘验证
    4% 的亏损率不会因为逆向选择进一步恶化。
- 已新增 `h8fav8595nt15`（0.85–0.95、nontoxic、size15）与 `h8fav8595s3t30`
  （0.85–0.95、stable3、size30）并跑；最终按影子 ≥24h + 真实 settle 选一个，
  不预设。**不要再把“稳定超越”当作已证明事实**——nontoxic 的 B 半样本只有 +3.01c，
  实盘可能退化到目标以下。

## 224. 阈值扫描找到更优中间点：|3h 动量| ≤ 3c（不是 ±1c）；1,307 笔、+6.69c、8/8 天正、size15 ≈ $194/天（2026-10-23 05:0x）

对 0.85–0.95 + NO spread<2c 扫描 |3h 动量| 阈值：

| 规则 | 笔数 | 股数 | edge | A | B | 胜率 | size15 $/天 | size30 $/天 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| \|mom3\|≤1c | 525 | 23,608 | +6.14c | +5.07 | +7.30 | 98.1% | $76 | $121 |
| \|mom3\|≤1.5c | 794 | 34,362 | +6.52c | +5.96 | +7.08 | 98.4% | $114 | $179 |
| \|mom3\|≤2c | 965 | 41,057 | +6.57c | +5.73 | +7.33 | 98.4% | $140 | $218 |
| **\|mom3\|≤3c** | **1,307** | **53,859** | **+6.69c** | **+6.02** | **+7.38** | **98.5%** | **$194** | $302 |
| \|mom3\|≤5c | 1,789 | 71,947 | +5.39c | +6.21 | +4.43 | 97.1% | $213 | $332 |
| mom1≤1c | 1,673 | 64,392 | +4.55c | +5.15 | +3.87 | 96.1% | $183 | $279 |

- **±1c 太严**：把 1–3c 的正常波动也排除了；这部分不是毒流，反而贡献正 edge。
- **±3c 是最优中间点**：成交是 ±1c 的 2.5 倍，edge 反而更高（+6.69 vs +6.14），
  A/B 半样本 +6.02/+7.38，胜率 98.5%。
- **±5c 开始变差**：B 半样本掉到 +4.43，说明 3–5c 的“正在重新定价”部分开始有毒。
- ±3c 逐日：**8/8 天为正**，最差 10-18 +2.46c（胜率 93.3%），其余 +5.7 到 +9.9c。
- **容量**：size15 ≈ 6,872 股/天、$6.3K/天成本、**$194/天**；$8K 内可承载
  （在途约 $5.3K，留 $2.7K 缓冲）。size30 虽然 $302/天，但成本 $9.9K/天，超出 $8K。
- 已新增 `h8fav8595m3t15`（0.85–0.95、\|3h mom\|≤3c、spread<2c、size15）作为**新 frontrunner**；
  `h8fav8595s3t30` 作为低资本/低尾部备选；`h8fav8595nt15` 作为容量对照。
- caveat：5 天 tape、1,307 笔；±3c 的 10-18 只有 +2.46c，实盘仍需验证。

## 225. 覆盖度 caveat：1,307 笔分布在 314 个条件，而影子臂同时只挂 ~18 个；$194/天是“全覆盖”上限（2026-10-23 05:2x）

±3c 样本的成交分布：

- **1,307 笔 / 314 个唯一条件 / 4.16 笔每条件**；每天有 **35–60 个条件**产生成交。
- 影子臂在任一时刻只有 **~18 条报价**（0.85–0.95 + spread<2c 的同时可报价市场数）。
- 因此 **$194/天（size15）假设我们覆盖了全部 314 个有条件**；实际臂能否在一天内
  轮转到 35–60 个条件、并吃到 4.16 笔/条件，是未知的。真实日 P&L 可能明显低于 $194。
- 这正是 `fill_model` 无法回答、只能靠影子盘/实盘回答的部分：**挂单覆盖度 + 队列成交率**。
- 为最大化 $8K 的利用，新增 `h8fav8595m3t30`（同 ±3c，size30，`max_exposure 8000`）：
  - 全覆盖上限约 $302/天，但成本约 $9.9K/天；8000 暴露上限会把它压到约 $240/天量级。
  - 如果实际只覆盖 50% 的条件，size30 约 $120–150/天，接近目标；size15 约 $80–100/天。
  - 这是“用更大 size 补偿覆盖不足”的 A/B，不是已证实的超越。
- **结论**：在影子盘给出真实 `fills/day` 之前，不能宣称 $194/天或“超越 29%”已实现。
  回测只证明了 **per-share edge (+6.69c) 和条件覆盖上限**；实际容量取决于 18 条报价的轮转和成交率。

## 226. 长期复核：目标有规模的 6 个月不是一套策略；真正跨月稳定的是“配对引擎”，不是整体净额（2026-10-23 01:1x）

用完整持仓 + 18 个连续活动窗口重做长期拆解（`scripts/target_regime_analysis.py`，
样本明细见 `TARGET_LONGTERM_ANALYSIS.md` §0-A）：

- **整体 +$31.8K 不是广基的**：8–10 月剔除每月 top1% 条件后分别为 −$5.6K/−$10.0K/−$11.2K；
  top1%（每月约 130–165 个条件）贡献了净额的 196%–426%。因此“连续 6 个月为正”包含
  明显的尾部大赢单，不能当成稳定方向性策略。
- **配对条件才是跨月稳定的部分**：6 月起每月配对净额 +$95/+$7,969/+$36,711/+$73,691/
  +$42,798；剔除 top1% 后仍约 +$72/+$6.1K/+$30.4K/+$62.4K/+$35.2K。配对 ROI 约 6%–10%
  （生命周期成本口径，不是月度现金收益率）。
- **只 YES 是最大失血点**：8–10 月 −$31.9K/−$63.6K/−$39.4K；7–10 月配对赚的钱大部分被
  裸 YES 吃回去。全口径只 YES 合计 −$135K、只 NO +$5.6K。
- **活动行为在 7 月下旬切换**：5–6 月约 25 笔/小时、买卖双向、无 MERGE/CONVERSION；
  8–10 月约 292–343 笔/小时、**只有 BUY**、每个 3–4h 窗口约 600–870 次 MERGE 和
  150–190 次 CONVERSION。近期引擎是“广覆盖、小单（中位 5 股）、双边被动买 + 快速合并”，
  不是单腿持有 NO 吃结算。
- **地理上很广**：closed 单腿 NO 0.85–1.00 中，49 个城市满足 ≥3 个月且 ≥1K 股，
  49/49 多数月份为正、36/49 所有月份为正；唯一整体为负的是 Istanbul −3.46c。
  但这是**结算价值**口径，不是目标已实现现金（§217）；我们的可执行预期仍用独立 tape。

**学习结论**：应复制“配对引擎”（小单、广度、双边 bid、pair cost<1、快速 merge），
不复制“裸 YES 深尾”和“尾部大赢单”。目标是高周转薄利台，不是稳定的天气方向预测器。

## 227. 容量口径修正：$194/天用了 5 天分母；实际 7.9 天，size15 约 $123/天、size30 约 $191/天；m3 真实报价覆盖 97.9%（2026-10-23 01:2x）

`band_thresholds.py` 原来把 7.9 天的样本除以 5，并且 `sh/d` 用的是**原始 print 股数**，
不是我们的挂单 size 截断后的股数。修正后（`|mom3|≤3c` + NO spread<2c）：

| size | cap 股/天 | 成本/天 | 保守上限 $/天 |
|---:|---:|---:|---:|
| 15 | 1,963 | $1,801 | **$123** |
| 30 | 3,927 | $3,602 | **$191** |

`m3_coverage.py` 用真实 `shadow.make_quotes` 在每笔 m3 成交时刻回放，并调用同一套
quote engine、按实际 quote size 截断：

- 1,307 笔中 **1,279 笔（97.9%）在成交时刻确实有我们的 NO 报价**；此前“18 条挂单
  覆盖不了 314 个条件”的 caveat 不成立，报价会随时间轮转，覆盖不是主要瓶颈。
- size15：2,079 股/天、成本 $1,900/天、P&L **$139.8/天**；
  size30：3,117 股/天、成本 $2,850/天、P&L **$215.9/天**；
  size45：3,776 股/天、成本 $3,452/天、P&L **$262.9/天**。
- 这些仍是**全成交/无队列损失的上限**；真实队列、逆向选择和结算延迟会打折。
  `$8K` 资金可容纳 size30/45 的成本，但实际在途库存与并发报价仍需影子盘验证。
- 已新增 `h8fav8595m3t45`（size45）作为执行探针；不要把它当成 $263/天已实现。

## 228. 影子对照：目标型配对臂 h8s5 是唯一盯市为正的配对臂；放大 size 的臂被裸腿拖成负值（2026-10-23 01:3x）

同一轮影子数据（`eq_mkt`，非单一 merge 账面）：

| 臂 | 结构 | 运行 | realized | 盯市净额 | 库存成本 | 配对率 |
|---|---|---:|---:|---:|---:|---:|
| `h8s5` | size5、广覆盖、双边 | 33h | +$159 | **+$326** | ~$3.2K | 74% |
| `h8fs10` | size10/20、YES 0.1–0.7 | ~24h | +$374 | **−$1,232** | ~$7.6K | 72% |
| `h8fav6f` | favorite-only、size5/10 | ~24h | +$286 | **−$1,695** | ~$7.7K | 64% |

- 结论不是“配对无效”，而是“**放大 size 会把裸腿风险放大**”；目标的中位成交就是 5 股，
  其长期引擎的形态更接近 `h8s5`。
- `h8s5` 的 33h 样本仍短、影子成交仍偏乐观，且未完成 cohort settle；不能据此宣称
  长期正收益。新增 `h8s5y10`（同 size5/广度，仅剔除 YES<0.10 深尾）做干净 A/B；
  同时保留 `h8fav8595m3t15/30/45` 作为 carry 对照。
- **下一步判定**：至少 24–48h 的盯市净额（含裸腿）+ 首批真实 settle；`h8s5y10`
  若优于 `h8s5` 且配对率不降，才把它而不是 h8s5 作为长期主候选。仍不上真钱。

## 229. 四个完整 24h 窗口：目标配对引擎的日间波动与真实配对时延；§141 的“1.2 分钟”不成立（2026-10-23 01:4x）

用 `scripts/fetch_activity_window.py` 抓取 08-20、09-20、10-10、10-20 四个完整 24h
窗口，`scripts/target_window_analysis.py` 只在同一窗口内重建双腿买入与 MERGE：

| 窗口 | 买入额 | MERGE/买入股数 | 双腿条件占比 | 配对成本中位 | 同窗配对锁利 | 锁利/买入 | 首腿间隔中位 | 首买→首 MERGE 中位 | <15min |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 08-20 | $22,074 | 45.0% | 45.4% | 0.9758 | $38 | 0.17% | 4.3h | 2.0h | 3.8% |
| 09-20 | $29,156 | 40.1% | 59.1% | 0.9738 | $238 | 0.82% | 5.2h | 1.0h | 7.9% |
| 10-10 | $23,818 | 38.5% | 56.6% | 0.9802 | $138 | 0.58% | 4.7h | 1.5h | 5.1% |
| 10-20 | $19,431 | 37.1% | 61.8% | 0.9735 | $235 | 1.21% | 4.1h | 1.4h | 8.0% |

- **配对引擎确实存在，但日度锁利很薄且波动大**：同窗锁利 $38–$238/天，占买入额
  0.17%–1.21%；这不是每天稳定 $150 的机器。长期月度为正还依赖 carry-in 配对、
  残余方向腿和尾部结果。
- **配对成本很稳定**：中位 0.9735–0.9802，说明目标的 maker 价格优势是真实的；
  但每天仍有 31%–37% 的双腿条件 VWAP 成本 ≥1，不能假设每一对都无风险。
- **旧 §141 的“首笔→MERGE 中位 1.2 分钟、86% 在 5 分钟内”被推翻**：四个 24h 窗口
  显示首腿间隔中位 **4.1–5.2 小时**，首买→首 MERGE 中位 **1.0–2.0 小时**，
  15 分钟内完成的只有 **3.8%–8.0%**。目标会长时间持有未配对腿。
- **直接策略含义**：`--flatten-grace 900`（15 分钟）会把大部分本可配对的腿提前平掉，
  不能作为默认风控；若未来做 naked-leg 管理，宽限期至少要用小时级参数并单独 A/B。
  现有 `h8parb` 的负结果不能简单归因于“flatten 一定差”，但 15min 版本确实不符合
  目标的真实配对节奏。

## 230. `h8s5` 与目标近期结构高度同形，但单位 edge 更乐观；预期应按目标区间打折（2026-10-23 01:5x）

把同一套“同窗买入/合并”指标应用到 `h8s5`（33h，size5，highest-only，$8K）：

| 指标 | 目标 4 个 24h 窗口 | `h8s5` |
|---|---:|---:|
| MERGE/买入股数 | 37.1%–45.0% | **37.2%** |
| 双腿条件占比 | 45.4%–61.8% | **61.5%** |
| 配对成本中位 | 0.9735–0.9802 | **0.9760** |
| 同窗配对锁利/买入 | 0.17%–1.21% | 3.2%（merge gain / buy） |
| 首腿间隔中位 | 4.1–5.2h | 影子盘按 cycle 近似，不能直接比较 |

- **结构匹配很强**：merge/buy、双腿占比、配对成本都在目标区间内；这支持
  “size5 广覆盖双边配对”是我们应该走的方向。
- **单位收益更乐观**：`h8s5` 的 merge gain/buy 约 3.2%，高于目标同窗 0.17%–1.21%；
  影子盘忽略队列位置、且只统计实际成交的有利 merge，不能把 33h 的 +$326 当成
  run-rate。合理长期预期应先按目标的 $40–$250/天配对锁利区间估计，再叠加/扣除裸腿。
- `h8s5y10` 刚启动、只有几笔成交；`h8fav8595m3t15/30/45` 仍在 3h warm-up。
  下一轮必须比较 24–48h 的 `eq_mkt`（不是只比 merge gain）和首批 settle。

## 231. 目标自身有一块可避免的负 edge：同窗 VWAP 配对成本 ≥1 的条件每天亏 $103–$249；严格 pair cap 是超越点（2026-10-23 02:0x）

对四个完整 24h 窗口，把“同窗双腿买入 + 同窗 MERGE”按 VWAP 配对成本分桶：

| 窗口 | pc<0.95 | 0.95–0.98 | 0.98–1.00 | pc≥1.00 | 全部净锁利 |
|---|---:|---:|---:|---:|---:|
| 08-20 | +$219 | +$60 | +$7 | **−$249** | +$38 |
| 09-20 | +$331 | +$73 | +$13 | **−$179** | +$238 |
| 10-10 | +$201 | +$70 | +$19 | **−$152** | +$138 |
| 10-20 | +$260 | +$63 | +$15 | **−$103** | +$235 |

- 目标每天约 91–110 个条件在窗口内以 VWAP ≥$1 完成双腿；这些条件合计亏损
  $103–$249。若只保留 pc<1 的配对，同日锁利可提高到约 $286–$417（上限，假设
  被拒绝的配对不会转化为其他成交）。
- **我们现有的 quote engine 有 `min_edge=1c`，不会主动把 pair 做到 >$0.99**；这是
  结构上优于目标的点。`h8s5` 的 merge gain/sh 约 +3.96c，而目标全部同窗配对只有
  +0.48–+2.63c/sh，方向一致。
- caveat：VWAP 只覆盖窗口内买入；若目标的一条腿是窗口前低价建仓，窗口内 pc≥1
  不代表整对亏钱。因此这是**可检验的改进假设**，不是已实现的超越。下一步应在
  `h8s5`/`h8s5y10` 的 24–48h `eq_mkt` 与真实 settle 上验证“拒绝负 pair + 保持
  37%–45% merge/buy”能否同时成立。

## 232. FIFO queue replay：h8s5 的 2h 成交覆盖 83%，配对臂 queue-aware realized 仍小正；影子正盯市必须打折（2026-10-23 02:1x）

用 `scripts/queue_replay.py --mode queue --validate` 重放最近约 2h 的自有报价
（FIFO 队列、成交价不变；仍不建模更深档位，因此是 upper bound）：

| arm | FIFO 覆盖影子成交 | 2h merged | queue realized | 同时段 desk booked |
|---|---:|---:|---:|---:|
| `h8s5` | 67/81 = 83% | 106.2 对 | **+$3.24** | −$2.65 |
| `h8fs7` | 60/79 = 75% | 144.7 对 | **+$5.42** | −$2.99 |
| `h8fs10` | 10/20 = 50% | 37.2 对 | **+$2.54** | −$19.13 |
| `h8fav6f` | 5/10 = 50% | 20.0 对 | **+$1.54** | +$1.55 |
| `h8s5y10` | 11/15 = 73% | 0（太早） | $0.00 | $0.00 |

- **影子盘确实高估成交**：最好的 h8s5 也只有 83% 覆盖，h8fs10/h8fav6f 只有 50%。
  33h 的 `h8s5` +$326 盯市不能直接当实盘预期。
- 但**不是完全靠虚假成交**：h8s5/h8fs7 在 FIFO 模型下最近 2h 的 merge realized
  仍为正（$3.24/$5.42）；`--no-seed` 的纯窗口内配对更小但方向也为正
  （h8s5 +$0.52、h8fs7 +$1.39）。
- 2h 样本太短、且 queue replay 不估值裸腿库存；不能据此说策略已过队列关。
  下一轮应看 24–48h 的 `eq_mkt`、FIFO coverage、以及完全结算 cohort 三者同时为正。

## 233. 7 天历史配对压力回测：min YES 0.10 改善约 0.9% of buys；但 fill_model 绝对值不能当预测（2026-10-23 02:2x）

`scripts/pair_maker_backtest.py` 在 7 天 tape（381K prints / 2.04M books / 4,048 个最高温
条件）上，用 size5、$8K exposure、按 endDate 释放资金、残腿按最新 mid marker：

| 规则 | 严格 pair cap(0.99) | 放任 pair<1.01 | 结论 |
|---|---:|---:|---|
| h8s5（min YES 0） | −$1,267 / 买入 $43.7K = −2.90% | −$1,679 / $55.9K = −3.00% | cap 略优 |
| h8s5y10（min YES 0.10） | −$759 / $38.6K = **−1.97%** | −$771 / $46.2K = −1.67% | 同口径改善约 0.9% of buys |

- **单边方向**：剔除 YES<0.10 深尾在压力模型里稳定改善；严格 pair cap 至少不劣化。
  这与 §231“拒绝负 pair”的假设方向一致。
- **绝对值不可用**：fill_model 对每个到达 bid 的 print 都成交，不模拟 quote_engine 的
  inventory skew、weather gate、min_p_side、队列和主动撤单；7 天里它很快把 $8K 暴露
  用满、留下 15K–23K 股残腿，负值主要是乐观单边成交的产物。不能用它判断 h8s5 影子
  +$326 是真是假；真假仍由 queue replay + 真实 settle 决定。
- 该结果也说明：**只靠“多成交”没有用；必须同时提高配对质量/减少单边腿**。下一轮
  以 h8s5y10 的 24h `eq_mkt`、merge/buy 与 FIFO coverage 三项为准。

## 234. $8K 容量现实：h8s5 约 $4.6K 买入/天，只有目标 $19K–$29K/天的 1/4–1/6；按目标毛利只能 ~$67/天（2026-10-23 02:3x）

- `h8s5` 33h 累计买入 **$6,275**（fills 3,084），约 **$4.56K/天**；目标四个完整
  24h 窗口买入 **$19.4K–$29.2K/天**。
- 按目标长期 1.45% 的买入回报，$4.56K/天只能得到约 **$66/天**；要达到目标
  ~$150/天，需要约 **$10K/天**买入额（2.2 倍 h8s5）或更高的 turnover/edge。
- `h8s5` 的 33h 盯市 +$326（≈$237/天）对应约 **5.2% of buys**，是目标同窗
  0.17%–1.21% 的 2.6–18 倍；在当前 33h 样本+影子成交偏乐观的情况下，不能把它
  当成长期 run-rate。FIFO 只复现 83% 成交，进一步要求打折。
- **提高买入额的可行方向**不是加单笔 size（`h8fs10` 已被裸腿拖负），而是增加
  有效覆盖/轮转：`h8s5y10` 当前报价 425 条 vs h8s5 147 条，若它能在保持
  merge/buy 35%+ 的同时把每日买入额提高，才有机会接近目标；若只是更多裸腿，
  会先恶化。
- 结论：$8K 能否达到目标仍未被证明；当前证据只支持“结构同形 + 单位 edge 有希望”，
  不支持“$150/天已可实现”。下一轮看 h8s5y10 的买入额、merge/buy、eq_mkt 三项。

## 235. 24h 历史 quote-engine 回放：h8s5 约打平，join 略优；前向 +$326 不是稳健 run-rate（2026-10-23 02:5x）

`scripts/pair_shadow_replay.py` 以 30s 节奏调用真实 `shadow.make_quotes`，带库存成本、
pair cap、$8K 暴露，回放 2026-10-19 12:00→10-20 12:00（59,289 prints / 341K books；
无 queue、无历史天气 gate）：

| 配置 | 买入额 | 成交量 | MERGE/买入 | NO$ | 配对成本 | merge$ | settle$ | mark$ | total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| h8s5 improve1 | $4,901 | 10,492sh | 39.7% | 75.1% | 0.9800 | +$127 | −$102 | −$57 | **−$31** |
| h8s5 join | $5,444 | 11,635sh | 40.8% | 73.9% | 0.9800 | +$152 | −$101 | −$50 | **+$1** |
| h8s5y10 improve1 | $4,662 | 9,240sh | 40.2% | 75.1% | 0.9800 | +$113 | −$95 | −$50 | **−$32** |
| h8s5y10 join | $5,186 | 10,446sh | 41.7% | 73.7% | 0.9800 | +$137 | −$97 | −$44 | **−$4** |

- **33h 前向影子的 +$326 是偏有利样本**：同一套 quote engine 在完整历史 24h 只打平；
  目标同日买入 $19.4K、配对锁利约 $235，是我们的 3.5 倍量级。
- **join 略优于 improve1**：成交更多、total 从 −$31 到 +$1；价差/预算效率比多付一 tick
  更重要。已新增 `h8s5j`（同 h8s5，`--improve 0`，cycle90）做干净前向 A/B。
- **h8s5y10 尚未证明更好**：历史回放没有改善（−$32/−$4），前向样本仅几十笔；
  继续跑，但不能因为它早期 NO$ 更高就选它。
- 配对成本仍是 0.980 vs 目标 0.9735；需要约 0.65c 的成交价改善，或 3–5 倍成交额，
  才可能接近目标。仅靠 size 放大会被裸腿反噬（§230）。
- 数据 caveat：本地 `books.jsonl` 只覆盖 recorder 启动后的近期窗口，08/09 月无法用
  同一 replay 复核（脚本已加无覆盖 guard，不会打印假零值）。

## 236. 24h quote-engine 容量甜点：size10 + join + min YES 0.10 达到目标成交量且 +$156；size20 退化（2026-10-23 03:0x）

同一 10/20 窗口、相同 quote engine，只改挂单 size/improve/YES floor：

| size / 规则 | 买入额 | 成交数 | MERGE/买入 | 配对成本 | 最大库存 | total |
|---|---:|---:|---:|---:|---:|---:|
| 5 / improve1 | $4,901 | 2,310 | 39.7% | 0.9800 | $0.9K | −$31 |
| 5 / join | $5,444 | 2,513 | 40.8% | 0.9800 | $0.8K | +$1 |
| 10 / improve1 | $19,537 | 8,494 | 32.7% | 0.9664 | $5.3K | −$233 |
| 10 / join | $18,789 | 8,113 | 32.7% | 0.9630 | $5.0K | +$72 |
| 10 / join + minYES .10 | **$18,766** | **7,478** | **34.4%** | **0.9649** | **$5.3K** | **+$156** |
| 20 / join + minYES .10 | $21,910 | 6,110 | 32.1% | 0.9600 | $7.3K | +$46 |

- **size10 是当前容量甜点**：买入额/成交数已接近目标（$19.4K / 7.1K 笔），
  merge/buy 34.4% 仍略低于目标 37%–45%，但配对成本 0.9649 优于目标 0.9735。
  size20 把库存推到 $7.3K、merge 率降到 32.1%，净额反而退化。
- 新前向臂 **`h8s10y10j`**（highest-only、size10、join、min YES .10、$8K、cycle90）
  已启动；这是目前最接近“目标成交量 + 正净额”的候选，但只有**一个历史日、无队列**，
  必须等 24–48h 影子 `eq_mkt` + FIFO + settle，不能直接上真钱。
- 注意：`h8fs10` 同 size10 但 improve1 + maxYES .70 + fav20@.70，历史/前向都差；
  本次改善来自 **join + 不过度限 YES + minYES .10 + 更宽覆盖** 的组合，不能只归因 size。

## 237. 三天同日对照：目标配对锁利持续为正，我方 size10 在坏日被裸腿 mark 拖负；NO-first 结构最像目标但不稳定（2026-10-23 03:1x）

用同一 quote-engine replay 跑 10-20/21/22 三个 24h 窗口，并与目标同日活动对比：

| 日期 | 目标买入 | 目标配对锁利 | 目标 pc | 我方 size10+y10+join total | 我方 NO-first total | 我方 y10 mark |
|---|---:|---:|---:|---:|---:|---:|
| 10-20 | $19.4K | **+$252** | 0.9735 | +$156 | +$58 | −$160 |
| 10-21 | $17.9K | **+$234** | 0.9793 | −$128 | −$103 | −$904 |
| 10-22 | $23.1K | **+$187** | 0.9817 | −$517 | −$396 | −$1,038 |

- **目标的好日/坏日配对锁利都为正**（$187–$252），说明其配对选择/库存管理比我们稳；
  我方 10-20 的单日 +$156 不能代表长期，三天合计为负。
- 我方 merge 本身仍正（10-22 y10 join merge +$575、NO-first +$471），但裸腿 mark
  −$1,038/−$814 把净额拖负；问题在**未配对腿的质量和方向**，不是 MERGE 价格。
- NO-first 的结构与目标最像：NO$ **85.2%–85.6%**（目标 83%–86%）、merge/buy
  32.8%–34.0%、pc 0.964–0.966；但三天 total +$58/−$103/−$396，仍不达标。
- 已启动 `h8s10y10j`（均衡）与 `h8s10n0j`（NO-first）前向 A/B；在 24–48h
  `eq_mkt`、FIFO coverage、真实 settle 同时为正前，**不上真钱**，也不把 size10
  或 NO-first 称作赢家。
- 目标 10-21/22 的逐日总 P&L 我们没有同日全套仓位快照，因此只能比较“同窗配对锁利”；
  不能把目标的配对锁利直接等同于目标当天总利润。

## 238. 配对引擎优化结论：pair-at-cap / favorite 改进 / NO-first 都没解决裸腿 mark；长期主候选回到 NO carry，等 m3 前向（2026-10-23 03:2x）

在 10-20 单日、size10 + join + minYES .10 的基准 +$156 上做了三个增量：

| 变体 | 买入额 | MERGE/买入 | pc | total | 结论 |
|---|---:|---:|---:|---:|---|
| 基准 y10 join | $18,766 | 34.4% | 0.9649 | **+$156** | 基准 |
| + pair_complete_at_cap | $18,890 | 34.2% | 0.9673 | +$92 | 更差；补腿价变差 |
| + favorite 0.5 改进 | $21,232 | 33.3% | 0.9675 | +$119 | NO$ 仅 75.7%，量增但 edge 降 |
| NO-first（minYES=1.0） | $18,052 | 34.0% | 0.9660 | +$58 | NO$ 85.2% 最像目标，但收益更低 |

- 三天 NO-first total：+$58 / −$103 / −$396；三天 y10 join：+$156 / −$128 / −$517。
  两者都被裸腿 mark 拖负，不能升级为长期主策略。
- 结论：**目标级成交量可以做到，但目标级净额还没做到**。目标的配对锁利在三天都为正，
  说明它在“选哪些腿/如何补对”上仍有我们没复现的优势；继续加 size 或强行补对只会恶化。
- 长期最稳的可执行证据仍是 **NO 0.85–0.95 + 3h 稳定 + spread<2c** 的 carry：
  5 天 tape 8/8 天正、A/B +6.02/+7.38c，保守口径 size15 ≈$123/天；它没有配对裸腿风险，
  但有结算延迟和逆向选择。m3 前向臂仍在 3h warm-up，必须等它们产生 24h 影子和首批 settle。
- 当前并行研究臂：`h8s10y10j`（均衡）、`h8s10n0j`（NO-first）、`h8s5j`（join）、
  `h8s5y10`（size5+YES floor）、`h8fav8595m3t15/30/45`（carry）。不上真钱。

## 239. 配对分桶定位：MERGE 本身很强（10-20 +$907 vs 目标 +$235），真正瓶颈是残腿；carry+配对补腿才是综合方案（2026-10-23 03:3x）

10-20 size10 + join + minYES .10 的配对分桶：

| 配对成本 | 对数 | 配对股 | 锁利 |
|---|---:|---:|---:|
| <0.95 | 770 | 4,963 | **+$661** |
| 0.95–0.98 | 889 | 5,615 | +$189 |
| 0.98–1.00 | 612 | 3,798 | +$57 |
| **合计** | | | **+$907** |

目标同日全部同窗配对锁利只有 **+$235**（其中 pc≥1 贡献 −$103）。我们的严格 pair cap +
更低成交价在 MERGE 上明显更强；问题全部在残腿：

- `y10 join` 残腿：YES 5,311sh/$1,407，settle −$374 + mark −$97；NO 7,686sh/$3,890，
  settle −$217 + mark −$63。合计残腿约 −$751，把 +$907 压到 +$156。
- `NO-first` 残 YES=0，但残 NO 11,633sh/$6,406，settle −$538 + mark −$118；总 +$58。
- 目标 10-20 的 hold-to-settlement（65.7% 成本覆盖）约 +$69：配对 +$221、单腿 −$152；
  目标的单腿亏损远小于我们的残腿亏损，说明它在“留下哪些腿”上更强。

**策略含义**：不要广覆盖乱留 NO/YES。把配对引擎的强 MERGE 能力接到 **NO 0.85–0.95
carry** 上，只在已持 NO 且 pair cost<1 时补 YES；这正是 `h8fav8595m3t15/30/45`
（3h warm-up）。它的方向同时满足：
① 长期 NO 甜点区（8/8 天正、49 城多数正）；② 严格 pair cap；③ 不用便宜 YES 主动开腿。
如果 m3 前向的 merge/buy、eq_mkt、FIFO coverage 和 settle 都为正，它比广覆盖 pair 臂更可解释。

## 240. NO 0.85–0.95 carry 历史 24h 回放：+$44、NO$98%、merge/buy 22.8%；稳定但容量远低于 fill_model（2026-10-23 03:4x）

同一 quote-engine replay，配置 NO 0.85–0.95、size15、join、maxYES .70、NO spread<2c
（没有 3h stable 过滤，因为历史 `_mid_hist` 未回放）：

| 指标 | 10-20 结果 |
|---|---:|
| 买入额 | $5,268 |
| fills | 707 |
| NO 金额占比 | **98.2%** |
| MERGE/买入 | 22.8% |
| 配对成本 | 0.9810 |
| MERGE | +$36 |
| 残腿 NO | 3,988sh / $3,627 |
| settle | +$50 |
| mark | −$42 |
| **total** | **+$44（+0.84% of buys）** |

- **方向正确但量级小**：NO carry 在历史日确实为正，且残腿全是 NO、无裸 YES；但买入额
  只有 $5.3K/天，远低于目标 $19K–$29K，也低于 fill_model 的 size15 $123/天上限。
- 这一差异说明：fill_model 的“print 到 bid 就成交”高估了 carry 的真实成交/配对；
  m3 的 3h stable 过滤可能提高 per-share edge，但也会进一步降低成交量。必须等前向 m3。
- 当前两条腿的互补性很清楚：carry 稳、量小、无 YES 裸腿；pair engine MERGE 强、量大、
  但残腿 mark 风险大。下一阶段应做 **carry + pair 的资本分配/组合 A/B**，而不是继续
  单独放大任一侧。

## 241. $4K 配对 + $4K carry 组合三日验证：10-20 +$265，但 10-21/22 为 −$91/−$489；不成立（2026-10-23 03:5x）

用同一 quote-engine replay，各 $4K exposure：

| 日期 | 配对池 | carry 池 | 组合 | 组合买入额 |
|---|---:|---:|---:|---:|
| 10-20 | +$221 | +$44 | **+$265** | $17.7K |
| 10-21 | −$141 | +$51 | **−$91** | $16.8K |
| 10-22 | −$451 | −$38 | **−$489** | $14.4K |

- 组合在 10-20 看起来很好，但 10-21/22 的配对 mark 亏损（−$743/−$889）抵消 carry；
  **carry 本身也不是每天正**（10-22 −$38）。
- 这不是资本分配问题，而是残腿方向性问题；缩到 $4K 仍不能消除。继续调 exposure
  只是拟合单日，不能作为长期方案。
- 结论：目标级长期结果仍未复现；在没有真实 settle、FIFO coverage 和稳定的残腿选择前，
  **不上真钱**。m3 前向仍是最后的低成本验证，若其 24h eq_mkt + settle 不过关，就需要
  重新评估“机械配对 + carry”是否足以复制目标，而不是继续加参数。

## 242. 目标残腿价格带：NO 0.85–0.95 是唯一稳定正区，NO 0.95+ 和便宜 YES 都是负区（2026-10-23 04:0x）

10-20 目标 24h 买入中，已知结算覆盖 65.7% 成本，按残腿（多余腿）分价格带：

| 残腿带 | 股数 | P&L | c/股 |
|---|---:|---:|---:|
| NO 0.40–0.65 | 1,690 | −$239 | 约 −14c |
| NO 0.70–0.85 | 1,763 | +$242 | 约 +14c |
| **NO 0.85–0.90** | 771 | +$15 | **+1.98c** |
| **NO 0.90–0.95** | 931 | +$62 | **+6.65c** |
| NO 0.95–1.00 | 1,173 | −$179 | **−15.24c** |
| YES 0.05–0.15 | 975 | −$75 | 约 −7.7c |
| YES 0.00–0.05 | 1,045 | +$60 | +5.77c（极低成本、噪声大） |

- **NO 0.85–0.95 是唯一连续稳定的正区**；NO 0.95+ 虽然胜率高，但买价太贵，10-20 反而大亏。
  NO 0.40–0.65 是负区；便宜 YES 0.05–0.15 也是负区。
- 这与独立 tape 的结论一致：NO 0.85–0.95、0.90–0.95 是保守结算 edge 最高区，0.95+ 衰减。
- 因此 **m3（NO 0.85–0.95 + pair completion）不是临时方案，而是避开目标残腿负区的综合方案**。
  `h8s10n0j` 的广 NO-first 会持有 0.5–0.85 残 NO，解释了它为何仍被 settle/mark 拖负；
  不应继续放宽 NO 下限。
- 当前唯一缺口是 m3 的前向成交/队列/结算；3h warm-up 后必须用 24h `eq_mkt` 和首批 settle
  验证，不预设赢家。

## 243. m3 3h warm-up 已用历史 books 预热绕过：立即报价 18/18/18/6/17 条（2026-10-23 04:1x）

- 新增 `scripts/build_mid_hist.py`：从最近 4h books 重建 NO mid 序列，写入
  `data/state/prewarm_mid_hist.json`（1,028 条件、18,062 点、0.42MB；834 个条件在目标
  3h 采样点 ±900s 内）。
- `shadow.py --prewarm-mid` 启动时加载该序列；`h8fav8595m3t15/30/45`、`s3t30`、`nt15`
  重启后立即获得约 18/18/18/6/17 条报价，不再空等 3h。策略的 stable/nontoxic 逻辑未改。
- 这只是把“过去 3h 历史”补上，不是放宽过滤器；后续仍需 24h 前向 `eq_mkt`、FIFO coverage
  和首批真实 settle。若 prewarm 文件超过 6h 未更新，shadow 会拒绝加载并回到正常 warm-up。

## 244. 目标执行审计：20%–33% 的买单成交在 bid 下方，平均比 mid 便宜 ~5c；它是“挂单阶梯 + 必要时吃单”（2026-10-23 05:2x）

新增 `scripts/target_execution.py`：把每笔 BUY 与成交前最近的 book 对齐，按成交价相对
bid/ask 的位置分类。books 从 10-13 才有，因此 08-20/09-20/10-10 三个历史窗口无法对齐；
10-20/21/22 三个完整日分别匹配 5,947/5,361/6,310 笔（缺失 16%–20%，主要来自窗口起点前
已存在但本地未录到的盘口）。

| 成交位置 | 占比（三日） | 相对 mid 的 edge | 含义 |
|---|---:|---:|---|
| bid 下方 >0.5c | **29.5%** | **+5.1c** | 更深层的被动挂单/扫单 |
| bid | 40.7% | +1.7c | touch 被动成交 |
| bid–mid | 10.3% | +1.9c | 中间价被动 |
| mid–ask | 4.3% | −0.5c | 轻微主动 |
| ask | 11.0% | −0.9c | 主动补腿/追价 |
| ask 上方 | 4.2% | −4.2c | 明显的主动成交 |

- 三日净 execution edge：**+1.88c / +2.09c / +2.23c**（按成交额平均）。
- 同期我方 `h8s5` improve1 = **+1.34c**，`h8s5j` join = **+1.74c**，
  `h8s10y10j` join = **+1.82c**；目标优势主要来自 bid 下方那 30%，不是选市场。
- 这解释了目标为何能承受 45%–50% 的未配对残腿：它先以更低价拿到腿，再用一部分主动单
  补齐；但主动单本身是负 edge，不能照搬全部。

## 245. 长期账本复读：6 个月都为正，但利润率从 14% 压到 0.7%–1.3%；可复制的是配对引擎，不是整体方向（2026-10-23 05:3x）

按到期月归属（closed realized + open realized/mark；不是现金到账日）：

| 月份 | 净 P&L | 毛买入成本 | 净/成本 | 成本/天 | P&L/天 |
|---|---:|---:|---:|---:|---:|
| 2026-05 | +2,273 | 15,823 | **14.36%** | $510 | $73 |
| 2026-06 | +2,364 | 27,379 | **8.63%** | $913 | $79 |
| 2026-07 | +7,480 | 246,641 | **3.03%** | $7,956 | $241 |
| 2026-08 | +5,871 | 602,556 | **0.97%** | $19,437 | $189 |
| 2026-09 | +10,341 | 819,561 | **1.26%** | $27,319 | $345 |
| 2026-10（至 22 日） | +3,438 | 481,254 | **0.71%** | $21,875 | $156 |

- 6 个月合计 **+$31,767 / $2.19M = 1.45%**；规模上来后单位 edge 明显变薄。
- 8–10 月剔除每月 top1% 条件后整体为负，说明**整体净额仍依赖尾部大赢单**；但配对条件
  每月为正且剔除 top1% 后仍为正，是唯一跨月稳定的部分。
- 裸 YES 6 个月 −$135K、裸 NO −$83K，合计几乎抵消配对 +$168K。目标不是“天气预测准”，
  而是**高周转、小单、广覆盖的配对做市 + 残腿管理**。
- 因此“长期盈利”不等于每天正：5–6 月低量、7 月下旬换引擎、8–10 月薄利放量。任何只跑
  3–7 天的结果都必须按目标同期的 0.7%–1.3% 单位利润率打折，不能按早期 8%–14% 外推。

## 246. 9 天 stable m3 完整回放：7 个已结算日 +$459/+$486，日均 +$66/+$69；稳定但容量不足（2026-10-23 05:4x）

配置：NO 0.85–0.95、|3h NO mid 变化| ≤3c、NO spread<2c、size45、$8K 上限、pair cap，
每日 12:00Z→次日 12:00Z。i1=bid+1 tick，i0=join touch；天气 gate 开/关结果完全相同。

| 窗口 | i1 净额 | i0 净额 | 最大库存 i0 |
|---|---:|---:|---:|
| 10-14→15 | +107 | +111 | $2,291 |
| 10-15→16 | +164 | +168 | $2,966 |
| 10-16→17 | +6 | +14 | $4,390 |
| 10-17→18 | +48 | +50 | $1,775 |
| 10-18→19 | **−42** | **−37** | $3,309 |
| 10-19→20 | +123 | +118 | $4,882 |
| 10-20→21 | +53 | +62 | $4,284 |
| **7 日合计** | **+459** | **+486** | **max $4,882** |
| 10-21→22（未结算 mark） | −72 | −69 | $2,740 |

- 6 正 1 负，最差已结算日仅 −$37~−$42；资金占用始终低于 $5.2K，$8K 内有缓冲。
- 这一结果**低于 fill_model 的 $263/天上限**（同样 size45），差额来自真实 quote/print 对齐、
  报价覆盖和残腿，不是把上限当已实现。
- 单变量否决：deep quote（10-19 +110 vs +123）、主动补腿（+69/+73 vs +123/+118）、
  nontoxic size15（+61/+60）、无 stable 的 NO 带宽 size15（+39/+42）。stable size45 仍是
  绝对收益和尾部最平衡的版本。
- 仍未过 queue/FIFO 关：回放假设 print 触价即成交；m3 的 24h 前向 `eq_mkt` + settle 尚未完成。

## 247. 宽覆盖配对臂的瓶颈不是 MERGE，而是残腿质量：MERGE +$144 被残腿 −$149 吃回（2026-10-23 05:5x）

10-19→20 同一 quote-engine 回放，size5、YES mid≤0.70：

| 版本 | 买入额 | merge/buy | pair cost | MERGE | settle | mark | 合计 |
|---|---:|---:|---:|---:|---:|---:|---:|
| join touch | $5,372 | **40.7%** | 0.9800 | **+$144** | −$100 | −$49 | **−$6** |
| bid−1 tick | $2,949 | 35.3% | 0.9700 | +$94 | −$95 | −$38 | −$39 |
| join + 主动补腿 | $7,405 | 43.1% | 0.9840 | +$149 | −$124 | −$64 | −$39 |

- 宽覆盖臂的结构已经很像目标（merge/buy 40.7% vs 目标 37%–45%，pair cost 0.98），
  MERGE 也强；但 24h 末残腿成本仅 $847，却亏掉约 $149（17.6%）。
- 目标 10-20 的残腿绝对亏损也约 −$152，但其残腿成本约 $9.8K（已知结算覆盖约 66%），
  相对损耗低一个数量级。差别是**目标留下的主要是高价 favorite NO，我们留下的是低价
  NO/YES 尾巴**。
- 这解释了为什么“加深挂单”和“主动补腿”没有用：它们提高了配对量，却没有改变留下的腿的
  质量；m3 的 NO 0.85–0.95 + 只在持 NO 时补 YES 才是正确的残腿筛选。
- 下一步不是继续放大宽覆盖 size，而是：①等 m3 24h 前向；②用真实 settle 复核 10-21→22；
  ③若前向成立，做 m3 join 的 A/B；④只有连续 24–48h 与首批真实结算都过关，才进入小额
  实盘演练。当前仍 **NO-GO**。

## 248. FIFO 回放：join 会被队列吃掉 30%–50% 的净额，improve1 反超；放宽到 NO 0.80–0.95 并把 size 提到 200 后，6 个窗口约 $134/天（2026-10-23 06:2x）

`pair_shadow_replay.py` 新增 `--queue`（按 quote 时 touch 深度先吃 ahead 再成交）、
`--sticky`（同价不撤单）、`--ladder`、`--complete-max-cost`。FIFO 单元测试在
`scripts/test_pair_replay_queue.py`：touch 有 100 股 ahead 时，150 股打印只成交 50 股。

10-19→20、NO 0.85–0.95、stable3h + spread<2c 的 size 曲线：

| size | 乐观 join | FIFO join | FIFO improve1 | 最大库存（FIFO improve1） |
|---:|---:|---:|---:|---:|
| 45 | +$118 | +$72 | +$89 | $2.8K |
| 75 | +$167 | +$100 | +$122 | $3.8K |
| 100 | +$191 | +$118 | **+$141** | $4.3K |
| 150 | — | — | +$165 | $4.9K |
| 200（band 0.80） | — | — | +$198 | $5.6K |

- FIFO 把 join 成交压到乐观口径的约 30%；improve1 多付 1 tick，但成为新价位 head，
  单日净额反超 join。`--sticky` 只把 join 的 10-19 从 +$118 提到 +$132，仍低于 improve1。
- 7 日 FIFO improve1、0.85–0.95：size100 **+$500**，size150 **+$591**；10-20 仍有未结算
  mark，不能当已实现。
- 把下限放宽到 0.80 后，覆盖增加而单股 edge 未明显恶化：

| 配置（FIFO improve1） | 10-14→19 六窗合计 | 日均 | 7 日含 10-20 mark |
|---|---:|---:|---:|
| size100 0.80–0.95 | +$603 | $100.5 | +$623 |
| size150 0.80–0.95 | +$731 | $121.8 | +$719 |
| **size200 0.80–0.95** | **+$805** | **$134.2** | **+$763** |

- size200 六窗买入约 $30.2K，PnL/买入 **2.67%**；最大库存 **$5.64K**，仍在 $8K 内。
  最差窗口 −$49（10-17→18），不是每天正；10-20 的 −$42 是 mid mark，不能当结算。
- 同样 size100、0.85–0.95、10-19 的过滤器对照：stable3 **+$141**、stable5 +$86、
  nontoxic +$26、无稳定过滤 **−$51**。稳定过滤仍是核心；放宽会引入负 edge。
- 这仍不是目标的绝对量级：目标近期买入 $19K–$27K/天、净额约 $156–$345/天；我们约
  $5K/天、$134/天。单位利润率更高（2.67% vs 1.45%），差的是**成交量和周转**。

## 249. 被否决的增量：宽覆盖 FIFO、阶梯、主动补腿、pair-at-cap 都没有解决残腿（2026-10-23 06:3x）

10-19→20、FIFO + improve1 的宽覆盖配对（YES mid≤0.70）：

| 配置 | 买入额 | MERGE | 残腿/结算 | 净额 |
|---|---:|---:|---:|---:|
| size20 | $14.6K | +$512 | −$611 | **−$99** |
| size100 | $17.9K | +$750 | −$1,203 | **−$453** |
| size20 + min leg 0.60 | $12.1K | +$295 | −$329 | **−$34** |

- 量放大后 MERGE 继续增加，但残腿亏损增加得更快；宽覆盖不是靠 FIFO/size 能修好的。
- 无队列的阶梯实验：宽覆盖 size5 从 −$6 退化到 −$24（1 层）/ −$50（2 层）；
  m3 size15×3 层只有 +$88，低于单层 size45 +$118。阶梯增加的是低质量残腿。
- 主动补腿（`complete-max-cost=1.00/1.01`）会把买入额推到 $50K、MERGE/buy 50%，
  但净额仅 +$10~+$11，是零 edge 的高频对倒；不能作为实盘策略。
- `pair-at-cap` 在 size200/0.80 上只把 merge/buy 从 9.2% 提到 9.9%，净额从 +$198
  降到 +$193。**结论仍是：MERGE 不稀缺，残腿质量才是稀缺。**

## 250. 当前候选与下一道门：NO 0.80–0.95 + size200 + stable + FIFO improve1；仍不上真钱（2026-10-23 06:4x）

- 历史最优可解释候选：`NO 0.80–0.95`、3h NO mid 变化 ≤3c、NO spread<2c、size200、
  improve1、$8K exposure。10-14..10-19 六窗约 **+$805 / $134/天**，最大库存 **$5.64K**。
- size150 的 0.80–0.95 六窗约 +$731 / $122/天，最大库存 $4.85K，是更低风险备选。
- 已开前向臂：
  - `h8fav8595m3t45`（旧基准，improve1，size45）
  - `h8fav8595m3t45j`（join 对照）
  - `h8fav8595m3t100`（size100，0.85–0.95）
  - `h8fav8095m3t200`（size200，0.80–0.95，新候选）
- 前向臂仍在 30 分钟到 1 小时量级，**没有任何实盘资格**。必须同时满足：
  ①24h 前向 `eq_mkt` 不放量后转负；②10-20/21 及新 cohort 真实 settle 覆盖后为正；
  ③FIFO queue replay 的成交率在实盘中不小于约 50%；④最大库存和单日回撤不突破 $8K 风险线。
- 当前结论没有改变：目标长期赚钱的引擎是**薄利配对/carry + 残腿筛选**，不是天气方向预测。
  我们已经把可复现的核心缩小到 NO 0.80–0.95 的稳定 carry；下一步是用前向数据验证
  size200 的真实成交率，而不是继续在历史样本上加参数。

## 251. **数据修正（优先于 §248/250）**：补齐结算后 size200 的 +$805 变成 +$511，10-19 由 +$198 变 −$13（2026-10-23 07:0x）

> **已被 §253 再次修正。** 本节仍把“窗口结束后尚未结算”的仓位按 mid mark 混入 total；
> 因此 **+$511 不是已实现收益**，只能作为当时的历史诊断。最新可用结论见 §253。

此前 `settled_cache.json` 只有 1,370 个市场，很多 0.80–0.95 NO 残腿既没有结算记录、又还在盘口上，
回放用 **mid mark** 代替最终结算，系统性高估了盈利。新脚本 `scripts/fetch_resolutions.py`
从 CLOB 补齐到期市场，缓存增至 3,915（仍有 901 个待重试）。

| 窗口 | 旧 total（低覆盖） | 新 total（部分结算） | 新 settle 覆盖率 |
|---|---:|---:|---:|
| 10-14→15 | +206 | **+18** | 86.9% |
| 10-15→16 | +318 | **+343** | 70.2% |
| 10-16→17 | +80 | **+151** | 62.5% |
| 10-17→18 | −49 | **−39** | 65.5% |
| 10-18→19 | +52 | **+91** | 60.6% |
| 10-19→20 | +198 | **−13** | 57.6% |
| 10-20→21 | −42 | **−40** | 26.8% |
| **合计** | **+763** | **+511** | 未完成 |

- 旧 §248/§250 的 **+$805 / $134 每天 / 2.67%** 作废；当前可引用值是
  **+$511 / $73 每天 / 1.42% of buys**（7 个窗口，仍有 20%–40% 未结算）。
- 10-14 和 10-19 的变化说明：**未结算的输腿被 mid mark 掩盖**。这不是策略失效，
  而是之前的数据口径不合格。任何未达到 ≥95% settle coverage 的回放都不能用于上线判断。
- 修正后单位利润率 1.42%，几乎等于目标长期 1.45%；差距回到**成交量**：
  我们约 $5.1K 买入/天，目标 $19K–$27K/天。绝对收益仍只有目标的约一半。
- `h8fav8595m3t45/100`、`h8fav8095m3t200` 前向臂继续跑；历史数字只能用于排序，
  不能当预期收益。最终必须看前向真实 settle，不看 `eq_mkt` 或 mid mark。

## 252. 事件级 NO 篮子 edge 很强，但完整 N 桶 maker 在当前 tape 上无法成交（2026-10-23 07:1x）

用 Gamma 的完整市场清单（不是本地缺桶列表）重算同一事件所有桶的 NO bid：

- 9 天内 17 个完整事件、665 个时间样本；**100% 样本的 ΣNO_bid < N−1**，
  中位 edge **+9.8c/股**（p10 +6.5c、p90 +18.2c）。
- 同期 ΣNO_ask 中位 **−6.3c**，**0% 为正**：只有被动 maker 能吃到，主动吃单必然亏。
- 这很可能就是目标长期约 1.45% 毛利的来源：买入一篮子被高估的 YES longshot，
  对应便宜 NO，再用 MERGE/CONVERSION 回收。

但按完整 N 桶做可执行回放（`scripts/basket_replay.py`，queue+sticky，10-22 19h）：

- size5：42 fills、$144 买入、**0 次全桶转换**；
- size20：56 fills、$512 买入、**0 次全桶转换**；
- 78 个已知完整事件里只有 12 个在窗口内具备全桶新鲜盘口，且没有任何事件 11 桶同时成交。

结论：篮子 edge 是真实的结构性机会，但**当前记录器/挂单队列无法把 11 条腿同时成交**；
不能直接作为 $8K 策略。若继续这条线，需要优先做“部分篮子 + 转换”的库存模型，
而不是继续放大单桶 size。

最低温市场也不解决问题：9 天有 24.8K 笔成交/1,608 个条件，但 10-19 过滤后 size200 只有
2 笔成交；precip/snow 更少。最高温仍是唯一可承载 $8K 的市场族。

## 253. **最终数据口径修正**：mid mark 混账作废；5 个完整结算窗口 +$293；配对臂仍负；$8K 容量只有约 $45–60/天（2026-10-23 03:5x）

### 253.1 结算不是“没抓到”，而是“还没结算”

`scripts/fetch_resolutions.py` 此前把 CLOB 返回 `closed=false` 的市场记为失败并反复重试。
实际这些市场只是尚未完成 UMA 结算。脚本现已拆分为：
- `resolved`：`closed=true` 且 YES/NO 两腿 winner 互斥；
- `unresolved`：尚未 closed，或 closed 但两腿都 false；
- `error`：网络/解析失败，才值得重试。

截至 03:50，本地 universe 中 10-20/21/22 仍有 **180 / 642 / 719** 个未结算条件
（10-20 已结算 542、10-21 已结算 148、10-22 仅 10）。因此 10-19/20 窗口不能用作
最终收益结论；只有 10-14→19 的 5 个窗口可以按完整结算口径判断。

### 253.2 记账修正：已实现、mid mark、未结清三本账分开

旧 `pair_shadow_replay.py` 在窗口结束时：
- 只结算 `end <= window_end` 的仓位；
- 其余仓位按最后一本 mid 计入 `total`；
- 没有结算数据的仓位直接当 0。

这会把“未来才会亏的仓位”记成当前 mid 浮盈。新增 `account_residuals()` 后：
- 市场 end 在 `settle_cutoff` 内且有确定 winner → 计入 **settled P&L**；
- 有 book 但未到结算 → 只计入 **mark P&L**，与已实现分栏；
- 无 winner 且无 book → 计入 `unresolved_cost`，**不扣成 0，也不计浮盈**；
- `realized_total = merge + settle`，`realized_roi` 用已关闭仓位的成本作分母；
- 新增单测覆盖“窗口后结算”“未结算不计 mark loss”“end 日期必须转 ISO 供 quote engine 使用”。

### 253.3 完整结算的 5 个窗口

配置：highest-only、NO-only、$8K、FIFO queue、improve=1、settle 到 10-23。

| 配置 | 10-14 | 10-15 | 10-16 | 10-17 | 10-18 | 合计 | 买入 | ROI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| NO 0.80–0.95, stable3h, spread<2c, size200 | −122 | +135 | +78 | +40 | +162 | **+293** | $9.24K | **3.17%** |
| NO 0.85–0.95, stable3h, spread<2c, size200, 6–48h | −25 | +96 | +45 | +9 | +103 | **+228** | $6.66K | **3.42%** |
| NO 0.90–0.95, stable3h, spread<2c, size200, 6–48h | −43 | +86 | +58 | +28 | +71 | **+200** | $5.68K | **3.52%** |

- 4 正 1 负，最差日 **−$122（−6.8%）**；不是“每天稳定赚”。
- 5 日合计约 **$46–59/天**，最大库存仅 **$1.1–1.9K**，$8K 大部分闲置。
- 10-19 窗口完整结算部分只有 **+$24**，另有 **$750 unresolved**；
  10-20 窗口只有 **+$82**，另有 **$1,636 unresolved**。这两窗不能外推。

### 253.4 放量测试：宽覆盖和更大 size 都不解决容量

去掉 stable/spread 过滤、只保留 NO 0.85–0.95，同一 5 窗：

| 配置 | 买入 | P&L | ROI |
|---|---:|---:|---:|
| size45, 6–48h, 宽覆盖 | $25.4K | **+$1** | **0.01%** |
| size100, 6–48h, 宽覆盖 | $30.5K | +$49 | 0.16% |
| NO 0.90–0.95, size45, 6–48h, 宽覆盖 | $18.2K | **+$221** | 1.22% |
| NO 0.80–0.95, size45, 6–48h, 宽覆盖 | $32.7K | +$28 | 0.09% |

- 成交量可以放大到 $5–7K/天，但多出来的成交主要是**有毒流**；宽覆盖 0.85–0.95
  在 5 天里净额几乎为零。
- 窄带 size200→400→800：P&L 约 +$217→+$205→+$205，买入 $7.16K→$7.52K→$7.52K；
  **size 400 以后完全饱和**，因为单笔打印深度和队列位置限制，而不是账户资金。

### 253.5 目标型配对臂仍为负

同一 5 个完整结算窗口，queue+sticky、size5、YES mid≤0.97：

| arm | 买入 | 已实现 | MERGE | 结算残腿 |
|---|---:|---:|---:|---:|
| h8s5 improve1 | $20.5K | **−$151** | +$556 | −$707 |
| h8s5 + min YES 0.10 + join size10 | $29.7K | **−$37** | +$1,264 | −$1,301 |
| h8s5 improve1, 6–48h | $17.8K | **−$77** | +$424 | −$500 |

配对臂的 MERGE 仍然存在，但每一版都被残腿结算吃回；这与 §247 的结论一致：
**瓶颈不是 merge，而是我们配对后留下的腿质量**。目标有早期方向和更长持有期，
我们没有复制到。

### 253.6 为什么无队列模型看起来更好

`m3_coverage.py` 的保守 fill-model 上限（仅统计已结算条件，size45、0.85–0.95）为：
- 1,722 笔报价覆盖 / 1,763 笔；
- 37,462 股、$34.3K 买入、**+$1,927（+5.14c/股，$265/天）**；
- size200 上限约 +$3,040（$418/天）。

但该模型默认每笔触价打印都能成交；FIFO queue 后同 5 窗只剩 +$228。两者差约
**$1.7K**，说明队列位置/真实成交率是主约束，不能把 fill-model 的 $265–418/天当预期。

### 253.7 最终判断

- 目标长期为正的机制是真实的，但薄：**1.45% of gross buys**，且 8–10 月只有
  0.71%–1.26%；它的利润来自配对条件 +$168K，裸腿再吃掉约 $136K。
- 我们能稳定复现的只有窄带 favorite NO carry；完整结算 5 天 +$200–293，
  日收益 $45–59，最大库存 <$2K。**无法用 $8K 达到目标 $150+/天 的绝对量级。**
- 放大 size、宽覆盖、配对、主动补腿都没有改变这个上限；唯一能增加绝对收益的方向
  是增加独立市场/资金，而不是继续调价格参数。
- 前向 36h 出现短样本冲突：`h8s5` 35.9h realized **+$163.8 / eq_mkt +$319.4**，
  pair 62%、pickoff 32%、maxDD $10.65，24h gate PASS；但同臂历史上 5 个完整结算日为
  **−$151**。`h8fav6f` 27h realized +$286.8，但开放库存 $7.97K、**eq_mkt −$1,711**；
  旧 gate 只看 realized 会误判，现已把 **eq_mkt > 0** 加入硬门。
- 因此仍 **NO-GO**。24h gate 在 h8s5 上通过不等于长期；`--min-age 120` 当前全部 WAIT。
  必须等 120h + 真实 settle；若届时 FIFO 成交率 <50%、eq_mkt 转负或单位 edge 掉到 0，
  应直接否决该线，不再做参数搜索。

## 254. 深挂是缺失的执行机制：NO 0.75–0.95 + ladder5 五窗 +$741/$148 天；已启动前向（2026-10-23 05:xx）

> **已被 §255 取代：** 本节数字来自未区分 `--size` 上限与 `--fav-size` 强制的早期回放；
> 其中 +$741/+$718 不再是上线决策基准。长期主候选见 §255 的 touch-sized 0.80–0.95。

### 254.1 目标执行审计 → 可执行假设

目标地址的 29.5% 买单成交在 bid 下方，平均相对 mid +5.1c；我们此前的 improve1
只在 bid+1 tick 挂一层，完全缺少这一半执行机制。新增 `shadow.py --ladder N` 与
`pair_shadow_replay.py --ladder N`：每层同 size，向下每 tick 一层；FIFO replay 中
只有 print 触及该层才成交，触价层仍先消耗记录到的 touch depth。

### 254.2 完整结算五窗（10-14→19）

配置：highest-only、NO-only、stable3h≤3c、NO spread<2c、size200、$8K、
settle 到 10-23、只计真实已实现（merge+settle），未结算单列。

| 配置 | 买入 | 已实现 | ROI | 最大库存 |
|---|---:|---:|---:|---:|
| NO 0.75–0.95, ladder3, no-horizon | $15.67K | **+$718** | 4.58% | $3.70K |
| NO 0.75–0.95, ladder4, no-horizon | $16.36K | **+$738** | 4.51% | $3.88K |
| **NO 0.75–0.95, ladder5, no-horizon** | **$16.87K** | **+$741** | **4.39%** | **$3.98K** |
| NO 0.75–0.95, ladder3, 6–48h | $14.76K | +$666 | 4.51% | $3.60K |
| NO 0.80–0.95, ladder3, no-horizon | $14.50K | +$606 | 4.18% | $3.37K |
| NO 0.85–0.95, ladder3, 6–48h | $10.81K | +$425 | 3.93% | $2.51K |
| NO 0.70–0.95, ladder3, 6–48h | $16.43K | +$63 | 0.38% | $3.86K |

ladder5 的日序列：**−85 / +208 / +260 / −45 / +402**，合计 +$741（约 $148/天）。
3 正 2 负；最差日 −$85。0.70–0.95 塌到 +$63，说明 **0.75 是真实下限**，
不是连续可调的参数。size 300/400/800 与 ladder3 相同或更差；ladder5 是最后一个
有小幅增量的深度。

稳定阈值也不是任意选的：同一 ladder5/no-horizon 五窗，stable 2c/3c/4c/6c 分别为
**+$524 / +$741 / +$315 / +$584**；3c 是明确的局部最优，4c 反而最差。

### 254.3 拆带：不是单带偶然

同一五窗、ladder3、size200、no-horizon：

| 子带 | 买额 | 已实现 | ROI | 最大库存 |
|---|---:|---:|---:|---:|
| 0.75–0.80 | $1.89K | +$121 | 6.39% | $0.46K |
| 0.80–0.85 | $3.56K | +$97 | 2.73% | $0.89K |
| 0.85–0.90 | $2.47K | +$115 | 4.65% | $0.95K |
| 0.90–0.95 | $9.69K | +$356 | 3.67% | $2.17K |

四个子带合计为正；收益主要集中在 0.90–0.95 和高价带的成交深度，但 0.75–0.80
也有 4/5 天为正。目标长期 closed 单腿数据同样显示 0.75–0.95 全为正，因此保留该带。

### 254.4 样本外与失败扩容

- **10-13 尾段**（14h，未参与筛选）：ladder3 no-horizon +$90 / $653 买入 = 13.75%，
  但样本很小，不能单独外推。
- **10-19/20 部分结算**：ladder3 no-horizon 分别为 **+$51（unresolved $1,515）**、
  **+$152（unresolved $2,446）**；6–48h 为 +$64/+$143。已实现为正，但大部分仓位
  尚未结算，不能算 final。
- **放宽条件层**：stable5/spread2 deep size200 五窗 +$379 / $8.75K；stable8/spread4
  deep size100 +$698 / $29.7K（ROI 2.35%）。绝对额不低，但重叠严重、单位 edge 下降。
- **与核心不相交的卫星**：排除核心 5 天报价过的 767 个条件后，放宽 deep size100
  只剩 250 笔、**−$309**；stable5/spread2 deep 只有 $200 买入、−$12。**没有第二层 alpha。**
- **高带小卫星**：在核心未报价条件上，0.90–0.95、stable5/spread3、deep、size20
  五窗只有 22 笔、$446 买入、**+$29**；与核心 $4K 上限版本合计 +$757（约 $151/天），
  但增量只有 $6/天且样本极薄，不能当作可依赖的第二 alpha。
- **pair_complete_at_cap**：ladder5 五窗 +$746 vs +$741（噪声）；
  `complete_naked` 只有 +$206，主动补腿仍然毁 edge。
- **其他天气族**：同一 10-18→19 窗口，最低温/降水/降雪在 band+stable+spread
  过滤后 **0 fill**；最低温有 25.7K books、2.2K prints，但触及我们价位的没有。
- **非天气**：本地 nonweather universe 仅 90 个条件、绝大多数 2026-11 至 2029 到期，
  90 个里只有 4 个已结算，不能做 5 天结算回测；不作为当前容量。
- **复制目标自己的 NO 0.75–0.95 成交**：4 个 24h 窗口按目标成交价、0 滑点持有到结算为
  −$120 / +$1,165 / −$207 / +$364，方向不一致；加 1c 滑点后更差。目标选择本身不是
  可直接复制的 alpha，不能替代我们的深挂。

### 254.5 前向与新 gate

已开四个前向臂（30s cycle、$8K、prewarm）：
- `h8l3_7595`：0.75–0.95、ladder3、no-horizon
- `h8l3_7595h`：同配置、6–48h
- `h8l3_8095`：0.80–0.95、ladder3、no-horizon 对照
- `h8l5_7595`：0.75–0.95、ladder5、no-horizon（历史绝对额最高）

新增 `scripts/carry_gate.py`：carry 策略不再被 40% pair-rate 硬门误杀，改为要求
`realized > 0`、`eq_mkt > 0`、日志 equity 最大回撤 <25% cap、到期仓位真实结算覆盖
≥95%。前向 120h 是长期门槛，不是 24h。

冷启动基础设施也修了：`shadow.py` 新 state 从 tape EOF 开始，不再回放 220MB 历史
prints；资产映射改为一次性 SQLite `data/tape/asset_index.sqlite`（17,240 tokens），
避免每个进程解析 447MB `universe_hist`。

### 254.6 当前判断

历史最优 **+$741 / 5 天 / $148 天** 已经贴近目标 10 月下界 **$156/天**，且单位 ROI
4.39% 远高于目标长期 1.45%；但它是 5 天历史、前向刚启动、真实成交和结算尚未验证。
因此仍 **NO-GO**。下一步只看 120h 的成交率、eq_mkt、回撤和 ≥95% settle；若通过，
再进入 $8K 小额实盘演练，而不是继续在 5 天样本上搜索参数。

## 255. **长期稳健性 + 回放口径修正**：0.80–0.95 才是长期核心；touch-sized 200 是主候选，forced fav-size 200 另算（2026-10-23 06:xx）

### 255.1 目标数据再次完整刷新

`fetch_target_full.py` 之前即使仍有 3 页失败也会正常退出；现已改为记录并重试失败 offset，
仍未补齐则 exit 2。重抓结果 **57,892 closed + 21,000 open，0 页失败**。
全口径净额从 **+$31,767 更新为 +$32,488 / $2.2047M = 1.47%**；6 个月每月仍为正
（2,273 / 2,355 / 7,487 / 5,795 / 10,139 / 4,438）。closed-only 为 +$46,795，
open 净 −$14,306；配对条件 +$169,472、裸 YES −$39,100、裸 NO −$83,578。

长期稳健性用 **city-date event bootstrap**，不再以温度桶为单位（同一事件多桶高度相关）。
干净样本 = closed 中只有 NO、且同一 condition 不在 open 账本，共 4,092 条件 / 193,682 股：

| 价格带 | 股数 | 结算 edge | event 95% CI | 已实现 edge | event 95% CI |
|---|---:|---:|---:|---:|---:|
| 0.75–0.80 | 17,228 | +4.97c | [−0.11c,+9.56c] | +4.42c | [+2.75c,+6.09c] |
| 0.80–0.85 | 29,000 | +6.09c | [+2.71c,+9.15c] | +4.89c | [+3.85c,+5.90c] |
| 0.85–0.90 | 37,076 | +8.94c | [+7.25c,+10.34c] | +3.89c | [+3.05c,+4.66c] |
| 0.90–0.95 | 41,865 | +6.13c | [+5.28c,+6.85c] | +1.46c | [+0.92c,+1.98c] |
| 0.95–1.00 | 26,223 | +2.69c | [+0.49c,+3.81c] | **−2.71c** | [−4.28c,−1.70c] |
| **0.80–0.95** | **107,941** | **+7.08c** | **[+5.98c,+8.08c]** | **+3.22c** | **[+2.77c,+3.64c]** |

- 0.80–0.95 在 5–7 月 / 8–10 月两阶段都为正：结算 +6.28c/+9.05c，已实现 +3.51c/+2.50c。
  逐月已实现 5 正 1 负（9 月 −1.01c），不是“每月必赚”。
- 0.75–0.80 的结算 CI 跨零；它最近 5 天更赚，但不能当长期下限。
- 0.95–1.00 结算仍正、现金已实现为负，尤其 8–10 月；不进入核心带。
- 配对 `pc<=1` 在 6–10 月每个有规模月份都为正（+$103～+$75K）；`pc>1` 为
  −$8～+$1.0K（8 月以后基本打平/亏损）。严格 pair cap ≤1 是可复制的长期规则。

### 255.2 之前回放的 size 口径不一致

`quote_bucket()` 的 `--size 200` 只是**上限**，实际 quote size = min(200, touch depth)；
`--fav-size 200` 才会把价格 ≥ fav-size-min 的腿强行放大到 200。此前历史表把两者都写成
“size200”，而 `h8l3_*` 前向臂用了 forced 200、历史回放没有；`pair_shadow_replay.py`
还把 fav-size-min 写死 0.85，无法精确复现前向臂的 0.75/0.80。现已在 replay 增加
`--fav-size-min`，并新增测试锁定该参数确实进入 quote engine。

同时修正深档 FIFO 的描述：当前 `--queue` 对 **所有 at/below best bid 的阶梯**都先扣
touch depth；只有 improve 到 bid 上方的新最优价才是空队列。交接里“深档 ahead=0”的说法
不成立。新增 `--queue-mult N` 可把每层前置深度乘以 N 做压力测试。

### 255.3 同口径可复现矩阵（10-14→19，五窗全部真实结算到 10-23）

配置：highest-only、NO-only、stable3h≤3c、NO spread<2c、`--size 200`，
**不传 `--fav-size`**（touch-sized）、ladder3、no-horizon、FIFO、`--improve 1`。

| 配置 | 买入 | 已实现 | ROI | maxinv | 日序列 |
|---|---:|---:|---:|---:|---|
| 0.75–0.95, queue×1 | $15.64K | **+$686** | 4.39% | $3.51K | −43/+170/+222/+81/+256 |
| **0.80–0.95, queue×1** | **$14.37K** | **+$591** | **4.11%** | **$3.09K** | **−128/+175/+176/+128/+240** |
| 0.75–0.95, queue×2 | $11.98K | +$546 | 4.56% | $2.76K | +25/+102/+72/+60/+287 |
| **0.80–0.95, queue×2** | **$11.13K** | **+$443** | **3.98%** | **$2.51K** | **−25/+118/+27/+92/+231** |

- 0.80 核心在正常/加倍队列下都为正，且最大库存只有 $2.5–3.1K；0.75 只多约 $20/天，
  但长期证据弱，因此长期主配置取 **0.80 下限**。
- forced fav-size 200 的回放绝对额更高，但它把 maxinv 推到 $6–7K，且历史表/前向臂此前
  并未同口径；只能作为激进容量对照，不能与 touch-sized 结果混用。
- 早前 §254 的 +$741 ladder5 / +$718 ladder3 是另一套 touch-sized 短样本结果，
  没有保留同口径逐日 ledger；以本节可复现矩阵为准，不再作为上线决策依据。

### 255.4 新前向与结论

新增与历史同口径的 touch-sized 臂：
- **`h8l3n_8095`**：0.80–0.95、ladder3、no fav-size —— 长期主候选；
- `h8l3n_7595`：0.75–0.95 —— 带宽对照。

旧 forced-size 臂保留作激进执行对照，不参与主判定。`carry_gate.py` 已把两臂加入默认列表。
截至启动时只有报价/极少成交，**120h gate 仍 WAIT**。

> §256 在此之上补了容量剂量曲线：size100 + $6.5K 上限成为平衡主候选，
touch-sized 退为最低执行风险对照。

### 255.5 启动故障：asset index 并发重建导致 SQLite 损坏（已修）

新臂启动时 `data/tape/asset_index.sqlite` 报 `database disk image is malformed`。
根因不是 SQLite 本身，而是 `universe_hist.jsonl` 每轮追加后都比 index 新，
`ensure_asset_index()` 的 mtime 规则让**每个冷启动进程都触发一次原子重建**；
旧进程仍持有旧连接的 WAL，重建/替换与并发写入叠加后损坏。修复：

- 只要现有 index 通过 `PRAGMA quick_check` 就**不再按输入 mtime 重建**；
- 损坏时明确报错并要求停服后 `asset_index.py --build --force`，不在多进程运行时偷偷替换；
- `update_rows` 用跨进程 flock 串行化写入；构建完成后删除 tmp WAL/SHM 再原子替换；
- 已停掉 watchdog/recorder/shadow，重建 17,280 tokens（quick_check=ok），再恢复托管。

重启后 recorder/sweeper 和 15 个 shadow 臂均已恢复；新臂初始报价为 0 只是等待
recorder 产生新 book，不是策略失效。此故障也说明：长期运行前必须把“索引/状态文件并发”
当作正式上线条件，而不只是看策略回放。

长期结论更清楚了：目标能连续 6 个月赚钱，不是天气预测，而是
**favorite NO carry（0.80–0.95）+ 只在 pair cost≤1 时配对 + 小单广覆盖**；
它的裸 YES 尾巴和 `pc>1` 配对是可以主动避开的亏损源。我们的 0.80 核心在 5 天和
2× 队列压力下都为正，但样本仍只有 5 天，且前向尚未验证，**继续 NO-GO**。

## 256. 容量剂量曲线：size100 + $6.5K 上限在同期窗口首次打平/略超目标（2026-10-23 06:xx）

### 256.1 同一配置下只改 favorite 腿的 size

五个完整结算窗口 10-14→19；NO 0.80–0.95、stable3h≤3c、NO spread<2c、
ladder3、no-horizon、FIFO、`improve=1`。`--fav-size` 是价格 ≥0.80 的腿的
**最低挂单量**；实际成交仍受 print size 截断。

| favorite size | FIFO | 买入 | 已实现 | ROI | maxinv | 日序列 |
|---|---:|---:|---:|---:|---:|---|
| touch-sized | ×1 | $14.37K | +$591 | 4.11% | $3.09K | −128/+175/+176/+128/+240 |
| touch-sized | ×2 | $11.13K | +$443 | 3.98% | $2.51K | −25/+118/+27/+92/+231 |
| 50 | ×1 | $26.33K | +$1,395 | 5.30% | $6.18K | +40/+293/+507/+36/+519 |
| 50 | ×2 | $21.85K | +$1,087 | 4.98% | $4.97K | +108/+234/+293/−11/+463 |
| **50, cap $6.0K** | ×1 | $25.77K | +$1,373 | 5.33% | $5.72K | +40/+293/+444/+36/+560 |
| 100 | ×1 | $32.01K | +$1,843 | 5.76% | $7.27K | +96/+429/+601/+52/+665 |
| 100 | ×2 | $27.37K | +$1,498 | 5.47% | $6.27K | +133/+375/+419/−24/+595 |
| **100, cap $6.5K** | ×1 | $29.48K | **+$1,764** | **5.98%** | **$6.44K** | **+96/+400/+567/+52/+649** |
| 100 | ×3 | $24.50K | +$1,201 | 4.90% | $5.39K | +25/+362/+321/−57/+550 |
| **100, cap $6.5K** | **×4** | **$22.59K** | **+$1,072** | **4.75%** | **$5.07K** | **+12/+353/+284/−77/+500** |
| 200 | ×1 | $34.35K | +$2,149 | 6.25% | $7.50K | +95/+482/+626/+120/+826 |
| 200 | ×2 | $31.07K | +$1,988 | 6.40% | $6.91K | +201/+440/+446/+75/+826 |

- **size50 是保守容量点**：$6K 库存上限时 +$1,373/5 天、maxinv $5.72K、5/5 天正；
  $8K 账户实际还留约 $2.3K 现金。
- **size100 + $6.5K 上限是平衡点**：+$1,764/5 天、5/5 天正、maxinv $6.44K；
  2×/3×/4× 队列压力仍 +$1,498/+$1,201/+$1,072，maxinv 降到
  $6.27/$5.39/$5.07K。按 $8K 账户还留约 $1.5K 现金；执行假设大幅收紧后仍未归零。
  日 P&L 的 5 天 bootstrap 均值（仅作区间提示，日间有重叠仓位）：
  q1 [$139,$566]、q2 [$100,$481]、q3 [$43,$429]、q4 [$27,$398]；
  4× 队列下仍跨在正区间，但下界已经明显变薄。
- **size200 是激进容量对照**：正常 +$2,149、2× 队列 +$1,988，但 maxinv 到
  $6.9–7.5K，正常路径几乎打满资金；不先作为主配置。

### 256.2 与目标的同期对比

目标地址在 expiry day 10-14→19（6 天）的 closed+open 记账净额为 **+$1,721**；
为了和我们的 5 个 12:00 窗口保守对齐，取 expiry day 10-15→19 **+$1,243（约 $249/天）**。
我们的 size100 + $6.5K 上限在 10-14→19 五窗为 **+$1,764（约 $353/天）**。

caveat：目标是按到期日聚合、我们是按 12:00→12:00 成交窗口，二者不是严格同一批仓位；
但这个保守对齐足以说明：**size100 正常队列高于目标五日窗口，3× 队列压力 +$1,201
已经接近目标的 +$1,243，而不是数量级落后**。

用目标的长期单位 edge 做保守折算：size100 cap $6.5K 五窗成交 **36,043 股**。
若我们的前向只保留目标 6 个月的 **+3.22c/股**，对应 **+$232/天**；
按 3× 队列压力的 29,602 股也只有约 **+$191/天**。也就是说，即使 size 带来的
5 天高 ROI 全部衰减到目标水平，size100 仍有希望停在目标 **$191–249/天** 附近；
要稳定超越，则必须在前向维持 **≥4c/股**。这是下一道真正需要验证的指标。

### 256.2b 样本外：未参与筛选的 10-13 尾段

回放窗口 **10-13T22:00→10-14T12:00（14h）**，100% 结算覆盖，之前未用于 size 选择：

| 配置 | 买入 | 已实现 | ROI | maxinv |
|---|---:|---:|---:|---:|
| size100 + $6.5K, queue×1 | $1,403 | **+$150** | 10.71% | $1.31K |
| size100 + $6.5K, queue×2 | $1,285 | +$128 | 9.95% | $1.19K |
| size50 + $6.0K, queue×1 | $984 | +$107 | 10.86% | $0.89K |
| touch-sized, queue×1 | $458 | +$52 | 11.43% | $0.41K |

14h 不能外推成日收益，但它说明 size 剂量和正 edge 不是只在 10-14→19 这五个被用来
筛选的窗口里成立。下一道仍是 120h 前向，而不是再找更短的历史窗口。

10-19→20 和 10-20→21 仍未达到完整口径：size100 已实现分别为 −$35（coverage 63%）
和 +$130（coverage 27%），后者 mark 仍 −$622。它们只能作状态观察，**不加入五窗合计**。

同一 size100 + $6.5K 上测了目标式的 **6–48h** 和只剔除尾盘的 **min 6h**：两者结果完全相同
（max 48h 没绑到），q1/q2 为 **+$1,552 / +$1,221**、maxinv约 $6.3K，均低于 no-horizon 的
**+$1,764 / +$1,498**。**时间门被否定**；它没有降低尾盘风险，只砍掉了盈利成交。

同样在 size100 + $6.5K 上把 ladder3 加到 ladder5：五窗 **+$1,758**（买入 $29.93K，
maxinv $6.35K），与 ladder3 的 **+$1,764**（$29.48K，$6.44K）实质相同。多出的两层
只增加订单数和执行复杂度，没有增加收益。**保留 ladder3**。

新增 city-date event 遥测后，size100 五窗的峰值单事件库存分别只有
**$706 / $466 / $680 / $474 / $655**，每天覆盖 **51–67 个 events**。总库存虽然可到
$6.4K，但分散在几十个独立事件上；当前不需要再加事件级硬上限。这个指标也要进入
前向 gate，若真实峰值事件库存持续 >$1.5K 再收紧。

3h 稳定阈值也在 size100/$6.5K 上做了单变量扫描（q1）：
**2c +$1,463 / 3c +$1,764 / 4c +$1,093 / 6c +$753 / 关闭 +$190**，
对应 maxinv $6.2–6.5K。3c 是局部峰值，关闭过滤后几乎打平，说明这个过滤器承载了
真实的逆向选择防护，不是可随意删除的参数；但 3c 的邻点下降较陡，前向必须确认。

波段边界也做了对照：`0.85–0.95` size100/$6.5K 为 **+$1,244**、maxinv $6.09K，
几乎正好等于目标的五日 +$1,243；`0.80–0.95` 为 +$1,764。也就是说 0.80–0.85
贡献约 **+$104/天**。目标长期数据里 0.80–0.85 的已实现 edge 仍为 +4.89c/股，
所以主配置保留 0.80；若前向发现低带逆向选择变差，可退到 0.85–0.95 的低库存备选。
不能把 +$353/天当长期 run-rate。

### 256.3 新前向臂与主配置

新增两个带真实现金缓冲的臂（2026-10-23 06:13 启动）：
- **`h8l3f100_8095`**：size100、$6.5K 库存上限、0.80–0.95 ladder3 —— 平衡主候选；
- **`h8l3f50_8095`**：size50、$6.0K 库存上限 —— 保守对照。

旧 `h8l3f?` 的 $8K 无缓冲结果只作剂量上限对照；`h8l3n_*` touch-sized 仍是
最低执行风险对照。三档一起跑 120h。若 size100 在真实前向中成交/equity/真实 settle
都过门，再上 $8K 实盘演练；若 size100 的 equity 或尾部明显差于 size50，则退到 size50。
当前仍是 **NO-GO**。

`carry_gate.py` 也同步增强：自动从每条臂的日志读取真实 `max_exposure` 和峰值 `inv_sz`，
输出 realized/buy 单位 edge、maxinv、maxDD、open、settle coverage。这样 120h 判定不会
把“realized 正但库存打满/单位 edge 为 0”的臂误判为通过。

**预注册阈值**（在看到 120h 结果前固定）：
- 进入 $8K 实盘演练：age≥120h、realized>0、eq_mkt>0、settle coverage≥95%、
  maxDD<25% cap、**unit edge ≥3.22c/股**（目标 6 个月已实现水平）。
- 宣称“稳定超越目标”：unit edge **≥4.0c/股**，且至少 30 天/两个月保持；120h 只够
  作为进入演练的门，不够作为超越证明。
- 运行命令：`python3 scripts/carry_gate.py --min-age 120 --min-unit-c 3.22`。

## 257. 长期分层：目标 0.80–0.90 的单位 edge 是 0.90–0.95 的 3 倍；按 3:1 分 size 后五窗 +$2,113（2026-10-23 07:xx）

§256 的 0.80–0.95 把所有 favorite 腿当作同一资产，但目标 6 个月的干净单腿
数据并不平：越高价，胜率越高而**已实现现金 edge 越低**。这次不是再扫一个短窗参数，
而是先用目标跨月数据定下价格分层，再用同一套 FIFO 回放验证。

### 257.1 目标长样本的 band 阶梯

样本仍是 closed 中恰好只有 NO 腿、且同 condition 不在 open 账本里的条件；币种为
`realizedPnl`，bootstrap 以 city-date event 为重采样单位（§255）。

| band | n | shares | settle edge | realized edge (95% CI) | 正月份 | top1% events | ex-top1 realized | 城市 realized/settle 正 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.80–0.90 | 1,309 | 66,076 | +7.69c | **+4.33c [3.69, 4.96]** | 5/6 | 9.4% | +3.92c | 40/42 / 37/42 |
| 0.90–0.95 | 894 | 41,865 | +6.13c | **+1.46c [0.92, 1.98]** | 5/6（9月≈0） | — | — | — |
| 0.80–0.95（旧） | 2,203 | 107,941 | +7.08c | +3.22c [2.77, 3.64] | 5/6 | 11.5% | +2.85c | 47/49 正 |

- 0.80–0.90 的 realized 逐月为 **+6.70/+2.73/+4.43/+6.00/−6.66/+3.79c**；
  唯一负月 9 月只有 885 股（不是规模月份）。leave-one-month-out 的 realized 仍在
  **+4.07～+4.55c**，不是被某一个月抬起来的。
- 0.90–0.95 几乎每月都正（9 月约 0），但单位 edge 只有 0.80–0.90 的约三分之一；0.95–1.00 的
  realized 已是 **−2.71c**。因此“高胜率”不能替代“高单位现金 edge”。
- 直接含义：不是把整个 0.80–0.95 都放大到 300，而是 **0.80–0.90 用 300 股、
  0.90–0.95 用 100 股**。按目标样本的股数做 3:1 加权，长期先验约为
  **+3.83c/股**，高于旧 band 的 +3.22c/股。复现：
  `python3 scripts/target_regime_analysis.py` 的 `band durability` 表。
  注意这个 3:1 是 **realized** 口径；我们是持有到结算，settlement edge 下
  0.90–0.95 仍有 +6.13c，premium cap 是资金分配而非“负 edge”判断（§262）。

### 257.2 本地五窗 FIFO 验证

五个完整结算窗口 10-14→19；NO-only、stable3h≤3c、NO spread<2c、ladder3、
no-horizon、`improve=1`、FIFO sticky queue、上限 $6.5K。`premium_size` 是
**只在 ≥0.90 的 INITIATION 腿上把 size 压到 100** 的新参数；pair-completion 不受此限制。

| 配置 | FIFO | 买入 | 已实现 | ROI | 单位 edge | maxinv | 日序列 |
|---|---|---:|---:|---:|---:|---:|---|
| 0.80–0.95，size100（旧主） | ×1 | $29.48K | +$1,764 | 5.98% | +4.89c | $6.44K | +96/+400/+567/+52/+649 |
| 0.80–0.90，size200 | ×1 | $17.43K | +$1,441 | 8.27% | +6.83c | $5.16K | +128/+289/+432/−24/+616 |
| 0.80–0.90，size300 | ×1 | $18.67K | +$1,496 | 8.02% | +6.64c | $5.37K | +145/+295/+456/+15/+585 |
| **分层 300/100（新主）** | **×1** | **$29.80K** | **+$2,113** | **7.09%** | **+5.83c** | **$6.20K** | **+435/+376/+552/+128/+622** |
| **分层 300/100（新主）** | **×2** | **$27.69K** | **+$1,675** | **6.05%** | **+5.01c** | **$6.05K** | **+174/+371/+375/+51/+704** |
| **分层 300/100（新主）** | **×3** | **$25.69K** | **+$1,580** | **6.15%** | **+5.11c** | **$5.76K** | **+186/+328/+312/+4/+750** |
| **分层 300/100（新主）** | **×4** | **$24.80K** | **+$1,612** | **6.50%** | **+5.41c** | **$5.35K** | **+244/+382/+287/−15/+714** |

- 分层配置在**同样的买入额**（$29.8K vs $29.5K）上把旧主从 +$1,764 提到 **+$2,113**，
  maxinv 反而从 $6.44K 降到 $6.20K；2× 队列 +$1,675，也高于旧主 2× 的 +$1,498。
  3×/4× 队列仍 **+$1,580/+$1,612**，比旧主 4× 的 +$1,072 高约 50%。
- 五窗日 P&L bootstrap 95%（仅作区间提示，仓位跨日重叠）：q1 **[$274,$559]**、
  q2 **[$149,$531]**、q3 **[$113,$553]**、q4 **[$116,$543]**；四档都没有跨零。
- 单位 edge 稳定在 **5.0–5.8c**，高于目标 0.80–0.90 长样本的 4.33c，也高于 3:1
  加权先验 3.83c。不能据此把 5 天当长期；逐日对照其实是 **2 天更好、3 天略差**
  （详见 §258），总量优势主要来自 10-14 和 10-17 两天，不能当成已证明的稳定 alpha。

### 257.3 样本外与执行含义

未参与筛选的 **10-13T22:00→10-14T12:00（14h）**，100% 结算覆盖：

| 配置 | 买入 | 已实现 | ROI | maxinv |
|---|---:|---:|---:|---:|
| 分层 300/100，×1 | $1,511 | **+$163** | 10.82% | $1.41K |
| 分层 300/100，×2 | $1,402 | +$144 | 10.30% | $1.31K |
| 旧 size100，×1 | $1,403 | +$150 | 10.71% | $1.31K |

14h 不能年化，但方向和单位 edge 与五窗一致。分层配置会自然产生少量 YES 补腿
（持 NO 后以 maker 完成 pair），五窗 merge/buy 为 **3.6%–11.2%**，而不是靠主动
吃单；这正是目标“小单、广覆盖、能补齐才补”的可执行部分。

### 257.4 决策与未完成项

- **新主候选：`h8tier_8090_9095`**。0.80–0.90 报价 300 股；0.90–0.95 报价 100 股；
  NO-only 起步、stable3h≤3c、NO spread<2c、ladder3、FIFO improve1、$6.5K 库存上限。
  2026-10-23 07:06 启动 120h 前向 A/B，旧 `h8l3f100_8095`、`h8l3f50_8095` 保留对照。
- 目标长期先验按 3:1 加权为 **+3.83c/股**；以五窗 24.8K–29.8K 股的成交规模折算，
  保守长期上限约 **$228–278/天**（不含更高 5 天 edge），仍接近目标的 +$249/天。
- **容量口径修正**：目标自身在 NO 0.80–0.90 的全部买入约 **2.6K 股/天**，这只是它的
  成交足迹，不是市场总流。5 天 tape 中可成为 NO bid 成交对手的流量（直接 SELL NO
  33,933 股 + 等价 BUY YES 补腿 722,213 股）合计 **756,146 股 / 151K 股/天**；我们的
  分层回放 36,273 股只占 **4.8%**。因此 7.2K/天不是明显超过市场容量，前向若只有
  3K/天也只是约 2% 捕获率。FIFO ×4 仍不建模其他做市商抢队列，但当前不能再用
  “2.7× 目标足迹”判定回放不可能成交。
- **超过目标 $249/天的量价门槛**：若长期只保留 3:1 加权先验 **3.83c/股**，需要
  `249 / 0.0383 ≈ 6,500 股/天`。分层 q1–q4 的成交分别为 **7,255 / 6,690 / 6,187 /
  5,957 股/天**：正常/2× 队列有余量，3×/4× 低于该线；只有单位 edge 维持 ≥4c，
  低成交量压力路径才能继续超过目标。前向判定必须同时看 unit edge 和股/天，不能只看 P&L。
- **分层专用 120h 门槛**：unit edge **≥3.83c/股**（目标 3:1 加权先验）才进入 $8K
  演练，且至少 **200 fills / $2,000 买入**（避免 2 笔幸运成交通过）；旧 size100/50
  对照仍用 3.22c。已有“稳定超越”预注册线仍是 4.0c/30 天，目标核心 0.80–0.90 的
  4.33c 是更强的长期核心基准。
- **仍未完成**：120h 前向（约 10-28 07:xx 到期）、真实 settle 覆盖、FIFO 真实成交率、
  equity 回撤、事件集中度；10-21/22 的天气结算尚未全部落地，因此不把 9 天本地 tape
  硬拼成完整样本。**当前仍是 NO-GO，不上真钱。**

## 258. 事件归因与逐日对照：分层总量 +$2,113，但逐日只有 2/5 更好；保留为研究主候选而不是“已验证赢家”（2026-10-23 07:xx）

为避免把总量差额误当成稳定 alpha，给五窗回放加了 city-date event 归因：
`event_pnl = merge gain + settlement P&L`，逐窗与 `realized_total` 完全对账。
同一批窗口对照旧主候选（0.80–0.95、fav-size 100、cap $6.5K）。

| 日期 | 旧主总 P&L | 分层总 P&L | 旧主 top1/max/min | 分层 top1/max/min |
|---|---:|---:|---:|---:|
| 10-14 | +$96 | **+$435** | $78 / $78 / −$137 | $175 / $175 / −$138 |
| 10-15 | **+$400** | +$376 | $41 / $41 / −$71 | $54 / $54 / −$71 |
| 10-16 | **+$567** | +$552 | $76 / $76 / −$68 | $103 / $103 / −$68 |
| 10-17 | +$52 | **+$128** | $81 / $81 / −$254 | $112 / $112 / −$275 |
| 10-18 | **+$649** | +$622 | $108 / $108 / −$53 | $110 / $110 / −$14 |
| **合计** | **+$1,764** | **+$2,113** | 5 日最大正事件 $108 | 5 日最大正事件 $175 |

- **逐日不是单调占优**：分层只在 10-14、10-17 更好，另外三天合计少约 $43；
  总量 +$349 的差额几乎全部来自 10-14（+$339）。这可能是 day-level 事件方差，
  也可能是 size300 在那天抓到了更多有利成交；5 天无法区分。
- 单事件尾部没有失控：分层最差单事件 −$275，旧主 −$254；分层最大正事件 $175，
  最大事件库存 $1,054（约为 $6.5K cap 的 16%）。当前不增加事件硬上限，但前向若
  30 天出现 top1 event 持续 >25% 或峰值 event inventory >$1,500，再收紧。
- **决策仍是先验驱动，不是 5 天 alpha 驱动**：目标 6 个月 0.80–0.90 的 +4.33c
  vs 0.90–0.95 的 +1.46c 才是分层的理由；本地回放只是说明分层没有把尾部放大。
  `h8tier_8090_9095` 保留为研究主候选，`h8l3f100_8095` 保留为冻结对照，120h 前向
  同时看两者的逐日/unit edge；若分层只是 10-14 的偶然，前向会直接暴露。
- 复现命令仍为 §257.2 的 tier 参数；新增 `event_net/top1%/max/min/neg` 输出，回归
  `scripts/test_pair_replay_queue.py` 已覆盖 merge/settle 两段事件归因。

## 259. 被否决的两个增量：pair-at-cap 与更保守的 200/100 分层（2026-10-23 07:xx）

- **pair-at-cap**：在 tier 300/100、10-14 单窗上，把补 YES 的报价抬到 pair-cost 上限，
  得到 **+$402 / $5.43K / merge-buy 7.0%**；基准同窗 **+$435 / $5.63K / 5.6%**。
  补腿更多但价格更差，净额下降，和 §249 的旧结果一致；不再扩大测试。
- **200/100 分层**：五窗合计 **+$1,824**、单位 **+4.97c**、maxinv **$6.29K**；
  300/100 为 **+$2,113 / +5.83c / $6.20K**。200/100 不仅收益低，库存也没有更低，
  被 300/100 支配，直接否决。
- 结论：保留 300/100 作为研究主候选；pair-at-cap 和 200/100 都只作为已排除的
  执行/容量对照，不再占用前向资源。当前唯一有效的新增方向仍是等待 120h 前向和
  更多真实结算，而不是继续扫短窗参数。

## 260. 23:00Z 小时切片：前向刚开始的 2 笔/20min 不是异常；日内成交高度不均匀（2026-10-23 07:xx）

前向 `h8tier_8090_9095` 在 23:00Z 附近启动，20 分钟只有 2 笔，容易被误读成
“回放高估 10 倍”。用同一套 tier 300/100 配置对 23:00Z→00:00Z 做 1h 回放：

| 日期 | fills | 股数 | 已实现 | 备注 |
|---|---:|---:|---:|---|
| 10-15 | 23 | 632 | +$64 | 100% 覆盖 |
| 10-16 | 12 | 264 | +$24 | 100% 覆盖 |
| 10-17 | — | — | — | **0 books，tape 缺口**；不可当策略失效 |
| 10-18 | 3 | 18 | +$2 | 100% 覆盖；该小时极清淡 |
| 10-19 | 16 | 213 | +$18 | coverage 90%，只作观察 |

- 同一策略日均为 +$316–$423，但 23Z 这小时只有 +$2–$64；**日收益不是均匀分布在
  24 小时**。前向只跑了 20 分钟，不能据此判断 120h gate。
- 当前小时的平均成交约 3–23 fills/h，前向的 6 fills/h 落在区间内；真正要看的是
  连续 5 天的总和、活跃小时的成交率、以及真实 settle。
- 10-17 的 23Z 回放没有 book，说明 tape 仍有局部缺口；这条时间切片不能作为
  “低成交”证据。后续所有小时切片先检查 books/prints 覆盖，再解读 P&L。

同日 07:15 尝试把 **10-19→20** 补成第 6 个完整窗口，但 tier 回放的
`closed_cov` 只有 **61.5%**、仍有 **$2.4K unresolved**：窗口内买到的仓位包含
10-21/22 才到期的市场，所以“10-20 当天到期的条件 100% 已决”不等于整窗已决。
条件级覆盖当时为 10-20 100%、10-21 26.7%、10-22 1.9%；因此这批 −$141 的结果
**没有加入五窗合计**，也没有据此改策略。等真实结算覆盖到 ≥95% 再重跑。

## 261. 分层 size 的潜在奖励 upside：当前估算上限约 +$56/天，但不计入回测/门槛（2026-10-23 07:xx）

目标地址中位 5 股，低于 rewardsMinSize，长期几乎拿不到流动性奖励；我们的 300/100
分层可能刚好跨过奖励门槛。用 `scripts/reward_watch.py` 对当前真实挂单和可见 touch
competition 估算：

| 臂 | 估算奖励上限 | 计分市场 | quote sizes |
|---|---:|---:|---|
| `h8tier_8090_9095` | **$56.40/day** | 4 | 100 / 300 |
| `h8l3f100_8095` | $44.95/day | 4 | 100 / 117 / 187 |
| `h8l3f50_8095` | $38.94/day | 4 | 50 / 85 / 117 / 187 |

- 这是 `daily_rate * ourQmin/(ourQmin+visible competition)` 的**上限**：只看见 touch
  竞争，忽略更深层竞争、奖励资格变化和分配延迟；不能当作已实现收入。
- 回测、state P&L、120h gate 都**不包含**奖励。若实盘奖励为零，基础策略仍需独立成立；
  若每月能拿到接近这个上限，它会是额外的长期 upside，而不是主策略的前提。
- 这也是 size300/100 相对 target size5 的一个执行优势，但必须用实盘/真实 reward
  accrual 验证；在没有现金到账前不改 gate。

## 262. realized vs settlement 口径修正：0.90–0.95 不是“有毒”，premium 100 是资金分配选择（2026-10-23 07:xx）

§257 用目标的 **realized** edge 得到 0.80–0.90 : 0.90–0.95 ≈ 3:1，并据此把 premium
cap 设为 100。但我们的策略是**持有 NO 到实际结算**，不执行目标的 CONVERSION；
因此更相关的长期先验是 **settlement edge**：

| band | settle edge | realized edge | 说明 |
|---|---:|---:|---|
| 0.80–0.90 | +7.69c | +4.33c | realized 有转换/执行记账折扣 |
| 0.90–0.95 | +6.13c | +1.46c | settlement 仍高，realized 被转换记账压低 |

同一 9 天 `band_adverse.py` 的 fill_model 也显示 0.90–0.95 的 +10m drift 为 −1.80c、
pickoff 46.9%，并不比 0.80–0.85 的 −2.50c/49.0% 更毒；settled edge 为 +2.53c。
所以 premium 100 **不是**因为高价带负 edge，而是因为同样的资金放在 0.80–0.90 的
单位 edge 更高、且不挤占主带报价。

五窗实测 300/200（更高 premium）：

| 配置 | 五窗 P&L | 单位 edge | maxinv |
|---|---:|---:|---:|
| 300/100（保留） | **+$2,113** | +5.83c | $6.20K |
| 300/200 | +$2,048 | **+5.92c** | **$6.10K** |
| 200/300/100（0.80–0.85 缩到 200） | **+$1,393** | **+4.14c** | ~$5.9K |
| 400/100（高带放大到 400） | +$1,983 | +5.60c | ~$6.15K |
| 300/400/100（只把 0.85–0.90 放到 400） | +$1,432 | +4.20c | ~$6.19K |

300/200 的单位 edge 略高、库存略低，但绝对 P&L 低 $65/5d；资金被 premium 带占用，
高 edge 主带成交减少。把 0.80–0.85 缩到 200 更差（+$1,393 / 4.14c），说明这个
看起来 settlement edge 较低的子带仍需要 300 才能拿到足够成交；不能用“单位 edge
略低”直接缩 size。保留 **300/100**。若前向显示 0.90–0.95 的 fill 率/edge 明显
好于预期，可再试 150 或 200，而不是直接放开到 300，也不要缩 0.80–0.85。
高带从 300 放到 400 也退化（+$1,983 / 5.60c），说明 0.80–0.90 的容量曲线在 300
附近已饱和；继续加 size 只增加库存、不增加收益。**300/100 是当前简单分层的最优点。**
只放大结算 edge 最高的 0.85–0.90（300/400/100）也退化到 +$1,432 / 4.20c；
目标的子带 settlement 差异不能直接转成我们的挂单 size，成交/队列路径才是主导。

同一 tier 300/100 在 10-14 单窗重测 3h 稳定阈值：**2c +$50 / 3c +$435 / 4c +$7**。
更严格或更宽松都明显变差，和旧 size100 五窗扫描的 3c 峰值一致；因此前向继续固定
3c，不再扫 2.5/3.5 这种更细的阈值。

## 263. 长期复核：目标靠 favorite carry，不靠“无风险配对”；新增 30 个活动窗口确认 0.80–0.90（2026-10-23 08:xx）

用户的问题是“如何像目标一样长期盈利，而不只是短期”。这一轮不调新的短窗参数，
而是把目标的长期利润来源再拆一次，并补了 6 段完整 24h 活动历史（06-20、07-20、
08-10、09-10、10-01；05-20 该日无成交）用于跨月复核。分析详见
`TARGET_LONGTERM_ANALYSIS.md §0-D`。

### 263.1 新增活动样本

clean 单腿 NO 定义不变：closed 中恰好只有 NO 腿，且同 condition 不在 open 账本。
30 个活动文件去重后，与 clean 条件相交得到 **2,295 笔 BUY、13,551 股**：

| 价格带 | fills | 股数 | 结算 edge |
|---|---:|---:|---:|
| 0.80–0.90 | 884 | 5,403 | **+4.91c** |
| 0.90–0.95 | 513 | 3,024 | +5.02c |
| 0.95–1.00 | 376 | 2,194 | +3.08c |

- 0.80–0.90 与完整 closed 样本的 **+4.33c** 同向，且 5–10 月每个有样本的月份都为正
  （+17.1/+8.7/+1.8/+12.3/+15.3/+15.4c）。活动样本有成交时段选择偏差，不能当无偏
  年化，但跨月方向没有翻转。
- 0.90–0.95 的 hold-to-settlement 在活动样本仍是 +5.02c；这与 realized 口径的
  +1.46c 不矛盾，后者含 CONVERSION 记账折扣。premium 100 继续保留。
- **不要加 48h 期限过滤**：活动样本中 0.90–0.95 的 `48h+` 合计 −0.57c，但由 7 月
  69 笔/444 股（−2.70c）驱动；8/9/10 月分别为 +9.25/+8.51/+8.67c。0.80–0.90 的
  `48h+` 仍是 +2.84c。期限效应不稳定，属于监控项，不是规则。
- **目标的规模证据只在小单上**：同一批 0.80–0.90 活动成交中，5–10 股 +6.90c
  （3,540 股）、<5 股 +11.98c（259 股），10–20 股 −0.83c（1,583 股，event CI
  跨零且集中在 7 月）。因此目标 +4.33c 不能直接外推到我们的 300 股；300/100
  必须靠本地 FIFO 回放和前向证明，不能把目标的小单 edge 当容量保证。

### 263.2 目标的长期账本仍不是“广泛稳定 alpha”

完整 closed + open 的六个月净额 **+$32,488**，但结构是：

| 组成 | 金额 |
|---|---:|
| 配对条件 closed-only | **+$169,472** |
| 裸 YES | −$39,100 |
| 裸 NO | −$83,578 |
| open 残留 | −$14,306 |
| 合计 | **+$32,488** |

8–10 月剔除每月 top1% 条件后，全部净额约为 **−$5.7K/−$10.2K/−$10.8K**；配对条件
剔除 top1% 后仍为正。目标能六个月为正，是“配对主引擎 + 尾部大赢单 − 裸腿”的净结果；
不能把每条腿都当成稳定正 EV。目标自己接受的 `pair cost > $1` 配对每月基本打平/亏损，
这部分我们继续拒绝。

4 个完整 24h 窗口也再次说明配对不是无风险套利：配对成本中位 0.9735–0.9802，
同窗锁利只有 $38–$238/天；首腿到第二腿中位 4.1–5.2h，15 分钟内完成只有 4%–8%。
目标是长时间持有方向性首腿、走对后补腿，残腿亏损和配对利润来自同一个过程。此前
h8s5/NO-first/size10 在完整结算窗仍为负，不能因为目标账面配对条件 +$169K 就重启
配对主臂。

奖励也不是目标的长期来源：中位 5 股低于 `rewardsMinSize≈20`，活动样本返佣约占
流入 0.43%。我们的 size300/100 奖励估算上限 +$56/天只能作为实盘额外上行，仍不计入
回测和 gate。

### 263.3 长期判定改造

`carry_gate.py` 现在除总 realized/equity/coverage 外，还输出：
- **逐日**：活跃天数、正收益天数、最差/最好日；
- **到期 cohort**：正 cohort 比例、最差/最好 cohort；
- **事件**：正事件比例、最差/最好事件、最大单事件利润占比。

`--long-term-days 30` 还会输出独立于 120h 生存门的 30 天判定：unit≥4.0c、
realized>0、eq_mkt>0、maxDD<25%、coverage≥95%、realized cohorts≥15、
正 cohort 比例≥55%、top-event 利润占比≤25%。当前只到 LT_WAIT。

填充日按实际 `print_ts`，MERGE/SETTLE 按记账日；cohort 按市场 end date 归属，
避免“结算日集中到账”被误读成多个独立好日。`shadow.py` 也会把 slug 冻结进持仓，
防止 universe 轮换后旧事件全部落到 `?`。新增回归在 `test_carry_gate.py`。

当前前向 `h8tier_8090_9095`：约 1h、个位数 fills、约 $300 买入、realized 0、
eq_mkt −$5、WAIT。**样本远不足以判 120h，更不足以判 30 天；继续跑，不上真钱。**
长期结论不变：可复制的是 **NO 0.80–0.90 主带 + 0.90–0.95 小仓的 favorite carry**；
120h 只是生存门，至少 30 天逐日/逐 cohort/逐事件为正，才谈“长期稳定”。

## 264. 执行层复核：深挂没有稳定优势；目标 10-14..19 的配对锁利只有 $1–205/天（2026-10-23 08:xx）

### 264.1 数据

补抓目标地址 10-14→19 六段完整 24h 活动（`data/activity_windows/2026-10-1[4-9]_24h.jsonl`），
并与 `data/tape/books.jsonl`、target closed NO 的最终 `curPrice` 对齐。六日目标行为：

| 日期 | BUY$ | both-leg 条件 | 配对成本中位 | 同窗锁利 |
|---|---:|---:|---:|---:|
| 10-14 | $19,949 | 57.9% | 0.9747 | +$181 |
| 10-15 | $20,619 | 58.6% | 0.9777 | +$205 |
| 10-16 | $20,993 | 62.4% | 0.9774 | +$150 |
| 10-17 | $20,249 | 61.1% | 0.9831 | +$125 |
| 10-18 | $19,566 | 59.9% | 0.9848 | +$85 |
| 10-19 | $18,630 | 59.9% | 0.9829 | +$1 |

六日仍然 **零 SELL、每天 $18.6K–$21K 买入**，同窗 MERGE 占 matched 的 91%–94%；
但锁利从 $205 一路降到 $1。配对引擎在这几天不是利润核心，且我们自己已有
0.80–0.90 的干净 carry，不需要为了这点锁利承担慢配对残腿。

### 264.2 执行分类没有稳定 alpha

六窗 0.80–0.95 的 NO BUY 共 8,674 笔；其中 5,152 笔能对齐到 900s 内的 book，
2,557 笔缺 book，965 笔条件未决。已匹配 26,909 股，按成交价相对成交前 book 分类：

| 分类 | 股数 | 结算 edge |
|---|---:|---:|
| below_bid | 7,298 | **+4.29c** |
| at_bid | 9,568 | **+4.55c** |
| bid_mid | 2,292 | +4.76c |
| mid_ask | 1,403 | −0.51c |
| at_ask | 5,114 | **+4.93c** |
| above_ask | 1,234 | +1.40c |

三日前 10-14..16 的 below_bid +6.96c / at_ask +3.39c 是样本偏差；六日扩大后
below_bid、at_bid、at_ask 都在 +4.3～+4.9c，没有谁稳定占优。用成交后的第一张
book 复核 697 笔 below_bid：只有 **140 笔/662 股**真正仍在 post-bid 下方，
230 笔已在 post-mid 之上，169 笔等于 post-bid，158 笔在 post bid-mid；
真正深单的 edge 只有 **+3.60c**。大多数“深挂”是 sweep 造成的成交前快照假象。

### 264.3 深挂回放的否决

同一 10-14 单窗、tier 300/100、FIFO：

| 配置 | fills | 买入 | 已实现 | maxevent |
|---|---:|---:|---:|---:|
| ladder3, improve1（主） | 233 | $5,628 | **+$435** | $1,054 |
| 单层 improve −10 tick（约 1c 深） | 21 | $463 | +$31 | $121 |
| ladder10（1c 深） | 232 | $5,615 | +$441 | $1,208 |
| ladder20（2c 深） | 237 | $5,639 | +$442 | $1,208 |

- 单层深挂成交量塌到 21 笔；ladder10/20 只多 $6–7，且最大事件库存从 $1,054 升到 $1,208。
  增加 7–17 层订单、执行复杂度和撤单风险，收益在噪声内，**否决**。
- 结论：保留 ladder3 + improve1；不要为了 target 的 below-bid 统计把主报价下移。

### 264.4 成交尺寸没有稳定方向

同一 replay 新增 `--fill-size-report`。10-14/15/16 的 NO-only fill-size edge：
`100+` 股分别为 +15.37/+8.34c，`50–100` 股为 −1.53/−2.90c，`10–20` 股为
+8.09/+7.97/−11.09c。尺寸与 edge 不单调，单窗样本只有 140–146 笔；不能用
“目标 5–10 股小单 edge 高”反推我们的 300 股一定更差或更好。当前没有尺寸过滤，
300/100 继续由 5 窗 FIFO 和前向验证。

### 264.5 结论

执行层没有找到新的可复制 alpha：深挂、追 ask、按成交尺寸筛选都不稳定。
主策略继续 **NO 0.80–0.90=300 / 0.90–0.95=100、ladder3、improve1**；
本次新增 `target_execution_pnl.py` 和 `--fill-size-report` 仅作诊断工具。
下一步仍是 120h/30 天前向，不是继续扫报价深度。

### 264.6 spread 放宽与 requote cycle 的否决

目标成交按成交前 book 的 NO spread 拆：

| NO spread | 股数 | 结算 edge |
|---|---:|---:|
| <1c | 1,559 | +7.01c |
| 1–2c | 5,704 | +2.59c |
| 2–4c | 13,079 | +4.81c |
| 4–6c | 5,187 | +4.23c |
| 6c+ | 1,380 | +0.96c |

看起来 2–4c 比 1–2c 好，但这是目标的成交，不是我们的队列。把 tier 策略的
`--max-no-spread` 从 2c 放到 3c/4c，同一 10-14 窗：

| spread cap | fills | 买入 | 已实现 |
|---|---:|---:|---:|
| **2c（主）** | 233 | $5,628 | **+$435** |
| 3c | 279 | $6,857 | **−$713** |
| 4c | 288 | $7,206 | **−$464** |

多出来的宽价差成交主要是逆向选择，直接否决。目标的历史 spread 分桶不能用来放宽
我们的 maker 价差门。

requote cycle 也用同一 tier 测试：30s/60s 五窗分别 **+$2,113 / +$2,081**；
90s/120s 在首窗只有 **+$164 / +$164**（30s 为 +$435）。60s 没有提高总量，
90/120s 明显变差。保留 **30s**；`pair_shadow_replay.py --cycle` 只作诊断参数。

## 265. lowest-temperature 不是新的卫星策略；目标近期扩张但容量极小（2026-10-23 09:xx）

最近 3h 目标活动出现新变化：712 笔 BUY 中 **103 笔是 lowest-temperature**（14%），
而此前几乎全是 highest。目标在 lowest 的 NO 0.80–0.95 只有 **14 笔/73 股/4 个
condition**，仍是 5–8 股小单；因此先检查它是否能成为我们的第二市场，而不是直接
追目标的新足迹。

同一 tier 的 NO 0.80–0.95 逻辑、lowest family、size50、$3K 上限、去掉
stable3h/spread 过滤（因为 lowest 的盘口更薄，先要拿到成交）：

| 窗口 | fills | 买入 | merge | settle | 合计 | 最大事件亏损 |
|---|---:|---:|---:|---:|---:|---:|
| 10-14→15 | 122 | $866 | +$32 | +$30 | **+$62** | 0 |
| 10-15→16 | 80 | $775 | +$15 | +$13 | +$28（覆盖 40%） | −$2 |
| 10-16→17 | 84 | $985 | +$17 | −$222 | **−$205** | **−$245** |
| 10-17→18 | 54 | $407 | +$10 | −$55 | **−$45** | −$68 |
| 10-18→19 | 76 | $700 | +$22 | +$33 | +$55 | −$5 |

五窗合计约 **−$105**，且 10-15/16 的结算覆盖不足（40%/79%），不是最终可信盈利。
单事件 −$245 就足以吃掉多日小赢；lowest 的走势与 target 的 5 股小单不可直接复制。
结论：**不启动 lowest 卫星臂**，继续只做 highest-temperature；若未来目标连续多日
扩大 lowest 且我们自己的 24h 前向 eq_mkt/真实结算为正，再重新评估。

## 266. 同窗口对比：tier 五窗 +$2,113 vs 目标 10-15..19 +$1,243；历史已超越但前向未证（2026-10-23 09:xx）

目标完整 closed+open 数据按 expiry day 归因（open 用 `realized+current−initial`）：

| expiry | target 净额 | target 成本 |
|---|---:|---:|
| 10-14 | +$477 | $21,396 |
| 10-15 | +$500 | $23,429 |
| 10-16 | +$292 | $20,526 |
| 10-17 | +$193 | $19,891 |
| 10-18 | +$30 | $20,713 |
| 10-19 | +$228 | $18,567 |

10-15..19 五个 expiry day：**+$1,243 / $103.1K 成本**。
我们的 tier 300/100 五个 12:00→12:00 窗口：**+$2,113 / $29.8K 买入**。

| 对齐日 | target | tier |
|---|---:|---:|
| 10-15 | +$500 | +$435 |
| 10-16 | +$292 | +$376 |
| 10-17 | +$193 | +$552 |
| 10-18 | +$30 | +$128 |
| 10-19 | +$228 | +$622 |
| 合计 | **+$1,243** | **+$2,113** |

- 逐日 **4/5 天更好**，总量多 **+$870（+70%）**；tier 只用了目标约 29% 的买入额。
  这说明历史回放层面的“超越”不是靠更大资金，而是单位 edge 更高。
- 但两份账本不是严格同一批仓位：目标是 expiry-day 归因，我们是 12:00→12:00
  成交窗口 + settle cutoff 到 10-23；而且 tier 仍有 FIFO/队列假设。**不能据此
  宣称已超越**，只能作为 120h/30 天前向的对照基准。
- 需要在前向中至少保持：unit ≥4.0c、日 P&L 不为单日事件主导、120h 总量接近
  或超过目标的 $249/天。若前向跌到 3.83c 以下，这个历史优势就只是回放幻觉。

**同预算 size100 也过线：** 日序列 +$109.5/+$330.3/+$432.4/+$52.2/+$492.2，
合计 **+$1,416 / $25.9K 买入**；对目标 +$500/+$292/+$193/+$30/+$228
（+$1,243 / $103.1K 成本），**4/5 天更好、总量多 +$173**，且只用了目标约
25% 的买入额。size300 为 +$1,596，多 +$353。历史回放层面 size100/size300
都超过目标同窗，但队列/归因口径不同，仍不能替代 120h/30 天前向。

## 267. lowest 对称 pair 也不成立；lowest 线关闭（2026-10-23 10:xx）

目标最近 3h 的 lowest 交易有两边小单，因此补测了 target-like 对称 pair（size5、
ladder3、improve1、FIFO/sticky、无 stable/spread、$2K 上限）：

| 窗口 | fills | 买入 | merge | settle | 合计 | 最大事件亏损 |
|---|---:|---:|---:|---:|---:|---:|
| 10-14→15 | 237 | $420 | +$30 | −$25 | **+$5** | −$12 |
| 10-15→16 | 163 | $265 | +$7 | −$49 | **−$42** | −$13 |
| 10-16→17 | 220 | $363 | +$28 | −$1 | **+$27** | −$20 |
| 10-17→18 | 204 | $333 | +$11 | −$27 | **−$16** | −$27 |
| 10-18→19 | 279 | $474 | +$37 | −$19 | **+$18** | −$19 |
| **合计** | | **$1,855** | **+$113** | **−$121** | **−$8** | |

size10 在 10-18→19 为 **−$77**；五窗大部分结算覆盖只有 56%–87%，不是最终盈利。
lowest 的 NO carry 和对称 pair 都没有稳定正收益，且目标在该族的 0.80–0.95 NO
只有 73 股/3h。**正式关闭 lowest 线，继续只做 highest NO carry。**

## 268. 事件级 overround / basket discount 不单调，不作为过滤器（2026-10-23 10:xx）

用目标 10-14..19 的 NO 0.80–0.95 成交，在成交时按同一 city-date 事件的所有桶
最新 book 计算两个结构量（至少 3 个桶有 book，book age≤900s）；只有 3,277 笔能
同时对齐 outcome 与事件 book，样本有缺口：

**事件 YES mid 总和 − 1（overround）**

| overround | 股数 | 结算 edge |
|---|---:|---:|
| < −3c | 13,735 | +3.93c |
| −3..−1c | 540 | −21.60c |
| −1..+1c | 922 | +2.47c |
| +1..+3c | 631 | −2.27c |
| > +3c | 1,161 | +1.29c |

**basket discount = (N−1) − ΣNO_bid**

| discount | 股数 | 结算 edge |
|---|---:|---:|
| <0 | 12,981 | +4.31c |
| 0–2c | 314 | +2.71c |
| 2–5c | 622 | −12.21c |
| 5–10c | 1,662 | −5.24c |
| >10c | 1,409 | +3.01c |

两者都不单调，且中间/极端桶样本小；没有稳定的“事件越便宜，单桶 NO 越赚”关系。
我们已有 individual mid/stable/spread 门，继续不使用事件级 overround 或 basket
discount 作为硬过滤器。此结果也解释了为什么 §252 的完整篮子结构 edge 不能直接
变成单桶报价 alpha。

## 269. YES-first 配对路径五窗全负，正式关闭（2026-10-23 10:xx）

目标 10-14..19 的 paired conditions 账面 +$10.8K，裸 YES −$9.1K；因此补测了
“先买便宜 YES、后来补 NO”的路径（`min_leg 0.10`、`max_leg 0.60`、min YES mid 0.10、
max YES mid 0.70，size5、$2K、ladder3/improve1/FIFO/sticky，不启用 stable/spread）：

| 窗口 | fills | 买入 | merge | settle | 合计 |
|---|---:|---:|---:|---:|---:|
| 10-14→15 | 2,082 | $3,788 | +$110 | −$233 | **−$123** |
| 10-15→16 | 2,775 | $5,280 | +$176 | −$416 | **−$240** |
| 10-16→17 | 2,891 | $5,429 | +$184 | −$344 | **−$161** |
| 10-17→18 | 2,582 | $4,694 | +$182 | −$270 | **−$88** |
| 10-18→19 | 2,652 | $5,124 | +$185 | −$263 | **−$78** |
| **合计** | | **$24,315** | **+$837** | **−$1,526** | **−$690** |

size10 在 10-18→19 更差（−$641）；残 YES 累计约 1,777–2,107 股/窗。MERGE
锁利为正，但裸 YES 结算把利润全部吃回并倒亏。**YES-first 不是目标 paired 利润的
可复制路径；继续只做 NO carry，不重启对称/YES-first 配对臂。**

## 270. 城市黑名单不成立：Busan/Miami 的负 edge 只集中在 7 月（2026-10-23 10:xx）

对 6 个月干净 NO 0.80–0.95 按城市拆，样本 ≥300 股中发现：
- Busan 0.80–0.95：37 条件/2,181 股，settle **−3.91c**；但逐月为
  +12.1/+6.9/**−13.4**/+11.4/+13.0/+10.6c，只有 7 月负。
- Miami：23 条件/739 股，settle −2.08c；也只有 7 月负（−16.84c，12 条 295 股）。
- 其余 47 个城市在 0.80–0.95 的 settle 都非负或接近零；没有“大样本且跨月稳定为负”
  的城市。

因此 **不加城市黑名单**；按城市筛选会把 7 月的天气 regime 当成永久特征。
前向仍用全城市分散 + total/event 风险上限，不用点估计最小的城市做硬过滤。

## 271. 长期容量上界：20× 队列压力仍有正 edge，但安全边际只剩 0.30c（2026-10-23 08:xx）

> **2026-10-23 09:xx 更正（优先于本节数字）**：本节使用 900s 旧 book；改用
> 300s 新鲜度后，10× 为 **+$1,036 / +4.57c**，20× 为 **+$652 / +3.47c**，
> 20× 已跌破 3.83c 长期先验。详见 §279；不要把本节的 +$1,149/+$811 当长期容量。

长期盈利不能只靠 5 天正常队列回放。用同一套主候选配置（highest-only、NO-only、
0.80–0.90 size300、0.90–0.95 size100、stable3h≤3c、NO spread<2c、ladder3、
improve1、sticky、$6.5K），在 10-14→19 五个完整结算窗口把 FIFO 前置深度
乘以 10 和 20，结果如下：

| 队列压力 | 买入 | 股数 | 已实现 | ROI | 单位 edge | 日序列 | 正窗 |
|---|---:|---:|---:|---:|---:|---|---:|
| ×1（主回放） | $29.80K | 36,273 | **+$2,113** | 7.09% | +5.83c | +435/+376/+552/+128/+622 | 5/5 |
| ×10 | $19.67K | 23,484 | **+$1,149** | 5.84% | **+4.89c** | +211/+298/+250/−83/+473 | 4/5 |
| ×20 | $16.30K | 19,631 | **+$811** | 4.98% | **+4.13c** | +134/+209/+183/−125/+410 | 4/5 |

- ×10/×20 的结算覆盖都是 100%；最大库存分别只有 **$4.35K/$3.80K**。
  ×20 的成交股数仍约 3,926 股/天，若长期单位 edge 保持 4.13c，约合 **$162/天**，
  低于目标的 +$249/天；要追平目标需要额外成交量或更高 edge。
- 10-17 在 ×10/×20 下都是负窗（−$83/−$125），正常队列同窗是 +$128。
  说明压力测试不只是等比例缩小利润，它会暴露正常队列掩盖的弱日；5 天 4/5 正
  仍不足以证明 30 天 cohort 稳定性。
- 未参与筛选的 10-13T22→10-14T12（14h）也补测了：×10 **+$84/1,057 股
  (+7.95c)**、×20 **+$74/914 股 (+8.10c)**，结算覆盖 100%。样本很短，
  只能说明队列折扣后没有立刻翻负，不能当作长期证据。
- **20× 不是真实队列测量**：它仍假设我们的订单只排在已有 touch depth 之后，
  没有建模新做市商在报价后到达、撤单延迟、部分成交和更差的逆向选择。
  因此这是容量上界，不是可上实盘的成交保证。
- 决策含义不变：当前 `h8tier_8090_9095` 继续 120h 前向；30 天门仍要求
  unit ≥4.0c、正 cohort ≥55%、top-event 利润≤25%。如果前向在真实结算后
  跌到 3.83c 以下，或 30 天单位 edge 低于 4.0c，就退回 size100/size50 或判死，
  不能再用正常队列的 5.83c 做长期预期。

## 272. ladder 不是收益的必要条件；live 已补齐 ladder 与全层级挂单预算（2026-10-23 09:xx）

`live.py` 原先只下 quote engine 的基础价，不展开 `shadow.py --ladder` 的深层报价；
这会让实盘与五窗回放的主配置不一致。先测 ladder 剂量，再补执行层：

### 272.1 ladder0/1 五窗与样本外

同一 tier 配置（NO 0.80–0.90=300、0.90–0.95=100、stable3≤3c、spread<2c、
improve1、FIFO sticky、$6.5K），只改变 ladder 层数：

| 配置 | 买入 | 股数 | 已实现 | ROI | 单位 edge | 正窗 | maxinv |
|---|---:|---:|---:|---:|---:|---:|---:|
| ladder0 | $25.86K | 31,262 | **+$1,332** | 5.15% | **+4.26c** | 4/5 | $5.59K |
| ladder1 | $28.47K | 34,540 | **+$1,590** | 5.59% | **+4.60c** | 4/5 | $6.01K |
| ladder3（主） | $29.80K | 36,273 | **+$2,113** | 7.09% | **+5.83c** | 5/5 | $6.20K |

未参与筛选的 10-13T22→10-14T12（14h、100% 结算）：
ladder0 **+$131/1,357 股（+9.65c）**、ladder1 **+$151/1,574 股（+9.59c）**。

- ladder3 仍是历史最优，但 ladder0 也已经高于 30 天 4.0c 门槛，说明策略不是
  完全依赖深挂；ladder1 用更少订单保留了 ladder3 约 75% 的净额。
- ladder0/1 的 10-14 窗分别为 −$110/−$28，说明即使去掉深挂，10-14 仍是弱日；
  前向不能用总量掩盖逐日波动。
- 这组是执行机制剂量测试，不是新的参数搜索；主配置继续 ladder3，ladder0/1
  只作为 live 故障或队列变差时的降级路径。

### 272.2 live 执行层修复

- `live.py` 新增 `--ladder N`，展开规则直接复用 `shadow.price_ladder`，保证
  live 与影子盘的价格层级一致。
- 挂单预算改为 `max_exposure - inventory_cost`，并覆盖**所有** ladder 层级的
  名义额；基础报价先保留，深层报价只能用剩余预算，避免只按基础价计算导致
  实盘挂单总额超过库存上限。
- 新增三条回归测试：层级展开/价格下限、基础报价优先与预算封顶、`--ladder`
  同时写入 `live.CFG` 与 `shadow.CFG`。完整测试 **117 passed**。
- `python3 scripts/live.py --show-config ... --ladder 3` 在当前盘口生成
  **48 条 intents、0 条 off-grid/undersized**；仍是只读检查，没有发单。

## 273. 价格子带归因与两个过滤器：0.90–0.95 保留，threshold/1c 不作为主过滤（2026-10-23 09:xx）

### 273.1 价格子带不是单带驱动

同一主配置、同一 10-14→19 五窗、ladder3/FIFO，分别只放开一个价格子带：

| 子带 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxinv |
|---|---:|---:|---:|---:|---:|---:|
| 0.80–0.85, size300 | $10.39K | 12,922 | **+$761** | **+5.89c** | 4/5 | $2.95K |
| 0.85–0.90, size300 | $9.24K | 10,819 | **+$735** | **+6.79c** | 4/5 | $2.89K |
| 0.90–0.95, size100 | $19.59K | 23,838 | **+$901** | **+3.78c** | 5/5 | $5.03K |
| **三带组合（主）** | **$29.80K** | **36,273** | **+$2,113** | **+5.83c** | **5/5** | **$6.20K** |

- 0.85–0.90 的单位 edge 最高，但 10-17 单窗 **−$204**，单事件最差 −$275；
  0.80–0.85 更平稳。两带组合的分散价值是真实的，不能只看最高 edge 单带。
- 0.90–0.95 的 +3.78c 只略低于长期先验 3.83c，且五窗全正；premium 100
  **保留**，不是“负 edge 必须砍掉”的尾部。
- 三带单独合计约 $2,397，高于组合 $2,113；差额来自共享库存、quote 排名和
  资金竞争，不是某带失效。没有证据支持提高总暴露或重排 size。

### 273.2 threshold 桶：目标样本弱，但本地过滤反而略差

目标干净单腿 NO 0.80–0.90 按产品类型拆（closed-only、event bootstrap）：

| 类型 | 条件/股数 | realized edge | settle edge | 备注 |
|---|---:|---:|---:|---|
| exact（单点） | 991 / 50,513 | +4.39c | +8.22c | event CI 正 |
| between（区间） | 224 / 10,427 | +5.27c | +7.13c | event CI 正 |
| or-higher/or-below | 94 / 5,136 | **+1.84c** | **+3.66c** | event CI 跨零，6 月 settle −14c |

直觉上应排除 threshold 桶；新增 opt-in `--exclude-threshold` 后，本地五窗为
**+$2,000 / 35,791 股（+5.59c）**，低于不过滤的 **+$2,113 / 36,273 股（+5.83c）**，
仍是 5/5 正。说明目标账户的 threshold 弱点没有以同样方式出现在我们的 FIFO
成交路径上。**不作为主过滤器**，保留为未来 regime 研究开关。

### 273.3 NO spread <1c：高单位 edge、低容量，只作低资金卫星

目标成交分桶显示 spread <1c 的单位 edge 明显高于 1–2c；把主配置的
`max_no_spread` 从 2c 收紧到 1c，五窗结果：

| 配置 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxinv |
|---|---:|---:|---:|---:|---:|---:|
| spread<2c（主） | $29.80K | 36,273 | +$2,113 | +5.83c | 5/5 | $6.20K |
| spread<1c | **$1.88K** | **2,213** | **+$285** | **+12.88c** | **5/5** | $0.83K |

1c 过滤的单位 edge 是主配置的 2.2 倍，但五窗只有约 **443 股/天**、$57/天，
容量不足以替代主策略；它适合未来作为 $500–$1,000 的低风险卫星臂，
不能用它宣称超越目标。主配置继续 2c。

**本轮决策：** 主配置、premium 100、2c spread、ladder3 全部不变；
threshold 与 1c 过滤只保留为可关闭研究选项。前向 120h 仍是唯一晋级路径。

## 274. 2 桶 NO 篮子的“无风险折价”是陈旧 book 幻觉；全篮子新鲜样本极少（2026-10-23 09:xx）

§252 的全 N 桶结论需要区分“结构存在”和“可成交”。这次按同一城市日期事件
扫描任意两个互斥桶的 NO 组合，目标是找 `ΣNO_ask < 1`（taker）或
`ΣNO_bid < 1`（maker）的无风险折价：

- **15 分钟 book 新鲜度**：65 个唯一 2 桶组合，ask 合计 <$1；按 ask 深度
  （最多 100 股）估算，5 天总利润约 **$95（无费）/ $73（5% taker 费）**，
  中位约 $0.34–0.55/组合。看起来像机会，但容量只有约 1,165 股。
- **2 分钟新鲜度 + 非交叉盘口**：2 桶 ask 组合 **0 个**，maker NO bid 组合也
  **0 个**。之前的高 edge 来自陈旧/不可执行报价，不是真实可成交套利。
- 全 N 桶重查：2 分钟新鲜度只有 **10 个事件时刻**满足所有桶都有新鲜 book，
  但 10/10 的 `ΣNO_bid < N−1`，中位 **+7.6c/股**；15 分钟新鲜度有 8,816 个
  样本，8,761 个为正，中位 +9.8c。结构折价是真的，但要么同时挂满 11 条腿，
  要么不存在 2 桶简化版；当前 recorder/队列无法完成。

**决策：** 不新增 taker 2 桶套利臂，也不把 §252 的全篮子 edge 计入收益。
继续单桶 NO carry；任何篮子回放必须先过“所有腿 book 新鲜、非交叉、深度足够”
三关，不能用 15 分钟旧盘口的价差。

## 275. precip/snow 无成交；tier 的 prewarm 空窗已修复（2026-10-23 09:xx）

### 275.1 precip/snow 不能成为第二条 carry 线

用主策略的保守版本（NO 0.80–0.95、stable3≤3c、spread<2c、size50/25、
$3K、ladder3、FIFO improve1）跑 10-14→19 五窗：

- precip：五窗 0/0/0/0/0 fills；只有 10-15 出现 3 笔/78 股、$39 买入、
  merge $0、settle $0（未结算），不能形成正收益样本。
- snow：五窗全部 0 fills。
- 盘口并非完全不存在（precip 五窗 1.0–1.7 万 books/34 conds，snow 0.6–1.4 万
  books/29 conds），但 NO 0.80–0.95 的 maker 成交路径没有流量。

结论：**正式关闭 precip/snow 卫星线**。目标地址本身几乎不做这两族，且我们的
盘口深度不足以承载；highest-temperature 仍是唯一可验证的 24h 市场。

### 275.2 tier prewarm 空窗与恢复

09:05–09:18 tier 报价数变成 0，而 size100 仍有 56 条。根因不是策略死亡：
`prewarm_mid_hist.json` 于 05:50 生成，tier 于 07:06 启动，stable3h 在
09:06 左右回看 06:06，正好落在 05:50–07:06 的 prewarm 空档。size100 启动更早，
有自己的连续历史，所以不受影响。

处理：运行 `python3 scripts/build_mid_hist.py` 刷新到 09:20，再只重启 tier；
watchdog 用新 prewarm 接管，09:18 已恢复 **56 条报价**。状态文件和 `started`
时间保留，因此 120h 起点仍是 07:06，不重置实验。当前读数：21 fills、买入 $573、
realized +$1.40、eq_mkt −$13.87、maxinv $626；仍 `WAIT`。

**运维含义：** 以后重启带 `--stable-3h` 的臂前，必须先刷新 prewarm；否则会有
约 1h 的报价空窗。`arms_readout` 的 `cap: inv+open_quote_notional` 仍可能提示
shadow 的 ladder 名义额超过 cap，但 shadow 在逐笔成交时有 fill-time cap；
实际库存指标以 `maxinv` 为准，实盘侧已在 §272 加了挂单预算封顶。

## 276. tier 的奖励上限约 $41/天，但不能计入主判据（2026-10-23 09:xx）

prewarm 恢复后，tier 有 52 条 active interval（48 NO + 4 YES 补腿），
`reward_watch.py` 估算奖励上限 **$41.32/天**，分布在 3 个奖励市场：
多伦多 60–61°F $20.46、多伦多 14°C $12.00、吉达 36°C $8.86。
size100 对照约 **$37.35/天**。这是按 `daily_rate × ourQ/(ourQ+可见竞争)`
算出的**上限**，未扣不可见深度、奖励规则变化和真实成交；影子盘不计奖励。

**决策：** 不把 $41/天写进 120h/30 天 gate，也不为奖励去扩大 YES/NO 双边
报价；主策略仍以 realized + 真实 settle 为准。奖励只作为实盘演练的额外上行，
首日必须单独记账验证。

## 277. 目标最近 3h 未切换策略：仍以 highest 为主，lowest 只是小卫星（2026-10-23 09:xx）

`data/activity_windows/2026-10-23_recent_3h.jsonl`（05:40–08:22，914 行）：

- 712 笔 TRADE：highest 609、lowest 103；中位 size **5 股**；全部 BUY，
  无 SELL；MERGE 165、CONVERSION 37。
- NO BUY 0.80–0.90：73 笔/386 股/$324；0.90–0.95：48 笔/274 股/$252；
  0.95+ 只有 9 笔/43 股。target 的高价 NO 仍集中在 0.80–0.95。
- YES BUY 0.1–0.3：103 笔/519 股；0.3–0.6：138 笔/610 股；cheap YES
  (<0.1) 92 笔/629 股——仍是配对/方向腿，不是新的可复制 carry。
- 没有 precip/snow 或新市场族。目标近期结构与我们已研究的 highest NO carry
  一致；lowest 仍是小卫星，不重新开启。

## 278. book-age 修正：900 秒高估历史收益，官方前向改为 300 秒（2026-10-23 09:xx）

主回放原先允许 900 秒内的 book 继续报价。2 桶篮子扫描已证明 900 秒旧盘口会
制造不可成交的假 edge；主策略也必须做同样审计。新增 `--book-age` 后，同一
tier 五窗结果：

| book age | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxinv | 日序列 |
|---:|---:|---:|---:|---:|---:|---:|---|
| 900s（旧） | $29.80K | 36,273 | **+$2,113** | +5.83c | 5/5 | $6.20K | +435/+376/+552/+128/+622 |
| 300s | $29.23K | 35,601 | **+$1,975** | **+5.55c** | 5/5 | $5.88K | +436/+369/+468/+140/+562 |
| 120s（压力） | $21.70K | 26,071 | **+$1,339** | **+5.14c** | 4/5 | $5.01K | −20/+435/+333/+106/+485 |

- 300s 保留旧口径约 93% 的净额，仍高于目标同五窗 +$1,243；120s 只剩 63%，
  且 10-14 翻负。recorder 的 book 周期约 120s，300s 允许 2–3 个采样周期的
  延迟，是更接近 live 的折中，不再使用 900s 作为主口径。
- **官方前向重置**：2026-10-23 **09:30:22** 起，`h8tier_8090_9095`、
  `h8l3f100_8095`、`h8l3f50_8095` 使用 `--book-keep 300` 从空状态重跑；
  旧 900s 状态和日志归档在 `data/archive_pre900/` 与 `logs_*_pre900.txt`。
  新 120h 到期约 **10-28 09:30**；此前 07:06–09:30 的混口径样本不计入官方 gate。
- `live.py` 同步新增 `--book-keep`（默认 300）和 `book_keep` 配置；`--show-config`
  在 300s 下生成 38 条 intents、0 条 off-grid/undersized。实盘命令必须显式带
  `--book-keep 300`，否则会回到旧口径。

## 279. 300s 口径的队列容量：10× 仍过线，20× 跌破长期先验（2026-10-23 09:xx）

同一 tier、同一 10-14→19 五窗、`--book-age 300`，重跑 FIFO 前置深度压力：

| 队列压力 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxinv | 日序列 |
|---|---:|---:|---:|---:|---:|---:|---|
| ×1 | $29.23K | 35,601 | **+$1,975** | **+5.55c** | 5/5 | $5.88K | +436/+369/+468/+140/+562 |
| ×10 | $18.93K | 22,677 | **+$1,036** | **+4.57c** | 4/5 | $4.33K | +208/+294/+206/−96/+424 |
| ×20 | $15.56K | 18,773 | **+$652** | **+3.47c** | 4/5 | $3.77K | +131/+205/+158/−181/+339 |

- 10× 仍比 3.83c 先验高 **0.74c**，但 20× 已经低 **0.36c**；容量边界落在
  10×–20× 之间。旧 900s 的 ×20 +4.13c 是陈旧 book 抬高，不可用于实盘预期。
- ×20 的 10-17 单窗 **−$181**、单事件最差 −$255；压力下弱日更明显。
- **决策：** 前向仍以 300s 正常队列为官方口径；10× 作为容量下限检查，
  20× 不再算“仍有正 edge 的可接受路径”。30 天门仍要求 unit ≥4.0c；
  若真实前向接近 10× 的 4.57c 以下，必须降低 size 或退回 size100/50。

## 280. 长期复制结论：目标靠“小单、广覆盖、NO favorite carry”活下来；我们的长期甜点是 size100（2026-10-23 10:xx）

这一节回答“目标为什么能连续几个月盈利，我们该学哪一部分”，并把
“长期”从口号变成可检验的配置。所有结论只用**完整结算**，不用 mid mark
冒充 realized。

### 280.1 目标 6 个月账本：月月为正，但不是广基稳定

完整 closed 57,892 + open 21,000（到期月归属）：

| 口径 | 金额 / 股数 | 说明 |
|---|---:|---|
| 6 个月净额 | **+$32,488** | 2026-05..10，每月为正 |
| 生命周期毛买入 | $2,204,709 | 净/毛 **1.47%** |
| 配对条件（YES+NO 都交易过） | **+$169,472** | 15,521 个条件 |
| 裸 YES 条件 | **−$39,100** | 15,624 个条件 |
| 裸 NO 条件 | **−$83,578** | 11,226 个条件 |
| open 残留 | **−$14,306** | realized + mark |

- 8–10 月把每月最大 1% 条件剔除后，整体净额分别约 **−$5.7K/−$10.2K/−$10.8K**；
  配对条件剔除 top1% 后仍为正。也就是说，**目标的整体“月月为正”是配对引擎
  加尾部大赢单、再减裸腿失血后的净结果**，不能当成一台每天稳定印钱的机器。
- 配对不是无风险套利：两腿成交中位相隔 **2.6–5.2h**，15 分钟内完成仅 4%–8%；
  `pair cost > $1` 在每个月打平/亏损，`pc <= $1` 才稳定正。
- CONVERSION 是库存再平衡工具，不是独立 alpha；我们没有资金周转压力时，
  不值得为了它增加操作复杂度。

### 280.2 真正跨 6 个月存活的是干净单腿 NO 0.80–0.90

干净样本 = 只有 NO 腿、且同 condition 不在 open 账本里：

| 指标 | NO 0.80–0.90 |
|---|---:|
| 条件 / 股数 | 1,309 / **66,076** |
| 结算 edge | **+7.69c/股** |
| 已实现 edge（event CI） | **+4.33c [3.69, 4.96]** |
| 正月份 | **5/6**（9 月仅 885 股、−6.66c） |
| 剔除 top1% events | **+3.92c** |
| 城市正收益（≥500 股） | **40/42** |
| 单事件成本中位 / p99 / 最大 | **$42 / $223 / $442** |

对比 0.90–0.95：已实现只有 **+1.46c**，0.95+ 为 **−2.71c**。所以长期核心不是
“越接近 1 越安全”，而是 **0.80–0.90 的 favorite-longshot carry**；0.90–0.95
只能小仓，0.95+ 不放宽。

目标长期活下来的另一个关键不是 edge 本身，而是**单事件下注极小**：干净 NO
单事件成本中位 $42、p99 $223、最大 $442。它靠 49 城、上千个 city-date event
分散尾部，而不是重仓某一个温度桶。我们回放的 size300 单事件最大成本约
$1,054（$7.5K 账户的 14%），这是长期回撤的主要来源。

### 280.3 同预算 size 扫描：size200 被夹击，size100 是风险平衡点

> **12:xx 更正：** 本小节的 size 数字包含 ladder 带外成交，已被 §291 的
> ladder-floor 修正版取代；不要再用本节做 120h/30 天判断。

五窗 10-14→19，300s book freshness，完整结算，FIFO improve1，ladder3，
`--ladder-budget`，$7.5K 上限。只改变 size（premium 按比例缩放）：

| size（0.80–0.90 / 0.90–0.95） | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxinv | maxevent |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 20 / 10 | $11.35K | 14,887 | +$596 | **4.00c** | **5/5** | $2.40K | $267 |
| 30 / 15 | $14.61K | 18,855 | +$720 | 3.82c | **5/5** | $3.19K | $348 |
| 50 / 25 | $19.26K | 24,534 | +$947 | **3.86c** | 4/5 | $4.15K | $511 |
| **100 / 50** | $25.92K | 32,341 | **+$1,415** | **4.38c** | **5/5** | $5.38K | **$687** |
| 200 / 100 | $29.27K | 35,910 | +$1,330 | 3.70c | 3/5 | $6.25K | $957 |
| 300 / 100 | $29.55K | 36,310 | **+$1,596** | **4.40c** | 4/5 | $6.08K | $1,054 |

10× FIFO 前置深度压力：

| size | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxinv | maxevent |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 20 / 10 | $5.13K | 6,468 | +$167 | **2.58c** | 4/5 | $1.04K | $117 |
| 30 / 15 | $6.88K | 8,613 | +$250 | **2.90c** | 4/5 | $1.44K | $176 |
| 100 / 50 | $13.05K | 15,956 | +$623 | **3.90c** | 3/5 | $2.69K | $388 |
| 200 / 100 | $16.89K | 20,301 | +$730 | 3.60c | 4/5 | $3.50K | $703 |
| 300 / 100 | $18.93K | 22,677 | **+$1,036** | **4.57c** | 4/5 | $4.33K | — |

读法：

- **size100 正常队列 5/5 正、4.38c，单事件成本只有 size300 的 65%**，是长期
  风险平衡点；10× 队列 3.90c，刚过 3.83c 先验，但低于 4.0c 长期门，必须靠
  120h 真实前向确认。
- **size300 是容量上限对照**：正常 4.40c、10× 4.57c，容量更好，但单事件尾部
  更大，maxDD 风险更高。不能用正常队列的 4.40c 直接当长期预期。
- **size200 被两侧夹击**（正常 3.70c、10× 3.60c、3/5 正），不进入官方臂。
- **size20/30 正常队列看似最接近目标的“小单/低尾部”**（5/5 正、4.00c/3.82c、
  maxevent $267/$348），但 10× 队列分别塌到 **2.58c/2.90c**；小单的 edge 对
  队列位置更敏感，不能作为长期主配置。只保留为研究对照。
- **size50 是保守下限**：正常 3.86c、4/5 正，10× 低于 4.0c；只在 size100 前向
  失败时作为降档，不作为主候选。

**容量 sanity check（不是成交概率证明，但能排除明显过量）：** 目标所有 closed
NO 0.80–0.95 腿（含配对腿）共 823,149 股、156 个到期日，日股数中位 **6,268**、
p90 **10,413**、最大 **12,891**；8–10 月中位 **8,075**、p90 **11,583**。
我们五窗日均买入股数：size50 4,907、size100 **6,468**、size300 **7,262**。
size100 基本等于目标全历史中位，size300 约为 8–10 月中位 90%，没有超出目标
自身在该价格带的成交足迹。真正的未知仍是 queue/fill probability，而不是“量级
明显大于目标”。

### 280.3b ladder3 vs ladder5：深档不是免费 edge

同一 300s book、$7.5K、全层预算、五窗：

| size | ladder | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 3 | $25.92K | 32,341 | +$1,415 | **4.38c** | 5/5 | $687 |
| 100 | 5 | $25.80K | 32,296 | +$1,353 | 4.19c | 5/5 | $798 |
| 300 | 3 | $29.55K | 36,310 | +$1,596 | **4.40c** | 4/5 | $1,054 |
| 300 | 5 | $29.16K | 36,105 | +$1,261 | 3.49c | 4/5 | $791 |

ladder5 没有提高单位 edge，反而在 size300 上明显变差；更深挂单带来更多逆向
选择/弱成交，不是“目标深档 +5.1c”的可复制版本。ladder3 保留。

### 280.3c 城市白名单：目标的历史城市 edge 不能迁移

目标 clean NO 0.80–0.90 按 5–7 月/8–10 月拆城市，早期与后期 edge 的
Pearson 相关只有 **0.34**；用早期 top5（london/munich/hong-kong/warsaw/
amsterdam）在目标后期是 5.34c，而全部城市 4.28c，看起来有弱持续性。

把同一 top5 白名单直接用到我们的 10-14→19 五窗（size100、300s、ladder3、
全层预算）：买入 $3.66K、4,792 股、**+$30（0.63c）**，日序列
+16.6/+64.8/+44.8/**−191.3**/+95.1；全城市基线是 **4.38c**。
容量和稳定性都塌，说明目标城市的 edge 来自它的成交选择/队列，不是可迁移的
城市 alpha。**不做城市过滤**，与旧城市黑名单结论一致。

### 280.4 单事件成本上限被否决

直觉上应限制单事件风险，但五窗结果相反：

| 配置 | 正常队列 | 10× FIFO | maxevent | 结论 |
|---|---:|---:|---:|---|
| size300 + cap $500 | +$1,076 / 3.12c | — | $498 | 跌破先验，否决 |
| size300 + cap $750 | +$1,483 / 4.17c | **+$683 / 3.33c** | $749 | 10× 跌破先验，否决 |
| size300 无 cap | +$1,596 / 4.40c | +$1,036 / 4.57c | $1,054 | 保留 |

上限并没有显著降低最差 event 的 realized 亏损（它主要砍掉好事件的成交），
却明显损失容量。长期风险控制应通过**降低 size + 广覆盖**实现，而不是在
事件层面硬切成交。

### 280.5 历史长期回测的硬边界

10-20 之后的市场在 CLOB 仍显示 `closed=false / active=true`；10-20/21/22
五窗的结算覆盖只有 26%/18%/0%。这些窗口的 mark 不是 realized，**不能用于
长期结论**。因此：

- 历史最终判定只用 **10-14→19 五窗**；
- “长期”必须由目标 6 个月先验 + 我们的 **120h 生存门 + 30 天长期门**共同证明；
- 30 天通过前，$8K 仍然是 **NO-GO**。

### 280.6 当前配置决定

- 官方三臂统一 `$7.5K + ladder3 + --ladder-budget + book-age 300s + cycle 30s`；
- 官方 120h 起点 **2026-10-23 10:12:07**（到期 10-28 10:12:07），
  30 天观察期到 **2026-11-22 10:12:07**；旧 09:30 样本已归档到
  `data/archive_pre_lbud/` 与 `logs_*_pre_lbud.txt`；
- `h8tier_8090_9095`（300/100）是容量上限对照；
- `h8l3f100_8095`（100/50）是长期风险平衡候选；
- `h8l3f50_8095`（50/25）是保守下限对照；
- `h8l3f20_8095`（20/10）是防守观察臂，六窗 6/6 正、3.61c、maxevent $267，
  但 10× 只有 2.18c；于 **10-23 10:48:57** 单独启动，120h 到期 10-28 10:48:57，
  不混入三主臂的 10:12:07 官方窗口；
- size200 不进入官方臂；事件 cap 不进入官方配置；
- 120h 看 unit/正日/真实 settle/maxDD；30 天看 unit ≥4.0c、正 cohort ≥55%、
  top-event ≤25%。当前仍 **WAIT / NO-GO**。

### 280.7 30 天尾部：五天全正不能证明长期

复现：`python3 scripts/target_longterm_risk.py`（干净 NO 0.80–0.90，125 天、
1,066 个 event，默认 6,500 股/天、5,000 次 bootstrap）。

把目标 125 个有干净 NO 0.80–0.90 成交的到期日按 30 天滚动：

| 指标 | 数值 |
|---|---:|
| 30 天滚动 edge 中位 | **+3.78c/股** |
| p05 | **+0.02c/股** |
| 最差 30 天 | **−0.25c/股** |

按我们 size100 的约 6,500 股/天做日 edge bootstrap（5000 次）：

- 30 天利润中位 **+$8.9K**，p05 **+$3.8K**，p01 **+$1.1K**，负收益概率约 0.5%；
- 30 天最大回撤 p05 约 **−$3.5K**，极端尾部约 **−$8.4K**。后者在 $7.5K
  现金约束下会被截断（亏损后可用现金减少，不能继续按原规模买），但它说明
  **30 天级别的 30%–50% 回撤并非不可能**。

因此 120h 的五天全正只能当生存门，不能当长期结论。30 天门必须同时看
unit、正 cohort 比例、top-event 集中度和 maxDD<25% cap；若 maxDD 触线，
即使总 PnL 为正也不晋级，先降 size 或停机复盘。

## 281. 目标最近 3h 刷新：仍是 highest 主、lowest 小卫星，不是纯 NO carry（2026-10-23 10:30）

`data/activity_windows/2026-10-23_recent_1030.jsonl`（02:10–02:30 UTC，
1,460 行）：

- **1,182 笔 TRADE，全部 BUY、0 SELL**；highest 1,046 / lowest 136；
  中位 size **5 股**、p90 8、最大 43.3。
- NO 0.80–0.85：69 笔/342 股；0.85–0.90：51 笔/265 股；0.90–0.95：81 笔/457 股；
  0.95–1.00：78 笔/491 股；NO <0.80：325 笔/1,523 股。
- YES 0.00–0.10：138 笔/1,017 股；YES 0.10–0.30：208 笔/951 股；
  YES 0.30–0.60：219 笔/1,029 股。
- MERGE 234 笔/$1,916；CONVERSION 44 笔/$445；REDEEM/返佣 0。

目标仍然同时做 **cheap YES、低 NO、NO 0.95+ 和配对/转换**；这些正是我们长期
回放里负 EV 或不可复制的一半。它没有出现 precip/snow 或新市场族，也没有改变
“highest 主、lowest 小卫星”的结构。**继续只做 highest NO 0.80–0.90，
不因为目标最近仍在买 0.95+ 就放宽我们的上限。**

实时容量对照：目标最近 3h 的 NO 0.80–0.95 成交为 **1,064 股**（约 355 股/小时）；
我们五窗 size100 日均 6,468 股，折合约 **808 股/3h**；size300 约 **908 股/3h**，
分别是目标最近 3h 足迹的 **76%/85%**。当前 size 档位没有超过目标近期的
价格带成交量，容量风险主要仍是 queue/fill probability，而不是“量级明显过大”。

## 282. 第六个完整结算窗推翻了五窗的乐观 edge：10-19→20 是负日（2026-10-23 11:xx）

10-20 之后的市场大多仍未结算，但 **10-20 到期**的市场已经 100% 结算。用
`--max-end 2026-10-20T23:59:59Z` 只回放这些市场，得到第六个完整结算窗
10-19→20（不再混入 10-21 未结算仓位）。覆盖率 **100%**，不是 mark。

| size | 五窗合计 | 第六窗 | 六窗合计 | 六窗股数 | 六窗 edge | 正窗 |
|---:|---:|---:|---:|---:|---:|---:|
| 5 / 5 | +$256 | +$23 | +$282 | 8,307 | **3.40c** | **6/6** |
| 20 / 10 | +$596 | **+$26** | +$622 | 17,212 | **3.61c** | **6/6** |
| 50 / 25 | +$947 | −$14 | +$933 | 28,443 | 3.28c | 4/6 |
| 100 / 50 | +$1,416 | **−$61** | +$1,356 | 37,389 | **3.63c** | 5/6 |
| 300 / 100 | +$1,596 | **−$58** | +$1,538 | 41,851 | **3.67c** | 5/6 |

目标同一 expiry day 10-20 是 **+$366 / $23.8K 成本**；我们 size100/size300
同窗分别 **−$61 / −$58**。五窗的 4.38/4.40c 是偏有利样本；加入第六个真实结算日
后，size100/300 都跌到 **3.6c 左右，低于 3.83c 长期先验**。

### 282.1 坏日解剖：Panama City 28°C 的输腿权重过大

size100 第六窗最差事件是
`highest-temperature-in-panama-city-on-october-20-2026`，**−$305.8**：

- 28°C 桶累计买入 375.8 股（约 $326），结算 NO 输；
- 27°C 桶只买到 70 股（约 $66），结算 NO 赢；
- 同一事件里输的桶权重约为赢的桶 5 倍，事件净亏。

这不是“Panama 城市长期坏”（目标 6 个月 Panama 仍 +1.21c、4/5 月正），而是
**单条件累计成交没有被限制**。但两种事后修复都不划算：

- `--max-condition-exposure 200`：六窗 +$1,187 / 34,728 股 / **3.42c**，6/6 正；
- `--max-condition-exposure 300`：六窗 +$1,227 / 36,535 股 / **3.36c**，5/6 正；
- `--complete-naked`（主动买 YES 补腿）：size100 **0.41c**、size300 **0.57c**，
  多日转负。主动补腿再次被否决。
- `--hedge-yes`（持 NO 时把 YES bid 压到 `1-NO_avg-1c`，被动等卖家）：
  六窗 size100 **3.53c**（基线 3.63c），10× **2.85c**（基线 2.70c）；
  只增加少量 YES 成交，没有提高正常队列单位 edge，也救不了第六窗。
  目标的配对利润不能靠简单被动补腿复制。

条件上限确实把最差事件压小（maxevent $533/$623），但砍掉的好事件更多，单位
edge 低于无上限的 3.63c。**不把条件上限或主动补腿加入官方配置。**

### 282.2 对当前计划的含义

- 历史完整结算样本从“五窗”修正为 **六窗**；五窗的 4.38/4.40c 不再作为长期
  预期，只作为有利样本敏感性。
- 当前三臂仍是 size300/100/50，但历史六窗都低于 **3.83c**；120h 生存门现在
  是真正的“必须证明能恢复”，不是形式检查。
- 30 天门仍要求 **unit ≥4.0c**；如果 120h 只有 3.6–3.7c，直接降档/停止，
  不用“五窗曾 4.4c”辩护。
- 目标 10-20 仍赚钱，说明它的配对/多桶分散在坏日有优势；但我们用
  `complete_naked` 机械补腿无法复制，不能把“目标赚钱”误当成“补腿可行”。
- 六窗 `--exclude-threshold` 与基线**完全相同**（size100 +$1,356/37,389、
  size300 +$1,538/41,851），说明当前成交里没有 threshold 桶或引擎未选它们；
  threshold 不是第六窗亏损来源，继续不启用该过滤。
- 10-21 cohort 在 10:53 只有约 16% 结算；等 100% 后用
  `--max-end 2026-10-21T23:59:59Z` 补 10-20→21 第七窗。**不得在未结算时用 mark
  提前加窗**。

### 282.3 六窗 10× FIFO：容量压力下 edge 进一步塌陷

| size | 六窗正常 | 六窗 10× | 正窗（10×） | maxevent（10×） |
|---:|---:|---:|---:|---:|
| 5 | 3.40c | 2.22c | 5/6 | $48 |
| 20 | 3.61c | 2.18c | 5/6 | $121 |
| 50 | 3.28c | 2.57c | 5/6 | $254 |
| 100 | 3.63c | **2.70c** | 3/6 | $388 |
| 300 | 3.67c | **2.10c** | 4/6 | $1,054 |

10× 下第六窗 size100 **−$120**、size300 **−$233**；没有任何 size 能守住
3.83c。正常队列六窗也只有 3.3–3.7c，容量压力下 2.1–2.7c。含义：

- **size5 也没有复制目标的 +4.33c**：六窗 3.40c、10× 2.22c，绝对收益仅约
  $47/天。目标的中位 5 股不是 edge 来源；我们的小单仍受选桶和队列限制。

- 如果真实成交接近 10× FIFO（我们的报价在深队列里），当前 size 档位不成立；
- 如果真实成交接近正常 FIFO，六窗仍低于 3.83c，120h 必须恢复到 ≥3.83c 才谈
  30 天；
- **不能再把五窗 4.4c 当历史优势**；当前是“弱正 edge + 明显的队列/尾部风险”。

## 283. join touch 反转：正常 4.04c、10× 8.25c，比 improve1 更耐队列（2026-10-23 11:xx）

同一六窗、300s book、ladder3、全层预算、$7.5K，只把 `--improve 1` 改成
`--improve 0`（join touch）：

| size | 队列 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxinv | maxevent |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 1× | $25.26K | 30,936 | +$1,249 | **4.04c** | 5/6 | $4.91K | $687 |
| 100 | 10× | $6.16K | 7,090 | +$585 | **8.25c** | 5/6 | $1.28K | $375 |
| 300 | 1× | $28.83K | 34,863 | +$1,256 | 3.60c | 5/6 | $5.60K | $1,054 |
| 300 | 10× | $9.60K | 10,984 | +$950 | **8.64c** | 5/6 | $2.02K | $1,054 |

对照 improve1 六窗：size100 正常 3.63c、10× 2.70c；size300 正常 3.67c、
10× 2.10c。join 的**单位 edge 在两个队列口径都更高**，尤其 10× 下从 2–3c
升到 8c；代价是成交量大幅下降（10× size100 仅 7,090 股/6 天）。

解释：join 在 touch 排队，10× 深度下只有较大的 sweep 才能穿到我们；这些成交
价格更低、选择性更强，所以单位 edge 高，但不能把 8c 外推成大容量收益。
它的正常队列绝对额与 improve1 接近（$208 vs $226/天，size100），10× 下反而更高
（size300 $158 vs $86/天）。**join 是“低容量、高单价、耐队列”的候选，不是更高
频的替代。**

已新增前向臂 `shadow_h8l3j100_8095`（size100、improve0、$7.5K、ladder3、
全层预算、300s、cycle30），于 **10-23 10:59:44** 单独启动；120h 到期
**11-03 10:59:44**。它不混入三主臂的 10:12:07 官方窗口，但若前向 fills/edge
成立，可能是比 improve1 更适合真实深队列的长期主策略。

## 284. 配对利润归因：约 52% 是残腿方向性，95.6% 来自 YES 赢的条件（2026-10-23 11:xx）

此前把目标的“双边条件 +$169K”当作配对引擎，但条件里两腿股数可以差很多，且两腿
建仓可能相隔数小时。新增 `scripts/target_pair_attribution.py` 把完整 closed+open
账本拆成 `pair lock = matched shares × (1 − YES VWAP − NO VWAP)` 与 `residual`：

| 口径 | 条件数 | P&L | pair lock | residual |
|---|---:|---:|---:|---:|
| 全部双边条件 | 22,946 | **+$162,186** | **+$77,872** | **+$84,314** |
| 已解析 | 22,248 | +$159,638 | +$76,800 | +$82,837 |
| YES 赢 | 4,454 | **+$152,672** | +$42,865 | +$109,806 |
| NO 赢 | 17,794 | +$6,966 | +$33,935 | −$26,969 |

- 只有约一半是锁定价差；**约 52% 是残腿方向性收益**，且 **95.6% 的配对 P&L 来自
  YES 赢的条件**。这不是“无风险 merge”，而是“配对锁价 + 便宜 YES 长尾”的组合。
- 按 YES 入场价带：0.05–0.10 有 10,125 个条件，均价 0.084、胜率 7.2%
  （edge **−1.2c**），扣锁价后 residual **−$21.7K**；0.10–0.20/0.20–0.30/
  0.30–0.50/0.50–0.70 的胜率分别比价格高 **+6.1/+15.1/+16.1/+17.1c**，合计
  P&L 约 **+$159K**。目标在中价 YES 上确实有选桶/模型 edge，不能仅靠被动挂单复制。
- 开放仓位的尾部成本：YES 20,567 个、成本 $156.5K、现值 $5.0K、已实现 +$141.0K、
  净 **−$10.5K**；NO 433 个、净 −$3.8K。目标 +$32.5K 是扣除这笔 mark 后的净额，
  不是已落袋的 +$46.8K。

**决策含义：** 不重启配对主臂，不把目标配对 P&L 当无风险套利；可独立复制的仍是
NO 0.80–0.90 carry（0.90–0.95 小仓、0.95+ 不做）。目标的中价 YES 选桶能力需要
单独的模型/前向证据，不能用历史 top winners 反推。当前 120h/30 天前向未完成，
仍 **NO-GO**。

## 285. 跟随目标信号不可行：同价延迟挂单接到的是毒性流（2026-10-23 11:xx）

用目标 10-14..19 的 44,661 笔 highest-temperature BUY 信号做跟随实验：目标买入后
延迟 30–300 秒，在**同一价格**挂被动买单，忽略队列位置（这是成交上界），看后续
SELL print 是否打到我们的 bid，并持有到结算。复现：
`python3 scripts/target_copy_signal.py`。

延迟 30s、30min 窗口、copy size 5：

| 目标信号带 | 信号数 | 目标持有 edge | 复制成交股数 | 复制 edge |
|---|---:|---:|---:|---:|
| NO 0.80–0.90 | 5,253 | **+4.53c** | 1,243 | **−11.49c** |
| NO 0.90–0.95 | 3,103 | +2.57c | 484 | −6.54c |
| YES 0.10–0.20 | 3,035 | −3.81c | 1,641 | −6.73c |
| YES 0.30–0.50 | 5,680 | +2.62c | 4,233 | −3.36c |
| YES 0.50–0.70 | 1,452 | +2.28c | 1,233 | −6.83c |

把延迟扩到 60/300s、窗口扩到 2h/6h，NO 0.80–0.90 的复制 edge 仍在 −4 到 −12c；
copy size 100 更差（−8 到 −17c）。**目标买入之后的同价成交是逆向选择，不是可复制
信号。** 它的 edge 来自自己在正确时间排在队列前面、以及对成交/残腿的管理，不是
“它买了什么”这一信息的滞后跟随。跟随目标路径关闭，不再做 copy-trade 前向。

## 286. join touch + 小单：严格 0.80–0.95 下 size100 4.07c、size20 3.93c（2026-10-23 12:xx 修正）

同一 10-14→19 六窗、300s book、ladder3、全层预算、$7.5K、sticky FIFO、NO-only，
只改变 size 并把 improve1 改成 join touch（`--improve 0`）：

| size（0.80–0.90 / 0.90–0.95） | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---:|---:|---:|---:|---:|---:|---:|
| 5 / 5 | $3.12K | 4,138 | +$156 | 3.77c | 5/6 | $97 |
| 10 / 5 | $4.03K | 5,417 | +$207 | 3.82c | 5/6 | $132 |
| **20 / 10** | **$7.01K** | **9,220** | **+$362** | **3.93c** | **5/6** | **$250** |
| 50 / 25 | $12.76K | 16,110 | +$590 | 3.66c | 4/6 | $463 |
| **100 / 50** | **$18.31K** | **22,524** | **+$916** | **4.07c** | 4/6 | **$687** |

10× FIFO 前置深度：

| size | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---:|---:|---:|---:|---:|---:|---:|
| 20 / 10 | $1.36K | 1,583 | +$104 | **6.58c** | 4/6 | $109 |
| 100 / 50 | $4.57K | 5,252 | +$414 | **7.89c** | 4/6 | $375 |

- **size100 join 的单位 edge 4.07c 略高于目标 clean NO 的 +3.98c**，正常队列
  +$916/6d（约 $153/天）；10× 队列 7.89c，但容量只剩约 875 股/天。
- size20 join 的单位 edge 3.93c 略低于目标，但 maxevent 只有 $250、正常队列
  +$362/6d（约 $60/天）；它是低风险候选，不是单位 edge 冠军。
- size50 被两侧夹击（3.66c、4/6 正），不作为主候选。
- join 的优势不是“更高频”，而是**排在 touch 而不是多付 1 tick**；在深队列下
只有更大的 sweep 能穿到我们，成交价格更低、选择性更强，所以单位 edge 上升、
容量下降。不能把 10× 的 6.58c/7.89c 当作大容量收益。

> 数据修正：此前 4.49c/4.21c 的样本包含 ladder 向下挂到 0.77–0.79 的带外成交；
> `min_leg_price` 现在同时约束基础报价和 ladder。严格 0.80–0.95 的结果如上。
> 旧前向数据已归档到 `data/archive_pre_floor/`；新前向从 **12:44:13** 重新起算。

## 288. 目标最新完整账本：clean NO 0.80–0.90 修正为 +3.98c，结构不变（2026-10-23 12:xx）

12:xx 用稳定排序重抓 57,928 closed + 20,997 open（closed 7 页重试后 0 failed；
open 是 ASC∪DESC 并集，若总数超过 API 两侧 10,500 上限，中间可能有极窄缺口，
所以 open mark 是 best-effort 下界），
最新总账 **+$32,664**；paired 22,933 个、PnL +$162,261、pair lock +$77,757、
residual +$84,504；YES 赢 +$152,514、NO 赢 +$6,756；open YES 尾仓净 −$9,752。
结构与此前 05:4x 快照一致。

干净单腿 NO 的最新口径：

| 价格带 | 条件 | 股数 | settle | realized | 正月份 | ex-top1% | 城市正 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.80–0.90 | 1,317 | 66,553 | **+7.62c** | **+3.98c** | 5/6 | +3.57c | 37/42 |
| 0.90–0.95 | 907 | 42,984 | +6.16c | **+0.92c** | — | — | — |
| 0.80–0.95 | 2,224 | 109,538 | +7.05c | **+2.78c** | 5/6 | +2.42c | 42/49 |

因此此前广泛引用的 **+4.33c / +7.69c 应停用**，当前长期先验用 **+3.98c / +7.62c**。
size20 join 的 4.49c 仍高于该先验，size100 join 的 4.21c 也高于 0.80–0.95 的
2.78c；但 120h/30 天前向未完成，仍 **NO-GO**。

## 287. hybrid 与数量分层都没有超过简单 join：执行复杂度不带来 edge（2026-10-23 12:xx）

> **12:xx 更正：** 本节的 tiered/hybrid 回放早于 ladder-floor 修复，数字仅作
> 方向性历史记录；最终执行结论以 §291 为准。

**hybrid（top two levels half join / half improve1）**：同一 10-19→20 第六窗、
size100、300s、ladder3、全层预算、FIFO/sticky，baseline join 为 −$82，
hybrid 为 −$130；成交更少、结算更差。hybrid 不进入主配置。

**数量分层 ladder**（`--tier-base-size` / `--tier-extra-size`，研究选项）：

| 配置 | 正常队列 | 10× FIFO | maxevent |
|---|---:|---:|---:|
| touch20 / deep100 | +$837 / 20,906 股 / **4.01c** | +$323 / 3,525 股 / 9.17c | $558 |
| touch100 / deep20 | +$786 / 22,749 股 / 3.46c | — | $533 |
| 简单 size20 join | +$428 / 9,541 股 / **4.49c** | +$112 / 1,623 股 / 6.93c | $267 |
| 简单 size100 join | +$958 / 22,728 股 / 4.21c | +$435 / 5,352 股 / 8.13c | $687 |

touch20/deep100 的绝对额高于 size20，但单位 edge 低于 size20，也低于 size100；
touch100/deep20 更差。**没有证据支持为分层数量增加执行复杂度**。保留
`--tier-base-size` / `--tier-extra-size` 仅作为回放研究开关，不进 live。

本轮执行层结论：简单 join + size20（单位 edge/风险）或 join + size100（绝对额）
仍是两个主候选；hybrid、数量分层、深挂、跟随目标均已否决。等 120h/30 天前向。

## 289. size20 join 的 stable3h 与 NO spread 是核心，不是可选过滤器（2026-10-23 12:xx）

同一六窗、size20 join、300s、ladder3、sticky FIFO，只改变两个入场过滤：

| 配置 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| 两者都开（主） | $7.01K | 9,220 | +$362 | **3.93c** | 5/6 | $250 |
| 只 stable3h≤3c | $26.84K | 41,130 | +$1,077 | 2.62c | 5/6 | $485 |
| 只 NO spread<2c | $15.36K | 21,370 | **−$122** | **−0.57c** | 2/6 | $346 |
| 两者都关 | $63.27K | 104,297 | +$566 | **0.54c** | 6/6 | $684 |

- 去掉 spread 门会把大量宽价差、毒性成交放进来，单靠 stable3h 只有 2.62c；
- 去掉 stable3h 后 spread 门单独为负，说明“价格稳定”和“窄价差”是互补条件；
- 两者同时开启才把单位 edge 提到 3.93c，同时把 maxevent 压到 $250。
  不要为了增加成交量移除任一过滤；前向臂已按两者同时开启运行。

## 290. stable3h 剂量曲线：3c 是峰值，1c/2c/5c 都更差（2026-10-23 12:xx）

同一六窗、size20 join、NO spread<2c、300s、ladder3、sticky FIFO，只改变
stable3h 容差：

| stable3h | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---:|---:|---:|---:|---:|---:|---:|
| 1c | $2.84K | 3,771 | +$85 | 2.26c | 5/6 | $83 |
| 2c | $5.26K | 6,841 | +$250 | 3.65c | 5/6 | $127 |
| **3c（主）** | **$7.01K** | **9,220** | **+$362** | **3.93c** | **5/6** | **$250** |
| 5c | $9.90K | 13,195 | +$50 | 0.38c | 3/6 | $302 |

- 1c 把太多正常波动当毒性，砍掉盈利成交；5c 放进太多漂移，10-17/10-18/10-19 转负；
  3c 同时保留容量和单位 edge。
- 这不是继续扫参：stable3h 是目标长期 fill 分布的核心风控，3c 与已有目标证据一致；
  前向臂继续用 3c，不再调。

## 291. ladder 下限修正：improve1 六窗干净基线，size100 join 成为主候选（2026-10-23 12:xx）

`min_leg_price` 原先只约束基础 quote；`ladder3` 会继续向下挂 1–3 tick，导致
0.80 的 NO 实际挂到 0.77–0.79。该漏洞同时影响回放、shadow 前向和 live。已在
`shadow.price_ladder`、`shadow.ladder_order_rows`、`live.intents_from` 和
`pair_shadow_replay.expand_ladder_quotes` 统一修复：基础 quote 在带内时，ladder
不得低于 `min_leg_price`；带外的 cheap pair-completion quote 仍保留。

修复后重跑 improve1 六窗（300s、ladder3、全层预算、$7.5K、sticky FIFO、stable3h、
NO spread<2c）：

| size（0.80–0.90 / 0.90–0.95） | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---:|---:|---:|---:|---:|---:|---:|
| 20 / 10 | $8.83K | 11,907 | +$451 | 3.79c | 5/6 | $260 |
| 50 / 25 | $15.48K | 20,147 | +$677 | 3.36c | 4/6 | $511 |
| 100 / 50 | $21.58K | 27,272 | +$1,033 | 3.79c | 4/6 | $687 |
| 300 / 100 | $27.67K | 34,126 | +$1,484 | **4.35c** | 4/6 | $1,088 |
| 100 / 50, 10× | $10.70K | 13,396 | +$426 | 3.18c | 3/6 | $388 |
| 300 / 100, 10× | $15.72K | 19,162 | +$607 | 3.17c | 3/6 | $1,054 |

结论：
- **size300 improve1 正常队列 4.35c 最高，但 10× 只有 3.17c、maxevent $1,088**；
  它是容量上限对照，不是长期主候选。
- **size100 join 正常 4.07c / 10× 7.89c，maxevent $687**，同时优于 improve1
  size100 的 3.79c/3.18c；成为当前主候选。
- **size20 join 正常 3.93c / 10× 6.58c，maxevent $250**，是低风险候选。
- 旧的 4.49/4.21/3.67/3.63/3.28c 均混入带外成交，**停用**；旧前向数据已归档
  `data/archive_pre_floor/`。

前向窗口已在修正后的代码上重启：**2026-10-23 12:44:13** 起算，120h 到
**10-28 12:44:13**，30 天到 **11-22 12:44:13**。主臂：
`h8l3j100_8095`（100/50 join，主）、`h8l3j20_8095`（20/10 join，低风险）、
`h8tier_8090_9095`（300/100 improve1，容量上限）、`h8l3f100_8095` /
`h8l3f50_8095` / `h8l3f20_8095`（improve1 对照）。当前仍 **NO-GO**。

## 292. 长期持久性审计：目标每月为正，但 8–10 月剔尾后转负；可复制核心仍是 NO 0.80–0.90（2026-10-23 13:xx）

用户要求“不只短期，要看目标怎么长期一直盈利”。本轮新增可复现脚本
`scripts/target_longterm_persistence.py`，把 closed realized、open mark、剔除
top1%/top5% 条件、逐日 cohort、干净单腿 NO、配对 lock/residual 和活动流水放在
同一口径下。完整快照仍为 **57,928 closed + 20,997 open，总净额 +$32,664**。

### 292.1 月度与逐日

| 月份 | closed 已实现 | 剔 top1% | 剔 top5% | closed+open mark |
|---|---:|---:|---:|---:|
| 2026-05 | +2,252 | +1,538 | +557 | +2,252 |
| 2026-06 | +2,355 | +1,855 | +759 | +2,355 |
| 2026-07 | +7,493 | +2,823 | **−5,366** | +7,493 |
| 2026-08 | +5,869 | **−5,626** | **−27,785** | +5,828 |
| 2026-09 | +17,264 | **−2,976** | **−43,317** | +9,999 |
| 2026-10 | +10,956 | **−3,880** | **−28,974** | +4,737 |

- 逐日到期 cohort：closed **162 正 / 19 负**（181 天），中位 **+$145**，
  最差 **−$1,699**，最大回撤 **−$3,877**；closed+open mark 167 正 / 14 负。
- 因此“连续六个月为正”是真的，但**不是广基稳定**：8–10 月去掉每月最大 1%
  条件就转负；7–10 月去掉 top5% 后更负。目标是配对引擎 + 尾部大赢单 − 裸腿
  失血的净结果。

### 292.2 干净单腿 NO：0.90–0.95 只有 4/6 月正

定义不变：closed 中恰好只有 NO 腿，且同 condition 不在 open 账本。

| 价格带 | 条件 | 股数 | realized | edge | 正月份 |
|---|---:|---:|---:|---:|---:|
| **0.80–0.90** | **1,316** | **66,547** | **+$2,648** | **+3.98c** | **5/6** |
| 0.90–0.95 | 909 | 43,031 | +$396 | +0.92c | **4/6** |
| 0.80–0.95 | 2,225 | 109,578 | +$3,044 | +2.78c | 5/6 |
| 0.95–1.00 | 730 | 26,402 | −$766 | −2.90c | 2/6 |

**修正：** 旧文档多次写 0.90–0.95 为 5/6 月正，逐月实际是
May +6.26 / Jun +2.49 / Jul +1.58 / Aug +1.61 / **Sep −1.93 / Oct −0.56c**，
即 **4/6**。0.80–0.90 仍是 5/6（9 月 −14.05c，仅 1,500 股）。
0.80–0.90 的 exact 桶 +4.58c、between +2.55c、threshold +0.61c；但我们的六窗
去掉 threshold 后净额从 +$2,113 降到 +$2,000，不能把目标的产品差异直接当过滤。

### 292.3 配对与执行足迹

- closed+open 双边条件 **+$162,261 = pair lock +$77,757 + residual +$84,504**；
  YES 赢的条件 **+$152,514**，NO 赢仅 **+$6,756**。pair lock 是真的，
  residual 主要是目标的中价 YES 选桶/方向性，不是无风险套利。
- 活动窗口 `pc<=0.99` 的锁价在 <15m / 15–60m / 1–3h / 3–6h / 6–12h / 12–24h
  为 +5.43/+6.40/+5.61/+5.89/+6.02/+6.13c；`pc>1` 为 −6.65c。
  两腿间隔中位 4–5h，15 分钟内仅 4%–8%。
- 18 个完整 24h 活动窗口：中位单笔 **5 股**，7–10 月 buys/天
  **2.6K→10.1K**，买入/天 **$11K→$28K**，MERGE/天 **$0→$20K**，
  CONVERSION/天 **$0.4K→$5.1K**。长期活着靠小单、广覆盖和资本回收，
  不是重仓或单事件。
- 便宜 YES 仍是最大失血点：clean YES 0.00–0.10 约 628K 股、**−8.09c/股**；
  open YES 0.00–0.10 成本 $113K、mark 净 −$52.5K。中价 YES 0.10–0.70
  clean 样本约 +4.2c/股，但 8 月后量骤降，且需要目标自己的选桶能力。

### 292.4 结论

目标长期赚钱的机制是 **NO favorite carry + 严格 pair lock + 中价 YES 选桶 +
尾部大赢单 − 裸腿失血** 的组合。可独立复制的是 **NO 0.80–0.90 carry** 和
**pair cost<=0.99 的纪律**；不能复制的是目标的中价 YES 选桶、队列位置和残腿
方向性收益。我们当前 size20 join（3.93c、5/6、maxevent $250）是长期风险调整
候选；size100 join（4.07c、4/6、maxevent $687）是绝对收益候选。两者都仍需
120h/30 天前向，当前 **NO-GO**。

## 293. 配对锁价门槛与刷新频率：2c/3c min-edge、10/15s cycle 都没有改善（2026-10-23 13:xx）

目标活动样本显示 `pc<=0.99` 的锁价跨间隔稳定为正，于是本轮新增
`pair_shadow_replay.py --min-edge/--pair-cap`，在 10-14→15 单窗（300s、queue、
sticky、size5、YES mid 0.10–0.70、无 NO 带限制）测试更严格的配对门槛：

| min_edge / pair_cap | 买入 | 成交股数 | merge/buy | 配对成本中位 | MERGE | 残腿结算 | 已实现 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1c / 0.99 | $1,272 | 2,448 | 36.4% | 0.970 | +$39 | −$35 | **+$4** |
| 2c / 0.98 | $1,028 | 1,959 | 32.2% | 0.959 | +$35 | −$44 | **−$9** |
| 3c / 0.97 | $842 | 1,631 | 30.3% | 0.940 | +$36 | −$39 | **−$3** |

- 提高锁价门槛确实提高了配对成本质量（0.970→0.959→0.940），但成交量和
  merge/buy 同时下降，残腿结算没有同步改善，净额反而转负。
- 同一单窗把 NO-only size100 join 的 cycle 从 10/15/30/60s 比较：
  **1.57/1.66/1.93/1.99c**；更快刷新没有提高 edge，30–60s 反而更好。
- 结论：配对臂的瓶颈是**残腿质量/成交选择**，不是锁价门槛或刷新频率。
  `--min-edge` / `--pair-cap` 保留为研究开关，不进入 live；配对主臂继续不重启。
- 口径 caveat：这是单窗、无历史天气 gate、FIFO 模型；只能用于否决“更严格门槛
  会救配对臂”的假设，不能外推成六窗或前向结论。

## 294. 【根因】目标长期利润的 NO 腿是成本、YES 腿是利润；容量不是资金、覆盖也不是答案（2026-10-23 16:xx）

这一轮同时做了三组六窗实验，结论比“NO carry +3.98c”更关键：

### 294.1 资金和 quote cap 都不是瓶颈

同一六窗、同一严格配置，只改 `--exposure`：

| 配置 | 买入 | 股数 | 已实现 | edge | 正窗 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|
| size20 / $7.5K | $7,009 | 9,219 | +$362 | 3.93c | 5/6 | $1,228 | $250 |
| size20 / $15K | $7,009 | 9,219 | +$362 | 3.93c | 5/6 | $1,228 | $250 |
| size100 / $7.5K | $18,305 | 22,524 | +$916 | 4.07c | 4/6 | $3,419 | $687 |
| size100 / $15K | $18,305 | 22,524 | +$916 | 4.07c | 4/6 | $3,419 | $687 |

**把暴露上限翻倍，结果一模一样**：最大库存只有 size20 $1.2K、size100 $3.4K，
远低于 $7.5K。另一个六窗窗口的 `quoted_conditions` 只有 112 个，低于
`max_quotes=250`。所以“加钱”“加 quote cap”都不会增加利润；瓶颈是**可成交的
好机会数量**，不是资金或挂单上限。

### 294.2 宽覆盖不是容量，额外条件是有毒的

同一六窗、NO 0.80–0.95、size5、去掉 stable/spread 的宽覆盖 arm：

| 口径 | 买入 | 股数 | 已实现 | edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| 宽覆盖（无 stable/spread） | $27,422 | 45,054 | +$288 | **+0.64c** | 5/6 | $282 |
| 其中：核心条件重叠部分 | — | 23,340 | +$1,035 | **+4.43c** | — | — |
| 其中：核心未覆盖的额外条件 | — | 6,601 | **−$579** | **−8.77c** | — | — |

宽覆盖的正收益全部来自核心已经覆盖的条件；真正新增的 234 个条件/6,601 股是
**−8.77c/股**。放宽 stable/spread 只增加毒性流，不增加可复制容量。核心仓的
“窄”不是缺陷，而是选择器。

### 294.3 目标自己的 NO 腿在同期是亏的，YES 腿才是利润

把目标 10-13→19 六个完整活动窗口里 NO 0.80–0.95 的 BUY 全部对齐到条件账本：
44,488 股 NO 买入、988 个条件。closed 账本按腿拆：

| 腿 | bought shares | realized$ | per bought share |
|---|---:|---:|---:|
| NO | 89,829 | **−$16,239** | **−18.08c** |
| YES | 26,110 | **+$9,790** | **+37.49c** |
| 合计 | — | **−$6,449** | — |

再按条件结构拆同一批活动成交：

| 条件结构 | 条件 | 活动 NO 股数 | closed realized$ | 结论 |
|---|---:|---:|---:|---|
| clean NO（closed 只有 NO、无 open） | 19 | 509 | −$48 | 同期 clean NO 也不赚 |
| paired（closed 有 YES+NO） | 307 | 18,042 | **+$4,400** | 同期利润主要来自 paired |
| YES-only | 24 | 1,013 | +$593 | 选桶尾部 |

**这解释了目标的长期结构**：NO favorite 腿本身不是稳定利润，甚至是成本；
paired 条件里的 YES 腿（以及尾部大赢单）才是把账户拉正的部分。目标 6 个月干净
单腿 NO 0.80–0.90 的 +3.98c 是跨月先验，不代表同一六天也正；同一六天它只有
19 个 clean NO 条件、−5.59c/closed share，paired 条件 +7.18c/closed share。

### 294.4 被动中价 YES 也不能机械复制

目标 paired 条件的 YES 入场带 0.10–0.70 在长样本为正，于是测试不依赖天气模型的
被动 YES 0.10–0.50 carry（size5、ladder3、queue/sticky、六窗）：

| 配置 | 买入 | 股数 | 已实现 | edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| YES 0.10–0.50 + stable3h | $5,814 | 15,175 | **−$505** | **−3.33c** | **1/6** | $53 |
| YES 0.10–0.50 宽覆盖 | $21,128 | 56,398 | **−$1,708** | **−3.03c** | **1/6** | $124 |

被动买中价 YES 明显为负；目标在这段的优势不是“价格带”，而是**选桶/选事件**
（它自己的 YES 腿同期 +37.49c/股）。我们的天气模型 Brier 更差，跟随目标信号
又是 −4 到 −12c，所以目前没有可复制的 YES 选择器。

### 294.5 最终判断

- 目标长期赚钱不是“NO 0.80–0.90 carry”单一策略，而是 **NO 腿 + paired YES 选桶
  + 严格 pair lock + 尾部大赢单** 的组合；NO 腿是成本，YES 腿/配对净额是利润。
- 我们能独立复制的只有窄带 NO carry；它容量有限、对 fill 选择敏感，且不是目标
  主引擎。六窗 +4c 不能证明“已复制目标”，更不能证明长期能超过目标。
- 加资金、加 quote cap、放宽覆盖都无效；被动 YES 也无效。要超过目标，必须补上
  **中价 YES 的选桶/选择能力**，或显著改善队列位置/真实 fill 率；这两项目前都没有。
- 当前前向 120h/30 天仍是唯一能判断“窄带 NO carry 是否真实”的实验；判断前继续
  **NO-GO**，不碰真钱。

## 295. 目标同形双边配对引擎六窗仍为负：MERGE 正、残腿吃光（2026-10-23 17:xx）

§294 说明目标的主引擎是 paired 条件，于是本轮用目标同形双边报价再测六窗：
YES 0.10–0.50 与 NO 0.80–0.95 同时挂，`pair_cap=0.99`、`min_edge=1c`、
`min_leg=0.10`、`max_leg=0.95`、`min_yes_mid=0.10`、`max_yes_mid=0.70`、
size 5/20、ladder3、queue+sticky、300s book、$7.5K、六窗。

| size | 买入 | 股数 | 已实现 | edge | 正窗 | MERGE$ | 残腿结算$ | 残腿股数 | maxevent |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 | $20,241 | 39,278 | **−$235** | **−0.60c** | **1/6** | +$915 | **−$1,150** | 11,468 | $166 |
| 20 | $72,387 | 140,021 | **−$625** | **−0.45c** | 3/6 | +$3,347 | **−$3,972** | 52,953 | $764 |

- MERGE 层再次为正（size20 +$3,347），说明“锁价”本身存在；但未配对残腿的
  结算亏损更大，把净额拉负。
- 目标同期 paired 条件约 +$4.4K，但它的两腿成交/选择/队列与我们的 FIFO
  模型不同；我们即使挂出 target-like 双边价，也拿不到同样的配对完成质量。
- 这与 §253.5 的 h8s5 结论同向，但现在排除了“价格带/下限设置不对”的解释：
  使用 0.80–0.95 NO + 0.10–0.50 YES 仍然为负。**配对主臂继续不重启。**
- 当前可执行路径只剩窄带 NO carry 的前向验证；它不是目标主引擎，不能因为它
  六窗为正就宣称复制/超越目标。120h/30 天前仍 **NO-GO**。

## 296. 研究平台期：队列缩放无效、模型融合最优是纯市场；剩余只有前向与模型重建（2026-10-23 17:xx）

### 296.1 FIFO 深度不是当前回放的瓶颈

> **2026-10-26 correction — this subsection is invalid for <1x multipliers.**
> `pair_shadow_replay.simulate()` used `max(1.0, queue_mult)`, so runs at
> `queue_mult=0.5/0.25` silently ran at 1.0. The three-way equality below is
> therefore a code artifact, not evidence that FIFO depth is irrelevant. The
> clamp is fixed; the 1x/2x/5x/10x runs (>=1) are unaffected, but the
> sub-1x experiment must be rerun before citing it.

同一六窗、同一严格 NO 0.80–0.95 配置，只改 `queue_mult`（越小代表越多
前方挂单被撤/不与我们竞争）：

| size | queue_mult | 买入 | 股数 | 已实现 | edge | 正窗 | fills | maxevent |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 20 | 1.0 / 0.5 / 0.25 | $7,009 | 9,219 | +$362 | 3.93c | 5/6 | 937 | $250 |
| 100 | 1.0 / 0.5 / 0.25 | $18,305 | 22,524 | +$916 | 4.07c | 4/6 | 942 | $687 |

**三档结果逐字节相同**。说明这批成交不是被“touch ahead 深度”卡住；减少队列
竞争也不会增加成交/利润。容量瓶颈在**可报价条件数量、过滤器、以及 tape 上真正
打到我们价位的成交流**，不是在 FIFO 队列模型。不要再用“队列太保守”解释目标
成交量差距。

### 296.2 模型/市场融合：最优权重是纯市场

用 lead 6h、1,851 个已结算条件，把模型 p 与市场 mid 按
`p_blend = w*market + (1-w)*model` 融合，按时间前后半样本复核：

| w（市场权重） | Brier 全样本 | 前半 | 后半 | 后半 value-bet |
|---:|---:|---:|---:|---:|
| 0.0（纯模型） | 0.12968 | 0.12979 | 0.12957 | −4.53c |
| 0.5 | 0.09064 | 0.09060 | 0.09069 | −5.09c |
| 0.8 | 0.07917 | 0.07929 | 0.07906 | −5.68c |
| 0.9 | 0.07734 | 0.07756 | 0.07713 | −4.95c |
| **1.0（纯市场）** | **0.07651** | **0.07684** | **0.07618** | **0 bets** |

- Brier 随市场权重单调改善，**最优就是纯市场**；任何模型权重都更差。
- value-bet 在所有 w<1 上为负；纯市场没有“模型说便宜”的下注。
- 这与 §294 的“中价 YES 选桶是目标主引擎、我们没有同等级模型”一致。
  nowcast 的内部 Brier 增益（live 0.0765 vs pure 0.0785）是真的，但没有转化为
  对市场的优势；不能拿它去复制目标的中价 YES。

### 296.3 当前研究状态

已排除的机械路径：加资金、加 quote cap、放宽覆盖、目标同形双边配对、
中价 YES 被动 carry、严格 pair 门槛、更快 cycle、深挂/hybrid/数量分层、
跟随目标信号、FIFO 队列缩放、模型/市场融合。

剩下的只有两条：
1. **前向真实成交**：等网络恢复、stable3h 预热完成，重新起算 120h/30 天；
   它只能验证窄带 NO carry 是否真实，不能验证目标主引擎。
2. **重建中价 YES 预测模型**：当前市场 Brier 0.0765，我们的模型 0.1297，
   差距太大；不解决这个差距，就无法复制目标的 paired YES/长期绝对收益。

在这两条有任何一条产生新证据前，继续扫 NO 参数没有意义。当前仍 **NO-GO**，
不上真钱。

## 297. 目标 YES 的真实优势：相对市场 mid 仍有 +38～+41c，跟单失败说明是“时点/队列”而非持久信号（2026-10-23 17:xx）

把目标 10-13→19 六个活动窗口里的 YES BUY（0.05–0.70，16,042 股）对齐到
成交时最近 book 的 YES mid（±15m），再按 **市场 mid**（不是目标成交价）分组：

| 成交时 YES mid | 股数 | 目标成交价 | mid | YES 胜率 | vs 成交价 | **vs mid** |
|---|---:|---:|---:|---:|---:|---:|
| 0.0–0.1 | 1,485 | 0.068 | 0.072 | 27.3% | +20.51c | **+20.12c** |
| 0.1–0.2 | 2,661 | 0.130 | 0.147 | 28.4% | +15.31c | **+13.62c** |
| 0.2–0.3 | 3,449 | 0.229 | 0.249 | **62.7%** | +39.85c | **+37.83c** |
| 0.3–0.4 | 4,724 | 0.331 | 0.353 | **76.2%** | +43.09c | **+40.95c** |
| 0.4–0.5 | 4,314 | 0.420 | 0.444 | **84.1%** | +42.00c | **+39.62c** |
| 0.5–0.6 | 3,092 | 0.514 | 0.540 | 84.5% | +33.12c | **+30.52c** |
| 0.6–0.7 | 599 | 0.591 | 0.630 | 85.9% | +26.79c | **+22.89c** |

- 目标不是“按 mid 买入”：成交价普遍比 mid 低 **1–4c**（maker 优势）；
  更关键的是，成交后 YES 的实际胜率远高于当时市场 mid（0.2–0.5 带高 35–40pp）。
- 这说明目标在成交时点拥有**比市场更准的 fair value**，并且能用 maker bid 从
  错误卖方手里拿到货。它是“模型 + 队列/时点”的组合，不是持久的价格带信号。
- 这也解释了 §285 的跟单失败：等看到目标的 BUY 再同价挂单，市场价格已经先动；
  复制到的是滞后、逆向选择的流，NO 0.80–0.90 复制 edge 为 −4 到 −12c。
- 我们的模型在同一 lead 6h 样本 Brier **0.1297 vs 市场 0.0765**；模型/市场融合
  最优是纯市场（§296.2）。因此当前无法复制这个 +38c 的 mid 相对 edge。

**不是城市/桶型/lead 子带。** 同一批 target YES 成交按维度拆，相对成交时 mid：

| 维度 | 分组 | 股数 | edge vs mid |
|---|---|---:|---:|
| 桶型 | exact | 14,499 | +33.19c |
| 桶型 | between | 5,687 | +31.71c |
| lead | <6h / 6–12h / 12–24h / 24–48h | 3,400 / 5,676 / 5,769 / 5,185 | +31.6 / +34.9 / +33.3 / +31.1c |
| 前后半 | A（10-14→16）/ B（10-17→19） | 8,398 / 11,926 | +32.0 / +33.6c |

城市层面 37 个城市全部为正，最弱 London +6.9c、Chongqing +7.1c，最强
Beijing +56.3c、Los Angeles +51.1c、Wellington +50.8c。**这不是一个可以用
城市/lead/桶型白名单复制的子带；优势是通用的 fair-value 模型。** 用城市规则
去追这六个窗口会过拟合，且我们无法保证它在未来城市/季节继续成立。

**最终根因：** 目标长期盈利的核心是 **比市场更准的天气 fair value + maker 队列
优先 + paired 锁价 + 尾部大赢单**。我们目前只有窄带 NO carry，缺的是最值钱的
fair-value 模型和队列/时点优势。继续在 NO 上做参数/覆盖/配对优化不会补上这个
差距；要做的是重建预测模型或获得真实执行优势。当前仍 **NO-GO**。

## 298. Taker 跟单也失败：目标 +38c 的 mid edge 是 maker 成交价，不是可吃 ask 的信号（2026-10-23 17:xx）

§297 显示目标 YES 相对成交时 mid 有 +38c edge；§285 只测了“同价被动挂单”。
本轮补测 **taker 跟单**：目标 BUY 后 0/30/60/300s，在 900s 内吃同侧 ask，
持有到结算；33,257 笔可成交，含 5% 正收益费：

| 延迟 | 成交 | 单位 edge | 总 P&L |
|---:|---:|---:|---:|
| 0s | 33,257 | **−2.56c** | **−$851** |
| 30s | 33,234 | **−2.45c** | **−$815** |
| 60s | 33,204 | **−2.40c** | **−$797** |
| 300s | 32,832 | **−2.23c** | **−$733** |

分带只有两个小正区：YES 0.4–0.5 约 **+2.4c**、NO 0.8–0.9 约 **+1.2c**；
其余 YES 0.0–0.4 / 0.5+、NO 0.2–0.7 都为负，整体仍是负。目标买入价普遍
低于 mid 1–4c，taker 要付 ask，等于把目标赚的 maker 价差反过来付掉。

**结论：目标 +38c 的 mid edge 不是“看到信号后吃 ask”能拿到的；它是 maker
队列/成交选择的结果。** 被动同价跟单（§285）和 taker 跟单（本节）都否决，
跟单路径彻底关闭。当前只剩窄带 NO carry 的前向验证或重建 fair-value 模型。

## 299. Target-selection 分类器：能选中条件（precision 30%），但小时级 maker edge 仍不成立（2026-10-23 17:xx）

最后一个可复制假设：用六窗 book 特征预测“目标下一小时会买哪些 YES”，然后在
小时快照用 maker bid（mid−1c）入场、持有到结算。严格按日期切：
**10-14→17 训练，10-18→19 测试**；特征只用快照时可见的 mid/spread/深度/
到期时间/桶型/1h、3h 动量/城市；标签是目标下一小时 YES BUY。

训练样本 38,485 条、正样本 4,769（12.8%）。测试集每小时选 top-K：

| 策略 | K | 下注 | edge（mid−1c） | 胜率 | 目标 precision |
|---|---:|---:|---:|---:|---:|
| 分类器 top-K | 3 | 144 | **−9.91c** | 34.7% | **31.9%** |
| 分类器 top-K | 5 | 240 | **−5.22c** | 38.3% | **30.4%** |
| 分类器 top-K | 10 | 480 | +0.48c | 40.6% | 29.0% |
| 分类器 top-K | 20 | 960 | −0.23c | 37.0% | 27.5% |
| 随机 | 10 | 480 | −2.74c | 28.5% | 12.1% |
| 高 mid 基线 | 3 | 144 | +13.00c | 70.8% | 14.6% |

- 分类器确实学到了目标的选择：precision 27%–32%，远高于随机 9%–12%。
- 但**选中条件不等于拿到 edge**：小时快照的 maker 入场仍是 −9.9c 到 +0.5c；
  测试期目标自身在小时样本上的 buy-event edge 也只有 **+0.64c**，不是 §297
  的 +38c。
- 差异的原因不是分类器，而是**时点**：目标在具体成交分钟拿到了 mid 下方
  1–4c 的 maker 价，且价格在其后很快重估；一小时后同一个条件已经不再是那个
  机会。目标优势是 **分钟级 fair value + 队列**，不是“条件白名单”。
- 高 mid 基线（每小时选 mid 最高的 0.1–0.6 条件）两天 +13c 只是一个小样本
  线索，未做六窗/长期验证，不进入主配置，也不据此改策略。

**结论：** 我们能把目标的选择预测到 30% precision，但仍拿不到它的成交 edge；
复制必须同时解决“选条件”和“在正确分钟以 maker 价成交”。后者需要真实队列/
低延迟执行，当前 paper/FIFO 环境无法证明。继续做条件分类器没有意义。

## 300. YES 0.50–0.60 被动 carry 六窗全负，关闭该路径（2026-10-23 17:2x）

把 0.50–0.60 的中价 YES 当作独立 favorite carry，在同一六窗、300s book、
ladder3、全层预算、$7.5K、sticky FIFO 下回放。size 5/20，分别测试无 stable
过滤和 stable3h≤3c：

| 配置 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | 最差窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|
| size5，无 stable | $9,455 | 19,701 | **−$582** | **−2.96c** | 1/6 | −$227 | $102 |
| size5，stable3h | $2,995 | 5,791 | **−$105** | **−1.81c** | 2/6 | −$125 | $68 |
| size20，无 stable | $25,779 | 53,238 | **−$1,907** | **−3.58c** | 0/6 | −$671 | $348 |
| size20，stable3h | $8,362 | 15,977 | **−$329** | **−2.06c** | 1/6 | −$465 | $259 |

stable3h 把成交量砍到约三分之一，但仍不能把单位 edge 拉正；加大到 size20
只会把亏损放大。**YES 0.50–0.60 不进入前向，不再扫该带参数。**

## 301. 目标六窗真实拆账：赚的是 pair lock + 残腿 NO，不是 YES 选桶（2026-10-23 17:4x）

新增可复现脚本 `scripts/target_activity_econ.py`（+4 个单测）。它从活动流水
重建：买入成本按条件/腿汇总，MERGE 按 `min(merge, YES, NO)` 计 $1 现金，
剩余 YES/NO 按最终结算赔付，避免把 merge 收益重复算进某一条腿。

六窗 10-14→19、2,048 个已结算条件、20 个未决（未决不计入）：

| 项目 | 数值 |
|---|---:|
| 买入 | **$119,694 / 232,442 股** |
| MERGE | **65,700 股** |
| 残腿 YES / NO | **35,943 / 65,100 股** |
| pair lock | **+$1,018** |
| 残腿 YES | **−$57** |
| 残腿 NO | **+$612** |
| 合计 | **+$1,572（+0.68c/股）** |
| 正窗 | **5/6**（+0.68/+0.56/+1.21/+0.62/+1.13/−0.24c） |

> **窗口对齐注：** 上表用的是 `2026-10-14..19` 活动文件，即 10-13→19；
> 回放六窗是 10-14→20，对应活动文件 `10-15..20`。对齐后目标是
> **2,018 条件 / 232,909 股 / +$1,534（+0.66c）**。七窗
> `10-15..21` 为 **2,272 / 267,354 股 / +$1,495（+0.56c）**；方向不变，
> 但不要再把错位一天的 +$1,572 当精确对照。

同一批条件在 `target_closed` 里的 realized 合计 **+$1,846**，差异来自窗口外
建仓和未决条件；量级一致。**关键更正：** §297 的 +37.8～+40.9c 是把 closed
YES 腿的 `realizedPnl` 按入场价分组得到的。该字段包含 merge 锁价，而且只覆盖
未合并/已关闭的残腿，存在选择偏差；它不是一个可交易的方向性 YES edge。
按活动流水重建后，**残腿 YES ≈ 0，目标六窗的利润是 pair lock + 残腿 NO。**

这并不否定目标长期正收益，但改变了可复制路径：

- 我们的严格 NO carry 同六窗为 **3.6–4.1c/股**，约为目标净单位 edge
  **0.68c** 的 5–6 倍；size100 join +$916、size300 improve1 +$1,484，已接近
  目标同六窗的 +$1,572，而我们只用了约 22K–34K 股 vs 目标 232K 股。
- 目标靠的是**更大的成交量/更宽的覆盖**和极薄的净 edge；不是我们缺少一个
  +38c 的 YES 预测器。当前的瓶颈变成：真实被动成交率、容量扩展、尾部风险。
- 不再以“重建中价 YES 模型”为前置条件；继续验证 NO carry 的 120h/30 天前向，
  并在不放宽 stable/spread 的前提下寻找可扩展的报价容量。

**边界：** 这是六天活动窗口的证据，不等于目标 6 个月每个窗口都如此。长期
`target_longterm_persistence` 的 closed 配对归因仍有 residual YES
**+$84.5K / 6 个月**，所以不能宣称目标长期没有 YES 选择能力；我们只撤回
“用六窗 +38c 证明可复制 YES 引擎”的强结论。后续任何目标归因都应优先用
活动 + MERGE 口径，closed 腿 realizedPnl 不得单独反推方向 edge。

把同一口径扩到全部可得的 24h 活动窗（2026-06→10，6,346 个已结算条件 /
592,043 股 / $323,451 买入；**按买入额覆盖 95.8%**；585 个未决 /
$14,197 不计入、不当作 mark）：

| 项目 | 数值 |
|---|---:|
| pair lock | **+$2,616** |
| 残腿 YES | **−$97** |
| 残腿 NO | **+$1,128** |
| 合计 | **+$3,648（+0.62c/股）** |

同一批条件的 `target_closed` realized 合计 **+$15,707**，证明 closed 腿字段
确实把 merge 现金放进了单腿；不能再拿它当 YES 方向 edge。全样本也再次显示
**残腿 YES 约 0、残腿 NO 为正**，与六窗结论一致。快照：
`data/snapshots/target_activity_econ_2026-10-23.json`。

和我们的六窗候选直接对照：目标同六窗 **净 +$1,572 / 232,442 股**；我们的
size300 improve1 **+$1,484 / 34,126 股**，已拿到目标净额的约 **94%**，但只用了
约 **15%** 的股数；size100 join **+$916 / 22,524 股**。这不是“已超越”，因为
我们的是正常 FIFO 回放、目标是真实成交；但它说明我们不需要复制目标的 232K
股成交量，**只要真实 fill rate 接近回放，薄而高的单位 edge 就可以接近/超过
目标的绝对净额**。最终仍是 120h 真前向裁决。

## 302. 两个容量/选市变体：只做 0.80–0.90 提高单位 edge，但不提高一致性；目标 NO 白名单无效（2026-10-23 18:xx）

### 302.1 只做 NO 0.80–0.90（砍掉 0.90–0.95）

同一六窗、300s、ladder3、全层预算、$7.5K、sticky FIFO、stable3h≤3c、
NO spread<2c：

| 配置 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| size100 join，只做 0.80–0.90 | $10.06K | 12,161 | +$513 | **4.22c** | 4/6 | $687 |
| size100 join，0.80–0.95（基线） | $18.31K | 22,524 | +$916 | 4.07c | 4/6 | $687 |
| size300 improve1，只做 0.80–0.90 | $15.40K | 18,568 | +$968 | **5.21c** | 4/6 | $1,088 |
| size300 improve1，0.80–0.95（基线） | $27.67K | 34,126 | +$1,484 | 4.35c | 4/6 | $1,088 |

0.80–0.90 的单位 edge 更高，但 0.90–0.95 的增量成交按约 **3.3c/股** 仍然为正，
砍掉它只减少绝对收益，不改善正窗数。**保留 0.80–0.95，不把该变体升级为主配置。**

### 302.2 目标 NO 白名单作为选市

新增回放过滤 `--allow-file`（+单测）。按目标当日活动生成三类条件集：
目标有 NO 0.80–0.95 BUY 的条件（nob，约 240/日）、任意 BUY（any，约 590/日）、
同时有 YES+NO 的条件（both，约 180/日）。六窗 size100 join 基线：

| 选市 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| 无过滤（基线） | $18.31K | 22,524 | +$916 | **4.07c** | 4/6 | $687 |
| 目标 NO 带 | $16.56K | 20,223 | +$823 | **4.07c** | 4/6 | $585 |
| 目标双边条件 | $14.10K | 17,276 | +$594 | **3.44c** | 4/6 | $585 |

目标 NO 白名单的单窗 edge 提升没有跨窗持续，六窗合计与基线完全相同；
“目标任意 BUY”在首个单窗为 +$211（基线 +$212），也没有增量；“双边”更差。
**目标活动只能说明流动性位置，不能当作选市 alpha；不作为过滤器。**

> 前向代码保留 `--allow-file` 仅作研究工具，不进入 shadow/live 配置。

## 303. stable 窗口时长：0.5h/1h 放量但转负，2h 只有 1.36c，3h 仍是峰值（2026-10-23 18:1x）

之前只扫过 stable 容差（1/2/3/5c），本轮新增 `--stable-hours` 研究开关，
固定容差 3c、size100 join、六窗、300s、ladder3、全层预算、sticky FIFO、
NO spread<2c，只改变稳定回看时长：

| stable 回看 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 |
|---|---:|---:|---:|---:|---:|
| 0.5h | $30.40K | 38,705 | **−$307** | **−0.79c** | 2/6 |
| 1h | $32.05K | 32,045 | **−$414** | **−1.29c** | 2/6 |
| 2h | $21.92K | 27,975 | +$381 | **1.36c** | 4/6 |
| **3h（基线）** | **$18.31K** | **22,524** | **+$916** | **4.07c** | **4/6** |

缩短窗口确实放量到 1.2–1.7 倍，但把近期漂移的毒性成交放了进来，0.5h/1h
直接转负；2h 也不到 3h 的三分之一 edge。**3h 不是随手选的预热时长，而是
容量与逆向选择的分界；不改主配置。** `--stable-hours` 仅保留作研究参数。

## 304. 进一步放量：size500 join 4.39c/+$1,242，仍低于 size300 improve1 的绝对收益（2026-10-23 18:3x）

同一六窗、300s、ladder3、全层预算、$7.5K、sticky FIFO、stable3h≤3c、
NO spread<2c：

| 配置 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| size100 join，premium 50（基线） | $18.31K | 22,524 | +$916 | 4.07c | 4/6 | $687 |
| size100 join，premium 100 | $20.65K | 25,060 | +$1,043 | 4.16c | 4/6 | $687 |
| size300 improve1（绝对收益主候选） | $27.67K | 34,126 | **+$1,484** | 4.35c | 4/6 | $1,088 |
| **size500 join，premium 200** | **$23.73K** | **28,316** | **+$1,242** | **4.39c** | 4/6 | $1,059 |

- size500 join 的单位 edge 略高于 size300 improve1，但股数/买入更少，绝对收益仍低
  $242；正窗数相同（4/6）。
- 把 size100 的 0.90–0.95 从 50 提到 100 只增加 $127，单位 edge +0.09c；不改变
  主候选，只说明该带仍有小额正贡献。
- **保留 size300 improve1 作绝对收益对照、size100 join 作主候选、size20 join 作
  低风险候选；size500 join 只作容量上限研究，不进入前向。**

> 这些结果仍是正常 FIFO；若真实队列接近 10× FIFO，所有大 size 的 edge 都会
> 明显下降。最终裁决仍是 120h 真前向成交。

### 304.1 条件级风险上限（join 主候选）

同一六窗、size100 join、其余参数不变，只加 `--max-condition-exposure`：

| 条件上限 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 |
|---|---:|---:|---:|---:|---:|
| 无（基线） | $18.31K | 22,524 | **+$916** | **4.07c** | 4/6 |
| $200 | $16.52K | 20,384 | +$789 | 3.87c | 4/6（19 窗打平） |
| $300 | $17.77K | 21,888 | +$819 | 3.74c | 4/6 |

上限确实把单条件尾部压小，但也砍掉好事件，单位 edge 和绝对额都下降，
正窗数没有改善。**条件上限不进入主配置。**

## 305. FIFO 深度压力：2×/5× 仍守住 3.83c 门，但绝对收益随成交减少（2026-10-23 18:4x）

同一六窗、size100 join、其余参数不变，只把记录到的 touch 前置深度乘以
`--queue-mult`：

| 队列深度 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| 1×（基线） | $18.31K | 22,524 | **+$916** | 4.07c | 4/6 | $687 |
| 2× | $13.44K | 16,054 | +$851 | **5.30c** | 4/6 | $573 |
| 5× | $8.03K | 9,285 | +$603 | **6.49c** | 4/6 | $511 |
| 10×（§286） | $4.57K | 5,252 | +$414 | **7.89c** | 4/6 | $375 |

更深队列不是“更差”，而是**成交更少、选择性更强**：单位 edge 上升，绝对额下降。
即使 5×，六窗仍有 +$603 和 6.49c，远高于 3.83c 的 120h 生存门；10× 也仍为正。
这降低了“真实队列比记录深”会把策略打成负值的风险，但绝对不能把 10× 的 7.89c
当作大容量收益——它的成交量只有 1× 的 23%。**真实 fill rate 仍是唯一裁决。**

## 306. 其他天气市场：最低温/降水/雪都没有可用流动性，当前只能做最高温（2026-10-23 18:5x）

用同一 NO 0.80–0.95、size100 join、stable3h≤3c、NO spread<2c、300s book、
ladder3、$7.5K 回放其他天气家族：

| 家族 | 窗口 | books | prints | 条件数 | 成交股数 | 已实现 |
|---|---:|---:|---:|---:|---:|---:|
| 最高温 | 10-14→15 | 258,443 | 56,887 | 5,834 | 3,644 | +$212 |
| 最低温 | 六窗合计 | 178k | 11.9k | 1,803/窗 | **50** | **+$3** |
| 降水 | 10-14→15 | 11,318 | 167 | 34 | **0** | $0 |
| 降雪 | 10-14→15 | 6,291 | 45 | 29 | **0** | $0 |

最低温六窗只有首窗成交 3 笔 / 50 股，其余五窗 0；降水/雪的成交流分别只有最高温的
约 **0.3% / 0.08%**，根本没有可报价的被动成交。**不是这些市场方向一定亏，而是
当前流动性不足以形成策略容量；不新增非最高温前向臂。** 只有等这些市场出现
持续 depth/prints 后再复测。

## 307. 第七窗 10-20→21 完整结算：三档全负，七窗 edge 跌破 3.83c 生存门（2026-10-23 18:5x）

10-21 cohort 已 **125/125（100%）**；用 `fetch_resolutions.py` 回填后，第七窗
10-20→21 的 closed coverage 为 **100%**，没有用 mark。三档同一配置：

| size | 买入 | 股数 | 已实现 | 单位 edge | 最差事件 |
|---|---:|---:|---:|---:|---:|
| 20 / 10 join | $1.13K | 1,480 | **−$70** | **−4.73c** | −$113 |
| 100 / 50 join | $2.90K | 3,556 | **−$128** | **−3.60c** | −$280 |
| 300 / 100 improve1 | $4.36K | 5,610 | **−$140** | **−2.50c** | −$383 |

七窗合计（10-14→21，全部 100% 结算）：

| size | 买入 | 股数 | 已实现 | 单位 edge | 正窗 |
|---|---:|---:|---:|---:|---:|
| 20 / 10 join | $10.35K | 10,700 | +$292 | 2.73c | 5/7 |
| 100 / 50 join | $21.21K | 26,080 | +$788 | 3.02c | 4/7 |
| 300 / 100 improve1 | $32.03K | 39,736 | +$1,344 | 3.38c | 4/7 |

这比六窗的 3.8–4.1c 明显下修：**连续第二个完整窗为负**（10-19→20 与
10-20→21），七窗全部低于 3.83c 的 120h 生存门，更低于 4.0c 的 30 天门。
目标活动七窗（10-15..21，2,272 条件 / 267,354 股 / $136,488；与我方
10-14..21 表错开一天，见 §317，不能直接称为同一对齐窗）：
pair lock **+$1,242**、残腿 YES **−$43**、残腿 NO **+$296**、净
**+$1,495（+0.56c）**。size300 的净额是目标的 **90%**，股数只有 **15%**；
但最后一天目标靠 pair lock 近似打平（−$39），我们的 NO-only 亏 $140。

**尾险测试：** 给 size100 加 `--hedge-yes` 跑七窗，合计 **+$761 / 26,448 股 /
2.88c**，低于无 hedge 的 +$788 / 3.02c；第七窗仍是 −$129。被动 YES 补腿没有
改善坏日，反而削 edge。**不启用 hedge-yes。**

**当前判定：** 历史不再支持“3.83c+ 可延续”。120h 前向必须自行恢复到
3.83c 才有资格进入 30 天；否则直接 NO-GO/降档，不用六窗数字辩护。

### 307.1 坏日定位与子带/高价带放大

第七窗按子带拆，亏损集中在 **0.80–0.85**，0.85–0.95 反而是正贡献：

| 第七窗配置 | 买入 | 股数 | 已实现 | 单位 edge |
|---|---:|---:|---:|---:|
| 0.80–0.90 only，size300 | $1.63K | 2,054 | −$288 | **−14.02c** |
| 0.85–0.90 only，size300 | $208 | 282 | **+$25** | **+8.87c** |
| 0.85–0.95，size300，premium150 | $3.16K | 4,075 | **+$190** | **+4.66c** |
| 0.80–0.95，size300，premium100（基线） | $4.36K | 5,610 | −$140 | −2.50c |

完整回放：

| 配置 | 六窗 | 七窗 | 七窗 edge | 正窗 |
|---|---:|---:|---:|---:|
| 0.85–0.95 size300 premium150 | +$835 / 26,983 股 | +$1,025 / 31,058 | 3.30c | 5/7 |
| 0.80–0.95 size300 premium100 | +$1,484 / 34,126 | +$1,344 / 39,736 | 3.38c | 4/7 |
| 0.80–0.95 size300 premium300 | +$1,470 / 33,179 | +$1,364 / 38,070 | **3.58c** | 4/7 |

- 0.85–0.95 避开了第七窗大亏，但容量和六窗绝对额下降，七窗 edge 仍只有 3.30c。
- 把 0.90–0.95 也放到 300 股（premium300）略微改善七窗到 3.58c，但仍低于
  3.83c；maxevent 约 $1.1K，尾部风险更高。
- **没有任何七窗配置过 3.83c。** 不据此改当前前向臂（避免重启丢样本）；若
  前向证明 0.90–0.95 是稳定缓冲，下一轮再考虑 premium300。

### 307.2 城市排除：旧 nc 名单失效，七窗亏损不是单一城市

按事先定义的 `shadow_nc` 12 城名单回放七窗 size300：

| 选市 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 |
|---|---:|---:|---:|---:|---:|
| 无排除 | $32.03K | 39,736 | **+$1,344** | **3.38c** | 4/7 |
| 排除 12 城（含 London） | $25.43K | 31,717 | +$902 | **2.84c** | 4/7 |
| 排除 11 城（不含 London） | $27.57K | 34,400 | +$1,157 | **3.36c** | 4/7 |

London 在七窗是最大正贡献城市（约 +$253）；旧 `shadow_nc` 名单把 London 当成
persistent-negative，已经过时。完整 12 城排除反而让 10-17 窗从 −$145 恶化到
−$296。**七窗亏损是普遍坏日，不是单城毒性；不启用城市白名单，也不据 7 天
重新拟合城市名单。**

## 308. 实盘到期宇宙复跑：旧 4.07/4.35 是 max-end 子集，不是 live-equivalent（2026-10-23 20:0x）

此前六/七窗表用 `--max-end <window end>`，只交易本窗口到期的市场，因此每窗
100% 可结算；但 watchdog 的实盘臂没有 `--max-hours-to-end`，会同时交易几天后
到期的市场。两者不能直接比较。用实盘臂的完整参数、`--queue --sticky`、
300s book、ladder3、全层预算，**不加 max-end**，在六个完整结算窗复跑：

| 实盘臂 | 买入 | 股数 | 已实现 | 单位 edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| size20 / 10 join | $10,962 | 14,239 | **+$556** | **3.90c** | 5/6 | $385 |
| size100 / 50 join | $27,374 | 33,497 | **+$1,177** | **3.51c** | 4/6 | $945 |
| size300 / 100 improve1 | $36,495 | 45,051 | **+$1,556** | **3.45c** | 4/6 | $1,054 |

同一命令加 `--max-end` 的 size100 精确重现 **+$916 / 22,523 股 / 4.07c**，
证明旧表确实是“当日到期”子集。**live 全到期口径只有 size20 勉强高于 3.83c
（+0.07c），且只有六窗；size100/300 均低于生存门。**
第 10-20→21 个 live 全到期窗暂不能计入：10-22 到期市场目前只有 **26.6%**
（138/519）有确定结算，未决仓位不能用 mark 冒充 realized。证据：
`data/research/no_baseline_repro/aggregate_live_configs.json`。

## 309. Time-to-end 过滤出现第一个正优化：max12 size100 6.49c / 6-of-7（2026-10-23 20:1x）

目标长期 clean NO 的活动样本本身就显示越接近关市单位 edge 越高；我们此前从未
在实盘臂上测试这个维度。固定其他参数，只加 `--max-hours-to-end`，用
`--queue --sticky` 回放：

| 配置 | 窗口 | 买入 | 股数 | 已实现 | edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|
| max6 size100 | 6 | $2,550 | 2,958 | +$267 | **9.03c** | 5/6 | $348 |
| max12 size100 | 7 | $8,221 | 9,822 | **+$637** | **6.49c** | **6/7** | $444 |
| max12 size100, queue 2× | 7 | $6,180 | 7,102 | +$530 | **7.46c** | 5/7 | $384 |
| max12 size100, queue 5× | 7 | $3,465 | 3,935 | +$439 | **11.16c** | 7/7 | $286 |
| max12 size20 | 7 | $3,526 | 4,424 | +$282 | **6.37c** | 6/7 | $194 |
| max12 size300 | 7 | $12,964 | 15,735 | +$726 | **4.61c** | 6/7 | $585 |
| max24 size100 | 6 | $18,304 | 22,523 | +$916 | 4.07c | 4/6 | $687 |
| full size100 + late300 (12h) | 6 | $27,638 | 33,815 | +$1,229 | 3.63c | 4/6 | $945 |

- max6 单位 edge 最高，但六窗只有 2,958 股，首窗甚至 0 成交，容量太薄。
- **max12 是平衡点**：七窗全部 100% 结算、6/7 正；即使 2× 队列仍有 7.46c，
  约 1,014 股/天。5× 虽 11.16c，但只有 562 股/天，120h 约 100 笔，低于 200 笔门。
- size20/300 都保留正 edge；size100 单位 edge 最好，size300 绝对额更高但尾部
  更大（maxevent $585 vs $444）。
- **只放大近端挂单不够。** 全到期 size100 在最后 12h 把 quote size 提到 300，
  六窗只从 3.51c/$1,177 提到 **3.63c/$1,229**（+0.12c）。250 个 quote 槽先被
  远期条件占满，近端条件没有获得足够配额；因此保留 dedicated max12 A/B，
  暂不为 live 加 late-size。
- 目标活动样本的 lead 分桶（clean NO 0.80–0.90）：0–3h +15.0c、3–6h +14.8c、
  6–12h +13.5c、12–24h +3.7c、24–48h +5.6c、48h+ +2.8c，方向一致。
- **事件集中度（max12 size100，七窗）**：123 个事件，总 realized **+$635.91**；
  最大单事件 London 10-19 **+$70.48 = 11.1% 总利润 / 7.7% 正利润**，低于
  25% 门；前 5 事件合计 **41.8%**。不是单事件彩票，但前 5 仍有明显集中，
  前向必须继续监控 top-event/top-5。证据：
  `data/research/end_horizon/max12_event_concentration.json`。

**已新增前向 A/B：** `h12j100_8095`（100/50 join）与 `h12j20_8095`（20/10 join），
均 `--max-hours-to-end 12`；原六个全到期臂保持不变，11:23:04Z 主 gate 不受影响。
由于天气市场在 12Z 到期，这两个臂在 12Z 附近会空闲，约 00Z 进入新的 12h 窗口。
这只是七窗历史和前向新臂，**不是实盘许可**；仍 NO-GO。证据：
`data/research/end_horizon/aggregate_horizons.json`。

## 310. YES 0.30–0.40 的“高 edge”是 FIFO 上界，真实队列下否决（2026-10-23 20:1x）

`scripts/fav_band_carry.py --side yes --lo 0.30 --hi 0.40` 在固定时点 bid 看似
有 +5.5c/股，但那是“每个条件都能在 bid 成交”的乐观上界。为此新增研究开关
`--no-pair-completion`（默认关闭，不影响现有臂），隔离纯 YES 单腿，再按
300s、ladder3、sticky FIFO、7 个同窗到期窗口回放：

| 口径 | 股数 | 已实现 | edge | 正窗 |
|---|---:|---:|---:|---:|
| queue 1× | 3,688 | **−$107** | **−2.90c** | 3/7 |

1× 已经为负，不再为这个方向做队列加压。**YES 0.30–0.40 不进入前向。** 该结论也解释了
为什么目标 paired YES 的 +38c 不能靠“按 mid 买 YES”复制：差的是分钟级 fair
value 和队列位置，不是价格带。`scripts/test_leg_bounds.py` 已覆盖新开关。

## 311. 目标长期活动样本确认“越近关市 edge 越高”，但近端样本很薄（2026-10-23 20:2x）

用目标 5–10 月的 clean single-leg NO BUY 活动成交（不是我们的成交），按距关市
时间拆 `0–12h` / `12h+`：

| 价格带 | 时段 | 笔数 | 股数 | edge | 正月份 |
|---|---|---:|---:|---:|---:|
| NO 0.80–0.90 | 0–12h | 118 | 627 | **+14.17c** | **5/5** |
| NO 0.80–0.90 | 12h+ | 808 | 5,074 | +4.35c | 6/6 |
| NO 0.90–0.95 | 0–12h | 77 | 466 | **+7.31c** | **5/5** |
| NO 0.90–0.95 | 12h+ | 533 | 3,205 | +5.17c | 5/5 |

这支持 max12 的方向，且不是十月单月现象；但近端样本只有 627/466 股，远小于
远端 5,074/3,205 股，**只能作为方向验证，不能证明我们的容量**。我们的 max12
七窗 +9,822 股才是本地 FIFO 证据；最终仍由前向成交决定。证据：
`data/research/end_horizon/target_lead_monthly.json`。

### 309.1 城市过滤复核：不按七天样本排除城市（2026-10-23 20:3x）

max12 size100 七窗覆盖 47 城，43 城为正；最大城市 London +$100.13（15.7%），
前 5 城合计 59.2%；负贡献为 Mexico City −$73.94、Moscow −$50.06、
Paris −$17.52、Istanbul −$3.23。把它们全部排除会“改善”七天回放，但不稳健：
目标长期 clean NO 0.80–0.90 里 Moscow **+4.61c**、Paris **+5.16c**、
Istanbul **+8.17c**；0.90–0.95 里 Moscow **+2.80c**、Paris **+1.11c**。
只有 Mexico City 两带都为负（**−6.72c / −1.88c**），但本地只有 2 个事件。

**决定：不启用城市过滤，Mexico City 仅列为 forward watch item。**
旧 12 城排除名单已经在七窗回放中失败（2.84c vs 3.38c），不再回滚。
证据：`data/research/end_horizon/max12_city_concentration.json` 与
`city_filter_review.json`。

## 312. max12 的两个容量变体：去掉 stable 崩掉，放宽到 4c 只增加绝对额但降低单位 edge（2026-10-23 20:4x）

固定 max12 size100 的其他实盘参数，用同一 300s/sticky 队列模型复跑七窗：

| 变体 | 成交 | 买入 | 股数 | 已实现 | edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|
| 基线 max12 size100 | 481 | $8,221 | 9,822 | **+$637** | **6.49c** | **6/7** | $444 |
| 去掉 stable3h | 1,294 | $21,420 | 27,099 | +$341 | **1.26c** | 5/7 | $554 |
| NO spread < 4c | 1,621 | $27,393 | 34,609 | **+$1,365** | **3.94c** | 5/7 | $750 |

- **stable3h 不能去掉**：成交股数放大 2.76×，但 realized 反而从 +$637 降到
  +$341，单位 edge 从 6.49c 崩到 1.26c，直接跌破 3.83c 生存门。它过滤的是
  真实逆向选择，不是装饰参数。
- **spread4 是容量候选但不是主配置**：绝对 realized 提高到 2.14×，但买入
  名义额也提高到 3.33×，单位 edge 降到 3.94c，仅比 3.83c 门高 0.11c；正窗
  从 6/7 降到 5/7，maxevent 从 $444 升到 $750。它可以作为未来“前向成交不足”
  时的放量备选，但不能替代已预注册的 2c 主臂，也不能据此认定策略升级。
- 两项都不是 `max12` 主臂的改动；前向 `h12j100_8095` / `h12j20_8095` 保持
  原参数，避免污染已开始的样本。证据：
  `data/research/end_horizon/size100_max12_nostable_7w_queue.txt`、
  `size100_max12_spread4_7w_queue.txt` 与 `capacity_ab_2026-10-23.json`。

## 313. 容量瓶颈不是 250 个报价槽；放宽 stable/spread 都不如 2c+3h 基线（2026-10-23 21:0x）

先确认 `--max-quotes` 是否限制容量。新增研究开关（默认 250，不影响现有臂），
在 10-14 和 10-19 两个窗口分别跑 50/250/500：

| 报价槽 | 10-14 成交/股数/realized | 10-19 成交/股数/realized |
|---:|---:|---:|
| 50 | 41 / 955 / +$7 | 46 / 998 / +$92 |
| 250 | 41 / 955 / +$7 | 46 / 998 / +$92 |
| 500 | 41 / 955 / +$7 | 46 / 998 / +$92 |

**100% 相同。** 通过 stable3h、NO 0.80–0.95、spread<2c 后，任一时刻可报价
条件本来就少于 50 个；容量不是报价槽位，而是过滤后的条件宇宙。把槽位抬到
500 不会放量，只会增加空槽。

再测试更宽松的过滤：

| 变体 | 七窗股数 | realized | edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|
| 基线 stable3c + spread2c | 9,822 | **+$637** | **6.49c** | **6/7** | $444 |
| stable5c | 13,175 | +$393 | 2.98c | 6/7 | $473 |
| stable6c | 14,713 | +$267 | 1.81c | 4/7 | $490 |
| spread3c | 24,708 | +$888 | 3.59c | 4/7 | $714 |

放量全部以 edge 为代价，且都低于 3.83c 生存门（spread3 只有 3.59c）。
**不降低 stable3h 容差，不把 spread 从 2c 调到 3c；现有 250 槽也不是瓶颈。**
证据：`data/research/end_horizon/size100_max12_stable05_7w_queue.txt`、
`size100_max12_stable06_7w_queue.txt`、`size100_max12_spread3_7w_queue.txt`、
`capacity_sweep_spread_2026-10-23.json`。

## 314. spread4/size300 七窗 +$1,569，略高于同窗目标 +$1,495（105.0%），但仍低于 4.0c 长期门（2026-10-23 21:1x；口径见 §317）

在 `max12` 上把 NO spread 放宽到 4c，并扫 size 100/200/300/500：

| size | 股数 | realized | edge | 正窗 | maxevent |
|---:|---:|---:|---:|---:|---:|
| 100 | 34,609 | +$1,365 | 3.94c | 5/7 | $750 |
| 200 | 38,800 | +$1,503 | 3.87c | 5/7 | $789 |
| **300** | **39,540** | **+$1,569** | **3.97c** | **6/7** | **$1,002** |
| 500 | 35,780 | +$1,353 | 3.78c | 4/7 | $886 |

**同七窗对齐（我方 10-14..20；目标活动文件 10-15..21，文件日期是窗口结束日）**：
目标 **+$1,494.73 / 267,354.4 股 / 0.56c**，我们 **+$1,568.91 / 39,540.7 股 /
3.97c**；绝对额是目标的 **105.0%**，股数只有 **14.8%**，单位 edge 约 **7.1 倍**。
差距只有 **+$74.18**，来自我们的坏日 10-14（−$237 vs 目标 +$226）与近期
B 半（我方 +$384 vs 目标 +$91）的相互抵消；不能称稳定超越。若只看我方
10-15..20 六窗：我们 **+$1,805.97 / 35,841.8 股 / 5.04c**，目标对应
活动文件 10-16..21 为 **+$1,268.27 / 227,188.5 股 / 0.56c**（142.4%）；
这排除了我们的坏日，只作敏感性，不作主结论。其他风险：

- 资本效率远高于目标，七窗绝对额只高 5.0%；$74 的差距不足以证明长期优势。
- 30 天预注册门要求 **≥4.0c/股**，它只有 **3.97c**，不能因为接近就降门。
- 事件集中度可接受：239 个事件，最大事件 **+$105.93 = 6.75%** 总利润，
  前 5 事件 **29.3%**；maxevent 仓位 **$1,002**，未超过 25% 单事件门。
- 七窗只有第一窗为负（−$237），其余六窗正；但 7 天样本仍不足以证明
  长期稳健性，size300 的正窗优势也可能来自成交选择偏差。

**决定：新开独立前向臂 `shadow_h12s4j300_8095`（300/100、spread<4c、
max-hours-to-end=12、其余与 h12 相同），不替换 h12j100/h12j20，不并入主
forward3 的 12:30Z 起点。** 首个非零报价由 `scripts/record_h12_start.py`
自动记录到 `data/forward_h12/start.json`。120h 门仍为 3.83c；30 天门仍为
4.0c，未过不碰真钱。证据：`size300_max12_spread4_7w_queue.txt`、
`capacity_sweep_spread_2026-10-23.json`。

## 315. 深档与 nontoxic 都没有改善 spread4/size300；10-22 结算覆盖仍只有 91.68%（2026-10-23 21:2x）

在 spread4/size300/max12 的基础上继续测两种容量方向：

| 变体 | 股数 | realized | edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|
| ladder3（候选基线） | 39,540 | **+$1,569** | **3.97c** | 6/7 | $1,002 |
| ladder5 | 39,098 | +$1,511 | 3.86c | 6/7 | $1,002 |
| nontoxic、无 stable | 45,365 | +$1,404 | **3.09c** | 6/7 | $1,228 |
| nontoxic + stable3 | 33,503 | +$1,279 | **3.82c** | 6/7 | $874 |

- ladder5 只多 1,511 笔但 edge 降到 3.86c；深档没有带来净增量，保留 ladder3。
- 去掉 stable 后加 nontoxic 确实把股数抬到 45,365，但 edge 只有 3.09c，
  低于 3.83c 生存门，且 maxevent 升到 $1,228；不是可用容量。
- stable3+nontoxic 反而砍掉成交，edge 仍只有 3.82c；stable3 本身已经包含了
  大部分毒性过滤，再叠 nontoxic 只减少样本。
- **决定：不改 `h12s4j300` 参数，不新增这两个前向臂。**
- 真实结算回填：10-22 到期最高温 **4,278/4,666 = 91.68%**，仍有 388 个
  未决；低于 95%，第七个 live 全到期窗继续不可计入，禁止用 mark 替代。
  证据：`size300_max12_spread4_ladder5_7w_queue.txt`、
  `size300_max12_spread4_nontoxic_nostable_7w_queue.txt`、
  `size300_max12_spread4_nontoxic_stable3_7w_queue.txt`、
  `capacity_sweep_spread_2026-10-23.json`。

同一 spread4/size300 把 `max-hours-to-end` 从 12h 拉到 24h，六窗虽然成交
55,462 股，但 realized 只有 **+$1,059 / 1.91c / 5-of-6**，maxevent $1,114；
长持有期带来的远端口径不是增量 alpha，而是稀释。**max12 不是任意参数，
而是当前容量与逆向选择的分界；不再往 18/24h 扩。**

## 316. 目标式 YES 补腿和 0.75 下限都失败；152 项测试全绿（2026-10-23 21:3x）

沿着目标“29.5% 成交在 bid 下方 >0.5c”和 0.75–0.80 结算 edge 为正的线索，
在 spread4/size300/max12 上做两个结构变体：

| 变体 | 股数 | realized | edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|
| ladder3 基线 | 39,540 | **+$1,569** | **3.97c** | 6/7 | $1,002 |
| `--hedge-yes`（持 NO 时被动补 YES） | 40,041 | +$1,477 | 3.69c | 6/7 | $1,002 |
| 100/300/100 tier，NO 下限 0.75 | 37,989 | +$1,187 | 3.12c | 6/7 | $874 |

- hedge-yes 只增加约 500 股，merge P&L 合计 **$120**，不足以补偿 YES 腿的
  adverse selection；它没有把目标式 pair lock 复制过来，反而削 edge。
- 0.75–0.80 增加了事件数，但把 edge 从 3.97c 拉到 **3.12c**，跌破 3.83c 门；
  目标长期 0.75–0.80 的结算 CI 跨零，本来就不该当主仓位。**0.80 下限保留。**
- 全量单测 `python3 -m pytest -q scripts/test_*.py`：**152 passed**，覆盖
  replay/watchdog/h12 起点记录等本轮改动。
- 结论：不再围绕 0.75、hedge-yes、24h、ladder5 或 nontoxic 调参；候选取
  `max12 + spread4 + size300 + ladder3`，下一步只由前向成交和真实结算裁决。

## 322. 事件级尾部上限：$500/事件进入独立前向 A/B（2026-10-23 22:0x）

10-14 的 −$237 主要来自 Madrid −$267 和 LA −$225 两个城市-日期事件，说明
7 窗差距包含相关桶尾部。固定其他参数，只加 `max-event-exposure`：

| 事件上限 | 股数 | realized | edge | 正窗 | maxevent |
|---:|---:|---:|---:|---:|---:|
| 无上限 | 39,540 | +$1,569 | 3.97c | 6/7 | $1,002 |
| $300 | 34,932 | +$1,251 | 3.58c | 5/7 | $300 |
| **$500** | **38,452** | **+$1,580** | **4.11c** | **6/7** | **$500** |
| $600 | 38,963 | +$1,565 | 4.02c | 6/7 | $599 |

$300 太紧，跌破 3.83c；$500/$600 是平台区，绝对额几乎不变而尾部减半。
**新增独立前向臂 `h12s4j300c500_8095`（$500/event），不替换无上限的
`h12s4j300_8095`；两条臂分别判定。** live `shadow.py` 已实现 fill-time
事件上限（`--max-event-exposure`），并新增 `scripts/test_event_cap.py`：
同事件第二笔只允许剩余额度，跨事件不受影响。全量测试 **154 passed**。
历史 4.11c 仍只是七窗，30 天 4.0c 门必须由前向重新验证。
cap500 在 2× FIFO 下为 **27,937 股 / +$1,121 / 4.01c / 5-of-7 / maxevent $499**；
仍过 4.0c 但容量明显缩小，说明尾部上限买的是回撤保护，不是额外绝对收益。
逐窗看 cap500 的变化只发生在 10-14（−$38）、10-15（−$40）、10-16（+$89），
10-17..20 与无上限完全相同；A 半 5.25c、B 半仍 2.45c。**cap500 是风险控制，
不是覆盖了近期弱势的 alpha；前向必须分别看两臂的 B 半表现。**

### 322.1 目标 LA 10-15 的 bucket 级差异：低价 NO+YES 配对无法整体复制（2026-10-23 22:3x）

10-14 窗口我们的 −$237 主要来自 LA 10-15 的 87°F 桶：我们在 NO@0.80 买 300 股，
桶最终 YES，亏 **−$240**；目标在同一桶买 **NO 173@0.719 + YES 124@0.257**，
配对成本 0.976，只亏 **−$32**，并在 LA 其它桶赚回，事件合计 +$46。

这说明目标的尾部优势来自更宽的 NO 带 + YES 补腿，而不是单纯持有 NO。但把它
做成可执行变体：`min_leg 0.70–0.95 + --hedge-yes`、max12 spread4 size300/100，
七窗为 **42,163 股 / +$1,364 / 3.24c / 6-of-7 / maxevent $1,048**。成交增加
7%，edge 从 3.97c 降到 3.24c，跌破 3.83c。**0.70 带 + passive hedge 不能整体
复制目标；保留 0.80 下限。** 87°F 的低价配对是个例，不是跨窗容量。

## 323. 目标最新 3h 仍是双向小单配对；我们提高 merge 率只会稀释 edge（2026-10-23 22:4x）

拉取目标 2026-10-23 11:35–14:34Z 的 3h 活动（`target_recent_3h_2026-10-23.json`）：

- 939 笔 BUY / 4,975 股 / $2,594；median **5 股**、p90 **8 股**；5.2 笔/分钟。
- YES 2,315 股、NO 2,660 股，仍是双向小单；221 个条件、79 个事件。
- 202 笔 MERGE / 1,446 股，**merge/buy = 29.1%**；NO 价带分布：
  0.70–0.80 394 股、0.80–0.85 241 股、0.85–0.90 262 股、0.90–0.95 541 股、
  0.95–1.00 394 股。目标现在仍大量买低价 NO。

我们尝试用 `--pair-at-cap` 提高候选的 merge 率：七窗 **44,648 股 /
7,949 merged 股（18%）/ +$1,352 / 3.03c / 5-of-7**。merge 率接近目标，
但 edge 从 3.97c 降到 3.03c，跌破 3.83c。**目标的 merge 量不是免费 alpha：
它靠低价 NO、双向小单和更好的选腿/队列，机械提高我们的配对完成率只会引入
低质量成交。** 继续保留 NO 0.80–0.95 carry，不用 pair-at-cap 替换主臂。

## 317. 目标活动文件名是“结束日”：正确对齐后七窗目标 +$1,495，我方 +$1,569（105.0%）（2026-10-23 22:2x）

这是本轮最重要的数据完整性修正，而且修正本身也经历了一次反转：

- 目标活动文件 `2026-10-15_24h.jsonl` 的实际时间戳是
  **2026-10-14T12:00Z..2026-10-15T12:00Z**；文件名日期是窗口 **结束日**。
- 因此我方 replay 起点 **10-14..20** 对应目标活动文件 **10-15..21**。
- 目标的 **+$1,495 / 267,354 股** 正是文件 10-15..21 的合计，和我们的七窗
  是同一段时间；此前用文件 10-14..20 算出的 +$1,789 是更早一天的窗口，
  不能用于对比。

| 口径 | 我方 realized / 股数 / edge | 目标 realized / 股数 / edge | 我方绝对额/目标 |
|---|---:|---:|---:|
| **同七窗（我方 10-14..20 / 目标文件 10-15..21）** | **+$1,568.91 / 39,540.7 / 3.97c** | **+$1,494.73 / 267,354.4 / 0.56c** | **105.0%** |
| 我方 10-15..20 / 目标文件 10-16..21（敏感性） | +$1,805.97 / 35,841.8 / 5.04c | +$1,268.27 / 227,188.5 / 0.56c | 142.4% |

同七窗的 +$74.18 优势不是稳定的：逐窗看，我方 10-14 为 −$237 而目标为
+$226；我方 B 半（10-18..20）+$384 而目标对应三窗只有 +$91。两段相互抵消。
**正确表述是：七窗绝对额高 5.0%，单位 edge 高约 7.1 倍，但差距在一个坏日内，
不能宣布稳定超越；必须看前向 120h/30 天。**

`scripts/compare_target_windows.py` 现在显式把文件日期减一天映射到 replay
起点，缺任一天退出码 2。修正后的逐日文件为
`target_alignment_7w_2026-10-23.json` 与
`target_alignment_6w_2026-10-23.json`。`§307/§308` 里“目标 10-15..21 与我方
10-14..21 错开一天”的旧措辞也应按本条重读：文件日期是结束日，不是开始日。

## 318. 候选的队列压力与近期半样本：2× 仍过 4.0c，但 B 半只有 2.45c（2026-10-23 21:4x）

同一 `max12 + spread4 + size300 + ladder3` 七窗，只改变 FIFO 前置深度：

| 队列 | 成交 | 买入 | 股数 | realized | edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1×（候选） | 1,508 | $31,736 | 39,540 | **+$1,569** | **3.97c** | 6/7 | $1,002 |
| 2× | 995 | $24,447 | 29,347 | **+$1,210** | **4.12c** | 5/7 | $840 |
| 5× | 454 | $14,325 | 16,518 | +$779 | 4.72c | 5/7 | $758 |

2× 仍高于 3.83c 生存门和 4.0c 长期门，5× 也有 4.72c；但这是成交缩小后的
选择偏差，绝对额随队列加深明显下降。**候选不是只在零竞争下成立。**

半样本与集中度（1×）：

- A（10-14..17）：**+$1,185.27 / 23,903.3 股 / 4.96c**，3/4 正。
- B（10-18..20）：**+$383.64 / 15,637.4 股 / 2.45c**，3/3 正。
- 目标对齐 A（文件 10-15..18）：**+$1,403.58 / 158,894.8 股 / 0.883c**；
  我方 A 绝对额为目标 84.4%，单位 edge 约 5.6 倍。目标 A 强、B 弱，我方相反；
  七窗 +$74 的总差距是这两段相互抵消，不是单调领先。
- 目标对齐 B（我方 10-18..20 -> 目标文件 10-19..21）：**+$91.15 /
  108,459.6 股 / 0.084c**；我方 B 的 **+$383.64 / 2.45c** 绝对额是目标的
  4.21 倍、单位 edge 约 29 倍。近期目标 B 半几乎打平，我方反而更强；七窗
  落后的是 A 半（我方 +$1,185 vs 目标 +$1,404）。
- 城市：49 城、41 城正；最大 Denver **+$207.09=13.2%**，前 5 城 **52.5%**。
  负贡献：Buenos Aires −$329、Madrid −$235、Shanghai −$135、Dallas −$109、
  Moscow −$90、Mexico City −$67、Milan −$32、LA −$15。仍**不做城市排除**
  （这些城市只有 4–7 个事件，且目标长期样本不支持固定黑名单）。

**风险判断：** 2× 队列仍过门，但 B 半 edge 只有 2.45c；如果前向 120h 落在
B 半这种低 edge 状态，30 天 4.0c 门会失败。不能因为七窗总值接近目标就放松；
继续等 h12 首个非零报价和真实结算。证据：
`max12_spread4_size300_robustness.json`、`size300_max12_spread4_q2_7w_queue.txt`、
`size300_max12_spread4_q5_7w_queue.txt`。

## 319. 刷新频率扫描：60s 是孤立峰值，保留 30s（2026-10-23 21:5x）

同一 spread4/size300/max12 候选，只改 quote cycle：

| cycle | 股数 | realized | edge | 正窗 | maxevent |
|---:|---:|---:|---:|---:|---:|
| 15s | 39,476 | +$1,538 | 3.90c | 6/7 | $1,000 |
| **30s（默认）** | **39,541** | **+$1,569** | **3.97c** | **6/7** | $1,002 |
| 45s | 39,748 | +$1,403 | 3.53c | 5/7 | $971 |
| 60s | 39,713 | +$1,682 | 4.24c | 6/7 | $974 |
| 90s | 39,169 | +$1,367 | 3.49c | 5/7 | $960 |

60s 虽比 30s 多 $113、edge 4.24c，但 45s/90s 都回落且正窗降到 5/7，
没有平台区；这是成交在 print 时点上的选择噪声，不是稳定的刷新优势。
**不改已预注册的 30s。** 即便用 60s 的历史结果 **+$1,682**，是同七窗目标
**+$1,494.73** 的 **112.5%**；但它是孤立峰值，不能当作稳定优势。证据：
`size300_max12_spread4_cycle15_7w_queue.txt`、
`size300_max12_spread4_cycle45_7w_queue.txt`、
`size300_max12_spread4_cycle60_7w_queue.txt`、
`size300_max12_spread4_cycle90_7w_queue.txt`。

## 320. 盘口新鲜度复核：120s 比 300s 更差，300s 不是陈旧盘口虚增（2026-10-23 21:5x）

实盘录制器约 120s 刷新一次 books，但候选允许 300s。用同候选把 `--book-age`
从 300s 收紧到 120s：

| book-age | 股数 | realized | edge | 正窗 | maxevent |
|---:|---:|---:|---:|---:|---:|
| 120s | 25,115 | +$854 | 3.40c | 5/7 | $794 |
| **300s** | **39,540** | **+$1,569** | **3.97c** | **6/7** | **$1,002** |

更严格的新鲜度门槛同时降低成交和单位 edge，说明 300s 的收益不是“拿陈旧盘口
虚增 edge”；它只是允许更多仍为正的成交。**保留 live 的 300s book-age。**
证据：`size300_max12_spread4_bookage120_7w_queue.txt`、
`capacity_sweep_spread_2026-10-23.json`。

## 321. 10-22 缺失结算是真未决，不是抓取漏单；禁止用近 0/1 价格代替（2026-10-23 21:5x）

对 10-22 缺失条件抽查 CLOB `/markets/{condition}`：例如 Qingdao 17°C 返回
`closed=False`、`active=True`、`winner=False`、`umaResolutionStatus=None`；
Cape Town 10-18 的 6 个旧条件同样 `closed=False`。价格已经接近 0/1，但这不是
官方结算，不能用价格或 mark 代替 `winner`。

当前 10-22 到期最高温覆盖仍为 **4,278/4,666 = 91.68%**：388 个缺口中 381 个
属于 10-22，另有 6 个 Cape Town 10-18、1 个 Sao Paulo 10-19。低于 95%，
第七个 live 全到期窗口继续不可计。等 CLOB 真正给出 `winner` 后再回填，
不调低覆盖门，也不把近 0/1 价格当结果。


## 324. 分期限扩展与多模型集合预报均未通过；不改变主候选（2026-10-23 23:1x）

本轮把两个“看起来能补上长期容量/目标 YES edge”的方向做了独立回放，结论都是否。

### 324.1 12–48h 分期限：六窗约 2.5c，低于现有 max12

把 `max-hours-to-end=12` 改成 `min-hours-to-end=12 / max-hours-to-end=48`，
其余保持 spread2/size100、stable3h≤3c、ladder3、全层预算、FIFO q1、300s book。
六个完全结算窗合计 **+$610 / 24,513 股 / +2.49c / 4-of-6 正**；size300 版本在
首个坏窗为 **−$158 / 6,133 股 / −2.58c**。10-20 窗只有 48.2% 结算，未计入。
分期限没有提高绝对收益，也没有保留 max12 的单位 edge，**不新增远月臂**。
证据：本轮 `/tmp/mid100_2026-10-*.txt`（命令参数已记录在本节）。

### 324.2 六模型 Previous-Runs 集合预报：Brier 仍不如市场

新增 `scripts/ensemble_forecast.py`，使用 Open-Meteo Previous-Runs 的
`previous_day1` 多模型（ECMWF/GFS/ICON/GEM/Météo-France/UKMO）而不是事后
reanalysis。49 城、10-13..22、4,278 个已结算最高温条件；其中 2,866 个能与
成交时 book 配对：

| 口径 | 集合 Brier | 市场 Brier | 差 |
|---|---:|---:|---:|
| raw（成员比例）| — | 0.07699 | 配对样本 **+0.02693**（更差）|
| Gaussian σ=1.0 | — | 0.07699 | 配对样本 **+0.01483**（更差）|

raw 在 4,278 条件上的未配对 Brier 是 0.07978；因为样本不同，不能拿它和市场
0.07699 直接比。强分歧（p−mid≥15c）的 taker 只有 **767 注 / +1.50c / +$11.47**，
八个日期中三个为负；用 maker 挂单（24h lead、12h horizon、size5）也只有
**514 fills / 2,269 股 / +0.41c**，其中 YES **−0.13c**、NO **+1.04c**，
10-20 单日为 **−6.65c**。这不是可晋级的稳定 alpha，**不接入 shadow/live**。
证据：`ensemble_day1_raw_2026-10-23.json`、`ensemble_day1_2026-10-23.json`、
`ensemble_maker_day1_2026-10-23.json`；脚本测试见
`scripts/test_ensemble_forecast.py`。

> 边界：这否掉的是当前“多模型成员比例/高斯核 + 固定 lead”实现，不等于证明
> 所有集合预报都没有价值。要重新开启，必须在未参与本轮选择的未来日期上
> 做前向 Brier 和 maker 成交双门，不能继续在同一 8 天上调阈值。

### 324.3 min_vol24 口径审计（未完成，先不改 live）

`pair_shadow_replay.py` 原先强制 `min_vol24=0`，而 live shadow 默认是 25；
本轮已给两边加可配置开关（默认保持旧行为）。用静态最新 universe vol24 跑
完整七窗，0 与 25 的成交和 P&L **逐窗完全一致**，说明该过滤在已选条件上
不 binding；但真实历史 vol24 尚未重建，**不能把它夸大成完整的 live-equivalence
证明**。后续若要做容量 A/B，必须用 snapshot 时点的 vol24，不能用最新
universe_vol 回填历史。

## 325. 关市前 3h 过滤：第一个同时提高绝对额和单位 edge 的正优化（2026-10-23 23:5x）

对候选 `max12 + spread4 + size300/100 + ladder3` 的真实 fill 做归因后，发现
**关市前 0–3h 的成交为 −2.56c/股（5,403 股）**，而 3–6h/6–9h/9–12h 分别为
**+4.01/+3.70/+6.76c**。于是只加 `--min-hours-to-end 3`，其余不变：

| 配置（七窗 10-14..20） | 股数 | realized | edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|
| 基线 min0 / 无事件上限 | 39,540 | +$1,569 | 3.97c | 6/7 | $1,002 |
| min2 / 无事件上限 | 35,687 | +$1,739 | 4.87c | 6/7 | $1,002 |
| **min3 / 无事件上限** | **34,211** | **+$1,713** | **5.01c** | **6/7** | $1,002 |
| min4 / 无事件上限 | 31,513 | +$1,561 | 4.95c | 6/7 | $1,002 |
| **min3 + cap500** | **33,011** | **+$1,724** | **5.22c** | **6/7** | **$500** |
| min3 + cap500, 2× FIFO | 24,353 | +$1,306 | 5.36c | 6/7 | $499 |
| min3 无上限, 2× FIFO | 25,565 | +$1,382 | 5.41c | 6/7 | $840 |
| min3 无上限, 5× FIFO | 14,502 | +$1,031 | 7.11c | 5/7 | $758 |

同一规则再扫 size（min3+cap500，q1）：

| size | 股数 | realized | edge | 正窗 | maxevent |
|---:|---:|---:|---:|---:|---:|
| 100 | 28,997 | +$1,537 | 5.30c | 6/7 | $497 |
| **200** | **31,566** | **+$1,791** | **5.67c** | **6/7** | **$499** |
| 300 | 33,011 | +$1,724 | 5.22c | 6/7 | $500 |
| 500 | 31,146 | +$1,713 | 5.50c | 6/7 | $496 |

size200 的 1× A/B：A **+$1,189 / 19,547 / 6.08c**，B **+$602 / 12,019 /
5.01c**；2× **+$1,397 / 23,322 / 5.99c / 6-of-7**，5× **+$890 / 12,785 /
6.96c / 5-of-7**。size200 在绝对额和单位 edge 上都略优于 size300，且 2× 仍
接近目标绝对额；但它仍来自同一七窗扫描。

同一 size200/min3/cap500 的 spread 敏感性：2c **+$692 / 10,111 股 / 6.84c**，
3c **+$1,576 / 23,533 / 6.70c**，4c **+$1,791 / 31,566 / 5.67c**；三者都
6/7 正。4c 保留为绝对收益主臂，3c 只作高 edge/低容量对照，不新增前向臂。

**late-only 对照（0–3h，7 窗）：** size5 **−$23 / 1,047 股 / −2.20c**、
size20 **−$41 / 2,110 / −1.94c**、size100 **−$227 / 4,252 / −5.34c**，
均只有 3/7 正。目标自身 0–3h 的高 edge 不能靠我们的队列/成交模型复制；
这也是 min3 过滤有效的机制之一。**不新增 late-only 卫星臂。**
证据：`lateonly_size5_7w_queue.txt`、`lateonly_size20_7w_queue.txt`、
`lateonly_size100_7w_queue.txt`。

size200/min3/cap500 的集中度（七窗 fill 明细）：226 个事件、205 个正；
最大事件 Beijing 10-17 **+$105.88 = 总利润 5.9% / 正利润 3.7%**，top5
**24.4% 总利润 / 15.1% 正利润**，过 30 天 top-event≤25% 的先验。49 城中
42 城正；最大 NYC **11.0%**，top5 **49.1%**。maxevent **$499**。这说明
改进不是单事件/单城市彩票，但仍需前向验证。

- min2/3/4 是平滑邻域，不是孤立峰值；min3+cap500 在 1×/2× 都是 6/7 正，
  2× 半样本 A/B：A **+$892 / 15,816 股 / 5.64c**，B **+$414 / 8,537 股 /
  4.85c**；1× A/B：A **+$1,099 / 20,264 / 5.42c**，B **+$625 / 12,747 /
  4.90c**。这修复了旧候选 B 半只有 2.45c 的弱点。
- 同七窗目标仍是 **+$1,494.73 / 267,354.4 股 / 0.56c**。size200 1× 的
  绝对额是目标 **119.8%**，单位 edge 约 **10.1 倍**；size300 1× 为
  **115.3%**。size200 2× 绝对额为目标的 **93.5%**、单位 edge 更高。仍不能
  称为稳定超越。
- 10-13 独立窗 min0/min3 完全相同（该日没有 0–3h 成交；+$37 / 601 股 /
  6.15c）；10-21 窗只有 55% 结算，基线 −$458、min3 −$408，方向一致但样本不完整。
- **这是在同一七窗上发现的过滤，存在选择偏差；10-21 仍为负，不能据此上真钱。**

**决定：** 新增两条独立前向臂：
`shadow_h12s4j300m3c500_8095`（与 `h12s4j300c500` 只差
`min-hours-to-end=3`）和 `shadow_h12s4j200m3c500_8095`（size200/67，
其余相同）。两者都仍用 3–12h、spread<4c、stable3c、ladder3、$7.5K、300s、
30s、事件上限 $500。120h 门槛仍为 3.83c、200 fills、$2K 买入、真实覆盖≥95%、
maxDD<25%；30 天仍为 4.0c、正 cohort≥55%、top-event≤25%。每臂按自己的首个
非零报价计时，不并入其他臂。历史 5.67c 只是预注册先验，不是 PASS。

## 326. 0.80–0.90 单独带：七窗 6.78c、独立窗 11.43c；settlement 口径下 0.90–0.95 并非坏带（2026-10-24 00:5x）

目标长期 clean single-leg NO（closed、无对侧 open 腿、6 个月）此前给出
**0.80–0.90 +3.98c / 66,547 股**、**0.90–0.95 +0.92c / 43,031 股**；
但这两个是 **realized cash**，包含目标自己的 MERGE/CONVERSION 记账，不能
直接当作持有到结算的 edge。按 `curValue − avgCost` 重算：

| 长期带 | 股数 | realized | settlement | settlement 正月份 |
|---|---:|---:|---:|---:|
| 0.80–0.90 | 66,547 | +3.98c | **+7.63c** | **6/6** |
| 0.90–0.95 | 43,031 | +0.92c | **+6.16c** | **6/6** |
| **0.80–0.95** | **109,578** | **+2.78c** | **+7.05c** | **6/6** |
| 0.95–1.00 | 26,402 | −2.90c | **+2.68c** | **6/6** |

9 月 0.80–0.90 的 realized 是 −14.05c，但 19 个条件**全部赢**，settlement
是 **+14.78c**；负 realized 是转换/MERGE 现金流，不是持有到期亏损。因此
**不能再说 0.90–0.95 是“坏带”**：两个带在结算口径下都长期为正，full
0.80–0.95 的 settlement 只比 0.80–0.90 低约 0.58c。甚至 0.95–1.00 的
settlement 也是 **+2.68c、6/6 月正**；我们不做它是容量/尾部风险选择，不是
因为该带结算为负。

本轮把当前最佳 `size200 / min3 / cap500 / spread4 / 0.80–0.95` 规则只收紧
到 0.80–0.90（`--max-leg-price 0.90`，去掉 67 股 premium 段），在同一七窗
得到：

| 规则（七窗 10-14..20） | fills | 买入 | 股数 | realized | edge | 正窗 | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.80–0.95, size200/67 | 1,212 | $25,478 | 31,566 | +$1,791 | 5.67c | 6/7 | $499 |
| **0.80–0.90, size200** | **538** | **$14,788** | **18,400** | **+$1,248** | **6.78c** | **6/7** | **$499** |

差异（0.90–0.95 premium 段）为 13,166 股 / +$543 / **4.12c**；所以本地
七窗和长期 settlement 先验都不支持把 0.90–0.95 当负贡献。0.80–0.90 的
本地单位 edge 更高，但绝对额只有目标的 83.5%，不能替代 full-band 容量主臂。

同一 0.80–0.90/size200 规则的 FIFO 队列压力：

| 队列倍数 | fills | 买入 | 股数 | realized | edge | 正窗 |
|---|---:|---:|---:|---:|---:|---:|
| 1× | 538 | $14,788 | 18,400 | +$1,248 | 6.78c | 6/7 |
| **2×** | **356** | **$11,091** | **13,452** | **+$884** | **6.57c** | **5/7** |
| 5× | 176 | $6,852 | 8,114 | +$542 | 6.68c | 4/7 |

2× 仍显著高于 3.83c/4.0c 门，绝对额下降到目标的 59%；5× 的单位 edge
没崩，但七窗只有 176 笔，按 120h 折算不足 200 笔门槛。**edge 对队列
不敏感，容量对队列敏感**；前向首先看真实成交率/笔数，其次才看单位 edge。

**真正独立的样本外窗口**（10-13 14:08Z→10-14 12Z，未参与七窗筛选）：

| 规则 | fills | 股数 | realized | edge | 事件 |
|---|---:|---:|---:|---:|---:|
| 0.80–0.95, size200/67 | 18 | 456 | +$40 | 8.77c | 8/8 正 |
| **0.80–0.90, size200** | **11** | **420** | **+$48** | **11.43c** | **3/3 正** |

方向与额度都很小，不能单独证明：3 个事件里 Seattle 一个就贡献 **$45.16 /
$48.02 = 94.0%**；这不是稳定的样本外胜利，只能算弱支持。但它不是七窗内的
选择结果，且与目标长期的 0.80–0.90 settlement 强带一致。**决定：** 在首个非零报价
（预计 08:00 CST）之前新增
`shadow_h12s4j200m3c500_8090`，只改 `max-leg-price=0.90`、不再设 premium；
其余仍是 3–12h、spread<4c、stable3c、ladder3、$7.5K、300s、30s、事件上限
$500。它与 full-band size200 独立判定，门槛不变（120h 3.83c/200 fills/$2K/
真实覆盖≥95%/maxDD<25%；30 天 4.0c/正 cohort≥55%/top-event≤25%）。

证据：`size200_m3c500_8090_7w_queue.txt`、
`prewindow_1013_size200_m3c500_8090_queue.txt`、
`prewindow_1013_size200_m3c500_8090_fill.json`、
`band8090_2026-10-24.json`、`target_band_settlement_2026-10-24.json`。
七窗仍是在同一七天上做的收紧，不是前向 PASS；
10-21/10-22 的未完整结算继续不计入。

**数据口径更正：** 10-22 expiry cohort 当前只有 **138/519 = 26.6%** 真实
结算；此前常被引用的 **4,278/4,666 = 91.68%** 是所有已到期 cohort 的合计
覆盖率，不是 10-22 单日覆盖率。下一次刷新必须按单 cohort 检查，不能用
aggregate 数字启动第八窗。

## 327. 目标账本不能把 realized 与“假设持有”直接相加或相减（2026-10-24 01:0x）

进一步把 `target_closed` 的最终现金流与 `curValue − avgCost` 的持有反事实
逐条件拆开，发现两者在结构层面差得很大：

| closed-only 结构 | 股数 | actual cash | raw settlement | 差额 |
|---|---:|---:|---:|---:|
| paired | 2,778,726 | +$169,133 | +$95,068 | +$74,066 |
| yes_only | 811,739 | −$38,857 | −$35,982 | −$2,875 |
| **no_only** | **792,728** | **−$84,087** | **+$148,520** | **−$232,607** |
| all | 4,383,194 | +$46,189 | +$207,606 | −$161,417 |

- 这 **不是** 说“只要一直持有就能多赚 $161K”。目标的 **CONVERSION** 会把
  相邻桶的 NO 价值搬到别的条件/腿，`no_only` 的 realized 与 raw settlement
  不是同一批可独立持有的现金流；按单条件相加会重复或错配价值。
- open-only 的 raw 是 mark，不是最终结算，更不能当 realized。open-only
  yes_only 的 actual mark −$10,332 / raw mark −$150,659 只是盯市差异。
- 可用的结论只有一条：**目标的 realized cash 被自己的 MERGE/CONVERSION
  现金流显著压低，不能拿它当“持有到期 carry”的先验。** clean single-leg
  NO 的 settlement（0.80–0.90 +7.63c、0.90–0.95 +6.16c、0.80–0.95
  +7.05c）是更接近我们策略的描述性上界，但也不是 capital-feasible replay。
- 因此当前策略的比较基准应是 **settlement edge + 我们的真实成交/队列**，
  不是目标的 realized（+3.98c / +0.92c），也不是 naive raw（+$207K）。

证据：`target_accounting_2026-10-24.json`、
`target_band_settlement_2026-10-24.json`。仍 **NO-GO**；所有前向门槛不变。

## 328. 长期 30 天风险：bootstrap 全正，但重叠 30 天窗口的 p05 低于 4.0c 门（2026-10-24 00:5x）

把 `target_longterm_risk.py` 增加 `--basis settlement` 与 `--json` 后，用目标
长期 clean single-leg NO 的 **settlement** 分布，按我们本地回放的真实日股数
（0.80–0.90 约 2,630 股/天；0.90–0.95 增量约 1,880；full 0.80–0.95 约
4,510）做 30 天风险：

| 带 | 日股数 | settle | 30d rolling 中位 | p05 | 最差 | 独立日 bootstrap 中位 | p05 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.80–0.90 | 2,630 | 7.62c | **8.26c** | **2.52c** | **1.64c** | $7,453 | $4,341 |
| 0.90–0.95 | 1,880 | 6.16c | **6.72c** | **3.72c** | **3.10c** | $3,520 | $2,551 |
| **0.80–0.95** | **4,510** | **7.05c** | **7.77c** | **2.35c** | **1.63c** | **$10,633** | **$6,734** |

- 独立日 bootstrap 的 p05 看起来很高（full band +$6.7K/30d），但它把每天
  当成独立抽样，**低估了 regime/序列相关**。真实重叠 30 天窗口的最差
  1.63c、p05 2.35c；按 4,510 股/天折算只有 **约 $2.2K/$3.2K**，低于
  4.0c 的 30 天门。
- 0.90–0.95 的 rolling 更稳：p05 3.72c、最差 3.10c；这再次否定“高带是
  坏带”的旧 realized 结论，但它的容量也最小。
- 这不改变“长期均值为正”，但明确说明 **不能用长期均值替代 30 天 gate**。
  30 天 4.0c、正 cohort≥55%、top-event≤25% 继续保留；长均值再高，某个
  30 天窗口仍可能不过门。
- bootstrap 仍不是 fill-feasible；它假设我们的日股数按目标-like 价格成交，
  不含队列/逆向选择。当前 7 窗 5.67–6.78c 是另一层证据，必须由前向裁决。

证据：`risk_8090_localpace_2026-10-24.json`、
`risk_9095_diffpace_2026-10-24.json`、`risk_8095_localpace_2026-10-24.json`、
`risk_summary_2026-10-24.json`。仍 **NO-GO**。

## 329. 0.95–1.00 的 settlement 正 edge 不能迁移到我们的队列：67 股小仓也否决（2026-10-24 01:0x）

目标长期 clean NO 0.95–1.00 的 settlement 是 **+2.68c / 26,402 股 / 6-of-6
月正**，所以做了一个单变量回放：在 full-band size200/min3/cap500 上只把
`max-leg-price` 从 0.95 放到 1.00，让 0.95–1.00 也以 67 股 premium 小仓报价。

| 配置（七窗 10-14..20） | fills | 买入 | 股数 | realized | edge | 正窗 | unresolved |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.80–0.95, size200/67（基线） | 1,212 | $25,478 | 31,566 | +$1,791 | 5.67c | 6/7 | $0 |
| **加 0.95–1.00 @67** | **1,542** | **$30,222** | **37,452** | **+$1,619** | **4.32c** | **5/7** | **$70** |

即使 10-17 的 $70 unresolved 全部按赢结算，也只有 **+$1,689 / 4.51c**，
仍低于基线；正窗从 6/7 掉到 5/7。说明目标的 0.95–1.00 结算正 edge 在
**我们的 maker 队列/逆向选择/尾险**下不成立，不能为了增加名义额去加。
**决定：不新增 0.95–1.00 前向臂。**
证据：`size200_m3c500_8095100_67_7w_queue.txt`、
`exp_095_100_2026-10-24.json`。

## 330. 0.90–0.95 premium 67→100：成交更多但利润更低，保留 67（2026-10-24 01:1x）

目标 0.90–0.95 的长期 settlement 是 +6.16c，因此做单变量 A/B：低带
0.80–0.90 保持 200 股，只把 0.90–0.95 的 premium 从 67 提到 100。

| 配置（七窗） | fills | 买入 | 股数 | realized | edge | 正窗 |
|---|---:|---:|---:|---:|---:|---:|
| **premium 67（主臂）** | 1,212 | $25,478 | 31,566 | **+$1,791** | **5.67c** | 6/7 |
| premium 100 | 1,217 | $26,008 | 32,170 | +$1,741 | 5.41c | 6/7 |

多出 604 股 / $530 买入，但 realized **少 $50**、单位 edge 低 0.26c，正窗
没有改善。**保留 67。** 这说明长期高带正 edge 不等于应该放大高带；资金
占用/队列/成交价会吃掉增量。证据：`size200_m3c500_premium100_7w_queue.txt`、
`exp_premium100_2026-10-24.json`。

## 331. 窄带 0.80–0.90 的容量点仍是 size200，size300 不改善（2026-10-24 01:1x）

同一 0.80–0.90/min3/cap500 规则把 size 从 200 提到 300：

| 配置（七窗） | fills | 买入 | 股数 | realized | edge | 正窗 |
|---|---:|---:|---:|---:|---:|---:|
| **size200（前向臂）** | 538 | $14,788 | 18,400 | **+$1,248** | **6.78c** | 6/7 |
| size300 | 540 | $15,394 | 19,109 | +$1,195 | 6.25c | 6/7 |

只多 709 股 / $606 买入，realized 反而少 $53、edge 低 0.53c。窄带容量点
确认在 **200**；不新增/修改前向臂。证据：`size300_m3c500_8090_7w_queue.txt`、
`exp_8090_size300_2026-10-24.json`。

## 332. 扩样到 43 个活动窗：0–12h 的强 edge 跨月稳定，max12/min3 方向确认（2026-10-24 01:2x）

新增四个独立 24h 活动窗（6/25、8/25、9/25、10/05），活动样本扩到 **43 个
文件 / 2,858 笔 / 17,190 股**。目标 clean NO 的 settlement edge：

| 带 | 0–3h | 3–6h | 6–12h | 12–24h | 24–48h | 48h+ |
|---|---:|---:|---:|---:|---:|---:|
| **0.80–0.90** | **+15.01** | **+14.78** | **+13.47** | +3.81 | +6.18 | +2.84 |
| 0.90–0.95 | +6.61 | +7.22 | +7.51 | +4.85 | +7.22 | −0.57 |
| 0.95–1.00 | +3.73 | +4.22 | +3.47 | +2.24 | +3.71 | +3.77 |

- 0.80–0.90 的 0–12h 在 5/6/7/8/9/10 月分别为 **+17.13/+9.06/+1.82/
  +12.35/+14.98/+14.28c**，全部为正；0.90–0.95 也全部为正。
- 0.90–0.95 的 48h+ 是唯一负桶（−0.57c，545 股），支持 **max12**。
- 0.95–1.00 在活动样本仍为正但很薄（0–12h +3.5～4.2c）；我们同一七窗的
  单变量回放仍否决（§329），所以“目标 settlement 正”不等于“我们的队列可做”。
- 目标 **10–20 股成交**的 edge 是 −0.83c（129 笔/1,583 股），而 5–10 股是
  +7.77c；这是目标自己的执行结构，不是我们 size200 的直接证据。我们 10-16
  好窗的 100+ 股成交仍 +5.64c，但 10-14 坏窗的 50–100/100+ 为 −25.89/−14.95c，
  说明大额成交的 regime 风险真实存在，不能只看总 edge。

证据：`expanded_activity_2026-10-24.json`、
`target_regime_expanded_2026-10-24.txt`。仍 **NO-GO**，不改前向臂。

## 333. 七窗 fill-size 聚合：大额成交不毒，size200 保留（2026-10-24 01:2x）

把七窗 full-band size200/67 的 fill log 聚合成 NO-only 条件（排除有任何 YES
成交的条件），按单笔成交股数拆 settlement edge：

| 成交股数 | n | 股数 | edge | 胜率 |
|---|---:|---:|---:|---:|
| <5 | 88 | 218 | +7.76c | 95.8% |
| 5–10 | 113 | 740 | +5.31c | 93.4% |
| 10–20 | 136 | 1,834 | +5.53c | 94.6% |
| 20–50 | 172 | 5,286 | +5.56c | 94.2% |
| **50–100** | 99 | 6,585 | **+6.34c** | 96.0% |
| **100+** | 32 | 5,130 | **+6.60c** | 90.6% |

- 大额成交没有结构性变毒；10-14 坏窗的 50–100/100+ 为负，但七窗聚合仍
  正，属于 regime 方差而不是全样本容量失效。
- 目标自己的 10–20 股活动成交为 −0.83c（§332），但那是目标执行，不是我们
  size200 的队列；两者不能混为一谈。
- 结论：**size200 保留**；前向重点监控大额成交在坏 regime 的集中度，不因为
  单日坏窗把 size 砍回 100。

证据：`fill_size_7w_2026-10-24.json`。仍 **NO-GO**。

## 334. 活动样本 event-cluster bootstrap：0.80–0.90 的 0–12h 显著，12h+ CI 跨零（2026-10-24 01:2x）

对 43 个活动窗的 clean single-leg NO 成交按 **city-date event** 聚类
bootstrap（10,000 次，避免同事件桶相关被当独立）：

| 带 | 时距 | events | 股数 | edge | 95% CI | P(edge≤0) |
|---|---|---:|---:|---:|---:|---:|
| **0.80–0.90** | **0–12h** | 33 | 627 | **+14.17c** | **[+13.34,+15.18]** | **0.000** |
| 0.80–0.90 | 12h+ | 202 | 5,264 | +4.70c | **[−0.93,+9.59]** | 0.048 |
| 0.90–0.95 | 0–12h | 29 | 479 | +7.30c | [+6.85,+7.77] | 0.000 |
| 0.90–0.95 | 12h+ | 150 | 3,519 | +5.39c | [+2.40,+7.46] | 0.001 |
| 0.95–1.00 | 0–12h | 24 | 309 | +3.81c | [+3.48,+4.14] | 0.000 |
| 0.95–1.00 | 12h+ | 115 | 3,582 | +3.31c | [+1.89,+4.01] | 0.000 |

- 0.80–0.90 的 0–12h 强 edge 是统计显著的，但它来自目标自己的 maker 流；
  我们的 late-only taker/queue 回放仍是负的，所以 **max12/min3 是适应我们的
  队列，不是证明能复制目标的近月成交**。
- 0.80–0.90 的 12h+ CI 跨零，反过来支持 max12 截断。
- 0.90–0.95 在 0–12h 和 12h+ 都显著正，不应再说它是坏带。
- 0.95–1.00 的 target edge 虽显著但薄；我们的本地队列仍否决加入（§329）。

证据：`activity_lead_ci_2026-10-24.json`。仍 **NO-GO**。

## 335. 结算口径复核：closed `curPrice` 中间值不是赔付；strict 0/1 过滤后长期结论不变（2026-10-24 09:4x）

复核发现，`data/target_closed.jsonl` 的 `curPrice` 绝大多数是最终 0/1
（clean NO 4,144 个条件中 4,114 个确切为 0 或 1），但仍有 **30 个条件 /
659 股**停在 0 与 1 之间。它们要么是提前卖出后关闭，要么是当前尚未真正
结算；把 `shares * curPrice` 当赔付会混入 live mark。按“只接受确切 0/1”
重算：

| 带 | 全部 clean NO | 严格 0/1 | settlement | 30d 滚动 p05 / 最差 |
|---|---:|---:|---:|---:|
| 0.80–0.90 | 1,317 / 66,553 | **1,314 / 66,503** | **+7.62c** | 2.51c / 1.64c |
| 0.90–0.95 | 907 / 42,984 | **901 / 42,916** | **+6.17c** | 3.67c / 3.10c |
| 0.80–0.95 | 2,224 / 109,538 | **2,215 / 109,419** | **+7.05c** | 2.31c / 1.63c |
| 0.95–1.00 | 730 / 26,387 | **720 / 26,088** | **+2.69c** | — |

- 与旧口径相比，各带 settlement edge 只变 **0.00–0.01c**；核心结论不变。
- 旧 full-band 30d 重叠窗 p05 2.35c 修正为 **2.31c**，最差仍 **1.63c**，
  继续低于 4.0c 门；**不放宽 30 天门**。
- `scripts/target_longterm_risk.py --basis settlement` 现默认拒绝非 0/1；
  `--include-unresolved` 仅用于显式敏感性检查。新增回归
  `test_settlement_basis_rejects_nonfinal_marks`，全量 **176 passed**。

证据：`risk_8090_strict_2026-10-24.json`、`risk_8095_strict_2026-10-24.json`、
`risk_9095_strict_2026-10-24.json`。仍 **NO-GO**。

## 336. 报价边界重复成交：同一秒的旧/新区间被双计；已修复并修账（2026-10-24 09:5x）

`h8l3f50_8095` 在 2026-10-24 08:38:20 CST 出现一组重复 fill：同一 print
`BUY YES 100 @0.071`（对应我方 NO bid 0.929）同时命中了旧报价区间
（`t0=1792802000, t1=1792802030`）和新报价区间
（`t0=1792802030, t1=null`），各记 25 股。状态因此多记 **25 股 /
$23.225**。`ledger_audit` 的“real mismatch=0”不能发现它，因为事件与状态
自洽地都包含了两笔。

根因是 `shadow.process_prints()` 用闭区间 `[t0,t1]`，而换价时旧区间
`t1` 恰好等于新区间 `t0`。已改为半开区间 **`[t0,t1)`**：边界秒只归新报价。
新增 `test_shadow_boundary.py` 覆盖边界秒和前 1 秒两种情况；全量
**176 passed**。

修复动作：

- 备份 `events.jsonl` / `state.json` 到 `.bak_boundary_20261024T0145Z`；
- 删除旧区间那一笔 25 股，保留新报价那一笔，同步恢复 cash / no_cost /
  fills_count / ev_size；
- 复跑 `ledger_audit`：**0 real mismatch, 0 stale, 0 dup**；
- 13 个正式前向臂（7 h12 + 6 forward3）全部用修复版重启，每个臂仅一个
  进程、心跳新鲜；官方起点不变（h12 `2026-10-24T00:00:34Z`，forward3
  `2026-10-23T12:30:00Z`）。重启造成不足 1 分钟的报价中断，已记录，不重置
  样本年龄。

这不是策略 alpha，而是**样本正确性修复**；在此之前的 forward3 早期读数
只有 h8l3f50 多计 25 股，修复后本节后续表格均使用修账后的数。

## 337. forward3 专用 gate 与 13.4h 早期读数：旧 `forward_gate.py` 会漏臂并误报（2026-10-24 09:5x）

发现旧 `scripts/forward_gate.py` 使用历史硬编码的 pair/favourite 候选，
**不读取 `data/forward3/start.json`**。它既漏掉 forward3 六臂，又可能因
老臂 age 足够而打印 PASS；不能用于 forward3 或 h12。已加显著 LEGACY 警告，
并新增 `scripts/forward3_gate.py`：读取 forward3 的 `since_utc`，对六臂逐一
使用 carry 门（3.83c / 200 fills / $2K / 30d 4.0c）。

forward3 在 **13.4h** 的早期读数（不是最终判定；全部未到 120h）：

| arm | fills | buy$ | realized$ | c/sh | eq_mkt | maxinv | maxDD | open$ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `h8l3j20_8095` | 240 | 1,569 | +8.50 | 0.40 | −8.58 | 1,419 | 86.15 | 1,204 |
| `h8l3j100_8095` | 233 | 3,914 | +10.31 | 0.21 | −83.09 | 3,954 | 237.92 | 3,484 |
| `h8tier_8090_9095` | 235 | 4,781 | +9.60 | 0.17 | −108.77 | 4,915 | 246.94 | 4,366 |
| `h8l3f100_8095` | 244 | 4,128 | +9.74 | 0.19 | −92.21 | 4,203 | 230.95 | 3,712 |
| `h8l3f50_8095` | 257 | 2,990 | +10.55 | 0.28 | −42.08 | 2,890 | 165.57 | 2,529 |
| `h8l3f20_8095` | 250 | 1,625 | +7.29 | 0.33 | −11.22 | 1,526 | 85.87 | 1,307 |

`realized` 均为正，但 `eq_mkt` 全为负，主要是未结算库存按中价盯市；这正是
120h 硬门要求 eq_mkt>0、不能只看 realized 的原因。`FAIL:eq/unit` 是早期
标签，不是最终失败。`forward3_gate.py` dry-run 当前 `due=none`；120h 到期
**2026-10-28T12:30:00Z**，30 天到期 **2026-11-22T12:30:00Z**。

证据：`data/forward3/gate/checkpoint_2026-10-24T0155Z.txt`。仍 **NO-GO**。

## 338. queue 口径修正：历史 +$1,791 是 q1，不是 no-queue；新增 queue 前向臂（2026-10-24 10:1x）

此前七窗的历史命令和 live shadow 有一个关键差异：`pair_shadow_replay.py`
的 +$1,791 候选使用 **`--queue --queue-mult 1 --sticky`**，即 print 必须先吃掉
quote 时 touch 深度的 FIFO queue；live `shadow.py` 一直**忽略 queue**，只按触价
即成交。这个差异不是小数点级别：

| 窗口 | q1 fills / 股数 / realized | no-queue fills / 股数 / realized |
|---|---:|---:|
| 10-15T12Z→16T12Z | 210 / 5,787 / **+$453（7.83c）** | 448 / 10,143 / **+$533（5.25c）** |
| 10-16T12Z→17T12Z | 231 / 7,098 / **+$541（7.62c）** | 420 / 11,050 / **+$667（6.04c）** |

- q1 两窗逐项复现原始 fillgen（210/5,787/+$453 与 231/7,098/+$541），
  所以历史 +$1,791 / 31,566 股 / 5.67c 本身没有错；它一直是 **q1**。
- 修正 loader 后重跑完整七窗 q1：**1,212 fills / 31,561 股 / +$1,792 /
  5.68c**，与旧 +$1,791 / 31,566 / 5.67c 在舍入内一致。逐窗见
  `size200_m3c500_7w_q1_verify_2026-10-24.txt`。
- 同一 loader/allow-list 的队列压力复核：

| 队列 | fills | 股数 | realized | 单位 edge | maxinv |
|---|---:|---:|---:|---:|---:|
| **q1** | 1,212 | 31,561 | +$1,792 | **5.68c** | $5,305 |
| q2 | 802 | 23,333 | +$1,398 | **5.99c** | $4,459 |
| q5 | 373 | 12,792 | +$891 | **6.97c** | $3,067 |

  q2/q5 与旧压力结果一致（旧 q2 +$1,397/23,322/5.99c、q5 +$890/12,785/6.96c）。
  队列越深，单位 edge 越高（低质量成交被过滤），但绝对容量下降；q5 的
  120h 折算约 266 fills，仍高于 200 门但没有厚余量。**门槛不降，live 仍以 q1 臂为准。**
- no-queue 把 fills/股数放大约 2 倍，绝对额更高，但单位 edge 更低。七条原始
  h12 臂没有 queue 模型，因此只能当 **upper bound**，不能单独据此上真钱。
- 同时修复 `fill_model.load_prints()` 的去重键：加入 wallet 后 unique prints
  从 604,613 增至 608,134（+0.58%），恢复 3,474 条同价同量但不同钱包的真实
  成交；q1 在 10-16 仍精确为 231/7,098/+$541，历史结论未被改写。

**新预注册 A/B：** `shadow_h12q200m3c500_8095`，与 s200m3c500 完全相同，
额外加 `--queue --queue-mult 1 --sticky`。首个非零报价
**2026-10-24T02:09:43Z**（10:09:43 CST）；120h 到 **2026-10-29T02:09:43Z**，
30 天到 **2026-11-23T02:09:43Z**。它与原始七臂独立判定；原始七臂继续提供
upper-bound/成交节奏对照。**live 前必须以 queue 臂（或真实 probe）通过为准，
no-queue 臂单独 PASS 不够。** 门槛不变，仍 **NO-GO、不碰真钱**。

首个 live queue 对照（10:14 CST）：Istanbul 10-24 16C NO @0.81，quote 时
`q_bid_sz=70`。先到的 **50 股** print 只消耗 queue、不成交；随后 **34.9 股**
print 再消耗剩余 20 股 queue，queue 臂最终成交 **14.9 股**。no-queue 臂在
这两个 print 上分别成交 50/34.9 股。账本 audit 仍为 0 mismatch/0 dup。单笔
不是绩效结论，但证明 queue 逻辑确实在 live 生效。

证据：`queue_vs_noqueue_2026-10-24.txt`、
`size200_m3c500_7w_q1_verify_2026-10-24.txt`、
`size200_m3c500_queue_stress_verify_2026-10-24.txt`。

## 339. q1 与目标同七窗对齐：总利润 119.9%，但只有 3/7 天领先，不能称稳定超越（2026-10-24 10:3x）

把 q1 的逐窗 `realized_total` 与目标活动文件按**精确开始日**重新配对
（我方 10-14..20，目标文件 10-15..21），而不是拿 no-queue 结果或错位一天比较：

| 指标 | 我方 q1 | 目标全账本 | 比例 |
|---|---:|---:|---:|
| realized | **+$1,791.96** | **+$1,494.73** | **119.9%** |
| 股数 | 31,565.6 | 267,354.4 | 11.8% |
| 单位 edge | **5.68c** | 0.56c | 10.1x |

- 逐日看，我方只有 **3/7 天**绝对额高于目标；10-14 是最差日 **−$192.79
  vs 目标 +$226.46**。逐日配对差（我方−目标）均值 **+$42.46**、标准差
  **$255.71**、t=**0.44**；按日 bootstrap 95% 区间 **−$773.86 到 +$1,298.01**、
  P(总差>0)=**67.8%**。因此 **119.9% 不是统计上稳定的超越**，只是有利的
  七窗点估计。
- 目标数字是它的**全账本**（YES+NO+配对+裸腿），我方是 NO-only；股数/单位
  edge 不能当成同策略同容量。该比较只能回答“同日期绝对利润是否接近”，
  不能证明长期或风险调整后超越。
- 结论不变：q1 是当前唯一有成交模型的候选；必须等 queue 臂 120h/30 天前向，
  并保留“不能用 no-queue 单独 PASS 上真钱”的限制。
- 风险参考（**样本内，不是前向预测**）：对 q1 七个窗口的日 realized/shares
  做 20,000 次 30 天按日 bootstrap，总利润中位 **+$7,721**、p05 **+$5,643**、
  p01 **+$4,663**；单位 edge p05 **4.14c**，没有负样本。只有 7 天且假设日间
  独立，远弱于目标 30 天重叠窗的 p05 **2.31c**；30 天 4.0c 门不因此下调。

复现：`python3 scripts/compare_target_windows.py --ours
data/research/end_horizon/size200_m3c500_q1_windows_2026-10-24.json --days
2026-10-14,2026-10-15,2026-10-16,2026-10-17,2026-10-18,2026-10-19,2026-10-20
--json-out data/research/end_horizon/target_alignment_q1_7w_2026-10-24.json`。
证据：`target_alignment_q1_7w_2026-10-24.txt`、`.json`。

## 340. 正式前向环境收敛：停 76 个旧影子臂并修复 sweeper 熔断空转（2026-10-24 10:4x）

本地同时跑着 **90 个 shadow 进程**。旧实验臂 76 个占约 **42% CPU、35% 内存**，
并且每个 cycle 都扫描多 GB tape；10:28:07–10:30:33 CST 正式臂出现约
**135 秒的全员报价停顿**，随后恢复。正式进程 PID 和 `start.json` 起点均未改变。
这次停顿与本地高负载同时发生，但**没有证明因果**：也可能是上游 CLOB/代理
的周期性延迟。清理只移除了一个确定的本地负载源。

- `watchdog.py` 新增 `ACTIVE_DAEMONS`：只监督 7 个必要数据服务和 14 条正式
  前向臂（6 条 forward3 + 8 条 h12）。历史定义仍保留在 `PROCS`，需要时用
  `--all-arms` 恢复全部监督。清理后 shadow 进程 **90→14**，load average
  从 5.0/9.6/9.7 降到 2.2/4.8/7.3，空闲页从约 5.7 万升到 38.6 万。
- 发现 `sweeper.py` 在 `pmlib` 熔断打开时会 0 秒空转：每次 fetch 立即返回
  None，外层循环约 2 分钟跑了 20,889 个 "0s/+0" cycle，刷爆日志并持续吃 CPU。
  修复：新增 `cycle_delay()`，每轮至少睡 **5s**；熔断打开时睡满剩余冷却期
  （当前 120s）。新增 `scripts/test_sweeper_backoff.py`。
- watchdog 于 10:35 CST 以新代码重启（pid 74273）；sweeper 于 10:38 CST
  重启（pid 89905），重新 seeded 10,533 条 6h 内 print。14 条正式臂的
  ledger audit 全部 **OK**（0 real mismatch / 0 stale replay / 0 duplicate
  fill group）；证据 `data/forward_h12/checkpoints/ledger_audit_after_prune_2026-10-24.txt`。
- 新增 `scripts/quote_continuity.py`。清理前 14h 内每个正式臂有 **13–14 次
  ≥90s 的 cycle 断档**，单臂合计约 **1,265–2,073s**；queue 臂自 10:09 启动到
  10:55 只有 10:28 那一次 **133s**。10:35 清理后到 10:55 没有新增断档，但观察
  窗口太短，不能宣称根因已修复。注意 recorder 的 books 写入本来就是
  **120–160s 一轮**，不能把它的正常间隔当成停摆。
- 从 **10:57 CST** 起，watchdog 把 14 条正式臂的 `heartbeat.txt` 变更归档到
  `data/forward_h12/heartbeats/<arm>.jsonl`（epoch、mtime、cycle、原行），
  用于剩余前向窗口的分钟级断档审计；它不是绩效数据，也不改门禁。归档不追溯
  10:57 之前，过去部分仍以 log 审计为准。
- **数据连续性 caveat：** 这 135 秒的盘口缺口不回填、不重算起点；它只影响
  这段时间的报价/成交样本，不改变历史 fill 账本。若前向窗口内再次出现分钟级
  停顿，必须记录而不是当成策略亏损或收益。

这不是策略绩效结论；q1 的 120h/30 天门禁仍按原时间执行。

## 341. 全事件结构套利严格复扫：无可执行 edge，关闭 §207 的未决问题（2026-10-24 10:5x）

用 Gamma 按到期日拉取 **929 个温度事件**的完整桶清单，再要求盘口在同一
5 分钟快照里覆盖该事件**全部桶**，扫描 10-14..10-22（4,289,799 条 books、
2,639,180 条天气 book、5,307 个完整事件快照）：

| 机会 | 正 edge 快照 | 毛收益 | 可买股数 |
|---|---:|---:|---:|
| 买全事件 YES（成本< $1） | 9 | **$0.14** | 156.2 |
| 买全事件 NO（成本< N−1） | 135 | **$9.69** | 14,084.5 |
| 同条件同时买 YES+NO 再 merge | **0** | **$0** | 0 |

- 这是**毛** top-of-book 数字，已按最小 ask size 截断；单事件最大 NO edge 只有
  4.0c、5.7 股，最大 YES edge 2.7c、2.7 股，远不足以覆盖 11 腿执行/延迟/费用。
  再加 **1c/股**费用后，三类机会全部归零。
- 首轮非严格扫描曾报 Karachi +54.5c、Madrid +88c 的假机会；Gamma 显示两事件
  各有 **11 桶**，而 universe 只录到 6/5 桶，缺失桶不能假定价格为 0。严格桶集合
  后它们消失。**以后做事件套利必须用完整事件清单，不能用 universe 并集当全集。**
- 5,307 个完整快照只占全部事件快照的少部分，因为 recorder 只订阅有活跃量的桶；
  因此这不是“全市场绝对不存在套利”的证明，但**可观测、可同时成交的样本里没有
  可用策略**。不新增前向臂，也不把事件套利并入 NO carry。

复现：`scripts/cache_weather_events.py`、`scripts/event_arb_scan.py`；证据
`weather_event_members_1014_1022.json`、`event_arb_strict_1014_1022_2026-10-24.txt/.json`、
`event_arb_strict_fee1_1014_1022_2026-10-24.txt/.json`。

## 342. 高 mid 事件桶基线补完：taker 全负，maker 不跨 lead 稳定，关闭 §299 线索（2026-10-24 11:0x）

§299 的高 mid 基线只有两天 3 注样本，本轮用 929 个完整事件补齐。两种口径：

- **严格**：要求同一 5 分钟快照覆盖 Gamma 全部桶；只有 57 个事件/lead 候选。
- **可交易**：至少 5 个实际被 recorder 跟踪的桶，选其中最高 YES mid；1,288 个候选。

可交易口径按到期 cohort 去重到每个事件/lead 一个候选：

| lead | n | 胜率 | 均价/mid | taker @ask | maker @bid | 事件聚类 95% CI(taker) |
|---:|---:|---:|---:|---:|---:|---:|
| 1h | 175 | 41.7% | 0.463 / 0.430 | **−4.59c** | +1.94c | [−10.72, +1.22] |
| 3h | 173 | 43.9% | 0.465 / 0.435 | **−2.54c** | +3.43c | [−8.74, +3.62] |
| 6h | 225 | 36.9% | 0.442 / 0.408 | **−7.33c** | −0.59c | [−12.26, −2.42] |
| 12h | 298 | 41.6% | 0.451 / 0.432 | **−3.51c** | +0.27c | [−7.95, +1.00] |
| 24h | 345 | 45.2% | 0.452 / 0.439 | **−0.00c** | +2.67c | [−4.35, +4.34] |
| 48h | 72 | 40.3% | 0.434 / 0.415 | **−3.14c** | +0.78c | [−12.32, +6.22] |

- **taker 在所有 lead 都不赚钱**；maker @bid 的 1h/3h/24h 正收益在事件聚类
  CI 下都跨零，6h 直接为负，12h/48h 接近零。没有可迁移到前向的稳定 edge。
- 严格全桶口径只有 57 个候选，3h/6h 为明显负、其余样本不足，不能给出正结论。
- 这与 §299 的机制一致：目标不是“买每个事件最高 mid 的桶”，它的优势是
  分钟级 fair value + maker 队列。**不新增高 mid YES 臂，关闭这条线索。**

复现：`scripts/highmid_baseline.py`；证据
`highmid_tracked_2026-10-24.txt/.json`、`highmid_baseline_2026-10-24.txt/.json`。

## 343. 队列深度：目标自己的 NO 流不靠薄队列；我方 cap100 七窗 +$1,837 / 6.32c / 7-of-7（2026-10-24 11:4x）

目标地址的优势有一半被归因于 maker 队列位置，因此本轮补测两个问题：
目标自己的 NO 成交是否集中在薄队列，以及我们的 q1 是否应跳过深队列。

### 343.1 目标自身：NO 成交绝大多数属于配对，不是干净 carry

把目标 10-15..20 的 24h 活动窗中的 highest-temperature NO BUY 0.80–0.95
对齐到成交前 ≤900s 的 book，并用目标 closed/open 账本识别同条件是否还有
YES 腿：

- **8,401 笔 / 43,686 股 / 951 个条件**；6,510 笔有可用 book。
- 其中 **8,265 笔在目标同时持有 YES 的条件里**，真正“只有 NO”的成交只有
  123 笔 / 659 股（−14.52c，样本太小）。目标近端 NO 流主要是配对引擎，
  不能把这批成交当成干净 NO carry 的深度证据。
- 全部 NO 成交按成交时 touch depth 分桶：`<20` 股 **+3.78c**（24,539 股）、
  `20–50` **+2.63c**（5,472 股）、`50–100` **+0.18c**（2,057 股）、
  `100–250` **+2.54c**（1,637 股）、`250+` **+5.64c**（423 股）。
  没有单调关系；薄队列不是目标 edge 的唯一来源，不能用“只做薄队列”解释目标。

复现：`scripts/target_depth_edge.py`；证据
`target_depth_edge_2026-10-24.txt/.json`。

### 343.2 我方 q1：cap100 是第一个同时改善绝对额、单位 edge 和正窗数的执行过滤

在 q1（size200 / premium67 / min3 / max12 / spread4 / cap500 / queue1+sticky）
上只加一个执行过滤：**如果报价要 join 当前 touch，且 touch 记录的前置深度
> N 股，则跳过该腿**；improve 到 touch 上方的新价队列为空，不受影响。七个完整
窗口 10-14..20，相同 universe、结算和队列模型：

| touch depth cap | fills | 买入 | 股数 | realized | edge | 正窗 | maxinv |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 无上限（q1 基线） | 1,212 | $25,482 | 31,561 | +$1,792 | 5.68c | 6/7 | $5,305 |
| 25 | 906 | $17,938 | 21,499 | +$1,165 | 5.42c | 6/7 | $3,632 |
| 50 | 1,064 | $21,557 | 26,065 | +$1,657 | 6.36c | 6/7 | $4,549 |
| **100** | **1,140** | **$23,602** | **29,089** | **+$1,837** | **6.32c** | **7/7** | **$4,892** |
| 200 | 1,179 | $24,956 | 30,869 | +$1,853 | 6.00c | 6/7 | $5,147 |

- cap100 比基线多 **+$45（+2.5%）**、单位 edge 高 **+0.64c（+11%）**，
  正窗从 6/7 提到 **7/7**，最大库存低 **$413**。cap200 绝对额略高但单位
  edge 和一致性都更差，说明 100 附近是平台，不是单一孤点。
- 与目标同七窗对齐，cap100 绝对额为 **$1,837 vs $1,494.73 = 122.9%**，
  但只有 **3/7 天**高于目标；日配对差均值 +$48.90、t=0.65、日 bootstrap
  95% **[-$459, +$1,153]**，仍不能称为稳定超越。证据：
  `target_alignment_cap100_7w_2026-10-24.json`。
- cap100 的集中度：219 个事件、**203 正**；最大事件 +$106 = 总利润 **5.8%**，
  top5 = **23.2%**；49 城中 **43 正**，最大城市 10.2%、top5 46.8%。
  满足 30 天门的 top-event ≤25% 先验。
- 独立 10-13 pre-window：基线 +$40 / 456 股 / 8.77c；cap50 +$63 / 646 股 /
  9.75c；cap100 **不变** +$40 / 456 股；cap200 也不变。独立窗样本很小，但
  cap100 至少没有出现方向反转。
- 队列压力：cap100 **2×** 为 766 fills / 22,028 股 / **+$1,430 / 6.49c /
  6-of-7**；**5×** 为 366 fills / 12,339 股 / **+$827 / 6.70c / 5-of-7**。
  基线 2×/5× 为 +$1,398 / 5.99c 和 +$891 / 6.97c；cap100 在 2× 更好，
  5× 绝对额略低但单位 edge 仍远高于 3.83c 生存门。

**判断：** 这是“跳过深 FIFO 队列”的执行过滤，不是价格/城市/天气信号；机制
可解释，且在 2×/5× 压力下不崩。但 cap100 是在同一七窗上选的，仍可能过拟合，
所以不提升历史结论为 PASS，也不替换现有 queue 臂。新增独立前向臂
`shadow_h12q200m3c500d100_8095`，其余参数与 q1 完全相同，只多
`--max-touch-depth 100`；120h/30 天门禁不变，按首个非零报价单独计时。

复现：`scripts/pair_shadow_replay.py --max-touch-depth 100`；证据
`depth_filter_sweep_2026-10-24.json`、`depth100_queue_stress_2026-10-24.json`、
`depth100_concentration_2026-10-24.json`。

## 344. 研究负载会造成前向报价断档：11:15 全员约 2 分钟，不能与研究回放同机并行（2026-10-24 11:4x）

在跑七窗深度回放期间，现有 h12 臂于 **11:15:14–11:17:49 CST** 出现一次
全员约 **2 分钟**的报价断档（queue 臂 121s；size200 臂 114s）。新 d100 臂
到 11:37 才启动，因此没有这次断档。时间上与本地七窗回放重叠，但尚未做
受控实验，不能宣称因果；它和 10:28 的 135s 断档一起，把“本地研究负载”
列为继上游 CLOB/代理之后的第二个候选原因。

处理原则不变：**断档不回填、不改官方起点、不算策略亏损/收益**；前向
窗口内不要在同一台机器跑重型七窗回放。需要继续研究时，放到独立机器或
等待前向 gate 之后。证据：`data/forward_h12/checkpoints/quote_continuity_after_d100_2026-10-24.txt`。

## 345. 目标资金周转：日买入 $20K，但日内峰值净流出中位只有 $594（2026-10-24 11:5x）

用 21 个完整 24h 活动窗（6/20–10/22）重放目标的现金流水：每日买入中位
**$19,949**、MERGE/CONVERSION/REDEEM 等结构性回收中位 **$19,888**；日内
累计净流出的峰值中位 **$594**、p90 **$1,347**、最大 **$2,099**。

这说明目标的 $20K/日成交量不是 $20K 现金占用，而是 MERGE 快速回收带来的
高周转；其活跃现金缓冲约 $1–2K，当前持仓市值约 $8.6K。我方 cap100 历史
最大库存 $4,892，$10K 账户仍有约 2× 缓冲；但 NO-only carry 持有到结算，
周转慢于目标的 merge 引擎，不能把“目标日买入 $20K”直接当成我们的资金需求，
也不能指望把账户加到 $20K 就线性放大绝对收益。瓶颈是结算周期和独立事件容量。

复现：`scripts/target_capital_cycle.py`；证据
`target_capital_cycle_2026-10-24.txt/.json`。

## 346. 事件桶数不能作为选市：highest-temperature 样本全部是 11 桶（2026-10-24 11:5x）

用 `weather_event_members_1014_1022.json` 的 929 个完整事件清单映射七窗
q1 成交：所有命中的 highest-temperature 事件都是 **11 个桶**，没有 7/8/9/10
桶的对照，因此“按事件桶数选市”在当前产品结构下不可检验也不可执行。

同一映射下，七窗 q1 的干净单腿 NO 子样本为 **220 个条件 / 19,811 股 /
+$1,148 / +5.80c / 94.5% 条件正**；全 q1 的 +$1,792 还包含少量 YES 腿和
MERGE，不是纯 NO carry。该结果与主候选一致，不新增桶数过滤或前向臂。

证据：`weather_event_members_1014_1022.json`、`fill_m3_size200_2026-10-*.json`。

## 347. 七窗小时归因：9–12h 最强，但单独容量不足；只列为门禁后的中段加码实验（2026-10-24 12:0x）

把七窗 q1 的干净 NO 成交按成交时距关市小时拆开：

| 时段 | fills | 股数 | realized | edge | 胜率 |
|---|---:|---:|---:|---:|---:|
| 3–6h | 225 | 6,318 | +$362.2 | +5.73c | 91.6% |
| 6–9h | 225 | 7,286 | +$361.7 | +4.96c | 94.7% |
| **9–12h** | **217** | **6,565** | **+$502.7** | **+7.66c** | **98.6%** |

- 9–12h 在 10-15/16/18/19/20 都为正（+8.49/+13.22/+12.25/+12.75/+9.85c），
  10-14 为 −3.93c；77 个事件中 75 正。
- 但 top1 事件占总利润 **21.1%**、top5 占 **51.3%**，而且七日只有 **217 fills**
  （约 31/天）。单独做 9–12h 的 120h 约 155 fills，低于 200-fill 生存门，
  不能作为主策略或独立前向臂。
- 可检验的后续方向是**保留 3–9h 容量、只在 9–12h 放大 size** 的中段加码
  变体；当前前向窗口不调参，等 120h gate 后在独立环境回放。

该实验开关已实现但**未启用**：`shadow.py` / `pair_shadow_replay.py` 新增
`--mid-size`、`--mid-hours-lo`、`--mid-hours-hi`（默认关闭），
`scripts/test_mid_horizon.py` 锁定 9–12h 加码、8h/12h 边界不变、以及
0.90–0.95 premium cap 仍优先生效。前向臂没有重启，也没有使用该参数。

## 348. 桶型不能迁移：目标长期 exact 溢价在我们七窗里消失（2026-10-24 11:5x）

目标长期 clean NO 0.80–0.90 的 exact 桶 realized +4.58c、between +2.55c、
threshold +0.61c，因此曾考虑只做 exact。用 Gamma 桶标题给七窗 q1 的
220 个干净 NO 条件分类后：

| 桶型 | 条件 | 股数 | realized | edge | 条件正 |
|---|---:|---:|---:|---:|---:|
| exact | 161 | 12,687 | +$743.7 | **+5.86c** | 95.0% |
| between | 54 | 6,416 | +$365.0 | **+5.69c** | 92.6% |
| threshold | 5 | 708 | +$39.6 | **+5.59c** | 100.0% |

三类几乎持平；目标样本里的 exact 溢价没有迁移到我们的 maker 队列/七窗。
不新增 exact-only 过滤或前向臂，也不再用目标桶型差异直接改我们的选市。

证据：`weather_event_members_1014_1022.json`、`fill_m3_size200_2026-10-*.json`。

## 349. 天气模型 veto 不稳健：p_yes<=0.30 只修好 10-14 一天，后半样本反而变差（2026-10-24 12:1x）

把七窗 q1 的 663 笔干净 NO 成交对齐到成交前 ≤1h 的 `pyes_ledger`，按模型
`p_yes` 过滤：

| 过滤 | fills | 股数 | realized | edge | 正日 |
|---|---:|---:|---:|---:|---:|
| 无 | 663 | 20,121 | +$1,216.6 | 6.05c | 6/7 |
| `p_yes <= 0.30` | 587 | 18,117 | +$1,288.7 | 7.11c | 7/7 |

表面上是正优化，但拆前后半：

- A（10-14..17）：+$682.4 → **+$846.5**；
- B（10-18..20）：+$534.3 → **+$442.2**，**变差**。
- 逐日只有 10-14（−$218.5 → +$37.6）和 10-20 改善；10-15/16/17/18/19
  全部略差。事件级 bootstrap 的改善 95% 区间 **[-$666, +$285]**，跨零。

因此 `p_yes<=0.30` 只是修好了 10-14 的坏日，不是稳定模型 alpha。保留
value gate 关闭，不新增模型 veto 前向臂；模型只在 nowcast 内部精度上有用，
不能用来筛我们的 NO carry。证据：`data/weather/pyes_ledger.jsonl`、
`fill_m3_size200_2026-10-*.json`。

## 350. 结算缓存漏抓已修复：补 167 个 highest 赢家；79% 不是 full-universe 覆盖（2026-10-24 12:0x）

抽查发现 CLOB 已把 **Istanbul 10-23 14°C** 标为 `closed=true`、No winner，
但 `data/settled_cache.json` 没有该条件。用 `scripts/fetch_resolutions.py
--family highest --cutoff 2026-10-24T00:00:00Z --workers 8` 回填：

- todo 710，新增 **167** 个 definite winner，unresolved 543，failed 0；
- cache 总条目 4,666 → **4,833**；
- Istanbul 10-23 现已为 `{"no": true, "yes": false}`。

回填后按 **完整 highest universe** 统计 due cohort：

| cohort | due | resolved | coverage |
|---|---:|---:|---:|
| 10-22 | 519 | 138 | **26.6%** |
| 10-23 | 510 | 355 | **69.6%** |

`logs_post_settle` 里的 10-23 **79%** 是旧 shadow 臂实际持仓子集的覆盖率，
不是历史回放 universe 的 95% 口径；不能把 79% 当成“八窗可用”。第八个历史窗
仍需 10-22/10-23 的 full-universe 覆盖达到 95%，且必须使用真实 winner，
不能用近 0/1 价格。`data/settled_cache.json` 是 gitignored 运行时数据，
此次修复没有改策略、没有改前向起点。

复现：`scripts/cohort_coverage.py --end 2026-10-22T12:00:00Z
--end 2026-10-23T12:00:00Z --family highest`；快照
`cohort_coverage_2026-10-24.json`。

另抽查 10-22 的 5 个未缓存 highest 条件：全部 CLOB `closed=false`，
YES/NO `winner` 都为 false；其中 Singapore 32°C 的 No 价格已到 **0.9995**。
这证明 10-22 的低覆盖是真实 UMA 未决，不是回填漏抓；也再次说明不能用
近 0/1 价格替代真实结算。

## 351. 首腿顺序不是独立 alpha：目标配对窗口总 edge 仅 0.83c，快配对反而更差（2026-10-24 12:2x）

新增 `scripts/target_first_leg.py`，用 15 个完整、结算覆盖充足的 24h 活动窗
（08-10/20/25、09-10/20/25、10-01/05/10/14..19）拆解目标的首腿方向和配对
完成速度。只取 highest-temperature，只接受 settled cache 或 closed leg 的
**精确 0/1** 结果；未决条件排除，不用近 0/1 价格补值。共 7,978 个已解析条件，
另有 329 个未决被排除。

| 口径 | n | 股数 | pair lock | 残腿 | 合计 | edge |
|---|---:|---:|---:|---:|---:|---:|
| 全部活动条件 | 7,978 | 564,001 | +$2,474 | +$2,233 | **+$4,707** | **0.83c** |
| 首腿 NO | 2,609 | 270,409 | +$1,019 | +$131 | +$1,150 | 0.43c |
| 首腿 YES | 1,892 | 177,209 | +$1,455 | +$21 | +$1,477 | 0.83c |

- 首腿 NO 占配对条件的 **58%**；首腿 YES 占 42%。两者合计都为正，但差异很小，
  不能从“先买哪边”推出稳定的方向 alpha。
- 只看首腿本身的方向性结算：YES **+1.37c**、NO **+1.54c**。这个量级远低于
  目标中价 YES 的“相对成交时 mid +38～41c”，说明那部分优势不在首腿方向，
  而在 fair value、成交时点和队列位置。
- 首腿 NO 的价格带仍是最稳定的部分：0.80–0.90 **+1.23c**、0.90–0.95
  **+1.82c**；0.50–0.70 约 **−0.01c**、0.95+ **−0.64c**。这支持我们继续
  只做 NO 0.80–0.95，不支持扩大价格带。
- 配对速度没有“越快越好”：0–15 分钟 **−0.28c**、1–3h **−0.08c**、
  6–12h **+1.30c**、12h+ **+0.36c**。快速配对样本的残腿为负，不能用
  15 分钟强平或“立即补腿”规则；此前 15 分钟 flatten 的否决再次得到支持。
- 目标同日 24h 窗口的配对总 edge 只有 0.83c，明显低于我方 q1 的 5.68c；
  但目标用更大的成交股数获得绝对额。这再次说明两者不是同一策略：目标是
  宽覆盖、低单位 edge、靠周转；我们是窄带、高单位 edge、容量更小。

**决策：** 关闭“首腿方向/配对完成速度”研究线，不新增前向臂，不修改 q200 或
d100 参数。窗口级活动账本可能与窗口前持仓/MERGE 有重叠，因此这些数字只用于
比较首腿与完成速度，不能替代全生命周期结算，也不能代替 120h/30 天前向 gate。
复现：`python3 scripts/target_first_leg.py --glob 'data/activity_windows/2026-08-*_24h.jsonl'
--glob 'data/activity_windows/2026-09-*_24h.jsonl'
--glob 'data/activity_windows/2026-10-0[15]_24h.jsonl'
--glob 'data/activity_windows/2026-10-10_24h.jsonl'
--glob 'data/activity_windows/2026-10-1[4-9]_24h.jsonl'`。
证据：`target_first_leg_15w_2026-10-24.txt/.json`。

## 352. 非最高温天气市场仍有流动性，但近端容量不足（2026-10-24 12:2x）

对最新 universe（1,423 行）和最近盘口快照做只读筛查，NO 0.80–0.95、spread
≤4c、3–12h 到期：

| 家族 | 当前条件 | 可报价 NO 0.80–0.95 | 其中 3–12h |
|---|---:|---:|---:|
| highest temperature | 945 | 107 | **44** |
| lowest temperature | 186 | 8 | **1** |
| precipitation/rain | 40 | 3 | 0 |
| snow | 29 | 0 | 0 |
| typhoon/hurricane | 21 | 8 | 0 |
| wind | 8 | 0 | 0 |

- 近端可承载的仍然只有 highest；precipitation、snow、typhoon 的机会都在
  900–1,800h 级别，无法形成 120h/30 天样本，且当前单条件量很小。
- 目标长期 closed 单腿 NO 0.80–0.95 在 lowest 也有正结算
  （0.80–0.90 **+16.36c / 1,954 股**、0.90–0.95 **+6.96c / 1,944 股**）。
  合并后 119 个条件、3,899 股、**+$455.17 / +11.67c**，26/26 个到期日为正、
  9/9 个城市为正；top1 条件占 14.1%、top5 占 28.7%，不是单一事件撑起。
  但样本只覆盖 2026-09-25..10-22（26 天），香港/首尔/伦敦占多数，且我们此前
  同参数本地回放仍为负。把 lowest 列为 gate 后 watchlist，不加入当前前向臂。
- 结论：不扩大主策略到非最高温；等 highest 的 120h/30 天 gate 通过后，再用
  独立数据评估 lowest 的小仓分散价值。所有数字来自当前快照，
  不是历史结算证明。
  快照：`weather_family_capacity_2026-10-24T0416Z.json`（扫描时间
  `2026-10-24T04:21:21Z`，最新盘口 938 个条件）；lowest 明细：
  `target_lowest_watchlist_2026-10-24.json`。

## 353. 12:02 全员 181 秒报价缺口的根因是天气刷新阻塞；已移出报价循环并实测（2026-10-24 12:3x）

12:02:22 CST 之后，15 条正式臂同时停止更新报价，直到 12:04:48–12:05:18
才恢复。q200 的 cycle 224 耗时 **115.9s**，其余臂约 **105.7–124.7s**；
heartbeat 归档显示 `04:02:45Z→04:05:46Z` 的 **181s** 缺口。recorder 在同一
时段仍正常写入，所以不是行情采集器或网络整体中断。

根因是 `shadow.load_pyes()`：当最新 `probs_*.json` 超过 45 分钟时，它在报价
循环内同步调用 `weather.annotate()`。15 条臂几乎同时看到过期缓存，于是各自
抓取 forecast/METAR；12:04:54–12:05:04 产生 3 个新快照，时间与恢复点完全
吻合。这是代码路径上的确定性阻塞，虽然没有做“只改这一处”的受控 A/B。

**这不是单次事故。** 按各臂官方起点重算 `quote_continuity.py`，修复前所有
正式臂都有约 **3.5%–4.5%** 的时间处于 ≥90s 缺口：

| 臂组 | 观察跨度 | 缺口 | 缺口占比 |
|---|---:|---:|---:|
| 七条原始 h12（除 q200/d100） | 4.66h | 5 次，681–749s | **4.06%–4.46%** |
| q200 | 2.50h | 3 次，400s | **4.44%** |
| d100 | 1.04h | 1 次，128s | **3.42%** |
| forward3 六臂 | 16.15h | 15–16 次，约 2160–2270s | **3.71%–3.90%** |

缺口周期性出现，周期与 45 分钟 probs 过期时间一致。**官方起点不改、缺口不回填**；
这是前向样本的质量 caveat，门禁的成交/结算阈值也不因此放宽。修复后的目标是
把剩余样本的周期性缺口降为 0；12:32 的一次 59.6s 独立刷新已验证不阻塞报价。

修复：

- 新增 `scripts/weather_daemon.py`，由 watchdog 以独立进程每 20 分钟刷新一次，
  单次超时 900s；失败 60s 后重试。
- `shadow.load_pyes()` 只读最后一个完整快照，不再发起网络调用；新文件损坏时
  回退到上一个可读快照。
- 新增 `test_shadow_weather_refresh.py` / `test_weather_daemon.py`，锁定
  “报价循环不刷新天气”和 watchdog 注册。

部署与验证（2026-10-24 CST）：

- **12:27:45** 重启 watchdog，启动 `weather` 守护进程；官方起点未改。
- **12:30:47** 15 条正式臂用新代码重启；q200 自身重启缺口约
  **59s**（12:29:54→12:30:53），记录、不回填、不改起点。
- 重启后 9 条 h12 与 6 条 forward3 的 ledger audit 均为
  **0 real mismatch / 0 stale**；h8l3j20 有一个历史 duplicate event group，
  但 state/replay 无真实错账，与本次重启无关。
- **12:32:54** 独立天气守护进程执行一次刷新，耗时 **59.6s**；同期 q200 的
  cycle 279/280/281/282 仍严格按 30s 连续推进，没有断档。说明阻塞已从报价
  循环移除。
- **12:52:54** 第一次按计划触发的刷新耗时 **103.2s**；q200 的 cycle 315–324
  仍按 30s 推进，最大步长 **31s**，没有 ≥90s 缺口。两次独立刷新验证均通过。
  证据：`post_fix_weather_refresh_2026-10-24T1255Z.json`。
- 从 **12:30** 起的 15 臂短窗口审计：全部 **0 个 ≥90s 缺口**，最大单步
  **53s**（重启边界），q200/d100 均为 31s。证据：
  `post_fix_continuity_2026-10-24T1255Z.json`。
- 新增 `scripts/forward_gap_report.py`，直接用心跳 epoch 统计，gate 时可附带。
  修复后窗口（`--since 2026-10-24T04:30:47Z`）9 条 h12 + 6 条 forward3
  全部 **0 缺口 / 0 秒**；心跳归档完整窗口（10:57 起 2.02h）h12 仍为
  **3.32%–4.15%**，证明缺口确实发生在修复前。证据：
  `gap_report_post_fix_2026-10-24T1300Z.json`、
  `gap_report_forward3_post_fix_2026-10-24T1300Z.json`、
  `gap_report_heartbeat_all_2026-10-24T1300Z.json`。

连续性证据：`quote_continuity_2026-10-24T1237Z.json`（h12）和
`quote_continuity_forward3_2026-10-24T1237Z.json`（forward3）。它们记录的是
修复前的完整日志；`quote_gap_summary_2026-10-24T1237Z.json` 是按各臂官方
起点汇总的缺口占比。修复后的缺口审计应从 12:30:47 之后继续累计。

当前读数（12:35 CST）：q200 age 2.42h / 43 fills / realized +$4.54 /
eq_mkt −$29.65 / open $674；d100 age 0.96h / 24 fills / realized $0 /
eq_mkt −$27.79 / open $513。`eq_mkt` 是盘口标记波动，不是结算结果；样本仍远
低于 120h gate。后续继续监控 12:48 之后的周期刷新，若不再出现全员断档，则
该修复视为验证通过。

## 354. 目标最近 3 小时未切换策略：仍是 highest 为主、5 股双边买入（2026-10-24 12:5x）

抓取目标 2026-10-24T04:55Z 为止的最近约 3.3 小时活动（1,386 行）：

- **1,025 笔 TRADE，全部 BUY、0 SELL**；272 次 MERGE、29 次 CONVERSION、
  60 次 REDEEM；224 个条件、83 个事件；成交中位 **5 股**，买入额约 **$2,560**。
- 家族仍是 highest 为主（1,300 行），lowest 只有 86 行（约 6.2%）。
- 价格带：YES 0.05–0.70 **437 笔**、YES <0.05 **55 笔**；NO 0.80–0.95
  **135 笔**、NO 0.95+ **49 笔**。仍然是“中价 YES + 高价 NO + 快速 MERGE”
  的组合，不是单边 NO carry。
- 与 10-23 的 3h 快照相比，结构基本不变；没有切换到其他天气家族，也没有
  出现新的可复制方向。目标 BUY 不是卖方流，不能把笔数直接当成我们的成交。

因此继续维持：q200/d100 只做 NO 0.80–0.95 的窄带，不因为目标近期 YES 笔数
较多就重启配对主臂。快照：`target_recent_3h_2026-10-24.json`。

## 355. 实时覆盖审计：目标 NO 买盘大多在 3–12h/spread≤4c 之外，没有大面积漏市（2026-10-24 13:0x）

把目标最近约 2 小时（q200 有完整 interval 的窗口）的 NO 0.80–0.95 BUY 与
q200 报价逐笔对齐：

| 口径 | 数量 |
|---|---:|
| 目标 NO 0.80–0.95 BUY | 79 |
| q200 在该笔时刻有 NO 报价 | 17 (21.5%) |
| 目标买点距到期 3–12h | 46 |
| 目标买点当前 NO spread≤4c | 18 |
| 同时满足 3–12h 且 spread≤4c | 8 |
| 其中 q200 有报价 | 5 |

未报价的原因：`3–12h + spread>4c` **26 笔**、`>12h` **33 笔**（其中 10 笔
spread≤4c）、`3–12h + spread≤4c` 仅 **3 笔**（Sao Paulo 28°C 一笔、
Seattle 52–53°F 两笔）。这 3 笔很可能是 stable3h/p_yes/预算过滤，样本太小，
不足以新增臂或放宽 spread。

结论：覆盖率低主要因为**目标愿意做 12h+ 和宽 spread 的配对腿**，而我们的 NO
carry 故意不做；这不是大面积漏掉可做机会。**不为了追目标覆盖率放宽
spread 或 12h 上限。** 逐笔证据：
`target_coverage_q200_2026-10-24.json`。当前 spread 只是粗略筛选，不等于目标
成交时刻的 spread；目标 BUY 也不是卖方流。

## 356. 深度过滤留一窗复核：cap100 是稳定性选择，不是事后最优（2026-10-24 13:1x）

对既有 `depth_filter_sweep` 做增量与留一窗审计。四档 cap 是四个独立回放，
差值不是严格的深度分层因果，但方向足够清楚：

| touch depth cap | fills | 股数 | realized | edge | 正日 | 最差日 |
|---:|---:|---:|---:|---:|---:|---:|
| 25 | 906 | 21,499 | +$1,165 | 5.42c | 6/7 | −$61 |
| 50 | 1,064 | 26,065 | +$1,657 | 6.36c | 6/7 | −$56 |
| **100** | **1,140** | **29,089** | **+$1,837** | **6.32c** | **7/7** | **+$18** |
| 200 | 1,179 | 30,869 | +$1,853 | 6.00c | 6/7 | −$107 |

- cap25→50 增量 **158 fills / +4,566 股 / +$492 / 10.78c**；
  cap50→100 增量 **76 fills / +3,024 股 / +$180 / 5.95c**；
  cap100→200 只剩 **39 fills / +1,780 股 / +$16 / 0.90c**。
  更深队列的增量 edge 快速衰减，cap200 只多 $16，却把最差日拉回 −$107。
- 留一窗选择（用其余 6 日挑 cap，再看被留出的一天）：按总利润选，cap100
  在 5/7 次被选中，固定 cap100 为 **$1,837**，留一窗选择为 **$1,715**
  （固定参数反而多 $122，差异来自 10-14 留出时选了 cap200 并亏 $107）；
  按单位 edge 选，固定 cap100 比选择规则多 **$537**。没有证据支持在七窗上
  继续调 cap 或做自适应阈值。
- 因此 cap100 的定位仍是**执行稳定性过滤**：它把最差日从负值抬到 +$18，
  但“cap100 永远最优”不成立。d100 继续作为独立前向 A/B，不用历史结果
  替代 120h gate，也不新增更多深度阈值臂。

证据：`depth_filter_loo_2026-10-24.json`、`depth_filter_sweep_2026-10-24.json`。

## 357. 真实结算回填：第八窗 10-21→22 覆盖 97.9%，可回放但仍需等前向门禁（2026-10-24 13:1x）

按真实 CLOB winner（不接受近 0/1 价格、不用 mark 替代）回填 highest：

- `fetch_resolutions.py --family highest --cutoff 2026-10-24T00:00:00Z
  --workers 8`：due **5,176**、cached **4,691**、todo **485**；新增
  **323**、仍 unresolved **162**、failed **0**；cache 现为 **5,221**。
- 全 universe 覆盖率：10-21T12Z **525/525 = 100%**；
  **10-22T12Z 508/519 = 97.9%**；10-23T12Z 366/510 = **71.8%**。
- 因此第八个完整窗 **10-21→22** 已达到 95% 结算覆盖，具备回放资格；
  但当前仍在 120h 前向样本内，**不在 forward 主机上跑重型回放**。等
  10-28/10-29 gate 后，在独立低负载环境复跑，不能把“可回放”当成 PASS。
- 10-22→23 仍只有 71.8%，继续禁止入样；未决条件保持未决，不允许用价格
  推断 winner，也不补造结算。回填结果只修数据，不改任何官方起点。

证据：`cohort_coverage_2026-10-24T1310Z.json`、`data/settled_cache.json`
（gitignored 运行时缓存）。

## 358. 目标第八窗基准：10-21→22 仅 +$232 / 0.56c，且自身仍有 84 个未决（2026-10-24 13:1x）

用已回填的真实 winner 对目标活动窗做同口径拆账。`2026-10-22_24h.jsonl`
实际覆盖 **10-21T12:00Z → 10-22T12:00Z**：

| 窗口 | 条件 | 买入 | 股数 | 覆盖率 | pair lock | 残腿 YES/NO | 合计 | edge |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10-20→21 | 567 | $17,837 | 35,592 | 99.4% | +$244 | −$195 / −$120 | **−$71** | −0.20c |
| **10-21→22** | **498** | **$21,711** | **41,614** | **93.8%** | **+$192** | **−$4 / +$45** | **+$232** | **+0.56c** |

- 第八窗仍有 **84 个条件 / 2,599 股 / $1,427 买入额**没有真实结算，已从
  拆账中排除，不用近 0/1 价格或 mark 顶替。因此 93.8% 低于 95%，该 +$232
  只能当**暂定目标基准**，不能当 gate 或收益证明。
- 两个相邻窗合计目标只有 +$161，说明目标本身也不是每天都稳定盈利；其主账
  仍是低单位 edge 的广覆盖配对，不能用“连续正”概括。
- 等我方 10-21→22 第八窗回放在前向 gate 后执行时，应同时比较绝对额、
  单位 edge、正事件比例和覆盖；不能把目标这份暂定基准当成交割结论。

证据：`target_econ_2026-10-21_to_22_2026-10-24.json`。

## 359. 同七窗风险结构对比：我方 cap100 的单位 edge、正事件率和集中度都显著优于目标（2026-10-24 13:2x）

> **14:5x 更正（15:16 去重更新）**：本节目标总额使用了 near-0/1 回退；
> 严格 0/1 并跨文件去重后为 +$1,398.22，见 §365 与 §367。风险结构的
> 定性结论仍成立。

同一组七个完整日（我方 10-14..20；目标活动文件 10-15..21），用各自的真实
条件结算拆账，对比利润来源结构：

| 口径 | 目标全活动 | 我方 q1 cap100 |
|---|---:|---:|
| 条件 / 事件 | 2,300 / 449 | — / 219 |
| 买入股数 | 268,538 | 29,089 |
| realized | +$1,460.67 | +$1,837.62 |
| 单位 edge | **0.54c** | **6.32c** |
| 正 / 负事件 | 238 / 211（53.0% 正） | 203 / 16（92.7% 正） |
| 最大事件利润占比 | 12.53% | **5.76%** |
| top5 事件利润占比 | 50.63% | **23.18%** |
| 正城市数 | 30/49 | **43/49** |
| top5 城市利润占比 | 58.49% | **46.8%** |

- 目标活动拆账共 449 个事件，事件级正负几乎对半；它的总利润高度依赖少数
  事件和城市，top5 事件占 **50.6%**。我方 cap100 的 203/219 个事件为正，
  top5 只占 **23.2%**，利润来源明显更广基。
- 绝对额我方为目标的 **125.8%**，但目标日成交股数是我们的 **9.2 倍**；
  我方不是靠更大规模，而是靠更高的单位 edge 和更少的尾部依赖。
- 这不改变日级结论：目标在 7 天中有 4 天绝对额更高，日配对差 bootstrap 仍
  跨零，不能宣称“每天稳定超越”。但风险结构优于目标，支持 q200/d100 继续
  走前向门禁，而不是回去复制目标的高换手配对主账。
- 口径 caveat：目标活动有 29 个条件 / $189 买入额未决并排除；我方百分比来自
  七窗全结算回放。两者不能相加，也不能把本表当 30 天收益证明。

证据：`target_concentration_7w_2026-10-24.json`、
`depth100_concentration_2026-10-24.json`、`target_alignment_cap100_7w_2026-10-24.json`。

## 360. 目标返佣/奖励复核：maker rebate 约 29.5bp，流动性奖励几乎为零；我方奖励只做实盘上行（2026-10-24 13:3x）

重新审计 22 个完整/半完整目标活动窗的现金流水（`MAKER_REBATE`、`REWARD`、
`TAKER_REBATE`）：

- 有 rebate 记录且买入非零的 **19 天**合计买入 **$360,664.55**、maker rebate
  **$1,063.83 = 29.50bp**；逐日 bp 中位 **30.02**、区间 24.05–84.10。
  10-21/10-22 两天没有 rebate 行，按“待记账”处理，不当作零收入。
- 22 个窗口里 `REWARD` 只有 **1 天 / $147.77**，其余为 0。目标中位成交
  **5 股**，通常低于 `rewardsMinSize≈20`，因此流动性奖励不是它的长期主引擎；
  它的稳定附加项是约 **$56/天**的 maker fee rebate。
- 我方 q200/d100 当前奖励估算上限各为 **$36.61/天**（4 个市场；q200 78 个
  active interval / 18 个 reward-eligible markets；d100 75/14）。这是可见
  touch 竞争份额的上限，不是已实现收入，不计入回测或 gate。
- 若把我方历史七窗买入 $23,602 按目标的 29.5bp 折算，maker rebate 约
  **$69.6/7 天 = $9.9/天**，折合约 **+0.24c/股**；这是保守附加项，仍不改变
  当前 6.32c 的基础结论，也不拿来补足门禁。

**决策：** 所有正式臂和 120h/30 天 gate 继续只按价差/真实结算计算；真实 probe
必须把 maker rebate 与 liquidity reward 分开记账，未到账前不算收益。目标返佣
不是新 alpha，我方 size≥20 的报价可能有奖励上行，但不能为奖励扩大裸腿风险。

证据：`target_rebates_22w_2026-10-24.json`、
`reward_watch_forward_2026-10-24T1325Z.json`、目标活动窗口
`data/activity_windows/*_24h.jsonl`。

## 361. 目标账本抓取修复：closed 完整并集 58,496、open 21,766；目标 10-24 closed realized 转负（2026-10-24 13:5x）

旧的 `fetch_target_full.py` 有两个数据完整性缺陷：单次空页会被误判成历史终点
（本次在 offset 58,000 截断了 476 行），且覆盖写会丢掉 API 后来不再返回的
已结算/已赎回行。已改为固定范围扫描、空页重试、洞检测、按 asset 与旧账本
合并，并加了 5 个单测；open 抓取器改为多排序并集。完整性和新鲜度验证：

- closed：旧账本 57,928 + 新快照 568 个 new-only asset = **58,496**。
  新快照原始 57,816 行，仍有 204 个 old-only asset 只存在于旧账本；
  这些被保留，不能用一次 API 返回覆盖历史。尾部补扫 476 行全部已在并集内。
  增量 realized（目标 `realizedPnl` 口径）**+$3,973.62**。
- 按 endDate 的最近 closed cohort（含 MERGE/CONVERSION 现金，不是持有到结算）：
  10-22 **+$369.58**、10-23 **+$554.72**、10-24 **−$421.26**、10-25 +$97.26。
  目标 10-24 转负，再次说明它并非每天稳定盈利。
- 用完整并集重跑长期 NO carry：clean 0.80–0.90 **1,300 条件 / 65,058 股 /
  realized +4.62c / strict settlement +7.58c / 6-of-6 月正**。30 天滚动
  settlement edge 中位 +8.15c、**p05 +2.46c、最差 1.64c**；事件 p05
  −80.29c、top1% 利润占 10.3%。**30 天 4.0c 门仍不能下调**。
- open：用 CURRENT/INITIAL/TOKENS/CASHPNL/PERCENTPNL/PRICE/AVGPRICE/TITLE/
  RESOLVING 九种排序并集得到 **21,766 条**；最后两个排序只新增 7 条，接近
  饱和。21,343 YES / 423 NO，成本 **$166,940**、盘口价值 **$6,480**、mark
  净 **−$160,460**；其中 **17,908 条 YES<0.1**、NO 0.80–0.95 只有 96 条。
  相对旧快照新增 1,025 条、消失 256 条。目标仍在积累巨大的 cheap-YES 尾部，
  这是不能复制的风险源；open 是盘口 mark，不是结算。

**决策：** 所有历史分析改用 base+delta 的完整并集；open 快照只用于当前暴露
观察，不进入结算或 gate。目标长期 NO 先验仍为正，但 30 天 p05 低于 4c，
所以不因这次数据更完整而放宽门槛。

证据：`target_snapshot_2026-10-24.json`、
`target_closed_delta_2026-10-24.jsonl`、`target_risk_union_2026-10-24.json`；
抓取器修复：`scripts/fetch_target_full.py`、`scripts/fetch_target_open.py`
及 `test_fetch_target_full.py`、`test_fetch_target_open.py`（全套 223 passed）。

## 362. 目标最新增仓结构：仍是 cheap-YES 尾部，lowest 只是小卫星（2026-10-24 14:0x）

把多排序 open 并集与上一日快照按 asset 对齐，得到 1,025 条相对新增持仓
（其中可能混有上一快照漏抓的旧仓，但方向与总量一致）：

- 家族：highest **877**、lowest **148**；方向：YES **935**、NO **90**。
- 价格带：YES<0.10 **744**、YES0.10–0.50 **171**、YES0.50+ **20**；
  NO 0.80–0.95 **41**、NO 0.95+ **14**。
- 这 1,025 条成本 **$6,698**、盘口价值 **$3,940**。其中 highest 的
  YES<0.10 为 **648 条 / 成本 $2,357 / 价值 $269**；最高温 NO 0.80–0.95
  只有 **34 条 / $1,167**。lowest 的 NO 0.80–0.95 只有 **7 条 / $106**。
- 因而目标最近的增量仍是“大量廉价 YES 尾部 + 少量高 NO”，不是转向单边
  NO carry；lowest 只是小卫星，当前没有足够容量支撑新前向臂。

**决策：** 不跟随目标 cheap-YES 尾部，不因 148 条 lowest 新仓就放宽市场
范围；lowest 继续留在 gate 后 watchlist。open 是盘口 mark，不能当结算。

证据：`target_snapshot_2026-10-24.json` 的
`open.new_vs_base_detail`；旧 open 为 `data/target_open.jsonl`，新并集为
多排序快照（原始 21,766 行不提交）。

## 363. 第八窗真实样本外失败：基线 −$274，0.85 过滤虽转正但长期 edge 更低（2026-10-24 14:2x）

用 q200 实盘参数（size200 / fav200@0.80 / premium67@0.90 / min3 / max12 /
spread4 / cap500 / queue1+sticky / book300 / cycle30 / cap100），
`universe_hist` 截止 **2026-10-23T16:30Z** 的 **5,954 条 allow-list**，
对第八个完整窗 **10-21→22** 做样本外回放。先用 10-14 控制窗验证：
**101 fills / 2,441 股 / +$18**，精确复现历史 cap100；因此参数与 allow-list
已校准，不是之前那次漏 `min-leg/max-leg/max-yes-mid` 的无效 run。

| 口径 | 7 窗合计 | 第八窗 | 8 窗合计 | 8 窗 edge | 正窗 |
|---|---:|---:|---:|---:|---:|
| 基线 0.80–0.95 | +$1,837 / 6.32c | **−$274 / −6.92c** | **+$1,563** | **4.73c** | **7/8** |
| 0.85–0.95 | +$1,134 / 5.01c | +$80 / +2.43c | +$1,214 | 4.68c | 7/8 |
| 0.80–0.85 low67 | +$1,482 / 5.53c | −$143 / −3.99c | +$1,339 | 4.40c | 6/8 |

- 第八窗基线：196 fills / 3,962 股、closed coverage **98.6%**、unresolved
  **$41**；不是结算缺失造成的亏损。无 cap 基线同日也亏 **−$263**，说明
  不是 cap100 单独导致。目标同日暂定 **+$232 / 0.56c**，目标在这天跑赢。
- 亏损集中在少数事件：San Francisco **−$166**（NO 0.83，200 股全损）、
  Miami **−$160**（NO 0.80，200 股全损）、Chengdu −$58、Guangzhou −$36、
  Atlanta −$20；40 个事件里 6 个负，两个 200 股尾部占了 **−$326**。
- 0.85 过滤把第八窗变成 +$80，但 7 窗从 +$1,837 掉到 +$1,134，8 窗合计
  +$1,214、edge 4.68c，不是更优策略；low67 8 窗 +$1,339、edge 4.40c，
  也没有同时改善绝对额和 edge。**不采纳 0.85 过滤或低带降 size，不新增臂。**
- 意义：七窗 cap100 的 6.32c 没有完整外推；加入第八窗后仍为 4.73c / 7-of-8，
  高于 120h 3.83c 生存线但接近 30 天 4.0c 门，且出现了目标跑赢的单日。
  这不是“策略已失效”，也不是“已通过”，而是必须等 q200/d100 的 120h 前向裁决。

证据：`eighth_window_experiments_2026-10-24.json`、
`eighth_window_cap100_2026-10-24.txt`、`eighth_window_baseline_2026-10-24.txt`、
`eighth_window_085_2026-10-24.txt`。

Point-in-time allow-list 已从临时文件持久化：
`allow_5954_universe_hist_20261023T1630Z.json`（5,954 条，sha256
`43c36a38…5e71dc`），元数据在同名 `.meta.json`；以后不得用更晚的
universe 重建这份第八窗样本。

## 364. 八窗绝对额反转：目标暂定 +$1,692.67 反超我方 +$1,563，仍不能下结论（2026-10-24 14:3x）

> **14:4x 更正**：本节的目标七窗/八窗合计使用了 `target_activity_econ`
> 的 near-0/1 closed 回退，且八窗没有统一按 condition 去重；这些数字已撤回。
> 严格 0/1 结算口径与事件级上下界见 §365。

把第八窗 10-21→22 与之前对齐的七窗合并后，绝对收益排名发生反转：

| 口径 | 七窗 | 第八窗 | 八窗合计 | 八窗 edge | 第八窗覆盖 |
|---|---:|---:|---:|---:|---:|
| 目标 | +$1,460.67 / 268,538 股 | **+$232 / 41,614 股** | **+$1,692.67 / 310,152 股** | **0.546c** | **93.8%（暂定）** |
| 我方 q200 cap100 | +$1,837 / 29,089 股 | **−$274 / 3,962 股** | **+$1,563 / 33,051 股** | **4.73c** | 98.6% |

- 七窗时我方绝对额是目标的 **125.8%**；加入第八窗后降到 **92.34%**。
  目标八窗成交股数是我方的 **9.4 倍**，因此其 0.55c 的薄 edge 仍可形成更高
  绝对利润。不能再宣称“已稳定超越目标”，也不能只拿单位 edge 代替收益比较。
- 我方单位 edge 仍约为目标的 **8.7 倍**，八窗 **7/8 正**；这支持继续验证
  高质量、小容量的 NO carry，但不抵消目标靠容量获得的绝对额优势。
- 目标第八窗 **84 个条件 / 2,599 股 / $1,427 买入额**仍未决，已排除；
  93.8% 覆盖率低于 95%，所以 +$232 和 +$1,692.67 合计都只是**暂定对照**，
  不是 gate，也不是可结算的最终收益。
- 我方第八窗亏损来自 SF/Miami 两笔 200 股尾部（合计 −$326）及另外四个
  负事件；98.6% 的真实结算覆盖排除了“缺结算造成假亏”。单个样本外坏窗
  证明七窗 6.32c 不能直接外推，但也不足以推翻八窗仍为正的结果。
- **结论：** 八窗 edge 4.73c 仍高于 120h 生存线 3.83c，但已接近 30 天 4.0c
  门；长期优势尚未成立。**NO-GO，不碰真钱，不新增臂、不改参数**，由
  q200/d100 的 120h 前向真实成交裁决。目标方暂定值等真实结算补齐后再复核。

证据：`eighth_window_experiments_2026-10-24.json` 的 `target_comparison`、
`target_econ_2026-10-21_to_22_2026-10-24.json`、
`target_concentration_7w_2026-10-24.json`。

## 365. 严格结算更正：目标七窗 +$1,398.22、八窗已知 +$1,606.59，未决区间跨过我方（2026-10-24 14:4x；15:16 去重更新）

§364 的目标值不能使用，原因有两个，必须先纠正：

1. `target_activity_econ.load_outcomes()` 的 closed 回退把 `curPrice >=0.95`
   或 `<=0.05` 当成 winner，违反“只用真实 0/1 结算”。八窗活动里受影响的
   是 76 个条件、$2,027 买入额；金额不大，但足以改变排名。
2. 七窗和八窗的和不能直接拿不同脚本的窗口总额相加；必须按 condition
   去重，并把未决部分单独处理。

已把回退收紧为**只接受 exact 0/1**，运行真实 CLOB winner 回填：新增
**1,516** 个结算，温度缓存到 **6,760**。cohort 覆盖：10-22 **637/650 =
98.0%**、10-23 **567/658 = 86.2%**、10-24 尚未关市。

**15:16 去重更正：** 相邻 24h 活动文件共享 `12:00:00Z` 端点，边界上重复
计入了 1 笔 TRADE（5 股 / $0.85）和 1 笔 CONVERSION。`load_window()` 现在
跨文件按行键去重；下表是去重后的精确值，旧的 +$1,397.37 / +$1,605.74
已撤回。

| 口径 | 条件 / 股数 | 买入额 | 已知 realized | 单位 edge | 真实覆盖 | 未决 | 事件级上下界 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 目标七窗（文件 10-15..21，覆盖 10-14→21） | 2,317 / 268,510 | $136,867 | **+$1,398.22** | **0.5207c** | 99.76% | 12 / $324.79 | **$1,301.64–$1,461.89** |
| 目标八窗（文件 10-15..22，覆盖 10-14→22） | 2,560 / 309,588 | $158,323 | **+$1,606.59** | **0.5189c** | 98.75% | 78 / $2,006.75 | **$1,045.19–$2,362.61** |
| 我方八窗 q200 cap100 | — / 33,051 | — | **+$1,563** | **4.73c** | 98.6% | — | — |

- 严格七窗下，我方绝对额是目标的 **131.4%**，单位 edge 是目标的
  **12.1 倍**；目标仍然是 449 个事件中 235 正（52.3%）、top1 事件占
  **13.1%**、top5 占 **52.9%**，风险结构结论不变。
- 八窗已知目标比我方高 **$43.53**（我方为 97.29%），但目标还有
  **78 个条件 / 3,637 股 / $2,006.75**未决。事件级上下界
  **$1,045.19–$2,362.61**跨过我方 $1,563，因此目前**既不能宣布目标
  稳赢，也不能宣布我方超越**。旧的 +$1,692.67、92.34% 和“目标已稳赢”
  全部撤回。
- 上下界的构造只使用事件互斥：每个温度事件恰有一个桶 YES、其余桶 NO；
  CONVERSION 在任意结果下价值中性，因此仍可当作持有到结算的等价价值。
  这不是 mark，也不是预测；它只说明未决金额足以改变结论。
- 下一步必须先补 10-24/10-23 的真实 winner，再重算同一八窗。没有补齐前，
  八窗绝对额对照不能当 gate，也不能据此调策略。q200/d100 的 120h 前向
  门禁和 NO-GO 状态不变。

代码修正：`scripts/target_activity_econ.py` 现在 strict exact-0/1，并输出
`unresolved_event_bounds()`；`scripts/test_target_activity_econ.py` 增加
near-0/1 拒绝、事件互斥边界和相邻窗口去重测试（9 passed）。

证据：`target_econ_7w_strict_2026-10-24.json`、
`target_econ_8w_strict_2026-10-24.json`、
`cohort_coverage_2026-10-24T1445Z.json`。

## 366. 容量前沿：9–12h 加仓无意义，12–48h 才有足够 print；下一步是 q20+late200（2026-10-24 14:5x）

用 10-14→21 的 7 个完整日、全部最高温事件和 `gt.jsonl` print 流做轻量容量
测量（`quote_capacity_probe.py`）。口径只统计能打到我方 NO 0.80–0.95 bid 的
两类 print：直接 `SELL NO`，以及通过 mint 的 `BUY YES`；这是**容量上限**，
不是成交回放。

| 距关市 | print 数 | 股数 | 股/天 | 条件数 |
|---|---:|---:|---:|---:|
| 0–3h | 2,021 | 65,572 | 9,367 | 354 |
| 3–6h | 2,728 | 81,742 | 11,677 | 529 |
| 6–9h | 3,782 | 119,873 | 17,125 | 628 |
| 9–12h | 2,927 | 101,868 | 14,553 | 593 |
| **12–24h** | **7,480** | **295,599** | **42,228** | **999** |
| **24–48h** | **7,136** | **294,343** | **42,049** | **984** |
| 48–72h | 524 | 20,473 | 2,925 | 182 |

- 9–12h 的记录 NO 成交是 326 笔 / 9,737 股；其中达到报价 cap 的只有
  **28 笔**（0.80–0.90 的 200 股 cap 6 笔，0.90–0.95 的 67 股 cap 22 笔）。
  即使把中段 size 提到 300、premium 提到 100，按 cap 笔数计算的增量上限
  也只有约 **1,326 股/7 天（190 股/天）**，远小于需要的 1,000+ 股/天。
  **关闭 9–12h mid-size / premium-size 加仓分支，不新增前向臂。**
- 真正的容量在 12–48h：每日约 **84,000 股**可打到同价格带的 print，条件数
  约 1,000。我们八窗只有 33,051 股（4,132 股/天），量能不是市场没有，
  而是我们主动限制在 3–12h。
- 目标八窗已知 +$1,606.59 只比我方 +$1,563 高 $43.53；按我方 4.73c 只需
  多约 **920 股（115 股/天）**即可追平。但若把目标 29.5bp maker rebate 也
  按同口径计入（其 10-21/22 返佣尚未到账，只是规划值），目标约多 $388–467，
  我方约多 $78；要打平需多 **9,100 股/8 天（1,140 股/天）**。若目标未决
  落在上界，则需约 **3,100 股/天**。**rebate 不进任何 gate。**
- 下一步不重跑 9–12h，而是门禁后回放单引擎时间分层：
  `size20 + late-size200@<=12h + premium67@>=0.90 + max-hours-to-end 24 +
  cap500 + depth100 + queue1/sticky + min3`。这等于“12–24h 小仓探路，
  3–12h 维持现有 size200”，不新增第二个库存账本。要求八窗合计
  **绝对额 ≥ +$1,900（留出 rebate 缓冲）、edge ≥4.0c、maxDD<25%**；
  若通过，再单测 24–48h。当前前向样本期间**不跑该重型回放、不新增臂**。

代码就绪：`quote_engine.py` 的 base/late tier 已由
`test_mid_horizon.py` 钉住——12h 以上 NO 20 股、12h 内 NO 200 股、且
min-leg=0.80 时不会生成裸 cheap-YES 报价。

证据：`quote_capacity_7w_2026-10-24.json`、`quote_capacity_probe.py`、
`test_quote_capacity_probe.py`、`test_mid_horizon.py`。

## 367. 严格结算后的目标风险结构：事件/城市集中度更高，七窗我方绝对额 131.4%（2026-10-24 14:5x）

用 §365 的 exact-0/1 结算重算目标活动，结果如下：

| 口径 | 目标七窗 strict | 我方 q1 cap100 七窗 |
|---|---:|---:|
| 条件 / 事件 | 2,317 / 449 | — / 219 |
| 股数 / 买入额 | 268,510 / $136,867 | 29,089 / $23,602 |
| realized | **+$1,398.22** | **+$1,837.62** |
| 单位 edge | **0.5207c** | **6.32c** |
| 正 / 负事件 | **235 / 214（52.3% 正）** | **203 / 16（92.7% 正）** |
| top1 / top5 事件利润占比 | **13.1% / 52.9%** | 5.76% / 23.18% |
| 正城市 | **30 / 49** | **43 / 49** |
| top5 城市利润占比 | **61.5%** | 46.8% |

- 目标七窗绝对额从旧口径 +$1,460.67 降到 **+$1,398.22**；我方由目标的
  125.8% 升到 **131.4%**。目标股数仍是我方 9.23 倍，单位 edge 只有 0.52c。
- 严格口径下目标的风险集中度反而更高：top5 事件占 52.9%、top5 城市占
  61.5%，49 个城市只有 30 个正；我方分别为 23.2%、46.8%、43/49。
- 八窗目标 **494 个事件中 252 正（51.0%）**、top5 事件占 46.0%、
  正城市 28/49；加入第八窗后事件集中度下降，但城市正比率更弱。
- 这支持“我们的窄带 NO carry 单位风险收益更好”，但不解决容量差距；
  容量扩展仍按 §366 的时间分层实验推进。

证据：`target_econ_7w_strict_2026-10-24.json`、
`target_econ_8w_strict_2026-10-24.json` 的 `groups`。

## 368. 我方八窗集中度：剔除 top5 事件后 +$1,140.87，高于目标 +$867.05（2026-10-24 15:0x）

把七窗 cap100 fill 日志与第八窗 cap100 精确回放合并，按事件重建 P&L：
**1,336 fills / 346 条件 / 33,051.08 股 / +$1,563.06 / 4.729c**，与
已报告八窗总额精确对上；2 个未决条件 / $49.40 被排除，未用 mark。

| 集中度口径 | 我方八窗 cap100 | 目标八窗 strict（已知） |
|---|---:|---:|
| 总利润 | +$1,563.06 | +$1,606.59 |
| 正 / 负事件 | **244 / 22（91.7% 正）** | 252 / 242（51.0% 正） |
| top1 事件占比 | **6.77%** | 11.40% |
| top5 事件占比 | **27.01%** | **46.03%** |
| **剔除 top5 后利润** | **+$1,140.87** | **+$867.05** |
| 正城市 | **41 / 50** | 28 / 49 |
| top5 城市占比 | **51.86%** | 57.90% |

- 目标已知八窗只比我方高 $43.53，但利润的 46.0% 来自 top5 事件；
  剔除 top5 后我方反而多 **$273.82**。这说明目标的绝对额领先目前是
  少数尾部事件驱动，不是更广基的日常 edge。
- 这不是宣布我方绝对额已领先：目标 78 个未决条件的事件界仍可把其总额
  推到 $2,362.61。它说明我们的风险结构和非尾部收益更稳，值得继续扩大
  容量，而不是复制目标的 cheap-YES/配对尾部。
- 八窗单位 edge 4.729c，仍高于 120h 生存线；但历史依然只有 8 天，
  不能替代 q200/d100 的 120h 前向门禁。

证据：`ours_8w_cap100_concentration_2026-10-24.json`。

## 369. 扩大目标活动样本：12–48h 不是偶然，24–48h 反而最强（2026-10-24 15:1x）

补采 **10-06→13 八个连续 24h 窗口**（每个 span 23.98–24.00h，行数
8,727–12,082）后，目标活动样本从 43 个文件扩到 **50 个文件 / 3,780 个
clean NO fills / 22,897 股**。这些窗口是 gitignored 运行时数据，不提交；
分析输出已存档。按成交时距关市的 edge：

| lead | NO 0.80–0.90 n / 股 / edge | NO 0.90–0.95 n / 股 / edge |
|---:|---:|---:|
| 0–3h | 36 / 179 / **+15.34c** | 17 / 84 / **+6.63c** |
| 3–6h | 29 / 159 / **+14.71c** | 33 / 164 / **+7.29c** |
| 6–12h | 69 / 378 / **+13.44c** | 66 / 410 / **+7.58c** |
| **12–24h** | 175 / 988 / **+4.65c** | 202 / 1,199 / **+4.95c** |
| **24–48h** | 517 / 3,107 / **+7.09c** | 447 / 2,617 / **+7.33c** |
| 48h+ | 242 / 1,705 / +2.95c | 94 / 599 / **+0.18c** |

- 本表已把 `target_regime_analysis.py` 的 `curPrice>=0.5` 判赢改为严格
  0/1 结算；修正后核心 0.80–0.95 数值几乎不变。扩大样本后 6h 内更强，
  12–24h 仍为正但明显降档，24–48h 是最好的中段；
  48h+ 在 0.90–0.95 基本归零。**扩展边界应是 48h，不是 72h。**
- 这仍是目标自己的成交时点/成交价，不等于我们的 maker queue 能拿到同样
  fill；但它把“12–48h 有真实先验”从 43 个稀疏样本扩成了 3,780 笔。
- 因此 §366 的时间分层实验顺序改为：先 `max24` 隔离 12–24h；若八窗
  edge≥4.0c 且绝对额≥$1,900，再跑 `max48`。不直接跳到 48h，避免把
  2.5c 的我们自身坏段和 7c 的目标先验混在一起。

证据：`target_regime_expanded_2026-10-24.txt`（sha256
`7d748d6e…0241d`）；新增原始窗口在 `data/activity_windows/2026-10-0[6-9]`、
`2026-10-1[0-3]_24h.jsonl`（gitignored）。

## 370. 目标第二组八窗更强：+$2,439 / 0.786c；近期八窗是较弱样本（2026-10-24 15:2x）

用同样的 strict 结算口径跑 **10-05→13** 另一组八个完整 24h 窗口：

| 目标八窗 | 已知 realized | 股数 | edge | 覆盖 | 正事件 | top5 事件占比 | 正城市 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **10-05→13** | **+$2,439.22** | 310,422 | **0.786c** | 99.8% | **302/512（59.0%）** | 28.9% | 35/49 |
| 10-14→22（近期，文件 10-15..22） | +$1,606.59 | 309,588 | 0.519c | 98.75% | 252/494（51.0%） | 46.0% | 28/49 |

- 目标两组八窗的股数几乎一样（约 31 万股），但绝对额差 **$833**、单位 edge
  差 **51.4%**。因此近期八窗 +$1,606.59 是较弱样本，不能把它当作目标的
  固定收益基线，也不能用我方单组八窗的 97.3% 宣称长期接近。
- 10-05→13 的 top5 事件只占 28.9%，近期占 46.0%；目标的尾部依赖本身也
  随时期变化。**“目标靠 top5 才领先”只对近期样本成立，不能外推。**
- 资金循环扩大后（28 个 >=20h 窗口）：目标买入中位 **$20,434/天**，结构性
  流入中位 $21,005/天，峰值净流出中位 **$637**、p90 $1,347、最大 $2,099。
  它用很低的现金占用做到约 31 万股/8 天，容量/周转优势仍是真实差距。
- 可重复的 actionable 部分仍是干净 NO carry：扩大活动样本后的 12–24h
  **+4.65c/+4.95c**、24–48h **+7.09c/+7.33c**。继续按 §369 的时间分层
  实验推进；不因近期目标较强/较弱去改 q200 或 gate。

证据：`target_econ_8w_1005_1013_strict_2026-10-24.json`、
`target_capital_cycle_2026-10-24_expanded.json/.txt`、
`target_longterm_persistence_2026-10-24_expanded.txt`。

## 371. max24 容量实验预注册：参数、窗口、门槛已冻结（2026-10-24 15:3x）

在扩张目标样本后，12–24h 的 target clean-NO 先验为 **+4.65c（0.80–0.90）
/ +4.95c（0.90–0.95）**；我们自己的旧 `max24-minus-max12` 增量只有约
2.2c。两者差异需要由我们的真实 queue/fill 回放裁决，不能拿目标先验代替。

已冻结实验 `q20_late200_max24`：

- 八个窗口 10-14T12→22T12，point-in-time allow-list 5,954 条（sha256
  `43c36a38…5e71dc`），settle cutoff 10-24T12Z。
- 单引擎：12–24h `size20`，≤12h `late-size200`，0.90–0.95 `premium67`，
  min3/max24、spread4、cap500、depth100、queue1+sticky、ladder3 budget、
  book300/cycle30、$7.5K exposure。
- 通过门槛：八窗绝对额 **≥$1,900**、unit edge **≥4.0c**、正窗 ≥6/8、
  结算覆盖 ≥95%、maxevent ≤$500、maxinv ≤$7,500。若通过，才继续 max48；
  且仍须 q200/d100 120h gate 通过，才允许前向臂/实盘讨论。
- **当前不执行**：官方前向样本仍在跑；重型回放必须放到独立低负载环境，
  或等 10-28/10-29 gate 后。

证据：`prereg_q20_late200_max24_2026-10-24.json`。

## 372. 目标 3h 细分：24–48h 基本全域为正，48–51h 转负；不做小时级切窗（2026-10-24 15:4x）

把严格结算后的目标 clean-NO 按 3h 细分（0.80–0.95，diagnostic only）：

- **0.80–0.90**：12–15h **+15.05c**、15–18h +5.25c、18–21h **−9.97c**、
  21–24h +9.42c；24–48h 的 8 个 bin 中 6 个明显正（+7.23 到 +15.32c），
  24–27h 只有 +1.19c、30–33h −0.04c。18–21h 只有 **228 股 / 39 笔**，
  不足以支持切窗或跳过。
- **0.90–0.95**：12–15h +7.71c、15–18h −0.71c、18–21h +6.82c、
  21–24h +5.30c；**24–48h 的 8 个 bin 全部为正**（+5.57 到 +8.53c），
  比 0.80–0.90 更平滑。
- **48–51h**：0.80–0.90 **−1.25c**、0.90–0.95 **−0.44c**。这直接支持
  把扩展边界冻结在 48h，不纳入 48h+。

**决策：** 不新增 18–21h 跳过规则，也不按 3h bin 改 size；这些 bin 只有
93–841 股，切窗是过拟合。max24 继续用统一 `size20` 的 12–24h 小型 sleeve，
24–48h 只有在 max24 通过后才单独回放。目标 24–48h 的细分正收益提升了
max48 的先验，但不改变当前实验顺序。

证据：`target_regime_expanded_2026-10-24.txt` 的 fine 3h bins。

## 373. 目标时间窗事件 bootstrap：24–48h 稳健，12–24h 整体跨零（2026-10-24 15:5x）

按 city-date event 重采样 10,000 次（不是按 fill，避免同事件相关桶虚增置信度）：

| cohort | events | fills | 股数 | edge | 95% CI | top5 事件占比 |
|---|---:|---:|---:|---:|---:|---:|
| 12–24h 全带 | 95 | 377 | 2,188 | +4.81c | **−1.11 … +9.53c** | 49.3% |
| 12–24h 0.80–0.90 | 55 | 175 | 988 | +4.65c | **−6.12 … +13.49c** | 106.9%* |
| 12–24h 0.90–0.95 | 54 | 202 | 1,199 | +4.95c | **+0.58 … +7.24c** | 45.4% |
| **24–48h 全带** | **197** | **964** | **5,724** | **+7.20c** | **+3.50 … +10.18c** | **19.7%** |
| 24–48h 0.80–0.90 | 128 | 517 | 3,107 | +7.09c | +0.36 … +12.67c | 29.7% |
| **24–48h 0.90–0.95** | **111** | **447** | **2,617** | **+7.33c** | **+6.25 … +8.00c** | **22.6%** |

*top5 超过 100% 说明总利润被少数负事件抵消，正是低带 12–24h 不稳健的表现。

**结论：** 12–24h 只能当诊断 sleeve，不能把 +4.65c 当成可靠增量；0.90–0.95
的 CI 为正但样本只有 1,199 股，也不应据此直接切带。**24–48h 才是容量主段**，
尤其 0.90–0.95 的 CI 很窄、top5 只有 22.6%。max24 实验仍先跑，但预期是
“验证我们自己的 queue”；若通过，max48 优先级最高。预注册已加入上述诊断项。

证据：`target_regime_expanded_2026-10-24.txt` 的 event bootstrap by horizon。

## 374. 24–48h 跨月跨城市稳定，12–24h 不稳定；max48 升为主实验（2026-10-24 16:0x）

把目标 clean-NO 0.80–0.95 按成交月份和城市拆开（严格 0/1、50 个活动样本）：

| 口径 | 12–24h | 24–48h |
|---|---:|---:|
| 月份 edge | 6 月 +14.49c、**7 月 −8.12c**、10 月 +7.99c | **6/6 月正：+3.25 到 +17.47c** |
| 正城市 | **34 / 39** | **45 / 48** |
| top1 / top5 城市占比 | 19.8% / **70.3%** | 9.3% / **35.2%** |
| 事件 bootstrap CI | −1.11 … +9.53c | **+3.50 … +10.18c** |

- 12–24h 的均值 +4.81c 被 6 月/10 月少数正段拉高，7 月明显为负、top5 城市
  占七成；它只能做诊断 sleeve，不能当主容量。
- 24–48h 在六个月全部为正，45/48 城市为正，top5 城市只占 35.2%，
  top5 事件只占 19.7%；这是目前最稳健的容量段。
- **实验优先级调整：** max48 升为主容量实验，max24 降为隔离诊断。两者仍
  都必须等 q200/d100 120h gate；max48 还要等 10-24/25 全部结算，不可用
  mark。max48 先用统一 `size20` 覆盖 12–48h，结果中单独拆出 24–48h。

> **§376 更新：** 分带证据显示 24–48h 高带全市场只有 +1.13c，max48 从主实验
> 降为全带对照；独立低带 `low24_48_nostable` 升为主候选。max24 仍为诊断。

证据：`target_regime_expanded_2026-10-24.txt` 的 horizon month/city stability。

## 375. 目标 24–48h 微结构：高 edge 来自小单与选桶，size20 已是观测上限（补充审计，2026-10-24 15:3x）

用 50 个活动样本（3,780 笔 clean NO 0.80–0.95，22,897 股）按距关市时间拆开后，
24–48h 的 +7.20c 不是某个异常小时造成的，但成交结构很窄：

| lead | fills | 股数 | 胜率 | 均价 | edge |
|---|---:|---:|---:|---:|---:|
| 12–24h | 377 | 2,188 | 94.1% | 0.8933 | **+4.81c** |
| **24–48h** | **964** | **5,724** | **95.5%** | **0.8825** | **+7.20c** |
| 48h+ | 336 | 2,304 | 88.1% | 0.8585 | +2.23c |

24–48h 按成交股数拆：

| 单笔股数 | fills | 股数 | 胜率 | edge |
|---|---:|---:|---:|---:|
| **<5** | 119 | 291 | 99.6% | **+10.98c** |
| **5–10** | 783 | 4,657 | 96.2% | **+7.75c** |
| 10–20 | 61 | 756 | 89.3% | **+2.13c** |
| 20–50 | 1 | 20 | 100.0% | +15.00c |

- 24–48h 的 clip 中位数 **5 股**、p90 **8 股**、p99 **15 股**、最大 **20 股**。
  低带 0.80–0.90 的 10–20 股桶为 **−0.48c**，premium 0.90–0.95 的同一桶为
  +8.13c；因此 **低带 base size20 是安全上限，不应在 max48 首轮放大到
  50/100**。max48 的 0.90–0.95 仍继承 q200 的 premium67；目标 24–48h 的
  20–50 股桶只有 1 笔/20 股，样本不足，回放必须单独拆高带 fill size。
- 12–24h 的 10–20 股桶更差：**12 笔 / 149 股 / −20.37c**；5–10 股为 +6.50c。
  因此 max24 若用统一 size20，本身就可能被较大的逆向成交拖累；max24 失败不能
  直接等同于“12–24h 时段无效”。这也是 max24 只做诊断、max48 做主实验的原因之一。
- 目标 24–48h 每个活动文件只有 **19.28 fills / 114.5 股**，它在这个段不是容量
  竞争者；目标的总规模来自 paired/cheap-tail 等其他腿。我们的机会是保留同一
  选桶 edge，同时从全市场 24–48h 的约 **42,049 股/天** print 中拿到更多成交，
  而不是复制它的 5 股节奏。
- 作为对照，10-14→22 的 24–48h 全市场 crossing print（7,271 笔）按规模桶的 edge 只有
  **+1.4c 到 +3.7c**，明显低于目标 clean NO 的 +7.2c；目标的高 edge 不是“24–48h
  这个时间点”本身，而是**条件选择/选桶**。我方 q200 fill log 在 6–12h 的
  0.90–0.95 已达到 **+7.11c / 99.5% 胜率**（cap100 过滤前的 fill 口径），说明
  同样的 favorite-carry 选择效应我们已经具备；max48 要验证的是 queue/fill 与容量，
  不是重新寻找 alpha。

| 口径 | 低带 0.80–0.90 | 高带 0.90–0.95 |
|---|---:|---:|
| 目标 24–48h | 均价 0.8489 / 胜率 92.0% / **+7.09c** | 均价 0.9225 / 胜率 99.6% / **+7.33c** |
| 我方 q200 6–12h（cap100 过滤前） | 0.8468 / 91.2% / **+6.48c** | 0.9240 / 99.5% / **+7.11c** |

  两组的均价和胜率几乎重合；差别主要在目标把同一套经济学提前到 24–48h，并且
  单笔只有 5–10 股。这进一步支持 max48 是“容量前移”实验，不是新 alpha。
- 补充 book 诊断（10-15→22，48 笔目标 24–48h clean fills，33 笔可匹配 900s 内
  book）：**15 笔 at ask、10 笔 at bid、5 笔 below bid、2 笔 bid-mid、1 笔
  mid-ask**；相对 mid 的均值只有 **+0.21c**、中位 +0.50c，touch depth 中位
  **15.3 股**。这说明目标也不是纯被动 maker，选桶比排队更重要；但样本只有 33 笔，
  不足以据此新增城市/小时过滤。
- 24–48h 容量补充扫描（10-14→22，7 天，深度<100 且 spread<4c，已结算）：
  **7,527** 笔 crossing print 中 **4,001** 笔有可用 book，合计 **21,228 股/天**；
  按 `size20` 每笔最多吃 20 股的**毛上限 7,802 股/天**，这批 print 的
  edge **+5.12c**（中位 15 股、p90 87.5 股）。这是上限，不是 fill 回放；
  但即使只捕获其中一小部分，也高于补足目标绝对额所需的约 1,000 股/天量级。
  该结果支持 max48 继续使用 depth100 + spread4 + size20。
- 再加 max48 的 `stable3h<=3c` 后（300s book、三层逐步收紧）：

| 过滤 | prints | 股/天 | edge |
|---|---:|---:|---:|
| 有 300s book | 5,640 | 32,028 | +3.76c |
| + spread<4c + depth<100 | 3,855 | 20,317 | +4.82c |
| + stable3h<=3c | 2,852 | 16,103 | +4.01c |
| **全部三层** | **2,014** | **10,346** | **+4.33c** |

  全过滤后的 size20 毛上限 **3,944 股/天**，中位 15 股。容量仍高于补足缺口
  所需的约 1,000 股/天，但 edge 只有 +4.33c，且要拿到约 **9.4% 的全过滤
  print 股数**或 **24.6% 的 size20 毛上限**才能产生 $42/day。q200 历史
  6–12h 捕获率约 8.8%，因此 max48 是**紧但可测试**的候选，不是稳过的结论。
- 目标自己的 69 笔近期 24–48h 成交只有 **17.0% 股数**满足 stable3h、
  **3.5%** 满足全部三层；max48 不能依赖复制目标成交，必须从更广的市场
  print 流里选桶。目标先验提供了时段，但不能直接等同于我们的 fill rate。
- 分窗口复核 24–48h：**10-14→22 九个 24h 文件 +9.64c（81 fills / 521 股）**，
  **10-06→13 八个 24h 文件 +9.74c（167 fills / 992 股）**；两段一致，说明
  全 50 样本的 +7.20c 不是近期转弱，近期八/九窗反而更强。样本仍小，不能替代
  我们自己的 fill 回放，但进一步支持 max48 的近期先验。
- 对目标自己的 24–48h 成交做 size 上限反事实（每笔最多 5/10/15/20 股）：
  edge 分别为 **+7.47 / +7.23 / +7.19 / +7.20c**，50 样本总 P&L
  **$337 / $403 / $411 / $412**。`size20` 保留 cap10 约 **97.8%** 的总额，
  edge 几乎相同；没有证据为了低带 10–20 股的小损失把 max48 缩到 size10。
- 把关口换成所需成交量：八窗从 +$1,563 推到 **+$1,900** 只需多 **$337**，
  即 **$42/day**；按 3/4/5c 分别需要约 **1,404 / 1,053 / 823 股/天**，
  只占过滤后 21,228 股/天的 **6.6% / 5.0% / 3.9%**，或 size20 毛上限
  7,802 股/天的 **18% / 13.5% / 10.5%**。容量不是瓶颈，queue/fill 才是。
- 参照 q200 历史：6–12h 实际捕获约 19,420 股 / 7 天 = **2,774 股/天**，对同期
  6–12h print 容量约 31,678 股/天，捕获率约 **8.8%**。若 max48 在 24–48h 能拿到
  类似比例，即约 **1,868 股/天**，按 3–5c 足以跨过 +$337 的缺口；但 size20
  的队列捕获率可能低于 size200，必须以回放为准。
- allow-list 覆盖核验：近期 10-14→22 的目标 24–48h 共 **81 笔 / 521 股**，其中
  **69 笔 / 440 股（84.5%）** 在冻结的 5,954 条 allow-list 内，内部 edge
  **+9.91c**；其余 12 笔 / 81 股为 +8.15c。max48 能访问近期目标流量的约
  85%，不需要为这批先验扩大 allow-list。全 50 样本只有 8% 在 allow-list 内，
  是因为较早月份不在本次冻结 universe，不应拿来否定近期实验。
- allow-list 内再叠 `spread<4c + depth<100`：69 笔/440 股中，44 笔有 900s 内
  book；其中 **33 笔 / 198 股（占总股数 45.0%）** 同时满足两个过滤，edge
  **+10.86c**。另有 **25/69 笔没有可用 book**，这是历史盘口覆盖缺口，不能当作
  “不会成交”；max48 必须依赖全市场 print 流，而不是只追目标成交。按 max48
  实际使用的 **300s** book-age 复算：43 笔/269 股有 book，叠过滤后
  **32 笔/193 股（43.9%）**，edge **+10.89c**；与 900s 结果几乎相同。14 个
  条件都至少有一份 book，缺口主要是成交时点附近的 stale snapshot。

**决策：** max48 保持统一 `size20` 先跑，不增加 50/100 股首轮臂。目标自身的
cap5/10/15/20 反事实也没有给出缩到 size10 的理由；只有在 max48 的 fill log
显示低带 10–20 股实际为负时，才另开 size10 诊断，且不得用本节的 33 笔执行
样本单独改 gate。当前仍等 q200/d100 120h gate，NO-GO 不变。

> **§376 后续更正（以此为准）：** 分带扫描发现 24–48h 高带全市场 print 只有
> +1.13c，拖累整体；max48 降为全带对照，低带独立 sleeve 升为主候选。

证据：`target_horizon_size_2026-10-24.json/.txt`、
`target_24_48h_capacity_2026-10-24.txt`、`scripts/target_horizon_size.py`；
tests `scripts/test_target_horizon_size.py`（3 passed）。

## 376. 分带结论：24–48h 低带可做，高带不可机械外推；low24_48_8085 升为主候选（2026-10-24 15:5x）

> **10-24 16:4x 口径更正：** 本节 24–48h 的 shares/day 均把 8 个 24h 窗口
> 误除以 7 天，日容量高估 **14.3%**；总 P&L、edge、正窗数和门槛不变。
> 更正读数见 §378：0.80–0.85 为 **683.4 股/天**、0.80–0.90 为
> **1,548.6 股/天**。以下 daily 数字只作旧快照保留。

在同一次 10-14→22、7 天、已结算、300s book、spread<4c、depth<100 的扫描里，
把 low band 0.80–0.90 和 high band 0.90–0.95 互斥拆开后，结论与全带平均完全不同：

| 口径 | 股/天 | size20 毛上限/天 | edge |
|---|---:|---:|---:|
| **低带 0.80–0.90** | **11,724** | **3,932** | **+7.53c** |
| 低带 stable3h | 5,020 | 1,791 | +7.75c |
| 低带 unstable | 6,704 | 2,142 | +7.36c |
| **高带 0.90–0.95** | **8,593** | **3,563** | **+1.13c** |
| 高带 stable3h | 5,326 | 2,154 | +1.11c |
| 高带 unstable | 3,267 | 1,409 | +1.17c |

- 低带的 stable/unstable edge 几乎一样（+7.75c 对 +7.36c），但 stable3h 把容量
  砍掉一半以上；因此低带 sleeve 不需要 stable3h。高带无论 stable 与否都只有
  +1.1c，继续把 0.90–0.95 挂到 24–48h 只会稀释低带。
- 目标高带 24–48h 的 +7.33c 是它的选桶/预测优势，不是全市场可机械复制的
  carry；目标低带 +7.09c 则与全市场低带 +7.53c 基本一致，可直接作为我们的
  结构先验。
- 先验证 0.80–0.90 的容量版本；进一步按价格拆开后，0.80–0.85 的保守下界
  更干净：**781 股/天 / +9.03c / $493 per 7d / 6-of-8 正窗**，两个负窗
  仅约 **−$10**；0.85–0.90 只剩约 **950 股/天 / +2.4c / 5/8 正窗**，
  正是它拖累了宽版。因此 **0.80–0.85 窄带升为主候选**
  （`prereg_q20_low24_48_8085_2026-10-24.json`），0.80–0.90 保留为容量
  对照（`..._nostable...`）。窄带用 **$3K exposure**，贡献门槛 ≥$350、
  edge ≥4c、6/8 正窗、覆盖 ≥95%、maxinv ≤$3K。
- 低带 sleeve 只需要 $43.75/day 就能补 $350；宽版按 7.53/5/4c 分别需要约
  **581 / 875 / 1,094 股/天**，只占全市场低带 11,724 股/天的
  **5.0% / 7.5% / 9.3%**，或 size20 毛上限 3,932 的
  **14.8% / 22.3% / 27.8%**。q200 历史 6–12h 捕获率约 8.8%；若低带 sleeve
  类似，8 窗贡献约 **$600**，高于 $350 门槛。窄带按 9.03c 只需约
  **485 股/天**。仍需 fill 回放确认。
- **保守 queue 下界**（只假设 print 先吃掉 touch depth、剩余部分最多吃 20 股，
  忽略快照之间的 queue 衰减）：10-14→22 的低带 24–48h 仍可捕获
  **941 prints / 12,389 股 / 7 天 = 1,770 股/天 / +5.36c / $664**。
  按 size：20–50 股桶 1,263 股/天 +5.24c、10–20 桶 309 股/天 +5.36c、
  5–10 桶 138 股/天 +6.74c；渠道上 mint 1,704 股/天 +5.39c、direct
  66 股/天 +4.74c。它是所需 581 股/天的约 **3 倍**，不是精确回放，但说明
  “先吃 queue 再成交”的保守假设下仍有足够容量。事件集中度：250 个事件，
  top1 **10.7%**、top5 **31.9%**、34 个负事件；没有单事件过度集中。
- 同一保守下界的资本占用（全部持有到结算，不考虑 merge/pair completion）：
  买入成本 **$10,550 / 7 天**，峰值开仓成本 **$3,612**，单事件峰值
  **$440**（低于 $500 事件上限）。因此低带 sleeve 用 **$5K** 账户已有
  缓冲；q200 历史峰值库存约 $4.9K，两者历史峰值相加约 **$8.5K**，组合
  测试账户约 **$10K** 足够。实际 pair completion 可能进一步降低占用，但
  这只是资本估算，不是实盘许可。
- 窄带 0.80–0.85 的保守下界资本：**422 fills / 5,467 股 / 7 天**，买入成本
  **$4,487**，峰值开仓 **$1,553**，单事件峰值 **$129**；164 个事件，
  top1 **5.7%**、top5 **24.6%**、19 个负事件。$3K sleeve 有充足缓冲；
  与 q200 历史峰值库存约 $4.9K 相加约 **$6.5K**，$10K 账户足够。
- 窄带窗口稳定性：**6/8 正窗**，两个负窗只有 **−$9.50 / −$10.15**，其余
  +$33.36 到 +$110.56；总 +$493.45。宽版的两个负窗是 −$61.94 / −$63.08；
  窄带的风险分布明显更干净，但仍只是保守下界，需全回放。
- 保守下界按八个历史窗口拆开：**6/8 正窗**，10-14 **−$61.94**（81 fills /
  1,212 股）、10-20 **−$63.08**（仅 32 fills / 427 股），其余窗口
  +$4.47 到 +$237.81；总 +$664.31。它刚好满足 6/8 门槛，**再多一个坏窗
  就会失败**；10-20 的负值还是小样本。全回放必须验证，不能把 6/8 当成稳过。
- 同时保留组合变体 `prereg_q20_low48_high12_2026-10-24.json`：低带到 48h，
  高带只在 12h 内，用 `premium_max_hours` 实现；这是诊断/对照，不是首选。
  原 `q20_late200_max48` 保留为全带对照，max24 继续只是诊断。
- 代码已加 `premium_max_hours`（initiation-only，pair completion 仍可补腿），
  并在 `quote_engine`/`shadow`/`pair_shadow_replay` 打通；单元测试覆盖
  “13h 低带 20 股、13h 高带不报、10h 低带 200 股、10h 高带 67 股”。

证据：`max48_band_stable_size_2026-10-24.txt`、
`low24_48_price_split_2026-10-24.txt`、`low24_48_8085_capital_2026-10-24.txt`、
`prereg_q20_low24_48_8085_2026-10-24.json`、
`prereg_q20_low24_48_nostable_2026-10-24.json`、
`prereg_q20_low48_high12_2026-10-24.json`；代码 tests 见 §375 与本轮提交。

## 377. 目标 NO 共现过滤器样本内有效、第八窗反向失败；否决（2026-10-24 16:2x）

假设：目标地址在同一个条件先买过 NO 0.80–0.90，且距我方首笔 NO 成交不超过
12h，能否作为选条件过滤器。严格按因果时点统计，只接受目标成交时间 **早于**
我方首笔成交；同秒和之后的成交全部排除。比较同一批我方 q1 NO 0.80–0.95
成交的结算 edge。

七窗样本内看起来很强：

| 组 | 条件 | 股数 | P&L | edge | 胜率 |
|---|---:|---:|---:|---:|---:|
| 目标 12h 内先买 NO 0.80–0.90 | 142 | 16,076 | +$1,659.8 | **+10.32c** | 96.5% |
| 无目标共现 | 158 | 11,759 | +$292.1 | +2.48c | 93.3% |

- 逐窗 edge 差均值 **+10.30c**，5/7 为正；即使剔除 10-14，仍有
  **+4.31c / 4-of-6**。这正是最容易误判为“目标活动可作过滤器”的形态。

但把该假设直接放到第八窗 **10-21→22** 做样本外，方向反转：

| 第八窗组 | 条件 | 股数 | P&L | edge | 胜率 |
|---|---:|---:|---:|---:|---:|
| 目标先买 NO 0.80–0.90 | 15 | 1,131 | **−$405.6** | **−35.85c** | 48.8% |
| 无目标共现 | 34 | 1,990 | +$161.2 | +8.10c | 100% |

样本外组正好包含了 SF/Miami 两个 200 股全损尾部，七窗“更高 edge”没有跨窗
稳定性。**结论：否决该过滤器，不加入 q200/d100、不新增前向臂；目标活动仍只作
行为观察，不作选条件信号。** 这是对 `target_copy_signal` 的独立补充：不仅跟单
成交不行，目标同条件共现也不能当因果 alpha。

复现：`scripts/target_coactivity_filter.py`；测试
`scripts/test_target_coactivity_filter.py`（6 passed）；证据
`target_coactivity_filter_2026-10-24.json`。仍 **NO-GO**，等待 120h gate。

## 378. 24–48h 容量口径更正：八窗被除以 7 天，日容量高估 14.3%；总 P&L/edge 不变（2026-10-24 16:4x）

复核原始生成命令时发现，24–48h 分析覆盖的是 **2026-10-14T12Z→2026-10-22T12Z
的 8 个完整 24h 窗口**，但 `low24_48_queue_lower`、`low24_48_8085_capital`、
`target_24_48h_capacity` 和 `max48_band_stable_size` 都把股数除以了 **7 天**。
因此所有 shares/day 被高估 **8/7 = 14.3%**；总股数、总 P&L、单位 edge、窗口
正负和事件集中度不受影响。现保留旧文件作时点证据，并新增可复现脚本：
`scripts/low_band_queue_lower.py`（7 tests passed），它固定按 8 天输出并报告
可执行 print 的结算覆盖率。

旧快照的更正读数：

| 口径 | 总股数 | 总 P&L | edge | 旧股/天 | 正确股/天 | 正窗 |
|---|---:|---:|---:|---:|---:|---:|
| **0.80–0.85** | 5,467.1 | +$493.45 | +9.03c | 781.0 | **683.4** | 6/8 |
| 0.80–0.90 | 12,388.6 | +$664.31 | +5.36c | 1,769.8 | **1,548.6** | 6/8 |
| 全市场目标 24–48h qualified | 148,598 | — | +5.12c | 21,228.3 | **18,574.8** | — |
| 0.80–0.90 print | 82,069 | — | +7.53c | 11,724.2 | **10,258.7** | — |
| 0.90–0.95 print | 60,152 | — | +1.13c | 8,593.1 | **7,519.0** | — |

- 窄带需要的 485 股/天不变（$350 / 8 天 / 9.03c）；更正值 **683 股/天**，
  余量从 1.61× 降到 **1.41×**，仍然高于门槛。宽版 1,549 股/天 对 581 股/天，
  余量 2.66×。**门槛、预注册参数、正窗要求均不改。**
- 用 **2026-10-24 16:27 settlement cache** 重跑同一脚本（新增了后来才结算的
  条件，不是单纯换除数）：0.80–0.85 为 **469 fills / 6,042.2 股 / +$547.82 /
  +9.07c / 7-of-8 / 1,660 峰值开仓**；0.80–0.90 为 **960 / 12,606.6 /
  +$758.58 / +6.02c / 6-of-8 / 3,637 峰值开仓**。这是更完整的结算快照，
  不能和旧快照直接当作策略改善。可执行 print 的结算覆盖为 **228/228** 条件、
  100% 股数（0.80–0.85）和 **375/375** 条件、100% 股数（0.80–0.90）；
  95% 门槛不是靠丢弃未决可执行 print 达到的。
- 再用 prereg 的 **5,954 条 allow-list** 对齐：两个低带都是 **100% 可执行
  股数在 allow-list 内**（0.80–0.85：6,042.2 股；0.80–0.90：12,606.6 股）。
  因此回放不会因为 universe 口径少掉这批容量。
- 旧快照 max open 为 0.80–0.85 **$1,552.69**、0.80–0.90 **$3,612.43**；
  新快照为 **$1,659.97 / $3,637.13**。$3K sleeve 仍够，q200 历史约 $4.9K
  合计约 $6.6K，$10K 账户仍有缓冲。

**结论：** 数据错误已修正，且没有推翻 low24_48_8085；它仍只是保守容量先验，
不是回放通过。完整 queue replay 和 q200/d100 120h gate 仍是推广前提。

证据：`low24_48_day_count_correction_2026-10-24.json`、
`low24_48_8085_repro_2026-10-24.txt/.json`、
`low24_48_08090_repro_2026-10-24.txt/.json`。

## 379. 20h 前向账本审计：三条臂干净，h8l3j20 有一笔 1.04 股重复；不影响门禁（2026-10-24 16:4x）

对四条主前向臂重跑 `ledger_audit`（不使用 `--prune-dups`，避免在 120h 样本中途改账）：

| 臂 | real mismatch | stale | rounding | dup groups |
|---|---:|---:|---:|---:|
| `h8l3j100_8095` | 0 | 0 | 39 | 0 |
| `h8l3j20_8095` | 0 | 0 | 24 | **1** |
| `h12q200m3c500_8095` | 0 | 0 | 13 | 0 |
| `h12q200m3c500d100_8095` | 0 | 0 | 12 | 0 |

- `h8l3j20` 的重复组是 **1.04 股 NO @0.934**（print_ts 1792810641），
  同一 tape 只有一笔；事件在 11:00:45 和 11:54:09 各记一次，state 与 replay
  自洽地都包含两次。这是已知的旧重复类别（§353），不是本轮新账错。
- 最大 P&L 影响约 **−$0.97 到 +$0.07**，不可能改变 120h 的 $2K 买入 /
  200 fills / 3.83c 门；`h8l3j100` 这个绝对收益主候选完全干净。
- **决策：** 不在前向窗口中途停盘改账，避免制造新的报价缺口；把该组列为
  gate 时的 sensitivity item，若 `h8l3j20` 最终卡在边界，再按“排除重复”
  重算一次。当前 **NO-GO** 不变，门槛不降。

证据：`ledger_audit_forward_2026-10-24T0838Z.json`；
gate/连续性测试 `test_carry_gate.py`、`test_forward3_gate.py`、
`test_forward_gap_report.py` 共 15 passed。

## 380. 24–48h 低带三窗 smoke test：引擎跑通，2/3 正但坏窗亏损；不是门禁结论（2026-10-24 16:5x）

在 **不改变当前前向样本** 的前提下，用预注册命令对 **10-14、10-16、10-18**
三个窗口跑了 `pair_shadow_replay.py`。这是引擎/参数 smoke test，不是完整八窗
回放，也不能据此晋级。配置：NO 0.80–0.85、size20、min24/max48、spread4、
depth100、queue1/sticky、ladder3、allow-list 5,954、$3K exposure。

| 窗口 | fills | 股数 | 买入$ | realized | edge | 结算覆盖 | maxinv |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10-14→15 | 86 | 1,069 | $812 | **−$66** | **−6.17c** | 100% | $732 |
| 10-16→17 | 148 | 1,830 | $1,289 | **+$158** | **+8.63c** | 100% | $1,072 |
| 10-18→19 | 168 | 2,106 | $1,584 | **+$228** | **+10.83c** | 100% | $1,378 |
| **三窗合计** | **402** | **5,005** | **$3,685** | **+$320** | **+6.39c** | **100%** | **$1,378** |

- 三窗 **2/3 正**、总 edge **+6.39c**，高于 4c 长期门；但 10-14 是真实负窗，
  且 20–50 股桶在该窗为 **−7.68c**，说明尾部/regime 风险没有被下界抹掉。
- 窄带保守下界在三窗合计为 2,667 股 / +$251.61 / 9.43c；实际 replay 成交更多
  （5,005 股）、总 P&L 更高，但单位 edge 更低，符合“下界不是精确回放”的预期。
- 10-16 的 NO-only clean fill（65 笔 / 830 股）聚合 **+14.17c**；10-14 的
  20–50 股桶为负，不能只看正窗。
- 三窗不是 6/8 门，也不是完整八窗；**完整 replay 仍等待 q200/d100 120h
  gate 和 95% 结算覆盖；不新增前向臂、不改参数、不上实盘。**
- 三次 smoke test 期间（每次约 15–17 秒），前向 heartbeat 仍为 **0 个
  ≥90s 缺口**，没有制造新的报价断档。

证据：`low24_48_8085_smoke_10-14_2026-10-24.txt/.json`、
`low24_48_8085_smoke_10-16_2026-10-24.txt/.json`、
`low24_48_8085_smoke_10-18_2026-10-24.txt/.json`。仍 **NO-GO**。

## 381. 24–48h 低带完整八窗 replay：点估计过门，但未决仓位使门槛仍不干净（2026-10-24 16:5x）

在三窗 smoke test 之后，按预注册命令无缝补齐 **10-15、10-17、10-19、10-20、
10-21** 五个窗口，得到 `10-14→22` 的完整八窗 replay。参数、allow-list、
settle cutoff 和门槛均未改；每个 `.txt` 有两个同结果 section，只取第一个
`h8s5_i0`，没有重复计数。JSON 的单个 `summary` 是第二个同结果 section，数值一致。

| 窗口 | fills | 股数 | 买入$ | realized | edge | closed_cov | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10-14→15 | 86 | 1,069 | $812 | **−$66.36** | **−6.21c** | 100.00% | $732 | $92 |
| 10-15→16 | 132 | 1,756 | $1,388 | **+$126.69** | **+7.22c** | 100.00% | $1,313 | $251 |
| 10-16→17 | 148 | 1,830 | $1,289 | **+$157.79** | **+8.62c** | 100.00% | $1,072 | $199 |
| 10-17→18 | 157 | 1,971 | $1,463 | **+$109.10** | **+5.54c** | 100.00% | $1,307 | $145 |
| 10-18→19 | 168 | 2,106 | $1,584 | **+$227.74** | **+10.82c** | 100.00% | $1,378 | $185 |
| 10-19→20 | 121 | 1,851 | $1,414 | **+$68.16** | **+3.68c** | 100.00% | $1,347 | $402 |
| 10-20→21 | 170 | 2,187 | $1,593 | **−$46.79** | **−2.14c** | 95.91% | $1,318 | $193 |
| 10-21→22 | 79 | 990 | $799 | **+$17.35** | **+1.75c** | 93.20% | $778 | $133 |
| **八窗合计** | **1,061** | **13,759** | **$10,341** | **+$593.67** | **+4.31c** | **98.84%** | **$1,378** | **$402** |

按预注册的 **总点估计** 逐项核对：

- 增量贡献 **+$593.67 ≥ $350**：通过；
- 单位 edge **+4.31c ≥ 4.0c**：通过，但只高 **0.31c**；
- 正窗 **6/8**：通过（负窗为 10-14、10-20）；
- 总结算成本覆盖 **98.84% ≥ 95%**：通过；
- maxinv **$1,377.57 ≤ $3,000**、maxevent **$401.85 ≤ $500**：通过。

复核未决条件时，Los Angeles 10-23 的 `68–69°F` 已明确结算为 **NO**（36.056 股，
真实赢），已写入永久 settlement cache，并用原预注册命令重跑 10-21；旧 10-21
结果保留在 6f10320，新的 refresh 结果替换上表。这个更新只消除一个已知结算，
不改参数或门槛。

**但这不是干净的最终门禁通过。** 10-20 和 10-21 仍有 **$119.46** 未决成本
（占八窗买入 **1.16%**，只剩 Shenzhen 10-22 和 Hong Kong 10-23 两个条件）；
10-21 单窗 `closed_cov=93.20%`。这些仓位没有用
mark、近 0/1 或假 0/1 补齐，realized 中只计真实结算。按逐条件 YES/NO 结果做
严格边界（不是事件假设），未决部分贡献为 **−$119.46 到 +$23.01**：

- 若两个未决 NO 都输：八窗 **+$474.21 / 3.45c**，edge 和 6/8 门槛都会失败；
- 若两个未决 NO 都赢：八窗 **+$616.68 / 4.48c**，但仍只有 6/8，且 10-20 仍为负。

因此当前只能记为 **“历史八窗点估计通过（historical replay passed on point
estimate）”**，不能记为 clean PASS。预注册的 `settle_cutoff` 是
**2026-10-27T12:00:00Z**；到点后必须重跑 10-20/10-21（或全八窗）把未决成本
真实结算掉，再确认 edge、正窗数和逐窗覆盖。若届时低于门槛，低带 sleeve 按
预注册 fail 分支处理，不调参补救、不推进容量对照。

证据：`low24_48_8085_smoke_10-14_2026-10-24.txt/.json`、
`low24_48_8085_full_10-15_2026-10-24.txt/.json`、
`low24_48_8085_smoke_10-16_2026-10-24.txt/.json`、
`low24_48_8085_full_10-17_2026-10-24.txt/.json`、
`low24_48_8085_smoke_10-18_2026-10-24.txt/.json`、
`low24_48_8085_full_10-19_2026-10-24.txt/.json`、
`low24_48_8085_full_10-20_2026-10-24.txt/.json`、
`low24_48_8085_full_10-21_refresh_2026-10-24.txt/.json`
（旧 10-21 为 `low24_48_8085_full_10-21_2026-10-24.txt/.json`）。前向仍是 20.41h /
`due=none` / 0 个 ≥90s 缺口；**NO-GO 不变，不上实盘**。

## 382. 低带八窗稳健性：5× 队列跌破 4c，事件 bootstrap 跨零；降为观察（2026-10-24 17:1x）

对 §381 的同一八窗、同一预注册参数只做两项不改门槛的审计：事件/城市集中度，
以及把 FIFO 前置深度乘以 2/5 的队列压力。压力实验单独预注册为
`prereg_low24_48_8085_qstress_2026-10-24.json`；它不是新的晋级门槛，也不允许
事后挑一个队列倍数反推参数。

### 382.1 事件与城市集中度

q1 八窗已实现事件共 **197 个**：**157 正 / 40 负（79.7% 正）**，top1 占
**13.0%**、top3 26.8%、top5 **37.8%**、top10 61.9%；剔除 top5 后仍有
**+$369.43**。48 个城市中 35 正、13 负，最差为 Chengdu **−$142.26**；
随后是 Buenos Aires −$49.32、Chicago −$46.37、Karachi −$45.91。

但绝对额仍在、单位 edge 不在：剔除最大单事件后 edge 从 4.36c 降到
**3.96c**，剔除 top5 事件后只剩 **3.06c**（$369.43 / 12,072 股）。
也就是说 parent 的 4.31c 点估计本身已依赖少数尾部事件，不能把它当作
可重复的日常单位 edge。

按 event 重采样 20,000 次的已结算事件总利润 95% 区间为
**−$2.91 … +$1,157.92**；按事件股数加权的 edge 为 **4.36c**，95% 区间
**−0.02 … +8.21c**。这里的 4.36c 略高于 381 的 4.31c，因为 bootstrap 只含
已有真实 merge/settle 的事件，不把两个全未决条件放进分子。结论不变：
**点估计为正，但 8 天/197 事件还不足以在事件层面证明 edge 大于零。**

### 382.2 队列压力

| 队列倍数 | fills | 股数 | realized | edge | 正窗 | 覆盖 | maxinv | maxevent | 未决$ |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **1×（预注册基线）** | **1,061** | **13,759** | **+$593.67** | **4.31c** | **6/8** | 98.84% | $1,378 | $402 | $119.46 |
| 2× | 710 | 10,099 | +$415.79 | **4.12c** | 6/8 | 98.89% | $1,141 | $323 | $87.60 |
| 5× | 408 | 6,099 | +$241.25 | **3.96c** | **5/8** | 98.83% | $743 | $234 | $56.48 |

- q2 点估计仍勉强高于 4c，但严格未决区间为 **3.25c–4.28c**；q5 点估计
  **3.96c**，严格区间 **3.03c–4.13c**，且 10-14/10-19/10-21 三个窗口为负，
  最好情况也只有 **5/8**。**5× 下 pre-reg 的 edge 和正窗两道门都失败。**
- 事件集中度随 queue 压力上升：q2 top5 **46.0%**、q5 top5 **55.9%**，
  已接近或超过目标的约 46%；已结算事件 edge 的 95% 区间分别为
  **−1.04 … +8.65c** 和 **−2.16 … +9.10c**，均跨零。
- 这说明低带的高单位 edge 对“我们确实排到队列前排”高度敏感；q1 的 4.31c
  是较好执行情形，不能当作基础情形。与 q200 的 q5 压力仍保持正 edge 相比，
  低带 sleeve 的队列脆弱性明显更高。

**决策：** parent `q20_low24_48_8085` 的预注册点估计 PASS 记录保留，但把该
sleeve 从“门禁后首选”降为 **watchlist/观察**；不启动容量对照，不新增前向臂，
不改 q200/d100，不上实盘。`2026-10-27T12:00:00Z` 后仍要重跑 q1 把剩余两个
未决条件真实结算；即便 q1 仍过点估计，也必须先满足 q200/d100 120h gate，
并在真实队列里拿到可验证 fill，而不是直接把 q1 回放当作实盘依据。

压力期间前向仍为 20.65h、`due=none`、修复窗口 **0 个 ≥90s 缺口**。
证据：`data/research/end_horizon/qstress_2026-10-24/` 下 16 个 q2/q5 窗口
文本及 `prereg_low24_48_8085_qstress_2026-10-24.json`。

## 383. fair-value 组合重建：多 lead 的 Brier 改善不可下注，当前模型路线关闭（2026-10-24 17:4x）

目标最值钱的能力是比市场更准的中价 YES fair value。为了验证“现有天气模型
能否至少作为市场的残差修正”，用 `pyes_ledger`、真实 0/1 结算、6h/多 lead 的
盘口 mid 做同刻配对，并按**时间**切分：训练 10-16..18，测试 10-19..22；
不随机切分、不把测试日调参。模型为 `logit(y) ~ market_logit + model_logit`
（L2 正则），另测纯市场、纯模型和模型/市场线性融合。

6h 主样本 **2,614 个已结算条件**（训练 926 / 测试 1,688）：

- 纯市场 Brier **0.06286**；纯模型约 **0.106**；市场+模型 **0.06208**。
- 组合模型系数约为 **market 1.13 / model 0.05**，模型权重很小。
- Brier 差（组合−市场）**−0.00078**，条件 bootstrap 95% 区间
  **−0.00133 … −0.00022**，t≈−2.7；统计上有一点增量，但幅度极小。
- 用组合 p 对 mid 下注（taker ask、未计费）阈值 2c：252 注、命中 83.3%、
  毛利 **+2.41c/股、合计仅 +$6.1**；阈值 3c 只有 76 注 / +$5.8。
  这不足以覆盖队列、费率和模型漂移，不能成为前向臂。

多 lead 复跑（同样按日期切分，组合模型 p 对 mid 下注阈值 2c）：

| lead | 测试 n | 市场 Brier | 组合 Brier | Brier差 | 2c 下注 n | 毛利/股 | 毛利$ |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1h | 1,780 | 0.05706 | 0.05624 | −0.00082 | 300 | **−4.56c** | **−$13.7** |
| 2h | 2,084 | 0.06038 | 0.06002 | −0.00036 | 59 | −5.10c | −$3.0 |
| 3h | 1,741 | 0.05736 | 0.05676 | −0.00060 | 190 | **−9.27c** | **−$17.6** |
| **6h** | **1,688** | **0.06286** | **0.06208** | **−0.00078** | **252** | **+2.41c** | **+$6.1** |
| 12h | 2,490 | 0.07759 | 0.07725 | −0.00035 | 741 | +1.19c | +$8.8 |
| 24h | 2,550 | 0.07895 | 0.07885 | −0.00010 | 758 | −0.37c | −$2.8 |
| 48h | 644 | 0.08958 | 0.09008 | **+0.00050** | 239 | −0.90c | −$2.2 |

- Brier 改善在 1/2/3h 反而伴随明显负下注收益，说明概率微调没有转成可执行的
  价格优势；6h/12h 的正收益只有几美元，且 48h 已反向变差。
- 这与此前 §296.2 的“纯市场最优”一致，并进一步排除了“用简单逻辑回归/
  时间切分即可修复模型”的可能。当前 **不新增 fair-value 臂、不接 live**。
- 重新开启的必要条件仍是：在未参与本轮选择的未来日期上，同时通过
  **前向 Brier 优于市场** 和 **maker fill/结算双门**；只改善 Brier 不够。

证据：本次配对使用的既有数据为 `data/weather/pyes_ledger.jsonl`、
`data/tape/books.jsonl`、`data/settled_cache.json`、
`data/tape/universe_hist.jsonl`；临时配对集为 `/tmp/model_market_pairs.json`。
当前前向 q200/d100 仍只是早期样本（约 7h/5.5h），不构成 gate。

## 384. 模型 veto 的第八窗 OOS：p_yes<=0.30 无效，nowcast 方向也不稳健（2026-10-24 18:0x）

§349 在七窗内看到 `p_yes<=0.30` 把 q200 clean NO 从 6.05c 提到 7.11c、
7/7 正，但当时已指出它只修好 10-14，后半天反而变差。为了做真正的样本外
裁决，用第 8 窗 **10-21→22** 的 q200 cap100 原参数重放（196 fills /
3,962 股 / **−$274**，精确复现 §363），再把 clean NO 成交对齐到成交前 ≤1h
的 `pyes_ledger`，使用同样的 0/1 结算：

| 过滤 | fills | 股数 | realized | edge | 说明 |
|---|---:|---:|---:|---:|---|
| 无 | 76 | 2,273 | **−$315.76** | **−13.89c** | 第八窗 clean NO 基线 |
| `p_yes<=0.30` | 75 | 2,264 | −$316.30 | **−13.97c** | 只剔除 1 笔，完全无效 |
| `p_yes<=0.20` | 56 | 1,247 | −$179.21 | −14.37c | 仍为负 |
| `p<=p_none` | 45 | 1,379 | −$132.06 | **−9.57c** | 仍显著为负 |
| `p<p_none−0.02` | 12 | 215 | **+$14.29** | +6.66c | 样本太小，不能晋级 |

七窗内的 `p<=0.30` 改善没有外推到第八窗；nowcast 方向（live p 相对 pure
forecast）也没有形成稳定的 NO veto。`p<p_none−0.02` 只剩 12 笔，不能把
小样本正 edge 当作 alpha。**模型 veto 路线关闭**：不新增 value-gate 臂，
不改 q200/d100 的前向参数；只有未来重建模型并在未参与选择的新日期上同时
通过 Brier 和 maker 成交双门，才允许重开。

证据：`eighth_window_cap100_fillgen_2026-10-24.txt/.json`；
七窗基线见 §349，q200 第八窗总额见 §363。仍 **NO-GO**。

## 385. 0.90–0.95 高带拆分：尾部更干净，但 8 窗 edge 仅 3.95c，不能单独晋级（2026-10-24 18:2x）

第八窗亏损集中在低带 SF/Miami 的 200 股尾部，因此把 q200 的 `0.90–0.95`
高带单独拆出，其余参数不变（size200、premium67、min3/max12、spread4、
cap500、depth100、queue1/sticky、allow-list 5,954、settle cutoff 10-27）。
这是预注册诊断 `prereg_q20_high12_9095_8w_2026-10-24.json`，不是新前向臂。

| 指标 | 高带 0.90–0.95 | q200 全带 0.80–0.95 |
|---|---:|---:|
| fills / 股数 | 909 / 18,845 | 1,336 / 33,051 |
| 买入 | $15,093 | — |
| realized | **+$743.38** | +$1,563.06 |
| edge | **3.95c** | 4.73c |
| 正窗 | **7/8** | 7/8 |
| 结算覆盖 | 99.73% | 98.6% |
| maxinv / maxevent | $2,446 / $367 | — |
| top1 / top5 事件占比 | **4.2% / 18.8%** | — |

- 高带的尾部明显更干净：180 个事件中只有 9 个负，剔除 top5 后仍有
  **+$603.68**；已结算事件 edge 的 95% 区间 **+2.00…+5.49c**。
- 但严格未决区间只有 **3.73c–3.96c**，即使两个未决 NO 都赢也到不了 4c；
  10-16 只有 +2.90c、10-18 为 −0.79c、10-21 为 +2.59c。
- 因此高带是“低尾部、低 edge”的对照，不是独立主策略；它不能替代 q200
  全带，也不能用来把低带尾部从全带结果里抹掉。q200/d100 前向参数不变，
  不新增高带臂。

证据：`high12_9095_2026-10-24/` 下 8 个窗口 txt/json 及
`prereg_q20_high12_9095_8w_2026-10-24.json`。仍 **NO-GO**。

## 386. nowcast 更新事件也没有可执行 edge：taker −6.13c，乐观 maker-bid 上界仍 −0.27c（2026-10-24 18:4x）

目标可能在 METAR/nowcast 更新后领先市场。为检验这个机制，用 `pyes_ledger`
连续快照（间隔 ≤45m）找 **|Δp|≥5c** 且市场 mid 没有跟随至少一半的更新，
在下一快照的 ask（taker）或 touch bid（乐观 maker 上界）进场，持有到真实
0/1 结算；每个 condition 每 6h 只取第一个信号，避免同一更新重复计数。

| lead | 信号 | taker ask edge | 乐观 maker bid edge |
|---|---:|---:|---:|
| 0–3h | 31 | −7.17c | +0.96c |
| **3–12h** | **144** | **−7.45c** | **−0.74c** |
| 12–24h | 18 | +3.36c | +7.47c |
| **24–48h** | **58** | **−5.26c** | **−2.17c** |
| **0–48h** | **251** | **−6.13c / −$15.4** | **−0.27c / −$0.7** |

- 只有 18 个 12–24h 信号为正，且 bid 上界仍假设立即成交、没有队列/逆向选择；
  不能把这个小样本当成 alpha。按 mid 记账看似 +13.21c，但 mid 不是可成交价，
  不能用于策略判断。
- 结论：**nowcast 更新事件线关闭**，不新增事件驱动臂，不改 q200/d100。
  目标的中价 YES 优势不是简单的“p 跳变后追价”可以复制。

证据：`nowcast_update_events_2026-10-24.json`；数据源为
`data/weather/pyes_ledger.jsonl`、`data/tape/books.jsonl`、
`data/settled_cache.json`、`data/tape/universe_hist.jsonl`。仍 **NO-GO**。

## 387. 盘口不平衡没有预测力；spread 3–4c 偏弱但不再调参（2026-10-24 18:5x）

把七窗 q200 clean NO 的 668 笔成交对齐到成交前 ≤300s 的完整盘口，按
YES/NO bid/ask 深度不平衡、spread 和 mid 四分位看结算 edge：

| 特征 | q1 | q2 | q3 | q4 | 相关 |
|---|---:|---:|---:|---:|---:|
| NO imbalance | +7.36c | +5.50c | +2.59c | +8.24c | −0.04 |
| YES imbalance | +8.26c | +2.53c | +5.51c | +7.37c | +0.04 |
| spread | +8.25c | +4.47c | +9.99c | **+0.73c** | −0.05 |
| mid | +5.67c | +6.71c | +5.62c | +6.30c | −0.04 |

不平衡没有单调关系，不能作为过滤器。spread 3–4c 桶明显弱，但 q200 的
`spread3`/`spread2` 历史回放已经存在，且收紧会显著减少成交；不在八窗上
继续挑阈值。q200/d100 参数不变，不新增盘口特征臂。证据：
`fill_m3_size200_2026-10-*.json`、`data/tape/books.jsonl`。仍 **NO-GO**。

**第八窗 spread3 OOS 复核：** 用 q200 cap100 原参数只把 `max_no_spread`
从 4c 收到 3c，10-21→22 变成 **126 fills / 2,627 股 / −$407 / −19.84c**，
比 spread4 基线的 **196 fills / 3,962 股 / −$274 / −9.33c** 更差。收紧
spread 没有避开尾部，反而删掉赢家、留下更大的单事件亏损（−$280）。
**spread3 正式否决，q200 保留 spread4。** 证据：
`eighth_window_cap100_spread3_fillgen_2026-10-24.txt/.json`。

## 388. max24 八窗失败：12–24h sleeve 增加 11K 股却把 edge 稀释到 2.32c（2026-10-24 19:1x）

按预注册 `q20_late200_max24` 跑完八窗：≤12h 保持 q200 size200/67，
12–24h 用 size20，min3/max24、stable3、spread4、cap500、depth100、
queue1/sticky、allow-list 5,954、settle cutoff 10-24T12Z。

| 指标 | max24 | q200 8w 基线 |
|---|---:|---:|
| fills / 股数 | 3,572 / 44,370 | 1,336 / 33,051 |
| 买入 | $33,285 | — |
| realized | **+$1,029.38** | **+$1,563.06** |
| edge | **2.32c** | **4.73c** |
| 正窗 | 6/8 | 7/8 |
| 覆盖 | 99.44% | 98.6% |
| maxinv / maxevent | $4,906 / $488 | — |

- 多做了 **11,319 股**，绝对额反而少 **$533.68**；edge 从 4.73c 腰斩到
  2.32c。10-14/16/18 只有 +2.75/+2.52/+2.46c，10-20/21 为 −0.31/−2.92c。
- 三个未决条件的严格区间为 **1.90c–2.38c / $844–$1,056**；即使全部未决
  都赢，也远低于预注册的 **$1,900 / 4.0c**，失败是稳健的，不是覆盖不足。
- 预注册判据：绝对额、edge 失败；正窗 6/8、覆盖、库存、单事件上限通过。
  **max24 FAIL。** 12–24h sleeve 不再保留。

> **覆盖口径注意（2026-10-24 09:45Z）：** `readiness`/`post_settle` 显示的
> 10-23 `95%` 是 legacy arm 持仓覆盖；`cohort_coverage` 的**全 universe**
> 为 10-21 100%、10-22 97.9%、**10-23 90.8%**、10-24 0%。max24 10-21
> 窗口自身持仓覆盖 95.1%，但全 universe 10-23 仍低于 95%；不过 max24
> 最好情况也只有 2.38c / $1,056，远低于门槛，结论不变。以后不得把
> 持仓覆盖当成全 universe 覆盖，也不得用 10-23 的 95% 宣称数据完整。

**容量扩展分支关闭：** 12–24h max24 失败；24–48h 低带在 §382 已因队列/尾部
降级，高带全市场只有约 +1.1c；`max48` 和 `low48_high12` 不再继续跑。
q200/d100 的 3–12h 主前向不变，不新增容量臂，不上实盘。证据：
`max24_2026-10-24/` 下 8 窗 txt/json 与
`prereg_q20_late200_max24_2026-10-24.json`；
全 universe 覆盖证据 `cohort_coverage_2026-10-24T0945Z.json`。

## 389. 本地时间/同日效应不稳定，不能作为 q200 过滤器（2026-10-24 19:3x）

q200 的 3–12h 窗口横跨不同时区，理论上本地日推进后 nowcast 更准。把七窗
clean NO 按城市时区换算到本地小时：

| 本地小时 | fills | 股数 | edge | 正窗 |
|---|---:|---:|---:|---:|
| 0–6 | 226 | 7,141 | +7.33c | 6/7 |
| **6–12** | 276 | 7,980 | **+4.64c** | 5/7 |
| 12–18 | 62 | 1,621 | +9.17c | 6/7 |
| 18–24 | 104 | 3,494 | +5.39c | 6/7 |

6–12 点看起来较弱，但第八窗完全反向：6–12 点 **+0.46c**，0–6/12–18/18–24
分别为 −29.81/−34.35/−17.12c。同日 vs 前一本地日也没有一致方向（七窗
同日/前日分别约 +5.9/+10.4c，第八窗 −13.0/−15.6c）。因此本地小时不是
稳定过滤器，不新增时间过滤，q200/d100 参数不变。证据：
`fill_m3_size200_2026-10-*.json`、`eighth_window_cap100_fillgen_2026-10-24.json`、
`data/weather/cities.json`。仍 **NO-GO**。

## 390. 前向早期成交组成：q200 实际成交高度集中在 0.90–0.95 高带（2026-10-24 20:0x）

只读审计 q200/d100 的前向 `events.jsonl`（不是 gate，不改变参数）：

| 臂 | fills | 总股数 | NO fills/股数 | NO 0.90–0.95 股数 | NO 0.85–0.90 | NO 0.80–0.85 | YES 补腿 |
|---|---:|---:|---:|---:|---:|---:|---:|
| q200（7.5h） | 107 | 2,326 | 95 / 2,108 | **1,442（68%）** | 473（22%） | **20（1%）** | 218 |
| d100（6.1h） | 88 | 1,890 | 81 / 1,797 | **1,123（62%）** | 449（25%） | **5（0.3%）** | 94 |

历史 q200 八窗的 0.90–0.95 高带约 18,845/33,051 = **57%**，低带约 43%；
当前前向低带几乎不成交，NO 成交明显偏向高带。高带单独八窗只有 **3.95c**，
所以这是一个真实的早期 composition 风险：如果低带继续缺席，q200 前向可能
向高带的较低 edge 收敛。

- 这只是约 7 小时的样本，不能据此改价格带、size 或 gate；当前前向参数不变。
- 120h 裁决时必须同时报告：NO 价带构成、低带/高带各自 edge、低带 fill 数；
  不能只看总 fills/总 realized，否则会把 composition 变化误读成策略失效或成功。
- q200/d100 仍按原预注册参数运行，不新增低带强制补量臂。

**08Z 快照核对：** 10-24 事件有 510 个条件、242 个有 300s 内盘口；在
`spread<4c + touch depth<100` 后，NO bid 落在 0.80–0.85 的只有 **2 个**、
0.85–0.90 2 个、0.90–0.95 13 个、0.95+ **86 个**（q200 不报价）。
因此低带几乎不成交是**当前事件的价格组成**，不是 quote/过滤器 bug；高带
集中也不是参数漂移。高带单独历史 edge 3.95c，高于 120h 生存线 3.83c、但
低于 30 天 4.0c；这使 q200 的 30 天门存在 composition 风险。继续按原参数，
等 120h/30 天真实样本裁决。

**每日活跃窗口（重要）：** 所有天气事件在 `12Z` 结束；q200 的
`min-hours-to-end=3 / max-hours-to-end=12` 因而只在每天 **00Z–09Z** 有
可报价条件，`09Z–00Z` 的 `quotes 0` 是预期状态，不是进程死亡。120h 门
按墙钟计算，但有效报价窗口约 9h/天；200 fills 对应约 4.4 fills/有效小时，
当前早期 107 fills/7h 不低。gate 时不能用“quotes 0”触发重启。

证据：`data/shadow_h12q200m3c500_8095/events.jsonl`、
`data/shadow_h12q200m3c500d100_8095/events.jsonl`；历史分带见 §385。仍 **NO-GO**。

## 391. 目标最新 4h 活动仍是双边配对，没有新的可复制分支（2026-10-24 20:1x）

抓取目标 `05:50Z–09:50Z` 的 4h 活动，共 **1,817 行**：TRADE 1,367、
MERGE 320、REDEEM 79、CONVERSION 51；highest 1,546 / lowest 271，
328 个条件 / 121 个事件。TRADE 结构：

| 方向 | fills | 股数 | 价格分布 |
|---|---:|---:|---|
| BUY NO | 682 | 3,275 | 0.20–0.50 311、0.50–0.80 1,504、**0.80–0.90 572**、**0.90–0.95 493**、0.95+ 394 |
| BUY YES | 685 | 3,538 | <0.10 1,131、0.10–0.20 529、**0.20–0.50 1,615**、0.50–0.80 263 |

- 目标仍在同时买中价 YES、低/高带 NO，并快速 MERGE/REDEEM；不是纯 NO carry，
  也没有切换到新的市场家族。0.95+ NO 和 mid-price YES 仍是我们已否决/无法复制的
  部分；0.80–0.90 NO 的一部分在更长 horizon，不能直接搬进 q200 的 3–12h。
- 因此不新增臂、不改 q200/d100。这个快照只确认“目标优势是配对/选桶/队列”，
  不改变当前 NO-GO。

**按 horizon 拆目标 NO BUY：** 3–12h highest 约 **974 股**（0.80–0.90 75、
0.90–0.95 165、0.50–0.80 433、其余低/高尾）；24–48h highest 约 **1,459 股**
（0.80–0.90 256、0.90–0.95 248、0.95+ 261）；lowest 的 NO 主要在 24–48h
（0.80–0.90 188、0.90–0.95 55）。目标的容量重心在 **24–48h**，其 3–12h
高带只有 165 股/4h；q200 在 7.5h 已成交 1,442 股 0.90–0.95，比目标在该段
激进约 4–5 倍。这进一步说明 q200 的高带集中不是目标式选桶，而是我们自己的
成交结构；120h/30 天必须拆带、拆 horizon 看，不能把总 edge 当作已复制目标。

证据：`data/activity_windows/2026-10-24_0950_4h.jsonl`。仍 **NO-GO**。

## 392. 24–48h 低带 size10 诊断：q5 edge 修复，但绝对额未过父门（2026-10-24）

针对目标 24–48h 低带 NO 成交多为 5–10 股、而 size20 在 5× 队列压力下
跌破 4c 的问题，按 `prereg_low24_48_8085_s10_2026-10-24.json` 冻结参数
跑了完整八窗：NO 0.80–0.85、size10、min24/max48、spread4、depth100、
queue1/sticky、ladder3、allow-list 5,954、$3K exposure、settle cutoff
2026-10-27T12:00:00Z。allow-list SHA256 已核对为
`43c36a38…95e71dc`。q1/q5 各八窗，JSON 每个窗口一个 `summary`，没有重复计数。

| 口径 | fills | 股数 | 买入$ | realized | edge | 正窗 | 覆盖 | 未决$ | maxinv / maxevent | top5 事件占比 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q1 | 1,082 | 8,271 | $6,103 | **+$341.15** | **4.13c** | **6/8** | 98.89% | $67.49 | $793 / $223 | 37.2% |
| q5 | 404 | 3,363 | $2,642 | **+$151.43** | **4.50c** | **6/8** | 98.73% | $33.49 | $394 / $128 | 51.2% |

严格按未决条件的 YES/NO 结果取边界（不把未决仓位按 mark 或 0/1 补齐）：

- q1：**+$273.67 … +$354.08**，edge **3.31c … 4.28c**；点估计和
  最坏情形都低于父实验的 **$350** 绝对额门槛，最好情形才刚过线。
- q5：**+$117.94 … +$157.94**，edge **3.51c … 4.70c**；绝对额门槛
  在任何未决结果下都不通过。

与 size20 父实验对比：q1 父实验为 **+$593.67 / 13,759 股 / 4.31c /
6-of-8**，size10 把股数压到 60%、绝对额压到 57%，edge 还低 0.18c；
q5 父实验为 **+$241 / 6,099 股 / 3.96c / 5-of-8**，size10 把 edge
提高到 4.50c、正窗从 5/8 提到 6/8，但绝对额只有 **$151**，不到父门
$350 的一半。也就是说，size10 降低单笔逆向成交规模、改善了压力情形下的
单位 edge，却牺牲了实现绝对收益所需的容量；它不是“免费修复”。

**决策：** `low24_48_8085_s10` 不晋级、不新增前向臂、不改 q200/d100。
低带 sleeve 继续保持 watchlist；父实验的 `settle_cutoff` 之后仍需用真实
结算重跑未决部分。当前主前向仍是 q200/d100 的 3–12h，120h/30 天 gate
不变；仍 **NO-GO**。

证据：`data/research/end_horizon/low_s10_2026-10-24/` 下 16 个窗口的
txt/json，以及 `prereg_low24_48_8085_s10_2026-10-24.json`。

## 393. q200 + 24–48h 低带组合：q1 超过目标已知额，5× 队列跌回 4c 以下；不晋级（2026-10-24）

为了回答“低带单独不过绝对门，能否作为 q200 的加法 sleeve”，用已校准的
q200 cap100 八窗逐笔日志与低带 size10/size20 八窗日志做共享库存组合。
q200 参数完全沿用 `size200 / fav200@0.80 / premium67@0.90 / stable3h0.03 /
min3 / max12 / spread4 / cap500 / touch100 / queue1+sticky / ladder3 /
book300 / cycle30 / exposure7500`；低带沿用 24–48h、0.80–0.85、spread4、
depth100、queue1+sticky、$3K sleeve。q200 10-14 控制窗精确复现
**101 fills / 2,441 股 / +$18**，八窗合计与历史
**1,336 fills / 33,051 股 / +$1,563.33** 对齐（与旧值差 $0.27，来自结算缓存刷新）。

| 口径 | fills | 股数 | realized | edge | 正窗 | 严格未决区间 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| q200 单独 q1 | 1,336 | 33,051 | +$1,563.33 | 4.73c | 7/8 | 4.61c–4.74c | $4,892 | $499 |
| q200 单独 q5 | 416 | 13,729 | +$562.14 | 4.09c | 5/8 | 4.09c | $2,746 | $495 |
| 低带 size10 q1 | 1,082 | 8,271 | +$341.15 | 4.13c | 6/8 | 3.31c–4.28c | $1,570 | $223 |
| 低带 size10 q5 | 404 | 3,363 | +$151.43 | 4.50c | 6/8 | 3.51c–4.70c | $768 | $128 |
| 低带 size20 q1 | 1,061 | 13,759 | +$593.67 | 4.31c | 6/8 | 3.45c–4.48c | $2,725 | $402 |
| 低带 size20 q5 | 408 | 6,099 | +$241.25 | 3.96c | 5/8 | 3.03c–4.13c | $1,363 | $234 |
| **q200 + size10 q1** | **2,418** | **41,322** | **+$1,904.48** | **4.61c** | **6/8** | **4.35c–4.65c / $1,796.59–$1,921.13** | **$6,224** | **$540** |
| **q200 + size20 q1** | **2,397** | **46,810** | **+$2,157.00** | **4.61c** | **6/8** | **4.27c–4.67c / $1,997.14–$2,183.74** | **$7,259** | **$581** |
| q200 + size10 q5 | 820 | 17,092 | **+$713.57** | 4.18c | **5/8** | **3.98c–4.21c / $680.08–$720.08** | $3,444 | $520 |
| q200 + size20 q5 | 824 | 19,827 | **+$803.39** | 4.05c | **5/8** | **3.77c–4.11c / $746.91–$814.15** | $4,065 | $544 |

**q1 的绝对额确实越过了目标已知八窗。** 目标 strict 已知为
**+$1,606.59**，事件上界 **$2,362.61**；q200+size10 的点估计
**+$1,904.48**、严格下界 **$1,796.59**，q200+size20 点估计
**+$2,157.00**、严格下界 **$1,997.14**，两者都高于目标已知额。但两者都
**低于目标上界**，且只有 **6/8 正窗**：10-14 为 −$9.91（q200 +$18，
低带 −$28），10-21 为 −$253.81（q200 −$274，低带仅 +$20）。第八窗
10-21→22 这个真正的样本外窗口，组合仍是负的。因此这只能说明“q1 历史
加法容量有希望”，不能说明已稳定超越目标。

**共享库存与事件暴露也需要额外约束。** 跨窗口逐笔重建后，q200+size10
的峰值库存 **$6,224**、单事件成本峰值 **$540.25**；q200+size20 为
**$7,259 / $581.39**。两者都出现 122 个被两个 sleeve 同时交易的事件；
低带在这些事件上的 P&L 分别为 +$180.60 / +$329.00。单事件 $500 上限
在组合层面会被突破，必须共享事件预算，不能把两个 sleeve 的 $500 简单相加。

**5× FIFO 是决定性否决。** 把 q200 也换成 5× 队列后，q200 单独只有
**+$562.14 / 4.09c / 5-of-8**；加 size10 后为
**+$713.57 / 4.18c / 5-of-8**，严格下界 **3.98c**；加 size20 后为
**+$803.39 / 4.05c / 5-of-8**，严格下界 **3.77c**。q1 的 $1.9K 组合
在悲观队列下缩到 $0.7K，且低于 4c，不能作为独立策略或新前向臂。

**单条件暴露上限也救不了尾部。** 对 q200 cap100 八窗扫
`--max-condition-exposure`：

| 单条件上限 | realized | 股数 | edge | 正窗 | 最差窗 | maxinv | maxevent |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 50 | +$370.86 | 13,166 | 2.82c | 7/8 | −$84.72 | $1,240 | $141 |
| 100 | +$490.97 | 21,705 | 2.26c | 7/8 | −$201.96 | $2,407 | $278 |
| 150 | +$800.20 | 25,827 | 3.10c | 7/8 | −$155.82 | $3,179 | $435 |
| 200 | +$964.06 | 29,702 | 3.25c | 6/8 | −$274.90 | $3,913 | $463 |
| **500（基线）** | **+$1,563.33** | **33,051** | **4.73c** | **7/8** | **−$274.30** | **$4,892** | **$499** |

缩仓把 SF/Miami 这类 200 股尾部压小了，但砍掉的好事件更多，所有 cap
都跌破 4c，且绝对额大幅下降。**否决单条件上限路线。**

**决策：** q200+低带组合不晋级、不新增前向臂、不改 q200/d100 参数；
低带继续 watchlist。组合结果只作为“若未来 q200/d100 通过 120h/30 天门，
是否值得再做一个小额低带卫星”的容量先验，不能替代 q200/d100 的前向门。
目标上界仍高于组合上界，且组合第八窗为负，当前不能宣称稳定超越目标。
`2026-10-27T12:00:00Z` 后仍按计划重跑低带未决条件；仍 **NO-GO**。

证据：`combined_q200_low_8w_2026-10-24.json`、
`q200_cap100_8w_2026-10-24/`、`q200_cap100_q5_8w_2026-10-24/`、
`q200_cap100_cond{50,100,150,200}_8w_2026-10-24/`、
`low_s10_2026-10-24/`、`qstress_2026-10-24/`。

## 394. 0.95 上限微调：0.949 提高 q1 edge，但 5× 队列更差；保留 0.95（2026-10-24）

前向早期 NO 成交里 0.95 占比约 8%，高于历史八窗的约 3%，因此做了一次
只动价格上限的微调：保持 q200 cap100 其他参数不变，把 `max-leg` 从 0.95
分别收到 0.949（只排除正好 0.95）、0.94、0.93。

| max-leg | q1 realized | q1 股数 | q1 edge | q1 正窗 | q1 maxinv | q5 realized | q5 edge |
|---:|---:|---:|---:|---:|---:|---:|---:|
| **0.95（基线）** | **+$1,563.33** | **33,051** | **4.73c** | **7/8** | **$4,892** | **+$562.14** | **4.095c** |
| 0.949 | +$1,556.19 | 31,708 | 4.91c | 7/8 | $4,869 | +$530.55 | 4.062c |
| 0.94 | +$1,433.88 | 28,526 | 5.03c | 6/8 | $4,532 | — | — |
| 0.93 | +$1,288.00 | 25,436 | 5.06c | 6/8 | $4,204 | — | — |

- 0.949 只少 **$7.14** 绝对额，q1 edge 高 **0.18c**，正窗和 maxinv 基本不变；
  但 5× 队列下 q5 从 **+$562.14 / 4.095c** 降到 **+$530.55 / 4.062c**，
  组合 q5 也从 4.175c 降到 4.153c、严格下界从 3.979c 降到 3.949c。
- 0.94/0.93 的 q1 edge 更高，但绝对额降到 $1.29K–$1.43K，且正窗从 7/8
  掉到 6/8；这不是“更稳”，而是把容量砍掉。
- **决策：保留 0.95，不在前向中途改参数。** 0.95 的绝对额和 q5 都更好；
  0.949 的 edge 改善不足以抵消压力情形下的退化。详见
  `q200_maxleg_sweep_2026-10-24.json`。

## 395. 前向 8h 早期读数与目标 4h 对照：低带缺席是过滤器/新事件，不是漏报价（2026-10-24）

前向 q200/d100 在 18:24 CST 的早期读数（**尚无已结算仓位**）：

| 臂 | age | fills | 买入$ | realized | c/股 | eq_mkt | open$ |
|---|---:|---:|---:|---:|---:|---:|---:|
| q200 | 8.3h | 107 | $1,948 | +$9.06 | 0.39 | −$424.59 | $1,740 |
| d100 | 6.8h | 88 | $1,657 | +$5.14 | 0.27 | −$368.86 | $1,570 |

这些 realized 主要来自 MERGE，未结算仓位没有用 mark/0/1 顶替，所以 **0.39c/0.27c
不是 120h edge，也不是裁决**。真正需要关注的是成交组成：

| NO 价带 | q200 前向股数 | d100 前向股数 | q200 历史八窗股数 |
|---|---:|---:|---:|
| 0.80–0.85 | 19.9（1%） | 5.0（0.3%） | 7,658（26%） |
| 0.85–0.90 | 473.4（22%） | 448.8（25%） | 7,374（25%） |
| 0.90–0.95 | 1,441.5（68%） | 1,122.5（62%） | 13,814（46%） |
| 正好 0.95 | 172.9（8%） | 220.7（12%） | 927（3%） |

括号内为各臂自身 NO 股数的占比（q200 历史八窗 NO 合计 29,773 股）。

低带不是“报价 bug”：抓取目标最近 4h（`2026-10-24_1020_4h.jsonl`）后，
目标 NO 0.80–0.85 有 **59 笔 / 291 股 / 19 个条件**，但其中只有 **10 个条件**
在 point-in-time allow-list 内；按我们的 `YES mid≤0.70 + spread≤4c + depth≤100`
过滤后，只有 **11 笔 / 41.1 股** 合格。其余主要是 **9 个新事件条件**、
**28 笔 spread>4c**、**4 笔 depth>100**。目标在承担我们主动放弃的新事件、
宽价差和深队列风险；**不能为了补低带放宽这些过滤器**。

目标同一 4h 仍是双边：**685 笔 BUY NO / 687 笔 BUY YES**；74 个条件有双边，
其中 51 个 pair cost≤1、21 个≤0.95。它不是单纯 NO carry，仍靠配对/选桶；
没有新的可复制分支。同一批条件上，目标的 NO 成交价平均比我们低 **1.08c**
（范围 −7.27c…+3.00c），执行价差仍存在，但深挂/改价历史测试已否决，
不能在前向中途改主臂。

**决策：** q200/d100 参数不变，低带、宽价差、深队列都不放宽；120h 门必须
按价带分别报告 edge 和 fill 数。当前仍 **NO-GO**。

证据：`forward_target_band_audit_2026-10-24.json`、
`data/activity_windows/2026-10-24_1020_4h.jsonl`（runtime, gitignored）、
`data/shadow_h12q200m3c500_8095/events.jsonl`、
`data/shadow_h12q200m3c500d100_8095/events.jsonl`。

## 396. 晚入场 max6/max8 失败：target 比我们晚 4.6h 成交，但复制不了（2026-10-24）

同一批前向条件上，目标 NO 0.80–0.95 的成交时间平均比我们晚 **4.62h**
（q200；d100 为 3.64h），成交价低 **1.08c**。这提示“晚入场”可能减少
逆向选择，因此固定 q200 cap100 其他参数，只把 `max-hours-to-end` 从 12h
收到 8h/6h，跑完整八窗。

| max-hours | realized | 股数 | edge | 正窗 | 最差窗 | maxinv | maxevent | 严格未决区间 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **12（基线）** | **+$1,563.33** | **33,051** | **4.73c** | **7/8** | **−$274.30** | **$4,892** | **$499** | $1,522.93–$1,567.06 |
| 8 | +$412.95 | 17,857 | 2.31c | 6/8 | −$293.46 | $2,630 | $466 | $372.55–$416.68 |
| 6 | +$355.75 | 10,060 | 3.54c | 5/8 | −$113.21 | $1,667 | $466 | $355.75 |

- 晚入场确实把最差窗从 −$274 压到 −$113（max6），但成交量从 33K 股塌到
  10K 股，绝对额只剩 $356；max8 的 edge 更是掉到 **2.31c**。这不是“更稳”，
  而是把容量和单位 edge 一起丢掉。
- 目标能晚入场还拿到更低价格，靠的是它的 fair-value/队列优势；我们晚入场
  只是少成交，并没有拿到同样的价格改善。**max12 保留，前向参数不变。**

同一方向还测了“不砍早段、只在最后 6h 放大 size”：`late-size 300` 为
**+$1,426.33 / 32,804 股 / 4.35c / 7-of-8**（最差窗 −$351），
`late-size 400` 为 **+$1,392.51 / 32,494 股 / 4.29c / 7-of-8**
（最差窗 −$351）。两者都比基线差，说明目标晚段的高 edge 不能靠我们
放大晚段仓位拿到；晚段成交的逆向选择/尾部反而更重。**不采用 late-size。**

还测了目标当前 21 个 `pair≤0.95` 条件对应的执行参数：q200 保持
NO 0.80–0.95，但把 `--pair-cap` 从 0.99 收紧到 0.95、`--min-edge` 提到
5c。结果八个窗口全部 **0 fills**：我们的报价引擎在开仓时也要求两腿
pair cost≤cap，0.95 会把 NO carry 本身过滤掉。目标能做 `pair≤0.95` 是因为
它在同一时点拿到两条腿；我们不能把这个 cap 直接搬到单腿 NO 报价。
**不采用 pair-cap 0.95。**

**决策：** 不新增晚入场臂；继续 q200/d100 的 min3/max12。证据：
`q200_horizon_sweep_2026-10-24.json`、
`q200_cap100_maxh8_8w_2026-10-24/`、`q200_cap100_maxh6_8w_2026-10-24/`、
`q200_cap100_late300_h6_8w_2026-10-24/`、
`q200_cap100_late400_h6_8w_2026-10-24/`、
`q200_cap100_paircap095_8w_2026-10-24/`。

## 397. 流动性过滤：live `min_vol24=25` 与历史一致，500/1000 反而更差（2026-10-24）

历史 replay 原先默认 `min_vol24=0`，而 live shadow 默认 `25`。用同一 q200
cap100 八窗补齐三档过滤，确认这不是历史 edge 虚高的来源：

| min_vol24 | realized | 股数 | edge | 正窗 | 最差窗 | maxinv |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | +$1,563.33 | 33,051 | 4.73c | 7/8 | −$274.30 | $4,892 |
| **25（live 默认）** | **+$1,563.33** | **33,051** | **4.73c** | **7/8** | **−$274.30** | **$4,892** |
| 500 | +$1,497.92 | 32,439 | 4.62c | 7/8 | −$288.84 | $4,892 |
| 1,000 | +$1,300.34 | 31,616 | 4.11c | 7/8 | −$408.04 | $4,883 |

- `min_vol24=25` 与 0 **逐窗完全相同**：所有被 q200 实际报价/成交的条件本来
  就高于 live 门槛，历史 edge 没有被低成交量条件抬高。
- 提到 500/1,000 会删掉一部分好成交，绝对额、edge 和最差窗都变差；流动性
  过滤不是新的 alpha。**保留 live 默认 25，不新增过滤。**

证据：`q200_cap100_vol25_8w_2026-10-24/`、
`q200_cap100_vol500_8w_2026-10-24/`、
`q200_cap100_vol1000_8w_2026-10-24/`。

## 398. 第一批 12Z 结算前边界：q200 −$1,602…+$152，d100 −$1,452…+$136（2026-10-24）

20:00 CST 关市前，用 `universe_hist` 枚举每个事件的全部温度桶，对当前
q200/d100 净持仓做精确事件边界（每个事件恰有一个桶获胜；未持有桶获胜时
我们的 NO 全部收 $1）：

| 臂 | 持仓条件 | 事件 | 成本 | 最好结算 | 最坏结算 |
|---|---:|---:|---:|---:|---:|
| q200 | 24 | 21 | $1,739.61 | **+$152.34** | **−$1,601.73** |
| d100 | 22 | 19 | $1,570.26 | **+$135.70** | **−$1,451.65** |

最大尾部是 Beijing/Paris/Shanghai/Seattle 各一个单桶 NO，成本
$257/$215/$195/$179；这些事件各有 11 个桶，只要我们的桶获胜就整笔归零。
q200 最坏 −$1,602 约为 $7.5K cap 的 **21.4%**，仍在 25% maxDD 门内，
但已经接近；d100 最坏约 19.4%。这也是目标为什么要同时买 YES/做配对：
裸 NO 的胜率高，但单桶尾部很大。

这不是策略变更，也不使用 mark；只是 20:00 后的真实结算对照基线。
当前仍保持 q200/d100 原参数，不为了这一次结算临时加 YES hedge 或改仓。

证据：`data/snapshots/forward_presettle_2026-10-24.json`。

## 399. 砍掉 0.80–0.85 能救最差窗，但把八窗 edge 稀释到 2.58c：不晋级（2026-10-24）

q200 cap100 八窗拆带后，最差窗 10-21 的亏损集中在低带：单窗 0.80–0.85
贡献约 −$336，而 0.90–0.95 仍有正贡献。因此做一个单变量 smoke test：其余
q200 参数完全不变，只把 `min-leg-price` 从 0.80 提到 0.85（`fav-size-min`
同步提到 0.85），先跑最差窗，再跑完整八窗。

| 配置 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q200 cap100 基线 | 1,336 | — | 33,051 | +$1,563.33 | **4.73c** | 7/8 | **−$274.30** | $4,892 | $499 |
| **min-leg 0.85** | **1,869** | **$28,281** | **38,609** | **+$996.18** | **2.58c** | **7/8** | **−$159.62** | **$3,700** | **$500** |
| **低带 size50** | **2,310** | **$28,428** | **39,336** | **+$970.58** | **2.47c** | **7/8** | **−$139.19** | **$3,587** | **$500** |

- 10-21 单窗从基线 **−$274.30** 变为 **+$81.15**，fills 196→248，
  maxevent $253→$224；但这是用更多低质量 0.85–0.90 成交换来的。
- 八窗总 realized 少 **$567**，edge 低 **2.15c**，虽然最差窗收窄，仍远低于
  120h 3.83c 和 30 天 4.0c 门。严格未决成本只有 $44.50，不能把缺口归因于
  未决仓位。
- 为了区分“砍掉低带”与“低带降 size”，又用现有参数做了一个不砍带的
  `size50@0.80–0.85 / fav200@0.85–0.90 / premium67@0.90–0.95` 八窗：
  10-21 单窗 **+$18.08**，但总 realized **+$970.58**、edge **2.47c**、
  正窗 7/8、最差窗 −$139.19；比 min-leg 0.85 还差，说明低带不是简单降
  size 就能修好的尾部，降 size 同样会稀释总 edge。
- 因此“砍低带救尾部”不是可晋级方案；q200/d100 继续保留 0.80–0.95 全带，
  不新增 min-leg 0.85 前向臂。目标长期 clean NO 0.80–0.90 的高 edge 仍不能
  直接迁移成我们的 maker 队列收益。

证据：`q200_minleg085_8w_2026-10-24/` 八个窗口 JSON/log，
`q200_low50_8w_2026-10-24/` 八个窗口 JSON/log，单窗
`q200_minleg085_smoke_10-21_2026-10-24.json`、
`q200_low50_smoke_10-21_2026-10-24.json`。仍 **NO-GO**。

## 400. 目标最近 24h 补抓：仍是双边配对，没有新的可复制单腿分支（2026-10-24）

补抓目标 `2026-10-23T11:00Z→2026-10-24T11:00Z` 的完整活动窗口（9,693 行）：

- **7,443 笔 BUY**、**1,671 次 MERGE**、315 次 CONVERSION、263 次 REDEEM；
  BUY 仍是全买单，没有转向 SELL。
- 797 个 condition 中 **358 个双边**、95 个只有 NO；NO 0.80–0.85 的
  pair cost 中位 **1.00**，0.85–0.90 / 0.90–0.95 分别约 **0.980 / 0.978**。
- 该窗口只有 40 个 condition / 8.4% 已结算，严格结算后合计 **−$43**
  （pair lock +$30、残腿 YES −$33、残腿 NO −$40）；523 个条件、$17.3K
  买入仍未决，事件边界 −$5.0K…+$6.1K，不能当成收益或亏损。
- 结论：最新样本仍是“配对 + 选桶 + 小单”的目标主引擎，没有出现可以独立
  复制的低带单腿 edge。等真实结算后再更新，不用未决仓位改参数。

证据：`data/activity_windows/2026-10-24_1100_24h.jsonl`（runtime，gitignored）、
`data/research/end_horizon/target_econ_2026-10-23_24h.json`。仍 **NO-GO**。

## 401. lowest-temperature 单窗 0 fills：最新 tape 仍没有可执行容量（2026-10-24）

用与 q200 相同的执行参数跑 10-21→22 的 `lowest-temperature`：universe 有
**1,931 个 lowest 条件 / 2,816 笔 print / 57,202 个 book**，但在
NO 0.80–0.95、spread≤4c、depth≤100、stable3h、queue1/sticky 下
**0 fills**。这不是“暂时少成交”，而是当前 lowest tape 的盘口/价差/深度
完全不满足我们的 maker 条件。

因此最低温继续只做 gate 后 watchlist，不新增 lowest 前向臂，也不放宽
spread/depth 去凑成交；主策略仍只做 highest temperature 的 3–12h NO carry。
证据：`lowest_q200_smoke_10-21_2026-10-24.json`。仍 **NO-GO**。

## 402. 事后主动补腿不能复制目标配对：0.95 上限仍 −$240，0.98 更差（2026-10-24）

目标的 paired 条件是先拿到两腿、pair cost 中位约 0.97–0.98，不是先裸持
NO 再追 YES。为验证“只限制补腿、不限制开仓”是否可行，在 q200 原参数上
只加 `--complete-naked`，分别把 `--complete-max-cost` 设为 0.95/0.98，
跑最差窗 10-21→22：

| 补腿上限 | fills | 买入 | 股数 | merge 股数 | realized | 最差事件 | 说明 |
|---:|---:|---:|---:|---:|---:|---:|---|
| 不补腿（基线） | 196 | $2,981 | 3,962 | 600 | **−$274.30** | −$166 | 裸 NO 尾部 |
| **0.95** | 357 | $4,475 | 7,409 | 2,517 | **−$240.15** | −$175 | 多锁 1,917 股仍不够 |
| **0.98** | 366 | $4,471 | 7,919 | 3,102 | **−$319.82** | −$175 | 补得更多但买贵了 |

0.95 确实把 merge/buy 从 15.1% 提到 34.0%，但新增 YES 成本抵消了锁价，
残余 NO 仍有 2,375 股；0.98 把 merge 提到 39.2%，却把 realized 拉低到
−$320。**事后 taker 补腿不是目标配对优势的可复制机制**，不新增前向臂；
继续 q200/d100 原始裸 NO carry，等待 120h/30 天前向。

证据：`q200_complete095_smoke_10-21_2026-10-24.json`、
`q200_complete098_smoke_10-21_2026-10-24.json`。仍 **NO-GO**。

## 403. improve1 抢队列：最差窗收窄但八窗 edge 掉到 2.59c，关闭（2026-10-24）

q200 基线是 join touch（`improve 0`）。为验证“多报 1 tick 抢 FIFO 队列”
能否在更深队列里增加成交，只把 `--improve` 改为 1，其余 q200 参数不变：

| 配置 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q200 基线 | 1,336 | — | 33,051 | +$1,563.33 | **4.73c** | 7/8 | −$274.30 | $4,892 | $499 |
| **improve1** | **2,177** | **$35,332** | **48,117** | **+$1,245.80** | **2.59c** | **5/8** | **−$178.61** | **$5,225** | **$500** |

- 10-21 单窗确实从 −$274.30 收窄到 −$178.61，但 10-14/10-19/10-21
  三个窗口为负，正窗从 7/8 掉到 **5/8**；多出的 15K 股没有带来净收益。
- 多报 1 tick 增加了约 62% 成交，却把单位 edge 压掉 2.14c，并抬高 maxinv。
  **q200/d100 继续 join touch，不启用 improve1，不新增前向臂。**

证据：`q200_improve1_8w_2026-10-24/` 八个窗口 JSON/log，
`q200_improve1_smoke_10-21_2026-10-24.json`。仍 **NO-GO**。

## 404. hedge-yes + min-edge 3c：q5 仍有 4.66c/6-of-8，10-22 OOS 10.34c；预注册为门禁后候选（2026-10-24）

q200 基线默认只在持有 NO 时按 1c 锁价被动补 YES。把补腿锁价提高到 3c
（`--hedge-yes --min-edge 0.03`，NO 开仓参数不变）后，裸 NO 尾部下降，
但成交容量明显变小。八窗与独立 OOS 如下：

| 口径 | fills | 买入 | 股数 | realized | edge | 正窗/负事件 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 八窗 q1 | 494 | $10,621 | 12,816 | **+$620.06** | **4.84c** | 6/8 | $1,802 | $460 |
| **八窗 q5** | **310** | **$6,907** | **8,166** | **+$381.08** | **4.66c** | **6/8** | **$1,115** | **$497** |
| OOS 10-22 q1 | 45 | $604 | 792 | +$71.52 | **9.03c** | 0 负事件 | $553 | $167 |
| **OOS 10-22 q5** | **24** | **$476** | **587** | **+$60.76** | **10.34c** | **0 负事件** | **$434** | **$126** |
| OOS 10-13 q1 | 8 | $100 | 108 | +$8.00 | 7.59c | 0 负事件 | $100 | $56 |
| OOS 10-13 q5 | 4 | $38 | 40 | +$3.00 | 6.78c | 0 负事件 | $38 | $23 |

- q5 八窗 top1/top5 事件占比 **14.3% / 55.1%**；30 天门只看 top-event
  ≤25%，这一点通过，但 top5 仍偏高。q1 的 top1/top5 为 9.7% / 40.0%。
- 10-22 OOS 的结算覆盖 98.6%（q1）/100%（q5）；10-23 窗只有 8.5%
  买入额有 exact 0/1 结算，已明确排除，不参与任何结论。
- 10-13 更早窗也只有 **8/4 fills**，方向为正但样本极小，只能作方向性
  支持，不能当独立 gate。
- 这是**低容量、低库存**的互补候选，不是 q200 的替代：八窗 q5 只有
  $381、310 fills，远低于 q200 的绝对额；但单位 edge 和 5× 队列鲁棒性
  明显更好。
- 低成交的机制已确认：`min_edge=3c` 在初始两腿报价阶段就会拒绝
  pair sum 约 0.98 的紧盘口，hedge 分支不会把这类报价救回来。因此它同时
  是“薄 edge 过滤 + 补腿”，不是免费的尾部保险；replay 和 live 走同一
  `quote_bucket` 路径。
- 3c 是在看到 10-21 尾部后选的，不能把八窗/OOS 当作无偏 PASS。已预注册
  `q200_hedgeyes3c`，并已于 **2026-10-24 23:33 CST** 作为独立低容量
  前向臂启动（watchdog `72312`、shadow `72356`）；官方起点取 00Z 后
  首个非零报价。q200/d100 的起点和 gate 完全不变。
- 把同一 3c 补腿机制直接加到 24–48h 低带 sleeve（size20、0.80–0.85、
  min24/max48）时，原始参数和加 `min-yes-mid=1.0` 两种写法都出现
  **0 fills**；这是报价/价差结构与补腿机制不兼容，不是容量结论。该组合
  不成立，不再重跑，也不并入低带 watchlist。

证据：`q200_hedgeyes3c_8w_2026-10-24/`、`q200_hedgeyes3c_q5_8w_2026-10-24/`、
`q200_hedgeyes3c_oos_10-22_2026-10-24/`、
`prereg_q200_hedgeyes3c_2026-10-24.json`。仍 **NO-GO**。

**2026-10-25 00:2x 参数审计更正：** 上面的 3c 历史 q1/q5 回放实际使用了
`--improve 1 --min-yes-mid 1.0`，而 live h3 使用 `--improve 0`。严格匹配
live 的八窗 q1 为 **369 fills / $9,067 / 10,689 股 / +$504.76 / 4.72c /
6-of-8**，q5 为 **126 fills / $3,568 / 4,081 股 / +$116.61 / 2.86c /
6-of-8**。旧的 +$620/+$381 不能作为 h3 的历史先验；详见 §408。

## 405. 目标长期账本刷新到 10-25：累计 +$33,484，仍是尾部依赖；活动流水确认 pair lock + 残腿 NO（2026-10-25 00:1x）

用完整 closed/open 重抓把目标数据从 10-23 刷新到 10-25。closed
**58,678** 行、open **21,998** 行；closed realized **+$49,520**，open
realized **+$145,119**、cash **−$161,154**、open net **−$16,036**，
合计 **+$33,484**；生命周期买入成本 **$2,243,006**，净/成本 **1.49%**。
月度净额 5–10 月分别为 **+$2,273 / +$2,355 / +$7,489 / +$5,866 /
+$10,341 / +$5,159**，但 8–10 月剔除每月 top1% 条件后为
**−$5,629 / −$10,044 / −$11,422**，尾部依赖没有改变。

干净单腿 NO 的结算口径仍是最稳的可复制部分：

| 价带 | 条件 | 股数 | 结算 P&L | 单位 edge | 正月份 |
|---|---:|---:|---:|---:|---:|
| 0.80–0.90 | 1,301 | 65,062 | +$4,938 | **+7.59c** | **6/6** |
| 0.90–0.95 | 890 | 41,499 | +$2,532 | **+6.10c** | **6/6** |
| 0.80–0.95 | 2,191 | 106,561 | +$7,470 | **+7.01c** | **6/6** |
| 0.95–1.00 | 715 | 26,408 | +$711 | +2.69c | 2/6 |

配对条件 **23,465 个 / +$165,238**，拆成 pair lock **+$79,595** 与
residual **+$85,643**；resolved 子集为 +$163,360 = lock +$78,988 +
residual +$84,372。单看持仓快照仍会把 merge 现金记到 YES 腿，不能据此
宣称存在可交易的方向性 YES edge。

用全部可得 24h 活动窗按 MERGE/结算重建（9,695 个条件、992,811 股、
$544,380 买入、按买入额覆盖 95.4%；981 个未决条件只排除、不用 mark）：
**pair lock +$4,420.65、残腿 YES −$355.08、残腿 NO +$3,436.07，
合计 +$7,501.64 / +0.756c/股**。2,188 个事件中 1,196 正（54.7%），
top1/top5 事件利润占比 **2.6% / 11.7%**，正城市 44/51。最新
`2026-10-24_1100_24h` 窗口只有 13.3% 覆盖，未计入结论。

资本周转：28 个完整窗口的买入中位 **$20,249/天**、p90 **$26,200**；
结构性回收中位 **$20,878/天**；峰值净流出中位 **$648**、p90 **$1,509**、
最大 **$2,099**。目标仍是“小单、广覆盖、配对锁价 + 残腿 NO”，
不是单边天气预测。我们的 q200 单位 edge 更高但容量只有其约 1/6，
因此不能从这次刷新新增前向臂；q200/d100 的 120h/30 天 gate 不变。

证据：`target_refresh_2026-10-25.json`、
`target_activity_econ_2026-10-25.json/.txt`、
`target_capital_cycle_2026-10-24_expanded.txt`。仍 **NO-GO**。

## 406. 0.85–0.90 放大到 300：八窗 +$1,303/4.39c，低于基线，否决（2026-10-25 00:0x）

目标长期干净 NO 在 0.85–0.90 的结算 edge 最高（+8.85c，刷新后
0.80–0.90 整体 +7.59c），因此只改一个变量：q200 的 0.80–0.85 维持
200 股，0.85–0.90 放大到 300 股，0.90–0.95 仍为 67 股。其余参数
（3–12h、queue1+sticky、stable3h≤3c、NO spread≤4c、cap500、book300、
cycle30、min_vol24=25、allow-list 5,954）完全不变。

| 口径 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q200 基线 | 1,336 | $26,583 | 33,051 | **+$1,563.33** | **4.73c** | 7/8 | −$274.30 | $4,892 | $499 |
| **mid300** | **1,376** | **$23,953** | **29,683** | **+$1,303.09** | **4.39c** | **7/8** | **−$196.75** | **$4,133** | **$499** |

- 10-14 控制窗从 **+$18.06** 退到 **−$196.75**；Madrid 尾部由
  −$177.89 放大到 **−$267.06**，Los Angeles 由 −$18.54 变为 −$94.75。
  放大中带并没有提高总收益，只是把尾部仓位放大。
- 八窗绝对额少 **$260**、单位 edge 低 **0.34c**；虽然最差窗和 maxinv
  略小，但不足以抵消收益/edge 退化。**不晋级、不新增前向臂。**

证据：`q200_mid300_8w_2026-10-25/` 八个窗口 JSON/log 与
`summary.json`。仍 **NO-GO**。

## 407. lowest 24–48h 去掉 stable/spread/depth 八窗：151 fills/+$15.20/0.82c，仍无容量（2026-10-25 00:1x）

目标长期 lowest 单腿 NO 0.80–0.95 有 119 个条件、3,899 股、
**+$455.17 / +11.67c**、26/26 天正、9/9 城市正。此前 q200 参数在
lowest 3–12h 为 0 fills；本轮把窗口改到 24–48h，并**关闭**
stable3h、NO spread、touch depth 三个过滤器，只保留 NO 0.80–0.95、
queue1+sticky、ladder3、cap500、settle cutoff 到 10-24T12Z：

- 10-21 单窗：3–12h **2 fills**；24–48h **21 fills / $215 买入**。
- 八窗合计：**151 fills / $1,309 买入 / 1,843 股 / +$15.20 /
  +0.82c / 6-of-8**；最差窗 **−$94.40**，maxinv **$220**，
  maxevent **$109**；7 个窗口结算覆盖 100%，10-21 为 89.7%。

即使把过滤器全部放开，我们的 FIFO 执行也只能拿到目标最低温 edge 的
很小一部分，绝对额不足以成为卫星仓。**lowest 继续只作观察，不新增
前向臂；不再为最低温放宽 allow/mid/spread/depth。**

证据：`lowest_24_48_nofilter_8w_2026-10-25/` 八个窗口 JSON/log 与
`summary.json`；`target_lowest_watchlist_2026-10-24.json`。仍 **NO-GO**。

## 408. 3c hedge 历史参数错配：improve1 抬高 edge；live-matching q1 仍 +$504.76/4.72c，q5 只有 2.86c（2026-10-25 00:2x）

发现 `q200_hedgeyes3c_8w_2026-10-24/` 与 `q200_hedgeyes3c_q5_8w_2026-10-24/`
的 JSON `name` 都是 `h8s5_ym1_i1`：历史回放用了 `--improve 1`，而实际
启动的 h3 前向臂是 `--improve 0`。这是参数错配，不是小噪声：

| 口径 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 旧 improve1 q1 | 494 | $10,621 | 12,816 | +$620.06 | 4.84c | 6/8 | −$65.87 | $1,802 | $460 |
| **live-matching q1** | **369** | **$9,067** | **10,689** | **+$504.76** | **4.72c** | **6/8** | **−$60.97** | **$1,747** | **$389** |
| 旧 improve1 q5 | 310 | $6,907 | 8,166 | +$381.08 | 4.67c | 6/8 | −$84.82 | $1,115 | $497 |
| **live-matching q5** | **126** | **$3,568** | **4,081** | **+$116.61** | **2.86c** | **6/8** | **−$115.85** | **$1,044** | **$281** |

- live-matching q1 仍高于 4c 且 6/8 正，但绝对额只有 $505/8 天；按 120h
  折算约 230 fills，只比 200 门高一点。它只能算低容量前向 probe。
- live-matching q5 跌到 **2.86c**，低于 3.83c 生存门；不能再说 3c hedge
  在深队列下仍稳健。
- 已启动的 h3 参数和起点不修改、不重启；只更正预注册的历史基准和预期。
  h3 继续独立跑 120h/30 天，gate 以真实前向为准。

证据：`q200_hedgeyes3c_live_q1_8w_2026-10-25/`、
`q200_hedgeyes3c_live_q5_8w_2026-10-25/`。仍 **NO-GO**。

## 409. hedge 门槛扫描：2c 是 q1 最优折中（+$1,294.68/5.03c/962 fills），但 q5 仅 2.93c（2026-10-25 00:2x）

在严格匹配 live（`--improve 0 --min-yes-mid 1.0`）下扫描
`--hedge-yes --min-edge` 的 1c/2c/3c：

| min_edge | 队列 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1c（q200 基线） | q1 | 1,336 | $26,583 | 33,051 | +$1,563.33 | 4.73c | 7/8 | −$274.30 | $4,892 | $499 |
| **2c** | **q1** | **962** | **$20,976** | **25,743** | **+$1,294.68** | **5.03c** | **6/8** | **−$90.75** | **$3,726** | **$499** |
| **2c** | **q2** | **635** | **$15,488** | **18,591** | **+$926.48** | **4.98c** | **6/8** | **−$72.38** | **$3,045** | **$499** |
| 3c | q1 | 369 | $9,067 | 10,689 | +$504.76 | 4.72c | 6/8 | −$60.97 | $1,747 | $389 |
| 1c | q5 | 416 | $11,810 | 13,729 | +$562.14 | 4.09c | 5/8 | −$263.77 | $2,746 | $495 |
| **2c** | **q5** | **273** | **$8,218** | **9,414** | **+$275.38** | **2.93c** | **5/8** | **−$122.40** | **$2,153** | **$495** |
| 3c | q5 | 126 | $3,568 | 4,081 | +$116.61 | 2.86c | 6/8 | −$115.85 | $1,044 | $281 |

- 2c 在 q1 下同时优于 3c 的绝对额/edge，并比 1c 的 edge 高 0.30c、
  最差窗小 $183；代价是正窗从 7/8 降到 6/8，绝对额少 $269。
- 2c 在 q2 仍有 **+$926.48 / 4.98c / 6-of-8**，最差窗 −$72.38，
  maxinv $3,045；它不是只在 q1 成立，2× FIFO 下仍高于 4c。
- q5 是决定性否决：2c 只有 **2.93c**、5/8 正，低于 3.83c 生存门。
  3c 的 q5 也低于门。**深队列下只有 1c 仍勉强 ≥4c（4.09c）。**
- 2c 的独立 OOS 方向为正：10-22 **76 fills / +$136 / 8.46c / 94.2%
  覆盖 / 0 负事件**；10-13 **12 fills / +$14 / 7.41c / 100%**，但 10-13
  样本太小，只能作方向性支持。
- **2026-10-25 00:34 CST 已启动为独立前向臂** `shadow_h12q200m3c500h2_8095`
  （watchdog PID 92609、shadow PID 92663）。它不改 q200/d100/h3；
  独立首个非零报价起点、独立 120h/30 天判定，不能替代或救援主臂。

证据：`q200_hedgeyes2c_live_q1_8w_2026-10-25/`、
`q200_hedgeyes2c_live_q5_8w_2026-10-25/`、
`q200_hedgeyes2c_live_q1_oos_2026-10-25/`、
`prereg_q200_hedgeyes2c_2026-10-25.json`。仍 **NO-GO**。

## 410. q200_hedgeyes2c 独立前向臂启动：2c 是当前最佳 hedge 候选（2026-10-25 00:35）

2c 的 q1/q2/OOS 证据足以让它独立跑一个前向样本，而且它和 h3 只差
`--min-edge`，不会污染 q200/d100/h3 的账本。已在 **2026-10-25 00:34:36 CST**
启动 `shadow_h12q200m3c500h2_8095`（watchdog PID **92609**、shadow PID
**92663**），参数与 h3 完全相同，仅 `--min-edge 0.02`；当前 `quotes 0`，
官方起点取 00Z 后首个非零报价，不用进程启动时间。

启动时的历史基准：

| 口径 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 |
|---|---:|---:|---:|---:|---:|---:|---:|
| q1 八窗 | 962 | $20,976 | 25,743 | +$1,294.68 | 5.03c | 6/8 | −$90.75 |
| q2 八窗 | 635 | $15,488 | 18,591 | +$926.48 | 4.98c | 6/8 | −$72.38 |
| q5 八窗 | 273 | $8,218 | 9,414 | +$275.38 | 2.93c | 5/8 | −$122.40 |
| OOS 10-22 q1 | 76 | $1,318 | 1,607 | +$136 | 8.46c | 0 负事件 | — |
| OOS 10-13 q1 | 12 | $174 | 189 | +$14 | 7.41c | 0 负事件 | — |

2c 不是“已通过”：q5 低于 3.83c，q1/q2 只有 6/8 正窗，且 2c 阈值是
在看到 1c/3c 结果后选的。它现在只拿到一个独立前向样本，必须等自己的
120h/30 天 gate；q200/d100 主门禁和 h3 的独立门禁都不变。

手工 h3 start watcher（PID 73321）已于 **00:36 CST** 停止。它和 watchdog
的首个非零报价记录重复，而且单臂 watcher 有覆盖 `start.json` 的风险；
现在由 watchdog 统一记录 h2/h3，现有 q200/d100 起点不受影响。

证据：`prereg_q200_hedgeyes2c_2026-10-25.json`、
`data/shadow_h12q200m3c500h2_8095/`（runtime）。仍 **NO-GO**。

## 411. h2 八窗成交结构：edge 来自更严格的 NO 过滤，不是补腿量增加（2026-10-25 00:4x）

对 q200 1c、h2 2c、h3 3c 的八窗逐笔日志做同口径拆解：

| 臂 | fills | 股数 | merge/buy | merge$ | settle$ | total$ | edge | 正窗 | 最差窗 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q200 1c q1 | 1,336 | 33,051 | 9.0% | +$83.98 | +$1,479.34 | +$1,563.33 | 4.73c | 7/8 | −$274.30 |
| **h2 2c q1** | **962** | **25,743** | **7.5%** | **+$67.09** | **+$1,227.60** | **+$1,294.68** | **5.03c** | **6/8** | **−$90.75** |
| h3 3c q1 | 369 | 10,689 | 3.9% | +$18.09 | +$486.67 | +$504.76 | 4.72c | 6/8 | −$60.97 |

h2 相对 q200：总股数少 **22.1%**、fills 少 **28.0%**，其中
NO 0.80–0.85 从 7,658 股降到 5,189 股（−32.2%）、NO 0.90–0.95
从 13,814 股降到 10,752 股（−22.2%）。merge 率反而从 9.0% 降到
7.5%，残腿 NO 从 26,795 股降到 21,602 股。**edge 提升来自“少做薄单”，
不是补腿成交变多**；h3 则更极端（3.9% merge、10,689 股）。

这解释了为什么 h2 的 q1/q2 比 q200 单位 edge 高、绝对额低，也解释了
q5 为什么掉到 2.93c：过滤在浅队列下有效，深队列会把剩下的好单也拿走。
前向 gate 必须同时看 fills、股数和 merge 率，不能只看 edge。

证据：上述三个八窗目录的 `fills` 日志。仍 **NO-GO**。

## 412. h2 单事件上限 300：edge 掉到 3.96c，最差窗不变，否决（2026-10-25 00:4x）

h2 的 q1 尾部集中在 Madrid/Miami 单事件，因此只把 `max-event-exposure`
从 500 收到 300，其余参数完全不变：

| 口径 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| h2 q1 基线 | 962 | $20,976 | 25,743 | **+$1,294.68** | **5.03c** | 6/8 | −$90.75 | $3,726 | $499 |
| event300 | 943 | $19,726 | 24,298 | +$962.61 | 3.96c | 6/8 | −$90.75 | $3,264 | $299 |

上限确实把 maxevent 压到 $299，但只少 1,445 股、少 $332 利润，edge
掉 1.07c，最差窗完全没有改善。**事件上限 300 否决，不再扫 200/400 等
邻近值；h2 保持 cap500。**

证据：`q200_hedgeyes2c_event300_q1_8w_2026-10-25/` 八个窗口 JSON/log 与
`summary.json`。仍 **NO-GO**。

## 413. q20_low48_high12 单窗 smoke 失败：24–48h 低带扩容为 −$59，关闭（2026-10-25 00:5x）

`prereg_q20_low48_high12_2026-10-24` 一直没有执行。用 10-20→21 单窗
（该窗 q200 为正）跑预注册配置：base size20、≤12h late-size200、
24–48h 低带、min3/max48、stable3h≤3c、spread≤4c、depth≤100、cap500、
queue1+sticky、settle cutoff 10-27T12Z：

| 口径 | fills | 买入 | 股数 | realized | edge | 最差事件 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| q20_low48_high12 | 425 | $3,968 | 5,091 | **−$59** | **−1.16c** | −$113 | $3,408 | $186 |
| q200 同窗 | 214 | $3,359 | 4,066 | **+$174.77** | **+4.30c** | — | $3,054 | $258 |

NO-only fill-size 分桶全部为负：<5 股 −7.13c、5–10 −11.10c、
10–20 −1.27c、20–50 −4.36c；65 个事件中 10 个负。加入 24–48h
低带后，成交从 4,066 股增到 5,091 股，但新增量是负 edge，直接把
窗口从 +$174.77 拉到 −$59。**预注册的 ≥$1,900 / ≥4c 门槛在单窗
已不可能通过，不跑八窗，low48_high12 分支关闭。**

证据：`q20_low48_high12_smoke_2026-10-25/`。仍 **NO-GO**。

## 414. 窄带低带 24–48h 通过 q1/q2/q5：八窗 +$607/4.41c，已启动独立前向臂（2026-10-25 00:5x）

与刚失败的宽低带不同，按 `prereg_q20_low24_48_8085` 只做 NO 0.80–0.85、
24–48h、size20、queue1+sticky、spread4、depth100、cap500、exposure3000：

| 队列 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent | 覆盖 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **q1** | **1,061** | **$10,341** | **13,759** | **+$607.01** | **4.41c** | **6/8** | −$66.36 | $1,378 | $402 | 99.1% |
| **q2** | **710** | **$7,887** | **10,099** | **+$424.45** | **4.20c** | **6/8** | −$104.19 | $1,141 | $323 | 99.1% |
| **q5** | **408** | **$4,819** | **6,099** | **+$246.89** | **4.05c** | **5/8** | −$39.87 | $743 | $234 | 99.2% |

事件集中度：q1 **198 个事件 / 158 正 / 40 负，top1 12.7% / top5 36.9%**；
q2 168 / 138 / 30，top1 14.2% / top5 45.1%；q5 127 / 103 / 24，
top1 16.3% / top5 54.6%。三条口径的 top1 都低于 30 天 gate 的 25%，
正事件率约 80%，但 top5 仍偏高，必须靠前向样本确认。

这是目前唯一在 **5× FIFO 下仍 ≥4c** 的新容量候选；q1/q2 正窗 6/8，
q5 正窗 5/8，仍不能当 PASS。宽低带 `low48_high12` 单窗为 −$59，说明
收益集中在 0.80–0.85 窄带，而不是整个 0.80–0.95 低带。

已于 **2026-10-25 00:54:46 CST** 启动独立前向臂
`shadow_low24_48_8085_8095`（watchdog PID **98973**、shadow PID **99012**）。
首个非零报价已于 **2026-10-24T16:56:54Z（00:56:54 CST）** 记录
（quotes 18）；120h 为 **2026-10-30 00:56:54 CST**，30 天为
**2026-11-24 00:56:54 CST**。它不并入 q200 账本，独立 gate，
不能替代 q200/d100/h2/h3。

与 q200 的已有组合诊断（`combined_q200_low_8w_2026-10-24.json`，low20
sleeve）为 q1 **+$2,157 / 4.61c / 6-of-8**、严格下界 $1,997–$2,184；
q5 **+$803 / 4.05c / 5-of-8**。目标八窗 strict known 为 **+$1,606.59**，
但事件上界仍有 **$2,363**，所以 q1 点估计虽然高于目标已知值，仍不能
宣称稳定超越；必须等 low 臂和 q200 的真实前向 gate。

证据：`q20_low24_48_8085_8w_2026-10-25/`、`_q2_`、`_q5_` 三个目录；
`combined_q200_low_8w_2026-10-24.json`；
`prereg_q20_low24_48_8085_2026-10-24.json`。仍 **NO-GO**。

## 415. 低带 size50：绝对额 +$770 但 edge 3.47c，保留 size20（2026-10-25 01:1x）

低带 size20 已启动；再只把 size 放大到 50（其余完全不变）跑八窗：

| 口径 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| size20 | 1,061 | $10,341 | 13,759 | +$607.01 | **4.41c** | **6/8** | −$66.36 | $1,378 | $402 |
| **size50** | **1,005** | **$17,202** | **22,180** | **+$770.54** | **3.47c** | **5/8** | **−$164.75** | $2,398 | $499 |

size50 确实多赚 $163，但 edge 掉 0.94c、正窗少一个、最差窗放大 2.5 倍；
不满足 4c 门槛。**保留 size20，size50 不晋级；不再扫 size30/40 的邻近值。**

证据：`q20_low24_48_8085_s50_q1_8w_2026-10-25/` 八个窗口 JSON/log 与
`summary.json`。仍 **NO-GO**。

## 416. 低带 + 2c YES 补腿：八窗 +$529/6.26c/7-of-8；10-13 OOS 为正，10-22 仍未决（2026-10-25 01:2x）

在已启动的窄带低带 `q20_low24_48_8085`（NO 0.80–0.85、24–48h、size20、
queue1+sticky、spread4、depth100、cap500、exposure $3K）上只加
`--hedge-yes --min-edge 0.02`，其余参数完全不变，跑同一组八个窗口：

| 队列 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent | 覆盖 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **q1** | **622** | **$6,506** | **8,449** | **+$529.10** | **6.26c** | **7/8** | −$22.05 | $970 | $170 | 98.8% |
| **q2** | **438** | **$5,130** | **6,480** | **+$478.49** | **7.38c** | **7/8** | −$14.45 | $801 | $165 | 98.9% |
| **q5** | **249** | **$3,229** | **4,018** | **+$297.55** | **7.41c** | **7/8** | −$30.61 | $598 | $152 | 98.9% |

q1 事件集中度 **159 个事件 / 128 正 / 31 负，top1 6.9% / top5 29.0%**；
q2 135/110，top1 7.4% / top5 29.7%；q5 95/80，top1 9.4% / top5 36.9%。
与不加补腿的低带 q1 相比：

| 口径 | realized | edge | 正窗 | 最差窗 |
|---|---:|---:|---:|---:|
| low no-hedge q1 | +$607.01 | 4.41c | 6/8 | −$66.36 |
| **low + 2c hedge q1** | **+$529.10** | **6.26c** | **7/8** | **−$22.05** |

补腿让绝对收益少约 **$78**，但单位 edge 提高 **1.85c**、正窗多一个、
最差窗收窄约 **$44**；这是目前最强的低带候选。q2 在 2× FIFO 下仍有
7.38c，q5 有 7.41c，但 q5 八窗只有 249 fills，按 120h 折算约 156 fills，
低于 200 fills 门，**q5 不能作为容量通过**。

**独立窗复核：**

- **10-13T14:08:05Z → 10-14T12:00Z**：39 fills、买入 $417.74、520.14 股、
  realized **+$42.66 / 8.20c / 100% 真实结算**；16 个事件中 13 正 3 负，
  maxinv $397、maxevent $68。窗口完全结算，但只有 39 fills，只能作方向性
  支持，不能替代前向门。
- **10-22T12:00Z → 10-23T12:00Z**：41 fills、买入 $455.17、570.81 股、
  realized **−$34.30 / −6.01c**，但真实结算覆盖只有 **29.29%**，
  未决成本 **$321.87**、mark **−$19.72**；13 个事件中只有 2 个已结算
  （1 负）。**这不是最终结果，不能据此判定失败，也不能用 mark/近 0/1
  价格补成结算。** 等 10-22 低带 cohort 真实结算后重跑，再更新结论。

已于 **2026-10-25 01:14:18 CST** 启动独立 A/B
`shadow_low24_48_8085_h2_8095`（watchdog PID **6972**、shadow PID
**7073**）；首个非零报价 **2026-10-25 01:15:27 CST /
2026-10-24T17:15:27Z**（13 quotes）。120h 门为
**2026-10-30 01:15:27 CST**，30 天门为 **2026-11-24 01:15:27 CST**。
它不替代 low no-hedge、q200/d100/h2/h3，不并入 q200 账本；ledger audit
当前 **OK**，watchdog 已将其写入 `start.json` 和 `first_quotes.json`。

证据：`q20_low24_48_8085_h2_q1_8w_2026-10-25/`、`_q2_`、`_q5_`
三个目录；`q20_low24_48_8085_h2_q1_oos_2026-10-25/`；
`prereg_q20_low24_48_8085_h2_2026-10-25.json`。仍 **NO-GO**，
没有任何策略通过 120h/30 天前向门，不碰实盘资金。

## 417. 历史八窗首次严格超越目标上界：q200+2c 补腿保守下界 +$1,975 vs 目标上界 +$1,857（2026-10-25 01:4x）

> **2026-10-25 02:0x 更正：本节 q200 八窗 JSON 实际是 `min_yes_mid=0.10` 的
> y10 诊断，不是 live q200（`min_yes_mid=0`）。因此本节“q200 base + 低带
> 2c 严格超越目标上界”的结论**撤回**；live-matching ym0 q200 只有
> 1.77c、最差窗 −$490.63。正确候选见 §418。**

10-22 cohort 已 **100% 真实结算**，10-23 为 **97.8%**。用新结算缓存重跑
目标 8 个活动窗（10-15..22 文件，覆盖 10-14T12Z→10-22T12Z），目标
strict 已知 **+$1,553.73**，33 个未决条件 / 1,409 股 / $899.20 成本；
按“每个温度事件恰好一个 YES”的事件边界为 **+$1,269.81…+$1,857.47**。
旧的 **+$1,606.59 / 上界 +$2,362.61** 是旧结算快照，已被本结果取代。

用新脚本 `combined_sleeve_replay.py` 把 q200 cap100 与低带 2c 补腿按
共享库存、连续持仓、真实到期结算重放；事件上限分别跑不限制和共享
$500 两版：

| 口径 | fills | 股数 | realized | edge | 正窗 | 最差窗 | 严格区间 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 目标 8 窗 | — | 311,816 | **+$1,553.73** | 0.50c | 6/8 | −$62.50 | **$1,269.81–$1,857.47** | — | — |
| q200 单独 | 1,336 | 33,051 | +$1,566.79 | 4.74c | 7/8 | −$270.84 | — | $4,892 | $499 |
| 低带 2c 补腿 | 622 | 8,449 | +$529.10 | 6.26c | 7/8 | −$22.05 | — | $970 | $170 |
| 组合，不共享 cap | 1,958 | 41,500 | **+$2,095.88** | **5.05c** | 6/8 | −$220.13 | **$2,041.55–$2,105.55** | $6,451 | $563.51 |
| **组合，共享 $500 cap** | **1,954** | **41,065** | **+$2,029.35** | **4.94c** | **6/8** | **−$220.13** | **$1,975.02–$2,039.02** | **$6,286** | **$494.57** |

共享 cap 版本只丢掉 4 笔 / $368.30 买入，仍保留 4.94c edge。
**组合保守下界 $1,975.02 比目标最有利上界 $1,857.47 高 $117.56**；
即使目标 33 个未决条件全部按最有利方式结算，历史八窗仍是我方更高。
目标买入额 **$159,431**，是我方 $32,720 的 **4.87 倍**，但目标利润
更低；这是目前第一次同时满足“绝对额超过目标上界 + 单位 edge 远高于目标”。

**尾部仍未解决。** 10-21→22 窗口组合为 **−$220.13**，目标为
**+$147.95**；q200 该窗 **−$270.84**，主要来自 SF **−$166**、Miami
**−$160** 的 200 股尾部，低带补腿只贡献 +$50.71。目标同窗靠 Istanbul
10-20 的 **+$248.40** 等事件抵消亏损，说明目标仍有明显的跨事件/跨日
尾部依赖。不能因为八窗总和超越就宣称长期稳定。

**补腿阈值扫描（q1，八窗）：**

| 补腿阈值 | fills | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1c | 1,107 | 14,141 | +$545.47 | 3.86c | 6/8 | −$68.88 | $1,355 | $389 |
| **2c** | **622** | **8,449** | **+$529.10** | **6.26c** | **7/8** | **−$22.05** | **$970** | **$170** |
| 2.5c | 310 | 4,255 | +$264.75 | 6.22c | 7/8 | −$9.25 | $532 | $113 |
| **3c** | **214** | **3,047** | **+$355.09** | **11.65c** | **8/8** | **+$6.27** | **$388** | **$103** |

2c 仍是主候选：绝对额、容量和尾部折中最好。3c 的 edge/正窗极强，
但八窗只有 214 fills，折合 120h 约 **134 fills**，低于 200 fills 门，
只能作为低容量卫星/watchlist，不能替代 2c。1c edge 只有 3.86c，2.5c
被 2c 支配；不再扫邻近阈值。

q5 压力下组合（q200 q5 + 低带 2c q5，共享 cap）为 **+$824.49 / 4.70c /
5-of-8 / 最差 −$239.82 / 严格 $795.60–$829.60**；低带 q5 只有 249 fills，
容量门失败，故 q5 只作压力诊断，不晋级。

证据：`combined_q200_low_h2_q1_8w_2026-10-25.json`、
`combined_q200_low_h2_q5_8w_2026-10-25.json`、
`combined_q200_low_base_q1_8w_2026-10-25.json`、
`combined_q200_low_h2_summary_2026-10-25.json`、
`target_econ_8w_strict_2026-10-25.json`、
`q20_low24_48_8085_h{1,2,25,3}_q1_8w_2026-10-25/`。
**结论：历史八窗严格超越目标上界，但仍是样本内选择，且尾部差于目标；
继续 NO-GO，等 q200/d100、低带 2c 前向 120h/30 天门。**

## 418. 口径更正：live q200 base 只有 1.77c；q200 h2 + 低带 2c s30 越过目标上界（2026-10-25 02:1x）

> **2026-10-25 02:5x 二次更正：** 本节 q200 h2 的 962 fills /
> +$1,294.68 经显式 `--min-yes-mid 0 --min-vol24 25` 重跑后仍成立
> （`min_leg 0.80` + `max_yes_mid 0.70` 使 YES initiation 非绑定，
> `min_vol24` 25/0 逐窗相同）。此前“vol25 只有 +$907.80、s30 低于目标
> 上界”的回放不可复现，已作废。s30 组合仍为 +$1,968.22/5.39c，严格
> $1,909.61–$1,978.61；更强候选见 §419（s80/s100）。

`pair_shadow_replay.py` 在没有显式 `--min-yes-mid` 时会依次跑
`h8s5_i0` 和 `h8s5y10_i0`，但 `--fill-log-out` 只保留最后一组（y10）。
§417 误把 y10 当成了 live q200。live q200 的 watchdog 命令没有
`--min-yes-mid`，实际是 **ym0**。用 `--min-yes-mid 0` 重跑八窗：

| q200 口径 | fills | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| y10 旧诊断（非 live） | 1,336 | 33,051 | +$1,566.79 | 4.74c | 7/8 | −$270.84 | $4,892 | $499 |
| **ym0 live-matching** | **3,704** | **57,822** | **+$1,023.85** | **1.77c** | **7/8** | **−$490.63** | **$5,622** | **$500** |

**§417 的 q200 base + 低带 2c 组合结论作废。** q200 base ym0 本身低于
4c，也低于目标上界，不能再作为主候选。q200 h2/h3 live 命令实际没有
`--min-yes-mid`（默认 0），但 `min_leg 0.80` + `max_yes_mid 0.70`
使 YES initiation 非绑定；显式重跑确认 h2 的历史结果不受影响。

用 live-matching q200 h2（2c 补腿、NO-only）和低带 2c 补腿重新组合，
并把低带 size 从 20 扫到 30/40：

| 低带 size | 低带 realized | 低带 edge | 组合 uncapped | 组合 capped $500 | 严格区间 | 最差窗 | maxinv | maxevent |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 20 | +$529.10 | 6.26c | +$1,823.78 | **+$1,788.23** | $1,733.90–$1,797.90 | −$72.20 | $5,097 | $498 |
| **30** | **+$733.69** | **6.55c** | **+$2,028.37** | **+$1,968.22** | **$1,909.61–$1,978.61** | **−$86.24** | **$5,683** | **$497** |
| 40 | +$889.77 | 6.55c | +$2,184.45 | +$2,124.30 | $2,061.43–$2,135.43 | −$107.15 | $6,216 | $497 |

q200 h2 单独八窗为 **962 fills / 25,743 股 / +$1,294.68 / 5.03c /
6-of-8 / 最差 −$90.75 / maxinv $3,726 / maxevent $499**；低带 s30 为
**629 fills / 11,202 股 / +$733.69 / 6.55c / 7-of-8 / 最差 −$36.09 /
maxinv $1,295 / maxevent $247 / 覆盖 99.33%**。两者共享库存、连续持仓、
共享 $500 事件 cap 后，s30 组合只丢 3 笔 / $350.46。

目标八窗仍是 **known +$1,553.73 / 上界 +$1,857.47**。s30 组合 capped
保守下界 **$1,909.61** 比目标最有利上界高 **$52.14**，点估计高 $110.75；
s40 高 $203.96 但尾部 −$107.15 更差；s20 下界 $1,733.90 低于目标上界。
s30 是第一个在 live 口径下越过目标上界的组合；随后 s80/s100 的绝对额和
正窗数更好（§419），s30 降为低 size 对照。

10-13 全结算 OOS：q200 h2 + 低带 s30 为 **51 fills / 901 股 / +$83.66 /
9.29c / 100% 覆盖**，但 top1 19.35% / top5 71.53%，样本小且集中，只能
作方向性支持。10-22 低带 s30 仍需等 10-24 cohort 结算。

**当前决策：** q200 h2 已在前向运行；低带 s30 需要新增独立前向臂，
不能把 s20 的样本改 size。q200 base ym0 不再作为组合主腿；y10 旧数字
只保留为诊断。仍 **NO-GO**，不上实盘。

证据：`q200_cap100_ym0_8w_2026-10-25/`、
`q200_hedgeyes2c_live_q1_8w_2026-10-25/`、
`q20_low24_48_8085_h2_s30_q1_8w_2026-10-25/`、
`combined_q200h2_low_h2_s30_q1_8w_2026-10-25.json`、
`combined_q200h2_low_h2_s30_oos_10-13_2026-10-25.json`、
`combined_q200h2_low_h2_s30_summary_2026-10-25.json`、
`target_econ_8w_strict_2026-10-25.json`。

## 419. live 口径复核：q200 h2 为 +$1,294.68；低带 s100 组合 capped +$2,626（2026-10-25 02:5x）

前一轮把 `q200_hedgeyes2c_live_vol25` 的 **+$907.80 / 1,762 fills** 当成
live 结果，但该目录无法用 live 参数复现：live h2 的 `--min-yes-mid` 未传，
实际是 **0**；`--min-vol24` 未传，实际是 **25**。用显式
`--min-yes-mid 0 --min-vol24 25` 重跑八窗后，q200 h2 为
**962 fills / 25,743 股 / +$1,294.68 / 5.03c / 6-of-8 / 最差 −$90.75 /
maxinv $3,726 / maxevent $499**。`min_yes_mid` 在这里非绑定：`min_leg
0.80` 已阻止 YES initiation，而 `max_yes_mid 0.70` 更低；`min_vol24
25` 与 0 也逐窗相同（§397）。旧 +$907.80 目录不再作为证据。

低带 s100 八窗为 **646 fills / 17,579 买入 / 21,985 股 / +$1,413.77 /
6.43c / 7-of-8 / 最差 −$224.85 / maxevent $499 / 覆盖 99.62%**；
单窗 maxinv **$2,891**，连续持仓的 low sleeve maxinv 为 **$5,382**。
与 q200 h2 live 共享库存、共享 $500 事件 cap 后：

- uncapped **+$2,708.46 / 5.67c / 7-of-8 / 最差 −$275.00 / 严格
  $2,641.31–$2,720.31 / maxinv $7,812**；
- **capped +$2,626.28 / 5.57c / 7-of-8 / 最差 −$275.00 / maxinv $7,647 /
  maxevent $499.30 / 严格 $2,559.13–$2,638.13**，丢 6 笔 / $473.76。

目标八窗刷新后 known **+$1,571.83**、上界 **+$1,812.71**（19 个未决
条件；旧的 33 未决 / $1,857.47 已被 §420 的 cache 刷新取代）。s100 capped
保守下界比目标最有利上界高 **$746.42**，点估计高 $813.57。s80
组合为 **+$2,515.22 / 5.56c / 7-of-8 / 最差 −$224.07 / 严格
$2,448.07–$2,527.07**；s80 尾部更好，s100 绝对额更高。s30 组合也恢复为
**+$1,968.22 / 5.39c / 6-of-8 / 最差 −$86.24 / 严格
$1,909.61–$1,978.61**，但绝对额和 7/8 正窗不如 s80/s100。**s100 仍是
主候选，s80 是低尾部备选。**

10-13 全结算 OOS（live q200 h2 + 低带 s100）：q200 h2 **12 fills /
189 股 / +$14.50 / 7.68c**，低带 s100 **42 fills / 1,785 股 /
+$252.28 / 14.14c**；组合 **54 fills / 1,973 股 / +$266.78 / 13.52c /
100% 覆盖**。但 top1 25.37% / top5 84.08%，样本小且集中，只能作方向性
支持。10-22 低带仍有大量未决，不能判失败或成功。

按八个 capped 组合日窗做 i.i.d. bootstrap（10,000 次）：8 天 p01
**+$563.73**、p05 **+$1,239.80**、中位 **+$2,761.34**、正概率 **99.8%**；
30 天 p01 **+$6,116.26**、p05 **+$7,314.99**、中位 **+$10,188.85**。
这只是八窗重采样，不是前向保证。

**当前决策：** q200 h2 与低带 s100 都是 live-matching 历史候选；组合
maxinv $7,647 已超过单臂 $7,500 的共享上限，且尚无合并前向引擎。仍
**NO-GO**，不上实盘；等 h2/s100 各自的前向报价、120h/30d gate，并补一个
共享总暴露上限的组合前向引擎后再谈资金。

证据：`q200_h2_ym0_vol25_q1_8w_2026-10-25/`、
`q20_low24_48_8085_h2_s{30,40,50,60,80,100}_q1_8w_2026-10-25/`、
`combined_q200h2ym0vol25_low_h2_s{30,40,50,60,80,100}_q1_8w_2026-10-25.json`、
`combined_q200h2ym0vol25_low_h2_s100_oos_10-13_2026-10-25.json`、
`combined_q200h2ym0vol25_low_h2_s100_summary_2026-10-25.json`、
`target_econ_8w_strict_2026-10-25.json`。

## 420. 共享 $7,500 总暴露回放：s100 仍严格越过；d100+s80 是最低尾部备选（2026-10-25 03:0x）

`combined_sleeve_replay.py` 新增 `--max-exposure`：按时间顺序重放两腿成交，
在每次成交后按共享库存成本（扣除 pair merge）拒绝会突破总暴露的单。它是
**事后保守过滤**，不是重新报价的合并引擎；但能回答“$7,500 共享上限下还
剩多少”。新增单测覆盖“超限拒绝”和“merge 释放预算”，
`scripts/test_combined_sleeve_replay.py` 7/7 通过。

在事件 cap $500 + 共享暴露 $7,500 下：

| 组合 | fills | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | 严格区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| q200 h2 + 低带 s100 | 1,601 | 47,172 | **+$2,610.78** | 5.53c | 7/8 | −$275.00 | $7,487 | **$2,543.63–$2,622.63** |
| q200 h2 + 低带 s80 | 1,593 | 45,243 | **+$2,515.22** | 5.56c | 7/8 | −$224.07 | $7,384 | **$2,448.07–$2,527.07** |

s100 仍比目标上界 $1,812.71 高 **$730.92**（保守下界），只丢 7 笔 /
$458.26。s80 的尾部好 $50.93，但绝对额低 $95.56；两者都过目标上界。
共享暴露 6,500 时 s100 仍有 **+$2,289.70 / 严格 $2,222.55–$2,301.55**，
说明不是靠超过 $7.5K 才成立。

目标 8 窗 strict 也用新 cache 刷新：10-24 补抓后目标为 **2,619 条件 /
312,068 股 / +$1,571.83 / 0.50c / 19 未决 / 严格
$1,423.23–$1,812.71**。旧的 33 未决 / $1,857.47 作废；刷新后我方优势
更大，但目标上界仍是“每个事件恰一个 YES”的硬边界，不是 mark。

事件 cap 扫描（共享暴露 $7,500）：300 为 +$2,181.02 / 最差 −$346.46，
400 为 +$2,478.51 / 最差 −$281.46，500 为 +$2,610.78 / 最差 −$275.00。
**降低事件 cap 反而放大尾部**（删掉了本可抵消损失的补腿），保留 500。

q200 h2 加 depth100 的诊断：单独 **920 fills / 23,591 股 / +$1,165.45 /
4.94c / 7-of-8 / 最差 −$89.31**；与 s100 组合 **+$2,499.05 / 5.55c /
7-of-8 / 最差 −$220.26 / 严格 $2,431.90–$2,510.90**；与 s80 组合
**+$2,386.74 / 5.54c / 7-of-8 / 最差 −$169.33 / 严格
$2,319.59–$2,398.59**。d100+s80 是当前最低尾部诊断，但没有对应前向臂，
不晋级、不新增臂；若 s100 前向尾部失控，再考虑预注册。
10-13 全结算 OOS 里，d100+s80 为 **+$218.48 / 12.90c / 51 fills**，
d100+s100 为 **+$266.78 / 13.52c / 54 fills**；s100 的 OOS 仍更好，
所以 d100+s80 只保留为尾部备选，不改主候选。

低带 s100 把 depth 从 100 收紧到 50 的诊断：**574 fills / 18,865 股 /
+$1,111.74 / 5.89c / 7-of-8 / 最差 −$227.10**，明显低于 depth100 的
+$1,413.77 / 6.43c；10-19、10-20 两个窗口被删掉了有效成交。**拒绝
depth50，保留 live 的 depth100。**

q200 h2 把 min-leg 从 0.80 抬到 0.85 的诊断：**838 fills / 21,243 股 /
+$1,050.45 / 4.95c / 7-of-8 / 最差 −$112.74**，低于完整 0.80–0.95 的
+$1,294.68 / 5.03c。进一步拆细后，NO-only 条件在 0.80–0.81 为
−12.33c、0.81–0.82 +19.00c、0.82–0.83 +17.56c、0.83–0.84 +17.00c、
0.84–0.85 −14.48c；每段只有 9–38 笔，非单调，明显是样本噪声。
**不做低带子区间过滤，保留完整 q200 h2 0.80–0.95。**
即使把 min-leg085 的 q200 与低带 s100 组合，也只有 **+$2,434.25 /
5.67c / 7-of-8 / 最差 −$337.59 / 严格 $2,367.10–$2,446.10**：单位
edge 略高，但绝对额更低、尾部更差，仍不晋级。

低带 s100 把 max-leg 从 0.85 放宽到 0.90（0.80–0.90）也失败：
**1,112 fills / 36,940 股 / +$976.48 / 2.64c / 5-of-8 / 最差
−$510.65**，远差于 0.80–0.85 的 +$1,413.77 / 6.43c / 7-of-8 /
最差 −$224.85。0.85–0.90 的少量高 edge 不能外推到整段；**保留
0.80–0.85 窄带，不做 0.80–0.90 扩容。**

城市排除也做了严格事后诊断：八窗剔除 Madrid 把 s100 组合从 +$2,610.78
提高到 +$2,890.82，但 10-13 OOS 完全没有 Madrid 成交，无法验证；剔除
NYC 还会让 OOS 少 $2.94，剔除 worst5 会让 OOS 少 $76.60。**不做城市排除，
避免用八窗损失名单过拟合。**

10-22 cohort 已 100% 结算，10-23 为 97.8%，10-24 为 33.5%。live 口径
q200 h2 10-22 为 **76 fills / 1,607 股 / +$136.21 / 8.47c / 94.2%
覆盖 / 未决 $76.40 / 严格 $59.81–$171.81**；低带 s100 10-22 刷新后
仍有 **$965.01 未决**，组合已实现 +$67.42、严格
**−$973.98–+$314.87**，**不可判**。等 10-24
cohort 覆盖 ≥95% 后重跑。

03:08 前向状态只作运行检查，不作 gate：q200 base 约 1,282 股/14h、
d100 约 1,131 股/14h；低带 no-hedge 38.6 股/2.2h、h2 23.3 股/1.9h；
s30/s100 在 02:01 的唯一低带成交之后才启动，当前 0 fill，不能与 size20
直接比较。q200 h2/h3 仍 quotes 0，符合 3–12h 窗口尚未进入报价时段。

低带 s100 历史八窗按 CST 小时拆开，夜间本来就很淡：02:00 约
**25 股/天**、06:00 约 **216 股/天**、16:00 约 **277 股/天**。前向
s100 在 02:01 之后 0 fill 完全在正常夜间波动内，不能用这 40 分钟判
容量失败；真正的容量裁决仍是 120h gate（含五个完整日周期）。

**决策：** s100 仍是共享 $7,500 下的主候选，s80 是低尾部备选，
d100+s80 只作诊断；不新增前向臂。仍 **NO-GO**，等 08:00 后 h2/h3 首个
非零报价、各自 120h/30d gate，以及 10-24 结算。

证据：`combined_q200h2ym0vol25_low_h2_s100_ev500_cap7500_q1_8w_2026-10-25.json`、
`combined_q200h2ym0vol25_low_h2_s80_cap7500_q1_8w_2026-10-25.json`、
`combined_q200h2d100ym0vol25_low_h2_s100_ev500_cap7500_q1_8w_2026-10-25.json`、
`combined_q200h2d100ym0vol25_low_h2_s80_ev500_cap7500_q1_8w_2026-10-25.json`、
`combined_q200h2ym0vol25_low_h2_s100_oos_10-22_2026-10-25.json`。

## 421. 共享库存前向引擎启动：q200 h2 + 低带 s100（2026-10-25 03:49）

此前 §420 的共享 $7,500 结果只是把两份独立 fill log 事后过滤，并没有真正
同时报价。现在新增 `scripts/combined_shadow.py`：每个 cycle 分别用 q200 h2
和低带 s100 的 CFG 生成报价，合并同 `(cond, leg, price)` 的价位，先保留
两 sleeve 的 base 行、再放 ladder extras；所有行共用同一 positions、
$7,500 总库存成本和 $500 city-date 事件 cap。组合条件上限设为 **300**
（不是两个 250 臂简单相加），每 40 cycle 做一次真实 resolution fetch。

`shadow.process_prints` 增加了可选的 sleeve 归属：合并价位写入
`sleeve_sizes` / `sleeve_remaining`，fill 及事件记录
`sleeves` / `sleeve_alloc`。这不改变单 sleeve 臂的成交价、size 或
cap 逻辑；旧臂没有这些字段时仍走原路径。`scripts/test_combined_shadow.py`
锁定同价合并、共享预算、base/extras 顺序、300 条件 cap、共享事件 cap、
共享暴露 cap 和 fill 归属；相关回归 **53 passed**。

隔离 smoke 于 03:42–03:44 跑真实 tape，前两 cycle 因新 state 尚未收到
book 而 `quotes 0`，收到 book 后为 **23 quotes / $1,893 notional**；
无重复 `(cond, leg, price)`，`ledger_audit` OK，未触碰任何现有前向进程。
正式臂 `shadow_combined_q200h2_low_s100_8095` 于 **03:48:19 CST** 由
watchdog PID **64279** 启动（shadow PID **64357**），首个非零报价
**03:49:27 CST（2026-10-24T19:49:27Z，12 quotes）**；120h/30d 门分别为
**2026-10-30 03:49:27 / 2026-11-24 03:49:27 CST**。预注册：
`data/research/end_horizon/prereg_combined_q200h2_low_s100_2026-10-25.json`。

**这不是最终结论。** 历史八窗共享 cap 回放仍为 **1,601 fills /
47,172 股 / +$2,610.78 / 5.53c / 7-of-8 / 最差 −$275.00 /
strict $2,543.63–$2,622.63**，目标 strict 上界 $1,812.71；但 s100 是在
这八窗上选出的，目标长期 clean NO edge 约 7.63c，仍高于本组合 5.53c。
必须等合并引擎自己的 120h/30d 真实结算；未决仓位不得用 mark 或近 0/1
补齐。仍 **NO-GO**，不上实盘。

证据：`scripts/combined_shadow.py`、`scripts/test_combined_shadow.py`、
`scripts/shadow.py`、`scripts/watchdog.py`、
`data/shadow_combined_q200h2_low_s100_8095/`、
`data/research/end_horizon/prereg_combined_q200h2_low_s100_2026-10-25.json`、
`data/research/end_horizon/combined_q200h2ym0vol25_low_h2_s100_ev500_cap7500_q1_8w_2026-10-25.json`。

## 422. 仓位与补腿扫描：主线不变，q50/100、low150、h1、hedge gate 全部不晋级（2026-10-25 04:xx）

合并前向臂启动后，继续回答“能否在目标长期单位 edge 之上再提高”——不是继续
堆过滤器，而是拆开已有 fill log 看资本配置。八窗、共享 $7,500 / 事件 $500：

| 变体 | fills | 股数 | realized | edge | 正窗 | 最差窗 | 严格区间 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **主：q200 s200 + low s100** | **1,601** | **47,172** | **+$2,610.78** | **5.53c** | **7/8** | **−$275.00** | **$2,543.63–$2,622.63** |
| q200 s50 + low s100 | 1,658 | 42,709 | +$2,379.00 | 5.57c | 7/8 | −$237.53 | $2,311.85–$2,390.85 |
| q200 s100 + low s100 | 1,628 | 46,049 | +$2,595.47 | 5.64c | 7/8 | −$280.21 | $2,528.32–$2,607.32 |
| q200 s200 + low s150 | 1,594 | 49,326 | +$2,697.43 | 5.47c | 6/8 | −$331.91 | $2,630.28–$2,709.28 |
| low h1 s100 + q s200 | 1,958 | 52,037 | +$2,059.53 | 3.96c | 6/8 | −$283.49 | $1,992.38–$2,071.38 |
| q max85 hedge + low s100 | 1,572 | 46,663 | +$2,609.05 | 5.59c | 7/8 | −$275.00 | $2,541.90–$2,620.90 |
| q max90 hedge + low s100 | 1,571 | 46,680 | +$2,608.07 | 5.59c | 7/8 | −$275.00 | $2,540.92–$2,619.92 |
| q h3 + low s100（诊断） | 1,013 | 32,438 | +$1,889.81 | 5.83c | 7/8 | −$189.48 | $1,822.66–$1,901.66 |

- **q50** 把最差窗收窄到 −$237，但绝对额少 $232，edge 只高 0.04c；**q100** 的
  edge 高 0.11c 但绝对额少 $15、尾部更差；q200 仍是绝对额和尾部折中最好的。
- **low s150** 多 $86.65 绝对额，但 edge 低 0.06c、正窗少一个、最差窗扩大到
  −$331.91；不晋级。low h1 的更多配对被共享 cap 大量丢弃，组合 edge 跌到 3.96c。
- 目标长期 clean NO 0.80–0.90 的 **7.63c** 是单腿持有到结算口径，不能直接与
  全组合 5.53c 比。按同一 fill log 拆开，我方 clean NO 0.80–0.85 只有 4.75c，
  但 paired 0.80–0.85 为 11.28c；q200 0.90–0.95 的 paired 只有 2.95c。
  这说明“高带配对”是拖累，不是低带；但只给低带补腿（h1/max85/max90）没有
  产生足够的额外配对数，反而增加 cap 丢弃，故不改主线。
- low 0.85–0.90 单独 smoke：10-14 **−$224.44 / −15.94c**，10-19
  **−$33.45 / −1.61c**；两个窗口都为负，直接否决，不跑八窗。
- 代码新增 `hedge_yes_max_no`（默认 None，现有臂完全不变）和回归测试；相关
  测试 **75 passed**。没有新增前向臂，也没有修改已启动的 q200/d100/h2/h3/
  low/s100/combined 参数。

**决策：** 主候选仍为 q200 h2 s200 + low h2 s100；其余变体全部保留为诊断。
当前唯一能改变结论的是 combined/h2/h3/low 各自的 120h/30d 真实结算，而不是
继续在这八窗上扫邻近参数。

证据：`size_hedge_sweep_2026-10-25.json`、
`q200_h2_ym0_vol25_s50_q1_8w_2026-10-25/`、
`q200_h2_ym0_vol25_s100_q1_8w_2026-10-25/`、
`q20_low24_48_8085_h1_s100_q1_8w_2026-10-25/`、
`q20_low24_48_8085_h2_s150_q1_8w_2026-10-25/`、
`q200_h2_ym0_vol25_hedgemax85_q1_8w_2026-10-25/`、
`q200_h2_ym0_vol25_hedgemax90_q1_8w_2026-10-25/`、
`low_8085_h2_8590_s100_smoke_2026-10-25/`。

## 423. 合并臂心跳补盯市字段：修复 gate 工程问题，官方起点不变（2026-10-25 04:34）

合并臂启动后，`carry_gate.py` 在心跳中找不到 `eq_mkt`，会把盯市权益当成
0，从而把一条本应只显示 `WAIT` 的年轻样本直接判成 `FAIL`。这是报告链路
缺字段，不是成交、库存或策略结果异常。

`combined_shadow.py` 现于每个 heartbeat 额外写入 `eq_mkt`、`eq_wx` 和
`inv_sz`；`eq_mkt` 用书中间价、`eq_wx` 用天气 `p_yes` 标记未平仓库存，
两者都只用于报告，绝不进入 fill、merge 或真实 0/1 结算。启动日志同时打印
`max_exposure` / `max_event`，便于 gate 独立读取风险上限。
`test_mark_equity_marks_both_book_and_weather` 锁定 book/weather 两种盯市；
`test_combined_shadow.py` **10 passed**，相关脚本 `py_compile` 全通过。

为加载修复，合并臂从 PID **64357** 单次切换到 **82494**（04:32:37 停，
04:34:01 起，进程间约 84 秒，低于 90 秒缺口门）。04:34:02 首个新心跳为
cycle 90 / 2 fills / 167.1 股 / 库存成本 $141.37 / `eq_mkt 2.34` /
`eq_wx 6.17`。复跑 `ledger_audit` 为 **real mismatches 0 / stale 0 /
dup fill groups 0 / OK**；`forward_gap_report --since
2026-10-24T19:49:27Z` 为 **0 gaps / max 68s / 0.00%**。**官方首个非零报价
和 120h/30d 起点仍是 2026-10-24T19:49:27Z**，没有重置窗口。

04:35 的 `carry_gate` 显示 age 0.8h / fills 2 / buy $141 / realized $0 /
`eq_mkt 2.34`，结论为 **WAIT**；这符合样本不足的预期。当前仍是 **NO-GO**，
等待合并臂 120h 与 30 天真实结算，不以本次修复或盯市权益替代裁决。

证据：`scripts/combined_shadow.py`、`scripts/test_combined_shadow.py`、
`scripts/carry_gate.py`、`data/shadow_combined_q200h2_low_s100_8095/`。

## 424. 低带 min-edge 3c + size150：新组合八窗 +$2,709 / 7.48c / 最差 −$21，进入独立前向（2026-10-25 04:54）

> **05:30 真共享回放更正：** 本节与 §426 的组合数字是“两套独立成交事后合并”
> 的 post-hoc 口径。`combined_historical_replay.py` 用同一账本重新报价后，
> full-q m3 s150 为 **+$2,534.80 / 7.23c / 7-of-8 / 最差 −$46.00**，
> q8090 为 **+$2,112.95 / 8.74c / 7-of-8 / 最差 −$63.61**；以 §427
> 真共享数字为准，post-hoc 表只保留作对照。

§422 的仓位扫描只改了 q 侧 size 和补腿上限，没有改变低带 **initiation
edge**。本轮做单变量结构实验：保持 q200 h2 完全不变，只把低带 24–48h
NO 0.80–0.85 的 `min-edge` 从 2c 提到 3c，并测 size100/150/200。3c 不是
八窗新扫出来的阈值，而是已在 q h3 使用过的预注册门槛；这里只把它应用到
低带，并只测三个容量点。

八窗（10-14..10-21，严格 0/1 结算，事件 cap $500，共享暴露 $7,500）：

| low size | low fills | low 股数 | low realized | low edge | 正窗 | low 最差窗 | 共享 capped realized | 组合 edge | 组合最差窗 | maxinv | 严格区间 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 224 | 9,013 | +$1,197.39 | 13.29c | 8/8 | +$25.10 | +$2,465.87 | 7.14c | −$19.47 | $5,611 | $2,398.72–$2,477.72 |
| **150** | **235** | **10,947** | **+$1,471.88** | **13.45c** | **8/8** | **+$45.05** | **+$2,709.49** | **7.48c** | **−$21.09** | **$5,929** | **$2,642.34–$2,721.34** |
| 200 | 237 | 11,473 | +$1,515.03 | 13.20c | 8/8 | +$31.62 | +$2,751.53 | 7.49c | −$59.13 | $6,061 | $2,684.38–$2,763.38 |

和旧主候选（q200 h2 + low h2 s100）比较：

- 旧：1,601 fills / 47,172 股 / +$2,610.78 / 5.53c / 最差 −$275.00 /
  maxinv $7,487 / strict $2,543.63–$2,622.63。
- **新 s150：1,187 fills / 36,222 股 / +$2,709.49 / 7.48c / 最差 −$21.09 /
  maxinv $5,929 / strict $2,642.34–$2,721.34。**
- 绝对额多 **$98.70**，单位 edge 高 **1.95c**，最差窗收窄 **$253.91**，
  库存低 **$1,558**；但 fills/股数少，且低带收益从 2c 版本的 6.43c 提升到
  13.45c 是通过过滤薄双边盘换来的，不是同量成交的价差改善。

目标八窗 strict 上界 **$1,812.71**；新组合保守下界 **$2,642.34**，高
**$829.63**，点估计高 **$896.78**。但目标长期 clean NO 的 settlement edge
约 **7.63c**，新组合为 **7.48c**，仍低约 0.15c；因此只能说历史八窗绝对额
和风险结构更好，不能宣称单位 edge 已最终超越。s200 只比 s150 多 $42，
最差窗从 −$21 恶化到 −$59，**否决 s200，不再扫邻近 size**。

10-13 全结算 OOS：低带 s150 **21 fills / +$137.47 / 10.89c**；与 q200 h2
组合 **33 fills / +$151.97 / 10.48c / 100% 结算**，但 top5 事件占
**95.42%**、15 个事件仅 12 正，样本小且集中，只能作方向支持。10-22/23
仍有大量未决，不能用于改参。

**前向：** 新臂 `shadow_combined_q200h2_low_m3_s150_8095` 于
**2026-10-25 04:53:30 CST** 由 watchdog PID **90553** 启动（shadow PID
**90610**）。首个非零报价 **04:54:39 CST /
2026-10-24T20:54:39Z（8 quotes）**；首轮只有 low sleeve，q200 因尚未进入
3–12h 窗口而不报价，属于正常。账本 `ledger_audit` 为 **0 real mismatch /
0 dup / OK**。120h 门 **2026-10-30 04:54:39 CST**，30 天门
**2026-11-24 04:54:39 CST**。预注册：
`prereg_combined_q200h2_low_m3_s150_2026-10-25.json`。

**决策：** s150 升为新主候选；旧 combined s100 保留为绝对额/交易量对照，
q200/d100/h2/h3/low 参数全部不变。仍 **NO-GO**，等新臂 120h/30d 真实结算，
以及 10-22/23 cohort 覆盖达标。低于 120h 或覆盖不足时，不得用盯市或近 0/1
补齐。

证据：`low_m3_sweep_2026-10-25.json`、
`low_h3_s150_8w_2026-10-25/`、`low_h3_s150_oos_10-13_2026-10-25/`、
`low_h3_smoke_2026-10-25/`、`low_h3_s200_8w_2026-10-25/`。

## 425. 扩到 0.80–0.90、lowest 与目标 YES veto 全部关闭（2026-10-25 05:0x）

围绕新主候选做了三个边界实验，全部没有晋级：

1. **低带扩到 0.80–0.90**：在同样的 24–48h、size150、`min-edge=0.03` 下，
   低带独立为 **490 fills / 21,699 股 / +$1,617.21 / 7.45c / 7-of-8
   / 最差 −$94**，但共享 q200 后只有 **+$2,489.41 / 5.59c / 8-of-8
   / 最差 +$25.97 / maxinv $7,499 / 43 个 fill 被共享 cap 丢弃$2,517**。
   它把正窗从 7/8 提升到 8/8、尾部更好，但绝对额比 0.80–0.85 的 s150
   少 $220、edge 低 1.89c、库存打满；因此不晋级。目标长期 0.85–0.90
   的高 edge 仍不能直接迁移到我们的 maker fill。
2. **lowest-temperature 新低带**：10-14、10-20 两个窗口用同一
   `0.80–0.85 / 24–48h / size150 / min-edge 3c` 回放均为 **0 fills**；
   盘口书有 29,888 / 68,170 行、1,977 个 lowest 条件，但不是没有可结算
   成交，而是没有满足边带/价差/深度/时距的报价。**只保留 watchlist，
   不做前向臂。**
3. **目标 YES coactivity 作为 veto**：严格因果地只使用目标在我们第一笔
   NO 成交前 12h 已买入的 YES 条件。
   - 全 YES 0.05–0.70：q200 样本内 target-before **4.39c / 14,439 股**，
     no-target **9.84c / 13,397 股**；10-21 OOS target-before
     **−30.13c / 1,303 股**、no-target **+8.14c / 1,819 股**，看似是强
     veto；但逐日只有 5/7 天方向一致，剔除 10-14 后均值仅 **−2.34c**，
     2/6 天为正。
   - 限定目标强项 YES 0.20–0.50：q200 样本内 target-before 反而
     **+12.17c**，no-target +6.43c；10-21 OOS 又变成 **−61.65c** 对
     +2.70c，方向完全翻转。10-13 q200 只有 1 个 target-before 条件。
   - 低带 s150 上，全 YES target-before **16.39c**，no-target 11.81c
     （与 q200 相反）；10-13 OOS 只有 6 个 target-before 条件、1 个
     no-target 条件，无法判定。

**结论：** 0.80–0.90 扩带、lowest 近端低带、目标 YES veto 全部不进入
前向或实盘。目标 YES 的信息只有在极小样本/特定日期才像“避雷器”，
不能当作稳定过滤器；继续沿用新主候选 `q200 h2 + low m3 s150`。
新增的 `target_coactivity_filter.py --target-side yes` 只作为研究工具，
默认仍是 NO，不改变任何前向配置。仍 **NO-GO**。

证据：`low_m3_8090_s150_8w_2026-10-25/`、
`lowest_m3_s150_smoke_2026-10-25/`、
`target_yes_veto_2026-10-25/yes_veto_q200.json`、
`target_yes_veto_2026-10-25/yes_veto_low_m3_s150_oos.json`、
`target_yes_veto_2026-10-25/yes2050_veto_q200_8w_oos1021.json`。

## 426. q 高带截断：8.93c / 严格 $2,008，首次同时越过目标单位 edge 与绝对上界；进入独立前向（2026-10-25 05:08）

> **05:30 真共享回放更正：** 下表 q8090 的 +$2,074.94 / 8.93c / 最差 −$57.89
> 是事后拼接口径；真共享重报价为 **+$2,112.95 / 8.74c / 最差 −$63.61 /
> strict $2,045.80–$2,180.10**，仍然同时越过目标。详见 §427。

§424 的新主候选仍保留 q200 的 0.90–0.95 高带。该高带历史 paired edge 只有
2.95c，却占 q 的大部分股数，是单位 edge 的主要拖累。本轮只做单变量
`max-leg-price 0.95 -> 0.90`，低带 m3 s150 完全不变。

| 口径 | fills | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | 严格区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| q200 full 0.80–0.95 | 962 | 25,743 | +$1,294.68 | 5.03c | 6/8 | −$90.75 | $3,726 | — |
| **q200 0.80–0.90** | **383** | **12,477** | **+$627.26** | **5.03c** | — | — | **$2,110** | — |
| full-q + low m3 s150 | 1,187 | 36,222 | +$2,709.49 | 7.48c | 7/8 | −$21.09 | $5,929 | $2,642.34–$2,721.34 |
| **q8090 + low m3 s150** | **617** | **23,224** | **+$2,074.94** | **8.93c** | **7/8** | **−$57.89** | **$4,315** | **$2,007.79–$2,086.79** |

- q 自身 edge 没有变化；截断主要是减少低 edge 的高带股数，使组合从
  7.48c 升到 **8.93c**，同时腾出库存。代价是绝对额少 **$634.54**。
- 目标长期 clean NO 先验 **7.63c**、八窗 strict 上界 **$1,812.71**；
  q8090 组合高 **1.30c / $195.08（保守下界）**，是首个在两项上同时
  越过的历史组合。口径仍有差异（目标是长期 clean NO、八窗是本地
  组合回放），所以只能写成“历史候选越过”，不能写成最终胜利。
- 10-13 全结算 OOS：组合 **26 fills / +$140.33 / 10.89c / 100% 覆盖**，
  但 top1 40.60% / top5 **98.72%**，只有 11 个事件；q 只有 5 fills。
  方向为正，集中度太高，不能据此定论。
- low m4（min-edge 4c）在 10-14/15/16/17 四窗都是 **0 fills**：3c 已是
  低带可成交边界，阈值分支关闭，不再扫 3.5c。
- q size 300 容量点失败：q 0.80–0.90 size300 为 **389 fills / 13,220 股 /
  +$561.05 / 4.24c / 3 个负窗**；与 low m3 s150 组合后 **+$2,008.83 /
  8.38c / 7-of-8 / 最差 −$117.89 / maxinv $4,518 / strict
  $1,941.68–$2,020.68**。比 q200 少 $66、edge 低 0.55c、最差窗恶化 $60；
  **q200 是容量最优点，不再扫 q size。**

**前向：** 新臂 `shadow_combined_q200_8090_low_m3_s150_8095` 于
**2026-10-25 05:06:28 CST** 由 watchdog PID **95578** 启动（shadow PID
**95718**）；首个非零报价 **05:08:38 CST /
2026-10-24T21:08:38Z（4 quotes，首轮 low sleeve；q 尚未进入 3–12h）**。
`ledger_audit` 为 **0 real mismatch / 0 dup / OK**。120h 门
**2026-10-30 05:08:38 CST**，30 天门 **2026-11-24 05:08:38 CST**。
预注册：`prereg_combined_q200_8090_low_m3_s150_2026-10-25.json`。

逐日稳定性：8 个 capped 日窗 7 正 1 负，最差 **−$57.89**；留一窗日均
$220.05–$308.15，8 日 i.i.d. bootstrap p05 **+$1,243.80**、中位
**+$2,111.24**。这不是前向保证，但说明点估计不是单日驱动。

**决策：** q8090 m3 s150 是单位 edge 前向 A/B；full-q m3 s150 仍是绝对额
候选。两条都保留、都不得中途改参，等各自 120h/30d 真实结算。当前仍
**NO-GO**，不上真钱。

证据：`q200_8090_low_m3_summary_2026-10-25.json`、
`q300_8090_low_m3_summary_2026-10-25.json`、
`q200_h2_ym0_vol25_8090_8w_2026-10-25/`、
`q200_h2_ym0_vol25_8090_oos_10-13_2026-10-25/`、
`low_m4_zero_fills_2026-10-25.json`。

## 427. 真共享库存历史回放：旧组合 5.35c → full-q m3 7.23c → q8090 8.74c（2026-10-25 05:3x）

此前 `combined_sleeve_replay.py` 只是把两套独立成交日志事后合并，不能证明
共享库存下重新报价的结果。新增 `scripts/combined_historical_replay.py`：
调用与实盘同一条 `combined_shadow.quote_combined`，每个 30s cycle 同时生成
q 与 low 报价，共用 positions、$7,500 暴露、$500 事件 cap、300 条件上限；
成交仍用 queue1+sticky 的 print/FIFO 模型，`pair_cap=0.98` 与 live 组合的
fill 检查一致。它是正确的共享库存历史回放，但仍不是真实成交。

八窗（10-14..10-21，严格 0/1 结算）：

| 配置 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent | 严格区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 旧：q full + low h2 s100 | 1,522 | $35,693 | 44,005 | +$2,352.06 | 5.35c | 6/8 | −$306.26 | $5,441 | $499.30 | $2,284.91–$2,419.21 |
| **full-q m3 s150** | **1,170** | **$28,674** | **35,067** | **+$2,534.80** | **7.23c** | **7/8** | **−$46.00** | **$4,834** | **$499.11** | **$2,467.65–$2,601.95** |
| **q8090 m3 s150** | **633** | **$19,815** | **24,178** | **+$2,112.95** | **8.74c** | **7/8** | **−$63.61** | **$3,590** | **$499.11** | **$2,045.80–$2,180.10** |

- 同口径下 full-q m3 s150 对旧组合：**+$182.74 绝对额、+1.88c edge、
  正窗 7/8 对 6/8、最差 −$46 对 −$306、maxinv 低 $607**；这是真正的
  “绝对额 + 风险结构”双改善。
- q8090 m3 s150 对目标长期 clean NO **7.63c** 高 **1.11c**；strict
  下界 **$2,045.80** 比目标八窗 upper **$1,812.71** 高 **$233.09**，
  点估计高 **$300.24**。但它的绝对额低于 full-q，且 maxinv 更低，定位是
  **单位 edge 候选**，不是绝对额候选。
- full-q m3 s150 的单位 edge 仍低于目标 **0.40c**，但 strict 下界高
  **$654.94**；两个候选分别覆盖“绝对额”和“单位 edge”两种目标。
- 事后拼接的误差已量化：旧组合 post-hoc `+$2,610.78 / 5.53c` → true
  `+$2,352.06 / 5.35c`；full-q m3 `+$2,709.49 / 7.48c` → true
  `+$2,534.80 / 7.23c`；q8090 `+$2,074.94 / 8.93c` → true
  `+$2,112.95 / 8.74c`。因此 **不再用 post-hoc 数字下结论**。

10-13 真共享 OOS：旧组合 **50 fills / +$209.13 / 12.49c**；full-q m3
**32 fills / +$151.08 / 10.49c**；q8090 **26 fills / +$140.33 / 10.89c**。
三者都为正，但样本小且集中；旧组合 OOS 更高，不能据此把 q8090 判为绝对
收益冠军。

**决策：** full-q m3 s150 是绝对额候选，q8090 m3 s150 是单位 edge 候选，
旧组合保留为对照。三者都已在前向运行，参数不得中途改；等各自 120h/30d
真实结算后再决定谁进入最小实盘 probe。当前仍 **NO-GO**。

证据：`combined_true_replay_summary_2026-10-25.json`、
`combined_true_replay_old_q200h2_low_s100_2026-10-25/`、
`combined_true_replay_fullq_m3_s150_2026-10-25/`、
`combined_true_replay_2026-10-25/`、
`scripts/combined_historical_replay.py`、`scripts/pair_shadow_replay.py`。

## 428. 天气 gate 口径复核：两档候选八窗逐笔不变，10-13 OOS 略好（2026-10-25 05:4x）

§427 的真共享回放显式关闭了 live 的 `weather p_yes` gate，存在高估风险。
`combined_historical_replay.py` 新增可选的 `--gate`：用历史
`pyes_ledger` 重建每个 30s cycle 可用的 p_yes，并让
`combined_shadow.quote_combined` 走与 live 相同的 gate；默认仍关闭，
旧结果保持可复现。新增回归测试确认 `quote_fn` 在 gate 开启时收到历史 p_yes。

八窗（10-14..10-21）逐项对比：

| 候选 | 口径 | fills | 股数 | realized | edge | 正窗 | strict 区间 |
|---|---|---:|---:|---:|---:|---:|---:|
| full-q m3 s150 | ungated | 1,170 | 35,067 | +$2,534.80 | 7.23c | 7/8 | $2,467.65–$2,601.95 |
| full-q m3 s150 | gated | **1,170** | **35,067** | **+$2,534.80** | **7.23c** | **7/8** | **$2,467.65–$2,601.95** |
| q8090 m3 s150 | ungated | 633 | 24,178 | +$2,112.95 | 8.74c | 7/8 | $2,045.80–$2,180.10 |
| q8090 m3 s150 | gated | **633** | **24,178** | **+$2,112.95** | **8.74c** | **7/8** | **$2,045.80–$2,180.10** |

两档候选的八窗成交、股数、P&L、库存、strict 区间全部逐笔一致。gate 只删掉了
少量没有实际成交的报价（10-14 q8090 约 359 条报价），没有改变任何 fill。
因此 §427 的八窗结论 **不存在 gate 高估**。

10-13 OOS 反而略有改善：

| 候选 | ungated fills / realized / edge | gated fills / realized / edge |
|---|---:|---:|
| 旧组合 | 50 / +$209.13 / 12.49c | **42 / +$210.96 / 13.04c** |
| full-q m3 s150 | 32 / +$151.08 / 10.49c | **31 / +$157.27 / 10.90c** |
| q8090 m3 s150 | 26 / +$140.33 / 10.89c | **24 / +$145.63 / 11.37c** |

OOS 中被 gate 排除的少数 fill 原本是弱/负贡献，故 gated 结果更好。结论：
**后续历史口径统一用 gated；两档前向候选的历史基准不需要下调。**

证据：`data/research/end_horizon/combined_true_replay_gated_2026-10-25/`
下 19 个窗口 JSON/log；`scripts/combined_historical_replay.py --gate`；
`scripts/test_pair_replay_queue.py`。仍 **NO-GO**，继续等前向真实结算。

## 429. 低带 0.85–0.90 单独测试失败，宽 0.80–0.90 的失败不是 0.85–0.90 被稀释（2026-10-25 05:5x）

此前的 0.80–0.90 宽带失败可能被其中一半拖累，因此把 24–48h 低带单独
限定为 **NO 0.85–0.90**，其余保持 low-m3/s150：stable 关、spread≤4c、
touch depth≤100、hedge-yes、queue1+sticky、event cap $500、gate 开。

| 指标 | 0.85–0.90 s150 |
|---|---:|
| fills / 股数 | 288 / 12,237 |
| 买入 | $10,608 |
| realized | **+$320.17** |
| edge | **2.62c** |
| 正窗 | 6/8 |
| 最差窗 | **−$283.30** |
| maxinv | $2,153 |
| 未决成本 | $91.80 |
| strict 区间 | **+$228.37–$411.97** |

2.62c 远低于目标 7.63c，strict 下界只有 $228；10-14 与 10-20 分别亏
$238.53 / $283.30，尾部明显差于 0.80–0.85 主带。**0.85–0.90 单独也不成立，
低带扩宽分支关闭。** 不再测试 0.86/0.87 等相邻切点，避免对八窗过拟合。

> **参数修正：** 首次 0.85–0.90 跑错，漏了 `--min-edge 0.03
> --pair-cap 0.98`，使用了 pair replay 默认的 1c/0.99。上表与证据目录已
> 用预注册参数重跑；错误产物改名为 `..._WRONG_DEFAULT_MINEDGE_...`，
> 只作审计留档。

证据：`data/research/end_horizon/low_m3_s150_8590_correct_2026-10-25/`
与 `low_m3_s150_8590_summary_2026-10-25.json`。仍 **NO-GO**。

## 430. 候选集中度与日 bootstrap：q8090 top5 占 25.5%，日收益 95% 下界仍为正（2026-10-25 06:0x）

对三只真共享臂做八窗事件集中度和日级 bootstrap（20,000 次）：

| 候选 | realized | edge | 正日 | 最差日 | 事件正/负 | top1 | top5 | top5 后 | 日 P&L 95% 区间 | edge 95% 区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 旧组合 | +$2,352 | 5.35c | 6/8 | −$306 | 271/34 | 5.2% | 21.3% | +$1,852 | +$632–$3,776 | 1.56–7.93c |
| full-q m3 s150 | +$2,535 | 7.23c | 7/8 | −$46 | 253/21 | 4.5% | 20.9% | +$2,005 | +$1,452–$3,528 | 4.39–9.54c |
| q8090 m3 s150 | +$2,113 | 8.74c | 7/8 | −$64 | 169/19 | 5.4% | 25.5% | +$1,575 | +$1,146–$3,008 | 5.18–11.80c |

q8090 的 top5 只占 25.5%，低于目标的 46%，但事件数只有 188；日 bootstrap
下界为正不构成统计证明（只有 8 天）。三只臂共享同一个最差事件
**−$256.17**（Madrid），说明低带仍有一个可识别的事件尾部；暂不据此新增
条件上限，因为此前 q200 的 cap200/300 都同时砍掉绝对额和 edge。

**决策：** 两只候选仍按原参数前向运行；不因集中度或 bootstrap 改臂。
120h/30d 必须继续报告 top1/top5、低/高带构成和事件尾部。证据：
`combined_true_replay_concentration_2026-10-25.json`。仍 **NO-GO**。

## 431. FIFO 队列压力：q8090 单位 edge 始终高于目标，但深队列下容量快速下降（2026-10-25 06:2x）

给真共享回放增加 `--queue-mult`，把每次 join 时记录的 touch 前置深度按
2×/5×/10× 放大，检验真实队列比 tape 更深时是否仍成立。配置、allow-list、
gate、事件 cap 均不变；仅队列深度变化。

| 候选 | 队列 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | strict 区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q8090 | 1× | 633 | $19,815 | 24,178 | +$2,112.95 | 8.74c | 7/8 | −$63.61 | $2,045.80–$2,180.10 |
| q8090 | 2× | 450 | $15,790 | 19,055 | +$1,697.92 | **8.91c** | 7/8 | −$78.15 | $1,635.02–$1,760.82 |
| q8090 | 5× | 253 | $10,390 | 12,465 | +$1,085.24 | **8.71c** | 6/8 | −$42.39 | $1,035.09–$1,135.39 |
| q8090 | 10× | 149 | $7,081 | 8,498 | +$812.74 | **9.56c** | 7/8 | −$55.33 | $783.84–$841.64 |
| full-q | 1× | 1,170 | $28,674 | 35,067 | +$2,534.80 | 7.23c | 7/8 | −$45.99 | $2,467.65–$2,601.95 |
| full-q | 2× | 805 | $22,302 | 26,793 | +$2,040.46 | **7.62c** | 7/8 | −$49.81 | $1,977.56–$2,103.36 |
| full-q | 5× | 397 | $13,540 | 15,954 | +$1,272.27 | **7.97c** | 7/8 | −$10.26 | $1,222.12–$1,322.42 |
| full-q | 10× | 204 | $8,264 | 9,714 | +$830.63 | **8.55c** | 7/8 | −$47.07 | $801.73–$859.53 |

- **单位 edge 对深队列稳健**：q8090 在 1×–10× 均为 8.71–9.56c，始终高于
  目标 7.63c；full-q 从 7.23c 升到 8.55c，2× 起达到/超过目标。深队列带来
  更强的逆向选择，不是“越深越差”。
- **绝对额对深队列不稳健**：q8090 在 2× 的 strict 下界 $1,635 已低于目标
  upper $1,812.71；5×/10× 明显低于目标。full-q 在 2× 仍高于目标，
  5×/10× 低于目标。
- **正窗稳定性**：full-q 在四个队列深度均为 7/8；q8090 在 5× 掉到 6/8。
  因此在深队列压力下，full-q 是更稳的绝对额候选，q8090 是更纯的单位
  edge 候选。
- **120h fills 门槛的含义**：按八窗线性折算，q8090 在 2× 约 281 fills/120h
  （过 200），5× 约 158、10× 约 93（不达）；full-q 在 5× 约 248（过），
  10× 约 128（不达）。这不是降低门槛的理由；若真实前向 fills <200，应
  记录为“深队列/低容量”，按预注册规则继续等 30 天，而不是改阈值。

**决策：** 不修改三只前向臂的参数，也不因 queue stress 新增第四只臂。
120h/30d 必须同时报告实际成交率和本压力表；如果实际 fills 接近 10× 情景，
则不能把前向样本当成足够容量。证据：
`combined_true_replay_qstress_2026-10-25/` 与
`combined_true_replay_queue_stress_summary_2026-10-25.json`。仍 **NO-GO**。

## 432. 06:05 数据/运行审计：10-24 仍缺 318 个真实结算，不是采集失败（2026-10-25 06:0x）

`cohort_coverage.py` 全 universe 复核：

| cohort | due | resolved | coverage | missing |
|---|---:|---:|---:|---:|
| 10-21 | 525 | 525 | **100.0%** | 0 |
| 10-22 | 519 | 519 | **100.0%** | 0 |
| 10-23 | 510 | 499 | **97.8%** | 11 |
| 10-24 | 511 | 193 | **37.8%** | 318 |

随后对 cutoff 10-25T12:00Z 的 highest 全量刷新：851 个待查市场，
**新增 0、失败 0、仍 unresolved 851**。因此 10-24 缺口是 UMA/CLOB 尚未
给出真实 resolution，不是本地抓取 bug；不使用 near-0/1、mark 或假 0/1
补洞，也不在覆盖 <95% 时重跑 10-22/10-23 的正式 OOS。

运行态：三只合并臂账本 audit 全 OK；旧组合约 $173 库存，两只新臂仍
0 fills。q200 h2/h3 继续 `quotes 0`，尚未产生首个非零报价；它们只在
每天 00Z–09Z 的有效窗口内报价，**08:00 CST 后**再检查
`data/forward_h12/first_quotes.json`，不得因 0 quotes 重启。
16 臂 forward gap 汇总仍为 **0 秒**。

证据：`cohort_coverage_2026-10-24T2200Z.json`、
`resolution_refresh_2026-10-24T2200Z.log`。仍 **NO-GO / verified wait**。

## 433. gate 工具 fail-closed：120h 生存门必须显式设置单位 edge 门槛（2026-10-25 06:1x）

06:1x 用正式命令对三只合并臂做空跑，发现 `carry_gate.py` 的
`--min-unit-c` 默认值是 **0.00c**。原 handoff/runbook 中的
`--min-fills 200 --min-buy 2000` 命令没有显式传该参数，因此 120h 生存门
可能让 edge 为 0 的臂 PASS。30 天 verdict 内部固定 4.00c，不受影响；
问题只在 120h。

修正：

- `carry_gate.py` 现在在设置 `--min-fills` 或 `--min-buy` 时强制要求
  `--min-unit-c`；缺省直接退出并提示 120h 应使用 3.83c。
- 只有不带 fills/buy 门槛的诊断调用才允许省略并默认 0。
- `GATE_RUNBOOK.md` 已补三只合并臂的完整 gate 命令与全部判定条件。
- 回归测试新增 `test_survival_gate_requires_explicit_unit_threshold`。

三只合并臂当前空跑均为 `WAIT`（age 1.0–2.3h），账本 audit OK、coverage
100%、当前 realized 0；这不是失败，只是尚未到 120h。到点命令必须使用：

```bash
python3 scripts/carry_gate.py <state-dir> --since <first-quote> \
  --min-age 120 --min-unit-c 3.83 --min-fills 200 --min-buy 2000 \
  --long-term-days 30
```

证据：`scripts/carry_gate.py`、`scripts/test_carry_gate.py`、
`GATE_RUNBOOK.md`。仍 **NO-GO**。

## 434. 参数遗漏纠正：low-only 必须显式传 3c/0.98；低带 0.80–0.85 在 10× 队列仍 8/8 正（2026-10-25 06:4x）

06:3x 对 low-only 做队列压力时发现命令漏了 `--min-edge 0.03
--pair-cap 0.98`。`pair_shadow_replay.py` 默认是 1c/0.99，导致第一版
low-only 压力表与 0.85–0.90 测试都不代表预注册 sleeve：它会多接纳大量薄
pair（0.98–0.99 成本），把 edge 从 13.45c 压到 4.4c。已做的纠正：

- 0.80–0.85 与 0.85–0.90 全部按 **min-edge 3c / pair cap 0.98** 重跑；
- 错误目录改名为 `..._WRONG_DEFAULT_MINEDGE_...` 并加 `INVALID.md`；
- 0.85–0.90 的修正结果为 288 fills / +$320.17 / 2.62c / 6-of-8 /
  最差 −$283.30 / strict $228–$412，**否决结论不变**；
- 预注册 low_m3 s150 的历史 low-only 数字已用同参数复现：**234 fills /
  10,944 股 / +$1,472.33 / 13.45c / 8-of-8 / 最差 +$45.05**，与 prereg
  中的 235 fills 只差 1 笔，口径正确。

修正后的 low-only FIFO 压力（0.80–0.85、24–48h、size150、3c/0.98）：

| 队列 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | strict 区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1× | 234 | $8,962 | 10,944 | +$1,472.33 | **13.45c** | **8/8** | **+$45.05** | $1,405.18–$1,539.48 |
| 2× | 186 | $7,959 | 9,705 | +$1,356.01 | **13.97c** | **8/8** | **+$46.89** | $1,293.11–$1,418.91 |
| 5× | 133 | $6,029 | 7,329 | +$1,144.14 | **15.61c** | **8/8** | **+$33.74** | $1,093.99–$1,194.29 |
| 10× | 91 | $4,660 | 5,665 | +$968.09 | **17.09c** | **8/8** | **+$22.50** | $939.19–$996.99 |

低带才是真正的机械 edge 源：深队列减少成交但提高单位 edge，且 8/8 正窗
不破。组合 q8090 在 5× 掉到 6/8，说明那是 q sleeve 的贡献波动，不是低带
失效。**该结果不改变前向参数**；它解释了为什么 120h 实际 fills 可能低于
1× 历史，也说明不能因 fills <200 就误判低带策略失效。

证据：`low_m3_s150_8595_qstress_correct_2026-10-25/`、
`low_m3_s150_8085_queue_stress_summary_2026-10-25.json`。仍 **NO-GO**。

## 435. 事件级 bootstrap：点估计超过目标，但 95% 下界尚未证明超越（2026-10-25 06:5x）

把 10-14..21 的 fill 按 city-date event 聚合，PNL 取每窗 `event_pnl`，
股数取实际 fill，做 20,000 次事件聚类 bootstrap（不是按温度桶，也不是按
8 个交易日）：

| 配置 | 事件数 | 正/负事件 | edge | edge 95% 区间 | total 95% 区间 | top5 占比 |
|---|---:|---:|---:|---:|---:|---:|
| 旧组合 | 305 | 271/34 | 5.35c | 2.23–8.04c | $953–$3,644 | 21.3% |
| full-q m3 s150 | 274 | 253/21 | 7.24c | **4.06–9.88c** | $1,381–$3,615 | 20.9% |
| q8090 m3 s150 | 188 | 169/19 | 8.77c | **4.12–12.47c** | $931–$3,178 | 25.5% |
| low-only 0.80–0.85 | 82 | 72/10 | 13.55c | **8.96–16.66c** | $823–$2,106 | 34.6% |

- **低带是唯一 edge 下界也高于目标 7.63c 的组件**，但只有 82 个事件、
  top5 占 34.6%，绝对额下界仍低。它证明低带不是单一事件撑起来的，不能
  证明 30 天绝对收益。
- 两只合并候选的**点估计**高于目标，但事件 bootstrap 下界只有
  **4.06c / 4.12c**，低于目标 7.63c；因此当前只能说“历史点估计超过”，
  不能说“统计上稳健超越”。这与 120h/30d 前向 gate 仍未完成一致。
- 保守 haircut：如果低带只实现目标长期 0.80–0.85 的 **6.09c**（而不是本地
  13.55c），低带 P&L 减少 **$810.65**，full-q 降到 **$1,724.16**、q8090
  降到 **$1,302.30**，两者都低于目标 upper $1,812.71。若低带只落到自己的
  bootstrap 下界 **8.96c**，低带减少 **$498.82**，full-q 仍为
  **$2,035.98**（高于目标），q8090 为 **$1,614.13**（低于目标）。
- 这解释了候选定位：full-q 是更稳的绝对额候选；q8090 是高 edge、低容量、
  高不确定性候选；低带是核心机械 edge，但不能单独提供目标级绝对额。

**决策：** 不改前向参数。120h/30d 除 fills/edge 外，必须同时看事件数、
top5、edge 的事件 bootstrap 下界和 haircut 敏感度。证据：
`event_cluster_bootstrap_2026-10-25.json`。仍 **NO-GO**。

## 436. 低带容量上限：s300/cap1000 点估计过目标，但集中度和 120h fills 不合格（2026-10-25 07:0x）

低带的 `$500/event` cap 在 8 窗内多次触顶（最大 $497.10），因此做了三个
单变量容量点；全部使用正确的 **3c/0.98**、size150 主带不变：

| 配置 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxevent | strict 区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| s150 / $500（live） | 234 | $8,962 | 10,944 | +$1,472.33 | 13.45c | 8/8 | +$45.05 | $497 | $1,405–$1,539 |
| s300 / $500 | 227 | $9,801 | 11,964 | +$1,503.51 | 12.57c | 7/8 | **−$56.00** | $498 | $1,436–$1,571 |
| **s300 / $1,000** | **244** | **$11,498** | **14,027** | **+$1,869.30** | **13.33c** | **8/8** | **+$53.89** | **$994** | **$1,802–$1,936** |
| s500 / $1,000 | 235 | $11,480 | 13,996 | +$1,756.71 | 12.55c | 8/8 | +$3.43 | $872 | $1,690–$1,824 |

- s300/cap500 没有增加多少绝对额，反而把最差窗打成 −$56；说明**单纯加
  size 不够，事件 cap 才是约束**。
- s300/cap1000 把点估计提高到 **+$1,869.30**，略高于目标 upper
  $1,812.71；edge 仍有 13.33c，8/8 正窗，最差 +$53.89。但 strict 下界
  **$1,802.15** 仍低于目标 upper **$10.56**；事件 top5 从 s150 的 34.6%
  升到 **44.0%**，event bootstrap 下界 **7.49c**，略低于目标 7.63c。
- 低带单独运行 8 窗只有 234–244 fills；按 120h 线性折算约 **146–152
  fills**，低于预注册 200-fill 门槛。**因此不新增 s300/cap1000 前向臂**，
  也不能为了它降低 gate。它只作为 30 天/资金放大后的容量备份。
- s500/cap1000 虽然 8/8，但 edge 降到 12.55c、最差日只有 +$3.43，
  strict 区间跨过目标；不晋级。

**决策：** 继续 s150/cap500 作为 live low sleeve。若 120h/30d 通过后需要
提高绝对额，再考虑 s300/cap1000，并单独走新预注册；现在不改任何前向臂。
证据：`low_capacity_scan_2026-10-25.json` 与
`low_capacity_2026-10-25/`。仍 **NO-GO**。

## 437. 合并容量 A/B：s300/$1000 提高绝对额，但 bootstrap 下界仍不足，转入独立前向（2026-10-25 07:0x）

§436 的“不新增 s300/cap1000 臂”只针对 **low-only**：低带单独运行在 120h
折算后只有约 146–152 fills，过不了 200-fill 容量门。把同一容量包放到
full-q / q8090 合并臂后，q sleeve 会提供额外 fill 容量，因此另做两个
独立容量 A/B；**不替换 s150/cap500 主候选，不中途改运行中参数，也不降
任何 gate。**

真共享库存、严格 0/1 结算、同八窗（10-14..21）：

| 配置 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent | strict 区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full-q s150/$500 | 1,170 | $28,674 | 35,067 | +$2,534.80 | 7.23c | 7/8 | −$46.00 | $4,834 | $499.11 | $2,467.65–$2,601.95 |
| **full-q s300/$1000** | **1,204** | **$30,502** | **37,289** | **+$2,707.05** | **7.26c** | **8/8** | **+$4.39** | **$5,055** | **$970.20** | **$2,639.90–$2,774.20** |
| q8090 s150/$500 | 633 | $19,815 | 24,178 | +$2,112.95 | 8.74c | 7/8 | −$63.61 | $3,590 | $499.11 | $2,045.80–$2,180.10 |
| **q8090 s300/$1000** | **665** | **$21,782** | **26,582** | **+$2,416.14** | **9.09c** | **7/8** | **−$13.48** | **$3,923** | **$970.20** | **$2,348.99–$2,483.29** |

- 容量提升让 full-q 从 7/8 升到 **8/8**，最差窗从 −$46.00 变为
  **+$4.39**，绝对额增加 **$172.25**；q8090 绝对额增加 **$303.19**，
  最差窗从 −$63.61 收窄到 **−$13.48**，但仍为 7/8。
- 两只容量臂的**点估计**都超过目标严格上界 $1,812.71；full-q 的 edge
  仍比目标长期 clean NO **7.63c** 低 0.37c，q8090 高 1.46c。
- 事件级 20k bootstrap 没有变成显著优势：full-q s300/$1000 为
  **7.28c（4.10–9.95c）**、274 事件、253 正 / 21 负、top5 24.82%；
  q8090 s300/$1000 为 **9.12c（4.72–12.70c）**、188 事件、168 正 /
  20 负、top5 29.47%。两个下界都低于目标 7.63c，因此不能因为点估计或
  strict 下界过目标就判 PASS。
- 10-13 OOS 仍只有小样本：full-q **29 fills / 1,480.21 股 / +$162.40 /
  10.97c**；q8090 **22 fills / 1,318.23 股 / +$150.76 / 11.44c**。
  方向为正，但不足以替代 120h/30d 真实前向。

**动作：** 两只容量臂作为独立前向 A/B 启动，官方起点取首个非零报价
**2026-10-24T23:00:02Z / 2026-10-25 07:00:02 CST**；120h gate 为
**2026-10-30 07:00:02 CST**，30 天 gate 为 **2026-11-24 07:00:02 CST**。
它们是现有三只合并臂之外的第四、第五只，不替换任何旧臂。

07:01 运行态：两臂均为 cycle 10、quotes 17、quote_notional $4,179、
0 fills、0 settled；账本 audit **OK**，18 条前向臂 forward gap **0 秒**。
启动初期 0 fills 正常，不得因空闲重启或改参数。

证据：`combined_capacity_2026-10-25/`、
`combined_capacity_bootstrap_2026-10-25.json`、两份新预注册
`prereg_combined_q200h2_low_s300_c1000_2026-10-25.json` 与
`prereg_combined_q200_8090_low_s300_c1000_2026-10-25.json`。仍 **NO-GO**。

## 438. 时间带扩展：低带只有 24–48h 成立；6–12h/12–24h 都过不了 4c，0–6h 无成交（2026-10-25 07:2x）

目标地址长期活动在 0–12h 的单位 edge 更高，因此检查现有策略未覆盖的时间
带：`0–3h`、`3–6h`、`6–12h`、`12–24h`。全部保持同一低带
**NO 0.80–0.85、size150、min-edge 3c、pair-cap 0.98、spread≤4c、
depth≤100、hedge-yes、queue1+sticky、weather gate 开、严格 0/1 结算**；
不做参数放宽。八窗为 10-14..21，0–3h/3–6h 先做 10-14 单窗 smoke。

| 时间带 | 窗口 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent | 最差事件 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0–3h | 1 | 0 | $0 | 0 | $0 | — | — | — | $0 | $0 | — |
| 3–6h | 1 | 0 | $0 | 0 | $0 | — | — | — | $0 | $0 | — |
| 6–12h | 8 | 175 | $3,320 | 4,169 | +$147.72 | 3.54c | 6/8 | −$139.04 | $889 | $274 | −$156.32 |
| 12–24h | 8 | 200 | $5,111 | 6,412 | +$178.42 | 2.78c | 5/8 | −$83.89 | $1,457 | $497 | −$241.50 |
| **24–48h（现有）** | 8 | 234 | $8,962 | 10,944 | **+$1,472.33** | **13.45c** | **8/8** | **+$45.05** | $1,570 | $497 | — |

- 0–3h 与 3–6h 在 10-14 的 5,954 个 highest 条件上都是 **0 fills**，没有
  可执行容量；不再为近端时段放宽 spread/depth。
- 6–12h 的 3.54c、12–24h 的 2.78c 都低于 30 天 4.0c 门；按 120h 线性
  折算也只有约 109/125 fills，低于 200-fill 容量门。6–12h 最差单事件
  Shanghai −$156.32，12–24h 最差单事件 Cape Town −$241.50，尾部也不合格。
- 24–48h 仍是唯一同时具备 edge、正窗和容量的低带时段。**不新增前向臂，
  不把 q200 的 3–12h 段拆成低带；现有参数不变。**

证据：`time_band_scan_2026-10-25.json`、
`low_0_3_8085_smoke_2026-10-25/`、`low_3_6_8085_smoke_2026-10-25/`、
`low_6_12_8085_smoke_2026-10-25/`、`low_12_24_8085_smoke_2026-10-25/`。
仍 **NO-GO**。

## 439. 前向拆带校准：q200 单日亏损集中在 NO≥0.90；q8090 降低单日尾部，但不能据此否定高带（2026-10-25 07:2x）

q200 主臂运行约 21.2h、真实结算覆盖 61.2% 时的拆带结果（不用 mark 补洞）：

| NO 入场带 | fills | 股数 | 买入 | 已结算股数 | 结算 P&L | 结算 edge | 未决成本 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.80–0.85 | 2 | 19.9 | $16 | 14.9 | +$2.83 | +19.00c | $4.15 |
| 0.85–0.90 | 19 | 473.4 | $421 | 248.6 | **+$27.66** | **+11.13c** | $169.72 |
| **0.90–0.95** | **68** | **1,441.5** | **$1,337** | **781.0** | **−$308.88** | **−39.55c** | **$437.89** |
| **0.95** | **6** | **172.9** | **$164** | **105.9** | **−$53.94** | **−50.93c** | **$63.65** |
| YES<0.10 补腿 | 12 | 218.3 | $9 | 1.2 | −$0.05 | −4.35c | $0.00 |

总计 107 fills / 2,326 股 / $1,947.58 买入 / realized **−$323.33**。
两个已结算高带条件分别亏在 Beijing NO@0.94–0.95 和 Moscow NO@0.92–0.94；
`0.85–0.90` 反而为 **+11.13c**。

- 即使所有未决高带股都按赢家结算，`0.90–0.95` 仍为
  **−$308.88 + $40.88 = −$269.56**，`0.95` 仍为 **−$50.59**。
  这不是“未结算赢家压低显示收益”的截断偏差；高带已实现的亏损无法被
  未决仓位翻正。
- 目标长期 clean NO 的严格 0/1 统计中，`0.90–0.95` 有 887 个条件、
  41,357 股、**+6.11c**，亏损条件只有 **14/887（1.58%）**，单条件最差
  **−$71.76**；`0.80–0.90` 亏损率 7.38%、最差 −$153.35。q200 的
  高带亏损方向并不否定目标的长期统计，但我们的 **size200 / premium67**
  把单条件尾部放大，且一天内出现两次高带亏损，说明高带不适合作为
  我们当前资本规模下的**无上限**主收益源；它是单日尾部警示，不是长期
  否决，完整风险见 §441。
- 这与历史 q8090 结果一致：去掉 `0.90–0.95` 后，八窗 edge 从 7.23c
  升到 8.74c，绝对额下降但尾部更轻。q8090 容量臂已在前向运行，q200
  继续保留为对照；**不中途改任何运行中参数，也不因一天样本提前判死 q200。**
- 该结果只覆盖一个 24h 天、61.2% 真实结算，不能替代 120h/30d gate，
  也不能据此把高带判死。它支持 q8090 作为**低尾部 A/B**，同时保留
  q200 全带作为容量对照；最终仍由前向 gate 决定。

证据：`forward_bands_q200_2026-10-25T0712Z.json`、
`forward_q200_gate_2026-10-25T0712Z.txt`、
`target_high_band_loss_2026-10-25.json`；
对照 `forward_bands_d100_2026-10-25T0710Z.json` 与
`forward_bands_h12j_2026-10-25T0710Z.json` 也显示同一高带亏损方向。
仍 **NO-GO**。

## 441. 目标长期 30 天风险：0.90–0.95 不是坏带，q200 单日高带亏损是尾部事件（2026-10-25 07:3x）

用目标地址 6 个月 clean NO 的严格 0/1 结算分布，在**假设我们能达到
3,300 股/天**、$7,500 资本的条件下做 10,000 次 30 天 day-edge
bootstrap。它是 edge 分布压力，不是可执行的现金流模拟；不能把中位数
当作保证收益。

| 价带 | 条件/股数 | 结算 edge | 事件负样本 | 30d 中位利润 | 30d p05 | 30d 负概率 | maxDD 中位 | maxDD p05 | 最差 MDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.80–0.85 | 575 / 28,694 | +5.97c | 64/527 | +$8,346 | +$2,587 | 1.2% | −$1,966 | −$4,082 | −$9,447 |
| **0.85–0.90** | 726 / 36,369 | **+8.85c** | 32/655 | — | — | — | — | — | — |
| **0.90–0.95** | 887 / 41,357 | **+6.11c** | **14/799** | +$6,138 | +$4,379 | **0.0%** | −$279 | −$870 | −$2,512 |
| 0.80–0.90 | 1,301 / 65,063 | +7.58c | 91/1,058 | +$9,176 | +$5,203 | 0.0% | −$941 | −$2,393 | −$6,259 |

- 目标长期数据里，`0.90–0.95` 的负事件率只有 1.8%、p05 仍为 +5.19c，
  30 天 bootstrap p05 仍为 +$4,379；**它不是“有毒带”**。q200 在
  10-24 的两个高带亏损是低频尾部落在同一天的样本，不能据此把整个带
  判死。
- `0.80–0.85` 虽然中位利润更高，但负事件率更高、30 天有 1.2% 概率为负、
  maxDD p05 −$4,082；它更适合作为低带卫星，不适合无限放大。
- 真正需要控制的是**单条件/单事件仓位放大**，而不是简单砍掉高带；但
  历史已否决单条件上限（§282/§304），所以只能在 q8090（低尾部）和
  q200 全带（高容量）之间做前向 A/B，不能事后挑一天改参数。
- 该结果也解释了为什么 §439 不能推出“q8090 已胜出”：q8090 去掉的是
  高带容量，同时也去掉了目标长期仍为正的 `0.90–0.95` 收益。最终必须看
  120h/30d 的真实成交、结算和回撤。

**决策：** q200 全带与 q8090 低尾部继续并行；不因单日高带亏损改参数、
不新增臂。风险门槛仍是 maxDD<25%、覆盖≥95%、真实结算。证据：
`target_risk_8090_our_volume_2026-10-25.json`、
`target_risk_9095_our_volume_2026-10-25.json`、
`target_risk_8085_our_volume_2026-10-25.json`。仍 **NO-GO**。

## 440. 10-22 q sleeve 样本外：q200/q8090 都为正，q8090 edge 更高但容量只有 1/3（2026-10-25 07:3x）

10-14..21 八窗之外，用 **10-22T12Z→10-23T12Z** 做 q sleeve 样本外，并加
`--max-end 2026-10-23T12:00:00Z`，只回放截至 10-23 12Z 到期的市场；
不用 10-24 未结算数据，不用 mark。10-22 cohort 覆盖 **100%**、10-23
cohort **97.8%**；仍各有少量未决成本，所以以下只能称初步 OOS，不是 gate。

| 口径 | 窗口 | fills | 买入 | 股数 | realized | edge | 未决成本 | 覆盖 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| q200 全带 | 10-13 | 31 | $1,233 | 1,442 | +$157.27 | 10.90c | $0 | 100% |
| q8090 | 10-13 | 24 | $1,083 | 1,280 | +$145.63 | 11.37c | $0 | 100% |
| q200 全带 | 10-22 | 76 | $1,318 | 1,607 | +$136.21 | **8.47c** | $76.40 | 93.8% |
| q8090 | 10-22 | 22 | $418 | 519 | +$71.22 | **13.73c** | $75.69 | 81.3% |

- 两天都是正方向；q8090 在 10-13 和 10-22 的单位 edge 都高于 q200，
  与历史八窗 8.74c / 7.23c 和高带拆带结论一致。
- 代价仍很清楚：10-22 的 q8090 只有 q200 的 **29% fills、32% 股数**；
  81.3% 覆盖也不足 95%。因此它支持“优先 q8090”，但不能把 +13.73c
  当作已验证的长期 edge，也不能据此放宽 120h 的 200-fill 门。
- 10-13 与 10-22 来自不同窗口、不同规模，不能简单相加成 2 天连续
  OOS；真正的连续样本仍是正在运行的前向臂。

**决策：** 不改 q200/q8090/低带参数，不新增臂；q8090 容量 A/B 继续作为
下一阶段主候选，q200 保留为高容量对照。仍 **NO-GO**。

证据：`q_oos_10-22_maxend_2026-10-25/` 下 q200/q8090 的 JSON/log；
10-13 数字沿用 FINDINGS §428 的 gated OOS。仍 **NO-GO**。

## 442. q8590 + low s300/$1000：10.45c / 8-of-8 / 严格下界过目标，预注册独立前向（2026-10-25 07:4x）

§441 显示目标长期最强价带是 **0.85–0.90**，而 q200 单日亏损集中在
0.90–0.95。因此只改 q sleeve 的上下沿（`min 0.80→0.85`、
`max 0.95→0.90`），低带保持 0.80–0.85 / 24–48h，做真共享库存回放。
这是从目标长期和 q200 实盘拆带得到的**预先指定假设**，不是对八窗逐项
搜出来的参数。

| 配置 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxevent | strict 区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q8090 + low s300/$1000 | 665 | $21,782 | 26,582 | +$2,416.14 | 9.09c | 7/8 | −$13.48 | $3,923 | $970 | $2,348.99–$2,483.29 |
| full-q + low s300/$1000 | 1,204 | $30,502 | 37,289 | **+$2,707.05** | 7.26c | **8/8** | +$4.39 | $5,055 | $970 | $2,639.90–$2,774.20 |
| **q8590 + low s150/$500** | 509 | $15,918 | 19,276 | +$1,958.48 | 10.16c | **8/8** | +$120.32 | $2,583 | $491 | $1,891.33–$2,025.63 |
| **q8590 + low s300/$1000** | **521** | **$17,181** | **20,811** | **+$2,174.05** | **10.45c** | **8/8** | **+$140.89** | **$3,209** | **$970** | **$2,106.90–$2,241.20** |

- q8590 把最差整窗从 q8090 的 **−$13.48** 提升到 **+$140.89**，同时单位
  edge 从 9.09c 提高到 **10.45c**；代价是绝对额少 **$242.09**、fills 少
  **144**。s300 容量版比 s150 版多 **$215.57**、edge 高 0.29c，且仍 8/8。
- 事件级 20k bootstrap：157 事件、**143 正 / 14 负**，edge **10.49c**，
  95% 区间 **5.94–13.76c**，总 P&L 区间 **$1,125–$3,190**；top1/top5
  为 **7.86% / 23.58%**，最差事件 **−$260.05**。点估计和 strict 下界过
  目标，但事件 bootstrap 下界仍低于 7.63c，不能称统计上已证明。
- 10-13 全结算 OOS：**21 fills / 1,315 股 / +$150.28 / 11.43c /
  100% 覆盖**。10-22 用 `max-end 10-23T12Z` 的 q 主导小样本：
  **10 fills / 102.5 股 / +$10.19 / 9.94c / 100% 覆盖**；低带因 24–48h
  被截断而几乎未参与，不能当完整组合 OOS。
- 该候选的低带仍是已验证的 0.80–0.85 / 24–48h；q 腿不再报 0.80–0.85，
  这部分交给低带，避免同一价带在两个 sleeve 重复放大。它不替代
  full-q/q8090/s150，而是第六只独立合并臂。

**动作：** 已预注册
`prereg_combined_q8590_low_s300_c1000_2026-10-25.json`，并加入 watchdog。
官方起点取**首个非零报价 2026-10-24T23:47:34Z / 2026-10-25
07:47:34 CST**（13 quotes，首轮为低带），不用进程启动时间。120h/30d
分别为 **2026-10-30 07:47:34 / 2026-11-24 07:47:34 CST**，gate 阈值
不变。07:48 cycle 7 仍为 13 quotes、0 fills；08:00 cycle 30 已到
**25 quotes / $4,225 notional**，`intervals` 显示 q 腿只在
**0.85–0.90**（含 0.891–0.893 ladder），low 腿只在 0.80–0.85；账本 audit
OK，21 臂 forward gap **0 秒**。仍 **NO-GO**，等真实前向成交和结算。

证据：`combined_q8590_low_m3_s150_2026-10-25/`、
`combined_q8590_low_s300_c1000_2026-10-25/`、
`q8590_s300_c1000_event_bootstrap_2026-10-25.json`、
`prereg_combined_q8590_low_s300_c1000_2026-10-25.json`。仍 **NO-GO**。

## 443. 10-24 结算刷新：44.4% → 63.2%，仍是 UMA 未结算而不是抓取失败（2026-10-25 08:0x）

08:02 复查 10-24 cohort 覆盖只有 **44.4%（227/511）**；直接刷新
`highest` 到期市场（cutoff 10-24T12Z、8 workers）：

- 302 个待查，**新增 97 个真实 0/1 结算，205 个仍未结算，失败 0**；
- cache 从 7,115 增到 7,212；
- 10-23 保持 **97.8%（499/510）**，10-24 升到 **63.2%（323/511）**。

这确认缺口仍是 UMA 尚未完成，而不是采集端漏抓；**不能把 205 个未决市场
按 mark、近 0/1 或假结算补进 10-22/23/24 OOS**。63.2% < 95%，所以
10-23→24 的正式组合 OOS 仍不解锁；10-22→23 的 max-end q sleeve 检查
已在 §440 单独记录。继续等真实结算，不用未决仓位抬高 edge。证据：
`coverage_refresh_2026-10-25T0002Z.log`、
`resolution_refresh_2026-10-25T0003Z.log`、
`coverage_refresh_2026-10-25T0004Z.log`、
`cohort_coverage_2026-10-25T0004Z.json`。仍 **NO-GO**。

**09:05 CST 再刷新：** 201 个待查中新增 **7 个真实 0/1**、194 个仍未结算、
0 抓取失败；10-24 覆盖从 **63.2% 升到 65.4%（334/511）**，10-23 保持
97.8%。仍远低于 95%，10-23→24 的 q25 正式 OOS 继续锁定；证据
`resolution_refresh_2026-10-25T0105Z.log`、
`cohort_coverage_2026-10-25T0105Z.json`。

## 444. q8590 深队列压力：2×/5× 仍过 200-fill，10× 只剩 140 fills / 14.99c（2026-10-25 08:1x）

对 q8590 + low s300/$1000 做同一八窗 FIFO 深度压力（其他参数完全不变，
每个窗口都走真共享库存和严格 0/1 结算）：

| 队列 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | strict 区间 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1×（基线） | **521** | $17,181 | 20,811 | **+$2,174.05** | 10.45c | **8/8** | +$140.89 | $2,106.90–$2,241.20 |
| 2× | 359 | $14,000 | 16,810 | +$1,923.61 | **11.44c** | **8/8** | +$118.96 | $1,860.71–$1,986.51 |
| 5× | 221 | $9,900 | 11,859 | +$1,584.32 | **13.36c** | **8/8** | +$69.54 | $1,534.17–$1,634.47 |
| 10× | 140 | $7,146 | 8,578 | +$1,285.87 | **14.99c** | **8/8** | +$57.99 | $1,256.97–$1,314.77 |

- 深队列减少成交但**提高单位 edge**，8/8 正窗不破；这是真实“容量换
  edge”的机械关系，不是单日偶然。2× 仍有 **359 fills**、strict 下界
  **$1,860.71** 高于目标 upper $1,812.71；5× 虽仍过 **200 fills**，strict
  下界已降到 $1,534.17；10× 跌到 **140 fills**，同时跌破容量与绝对额目标。
- 因此 2× 是当前仍同时保有容量和目标级绝对额的压力档；5× 只保住
  fill 门，但不再支持目标 upper；如果真实前向接近 10×，必须如实 FAIL，
  不能降低 200-fill gate 或把更深 ladder 当成交。
- 10× 的 strict 下界 **$1,257** 已低于目标 upper $1,812.71；单位 edge
  虽高，但绝对额和容量都不再支持目标级年化。这与之前的 q8090 5×
  6/8、10× 149 fills 的结论方向一致，但 q8590 的单位 edge 更高。

**决策：** 不新增/不改臂；q8590 已在前向运行，继续按 120h 的真实 fills
判断队列深度。证据：
`combined_q8590_low_s300_c1000_qstress_2026-10-25/q2/`、`q5/` 与
`q10/` 的 8 窗 JSON/log。仍 **NO-GO**。

## 445. q25 + low-first：12.31c / 事件下界 8.59c；首个同时越过目标 edge 与绝对额上界的历史候选（2026-10-25 09:0x）

§442 的 q8590 点估计为 10.45c，但事件下界只有 5.94c。拆开成交后发现问题不在
低带，而在共享分配：低带单独 s300/$1000 有 **14,027 股 / +$1,869.30 /
13.33c**，并入 q-first 的 q200 后只剩约 **10,900 股**低带；q 的 0.85–0.90
clean 部分只有 **3.92c**，且未匹配到目标同窗成交的 q 条件是主要亏损源。
因此做两个单变量方向：**低带优先分配**，以及**缩小 q 腿**，不改任何价带、
spread、depth、edge、queue 或结算口径。

八窗真共享库存、严格 0/1（10-14..21，共享 $7,500 / 事件 $1,000）：

| 配置 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | strict 区间 | maxinv | 事件 CI 下界 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q200 / q-first（§442） | 521 | $17,181 | 20,811 | +$2,174.05 | 10.45c | 8/8 | +$140.89 | $2,106.90–$2,241.20 | $3,209 | 5.94c |
| q200 / low-first | 530 | $17,825 | 21,623 | +$2,344.43 | 10.84c | 8/8 | +$160.80 | $2,277.28–$2,411.58 | $3,098 | 6.46c |
| q100 / q-first | 544 | $17,297 | 21,019 | +$2,270.25 | 10.80c | 8/8 | +$150.18 | $2,203.10–$2,337.40 | $3,144 | 6.28c |
| q100 / low-first | 537 | $16,868 | 20,531 | +$2,309.98 | 11.25c | 8/8 | +$150.18 | $2,242.83–$2,377.13 | $2,960 | 7.36c |
| q75 / low-first | 539 | $16,366 | 19,956 | +$2,283.40 | 11.44c | 8/8 | +$146.43 | $2,216.25–$2,350.55 | $2,892 | 7.73c |
| q50 / low-first | 548 | $15,566 | 19,040 | +$2,238.27 | 11.76c | 8/8 | +$135.50 | $2,171.12–$2,305.42 | $2,693 | 8.07c |
| **q25 / low-first** | **563** | **$14,268** | **17,512** | **+$2,155.18** | **12.31c** | **8/8** | **+$125.32** | **$2,088.03–$2,222.33** | **$2,569** | **8.59c** |
| q100 / low s150/$500 | 519 | $15,331 | 18,631 | +$1,901.40 | 10.21c | 8/8 | +$109.30 | $1,834.25–$1,968.55 | $2,549 | 5.60c |

- 低带优先在 q200 上先增加 **$170.38**；随后缩小 q 腿把事件下界从 6.46c
  推到 **8.59c**。q25 的 q clean 只占 2,461 股，但提供了额外事件与成交，
  不再用大 q 仓稀释 24–48h 低带。q50 是更偏绝对额的备选（+$83.09、下界低
  0.52c）；q25 在单位 edge、库存和统计下界上更优。
- q25 对比目标：点估计 **+4.68c**；事件簇 20k bootstrap **8.59–14.90c**，
  下界比目标 7.63c 高 **0.96c**；strict 下界 **$2,088.03** 比目标 upper
  $1,812.71 高 **$275.32**。这是首次历史回放同时越过两项，但仍只有 8 天。
- 日级 bootstrap（8 天重采样）**9.46–14.42c**；留一窗最小 edge **11.54c**。
  集中度：157 事件、142 正 / 15 负，top1/top5 **8.71% / 29.94%**，最差
  事件 **−$163.08**，未决仅 Hong Kong 10-23 的 79 股 / $67.15。
- 10-13 全结算 OOS：**21 fills / +$150.28 / 11.43c / 100% 覆盖**（低带主导，
  q 无增量成交）。10-22 max-end q 小样本：**10 fills / +$6.60 / 8.79c /
  100% 覆盖**；低带被 max-end 截断，不能当完整组合 OOS。
- 队列压力：2× **387 fills / +$1,933.75 / 13.13c / 8-of-8 / strict
  $1,870.85–$1,996.65 / 事件下界 9.10c**；5× **237 / +$1,578.58 /
  15.15c / 8-of-8**，仍过 200 fills 和目标 edge，但绝对额低于目标 upper；
  10× **149 / +$1,265.55 / 16.43c**，跌破容量门。2× 仍同时过绝对额与
  事件下界，5×/10× 只保留 edge 证据，**不得降 gate**。
- 成交价校准：把低带 clean 成交替换成目标在同条件、同窗口的真实 NO 买入
  VWAP，覆盖率 **96.3% 股数**；我方价格平均只差 **+0.39c**（更差），
  目标价压力下 edge 仍 **14.22c**（我方 13.87c）。q 带匹配率 79.5%，
  价格差仅 **+0.12c**，但未匹配 q 条件为负，进一步支持缩 q。
- 长期 haircut 仍必须保留：把低带从本地 14.21c 压到目标长期 5.97–7.09c，
  同时把 q 带按目标 7.58–14.17c 折算，组合会在 **6.75–8.69c** 之间；
  12.31c 是本地八窗点估计，低于 target upper 并不自动等于长期超越。

**动作：** 新增独立前向臂
`shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095`，只改变 q size 25
与 low-first 分配；不替换 q8590/q200/q8090/full-q，不改其它参数。首个非零
报价 **2026-10-25T00:54:35Z / 08:54:35 CST（28 quotes，$1,958 notional）**；
120h/30d 为 **2026-10-30 08:54:35 / 2026-11-24 08:54:35 CST**。启动后
账本 audit OK，22 臂 first_quotes 完整，0 fills 正常。证据：
`q8590_allocation_ab_2026-10-25/summary.json`、
`prereg_combined_q8590_low_s300_c1000_q25_lowfirst_2026-10-25.json`、
`q8590_allocation_ab_2026-10-25/q25_lowfirst/`。仍 **NO-GO**。

## 446. 目标长期精确先验：低带 5.15c、q 带 12.52c；q25 本地优势不能直接外推，新增 q200 low-first 前向对照（2026-10-25 09:1x）

> **已被 §447 更新：** 本节只用了 56 个活动文件，低带 5.15c 是欠采样读数。
> 扩到 85 个文件后，低带 24–48h 为 **+9.80c（CI +2.71…+15.44c）**，
> q 0.88–0.90 为 **+11.44c**，q 0.90–0.92 为 **+9.32c**。旧 prereg
> 保留为时点证据；做新决策时使用 §447–448。

§445 的 q25 双过线来自本地八窗。把目标地址 6 个月活动样本按**我们的实际持仓
时段**重切后，长期先验出现明显分化（严格 clean single-leg NO，不用 mark）：

| 目标 sleeve | fills | 股数 | 事件 | settle edge | 95% 事件 CI | top5 事件占比 |
|---|---:|---:|---:|---:|---:|---:|
| **low 0.80–0.85 / 24–48h** | 228 | 1,337 | 71 | **+5.15c** | **−7.03…+16.08c** | 27.3% |
| **q 0.85–0.90 / 3–12h** | 50 | 285 | 16 | **+12.52c** | +12.11…+12.93c | 66.3% |
| q 0.85–0.90 / 0–12h | 69 | 380 | 23 | +12.61c | +12.21…+12.98c | 59.1% |
| high 0.90–0.95 / 3–12h | 90 | 518 | 23 | +7.40c | +6.95…+7.77c | 54.3% |
| low 0.80–0.85 / 12–24h | 70 | 429 | 27 | −0.45c | −21.77…+16.08c | 59.1% |

- 低带的长期先验只有 **5.15c**，远低于本地八窗的 13.8–14.2c；q 带先验很高，
  但只有 16 个事件、top5 占 66%，不能当稳定容量。目标先验是**选桶后的自身
  成交**，不是全市场可机械复制的容量。
- 把本地各配置的 band 股数按上述目标先验重新定价，mixed/other 保持本地值：
  q200 q-first **8.31c**、q200 low-first **8.04c**、q100 **7.80c**、
  q75 **7.67c**、q50 **7.46c**、q25 **7.09c**。若低带用全期限 5.97c，
  q200 为 **8.73c**、q25 为 **7.64c**；若 q 带只用本地 7.58c，全部落到
  6.2–6.6c。长期期望范围约 **6.2–8.7c**，没有单点结论。
- 这不是否定 q25：它的本地事件下界 8.59c 仍是真实证据；但“本地低带八天
  13.9c”不能直接外推，q25 更像是低带强势期的统计候选。q200 保留了更多
  q 带暴露，在目标长期先验下更均衡。因此保留 q25，同时新增 q200 low-first
  作为长期先验 A/B；旧的 q200 q-first 也继续跑，形成三档 q 暴露曲线。
- q200 low-first 八窗：**530 fills / +$2,344.43 / 10.84c / 8-of-8 / strict
  $2,277.28–$2,411.58 / 事件 CI 6.46–14.04c**。10-13 OOS
  **+$150.28 / 11.43c**；10-22 max-end **+$10.19 / 9.94c**。
- 2× 队列：**371 fills / +$2,098.60 / 11.86c / 8-of-8 / strict
  $2,035.70–$2,161.50 / 事件 CI 7.573–14.941c**；5× 233 fills /
  **+$1,684.23 / 13.62c**，绝对额低于目标 upper；5×/10× 不降 gate。

**动作：** 新增独立前向臂
`shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095`，只把 q200 的共享
分配从 q-first 改为 low-first。首个非零报价 **2026-10-25T01:10:55Z /
09:10:55 CST（25 quotes，$4,605 notional）**；120h/30d 为
**2026-10-30 09:10:55 / 2026-11-24 09:10:55 CST**。启动后 23 臂
first_quotes 完整、账本 audit OK、0 fills 正常；不替换任何旧臂。证据：
`target_q25_prior_2026-10-25.json`、
`q25_longterm_prior_sensitivity_2026-10-25.json`、
`prereg_combined_q8590_low_s300_c1000_q200_lowfirst_2026-10-25.json`。仍
**NO-GO**。

## 447. 目标活动样本扩到 85 个文件：low 24–48h 升到 9.80c，q88–90 为 11.44c；§446 的 5.15c 是欠采样（2026-10-25 09:4x）

§446 的长期先验只用了 56 个活动文件，低带只有 71 个事件；随后补抓了目标地址
5–9 月的 24h 窗口，按交易哈希去重后共 **85 个文件 / 7,177 笔 clean
single-leg NO / 42,781 股**。严格 0/1 结算、按城市-日期事件做 bootstrap：

| 目标 sleeve | fills | 股数 | 事件 | settle edge | 95% 事件 CI | top5 事件占比 |
|---|---:|---:|---:|---:|---:|---:|
| **low 0.80–0.85 / 24–48h** | 480 | 2,905 | 116 | **+9.80c** | **+2.71…+15.44c** | 34.8% |
| low 0.80–0.85 / 12–24h | 260 | 1,398 | 78 | +6.52c | −3.24…+15.52c | — |
| q 0.85–0.88 / 3–12h | 45 | 240 | 20 | +13.59c | +13.34…+13.88c | 13.9% |
| **q 0.88–0.90 / 3–12h** | 36 | 211 | 17 | **+11.44c** | +11.08…+11.71c | 19.4% |
| **q 0.90–0.92 / 3–12h** | 39 | 240 | 14 | **+9.32c** | +9.05…+9.63c | — |
| q 0.92–0.95 / 3–12h | 134 | 705 | 45 | +6.77c | +6.46…+7.05c | — |
| high 0.90–0.95 / 3–12h | 173 | 946 | 52 | +7.42c | +7.02…+7.78c | 22.6% |

- 低带 24–48h 的逐月 edge 为 **5 月 +18.23c、6 月 +5.29c、7 月 +9.69c、
  8 月 +15.11c、10 月 +17.79c**，5/5 月为正；事件 CI 也从跨零变为
  **+2.71…+15.44c**。因此 §446 的 **5.15c 是欠采样读数，不再作为当前
  长期 haircut 中心**；旧 prereg 保留为时点证据，不回写。
- q 的 3–12h 样本仍然稀疏（每个子带 14–45 个事件），但四个子带全部
  100% 胜率、点估计 6.77–13.59c。用股数加权，q 0.88–0.92 的精确先验为
  **10.31c**。这不是说目标在 0.85–0.88 的 13.59c 可以复制：我们自己的
  q25/q200 成交在同一段只有 **+2.44c / −0.53c**，存在明显逆向选择；
  0.88–0.90 则本地为 **+11.75c / +11.79c**，与目标 11.44c 独立吻合。
- 目标全 closed 书的交叉检查同样支持“不要照抄低端”：`q 0.88–0.90`
  **312 条件 / 15,112 股 / +7.33c**，`q 0.85–0.88` **+9.94c**；但
  `low 0.80–0.81` 的 **4,000 股为 −3.22c、胜率 77.2%**，`0.81–0.85`
  各段为正。这是低带内部风险提示，不据此改运行中参数；低带仍只做
  24–48h、0.80–0.85。
- 用新先验重估旧 low-first 候选（目标 exact low 9.80c、q 12.58c，
  mixed/other 保持本地值）：q200 low-first **10.60c**、q25 low-first
  **10.24c**，都高于目标长期 7.63c。此前 7.09/8.04c 的 haircut 过于悲观。

证据：`scripts/target_sleeve_prior.py`、
`target_sleeve_prior_2026-10-25T0200Z.json`、补抓的
`data/activity_windows/2026-{05,06,07,08,09}-*_24h.jsonl`。仍 **NO-GO**。

## 448. q 0.88–0.92 + low-first：11.07c / 8-of-8 / 事件下界 7.91c；容量、OOS 和目标先验同时通过，启动第九只合并臂（2026-10-25 09:5x）

§447 给出两个可执行点：目标在 0.88–0.92 的长期先验为 10.31c，而我们的
0.85–0.88 成交存在逆向选择。于是只改 q sleeve 的上下沿，做三档共享库存
回放；低带、low-first、exposure $7,500、事件 $1,000、queue 和结算口径
完全不变：

> **成交 size 口径：** 基线 q sleeve 的 `size/fav_size=200` 只作用于
> **0.88–0.90**；`premium_size=67`（`premium_size_min=0.90`）沿用不变，
> 因此 **0.90–0.92 的 q 报价上限是 67 股**。运行中的 `intervals` 已验证
> 这一分层，容量评估不能把整条 0.88–0.92 都按 200 股计算。

成交 size 审计（q8892 1×，排除带 YES 补腿的条件）也支持这个分层：
**q 0.88–0.90** 在 `<5 / 5–10 / 10–20 / 20–50 / 50–100 / 100+`
六个桶全部 **100% 胜率、11.02–11.39c**，所以这一段的 200 股不是靠少数
大单；**q 0.90–0.92** 的 50–100 股桶只有 **3.22c**、94.0% 胜率，其余
小桶约 9.2–9.4c，因此保留 premium 67 股、不再放大高段。低带的
50–100 股桶为 7.35c、100+ 为 15.53c，也没有触发新的 size 过滤。

| q 启动带 | 队列 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | strict 区间 | 事件 CI 下界 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.88–0.90 | 1× | 411 | $14,574 | 17,771 | +$2,214.75 | 12.46c | 8/8 | +$131.02 | $2,147.60–$2,281.90 | 8.82c |
| 0.88–0.90 | 2× | 286 | — | 15,024 | +$2,024.09 | 13.47c | 8/8 | +$107.49 | $1,961.19–$2,086.99 | 9.55c |
| **0.88–0.92** | **1×** | **607** | **$18,055** | **22,140** | **+$2,450.38** | **11.07c** | **8/8** | **+$102.53** | **$2,383.23–$2,517.53** | **7.91c** |
| **0.88–0.92** | **2×** | **405** | **$14,813** | **17,896** | **+$2,150.56** | **12.02c** | **8/8** | **+$116.16** | **$2,087.66–$2,213.46** | **8.53c** |
| 0.88–0.92 | 5× | 253 | — | 12,278 | +$1,723.57 | 14.04c | 8/8 | +$70.71 | $1,673.42–$1,773.72 | 11.25c |
| 0.88–0.95 | 1× | 956 | — | 29,354 | +$2,723.79 | 9.28c | 8/8 | +$168.27 | $2,656.64–$2,790.94 | 6.68c |
| 0.88–0.95 | 2× | 647 | — | 23,209 | +$2,388.91 | 10.29c | 8/8 | +$120.83 | $2,326.01–$2,451.81 | 7.39c |

- q8890 的单位 edge 最高，但 2× 只剩 **286 fills**，按 8 天线性折算
  120h 约 **179 fills**，低于 200 的容量门；q8895 的绝对额最高，但 1×/2×
  事件下界 **6.68c / 7.39c** 低于目标 7.63c，不能声称统计超越。q8892 是
  唯一在 1×/2× 都同时过容量、目标 edge 下界、strict 绝对额和 8/8 正窗的点。
  q8892 在 5× 的 edge 仍为 **14.04c / 8-of-8**、事件下界 11.25c，但只有
  **253 fills**，按 120h 线性折算约 **158 fills**，会低于 200-fill 容量门；
  若真实前向队列接近 5×，必须如实 FAIL，不能降低门槛。2× 是当前通过
  容量与统计门的压力档。
- 低带下限单变量诊断：把 low 的 0.80–0.85 收成 **0.81–0.85**，其余不变，
  八窗为 **551 fills / +$2,094.71 / 10.94c / 8-of-8 / 最差 +$153.35 /
  strict $2,027.56–$2,161.86 / 事件下界 8.39c**。虽然尾窗和事件下界略好，
  但比保留 0.80 的基线少 **$355.67、edge 低 0.13c**；释放的额度被更低
  edge 的 q/其他成交占用。**否决 low<=0.80 过滤，低带继续 0.80–0.85**。
  目标全 closed 的 0.80–0.81 为 −3.22c 只是风险提示，不能单独作为砍掉
  本地可成交低带的理由。
- 低带容量诊断：把 low size 300→500，八窗 **595 fills / 21,497 股 /
  +$2,366.31 / 11.01c / 8-of-8 / 最差 +$105.79 / maxinv $2,918 /
  strict $2,299.16–$2,433.46 / 事件下界 7.82c**。比 s300 少
  **$84.07、edge 低 0.06c**，fills 还少 12 笔；maxevent 仍约 $967。
  说明瓶颈不是资金，而是可成交 print 和事件 cap；**保持 low size 300，
  不新增 s500 前向臂**。
- q 时距扩展诊断：把 q 0.88–0.92 从 3–12h 扩到 **3–48h**，其他完全不变，
  八窗为 **1,359 fills / 43,032 股 / +$2,856.36 / 6.64c / 8-of-8 /
  最差 +$32.94 / maxinv $5,344 / strict $2,549.02–$3,163.71 /
  事件 CI 3.65–9.11c / top5 27.61%**。绝对额比 q8892 多 **$405.98**，但
  单位 edge 少 **4.43c**，事件下界跌破目标 7.63c，最差窗也从 +$102.53
  降到 +$32.94。把 q 成交按距关市时间拆开，目标长期先验没有迁移到我们的
  队列：**3–12h 为 204 笔 / 6,367 股 / +8.19c / 98.0% 胜率；
  12–24h 为 299 笔 / 10,289 股 / +4.39c / 94.0%；24–48h 为 173 笔 /
  6,754 股 / +2.02c / 91.7%**。目标是 24–48h +8.35c，但我们实际只能拿到
  +2.02c；扩时距还占用了共享事件上限和库存，把 3–12h 的高 edge 单挤出。
  **否决 3–48h 扩展，q 继续只做 3–12h**；不新增前向臂。
- q8892 的集中度：1× **175 事件、top1 9.38% / top5 32.27%**，最差事件
  **−$163.08**；日 bootstrap **8.27–13.56c**。2× **129 事件、top5
  36.38%**，事件 CI **8.53–14.44c**。q300 只比 q200 多 **$44.06**、
  edge 低 0.02c、maxinv 多 $88，**q200 保留为容量最优点**。
- 独立 OOS：10-13 **23 fills / +$156.52 / 11.24c / 100% 覆盖**；
  10-22 max-end **27 fills / +$34.78 / 8.23c / 100% 覆盖**，其中 18 笔是
  q90–92，直接验证了新增上沿。对照 q8890 的 10-22 只有 5 笔 / +$2.71。
- 目标先验重估：low 9.80c + q88–90 11.44c + q90–92 9.32c + q92–95
  6.77c（按本臂各带股数）得到约 **9.93c / $2,198**，仍高于目标的
  7.63c 和 8 窗平均约 $1,572。这是先验推算，不是已实现。

**动作：** 预注册并启动独立前向臂
`shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095`，只改 q 启动带
0.85–0.90 → 0.88–0.92；不替换 q25/q200/q8590/full-q，不改低带或 gate。
watchdog/LaunchAgent 已重载，旧臂 PID 未变；新 shadow PID **5872**，首个
非零报价 **2026-10-25T01:47:18Z / 09:47:18 CST（55 quotes，$6,526
notional）**。启动后 24 臂 `first_quotes` 完整、账本 audit OK、forward gap
**0 秒**；`intervals` 验证 q 报价只在 **0.88–0.92**、low 只在
**0.80–0.84**。120h/30d 为 **2026-10-30 09:47:18 / 2026-11-24 09:47:18
CST**。仍 **NO-GO**，不上真钱；一切以 120h/30d 真实成交与真实 0/1 结算为准。

证据：`prereg_combined_q8892_low_s300_c1000_q200_lowfirst_2026-10-25.json`、
`q8892_lowfirst_2026-10-25/`、`q8890_lowfirst_2026-10-25/`、
`q8895_lowfirst_2026-10-25/`、`target_sleeve_prior_2026-10-25T0200Z.json`。

> **2026-10-25 09:55 结算刷新：** cutoff 10-24T12Z 的 194 个待查市场仍为
> **新增 0 / 未决 194 / 失败 0**；10-23 保持 97.8%，10-24 保持
> **65.4%（334/511）**。UMA 尚未完成，正式 10-23→24 OOS 继续锁定。
> 证据：`resolution_refresh_2026-10-25T0155Z.log`、
> `cohort_coverage_2026-10-25T0155Z.json`。

## 449. 目标实时 4h 行为复核：仍是广覆盖双边小单，q8892/low 对应的价格带确有活动（2026-10-25 10:1x）

抓取目标地址 **2026-10-25 06:00–10:00 CST（4h）** 的完整活动窗口，只做
行为核对，不用未结算市场算 P&L：

| 指标 | 读数 |
|---|---:|
| actions | 1,262（TRADE 928 / MERGE 253 / CONVERSION 57 / REDEEM 24） |
| BUY YES / NO | 413 / 2,665 股 / $424.50，均价 0.159；515 / 2,636 股 / $2,078.24，均价 0.788 |
| 覆盖 | 93 个城市-日期事件、244 个条件、47 个城市 |
| 单笔中位 | 5 股 |
| MERGE / CONVERSION | 253 笔 / $1,730.73；57 笔 / $351.57 |

- 目标仍然不是单一 NO carry：它同时买便宜 YES 和 NO favorite，再靠 MERGE/
  CONVERSION 回收。我们复制的是其中可独立、可控的窄带 NO，而不是完整账本。
- 目标本窗 NO 0.80–0.85 共 **327.9 股**（6–12h 149.4、12–24h 71.2、
  24–48h 107.3）；NO 0.88–0.90 **63.2 股**、0.90–0.92 **164.8 股**。
  这说明 q8892 和低带不是“目标已停止交易”的陈旧价带；但样本只有 4h，
  不能据此算 edge，也不能把实时共现当过滤信号（§377 已失败）。
- 目标尚有 NO<0.80 **1,369.8 股**、0.92–0.95 **286.7 股**、0.95+
  **327.7 股**。这些要么长期先验不足（<0.80），要么本地事件下界低于
  目标（0.92–0.95 的 q8895），本窗行为不改变“只做 q8892 + low”的决策。

证据：`target_live_behavior_2026-10-25_1000_4h.json`；原始窗口
`data/activity_windows/2026-10-25_1000_4h.jsonl`（忽略文件）。仍
**NO-GO**，不改任何运行中臂。

## 450. q-only 24–48h 隔离复核：给足独立额度仍只有 0.58c，否决卫星臂（2026-10-25 10:2x）

§448 的 q 3–48h 混合回放失败，仍可能被解释为 24–48h 段被共享事件上限和
3–12h 高 edge 成交挤占。为把“时距迁移失败”与“共享额度挤占”分开，做了
一次 **q-only 隔离回放**：只保留 q **0.88–0.92 / 24–48h**，`low_size=0`，
其余仍是 $7,500 总库存、$1,000/事件、300 quotes、真实 0/1 结算和同一
queue 模型；八个 24h 窗口独立回放，10-14 12Z 至 10-22 12Z。

| 窗口 | fills | 股数 | realized | edge |
|---|---:|---:|---:|---:|
| 10-14 | 32 | 891.7 | +$81.43 | +9.13c |
| 10-15 | 45 | 2,031.7 | +$175.22 | +8.62c |
| 10-16 | 41 | 1,668.8 | −$38.73 | −2.32c |
| 10-17 | 42 | 989.1 | +$72.77 | +7.36c |
| 10-18 | 40 | 1,192.0 | +$89.81 | +7.53c |
| 10-19 | 45 | 1,659.1 | −$2.98 | −0.18c |
| 10-20 | 58 | 1,770.2 | −$333.84 | −18.86c |
| 10-21 | 21 | 844.9 | +$20.86 | +2.47c |

合计 **324 fills / $9,640.43 买入 / 11,047.6 股 / +$64.54 /
0.58c / 5-of-8 正窗 / 最差窗 −$333.84**。10-21 尚有 **$240.20** 未决，
严格区间为 **−$175.66…+$94.12**；111 个城市-日期事件的 bootstrap CI 为
**−7.22…+7.14c**，严格下界 CI **−10.47…+6.14c**，中位数 −1.08c。
99 个事件为正、10 个为负、2 个未决；最差事件 **−$246.16**，正收益
top1/top5 只占 8.08%/26.48%，因此不是单个事件拖累，也不是单个赢家撑起。
按八窗线性折算 120h 约 **202.5 fills / $6,025 买入**，只是勉强碰到
200-fill 容量门；单位 edge 0.58c 远低于 3.83c gate，统计区间跨 0，
严格下界为负。

**结论：** 给 24–48h q 段独立额度并不能恢复目标先验的 +8.35c，说明问题是
可成交队列和逆向选择，而不是共享 cap 挤占。**否决 q24–48h 独立卫星臂，
不启动新前向实验；q 继续只做 3–12h。** 现有 q8892/q25/q200 前向臂参数不变。

证据：`q8892_q24_48_only_2026-10-25/`（原始八窗）、
`q8892_q24_48_only_summary_2026-10-25.json`（汇总与 bootstrap）。

## 451. q 0.85–0.88 小仓分层：base10 八窗 +$2,508 / 11.16c，2× 通过，但 OOS 增量弱；新增证伪前向臂（2026-10-25 11:0x）

§448 的 q8892 只做 0.88–0.92，因为目标在 0.85–0.88 的 +13.59c 无法用
200 股大仓复制（我方同段只有 +2.44c / −0.53c）。本轮把该段改成
**10 股 base quote**，0.88–0.90 仍 200 股、0.90–0.92 仍 premium 67，
低带、low-first、$7,500 / $1,000 / 300 条件全部不变。另跑 25/50/100 股
base 作为剂量对照。

> **成交口径：** 只缩小 0.85–0.88 的 **base** size。三级 ladder 仍按
> 原 base 的 size 向下挂，所以 0.88 的 200 股 base、0.90 的 67 股
> premium 可以在更低价格留下 200/67 股的深度档。新增的是 **5–10 股
> 小单**，不是整条价格带的硬 size 上限。

八窗统一用当前 strict 0/1 cache 重记账，base10 与 q8892 对比：

| 配置 | fills | 股数 | realized | edge | 正窗 | 最差窗 | strict | 事件 CI | maxinv |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q8892 基线 | 607 | 22,139.7 | +$2,450.38 | 11.068c | 8/8 | +$102.53 | $2,383–$2,462 | 7.893–13.350c | $2,850 |
| **base10** | **715** | **22,470.0** | **+$2,508.29** | **11.163c** | **8/8** | **+$107.27** | **$2,441–$2,520** | **8.050–13.412c** | **$2,973** |
| base25 | 719 | 23,104.8 | +$2,511.55 | 10.870c | 8/8 | +$108.13 | $2,444–$2,523 | 7.812–13.099c | $3,046 |
| base50 | 713 | 23,340.2 | +$2,481.60 | 10.632c | 8/8 | +$108.13 | $2,414–$2,493 | 7.535–12.924c | $3,007 |
| base100 | 715 | 23,616.9 | +$2,492.59 | 10.554c | 8/8 | +$111.03 | $2,425–$2,504 | 7.432–12.883c | $3,086 |

> **记账说明：** 本轮全部用当前 `settled_cache.json` 重记账。q8892 的 strict
> 下界仍为 $2,383.23（与 §448 一致）；上界 $2,462.23 采用
> `max(yes,no)-cost` 的严格口径，因此与 §448 的旧展示上界不同。

- base10 相对 q8892 只增加 **330.3 股**，却多赚 **$57.91**，边际
  **17.53c/股**；base25/50/100 的边际分别只有 **6.34c / 2.60c /
  2.86c**，说明小单比大仓更能避开该段的逆向选择。base10 同时提高
  unit edge、绝对额、strict 下界和事件 CI 下界，且 maxinv 只多 $123。
  base10 1× strict 下界 **$2,441.14**、2× **$2,111.58**，都高于目标
  八窗 strict upper **$1,812.71**；这是历史样本内超越，不是前向保证。
- 队列压力：1× **715 / +$2,508 / 11.16c**；2× **480 / +$2,174.48 /
  11.92c / strict $2,112–$2,186 / 120h 折算 300 fills**；5× **277 /
  +$1,731.60 / 13.89c**，但 120h 折算只有 **173 fills**，低于 200-fill
  门。和 q8892 一样，2× 是仍过容量与目标 upper 的压力档，5× 不保容量。
- 独立 OOS：10-13 base10 与 q8892 **完全相同**（23 fills / +$156.52 /
  11.24c），没有新增尾段成交；10-22 base10 **34 fills / +$35.50 /
  7.64c**，q8892 **27 / +$34.78 / 8.23c**。新增 7 fills / 42 股只多
  **+$0.72 / 1.72c**，低于 3.83c gate；2× 10-22 为 20 fills /
  +$22.78 / 7.98c。也就是说，八窗的强边际主要来自样本内，独立 OOS
  只给出一个很弱的正增量，不能据此替换 q8892。
- 结论：base10 是**有希望但未证实**的小尾段 A/B。新增独立前向
  `shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095`，不替换
  q8892/q25/q200。smoke 已验证实际报价为 5–10 股尾段、200 股主带、
  67 股 premium、低带 300 股，账本 audit OK；官方首个非零报价
  **2026-10-25T02:57:23Z / 10:57:23 CST**，120h/30d 为
  **2026-10-30 10:57 / 2026-11-24 10:57 CST**。

证据：`q3tier_8588_2026-10-25/`、
`q3tier_8588_summary_2026-10-25.json`、
`prereg_combined_q3tier_b10_low_s300_c1000_lowfirst_2026-10-25.json`。
仍 **NO-GO**，不上真钱。

## 452. q3tier8890：去掉 0.90–0.92 提高单位 edge，但绝对额和 OOS 容量不足，否决第二前向臂（2026-10-25 11:1x）

§451 的 base10 仍保留 0.90–0.92 premium 67，该段本地只有约 5.9c，是
单位 edge 的拖累。于是做 q 上限 **0.90** 的版本：0.85–0.88 base 10、
0.88–0.90 base 200、完全不做 0.90–0.92；低带和其他参数不变。

| 配置 | fills | 股数 | realized | edge | 正窗 | 最差窗 | strict | 事件 CI | 120h fills |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| base10 1×（对照） | 715 | 22,470.0 | +$2,508.29 | 11.163c | 8/8 | +$107.27 | $2,441–$2,520 | 8.050–13.412c | 447 |
| q3tier8890 1× | 522 | 18,363.5 | +$2,270.22 | 12.363c | 8/8 | +$133.96 | $2,203–$2,282 | 8.763–14.780c | 326 |
| base10 2×（对照） | 480 | 18,247.6 | +$2,174.48 | 11.917c | 8/8 | +$120.28 | $2,112–$2,186 | 8.372–14.303c | 300 |
| q3tier8890 2× | 361 | 15,483.6 | +$2,041.13 | 13.182c | 8/8 | +$111.03 | $1,978–$2,052 | 9.279–15.675c | 226 |

- 去掉 0.90–0.92 确实把单位 edge 提高约 **1.2c**，2× 的 strict 下界仍高于
  目标八窗 upper $1,812.71；但 1× 绝对额少 **$238.07**，股数少
  **4,106.6**，maxinv 只少 $122.6。核心问题是可成交容量，而不是风险
  上限。
- 独立 OOS 进一步否决：10-13 1×/2× 为 **21 fills / +$150.28** 和
  **15 / +$149.76**；10-22 只剩 **10 fills / +$4.62** 和
  **3 / +$1.90**。同日 base10 1× 有 **34 fills / +$35.50**。0.90–0.92
  在 OOS 并不是纯拖累，它贡献了不可忽视的绝对成交；砍掉后组合太瘦。
- **结论：q3tier8890 不新增前向臂。** 保留 §451 的 base10 作为唯一新增
  A/B，q8892 继续作为主候选；两者都不替换、不上真钱。

证据：`q3tier8890_2026-10-25/`、`q3tier8890_summary_2026-10-25.json`、
`prereg_q3tier8890_2026-10-25.json`。

## 453. 八窗逐日对照：base10 绝对额 1.60× 目标、6/8 天领先、单位 edge 11.16c vs 0.50c，但只有 8 天（2026-10-25 11:2x）

用 `compare_target_windows.py` 做严格日期对齐：目标活动文件的文件名是窗口
**结束日**，所以 `2026-10-15_24h` 对齐我们的 10-14 12Z→10-15 12Z 窗口，
不能用文件名直接当开始日。八窗逐日结果：

| 日期 | 我方 realized | 目标 realized | 我方 edge | 目标 edge |
|---|---:|---:|---:|---:|
| 10-14 | +$518.26 | +$222.01 | 14.16c | 0.55c |
| 10-15 | +$314.60 | +$495.14 | 12.76c | 1.21c |
| 10-16 | +$411.07 | +$211.87 | 10.67c | 0.55c |
| 10-17 | +$483.55 | +$406.02 | 15.95c | 1.03c |
| 10-18 | +$201.67 | −$33.52 | 8.25c | −0.09c |
| 10-19 | +$173.12 | +$166.75 | 8.82c | 0.44c |
| 10-20 | +$298.75 | −$62.50 | 12.93c | −0.17c |
| 10-21 | +$107.27 | +$166.05 | 3.91c | 0.38c |
| **合计** | **+$2,508.29** | **+$1,571.82** | **11.16c** | **0.50c** |

- 绝对额 **1.596×**，单位买入 edge **11.16c vs 0.50c**，我方只用了
  **22,470 股**买入，目标是 **312,068 股**。这是不同账本结构：目标同时做
  YES/NO、MERGE、CONVERSION，我们只做窄带 q+low carry；所以不能把
  股数比直接解释为资本效率比，但可以确认**窄策略的每单位买入收益显著更高**。
- 逐日 **6/8 天领先**；落后的是 10-15（+$314.60 vs +$495.14）和
  10-21（+$107.27 vs +$166.05），两天我方仍为正。没有单日巨亏。
- 配对日差均值 **+$117.06**，sd $187.37，t=**1.767**，bootstrap 95%
  **+$100.71…+$1,739.04**，P(>0) **96.9%**。只有 8 天且 t<1.96，
  **不作统计超越声明**；目标八窗 strict upper $1,812.71，我方 strict
  下界 $2,441.14 高于它，但这也只是历史样本内比较。
- 结论：历史八窗方向支持“窄带策略在绝对额和单位 edge 上超过目标的对应
  子账本”，但真正结论必须由 q3tier_b10 与 q8892 的 120h/30d 前向成交
  决定。**不改运行中臂，不上真钱。**

证据：`q3tier_b10_vs_target_8w_2026-10-25.json`、
`target_econ_8w_strict_2026-10-25.json`。

## 454. 事件 cap 1250/1500 是 no-op：$1,000 在八窗从未触发，保留原 cap（2026-10-25 11:3x）

§451 的 q3tier base10 最大事件成本很接近 $1,000，因此检查提高 cap 是否
能放出更多高 edge 赢家。八窗逐窗最大事件成本：

| 窗口 | 最大事件成本 |
|---|---:|
| 10-14 | $970.20 |
| 10-15 | $469.99 |
| 10-16 | $446.87 |
| 10-17 | $953.41 |
| 10-18 | $235.57 |
| 10-19 | $308.32 |
| 10-20 | $388.84 |
| 10-21 | $670.80 |

全部低于 $1,000，cap **从未真正绑定**。cap1250/cap1500 的前两个窗口与
cap1000 逐笔相同（10-14 **82 fills / +$518.26**、10-15 **85 fills /
+$314.60**），所以停止剩余窗口，避免制造“提高 cap 有效”的假象。

**结论：保留 $1,000，不新增 cap 前向臂。** 不能把未完成的高 cap 目录当作
额外证据。证据：`q3tier_eventcap_summary_2026-10-25.json`；
`q3tier_eventcap_2026-10-25/` 仅有 10-14/10-15 两个 no-op 证明窗口。

## 455. base5 最小尾段：历史与 OOS 都略优于 base10，新增独立剂量 A/B（2026-10-25 12:0x）

§451 的 base10 已是最优剂量中的最好点，但最小允许 size 是 5，而目标中位
成交也是 5 股。于是只把 q 0.85–0.88 base 从 10 降到 **5**，其余完全不变。
八窗统一用当前 strict cache 重记账：

| 配置 | fills | 股数 | realized | edge | 正窗 | strict | 事件 CI | 120h fills |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| base10 1×（对照） | 715 | 22,470.0 | +$2,508.29 | 11.163c | 8/8 | $2,441–$2,520 | 8.050–13.412c | 447 |
| **base5 1×** | **675** | **21,959.0** | **+$2,508.84** | **11.425c** | **8/8** | **$2,442–$2,521** | **8.299–13.648c** | **422** |
| base10 2×（对照） | 480 | 18,247.6 | +$2,174.48 | 11.917c | 8/8 | $2,112–$2,186 | 8.372–14.303c | 300 |
| **base5 2×** | **464** | **17,931.6** | **+$2,176.39** | **12.137c** | **8/8** | **$2,113–$2,187** | **8.659–14.510c** | **290** |

- 1× 绝对额只多 **$0.54**，但少 **511 股**，edge 高 **0.262c**，
  strict 下界高 **$0.54**，事件 CI 下界高 **0.249c**；2× 也是绝对额
  +$1.91、edge +0.220c、CI 下界 +0.287c。base5 在几乎全部指标上略优于
  base10，且 maxinv 只多 $15，2× 仍过 200-fill/120h 和目标 upper。
- OOS 10-13 与 base10 完全相同（23 fills / +$156.52 / 11.24c）；10-22
  **34 fills / 443.8 股 / +$35.58 / 8.02c**，base10 为 **34 / 464.8 /
  +$35.50 / 7.64c**。同 fills、少 21 股、略多利润、edge 高 0.38c。
  2× 10-22 为 20 fills / +$22.43 / 8.14c，绝对额略低于 base10 的
  $22.78，但 edge 更高。
- base5 的 1×/2× strict 下界都高于目标八窗 upper **$1,812.71**。改善
  幅度很小，且 5 股已经是最小下单单位，不能再往下；因此它是 live
  dose-response A/B，不是“已被证明的最终策略”。
- 与目标地址同八窗逐日对齐：base5 仍在 **6/8 天**领先，绝对额
  **+$2,508.83 vs +$1,571.82（1.596×）**，单位买入 edge **11.43c vs
  0.50c**；配对日差均值 +$117.13，t=**1.786**，bootstrap 95%
  **+$109.79…+$1,730.07**。仍是不同账本结构、只有 8 天，不能作统计
  超越声明。
- 动作：新增 `shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095`，
  不改 base10/q8892/q25/q200。smoke 启动日志确认 `q_size=5`、200@0.88、
  67@0.90、低带 300，账本 audit OK；首个非零报价
  **2026-10-25T03:24:45Z / 11:24:45 CST**，120h/30d
  **2026-10-30 11:24 / 2026-11-24 11:24 CST**。
- **11:31 CST 早期前向观察（不是 gate）：** q3tier/base10 已有 **5 fills**，
  q8892 **3 fills**；base10 多出的两笔是 Miami 的 **0.861 / 5 股** 和
  **0.860 / 4.35 股**，合计 **9.35 股**，正是新增小尾段。base5 目前
  **0 fills**，但它刚启动：只有 **15 个报价条件 / 584 个 interval**，
  base10 是 **27 / 3,374**；这是 warm-up 覆盖差异，**不能归因于 5 股
  size 或队列失败**。三只臂账本 audit 均 OK，forward gap 0；这一窗不能
  推断 120h 结论。
- **价格桶诊断（base5 1×）：** 0.84/0.85 的低带 leg edge 仍为
  **+11.72c / +9.70c**；0.87/0.879/0.88 为 **+13.00c / +12.10c /
  +12.00c**；只有 **0.86** 的 17 笔/74.2 股为 **−5.60c**。样本太小，
  **不添加 0.86 tick 过滤**，否则是明显的八窗过拟合。

证据：`q3tier_base5_2026-10-25/`、`q3tier_base5_summary_2026-10-25.json`、
`prereg_combined_q3tier_b5_low_s300_c1000_lowfirst_2026-10-25.json`。
仍 **NO-GO**，不上真钱。

## 456. 连续资金占用：逐窗 maxinv 低估约 $1.15k；base5 峰值 $4,142，$7.5k 仍是测试上限（2026-10-25 12:2x）

八窗逐窗回放会在窗口边界清空库存，低估连续运行的峰值。把同一批 fills
连续重放、不重置库存，并保持 $7,500 共享暴露上限：

| 策略 | 逐窗 maxinv | 连续 maxinv | 连续 realized | max event |
|---|---:|---:|---:|---:|
| base5 | $2,988.14 | **$4,141.93** | +$2,508.84 | $970.20 |
| base10 | $2,973.21 | **$4,155.59** | +$2,508.29 | $970.20 |
| q8892 | $2,849.96 | **$4,091.18** | +$2,450.38 | $970.20 |

差异约 **$1.15k**，来源是 24–48h 低带仓位跨越 24h 窗口继续持有。结论：

- **$5,000 只是库存下限**，不能当作实盘账户建议；当前回放和影子盘使用
  **$7,500 共享暴露上限**，应继续作为研究资金上界。
- 单事件峰值 $970.20，低于 $1,000 cap；资金风险主要来自跨事件、跨窗口
  的并发低带库存，而不是单事件 cap。
- 这仍是历史模拟，不等于真实成交/提现/结算延迟下的资金需求；不授权
  实盘。

## 457. q 0.92–0.95 五股微尾仓失败：尾仓自身仅 4.22c，且挤出更优成交（2026-10-25 12:4x）

目标长期 `NO 0.92–0.95 / 3–12h` 仍有 **+6.77c**，但此前 q8895 扩大整段
后事件下界低于 7.63c。为区分“高带尾部本身有毒”与“200 股分配过大”，在
**base5 完全不变**的基础上只加一个变量：q `0.92–0.95` 的 **5 股微尾仓**，
并把 q 上限从 0.92 放到 0.95。预注册要求八窗 realized、单位 edge、严格
下界和事件下界全部不退化。

| 配置 | fills | 股数 | realized | edge | 正窗 | 最差窗 | maxinv |
|---|---:|---:|---:|---:|---:|---:|---:|
| base5 1× | 675 | 21,959.0 | **+$2,508.84** | **11.425c** | 8/8 | +$108.18 | $2,988.14 |
| **tail5 1×** | **1,065** | **22,867.9** | **+$2,494.73** | **10.909c** | **8/8** | +$117.22 | $3,008.73 |
| base5 2× | 464 | 17,931.6 | **+$2,176.39** | **12.137c** | 8/8 | +$119.51 | $2,606.70 |
| **tail5 2×** | **715** | **18,475.0** | **+$2,164.92** | **11.718c** | **8/8** | +$120.81 | $2,636.43 |

- 1× 新增 **390 fills / 909.0 股**，但总利润反而少 **$14.11**，edge 低
  **0.516c**；2× 也少 **$11.47**、edge 低 **0.419c**。不是容量失败：
  两档都仍是 8/8 正窗，120h 线性容量也充足。
- 单看微尾仓本身：1× **326 fills / 1,470.4 股 / +$62.00 / 4.217c**；
  2× **215 / 979.5 / +$39.21 / 4.003c**。真实 0/1 结算已全部覆盖，
  但单位 edge 远低于 base5，也低于目标 7.63c。
- 尾仓贡献的 $62.00 被约 **$76.11** 的既有成交机会成本抵消，说明高带报价
  占用了共享事件额度/报价位置，挤出了低带和 0.88–0.90 的更优成交。
  这不是可以用放宽 allow/mid/spread/depth/edge/queue/gate 修补的问题。
- **结论：微尾仓失败，保留 base5；不跑 OOS、不新增前向臂、不再扫 10/20
  股或相邻上沿。** 目标高带的正先验不能迁移成我们可执行的增量。代码保留
  `q_tail_size/q_tail_size_min` 仅用于复现，默认 `None`，运行中臂无变化。

证据：`q3tier_b5_tail5_9295_2026-10-25/`、
`q3tier_b5_tail5_9295_summary_2026-10-25.json`、
`prereg_combined_q3tier_b5_tail5_9295_low_s300_c1000_lowfirst_2026-10-25.json`。
仍 **NO-GO**。

## 458. 10-25 03:30Z 结算刷新：新增 15 个真实 0/1，10-24 覆盖 65.4%→69.1%（2026-10-25 12:3x）

cutoff `2026-10-25T03:30:00Z` 的 highest 刷新新增 **15** 个真实结算，
缓存从 7,225 增至 **7,244**，失败 0。cohort 覆盖：

- 10-23：**499/510 = 97.8%**（不变）
- 10-24：**353/511 = 69.1%**（此前 65.4%）

仍低于 95%，10-23→24 正式 OOS 继续锁定；没有用 mark 或近 0/1 补洞。
证据：`resolution_refresh_2026-10-25T0330Z.log`、
`cohort_coverage_2026-10-25T0330Z.json`。

## 459. Gate 预检发现并修复 base5/base10 漏测：正式命令、动态起点和当前 WAIT 均核对（2026-10-25 12:5x）

base5/base10 已进入 watchdog、`start.json` 和 `FORWARD_H12`，但
`test_forward_h12_watch.py` 的固定配置表没有同步这两只臂，导致
`pytest` 出现 **1 failed / 15 passed**。这是测试覆盖漂移，不是运行中
策略异常；若留到 10-30，可能让 gate 工具漏臂或允许参数悄悄变化。

已修复：

- 固定配置表加入 base5/base10，并逐项锁定 `q_base_size=5/10`、
  `q_fav_size=200@0.88`、`q=0.85–0.92 / 3–12h`、`low=300 / 3c`、
  `low-first`、事件 cap `$1,000` 和 `max_quotes=300`。
- `GATE_RUNBOOK.md` 补上两只臂各自的 `carry_gate.py --since` 命令；
  120h 起点分别保持 **02:57:23Z / 03:24:45Z**，不重置。
- 修复后 **16 passed**。

动态预检用 `--now 2026-10-30T04:00:00Z` 跑 `forward_h12_gate.py`：
base10 age **121.04h**、base5 **120.59h**，两只都被正确列为 due 并生成
独立命令；q8892 也保持自己的起点。当前真实时间下三臂 gate 均为
`WAIT`，符合样本不足；base10 当前 **5 fills / $150 买入 / eq_mkt
$5.93**、q8892 **3 / $142 / $5.90**、base5 **0 / $0 / $0**。

结论：gate 工程链路已核对，策略结论不变，仍 **NO-GO**。

## 460. 目标先验扩到 104 个活动窗：关键带更稳；base5 保守 haircut 仍为 9.92c（2026-10-25 13:0x）

补抓 18 个独立的 7–9 月 24h 窗口后，目标活动样本从 85 个文件扩到
**104 个**。同一严格 clean single-leg NO、精确 0/1 结算、20k city-date
event bootstrap：

| sleeve | fills | 股数 | 事件 | edge | 95% CI | 旧 85 文件 edge |
|---|---:|---:|---:|---:|---:|---:|
| low 0.80–0.85 / 24–48h | 762 | 4,528 | 199 | **+9.61c** | **+4.27…+14.07c** | +9.80c |
| q 0.85–0.88 / 3–12h | 124 | 658 | 46 | **+13.02c** | +11.10…+13.93c | +13.59c |
| q 0.88–0.90 / 3–12h | 88 | 491 | 39 | **+11.35c** | +11.19…+11.51c | +11.44c |
| q 0.90–0.92 / 3–12h | 97 | 558 | 39 | **+9.33c** | +9.18…+9.49c | +9.32c |
| q 0.92–0.95 / 3–12h | 250 | 1,337 | 83 | **+6.71c** | +6.53…+6.91c | +6.77c |

关键带没有因扩样翻转；低带 CI 下界从 **+2.71c 升到 +4.27c**，q
0.88–0.90 与 q 0.90–0.92 仍是 39 个事件、稳定正 edge。q 0.92–0.95
仍只有 6.71c，低于目标长期 clean NO 基准 7.63c，继续支持“不放高带
微尾仓”。

新增可复现工具 `target_prior_haircut.py`：只取本地 clean settled NO，
排除带 YES 的配对条件，未决成本单列，按实际股数把目标 sleeve 先验套到
本地回放。八窗结果：

| 配置 | 本地 clean NO edge | 目标先验 haircut | 对 7.63c |
|---|---:|---:|---:|
| base5 | +12.25c | **+9.92c** | **+2.29c** |
| base10 | +12.22c | **+9.97c** | +2.34c |
| q8892 | +12.28c | **+9.86c** | +2.23c |
| tail5（已否决） | +12.08c | +9.86c | +2.23c |

- haircut 仍高于目标基准，说明 base5 的历史优势不是只靠本地八窗的偶然
  成交；但它是“目标价带长期先验 × 本地股数”的敏感性，不是新回测，也
  不能替代 120h/30d 真实前向。
- **不能据此宣称统计上已超越目标。** 把 base5 各价带的股数同时乘以目标
  对应 sleeve 的 CI 下界，加权只有 **6.32c**（上界 12.90c），低于 7.63c；
  主导项是低带 CI 下界 4.27c。点估计领先，但长期不确定区间仍跨过目标
  基准。只有前向真实成交能把这个问题变成确定证据。
- base5/base10/q8892 参数不变，不新增前向臂；tail5 仍 FAIL。

证据：`target_sleeve_prior_expanded_2026-10-25.json/.log`、
`q3tier_base5_prior_haircut_expanded_2026-10-25.json`、
`q3tier_base10_prior_haircut_expanded_2026-10-25.json`、
`q8892_prior_haircut_expanded_2026-10-25.json`、`target_prior_haircut.py`。
仍 **NO-GO**。

## 461. 扩样先验的分层 bootstrap：base5 均值 9.92c、95% 区间 6.48–12.80c，尚非统计超越（2026-10-25 13:1x）

上一节的 haircut 是点估计；为得到真正的区间，用目标活动的 **city-date
event** 在每个 sleeve 内分层重采样 20,000 次（seed 20261025），保持
base5 各带本地实际股数不变，再计算加权 edge：

| 指标 | 结果 |
|---|---:|
| bootstrap 均值 | **+9.92c** |
| 中位数 | +10.01c |
| 95% 区间 | **+6.48…+12.80c** |
| P(edge > 7.63c) | **91.1%** |

- 点估计与 haircut 完全一致，说明计算口径没有漂移；但区间下界仍低
  **1.15c**。低带 24–48h 的事件方差是主要来源，不能用 q 带的窄 CI
  掩盖。
- 按目标月度 band edge 代入 base5 固定股数（缺失带用总体先验填充），
  六个月加权为 **5 月 15.35c、6 月 7.12c、7 月 9.53c、8 月 12.92c、
  9 月 15.60c、10 月 15.16c**；除 6 月外均高于 7.63c。方向不是单月
  撑起，但 6 月和缺失带说明月度稳定性仍有限。
- 因此当前最准确的表述是：**base5 在目标长期分布下大概率优于目标
  基准，但尚未达到 95% 统计证明；需要 120h/30d 前向样本补上最后的
  不确定性。**
- 这是目标先验敏感性，不是本地成交回测；不改变 base5/base10/q8892，
  不新增前向臂。仍 **NO-GO**。

证据：`q3tier_base5_expanded_prior_bootstrap_2026-10-25.json`；
方法：目标 sleeve 内 city-date 分层重采样，固定 base5 本地价带股数。

## 462. q 内部重分配 300/30：edge 升到 11.75c、尾部更小，但绝对额少 $37.58，否决（2026-10-25 13:2x）

本地和目标先验都显示 `q 0.88–0.90` 优于 `q 0.90–0.92`。因此只改 q 内部
股数分配：0.88–0.90 从 **200→300**，0.90–0.92 从 **67→30**；base5
的 0.85–0.88 仍 5 股，低带仍 300/3c/low-first，其余共享参数不变。

| 配置 | fills | 股数 | realized | edge | 正窗 | 最差窗 | maxinv |
|---|---:|---:|---:|---:|---:|---:|---:|
| base5 | 675 | 21,959.0 | **+$2,508.84** | 11.425c | 8/8 | +$108.18 | $2,988.14 |
| **realloc 300/30** | **704** | **21,036.7** | **+$2,471.25** | **11.747c** | **8/8** | **+$130.56** | **$2,895.59** |

- 单位 edge **+0.322c**、最差窗 **+$22.38**、maxinv **−$92.55**，风险
  质量确实更好；但 realized 少 **$37.58**，未过预注册的
  **$2,533.84** 绝对额门槛。
- 不能只看 edge 晋级：目标比较的核心是绝对收益与容量；base5 仍是更强
  候选。按预注册直接 FAIL，不跑 2×、不跑 OOS、不再扫 250/40 等相邻
  值，避免过拟合。
- 正式前向臂不变。新增的 `q_premium_size` 研究参数默认不覆盖，现有
  combined 臂行为完全不变。

证据：`q3tier_b5_realloc300_30_2026-10-25/`、
`q3tier_b5_realloc300_30_summary_2026-10-25.json`、
`prereg_combined_q3tier_b5_realloc300_30_low_s300_c1000_lowfirst_2026-10-25.json`。
仍 **NO-GO**。

## 463. 目标 sleeve 的时间切分：关键带前后两段都为正，base5 加权 9.42c / 13.59c（2026-10-25 13:3x）

为检验“长期一直盈利”是否只是某一段行情，把 104 个活动窗按
**2026-08-01** 切成 early / late，两段各自做严格 0/1 结算与 10k
city-date event bootstrap：

| sleeve | early edge（CI） | late edge（CI） |
|---|---:|---:|
| low 0.80–0.85 / 24–48h | **+8.83c**（+2.73…+13.88） | **+15.27c**（+9.89…+18.22） |
| q 0.85–0.88 / 3–12h | **+12.93c**（+10.57…+14.03） | **+13.43c**（+13.02…+13.85） |
| q 0.88–0.90 / 3–12h | **+11.36c**（+11.18…+11.55） | **+11.29c**（+11.06…+11.50） |
| q 0.90–0.92 / 3–12h | **+9.31c**（+9.10…+9.53） | **+9.36c**（+9.17…+9.59） |
| q 0.92–0.95 / 3–12h | **+6.79c**（+6.58…+7.01） | **+6.68c**（+6.42…+6.93） |
| low 0.80–0.85 / 12–24h | +6.89c（−1.26…+14.23） | **+3.55c（−18.72…+18.17）** |

- 五个核心 sleeve 在两段都为正；q 0.88–0.92 几乎完全重合，低带
  24–48h 后期更强。**不是单一月份或单一 regime 撑起。**
- low 12–24h 后期跌到 3.55c 且 CI 很宽，继续支持不扩这一带。
- 把两段 band edge 按 base5 实际股数加权：**early 9.42c、
  late 13.59c**，两段都高于目标 7.63c。时间外推风险明显下降，但这
  仍是目标成交选择分布，不是我们的 queue/fill 前向结果。
- 不改 base5/base10/q8892，不新增前向臂。仍 **NO-GO**。

证据：`target_sleeve_temporal_split_2026-10-25.json`、
`q3tier_base5_temporal_prior_2026-10-25.json`。

## 464. 正式 10-23→24 OOS 已自动化：95% 覆盖后自动跑六次回放（2026-10-25 13:4x）

为避免 UMA 在夜间补齐后漏跑正式 OOS，新增 `scripts/oos_watch.py` 和预注册
`prereg_oos_1023_1024_2026-10-25.json`。触发与执行完全冻结：

- cohort `2026-10-24T12:00:00Z` 的全 highest universe 真实 0/1 覆盖
  **≥95%**；
- 窗口 `2026-10-23T12:00:00Z → 2026-10-24T12:00:00Z`，settle cutoff
  `2026-10-27T12:00:00Z`；
- base5/base10/q8892 各跑 **1× 和 2× FIFO**，共六次真共享库存回放；
- 所有参数与现有前向臂一致，不因 OOS 结果调参；完成后写
  `data/research/end_horizon/oos_1023_1024_2026-10-25/done.json`。

运行态：进程 PID **69542**，已用双 fork 脱离父会话并验证存活；每 600s
刷新一次 cutoff 10-24T12Z 的真实结算。启动首轮新增 0，当前覆盖仍为
**353/511 = 69.1%**，watcher 正常等待。单测 **2 passed**。

证据：`scripts/oos_watch.py`、`scripts/test_oos_watch.py`、
`data/research/end_horizon/oos_watch_2026-10-25.log/.pid`（运行文件不提交）。
仍 **NO-GO**。

## 465. base5 5× FIFO 压力：edge 14.03c、8/8，但 120h 折算仅 171 fills，容量风险明确（2026-10-25 13:5x）

对 base5 做深队列压力，只把 FIFO queue multiplier 从 **1× 提到 5×**；
价格带、size、low-first、$7,500/$1,000、300 quotes 和严格 0/1 全部不变：

| 队列 | fills | 股数 | realized | edge | 正窗 | 最差窗 | 120h 线性 fills |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1× | 675 | 21,959.0 | +$2,508.84 | 11.425c | 8/8 | +$108.18 | 421.9 |
| 2× | 464 | 17,931.6 | +$2,176.39 | 12.137c | 8/8 | +$119.51 | 290.0 |
| **4×** | **326** | **13,735.2** | **+$1,819.72** | **13.249c** | **8/8** | **+$76.26** | **203.8** |
| **5×** | **273** | **12,365.0** | **+$1,734.21** | **14.025c** | **8/8** | **+$72.76** | **170.6** |

- 深队列减少成交但提高选择质量：4× 的 120h 折算 **203.8 fills**、5×
  只有 **170.6**；5× 的 edge 比 1× 高 **2.60c**、8/8 正窗不破，最差窗
  仍 +$72.76。这不是策略失效，而是容量失效。
- 预注册 120h gate 要求 **≥200 fills**；4× 只刚好过线，5× 必须 FAIL。
  不得因为 edge 更高就降低 fill 门。真实 FIFO 深度约 **4.1×** 是容量
  生死线；超过后应如实判低容量。
- base5 仍是当前历史/先验最强候选，但它的真实优势必须由前向 fills
  证明；如果真实 queue 接近 5×，就应如实判低容量，而不是改参数。
- 1×/2×/5× 都不改运行臂，也不新增前向臂。仍 **NO-GO**。

证据：`q3tier_base5_queue4_2026-10-25/`、
`q3tier_base5_queue5_2026-10-25/`、
`q3tier_base5_queue_stress_summary_2026-10-25.json`。

## 466. 前向执行确认：base10/q8892 完成真实被动 YES 补腿 + MERGE，逐笔审计 0 违规（2026-10-25 14:0x）

base10 与 q8892 在同一 Miami 条件上出现目标式被动 YES 补腿，并立即完成
MERGE：

| 臂 | YES fills | merge sets | gain | 每组合锁价 |
|---|---:|---:|---:|---:|
| base10 | 9 | 20 | +$0.43 | 2.15c |
| q8892 | 8 | 25 | +$0.53 | 2.12c |

- merge 价格：base10 YES avg 0.0765 + NO avg 0.902；q8892 YES avg
  0.0768 + NO avg 0.902，均低于 $1，锁价方向和 2c min-edge 一致。
- `audit_fills.py` 逐笔结果：base10 **9 fills / 0 violations / 0
  oversize / 0 pair-cap violations**；q8892 **8 / 0 / 0 / 0**。
  `ledger_audit` 同时为 OK。
- 这说明补腿执行链真实可用，且没有把真实 pair 亏损藏进 mark；但样本只有
  45 组合、$0.96，不能据此推断 120h 收益。
- base5 仍无成交；其 0 fills 不能归因于补腿或账本错误。运行参数不变，
  仍 **NO-GO**。

## 467. base5 事件集中度：198 个事件 184 正，top1 17.1%、top5 48.5%，剔除 top5 仍 +$1,293（2026-10-25 14:1x）

把八窗 `event_pnl` 按 city-date 事件跨窗口求和（同一事件不能在相邻窗口
覆盖，必须累加）：

| 指标 | 数值 |
|---|---:|
| 唯一事件 | 198 |
| 正 / 负事件 | **184 / 14** |
| realized | +$2,508.84 |
| 最差事件 | −$163.08 |
| top1 事件占比 | 17.05% |
| top5 事件占比 | 48.45% |
| 剔除 top5 后 | **+$1,293.23** |
| 剔除 top10 后 | **+$792.36** |

- base5 的 top1 低于 30 天 gate 的 25% 上限，历史绝对额也不是单一事件
  撑起；但 top5 接近一半，尾部集中度高于低带单独运行。
- 184/198 个事件为正，负事件只有 14 个，说明收益来自广覆盖而非少数
  彩票；仍需前向 cohort 验证 30 天正 cohort 比例。
- 这是历史风险诊断，不改变 base5/base10/q8892。仍 **NO-GO**。

证据：`q3tier_base5_event_concentration_2026-10-25.json`。

## 468. base5 城市分散度：49 城 44 正，top1/top3/top5 = 14.3/28.9/41.1%（2026-10-25 14:2x）

把 §467 的同一批 city-date 事件按城市聚合：

| 指标 | 数值 |
|---|---:|
| 城市数 | 49 |
| 正 / 负城市 | **44 / 5** |
| 最大城市占比 | 14.34% |
| top3 / top5 城市占比 | **28.88% / 41.09%** |
| 最差城市 | Madrid −$97.48、Chongqing −$93.31、Chengdu −$42.86 |

- 城市集中度明显低于单事件 top5（48.45%），且 44/49 城市为正；这支持
  “全城市分散”而不是按历史最差城市做硬过滤。
- Madrid/Chongqing/Chengdu 的负值都不足总收益 4%，且历史城市过滤已被
  证明会过拟合；继续不设城市黑名单。
- 风险仍是事件尾部 + FIFO 容量，而不是某个固定城市。参数不变，仍
  **NO-GO**。

证据：`q3tier_base5_city_concentration_2026-10-25.json`。

## 469. base5 已完成 OOS 的事件集中度：方向为正，但 top 事件占近半（2026-10-25 14:3x）

对两个已完成、100% 真实结算的 base5 OOS 窗做事件归因：

| OOS 窗 | 队列 | fills | realized | 事件 | 正/负 | top 事件占比 | 剔除 top 后 |
|---|---|---:|---:|---:|---:|---:|---:|
| 10-13 | 1× | 23 | +$156.52 | 10 | 7/3 | **49.76%** | **+$78.64** |
| 10-13 | 2× | 16 | +$155.12 | 8 | 6/2 | 47.82% | +$80.94 |
| 10-22 | 1× | 34 | +$35.58 | 9 | **9/0** | **52.97%** | **+$16.73** |
| 10-22 | 2× | 20 | +$22.43 | 7 | **7/0** | 67.61% | +$7.26 |

- 两个窗口方向都为正，10-22 的所有事件都为正；但 top 事件接近一半，
  10-13 还有 3 个负事件。剔除 top 后仍为正，说明不是单一事件完全撑起，
  但绝对额很小，统计力不足。
- 10-22 2× 更集中（67.6%）且只剩 `+$22.43`，不能把 2× 结果当作稳健
  容量证明。
- 结论：已完成 OOS 是方向性支持，不是强独立验证；继续等 10-23→24
  自动 OOS 和 120h 真实前向。参数不变，仍 **NO-GO**。

证据：`q3tier_base5_oos_event_concentration_2026-10-25.json`。

## 470. base5 价带 × 单笔规模审计：唯一负桶由单一事件造成，不加 size 过滤（2026-10-25 12:3x CST）

上一轮 `size × price band` 审计存在循环解包 bug：`for band, _, _` 把
价格下界当成 band，结果无效。已修正并落成可复现脚本；对八窗 1× base5
的严格 0/1 结算，排除任何曾收到 YES 成交的条件后，共
**454 fills / 17,853.2 股**。clean-NO 部分为 **+12.25c / +$2,186.93**；
这里不含 pair/merge 收益，base5 总账仍是 **+$2,508.84**。

| 价带 | fills | 股数 | win | edge | PnL |
|---|---:|---:|---:|---:|---:|
| low 0.80–0.85 | 209 | 11,492.5 | 96.1% | **+14.04c** | **+$1,613.67** |
| q 0.85–0.88 | 77 | 1,072.2 | 95.3% | +9.75c | +$104.50 |
| q 0.88–0.90 | 57 | 2,431.3 | 100.0% | +11.33c | +$275.49 |
| q 0.90–0.92 | 90 | 2,288.1 | 97.2% | +6.46c | +$147.73 |
| q 0.92–0.95 | 21 | 569.2 | 100.0% | +8.00c | +$45.54 |

- 唯一负桶是 **q 0.85–0.88 / 5–10 股**：49 fills、268.7 股、81.2%
  win、**−4.53c / −$12.18**；但按 city-date 事件聚合只有 30 个事件，
  **26 正 / 4 负**，最差 Atlanta 10-16 单事件 **−$29.07**。剔除该事件后
  为 **+7.20c / +$16.89**；event bootstrap 95% CI 为
  **−26.75…+12.19c**、P(edge>0)=**38.4%**。这是尾部事件，不是稳定的
  “小单坏桶”。
- q 0.90–0.92 / 50–100 股也偏弱：17 fills、1,068 股、**+3.22c**；
  15 个事件中 14 正，但 Chengdu 10-22 单事件 **−$57.92**，剔除后
  **+9.19c**。同样属于事件集中，不足以支持 size 或 tick 过滤。
- 低带 0.80–0.85 各规模桶全部为正，q 0.88–0.92 各规模桶也全部为正；
  没有稳定的负规模桶。此时加过滤只会拟合单一历史损失。
- 结论：**不加 size/tick 过滤、不新增前向臂、不改三只运行臂参数**。
  base5 仍是主候选，但其容量和长期优势只能由真实前向 gate 证明。
  仍 **NO-GO**。

证据：`q3tier_base5_size_band_audit_2026-10-25.json`、
`scripts/fill_size_band_audit.py`、`scripts/test_fill_size_band_audit.py`。

## 471. base5 q improve1 容量实验：fills +250、绝对额 +$10，但 edge 10.303c 未过预注册门槛（2026-10-25 12:4x CST）

针对 4×/5× FIFO 容量风险，预注册一个只改 q sleeve 的 1-tick 价格改进
实验：`Q_CFG.improve 0 -> 1`，低带保持 join touch，其余 base5 参数完全
不变。八窗 1× 结果：

| 配置 | fills | 买入 | 股数 | realized | edge | 正窗 | 最差窗 | maxinv |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| base5 | 675 | $18,310 | 21,959 | **+$2,508.84** | **11.425c** | 8/8 | +$108.18 | $2,988 |
| q improve1 | **925** | $20,013 | 24,449 | **+$2,519.08** | **10.303c** | **8/8** | **+$120.06** | **$3,144** |

- fills **+250**、realized **+$10.24**、最差窗改善 **+$11.88**，但 unit
  edge 从 **11.425c 降到 10.303c（−1.122c）**，低于预注册的 **10.5c**。
  按预注册判 **FAIL**，不能因为绝对额略高就改判。
- 归因明确：低带逐笔完全相同（209 个 clean NO / 11,784.8 股），增量全部
  来自 q 腿；q 0.92 报 0.921 会被 `q_max_leg=0.92` 拒绝，且 0.899→0.900
  可能跨过 premium 档位。q 腿多出来的成交把整体 edge 稀释。
- 这是“用 edge 换容量”的失败，不是亏损或执行 bug。由于 1× 已失败，按
  预注册不再跑 2×/4×/5×，不再扫相邻 tick/阈值，也不启动新前向臂。
- `combined_shadow` / `combined_historical_replay` 新增的
  `q_improve`、`low_improve` 默认均为空，现有 base5/base10/q8892 行为
  完全不变。

证据：`prereg_base5_qimprove1_low_join_2026-10-25.json`、
`q3tier_base5_qimprove1_summary_2026-10-25.json`、
`q3tier_base5_qimprove1_2026-10-25/`（运行文件不提交）。仍 **NO-GO**。

## 472. base5 30 天风险压力：回撤尾部可接受，但 30 天 edge 跌破 4c 的概率约 19%（2026-10-25 12:5x CST）

base5 八窗只有 8 天且 **8/8 全正**，直接对 8 天做事件 bootstrap 会得到
近乎零回撤（maxDD p05 仅 −$173），明显低估 regime 风险，不能作为长期
证据。改用它山之石：目标地址 **6 个月 clean single-leg NO 严格 0/1**
按价带聚合，再把每个价带按 base5 实际 clean-NO 股数/天缩放；同日跨带
保留相关性，目标当天该带无记录则 edge=0，20k 次 30 天 day-block
bootstrap。资本固定 **$7,500**，25% 硬回撤线为 **$1,875**。

| 价带 | 条件 | 活跃日 | 目标 edge | 负日 | base5 股/天 |
|---|---:|---:|---:|---:|---:|
| low 0.80–0.85 | 575 | 95 | +5.97c | 18 | 1,436.6 |
| q 0.85–0.90 | 726 | 99 | +8.85c | 8 | 437.9 |
| q 0.90–0.95 | 887 | 106 | +6.11c | 6 | 357.2 |

147 个组合交易日，日均 P&L **+$121.07**、中位 **+$99.28**，其中 17 天
为负。30 天 bootstrap：

| 指标 | 中位 | p05 | p01 | 最差 |
|---|---:|---:|---:|---:|
| 利润 | **+$3,705** | **+$1,621** | +$657 | −$1,974 |
| maxDD | −$559 | **−$1,323** | −$1,851 | −$3,394 |
| 30d edge | **5.53c** | **2.42c** | 0.98c | −2.95c |

- 30 天负利润概率 **0.29%**；maxDD 超过 25% 资本的概率 **0.93%**、
  超过 50% 的概率 **0%**。以“爆仓/致命回撤”看，尾部尚可。
- 但 30 天 unit edge 低于 **4.0c** 的概率 **19.2%**、低于 120h gate
  的 3.83c 概率 **16.9%**；历史滚动 30 天 edge 中位 **4.89c**、p05
  **3.17c**、最差 **2.55c**。**真正的长期风险是 edge 衰减，不是一次
  大回撤。**
- 这与 base5 八窗 **11.425c / +$2,508.84** 不矛盾：八窗是强行情，
  长期目标先验只有 **5.97–8.85c/价带**，30 天路径会显著稀释。不能把
  八窗收益线性外推到 30 天，也不能因为 120h 可能通过就放大仓位。
- 该模型仍是压力测试：目标价带 edge 不是 24–48h/3–12h 的精确 sleeve，
  缺失日按 0 edge，股数/天固定，且未模拟未平仓 mark-to-market 回撤。
  因此不能当收益预测或 PASS 证据；只用于资金规模和 30 天门预判。
- **决策：** 不改 base5/base10/q8892，不新增前向臂，不提高资金。
  继续等真实 120h/30d gate；30 天门仍按 unit≥4c、正 cohort≥55%、
  top-event≤25% 原样执行。仍 **NO-GO**。

证据：`base5_30d_event_risk_2026-10-25.json`（八窗 in-sample 对照，明确
过乐观）、`base5_30d_target_prior_risk_2026-10-25.json`、
`scripts/base5_event_risk.py`、`scripts/base5_target_prior_risk.py` 及测试。

## 473. 目标 sleeve 逐月稳定性：所有已采样月份为正，low 6/6、最差月 5.29c（2026-10-25 13:0x CST）

用扩样后的 **104 个活动窗**，把五个核心 sleeve 按自然月拆开，严格 0/1
结算：

| sleeve | 总 edge | 覆盖月 | 负月 | 最差月 edge |
|---|---:|---:|---:|---:|
| low 0.80–0.85 / 24–48h | +9.61c | **6** | **0** | **+5.29c** |
| q 0.85–0.88 / 3–12h | +13.02c | 3 | 0 | +12.93c |
| q 0.88–0.90 / 3–12h | +11.35c | 3 | 0 | +11.20c |
| q 0.90–0.92 / 3–12h | +9.33c | 4 | 0 | +8.40c |
| q 0.92–0.95 / 3–12h | +6.71c | 4 | 0 | +6.49c |

- 目标长期 edge 不是单月行情：low 24–48h 的 **6 个自然月全部为正**，
  最差 2026-06 仍有 **5.29c**；四个 q sleeve 的所有已采样月份也全为正。
- 局限也很明确：q sleeve 只有 **3–4 个月**的稀疏活动窗覆盖，不能声称
  已完成 6 个月连续验证；活动文件是采样而非完整逐笔，月度 edge 仍可能
  受窗口选择影响。
- 与 §472 的 30 天压力结合：长期均值方向为正，但 30 天路径仍有约
  **19.2%** 概率低于 4c。**长期正 edge 与短期 gate 风险可以同时存在**，
  不能用一个月的正收益替代 30 天真实结算。
- 决策不变：不改 base5/base10/q8892、不新增臂、不放大资金；继续等
  120h/30d 真实前向。仍 **NO-GO**。

证据：`base5_target_sleeve_monthly_2026-10-25.json`、
`target_sleeve_prior_expanded_2026-10-25.json`。

## 474. Live FIFO 校准：q200/d100 的真实成交率约等于历史 1.9–2.0× 队列，不是 4–5×（2026-10-25 13:0x CST）

为了不让 raw fills/hour 被行情活跃度误导，用**同一 5,954 条件 allow-list**
和 `gt.jsonl` 的 highest print tape 做归一化：历史 q200 cap100 ym0 八窗
vs 前向 q200/d100 的官方起点后成交。fill 事件按 `print_ts` 过滤，排除
起点前建仓。

| 口径 | 时间 | fills | matched prints | fills/100 prints | fills/h | implied queue |
|---|---:|---:|---:|---:|---:|---:|
| 历史 q200 cap100 ym0 | 192h | 3,704 | 451,924 | **0.820** | 19.29 | 1.00× |
| live q200 | 26.75h | 187 | 43,326 | **0.432** | 6.99 | **1.90×** |
| live d100 | 25.29h | 167 | 40,791 | **0.409** | 6.60 | **2.00×** |

- 两个独立前向臂都指向 **约 2× FIFO**，彼此一致；不是 4× 或 5×。
  live matched print 速率约 1,620/h、历史约 2,354/h，所以必须先按 print
  归一化；原始 fills/h 直接比会高估容量损失。
- 对 base5：2× 历史回放为 **464 fills / 192h = 290 fills/120h**，明显高于
  200-fill 门；4× 为 **203.8/120h**，只勉强过线；5× 的 170.6 很可能
  过于悲观。**容量不再是第一失败模式，30 天 edge 仍是。**
- 校准边界必须说清：这是 q200/d100 的 fill 事件率，不是结算 P&L；低带
  24–48h 的 queue 没有直接校准；26 小时是一个 regime，不能外推 30 天。
  live q200/d100 当前 realized 仍为负，但未到 120h，不是策略定论。
- 决策：不改 base5/base10/q8892、不新增臂、不降低任何 gate。继续用真实
  base5 fills 和 120h/30d gate 裁决。仍 **NO-GO**。

证据：`live_fill_calibration_2026-10-25.json`、
`scripts/live_fill_calibration.py`、`scripts/test_live_fill_calibration.py`。

## 475. 精确 sleeve 30 天风险：P(<4c)=4.3%，但宽价带保守界仍为 19.2%（2026-10-25 13:1x CST）

§472 的宽价带模型用的是目标完整 closed book，覆盖 147 个日期，但把
24–48h 低带和 3–12h q 腿混在宽价带里，偏保守。这里改用目标 **104 个
活动窗**，按精确 sleeve 聚合，并把每个 sleeve 的 P&L 按市场 end date
归日；目标当天该 sleeve 无成交则 edge=0，按 base5 clean-NO 股数/天缩放，
20k 次 30 天 day-block bootstrap：

| sleeve | fills | 目标 edge | 活跃日 | 负日 | base5 股/天 |
|---|---:|---:|---:|---:|---:|
| low 0.80–0.85 / 24–48h | 762 | +9.61c | 49 | 4 | 1,436.6 |
| q 0.85–0.88 / 3–12h | 124 | +13.02c | 15 | 0 | 134.0 |
| q 0.88–0.90 / 3–12h | 88 | +11.35c | 17 | 0 | 303.9 |
| q 0.90–0.92 / 3–12h | 97 | +9.33c | 17 | 0 | 286.0 |
| q 0.92–0.95 / 3–12h | 250 | +6.71c | 25 | 0 | 71.2 |

组合只有 **67 个活跃日期**，日均 P&L **+$154.44**、中位 **+$237.62**、
3 天为负。30 天 bootstrap：

| 指标 | 中位 | p05 | p01 | 最差 |
|---|---:|---:|---:|---:|
| 利润 | **+$4,731** | **+$2,785** | +$1,799 | −$1,168 |
| maxDD | −$384 | **−$1,066** | −$1,787 | −$3,409 |
| 30d edge | **7.07c** | **4.16c** | 2.69c | −1.75c |

- 30 天负利润概率 **0.05%**、25% 资本回撤概率 **0.35%**；30 天 edge
  低于 4c 的概率 **4.3%**、低于 3.83c 的概率 **3.6%**。历史滚动 30 天
  edge 中位 **6.84c**、p05 **4.96c**、最差 **4.96c**（只有 38 个窗口）。
- 与 §472 宽价带模型的 **19.2%** 相比，这是明显更乐观的下界；差异来自
  精确 sleeve edge 更高、活跃日期更少。**真实长期风险应在 4–19% 之间**，
  不能只引用 4.3% 来放松 30 天门。
- 主要缺口没有消失：活动窗是稀疏采样，sleeve edge 可能有选择偏差，
  67 个活跃日远少于完整 6 个月账本；缺失 sleeve-day 按 0 处理，股数/
  天固定，且未模拟盘中 mark-to-market。它不是收益预测，也不能替代
  30 天真实结算。
- 决策不变：不改 base5/base10/q8892、不新增臂、不放宽 4c/正 cohort/
  top-event 门槛。继续等 120h/30d 真实前向。仍 **NO-GO**。

证据：`base5_30d_sleeve_risk_2026-10-25.json`、
`scripts/base5_sleeve_risk.py`、`scripts/test_base5_sleeve_risk.py`；
对照 `base5_30d_target_prior_risk_2026-10-25.json`（§472）。

## 476. base5 早期成交节奏：首笔中位 5.6h，1.5h 零成交是正常状态（2026-10-25 13:2x CST）

用 base5 的八个固定 1× 窗，按 fill timestamp 相对窗口起点统计累计成交：

| 窗口年龄 | 平均 fills | 中位 | p25–p75 |
|---:|---:|---:|---:|
| 1.5h | **0** | 0 | 0–0 |
| 3h | 0.5 | 0 | 0–0 |
| 6h | **1.9** | 1 | 0–3 |
| 9h | **4.6** | 5 | 3–6 |
| 12h | **11.1** | 8.5 | 4–10 |
| 24h | **84.4** | 79.5 | 67–88 |

- 八窗首笔成交时点为 **1.55–10.03h**，中位 **5.60h**。base5 同时含
  24–48h 低带和 3–12h q 腿，早期只有少量市场进入可报价窗口，成交自然
  集中在 12h 后。
- live base5 在运行 1.5h 时仍 **0 fills**，与历史完全一致；不能把
  warm-up 当失败，也不能因此重启或改参数。6h 平均约 2 fills、9h 约 5、
  12h 约 11 是更合理的早期检查点。
- 这项统计也提醒 120h gate 不能用“早期 fills 少”线性外推；真正的
  fill 容量要等完整 120h，且 live FIFO 校准约 2×（§474）。
- 决策不变：base5/base10/q8892 参数不动，继续实时观察。仍 **NO-GO**。

证据：`base5_fill_timing_2026-10-25.json`、八窗
`q3tier_base5_2026-10-25/q1/*.json`。

## 477. 连续 120h 回放：2× FIFO 四窗都过 200 fills，但 maxinv 已贴近 $7,500 上限（2026-10-25 13:3x CST）

此前八窗是逐 24h 重置库存，可能低估连续持仓。这里用 base5 原参数、严格
0/1、共享库存，**不重置库存**跑四个重叠的 5 天（120h）窗口；队列乘数
取 live 校准的 **2×**：

| 窗口 | fills | 买入 | realized | edge | 未决成本 | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10-14→19 | **255** | $7,348 | **+$1,225** | **+13.86c** | $0 | $7,199 | $970 |
| 10-15→20 | **251** | $7,259 | **+$1,043** | +12.02c | $0 | $7,108 | $458 |
| 10-16→21 | **266** | $7,508 | **+$1,096** | +12.23c | $0 | **$7,368** | $953 |
| 10-17→22 | **235** | $7,249 | **+$896** | +10.34c | $63 | $7,153 | $953 |

四个重叠窗口不是四个独立样本，只用于路径敏感性；合计 **1,007 fills /
+$4,261 / 12.12c / 4-of-4 正**。另跑 4× 压力单窗：**203 fills /
+$1,126 / 13.78c / maxinv $6,754 / 未决 $0**，刚好过 200-fill 线。

- **容量结论：** live 校准约 2×，对应 235–266 fills/120h；4× 仍有 203，
  但只剩 3 个 fill 的安全垫。fill 门在历史连续路径上可过，但 4× 情形
  不能当作有容量余量。
- **新增风险：** 2× 的 maxinv 为 **$7,108–$7,368**，距 $7,500 cap 只剩
  **$132–$392**。此前八窗 maxinv $4,142 明显低估连续库存；当前第一约束
  已从 fill 深度转为**资金上限**。因此不能加 size、不能把 quote 上限
  当作无限容量。
- **不能直接叫 PASS：** full-settlement realized 使用了 10-27 的 settle
  cutoff，而前向 gate 在 120h 时点很多仓位仍未结算；且未模拟第 120h 的
  eq_mkt/maxDD。历史 4/4 正只能作为“fill/unit 有希望”，不是 gate PASS。
- 决策不变：三只运行臂不改参数、不新增臂、不提高资金；仍以真实 120h
  的 fills、buy、realized、eq_mkt、coverage、maxDD 为唯一裁决。仍
  **NO-GO**。

证据：`base5_120h_q2_summary_2026-10-25.json`、
`base5_120h_2026-10-25/`（运行文件不提交）。

## 478. 连续 120h 分配 A/B：low-first 仍优于 q-first，保留原臂（2026-10-25 13:4x CST）

在连续 120h 且 exposure cap 接近绑定的场景，分配顺序可能改变结果。
同窗（10-14→19）、同参数、只把 `sleeve_priority` 从 `low-q` 改成
`q-low`，2× FIFO：

| 优先级 | fills | 买入 | realized | edge | maxinv | maxevent |
|---|---:|---:|---:|---:|---:|---:|
| **low-first** | **255** | $7,348 | **+$1,225.45** | **13.86c** | **$7,199** | $970 |
| q-first | 253 | $7,511 | +$1,174.15 | 13.14c | $7,377 | $970 |

- q-first 少 2 fills、少 **$51.30**、edge 低 **0.72c**，且 maxinv 高
  **$178**；在 cap 只剩 $132–$392 的场景下，这会让资金约束更紧。
- 八窗历史也显示 low-first 优于 q-first（例如 q200 的 +$2,344 对
  +$2,174）。本次连续 120h 复核方向一致。
- **决策：保留 low-first，不改运行臂、不新增 q-first 臂。** 这是单窗
  路径敏感性，不是新的前向 PASS；仍以真实 gate 为准。仍 **NO-GO**。

证据：`base5_120h_priority_ab_2026-10-25.json`。

## 479. 资本敏感性：$10k 比 $7.5k 多 22.7% 绝对收益，但不降低百分比风险（2026-10-25 13:5x CST）

同四个连续 120h 窗、同 base5 参数、同 2× FIFO，只把 exposure cap 从
$7,500 提到 $10,000（full-settlement cutoff 仍为 10-27）：

| cap | fills | 买入 | realized | edge | maxinv | 正窗 |
|---|---:|---:|---:|---:|---:|---:|
| $7,500 | 1,007 | $29,364 | **+$4,261** | 12.12c | $7,368 | 4/4 |
| $10,000 | **1,143** | $35,176 | **+$5,226** | **12.47c** | $9,208 | 4/4 |
| 差额 | +136 | +$5,812 | **+$965（22.7%）** | +0.34c | +$1,841 | — |

- $7.5k 的库存上限在 2× 下接近绑定，放宽到 $10k 确实多捕获了成交和收益；
  但这是**绝对收益放大**，不是百分比风险改善。若仓位和 P&L 近似线性放大，
  30 天最大回撤占资本的比例不会因账户变大而自动下降。
- 当前 30 天精确 sleeve 压力的 p05 回撤约 14.2%、p01 约 23.8%，已经在
  25% 门附近；不能把 $10k 当作“更安全”。更大的账户只适合在明确接受
  更大绝对回撤后讨论。
- 这是重叠窗口的路径敏感性，且是 full-settlement，不是第 120h 的
  `eq_mkt/maxDD`；不能据此改运行臂或授权资金。
- 决策：**$7,500 继续作为研究 cap；不新增 $10k 臂、不上调运行参数。**
  等真实 120h/30d gate 通过后再讨论账户规模。仍 **NO-GO**。

证据：`base5_120h_capital_sensitivity_2026-10-25.json`。

## 480. OOS 触发条件修正：10-23→24 必须等 10-24 与 10-25 两个 cohort 都到 95%（2026-10-25 13:2x CST）

审计发现 `oos_watch.py` 原先只检查 `2026-10-24T12:00:00Z` 一个 cohort 的
覆盖率。低带 sleeve 是 **24–48h**，在 10-23 12Z→10-24 12Z 的整个窗口内都
可能买入 48h 后到期的市场，因此其最后结算 cohort 可以达到
**2026-10-25T12:00:00Z**。只看 10-24 就写 `done.json`，可能把尚未结算的
低带仓位当成完成样本。

- 这不是假想风险：10-22→23 的旧组合 OOS 中，低带当时仍有 **$965.01**
  未决成本，严格区间为 **−$1,033.79…+$143.07**；10-24 cohort 当时只有
  33.5% 覆盖。q 腿可以靠 max-end 单独结算，低带不能。
- 修正为 10-24、10-25 两个 highest universe cohort **各自 ≥95%** 才触发；
  缺少任一 cohort 都 fail closed。结算刷新 cutoff 同步改为 10-25T12Z。
- 预注册文件增加 amendment，明确修正发生在任何回放结果产生之前；回放
  参数、窗口、1×/2× 和六个 arm 均未变化。
- 当前覆盖：10-24 **397/511 = 77.7%**，10-25 **0/518 = 0.0%**，因此
  正式 OOS 继续锁定，不会提前运行。
- 这是数据完整性修正，不是策略调参。base5/base10/q8892 和所有前向 gate
  不变；仍 **NO-GO**。

证据：`scripts/oos_watch.py`、`scripts/test_oos_watch.py`、
`data/research/end_horizon/prereg_oos_1023_1024_2026-10-25.json`；
10-22 未决对照 `combined_q200h2ym0vol25_low_h2_s100_oos_10-22_refresh_2026-10-25.json`。

## 481. Gate 时点回放：base5 在 2× 下四窗全过数值门，4× 只剩 1/4 过 200-fill（2026-10-25 13:4x CST）

§477 的 120h 回放把 settle cutoff 放在 10-27，属于“全结算”口径；正式
gate 在窗口终点只能使用当时已经真实 0/1 的仓位，并用 `eq_mkt` 标记未决
库存。为消除这个未来结算高估，给 `pair_shadow_replay.py` 增加逐周期
`eq_mkt`、maxDD、gate 同口径 coverage / due-open / future-open 统计，并把
四个 120h 窗的 settle cutoff 改到**各自窗口终点**，其余 base5 参数和 2×
FIFO 不变。

| 窗 | fills | realized | eq_mkt 终点 | maxDD | maxDD/cap | unit | 未来到期成本 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10-14→19 | 255 | +$1,179.60 | +$1,160.78 | $715.81 | 9.5% | 13.34c | $197 |
| 10-15→20 | 251 | +$1,027.01 | +$941.81 | $252.90 | 3.4% | 11.83c | $280 |
| 10-16→21 | 266 | +$1,017.81 | +$1,001.55 | $404.61 | 5.4% | 11.36c | $350 |
| 10-17→22 | 235 | +$918.01 | +$881.10 | $450.93 | 6.0% | 10.60c | $1,003 |
| **合计** | **1,007** | **+$4,142.43** | **+$3,985.24** | **$715.81** | **9.5%** | **11.79c** | — |

- 与 §477 全结算 **+$4,260.85** 相比，只少了 **$118.42**。说明此前
  “全结算高估”在这些路径上没有改变量级；2× 下四个窗的 fills、buy、
  realized、eq_mkt、maxDD、coverage、unit 检查全部过线（coverage 的
  caveat 见下）。
- 4× FIFO 只改队列乘数：fills 依次为 **203 / 197 / 199 / 168**，只有首窗
  过 200-fill，**1/4 通过**。其 realized 仍为 +$1,102 / +$980 / +$846 /
  +$732，unit 13.49 / 12.51 / 11.38 / 10.28c，maxDD 9.5%–5.7%。这是
  **容量失败，不是 edge 失败**。
- live q200/d100 校准约 **2×**；低带队列仍未直接校准。因此正式 120h
  的真实 fills 仍是决定性变量，不能用这次 2× 回放替代前向 gate。
- **重要 caveat：** 历史 `settled_cache` 只有最终 0/1，没有 UMA 决议时间。
  这次把 end≤窗口终点的市场视为在 gate 时点已结算，仍比真实前向乐观；
  gate 同口径 coverage 在回放中因此是 1.0，不能当成实盘覆盖证据。eq_mkt
  使用 30s 最新盘口，缺盘口回退 0.5 mid；重叠窗也不是独立样本。
- 决策：base5/base10/q8892 参数、$7,500 cap、200-fill/3.83c/95% 门槛全部
  不变。继续等真实 120h；仍 **NO-GO**。

证据：`base5_120h_gate_2026-10-25/summary.json` 与四个 2×/4×窗口 JSON；
引擎新增字段在 `scripts/pair_shadow_replay.py`，回归测试
`scripts/test_pair_replay_queue.py`。

## 482. Gate 时点 A/B：三臂都过四窗数值门，base5 不再唯一领先（2026-10-25 13:5x CST）

同一 gate-horizon 120h 回放（settle cutoff = 窗口终点、2× FIFO、同低带、
同 $7,500/$1,000/300 条件），只改变 q sleeve：

| 臂 | fills | 买入 | realized | eq_mkt 终点 | unit | 最差 maxDD | 四窗过线 |
|---|---:|---:|---:|---:|---:|---:|---:|
| base5 | 1,007 | $29,364 | +$4,142.43 | +$3,985.24 | 11.787c | $715.81 | **4/4** |
| base10 | **1,041** | $29,576 | **+$4,168.21** | **+$4,000.42** | 11.675c | $716.84 | **4/4** |
| q8892 | 882 | $29,661 | **+$4,222.78** | **+$4,065.59** | 11.704c | **$696.52** | **4/4** |

- 在四个窗口的 gate 时点口径下，base5 没有延续八窗 full-settlement 的
  小幅领先：base10 多 **34 fills / +$25.78**；q8892 少 **125 fills**，
  但 realized 多 **$80.35**、eq_mkt 多 **$80.35**，最差 maxDD 低
  **$19.29**。所有差异都远小于单窗利润和重叠窗口的路径波动。
- q8892 的最后一窗只有 **200 fills**，正好卡在门槛；base10 的容量缓冲
  更大。base5 的小尾仓在该 120h 2× 路径上没有转化为绝对优势。
- 因此不能再声称 base5 “在所有口径都优于 base10/q8892”。它仍是强候选，
  但历史 A/B 已不足以区分三臂；**不改任何运行臂、不新增臂、不降低
  200-fill/3.83c 门槛**，由真实 120h gate 决定。
- 同样 caveat：历史无 UMA 决议时间，coverage 仍是乐观值；重叠窗不是
  独立样本；mark/DD 为 30s 盘口近似。

证据：`base5_120h_gate_2026-10-25/summary.json` 的 `arm_ab_2x`，包含
12 个逐臂窗口。仍 **NO-GO**。

## 483. 120h gate 的 coverage 机械风险：UMA 延迟 24h 时四窗只有 74%–87%（2026-10-25 14:0x CST）

接口没有提供官方 UMA 决议时间，因此不能把历史最终 0/1 直接当成“gate
时点已结算”。新增 `coverage_lag_sensitivity()`：对到期仓位按到期时间距
gate 的小时数分桶，计算若最后 L 小时到期的市场尚未决议时，coverage 会
是多少。再把 base5 的四个 120h 窗偏移到实际启动时钟 **03:24:45Z**
（正式 gate 也在同一时刻）运行 2× FIFO：

| 偏移窗 | fills | realized | eq_mkt 终点 | maxDD | unit | 0–12h lag | 24h lag |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10-14→19 | 224 | +$1,062.13 | +$1,078.14 | $683.46 | 12.03c | 100% | **87.1%** |
| 10-15→20 | 246 | +$906.68 | +$802.36 | $205.78 | 10.64c | 100% | **74.4%** |
| 10-16→21 | 246 | +$1,003.94 | +$908.04 | $343.85 | 11.71c | 100% | **85.2%** |
| 10-17→22 | 245 | +$933.15 | +$966.75 | $458.97 | 10.43c | 100% | **87.4%** |

- 四窗的 fills、buy、realized、eq_mkt、maxDD、unit 数值门都过；但若
  UMA 在到期后 24h 才完成，coverage 只有 **74.4%–87.4%**，全部低于
  95%。12h 内完成时仍是 100%。
- 历史 cohort 真实曲线支持延迟不是 0–12h：10-24 cohort 在到期后
  **15.5h 只有 69.1%**；10-23 cohort 在 **21.8h 为 90.8%**，直到约
  **34h 才 97.8%**。因此正式 120h gate 很可能**因 coverage 失败，
  而不是因 edge 失败**。
- 这不是放松 95% 门的理由，也不是调参信号。不能为了 gate 故意停止
  最后 15–24h 开仓（那会改变策略并属于 gate gaming）。所有运行臂和
  门槛保持不变。
- 含义：**30 天 gate 才是第一个 UMA 延迟不再主导的检查点**；120h
  结果即使 coverage FAIL，也必须如实记录为结算延迟/数据可用性失败，
  不能改写成 edge 失败或 PASS。

证据：`base5_120h_gate_2026-10-25/summary.json` 的
`offset_windows_gate_time` 与 `coverage_risk`；历史 cohort 曲线来自
`cohort_coverage_2026-10-24T1445Z.json`、`...T2200Z.json`。仍 **NO-GO**。

## 484. 30 天精确 sleeve 风险 A/B：三臂基本打平，q8892 edge 略高、base10 回撤略低（2026-10-25 14:1x CST）

120h 很可能因 UMA coverage 机械失败，因此 30d 是第一项真正可判定的门。
把三臂八窗 clean-NO 权重统一到同样的每日股数 **2,231.65 股/天**，再用
目标 104 个活动窗的精确 sleeve 严格 0/1 做 20k 日块 bootstrap：

| 臂 | edge 中位 | edge p05 | P(<4c) | P(<3.83c) | maxDD p05 | 利润 p05 |
|---|---:|---:|---:|---:|---:|---:|
| base5 | 7.236c | 4.207c | 4.11% | 3.47% | −$1,121.56 | +$2,816.82 |
| base10 | 7.175c | 4.190c | 4.20% | 3.51% | **−$1,102.54** | +$2,805.24 |
| q8892 | **7.304c** | **4.233c** | **4.04%** | **3.44%** | −$1,145.14 | **+$2,833.94** |

- q8892 的 edge/命中率略好，base10 的 p05 回撤略低；差异只有
  **0.1–0.6c / $20–$40 / 0.1–0.2 个百分点**，远小于稀疏 sleeve 先验的
  模型误差。三臂没有可执行的胜负。
- 该结果仍是精确 sleeve 的乐观边界；宽价带 6 个月压力仍是
  **P(<4c)=19.2%**。不能取 4.0% 当真实风险，也不能用这次 A/B 换臂。
- 决策：base5/base10/q8892 全部保留，参数和 30d 门槛不动。30d 真实
  forward 仍是唯一裁决。仍 **NO-GO**。

证据：`base5_30d_arm_ab_risk_2026-10-25/summary.json`、三份
`risk_*.json` 与 `weights_*.json`。

## 485. Gate 自动执行器：120h/30d 到期不再依赖人工盯表（2026-10-25 14:0x CST）

现有 `forward_h12_gate.py` 已覆盖 26 只运行臂并带终端 marker，但之前没有
常驻进程在到期时调用它。新增 `scripts/gate_watch.py`：每 10 分钟执行一次
冻结的 gate runner；已判定的 PASS/FAIL marker 自动跳过，不会重复跑或改
参数。当前已用 `--once` 验证：所有臂 `due=none`，rc=0。

它只负责**按时执行**，不改变任何门槛；120h 的 coverage 机械风险仍按
§483 记录。日志 `logs_gate_watch.txt`、PID 文件
`data/forward_h12/gate_watch.pid`（运行文件不提交）。仍 **NO-GO**。

## 486. 低带 live FIFO 校准：1.41–1.68×，比 q 的 1.9–2.0× 更浅（2026-10-25 14:0x CST）

此前 base5 的 2× 容量主要来自 q200/d100 校准，低带 24–48h 没有直接
队列证据。用三个独立低带影子臂与各自的 8 窗低带回放做同口径
`fills / highest-temperature allow-list prints` 比较：

| 低带 live 臂 | 实盘 fills | live prints | 历史 fills/print | implied queue |
|---|---:|---:|---:|---:|
| h2 size20 | 12 | 12,254 | 622 / 451,924 | **1.405×** |
| h2 size30 | 10 | 11,979 | 629 / 451,924 | **1.667×** |
| h2 size100 | 10 | 11,722 | 646 / 451,924 | **1.676×** |

- 三个 size 的方向一致：低带 live 队列约 **1.4–1.7×**，明显浅于 q200
  **1.90×** / d100 **2.00×**。这与“低带 24–48h 盘口更薄、但成交频率也
  更低”的机制一致。
- 因此 **2× 对 base5 低带仍是保守基准**；4× 应视为尾部压力，而不是
  常规假设。此前 4× 三窗 fill 失败不能直接判死刑。
- 样本只有 **32 个 live low fills / 35,955 prints**，历史低带臂的 size/
  hedge 与 base5 low size300 不完全一致，不能把它当成 size300 的直接
  校准。它不改变 200-fill、95% coverage 或 3.83c gate。
- 决策：不改 base5/base10/q8892、不新增臂、不降低门槛。继续用真实
  base5 fills 和正式 gate 裁决。仍 **NO-GO**。

证据：`low_live_fill_calibration_2026-10-25.json`；对照
`live_fill_calibration_2026-10-25.json`。

## 487. Live-equivalent print dedup：真实影子盘是保守下界，120h 200-fill 门 base5/base10 均 3/4、q8892 0/4（2026-10-25 14:1x CST）

同窗对照暴露了此前 120h 回放的一个口径问题：研究回放按每条 print 计成交，
而真实 `shadow.process_prints` 对同一 `(print_ts, condition)` 只处理一次，
避免把一笔扫多个价位的 taker 单重复计数。二者不是谁“错”，而是**上界/下界**。
为把两者放在同一把尺子上，给研究回放新增 `--print-dedup-ts-cond`：默认关闭，
不改变任何历史结果；开启后采用与 live 相同的 `(print_ts, condition)` guard。

**同窗验证（2026-10-25 启动窗，回放截止 06:05Z，live 读取到 06:08Z）：**

| 臂 | live fills / 股数 | dedup 2× fills / 股数 | raw 2× fills / 股数 | 成交条件重合 |
|---|---:|---:|---:|---:|
| base5 | 1 / 20.2 | 1 / 10.2 | 1 / 5.0 | **1/1** |
| base10 | 11 / 214.3 | 9 / 180.9 | 14 / 493.9 | **6/6** |
| q8892 | 10 / 209.9 | 8 / 175.9 | 12 / 478.9 | **5/5** |

- 三臂的条件级重合都是 100%：dedup 回放选中了与 live 相同的 condition/leg，
  只是同一条件下的成交笔数与股数不同。因此这不是“回放选错市场”，而是
  **同一秒多笔 print / 多个价位如何计数**的边界。
- live 的 `(ts, cond)` guard 会把同一秒同条件的多条 print 合并，通常给出
  **保守下界**；raw 2× 按每条 print 计，给出**乐观上界**。真实执行在两者
  之间；不能用任一单边替代正式前向 gate。

**把 dedup 口径用于四窗 120h（仍是 2× FIFO、$7.5K/$1K、300 quotes、low-first）：**

| 臂 | 四窗 fills | 合计 realized | 合计 eq_mkt | unit | 最差 maxDD | 过 200-fill 窗 |
|---|---:|---:|---:|---:|---:|---:|
| base5 | **216 / 220 / 217 / 180** | +$3,391.76 | +$3,214.87 | 11.69c | $295.13 | **3/4** |
| base10 | **218 / 226 / 222 / 186** | **+$3,406.32** | **+$3,229.43** | 11.53c | **$294.36** | **3/4** |
| q8892 | **187 / 187 / 172 / 149** | +$3,356.87 | +$3,179.98 | 11.58c | $294.79 | **0/4** |

- 原始 per-print 2× 四窗为 base5 **255/251/266/235**、base10 **约 4/4**、
  q8892 **4/4**；改用 live-equivalent dedup 后，**第四窗对所有臂都跌破
  200**，q8892 四窗全部跌破。此前的 4/4 是乐观上界，不能当成形式 gate
  已通过。
- base10 的容量缓冲最好（四窗均值 **213**，最低 186），base5 次之（均值
  **208.25**，最低 180），q8892 最弱（均值 **173.75**，最低 149）。但三者
  的 P&L/回撤差异仍很小，不能据此宣布 base10 胜出；只能说明 **200-fill
  门在保守口径下有明确风险，且 base10 是当前更稳的容量臂**。
- edge 仍为正：dedup 口径下三臂 unit **11.53–11.69c**，最差 maxDD
  **$294–$295（约 3.9% cap）**。因此失败模式是**容量/计数口径**，不是
  edge 转负，也不能因此放宽 200-fill、95% coverage 或 3.83c 门。
- dedup 仍是近似：它会把同一秒内独立的多笔 taker 单也合并为一次，live
  也可能一笔 print 扫多个 rung 而产生多笔 fill。它只用于给 gate 提供
  **上下界**，不能替代真实前向成交。正式 120h/30d gate 仍以臂自己的真实
  events 为准。

**决策：** 不修改 base5/base10/q8892 的任何参数，不重启运行中的臂，不新增
臂；200-fill 门保持 200，120h 若失败按真实容量/覆盖记录。当前 OOS 10-24
coverage 已升到 **79.45%**，10-25 仍 **0%**，继续锁定并等待。仍 **NO-GO**。

证据：`scripts/pair_shadow_replay.py` 的 `print_dedup` 参数、
`scripts/combined_historical_replay.py` 的 `--print-dedup-ts-cond`、
`scripts/test_pair_replay_queue.py`（29 passed）、
`data/research/end_horizon/base5_120h_dedup_ab_2026-10-25/summary.json`。

## 488. Live-equivalent dedup 五臂容量 A/B：q200h2 + low m3 s150 四窗全过 200，base10 3/4，q8892 0/4（2026-10-25 14:2x CST）

§487 的 dedup 口径不只改变了三臂的通过数，也把已在运行、但此前没有按
live-equivalent 口径比较的两只容量臂纳入同一张表。全部是**现有前向臂**，
没有新增参数：

| 臂 | 四窗 fills | 合计 realized | eq_mkt | unit | 最差 maxDD | 最差 maxinv | 过 200 fill |
|---|---:|---:|---:|---:|---:|---:|---:|
| base5 | 216 / 220 / 217 / 180 | +$3,391.76 | +$3,214.87 | 11.69c | $295.13 | $6,476 | 3/4 |
| base10 | 218 / 226 / 222 / 186 | +$3,406.32 | +$3,229.43 | 11.53c | $294.36 | $6,466 | 3/4 |
| q8892 | 187 / 187 / 172 / 149 | +$3,356.87 | +$3,179.98 | 11.58c | $294.79 | $6,271 | 0/4 |
| **q200h2 + low 2c s100** | **298 / 300 / 265 / 261** | +$2,551.95 | +$2,539.73 | 6.70c | $443.12 | $7,479 | **4/4** |
| **q200h2 + low m3 s150** | **279 / 265 / 242 / 275** | **+$3,422.20** | **+$3,410.27** | **9.11c** | $378.44 | $7,432 | **4/4** |

- **q200h2 + low m3 s150 是当前唯一同时满足**：四窗全过 200 fill、每窗
  realized 为正、unit 高于 4c、maxinv 未越过 $7.5K 的现有臂。它比 base10
  多 **$15.88 realized**，但 unit 低 **2.42c**、最差 maxDD 高 **$84**；
  这是用一点回撤换容量，不是无条件的更优。
- **q200h2 + low 2c s100** 的 fills 最高（1,124），但第一窗只赚
  **+$139.77**，unit **6.70c**，最差 maxDD **$443（5.9%）**；它是容量
  备胎，不应因为 4/4 就取代 m3 s150。
- base5/base10 仍是 unit-edge A/B（11.53–11.69c），但第四窗 fill 跌破 200；
  q8892 的 q 带更窄、容量最弱（0/4）。这不是“q8892 亏钱”，而是它的
  fills 无法稳定满足 200 门。
- 所有五臂的最差 maxinv 都在 **$6.27K–$7.48K**，m3 s150/s100 已几乎顶满
  $7.5K cap；因此继续放大 size/仓位没有意义，容量瓶颈是**报价覆盖和成交
  次数**，不是资金不足。**不新增 arm、不调运行中参数、不放宽 200-fill 或
  3.83c 门。**
- 这只说明 m3 s150 是 120h 容量上的领先候选，不等于 30 天 edge 已通过。
  它的 unit 9.11c 低于 base5 的 11.69c，且回撤更大；30d gate 仍要独立
  裁决。四窗重叠、dedup 是保守近似，不能替代真实前向。

**决策：** 保留全部五只运行臂；把 **q200h2 + low m3 s150** 列为下一阶段
容量主候选、base5/base10 保留为 unit-edge 对照、q8892 保留但不再作为
容量依赖。formal 120h/30d 仍是唯一晋级依据。仍 **NO-GO**，不上真钱。

证据：`data/research/end_horizon/combined_120h_dedup_capacity_2026-10-25/summary.json`；
原始同配置回放命令见该目录方法说明；`--print-dedup-ts-cond` 的实现与测试
见 §487。

## 489. m3 s150 队列压力：3× 仍 4/4，4× 为 3/4，容量余量真实但不厚（2026-10-25 14:3x CST）

对 §488 的容量主候选 `q200h2 + low m3 s150` 做同一 dedup 口径的 FIFO
压力，只改 `--queue-mult`：

| 队列 | 四窗 fills | 合计 realized | unit | 最差 maxDD | 最差 maxinv | 过 200-fill |
|---|---:|---:|---:|---:|---:|---:|
| 2× | 279 / 265 / 242 / 275 | +$3,422.20 | 9.11c | $378.44 | $7,432 | **4/4** |
| 3× | 233 / 237 / 237 / 241 | +$3,042.31 | 8.68c | $408.97 | $7,380 | **4/4** |
| 4× | 204 / 206 / 208 / 189 | +$2,683.47 | 8.72c | $404.41 | $6,560 | **3/4** |

- live 校准约 **1.4–2.0×**，所以 3× 仍 4/4 是实质性的容量余量；4× 的
  第四窗 **189** 才跌破 200，且其他三窗也只有 204–208，说明余量不厚，不能
  把 4× 当作正常环境。
- 与 base5 的 4× `1/4` 相比，m3 s150 在 4× 仍 3/4，容量明显更稳；代价是
  unit 从 **11.69c 降到 9.11c（2×）**、最差 maxDD 从 $295 升到 $378。
- 3×/4× 的 realized 仍全为正、unit 仍高于 4c；失败模式仍是 fill 容量，
  不是 edge 转负。因此不改参数、不降 200 门，只把 m3 s150 保留为容量主候选，
  并继续观察真实前向 fills/队列。

证据：`data/research/end_horizon/combined_120h_dedup_capacity_2026-10-25/summary.json`
的 `q200h2_low_m3_s150.queue_stress`；仍 **NO-GO**。

## 490. m3 s150 的 30 天风险：容量胜出，但 P(edge<4c)=12.0%，不能替代 base5（2026-10-25 14:3x CST）

120h 容量主候选 m3 s150 的 q sleeve 包含大量 **0.92–0.95** 权重；这正是
长期 edge 最脆弱的带。用现有 8 个 24h `fullq + low m3 s150` 回放生成
clean-NO sleeve 权重，再套目标 104 个活动窗的严格 0/1 band edge，做 20k
日块 bootstrap（总股数统一 2,231.65/天）：

| 指标 | base5 | **m3 s150** |
|---|---:|---:|
| edge 中位 | **7.236c** | 5.430c |
| edge p05 | **4.207c** | 3.392c |
| P(edge<4c) | **4.11%** | **12.04%** |
| P(edge<3.83c) | **3.47%** | **9.71%** |
| maxDD p05 | −$1,122 | **−$668** |
| 30d 利润中位 | +$4,844 | +$3,636 |

- m3 s150 的权重里 q **0.92–0.95** 有 **4,313 股（8 天）**，而 base5 只有
  **593 股**；这换来 120h 的 200-fill 容量，但把 30 天 unit edge 的分布
  明显拉低。它的 P(edge<4c) **约 3 倍于 base5**。
- maxDD p05 反而更低（−$668 vs −$1,122），说明风险不是“回撤更大”，而是
  **长期单位 edge 更容易跌破 4c**；30d gate 的 unit 门是主风险。
- 这解释了为什么不能把 120h 容量胜出直接当成“策略更好”：base5 是
  unit-edge 主候选，m3 s150 是容量主候选，两者必须在同一 30d gate 下
  分别裁决。仍不新增臂、不改运行参数、不放宽 4c/3.83c 门。
- caveat 不变：这是目标先验压力，不是收益预测；宽价带 6 个月压力仍约
  **19.2%**，m3 s150 的 12.0% 在乐观/保守边界之间。正式 30d 前向仍是唯一
  晋级依据。

证据：`data/research/end_horizon/combined_120h_dedup_capacity_2026-10-25/m3s150_30d_risk.json`
与同目录 `weights_m3s150.json`；对照 base5 的
`base5_30d_arm_ab_risk_2026-10-25/summary.json`。仍 **NO-GO**。

> **口径修正（2026-10-25 15:1x）：** 本节的 **12.04%** 是三宽带压力；
> 与 base5 的精确 sleeve 4.11% 不可直接比较。精确 sleeve 重算为
> **9.005%**。详见 §494。

## 491. 混合臂 base5 q + low s150：unit edge 保住，但第四窗仍 182 fills，容量线关闭（2026-10-25 14:4x CST）

§490 显示 m3 s150 的 30d 风险来自 q 0.92–0.95，因此测试一个机制明确的
混合：保留 base5 的 q 0.85–0.92 分层（base5/fav200/premium67），只把低带
改为 **m3/s150**，事件 cap **$500**；再做 low-first 与 q-first 两个优先级。
四窗都是 2× dedup、同一 $7.5K cap：

| 优先级 | 四窗 fills | 合计 realized | unit | 最差 maxDD | 最差 maxinv | 过 200 |
|---|---:|---:|---:|---:|---:|---:|
| low-first | 221 / 225 / 220 / **182** | +$3,257.81 | 11.61c | $265.88 | $6,269 | **3/4** |
| q-first | 221 / 228 / 219 / **182** | +$3,253.88 | 11.62c | $265.88 | $6,251 | **3/4** |

- 混合臂确实保住了 base5 级 unit **11.61–11.62c**、maxDD 仅 **$266**，
  比 m3 s150 的 9.11c/$378 更接近长期目标；但第四窗无论优先级都是
  **182 fills**，低于 200。
- 这证明 m3 s150 的 4/4 容量主要来自 **q 0.92–0.95**，不是 low s150 或
  优先级；去掉高带后，容量缺口不能靠低带或分配顺序补回。继续扫 low size、
  优先级或相邻 tick 只会重复这个 tradeoff。
- 结论：**混合容量线关闭，不新增前向臂、不替换 base5/m3 s150。** base5
  保留为 unit-edge/30d 候选，m3 s150 保留为 120h 容量候选；两者都必须由
  正式前向 gate 裁决。仍 **NO-GO**。

证据：`data/research/end_horizon/hybrid_b5_low_s150_2026-10-25/summary.json`。

## 492. tail5 混合臂：120h 4/4，但 30d P(edge<4c)=18.5%，高带尾部路线关闭（2026-10-25 14:5x CST）

混合臂去掉 q 0.92–0.95 后第四窗只有 182 fills，因此最后测试一个最小剂量：
在混合臂上只加 **5 股 q 0.92–0.95 尾仓**（q 上限 0.95），其余仍是 base5
q 分层 + low m3 s150、event cap500、low-first。

| 口径 | 结果 |
|---|---:|
| 四窗 fills | **335 / 356 / 352 / 319（4/4 过 200）** |
| 合计 realized | +$3,242.56 |
| unit | **10.99c** |
| 最差 maxDD / maxinv | $280.54 / $6,462 |
| 30d edge 中位 | 5.458c |
| 30d edge p05 | **2.604c** |
| **P(edge<4c)** | **18.505%** |
| P(edge<3.83c) | 16.095% |

- tail5 确实把 120h 容量补到 4/4，但代价是高带权重从 base5 的
  q 0.92–0.95 **593 股/8 天**升到 **1,184 股/8 天**，30d P(<4c) 从
  base5 的 **4.11%** 升到 **18.51%**，比 m3 s150 的 12.04% 还差。
- 这与 §457 的 low s300/event1000 tail5 机制一致：高带尾仓能增加 fills，
  但本身 edge 低、并占用共享事件/报价容量；在 low s150/event500 下不再
  挤出同量成交，却把长期尾部风险放大。
- 三条路线已经交叉验证：m3 s150（容量 4/4、30d 12.0%）、无尾仓混合
  （30d 更好但 3/4）、tail5 混合（4/4、30d 18.5%）。**没有已测配置同时
  达到 4/4 200-fill 和 base5 级 30d edge。**
- 结论：**高带尾部路线关闭**；不新增前向臂、不替换运行中的 base5/m3 s150。
  base5 保留长期 unit-edge 候选，m3 s150 保留容量候选，tail5 只作诊断。
  继续等正式 120h/30d gate；仍 **NO-GO**。

证据：`data/research/end_horizon/hybrid_b5_low_s150_tail5_2026-10-25/summary.json`；
30d 权重由四窗 clean-NO 归一化，属于压力近似，不是收益预测。

> **口径修正（2026-10-25 15:1x）：** 本节的 **18.5%** 是三宽带压力，
> 不是精确 sleeve；精确 sleeve 为 **4.78%**，tail5 不差于 base5 的
> 4.11%，高带尾部路线**重新打开**并已进入独立影子前向。详见 §494。

## 493. 当前挂单的奖励上限：base5 $26/day、m3 s150 $58/day、s100 $96/day；影子 P&L 未计入（2026-10-25 14:4x CST）

目标地址的 size 中位 5，通常低于 `rewardsMinSize≈20`，因此它几乎拿不到
流动性奖励；我们的 low/q 报价普遍 ≥20，存在一个目标没有的**正交上行**。
用 `reward_watch.py` 对当前实际挂单 interval 按官方公式估算上限（可见
触价竞争之后的 ceiling，不是已实现奖励）：

| 臂 | 每日奖励上限 | 覆盖奖励市场 | 120h realized（不含奖励） | 5 天奖励上限 | 合计上限 | ceiling unit |
|---|---:|---:|---:|---:|---:|---:|
| base5 | $26.45 | 3 | +$3,391.76 | $132.25 | $3,524.01 | 12.14c |
| base10 | $26.45 | 3 | +$3,406.32 | $132.25 | $3,538.57 | 11.97c |
| q8892 | $25.85 | 3 | +$3,356.87 | $129.25 | $3,486.12 | 12.03c |
| q200h2 + s100 | **$95.97** | **10** | +$2,551.95 | $479.85 | $3,031.80 | 7.96c |
| q200h2 + m3 s150 | **$57.85** | 6 | +$3,422.20 | $289.25 | **$3,711.45** | 9.88c |

- 奖励上限相对 base5 的 $3,392 只有约 **$132/5 天**，但相对 s100 有
  **$480/5 天**；这说明 s100 的“低 realized”并不等于总收益最低，若奖励
  真实兑现，s100 的长期绝对额会被抬升。
- m3 s150 的 30d edge 亏损风险也可被奖励部分抵消：其奖励上限约
  **$58/day ≈ 2.6c/股/天**（按 2,231 股/天折算）；base5 只有约 **1.2c**。
  若奖励全额兑现，m3 s150 的 30d P(edge<4c) 会显著下降；但**这只是上限**，
  竞争、epoch 分配和最低 size/spread 都会打折。
- 目标地址的 maker rebate 约 **29.5bp**，但按我们当前买入量折算仅约
  **$3.6–4.6/day**，远小于流动性奖励上限；不能把 target 的 $56/day rebate
  直接套到我们的规模上。
- **纪律：** 奖励/rebate 不进入 120h/30d gate，不进入 shadow P&L，也不作为
  实盘授权依据。只有在真实账户观察到按日 epoch 的 actual accrual 后，才
  能把奖励作为独立账本；在此之前只作为上行 scenario。仍 **NO-GO**。

证据：`data/research/end_horizon/reward_watch_current_2026-10-25.json`；
`scripts/reward_watch.py`、`scripts/rewards_yield.py`、`test_reward_watch.py`；
目标 rebate 对照 `target_rebates_22w_2026-10-24.json`（FINDINGS §360）。

## 494. 30 天风险口径修正：tail5 不是 18.5%，精确 sleeve 为 4.78%；高带尾部路线重新打开（2026-10-25 15:1x CST）

§490/§492 有一个会改变结论的统计口径错误：base5 的 **4.11%** 来自
“目标精确 sleeve（价带+到期时间）+ strict 0/1”模型，而 m3 s150 的
**12.04%**、tail5 的 **18.5%** 来自“三宽带（只按价格聚合）”模型。
三宽带模型下 base5 自己就是 **19.2%**，所以之前把 4.11% 和 12.0%/18.5%
放在同一张表里比较是无效的，不能用它宣布 tail5 路线关闭。

**统一权重口径。** 新增 `scripts/clean_no_weights.py`：按目标精确 sleeve
的价带和 `lead`（3–12h / 24–48h）分配 clean-NO 成交，排除同一回放内
有 YES 成交的条件，再归一化到同一日股数。该脚本逐笔复现了既有权重：
base5 **427 fills / 17,121.828 股**、m3 s150 **590 fills / 20,754.364 股**，
与历史文件完全一致。此前 0.85 的成交若只按价格分桶，会被错误地从
24–48h 低带算进 3–12h q 带。

**同一精确 sleeve 模型下重算：**

| 臂 | 30d edge 中位 | edge p05 | P(edge<4c) | 30d profit p05 | maxDD p05 |
|---|---:|---:|---:|---:|---:|
| base5 | **7.236c** | **4.207c** | **4.11%** | **$2,817** | −$1,122 |
| m3 s150 | 5.481c | 3.593c | 9.005% | $2,406 | −$645 |
| **tail5 hybrid** | **6.766c** | **4.051c** | **4.78%** | **$2,712** | **−$994** |

- tail5 的精确 sleeve 风险接近 base5，而不是 §492 写的 18.5%；它比
  m3 s150 的 9.0% 更好。三宽带压力下 tail5 为 **18.87%**、base5 为
  **19.22%**、m3 为 **12.04%**，tail5 也不比 base5 差；三宽带只作
  保守 scenario，不能单独用于晋级或否决。
- tail5 仍不是 base5 的严格替代：30d 中位 edge 低 **0.47c**、profit p05
  低 **$105**；它是“用少量长期 edge 换 4/4 容量”，两者应分别前向裁决。

**120h 容量与队列压力（2× dedup + weather gate）：**

| 队列 | 四窗 fills | realized | unit | 4/4 过 200 |
|---|---:|---:|---:|---:|
| 2× | **335 / 356 / 352 / 319** | +$3,242.56 | 10.99c | **是** |
| 3× | **256 / 262 / 259 / 229** | +$2,760.69 | 11.67c | **是** |
| 4× | 186 / 183 / 179 / 160 | +$2,317.82 | 11.95c | 否 |

- 3× 仍 4/4，说明容量不是 2× 的偶然；4× 全部跌破 200，但 edge 反而
  11.95c，是**容量失败、不是 edge 转负**。live 校准约 1.4–2.0×，4× 是
  尾部压力，不应据此直接判死。
- tail1–4 不是有效“更小剂量”：`quote_engine` 的 `min_size=5`，1–4 股
  高带报价会被丢弃，并会削掉原本 premium 67 的高带容量。**tail5 是最小
  可执行剂量**，因此剂量曲线从 5 开始，不再扫 1–4。
- 10-13 OOS：**14 fills / +$57.96 / 9.91c**，为正但样本很弱；m3 同窗
  为 31 fills / +$157.27 / 10.90c。OOS 只支持“没有坏掉”，不足以单独
  证明长期优势。

**决策：** 高带尾部路线重新打开，tail5 hybrid 进入独立影子前向：
`shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095`，首个非零报价
**2026-10-25T07:10:35Z**（60 quotes / $3,052 notional），120h gate
**2026-10-30T07:10:35Z**、30d gate **2026-11-24T07:10:35Z**。不替换、
不重启、不改任何既有臂；base5 仍是长期 unit-edge 主候选，m3 s150 仍是
全 q 容量候选。正式前向 gate 仍是唯一晋级依据，奖励不入账，仍
**NO-GO、不碰真钱**。

证据：`data/research/end_horizon/tail5_8x24_2026-10-25/`（8×24h 全量
541 fills / 11,430.403 股、+$1,218.67；其中 clean-weight 子样本为
375 fills / 9,302.980 股。精确风险、OOS）、`tail5_queue3_2026-10-25/`、
`tail5_queue4_2026-10-25/`、`scripts/clean_no_weights.py`、
`prereg_combined_qbase5_tail5_low_m3_s150_lowfirst_2026-10-25.json`；
runner 已登记到 `scripts/watchdog.py` 和 `scripts/test_forward_h12_watch.py`。

## 495. tail5 资本敏感性：$5K 已 4/4，$7.5K 基本饱和，$10K 只多 $6（2026-10-25 15:2x CST）

同四窗、2× FIFO、live-equivalent dedup、weather gate，只改 exposure；
full-settlement cutoff 统一为 2026-10-27T12Z，和 base5 的资本敏感性同口径：

| cap | fills | realized | unit | 最差 maxinv | maxinv/cap | 过 200 |
|---|---:|---:|---:|---:|---:|---:|
| $5,000 | 1,085 | +$2,831.04 | 11.745c | $4,914 | **98.3%** | 4/4 |
| **$7,500** | **1,362** | **+$3,429.28** | **11.619c** | **$6,462** | **86.2%** | **4/4** |
| $10,000 | 1,404 | +$3,435.48 | 11.572c | $6,520 | 65.2% | 4/4 |

- $5K 仍能过 4/4，但最差库存已占 **98.3%**，没有结算滞后缓冲；任何
  迟到成交或 UMA 延迟都可能把它变成资金约束。
- $7.5K 是最佳研究 cap：相对 $5K 多 **277 fills / +$598**，库存只用
  **86.2%**。相对 $10K 只少 **42 fills / $6.19 / 0.047c**，差异在噪声内。
- **$10K 不会放大 tail5 的策略收益**：$7.5K 的 maxinv 只有 $6,462，
  $10K 仍只到 $6,520，瓶颈是报价覆盖/成交次数，不是本金。多出的资金
  只应作为结算滞后和尾部风险的缓冲。
- 与 base5 不同：base5 的 $10K 敏感性是 **+23% P&L**（maxinv $9,208，
  资金确实约束）；tail5 的 low s150/event500 结构更轻，$7.5K 已饱和。
  因此若最终选择 tail5，账户 **$8K 是最低可操作、$10K 是更安全的结算
  缓冲**；若选择 base5，$10K 才有额外收益。无论哪种，策略 cap 仍
  **$7.5K**，不上调、不授权实盘。
- caveat：四窗重叠、full-settlement 使用更晚 cutoff、未模拟结算滞后
  的现金占用和 120h eq_mkt/maxDD；这不是实盘资金授权。

证据：`data/research/end_horizon/tail5_capital_sensitivity_2026-10-25/summary.json`
与 `cap5k/`、`cap75k/`、`cap10k/`；对照 base5
`base5_120h_capital_sensitivity_2026-10-25.json`（§479）。

## 496. MERGE 不是我们的资金周转杠杆：tail5 merge 只占 P&L 0.75%，目标的高周转来自 YES 选桶（2026-10-25 15:3x CST）

资本敏感性显示 tail5 在 $7.5K 已饱和，下一步自然要问：能否像目标一样
通过 YES+NO MERGE 回收现金、提高周转？用同一批 8×24h gated replay
直接拆账：

| 臂 | merged sets | merge P&L | 总 realized | merge 占 P&L | 占买入股数 |
|---|---:|---:|---:|---:|---:|
| **tail5** | 267.3 | **$9.18** | $1,218.67 | **0.75%** | 约 2.2% |
| base5 | 467.0 | $17.68 | $2,508.84 | 0.70% | 约 2.1% |
| m3 s150 | 1,822.0 | $62.88 | $2,534.80 | 2.48% | 约 5.1% |

- 我们的 merge 绝对额只有约 **$1.1/天**（tail5），而目标长期 pair lock
  是 **+$169K**。差距不是“目标会 MERGE、我们不会”，而是目标先在
  YES 中价带选出可配对的腿；我们的 YES 成交极少（tail5 的 YES 买入
  仅约 $1/天量级），所以没有足够的腿可 merge。
- 这解释了两个现象：第一，tail5 的 $10K 不会放大收益；第二，单纯加
  `hedge-yes`、降低 pair edge 或提高 merge 频率，不能复制目标的高周转。
  目标的高成交量是 **YES 选桶 + 配对引擎**，不是通用 MERGE 技巧。
- 因此资金周转的可行改进只剩两条：提高 NO 被动成交/报价覆盖（当前
  4× FIFO 已暴露容量上限），或进入真正有近端容量的其他市场（目前
  lowest/precip/snow/typhoon/wind 不足）。不能靠加本金或硬加 YES taker
  腿解决；后者会重蹈 target-like pair 回测的失败。
- **决策：** 不新增 merge/pair 臂，不提高 cap，不把 YES 腿当资金杠杆。
  base5/tail5 继续等正式 120h/30d gate；仍 **NO-GO、不上真钱**。

caveat：merge 占比来自 8×24h gated replay，非目标全历史；目标是
pair lock + 残腿的混合账本，不能把它的 $169K 直接套到我们的 NO carry。

## 497. tail5 奖励快照：上限约 $27.84/day，与 base5 同量级，低于 m3（2026-10-25 15:3x CST）

对当前实际挂单跑 `reward_watch.py`（07:28Z 快照，官方公式 + 可见 touch
竞争，仍是 ceiling 不是已实现）：

| 臂 | 奖励上限 | 覆盖市场 | 活跃 interval | quote sizes |
|---|---:|---:|---:|---|
| **tail5** | **$27.84/day** | 4 | 64 | 5 / 67 / 150 / 200 |
| base5 | $28.30/day | 4 | 40 | 67 / 200 / 300 |
| m3 s150 | $81.37/day | 9 | 67 | 5–200 |

- tail5 的奖励上限和 base5 基本一样，约为 m3 的 **1/3**。原因是 tail5 的
  q 高带只有 5 股、低带 150 股；m3 的 q 0.90–0.95 有大量 200 股挂单，
  更容易拿到奖励池份额。奖励不能弥补 m3 的 30d edge 劣势，也不能把
  tail5 推到 base5 之上。
- 按 tail5 四窗 realized 约 **$857/day** 折算，$27.84 是约 **3.2%** 的
  上限增量；若竞争/epoch 打折，实际更小。**奖励仍不进 P&L、不进 gate，
  只有真实账户 actual accrual 才能记账。**

证据：`data/research/end_horizon/reward_watch_current_2026-10-25T0728Z.json`；
`scripts/reward_watch.py`。

## 498. tail5 事件集中度低于 base5：top1 7.5%、top5 28.7%，30d 事件 bootstrap 无负路径（2026-10-25 15:4x CST）

用 8×24h gated tail5 replay 的 city-date event P&L 做 30 天事件/日块
bootstrap（20k，$7.5K cap）：

| 指标 | tail5 | base5 对照 |
|---|---:|---:|
| 观测事件 | 190 | 198 |
| 事件 P&L 均值 | **$6.41** | $12.67 |
| 最差事件 | −$120.00 | −$163.08 |
| top1 事件占比 | **7.48%** | 9.16% |
| top5 事件占比 | **28.71%** | 31.54% |
| 30d event-bootstrap profit p05 | **$4,059** | $8,788 |
| 30d day-block profit p05 | **$3,672** | $8,045 |
| negative path frac | **0** | 0 |
| maxDD p05（event / day-block） | −$150 / −$112 | −$173 / $0 |

- tail5 的单事件集中度比 base5 更低，top1 只有 **7.5%**，远低于 30d gate
  的 25% top-event 上限；worst event −$120 也在 $7.5K 的 1.6% 以内。
- 代价是绝对利润：tail5 的 8 天 realized 只有 $1,218.67，base5 为
  $2,508.84；30d event-bootstrap 中位 $4,934 vs base5 $10,510。tail5
  用更多小单换容量和分散度，但绝对收益仍低于 base5。
- 这是一项**历史/事件 bootstrap 下界**，不是 30d 真实前向；不替代正式
  gate，也不改变 $7.5K cap 或任何运行臂。

证据：`data/research/end_horizon/tail5_8x24_2026-10-25/event_risk_30d.json`；
`scripts/base5_event_risk.py`。

## 499. combined live parity 接通：目标报价 78/78 行一致；事件 cap 是唯一预扣差异（2026-10-25 15:5x CST）

新增 `scripts/live_combined.py`，实盘不再复制策略公式，而是直接调用
`combined_shadow.quote_combined`；canonical 参数集中在
`combined_live_preview.TAIL5`。对 tail5 影子快照（15:52 CST，state age
15.6s）重算：

| 检查 | 结果 |
|---|---:|
| 影子活动报价 / 实盘目标行 | 78 / 78 |
| 逐行 parity missing / extra | **0 / 0** |
| off-grid / undersized | **0 / 0** |
| 共享预算 | PASS |
| 城市-日期事件 cap | PASS（max $499.99 / $500） |
| 事件 cap 缩量 / 丢弃 | 3 / 3 |

16:00 复验（tail5 已有 2 fills / $124.56 库存）：目标行 **71/71**，
missing/extra **0/0**，预算与事件 cap 仍 PASS；缩量/丢弃 2/2。

- **完全相同的是策略与目标报价**：q base5/fav200@0.88/premium67@0.90/
  tail5@0.92、0.85–0.95、3–12h；low s150/m3/0.80–0.85/24–48h；
  low-first；$7.5K、$500、300 条件。
- **唯一有意差异是执行时点**：影子盘在 fill 时扣事件 cap，实盘必须在
  挂单前预留，否则两张已挂出的真实单可能同时成交并短暂超 cap。因此快照
  中 3 条报价缩量、3 条丢弃；只会降低暴露，不会放大。
- 行情改为 books tape 增量读取 + 3h mid-history 预热；dry-run 单轮
  0.2s 量级，不再每 30s 重读 >1GB。`--live` 仍被 CONCLUSION_READY 和
  live unlock 双重拒绝（当前 readiness 为 NO-GO）。
- 这解除的是**代码执行阻塞**，不是策略 gate。tail5 仍只有 0.55h 前向、
  0 fills；120h/30d 尚未裁决，不能据此上真钱。

证据：`scripts/live_combined.py`、`scripts/combined_live_preview.py`、
`scripts/test_live_combined.py`、`scripts/test_combined_live_preview.py`；
`GO_LIVE.md` §0。

> **2026-10-26 supersession:** §500–§519 below are pre-clean-tape research
> records. They are useful for the decision history, but their fills, P&L and
> edge numbers are not valid current evidence. The current causal B results
> are in §520.5; the old direct B directories are quarantined under
> `data/research/_quarantine_2026-10-26/`.

## 500. 目标式 YES 补腿被否：表面 +$159 全部来自额外 NO，不是 pair lock（2026-10-25 17:xx CST）

先修正上一轮的两个口径错误，否则会得到错误结论：

- 旧 tail5 8×24h 的总账是 **541 fills / 11,430.403 股 / +$1,218.67**。
  文档里写的 **375 fills / 9,302.980 股** 是 clean-weight 子样本，不是
  全量成交。
- 新低带 A/B 的 `base` 是 **queue_mult=1.0、仅低带**，旧 tail5 是
  **queue_mult=2.0、q+low 共享库存**。拿两者直接相减得到的 +$124.53
  不是同口径结果。

用当前代码、旧 tail5 的完整 q+low 参数、2× FIFO、live-equivalent dedup、
weather gate 重跑 8×24h：

| 2× 8 窗 | fills | shares | realized | unit | 正窗 | 最差窗 |
|---|---:|---:|---:|---:|---:|---:|
| tail5 baseline | 541 | 11,430.4 | +$1,218.67 | 10.662c | 7/8 | −$27.85 |
| tail5 + pair3c | 574 | 12,393.8 | +$1,378.04 | 11.119c | 7/8 | −$27.85 |
| 增量 | +33 | +963.4 | **+$159.37** | +0.457c | 4 正 / 4 平 | 不变 |

- 配对 t 95% CI **+$0.21 到 +$39.63/窗**，双侧 p=0.048；bootstrap
  正概率 99.6%。方向上不是噪声，但仍不能直接晋级。
- 增量集中在 4 个窗口：16/18/19/20；top1 事件占 **24.5%**、top5 占
  **77.0%**。OOS 10-22 的 +$38.40 也几乎全部来自 Ankara 一个事件。
- 3× 120h 四窗同样为正：baseline +$2,760.69 → pair3c +$2,999.54，
  增量 **+$238.85**，4/4 窗口为正；但这些 120h 窗口高度重叠，只能算
  方向性压力测试。

**机制审计：** pair3c 新增成交几乎全是低带 NO，q 带完全不变；YES 补腿
只占极少成交。为了隔离机制，新增 `pair_completion_only` 研究开关：
持有 NO 时只报 YES 补腿，不再继续报 NO。同 8 窗、同 2× 队列结果：

| 2× 8 窗 | fills | shares | realized | unit | 正窗 | 最差窗 |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 541 | 11,430.4 | +$1,218.67 | 10.662c | 7/8 | −$27.85 |
| 纯 pair-only | 520 | 10,580.6 | **+$1,054.15** | 9.963c | 7/8 | −$57.10 |
| 增量 | −21 | −849.8 | **−$164.52** | −0.699c | 0 正 / 1 平 / 7 负 | 恶化 |

- 纯补腿没有创造 pair lock 收益，反而因为停止低带 NO 报价而少赚。
  上一轮 pair3c 的正增量来自“有 NO 持仓时继续报 NO”的容量放宽，不是
  目标式 YES 补腿。
- 因此 **pair-completion 路线关闭**，不启动
  `shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_pair3c_8095`；
  watchdog 注册已移除。研究开关保留但默认关闭，只用于后续机制实验。
- 仍有一个独立问题值得研究：低带 NO 在已有库存时的“继续报价”是否有
  长期价值。它必须作为 **NO capacity / continuation** 假设重新预注册，
  不能伪装成 pair completion，也不能用本次事后参数直接上前向。
- tail5 本身不变，继续按原 120h/30d gate 观察；仍 **NO-GO、不碰真钱**。

证据：`data/research/end_horizon/tail5_pair3c_q2_recheck_2026-10-25/`、
`tail5_paironly3c_q2_2026-10-25/`、`tail5_pair3c_q3_2026-10-25/`、
`prereg_combined_qbase5_tail5_low_m3_s150_lowfirst_pair3c_2026-10-25.json`
（状态已改为 `REJECTED_MECHANISM_CONFOUND`）。

## 501. 多条增量路线未通过：延迟补腿/低带加仓/YES sleeve 关闭；NO continuation 与 capmix 待完整 OOS 复核（2026-10-25 17:xx CST）

### 501.1 NO continuation：8 窗正、10-23 已结算子集未显示增量（未完全结算）

把 pair3c 的有效部分单独实现为 `no_continuation`：低带已持 NO 且均价
≤0.85 时，即使两腿 touch edge <3c，也继续报 NO；关闭所有 YES 补腿。
同 tail5 参数、2× FIFO、8×24h：

| 2× 8 窗 | fills | shares | realized | edge | 最差窗 |
|---|---:|---:|---:|---:|---:|
| tail5 baseline | 541 | 11,430.4 | +$1,218.67 | 10.662c | −$27.85 |
| NO continuation 150 | 570 | 12,351.6 | +$1,383.92 | 11.204c | −$27.85 |
| 增量 | +29 | +921.2 | **+$165.25** | +0.543c | 不变 |

4 个活跃窗口全正、4 个不变；配对 t 95% CI +$0.61…+$40.70，p=0.045。
但 10-23 新 OOS 目前只有已结算子集：baseline **+$14.68 / 1.03c**，
continuation **+$13.73 / 0.97c**，增量 **−$0.96**；baseline 的
`unresolved_cost` 仍有 **$577.40**，continuation 为 **$585.83**。
`settlement_coverage=1.0` 是 gate 口径（未来到期市场被排除在分母外），
不是完整结算。因此暂不晋级、不启动前向，待完整 0/1 结算后复核；
不能把 −$0.96 当作最终 FAIL。

### 501.2 延迟补腿：3h/6h 完全相同，YES 仍不成交

给库存加首次成交时间，并加 `pair_complete_min_hold_hours`。10-16 单窗：

| 变体 | fills | YES fills | realized |
|---|---:|---:|---:|
| 纯 pair-only 立即 | 97 | 15 | +$204.81 |
| 纯 pair-only 延迟 3h | 104 | 15 | +$245.54 |
| 纯 pair-only 延迟 6h | 104 | 15 | +$245.54 |

延迟没有增加任何 YES 补腿成交，只是让低带 NO 多报；3h 与 6h 完全相同。
目标 6–12h 的配对优势不能通过“被动 YES 延迟挂单”复制。结合既有
`complete_naked` taker 补腿为负（§402），**延迟补腿和 taker 补腿都关闭**。

### 501.3 高带 capmix：8 窗 +$99，10-23 已结算子集 −$62（未完全结算）

q fav200→300、premium67→100、tail5→20，8 窗：

| 变体 | fills | shares | realized | edge | 最差窗 |
|---|---:|---:|---:|---:|---:|
| tail5 | 541 | 11,430.4 | +$1,218.67 | 10.662c | −$27.85 |
| capmix | 531 | 13,249.4 | +$1,317.69 | 9.945c | −$10.09 |
| 增量 | −10 | +1,819.0 | +$99.02 | −0.716c | 改善 |

10-23 OOS：capmix **−$62.21 / −3.51c**，而 tail5 +$14.68；但 capmix
的 `unresolved_cost` 仍有 **$629.84**，tail5 为 **$577.40**。这仍是
已结算子集，不能作为最终否决。暂不启动前向，待完整结算后复核。

### 501.4 低带加仓：只多 $15，最差窗翻倍恶化

low size 150→200/300，8 窗：

| low size | realized | edge | 最差窗 |
|---:|---:|---:|---:|
| 150 | +$1,218.67 | 10.662c | −$27.85 |
| 200 | +$1,233.78 | 10.465c | **−$56.58** |
| 300 | +$1,234.84 | 10.454c | **−$59.47** |

绝对额只多约 $15，尾部却明显变差；保留 low s150。

### 501.5 YES 第三 sleeve：增加了 YES 成交和 MERGE，但净 P&L 为负

新增默认关闭的 `yes` sleeve：YES 0.10–0.20、size5、3–12h、stable3h、
spread≤4c、depth≤100，与 q200h2 + low s100 共享库存和 cap。10-16 单窗
YES fills 35→64、merged 377.7→427.9，但总 realized 553.05→552.15。
8 窗完整结果：

| 组合 | fills | shares | realized | edge | MERGE sets | merge P&L | 最差窗 |
|---|---:|---:|---:|---:|---:|---:|---:|
| q200h2 + low s100 | 1,153 | 33,883.1 | **+$1,914.02** | 5.649c | 1,617.2 | +$59.25 | −$197.98 |
| + YES sleeve | 1,267 | 33,825.5 | **+$1,862.00** | 5.505c | 1,596.6 | +$58.09 | −$199.85 |

YES sleeve 多成交 114 笔，却少赚 **$52.02**，单位 edge 下降 0.144c，
MERGE 反而减少。**不加入 YES initiation sleeve。**

## 502. 重要口径修正：共享引擎 8 窗是 +$1,914，不是事后合并的 +$2,610（2026-10-25 17:xx CST）

上一轮 §420 的 q200h2 + low s100 **+$2,610.78 / 5.53c / maxinv $7,487**
是“两份独立 fill log 事后按共享 cap 过滤”的结果，不是
`combined_shadow.quote_combined` 每 cycle 同时报价的真实引擎。用同一
`combined_historical_replay` 重跑 8 窗，实际共享引擎为：

| 口径 | fills | shares | realized | edge | 最差窗 | maxinv | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| 事后合并（旧） | 1,601 | 47,171.8 | +$2,610.78 | 5.53c | −$275.00 | $7,487 | — |
| **实际共享引擎** | **1,153** | **33,883.1** | **+$1,914.02** | **5.649c** | **−$197.98** | **$4,358** | $318.6 |

实际引擎仍高于目标同 8 窗 **+$1,571.83 / 0.504c**（目标 strict 上界
$1,812.71），但优势从旧口径的 +$1,039 缩到 **+$342**（对点估计）/
**+$101**（对目标上界）。旧 +$2,610 不能再作为证据。

**10-23 新 OOS（未完全结算）：** 实际共享引擎已结算子集
**−$185.88 / −5.17c**（164 fills / 3,594.7 股；`unresolved_cost`
**$1,246.30**）。`settlement_coverage=1.0` 只是 gate coverage，不代表
全部仓位已结算；tail5 同窗已结算子集为 +$14.68，但同样有 $577.40
未结算。已结算亏损集中在：
- Beijing 10-24 的 16°C 条件：NO 0.93–0.944 累计约 278 股，结果 YES，
  单事件 **−$244.31**；
- Moscow 10-24：**−$97.14**。

这不是执行 bug，而是高带 NO 的单条件/单事件尾部。最终 strict 0/1
结果要等未结算仓位落地后重跑，当前数字不能当作完整 OOS。当前前向臂
`shadow_combined_q200h2_low_s100_8095` 仍在运行（106 fills、realized
$5.76、38 个持仓，尚无结算），120h gate **2026-10-30 03:49 CST**，
30d gate **2026-11-24 03:49 CST**；不得因单日 OOS 改参数或提前判死。

## 503. 目标最新 4h 仍是宽双边小单 desk；我们没有可复制的 YES 选择器（2026-10-25 17:xx CST）

目标 2026-10-24T22:00Z–10-25T02:00Z（4h）：

| 项目 | 数值 |
|---|---:|
| TRADE / MERGE / CONVERSION / REDEEM | 928 / 253 / 57 / 24 |
| 条件 / 事件 / 城市 | 244 / 93 / 47 |
| NO BUY | 515 fills / 2,635.9 股 / 均价 0.788 |
| YES BUY | 413 fills / 2,665.3 股 / 均价 0.159 |
| MERGE 金额 | $1,730.73 |
| CONVERSION 金额 | $351.57 |

- 目标仍是 **宽双边、小 size（中位 5 股）、高 MERGE 周转**；我们的
  q200h2 + low s100 是窄 NO-only 提取，tail5 是低带+高带尾部混合，二者
  都不是完整复制。
- 本轮 YES 第三 sleeve 已证明：在我们的 maker/queue 模型里，机械买
  YES 0.10–0.20 不能复制目标的选桶，反而稀释 P&L。目标 4h 的 YES
  0.159 均价不是可直接跟单的信号。
- 当前最强历史证据仍是实际共享引擎 q200h2 + low s100（+$1,914 / 5.65c），
  但 10-23 OOS 暴露了 Beijing 型单事件尾部；tail5 绝对额较低但尾部更轻。
  两者都继续前向 gate，**不新增臂、不改参数、不上真钱**。

**下一步：** 等 10-24 12Z 窗口完整后跑同引擎 OOS；继续读两个前向臂的
120h/30d 真实结算；只有在 120h 通过后，才比较绝对额与目标并讨论资本。
仍 **NO-GO**。

证据：`data/research/end_horizon/tail5_nocont150_q2_2026-10-25/`、
`tail5_nocont_oos_2026-10-25/`、`tail5_pairdelay_dev_2026-10-25/`、
`tail5_capacity_dose_2026-10-25/`、`tail5_capmix_oos_2026-10-25/`、
`tail5_lowdose_2026-10-25/`、`yes_sleeve_8w_2026-10-25/`、
`q200h2_low_s100_oos_10-23_2026-10-25/`、
`target_live_behavior_2026-10-25_1000_4h.json`。

## 504. 三日 OOS 已结算子集：tail5 更稳，q200h2+low s100 的高历史额不稳（待完整结算；2026-10-25 17:xx CST）

用同一个 `combined_historical_replay` 引擎补跑 10-13、10-22、10-23
三个窗口。三者都不是完整结算：10-13 的 unresolved 为 0；10-22 仍有
$80.45（q200）/ $1.99（tail5）；10-23 仍有 $1,246.30 / $577.40。
因此下表 realized 是**已结算子集**，不是 strict 全窗口结果。

| 窗口 | q200 realized | q200 edge | q200 unresolved | tail5 realized | tail5 edge | tail5 unresolved |
|---|---:|---:|---:|---:|---:|---:|
| 10-13 | +$124.74 | 11.85c | $0.00 | +$57.96 | 9.91c | $0.00 |
| 10-22 | +$69.99 | 2.75c | $80.45 | +$60.62 | 6.65c | $1.99 |
| 10-23 | **−$185.88** | **−5.17c** | **$1,246.30** | **+$14.68** | **1.03c** | **$577.40** |
| 已结算合计 | **+$8.85** | **0.12c** | $1,326.75 | **+$133.26** | **4.55c** | $579.39 |
| 正窗 | 2/3 | — | — | **3/3** | — | — |

- 已结算子集上 tail5 3/3 为正，q200 2/3 为正；但这不能直接宣布 tail5
  胜出。保守下界（假设未结算仓位全部归零）：q200 10-22 **−$10.46**、
  10-23 **−$1,432.18**；tail5 10-22 **+$58.63**、10-23 **−$562.72**。
  两者都仍有很大的结算不确定性，q200 的尾部更重。
- q200h2+low s100 的 8 窗历史仍是 +$1,914 / 5.65c，但 10-23 的
  Beijing 16°C（−$244）和 Moscow（−$97）说明高带单事件尾部足以把
  整日拉负；它的历史优势不能当作稳定 OOS。
- tail5 的 8 窗绝对额较低（+$1,218.67 / 10.66c），但三日已结算子集
  合计 +$133.26 / 4.55c，回撤和单事件暴露更小。它目前只是“更稳的
  待验证候选”，不是已验证盈利策略。
- 两个前向臂都继续跑，不改参数：q200h2+low s100 的 120h gate
  2026-10-30 03:49 CST，tail5 2026-10-30 15:10 CST；30d 分别为
  2026-11-24 03:49 / 15:10 CST。10-24 窗口要到 **2026-10-25 20:00 CST**（12Z UTC）
  才完整，之后再用同一引擎补 OOS；未结算仓位落地后重跑 strict 0/1。

证据：`data/research/end_horizon/q200h2_low_s100_oos_actual_2026-10-25/`、
`data/research/end_horizon/tail5_pair3c_q2_recheck_2026-10-25/`。

## 505. 新主候选：q200 + 五股高带尾仓 + low s150 low-first（2026-10-25 18:xx CST）

把 q200 的 0.80–0.90 容量保留，0.90–0.92 仍用 premium 67，0.92–0.95
压到最小可执行 **5 股**，低带改成 s150 / 3c / low-first。它不是单纯的
q200 截断，也不是 tail5 的 base5 分层：q 的中低带仍是 200 股，只有最
危险的高带尾部被压到 5 股。

**8×24h，strict 0/1，live-equivalent print dedup：**

| 变体 | fills | shares | realized | edge | 正窗 | 最差窗 | maxinv | maxDD | unresolved |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| q200h2 + low s100（旧） | 1,153 | 33,883 | +$1,914.02 | 5.65c | 6/8 | −$197.98 | $4,358 | $318.64 | — |
| **B 1×** | **965** | **22,518** | **+$1,899.39** | **8.435c** | **7/8** | **−$73.84** | **$3,507** | **$350.73** | $67.15 |
| **B 2×** | **617** | **16,531** | **+$1,481.88** | **8.964c** | **7/8** | **−$51.71** | **$2,867** | **$307.27** | $62.90 |
| **B 2× / $10k cap** | **621** | **16,637** | **+$1,496.71** | **8.996c** | **7/8** | **−$35.84** | **$2,867** | **$307.23** | $62.90 |

- B 1× 的严格下界（未结算全部归零）为 **+$1,832.24**，高于目标同八窗
  strict upper **$1,812.71**；但这是 1× FIFO，2× 下界只有 **+$1,419**。
  所以“超过目标”目前只在 1× 队列假设下成立，2× 仍略低于目标点估计
  +$1,571.83，但单位 edge 高出一个数量级（8.96c vs 0.504c）。
- B 的 8 窗最差窗从旧 q200 的 −$197.98 改善到 **−$73.84（1×）/
  −$51.71（2×）**；maxinv 从 $4,358 降到 $2,867–$3,507。

**三日 OOS（已结算子集）：**

| 窗口 | B 1× | B 2× | 目标同窗 |
|---|---:|---:|---:|
| 10-13 | +$65.26 / 8.83c | +$57.96 / 9.91c | — |
| 10-22 | +$75.32 / 4.58c | +$79.40 / 7.26c | — |
| 10-23 | **+$41.20 / 1.82c** | **+$57.90 / 3.43c** | — |
| 合计 | **+$181.78，3/3** | **+$195.27，3/3** | 目标八窗合计 +$1,571.83 |

- 10-23 的 Beijing/Moscow 高带尾部没有再造成旧 q200 的 −$185.88；
  B 在已结算子集为正。10-23 仍有 $579–$706 未结算，最终 strict 结果要
  等 10-24 结算完成后再复核。

**120h 连续回放，2× FIFO，4 个重叠窗：**

| 资金上限 | fills | realized | edge | 正窗 | 最差窗 | maxinv | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| $7.5k | 1,267 | **+$3,765.32** | **10.247c** | **4/4** | +$656.08 | $7,419 | $371.88 |
| $10k | 1,522 | **+$4,233.40** | **9.989c** | **4/4** | +$709.60 | $8,821 | $372.23 |

- $7.5k 的 maxinv 已到 **98.9% cap**；$10k 用自有现金把绝对额提高
  **+$468（+12.4%）**，maxinv 占 cap 88.2%，仍有结算缓冲。
- 队列压力：w1 3× 仍 **264 fills / +$1,046.33 / 11.99c**；4× 仍
  **213 fills / +$929.09 / 12.32c**。200-fill 容量线在 4× 下仍过。
- 对照 q8090（q 只做 0.80–0.90）：8 窗 **+$2,112.95 / 8.74c**，
  strict lower $2,045.80，单位 edge 更高；但 120h 2× w1 只有
  **186 fills**，低于 200-fill gate。B 用约 0.6c 的 edge 换到
  **314 fills**，因此 B 是容量 gate 的主候选，q8090 保留为独立
  edge 候选，两者都不能绕过自己的前向 gate。
- 目标同八窗平均约 **$196.48/天**；B 在 $10k 下 120h 平均约
  **$211.67/天**，$7.5k 下约 **$188.27/天**。这是同市场窗口的绝对额
  对照，不是目标资本规模的复制。

**30 天目标先验压力：** edge 中位 **6.25c**、p05 **3.89c**、
P(edge<4c)=**5.68%**，优于 m3 s150 的 12.0%，略差于 tail5 的 4.78%。
这是稀疏目标活动的压力测试，不是收益预测。

**决策：** 新增纸面前向臂
`shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095`，$7.5k cash-only
cap，不碰真钱。它现在是主候选，但必须等 10-24 OOS、完整 strict 0/1、
120h/30d gate；不得用本次结果直接上实盘或加杠杆。

证据：`q200_tail5_s150_lowfirst_2026-10-25/`、
`q200_tail5_s150_lowfirst_q2_2026-10-25/`、
`q200_tail5_s150_lowfirst_120h_q2_2026-10-25/`、
`q200_tail5_s150_lowfirst_120h_cap10k_q2_2026-10-25/`、
`q200_tail5_s150_lowfirst_cap10k_q2_2026-10-25/`、
`prereg_combined_q200_tail5_low_m3_s150_lowfirst_2026-10-25.json`。

## 506. q premium 67→100 只是成交平移：+$0.03、edge 反降，关闭（2026-10-25 18:5x CST）

新主候选把 0.92–0.95 压到 5 股后，重新检验 0.90–0.92 的 premium
67→100；其余参数、八窗、2× FIFO、dedup、strict 0/1 全部不变。

| 2× 八窗 | fills | 股数 | 买入 | realized | edge | 正窗 | 最差窗 | maxinv | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| premium 67（主） | 617 | 16,530.7 | $13,603 | **+$1,481.88** | **8.964c** | 7/8 | −$51.71 | $2,867 | $307.27 |
| premium 100 | 618 | 16,747.4 | $13,795 | +$1,481.91 | 8.849c | 7/8 | −$49.70 | $2,883 | $337.20 |
| 增量 | +1 | +216.6 | +$191.6 | **+$0.03** | **−0.116c** | 0 | +$2.01 | +$16 | **+$29.93** |

多出的 216.6 股几乎没有带来利润，单位 edge 反而下降，最大回撤增加
$29.93。这不是“小幅改善”，而是成交在共享 cap 内互相替换。按预注册
不跑 120h、不扫 90/120/150 相邻剂量。premium 67 保留。

证据：`q200_tail5_premium100_8w_2026-10-25/`、
`prereg_q200_tail5_premium100_8w_2026-10-25.json`（已标 REJECTED_FLAT）。

## 507. 0.90–0.92 降到 5 股：edge 更高、尾部更轻，但绝对额不够（2026-10-25 19:0x CST）

反向单变量：把 0.90–0.92 从 premium 67 降到最小可执行 5 股，0.92–0.95
仍 5 股，其余不变。八窗 2× FIFO、dedup、strict 0/1：

| 2× 八窗 | fills | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxDD | strict 下界 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 当前 premium67/tail5 | 617 | 16,530.7 | **+$1,481.88** | 8.964c | 7/8 | −$51.71 | $2,867 | $307.27 | — |
| 高带全 5 股 | 637 | 14,965.3 | +$1,376.88 | **9.200c** | 7/8 | **−$27.97** | **$2,635** | **$281.44** | $1,313.98 |

方向符合“缩高带、提 edge、降尾部”，但绝对额少 **$104.99**，严格下界
只有 $1,314，低于预注册 $1,900 和当前主候选。它可作为极端防守对照，
不能作为主候选。按预注册关闭 5 股分支，不再扫 10/20/30 相邻剂量。

证据：`q200_8090_tail5_8w_2026-10-25/`、
`prereg_q200_8090_tail5_8w_2026-10-25.json`（已标 REJECTED_ABSOLUTE）。

## 508. q8090 s300/$1000 的 120h 容量失败：176–189 fills，0/4 过 200（2026-10-25 19:0x CST）

八窗最强的 q8090 容量包（low s300、$1000/事件）此前只有八窗结果
+$2,416 / 9.09c；本轮补跑四个连续 120h 窗，2× FIFO、dedup、strict 0/1：

| 窗口 | fills | 买入 | realized | edge | maxinv | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| 10-14→19 | **176** | $6,980 | +$1,036.58 | 12.19c | $6,823 | $332.22 |
| 10-15→20 | **189** | $7,417 | +$982.80 | 10.86c | $7,224 | $335.72 |
| 10-16→21 | **179** | $7,241 | +$984.79 | 11.19c | $7,077 | $395.58 |
| 10-17→22 | **189** | $6,442 | +$624.66 | 8.06c | $6,361 | $359.64 |
| 合计 | **733** | $28,081 | **+$3,628.83** | **10.64c** | $7,224 | $395.58 |

- 单位 edge 和绝对额都很好，四窗也都正；但 **每一窗都低于 200-fill
  容量门**，按预注册是 **0/4**，不是可执行主策略。
- 这再次说明“八窗绝对额高”不能替代 120h 容量门；q8090 的窄 q 带
  无法在连续持有下提供足够成交。现有前向臂继续跑，但不能用它替代
  当前 B 主候选，也不能降低 200-fill 门。

证据：`q8090_s300_c1000_120h_q2_2026-10-25/`。

## 509. $10k 现金只改善回撤缓冲，不改善 edge（2026-10-25 19:0x CST）

用当前 B 主候选的 clean-NO 权重跑同一 30 天目标先验压力，只把账户资本
从 $7,500 改为 $10,000：

| 资本 | 30d 利润中位 | p05 | maxDD 中位 | maxDD p05 | 25% 回撤概率 | edge 中位 | edge p05 | P(edge<4c) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| $7,500 | +$4,186 | +$2,605 | −$311 | −$844 | 0.085% | 6.25c | 3.89c | 5.68% |
| $10,000 | +$4,186 | +$2,605 | −$311 | −$844 | 0.005% | 6.25c | 3.89c | 5.68% |

- 资本变大只降低“回撤占本金比例”，利润和单位 edge 完全不变；这不是
  alpha，只是缓冲。$10k 现金可以作为实盘账户规模，但策略 cap 仍应
  $7.5k，不能把多出的 $2.5k 当成提高收益的杠杆。
- 120h 回放里 $10k cap 的绝对额 +$4,233 高于 $7.5k 的 +$3,765，是因为
  它允许更多库存；但 30 天压力没有相应放大 edge。是否启用 $10k cap
  必须单独预注册，不能从本次回测直接晋级。

证据：`q200_tail5_s150_lowfirst_2026-10-25/risk_30d_q2.json`、
`/tmp/q200_tail5_risk_30d_cap10k.json`（研究临时输出）。

## 510. 全带 s300/$1000 的 120h 也过容量门，但被 B 全面压过（2026-10-25 19:1x CST）

作为绝对额对照，补跑 `q200 全带 + low s300 + $1000/事件` 的四个连续
120h 窗，2× FIFO、dedup、strict 0/1：

| 窗口 | fills | 买入 | realized | edge | maxinv | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| 10-14→19 | 258 | $7,656 | +$863.33 | 9.21c | $7,231 | $293.83 |
| 10-15→20 | 256 | $7,717 | +$970.59 | 10.30c | $7,283 | $280.40 |
| 10-16→21 | 220 | $7,758 | +$879.78 | 9.32c | $7,439 | $349.54 |
| 10-17→22 | 245 | $7,560 | +$649.59 | 7.25c | $7,376 | $404.40 |
| 合计 | **979** | $30,691 | **+$3,363.28** | **9.04c** | $7,439 | $404.40 |

- 四窗全部 **220–258 fills**，4/4 过 200-fill 门；realized 全正，edge
  9.04c，是合格的容量备选。
- 但当前 B（q200+premium67+tail5+low s150）同口径为 **+$3,765 /
  10.25c / 314–331 fills / maxDD $371.88**；B 的绝对额、单位 edge、
  成交数和回撤都更好。全带 s300 只保留为独立前向 A/B，不替换 B。
- 这也说明“全带更宽”并不自动更好：高带 0.90–0.95 的 67 股在 B 里
  被 5 股 tail 替代后，单位 edge 和尾部同时改善。

证据：`q200h2_s300_c1000_120h_q2_2026-10-25/`；
对照 `q200_tail5_s150_lowfirst_120h_q2_2026-10-25/`。

> **2026-10-26 supersession:** the `*_2026-10-25` numbers in §511–§519 were
> produced before the `gt.jsonl` condition repair and before real Gamma
> `closedTime` timestamps were available. They are retained as hypotheses
> only. Use §520.5 for the current causal B evidence; the old direct B
> directories are under `data/research/_quarantine_2026-10-26/`.

## 511. B 的 120h 窗口结束时点结算口径：4/4 realized 与 eq_mkt 都正，仍未到正式 gate（2026-10-25 19:2x CST）

此前 B 的 120h 用 `settle-cutoff 2026-10-27`，包含窗口结束后才落地的
结算，是上限。现在把每个窗口的 cutoff 改成窗口结束时刻，只计 120h 内
真实 0/1，剩余仓位保留为未决，用 `eq_mkt_end` 检查盯市权益：

| 窗口 | fills | realized | edge | eq_mkt_end | min_eq_mkt | maxinv | maxDD | 未决成本 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10-14→19 | 314 | +$987.29 | 10.57c | +$969.95 | −$224.83 | $7,253 | $230.24 | $309.11 |
| 10-15→20 | 309 | +$1,093.68 | 11.62c | +$1,036.68 | −$112.18 | $7,387 | $196.69 | $181.45 |
| 10-16→21 | 313 | +$914.65 | 9.76c | +$916.60 | −$306.05 | $7,419 | $365.17 | $92.32 |
| 10-17→22 | 331 | +$703.13 | 8.15c | +$696.34 | −$331.77 | $7,008 | $371.88 | $587.45 |
| 合计 | **1,267** | **+$3,698.76** | **10.07c** | 4/4 正 | — | $7,419 | $371.88 | $1,170.33 |

- 去掉未来结算后，B 仍然 **4/4 realized 正、4/4 eq_mkt 正、edge 10.07c**；
  这是比“全结算 +$3,765”更接近前向 gate 的历史证据。
- 但这不是正式 gate：历史 replay 仍是成交/队列模型，未决成本 $1,170
  （约买入额 3.9%），且 `min_eq_mkt` 四窗都为负（盘中回撤），说明
  120h 内仍会经历浮亏。正式 gate 必须由真实前向成交和真实结算裁决。
- 与目标同八窗约 **$196.48/天** 对照，B 在 $7.5k 下 120h 约
  **$188/天**，$10k cap 回放约 **$212/天**；绝对额接近/略超目标，
  但单位 edge 和尾部结构明显更好。该对照不是资本规模复制。

证据：`q200_tail5_120h_cutoff_end_2026-10-25/`。

## 512. 目标最新 4h 仍是宽双边小单 desk；没有新的可复制信号（2026-10-25 19:1x CST）

抓取目标 **2026-10-25T06:00Z–10:00Z（4h）** 的完整活动窗口：

| 项目 | 数值 |
|---|---:|
| TRADE / MERGE / CONVERSION / REDEEM | 1,023 / 282 / 50 / 21 |
| NO BUY | 554 fills / 2,845.9 股 / $2,155.90 / 均价 0.758 |
| YES BUY | 469 fills / 2,711.5 股 / $551.27 / 均价 0.203 |
| 单笔中位 | 5 股 |
| MERGE 金额 | $2,027.87 |

- 目标仍然同时买便宜 YES 和高价 NO，再靠 MERGE/CONVERSION 回收；这不是
  单一 NO carry，也不是可跟单的 YES 信号。
- 我们的 B 只做 NO 0.80–0.95 的窄带，目标是宽得多的双边账本。目标最新
  4h 的行为没有改变“YES 选择器不可复制”的结论，也没有产生新的过滤信号。
- 这份窗口只用于行为核对，不含完整结算，不能用于 P&L 或参数调整。

证据：`data/activity_windows/2026-10-25_1800_4h.jsonl`。

## 513. B 的八窗事件集中度：214 事件 196 正，top1 8.98%、top5 31.77%（2026-10-25 19:2x CST）

对 B 的八窗 `event_pnl` 可归因子集聚合（不是全账本 realized）：

| 指标 | 结果 |
|---|---:|
| 事件数 / 正 / 负 | 214 / 196 / 18 |
| 事件 P&L 合计 | +$1,177.08 |
| 最差事件 | −$151.41（Shanghai 10-20） |
| top1 / top5 | $105.67 / $373.95 |
| top1 / top5 占比 | **8.98% / 31.77%** |
| 事件 P&L p05 / 中位 / p95 | −$6.18 / +$2.40 / +$35.28 |

- 正事件占 91.6%，不是单一事件撑起；但 top5 仍占 31.8%，尾部集中度
  高于 30 天 gate 的 25% 参考线，需由前向 cohort 复核。
- 最差事件 −$151.41 小于 $500 事件 cap，说明事件 cap 在历史路径上有效；
  但不能保证未来单事件不触及 cap。

证据：`q200_tail5_s150_lowfirst_q2_2026-10-25/` 的 `summary.event_pnl`。

## 514. 严格 cutoff-end 的三段 OOS：+$90.58 / 2.69c / 2-of-3，未决 $1,654（2026-10-25 19:3x CST）

把 10-13、10-22、10-23 三段 OOS 的 `settle-cutoff` 改成各自窗口结束
时刻，只计窗口内真实落地的 0/1；未决仓位保留，不用未来结算补洞：

| 窗口 | fills | 买入 | realized | edge | eq_mkt_end | 未决成本 |
|---|---:|---:|---:|---:|---:|---:|
| 10-13→14 | 14 | $499 | **−$5.03** | −0.86c | **−$24.28** | $467.53 |
| 10-22→23 | 47 | $915 | +$37.71 | 3.45c | **−$3.13** | $607.17 |
| 10-23→24 | 98 | $1,379 | +$57.90 | 3.43c | +$35.99 | $579.24 |
| 合计 | **159** | $2,793 | **+$90.58** | **2.69c** | **1/3 正** | **$1,653.93** |

- 之前“全结算”OOS 的 **+$195.27 / 3-of-3** 依赖窗口结束后的结算，
  是上限；严格 cutoff-end 只有 **+$90.58 / 2-of-3**，且 eq_mkt 只有
  1/3 正。不能把全结算数字当成 120h 已实现。
- 未决成本占买入 **59.2%**，说明 24h 窗口对 B 太短：大量低带/尾部仓位
  在窗口结束时尚未落地。120h cutoff-end 回放仍 4/4 正，是因为 5 天
  窗口给了结算时间；这也说明 24h OOS 不能单独裁决 120h gate。
- 事件集中度也偏高：47 个可归因事件中 43 正，但 top1 占 28.4%、
  top5 超过合计（负事件抵消）。方向为正，不足以宣称稳定。
- 结论：B 的 120h/30d 前向 gate 仍是唯一正式裁决；这段严格 OOS 只把
  “全结算 OOS”从强证据降为方向性证据，不改参数、不改 gate。

证据：`q200_tail5_oos_cutoff_end_2026-10-25/`。

## 515. B 的价带拆账：0.80–0.90 贡献约 88% 利润，0.90–0.95 主要是容量填充（2026-10-25 19:4x CST）

用 B 四个 120h 窗的 fill 与 settled 缓存做价带拆账（全结算口径，
不是 cutoff-end gate；未决单列）：

| 价带 | fills | 股数 | 成本 | P&L | 单位 edge | 利润占比 |
|---|---:|---:|---:|---:|---:|---:|
| 0.80–0.85 | 520 | 21,442.7 | $16,586.9 | **+$2,301.47** | 10.73c | 61.1% |
| 0.85–0.88 | 129 | 5,731.9 | $4,939.4 | +$614.88 | 10.73c | 16.3% |
| 0.88–0.90 | 93 | 3,526.1 | $3,125.8 | +$400.29 | 11.35c | 10.6% |
| 0.90–0.92 | 167 | 4,344.0 | $3,942.3 | +$378.04 | 8.70c | 10.0% |
| 0.92–0.95 | 358 | 1,701.5 | $1,590.9 | **+$70.64** | **4.15c** | **1.9%** |

- 0.80–0.90 合计约 **+$3,316.64 / 88.1%**，是真正的 edge 来源；
  0.90–0.92 还有 8.70c，0.92–0.95 只有 4.15c，却占了 **28% 的 fills**。
- 这解释了为什么 tail5 是“容量填充”而不是利润引擎：它让 120h fills
  从 q8090 的 186 提到 314–331，但只贡献约 1.9% 的 P&L。放大 tail
  只会增加低 edge 成交和尾部风险，不应为了 fills 加 size。
- 0.90–0.92 的 67 股仍有 8.70c，保留合理；0.92–0.95 的 5 股是
  最小可执行剂量，不能加到 20 股（§501.3 已显示 OOS 转负）。
- 拆账使用全 settled 缓存，未按 cutoff-end 过滤；它用于理解利润来源，
  不替代 120h/30d gate。

证据：`q200_tail5_120h_cutoff_end_2026-10-25/` 的 fills + settled；
`q200_tail5_s150_lowfirst_2026-10-25/weights_q2.json`。

## 516. 0.88–0.90 从 200 提到 300：edge 升到 10.31c，但绝对额只有 +$1,359，关闭（2026-10-25 19:5x CST）

只把 q 的 0.88–0.90 从 200 提到 300，其余 B 参数不变；八窗 2× FIFO、
dedup、strict 0/1：

| 2× 八窗 | fills | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| B（0.88–0.90 = 200） | 617 | 16,530.7 | **+$1,481.88** | 8.964c | 7/8 | −$51.71 | $2,867 | $307.27 |
| fav300（0.88–0.90 = 300） | 611 | 13,186.9 | +$1,359.17 | **10.307c** | 7/8 | **−$25.56** | **$1,999** | **$200.63** |
| 增量 | −6 | −3,343.8 | **−$122.71** | +1.343c | 0 | +$26.15 | −$868 | −$106.64 |

- 0.88–0.90 实际只多 25 股（1,863 对 1,838），因为共享 cap 下更大的
  挂单挤掉了低带/其它 q 腿；总股数反而少 3,344。
- edge 和尾部确实改善，但绝对额低于预注册 $1,600 门，且低于 B。
  这是“提高单位质量、牺牲容量”的典型，不是主候选。关闭 fav-size
  分支，不再扫 250/350。

证据：`q200_tail5_fav300_8w_2026-10-25/`、
`prereg_q200_tail5_fav300_8w_2026-10-25.json`（已标 REJECTED_ABSOLUTE）。

## 517. B + low s300/$1000：低带只多 512 股，绝对额反降，关闭（2026-10-25 19:2x CST）

保持 B 的 q200/premium67/tail5 不变，只把低带从 s150/$500 提到
s300/$1000；八窗 2× FIFO、dedup、strict 0/1：

| 2× 八窗 | fills | 股数 | realized | edge | 正窗 | 最差窗 | maxinv | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| B（low s150/$500） | 617 | 16,530.7 | **+$1,481.88** | 8.964c | 7/8 | **−$51.71** | $2,867 | $307.27 |
| B + low s300/$1000 | 602 | 17,053.2 | +$1,443.72 | 8.466c | 7/8 | **−$84.65** | $3,152 | $363.45 |
| 增量 | −15 | +522.5 | **−$38.16** | −0.498c | 0 | **−$32.94** | +$284 | +$56.18 |

- 低带股数只多 522.5（8,683→9,196），但绝对额少 $38.16，最差窗
  从 −$51.71 恶化到 −$84.65；更大的低带挂单挤掉了 q 腿，并没有增加
  净容量。按预注册 FAIL，不跑 120h、不扫 s200/s400。
- 这与 full-q s300/$1000 的结果不同：full-q 的 q 带更宽，能吸收低带
  增量；B 的 q 带已经接近 cap，低带放大只会替换更优成交。

证据：`q200_tail5_low300_c1000_8w_2026-10-25/`、
`prereg_q200_tail5_low300_c1000_8w_2026-10-25.json`（已标 REJECTED_ABSOLUTE）。

## 518. B 的 30 天事件/日块 bootstrap：p05 +$4,791，无负路径（2026-10-25 19:3x CST）

用 B 的八窗 `event_pnl` 做 20k 次 city-date event bootstrap 和 day-block
bootstrap（$7.5K cap，未决成本首日扣除；不含盘中 mark）：

| 口径 | 利润中位 | p05 | p01 | 最差 | 负路径 | maxDD 中位 | maxDD p05 | 25% 回撤概率 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| event bootstrap | **+$6,012** | **+$4,791** | +$4,295 | +$2,998 | **0%** | −$91 | −$273 | **0%** |
| day-block | +$5,463 | +$4,203 | +$3,692 | +$2,439 | **0%** | −$61 | −$184 | **0%** |

- 观测 214 个事件、8 个窗口；事件 P&L 均值 +$6.92、中位 +$3.25、
  p05 −$6.18、最差 −$148.15。最差日 −$61.33。
- 这是**已实现事件的 lower bound**，不含盘中浮亏和未决 mark；不能替代
  120h/30d 前向 gate。它说明 B 的尾部比目标先验压力（p05 edge 3.89c、
  maxDD p05 −$844）更轻，但不能据此上调资金或 cap。
- 与 tail5 的事件 bootstrap p05 $4,059 相比，B 的 p05 更高；但 B 的
  maxDD p05 更深（−$273 对 −$150）。B 是“更高收益、稍高回撤”的版本。

证据：`q200_tail5_30d_event_risk_2026-10-25.json`。

## 519. B 的实盘执行 parity：12/12 行完全一致（2026-10-25 19:3x CST）

用当前 B 影子状态（state age 27.7s）跑
`combined_live_preview.py --profile b`：

| 检查 | 结果 |
|---|---:|
| 影子活动报价 / 实盘目标行 | 12 / 12 |
| missing / extra | **0 / 0** |
| off-grid / undersized | **0 / 0** |
| 共享预算 / 事件 cap | **PASS / PASS** |
| 目标 notional / max event usage | $1,479 / $495 |
| `live_combined.py --profile b --show-config` | q200/fav200@0.80/premium67@0.90/tail5@0.92, low s150 m3, low-first, $7.5k/$500/300 |

- 实盘执行层不再需要复制策略公式：`live_combined.py` 和
  `combined_live_preview.py` 都直接调用 `combined_shadow.quote_combined`，
  参数集中在 `combined_live_preview.B`。
- `test_live_combined.py` + `test_combined_live_preview.py` 共 **18 passed**；
  `test_forward_h12_watch.py` 共 **16 passed**，B 在 2026-10-30 10:30Z
  被 gate runner 正确列为 due。
- 前向心跳：B 从官方首报价 10:27:03Z 到 11:28:51Z 共 **62 points /
  1.03h**，最大间隔 **61s**，**0 个 ≥90s 缺口**，gap 0.00%；账本
  `ledger_audit` 为 real mismatch 0 / stale 0 / dup 0 / OK。
- 这关闭的是执行 parity 缺口，不是策略 gate；B 仍必须等真实 120h/30d
  前向成交与结算，仍 **NO-GO、不碰真钱**。

证据：`scripts/combined_live_preview.py`、`scripts/live_combined.py`、
`/tmp/b_preview.json`（临时只读预览）、
`forward_gap_all_2026-10-25T1930Z.json`。

## 520. 2026-10-26 全链路数据审计：gt condition 污染、sweep 队列、结算缓存与 B clean 重跑

这是一次**口径修正**，不是新参数实验。旧 B 数字（8.964c / 10.247c）以及
2026-10-25 之前所有使用 `gt.jsonl` 的历史回测，均不得再引用。

### 520.1 找到并修复的代码问题

- **钱包级 sweep**：`shadow.process_prints()` 和 `pair_shadow_replay.py` 现在按
  `(ts, asset, wallet, side)` 合并 tape；同一钱包同一秒多价位是一个 taker
  sweep，不同钱包同秒是独立订单。
- **sweep 队列消耗**：queue-ahead 吃掉的量现在跨报价档累计（`used += eaten`）。
  旧代码会让较低报价档重复使用已经被队首消耗的 sweep 量，产生幽灵成交。
- **gamma `endDate`**：不再无条件阻止报价。香港市场在 gamma endDate 之后仍
  `closed=false / accepting_orders=true`，真实可交易性只能由 CLOB/盘口决定；
  只有显式 horizon 过滤才使用 endDate。
- **sweeper condition 污染**：gamma 的 `market=` 过滤曾返回其他市场的成交，
  旧 sweeper 把每笔成交都盖上当前查询市场的 conditionId。现在逐笔校验
  `asset in {row.yes, row.no}`，外来 asset 直接丢弃。
- **loader 防御**：`fill_model.load_prints()` 用 asset 作为成交身份并回填权威
  condition；`shadow.collapse_prints()` 同一 asset 跨 condition 只保留一份；
  `queue_replay.load_prints()` 用 asset→condition 映射纠正旧行。
- **结算缓存污染**：测试曾把 `0xwinner` 写进 `data/settled_cache.json`。现在
  只接受 `0x` + 64 hex 的真实 conditionId；缓存已从 `data/raw` 重建。
- **天气历史缓存**：`city_history()` 曾永久复用 10-14 的文件，导致
  `gate_scorecard` 对最近 14/60 天返回 0 个已结算 bucket、验收节点 5 失败。
  现在缓存 6h 过期；10-20、10-21、10-22 报告重跑后均为 **6/6 ACCEPTED**，
  10-22 的 gate scorecard Brier 为 **0.0685**。
- **live/paper 顺序**：live 的 redeem 移到 quote/reconcile 之后，与 paper 的
  “先处理报价/成交、后结算”一致；部分成交保留 residual；保护性撤单失败时
  不推进 fill cursor。
- **maker 边界**：`quote_engine.quote_bucket()` 现在保证普通报价严格低于卖一，
  1 tick 价差不会生成会被 post-only 拒绝的 BUY-at-ask；配对补全/hedge 分支
  重新启用腿时也必须落在合法 tick 上，禁止 0 价格和越过卖一。
- **配对补腿库存**：pair completion 只按未配对差额（`need_yes` / `need_no`）
   补腿，不再把整条对侧持仓当作缺口；所有普通 sizing 之后还会再次把补腿
   尺寸限制到未配对数量，避免 `fav_size` 把 5 股补腿放大成 200 股裸仓。
- **mark cutoff**：48h/72h 回放的成交仍只到窗口 end，但最终 mark 和 coverage
  改用 `settle_cutoff` 时点的最新盘口。旧代码用窗口 end 的盘口，导致 48h/72h
  的 mark 和覆盖率错误。
- **fresh/stale mark 分离**：最终 mark 还要满足 `mark_cutoff - book.ts <=
  mark_max_age`（默认等于 `book_age`）。fresh mark 才进入 `mark_pnl` 和
  headline `total`；超过年龄的盘口只进入 `stale_mark_pnl` /
  `total_with_stale_marks`，不能混入 P&L。旧 fresh 前目录因此被隔离。
- **recorder universe**：不再仅按 gamma `endDate` 丢弃市场。现在优先使用
  gamma `acceptingOrders`；缺字段时给 48h 显式宽限，`acceptingOrders=False`
  立即剔除。避免香港等 CLOB 仍开放的市场提前停止采集。
- **research tape 冻结**：37 个窗口统一使用
  `data/research/_frozen/tape_20261025T1850Z/`，避免 live tape 在重跑期间增长
  造成同一窗口结果漂移。
- **独立审计扩展**：`audit_replay.py` 现在逐笔核对 tape print 存在性、
  wallet/side、报价时盘口时间、book age、tick 网格、post-only 边界、
  `mark_cutoff` 和真实结算时间；它还从 books 独立重建 cutoff 的
  fresh/stale/unknown mark，并和 summary 逐项对账。

### 520.2 数据清理

- 清理前的 `gt.jsonl` 有 720,317 行；重写 63,138 条错误 condition、删除
  63,138 条重复成交。冻结研究快照
  `data/research/_frozen/tape_20261025T1850Z/` 为 **662,480** 行；
  asset→condition 不一致 0、完整键重复 0、坏 JSON/非法价格/非法 size 0。
  原文件备份在
  `data/research/_quarantine_2026-10-25/gt.jsonl.before_condfix_20261026`。
- 冻结 `trades.jsonl`：**115,393** 行，asset→condition 不一致 0、重复 0。
- 冻结 `books.jsonl`：**5,237,648** 行，坏 JSON 0、价格非法 0、bid>ask 0；
  最新 **8,618** 个条件。
- 冻结 `universe_hist.jsonl`：**1,012** 个快照、**1,315,330** 行、
  **10,060** 个唯一条件，bad end 0、快照内重复 0。
- `data/settled_cache.json`：**19,136** 条，非法 ID 0、冲突 winner 0；
  真实 `closedTime` sidecar **5,749** 条。B allow-list 中已结算条件
  missing 0；仍有 **205** 个 allow-list 条件未解析。
- 115 个 state 的 tape offset 无越界。
- `data/weather/*.stale`（46 个 2026-10-14 旧缓存）和未使用的
  `universe.json.bak_before_rebuild_*` 已移入
  `data/research/_quarantine_2026-10-26/stale_weather_cache/` 与
  `legacy_tape_backup/`。
- 旧 `final_audit_2026-10-26_cutoff*` 三个目录已移入
  `data/research/_quarantine_2026-10-26/pre_mark_cutoff/`；原因是窗口 end
  取 mark 且使用增长中的 live tape，不是冻结快照。
- 旧 `final_audit_2026-10-26_frozen/` 已移入
  `data/research/_quarantine_2026-10-26/pre_fresh_mark/`；它虽然用了
  cutoff 时点，但仍允许任意老的盘口进入 headline，48h/72h 的残仓 mark
  全部是 stale。当时有效目录是
  `final_audit_2026-10-27_frozen_tickprovenance/`；当前有效目录已更新为
  `final_audit_2026-10-27_frozen_settlementfix/`。
- 配对补腿修复后，用同一冻结快照重跑 37/37 窗口：`fills`、`settled`、
  effective config 和全部财务字段逐项一致；只有 13/37 窗口的报价行数变化。
  但该 pairfix 结果本身又被 `vol24` 因果快照修复取代：37/37 报价数、25/37
  成交数、28/37 财务字段变化。pairfix 目录已移入
  `data/research/_quarantine_2026-10-26/pre_volcausal/`，只作历史对照；
  更早的 pre-pairfix fresh 目录仍在 `pre_pairfix_quote/`。
- 明确失效的旧回测目录已移入 `data/research/_quarantine_2026-10-25/` 与
  `data/research/_quarantine_2026-10-26/`，并写了原因；不再作为证据。
- 机器可读快照：`data/DATA_QUALITY.json`；研究快照的 SHA256/行数在
  `data/research/_frozen/tape_20261025T1850Z/manifest.json`。

### 520.3 B clean 全结算上限（已隔离，不是 gate 口径）

配置不变：q 200、premium 67@0.90、tail 5@0.92、low 150@0.80–0.85/24–48h/
min-edge 3c、low-first、$7.5k / $500 / 300 条件、weather gate、2× queue、
wallet sweep dedup。该次运行把 `settle-cutoff` 固定为 2026-10-27T12:00Z，
会把窗口结束后才落地的结算也计入，因此只是**全结算上限**。原目录已移到
`data/research/_quarantine_2026-10-26/noncausal_full_settlement/`；下表只保留
作历史对照，不能当作 8 窗/OOS/120h gate 结果。

| 口径 | fills | 股数 | 买入成本 | realized | edge | 正窗 | maxDD | maxinv |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 8 窗 | 751 | 20,960.93 | $17,139.95 | **+$1,518.20** | **7.243c** | **7/8** | $331.78 | $3,300.00 |
| OOS 10-13/22/23 | 198 | 4,623.40 | $3,829.66 | **+$257.16** | **5.562c** | **3/3** | $67.78 | $1,620.44 |
| 120h ×4 | 1,293 | 38,179.31 | $31,100.27 | **+$2,801.35** | **7.337c** | **4/4** | $479.72 | $7,480.33 |

- 该上限口径下 15 个窗口的 `settlement_coverage=1.0`，但这是用未来结算
  填出来的，不能作为因果覆盖证据。
- 8 窗唯一负窗仍是 10-21：**−$35.05 / −1.284c**；OOS 三窗全正，10-22 为
  **+$59.80 / 4.271c**（旧污染口径曾把它写成负或高估）。
- 旧 B 数字作废：617 fills / +$1,481.88 / 8.964c 与 1,267 fills / +$3,765 /
  10.247c 都不能再引用。

### 520.4 paper / live parity

- `combined_live_preview.py --state-dir ... --profile b`：shadow active 与
  live target 完全一致，`row_parity exact=true`、`kept_parity exact=true`，
  missing/extra 0，预算和 event cap 均 PASS（逐行一致；行数随行情变化）。
- `live_combined.py --profile b --shadow-state ...` dry-run：最新快照
  kept，`placed` 与当前行情一致，off-grid/undersized 0，未创建 live state。
- `queue_replay.py --mode queue --validate` 在 B 最近 120 分钟的 5 笔成交上
  重放为 **5/5 matched（100% coverage；replay-only 0 / missed 0）**；FIFO
  队列吸收 15/416 股到达报价位的 print，按设计只会更保守。
  `ledger_audit` 对 B 为 real mismatch 0 / stale 0 / dup 0。
- **2026-10-26 13:4x queue parity 审计：** 37 窗证据的 `queue_mult=2.0`
  已写入 `provenance.json`；当前 B paper 进程未带 `--queue-mult`，实际为
  1.0，且 `state.json` 没有 config 指纹。`live_combined.py --profile b
  --check-live-gates` 因此报 `paper_config_ok=false`。`combined_shadow.py`
  已新增 `--queue-mult` 和 `state.json.config`，watchdog B 命令已改为
  `--queue-mult 2.0`；当前进程不重启，等计划重启后才算干净前向样本。
- 截至 2026-10-26 18:18 CST，B paper 从官方首报价 `2026-10-25T10:27:03Z`
  起已有 **244 fills / 41 个持仓**，库存成本 **$2,319.59**。`audit_fills.py`
  为 0 violation（37 笔 interval 已修剪、print provenance 通过）；
  `ledger_audit.py` real mismatch 0 / stale 0 / dup 0。执行层已接到真实成交，
  但样本远未达到 120h/30d gate。当前进程仍运行 `max_mid` 修复前的内存代码，
  forward 样本属于混合配置，不能当作干净 gate 样本。

### 520.5 冻结磁带 + 真实 closedTime + cutoff mark（当前有效历史口径）

2026-10-26 新增 `scripts/fetch_resolution_times.py`，从 Gamma 的
`closedTime` 取得真实关闭时间；回放新增 `--resolution-times`，只有
`closedTime <= settle-cutoff` 的 winner 才能结算，缺时间戳一律未决。

随后又修了两个会让结果不可复现/不可审计的问题：

1. **mark 用错时点**：旧 48h/72h 回放成交只到窗口 end，但最终 mark 也用
   窗口 end 的盘口；现在成交仍只到 end，mark/coverage 改用 `settle_cutoff`
   时点的最新盘口。
2. **live tape 漂移**：同一批窗口重跑期间 live tape 仍在增长，晚到的历史
   print 会改变 fill 数。现在 37 个窗口统一使用冻结快照
   `data/research/_frozen/tape_20261025T1850Z/`（含 tape、pyes、settled、
   resolution sidecar 和 allow-list），SHA256/行数见其 `manifest.json`。

当前证据：`data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/`。
该目录在历史 `vol24` 前视、`max_mid`、cycle 边界 `_mid_hist`、窗口内结算
之外，又修复了 **tick 历史前视、报价/结算顺序、同周期合并时序和 paper
2h 迟到成交可见性**，并用补充 settlement 快照修复 8 个漏掉 `closedTime`
条件。旧版 37 窗有
**1,607/4,641 笔成交**使用了成交时不可知的 tick（115 个条件、37/37
窗口）；旧审计只验证记录 tick 的网格，无法发现未来 tick。修复后
**10/37 payload 经济字段变化**。进一步的 arrival 审计发现 8 个独立
fill sweep（27 条 payload fill）只在 `gt.jsonl` 中晚于成交 2 小时到达，
实时 `trades.jsonl` 未捕获；paper 会丢弃，因此本轮将其排除。独立
`audit_replay.py` 为 37/37 audited、0 errors，4,515 笔成交的因果 tick
全部一致且无缺失、0 笔违反 2h 可见性。旧 tickcausal 目录已隔离到
`data/research/_quarantine_2026-10-26/pre_paper_arrival/final_audit_2026-10-26_frozen_tickcausal/`；
上一版 tickprovenance 已隔离到
`data/research/_quarantine_2026-10-27/pre_gracesettle/`；上一版 gracesettle
隔离到 `data/research/_quarantine_2026-10-27/pre_resolutionfix/`；上一版
resolutionfix 隔离到 `data/research/_quarantine_2026-10-27/pre_settlementfix/`。
当前 settlement-fixed 证据相对 resolutionfix 只改变 48h/72h `b23_oos`
（Houston 各 +$5.5471），严格口径和 maxDD 不变。更早的 cycle/settle、
max_mid、`vol24`、pairfix 和 fresh-mark 目录仍在各自 `pre_*` 目录。

**严格窗口 end（24h 窗口基本未结算，不能把 mark 当 realized）：**

| 口径 | fills | 股数 | 买入成本 | realized | fresh mark | total | stale mark | total incl. stale | realized edge | total edge | total 正窗 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 8 窗 | 718 | 19,793.56 | $16,211.60 | **+$22.78** | -$411.46 | **-$388.68** | -$29.00 | -$417.67 | +0.115c | **-1.964c** | 3/8 |
| OOS 10-13/22/23 | 189 | 4,273.84 | $3,538.84 | **+$3.79** | -$157.91 | **-$154.11** | +$11.79 | -$142.32 | +0.089c | **-3.606c** | 0/3 |
| 120h ×4 | 1,794 | 50,858.19 | $41,619.98 | **+$2,186.31** | -$413.91 | **+$1,772.39** | +$191.49 | +$1,963.89 | +4.299c | **+3.485c** | 4/4 |

- 24h 窗口的 low sleeve 持有 24–48h 到期仓位，窗口结束时大多未结算；因此
  strict-end 的 realized 接近 0 不是策略收益，而是剩余仓位。strict 8 窗
  realized 是 8/8 正，但 headline total 只有 3/8 正；strict OOS realized
  是 2/3 正，但 headline total 是 0/3 正。旧 `edge` 是 realized/买入股数，
  不是 total edge；当前 v2 汇总显式输出 `realized_edge_c` 与
  `total_edge_c`，严格 8 窗两者分别为 **+0.115c / -1.964c**。
- 120h 的 due coverage 仅 **77.75%–97.93%**，未决成本 **$13,589.72**；仍不是
  正式 gate。窗口内共结算 **455** 次，释放成本 **$26,341.00**，贡献
  **+$2,121.28**；修复后容量为 **1,794 fills**、realized edge **4.299c**、
  total edge **3.485c**；旧
  tickcausal 的 1,797 fills / 4.346c 也已作废。
- 覆盖率滞后压力（按 endDate 把最近 L 小时到期仓位视为未决，不是实测 UMA
  延迟）在 36h 为 **58.45%–63.52%**；它只作风险诊断，不进入 headline。
- 独立 `audit_replay.py` 从 fill log 重算 fills、buy cost、merge、
  settlement、residual、max inventory、event cap，并从 books 独立重建
  cutoff 的 fresh/stale/unknown mark；同时逐笔核对 print provenance、报价
  盘口、book age、因果 tick、post-only、mark cutoff：**37/37 窗口 OK**。
- 全量回归 `python3 -m pytest -q scripts`：**503 passed**；`compileall` 和
  `git diff --check` 通过。另跑 14 个显式 `main()` 回归文件均通过。
- 2026-10-26 18:26 CST 活跃树复扫：30,069 个 JSON + 288 个 JSONL、24,693,074
  行；严格解析同时拒绝重复键和 NaN/Infinity；49 个旧非标准转义 JSON 全部可由
  `pmlib._loads` 读取，0 个不可读、0 个坏 JSONL 行、0 个重复键、0 个 API
  错误 payload、0 个活跃 tmp。18:28 CST 再扫 live tape：708,249 条权威
  print / 123,786 条独立成交 / 5,618,004 条盘口 / 1,071 个 universe 快照
  （1,404,129 行）：0 坏字段、0 重复 full key、0 条件错配、0 crossed book、
  0 时间戳逆序、0 快照内重复、0 asset/condition conflict。
  跨源去重复核：冻结磁带 114,780 个 `(ts, asset, price, size, side)` 基键
  同时存在于 gt/trades，其中 520 个基键在 gt 有多个 wallet；trades 只带
  其中一个 wallet，disjoint wallet 集合为 **0**。live tape 为 521 个、
  disjoint 仍为 0。因此 `fill_model.load_prints` 丢弃 trades 重复行不会
  丢掉任何独立 wallet；paper 的 full-wallet dedup 与回放看到相同行。
  `live_combined.py --profile b
  --check-live-gates` 仍因旧 B paper 指纹/queue、forward gate 与判据 1
  方向不一致而退出 2；`final_audit.py` 为
  **NOT READY（supervision + CLOB registration probe）**，coverage 已 100%。
- 严格 JSONL 读取还抓到一个冷启动边界 bug：`ContextLoader` 用
  `filesize - 8MB` 作为字节种子时可能落在半行，旧代码会静默跳过，新代码会
  拒绝。现在先对齐到下一个完整行，并只对真正的 mid-line offset 打 WARN；
  `test_live_combined.py` 覆盖半行种子与正常边界两态。

**24h/OOS + 48h 结算宽限（数据驱动的持有期敏感性，不是正式 gate）：**

5,749 个已解析 B 条件中 99.3% 在 endDate 后 48h 内关闭；90 分位 41.6h，
95 分位 43.7h。用 `cutoff = end + 48h` 重跑：

| 口径 | fills | 股数 | 买入成本 | realized | fresh mark | total | stale mark | total incl. stale | edge | total 正窗 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 8 窗 + 48h | 718 | 19,793.56 | $16,211.60 | **+$1,015.40** | $0 | **+$1,015.40** | +$206.85 | +$1,222.26 | **5.130c** | **7/8** |
| OOS 10-13/22/23 + 48h | 189 | 4,273.84 | $3,538.84 | **+$307.03** | $0 | **+$307.03** | +$25.39 | +$332.42 | **7.184c** | **3/3** |

- 8 窗唯一负窗仍是 10-21：**-$36.64 / -1.374c**。
- 48h 的 due coverage 为 8 窗 **50.76%–100%**、OOS **89.31%–100%**；
  8 窗未决成本 **$2,107.94**，OOS **$126.55**。所有残仓盘口
  都超过 `mark_max_age`，所以 headline total 等于 realized；stale mark
  只作诊断，不冒充 realized 或 fresh mark。
- 72h 宽限敏感性：8 窗 **+$1,168.96 / 5.906c / 7/8 正**，OOS
  **+$332.64 / 7.783c / 3/3 正**；8 窗未决成本 $216.36，coverage
  **90.74%–100%**；OOS 未决成本 $0、coverage **100%–100%**。72h 残仓也全是
  stale mark，headline total 等于 realized。
- 48h/72h 宽限不是 120h/30d gate，也不改变 B 前向样本仍不足的事实。
- 旧 `final_audit_2026-10-26_cutoff*` 的 5.580c/7.113c/coverage=1.0
  已作废并移入 `data/research/_quarantine_2026-10-26/pre_mark_cutoff/`。
- 旧 `final_audit_2026-10-26_frozen/` 的 -$508.01 / +$1,411.48 /
  +$1,525.13 是把 stale mark 加进 headline 的结果，已移入
  `pre_fresh_mark/`；当时 headline 分别为 -$384.21 / +$1,015.40 /
  +$1,168.96；最终 grace-settle 重跑后 strict 8 窗为 -$388.68，其余不变。

### 520.6 仍未解决 / 已核查排除（不得隐瞒）

- 旧 `data/shadow` / `data/shadow_vg` 的事件日志仍有 **175 / 176 组**历史重复
  fill（旧崩溃重启和旧 sweep 口径遗留），且 `audit_fills.py` 另报 **166 /
  156 组** booked size 超过同一 print size。它们与 state 内部一致，但无法在
  不重放历史报价区间的情况下无损重算，已标记为 legacy；新 B 不使用它们，
  也不得把这两条旧臂的 P&L 当作 B 证据。当前 B 单独审计为 0 interval
  violation、0 pair-cap violation、0 fill-size oversize、ledger 0 mismatch。
- 10-23 / 10-24 cohort 已在 11:10/11:14 达到 **159/159 (100%)** 和
  **135/135 (100%)**。此前卡住的 16 个香港市场现均为 CLOB closed，
  16/16 winner 与 `settled_cache` 一致；旧 unresolved 快照已隔离到
  `data/research/_quarantine_2026-10-26/stale_unresolved_hongkong/`。
  10-25 已到 **30/30**：Chicago 74-75F、Mexico City 21C、LA 58-59F 均已
  closed 且为 No winner；LA 于 16:19 CST 完成 final 结算，winner 与
  `settled_cache` 一致。核验快照：
  `data/research/end_horizon/settled_10-25_clob_2026-10-26T0831Z.json`；
  `post_settle_2026-10-25.done.json` 为 final=true、30/30。
  `CONCLUSION_READY` 仍为 false，原因现在是 **判据 1 方向不一致**
  （10-21、10-22）。
- **已排除：** 74 个 `closedTime < endDate` 已逐例核对，全部是 Wellington；Gamma 均为
  `closed=true / acceptingOrders=false / umaResolutionStatus=resolved`，
  且 outcomePrices 为确定的 0/1。回放还要求 `endDate <= settle_cutoff`，
  所以实际记账不会早于名义 endDate；这不是未解决的数据污染。
- `final_audit.py` 现为 **NOT READY（3 项失败）**：B fill replay（新账本 0
  fills）、live forward gates、live conclusion ready；coverage、batches、
  acceptance、criterion1、batch deltas、verdict rule、prereg hashes、ledger、
  fills、arms、live paper config、supervision 均 PASS。
  `batch_summary.py` 的 FINAL-GATE 显示 READY，
  但它使用 legacy `data/shadow` / `shadow_vg` 臂（166 / 156 组 oversize），
  不是干净 B gate；CONCLUSION-READY 因判据 1 方向不一致而拒绝。不能把
  “FINAL-GATE READY”误写成“可以上资金”。
- 2026-10-26 18:26 CST 再次扫描活跃 JSON：15:16 与 16:15 写入的 2 个
  API error cache 已分别移入
  `_quarantine_2026-10-26/error_payloads_2026-10-26_1516/` 和
  `_quarantine_2026-10-26/error_payloads_2026-10-26_1615/`（含哈希清单）；
  49 个非标准转义历史文件经 `pmlib._loads` 全部可读，活跃错误载荷为 0；
  30,069 个 JSON + 288 个 JSONL、24,693,074 行的严格扫描为 0 bad、0
  重复键、0 NaN/Infinity、0 活跃 tmp。
- 新 B 账本的 120h gate 在 **2026-10-31T19:17:25Z / 2026-11-01 03:17:25
  CST**，30d gate 在 **2026-11-25T19:17:25Z / 2026-11-26 03:17:25 CST**；
  旧 10-30/11-24 时钟已随 1x 账本作废。在此之前仍 **NO-GO、不上真钱、
  不上杠杆、不改参数**。

**最终判定：NO-GO。** 冻结磁带上严格 cutoff 的 120h 历史 edge 为
**4.299c、4/4 正 / +$1,772.39**；48h 宽限的 8 窗为 **5.130c、7/8 正**，OOS
**7.184c、3/3 正**；72h 8 窗为 **5.906c、7/8 正**，OOS **7.783c、
3/3 正、100% coverage**。但严格 8 窗 headline
total 只有 3/8 正、严格 OOS 0/3 正；新 B 前向账本刚重置，当前 **0 fills /
0 持仓**，只有 13/13 报价计划 parity，fill-level 前向 parity 尚无样本，
双 gate 未过、
48h/72h 覆盖率也未满；不能据此解锁实盘。旧 7.24c / 7.34c / 全结算
coverage=1.0 的数字全部降级为上限对照。

### 520.7 2026-10-26 19:10 CST：门禁去折叠、结算重开仓与数据规范化

本轮继续逐节点审计后修了四个问题：

1. **`final_audit.py` 不再把预检折叠成一个 supervision 失败。** 它现在解析
   `verdict_preflight.py` 的每一行 FAIL，并独立加入 B 的 live gates、B
   ledger、B expected-vs-booked fill audit 和 B `audit_fills.py` 重放。最新
   输出为 **6 failing**：live forward gates、live paper config、live
   conclusion ready、supervision、preflight prereg[2026-10-26]、preflight
   CLOB。此前“两个 FAIL 但最后写 1 failing”的误导性汇总已消除。
2. **一次性任务不再被要求永久常驻。** `verdict_preflight.check_supervision`
   对已有完成标记的 `oos_watch` 跳过 PID 要求；对仍在跑但 argv 非 canonical
   的进程明确报 `noncanonical argv`，不再只写 `:0`。B 的 1x 进程因此被
   准确标出，而不是伪装成“进程死了”。
3. **`batch_summary.py` 的 FINAL-GATE 明确标注 LEGACY A/B ONLY; NOT B。**
   它只读 `data/shadow` / `data/shadow_vg`，两臂分别有 166 / 156 组
   oversize，不能当 B 前向门禁。
4. **`post_settle.cohort_status` 识别“同臂已结算 + 新开仓”。** 迟到 print
   可能在 `settle()` 清零后重开同一条件；旧逻辑只看到 `settled` 标记就把
   它算作已解决，可能让 final marker 错过迟到成交。现在同臂 reopened
   条件不计 resolved，final marker 会因计数变化重跑；不同臂的结算滞后仍按
   已解决处理。

数据清理：

- 全量严格扫描 30,074 个 JSON + 288 个 JSONL、24,714,758 行：0 坏 JSON、
  0 坏 JSONL 行、0 重复键、0 NaN/Infinity、0 活跃 tmp/stale、0 活跃 API
  错误载荷。
- 49 个历史 API 快照的非法 JSON 转义（URL 中的 `\_`）已先把原件复制到
  `_quarantine_2026-10-26/nonstandard_json_2026-10-26/originals/`，再原地
  规范化为严格 JSON；每个文件记录原/新 SHA256，并验证语义相等后才原子替换。
- 2,274 个 git 删除路径已逐一匹配隔离清单，**0 unmatched**。补记了 46 个
  `data/weather/*.stale` 和 `calib.jsonl`；`calib.jsonl` 从 git HEAD 恢复到
  隔离区后再登记，避免无痕删除。
- 重启后的采集器：gt 1,283 行 / trades 159 行 / nonweather trades 60 行
  全部带 `ingest_ts`，0 负 lag、0 asset/condition 错配、0 duplicate full
  key；books 新增 48,093 行 0 bad / 0 crossed / 0 duplicate `(cond, ts)`。
  跨源去重 123,349 个共同基键、560 个 gt 多钱包基键，disjoint wallet 集合
  仍为 **0**。

运行态与结论：

- B paper 仍在正常循环（19:00 CST cycle 2928，244 fills / 41 持仓，库存成本
  $2,319.59）；19:17:39 CST cycle 2962 又成交 7 笔，最新快照为 **251 fills /
  42 持仓 / 库存成本 $2,697.59**。此前约 1 小时没有新 fill，不是进程死亡。
  dry-run 与 paper
  当前均为 **15 rows / 15 kept**，预算与 $500 event cap 通过；但 B 仍无
  config fingerprint、实际 1x，和冻结证据的 2x 不一致。
- `fill_audit.py` 增加 5 分钟 desk-processing lag grace（优先用 `ingest_ts`，
  旧行退回 `ts`）：19:17 的合格 print 在 19:17:34 才写入、19:17:39 才被 B
  处理，旧审计会在成交前误报 “zero fills despite qualifying prints”。修复后
  B 为 1 个 expected / 7 个 booked（一次 sweep 多档成交），不再误报；B
  `audit_fills.py` 最新 **251 fills / 0 violation**。
- 当时的 120h/30d gate 为 **2026-10-30 18:27 / 2026-11-24 18:27 CST**；
  该时钟已随旧 1x 账本作废，当前 B 时钟见前文 11-01/11-26。
- `pytest` 全量 **485 passed**（新增门禁解析、一次性任务、legacy key cutoff、
  reopened settlement 回归）。`compileall` 与 `git diff --check` 通过。
- **最终判定仍是 NO-GO：不上真钱、不上杠杆、不改 B 参数。** 历史正 edge
  只说明值得继续前向验证；6 个门禁失败没有解除。

### 2026-10-27 01:55 CST 全树数据清理与 sweeper 分页修复

- 活跃树严格复扫 **30,857 个 JSON/JSONL、13,618,630 行、0 bad JSON、
  0 duplicate key、0 non-finite、0 API error payload**。实时 tape 语义检查：
  gt 730,997 行、trades 126,772 行、books 5,731,453 行；重复 full key、
  asset→condition 错配、越界价格/尺寸/side、crossed book、重复
  `(condition, ts)` 均为 0。`trades` 中 134 个不在 universe_hist 的 asset
  全部可在 universe_old 中映射，0 unknown / 0 mismatch。
- 发现旧 `sweeper.sweep_market()` 只取 `limit=500` 单页。冻结磁带唯一一个
  连续 500 行块为 Toronto 17°C condition；API 分页复核有 707 笔去重成交，
  冻结仅 549 笔，范围内缺 112 笔。该 condition 在 37 个 B payload 中
  **0 fills**，只出现在 `settled` 集合，故不影响当前 P&L；限制已写入冻结
  目录 `KNOWN_LIMITATION.md`。
- 修复：sweeper 按 `offset=0,500,...` 分页到短页；跨页按 wallet 完整键去重；
  达到 `MAX_PAGES` 或 fetch 失败时抛错，不写入半截 tape。新增分页、跨页
  重叠、cutoff 提前停止、unsorted 兜底、页上限 fail-closed、fetch 失败
  fail-closed 回归；全量 **509
  passed**。
- 清理结论不变：活跃树已无已知坏 JSON/API 错误缓存；冻结快照的上述完整性
  缺口已显式登记，不能无条件称为逐市场全量。仍 **NO-GO，不上真钱、不上
  杠杆、不改参数**。

## 521. 2026-10-27 10:0x 数据清理收尾与 mid-history parity 修复

本轮先把活跃树再次做只读全量复扫，然后处理两类会污染结论的旧数据：

1. **活跃数据复扫。** 09:59:34 CST 的快照为 raw 11,080 个 JSON、weather
   15,102 个 JSON、gt 752,694 行、trades 130,843 行、books 5,921,295 行、
   universe_hist 1,508,001 行、p_yes 2,189,687 行；坏 JSON、重复键、
   non-finite、API error payload、重复/越界成交、asset-condition 错配、
   crossed book 全部为 **0**。canonical B 决策账本为 0 real/stale mismatch、
   0 bad event、0 duplicate fill（5 组仅浮点舍入）。另扫 5,731 个研究/快照
   JSON/JSONL、12,528,897 行，也为 0 错误。快照写入
   `data/DATA_QUALITY.json`（本地生成，不纳入 git）。
2. **作废结算快照移出活跃路径。** `resolution_20261026T0450Z` 漏掉 Kuala
   Lumpur 30C，`resolution_20261026T1958Z` 漏掉 Houston 82-83F，均移到
   `data/research/_quarantine_2026-10-27/pre_settlement_supplement_20261027/`；
   活跃 `_frozen/` 只保留完整的 `resolution_20261026T2042Z`。每个文件的原
   路径和 SHA256 见该目录 `MOVED.txt`。2026-10-14 的旧
   `data/live_state.json` 也移到
   `_quarantine_2026-10-27/stale_live_state_2026-10-27/`，避免后续实盘继承
   旧 `last_trade_ts` / `quoted_tokens`。

随后发现并修复一个 paper/live parity 根因：

- **现象：** B paper 当前有 87 个活动报价，但只读预览只生成 11 个 low 行，
  q sleeve 的 76 行全部消失；`row_parity` 报 11 vs 87。
- **根因：** paper 进程内存里的 3h NO-mid 历史没有写入 `state.json`。预览
  读到的 `prewarm_mid_hist.json` 已是 6.6 小时前的快照，超过 2.5h 有效期；
  `stable_3h` 过滤因此把 q 报价全部拒绝。用 `books.jsonl` 重建 4h 历史后，
  预览恢复为 98/98 行 exact，确认这是唯一差异来源。
- **修复：** `shadow.save_state()` 现在持久化 `_mid_hist`；
  `live_combined.load_shadow_inventory()` 在 dry-run 每轮复制 paper 的
  `_mid_hist`；预览只使用 `book.ts <= paper snapshot_ts` 的盘口，避免把
  下一轮盘口用于上一轮报价的因果性错误。新增三个回归：paper state 重启后
  保留历史、dry-run 复用 paper 历史、预览盘口因果性。B paper 于 09:58:15
  CST 平滑重启（PID 64448），参数、配置
  指纹和 gate 时钟不变；重启后 state 含 1,091 个条件 / 19,297 个历史点。
  10:05 CST 预览为 **93/93 行 exact**，off-grid/undersized/price-snapped
  全 0；`audit_fills.py` 对 34 笔成交 0 违规，`ledger_audit` 0 mismatch。

验证：全量回归 **563 passed**，`compileall`、`git diff --check` 通过；
37 个冻结窗的 `audit_replay.py` 仍为 **37/37、0 errors**；`final_audit.py`
为 **NOT READY（2 项失败：live forward gates、live conclusion ready）**，
B fill replay 已 PASS。仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

## 522. 2026-10-27 10:35 CST 严格解析补洞与当前 paper 快照

上一轮扫描器虽然声称严格，实际仍调用 `pmlib._loads` 的旧非法转义修复；
`ledger_audit`、`audit_fills` 和 37 窗证据聚合器也仍使用 Python 默认
`json.loads`，会接受重复键和 NaN/Infinity。这些工具直接决定“数据是否干净”
和“回测汇总是否可信”，因此本轮逐项补了失败回归并修复：

- `audit_active_data.py` 的 JSON/JSONL 路径改用 `load_json_strict` /
  `_loads_strict`。`C:\\Users` 这类非法转义现在会计入 `bad_count`，不再被
  修复后放行；合法的 `\\\\_` 不受影响。
- `ledger_audit.py` 的 state/events 解析改为严格模式；非对象事件、重复键、
  NaN/Infinity 都进入 `bad_events` 或直接 fail closed。
- `audit_fills.py` 改为严格解析，并把成交量上限从 `(ts, cond)` 全钱包汇总
  改为按 **钱包 + 实际打印腿** 核对；别的钱包的成交量不能再掩盖本钱包超量。
- `aggregate_replay_evidence.py` 改为严格解析；37 窗重新聚合与冻结
  `summary.json` 完全相等。
- `live.py` / `live_combined.py` 的 live state、paper state、forward starts
  和 dry-run inventory 改为严格解析；重复键或非有限值不会被当成有效状态。

验证结果（10:35 CST）：

- 活跃树：raw 11,074 个 JSON、weather 15,149 个 JSON、gt 754,343 行、
  trades 131,148 行、books 5,934,495 行、universe_hist 1,514,507 行、
  p_yes 2,191,437 行；坏 JSON、重复键、non-finite、API error payload、
  重复/越界成交、asset-condition 错配、crossed book 全部为 **0**。
- canonical B 决策账本：0 real/stale mismatch、0 bad event、0 duplicate
  fill；6 组仅浮点舍入。研究臂历史重复组仍为只读非决策证据。
- `audit_replay.py`：37/37 窗口、0 errors；重建结果与冻结 `audit.json`
  逐项完全一致。
- 全量回归：**569 passed**；`compileall`、`git diff --check` 通过。
- 10:30 CST 的 B paper 快照：**46 fills / 18 positions**；只读预览
  **77/77 行 exact**，row/kept parity 均 exact，off-grid/undersized/
  price-snapped 全 0。46 笔成交审计 0 违规；11 笔因 2h 报价区间已裁剪，
  只能验证 print provenance，不能验证 interval。
- 当前快照写入
  `data/research/end_horizon/paper_live_parity_current_2026-10-27.json`。
  冻结证据目录中的 06:42 CST、3 fills / 7 行快照保留为历史，不覆盖。
- `final_audit.py` 仍为 **NOT READY（2 项失败：live forward gates、
  live conclusion ready）**，B fill replay PASS。

结论不变：历史严格 120h 为正、严格 8 窗和 OOS 为负，前向 gate 尚未到期；
**仍 NO-GO、不上真钱、不上杠杆、不改参数**。本轮清理的是数据与审计可信度，
不是策略收益。

## 523. 2026-10-27 13:0x CST 结算/报告链 fail-closed 与错误数据清理

本轮继续逐节点审计后，把决策链里仍然“解析失败就跳过”的路径全部改成
fail-closed。原则是：报告缺失一个坏行时必须失败并重试，不能把残缺数据当成
完整覆盖率、完整 P&L 或完整 criterion-1 证据。

### 修复

- `post_settle.py`：arm state、`.done.json` 和 prereg 选择改为严格解析；
  任一 prereg 损坏、显式路径不存在、glob 无匹配或没有文件覆盖 cohort 都会
  阻止 verdict；完成标记改为原子写入；状态读取失败时 daemon 重试而不是把
  cohort 计数成 0。
- `batch_summary.py`：事件和 state 严格解析；缺失 state/events 不再退化为
  `since=0`；覆盖率识别“同一臂 settled 后又重开仓”，不会把迟到成交后的
  重开仓算成已解决；ISO 批次只要有一个 batch delta 缺失就拒绝
  `CONCLUSION-READY`。
- `cohort_preview.py`：`universe.json` 按 JSON 文档读取（支持多行数组），
  `universe_hist.jsonl`、events、state 严格解析；同一 condition 的 endDate
  或 slug 冲突直接失败。
- `carry_gate.py`：events/state 严格解析；fill/merge/settle 的数值必须有限；
  verdict 遇到 NaN/Infinity 指标返回 `FAIL:data`，不会把 NaN 比较当成 PASS。
- `adjudicate.py`、`cohort_mark.py`、`equity_curve.py`、`fill_audit.py`：
  state/events/books 全部严格解析；equity curve 还拒绝重复
  `(condition, ts)` 盘口；坏事件行不再被静默忽略。
- `preregister_settle.py`、`criterion1.py`、`reconcile_settle.py`：prereg、
  probs 缓存、events、state 严格解析；坏注册文件不会从 criterion-1 样本里
  消失；预注册写入改为原子。
- `weather.py`、`calibrate_weather.py`、`gate_scorecard.py`：cities、
  stations、bias、universe 缓存严格解析；`outcomePrices` 拒绝 NaN/Infinity。
- `verdict_check.py`、`final_audit.py`、`audit_active_data.py`、
  `refresh_paper_live_parity.py`：marker/live-gate/parity 严格解析；
  `DATA_QUALITY` 默认使用当前 parity 而不是 06:42 的冻结快照。
- 新增回归覆盖重复键 state、坏 event 行、坏 prereg、冲突 endDate、重开仓
  覆盖率、NaN gate、坏 book 行和测试间全局配置污染。全量回归由 569 增至
  **600 passed**。

### 数据与证据

- 12:56 CST 全量只读复扫：raw 11,119 个 JSON、weather 15,249 个 JSON、
  gt 763,004 行、trades 133,258 行、books 5,984,075 行、universe_hist
  1,532,102 行 / 1,134 个快照、p_yes 2,204,432 行；坏 JSON、重复键、
  non-finite、API error payload、重复/越界成交、asset-condition 错配、
  crossed book 全部为 **0**。扫描期间 1 个 raw 文件被采集进程原子替换而
  消失，不是坏数据。
- canonical B 决策账本：0 real/stale mismatch、0 bad event、0 duplicate
  fill；研究臂 3,210 个历史重复组继续只读、不进入 B 结论。
- `audit_replay.py`：48h/72h/strict 各 11 窗 + 120h 4 窗，**37/37、0
  errors**；重新聚合的 `summary.json` 和 `window_configs.json` 与冻结文件
  完全相等。
- 12:55 CST B paper：cycle 1153、92 fills / 29 positions；只读报价
  **91/91 行 exact**，row/kept parity 均 exact，off-grid/undersized/
  price-snapped 全 0；92 笔成交审计 0 违规、0 pair-cap、0 fill-size、
  0 stale-condition；62 笔因 2h 报价区间已裁剪只能验证 print provenance。
- `final_audit.py`：**NOT READY（2 项预期失败：120h gate 未到期、判据 1
  在 10-21/10-22 方向不一致）**；B fill replay PASS。

### 清理

本轮没有发现新的活跃坏数据，因此没有新增隔离文件。只刷新了三个派生快照：
`data/DATA_QUALITY.json`、当前 paper parity 和
`data/CONCLUSION_READY.json`（仍为 false）。没有删除历史证据，也没有覆盖
冻结回放输入。结论不变：**NO-GO、不上真钱、不上杠杆、不改参数**。

## 524. 120h gate 的 coverage 分母修正：结算滞后 72h；低带扩到 0.80–0.90 仍否决（2026-10-27 15:xx CST）

前一轮把 120h 的 `3.485c total` 解释为“未结算 mark”，本轮做了严格单变量
验证：四个冻结 5 天窗口的 start/end/tape/config/fills 全部不变，只把最终
`--settle-cutoff` 从窗口结束延后 48h/72h。第一次 +48h 编排误把 `--end`
也改了，已作废；修正后 fills 仍为 **1,794**。

| 结算 cutoff | fills | realized | mark | total | realized edge | total edge | 最低 coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| 窗口结束（baseline） | 1,794 | +$2,186.31 | -$413.91 | +$1,772.39 | 4.299c | 3.485c | 77.75% |
| +48h | 1,794 | +$3,056.05 | $0.00 | +$3,056.05 | 6.009c | 6.009c | 92.77% |
| +72h | 1,794 | +$3,104.88 | $0.00 | +$3,104.88 | 6.105c | 6.105c | 99.34% |

- 四窗在三种口径下都为正；maxDD **$1,619.20**、maxinv **$5,388.97**、
  maxevent **$499.996** 完全不变。差异来自真实 closedTime 结算，不是
  改参数或改成交。
- 349 个有成交条件的 `closedTime - endDate`：p50 **17.3h**、p95
  **44.6h**、p99 **46.1h**、max **63.0h**，98.85% 在 48h 内。
- 因此 B 的 120h gate 增加 `--settle-lag-hours 72`：只把最近 72h 内才
  到期、尚未过正常结算窗口的仓位从 coverage 分母移到 `future_open`。
  edge 4.0c、200 fills、$2K buy、eq>0、maxDD<25%、30d gate 全部不变；
  默认 lag=0，其他历史臂不受影响。`forward_h12_gate.py` 只为 B 传 72h。
- 这是 **coverage 口径修正**，不是策略阈值下调。B 的正式 120h 前向 gate
  仍到 **2026-10-31T19:17:25Z**，没有提前 PASS；30d 仍到
  **2026-11-25T19:17:25Z**。

低带扩带控制：最新目标 97 文件样本的 24–48h `0.80–0.90` 为
**+9.90c**、`0.85–0.90` 为 **+9.96c**，但这是目标自己的成交选择。用
当前 B、同一冻结磁带、48h 结算口径只把 low 从 0.80–0.85 扩到
0.80–0.90：

| 口径 | baseline | 扩到 0.80–0.90 |
|---|---:|---:|
| 8 窗 realized | **5.13c** | **4.02c** |
| OOS realized | **7.18c** | **3.10c** |
| 8 窗+OOS realized | **5.49c** | **3.83c** |

扩带多出的边际只有约 **+0.95c/股**，但多占 7,147 股和共享库存/cap；
8 窗与 OOS 的总 edge 都下降。**低带扩到 0.80–0.90 仍否决**，目标先验
不能穿过我方 maker 成交模型。

证据：`data/research/end_horizon/b120_settlement_lag_2026-10-27/summary.json`、
`data/research/end_horizon/b120_settlement_lag_2026-10-27/README.md`。

### 524.1 B 的 30 天事件风险（72h 结算，2026-10-27 15:xx CST）

用冻结 8 个 24h 窗口的 72h 结算结果做 20,000 次事件 bootstrap 和 day-block
bootstrap（$7.5K、25% maxDD cap）：

| 口径 | 利润中位 | p05 | p01 | 最差路径 | 负路径 | maxDD p05 | 超 25% |
|---|---:|---:|---:|---:|---:|---:|---:|
| event | +$4,670 | **+$2,976** | +$2,282 | +$484 | **0%** | -$616 | **0%** |
| day-block | +$4,164 | **+$3,189** | +$2,790 | +$1,823 | **0%** | -$253 | **0%** |

- 观测 223 个事件；event mean +$5.24、median +$3.45、p05 -$29.02、
  worst -$168.00；未决成本 $216.36 在首日扣除。
- 这是 realized-event lower bound，不含盘中午间 mark，不能替代 30d
  前向 gate。
- base5 的 event p05 更高（$8,788），但 120h 容量只有 3/4；B 的 p05
  较低但 4/4。当前仍选 B 作容量主候选，base5 保留 unit-edge 对照。

证据：`data/research/end_horizon/b120_settlement_lag_2026-10-27/b30d_event_risk_72h.json`。

### 524.2 B 的 120h 队列压力：4× 仍有 249 fills / 9.086c（2026-10-27 15:xx CST）

同一冻结 5 天 w1 窗口、同一配置和 +72h 结算截止，只改 FIFO 队列乘数：

| queue | fills | 股数 | realized | edge | coverage | maxDD | maxinv |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 2× | 433 | 12,297.98 | +$893.15 | 7.263c | 100% | $1,475.28 | $4,164.79 |
| 3× | 329 | 10,213.85 | +$823.17 | 8.059c | 100% | $1,304.85 | $3,664.16 |
| 4× | **249** | 8,728.84 | **+$793.09** | **9.086c** | 100% | $1,196.97 | $3,302.32 |

4× 仍高于 200-fill 容量线，且单位 edge 上升、库存和回撤下降。说明 120h
容量不是只靠 2× 乐观队列；但这仍是 print-fill 模型，不是真实成交。

证据：`data/research/end_horizon/b120_settlement_lag_2026-10-27/queue_stress_w1.json`。

把 3×/4× 扩到全部四个 120h 窗口（同样 +72h 结算）：

| queue | fills | 股数 | realized | edge | maxDD | maxinv |
|---:|---:|---:|---:|---:|---:|---:|
| 2× | 1,794 | 50,858.19 | +$3,104.88 | 6.105c | $1,619.20 | $5,388.97 |
| 3× | 1,358 | 41,857.91 | +$2,754.57 | 6.581c | $1,353.95 | $4,350.38 |
| 4× | **1,040** | 35,567.36 | **+$2,515.95** | **7.074c** | $1,231.86 | $3,700.39 |

4× 的四个窗口分别为 **249/266/273/252 fills**，全部高于 200-fill 容量线，
全部正 realized，coverage 最低 99.20%。这比单窗更直接地说明：容量线不是
2× 队列假设的产物。证据：`queue_stress_all4.json`。

事件 cap 单变量：同样四窗、+72h 结算，只把 `max_event` 从 $500 提到 $750：

| event cap | fills | 股数 | realized | edge | maxDD | max event |
|---:|---:|---:|---:|---:|---:|---:|
| $500 | 1,794 | 50,858.19 | +$3,104.88 | 6.105c | $1,619.20 | $500.00 |
| $750 | 1,822 | 52,295.71 | +$3,102.70 | 5.933c | $1,696.88 | $718.60 |

多 28 fills / 1,437 股，但 realized 少 $2.18、edge 低 0.172c、maxDD 上升。
**$500 事件 cap 保留，不放大。** 证据：`event_cap_750.json`。

### 524.3 Low-size 200：独立前向候选，历史各口径均优于 s150（2026-10-27 16:xx CST）

在同一冻结 tape、同一结算快照、同一窗口和其余参数完全不变的前提下，只把
B 的 `--low-size 150` 改为 `200`，得到独立候选
`shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095`。这不是替换 B，
而是同策略族的剂量 A/B；B 的 state、PID 和 gate 时钟不变。

| 口径 | fills | realized/total | edge | 正窗 | 最低 coverage | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| 120h +72h | 1,768 | +$3,345.29 | **6.387c** | 4/4 | 99.36% | $1,629.88 |
| 120h +72h / 4× queue | 1,034 | +$2,834.33 | **7.585c** | 4/4 | 99.23% | $1,300.29 |
| 48h / 8 窗 | 717 | +$1,073.94 | 5.195c | 7/8 | 51.26% | $1,040.33 |
| 48h / OOS | 192 | +$359.83 | 7.499c | 3/3 | 90.59% | $739.57 |
| 48h / 8 窗+OOS | 909 | +$1,433.77 | 5.629c | 10/11 | 51.26% | $1,040.33 |
| 72h / 8 窗 | 717 | +$1,249.66 | 6.045c | 7/8 | 90.53% | $1,040.33 |

30 天 event bootstrap 的 p05 为 **+$3,275.93**、day-block p05 为
**+$3,407.06**，负路径 0%，maxDD p05 分别为 -$633.09 / -$289.30；这是
realized-event 下界，不是 30 天前向 gate。

- 27 个 low200 回放 payload 全部通过独立 `audit_replay.py`：**27/27、0
  errors**；现金、print provenance、报价 tick、盘口 mark 和结算 winner
  均由独立路径重算。
- 相对 s150，s150→s200 在 120h、48h、72h、4× queue 和 30d bootstrap 的
  收益/单位 edge 都上升，但 maxDD 与 max inventory 也上升。它不是“无条件
  更好”，而是“更高单位 edge 换略高尾部风险”的独立前向 A/B。
- `48h` 的 8 窗最低 coverage 51.26% 是 +48h 结算敏感性，不等于严格
  full-settlement；不能据此宣称结算完整。120h 的正式 gate 仍按 4.0c、
  200 fills、$2K buy、72h coverage lag 执行。
- 证据：`data/research/end_horizon/low200_2026-10-27/README.md`，
  `summary.json`、`MANIFEST.json`、`audit.json`，原始 payload/log 在
  `raw/`。临时目录 `/tmp/b120_low200_2026-10-27/` 等仅作来源记录。

动作：归档完成，下一步只启动独立 shadow A/B；不替换 B、不重启 B、不上
真钱。前向时钟以该臂首个非零 heartbeat 报价为准。

该臂已于 2026-10-27 16:26:06 CST 启动（初始 PID 14974），首个非零报价为
**2026-10-27T08:28:07Z / 16:28:07 CST（35 quotes）**。官方 gate 时钟：
120h **2026-11-01T08:28:07Z / 2026-11-01 16:28:07 CST**，30d
**2026-11-26T08:28:07Z / 2026-11-26 16:28:07 CST**。B 的 PID 64448
未变；两个臂都仍是 paper，不上真钱。watchdog 已重载代码，low200 已写入
`FORWARD_H12` 和 `ACTIVE_DAEMONS`，但 B 的 state/config 没有重启。

## 525. 2026-10-26 FINAL 与 low200 正式前向启动（2026-10-27 16:27–16:39 CST）

`post_settle` 在 16:27:50 CST 把 2026-10-26 cohort 从 207/219 推到
**219/219，final=true**，verdict_check 为 **ACCEPTED（6/6）**。此前
`.done.json` 的 185/219 和报告中的 207/219 都是 80% 触发时的暂定快照；
现在是 terminal report，coverage PASS。`final_audit.py` 因此只剩：

- live forward gates：120h gate 未到期
- live conclusion ready：criterion 1 在 10-21/10-22 方向不一致

`preflight CLOB` 在最新一轮已 PASS。10-26 final report 的 criterion-1
为 n=34、model 0.1105 vs market 0.0466、t=+2.07；这仍不是
`CONCLUSION_READY`，因为历史 batch 方向不一致。

low200 已启动并写入正式前向时钟：首报价
**2026-10-27T08:28:07Z / 16:28:07 CST（35 quotes）**，120h gate
**2026-11-01T08:28:07Z / 16:28:07 CST**，30d gate
**2026-11-26T08:28:07Z / 16:28:07 CST**。新增 `b200` live profile，
与 B 的 profile 只差 `low_size=200`。

证据快照：

- 16:44 CST B paper：117 fills / 37 positions，85/85 报价行 exact，
  forward fill audit 117 笔 0 违规。
- 16:38:23 CST low200 paper：0 fills / 0 positions，34/34 报价行 exact，
  config_version=2、queue_mult=2.0、low_size=200。
- 全量回归 **605 passed**；B PID 64448、low200 PID 14974 均存活；仍
  **NO-GO、不上真钱、不上杠杆**。

证据：`data/research/end_horizon/paper_live_parity_current_2026-10-27.json`；
`data/research/end_horizon/low200_2026-10-27/paper_live_parity_2026-10-27_1639CST.json`。

## 526. 目标地址最新 4h：仍是宽双边小单，没有新的可迁移 NO 信号（2026-10-27 16:4x CST）

只读抓取目标地址 **2026-10-27 12:45:20–16:42:29 CST** 的 4h 活动，
共 1,013 行 / 715 笔 TRADE、244 个条件、85 个事件、53 个城市：

- NO BUY：427 fills / 2,109.0 股 / $1,555.30 / 均价 0.7375，中位 size 5
- YES BUY：288 fills / 1,991.5 股 / $294.62 / 均价 0.1479，中位 size 5
- NO 0.80–0.85 仍有 232.7 股；NO<0.80 是 1,196.9 股
- 便宜 YES 仍然很大：YES<0.05 有 1,043.0 股

这说明目标仍不是单一 NO carry，而是宽双边、小单、cheap-YES + NO favorite
的组合。最新窗口没有出现新的、可在我们本地 maker fill 模型里复现的 NO
价带信号；不新增/不修改前向臂。

证据：`data/research/end_horizon/target_live_behavior_2026-10-27_4h.json`，
原始窗口 `data/research/end_horizon/target_activity_2026-10-27_4h.jsonl`
（SHA256 `5a769a2b5a80b19114e74e11127512b27f95ec9cf7f8cf57eaca2ef6698c38c6`）。

## 527. Low-size 250/300 剂量实验：s250 进入独立前向 A/B，s300 只作上剂量压力（2026-10-27 17:3x CST）

只改 `low_size`（150/200/250/300），其余 B 参数、冻结磁带、结算、
窗口、2× FIFO、$7.5K / $500 / 300 caps 全部不变。新增 54 个 payload
全部通过独立 `audit_replay.py`：**54/54、0 errors**（120h 8、4× 8、
48h+OOS 22、72h 16）。

| 口径 | low size | fills | 股数 | total | edge | 正窗 | 最低 coverage | maxDD | maxinv |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 120h +72h | 150 | 1,794 | 50,858.19 | +$3,104.88 | 6.105c | 4/4 | 99.34% | $1,619.20 | $5,388.97 |
| 120h +72h | 200 | 1,768 | 52,372.76 | +$3,345.29 | 6.387c | 4/4 | 99.36% | $1,629.88 | $5,526.74 |
| 120h +72h | 250 | 1,731 | 53,764.22 | **+$3,592.90** | 6.683c | 4/4 | 99.38% | $1,646.59 | $5,660.88 |
| 120h +72h | 300 | 1,723 | 55,017.56 | **+$3,737.50** | 6.793c | 4/4 | 99.39% | $1,701.48 | $5,764.68 |
| 120h +72h / 4× | 200 | 1,034 | 37,366.63 | +$2,834.33 | 7.585c | 4/4 | 99.23% | $1,300.29 | $3,807.04 |
| 120h +72h / 4× | 250 | 1,027 | 38,682.38 | +$3,081.53 | 7.966c | 4/4 | 99.25% | $1,352.84 | $3,906.18 |
| 120h +72h / 4× | 300 | 1,033 | 40,384.62 | +$3,377.90 | 8.364c | 4/4 | 99.28% | $1,416.27 | $4,015.21 |
| 48h 8w+OOS | 250 | 887 | 26,149.56 | +$1,512.33 | 5.783c | 10/11 | 50.68% | $1,038.97 | $3,215.52 |
| 48h 8w+OOS | 300 | 882 | 26,824.11 | +$1,542.89 | 5.752c | 10/11 | 50.76% | $1,038.97 | $3,239.64 |
| 72h 8w | 250 | 699 | 21,097.35 | +$1,305.63 | **6.189c** | 7/8 | 90.10% | $1,038.97 | $3,215.52 |
| 72h 8w | 300 | 698 | 21,634.88 | +$1,327.16 | 6.134c | 7/8 | 90.32% | $1,038.97 | $3,239.64 |

30 天事件 bootstrap（20,000 paths、$7.5K、25% DD cap、+72h）：
s250 event p05 **+$3,398.94**、worst **+$1,081.74**、maxDD p05
**-$657.30**；s300 分别为 **+$3,411.58 / +$708.16 / -$714.57**。s300 的
p05 只高 $12.64，但最差路径和回撤尾部更差；共同亏损窗 `48h__b__21`
为 s200 **-$56.40**、s250 **-$96.64**、s300 **-$126.85**。

**决策：s250 与 s300 都进入独立前向 A/B，不替换 B。**
s250 在 48h/72h 的单位 edge 最高、72h 尾部更轻；s300 的绝对额更高，
但 120h/4× 的 edge 优势只有 +0.11c/+0.40c，且尾部更差。s250 的
官方首报价为 **2026-10-27T09:34:38Z / 17:34:38 CST（10 quotes）**，
120h gate **2026-11-01T09:34:38Z / 17:34:38 CST**，30d gate
**2026-11-26T09:34:38Z / 17:34:38 CST**。17:36 CST 报价 **10/10 exact**，
0 fills / 0 positions；B PID 64448、low200 PID 14974 均未重启。

s300 已于 **2026-10-27 17:48:37 CST** 启动（watchdog PID 47763，
shadow PID 47872），官方首报价 **2026-10-27T09:49:47Z / 17:49:47 CST
（11 quotes）**；120h gate **2026-11-01T09:49:47Z / 17:49:47 CST**，
30d gate **2026-11-26T09:49:47Z / 17:49:47 CST**。17:51 CST 报价
**11/11 exact**，0 fills / 0 positions。s300 是绝对额上剂量 A/B，
不是 B 的替换，也不是已证明的未来收益。

证据：`data/research/end_horizon/low250_300_2026-10-27/`，含 README、
summary、54 窗 audit、MANIFEST、原始 payload/log 和 s250 parity 快照。
仍 **NO-GO、不上真钱、不上杠杆**。

## 528. 数据清理后的再确认：哪些旧结论作废，哪些仍然成立（2026-10-27 17:4x CST）

**活跃决策路径是干净的，但不能说历史研究目录里没有重复。** 16:42 CST
全量扫描当前活跃树：

- raw cache 11,263 个 JSON：**0 bad / 0 API error**；weather cache
  15,445 个：**0 bad / 0 API error**；books 6,057,775 行、gt 776,655 行、
  trades 137,058 行、p_yes 2,223,853 行、universe_hist 1,148 snapshots。
- canonical B 决策账本：**0 real/stale mismatch、0 bad event、0 duplicate
  fill**。研究臂仍有 3,210 个历史重复组，但它们是只读历史，不进入 B
  结论；2 个无 events 的空账本已隔离。
- 10-26 cohort 已 **219/219 FINAL**，`verdict_check` **ACCEPTED 6/6**。
  `final_audit.py` 只剩两项预期失败：120h gate 未到期、criterion-1
  在 10-21/10-22 方向不一致。

**作废的旧数据**：10-26 前的 63,138 条 condition 污染/重复磁带、非因果
full-settlement 上界、旧 settlement 快照（漏 KL 30C / Houston 82-83F）、
旧 1× B 账本、pre-tick-cash 的 37 窗、HTTP-200 `No orderbook exists`
错误载荷、stale live state 和孤儿 state。全部在
`data/research/_quarantine_2026-10-25/`、`_2026-10-26/`、`_2026-10-27/`
保留 path/reason/hash，没有删除历史证据。

**仍然成立的研究结论**：

1. 只做 **highest-temperature** 市场；lowest/precip/snow/typhoon/wind
   的本地 maker 容量不足，lowest 的历史结果也不稳定。非天气市场没有
   足够的近端容量。
2. 当前主策略仍是 **NO favorite carry + 低带 24–48h + q 高带尾部**；
   target 的 cheap-YES、0.95+ NO 和 mid-price YES 不能机械复制。
3. target 最新 4h 仍是宽双边、小单（中位 5 股）、NO+YES 混合，不是
   单一 NO carry；最新窗口没有新的可迁移价带信号。
4. 120h 的 +72h settlement-lag 修正不是放宽策略门槛：同一批 1,794
   fills 从 baseline total 3.485c 变为 6.105c，4/4 仍正，但正式 gate
   时钟没有提前；4.0c/200 fills/$2K/maxDD 条件不变。
5. s250 是新的前向 A/B 候选；它是历史剂量实验结果，不是已证明的
   未来收益，必须等独立 120h/30d gate。

**当前数值口径**：B s150 120h +72h 为 **+$3,104.88 / 6.105c**；
low200 120h +72h 为 **+$3,345.29 / 6.387c**；s250 为
**+$3,592.90 / 6.683c**；s300 为 **+$3,737.50 / 6.793c**。这些是同一
冻结磁带上的历史结果，不能替代前向 gate。最新 B parity 为 **122 fills /
37 positions / 11/11 rows exact**；low200 为 **5 fills / 2 positions /
11/11 exact**；s250 为 **0 fills / 0 positions / 10/10 exact**。

## 529. maxDD 归因：$1.6K 回撤主要是 stale-book 0.5 fallback，不是结算亏损（2026-10-27 18:2x CST）

对 s250 的四个 120h 窗口逐 30 秒重建权益曲线，结果与 replay/audit 的
`maxdd_mkt`、`min_eq_mkt` 逐分一致。随后把同一路径分别改用“最后已知盘口
mid”和“持仓成本”重估，并在谷值拆持仓：

| 窗口 | replay maxDD | 最后已知盘口 maxDD | 成本口径 maxDD | 结算 realized DD | 谷值 fallback |
|---|---:|---:|---:|---:|---:|
| w1 | $1,614.66 | **$355.24** | **$284.09** | **$284.29** | 49/49 |
| w2 | $1,646.59 | **$467.18** | **$284.09** | **$284.29** | 49/49 |
| w3 | $1,639.49 | **$467.05** | **$284.09** | **$284.29** | 66/68 |
| w4 | $1,628.83 | **$400.62** | **$252.63** | **$252.63** | 81/81 |
| B s150 w1 | $1,475.28 | **$301.63** | **$278.25** | **$278.46** | 49/49 |
| s300 w1 | $1,674.68 | **$359.46** | **$284.09** | **$284.29** | 49/49 |

根因不是价格真的从 0.83 跌到 0.50，而是 `combined_shadow.mark_equity`
只接受 `book_keep=300s` 内的盘口；超过 300s 就按 0.5/0.5 标记。s250
w1 的谷值在 **2026-10-17 22:58 CST**：49 个持仓全部没有新鲜盘口，其中
42 个的最后盘口已超过 1h，另外 7 个恰好是 **307s**（只比 300s 门槛多
7 秒）。谷值时 replay eq 为 **-$1,482.68**，但用最后已知盘口重估为
**+$424.43**，用成本重估为 **+$316.94**。回撤中的 fallback 影响为
**-$1,907.11**，比 replay 的 $1,614.66 还大；低带 0.80–0.85 的未实现
损失为 -$1,117.30，low sleeve -$927.60、q sleeve -$836.80，全部是
0.5 fallback 下的账面数，不是已实现亏损。

这不是 s250 独有：B、s250、s300 在同一谷值都出现 49/49 fallback，
replay maxDD 的约 **72%–85%** 会消失。用最后已知盘口重估，s250 四窗
最大回撤只有 **$355–$467（$7.5K 的 4.7%–6.2%）**；成本口径为
**$253–$284（3.4%–3.8%）**。同窗结算 P&L 的 realized drawdown 只有
**$253–$284**，且 101/116、107/124、91/103、98/108 个已结算条件是盈利的；
最差单条件亏损 **-$168**（200 股 NO @0.84 全损）。

资金含义也必须修正：$5K cap 的四个 s250 窗口 replay maxDD 为
$1,383/$1,446/$1,430/$1,512（27.7%–30.2%），但最后已知盘口口径为
**$355/$415/$450/$399（7.1%–9.0%）**，成本口径为
**$220/$220/$282/$253（4.4%–5.6%）**。因此“$5K 超过 25% 风险线”是
0.5 fallback 造成的错误结论，不能据此否定 $5K；$3K 也必须用同一口径
重算。策略参数、$7.5K cap 和前向臂本轮均不改。

**决策：先修风险度量，再谈资金。** replay/audit 应同时输出
`maxdd_flat`（旧口径）、`maxdd_last_mid`、`maxdd_cost` 和
`fresh_book_coverage`；`carry_gate` 不应再用日志里的 `eq_mkt`（flat）
单独作为 25% maxDD 硬门。归因脚本：
`scripts/drawdown_attribution.py`。这是测量口径修正，不是策略收益修正；
前向 gate 仍未到期，仍 **NO-GO、不上真钱**。

## 530. 前向 B 的实时回撤同样是 flat 放大：15.9h flat maxDD $844.98，最后盘口 $230.45（2026-10-27 19:xx CST）

对正在运行的 B s150 前向臂（`shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095`）
用 `equity_curve.py --max-stale 300` 重建 15.9h 曲线：

- 122 fills / 37 个持仓 / 买入 $2,204 / realized +$2.66
- flat `eq_mkt` **-$288.75**，最后已知盘口 equity **-$63.06**
- flat maxDD **$844.98**，最后盘口 maxDD **$230.45**
- 25% 库存价值来自 stale book（16/37 条件，最老 9.0h）

这说明前向 gate 的 `eq_mkt>0` 和 `maxDD<25%` 也受同一个 0.5 fallback
影响。`carry_gate.py` 已加 `--maxdd-basis auto --reconstruct-mid`：没有
新日志字段时，从 state/events/books 重建最后盘口曲线；正式 gate 命令
必须使用该口径，旧 flat 只作对照。当前年龄 15.9h，仍是 **WAIT**，不是
通过或失败。

## 531. 容量实验：quote cap 600 无效；q300+low300 八窗只多 $13.37，关闭（2026-10-27 19:xx CST）

**quote cap 600**：s250 w1 从 300 提到 600 后，fills 426、股数
13,397.80、total $1,103.89、maxDD $355.24 全部逐笔相同，说明
300 条件 cap 不是瓶颈；不再扫 quote cap。

**q300 + low300**：同一 s250 参数，只把 q size 200→300、low size
250→300，8 个 72h 窗口、2× FIFO、strict 0/1：

| 口径 | fills | 股数 | total | edge | 正窗 | 最差窗 | maxinv |
|---|---:|---:|---:|---:|---:|---:|---:|
| s250 基线 | 699 | 21,097.35 | **+$1,305.63** | **6.189c** | 7/8 | **-$96.64** | $3,215.52 |
| q300+low300 | 682 | 22,443.69 | +$1,319.00 | 5.877c | 7/8 | **-$187.81** | $3,496.52 |
| 增量 | -17 | +1,346.34 | **+$13.37** | **-0.312c** | 0 | **-$91.17** | +$281 |

单窗 b16 曾 +$31.57，但 8 窗被其它窗口吃掉；这是“多成交、单位 edge
下降、尾部变差”的典型，不进入前向、不替换 s250。

## 532. 资金重算：$5K 是更合理的起步资金，$3K 偏紧（2026-10-27 19:xx CST）

同一冻结磁带、s250 参数、只改 exposure cap，四个 120h+72h 窗口：

| cap | total | 相对 $7.5K | 最后盘口 maxDD（四窗） | 成本口径 maxDD（四窗） |
|---:|---:|---:|---:|---:|
| $3K | **+$2,097.85** | 58.4% | $281–$411（9.4%–13.7%） | $168–$253（5.6%–8.4%） |
| $5K | **+$3,314.42** | 92.2% | $355–$450（7.1%–9.0%） | $220–$282（4.4%–5.6%） |
| $6.5K | **+$3,511.83** | 97.7% | $355–$478（5.5%–7.4%） | $253–$284（3.9%–4.4%） |
| $7.5K | **+$3,592.90** | 100% | $355–$467（4.7%–6.2%） | $253–$284（3.4%–3.8%） |

$5K 保留 92.2% 的利润，修正后 maxDD 只有 7%–9%，不再是旧口径的
30%。30 天事件 bootstrap 的 realized maxDD p05 -$657.30 仍是更保守的
资金约束：$5K 为 13.1%、$3K 为 21.9%（接近 25% 线）。因此：
**$5K 作为未缩尺配置的 paper/live 容量候选；$3K 只作低资金压力对照；
$6.5K/$7.5K 保留为更高容量对照。** 这只是资金 A/B，不改变策略参数，
也不授权真钱。

## 533. $5K/$6.5K 同口径重跑：4/4 audit，$5K 保留 92.2% 利润，$6.5K 保留 97.7%（2026-10-27 19:4x CST）

旧 $5K/$6.5K payload 生成于 intra-window settlement sidecar 之前，
`audit_replay.py` 会以“intra settle lacks resolution-time sidecar”拒绝。
本轮用当前 `combined_historical_replay.py`、冻结 tape、冻结 settlement 和
`resolution_times.json` 重跑同一四个 120h 窗口；fills、买入额、P&L 与旧
payload **逐项相同**，并补上 `resolution_ts`、last-mid/cost DD 和 coverage
字段。两个 cap 各 **4/4 audit OK**。

| cap | fills | 股数 | total | edge | 最后盘口 maxDD | 成本口径 maxDD |
|---:|---:|---:|---:|---:|---:|---:|
| $5K | 1,526 | 48,690.60 | **+$3,314.42** | 6.807c | **$355–$450（7.1%–9.0%）** | **$220–$282（4.4%–5.6%）** |
| $6.5K | 1,707 | 53,230.86 | **+$3,511.83** | 6.597c | **$355–$478（5.5%–7.4%）** | **$253–$284（3.9%–4.4%）** |
| $7.5K | 1,731 | 53,764.22 | **+$3,592.90** | 6.683c | **$355–$467（4.7%–6.2%）** | **$253–$284（3.4%–3.8%）** |

$5K 保留 $7.5K 利润的 **92.2%**，30 天事件 bootstrap 的 maxDD p05
仍为 **-$657.30（13.1% of $5K）**；$6.5K 保留 **97.7%**，但没有必要为了
多 5.5% 的利润把起步资金抬高。**$5K 是未缩尺配置的容量档；$1K 等比
缩放的烟测证据见 §534；$6.5K 是中间容量对照；$3K 只保留旧回放压力
对照，未做 sidecar 重跑，不能作为正式证据。**

证据：

- `data/research/end_horizon/cap5000_risk_2026-10-27/`
- `data/research/end_horizon/cap6500_risk_2026-10-27/`

两目录均含 raw payload、replay log、`audit/audit_all.json`、
`audit/audit_all.txt`、`summary.json` 和 README。仍 **NO-GO、不上真钱**。

## 534. $1K 等比缩尺：四窗 +$872.05 / 6.294c / 4-of-4，绝对回撤约 $100（2026-10-27 20:xx CST）

用户指出 $5K 亏起来仍痛，并提出初始实盘应等比降低成交量。这个判断是
对的：之前 $5K 只降 exposure、不降单笔 size，q 仍 200/67/5、low 仍
250、event cap 仍 $500，属于容量压力口径，不是小资金等比配置。

本轮把 B s150 按约 1/7.5 等比缩尺：

- exposure $1,000；event cap $67；quote cap 75
- q 25/10/5（0.80–0.90 / 0.90–0.92 / 0.92–0.95）
- low 20（24–48h，0.80–0.85，min edge 3c）
- 2x FIFO、low-first、post-only maker NO，价格带和 horizon 不变

四个冻结 120h 窗口（`cap1000_scaled_2026-10-27/`）：

| 窗口 | fills | shares | total | edge | last-mid maxDD | cost maxDD |
|---|---:|---:|---:|---:|---:|---:|
| w1 | 337 | 3,642.86 | +$248.58 | 6.824c | $80.41 (8.04%) | $74.79 (7.48%) |
| w2 | 333 | 3,752.77 | +$264.83 | 7.057c | $85.72 (8.57%) | $59.50 (5.95%) |
| w3 | 318 | 3,668.34 | +$229.68 | 6.261c | $81.54 (8.15%) | $59.50 (5.95%) |
| w4 | 248 | 2,791.02 | +$128.95 | 4.620c | $103.02 (10.30%) | $70.53 (7.05%) |
| **合计** | **1,236** | **13,854.99** | **+$872.05** | **6.294c** | **$103.02 (10.30%)** | **$74.79 (7.48%)** |

4/4 为正，最差窗 +$128.95。相对 $5K cap-only 的 +$3,314.42 / 6.807c /
maxDD $449.57，保留 **26.3% 利润、92.5% 单位 edge、22.9% 绝对回撤**；
百分比回撤略高（10.3% vs 9.0%）来自 5 股下限和固定成本。四个 payload
均通过 `audit_replay.py`，**4/4、0 错误**。

结论：**$1K 是首次技术/策略烟测的合理下限；$5K 是容量档，不是唯一
可测资金。** $500 虽可运行，但 low 只剩 10 股、premium 触 5 股下限，
百分比噪声会明显变大，不作为首选。

已启动独立 $1K paper 臂
`data/shadow_combined_q25_low_s20_c67_lowfirst_8095`（PID 2358），
20:06:47 CST 首次 12 条非零报价；72h 决策点 2026-10-30 20:06:47 CST，
120h 稳健点 2026-11-01 20:06:47 CST。现有 B/s250/s300/low200 未重启。
仍 **NO-GO**；首次真钱仍需 72h gate + parity + settlement coverage，
累计亏损 -$100 或 -10% 即停。

（历史注：这是 2026-10-27 的 `$1K` 烟测计划。2026-10-28 §557/§560
把 at-cap 最小正式测试资金改为 **$5K**；旧 `$1K` 的 -$100/-10% 止损
不直接沿用到 `$5K`，需在 gate 后按美元 last-mid 回撤和 30 天尾部重定，
且不得超过 25% cap。）

### 旧数据边界

天气结果本身不分新旧，但策略 P&L 来自盘口价格、队列、成交和流动性。
冻结 tape 覆盖 2026-10-13 22:08 到 2026-10-26 02:48 CST（约 12.2 天），
四窗回放已经是旧数据。更早的 Polymarket 盘口/成交若拿不到，只有天气
历史无法重建 maker 成交；新数据用于 OOS/执行验证，不是等天气变化。

## 535. 旧数据审计与目标基准修正：结构干净但非连续全市场；highest-only 目标 +$1,296.49（2026-10-27 20:xx CST）

用户要求先查清旧数据准确性。审计结果不是“旧数据不能用”，而是
**结构干净、口径必须修正、盘口不是连续全市场**。

### 535.1 完整性

冻结 tape 的 10 个文件 SHA-256 与字节数全部匹配 manifest。结构审计：

| 文件 | 行数 | 结果 |
|---|---:|---|
| books.jsonl | 5,237,648 | 0 duplicate `(cond, ts)`、0 crossed、0 非法价格/尺寸；8,618 条件 |
| gt.jsonl | 662,480 | 0 duplicate full key、0 非法字段；时间戳 append 顺序 |
| trades.jsonl | 115,393 | 0 duplicate full key、0 非法字段；时间戳 append 顺序 |
| universe_hist.jsonl | 1,315,330 / 1,012 snapshots | 0 snapshot 内重复条件、0 非法 condition/end |
| pyes_ledger.jsonl | 5,278,051 | 0 非法 ts/condition/p |
| target activity 15–22 | 79,801 | 0 坏行、0 文件内重复、1 跨文件边界重复、1 钱包 |

`gt/trades` 的 out-of-order 行是 append/pagination 顺序，不是重复经济
打印；replay 会排序。`books` 严格有序且无重复。

### 535.2 活动窗口口径

活动文件名是**结束日**，覆盖 `[D-1 12:00Z, D 12:00Z)`。所以
`2026-10-15_24h` … `2026-10-22_24h` 覆盖 `10-14 12Z..10-22 12Z`，
正好等于 b14..b21 报价窗。此前把窗口当成 00:00–24:00 得到的
“outside”是审计口径错误，不是数据混窗。

### 535.3 目标基准修正（重要）

旧 `target_econ_8w` 的 **+$1,571.83 / 312,068 股 / 0.504c** 是
**全市场 known 值、含 19 个未决条件**，不是 highest-only 最终值。
用更新后的冻结结算重算：

| scope | conditions | shares | P&L | edge |
|---|---:|---:|---:|---:|
| target all-market | 2,638 | 313,224.38 | **+$1,458.43** | 0.466c |
| target highest-only | 2,447 | 304,880.65 | **+$1,296.49** | 0.425c |

旧 known 值在旧 bounds `[$1,423.23, $1,812.71]` 内，但不能作为
highest-only 点估计。最高温策略比较统一用 **+$1,296.49**。

### 535.4 盘口缺口与干净 6 窗

`books.jsonl` 有 25 个 >600s 缺口，最大 35,060s（9.7h）。旧表的
63.8%/99.0%/…/100.1% 来自未记录的一次性算法，无法复现；审计工具已改成
可复现的全窗口时间口径（边界也计入）。600s fresh-time 覆盖：
b14 **58.2%**、b15 98.4%、b16 96.2%、b17 **67.4%**、b18 **88.8%**、
b19 100.0%、b20 **91.9%**、b21 99.1%。因此 b14/b17 不作为排序依据；
b18 也低于 90%。**严格主口径是 5 窗 b15,b16,b19,b20,b21；宽松 6 窗**
b15,b16,b18,b19,b20,b21 只用于敏感性对照。

目标活动 P&L 不受盘口缺口影响；我们的 replay 在缺口窗只会偏保守，
但 maxDD/mark 仍要用 stale-aware 口径。目标首腿盘口特征覆盖只有
43%–71%（每个快照约 900 个条件，不是全市场），选桶特征是描述性，
不能直接变成门禁。

### 535.5 最终结算对照与覆盖敏感性

之前的 +$956.30 是 +72h cutoff，仍有 **$250.66 未决库存**；目标基准是
最终结算，不能直接相减。b15/b21 已重跑到冻结最终 cutoff
`2026-10-26T20:42Z`，其余四窗本来 coverage=100%。目标活动窗口按半开
`[start,end)` 处理：10-17T12:00Z 的边界 5 股 YES 买入归 b17，不归 b16，
因此目标宽松 6 窗不是 +$924.35 而是 **+$925.20**。

| 口径 | target | 我方 s250 | 差额 | 正窗 |
|---|---:|---:|---:|---:|
| 宽松 6 窗（含 b18 88.8%） | **+$925.20** / 227,612.63 股 / 0.406c | **+$1,000.53** / 16,630.66 股 / **6.016c** | **+$75.33** | 3/6 |
| 严格 5 窗（去 b18） | +$935.74 | +$836.87 | **-$98.87** | 2/5 |
| 严格 4 窗（去 b18/b20） | +$984.54 | +$532.60 | **-$451.94** | 1/4 |

宽松 6 窗配对差 95% CI **[-$234.86, +$259.97]**。绝对额符号对盘口覆盖
阈值不稳定：**不能声称绝对额超越目标**。单位 edge 优势稳定：宽松 6 窗
约 14.8x、5 窗约 11.8x、4 窗约 6.9x；股数只有目标 7.3%。全 8 窗
target **+$1,296.49**、我方最终 **+$1,349.87**，但 b14/b17 覆盖
<70%，不能作为主排序。

$1K 等比缩尺同宽松 6 窗最终结算：**+$336.86 / 512 fills /
5,496.45 股 / 6.129c / 5-of-6 正**；worst last-mid DD $66.76（6.7%），
cost DD $30.53（3.1%）。5 窗/4 窗敏感性仍为正（+$270.30 / +$178.35）。
6/6 payload 通过独立 `audit_replay.py`。

### 535.6 目标选桶/补腿 8 窗（highest-only，描述性）

- pc≤1：+$3,445.6 / 1.84c；pc>1：-$2,123.5 / -2.30c。
- YES-first：+$1,019.6 / 0.72c；NO-first：+$276.9 / 0.17c。
- 延迟：6–12h **+$583.5 / 0.91c**，3–6h +$399.0 / 0.97c，
  0–15m +$248.0 / 1.49c，1–3h +$178.9 / 0.38c，15m–1h +$34.5 / 0.13c，
  12h+ **-$121.8 / -0.14c**。
- 首腿价带：NO 0.80–0.90 +$610.2 / 1.73c、NO 0.90–0.95 +$243.5 / 1.32c；
  NO 0.50–0.70 **-$650.8 / -1.40c**；YES 0.05–0.10 +$438.1 / 2.49c；
  YES 0.50–0.70 **-$225.0 / -3.75c**。
- 这与我们只做 NO 0.80–0.95、避开中价带的方向一致；不据此新增
  “延迟补腿”门禁（旧被动延迟实验已证明 3h/6h 不增加 YES 成交）。

### 535.7 已知缺口与当前数据

Toronto 17C 条件缺 112 笔 print；在 s250 72h/120h/4x 与 $1K 四窗
payload 中 **0 fills**，不影响这些 P&L，但 tape 不是完整逐市场 census。

目标活动 P&L 也不是完整钱包权益曲线：15–22 有 3,396 笔 CONVERSION /
$23,660.79 notional（451 个事件）；1,017 个 highest-only 条件的 MERGE
超过同窗最小库存，超出 **25,435.82 股**，公式按同窗买入截断；REDEEM
$18,384.60 由最终 residual payout 代替，返佣 $391.57 忽略。因此
**+$925.20 是活动窗口近似值**，绝对额对比只能当参考。

当前 live capture 仍不完整且对样本敏感：最新 20 分钟 `verify_capture`
对 `trades.jsonl` 是 **87/227=38%**；并入 `gt.jsonl` 后是
**172/241=71%**；仍缺大额 0.999/0.002 print。旧 76.6%/90.0% 只是另一次
小样本，不能当作稳定 capture 率。样本小且偏向高成交市场，但足以阻止
fill-rate / paper-live parity 结论。

B fill audit 在 21:46 CST 快照为 124 笔、0 violations / 0 pair-cap / 0
oversize。122 笔的 quote interval 已按 7200s 正常裁剪，但 print
provenance 全部匹配且 event `t0` 存在；保留区间内同口径审计为
expected=3 / booked=2（ratio 0.67，不触发 FLAG）。此前
`expected=1 vs booked=123` 是审计窗口与 state 保留窗口不一致，不是
phantom fill；108 unverifiable 也是旧快照计数。计数会随新成交和 interval
裁剪变化。最新 quote-plan parity 对 B/b200/b250/b300/$1K 都是 exact，
但没有 live fills；quote-plan parity 不等于成交级 parity。

### 535.8 分层审计结论

- **文件层**：hash/字节数全匹配；schema/重复/价格/尺寸/映射通过。
- **输入层**：gt/trades 排序、去重、causal vol/tick/mid、resolution
  sidecar 均检查；p_yes 用 last-write-wins，不取 max。
- **成交层**：2x FIFO queue、sweep reach、queue-ahead 扣减；`fill_audit`
  已修成队列感知，9.78 股 vs 70 股 ahead 不再误报。
- **记账层**：独立 `audit_replay.py` 6/6、0 errors；最终 coverage=100%。
- **比较层**：绝对额符号对 b18/b20 覆盖敏感；单位 edge 稳定领先。
- **实盘层**：当前采集不完整、无 live fills，NO-GO 不变。

证据：

- `data/research/end_horizon/old_data_audit_2026-10-27/`
- `data/research/end_horizon/clean6_final_2026-10-27/target_clean6.json`
- `data/research/end_horizon/clean6_final_2026-10-27/target_8w.json`
- `data/research/end_horizon/target_pair_selection_8w_2026-10-27.json`
- `scripts/audit_frozen_tape.py`
- `scripts/target_pair_selection.py`

**当前判定：旧数据可用于有明确口径的回测；highest-only 8 窗目标基准
+$1,296.49，半开 6 窗 +$925.20。绝对额“超越”不成立且对覆盖阈值敏感；
单位 edge/资本效率明显领先。当前 live capture 只有 38%（trades）/
71%（并集），无 live fills，仍 NO-GO，不上真钱。**

## 536. merge/edge 分解与 at-cap 执行实验：目标 merge 主导，我们仍是 edge 主导（2026-10-27 23:xx CST）

### 536.1 目标地址不是“纯无风险配对”

`target_clean6.py` 现在直接输出 pair lock、residual、merged shares 和
merge/buy，且窗口继续使用结束日文件 + 半开 `[start,end)`：

| target scope | total | pair lock | residual | merged/buy |
|---|---:|---:|---:|---:|
| clean-six | **+$925.20** | **+$986.90** | **-$61.70** | **24.37%** |
| eight-window | **+$1,296.49** | **+$1,304.99** | **-$8.50** | **24.37%** |

目标确实是 merge/pair-lock 主导，但 clean-six residual 为负；pair lock
是活动窗口会计，不是完整钱包权益，也不能称为无风险套利。

### 536.2 我们的基线仍是结算主导

s250 clean-six baseline：

- total **+$1,000.53**；merge **+$18.61**；settle **+$981.93**；
- merged shares **531.15**；buy shares **16,630.66**；
- merge/buy **3.19%**；merge P&L 占总 P&L **1.86%**。

因此不能把 s250 说成目标策略的复制。目标是 merge 主导，我们是
high-edge NO 结算主导；两者的收益来源不同。

### 536.3 at-cap 补腿实验

只改 low sleeve：持有单腿时，把补腿 bid 抬到“仍锁定 3c 的最高
post-only maker 价”，不新增价格过滤、不跨 ask、不是 taker。

| s250 clean-six | fills | merged shares | merge P&L | settle P&L | total |
|---|---:|---:|---:|---:|---:|
| baseline | 585 | 531.15 | +$18.61 | +$981.93 | +$1,000.53 |
| at-cap 3c | 662 | 926.60 | +$37.74 | +$1,321.92 | **+$1,359.66** |
| at-cap 2c | 667 | 1,027.28 | +$39.25 | +$1,303.16 | +$1,342.41 |

3c 增量 **+$359.13**，窗口 `[+12.15, +47.29, +163.92, +44.44,
+83.51, +7.82]`，**6/6 正**，mean +$59.85，sd $57.91，t 2.53，
95% t-CI `[-$0.92, +$120.63]`。统计上仍是 suggestive，不是已证实。

机制不是“纯 merge alpha”：

- low YES **14.50 → 378.03 股**；
- low NO **7,051.60 → 9,288.14 股**；
- q YES **604.62 → 636.54 股**；
- q NO **8,959.95 → 8,948.97 股**；
- merge/buy **3.19% → 4.81%**，merge 仍只占总 P&L **2.78%**。

增量来自补腿成交与 low-NO 容量共同变化。b15 纯配对臂
（pair-only 3c）**+$308.91 < baseline +$351.03**，说明不能 pivot 到
“只追配对”；保留原 NO 报价引擎才是正增量来源。

### 536.4 剂量、队列和资金对照

| control | baseline | at-cap 3c | increment | 正窗 |
|---|---:|---:|---:|---:|
| s150, 2x | +$955.53 | +$1,334.85 | **+$379.31** | 6/6 |
| s250, 4x | +$882.58 | +$1,052.34 | **+$169.76** | 5/6 |
| s300, 2x | +$994.38 | +$1,338.30 | **+$343.92** | 5/6 |
| $1K, 2x | +$336.86 | +$385.04 | **+$48.18** | 5/6 |
| $1K, 4x | +$237.90 | +$265.88 | **+$27.98** | 4/6 |

s150 增量 t 2.74，t-CI `[+$4.01, +$122.43]`，是当前最强的小资金
信号；s250 3c 仍是更高的绝对额候选。s300 at-cap 低于 s250 at-cap，
排除“只是放大 low size”的解释。$1K 4x 只有 4/6 正且 CI 跨 0，
说明 at-cap 在悲观队列/小资金下不是保证有效。

b14/b17 仅作 robustness：b14 +$0.56、b17 +$45.52；两者 fresh-book
覆盖 58.2%/67.4%，不作主排序。

### 536.5 数据与回测审计

- 冻结 tape 的 10 个文件与 resolution 2 个文件 SHA-256/字节数全部匹配
  manifest。
- 结构审计：books 5,237,648 行、0 duplicate `(cond,ts)`、0 crossed、
  0 非法价格/尺寸；gt 662,480 行、trades 115,393 行、universe_hist
  1,012 snapshots、pyes 5,278,051 行均 0 坏字段；activity 79,801 行、
  1 个跨文件边界重复。
- 所有 at-cap/剂量/资金/队列 payload 共 **81 个**通过
  `audit_replay.py`（57 + 12 + 12，**0 errors**），审计使用同一冻结
  tape、最终 settlement cutoff `2026-10-26T20:42:00Z`、`[start,end)`
  窗口和独立 mark/quote/tick 证据。
- 证据目录：
  `data/research/end_horizon/merge_edge_atcap_2026-10-27/`。

### 536.6 live/preview 链路修复与独立前向臂

发现并修复了一个真实配置断点：`combined_historical_replay.py` 和
`combined_shadow.py` 已有 `pair_complete_at_cap`，但
`combined_live_preview.py` 没有把 at-cap 两字段写入 `LOW_CFG`；
paper state 的 flat fingerprint 也没有记录这两个字段。现已：

- preview 增加 `--low-pair-at-cap` / `--low-pair-min-edge`；
- 新增 profile `b250_atcap3c`；
- paper v2 fingerprint 增加 flat `low_pair_at_cap` / `low_pair_min_edge`；
- `live_combined.py` 注册 profile、paper state、forward arm 和 4c/72h
  gate 参数；
- watchdog 注册独立 paper arm；
- `start.json` / `first_quotes.json` 记录首次非零报价
  **2026-10-27T15:26:42Z**。

独立 paper arm：
`data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095`。
运行中 quote-plan parity 曾达到 **6/6 exact，0 missing/extra**
（15:40 快照为 4/4 exact）；
`paper_config_ok=true`，live gate 只因 120h gate 未到期和 conclusion
未 ready 而拒绝。当前尚无 fill，成交级 parity 仍 open。

### 536.7 当前结论

- 目标地址：**merge/pair-lock 主导**，residual 可为负，不能称无风险。
- 我们：**edge/结算主导**；at-cap 是有效的执行增量，但 merge 仍只占
  约 2.8%，不是目标复制。
- 历史证据：s250/s150 在 2x 下强、4x 下减弱、$1K 4x 不显著；
  绝对值不能声称超过目标，单位 edge/资本效率仍明显更高。
- 前向：独立 at-cap paper 臂已启动并 exact parity；需要 72h/120h
  gate、settlement coverage 和成交级 parity。
- **仍 NO-GO，不上真钱。**

## 537. low90 扩带否决；merge 比例不是风险指标（2026-10-28 00:xx CST）

### 537.1 低带扩到 0.90 的六窗实验

只把 low sleeve 的 `max_leg` 从 0.85 扩到 0.90，其余参数、冻结 tape、
最终结算 cutoff 和 `[start,end)` 窗口完全不变；同时跑 baseline 和
at-cap 3c。2× FIFO 的 clean-six：

| clean-six, 2× | fills | buy shares | merged shares | merge/buy | merge P&L | settle P&L | total | edge | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| low85 at-cap 3c | 662 | 19,251.68 | 926.60 | 4.81% | +$37.74 | +$1,321.92 | +$1,359.66 | 7.063c | $1,128.10 |
| low90 baseline | 674 | 22,513.89 | 586.70 | 2.61% | +$21.72 | +$1,141.64 | +$1,163.36 | 5.167c | $1,115.83 |
| low90 at-cap 3c | 835 | 28,108.69 | 1,253.98 | 4.46% | +$54.38 | +$1,496.23 | +$1,550.61 | 5.517c | $1,285.53 |

low90 at-cap 的绝对值最高，但这是**买入更多低带 NO**，不是更多配对：

- low85 at-cap → low90 at-cap：low NO **9,288.14 → 18,704.93 股**，
  low YES **378.03 → 833.16 股**，merged **926.60 → 1,253.98 股**；
- merge/buy 反而从 **4.81% 降到 4.46%**；merge P&L 仍只占总 P&L 约 3.5%；
- low90 at-cap 相对 low90 baseline 的增量 +$387.24，窗口
  `[+81.82, +102.14, +192.46, +77.73, -120.52, +53.60]`，mean +$64.54，
  t 1.54，95% t-CI `[-$43.12, +$172.20]`，仍是 suggestive；
- 相对 low85 at-cap 的增量只有 +$190.95，窗口
  `[+227.05, +47.60, +184.60, +70.59, -457.71, +118.81]`，t 0.31，
  CI `[-$229.66, +$293.31]`，不能证明更优。

b20 是决定性的坏窗：low90 at-cap **−$69.93**，low85 at-cap
**+$387.78**；损失集中在 Miami（−$272.01）和 Karachi（−$263.88），
是裸 NO 的事件尾部，不是盘口审计误差。

### 537.2 4× FIFO 复核

| clean-six, 4× | fills | buy shares | merged shares | merge/buy | total | edge | 正窗 |
|---|---:|---:|---:|---:|---:|---:|---:|
| low85 at-cap 3c | 385 | 13,431.81 | 551.33 | 4.10% | +$1,052.34 | 7.835c | 6/6 |
| low90 at-cap 3c | 510 | 19,769.12 | 738.16 | 3.73% | +$1,283.14 | 6.491c | 5/6 |

low90 在 4× 下仍然 b20 **−$120.57**，而 low85 为 +$178.04。扩容带来的
是更多裸 NO 成交和更大回撤，不是更稳的配对锁利。**否决 low90 扩带**。

### 537.3 “更多 merge”为什么不能替代 edge

已完成的 pair 如果总成本 `c < 1`，确实锁住 `1-c`，不再依赖该市场谁赢；
但策略层面仍有四层风险：

1. 首腿在补腿前是裸腿，仍需结算概率；
2. 补腿可能没有对手方，残腿继续持有；
3. 强行提高 YES 补腿价会压缩 `1-c`，甚至把 pair 做到 `>=1`；
4. 更多配对占用共享库存，会挤掉更高 edge 的成交。

历史对照也一致：早期 `pair-at-cap` 做到约 **18% merge/buy**，但只有
**+$1,352 / 3.03c / 5-of-7**；低 merge 基准为
**+$1,569 / 3.97c / 6-of-7**。b15 纯 pair-only 为 **+$308.91**，低于
保留 NO 引擎的 **+$351.03**。目标是 merge 主导，但 clean-six residual
仍是 **−$61.70**；它的 24.37% merged/buy 不是靠“多下单”直接复制的。

### 537.3b 目标“几乎一直正”到底来自哪里

必须把目标拆成两层看，不能只说“它靠 merge”：

- clean-six 的 pair lock **六个窗口全为正**：
  `[+170.94, +129.65, +27.47, +240.42, +241.85, +176.56]`；
  但 total 只有 **4/6 正**，b18/b20 被 residual 拖负；
- 长期 6 个有规模月份总净额 **+$32.49K**，其中配对条件约 **+$169.47K**，
  裸 YES **−$39.10K**、裸 NO **−$83.58K**、open 残留 **−$14.31K**；
- 月度 net 6/6 为正，但 8–10 月剔除每月 top1% 条件后分别约
  **−$5.7K/−$10.2K/−$10.8K**；目标的“稳定”是配对引擎 + 尾部大赢单
  − 裸腿失血的净结果，不是每一笔都无风险。

单位经济也不同：

- 目标 pair lock / merged share 约 **1.78c**，residual / residual share
  约 **−0.04c**；它需要 merge 来覆盖残腿；
- 我们 low85 at-cap 的 merge P&L 每个窗口也都是正，但总计只有
  **+$37.74**；pair / merged share 约 **4.07c**，residual / residual
  share 约 **+7.21c**。我们的残腿单位 edge 反而高于 merge，强行多配对
  可能挤掉更赚钱的残腿。

因此“目标能一直靠 merge，我们靠 edge 会不会不稳”这个担心是成立的：
当前 b250 atcap 仍是 **edge/结算主导**，没有证明长期月度稳定；但把同一
低带 NO 引擎强行改成更多 merge，历史上已经出现 edge 下降、尾部变差。
要复制目标的稳定性，需要单独做“目标式双边小单 pair engine”，而不是在
当前 carry 臂上继续降补腿价。该方向必须先通过：

1. 5 股左右小单、广覆盖、双边被动报单；
2. pair cost ≤0.98、残腿价格带和事件上限同时约束；
3. 逐月 pair lock 为正且残腿总 P&L 不再拖成负；
4. 2×/4× FIFO、回撤和目标式 top1% 剔除后的压力测试。

在这些条件满足前，不能把目标的历史稳定性直接迁移到我们身上，也仍
**不上真钱**。

### 537.3c 直接放开 cheap YES 的 pair-init pilot 也失败

为了区分“补腿不够”与“根本没有 cheap YES 首腿”，b15 又跑了一个单变量
pilot：low sleeve 的 `min_leg` 从 0.80 放到 0.0，保留 low85、at-cap 3c、
24–48h 和 2× FIFO。结果不是更多 merge，而是更多未配对 cheap YES：

| b15 | fills | buy shares | merged shares | merge P&L | settle P&L | total |
|---|---:|---:|---:|---:|---:|---:|
| low85 at-cap 3c | 98 | 2,685.13 | 205.61 | +$7.92 | +$355.27 | +$363.18 |
| pair-init, cheap YES floor 0.0 | 223 | 4,043.64 | 127.52 | +$5.24 | +$257.00 | +$262.24 |

fill 翻倍、YES 成交增加，但 merge 反而减少；说明目标的 merge 不是
“把 YES 下限打开”就能得到，仍然依赖它的选腿、队列和补腿节奏。该 pilot
通过独立审计，但**否决**，不进入前向或实盘。

### 537.4 审计与验证

- low90 2× 12 个、low90 4× 6 个、q-at-cap 4 个、pair-init 1 个新
  payload 全部通过 `audit_replay.py`：**23/23，0 errors**；加上原 81 个，
  累计 **104/104，0 errors**；
- 冻结 tape 10 文件 + resolution 2 文件重新校验 SHA-256：**12/12 OK**；
- 新 payload 全部 `settlement_coverage=1.0`、`unknown_cost=0`、
  fills 在 `[start,end)` 内；
- 全量测试 **635 passed**；
- 证据目录：`data/research/end_horizon/merge_edge_atcap_2026-10-27/`。

### 537.5 决策

保留 **low85 at-cap 3c（`b250_atcap3c`）** 作为唯一历史/前向候选；
不注册 low90 profile，不把 low90 加入 paper/live。更多 merge 只能作为
新的、单独预注册的假设，必须同时证明补腿成本、残腿选择和回撤不恶化，
不能仅凭 merge 比例上升晋级。

当前仍 **NO-GO**，不上真钱；等 low85 at-cap 的 72h/120h 前向 gate、
成交级 paper/live parity 和 settlement coverage 通过后再讨论小额实盘。

## 538. “更多 merge”的六窗检验、目标单腿成本与外部证据（2026-10-28 01:xx CST）

这一节回答一个更具体的问题：目标也有大量未配对腿，为什么不能简单地说
“merge 变多就可以不管单腿”？答案不是“单腿一定不能留”，而是**单腿必须
被 pair lock 和残腿选择预算覆盖**；只看 merged/buy 比例会把风险换名字。

### 538.1 数据修复与审计

旧的 yes24 payload 有两个问题：`effective_config` 没有写入 YES sleeve，
且部分窗口的 `pyes_file` 指向会继续增长的 `data/weather/pyes_ledger.jsonl`，
而不是冻结副本。已用冻结
`data/research/_frozen/tape_20261025T1850Z/pyes_ledger.jsonl` 重跑全部
2×/4× 12 个窗口；经济结果与旧值相同，但配置、冻结来源和审计链现在是完整的。

- 冻结 tape 10 文件 + resolution 2 文件 SHA-256/字节数：**12/12 OK**；
- 新增 yes24、窄带 at-cap、宽带、4× 和 pilot payload 全部通过
  `audit_replay.py`：**139/139，0 errors**；
- 全量测试 **638 passed**；
- 证据：`data/research/end_horizon/merge_edge_atcap_2026-10-27/`
  的 `variant_summary.json`、`audit/audit_yes24.json`、
  `audit/audit_merge_variants.json` 和 `target_first_leg_65w_2026-10-28.json`。

### 538.2 目标地址的单腿不是“默认可以忽略”

对当前 `target_closed.jsonl` + `target_open.jsonl` 重新计算：

| 结构 | 条件数 | 净额 |
|---|---:|---:|
| 双边条件 | 23,465 | **+$165,238** |
| 其中 pair lock | — | **+$79,595** |
| 其中 residual | — | **+$85,643** |
| 仅 YES | 29,397 | **−$137,749** |
| 仅 NO | 4,122 | **+$5,995** |
| 合计 | — | **+$33,484** |

也就是说，目标的双边条件确实赚钱，但**pair lock 本身只有约 $79.6K，
覆盖不了所有裸腿亏损；另一半以上来自 residual 的方向性选择**。clean-six
里 pair lock 六个窗口全正（`+170.94/+129.65/+27.47/+240.42/+241.85/+176.56`），
total 却只有 4/6 正，residual 合计 −$61.70。8–10 月剔除每月 top1% 条件后，
目标整体仍分别约 **−$5.6K/−$10.0K/−$11.4K**。

65 个 24h 活动窗口（脚本实际读取到的完整窗口）按首腿拆分：

| 首腿 | 条件数 | 买入股数 | 条件完成率 | 总 P&L | 单位 edge |
|---|---:|---:|---:|---:|---:|
| NO first | 7,807 | 819,681 | 89.0% | +$4,998 | **+0.61c** |
| YES first | 5,872 | 554,621 | 92.0% | +$5,278 | **+0.95c** |

目标的完成率很高，所以少量未配对腿可以当作已知成本；这不是“未配对腿
没有成本”，而是“完成率足够高，pair lock + 选腿可以覆盖”。目标的
YES 0.10–0.20 首腿在 8/9/10 月分别约 `+0.08/+0.64/+0.94c`，而
0.20–0.50 在 10 月约 `−$757`，说明连目标自己的宽 YES 也不是每月稳定。

### 538.3 我们的四个变体

所有数值为 clean-six、冻结输入、2× FIFO（除标注 4×）；单位 edge 为
total / 买入股数，maxDD 为窗口内 fresh-book 最大值。

| 变体 | fills | merged | merge P&L | settle P&L | total | edge | maxDD | total/maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| low85 at-cap 3c | 662 | 926.60 | +$37.74 | +$1,321.92 | **+$1,359.66** | 7.063c | $1,128.10 | 1.205 |
| yes24 0.10–0.20, 5 股 | 790 | 979.88 | +$41.18 | +$1,373.69 | **+$1,414.87** | 7.250c | $1,003.36 | 1.410 |
| narrow yes + at-cap 2c | 801 | 1,035.13 | +$42.38 | +$1,378.32 | **+$1,420.70** | 7.242c | $1,003.36 | 1.416 |
| broad yes 0.10–0.50 + at-cap 2c | 1,245 | 1,440.03 | +$62.77 | +$1,323.84 | **+$1,386.61** | 6.438c | $945.41 | **1.467** |

4× FIFO：

| 变体 | fills | merged | merge P&L | settle P&L | total | edge | maxDD | total/maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| yes24 0.10–0.20, 5 股 | 440 | 585.00 | +$24.47 | +$1,036.70 | **+$1,061.17** | 7.905c | $689.02 | 1.540 |
| broad yes 0.10–0.50 + at-cap 2c | 742 | 864.59 | +$37.62 | +$1,017.77 | **+$1,055.39** | 7.177c | $653.48 | **1.615** |

相对 yes24 的增量：

- narrow at-cap 2c：`+$5.83`，4/6 正，t 2.15；merge 只多 `+$1.20`，
  maxDD 不变；绝对额太小，不能当作已证实的升级；
- broad at-cap 2c：`−$28.26`，3/6 正，t −0.73；4× 为 `−$5.78`，
  3/6 正，t −0.24。它确实把 maxDD 降低约 5%–6%，但总 edge 从
  7.25c 降到 6.44c（2×）/7.18c（4×）。

### 538.4 为什么 broad 的“更多 merge”没有变成稳定收益

broad 的未配对 YES 从 yes24 的 **409 股** 增到 **1,272 股**；YES sleeve
里“首腿已被合并、补腿单仍在同周期成交”的裸 NO 从约 **3.4 股** 增到
约 **334 股**。b15 按 YES 入场价拆解，broad 的 pair lock 在
0.10–0.30 只有约 **$1**，主要正收益来自 0.30–0.50 未配对 YES 的尾部
命中（约 **+$17.7**）；这不是 merge alpha，而是方向性选腿。目标能靠
0.20–0.50 的选腿赚钱，我们目前的模型/队列没有证明能复制这段。

因此 broad 的准确定位是：**风险优先的候选**，不是“更赚钱的主策略”。
它降低了 mark-to-market maxDD，却增加了裸 YES/裸 NO 库存和 residual
依赖；在没有更长前向样本之前，不能把 maxDD 下降解释成整体更安全。

### 538.5 外部证据

Polymarket 官方文档明确：merge 是 `1 YES + 1 NO -> $1` 的库存转换，
不是额外收益；做市必须跟踪库存、偏斜报价、取消陈旧订单，并在退出时
主动处理剩余方向性暴露：

- <https://docs.polymarket.com/trading/positions/manage>
- <https://docs.polymarket.com/trading/market-making>
- <https://docs.polymarket.com/concepts/negative-risk>
- <https://docs.polymarket.com/trading/fees>（weather maker fee 0，
  taker fee 0.05，maker rebate 25%）

研究侧也一致：

- Feil & Nendel, *Optimal Market Making in Prediction Markets*,
  arXiv:2607.17991：同时控制 running inventory 和 terminal settlement
  risk，在几乎不损失期望收益的情况下大幅降低 PnL 标准差、VaR 和 ES；
- *Executable Arbitrage and Market Efficiency in Prediction Markets*,
  arXiv:2608.00666：payoff no-arbitrage 不等于协议可执行套利，资本锁定、
  conversion 路径和库存回收决定可执行性；
- *Time-Varying Favorite–Longshot Bias in Polymarket Weather Markets*,
  arXiv:2610.13593：天气市场 longshot 在远期限高估、favorite 在最后
  1–12 小时高估；Buy-NO 的 taker 结果不能直接当 maker 可执行收益；
- *Cooperative Multi-Agent Reinforcement Learning for Market Making on
  Prediction-Market Order Books*, arXiv:2610.26789：Polymarket 薄盘做市
  的 adverse selection 和库存风险很强，多个 held-out 配置并未建立正
  portfolio value；
- *The Favorite-Longshot Bias in Prediction Markets*, arXiv:2609.12878：
  低价 longshot 的系统性亏损依赖于合约分组方式，不能把“便宜 YES 默认
  归零”当成无害。

### 538.6 决策

1. 不替换主候选：继续保留 **low85 at-cap 3c（b250_atcap3c）** 作为唯一
   主历史/前向候选；yes24/narrow at-cap 只保留为小样本弱改进；
2. broad 只作为**风险优先研究候选**，不注册 live/profile，不因为 maxDD
   下降就晋级；需要更长前向、裸腿成本、事件尾部同时通过；
3. 不把“单腿默认亏”当成忽略项。接受单腿的条件是
   `pair lock + residual 选腿收益 > 裸腿期望成本`，而不是只看 merged/buy；
4. 当前仍 **NO-GO**；先等 low85 at-cap 的 72h/120h gate、真实 paper
   fills、settlement coverage 和 paper/live 成交级 parity。不上真钱、
   不上杠杆。

## 539. 外部实战观点复核：目标不是“全靠 merge”，更多 merge 也不等于更安全（2026-10-28 02:xx CST）

这一节是 §538 的外部交叉验证。检索对象包括公开钱包、公开代码、HN
实战讨论、行业博客和论文；匿名论坛观点只作为假设来源，不作为统计
证明。完整摘录和链接在
`data/research/end_horizon/external_views_2026-10-28.md`。

### 539.1 最接近的公开实战案例

Kacho 公开了 2026-01 至 2026-04 的体育/电竞做市钱包和代码：

- 3,858 笔 bet、成交额约 `$95,830`、净实现 **+$4,973.06**；
- 已配对套利 **+$8,293.46**；
- 未对冲方向性残腿 **−$3,184.78**；
- 取消比赛退款 **−$134.43**、费用/舍入 **−$1.19**；
- 月度净额从 2 月 `+$2,505.56` 降到 3 月 `+$390.40`；
- 作者归因：stale odds（最多约 30 分钟旧）、更快对手扫单、de-vig
  偏差、扩张到自己不会定价的市场；后期把下单量降到 10 股。

这不是“merge 失败”的案例，而是“配对腿赚钱、强制残腿亏钱”的案例。
它和我们的 broad YES 结果同构：merge 上升，不等于总风险下降。

同一项目的公开 issue 还暴露了数据事故：归因脚本把净额算成
`$39,595.61`，是公开值 `$4,973.06` 的约 8 倍；4,168 个 outcome
token 中 414 个出现负净股数，43,750 股“卖出但从未买入”，最后用
leaderboard 总额减重放值的 plug 把差额藏进 `v2_era`。作者复现后删除
了该脚本。这个案例直接支持我们坚持 share conservation、cost closure
和“不允许静默容错”的做法。

### 539.2 网络实战观点的共同点

- HN 双面套利帖下的 `sharp_runner_84`：Polymarket 两侧深度经常
  不对称（一侧 5k、另一侧 30k），一边成交、另一边不成交；必须有
  naked position tracker，在残腿平掉前停止新配对，否则“以为在套利，
  实际在累积方向性风险”。
- HN 对 Kacho 的评论：约 `$5k` 的美元 P&L 本身信息量很小；更有信息量
  的是 fill count 和每笔成交相对买入价的平均 edge。做市 edge 小且频繁，
  modest sample 就可能跨过 95% 线；同样 P&L 的方向性记录很少能做到。
- 一个匿名 HN 做市帖：1 手时策略很好，但成交量相对市场变大后利润在
  某个点见顶，之后逆向选择越来越重；作者认为回测会高估，因为真实
  对手会立刻对报价反应。
- `warproxxx/poly-maker` README 直接警告：Polymarket 做市竞争激烈、
  可能亏钱，是研究框架不是赚钱保证；必须 paper 先行、小 size 上线。
  它的策略层用 inventory skew、volatility/toxicity、regime、risk caps
  控制库存，并把 merge 当作库存出口，而不是独立 alpha。

这些观点不是受控实验，但方向高度一致：**真正的风险是未配对库存、
陈旧报价、深度不对称和结算尾部，不是 merge 比例本身。**

### 539.3 论文和操作层补充

- arXiv:2607.17991：预测市场做市要同时控制 running inventory 和
  terminal settlement risk；最优报价能显著改善 downside protection，
  同时保留大部分期望收益。
- arXiv:2610.26789：Polymarket 薄盘的 adverse selection/库存风险很强；
  多个 held-out 配置都没有建立正的平均组合价值。
- arXiv:2608.00666：payoff no-arbitrage 不等于协议可执行套利；
  conversion 路径、资本锁定和库存回收决定可执行性。
- arXiv:2610.13593：天气市场 longshot 高估主要在远期限，favorite 高估
  在最后 1–12 小时更强；Buy-NO 的 taker 结果不能直接当 maker 收益。
- `poly-maker` issue #16：merge 代码只处理 EOA 钱包；token 在
  Polymarket web/proxy 钱包时会失败。我们的 live 路径必须用实际钱包
  dry-run，确认 `mergeable` 列表、持仓位置和签名/relayer 路径一致。
- 2026-04 巴黎机场温度传感器疑似被热风设备影响的公开报道，以及 HN
  讨论，提醒天气盘存在结算源/传感器完整性风险；具体原因仍未被公开
  证实，不能把热风枪说法当成已证实事实，但这一类风险是真实的。

### 539.4 对我们策略的重新表述

目标地址不是“全靠 merge”：

- 长期结构中 pair lock 约 `+$79.6K`，但 residual 约 `+$85.6K`、
  仅 YES 约 `−$137.7K`、仅 NO 约 `+$6.0K`，总净额约 `+$33.5K`；
- 65 个 24h 样本的 NO-first/YES-first 条件完成率约 **89%/92%**；
- clean-six pair lock 六窗全正，但 total 只有 4/6 正，residual 合计
  约 `−$61.70`；8–10 月剔除每月 top1% 条件后整体仍分别约
  `−$5.6K/−$10.0K/−$11.4K`。

所以目标是“高完成率配对 + 残腿选择 − 裸腿成本”，不是“单腿默认亏
所以可以忽略”，也不是“几乎每月都稳定正收益”。它的稳定性来自完成率
和库存控制，不只是一个 merge 按钮。

我们的 broad YES 变体正好说明“更多 merge”会换风险：

| 相对 yes24 | total | merge P&L | merged | 未配对 YES | 陈旧裸 NO | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| broad 0.10–0.50 + at-cap 2c | **−$28.26** | **+$21.59** | +460.15 股 | +863 股 | 约 +330.6 股 | −$57.95 |

merge 和 maxDD 都改善了，但 total 变差、裸腿库存大幅上升；这不是
“更安全”，而是“用 residual/尾部风险换 mark-to-market 回撤”。

### 539.5 决策与下一步

1. 主候选不变：**low85 at-cap 3c（b250_atcap3c）**；不把 broad
   注册成 live/profile。
2. 评价目标改为 `pair lock + residual 选腿收益 − 裸腿期望成本`，
   同时报告 completion rate、未配对库存、最差事件损失和 2×/4× FIFO；
   不再用 merged/buy 作为晋级指标。
3. 在 broad/目标式 pair engine 前向前，先修复“首腿已合并后旧补腿挂单
   仍在盘口成交”的执行风险；否则 broad 的 334 股陈旧裸 NO 会在 live
   重演。
4. 实盘前用实际钱包做 merge dry-run，确认 EOA/proxy/Safe 路径；并把
   share conservation 加到钱包级归因审计，禁止 plug。
5. 继续等 low85 at-cap 的 72h/120h paper gate；不重启 PID 73832。
   当前仍 **NO-GO，不上真钱、不上杠杆**。

## 540. 目标式 YES 0.30–0.50：clean-six 略好，OOS 失败（2026-10-28 02:xx CST）

这一节测试一个更具体的假设：目标 9 窗活动数据里，YES 首腿最好的
不是整个 0.10–0.50 宽带，而是 **YES 0.30–0.50**（+$430.7 / 1.30c）。
如果只做这个中低价带，能否在提高 merge 的同时不增加 broad 的残腿
YES？配置是：YES sleeve 5 股、0.30–0.50、24–48h、首腿 edge 1c、
at-cap 补腿 2c；low85 at-cap 3c 和 q sleeve 完全不变。

### 540.1 clean-six 2×/4×

2× 六窗（cycle）：total **+$1,301.26**、merge **+$53.51**、settle
**+$1,247.75**、merged **1,237.81**、buy **16,050.09**、edge
**6.302c**、maxDD **$1,078.03**、2/6 正。相对 low85 at-cap 3c：
total `-$58.40`、merge `+$15.77`、maxDD `-$50.07`、edge
`-0.761c`。这是明确的负结果，不是中间路线。

4× 六窗（cycle）：total **+$1,014.43**、merge **+$30.44**、merged
**710.85**、edge **7.110c**、maxDD **$761.60**、1/6 正；相对
4× baseline **+$1,052.34** 少 **-$37.91**。maxDD 改善被 residual
YES 和低 total 抵消。

### 540.2 真正的 OOS：b22+b23

用未参与选参的 b22（10-22→23）、b23（10-23→24）同口径跑 low85 和
新变体。b22/b23 的结算覆盖率为 **1.0000/0.9939**。旧 b24 book-mode
行只保留作历史，不进入当前证据。

主 OOS b22+b23：

| 变体 | total | buy | edge | merge | maxDD |
|---|---:|---:|---:|---:|---:|
| low85 at-cap 3c | **+$381.33** | $3,674.84 | **8.463c** | +$6.67 | $737.97 |
| YES 0.30–0.50 at-cap 2c | **+$333.48** | $3,582.34 | **7.189c** | **+$12.75** | $708.12 |

新变体把 merge P&L 从 `+$6.67` 提到 `+$12.75`，但 total 少
**-$47.85**、单位 edge 少 **-1.274c**，residual YES 从 12.95 升到
189.35 股。这正是 broad 的同一失败模式：更多 merge 被更低的 residual
edge 抵消。

主候选 low85 at-cap 3c 的 4× OOS b22+b23：total **+$303.68**、
buy **$2,379.62**、edge **10.536c**、merge **+$3.56**、maxDD
**$463.16**、2/2 正。4× 目标 YES 变体为 **+$288.88 / 9.141c**、
maxDD **$444.67**，residual YES 108.92 股；total 少 **-$14.80**、
edge 少 **-1.395c**。

### 540.3 剂量控制

旧 b15 剂量控制是 book-mode，不用于当前决策。cycle clean-six 表已经
把目标 band 与 low85 baseline 同口径比较；不需要新增这些门禁。

### 540.4 审计

- 冻结 tape + final resolution SHA-256/字节数 **12/12 OK**；
- 新 cycle payload **16/16** 通过 `audit_replay.py`：6 个 clean-six 2×、
  6 个 4×、2 个 OOS 2×、2 个 OOS 4×，**0 errors**；
- clean-six 全部 `settlement_coverage=1.0`、`unknown_cost=0`；
  b22/b23 OOS 覆盖率 1.0/0.9939；
- 证据：`data/research/end_horizon/target_yes_band_2026-10-28/`，
  汇总见 `summary.json` 和 `README.md`。

### 540.5 决策

**不晋级。** 不注册 live/profile，不新开 paper 臂，不围绕
YES 0.30–0.50 继续调参。主候选仍是 **low85 at-cap 3c
（b250_atcap3c）**；当前仍 **NO-GO，不上真钱、不上杠杆**。
这个实验的价值是负证据：merge 增加和 maxDD 下降可以同时出现，但
只要 residual edge 被稀释，OOS 总收益就会掉队。

## 541. 追加外部检索：pair lock 会衰减，执行原子性是独立风险（2026-10-28 03:xx CST）

这是对 §539 的补充检索，专门回答“目标式 pair/merge 是否可以作为
长期稳定收益”。检索新增了公开复盘、开源实现、订单簿微观结构、天气
市场效率和幽灵成交论文；完整摘录见
`data/research/end_horizon/external_views_2026-10-28.md`。结论不变：
**更多 merge 不是风险指标；只有完成率、单位 edge、未配对库存和最差
事件损失同时改善，才算更安全。**

### 541.1 Kacho 的 pair lock 会随成交率衰减

Kacho 的公开复盘给出了同一批体育/电竞做市的月度拆分：

| 月份 | locked pair profit | fill rate |
|---|---:|---:|
| 2026-01 | +$2,865 | 37.4% |
| 2026-02 | +$4,158 | 15.0% |
| 2026-03 | +$1,254 | 5.0% |
| 2026-04 | +$17 | 1.0% |

这不是“merge 失效”，而是 maker 队列、报价新鲜度和竞争速度把配对
入口关掉了。作者原话是 “The edge was real. I was just too slow to
keep it.” 对我们的含义：天气模型再准，如果报价排不到队、成交后补腿
不来，pair lock 也不会自动发生。目标式策略的长期稳定性不能只靠历史
merge P&L 证明。

来源：<https://kacho.io/why-my-polymarket-arbitrage-bot-lost-money>

### 541.2 新增的硬证据

- **可执行套利容量有限**（arXiv:2605.00864，NBA）：75M+ 订单簿快照、
  173 场比赛；单市场可执行异常只有 7 段，中位持续 3.6 秒；组合套利
  290 段，中位收益 101 bps，但 76.9% 的机会平均只能执行 **14.8 股**，
  作者判断可提取利润严格受限于 retail scale。pair/merge 不是可无限
  放大的容量策略。
- **天气市场通常比单一公共预报更准**（arXiv:2609.23969，Kalshi）：
  七个美国城市五年数据，六个城市的市场隐含预报优于最强单一公共预报
  NBM；首个小时末 RMSE 约低 10%，市场通常领先公共预报更新。不能
  假设“我们的天气模型比市场准”就是稳定 edge；执行和选腿才是主战场。
- **最优做市要控终局风险**（arXiv:2607.17991）：预测市场做市必须同时
  控制 running inventory 和 terminal settlement risk；最优报价相对
  短视基准能改善 downside protection，但要让渡一部分期望收益。
- **可执行套利不等于 payoff 无套利**（arXiv:2608.00666）：conversion
  路径、资本锁定和库存回收决定机会是否真的可吃。
- **公共订单簿方向不可靠**（arXiv:2604.24366）：Polymarket 公共
  feed 推断的成交方向与链上 ground truth 只有约 59% 一致（均值
  0.615，95% CI 0.58–0.65）；必须用链上 `OrderFilled` 校准。这支持
  我们坚持 tape/链上对账，而不是只信公共 feed。
- **幽灵成交/原子性缺口**（arXiv:2609.17902、arXiv:2606.16852）：
  Polymarket 链下撮合、链上结算；订单链下匹配后仍可能链上失败。
  两篇论文分别统计到 1.8M 和 2.04M 笔回滚的 `matchOrders`，高峰期
  回滚率可达 24.3%。对做市方的含义：**API 显示成交不等于链上成交，
  必须用钱包/USDC delta 或链上事件验证 fill。**
- **merge 路径不是通用的**：`warproxxx/poly-maker` README 明确说
  做市可能亏钱、只是 research harness；merge 只走 EOA 路径，Safe/
  proxy 钱包的 relayer 路径尚未接通。issue #16 也报告了 token 在
  web/proxy 钱包时 merge 失败。paper 账本正确不代表 live 钱包路径
  正确。
- **公开审计的反例**：Uruguabot（作者卖工具，存在利益冲突）报告同一
  策略 frictionless shadow A/B `+11% ROI`、真实成交 `−27%`；最大
  亏损来自 bot 自动接管并非它开的钱包仓位（约 `−$591/3 天`），还
  遇到 positions API 滞后造成的 ghost fills。其教训是“回测不建模
  滑点就是 fiction”“bot 没开的仓位绝不要自动接管”。

### 541.3 为什么“更多 merge”仍然可能更危险

一笔已完成配对在 merge 成功时锁住 `1 - p_yes - p_no - 费用`，方向
风险接近零；但一笔未配对残腿不是“默认归零”，而是有期望值
`q - p`（YES）或 `1 - q - p`（NO）和方差 `p(1-p)` 的二元仓位。
merge 比例上升可能来自三种完全不同的机制：

1. **完成率提高**：残腿更少，通常是好事；
2. **放宽准入/增加尝试**：pair 数量上升，但未配对库存和陈旧裸腿也
   上升，风险从方向性尾部换成执行/库存尾部；
3. **陈旧补腿成交**：首腿已 merge 后旧挂单仍成交，产生计划外裸腿，
   这是纯坏风险。

因此不能用 `merged/buy` 或 merge P&L 单独判断安全性。正确指标仍是
`pair lock + residual 选腿收益 - 裸腿期望成本`，并同时报告完成率、
未配对库存、最差事件损失、2×/4× FIFO 和 maxDD。外部证据和我们的
broad/YES 0.30–0.50 OOS 都指向同一结论：merge 增加、maxDD 下降，
完全可能伴随 total 和单位 edge 变差。

### 541.4 决策与下一步

1. 主候选仍是 **low85 at-cap 3c（b250_atcap3c）**；不因外部 pair
   叙事晋级 broad 或目标式 YES 0.30–0.50。
2. 继续等 72h/120h paper gate；不重启 PID 73832。
3. 在实盘/前向前补两项硬检查：
   - fill 级验证必须能落到链上成交或 USDC 余额变化，不能只看
     positions/order API；
   - 记录并回归测试“首腿已合并后旧补腿仍成交”的 stale completion，
     把产生的裸腿单独记账。
4. 目标 9 窗活动样本的 pair lock/residual 只能作为近似，不是完整
   钱包权益曲线；不得据此声称目标“长期稳定盈利”。
5. 当前仍 **NO-GO，不上真钱、不上杠杆**；首次真钱门槛不变
   （`$1K`、event cap `$67`、累计亏损 `-$100` 或 `-10%` 即停）。

   **历史注：** 这行是 2026-10-27 的 `$1K` 烟测口径。2026-10-28
   §557/§560 已明确 `$1K` 只作烟测、`$5K` 才是 at-cap 最小正式测试
   资金；`$5K` 的止损线待 72h/120h gate 后重定，不能直接套用 -$100。

## 542. at-cap 补腿 edge 剂量：3c 是平台，4c/5c 未证明升级（2026-10-28 03:xx CST）

这一节直接回答“是否应该用更宽松的补腿 edge 换更多 merge”。只改 low
sleeve 的 `pair_complete_min_edge`，其余配置与 `b250_atcap3c` 完全相同；
2c/3c 复用已审计 payload，4c 新跑 clean-six，5c 只跑 b15 验证平台。

### 542.1 clean-six 2×

| low pair edge | total | edge | merge P&L | merged | resid YES | maxDD | fills |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2c | +$1,342.41 | 6.939c | +$39.25 | 1,027.28 | 101.68 | $1,128.10 | 667 |
| **3c** | **+$1,359.66** | **7.063c** | **+$37.74** | **926.60** | **87.97** | **$1,128.10** | **662** |
| 4c | +$1,379.25 | 7.196c | +$34.81 | 819.29 | 86.68 | $1,128.10 | 661 |

4c-3c 的逐窗差为 `+17.29, -1.16, +0.18, 0, +2.33, +0.95`；
均值 **+$3.27**、t **1.148**、95% CI **-$4.05..+$10.58**，4/6 正。
b15 单窗贡献 +$17.29；不能称为已证实升级。旧 4c book-mode 的
`+$1,461.65` 和 5c b15 结果不再作为证据。

### 542.2 OOS b22+b23

| variant | total | edge | merge P&L | merged | maxDD |
|---|---:|---:|---:|---:|---:|
| 2c, 2× | +$369.54 | 8.119c | +$6.86 | 194.66 | $729.00 |
| **3c, 2×** | **+$381.33** | **8.463c** | **+$6.67** | **154.07** | **$737.97** |
| 4c, 2× | +$378.40 | 8.410c | +$6.39 | 143.00 | $743.93 |
| **3c, 4×** | **+$303.68** | **10.536c** | **+$3.56** | **69.26** | **$463.16** |
| 4c, 4× | +$291.32 | 10.094c | +$3.29 | 58.19 | $473.61 |

4c 对 3c 在 2× 少 **-$2.93**、4× 少 **-$12.36**；2c 2× 少
**-$11.80**。旧 book-mode 的 +$7.40/+$1.77 增量不再采用。

### 542.3 解读与决策

- 2c 是当前 fill-time pair cap 下最宽松的可执行点；merge 略多，但 total
  略低于 3c。
- 4c 是收紧方向：补腿成交更少、merge 更低、单位 edge 更高；clean-six
  total 的样本内增量不显著，OOS 为负且 maxDD 略差。2c 的 OOS 也为负。
- 因此这是 **平台/权衡**，不是“merge 越多越好”或“edge 越高越好”。
- **不晋级 2c/4c**；主候选继续用 **3c**。cycle 重跑的 12 个 payload
  全部通过 `audit_replay.py`（12/12、0 errors）；旧 book-mode 的 13 个
  payload 不再作为 A/B 证据。证据：
  `data/research/end_horizon/atcap_dose_2026-10-28/`。

## 543. combined live 的 merge 前撤单与 paper stale 复核（2026-10-28 03:xx CST）

### 543.1 paper 里没有“merge 后旧 quote 成交”

先用事件账本复核：判据是 fill 的 `print_ts` 晚于同 condition 的 merge，
且 fill 的 quote `t0` 明显早于 merge。直接用 `t0 < merge_ts` 会误报，
因为同一 cycle 新 quote 的 `t0` 可能只比 merge 时间戳早 1 秒。把边界
余量设为 2 秒后，`shadow`、`shadow_vg`、`shadow_c8k`、
`shadow_h8fav6f` 和 combined s150 的 stale fill 都是 **0 笔**。paper 的
cycle 顺序（process prints → merge → close/open intervals）已经把旧
interval 关掉，不存在回测层面的 stale completion 收益。

### 543.2 live 仍有链上 merge 等待窗口

`live_combined` 在 merge 交易确认期间，上一 cycle 的挂单仍可能留在
盘口；如果它们成交，就可能在该 condition 已 merge 后产生计划外裸腿。
修复不是策略门禁，而是执行顺序：

- `live.cancel_orders_for_conditions()`：只撤 `condition_id` 在本次
  merge 集合内的挂单，不动其他/手工订单；
- `merge_complete_sets(..., cancel_first=True)`：先撤单，撤单未确认
  （listing 失败、缺 condition id/order id、not_canceled、短响应）则本轮
  不 merge；
- `live_combined.run_cycle` 显式传 `cancel_first=True`；legacy
  single-sleeve 路径保持默认不变。

### 543.3 TDD 与回归

- 先写失败测试，确认旧实现报 `unexpected keyword argument` / 未传
  `cancel_first`；再实现最小修复。
- 新增：
  `test_merge_cancel_first_cancels_before_merge`、
  `test_merge_cancel_first_blocks_merge_on_refused_cancel`、
  `test_merge_cancel_first_blocks_on_missing_order_id`、
  `test_merge_cancel_first_blocks_on_missing_condition_id`、
  `test_live_merge_cancels_condition_orders_first`。
- 定向回归：live 35、combined 29、shadow 21、audit 41、pair replay 78；
  全量 **643 passed**。

这不是回测收益改进，也不会改变 paper fills；它把 live 的 merge 执行
对齐到“先撤旧 quote、再 merge、再重新报价”的安全顺序。当前仍
**NO-GO，不上真钱、不上杠杆**。

## 544. yes24 的 OOS 否决：merge 增加但 edge 被残腿稀释（2026-10-28 03:xx CST）

目标 9 窗活动样本里 YES 0.10–0.20 是正带，clean-six 的 yes24 也略高于
low85。本轮补上未参与选参的 b22/b23，结论是 **不晋级**。

| b22+b23 | total | edge | merge P&L | merged | resid YES | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| **low85 at-cap 3c, 2×** | **+$381.33** | **8.463c** | +$6.67 | 154.07 | 12.95 | **$737.97** |
| yes24 + low85, 2× | +$382.89 | 8.243c | +$9.58 | 179.07 | 93.10 | $718.15 |
| **low85 at-cap 3c, 4×** | **+$303.68** | **10.536c** | +$3.56 | 69.26 | 0.00 | **$463.16** |
| yes24 + low85, 4× | +$292.56 | 9.758c | +$5.35 | 85.88 | 59.00 | $455.07 |

2× 的 total 只多 **+$1.56**，伴随单位 edge **-0.220c**、merge
**+$2.91**、residual YES **12.95→93.10 股**；4× 下 total **-$11.12**，
edge **-0.778c**，merge 上升而 residual YES **0→59 股**。这正是
broad 和 YES 0.30–0.50 的同一失败模式：merge 增加被残腿稀释。

**决策：YES sleeve 继续关闭；low85 at-cap 3c 仍是唯一主候选。**
broad 0.10–0.50、YES 0.30–0.50、yes24 0.10–0.20 三条 merge-heavy
分支现在都有独立 OOS 否决证据。4 个新 payload 审计 **4/4、0 errors**。
证据：`data/research/end_horizon/yes24_oos_2026-10-28/`。

## 545. 当前 paper/live parity 快照（2026-10-28 03:52 CST）

对运行中的 b250_atcap3c 做了一次只读刷新（`paper_pid=73832`，
`cycle=534`）：

- paper `config_version=2`、`queue_mult=2.0`；
- live profile frozen **OK**、paper config **OK**；
- quote plan `row_parity=exact`（8/8）、`kept_parity=exact`（8/8），
  `off_grid=0`、`undersized=0`、`price_snapped=0`；
- forward fill audit `checked=0`（尚无 fills），因此成交级 parity 仍
  **pending**；
- forward gate 仍 `120h gate has not passed`，conclusion_ready=false；
- paper 仍 **0 fills / 0 positions / realized $0**，不能据此评价策略前向
  收益。

快照：`data/research/end_horizon/paper_parity_2026-10-28/paper_live_parity.json`。
这说明当前 live planner 和 paper quote plan 仍然逐行一致，但没有 fills
就不能证明成交、merge 和 P&L 的 live parity；继续等 gate，不重启
PID 73832。

## 546. 第三轮外部检索：做市长期证据、天气效率与 merge 边界（2026-10-28 04:xx CST）

这一轮不是新的策略回测，而是专门找“做市/merge 长期也不稳定”和
“天气模型没有市场信息优势”的反例。结论没有改变主候选，但把
`NO-GO` 的理由补强了：外部最优秀的做市研究也没有在 Polymarket
held-out 上证明正收益；天气市场本身也比公共预报更有效。

### 546.1 新增证据

- **Polymarket 长期交易者研究（SSRN 6443103，2026）**：588M 笔交易、
  $67B 成交量；前 1% 用户拿走 **76.5%** 利润；成功者主要用限价单
  提供流动性，失败者主要用市价单吃流动性；月度表现只有弱持续性，
  作者明确说可能是样本选择而非技能。含义：maker/限价结构是合理
  方向，但利润高度集中、持续性弱，六窗正收益不能证明长期技能。
- **Polymarket 做市 RL（arXiv:2610.26789，2026-10-19）**：在 417 个
  真实市场上训练，明确指出逆向选择、报价后果延迟、L2 数据无法识别
  单笔订单；held-out 评估中没有任何配置取得正的平均组合价值，最好
  的 `D_BL_MARK_CURR` 也只有 **-4.3 ticks**，且每个配置只训练一个
  seed。含义：更复杂的做市模型也没有证明正 OOS，我们的历史正收益
  必须由真实 fills 兑现。
- **预测市场最优做市（arXiv:2607.17991，2026-07）**：把二元结算风险
  写进 HJB；最优报价同时控制 mark-to-market inventory 和到期结算
  风险，相对只最大化瞬时 edge 的 myopic 基准能显著改善下行保护。
  含义：只看单位 edge 或只看 merge 都不够，必须把残腿结算风险纳入
  目标。
- **组合套利（arXiv:2610.23517，2026-10）**：恢复 1.9M 条逻辑关系、
  255K+ 合约；在吃满显示深度并复用资金的理想条件下，已结算组合约
  每周 **3.5%** 无风险回报（扣 spread/fees）；但作者明确指出腿在
  独立订单簿执行，存在“一腿成交、另一腿不成交”的风险。含义：
  pair/merge 不是不存在，而是容量、延迟和执行问题；3.5%/周不是
  散户可复制的收益率。
- **天气市场效率（arXiv:2609.23969，2026-09）**：Kalshi 七个美国
  城市五年数据中，市场隐含预报在 **6/7** 个城市优于最强单一公共
  预报 NBM；首小时结束约改善 **10% RMSE**，且市场对新的公共预报
  更新反应很慢。含义：仅凭“我们的天气模型比公共预报准”不能证明
  edge；必须证明相对市场价、在可成交时点、扣执行成本后仍有 edge。
- **公开实现与设计观点**：`Polymarket/poly-market-maker` 自称
  experimental；`warproxxx/poly-maker` 把 merge 当库存出口而非独立
  alpha；`OrderBookTrade/GhostGuard` 说明 API fill 可能对应链上
  revert。另一个天气 bot 的设计文档
  （`suislanchez/.../issues/32`）提出 pre-hedged pairs、120 秒最大
  方向暴露、20–80% mid、$2K paper 起步，并声称做市奖励
  `$200–500/day`；这是未审计的设计/营销口径，只能当假设。天气 bot
  `linuzri/polymarket-bot` 归档时公开状态约 all-time **+$0.18**、
  weather **+$8.59**，样本很小，但说明“有天气模型 + 真实成交”离
  稳定盈利很远。

### 546.2 对齐我们的结果

- low85 at-cap 3c 在 clean-six 2× 为 **+$1,359.66 / 7.063c /
  merge +$37.74 / maxDD $1,128.10**；OOS b22+b23 为 **+$381.33 /
  8.463c / maxDD $737.97**，4× 为 **+$303.68 / 10.536c / maxDD
  $463.16**。这仍是“单位 edge 较高、容量较小、merge 占比很低”的
  结构，不是目标式 merge 策略。
- broad YES、YES 0.30–0.50、yes24 三条 merge-heavy 分支都在独立
  OOS 上被否决的历史 payload 混用了 book-mode；cycle 重跑前不能
  当作有效 A/B。外部证据仍同向：**merge 比例不是风险
  指标，完成质量才是。**
- 目标长期不是“全靠 merge”：9 窗活动样本近似 pair lock 约
  **+$79.6K**、residual 约 **+$85.6K**、仅 YES 约 **−$137.7K**、
  仅 NO 约 **+$6.0K**、总净额约 **+$33.5K**；长期 6 个月的 8–10 月
  剔除每月 top1% 条件后仍为负。多单分散了单笔风险，但没有消除
  相关事件、裸腿和尾部集中风险。这是活动样本近似，不是完整钱包
  权益曲线。

### 546.3 决策

外部观点没有给出“merge 为主一定更安全”的支持；也没有证明
“edge 为主一定更差”。可复现的共识是：做市/限价提供流动性是
Polymarket 上可行的收益来源，但利润高度集中、持续性弱；pair/merge
能锁住已完成配对的方向风险，却会留下未配对库存、执行不同步、链上
失败和容量风险；天气市场本身信息效率较高，公共预报优势不等于市场
edge。因此晋级标准不变：total、单位 edge、完成率、residual 库存、
最差事件损失同时改善，且通过独立 OOS/前向 fills；单看 merge P&L 或
maxDD 不够。

**主候选仍是 low85 at-cap 3c（b250_atcap3c）**；不新增 merge-heavy
臂，不继续扫 at-cap 2c/4c/5c、broad YES、YES 0.30–0.50、yes24。
继续等 72h/120h paper gate，不重启 PID 73832；实盘前补 SDK
`OpenOrder.condition_id` 核实、钱包级 share conservation、计划外
裸腿归因和实际钱包 merge dry-run。当前仍 **NO-GO，不上真钱、
不上杠杆**。

## 547. 目标式 pair engine 六窗诊断：pair lock 为正，但残腿吃掉利润，否决（2026-10-28 04:xx CST）

目标地址长期有大量 pair lock，因此单独测试一个“目标式双边小单
pair engine”，而不是继续给 low85 carry 臂加补腿。它是诊断实验，没有
注册 paper/live profile，也没有改动运行中的 PID 73832。

### 547.1 配置与数据口径

- 冻结 tape：`data/research/_frozen/tape_20261025T1850Z/`
- 冻结结算：`data/research/_frozen/resolution_20261026T2042Z/`
- clean-six：b15/b16/b18/b19/b20/b21；OOS：b22/b23。
- 每个窗口统一：`--sweep-dedup --queue --queue-mult 2 --sticky
  --cycle 30 --book-age 300`。
- 目标式参数：size **20**、24–48h、双边被动报价、pair cap **0.98**、
  首腿/补腿 edge **2c**、`--allow-single-leg`、`--pair-at-cap`、
  被动 YES hedge、`max_quotes=300`、`max_event=500`、exposure
  `$7,500`、YES mid floor **0.10**、不使用天气模型 gate。
- 0.10 YES floor 和 0.98 pair cap 有数据依据：目标长期 YES 0.05–0.10
  的 residual 为负，pair cost >1 的子集 pair lock 也为负。

### 547.2 六窗结果

| window | fills | buy$ | shares | total$ | edge | merge$ | settle$ | merge/buy | resid sh | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| b15 | 420 | 1,862.56 | 3,460.66 | **+193.91** | 5.603c | +20.75 | +173.16 | 13.0% | 2,563 | 100.0% |
| b16 | 420 | 1,819.51 | 3,475.30 | +13.12 | 0.377c | +20.99 | -7.87 | 14.9% | 2,441 | 100.0% |
| b18 | 444 | 1,973.75 | 3,423.36 | +9.21 | 0.269c | +23.35 | -14.14 | 15.5% | 2,361 | 100.0% |
| b19 | 377 | 1,943.84 | 3,425.22 | -34.21 | -0.999c | +19.33 | -53.54 | 12.4% | 2,577 | 100.0% |
| b20 | 468 | 2,391.79 | 4,215.77 | -72.00 | -1.708c | +29.93 | -101.93 | 13.8% | 3,052 | 100.0% |
| b21 | 339 | 1,611.09 | 2,821.45 | -78.09 | -2.768c | +14.47 | -92.56 | 10.2% | 2,245 | 100.0% |
| b22 | 324 | 1,435.24 | 2,743.84 | +84.32 | 3.073c | +18.30 | +66.02 | 14.6% | 1,940 | 100.0% |
| b23 | 385 | 1,750.58 | 3,010.07 | +66.88 | 2.222c | +16.10 | +50.78 | 12.9% | 2,235 | 75.5% |

clean-six 合计 **+$31.94 / $11,602.55 buys / 20,821.76 shares =
0.153c/share**，只有 **3/6** 正。拆开是 pair lock **+$128.83**、residual
结算 **−$96.88**；merge/buy 只有 **13.4%**，残腿仍有 **15,239 股**。
pair lock 本身约 **4.62c/merged share**，不差；问题是完成配对太少，
锁利覆盖不了残腿。

b22+b23 合计 **+$151.20 / 2.628c**，但 b23 结算覆盖只有 **75.48%**，
不能当作完整 OOS；b22 单窗为 **+$84.32 / 3.073c**。

### 547.3 对照

| b15 变体 | total$ | edge | merge/buy | 说明 |
|---|---:|---:|---:|---|
| 基准 size20 / pc0.98 / YES floor0.10 | **+193.91** | 5.603c | 13.0% | 基准 |
| YES floor 0.05 | +185.43 | 5.503c | 10.9% | 便宜 YES 更差 |
| pc0.99 + 补腿1c | +185.42 | 5.054c | 17.0% | merge 更多但 total 更低 |
| max_quotes 1000, size20 | +193.91 | 5.603c | 13.0% | 300 不是约束 |
| min_vol24 25 | +193.91 | 5.603c | 13.0% | 无影响 |
| size5, max_quotes1000 | +61.99 | 5.329c | 18.8% | 单位 edge 尚可，绝对额太小 |

900s `book_age` 的早期诊断不作为证据；当前 paper/live 和已审计 clean-six
使用 300s，`raw/` 里的 900s 数据只用于说明口径修正，`raw_ba300/` 才是
权威结果。

### 547.4 审计

`scripts/audit_replay.py` 独立重建 fills、buys、merges、settlement、
marks、quote-book 行、tick 和 event cap：**audited=8 failed=0**。
审计文件：`data/research/end_horizon/target_pair_engine_2026-10-28/audit.json`。
`pair_shadow_replay.py` 现在把有效 `config` 写进 fill-log payload，审计
才能按同一 cycle/book-age/cap 口径复核。定向测试 **128 passed**，全量
回归 **643 passed**，`compileall` 和 `git diff --check` 通过。

### 547.5 决策

**否决目标式 pair engine。** 它确实有正 pair lock，但完成率不足，
residual 结算把大部分锁利吃回去；绝对额和单位 edge 都远低于
low85 at-cap 3c（clean-six **+$1,359.66 / 7.063c**，cycle OOS b22+b23
**+$381.33 / 8.463c**）。该 engine 的 payload 使用旧 book-mode，
不能作为与当前 cycle 基线的干净 A/B，只保留独立诊断价值。不注册
paper/live，不新增门禁，不继续调这个
engine。主候选仍是 **low85 at-cap 3c**；当前仍 **NO-GO，不上真钱、
不上杠杆**。

## 548. 钱包级 share conservation：工具已就绪，目标 9 窗仍不能当完整账本（2026-10-28 04:xx CST）

新增 `scripts/audit_share_conservation.py`：从 activity JSONL 独立重建
每个条件的 YES/NO 股数，检查 `TRADE BUY/SELL`、`SPLIT`、`MERGE`、
`REDEEM` 和 `CONVERSION`，并可与 `--opening` / `--positions` 对账。
负股数、MERGE/REDEEM 超卖、缺 leg/缺 condition、未解码 CONVERSION
都会显式失败；不会用总额减重放的 plug 掩盖缺失成交。

### 548.1 目标 9 窗审计

对 2026-10-14..22 的九个 24h activity 窗口运行：

- **89,493** 行（去重后），**3,015** 个条件；
- **511** 个条件含 CONVERSION；**0** 条 SELL；
- **16,994** 次负股数事件；另有 **1,202** 个 leg 的 MERGE 超过
  窗口内买入股数。

这不是“目标钱包真的负股数”，而是**窗口本身不是完整账本**：
窗口开始时已有库存、CONVERSION 未按 indexSet 解码，且没有 opening
positions。脚本在 `--allow-unresolved` 下仍报告 violations，说明
`target_activity_econ` 的 pair lock/residual 只能是活动流水近似，不能
当成完整钱包权益曲线。该限制与既有 `target_pair_selection_9w` 的
“book_cov 约 50%、不是完整钱包”一致。

完整钱包审计需要：完整 activity 历史 + 窗口 opening positions +
当前 positions，并解码 CONVERSION；工具已支持这些入口，但当前没有
用户实际钱包的完整数据。目标 9 窗结果保存在
`data/research/end_horizon/share_conservation_target_9w_2026-10-28.json`。

### 548.2 实盘 SDK 字段核实

真实 `polymarket.OpenOrder` 模型把 API 的 `market` 字段 alias 到
`condition_id`；已加入离线回归测试，`live._g(order, 'condition_id',
'conditionId')` 返回正确值。因此 merge 前撤单不会因为真实 SDK 缺字段
而永久 fail-closed。该测试不联网、不需要私钥。

### 548.3 验证与决策

- share conservation 单元测试 **9 passed**；
- live logic 定向回归通过；
- 全量回归 **653 passed**；当前策略参数、paper PID 73832 均未改动。

**决策不变：** 主候选仍是 low85 at-cap 3c；当前仍 **NO-GO，不上
真钱、不上杠杆**。下一步是在实际钱包提供完整流水后跑
`audit_share_conservation.py --opening ... --positions ...`，而不是用
目标 9 窗近似值替代。

## 549. 第四轮外部证据：天气实盘负结果与“多单=低风险”的反驳（2026-10-28）

这一轮只补外部实战，不新增策略臂。完整材料见
`data/research/end_horizon/external_views_2026-10-28.md` 第 11 节。

### 549.1 新增的天气实盘复盘

- `jattree/weather-edge`：公开 Polymarket 日最高温 bot，修完数据/
  站点/结算源后仍退役。实盘 **$210 → $51.61（−75.4%）**；697 个
  事件、收盘前 36h：模型 log-loss **1.59**、Jev **1.95**、市场
  **1.31**；最优混合是 **100% 市场、0% 模型**；按市场价 + 1¢ 半
  价差 + taker fee 模拟 1,905 笔，单笔 **−13.9% ± 5.3%**。它直接
  说明：**公共天气模型更准 ≠ 市场 edge**，结算源和成交成本必须先
  对齐。
- `Shin00b1/london-weather-bot`：伦敦日高/低温完整复盘。唯一存活
  的是“最低温 dawn-lock”（06:00 UTC 前已由 METAR 决定，市场还没
  重定价）；日最高温镜像策略 115 天 point-in-time 扫描后关闭；
  **$50–100/天规模做市被 adverse selection 吃掉**，作者明确写
  “at our scale, we are takers”；资本充足的 maker 约
  **$0.29/天/市场**，但需要规模和基础设施；唯一边缘也在衰减
  （4 月 7 笔、8 月 1 笔、9 月 1 笔）。
- Kacho 的天气做市试验：公开钱包 `@w34th3r` 两周 **−$280**、单日
  **−$80**；taker 利润被 fees 吃掉，maker 也没做出正利润。这是
  有真实成交的公开反例，不是统计证明。
- 5 分钟加密市场的大样本研究：1.7M 根 K 线、4,600 个已结算窗口；
  leaderboard 大钱包主要赚 spread + rebates + split/merge + scale，
  不是预测；merge 窗口被 bot 在毫秒级抢走，orphan 是结构性成本。
  作者在推广自己的终端，文章有营销/AI 成分，只当机制观察。
- `r/PolymarketTrading` 的 bot 拆解：纯 YES+NO 同时套利只对一半
  时间成立；成功 bot 更像“先积累一侧，再在合适价格补另一侧”；
  merge 只在两腿都在时能回收资本，单腿时帮不上忙；小资金最难的是
  补腿成交和逆向选择。

### 549.2 为什么“多单相乘”不能证明低风险

未配对腿的期望 P&L 是 `q - p`，方差是 `p(1-p)`。`N` 笔独立腿的
期望是 `N × (q-p)`，**线性相加**；`q^N` 只描述“全部归零”的概率，
不描述组合整体亏损的概率。若每笔期望为负，多单只会把一次大亏
变成很多次小亏；若每笔期望为正，多单降低相对方差，但不消除相关
尾部。天气残腿不独立：同城同日相邻温度桶互斥，不同城市受同一轮
天气系统影响，模型误差跨城市相关。

目标自己的数据也不是“纯 merge”：

- 23,465 个双边条件：总 P&L **+$165.2K**，pair lock **+$79.6K**、
  residual **+$85.6K**；仅 YES **−$137.7K**、仅 NO **+$6.0K**，
  总净额 **+$33.5K**；
- clean-six pair lock 六个窗口全正，但 total 只有 **4/6** 正；
- 8–10 月剔除每月 top1% 后整体约 **−$5.7K / −$10.2K / −$10.8K**；
- 9 窗活动样本 merge 比例约 **15.8%–25.9%**，有 merge 的窗口
  pair lock 全正，但 total 仍有多个负窗。

所以目标赚的是“高完成率配对 + 残腿选桶/尾部 − 裸腿成本”，不是
“单腿默认归零所以可以忽略”。长期净额只有毛买入额约 **1.47%**
（0.55¢/股），且对 top1% 条件敏感。

### 549.3 对齐我们的 merge 剂量实验

- 目标式 pair engine：clean-six **+$31.94 / 0.153c**，仅 **3/6**
  正；pair lock **+$128.83**、residual **−$96.88**、merge/buy
  **13.4%**；
- b15 把 pair cap 放宽到 0.99、补腿放到 1c：merge/buy
  **13.0% → 17.0%**，total **$193.91 → $185.42**；
- broad YES / YES 0.30–0.50 / yes24 三条 merge-heavy 分支都被独立
  OOS 否决：merge 上升、maxDD 有时下降，但 total、单位 edge 或
  residual 库存变差。

**结论：merge 比例不是风险指标；完成率、residual 选腿、单位 edge
和最差事件损失必须同时改善。** 主候选仍是 low85 at-cap 3c
（clean-six **+$1,359.66 / 7.063c**，merge **+$37.74 / 2.78%**；
OOS **+$381.33 / 8.463c**；4× **+$303.68 / 10.536c**）。不新增
merge-heavy 臂，不为了 merge 比例强行降 edge；继续等 72h/120h
paper gate，当前仍 **NO-GO，不上真钱、不上杠杆**。

### 549.4 门禁状态拆分

`data/CONCLUSION_READY.json` 现在同时保存：

- `ready`：legacy symmetric-vs-value-gate A/B，当前 false
  （10-17/18/21 的 Δbatch 为负）；
- `symmetric_ready`：B 的 symmetric-only 实盘范围，当前 true
  （13/13 批完成、12 批 criterion-1、12 批 6/6；A/B 方向不再阻塞）。

`live_combined` 只读取 `symmetric_ready`；B 仍因 120h 前向 gate
未过而拒绝真实资金。该拆分只修正“把 legacy A/B 当成 B 上线门禁”的
范围错误，没有放宽 coverage、6/6、ledger、fill 或前向 gate。

## 550. B 前向首个成交：北京 10-29 20C NO，审计 0 违规（2026-10-28 05:17 CST）

PID 73832（`b250_atcap3c`）在启动后 **5.9h** 出现首个前向成交：

| 字段 | 值 |
|---|---|
| condition | `0xb728b676...e4484` |
| market | highest-temperature-in-beijing-on-october-29-2026-20c |
| leg / side | NO / BUY |
| price | **0.81** |
| size | **5.16 股** |
| cost | **$4.1796** |
| cause | `mint` |
| quote | bid 0.81，bid size 8.69，p_yes 0.0215 |
| sleeve | low |
| fill ts | 2026-10-27T21:17:18Z / 2026-10-28 05:17:18 CST |

`audit_fills.py` 对该笔的结论是 **checked 1 fills: 0 violations,
0 unverifiable**；`merged sets: 0`、`fill-size violations: 0`。
当前 state 为 `cash -$4.1796 / 5.16 股 NO / realized $0`，不是幽灵成交，
但也远未达到前向 gate（200 fills / $2K buy / 4.0c edge）。

时间线不变：官方首报价 **2026-10-27T15:26:42Z**；72h gate
**2026-10-30T15:26:42Z**，120h gate **2026-11-01T15:26:42Z**。
不重启 PID 73832，不因一笔成交调参。当前仍 **NO-GO，不上真钱、
不上杠杆**。

## 551. final_audit 范围修正与当前 paper 快照（2026-10-28 05:5x CST）

### 551.1 发现的问题

`scripts/final_audit.py` 的 `B_STATE_DIR` / `LIVE_PROFILE` 仍指向旧的
`s150` profile，而实际主候选和 live gate 是 `b250_atcap3c`。这会造成
一个很危险的假通过：`final_audit --symmetric-only` 报告“B fill replay
checked 124 fills”，但那 124 笔属于旧 s150 账本；当前 atcap 账本只有
3 笔成交，根本没有被成交级审计覆盖。

### 551.2 修正

- `final_audit.py` 现在从 `live_combined.PAPER_STATES` 派生
  `B_STATE_DIR`，并把 `LIVE_PROFILE` 固定为 `b250_atcap3c`；
- 新增回归断言：`B_STATE_DIR == PAPER_STATES[LIVE_PROFILE]`，且路径必须
  含 `s250_atcap3c`；
- 同一来源也接入了 `verdict_preflight` 的 ledger 检查；preflight 现在
  同时审计 `data/shadow`、`data/shadow_vg` 和 atcap paper，而不是只查
  旧 s150；
- 没有放宽任何门禁：coverage、6/6、ledger、fill、arm、paper config、
  forward gate 全部保持原样；全量回归 **656 passed**，`compileall` 和
  `git diff --check` 通过。

修正后 `final_audit.py --symmetric-only` 的结果：

| 检查 | 结果 |
|---|---|
| batches / coverage / acceptance | 13 批、100%、12 批现代 6/6 |
| criterion 1 / batch deltas / verdict | PASS（symmetric-only） |
| prereg hashes / ledger / fills | PASS |
| B fill replay | **checked 6 fills; 0 violations** |
| arms | 51/51 OK |
| live frozen profile / paper config / conclusion ready | PASS |
| live forward gates | **FAIL：120h gate has not passed** |
| supervision | all alive |

也就是说，修正后只剩一个预期失败：120h 前向 gate 尚未到期。旧 s150 的
124 笔成交不能再被当作 atcap 的成交级 parity 证据。

### 551.3 当前 atcap paper 快照（08:05 CST）

- PID **73832**，state
  `data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095`；
- cycle **1041**，fills **6**，positions **4**；
- cash **-$232.6596**，realized **$0**，eq_mkt **-$14.18**；
- inventory **288.16 股 NO**：
  - Beijing 10-29 20C：NO 5.16 @0.81，cost **$4.1796**；
  - Dallas 10-29 82-83F：NO 250 @0.80，cost **$200.00**
    （229.6514 + 20.3486，两笔同 print）；
  - Busan 10-29 14C：NO 28 @0.85，cost **$23.80**；
  - Chongqing 10-28 15C：NO 5 @0.936，cost **$4.68**；
- `audit_fills.py`：**6 fills / 0 violations / 3 unverifiable /
  0 stale-condition**（3 笔 interval 已剪枝，print_ok=True）；
  merged sets 0、pair-cap 0、fill-size 0；
- 只读 parity：rows **98/98**、kept **98/98** exact，budget
  **$7,272.02**，event cap OK，config_version 2 / queue_mult 2.0。

快照文件：`data/research/end_horizon/paper_live_parity_atcap_2026-10-28.json`。
审计输出：`data/research/end_horizon/final_audit_2026-10-28_atcap.txt`、
`data/research/end_horizon/verdict_preflight_2026-10-28.txt`。

72h gate **2026-10-30T15:26:42Z**（约 2 天 17 小时 36 分后），120h gate
**2026-11-01T15:26:42Z**（约 4 天 17 小时 36 分后），30d gate
**2026-11-26T15:26:42Z**。不重启 PID 73832，不因当前 3 笔成交调参；
仍 **NO-GO，不上真钱、不上杠杆**。

## 552. 补腿最短持有时间 3h/6h：完整实验后否决（2026-10-28 05:xx CST）

### 552.1 问题与口径

目标地址的 `target_pair_selection_8w` 把 paired conditions 按“首腿成交到
补腿成交”的间隔分桶，`6-12h` 桶总 P&L **+$583.46**、pair lock
**+$472.18**。这看起来像“晚一点补腿更好”。`by_delay` 的定义已在
`target_pair_selection.py:241` 核对：`delay_h = (second.ts - first.ts) /
3600`，即首腿到补腿，不是“进入市场到首次成交”。

因此做单变量实验：只改
`low.pair_complete_min_hold_hours` 为 3h 或 6h，其他 `b250_atcap3c`
参数完全冻结；使用同一冻结 tape、resolution sidecar、2×/4× FIFO、
`--gate --settle-during --paper-arrival-filter --sweep-dedup`。

### 552.2 结果

clean-six，2× FIFO：

| variant | total | edge | merged | merge/buy | merge P&L | maxDD | resid NO |
|---|---:|---:|---:|---:|---:|---:|---:|
| 无延迟（baseline） | +$1,359.66 | 7.063c | 926.60 | 4.81% | +$37.74 | $1,128.10 | 17,310.51 |
| hold 3h | +$1,315.13 | 6.949c | 865.51 | 4.57% | +$35.04 | $1,113.71 | 17,124.14 |
| hold 6h | +$1,223.15 | 6.752c | 690.67 | 3.81% | +$25.62 | $1,066.49 | 16,645.64 |

3h 的 clean-six 增量 **-$44.53**，只有 **1/6** 窗为正，配对 95% t-CI
**[-$21.40, +$6.56]**；6h 为 **-$136.51**。OOS b22+b23：

| variant | total | edge | merge P&L | maxDD |
|---|---:|---:|---:|---:|
| 无延迟 | +$381.33 | 8.463c | +$6.67 | $737.97 |
| hold 3h | +$338.20 | 8.024c | +$7.17 | $749.44 |
| hold 6h | +$338.96 | 8.070c | +$5.60 | $749.44 |

两个延迟变体 OOS 都约 **-$42～-43**。4× FIFO 下，3h 的 clean-six 为
**+$1,003.99**（baseline **+$1,052.34**），OOS 为 **+$251.49**
（baseline **+$303.68**）；绝对额和容量都变差，单位 edge 也下降。

口径说明：旧 3h/6h payload 使用脚本默认的 live `pyes_ledger` +
`--mid-hist-mode book`，与归档 at-cap baseline 的冻结 pyes + cycle
不一致，已隔离到 `invalid_default_pyes_book/`。上表是 corrected
`corrected/` 结果；`fraction=1.0` 控制精确复现归档 b15（98 fills、
$363.1844）。

### 552.3 审计与决策

- 新 payload：hold3 2× 8 个、hold6 2× 8 个、hold3 4× 8 个；
- `audit_replay.py`：**24/24 OK、0 errors**；
- 结论：目标的高延迟盈利不是“等 6 小时”这个动作带来的，而是其完成
  质量、选腿、queue 和库存控制的结果；机械延迟只会减少 merge 和
  容量，不能稳定提高 total。
- **不新增 hold-delay 臂；`b250_atcap3c` 保持
  `pair_complete_min_hold_hours = null`（无延迟）。**

完整材料：`data/research/end_horizon/completion_delay_2026-10-28/`。

## 553. 第五轮外部检索：市场效率、44 天天气做市实盘与执行风险（2026-10-28）

完整来源与限制见
`data/research/end_horizon/external_views_2026-10-28.md` 第 12 节。

### 553.1 独立天气模型/市场对比

`Bensidebotham/weather-vs-market` 是预注册、只读的 OOS 研究（2025-07 至
2026-09）。Polymarket 每个 lead 有 **1,283–1,306** 个 city-day：

| lead | model Brier | market Brier | model − market [95% CI] |
|---|---:|---:|---:|
| D-1 12:00 | 0.778 | 0.649 | +0.129 [+0.114, +0.143] |
| D 08:00 | 0.743 | 0.563 | +0.180 [+0.162, +0.199] |

模型加入市场概率后没有增量信息；Polymarket 的 blend 反而比市场差
**+0.011 / +0.010 Brier**。这支持“公共天气模型通常没有市场没有的
信息”，但不能外推成“任何天气策略都无效”。

### 553.2 44 天天气做市实盘

`Tanuj-07/polymarket-market-making` 公开了 2026-09-05 至 10-18 的天气
做市结果，使用 Kalshi 中价、98% maker：

- 平均占用资本 **$33.80**，总回报 **+203.1% / +$68.64**；
- 拆分：交易 **+$4.75**、maker rebate **+$52.53**、liquidity reward
  **+$11.36**；
- 交易为正的天数 **23/44（52.3%）**；最后 7 天 **−1.0%/天**；
- 最差回撤 **−$10.62 / −20.7%**；作者说亏损主要来自被更快知道信息
  的交易者 pick off；
- 2026-09-23 奖励池从 **$750/天降到 $185/天**，2026-10-19 小额 maker
  rebate 结束，作者停止 bot。

这条证据说明：**真实天气做市的 spread 交易本身可能非常薄，补贴可能
占大头。** 我们的回测没有把 rebate/reward 算入，这是保守的；实盘也
不能依赖补贴。限制是只有 44 天、$60 上限、没有代码/逐笔订单。

### 553.3 其他证据

- `jampongsathorn/wxedge`：声称 50 城市、85 天、4,142 market-day 的
  intraday 规则（15:00–17:00 local、ask 0.02–0.25、p≥0.90）；但作者
  自己标注回测用 last-trade 而非实时 ask、未扣 fee/spread、只有一个
  季节、forward test 未完成；train 80.2% → test 43.5% 的城市选择
  过拟合也被作者自己记录。只能当假设来源。
- `martinjmz97/prediction-markets-research`：182 个 round-trip，realized
  **−$172.55**、win rate **29.1%**，负 PnL 的 **90.5%** 来自
  `forced_flatten`；加宽 spread 没有建立正 edge。不是天气，但精确
  展示“补腿不平 → 被迫平仓 → 亏损集中”。
- HN 双面套利复盘把第一风险定义为 execution imbalance：一边成交、
  另一边不成交，时间到后变成全额方向风险；建议未配对库存上限、时间
  强制补腿、渐进对冲和临近结算紧急平仓。
- 2026-10-28 追加检索：公开报道称巴黎机场温度传感器疑似被人为加热，
  影响 Polymarket 天气合约，法国方面有调查。这是指控/调查中的事件，
  不是判决；但它把“结算源/物理站点可操纵”加入天气市场的风险清单。
  另一个开源天气做市实现 `janneschoen/market-making-pm` 用 FOK 市价
  单强制拉平残腿、README 明确说 merge 尚未实现，也没有公开 PnL；
  支持“残腿退出成本”比 merge 比例更重要的判断。

### 553.4 结论

外部证据没有支持“merge 多一定更安全”，也没有支持“edge 多一定更差”。
更准确的表述是：

1. 公共天气模型通常没有市场增量信息，必须证明可成交时点的相对价格；
2. 做市 spread 很薄，rebate/reward 可能主导小资金实盘；不能把补贴
   当作策略 alpha；
3. merge 是库存出口，不是独立 alpha；目标是“pair lock + residual
   选腿 − 裸腿成本”，不是“纯 merge”；
4. 补腿延迟不是可复制的定时器；我们的 3h/6h 实验已被 clean-six +
   OOS + 4× 否决。

**决策不变：主候选仍是 low85 at-cap 3c（`b250_atcap3c`）；不新增
merge-heavy 臂、不加补腿延迟、不上真钱、不上杠杆。** 继续等 72h/120h
paper gate，实盘前补钱包级 merge dry-run、share conservation、计划外
裸腿归因和 ghost-fill 验证。

### 553.5 cycle 口径重跑后的最终读数

旧 `atcap 2c/4c`、`yes24`、`YES 0.30–0.50` 对照混用了 book-mode；
现已全部用冻结 pyes + cycle 重跑，中央独立审计 **32/32、0 errors**
（`data/research/end_horizon/cycle_audit_2026-10-28.json`）：

| 实验 | cycle 结果 | 相对 baseline | 决策 |
|---|---:|---:|---|
| atcap 4c clean-six 2× | +$1,379.25 | +$19.59，CI 跨零 | 不晋级 |
| atcap 4c OOS 2× / 4× | +$378.40 / +$291.32 | -$2.93 / -$12.36 | 不晋级 |
| atcap 2c OOS 2× | +$369.54 | -$11.80 | 不晋级 |
| yes24 OOS 2× / 4× | +$382.89 / +$292.56 | +$1.56 / -$11.12 | 不晋级 |
| YES 0.30–0.50 clean-six 2× / 4× | +$1,301.26 / +$1,014.43 | -$58.40 / -$37.91 | 不晋级 |
| YES 0.30–0.50 OOS 2× / 4× | +$333.48 / +$288.88 | -$47.85 / -$14.80 | 不晋级 |
| hold 3h / 6h clean-six | +$1,315.13 / +$1,223.15 | -$44.53 / -$136.51 | 否决 |
| cap fraction 0.25 2× | +$1,389.20 | +$29.54，CI 跨零 | 弱信号，不晋级 |

结论：**merge 比例不是风险指标**；提高 merge、降低 maxDD 不能替代
total、单位 edge、residual 和最差事件损失。主候选仍是
**low85 at-cap 3c（`b250_atcap3c`）**；不设 fraction、不加 delay；
当前 **NO-GO，不上真钱、不上杠杆**。完整输入清单见
`data/research/end_horizon/input_mode_audit_2026-10-28.md`。

## 554. 补腿 cap-fraction：0.25/0.50/0.75 只有弱信号，不晋级（2026-10-28）

### 554.1 问题与实现

目标地址多数配对在 bid 附近完成，而我们的 at-cap 规则把补腿抬到
“仍锁定 3c 的最高 post-only 价”。单变量实验只改
`low.pair_complete_cap_fraction`：

- `0.0` = 普通 touch quote；
- `1.0` = 原 at-cap；
- `0.25/0.50/0.75` = 从普通 quote 向硬 cap 线性插值，再 floor 到
  tick，并重新检查锁定 edge。

实现位于 `scripts/quote_engine.py::completion_price()` 和
`scripts/combined_historical_replay.py --low-pair-cap-fraction`。该参数
只降低补腿 bid，不提高普通报价，也未进入 live/paper profile。

### 554.2 结果

2× FIFO（冻结 pyes + cycle，clean-six / OOS b22+b23 / all-eight）：

| fraction | clean-six | delta | OOS | delta | all-eight | delta |
|---:|---:|---:|---:|---:|---:|---:|
| 1.00 | +$1,359.66 | 0 | +$381.33 | 0 | +$1,740.99 | 0 |
| 0.75 | +$1,382.34 | +$22.68 | +$383.70 | +$2.37 | +$1,766.04 | +$25.05 |
| 0.50 | +$1,382.53 | +$22.86 | +$383.70 | +$2.37 | +$1,766.22 | +$25.23 |
| 0.25 | +$1,389.20 | +$29.54 | +$384.30 | +$2.97 | +$1,773.49 | +$32.50 |

0.25 的 clean-six 逐窗增量 `[+13.12, +6.87, +0.55, 0, +9.00, 0]`，
4/6 正，95% t-CI **[-$0.92, +$10.77]**，跨零；OOS 只多 **+$2.97**。
merge 从 926.60 降到 677.52，merge/buy 从 4.81% 降到 3.57%，edge 从
7.063c 升到 7.316c，说明“全顶 cap”可能略有过付，但证据很弱。

4× FIFO：

| fraction | clean-six | delta | OOS | delta | all-eight | delta |
|---:|---:|---:|---:|---:|---:|---:|
| 1.00 | +$1,052.34 | 0 | +$303.68 | 0 | +$1,356.02 | 0 |
| 0.50 | +$1,070.53 | +$18.19 | +$295.81 | -$7.87 | +$1,366.34 | +$10.32 |
| 0.25 | +$1,059.35 | +$7.01 | +$295.81 | -$7.87 | +$1,355.16 | -$0.86 |

0.50 在 clean-six 的增量集中在 b15/b20，OOS 为负；0.25 的 all-eight
也转负。该信号不耐悲观队列和独立 OOS，不能据此改主候选。

### 554.3 审计与决策

- 2× fraction payload：**24/24 OK、0 errors**；
- 4× fraction payload：**16/16 OK、0 errors**；
- cycle OOS baseline：**4/4 OK**；
- `fraction=1.0` 控制精确复现归档 b15（98 fills、$363.1844）。

**决策：`b250_atcap3c` 保持 at-cap 1.0，不设置 fraction。**
0.25/0.50 只保留为研究假设，未来需新的前向窗口或更大的独立 OOS。
证据：`data/research/end_horizon/cap_fraction_2026-10-28/`。

## 555. low85 b22/b23 补充结算控制：完全不变，low90 仍不晋级（2026-10-28 10:xx CST）

low90 的 b23 修正曾把 4 个冻结缓存漏掉的 NO winner 补回。为了做真正
同口径的 low85/low90 对照，本轮用同一个
`supplement_resolution_20261028` settled cache 和 resolution sidecar 重跑
low85 的 b22/b23，2×/4× 各一份。

### 555.1 结果

| window | queue | total | buy shares | edge | merge | fills | coverage | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| b22 | 2× | +$139.7369 | 1,987.531 | 7.031c | +$0.1197 | 61 | 1.000 | $340.73 |
| b23 | 2× | +$241.5947 | 2,518.101 | 9.594c | +$6.5459 | 126 | 1.000 | $737.97 |
| **OOS** | **2×** | **+$381.3316** | **4,505.632** | **8.463c** | **+$6.6656** | — | **1.000** | **$737.97** |
| b22 | 4× | +$159.1537 | 1,374.201 | 11.582c | $0 | 35 | 1.000 | $245.24 |
| b23 | 4× | +$144.5271 | 1,507.994 | 9.584c | +$3.5575 | 69 | 1.000 | $463.16 |
| **OOS** | **4×** | **+$303.6808** | **2,882.195** | **10.536c** | **+$3.5575** | — | **1.000** | **$463.16** |

四份 payload 的 fills 与旧 cycle baseline **完全一致**（逐 fill JSON
哈希相同）；b22/b23 对 4 个补充 condition 的命中数都是 **0**。这说明
补充修正只改变 low90 的结果，low85 的基线没有被改写。

### 555.2 审计与决策

`audit_replay.py` 对四份 payload 全部通过：**audited=4、failed=0**；
settlement coverage 全部为 1.0。low90 仍为 **+$448.43 / 7.121c /
maxDD $1,096.94**（2×）和 **+$396.36 / 8.974c / maxDD $800.10**（4×），
绝对额更高但单位 edge 更低、最差回撤更差，因此不晋级。

**决策不变：** 继续 `low85 at-cap 3c（b250_atcap3c）`，不上真钱、
不上杠杆、不改 paper/live 参数。证据：
`data/research/end_horizon/low85_supplement_20261028/`。

## 556. q 价格带收紧否决：0.85–0.90 不是免费增量（2026-10-28 10:xx CST）

目标 9 窗活动样本里 NO 0.85–0.90 是正带，因此测试是否应把 q sleeve
从 0.80–0.95 收紧到 0.85–0.90，或只去掉 0.80–0.85。low85 at-cap 3c
完全不变，只改 q 价格带和 q size。

| b22+b23 OOS, 2× | total | edge | fills |
|---|---:|---:|---:|
| baseline q 0.80–0.95, 200 | **+$381.3316** | **8.463c** | 187 |
| q 0.85–0.90, 100 | +$233.2059 | 8.016c | 73 |
| q 0.85–0.95, 200 | +$243.6791 | 6.353c | 178 |

q 0.85–0.90 在 b22 的 50/100/200 三个尺寸结果完全相同，b22 只有
24 笔成交；q 0.85–0.95 的 100/200 也完全相同。瓶颈是机会和盘口，
不是请求股数。收紧价格带减少了成交容量，没有把目标的最强带单独变成
增量；0.80–0.85 在 b23 OOS 仍然贡献正收益。

7 个新 payload 全部通过独立审计：**7/7、0 errors**。决策：**否决所有
narrow-q 变体，q 保持 0.80–0.95，不新增 0.85–0.90 sleeve。**
证据：`data/research/end_horizon/narrow_q_band_2026-10-28/`。

## 557. 小资金缩放：$1K 只作烟测，at-cap 最小建议 $5K（2026-10-28 10:xx CST）

用同一冻结 tape、cycle mid-history 和补充结算缓存，比较 `$1K` 与
`$5K`：

| profile / scope | total | edge | fills | worst last-mid maxDD |
|---|---:|---:|---:|---:|
| `$1K` at-cap q25/low20, clean-six 2× | +$385.04 | 6.378c | 552 | $68.96 (6.9%) |
| `$1K` at-cap q25/low20, OOS 2× | +$77.01 | 5.567c | 154 | $33.59 (3.4%) |
| `$1K` at-cap q25/low20, OOS 4× | +$53.36 | 6.346c | 84 | $50.20 (5.0%) |
| `$5K` at-cap q200/low250, OOS 2× | **+$380.50** | **8.692c** | 169 | $130.49 (2.6%) |
| `$5K` at-cap q200/low250, OOS 4× | **+$300.83** | **10.574c** | 97 | $117.87 (2.4%) |
| `$7.5K` baseline OOS 2× / 4× | +$381.33 / +$303.68 | 8.463c / 10.536c | 187 / 97 | $129.75 / $111.02 |

`$1K` 的 b23 4× 为 **−$1.41**，OOS edge 只有 5.57c/6.35c；`$5K` 与
`$7.5K` 的 OOS total/edge 基本重合。另测的 `$1K q75/low50` 大单剂量
clean-six 只有 4.413c/5.104c，OOS 8.509c/7.287c，不能替代 q25/low20；
event cap `$67/$100/$150` 也不是越宽越好（cap150 OOS 5.555c）。

当前独立 `$1K` paper 臂 `shadow_combined_q25_low_s20_c67_lowfirst_8095`
仍存活（PID 2358），但它是非 at-cap profile，不能用来证明 at-cap `$1K`
可实盘。小资金 payload 审计 **28/28、0 errors**，归档的 `$1K at-cap`
clean-six 另审计 **6/6、0 errors**。

**决策：** at-cap 策略的最小正式测试资金为 **$5K**；`$1K` 只用于
技术/成交/parity 烟测。主候选、paper PID 73832 和所有参数不变；
120h/30d gate 未过，仍 **NO-GO、不上真钱、不上杠杆**。
证据：`data/research/end_horizon/small_capital_2026-10-28/`。

## 558. 当前 paper/live parity 与完整 audit（2026-10-28 10:15 CST）

对运行中的 `b250_atcap3c` 做只读刷新（PID 73832，cycle 1299）：

- **35 fills / 14 positions / cash -$669.697 / eq_mkt -$20.86**；
- quote preview **82/82 rows exact、82/82 kept exact**，`q_rows=76`、
  `low_rows=6`，off-grid / undersized / price-snapped 全为 0；
- budget、event cap、config v2、queue_mult 2.0 全部通过；
- `audit_fills`：35 checked、0 violations、0 pair-cap、0 fill-size、
  0 stale-condition；11 笔因 interval 已剪枝只能验证 print provenance；
- `live_combined --check-live-gates`：frozen profile **OK**、paper config
  **OK**、conclusion ready **OK**，仅 **120h gate 未过**；
- `final_audit.py`：batches、coverage、acceptance、criterion-1、ledger、
  fills、B fill replay 35 笔、arms 51 个、supervision 全部 PASS，唯一
  FAIL 是 **live forward gates（120h）**。

另：独立 `$1K` paper 臂 PID 2358 当前 cycle 1742、38 fills / 19
positions / cash -$316.76 / eq_mkt +$6.94；`audit_fills` 38 checked、
0 violations，26 笔仅能验证 print provenance。该臂是非 at-cap profile，
不能当作 at-cap `$1K` 的实盘等价证据。

**动作不变：** 不重启 PID 73832，不改参数，不上真钱、不上杠杆；
继续等 72h/120h gate。快照：
`data/research/end_horizon/paper_live_parity_atcap_2026-10-28_1015CST.json`，
`data/research/end_horizon/final_audit_2026-10-28_1015CST.txt`。

## 559. active data 全树审计（2026-10-28 10:47 CST）

运行 `scripts/audit_active_data.py` 的只读全树扫描，严格解析 JSON、重复
键、NaN/Infinity、HTTP-200 API error、坏 books、trade tape、p_yes 和
shadow state ledger：

- raw cache **12,098 files / 597.6 MB / 0 bad / 0 API error**；扫描期间
  2 个文件被追加写入而消失，属于 append-only 的正常快照变化；
- tape：books **6,463,179** 行、gt **830,547** 行、trades **147,923**
  行；weather p_yes **2,313,377** 行；universe snapshots **1,214**；
- settled cache **19,920** 个 definite winner，0 duplicate key；
- canonical decision ledger **0 real mismatch / 0 stale mismatch /
  0 bad event**；B fill 35 笔独立 replay 0 违规；
- 仅历史 research/quarantine 目录保留重复组（例如旧 `data/shadow`），
  不属于当前 B 决策路径；两个 quarantine state 目录缺少 events.jsonl，
  已明确列为非决策历史。

输出：`data/research/end_horizon/data_quality_2026-10-28_1040CST.json`
和 `.log`。本轮没有发现新的数据错误，也没有修改运行中的 paper state。

## 560. `$5K` at-cap clean-six 补齐：与 `$7.5K` 基本重合，但绝对回撤不缩小（2026-10-28 11:xx CST）

此前 `$5K` 只有 b22/b23 OOS，clean-six 仍是 `$7.5K` profile。本轮用
同一冻结 tape、`supplement_resolution_20261028`、cycle mid-history 和
`b250_atcap3c` 配置补跑 6 窗 × 2×/4×，共 12 个 payload。

| scope | total | buy cost | buy shares | edge | fills | merge | settle | 正窗 | worst last-mid maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `$5K` 2× | **+$1,324.15** | $15,301.80 | 19,042.47 | **6.954c** | 638 | +$36.16 | +$1,287.99 | 5/6 | **$427.42 (8.55%)** |
| `$5K` 4× | **+$1,021.47** | $10,656.41 | 13,189.59 | **7.745c** | 367 | +$23.34 | +$998.14 | 6/6 | **$386.85 (7.74%)** |

相对 `$7.5K` at-cap clean-six（2× +$1,359.66 / 7.063c；4×
+$1,052.34 / 7.835c），`$5K` 保留 **97.4%/97.1%** total 和
**98.5%/98.8%** 单位 edge。最差绝对 last-mid 回撤几乎相同
（$427.42 vs $426.99；$386.85 vs $386.70），所以降低账户不会降低美元
风险，只会把百分比回撤从约 5.7% 提高到 8.6%。

逐窗风险并不均匀：b19 2× 只有 **2.895c**、4× **0.877c**；b21 2× 为
**−$74.77**，但 4× 为 +$27.89。aggregate 过 3.83c 不等于每窗都过。
`$5K` OOS b22+b23 仍为 **+$380.50 / 8.692c** 和
**+$300.83 / 10.574c**。12/12 payload 通过独立
`audit_replay.py`（0 errors），settlement coverage 全部 1.0。

**决策：** `$5K` 仍是 at-cap 最小正式测试资金；`$1K` 只作烟测。主候选
仍为 `b250_atcap3c`，不上真钱、不上杠杆、不改参数、不重启 PID 73832。
证据：`data/research/end_horizon/five_k_clean6_2026-10-28/`。

## 561. 第九轮外部检索：配对完成率与库存出口的反例（2026-10-28 11:xx CST）

直接读公开仓库/README，不依赖搜索摘要。新增的关键反向证据：

- `fudamuboy/PolySignal`：早期 paper 模拟 +$2,868/$50 被审计为模拟器
  产物；修正 queue/fee/盘口 walk 后，作者说没有任何策略在长期 paper
  中取得正 EV。pair 约锁 1c/股，unwind 一条卡住的腿要 3–6c，因此约需
  **5–6 个完成配对**才覆盖一次 unwind。
- `BallesJr/polymarket-weather-edge`：天气 T+0 BUY_NO 的 clean-regime
  从 527 笔 **+$157**（胜率 32.5% vs 29.8%）转为 847 笔 **−$592**
  （28.9% vs 31.3%，t = −2.79），作者归因于热浪尾部/校准漂移。
- `Darson2004/prediction-market-microstructure`：taker/taker 跨场所
  套利均值 **−1.39c/contract**，仅 22% 费用后为正；被动 maker fill
  markout 不差（+0.44c@5s、6.8% adverse），但 mark-to-mid 仅
  +0.20–0.23c，期末仍有 22% 成交量在库存里，作者总结 P&L 漏在库存。
- `let-the-dreamers-rise/brier`：3,464 个已结算市场、157 个争议；
  >$6.8M 层争议率 16.2% vs 8.1%，但低于该阈值无可测效果；1,192 个
  开放市场中 76.1% 没有可抓取 resolution source。通用措辞过滤器
  不能替代天气站点/结算源审计。
- `janneschoen/market-making-pm`、`RiekertQuant/polymarket-weather-bot-poc`
  是天气做市/paper 框架，但分别未实现 merge、未实现 live broker；
  `spencerfletcher/market-maker` 明确不公开结果、不声称盈利。它们不能
  作为收益证据。

结论仍不变：**merge 是库存出口，不是独立 alpha；提高 merge 比例
不等于降低风险。** 外部天气方向性 bot 的 OOS 衰减、pair unwind 成本和
库存路径，都要求我们继续以可成交 edge、完成率、库存/尾部风险和前向
fill 作为晋级标准。完整材料见
`data/research/end_horizon/external_views_2026-10-28.md` 第 16 节。

## 562. `$5K` q-at-cap：merge 上升，但 total/edge 不稳，只留 watchlist（2026-10-28 11:4x CST）

> **Historical note:** the baseline rows below predate the universe-tick
> fix.  The current tickfix numbers are in §582; do not quote the
> 1,324.15 / 1,021.47 baseline as the latest result.

### 562.1 单变量与输入

目标地址的 q sleeve 也可能通过 held-NO 补腿回收更多资本。只改一个
变量：`q.pair_complete_at_cap=true`、`q.pair_complete_min_edge=0.03`；
low sleeve 的 0.80–0.85、24–48h、low at-cap 3c、q 的 0.80–0.95、
size 200/67/5、`$5K` exposure、event cap 和所有冻结数据 flag 均不变。

输入仍是冻结 `tape_20261025T1850Z`、补腿/结算 sidecar
`supplement_resolution_20261028`、`--mid-hist-mode cycle`、30 秒
cycle、paper-arrival filter 和 sweep dedup；clean-six 为
`b15,b16,b18,b19,b20,b21`，OOS 为 `b22,b23`；2×/4× FIFO。

### 562.2 结果

| scope | variant | total | edge | fills | merge P&L | merge/buy | worst last-mid maxDD |
|---|---|---:|---:|---:|---:|---:|---:|
| clean-six 2× | baseline | +$1,324.15 | 6.954c | 638 | +$36.16 | 4.61% | $427.42 |
| clean-six 2× | q-at-cap 3c | **+$1,408.73** | **7.126c** | 693 | **+$44.65** | 4.69% | $440.19 |
| clean-six 4× | baseline | +$1,021.47 | 7.745c | 367 | +$23.34 | 4.22% | $386.85 |
| clean-six 4× | q-at-cap 3c | **+$1,082.41** | **7.910c** | 406 | **+$32.55** | 4.62% | $385.99 |
| OOS 2× | baseline | +$380.50 | **8.692c** | 169 | +$6.56 | 3.47% | $130.49 |
| OOS 2× | q-at-cap 3c | +$394.04 | 8.376c | 195 | +$11.52 | 4.61% | $129.47 |
| OOS 4× | baseline | **+$300.83** | **10.574c** | 97 | +$3.55 | 2.43% | $117.87 |
| OOS 4× | q-at-cap 3c | +$293.74 | 10.005c | 109 | +$5.14 | 3.29% | $117.27 |

q-at-cap 确实提高了 merge：clean-six 2× 多 **+$8.50**、4× 多
**+$9.22**；OOS 2× 多 **+$4.97**、4× 多 **+$1.59**。但 merge 仍只占
clean-six P&L 的约 **3.0–3.2%**，没有把策略变成目标式 merge 主导。

clean-six 的逐窗 total 增量：

- 2×：`[+2.01, +50.84, -6.67, +38.00, +3.59, -3.18]`，mean
  **+$14.10**，t **1.43**，95% CI `[-$5.20, +$33.40]`；
- 4×：`[+0.84, +46.23, +1.30, +16.13, -3.12, -0.44]`，mean
  **+$10.16**，t **1.31**，95% CI `[-$4.99, +$25.30]`。

两个区间都跨零；OOS 2× total 增加但单位 edge 下降 **0.316c**，OOS 4×
total **−$7.09**、edge 下降 **0.569c**。clean-six 2× 的 worst maxDD
还增加 **$12.76**，4× 只减少 **$0.86**。因此这不是“更多 merge 带来
更低风险”的证据，而是一个方向正确但幅度不稳定的执行增量。

### 562.3 审计与决策

16 份 payload 用同一冻结 tape、补充结算 sidecar 和 cycle 口径独立
`audit_replay.py`：**16/16 OK、0 errors**；settlement coverage 全部
1.0，unresolved/unknown cost 为 0。

**决策：q-at-cap 只保留为 watchlist，不晋级。** 主候选仍是
`low85 at-cap 3c (b250_atcap3c)`；不改 paper/live profile，不上真钱、
不上杠杆。证据：
`data/research/end_horizon/q_atcap_5k_2026-10-28/`。

## 563. 第十轮外部检索：目标钱包的公开讨论与“多单=低风险”的边界（2026-10-28 11:4x CST）

本轮补搜了 Reddit、HN 和目标钱包的公开讨论，重点是验证
“目标单多且 merge 多，所以组合风险天然很小”这个直觉。直接材料见
`data/research/end_horizon/external_views_2026-10-28.md` 第 17 节。

### 563.1 公开识别与社区审计意见

Reddit 帖子 `Found a Polymarket bot making $209/day from weather markets`
把目标地址 `0x496f76...` 直接贴出，称其约 17,332 次预测、120 天平均
约 `$209/天`。更有价值的是社区审计意见：不应看 win rate，而应看
**realized vs open PnL、max drawdown、逐笔 fill 时间戳、盘口可成交性、
fee/spread 和 size impact**；“17k 笔的漂亮权益曲线也可能只是好会计”。

这和我们的回测原则一致，也说明目标的高单数不能代替成交级审计。

### 563.2 公开天气做市的负结果

Kacho 的 spread-farming 钱包曾赚约 **$1,200**，主要来自天气和
mentions 的宽价差；但专用天气做市钱包 `@w34th3r` 前两周约
**−$280**，其中一天 **−$80**。他同时说天气市场“quite competitive”，
评论还提到天气市场的结算机制/奖励池可能变化。这不是受控实验，但说明：

- 宽 spread 需要覆盖库存和 unwind，不能直接当成 alpha；
- 同一个作者的运动套利能赚钱，不代表天气做市立即能复制；
- 短样本会波动，宣传的 win rate 不能替代完整库存/结算口径。

### 563.3 split/merge 的机制证据

一份公开的 7 个月、约 4,600 个已结算 5 分钟窗口的研究把大钱包收益
拆成 **split/merge + maker rebate + scale**，而不是预测。其关键机制：

- `SPLIT` 是 `$1 -> YES + NO`，`MERGE` 是反向库存转换，两者本身不是
  独立 alpha；
- split-sell 两边都作为 maker 成交时才能锁差价；如果先卖掉的是后来
  获胜的腿，留下的就是裸亏腿，merge 也救不回来；
- merge 窗口会被更快的 bot 在毫秒级抢走，小资金没有库存/延迟/规模，
  不能假设稳定吃到；
- 作者公开看到大钱包也有大量单腿亏损，这些是库存成本，不是“单多就
  自动消失”的风险。

HN 的双面套利讨论也给出同一类操作结论：先做 naked-position tracker，
残腿未平掉前停止新增配对；风险核心是 execution imbalance，不是价差
本身。

### 563.4 目标自己的长期结构

截至 2026-10-24 的权威 closed + open mark 快照：

| 目标结构 | 条件数 | P&L |
|---|---:|---:|
| paired | 23,465 | **+$165,238** |
| yes_only | 29,397 | **−$137,749** |
| no_only | 4,122 | **+$5,995** |
| 全部 | 56,984 | **+$33,484** |

paired 条件内部：pair lock **+$79,595**、residual **+$85,643**。所以
目标不是纯 merge：它的 cheap YES residual 贡献很大，同时 yes_only
累计亏损 **−$137,749**；这正是“多单分散”无法消除的相关性/选腿成本。

8 个活动窗口的 clean 样本（`target_pair_selection_8w_2026-10-27`，已提交
的保守样本）：

| 指标 | 数值 |
|---|---:|
| 条件数 / 完成数 | 2,447 / 1,825 |
| 完成率 | **74.58%** |
| pair lock | **+$1,409.39** |
| residual | **−$112.90** |
| total | **+$1,296.49** |
| pair cost ≤ 1（仅 paired） | 1,253 个，**+$3,445.63** |
| pair cost > 1（仅 paired） | 572 个，**−$2,123.53** |

目标的高 merge 比例不是“只看 merged/buy”就能复制：572 个 pair cost
> 1 的完成条件亏了 **$2,123.53**，把低成本配对的利润吃掉一大块。完成
数量必须和 pair cost、residual 质量同时满足。

两行只统计 paired conditions，合计为 paired P&L **+$1,322.10**；
`all` total **+$1,296.49** 还包含未配对条件的净贡献 **−$25.61**。

已提交快照里的 17 个活动窗口（采样、非连续日期）描述性现金流：
pair lock 约 **+$2,482**、residual 约 **+$1,047**、total 约
**+$3,529**；窗口 total 从 **−$477** 到 **+$1,038**，**5/17** 为负。
多单确实降低了单笔方差，但没有把组合路径变成单调直线。数据来自
`data/snapshots/target_activity_econ_all_2026-10-23.json`，不能当作
完整钱包权益或连续日级曲线。

### 563.5 结论

用户直觉中成立的部分：在每笔独立、正期望、size 小且不同时爆掉的
条件下，增加单数可以摊薄单笔归零的方差；目标的高完成率、小单和
pair cost 控制是真实的风险管理。

不成立的部分：单数多不代表独立，天气同城/同日/同结算源会相关；
merge 多不代表完成率高；完成也不代表 pair cost < 1；目标自己也有
大量 yes_only 亏损和负日窗。**merge 是库存出口，不是风险归零按钮。**

正确的优化目标仍是：

> **首腿质量 × 补腿完成率 × pair cost 控制 − 残腿/unwind 成本**

主候选保持 low85 at-cap 3c；q-at-cap 只作 watchlist。当前仍
**NO-GO、不上真钱、不上杠杆、不改运行参数**。

## 564. 连续库存与 cheap YES：两条“更像目标”的路径都否决（2026-10-28 11:5x CST）

### 564.1 连续库存没有带来 merge alpha

日窗回放每天 12:00Z 重置库存，而目标是连续持仓。用同一冻结 tape、
补充结算、cycle 口径和 low85 at-cap 3c，直接跑连续区间：

| scope | queue | total | buy shares | edge | merge | fills | worst maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|
| b15..b16 | 2× | +$640.65 | 7,332.85 | 8.737c | +$18.98 | 234 | $179.57 |
| b15..b16 | 4× | +$615.48 | 5,695.67 | 10.806c | +$12.22 | 143 | $191.94 |
| b18..b23 | 2× | +$1,066.46 | 15,712.16 | 6.788c | +$26.22 | 550 | $494.77 |
| b18..b23 | 4× | +$706.13 | 10,406.69 | 6.785c | +$15.72 | 333 | $454.52 |

逐日窗口相加的对照：b18..b23 2× **+$1,107.87 / 6.733c / 617 fills**、
4× **+$727.10 / 6.884c / 345 fills**；连续持仓反而略低。b15..b16
2× 为 +$633.12 / 8.669c，连续为 +$640.65；4× 连续 +$615.48 vs
逐日 +$628.92。结论：连续持仓没有让 merge-heavy 更好；逐日重置在较长
区间略高估绝对额，但单位 edge 基本同量级。4/4 payload 独立审计 0 errors。
不新增连续库存臂。证据：`data/research/end_horizon/continuous_carry_2026-10-28/`。

### 564.2 cheap YES 0.05–0.10 单独复制失败

已提交的 8 窗样本中，目标 cheap YES 0.05–0.10 首腿约
**+$429.59 / 4.341c**、完成率 **83.23%**（161 个条件，134 个完成）；
我们的 standalone replay：

| scope | queue | fills | buy cost | merge | residual YES | total | edge |
|---|---:|---:|---:|---:|---:|---:|---:|
| b18 | 2× | 27 | $27.10 | +$0.68 | 70 股 | **−$4.88** | −4.269c |
| b18..b23 | 2× | 201 | $199.09 | +$5.19 | 177 股 | **−$9.67** | −1.171c |
| b18..b23 | 4× | 126 | $134.73 | +$3.85 | 95 股 | **−$8.90** | −1.664c |

我们的完成率只有约 **20%**，远低于目标的 83.23%；pair lock 被 residual
YES 亏损吃掉。0.987/0.986 coverage 的 payload 只剩 $0.44/$0.30 未决成本，
没有漏掉大额 winner 来翻正结果。**cheap YES 必须否决**，不进入组合 profile。
3/3 payload 审计 0 errors。证据：
`data/research/end_horizon/cheap_yes_diag_2026-10-28/`。

**决策不变：** 主候选 low85 at-cap 3c；连续库存不新增、cheap YES 不新增、
q-at-cap 只 watchlist；不上真钱、不上杠杆。

## 565. 目标 SELL 行为：8 月 5 日后完全停卖，没有“卖出套利”缺口（2026-10-28 11:5x CST）

公开描述说目标会“takes profit as prices move”。为了排除我们只做
buy/merge/settlement 的结构性缺口，直接统计全部 79 个
`data/activity_windows/*.jsonl`：

| 月份 | TRADE | BUY | SELL | MERGE | CONVERSION | REDEEM |
|---|---:|---:|---:|---:|---:|---:|
| 2026-05 | 3,603 | 2,169 | 1,434 | 0 | 0 | 4 |
| 2026-06 | 5,937 | 3,154 | 2,783 | 0 | 0 | 6 |
| 2026-07 | 47,220 | 25,126 | 22,094 | 93 | 404 | 2,226 |
| 2026-08 | 85,770 | 82,856 | 2,914 | 14,263 | 3,144 | 2,538 |
| 2026-09 | 112,257 | 112,257 | **0** | 25,482 | 6,120 | 4,433 |
| 2026-10 | 174,711 | 174,711 | **0** | 43,693 | 10,217 | 3,259 |

2026-08-05 之后有 **44 个完整 24h 窗口 / 55 个活动文件**，共
**366,673 笔 BUY、0 笔 SELL**。目标当前不是“涨了就卖”的引擎，而是
买入后靠 MERGE/CONVERSION/REDEEM 回收。

活动样本中曾出现 SELL 的条件 4,068 个，closed realized P&L
**+$13,849.31**（卖出 171,191 股 / $91,231.71）；同期 buy-only 条件
19,823 个，realized **+$73,126.32**。样本有选择偏差，不能据此证明
“卖比买差”，但也不支持“目标有一个我们缺失的稳定卖出 alpha”。目标
自己在 8 月停卖后仍然保持正收益，说明卖出不是当前盈利引擎的必要条件。

**决策：不新增系统性 sell-exit sleeve，也不把提前卖出加入主候选。**
我们与目标当前 regime 的差异在完成率、pair cost 和 residual 选腿，
不在缺少卖出按钮。证据：
`data/research/end_horizon/target_activity_regime_2026-10-28/`。

## 566. 当前 pre-live 只读审计：仅剩 120h 前向 gate（2026-10-28 11:5x CST）

运行 `final_audit.py --symmetric-only`，当前 atcap paper 为
**66 fills / 25 positions**：

- batches 13、coverage 100%、acceptance 12/12 modern 6/6；
- criterion 1、batch deltas、verdict rule、prereg hashes 全部 PASS；
- ledger PASS；B fill replay **66 fills / 0 violations**；
- arms 51/51、frozen profile、paper config、conclusion ready、supervision
  全部 PASS；
- **唯一 FAIL：120h gate has not passed**。

`live_combined --profile b250_atcap3c --check-live-gates` 同样只报
`forward_gates_ok=false: 120h gate has not passed`。这不改变主候选，
也不授权真钱。输出：
`data/research/end_horizon/final_audit_2026-10-28_1155CST.txt`。

## 567. 12:05 paper/live parity 刷新：98/98 exact，68 fills 0 违规（2026-10-28 12:0x CST）

用 `refresh_paper_live_parity.py` 对当前 atcap paper 做只读刷新
（PID 73832，cycle 1521，68 fills / 26 positions）：

- quote preview **98/98 rows exact、98/98 kept exact**；
- 其中 q_rows 82、low_rows 16；off-grid、undersized、price-snapped 全 0；
- budget **$6,673.27**、budget/event cap OK；config v2、queue_mult 2.0；
- `audit_fills.py`：**68 checked / 0 violations**，39 笔因 interval pruned
  只能验证 print provenance，0 stale-condition，pair-cap 0，fill-size 0；
- `ledger_audit.py`：**0 real mismatches / 0 stale-replay conds /
  0 dup fill groups / 0 bad event lines**，10 笔仅浮点舍入；
- `live_combined --profile b250_atcap3c --check-live-gates`：frozen profile、
  paper config、conclusion ready 全 OK，**唯一失败仍是 120h gate**；
- 当前还没有 live fills，所以成交级 paper/live 对比仍 pending；quote plan、
  配置和 fill provenance 已经 exact。

这不是新增门禁，也没有放宽任何阈值。它证明当前 paper 与将用于实盘的
`b250_atcap3c` 配置和报价计划一致。证据：
`data/research/end_horizon/paper_live_parity_atcap_2026-10-28_1205CST.json`、
`ledger_audit_atcap_2026-10-28_1205CST.json`、
`fill_audit_atcap_2026-10-28_1205CST.txt`。

## 568. cheap YES 加 at-cap 补腿：完成率 12.1%→12.6%，仍为负，关闭（2026-10-28 12:1x CST）

上一轮 cheap YES standalone 只有约 20% 完成率；本轮只加一个变量，
检验 at-cap 补腿能否把目标式 83% 完成率补回来。连续 b18..b23、
cheap YES 0.05–0.10、size 5、24–48h、max init leg 0.85、
`--allow-single-leg`、pair cap 0.98、min edge 1c、2× FIFO：

| variant | fills | buy shares | merged/buy | merge | settle | total | residual YES | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| base | 214 | 875.39 | 12.11% | +$3.10 | −$8.67 | **−$5.57** | 204.29 sh | 0.9785 |
| at-cap 3c | 212 | 881.12 | 12.60% | +$4.11 | −$13.63 | **−$9.52** | 210.98 sh | 0.9785 |

at-cap 只把 merge/buy 提高 **0.49pp**，total 反而少 **−$3.95**；没有
解决残腿。2× 已经为负，所以不做 4× 扩展，也不进入候选。0.9785
coverage 只剩 $1 unresolved，不是漏 winner 造成的假象。
2/2 payload 独立审计 0 errors。**正式关闭 cheap-YES at-cap 分支。**
证据：`data/research/end_horizon/cheap_yes_atcap_6d_2026-10-28/`。

## 569. 第十一轮外部复核：merge 是库存出口，不是组合风险归零按钮（2026-10-28 12:2x CST）

这一轮补查了可直接读取原文的 HN 和公开 GitHub 仓库，并用已提交的目标
8 窗条件级数据做尾部复核。Reddit 原帖当前返回 403，未把未读到的内容
当成新证据；完整材料见
`data/research/end_horizon/external_views_2026-10-28.md` 第 18 节。

### 569.1 外部实战：执行不平衡比价差更关键

- HN 双面套利帖作者的原话是 **“The real risk is not price direction —
  it's execution imbalance.”** 他列出的失败路径包括一腿成交另一腿不成交、
  临近结算被迫追价、深度不足和流动性消失；正确优先级是限制未配对库存、
  时间强制补腿、逐步对冲和最后清裸腿。
- HN 评论者报告 Polymarket CLOB 两侧深度可能 **5k vs 30k**，一腿瞬间成交、
  另一腿没有；没有 naked-position tracker 就会“以为在套利，实际在累积
  方向性风险”。另一个盘口观察帖报告 Kalshi/Polymarket 深度约
  **30–50k vs 5–10k**，一边重定价后另一边 **2–3 秒**跟随，补腿窗口本身
  有竞争性。
- Kacho 的公开钱包：已配对套利约 **+$8,293**，被迫留下的方向性残腿约
  **−$3,185**，净额约 **+$5k**；作者自己的复盘把问题归因于 adverse
  selection、补腿延迟和“book of +EV bets still lost money”。
- `fudamuboy/PolySignal`：完成一对 maker YES+NO 约锁 **1¢/股**，但 unwind
  一条卡住的腿要 **3–6¢/股**，约需 **5–6 个完成配对**覆盖一次 unwind；
  经过真实盘口、fee、queue 修正后，**还没有策略在长期 paper run 中显示
  正期望**。
- `Darson2004/prediction-market-microstructure`：被动 maker fill 的 5 秒
  mark-out 约 **+0.44¢**、约 **6.8%** adverse，但 mark-to-mid 实现 P&L
  只有 **+0.20–0.23¢/contract**，期末仍有约 **22%** 成交量留在库存；
  作者结论是 **“The P&L leaks through inventory, not bad fills.”**
  同一仓库记录期末 flatten 31k 张合约的跨价成本约 **$439**，足以把正的
  半边翻负。

这些都是经验/公开实现，不是受控实验；但它们和我们的 pair completion、
residual inventory、merge 路径同向。

### 569.2 目标 8 窗：pair cost > 1 和尾部集中度

用已提交的 `target_pair_selection_8w_2026-10-27.json` 重算：

| 口径 | 条件数 | total | pair lock | residual |
|---|---:|---:|---:|---:|
| all | 2,447 | **+$1,296.49** | +$1,409.39 | −$112.90 |
| paired | 1,825 | **+$1,322.10** | +$1,409.39 | −$87.29 |
| pair cost ≤ 1 | 1,253 | **+$3,445.63** | +$2,815.27 | +$630.36 |
| pair cost > 1 | 572 | **−$2,123.53** | −$1,405.88 | −$717.66 |
| unpaired | 622 | **−$25.61** | $0 | −$25.61 |

pair cost > 1 的 572 个条件把低成本配对的利润吃掉了约 **61.6%**；完成率
高不等于赚钱，补腿价格把成本推到 1 以上时，完成只是把方向风险换成确定的
负 pair lock。

按条件 total 排序，最高的 **25 个条件（约 1%）合计 +$1,801.00**；去掉
这 25 个后，剩余 2,422 个条件合计 **−$504.51**。这 25 个里 24 个是
paired、1 个是 unpaired。该检查是描述性的，不能外推成完整钱包权益，但
足以说明目标的 8 窗正 total 不是“每单都很小所以自然稳定”，而是少数大
赢家覆盖了大量小亏和 pair cost > 1 的损失。

17 个已提交活动窗口里，merge 比例与 total 的 Pearson 相关约 **0.51**、
与单位 edge 约 **0.76**。这是横截面相关，不是放宽补腿价格的因果效果；
高 merge 窗口往往本来就是完成条件更好的窗口。能回答策略问题的是同输入、
只改一个参数的 A/B，而我们的 A/B 并不支持为了 merge 牺牲 edge。

### 569.3 为什么“多单相乘”不是组合风险公式

第 i 条残腿的期望是 `q_i - p_i`，方差是 `p_i(1-p_i)`；N 条腿的组合是
求和，不是要求每一单都赢：

> `E[Σ PnL_i] = Σ (q_i - p_i)`
>
> `Var(Σ PnL_i) = Σ p_i(1-p_i) + 2 Σ Cov(PnL_i, PnL_j)`

`(1-q)^N` 只是“N 条腿全部归零”的概率，不是“组合亏钱”的概率。若每条
残腿期望为负，增加 N 会让期望亏损线性变大，亏损概率通常更高；若期望为
正，相关性仍会保留尾部。天气残腿尤其不独立：同城同日的温度桶互斥，
不同城市受同一轮天气系统影响，模型误差和结算源也是共同因子。多单能降低
单笔下注方差，但不能消除相关性、补腿失败和 pair cost > 1。

merge 只对已经拥有的等量 YES+NO 生效；没有第二腿时帮不上忙。正确目标
仍是：

> **首腿质量 × 补腿完成率 × pair cost 控制 − 残腿/unwind 成本**

只有新增 merge 来自“更高完成率、pair cost 仍 < 1、残腿库存不上升”，它
才是风险改善；如果来自放宽补腿价格、降低首腿 edge 或增加尝试次数，风险
只是从方向性尾部转移到库存/执行尾部。

### 569.4 与我们 A/B 的对齐

- q-at-cap `$5K`：merge P&L **+$8.50**，但 total 增量 **+$84.58**，
  t=**1.43**、95% CI **[-$5.20, +$33.40]** 跨零，worst maxDD 增加
  **$12.76**；OOS 2× edge 下降 **0.316c**，OOS 4× total 下降 **$7.09**。
  不晋级。
- broad YES：merge P&L **+$41.18 → +$62.77**、maxDD
  **$1,003.36 → $945.41**，但未配对 YES **409 → 1,272 股**、total
  **+$1,414.87 → +$1,386.61**；风险换了位置，不是消失。
- cheap YES + at-cap：merge/buy **12.11% → 12.60%**，total
  **−$5.57 → −$9.52**；正式关闭。
- 主候选 low85 at-cap 3c 的 merge 仍只占 P&L 约 **2.7–3.2%**，收益主要
  来自 residual/settlement，不是 merge 年金。

### 569.5 决策

**主候选仍是 low85 at-cap 3c（`b250_atcap3c`）。不新增 merge-heavy 臂，
不为了 merge 比例强行降低 edge；继续等 72h/120h paper gate，当前仍
NO-GO，不上真钱、不上杠杆。** 下一步只研究可迁移的首腿/残腿选择信号，
以及实盘前的 merge 链上确认、share conservation、计划外裸腿归因和成交级
paper/live parity；不再重复 q-at-cap、low90、cheap YES、broad YES、
yes24、hold delay、cap fraction、continuous carry 和 sell-exit sleeve。

## 570. Cheap-YES 完成率差距来自 taker 补腿，但费用后仍不足（2026-10-28 13:xx CST）

> **2026-10-28 22:xx 修正（以此为准）：** 本节最初的 payload 走了
> `complete_naked` 的同周期库存 look-ahead，旧数字（c98 2× +$8.84 /
> 费用后 +$4.39 / 0.117c）已隔离到
> `data/research/_quarantine_2026-10-28/cheap_yes_execution_pre_completion_order_fix/`。
> 修复 completion 顺序后，c98 2× 为 no-fee **+$6.26**、费用后
> **+$1.42 / 0.034c**；c99 2× 费用后 **-$4.35**；c98 4× 费用后
> **+$1.10 / 0.027c**。结论方向不变，但余量比旧结果更薄。

第 569 节确认目标 cheap-YES 的条件完成率约 **83–85%**，而我们的
maker-only at-cap 只有 **13%**。本轮只问一个问题：这个差距是否来自
目标使用 taker 补腿；如果是，补腿后的费用后收益是否值得新增 sleeve。

### 570.1 配置与结果

- 冻结 tape、补充结算 sidecar、b18..b23 连续 6 天
- cheap YES mid **0.05–0.10**、size 5、24–48h、max init leg 0.85
- `--allow-single-leg`、pair cap 0.98、min edge 1c
- `--complete-naked --complete-max-cost 0.98/0.99`，2×/4× FIFO
- 不使用 at-cap maker 分支；本实验隔离 taker completion

所有 no-fee 经济字段由 `audit_replay.py` 独立审计。费用列是按天气
`feeSchedule = {rate: 0.05, takerOnly: true, rebateRate: 0.25}` 做的
事后估算：`fee = size * price * 0.05 * price * (1 - price)`，maker 为 0。

| variant | queue | fills | buy$ | merged/buy | merge$ | settle$ | total$ | condition completion | taker fee | net after fee | net edge |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| taker c98 | 2× | 925 | 1,648.06 | 39.5% | +45.79 | −39.53 | **+6.26** | **63.8%** | −4.84 | **+1.42** | **0.034c** |
| taker c99 | 2× | 1,054 | 1,965.17 | 41.6% | +36.60 | −35.01 | **+1.59** | **70.9%** | −5.94 | **−4.35** | **−0.093c** |
| taker c98 | 4× | 915 | 1,627.40 | 39.5% | +44.52 | −38.67 | **+5.86** | **63.7%** | −4.76 | **+1.10** | **0.027c** |

taker completion 确实把条件完成率从 **13%** 拉到 **65–73%**，但
c98 在 2×/4× 都只有费用后 **+$1.42 / +$1.10**，约 **0.03c/share**；
c99 完成率更高（70.9%），但费用后 **−$4.35**。更多 merge 来自更高
补腿价格，费用和 pair cost 会把增量吃掉。

### 570.2 目标差距不只在补腿价格

目标 cheap-YES 不是“一单 5 股等一次配对”。在已提交 8 窗样本里，同一
条件中位约 **8 笔 YES + 8 笔 NO**，中位 **47 YES 股 / 44 NO 股**；
我们的 replay 中位只有 **5 YES / 5 NO 股**。目标用多档、重复成交累积
库存，并在少数 winner 上形成较大仓位；我们当前的单一 5 股 quote 即使
补腿成功，也没有复制这部分累积和 residual 选择。

因此 taker completion 只解释了“完成率”差距，没有解释目标的收益差距：
目标 cheap-YES 参考切片约 **+$429.59 / 4.341c**，我们的 c98 费用后
只有 **0.034c**。目标的正收益仍主要是“重复累积 + winner 选择 − 残腿
成本”，不是无风险 merge。

### 570.3 审计与代码修正

- 首次 audit 发现 completion fill 缺 `asset/side`，导致重复键；已在
  `pair_shadow_replay.py` 的 completion fill 中写入 `asset`、`side`、
  `wallet`。
- `audit_replay.py` 现在对 `cause=completion` 不要求 tape print
  provenance，但仍检查 quote book、ask、age、cycle 和价格；这是正确的，
  因为 completion 是 taker lift，不是 maker print。
- 三份 post-fix payload 独立审计 **3/3 OK、0 errors**；定向回归
  `test_audit_replay.py` + `test_pair_replay_queue.py` **129 passed**；
  全量 **681 passed**。
- 另做了两个 5 档 ladder + taker 诊断（双边/单边），但独立审计分别发现
  pair-cap violation / max-event mismatch，payload 已删除，不能作为
  收益证据。

### 570.4 决策

**不新增 cheap-YES taker-completion sleeve，不改 paper/live 配置。**
完成率差距已经解释，但费用后收益只有 0.03c 量级，远低于主候选；目标
真正的优势是重复累积和 residual 选腿，不是“点一下 merge”。

主候选仍是 **low85 at-cap 3c（`b250_atcap3c`）**；继续等 72h/120h
paper gate，当前仍 **NO-GO，不上真钱、不上杠杆**。
证据：`data/research/end_horizon/cheap_yes_execution_2026-10-28/`。

## 571. 13:10 只读审计：77 fills / 0 违规，仅剩 120h gate（2026-10-28 13:1x CST）

补腿研究结束后重新运行 `final_audit.py --symmetric-only`，当前 atcap
paper（PID 73832，未重启）为 **77 fills**：

- batches 13、coverage 100%、acceptance 12/12 modern 6/6；
- criterion 1、batch deltas、verdict rule、prereg hashes、ledger 全 PASS；
- B fill replay **77 fills / 0 violations**；
- arms 51/51、frozen profile、paper config、conclusion ready、supervision
  全 PASS；
- **唯一 FAIL：120h gate has not passed**。

`final_audit` 仍为 **NOT READY (1 failing: live forward gates)**。没有改
paper/live 配置，也没有把任何 cheap-YES/taker/ladder 分支加入主候选。
输出：`data/research/end_horizon/final_audit_2026-10-28_1310CST.txt`。

## 572. 13:1x 实盘前只读检查：merge 路由通过，paper 账本干净，目标窗口仍不是完整账本（2026-10-28 13:1x CST）

本轮没有改策略，只补三项实盘前只读证据：

1. `verify_merge_path.py --sdk`：**MERGE + REDEEM ROUTE VERIFIED**。
   neg-risk adapter、pUSD collateral、conditionId、indexSets=[1,2] 和
   selector 全部一致；没有发交易。输出：
   `data/research/end_horizon/merge_path_sdk_2026-10-28_1315CST.txt`。
2. 当前 atcap paper 的 `ledger_audit.py`：**0 real mismatch / 0 stale
   replay / 0 duplicate fill / 0 bad event**，12 笔仅浮点舍入。输出：
   `data/research/end_horizon/ledger_audit_atcap_2026-10-28_1315CST.json`。
3. 目标 10-22 单个 24h activity 窗口做 share conservation：
   **2,227 个 negative violations**，主要是 MERGE 前缺少 window opening
   positions。这个结果不是目标钱包真的负股数，而是窗口本身不是完整账本；
   不能把单窗口 activity 当成完整 share conservation 证据。输出：
   `data/research/end_horizon/share_conservation_target_2026-10-22.json`。

实盘前仍不能把目标窗口近似当完整钱包；我们的 paper ledger 是完整的，
目标只能等完整 activity + opening/current positions 才能做同等审计。
当前 live gate 仍只有 **120h gate** 未过，主候选和运行参数不变。

## 573. 目标 NO-first 30-42h 信号不可迁移：low85 单变量回测否决（2026-10-28 13:xx CST）

目标 8 窗 NO-first 条件在 30-42h 的 total 为 **+$507.59**，而 24-30h
为 **-$41.93**、42-48h 为 **-$436.29**。拆开后，30-42h 的 pair lock
只有 **+$189.89**，residual 为 **+$317.70**；42-48h 的 pair lock 仍是
**+$114.76**，亏的是 residual **-$551.06**。也就是说，这个时间桶改变的是
目标自己的残腿结果，不是 merge 锁价能力。事件聚类 bootstrap 的 30-42h
total 95% 区间仍跨零，且集中在少数 city-day；按天 leave-one-out 的符号
稳定不足以把它当成因果信号。

更关键的是，目标自己的 **NO 0.80-0.85** 子集（我们的 low sleeve 实际
价格带，含 0.85 端点）没有这个优势：24-30h **+$22.61**、30-36h
**+$3.13**、36-42h **-$12.98**、42-48h **-$18.01**，30-42h 合计
**-$9.84**（44 个条件，43 个 paired）。因此不能把目标整体 NO-first 的
30-42h 现象直接套到 low85。

按单变量 A/B 把 low sleeve 从 24-48h 收到 30-42h，其余配置和冻结输入
不变；`b15` 控制复现归档 baseline 的 2x **+$359.684446101** / 4x
**+$301.166883165**，逐项一致。结果：

| scope | baseline | 30-42h variant | delta | edge | fills | merge |
|---|---:|---:|---:|---:|---:|---:|
| clean-six 2x | +$1,324.15 | **+$543.53** | **-$780.61** | 6.954c→4.089c | 638→526 | +$36.16→+$19.12 |
| clean-six 4x | +$1,021.47 | **+$311.76** | **-$709.71** | 7.745c→3.507c | 367→279 | +$23.34→+$9.02 |
| OOS 2x | +$380.50 | **+$282.21** | **-$98.29** | 8.692c→11.612c | 169→131 | +$6.56→+$3.06 |
| OOS 4x | +$300.83 | **+$204.01** | **-$96.83** | 10.574c→12.807c | 97→66 | +$3.55→+$0.82 |

clean-six 2x **6/6 窗口变差**，paired 95% CI **[-$241.94, -$18.27]**，
t=**-2.99**；4x 也 **6/6 变差**，CI **[-$192.37, -$44.20]**，t=**-4.10**。
OOS 单位 edge 上升只是成交数减少的“少做”效应，total/merge 都下降；clean-six
的 worst maxDD 仍是 **$427.42**，没有改善。18/18 payload 通过
`audit_replay.py`，0 errors。

**决策：否决 30-42h 过滤，保持 low sleeve 24-48h；不新增时间窗臂，不改
PID 73832，不上真钱、不上杠杆。** 证据：
`data/research/end_horizon/hours_30_42_2026-10-28/`。

## 574. 关闭 low sleeve 补腿：merge 很小但不是免费，A/B 否决（2026-10-28 14:xx CST）

主候选 clean-six 2x 的 merge 只占 total 约 **2.7%**，low sleeve 条件完成率
只有 **19–23%**。因此做一个单配置 A/B：只加 `--low-no-pair-completion`，
让 low sleeve 不再用 YES 补腿、持有 NO 到结算；q sleeve、low 价格带、
size 250、24–48h、3c edge、exposure/event cap、queue 和冻结结算输入不变。

结果：clean-six 2x 从 **+$1,324.15 / 6.954c / 638 fills** 降到
**+$1,013.41 / 6.119c / 556 fills**（**-$310.74**，5/6 窗口更差，
paired 95% CI **[-$107.92, +$4.34]**）；4x 从 **+$1,021.47** 降到
**+$909.07**（-$112.40）；OOS 2x/4x 也从 **+$380.50 / +$300.83** 降到
**+$346.47 / +$268.90**。merge P&L 在 clean-six 约减半，fills 也减少。
18/18 payload 审计 0 errors。

重要解释：这个开关不是“持有完全相同 NO 库存”的纯对照。completion
exception 还会在 ordinary two-touch edge 低于 3c 时重新启用 held-NO 报价；
关掉它同时减少了 YES 补腿和部分后续 NO 成交。b20 的
`0x168053d8...` 就是例子：baseline 累积了较大的 NO 并最终获胜，
no-completion 只拿到第一笔小 NO。因此结论应写成：**当前 at-cap 3c
补腿是有用的库存/报价延续机制，不能因为 merge 占比小就直接删掉**；
不是“merge 越多越安全”。

**决策：保留 low at-cap 3c completion，不改 PID 73832，不上真钱。**
证据：`data/research/end_horizon/no_low_completion_2026-10-28/`。

## 575. NO continuation 150：clean-six 2x 有增量，但 4x/OOS 不稳健（2026-10-28 15:xx CST）

补完此前未完全结算的 NO continuation 线索。两个预指定变体，均只改 low
sleeve：`cont150_nocomp` 继续报 NO 且关闭 YES 补腿；`cont150_comp`
继续报 NO 并保留 at-cap 3c 补腿。其余配置和冻结输入不变。

| scope | baseline | cont150_nocomp | cont150_comp |
|---|---:|---:|---:|
| clean-six 2x | +$1,324.15 / 6.954c / 638 fills | **+$1,430.28 / 7.711c / 603** | +$1,395.66 / 7.342c / 636 |
| clean-six 4x | +$1,021.47 / 7.745c / 367 | +$1,016.82 / 8.067c / 335 | +$1,011.50 / 7.735c / 370 |
| OOS 2x | +$380.50 / 8.692c / 169 | +$373.41 / 8.939c / 155 | +$359.95 / 8.433c / 171 |
| OOS 4x | +$300.83 / 10.574c / 97 | +$302.14 / 11.020c / 85 | +$296.50 / 10.503c / 99 |

`cont150_nocomp` clean-six 2x 增量 **+$106.13**，paired 95% CI
**[-$5.04, +$40.41]**，t=2.00，6/6 非负；但 4x 为 **-$4.66**，OOS 2x
**-$7.09**，OOS 4x 只有 **+$1.31**。`cont150_comp` clean-six 2x 增量
**+$71.51**，CI **[-$10.22, +$34.06]**，4x **-$9.97**、OOS 2x
**-$20.55**、OOS 4x **-$4.33**。两者都把单位 edge 提高约
0.3–0.8c，但绝对 P&L 在悲观队列/OOS 不成立；clean-six worst maxDD 均
保持 **$427.42** 不变。审计：nocomp **18/18**、comp **16/16**，
均 0 errors。

**决策：两条都只留 watchlist，不晋级、不启动前向臂、不改 PID 73832。**
旧 NO-continuation 线索正式收口：2x clean-six 的增量不能穿过 4x/OOS。
证据：`data/research/end_horizon/no_continuation_2026-10-28/`。

## 576. 目标 residual 稳健性、公开天气 walk-forward 与配对执行复核（2026-10-28）

这一轮直接回答两个问题：目标的 residual 是否是可复制的稳定 edge；外部
是否真的存在严格 walk-forward 为正的天气策略。新增
`scripts/target_residual_robustness.py`（4 个单测），从完整
`target_closed.jsonl` + `target_open.jsonl` 重建 23,465 个双边条件，按
matched shares 拆 pair lock / residual；推断只用 exact 0/1 结算的
22,970 个条件，并按 5,139 个 city-day event 聚类。

### 576.1 目标 residual 不是纯副产物，但也不是每月稳定

全样本：total **+$165,238**、pair lock **+$79,595**、residual
**+$85,643**。月度 pair lock 6/6 为正；residual 只有 4/6 月为正，
7 月为 **-$384**，8-10 月分别为 **+$18,083 / +$40,521 / +$26,136**。
最近 8 个 24h 活动窗则是 pair lock **+$1,409**、residual **-$113**、
total **+$1,296**，更接近“配对为主、residual 是副产物”。

按 YES 入场价带，residual 的正贡献主要来自 YES 0.20-0.70：
0.20-0.30 **+$20,547**、0.30-0.50 **+$45,015**、0.50-0.70
**+$26,332**；0.05-0.10 的 cheap YES 残腿为 **-$21,817**。这不是
“单腿默认归零所以无所谓”，而是目标在部分价格带选对了 YES；我们自己的
target-like YES 0.30-0.50 sleeve 已失败（clean-six 2x 少 $58.40，
OOS 2x/4x 少 $47.85 / $14.80）。

事件聚类 bootstrap 的 residual 95% CI 为
**[+$79,093, +$89,683]**，说明目标样本里 residual 不是纯噪声；但条件级
集中度很高：top 5% 条件贡献 **+$80,513 / +$84,372**，剔除后只剩
**+$3,860**。pair lock 的 top 5% 条件贡献 **+$52,093 / +$78,988**，
剔除后剩 **+$26,895**。因此 residual 是“目标已选择库存的事后归因”，
不能直接当作可迁移规则。

按 synthetic pair cost 拆，pair cost **>1.05** 的 5,006 个条件
total **-$5,312**、pair lock **-$27,070**、residual **+$21,758**；
1.00-1.05 的 5,095 个条件 total 只有 **+$2,961**、pair lock
**-$5,860**。也就是说，pair cost 超过 1 时 merge 本身已经是负的，
目标能把部分组做成正 total 靠的是 residual，不是 merge。**“多 merge
所以低风险”仍不成立。**

### 576.2 外部新增证据

- `abelianbee/isobar`：Kalshi 日高温 13 模型 walk-forward，6,977 笔
  **+4.8c/contract**、event-clustered **t=9.17**、7.9% ROC；冬季
  +7.6c、夏季 +2.2c。Polymarket 跨场馆 1,333 笔 **+2.9c / t=2.4**，
  但 16% 同 station/bucket 结算不同；作者明确是历史模拟、容量 modest。
  这是“天气 edge 可能存在”的强反例，但支持的是预测/信息处理，不是 merge。
- `newprojectspw/pulsearb`：4h、160 个 5 分钟加密窗口、20 shares/leg；
  双边都成交时 `pUp+pDown` 为 **1.05-1.25**，留下订单 **-$583.54**，
  100ms 收回 **-$31.87**（约 -95% adverse selection），pair lock 后
  111→64 pairs 且净额未改善。不是天气，但再次说明配对执行价和队列
  位置才是风险来源。

### 576.3 决策

- 主候选不变：**low85 at-cap 3c（`b250_atcap3c`）**。它是 NO favorite
  carry + 少量 at-cap completion，不是目标式 pair engine；merge 只占
  total 约 2.7%，收益主要来自结算。
- 不新增 merge-heavy、target-residual、YES 0.30-0.50 或 sell-exit 臂；
  不为了 merge 比例降低 edge；不改 PID 73832，不上真钱、不上杠杆。
- 后续若研究目标 residual，必须先找到 entry 时可观测、按 event 聚类、
  OOS 仍为正的特征；不能按事后赢家或 YES 价带反推。
- 当前仍等 72h/120h paper gate 和 2026-10-27 batch 自然结算；证据：
  `data/research/end_horizon/target_residual_robustness_2026-10-28/`、
  `data/research/end_horizon/external_views_2026-10-28.md` §20。

## 577. 目标自己的首腿 NO 价带：0.80-0.90 赚钱靠 residual，0.50-0.70 的 merge 不够（2026-10-28）

这一轮把目标的活动窗口按“首腿 side + 首腿价格”重新切开，回答一个更直接
的问题：目标自己在我们使用的 NO 0.80-0.90 价格带上，到底是 pair lock
赚钱，还是 residual/结算赚钱？新增 `scripts/target_no_favorite_band.py`
（3 个单测），输入是已审计的 `target_pair_selection_8w_2026-10-27.json`，
按 condition 去重，按 city-day event 做 bootstrap。证据：
`data/research/end_horizon/target_no_favorite_band_2026-10-28/`。

### 577.1 结果

| 首腿 band | n | paired | shares | total | edge | pair lock | residual | residual/sh | days+ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| NO 0.80-0.90 | 257 | 221 | 36,458 | **+$629.2** | **+1.73c** | **+$33.4** | **+$595.8** | +1.63c | 7/9 |
| NO 0.80-0.85 | 101 | 89 | 16,004 | +$177.9 | +1.11c | -$24.1 | +$201.9 | +1.26c | 7/9 |
| NO 0.85-0.90 | 156 | 132 | 20,454 | +$451.3 | +2.21c | +$57.5 | +$393.9 | +1.93c | 7/9 |
| NO 0.90-1.00 | 486 | 207 | 38,300 | **+$712.6** | +1.86c | **-$226.0** | **+$938.6** | +2.45c | 8/9 |
| NO 0.50-0.70 | 313 | 293 | 47,628 | **-$756.0** | **-1.59c** | **+$374.0** | **-$1,130.0** | -2.37c | 3/9 |
| NO 0.80-0.90 paired | 221 | 221 | 35,240 | +$610.2 | +1.73c | +$33.4 | +$576.7 | +1.64c | 7/9 |
| NO 0.80-0.90 unpaired | 36 | 0 | 1,218 | +$19.0 | +1.56c | $0.0 | +$19.0 | +1.56c | 6/8 |

事件聚类 bootstrap（10,000 次）：

| band | metric | observed | 95% CI | negative paths |
|---|---|---:|---:|---:|
| NO 0.80-0.90 | total | +$629.2 | [+$38.4, +$1,193.8] | 1.7% |
| NO 0.80-0.90 | residual | +$595.8 | [+$24.8, +$1,150.9] | 2.0% |
| NO 0.90-1.00 | total | +$712.6 | [+$340.0, +$1,084.1] | 0.0% |
| NO 0.90-1.00 | residual | +$938.6 | [+$422.0, +$1,652.0] | 0.0% |
| NO 0.50-0.70 | total | -$756.0 | [-$1,501.8, -$7.3] | 97.6% |
| NO 0.50-0.70 | residual | -$1,130.0 | [-$1,859.6, -$388.0] | 99.9% |

### 577.2 解读

- 目标自己的 **NO 0.80-0.90** 首腿是正 total，但 pair lock 只有
  **+$33.4**，residual **+$595.8**；这与我们的 low85 是同一类
  “NO favorite carry + 结算”，不是目标式 merge engine。paired 子集
  **+$610.2**、unpaired 只有 **+$19.0**，说明利润主要在“先有 NO、再补
  YES”的条件里，但补腿锁价本身不是主要金额来源。
- 在这 8 窗样本里，目标自己的 **NO 0.50-0.70** 首腿有正的 pair lock
  **+$374.0**，但 residual **-$1,130.0**，total **-$756.0**，9 天
  只有 3 天为正；残腿把锁利吃回去。全 24h 扩样见 §577.4，结论是
  **不是必亏，但单位 edge/稳定性明显更低**，仍不新增该配对臂。
- 目标 **NO 0.90-1.00** 的首腿也正，且 8/9 天为正；但 pair lock 是
  **-$226.0**，完全靠 residual **+$938.6**。这和之前 low90 扩带被否
  并不矛盾：绝对额高不等于单位 edge/尾部更好；我们的 q 仍保留
  0.80-0.95，不把 0.95-1.00 加回来。
- 这三组结果直接支持“像我们这样偏 edge/carry”而不是“为了 merge 比例
  去做 0.50-0.70 的配对”。但样本只有 8 个 24h 窗口，不能当因果证明；
  它只说明目标自己的成交也不支持 merge-heavy 中价带。

### 577.3 决策

- 不新增 NO 0.50-0.70 配对臂、不新增 NO 0.90-1.00 sleeve、不把
  low90 扩带重新打开。
- 主候选保持 **low85 at-cap 3c（`b250_atcap3c`）**；它的方向与目标
  自己 NO 0.80-0.90 的盈利半边一致，但我们的 maker 执行、补腿和
  结算覆盖仍需前向 fills 验证。
- 当前仍 **NO-GO，不上真钱、不上杠杆，不改 PID 73832**。证据：
  `data/research/end_horizon/target_no_favorite_band_2026-10-28/`。

### 577.4 全 24h 窗口补样：0.50-0.70 不是必亏，但单位 edge 明显更低

8 窗样本只有 2,447 个条件，0.50-0.70 的负 total 不能直接外推。把同一
首腿定义扩展到全部 **65 个 `*_24h.jsonl`** 活动窗（按 activity row 去重，
按 condition 聚合，exact 0/1 结算），得到 21,519 个可定位首腿、5,030 个
city-day event：

| 首腿 band | n | paired | total | edge | pair lock | residual | 月正 | 事件 CI 95% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| NO 0.80-0.90 | 2,772 | 1,432 | **+$4,537.3** | **+1.706c** | +$144.1 | +$4,393.2 | **6/6** | [+$2,314.6, +$6,640.0] |
| NO 0.80-0.85 | 1,243 | 671 | +$442.9 | +0.354c | +$8.6 | +$434.4 | 4/6 | [-$1,301.7, +$2,112.1] |
| NO 0.85-0.90 | 1,529 | 761 | **+$4,094.4** | **+2.904c** | +$135.5 | +$3,958.8 | **6/6** | [+$2,825.8, +$5,356.3] |
| NO 0.90-1.00 | 4,821 | 1,147 | +$3,995.0 | +1.495c | -$435.2 | +$4,430.2 | 5/5 | [+$2,229.2, +$5,649.8] |
| NO 0.50-0.70 | 3,066 | 2,101 | **+$2,381.4** | **+0.725c** | **+$2,273.0** | +$108.4 | 5/6 | [-$302.1, +$5,043.3] |
| NO 0.80-0.90 paired | 1,432 | 1,432 | +$2,176.3 | +1.047c | +$144.1 | +$2,032.2 | 4/5 | [+$448.1, +$3,884.0] |
| NO 0.80-0.90 unpaired | 1,340 | 0 | **+$2,360.9** | **+4.061c** | $0.0 | +$2,360.9 | 6/6 | [+$1,066.3, +$3,581.7] |

全部首腿行的合计为 total **+$19,321.766**、pair lock **+$8,861.043**、
residual **+$10,460.723**，与 `target_activity_econ.py` 的 canonical
总账逐项一致；这也验证了首腿切分没有改变原始条件级 P&L。

关键更正：

- **0.50-0.70 不是“必然亏损”**：全样本 total **+$2,381 / 0.725c**，
  pair lock **+$2,273**，residual 只有 **+$108**；5/6 月为正，但事件
  bootstrap 95% CI **[-$302, +$5,043]** 跨零，residual CI 也跨零。
  这是“低单位 edge、靠 pair lock 和少数月份”的结构，不是稳定高收益。
- **0.80-0.85 本身不强**：全样本只有 **+0.354c**，4/6 月正，CI 跨零；
  真正强的是 **0.85-0.90**（+2.904c、6/6 月正、CI 全正）。我们的 q
  sleeve 覆盖 0.85-0.90，low sleeve 的 0.80-0.85 不能单独被目标数据
  证明是强带。
- **未配对 NO 0.80-0.90 的单位 edge 最高**：+4.061c、6/6 月正；
  配对的同带只有 +1.047c。配对/补腿消耗了 leg edge；这正是我们
  at-cap completion 只占约 2.7%、而不是把 merge 比例做高的原因。
- 目标 leg-level sleeve prior（`target_sleeve_prior_expanded_2026-10-25`）
  更高：low 0.80-0.85/24-48h **+9.61c、6/6 月**；q 0.85-0.90/3-12h
  **+12.31c、4 个月全正**。leg-level 与 condition-level 的差额，就是
  YES 补腿、pair lock 和库存管理的成本；不能把 leg-level edge 当成
  merge 策略收益。注意这两个数是 **clean single-leg NO 的逐笔 prior**，
  不是配对条件 P&L；和上表的 condition-level 不能直接混算。

**决策不变：** 主候选仍是 low85 at-cap 3c；不新增 0.50-0.70 配对臂、
不新增 0.90-1.00 sleeve、不重新打开 low90 扩带。目标自己的数据支持
“edge/未配对 carry 的单位收益更高，配对是成本而不是免费收益”；但
0.50-0.70 配对在完成率高时可以做成正 total，所以不能再写成“必亏”。
证据：`data/research/end_horizon/target_activity_band_2026-10-28/`。

## 578. Parity 工具的 profile 误用修正：`--profile b` 不能检查 atcap 状态（2026-10-28）

对运行中的 atcap paper 做只读 parity 刷新时，最初沿用了
`refresh_paper_live_parity.py --profile b`。`b` 是 **s150** profile，而
当前 paper 是 **b250_atcap3c（low 250）**，所以预览报出 36 行计划对 41 行
实际、10 extra / 5 missing。这不是 paper 漂移，而是检查工具选错了
profile；错误的快照已删除，不能当 parity 证据。

修正：

- `refresh_paper_live_parity.py` 现在从 `--state-dir` 反查
  `live_combined.PAPER_STATES` 自动推断 profile；
- 如果显式传入的 profile 与 state dir 不一致，脚本直接拒绝，不再生成
  看似成功的错误快照；
- 新增 `scripts/test_refresh_paper_live_parity.py`，覆盖自动推断、显式
  mismatch 拒绝和未知 state 需要显式 profile。

用自动推断重新刷新 atcap paper（PID 73832，cycle 1968）：

- profile **b250_atcap3c**、paper **103 fills / 36 positions**；
- quote plan **41/41 rows exact、41/41 kept exact**，`off_grid=0`、
  `undersized=0`、`price_snapped=0`，budget/event cap 通过；
- `audit_fills` **103 checked / 0 violations / 0 pair-cap / 0 fill-size /
  0 stale-condition**；89 笔只能验证 print provenance；
- config v2 / queue_mult 2.0 / frozen profile OK；120h gate 和
  settlement coverage 仍未过，仍 **NO-GO，不上真钱**。

证据：`data/research/end_horizon/paper_live_parity_atcap_2026-10-28_1755CST.json`。

## 579. 双边 merge-first edge ladder：0c 小仓微弱正，放大后裸腿亏损（2026-10-28）

上一轮 merge-first 只用 low sleeve 报 NO。为排除“只测了单边”的质疑，
本轮用已审计的 target-like 双边配对引擎，先 0 edge + pair cap 1.00，
再逐级加 edge。基准必须先复现：不加 `--hedge-yes` 的 b15 2c 只有
413 fills / +$200.36；加上后精确复现旧审计的 420 fills /
$1,862.5591 buy / +$193.91199 total。前者隔离到 `_diag_pre_hedge/`。

clean-six、size20、2x FIFO：

| edge | fills | total | edge/share | merge | residual | 正窗 | maxDD |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0c | 3,089 | **+$51.29** | 0.199c | +$125.57 | -$74.28 | **4/6** | $118.95 |
| 1c | 2,922 | +$34.65 | 0.142c | +$143.02 | -$108.37 | 3/6 | $116.86 |
| 2c | 2,468 | +$31.94 | 0.153c | +$128.83 | -$96.88 | 3/6 | $83.84 |
| 3c | 1,799 | **+$145.04** | **0.952c** | +$72.38 | +$72.66 | 3/6 | **$73.94** |

结论不是“0c 必亏”：双边 0c 在小仓是微弱的正收益。但单位 edge 只有
0.199c，4/6 正窗；加到 3c 才到 0.952c，仍只有主候选
**+$1,322.50 / 6.939c / 5/6** 的约 11%，且只有 3/6 正窗。

更关键的是 size 放大不能救 0c。b15 从 size20 +$66、size250 +$280，
但 merge/buy 从 21.1% 降到 12.4%；clean-six size250 结果为
**-$1,364.33（2/6 正，maxDD $655.11，merge +$156.22，residual
-$1,520.56，merge/buy 11.36%）**。b20/b21 分别 -$654/-$638，放大的是
裸腿方向性风险，不是 pair lock。3c 在 size20 是最好点，size 加到
50/100/250 的 b15 反而为 +$130/+$87/+$40，也没有规模优势。

**决策：关闭双边零 edge pair engine 及 size 放大方向；主候选仍为
`b250_atcap3c`，不改参数、不重启 PID 73832、不上真钱。** 30 个新
payload 全部通过 `audit_replay.py`（30/30，0 errors）。证据：
`data/research/end_horizon/pair_engine_ladder_2026-10-28/`。

## 580. q 0.90–0.95 高价带：目标仍正，我们只得到效率型/低回撤变体（2026-10-28）

### 580.1 目标数据必须用结算值，不用 realizedPnl

刷新后的 `target_closed_2026-10-28.jsonl` 有 64,970 行；旧快照 58,678 行，
新增 7,578 行。 但 closed leg 的 `realizedPnl` 可以包含
MERGE/CONVERSION 现金，不能直接当作单腿结算 edge。 正确口径是
clean single-leg NO（closed book 只有 NO，且 condition 不在最后一次完整
open 快照里），并要求 `curPrice` 严格为 0/1：

| 近端 clean NO band（endDate>=10-20） | 行数 | 股数 | 结算 P&L | edge |
|---|---:|---:|---:|---:|
| 0.80–0.90 | 59 | 3,536.79 | +$509.65 | +14.410c |
| 0.90–0.92 | 24 | 1,480.62 | +$131.25 | +8.865c |
| 0.92–0.95 | 39 | 2,602.27 | +$162.65 | **+6.250c** |
| 0.90–0.95 | 63 | 4,082.89 | +$293.90 | **+7.198c** |
| 0.95–1.00 | 89 | 3,398.56 | +$113.76 | +3.347c |

新增 delta 的 0.90–0.95 是 **58 行 / 3,751.45 股 / +$272.82 /
+7.273c**，0.92–0.95 为 **+6.240c**。 因此不能声称目标的高价带已经转负；
刷新后的 open 文件不完整，这个结果是描述性的，不能当终身总账。

### 580.2 当前 tape 的单变量结果

其余参数完全保持 `b250_atcap3c`；只改 `q_max_leg`。 clean-six 2x：

| 变体 | fills | buy$ | total | edge/share | merge$ | settle$ | 正窗 | maxDD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 基线 0.95 | 640 | $15,303.45 | **+$1,322.50** | 6.939c | +$37.04 | +$1,285.47 | 5/6 | $427.42 |
| 0.92 | 496 | $14,853.31 | **+$1,322.55** | **7.177c** | +$35.27 | +$1,287.28 | 5/6 | $427.06 |
| 0.90 | 401 | $13,305.70 | +$1,211.99 | **7.332c** | +$31.27 | +$1,180.72 | 5/6 | **$320.16** |

4x：0.92 为 **+$1,016.74 / 7.867c / 6-of-6**，基线
**+$1,021.12 / 7.742c / 6-of-6**；0.90 为 +$919.16 / 7.902c /
5-of-6 / maxDD $294.51。 OOS b22+b23：0.92 2x/4x **+$406.12 /
+$315.02**，基线 **+$380.50 / +$300.83**；0.90 为 +$376.75 /
+$293.41。 0.92 的总收益基本打平，但少约 22% fills、单位 edge 略升；
0.90 是明显的低回撤换低收益，不是免费升级。

### 580.3 语义陷阱与数据隔离

- `q_tail_size=0` 不是去掉尾部：tail 是一个 5 股上限，清零后 67 股
  premium 会进入 0.92–0.95，buy cost 反而升到 $17,215，total 降到
  +$1,289.76，已否决。
- b24（10-24→25）第一次只有 **26–33% settlement coverage**；随后从
  Gamma 补齐 **13 个 closedTime**（最晚 10/27 04:24Z），用
  `2026-10-28T12:00:00Z` 合法 cutoff 重跑，三个变体 coverage 全为
  **1.0**。b24 2x：基线 **-$105.96**、0.92 **-$84.05**、0.90
  **-$86.13**；qmax92 少亏，但这仍是策略的真实负 OOS 日，不能并入
  b22+b23 的正 OOS 聚合。
- 38 个正式 clean-six/OOS payload 加 3 个补全 b24 payload，全部通过
  `audit_replay.py`：**41/41，0 errors**；首次不完整 b24 仅保留作
  provenance，不作为收益证据。

**决策：主候选保持 `b250_atcap3c`，不改 q_max_leg、不重启 PID 73832。
0.92 只作为 120h 后的换手效率 watchlist；0.90 只作为低回撤对照。**
证据：`data/research/end_horizon/q_premium_2026-10-28/`。

## 581. 真 merge-primary：先 0c 跑通 merge，再加 edge；并修复 completion 顺序（2026-10-28）

### 581.1 顺序 bug

旧 `complete_naked` 在回放中先处理 `[t, t+cycle)` 的 maker prints，再以
`ts=t` 执行补腿。这既可能使用同周期刚成交的库存，也会让补腿时间戳早于
它依赖的 maker fill，审计按时间重建时出现配对越界/成本差异。

修复后顺序与 live 一致：**merge 旧库存 → 在 t 的盘口补腿 → merge 补腿
batch → 处理本周期 maker prints → 再 merge → mark**。`audit_replay.py`
同步修复：completion batch 作为一个瞬时库存峰值，补腿后先 merge 再检查
后续 maker fill；权益曲线也按 completion 先、maker 后重建。旧 payload
隔离在 `data/research/_quarantine_2026-10-28/`，不作证据。

### 581.2 结果

双边报价 + 被动 YES hedge + 对手盘 taker 补腿，clean-six 2x、size20。
下表同时给出 no-fee 和扣天气 taker fee 后的结果：

| edge | total no-fee | taker fee | net after fee | net edge | merge P&L | residual P&L | merge/buy | 正窗 | maxDD |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0c | -$26.36 | -$167.31 | **-$193.67** | **-0.234c** | +$26.61 | -$52.98 | **48.6%** | 2/6 | $48.81 |
| 1c | -$237.35 | -$37.44 | -$274.80 | -0.768c | +$227.64 | -$465.00 | 32.4% | 2/6 | $190.61 |
| **2c** | **+$124.34** | **-$30.28** | **+$94.06** | **0.316c** | +$266.10 | -$141.76 | 29.4% | **4/6** | **$91.75** |
| 3c | -$73.46 | -$16.43 | -$89.88 | -0.439c | +$198.52 | -$271.98 | 24.8% | 3/6 | $96.40 |

0c 把 **48.6%** 的买入股数配成 merge、回收 **97.2%** 买入额，但平均
pair cost 约 $1.00，merge 只是在回收本金；残腿结算 -$52.98 使其净亏。
2c 是唯一正聚合点，但费后 95% 均值 CI **[-$59.82,+$91.17]**、与 0c 的
配对差 CI **[-$63.34,+$113.58]** 都跨零，不是稳定 alpha。

4x FIFO 2c 费后：**+$40.34 / 0.219c / 3-of-6 / maxDD $74.40**。b15 size
5/20/50/100/250 费后：+$31.96/+$73.10/+$25.95/+$11.07/-$68.90；size20
最佳，放大只放大残腿风险。OOS b22 干净 **+$87.08 / 2.256c**；b23
覆盖 79.6%、未决 $234.24，严格下界 **-$176.96**，不能算通过。

### 581.3 对比与决策

主候选 `b250_atcap3c` 2x：**+$1,322.50 / 6.939c / 5-of-6 / ROI 8.642% /
maxDD $427.42**。merge-primary 2c 费后：**+$94.06 / 0.316c / 4-of-6 /
ROI 0.593% / maxDD $91.75**。merge 的低回撤是真的，但单位 edge 只有
约 5%、总收益约 7%；4x 下同样远低于主候选。

**决策：不晋级 merge-primary，不改 `b250_atcap3c`，不重启 PID 73832，
不上真钱。** 41/41 payload 独立审计 0 errors；全量测试 681 passed。
同一 completion-order 修复也把 cheap-YES taker 实验的费用后最好结果从
旧的 +$4.39 降到 **+$1.42 / 0.034c**，方向不变但余量更薄；旧 payload
已隔离。证据：`cheap_yes_execution_2026-10-28/`。
证据：`data/research/end_horizon/merge_primary_2026-10-28/`。


## 582. 2026-10-29 回测口径校正与数据采集 fail-closed

### 582.1 最新 5K 回测数字

以 `tickfix_2026-10-28/current` 的冻结 tape 重放为准（16/16 payload
审计，0 errors），主候选 `b250_atcap3c`：

| scope | queue | total | edge | fills | positive | worst last-mid DD |
|---|---:|---:|---:|---:|---:|---:|
| clean-six | 2x | +$1,322.50 | 6.939c | 640 | 5/6 | $427.42 |
| clean-six | 4x | +$1,021.12 | 7.742c | 365 | 6/6 | $386.85 |
| OOS b22+b23 | 2x | +$380.50 | 8.692c | 169 | 2/2 | $130.49 |
| OOS b22+b23 | 4x | +$300.83 | 10.574c | 97 | 2/2 | $117.87 |

low-only s250 2x：clean-six **+$1,035.84 / 10.716c / 6-of-6 /
$187.64**；九窗 **+$1,379.30 / 10.591c / 9-of-9 / $189.90**。
combined 九窗 2x **+$1,597.05 / 6.262c / 7-of-9 / $465.14**，
4x **+$1,250.69 / 7.057c / 8-of-9 / $421.05**。b24 OOS 仍是
combined 的负窗：2x **-$105.96**、4x **-$71.26**；low-only b24
2x/4x 分别为 **+$161.17 / +$153.71**。

### 582.2 口径修正

- `strict_coverage_2026-10-29` 的 combined 旧值混用了 **7.5K** 回放；
  已改为与 low-only 同为 **5K** 的 tickfix current：strict5 2x
  **+$1,012.84 / 6.278c / 4-of-5**，strict4 2x
  **+$621.42 / 4.746c / 3-of-4**；strict5/4 4x 为
  **+$825.19 / 7.251c** 和 **+$648.84 / 6.434c**。
- `realized_drawdown` 的 combined 2x 旧总收益是 tickfix 前的
  **+$1,598.69**；同口径重算为 **+$1,597.05 / merge +$45.65 /
  settle +$1,551.40**，worst-window realized maxDD 仍为
  **$299.00 / 5.98%**。combined 4x 重算为 **+$1,250.69**，
  worst-window realized maxDD **$247.95 / 4.96%**。
- `sleeve_isolation` 的 b15 s250 edge 旧值 10.72c 是串行；按
  `total=228.2439 / buy_sh=1487.6359` 应为 **15.343c**。s300 的
  clean-six maxDD **$197.72** 高于 s250 的 **$187.64**，不能写成
  低回撤优势。
- 600s fresh-book coverage 的可复现值为 b15 **98.4%**、b16
  **96.2%**、b19 **100%**、b20 **91.9%**、b21 **99.1%**；strict
  选窗结果不变，但 README 不再把它们写成 100%。

### 582.3 代码与运行态

- `recorder.snap_books()` 现要求完整 book fetch（`strict=True`），并对
  返回 token 集合做完整性检查；不完整时抛错、绝不写入残缺 snapshot。
  已到期但仍在 universe 中等待结算的 bucket 不参与 book 完整性要求。
- `fill_audit` 现按时间顺序递减 interval 的 `ahead`；此前用 state 的
  最终队列深度回放早期 print，会把正确的零成交误报为“有 print 无 fill”。
  `process_prints` 也改为：已映射但当时没有 time-eligible interval 的 late
  print 进入 pending，等 quote 出现后重试，而不是永久标记 processed。
  `fill_audit --window 600` 为 **flagged: none**；2h 窗口仍保留修复前的
  历史漏单，不能回填。
- 回归：**1112 passed**；compileall、preflight shell syntax、diff check
  均通过。`final_audit --symmetric-only` 沙箱当前为 4 项：120h 未到期、
  `fills`（2h 窗口仍包含修复前的历史漏单）、sandbox supervision、
  sandbox CLOB；`fill_audit --window 600` 已为 flagged: none。非沙箱最终
  审计仍因审批超时未完成，不能把外部 supervision/CLOB 写成已验证 PASS。
- 2026-10-29 23:1x recorder 已受控重启到最新代码；23:20/23:23 已写入
  **774/773** 个完整 bucket。proxy/CLOB 仍有间歇超时，strict 模式会
  拒绝残缺 books，后续快照需等待下一次完整抓取。

**决策不变：NO-GO。** low-only 是风险优先候选，combined 是绝对收益
候选；历史回放不是前向证据，不上真钱、不上杠杆、不降低 120h/30d 门槛。


## 583. 2026-10-30 00:xx CST recorder 空盘口根因、滚动重启与最终审计

### 583.1 `188/200` 的真实来源

反复出现的 `book snapshot incomplete: 188/200 tokens returned` 不是天气
主 tape 的截断，而是 **non-weather extra feed**：该 feed 恰好 100 个
market / 200 个 token。对 12 个缺失 token 逐个请求 CLOB `/books`，全部
返回合法空数组 `[]`；同一时段天气主 feed 持续成功写入 **849-850** 个
bucket。把 extra 的失败误归因于主 feed 会掩盖真实的数据完整性状态。

### 583.2 修复

- `recorder.snap_books()` 对缺失 token 先做一次小批量重试；仅
  non-weather 调用启用 `allow_empty=True`，并对每个仍缺失 token 做
  单 token 验证。只有请求成功且返回空 book 才接受为空；non-object、
  foreign token 或其他不匹配响应仍 fail-closed。天气主 feed 保持严格
  完整性要求。
- 主/extra 快照异常已解耦：extra 失败只记录 `non-weather err`，不再让
  已经成功的主 snapshot 在日志里显示成 `book err`。
- 新增 recorder CLI 预算/并发参数：主 feed 默认 **90s/8 workers**，
  extra feed 默认 **60s/4 workers**。初次抓取、缺失重试和逐 token 验证
  共享一个 monotonic snapshot deadline；盘口行使用 snapshot 开始时间，
  避免把早期 fetch 标成结束时的新鲜数据。受控重启后 00:40 快照为
  **841** 个可报价主 bucket + **280** 个 sidecar tombstone，以及
  **94** 个 non-weather bucket + **6** 个 extra sidecar tombstone
  （合计 12 个空 token）。
- confirmed-empty 或返回但无可用 top-of-book 的条件写 `empty=True`
  sidecar tombstone：主 feed 写 `data/tape/books_empty.jsonl`，extra 写
  `data/tape/nonweather_books_empty.jsonl`。主 `books.jsonl` 仍保持纯数值
  schema，既有回测/研究 reader 不受影响；`shadow.tail_book_rows()` 用独立
  offset 合并 sidecar，`shadow.latest_books()` 清旧报价，较旧正常行不能
  复活，较新正常行可以恢复。旧代码未托管 q25 研究臂在首个 main tombstone
  上按预期崩溃，已重启到 sidecar-aware 代码并继续推进。
- 现有 tombstone 已从共享 tape 原子迁移到 sidecar：主 `books.jsonl`
  **1,697** 行、extra **48** 行；迁移后主/extra tape 校验均为 0 个
  `empty`、0 个 malformed，sidecar 行数与迁移计数一致。临时 pre-migration
  backup 验证后已删除，主 tape 恢复纯数值 schema。

### 583.3 运行态与审计

- 42 个活跃 paper/shadow 臂逐个优雅重启，加载 late-print pending 修复；
  重启前后 state/WAL 摘要已保存，所有进程 `is_daemon=true`，关键候选
  cycle 继续推进。`pending_prints` 现在会在无 time-eligible interval 时
  保留并重试，不再永久标记 processed。
- 非沙箱 `verdict_preflight.py`：**READY**；supervision、ledger、tape
  freshness、prereg、markers、CLOB、disk 全部通过。
- 非沙箱 `final_audit.py --symmetric-only`：除 **120h forward gate 未到期**
  外全部 PASS；fills 15 arms covered/uncovered=0，B fill replay 265 fills/
  0 violations，arms 51 OK。
- `fill_audit.py --window 7200`：**flagged: none**。此前修复前的历史漏单
  已滑出 2h 窗口，没有伪造或回填历史 fill。
- 全量回归 **1127 passed**；compileall、`bash -n deploy/preflight.sh`、
  `git diff --check` 通过。
- `gate_watch` 在 2026-10-30 01:04 CST 评估 `shadow_low24_48_8085_8095`
  的 120h gate：**FAIL:realeqcovunit**，408 fills、-1.77c、coverage
  85.3%、realized -$87.19、eq_mkt -$217.53。fail marker/report 保留，
  不晋级、不删除；它不是 b250/lowonly/cap1000 目标 profile。

### 583.4 仍未闭合

- b250 120h gate：**2026-11-01 23:26:42 CST**；lowonly：
  **2026-11-03 00:09:56 CST**；cap1000：**2026-11-03 01:41:30 CST**。
- live fill parity 尚无真实 live fills 证据；Task 5 仍缺
  `PRIVATE_KEY` / `POLY_FUNDER` 和人工授权。
- 架构性残余继续显式保留：Python 扫描线程不可安全强杀、METAR 失败回退
  forecast、tape 无稳定 trade/transaction id、SDK 私有 API 漂移、共享
  钱包人工操作、API 可见性滞后和链上最终性无法本地完全证明。

**决策不变：NO-GO。** 继续 paper/shadow，不上真钱、不上杠杆、不降低
120h/30d/coverage/acceptance/maxDD 门槛；不 push。

证据：`data/research/end_horizon/runtime_closeout_2026-10-30/README.md`。


## 584. Sidecar 全链路、commit receipt 与重启代际审计（2026-10-30 02:3x CST）

### 584.1 读取器与提交顺序

主 `books.jsonl` 保持纯数值 schema；空/不可报价快照只写
`books_empty.jsonl`（extra 为 `nonweather_books_empty.jsonl`）。新增
`scripts/book_tape.py` 作为统一时间序 reader，并补齐全部实际读取路径：

- 成交/回放：`fill_model`、`pair_shadow_replay`、
  `combined_historical_replay`、`basket_replay`、`pair_maker_backtest`、
  `backtest_fillmix`、`queue_check`、`queue_replay`。
- 估值/研究：`equity_curve`、`arm_net`、`drawdown_attribution`、
  `build_mid_hist`、`low_band_queue_lower`、`adverse_selection`、
  `edge_ledger`、`ensemble_forecast`、`ensemble_maker`、band 系列、
  `model_vs_market`、`fav_band_carry`、`fav_carry_taker`、
  `target_pair_selection`。
- 审计/扫描：`audit_replay`、`tape_coverage`、`target_execution`、
  `target_depth_edge`、`event_arb_scan`、`highmid_baseline`。

统一语义是：tombstone 表示“从该时刻起无可用盘口”，查询不得跨过它回退到
旧报价；tombstone 之后出现的新数值行可以恢复报价。无 sidecar 的历史冻结
tape 保持原查询结果。自定义 books 文件在未显式给 sidecar 时按文件名推导，
不再误配默认天气 sidecar。

recorder 原先把 normal 与 tombstone 交错写、且先 flush 主 tape。现在改为：

1. 全量 fetch/retry/empty probe 成功后才开始发布；
2. 先写 tombstone sidecar，flush + fsync；
3. 再写 normal 主 tape，flush + fsync；
4. 最后原子写 `books_commit.json` 回执（行数、expected_conditions、前后
   文件大小、snapshot/commit 时间）。

sidecar 或主 tape 持久化失败会抛 `BookCommitError`，recorder 退出而不是
继续伪成功。watchdog 校验回执，不再只依赖 books mtime；无 tombstone 的
snapshot 也会刷新 sidecar 心跳。主/extra 的 commit receipt 均已实际生成。

### 584.2 重启代际与 fill audit

43 个 shadow（42 个 watchdog 托管 + 独立 q25）重启后都持久化
`generation_started`。`fill_audit` 只在本次代际覆盖不足 15 分钟且零成交时
报 `WARMUP`；超过 15 分钟仍按原规则 FLAG。这样重启后的 1–2 笔小样本不会
制造假“零成交 bug”，也不会把真实零成交永久掩盖。另修复
`count_expected()` 修改调用方 interval 的副作用，重复审计结果现在稳定。

同时补齐 `_books_last` 的直接消费方：`combined_live_preview` 不再把
tombstone 传给报价引擎；`rewards_yield` / `reward_watch` 只对正常数值
book 计算奖励；`preregister_settle`、`carry_gate`、`arms_readout` 也显式
把 tombstone 视为“无 book”。新增 `test_book_consumers_state.py` 锁定
“清除后不回退、后续正常行可恢复”的语义，并用真实 state 复现和修复了
preview `KeyError: yes_bid` 与 rewards `KeyError: yes_bid`。

`audit_active_data` 同步审计主 tape 与两个 sidecar；主 tape 出现
`empty=True` 会直接计为 schema 违规。最近一次结果为：

- 主 books：**7,272,015** 行，0 empty / 0 bad / 0 crossed / 0 duplicate；
- 主 sidecar：**14,376** 行，0 bad / 0 duplicate；
- extra books：**496,611** 行；extra sidecar：**294** 行；
- 四路均无 bad JSON、schema 错误或重复 condition/ts。

### 584.3 当前审计与运行态

- 非沙箱 `verdict_preflight.py`：**READY**。
- `fill_audit.py --window 7200`：最新复核 **flagged: none**，目标臂为
  `ok`；一次早先扫描命中 state 更新窗口，同窗口复核已清除。
- 非沙箱 `final_audit.py --symmetric-only`：除 **120h forward gate 未到期**
  外全部 PASS；fills 15 arms covered/uncovered=0，B replay 265 fills /
  0 violations，arms 51 OK。
- 全量回归 **1181 passed in 90.09s**；compileall、preflight shell syntax、
  diff check 通过。
- watchdog **90073**、recorder **91992**；43 个 shadow 全部有 generation
  与 sidecar offset，heartbeat 最大约 62s。
- 额外 120h gate：`shadow_low24_48_8085_8095` 为 408 fills / -1.77c /
  coverage 85.3%；`shadow_low24_48_8085_h2_8095` 为 230 fills / -7.43c /
  coverage 86.3% / realized -$158.93；`shadow_low24_48_8085_h2_s30_8095`
  为 222 fills / -6.48c / coverage 86.8% / realized -$238.64；
  `shadow_low24_48_8085_h2_s100_8095` 为 228 fills / -11.65c /
  coverage 88.7% / realized -$707.71；均
  `FAIL:realeqcovunit`，marker/report 保留，不晋级、不删除。

### 584.4 仍未闭合

b250 120h **2026-11-01 23:26:42 CST**、lowonly **2026-11-03
00:09:56 CST**、cap1000 **2026-11-03 01:41:30 CST**；live fill parity
仍无真实成交样本，Task 5 仍缺 `PRIVATE_KEY` / `POLY_FUNDER` 与人工授权。

**决策不变：NO-GO。** 继续 paper/shadow，不上真钱、不上杠杆、不降低
120h/30d/coverage/acceptance/maxDD 门槛；不 push。

## 585. 前向全失败归因：历史正收益不可当作可成交证据；recorder 空盘口卡死已修复（2026-10-30 11:1x CST）

### 585.1 终结 gate 状态

截至 **2026-10-30 11:04:56 CST**，h12 terminal gate 为
**25 FAIL / 0 PASS**。第 25 个到期臂
`shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095` 为
476 fills / **-3.97c** / realized **-$489.42** / eq_mkt
**-$1,491.19** / coverage 92.7%，`FAIL:realeqcovunit`。前 24 个终结臂的
完整审计快照在
`data/research/end_horizon/forward_failure_forensics_2026-10-30/`：
23/24 realized < 0、**24/24 eq_mkt < 0、24/24 unit edge < 3.83c**；
16/24 还低于 95% coverage。

这不是 24 个独立策略测试：它们共享 392 个已结算条件，只对应 233 个
city-date 事件；同族 event-set 的 median Jaccard 为 0.54–0.81。失败在
不同 sleeve/参数上高度相关。

### 585.2 为什么历史回测普遍为正

**第一层：历史 headline 不是可执行成交证明。** 历史路径是 tape print
穿透虚拟 bid，只扣 quote-time 的 top-touch depth；没有 exchange order
lifecycle、真实 FIFO 前序撤单/加入、post-only 拒绝、partial fill 或
confirmed trade。`low_band_queue_lower.py` 自己声明是 capacity bound，
不是 fill replay。

**第二层：历史正收益对 arrival proof 很敏感。** 用同一冻结 tape、
同一 b250 配置，只把历史 clean-six 改为 `--require-arrival-proof`：

| scope | 原 headline | proof-only | fills |
|---|---:|---:|---:|
| clean-six 2x | **+$1,322.50** | **-$49.66** | 640 → 113 |
| all-eight 2x | **+$1,703.01** | **+$102.81** | 809 → 153 |
| OOS b22+b23 | **+$380.50** | **+$152.47** | 169 → 40 |

这不能证明被丢掉的每一笔 print 都不可见，但它证明历史强正结果依赖
大量没有独立实时到达证据的 gt-only fills。历史值只能当上限，不能当
前向对照的干净真值。此前的 paper-arrival filter 只排除“已证明迟到”的
print；`require-arrival-proof` 要求正向证明，结论因此差很多。

**第三层：历史与 forward 的结算/mark 口径不同。** 历史 prereg 常把
后续 48h/72h 结算都算入；forward gate 冻结在 120h。同一组 B fills 的
实现在 exact cutoff 为 total **-$388.68**，+48h 为 +$1,015.40，+72h
为 +$1,168.96。结算窗口本身就能翻转符号。不过高 coverage 的 forward
臂也普遍亏钱，所以结算延迟只是原因之一。

**第四层：前向成交选择是明显逆向选择。** 低带成交时模型给的
P(NO) 约 83%，但实际胜率随 size 上升而下降：

| low24 h2 | model P(NO) | realized NO wins | avg entry | forward edge |
|---|---:|---:|---:|---:|
| size 20 base | 82.8% | 75.6% | 0.818 | -1.77c |
| size 30 | 83.2% | 70.2% | 0.821 | -6.48c |
| size 100 | 83.5% | 65.4% | 0.820 | -9.22c |

size100 的亏损条件平均成交 41.8 股，赢的条件只有 34.7 股；被打到的
成交更大、更差。按成交时 `q_pyes` 做仅诊断的反事实拆分：价格不高于
模型 NO fair value 的成交多数为正（q8590 **+5.45c**；low s100
**+0.48c**），高于 fair value 的成交为 q8590 **-17.69c**、low s100
**-23.29c**。这不是已验证的新 gate，但说明“为了 pair 成交而报在
fair value 之上”是主要亏损来源。

**第五层：高胜率、负偏度和共同尾部。** 前 24 臂的 event 胜率为
74–86%，但平均赢事件只有平均输事件的 0.09–0.27 倍；剔除 top-3
输事件后 18/24 变正。q8590 有 49 个正事件、16 个负事件，正事件总
PnL +$748.11，负事件总 -$1,457.82；top-5 亏损 **-$1,013.38**，相当于
全部正事件的 135.5%。Munich 10/29、Tel Aviv 10/29、Amsterdam 10/27、
Guangzhou 10/28、NYC 10/27 等尾部共同打穿多个变体。0.90–0.95 NO
在所有交易过它的 20 个臂中均为负。

**第六层：参数搜索/有利窗口。** watchdog 配置有 115 个命名 shadow；
research JSON 至少有 76 个不同配置签名和 43 个 strategy prereg。
一组 curated 的 120 个研究结果单元中 96.7% 为正、median edge 4.34c；
这更像同一有利 6–8 天窗口的多种表达，而不是 120 个独立发现。多个
“OOS”只有 10–27 fills 或极端集中：q8090 的 10-13 检查 top-5 event 占
98.72%。保守地看，历史 headline 至少应扣 30–50% 的 selection/winner's
curse，不能直接拿来和 forward 比。

### 585.3 同窗 replay 证实前向亏损不是 paper 记账假象

用当前 `combined_historical_replay.py`、同一参数重放已经失败的
q8590 5 天窗口：

| 口径 | paper forward | 同窗 replay |
|---|---:|---:|
| fills | 311 | 290 |
| buy | $8,694 | $7,892 |
| realized | -$709.80 | -$664.05 |
| edge | -6.65c | **-6.79c** |
| coverage | 89.2% | 93.3% |

replay 同样亏钱，排除了“paper 账本单独坏了”的主要解释。真实 live
仍没有 account-confirmed fills，因此 live execution 仍未被证明；但
120h paper 的负经济结果本身是真的。

### 585.4 账本与数据审计

`ledger_audit.py` 对 34 个官方前向臂：0 real mismatch、0 stale replay、
0 bad event；5 个 h12 s4j 臂有 17 个 duplicate fill groups，最大影响约
$5.85，不改变判断。`audit_active_data.py` 扫描 main books
**7,433,835** 行、sidecar/extra/交易/结算均 0 bad；`fill_audit --window
7200` 为 **flagged: none**。

历史/前向仍有运行态 caveat：旧 combined 臂约有 4 个 >10min 断档、
累计 7.33h；h12/low24 有约 3 个断档、累计 2.34h。断档会污染精确 fill
数和 PnL，但剩余已结算现金仍普遍为负。旧 gate 样本还跨越多个代码
generation，不能当作当前代码下的干净 120h 样本。

### 585.5 recorder 空盘口 bug 与修复

审计期间发现主 book receipt 从 **10:31:48 CST** 起 stale。recorder
持续报 `book snapshot incomplete: 2648/2652 tokens returned`。单 token
只读探测确认缺失的 4 个 token 都返回合法空 book `{}`；主 feed 当时仍
使用 `allow_empty=False`，因此合法空盘口会让所有后续 snapshot 永久
fail-closed。

修复：

- 新增 `recorder.snap_main_books()`，主天气 feed 允许 **逐个单独验证**
  的空 token，并写入既有 `books_empty.jsonl` tombstone；错误、foreign、
  非对象响应仍 fail-closed；
- 新增回归
  `test_snap_main_books_accepts_confirmed_empty_weather_tokens`；
- recorder 测试 **30 passed**，相关 data/book 测试 **37 passed**；
- 受控 SIGINT 由 watchdog 拉起新进程；11:13:49 恢复完整 commit：
  903 normal + 423 tombstone / 1,326 conditions；
- `verdict_preflight.py` 恢复 **READY**；`fill_audit --window 7200`
  继续 **flagged: none**。

### 585.6 当前判断

- 前向现金亏损：**已确认**。
- 历史正收益是干净 alpha：**不能确认**；arrival-proof 敏感性使其只能
  当上限。
- 全部亏损失败是单一代码 bug：**否**；同窗 replay、event tail、size
  dose-response 都指向策略/执行选择问题。
- 当前目标三臂仍只有中间样本：b250 约 59.7h、lowonly 约 35h、
  cap1000 约 33.5h，继续等到正式 120h；不改参数、不降门槛。
- **决策不变：NO-GO；不上真钱、不上杠杆、不 push。**

证据：`data/research/end_horizon/forward_failure_forensics_2026-10-30/`；
`scripts/recorder.py`；`scripts/test_recorder_dedup.py`；
`data/forward_h12/gate/`。

## 586. 深挖“历史正、前向负”：正收益主要来自未证明到达的成交 + 有利结算结果，不是模型 edge（2026-10-30 16:0x CST）

§585 之后又做了一次同代码、同冻结 tape、同参数的逐层复核。结论更明确：
**不是某一个账本/结算 bug，而是历史 headline 本身不干净。**

### 586.1 终结 gate 更新为 27 FAIL / 0 PASS

第 26 个到期臂
`shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095`：

- 439 fills / buy $9,762 / **-4.52c**；
- realized **-$523.85** / eq_mkt **-$839.47**；
- coverage **92.7%**；
- `FAIL:realeqcovunit`。

第 27 个到期臂
`shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095`：

- 877 fills / buy $10,278 / **-4.59c**；
- realized **-$574.49** / eq_mkt **-$662.91**；
- coverage **99.0%**；
- `FAIL:realequnit`。

27 个终态臂中，按当前已知最终结算重算：25/27 final realized < 0；
两个为正的臂也只有 **+$1.76 / +0.01c** 和 **+$458.51 / +2.83c**，
均低于 3.83c。即使假设所有仍未结算仓位全部获胜，27 个臂的
all-win upper bound 仍无一达到 3.83c。**结算延迟不能解释这些 FAIL。**

### 586.2 q8590 的同口径 A/B

冻结 tape、q8590 s300/c1000、8 天连续账户、当前
`combined_historical_replay.py`：

| 口径 | fills | buy | shares | realized | unit edge |
|---|---:|---:|---:|---:|---:|
| 旧 prereg headline | 521 | $17,181 | 20,810.5 | **+$2,174.05** | **+10.45c** |
| 当前连续 8d baseline | 456 | $15,470.45 | 18,919.1 | **+$1,575.18** | **+8.33c** |
| `--require-arrival-proof` | 82 | $3,900.46 | 4,601.0 | **+$44.73** | **+0.97c** |
| arrival proof + `--sweep-dedup` | 82 | $3,900.46 | 4,601.0 | **+$44.73** | **+0.97c** |
| 前向 q8590 120h paper | 311 | $8,694 | 10,676.7 | **-$709.80** | **-6.65c** |
| 同一前向窗 replay | 290 | $7,892.43 | 9,781.1 | **-$664.05** | **-6.79c** |

到达证明把历史 fills 去掉 **82%**、edge 从 8.33c 压到 **0.97c**。
这不能证明每个被丢掉的 gt-only print 都晚到；它证明历史正收益依赖
**没有独立实时到达证据**的成交。严格口径下连 3.83c 都不到。

### 586.3 用策略自己的天气模型对账：历史正收益不是“买得便宜”

把每笔 NO fill 的当时 `q_pyes` 与最终 0/1 结果对齐，fair NO =
`1 - q_pyes`，模型预期 P&L = 成交股数加权 `(1-p_yes) - entry`。
历史 prereg fill set 的实际 P&L 精确复现 ledger `+$2,174.05`：

| 数据集 | 模型预期 | 模型 c/sh | 最终实际 | 实际 c/sh | 实际-模型 |
|---|---:|---:|---:|---:|---:|
| 历史 prereg fills | **-$370.60** | -1.78c | **+$2,174.05** | +10.49c | **+$2,544.65** |
| 当前 8d baseline | **-$344.48** | -1.82c | **+$1,575.18** | +8.33c | **+$1,919.66** |
| 当前 8d arrival proof | **-$181.05** | -3.94c | **+$44.73** | +0.97c | **+$225.78** |
| 前向最终已结算 fills | **-$275.03** | -2.52c | **-$677.34** | -8.12c | **-$402.31** |

历史 NO 实际胜率约 **95.4%（按成交股数）**，而天气模型隐含 NO
概率约 **82%**；前向 q8590 的事件胜率降到 **75%**。历史正收益主要是
**实际 NO 结果远好于模型**，不是报价低于 fair value。到达证明后，
这部分超额结果也大幅缩小。

### 586.4 前向逆向选择：输的条件拿到更大的成交

| 数据集 / sleeve | 输条件平均股数 | 赢条件平均股数 | 输/赢 |
|---|---:|---:|---:|
| 历史 low 0.80–0.85 | 44.5 | 169.0 | **0.26x** |
| 历史 q 0.85–0.90 | 81.9 | 79.2 | 1.03x |
| 前向 low | 124.4 | 107.5 | **1.16x** |
| 前向 q | 134.2 | 84.4 | **1.59x** |

前向 low 亏损成交在成交前 15 分钟平均 `p_yes` 上升 **+0.63pp**，
赢的成交只有 **+0.05pp**；亏损股中 **35.7%** 有正修订，赢的只有
**4.0%**。这符合“天气预报变差、知情流先打掉我们的 NO bid”的机制。

### 586.5 模型 fair-value 分带与缺失的 value gate

前向 q sleeve：

- 模型 edge `<= -10c`：44 fills / 1,825 股 / **-34.25c** / NO 胜率 54.4%；
- 模型 edge `> +5c`：40 fills / 1,451 股 / **+9.30c** / NO 胜率 97.2%。

前向 low sleeve：

- 模型 edge `<= -5c`：33 fills / 1,978 股 / **-10.74c** / NO 胜率 72.2%；
- 模型 edge `> +5c`：17 fills / 798 股 / **+14.87c** / NO 胜率 96.3%。

当前 `shadow.py --value-gate` 存在但**未开启**。事后反事实（不是已验证
策略）：

- 前向只留 price <= 模型 fair value：76 fills / 2,772 股 /
  **+$167.88 / +6.06c** / NO 胜率 91.4%；
- 历史 prereg 同过滤：181 fills / 8,449 股 /
  **+$1,106.92 / +13.10c** / NO 胜率 96.5%。

前向样本只有 76 fills，低于 200-fill gate；这是**下一项可预注册研究
假设**，不能直接改运行参数，更不能据此上真钱。

### 586.6 共同尾部与搜索偏差

历史 q8590 为 **143/157 正 city-date events（91.1%）**；前向为
**48/64（75.0%）**。同样城市出现完全反转：

| 城市 | 历史 NO 胜率 | 前向 NO 胜率 |
|---|---:|---:|
| Munich | 100% | 24.5% |
| Tel Aviv | 100% | 17.7% |
| Amsterdam | 89.3% | 0% |
| Guangzhou | 100% | 31.8% |
| NYC | 100% | 0% |

watchdog 有 **115 个唯一命名 shadow 配置**，研究期有 **43 个 prereg**，
多数共用同一个 **10-14..21 八天窗口**；q8590 的 10-13 OOS 只有
**21 fills**，q8090 的 10-13 OOS 只有 **26 fills** 且 top-5 event
占 P&L **98.72%**。不同配置的正收益不是独立验证，而是同一批天气结果
的不同价带/尺寸表达。

### 586.7 判断与动作

- 前向现金亏损：**已确认**。
- 历史正收益是干净 alpha：**否**；到达证明后 q8590 只剩 +0.97c。
- 单一账本/结算 bug：**否**；26 臂 final/all-win upper bound 仍不过 gate。
- 主要机制排序：**未证明到达的成交 > 有利结算结果/天气 regime >
  逆向选择与报价高于 fair value > 结算窗口/参数搜索**。
- 不修改运行中策略；三个目标臂继续等到原定 120h gate；不上真钱、
  不加杠杆、不降门槛、不 push。

证据：`data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_DEEP_CAUSE_20261030.md`、
`.../q8590_deep_dive/`、`.../arrival_proof/`。

### 586.8 本轮验证

- `python3 -m pytest -q`：**1182 passed**；
- `python3 -m compileall -q scripts`、`bash -n deploy/preflight.sh`、
  `git diff --check`：通过；
- `fill_audit.py --window 7200`：**flagged: none**；
- 非沙箱 `verdict_preflight.py`：**READY**；
- 非沙箱 `final_audit.py --symmetric-only`：**NOT READY，仅剩
  `live forward gates: 120h gate has not passed`**；fills 15 arms /
  uncovered=0，B replay 353 fills / 0 violations；
- 证据目录 SHA256 **58/58 OK**（排除 `SHA256SUMS` 自身）。

之前的沙箱内 final_audit 曾报两个活跃臂 `uncovered=1`，非沙箱复跑与
后续同窗 fill audit 均未复现；这是审计窗口边界/状态更新竞态，不是账本
mismatch，仍保留 strict 口径不放松。

## 587. 目标地址复核：薄利多腿库存 desk，不是高价 NO 预测机；下一步转向低价成交/配对率/资本周转（2026-10-30）

### 587.1 目标真实盈利口径

并行复核 `closed` / `open` / 65 个完整 24h 活动窗口后：

- 目标在六个月观测期的经济 P&L 可复核范围约 **+$31.7K 到 +$33.6K**；
  持久性仍未证明；
  `+$38K` 未复现，`+$265K` 已被完整数据推翻。
- 新 closed 快照与旧 open 快照有 **6,650 个 asset 重叠**；直接相加得到的
  `+$47.5K` 是时间错配，不可用。
- 5–10 月整体每月为正，但 8–10 月剔除每月 top 1% 条件后整体转负；
  六个月 `+$33.6K` 在 top-1% 剔除后为 **−$21.8K**。
- 观测期内最持久的基底是 pair lock **+$78,988（6/6 月正）** 与 clean
  single-leg NO 0.80–0.95 严格结算 **+$8,220.80 / +7.23c（6/6 月正）**；
  持久性和可迁移性仍未证明。
- paired residual **+$84,372** 中约 95% 来自 top 5% 条件，属于尾部放大器。
- cheap YES 约 **−$49,146**；pair cost >1 锁价约 **−$32,930**；
  rebate+reward 仅 **$3,674**；MERGE 是回收资金，CONVERSION 是价值中性的
  库存转换。

目标 best classified as **multi-leg inventory-conversion desk with a small
favorite-carry core and tail-amplified residual**，不是 cheap-YES maker，
也不是单纯 merge 套利。

### 587.2 我们的真实执行差在成交价、配对和周转

同一可比样本：

| 指标 | 目标 | 我们 q8590 前向 |
|---|---:|---:|
| NO 成交均价 | 约 **0.742–0.746** | 约 **0.860** |
| NO 结算胜率 | 约 **74.8–75.7%** | **76.7%** |
| 10m / 1h post-fill markout | **+0.80c / +0.40c** | **−0.94c / −2.03c** |
| 条件配对率 | **61.6–74.6%** | **20.8%** |
| merge / buy shares | **23.5–28.3%** | **4.6%** |
| conversion | 4h **71 次** | **0** |

现有证据不足以证明“目标更会猜结果”；更显著、可测的差异是：

> 我们花约 0.86 买了一个约 76.7% 胜率的 NO；目标花约 0.74–0.75
> 买了一个约 75% 胜率的 NO。我们为高胜率支付了过高价格。

### 587.3 我们的天气模型不能单独解释目标

新增 `scripts/target_fair_edge.py`，把目标 65 个 24h 窗口的 BUY 成交对齐到
decision-time `q_pyes` 与最终 0/1 结果。匹配覆盖仅
**58,143 / 377,154 = 15.4%**，且全部落在 **2026-10-14 到 10-24**；
未决、模型台账外和过期快照均被排除，因此这是**十月局部诊断**，
不是六个月目标全账本：

| 口径 | fills | 实际持有到期 | 模型预期 |
|---|---:|---:|---:|
| 全部匹配 | 58,143 | **+$1,681.91 / +0.56c** | **+$5,304.63 / +1.76c** |
| NO | 33,008 | **+$530.37 / +0.32c** | **+$11,382.88 / +6.91c** |
| YES | 25,135 | **+$1,151.54 / +0.84c** | **−$6,078.25 / −4.45c** |

目标 NO 实际低于模型预期，YES 实际高于模型预期；因此不能把我们的模型
概率当 fair-value 真值，也不能据此直接重开 value-gate 前向臂。

### 587.4 3.83c 生产门与目标复制的错位

目标最近 8 窗自身 edge 约 **+0.425c**；全账本 `+$33,644.92` 对应
约 **6,536,385 股**，即 **0.515c/股**，按买入成本约 **1.4–1.5%**。
现有 3.83c 生产门是窄口径 clean-NO 的高标准，不是全目标 desk 的复制门。

生产门不变，仍 **NO-GO**。另建 target-replication 研究基准，重点看：

- pair completion ≥50%，merge / buy shares ≥15%；
- 10m markout ≥0，1h markout 不低于 −0.5c；
- 30 天、≥500 fills、≥100 events、coverage ≥95%；
- 净 realized 为正，top-1 event 贡献 <25%，20/30 天为正；
- cashDD、单城市、单事件、残腿库存均有硬上限；
- 任何一项失败，不进入真钱阶段。

### 587.5 下一步

1. 网络恢复后，同一时点抓取目标 `closed` / `open` / `activity`，补齐连续
   现金账与真实回撤；
2. 只研究最值得验证的两块：cheap-pair merge 与低价 NO carry；
3. 做一个 target-like paper arm：5–20 股小单、重复成交、严格 pair cap、
   merge 回收、残腿硬上限；
4. 不再在 0.80–0.95 NO 内部扫边界，不再把 residual/conversion 当 alpha；
5. 真钱前必须有 account-confirmed fills、真实队列/滑点和 fee/rebate。

**决策不变：NO-GO，不上真钱、不加杠杆、不改运行参数、不 push。**

证据：`data/research/target_truth_2026-10-30/SYNTHESIS.md` 及
`A_TARGET_ECONOMIC_LEDGER.md`、`B_TARGET_MECHANISM.md`、
`C_EXECUTION_GAP.md`、`D_RESEARCH_LEAK_AUDIT.md`、
`target_fair_edge_65w.txt`。

## 588. §13 执行：单臂目标复制已启动，P0/P4 仍被证据阻断（2026-10-30）

### 588.1 P1 历史机制拆分（前向验收未完成）

65 个 24h 目标活动窗去重后：

- 21,445 conditions / 1,895,832 buy shares / buy cost **$1,046,476**；
- pair lock **+$8,872.0**，residual **+$9,942.9**；
- total **+$18,814.9 / +0.99c**，coverage 98.9%；
- 4,965 events，2,726 正；top-1 event **1.08%**，top-5 **5.01%**；
- 45/52 城市为正。

两个可验证 sleeve：

- NO 0.50–0.70：**+$2,384.6 / +0.73c**，其中 pair lock
  **+$2,271.7**、residual 仅 **+$113.0**；event bootstrap 95% CI
  `[-$231.7, +$5,108.5]`。
- NO 0.80–0.90：**+$4,458.5 / +1.68c**，5/5 月正；0.80–0.85
  单独较弱且 CI 过零，0.85–0.90 较强。该 sleeve 的 residual 为
  **+$4,309.7**、pair lock 仅 **+$148.7**，因此它是 carry/residual
  sleeve，不是 pair-lock sleeve。历史归因不等于 30d 前向验收。

residual/conversion 不作为 alpha；3.83c 生产门不变。

### 588.2 P2 冻结单臂

`shadow_target_like_q8090_low5070_v1` 于 **2026-10-30T13:02:11Z**
启动，研究期到 **2026-11-29T13:02:11Z**：

- q：5 股 NO-only initiation，NO 0.80–0.90，24–48h；
- low：5 股 NO-only initiation，NO 0.50–0.70，24–48h；
- 两 sleeve 的 fresh YES 全部禁止；已持有 NO 时只允许 cap 内 YES
  completion，且 pair cost 必须 ≤$1；
- `low-q`、2x FIFO、30s cycle、无 weather value veto；
- $500 total、$20 city-date event、$100 city、200 conditions 硬上限；
- 同一周期 merge 回收资金，允许同条件后续重复成交。

启动前真实 tape dry-run：736 个有效盘口 → **52 个 NO 报价 /
$173.13**，event 最大 **$18.10**、city 最大 **$18.10**，无 fresh YES。
启动后实际 shadow 已稳定产出约 **40–55 个 NO 报价**，由 LaunchAgent
watchdog 托管；未触碰既有 b250/lowonly/cap1000 三臂。

### 588.3 P3 研究门

预注册并实装独立的 30 天 target-replication gate。启动检查为
**WAIT (0.0/30d)**，因为年龄门先于性能数据门；markout 缺失不会被当成
零收益，也不能提前生成终态 marker。30 天时必须同时满足 fills/events/
coverage/realized/cashDD/top-event/positive-days/pair/merge/residual/
city/event/markout 全部门槛。

### 588.4 P0 同一时点账本仍 open

新增并发 closed/open/activity 原子快照与 offline ledger audit。首次真实
抓取发现默认 runner 的 `cwd` 关键字签名错误，测试 fake runner 覆盖了该
边界；已用 RED→GREEN 回归修复。随后沙箱和 escalated 重试均失败：

- closed/open 90s timeout；
- activity 无法连接 `127.0.0.1:10808`；
- direct DNS 对 Polymarket 域名返回 `gaierror`。

原子发布器未留下半成品，未伪造任何 snapshot。P0 保持
**BLOCKED BY NETWORK / OPEN**；单快照 audit 也只会标 `PARTIAL`，
不把 closed realized 与 open marks 直接相加。

### 588.5 P4 真钱前证据

新增只读 `live_evidence_audit.py`，只报告 credential presence，不读取或
打印 secret，不下单。当前 canonical live state/ledger 均不存在：

- `PRIVATE_KEY` / `POLY_FUNDER` / `POLY_ALLOW_LIVE=1` 均 absent；
- account-confirmed fills / order IDs / partial / reject / fee / queue
  evidence 全部为 **0**。

状态 **BLOCKED / NOT READY**。早期 `live_fill_calibration_2026-10-25`
是 paper shadow 对历史 print 的队列校准，不是真钱证据。

### 588.6 验证

- `python3 -m pytest -q`：**1225 passed in 85.27s**；
- P0 snapshot tests：**7 passed**；ledger audit：**3 passed**；
- target-replication gate：**7 passed**；live evidence audit：**4 passed**；
- combined shadow/event/city/single-leg focused regressions：通过。

**决策不变：NO-GO，不上真钱、不加杠杆、不降生产门、不 push。**
证据：`data/research/target_replication_2026-10-30/`。

## 589. v4 目标复制正式启动：双模型冻结、早期抢跑隔离、P3 进入 30 天 WAIT（2026-10-31 23:0x CST）

### 589.1 冻结前修复的 fail-open / false-fail

独立复审共发现并修复了以下问题，全部按 RED→GREEN 增加回归：

- 非布尔 book tombstone（如 `empty: 1`）会被忽略，可能把本应缺失的
  markout 变成有利样本。现在 `adverse_selection` 与 gate 重算均严格拒绝。
- `state.cash` / `state.realized` 原先未与 cutoff ledger 重放对账。现在
  购买、merge、flatten、settle 的结构和现金必须与 state 一致。
- `collect_metrics` 把去重后的 purchase 事件传给 markout，却传原始 selected
  count，合法重复行会 false-fail。现在分开传递 raw selected 与 semantic
  unique。
- gate 与 markout 生成器对 booking `ts` 的去重身份不一致；现在有
  `print_ts` 时双方都忽略可变 booking `ts`。
- adverse 生成器未拒绝 pre-study `print_ts`；现在与 gate 一致 fail-closed。
- 零样本 markout 使用 `None`，与 gate 数值 schema 不一致；现在用 `0.0`
  哨兵，覆盖率仍为零，不能误 PASS。
- `sys.modules['carry_gate']` / `pmlib` 污染可绕过源码 hash 绑定。现在
  `carry_gate` 和 `pmlib` 从仓库源码字节隔离加载，并把 loaded-source hash
  与 prereg 绑定。

冻结代码哈希：

- `scripts/target_replication_gate.py`:
  `03376d3b8de053aaef68221d991b29734f2103702c00c8438d0aa2ef066a289e`
- `scripts/test_target_replication_gate.py`:
  `3b76eafce4479b53790d12c2a6c6af96cfe9cff1978bfd2d421a3266e52fce41`
- `scripts/adverse_selection.py`:
  `c1ed4c31d93acc1caab8a72b2de6277de0bc0953f978759b54ab78b476abaa28`

DeepSeek 与第二模型在完全相同字节上独立复审：一个 `FREEZE`，一个
`FREEZE WITH MINOR`。唯一 Minor 是终态运行手册必须等待最后 1h markout
成熟；这不是代码 false-PASS 路径。

### 589.2 正式 v4 预注册与启动

- Prereg: `P2_PREREG.json`，SHA-256
  `0ccdc28f377db5d615b3b52b275141a9073b8484fc2306ade47ab93c2b2aed65`
- Start record: `P2_START_V4.json`，SHA-256
  `d6a88a393cd80b6baf51552d41445e9827431dbb5e49483ec9c725c0753e9cd2`
- 正式 since: **2026-10-31T15:00:00Z**
- 固定 deadline: **2026-11-30T15:00:00Z**
- 正式 state 的 `started` 为 `2026-10-31T15:00:00.887181Z`
- initial positions: **empty**
- config hash: `e7b6db0997109fe5d2a0242bfb0d45fbe1cba7cca5a9783f2353c9e6415a2479`
- 运行方式：research-only、cash-only、无杠杆；5 股 NO-only initiation，
  held-NO YES completion ≤$1，$500 total / $20 event / $100 city /
  $100 residual / 200 quotes / 2x FIFO。

启动时发现 launchd KeepAlive 在旧 watchdog 被停止后自动重载新代码，并在
正式 since 前抢先启动 v4。该进程只有 **0 fills、0 positions、0-byte event
ledger**；已停止并把 state、heartbeat、quote audit、forward heartbeat、
空 ledger、log 和 manifest 完整归档到
`P2_EARLY_START_V4_20261031T145415Z/`，标记为
**EXCLUDED_PRE_START_PROCESS**。正式 state 在 since 前恢复为不存在。

### 589.3 当前运行态与 P3

- watchdog 由 launchd 托管，v4 PID/state 写入
  `P2_RUNTIME_STATUS_V4.json`。
- 首个正式 gate 检查为 **WAIT (0.0/30d)**，continuity true，无 terminal
  marker；详见 `P3_GATE_WAIT_V4.json` / `.log`。
- `--json` 是终态报告接口，WAIT 不会写 terminal JSON；当前 WAIT 文件是
  非终态状态快照，不能当 marker。
- 终态必须在 deadline 停止/冻结臂，保持 tape 运行，等待至少
  **2026-11-30T16:10:00Z**，再生成 markout 和唯一 PASS/FAIL marker。

### 589.4 当前策略结论

- P1 历史归因仍只是历史，不是前向验收。
- P2 v4 是当前唯一正式 target-like 研究臂，仍在 0/30d。
- P3 当前没有 30 天通过结果。
- P0 仍只是 narrow capture-complete，完整 ledger PARTIAL / OPEN。
- P4 仍 BLOCKED / NOT READY。
- 生产仍 **NO-GO**；没有 120h/30d 已通过策略，不上真钱、不加杠杆。

### 589.5 验证

- `python3 -m pytest -q`: **1861 passed**；
- target gate focused: **275 passed**；
- adverse selection focused: **17 passed**；
- `compileall` 与 `git diff --check`: pass。

证据：`data/research/target_replication_2026-10-30/`、
`P2_RUNTIME_STATUS_V4.json`、`P3_GATE_WAIT_V4.json`、
`P2_EARLY_START_V4_20261031T145415Z/manifest.json`。

## 590. v4 改成 3 天先验反馈：24h 预警、72h+10m pilot（2026-10-31 23:4x CST）

用户不接受“只能等 30 天”。正式 30 天 gate 保持不变，但新增独立的
`P2_PILOT_V4_72H.json`：

- 24h 预警：**2026-11-01T15:05:00Z**，只报 `RED_FLAG / WATCH / ON_PACE`；
- 72h 初步验收：**2026-11-03T15:10:00Z**（72h + 10m markout grace）；
- 72h 时短暂 `SIGSTOP` v4，生成 markout，按预注册阈值给
  `HARD_STOP / WATCH / CONTINUE`，然后恢复或保持暂停；
- `HARD_STOP` 条件包括：硬上限违规、continuity 失败、fills <20、
  realized events <5、realized < -$25、realized drawdown >$125、
  10m markout coverage <50%、10m median < -1c 或 1h median < -2c；
- `CONTINUE` 需要至少 50 fills、10 个 realized events、realized >0、
  condition-level pair completion ≥50%、merge/buy ≥15%、至少 2 个正收益日，
  且 markout 覆盖和收益达标；
- 两者之间为 `WATCH`，继续研究但不算成功。

该 pilot 不会降低或替代正式 30 天门槛，也不会产生生产授权。它只回答
“这个实验值不值得继续消耗完整 30 天”。

实现与调度：`scripts/target_v4_checkpoint.py`、
`scripts/com.polyweather.target-v4-checkpoint.plist`，当前由独立 launchd
每 5 分钟检查一次。相关回归 7 个，target/adverse/watchdog 组合回归 331 个；
全仓回归 **1868 passed**。

## 591. 内存死机根因修复、Deadline Ladder V7 与只读 live-book 验证（2026-11-02 04:3x CST）

### 591.1 死机根因

2026-11-01 的 shutdown-stall 样本记录了 **38 个同时运行的 Python
shadow worker**，每个约 0.9-1.0 GB；watchdog 冷启动时一次性放行全部历史
arm，在 16 GB 主机上把内存/compressor 推高。修复不是在业务层“重启试试”，
而是从 supervisor 根因收口：

- 默认只监督 `ACTIVE_DAEMONS`，历史 27 臂、target-v4、failed b250 不再拉起；
- 每个 tick 最多启动 6 个进程；
- 保留 2 GiB 机器级 reserve，并对重型 daemon 做保守内存估算；
- 同一 tick 的新启动也计入预算，避免并发子进程绕过限制；
- 子进程日志句柄在 `Popen` 后立即关闭，长生命周期 watchdog 不再泄漏 fd；
- `.pids` 只保留当前 active set 和 watchdog 自身。

回归覆盖内存预算、轻/重进程优先级、启动突发限制、pid 清理、日志 fd 和
当前白名单。运行态实测 swap 为 0；新审计器多周期 RSS 约 219-272 MB，
没有随 cycle 持续增长。

### 591.2 Deadline Ladder 数据修复与 V7

原始 deadline-ladder 的 `interval=max` 查询返回全空，不是市场不存在。
使用显式、不重叠的 14 天 `startTs/endTs` 分片后，239 个 token 中 224 个
有非空历史；剩余 15 个来自同一 volume=0、lastTrade=0、bid=0、ask=1 的
不可交易事件。

- V4：86 fills，0.5c 净 **+$43.50**，67/72 正收益日；top-five
  ladder 集中度 **79.49%**，不可晋级。
- V5：41 fills，0.5c 净 **+$14.145**；top-five event 集中度
  **83.65%**，REJECTED。
- V6：77 fills，0.5c 净 **+$18.57**；top-five event 集中度
  **82.07%**，REJECTED。
- V7：2,705 events、54 ladders、370 tokens、8 categories、298 fills、
  44 traded ladders；0 / 0.5c / 1c 净
  **+$91.775 / +$76.875 / +$61.975**。0.5c 下 167 个正收益日、
  top-five **36.34%**、event-cluster CI **[+$55.83, +$100.78]**，
  全部冻结 screen gates 通过。

V7 只是历史价格/成交代理层面的 screen pass，不是可实盘策略。

### 591.3 只读 live-book 审计

新增 `scripts/deadline_ladder_live_audit.py`，只读取 Gamma/CLOB，不具备
下单、签名或私钥路径。修复了三个真实问题：

- token 不再按 `clobTokenIds` 位置假定 YES/NO，而是按 `outcomes` 标签映射；
- 缺少 `enableOrderBook=true` 的市场 fail-closed；
- 每 30 分钟刷新时强制绕过永久缓存，避免 open universe 冻结。

真实烟测及 supervisor 接管后，每个 cycle 读取 **478/478** 本书，覆盖
58 个 ladder；mid-gap 每周期约 3-6 个，但可见 NO ask + YES ask +
displayed depth + 0.5c fee 后的**可执行 pair 为 0**。最近一次完整初始
probe 的 6 个 mid-gap 全部为负 executable edge，因此不能把 V7 当成
live edge。

后续只读审计在 cycles 225-239（2026-11-02 11:52:30-11:59:31Z）发现
**1 个**可执行 ladder：`will-perena-launch-a-token-by`，买
2027-06-30 NO @ 0.43 + 2027-12-31 YES @ 0.55，pair cost 0.98，显示深度
9-10 股，扣 0.5c/leg 后净 **+1.0c/share**。这是同一个 ladder 连续 15 个
cycle，不是 15 个独立机会；按 top-of-book 深度计算总净容量只有
**$0.09-$0.10**。20:01-20:22Z 网络中断和 universe refresh 后该 edge 消失。
因此它是真实的 live-book 观察，但仍不足以晋级或下单。

### 591.4 当前运行态

- `com.polyweather.watchdog` 由 launchd KeepAlive 托管，新 supervisor
  PID 3429；只读审计器由其拉起，PID 3463。
- 当时 active set 为 12 个：核心 recording/settlement 服务、两个当时
  仍在跑的 120h paper finalists、两个控制 shadow，以及只读 deadline
  audit。两个 finalist 已于 2026-11-03 terminal fail 并退役，见 §592。
- 旧 27 臂、target-v4、failed b250 没有重启。
- 不实盘、不加杠杆、不降 120h/30d/coverage/acceptance/maxDD/
  concentration gate，不 push、不 commit。

### 591.5 验证

- 全仓 `python3 -m pytest -q`：**2120 passed in 90.88s**；
- deadline live/audit + watchdog focused：**74 passed**；
- 2 分钟真实烟测：4 cycles、478/478 books、no exception；
- `py_compile` 与 `git diff --check` 通过；
- 运行态 swap=0，watchdog 与审计器稳定。

**决策仍是 NO-GO。** V7 值得继续做 live-book 验证，但尚无已验证实盘策略。

## 2026-11-02 Kalshi cross-game parlay execution-aware screen

arXiv `2607.14430` reports a systematic cross-game parlay YES mark-up on Kalshi.
The paper's statistic is a calibration/price diagnostic and excludes fees, so
it does not establish that the NO side is executable at a profit. A new
preregistered test therefore bought the observed parlay NO execution after a
strict causal leg-price match.

Protocol: 30 fixed UTC dates (2026-10-03 through 2026-11-01), 2-minute entry
windows, latest non-block leg prints within 300 seconds, 6-11 legs, every leg
from a distinct game, 30-240 minutes to expiry, first NO-buy print per parlay,
one-tick adverse slippage, and 0.5c/1c fee scenarios. The prereg SHA-256 is
`aca834c8a9a4c8e3767065a803cfbac8d2af2fc26a9bfce8823afd910f33d7aa`.

The collector scanned **3,489,589** public trade rows and found **11,922**
first NO-buy candidates. After all causal, leg-count, cross-game, staleness,
and horizon filters, **267** fully settled observations remained across 28
dates. Only 14 had a positive gross edge. The maximum was **+0.551c/share**,
the median was **-0.160c/share**, and zero observations met the 2c primary
threshold.

The all-eligible zero-cost diagnostic was +$0.674, but its day CI was
[-$5.112, +$4.894] and top-five parlay concentration was 246.8% of net. With a
0.5c fee and 1c slippage the result was **-$3.331 / -1.247c per share**; with a
1c fee it was **-$4.666** and the day CI was entirely negative
[-$11.090, -$0.087].

**REJECTED.** The paper's parlay mark-up does not survive on the executable
taker NO side in this sample. No live/paper arm was launched. Retuning the
threshold on these dates would be sample mining. Production remains **NO-GO**.
Artifacts:
`data/research/strategy_search_2026-11-01/kalshi_parlay_no_2026-11-02/`.

## 2026-11-03 Kalshi cross-city weather favorite A/B holdout

The NYC Kalshi weather exploration was designated as training only. A new
60-day holdout was frozen across eight non-NYC maximum-temperature series:
Austin, Chicago, Denver, Los Angeles, Miami, Boston, Seattle, and Washington
DC. Houston was removed by a documented pre-outcome amendment because it had
zero settled markets in the window.

The sample covered 2,880 markets with 100% 60-minute candle coverage and 355
independent event entries. The rule used the first eligible candle with YES
midpoint 0.75-0.95, YES spread at most 10c, volume at least five shares, and
1-12 hours until the fixed local-midnight close. Hourly quote closes were
treated as known at their `end_period_ts`.

The external favorite-NO arm had a 12.39% NO win rate. Its zero-cost net was
**-$16.140**, event CI **[-$28.080, -$3.900]**; at 0.5c fee plus 1c slippage
it was **-$21.465**, CI **[-$33.405, -$9.225]**. Only one of eight cities was
positive.

The symmetric favorite-YES control had an 87.61% YES win rate. Zero-cost net
was +$2.780, but the event CI was **[-$9.410, +$14.570]**. At 0.5c plus
slippage it lost **-$2.545**; at 1c plus slippage it lost **-$4.320**. Four
cities were positive and four negative.

**REJECTED for both directions.** The external direction fails even before
costs, while the reverse direction survives only a no-cost diagnostic and has
a zero-crossing CI. Candle volume is not historical depth, so no live
authorization follows. Production remains **NO-GO**.
Artifacts:
`data/research/strategy_search_2026-11-01/kalshi_weather_cross_city_2026-11-02/`.

## 592. 两个 120h finalist terminal fail、进程退役与 active set 收口（2026-11-03）

### 592.1 权威终态证据

两个 finalist 的 120h gate 都已生成不可变 `.fail` marker。两个报告
settlement coverage 均为 **100%**，因此失败不是未结算样本掩盖，也不是
coverage 不足导致的假失败。

| arm | age | fills | buy$ | edge | c/share | realized | eq_mkt | cashDD | verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| lowonly | 120.2h | 128 | 4,281 | -17.41% | -13.46 | -$747.44 | -$1,094.67 | $924.75 | `FAIL:fillsrealequnit` |
| cap1000 | 121.3h | 380 | 2,739 | -4.56% | -3.42 | -$125.03 | -$165.70 | $208.56 | `FAIL:realequnit` |

报告及 SHA-256：

- `data/forward_h12/gate/shadow_combined_lowonly_m3_s250_atcap3c_8095_120h_20261102T161943Z.txt`
  = `5356065413619810ff66d35ee4e55990165d81c7fb64c7270f02a9d1aecffd48`
- `data/forward_h12/gate/shadow_combined_cap1000_q25_low20_atcap3c_8095_120h_20261102T190107Z.txt`
  = `4056caf1864f8724c3c1da872b35a5cbfbbbfc8d856bc5da61c34beed80c1ac9`

### 592.2 根因与修复

失败测试已经准确暴露根因：`.fail` marker 出现后，两个 arm 仍留在静态
`watchdog.ACTIVE_DAEMONS` 中，因此旧 supervisor 持续运行并可能在退出后
重新拉起它们。修复不是改测试绕过 marker，而是完成真正退役：

- 从 `ACTIVE_DAEMONS` 移除两个 terminal-failed finalist，当前只剩 **10**
  个核心/审计进程；
- 清空 `FINALIST_COMBINED_ARMS`，使所有 historical combined arm 在
  `--all-arms` 下重新按重型进程估算；
- 保留 `PROCS`、state、报告和 marker 作为只读历史证据，不再产生新样本；
- 修复移除 finalist 后暴露的 `final_audit` 覆盖漏洞：显式
  `expected_arm` 即使已退出 active set，也仍必须接受 uncovered / stale
  interval 检查，不能因退役而跳过历史账本缺口；
- 更新 watchdog 与 forward-h12 回归，锁死“有 terminal `.fail` 的 arm 不在
  active set”这一不变量。

### 592.3 安全重载与运行态

- `com.polyweather.watchdog` 从 PID **26700** 安全重载到 **14520**；
  新日志明确为 **10 active daemon(s)**。
- 新 supervisor 先把两个 finalist 从 `.pids` 剪除；随后终止旧进程
  **4677/4679**。cap1000 在 SIGINT 宽限后升级 SIGTERM，最终两者均退出。
- 等待超过一个 watchdog tick 后，两个 PID 和对应 `combined_shadow.py`
  命令行均不再出现，也没有被重新拉起。
- 未重启两个现有 control shadow：PID **85904/85906** 保持不变。
  sweeper 在重载后因既有 tape staleness 正常重启为 PID 14596。
- 当前 active set：recorder、sweeper、weather、shadow、shadow_vg、
  post_settle、adjudicate、prereg、gate_watch、deadline-ladder live audit。
- 运行态 host swap **0**；没有旧 27 臂、target-v4、failed b250 或两个
  terminal-failed finalist。

### 592.4 决策

没有可晋级策略，也没有 current paper finalist。生产保持 **NO-GO**；
不实盘、不加杠杆、不降 120h/30d/coverage/acceptance/maxDD/concentration
gate，不 push、不 commit。

### 592.5 最终验证

- 全仓 `python3 -m pytest -q`：**2152 passed**；
- 独立 `python3 scripts/test_pmlib_fetch.py`：全部通过；
- watchdog / finalist / final_audit / forward-h12 / Kalshi / archive
  focused regression：**174 passed**；
- `py_compile` 与 `git diff --check` 通过；
- archive manifest：**10,505 rows**，expected path missing/extra 为 **0/0**，
  missing / size / mtime / SHA-256 mismatch 均为 **0**；
- 运行态：**10** 个 active daemon、swap **0**、无 finalist 或历史臂复活。

## 593. Book chunk 超时、全局 breaker 与 recorder 反复 stale 的根因修复（2026-11-03）

### 593.1 现象

研究期间 recorder 多次出现随机 `book chunk fetch failed at index N`，随后
`pmlib.fetch` 触发 3-failure circuit breaker，导致 `books_commit.json` 在
watchdog 的 1200 秒阈值附近反复 stale。失败 chunk index 每次不同（0/1/3），
说明不是固定 token 损坏，而是 100-token `/books` chunk 在高并发下接近或
超过原 10 秒硬超时。

### 593.2 根因

- `scan.books(strict=True, budget=...)` 把每个 chunk 的 timeout 硬限制为
  10 秒；满量快照有 28 个 chunk、4 个 worker，成功时尾部 chunk 已接近该
  上限。
- 任一 chunk 两次超时会让整个完整快照 fail-closed；这本应保留。
- book 抓取与 trade polling 共用进程级 circuit breaker。几个 book chunk
  失败会写入 breaker 状态，随后 trade polling 和下一轮 book 抓取被共同
  short-circuit，扩大一次局部超时的影响面。

### 593.3 修复

- budget 模式单 chunk timeout 从 **10s** 提升到 **20s**。
- strict book 抓取的失败 chunk 改为递归二分重试；只有单-token leaf 仍失败
  时才让整个快照失败，保持完整性而不是发布部分 book。
- `pmlib.fetch` 新增显式 `breaker=False`；book chunk 抓取使用该模式，失败
  仍由快照自身 fail-closed 处理，但不再污染 trade polling 的 circuit
  breaker。成功请求会清空 breaker，允许代理恢复后立即解除 short-circuit。
- 新增测试覆盖 20 秒 timeout、失败 chunk 递归拆分恢复，以及 open breaker
  下 book fetch 仍可探测且失败不增加 breaker 计数。

### 593.4 验证

安全重启 recorder（PID **25355** -> **26222**）后连续获得两次完整提交：

- `snapshot_ts=1793694235`（889 正常 buckets，542 tombstones）；
- `snapshot_ts=1793694415`（888 正常 buckets，543 tombstones）。

第二次提交距离 checkpoint 时约 118 秒，低于 1200 秒 stale 阈值；recorder
RSS 约 **61 MB**，host swap 仍为 **0**。未重启任何历史策略或 terminal
finalist。生产继续保持 **NO-GO**。

## 594. Kalshi complete-ladder OOT 与跨平台结算可比性（2026-11-03 晚）

### 594.1 Kalshi 6 桶混合 LP 的 August OOT

Sep–Oct 主样本：480 个完整 6 桶高温 ladder、480 个唯一 winner、382 个有共同
小时快照，事件覆盖 **79.58%**，低于冻结的 98% coverage gate；0 个 cost<$1。
最低 cost **1.0100**、p1 **1.0125**、中位 **1.0200**。官方结论只能是
**DATA_BLOCKED**。

在读取 8 月数据前冻结的 OOT：

- 8 个相同 series；
- 事件日期严格为 2026-08-01..08-31；
- 结算拉取窗口放宽到 9 月 1 日以覆盖 8/31 事件，再按 ticker 日期过滤，
  9/1 事件不会混入；
- 同样的 6 桶完整性、唯一 winner、1 tick、0.5c/1c fee、volume≥5 与 98%
  coverage gate。

Kalshi 这 8 个 high-temp series 在 2026-08-25 才创建，因此实际可得 August
事件是 08-26..08-31 每日 6 个，共 **48** 个完整 ladder，不是漏拉整月数据。
OOT 结果：34 个有共同快照，覆盖 **70.83%**，0 个 cost<$1，最低 cost
**1.0125**、p1 **1.0137**、中位 **1.0220**。官方结论仍为
**DATA_BLOCKED**；不降门槛、不把 0 机会诊断改写成“已 REJECTED”。

审计过程中修复了 scanner 的一个完整性漏洞：原先某个预注册 city series
完全为空时，事件覆盖率仍可能很高；现在 `all_series_retrieved=false` 会强制
`DATA_BLOCKED`，并有回归测试。

### 594.2 Kalshi/Polymarket 同城同日结算可比性

该审计只看结算规则、站点与最终 winner，不读取价格、盘口、volume 或 P&L。
范围为 Austin、Chicago、Denver、Los Angeles、Miami、Seattle 的
2026-09-02..2026-10-31，共 360 个 city-date。

- 匹配 358 个，覆盖 **99.44%**；
- 最终 winner 落在同一整数 °F 区间的只有 **96/358 = 26.82%**；
- 两边 settlement source family 相同的 pair：**0/358**；
- 名义站点相同：249/358，但其中同 winner 仍只有 67/249 = **26.9%**；
- 未匹配的 2 个是 Chicago/Denver 的 2026-10-14：Polymarket 尚无唯一
  resolved winner，不能伪造结果。

结构性差异：

- Kalshi 使用 The Weather Company / CLI；
- Polymarket 使用 NOAA；
- Chicago：Kalshi 参考 KMDW，Polymarket 使用 KORD；
- Denver：Polymarket 大部分日期用 KBKF，最后 9 个 resolved 日期切到 KDEN；
- Polymarket 在样本中从 `weather.gov?site=` 切到
  `aviationweather.gov?ids=`。

官方 verdict：**BASIS_RISK_ONLY_NOT_RISKLESS**。同城同日不能当作同一结算
事件，因此不能构建无风险跨平台对冲。即使名义站点相同，历史 winner 一致率
也只有约 27%，无法用历史巧合替代相同结算规则。

审计代码另修了两个证据质量 bug：Aviation Weather METAR URL 的 `ids=`
站点未被解析；`min_matched_city_dates` 误与 360 比较而不是冻结的 180。

### 594.3 决策

- 两个 Kalshi ladder 结论均为 **DATA_BLOCKED**，无可执行 edge 诊断；
- 跨平台 weather 同城 hedge 是 **BASIS_RISK_ONLY_NOT_RISKLESS**；
- 没有新 paper finalist，没有重启任何 retired arms；
- 生产保持 **NO-GO**：不实盘、不加杠杆、不降 gate、不 push、不 commit。

证据：`kalshi_ladder_mixed_lp_2026-11-03/`、
`cross_platform_weather_settlement_2026-11-03/`。

## 595. 宿主重启后的运行态恢复（2026-11-03 23:0x CST）

2026-11-03 22:50 CST 宿主关机/重启，uptime 归零；`.pids` 中 11 个旧 PID
全部随系统退出。没有发现 Python `MemoryError`、fatal traceback 或 kernel
panic；系统留下 `shutdown_stall` 诊断。重启后内存充足，swap 只用了约 12 MB。

安全恢复过程：

- 先跑 watchdog/recorder/scan/pmlib/weather/post-settle/gate/audit 核心回归
  **114 passed**，compileall 与 `git diff --check` 通过；
- 通过既有 `com.polyweather.watchdog` LaunchAgent 拉起，而不是会话内
  `nohup`（后者会被会话回收）；
- watchdog 仍只监督默认 **10** 个 active daemon，不带 `--all-arms`；
- 首轮按内存/启动节流拉起 6 个，第二轮拉起剩余 4 个；
- 最终 **11/11** PID 存活，recorder 新 book commit 正常，swap 约 12 MB，
  adjudicate RSS 约 1.6 GB 且未见继续增长；
- 旧 27 arms、target-v4、failed b250、两个 terminal-failed finalist 均未复活。

## 596. Deadline ladder whole-event mixed LP（2026-11-04）

在 V7 的 54 个完整 cumulative ladder 上，把每个 deadline 区间和“永不发生”
作为互斥结算状态，对所有 YES/NO 腿做线性规划，目标是在每个状态至少回收
$1 的前提下最小化价格、1c slippage 和费用。预注册了全部 740 条 YES/NO
token history、60 秒对齐、0.5c/1c fee，以及一轮 ladder 只取第一个 cost<$1
机会。

数据抓取一开始被 pmlib 全局 breaker 截断到 60.14%，随后确认本地代理端口
消失；研究抓取改为 `breaker=False` 并只补缺失 token，恢复代理后达到
**740/740 = 100%** 覆盖。60.14% 和 74.73% 的中间结果均未作为结论。

正式结果：

- 54 个 ladder，8 个出现 cost<$1 的保证收益篮子；
- 0.5c 净 **+$6.10**，1c 压力净 **+$5.70**；
- event bootstrap CI95 **[$3.225, $9.225]**；
- top-one **29.51%**，top-five **90.98%**；
- 只有 3 个类别（ai / tech / gaming），低于冻结的 4 类门槛。

更重要的是，8 个 LP 解全部只有两条非零腿（较早 NO + 较晚 YES），且
**8/8** 都与 V7 在同一 ladder、同一 UTC 日期已有 pair 机会。它没有发现
V7 之外的机制，只是同一 pair 的另一种选择方式。

官方 verdict：**NO_WHOLE_LADDER_MIXED_LP_EDGE**。不调门槛，不晋级。

## 597. Clash Verge 升级后的代理 service 失效与恢复（2026-11-04）

Clash Verge 自动升级到 2.5.10 后，后台 service 进入 `NeedsReinstall`，本地
10808 端口消失。表现为：

- recorder 反复 `book chunk fetch failed`，book commit 最终 stale 约 1 小时；
- sweeper / shadow / weather 的 Polymarket 请求失败；
- pmlib 的 smart-search fallback 不存在，无法自动恢复；
- 临时用完整 profile 启动 `verge-mihomo`，并通过本地控制 API 将 mixed-port
  临时改回 10808 后，CLOB、Gamma 和 Kalshi 请求恢复。

网络恢复后 recorder 已于 00:15:59 CST 写出新的完整 book commit，RSS 约
59MB，host swap 仍约 12MB。临时 core 是当前会话的 sidecar；系统级永久修复
仍需在 Clash Verge UI 重新安装 service，不能把 10808 端口恢复当作已永久解决。

运行态没有恢复任何旧策略或 terminal-failed arm。生产保持 **NO-GO**。

## 598. Data API v1 退役与 recorder 空盘探测根因修复（2026-11-04 00:4x CST）

### 598.1 第二个独立根因：v1 交易 API 已整体退役

代理恢复后，recorder 的 book 请求已恢复，但 sweeper 仍持续报
`trade fetch failed`。直接请求确认不是代理或单个市场损坏：

```text
GET https://data-api.polymarket.com/trades?limit=1
HTTP 410
{"error":"Data API v1 has been retired","migration":".../v2/"}
```

v1 的 `/trades`、`/positions`、`/activity`、`/prices-history` 均返回 410。
当前运行链路中受影响的权威路径已迁移到 Data API v2：

- sweeper 使用 `/v2/trades?condition=<conditionId>&limit=500`；
- 游标改为 `pagination.next_cursor`，不再发送已废弃的 `market`/`offset`；
- recorder 的全局 feed 与 non-weather condition feed 同样迁移到 v2；
- `token_id` / `condition_id` / `proxy_wallet` 映射回内部
  `asset` / `conditionId` / `wallet`；
- 缺 envelope、缺 cursor、非 list、非 object 或页上限耗尽均 fail closed。

真实 API 冒烟测试已覆盖单 condition 成交、non-weather condition feed、
全局 v2 envelope 与 cursor 翻页。

### 598.2 recorder 反复 stale 的第三个根因：逐 token 验证空盘口

v2 修复后 recorder 仍出现过两轮 `book snapshot incomplete: budget exhausted`。
现场证据显示，在新 universe **1762** 个条件时，多 token `/books` 会遗漏大量
无挂单 token；旧实现为每一个遗漏 token 发一个 single-token 请求，4 个 worker
约产生 **220-240 CLOB 连接/分钟**，120 秒预算耗尽时仍在探测。

修复不是提高 budget 或发布 partial snapshot，而是改为有界批量确认：

- 对完整 missing set 重新发起同一批 `/books` 请求；
- 只有连续 **2** 次成功返回空集合，才把该批 token 确认为 empty；
- 任一批请求失败、返回 foreign token 或 4 轮内仍不能确认，均 fail closed；
- 不再逐 token fan-out，避免每次快照重复制造数百个请求。

新增回归覆盖 120 个同时空盘 token，只允许 `initial + 2 batch confirmations`
三次调用，并验证全部 tombstone 正常写入。

### 598.3 验证与运行态

- 全仓测试：**2214 passed in 94.35s**；
- 受影响 focused regression：**64 passed**；
- `compileall` 与 `git diff --check` 通过；
- recorder 新完整提交：`snapshot_ts=1793724097`，expected **1762**，
  normal **898**，tombstone **864**，从开始请求到完成约 **20s**；
- sweeper 新代码首轮：**1766 markets / +17,153 prints / errs 0 / 555s**，
  第二轮继续正常追赶；
- Python 进程总 RSS 约 **1.49 GiB**，swap **12.31 MB**，无 MemoryError、
  fatal traceback 或新增 crash report；
- 仍只有当前 10 个 active daemon 和只读 deadline-ladder auditor，没有恢复
  旧 27 arms、target-v4、failed b250 或两个 terminal-failed finalist。

生产继续保持 **NO-GO**。Clash Verge 侧 core 仍是当前登录会话的临时
`com.polyweather.mihomo-sidecar`；永久修复仍需在 Clash Verge UI 重新安装
service，不能把 10808 临时恢复写成永久解决。

## 599. Deadline-ladder V8：独立 tag 目录复现因集中度失败（2026-11-04）

在 V8 预注册（SHA-256
`112b167119b12fcf9f2920df5cda8971a19d36f8fccf1de498d83af8f27bbe51`）后，
抓取 10 个未参与 V7 的 tag：politics、sports、world、entertainment、
science、health、climate、pop-culture、movies、music。按每个 tag 的 closed
events 前 500 个体量排序，按 event slug 去重，并在构建 ladder 前剔除
**57** 个与 V7 catalog 重叠的 event。

样本与数据质量：

- 726 个 event，11 个完整 cumulative ladder；
- 204/204 个所需 YES token history 已取得；
- 189 个非空，15 个空历史全部满足
  `volume=0 / lastTradePrice=0 / bestBid=0 / bestAsk=1`，可证明未交易；
- missing / invalid / fetch error 均为 0；
- 70,011 个价格点。

结果：

| fee / leg | fills | net | profitable dates | ladders | top-5 share |
|---:|---:|---:|---:|---:|---:|
| 0.0 | 30 | +$17.095 | 29 | 8 | 87.13% |
| 0.5c | 30 | **+$15.595** | 26 | 8 | **88.14%** |
| 1c | 30 | +$14.095 | 21 | 8 | 89.36% |

0.5c 的 event bootstrap CI95 为 **[$8.405, $23.915]**，top-one 为
**31.29%**，类别数为 4；这些 gate 通过。唯一失败的是
`max_top5_event_share=0.50`：实际 **88.14%**。前五个 ladder 合计
**$13.745**，移除后只剩 **$1.850**，所以正 headline 不是可晋级的广谱 edge。

官方 verdict：**REJECTED — SCREENING_ONLY**。不在同一 catalog 上加 tag、
调阈值或降低集中度门槛。证据：
`data/research/strategy_search_2026-11-01/deadline_ladder_oot_v8_2026-11-04/`。

生产仍为 **NO-GO**，没有启动新 paper arm。

## 600. Polymarket weather complete-ladder L2 组合套利：真实深度下零机会（2026-11-04）

### 600.1 为什么放弃跨平台联合状态 LP

曾准备把 Kalshi 与 Polymarket 的完整温度阶梯组成联合状态 LP，但该问题在
数学上不能产生单边 whole-ladder LP 之外的新套利。若两边的持仓收益分别为
`u(a)` 和 `v(b)`，联合约束是 `u(a)+v(b) >= 1`，等价于
`min u + min v >= 1`；在两边成本函数都满足线性缩放时，联合最优成本恰好是
两边各自 whole-ladder 最优成本的较小值。因此该方向只会增加两个平台的执行、
资金和结算风险，没有独立信息增益，未消耗新数据。

外部检索给出的更强方向是**单平台完整 negRisk 阶梯的真实深度组合套利**：
arXiv:2610.23517 与 arXiv:2608.00666 都强调逻辑关系发现、协议可执行性和
显示深度；SSRN 7175258 / 6984101 则明确反对把跨平台同事件当作无风险。

### 600.2 冻结样本与实现

新实验只使用 Polymarket 内部完整 11 桶温度事件：

- 事件 slug 日期固定为 **2026-11-01 / 2026-11-02**，共 **105** 个 event
  （80 Celsius、25 Fahrenheit）；
- catalog 在任何 book price 读取前由 `universe_hist.jsonl` 生成，SHA-256
  `e5942640229bc6c8ba8164bae4f286f2ed2fffbb1e096762b6dd6e3b5d757332`；
- 冻结 `books.jsonl` 前缀 2,882,551,273 bytes 与
  `books_empty.jsonl` 前缀 295,828,786 bytes；
- 同一 timestamp 的 11 个 condition 必须同时出现在正常 book 或显式
  tombstone sidecar；
- 缺失 normal book 只允许零 quantity bound，绝不 forward-fill；
- 每 300 秒取该 event 的第一个完整快照，连续两个 bucket 才确认；
- 5 股最小腿、显示 best-ask size 上限、$100 event budget、0.001 tick、
  精确 weather fee `q*0.05*p*(1-p)` 上取整到 5 位并加 0.00001/share，
  1c 费用压力翻倍为 0.10；
- 整数 MILP 最大化全 11 个结算状态中的最小 payout 减 all-in cost。

预注册后发现两个纯配置键实现错误；两次都在进入 book 迭代前以 `KeyError`
退出，未读取任何 book price、LP 或 P&L。修正只增加向后兼容的键名和显式
scanner 配置，策略、门槛、样本完全未改。PREREG 修订说明见
`weather_l2_combinatorial_arb_2026-11-04/PREREG_AMENDMENT.md`。

### 600.3 结果

最终 PREREG SHA-256：
`991806d81b08daacb0a25ca7c4b7f951ba23ebb4f78c9c7e917e694d6689e0a0`。

- 105 个 event 中 **103/105 = 98.10%** 找到完整 universe snapshot；
- 105/105 有唯一赢家，resolution / unique-winner coverage 均 100%；
- 16,679 个采样完整 event snapshot 参加了连续深度约束 LP；
- **正的上界为 0 个；最大 upper-bound net = $0.00**；
- 因为连续松弛已经没有正收益，整数 MILP 候选调用为 **0**；
- confirmed entries、accepted events、deployed capital、P&L 均为 **0**。

这不是 `DATA_BLOCKED`：coverage gate 通过，settlement gate 通过。失败的是
opportunity、breadth、capital、edge 和 return gates。官方 verdict：
**REJECTED**。

### 600.4 结论

在真实 top-of-book ask/size、精确 weather fee、5 股最小订单、两次确认和
$100 event budget 下，2026-11-01/02 的天气完整阶梯没有任何可执行组合套利。
不要把 mid/last-trade 当 ask depth，不要降低 edge 或 concentration gate，
不要把本结果包装成跨平台无风险套利，也不要启动 paper/live arm。

证据：`data/research/strategy_search_2026-11-01/weather_l2_combinatorial_arb_2026-11-04/`。
全仓验证 **2,245 passed in 94.97s**。生产仍为 **NO-GO**，不上真钱、不加杠杆、
不 commit、不 push。

## 601. Reward-aware maker：返佣公式可审计，但奖励分母不可得，当前仍为 DATA_BLOCKED（2026-11-04 02:0x CST）

v2 数据补全了目标地址 2026-09-28..10-04 的奖励期：

- liquidity reward **$773.262**；
- maker rebate **$526.743**；
- 直接补贴合计 **$1,300.005**；
- 同期 user volume **$351,328.613**，即奖励 **22.01bp**、返佣
  **14.99bp**、直接补贴 **37.00bp**；
- v2 cumulative PnL 在 2026-09-27 00Z..10-05 00Z 的增量为交易仓位
  **+$476.336**、wallet income **+$1,401.894**、economic PnL
  **+$1,878.231**；wallet income 占 **74.64%**。

这说明“奖励敏感做市”值得研究，但不能把补贴池直接当我们的收益。目标全账本仍是
交易主导：realized market PnL **+$35,438.874**、unrealized
**-$1,428.854**、maker rebate **+$6,531.087**、reward **+$773.262**、
fees paid **-$8,630.300**、economic PnL **+$41,947.949**。

### 601.1 返佣公式通过实付对拍

官方逐市场返佣可写成“own maker fee equivalent × 25%”。用 v2
`/trades?taker_only=true/false` 的差集还原目标 2026-09-30 maker-only 成交
**5,794 笔**，公式 `0.25 * size * 0.05 * price * (1-price)` 得
**$89.742308**，CLOB `/rebates/current` 实付 **$89.936896**，差
**-$0.194588（0.22%）**；另两日 09-29 和 10-04 的误差为 **-0.32%** 与
**-0.11%**。三天合计误差 0.11%–0.32%，因此返佣可作为审计估算进入研究
账本，但仍需实付校准，不能伪造 income。

对当前两臂全部 fill 做同口径估算：

| arm | fill cost | formula rebate | state realized |
|---|---:|---:|---:|
| `data/shadow` | $88,297.626 | $472.416 | -$3,671.496 |
| `data/shadow_vg` | $87,049.927 | $463.337 | -$3,403.123 |

返佣约 **53bp of fill cost**，远不足以覆盖当前累计亏损。

### 601.2 单边条件是主要亏损源

只取已结算且当前库存为零的条件（`merge gain + settle pnl + formula rebate`）：

| arm / group | conditions | cost | rebate | merge+settle | net | bp |
|---|---:|---:|---:|---:|---:|---:|
| shadow both-leg | 1,786 | $77,251.99 | $408.45 | -$480.62 | -$72.18 | -9.3 |
| shadow one-leg | 1,080 | $8,385.48 | $52.15 | -$3,275.71 | -$3,223.56 | -3,844.2 |
| vg both-leg | 1,786 | $74,741.52 | $393.67 | +$312.58 | +$706.24 | +94.5 |
| vg one-leg | 1,452 | $9,398.93 | $56.96 | -$3,843.95 | -$3,786.99 | -4,029.2 |

这是归因，不是因果 A/B。项目已经测试过 pair completion、flatten、补腿延迟、
merge-first、pair-at-cap 等机制，均未通过正式门；不得据此重开旧臂或继续扫阈值。

### 601.3 奖励分母仍不可得

公开 `market_competitiveness` 不是 `sum_n Q_min(n)` 的可替代字段。对 8 个活跃
天气奖励市场用完整 CLOB 盘口逐档重建 `Q_min`，与字段值无稳定数值关系
（例如 API 0.161778 vs 聚合重建 502.765；API 27.656439 vs 1,384.188）。
`/rewards/user/percentages` 需要 CLOB L2 auth，无凭据返回 HTTP 401；
公开 `/rewards/user/markets` 对目标地址查询返回 `maker_address=0x0`、earnings 0。
目标奖励周是 2026-09-28..10-04，本地 tape 从 2026-10-13 才开始，无法做该周的
本地因果复现。故奖励策略仍为 **DATA_BLOCKED**，不是可晋级正结果。

### 601.4 外部对照

- arXiv:2610.26789 在 417 个真实 Polymarket 市场重建订单级数据并训练做市
  agent；其 held-out 评估没有一个配置建立正的平均组合价值，且单 seed。
- arXiv:2607.17991 给出考虑库存和结算风险的二元市场最优报价理论，但没有
  本项目可执行回测。
- arXiv:2607.06166 说明“预测更准”不等于利润，需要 proper betting。项目已有
  天气模型 Brier 劣于市场、value-bet 为负的记录；该路线不能救天气模型。

**决策：** 不启动 reward-aware paper/live arm，不把 rewards/rebate 池
当 P&L，不恢复 `shadow_rs` 或旧 C6 臂。生产维持 **NO-GO**，不上真钱、不加
杠杆、不 commit、不 push。

证据：`data/research/strategy_search_2026-11-01/reward_maker_audit_2026-11-04/`
的 `README.md` 与 `EXPLORATORY_AUDIT.json`（非预注册探索审计）。

## 602. 外部天气奖励做市：单日正格不稳，三日独立 L2 也不支持晋级（2026-11-04 02:2x CST）

对 §601 的外部单日样本做了覆盖率审计。2026-08-02 最新奖励快照有 **457**
个天气市场、合计 **$17,240.996/day** 配置容量，天气池中位数 **$29/day**。
但外部 collector 只抓 top-250 奖励市场：

- 最新天气 universe 中只有 **49/457（10.7%）** 进入盘口样本，
  代表奖励率 **$5,922/day（34.3%）**；
- `simple` / `size_filtered` 的 >=240 分钟样本分别只覆盖
  **24** 和 **18** 个最新天气市场；
- 外部唯一正格 `1x band_edge/single + size_filtered + >=240min` 为
  **30 市场 +$33.20**，event CI95 **[-$3.94, +$89.30]**，单一 event
  占净收益 **68.7%**；去掉 240 分钟存活筛选后同配置为
  **-$88.66**。因此这是 `DATA_BLOCKED`，不是 alpha。

另取 Marketlens 的 NYC 2026-07-16..18 独立三日全深度样本
（33 个温度桶、3 个 event day、20,641 个约 5 分钟快照，CC BY 4.0，
commit `6eb9b8efda545eddafb2a8f75acb4bcbca6db019`），按固定
`1x band_edge`、simple/size_filtered、穿价即丢弃、成交后持有到结算、
已验证返佣公式和 0/0.5/1c fee stress 重放。CLOB 历史元数据保留
`max_spread=4.5c` 和 `min_size=20/50/100`，但 **rates=None**，无法还原
真实 July payout；因此用 2026-08 天气池中位数 **$29/day** 只作外部参照。

observed competition、0 fee 下：

| 配置 | fills | 结算 PnL | rebate | 盈亏平衡池 | $29/day 时 PnL | 正 event day |
|---|---:|---:|---:|---:|---:|---:|
| single / simple | 42 | -$131.80 | $8.14 | $52.61 | **-$55.49** | 1/3 |
| single / size_filtered | 92 | -$213.20 | $14.69 | $66.66 | **-$112.16** | 1/3 |
| two / simple | 81 | -$82.40 | $16.58 | $19.66 | **+$31.27** | 2/3 |
| two / size_filtered | 139 | -$597.90 | $26.12 | $218.94 | **-$496.04** | 1/3 |

只有 two/simple 在聚合上为正，但最差 event day 为 **-$77.60**，
0.5c/share fee stress 即翻为 **-$3.98**、正日数降为 1/3；1c 时为
**-$39.23**。4x 竞争压力下仍为 +$29.97，但不能修复跨日符号和 fee 脆弱性。
size_filtered/two 的盈亏平衡池 **$218.94/day** 已接近天气池 P99。

**结论：`DATA_BLOCKED — DO NOT PROMOTE`。** 单日正格依赖存活筛选、跨
midpoint 不成立、CI 跨零且高度集中；独立三日样本没有同时在三个 event day
为正且通过 fee stress 的配置。两套数据都缺真实 reward payout 和完整竞争
分母。不得据此启动 reward-aware arm、恢复旧 C6/`shadow_rs`，也不得在看到
这些结果后继续按城市、日期、size 或 midpoint 扫参数。生产仍为 **NO-GO**；
不上真钱、不加杠杆、不 commit、不 push。

证据：`data/research/strategy_search_2026-11-01/external_weather_lp_2026-11-04/`。

## 603. 外部 favorite-NO 论文信号的可执行复现：均值价正收益在真实 ask 上消失（2026-11-04 02:3x CST）

arXiv:2610.13593v1 报告 Polymarket 日最高温市场在最后 1–12 小时存在
favorite 高估：YES 价格 0.75–0.95 的 Buy-NO 诊断在 2026-07 有 **184 笔**、
NO 胜率 **20.7%**、扣费 ROI **+50.71%**，event CI95
**[1.76, 102.98] c/$1**。论文自己明确说明该结果用 mean taker price，
**没有订单簿深度、spread 或 slippage**，因此不是可执行利润。

用独立 Dinesh 五城市 top-of-book 数据集（1,216 个气候市场；159 个六桶且
6 个 authoritative label、唯一赢家的 city-day；954 个合约）按论文固定
0.75–0.95 价带复现，主时点取约当地 16:00 峰值前 **6 小时**，买入实际
NO 报价 `1 - YES bid + 1c`、5 股、持有到结算、精确天气费。结果：

| 样本 | fills | events | NO 胜率 | 净 PnL | ROI | event CI95 |
|---|---:|---:|---:|---:|---:|---|
| 全部 | 50 | 50 | 10.0% | **-$4.19** | -1.7% | [-$8.14, +$0.47] |
| 论文重叠 7 月 | 30 | 30 | 13.3% | -$1.88 | -1.3% | [-$5.38, +$2.32] |
| **论文后 8/1–9/13** | **20** | **20** | **5.0%** | **-$2.31** | **-2.3%** | **[-$3.72, -$0.24]** |

paper 后切片在精确费用下 event CI 排除零，9 个日期只有 1 个为正；0.5c/1c
费用压力也为负。9h 只有 6 笔、12h 只有 3 笔 post-paper fills，CI 均跨零且
被单一 event 支配，不能翻案。该结果与本地 `favorite_no_taker_2026-11-02`
的 450 笔可执行测试一致（0/0.5/1c 净 **-$173.60 / -$184.43 / -$195.25**）。

**决策：REJECTED。** 不得把论文 mean-price 结果映射成实盘 ask，不得重开
favorite-NO、调价带/时点/城市，或把稀疏的 9/12h 正格包装成新策略。生产
维持 **NO-GO**；不上真钱、不加杠杆、不 commit、不 push。

证据：`data/research/strategy_search_2026-11-01/favorite_no_external_2026-11-04/`。

## 604. `adjudicate --watch` 保留 1.5GB 高水位的内存 bug 已修复（2026-11-04 02:5x CST）

**症状：** 11 个守护进程全部存活、swap 仅 12.31MB 时，
`adjudicate --watch --interval 3600 --equity-live` 在每小时 equity 扫描
结束后仍保持 **约 1.53GB RSS**，空闲 CPU 为 0。进程未崩，但长驻高水位
会在后续并发启动或研究进程叠加时再次把 16GB 主机推入内存压缩/交换。

**根因：** `adjudicate` 的每个 watch 周期都会：
1. 读取两个 arm 的全部事件；
2. 为它们曾持有的 **3,756 个 condition** 建立共享 book index；
3. 扫描 2.7GB `books.jsonl` + 307MB tombstone sidecar；
4. 跑 equity/mark/queue replay。

这是 read-only 工作，但 Python/macOS 在周期结束后不会把 allocator 的
1.5GB 高水位归还 OS；原实现又在同一进程里 `sleep(3600)`，所以高水位整小时
常驻。不是单个周期无限增长，而是“重扫描进程长驻 + 高水位不释放”的架构问题。
单纯改 sleep 顺序或调用 `gc.collect()` 不能保证归还这部分内存。

**修复：** watch 模式每轮结束立即 `os.execv` 成新的同参数进程，并加内部
参数 `--sleep-before-cycle`。新进程先以低内存 sleep 一个 interval，再跑
单轮，然后再 exec。这样重扫描只存在于单轮期间，空闲阶段释放地址空间。
不改变任何策略、门槛、账本或成交逻辑。

**TDD：**
- RED：3 个新回归先失败（缺少 recycle argv/sleep guard/exec helper）。
- GREEN：加入 `_recycle_argv`、`_sleep_before_recycled_cycle`、
  `recycle_for_next_interval` 后 3/3 通过。
- 定向回归：`test_adjudicate + test_watchdog + test_equity_curve`
  **59 passed**。
- 全仓：**2,248 passed in 98.59s**。
- `compileall`、`git diff --check`：PASS。

**运行态验证：** 只重启 adjudicate；watchdog 在 5 秒内拉起 PID **12898**。
单轮运行时 RSS 峰值约 **1.5GB**，结束后进程命令变为
`adjudicate.py --watch --interval 3600 --equity-live --sleep-before-cycle`，
空闲 RSS **20.7MB**，下一次扫描前保持低内存。其余 10 个守护进程未动，
swap **12.31MB**，book commit 与 `gt.jsonl` 持续刷新。

**决策：** 保留该修复；不因内存问题重启其他进程，不改变生产 NO-GO、
120h/30d/coverage/acceptance/maxDD/concentration gates。未 commit、未 push。

## 605. 外部 favorite-NO 样本上的对称 favorite-YES 对照：接近零且 CI 跨零（2026-11-04 03:0x CST）

为了检查 favorite-NO 的失败是否只是方向选错，在同一批 50 个 6h 天气
观察点上做机械对称控制：买 `YES ask + 1c`、持有到结算、付精确天气费。
这是**事后对照，不是独立样本**。1 股主统计下：

| 样本 | fills | YES 胜率 | 净 PnL | ROI | event CI95 | 正日期 |
|---|---:|---:|---:|---:|---:|---:|
| 全部 | 50 | 90.0% | **+$0.1701** | +0.38% | **[-$4.4265, +$4.0838]** | 18/23 |
| 7 月 | 30 | 86.7% | -$0.9452 | -3.53% | [-$5.0406, +$2.3509] | 10/14 |
| 8/1–9/13 | 20 | 95.0% | +$1.1153 | +6.27% | **[-$0.9997, +$2.4034]** | 8/9 |

5 股机械放大后全样本为 **+$0.8504**，CI95
**[-$22.1325, +$20.4192]**。post-paper 的 20 笔里 19 胜 1 负；唯一亏损
为 -$0.8177（1 股），去掉后为 +$1.9330，不能当作稳定信号。

**决策：`DATA_BLOCKED — DO NOT PROMOTE`。** 样本与已拒绝的 favorite-NO
完全重叠，只有 top-of-book，无深度/成交 tape，且 post 切片只有 20 笔。
不得据此调价带、时点、城市或日期，也不得把它包装成新的正结果。生产
维持 **NO-GO**。

证据：`data/research/strategy_search_2026-11-01/favorite_yes_control_2026-11-04/`。

## 606. 慢信息高概率 YES 预注册筛选：142 笔毛收益仍显著为负（2026-11-04 03:0x CST）

外部 FLB 论文报告 ≥90c 的成交毛收益约 +0.83c/$1；配套钱包论文又把最大
slow-information 桶归因于 Politics 的 underpriced high-probability YES。
为检验该机制是否能映射成可执行规则，预先冻结了独立于天气/体育的筛选：
只用 Dinesh 的 `source=api` 标签，排除已看过的 climate 和论文明确不支持的
sports；每个 slug 在首个双边有效且 `YES ask + 1c >= 0.90` 的报价入场，
5 股，持有到权威结算，费用 0/0.5c/1c。协议和执行 SQL 在结果前已哈希。

样本 795 个标签、97 个 question 中，142 个合约、72 个 question 簇触发。
实际 YES 胜率只有 **71.1%**，远低于 >90c 的入场价：

| fee/share | fills | 胜率 | 净 PnL | ROI | question-cluster CI95 |
|---|---:|---:|---:|---:|---:|
| 0 | 142 | 71.1% | **-$186.10** | -26.93% | **[-$267.60, -$113.20]** |
| 0.5c | 142 | 71.1% | **-$189.65** | -27.44% | **[-$271.70, -$116.53]** |
| 1c | 142 | 71.1% | **-$193.20** | -27.96% | [-$275.60, -$119.65] |

6 个有成交类别和 3 个预注册时间块全部为负；top question 只占正 PnL 的
6.15%，不是单一事件造成。即使去掉 58 笔因 1c slippage 封顶到 $1.00 的
入场，剩余 84 笔仍亏 **-$106.10 毛 / -$108.20 at 0.5c**。每个预注册
价格带也为负。

**决策：REJECTED。** 外部“高概率买入”的流量规律没有转化为本样本上的
first-cross 可执行策略。不得在看到结果后改阈值、价格上限、时点、类别或
费用救结果；不启动任何 live/paper arm。生产维持 **NO-GO**。

证据：`data/research/strategy_search_2026-11-01/slow_information_high_prob_yes_2026-11-04/`。

## 607. “What Is the Alpha on Polymarket” 全文审计：赢家样本的事后分类，不是可执行规则（2026-11-04 03:2x CST）

通过 Google Scholar 缓存取得 SSRN 6625018 全文并核对。其主要结论是：273 个
Polydata “most-analyzed”钱包、$9.5B 累计成交量、$177M realized PnL；83%
钱包盈利，而总体参与者盈利比例更低。作者自己明确承认样本不是随机抽样，
而是活动度/知名度/用户请求驱动的赢家偏置面板。全文没有公开可复现的逐笔
策略定义、入场时间、可执行报价、深度、费用、滑点或前向样本。

所谓 11 个 regime 是按钱包行为与事后 PnL 做的描述性归类。S1“慢信息”
贡献约 $140M 的说法没有事件级反事实，也没有证明一个机械高概率 YES 规则
能复制它。配套 Paper I 同样把“93% event win rate / 58% trade win rate”
解释为 DCA hold-to-resolution，但没有提供可执行的 p_true 估计。

**结论：LITERATURE_ONLY / NO PROMOTION。** 该文可以作为研究假设来源，
不能作为策略证据；更不能把“赢家持有高概率 YES”直接映射成对所有 ≥90c
YES 的无条件买入。先前 §606 的可执行筛选已给出反例。不得从该文继续抄
价带、城市、类别或 DCA 参数。

## 608. 多模型 previous-day1 集合预报前向 OOS：三天全部落后市场，REJECTED（2026-11-04 03:2x CST）

按 §324.2 的边界，在未参与调参的 2026-10-23..25 上冻结并复测原始
equal-weight previous-day1 集合（ECMWF/ICON/GEM/Météo-France/UKMO；
GFS 全为空，实际 5 个有效成员）。T-24h 前 1h 内最近的双边报价（只准用历史，不能借用之后报价），严格 CLOB winner，
15c 分歧触发，5 股，持有到结算。

严格结算覆盖 **1,541/1,541 = 100%**；其中 1,411 个首次核验、130 个因并发
瞬时坏响应强取重试后全部验证，未使用 legacy winner。T-24h 有报价的条件为
**1,049/1,541 = 68.07%**，低于 95% 门槛，因此本来也只能是 data-blocked。

但预测门先失败，且不是边缘结果：

| 日期 | 配对条件 | ensemble Brier | market Brier | market − ensemble |
|---|---:|---:|---:|---:|
| 10-23 | 359 | 0.12680 | 0.08083 | **-0.04597** |
| 10-24 | 345 | 0.11826 | 0.08259 | **-0.03567** |
| 10-25 | 345 | 0.11339 | 0.08926 | **-0.02413** |
| **全部** | **1,049** | **0.11958** | **0.08418** | **-0.03419** |

147 个 city-day cluster bootstrap 的 event CI95 为
**[-0.04520, -0.02294]**，只有 27.9% 的 event 支持集合预报。

执行诊断同样为负：taker at ask+1c、exact weather fee **311 fills /
-$85.03 / CI [-$156.00, -$12.54]**，仅 1/3 天为正；2x fee 为 **-$97.50**。
maker 在 touch 挂单、队列前置 **5 股**、12h 成交窗口、actual prints：
241 fills / 922.24 股；gross **-$21.13**，0.5c **-$25.74**，1c **-$30.35**，
均仅 1/3 天为正。

期间修复了两个实现 bug。第一，`ensemble_maker.py` 的 `--queue-mult`
此前只被解析、从未参与成交模拟，等于永远假设队列 0；修正为先按时间顺序
消费 direct SELL 和 opposite BUY/mint，再扣掉 `queue_mult * size` 股前置
队列，默认 0 时与旧行为一致。第二，`ensemble_forecast.load_books` 原先在
目标时点前无报价时会借用目标后至多 1h 的 book，属于偷看未来；现在只接受
`ts <= decision_ts` 且不跨越 tombstone 的报价。两处 TDD 均先 RED：队列
测试期望 `(110,1)` 而旧实现返回 `(105,4)`；因果测试中 future-only 条件
被错误纳入。修复后 targeted tests **5 passed**。

**决策：REJECTED。** 不调 model 权重、Gaussian σ、阈值、lead、日期或
queue/fee 假设；不启动 paper/live arm。集合预报这条实现线关闭。

证据：`data/research/strategy_search_2026-11-01/ensemble_forward_oos_2026-11-04/`。

**第二次循环复核（2026-11-04 03:51–03:56 CST）：** 03:51:05 进入下一轮，
运行期实测 RSS 峰值 **1,786,848 KB（约 1.704 GiB）**；03:56:16 日志写出
`recycling adjudicator before next cycle`，exec 后 8 秒 RSS 为 **20,704 KB
（约 20.2 MiB）**。循环命令仍带 `--sleep-before-cycle`，说明不是一次性偶然
回落，而是每次重扫描后都会释放高水位。核验时 swap 仍为 **12.31MB**，11 个
守护进程全部存活；book commit 为 expected 1,899 / normal 960 / tombstone
939、年龄 37s，`gt.jsonl` 年龄 32s，均持续刷新。未重启其他进程，未启动
任何过时臂或新 paper/live arm。

## 609. Kalshi Politics 固定校准矩阵 OOS：Brier 反而变差，交易与覆盖率双失败（2026-11-04 04:5x CST）

按 arXiv:2602.19520v2 的外部 `Politics / 1w-1mo / Small` cell，冻结
`p* = sigmoid(0.2819963010577742 + 1.4781816096311615 * logit(raw))`，
在 Kalshi 2026-09-01..10-31 已结算 Politics/Elections 市场做独立 OOS。
决策点为 close 前 7 天，使用决策前 1 小时内最近的正成交量小时 candle；
YES 用 `ask + tick`，NO 用 `1 - bid + tick`，5 股、精确二次费用、最低
after-cost edge 5c、每个 event 最多一笔、持有到权威结算。PREREG 在结果前
冻结并通过 SHA256 校验。

采集覆盖全部 4,729 个 Politics/Elections series：最终 855 个事件、4,963 个
合格市场；其中 1,739 个在 T-7d 后才开盘，按预注册排除；3,224 个进入
决策时点。由于多数市场在目标小时没有正成交量 candle，最终只有 **150 个
因果报价观测 / 85 个 event cluster**，真实 quote coverage 仅 **4.65%**。
`CANDLE_MANIFEST.coverage=1.0` 只是 API 返回记录覆盖率，不是报价覆盖率。

| 指标 | 结果 |
|---|---:|
| raw Brier | **0.15093** |
| calibrated Brier | **0.15866** |
| event 均值 `raw - calibrated` | **-0.013438** |
| event CI95 | **[-0.027698, -0.000693]** |
| trade fills / events | 35 / 35 |
| exact-fee net | **-$13.66** |
| 2x-fee net | **-$15.97** |
| trade event CI95 | **[-$42.11, +$13.44]** |
| 9 月 / 10 月 | **-$8.12 / -$5.54** |

表面胜率 68.57% 没有转化为正收益：34 笔 YES 平均入场 **0.7565**，净亏
**-$15.82**；唯一一笔 NO 盈利 $2.16。重校准映射在可用样本上显著变差，
按预注册规则先验为 **REJECTED**；即使暂不看 Brier，coverage、event 数、
fill 数、两个月符号和 2x fee 也全部失败。不能把它写成“data-blocked but
promising”。

采集过程中修复了六个实现问题：`/events` 不支持 `max_close_ts`，旧的全量
分页在 284 页后仍被无关体育/加密流量拖住；改为完整 series-scoped 查询；
代理/SSL/429 改为 6 次指数退避；T-7d 后开盘市场不再污染 coverage 分母且
不再请求 candle；`/historical/markets` 的互斥 filter 不再同时传；历史市场
candle 走 archived endpoint；CLI 摘要补上 `json` import。最终因果/费用
审计 0 errors，缓存复跑退出码 0 且 `RESULT.json` SHA256 完全不变。

**决策：REJECTED；生产 NO-GO。** 不重拟合校准、不改 horizon/edge/fee/
category/side，不启动 paper/live arm，不 commit、不 push。

证据：`data/research/strategy_search_2026-11-01/kalshi_politics_calibration_2026-11-04/`。


## 610. `adjudicate` 第三轮 exec 回收复核：高水位再次归零（2026-11-04 04:56–05:01 CST）

04:56:16 新一轮 equity 扫描启动；04:58:33 进程仍按预期处于计算态，
100% CPU、RSS **1,476,368 KB（约 1.408 GiB）**。05:01:14 日志写出
`recycling adjudicator before next cycle to release retained equity-index memory`，
exec 后同一 PID 的 RSS 立即降到 **20,752 KB（约 20.3 MiB）**、CPU 0%。
这已是连续第三次观察到的“运行高水位 → exec → 低内存空转”轨迹，排除了
只发生一次的偶然回落。

复核时 11 个守护进程全部存活，swap 为 **4.31MB**（低于前两次的 12.31MB）；
book commit 为 expected 1,921 / normal 943 / tombstone 978、年龄约 98s，
非天气 commit 为 expected 85 / normal 79 / tombstone 6、年龄约 94s，
`data/tape/gt.jsonl` 年龄约 2s。没有重启其他进程，没有启动任何旧策略臂或
paper/live arm。高内存只存在于每小时扫描窗口内，扫描结束后由 `execv`
释放，不再是常驻 1.5GB 的泄漏。

证据：`scripts/adjudicate.py`、`scripts/test_adjudicate.py`、
`logs_adjudicate.txt`。


## 611. Kalshi 加密阈值阶梯结构 carry：全样本零可执行 pair，REJECTED（2026-11-04）

预注册并冻结了同一到期事件中的结构关系：若 `H > L`，高 strike 的 YES
蕴含低 strike 的 YES，因此买“低 strike YES + 高 strike NO”至少收回 $1。
每条腿使用同一分钟事件 candle、显示 ask、一个 market tick，并按 Kalshi
二次公式逐单向上取整收取精确费用；每个 event 最多保留 all-in cost 最低的
一个 pair，持有到权威结算。PREREG SHA256 为
`6623cd9744f2ad6f448234c67ef8502516cd6adfc296a0401ee8cca6d4fe702c`。

2026-09-01..10-31 的五个冻结 series 共得到 **5,713 个合格 threshold
event / 1,193,933 个合格 market-event 记录**。事件级 candle 返回覆盖
**5,712/5,713 = 99.98%**，有同步因果分钟的 event 为 **5,673/5,713 =
99.30%**；但单个 market 的 causal 双边报价覆盖仅
**155,199/1,193,933 = 13.00%**。在所有同步报价上逐 event 扫描全部
lower/higher strike pair 后，含一个 tick 与双边精确费用仍低于 $1 的 pair
为 **0**，因此 exact-fee 和 2x-fee 都是 0 fills、$0.00 PnL。

事件响应覆盖门通过，但 filled events、entry days、series with fills、
exact/2x 正收益、event CI、9/10 月符号和集中度门全部失败。按冻结规则，
这是 **REJECTED**，不是 data-blocked-but-promising；不能因为零机会就放宽
tick、fee、120 秒 stale、15 分钟 horizon 或 edge。`KXDOGED` 有 88,005 条
已结算记录但 0 个合格 event，因为该 series 的市场使用
`strike_type=custom`，不属于冻结的 pure-threshold 规则。

实现采用逐 UTC 日流式分组、事件级有界并发和原子缓存，避免把全部 127 万
market-event 同时留在内存；运行期采样 RSS 约 **130-152 MiB**，swap
**4.31 MiB**。完成 7,239 次网络响应、3,568 次重试，落盘 7,428 个 JSON
缓存（3,148,671,696 bytes），耗时 4,368.6 秒。审计零 errors；由于 0 笔
成交，逐笔 row-level 检查为空集，但 summary、2x fee、gates 和 verdict
均被独立重算。SHA256、PREREG 和全部关键证据已校验。

**决策：REJECTED；生产 NO-GO。** 不启动 crypto ladder paper/live 臂，
不改参数重扫同一样本，不 commit、不 push。若未来重启这条线，必须使用新的
预注册和更深或更高频的报价数据，并显式模拟两腿执行与 leg risk。

证据：`data/research/strategy_search_2026-11-01/kalshi_crypto_ladder_arb_2026-11-04/`。


## 612. Polymarket 完整天气阶梯扩容 OOS：历史快照不同步，DATA_BLOCKED；两个训练方向提前淘汰（2026-11-04）

把先前 2026-11-01..02 的完整 11-outcome 天气阶梯 L2 组合套利测试，扩大到
2026-10-13..31 的 **770 个完整 event / 8,470 个 outcome / 18 个 event
date / 49 个城市**。沿用原冻结参数：300 秒决策间隔、持有区间 24h 到 1h、
同一时间戳完整 universe、显示 ask size、每腿 5 股、一个 tick、5%/10% 精确
天气费、两次连续 bucket 确认、$100/event、$5,000 组合现金。PREREG SHA256
为 `6b6c18647c84bf9aee1583867c7c3901160ed7840a4f520d5267d806cb81967a`，
价格扫描前已冻结全部输入前缀。

历史 tape 没有在大多数早期日期把一个 event 的 11 个 condition 写在同一个
时间戳。最终只有 **167/770 = 21.69%** 的事件至少有一个完整同步快照，低于
95% 覆盖门，正式结果是 **DATA_BLOCKED**。扫描仍处理了 **25,400 个完整
决策快照**，其中 24,830 个给出有限 continuous-LP upper bound；**0 个**
candidate、0 个 MILP solve、0 个 entry。解析覆盖为 762/770 = 98.96%，
唯一 winner 也是 762/770；8 个未解决事件没有被当作赢或输。

只有 **2026-10-30 和 10-31 两天实现 98/98 事件完整同步**：共 21,398 个
完整快照，仍然 0 个 candidate。加上此前重叠外的 105-event 11/01..02
样本，真正同步的 203 个 event-day 都没有可执行 basket。但 98-event 子集是
覆盖门失败后的诊断，不能替代正式 DATA_BLOCKED。

原始 tape 中 7,688/8,470 个 condition 至少出现过，782 个完全没出现，
435 个 event 至少缺一个 condition；其余事件虽有全部 condition，但刷新
时间分散。扫描器拒绝 forward-fill 或拼接异步报价是正确的。独立审计
`AUDIT.json` 为 PASS，复核了 PREREG、catalog、result、resolution 和
append-only 输入前缀哈希、全部计数、gates 与 verdict。

另外两个方向只做训练段后被淘汰，未打开 10/24 后 holdout：

1. 天气 bucket 的短周期订单流 continuation。10/13..23 的 566,198 条
   book row、88,724 笔 trade 和 31,480 个 10 分钟 feature panel 中，极端
   flow 对未来 10 分钟 mid 只有约 **+0.42c/-0.32c** 的方向性，但按 ask
   进、bid 出并加一个 tick 后，top/bottom decile 已经亏 **-5.94c /
   -4.53c per share**，加 0.5c/side 后更差。60 分钟 horizon 也未越过
   价差。
2. Kalshi NYC 六桶天气阶梯的 `p_i ∝ mid_i^alpha` 时变校准。67 个完整
   T-12h training event 拟合 alpha **1.05**，基本等于 identity；chronological
   validation 的 log loss **0.822** 反而差于 raw **0.801**。T-6h 只有
   13 个完整事件，T-3h/T-1h 各 3 个，无法支持冻结模型。

**决策：完整阶梯扩容实验 DATA_BLOCKED，两个训练方向 DROP BEFORE OOS；
生产 NO-GO。** 不降低同步/覆盖门槛，不把 98 个完整 day 重标为正式通过，
不启动 paper/live arm，不 commit、不 push。

证据：`data/research/strategy_search_2026-11-01/polymarket_weather_complete_ladder_oct13_31_2026-11-04/`；
训练淘汰记录：`data/research/strategy_search_2026-11-01/NEXT_DIRECTION_SCREENING_2026-11-04.md`。


## 613. 天气 ladder 相邻桶滞后修正：低成交量伪影，holdout 前淘汰（2026-11-04）

提出并只在新乡训练集上检查另一条相对价值机制：当 Kalshi NYC 六桶高温
ladder 整体移动时，若某个内部桶过去一小时的中位价变化落后于左右邻桶，
则反向交易其收敛，持有到结算。信号在 close-12h..close-1h 内寻找最早满足
条件的共同 60 分钟 candle，要求所有六桶当前与前一 candle 对齐，取内部桶
`delta_i - 0.5*(delta_{i-1}+delta_{i+1})` 绝对值最大且 >=3c 的一个。

不限制成交量时，67 个训练事件中 39 笔信号在精确 Kalshi 费用下净
**+$12.02**，时间前后半段分别 +$6.48 / +$5.54，看似稳定；但 top-five
event 已占正 PnL 的 **53.03%**。进一步要求当前与前一 candle 都至少成交
5 股后，只剩 19 笔，exact-fee 净 **-$1.07**，event CI95
**[-$12.64, +$10.72]**，2x-fee 净 **-$2.24**；9 月 **-$2.76**、10 月
**-$0.48**。正结果完全依赖低成交量/陈旧 candle 标记，而不是可执行流动性。

**决策：DROP BEFORE OOS。** 没有打开 8 城市 holdout，没有降低 5 股活动量
要求，没有启动 paper/live arm。该训练诊断补强了本项目的执行约束：只有
成交量足够、精确费用后仍成立的 ladder 信号才能进入冻结 OOS。

证据：`data/research/strategy_search_2026-11-01/NEXT_DIRECTION_SCREENING_2026-11-04.md`。


## 614. Kalshi ASOS 锁定状态可行性：结算源基差过大，PnL 前淘汰（2026-11-04）

考虑用 ASOS 站点的当日运行最高温重建 Kalshi 高温桶的数学锁定状态。该方向
只有在 ASOS 日最高温能够稳定重现 Kalshi 的获胜桶时才可能安全；Kalshi 规则
实际按 The Weather Company/CLI 结算，而不是原始 ASOS。

在读取任何价格或 PnL 前，对 ASOS 日均最高温与 Kalshi finalized winner
bucket 做映射审计，并对取整/向上/向下等口径取最佳结果：

| city | station | events | best match |
|---|---|---:|---:|
| Austin | KAUS | 60 | **68.3%** |
| Chicago | KMDW | 60 | **70.0%** |
| Denver | KBKF candidate | 21 | **33.3%** |
| Los Angeles | KLAX | 21 | **66.7%** |
| Miami | KMIA | 21 | **66.7%** |
| Seattle | KSEA | 21 | **71.4%** |

最好的城市也只有约 71%，远低于锁定策略所需的 98%+ settlement mapping；
Denver 候选站更只有约三分之一。这个偏差就是结算源/站点/舍入口径基差，
不是可交易锁定。未读取价格、未计算 PnL、未启动 OOS。

**决策：DROP BEFORE PNL。** 不构建 Kalshi ASOS taker，不把 ASOS 锁定写成
保证结果。若未来重启，必须提供因果可追溯、历史归档且与规则版本精确对应的
The Weather Company/CLI observation feed。

证据：`data/research/strategy_search_2026-11-01/NEXT_DIRECTION_SCREENING_2026-11-04.md`。


## 615. Kalshi 互斥政治事件互补篮子：headline 正收益来自零成交量 quote，REJECTED（2026-11-04）

测试 Kalshi 互斥政治/elections event 的两种完整篮子：全 YES；一个 YES +
其余全部 NO。由于恰好一个 outcome 获胜，两者都保证结算 $1。冻结样本为
2026-09-01..10-31、`mutually_exclusive=true`、2–20 个候选、无 MVE、全部
finalized 且恰好一个 YES、共享 close、总成交量 >=1,000；共 **309 events /
2,312 markets / 146 series**。决策使用 close-24h..close-1h 的一分钟 event
candle，要求所有候选在完全相同 `end_period_ts` 有双边报价；每腿 1 份、一个
tick、逐单精确 Kalshi 费用，最低 basket edge 5c，每个 event 只取最早一次。

首次执行在 `bid=0` 导致 NO base=1.0 + tick 不可交易时崩溃，未写任何
RESULT/trade/gate；回归测试修复为跳过非法 family。PREREG 参数未变，代码
修复记录在 `PREREG_AMENDMENT.md` 与 `CODE_AMENDMENT.json`。官方 PREREG
SHA256 为 `733f436ffc9be41e0019769d73a416c0126875bf270ccacef57a7a194fd1eb9f`。

正式结果：

| 指标 | 结果 |
|---|---:|
| 完整同分钟报价覆盖 | **183/309 = 59.22%** |
| fills / events | **16 / 16** |
| entry days | **8** |
| series with fills | **14** |
| exact-fee net | **+$9.612** |
| 2x-fee net | **+$9.012** |
| event CI95 | **[$7.382, +$11.723]** |
| 9 月 / 10 月 | **+$4.512 / +$5.100** |
| top event / top series share | **10.12% / 14.25%** |
| payout | 全部恰好 $1 |

经济、月份、CI 和集中度门通过，但 quote coverage 59.22% <95%、fills 16
<100、days 8 <20，官方 verdict 为 **REJECTED**。

随后审计 16 笔的每个 leg 成交量：**15/16 至少一条腿 volume=0**。要求每腿
>=5 股后只剩 `KXNH1D-26` 一笔，exact net **+$0.14**；要求 >=10 股后为
0 笔。headline +$9.612 主要是零成交量/陈旧 candle 报价，不是可执行收益。
该成交量检查明确标为 post-hoc diagnostic，不能改写官方 REJECTED。

`AUDIT.json` PASS，独立复核每腿 fee、entry、tick、event 唯一性、summary、
gates 和 verdict；`DIAGNOSTIC_VOLUME_FILTER.json` 保存零成交量拆解。

**决策：REJECTED；生产 NO-GO。** 不把 zero-volume quote 当套利，不降低
coverage/fill 门槛，不把重复快照算独立事件。未来若重启，必须使用新的
预注册 universe，并在每条腿上有可观察 size/depth 和足够独立事件；不启动
paper/live arm，不 commit、不 push。

证据：`data/research/strategy_search_2026-11-01/kalshi_politics_complement_basket_2026-11-04/`。


## 616. Kalshi 互补篮子两处数学/数据 bug 修复；June-Aug V3 仅 1 笔有效，REJECTED（2026-11-04）

对上一节 Kalshi 互斥政治事件篮子做独立复核后，发现两处会直接制造虚假正收益的
问题：

1. **历史 candle schema 读错。** Kalshi 历史接口使用
   `yes_bid.close`、`yes_ask.close`、`volume`，原解析器只接受实时接口的
   `close_dollars`、`volume_fp`，首轮因此显示 591/609 event 有数据但 0 个有效
   quote。修复为先读实时字段、再回退历史字段，并加回归测试；原失败结果完整
   保存在 `aborted_historical_schema_2026-11-04/`。
2. **二元 `one_yes_no_others` 不是 $1 互补。** 两个 outcome 时，买 A YES +
   B NO 的结算为 A 赢 **$2**、B 赢 **$0**，最差保底为 0。正确的
   `one_yes_no_others` worst-case floor 为 `n-2`，仅当 `n>=3` 时至少为 $1。
   修复后拒绝所有二元 `one_yes_no_others`，按 `payout_floor - all_in_cost`
   选择 basket，并审计每笔 family、腿数和 payout floor。V2 的 53 笔结果中
   52 笔属于二元伪套利，已完整归档在
   `aborted_binary_family_2026-11-04/`，不作为经济结果。

这也推翻了旧 Sep–Oct 实验的 headline：原 16 笔中 13 笔是无效二元
`one_yes_no_others`，原 **+$9.612** 不成立。剩余 3 笔 all-YES 在 exact fee 下
合计 **+$0.72**、2x fee 下 **+$0.48**；每腿要求 >=5 股活动量后只剩
`KXNH1D-26` 一笔，exact **+$0.14**、2x **+$0.09**。旧实验的官方
**REJECTED** 不但不变，而且理由更强：大部分 headline 根本不是风险套利。
更正证据：`kalshi_politics_complement_basket_2026-11-04/CORRECTION_2026-11-04.md`。

随后在完全独立的 **2026-06-01..08-31** 样本上重新冻结 V3：从全部 4,729 个
Politics/Elections series 收集到 **609 events / 3,505 markets / 80 个日期 /
219 series**，与 Sep–Oct 的 event ticker 重叠为 **0**；6/7/8 月分别为
233/137/239 个 event。PREREG_V3 在读取任何 candle 价格前冻结，SHA256 为
`1d4093d4c8cb49652fcaea2f1947ad99d3b4a0b40308aadb22057230558bdaab`。

V3 正式结果：

| 指标 | 结果 |
|---|---:|
| 全部 event | **609** |
| 共同分钟双边 quote 覆盖 | **260/609 = 42.69%** |
| 每腿 >=5 股活动量的共同分钟覆盖 | **102/609 = 16.75%** |
| 修复后 fills | **1** |
| 有效 all-YES complement | **1** |
| 有效 one-YES floor basket | **0** |
| entry days / series / months | **1 / 1 / 1** |
| exact-fee guaranteed-floor net | **+$0.14** |
| 2x-fee guaranteed-floor net | **+$0.04** |
| event CI95 exact / 2x | **[+$0.14,+$0.14] / [+$0.04,+$0.04]** |
| top event / series share | **100% / 100%** |
| 最小单腿活动量 | **8 股** |

唯一有效交易是 `KXTRUTHSOCIAL-26JUN06` 的 9 笔 all-YES basket，all-in cost
$0.86、payout floor $1。覆盖率 42.69% <95%、fills 1 <100、days 1 <20、
series 1 <10、months 1 <3，且集中度 100% 失败，所以按冻结规则
**REJECTED**。`AUDIT.json` PASS，0 errors，独立复核 family 数学、payout
floor、fee、tick、活动量、summary、gates 和 verdict。

**决策：REJECTED；生产 NO-GO。** 不降低 coverage/breadth/activity 门槛，
不把 candle volume 当作盘口 depth，不恢复任何伪套利 headline；没有启动
paper/live arm，也没有 commit/push。

证据：
`data/research/strategy_search_2026-11-01/kalshi_politics_complement_basket_jun_aug_2026-11-04/`；
旧实验更正：
`data/research/strategy_search_2026-11-01/kalshi_politics_complement_basket_2026-11-04/CORRECTION_2026-11-04.md`。


## 617. Kalshi 体育 all-YES 完整事件篮子：942 个高流动性事件、0 个低于 $1，DATA_BLOCKED（2026-11-04）

新开一条与政治样本不重叠的体育方向：在 **2026-10-01..10-20** 的 16 个
高频全场比赛/网球胜者 series 中，只买 **all-YES** 完整事件篮子。禁止
`one_yes_no_others`，避免再次引入二元伪套利。

样本在 candle 价格读取前按元数据冻结：**942 events / 2,065 markets / 20 天 /
16 series**，其中 761 个二元 event、181 个三元 event；全部恰好一个 YES
winner、共同 close timestamp、互斥、总成交量 >=1,000。16 个 series 覆盖
MLB/WNBA/NBA/NFL/NHL/ATP/WTA/EPL/Serie A/Bundesliga/La Liga/Liga MX/
Eredivisie/UEL/UECL/Brasileiro。PREREG SHA256 为
`fd4aba60ea0d0fe07120c93319852e1fb924d7fe4ecd1b2e289adebf8a21693f`。

正式结果：

| 指标 | 结果 |
|---|---:|
| eligible events | **942** |
| 共同分钟完整 quote 覆盖 | **942/942 = 100%** |
| 每腿 >=5 股活动量覆盖 | **938/942 = 99.58%** |
| 5c edge 下 fills | **0** |
| exact-fee / 2x-fee PnL | **$0 / $0** |
| 官方 verdict | **DATA_BLOCKED** |

由于冻结规则要求至少 100 笔才可称为通过，0 笔按预注册只能记为
`DATA_BLOCKED`。但这并不是缺数据：quote 覆盖 100%、938 个 event 有活跃共同
分钟。post-hoc 成本诊断显示 **0** 个 event 的全 YES cost < $1.00；有 236 个
event 的最小 cost < $1.05，但最接近的
`KXWTAMATCH-26OCT03BEJOSA` 也是 **$1.02**，即 exact fee 后 **-2.0c/share**。
所以这批高流动性体育市场在所有活跃快照上都没有真正的 all-YES 正保底。

`AUDIT.json` PASS，0 errors；独立复核 all-YES-only family、$1 floor、fee、
tick、每腿活动量、半段汇总、gates 和 verdict。没有启动 paper/live arm，
没有降低 5c/100 fills/20 days/10 series/两半段门槛。生产仍 **NO-GO**。

证据：
`data/research/strategy_search_2026-11-01/kalshi_sports_complement_oct1_20_2026-11-04/`。


## 618. Kalshi 体育 in-play 动量/反转训练筛选：四规则全部未过，holdout 未打开（2026-11-04）

在体育 all-YES 套利关闭后，改测完全不同的 in-play 方向。训练窗口固定为
**2026-10-01..10-10**，仅使用前面体育样本中的二元（2-outcome）event，
逐分钟计算 mid price 的 5/15 分钟变化；只预注册四个规则：

| id | lookback | 方向 |
|---|---:|---|
| M5 | 5 分钟 | 动量 |
| R5 | 5 分钟 | 反转 |
| M15 | 15 分钟 | 动量 |
| R15 | 15 分钟 | 反转 |

规则要求绝对 mid move >= 10c；当前与 lookback candle 两侧都必须有双边 quote
且每腿 volume >=5；入场为当前 ask + 1 tick，精确 Kalshi 手续费、1 份、持有到
结算。训练窗口实际加载 **384 个二元 event**，分布在 **7 个 series**；四个候选
都只在其中 **3 个 series** 产生 fills，低于 8-series 门槛。

训练结果：

| id | fills | days | series | exact net | 2x net | event CI95 |
|---|---:|---:|---:|---:|---:|---|
| M5 | 135 | 10 | 3 | **-$10.79** | -$13.27 | [-$21.51, +$0.19] |
| R5 | 135 | 10 | 3 | **+$1.31** | **-$1.26** | [-$9.68, +$12.06] |
| M15 | 136 | 10 | 3 | **-$8.99** | -$11.46 | [-$19.47, +$1.47] |
| R15 | 136 | 10 | 3 | **-$0.55** | -$3.06 | [-$11.07, +$9.92] |

没有任何候选满足预注册的 >=50 fills、>=8 days、>=8 series、exact 和 2x
同时为正。R5 的 exact 正号在 2x fee 下消失，event CI 跨零，且正 PnL 主要
来自一个 series（top series share 77.11%）。因此 **holdout 没有打开**：
`2026-10-21..10-31` 仍未被用于这个方向。

**决策：TRAINING_REJECTED，DROP BEFORE OOS。** 不继续调 5/15 分钟窗口、
10c 阈值、方向或退出方式；不启动 paper/live arm，生产仍 **NO-GO**。

证据：
`data/research/strategy_search_2026-11-01/kalshi_sports_inplay_momentum_2026-11-04/`。


## 619. Kalshi 体育 all-NO 完整事件篮子：422 个活跃事件仍无 0c 保底，TRAINING_REJECTED（2026-11-04）

在体育 all-YES 和 in-play 方向关闭后，测试了一条结构不同但仍合法的方向：
对 `n` 个互斥 sports winner outcome 各买 1 份 **NO**。若恰好一个 outcome
获胜，则赢家 NO 为 0、其余 `n-1` 个 NO 各为 $1，因此保底 payout 是
`n-1`；二元为 `$1`，三元为 `$2`。这不是已禁止的二元
`one_yes_no_others`（其 payout 为 $2/$0），也不是 all-YES。

训练协议在读取 all-NO 成本前冻结，SHA256 为
`1dc7ac04b2ff3bb27d6450dbfbff560c8c77166ddfc1e4650f48b7d4d384566a`。
窗口为 **2026-10-01..10-10 close date**，只复用已审计的体育 metadata
snapshot 和 event-candle cache，holdout `2026-10-21..10-31` **未打开**。

冻结样本：

| 指标 | 结果 |
|---|---:|
| eligible events | **424** |
| eligible markets | **888** |
| 二元 / 三元 event | **384 / 40** |
| close dates / series | **10 / 14** |
| 完整共同分钟 quote 覆盖 | **424/424 = 100%** |
| 每腿 >=5 股活跃共同分钟覆盖 | **422/424 = 99.53%** |

规则为窗口内按时间升序取第一个合格快照；每腿 `1 - yes_bid + 1 tick`、
精确 Kalshi fee、1 份、持有到结算；basket 至少 5c edge；2x-fee stress
必须复用 exact 的同一入场。正式结果在 5c 门槛下 **0 fills**、exact/2x
PnL 均为 **$0**，所有 breadth/economic gates 失败，正式 verdict 为
**TRAINING_REJECTED**。

post-hoc 最低成本诊断确认这不是数据缺失：422 个有效活跃 event 中，
二元最低 all-in cost 为 **$1.030**（best edge **-3.0c**），三元最低为
**$2.035**（best edge **-3.5c**）。**0 个 event** 达到 `n-1` floor，
**0 个 event** 达到 5c edge，因此即使把 edge 门槛临时降到 0c，这批训练
样本也没有候选。诊断仅用于解释，不进入冻结决策。

发布前修复并测试了若干完整性问题：显式校验互斥、恰好一个 winner、2/3 个
唯一 binary ticker、共同 close time；覆盖率只统计入场窗口；2x fee 不再
重新选时点；训练入口校验协议哈希；汇总改为验证 `n-1` floor，而不是继承
all-YES 的 `$1` 字段。`AUDIT.json` 为 **PASS / 0 errors**，独立缓存重算
的 result、Markdown、audit 和两份诊断文件逐字一致。

**决策：TRAINING_REJECTED；holdout 不打开。** 不调 5c、5 股、24h window
或三元范围；不恢复 all-YES、二元 `one_yes_no_others`、in-play momentum、
favorite-NO 或其他已淘汰方向。没有启动 paper/live arm，生产仍 **NO-GO**。

证据：
`data/research/strategy_search_2026-11-01/kalshi_sports_all_no_basket_2026-11-04/`。


## 620. Brazil 2026 runoff count-lag 外部事件复现：单次 5 股交易 exact +$1.866，仅支持 watch-only（2026-11-04）

在本地结构和天气预报方向持续失败后，转向一个完全不同的信息机制：选举计票
本身已经给出近乎确定的赢家，而预测市场尚未完成定价。依据公开论文
*Reading the Count* (arXiv:2611.00338v1)，巴西 2026 总统决选夜 Arvor 的实时
市级外推在计票约 1.53% 时已给 Lula **P=0.998477**，而 Kalshi Lula 合约仍在
约 0.60 成交。

这次实验是**论文发布后的外部复现，不是 OOS**，因此不可能升级为策略。冻结
协议 SHA256 为
`b333ac72353494b174444cffa78979e34e2af218c24263414def8dbd56c2e434`。信号只用
Arvor GitHub commit 的公开时间；成交只用 Kalshi 公共
`KXBRPRES-26-LULA` taker YES trades。

规则：首个 `P>=0.99` 且计票 >=1% 的快照为信号；从信号起 10 分钟内，取第一
个能凑满 5 份的 UTC 分钟，成交价为该分钟实际观察到成交的 quantity-weighted
VWAP + 1c adverse slippage；exact Kalshi fee、持有到结算；另做 2x-fee 和
5% settlement haircut 压力。

复现结果：

| 指标 | 结果 |
|---|---:|
| Arvor commit rows / snapshot files | **85 / 85** |
| Kalshi window trade rows / pages | **7,282 / 8** |
| signal P(Lula) | **0.998477** |
| counted share | **1.530%** |
| signal commit | `2026-10-25T22:14:36Z` |
| 首个 5 股可成交分钟 | `2026-10-25T22:14:00Z` |
| observed VWAP | **0.598740** |
| +1c entry | **0.608740** |
| contracts | **5.00** |
| exact fee | **$0.09** |
| exact net | **+$1.8663** |
| 2x-fee net | **+$1.7763** |
| 5% haircut net | **+$1.6163** |

实际使用的两笔 taker YES 分别在信号后 2.07 秒和 4.17 秒成交，因果顺序成立。
信号后至 `23:24Z`、成交价 <=0.95 的 taker YES 共 **887,283.5 份**，VWAP
0.802719，gross paper capacity **$175,043.85**；但这忽略 depth、market
impact 和单事件集中度，不是可实现收益。

`AUDIT.json` 为 **PASS / 0 errors / source_recomputed=true**：从 94 个原始
缓存文件重新推导信号和首分钟 entry，并验证 fee、压力情景与协议 sidecar。
离线缓存重跑生成一致结果。

**决策：EVENT_STUDY_SUPPORTED_FOR_WATCH_ONLY。** 只有 1 个 event cluster，
且论文已先发布结果，远低于未来 watch-only 所需的 20 events / 10 dates；历史
ask depth 不可得。论文还发现首轮夜市场快于模型、州级外推收益近零，因此该
异常是偶发性的。不启动 paper/live arm，不加杠杆，不放松任何门槛；生产仍
**NO-GO**。

证据：
`data/research/strategy_search_2026-11-01/brazil_runoff_count_lag_2026-11-04/`。


## 621. Polymarket NBA 组合套利 mid 前置筛查：通过 breadth gate，仅允许 watch-only L2（2026-11-04）

在 Kalshi 体育结构篮子和 Brazil count-lag 之后，测试了论文
*Arbitrage Analysis in Polymarket NBA Markets* (arXiv:2605.00864) 的支付恒等式：

```text
买 favorite moneyline YES + 买 underdog spread YES
最差结算至少回收 $1
```

该实验只使用公开 `epinnock/polymarket-nba` 2025-26 数据，明确不做可执行性
宣称。冻结协议 SHA256 为
`ef105b3c621f25ce0014a0e7b0c97d60ec2b1231ea6405f31b48b2b867bdc867`。
关键规则：只使用每个二元市场的 first-outcome token，另一侧仅在同一市场内用
`1-p` 推断；赛前 60 分钟选 favorite 和主 spread line；UTC 分钟末严格 as-of，
quote 最大 90 秒；两条腿的市场都必须在评估分钟前 300 秒内出现真实成交；
连续 2 分钟 proxy cost `<=0.97` 才算确认 episode；开赛后 2 小时以外的
`late_uncertain` 不进入决策。

最终覆盖 **1,363** 个 eligible game、**1,293** 个可构造 pair，其中
**1,117** 个 pair 至少有一个双边成交活跃分钟（86.39%）。确认 episode
**247** 个，分布在 **134** 场、**88** 个比赛日；其中 **129** 场有
in-game-active episode。冻结的 20 场 / 10 日 / 10 场 in-game 门槛通过。

这次筛查修复并保留了以下问题：

- 公开价格只有 first-outcome token；初始协议误要求第二 token，导致零配对；
- spread 的 first-outcome 是 favorite-side，dog-side 必须同市场取补码；
- 长时间不变的 `0.5` 是空盘/无成交 stale book，不能当 live quote；
- 同一 DuckDB connection 的两个流会互相覆盖结果；
- `preserve_insertion_order=false` 下 event 流未显式排序，曾产生非确定结果。

两个错误 run 分别保存在 `INVALIDATED_RUN_1/` 和 `INVALIDATED_RUN_2/`，
均不得作为证据。修复后两次全新 replay 的 result、event summaries、episodes
和 selected pairs **逐字一致**。

边界仍然很强：公开数据没有 ask depth；mid `<=0.97` 不代表可执行 edge；
moneyline trades coverage 有 908/1,293 为 capped。这里没有 PnL、fills、
fee、depth 或资金容量结论。

**决策：`WATCH_ONLY_L2_PREREG_REQUIRED`。** 不启动 paper/live arm，不交易，
不加杠杆，不放松 gates；生产仍 **NO-GO**。唯一允许的下一步是另立冻结的
只读 top-of-book/L2 watch，用真实 ask、displayed depth 和持续时间验证。

证据：
`data/research/strategy_search_2026-11-01/polymarket_nba_mid_prescreen_2026-11-04/`。


## 622. Polymarket NBA L2 watch-only 采集器启动：只读、7 天自停、无下单路径（2026-11-04）

NBA mid-price 前置筛查通过 breadth gate 后，按预注册规则启动了独立的
**read-only L2 watch**，而不是 paper/live arm。协议 SHA256 为
`63e42dc3dd131987bad56313b5e944131591dfb935cbef0f2aec8cad780feb18`。

规则：

- 只监听 Gamma NBA series `10345` 的完整 game event；
- 赛前 `T-30m` 锁定每场一个 pair：favorite moneyline YES + underdog spread YES；
- 5 秒轮询选定两腿的 CLOB `/books`，记录 best bid/ask、displayed size 和 top levels；
- ESPN scoreboard 每 10 秒刷新；状态超过 30 秒即 fail-closed；postgame 停止；
- episode 至少同时满足：raw edge >=1c、bottleneck >=5 shares 且 >=$10 notional、
  连续 3 个快照、持续 >=10 秒；
- 7 天自停；没有 watchdog 集成，没有paper/live arm，没有私钥/钱包/下单代码。

发布前验证：两套新测试 28 passed，全仓 pytest **2383 passed in 96.69s**，
compileall 和 `git diff --check` 均通过；`--once` 干跑正确识别当前 **14** 场
NBA game event，并用真实当前盘口手动验证 favorite/main-line 选择和
top-of-book/depth 计算。修复了 normalized universe 的 event id 映射 bug。

普通 `nohup` 子进程被宿主环境回收，因此改用 detached tmux session
`polyweather-nba-l2` 持久化。启动后 PID 44017，心跳连续推进，初始 RSS 约
126 MB，swap 约 4.56 MB，errors 为 0。旧 27-arm、target-v4、failed b250、
两个 terminal-failed 120h finalist 均未恢复。

**当前状态：`DATA_COLLECTING`，不是策略结论。** 采集满独立样本后必须用
另立的冻结 evaluator 重算 episode，门槛仍是 20 场 / 10 个比赛日 / 10 场
in-game，且 in-game quote coverage 中位数 >=0.8。没有 PnL，没有可执行 fills，
生产仍 **NO-GO**。

证据：
`data/research/strategy_search_2026-11-01/polymarket_nba_l2_watch_2026-11-04/`。
