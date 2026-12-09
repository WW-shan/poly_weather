# poly_weather

Polymarket 天气预测市场的量化研究。参考账户
`0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D`。

> **2026-12-09 当前采集边界（取代下文所有“运行中 collector”表述）：**
> 通用 Rust collector 当前未运行，也没有候选 MM 窗口。全量 weather、
> `shard_size=50` 和 `min_volume_24h=1000` 流动性子集都在严格的
> public-hash/BBO continuity 门失败；问题不是采集天数不足，而是公开 L2
> 没有 exchange sequence，且 fallback 无法验证每一个已应用的盘口事件。
> 当前标签保持 **`DATA_BLOCKED` / `PNL_PENDING` / `NO-GO`**。详见
> `docs/MM_DATA_FEASIBILITY_2026-12-09.md` 和 `rust/README.md`。
> 旧 Python collector、launchd/systemd supervisor、锁、raw HTTP cache 和
> 一次性 startup stream 均未运行，且相关运行时垃圾已清理；保留的
> `data/tape` 只服务现有 target/universe 研究，不能冒充完整 MM tape。

> **2026-11-06 20:2x CST 当前边界（研究暂停 + 资源归档清理）：**
> 研究执行已暂停，**不得自动重启** recorder / sweeper / watchdog /
> paper probe。Stage AL 链上成交后 paper-copy 重试为 **`DATA_INCOMPLETE`**：
> 2026-11-06T01:35:28Z 启动、02:11:03Z 停止，只有 **104 signals / 20 fills /
> 100 shares / $45.645 notional / $0.79957 fees**，没有 `SUMMARY.json` 或最终
> manifest；它不能作为完整前向证据或 PnL 结论。旧的 01:34Z 启动为零信号，
> 继续隔离。生产仍 **NO-GO / 不上真钱 / 不加杠杆**；实盘提交 **0**、
> live-account signature **0**。研究状态以
> `data/research/target_behavior_replication_2026-11-04/RESEARCH_STATUS_2026-11-06.md`
> 为准，资源边界以 `data/research/cleanup_2026-11-06/README.md` 为准。
>
> **本轮资源清理：** 已将 **1,837** 个 raw HTTP 缓存归档为 **35.4 MB**
> zstd（逐文件 SHA 校验），4 个非依赖根日志 gzip 归档，删除 **605** 个
> Python/pytest 缓存、22 个空锁文件、4 个已确认死亡的 PID 标记和 2 个
> LaunchAgent 副本；恢复了一个被测试直接依赖的 `logs_post_settle.txt`。
> 最终净减 **369,226,967 bytes（352.12 MiB）logical /
> 373,574,436 bytes（356.27 MiB）allocated**。`data/tape/**` 6.2 GiB 原样保留，
> 没有重启任何采集器、watchdog 或策略进程。完整记录见
> `data/research/cleanup_2026-11-06/README.md`。

> **2026-11-06 当前边界（Stage AI 正式跑 + Stage AJ 权威分母）：**
> Stage AI 四小时正式跑已完成且运行链路稳定：**0 实盘提交、0 live-account
> signature、0 stale-RTT plan/fill**；但目标订单覆盖率仅 **398/819 =
> 48.60%**，因此该 artifact 对策略和 PnL **失效**。Stage AJ 已补齐 **374**
> 个缺失目标交易、解码 **612** 个区块时间，将 **819 fill rows / 788 unique

> **2026-11-23 当前数据采集边界（取代上方所有旧“当前运行态”表述）：**
> 采集器已收窄为冻结回测真正需要的一个市场族：只收集
> `highest-temperature`，入场门槛为 24h 成交额 **>= $500**；最新实时
> universe 为 **391 个条件 / 782 个 token**，最低 vol24 约 **$501.48**，
> 0 个低于 $500，0 个非目标市场族。低温、降水、雪和非天气市场均不采集。
> 已过 `endDate` 但 Gamma 仍返回 `acceptingOrders=true` 的市场不会仅因日期
> 被删除；它们必须由明确的 closed/inactive 状态才能退出。
> 历史状态（已被通用 Rust 采集器取代）：当时唯一长驻任务是
> `com.polyweather.research-collector`（父进程 + recorder + sweeper + L2）。
> 该 Python 采集器现在保留为研究/对照代码，未安装、未运行；当前部署见
> `rust/DEPLOY.md`。
>
> 当前 L2 使用 session-qualified 文件
> `data/tape/l2/events_YYYYMMDD_<session_id>.jsonl`；旧 daily 文件只保留为
> 历史可读材料，不能作为单会话洁净边界。
>
> 当前 L2 会话为 `427fdcb064c3466fb9e73d36606d76c8`，最近检查为
> **766/766 ready、0 missing、0 errors、0 buffer drops、0
> repair-required**。前一会话 `8babb8b60b6d4846a538432fe68a80a8` 已自然
> 完成 30 分钟并写出 `session_complete=true`；其 stop 后 universe 已滚动到
> 391/782，因此它只是洁净 bounded sample，不是 current-universe 完整样本。
> 回测必须把 server-time overlap 作为不完整证据处理，不能当作洁净深度。
> 553d 干净会话的最新 server-time 重建仍为 **21,380/39,663 可用、1,660 顶层
> 不一致**，95% server-book provenance 门 **未通过**。因此整体数据仍为
> **DATA_INCOMPLETE**，生产仍为 **NO-GO**，私人 own-order
> queue/fill/fee 证据仍是外部阻塞。
>
> 资源清理包在 `data/research/cleanroom_20261122T224442Z/`（checksums 已验证）；
> 当前磁盘约 **108 GiB used / 325 GiB free**，当前采集家族 RSS 约
> **285 MiB**。全量回归为 **3,637 passed, 52 skipped, 0 failed**，
> max RSS **330,776,576 bytes**，0 swaps。

> orders / 241 conditions** 全部对账，**0 amount mismatch、0 decode error、
> 11 个未上链目标尝试单独排除**。独立审计 **28/28** 通过。
>
> 关键结果：pending 覆盖是交易级选择而非随机抽样，**356** 个目标交易全可见、
> **374** 个全缺失、**0** 个混合；**57** 个真实双侧条件中只有 **32** 个在
> 可见子集里保持双侧（16 个被看成单边、9 个完全不可见），pair-completion
> coverage 仅 **56.14%**。目标本 window 全为 BUY，**724 maker / 95 taker**；
> realized gross pair lock 为 **+$26.17 before fees/settlement**，不是策略
> PnL。pair 完成以 maker→maker 为主（42/57），中位间隔 **62.4 分钟**，说明
> 目标主要是被动配对库存构建，不是成交后即时 taker copy。全量回归
> **3,066 passed, 5 skipped**，`compileall` 与 `git diff --check` 通过。
> Stage T 的冻结 forward 也在 2026-11-06 再次刷新：**32/39 = 82.05%**
> 已结算，剩余 7 个 Nov-6/Nov-5 条件；82 fills / 1,043.70 shares 不变。
> 已结算 62 fills 为 **-$0.61 / -0.09c**（2 wins / 30 losses，CI
> **[-$1.29, +$1.80]**），去掉 top-5 正贡献为 **-$28.70**；未决成本
> **$23.83**，worst/best **-$24.43 / +$369.41**。这不是稳定 edge，仍
> `DATA_BLOCKED`，不调参、不过滤，继续等最后 7 个结算。
> 已预注册的 pooled forward（11-04..11-05）同步刷新到 **33/41 = 80.49%**：
> 280 requests / 92 fills / 1,155.37 shares，worst/best **-$30.13 / +$428.61**；
> 已结算 68 fills 为 **-$2.11 / -0.303c**，只有 2 个 winning conditions /
> 31 个 losing conditions，leave-top5 **-$30.20**。pooled 结果确认而非推翻
> 单日结论：当前没有稳定正向 edge。
> 生产仍 **NO-GO / 不上真钱 / 不加杠杆**。详见
> `data/research/target_behavior_replication_2026-11-04/STAGE_AI_RESULT.md`、
> `STAGE_AJ_RESULT.md` 和 `stage_aj_authoritative_denominator_2026-11-06/`。

> **2026-11-05s 当前边界（Stage AG 完成 + 资源清理，取代上方旧“当前”资源表述）：**
> Stage AG 已完成 61 分钟只读全市场盘口缓存实验：冻结 **6,814** 个天气 token，
> 预热门 **18.13s**；独立挖矿分母 **157** 个目标订单，盘口就绪、回执对账并出现
> 目标成交的观测为 **132/157 = 84.08%**（maker **109/124**、taker **23/33**）。
> 132 个信号全部缓存就绪；按原有 **5 股 + 1 tick、最大不利 1c** 规则有 **21 个
> 可复制（15.91%）**，其中 10 maker / 11 taker、14 YES / 7 NO，全部 BUY。
> 这 21 个事件的一向预算/full-RTT 预算均为正：p50 **0.929s / 0.762s**；
> 本地构建签名序列化 p50/p90 **6.81ms / 7.96ms**，只读 `/time` RTT
> p50/p90 **0.333s / 0.380s**；严格块时间预算也 21/21 为正。
> 但还不是成交或 alpha：缓存/REST 稳定对照 **1,463/1,464 = 99.93%**，有
> **1 个未解释不一致**、**5 次断线重连**，pending 通道仍漏掉 **25/157** 个目标
> 订单；独立审计 **41/41 checks、24/24 artifact hashes、10/10 source hashes**，
> `orders_submitted=0`、`live_account_orders_signed=0`。运行后 universe 对照为
> **6,968** tokens（+198/-44），新增/移除集合中没有目标成交或已观测信号 token。
> 因此结论仅为 **`CACHE_PATH_FEASIBLE_DESCRIPTIVE`**：缓存去掉了 REST book
> 瓶颈，但 server acceptance、queue、fill、PnL 全部未证明；生产仍
> **NO-GO / 不上真钱 / 不加杠杆**。详见
> `data/research/target_behavior_replication_2026-11-04/STAGE_AG_RESULT.md`。
>
> **资源清理 2026-11-05s：** 删除 **751 个 / 19.81 MB logical（21.64 MB
> allocated）** 的失效 Stage-AF/AG 临时副本、Python/pytest/compile 缓存和
> 1 个已确认死亡的 PID 标记；代理日志压缩净减 **5.23 MB**。合计净减
> **25.04 MB（23.88 MiB）**。Stage AG 探针正常退出，释放约 **330 MiB RSS**；
> swap 保持 **45.62 MiB**，系统空闲约 **70%**。工作区约 **7.2 GiB**，其中
> active tape **5.8 GiB**、raw feeds **176 MiB**、activity windows **103 MiB**，
> 当前没有值得冒险删除的大块旧数据。recorder/sweeper/watchdog **3/3** 存活且
> PID 未变，没有 purge、强制杀进程或采集中断。全量回归 **2,950 passed,
> 5 skipped**；Stage AG 聚焦 **39 passed**；`compileall`、`git diff --check`
> 通过，preflight **READY**。当前 tape、raw feeds、目标活动、完整目标行为证据
> 和 Playwright 环境全部保留。详见
> `data/research/cleanup_2026-11-05s/README.md`。

> **2026-11-05 目标行为复刻更正 + 资源清理：** `OrderFilled.maker=target`
> 不能证明目标是 maker；target-signed `takerOrder` 同样发出 `maker=target`。
> 更正后 Stage O 为 **1,512 maker / 658 taker / 336 missing**；Stage Q 为
> **34,946 maker + 9,614 taker** 个 target-owned orders，target-order fills
> 为 **36,451 maker + 9,614 taker**；all-buy 1,000 样本为 **772 maker /
> 228 taker / 0 both**。Stage S maker-only target-price quote 为
> **REJECTED**，select-only 与 inventory 场景结果完全一致，MERGE/CONVERSION
> 不是亏损来源。Stage T 先修正 **event-date 过滤错误**，再修复 exact
> settlement union：当前样本为 9,613 个 taker signals / 2,108 个 primary
> signals / 398 fills，fee=0 为 **+$305.35 / +5.79c（5,277.30 shares）**，
> settlement coverage **95.0%（190/200）**，CI **[$0.021, +$1.695]**，
> verdict **EXPLORATORY_POSITIVE_CI_ABOVE_ZERO**，但不可 promotion；copy 只有
> 19/382 个正事件，剔除 top-5 正贡献事件后为 **-$28.34**。0.5c fee
> 下为 **+$278.96 / +5.29c**，CI **[-$0.044, +$1.622]**，即
> **EXPLORATORY_POSITIVE_NOT_PROMOTABLE**。Side/price 分解显示正结果只来自
> cheap YES：YES fresh <0.30 为 +$305.35 / +5.79c，而 NO fresh 为
> **-$462.60 / -6.88c**；这不是双边 target 复刻。旧的 +$319.98 event-date 结果和
> 92.5% coverage 的 `DATA_BLOCKED` signal-date-only 结果均已标记历史。
> 11-04 forward-only verified-only refresh 仍为 **DATA_BLOCKED**：244 signals /
> 82 fills / **-$39.43 net worst / -3.78c** / coverage **25.64%（10/39）**，
> 未决尾部主导，fills 未达 100，不能当最终失败或 promotion 证据。Stage U
> forward 库存归因中 `PRIOR_YES_ONLY` 为 **-$40.50（62 fills）**、
> `BOTH_SIDES` 为 **-$7.22（13 fills）**；`PRIOR_NO_ONLY` 虽为 **+$11.38**
> 但只有 4 fills 且 top-event 集中度 100%，不可 promotion。生产仍 **NO-GO**。
> 已结算/未决拆分进一步显示：历史 Stage U 已结算 PnL 为 **+$318.83**，
> 但 leave-top5 为 **-$14.85**；forward 已结算仅 **+$3.31**，其中单个
> Jeddah 事件贡献 **+$13.60**，其余已结算事件合计 **-$10.29**。forward
> 未决成本 **$42.75 = 77.1%** buy cost，resolved-only CI
> **[-$2.51, +$5.16]**，所以仍是 **DATA_BLOCKED**，不新增门禁。
> 执行差距：forward copy 相对 target signal 平均只贵 **0.60c**，fill ratio
> **82.0%**，总额外成本 **$5.88**；记录 tape 的平均 book wait 为 75.4s，
> 这是回测数据粒度，不等同于 live feed 延迟。负结果主要不是滑点，而是
> forward signal/outcome 选择失效。新增 selection-shift 诊断：历史 target **+$715.63** / copy **+$305.35**，forward target **-$166.90** / copy **-$39.43**；最新 settlement refresh 为 **13/39（33.33%）**，新增 3 个已结算条件全输，resolved PnL target **-$15.20** / copy **-$0.66**，未决成本 **$38.77**。target 与 copy 在历史上各只有 **5/8** 天为正，forward 已结算 target 订单和 copy fills 全部来自 **days_to_event=0**，所有价格桶的 net-worst 都为负；目标全量订单 action economics 进一步显示 maker/no **-$3,872.18**、maker/yes **-$963.92**、taker/no **-$1,601.87**、taker/yes **-$131.36**，整体 net-worst **-$6,569.33**，只有窄的 Stage T cheap-YES 子集为正；没有新增门禁，forward 仍 **DATA_BLOCKED**。
> 当时 **11/11** 守护进程存活；2026-11-05d 清理旧 rejected 原始缓存和
> 临时 scratch 约 **1.21 GiB**，2026-11-05e 再退役终止研究的 raw payload、
> 死 scratch 和缓存约 **2.08 GiB**（逻辑字节）。2026-11-05f 又退役
> **1,104 个**旧活动窗口/历史快照/终止研究派生载荷，源载荷约 **697 MB**，
> 压缩归档约 **123 MB**；保留全部当前 tape、目标行为证据、live/frozen
> 数据和紧凑结果。2026-11-05g 再归档 **20 个**已取代/终止研究的派生载荷，
> 源载荷 **202.0 MB**，归档 **28.6 MB**，净减少约 **173.4 MB**；当前 Stage T、
> corrected Stage Q/O、概率研究 markdown/summary 与全部 live/frozen 数据均保留。
> 2026-11-05h 将旧的 `_frozen/` 冷归档，净减少约 **3.20 GiB**。
> 2026-11-05i 再归档旧 `strategy_search_2026-11-01` 实验主体：
> **13,161 个文件 / 368.2 MB** 源载荷压成 **245.3 MB** 归档，测试后保留
> **15 个**小审计/预注册文件，最终净减少 **122.8 MB（约 117.1 MiB）**；
> 活动的 `deadline_ladder_live/`、当前 target 证据、live tape/weather/shadow
> 和全部当前审计均未改动。全量回归 **2,790 passed, 5 skipped**，11/11 daemon
> 存活，内存 free **67%**、swap **45.62 MiB**，没有 purge/重启/杀进程。
> 内存审计发现 `adjudicate.py` 的每小时 equity 重算峰值来自
> `equity_curve.load_book_index()` 的全局 rows 字典和二次复制；改为单遍
> 流式 compact arrays 后，同一约 3.14M 行 workload 的最大 RSS 从
> **2.21 GB 降到 383 MB（-82.7%）**，耗时基本不变；独立完整
> `adjudicate --equity-live` 一轮峰值 **672 MB（641 MiB）**、269s，旧运行中
> 峰值约 1.63 GiB。daemon 未重启，下一次计划内 exec 自动加载；空闲 RSS 约
> 22 MiB。生产仍 **NO-GO**。详见
> `data/research/memory_audit_2026-11-05/README.md`。
> 2026-11-05j 再做保守运行态清理：12 个活跃日志先归档再原地截断，
> **56.2 MB -> 4.3 MB**（`logs_post_settle.txt` 因 readiness/finalize 解析依赖
> 完整保留）；`git gc` 将 `.git` 从 **183M 压到 83M（约 100 MiB）**；最终
> 再清 **512 个 / 20.0 MB** 可再生成测试缓存。没有删除任何研究证据、live
> tape/weather/raw、target 捕获或冷恢复归档，没有 purge/重启/杀进程；
> 11/11 daemon 存活，内存 free **67%**，swap **45.62 MiB**，全量回归
> **2,790 passed, 5 skipped**。详见
> `data/research/cleanup_2026-11-05j/README.md`。
> 生产仍 **NO-GO / 不上真钱 / 不加杠杆**。详见
> `data/research/target_behavior_replication_2026-11-04/STAGE_T_RESULT.md`、
> `data/research/cleanup_2026-11-05h/README.md`、
> `data/research/cleanup_2026-11-05i/README.md`、
> `data/research/cleanup_2026-11-05j/README.md` 和
> `data/research/cleanup_2026-11-05m/README.md`。

> **2026-11-05m 当前运行边界（取代上方所有“当前 11/11 daemon”表述）：**
> watchdog 默认集合已缩到 **2 个数据采集器**：`recorder` 与 `sweeper`
> （watchdog 自身另计，运行中 **3/3**）。`weather`、`shadow`、`shadow_vg`、
> `post_settle`、`adjudicate`、`prereg`、`gate_watch` 和
> `deadline_ladder_live_audit` 共 8 个旧策略进程已全部优雅退出，不再自动拉起；
> 历史 argv 仅保留在显式 `--all-arms` 复跑路径。21 个终止研究恢复包
> （**482.71 MiB**）已按 SHA-256 最终退役，另清 **73.08 MiB** 临时/测试缓存
> 与 **23,573 个**可再生成天气缓存（78.50 MiB logical / 109.11 MiB allocated）；
> append-only `pyes_ledger` 和静态天气配置保留。孤儿 Playwright 进程树（约 **1.29 GiB RSS**）已关闭，当前目标
> 行为探针未被中断（Stage Y 完整跑完、0 orders，但 411 次 activity poll 均为
> HTTP 400，因此 0 signals 不能解释为 0 延迟；cursor-only v2 查询和排序参数
> 已修复，只读 smoke 返回 5 行 activity/3 条目标 trade，Stage Y 仍需重跑）。
> 工作区 **8.0 GiB -> 7.5 GiB**。全量回归
> **2,822 passed, 5 skipped**，`compileall`、`git diff --check` 通过；当前
> preflight 仅剩 `prereg[2026-11-04]` 的 **27/30** 行数门槛，生产仍 **NO-GO**。

> **2026-11-05o 第二轮资源清理（历史，已被 11-05p 取代）：**
> 在 11-05n 之后又冷归档 **57 个文件 / 606.7 MB logical / 595.3 MiB
> allocated**，压缩为 **26.14 MiB**；逐文件 SHA-256 校验 **57/57 通过**。
> 退役内容是已停止写入且当前目标复刻不读取的旧天气概率账本、旧 weather
> shadow 心跳、终止的 deadline-ladder 大探针、明确 `SUPERSEDED` 的旧
> Stage-Q 载荷和失效 Playwright 临时产物。代理日志从 **12.66 MB** 归档为
> **765 KB gzip** 后原地截断；两轮全量测试后共清 **1,673 个 / 51.25 MB**
> Python/pytest 缓存。合计净减少约 **629.3 MiB**，工作区约 **7.1 GiB**，
> APFS **104 GiB used / 330 GiB free**。`data/tape`、`data/raw`、
> `activity_windows`、目标持仓/活动源、当前 Stage AA/AB/X/Y/Z 证据、
> prereg 和静态天气基线全部保留。recorder/sweeper/watchdog 仍 **3/3** 存活，
> recorder/sweeper PID 未变，仅 watchdog 重启一次以加载“无 shadow 时不轮询/不重建
> 旧心跳目录”的修复；未 purge、无采集中断；swap **45.62 MiB**，系统内存空闲
> 约 **68%**。全量回归 **2,842 passed, 5 skipped**，`compileall`、`git diff --check`
> 通过，`verdict_preflight.py` 为 **READY**；生产仍 **NO-GO**。旧天气脚本
> 与 `target_fair_edge.py` 若需复跑，先从冷归档恢复 probability ledger。
> 详见 `data/research/cleanup_2026-11-05o/README.md`。

> **2026-11-05 Stage AC 目标-vs-copy 归因（post-hoc，无 promotion 权）：**
> 对 Stage AA/AB 同一批 unfiltered taker cheap-YES 信号，早期目标全样本
> **+$257.87 / +0.41c**，但最终产生 copy fills 的 810 个目标请求自身为
> **-$277.03 / -2.04c**，copy 为 **-$280.89 / -2.69c**；晚期分别为目标
> **+$470.86 / +0.95c**、copy-filled 请求 **+$316.86 / +2.42c**、copy
> **+$239.18 / +2.52c**。精确三分分解显示早期选择/可复制性 gap
> **-$534.90**，同成交执行 gap 只有 **-$25.70**；晚期选择 gap **-$154.00**，
> 执行 gap **-$29.29**。执行损失稳定约 -0.25c 至 -0.31c，且两窗总 CI 全负，
> 但不是早期符号翻转的主因。目标全样本总 CI 两窗均跨零且 leave-top5 为负，
> 不能据此宣称稳定 alpha。Stage AC 是 **POST_HOC_DIAGNOSTIC_ONLY**，
> 独立审计 **277 checks / 0 failed**，生产仍 **NO-GO**。下一步应研究决策时可见的
> **目标订单可复制性/成交选择**，而不是继续调价格、尺寸或延迟门禁。详见
> `data/research/target_behavior_replication_2026-11-04/STAGE_AC_RESULT.md`。

> **2026-11-05p 资源清理（历史，已被 11-05q 取代）：**
> 冷归档 **48 个文件 / 160.42 MB logical / 153.08 MiB allocated**，压缩为
> **29.21 MB**，逐文件 SHA-256 与解压大小 **48/48 通过**。退役内容是
> 2026-11-04 的时点 target 原始快照、10/26 遗留下被 `activity_windows` 和
> 当前研究包取代的 22 个分页/探针 JSON，以及已被 T0910Z 取代的 Stage-U
> `T0906Z` 批次。另有 **3,458 个 / 122.49 MB** Python/pytest 临时缓存删除；
> 合计净减少约 **242.04 MiB**。当前工作区约 **7.1 GiB**，`data/` 约
> **7.0 GiB**，APFS **104 GiB used / 330 GiB free**；swap **45.62 MiB**，
> 内存空闲约 **68%**。recorder/sweeper/watchdog 保持 **3/3**，无重启、
> 无采集中断、无 OOM。全量回归 **2,865 passed, 5 skipped**；Stage AD 独立
> 审计 **195 aggregate + 206,426 row checks / 0 failed**；preflight **READY**。
> 活跃 tape、`data/raw`、`activity_windows`、目标 live activity、Stage
> AB/Q/R 生命周期源数据和 Stage AA/AB/AC/AD 当前证据全部保留。详见
> `data/research/cleanup_2026-11-05p/README.md`。

> **2026-11-05r 当前资源边界（取代 11-05q）：**
> 本轮清理 **5,121 个文件、232.33 MB logical（221.57 MiB）**：删除 5 个经
> SHA-256 和容器格式验证的冷备份载荷（83.40 MB logical / 84.17 MB
> allocated），清掉两轮 Python/pytest/临时测试缓存（137.94 MB logical /
> 149.18 MB allocated），并把仍在写入的代理日志从 11.63 MB 压缩为
> **647 KB** 后原 inode 截断（净减少 10.99 MB）。旧清理包的恢复载荷已按
> 用户要求删除，但成员清单、SHA-256、审计记录和更新后的包校验文件全部保留。
> 工作区约 **7.1 GiB**，`data/tape` 约 **5.7 GiB**，APFS **104 GiB used /
> 330 GiB free**；全量测试期间内存空闲约 **73%**，swap **45.62 MiB** 不变。
> recorder/sweeper/watchdog 为 **3/3** 存活且 PID 未变，没有停止、重启、
> purge、OOM 或强制杀进程。全量回归 **2,911 passed, 5 skipped**；Stage AF
> 聚焦测试 **16 passed**，独立比较审计 **38 checks / 0 failed**；
> `compileall`、`git diff --check` 通过，preflight **READY**。当前活跃
> tape、`data/raw`、`activity_windows`、target live activity、完整目标行为
> 研究（含 Stage AE/AF）和 Playwright 浏览器环境（约 608 MiB）全部保留；
> 仅 root-owned `~/.npm/_cacache`（约 **25.16 MiB**）因权限未删除。全局研究
> manifest 为 **1,625 rows**。生产仍 **NO-GO / 不上真钱 / 不加杠杆**。详见
> `data/research/cleanup_2026-11-05r/README.md`。

> **2026-11-05q 历史资源边界（现由 11-05r 取代）：**
> 清理 **40 个可再生成缓存/临时根目录、6,039 个文件、183.43 MB
> logical / 188.12 MiB allocated**：包括 Python/pytest 缓存、Homebrew/pip/npm
> 日志、过期 Selenium driver、Stage-AE smoke 和旧 Stage-W/清理 shell 临时输出。
> 工作区约 **7.2 GiB -> 7.1 GiB**，APFS **104 GiB used / 330 GiB free**，
> 系统内存空闲 **69%**，swap **45.62 MiB** 不变。recorder/sweeper/watchdog
> 仍 **3/3** 存活且 PID 未变，tape 在清理后继续写入；没有重启过时的
> weather/shadow/deadline/target-v4 程序。当前 tape、`data/raw`、
> `activity_windows`、目标 live activity、Stage AB/Q/R 生命周期源数据、
> Stage AA/AB/AC/AD/AE 证据和 Playwright 浏览器运行环境全部保留；仅一个
> root-owned `~/.npm/_cacache`（约 **25.16 MiB**）因权限未删除。清理前全量回归
> 暴露并修复了 Stage-AE 测试 fixture 泄漏 decoder mock 的隔离 bug；修复后
> **2,895 passed, 5 skipped**，Stage AE 审计 **3,555 checks / 0 failed**，
> `compileall`、`git diff --check` 通过，preflight **READY**。生产仍 **NO-GO**。
> 详见 `data/research/cleanup_2026-11-05q/README.md`。

> **2026-11-05 Stage AD 盘口前可复制性诊断（descriptive only）：**
> 对 Stage AA/AB 的同一批 unfiltered taker cheap-YES 请求，使用目标
> `signal_ts` 之前最新、最多 300 秒的盘口做可复制性关联分析。早期
> **4,649** 个信号中盘口可用 **3,553 (76.4%)**、copy-filled **810**；
> 晚期 **3,548** 个中盘口可用 **2,335 (65.8%)**、copy-filled **692**。
> 两窗方向一致的特征是：较大 `target_size`（SMD **+0.346/+0.534**，
> AUC **0.599/0.646**）、较低 YES ask/mid/bid、较窄 spread；ask depth 只有
> 弱正相关，size/depth 与 notional/depth 比例方向不稳定。首轮曾发现并修复
> tombstone 年龄污染（无可用盘口时错误带入最长 93,046 秒的 age）；重跑后
> `pre_book_age` 每窗仅保留 3,553/2,335 个可用观测、0 个缺失性违规，旧
> age 强特征结论作废。盘口可用本身也不能当门禁：早期最终 copy-filled
> 请求上的目标自身仍是 **-$277.03 / -2.04c**。Stage AD 为
> **DESCRIPTIVE_DIAGNOSTIC_ONLY**，独立审计 **195 aggregate + 206,426 row
> checks / 0 failed**，生产仍 **NO-GO**。不要加价格、spread、size、depth、
> age 或 availability 门禁；下一步应研究目标订单的 **pre-inclusion
> transaction/order 观察**。详见
> `data/research/target_behavior_replication_2026-11-04/STAGE_AD_RESULT.md`。

> **2026-11-05 Stage AF WebSocket pending 目标订单可观测性（read-only）：**
> 同一 60 分钟窗口内，用完整交易对象 WebSocket 与 Stage AE HTTP pending
> 轮询对照。共同链上分母 **310** 笔目标订单中，WebSocket 覆盖
> **277（89.35%）**，HTTP 覆盖 **105（33.87%）**，提升 **+55.48pp**；
> 共同订单上 WebSocket 早 p50/p90 **0.676s / 1.643s**，首次观察到本地
> receipt 的 p50/p90 为 **1.102s / 2.271s**（HTTP 为
> **2.035s / 6.399s**）。WebSocket 有 **43** 笔 pre-copyable，但只有
> **3** 笔 pre-only，且 **29** 笔属于 HTTP 完全没看到的订单。关键限制：
> 并发 receipt watcher 显示 REST pre-book 获取 p50 **0.908s**，获取完成后
> 距本地 receipt 仅剩 p50 **0.193s**（pre-copyable 为 **0.189s**），因此
> Stage AE 的“约 1.1s 可操作窗口”是顺序测量的乐观估计。协议结论
> **WEBSOCKET_COVERAGE_IMPROVED**，运行含义：
> **COVERAGE_IMPROVED_BUT_REST_BOOK_LATENCY_BLOCKS_IMMEDIATE_COPY**。
> WebSocket 目前只用于高覆盖目标行为观察，不是可直接交易的复制路径；下一步
> 才应测试预订阅 CLOB 盘口缓存和真实本地签名/提交延迟。生产仍 **NO-GO**。
> 详见 `data/research/target_behavior_replication_2026-11-04/STAGE_AF_RESULT.md`。

> **2026-11-05 Stage AE pending 目标订单可观测性（read-only probe）：**
> 对 Polygon pending block 做了 **60.4 分钟**只读采样：**2,080** 次轮询、
> **47,431** 笔 pending tx、解出 **3,204** 笔 CTFExchange `matchOrders`。
> 捕获目标订单 **74** 笔 / **64** 个 tx，并全部通过成功 receipt 和
> 目标 `OrderFilled` 对账。独立 completeness scan 在同一窗口找到
> **254** 笔已上链目标订单，因此 pending 覆盖率仅 **29.1%**（maker
> 26.5%、taker 41.9%），漏掉 **180** 笔。首次看到目标订单到本地 receipt
> 的 p50/p90 为 **2.03s / 6.71s**，CLOB pre-book 获取 p50/p90 为
> **0.90s / 0.93s**；按固定 5 股、1c adverse 规则，pre 可执行
> **27/74（36.5%）**、post **23/74（31.1%）**，只有 **23 both + 4
> pre-only + 0 post-only + 47 neither**。补全 YES/NO 后观察到的
> taker cheap-YES 仅 **5 笔**、pre/post 均仅 **1 笔**可执行。结论是
> **OBSERVABLE_BUT_INCOMPLETE_COVERAGE_AND_MARGINAL_PAIRED_GAIN**：pending
> 链可见且可审计，但覆盖率不足、pre-only 增益只有 4 笔，不能据此加门禁或
> 上策略。下一步才值得测试更低延迟/更完整的 pending transaction feed，并
> 用同一批已上链目标订单做覆盖率分母。生产仍 **NO-GO**。详见
> `data/research/target_behavior_replication_2026-11-04/STAGE_AE_RESULT.md`。

> **2026-11-03 最新运行态（取代下文所有“120h pending / current finalist”表述）：**
> 两个 120h paper finalist 均已出现不可变 terminal FAIL marker，并已从
> watchdog 退役、停止进程，不再自动拉起。lowonly 为 **128 fills /
> -13.46c / realized -$747.44 / `FAIL:fillsrealequnit`**；cap1000 为
> **380 fills / -3.42c / realized -$125.03 / `FAIL:realequnit`**，两者
> settlement coverage 均为 **100%**。当时 active set 为 **11** 个（10 个核心服务 + `deadline_ladder_live_audit`）；
> **没有当前 paper finalist**，旧 27 臂、target-v4、
> failed b250 和这两个 terminal-failed finalist 都不得重启。已验证策略数
> 仍为 **0**，生产结论仍为 **NO-GO / 不上真钱 / 不加杠杆 / 不 push**。

> **2026-10-31 23:06 CST §13 执行状态：** 目标机制仍拆成两个可验证
> sleeve：NO 0.50–0.70 的 cheap-pair completion 与 NO 0.80–0.90 的
> 低价 NO carry。65 个 24h 活动窗去重后历史归因为
> **+$18,814.9 / +0.99c**；P1 前向验收尚未完成。正式 v4 单臂已从
> **空 state** 于 **2026-10-31T15:00:00Z** 启动，截止
> **2026-11-30T15:00:00Z**：5 股 NO-only initiation、held-NO YES
> completion ≤$1、$500 总 cap、$20 event cap、$100 city cap、2x FIFO。
> 当前研究门为 **WAIT (0.0/30d)**，continuity 已通过；launchd 托管
> watchdog，正式 state 的初始 positions 为空。早期 launchd 抢跑产生的
> 同版本 state **0 fills / 0 positions**，已完整归档并明确排除在正式研究
> 之外。另设独立的 **24h 预警 / 72h+10m 初步验收**：72h 报告会先短暂冻结
> v4、生成 markout 并套用预注册早期阈值；`HARD_STOP` 会暂停 v4，不再默认
> 消耗完整 30 天。该 pilot 不修改也不替代正式 30 天 gate。P0 为
> **narrow capture-complete / full ledger PARTIAL OPEN**；
> 真钱证据仍为 **BLOCKED / NOT READY**（无 credentials、无
> account-confirmed fills）。全量回归 **1868 passed**。生产决策仍是
> **NO-GO / 不上真钱 / 不加杠杆 / 不 push**。证据：
> `data/research/target_replication_2026-10-30/`、`P2_PREREG.json`、
> `P2_RUNTIME_STATUS_V4.json`、`P3_GATE_STATUS.md`、
> `P2_PILOT_V4_72H.json`、`P0_CAPTURE_STATUS.md`、`P4_LIVE_EVIDENCE.md`。

> **2026-10-30 目标地址复核（最新研究结论）：** 目标六个月观测经济 P&L
> 可复核为约 **+$31.7K–$33.6K**，但持久性未证明、利润高度依赖尾部；六个月在剔除每月
> top 1% 条件后为 **−$21.8K**。真正重复出现的是 pair lock **+$78,988**
> （6/6 月正）和 clean NO carry **+$8,220.80 / +7.23c**（6/6 月正）。
> 目标不是高价 NO 预测机：其 NO 成交均价约 **0.74–0.75**、配对率
> **61.6–74.6%**、merge/buy **23.5–28.3%**；我们的 q8590 前向 NO 均价
> 约 **0.86**、配对率 **20.8%**、merge/buy **4.6%**，且 post-fill markout
> 为负。生产门不变，仍 **NO-GO**；下一步另建 target-replication 研究基准，
> 只研究低价成交、配对率和库存周转。详见
> `data/research/target_truth_2026-10-30/SYNTHESIS.md`、`FINDINGS.md` §587、
> `PLAN.md` §13。

> **2026-10-30 11:4x CST 当前状态：** h12 terminal gate 为
> **27 FAIL / 0 PASS**。深挖“历史正、前向负”后确认：不是单一账本/结算
> bug，而是历史 headline 不干净。q8590 同一冻结 tape、同一配置、当前代码
> 连续 8 天为 **456 fills / +$1,575.18 / +8.33c**；加
> `--require-arrival-proof` 后只剩 **82 fills / +$44.73 / +0.97c**。
> 用策略自己的 `q_pyes` 对账，历史 prereg fills 的模型预期为
> **-$370.60（-1.78c）**，最终实际却为 **+$2,174.05（+10.49c）**：正收益
> 主要来自有利的 0/1 结算结果，不是报价低于模型 fair value。前向则相反，
> 已结算 fill set 模型预期约 -$275、实际约 -$677，且输的条件拿到更大成交
> （q sleeve 输/赢 size **1.59x**）。27 个终态臂即使假设所有未结算仓位
> 全赢，也无一达到 3.83c。全量回归 **1182 passed**；非沙箱 `verdict_preflight`
> 为 **READY**，`final_audit --symmetric-only` 只剩 **120h gate 未到期**。
> 三只目标 profile 继续等原定 120h gate；不改参数、不降门槛、不上真钱、
> 不加杠杆、不 push。证据：
> `data/research/end_horizon/forward_failure_forensics_2026-10-30/REPORT_DEEP_CAUSE_20261030.md`、
> `FINDINGS.md` §586。

> **2026-10-30 02:3x CST 当前状态：** 数据采集、回测、研究读取器和
> paper/live 行情链已统一消费 `books_empty.jsonl` sidecar；主
> `books.jsonl` 保持纯数值 schema。recorder 采用
> **tombstone-first → sidecar fsync → normal tape fsync → 原子 commit
> receipt**，watchdog 校验 receipt 的行数/文件增长，而不是只看 mtime。
> 43 个 shadow（42 托管 + 1 个独立 q25）均加载新代码并持久化
> `generation_started`；`fill_audit` 对重启后不足 15 分钟的样本标
> `WARMUP`，之后仍严格判 FLAG。非沙箱 `verdict_preflight` 为 **READY**；
> `final_audit --symmetric-only` 只剩 **120h 前向 gate 未到期**。
> `_books_last` 的预览/奖励/结算消费方也已显式过滤 tombstone，新增状态
> 消费方回归；全量 **1181 passed**。仍 **NO-GO、不上真钱、不上杠杆、不 push**。
> 证据：`data/research/end_horizon/runtime_closeout_2026-10-30/`。

> **2026-10-29 CST 回撤口径更正（只认结算现金）：** 旧 headline `maxDD`
> 是盘口 mark-to-market 浮亏，不能当作持有到结算策略的现金回撤。
> 新口径只记明确双边 0/1 的最终结算和已完成 merge；缺失/未来结算进
> `unresolved_cost`，绝不当成赢、零或亏，浮亏完全不进曲线。赢腿和输腿
> 都入账；输腿按 payout=0 记全额剩余成本亏损，不是只记赢单。逐窗口结果为：
> 1K clean-six 2x 最差 **$57.20 / 5.72%**（其中一窗 `-$25.50`，最低
> 低于起点 `$45.45`）、OOS 2x **$35.92 / 3.59%**、OOS 4x
> **$32.91 / 3.29%**；5K low-only 2x **$200.00 / 4.00%**、combined 2x
> **$299.00 / 5.98%**。此前 1K `$86.53 / 8.65%` 和 OOS `$51.84 /
> 5.20%` 是把独立窗口按结算时间拼起来的诊断曲线，已撤回为风险主指标。
> 8,416 个条件的 Gamma/cache/closedTime/replay 交叉审计 **0 errors**，
> 全部集合 `unresolved_cost=$0`。连续账户/重叠资金仍未做 carry 回放；
> 策略参数未变，**仍 NO-GO、不上真钱、不上杠杆**。证据：
> `data/research/end_horizon/realized_drawdown_2026-10-29/`。
> 正式 forward gate 的 `cashDD` 也只累计 merge/settle/flatten 已实现现金；
> 盘口 last-mid/flat maxDD 仅作流动性诊断，不参与 PASS/FAIL。

> **2026-10-28 13:1x CST cheap-YES 执行诊断与当前审计：** 目标 cheap-YES
> 条件完成率约 **83–85%**，我们 maker-only at-cap 只有 **13%**。允许
> taker 补腿后完成率升到 **65–73%**，但按天气 taker fee 扣费后，c98
> 2×/4× 只有 **+$4.39 / +$3.94**（约 **0.11c/share**），c99 为
> **−$1.08**；**不新增 cheap-YES taker sleeve**。目标真正的差距还在
> 重复累积（中位约 8 笔 YES + 8 笔 NO/条件、47/44 股）和 residual 选腿。
> 两个 ladder 诊断均未通过独立审计，已丢弃。3/3 taker payload 审计
> 0 errors，全量回归 **664 passed**。最新 `final_audit` 为
> **77 fills / 0 violations**，除 **120h gate** 外全部 PASS；PID 73832
> 未重启、未改参数，仍 **NO-GO，不上真钱、不上杠杆**。证据：
> `data/research/end_horizon/cheap_yes_execution_2026-10-28/`、
> `data/research/end_horizon/final_audit_2026-10-28_1310CST.txt`。

> **2026-10-28 13:xx CST 目标 30–42h 信号迁移检验（否决）：** 目标
> NO-first 30–42h 的 total 为 **+$507.59**，但 pair lock 只有
> **+$189.89**、residual **+$317.70**；42–48h 的 pair lock 仍为
> **+$114.76**，亏的是 residual **−$551.06**。这是目标自己的残腿选择，
> 不是 merge 能力；事件聚类 bootstrap 95% CI 跨零。目标 NO 0.80–0.85
> 子集没有这个优势（24–30h **+$22.61**、30–42h **−$9.84**、42–48h
> **−$18.01**）。把 low sleeve 从 24–48h 收到 30–42h 的单变量回测：
> clean-six 2× **+$1,324.15 → +$543.53**（6/6 窗口变差，95% CI
> **[−$241.94, −$18.27]**），4× **+$1,021.47 → +$311.76**（6/6 变差，
> CI **[−$192.37, −$44.20]**）；OOS 2×/4× total 也分别少
> **$98.29 / $96.83**。18/18 payload 审计 0 errors。**否决 30–42h
> 过滤，保持 24–48h；不新增时间窗臂，不改 PID 73832，仍 NO-GO。**
> 证据：`data/research/end_horizon/hours_30_42_2026-10-28/`。

> **2026-10-28 14:xx CST 关闭 low 补腿 A/B（否决）：** 只加
> `--low-no-pair-completion`，其余配置不变。clean-six 2× 从
> **+$1,324.15 / 6.954c / 638 fills** 降到 **+$1,013.41 / 6.119c /
> 556 fills**（**-$310.74**，5/6 窗口更差，95% CI
> **[-$107.92, +$4.34]**）；4× 从 **+$1,021.47** 降到 **+$909.07**；
> OOS 2×/4× 从 **+$380.50 / +$300.83** 降到 **+$346.47 / +$268.90**。
> 18/18 payload 审计 0 errors。该开关同时减少 YES 补腿和部分后续 NO
> 报价，不是纯“持有相同 NO”的对照；结论是当前 at-cap 3c completion
> 是有用的库存/报价延续机制，不能因 merge 占比小就删掉，但也不支持
> “merge 越多越安全”。**保留 low at-cap 3c，不改 PID 73832，仍 NO-GO。**
> 证据：`data/research/end_horizon/no_low_completion_2026-10-28/`。

> **2026-10-28 15:xx CST NO continuation 150（watchlist）：**
> `cont150_nocomp` clean-six 2× **+$1,430.28 / 7.711c / 603 fills**
>（+$106.13，95% CI **[-$5.04, +$40.41]**），但 4× **-$4.66**、
> OOS 2× **-$7.09**、OOS 4× **+$1.31**；`cont150_comp` clean-six 2×
> +$71.51，4×/OOS 均负。单位 edge 提高但绝对 P&L 不稳健，clean-six
> worst maxDD 仍 **$427.42**。审计 18/18 + 16/16 主 payload，0 errors。
> **只留 watchlist，不晋级、不改 PID 73832，仍 NO-GO。** 证据：
> `data/research/end_horizon/no_continuation_2026-10-28/`。

> **2026-10-28 11:4x CST `$5K` q-at-cap 与第十轮外部复核：** 只改 q
> sleeve 的 held-NO 补腿为 at-cap 3c，其余参数和冻结输入不变。`$5K`
> clean-six 2× 为 **+$1,408.73 / 7.126c / 693 fills / merge +$44.65**，
> 4× 为 **+$1,082.41 / 7.910c / 406 fills / merge +$32.55**；相对
> baseline **+$84.58 / +$60.94**，但逐窗 t 仅 **1.43/1.31**、95% CI
> 跨零。OOS 2× **+$394.04 / 8.376c**（edge 低于 baseline 8.692c），
> OOS 4× **+$293.74 / 10.005c**（低于 baseline +$300.83 / 10.574c）。
> merge P&L 四个 scope 都上升，但 total/edge 不稳、clean-six 2× 的
> worst maxDD 还增加 **$12.76**；**q-at-cap 只留 watchlist，不晋级**。
> 16/16 payload 独立审计 0 errors。证据：
> `data/research/end_horizon/q_atcap_5k_2026-10-28/`。
>
> 第十轮外部复核补上了目标钱包的公开讨论：Reddit 帖子直接贴出目标
> `0x496f76...`，称其约 17,332 次预测、120 天平均 `$209/天`，社区强调
> 要看 realized/open PnL、drawdown、逐笔时间戳和 size impact，而不是
> win rate。Kacho 的专用天气做市钱包前两周约 **−$280**；公开 5 分钟
> 加密研究把大钱包收益拆成 split/merge + maker rebate + scale，并指出
> 两腿不同步会留下裸亏腿、merge 窗口会被毫秒级 bot 抢走。目标自己的
> 长期数据也显示 paired **+$165,238**，但 yes_only **−$137,749**，
> 8 窗口 pair cost > 1 的 572 个条件亏 **−$2,123.53**。因此“单多/merge 多
> = 风险小”只在独立、正期望、完成率和 pair cost 都受控时成立；**merge
> 是库存出口，不是风险归零按钮**。完整材料：
> `data/research/end_horizon/external_views_2026-10-28.md` 第 17 节。
>
> 另两条“更像目标”的路径也已收口：连续持仓（b18..b23 2×
> **+$1,066.46 / 6.788c**）没有优于逐日相加（+$1,107.87 / 6.733c），
> 4/4 审计 0 errors，不新增连续库存臂；cheap YES 0.05–0.10 的 standalone
> replay 完成率只有约 20%，b18..b23 2× **−$9.67 / −1.171c**、4×
> **−$8.90 / −1.664c**，3/3 审计 0 errors，**否决**。
> 追加的 cheap YES + at-cap 6 天 2× 控制也只把 merge/buy 从
> **12.11% 提到 12.60%**，total 从 **−$5.57 恶化到 −$9.52**；
> 2/2 审计 0 errors，2× 已为负，不再做 4×。**cheap-YES at-cap 分支关闭。**
> 证据：`data/research/end_horizon/cheap_yes_atcap_6d_2026-10-28/`。
>
> 目标“takes profit as prices move”的卖出行为也已核实：2026-08-05 后
> 44 个完整 24h 窗口共 **366,673 笔 BUY、0 笔 SELL**；当前是
> buy + MERGE/CONVERSION/REDEEM，不是稳定卖出引擎。早期带 SELL 的
> 4,068 个条件 realized **+$13,849**，buy-only 19,823 个条件
> **+$73,126**；样本有选择偏差，但不足以支持新增 sell-exit sleeve。
> **不加入卖出逻辑**，继续以完成率、pair cost 和 residual 选腿为研究重点。
> 证据：`data/research/end_horizon/target_activity_regime_2026-10-28/`。
>
> 最新 pre-live 只读审计：**66 fills / 25 positions**，
> B fill replay **66 / 0 violations**，ledger、51 arms、frozen profile、
> paper config、conclusion ready、supervision 全部 PASS；
> **唯一失败仍是 120h gate**。未重启 PID 73832、未改参数。
>
> 12:05 CST 再刷新 paper/live parity（cycle 1521，68 fills / 26 positions）：
> quote preview **98/98 rows exact、98/98 kept exact**，q_rows 82 / low_rows 16，
> off-grid / undersized / price-snapped 全 0；`audit_fills` **68 / 0
> violations**，`ledger_audit` **0 real mismatch / 0 dup fill / 0 bad event**；
> 仍只有 **120h gate** 失败。live fills 尚未发生，成交级 paper/live 对比
> 仍 pending。证据：
> `data/research/end_horizon/paper_live_parity_atcap_2026-10-28_1205CST.json`。
>
> 当前 atcap paper（PID 73832，11:56 CST cycle 1503）为 **68 fills /
> 26 positions / cash −$826.54 / eq_mkt −$62.30 / eq_last_mid −$11.83 /
> realized $0.19 / book_cov 0.8903**；未重启、未改参数。
> 主候选仍是 **low85 at-cap 3c（`b250_atcap3c`）**，当前 **NO-GO：不上
> 真钱、不上杠杆**；继续等 72h（`2026-10-30T15:26:42Z`）和 120h
> （`2026-11-01T15:26:42Z`）paper gate。

> **2026-10-28 05:xx CST 审计对象修正、补腿延迟否决、第五轮外部检索：**
> `final_audit.py` 原先仍把旧 s150 当成 B 审计对象，已改为从
> `live_combined.PAPER_STATES['b250_atcap3c']` 派生并加回归断言；修正后
> B fill replay 为 **6 fills / 0 violations**，全量审计只剩 **120h 前向
> gate** 一个失败。当前 atcap paper（PID 73832，08:05 CST cycle 1041）为
> **6 fills / 4 positions / 288.16 股 NO / cash -$232.6596 / realized $0 /
> eq_mkt -$14.18**；北京 10-29 20C NO 5.16 @0.81，Dallas 10-29 82-83F
> NO 250 @0.80，Busan 10-29 14C NO 28 @0.85，Chongqing 10-28 15C
> NO 5 @0.936。只读 parity **98/98 rows、98/98 kept exact**，config v2 /
> queue_mult 2.0；3 笔 fill 的 interval 已剪枝，print provenance 仍通过。
>
> 补腿最短持有时间 3h/6h 单变量实验已完成并否决：3h clean-six
> **+$1,315.13 / 6.949c**（-$44.53，1/6 正，95% CI
> [-$21.40, +$6.56]），OOS **+$338.20**（-$43.13）；6h clean-six
> **+$1,223.15**、OOS **+$338.96**；4× 下 3h clean-six **+$1,003.99**、
> OOS **+$251.49**。24 个修正后 payload 独立审计 **24/24、0 errors**。
> 补腿价从 bid 到 cap 的 fraction 实验也只有弱信号：0.25 的 2× all8
> +$32.50、4× all8 -$0.86；0.50 的 4× clean-six +$18.19 但 OOS -$7.87，
> 不晋级。**主候选保持 atcap 1.0（不设 fraction）。**
> **不新增 hold-delay 臂，`b250_atcap3c` 保持无延迟。**
>
> **数据口径修正：** 当前有效 A/B 必须使用冻结
> `tape_20261025T1850Z/pyes_ledger.jsonl` + `--mid-hist-mode cycle`。
> 旧 OOS **+$372.98 / 8.429c（2×）** 和 **+$292.79 / 10.365c（4×）**
> 是 book-mode payload，不能与当前 cycle 基线混用。cycle 基线为
> **+$381.33 / 8.463c / maxDD $737.97（2×）**、
> **+$303.68 / 10.536c / maxDD $463.16（4×）**。`atcap 2c/4c`、
> `yes24`、`YES 0.30–0.50` 的 cycle 重跑已完成并审计 **32/32、0
> errors**；`low90` 等旧目录仍是 book-mode 历史，不作为有效 A/B。
> 完整清单：`data/research/end_horizon/input_mode_audit_2026-10-28.md`。
>
> **2026-10-28 low90 b23 结算修正：** 冻结缓存漏了 4 个 b23 NO winner，
> 它们的 resolution 都在 cutoff 之前。补充文件
> `target_low90_cycle_2026-10-28/supplement_resolution_20261028/` 把 b23
> 从 **+$221.06/+$128.56** 修正为 **+$305.19/+$202.96**（2×/4×），覆盖率
> **1.0**；修正后 low90 OOS 为 **+$448.43 / 7.121c**（2×）和
> **+$396.36 / 8.974c**（4×）。单位 edge 和 worst maxDD 仍差于 low85，
> 因此 low90 **仍不晋级**。
>
> **2026-10-28 low85 同口径控制：** 用同一个
> `supplement_resolution_20261028` 缓存重跑 low85 b22/b23 的 2×/4×，
> 四个 payload 的 fill 哈希与旧 cycle baseline 完全一致，OOS 仍为
> **+$381.33 / 8.463c**（2×）和 **+$303.68 / 10.536c**（4×），覆盖率
> 1.0。那 4 个补充 NO winner 只在 low90 臂中持有，low85 没有命中；
> 因此 low90 的绝对额增量不能归因于 low85 的同一批结算。low90 仍因
> 单位 edge 更低、worst maxDD 更差而不晋级。独立审计 **4/4、0 errors**。
> 证据：`data/research/end_horizon/low85_supplement_20261028/`。

> **2026-10-28 10:xx CST 价格带与资金缩放复核：** 把 q 收紧到
> 0.85–0.90 或 0.85–0.95 都降低 OOS total/edge（baseline
> **8.463c**；两个变体 8.016c / 6.353c），且 q size 50/100/200 在
> b22 结果完全相同，说明瓶颈是机会数量而非下单股数，**q 保持
> 0.80–0.95**。资金方面，`$1K at-cap` OOS 仅 **5.567c / 6.346c**
> 且 b23 4× 为负；`$5K at-cap` OOS 为 **8.692c / 10.574c**，与
> `$7.5K` 基本重合。**$5K 是 at-cap 最小正式测试资金，$1K 仅烟测。**
> 新增小资金 payload 审计 **28/28**、narrow-q **7/7**，均 0 errors；
> 运行中的 PID 73832 和所有参数未改，仍 **NO-GO**。
>
> **2026-10-28 11:xx CST `$5K` clean-six 补齐：** 此前 `$5K` 只有
> b22/b23 OOS，clean-six 仍是 `$7.5K`。用同一冻结 tape、补充结算缓存、
> cycle 口径和 at-cap 3c，补跑 6 窗 × 2×/4× 共 12 份：2×
> **+$1,324.15 / 6.954c / 638 fills / 5-of-6**，最差 last-mid
> maxDD **$427.42（8.55%）**；4× **+$1,021.47 / 7.745c / 367 fills /
> 6-of-6**，最差 maxDD **$386.85（7.74%）**。相对 `$7.5K` at-cap
> clean-six（+$1,359.66 / 7.063c；4× +$1,052.34 / 7.835c），
> `$5K` 保留 **97.4%/97.1%** 的 total 和 **98.5%/98.8%** 的单位
> edge；绝对回撤几乎不变，所以降低资金不会降低美元风险，只提高
> 百分比回撤。b19 2× edge 只有 **2.895c**，b21 2× 为 **−$74.77**；
> aggregate 过 3.83c 不等于每个窗口都过。12/12 独立审计 0 errors。
> 证据：`data/research/end_horizon/five_k_clean6_2026-10-28/`。
> 第九轮外部检索直接读了 PolySignal、BallesJr、Darson 等公开仓库：
> 配对完成率、残腿 unwind 成本和库存路径才是关键，单纯提高 merge 比例
> 不构成风险下降。详见
> `data/research/end_horizon/external_views_2026-10-28.md` 第 16 节。
> **仍不上真钱、不上杠杆；主候选和运行参数不变。**
>
> 第五轮外部证据：预注册天气回测在 Polymarket 1,283–1,306 city-day/lead
> 上市场每个 lead 都优于模型；44 天天气做市实盘交易本身仅 **+$4.75**，
> 其余 +$63.89 来自 rebate/reward；`wxedge` 自己承认回测用 last-trade
> 而非可成交 ask、只有一个季节。外部证据继续支持“merge 是库存出口，
> 不是独立 alpha”。主候选仍是 **low85 at-cap 3c（b250_atcap3c）**；
> 当前仍 **NO-GO、不上真钱、不上杠杆**。详见
> `data/research/end_horizon/completion_delay_2026-10-28/README.md` 和
> `data/research/end_horizon/external_views_2026-10-28.md` 第 12 节。

> **2026-10-28 09:30 CST 第七轮外部检索 + live fill finality：** 纯配对/
> 组合套利的公开容量很小（NBA 单市场中位 3.6 秒、76.9% 的组合机会平均
> 只能做 14.8 股），neg-risk conversion 利润高度集中且中位单笔从约 $1
> 降到约 $0.08；天气类 UMA 争议率约 **1.755%**，高于 sports/crypto。
> 外部证据继续否定“merge 比例越高越安全”。同时按 Ghost Fills 证据修正
> 了 live 成交入口：只把 `CONFIRMED` 记账，pending 状态仍立即撤反腿但
> 不记账，未知状态 fail-closed。全量回归 **662 passed**；主候选仍是
> **low85 at-cap 3c（b250_atcap3c）**，当前 **NO-GO**，不上真钱、不上杠杆。
> 详见 `data/research/end_horizon/external_views_2026-10-28.md` 第 14 节。

> **2026-10-28 10:00 CST 第八轮外部检索：** 公开天气做市仓库
> `janneschoen/market-making-pm` 明确把 merge 写成尚未实现的资金回收
> 路径，当前用市价单强制平掉未配对库存；`P0K5/MeteoEdge` 的公开记录
> 显示天气预测模型没有提供增量信息并关闭实盘；Polymarket 做市 RL 论文
> 在留出市场没有取得正平均组合价值；另一篇 CLOB 论文则指出 maker 可能
> 靠 residual/tail rent 而非 spread 获利。外部证据继续支持“merge 是
> 库存出口，不是风险指标”。主候选仍是 **low85 at-cap 3c
> （`b250_atcap3c`）**，当前 **NO-GO**，不上真钱、不上杠杆。详见
> `data/research/end_horizon/external_views_2026-10-28.md` 第 15 节。

> **2026-10-28 01:xx CST 更多 merge 对照（历史，见上方 02:xx 收尾）：** yes24 0.10–0.20
> 5 股六窗 2× total **+$1,414.87**、merge **+$41.18**、maxDD
> **$1,003.36**；4× **+$1,061.17 / $689.02**。把 YES 放宽到 0.10–0.50
> 后 merge 增至 **+$62.77**、maxDD 降至 **$945.41**，但 total 降为
> **+$1,386.61**（4× +$1,055.39 / $653.48），且未配对 YES 从 409 股
> 增至 1,272 股、同周期陈旧裸 NO 从约 3.4 股增至约 334 股。结论：
> broad 只是风险优先研究候选，不替换 low85 at-cap 3c；narrow at-cap 2c
> 仅 +$5.83，属于弱改进。新变体独立审计 **139/139、0 errors**，冻结输入
> **12/12 SHA-256 OK**，全量回归 **638 passed**。仍 **NO-GO、不上真钱、
> 不上杠杆**。详见 `FINDINGS.md` §538。

> **2026-10-28 02:xx CST 外部实战复核：** 公开钱包 Kacho 的配对套利
> **+$8,293.46**、未对冲残腿 **−$3,184.78**、净实现 **+$4,973.06**；
> HN 实战者强调深度不对称和未配对库存，公开代码也把 merge 当库存出口
> 而非独立 alpha。目标不是“全靠 merge”，而是“高完成率配对 + 残腿选择
> − 裸腿成本”。结论不变：low85 at-cap 3c 仍是唯一主候选，broad 只作
> 风险研究；当前 **NO-GO**。详见
> `data/research/end_horizon/external_views_2026-10-28.md`。

> **2026-10-28 02:xx CST 目标式 YES 0.30–0.50 对照（已否决）：**
> cycle clean-six 2× total **+$1,301.26**、merge **+$53.51**、maxDD
> **$1,078.03**（比 3c 基线 -$58.40 / +$15.77 merge / -$50.07 maxDD）；
> 4× **+$1,014.43 / $761.60**（-$37.91）。未参与选参的 b22+b23
> OOS 2× **+$333.48 / 7.189c**、4× **+$288.88 / 9.141c**，分别低于
> cycle baseline **+$381.33 / +$303.68**；merge 上升但 residual YES
> 从 12.95 升到 189.35 股（2×），edge 被稀释。**不晋级、不新开
> paper 臂**；主候选仍是 low85 at-cap 3c。旧 book-mode 22 个 payload
> 保留为历史；新 cycle 32 个 payload 独立审计 **32/32、0 errors**，冻结输入
> 12/12 OK。详见
> `data/research/end_horizon/target_yes_band_2026-10-28/README.md`。

> **2026-10-28 03:xx CST at-cap 剂量与 live merge 撤单：** 只改 low
> 补腿 edge。cycle 口径 clean-six 2× 的 2c/3c/4c 为 **+$1,342.41 /
> +$1,359.66 / +$1,379.25**，merge 为 **+$39.25 / +$37.74 / +$34.81**；
> 4c-3c 只多 **+$19.59**（均值 +$3.27，t 1.148，95% CI
> [-$4.05, +$10.58]，b15 贡献 +$17.29），OOS 2× **-$2.93**、4×
> **-$12.36**；2c OOS **-$11.80**。**2c/4c 均不晋级，3c 仍是平台**。
> 旧 4c clean-six +$1,461.65 / OOS +$7.40 等数字来自 book-mode，已不采用。
> 同时修了 live
> 竞态：combined live 在 merge 前先撤本次 merge 集合内的旧挂单，撤单
> 未确认则跳过 merge；paper 事件账本严格复核为 **0 笔** merge 后旧
> quote 成交。03:52 CST 只读 parity：**8/8 exact**、config OK、0 fills，
> 成交级 parity 仍 pending。全量 **643 passed**。仍 **NO-GO、不上真钱、
> 不上杠杆**。
> 详见 `FINDINGS.md` §542–543 和
> `data/research/end_horizon/atcap_dose_2026-10-28/README.md`。

> **2026-10-28 03:xx CST yes24 OOS 否决：** YES 0.10–0.20 的
> cycle b22+b23 2× total **+$382.89** 仅高于 low85 **+$381.33** 约
> +$1.56，但 edge **8.243c vs 8.463c**、merge **+$9.58 vs +$6.67**、
> residual YES **93.10 vs 12.95 股**；4× 下 total **+$292.56** 低于
> **+$303.68**，edge **9.758c vs 10.536c**，residual YES 59 vs 0 股。
> **YES sleeve 继续
> 关闭**，low85 at-cap 3c 仍是唯一主候选；4/4 audit OK。详见
> `data/research/end_horizon/yes24_oos_2026-10-28/README.md`。

> **2026-10-28 04:xx CST 第三轮外部检索（结论不变）：** SSRN 6443103
> 的 Polymarket 长期样本显示前 1% 用户拿走 **76.5%** 利润，成功者
> 主要用限价单提供流动性，但月度持续性很弱；arXiv:2610.26789 的做市
> RL 在 417 个真实市场 held-out 上没有正平均组合价值；arXiv:2610.23517
> 的理想组合套利约每周 **3.5%**（扣费用），但存在腿成交不同步和容量
> 限制；arXiv:2609.23969 显示天气市场隐含预报在 **6/7** 城市优于 NBM。
> 外部证据不支持“merge 越多越安全”，也不支持“edge 必然不稳”。主候选
> 仍是 low85 at-cap 3c；当前 **NO-GO、不上真钱、不上杠杆**。详见
> `data/research/end_horizon/external_views_2026-10-28.md` 第 9 节。

> **2026-10-28 04:xx CST 目标式 pair engine 诊断（否决）：** 单独跑
> size20、24–48h、pair cap 0.98、YES floor 0.10、allow-single-leg、
> pair-at-cap 的目标式双边 engine，clean-six **+$31.94 / 0.153c**，
> 仅 **3/6** 正；pair lock **+$128.83**，但 residual **−$96.88**，
> merge/buy 只有 **13.4%**。b22+b23 **+$151.20 / 2.628c**，但 b23
> 结算覆盖仅 **75.48%**。b15 把 pair cap 放宽到 0.99、补腿放到 1c，
> merge/buy 升到 17.0%，total 反而从 **$193.91** 降到 **$185.42**。
> 独立审计 **8/8、0 errors**；全量 **643 passed**。**否决，不注册
> paper/live、不新增门禁**；主候选仍是 low85 at-cap 3c。详见
> `data/research/end_horizon/target_pair_engine_2026-10-28/README.md`。

> **2026-10-27 13:0x CST 严格 fail-closed 审计与错误数据清理（历史，见上方 10-28 收尾）：**
> 本轮把结算/报告链剩余的静默容错全部改成 fail-closed：`post_settle` 的
> arm state、`.done.json` 和 prereg 选择，`batch_summary` 的事件/状态/覆盖率，
> `cohort_preview` 的 universe/events，`carry_gate` 的指标，`adjudicate`、
> `cohort_mark`、`equity_curve`、`fill_audit`、`preregister_settle`、
> `criterion1`、`reconcile_settle`，以及天气 `cities/stations/bias/universe`
> 缓存和 `gate_scorecard` 现在都会拒绝坏 JSON、重复键、非有限值、坏事件行和
> 冲突的 condition endDate，而不是跳过。`batch_summary` 还修正了“同一臂
> settled 后又重开仓”仍被算作已解决的覆盖率漏洞；`post_settle` 的完成标记
> 改为原子写入。
>
> 12:56 CST 全量只读复扫：raw **11,119** 个 JSON、weather **15,249** 个
> JSON、gt **763,004** 行、trades **133,258** 行、books **5,984,075** 行、
> universe_hist **1,532,102** 行 / **1,134** 个快照、p_yes **2,204,432** 行；
> **0 bad JSON / 0 duplicate key / 0 non-finite / 0 API error / 0 越界或重复
> 成交 / 0 asset-condition 错配 / 0 crossed book**。扫描期间有 1 个 raw 文件
> 被采集进程原子替换而消失，不是坏数据。canonical B 决策账本 0 real/stale
> mismatch、0 bad event、0 duplicate fill；其他研究臂 3,210 个历史重复组仍是
> 只读非决策证据。`audit_replay.py` 对 48h/72h/strict 各 11 窗加 120h 4 窗，
> 共 **37/37、0 errors**；重新聚合的 `summary.json` 和 `window_configs.json`
> 与冻结文件完全相等。
>
> 12:55 CST B paper：cycle **1153**、**92 fills / 29 positions**；只读报价
> **91/91 行 exact**（row/kept parity 均 exact，off-grid/undersized/
> price-snapped 全 0）；92 笔成交审计 **0 violations / 0 pair-cap / 0
> fill-size / 0 stale-condition**，其中 62 笔因 2h 报价区间已裁剪只能验证
> print provenance。全量回归 **600 passed**，`compileall` 和 `git diff
> --check` 通过。`final_audit.py` 仍为 **NOT READY（2 项预期失败：120h 前向
> gate 未到期、判据 1 在 10-21/10-22 方向不一致）**。
>
> 清理结果：本轮没有发现新的活跃坏数据，因此没有新增隔离文件；已刷新
> `data/DATA_QUALITY.json`、当前 paper parity 快照和
> `data/CONCLUSION_READY.json`（仍为 false）。仍 **NO-GO、不上真钱、不上
> 杠杆、不改参数**。

> **2026-10-27 10:35 CST 严格解析与当前快照（历史，见上方 13:0x 收尾）：** 活跃数据扫描器、
> 账本审计器、成交审计器和 37 窗证据聚合器已全部切到真正严格 JSON 解析，
> 会拒绝非法转义、重复键和 NaN/Infinity。10:35 CST 全量只读复扫：raw
> 11,074 个 JSON、weather 15,149 个 JSON、gt 754,343 行、trades 131,148
> 行、books 5,934,495 行、universe_hist 1,514,507 行、p_yes 2,191,437 行，
> **0 bad JSON / 0 duplicate key / 0 non-finite / 0 API error / 0 越界或
> 重复成交 / 0 crossed book**。canonical B 决策账本 0 real/stale mismatch、
> 0 bad event、0 duplicate fill。`audit_replay.py` 37/37、0 errors；全量回归
> **569 passed**。10:30 CST 的 B paper 快照为 **46 fills / 18 positions**，
> 只读快照为 **77/77 行 exact**（row/kept parity 均 exact，off-grid、
> undersized、price-snapped 全 0），46 笔成交审计 0 违规；其中 11 笔因 2h
> 报价区间已裁剪，只能验证 print provenance，不能验证 interval。当前快照：
> `data/research/end_horizon/paper_live_parity_current_2026-10-27.json`。
> 冻结证据目录里的 06:42 CST、3 fills / 7 行快照保留为历史，不覆盖。
> 仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

> **2026-10-27 10:0x CST 清理收尾（历史，严格解析补充见上方）：** 活跃数据再次做全量只读复扫：
> raw 11,080 个 JSON、weather 15,102 个 JSON、gt 752,694 行、trades 130,843
> 行、books 5,921,295 行、universe_hist 1,508,001 行、p_yes 2,189,687 行，
> **0 bad JSON / 0 duplicate key / 0 non-finite / 0 API error / 0 越界或重复
> 成交 / 0 crossed book**。另有 5,731 个研究/快照 JSON/JSONL、12,528,897 行
> 同样 0 错误。canonical B 决策账本 0 real/stale mismatch、0 bad event、
> 0 duplicate fill（5 组仅浮点舍入）；09:59 CST 的 34 笔 paper fills 独立审计
> 0 违规。`audit_replay.py` 对 37 个冻结窗重新执行完整审计，仍 **37/37、0
> errors**；全量回归 **563 passed**。
> 本轮还修了一个 paper/live 对齐 bug：paper 的 3h `_mid_hist` 只存在内存，
> 预览/重启会读到过期 prewarm，导致 q sleeve 的 stable-3h 过滤把 76 行报价
> 全部丢掉，出现 11 vs 87 的假 parity。现在 `_mid_hist` 随 paper state 持久化，
> dry-run 也会复制 paper 历史；B paper 已于 09:58:15 CST 平滑重启到新代码
> （PID 64448，配置指纹/时钟不变），状态含 1,091 个条件的中间价历史，预览为
> **93/93 行 exact**（10:05 CST）、off-grid/undersized/price-snapped 全 0。
> 预览还改为只使用 `book.ts <= paper snapshot_ts` 的盘口，避免把下一轮盘口
> 用来复现上一轮报价的因果性错误。
> 清理动作：两份已明确作废的结算快照 `resolution_20261026T0450Z`（漏 Kuala
> Lumpur 30C）和 `resolution_20261026T1958Z`（漏 Houston 82-83F）已移出
> `_frozen/`，活跃冻结结算输入只保留完整的
> `resolution_20261026T2042Z`；旧的 2026-10-14 `data/live_state.json` 也已
> 隔离，避免后续实盘误继承旧报价状态。所有移出文件均记录 SHA256 和原因：
> `_quarantine_2026-10-27/pre_settlement_supplement_20261027/`、
> `_quarantine_2026-10-27/stale_live_state_2026-10-27/`。研究臂的 3,210 个
> 历史重复组仍保留为只读非决策证据，不进入 B 结论；不删除历史实验。
> **仍 NO-GO、不上真钱、不上杠杆、不改参数。**
> **2026-11-05m 最终资源边界：** 旧的 `data/research/_frozen/` 冷备及其余
> 20 个终止研究恢复包已永久退役，合计 **482.71 MiB**；来源、大小和 SHA-256
> 保留在 `data/research/cleanup_2026-11-05m/`。当前 Stage-T、回测和数据采集
> 均不依赖这些包。生产仍 **NO-GO**。

> **2026-10-27 05:4x CST 最终结算证据清理（历史，已被上方收尾补充）：** 37 窗最终重跑累计修复了
> 残仓在 `endDate+3600s` 宽限内被提前结算（仅 `strict__b__16`，realized/total
> 各多计 **+$4.46869**）、盘中午间权益误用过期盘口、实时成交 key 的到达证据
> 优先级，并把独立审计补到 pair-cap + settle-grace + cash + tick + arrival +
> exact quote-book 字段 + resolution coverage + 逐周期 fresh-book maxDD。
> 本轮又修复了旧结算 sidecar 只按 2026-10-23T16:30Z allow-list 抓取、漏掉
> 之后进入 universe 的 Kuala Lumpur 30C，并进一步发现上一版冻结
> `settled_cache` 漏掉 Houston 82-83F 的明确 NO winner。新的 2042Z 补充覆盖
> 349/349 个有成交条件，Houston 的 32.63 NO @ 0.83 在 48h/72h `b23_oos`
> 各实现 **+$5.5471**；严格 24h/OOS、120h 和 48h/72h 8 窗均不变。Gamma
> 原始 winner、closedTime、cache、sidecar、frozen endDate 与回放 settled map
> 进一步扩展到 37 窗 settled 集合的全部 **8,408/8,408** 个条件，逐项一致且
> 0 错误；另有 **350/350** 个成交/proof 快照条件（含 arrival-proof 专用条件）
> 全部有明确 winner。
> 当前证据为
> `data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/`：
> strict 120h **+$1,772.39 / realized 4.299c / total 3.485c / 4-of-4**；
> strict 8 窗 **-$388.68 / realized 0.115c / total -1.964c / total 正窗
> 3-of-8 / maxDD $1,029.67**；strict OOS **-$154.11 / realized 0.089c /
> total -3.606c / total 正窗 0-of-3 / maxDD $679.09**；48h 8 窗
> **+$1,015.40 / 5.130c / 7-of-8**、OOS **+$307.03 / 7.184c / 3-of-3**；
> 72h 8 窗 **+$1,168.96 / 5.906c / 7-of-8**、OOS **+$332.64 / 7.783c /
> 3-of-3**（48h/72h 的 realized 与 total edge 相同）。37/37 独立审计
> 0 错、4,515 maker fills、现金对账全过；两个窗口重跑 JSON 逐字节一致。
> 旧 resolutionfix 证据隔离到
> `_quarantine_2026-10-27/pre_settlementfix/`，更早 gracesettle 在
> `_quarantine_2026-10-27/pre_resolutionfix/`，tickprovenance 在
> `_quarantine_2026-10-27/pre_gracesettle/`；
> 旧 1x B paper 账本隔离到 `_quarantine_2026-10-27/pre_queue_mult_1x/`，
> 新 B paper 已在 03:16:55 CST 从空账本以 `queue_mult=2.0` 重启，配置指纹和
> 报价行 parity 均通过；06:42 CST 已有 3 笔前向 paper maker 成交，独立
> fills 审计 0 违规。06:58 CST 活跃数据复扫 743,447 gt / 128,974 trades /
> 5,851,348 books / 1,484,531 universe_hist 行均 0 语义错误；10,909 个
> raw-cache JSON 与 14,955 个 weather JSON 也 0 bad / 0 API error payload。
> 8 个后写入的 `No orderbook exists` 缓存已隔离；活跃 p_yes 账本当前
> **2,173,528** 个 last-write-wins 唯一键、0 重复。canonical B paper
> 决策账本为 **0 real/stale mismatch、0 bad event、0 duplicate fill**，
> 仅 1 组浮点舍入；其他研究臂的 3,210 个历史重复组和 14,936 个舍入组
> 已单独标为非决策证据，2 个无 events 的空账本移入
> `_quarantine_2026-10-27/orphan_state_2026-10-27/`。全量回归
> **563 passed**。仍 **NO-GO、不上真钱、不上杠杆、不改参数**。

> **2026-10-22 重要更正：该账户不是盈利基准。** 资料页的 +$39.65K 是 realized-only（页面 tooltip 明确排除未平仓浮亏）；
> 把 10,500 个未平仓 YES 尾巴按 `realizedPnl + cashPnl` 计入后，真实净盈亏是
> **−$57.1K**（见 FINDINGS §195、`scripts/target_pnl.py`）。它唯一净正的是
> YES 0.1–0.3 桶；`<0.1` 的 YES 彩票尾巴亏 −$66K。本项目要学的是它的执行骨架，
> 不是它的铺量；目标应是**正 EV**，不是复制它的成交量。
>
> **2026-10-22 09:20 新进展：** 干净回放显示只有腿价 >=0.60 的 leg 总 edge 为正；
> favorite-only `h8fav6f` 8h 投影 **+5.00% net/vol、+$723/day**（$8k 内），
> `h8fav6g` +4.25%/+$421/day。三条独立证据同向，已作为实盘候选；
> **但真实 settle 未过，readiness 仍 NO-GO，禁止上真钱。**

> **2026-10-26 历史门禁：NO-GO。** B 冻结磁带历史为严格 120h
> **+$1,772.39 / 4.299c / 4-of-4**，但严格 8 窗 headline **-$388.68
> (3/8)**、严格 OOS **-$154.11 (0/3)**；当前 B paper 仍无 config
> fingerprint、实际 `queue_mult=1.0`（证据为 2.0），当时的 120h/30d gate 未过，
> `CONCLUSION_READY=false`。`final_audit.py` 报 4 项失败（预注册与 CLOB
> probe 已补齐）。禁止真钱和杠杆。

## 结论速览

- 该账户做的是**天气温度阶梯市场的双边做市套利**, 不是"预测天气"。
- 100% 只买入(0 卖出): 在同一档位同时低价买 Yes 和 No, 两腿成本之和 < $1 时
  立刻 `MERGE` 换回 $1, 锁定差价。
- 成交有**两个渠道**, 且互补撮合是主渠道: taker 砸买价(11%) +
  taker 买对侧触发铸币配对(67%, 我们挂的 Yes 单被"买 No 的 taker"吃掉)。
- 天气市场**只对 taker 收 5% 手续费**, maker 免费且有 25% 返佣 —— 所以必须做 maker。
- 实测双边价差中位数 **2.00%**; 盈亏平衡要求双腿同时成交概率 **r > 1/3**。
  直接测量: 目标账户 realized r ≈ **0.50**(去右删失); 我们的影子盘在**相同观测窗口**
  下 r 与它持平或更高(`scripts/target_r.py`), tape 口径 r ≈ **0.39~0.43**。
- 以 $30k 资金计, 模型给出约 **$200/天** 净利, 与目标账户的 ~$180/天吻合。
- **4g 首判(10-14 批次, 2026-10-15 夜)**: A/B 终判(事前写死口径)对称盘胜
  (realized+settled $301.40 vs $243.37, 三个市场口径同向; 门控盘只赢资金效率);
  但**天气模型没有预测优势**——同刻配对 Brier 市场显著更好(n=232~389, t≈+5),
  `eq_wx` 类期望会虚高。策略价值在做市/配对本身。详见 GO_LIVE.md §0.1、
  FINDINGS.md §74-§80、报告 `data/post_settle_2026-10-14.txt`。
- **4g 复判(10-15 批次, 2026-10-16 13:38 自动落地/14:54 修复重发, §86/§87)**:
  全链自动触发+验收 6/6; **判据 1 市场显著更好**(池化 n=228, model 0.2144 vs
  market 0.1559, t=+4.77; 27~28h 远月口径, 与 1~6h 历史版同向); **判据 2 对称盘
  再胜**(realized+settled $361.47 vs $154.03, −$207.44; 资本效率 +13.49% vs
  +8.84% 也翻转为对称盘); 门控阈值体检(全量 4631 桶)稳健: min_p 0.02
  dead-but-WON 4/2509、locked-lost 0。报告 `data/post_settle_2026-10-15.txt`。
  **上线含义: 不做价值门控。**

详见 [ANALYSIS.md](ANALYSIS.md)(对手方行为拆解)、[FINDINGS.md](FINDINGS.md)(阶段结论)、
[CONCLUSION.md](CONCLUSION.md)(最终结论工作稿,含预注册判定规则)和 [PLAN.md](PLAN.md)(路线图)。

## 快速开始

```bash
python3 scripts/status.py             # 一条命令看全局(进程/磁带/天气/影子盘/r)

# 常驻采集(后台, 跨轮存活)
python3 scripts/recorder.py --minutes 1440 --book-every 120 \
  --book-budget 90 --book-workers 8 --extra-book-budget 60 \
  --extra-book-workers 4                              # 盘口 + 实时成交
                                      # 成功提交后原子写 data/tape/books_commit.json
python3 scripts/sweeper.py  --minutes 1440 --workers 4        # 权威成交(逐市场全量)

python3 scripts/weather.py            # 49 城预报 + 档位 p_yes
python3 scripts/scan.py               # 扫描当前 edge, 存快照
python3 scripts/scan_tags.py          # 跨类别四条件扫描(9 tags, 修掉 /markets 忽略 tag_slug 等坑; §88)
python3 scripts/tag_scan_daily.py     # 每日重扫(常驻, 24h 循环; C1 秒持续观察)
python3 scripts/nonweather_universe.py # C1: 非天气跟踪名单(四条件筛+旧名单合并; §94)
python3 scripts/tag_persistence.py    # 候选跨扫描存活率(过筛/采样两列; 10-20 决策读数)
python3 scripts/city_pnl.py           # 两盘按城市聚合 realized(城市×盈亏×成交; §89)
python3 scripts/rewards_yield.py      # 做市奖励金化: 官方公式 S/Q_min + 池子 $/天(§90)
python3 scripts/reward_share.py       # 触价竞争折算份额估计(§93)
python3 scripts/capital_need.py       # 库存成本时间序列 -> 资金需求/被卡时间占比(§95)
python3 scripts/capture_audit.py      # 非天气成交抓取率审计(v2 condition 地面真值; §94)
python3 scripts/adverse_selection.py  # 成交后中值漂移(逆向选择)按城市聚合(§96)
python3 scripts/fill_audit.py         # 应成交 vs 实成交审计(0 成交 bug 的回归网; §94)
python3 scripts/arms_readout.py       # 8 盘实验完整性(cap/band/edge/city/size)+统一读数(§95)
python3 scripts/fill_model.py         # 双渠道填充模型 → r
python3 scripts/queue_check.py        # 影子成交的队列位置分类 + 「只算队首」悲观下界(§62)
python3 scripts/queue_survival.py     # B_ 占比时序 + taker 大小校准的存活率(§91)
                                      # 每日任务另追加 queue_replay 反事实账本(join vs improve)
python3 scripts/queue_replay.py       # FIFO 队列模型重放我们自己的报价(§63; --validate 自检,
                                      #    --no-seed 纯流量视图, --shift-joins 报价位置上移 1 tick 的反事实)
python3 scripts/queue_ab.py           # 同窗口交叉核对 §62 硬过滤 vs §63 FIFO + 双向 A/B 裁决(§63.6)
python3 scripts/capital_efficiency.py # 资金效率:库存-时间曲线 → ROI/周转/持有时间 + A/B 重叠窗口对比(§65)
python3 scripts/cohort_mark.py --end 2026-10-14T12:00:00Z   # 结算前的「市场定论」标记(§66)
python3 scripts/equity_curve.py --clob --clob-history        # 市价计价的诚实权益曲线:tape/flat/CLOB历史/实时订单簿四口径 + 陈旧度(§67)
python3 scripts/realized_drawdown.py PAYLOAD... --json-out out.json  # 只认最终0/1结算+已完成merge; 浮亏/未决不计; 成交晚于结算直接报错
python3 scripts/post_settle.py --watch
                                      # 结算守望:批次自动发现(两盘 book 里有仓/有结算标记的 end),
                                      #   决议≥80% 自动跑完整 4g 判定链并落盘(§69/§74/§77);
                                      #   链含 ledger_audit/reconcile/prereg --verify/cohort_mark/
                                      #   adjudicate/gate_scorecard/equity_curve/verdict_check(自检, §83)
python3 scripts/prereg_watch.py       # 每日事前登记冻结(写一次幂等; 21 时后、日切后不久, §78)
python3 scripts/verdict_preflight.py  # 判定前就绪检查: 监管/台账/tape新鲜度/登记覆盖/.done/CLOB/磁盘 (§78.1)
python3 scripts/verdict_check.py      # 报告落地后的 6 节点验收 + 判据1原表(PLAN 4g 清单, 只读不写; §83)
python3 scripts/criterion1.py --cohort 2026-10-15T12:00:00Z
                                      # 判据1批次版: 同刻配对 Brier(模型 vs 市场), 两臂去重 + 池化 t(§84)
python3 scripts/preregister_settle.py # 结算事前登记:冻结「模型/市场价」对现持仓的兑现预测(§64; --clob 带当前 CLOB 价)
python3 scripts/preregister_settle.py --verify data/prereg/prereg_2026-10-14_data_shadow.json
                                      # 结算后用同一份冻结文件对账(实际 vs 模型 vs 市场)
python3 scripts/shadow.py --minutes 1440 --cycle 90   # 影子纸面做市
python3 scripts/audit_fills.py        # 逐笔审计影子盘成交
python3 scripts/report.py             # 影子盘 P&L / 风险报告
python3 scripts/live.py --check       # 实盘连通性检查(只读; 打印 v2 交易所/pUSD)
python3 scripts/live.py --sign-check  # 用官方 SDK 签一单并与链上 v2 格式交叉校验(不发单; 仅需 PRIVATE_KEY, 无 POLY_FUNDER 时自动派生代理钱包=实盘路径)
python3 scripts/live.py --preflight  # 实盘就绪检查(只读): 签名/钱包/approvals/gasless/pUSD 余额 -> GO/NO-GO
python3 scripts/live.py --probe-order --live --confirm-live  # 仅协议探针；策略真钱单未通过 120h gate 前禁止
python3 scripts/exchange_v2.py --verify  # 链上验证 CTF Exchange v2 订单签名格式
python3 scripts/verify_merge_path.py --sdk  # 本地构造 SDK 的 merge 调用并核对路由(不发交易; §60.7)
python3 scripts/test_exchange_v2.py   # 离线回归: v2 订单格式锚定真实链上成交
python3 scripts/live.py               # 实盘 dry-run(打印将要下的单)
python3 scripts/live.py --loop        # 实盘循环(dry-run; --live --confirm-live 才真下单)
python3 scripts/live.py --merge --redeem            # dry-run 排练结算动作; 设 POLY_FUNDER 后按真钱包的
                                                    # MERGEABLE/REDEEMABLE 视图打印计划(只读, 不发交易)
> 以下 `cap1000_atcap3c` 命令仅保留为历史 profile 的只读审计/演练接口。
> 该 arm 已于 **2026-11-02T19:01:07Z** terminal FAIL，禁止据此启动 paper
> 或 live 进程；任何 live 命令仍应被 120h PASS / conclusion / unlock gate 拒绝。

python3 scripts/live_combined.py --show-config --profile cap1000_atcap3c
                                                    # 1K 配置/报价计划(只读)
python3 scripts/combined_live_preview.py --state-dir data/shadow_combined_cap1000_q25_low20_atcap3c_8095 --profile cap1000_atcap3c
                                                    # 与 1K 影子快照逐行 parity 审计(只读)
python3 scripts/live_combined.py --profile cap1000_atcap3c --shadow-state data/shadow_combined_cap1000_q25_low20_atcap3c_8095 \
  --no-merge --no-redeem                            # 1K 实盘 dry-run; 不签名/不发单
                                                    # 省略 --shadow-state 时也会自动读取该 profile 的 paper state
                                                    # 只有 --no-shadow-state 才使用空仓演练
python3 scripts/live_combined.py --loop --minutes 60 --interval 30
                                                    # combined 实盘循环 dry-run
python3 scripts/live_combined.py --profile cap1000_atcap3c --check-live-gates
                                                    # 1K 官方 120h、paper 配置与最终结论门(只读)
python3 scripts/live_combined.py --profile cap1000_atcap3c --preflight
                                                    # 只读账户检查: approvals/gasless/pUSD>=1000/仓位
python3 scripts/live_combined.py --profile cap1000_atcap3c --audit-live
                                                    # append-only 账本 vs 钱包 trades/positions/orders/activity
python3 scripts/live_combined.py --profile cap1000_atcap3c --flatten
                                                    # 管理持仓卖出演练; 不发单
POLY_ALLOW_LIVE=1 python3 scripts/live_combined.py --profile cap1000_atcap3c \
  --live --confirm-live --flatten                  # 紧急退出: 先确认撤单, 再 FAK/FOK SELL
python3 scripts/live_combined.py --loop --minutes 1440 --interval 30 \
  --profile cap1000_atcap3c --live --confirm-live    # 还需 120h PASS + CONCLUSION_READY + live unlock/lock
                                                    # 完整实盘/账本/卖出链路见 docs/LIVE_PIPELINE.md
                                                    # live loop 自带 SDK 0.14 订单心跳(4s)；进程失联由交易所超时撤单
                                                    # 启动会拒绝 unmanaged 仓位/挂单；未确认 merge/redeem 禁止新报价
python3 scripts/verify_merge_path.py  # 链上验证: 市场用哪种抵押物(决定 MERGE 走哪个合约)
python3 scripts/verify_merge_path.py --tx 0x...  # 解码真实 merge 交易(relay->proxy->collateral adapter)
python3 scripts/simulate.py           # P&L 模型 + 敏感性分析

python3 scripts/gate_scorecard.py     # 天气门控对已结算市场的裁决记分卡(Brier/尾部错误)
python3 scripts/forecast_error.py     # 真实预报误差(Previous-Runs API)+ lead-aware 门控记分卡
python3 scripts/nowcast_gain.py       # C4: METAR nowcast vs 纯预报 的分层 Brier/配对 t(§92)
python3 scripts/batch_summary.py      # E: 跨批次判定汇总表 + CONCLUSION-READY 门槛(§86/§94)
python3 scripts/cohort_preview.py --cohort 2026-10-16T12:00:00Z
                                      # 批次中期预览:merge/settle/城市亏损(正式报告前的跟踪)
python3 scripts/reconcile_settle.py   # 影子盘持仓 vs 真实结算对账(检验 eq_wx 兑现)
python3 scripts/adjudicate.py         # 最终裁决: 主盘 vs 价值门控盘(realized+settled, 非 eq_wx)
python3 scripts/edge_ledger.py        # 裁决: 我们的模型 vs 市场价(需台账积累数天)

# A/B: 主盘(对称做市) vs 价值门控盘(只买 <= 模型公允值的腿), 同 tape 并行
python3 scripts/shadow.py --state-dir data/shadow_vg --value-gate --cycle 90
python3 scripts/shadow.py --state-dir data/shadow_nc --exclude-cities <12城> --cycle 90
                                            # C6: 排除两盘双亏城市(§89)
python3 scripts/shadow.py --state-dir data/shadow_rs --reward-size --cycle 90
                                            # C6: 报价 size=max(cfg, rewardsMinSize)(§90)
python3 scripts/shadow.py --state-dir data/shadow_nw --no-weather-gate \
    --universe-file data/tape/nonweather_universe.json \
    --books-file data/tape/nonweather_books.jsonl \
    --prints-files data/tape/nonweather_trades.jsonl --cycle 90
                                            # C1 步骤2: 非天气只读影子盘(§94)
python3 scripts/watchdog.py --interval 60   # 守护全部 15 个: recorder/sweeper/shadow×8(主/vg/nc/
                                            #   rs/nw/ct/e2/c1k)/post_settle/adjudicate/prereg/scan_tags + 自身
                                            #   + 磁带陈旧自愈(books>20min / gt>30min 且进程活着 -> 重启; §95)

python3 scripts/test_paircap.py       # 回归: 影子盘绝不完成 >$1 的配对
python3 scripts/test_live_logic.py    # 回归: 实盘"成交即撤对侧腿" + 库存聚合 + SDK 分页解包
                                      #       (假客户端镜像真实 SDK 的 Paginator/Page 语义, §61)
python3 scripts/test_live_combined.py  # 回归: combined live 参数/事件 cap/增量行情/parity/guard
python3 scripts/test_live_ledger.py    # 回归: append-only 账本/重启恢复/并发写/merge/redeem/sell
python3 scripts/test_live_fill_watch.py # 回归: 认证 user websocket 唤醒/轮询降级
python3 scripts/test_live_heartbeat.py # 回归: SDK 0.14 订单心跳/mismatch/失联 stale
python3 scripts/test_live_parity_report.py  # 回归: live ledger vs paper fills/positions
python3 scripts/test_combined_live_preview.py  # 回归: 共享报价计划/tick/最小单/同价去重
python3 scripts/test_settle.py        # 集成: 结算路径端到端(用已结算市场); 离线部分: 未决不清零 / 结算标记 / rotate 防饿死(§73)
python3 scripts/test_exchange_v2.py   # 回归: v2 订单格式锚定真实链上成交
python3 scripts/test_adjudicate.py    # 回归: 最终裁决记账(realized+settled, 非 eq_wx)
python3 scripts/test_shadow_state.py  # 回归: 状态/磁带边界(universe 回退, 坏 JSONL/盘口 fail-closed, 原子写拒绝 NaN, end 冻结)
python3 scripts/test_watchdog.py      # 回归: 守护逻辑(重启/pid 对齐/重复实例收敛/严格身份校验; 不碰真实 .pids)
python3 scripts/test_queue_check.py   # 回归: 队列位置分类(quote-time/快照回退) + 只算队首的重放(§62)
python3 scripts/test_queue_survival.py # 回归: B_ 存活率(> ahead)+ 两界插值(§91)
python3 scripts/test_scan_tags.py      # 回归: asks 最优在最后/宽盘有效/交叉盘病态(§88)
python3 scripts/test_city_pnl.py       # 回归: 城市归属/未映射计数/merge+settle 求和(§89)
python3 scripts/test_rewards_yield.py  # 回归: 官方计分公式/单位/生效期/单边/3(§90)
python3 scripts/test_reward_share.py   # 回归: 触价竞争 Q_min 与份额(§93)
python3 scripts/test_tag_persistence.py # 回归: 五条件筛选 + 采样/过筛区分
python3 scripts/test_nonweather_universe.py # 回归: 非天气名单(筛/排除天气/合并/过期/截断; §94)
python3 scripts/test_batch_summary.py # 回归: 判定报告解析 + E 门槛矩阵(§94)
python3 scripts/test_cohort_preview.py # 回归: cohort 过滤 + 聚合(§86 附注)
python3 scripts/test_shadow_gate.py   # 回归: 影子盘门控开关(weather-only/非门控/城市排除/资产映射; §94)
python3 scripts/test_capital_need.py  # 回归: 库存成本重放 + 时间加权分位/被卡占比(§95)
python3 scripts/test_capture_audit.py # 回归: 成交去重键 + 已抓集合解析(§94)
python3 scripts/test_adverse_selection.py # 回归: 中值漂移查找/聚合(§96)
python3 scripts/test_fill_audit.py    # 回归: 应成交匹配规则(直接+互补; §94)
python3 scripts/test_arms_readout.py  # 回归: 变体盘策略不变量(cap/band/edge/city; §95)
python3 scripts/test_tape_watch.py    # 回归: 磁带陈旧判定 + 重启/冷却(§95)
python3 scripts/test_nowcast_gain.py   # 回归: 分层 Brier/配对 t/收盘后剔除(§92)
python3 scripts/test_queue_replay.py  # 回归: FIFO 重放(REBUILD 语义/队首与 join/种子库存反推/配对记账, §63)
python3 scripts/test_preregister.py   # 回归: 结算事前登记(聚合口径/拒绝覆盖/对已结算市场的 `--verify`, §64)
python3 scripts/test_capital_efficiency.py  # 回归: 资金效率重建(库存序列/子窗口起点/持有时间, §65)
python3 scripts/test_cohort_mark.py    # 回归: 结算前批次的当前 CLOB 标记(赔付数学/分组/无价仓位/未决≠0, §66/§68)
python3 scripts/test_equity_curve.py   # 回归: 诚实权益曲线(反向退账/四种 mark/陈旧计量/回撤, §67)
python3 scripts/test_realized_drawdown.py  # 回归: 结算现金回撤/未来结算不泄露/BUY-only fail-closed/最差独立窗口
python3 scripts/test_edge_ledger.py    # 回归: 模型-vs-市场打分(未决过滤/三要素匹配/Brier, §68)
python3 scripts/test_post_settle.py    # 回归: 结算守望(去重计数/已结算出队仍计数/阈值门控/流水线顺序, §69/§73)
python3 scripts/test_settle_rehearsal.py  # 结算彩排: 默认当前 B 账本副本,五路对账(§70); legacy 用 --src data/shadow
python3 scripts/ledger_audit.py        # 台账一致性: events.jsonl 重放 vs state 持仓(锚点=state.started, §71)
                                      #   --prune-dups: 修剪崩溃重复事件(备份+重审验证, 不通过自动回滚)
python3 scripts/test_ledger_audit.py   # 回归: 台账审计(崩溃重复→可修剪 / 自洽重复不误报 / 浮点噪声; §71)
python3 scripts/test_shadow_wal.py     # 回归: events WAL(截断/迁移/短文件与坏边界拒绝/torn tail; §71)
python3 scripts/rebuild_universe.py    # 修盘: 12h hist 快照并集修复被部分页削过的 universe.json(默认干跑, --apply 写回; §72)
python3 scripts/test_universe_merge.py # 回归: universe 并集保底/到期收缩/parse_end UTC 锚定/rebuild(§72)
python3 scripts/test_pmlib_fetch.py    # 回归: fetch 健壮性(可选回退缺失不崩/失败降级/网络熔断器, §74.3/§79)
python3 scripts/test_prereg_watch.py   # 回归: 每日登记冻结(时点前不冻/缺文件只冻一次/绝不重冻, §78)
python3 scripts/test_verdict_check.py  # 回归: 判定验收脚本(合成报告 + 7 处变异逐一命中, §83)
python3 scripts/test_criterion1.py     # 回归: 判据1池化(两臂去重/秒级冻结合并/关市后排除, §84)
```

## 环境说明

本机所有 `*.polymarket.com` 直连均超时(DNS 污染), 全部 API 调用经
`scripts/pmlib.py` 走 SOCKS5 代理(`127.0.0.1:10808`)抓取并本地缓存。
Open-Meteo 与 NOAA 的接口可直连。

**结算源很关键**: 每个温度市场按特定**机场/气象台**观测结算(NOAA METAR、
香港天文台等), 不是城市网格。天气层因此:
1. 用 `data/weather/stations.json` 的**站点坐标**做预报(不是城市中心);
2. 用 `aviationweather.gov` 的 **METAR 实测**(就是结算源本身)锚定当日极值;
3. 支持美国市场的**华氏度 2°F 档位**(换算成摄氏度统一处理);
4. **天气市场是 neg-risk**：CTF 仓位由适配器的 **WrappedCollateral** 抵押, 所以
   MERGE 必须调 `NegRiskAdapter.mergePositions(conditionId, amount)`
   (`0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296`), 不能用 USDC 直调 CTF(会 revert)。
   目标钱包实测 1125 次 MERGE + 255 次 neg-risk CONVERSION。
5. sigma 含**真实预报误差**(`scripts/forecast_error.py` 用 Open-Meteo Previous-Runs
   API 测得 day-ahead sd≈1.1°C), 并按市场 lead(今天/明天)在平方和上合成 ——
   明天的市场(占宇宙 44%)不再被高估置信度。
6. **协议已迁移到 CTF Exchange v2 + pUSD**(§51)。天气(neg-risk)市场现在结算在
   `0xe2222d279d744050d28e00520010520000310f59`(旧 neg-risk 交易所 `0xC5d563A3…`
   已死), 抵押物是 **pUSD**(`0xc011a7e1…`), 订单是新的 EIP-712 v2 格式
   (domain version "2", 11 字段 Order)。
   **`py-clob-client` 已被官方归档、对新协议完全失效**;实盘层改用官方新 SDK
   **`polymarket-client`**(`Polymarket/py-sdk`, `pip install polymarket-client`),
   它同时提供代理/存款钱包的 gasless 执行路径。`scripts/exchange_v2.py` 保留为
   独立、经链上逐字节验证的 v2 订单格式参考,并用 `live.py --sign-check` 与 SDK 交叉校验。
   注意:当前官方协议文档说明 merge/redeem 返还 pUSD,回收资金可直接继续下单;
   实盘仍会每轮重读 pUSD 余额并受 `collateral_guard` 约束。

## 目录

| 路径 | 说明 |
|---|---|
| `scripts/pmlib.py` | 抓取层(代理 + 容错 JSON + 缓存) |
| `scripts/scan.py` | 盘口扫描 / 事件拉取 |
| `scripts/recorder.py` | 常驻盘口 + 实时成交流采集 |
| `scripts/sweeper.py` | 逐市场权威成交采集(完整层) |
| `scripts/fill_model.py` | 双渠道填充模型 → r |
| `scripts/weather.py` | 天气层(站点坐标 + METAR 实测 → 档位概率, 支持 °C/°F) |
| `scripts/target_r.py` | 同口径 r 对照(我们的影子盘 vs 目标账户) |
| `data/weather/stations.json` | 各市场结算站点坐标 + ICAO |
| `data/contracts/` | 已验证合约快照(CTF Exchange v2 / pUSD ABI+源码; §51 证据) |
| `scripts/quote_engine.py` | 报价引擎(edge 过滤 + 天气门控) |
| `scripts/shadow.py` | 影子纸面做市 |
| `scripts/status.py` | 全局状态面板(含每盘 `ledger:` 一致性一行, §71) |
| `scripts/audit_fills.py` | 影子盘成交逐笔审计 |
| `scripts/live.py` | 旧单 sleeve 兼容/只读工具；普通真钱策略执行已锁定，策略单必须走带冻结 profile 与 120h gate 的 `live_combined.py --profile cap1000_atcap3c` |
| `scripts/live_combined.py` | base5/tail5 双 sleeve 实盘执行器; 与影子盘共用 `quote_combined`, 共享预算/事件 cap, dry-run 默认 |
| `scripts/live_fill_watch.py` | 官方 SDK 认证 user websocket 唤醒; 只缩短成交保护延迟, 账户 trade 列表仍是最终事实源 |
| `scripts/combined_live_preview.py` | combined live 共享报价计划 + 影子快照逐行 parity 审计(只读) |
| `scripts/exchange_v2.py` | **CTF Exchange v2** 订单格式独立参考 + 链上 `hashOrder`/`validateOrderSignature` 自检 |
| `scripts/test_exchange_v2.py` | 离线回归: v2 domain/typehash/结构体锚定真实成交 tx |
| `scripts/ctf.py` | CTF/NegRiskAdapter 常量 + wcol positionId 计算(共享) |
| `scripts/verify_merge_path.py` | 链上验证市场的抵押物/正确 MERGE 调用 |
| `scripts/calibrate_weather.py` | 天气模型对已结算市场校准(bias/sigma) |
| `scripts/gate_scorecard.py` | 天气门控对已结算市场的裁决记分卡 |
| `scripts/forecast_error.py` | 真实预报误差测量(Previous-Runs API)+ 诚实门控记分卡 |
| `scripts/deadline_ladder_oot_catalog.py` | V8 独立 tag 目录抓取: 预注册 tag、去重、V7 overlap 剔除、all-tags fail-closed |
| `scripts/deadline_ladder_oot_scan.py` | V8 deadline-ladder 复现 runner: 冻结信号/费用/集中度 gate, 输出 RESULT_V8 |
| `scripts/reconcile_settle.py` | 影子盘持仓 vs 真实结算对账 |
| `scripts/adjudicate.py` | 最终裁决: 对称盘 vs 价值门控盘(realized+settled) |
| `scripts/watchdog.py` | 守护 recorder/sweeper/shadow/shadow_vg/adjudicate 五个常驻进程; 每轮对齐 `.pids`、收敛重复实例、严格身份校验后才杀进程 |
| `scripts/edge_ledger.py` | 裁决我们的模型 vs 市场价(用 pyes_ledger + books + 结算) |
| `data/weather/pyes_ledger.jsonl` | 我们 live p_yes 的追加台账(供 edge 裁决) |
| `scripts/test_paircap.py` | 回归: 配对成本封顶(§36) |
| `scripts/test_adjudicate.py` | 回归: 最终裁决记账(已结算/未结算两态; §43/§46) |
| `scripts/test_shadow_state.py` | 回归: 状态/磁带边界(universe 回退、坏 JSONL/盘口拒绝、原子写拒绝 NaN、`freeze_ends`; §60.1/§71) |
| `scripts/ledger_audit.py` | 台账一致性审计: events 重放 vs state(`--prune-dups` 修剪崩溃重复事件, 备份+重审+自动回滚; §71) |
| `scripts/test_ledger_audit.py` | 回归: 台账审计三态 + 修剪验证 + 幂等(§71) |
| `scripts/test_shadow_wal.py` | 回归: events WAL 截断/迁移；短文件、中线边界、坏事件均 fail-closed(§71) |
| `scripts/rebuild_universe.py` | 修盘: 12h hist 快照并集修复被部分页削过的 universe.json(默认干跑; §72) |
| `scripts/test_universe_merge.py` | 回归: universe 并集保底(部分页/空 fetch/acceptingOrders/48h 宽限) + parse_end UTC 锚定(§72) |
| `scripts/test_live_logic.py` | 回归: 实盘撤对侧腿 + 库存聚合 + 15 单批量 + managed-token 隔离 |
| `scripts/test_live_combined.py` | 回归: combined live 配置/预算/事件 cap/增量行情/live guard/heartbeat stale |
| `scripts/test_live_ledger.py` | 回归: append-only 账本/重启恢复/并发写/merge/redeem/sell |
| `scripts/test_live_fill_watch.py` | 回归: user trade/order 事件唤醒 + 异步流离线测试 |
| `scripts/test_live_heartbeat.py` | 回归: SDK 订单心跳/mismatch/失联 stale |
| `scripts/test_live_parity_report.py` | 回归: live ledger vs paper fills/positions |
| `scripts/test_combined_live_preview.py` | 回归: 共享报价计划/tick snap/min_size/同价去重 |
| `data/tape/` | 盘口/成交/universe 磁带 |
| `data/weather/` | 城市表/预报/档位概率 |
| `data/shadow/` | 影子盘状态与事件 |

## 2026-10-27 数据审计状态

`gt.jsonl` 已清除 63,138 条 condition 污染/重复成交，sweeper 现在逐笔校验
asset 归属；B 历史回测统一使用冻结磁带
`data/research/_frozen/tape_20261025T1850Z/` 和 Gamma `closedTime`。
2026-10-27 05:04 CST 的最终活跃树扫描包含 10,784 个 raw 缓存文件
（0 bad JSON / 0 duplicate key / 0 non-finite / 0 API error）、gt 738,321
行、trades 128,058 行、books 5,806,582 行、universe_hist 1,105 个快照 /
1,469,951 行、pyes 5,365,107 行；语义错误全部为 0。`settled_cache` 为
19,622 条明确 winner（0 非明确 / 0 重复键）。110 个 state 目录的 ledger
重放 real/stale/bad-event 也全部为 0。
当前证据为
`data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/`：
该 37 窗重跑修复了 `universe_hist.vol24` 历史前视、`max_mid` 配置未生效、
`_mid_hist` 采样时点、窗口内结算，并进一步修复了 **tick 历史前视**、
**报价/结算顺序**、**同周期合并时序**和 **sweeper 迟到成交的 paper 可见性**。
旧版把每个条件的最终 tick 回填到
全部历史周期；复核发现 **1,607/4,641 笔成交**使用了当时不可知的 tick
（115 个条件、37/37 窗口），且旧审计只检查成交价是否在“记录下来的 tick”
网格上，不能发现未来 tick。后续复核又发现 8 个只在 `gt.jsonl` 中出现、
且 sweeper fetch batch 可证明晚于成交 2 小时、实时 `trades.jsonl` 未捕获的
fill sweep；paper 会丢弃这些 print。旧 `tickcausal` 目录已隔离到
`data/research/_quarantine_2026-10-26/pre_paper_arrival/`。新目录的
4,515 笔成交中 **0 笔**违反 paper 2h 可见性；采集器现在为每条新成交写入
`ingest_ts`，未来磁带不再依赖推断。

最终复核又发现并修复：最终残仓没有等待 `endDate+3600s` 就结算（仅
`strict__b__16`，realized/total 各多计 **+$4.46869**）；盘中午间权益使用过期
盘口，和 paper/live 的 fresh-book 口径不一致。37 窗用最终代码重跑后，fills
逐笔不变，settled 映射因补全真实 `closedTime` 和 Houston winner 而扩大；
相对上一版 resolutionfix，只有 48h/72h 的 `b23_oos` 两窗发生经济变化
（各 **+$5.5471**）；maxDD 在 37/37 窗口按 fresh-book 口径重算。
4,515 笔 maker 成交全部通过 cash、pair-cap、settle-grace、因果 tick、quote
book 字段和 paper 到达审计。旧 tickprovenance 目录隔离到
`_quarantine_2026-10-27/pre_gracesettle/`，gracesettle 目录隔离到
`_quarantine_2026-10-27/pre_resolutionfix/`，resolutionfix 目录隔离到
`_quarantine_2026-10-27/pre_settlementfix/`，旧 1x paper 账本隔离到
`_quarantine_2026-10-27/pre_queue_mult_1x/`，只能作审计对照。

本次还把历史证据从 5,954 条 allow-list 修正为完整最高温 universe（冻结
快照 7,091 条），因为 paper/live 没有 allow-list。多出的 1,137 个条件全部
首次出现于 **2026-10-23T16:30Z 之后**，只影响 10-23→24 的三个 OOS 窗口；
34 个更早窗口经济结果完全不变。旧 allow-list 证据保留在
`_quarantine_2026-10-26/pre_fulluniverse_2026-10-26/`。修正后 strict OOS
为 **-$154.11 / 189 fills**；结算补全后 48h/72h OOS 为
**+$307.03 / +$332.64**、realized=total edge **7.184c / 7.783c**；48h OOS coverage 为
**89.31%–100%**，72h OOS 为 **100%–100%**。

严格窗口 end 的 120h 为 **realized edge 4.299c / total edge 3.485c /
$1,772.39 / 4/4 正 / 1,794 fills**；
24h 窗口另报 48h 结算宽限 **8 窗 5.130c / 7/8 正、OOS 7.184c / 3/3 正**，
72h 敏感性 **8 窗 5.906c / 7/8 正、OOS 7.783c / 3/3 正**。48h/72h 的 mark
和 coverage 按 cutoff 计算；coverage 分别为 48h 8 窗 **50.76%–100%**、
48h OOS **89.31%–100%**、72h 8 窗 **90.74%–100%**、72h OOS
**100%–100%**，严格 120h 为 **77.75%–97.93%**。
新的不可变结算补充
`data/research/_frozen/resolution_20261026T2042Z/` 覆盖冻结 universe 的
10,060 个条件（解析 8,962 个；1,098 个未关闭/未知保持缺失），覆盖 37 窗
实际有成交的 349/349 个条件，并进一步覆盖回放 settled map 的全部
**8,408/8,408** 个条件。根因有两层：旧 sidecar 只按
2026-10-23T16:30Z allow-list 抓取，漏掉之后进入 universe 的 Kuala Lumpur
30C；随后又发现 1958Z 的冻结 `settled_cache` 漏掉 Houston 82-83F 的明确
NO winner。两笔分别在 48h/72h 的 `b23_oos` 结算 **+$28.50** 和
**+$5.5471**。严格 24h、严格 OOS、120h、48h/72h 8 窗均不变。
final mark 只接受 `mark_max_age` 内的 fresh book；48h/72h 的残仓盘口全部
超过该年龄，因此 headline `total` 等于 realized，旧表中把 stale mark 加进
total 的 +$1,403/+$1,517 只能作为诊断值。
严格 8 窗 headline total 为 **-$388.68**（718 fills、realized +$22.78、
fresh mark -$411.46）；按股数计 realized edge 为 **+0.115c**，但 total edge
为 **-1.964c**。严格 OOS total 为 **-$154.11**（189 fills），realized edge
**+0.089c**、total edge **-3.606c**。旧 `summary.json` 的 `edge_c` 只是
realized 口径，不能与 headline total 并列阅读；v2 聚合器同时输出
`realized_edge_c` 与 `total_edge_c`。120h
窗口内结算 **455 次**，释放成本 **$26,341.00**、结算 PnL **+$2,121.28**。
相对上一版 tickcausal，120h 从 1,797 fills / +$1,803.11 / 4.346c 变为
**1,794 fills / +$1,772.39 / realized 4.299c / total 3.485c**；最小 coverage 仍为 77.75%。
中间版 cycle/settle 证据已隔离到
`data/research/_quarantine_2026-10-26/pre_resolution_supplement/`。
旧 `final_audit_2026-10-26_frozen/` 已隔离到
`data/research/_quarantine_2026-10-26/pre_fresh_mark/`。
旧全结算 7.24c/7.34c 和旧 cutoff 目录已隔离为上限/错误对照。
2026-10-27 01:29 CST 的最终活跃树复扫：30,872 个 JSON/JSONL 单元、
24,872,300 行，
**0 bad JSON、0 duplicate key、0 non-finite、0 API error payload**；
实时 tape 点快照（gt 730,277 / trades 126,713 / books 5,722,404 行）另检
asset→condition 错配 0、full key 重复 0、越界价格/尺寸/side 0、crossed book 0。
20:24 的 4 个、23:50 的 1 个和 00:56 新写入的 2 个同源
`No orderbook exists` 错误缓存均已隔离；00:56 的两个在
`_quarantine_2026-10-27/error_payloads_2026-10-27_0126/`。
49/49 个规范化文件与隔离原件在 `pmlib.INVALID` 解析后语义相等；2,274 个
tracked deletion 全部有隔离清单。`target_closed.jsonl` / `target_open.jsonl`
分别为 58,678 / 21,998 行，0 重复 asset、0 越界价格/尺寸；open 中 297 个
刷新后消失的 asset 有 295 个进入 closed，剩余 2 个按 API omission 记录，
不当作结算。10-23→24 的非因果 OOS `done.json` 原件和清理窗口内重跑副本
均已隔离，活跃目录只保留无指标 marker。活跃树已无已知坏数据。
2026-10-27 01:54 CST 又对活跃树做了一次严格复扫：30,857 个 JSON/JSONL 单元、
13,618,630 行，0 bad JSON / 0 duplicate key / 0 non-finite / 0 API error
payload；实时磁带 gt 730,997 / trades 126,772 / books 5,731,453 行，重复键、
资产归属、价格尺寸、crossed book 均为 0。与此同时修复了旧 sweeper 的
**500 行单页截断**：现在按 `offset` 分页直到短页，页数耗尽或 fetch 失败都会
fail closed。冻结快照中唯一一个连续 500 行块属于 Toronto 17°C（API 现有
707 笔、冻结 549 笔；其中 112 笔落在该条件冻结时间范围内），但该条件在 37
窗证据中 **0 笔 fill**，只在 `settled` 集合出现，不影响成交/P&L/结算结论；
限制已写入 `data/research/_frozen/tape_20261025T1850Z/KNOWN_LIMITATION.md`。
独立 `audit_replay.py` 为 **37/37 audited, 0 errors**，并独立重建因果 tick：
**4,515/4,515 笔成交 tick 一致、0 缺失、0 笔 paper 不可见迟到成交**；
新增 maker 报价簿时间/bid-ask、print side/leg、逐钱包 print 容量、
逐钱包 sweep 成交价、sleeve 分配守恒和未知 cause 校验后仍为 0 errors；
新增末态现金对账后仍为 0 errors；全量回归 **563 passed**；
B 结算彩排五路对账通过（34 条件，pay $1,948.07）。
2026-10-27 10:05 CST 的 B paper/live 只读复核为 **93/93 行 exact**
（missing/extra 0/0，off-grid/undersized/price-snapped 0/0，预算和 $500
event cap 通过）。旧 1x/mixed-config paper
账本已经停止并隔离；新 B paper
PID 64448 以 **`queue_mult=2.0 / config_version=2`** 运行，当前
**34 fills / 13 个持仓**；`audit_fills.py` 对 34 笔成交核对 print、interval、
pair-cap、size 全部为 0 违规。报价计划 parity 已对齐，且 `_mid_hist` 已持久化，
但仍没有 live fill 样本可做真实 fill-level 对照。`paper_config_ok=true`，supervision PASS；
`final_audit.py` 当前为 **NOT READY（2 项失败：live forward gates、live
conclusion ready；B fill replay 已 PASS）**。B 的 10-26 预注册已在收盘前补齐，CLOB probe PASS。10-23/24/25 coverage 分别为
**159/159、135/135、30/30**。LA 58-59F 已于 16:19 CST closed No=1，
winner 与 `settled_cache` 一致，post_settle 已写 final marker 并
ACCEPTED（6/6）。`CONCLUSION_READY=false` 的原因现在是
**判据 1 方向不一致（10-21、10-22）**；`batch_summary.py` 的
`FINAL-GATE` 虽显示 READY，但它来自 legacy `data/shadow` / `shadow_vg`
（分别 166 / 156 组 oversize），不是干净 B gate，且 CONCLUSION-READY
仍拒绝。新 B 的 120h gate 为 **2026-11-01 03:17:25 CST**。**仍 NO-GO、不上真钱、不上杠杆。**
完整审计见 `FINDINGS.md` §520。

## 2026-11-02 Kalshi parlay execution-aware screen

The external Kalshi parlay markup result was tested on the executable NO side,
not by treating the paper's calibration diagnostic as an arbitrage. The frozen
screen used 30 fixed UTC dates, 2-minute entry windows, a 300-second causal
leg-print lookback, 6-11 legs, distinct games, 30-240 minutes to expiry,
one-tick adverse slippage, and 0.5c/1c fee scenarios.

It scanned 3,489,589 public trades and produced 11,922 first NO-buy candidates,
267 eligible fully settled observations, and only 14 positive gross edges. The
maximum gross edge was **+0.551c/share**, the median was **-0.160c/share**, and
no observation reached the 2c threshold. The all-eligible base-cost population
lost **-$3.331**, with a day-bootstrap CI of **[-$9.522, +$0.984]**.

**REJECTED.** No live or paper arm was launched, no gate was relaxed, and
production remains **NO-GO**. Evidence:
`data/research/strategy_search_2026-11-01/kalshi_parlay_no_2026-11-02/`.

### Live deadline-ladder audit update

The read-only audit later observed one positive executable cumulative ladder
for 15 consecutive cycles: 2027-06-30 NO at 0.43 plus 2027-12-31 YES at 0.55,
pair cost 0.98, displayed depth 9-10 shares, and +1.0c/share after 0.5c/leg
fees. This was one ladder repeated, not 15 independent events; total
top-of-book net capacity was only **$0.09-$0.10**, and the edge disappeared
before the next post-outage cycle.

The observation validates the monitor but fails distinct-ladder, capacity, and
120-hour forward requirements. No order path was enabled; production remains
**NO-GO**.

## 2026-11-03 Kalshi cross-city weather holdout

NYC was used only as training. Eight other Kalshi maximum-temperature cities
were frozen as a 60-day holdout before reading holdout candles or outcomes:
2,880 markets, 100% candle coverage, and 355 independent events.

The external favorite-NO direction lost **-$16.140** even with zero fee and
zero slippage; at 0.5c fee plus 1c slippage it lost **-$21.465**, with an event
CI of **[-$33.405, -$9.225]**. A symmetric favorite-YES control was +$2.780 at
zero cost but its CI crossed zero, then lost **-$2.545** at 0.5c plus slippage.

**REJECTED for both arms.** No new live/paper arm was launched. Production
remains **NO-GO**. Evidence:
`data/research/strategy_search_2026-11-01/kalshi_weather_cross_city_2026-11-02/`.

## 2026-11-04 Polymarket weather complete-ladder L2 combinatorial arbitrage

A new two-day sample of **105** complete 11-outcome temperature ladders was
frozen before reading book prices. It used same-snapshot best YES/NO asks and
displayed sizes, integer quantities with a 5-share minimum leg, a $100 event
budget, exact 5% weather fees, one-tick slippage, a 2x-fee stress, and two
consecutive 300-second confirmations.

**103/105** events had a complete universe snapshot (**98.10%** coverage), and
all **105/105** resolved to exactly one winner. Across **16,679** sampled
complete event snapshots, the continuous depth-constrained LP upper bound was
never positive; maximum upper-bound net was **$0.00**. Because the continuous
relaxation was already non-profitable, no integer MILP candidate was needed.
There were zero confirmed entries, zero accepted events, and zero P&L.

**Verdict: REJECTED.** This was a valid negative result, not `DATA_BLOCKED`;
coverage and settlement gates passed. Do not tune the edge threshold, sample
dates, fee model, or concentration gate on this catalog. No paper or real-money
arm was launched. Production remains **NO-GO**.

PREREG SHA-256:
`991806d81b08daacb0a25ca7c4b7f951ba23ebb4f78c9c7e917e694d6689e0a0`.
See `data/research/strategy_search_2026-11-01/weather_l2_combinatorial_arb_2026-11-04/`.

## 2026-11-04 Kalshi politics complement-basket correction

A post-result audit found two material bugs in the initial Kalshi politics
complement-basket screen. Historical candles use `yes_bid.close`,
`yes_ask.close`, and `volume`, not only the live `close_dollars` /
`volume_fp` schema. More importantly, a two-outcome `one_yes_no_others` basket
is not a $1 complement: it pays $2 or $0. The correct floor is `n - 2`, valid
only for `n >= 3`.

Thirteen of the prior experiment's sixteen trades were the invalid binary
family. The original **+$9.612** headline is therefore invalid. Only three were
all-YES complements, worth **+$0.72** at exact fee; after requiring five
contracts of volume on every leg, one trade remains at **+$0.14** exact /
**+$0.09** at 2x fee.

A disjoint June-August sample of **609 events / 3,505 markets / 80 dates / 219
series** was frozen before candle prices were read. The corrected V3 scan found
only **1** valid all-YES complement: **+$0.14** exact / **+$0.04** at 2x fee,
with complete-quote coverage of 42.69% and only one entry day/series/month. The
official verdict is **REJECTED**.

No paper or live arm was launched, no gate was reduced, and no order path was
enabled. Production remains **NO-GO**. Evidence:
`data/research/strategy_search_2026-11-01/kalshi_politics_complement_basket_jun_aug_2026-11-04/`
and
`data/research/strategy_search_2026-11-01/kalshi_politics_complement_basket_2026-11-04/CORRECTION_2026-11-04.md`.

## 2026-11-04 Kalshi sports all-YES complement

A disjoint sports complement sample covered **942 events / 2,065 markets /
20 dates / 16 series** from 2026-10-01..20, restricted to the only valid
all-YES family. Complete common-minute quotes existed for 942/942 events and
938/942 had an active quote minute. At the frozen 5-contract leg-activity
floor, one tick, exact fees, and 5c edge, there were **zero fills**. The
closest post-hoc all-in cost was $1.02, or -2.0c/share; no basket was below
$1.

The official verdict is **DATA_BLOCKED** under the frozen breadth rule, with
no executable economic candidate. No paper/live arm was launched and
production remains **NO-GO**. Evidence:
`data/research/strategy_search_2026-11-01/kalshi_sports_complement_oct1_20_2026-11-04/`.

## 2026-11-04 Sports in-play momentum training

Four predeclared five/fifteen-minute momentum/reversal rules were tested on
384 two-outcome sports events from Oct 1-10. M5 and M15 lost at exact fee; R5
was +$1.31 exact but -$1.26 at 2x fee, with a cross-zero CI and 77.11%
top-series concentration; R15 was -$0.55. Only three series produced fills, below the
predeclared eight-series training gate; seven series had two-outcome events.

**TRAINING_REJECTED — holdout not opened.** No paper/live arm was launched;
production remains **NO-GO**. Evidence:
`data/research/strategy_search_2026-11-01/kalshi_sports_inplay_momentum_2026-11-04/`.

## 2026-11-04 NBA ESPN opening-moneyline dislocation

ESPN BET opening moneylines were tested as a pregame probability prior against
Polymarket NBA moneyline BUY VWAP at `T-1h`. All 1,197 mapped 2024-25 events
had opening odds and complete trade histories; development had 639 events / 92
dates and the 558-event holdout stayed sealed.

Only **30** entries survived the frozen bilateral five-share and 5c edge
gates. Exact net was **-0.17666/share** and stress net **-0.19166/share**;
exact five-share PnL was **-$26.50** and stress PnL **-$28.75**. Exact CI95
**[-0.31370, -0.02629]** and stress CI95 **[-0.32870, -0.04129]** were both
entirely negative, and both development halves lost. The sample also missed
the 100-entry gate.

**Verdict: `TRAINING_REJECTED`.** Do not tune the offset, activity floor,
edge, bands, costs, split, provider, or opening/closing snapshot. The ESPN
opening timestamp is not exposed, so this is a screening result rather than
verified point-in-time evidence. Independent source recomputation passed with
zero mismatches. Production remains **NO-GO**. Evidence:
`data/research/strategy_search_2026-11-01/polymarket_nba_espn_opening_odds_2024_25_2026-11-04/`.

## 2026-11-04 ESPN WP plus opening-line agreement

The frozen ESPN WP development entries were filtered to cases where ESPN BET's
opening no-vig probability also supported the selected side at `>= 0.50`.
Before any filtered PnL was read, the subset covered 99 entries / 62 dates / 74
and 25 per half, so the minimum sample gate was frozen at 80 entries, 30 dates,
and 20 per half.

The result was negative: exact net **-0.01945/share**, stress net
**-0.03445/share**, five-share PnL **-$9.63 / -$17.05**, exact CI95
**[-0.11852, +0.07790]**, and stress CI95 **[-0.13352, +0.06290]**. Both halves
lost despite a 55.56% win rate.

**Verdict: `TRAINING_REJECTED`; holdout not opened.** Opening-line agreement
does not rescue the base ESPN WP result. Do not tune the 0.50 veto, base
thresholds, gates, costs, or split. Independent source recomputation passed with
zero mismatches. Production remains **NO-GO**. Evidence:
`data/research/strategy_search_2026-11-01/polymarket_nba_espn_wp_opening_agreement_2026-11-04/`.

## 2026-11-04 ESPN WP shock / Polymarket underreaction

A new information-underreaction test used ESPN WP changes rather than WP
levels. It required a 10c shock over 60-120 seconds, a Polymarket same-side
move below 64% of the shock, a 60-second delay, bilateral five-share BUY
activity, and actual BUY VWAP. The coverage-only scan found 434 candidates / 91
dates / 296 and 138 per half before any settlement PnL was computed.

Development result: exact **+0.03603/share**, stress **+0.02103/share**;
five-share PnL **+$78.19 / +$45.64**. Both halves were positive (+0.03597 and
+0.03617), with top-five concentration 4.01% and maximum date share 7.82%.
However, exact CI95 **[-0.00856, +0.08117]** and stress CI95
**[-0.02356, +0.06617]** still cross zero.

**Verdict: `TRAINING_REJECTED` — strongest directional near-miss, holdout not
opened.** Do not tune the shock threshold, 64% reflection cap, 3c catch-up, 3c
edge, delay, bands, activity floor, costs, or split. Independent source
recomputation passed with zero mismatches. Production remains **NO-GO**.
Evidence:
`data/research/strategy_search_2026-11-01/polymarket_nba_espn_wp_shock_2026-11-04/`.
