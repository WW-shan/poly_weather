# Excluded pre-start v4 process

At 2026-10-31 22:53:40 CST the launchd KeepAlive watchdog was restarted after the old watchdog was stopped. It loaded the newly frozen watchdog code and launched v4 before the preregistered `since` (`2026-10-31T15:00:00Z`).

The process produced zero fills and zero open positions. It was stopped before the formal window. Its state, heartbeat, quote audit, empty event ledger, and log are preserved here only as an operational failure record; they are **not** part of the formal v4 study and must not be used for gate evaluation.

The formal v4 state directory was absent before the preregistered start and was created fresh at `since`.
