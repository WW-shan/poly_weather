# Python differential oracle

`book_cache_oracle.py` imports the existing Python `BookCache` only for a
small, deterministic book-normalization fixture. It does not start the old
collector, read credentials, or touch the network.

```bash
python3 rust/oracle/book_cache_oracle.py
cargo test --manifest-path rust/collector/Cargo.toml --test differential
```

The Rust test compares the same snapshot/delta fixture against the committed
oracle output. This is an oracle check, not a claim that the old collector is
the new source of truth.
