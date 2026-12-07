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

use polyweather_collector::journal::{
    read_journal, EventPayload, JournalOrder, JournalReader, JournalWriter, OrderedJournalReader,
};
use polyweather_collector::model::{Heartbeat, LifecycleEvent, LifecycleState};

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
    let last = records.last().expect("record");
    assert_eq!(last.sequence, 9);
    assert!(
        matches!(last.payload, EventPayload::SessionEnd(_)),
        "the final record must be the SessionEnd marker"
    );
    assert!(
        read_journal(&path).is_ok(),
        "a cleanly finished journal must read"
    );
}

#[test]
fn a_session_end_that_is_not_last_is_rejected() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("events-after-session-end.jsonl");
    {
        let mut writer = JournalWriter::create(&path, "session-1").expect("create");
        append_many(&mut writer, 8);
        writer.finish("duration_complete").expect("finish");
        writer
            .append(heartbeat(9), 1_009, 1_009, None, 1)
            .expect("the writer permits appending after finish");
    }

    let error = read_journal(&path)
        .expect_err("records after the terminal SessionEnd marker must be rejected");
    let message = error.to_string();
    assert!(
        message.contains("SessionEnd"),
        "the error must name the terminal marker, got: {message}"
    );
    assert!(
        message.contains("follow") || message.contains("after"),
        "the error must name records following the terminal marker, got: {message}"
    );
}

#[test]
fn ordered_reader_refuses_an_unverified_plain_journal_at_open() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("unverified.jsonl");
    {
        let mut writer = JournalWriter::create(&path, "session-1").expect("create");
        append_many(&mut writer, 8);
        writer.sync().expect("sync");
    }

    let error = match OrderedJournalReader::open(&path, JournalOrder::Receive, 100_000) {
        Ok(_) => {
            panic!("an unverified journal must fail during the cheap tail pre-pass, not at EOF")
        }
        Err(error) => error,
    };
    let message = error.to_string();
    assert!(
        message.contains("SessionEnd"),
        "the fail-fast error must name the missing terminal marker, got: {message}"
    );
}

#[test]
fn ordered_reader_refuses_an_unverified_multimember_gzip_journal_at_open() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("unverified-multimember.jsonl.gz");
    {
        let mut writer = JournalWriter::create_compressed(&path, "session-1").expect("create");
        append_many(&mut writer, 2_000);
        writer.sync().expect("sync");
    }

    let bytes = std::fs::read(&path).expect("read compressed journal");
    let gzip_members = bytes
        .windows(3)
        .filter(|window| *window == [0x1f, 0x8b, 0x08])
        .count();
    assert!(
        gzip_members >= 2,
        "test fixture must contain multiple gzip members, found {gzip_members}"
    );

    let error = match OrderedJournalReader::open(&path, JournalOrder::Receive, 100_000) {
        Ok(_) => panic!("the tail pre-pass must reject an unverified multi-member gzip journal"),
        Err(error) => error,
    };
    let message = error.to_string();
    assert!(
        message.contains("SessionEnd"),
        "the fail-fast error must name the missing terminal marker, got: {message}"
    );
}

#[test]
fn a_cleanly_finished_multimember_gzip_journal_reads_completely() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("finished-multimember.jsonl.gz");
    {
        let mut writer = JournalWriter::create_compressed(&path, "session-1").expect("create");
        append_many(&mut writer, 2_000);
        writer.finish("duration_complete").expect("finish");
    }

    let bytes = std::fs::read(&path).expect("read compressed journal");
    let gzip_members = bytes
        .windows(3)
        .filter(|window| *window == [0x1f, 0x8b, 0x08])
        .count();
    assert!(
        gzip_members >= 2,
        "test fixture must contain multiple gzip members, found {gzip_members}"
    );

    let records = OrderedJournalReader::open(&path, JournalOrder::Receive, 100_000)
        .expect("a cleanly finished journal must pass the tail pre-pass")
        .collect::<Result<Vec<_>, _>>()
        .expect("read ordered journal");
    assert_eq!(records.len(), 2_001, "2,000 heartbeats plus SessionEnd");
    assert!(
        matches!(
            records.last().expect("record").payload,
            EventPayload::SessionEnd(_)
        ),
        "the final ordered record must be the SessionEnd marker"
    );
}

#[test]
fn ordered_reader_refuses_a_reordering_wider_than_its_buffer() {
    // A bounded heap can only reorder inside its window. If the journal is
    // reordered by more than `max_buffer` records, the old reader emitted a
    // record that was *not* the global minimum: `next()` only re-checked the
    // records already in the heap, so it could not see a smaller key that was
    // still unread. That silently corrupted replay order with no error, so it
    // must become an explicit failure instead.
    let dir = tempfile::tempdir().expect("temp dir");
    let path = dir.path().join("wide-reorder.jsonl");
    let mut writer = JournalWriter::create(&path, "wide-reorder").expect("writer");

    // Descending receive times: the true global minimum (receive time 1) is
    // only readable after the buffer window of `max_buffer = 4` has already
    // drained, so a heap-local check cannot possibly see it in time.
    let received_times = [10_i64, 9, 8, 7, 6, 5, 4, 3, 2, 1];
    for received in received_times {
        writer
            .append(
                EventPayload::Lifecycle(LifecycleEvent {
                    condition_id: format!("c{received}"),
                    state: LifecycleState::Active,
                    exchange_ts_ms: received,
                    source: "test".to_string(),
                }),
                received,
                received,
                None,
                1,
            )
            .expect("append");
    }
    writer.finish("test").expect("finish");

    let outcome = OrderedJournalReader::open(&path, JournalOrder::Receive, 4)
        .expect("reader")
        .collect::<Result<Vec<_>, _>>();

    match outcome {
        Err(error) => {
            let message = error.to_string();
            assert!(
                message.contains("order") || message.contains("sequence"),
                "an out-of-order read must be an explicit ordering error, got: {message}"
            );
        }
        Ok(records) => {
            let times = records
                .iter()
                .map(|record| record.received_at_ms)
                .collect::<Vec<_>>();
            let mut sorted = times.clone();
            sorted.sort_unstable();
            assert_eq!(
                times, sorted,
                "ordered reader emitted a record that was not the global minimum: {times:?}"
            );
            panic!(
                "a reordering wider than max_buffer must be refused, not silently reordered: {times:?}"
            );
        }
    }
}

#[test]
fn a_finished_journal_records_the_pre_finish_buffer_and_is_still_complete() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("events.jsonl.gz");
    let mut writer = JournalWriter::create_compressed(&path, "session-1").expect("create");
    append_many(&mut writer, 8);
    // Small records stay under the gzip flush threshold, so finish() starts
    // with eight buffered records. It appends the marker into the same buffer
    // and then syncs everything; the marker value is diagnostic, not loss.
    writer.finish("test").expect("finish");

    let records = read_journal(&path).expect("a finished journal must read back");
    assert_eq!(records.len(), 9);
    match &records.last().expect("session end").payload {
        EventPayload::SessionEnd(end) => {
            assert_eq!(end.reason, "test");
            assert_eq!(end.acknowledged_records, 8);
            assert_eq!(end.unflushed_records, 8);
        }
        other => panic!("expected SessionEnd, got {other:?}"),
    }
}

#[test]
fn a_plain_journal_missing_its_final_newline_is_rejected() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("missing-final-newline.jsonl");
    {
        let mut writer = JournalWriter::create(&path, "session-newline").expect("create");
        append_many(&mut writer, 4);
        writer.finish("duration_complete").expect("finish");
    }
    let mut bytes = std::fs::read(&path).expect("read journal");
    assert_eq!(bytes.last(), Some(&b'\n'), "writer must terminate records");
    bytes.pop();
    std::fs::write(&path, bytes).expect("rewrite truncated tail");

    let error = read_journal(&path)
        .expect_err("a plain journal without its final record newline must fail closed");
    let message = error.to_string();
    assert!(
        message.contains("newline")
            || message.contains("incomplete")
            || message.contains("SessionEnd"),
        "the error must explain the truncated tail, got: {message}"
    );
}

#[test]
fn directory_sync_reports_a_missing_parent_instead_of_silently_succeeding() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("missing-parent").join("events.jsonl");
    let error = polyweather_collector::journal::sync_parent_dir(&path)
        .expect_err("a missing parent directory cannot be fsynced");
    assert!(!error.to_string().is_empty());
}

#[test]
fn newly_written_journals_declare_the_current_schema_version() {
    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("schema-v2.jsonl");
    {
        let mut writer = JournalWriter::create(&path, "schema-session").expect("create");
        append_many(&mut writer, 2);
        writer.finish("duration_complete").expect("finish");
    }
    let first = std::fs::read_to_string(&path)
        .expect("read")
        .lines()
        .next()
        .expect("first record")
        .to_string();
    let value: serde_json::Value = serde_json::from_str(&first).expect("json");
    assert_eq!(
        value["schema"], "polyweather.journal_record.v2",
        "new optional payload fields require a schema version old readers can reject before hashing"
    );
}

#[test]
fn the_reader_still_accepts_legacy_v1_journals() {
    use polyweather_collector::journal::{JournalRecord, SessionEnd};
    use sha2::{Digest, Sha256};

    let dir = tempfile::tempdir().expect("tempdir");
    let path = dir.path().join("legacy-v1.jsonl");
    let mut record = JournalRecord {
        schema: "polyweather.journal_record.v1".to_string(),
        session_id: "legacy".to_string(),
        sequence: 1,
        shard: None,
        generation: 0,
        received_at_ms: 1_000,
        exchange_ts_ms: 1_000,
        payload: EventPayload::SessionEnd(SessionEnd {
            reason: "duration_complete".to_string(),
            acknowledged_records: 0,
            unflushed_records: 0,
        }),
        prev_hash: None,
        record_hash: String::new(),
    };
    let mut canonical = record.clone();
    canonical.record_hash.clear();
    record.record_hash = hex::encode(Sha256::digest(
        serde_json::to_vec(&canonical).expect("canonical json"),
    ));
    std::fs::write(
        &path,
        format!("{}\n", serde_json::to_string(&record).expect("record json")),
    )
    .expect("write legacy record");

    let records = read_journal(&path).expect("legacy v1 must remain readable");
    assert_eq!(records.len(), 1);
    assert!(matches!(records[0].payload, EventPayload::SessionEnd(_)));
}
