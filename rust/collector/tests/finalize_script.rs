#[cfg(unix)]
mod unix {
    use serde_json::Value;
    use sha2::{Digest, Sha256};
    use std::fs;
    use std::os::unix::fs::PermissionsExt;
    use std::path::{Path, PathBuf};
    use std::process::{Command, Output};
    use tempfile::TempDir;

    struct Fixture {
        _dir: TempDir,
        script: PathBuf,
        journal: PathBuf,
        profile: PathBuf,
        profile_sha256: String,
        fake: PathBuf,
        log: PathBuf,
    }

    impl Fixture {
        fn new() -> Self {
            let manifest = Path::new(env!("CARGO_MANIFEST_DIR"));
            let script = manifest.join("scripts/finalize_full_window.sh");
            let dir = tempfile::tempdir().expect("tempdir");
            let journal = dir.path().join("events.jsonl.gz");
            fs::write(&journal, b"").expect("journal");

            let profile = dir.path().join("weather.toml");
            let profile_text = "[profile]\nname = \"finalizer-test\"\n";
            fs::write(&profile, profile_text).expect("profile");
            let profile_sha256 = format!("{:x}", Sha256::digest(profile_text.as_bytes()));

            let log = dir.path().join("calls.log");
            let fake = dir.path().join("fake-collector.sh");
            fs::write(&fake, FAKE_COLLECTOR).expect("fake collector");
            let mut permissions = fs::metadata(&fake).expect("fake metadata").permissions();
            permissions.set_mode(0o755);
            fs::set_permissions(&fake, permissions).expect("fake executable");
            let fake_sha256 = format!("{:x}", Sha256::digest(fs::read(&fake).expect("fake bytes")));
            fs::write(
                journal
                    .parent()
                    .expect("journal parent")
                    .join("manifest.json"),
                serde_json::to_vec(&serde_json::json!({
                    "schema": "polyweather.collector_manifest.v1",
                    "collector_binary": {
                        "binary_version": "test",
                        "git_sha": "test",
                        "binary_sha256": fake_sha256
                    },
                    "session_id": "test-session",
                    "profile": "finalizer-test",
                    "profile_sha256": profile_sha256,
                    "status": "stopped",
                    "stop_reason": "duration_complete",
                    "append_errors": 0,
                    "parse_errors": 0
                }))
                .expect("manifest json"),
            )
            .expect("manifest");

            Self {
                _dir: dir,
                script,
                journal,
                profile,
                profile_sha256,
                fake,
                log,
            }
        }

        fn run(&self, name: &str, extra_env: &[(&str, &str)]) -> Output {
            let output = self.journal.parent().expect("parent").join(name);
            let resolutions = output.join("postrun.json");
            let mut command = Command::new("/bin/zsh");
            command
                .arg(&self.script)
                .args([
                    self.journal.to_str().expect("journal path"),
                    "test-session",
                    output.to_str().expect("output path"),
                    "token-a:sell:0.40:5",
                    "token-b:sell:0.45:5",
                    resolutions.to_str().expect("resolutions path"),
                ])
                .env("POLYWEATHER_COLLECTOR_BIN", &self.fake)
                .env("POLYWEATHER_PROFILE", &self.profile)
                .env("FAKE_LOG", &self.log)
                .env("PM_PROXY", "")
                .env("PM_PORTFOLIO_LATENCY_MS", "250")
                .env("PM_ALLOW_UNVERIFIED", "0");
            for (key, value) in extra_env {
                command.env(key, value);
            }
            command.output().expect("run finalizer")
        }

        fn report(&self, name: &str) -> Value {
            let path = self
                .journal
                .parent()
                .expect("parent")
                .join(name)
                .join("final-report.json");
            assert!(path.exists(), "missing final report for {name} at {path:?}");
            serde_json::from_slice(&fs::read(path).expect("final report"))
                .expect("final report json")
        }
    }

    fn failure_reasons(report: &Value) -> Vec<&str> {
        report
            .get("failures")
            .and_then(Value::as_array)
            .expect("failures array")
            .iter()
            .filter_map(|failure| failure.get("reason").and_then(Value::as_str))
            .collect()
    }

    const FAKE_COLLECTOR: &str = r#"#!/bin/sh
set -eu
cmd=${1:?command}
shift
self_sha=$(shasum -a 256 "$0" | awk '{print $1}')
printf '%s %s\n' "$cmd" "$*" >> "${FAKE_LOG:-/dev/null}"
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

provenance_json() {
  events=$(arg_after --events "$@")
  bytes=0
  if [ -n "$events" ] && [ -f "$events" ]; then
    bytes=$(stat -f %z "$events")
  fi
  printf ',"provenance":{"binary_sha256":"%s","git_sha":"%s","journal_bytes":%s}' \
    "${FAKE_PROVENANCE_BIN_SHA:-$self_sha}" "${FAKE_PROVENANCE_GIT_SHA:-test}" "$bytes"
}

case "$cmd" in
  build-info)
    printf '{"schema":"polyweather.build_info.v1","binary_sha256":"%s","git_sha":"test"}\n' "$self_sha"
    ;;
  resolution-sweep)
    out=$(arg_after --out "$@")
    cat > "$out" <<'JSON'
{"schema":"polyweather.postrun_resolution_evidence.v1","postrun":true,"sweep_complete":true,"admitted_conditions":1,"swept_conditions":1,"session_id":"test-session","conditions":[]}
JSON
    ;;
  coverage)
    profile=$(arg_after --profile "$@")
    profile_sha=$(shasum -a 256 "$profile" | awk '{print $1}')
    if [ "${FAKE_MUTATE_PROFILE:-0}" = "1" ]; then
      printf '\n# mutated during finalization\n' >> "$profile"
    fi
    if printf '%s\n' "$*" | grep -q -- '--denominators'; then
      status=MM_BACKTEST_READY
      mm_pass=true
    else
      status=DATA_INCOMPLETE
      mm_pass=false
    fi
    basis=exchange_sequence
    gaps=0
    rest=''
    tick=''
    sequence=',"sequence_continuity":{"applied_snapshots":10,"sequenced_snapshots":10,"applied_deltas":1000,"sequenced_deltas":1000,"hash_present_deltas":1000,"bbo_present_deltas":1000,"hash_verified_snapshots":10,"hash_unverified_snapshots":0,"hash_verified_deltas":1000,"hash_unverified_deltas":0,"hash_mismatches":0,"bbo_verified_deltas":1000,"sequence_gaps":'"$gaps"'}'
    capacity=',"shard_capacity_ok":true,"shard_capacity":{"evidence_complete":true,"registered_tokens":4,"membership_tokens":4,"subscribed_tokens":4,"peak_subscribed_tokens":4,"max_websocket_shards":10,"shard_size":10,"capacity_tokens":100,"effective_max_tokens_per_shard":10,"activity_infeasible":false,"retirement_failed":false,"infeasible":false}'
    public_sequence=',"sequence_continuity":{"applied_snapshots":10,"sequenced_snapshots":0,"applied_deltas":1000,"sequenced_deltas":0,"hash_present_deltas":1000,"bbo_present_deltas":1000,"hash_verified_snapshots":10,"hash_unverified_snapshots":0,"hash_verified_deltas":1000,"hash_unverified_deltas":0,"hash_mismatches":0,"bbo_verified_deltas":1000,"sequence_gaps":0}'
    public_rest=',"rest_repair_events":1,"rest_repair_failed_events":0,"rest_repair_returned_token_events":1,"rest_repair_applied_token_events":1,"rest_repair_periodic_applied_token_events":1,"rest_repair_unbacked_applied_token_events":0'
    public_tick=',"hash_context_pending_tokens":0'
    case "${FAKE_COVERAGE_MODE:-complete}" in
      no-capacity)
        capacity=',"shard_capacity_ok":false,"shard_capacity":null'
        ;;
      no-sequence)
        sequence=''
        ;;
      bad-capacity)
        capacity=',"shard_capacity_ok":true,"shard_capacity":{"evidence_complete":true,"registered_tokens":4,"membership_tokens":4,"subscribed_tokens":4,"peak_subscribed_tokens":101,"max_websocket_shards":10,"shard_size":10,"capacity_tokens":100,"effective_max_tokens_per_shard":10,"activity_infeasible":false,"retirement_failed":false,"infeasible":false}'
        ;;
      public-hash-complete)
        basis=public_hash_bbo_resync_v1
        sequence=$public_sequence
        rest=$public_rest
        tick=$public_tick
        ;;
      public-hash-gap)
        basis=public_hash_bbo_resync_v1
        sequence=',"sequence_continuity":{"applied_snapshots":10,"sequenced_snapshots":0,"applied_deltas":1000,"sequenced_deltas":0,"hash_present_deltas":1000,"bbo_present_deltas":1000,"hash_verified_snapshots":10,"hash_unverified_snapshots":0,"hash_verified_deltas":1000,"hash_unverified_deltas":0,"hash_mismatches":0,"bbo_verified_deltas":1000,"sequence_gaps":1}'
        rest=$public_rest
        tick=$public_tick
        ;;
      public-hash-unverified)
        basis=public_hash_bbo_resync_v1
        sequence=',"sequence_continuity":{"applied_snapshots":10,"sequenced_snapshots":0,"applied_deltas":1000,"sequenced_deltas":0,"hash_present_deltas":1000,"bbo_present_deltas":1000,"hash_verified_snapshots":9,"hash_unverified_snapshots":1,"hash_verified_deltas":1000,"hash_unverified_deltas":0,"hash_mismatches":0,"bbo_verified_deltas":1000,"sequence_gaps":0}'
        rest=$public_rest
        tick=$public_tick
        ;;
      public-hash-mismatch)
        basis=public_hash_bbo_resync_v1
        sequence=',"sequence_continuity":{"applied_snapshots":10,"sequenced_snapshots":0,"applied_deltas":1000,"sequenced_deltas":0,"hash_present_deltas":1000,"bbo_present_deltas":1000,"hash_verified_snapshots":10,"hash_unverified_snapshots":0,"hash_verified_deltas":999,"hash_unverified_deltas":0,"hash_mismatches":1,"bbo_verified_deltas":1000,"sequence_gaps":0}'
        rest=$public_rest
        tick=$public_tick
        ;;
      public-hash-empty-repair)
        basis=public_hash_bbo_resync_v1
        sequence=$public_sequence
        rest=',"rest_repair_events":1,"rest_repair_failed_events":0,"rest_repair_returned_token_events":0,"rest_repair_applied_token_events":0,"rest_repair_periodic_applied_token_events":0,"rest_repair_unbacked_applied_token_events":0'
        tick=$public_tick
        ;;
      public-hash-returned-not-applied)
        basis=public_hash_bbo_resync_v1
        sequence=$public_sequence
        rest=',"rest_repair_events":1,"rest_repair_failed_events":0,"rest_repair_returned_token_events":1,"rest_repair_applied_token_events":0,"rest_repair_periodic_applied_token_events":0,"rest_repair_unbacked_applied_token_events":0'
        tick=$public_tick
        ;;
      public-hash-initial-only)
        basis=public_hash_bbo_resync_v1
        sequence=$public_sequence
        rest=',"rest_repair_events":1,"rest_repair_failed_events":0,"rest_repair_returned_token_events":1,"rest_repair_applied_token_events":1,"rest_repair_periodic_applied_token_events":0,"rest_repair_unbacked_applied_token_events":0'
        tick=$public_tick
        ;;
      public-hash-unbacked)
        basis=public_hash_bbo_resync_v1
        sequence=$public_sequence
        rest=',"rest_repair_events":1,"rest_repair_failed_events":0,"rest_repair_returned_token_events":1,"rest_repair_applied_token_events":1,"rest_repair_periodic_applied_token_events":1,"rest_repair_unbacked_applied_token_events":1'
        tick=$public_tick
        ;;
      public-hash-pending-tick)
        basis=public_hash_bbo_resync_v1
        sequence=$public_sequence
        rest=$public_rest
        tick=',"hash_context_pending_tokens":1'
        ;;
    esac
    prov=$(provenance_json "$@")
    policy_name=exchange_sequence_required
    if [ "$basis" = "public_hash_bbo_resync_v1" ]; then
      policy_name=public_hash_bbo_resync_v1
    fi
    cat <<JSON
{"schema":"polyweather.coverage_report.v1","profile":{"path":"$profile","sha256":"$profile_sha"},"policy":{"continuity_policy":"$policy_name"},"session_id":"test-session","journal_verified":true,"facts":{"session_started_at_ms":1000,"session_ended_at_ms":2000},"readiness":{"status":"$status","pilot_pass":$mm_pass,"mm_pass":$mm_pass,"continuity_basis":"$basis","reasons":[]}$sequence$rest$tick$capacity$prov}
JSON
    ;;
  denominator-sweep)
    export_path=$(arg_after --out-export "$@")
    attested_path=$(arg_after --out-attested "$@")
    postrun_path=$(arg_after --postrun "$@")
    printf '%s\n' '{"schema":"polyweather.independent_trade_denominator_export.v1","session_id":"test-session","window":{"started_at_ms":1000,"ended_at_ms":2000},"unique_trades":7,"sweep_complete":true,"incomplete_conditions":0,"conditions":[],"rows":[]}' > "$export_path"
    export_sha=$(shasum -a 256 "$export_path" | awk '{print $1}')
    postrun_sha=$(shasum -a 256 "$postrun_path" | awk '{print $1}')
    source="independent public Data API condition re-sweep (1) + Gamma postrun evidence; trade_export_sha256=$export_sha; postrun_sha256=$postrun_sha; expected_public_trades=7; lifecycle_closes=0; session=test-session; window=1000..2000"
    source_sha=$(printf '%s\n' "$source" | shasum -a 256 | awk '{print $1}')
    printf '%s\n' '{"schema":"polyweather.attested_denominators.v1","source":"'"$source"'","source_sha256":"'"$source_sha"'","observed_at_ms":3000,"expected_public_trades":7,"lifecycle_closes":0,"trade_export_sha256":"'"$export_sha"'","postrun_evidence_sha256":"'"$postrun_sha"'","session_id":"test-session","window":{"started_at_ms":1000,"ended_at_ms":2000}}' > "$attested_path"
    ;;
  replay)
    prov=$(provenance_json "$@")
    profile=$(arg_after --profile "$@")
    profile_sha=$(shasum -a 256 "$profile" | awk '{print $1}')
    policy_name=exchange_sequence_required
    hash_required=false
    case "${FAKE_COVERAGE_MODE:-complete}" in
      public-hash-*) policy_name=public_hash_bbo_resync_v1; hash_required=true ;;
    esac
    if [ -n "${FAKE_REPLAY_POLICY:-}" ]; then
      policy_name=$FAKE_REPLAY_POLICY
      hash_required=false
      if [ "$policy_name" = "public_hash_bbo_resync_v1" ]; then
        hash_required=true
      fi
    fi
    replay_profile=',"profile":{"path":"'"$profile"'","sha256":"'"$profile_sha"'"},"continuity_policy":"'"$policy_name"'","hash_verification_required":'"$hash_required"
    hash_summary=''
    if [ "$hash_required" = "true" ]; then
      hash_summary=',"hash_unverified_snapshots":0,"hash_unverified_deltas":0,"hash_mismatches":0,"hash_context_pending_tokens":0'
    fi
    if [ "${FAKE_REPLAY_MODE:-complete}" = "wrong-session" ]; then
      printf '%s\n' '{"session_id":"other-session","status":"ok"}'
    elif [ "${FAKE_REPLAY_MODE:-complete}" = "malformed" ]; then
      printf '%s\n' '{not-json'
    elif [ "${FAKE_REPLAY_MODE:-complete}" = "empty" ]; then
      printf '%s\n' '{"session_id":"test-session","status":"ok","pit_safe":true,"journal_verified":true,"summary":{"records":0},"snapshots":{}}'"$replay_profile"'}'
    elif [ "${FAKE_REPLAY_MODE:-complete}" = "unverified" ]; then
      printf '%s\n' '{"session_id":"test-session","status":"ok","pit_safe":true,"journal_verified":false,"summary":{"records":42},"snapshots":{"token-a":{"ready":true,"execution_ready":true,"repair_required":false}}}'
    else
      printf '%s\n' '{"session_id":"test-session","status":"ok","pit_safe":true,"journal_verified":true,"summary":{"records":42'"$hash_summary"'},"snapshots":{"token-a":{"ready":true,"execution_ready":true,"repair_required":false}}'"$replay_profile$prov"'}'
    fi
    ;;
  simulate-portfolio)
    prov=$(provenance_json "$@")
    policy_name=exchange_sequence_required
    hash_required=false
    case "${FAKE_COVERAGE_MODE:-complete}" in
      public-hash-*) policy_name=public_hash_bbo_resync_v1; hash_required=true ;;
    esac
    portfolio_policy=',"continuity_policy":"'"$policy_name"'","hash_verification_required":'"$hash_required"
    portfolio_actions=',"queue_model":"public_l2_touch_conservative_v1","submitted_orders":2,"partial_fill_orders":1,"cancelled_orders":1,"replaced_orders":1,"order_latencies_ms":[250],"fee_schedule_orders":2,"fees":"0"'
    case "${FAKE_PORTFOLIO_MODE:-complete}" in
      narrow)
        printf '%s\n' '{"session_id":"test-session","status":"ok","fills":[{"token_id":"token-a","own_fill_exact":false},{"token_id":"token-b","own_fill_exact":false}],"inventory":{},"execution_complete":true,"open_orders":[],"unresolved_positions":0'"$portfolio_policy$prov"'}'
        ;;
      no-actions)
        printf '%s\n' '{"session_id":"test-session","status":"ok","fills":[{"token_id":"token-a","own_fill_exact":false},{"token_id":"token-b","own_fill_exact":false}],"inventory":{},"execution_complete":true,"portfolio_complete":true,"settlement_events":[{"condition_id":"condition","winning_token_id":"token-a","resolved_at_ms":2000,"source":"gamma_closedTime_uma_resolved"}],"settled_positions":2,"open_orders":[],"unresolved_positions":0'"$portfolio_policy$prov"'}'
        ;;
      no-settlement)
        printf '%s\n' '{"session_id":"test-session","status":"ok","fills":[{"token_id":"token-a","own_fill_exact":false},{"token_id":"token-b","own_fill_exact":false}],"inventory":{},"execution_complete":true,"portfolio_complete":true,"settlement_events":[],"settled_positions":2,"open_orders":[],"unresolved_positions":0'"$portfolio_policy$prov"'}'
        ;;
      no-open-orders)
        printf '%s\n' '{"session_id":"test-session","status":"ok","fills":[{"token_id":"token-a","own_fill_exact":false},{"token_id":"token-b","own_fill_exact":false}],"inventory":{},"execution_complete":true,"portfolio_complete":true,"settlement_events":[{"condition_id":"condition","winning_token_id":"token-a","resolved_at_ms":2000,"source":"gamma_closedTime_uma_resolved"}],"settled_positions":2,"unresolved_positions":0'"$portfolio_policy$prov"'}'
        ;;
      *)
        printf '%s\n' '{"session_id":"test-session","status":"ok","fills":[{"token_id":"token-a","own_fill_exact":false},{"token_id":"token-b","own_fill_exact":false}],"inventory":{},"execution_complete":true,"portfolio_complete":true,"settlement_events":[{"condition_id":"condition","winning_token_id":"token-a","resolved_at_ms":2000,"source":"gamma_closedTime_uma_resolved"}],"settled_positions":2,"open_orders":[],"unresolved_positions":0'"$portfolio_actions$portfolio_policy$prov"'}'
        ;;
    esac
    ;;
  *)
    echo "unexpected fake command: $cmd" >&2
    exit 64
    ;;
esac
"#;

    #[test]
    fn finalizer_binds_profile_and_stage_artifacts_and_rejects_incomplete_evidence() {
        let fixture = Fixture::new();
        let happy = fixture.run("happy", &[]);
        assert!(
            happy.status.success(),
            "finalizer failed: stdout={} stderr={}",
            String::from_utf8_lossy(&happy.stdout),
            String::from_utf8_lossy(&happy.stderr)
        );
        let calls = fs::read_to_string(&fixture.log).expect("calls log");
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
        let replay_call = calls
            .lines()
            .find(|line| line.starts_with("replay ") && !line.contains("--help"))
            .expect("replay call");
        assert!(
            replay_call.contains("--profile")
                && replay_call.contains(fixture.profile.to_str().expect("profile path")),
            "replay must use the bound profile continuity policy, not a default: {replay_call}"
        );
        let portfolio_call = calls
            .lines()
            .find(|line| line.starts_with("simulate-portfolio ") && !line.contains("--help"))
            .expect("portfolio call");
        assert!(
            portfolio_call.contains("--profile")
                && portfolio_call.contains(fixture.profile.to_str().expect("profile path")),
            "portfolio simulation must use the bound profile, not a default: {portfolio_call}"
        );

        let report = fixture.report("happy");
        assert_eq!(
            report
                .get("readiness")
                .and_then(|value| value.get("status"))
                .and_then(Value::as_str),
            Some("MM_BACKTEST_READY"),
            "the final report must consume the attested coverage, not the pre-denominator scan"
        );
        assert_eq!(
            report
                .get("journal")
                .and_then(|value| value.get("stable_during_scan"))
                .and_then(Value::as_bool),
            Some(true),
            "the final report must bind the journal bytes before and after every scan"
        );
        assert_eq!(
            report
                .get("scanner_binary")
                .and_then(|value| value.get("sha256"))
                .and_then(Value::as_str)
                .map(str::len),
            Some(64),
            "the final report must name the SHA-256 of the scanner binary"
        );
        assert_eq!(
            report
                .get("collector_profile")
                .and_then(|value| value.get("sha256"))
                .and_then(Value::as_str),
            Some(fixture.profile_sha256.as_str()),
            "the final report must bind the exact profile used by coverage"
        );
        assert_eq!(
            report
                .get("collector_manifest")
                .and_then(|value| value.get("profile_sha256"))
                .and_then(Value::as_str),
            Some(fixture.profile_sha256.as_str()),
            "the collector manifest must bind the same profile"
        );
        let artifacts = report
            .get("stage_artifacts")
            .and_then(Value::as_object)
            .expect("stage artifacts");
        for name in [
            "final-coverage-pre-denominator.json",
            "final-coverage.json",
            "final-replay.json",
            "final-portfolio.json",
        ] {
            assert_eq!(
                artifacts
                    .get(name)
                    .and_then(|value| value.get("sha256"))
                    .and_then(Value::as_str)
                    .map(str::len),
                Some(64),
                "stage artifact {name} must carry its SHA-256"
            );
        }

        let narrow = fixture.run("narrow", &[("FAKE_PORTFOLIO_MODE", "narrow")]);
        assert!(!narrow.status.success());
        assert!(
            failure_reasons(&fixture.report("narrow")).contains(&"portfolio-not-complete"),
            "execution_complete alone must not certify a settled portfolio"
        );

        let wrong_session = fixture.run("wrong-session", &[("FAKE_REPLAY_MODE", "wrong-session")]);
        assert!(!wrong_session.status.success());
        assert!(
            failure_reasons(&fixture.report("wrong-session")).contains(&"session-mismatch"),
            "a replay report from another session must be refused"
        );

        let malformed = fixture.run("malformed-replay", &[("FAKE_REPLAY_MODE", "malformed")]);
        assert!(!malformed.status.success());
        assert!(
            failure_reasons(&fixture.report("malformed-replay")).contains(&"replay-output-failed"),
            "a malformed replay artifact must be refused"
        );

        let empty_replay = fixture.run("empty-replay", &[("FAKE_REPLAY_MODE", "empty")]);
        assert!(!empty_replay.status.success());
        assert!(
            failure_reasons(&fixture.report("empty-replay"))
                .contains(&"replay-evidence-incomplete"),
            "a replay with no records or usable target snapshot must be refused"
        );
        let unverified_replay =
            fixture.run("unverified-replay", &[("FAKE_REPLAY_MODE", "unverified")]);
        assert!(!unverified_replay.status.success());
        assert!(
            failure_reasons(&fixture.report("unverified-replay"))
                .contains(&"replay-evidence-incomplete"),
            "an unverified replay journal must be refused as final evidence"
        );

        let no_capacity = fixture.run("no-capacity", &[("FAKE_COVERAGE_MODE", "no-capacity")]);
        assert!(!no_capacity.status.success());
        assert!(
            failure_reasons(&fixture.report("no-capacity"))
                .contains(&"coverage-capacity-evidence-missing"),
            "a coverage report without collector capacity evidence must be refused even when it claims readiness"
        );

        let no_settlement =
            fixture.run("no-settlement", &[("FAKE_PORTFOLIO_MODE", "no-settlement")]);
        assert!(!no_settlement.status.success());
        assert!(
            failure_reasons(&fixture.report("no-settlement"))
                .contains(&"portfolio-settlement-events-missing"),
            "portfolio_complete without exact settlement events must be refused"
        );

        let no_open_orders = fixture.run(
            "no-open-orders",
            &[("FAKE_PORTFOLIO_MODE", "no-open-orders")],
        );
        assert!(!no_open_orders.status.success());
        assert!(
            failure_reasons(&fixture.report("no-open-orders"))
                .contains(&"portfolio-open-orders-missing"),
            "a portfolio report without an explicit open_orders list must be refused"
        );

        let no_sequence = fixture.run("no-sequence", &[("FAKE_COVERAGE_MODE", "no-sequence")]);
        assert!(!no_sequence.status.success());
        assert!(
            failure_reasons(&fixture.report("no-sequence"))
                .contains(&"coverage-sequence-continuity-missing"),
            "coverage without sequence continuity evidence must be refused"
        );

        let bad_capacity = fixture.run("bad-capacity", &[("FAKE_COVERAGE_MODE", "bad-capacity")]);
        assert!(!bad_capacity.status.success());
        assert!(
            failure_reasons(&fixture.report("bad-capacity"))
                .contains(&"coverage-capacity-arithmetic-invalid"),
            "capacity arithmetic contradictions must be refused"
        );

        let public_complete = fixture.run(
            "public-complete",
            &[("FAKE_COVERAGE_MODE", "public-hash-complete")],
        );
        assert!(
            public_complete.status.success(),
            "a complete public hash/BBO window must finalize: stdout={} stderr={}",
            String::from_utf8_lossy(&public_complete.stdout),
            String::from_utf8_lossy(&public_complete.stderr)
        );

        for (name, mode, reason) in [
            (
                "public-gap",
                "public-hash-gap",
                "coverage-hash-bbo-continuity-unproven",
            ),
            (
                "public-unverified",
                "public-hash-unverified",
                "coverage-hash-bbo-continuity-unproven",
            ),
            (
                "public-mismatch",
                "public-hash-mismatch",
                "coverage-hash-bbo-continuity-unproven",
            ),
            (
                "public-empty-repair",
                "public-hash-empty-repair",
                "coverage-rest-resync-empty",
            ),
            (
                "public-returned-not-applied",
                "public-hash-returned-not-applied",
                "coverage-rest-resync-empty",
            ),
            (
                "public-initial-only",
                "public-hash-initial-only",
                "coverage-rest-resync-periodic-missing",
            ),
            (
                "public-unbacked",
                "public-hash-unbacked",
                "coverage-rest-resync-unbacked",
            ),
            (
                "public-pending-tick",
                "public-hash-pending-tick",
                "coverage-tick-continuity-unproven",
            ),
        ] {
            let output = fixture.run(name, &[("FAKE_COVERAGE_MODE", mode)]);
            assert!(
                !output.status.success(),
                "public hash mode {mode} must be refused"
            );
            assert!(
                failure_reasons(&fixture.report(name)).contains(&reason),
                "public hash mode {mode} must report {reason}"
            );
        }

        let replay_policy_mismatch = fixture.run(
            "replay-policy-mismatch",
            &[
                ("FAKE_COVERAGE_MODE", "public-hash-complete"),
                ("FAKE_REPLAY_POLICY", "exchange_sequence_required"),
            ],
        );
        assert!(!replay_policy_mismatch.status.success());
        let replay_policy_report = fixture.report("replay-policy-mismatch");
        let reasons = failure_reasons(&replay_policy_report);
        assert!(
            reasons.contains(&"replay-continuity-policy-mismatch"),
            "a replay produced under another policy must fail closed: {reasons:?}"
        );

        let provenance_mismatch = fixture.run(
            "provenance-mismatch",
            &[(
                "FAKE_PROVENANCE_BIN_SHA",
                "0000000000000000000000000000000000000000000000000000000000000000",
            )],
        );
        assert!(!provenance_mismatch.status.success());
        let mismatch_report = fixture.report("provenance-mismatch");
        let reasons = failure_reasons(&mismatch_report);
        assert!(
            reasons
                .iter()
                .any(|reason| reason.ends_with("-binary-sha256-mismatch")),
            "a report from a different binary must fail closed: {reasons:?}"
        );

        let git_mismatch = fixture.run(
            "git-provenance-mismatch",
            &[("FAKE_PROVENANCE_GIT_SHA", "different-build")],
        );
        assert!(!git_mismatch.status.success());
        let git_mismatch_report = fixture.report("git-provenance-mismatch");
        let reasons = failure_reasons(&git_mismatch_report);
        assert!(
            reasons
                .iter()
                .any(|reason| reason.ends_with("-git-sha-mismatch")),
            "contradictory scanner git provenance must fail closed: {reasons:?}"
        );

        let mutated = fixture.run("profile-mutated", &[("FAKE_MUTATE_PROFILE", "1")]);
        assert!(!mutated.status.success());
        assert!(
            failure_reasons(&fixture.report("profile-mutated"))
                .contains(&"profile-mutated-during-finalization"),
            "a profile changed during finalization must invalidate the scan"
        );
    }

    #[test]
    fn finalizer_requires_latency_partial_fill_cancel_replace_and_fee_evidence() {
        let fixture = Fixture::new();

        let happy = fixture.run("actions-happy", &[("PM_PORTFOLIO_LATENCY_MS", "250")]);
        assert!(
            happy.status.success(),
            "a complete action-evidence portfolio must pass: stdout={} stderr={}",
            String::from_utf8_lossy(&happy.stdout),
            String::from_utf8_lossy(&happy.stderr)
        );

        let no_actions = fixture.run(
            "actions-missing",
            &[
                ("FAKE_PORTFOLIO_MODE", "no-actions"),
                ("PM_PORTFOLIO_LATENCY_MS", "250"),
            ],
        );
        assert!(!no_actions.status.success());
        assert!(
            failure_reasons(&fixture.report("actions-missing"))
                .contains(&"portfolio-action-evidence-missing"),
            "a portfolio without partial/cancel/replace/fee evidence must fail closed"
        );

        let zero_latency = fixture.run("actions-zero-latency", &[("PM_PORTFOLIO_LATENCY_MS", "0")]);
        assert!(!zero_latency.status.success());
        assert!(
            failure_reasons(&fixture.report("actions-zero-latency"))
                .contains(&"portfolio-latency-not-exercised"),
            "an MM finalizer must not accept a zero-latency portfolio scenario"
        );
    }
}
