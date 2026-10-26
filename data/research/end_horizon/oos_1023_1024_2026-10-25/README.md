This directory now contains only the `done.json` completion marker used by
`watchdog.py`. The six non-causal replay payloads and their logs (future
`settle_cutoff=2026-10-27T12:00:00Z`) were moved to
`data/research/_quarantine_2026-10-26/oos_noncausal_2026-10-26/`. They are
historical diagnostics, not gate evidence; `done.json` remains so the
supervisor does not rerun the completed one-shot job.
