# Post-Session Runbook — unchanged target-taker protocol

**Do not execute any step below before the session stop boundary exists.**
Current session: `a413acdcf39b487e8cb1199417e872dd`.
Expected natural stop: `2026-12-01T00:44:09Z`.

## 1. Freeze the completed session

1. Locate the single start and stop boundaries in
   `data/tape/l2/events_20261130_a413acdcf39b487e8cb1199417e872dd.jsonl`.
2. Require one start, one stop, `session_complete=true`,
   `session_clean=true`, `registered_tokens=ready_tokens`, complete fees,
   zero errors/gaps/reconnects, and duration at least 86,400 seconds.
3. Copy both boundaries, status, final manifest, final journal and the
   content-addressed start/final manifest objects into a new admission audit
   directory under this mission.
4. Resolve the exact final membership from the final journal and final
   manifest, not from the mutable `target_active_l2_membership.json`
   convenience file.

## 2. Admission gates

```zsh
SESSION=a413acdcf39b487e8cb1199417e872dd
python3 scripts/clob_l2_replay.py \
  --events data/tape/l2/events_20261130_${SESSION}.jsonl \
  --session "$SESSION" \
  --out <audit>/REPLAY.json
```

Require the replay checks, final-manifest verification, journal
verification, startup+membership token union equality, and zero replay gaps or
anomalies. `superseded_deltas` may be nonzero only as counted evidence of older
updates covered by a later full book; they are not stale mutations or gaps. Then freeze the final condition universe and run the unchanged
`audit_trade_tape_coverage.py` 27-check gate. The fee/session-boundary gate must
be 11/11. Any failure leaves the session unadmitted.

## 3. Unchanged target-taker protocol

1. Copy the b272 `PROTOCOL.md`, `SELECT_SIGNALS.py`, `REPLAY_L2.py` and
   `AUDIT_PHASE5.py` into a new UTC-stamped run directory.
2. Change only run/session/event/universe/start/stop constants and output
   paths. Do not alter the signal rule, delays, fees, fill model or gates.
3. Fetch exact-window public target activity and public chain order lifecycle.
4. Select signals once and run the frozen primary delay of 30 seconds.
5. Diagnostic delays 5/15/60 seconds are reported only and cannot select or
   replace the branch.
6. Run the independent 17-check audit.

Required gates:

- request coverage >= 50%;
- fills >= 100;
- fee schedule coverage = 100%;
- causal book/depth reconciliation = 100%;
- limit and shared-depth audit = 100%.

## 4. Verdicts

- All gates pass: record the execution result, still PnL `PNL_PENDING` and
  production `NO-GO`.
- Coverage below 50%: `DATA_INCOMPLETE_REQUEST_COVERAGE`.
- Fewer than 100 fills: `DATA_INCOMPLETE_SAMPLE`.
- Admission failure: `DATA_INCOMPLETE_ADMISSION`.
- Never repair depth, duplicate signals, choose a diagnostic delay, or relax a
  threshold.

Private own-order lifecycle, exact own queue, partial maker fills,
cancel/replace and private fee receipts remain `DATA_BLOCKED`.
