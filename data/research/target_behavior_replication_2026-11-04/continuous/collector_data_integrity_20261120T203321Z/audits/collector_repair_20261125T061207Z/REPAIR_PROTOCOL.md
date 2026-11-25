# Collector repair — controlled L2 session rotation

- Trigger: current 3-hour L2 session accumulated repeated `market stream closed` events and is fail-closed non-clean.
- Action: preserve pre-restart state, send SIGTERM to the L2 child only, allow the parent supervisor to start a new session.
- Non-actions: old tape deletion, rewriting, private credentials, order signing, order submission.
- Success: new natural session has complete ready/fee coverage, zero gaps/reconnects/errors, and `session_complete=true` plus `session_clean=true`; replay/trade coverage audit passes.
