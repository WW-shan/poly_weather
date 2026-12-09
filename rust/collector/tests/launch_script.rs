#![cfg(unix)]

use sha2::{Digest, Sha256};
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use tempfile::TempDir;

struct Fixture {
    _dir: TempDir,
    root: PathBuf,
    script: PathBuf,
    profile: PathBuf,
    fake: PathBuf,
    coverage: PathBuf,
    out: PathBuf,
    head_sha: String,
    binary_sha: String,
    profile_sha: String,
}

impl Fixture {
    fn new() -> Self {
        let dir = tempfile::tempdir().expect("tempdir");
        let root = dir.path().join("root");
        let scripts = root.join("rust/collector/scripts");
        fs::create_dir_all(&scripts).expect("scripts dir");
        let source =
            Path::new(env!("CARGO_MANIFEST_DIR")).join("scripts/start_full_7d_after_pilot.sh");
        let script = scripts.join("start_full_7d_after_pilot.sh");
        fs::copy(source, &script).expect("copy launch script");
        let mut permissions = fs::metadata(&script)
            .expect("script metadata")
            .permissions();
        permissions.set_mode(0o755);
        fs::set_permissions(&script, permissions).expect("script executable");

        let profile = root.join("weather.toml");
        fs::write(&profile, "name = \"launch-script-test\"\n").expect("profile");
        let profile_sha = format!(
            "{:x}",
            Sha256::digest(fs::read(&profile).expect("profile bytes"))
        );

        let fake = dir.path().join("fake-collector.sh");
        fs::write(&fake, FAKE_COLLECTOR).expect("fake collector");
        let mut permissions = fs::metadata(&fake).expect("fake metadata").permissions();
        permissions.set_mode(0o755);
        fs::set_permissions(&fake, permissions).expect("fake executable");
        let binary_sha = format!("{:x}", Sha256::digest(fs::read(&fake).expect("fake bytes")));

        let git = |args: &[&str]| {
            let output = Command::new("git")
                .args(args)
                .current_dir(&root)
                .output()
                .expect("git");
            assert!(
                output.status.success(),
                "git {:?} failed: {}",
                args,
                String::from_utf8_lossy(&output.stderr)
            );
        };
        git(&["init", "-q"]);
        git(&["config", "user.email", "test@example.com"]);
        git(&["config", "user.name", "Test"]);
        git(&["commit", "--allow-empty", "-q", "-m", "init"]);
        let head = Command::new("git")
            .args(["rev-parse", "HEAD"])
            .current_dir(&root)
            .output()
            .expect("head");
        assert!(head.status.success());
        let head_sha = String::from_utf8(head.stdout)
            .expect("head utf8")
            .trim()
            .to_string();

        let coverage = dir.path().join("pilot/final-coverage-24h.json");
        fs::create_dir_all(coverage.parent().expect("coverage parent")).expect("pilot dir");
        fs::write(
            coverage
                .parent()
                .expect("coverage parent")
                .join("pilot-session.txt"),
            "test-session\n",
        )
        .expect("pilot session binding");
        write_coverage(&coverage, &profile_sha, &binary_sha, &head_sha);

        let out = dir.path().join("full-next");
        Self {
            _dir: dir,
            root,
            script,
            profile,
            fake,
            coverage,
            out,
            head_sha,
            binary_sha,
            profile_sha,
        }
    }

    fn run(&self, extra_args: &[&str], extra_env: &[(&str, &str)]) -> Output {
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .expect("clock")
            .as_secs();
        let start = now.saturating_sub(25 * 60 * 60).to_string();
        let pilot_out = self.coverage.parent().expect("pilot parent");
        let mut command = Command::new("/bin/zsh");
        command
            .arg(&self.script)
            .args([
                "999999",
                &start,
                pilot_out.to_str().expect("pilot path"),
                self.out.to_str().expect("out path"),
            ])
            .args(extra_args)
            .env("POLYWEATHER_COLLECTOR_BIN", &self.fake)
            .env("POLYWEATHER_PROFILE", &self.profile)
            .env("DRY_RUN", "1")
            .env("PM_PROXY", "");
        for (key, value) in extra_env {
            command.env(key, value);
        }
        command.output().expect("run launch script")
    }
}

fn write_coverage(path: &Path, profile_sha: &str, binary_sha: &str, git_sha: &str) {
    let doc = serde_json::json!({
        "schema": "polyweather.coverage_report.v1",
        "session_id": "test-session",
        "journal_verified": true,
        "profile": {"path": "weather.toml", "sha256": profile_sha},
        "provenance": {
            "binary_version": "test",
            "git_sha": git_sha,
            "binary_sha256": binary_sha,
            "journal_bytes": 123
        },
        "readiness": {
            "status": "DATA_COMPLETE",
            "pilot_pass": true,
            "mm_pass": false,
            "reasons": []
        }
    });
    fs::write(path, serde_json::to_vec(&doc).expect("coverage json")).expect("coverage");
    assert_eq!(
        format!(
            "{:x}",
            Sha256::digest(fs::read(path).expect("coverage bytes"))
        )
        .len(),
        64,
        "sanity: coverage digest is a sha256"
    );
}

const FAKE_COLLECTOR: &str = r#"#!/bin/sh
set -eu
cmd=${1:?command}
shift
self_sha=$(shasum -a 256 "$0" | awk '{print $1}')
case "$cmd" in
  build-info)
    printf '{"schema":"polyweather.build_info.v1","binary_sha256":"%s","git_sha":"%s"}\n' \
      "$self_sha" "${FAKE_GIT_SHA:?}"
    ;;
  launch-decision)
    out=""
    while [ "$#" -gt 0 ]; do
      if [ "$1" = "--out" ]; then
        shift
        out=${1:-}
        break
      fi
      shift
    done
    [ -n "$out" ] || exit 2
    printf '%s\n' '{"schema":"polyweather.full_launch_decision.v1","decision":"START_7D"}' > "$out"
    ;;
  *)
    echo "unexpected command: $cmd" >&2
    exit 64
    ;;
esac
"#;

fn stderr(output: &Output) -> String {
    String::from_utf8_lossy(&output.stderr).into_owned()
}

#[test]
fn dry_run_binds_pilot_scan_binary_profile_and_new_collector_to_one_provenance() {
    let fixture = Fixture::new();
    let output = fixture.run(&[], &[("FAKE_GIT_SHA", fixture.head_sha.as_str())]);
    assert!(
        output.status.success(),
        "launch dry-run failed: stdout={} stderr={}",
        String::from_utf8_lossy(&output.stdout),
        stderr(&output)
    );
    let provenance: serde_json::Value = serde_json::from_slice(
        &fs::read(fixture.out.join("launch-provenance.json")).expect("launch provenance"),
    )
    .expect("provenance json");
    assert_eq!(
        provenance
            .get("collector_binary")
            .and_then(|value| value.get("sha256"))
            .and_then(serde_json::Value::as_str),
        Some(fixture.binary_sha.as_str())
    );
    assert_eq!(
        provenance
            .get("git_sha")
            .and_then(serde_json::Value::as_str),
        Some(fixture.head_sha.as_str())
    );
    assert_eq!(
        provenance
            .get("profile")
            .and_then(|value| value.get("sha256"))
            .and_then(serde_json::Value::as_str),
        Some(fixture.profile_sha.as_str())
    );
    assert!(
        fixture.out.join("launch-decision.json").exists(),
        "launch decision must be written before dry-run exit"
    );
}

#[test]
fn pilot_coverage_must_bind_the_current_session_and_verified_journal() {
    let fixture = Fixture::new();
    let original: serde_json::Value =
        serde_json::from_slice(&fs::read(&fixture.coverage).expect("coverage"))
            .expect("coverage json");

    let mut wrong_session = original.clone();
    wrong_session["session_id"] = serde_json::json!("old-session");
    fs::write(
        &fixture.coverage,
        serde_json::to_vec(&wrong_session).expect("wrong session json"),
    )
    .expect("write wrong session");
    let output = fixture.run(&[], &[("FAKE_GIT_SHA", fixture.head_sha.as_str())]);
    assert!(
        !output.status.success(),
        "a stale pilot session must not launch"
    );
    assert!(
        stderr(&output).contains("session"),
        "the refusal must name the session mismatch: {}",
        stderr(&output)
    );

    let mut unverified = original.clone();
    unverified["journal_verified"] = serde_json::json!(false);
    fs::write(
        &fixture.coverage,
        serde_json::to_vec(&unverified).expect("unverified json"),
    )
    .expect("write unverified");
    let output = fixture.run(&[], &[("FAKE_GIT_SHA", fixture.head_sha.as_str())]);
    assert!(
        !output.status.success(),
        "an unverified pilot journal must not launch"
    );

    fs::write(
        &fixture.coverage,
        serde_json::to_vec(&original).expect("restore json"),
    )
    .expect("restore coverage");
    let status = Command::new("touch")
        .args([
            "-t",
            "202001010000",
            fixture.coverage.to_str().expect("coverage path"),
        ])
        .status()
        .expect("touch coverage");
    assert!(status.success());
    let output = fixture.run(&[], &[("FAKE_GIT_SHA", fixture.head_sha.as_str())]);
    assert!(
        !output.status.success(),
        "a pilot report older than the pilot start must not launch"
    );
}

#[test]
fn missing_or_mutable_binary_is_refused() {
    let fixture = Fixture::new();
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .expect("clock")
        .as_secs()
        .saturating_sub(25 * 60 * 60)
        .to_string();
    let output = Command::new("/bin/zsh")
        .arg(&fixture.script)
        .args([
            "999999",
            &now,
            fixture
                .coverage
                .parent()
                .expect("pilot")
                .to_str()
                .expect("pilot"),
            fixture.out.to_str().expect("out"),
        ])
        .env("POLYWEATHER_PROFILE", &fixture.profile)
        .env("DRY_RUN", "1")
        .env_remove("POLYWEATHER_COLLECTOR_BIN")
        .output()
        .expect("run without binary");
    assert!(!output.status.success());
    assert!(
        stderr(&output).contains("POLYWEATHER_COLLECTOR_BIN"),
        "missing binary refusal must name the env var, got: {}",
        stderr(&output)
    );

    let target_bin = fixture
        .root
        .join("rust/collector/target/release/polyweather-collector");
    fs::create_dir_all(target_bin.parent().expect("target parent")).expect("target dir");
    fs::copy(&fixture.fake, &target_bin).expect("target binary");
    let mut permissions = fs::metadata(&target_bin)
        .expect("target metadata")
        .permissions();
    permissions.set_mode(0o755);
    fs::set_permissions(&target_bin, permissions).expect("target executable");
    let output = Command::new("/bin/zsh")
        .arg(&fixture.script)
        .args([
            "999999",
            &now,
            fixture
                .coverage
                .parent()
                .expect("pilot")
                .to_str()
                .expect("pilot"),
            fixture.out.to_str().expect("out"),
        ])
        .env("POLYWEATHER_COLLECTOR_BIN", &target_bin)
        .env("POLYWEATHER_PROFILE", &fixture.profile)
        .env("DRY_RUN", "1")
        .output()
        .expect("run with target binary");
    assert!(!output.status.success());
    assert!(
        stderr(&output).contains("mutable target/"),
        "target/release refusal must name the mutable path, got: {}",
        stderr(&output)
    );
}

#[test]
fn binary_git_sha_and_coverage_provenance_must_match_clean_head() {
    let fixture = Fixture::new();
    let output = fixture.run(&[], &[("FAKE_GIT_SHA", "deadbeefdeadbeef")]);
    assert!(!output.status.success());
    assert!(
        stderr(&output).contains("does not match clean HEAD"),
        "git provenance mismatch must fail closed, got: {}",
        stderr(&output)
    );

    write_coverage(
        &fixture.coverage,
        &fixture.profile_sha,
        &fixture.binary_sha,
        "ffffffffffffffffffffffffffffffffffffffff",
    );
    let output = fixture.run(&[], &[("FAKE_GIT_SHA", fixture.head_sha.as_str())]);
    assert!(!output.status.success());
    let text = format!(
        "{}{}",
        String::from_utf8_lossy(&output.stdout),
        stderr(&output)
    );
    assert!(
        text.contains("provenance.git_sha")
            || fs::read_to_string(fixture.out.join("transition.log"))
                .unwrap_or_default()
                .contains("provenance.git_sha"),
        "coverage provenance mismatch must be logged, got: {text}"
    );
}

#[test]
fn historical_exception_argument_is_not_accepted() {
    let fixture = Fixture::new();
    let output = fixture.run(&["1"], &[("FAKE_GIT_SHA", fixture.head_sha.as_str())]);
    assert!(!output.status.success());
    assert!(
        stderr(&output).contains("usage:"),
        "the old fifth-argument exception path must be rejected, got: {}",
        stderr(&output)
    );
}

#[test]
fn every_evidence_script_refuses_an_implicit_or_mutable_binary() {
    for name in [
        "finalize_full_window.sh",
        "coverage_with_postrun.sh",
        "window_snapshot.sh",
    ] {
        let dir = tempfile::tempdir().expect("tempdir");
        let scripts = dir.path().join("root/rust/collector/scripts");
        fs::create_dir_all(&scripts).expect("scripts dir");
        let source = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("scripts")
            .join(name);
        let script = scripts.join(name);
        fs::copy(source, &script).expect("copy script");
        let mut permissions = fs::metadata(&script)
            .expect("script metadata")
            .permissions();
        permissions.set_mode(0o755);
        fs::set_permissions(&script, permissions).expect("script executable");

        let output = Command::new("/bin/zsh")
            .arg(&script)
            .env_remove("POLYWEATHER_COLLECTOR_BIN")
            .output()
            .expect("run without binary");
        assert!(!output.status.success(), "{name} accepted a missing binary");
        assert!(
            String::from_utf8_lossy(&output.stderr).contains("POLYWEATHER_COLLECTOR_BIN"),
            "{name} must name the required binary env var, got: {}",
            String::from_utf8_lossy(&output.stderr)
        );

        let target_bin = dir
            .path()
            .join("root/rust/collector/target/release/polyweather-collector");
        fs::create_dir_all(target_bin.parent().expect("target parent")).expect("target dir");
        fs::write(&target_bin, "#!/bin/sh\nexit 0\n").expect("target binary");
        let mut permissions = fs::metadata(&target_bin)
            .expect("target metadata")
            .permissions();
        permissions.set_mode(0o755);
        fs::set_permissions(&target_bin, permissions).expect("target executable");
        let output = Command::new("/bin/zsh")
            .arg(&script)
            .env("POLYWEATHER_COLLECTOR_BIN", &target_bin)
            .output()
            .expect("run with target binary");
        assert!(!output.status.success(), "{name} accepted a target/ binary");
        assert!(
            String::from_utf8_lossy(&output.stderr).contains("mutable target/"),
            "{name} must refuse target/release, got: {}",
            String::from_utf8_lossy(&output.stderr)
        );
    }
}

struct EvidenceScanFixture {
    _dir: TempDir,
    script: PathBuf,
    profile: PathBuf,
    fake: PathBuf,
    journal: PathBuf,
    out: PathBuf,
    journal_bytes: u64,
    postrun: bool,
}

impl EvidenceScanFixture {
    fn new(script_name: &str) -> Self {
        let dir = tempfile::tempdir().expect("tempdir");
        let scripts = dir.path().join("root/rust/collector/scripts");
        let profiles = dir.path().join("root/rust/profiles");
        fs::create_dir_all(&scripts).expect("scripts dir");
        fs::create_dir_all(&profiles).expect("profiles dir");
        let source = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("scripts")
            .join(script_name);
        let script = scripts.join(script_name);
        fs::copy(source, &script).expect("copy script");
        let mut permissions = fs::metadata(&script)
            .expect("script metadata")
            .permissions();
        permissions.set_mode(0o755);
        fs::set_permissions(&script, permissions).expect("script executable");

        let profile = profiles.join("weather.toml");
        fs::write(&profile, "name = \"script-provenance-test\"\n").expect("profile");
        let journal = dir.path().join("events.jsonl.gz");
        fs::write(&journal, b"fixture journal bytes").expect("journal");
        let journal_bytes = fs::metadata(&journal).expect("journal metadata").len();
        fs::write(
            dir.path().join("status.json"),
            serde_json::to_vec(&serde_json::json!({
                "schema": "polyweather.collector_status.v1",
                "session_id": "fixture-session",
                "status": "stopped",
                "append_errors": 0,
                "parse_errors": 0
            }))
            .expect("status json"),
        )
        .expect("status");
        fs::write(
            dir.path().join("manifest.json"),
            serde_json::to_vec(&serde_json::json!({
                "schema": "polyweather.collector_manifest.v1",
                "session_id": "fixture-session",
                "status": "stopped",
                "stop_reason": "duration_complete",
                "append_errors": 0,
                "parse_errors": 0
            }))
            .expect("manifest json"),
        )
        .expect("manifest");

        let fake = dir.path().join("fake-collector.sh");
        fs::write(&fake, FAKE_EVIDENCE_COLLECTOR).expect("fake collector");
        let mut permissions = fs::metadata(&fake).expect("fake metadata").permissions();
        permissions.set_mode(0o755);
        fs::set_permissions(&fake, permissions).expect("fake executable");

        let out = dir.path().join("reports/scan.json");
        let postrun = script_name == "coverage_with_postrun.sh";
        Self {
            _dir: dir,
            script,
            profile,
            fake,
            journal,
            out,
            journal_bytes,
            postrun,
        }
    }

    fn run(&self, extra_env: &[(&str, &str)]) -> Output {
        let mut command = Command::new("/bin/zsh");
        command
            .arg(&self.script)
            .arg(&self.journal)
            .arg(&self.out)
            .args(["fixture-label", "fixture-session"])
            .env("POLYWEATHER_COLLECTOR_BIN", &self.fake)
            .env("POLYWEATHER_PROFILE", &self.profile)
            .env("FAKE_GIT_SHA", "0123456789abcdef0123456789abcdef01234567")
            .env("FAKE_SESSION", "fixture-session")
            .env("PM_PROXY", "");
        // coverage_with_postrun.sh takes <journal> <session> <out> [profile],
        // while window_snapshot.sh takes <journal> <out> <label> <session>.
        if self.postrun {
            command = Command::new("/bin/zsh");
            command
                .arg(&self.script)
                .arg(&self.journal)
                .arg("fixture-session")
                .arg(self.out.parent().expect("report parent"))
                .arg(&self.profile)
                .env("POLYWEATHER_COLLECTOR_BIN", &self.fake)
                .env("POLYWEATHER_PROFILE", &self.profile)
                .env("FAKE_GIT_SHA", "0123456789abcdef0123456789abcdef01234567")
                .env("FAKE_SESSION", "fixture-session")
                .env("PM_PROXY", "");
        }
        for (key, value) in extra_env {
            command.env(key, value);
        }
        command.output().expect("run evidence script")
    }

    fn report_path(&self) -> PathBuf {
        if self.postrun {
            self.out
                .parent()
                .expect("report parent")
                .join("postrun-report.json")
        } else {
            self.out.clone()
        }
    }
}

const FAKE_EVIDENCE_COLLECTOR: &str = r#"#!/bin/sh
set -eu
cmd=${1:?command}
shift
self_sha=$(shasum -a 256 "$0" | awk '{print $1}')
case "$cmd" in
  build-info)
    printf '{"schema":"polyweather.build_info.v1","binary_sha256":"%s","git_sha":"%s"}\n' \
      "$self_sha" "${FAKE_GIT_SHA:?}"
    ;;
  resolution-sweep)
    events=""
    out=""
    while [ "$#" -gt 0 ]; do
      case "$1" in
        --events) shift; events=${1:-} ;;
        --out) shift; out=${1:-} ;;
      esac
      shift
    done
    [ -n "$events" ] || exit 2
    [ -n "$out" ] || exit 2
    source_bytes=$(stat -f %z "$events")
    source_sha=$(shasum -a 256 "$events" | awk '{print $1}')
    printf '{"schema":"polyweather.postrun_resolution_evidence.v1","postrun":true,"sweep_complete":true,"session_id":"%s","source_journal":"%s","source_journal_sha256":"%s","source_journal_bytes":%s,"admitted_conditions":0,"swept_conditions":0,"conditions":[]}\n' \
      "${FAKE_SESSION:?}" "$events" "$source_sha" "$source_bytes" > "$out"
    ;;
  coverage)
    events=""
    profile=""
    allow_unverified=0
    while [ "$#" -gt 0 ]; do
      case "$1" in
        --events) shift; events=${1:-} ;;
        --profile) shift; profile=${1:-} ;;
        --allow-unverified-journal) allow_unverified=1 ;;
      esac
      shift
    done
    [ -n "$events" ] || exit 2
    [ -n "$profile" ] || exit 2
    if [ "${FAKE_REQUIRE_SIBLING_STATUS:-0}" = "1" ]; then
      status_path="$(dirname "$events")/status.json"
      [ -f "$status_path" ] || { echo "missing copied collector status: $status_path" >&2; exit 9; }
      status_session=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("session_id", ""))' "$status_path")
      [ "$status_session" = "${FAKE_SESSION:?}" ] || { echo "copied collector status session mismatch" >&2; exit 9; }
    fi
    journal_bytes=$(stat -f %z "$events")
    profile_sha=$(shasum -a 256 "$profile" | awk '{print $1}')
    if [ "${FAKE_REWRITE_SCAN_INPUT:-0}" = "1" ]; then
      python3 - "$events" <<'PY'
import os
import sys

path = sys.argv[1]
with open(path, "rb") as handle:
    size = len(handle.read())
os.chmod(path, 0o600)
with open(path, "wb") as handle:
    handle.write(b"X" * size)
PY
    fi
    journal_verified=true
    if [ "$allow_unverified" = "1" ]; then
      journal_verified=false
    fi
    journal_verified=${FAKE_JOURNAL_VERIFIED:-$journal_verified}
    printf '{"schema":"%s","session_id":"%s","journal_verified":%s,"policy":{"continuity_policy":"public_hash_bbo_resync_v1"},"provenance":{"binary_sha256":"%s","git_sha":"%s","journal_bytes":%s},"profile":{"sha256":"%s"},"readiness":{"status":"DATA_INCOMPLETE","pilot_pass":false,"mm_pass":false,"reasons":[]}}\n' \
      "${FAKE_SCHEMA:-polyweather.coverage_report.v1}" "${FAKE_SESSION:?}" "$journal_verified" \
      "$self_sha" "${FAKE_PROVENANCE_GIT_SHA:-$FAKE_GIT_SHA}" \
      "${FAKE_JOURNAL_BYTES:-$journal_bytes}" "${FAKE_PROFILE_SHA:-$profile_sha}"
    ;;
  *)
    echo "unexpected command: $cmd" >&2
    exit 64
    ;;
esac
"#;

#[test]
fn evidence_scripts_bind_the_scanned_bytes_and_profile() {
    for name in ["coverage_with_postrun.sh", "window_snapshot.sh"] {
        let fixture = EvidenceScanFixture::new(name);
        let wrong_bytes = fixture.journal_bytes.saturating_add(1).to_string();
        let output = fixture.run(&[("FAKE_JOURNAL_BYTES", wrong_bytes.as_str())]);
        assert!(
            !output.status.success(),
            "{name} accepted wrong journal bytes"
        );
        assert!(
            stderr(&output).contains("journal_bytes"),
            "{name} must reject mismatched journal bytes, got: {}",
            stderr(&output)
        );

        let fixture = EvidenceScanFixture::new(name);
        let wrong_profile = "f".repeat(64);
        let output = fixture.run(&[("FAKE_PROFILE_SHA", wrong_profile.as_str())]);
        assert!(
            !output.status.success(),
            "{name} accepted wrong profile SHA"
        );
        assert!(
            stderr(&output).contains("profile sha256"),
            "{name} must reject a mismatched profile, got: {}",
            stderr(&output)
        );

        let fixture = EvidenceScanFixture::new(name);
        let output = fixture.run(&[(
            "FAKE_PROVENANCE_GIT_SHA",
            "ffffffffffffffffffffffffffffffffffffffff",
        )]);
        assert!(!output.status.success(), "{name} accepted wrong git SHA");
        assert!(
            stderr(&output).contains("git_sha"),
            "{name} must reject a mismatched scanner git SHA, got: {}",
            stderr(&output)
        );
    }
}

#[test]
fn evidence_scripts_accept_complete_provenance_and_write_compact_reports() {
    for name in ["coverage_with_postrun.sh", "window_snapshot.sh"] {
        let fixture = EvidenceScanFixture::new(name);
        let output = fixture.run(&[]);
        assert!(
            output.status.success(),
            "{name} rejected valid provenance: stdout={} stderr={}",
            String::from_utf8_lossy(&output.stdout),
            stderr(&output)
        );
        let report: serde_json::Value =
            serde_json::from_slice(&fs::read(fixture.report_path()).expect("compact report"))
                .expect("compact report json");
        assert_eq!(
            report.get("session_id").and_then(serde_json::Value::as_str),
            Some("fixture-session")
        );
        let scanned = if name == "coverage_with_postrun.sh" {
            report.get("scanned_journal")
        } else {
            report.get("source")
        }
        .expect("scanned journal evidence");
        assert_eq!(
            scanned.get("bytes").and_then(serde_json::Value::as_u64),
            Some(fixture.journal_bytes),
            "{name} must report the exact scanned byte count"
        );
        assert_eq!(
            scanned
                .get("sha256")
                .and_then(serde_json::Value::as_str)
                .map(str::len),
            Some(64),
            "{name} must report the exact scanned journal SHA-256"
        );
    }
}

#[test]
fn evidence_scripts_preserve_sibling_collector_health_evidence() {
    for name in ["coverage_with_postrun.sh", "window_snapshot.sh"] {
        let fixture = EvidenceScanFixture::new(name);
        let output = fixture.run(&[("FAKE_REQUIRE_SIBLING_STATUS", "1")]);
        assert!(
            output.status.success(),
            "{name} did not expose copied collector siblings to coverage: {}",
            stderr(&output)
        );
    }
}

#[test]
fn evidence_scripts_reject_wrong_session_schema_or_verification_state() {
    let coverage = EvidenceScanFixture::new("coverage_with_postrun.sh");
    let output = coverage.run(&[("FAKE_SESSION", "other-session")]);
    assert!(!output.status.success());
    assert!(stderr(&output).contains("session mismatch"));

    for name in ["coverage_with_postrun.sh", "window_snapshot.sh"] {
        let fixture = EvidenceScanFixture::new(name);
        let output = fixture.run(&[("FAKE_SCHEMA", "not-a-coverage-report")]);
        assert!(!output.status.success());
        assert!(
            stderr(&output).contains("coverage schema mismatch"),
            "{name} must reject an unknown artifact schema, got: {}",
            stderr(&output)
        );
    }

    let coverage = EvidenceScanFixture::new("coverage_with_postrun.sh");
    let output = coverage.run(&[("FAKE_JOURNAL_VERIFIED", "false")]);
    assert!(!output.status.success());
    assert!(stderr(&output).contains("journal is not verified"));

    let window = EvidenceScanFixture::new("window_snapshot.sh");
    let output = window.run(&[("FAKE_JOURNAL_VERIFIED", "true")]);
    assert!(!output.status.success());
    assert!(stderr(&output).contains("live snapshot must be unverified"));
}

#[test]
fn evidence_scripts_reject_a_same_size_scan_input_mutation() {
    for name in ["coverage_with_postrun.sh", "window_snapshot.sh"] {
        let fixture = EvidenceScanFixture::new(name);
        let output = fixture.run(&[("FAKE_REWRITE_SCAN_INPUT", "1")]);
        assert!(
            !output.status.success(),
            "{name} accepted mutated scan bytes"
        );
        assert!(
            stderr(&output).contains("journal sha256 changed during scan"),
            "{name} must reject a same-size scan-input mutation, got: {}",
            stderr(&output)
        );
    }
}

#[test]
fn unverified_postrun_scan_is_explicitly_labelled() {
    let fixture = EvidenceScanFixture::new("coverage_with_postrun.sh");
    let output = fixture.run(&[("PM_ALLOW_UNVERIFIED", "1")]);
    assert!(
        output.status.success(),
        "explicit unverified scan failed: {}",
        stderr(&output)
    );
    let report: serde_json::Value =
        serde_json::from_slice(&fs::read(fixture.report_path()).expect("postrun report"))
            .expect("postrun json");
    assert_eq!(
        report
            .get("journal_verified")
            .and_then(serde_json::Value::as_bool),
        Some(false)
    );
    assert_eq!(
        report.get("status").and_then(serde_json::Value::as_str),
        Some("POSTRUN_SCAN_UNVERIFIED")
    );
}
