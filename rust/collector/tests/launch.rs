use polyweather_collector::launch::{decide_launch, LaunchDecision};

fn reasons(values: &[&str]) -> Vec<String> {
    values.iter().map(|value| value.to_string()).collect()
}

#[test]
fn passing_pilot_starts_the_full_window() {
    assert_eq!(decide_launch(true, &[]), LaunchDecision::StartFull);
}

#[test]
fn a_failed_pilot_is_always_blocked() {
    for reasons in [
        reasons(&[
            "pilot duration 18000000ms is below 24h",
            "minimum leg ready fraction 0.99 is below 0.995",
        ]),
        reasons(&["replay gate failed"]),
        reasons(&[]),
    ] {
        assert_eq!(
            decide_launch(false, &reasons),
            LaunchDecision::BlockedPilotGate,
            "no current-source exception may turn a failed pilot into a launch"
        );
    }
}

use polyweather_collector::collector::{run_collector, CollectorOptions};
use std::path::{Path, PathBuf};
use std::process::Command;

fn bin() -> Command {
    Command::new(env!("CARGO_BIN_EXE_polyweather-collector"))
}

fn profile() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../profiles/weather.toml")
        .canonicalize()
        .expect("profile path")
}

fn passing_coverage_report(path: &Path) {
    std::fs::write(
        path,
        br#"{"schema":"polyweather.coverage_report.v1","journal_verified":true,"readiness":{"status":"DATA_COMPLETE","pilot_pass":true,"mm_pass":false,"reasons":[]}}"#,
    )
    .expect("write coverage report");
}

fn coverage_report(path: &Path, doc: &serde_json::Value) {
    std::fs::write(path, serde_json::to_vec(doc).expect("coverage json"))
        .expect("write coverage report");
}

#[test]
fn launch_decision_never_accepts_an_unverified_journal_even_if_the_report_claims_pilot_pass() {
    let dir = tempfile::tempdir().expect("tempdir");
    let coverage = dir.path().join("coverage.json");
    coverage_report(
        &coverage,
        &serde_json::json!({
            "schema": "polyweather.coverage_report.v1",
            "journal_verified": false,
            "readiness": {
                "status": "DATA_COMPLETE",
                "pilot_pass": true,
                "mm_pass": false,
                "reasons": ["journal has no terminal SessionEnd marker"]
            }
        }),
    );
    let out = dir.path().join("launch-decision.json");
    let output = bin()
        .args([
            "launch-decision",
            "--coverage",
            coverage.to_str().expect("coverage path"),
            "--out",
            out.to_str().expect("out path"),
        ])
        .output()
        .expect("run launch-decision");
    assert!(
        !output.status.success(),
        "an unverified journal must never authorize a seven-day launch"
    );
    let report: serde_json::Value =
        serde_json::from_slice(&std::fs::read(&out).expect("decision output"))
            .expect("decision JSON");
    assert_eq!(report.get("pilot_pass"), Some(&serde_json::json!(false)));
    assert_eq!(
        report.get("decision"),
        Some(&serde_json::json!("BLOCKED_PILOT_GATE"))
    );
}

#[test]
fn launch_decision_requires_a_passing_data_status_not_just_the_boolean() {
    let dir = tempfile::tempdir().expect("tempdir");
    let coverage = dir.path().join("coverage.json");
    coverage_report(
        &coverage,
        &serde_json::json!({
            "schema": "polyweather.coverage_report.v1",
            "journal_verified": true,
            "readiness": {
                "status": "DATA_INCOMPLETE",
                "pilot_pass": true,
                "mm_pass": false,
                "reasons": []
            }
        }),
    );
    let out = dir.path().join("launch-decision.json");
    let output = bin()
        .args([
            "launch-decision",
            "--coverage",
            coverage.to_str().expect("coverage path"),
            "--out",
            out.to_str().expect("out path"),
        ])
        .output()
        .expect("run launch-decision");
    assert!(
        !output.status.success(),
        "a contradictory pilot_pass=true under DATA_INCOMPLETE must fail closed"
    );
}

#[test]
fn launch_decision_refuses_to_overwrite_existing_evidence_without_opt_in() {
    let dir = tempfile::tempdir().expect("tempdir");
    let coverage = dir.path().join("coverage.json");
    passing_coverage_report(&coverage);
    let out = dir.path().join("launch-decision.json");
    std::fs::write(&out, b"existing evidence").expect("seed output");

    let output = bin()
        .args([
            "launch-decision",
            "--coverage",
            coverage.to_str().expect("coverage path"),
            "--out",
            out.to_str().expect("out path"),
        ])
        .output()
        .expect("run launch-decision");

    assert!(
        !output.status.success(),
        "launch-decision must refuse to clobber existing evidence without --allow-overwrite; stdout: {}",
        String::from_utf8_lossy(&output.stdout)
    );
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(
        stderr.contains("--allow-overwrite"),
        "the refusal must tell the operator to pass --allow-overwrite, got: {stderr}"
    );
    assert!(
        stderr.contains(out.to_str().expect("out path")),
        "the refusal must name the existing output path, got: {stderr}"
    );
    assert_eq!(
        std::fs::read(&out).expect("read output"),
        b"existing evidence",
        "a refused write must leave the existing evidence untouched"
    );
}

#[test]
fn launch_decision_overwrites_existing_evidence_when_opt_in_is_given() {
    let dir = tempfile::tempdir().expect("tempdir");
    let coverage = dir.path().join("coverage.json");
    passing_coverage_report(&coverage);
    let out = dir.path().join("launch-decision.json");
    std::fs::write(&out, b"stale evidence").expect("seed output");

    let output = bin()
        .args([
            "--allow-overwrite",
            "launch-decision",
            "--coverage",
            coverage.to_str().expect("coverage path"),
            "--out",
            out.to_str().expect("out path"),
        ])
        .output()
        .expect("run launch-decision");

    assert!(
        output.status.success(),
        "launch-decision must run with --allow-overwrite: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    let report: serde_json::Value =
        serde_json::from_slice(&std::fs::read(&out).expect("read output")).expect("output JSON");
    assert_eq!(
        report.get("schema").and_then(serde_json::Value::as_str),
        Some("polyweather.full_launch_decision.v1"),
        "the opt-in must replace the stale output with the new evidence"
    );
}

#[cfg(unix)]
#[tokio::test]
async fn collector_refuses_to_start_when_the_profile_lock_is_held() {
    use std::os::unix::io::AsRawFd;

    let dir = tempfile::tempdir().expect("tempdir");
    let profile_root = dir.path().join("weather");
    std::fs::create_dir_all(&profile_root).expect("profile root");
    let lock_path = profile_root.join("collector.lock");
    let lock_file = std::fs::OpenOptions::new()
        .create(true)
        .read(true)
        .write(true)
        .truncate(false)
        .open(&lock_path)
        .expect("open lock file");
    // SAFETY: `lock_file` owns the descriptor and remains open for the test.
    assert_eq!(
        unsafe { libc::flock(lock_file.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) },
        0,
        "test must acquire the profile lock"
    );

    let mut options = CollectorOptions::new(profile(), dir.path());
    // Fail fast if the lock check is missing: constructing this malformed
    // proxy rejects immediately, so a pre-fix collector never reaches the
    // public network.
    options.proxy = Some("not-a-proxy-url".to_string());

    let error = run_collector(options)
        .await
        .expect_err("a second collector must not start while the profile lock is held");
    let message = error.to_string();
    assert!(
        message.contains(lock_path.to_str().expect("lock path")),
        "the refusal must name the held lock path, got: {message}"
    );
    assert!(
        message.contains("another collector is already running"),
        "the refusal must explain that another collector is running for this profile, got: {message}"
    );
}

#[test]
fn build_info_names_the_exact_executable_and_source_commit() {
    use sha2::{Digest, Sha256};

    let binary = env!("CARGO_BIN_EXE_polyweather-collector");
    let output = bin().arg("build-info").output().expect("run build-info");
    assert!(
        output.status.success(),
        "build-info failed: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    let report: serde_json::Value =
        serde_json::from_slice(&output.stdout).expect("build-info JSON");
    assert_eq!(
        report.get("schema").and_then(serde_json::Value::as_str),
        Some("polyweather.build_info.v1")
    );
    let expected = format!(
        "{:x}",
        Sha256::digest(std::fs::read(binary).expect("binary"))
    );
    assert_eq!(
        report
            .get("binary_sha256")
            .and_then(serde_json::Value::as_str),
        Some(expected.as_str()),
        "build-info must hash the executable it is running"
    );
    let git_sha = report
        .get("git_sha")
        .and_then(serde_json::Value::as_str)
        .unwrap_or_default();
    assert!(!git_sha.is_empty());
    assert!(
        git_sha == "unknown" || git_sha.len() >= 7,
        "git_sha must be a commit or the explicit unknown marker, got {git_sha:?}"
    );
}
