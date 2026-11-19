# HANDOFF — Historical-Only Research

## Status

- Mission `target_behavior_replication_20261108T1224Z` remains **RUNNING**
- Production **NO-GO**
- Orders / signatures / credential reads: **0 / 0 / 0**
- H-073 observer: **closed**, `DATA_INCOMPLETE`; do not reuse
- H-090 observer: **STOPPED_BY_SIGNAL** before forward start; do not restart
- H-082/T-137 evaluator runs: **0**
- H-090 evaluator runs: **0**

## Current infrastructure

Only one long-running collector should exist:

```text
launchd: com.polyweather.research-collector
entry:   scripts/research_collector.py run
```

It supervises the recorder and sweeper and periodically syncs weather,
resolution times and both research wallets. No forward observer is part of the
strategy loop.

## Latest result

V4 run `data/research/strategy_lab/runs/strategy_lab_20261119T173006Z` tested
two pure-NO scenarios with 3x queue stress across three historical windows.
Both failed the frozen rule: core was negative in validation; dual was negative
in development and validation and had only 93.81% latest settlement coverage.
There is no live-ready strategy claim.

See `data/research/strategy_lab/V4_CONCLUSION.md`.

## Exact next action

Keep the collector running. After a strategy change, run the local historical
matrix immediately, for example:

```bash
python3 scripts/research_backtest.py --all-windows
```

Do not wait for H-090, do not start a new forward observer, and do not tune the
same inspected windows. Freeze the next mechanism question on a new disjoint
historical slice first.
