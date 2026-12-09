# Deployment — historical lean V4 Python research collector

> **Status: historical / research reference.** The generic public Rust
> collector in `rust/collector` is the current deployment; see
> `rust/DEPLOY.md`. The Python collector and the launchd plist in this
> directory are retained for provenance and differential comparison. Neither
> is installed or running on the current host.
>
> This collector must never submit orders, read credentials, or enable a
> legacy watchdog/live service.

## Host

- Linux x86_64/arm64 or the current macOS development host.
- A non-root `polyweather` account, NTP, and at least 20 GiB free disk.
- Network access to Gamma, Data API, and the public CLOB market channel.

## Python environment

```bash
cd /opt/poly_weather
sudo -u polyweather python3 -m venv .venv
sudo -u polyweather .venv/bin/pip install --upgrade pip
sudo -u polyweather .venv/bin/pip install -r requirements.txt
```

The historical macOS launchd job file has been removed during cleanup; it is
not installed or loaded. The legacy `data/lake` runtime state and transient
L2 startup streams were also removed. The historical Linux systemd unit ran
the same entrypoint:

```ini
[Unit]
Description=Poly Weather lean research collector
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=polyweather
Group=polyweather
WorkingDirectory=/opt/poly_weather
Environment=PYTHONUNBUFFERED=1
ExecStart=/opt/poly_weather/.venv/bin/python3 scripts/research_collector.py run
Restart=always
RestartSec=10
TimeoutStopSec=10

[Install]
WantedBy=multi-user.target
```

`research_collector.py run` supervised exactly:

- `recorder.py --no-extra` — REST touch books and real-time public prints;
- `sweeper.py --reuse-universe` — authoritative condition-filtered print history;
- `clob_l2_recorder.py` — public L2 book/delta stream.

It intentionally runs no weather-probability job and no wallet sync by default.
To add those research-only lanes, explicitly pass `--weather-enabled` or
`--wallets-enabled`; do not make them part of the V4 collector profile.

## Collection scope

The persisted universe uses the frozen V4 policy:

```text
accepting highest-temperature market
24h volume >= $500 at admission
both YES and NO tokens present
```

Once admitted, a market stays tracked through close/settlement if its 24h
volume later falls below $500. This prevents a volume dip from truncating an
already-started print/book history. The replay family is fixed to `highest`.

## Read-only preflight

```bash
sudo -u polyweather bash deploy/preflight.sh /opt/poly_weather
```

The preflight checks the venv, Python dependencies, script compilation, disk
space, collector status, and current tape freshness. It does not place orders or
modify files. A missing `/etc/poly-weather.env` is acceptable for public
research; no credentials are required.

## Logs and state

- `data/lake/STATE.json` — source health and supervised worker PIDs;
- `data/lake/MANIFEST.json` — tape paths, sizes, L2 session count;
- `data/lake/l2_status.json` — current L2 readiness and session manifest;
- `data/lake/logs/` — per-worker logs.

Production remains **NO-GO** until the frozen data/backtest and private
own-order lifecycle gates have complete evidence. The public collector does not
fabricate queue position, maker/taker role, fills, or fee receipts.
