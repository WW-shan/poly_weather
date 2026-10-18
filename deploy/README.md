# VPS deployment

目标:把采集、影子盘和实盘执行放到常开 Linux 主机;笔记本只做研究。

## 1. 主机

- Ubuntu 24.04 LTS 或同等发行版,2 vCPU / 4GB RAM / 100GB SSD。
- 选择 Polymarket 允许的地区;从候选 VPS 测 `clob.polymarket.com`、
  `gamma-api.polymarket.com`、`data-api.polymarket.com` 的延迟和稳定性。
- 创建非 root 用户 `polyweather`,代码放 `/opt/poly_weather`。
- 开启 NTP、防火墙(只放 SSH)、SSH key 登录,禁用密码登录。

## 2. 配置

```bash
sudo install -d -o polyweather -g polyweather /opt/poly_weather /var/log/poly-weather
sudo install -d -m 700 /etc/poly-weather
sudo install -m 600 /dev/null /etc/poly-weather.env
```

`/etc/poly-weather.env` 至少包含:

```bash
PM_PROXY=socks5h://127.0.0.1:10808
# 实盘才需要;研究/影子盘不要填
# PRIVATE_KEY=0x...
# POLY_FUNDER=0x...
```

如果 VPS 直连 Polymarket 正常,可以去掉 `PM_PROXY`;先用 `live.py --check` 验证。

## 3. systemd

```bash
sudo cp deploy/systemd/poly-weather-watchdog.service /etc/systemd/system/
sudo cp deploy/systemd/poly-weather-live.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now poly-weather-watchdog.service
```

`poly-weather-live.service` 默认不会启动:它要求
`/etc/poly-weather/ALLOW_LIVE` 存在。**只有在 CONCLUSION 已 FINAL、4h 小资金
实盘步骤全部通过后**,才创建该文件并 `systemctl enable --now`。

## 4. 上线前检查

```bash
python3 scripts/verdict_preflight.py
python3 scripts/live.py --preflight
python3 scripts/status.py
```

同时确认:磁盘 >20GB、NTP 正常、`books.jsonl` 在 5 分钟内更新、
`logs_watchdog.txt` 无反复重启、外部告警能收到。
