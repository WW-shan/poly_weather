# L2 transport repair — direct versus proxy

## Question

Are the simultaneous multi-shard `no close frame received or sent` failures
caused by the local SOCKS proxy path?

## Controlled comparison

- Control: concurrent live collector using `PM_PROXY`.
- Treatment: isolated direct WebSocket path, same live universe, same
  100-asset shard limit, 9 expected shards, 900-second natural stop.
- No credentials, orders, tape rewrite, or threshold changes.

## Decision

Treatment must reach `session_complete=true` and `session_clean=true` with zero
gaps/reconnects/errors. If direct fails with the same no-close-frame signature,
the proxy hypothesis is rejected and the next probe moves to upstream/network
capture.
