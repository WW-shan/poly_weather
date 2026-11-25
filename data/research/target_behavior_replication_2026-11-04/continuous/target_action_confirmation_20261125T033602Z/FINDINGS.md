# Findings

## Phase 0 start

No result yet. The earlier research established that target side is a fill
outcome, MERGE/CONVERSION are conditional inventory actions, and public maker
queue lifecycle is unobservable. This phase tests only whether the new clean
ee9d L2 window overlaps enough target activity to support a later conditional
action replay.

Current collector `wallet_sync=false`; target activity is not being collected
by the live L2 process. Phase 0 therefore uses a separate bounded read-only
activity snapshot.
