use polyweather_collector::model::{PublicTradeSource, Side};
use polyweather_collector::public_api::{
    parse_books_response, parse_clob_market_metadata, parse_gamma_resolution_page, parse_trade_page,
};
use rust_decimal::Decimal;
use serde_json::json;
use std::str::FromStr;

fn d(value: &str) -> Decimal {
    Decimal::from_str(value).expect("decimal")
}

#[test]
fn parses_rest_book_batches_with_full_depth_and_provenance() {
    let payload = json!([
        {
            "asset_id": "token-1",
            "timestamp": "1700000000123",
            "hash": "hash-1",
            "market": "condition-1",
            "neg_risk": true,
            "version": "v2",
            "last_trade_price": "",
            "bids": [{"price": "0.40", "size": "5"}, {"price": "0.39", "size": "8"}],
            "asks": [{"price": "0.45", "size": "9"}],
            "tick_size": "0.01",
            "min_order_size": "5"
        },
        {
            "token_id": "token-2",
            "timestamp": "1700000000124",
            "bids": [],
            "asks": [{"price": "0.55", "size": "2"}]
        }
    ]);
    let books = parse_books_response(&payload).expect("books parse");
    assert_eq!(books.len(), 2);
    assert_eq!(books[0].token_id, "token-1");
    assert_eq!(books[0].bids.len(), 2);
    assert_eq!(books[0].hash.as_deref(), Some("hash-1"));
    assert_eq!(books[0].market.as_deref(), Some("condition-1"));
    assert_eq!(books[0].neg_risk, Some(true));
    assert_eq!(books[0].version.as_deref(), Some("v2"));
    assert_eq!(books[0].last_trade_price.as_deref(), Some(""));
    assert_eq!(books[0].tick_size, Some(d("0.01")));
    assert_eq!(books[1].token_id, "token-2");
}

#[test]
fn parses_public_trade_page_and_skips_malformed_rows() {
    let payload = json!({
        "data": [
            {
                "asset": "token-1",
                "conditionId": "condition-1",
                "timestamp": "1700000000123",
                "price": "0.41",
                "size": "3",
                "side": "BUY",
                "transactionHash": "tx-1"
            },
            {
                "asset": "token-1",
                "timestamp": "1700000000124",
                "price": "1.20",
                "size": "3",
                "side": "BUY"
            }
        ],
        "pagination": {"has_more": true, "next_cursor": "cursor-2"}
    });
    let page = parse_trade_page(&payload).expect("trade page parses");
    assert_eq!(page.rows.len(), 1);
    assert_eq!(page.invalid_rows, 1);
    assert_eq!(page.rows[0].token_id, "token-1");
    assert_eq!(page.rows[0].price, d("0.41"));
    assert_eq!(page.rows[0].side, Side::Buy);
    assert_eq!(page.rows[0].source, PublicTradeSource::DataApi);
    assert_eq!(page.next_cursor.as_deref(), Some("cursor-2"));
    assert!(page.has_more);
}

#[test]
fn normalizes_public_trade_seconds_to_milliseconds() {
    let payload = json!({
        "data": [{
            "token_id": "token-1",
            "timestamp": 1700000000,
            "price": 0.41,
            "size": 3.0,
            "side": "SELL",
            "transaction_hash": "tx-1"
        }],
        "pagination": {"has_more": false, "next_cursor": null}
    });
    let page = parse_trade_page(&payload).expect("page");
    assert_eq!(page.rows[0].exchange_ts_ms, 1_700_000_000_000);
    assert_eq!(page.rows[0].trade_id.as_deref(), Some("tx-1"));
}

#[test]
fn gamma_resolution_requires_closed_time_uma_and_exact_one_zero_settlement() {
    let payload = json!([
        {
            "conditionId": "0xabc",
            "closed": true,
            "closedTime": "2026-12-02 23:21:45.774239+00",
            "umaResolutionStatus": "resolved",
            "outcomes": "[\"Yes\", \"No\"]",
            "outcomePrices": "[\"0\", \"1\"]",
            "clobTokenIds": "[\"yes-token\", \"no-token\"]"
        },
        {
            "conditionId": "0xamb",
            "closed": true,
            "closedTime": "2026-12-02T23:21:45Z",
            "umaResolutionStatus": "resolved",
            "outcomes": ["Yes", "No"],
            "outcomePrices": ["0.5", "0.5"],
            "clobTokenIds": ["amb-yes", "amb-no"]
        },
        {
            "conditionId": "0xpending",
            "closed": true,
            "closedTime": "2026-12-02T23:21:45Z",
            "umaResolutionStatus": "disputed",
            "outcomes": ["Yes", "No"],
            "outcomePrices": ["1", "0"],
            "clobTokenIds": ["pending-yes", "pending-no"]
        }
    ]);
    let page = parse_gamma_resolution_page(&payload).expect("resolution page");
    assert_eq!(page.rows.len(), 3);
    let resolved = &page.rows[0];
    assert_eq!(resolved.condition_id, "0xabc");
    assert_eq!(resolved.closed_time_ms, Some(1_796_253_705_774));
    assert_eq!(resolved.winning_token_id.as_deref(), Some("no-token"));
    assert!(resolved.exact_settlement);
    assert_eq!(page.rows[1].winning_token_id, None);
    assert!(!page.rows[1].exact_settlement);
    assert_eq!(page.rows[2].winning_token_id, None);
    assert!(!page.rows[2].exact_settlement);
}

#[test]
fn gamma_resolution_accepts_the_current_resolution_status_field() {
    let payload = json!([{
        "conditionId": "0xcurrent",
        "closed": true,
        "closedTime": "2026-12-05 19:41:56.826475+00",
        "resolutionStatus": "resolved",
        "resolutionMechanism": "oracle",
        "automaticallyResolved": true,
        "umaResolutionStatuses": [],
        "outcomes": "[\"Yes\", \"No\"]",
        "outcomePrices": "[\"1\", \"0\"]",
        "clobTokenIds": "[\"yes-token\", \"no-token\"]"
    }]);
    let page = parse_gamma_resolution_page(&payload).expect("resolution page");
    let row = &page.rows[0];
    assert_eq!(row.uma_resolution_status.as_deref(), Some("resolved"));
    assert_eq!(row.winning_token_id.as_deref(), Some("yes-token"));
    assert!(row.exact_settlement);
}

#[test]
fn public_trade_identity_includes_participant_and_order_when_available() {
    let payload = json!({
        "data": [
            {"token_id":"t","timestamp":1700000000,"price":"0.4","size":"1","side":"BUY",
             "transaction_hash":"0xtx","proxy_wallet":"0xaaa","order_hash":"0xorder","log_index":1},
            {"token_id":"t","timestamp":1700000000,"price":"0.4","size":"1","side":"BUY",
             "transaction_hash":"0xtx","proxy_wallet":"0xbbb","order_hash":"0xorder","log_index":1}
        ],
        "pagination": {"has_more": false, "next_cursor": null}
    });
    let page = parse_trade_page(&payload).expect("page");
    assert_ne!(page.rows[0].trade_id, page.rows[1].trade_id);
    assert!(page.rows[0]
        .trade_id
        .as_deref()
        .unwrap_or("")
        .contains("0xaaa"));
    assert!(page.rows[1]
        .trade_id
        .as_deref()
        .unwrap_or("")
        .contains("0xbbb"));
}

#[test]
fn parses_public_clob_market_metadata_when_gamma_omits_fields() {
    let payload = json!({
        "condition_id": "0xabc",
        "minimum_order_size": 0,
        "minimum_tick_size": 0.001,
        "accepting_orders": true,
        "active": true,
        "closed": false
    });
    let metadata = parse_clob_market_metadata(&payload).expect("clob market");
    assert_eq!(metadata.condition_id, "0xabc");
    assert_eq!(metadata.minimum_order_size, Some(d("0")));
    assert_eq!(metadata.minimum_tick_size, Some(d("0.001")));
    assert_eq!(metadata.accepting_orders, Some(true));
}
