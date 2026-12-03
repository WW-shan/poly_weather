# Invalid child-liveness predicate

This audit is retained as a failed harness attempt. Its `restart.json` verdict
`FAIL` is not a collector failure.

The harness computed `old_children_alive` with a predicate that treated a PID
absent from the post-restart process table as alive. The reported five "old
children" had in fact disappeared. A subsequent independently instrumented
restart probe (`../restart_child_lifetime_probe_20261121T041419Z`) tracked every
old PID until disappearance and observed all old worker/task processes gone at
3.029 seconds with zero remaining.

Do not cite this directory as evidence of orphaned children. The corrected
restart audit is the `launchd_verified_restart_*` directory created after this
probe.
