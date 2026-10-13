# scripts

| 脚本 | 作用 |
|---|---|
| `pmlib.py` | 数据访问层：经 SOCKS5 代理(默认 `127.0.0.1:10808`)访问 gamma / clob / data-api，带缓存与容错 JSON |
| `scan.py` | 扫描全部活跃天气市场，用**真实 CLOB 盘口**算 maker 套利 edge，存快照到 `data/snapshots/` |
| `analyze_edge.py` | 基于 gamma 快照的静态 edge 分析 |
| `analyze_regimes.py` | edge 按「距结算时间 / 价格区间 / 流动性」切片 |
| `quote_engine.py` | **报价引擎**：把盘口转成双边挂单，含逆向选择过滤 + 库存偏斜 + 名义上限 |
| `recorder.py` | 实盘磁带采集：定时抓全量盘口 + 全局成交流(过滤到目标市场)，写入 `data/tape/` |
| `fill_model.py` | 从磁带反推**做市成交率 r**（策略盈亏平衡点 r=1/3） |
| `simulate.py` | P&L 模型与敏感性分析 |
| `collect_events.py` | 拉取全部活跃天气事件 |
| `load_all.py` | 汇总已抓取的目标钱包历史 |
| `watch.py` | 定时调用 scan 攒 edge 时间序列 |

环境变量：`PM_PROXY` 覆盖默认代理地址。
