//! A coverage denominator must be attested, not asserted.

use std::process::Command;

fn bin() -> Command {
    Command::new(env!("CARGO_BIN_EXE_polyweather-collector"))
}

#[test]
fn a_bare_expected_trades_count_is_refused() {
    // `--expected-trades 1` used to be labelled an independent denominator and
    // made coverage pass unconditionally.
    let dir = tempfile::tempdir().expect("tempdir");
    let journal = dir.path().join("events.jsonl");
    std::fs::write(&journal, "").expect("write");
    let output = bin()
        .args([
            "coverage",
            "--events",
            journal.to_str().expect("path"),
            "--expected-trades",
            "1",
        ])
        .output()
        .expect("run");
    assert!(
        !output.status.success(),
        "a bare count must not be accepted as an independent denominator"
    );
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(
        stderr.contains("denominators"),
        "expected an attestation requirement, got: {stderr}"
    );
}

#[test]
fn an_attested_file_with_a_mismatched_count_is_refused() {
    let dir = tempfile::tempdir().expect("tempdir");
    let journal = dir.path().join("events.jsonl");
    std::fs::write(&journal, "").expect("write");
    let attested = dir.path().join("denominators.json");
    std::fs::write(
        &attested,
        serde_json::json!({
            "schema": "polyweather.attested_denominators.v1",
            "source": "polymarket data-api export",
            "source_sha256": "abc123",
            "observed_at_ms": 1_000,
            "expected_public_trades": 500,
            "lifecycle_closes": 10
        })
        .to_string(),
    )
    .expect("write");

    let output = bin()
        .args([
            "coverage",
            "--events",
            journal.to_str().expect("path"),
            "--expected-trades",
            "1",
            "--denominators",
            attested.to_str().expect("path"),
        ])
        .output()
        .expect("run");
    assert!(
        !output.status.success(),
        "a count that disagrees with the attestation must be refused"
    );
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(
        stderr.contains("does not match"),
        "expected a mismatch error, got: {stderr}"
    );
}

#[test]
fn an_attested_file_without_a_source_is_refused() {
    let dir = tempfile::tempdir().expect("tempdir");
    let journal = dir.path().join("events.jsonl");
    std::fs::write(&journal, "").expect("write");
    let attested = dir.path().join("denominators.json");
    std::fs::write(
        &attested,
        serde_json::json!({
            "schema": "polyweather.attested_denominators.v1",
            "source": "",
            "source_sha256": "",
            "observed_at_ms": 1_000,
            "expected_public_trades": 500,
            "lifecycle_closes": 10
        })
        .to_string(),
    )
    .expect("write");

    let output = bin()
        .args([
            "coverage",
            "--events",
            journal.to_str().expect("path"),
            "--denominators",
            attested.to_str().expect("path"),
        ])
        .output()
        .expect("run");
    assert!(
        !output.status.success(),
        "an attestation without a source must be refused"
    );
}
