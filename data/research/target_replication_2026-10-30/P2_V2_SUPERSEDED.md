# P2 v2 superseded record

P2 v2 (`shadow_target_like_q8090_low5070_v2`) ran as a paper arm but is
excluded from the formal 30-day verdict. It continued as an unflagged paper
process during the gate-hardening period and accumulated 69 paper fills /
32 open positions; this tape is preserved as exploratory state only and is
not a formal-study result.

Reason for exclusion: independent cutoff review found that the frozen evaluator could still
use post-cutoff current state for residual/city/event risk and settlement
coverage, and could select fill replay rows by `print_ts` instead of the
ledger booking `ts`. Those defects could leak future information into a
fixed-window verdict. The strategy configuration itself did not change.

Nothing was deleted:

- v2 preregistration: `P2_PREREG_V2_SUPERSEDED.json`
- v2 prereg summary: `P2_PREREG_V2_SUPERSEDED.md`
- v2 start record: `P2_START_V2_SUPERSEDED.json`
- v2 dry run: `P2_DRY_RUN_V2_SUPERSEDED.json`
- v2 runtime snapshot: `P2_RUNTIME_STATUS_V2_SUPERSEDED.json`
- v2 gate WAIT report: `P3_GATE_WAIT_V2_SUPERSEDED.json`
- v2 paper state/log are preserved under `_v2_superseded_20261030` names.

v3 was never started. A future v4, if frozen, must use a new state
directory, a new preregistration, and a new 30-day clock.
