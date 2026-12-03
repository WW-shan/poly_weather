# Rust collector research evidence

This directory contains compact, reviewed evidence for the generic Rust
collector. Raw journals remain under `data/rust/` (gitignored) and are never
committed.

The first smoke files are transport/readiness evidence only. The full-universe
canary adds bounded-connection, compressed-WAL, trade-sweep, exact-resolution,
and arbitrary-leg replay evidence, but is still far below the required 24-hour
pilot and 14-day full-MM window. It cannot support a PnL claim.
