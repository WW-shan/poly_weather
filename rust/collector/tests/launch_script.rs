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
