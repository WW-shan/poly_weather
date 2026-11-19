# V4 纯 NO 历史策略结论

- **生成时间（UTC）：** 2026-11-19T17:48:36Z
- **结论状态：** `REJECTED / NO-GO`
- **历史回放：** `runs/strategy_lab_20261119T173006Z`
- **预注册：** `PREREGISTRATION.json`
- **研究方式：** 本地历史 tape 回放；**不等待前向样本**
- **订单 / 签名 / 凭据读取：** `0 / 0 / 0`

## 1. 采集与运行边界

运行时只应存在一个研究采集器入口：

```text
launchd: com.polyweather.research-collector
entry:   python3 scripts/research_collector.py run
```

采集器负责 `books`、`realtime_trades`、`print_history`、`universe`、
`weather`、`resolution_times` 和两个研究钱包的增量同步；`data/tape` 原地
编目，不复制第二份。旧的前向观察进程不属于本回测闭环；本次审计时没有发现
仍在运行的仓库相关观察进程。研究证据和 `data/tape` 保留，不依据本次清理
删除可复现实验输入。

## 2. 两个钱包给出的可检验假设

- 目标钱包：被动 NO carry 主要集中在 `0.80-0.90`，`0.90-0.95` 只应作为
  较小 sleeve；YES 只能用于已持有 NO 的 pair completion。
- `@hightemptation`：更偏高频 NO 库存/价差周转，利润主要不在 `0.97+`；
  公开成交窗口显示直接跟随存在严重的容量和队列选择问题。

因此 V4 只测试两个预先冻结的纯 NO 组合，不把“跟单”或“merge”当作独立 alpha：

1. `core_080_090_q3`：NO `0.80-0.90`，size 300，pair completion，3x queue
   stress。
2. `dual_050_090_q3`：核心 sleeve 加 NO `0.50-0.80` size 100，两个 sleeve
   都只做 NO initiation。

两个场景都开启了 `--q-no-only` / `--low-no-only`。重算后的
`fresh_yes_without_prior_no` 为 0；如果有先买 YES 的违规成交，runner 必须把
结果标为 failed，而不能继续当作完成结果。

## 3. 历史结果

窗口是预先冻结的连续历史切片；结算在报价窗口之后单独给出缓冲，不使用未来
可交易价格。

| 窗口 | 场景 | Fills | Net PnL | ROI | Mark DD | Settlement |
|---|---|---:|---:|---:|---:|---:|
| development | core_080_090_q3 | 163 | +70.40 | +5.07% | 405.84 | 100.00% |
| validation | core_080_090_q3 | 159 | -126.01 | -10.16% | 418.20 | 100.00% |
| latest | core_080_090_q3 | 195 | +96.45 | +7.09% | 298.99 | 100.00% |
| development | dual_050_090_q3 | 1,129 | -191.27 | -3.31% | 643.14 | 100.00% |
| validation | dual_050_090_q3 | 961 | -251.75 | -4.55% | 1,036.60 | 100.00% |
| latest | dual_050_090_q3 | 847 | +78.67 | +1.91% | 407.00 | 93.81% |

## 4. 判定

V4 的冻结规则要求每个场景在三个窗口都为正，且结算覆盖至少 99%：

- `core_080_090_q3` 在 validation 为负，**失败**。
- `dual_050_090_q3` 在 development 和 validation 为负，latest 的结算覆盖只有
  **93.81%**，同样**失败**。
- 两个场景都没有通过；因此不能声称两钱包策略已被复制，也不能用它做真实下单。

这是一个有效的负结果，不是“数据还没等够”。继续在同一批窗口上调 band、size
或 queue 参数没有证据价值，且会扩大多重试验偏差。

## 5. 证据限制

- 这是历史 tape 上的 queue-stress 回放，不是前向样本，也不是实盘成交。
- 结算覆盖使用本地结算缓存的 coarse causal fallback；exact resolution
  timestamps 不完整时不能把未结算头寸当成零风险。
- 报告中的 NO-leg band attribution 是 fill-level 归因，排除 YES hedge、
  merge 和 cash recycling，不能与组合总 PnL 强行对账。
- 公开 activity 不包含 maker/taker 角色、挂单/撤单、队列位置或钱包签名意图。
- `@hightemptation` 的公开成交跟随回放显示容量选择严重；目标价上界不是可执行
  收益承诺。

## 6. 下一步

不启动新的三天前向等待。下一步只做两件事：

1. 让唯一采集器继续积累新的可回溯 tape。
2. 在新的、与上述窗口不重叠的历史切片上预注册一个机制问题，优先检查
   “单桶事件是否比连续温度 ladder 更差”，然后再决定是否值得做新的本地回放。

在此之前，生产结论保持 **NO-GO**。
