# poly_weather

Polymarket 天气预测市场的量化研究。目标是复现/超越一个已验证盈利的做市账户
(`0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D`, 总盈亏 +$38.2K / 总交易量 $4M)。

## 结论速览

- 该账户做的是**天气温度阶梯市场的双边做市套利**, 不是"预测天气"。
- 100% 只买入(0 卖出): 在同一档位同时低价买 Yes 和 No, 两腿成本之和 < $1 时
  立刻 `MERGE` 换回 $1, 锁定差价。
- 成交有**两个渠道**, 且互补撮合是主渠道: taker 砸买价(11%) +
  taker 买对侧触发铸币配对(67%, 我们挂的 Yes 单被"买 No 的 taker"吃掉)。
- 天气市场**只对 taker 收 5% 手续费**, maker 免费且有 25% 返佣 —— 所以必须做 maker。
- 实测双边价差中位数 **2.00%**; 盈亏平衡要求双腿同时成交概率 **r > 1/3**,
  反推该账户 r ≈ 0.67。
- 以 $30k 资金计, 模型给出约 **$200/天** 净利, 与目标账户的 ~$180/天吻合。

详见 [ANALYSIS.md](ANALYSIS.md)(对手方行为拆解)、[FINDINGS.md](FINDINGS.md)(阶段结论)
和 [PLAN.md](PLAN.md)(路线图)。

## 快速开始

```bash
python3 scripts/status.py             # 一条命令看全局(进程/磁带/天气/影子盘/r)

# 常驻采集(后台, 跨轮存活)
python3 scripts/recorder.py --minutes 1440 --book-every 120   # 盘口 + 实时成交
python3 scripts/sweeper.py  --minutes 1440 --workers 4        # 权威成交(逐市场全量)

python3 scripts/weather.py            # 49 城预报 + 档位 p_yes
python3 scripts/scan.py               # 扫描当前 edge, 存快照
python3 scripts/fill_model.py         # 双渠道填充模型 → r
python3 scripts/shadow.py --minutes 1440 --cycle 90   # 影子纸面做市
python3 scripts/audit_fills.py        # 逐笔审计影子盘成交
python3 scripts/report.py             # 影子盘 P&L / 风险报告
python3 scripts/live.py --check       # 实盘连通性检查(只读)
python3 scripts/live.py               # 实盘 dry-run(打印将要下的单)
python3 scripts/simulate.py           # P&L 模型 + 敏感性分析
```

## 环境说明

本机所有 `*.polymarket.com` 直连均超时(DNS 污染), 全部 API 调用经
`scripts/pmlib.py` 走 `smart-search` 代理抓取并本地缓存。

## 目录

| 路径 | 说明 |
|---|---|
| `scripts/pmlib.py` | 抓取层(代理 + 容错 JSON + 缓存) |
| `scripts/scan.py` | 盘口扫描 / 事件拉取 |
| `scripts/recorder.py` | 常驻盘口 + 实时成交流采集 |
| `scripts/sweeper.py` | 逐市场权威成交采集(完整层) |
| `scripts/fill_model.py` | 双渠道填充模型 → r |
| `scripts/weather.py` | 天气层(49 城预报 → 档位概率) |
| `scripts/quote_engine.py` | 报价引擎(edge 过滤 + 天气门控) |
| `scripts/shadow.py` | 影子纸面做市 |
| `scripts/status.py` | 全局状态面板 |
| `scripts/audit_fills.py` | 影子盘成交逐笔审计 |
| `scripts/live.py` | 实盘执行层(dry-run 默认, 需显式确认) |
| `scripts/calibrate_weather.py` | 天气模型对已结算市场校准 |
| `data/tape/` | 盘口/成交/universe 磁带 |
| `data/weather/` | 城市表/预报/档位概率 |
| `data/shadow/` | 影子盘状态与事件 |
