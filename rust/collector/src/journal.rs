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

const JOURNAL_SCHEMA: &str = "polyweather.journal_record.v1";

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "type", content = "data", rename_all = "snake_case")]
pub enum EventPayload {
    Membership(MembershipEpoch),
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
    Heartbeat(crate::model::Heartbeat),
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
    session_id: String,
    sequence: u64,
    logical_bytes: u64,
    last_hash: Option<String>,
}

const GZIP_FLUSH_BYTES: usize = 256 * 1024;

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
        Ok(Self {
            sink,
            session_id: session_id.to_string(),
            sequence: 0,
            logical_bytes: 0,
            last_hash: None,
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
                if pending.len() >= GZIP_FLUSH_BYTES {
                    flush_gzip_pending(file, pending)?;
                }
            }
        }
        self.logical_bytes = self.logical_bytes.saturating_add(line.len() as u64 + 1);
        self.sequence = sequence;
        self.last_hash = Some(record.record_hash.clone());
        Ok(record)
    }

    pub fn sync(&mut self) -> Result<(), JournalError> {
        match &mut self.sink {
            JournalSink::Plain(file) => file
                .sync_data()
                .map_err(|error| JournalError::Io(error.to_string())),
            JournalSink::Gzip { file, pending } => {
                flush_gzip_pending(file, pending)?;
                file.sync_data()
                    .map_err(|error| JournalError::Io(error.to_string()))
            }
        }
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
}

pub struct JournalReader {
    reader: Box<dyn BufRead>,
    expected_sequence: u64,
    previous_hash: Option<String>,
    line_number: usize,
    logical_bytes: u64,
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
            expected_sequence: 1,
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
            self.line_number += 1;
            self.logical_bytes = self.logical_bytes.saturating_add(read as u64);
            if line.trim().is_empty() {
                continue;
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
            if record.schema != JOURNAL_SCHEMA {
                return Some(Err(JournalError::Json(format!(
                    "line {}: unsupported schema {}",
                    self.line_number, record.schema
                ))));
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
            self.previous_hash = Some(record.record_hash.clone());
            self.expected_sequence += 1;
            return Some(Ok(record));
        }
    }
}

pub fn read_journal(path: &Path) -> Result<Vec<JournalRecord>, JournalError> {
    JournalReader::open(path)?.collect()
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
    max_seen_key: Option<i64>,
    eof: bool,
}

impl OrderedJournalReader {
    pub fn logical_bytes(&self) -> u64 {
        self.reader.logical_bytes()
    }

    pub fn open(path: &Path, order: JournalOrder, max_buffer: usize) -> Result<Self, JournalError> {
        Ok(Self {
            reader: JournalReader::open(path)?,
            heap: BinaryHeap::new(),
            order,
            max_buffer: max_buffer.max(1),
            max_seen_key: None,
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

    fn fill(&mut self) -> Result<(), JournalError> {
        while !self.eof && self.heap.len() < self.max_buffer {
            match self.reader.next() {
                Some(Ok(record)) => {
                    let key = self.key(&record);
                    self.max_seen_key = Some(
                        self.max_seen_key
                            .map_or(key.0, |current| current.max(key.0)),
                    );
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
}

impl Iterator for OrderedJournalReader {
    type Item = Result<JournalRecord, JournalError>;

    fn next(&mut self) -> Option<Self::Item> {
        if self.heap.is_empty() && self.eof {
            return None;
        }
        if let Err(error) = self.fill() {
            return Some(Err(error));
        }
        if self.heap.is_empty() {
            return None;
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
