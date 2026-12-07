//! Public reporting contract for journal append failures.

use polyweather_collector::catalog::ShardCapacity;
use polyweather_collector::collector::CollectorReport;

#[test]
fn append_errors_are_visible_and_degraded_is_not_a_clean_stop() {
    let report = CollectorReport {
        schema: "polyweather.collector_report.v1".to_string(),
        session_id: "session".to_string(),
        profile: "profile".to_string(),
        profile_sha256: "0".repeat(64),
        journal_path: "/tmp/events.jsonl.gz".to_string(),
        manifest_path: "/tmp/manifest.json".to_string(),
        started_at_ms: 1,
        ended_at_ms: 2,
        records: 10,
        append_errors: 2,
        membership_epochs: 1,
        registered_tokens: 4,
        membership_tokens: 4,
        subscribed_tokens: 4,
        peak_subscribed_tokens: 4,
        ready_tokens: 4,
        shard_capacity: ShardCapacity {
            evidence_complete: true,
            registered_tokens: 4,
            membership_tokens: 4,
            subscribed_tokens: 4,
            peak_subscribed_tokens: 4,
            max_websocket_shards: 240,
            shard_size: 25,
            capacity_tokens: 6_000,
            effective_max_tokens_per_shard: 25,
            activity_infeasible: false,
            retirement_failed: false,
            infeasible: false,
        },
        status: "degraded".to_string(),
        stop_reason: "duration_complete".to_string(),
        last_error: Some("final heartbeat append: broken pipe".to_string()),
        pnl_status: "PNL_PENDING".to_string(),
        production: "NO-GO".to_string(),
    };

    let value = serde_json::to_value(&report).expect("serialize report");
    assert_eq!(value["append_errors"], 2);
    assert_eq!(value["status"], "degraded");
    assert_ne!(value["status"], "stopped");
}
