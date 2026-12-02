# Post-Session Runbook — unchanged target-taker protocol

**Do not run any step below until the natural L2 stop boundary exists.** The
frozen rule set is `PREREG_20261202T042919Z_DEPLOY.json` with its adjacent `.sha256`.
The deployment wrapper is `DEPLOY_CONFIRMATION_SESSION.sh`, run under
`caffeinate -dimsu`. It starts one L2 period (`--max-periods 1`) and public
support workers for trades and settlement coverage. No authenticated worker is
started.

## 1. Freeze the completed session

1. Read `data/lake/l2_status.json` and locate the session's single start and
   stop boundaries in `data/tape/l2/events_YYYYMMDD_<session>.jsonl`.
2. Require one start and one stop, `session_complete=true`,
   `session_clean=true`, `registered_tokens=ready_tokens`, complete fees,
   zero errors/gaps/reconnects, and duration in `[86,400, 86,700]` seconds.
3. Do not edit the tape, membership journal, manifests, status file or
   `target_active_l2_universe.json`.

## 2. Deterministic admission

```zsh
SESSION=<session-id>
DEPLOY=<deploy-evidence-dir>
EVENTS=$(find data/tape/l2 -maxdepth 1 -type f \
  -name "events_*_${SESSION}.jsonl" -print -quit)
python3 data/research/target_behavior_replication_2026-11-04/continuous/target_active_l2_universe_20261129T231603Z/artifacts/finalize_target_active_session.py \
  --session "$SESSION" --events "$EVENTS" --out-dir "$DEPLOY/admission"
```

Require `FINAL_ADMISSION.json` status `PASS` /
`PUBLIC_L2_BACKTEST_DATA_ADMITTED`, replay 21/21, continuity PASS, session
boundary and fee gate 11/11, and trade coverage 27/27. If any check fails, stop:
`DATA_INCOMPLETE_ADMISSION`. Do not repair or rerun.

## 3. Prepare the unchanged target-taker run

Only after admission PASS, create a new run directory from the b272 frozen
protocol. Change only session, event/universe, start/stop and output paths.

```zsh
python3 data/research/target_behavior_replication_2026-11-04/continuous/target_active_l2_universe_20261129T231603Z/artifacts/prepare_target_taker_run.py \
  --session "$SESSION" --admission-dir "$DEPLOY/admission" \
  --events "$EVENTS" --start <start-epoch> --stop <stop-epoch> \
  --run-id <utc-run-id>
```

The prepared `PREREG.json` must retain:

- signal rule: target-owned BUY YES taker fill, target VWAP < 0.30, no prior
  target maker in the same condition within 1 hour;
- primary delay 30 seconds; 5/15/60 seconds are diagnostics only;
- fee model, one-cent limit/shared-depth bounds and FOK fill rule;
- request coverage >=50%, fills >=100, fee coverage 100%, causal depth
  reconciliation 100%, limit/shared-depth audit 100%.

Run it exactly once:

```zsh
python3 data/research/target_behavior_replication_2026-11-04/continuous/target_active_l2_universe_20261129T231603Z/artifacts/run_target_taker.py \
  <prepared-run-dir>
```

## 4. Terminal boundaries

- All gates pass: record execution evidence; PnL remains `PNL_PENDING`.
- Coverage below 50%: `DATA_INCOMPLETE_REQUEST_COVERAGE`.
- Fewer than 100 fills: `DATA_INCOMPLETE_SAMPLE`.
- Admission failure: `DATA_INCOMPLETE_ADMISSION`.

Private own-order lifecycle, exact own queue, partial maker fills,
cancel/replace and private fee receipts remain `DATA_BLOCKED`. Production
remains `NO-GO`. No credential is read, no order is signed, and no order is
submitted.
