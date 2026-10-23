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
`/etc/poly-weather/ALLOW_LIVE` 存在。**只有在 CONCLUSION 已 FINAL、4h 小资金
实盘步骤全部通过后**,才创建该文件并 `systemctl enable --now`。

该 unit 的 `ExecStart` 已改为 **2026-10-23 的 NO-carry 候选 h8l3j100_8095**：
`--highest-only --max-exposure 7500 --size 100 --min-yes-mid 1.0
--min-leg-price 0.80 --max-leg-price 0.95 --stable-3h 0.03
--max-no-spread 0.02 --fav-size 100 --premium-size 50 --improve 0 --ladder 3`。
**不要删掉这些参数**——删掉后 `live.py` 会回落到默认的"全温度 / $2k / size 20"
亏损档。该 profile 仍是**临时候选**，120h/30 天前向未过前不得解锁；只有
`python3 scripts/readiness.py` 输出 GO 后，才创建 ALLOW_LIVE。上线前先离线核对:

```bash
.venv/bin/python3 scripts/live.py --show-config --highest-only --max-exposure 7500 \
  --size 100 --min-yes-mid 1.0 --min-leg-price 0.80 --max-leg-price 0.95 \
  --max-yes-mid 0.70 --stable-3h 0.03 --max-no-spread 0.02 --fav-size 100 \
  --fav-size-min 0.80 --premium-size 50 --premium-size-min 0.90 --improve 0 \
  --ladder 3 --book-keep 300
# 期望: highest_only=True、size=100、min_leg_price=0.8、stable_3h=0.03
```

## 5. 上线前检查

```bash
.venv/bin/python3 scripts/verdict_preflight.py
.venv/bin/python3 scripts/live.py --preflight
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
