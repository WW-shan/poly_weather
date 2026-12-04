//! Journal durability contract.
//!
//! At roughly 2.4M events per hour, flushing and fsyncing a gzip member per
//! record costs 4.5x storage and an fsync per record. The contract is therefore
//! explicit rather than implicit:
//!
//! * an append that returned `Ok` may still be buffered, and the writer
//!   reports exactly how many records are not yet durable;
//! * a journal that was never closed cleanly has no `SessionEnd` marker, and
//!   reading it is an error rather than a silently accepted shorter prefix.

use polyweather_collector::journal::{read_journal, EventPayload, JournalReader, JournalWriter};
use polyweather_collector::model::Heartbeat;

fn heartbeat(seq: u64) -> EventPayload {
    EventPayload::Heartbeat(Heartbeat {
        received_at_ms: 1_000 + seq as i64,
        registered_tokens: seq as usize,
        ready_tokens: seq as usize,
    })
}

fn append_many(writer: &mut JournalWriter, count: u64) {
    for seq in 1..=count {
        writer
            .append(
                heartbeat(seq),
                1_000 + seq as i64,
                1_000 + seq as i64,
                None,
                1,
            )
            .expect("append");
    }
}

#[test]
fn unflushed_records_are_reported_not_hidden() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl.gz");
    let mut writer = JournalWriter::create_compressed(&path, "session-1").expect("create");
    append_many(&mut writer, 8);

    // A handful of small records stays under the gzip flush threshold.
    assert_eq!(
        writer.unflushed_records(),
        8,
        "records still in memory must be visible to the caller"
    );
    assert_eq!(writer.acknowledged_records(), 8);

    writer.sync().expect("sync");
    assert_eq!(
        writer.unflushed_records(),
        0,
        "sync must make every acknowledged record durable"
    );
}

#[test]
fn a_crashed_journal_is_rejected_as_incomplete() {
    // The old reader treated a shorter gzip prefix as a clean EOF, so coverage
    // and readiness could pass on a journal that was missing its tail.
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl.gz");
    {
        let mut writer = JournalWriter::create_compressed(&path, "session-1").expect("create");
        append_many(&mut writer, 8);
        // Crash: never call finish or sync.
        std::mem::forget(writer);
    }

    let error = read_journal(&path).expect_err("a crashed journal must not read as complete");
    let message = error.to_string();
    assert!(
        message.contains("SessionEnd") || message.contains("incomplete"),
        "expected an incompleteness error, got: {message}"
    );
}

#[test]
fn a_truncated_journal_is_rejected() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl.gz");
    {
        let mut writer = JournalWriter::create_compressed(&path, "session-1").expect("create");
        append_many(&mut writer, 8);
        writer.finish("duration_complete").expect("finish");
    }
    let full = std::fs::read(&path).expect("read");
    let truncated_path = dir.path().join("truncated.jsonl.gz");
    std::fs::write(&truncated_path, &full[..full.len() - full.len() / 4]).expect("write");

    assert!(
        read_journal(&truncated_path).is_err(),
        "a truncated journal must be rejected, not read as a clean prefix"
    );
}

#[test]
fn a_cleanly_finished_journal_reads_completely() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl.gz");
    {
        let mut writer = JournalWriter::create_compressed(&path, "session-1").expect("create");
        append_many(&mut writer, 8);
        writer.finish("duration_complete").expect("finish");
    }

    let mut reader = JournalReader::open(&path).expect("open");
    let records = reader
        .by_ref()
        .collect::<Result<Vec<_>, _>>()
        .expect("read");
    assert!(reader.saw_session_end(), "the terminal marker must be seen");
    assert_eq!(records.len(), 9, "8 heartbeats plus the SessionEnd marker");
    assert_eq!(records.last().expect("record").sequence, 9);
    assert!(
        read_journal(&path).is_ok(),
        "a cleanly finished journal must read"
    );
}
