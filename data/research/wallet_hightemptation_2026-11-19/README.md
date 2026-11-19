# Wallet research: @hightemptation

本地、只读、可复现的钱包行为与执行回测包。

## 文件

- `FINDINGS.md`：结论、价格带、尾部风险和可复制性判断；
- `RUNBOOK.md`：采集、结算元数据、目标价回测、公开成交回测命令；
- `SOURCE_AUDIT.json`：输入哈希、完整性、限制；
- `raw/activity.jsonl`：12,724 条公开活动；
- `raw/markets.jsonl`：5,037 个 CLOB condition 元数据；
- `raw/resolution_times.json`：Gamma `closedTime`；
- `raw/public_prints_no_le95_w300.jsonl`：目标信号后 300 秒的公开成交窗口；
- `analysis/ANALYSIS.json`：目标自身经济和价格带；
- `analysis/REPLAY_SUMMARY.json`：目标价填单回测矩阵；
- `analysis/PUBLIC_TAPE_SUMMARY.json`：公开成交可成交性摘要；
- `replay/`：各策略的结果；
- `public_tape/no_le95_grid/RESULTS.json`：公开反向成交匹配回放；
- `SHA256SUMS`：本包内证据哈希。

## 当前判断

**有研究价值，不等于可直接复制。**

参考价值来自：50 城市分散、NO 折价/凸性、快速库存周转和分层风险。
不能直接照抄的原因是：公开数据不显示 maker/taker、挂单、队列和撤单；
0.97+ 价格带在 1c/边后基本没有 edge；公开成交窗口只能支持很小一部分入场。

详细数字见 `FINDINGS.md`。
