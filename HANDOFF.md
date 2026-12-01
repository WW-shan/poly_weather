# HANDOFF — 下一轮目标复制回测

## 当前状态

- **研究状态：** `WAITING_FOR_COLLECTOR_DATA`
- **生产状态：** `NO-GO`
- **订单 / 签名 / 凭据读取：** `0 / 0 / 0`
- **上一运行任务：**
  `data/research/target_behavior_replication_2026-11-04/continuous/target_active_l2_universe_20261129T231603Z`
- **当前/最近 session：** `848e85cc477c41b6864eb7e493b7e90a`
- 启动：`2026-11-30T10:47:37.905742Z`
- 预计自然停止：`2026-12-01T10:47:37.905742Z`
- 启动门：5,214/5,214 ready，34/34 physical lanes，费用完整，零 gap/reconnect/error

## 新的研究计划

完整预注册草案：

`docs/NEXT_RESEARCH_PLAN_2026-12-01.md`

核心修正：

1. maker 手续费按 **0**，只有 taker 才按真实 fee schedule 计费
2. 不再把 0.5c/1c fee stress、3x queue、50% fill 等防御性假设叠加进主 gate
3. 回测改成目标式 **5 股、小单、多桶、24–48h、宽覆盖、pair completion**
4. target-replication 使用自己的研究门，**不使用 3.83c 生产门**
5. 主结果只使用一个可解释的现实执行基准，其他压力只做单变量附录

## 数据到位后的动作

1. 先完成当前 session 的 admission：complete/clean、replay 21/21、
   trade coverage 27/27、boundary/fee 11/11。
2. 只使用 **2026-12-01 之后的新数据**，不得复用已检查过的旧窗口。
3. 验证目标 activity 精确窗口和 cursor complete。
4. 冻结 PREREG、manifest 和代码 SHA-256。
5. 按计划只跑一次主基准。
6. 输出 `TARGET_REPLICATION_PASS_RESEARCH_ONLY`、`TARGET_REPLICATION_FAIL`
   或 `DATA_INCOMPLETE`。
7. 不调参、不扩窗、不补旧数据、不上真钱。

## 不要做

- 不要在采集器尚未产出干净新数据时提前回测
- 不要先看结果再决定窗口
- 不要把旧 10 月/11 月窗口重新包装成新 confirmation
- 不要把 paper/PnL 结果当成实盘授权