# L2 live-memory soak after audit-scan incident

Observed at 2026-11-21 19:38:47 CST / 11:38:47Z:

- `top` reported 15G used, 164M unused, 8,247M compressor pages and
  `vm.swapusage used = 5,497.31M`.
- Two audit-only `Python -` processes, both parented by the Codex process
  (not the launchd collector), were reading the historical L2 tape:
  - PID 42943: `ps` RSS 8,496 KiB, ~99% CPU, open
    `data/tape/l2/events_20261120.jsonl` (52,259,785,261 bytes).
  - PID 42944: `ps` RSS 1,906,640 KiB, open
    `data/tape/l2/events_20261119.jsonl` (11,821,417,142 bytes); `top`
    reported a 21G memory figure for this process.
- These were the prior long historical scans, not the collector. They were
  terminated with SIGTERM after verifying their file descriptors and parent.

Immediate result:

- The collector family remained alive under launchd parent 84288.
- A 5-minute soak (11:45:33Z–11:50:33Z, 60 samples) held:
  - family RSS 202,624–234,000 KiB, median 228,720 KiB;
  - L2 RSS 91,408–91,664 KiB;
  - status 2,839–3,790 bytes;
  - parent stable and core children recorder/sweeper/L2 stable;
  - no buffer drops or pending deltas; ready 0/2632 and no market events.
- `vmmap` at 19:47:43 showed L2 physical footprint 55.1M, peak 87.9M,
  39.1M allocated bytes; this is bounded, not a multi-gigabyte live leak.
- The ephemeral resolution process changed PID several times during the soak;
  it is a one-shot child and did not contribute to the L2 process growth.
- After the scans exited, memory recovered to roughly 4.96G used / 11G unused
  and swap fell to 1,988.25M in the first follow-up sample. macOS had already
  swapped/compressed the scan allocations, so recovery is not instantaneous.

Boundary: this proves the observed spike was caused by the audit scans and that
the live collector is bounded on the current HTTP-451/reconnect path. It does
not prove live behavior under a successful market-data stream; that remains
untested while the public route is blocked.
