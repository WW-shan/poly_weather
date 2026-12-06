//! Which binary produced this evidence.
//!
//! Every evidence report carries this block so a reader can tell which binary
//! produced the artifacts. On 2026-12-04 15:56 a finalizer ran `coverage
//! --allow-unverified-journal`, died, and left a 0-byte coverage report;
//! nothing in the output identified the producing binary, so the failure was
//! undiagnosable from the artifacts alone.
//!
//! The cause of that failure was never established. It was *not* a binary that
//! predated the flag: `cf6cf2a` (15:50:15, the commit that was HEAD for the
//! 15:56:45 build) already declared `--allow-unverified-journal` as a global
//! arg and set the process-global opt-in from it, and a probe of a rebuilt
//! binary against a truncated fixture honours the flag in both positions
//! (before and after the subcommand) while a run without it fails with the
//! same error string. What this block guarantees is the part that was
//! genuinely missing: the artifact now names its producer.
//!
//! `git_sha` is resolved at build time by `build.rs` and is the honest value
//! `unknown` whenever git could not answer or the working tree was dirty.

use serde::Serialize;
use std::path::Path;

/// Build identity of the binary that produced a report.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Provenance {
    /// Crate version of the binary that produced the report.
    pub binary_version: &'static str,
    /// Commit the binary was built from, or `"unknown"`. Never fabricated.
    pub git_sha: &'static str,
    /// SHA-256 of the executable currently producing this report. Hashing the
    /// running image (about 11 MB) binds evidence to the exact scanner bytes,
    /// which an embedded build-time SHA cannot do.
    pub binary_sha256: String,
    /// Size on disk of the scanned journal, when a single journal file was
    /// scanned. Cheap: one `stat`, no read.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub journal_bytes: Option<u64>,
    /// SHA-256 of the scanned journal.
    ///
    /// Deliberately never computed here. The production journal is 24.7 GB and
    /// a coverage scan already takes about 21 minutes; hashing it in the hot
    /// path would more than double the cost of every finalizer run. It is
    /// omitted rather than faked, so a reader can never mistake a placeholder
    /// for a verified digest. The finalizer scripts hash the journal
    /// separately and record it alongside the evidence.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub journal_sha256: Option<String>,
}

impl Provenance {
    /// Provenance for a report that is not tied to a single journal file.
    pub fn current() -> Self {
        Self {
            binary_version: env!("CARGO_PKG_VERSION"),
            git_sha: option_env!("POLYWEATHER_GIT_SHA").unwrap_or("unknown"),
            binary_sha256: current_binary_sha256(),
            journal_bytes: None,
            journal_sha256: None,
        }
    }

    /// Provenance for a report produced by scanning one journal file.
    ///
    /// The journal size is read from its metadata only. A journal that cannot
    /// be stat'd yields `None` rather than a guessed size.
    pub fn for_journal(path: &Path) -> Self {
        Self {
            journal_bytes: std::fs::metadata(path).ok().map(|meta| meta.len()),
            ..Self::current()
        }
    }

    /// Provenance for a report built from a set of journal files.
    ///
    /// Only a single readable file has a well-defined "scanned journal", so a
    /// multi-file or missing input records no journal facts at all.
    pub fn for_events(events: &[std::path::PathBuf]) -> Self {
        match events {
            [only] if only.is_file() => Self::for_journal(only),
            _ => Self::current(),
        }
    }
}

/// Read the session id from the first record of one journal.
///
/// Only the first record is read. The production journal can be tens of
/// gigabytes and a report must not need a full scan merely to learn which
/// session it describes. Any open, read, or validation failure is returned to
/// the caller instead of being replaced with a guessed id.
pub fn first_session_id(path: &Path) -> Result<String, crate::journal::JournalError> {
    let mut reader = crate::journal::JournalReader::open(path)?;
    match reader.next() {
        Some(Ok(record)) => Ok(record.session_id),
        Some(Err(error)) => Err(error),
        None => Err(crate::journal::JournalError::Incomplete(format!(
            "journal {} contains no records",
            path.display()
        ))),
    }
}

fn current_binary_sha256() -> String {
    use sha2::{Digest, Sha256};
    let Ok(path) = std::env::current_exe() else {
        return "unknown".to_string();
    };
    let Ok(bytes) = std::fs::read(path) else {
        return "unknown".to_string();
    };
    hex::encode(Sha256::digest(bytes))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn current_records_the_crate_version_and_a_non_empty_sha() {
        let provenance = Provenance::current();
        assert_eq!(provenance.binary_version, env!("CARGO_PKG_VERSION"));
        assert!(!provenance.git_sha.is_empty());
    }

    #[test]
    fn a_missing_journal_records_no_size() {
        let provenance = Provenance::for_journal(Path::new("/nonexistent/events.jsonl.gz"));
        assert_eq!(provenance.journal_bytes, None);
        assert_eq!(provenance.journal_sha256, None);
    }

    #[test]
    fn first_session_id_does_not_scan_past_the_first_record() {
        use crate::journal::{EventPayload, JournalWriter};
        use crate::model::Heartbeat;

        let dir = tempfile::tempdir().expect("tempdir");
        let path = dir.path().join("events.jsonl");
        let mut writer = JournalWriter::create(&path, "session-first-only").expect("writer");
        writer
            .append(
                EventPayload::Heartbeat(Heartbeat {
                    received_at_ms: 1_000,
                    registered_tokens: 0,
                    ready_tokens: 0,
                }),
                1_000,
                1_000,
                None,
                1,
            )
            .expect("append first record");
        writer.sync().expect("sync");
        // Append bytes that are not a valid journal record. A full read must
        // reject this file, but learning the session only needs record one.
        {
            use std::io::Write;
            let mut file = std::fs::OpenOptions::new()
                .append(true)
                .open(&path)
                .expect("open for corrupt tail");
            file.write_all(b"{not a journal record}\n")
                .expect("append corrupt tail");
        }

        assert_eq!(
            self::super::first_session_id(&path).expect("first session id"),
            "session-first-only"
        );
        assert!(
            crate::journal::read_journal(&path).is_err(),
            "the fixture must actually be corrupt after the first record"
        );
    }

    #[test]
    fn omitted_journal_facts_are_absent_from_json_not_null() {
        let value = serde_json::to_value(Provenance::current()).expect("serialize");
        let object = value.as_object().expect("object");
        assert!(object.contains_key("binary_version"));
        assert!(object.contains_key("git_sha"));
        assert!(
            !object.contains_key("journal_bytes"),
            "an absent journal size must be omitted, not serialized as null"
        );
        assert!(
            !object.contains_key("journal_sha256"),
            "an uncomputed digest must be omitted, not serialized as null"
        );
    }
}
