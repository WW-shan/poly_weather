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
On this workstation the local mixed proxy is reachable as
`socks5://127.0.0.1:10808`; do not pass an empty `--proxy ""` value, because
the WebSocket path expects either a valid URL or no flag.

For a detached local run that survives the launching shell:

```bash
mkdir -p data/rust/pilot
tmux new-session -d -s polyweather-pilot-24h \
  "caffeinate -i ./rust/collector/target/release/polyweather-collector collect \
   --profile rust/profiles/weather.toml --out data/rust/pilot --duration 24h \
   --proxy socks5://127.0.0.1:10808 > data/rust/pilot/collector.log 2>&1"
tmux ls
find data/rust/pilot -name status.json -exec cat {} \;
```

The collector writes one session directory under `data/rust/pilot/weather/`;
the latest `status.json` is the live heartbeat, not a completed pilot report.

## 7-day full-MM window

Start only after the 24-hour pilot has been scanned with the latest release
binary and its measured storage projection fits the volume with the reserve.
The v2-v5 runs were stopped as historical `DATA_INCOMPLETE` (ADR-066,
ADR-068). The active seven-day process is v17: session
`fd40d4262b7f4400bec577a7f28f11af`, output `data/rust/full-v17`, tmux
`polyweather-full-7d-v17`, binary
`data/rust/bin/ed0864e9-2b3a885b/polyweather-collector`. It is diagnostic
`DATA_BLOCKED`: the binary predates ADR-075/076/077, live shard IDs exceed the
measured 240-connection budget, and 6,372 registered tokens exceed the
`240 * 25 = 6,000` measured capacity. Do not start a second collector while it
is live, and do not promote it to an MM window. The user will rebuild and
restart from post-ADR-075/076/077 source. Use a fresh output root and a distinct
tmux name for any later run:

```bash
FULL_OUT=data/rust/full-next
RUN_NAME=polyweather-full-next
mkdir -p "$FULL_OUT"
tmux new-session -d -s "$RUN_NAME" \
  "caffeinate -i ./rust/collector/target/release/polyweather-collector collect \
   --profile rust/profiles/weather.toml --out '$FULL_OUT' --duration 7d \
   --min-free-gib 40 --proxy socks5://127.0.0.1:10808 \
   > '$FULL_OUT/collector.log' 2>&1; echo EXIT=\$? >> '$FULL_OUT/collector.log'"
```

The fixed release uses O(1) finalization (record count and logical bytes are
tracked by the writer) and stops with `stop_reason=disk_reserve` instead of
exhausting the filesystem. Do not reuse the 24-hour pilot binary for this
window. Build from a clean worktree: `build.rs` writes `git_sha=unknown` for a
dirty tracked tree, which weakens launch provenance.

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
# First scan without denominators: this only supplies the session window.
./rust/collector/target/release/polyweather-collector coverage \
  --events data/rust/pilot/weather/<session>/events.jsonl.gz \
  --profile rust/profiles/weather.toml \
  --allow-unverified-journal \
  > data/rust/pilot-snapshots/window-scope.json

# Re-sweep public Data API trades and Gamma post-run evidence independently
# of the journal's own TradeSweep/trade rows.
./rust/collector/target/release/polyweather-collector denominator-sweep \
  --events data/rust/pilot/weather/<session>/events.jsonl.gz \
  --coverage data/rust/pilot-snapshots/window-scope.json \
  --postrun data/rust/pilot/weather/<session>/postrun-resolutions.json \
  --out-export data/rust/pilot-snapshots/denominator-trade-export.json \
  --out-attested data/research/rust_collector/attested-denominators.json \
  --proxy socks5h://127.0.0.1:10808

./rust/collector/target/release/polyweather-collector coverage \
  --events data/rust/pilot/weather/<session>/events.jsonl.gz \
  --profile rust/profiles/weather.toml \
  --denominators data/research/rust_collector/attested-denominators.json \
  --resolutions data/rust/pilot/weather/<session>/postrun-resolutions.json \
  > data/rust/pilot-snapshots/final-coverage-24h.json
printf '%s\n' '<session>' > data/rust/pilot-snapshots/pilot-session.txt

# v6 seven-day run (substitute the launched session path).
./rust/collector/target/release/polyweather-collector resolution-sweep \
  --events data/rust/full-v17/weather/<session>/events.jsonl.gz \
  --out data/rust/full-v17/weather/<session>/postrun-resolutions.json \
  --proxy socks5://127.0.0.1:10808

./rust/collector/target/release/polyweather-collector coverage \
  --events data/rust/full-v17/weather/<session>/events.jsonl.gz \
  --profile rust/profiles/weather.toml \
  --resolutions data/rust/full-v17/weather/<session>/postrun-resolutions.json
```

`--denominators` is mandatory whenever either expected count is supplied.
Generate the file with `denominator-sweep`; do not hand-author or edit its
counts. The source hash binds the source text, both artifact digests, observed
time, both counts, session, and journal window:

```json
{
  "schema": "polyweather.attested_denominators.v1",
  "source": "independent public Data API condition re-sweep (...) + Gamma postrun evidence; trade_export_sha256=...; postrun_sha256=...; expected_public_trades=54562; lifecycle_closes=1216; session=<session>; window=<start>..<end>",
  "source_sha256": "<canonical binding of all fields above>",
  "observed_at_ms": 1796370512824,
  "expected_public_trades": 54562,
  "lifecycle_closes": 1216,
  "trade_export_sha256": "<sha256 of the independent trade export>",
  "postrun_evidence_sha256": "<sha256 of the post-run resolutions>",
  "session_id": "<journal session>",
  "window": {"started_at_ms": 0, "ended_at_ms": 0}
}
```

Without an attested file both ratios are derived from the journal itself and
readiness reports `DATA_INCOMPLETE` or `DATA_BLOCKED`.

```bash
./rust/collector/target/release/polyweather-collector simulate-portfolio \
  --events data/rust/full-v17/weather/<session>/events.jsonl.gz \
  --profile rust/profiles/weather.toml \
  --order '<yes-token>:sell:<price>:<size>:<cancel-at-ms>:_:_:_' \
  --order '<no-token>:sell:<price>:<size>:_:<replace-at-ms>:<replace-price>:<replace-size>' \
  --participation 0.5 --latency-ms 250
```

The two orders must exercise both a cancel and a replace after at least a
partial fill, and both legs must remain populated until exact settlement. The
finalizer refuses a portfolio report with `partial_fill_orders=0`,
`cancelled_orders=0`, `replaced_orders=0`, a zero latency, a missing fee
schedule, or a queue model other than `public_l2_touch_conservative_v1`.

Post-run resolution evidence is marked `postrun=true` and is never inserted
into the event-time journal or replay clock. `finalize_full_window.sh` accepts
the same evidence path as its optional sixth argument and runs the sweep when
the file does not already exist.

For a standalone post-run scan (including an in-progress pilot journal after it
has stopped), use:

```bash
POLYWEATHER_COLLECTOR_BIN=data/rust/bin/<release-id>/polyweather-collector \
PM_PROXY=socks5://127.0.0.1:10808 \
  rust/collector/scripts/coverage_with_postrun.sh \
  data/rust/pilot/weather/<session>/events.jsonl.gz \
  <session> data/rust/pilot-snapshots
```

The raw session journal stays under `data/rust/` and must not be committed.
Store only compact readiness/coverage reports under `data/research/`.

## Seven-day snapshots and final scan

The checked-in helper scripts are generic and take public token IDs as
arguments:

```bash
# v6 run: one point-in-time coverage snapshot per 24h boundary.
rust/collector/scripts/monitor_full_7d.sh \
  data/rust/full-v17/weather/<session>/events.jsonl.gz \
  <session> data/rust/full-v17-snapshots <collector-pid> <start-epoch-seconds>

# After the process has ended at/after the 7-day deadline.
POLYWEATHER_COLLECTOR_BIN=data/rust/bin/<release-id>/polyweather-collector \
PM_PORTFOLIO_LATENCY_MS=250 \
PM_PORTFOLIO_PARTICIPATION=0.5 \
rust/collector/scripts/finalize_full_window.sh \
  data/rust/full-v17/weather/<session>/events.jsonl.gz \
  <session> data/rust/full-v17-snapshots \
  '<token-a>:sell:<maker-price>:<size>:<cancel-at-ms>:_:_:_' \
  '<token-b>:sell:<maker-price>:<size>:_:<replace-at-ms>:<replace-price>:<replace-size>'
```

The portfolio simulator refuses marketable taker orders; choose maker prices
against a live snapshot. A portfolio failure is recorded in the scan instead
of aborting the whole report. `final-report.json` is written with
`FINAL_SCAN_AWAITING_REVIEW`; its readiness field comes from the Rust
evaluator. Only a reviewed report whose readiness is `MM_BACKTEST_READY` may be
used for that claim.
The finalizer binds the profile SHA-256 recorded in the collector manifest and
coverage reports and passes that exact profile to portfolio simulation. The
current source writes this field; a manifest from an older binary (including
v17) cannot be used for a new final attestation. The finalizer reads a
completed journal with its `SessionEnd` intact (`journal_verified=true`). Set `PM_ALLOW_UNVERIFIED=1` only when deliberately
finalizing an interrupted or pre-SessionEnd pilot; that flag propagates to
coverage, replay, portfolio, and any resolution sweep and labels the evidence
unverified.

## Automatic pilot-to-7-day transition

`start_full_7d_after_pilot.sh` waits for a 24h pilot process to end at or after
its deadline, waits for `final-coverage-24h.json`, and starts the 7-day
collector only when the Rust evaluator reports `pilot_pass=true`. If the
pilot gate fails it writes `launch-decision.json` with the reasons and does
not launch. This path is for a future pilot-to-window transition; its tmux names are
fixed at `polyweather-full-7d` and `polyweather-monitor-7d`. Always pass a
fresh output root; never reuse `data/rust/full`, the historical
`data/rust/full-v2`, or the active `data/rust/full-v17`.

The launch script requires an explicit immutable binary, a clean tracked
worktree, and a pilot coverage report produced by that same binary. It has no
old-resolver exception argument. It also requires the current pilot session to
be bound explicitly: either create
`data/rust/pilot-snapshots/pilot-session.txt` containing the session id or set
`POLYWEATHER_PILOT_SESSION`. The coverage report must be a
`polyweather.coverage_report.v1` with `journal_verified=true` and an mtime not
earlier than the pilot start; a reused old report is refused.

```bash
mkdir -p data/rust/full-next
tmux new-session -d -s polyweather-transition-7d \
  "cd /Users/ww/Project/poly_weather && \
   POLYWEATHER_COLLECTOR_BIN=data/rust/bin/<release-id>/polyweather-collector \
   rust/collector/scripts/start_full_7d_after_pilot.sh \
     7008 <pilot-start-epoch> data/rust/pilot-snapshots data/rust/full-next \
     >> data/rust/full-next/transition.log 2>&1"
```

## Choosing maker orders for the final portfolio replay

`select_maker_orders.sh` reads only the first membership epoch and the first
snapshots of a journal and prints two non-marketable maker sell orders for a
two-leg market with non-empty books. It prefers markets whose end time is at
least the supplied minimum (use the 7-day window end). The simulator refuses
marketable taker orders, so do not replace these prices with crossing prices.

```bash
rust/collector/scripts/select_maker_orders.sh \
  data/rust/full-v17/weather/<session>/events.jsonl.gz \
  <seven-day-end-epoch-ms> > data/rust/full-v17/maker-orders.txt
```
