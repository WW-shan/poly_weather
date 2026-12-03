# Artifact Contract

Create one UTC-stamped directory per run. Do not overwrite a prior run; create a
new directory and link amendments explicitly.

## Minimum Files

| File | Purpose |
|---|---|
| `PROTOCOL.md` | question, scope, data, rules, gates, prohibitions |
| `PREREG.json` | machine-readable frozen identity and decision rule |
| `LAUNCH.json` | command, source hashes, start time, PID/session identity |
| `RUN_STATUS.json` | lifecycle and terminal classification |
| `SIGNALS.jsonl` or declared row file | every signal/attempt/row, including rejects |
| `SUMMARY.json` | counts, metrics, evidence boundary, verdict |
| `README.md` | human-readable result and limitations |
| `SHA256SUMS` | final artifact manifest |

Add `PAPER_FILLS.jsonl`, `UNIVERSE.jsonl`, `RECEIPTS.jsonl`, or
`AUDIT.json` when the experiment uses them. For a non-signal behavioral or audit
study, replace `SIGNALS.jsonl` with the complete row/attempt table and document
its schema in the protocol. Follow existing project schemas instead of inventing
incompatible names.

## Lifecycle

Use one of:

- `PLANNED` — contract frozen, no execution;
- `RUNNING` — active and bounded;
- `COMPLETE` — every required file exists and final hashes verify;
- `DATA_INCOMPLETE` — process stopped or required output is absent;
- `DATA_BLOCKED` — required data cannot be obtained;
- `INVALIDATED` — protocol/source identity mismatch;
- `PNL_PENDING` — execution complete but settlement is insufficient;
- `REJECTED` — valid test failed its gate.

Never leave a stopped run without a status. Never create an empty `SUMMARY.json`
just to make a run look complete.

## Protocol Identity

Record hashes for:

- protocol and preregistration;
- executable scripts;
- frozen data manifests;
- target denominator;
- source code commit/ref and dirty-state boundary;
- external data timestamps.

If a source hash changes after launch, the original result cannot be treated as
a clean reproduction unless the change is explicitly analyzed.

## Completion Checklist

- [ ] run status and verdict agree;
- [ ] all attempts, rejects, and partial outputs remain present;
- [ ] target vs visible coverage is explicit;
- [ ] settlement coverage and unresolved cost are explicit;
- [ ] no order was signed or submitted;
- [ ] no live account credential was read;
- [ ] hashes verify;
- [ ] independent audit passes or its failures are reported;
- [ ] next valid experiment is stated.
