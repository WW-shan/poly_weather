use polyweather_collector::client::PublicClient;
use polyweather_collector::denominators::sweep_public_trade_denominator;
use polyweather_collector::denominators::DenominatorSweepOptions;
use polyweather_collector::denominators::{
    attested_denominators_json, build_trade_export, count_window_trades,
    parse_coverage_window_json, ConditionTradeExport, DenominatorWindow,
    ATTESTED_DENOMINATORS_SCHEMA, TRADE_EXPORT_SCHEMA,
};
use polyweather_collector::model::{
    FeeSchedule, MarketMetadata, OutcomeLeg, PublicTrade, PublicTradeSource, Side,
};
use rust_decimal::Decimal;
use std::collections::{BTreeMap, BTreeSet};
use std::io::{Read, Write};
use std::net::TcpListener;
use std::str::FromStr;
use url::Url;

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("decimal")
}

fn trade(
    token_id: &str,
    exchange_ts_ms: i64,
    trade_id: Option<&str>,
    price: &str,
    size: &str,
    side: Side,
) -> PublicTrade {
    PublicTrade {
        token_id: token_id.to_string(),
        exchange_ts_ms,
        price: d(price),
        size: d(size),
        side,
        trade_id: trade_id.map(ToString::to_string),
        source: PublicTradeSource::DataApi,
    }
}

#[test]
fn coverage_window_is_parsed_from_the_report_facts() {
    let bytes = br#"{
        "schema": "polyweather.coverage_report.v1",
        "session_id": "session-1",
        "facts": {
            "session_started_at_ms": 100,
            "session_ended_at_ms": 200
        }
    }"#;
    let (session_id, window) = parse_coverage_window_json(bytes).expect("coverage window");
    assert_eq!(session_id, "session-1");
    assert_eq!(
        window,
        DenominatorWindow {
            started_at_ms: 100,
            ended_at_ms: 200
        }
    );
}

#[test]
fn coverage_window_rejects_a_missing_or_inverted_fact() {
    assert!(parse_coverage_window_json(
        br#"{"session_id":"session-1","facts":{"session_started_at_ms":100}}"#
    )
    .is_err());
    assert!(parse_coverage_window_json(
        br#"{"session_id":"session-1","facts":{"session_started_at_ms":200,"session_ended_at_ms":100}}"#
    )
    .is_err());
}

#[test]
fn trade_count_is_window_scoped_and_deduplicates_canonical_ids() {
    let window = DenominatorWindow {
        started_at_ms: 100,
        ended_at_ms: 200,
    };
    let tokens = BTreeSet::from(["token-1".to_string()]);
    let trades = vec![
        trade("token-1", 100, Some("a"), "0.40", "5", Side::Buy),
        // Same canonical identity repeated after a pagination overlap.
        trade("token-1", 100, Some("a"), "0.40", "5", Side::Buy),
        trade("token-1", 150, None, "0.45", "6", Side::Sell),
        // A second genuinely distinct fill with the same ambiguous payload.
        trade("token-1", 150, None, "0.45", "6", Side::Sell),
        trade("token-1", 175, Some("b"), "0.50", "7", Side::Buy),
        // Outside the point-in-time window.
        trade("token-1", 201, Some("c"), "0.51", "8", Side::Buy),
        // Outside the admitted token set.
        trade("token-2", 120, Some("d"), "0.60", "9", Side::Buy),
    ];

    let counted = count_window_trades(&window, &tokens, &trades);
    assert_eq!(counted.in_window_rows, 5);
    assert_eq!(counted.out_of_window_rows, 1);
    assert_eq!(counted.out_of_scope_rows, 1);
    assert_eq!(counted.unique_trades, 4);
    assert_eq!(counted.rows.len(), 4);
    assert!(counted.rows.iter().any(|row| row.identity.ends_with("#0")));
    assert!(counted.rows.iter().any(|row| row.identity.ends_with("#1")));
}

#[test]
fn attested_document_has_a_stable_schema_and_source_hash() {
    let value = attested_denominators_json(
        "independent public trade re-sweep + Gamma postrun evidence",
        "source-sha256",
        1_000,
        54_562,
        887,
    )
    .expect("attested document");
    assert_eq!(value["schema"], ATTESTED_DENOMINATORS_SCHEMA);
    assert_eq!(value["source_sha256"], "source-sha256");
    assert_eq!(value["observed_at_ms"], 1_000);
    assert_eq!(value["expected_public_trades"], 54_562);
    assert_eq!(value["lifecycle_closes"], 887);
}

#[test]
fn trade_export_schema_is_named() {
    assert_eq!(
        TRADE_EXPORT_SCHEMA,
        "polyweather.independent_trade_denominator_export.v1"
    );
}

#[test]
fn trade_export_is_complete_only_when_every_condition_is_complete() {
    let window = DenominatorWindow {
        started_at_ms: 100,
        ended_at_ms: 200,
    };
    let complete = ConditionTradeExport {
        condition_id: "condition-1".to_string(),
        pages: 1,
        rows_seen: 2,
        in_window_rows: 2,
        out_of_window_rows: 0,
        out_of_scope_rows: 0,
        invalid_rows: 0,
        unique_trades: 2,
        first_exchange_ts_ms: Some(110),
        last_exchange_ts_ms: Some(120),
        complete: true,
        error: None,
    };
    let incomplete = ConditionTradeExport {
        condition_id: "condition-2".to_string(),
        pages: 1,
        rows_seen: 0,
        in_window_rows: 0,
        out_of_window_rows: 0,
        out_of_scope_rows: 0,
        invalid_rows: 0,
        unique_trades: 0,
        first_exchange_ts_ms: None,
        last_exchange_ts_ms: None,
        complete: false,
        error: Some("truncated".to_string()),
    };
    let rows = vec![
        polyweather_collector::denominators::CountedTradeRow {
            identity: "a".to_string(),
            token_id: "token-1".to_string(),
            exchange_ts_ms: 110,
        },
        polyweather_collector::denominators::CountedTradeRow {
            identity: "b".to_string(),
            token_id: "token-1".to_string(),
            exchange_ts_ms: 120,
        },
    ];
    let export = build_trade_export("session-1", window, 1_000, vec![complete], rows.clone())
        .expect("complete export");
    assert!(export.sweep_complete);
    assert_eq!(export.unique_trades, 2);
    assert_eq!(export.incomplete_conditions, 0);

    let export = build_trade_export("session-1", window, 1_000, vec![incomplete], Vec::new())
        .expect("incomplete export");
    assert!(!export.sweep_complete);
    assert_eq!(export.incomplete_conditions, 1);
}

fn market() -> MarketMetadata {
    MarketMetadata {
        condition_id: "condition-1".to_string(),
        event_slug: "weather-event".to_string(),
        slug: "weather-market".to_string(),
        question: "Question?".to_string(),
        active: true,
        closed: false,
        accepting_orders: true,
        end_time_ms: None,
        tick_size: Some(d("0.01")),
        min_order_size: Some(d("5")),
        neg_risk: None,
        fee_schedule: Some(FeeSchedule {
            rate: d("0.05"),
            exponent: 1,
            taker_only: true,
            rebate_rate: None,
            fees_enabled: true,
            source: "test".to_string(),
        }),
        outcomes: vec![
            OutcomeLeg {
                token_id: "token-1".to_string(),
                outcome_index: 0,
                label: "YES".to_string(),
            },
            OutcomeLeg {
                token_id: "token-2".to_string(),
                outcome_index: 1,
                label: "NO".to_string(),
            },
        ],
        observed_at_ms: 1_000,
        source: "test".to_string(),
    }
}

fn serve_two_trade_pages() -> (String, std::thread::JoinHandle<()>) {
    let listener = TcpListener::bind("127.0.0.1:0").expect("bind test server");
    let address = listener.local_addr().expect("server address");
    let handle = std::thread::spawn(move || {
        for _ in 0..2 {
            let (mut stream, _) = listener.accept().expect("accept request");
            stream
                .set_read_timeout(Some(std::time::Duration::from_secs(5)))
                .expect("read timeout");
            let mut buffer = [0u8; 8192];
            let read = stream.read(&mut buffer).expect("read request");
            let request = String::from_utf8_lossy(&buffer[..read]);
            let page = if request.contains("cursor=next") {
                serde_json::json!({
                    "data": [{
                        "asset": "token-1",
                        "timestamp": 110,
                        "price": "0.45",
                        "size": "6",
                        "side": "SELL",
                        "transactionHash": "tx-2"
                    }],
                    "pagination": {"limit": 1, "has_more": false}
                })
            } else {
                serde_json::json!({
                    "data": [{
                        "asset": "token-1",
                        "timestamp": 150,
                        "price": "0.40",
                        "size": "5",
                        "side": "BUY",
                        "transactionHash": "tx-1"
                    }],
                    "pagination": {
                        "limit": 1,
                        "has_more": true,
                        "next_cursor": "next"
                    }
                })
            };
            let body = serde_json::to_string(&page).expect("serialize page");
            let response = format!(
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                body.len(),
                body
            );
            stream
                .write_all(response.as_bytes())
                .expect("write response");
        }
    });
    (format!("http://{address}"), handle)
}

#[tokio::test]
async fn independent_sweep_fetches_every_page_and_counts_window_rows() {
    let (base, server) = serve_two_trade_pages();
    let base = Url::parse(&base).expect("base url");
    let client =
        PublicClient::with_base_urls(None, base.clone(), base.clone(), base).expect("client");
    let mut markets = BTreeMap::new();
    markets.insert("condition-1".to_string(), market());
    let export = sweep_public_trade_denominator(
        &client,
        "session-1".to_string(),
        DenominatorWindow {
            started_at_ms: 100_000,
            ended_at_ms: 200_000,
        },
        &markets,
        DenominatorSweepOptions {
            workers: 1,
            page_limit: 1,
            max_pages_per_condition: 2,
            requests_per_second: 1_000,
        },
        1_000,
    )
    .await
    .expect("sweep succeeds");
    server.join().expect("server exits");
    assert!(export.sweep_complete);
    assert_eq!(export.unique_trades, 2);
    assert_eq!(export.conditions.len(), 1);
    assert_eq!(export.conditions[0].pages, 2);
    assert_eq!(export.conditions[0].rows_seen, 2);
}
