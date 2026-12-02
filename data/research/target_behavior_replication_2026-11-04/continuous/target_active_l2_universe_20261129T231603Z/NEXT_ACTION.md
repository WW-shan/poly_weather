# Next Action

1. The prior confirmation session `1770b2dfcafa412388ae7381f89a6425` is
   **INVALIDATED** by a stalled active-lane barrier; all related processes are
   stopped and no target-taker protocol was run.
2. Run a bounded clean preflight from the committed barrier-stall fix,
   including live evidence that a stalled lane recovers as a covered event
   without pending overflow or stale/server-time regressions.
3. Freeze a new prereg and full source-hash manifest for a fresh 24-hour
   point-in-time session; the old `PREREG_20261202T155246Z_FINAL.json` and its
   deployment are superseded and must not be reused.
4. At natural stop, run `finalize_target_active_session.py` exactly once; only
   after admission PASS run the unchanged target-taker protocol exactly once.
5. Required final gates remain unchanged: request coverage >=50%, fills >=100,
   fee coverage 100%, causal depth reconciliation 100%, limit/shared-depth
   audit 100%, zero signed/submitted orders, and production NO-GO.
