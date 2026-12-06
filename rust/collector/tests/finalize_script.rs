#[cfg(unix)]
#[test]
fn finalizer_runs_denominator_sweep_before_the_attested_coverage() {
    use std::fs;
    use std::os::unix::fs::PermissionsExt;
    use std::process::Command;

    let manifest = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
    let script = manifest.join("scripts/finalize_full_window.sh");
    let dir = tempfile::tempdir().expect("tempdir");
    let journal = dir.path().join("events.jsonl.gz");
    fs::write(&journal, b"").expect("journal");
    fs::write(
        journal.parent().expect("journal parent").join("manifest.json"),
        br#"{"schema":"polyweather.collector_manifest.v1","session_id":"test-session","status":"stopped","stop_reason":"duration_complete","append_errors":0,"parse_errors":0}"#,
    )
    .expect("manifest");
    let output = dir.path().join("out");
    let resolutions = output.join("postrun.json");
    let fake_log = dir.path().join("calls.log");
    let fake = dir.path().join("fake-collector.sh");
    fs::write(
        &fake,
        r#"#!/bin/sh
set -eu
cmd=${1:?command}
shift
printf '%s %s\n' "$cmd" "$*" >> "$FAKE_LOG"
if [ "${1:-}" = "--help" ]; then
  cat <<'HELP'
    --events
    --profile
    --resolutions
    --denominators
    --postrun
    --out
    --out-export
    --out-attested
    --coverage
    --order
    --token
    --clock
    --side
    --price
    --size
    --participation
    --latency-ms
    --entry-at-ms
    --allow-unverified-journal
    --proxy
HELP
  exit 0
fi

arg_after() {
  needle=$1
  shift
  while [ "$#" -gt 0 ]; do
    if [ "$1" = "$needle" ]; then
      shift
      printf '%s' "${1:-}"
      return 0
    fi
    shift
  done
  return 0
}

case "$cmd" in
  resolution-sweep)
    out=$(arg_after --out "$@")
    cat > "$out" <<'JSON'
{"schema":"polyweather.postrun_resolution_evidence.v1","postrun":true,"sweep_complete":true,"admitted_conditions":1,"swept_conditions":1,"session_id":"test-session","conditions":[]}
JSON
    ;;
  coverage)
    if printf '%s\n' "$*" | grep -q -- '--denominators'; then
      status=MM_BACKTEST_READY
      mm_pass=true
    else
      status=DATA_INCOMPLETE
      mm_pass=false
    fi
    cat <<JSON
{"schema":"polyweather.coverage_report.v1","session_id":"test-session","journal_verified":true,"facts":{"session_started_at_ms":1000,"session_ended_at_ms":2000},"readiness":{"status":"$status","pilot_pass":$mm_pass,"mm_pass":$mm_pass,"reasons":[]}}
JSON
    ;;
  denominator-sweep)
    export_path=$(arg_after --out-export "$@")
    attested_path=$(arg_after --out-attested "$@")
    printf '%s\n' '{"unique_trades":7}' > "$export_path"
    printf '%s\n' '{"schema":"polyweather.attested_denominators.v1"}' > "$attested_path"
    ;;
  replay|simulate-portfolio)
    cat <<JSON
{"session_id":"test-session","status":"ok","fills":[],"inventory":{}}
JSON
    ;;
  *)
    echo "unexpected fake command: $cmd" >&2
    exit 64
    ;;
esac
"#,
    )
    .expect("fake collector");
    let mut permissions = fs::metadata(&fake).expect("fake metadata").permissions();
    permissions.set_mode(0o755);
    fs::set_permissions(&fake, permissions).expect("fake executable");

    let result = Command::new("/bin/zsh")
        .arg(&script)
        .args([
            journal.to_str().expect("journal path"),
            "test-session",
            output.to_str().expect("output path"),
            "token-a:sell:0.40:5",
            "token-b:sell:0.45:5",
            resolutions.to_str().expect("resolutions path"),
        ])
        .env("POLYWEATHER_COLLECTOR_BIN", &fake)
        .env("FAKE_LOG", &fake_log)
        .env("PM_PROXY", "")
        .env("PM_ALLOW_UNVERIFIED", "0")
        .output()
        .expect("run finalizer");

    assert!(
        result.status.success(),
        "finalizer failed: stdout={} stderr={}",
        String::from_utf8_lossy(&result.stdout),
        String::from_utf8_lossy(&result.stderr)
    );
    let calls = fs::read_to_string(&fake_log).expect("calls log");
    assert!(
        calls
            .lines()
            .any(|line| line.starts_with("denominator-sweep ")),
        "the finalizer must run an independent denominator sweep: {calls}"
    );
    assert_eq!(
        calls
            .lines()
            .filter(|line| line.starts_with("coverage ") && !line.contains("--help"))
            .count(),
        2,
        "the finalizer must run pre-denominator coverage and attested final coverage: {calls}"
    );
    let final_coverage_call = calls
        .lines()
        .rfind(|line| line.starts_with("coverage ") && !line.contains("--help"))
        .expect("final coverage call");
    assert!(
        final_coverage_call.contains("--denominators"),
        "final coverage must consume the attested denominator: {final_coverage_call}"
    );
    let report: serde_json::Value =
        serde_json::from_slice(&fs::read(output.join("final-report.json")).expect("final report"))
            .expect("final report json");
    assert_eq!(
        report
            .get("readiness")
            .and_then(|value| value.get("status"))
            .and_then(serde_json::Value::as_str),
        Some("MM_BACKTEST_READY"),
        "the final report must consume the attested coverage, not the pre-denominator scan"
    );
    assert_eq!(
        report
            .get("journal")
            .and_then(|value| value.get("stable_during_scan"))
            .and_then(serde_json::Value::as_bool),
        Some(true),
        "the final report must bind the journal bytes before and after every scan"
    );
    assert_eq!(
        report
            .get("scanner_binary")
            .and_then(|value| value.get("sha256"))
            .and_then(serde_json::Value::as_str)
            .map(str::len),
        Some(64),
        "the final report must name the SHA-256 of the scanner binary"
    );
}
