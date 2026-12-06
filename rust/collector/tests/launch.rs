use polyweather_collector::launch::{decide_launch, LaunchDecision};

fn reasons(values: &[&str]) -> Vec<String> {
    values.iter().map(|value| value.to_string()).collect()
}

#[test]
fn passing_pilot_starts_the_full_window() {
    assert_eq!(decide_launch(true, &[], false), LaunchDecision::StartFull);
}

#[test]
fn short_pilot_never_gets_an_exception() {
    // A pilot that exited early did not collect the window at all. Duration is
    // not a data defect, so an operator exception must not authorize a launch.
    let short = reasons(&[
        "pilot duration 18000000ms is below 24h",
        "ready leg fraction 0.99 is below 0.995",
    ]);
    assert_eq!(
        decide_launch(false, &short, true),
        LaunchDecision::BlockedPilotGate
    );
}

#[test]
fn duration_only_failure_is_blocked_even_with_an_exception() {
    let short = reasons(&["pilot duration 18000000ms is below 24h"]);
    assert_eq!(
        decide_launch(false, &short, true),
        LaunchDecision::BlockedPilotGate
    );
}

#[test]
fn data_defect_with_full_window_reasons_allows_the_exception() {
    let defect = reasons(&[
        "ready leg fraction 0.9485 is below 0.995",
        "unresolved gap 41655s exceeds 300s",
        "full duration 77384083ms is below 7d",
        "settled legs 72 are below 100",
    ]);
    assert_eq!(
        decide_launch(false, &defect, true),
        LaunchDecision::StartFullWithPilotException
    );
    assert_eq!(
        decide_launch(false, &defect, false),
        LaunchDecision::BlockedPilotGate,
        "the exception must require an explicit operator request"
    );
}

#[test]
fn evaluator_minimum_leg_ready_reason_is_exception_eligible() {
    // Keep this string aligned with readiness.rs. A mismatch here made the
    // documented operator exception impossible to use for the actual
    // evaluator reason.
    let defect = reasons(&[
        "minimum leg ready fraction 0.8446791031 is below 0.995",
        "full duration 86475003ms is below 7d",
    ]);
    assert_eq!(
        decide_launch(false, &defect, true),
        LaunchDecision::StartFullWithPilotException
    );
}

#[test]
fn unrelated_failure_blocks_the_launch() {
    let broken = reasons(&["replay gate failed"]);
    assert_eq!(
        decide_launch(false, &broken, true),
        LaunchDecision::BlockedPilotGate
    );
}

#[test]
fn no_reasons_and_no_pass_blocks_the_launch() {
    assert_eq!(
        decide_launch(false, &[], true),
        LaunchDecision::BlockedPilotGate
    );
}

#[test]
fn only_full_window_reasons_do_not_justify_an_exception() {
    // A pilot can never satisfy the seven-day gates. Without a real pilot data
    // defect there is nothing to except.
    let only_full = reasons(&[
        "full duration 86400000ms is below 7d",
        "settled legs 72 are below 100",
    ]);
    assert_eq!(
        decide_launch(false, &only_full, true),
        LaunchDecision::BlockedPilotGate
    );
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
        br#"{"schema":"polyweather.coverage_report.v1","journal_verified":true,"readiness":{"status":"pass","pilot_pass":true,"reasons":[]}}"#,
    )
    .expect("write coverage report");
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
