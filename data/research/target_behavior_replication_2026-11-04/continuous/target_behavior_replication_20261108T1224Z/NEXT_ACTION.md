# Next Action — Historical-Only Research

**As of:** 2026-11-19T17:48:36Z
**Production:** **NO-GO**
**H-090:** STOPPED_BY_SIGNAL before forward start; no forward outcome inspected
**Backtest mode:** local historical tape only; no three-day wait

## Current operating rule

Keep one collector alive:

```bash
launchctl print gui/501/com.polyweather.research-collector
python3 scripts/research_collector.py status
```

Every new strategy hypothesis is frozen and evaluated immediately with
`scripts/research_backtest.py` against local tape. Do not launch a forward
observer for this loop.

## Latest verified result

V4 pure-NO matrix `strategy_lab_20261119T173006Z` tested core and dual sleeves
across development, validation and latest:

- Core failed validation (`-126.01` net PnL, `-10.16%` ROI).
- Dual failed development and validation, and latest settlement coverage was
  only `93.81%`.
- No scenario passed the pre-registered gate; production remains NO-GO.

See `data/research/strategy_lab/V4_CONCLUSION.md` and the run's `REPORT.md`.

## Exact next action

Do not wait for H-090 and do not run its evaluator. Continue accumulating tape
through the single collector. The next research question is whether isolated
single-bucket events are materially worse than contiguous temperature ladders;
freeze that question on a new disjoint historical slice before running it.
