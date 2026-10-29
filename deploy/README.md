# VPS deployment

目标:把采集、影子盘和实盘执行放到常开 Linux 主机;笔记本只做研究。

## 1. 主机

- Ubuntu 24.04 LTS 或同等发行版,2 vCPU / 4GB RAM / 100GB SSD。
- 选择 Polymarket 允许的地区;从候选 VPS 测 `clob.polymarket.com`、
  `gamma-api.polymarket.com`、`data-api.polymarket.com` 的延迟和稳定性。
- 创建非 root 用户 `polyweather`,代码放 `/opt/poly_weather`。
- 开启 NTP、防火墙(只放 SSH)、SSH key 登录,禁用密码登录。

安装系统依赖:

```bash
sudo apt update
sudo apt install -y python3.11 python3.11-venv python3-pip git rsync
id polyweather >/dev/null 2>&1 || sudo useradd --create-home --shell /bin/bash polyweather
sudo install -d -o polyweather -g polyweather /opt/poly_weather /var/log/poly-weather
```

## 2. 代码与 Python 环境

把仓库放到 `/opt/poly_weather`,然后创建独立 venv:

```bash
sudo -u polyweather git clone <你的仓库地址> /opt/poly_weather
# 或者从本机同步:
# sudo rsync -a --delete ./ /opt/poly_weather/
sudo chown -R polyweather:polyweather /opt/poly_weather

cd /opt/poly_weather
sudo -u polyweather python3 -m venv .venv
sudo -u polyweather .venv/bin/pip install --upgrade pip
sudo -u polyweather .venv/bin/pip install -r requirements.txt
sudo -u polyweather .venv/bin/python3 scripts/live.py --check
```

实盘依赖 **`polymarket-client==0.14.0`**。0.13 没有订单心跳接口，其他版本
也未经当前实盘契约验证；预检会直接拒绝，不要绕过精确版本约束。

systemd 单元固定使用 `/opt/poly_weather/.venv/bin/python3`;不要依赖系统
Python 的 site-packages。

## 3. 配置

```bash
sudo install -d -m 700 /etc/poly-weather
sudo install -o polyweather -g polyweather -m 600 /dev/null /etc/poly-weather.env
```

`/etc/poly-weather.env` 至少包含:

```bash
PM_PROXY=socks5h://127.0.0.1:10808
# VPS 直连时使用空值,不要直接删除这一行:
# PM_PROXY=
# 实盘才需要;研究/影子盘不要填
# PRIVATE_KEY=0x...
# POLY_FUNDER=0x...
```

如果 VPS 直连 Polymarket 正常,把 `PM_PROXY` 设为**空值**(`PM_PROXY=`);
直接删除变量时代码仍会默认走本机 `127.0.0.1:10808` SOCKS5。先用
`.venv/bin/python3 scripts/live.py --check` 验证。

## 4. systemd

```bash
sudo cp deploy/systemd/poly-weather-watchdog.service /etc/systemd/system/
sudo cp deploy/systemd/poly-weather-live.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now poly-weather-watchdog.service
sudo systemctl status poly-weather-watchdog.service --no-pager
```

`poly-weather-live.service` 默认不会启动:它要求
`/etc/poly-weather/ALLOW_LIVE` 存在。即使创建该文件，`live_combined.py` 仍要求
`cap1000_atcap3c` 自己的官方 120h gate 通过、paper 配置/心跳对齐、启动账本
对账无错误，且 `CONCLUSION_READY` 的 `symmetric_ready=true`。
当前 gate 未通过前，服务必须保持锁定。

live loop 会启动第二个只负责订单心跳的 SDK client，每 4 秒发送一次。进程
正常退出时先撤销并验证 managed orders，再停心跳；SIGTERM/SIGINT 会触发同一
退出路径。进程被 SIGKILL 或主机掉线时，由交易所侧 10 秒超时 cancel-all 兜底。
单次 `--live`（不带 `--loop`）也会启动同一心跳，并在返回前执行撤单/验证，
不会把挂单留在市场上。
心跳是 API-key 级的，因此这个钱包/API key 必须只给本策略使用。unit 的
`RestartSec=20` 是刻意大于 10 秒撤单窗口，避免旧订单尚未清理时重启抢跑。

live loop 还会启动第三个只读 user-event websocket client，用来在成交/撮合
事件出现时立刻唤醒保护撤单；账户 trade 列表仍是最终事实源，websocket 断开
会自动降级到 30 秒轮询。可用 `--no-fill-ws` 显式关闭该加速路径。

旧的 `scripts/live.py --live --confirm-live` 单 sleeve 策略循环已在代码中拒绝；
不能用它绕过当前 1K profile 的 gate。`--probe-order` 是独立的小额协议验证，
只应在正式上线步骤明确允许后单独执行。

该 unit 固定使用 `$1K` 现金测试 profile：q 25/10/5、low 20、`$1,000`
总敞口、`$67` 城市-日期上限、最多 75 个报价条件。策略参数集中在
`scripts/combined_live_preview.py` 的 `CAP1000_ATCAP3C`；启动时还会核对
官方首报价时间、120h PASS marker、paper 配置和 append-only 账本对账。
不要把 unit 改回旧单 sleeve `live.py`，也不要上杠杆。
上线前核对配置与 gate:

```bash
.venv/bin/python3 scripts/live_combined.py --show-config --profile cap1000_atcap3c
.venv/bin/python3 scripts/live_combined.py --profile cap1000_atcap3c --check-live-gates
.venv/bin/python3 scripts/live_combined.py --profile cap1000_atcap3c --preflight
.venv/bin/python3 scripts/live_combined.py --profile cap1000_atcap3c --audit-live
```

`--preflight` 对 `cap1000_atcap3c` 要求钱包至少有 **$1,000 pUSD**，低于该
金额会返回非零；它还会同时读取 CLOB collateral 和链上 pUSD `balanceOf`，
CLOB 余额高于链上余额会判失败。preflight 只读，不会下单。结算会同时 redeem 赢腿和
`REDEEMABLE_LOST` 输腿，失败会在下一轮重试，避免输腿永久残留。

运行账本默认在 `data/live_combined_state_ledger.jsonl`，状态在
`data/live_combined_state.json`。重启时先恢复未处理成交、确认保护撤单、记录
钱包 position snapshot，再做账本对账；对账错误会拒绝启动。启动还会拒绝
managed scope 之外的 OPEN 仓位/挂单；未确认的 merge/redeem 会先尝试从钱包
activity 恢复确认，仍不确认则禁止新报价。
任何启动阶段失败（scope、成交恢复、结算读取、状态保存或审计）都会先撤销
本 desk 的 managed 挂单再退出，避免进程未进入 loop 时留下无人保护的订单。

紧急退出先演练，再显式实盘执行：

```bash
.venv/bin/python3 scripts/live_combined.py --profile cap1000_atcap3c --flatten
POLY_ALLOW_LIVE=1 .venv/bin/python3 scripts/live_combined.py \
  --profile cap1000_atcap3c --live --confirm-live --flatten
```

`--flatten` 只处理已持久化的 managed/weather token；`--flatten-all` 才会处理
钱包内全部 OPEN position。执行顺序固定为：确认撤掉该 condition 的 resting
order -> 用 best bid-slippage 作为 min_price 的 SELL -> 回读钱包剩余仓位。
完整命令和账本字段见 `docs/LIVE_PIPELINE.md`。

**pUSD 资金路径**：下单抵押物是 pUSD；当前官方协议文档说明 merge/redeem 也返还
pUSD（CTF 适配器内部处理 USDC.e 包装），因此回收资金可直接用于后续 BUY。实盘
循环仍会每轮读取 pUSD 余额并把新 BUY intent 限制在余额内；余额不足或读取失败时
停止新报价并写 `collateral_guard`。余额读取失败时不会因空目标而撤掉已有挂单；
确认余额为零时才按目标归零撤单。看到 `cash_guard_ok=false` 时先检查余额、未确认
的 merge/redeem 和链上最终性，不要按旧的“必须手动 ramp”假设操作。

## 5. 上线前检查

```bash
.venv/bin/python3 scripts/verdict_preflight.py
.venv/bin/python3 scripts/live.py --preflight
.venv/bin/python3 scripts/live_combined.py --profile cap1000_atcap3c --check-live-gates
.venv/bin/python3 scripts/status.py
```

同时确认:磁盘 >20GB、NTP 正常、`books.jsonl` 在 5 分钟内更新、
`logs_watchdog.txt` 无反复重启、外部告警能收到。

日志轮转:watchdog 每轮 tick 会检查 `logs_*.txt`,超过 64MB 自动
copytruncate 到 `.1`/`.2`(保留 2 份;守护进程以 append 模式持 fd,rename-only
轮转会让新文件一直为空,所以必须 copytruncate)。若用 journald 托管,也可改用
systemd 的 `LogRateLimit`/`journalctl --vacuum-size`。

可先运行只读的一键检查(以 polyweather 用户读取 0600 env):

```bash
sudo -u polyweather bash deploy/preflight.sh /opt/poly_weather
```

它检查 venv/依赖/脚本编译、env 权限、磁盘、CLOB 连通和实盘账户；
不会下单或改配置。脚本会拒绝以 root 运行,避免生成 root-owned 缓存文件。

排障入口:

```bash
sudo journalctl -u poly-weather-watchdog.service -f
sudo journalctl -u poly-weather-live.service -f
tail -f logs_watchdog.txt logs_post_settle.txt
```
