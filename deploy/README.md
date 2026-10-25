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
B profile 自己的官方 120h 和 30 天 gate 都通过，且 `CONCLUSION_READY` 为 true。
当前 gate 未通过前，服务必须保持锁定。

旧的 `scripts/live.py --live --confirm-live` 单 sleeve 策略循环已在代码中拒绝；
不能用它绕过当前 B profile 的 gate。`--probe-order` 是独立的小额协议验证，
只应在正式上线步骤明确允许后单独执行。

该 unit 固定使用当前纸面候选 B：组合 q+low sleeve、`$7,500` 总现金敞口
上限、`$500` 城市-日期上限。策略参数集中在
`scripts/combined_live_preview.py` 的 `B` profile；启动时还会核对官方首报价
时间及两份 PASS marker。不要把 unit 改回旧单 sleeve `live.py`。
上线前核对配置与 gate:

```bash
.venv/bin/python3 scripts/live_combined.py --show-config --profile b
.venv/bin/python3 scripts/live_combined.py --profile b --check-live-gates
```

## 5. 上线前检查

```bash
.venv/bin/python3 scripts/verdict_preflight.py
.venv/bin/python3 scripts/live.py --preflight
.venv/bin/python3 scripts/live_combined.py --profile b --check-live-gates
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
