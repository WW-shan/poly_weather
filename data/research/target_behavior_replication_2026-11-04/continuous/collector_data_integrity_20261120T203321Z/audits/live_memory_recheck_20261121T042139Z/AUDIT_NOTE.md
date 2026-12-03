# Live memory recheck — 2026-11-21T04:21:39Z

Scope: read-only observation of launchd parent 84288 and its descendants while
the collector remained on the current HTTP-451/timeout error path.

- 19 samples over 91.546 seconds; parent 84288 present in every sample.
- Three core children (recorder, sweeper, L2 recorder) present in every sample.
- Trusted family RSS: 231,952–277,088 KiB, median 238,240 KiB.
- RSS delta from first to last sample: -44,272 KiB; no monotonic growth.
- System-wide free memory: 80% in every sample.
- Swap used: 1,024.19 MiB in every sample; zero delta.
- L2 status: 2,837–3,605 bytes; 20-token sample only; no legacy
  `missing_tokens`; `buffer_drops=0`; `buffer_pending_total=0`.
- The L2 worker remained in `starting`/`error` because the public data route is
  unavailable. Status session IDs rotated as retries began; zero market events
  were present. This audit proves memory boundedness only, not data readiness.

One PID (86169) was initially counted as pytest-like because the audit harness's
own process text contained the sampling predicate. It was outside the collector
family, contributed zero family RSS, and exited with the audit. It is retained as
an explicit false positive rather than silently removed.
