# scripts

## 采集层 (常驻, 后台存活)
| 脚本 | 作用 |
|---|---|
| `recorder.py` | 盘口快照(默认 120s) + 全局成交流头(实时层)。主/extra book 默认预算 90s/8 workers 与 60s/4 workers；不可报价盘口写独立 `books_empty.jsonl` / `nonweather_books_empty.jsonl` sidecar，不改变主 tape schema。每个快照先 fsync tombstone sidecar、再 fsync 主 tape、最后原子写 `books_commit.json` 回执；30min 滚动刷新 universe, 写入 `data/tape/books.jsonl` / `trades.jsonl` |
| `sweeper.py` | **权威成交层**: 逐市场拉完整历史(`?market=`), 并集即完整磁带 → `data/tape/gt.jsonl` |
| `pmlib.py` | 数据访问层: 经 SOCKS5 代理访问 gamma/clob/data-api, 带缓存与容错 JSON |

## 分析层
| 脚本 | 作用 |
|---|---|
| `scan.py` | 扫描活跃天气市场, 用真实 CLOB 盘口算 maker edge, 存快照 |
| `fill_model.py` | **双渠道填充模型**(直接砸买价 + 互补铸币) → 成交率 r (盈亏平衡 1/3) |
| `book_tape.py` | 主数值 tape + tombstone sidecar 的统一时间序 reader；所有回放/研究/估值读取器必须通过它清旧报价 |
| `weather.py` | 天气层: 49 城坐标/预报/档位 p_yes (含逐城市偏差校正) |
| `calibrate_weather.py` | 用已结算市场回归站点-网格偏差与 σ → `data/weather/bias.json` |
| `simulate.py` | P&L 模型与敏感性分析 |
| `analyze_edge.py` / `analyze_regimes.py` | 静态 edge 与切片分析 |
| `load_all.py` | 汇总已抓取的目标钱包历史 |
| `target_pnl.py` | 参考地址**真实**总账: `Σ realizedPnl + Σ cashPnl`（资料页 headlinePnl 是 realized-only） |
| `target_conversions.py` | 解码目标 373 笔 neg-risk CONVERSION 的 indexSet/amount，证明是公平价值中性调仓 |
| `target_ops.py` / `compare_target.py` | 目标 vs 我们的成交节奏、size、pair/merge 延迟对比 |
| `target_execution_pnl.py` | 把目标成交按 book 相对位置分类，并连到已结算 NO 结果，检验深挂是否有 edge |
| `target_fair_edge.py` | 把目标 BUY 成交对齐到 decision-time `q_pyes` 与最终 0/1，比较目标实际持有到期和模型预期，按 side/价格/模型 edge 拆解 |
| `target_pair_attribution.py` | 拆目标双边条件 P&L 为 pair lock 与 residual，按赢家/YES 价带/月份归因，并列出 open 尾仓 |
| `target_activity_econ.py` | 从活动流水 + MERGE + 残腿结算重建目标真实 P&L，避免 closed 腿 realizedPnl 的 merge/残腿选择偏差 |
| `target_snapshot.py` | 并发抓取目标 closed/open/activity，三路全部校验成功后才原子发布同一时点快照；失败不保留半成品 |
| `target_ledger_audit.py` | 审计同一时点快照的 overlap、marks、activity 现金流与 manifest 哈希；现金/结构性转换分离，只能给出 `PARTIAL` 而非伪完整对账 |
| `adverse_selection.py` | 成交后 10m/1h mid markout 与按城市逆向选择统计，输出 target-replication gate 消费的 `overall` JSON |
| `target_residual_robustness.py` | 对目标 pair lock/residual 做月度 cohort、event-cluster bootstrap、top 条件集中度和 regime 拆分的稳健性审计 |
| `target_no_favorite_band.py` | 按首腿 NO 价格带拆目标活动窗（支持 8 窗 JSON 或全部 24h activity），检查 0.80-0.90 / 0.50-0.70 等带是 pair lock 还是 residual 驱动 |
| `audit_share_conservation.py` | 独立重建活动流水的每条件 YES/NO 股数，检查负股数、MERGE/REDEEM 超卖、CONVERSION 未归因，并可与当前 positions 对账 |
| `target_horizon_size.py` | 按距关市时间和成交股数拆目标 clean NO，检查 12–48h 的选桶、胜率与 size 上限 |
| `target_sleeve_prior.py` | 从全部活动窗口重算目标精确价格带/时距 sleeve，按城市-日期事件做 bootstrap |
| `target_prior_haircut.py` | 把目标 sleeve 严格结算先验按本地回放的实际 clean NO 股数做 haircut（排除配对条件，未决不补） |
| `oos_watch.py` | 等正式 10-24/10-25 cohort 各自覆盖到 95% 后自动跑冻结的 base5/base10/q8892 1×/2× OOS 回放并写 marker |
| `gate_watch.py` | 每 10 分钟调用冻结的 forward gate runner，到 120h 自动判定所有运行臂；已判定 marker 跳过 |
| `target_copy_signal.py` | 测试“目标买入后延迟同价挂单”的跟随策略，区分信号 edge 与目标自身队列 edge |
| `settle_rates.py` | **干净回放**的逐腿结算率（per-print cap 去重）；只有 >=0.60 的腿正 EV |
| `settle_projection.py` | 用 `settle_rates` 的干净费率投影各 arm 残余结算 |
| `arm_econ.py` | 单表: merge + 结算投影 + net/vol + net/day + 彩票尾巴/保险仓 |

## 执行层
| 脚本 | 作用 |
|---|---|
| `quote_engine.py` | 报价引擎: edge 过滤 + 天气门控(只挂胜方腿) + 配对补全 + 库存偏斜 + 敞口上限; 最终不变量保证合法 tick、严格低于卖一、禁止 0 价 |
| `shadow.py` | **影子纸面做市**: 真实盘口+真实成交回放, 输出 fills/merges/realized/MTM |
| `combined_shadow.py` | 两 sleeve 共享库存/敞口/事件/城市上限的前向影子引擎；支持 NO-only initiation、held-NO pair completion、冻结 research config 指纹 |
| `combined_historical_replay.py` | 同口径八窗历史回放，支持 q/low 价格带、队列倍数、真实 0/1 结算、`--resolution-times` 因果 cutoff、cutoff mark 和冻结 tape 路径 |
| `carry_gate.py` | carry 前向门: realized/unit edge/equity/已实现现金 cashDD/结算覆盖, 并输出逐日、到期 cohort、事件集中度；盘口 maxDD 仅诊断 |
| `audit_fills.py` | 逐笔审计影子盘成交(对照真实成交流与报价区间) |
| `repair_replay.py` | 按 print 总量封顶重放账本,修正重启导致的旧 print 重复成交 |
| `cohort_bounds.py` | 枚举未结算条件,给出修正账本下 Δbatch 的方向区间 |
| `live.py` | 实盘执行层: 默认 dry-run; `--live --confirm-live` + 私钥才真实下单 |
| `live_combined.py` | q+low 双 sleeve 实盘执行器: 与影子盘共用报价/预算/事件 cap; 启动 scope/pending 保护、单次 live 也撤单; 默认 dry-run |
| `live_heartbeat.py` | 实盘 SDK 订单心跳: 4s 发送、失联禁新单、交易所 10s 超时撤单兜底 |
| `live_ledger.py` | 实盘 append-only JSONL 账本、fill 去重、重启游标恢复、pending merge/redeem 活动确认、钱包 trades/positions/orders/activity 对账 |
| `live_evidence_audit.py` | 真钱前只读证据审计：只报告 credential presence、account-confirmed fills/order IDs/partial/reject/fee/queue 缺失，不读取/打印 secret，不下单 |
| `target_replication_gate.py` | 独立的 30 天 target-replication 研究门：cutoff booking-time 重放、positions/cash/realized 对账、fills/events/coverage/realized-cash drawdown/condition-level pair/merge/residual/markout、prereg/start/code/tape 字节绑定；终态 JSON/marker 只用于 PASS/FAIL，不是生产门绕过路径 |
| `target_v4_checkpoint.py` | v4 的 24h/72h 初步验收：预注册早期阈值、短暂 SIGSTOP 冻结、生成 markout、`HARD_STOP/WATCH/CONTINUE`；硬失败暂停 v4，不改变正式 30 天 gate |
| `live_parity_report.py` | 实盘 ledger fill 与纸面 events/position 的逐笔价格/数量/时间窗对比(只读诊断) |
| `combined_live_preview.py` | combined live 共享报价计划与影子快照逐行 parity 审计(只读) |
| `refresh_paper_live_parity.py` | 可重复地刷新 paper/live 证据快照: 从 state dir 自动推断 profile，拒绝 profile/state mismatch，输出报价 parity、逐笔 fill 审计、前向门禁状态(只读) |
| `aggregate_replay_evidence.py` | 重新生成 37 窗 scope 汇总，强制窗口唯一性/算术闭合，并显式区分 realized edge 与 total edge |
| `realized_drawdown.py` | 仅按明确 0/1 最终结算与已完成 merge 重建现金 P&L/回撤；缺失/未来结算保持 unresolved，并输出最差独立窗口而非拼接曲线 |
| `audit_active_data.py` | 只读扫描活跃 raw/weather cache、gt/trades/books/universe_hist、p_yes、settled cache 和 shadow 账本 |
| `fetch_resolution_times.py` | 从 Gamma `closedTime` 抓取真实市场关闭时间，生成回放用的结算时间 sidecar；缺失必须保持缺失，不能猜 |
| `fetch_gamma_markets.py` | 为固定 condition 集合保存紧凑的 Gamma 原始结算证据（closedTime、endDate、outcomes、outcomePrices、UMA 状态），供独立对账 |
| `audit_replay.py` | 不依赖回放内部记账，从 fill log 独立重算 merge/settlement/库存与逐周期 fresh-book maxDD；从 books 独立重建 cutoff fresh/stale/unknown mark、逐笔 quote bid/ask 原始行；并核对 tape print、wallet/side、book age、tick、post-only、settle grace、到期 winner 的 resolution 覆盖和现金对账 |
| `audit_resolution_supplement.py` | 把每个有成交条件的 Gamma winner/closedTime/endDate 与 settled cache、resolution sidecar、回放 settled map 逐项对账；防止缓存自身漏 winner 时审计静默通过 |
| `status.py` | 一条命令看全局(进程/磁带/天气/影子盘/r) |

## 工具
| 脚本 | 作用 |
|---|---|
| `collect_events.py` | 拉取全部活跃天气事件 |
| `watch.py` | 定时调用 scan 攒 edge 时间序列 |
| `verify_capture.py` | 全局成交流 vs 逐市场真值, 测捕获率(实测 49%) |

环境变量: `PM_PROXY` 覆盖默认代理 (默认 `socks5h://127.0.0.1:10808`);
实盘另需 `PRIVATE_KEY` / `POLY_FUNDER` / 可选 `POLY_SIG_TYPE`。
