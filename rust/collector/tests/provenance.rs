//! Every evidence report must name the binary that produced it.
//!
//! On 2026-12-04 15:56 the 24h finalizer ran `coverage
//! --allow-unverified-journal`, died, and left a 0-byte coverage report.
//! Nothing in the output recorded which binary produced the evidence, so the
//! failure was undiagnosable from the artifacts alone.
//!
//! The cause of that failure was never established, and it was *not* a binary
//! that predated the flag: the commit that was HEAD for that build already
//! wired `--allow-unverified-journal` as a global arg, and a rebuilt binary
//! honours it in both positions. These tests therefore pin only what is
//! actually owed to a reader: every report names the binary that produced it.
//!
//! These tests pin a `provenance` block on the coverage report, the replay
//! report and the portfolio simulation report, and pin that a scanned journal
//! records its real size while never recording a fabricated digest.

use polyweather_collector::execution::{simulate_records, ExecutionReport, SimulationSpec};
use polyweather_collector::journal::{read_journal, EventPayload, JournalWriter};
use polyweather_collector::membership::{MembershipJournal, MembershipReason};
use polyweather_collector::model::{
    BookSnapshot, FeeSchedule, Heartbeat, Level, MarketMetadata, OutcomeLeg, Side,
};
use polyweather_collector::provenance::Provenance;
use rust_decimal::Decimal;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::str::FromStr;

fn bin() -> Command {
    Command::new(env!("CARGO_BIN_EXE_polyweather-collector"))
}

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("valid decimal")
}

/// The coverage evaluator needs the shipped profile; resolve it from the crate
/// so the test does not depend on the process working directory.
fn profile() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../profiles/weather.toml")
        .canonicalize()
        .expect("profile path")
}

/// A minimal journal that deliberately has no SessionEnd marker, so the
/// coverage and replay commands only read it under `--allow-unverified-journal`.
fn unverified_journal(path: &Path) {
    let mut writer =
        JournalWriter::create_compressed(path, "session-provenance").expect("create writer");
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
    writer.sync().expect("sync");
}

fn market(condition: &str, token: &str) -> MarketMetadata {
    MarketMetadata {
        condition_id: condition.to_string(),
        event_slug: "weather-event".to_string(),
        slug: "highest-temperature-test".to_string(),
        question: "Will the test pass?".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: Some(2_000_000),
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        fee_schedule: Some(FeeSchedule {
            rate: d("0.05"),
            exponent: 1,
            taker_only: true,
            rebate_rate: Some(d("0.25")),
            fees_enabled: true,
            source: "gamma".to_string(),
        }),
        outcomes: vec![
            OutcomeLeg {
                token_id: token.to_string(),
                outcome_index: 0,
                label: "YES".to_string(),
            },
            OutcomeLeg {
                token_id: format!("{token}-no"),
                outcome_index: 1,
                label: "NO".to_string(),
            },
        ],
        observed_at_ms: 100,
        source: "test".to_string(),
    }
}

fn snapshot(token: &str, ts: i64, seq: Option<u64>) -> BookSnapshot {
    BookSnapshot {
        token_id: token.to_string(),
        exchange_ts_ms: ts,
        sequence: seq,
        hash: Some(format!("hash-{ts}")),
        bids: vec![
            Level {
                price: d("0.40"),
                size: d("5"),
            },
            Level {
                price: d("0.39"),
                size: d("7"),
            },
        ],
        asks: vec![
            Level {
                price: d("0.45"),
                size: d("8"),
            },
            Level {
                price: d("0.46"),
                size: d("9"),
            },
        ],
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
    }
}

/// A closed journal that a portfolio simulation can actually run against: a
/// membership epoch plus a book snapshot for the simulated token.
fn simulation_journal(path: &Path) {
    let mut writer = JournalWriter::create(path, "session-provenance-sim").expect("create writer");
    let mut membership = MembershipJournal::new("session-provenance-sim", 100_000);
    let epoch = membership
        .append(
            100_000,
            None,
            None,
            MembershipReason::Startup,
            vec![market("c-provenance", "yes-token")],
        )
        .expect("membership")
        .expect("new epoch");
    writer
        .append(EventPayload::Membership(epoch), 100_000, 100_000, None, 1)
        .expect("membership");
    writer
        .append(
            EventPayload::BookSnapshot(snapshot("yes-token", 110_000, Some(1))),
            110_000,
            110_000,
            Some(0),
            1,
        )
        .expect("snapshot");
    writer.finish("test").expect("finish");
}

fn assert_provenance(provenance: &serde_json::Value, what: &str) {
    let binary_version = provenance
        .get("binary_version")
        .and_then(serde_json::Value::as_str)
        .unwrap_or_else(|| {
            panic!("{what} must record provenance.binary_version, got: {provenance}")
        });
    assert_eq!(
        binary_version,
        env!("CARGO_PKG_VERSION"),
        "{what} must record the crate version of the binary that produced it"
    );

    let git_sha = provenance
        .get("git_sha")
        .and_then(serde_json::Value::as_str)
        .unwrap_or_else(|| panic!("{what} must record provenance.git_sha, got: {provenance}"));
    assert!(
        !git_sha.is_empty(),
        "{what} must record a non-empty provenance.git_sha; \
         \"unknown\" is the honest value when git cannot answer"
    );
}

#[test]
fn coverage_report_records_the_producing_binary() {
    let dir = tempfile::tempdir().expect("tempdir");
    let journal = dir.path().join("events.jsonl.gz");
    unverified_journal(&journal);

    let output = bin()
        .args([
            "--allow-unverified-journal",
            "coverage",
            "--events",
            journal.to_str().expect("journal path"),
            "--profile",
            profile().to_str().expect("profile path"),
        ])
        .output()
        .expect("run coverage");
    assert!(
        output.status.success(),
        "coverage must succeed: {}",
        String::from_utf8_lossy(&output.stderr)
    );

    let report: serde_json::Value =
        serde_json::from_slice(&output.stdout).expect("coverage report must be JSON");
    assert_provenance(
        report
            .get("provenance")
            .expect("coverage report must carry a provenance object"),
        "coverage report",
    );
}

#[test]
fn replay_report_records_the_producing_binary() {
    let dir = tempfile::tempdir().expect("tempdir");
    let journal = dir.path().join("events.jsonl.gz");
    unverified_journal(&journal);

    let output = bin()
        .args([
            "--allow-unverified-journal",
            "replay",
            "--events",
            journal.to_str().expect("journal path"),
            "--clock",
            "receive",
        ])
        .output()
        .expect("run replay");
    assert!(
        output.status.success(),
        "replay must succeed: {}",
        String::from_utf8_lossy(&output.stderr)
    );

    let report: serde_json::Value =
        serde_json::from_slice(&output.stdout).expect("replay report must be JSON");
    assert_provenance(
        report
            .get("provenance")
            .expect("replay report must carry a provenance object"),
        "replay report",
    );
}

#[test]
fn portfolio_simulation_report_records_the_producing_binary() {
    let dir = tempfile::tempdir().expect("tempdir");
    let journal = dir.path().join("events.jsonl");
    simulation_journal(&journal);
    let records = read_journal(&journal).expect("read journal");

    let report: ExecutionReport = simulate_records(SimulationSpec {
        records: &records,
        token_id: "yes-token",
        side: Side::Buy,
        price: d("0.40"),
        size: d("5"),
        participation: d("1"),
        latency_ms: 0,
        entry_at_ms: None,
    })
    .expect("simulate a real journal");

    let value = serde_json::to_value(&report).expect("serialize report");
    assert_provenance(
        value
            .get("provenance")
            .expect("portfolio report must carry a provenance object"),
        "portfolio report",
    );
}

#[test]
fn the_producing_binary_is_never_recorded_as_an_empty_string() {
    // `git_sha` degrades to "unknown" when git cannot answer or the tree is
    // dirty. It must never be blank, because a blank field is indistinguishable
    // from a field that was never written.
    let provenance = Provenance::current();
    assert_eq!(provenance.binary_version, env!("CARGO_PKG_VERSION"));
    assert!(
        !provenance.git_sha.is_empty(),
        "git_sha must never be empty, got: {:?}",
        provenance.git_sha
    );
    assert!(
        !provenance.git_sha.contains(char::is_whitespace),
        "git_sha must be a single token, got: {:?}",
        provenance.git_sha
    );
}

#[test]
fn a_scanned_journal_records_its_size_and_never_a_fake_hash() {
    // `journal_sha256` is deliberately not computed on the hot path: the
    // production journal is 24.7 GB and the coverage scan already takes ~21
    // minutes. It must therefore be absent, never a placeholder.
    let dir = tempfile::tempdir().expect("tempdir");
    let journal = dir.path().join("events.jsonl.gz");
    unverified_journal(&journal);

    let provenance = Provenance::for_journal(&journal);
    assert_eq!(
        provenance.journal_bytes,
        Some(std::fs::metadata(&journal).expect("metadata").len()),
        "journal_bytes must be the real on-disk size"
    );
    assert!(
        provenance.journal_sha256.is_none(),
        "journal_sha256 must be omitted rather than faked when it is not computed"
    );
}
