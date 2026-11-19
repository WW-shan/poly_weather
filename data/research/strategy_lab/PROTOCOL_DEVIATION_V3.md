# V3 protocol deviation — NO-only flags were not explicitly enforced

**Status:** V3 run preserved as non-authoritative; V4 repeats the experiment with
explicit `--q-no-only` / `--low-no-only` flags and a fill-level audit.

The V3 command did not pass the two NO-only flags. The engine's observed result
happened to contain no fresh YES initiation in the completed development run
(every YES fill had a prior NO fill in the same condition), but the protocol did
not prove that property and the run was stopped before all windows completed.

Corrective changes:

- `combined_historical_replay.py` exposes `--q-no-only` and `--low-no-only`.
- `research_backtest.py` passes both flags for NO-only scenarios.
- `fresh_yes_violations()` counts YES fills without a prior NO fill; a NO-only
  scenario with a violation is marked failed.
- Regression tests cover both flags and the fill-order audit.

V3 development output is retained at
`runs/strategy_lab_20261119T172141Z/` as non-authoritative evidence. V4 is the
first authoritative pure-NO run.
