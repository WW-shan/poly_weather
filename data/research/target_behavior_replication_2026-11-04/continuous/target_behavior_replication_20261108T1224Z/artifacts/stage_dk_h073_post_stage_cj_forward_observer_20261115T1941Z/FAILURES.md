# H-073 Failures and Partial States

## Launch attempt 1 — launcher boundary failure

- A `nohup` child was started, then the recording shell aborted on a read-only
  zsh variable.
- The child did not survive the exec boundary. `OBSERVER_STATE.json` was created
  with no boot receipt or collected activity, and no data was promoted.
- Evidence: `LAUNCH_ATTEMPT_1.json`, `logs/observer.stderr.log`.

## Launch attempt 2 — transport cap and pre-start ordering defect

- The boot request covered `2026-11-12T15:05:00Z` through
  `2026-11-15T20:00:00Z` in one window and hit the activity page cap.
- Preserved partials:
  - `raw/activity/BOOT_1794495900_1794772800.jsonl.partial`
  - `raw/activity/BOOT_1794495900_1794772800.receipt.json.partial`
- The observer then started an overlapping `FORWARD_1794495900_...` request
  before the frozen analysis start. It was stopped by the operator and retained
  as a `DATA_INCOMPLETE` failure. No book or outcome evidence was produced from
  this attempt.
- Repair: `PREREG_AMENDMENT_1.json`; 12-hour boot chunks and a hard
  `forward_ready()` guard. No threshold, sample, or economic gate changed.

## Launch attempt 3 — pre-forward retention rebalance

- The observer completed boot (7/7 chunks) and waited for the frozen start.
- Before the forward start, the active universe was measured at **4,730
  tokens**. The original 5-minute book / 10-minute universe cadence would
  exceed the 8 GiB artifact estimate because raw Gamma pages alone are about
  21 MiB per refresh.
- The process was stopped before the start. Pre-start book chunks from the
  stopped attempt are retained under `raw/books/` and are not used as forward
  evidence.
- `PREREG_AMENDMENT_2.json` changed cadence only: books 900s, universe 3600s,
  activity-trigger minimum 900s. No forward outcome was inspected.

## Launch attempt 5 — correct refusal after input changed

- Attempt 4 (PID 80905) was interrupted by SIGTERM at
  `2026-11-16T18:09:12Z` while an agent turn was aborted.  No new forward
  outcome was inspected.
- Restarting the frozen observer directly exited with code 1 because
  `scripts/fetch_activity_window.py` had changed from the launch hash to the
  H-084 schema-v6 terminal-proof fix.
- Evidence: `LAUNCH_ATTEMPT_5_REFUSED.json`,
  `logs/observer_restart.stderr.log`.
- Repair: `PREREG_AMENDMENT_3.json` plus `observer_resume.py`, a
  hash-bound wrapper that replaces only the fetcher hash in the input-admission
  check.  `observer.py` remains byte-for-byte unchanged.

## Launch attempt 6 — amended resume

- Process PID 3595 started under launchd label
  `com.polyweather.stage-dk-h073-a6`.
- The resumed collector backfilled the contiguous activity gap from
  `2026-11-16T18:08:31Z` and returned to `RUNNING` without changing the frozen
  end, activity schema, sample, thresholds or book cadence.
- Evidence: `LAUNCH_ATTEMPT_6.json`, `RESTART_INCIDENT.json`,
  `TEST_GREEN_RESUME.log`.
