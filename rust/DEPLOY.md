# Deployment notes (public-data collector only)

Production remains **NO-GO**. These examples install a read-only research
collector; they do not provide credentials, signing, order submission, or a
private API path.

## Build

```bash
export PATH="$HOME/.rustup/toolchains/stable-aarch64-apple-darwin/bin:$PATH"
cd /opt/poly_weather
cargo build --release --manifest-path rust/collector/Cargo.toml
```

## 24-hour pilot

```bash
./rust/collector/target/release/polyweather-collector collect \
  --profile rust/profiles/weather.toml \
  --out data/rust/pilot \
  --duration 24h \
  --proxy "$PM_PROXY"
```

If the host has direct public connectivity, omit `--proxy`. The proxy is used
for both public HTTP and the public WSS path; it must not contain a credential
unless the operator deliberately supplies one through their own environment.

## systemd example

```ini
[Unit]
Description=Polyweather generic public collector (research only)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=polyweather
Group=polyweather
WorkingDirectory=/opt/poly_weather
Environment=RUST_LOG=polyweather_collector=info
ExecStart=/opt/poly_weather/rust/collector/target/release/polyweather-collector collect --profile /opt/poly_weather/rust/profiles/weather.toml --out /opt/poly_weather/data/rust/pilot
Restart=always
RestartSec=10
TimeoutStopSec=15

[Install]
WantedBy=multi-user.target
```

Do not add legacy Python collector, watchdog, wallet, or live-order services to
this unit. Use a separate reviewed change for any additional source.

## Post-run evidence

```bash
./rust/collector/target/release/polyweather-collector coverage \
  --events data/rust/pilot/weather/<session>/events.jsonl.gz \
  --profile rust/profiles/weather.toml \
  --expected-trades <independent-public-trade-count> \
  --lifecycle-expected <observed-close-denominator>
```

The raw session journal stays under `data/rust/` and must not be committed.
Store only compact readiness/coverage reports under `data/research/`.
