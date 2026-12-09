# Weather research collector and local backtest loop

> **Historical reference only (updated 2026-12-09).** The Python collector
> described here is not installed or running. The current collection boundary
> is the Rust collector in `rust/collector`; see
> `docs/MM_DATA_FEASIBILITY_2026-12-09.md`. The stale `data/lake` runtime
> state and transient `data/tape/l2/.startup_*` streams were removed during
> cleanup. The code remains for provenance and differential comparison, not
> as an active deployment target.

## The operating rule

There is exactly **one** long-running collector entry point:

```bash
python3 scripts/research_collector.py run
```

It owns supervision and lifecycle for:

- `scripts/recorder.py` — CLOB books, real-time trades, weather universe;
- `scripts/sweeper.py` — authoritative per-condition public print history;
- `scripts/clob_l2_recorder.py` — public CLOB market-channel book and
  price-change events, with reconnect generation and receive timestamps;
- point-in-time weather annotations (`scripts/weather.py`);
- official Gamma resolution timestamps;
- incremental public activity for the two research wallets.

`data/tape/*` remains the canonical multi-GB tape. The collector catalogues it
in place in `data/lake/MANIFEST.json`; it does not copy the tape into a second
data lake.

There is no forward-observer process in the strategy loop. A strategy change is
validated by a local historical replay against the frozen tape, not by waiting
for a fixed forward window. Old research artifacts are retained as evidence;
only stale process supervisors and the collector's own bounded logs are
runtime state.

## Status and health

```bash
python3 scripts/research_collector.py status
```

Every source has its own status. A failed wallet, weather or resolution source
does not make the book/trade tape look fresh. The main runtime files are:

```text
data/lake/STATE.json
data/lake/HEARTBEAT
data/lake/MANIFEST.json
data/lake/logs/recorder.log
data/lake/logs/sweeper.log
data/lake/l2_status.json
data/tape/l2/events_YYYYMMDD_<session_id>.jsonl
data/lake/wallets/<name>/activity.jsonl
data/lake/wallets/<name>/activity.receipt.json
```

Incremental wallet sync uses the last complete timestamp with a one-hour
overlap, follows opaque cursors, deduplicates exact rows and atomically publishes
canonical files. A page-cap or interrupted walk writes only `.partial` files and
does not replace the last complete store.

## Immediate historical backtest

There is no three-day forward wait in this loop. After changing a strategy,
run the frozen historical matrix locally:

```bash
# Quick current-window matrix (five fixed scenarios)
python3 scripts/research_backtest.py --window latest

# Inspect commands without running them
python3 scripts/research_backtest.py --window latest --dry-run

# Full chronological development / validation / latest matrix
python3 scripts/research_backtest.py --all-windows

# One scenario only
python3 scripts/research_backtest.py \
  --scenario layered_080_095_q3 --window validation
```

The fixed scenarios are:

| Scenario | NO band | Size | Pair completion | Queue stress |
|---|---|---:|---|---:|
| `core_080_090_q1` | 0.80–0.90 | 300 | on | 1x |
| `core_080_090_q3` | 0.80–0.90 | 300 | on | 3x |
| `layered_080_095_q1` | 0.80–0.90 / 0.90–0.95 | 300 / 100 | on | 1x |
| `layered_080_095_q3` | 0.80–0.90 / 0.90–0.95 | 300 / 100 | on | 3x |
| `layered_no_pair_q3` | 0.80–0.90 / 0.90–0.95 | 300 / 100 | off | 3x |

Each run writes compact auditable results to:

```text
data/research/strategy_lab/runs/<UTC>/
  RESULTS.json
  REPORT.md
  raw/<window>__<scenario>.json
  logs/<window>__<scenario>.log
```

The runner rejects a requested window outside the locally available tape. It
records input file sizes/mtimes, replay-code hash, scenario hash, all failures
and a settlement-coverage field. Without exact resolution timestamps, settlement
uses the existing coarse causal fallback and the report says so explicitly.

## Current data-quality fixes

- L2 event files are session-qualified
  (`events_YYYYMMDD_<session_id>.jsonl`).  A session rotates at UTC midnight
  without ever sharing a file with another collector session.  Legacy daily
  files remain readable, but they can mix unrelated sessions and are not a
  clean per-session replay boundary.

- `sweeper.py --reuse-universe` consumes the recorder-owned universe without
  rescanning or rewriting it, preventing two collectors from shrinking the
  shared weather universe.
- L2 events are public market-channel book/price-change messages.  They are
  sufficient to reconstruct visible depth and detect gaps; they do not prove
  a private maker order's queue position or fill.  That requires an
  authenticated user channel and is deliberately not collected here.
- `pmlib._curl` requests gzip. Gamma now requires gzip for large `/events`
  pages; without it, the weather universe silently returned zero events.
- Settlement windows are extended beyond the quote window (three historical
  days in the default runner) so the replay can book resolutions without using
  a future cutoff.
## Execution-data boundary (2026-11-20 audit)

See `docs/EXECUTION_DATA_REQUIREMENTS.md` for the exact 30-second quote,
freshness, depth, queue, private-fill and settlement requirements.  In short:

- REST rows now carry exchange book timestamps/hashes and millisecond local
  observation times; legacy rows do not.
- Public L2 is sufficient to reconstruct visible depth and detect gaps, not to
  prove an own order's queue position or fill role.
- The current touch-only historical replay is not accepted for full-depth
  taker or private maker-fill claims.
- Exact own order/fill evidence requires a credentialed user channel and is
  `DATA_BLOCKED` when credentials are absent.

## L2 memory bounds

The live L2 cache keeps at most 5,000 buffered deltas per token and 100,000
across all tokens. At the global cap it evicts the oldest buffered delta, so
newer pre-book updates survive an extended missing-snapshot period. The status
file publishes `cache_stats`, including pending counts and both per-token and
global-cap drops. Any drop makes collector health incomplete because the
affected L2 interval cannot be treated as exact replay evidence.
