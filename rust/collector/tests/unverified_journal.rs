//! `--allow-unverified-journal` opt-in contract.
//!
//! The pre-marker 24h pilot journal can only be read through this opt-in, and
//! the 24h finalizer died on exactly this path (its coverage report is 0
//! bytes), so the behaviour is pinned here for the streaming coverage reader
//! that `coverage`, `pilot-report`, `replay` and `simulate-portfolio` share.
//!
//! The flag is process-global, so these live in their own test binary: a test
//! that flips it must never be able to leak into another file's assertions.

use polyweather_collector::book::ContinuityPolicy;
use polyweather_collector::coverage::scan_journal_path;
use polyweather_collector::journal::{
    allow_unverified_journal, set_allow_unverified_journal, EventPayload, JournalWriter,
};
use polyweather_collector::model::Heartbeat;
use std::sync::Mutex;

static GUARD: Mutex<()> = Mutex::new(());

fn unverified_journal(path: &std::path::Path) {
    let mut writer =
        JournalWriter::create_compressed(path, "session-unverified").expect("create writer");
    for seq in 1..=8u64 {
        writer
            .append(
                EventPayload::Heartbeat(Heartbeat {
                    received_at_ms: 1_000 + seq as i64,
                    registered_tokens: seq as usize,
                    ready_tokens: seq as usize,
                }),
                1_000 + seq as i64,
                1_000 + seq as i64,
                None,
                1,
            )
            .expect("append");
    }
    // Deliberately no `finish()`: no SessionEnd marker is written.
    writer.sync().expect("sync");
}

#[test]
fn unverified_journal_is_refused_by_default() {
    let _lock = GUARD.lock().unwrap_or_else(|e| e.into_inner());
    set_allow_unverified_journal(false);
    assert!(!allow_unverified_journal());

    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl.gz");
    unverified_journal(&path);

    let error = scan_journal_path(
        &path,
        None,
        None,
        100_000,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect_err("a journal without SessionEnd must fail closed by default");
    assert!(
        error.to_string().contains("SessionEnd"),
        "the refusal must name the missing marker, got: {error}"
    );
}

#[test]
fn unverified_journal_is_readable_when_explicitly_allowed() {
    let _lock = GUARD.lock().unwrap_or_else(|e| e.into_inner());
    set_allow_unverified_journal(true);
    assert!(allow_unverified_journal());

    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl.gz");
    unverified_journal(&path);

    let scan = scan_journal_path(
        &path,
        None,
        None,
        100_000,
        ContinuityPolicy::ExchangeSequenceRequired,
    )
    .expect("the explicit opt-in must make a pre-marker journal readable");
    assert_eq!(
        scan.replay.records, 8,
        "every appended record must be visible under the opt-in"
    );

    set_allow_unverified_journal(false);
}
