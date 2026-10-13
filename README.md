# poly_weather

Polymarket 天气预测市场的量化研究。目标是复现/超越一个已验证盈利的做市账户
(`0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D`, 总盈亏 +$38.2K / 总交易量 $4M)。

## 结论速览

- 该账户做的是**天气温度阶梯市场的双边做市套利**, 不是"预测天气"。
- 100% 只买入(0 卖出): 在同一档位同时低价买 Yes 和 No, 两腿成本之和 < $1 时
  立刻 `MERGE` 换回 $1, 锁定差价。
- 天气市场**只对 taker 收 5% 手续费**, maker 免费且有 25% 返佣 —— 所以必须做 maker。
- 实测双边价差中位数 **2.00%**; 盈亏平衡要求双腿同时成交概率 **r > 1/3**,
  反推该账户 r ≈ 0.67。
- 以 $30k 资金计, 模型给出约 **$200/天** 净利, 与目标账户的 ~$180/天吻合。

详见 [ANALYSIS.md](ANALYSIS.md)(对手方行为拆解) 和 [PLAN.md](PLAN.md)(路线图)。

## 快速开始

```bash
python3 scripts/collect_events.py     # 拉取全部活跃天气事件
python3 scripts/scan.py               # 扫描当前 edge, 存快照
python3 scripts/simulate.py           # P&L 模型 + 敏感性分析
python3 scripts/watch.py --interval 300 --count 288   # 24h 连续快照
python3 scripts/load_all.py           # 汇总已抓取的钱包历史
```

## 环境说明

本机所有 `*.polymarket.com` 直连均超时(DNS 污染), 全部 API 调用经
`scripts/pmlib.py` 走 `smart-search` 代理抓取并本地缓存。

## 目录

| 路径 | 说明 |
|---|---|
| `scripts/pmlib.py` | 抓取层(代理 + 容错 JSON + 缓存) |
| `scripts/scan.py` | edge 扫描器 |
| `scripts/simulate.py` | 策略 P&L 模型 |
| `scripts/watch.py` | 定时快照 |
| `data/` | 抓取到的原始数据 |
| `data/snapshots/` | edge 时间序列 |
