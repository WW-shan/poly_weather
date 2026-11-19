# Research cleanup — 2026-11-19

Removed only regenerable Python/pytest caches, standalone bytecode, one
redundant 141MB H-073 stdout log containing repeated full `OBSERVER_STATE`
dumps, and temporary audit probes.

Preserved: H-073 `OBSERVER_EVENTS.jsonl`, `OBSERVER_STATE.json`, book bytes,
activity bytes, failed partials, all tracked research artifacts, `data/tape`,
and the running H-090 observer state. No credentials or order operations were
involved.
