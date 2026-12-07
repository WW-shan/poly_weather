use crate::membership::MembershipEpoch;
use crate::model::{
    BookDelta, BookSnapshot, Gap, LifecycleEvent, MarketMetadata, PublicTrade, Reconnect,
    SettlementEvent, TickSizeChange, TimestampMs,
};
use flate2::read::MultiGzDecoder;
use flate2::write::GzEncoder;
use flate2::Compression;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::cmp::Ordering as CmpOrdering;
use std::collections::BinaryHeap;
use std::fs::{File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Seek, SeekFrom, Write};
use std::path::Path;
use thiserror::Error;

const JOURNAL_SCHEMA: &str = "polyweather.journal_record.v2";
const LEGACY_JOURNAL_SCHEMA: &str = "polyweather.journal_record.v1";

fn is_supported_journal_schema(schema: &str) -> bool {
    matches!(schema, JOURNAL_SCHEMA | LEGACY_JOURNAL_SCHEMA)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "type", content = "data", rename_all = "snake_case")]
pub enum EventPayload {
    Membership(MembershipEpoch),
    CatalogPoll(crate::model::CatalogPollEvent),
    MarketMetadata(MarketMetadata),
    BookSnapshot(BookSnapshot),
    BookDelta(BookDelta),
    TickSizeChange(TickSizeChange),
    PublicTrade(PublicTrade),
    Lifecycle(LifecycleEvent),
    Settlement(SettlementEvent),
    TradeSweep(crate::model::TradeSweepEvent),
    Gap(Gap),
    Reconnect(Reconnect),
    RestRepair(crate::model::RestRepair),
    ShardRebalance(crate::model::ShardRebalance),
    Heartbeat(crate::model::Heartbeat),
    /// Explicit terminal marker. A journal without one was never closed
    /// cleanly, so a truncated or crashed journal can never be mistaken for a
    /// complete one.
    SessionEnd(SessionEnd),
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SessionEnd {
    pub reason: String,
    /// Records acknowledged before this marker (the marker itself is not
    /// included).
    pub acknowledged_records: u64,
    /// Gzip-buffer depth at the moment `finish()` began. Those records are
    /// flushed by the same `finish()` call that writes this marker; the value
    /// is diagnostic, not a count of lost records. A journal is complete only
    /// because this marker exists and the hash chain verifies, not because
    /// this number is zero.
    pub unflushed_records: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct JournalRecord {
    pub schema: String,
    pub session_id: String,
    pub sequence: u64,
    pub shard: Option<u32>,
    pub generation: u64,
    pub received_at_ms: TimestampMs,
    pub exchange_ts_ms: TimestampMs,
    pub payload: EventPayload,
    pub prev_hash: Option<String>,
    pub record_hash: String,
}

#[derive(Debug)]
enum JournalSink {
    Plain(File),
    Gzip { file: File, pending: Vec<u8> },
}

#[derive(Debug)]
pub struct JournalWriter {
    sink: JournalSink,
    path: std::path::PathBuf,
    session_id: String,
    sequence: u64,
    logical_bytes: u64,
    last_hash: Option<String>,
    /// Records acknowledged by `append` that are still buffered in memory.
    /// A crash loses exactly this many, so it must be visible rather than
    /// silently folded into `sequence` and `logical_bytes`.
    unflushed_records: u64,
    /// Timestamps of the last appended record, used to place the terminal
    /// marker after every real record in both replay clocks.
    last_received_at_ms: TimestampMs,
    last_exchange_ts_ms: TimestampMs,
}

const GZIP_FLUSH_BYTES: usize = 256 * 1024;
/// A few compressed members fit comfortably in this window. The real pilot
/// writes ~41 KiB compressed members, so checking the final record costs a
/// small tail read instead of scanning the full 24.7 GiB journal.
const JOURNAL_TAIL_PREPASS_BYTES: u64 = 512 * 1024;
const JOURNAL_TAIL_DECODE_LIMIT: u64 = 2 * 1024 * 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct TailInspection {
    final_is_session_end: bool,
    records_after_session_end: bool,
}

/// When set, a journal without a `SessionEnd` marker is read anyway and the
/// caller is expected to label the result unverified. This exists only so
/// journals written before the marker existed remain analyzable; it must never
/// be the default, because an unclosed journal cannot be distinguished from a
/// truncated one.
static ALLOW_UNVERIFIED_JOURNAL: std::sync::atomic::AtomicBool =
    std::sync::atomic::AtomicBool::new(false);

pub fn set_allow_unverified_journal(allow: bool) {
    ALLOW_UNVERIFIED_JOURNAL.store(allow, std::sync::atomic::Ordering::SeqCst);
}

pub fn allow_unverified_journal() -> bool {
    ALLOW_UNVERIFIED_JOURNAL.load(std::sync::atomic::Ordering::SeqCst)
}

/// Inspect only the final journal bytes for a terminal marker.
///
/// This is deliberately a one-sided check: it returns `Some` only when the
/// tail is complete and internally parseable enough to prove what the final
/// record is. Any boundary, compression, UTF-8, JSON or hash ambiguity returns
/// `None`, causing the caller to fall back to the existing full scan. A false
/// incomplete verdict is worse than paying for that scan.
fn inspect_journal_tail(path: &Path) -> Option<TailInspection> {
    let mut file = File::open(path).ok()?;
    let length = file.metadata().ok()?.len();
    if length == 0 {
        return None;
    }
    let mut magic = [0u8; 2];
    let is_gzip = file.read_exact(&mut magic).is_ok() && magic == [0x1f, 0x8b];
    let start = length.saturating_sub(JOURNAL_TAIL_PREPASS_BYTES);
    file.seek(SeekFrom::Start(start)).ok()?;
    let mut tail = Vec::new();
    file.read_to_end(&mut tail).ok()?;
    if tail.len() as u64 != length - start {
        return None;
    }
    if is_gzip {
        inspect_gzip_tail(&tail)
    } else {
        inspect_plain_tail(&tail, start)
    }
}

fn inspect_plain_tail(tail: &[u8], file_offset: u64) -> Option<TailInspection> {
    if file_offset == 0 {
        return inspect_complete_tail(tail);
    }
    // The window usually starts in the middle of a JSON line. Only lines that
    // begin after that first newline are complete records.
    let first_newline = tail.iter().position(|byte| *byte == b'\n')?;
    inspect_complete_tail(&tail[first_newline + 1..])
}

fn inspect_gzip_tail(tail: &[u8]) -> Option<TailInspection> {
    // Try candidate member boundaries from oldest to newest. Starting at the
    // earliest valid boundary preserves any earlier SessionEnd in the window,
    // while the newest boundary is still enough when the window begins inside
    // an older member.
    for start in 0..tail.len().saturating_sub(2) {
        if tail[start..].starts_with(&[0x1f, 0x8b, 0x08]) {
            let decoder = MultiGzDecoder::new(&tail[start..]);
            let mut decoded = Vec::new();
            let mut limited = decoder.take(JOURNAL_TAIL_DECODE_LIMIT);
            if limited.read_to_end(&mut decoded).is_err() {
                continue;
            }
            if decoded.len() as u64 >= JOURNAL_TAIL_DECODE_LIMIT {
                continue;
            }
            if let Some(inspection) = inspect_complete_tail(&decoded) {
                return Some(inspection);
            }
        }
    }
    None
}

fn check_terminal_marker_tail(path: &Path) -> Result<(), JournalError> {
    if allow_unverified_journal() {
        return Ok(());
    }
    let Some(inspection) = inspect_journal_tail(path) else {
        return Ok(());
    };
    if inspection.records_after_session_end {
        return Err(JournalError::Sequence(format!(
            "journal {}: records follow the terminal SessionEnd marker",
            path.display()
        )));
    }
    if !inspection.final_is_session_end {
        return Err(JournalError::Incomplete(format!(
            "journal {} does not end with a SessionEnd marker; it was interrupted, truncated, or malformed",
            path.display()
        )));
    }
    Ok(())
}

fn inspect_complete_tail(bytes: &[u8]) -> Option<TailInspection> {
    if !bytes.ends_with(b"\n") {
        return None;
    }
    let text = std::str::from_utf8(bytes).ok()?;
    let mut previous: Option<JournalRecord> = None;
    let mut records = 0usize;
    let mut saw_session_end = false;
    let mut records_after_session_end = false;
    let mut final_is_session_end = false;

    for line in text.split_terminator('\n') {
        if line.trim().is_empty() {
            continue;
        }
        let record: JournalRecord = serde_json::from_str(line).ok()?;
        if !is_supported_journal_schema(&record.schema) {
            return None;
        }
        if let Some(previous) = previous.as_ref() {
            if record.sequence != previous.sequence.saturating_add(1) {
                return None;
            }
            if record.prev_hash.as_deref() != Some(previous.record_hash.as_str()) {
                return None;
            }
        }
        if record_hash(&record).ok()? != record.record_hash {
            return None;
        }

        if saw_session_end {
            records_after_session_end = true;
        }
        final_is_session_end = matches!(record.payload, EventPayload::SessionEnd(_));
        if final_is_session_end {
            saw_session_end = true;
        }
        previous = Some(record);
        records += 1;
    }

    if records == 0 {
        return None;
    }
    Some(TailInspection {
        final_is_session_end,
        records_after_session_end,
    })
}

/// Fsync the directory containing `path` on Unix.
///
/// A missing or unreadable parent is an error: silently treating a failed
/// directory fsync as success leaves the journal's directory entry vulnerable
/// to power loss even after `finish()` has synced the file bytes.
pub fn sync_parent_dir(path: &Path) -> std::io::Result<()> {
    #[cfg(unix)]
    {
        let parent = path
            .parent()
            .filter(|parent| !parent.as_os_str().is_empty())
            .unwrap_or_else(|| Path::new("."));
        let dir = File::open(parent)?;
        dir.sync_all()?;
    }
    Ok(())
}

#[derive(Debug, Error)]
pub enum JournalError {
    #[error("journal io error: {0}")]
    Io(String),
    #[error("journal json error: {0}")]
    Json(String),
    #[error("journal sequence error: {0}")]
    Sequence(String),
    #[error("journal hash error: {0}")]
    Hash(String),
    #[error("journal is incomplete: {0}")]
    Incomplete(String),
}

impl JournalWriter {
    pub fn create(path: &Path, session_id: &str) -> Result<Self, JournalError> {
        Self::create_with_sink(path, session_id, false)
    }

    pub fn create_compressed(path: &Path, session_id: &str) -> Result<Self, JournalError> {
        Self::create_with_sink(path, session_id, true)
    }

    fn create_with_sink(
        path: &Path,
        session_id: &str,
        compressed: bool,
    ) -> Result<Self, JournalError> {
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent).map_err(|error| JournalError::Io(error.to_string()))?;
        }
        let file = OpenOptions::new()
            .create(true)
            .truncate(true)
            .write(true)
            .open(path)
            .map_err(|error| JournalError::Io(error.to_string()))?;
        let sink = if compressed {
            JournalSink::Gzip {
                file,
                pending: Vec::with_capacity(GZIP_FLUSH_BYTES),
            }
        } else {
            JournalSink::Plain(file)
        };
        sync_parent_dir(path).map_err(|error| JournalError::Io(error.to_string()))?;
        Ok(Self {
            sink,
            path: path.to_path_buf(),
            session_id: session_id.to_string(),
            sequence: 0,
            logical_bytes: 0,
            last_hash: None,
            unflushed_records: 0,
            last_received_at_ms: 0,
            last_exchange_ts_ms: 0,
        })
    }

    pub fn append(
        &mut self,
        payload: EventPayload,
        received_at_ms: TimestampMs,
        exchange_ts_ms: TimestampMs,
        shard: Option<u32>,
        generation: u64,
    ) -> Result<JournalRecord, JournalError> {
        let sequence = self.sequence + 1;
        let mut record = JournalRecord {
            schema: JOURNAL_SCHEMA.to_string(),
            session_id: self.session_id.clone(),
            sequence,
            shard,
            generation,
            received_at_ms,
            exchange_ts_ms,
            payload,
            prev_hash: self.last_hash.clone(),
            record_hash: String::new(),
        };
        record.record_hash = record_hash(&record)?;
        let line = serde_json::to_string(&record)
            .map_err(|error| JournalError::Json(error.to_string()))?;
        match &mut self.sink {
            JournalSink::Plain(file) => {
                file.write_all(line.as_bytes())
                    .and_then(|_| file.write_all(b"\n"))
                    .map_err(|error| JournalError::Io(error.to_string()))?;
                file.flush()
                    .map_err(|error| JournalError::Io(error.to_string()))?;
            }
            JournalSink::Gzip { file, pending } => {
                pending.extend_from_slice(line.as_bytes());
                pending.push(b'\n');
                self.unflushed_records += 1;
                if pending.len() >= GZIP_FLUSH_BYTES {
                    flush_gzip_pending(file, pending)?;
                    self.unflushed_records = 0;
                }
            }
        }
        self.logical_bytes = self.logical_bytes.saturating_add(line.len() as u64 + 1);
        self.sequence = sequence;
        self.last_hash = Some(record.record_hash.clone());
        self.last_received_at_ms = self.last_received_at_ms.max(received_at_ms);
        self.last_exchange_ts_ms = self.last_exchange_ts_ms.max(exchange_ts_ms);
        Ok(record)
    }

    pub fn sync(&mut self) -> Result<(), JournalError> {
        match &mut self.sink {
            JournalSink::Plain(file) => file
                .sync_data()
                .map_err(|error| JournalError::Io(error.to_string())),
            JournalSink::Gzip { file, pending } => {
                flush_gzip_pending(file, pending)?;
                self.unflushed_records = 0;
                file.sync_data()
                    .map_err(|error| JournalError::Io(error.to_string()))
            }
        }
    }

    /// Durably append the terminal marker and flush everything.
    ///
    /// After this returns, the journal bytes end with a `SessionEnd` record and
    /// the file data is synced. The containing directory is also synced on a
    /// best-effort basis. A journal that lacks the marker was interrupted.
    pub fn finish(&mut self, reason: &str) -> Result<(), JournalError> {
        let acknowledged = self.sequence;
        let unflushed = self.unflushed_records;
        // Place the marker at the latest observed time in both clocks so it
        // always sorts after every real record during ordered replay.
        self.append(
            EventPayload::SessionEnd(SessionEnd {
                reason: reason.to_string(),
                acknowledged_records: acknowledged,
                unflushed_records: unflushed,
            }),
            self.last_received_at_ms,
            self.last_exchange_ts_ms,
            None,
            0,
        )?;
        self.sync()?;
        sync_parent_dir(&self.path).map_err(|error| JournalError::Io(error.to_string()))?;
        Ok(())
    }

    pub fn sequence(&self) -> u64 {
        self.sequence
    }

    pub fn logical_bytes(&self) -> u64 {
        self.logical_bytes
    }

    pub fn last_hash(&self) -> Option<&str> {
        self.last_hash.as_deref()
    }

    /// Number of acknowledged records not yet durable on disk.
    pub fn unflushed_records(&self) -> u64 {
        self.unflushed_records
    }

    /// Total acknowledged records, durable or not.
    pub fn acknowledged_records(&self) -> u64 {
        self.sequence
    }
}

pub struct JournalReader {
    reader: Box<dyn BufRead>,
    session_id: Option<String>,
    expected_sequence: u64,
    previous_hash: Option<String>,
    line_number: usize,
    logical_bytes: u64,
    saw_session_end: bool,
}

impl JournalReader {
    pub fn open(path: &Path) -> Result<Self, JournalError> {
        let mut file = File::open(path).map_err(|error| JournalError::Io(error.to_string()))?;
        let mut magic = [0u8; 2];
        let is_gzip = file.read_exact(&mut magic).is_ok() && magic == [0x1f, 0x8b];
        file.seek(SeekFrom::Start(0))
            .map_err(|error| JournalError::Io(error.to_string()))?;
        let reader: Box<dyn BufRead> = if is_gzip {
            Box::new(BufReader::new(MultiGzDecoder::new(file)))
        } else {
            Box::new(BufReader::new(file))
        };
        Ok(Self {
            reader,
            session_id: None,
            expected_sequence: 1,
            saw_session_end: false,
            previous_hash: None,
            line_number: 0,
            logical_bytes: 0,
        })
    }
}

impl JournalReader {
    pub fn logical_bytes(&self) -> u64 {
        self.logical_bytes
    }

    /// True when the journal ended with an explicit `SessionEnd` marker.
    pub fn saw_session_end(&self) -> bool {
        self.saw_session_end
    }
}

impl Iterator for JournalReader {
    type Item = Result<JournalRecord, JournalError>;

    fn next(&mut self) -> Option<Self::Item> {
        loop {
            let mut line = String::new();
            let read = match self.reader.read_line(&mut line) {
                Ok(read) => read,
                Err(error) => return Some(Err(JournalError::Io(error.to_string()))),
            };
            if read == 0 {
                return None;
            }
            if !line.ends_with('\n') {
                self.line_number += 1;
                return Some(Err(JournalError::Incomplete(format!(
                    "line {}: journal record is not newline-terminated; the file tail is truncated",
                    self.line_number
                ))));
            }
            self.line_number += 1;
            self.logical_bytes = self.logical_bytes.saturating_add(read as u64);
            if line.trim().is_empty() {
                continue;
            }
            if self.saw_session_end {
                return Some(Err(JournalError::Sequence(format!(
                    "line {}: records follow the terminal SessionEnd marker",
                    self.line_number
                ))));
            }
            let record: JournalRecord = match serde_json::from_str(&line) {
                Ok(record) => record,
                Err(error) => {
                    return Some(Err(JournalError::Json(format!(
                        "line {}: {error}",
                        self.line_number
                    ))))
                }
            };
            if !is_supported_journal_schema(&record.schema) {
                return Some(Err(JournalError::Json(format!(
                    "line {}: unsupported schema {}",
                    self.line_number, record.schema
                ))));
            }
            match &self.session_id {
                Some(expected) if *expected != record.session_id => {
                    return Some(Err(JournalError::Sequence(format!(
                        "line {}: expected session {expected}, got {}",
                        self.line_number, record.session_id
                    ))));
                }
                None => self.session_id = Some(record.session_id.clone()),
                Some(_) => {}
            }
            if record.sequence != self.expected_sequence {
                return Some(Err(JournalError::Sequence(format!(
                    "line {}: expected sequence {}, got {}",
                    self.line_number, self.expected_sequence, record.sequence
                ))));
            }
            if record.prev_hash != self.previous_hash {
                return Some(Err(JournalError::Hash(format!(
                    "line {}: prev_hash does not match prior record",
                    self.line_number
                ))));
            }
            let expected_hash = match record_hash(&record) {
                Ok(hash) => hash,
                Err(error) => return Some(Err(error)),
            };
            if record.record_hash != expected_hash {
                return Some(Err(JournalError::Hash(format!(
                    "line {}: record hash mismatch",
                    self.line_number
                ))));
            }
            if matches!(record.payload, EventPayload::SessionEnd(_)) {
                self.saw_session_end = true;
            }
            self.previous_hash = Some(record.record_hash.clone());
            self.expected_sequence += 1;
            return Some(Ok(record));
        }
    }
}

/// Read one journal file. `require_terminal` is true for a complete
/// standalone journal and false for a non-final segment whose terminal marker
/// lives in the next file. The latter still validates sequence, session and
/// hash-chain continuity within the segment; the caller validates across
/// segment boundaries.
pub fn read_journal_part(
    path: &Path,
    require_terminal: bool,
) -> Result<Vec<JournalRecord>, JournalError> {
    if require_terminal {
        check_terminal_marker_tail(path)?;
    }
    let mut reader = JournalReader::open(path)?;
    let records = reader.by_ref().collect::<Result<Vec<_>, _>>()?;
    if require_terminal && !reader.saw_session_end() && !allow_unverified_journal() {
        return Err(JournalError::Incomplete(format!(
            "journal {} has no SessionEnd marker; it was interrupted or truncated",
            path.display()
        )));
    }
    Ok(records)
}

pub fn read_journal(path: &Path) -> Result<Vec<JournalRecord>, JournalError> {
    read_journal_part(path, true)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum JournalOrder {
    Receive,
    Exchange,
}

#[derive(Debug)]
struct HeapRecord {
    key: (i64, u64),
    record: JournalRecord,
}

impl PartialEq for HeapRecord {
    fn eq(&self, other: &Self) -> bool {
        self.key == other.key
    }
}

impl Eq for HeapRecord {}

impl PartialOrd for HeapRecord {
    fn partial_cmp(&self, other: &Self) -> Option<CmpOrdering> {
        Some(self.cmp(other))
    }
}

impl Ord for HeapRecord {
    fn cmp(&self, other: &Self) -> CmpOrdering {
        other.key.cmp(&self.key)
    }
}

pub struct OrderedJournalReader {
    reader: JournalReader,
    heap: BinaryHeap<HeapRecord>,
    order: JournalOrder,
    max_buffer: usize,
    /// Highest key already handed to the caller. A later record that sorts
    /// before it proves the journal is reordered by more than `max_buffer`
    /// records, which a bounded heap can never repair. The reader must then
    /// fail instead of emitting a record that is not the global minimum.
    last_emitted_key: Option<(i64, u64)>,
    /// Sticky ordering violation: once corruption is observed the reader stays
    /// failed so a caller cannot resume past it and keep the bad prefix.
    order_violation: Option<String>,
    eof: bool,
}

impl OrderedJournalReader {
    pub fn logical_bytes(&self) -> u64 {
        self.reader.logical_bytes()
    }

    pub fn open(path: &Path, order: JournalOrder, max_buffer: usize) -> Result<Self, JournalError> {
        check_terminal_marker_tail(path)?;
        Ok(Self {
            reader: JournalReader::open(path)?,
            heap: BinaryHeap::new(),
            order,
            max_buffer: max_buffer.max(1),
            last_emitted_key: None,
            order_violation: None,
            eof: false,
        })
    }

    fn key(&self, record: &JournalRecord) -> (i64, u64) {
        let time = match self.order {
            JournalOrder::Receive => record.received_at_ms,
            JournalOrder::Exchange => record.exchange_ts_ms,
        };
        (time, record.sequence)
    }

    /// At end of stream, prove the journal was closed cleanly. Without the
    /// terminal marker an interrupted or truncated journal would be consumed
    /// as if it were a shorter complete one, and coverage or readiness could
    /// pass on a journal that is missing its tail.
    fn completeness(&self) -> Option<Result<JournalRecord, JournalError>> {
        if self.reader.saw_session_end() || allow_unverified_journal() {
            None
        } else {
            Some(Err(JournalError::Incomplete(
                "journal has no SessionEnd marker; it was interrupted or truncated".to_string(),
            )))
        }
    }

    fn fill(&mut self) -> Result<(), JournalError> {
        while !self.eof && self.heap.len() < self.max_buffer {
            match self.reader.next() {
                Some(Ok(record)) => {
                    let key = self.key(&record);
                    if let Some(last) = self.last_emitted_key {
                        if key < last {
                            return Err(self.violation(key, last));
                        }
                    }
                    self.heap.push(HeapRecord { key, record });
                }
                Some(Err(error)) => {
                    self.eof = true;
                    return Err(error);
                }
                None => {
                    self.eof = true;
                    break;
                }
            }
        }
        Ok(())
    }

    /// Record and return an ordering violation. The bounded heap window was
    /// exceeded, so the reader can no longer prove it emits the global
    /// minimum; every later call keeps failing.
    fn violation(&mut self, key: (i64, u64), last: (i64, u64)) -> JournalError {
        let message = format!(
            "ordered read window exceeded: record {key:?} sorts before already emitted {last:?} \
             with max_buffer={}; the journal is reordered wider than this reader can repair",
            self.max_buffer
        );
        self.order_violation = Some(message.clone());
        JournalError::Sequence(message)
    }
}

impl Iterator for OrderedJournalReader {
    type Item = Result<JournalRecord, JournalError>;

    fn next(&mut self) -> Option<Self::Item> {
        if let Some(message) = self.order_violation.clone() {
            return Some(Err(JournalError::Sequence(message)));
        }
        if self.heap.is_empty() && self.eof {
            return self.completeness();
        }
        if let Err(error) = self.fill() {
            return Some(Err(error));
        }
        if self.heap.is_empty() {
            return self.completeness();
        }
        let mut item = self.heap.pop().expect("heap is non-empty");
        // Keep the smallest record stable by `(time, sequence)`. A bounded
        // buffer is enough for the sub-second lock/network reordering observed
        // in the collector while avoiding an unbounded in-memory sort.
        while let Some(next) = self.heap.peek() {
            if next.key < item.key {
                let replacement = self.heap.pop().expect("heap is non-empty");
                self.heap.push(item);
                item = replacement;
            } else {
                break;
            }
        }
        if let Some(last) = self.last_emitted_key {
            if item.key < last {
                return Some(Err(self.violation(item.key, last)));
            }
        }
        self.last_emitted_key = Some(item.key);
        Some(Ok(item.record))
    }
}

fn flush_gzip_pending(file: &mut File, pending: &mut Vec<u8>) -> Result<(), JournalError> {
    if pending.is_empty() {
        return Ok(());
    }
    let mut encoder = GzEncoder::new(Vec::new(), Compression::best());
    encoder
        .write_all(pending)
        .map_err(|error| JournalError::Io(error.to_string()))?;
    let compressed = encoder
        .finish()
        .map_err(|error| JournalError::Io(error.to_string()))?;
    file.write_all(&compressed)
        .map_err(|error| JournalError::Io(error.to_string()))?;
    file.flush()
        .map_err(|error| JournalError::Io(error.to_string()))?;
    file.sync_data()
        .map_err(|error| JournalError::Io(error.to_string()))?;
    pending.clear();
    Ok(())
}

fn record_hash(record: &JournalRecord) -> Result<String, JournalError> {
    let mut canonical = record.clone();
    canonical.record_hash.clear();
    let bytes =
        serde_json::to_vec(&canonical).map_err(|error| JournalError::Json(error.to_string()))?;
    Ok(hex::encode(Sha256::digest(bytes)))
}
