# Continuous Target Behavior Replication Mission

- **Mission ID:** `target_behavior_replication_20261108T1224Z`
- **Goal ID:** `01a1e409-85b4-7f61-a8e8-b74b6c9414b2`
- **Previous Goal ID:** `01a1b144-4431-7342-90b0-6e3ec4609eb9`
- **Started UTC:** `2026-11-08T12:24:16Z`
- **Target:** `0x496f76BD5cf4c2819C710aE90Ed1C84B2dc6FA5D`
- **Mode:** `target-behavior-research` continuous
- **Status:** RUNNING

## Requirement (verbatim)

新建并立即启动一个新的连续研究目标，不要简单续跑当前暂停目标：在 /Users/ww/Project/poly_weather 中，按 $target-behavior-research 的 continuous 模式，围绕目标地址 0x496f76BD5cf4c2819C710aE90Ed1C84B2dc6FA5D 的真实可观察行为进行复刻，并一路推进到经过验证、具备实盘运行条件的状态。先完整读取最新 RESEARCH_STATUS、README、REPLICATION_PROTOCOL_DRAFT、PRIOR_EXPERIMENTS_AUDIT、continuous 状态、相关代码和测试、真实进程与资源状态，区分有效、过时和已失效证据；不要重跑已判死的 27-arm、target-v4、merge-only/conversion-only、静态/动态 maker 等重叠样本路线。优先解决 exact k 选择、首腿 side/size/timing、maker 挂撤单与队列、residual/tail selection、merge/conversion inventory path、回测与实盘执行一致性。每轮冻结数据、评测器和执行语义，做最小可判别实验，记录 MISSION/STATE/LEDGER/HYPOTHESES/TRIALS/FINDINGS/NEXT_ACTION；逐层审核代码、数据时间点、真实手续费、滑点、队列、库存、结算和执行语义，所有失败、partial、invalid 和异常进程结果都保留，不按 PnL 臆造策略，不增加没有证据支持的收紧门禁。需要时搜索文献、API 或新数据源并归档来源；无法观察的字段明确标记 DATA_BLOCKED，不得用代理冒充。先收口 Stage T、Stage AI 等最新实验状态，再继续最高信息量的实验；允许恢复当前协议真正需要的数据采集、前向观察、paper 和 dry-run，不恢复没有依据的旧进程，运行前做内存和磁盘预算及峰值监控，避免再次 OOM。行为复刻通过后，继续完善现有 live_combined 和实盘 pipeline，实际验证下单、撤单、成交、库存、merge/redeem、对账、风控、监控、重连和故障恢复，不要把“不能实盘”设为研究限制；真实资金、账户权限或凭据尚未配置时，先完成所有可离线验证和小额实盘前准备，缺少这些资源时只暂停需要它们的步骤，不停止其他研究。持续自动循环，不要问“是否继续”；只有成功、我明确停止、连续三轮同一不可解阻塞，或确实需要我提供外部资源时才停并写 HANDOFF。成功标准：目标行为有可审计的复刻证据，策略在未参与调参的独立前向样本上按真实手续费、滑点、队列、库存和结算规则通过项目已有证据门槛，且实盘链路端到端验证通过；否则不得声称复刻成功或可实盘。清理仅限可再生的缓存和日志，保留 data/tape、研究审计证据和当前未提交工作，禁止广泛回滚或 git clean。

## Effect

A target-observable action policy is reproduced with auditable behavioral evidence; an untouched, non-overlapping forward sample passes the project-owned behavioral, execution, fee, slippage, queue, inventory, settlement and concentration gates; and the live pipeline is verified end to end for placement, cancellation, fills, inventory, merge/redeem, reconciliation, risk, monitoring, reconnect and recovery. Until all of these are true, claims of replication success or live readiness are prohibited.

## Evidence

- Behaviour denominator and independent audits under `data/research/target_behavior_replication_2026-11-04/`.
- New, UTC-stamped run artifacts with frozen protocol, data, code hashes, raw attempts, rejects and failures.
- Independent evaluator recomputation and untouched forward confirmation.
- Dry-run/paper/live-link parity tests and explicit real-account verification where external resources are available.

## Scope

- Target wallet, public activity/receipts, public CLOB books, local tape, official settlements, research scripts/tests.
- Read-only market data, historical replay, paper execution, dry-run execution, collector/watchdog recovery when protocol-justified.
- Existing `live_combined` and live pipeline engineering/verification.

## Allowed actions

- Read repository/process/resource state; run tests and local analysis.
- Fetch permitted public activity, market, book, chain and settlement data; archive sources.
- Run bounded collectors, forward observers, paper and dry-run probes after freezing protocol and checking resource budgets.
- Implement and test offline pipeline parity, recovery and reconciliation.
- Small real-money validation only when credentials/funds and explicit operational prerequisites are actually available.

## Prohibited actions

- Re-running the invalidated 27-arm, target-v4, merge-only/conversion-only, static/dynamic maker, or overlapping samples listed in the status/audit.
- Inventing a causal side, `k`, conversion-bit, queue or hidden lifecycle variable from a fill outcome or proxy.
- Adding outcome-driven filters or tightening gates after inspecting partial results.
- Mutating frozen evidence, using holdout for tuning, deleting `data/tape`, audit evidence or unrelated dirty work.
- Broad rollback, `git clean`, destructive cleanup, or restarting unjustified old processes.

## Primary decision metric

The exact metric is inherited from each frozen protocol. For settlement closeout it is verified condition coverage; for forward strategy evaluation it is the project-owned event-level economics/evidence gate. No secondary metric can override the primary gate.

## Baselines

- Constant `k=5`; majority/observed-price side; no-conversion; no-filter controls.
- Stage T frozen forward and Stage AI visible-subset frozen artifacts without parameter changes.
- Existing live-parity paper execution and independent audit paths.

## Trial budget

- One highest-information experiment per cycle.
- At most one new variant per cycle unless a predeclared interaction is required.
- Every smoke, aborted, partial, invalid and failed attempt is logged.

## Resource budget

- Worktree disk: at least 300 GiB remained at mission start; tape is read-only.
- Host RAM: 16 GiB; avoid concurrent memory-heavy replays and monitor RSS.
- Collector/paper probes must be bounded and no more than one writer per artifact.
- No token budget was supplied.

## Confirmation rule

No sample used for feature/parameter selection may be relabelled as confirmation. Holdout is one-use. Any protocol change creates a new trial and confirmation boundary.

## Stop rules

Stop only on full success, explicit user stop, three consecutive goal turns blocked by the same external condition, or a required external credential/funding action. Partial results remain classified and do not stop unrelated offline work.
