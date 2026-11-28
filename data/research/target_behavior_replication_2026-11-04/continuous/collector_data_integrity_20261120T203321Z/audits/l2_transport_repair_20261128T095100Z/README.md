# L2 transport repair — invalidated direct-path probe

The attempted direct-path candidate was **INVALIDATED** before its planned
900-second endpoint. Although `PM_PROXY` was removed, `websockets` selected the
macOS system proxy, and the candidate process remained connected to
`127.0.0.1:10808`. An explicit `proxy=None` probe timed out after 15 seconds,
showing that a true direct route is unavailable from this host.

The candidate is retained as negative evidence but is not an admission run.
Current live-session monitoring continues separately under
`public_l2_admission_d40_20261128T101600Z`.
